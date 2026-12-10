from argparse import Namespace
from datetime import timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app import create_user as create_user_cli
from app import claim_legacy_documents as claim_legacy_cli
from app.api.routes import auth as auth_routes
from app.core.config import settings
from app.core.database import get_db
from app.crud.user import UserAlreadyExistsError, create_user, get_user_by_username
from app.crud import session as session_crud
from app.main import app
from app.models.document import Document
from app.models._utils import utc_now
from app.models.session import UserSession
from app.services.password_hashing import hash_password, verify_password
from tests.conftest import TestingSessionLocal, add_user, login_test_client, override_get_db


def test_argon2_hash_uses_unique_salt_and_verifies_password():
    password = "correct horse battery staple"

    first_hash = hash_password(password)
    second_hash = hash_password(password)

    assert first_hash.startswith("$argon2id$")
    assert second_hash.startswith("$argon2id$")
    assert first_hash != second_hash
    assert verify_password(password, first_hash) is True
    assert verify_password("wrong password", first_hash) is False


def test_create_user_stores_normalized_username_and_password_hash():
    db = TestingSessionLocal()
    encoded_hash = hash_password("secret password")
    try:
        db_user = create_user(db, username="  Admin  ", password_hash=encoded_hash)

        assert db_user.username == "admin"
        assert db_user.password_hash == encoded_hash
        assert db_user.password_hash != "secret password"
        assert db_user.is_active is True
        assert get_user_by_username(db, "ADMIN").id == db_user.id
    finally:
        db.close()


def test_create_user_rejects_duplicate_normalized_username():
    db = TestingSessionLocal()
    try:
        create_user(db, username="admin", password_hash=hash_password("first password"))

        with pytest.raises(UserAlreadyExistsError, match="already exists"):
            create_user(db, username=" ADMIN ", password_hash=hash_password("second password"))
    finally:
        db.close()


def test_create_user_cli_hashes_password_and_creates_user(monkeypatch, capsys):
    monkeypatch.setattr(
        create_user_cli,
        "parse_args",
        lambda: Namespace(username="Admin"),
    )
    monkeypatch.setattr(create_user_cli, "prompt_password", lambda: "server password")
    monkeypatch.setattr(create_user_cli, "init_db", lambda: None)
    monkeypatch.setattr(create_user_cli, "create_session", TestingSessionLocal)

    assert create_user_cli.main() == 0

    output = capsys.readouterr()
    assert output.out.strip() == "Created user 'admin'."
    assert "server password" not in output.out

    db = TestingSessionLocal()
    try:
        db_user = get_user_by_username(db, "admin")
        assert db_user is not None
        assert db_user.password_hash != "server password"
        assert verify_password("server password", db_user.password_hash) is True
    finally:
        db.close()


def test_protected_api_requires_authentication(anonymous_client):
    response = anonymous_client.get("/api/documents")

    assert response.status_code == 401
    assert response.json()["detail"] == "Authentication required"


def test_authenticated_request_does_not_run_global_session_cleanup(client, monkeypatch):
    def fail_if_called(_db):
        raise AssertionError("global session cleanup must not run during authentication")

    monkeypatch.setattr(session_crud, "cleanup_expired_sessions", fail_if_called)

    response = client.get("/api/auth/me")

    assert response.status_code == 200


def test_login_sets_opaque_http_only_cookie(anonymous_client):
    add_user("admin", "strong password")

    response = anonymous_client.post(
        "/api/auth/login",
        json={"username": "ADMIN", "password": "strong password"},
    )

    assert response.status_code == 200
    assert response.json()["user"] == {"id": 1, "username": "admin"}
    assert response.json()["session_id"]
    set_cookie = response.headers["set-cookie"]
    assert "document_session=" in set_cookie
    assert "HttpOnly" in set_cookie
    assert "SameSite=lax" in set_cookie
    assert "Path=/" in set_cookie
    assert "Secure" not in set_cookie
    assert "Domain=" not in set_cookie

    raw_token = response.cookies["document_session"]
    db = TestingSessionLocal()
    try:
        db_session = db.scalar(select(UserSession))
        assert db_session is not None
        assert db_session.token_hash != raw_token
        assert len(db_session.token_hash) == 64
    finally:
        db.close()


def test_login_uses_same_error_for_unknown_user_and_wrong_password(anonymous_client):
    add_user("admin", "correct password")

    unknown = anonymous_client.post(
        "/api/auth/login",
        json={"username": "unknown", "password": "wrong password"},
    )
    wrong_password = anonymous_client.post(
        "/api/auth/login",
        json={"username": "admin", "password": "wrong password"},
    )

    assert unknown.status_code == 401
    assert wrong_password.status_code == 401
    assert unknown.json() == wrong_password.json() == {
        "detail": "Invalid username or password"
    }


def test_logout_revokes_server_session(client):
    assert client.get("/api/auth/me").status_code == 200

    response = client.post("/api/auth/logout")

    assert response.status_code == 204
    assert client.get("/api/auth/me").status_code == 401
    db = TestingSessionLocal()
    try:
        assert db.scalar(select(UserSession)) is None
    finally:
        db.close()


def test_production_login_cookie_is_secure(anonymous_client, monkeypatch):
    add_user("admin", "strong password")
    monkeypatch.setattr(settings, "environment", "production")
    monkeypatch.setattr(settings, "session_cookie_name", "__Host-document_session")

    response = anonymous_client.post(
        "/api/auth/login",
        json={"username": "admin", "password": "strong password"},
    )

    assert response.status_code == 200
    set_cookie = response.headers["set-cookie"]
    assert "__Host-document_session=" in set_cookie
    assert "Secure" in set_cookie
    assert "HttpOnly" in set_cookie
    assert "SameSite=lax" in set_cookie
    assert "Path=/" in set_cookie
    assert "Domain=" not in set_cookie

    raw_token = response.cookies["__Host-document_session"]
    logout_response = anonymous_client.post(
        "/api/auth/logout",
        headers={"Cookie": f"__Host-document_session={raw_token}"},
    )

    assert logout_response.status_code == 204
    deleted_cookie = logout_response.headers["set-cookie"]
    assert "__Host-document_session=" in deleted_cookie
    assert "Max-Age=0" in deleted_cookie
    assert "Secure" in deleted_cookie
    assert "HttpOnly" in deleted_cookie
    assert "SameSite=lax" in deleted_cookie
    assert "Path=/" in deleted_cookie
    assert "Domain=" not in deleted_cookie


def test_login_rate_limit_blocks_repeated_attempts(anonymous_client):
    for _ in range(5):
        response = anonymous_client.post(
            "/api/auth/login",
            json={"username": "unknown", "password": "wrong password"},
        )
        assert response.status_code == 401

    response = anonymous_client.post(
        "/api/auth/login",
        json={"username": "unknown", "password": "wrong password"},
    )

    assert response.status_code == 429
    assert int(response.headers["Retry-After"]) >= 1


def test_login_rate_limit_blocks_distributed_attempts_for_same_account(
    anonymous_client,
    monkeypatch,
):
    del anonymous_client
    add_user("admin", "correct password")
    monkeypatch.setattr(auth_routes, "verify_password_or_dummy", lambda *_args: False)
    clients = []
    try:
        for attempt in range(auth_routes.LOGIN_ACCOUNT_LIMIT):
            browser = TestClient(
                app,
                client=(f"198.51.100.{attempt + 1}", 50000),
            )
            clients.append(browser)
            response = browser.post(
                "/api/auth/login",
                json={
                    "username": " ADMIN " if attempt % 2 else "admin",
                    "password": "wrong password",
                },
            )
            assert response.status_code == 401

        blocked = TestClient(app, client=("203.0.113.1", 50000))
        clients.append(blocked)
        response = blocked.post(
            "/api/auth/login",
            json={"username": "Admin", "password": "wrong password"},
        )

        assert response.status_code == 429
        assert int(response.headers["Retry-After"]) >= 1
    finally:
        for browser in clients:
            browser.close()


def test_same_user_can_access_documents_from_a_new_login(client, pdf_document_id):
    app.dependency_overrides[get_db] = override_get_db
    second_browser = TestClient(app)
    login_test_client(second_browser, "test-user")

    response = second_browser.get(f"/api/documents/{pdf_document_id}")

    assert response.status_code == 200
    assert response.json()["id"] == pdf_document_id


def test_expired_login_session_does_not_delete_user_document(client, pdf_document_id):
    db = TestingSessionLocal()
    try:
        db_session = db.scalar(select(UserSession))
        db_session.expires_at = utc_now() - timedelta(seconds=1)
        db.commit()

        assert session_crud.cleanup_expired_sessions(db) == 1

        db_document = db.get(Document, pdf_document_id)
        assert db_document is not None
        assert db_document.user_id is not None
        assert db_document.session_id is None
    finally:
        db.close()


def test_expired_session_cleanup_keeps_file_when_commit_fails(monkeypatch):
    stored_path = Path(settings.storage_dir) / "legacy.pdf"
    stored_path.parent.mkdir(parents=True)
    stored_path.write_bytes(b"legacy document")

    db = TestingSessionLocal()
    try:
        legacy_session = UserSession(expires_at=utc_now() - timedelta(seconds=1))
        db.add(legacy_session)
        db.flush()
        db.add(
            Document(
                session_id=legacy_session.id,
                user_id=None,
                filename="legacy.pdf",
                stored_filename="legacy.pdf",
                stored_path=str(stored_path),
                content_type="application/pdf",
                size_bytes=stored_path.stat().st_size,
            )
        )
        db.commit()

        def fail_commit():
            raise RuntimeError("database commit failed")

        monkeypatch.setattr(db, "commit", fail_commit)

        with pytest.raises(RuntimeError, match="database commit failed"):
            session_crud.cleanup_expired_sessions(db)

        assert stored_path.read_bytes() == b"legacy document"
    finally:
        db.rollback()
        db.close()


def test_expired_session_cleanup_continues_after_file_delete_failure(
    monkeypatch,
    caplog,
):
    db = TestingSessionLocal()
    try:
        legacy_session = UserSession(expires_at=utc_now() - timedelta(seconds=1))
        db.add(legacy_session)
        db.flush()
        for name in ("blocked.pdf", "removable.pdf"):
            db.add(
                Document(
                    session_id=legacy_session.id,
                    user_id=None,
                    filename=name,
                    stored_filename=name,
                    stored_path=name,
                    content_type="application/pdf",
                    size_bytes=10,
                )
            )
        db.commit()

        attempted = []

        def remove_file(stored_path):
            attempted.append(stored_path)
            if stored_path == "blocked.pdf":
                raise PermissionError("file is locked")

        monkeypatch.setattr(session_crud, "remove_stored_file", remove_file)

        assert session_crud.cleanup_expired_sessions(db) == 1
        assert set(attempted) == {"blocked.pdf", "removable.pdf"}
        assert "Failed to remove an expired session document" in caplog.text
    finally:
        db.close()


def test_claim_legacy_documents_assigns_owner(monkeypatch):
    db = TestingSessionLocal()
    try:
        db_user = create_user(
            db,
            username="admin",
            password_hash=hash_password("server password"),
        )
        legacy_session = UserSession()
        db.add(legacy_session)
        db.flush()
        db_document = Document(
            session_id=legacy_session.id,
            user_id=None,
            filename="legacy.pdf",
            stored_filename="legacy.pdf",
            stored_path="legacy.pdf",
            content_type="application/pdf",
            size_bytes=10,
        )
        db.add(db_document)
        db.commit()
        document_id = db_document.id
    finally:
        db.close()

    monkeypatch.setattr(claim_legacy_cli, "init_db", lambda: None)
    monkeypatch.setattr(claim_legacy_cli, "create_session", TestingSessionLocal)

    assert claim_legacy_cli.claim_legacy_documents("admin") == 1

    db = TestingSessionLocal()
    try:
        claimed_document = db.get(Document, document_id)
        assert claimed_document.user_id == db_user.id
        assert claimed_document.session_id is None
    finally:
        db.close()
