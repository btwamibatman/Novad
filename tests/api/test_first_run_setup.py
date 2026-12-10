from app.core.database import get_db
from app.main import app
from tests.conftest import add_user, override_get_db


def test_first_run_creates_the_admin_once(anonymous_client, monkeypatch):
    monkeypatch.setitem(app.dependency_overrides, get_db, override_get_db)
    assert anonymous_client.get("/api/auth/setup").json() == {"needed": True}

    short = anonymous_client.post("/api/auth/setup", json={"username": "admin", "password": "short"})
    assert short.status_code == 422

    created = anonymous_client.post("/api/auth/setup", json={"username": " Lawyer ", "password": "a long password"})
    assert created.status_code == 201
    assert created.json()["user"]["username"] == "lawyer"
    assert anonymous_client.get("/api/auth/me").status_code == 200  # signed in right away

    assert anonymous_client.get("/api/auth/setup").json() == {"needed": False}
    again = anonymous_client.post("/api/auth/setup", json={"username": "intruder", "password": "another long one"})
    assert again.status_code == 409


def test_setup_is_closed_when_users_exist(anonymous_client):
    add_user("existing-user")
    assert anonymous_client.get("/api/auth/setup").json() == {"needed": False}
    response = anonymous_client.post("/api/auth/setup", json={"username": "x", "password": "a long password"})
    assert response.status_code == 409
