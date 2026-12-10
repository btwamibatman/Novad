from types import SimpleNamespace

from app.services.documents.contract_review import review_chunks
from eval.review_eval import ALL_CODES, evaluate_review


def test_review_golden_set_precision_and_recall():
    result = evaluate_review()
    assert result.total_docs >= 20
    for code in ALL_CODES:
        metrics = result.per_code[code]
        assert metrics.tp >= 2, f"Expected >=2 positive cases for {code}"
        assert metrics.precision == 1.0, f"False positives for {code}: {result.mismatches}"
        assert metrics.recall == 1.0, f"False negatives for {code}: {result.mismatches}"
    assert result.overall.precision == 1.0
    assert result.overall.recall == 1.0


def test_review_handles_empty_ocr_garbage_and_large_input():
    assert review_chunks([SimpleNamespace(chunk_index=0, page_number=1, text="")]) == {
        "kind": "other",
        "findings": [],
    }
    garbage = review_chunks([SimpleNamespace(chunk_index=0, page_number=1, text="№;%:?*()_+\n12..34..56\n| | | |")])
    assert garbage["kind"] == "other"
    assert garbage["findings"] == []

    huge_text = "ДОГОВОР № 1\n1. Оплата 1000 тенге.\n" * 2000
    huge_res = review_chunks([SimpleNamespace(chunk_index=0, page_number=1, text=huge_text)])
    assert huge_res["kind"] == "contract"
