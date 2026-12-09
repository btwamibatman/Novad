"""Run case-term extraction over the golden set and score it.

    python -m eval.run_eval run --mode record --name baseline     # call Ollama, save answers
    python -m eval.run_eval run --mode replay --name baseline-r --cassette eval/cassettes/baseline.jsonl
    python -m eval.run_eval compare eval/runs/baseline.json eval/runs/other.json
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys
import time

from app.core.config import settings
from app.schemas.case import ModelFacts
from app.services.ai import case_facts
from app.services.ai.provider import AIProviderError
from app.services.documents.case_analysis import fact_reliable
from eval.cassette import CassetteProvider
from eval.golden_set import GOLDEN_DIR, document_chunks, load_golden
from eval.metrics import render_comparison, render_table, score

EVAL_DIR = Path(__file__).parent
RUNS_DIR = EVAL_DIR / "runs"
CASSETTES_DIR = EVAL_DIR / "cassettes"


def _git_commit() -> str:
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True,
                              cwd=EVAL_DIR, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


class _RawCapture:
    """Keeps the model's raw JSON answers of the current document for error analysis."""

    def __init__(self, provider: CassetteProvider):
        self.provider, self.responses = provider, []

    def generate_structured(self, prompt, **kwargs):
        result = self.provider.generate_structured(prompt, **kwargs)
        self.responses.append(result.text)
        return result


def _raw_facts(responses: list[str]) -> list[dict]:
    raw = []
    for text in responses:
        try:
            raw.extend(fact.model_dump() for fact in ModelFacts.model_validate_json(text).facts)
        except ValueError:
            raw.append({"invalid_json": text[:500]})
    return raw


def run(args) -> Path:
    settings.ollama_context_length = args.num_ctx
    documents = load_golden(Path(args.golden), set(args.only) if args.only else None)
    cassette = Path(args.cassette).resolve() if args.cassette else CASSETTES_DIR / f"{args.name}.jsonl"
    if args.mode == "record" and cassette.exists():
        cassette.unlink()
    inner = None
    if args.mode != "replay":
        from app.services.ollama_provider import OllamaProvider
        inner = OllamaProvider()
    provider = CassetteProvider(args.mode, settings.ollama_model,
                                cassette if args.mode != "live" else None, inner)
    results = {}
    for number, document in enumerate(documents, start=1):
        provider.start_document(document.id)
        capture = _RawCapture(provider)
        started = time.perf_counter()
        error, facts = None, []
        try:
            facts = case_facts.extract_document_facts(document_chunks(document), provider=capture)
        except AIProviderError as exc:
            error = str(exc)
        wall = time.perf_counter() - started
        results[document.id] = {
            "predictions": [{
                "key": f.key, "value": f.value, "unit": f.unit, "quote": f.quote, "chunk_index": f.chunk_index,
                "page": f.page, "text_matched": f.text_matched, "value_checked": f.value_checked,
                "reliable": fact_reliable(f),
            } for f in facts],
            "raw": _raw_facts(capture.responses),
            "model_calls": provider.calls,
            "seconds": round(provider.seconds if args.mode == "replay" else wall, 3),
            "error": error,
        }
        reliable = sum(p["reliable"] for p in results[document.id]["predictions"])
        print(f"[{number}/{len(documents)}] {document.id}: {len(facts)} facts, {reliable} reliable, "
              f"{results[document.id]['seconds']:.1f}s" + (f", ERROR {error}" if error else ""), file=sys.stderr)
    metrics = score(documents, results)
    RUNS_DIR.mkdir(exist_ok=True)
    out = RUNS_DIR / f"{args.name}.json"
    out.write_text(json.dumps({
        "meta": {
            "name": args.name, "mode": args.mode, "model": settings.ollama_model, "num_ctx": args.num_ctx,
            "commit": _git_commit(), "cassette": str(cassette.relative_to(EVAL_DIR.parent)).replace("\\", "/")
            if args.mode != "live" else None,
            "timing": "recorded model latency" if args.mode == "replay" else "wall clock",
            "finished": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "documents": [d.id for d in documents],
        },
        "metrics": metrics,
        "results": results,
    }, ensure_ascii=False, indent=1), encoding="utf-8")
    table = render_table(metrics, f"{args.name} ({args.mode}, {settings.ollama_model})")
    out.with_suffix(".md").write_text(table, encoding="utf-8")
    print(table)
    return out


def rescore(args) -> None:
    for path in args.runs:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        documents = load_golden(Path(args.golden), set(data["meta"]["documents"]))
        print(render_table(score(documents, data["results"]), data["meta"]["name"]))


def compare(args) -> None:
    runs = []
    for path in args.runs:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        runs.append((data["meta"]["name"], data["metrics"]))
    print(render_comparison(runs))


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--golden", default=str(GOLDEN_DIR))
    sub = parser.add_subparsers(dest="command", required=True)
    run_parser = sub.add_parser("run")
    run_parser.add_argument("--mode", choices=["live", "record", "replay"], default="record")
    run_parser.add_argument("--name", required=True)
    run_parser.add_argument("--cassette", help="default: eval/cassettes/<name>.jsonl")
    run_parser.add_argument("--only", nargs="*", help="document ids")
    run_parser.add_argument("--num-ctx", type=int, default=16384,
                            help="pinned so OLLAMA_CONTEXT_LENGTH in the shell does not change results")
    run_parser.set_defaults(func=run)
    score_parser = sub.add_parser("score", help="re-score saved runs against the current golden set")
    score_parser.add_argument("runs", nargs="+")
    score_parser.set_defaults(func=rescore)
    compare_parser = sub.add_parser("compare")
    compare_parser.add_argument("runs", nargs="+")
    compare_parser.set_defaults(func=compare)
    args = parser.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
