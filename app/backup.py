"""Back up and restore everything Novad keeps: every table and every stored file.

    python -m app.backup create [backup.zip]     # default: backups/novad-YYYYmmdd-HHMMSS.zip
    python -m app.backup restore backup.zip      # into an EMPTY database and storage dir

The archive is portable: rows are JSON (SQLite <-> PostgreSQL both work) and file paths are
stored relative to the storage directory, so a backup restores on another machine.
It contains client documents in plain form: keep it on an encrypted disk.
"""
from __future__ import annotations

import argparse
import base64
from datetime import date, datetime, timezone
from decimal import Decimal
import json
from pathlib import Path
import shutil
import sys
import zipfile

from sqlalchemy import Date, DateTime, Integer, func, select, text
from sqlalchemy.engine import Engine

FORMAT_VERSION = 1
STORAGE_PREFIX = "storage://"
# columns that hold a path to a file inside the storage directory
PATH_COLUMNS = {
    "documents": ("stored_path",),
    "document_artifacts": ("stored_path",),
    "tool_jobs": ("source_path", "result_path"),
}


class BackupError(RuntimeError):
    pass


def _encode(value):
    if isinstance(value, datetime):
        return {"__datetime__": value.isoformat()}
    if isinstance(value, date):
        return {"__date__": value.isoformat()}
    if isinstance(value, Decimal):
        return {"__decimal__": str(value)}
    if isinstance(value, (bytes, bytearray, memoryview)):
        return {"__bytes__": base64.b64encode(bytes(value)).decode()}
    return value


def _decode(value, column):
    if isinstance(value, dict) and len(value) == 1:
        (tag, raw), = value.items()
        if tag == "__datetime__":
            return datetime.fromisoformat(raw)
        if tag == "__date__":
            return date.fromisoformat(raw)
        if tag == "__decimal__":
            return Decimal(raw)
        if tag == "__bytes__":
            return base64.b64decode(raw)
    if isinstance(value, str) and isinstance(column.type, DateTime):
        return datetime.fromisoformat(value)  # SQLite may hand datetimes back as text
    if isinstance(value, str) and isinstance(column.type, Date):
        return date.fromisoformat(value)
    return value


def _relative_to_storage(path: str | None, storage: Path) -> str | None:
    if not path:
        return path
    candidate = Path(path)
    if not candidate.is_absolute():  # same rule as file_storage.resolve_stored_path
        try:
            candidate.relative_to(storage)
        except ValueError:
            candidate = storage / candidate
    try:
        return STORAGE_PREFIX + candidate.resolve().relative_to(storage.resolve()).as_posix()
    except ValueError:
        return path  # outside storage: kept as is, the file is not in the archive


def _tables():
    from app import models  # noqa: F401
    from app.core.database import Base

    return [table for table in Base.metadata.sorted_tables]


def create_backup(engine: Engine, storage_dir: Path, output: Path) -> dict:
    from app.core.migrations import migrate_database

    migrate_database(engine)  # a consistent, current schema
    output.parent.mkdir(parents=True, exist_ok=True)
    counts: dict[str, int] = {}
    files = 0
    with engine.connect() as connection, zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archive:
        revision = connection.execute(text("SELECT version_num FROM alembic_version")).scalar()
        for table in _tables():
            rows = []
            for row in connection.execute(select(table)).mappings():
                item = {key: _encode(value) for key, value in row.items()}
                for column in PATH_COLUMNS.get(table.name, ()):
                    item[column] = _relative_to_storage(item.get(column), storage_dir)
                rows.append(item)
            counts[table.name] = len(rows)
            archive.writestr(f"tables/{table.name}.json", json.dumps(rows, ensure_ascii=False))
        if storage_dir.exists():
            for path in sorted(storage_dir.rglob("*")):
                if path.is_file():
                    archive.write(path, f"files/{path.relative_to(storage_dir).as_posix()}")
                    files += 1
        manifest = {
            "format": FORMAT_VERSION,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "alembic_revision": revision,
            "tables": counts,
            "files": files,
        }
        archive.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
    return manifest


def _safe_member(name: str) -> Path:
    relative = Path(name)
    if relative.is_absolute() or ".." in relative.parts:
        raise BackupError(f"Unsafe path in archive: {name}")
    return relative


def restore_backup(engine: Engine, storage_dir: Path, source: Path) -> dict:
    from app.core.migrations import migrate_database

    with zipfile.ZipFile(source) as archive:
        try:
            manifest = json.loads(archive.read("manifest.json"))
        except KeyError as error:
            raise BackupError("Not a Novad backup: manifest.json is missing") from error
        if manifest.get("format") != FORMAT_VERSION:
            raise BackupError(f"Unsupported backup format {manifest.get('format')}")

        migrate_database(engine)
        tables = _tables()
        with engine.connect() as connection:
            if any(connection.execute(select(func.count()).select_from(t)).scalar() for t in tables):
                raise BackupError("The database is not empty. Restore only into a fresh installation.")
        if storage_dir.exists() and any(storage_dir.iterdir()):
            raise BackupError(f"The storage directory {storage_dir} is not empty.")

        storage_dir.mkdir(parents=True, exist_ok=True)
        root = storage_dir.resolve()
        for name in archive.namelist():
            if name.startswith("files/") and not name.endswith("/"):
                target = root / _safe_member(name[len("files/"):])
                target.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(name) as src, target.open("wb") as dst:
                    shutil.copyfileobj(src, dst)

        with engine.begin() as connection:
            for table in tables:
                try:
                    rows = json.loads(archive.read(f"tables/{table.name}.json"))
                except KeyError:
                    continue  # table added after the backup was made
                columns = {column.name: column for column in table.columns}
                prepared = []
                for row in rows:
                    item = {k: _decode(v, columns[k]) for k, v in row.items() if k in columns}
                    for column in PATH_COLUMNS.get(table.name, ()):
                        value = item.get(column)
                        if isinstance(value, str) and value.startswith(STORAGE_PREFIX):
                            item[column] = str(root / _safe_member(value[len(STORAGE_PREFIX):]))
                    prepared.append(item)
                if prepared:
                    connection.execute(table.insert(), prepared)
            if connection.dialect.name == "postgresql":
                for table in tables:
                    id_column = table.columns.get("id")
                    if id_column is not None and isinstance(id_column.type, Integer) and id_column.primary_key:
                        connection.execute(text(
                            f"SELECT setval(pg_get_serial_sequence('{table.name}', 'id'), "
                            f"COALESCE((SELECT MAX(id) FROM {table.name}), 0) + 1, false)"
                        ))
    return manifest


def main(argv: list[str] | None = None) -> int:
    from app.core.config import settings
    from app.core.database import get_engine

    parser = argparse.ArgumentParser(prog="python -m app.backup", description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="action", required=True)
    create = sub.add_parser("create", help="write a backup archive")
    create.add_argument("output", nargs="?", type=Path)
    restore = sub.add_parser("restore", help="restore an archive into an empty installation")
    restore.add_argument("source", type=Path)
    args = parser.parse_args(argv)

    storage = Path(settings.storage_dir)
    try:
        if args.action == "create":
            output = args.output or Path("backups") / f"novad-{datetime.now():%Y%m%d-%H%M%S}.zip"
            manifest = create_backup(get_engine(), storage, output)
            print(f"Backup written to {output.resolve()}")
        else:
            manifest = restore_backup(get_engine(), storage, args.source)
            print(f"Restored backup from {manifest['created_at']}")
    except BackupError as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    print(f"Tables: {sum(manifest['tables'].values())} rows, files: {manifest['files']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
