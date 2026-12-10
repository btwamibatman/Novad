"""Score extraction results against the golden set. Pure functions: no model, no database."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from statistics import mean, median
from types import SimpleNamespace

from app.schemas.case import DATE_KEYS
from app.services.documents.case_analysis import build_contradictions
from app.services.documents.identifiers import find_identifiers
from eval.golden_set import FACT_KEYS, GoldDocument


@dataclass
class Counts:
    tp: int = 0
    fp: int = 0
    fn: int = 0

    def add(self, other: "Counts") -> None:
        self.tp, self.fp, self.fn = self.tp + other.tp, self.fp + other.fp, self.fn + other.fn

    def as_dict(self) -> dict:
        precision = self.tp / (self.tp + self.fp) if self.tp + self.fp else None
        recall = self.tp / (self.tp + self.fn) if self.tp + self.fn else None
        f1 = (2 * precision * recall / (precision + recall)
              if precision is not None and recall is not None and precision + recall else
              (0.0 if precision is not None or recall is not None else None))
        return {"tp": self.tp, "fp": self.fp, "fn": self.fn,
                "precision": _round(precision), "recall": _round(recall), "f1": _round(f1)}


def _round(value: float | None) -> float | None:
    return None if value is None else round(value, 4)


def _ratio(part: int, whole: int) -> float | None:
    return _round(part / whole) if whole else None


def compare_sets(predicted: set, required: set, acceptable: set | None = None) -> Counts:
    """TP: required and predicted. FP: predicted, not acceptable. FN: required, not predicted."""
    acceptable = required | (acceptable or set())
    return Counts(tp=len(predicted & required), fp=len(predicted - acceptable), fn=len(required - predicted))


def term_counts(document: GoldDocument, predictions: list[dict], key: str, reliable_only: bool) -> Counts:
    values = {p["value"] for p in predictions if p["key"] == key and (p["reliable"] or not reliable_only)}
    return compare_sets(values, document.required(key), document.acceptable(key))


def _case_contradictions(items: list[dict]) -> set[str]:
    """Run the product's own rule; it wants integer document ids."""
    numbers = {name: index for index, name in enumerate(sorted({item["document_id"] for item in items}))}
    facts = [SimpleNamespace(id=index, text_matched=True, value_checked=True,
                             **{**item, "document_id": numbers[item["document_id"]]})
             for index, item in enumerate(items)]
    names = {number: name for name, number in numbers.items()}
    return {contradiction.key for contradiction in build_contradictions(facts, names)}


def expected_contradictions(documents: list[GoldDocument]) -> set[tuple[str, str]]:
    by_case = defaultdict(list)
    for document in documents:
        by_case[document.case].extend(
            {"key": t.key, "value": t.value, "unit": t.unit, "document_id": document.id,
             "page": None, "quote": t.quote} for t in document.terms if not t.optional)
    return {(case, key) for case, items in by_case.items() for key in _case_contradictions(items)}


def predicted_contradictions(documents: list[GoldDocument], results: dict[str, dict]) -> set[tuple[str, str]]:
    by_case = defaultdict(list)
    for document in documents:
        for p in results[document.id]["predictions"]:
            if p["reliable"]:
                by_case[document.case].append({
                    "key": p["key"], "value": p["value"], "unit": p["unit"], "document_id": document.id,
                    "page": p.get("page"), "quote": p["quote"]})
    return {(case, key) for case, items in by_case.items() for key in _case_contradictions(items)}


def score(documents: list[GoldDocument], results: dict[str, dict]) -> dict:
    """`results[doc_id]` = {"predictions": [...], "seconds": float, "error": str|None}."""
    per_key = {level: {key: Counts() for key in FACT_KEYS} for level in ("all", "reliable")}
    per_tag: dict[str, Counts] = defaultdict(Counts)
    per_language: dict[str, Counts] = defaultdict(Counts)
    predictions_total = reliable_total = invented = quote_missing = hallucinated = reliable_wrong = 0
    duplicates = 0
    timeline_gold, timeline_pred, timeline_acceptable = set(), set(), set()
    parties = Counts()
    seconds, failed = [], []

    for document in documents:
        result = results.get(document.id, {"predictions": [], "seconds": None, "error": "not run"})
        predictions = result["predictions"]
        if result.get("error"):
            failed.append({"document": document.id, "error": result["error"]})
        if result.get("seconds") is not None:
            seconds.append(result["seconds"])
        doc_counts = Counts()
        for key in FACT_KEYS:
            for level in ("all", "reliable"):
                counts = term_counts(document, predictions, key, reliable_only=level == "reliable")
                per_key[level][key].add(counts)
                if level == "reliable":
                    doc_counts.add(counts)
        for tag in document.tags or ["untagged"]:
            per_tag[tag].add(doc_counts)
        per_language[document.language].add(doc_counts)

        seen = set()
        for p in predictions:
            predictions_total += 1
            reliable_total += bool(p["reliable"])
            no_term = not document.acceptable(p["key"])
            invented += no_term
            quote_missing += not p["text_matched"]
            hallucinated += no_term or not p["text_matched"]
            reliable_wrong += bool(p["reliable"] and p["value"] not in document.acceptable(p["key"]))
            duplicates += (p["key"], p["value"]) in seen
            seen.add((p["key"], p["value"]))
            if p["reliable"] and p["key"] in DATE_KEYS:
                timeline_pred.add((document.id, p["key"], p["value"]))
        timeline_gold |= {(document.id, t.key, t.value) for t in document.terms
                          if t.key in DATE_KEYS and not t.optional}
        timeline_acceptable |= {(document.id, t.key, t.value) for t in document.terms if t.key in DATE_KEYS}

        gold_parties = {party["number"] for party in document.parties}
        found_parties = {item.number for item in find_identifiers(document.text)}
        parties.add(compare_sets(found_parties, gold_parties))

    overall = {level: Counts() for level in per_key}
    for level, keys in per_key.items():
        for counts in keys.values():
            overall[level].add(counts)
    gold_contradictions = expected_contradictions(documents)
    pred_contradictions = predicted_contradictions(
        documents, {d.id: results.get(d.id, {"predictions": []}) for d in documents})
    return {
        "documents": len(documents),
        "failed_documents": failed,
        "terms": {
            "overall": {level: counts.as_dict() for level, counts in overall.items()},
            "per_key": {level: {key: c.as_dict() for key, c in keys.items()} for level, keys in per_key.items()},
            "per_tag_reliable": {tag: c.as_dict() for tag, c in sorted(per_tag.items())},
            "per_language_reliable": {lang: c.as_dict() for lang, c in sorted(per_language.items())},
        },
        "predictions": predictions_total,
        "reliable_rate": _ratio(reliable_total, predictions_total),
        "hallucination_rate": _ratio(hallucinated, predictions_total),
        "invented_term_rate": _ratio(invented, predictions_total),
        "quote_not_found_rate": _ratio(quote_missing, predictions_total),
        "reliable_but_wrong_rate": _ratio(reliable_wrong, reliable_total),
        "duplicate_predictions": duplicates,
        "timeline": compare_sets(timeline_pred, timeline_gold, timeline_acceptable).as_dict(),
        "contradictions": {
            **compare_sets(pred_contradictions, gold_contradictions).as_dict(),
            "expected": sorted("/".join(item) for item in gold_contradictions),
            "found": sorted("/".join(item) for item in pred_contradictions),
        },
        "parties": parties.as_dict(),
        "seconds_per_document": {
            "mean": _round(mean(seconds)) if seconds else None,
            "median": _round(median(seconds)) if seconds else None,
            "max": _round(max(seconds)) if seconds else None,
        },
    }


def _fmt(value) -> str:
    return "—" if value is None else (f"{value:.2f}" if isinstance(value, float) else str(value))


def render_table(metrics: dict, title: str = "") -> str:
    lines = [f"## {title}" if title else "", "",
             "| term | P (all) | R (all) | F1 (all) | P (reliable) | R (reliable) | F1 (reliable) |",
             "|---|---|---|---|---|---|---|"]
    rows = list(FACT_KEYS) + ["overall"]
    for key in rows:
        a = metrics["terms"]["overall"]["all"] if key == "overall" else metrics["terms"]["per_key"]["all"][key]
        r = (metrics["terms"]["overall"]["reliable"] if key == "overall"
             else metrics["terms"]["per_key"]["reliable"][key])
        name = f"**{key}**" if key == "overall" else key
        lines.append(f"| {name} | {_fmt(a['precision'])} | {_fmt(a['recall'])} | {_fmt(a['f1'])} | "
                     f"{_fmt(r['precision'])} | {_fmt(r['recall'])} | {_fmt(r['f1'])} |")
    t, c, p, s = metrics["timeline"], metrics["contradictions"], metrics["parties"], metrics["seconds_per_document"]
    lines += [
        "",
        f"- predictions: {metrics['predictions']}, reliable rate: {_fmt(metrics['reliable_rate'])}, "
        f"hallucination rate: {_fmt(metrics['hallucination_rate'])} "
        f"(invented term {_fmt(metrics['invented_term_rate'])}, quote not found {_fmt(metrics['quote_not_found_rate'])}), "
        f"reliable but wrong: {_fmt(metrics['reliable_but_wrong_rate'])}",
        f"- timeline P/R/F1: {_fmt(t['precision'])}/{_fmt(t['recall'])}/{_fmt(t['f1'])}; "
        f"contradictions P/R/F1: {_fmt(c['precision'])}/{_fmt(c['recall'])}/{_fmt(c['f1'])} "
        f"(found {c['found']}, expected {c['expected']})",
        f"- parties (IIN/BIN) P/R/F1: {_fmt(p['precision'])}/{_fmt(p['recall'])}/{_fmt(p['f1'])}",
        f"- seconds/doc mean {_fmt(s['mean'])}, median {_fmt(s['median'])}, max {_fmt(s['max'])}; "
        f"failed documents: {len(metrics['failed_documents'])}",
    ]
    return "\n".join(lines).strip() + "\n"


HEADLINE = [
    ("F1 all", lambda m: m["terms"]["overall"]["all"]["f1"]),
    ("F1 reliable", lambda m: m["terms"]["overall"]["reliable"]["f1"]),
    ("P reliable", lambda m: m["terms"]["overall"]["reliable"]["precision"]),
    ("R reliable", lambda m: m["terms"]["overall"]["reliable"]["recall"]),
    ("reliable rate", lambda m: m["reliable_rate"]),
    ("hallucination", lambda m: m["hallucination_rate"]),
    ("reliable but wrong", lambda m: m["reliable_but_wrong_rate"]),
    ("timeline F1", lambda m: m["timeline"]["f1"]),
    ("contradictions F1", lambda m: m["contradictions"]["f1"]),
    ("s/doc", lambda m: m["seconds_per_document"]["mean"]),
    ("failed docs", lambda m: len(m["failed_documents"])),
]


def render_comparison(runs: list[tuple[str, dict]]) -> str:
    lines = ["| metric | " + " | ".join(name for name, _ in runs) + " |",
             "|---|" + "---|" * len(runs)]
    for label, getter in HEADLINE:
        lines.append(f"| {label} | " + " | ".join(_fmt(getter(m)) for _, m in runs) + " |")
    for key in FACT_KEYS:
        lines.append(f"| F1 reliable: {key} | " + " | ".join(
            _fmt(m["terms"]["per_key"]["reliable"][key]["f1"]) for _, m in runs) + " |")
    return "\n".join(lines) + "\n"
