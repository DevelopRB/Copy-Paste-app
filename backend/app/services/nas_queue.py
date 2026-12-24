"""Durable NAS event queue.

Detected events are written here before the main database. A failed database
write leaves the row pending. Nothing pending is deleted.
"""

from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path

from app.core.config import settings

_lock = threading.Lock()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def queue_path() -> Path:
    url = settings.database_url
    if url.startswith("sqlite:///"):
        database = Path(url.replace("sqlite:///", "", 1))
        if not database.is_absolute():
            database = Path.cwd() / database
        database.parent.mkdir(parents=True, exist_ok=True)
        return database.parent / "nas_event_queue.db"
    fallback = Path("data")
    fallback.mkdir(parents=True, exist_ok=True)
    return fallback / "nas_event_queue.db"


def _connect() -> sqlite3.Connection:
    path = queue_path()
    conn = sqlite3.connect(path, timeout=30, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=30000")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS queue (
            event_id TEXT PRIMARY KEY,
            payload TEXT NOT NULL,
            status TEXT NOT NULL,
            attempts INTEGER NOT NULL,
            last_error TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """
    )
    conn.commit()
    return conn


def enqueue(payload: dict) -> None:
    event_id = str(payload["id"])
    now = _now()
    with _lock:
        conn = _connect()
        try:
            conn.execute(
                """
                INSERT OR IGNORE INTO queue(event_id, payload, status, attempts, last_error, created_at, updated_at)
                VALUES (?, ?, 'pending', 0, NULL, ?, ?)
                """,
                (event_id, json.dumps(payload), now, now),
            )
            conn.commit()
        finally:
            conn.close()


def pending(limit: int = 100) -> list[dict]:
    with _lock:
        conn = _connect()
        try:
            rows = conn.execute(
                "SELECT event_id, payload, attempts FROM queue WHERE status = 'pending' ORDER BY created_at LIMIT ?",
                (limit,),
            ).fetchall()
        finally:
            conn.close()
    return [{"event_id": row["event_id"], "payload": json.loads(row["payload"]), "attempts": row["attempts"]} for row in rows]


def mark_written(event_id: str) -> None:
    now = _now()
    with _lock:
        conn = _connect()
        try:
            conn.execute(
                "UPDATE queue SET status = 'written', last_error = NULL, updated_at = ? WHERE event_id = ?",
                (now, event_id),
            )
            conn.commit()
        finally:
            conn.close()


def mark_error(event_id: str, error: str) -> None:
    now = _now()
    with _lock:
        conn = _connect()
        try:
            conn.execute(
                """
                UPDATE queue
                SET attempts = attempts + 1, last_error = ?, updated_at = ?
                WHERE event_id = ? AND status = 'pending'
                """,
                (error[:500], now, event_id),
            )
            conn.commit()
        finally:
            conn.close()


def pending_count() -> int:
    with _lock:
        conn = _connect()
        try:
            row = conn.execute("SELECT COUNT(*) FROM queue WHERE status = 'pending'").fetchone()
        finally:
            conn.close()
    return int(row[0] if row else 0)
