"""Consistent SQLite backups that can be copied back after the server is stopped."""

from __future__ import annotations

import sqlite3
from datetime import datetime
from pathlib import Path

from app.core.config import settings
from app.core.timeutil import utcnow


def database_file() -> Path | None:
    url = settings.database_url
    if not url.startswith("sqlite"):
        return None
    raw = url.split("///", 1)[-1]
    if not raw or raw == ":memory:":
        return None
    return Path(raw)


def backup_dir() -> Path:
    root = database_file()
    base = root.parent if root is not None else Path("data")
    folder = base / "backups"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def create_backup(now: datetime | None = None) -> Path | None:
    source_path = database_file()
    if source_path is None or not source_path.exists():
        return None
    moment = now or utcnow()
    destination = backup_dir() / f"tracking-{moment.strftime('%Y%m%d-%H%M%S')}.db"
    source = sqlite3.connect(source_path)
    target = sqlite3.connect(destination)
    try:
        source.backup(target)
    finally:
        target.close()
        source.close()
    _prune(keep=7)
    return destination


def list_backups() -> list[dict]:
    folder = backup_dir()
    rows = []
    for path in sorted(folder.glob("tracking-*.db"), reverse=True):
        rows.append({"file": path.name, "bytes": path.stat().st_size, "path": str(path)})
    return rows


def verify_backup(path: Path) -> dict:
    connection = sqlite3.connect(path)
    try:
        tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        required = {"nas_locations", "nas_nodes", "nas_events"}
        missing = sorted(required - tables)
        counts = {}
        for table in sorted(required & tables):
            counts[table] = connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
    finally:
        connection.close()
    return {"ok": not missing, "missing_tables": missing, "counts": counts}


def _prune(keep: int) -> None:
    paths = sorted(backup_dir().glob("tracking-*.db"), reverse=True)
    for path in paths[keep:]:
        path.unlink(missing_ok=True)
