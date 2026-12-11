import asyncio
from threading import Event
import time

from fastapi import HTTPException
import pytest
from sqlalchemy.exc import OperationalError

from app import main as main_module
from app.core.config import settings


class FakeSession:
    def __init__(self) -> None:
        self.rolled_back = False
        self.closed = False

    def rollback(self) -> None:
        self.rolled_back = True

    def close(self) -> None:
        self.closed = True


def test_ready_checks_database_without_authentication(anonymous_client, monkeypatch):
    monkeypatch.setattr(settings, "database_url", "sqlite://")

    response = anonymous_client.get("/ready")

    assert response.status_code == 200
    assert response.json() == {"status": "ready"}


def test_database_outage_fails_ready_but_not_health(anonymous_client, monkeypatch):
    def unavailable():
        raise OperationalError("SELECT 1", {}, Exception("private connection details"))

    monkeypatch.setattr(main_module, "check_database_ready", unavailable)

    response = anonymous_client.get("/ready")

    assert response.status_code == 503
    assert response.json() == {"detail": "Database is unavailable"}
    assert anonymous_client.get("/health").status_code == 200


def test_ready_times_out_even_when_database_resolution_blocks(monkeypatch):
    release = Event()
    monkeypatch.setattr(main_module, "READINESS_TIMEOUT_SECONDS", 0.05)
    monkeypatch.setattr(main_module, "check_database_ready", lambda: release.wait(2))

    async def check():
        started = time.monotonic()
        try:
            with pytest.raises(HTTPException) as error:
                await main_module.readiness_check()
            assert error.value.status_code == 503
            assert time.monotonic() - started < 1
        finally:
            release.set()

    asyncio.run(check())


def test_session_cleanup_loop_continues_after_failure(monkeypatch, caplog):
    sessions = [FakeSession(), FakeSession()]
    cleanup_calls = []
    sleep_calls = 0

    async def controlled_sleep(_seconds):
        nonlocal sleep_calls
        sleep_calls += 1
        if sleep_calls > 2:
            raise asyncio.CancelledError

    def cleanup(db):
        cleanup_calls.append(db)
        if len(cleanup_calls) == 1:
            raise RuntimeError("temporary database failure")

    monkeypatch.setattr(main_module.asyncio, "sleep", controlled_sleep)
    monkeypatch.setattr(main_module, "create_session", lambda: sessions.pop(0))
    monkeypatch.setattr(main_module, "cleanup_expired_sessions", cleanup)

    with pytest.raises(asyncio.CancelledError):
        asyncio.run(main_module.cleanup_expired_sessions_loop())

    first, second = cleanup_calls
    assert first.rolled_back is True
    assert first.closed is True
    assert second.rolled_back is False
    assert second.closed is True
    assert "Expired session cleanup failed" in caplog.text


def test_health_returns_ok(client):
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "project": "Novad",
    }


@pytest.mark.parametrize("path", ["/health", "/missing"])
def test_responses_include_browser_security_headers(anonymous_client, path):
    response = anonymous_client.get(path)

    assert response.headers["Permissions-Policy"] == (
        "camera=(), geolocation=(), microphone=()"
    )
    assert response.headers["Referrer-Policy"] == "no-referrer"
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"


def test_untrusted_host_is_rejected(anonymous_client):
    response = anonymous_client.get(
        "/health",
        headers={"Host": "attacker.example"},
    )

    assert response.status_code == 400
    assert response.text == "Invalid host header"
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"


def test_web_interface_returns_vue_entrypoint(client, monkeypatch, tmp_path):
    index_path = tmp_path / "index.html"
    index_path.write_text(
        (
            '<!doctype html><html><head><title>Document Console</title></head>'
            '<body><div id="app"></div>'
            '<script type="module" src="/web/dist/assets/index-test.js"></script>'
            "</body></html>"
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(main_module, "WEB_INDEX", index_path)

    response = client.get("/")

    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]
    assert "Document Console" in response.text
    assert '<div id="app"></div>' in response.text
    assert 'type="module"' in response.text
    assert "/web/dist/assets/" in response.text
    assert "/web/app.js" not in response.text


def test_web_interface_reports_missing_frontend_build(
    anonymous_client,
    monkeypatch,
    tmp_path,
):
    monkeypatch.setattr(main_module, "WEB_INDEX", tmp_path / "missing-index.html")

    response = anonymous_client.get("/")

    assert response.status_code == 503
    assert response.json() == {
        "detail": "Frontend build is unavailable; run npm run build in frontend/"
    }


def test_every_client_route_serves_the_web_interface(anonymous_client, monkeypatch, tmp_path):
    """A reload on any page of the Vue app must get index.html, not a 404."""
    import re
    from pathlib import Path

    index_path = tmp_path / "index.html"
    index_path.write_text('<div id="app"></div>', encoding="utf-8")
    monkeypatch.setattr(main_module, "WEB_INDEX", index_path)
    router_source = (Path(__file__).resolve().parents[2] / "frontend" / "src" / "router.ts").read_text(encoding="utf-8")
    paths = [path for path in re.findall(r"path: '([^']+)'", router_source) if "pathMatch" not in path]
    assert "/cases/:id" in paths and "/library" in paths

    for path in paths:
        response = anonymous_client.get(path.replace(":id", "7"))
        assert response.status_code == 200, path
        assert '<div id="app"></div>' in response.text, path
