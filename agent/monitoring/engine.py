from __future__ import annotations

import logging
import os
import threading
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone

from config.store import FolderConfig
from core.paths import path_key
from database.local_db import LocalStore
from monitoring.classifier import classify_stable_file
from monitoring.files import can_read, file_type, is_ignored, safe_size, sha256_file

logger = logging.getLogger("filetrack.monitor")


class SystemClock:
    def now(self) -> datetime:
        return datetime.now(timezone.utc)


@dataclass
class PendingFile:
    path: str
    first_detected: datetime
    last_size: int | None
    stable_since: datetime | None
    folder: FolderConfig


class MonitorEngine:
    """Turns filesystem notices into one confirmed event per real change.

    Arrival time is the first notice. Completion time is when the size has held
    steady and the file can be read. Windows created/modified timestamps are never used.
    """

    def __init__(self, store: LocalStore, stable_seconds: float = 2.0, clock=None):
        self.store = store
        self.stable_seconds = stable_seconds
        self.clock = clock or SystemClock()
        self.folders: list[FolderConfig] = []
        self.pending: dict[str, PendingFile] = {}
        self.lock = threading.RLock()

    def set_folders(self, folders: list[FolderConfig]) -> None:
        self.folders = [folder for folder in folders if folder.enabled and folder.path]

    def folder_for(self, path: str) -> FolderConfig | None:
        key = path_key(path)
        best: FolderConfig | None = None
        best_len = -1
        for folder in self.folders:
            if not folder.enabled:
                continue
            root = path_key(folder.path)
            if key == root:
                continue
            if not (key.startswith(root + "\\")):
                continue
            parent = path_key(os.path.dirname(path))
            if not folder.recursive and parent != root:
                continue
            if len(root) > best_len:
                best = folder
                best_len = len(root)
        return best

    def on_created(self, path: str) -> None:
        with self.lock:
            self._schedule(path)

    def on_modified(self, path: str) -> None:
        with self.lock:
            self._schedule(path)

    def on_deleted(self, path: str) -> None:
        with self.lock:
            self._on_deleted(path)

    def _on_deleted(self, path: str) -> None:
        if is_ignored(path):
            return
        key = path_key(path)
        self.pending.pop(key, None)
        folder = self.folder_for(path)
        if folder is None:
            return
        previous = self.store.snapshot_get(key)
        if previous is None or previous.get("status") == "deleted":
            return
        now = self.clock.now()
        self._emit(
            event_type="FILE_DELETED",
            path=previous["file_path"],
            folder=folder,
            detected_at=now,
            completed_at=now,
            size=previous.get("size"),
            digest=previous.get("sha256"),
            previous_hash=previous.get("sha256"),
            status="deleted",
            source="live",
            notes=None,
            previous_path=None,
            previous_name=None,
        )
        previous["status"] = "deleted"
        previous["updated_at"] = now.isoformat()
        self.store.snapshot_put(previous)

    def on_moved(self, src: str, dest: str) -> None:
        with self.lock:
            self._on_moved(src, dest)

    def _on_moved(self, src: str, dest: str) -> None:
        if is_ignored(src) and is_ignored(dest):
            return
        src_folder = self.folder_for(src)
        dest_folder = self.folder_for(dest)
        self.pending.pop(path_key(src), None)
        if src_folder and dest_folder:
            same_dir = path_key(os.path.dirname(src)) == path_key(os.path.dirname(dest))
            event_type = "FILE_RENAMED" if same_dir else "FILE_MOVED"
            previous = self.store.snapshot_get(path_key(src))
            now = self.clock.now()
            digest = previous.get("sha256") if previous else None
            size = previous.get("size") if previous else safe_size(dest)
            self._emit(
                event_type=event_type,
                path=dest,
                folder=dest_folder,
                detected_at=now,
                completed_at=now,
                size=size,
                digest=digest,
                previous_hash=digest,
                status="available",
                source="live",
                notes=None,
                previous_path=src,
                previous_name=os.path.basename(src),
            )
            if previous:
                self.store.snapshot_delete(path_key(src))
            self.store.snapshot_put(self._snapshot(dest, dest_folder, size, digest, "available", now))
            return
        if src_folder and not dest_folder:
            self._on_deleted(src)
            return
        if dest_folder:
            self._schedule(dest)

    def poll(self) -> None:
        with self.lock:
            self._poll()

    def _poll(self) -> None:
        now = self.clock.now()
        for key, pending in list(self.pending.items()):
            if is_ignored(pending.path) or not os.path.isfile(pending.path):
                self.pending.pop(key, None)
                continue
            size = safe_size(pending.path)
            if size is None or not can_read(pending.path) or size != pending.last_size:
                pending.last_size = size
                pending.stable_since = None
                continue
            if pending.stable_since is None:
                pending.stable_since = now
                continue
            elapsed = (now - pending.stable_since).total_seconds()
            if elapsed >= self.stable_seconds and self._finalize(pending, now):
                self.pending.pop(key, None)

    def reconcile(self) -> None:
        """Record files found at startup without pretending we saw the original copy."""
        with self.lock:
            self._reconcile()

    def _reconcile(self) -> None:
        now = self.clock.now()
        if self.store.meta_get("last_started_at"):
            previous_stop = self.store.meta_get("last_stopped_at") or "unknown"
            clean = self.store.meta_get("clean_shutdown") == "1"
            note = (
                f"Monitoring resumed. Previous stop: {previous_stop}. "
                + (
                    "The previous shutdown was clean."
                    if clean
                    else "The agent was not running for part of this window, so arrivals during the gap were not observed."
                )
            )
            self.store.enqueue(
                {
                    "event_id": str(uuid.uuid4()),
                    "event_type": "MONITORING_GAP",
                    "file_name": "",
                    "file_path": "",
                    "previous_path": None,
                    "previous_name": None,
                    "printer_name": "",
                    "folder_path": "",
                    "file_size": None,
                    "file_type": None,
                    "sha256": None,
                    "previous_sha256": None,
                    "detected_at": now.isoformat(),
                    "copy_completed_at": None,
                    "timestamp_source": "reconciliation",
                    "monitoring_reliable": False,
                    "status_after": "processing",
                    "notes": note,
                }
            )
        seen: set[str] = set()
        for folder in self.folders:
            for file_path in self._iter_files(folder):
                if is_ignored(file_path):
                    continue
                key = path_key(file_path)
                seen.add(key)
                try:
                    digest = sha256_file(file_path)
                except OSError:
                    logger.warning("Could not read %s during startup reconciliation", file_path)
                    continue
                size = safe_size(file_path)
                previous = self.store.snapshot_get(key)
                kind = classify_stable_file(previous, os.path.basename(file_path), digest)
                if kind is None:
                    continue
                self._emit(
                    event_type=kind,
                    path=file_path,
                    folder=folder,
                    detected_at=now,
                    completed_at=now,
                    size=size,
                    digest=digest,
                    previous_hash=previous.get("sha256") if previous else None,
                    status="available",
                    source="reconciliation",
                    notes="File was present when monitoring started. This timestamp is not the original copy time.",
                    previous_path=None,
                    previous_name=None,
                )
                self.store.snapshot_put(self._snapshot(file_path, folder, size, digest, "available", now))
        for previous in self.store.available_snapshots():
            if previous["path_key"] in seen:
                continue
            if self.folder_for(previous["file_path"]) is None:
                continue
            self._emit(
                event_type="FILE_DELETED",
                path=previous["file_path"],
                folder=self.folder_for(previous["file_path"]),
                detected_at=now,
                completed_at=now,
                size=previous.get("size"),
                digest=previous.get("sha256"),
                previous_hash=previous.get("sha256"),
                status="deleted",
                source="reconciliation",
                notes="File was missing when monitoring started. Deletion time is the resume time, not the exact removal time.",
                previous_path=None,
                previous_name=None,
            )
            previous["status"] = "deleted"
            previous["updated_at"] = now.isoformat()
            self.store.snapshot_put(previous)
        self.store.meta_set("last_started_at", now.isoformat())
        self.store.meta_set("clean_shutdown", "0")

    def mark_stopped(self) -> None:
        now = self.clock.now()
        self.store.meta_set("last_stopped_at", now.isoformat())
        self.store.meta_set("clean_shutdown", "1")

    def _schedule(self, path: str) -> None:
        if is_ignored(path):
            return
        folder = self.folder_for(path)
        if folder is None or not os.path.isfile(path):
            return
        key = path_key(path)
        size = safe_size(path)
        now = self.clock.now()
        current = self.pending.get(key)
        if current is None:
            self.pending[key] = PendingFile(
                path=path,
                first_detected=now,
                last_size=size,
                stable_since=now if size is not None else None,
                folder=folder,
            )
            return
        if size != current.last_size:
            current.last_size = size
            current.stable_since = None

    def _finalize(self, pending: PendingFile, now: datetime) -> bool:
        try:
            size_before = os.path.getsize(pending.path)
            digest = sha256_file(pending.path)
            size_after = os.path.getsize(pending.path)
        except OSError:
            pending.stable_since = None
            return False
        if size_before != size_after:
            pending.last_size = size_after
            pending.stable_since = None
            return False
        previous = self.store.snapshot_get(path_key(pending.path))
        kind = classify_stable_file(previous, os.path.basename(pending.path), digest)
        if kind is None:
            return True
        self._emit(
            event_type=kind,
            path=pending.path,
            folder=pending.folder,
            detected_at=pending.first_detected,
            completed_at=now,
            size=size_after,
            digest=digest,
            previous_hash=previous.get("sha256") if previous else None,
            status="available",
            source="live",
            notes=None,
            previous_path=None,
            previous_name=None,
        )
        self.store.snapshot_put(self._snapshot(pending.path, pending.folder, size_after, digest, "available", now))
        return True

    def _emit(self, **kwargs) -> None:
        folder: FolderConfig | None = kwargs["folder"]
        detected: datetime = kwargs["detected_at"]
        completed: datetime | None = kwargs["completed_at"]
        source = kwargs["source"]
        event = {
            "event_id": str(uuid.uuid4()),
            "event_type": kwargs["event_type"],
            "file_name": os.path.basename(kwargs["path"]) if kwargs["path"] else "",
            "file_path": kwargs["path"],
            "previous_path": kwargs["previous_path"],
            "previous_name": kwargs["previous_name"],
            "printer_name": folder.printer_name if folder else "",
            "folder_path": folder.path if folder else "",
            "file_size": kwargs["size"],
            "file_type": file_type(kwargs["path"]) if kwargs["path"] else None,
            "sha256": kwargs["digest"],
            "previous_sha256": kwargs["previous_hash"],
            "detected_at": detected.isoformat(),
            "copy_completed_at": completed.isoformat() if completed else None,
            "timestamp_source": source,
            "monitoring_reliable": source == "live",
            "status_after": kwargs["status"],
            "notes": kwargs["notes"],
        }
        self.store.enqueue(event)
        logger.info(
            "%s %s detected %s completed %s source %s",
            event["event_type"],
            event["file_name"],
            event["detected_at"],
            event["copy_completed_at"],
            source,
        )

    def _snapshot(self, path: str, folder: FolderConfig, size, digest, status: str, now: datetime) -> dict:
        return {
            "path_key": path_key(path),
            "file_name": os.path.basename(path),
            "file_path": path,
            "folder_path": folder.path,
            "printer_name": folder.printer_name,
            "size": size,
            "sha256": digest,
            "status": status,
            "updated_at": now.isoformat(),
        }

    def _iter_files(self, folder: FolderConfig):
        root = folder.path
        if not os.path.isdir(root):
            return
        if folder.recursive:
            for dirpath, dirnames, filenames in os.walk(root):
                dirnames[:] = [name for name in dirnames if not name.startswith(".")]
                for name in filenames:
                    yield os.path.join(dirpath, name)
            return
        for name in os.listdir(root):
            full = os.path.join(root, name)
            if os.path.isfile(full):
                yield full
