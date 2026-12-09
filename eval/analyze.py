"""Group extraction errors of a saved run by cause.

    python -m eval.analyze eval/runs/baseline.json [--examples 3]

Each required golden term ends in exactly one outcome; each wrong prediction is listed once.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path

from app.schemas.case import DATE_KEYS
from app.services.ai.term_values import format_number, parse_date, parse_number
from eval.golden_set import GOLDEN_DIR, load_golden

CAUSE_GROUP = {
    "ok": "ok",
    "normalization": "нормализация",
    "value_not_in_quote": "формат (проверка значения в цитате)",
    "quote_not_in_text": "формат (цитата изменена)",
    "wrong_value": "путаница с ловушкой",
    "missed": "пропуск",
    "model_error": "сбой модели/JSON",
    "invented_term": "галлюцинация (условия нет)",
    "fabricated_quote": "галлюцинация (цитаты нет)",
}


def robust_value(key: str, raw: str) -> str | None:
    if key in DATE_KEYS:
        parsed = parse_date(raw)
        return parsed.isoformat() if parsed else None
    number = parse_number(raw)
    return format_number(number) if number is not None else None


def classify_run(run: dict, documents) -> dict:
    outcomes: list[dict] = []
    wrong: list[dict] = []
    for document in documents:
        result = run["results"].get(document.id)
        if result is None:
            continue
        predictions = result["predictions"]
        raw_by_key = defaultdict(list)
        for raw in result.get("raw", []):
            if "key" in raw:
                raw_by_key[raw["key"]].append(raw)
        for term in document.terms:
            if term.optional:
                continue
            same_key = [p for p in predictions if p["key"] == term.key]
            exact = [p for p in same_key if p["value"] == term.value]
            if any(p["reliable"] for p in exact):
                cause = "ok"
            elif exact:
                cause = "value_not_in_quote" if any(p["text_matched"] for p in exact) else "quote_not_in_text"
            elif any(robust_value(term.key, raw["value"]) == term.value for raw in raw_by_key[term.key]):
                cause = "normalization"
            elif same_key:
                cause = "wrong_value"
            elif result.get("error"):
                cause = "model_error"
            else:
                cause = "missed"
            outcomes.append({"document": document.id, "key": term.key, "gold": term.value, "cause": cause,
                             "tags": document.tags, "language": document.language,
                             "predicted": [(p["value"], p["quote"][:90]) for p in same_key][:2]})
        for p in predictions:
            if p["value"] in document.acceptable(p["key"]):
                continue
            if not document.acceptable(p["key"]):
                cause = "invented_term"
            elif not p["text_matched"]:
                cause = "fabricated_quote"
            else:
                cause = "wrong_value"
            wrong.append({"document": document.id, "key": p["key"], "value": p["value"], "reliable": p["reliable"],
                          "cause": cause, "quote": p["quote"][:120], "gold": sorted(document.acceptable(p["key"]))})
    return {"terms": outcomes, "wrong_predictions": wrong}


def render(analysis: dict, examples: int) -> str:
    terms, wrong = analysis["terms"], analysis["wrong_predictions"]
    lines = [f"### Golden terms ({len(terms)}): outcome by cause", "", "| cause | group | count | share |", "|---|---|---|---|"]
    counts = Counter(item["cause"] for item in terms)
    for cause, count in counts.most_common():
        lines.append(f"| {cause} | {CAUSE_GROUP[cause]} | {count} | {count / len(terms):.0%} |")
    lines += ["", "### Failed terms by document trait", "", "| trait | failed / total |", "|---|---|"]
    traits = defaultdict(lambda: [0, 0])
    for item in terms:
        for trait in item["tags"] + [f"lang:{item['language']}"]:
            traits[trait][1] += 1
            traits[trait][0] += item["cause"] != "ok"
    for trait, (failed, total) in sorted(traits.items(), key=lambda kv: -kv[1][0] / kv[1][1]):
        lines.append(f"| {trait} | {failed}/{total} |")
    lines += ["", f"### Wrong predictions ({len(wrong)})", "", "| cause | count | of them reliable |", "|---|---|---|"]
    for cause, count in Counter(item["cause"] for item in wrong).most_common():
        reliable = sum(1 for item in wrong if item["cause"] == cause and item["reliable"])
        lines.append(f"| {cause} | {count} | {reliable} |")
    if examples:
        lines += ["", "### Examples", ""]
        shown = Counter()
        for item in terms:
            if item["cause"] != "ok" and shown[item["cause"]] < examples:
                shown[item["cause"]] += 1
                lines.append(f"- term `{item['cause']}` {item['document']}/{item['key']}: gold {item['gold']}, "
                             f"predicted {item['predicted']}")
        for item in wrong:
            if shown["fp:" + item["cause"]] < examples:
                shown["fp:" + item["cause"]] += 1
                lines.append(f"- prediction `{item['cause']}` {item['document']}/{item['key']} = {item['value']} "
                             f"(reliable={item['reliable']}, gold {item['gold']}): «{item['quote']}»")
    return "\n".join(lines) + "\n"


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run")
    parser.add_argument("--examples", type=int, default=3)
    parser.add_argument("--golden", default=str(GOLDEN_DIR))
    args = parser.parse_args(argv)
    run = json.loads(Path(args.run).read_text(encoding="utf-8"))
    documents = load_golden(Path(args.golden), set(run["meta"]["documents"]))
    print(render(classify_run(run, documents), args.examples))


if __name__ == "__main__":
    main()
