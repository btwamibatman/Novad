import io
from datetime import date

from docx import Document as WordDocument

from app.api.routes.cases import get_today_date
from app.main import app
from app.services.ai.provider import AIProviderError
from app.services.case_extraction_jobs import run_next_case_extraction
from tests.api.test_cases import attach, extract, fake_facts, make_case
from tests.api.test_library import process
from tests.conftest import TestingSessionLocal


def _case_with_doc(client, analysis_runner, text="Delivery by 2026-12-20. Payment within 30 days."):
    doc = process(client, analysis_runner, "contract.pdf", text)
    case_id = make_case(client)
    attach(client, case_id, doc)
    return case_id, doc


def test_extraction_is_queued_and_reports_model_failure(client, analysis_runner, monkeypatch):
    case_id, doc = _case_with_doc(client, analysis_runner)

    def down(self, prompt, **kwargs):
        raise AIProviderError("Local AI is unavailable")

    monkeypatch.setattr("app.services.ollama_provider.OllamaProvider.generate_structured", down)
    queued = client.post(f"/api/cases/{case_id}/documents/{doc}/extract")
    assert queued.status_code == 202
    assert queued.json()["documents"][0]["extract_status"] == "pending"
    # asking again while queued does not create a second job
    assert client.post(f"/api/cases/{case_id}/documents/{doc}/extract").status_code == 202

    assert run_next_case_extraction(TestingSessionLocal) is True
    assert run_next_case_extraction(TestingSessionLocal) is False
    document = client.get(f"/api/cases/{case_id}").json()["documents"][0]
    assert document["extract_status"] == "failed"
    assert "unavailable" in document["extract_error"]


def test_manual_facts_validate_survive_reextraction_and_count_as_confirmed(client, analysis_runner, monkeypatch):
    case_id, doc = _case_with_doc(client, analysis_runner)
    fake_facts(monkeypatch, {"Payment within 30": [
        {"key": "payment_term_days", "value": "30", "unit": "days", "quote": "within 30 days"}]})
    detail = extract(client, case_id, doc)
    model_fact = detail["facts"][0]

    bad = client.post(f"/api/cases/{case_id}/facts", json={"document_id": doc, "key": "delivery_date", "value": "20.12.2026"})
    assert bad.status_code == 422
    added = client.post(f"/api/cases/{case_id}/facts", json={
        "document_id": doc, "key": "delivery_date", "value": "2026-12-20", "page": 1, "note": "п. 3.1 договора"})
    assert added.status_code == 201
    manual = next(f for f in added.json()["facts"] if f["manual"])
    assert manual["reliable"] is True and manual["quote"] == "п. 3.1 договора"
    assert [e["date"] for e in added.json()["timeline"]] == ["2026-12-20"]

    corrected = client.put(f"/api/cases/{case_id}/facts/{model_fact['id']}", json={
        "document_id": doc, "key": "payment_term_days", "value": "45", "unit": "days"}).json()
    assert {(f["value"], f["manual"]) for f in corrected["facts"]} == {("2026-12-20", True), ("45", True)}

    # the model runs again: the lawyer's corrections stay
    detail = extract(client, case_id, doc)
    assert sorted(f["value"] for f in detail["facts"]) == ["2026-12-20", "30", "45"]

    deleted = client.delete(f"/api/cases/{case_id}/facts/{manual['id']}").json()
    assert all(f["id"] != manual["id"] for f in deleted["facts"])


def test_facts_and_rename_are_owner_only(client, other_client, analysis_runner):
    case_id, doc = _case_with_doc(client, analysis_runner)
    fact = {"document_id": doc, "key": "total_amount", "value": "1 500 000,50", "unit": "KZT"}
    detail = client.post(f"/api/cases/{case_id}/facts", json=fact).json()
    assert detail["facts"][0]["value"] == "1500000.5"
    fact_id = detail["facts"][0]["id"]

    assert other_client.post(f"/api/cases/{case_id}/facts", json=fact).status_code == 404
    assert other_client.put(f"/api/cases/{case_id}/facts/{fact_id}", json=fact).status_code == 404
    assert other_client.delete(f"/api/cases/{case_id}/facts/{fact_id}").status_code == 404
    assert other_client.patch(f"/api/cases/{case_id}", json={"name": "x"}).status_code == 404

    assert client.patch(f"/api/cases/{case_id}", json={"name": "  Иск ТОО «Альфа»  "}).json()["name"] == "Иск ТОО «Альфа»"
    assert client.patch(f"/api/cases/{case_id}", json={"name": "   "}).status_code == 422


def test_deadlines_export_as_ics(client, analysis_runner):
    case_id, doc = _case_with_doc(client, analysis_runner)
    client.post(f"/api/cases/{case_id}/facts", json={
        "document_id": doc, "key": "delivery_date", "value": "2026-12-20", "note": "поставка, п. 3.1"})
    app.dependency_overrides[get_today_date] = lambda: date(2026, 12, 10)
    try:
        response = client.get("/api/cases/deadlines.ics")
    finally:
        app.dependency_overrides.pop(get_today_date, None)

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/calendar")
    body = response.text
    assert body.startswith("BEGIN:VCALENDAR\r\n") and body.endswith("END:VCALENDAR\r\n")
    assert "DTSTART;VALUE=DATE:20261220" in body
    assert "поставка\\, п. 3.1" in body  # commas escaped per RFC 5545
    assert all(len(line.encode("utf-8")) <= 75 for line in body.split("\r\n"))


def test_case_report_as_docx(client, analysis_runner):
    case_id, doc = _case_with_doc(client, analysis_runner)
    client.post(f"/api/cases/{case_id}/facts", json={"document_id": doc, "key": "contract_date", "value": "2026-03-15"})

    response = client.get(f"/api/cases/{case_id}/report?format=docx")
    assert response.status_code == 200
    assert "wordprocessingml" in response.headers["content-type"]
    text = "\n".join(p.text for p in WordDocument(io.BytesIO(response.content)).paragraphs)
    assert "Отчёт по делу: Supply contract" in text
    assert "2026-03-15" in text
