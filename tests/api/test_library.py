import json
import re

import pytest

from app.services.ai.provider import AIGenerationResult, AIProviderError
from app.services.pii_masking import PIIMaskingSession, RegexPIIRecognizer
from tests.helpers.pdf import make_pdf_with_text


def process(test_client, runner, name: str, text: str) -> int:
    response = test_client.post(
        "/api/documents/upload", files={"file": (name, make_pdf_with_text(text), "application/pdf")}
    )
    assert response.status_code == 201
    document_id = response.json()["id"]
    test_client.post(f"/api/documents/{document_id}/analyze")
    runner()
    return document_id


def chunk_index_of(prompt: str, needle: str) -> int:
    match = re.search(r"\[chunk (\d+)[^\]]*\]\n[^\n]*" + re.escape(needle), prompt)
    assert match, f"{needle!r} was not in the model context"
    return int(match.group(1))


def fake_model(monkeypatch, *, needle: str, observation: str, seen: list | None = None):
    def generate(self, prompt, **kwargs):
        if seen is not None:
            seen.append(prompt)
        return AIGenerationResult(text=json.dumps({
            "conclusions": [{"observation": observation, "citations": [
                {"chunk_index": chunk_index_of(prompt, needle), "quote": needle}]}],
            "limitations": [],
        }), model="test-local")

    monkeypatch.setattr("app.services.ollama_provider.OllamaProvider.generate_structured", generate)


def test_library_answer_cites_the_right_document(client, analysis_runner, monkeypatch):
    process(client, analysis_runner, "alpha.pdf", "Alpha supplier agreement with payment in thirty days.")
    beta_id = process(client, analysis_runner, "beta.pdf", "Beta lease agreement with monthly rent.")
    seen: list[str] = []
    fake_model(monkeypatch, needle="monthly rent", observation="The lease has monthly rent.", seen=seen)

    response = client.post("/api/library/ask", json={"question": "Which contract has rent?"})

    assert response.status_code == 200
    result = response.json()
    assert "Alpha supplier" in seen[0] and "Beta lease" in seen[0]
    assert "doc 1" in seen[0] and "doc 2" in seen[0]
    assert "alpha.pdf" not in seen[0] and "beta.pdf" not in seen[0]  # filenames stay out of the prompt
    citation = result["conclusions"][0]["citations"][0]
    assert citation["document_id"] == beta_id
    assert citation["document_name"] == "beta.pdf"
    assert citation["text_matched"] is True
    assert "beta.pdf" in result["answer"]
    assert {source["filename"] for source in result["sources"]} == {"alpha.pdf", "beta.pdf"}
    assert result["documents_searched"] == 2


def test_library_never_searches_another_users_documents(client, other_client, analysis_runner, monkeypatch):
    process(client, analysis_runner, "mine.pdf", "My own quarterly report about sales.")
    foreign_id = process(other_client, analysis_runner, "secret.pdf", "Confidential merger codename Falcon with partner Zorblax.")
    seen: list[str] = []
    fake_model(monkeypatch, needle="quarterly report", observation="A sales report.", seen=seen)

    response = client.post("/api/library/ask", json={"question": "What is Falcon?"})
    assert response.status_code == 200
    assert "Zorblax" not in seen[0] and "merger" not in seen[0]
    assert [source["filename"] for source in response.json()["sources"]] == ["mine.pdf"]

    # Naming a foreign document id explicitly must not reveal or search it either.
    only_foreign = client.post(
        "/api/library/ask", json={"question": "What is the merger?", "document_ids": [foreign_id]}
    )
    assert only_foreign.status_code == 400
    assert len(seen) == 1


def test_library_can_be_limited_to_selected_documents(client, analysis_runner, monkeypatch):
    first = process(client, analysis_runner, "one.pdf", "First document describing apples and their seasonal harvest.")
    process(client, analysis_runner, "two.pdf", "Second document describing oranges and their seasonal harvest.")
    seen: list[str] = []
    fake_model(monkeypatch, needle="apples", observation="Apples.", seen=seen)

    response = client.post("/api/library/ask", json={"question": "Fruit?", "document_ids": [first]})

    assert response.status_code == 200
    assert "oranges" not in seen[0]
    assert response.json()["documents_searched"] == 1


def test_library_requires_processed_documents_and_login(client, anonymous_client):
    assert client.post("/api/library/ask", json={"question": "Anything?"}).status_code == 400
    assert anonymous_client.post("/api/library/ask", json={"question": "Anything?"}).status_code == 401


def test_library_reports_provider_failure(client, analysis_runner, monkeypatch):
    process(client, analysis_runner, "a.pdf", "Some readable document text for the test.")

    def fail(*args, **kwargs):
        raise AIProviderError("Local AI is unavailable or timed out.")

    monkeypatch.setattr("app.services.ollama_provider.OllamaProvider.generate_structured", fail)
    response = client.post("/api/library/ask", json={"question": "What is here?"})
    assert response.status_code == 503


def test_library_pseudonymizes_the_prompt_and_restores_the_answer(client, analysis_runner, monkeypatch):
    process(client, analysis_runner, "a.pdf", "Write to user@example.kz about the invoice.")
    process(client, analysis_runner, "b.pdf", "Reminder sent to user@example.kz yesterday.")
    monkeypatch.setattr(
        "app.api.routes.library.PIIMaskingSession",
        lambda: PIIMaskingSession([RegexPIIRecognizer()], enabled=True),
    )
    seen: list[str] = []

    def generate(self, prompt, **kwargs):
        seen.append(prompt)
        token = re.search(r"\[EMAIL_\d+\]", prompt).group(0)
        return AIGenerationResult(text=json.dumps({
            "conclusions": [{"observation": f"Both documents mention {token}.", "citations": [
                {"chunk_index": chunk_index_of(prompt, "Write to"), "quote": f"Write to {token}"}]}],
            "limitations": [],
        }), model="test-local")

    monkeypatch.setattr("app.services.ollama_provider.OllamaProvider.generate_structured", generate)

    response = client.post(
        "/api/library/ask", json={"question": "Who is user@example.kz?", "pseudonymize": True}
    )

    assert response.status_code == 200
    assert "user@example.kz" not in seen[0]
    result = response.json()
    assert result["privacy_applied"] is True
    assert result["masked_entity_count"] == 1  # the same value gets the same placeholder across documents
    assert "Both documents mention user@example.kz." in result["answer"]
    assert result["conclusions"][0]["citations"][0]["quote"] == "Write to user@example.kz"
    assert "[EMAIL_" not in result["answer"]


def test_pseudonymize_document_round_trip(client, analysis_runner, monkeypatch):
    document_id = process(client, analysis_runner, "a.pdf", "Contact user@example.kz for the invoice.")
    with monkeypatch.context() as patch:
        patch.setattr(
            "app.api.routes.library.PIIMaskingSession",
            lambda: PIIMaskingSession([RegexPIIRecognizer()], enabled=True),
        )
        response = client.post(f"/api/library/pseudonymize/{document_id}")

    assert response.status_code == 200
    body = response.json()
    assert "user@example.kz" not in body["text"]
    assert body["entity_count"] == 1
    assert list(body["mapping"].values()) == ["user@example.kz"]
    restored = client.post("/api/library/restore", json={"text": body["text"], "mapping": body["mapping"]})
    assert restored.status_code == 200
    assert "user@example.kz" in restored.json()["text"]
    assert restored.json()["restored_count"] == 1


def test_pseudonymize_document_is_owner_only(client, other_client, analysis_runner):
    foreign_id = process(other_client, analysis_runner, "x.pdf", "Foreign document with some readable text.")
    assert client.post(f"/api/library/pseudonymize/{foreign_id}").status_code == 404


@pytest.mark.parametrize("mapping, text", [
    ({"[EMAIL_1]": "a@b.kz"}, "Hello [EMAIL_2]"),          # placeholder missing from the key
    ({"not-a-token": "a@b.kz"}, "Hello not-a-token"),      # malformed key
])
def test_restore_rejects_bad_input(client, mapping, text):
    response = client.post("/api/library/restore", json={"text": text, "mapping": mapping})
    assert response.status_code == 422


def test_library_retrieval_limits_chunks_per_document(client, analysis_runner, monkeypatch):
    import fitz

    def multipage_pdf(pages: list[str]) -> bytes:
        doc = fitz.open()
        for text in pages:
            page = doc.new_page()
            page.insert_text((72, 72), text)
        return doc.tobytes()

    doc1_pages = [f"Penalty clause {i} penalty rate penalty terms and conditions for late payment." for i in range(8)]
    doc2_pages = [
        "Penalty notice in second contract with detailed terms and conditions for late payment.",
        "Another penalty term in second contract with detailed terms and conditions for delay.",
    ]
    doc3_pages = ["Penalty addendum in third contract with detailed terms and conditions for late payment."]
    for name, pages in [("doc1.pdf", doc1_pages), ("doc2.pdf", doc2_pages), ("doc3.pdf", doc3_pages)]:
        res = client.post("/api/documents/upload", files={"file": (name, multipage_pdf(pages), "application/pdf")})
        assert res.status_code == 201
        client.post(f"/api/documents/{res.json()['id']}/analyze")
        analysis_runner()
        doc_info = client.get(f"/api/documents/{res.json()['id']}").json()
        assert doc_info["status"] == "processed", doc_info

    seen: list[str] = []
    fake_model(monkeypatch, needle="Penalty notice", observation="Found penalty.", seen=seen)
    response = client.post("/api/library/ask", json={"question": "penalty"})
    assert response.status_code == 200
    sources = {s["filename"]: s["chunks_used"] for s in response.json()["sources"]}
    assert sources["doc1.pdf"] <= 5
    assert "doc2.pdf" in sources and "doc3.pdf" in sources
    assert sum(sources.values()) == 8
