"""Alembic migrations against a real database.

The rest of the suite builds the schema with `create_all`, so a migration that forgets a
column (or breaks on PostgreSQL) would only be found in production. These tests run the
migration chain on SQLite always, and on PostgreSQL when MIGRATION_TEST_DATABASE_URL points
to an EMPTY throwaway database (CI starts one; locally: docker run postgres:16).
"""
from __future__ import annotations

import os
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
import pytest
from sqlalchemy import create_engine, inspect, text

from app import models  # noqa: F401  (registers every table on Base.metadata)
from app.core.config import settings
from app.core.database import Base
from app.core.migrations import migrate_database

ROOT = Path(__file__).resolve().parents[2]


def _targets(tmp_path: Path) -> list[str]:
    urls = [f"sqlite:///{(tmp_path / 'migrations.db').as_posix()}"]
    if os.environ.get("MIGRATION_TEST_DATABASE_URL"):
        urls.append(os.environ["MIGRATION_TEST_DATABASE_URL"])
    return urls


def _alembic(url: str, monkeypatch) -> Config:
    monkeypatch.setattr(settings, "database_url", url)  # alembic/env.py reads it on every command
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "alembic"))
    return config


def _reset(url: str) -> None:
    engine = create_engine(url)
    with engine.begin() as connection:
        if engine.dialect.name == "postgresql":
            connection.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public"))
        else:
            for table in reversed(inspect(connection).get_table_names()):
                connection.execute(text(f'DROP TABLE "{table}"'))
    engine.dispose()


def _schema(url: str) -> dict[str, set[str]]:
    engine = create_engine(url)
    inspector = inspect(engine)
    schema = {
        table: {column["name"] for column in inspector.get_columns(table)}
        for table in inspector.get_table_names() if table != "alembic_version"
    }
    engine.dispose()
    return schema


def _model_schema() -> dict[str, set[str]]:
    return {name: {column.name for column in table.columns} for name, table in Base.metadata.tables.items()}


@pytest.fixture(params=["sqlite", "postgresql"])
def database_url(request, tmp_path):
    urls = {url.split(":", 1)[0].split("+", 1)[0]: url for url in _targets(tmp_path)}
    if request.param not in urls:
        pytest.skip("set MIGRATION_TEST_DATABASE_URL to an empty PostgreSQL database")
    url = urls[request.param]
    _reset(url)
    yield url
    _reset(url)


def _version(url: str) -> str:
    engine = create_engine(url)
    with engine.connect() as connection:
        version = connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
    engine.dispose()
    return version


def _head() -> str:
    return ScriptDirectory.from_config(Config(str(ROOT / "alembic.ini"))).get_current_head()


def test_start_up_migration_builds_exactly_the_model_schema(database_url):
    """What the API and the worker run on every start (app.core.database.init_db)."""
    engine = create_engine(database_url)
    migrate_database(engine)
    migrate_database(engine)  # a second start changes nothing
    engine.dispose()
    assert _schema(database_url) == _model_schema()
    assert _version(database_url) == _head()


def test_migrations_downgrade_and_upgrade_again(database_url, monkeypatch):
    engine = create_engine(database_url)
    migrate_database(engine)
    engine.dispose()
    config = _alembic(database_url, monkeypatch)
    # the recent migrations; older downgrades are not supported on a create_all-built database
    command.downgrade(config, "20260915_0012")
    assert "case_documents" not in _schema(database_url)
    command.upgrade(config, "head")
    assert _schema(database_url) == _model_schema()


def test_old_database_gets_new_columns(database_url, monkeypatch):
    """A database left at the previous release is upgraded on start, data kept."""
    engine = create_engine(database_url)
    migrate_database(engine)
    config = _alembic(database_url, monkeypatch)
    command.downgrade(config, "20261210_0013")
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO users (id, username, password_hash, is_active, created_at) "
            "VALUES (1, 'lawyer', 'x', true, CURRENT_TIMESTAMP)"
        ))
        connection.execute(text("INSERT INTO cases (id, user_id, name, created_at) VALUES (1, 1, 'A', CURRENT_TIMESTAMP)"))
    migrate_database(engine)
    with engine.connect() as connection:
        assert connection.execute(text("SELECT name FROM cases")).scalar_one() == "A"
    engine.dispose()
    assert _schema(database_url) == _model_schema()


def test_single_migration_head():
    script = ScriptDirectory.from_config(Config(str(ROOT / "alembic.ini")))
    assert len(script.get_heads()) == 1


def test_concurrent_start_on_a_fresh_sqlite_file_migrates_once(tmp_path, monkeypatch):
    """API and worker are separate processes starting together on a new SQLite file."""
    import subprocess
    import sys

    url = f"sqlite:///{(tmp_path / 'race.db').as_posix()}"
    env = {**os.environ, "DATABASE_URL": url}
    script = "from app.core.database import init_db; init_db()"
    processes = [
        subprocess.Popen([sys.executable, "-c", script], cwd=ROOT, env=env,
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        for _ in range(3)
    ]
    results = [process.communicate(timeout=120) for process in processes]
    for process, (_, stderr) in zip(processes, results):
        assert process.returncode == 0, stderr[-2000:]

    head = ScriptDirectory.from_config(_alembic(url, monkeypatch)).get_current_head()
    engine = create_engine(url)
    try:
        with engine.connect() as connection:
            assert connection.execute(text("SELECT version_num FROM alembic_version")).scalars().all() == [head]
    finally:
        engine.dispose()
