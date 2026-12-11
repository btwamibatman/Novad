from sqlalchemy import select

from app.models.document import Document
from app.models.user import User
from tests.conftest import TestingSessionLocal
from tests.helpers.pdf import make_pdf_with_text


def seed(filename: str, text: str, username: str = "test-user", status: str = "processed") -> int:
    """A processed document with Russian text (test PDFs can only carry Latin-1 text)."""
    with TestingSessionLocal() as db:
        user = db.scalar(select(User).where(User.username == username))
        assert user is not None
        document = Document(
            user_id=user.id,
            filename=filename,
            stored_filename=f"{username}-{filename}",
            stored_path=f"test/{username}-{filename}",
            content_type="application/pdf",
            size_bytes=len(text.encode("utf-8")),
            status=status,
            extracted_text=text,
        )
        db.add(document)
        db.commit()
        return document.id


def upload(client, name: str = "a.pdf") -> int:
    payload = make_pdf_with_text("Contract between the parties.")
    response = client.post("/api/documents/upload", files={"file": (name, payload, "application/pdf")})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def test_type_and_tags_are_in_the_document(client):
    contract = seed("a.pdf", "ДОГОВОР ПОСТАВКИ № 15\nПокупатель оплачивает по счету.")
    invoice = seed("b.pdf", "Счет на оплату № 7\nпо договору № 15")
    pending = seed("c.pdf", "ДОГОВОР", status="analyzing")

    documents = {item["id"]: item for item in client.get("/api/documents").json()}

    assert documents[contract]["doc_type"] == "contract"
    assert documents[invoice]["doc_type"] == "invoice"
    assert documents[pending]["doc_type"] == "unknown"
    assert documents[contract]["tags"] == []


def test_patch_renames_and_cleans_tags(client):
    document_id = upload(client, "scan_0001.pdf")
    response = client.patch(
        f"/api/documents/{document_id}",
        json={"filename": "  Договор/Альфа.pdf ", "tags": ["#Альфа", "альфа", "  2026  ", "", "x" * 60]},
    )

    assert response.status_code == 200
    data = response.json()
    assert data["filename"] == "Договор_Альфа.pdf"
    assert data["tags"] == ["Альфа", "2026", "x" * 40]
    # omitted fields stay
    data = client.patch(f"/api/documents/{document_id}", json={"tags": []}).json()
    assert data["filename"] == "Договор_Альфа.pdf" and data["tags"] == []


def test_patch_rejects_too_many_tags_and_empty_name(client):
    document_id = upload(client)

    assert client.patch(f"/api/documents/{document_id}", json={"tags": [str(i) for i in range(13)]}).status_code == 422
    assert client.patch(f"/api/documents/{document_id}", json={"filename": "   "}).status_code == 422
    assert client.patch(f"/api/documents/{document_id}", json={"filename": ""}).status_code == 422


def test_search_is_case_insensitive_for_cyrillic_and_ranks_by_matches(client):
    one = seed("one.pdf", "ДОГОВОР ПОСТАВКИ\nНеустойка 0,1% в день.")
    two = seed("two.pdf", "ДОГОВОР\nнеустойка и ещё раз НЕУСТОЙКА")
    seed("three.pdf", "Акт сверки")
    seed("four.pdf", "неустойка", status="failed")

    hits = client.get("/api/documents/search", params={"q": "неустойка"}).json()

    assert [hit["document_id"] for hit in hits] == [two, one]
    assert hits[0]["match_count"] == 2
    assert "неустойка" in hits[0]["snippet"].lower()


def test_search_validates_query_and_is_owner_only(client, other_client):
    seed("a.pdf", "Секретный договор")

    assert client.get("/api/documents/search", params={"q": "a"}).status_code == 422
    assert other_client.get("/api/documents/search", params={"q": "секретный"}).json() == []
    assert len(client.get("/api/documents/search", params={"q": "секретный"}).json()) == 1


def test_patch_is_owner_only(client, other_client):
    document_id = upload(client)

    assert other_client.patch(f"/api/documents/{document_id}", json={"tags": ["x"]}).status_code == 404
