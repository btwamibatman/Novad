# Project Overview

Novad is a local-first, privacy-focused document workspace built for Kazakhstan (supporting Kazakh, Russian, and English OCR, PII redaction/pseudonymization, rule-based pre-signing contract review, and grounded Q&A with verified quotes).

## Tech Stack

- **Backend:** FastAPI, SQLAlchemy, Alembic, PostgreSQL (with SQLite fallback for local development and tests), Python 3.12.
- **Frontend:** Vue 3, TypeScript, Vite (`frontend/`).
- **Local AI & OCR:** Ollama (e.g., `qwen3.5:4b` for Q&A and extraction, `qwen3-embedding:0.6b` for embeddings), PyMuPDF / Tesseract OCR, and a background worker for OCR, document conversion, redaction, and AI analysis jobs.

## Architecture

- **`app/main.py`** — FastAPI entry point, middleware, route registration, and static web bundle serving.
- **`app/api/routes/`** — HTTP endpoints grouped by domain:
  - `auth.py`, `session.py` — authentication and user sessions
  - `documents.py` — PDF upload, status/re-analysis, Q&A, summarization, content/layout review, rule-based pre-signing check (`GET /api/documents/{id}/review`), download/delete
  - `library.py` — cross-document Q&A (`POST /api/library/ask`) and reversible PII pseudonymization (`pseudonymize`, `restore`)
  - `cases.py` — case grouping, party IIN/BIN extraction, term extraction, timeline, cross-document contradictions, and case-scoped Q&A
  - `tools.py` — PDF compression, Word/PDF conversion, PII redaction preview/apply, and protected artifacts
  - `ai_analysis.py` — protected-document AI analysis jobs
  - `dashboard.py` — aggregate document metrics
- **`app/models/`** — SQLAlchemy ORM models (`User`, `Session`, `Document`, `DocumentChunk`, `DocumentArtifact`, `AnalysisJob`, `ToolJob`, `AIAnalysisJob`, `Case`, `CaseDocument`, `CaseFact`).
- **`app/schemas/`** — Pydantic request/response schemas for validation and OpenAPI docs.
- **`app/crud/`** — database access helpers used by routes and workers.
- **`app/services/`** — domain logic:
  - `documents/` — text extraction, chunking, retrieval, library search, case analysis (`case_analysis.py`), IIN/BIN checksum validation (`identifiers.py`), deterministic pre-signing contract review (`contract_review.py`), PII redaction
  - `ai/` — Ollama client, grounded Q&A, summarization, case fact extraction (`case_facts.py`), ru/kk date/amount/number normalization (`term_values.py`)
  - `pii_masking.py` — reversible `PIIMaskingSession` for pseudonymization
- **`alembic/`** — database schema migrations.
- **`eval/`** — synthetic golden set (24 documents, 9 cases) and record/replay evaluation harness for case fact extraction.

## Docker Environment

`docker-compose.yml` runs the PostgreSQL database (`db`), FastAPI API (`api`), and background worker services.
