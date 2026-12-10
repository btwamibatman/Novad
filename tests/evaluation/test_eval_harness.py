from datetime import date
from decimal import Decimal

import pytest

from app.schemas.case import DATE_KEYS
from app.services.ai.grounded import normalize_quote
from app.services.ai.provider import AIGenerationResult, AIProviderError
from app.services.documents.identifiers import classify
from eval.cassette import CassetteMiss, CassetteProvider
from eval.golden_set import document_chunks, load_golden
from eval.metrics import compare_sets, expected_contradictions, score

GOLDEN = load_golden()


def perfect_predictions(document, reliable=True):
    return [{"key": t.key, "value": t.value, "unit": t.unit, "quote": t.quote, "page": 1,
             "chunk_index": 0, "text_matched": reliable, "value_checked": reliable, "reliable": reliable}
            for t in document.terms if not t.optional]


def test_golden_set_is_large_enough_and_ids_are_unique():
    assert len(GOLDEN) >= 20
    assert len({d.id for d in GOLDEN}) == len(GOLDEN)
    assert {d.language for d in GOLDEN} >= {"ru", "kk"}


@pytest.mark.parametrize("document", GOLDEN, ids=lambda d: d.id)
def test_golden_annotations_are_consistent(document):
    text = normalize_quote(document.text)
    for term in document.terms:
        assert normalize_quote(term.quote) in text, term.quote
        if term.key in DATE_KEYS:
            assert date.fromisoformat(term.value).isoformat() == term.value
        else:
            assert f"{Decimal(term.value).normalize():f}" == term.value
    for party in document.parties:
        assert classify(party["number"]) == party["kind"]
    assert document_chunks(document), "document must produce chunks"


def test_compare_sets_counts_optional_values_as_neither_hit_nor_miss():
    counts = compare_sets({"10", "5", "7"}, required={"10"}, acceptable={"5"})
    assert (counts.tp, counts.fp, counts.fn) == (1, 1, 0)


def test_perfect_predictions_score_one_and_find_every_contradiction():
    results = {d.id: {"predictions": perfect_predictions(d), "seconds": 1.0, "error": None} for d in GOLDEN}
    metrics = score(GOLDEN, results)
    assert metrics["terms"]["overall"]["reliable"]["f1"] == 1.0
    assert metrics["hallucination_rate"] == 0.0
    assert metrics["timeline"]["f1"] == 1.0
    assert metrics["contradictions"]["f1"] == 1.0
    assert "A/total_amount" in metrics["contradictions"]["expected"]
    assert "C/contract_date" in metrics["contradictions"]["expected"]
    assert "D/total_amount" not in metrics["contradictions"]["expected"]


def test_unreliable_predictions_count_for_all_but_not_for_reliable_level():
    results = {d.id: {"predictions": perfect_predictions(d, reliable=False), "seconds": 1.0, "error": None}
               for d in GOLDEN}
    metrics = score(GOLDEN, results)
    assert metrics["terms"]["overall"]["all"]["recall"] == 1.0
    assert metrics["terms"]["overall"]["reliable"]["recall"] == 0.0
    assert metrics["reliable_rate"] == 0.0
    assert metrics["quote_not_found_rate"] == 1.0
    assert metrics["timeline"]["recall"] == 0.0


def test_invented_and_wrong_reliable_values_are_counted():
    document = next(d for d in GOLDEN if d.id == "f1_nda_ru")
    invented = {"key": "total_amount", "value": "1000000", "unit": "KZT", "quote": "1 000 000 (один миллион) тенге",
                "page": 1, "chunk_index": 0, "text_matched": True, "value_checked": True, "reliable": True}
    results = {document.id: {"predictions": perfect_predictions(document) + [invented], "seconds": 2.0, "error": None}}
    metrics = score([document], results)
    assert metrics["invented_term_rate"] == 0.5
    assert metrics["reliable_but_wrong_rate"] == 0.5
    assert metrics["terms"]["per_key"]["reliable"]["total_amount"]["fp"] == 1


def test_case_with_equal_amounts_has_no_expected_amount_contradiction():
    case = [d for d in GOLDEN if d.case == "D"]
    assert ("D", "total_amount") not in expected_contradictions(case)


def test_failed_documents_are_reported():
    document = GOLDEN[0]
    metrics = score([document], {document.id: {"predictions": [], "seconds": None, "error": "boom"}})
    assert metrics["failed_documents"] == [{"document": document.id, "error": "boom"}]
    assert metrics["terms"]["overall"]["all"]["recall"] == 0.0


class FakeModel:
    def __init__(self):
        self.calls = 0

    def generate_structured(self, prompt, **kwargs):
        self.calls += 1
        if "fail" in prompt:
            raise AIProviderError("model down")
        return AIGenerationResult(text='{"facts": []}', model="fake", usage={})


def test_cassette_records_and_replays_answers_and_errors(tmp_path):
    path = tmp_path / "run.jsonl"
    recorder = CassetteProvider("record", "fake", path, FakeModel())
    recorder.start_document("doc")
    assert recorder.generate_structured("prompt one", max_output_tokens=10).text == '{"facts": []}'
    with pytest.raises(AIProviderError):
        recorder.generate_structured("please fail", max_output_tokens=10)

    replay = CassetteProvider("replay", "fake", path)
    replay.start_document("doc")
    assert replay.generate_structured("prompt one", max_output_tokens=10).text == '{"facts": []}'
    with pytest.raises(AIProviderError, match="model down"):
        replay.generate_structured("please fail", max_output_tokens=10)
    with pytest.raises(CassetteMiss):
        replay.generate_structured("changed prompt", max_output_tokens=10)
    other_model = CassetteProvider("replay", "other", path)
    with pytest.raises(CassetteMiss):
        other_model.generate_structured("prompt one", max_output_tokens=10)
