import json
import re

from app.services.ai.provider import AIGenerationResult
from app.services.case_extraction_jobs import run_next_case_extraction
from tests.conftest import TestingSessionLocal
from tests.api.test_library import chunk_index_of, process
from tests.documents.test_identifiers import valid_bin, valid_iin


def make_case(client, name="Supply contract") -> int:
    response = client.post("/api/cases", json={"name": name})
    assert response.status_code == 201
    return response.json()["id"]


def attach(client, case_id: int, document_id: int) -> dict:
    response = client.post(f"/api/cases/{case_id}/documents", json={"document_id": document_id})
    assert response.status_code == 200
    return response.json()


def extract(client, case_id: int, document_id: int) -> dict:
    """Queue extraction, let the worker run it, return the case as the UI would poll it."""
    response = client.post(f"/api/cases/{case_id}/documents/{document_id}/extract")
    assert response.status_code == 202, response.text
    assert response.json()["documents"]
    while run_next_case_extraction(TestingSessionLocal):
        pass
    return client.get(f"/api/cases/{case_id}").json()


def fake_facts(monkeypatch, facts_by_marker: dict[str, list[dict]]):
    """Return the facts registered for whichever document text is in the prompt."""
    def generate(self, prompt, **kwargs):
        for marker, facts in facts_by_marker.items():
            if marker in prompt:
                payload = [{**fact, "chunk_index": chunk_index_of(prompt, marker)} for fact in facts]
                return AIGenerationResult(text=json.dumps({"facts": payload}), model="test-local")
        return AIGenerationResult(text=json.dumps({"facts": []}), model="test-local")

    monkeypatch.setattr("app.services.ollama_provider.OllamaProvider.generate_structured", generate)


def test_case_lifecycle_and_ownership(client, other_client, analysis_runner):
    doc = process(client, analysis_runner, "contract.pdf", "Supply contract between two companies.")
    foreign = process(other_client, analysis_runner, "foreign.pdf", "Somebody else's private document text.")
    case_id = make_case(client)

    assert attach(client, case_id, doc)["documents"][0]["filename"] == "contract.pdf"
    assert attach(client, case_id, doc)["documents"].__len__() == 1  # adding twice is harmless
    assert client.post(f"/api/cases/{case_id}/documents", json={"document_id": foreign}).status_code == 404
    assert other_client.get(f"/api/cases/{case_id}").status_code == 404
    assert other_client.delete(f"/api/cases/{case_id}").status_code == 404
    assert [c["documents_count"] for c in client.get("/api/cases").json()] == [1]

    assert client.delete(f"/api/cases/{case_id}/documents/{doc}").json()["documents"] == []
    assert client.delete(f"/api/cases/{case_id}").status_code == 204
    assert client.get(f"/api/cases/{case_id}").status_code == 404


def test_deleting_a_document_removes_it_from_cases(client, analysis_runner):
    doc = process(client, analysis_runner, "a.pdf", "Contract text that is long enough to read.")
    case_id = make_case(client)
    attach(client, case_id, doc)
    assert client.delete(f"/api/documents/{doc}").status_code == 204
    assert client.get(f"/api/cases/{case_id}").json()["documents"] == []


def test_contradiction_between_documents_is_found_and_unverified_values_are_not(
    client, analysis_runner, monkeypatch
):
    contract = process(client, analysis_runner, "contract.pdf",
                       "Payment within 30 days. Signed on 15 March 2026.")
    invoice = process(client, analysis_runner, "invoice.pdf",
                      "Invoice: payment within 45 days. Sum 1 500 000 KZT.")
    case_id = make_case(client)
    attach(client, case_id, contract)
    attach(client, case_id, invoice)
    fake_facts(monkeypatch, {
        "Payment within 30": [
            {"key": "payment_term_days", "value": "30", "unit": "days", "quote": "within 30 days"},
            {"key": "contract_date", "value": "2026-03-15", "unit": "", "quote": "15 March 2026"},
        ],
        "Invoice: payment": [
            {"key": "payment_term_days", "value": "45", "unit": "days", "quote": "within 45 days"},
            {"key": "total_amount", "value": "1500000", "unit": "KZT", "quote": "1 500 000 KZT"},
            # The model misreads the number: the quote is real, but it does not contain 90.
            {"key": "total_amount", "value": "90", "unit": "KZT", "quote": "1 500 000 KZT"},
            # The model invents a quote that is not in the document.
            {"key": "delivery_date", "value": "2026-04-01", "unit": "", "quote": "delivery on 1 April 2026"},
        ],
    })

    for document_id in (contract, invoice):
        detail = extract(client, case_id, document_id)

    contradiction = next(item for item in detail["contradictions"] if item["key"] == "payment_term_days")
    assert {(v["value"], v["document_name"]) for v in contradiction["values"]} == {
        ("30", "contract.pdf"), ("45", "invoice.pdf")}
    assert all(item["key"] != "total_amount" for item in detail["contradictions"])
    reliable = {(f["key"], f["value"]): f["reliable"] for f in detail["facts"]}
    assert reliable[("total_amount", "1500000")] is True
    assert reliable[("total_amount", "90")] is False
    assert reliable[("delivery_date", "2026-04-01")] is False
    assert [entry["date"] for entry in detail["timeline"]] == ["2026-03-15"]
    assert all(doc["facts_extracted"] for doc in detail["documents"])


def test_extracting_again_replaces_previous_facts(client, analysis_runner, monkeypatch):
    doc = process(client, analysis_runner, "c.pdf", "Payment within 30 days after delivery.")
    case_id = make_case(client)
    attach(client, case_id, doc)
    fake_facts(monkeypatch, {"Payment within 30": [
        {"key": "payment_term_days", "value": "30", "unit": "days", "quote": "within 30 days"}]})
    for _ in range(2):
        detail = extract(client, case_id, doc)
    assert len(detail["facts"]) == 1
    assert detail["documents"][0]["extract_status"] == "done"


def test_extract_rejects_documents_outside_the_case(client, analysis_runner):
    inside = process(client, analysis_runner, "in.pdf", "Document inside the case with readable text.")
    outside = process(client, analysis_runner, "out.pdf", "Document outside the case with readable text.")
    case_id = make_case(client)
    attach(client, case_id, inside)
    assert client.post(f"/api/cases/{case_id}/documents/{outside}/extract").status_code == 404


def test_parties_are_validated_and_matched_across_documents(client, analysis_runner):
    iin, company = valid_iin(), valid_bin()
    first = process(client, analysis_runner, "contract.pdf", f"Supplier BIN {company}, signed by IIN {iin}.")
    second = process(client, analysis_runner, "invoice.pdf", f"Invoice for BIN {company}. Fake id 123456789012.")
    case_id = make_case(client)
    attach(client, case_id, first)
    attach(client, case_id, second)

    parties = client.get(f"/api/cases/{case_id}").json()["parties"]

    by_number = {party["number"]: party for party in parties}
    assert set(by_number) == {iin, company}
    assert by_number[company]["kind"] == "BIN"
    assert {doc["filename"] for doc in by_number[company]["documents"]} == {"contract.pdf", "invoice.pdf"}
    assert [doc["filename"] for doc in by_number[iin]["documents"]] == ["contract.pdf"]


def test_case_question_only_searches_case_documents(client, analysis_runner, monkeypatch):
    inside = process(client, analysis_runner, "in.pdf", "Inside document about wheat shipments.")
    process(client, analysis_runner, "out.pdf", "Outside document about copper shipments.")
    case_id = make_case(client)
    attach(client, case_id, inside)
    seen: list[str] = []

    def generate(self, prompt, **kwargs):
        seen.append(prompt)
        return AIGenerationResult(text=json.dumps({"conclusions": [], "limitations": []}), model="test-local")

    monkeypatch.setattr("app.services.ollama_provider.OllamaProvider.generate_structured", generate)
    response = client.post(f"/api/cases/{case_id}/ask", json={"question": "What is shipped?"})

    assert response.status_code == 200
    assert "wheat" in seen[0] and "copper" not in seen[0]
    empty_case = make_case(client, "Empty")
    assert client.post(f"/api/cases/{empty_case}/ask", json={"question": "Anything?"}).status_code == 400


def test_document_review_reports_problems_and_respects_ownership(client, other_client, analysis_runner):
    doc = process(client, analysis_runner, "contract.pdf", "Supply contract. Seller company BIN 040540052602.")
    response = client.get(f"/api/documents/{doc}/review")
    assert response.status_code == 200
    body = response.json()
    assert body["kind"] == "contract"
    assert [f["code"] for f in body["findings"] if f["severity"] == "high"] == ["invalid_identifier"]
    assert "identifiers" in body["checks"]
    assert other_client.get(f"/api/documents/{doc}/review").status_code == 404
