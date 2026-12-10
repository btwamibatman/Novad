"""Bring the database schema up to date on start-up.

The first migrations alter tables (documents, users) that only `create_all` creates, so the
chain is: create missing tables, then run every migration (each one checks what exists).
Running it on every start means a lawyer who updates Novad never has to run Alembic by hand,
and an existing database gets new columns instead of crashing on them.
"""
from __future__ import annotations

import logging
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import text

logger = logging.getLogger(__name__)
ROOT = Path(__file__).resolve().parents[2]
# API and worker start together: on PostgreSQL only one of them migrates at a time
_ADVISORY_LOCK_ID = 7_351_062


def migrate_database(engine) -> None:
    from app import models  # noqa: F401  (registers every table)
    from app.core.database import Base

    with engine.connect() as connection:
        postgres = connection.dialect.name == "postgresql"
        if postgres:
            connection.execute(text("SELECT pg_advisory_lock(:id)"), {"id": _ADVISORY_LOCK_ID})
            connection.commit()
        try:
            Base.metadata.create_all(bind=connection)
            connection.commit()
            config = Config(str(ROOT / "alembic.ini"))
            config.set_main_option("script_location", str(ROOT / "alembic"))
            config.attributes["connection"] = connection
            command.upgrade(config, "head")
            connection.commit()
        finally:
            if postgres:
                connection.execute(text("SELECT pg_advisory_unlock(:id)"), {"id": _ADVISORY_LOCK_ID})
                connection.commit()
    logger.info("Database schema is up to date")
