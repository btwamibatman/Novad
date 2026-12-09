"""Record model answers to a JSONL cassette and replay them, so runs are reproducible without Ollama."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import time

from app.services.ai.provider import AIGenerationResult, AIProviderError


class CassetteMiss(AIProviderError):
    """Replay mode found no recorded answer for this exact prompt (prompt or model changed)."""


def prompt_key(model: str, prompt: str) -> str:
    return hashlib.sha256(f"{model}\n{prompt}".encode("utf-8")).hexdigest()


@dataclass
class CassetteProvider:
    """Wraps a provider. mode: live (no file), record (call model, append), replay (file only)."""

    mode: str
    model: str
    path: Path | None = None
    inner: object | None = None
    document_id: str = ""

    def __post_init__(self) -> None:
        if self.mode not in {"live", "record", "replay"}:
            raise ValueError(f"unknown mode {self.mode}")
        self.entries: dict[str, dict] = {}
        self.seconds = 0.0
        self.calls = 0
        if self.mode == "replay":
            if self.path is None or not self.path.exists():
                raise FileNotFoundError(f"cassette not found: {self.path}")
            for line in self.path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    entry = json.loads(line)
                    self.entries[entry["key"]] = entry
        elif self.mode == "record":
            if self.path is None:
                raise ValueError("record mode needs a cassette path")
            self.path.parent.mkdir(parents=True, exist_ok=True)

    def start_document(self, document_id: str) -> None:
        self.document_id, self.seconds, self.calls = document_id, 0.0, 0

    def generate_structured(self, prompt, *, max_output_tokens, response_schema=None, **kwargs):
        key = prompt_key(self.model, prompt)
        self.calls += 1
        if self.mode == "replay":
            entry = self.entries.get(key)
            if entry is None:
                raise CassetteMiss(f"no recording for {self.document_id} call {self.calls}")
            self.seconds += float(entry.get("seconds", 0.0))
            if entry.get("error"):
                raise AIProviderError(entry["error"])
            return AIGenerationResult(text=entry["response"], model=entry.get("model", self.model), usage={})
        started = time.perf_counter()
        error, result = None, None
        try:
            result = self.inner.generate_structured(
                prompt, max_output_tokens=max_output_tokens, response_schema=response_schema, **kwargs)
        except AIProviderError as exc:
            error = str(exc)
        elapsed = time.perf_counter() - started
        self.seconds += elapsed
        if self.mode == "record":
            with self.path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps({
                    "key": key, "document": self.document_id, "call": self.calls, "model": self.model,
                    "seconds": round(elapsed, 3), "response": result.text if result else None,
                    "error": error, "usage": result.usage if result else {},
                }, ensure_ascii=False) + "\n")
        if error is not None:
            raise AIProviderError(error)
        return result
