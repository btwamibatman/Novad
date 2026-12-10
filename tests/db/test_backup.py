import json
import os
from pathlib import Path
import zipfile

import pytest
from sqlalchemy import create_engine, select, text

from app.backup import BackupError, create_backup, restore_backup
from app.core.config import settings
from app.models.document import Document
from tests.api.test_cases import attach, make_case
from tests.api.test_library import process
from tests.conftest import engine as test_engine


def test_backup_restores_data_and_files_into_a_fresh_installation(client, analysis_runner, tmp_path):
    doc = process(client, analysis_runner, "Договор.pdf", "Supply contract with enough readable text for OCR.")
    case_id = make_case(client, "Дело ТОО «Альфа»")
    attach(client, case_id, doc)
    client.post(f"/api/cases/{case_id}/facts", json={"document_id": doc, "key": "due_date", "value": "2026-12-20"})
    original = client.get(f"/api/documents/{doc}/download")

    archive = tmp_path / "backup.zip"
    manifest = create_backup(test_engine, Path(settings.storage_dir), archive)
    assert manifest["tables"]["documents"] == 1 and manifest["files"] >= 1
    with zipfile.ZipFile(archive) as zf:
        rows = json.loads(zf.read("tables/documents.json"))
    assert rows[0]["stored_path"].startswith("storage://")  # portable, not this machine's path

    target = create_engine(f"sqlite:///{(tmp_path / 'restored.db').as_posix()}")
    new_storage = tmp_path / "new-storage"
    restore_backup(target, new_storage, archive)

    with target.connect() as connection:
        restored = connection.execute(select(Document)).mappings().one()
        assert restored["filename"] == "Договор.pdf"
        assert Path(restored["stored_path"]).read_bytes() == original.content
        assert Path(restored["stored_path"]).is_relative_to(new_storage.resolve())
        assert connection.execute(text("SELECT name FROM cases")).scalar_one() == "Дело ТОО «Альфа»"
        assert connection.execute(text("SELECT value FROM case_facts WHERE manual")).scalar_one() == "2026-12-20"
        assert connection.execute(text("SELECT COUNT(*) FROM users")).scalar_one() >= 1

    # never over an existing installation
    with pytest.raises(BackupError, match="not empty"):
        restore_backup(target, tmp_path / "other-storage", archive)
    target.dispose()


def test_restore_rejects_foreign_and_unsafe_archives(tmp_path):
    engine = create_engine(f"sqlite:///{(tmp_path / 'x.db').as_posix()}")
    foreign = tmp_path / "foreign.zip"
    with zipfile.ZipFile(foreign, "w") as zf:
        zf.writestr("hello.txt", "hi")
    with pytest.raises(BackupError, match="manifest"):
        restore_backup(engine, tmp_path / "s1", foreign)

    unsafe = tmp_path / "unsafe.zip"
    with zipfile.ZipFile(unsafe, "w") as zf:
        zf.writestr("manifest.json", json.dumps({"format": 1, "created_at": "x", "tables": {}, "files": 1}))
        zf.writestr("files/../../evil.txt", "x")
    with pytest.raises(BackupError, match="Unsafe"):
        restore_backup(engine, tmp_path / "s2", unsafe)
    assert not (tmp_path / "evil.txt").exists()
    engine.dispose()


@pytest.mark.skipif(not os.environ.get("MIGRATION_TEST_DATABASE_URL"), reason="needs an empty PostgreSQL database")
def test_restore_into_postgres_keeps_ids_usable(client, analysis_runner, tmp_path):
    from tests.db.test_migrations import _reset

    doc = process(client, analysis_runner, "a.pdf", "Supply contract with enough readable text for OCR.")
    attach(client, make_case(client), doc)
    archive = tmp_path / "backup.zip"
    create_backup(test_engine, Path(settings.storage_dir), archive)

    url = os.environ["MIGRATION_TEST_DATABASE_URL"]
    _reset(url)
    target = create_engine(url)
    try:
        restore_backup(target, tmp_path / "pg-storage", archive)
        with target.begin() as connection:
            user_id = connection.execute(text("SELECT MIN(id) FROM users")).scalar_one()
            # a new row after restore must not collide with restored ids
            connection.execute(text(
                "INSERT INTO cases (user_id, name, created_at) VALUES (:u, 'new', CURRENT_TIMESTAMP)"
            ), {"u": user_id})
            assert connection.execute(text("SELECT COUNT(*) FROM cases")).scalar_one() == 2
    finally:
        target.dispose()
        _reset(url)
