from app.models.case import CaseFact
from tests.api.test_case_review import _seed_doc
from tests.api.test_cases import attach, make_case
from tests.conftest import TestingSessionLocal


def test_ownership_isolation_across_library_cases_and_documents(client, other_client, anonymous_client):
    doc_id = _seed_doc(
        "secret_contract.pdf",
        "ДОГОВОР № 1\n01.03.2025\nБИН 050640001206\nСумма: 1 000 000 тенге.",
    )
    case_id = make_case(client, "Secret case")
    attach(client, case_id, doc_id)
    with TestingSessionLocal() as db:
        db.add(CaseFact(
            case_id=case_id, document_id=doc_id, key="due_date", value="2025-04-01",
            unit="", quote="01.04.2025", page=1, chunk_index=0, text_matched=True, value_checked=True,
        ))
        db.commit()

    # 1. Documents routes: other_client gets 404 and sees nothing in list
    assert other_client.get("/api/documents").json() == []
    for method, path, kwargs in [
        ("GET", f"/api/documents/{doc_id}", {}),
        ("POST", f"/api/documents/{doc_id}/analyze", {}),
        ("POST", f"/api/documents/{doc_id}/summarize", {}),
        ("POST", f"/api/documents/{doc_id}/content-review", {"json": {"mode": "quick"}}),
        ("POST", f"/api/documents/{doc_id}/layout-review", {"json": {}}),
        ("POST", f"/api/documents/{doc_id}/ask", {"json": {"question": "What?", "history": []}}),
        ("GET", f"/api/documents/{doc_id}/download", {}),
        ("DELETE", f"/api/documents/{doc_id}", {}),
        ("GET", f"/api/documents/{doc_id}/review", {}),
    ]:
        res = other_client.request(method, path, **kwargs)
        assert res.status_code == 404, f"{method} {path} returned {res.status_code}: {res.text}"
        anon_res = anonymous_client.request(method, path, **kwargs)
        assert anon_res.status_code == 401, f"anon {method} {path} returned {anon_res.status_code}"

    # 2. Library routes: other_client cannot pseudonymize or ask over owner's documents
    assert other_client.post(f"/api/library/pseudonymize/{doc_id}").status_code == 404
    ask_res = other_client.post("/api/library/ask", json={"question": "What?", "document_ids": [doc_id]})
    assert ask_res.status_code in (400, 404)
    assert "secret_contract" not in ask_res.text
    assert "050640001206" not in ask_res.text

    # 3. Cases routes: other_client gets 404 on every case route and empty lists
    assert other_client.get("/api/cases").json() == []
    assert other_client.get("/api/cases/deadlines").json() == []

    other_case_id = make_case(other_client, "Other user's case")
    assert other_client.post(f"/api/cases/{other_case_id}/documents", json={"document_id": doc_id}).status_code == 404

    for method, path, kwargs in [
        ("GET", f"/api/cases/{case_id}", {}),
        ("DELETE", f"/api/cases/{case_id}", {}),
        ("POST", f"/api/cases/{case_id}/documents", {"json": {"document_id": doc_id}}),
        ("DELETE", f"/api/cases/{case_id}/documents/{doc_id}", {}),
        ("POST", f"/api/cases/{case_id}/documents/{doc_id}/extract", {}),
        ("GET", f"/api/cases/{case_id}/review", {}),
        ("GET", f"/api/cases/{case_id}/report?format=md", {}),
        ("GET", f"/api/cases/{case_id}/report?format=html", {}),
        ("POST", f"/api/cases/{case_id}/ask", {"json": {"question": "What?"}}),
    ]:
        res = other_client.request(method, path, **kwargs)
        assert res.status_code == 404, f"{method} {path} returned {res.status_code}: {res.text}"
        anon_res = anonymous_client.request(method, path, **kwargs)
        assert anon_res.status_code == 401, f"anon {method} {path} returned {anon_res.status_code}"
