import pymupdf

from app.services.documents.viewer import locate_quote, normalize_quote


def make_two_page_pdf() -> bytes:
    document = pymupdf.open()
    first = document.new_page()
    first.insert_text((72, 100), "Contract number 15 between the parties.", fontsize=12)
    second = document.new_page()
    second.insert_text((72, 100), "The buyer pays within thirty days of delivery.", fontsize=12)
    second.insert_text((72, 130), "Penalty is one tenth of a percent per day.", fontsize=12)
    data = document.tobytes()
    document.close()
    return data


def upload(client, payload: bytes, name: str = "two.pdf"):
    response = client.post("/api/documents/upload", files={"file": (name, payload, "application/pdf")})
    assert response.status_code == 201
    return response.json()["id"]


def test_pages_lists_count_and_page_text(client, analysis_runner):
    document_id = upload(client, make_two_page_pdf())
    analysis_runner()

    response = client.get(f"/api/documents/{document_id}/pages")

    assert response.status_code == 200
    data = response.json()
    assert data["page_count"] == 2
    texts = {page["page"]: page["text"] for page in data["pages"]}
    assert "thirty days" in texts[2]


def test_page_image_is_png_and_missing_page_is_404(client, analysis_runner):
    document_id = upload(client, make_two_page_pdf())

    image = client.get(f"/api/documents/{document_id}/pages/2")
    missing = client.get(f"/api/documents/{document_id}/pages/3")

    assert image.status_code == 200
    assert image.headers["content-type"] == "image/png"
    assert image.content.startswith(b"\x89PNG")
    assert missing.status_code == 404


def test_locate_finds_quote_on_other_page_when_page_is_wrong(client):
    document_id = upload(client, make_two_page_pdf())

    response = client.post(
        f"/api/documents/{document_id}/locate",
        json={"quote": "«The buyer pays   within thirty days»", "page": 1},
    )

    assert response.status_code == 200
    data = response.json()
    assert data["matched"] is True
    assert data["page"] == 2
    x0, y0, x1, y1 = data["rects"][0]
    assert 0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1


def test_locate_unknown_quote_keeps_page_and_reports_no_match(client):
    document_id = upload(client, make_two_page_pdf())

    data = client.post(
        f"/api/documents/{document_id}/locate", json={"quote": "nothing like this", "page": 2}
    ).json()

    assert data == {"page": 2, "matched": False, "rects": []}


def test_viewer_endpoints_are_owner_only(client, other_client):
    document_id = upload(client, make_two_page_pdf())

    assert other_client.get(f"/api/documents/{document_id}/pages").status_code == 404
    assert other_client.get(f"/api/documents/{document_id}/pages/1").status_code == 404
    assert other_client.post(
        f"/api/documents/{document_id}/locate", json={"quote": "buyer"}
    ).status_code == 404


def test_long_paraphrased_quote_matches_by_word_windows(tmp_path):
    path = tmp_path / "doc.pdf"
    path.write_bytes(make_two_page_pdf())

    # The model glued two lines together and changed the last words.
    quote = "The buyer pays within thirty days of delivery. Penalty is one tenth of something else"
    location = locate_quote(path, quote)

    assert location.matched and location.page == 2
    assert len(location.rects) >= 2


def test_normalize_quote_strips_marks_and_ellipses():
    assert normalize_quote("«…the  buyer\npays…»") == "the buyer pays"
