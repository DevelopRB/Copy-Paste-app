from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class LocalStore:
    """Durable queue and file snapshot. This is the agent's copy of history until the server accepts it."""

    def __init__(self, db_path: str | Path):
        self.db_path = str(db_path)
        self.lock = threading.Lock()
        self.conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self._init()

    def _init(self) -> None:
        with self.lock:
            self.conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS queue (
                    event_id TEXT PRIMARY KEY,
                    payload TEXT NOT NULL,
                    status TEXT NOT NULL,
                    attempts INTEGER NOT NULL,
                    last_error TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS snapshot (
                    path_key TEXT PRIMARY KEY,
                    file_name TEXT NOT NULL,
                    file_path TEXT NOT NULL,
                    folder_path TEXT NOT NULL,
                    printer_name TEXT NOT NULL,
                    size INTEGER,
                    sha256 TEXT,
                    status TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS meta (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
                """
            )
            self.conn.commit()

    def close(self) -> None:
        with self.lock:
            self.conn.close()

    def enqueue(self, event: dict) -> None:
        now = _now()
        with self.lock:
            self.conn.execute(
                """
                INSERT OR IGNORE INTO queue(event_id, payload, status, attempts, last_error, created_at, updated_at)
                VALUES (?, ?, 'pending', 0, NULL, ?, ?)
                """,
                (event["event_id"], json.dumps(event), now, now),
            )
            self.conn.commit()

    def pending(self, limit: int = 50) -> list[dict]:
        with self.lock:
            rows = self.conn.execute(
                "SELECT event_id, payload, attempts FROM queue WHERE status = 'pending' ORDER BY created_at LIMIT ?",
                (limit,),
            ).fetchall()
        return [
            {"event_id": row["event_id"], "payload": json.loads(row["payload"]), "attempts": row["attempts"]}
            for row in rows
        ]

    def count_pending(self) -> int:
        with self.lock:
            row = self.conn.execute("SELECT COUNT(*) AS n FROM queue WHERE status = 'pending'").fetchone()
        return int(row["n"])

    def mark_sent(self, event_ids: list[str]) -> None:
        if not event_ids:
            return
        now = _now()
        with self.lock:
            self.conn.executemany(
                "UPDATE queue SET status = 'sent', updated_at = ?, last_error = NULL WHERE event_id = ?",
                [(now, event_id) for event_id in event_ids],
            )
            self.conn.commit()

    def mark_retry(self, event_ids: list[str], error: str) -> None:
        now = _now()
        with self.lock:
            self.conn.executemany(
                """
                UPDATE queue
                SET attempts = attempts + 1, last_error = ?, updated_at = ?, status = 'pending'
                WHERE event_id = ?
                """,
                [(error[:500], now, event_id) for event_id in event_ids],
            )
            self.conn.commit()

    def snapshot_get(self, key: str) -> dict | None:
        with self.lock:
            row = self.conn.execute("SELECT * FROM snapshot WHERE path_key = ?", (key,)).fetchone()
        return dict(row) if row else None

    def snapshot_put(self, row: dict) -> None:
        with self.lock:
            self.conn.execute(
                """
                INSERT INTO snapshot(path_key, file_name, file_path, folder_path, printer_name, size, sha256, status, updated_at)
                VALUES (:path_key, :file_name, :file_path, :folder_path, :printer_name, :size, :sha256, :status, :updated_at)
                ON CONFLICT(path_key) DO UPDATE SET
                    file_name = excluded.file_name,
                    file_path = excluded.file_path,
                    folder_path = excluded.folder_path,
                    printer_name = excluded.printer_name,
                    size = excluded.size,
                    sha256 = excluded.sha256,
                    status = excluded.status,
                    updated_at = excluded.updated_at
                """,
                row,
            )
            self.conn.commit()

    def snapshot_delete(self, key: str) -> None:
        with self.lock:
            self.conn.execute("DELETE FROM snapshot WHERE path_key = ?", (key,))
            self.conn.commit()

    def available_snapshots(self) -> list[dict]:
        with self.lock:
            rows = self.conn.execute("SELECT * FROM snapshot WHERE status = 'available'").fetchall()
        return [dict(row) for row in rows]

    def meta_get(self, key: str) -> str | None:
        with self.lock:
            row = self.conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
        return None if row is None else row["value"]

    def meta_set(self, key: str, value: str) -> None:
        with self.lock:
            self.conn.execute(
                "INSERT INTO meta(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, value),
            )
            self.conn.commit()
