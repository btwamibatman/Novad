"""Evaluation harness for deterministic pre-signing contract review (`contract_review.py`).

Usage:
    python -m eval.review_eval
    python -m eval.review_eval --dir eval/review_golden
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass, field
import json
from pathlib import Path
from types import SimpleNamespace

from app.services.documents.contract_review import review_chunks

DEFAULT_GOLDEN_DIR = Path(__file__).parent / "review_golden"

ALL_CODES = (
    "amount_words_mismatch",
    "invalid_identifier",
    "invalid_date",
    "two_digit_year",
    "vat_mismatch",
    "high_daily_penalty",
    "uncapped_penalty",
    "missing_section",
    "deadline_before_contract",
    "table_total_mismatch",
    "party_identifier_conflict",
)


@dataclass
class CodeMetrics:
    code: str
    tp: int = 0
    fp: int = 0
    fn: int = 0

    @property
    def precision(self) -> float:
        if self.tp + self.fp == 0:
            return 1.0 if self.fn == 0 else 0.0
        return self.tp / (self.tp + self.fp)

    @property
    def recall(self) -> float:
        if self.tp + self.fn == 0:
            return 1.0
        return self.tp / (self.tp + self.fn)

    @property
    def f1(self) -> float:
        p, r = self.precision, self.recall
        return (2 * p * r / (p + r)) if (p + r) > 0 else 0.0


@dataclass
class ReviewEvalResult:
    total_docs: int
    per_code: dict[str, CodeMetrics]
    mismatches: list[str] = field(default_factory=list)

    @property
    def overall(self) -> CodeMetrics:
        return CodeMetrics(
            code="OVERALL",
            tp=sum(m.tp for m in self.per_code.values()),
            fp=sum(m.fp for m in self.per_code.values()),
            fn=sum(m.fn for m in self.per_code.values()),
        )


def _matches(finding, expected: dict) -> bool:
    if finding.code != expected["code"]:
        return False
    exp_params = expected.get("params") or {}
    return all(finding.params.get(k) == str(v) for k, v in exp_params.items())


def evaluate_review(golden_dir: Path = DEFAULT_GOLDEN_DIR) -> ReviewEvalResult:
    per_code = {code: CodeMetrics(code) for code in ALL_CODES}
    mismatches: list[str] = []
    txt_files = sorted(golden_dir.glob("*.txt"))
    for txt_path in txt_files:
        json_path = txt_path.with_suffix(".json")
        if not json_path.exists():
            raise FileNotFoundError(f"Missing annotation file: {json_path}")
        text = txt_path.read_text(encoding="utf-8")
        expected_list = json.loads(json_path.read_text(encoding="utf-8"))
        if isinstance(expected_list, dict):
            expected_list = expected_list.get("expected", [])

        chunks = [SimpleNamespace(chunk_index=0, page_number=1, text=text)]
        predicted = review_chunks(chunks)["findings"]

        matched_pred: set[int] = set()
        for exp in expected_list:
            code = exp["code"]
            if code not in per_code:
                per_code[code] = CodeMetrics(code)
            hit_idx = next(
                (i for i, f in enumerate(predicted) if i not in matched_pred and _matches(f, exp)),
                None,
            )
            if hit_idx is not None:
                matched_pred.add(hit_idx)
                per_code[code].tp += 1
            else:
                per_code[code].fn += 1
                mismatches.append(f"FN [{txt_path.stem}] expected {exp}")

        for i, f in enumerate(predicted):
            if i not in matched_pred:
                if f.code not in per_code:
                    per_code[f.code] = CodeMetrics(f.code)
                per_code[f.code].fp += 1
                mismatches.append(f"FP [{txt_path.stem}] got {f.code} params={f.params} quote={f.quote!r}")

    return ReviewEvalResult(total_docs=len(txt_files), per_code=per_code, mismatches=mismatches)


def format_report(result: ReviewEvalResult) -> str:
    lines = [
        f"Contract Review Eval ({result.total_docs} documents)",
        f"{'Code':<28} {'TP':>4} {'FP':>4} {'FN':>4} {'Prec':>7} {'Rec':>7} {'F1':>7}",
        "-" * 67,
    ]
    for code, m in result.per_code.items():
        lines.append(
            f"{code:<28} {m.tp:>4} {m.fp:>4} {m.fn:>4} {m.precision:>7.3f} {m.recall:>7.3f} {m.f1:>7.3f}"
        )
    ov = result.overall
    lines.append("-" * 67)
    lines.append(
        f"{ov.code:<28} {ov.tp:>4} {ov.fp:>4} {ov.fn:>4} {ov.precision:>7.3f} {ov.recall:>7.3f} {ov.f1:>7.3f}"
    )
    if result.mismatches:
        lines.append("")
        lines.append(f"Mismatches ({len(result.mismatches)}):")
        lines.extend(f"  - {item}" for item in result.mismatches)
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate deterministic contract_review checks.")
    parser.add_argument("--dir", type=Path, default=DEFAULT_GOLDEN_DIR, help="Path to review_golden directory")
    args = parser.parse_args()
    result = evaluate_review(args.dir)
    print(format_report(result))


if __name__ == "__main__":
    main()
