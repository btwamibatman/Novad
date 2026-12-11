from tests.helpers.pdf import make_pdf_with_text


def upload(client, name="a.pdf") -> int:
    response = client.post(
        "/api/documents/upload",
        files={"file": (name, make_pdf_with_text("Contract between the parties."), "application/pdf")},
    )
    assert response.status_code == 201
    return response.json()["id"]


def wrong(**extra):
    return {"verdict": "wrong", "question": "Срок оплаты?", "answer": "45 дней (стр. 2)", **extra}


def test_document_chat_feedback_is_saved_and_listed(client):
    document_id = upload(client)

    created = client.post(
        "/api/feedback",
        json=wrong(scope="document_chat", document_id=document_id, comment="  В договоре 30 дней  "),
    )

    assert created.status_code == 201
    data = created.json()
    assert data["comment"] == "В договоре 30 дней"
    assert data["document_id"] == document_id
    listed = client.get("/api/feedback", params={"verdict": "wrong"}).json()
    assert [item["id"] for item in listed] == [data["id"]]
    assert client.get("/api/feedback", params={"verdict": "helpful"}).json() == []


def test_scope_requires_its_target(client):
    assert client.post("/api/feedback", json=wrong(scope="document_chat")).status_code == 422
    assert client.post("/api/feedback", json=wrong(scope="case")).status_code == 422
    assert client.post("/api/feedback", json={**wrong(scope="library"), "verdict": "maybe"}).status_code == 422


def test_foreign_targets_are_rejected_and_foreign_sources_dropped(client, other_client):
    own = upload(client)
    foreign = upload(other_client, "b.pdf")
    foreign_case = other_client.post("/api/cases", json={"name": "Чужое"}).json()["id"]

    assert client.post("/api/feedback", json=wrong(scope="document_chat", document_id=foreign)).status_code == 404
    assert client.post("/api/feedback", json=wrong(scope="case", case_id=foreign_case)).status_code == 404
    data = client.post(
        "/api/feedback", json=wrong(scope="library", source_document_ids=[own, foreign, own])
    ).json()
    assert data["source_document_ids"] == [own]
    assert other_client.get("/api/feedback").json() == []
    assert other_client.delete(f"/api/feedback/{data['id']}").status_code == 404


def test_feedback_is_deleted_with_its_documents_and_cases(client):
    first = upload(client, "a.pdf")
    second = upload(client, "b.pdf")
    case_id = client.post("/api/cases", json={"name": "Дело"}).json()["id"]
    client.post("/api/feedback", json=wrong(scope="document_chat", document_id=first))
    client.post("/api/feedback", json=wrong(scope="library", source_document_ids=[first, second]))
    kept = client.post("/api/feedback", json=wrong(scope="library", source_document_ids=[second])).json()
    client.post("/api/feedback", json=wrong(scope="case", case_id=case_id))

    assert client.delete(f"/api/documents/{first}").status_code == 204
    assert client.delete(f"/api/cases/{case_id}").status_code == 204

    assert [item["id"] for item in client.get("/api/feedback").json()] == [kept["id"]]


def test_user_can_delete_own_feedback(client):
    created = client.post("/api/feedback", json={**wrong(scope="library"), "verdict": "helpful"}).json()

    assert client.delete(f"/api/feedback/{created['id']}").status_code == 204
    assert client.get("/api/feedback").json() == []
