import os
from pathlib import Path
import sys
from types import SimpleNamespace

from pypdf import PdfReader
import pytest
from sqlalchemy import select

from app.core.config import settings
from app.schemas.ai_chat import AIChatResponse
from app.models.analysis_job import AnalysisJob
from app.models.document import Document
from tests.conftest import TestingSessionLocal
from app.services import text_analysis
from app.services.ai import content_review as ai_content_review
from app.services.ai import layout_review as ai_layout_review
from app.services.ai import summary as ai_summary
from app.services.file_storage import resolve_content_type, resolve_stored_path
from tests.helpers.pdf import (
    make_pdf_with_text,
    make_pdf_with_text_and_blank_pages,
    make_pdf_without_text,
)


# Upload, validation, listing, and ownership


def upload_pdf(client, filename: str = "sample.pdf", text: str | None = None):
    payload = make_pdf_with_text(
        text or "This document contains enough English text for language detection."
    )
    return client.post(
        "/api/documents/upload",
        files={"file": (filename, payload, "application/pdf")},
    )


def test_upload_pdf_document(client, analysis_runner, monkeypatch):
    def unexpected_ai(*args, **kwargs):
        pytest.fail("Upload and text extraction must not start AI generation")

    monkeypatch.setattr("app.services.ollama_provider.OllamaProvider.generate_structured", unexpected_ai)
    monkeypatch.setattr("app.services.gemini_provider.GeminiProvider", unexpected_ai)
    response = upload_pdf(client)

    assert response.status_code == 201
    data = response.json()
    assert data["id"] == 1
    assert data["filename"] == "sample.pdf"
    assert data["content_type"] == "application/pdf"
    assert data["status"] == "analyzing"
    assert data["analysis_progress"]["stage"] == "queued"
    with TestingSessionLocal() as db:
        jobs = list(db.scalars(select(AnalysisJob)))
        assert len(jobs) == 1
        assert jobs[0].status == "pending"
    analysis_runner()
    result = client.get(f"/api/documents/{data['id']}").json()
    assert result["status"] == "processed"
    assert result["word_count"] > 0
    assert result["extracted_text"]
    assert result["ai_summary"] == result["content_review"] == result["layout_review"] == ""


def test_upload_rolls_back_when_enqueue_fails(client, monkeypatch):
    def fail_enqueue(db, document):
        raise RuntimeError("queue unavailable")

    monkeypatch.setattr("app.api.routes.documents.enqueue_analysis", fail_enqueue)
    with pytest.raises(RuntimeError, match="queue unavailable"):
        upload_pdf(client)
    with TestingSessionLocal() as db:
        assert db.scalar(select(Document)) is None
        assert db.scalar(select(AnalysisJob)) is None
    assert not list(Path(settings.storage_dir).glob("*"))


@pytest.mark.parametrize("action", ["summarize", "content-review"])
def test_external_text_processing_requires_consent(
    client, pdf_document_id, analysis_runner, monkeypatch, action
):
    analysis_runner()
    monkeypatch.setattr(settings, "ai_provider", "gemini")
    calls = []

    def fake_summary(*args, **kwargs):
        calls.append("summary")
        return "Summary", "test-provider"

    def fake_review(*args, **kwargs):
        calls.append("review")
        return ai_content_review.ContentReviewResult(
            text="Review", model="test-provider", mode="quick",
            total_chars=100, reviewed_chars=100, batch_count=1, complete=True,
        )

    monkeypatch.setattr(ai_summary, "summarize_chunks", fake_summary)
    monkeypatch.setattr(ai_content_review, "review_document_content", fake_review)
    url = f"/api/documents/{pdf_document_id}/{action}"
    for payload in ({}, {"consent_to_external_processing": False}):
        blocked = client.post(url, json=payload)
        assert blocked.status_code == 400
        assert "consent" in blocked.json()["detail"]
    assert calls == []
    approved = client.post(url, json={"consent_to_external_processing": True})
    assert approved.status_code == 200
    assert len(calls) == 1


def test_reject_empty_upload(client):
    response = client.post(
        "/api/documents/upload",
        files={"file": ("empty.pdf", b"", "application/pdf")},
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "Uploaded file is empty"


def test_reject_non_pdf_upload(client):
    response = client.post(
        "/api/documents/upload",
        files={"file": ("notes.txt", b"plain text", "text/plain")},
    )

    assert response.status_code == 415
    assert response.json()["detail"] == "Only PDF and DOCX files are supported"


def test_reject_pdf_extension_with_non_pdf_content(client):
    response = client.post(
        "/api/documents/upload",
        files={"file": ("fake.pdf", b"plain text", "application/pdf")},
    )

    assert response.status_code == 415
    assert response.json()["detail"] == "Uploaded file content is not a PDF"
    assert list(Path(settings.storage_dir).iterdir()) == []


def test_reject_corrupted_pdf_during_upload(client):
    response = client.post(
        "/api/documents/upload",
        files={
            "file": (
                "broken.pdf",
                b"%PDF-1.7\nnot a valid PDF structure",
                "application/pdf",
            )
        },
    )

    assert response.status_code == 415
    assert response.json()["detail"] == "Uploaded file is not a valid PDF"
    assert list(Path(settings.storage_dir).iterdir()) == []


def test_reject_pdf_over_page_limit(client, monkeypatch):
    monkeypatch.setattr(settings, "max_pdf_pages", 2)

    response = client.post(
        "/api/documents/upload",
        files={
            "file": (
                "too-many-pages.pdf",
                make_pdf_without_text(page_count=3),
                "application/pdf",
            )
        },
    )

    assert response.status_code == 413
    assert response.json()["detail"] == "PDF exceeds the 2-page limit"
    assert list(Path(settings.storage_dir).iterdir()) == []


def test_reject_oversized_pdf_without_leaving_partial_file(client, monkeypatch):
    monkeypatch.setattr(settings, "max_upload_size_bytes", 8)

    response = client.post(
        "/api/documents/upload",
        files={
            "file": (
                "large.pdf",
                b"%PDF-1.7\nextra bytes",
                "application/pdf",
            )
        },
    )

    assert response.status_code == 413
    assert response.json()["detail"] == "File is too large"
    assert list(Path(settings.storage_dir).iterdir()) == []


def test_upload_pdf_with_charset_content_type(client):
    response = client.post(
        "/api/documents/upload",
        files={
            "file": (
                "charset.pdf",
                make_pdf_with_text("This PDF uses a charset content type header."),
                "application/pdf; charset=binary",
            )
        },
    )

    assert response.status_code == 201
    assert response.json()["content_type"] == "application/pdf"


def test_upload_preserves_extension_when_long_filename_is_truncated(client):
    response = upload_pdf(client, filename=f"{'a' * 300}.pdf")

    assert response.status_code == 201
    assert response.json()["filename"] == f"{'a' * 251}.pdf"


@pytest.mark.parametrize(
    "content_type",
    ["Application/PDF", "APPLICATION/PDF; Charset=binary"],
)
def test_pdf_content_type_is_case_insensitive(content_type):
    assert resolve_content_type("sample.PDF", content_type) == "application/pdf"


def test_resolve_stored_path_does_not_duplicate_storage_dir(tmp_path, monkeypatch):
    relative_storage_dir = Path(os.path.relpath(tmp_path / "storage" / "uploads", Path.cwd()))
    monkeypatch.setattr(settings, "storage_dir", str(relative_storage_dir))
    stored_path = relative_storage_dir / "sample.pdf"
    stored_path.parent.mkdir(parents=True, exist_ok=True)
    stored_path.write_bytes(b"pdf")

    assert resolve_stored_path(str(stored_path)) == stored_path


def test_resolve_stored_path_ignores_same_named_file_in_working_directory(
    tmp_path, monkeypatch
):
    storage_dir = tmp_path / "uploads"
    working_dir = tmp_path / "working"
    storage_dir.mkdir()
    working_dir.mkdir()
    (working_dir / "sample.pdf").write_bytes(b"unrelated")
    monkeypatch.chdir(working_dir)
    monkeypatch.setattr(settings, "storage_dir", str(storage_dir))

    assert resolve_stored_path("sample.pdf") == storage_dir / "sample.pdf"


@pytest.mark.parametrize("stored_path", ["../outside.pdf", "/tmp/outside.pdf"])
def test_resolve_stored_path_rejects_paths_outside_storage(stored_path):
    with pytest.raises(ValueError, match="within the configured storage directory"):
        resolve_stored_path(stored_path)


def test_resolve_stored_path_rejects_symlinks_outside_storage(tmp_path):
    storage_dir = Path(settings.storage_dir)
    storage_dir.mkdir(parents=True, exist_ok=True)
    outside = tmp_path / "outside.pdf"
    outside.write_bytes(b"private")
    (storage_dir / "linked.pdf").symlink_to(outside)

    with pytest.raises(ValueError, match="within the configured storage directory"):
        resolve_stored_path("linked.pdf")


def test_list_and_get_document(client, pdf_document_id):
    response = client.get("/api/documents")
    assert response.status_code == 200
    assert len(response.json()) == 1

    response = client.get(f"/api/documents/{pdf_document_id}")
    assert response.status_code == 200
    assert response.json()["id"] == pdf_document_id


def test_documents_are_scoped_to_user(client, other_client, pdf_document_id):
    response = other_client.get("/api/documents")
    assert response.status_code == 200
    assert response.json() == []

    response = other_client.get(f"/api/documents/{pdf_document_id}")
    assert response.status_code == 404


def test_session_endpoint_returns_authenticated_session(client):
    response = client.get("/api/session")

    assert response.status_code == 200
    assert response.json()["session_id"]
    assert response.json()["user_id"]
    assert response.json()["expires_at"]
    assert "document_session" in response.cookies


def test_upload_rejects_session_storage_quota(client, monkeypatch):
    monkeypatch.setattr(settings, "session_storage_quota_bytes", 10)

    response = client.post(
        "/api/documents/upload",
        files={
            "file": (
                "large.pdf",
                make_pdf_with_text("This payload is too large for the configured quota."),
                "application/pdf",
            )
        },
    )

    assert response.status_code == 413
    assert response.json()["detail"]["message"] == "Session storage quota exceeded"


# Analysis job lifecycle


def test_analyze_pdf_document(client, pdf_document_id, analysis_runner):
    response = client.post(f"/api/documents/{pdf_document_id}/analyze")

    assert response.status_code == 202
    assert response.json()["status"] == "analyzing"
    assert response.json()["analysis_progress"]["stage"] == "queued"
    analysis_runner()
    data = client.get(f"/api/documents/{pdf_document_id}").json()
    assert data["status"] == "processed"
    assert data["detected_language"] == "en"
    assert data["language_distribution"] == {"en": 1.0}
    assert data["word_count"] > 5
    assert "English text" in data["extracted_text"]
    assert data["extraction_quality"] == "high"
    assert data["extraction_quality_meta"]["requires_manual_review"] is False


def test_analyze_is_idempotent_while_job_is_pending(
    client,
    pdf_document_id,
    analysis_runner,
    monkeypatch,
):
    calls = 0

    def fake_extract(document, progress_callback=None):
        nonlocal calls
        calls += 1
        return [
            text_analysis.ExtractedPage(
                1,
                "Idempotent background analysis contains enough English text.",
                "native",
                "high",
            )
        ]

    monkeypatch.setattr(
        "app.services.analysis_jobs.extract_text_pages",
        fake_extract,
    )

    first = client.post(f"/api/documents/{pdf_document_id}/analyze")
    second = client.post(f"/api/documents/{pdf_document_id}/analyze")
    analysis_runner()

    assert first.status_code == 202
    assert second.status_code == 202
    assert calls == 1
    assert client.get(f"/api/documents/{pdf_document_id}").json()["status"] == "processed"


def test_failed_analysis_job_can_be_retried(
    client,
    pdf_document_id,
    analysis_runner,
    monkeypatch,
):
    calls = 0

    def fake_extract(document, progress_callback=None):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise text_analysis.OCRExtractionError("temporary OCR failure")
        return [
            text_analysis.ExtractedPage(
                1,
                "Retried background analysis contains enough English text.",
                "native",
                "high",
            )
        ]

    monkeypatch.setattr(
        "app.services.analysis_jobs.extract_text_pages",
        fake_extract,
    )

    analysis_runner()
    failed = client.get(f"/api/documents/{pdf_document_id}").json()
    assert failed["status"] == "failed"
    assert failed["error_message"] == "temporary OCR failure"
    download = client.get(f"/api/documents/{pdf_document_id}/download")
    assert download.status_code == 200
    assert download.headers["cache-control"] == "private, no-store"

    retry = client.post(f"/api/documents/{pdf_document_id}/analyze")
    analysis_runner()

    assert retry.status_code == 202
    assert calls == 2
    assert client.get(f"/api/documents/{pdf_document_id}").json()["status"] == "processed"


def test_analysis_job_rolls_back_failed_progress_commit_before_recording_error(
    client,
    pdf_document_id,
    analysis_runner,
    monkeypatch,
):
    def fail_during_progress(document, progress_callback=None):
        progress_callback(1, {1}, "invalid-progress")

    monkeypatch.setattr(
        "app.services.analysis_jobs.extract_text_pages",
        fail_during_progress,
    )
    analysis_runner()

    document = client.get(f"/api/documents/{pdf_document_id}").json()
    assert document["status"] == "failed"
    assert document["analysis_progress"] == {}
    assert "not JSON serializable" in document["error_message"]
    with TestingSessionLocal() as db:
        job = db.scalar(
            select(AnalysisJob).where(AnalysisJob.document_id == pdf_document_id)
        )
        assert job.status == "failed"
        assert "not JSON serializable" in job.error_message


# Summaries and document questions


def test_summarize_requires_processed_document(client, pdf_document_id):
    response = client.post(f"/api/documents/{pdf_document_id}/summarize")

    assert response.status_code == 400
    assert response.json()["detail"] == "Document must be analyzed first"


def test_summarize_processed_document(
    client, pdf_document_id, monkeypatch, analysis_runner
):
    client.post(f"/api/documents/{pdf_document_id}/analyze")
    analysis_runner()

    def fake_summarize_text(text: str, extraction_quality: str) -> tuple[str, str]:
        assert "English text" in text
        assert extraction_quality == "high"
        return "Short AI summary for this document.", "test-gemini"

    monkeypatch.setattr(
        "app.api.routes.documents.ai_summary.summarize_text",
        fake_summarize_text,
    )

    response = client.post(f"/api/documents/{pdf_document_id}/summarize")

    assert response.status_code == 200
    data = response.json()
    assert data["ai_summary"] == "Short AI summary for this document."
    assert data["ai_model"] == "test-gemini"
    assert data["ai_error"] is None


def test_ask_requires_processed_document(client, pdf_document_id):
    response = client.post(
        f"/api/documents/{pdf_document_id}/ask",
        json={"question": "What is this file about?", "history": []},
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "Document must be analyzed first"


def test_ask_rejects_blank_question(client, pdf_document_id):
    client.post(f"/api/documents/{pdf_document_id}/analyze")

    response = client.post(
        f"/api/documents/{pdf_document_id}/ask",
        json={"question": "   ", "history": []},
    )

    assert response.status_code == 422


def test_ask_rate_limit_returns_retry_after(
    client, pdf_document_id, monkeypatch, analysis_runner
):
    client.post(f"/api/documents/{pdf_document_id}/analyze")
    analysis_runner()

    def fake_analyze_chunks(chunks, question, **kwargs):
        return AIChatResponse(
            answer="Answer.", model="test-local", truncated_context=False
        )

    monkeypatch.setattr("app.services.ai.grounded.analyze_chunks", fake_analyze_chunks)

    for _ in range(10):
        response = client.post(
            f"/api/documents/{pdf_document_id}/ask",
            json={"question": "What is this?", "history": []},
        )
        assert response.status_code == 200

    response = client.post(
        f"/api/documents/{pdf_document_id}/ask",
        json={"question": "What is this?", "history": []},
    )

    assert response.status_code == 429
    assert response.headers["Retry-After"]


# Text extraction and OCR fallback


def test_analyze_pdf_with_text_layer(client, analysis_runner):
    pdf_bytes = make_pdf_with_text("This PDF contains extractable English text for analysis.")
    upload = client.post(
        "/api/documents/upload",
        files={"file": ("sample.pdf", pdf_bytes, "application/pdf")},
    )
    assert upload.status_code == 201

    response = client.post(f"/api/documents/{upload.json()['id']}/analyze")

    assert response.status_code == 202
    analysis_runner()
    data = client.get(f"/api/documents/{upload.json()['id']}").json()
    assert data["status"] == "processed"
    assert data["detected_language"] == "en"
    assert "extractable English text" in data["extracted_text"]


def test_analyze_pdf_uses_ocr_fallback_when_text_layer_is_empty(
    client, monkeypatch, analysis_runner
):
    pdf_bytes = make_pdf_without_text()
    upload = client.post(
        "/api/documents/upload",
        files={"file": ("scan.pdf", pdf_bytes, "application/pdf")},
    )
    assert upload.status_code == 201

    def fake_extract(document, progress_callback=None):
        return [
            text_analysis.ExtractedPage(
                page_number=1,
                text="OCR fallback extracted English text for analysis.",
                extraction_method="ocr",
                extraction_quality="medium",
                confidence=91.2,
            )
        ]

    monkeypatch.setattr(
        "app.services.analysis_jobs.extract_text_pages", fake_extract
    )

    response = client.post(f"/api/documents/{upload.json()['id']}/analyze")

    assert response.status_code == 202
    analysis_runner()
    data = client.get(f"/api/documents/{upload.json()['id']}").json()
    assert data["status"] == "processed"
    assert "OCR fallback extracted English text" in data["extracted_text"]
    assert data["extraction_quality"] == "medium"
    assert data["extraction_quality_meta"]["requires_manual_review"] is True
    assert data["extraction_quality_meta"]["manual_review_pages"] == [1]


def test_analyze_pdf_batches_weak_pages_for_mixed_pdf(
    client, monkeypatch, analysis_runner
):
    pdf_bytes = make_pdf_with_text_and_blank_pages("First page has extractable English text.")
    upload = client.post(
        "/api/documents/upload",
        files={"file": ("mixed.pdf", pdf_bytes, "application/pdf")},
    )
    assert upload.status_code == 201
    def fake_extract(document, progress_callback=None):
        return [
            text_analysis.ExtractedPage(
                1, "First page has extractable English text.", "native", "high"
            ),
            text_analysis.ExtractedPage(
                2,
                "| Work | Status |\n| --- | --- |\n| Second page OCR English text | Done |",
                "ocr_table",
                "medium",
                88.0,
                1,
                0,
            ),
        ]

    monkeypatch.setattr(
        "app.services.analysis_jobs.extract_text_pages", fake_extract
    )

    response = client.post(f"/api/documents/{upload.json()['id']}/analyze")

    assert response.status_code == 202
    analysis_runner()
    data = client.get(f"/api/documents/{upload.json()['id']}").json()
    assert data["status"] == "processed"
    assert "First page has extractable English text" in data["extracted_text"]
    assert "Second page OCR English text" in data["extracted_text"]
    assert data["extraction_quality_meta"]["pages"][1]["table_count"] == 1


def test_analyze_pdf_reports_ocr_exit_failure(
    client, monkeypatch, analysis_runner
):
    pdf_bytes = make_pdf_without_text()
    upload = client.post(
        "/api/documents/upload",
        files={"file": ("scan.pdf", pdf_bytes, "application/pdf")},
    )
    assert upload.status_code == 201

    def fake_extract(document, progress_callback=None):
        raise text_analysis.OCRExtractionError("OCR failed: Tesseract timed out")

    monkeypatch.setattr(
        "app.services.analysis_jobs.extract_text_pages", fake_extract
    )

    response = client.post(f"/api/documents/{upload.json()['id']}/analyze")

    assert response.status_code == 202
    analysis_runner()
    data = client.get(f"/api/documents/{upload.json()['id']}").json()
    assert data["status"] == "failed"
    assert data["extraction_quality"] == "unknown"
    assert data["error_message"] == "OCR failed: Tesseract timed out"


def test_analyze_pdf_reports_no_text_after_ocr(
    client, monkeypatch, analysis_runner
):
    pdf_bytes = make_pdf_without_text()
    upload = client.post(
        "/api/documents/upload",
        files={"file": ("scan.pdf", pdf_bytes, "application/pdf")},
    )
    assert upload.status_code == 201

    def fake_extract(document, progress_callback=None):
        return [
            text_analysis.ExtractedPage(
                page_number=1,
                text="",
                extraction_method="ocr",
                extraction_quality="low",
                confidence=0.0,
            )
        ]

    monkeypatch.setattr(
        "app.services.analysis_jobs.extract_text_pages", fake_extract
    )

    response = client.post(f"/api/documents/{upload.json()['id']}/analyze")

    assert response.status_code == 202
    analysis_runner()
    data = client.get(f"/api/documents/{upload.json()['id']}").json()
    assert data["status"] == "failed"
    assert "no readable text was found after OCR" in data["error_message"]


def test_ocr_language_missing_error_is_user_readable(monkeypatch):
    monkeypatch.setattr(text_analysis.settings, "ocr_languages", "rus+kaz+eng")

    message = text_analysis.format_ocr_error(RuntimeError("Error opening data file kaz.traineddata"))

    assert message == "OCR failed: configured language data is missing (rus+kaz+eng)"


# Content review


def test_content_review_requires_processed_document(client, pdf_document_id):
    response = client.post(
        f"/api/documents/{pdf_document_id}/content-review",
        json={"mode": "quick"},
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "Document must be analyzed first"


def test_content_review_persists_result(
    client, pdf_document_id, monkeypatch, analysis_runner
):
    client.post(f"/api/documents/{pdf_document_id}/analyze")
    analysis_runner()

    def fake_review(chunks, mode):
        assert chunks
        assert chunks[0].extraction_method == "native"
        assert mode == "thorough"
        return ai_content_review.ContentReviewResult(
            text="The document needs two language corrections.",
            model="test-model",
            mode="thorough",
            total_chars=120,
            reviewed_chars=120,
            batch_count=2,
            complete=True,
        )

    monkeypatch.setattr(ai_content_review, "review_document_content", fake_review)

    response = client.post(
        f"/api/documents/{pdf_document_id}/content-review",
        json={"mode": "thorough"},
    )

    assert response.status_code == 200
    data = response.json()
    assert data["content_review"] == "The document needs two language corrections."
    assert data["content_review_model"] == "test-model"
    assert data["content_review_mode"] == "thorough"
    assert data["content_review_error"] is None
    assert data["content_review_meta"]["complete"] is True
    assert data["content_review_meta"]["batch_count"] == 2
    assert data["content_review_meta"]["extraction_quality"] == "high"
    assert data["content_review_meta"]["requires_manual_review"] is False


def test_content_review_reports_synchronous_size_limit(
    client, pdf_document_id, monkeypatch, analysis_runner
):
    client.post(f"/api/documents/{pdf_document_id}/analyze")
    analysis_runner()

    def fake_review(chunks, mode):
        raise ai_content_review.ContentReviewTooLarge("Use quick review")

    monkeypatch.setattr(ai_content_review, "review_document_content", fake_review)

    response = client.post(
        f"/api/documents/{pdf_document_id}/content-review",
        json={"mode": "thorough"},
    )

    assert response.status_code == 413
    assert response.json()["detail"] == "Use quick review"
    stored = client.get(f"/api/documents/{pdf_document_id}").json()
    assert stored["content_review_error"] == "Use quick review"


# Layout review and external image consent


def test_local_layout_review_does_not_record_external_consent(
    client, pdf_document_id, monkeypatch
):
    monkeypatch.setattr(settings, "ai_provider", "ollama")
    monkeypatch.setattr(
        ai_layout_review,
        "review_pdf_layout",
        lambda _path: ai_layout_review.LayoutReviewResult(
            text="The local visual review completed.",
            model="local-test-model",
            total_pages=1,
            reviewed_pages=[1],
            dpi=150,
            complete=True,
        ),
    )

    response = client.post(
        f"/api/documents/{pdf_document_id}/layout-review"
    )

    assert response.status_code == 200
    meta = response.json()["layout_review_meta"]
    assert meta["external_processing"] is False
    assert meta["external_image_processing_consent"] is False


def test_layout_review_does_not_require_text_analysis(client, pdf_document_id, monkeypatch):
    monkeypatch.setattr(settings, "ai_provider", "gemini")
    monkeypatch.setattr(settings, "gemini_service_tier", "paid")
    def fake_review(path: Path):
        assert path.exists()
        return ai_layout_review.LayoutReviewResult(
            text="The visual layout is generally consistent.",
            model="test-vision-model",
            total_pages=6,
            reviewed_pages=[1, 4, 6],
            dpi=150,
            complete=False,
        )

    monkeypatch.setattr(ai_layout_review, "review_pdf_layout", fake_review)

    response = client.post(
        f"/api/documents/{pdf_document_id}/layout-review",
        json={"consent_to_external_image_processing": True},
    )

    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "analyzing"
    assert data["layout_review"] == "The visual layout is generally consistent."
    assert data["layout_review_model"] == "test-vision-model"
    assert data["layout_review_meta"]["reviewed_pages"] == [1, 4, 6]
    assert data["layout_review_meta"]["complete"] is False
    assert data["layout_review_meta"]["adaptive_dpi"] is False
    assert data["layout_review_meta"]["requested_dpi"] == 150
    assert data["layout_review_meta"]["external_processing"] is True
    assert data["layout_review_meta"]["external_image_processing_consent"] is True


def test_unpaid_gemini_blocks_original_layout_images(
    client, pdf_document_id, monkeypatch
):
    monkeypatch.setattr(settings, "ai_provider", "gemini")
    monkeypatch.setattr(settings, "gemini_service_tier", "unpaid")

    response = client.post(
        f"/api/documents/{pdf_document_id}/layout-review",
        json={"consent_to_external_image_processing": True},
    )

    assert response.status_code == 409
    assert "verified protected copy" in response.json()["detail"]


def test_layout_review_requires_explicit_external_image_consent(
    client, pdf_document_id, monkeypatch
):
    monkeypatch.setattr(settings, "ai_provider", "gemini")
    response = client.post(
        f"/api/documents/{pdf_document_id}/layout-review",
        json={"consent_to_external_image_processing": False},
    )

    assert response.status_code == 400
    assert response.json()["detail"] == (
        "Explicit consent to external image processing is required"
    )

    missing_body = client.post(
        f"/api/documents/{pdf_document_id}/layout-review"
    )
    assert missing_body.status_code == 400


# Deletion


def test_delete_document_removes_database_record_and_file(client):
    upload = upload_pdf(client)
    assert upload.status_code == 201
    document_id = upload.json()["id"]
    assert list(Path(settings.storage_dir).glob("*"))

    response = client.delete(f"/api/documents/{document_id}")
    assert response.status_code == 204

    response = client.get(f"/api/documents/{document_id}")
    assert response.status_code == 404
    assert not list(Path(settings.storage_dir).glob("*"))
