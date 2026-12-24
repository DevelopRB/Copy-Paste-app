import hashlib
import json
import os
import time
from datetime import datetime, timedelta, timezone

import httpx
import pytest

from config.store import FolderConfig
from core.startup import set_run_at_startup
from database.local_db import LocalStore
from monitoring.classifier import classify_stable_file
from monitoring.engine import MonitorEngine
from monitoring.files import sha256_file
from monitoring.watcher import FolderWatcher
from synchronization.client import SyncClient, SyncWorker


class Clock:
    def __init__(self):
        self.current = datetime(2026, 11, 6, 5, 0, 15, tzinfo=timezone.utc)

    def now(self):
        return self.current

    def advance(self, seconds: float) -> None:
        self.current += timedelta(seconds=seconds)


def engine_for(tmp_path, seconds=2.0):
    store = LocalStore(tmp_path / "agent.db")
    clock = Clock()
    engine = MonitorEngine(store, stable_seconds=seconds, clock=clock)
    return store, clock, engine


def confirm(engine: MonitorEngine, clock: Clock, seconds: float = 2.0) -> None:
    clock.advance(seconds)
    engine.poll()


def test_classifier_distinguishes_add_modify_replace_and_duplicates():
    assert classify_stable_file(None, "a.pdf", "abc") == "FILE_ADDED"
    same = {"status": "available", "sha256": "abc", "file_name": "a.pdf"}
    assert classify_stable_file(same, "a.pdf", "abc") is None
    assert classify_stable_file(same, "a.pdf", "def") == "FILE_MODIFIED"
    deleted = {"status": "deleted", "sha256": "abc", "file_name": "a.pdf"}
    assert classify_stable_file(deleted, "a.pdf", "zzz") == "FILE_REPLACED"


def test_new_file_records_detection_and_completion_separately(tmp_path):
    store, clock, engine = engine_for(tmp_path)
    folder = tmp_path / "Printer 1"
    folder.mkdir()
    engine.set_folders([FolderConfig(str(folder), "Printer 1")])
    target = folder / "9789354401234.pdf"
    target.write_bytes(b"%PDF-1.4 sample")
    engine.on_created(str(target))
    engine.poll()
    assert store.count_pending() == 0
    confirm(engine, clock)
    pending = store.pending()
    assert len(pending) == 1
    payload = pending[0]["payload"]
    assert payload["event_type"] == "FILE_ADDED"
    assert payload["timestamp_source"] == "live"
    assert payload["monitoring_reliable"] is True
    assert payload["detected_at"] == "2026-11-06T05:00:15+00:00"
    assert payload["copy_completed_at"] == "2026-11-06T05:00:17+00:00"
    assert payload["sha256"] == hashlib.sha256(b"%PDF-1.4 sample").hexdigest()
    assert payload["printer_name"] == "Printer 1"
    assert "st_mtime" not in payload


def test_growing_file_is_not_confirmed_until_the_size_holds(tmp_path):
    store, clock, engine = engine_for(tmp_path, seconds=2)
    folder = tmp_path / "Printer 1"
    folder.mkdir()
    engine.set_folders([FolderConfig(str(folder), "Printer 1")])
    target = folder / "large.pdf"
    target.write_bytes(b"a" * 100)
    engine.on_created(str(target))
    target.write_bytes(b"b" * (3 * 1024 * 1024))
    engine.on_modified(str(target))
    clock.advance(2)
    engine.poll()
    assert store.count_pending() == 0
    confirm(engine, clock)
    payload = store.pending()[0]["payload"]
    assert payload["file_size"] == 3 * 1024 * 1024
    assert payload["sha256"] == sha256_file(str(target), chunk_size=1024)
    assert payload["sha256"] == hashlib.sha256(target.read_bytes()).hexdigest()


def test_delete_rename_move_and_second_folder(tmp_path):
    store, clock, engine = engine_for(tmp_path)
    first = tmp_path / "Printer 1"
    second = tmp_path / "Printer 2"
    first.mkdir()
    second.mkdir()
    engine.set_folders(
        [FolderConfig(str(first), "Printer 1"), FolderConfig(str(second), "Printer 2", recursive=True)]
    )
    original = first / "book.pdf"
    original.write_bytes(b"one")
    engine.on_created(str(original))
    confirm(engine, clock)
    renamed = first / "book-final.pdf"
    original.rename(renamed)
    engine.on_moved(str(original), str(renamed))
    moved = second / "book-final.pdf"
    renamed.rename(moved)
    engine.on_moved(str(renamed), str(moved))
    moved.unlink()
    engine.on_deleted(str(moved))
    types = [item["payload"]["event_type"] for item in store.pending()]
    assert types == ["FILE_ADDED", "FILE_RENAMED", "FILE_MOVED", "FILE_DELETED"]
    assert store.pending()[2]["payload"]["printer_name"] == "Printer 2"
    assert store.pending()[2]["payload"]["previous_path"].endswith("book-final.pdf")


def test_replacement_after_delete_and_duplicate_notifications(tmp_path):
    store, clock, engine = engine_for(tmp_path)
    folder = tmp_path / "Printer 1"
    folder.mkdir()
    engine.set_folders([FolderConfig(str(folder), "Printer 1")])
    target = folder / "book.pdf"
    target.write_bytes(b"first")
    engine.on_created(str(target))
    confirm(engine, clock)
    target.unlink()
    engine.on_deleted(str(target))
    target.write_bytes(b"second")
    engine.on_created(str(target))
    confirm(engine, clock)
    engine.on_modified(str(target))
    confirm(engine, clock)
    types = [item["payload"]["event_type"] for item in store.pending()]
    assert types == ["FILE_ADDED", "FILE_DELETED", "FILE_REPLACED"]


def test_temporary_files_are_ignored(tmp_path):
    store, clock, engine = engine_for(tmp_path)
    folder = tmp_path / "Printer 1"
    folder.mkdir()
    engine.set_folders([FolderConfig(str(folder), "Printer 1")])
    temp = folder / "book.pdf.tmp"
    temp.write_bytes(b"partial")
    engine.on_created(str(temp))
    confirm(engine, clock)
    assert store.count_pending() == 0


def test_reconciliation_does_not_use_file_mtime_and_is_marked(tmp_path):
    store, clock, engine = engine_for(tmp_path)
    folder = tmp_path / "Printer 1"
    folder.mkdir()
    engine.set_folders([FolderConfig(str(folder), "Printer 1")])
    target = folder / "already.pdf"
    target.write_bytes(b"present")
    old = time.time() - 100_000
    os.utime(target, (old, old))
    engine.reconcile()
    payload = store.pending()[0]["payload"]
    assert payload["event_type"] == "FILE_ADDED"
    assert payload["timestamp_source"] == "reconciliation"
    assert payload["monitoring_reliable"] is False
    assert payload["detected_at"] == clock.now().isoformat()
    assert "not the original copy time" in payload["notes"]
    before = store.count_pending()
    engine.reconcile()
    kinds = [item["payload"]["event_type"] for item in store.pending()]
    assert kinds.count("FILE_ADDED") == 1
    assert "MONITORING_GAP" in kinds
    assert store.count_pending() == before + 1


def test_queue_survives_reopen_and_retries_until_the_server_accepts(tmp_path):
    db_path = tmp_path / "agent.db"
    store = LocalStore(db_path)
    event = {"event_id": "11111111-1111-1111-1111-111111111111", "event_type": "FILE_ADDED"}
    store.enqueue(event)
    store.enqueue(event)
    store.close()
    reopened = LocalStore(db_path)
    assert reopened.count_pending() == 1
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(503, text="offline")
        body = json.loads(request.content)
        return httpx.Response(200, json={"accepted": [body["events"][0]["event_id"]], "duplicates": []})

    client = SyncClient("http://server", "token", httpx.Client(transport=httpx.MockTransport(handler)))
    worker = SyncWorker(reopened, client)
    assert worker.sync_once() is False
    assert reopened.count_pending() == 1
    assert reopened.pending()[0]["attempts"] == 1
    assert worker.sync_once() is True
    assert reopened.count_pending() == 0


def test_duplicate_acknowledgement_is_removed_from_the_queue(tmp_path):
    store = LocalStore(tmp_path / "agent.db")
    event_id = "22222222-2222-2222-2222-222222222222"
    store.enqueue({"event_id": event_id, "event_type": "FILE_ADDED"})

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"accepted": [], "duplicates": [event_id]})

    worker = SyncWorker(store, SyncClient("http://server", "token", httpx.Client(transport=httpx.MockTransport(handler))))
    assert worker.sync_once() is True
    assert store.count_pending() == 0


def test_startup_registration_uses_the_supplied_registry():
    recorded = {}

    class FakeKey:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    class FakeRegistry:
        HKEY_CURRENT_USER = "user"
        KEY_SET_VALUE = 1
        REG_SZ = 2

        def OpenKey(self, *_args):
            return FakeKey()

        def SetValueEx(self, _key, name, _reserved, _kind, value):
            recorded["name"] = name
            recorded["value"] = value

        def DeleteValue(self, _key, name):
            recorded["deleted"] = name

    set_run_at_startup(True, r'"C:\agent\FileTrackingAgent.exe"', FakeRegistry())
    assert recorded["name"] == "FileTrackingAgent"
    assert "FileTrackingAgent.exe" in recorded["value"]


def test_watchdog_observes_a_real_copy(tmp_path):
    store = LocalStore(tmp_path / "agent.db")
    engine = MonitorEngine(store, stable_seconds=0.4)
    folder = tmp_path / "Printer 1"
    folder.mkdir()
    watcher = FolderWatcher(engine, poll_interval=0.1)
    watcher.start([FolderConfig(str(folder), "Printer 1")])
    try:
        target = folder / "9789354401234.pdf"
        target.write_bytes(b"%PDF-1.4 " + os.urandom(64 * 1024))
        deadline = time.time() + 8
        while time.time() < deadline and store.count_pending() == 0:
            time.sleep(0.1)
        assert store.count_pending() == 1
        payload = store.pending()[0]["payload"]
        assert payload["event_type"] == "FILE_ADDED"
        assert payload["file_name"] == "9789354401234.pdf"
        assert payload["sha256"] == hashlib.sha256(target.read_bytes()).hexdigest()
        assert payload["timestamp_source"] == "live"
    finally:
        watcher.stop()


def test_locked_file_stays_unconfirmed(tmp_path, monkeypatch):
    store, clock, engine = engine_for(tmp_path)
    folder = tmp_path / "Printer 1"
    folder.mkdir()
    engine.set_folders([FolderConfig(str(folder), "Printer 1")])
    target = folder / "book.pdf"
    target.write_bytes(b"data")
    monkeypatch.setattr("monitoring.engine.can_read", lambda _path: False)
    engine.on_created(str(target))
    confirm(engine, clock)
    confirm(engine, clock)
    assert store.count_pending() == 0
    monkeypatch.setattr("monitoring.engine.can_read", lambda _path: True)
    engine.poll()
    confirm(engine, clock)
    assert store.pending()[0]["payload"]["event_type"] == "FILE_ADDED"
