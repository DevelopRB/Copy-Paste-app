from __future__ import annotations

import logging
import os
import threading
from datetime import datetime, timezone

import httpx

from config.store import AgentConfig, FolderConfig
from core.identity import computer_name, ip_address, windows_username
from core.paths import app_home, path_key
from core.startup import set_run_at_startup, startup_command
from core.version import AGENT_VERSION
from database.local_db import LocalStore
from monitoring.engine import MonitorEngine
from monitoring.watcher import FolderWatcher
from synchronization.client import SyncClient, SyncWorker

logger = logging.getLogger("filetrack.service")


class AgentService:
    def __init__(self, config: AgentConfig | None = None, store: LocalStore | None = None):
        self.config = config or AgentConfig.load()
        self.store = store or LocalStore(app_home() / "agent.db")
        self.engine = MonitorEngine(self.store, stable_seconds=self.config.stable_seconds)
        self.watcher = FolderWatcher(self.engine, poll_interval=self.config.poll_interval_seconds)
        self.connected = False
        self.last_sync_at: datetime | None = None
        self.last_error = ""
        self._stop = threading.Event()
        self._threads: list[threading.Thread] = []
        self._folder_signature: tuple | None = None

    @property
    def connection_label(self) -> str:
        return "Connected" if self.connected else "Disconnected"

    @property
    def last_sync_label(self) -> str:
        if self.last_sync_at is None:
            return "Never"
        return self.last_sync_at.astimezone().strftime("%Y-%m-%d %H:%M:%S")

    @property
    def queue_depth(self) -> int:
        return self.store.count_pending()

    @property
    def folder_summary(self) -> str:
        enabled = [folder for folder in self.config.folders if folder.enabled]
        return f"{len(enabled)} active / {len(self.config.folders)} configured"

    def start(self) -> None:
        self._stop.clear()
        try:
            self.ensure_registered()
        except Exception:
            logger.exception("Registration failed; events will stay in the local queue")
            self.connected = False
        self._start_watcher()
        self.engine.reconcile()
        for target, name in ((self._sync_loop, "sync"), (self._heartbeat_loop, "heartbeat")):
            thread = threading.Thread(target=target, name=name, daemon=True)
            thread.start()
            self._threads.append(thread)
        logger.info("Agent started for %s\\%s", computer_name(), windows_username())

    def stop(self) -> None:
        self._stop.set()
        self.watcher.stop()
        self.engine.mark_stopped()
        for thread in self._threads:
            thread.join(timeout=3)
        logger.info("Agent stopped")

    def wait_forever(self) -> None:
        self._stop.wait()

    def ensure_registered(self) -> None:
        if self.config.agent_token:
            return
        client = self._client()
        try:
            result = client.register(self._register_payload(), os.environ.get("FILETRACK_ENROLLMENT_KEY", ""))
        finally:
            client.close()
        self.config.agent_id = result["agent_id"]
        self.config.agent_token = result["agent_token"]
        self.config.save()
        self.connected = True

    def sync_now(self) -> bool:
        if not self.config.agent_token:
            try:
                self.ensure_registered()
            except Exception as exc:
                self.last_error = str(exc)
                self.connected = False
                return False
        client = self._client()
        worker = SyncWorker(self.store, client)
        try:
            ok = worker.sync_once()
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 401:
                self.config.agent_token = ""
                self.config.save()
            self.last_error = str(exc)
            self.connected = False
            return False
        finally:
            client.close()
        if ok:
            self.last_sync_at = datetime.now(timezone.utc)
            self.store.meta_set("last_sync_at", self.last_sync_at.isoformat())
            self.last_error = ""
        else:
            self.last_error = worker.last_error
        return ok

    def heartbeat_once(self) -> bool:
        if not self.config.agent_token:
            return False
        client = self._client()
        try:
            body = client.heartbeat(
                {
                    "ip_address": ip_address(),
                    "version": AGENT_VERSION,
                    "queue_depth": self.queue_depth,
                    "monitored_folder_count": sum(1 for folder in self.config.folders if folder.enabled),
                    "folders": [self._folder_payload(folder) for folder in self.config.folders],
                    "last_error": self.last_error or None,
                }
            )
        except Exception as exc:
            self.connected = False
            self.last_error = str(exc)
            logger.warning("Heartbeat failed: %s", exc)
            return False
        finally:
            client.close()
        self.connected = True
        self._apply_remote(body)
        return True

    def reload_watcher(self) -> None:
        self.watcher.stop()
        self.engine = MonitorEngine(self.store, stable_seconds=self.config.stable_seconds)
        self.watcher = FolderWatcher(self.engine, poll_interval=self.config.poll_interval_seconds)
        self._start_watcher()

    def toggle_startup(self) -> None:
        self.config.start_with_windows = not self.config.start_with_windows
        set_run_at_startup(self.config.start_with_windows, startup_command())
        self.config.save()

    def _start_watcher(self) -> None:
        enabled = [folder for folder in self.config.folders if folder.enabled]
        self.watcher.start(enabled)
        self._folder_signature = self._signature()

    def _signature(self) -> tuple:
        return tuple(
            sorted(
                (path_key(folder.path), folder.printer_name, folder.recursive, folder.enabled)
                for folder in self.config.folders
            )
        )

    def _apply_remote(self, body: dict) -> None:
        remove = {path_key(path) for path in body.get("remove_paths", [])}
        self.config.folders = [folder for folder in self.config.folders if path_key(folder.path) not in remove]
        known = {path_key(folder.path) for folder in self.config.folders}
        remote_folders = body.get("folders", [])
        for folder in self.config.folders:
            remote = next((item for item in remote_folders if path_key(item["path"]) == path_key(folder.path)), None)
            if remote is None:
                continue
            folder.enabled = bool(remote["enabled"])
            folder.recursive = bool(remote["recursive"])
            if remote.get("printer_name"):
                folder.printer_name = remote["printer_name"]
        for item in remote_folders:
            if path_key(item["path"]) in known or not os.path.isdir(item["path"]):
                continue
            self.config.folders.append(
                FolderConfig(
                    path=item["path"],
                    printer_name=item.get("printer_name") or "Printer",
                    recursive=bool(item.get("recursive")),
                    enabled=bool(item.get("enabled", True)),
                )
            )
        self.config.save()
        if self._signature() != self._folder_signature:
            self.reload_watcher()

    def _sync_loop(self) -> None:
        while not self._stop.is_set():
            try:
                self.sync_now()
            except Exception:
                logger.exception("Sync loop error")
            self._stop.wait(self.config.sync_interval_seconds)

    def _heartbeat_loop(self) -> None:
        while not self._stop.is_set():
            try:
                self.heartbeat_once()
            except Exception:
                logger.exception("Heartbeat loop error")
            self._stop.wait(self.config.heartbeat_interval_seconds)

    def _client(self) -> SyncClient:
        return SyncClient(self.config.server_url, self.config.agent_token)

    def _register_payload(self) -> dict:
        return {
            "computer_name": computer_name(),
            "windows_username": windows_username(),
            "version": AGENT_VERSION,
            "ip_address": ip_address(),
            "folders": [self._folder_payload(folder) for folder in self.config.folders],
        }

    @staticmethod
    def _folder_payload(folder: FolderConfig) -> dict:
        return {
            "path": folder.path,
            "printer_name": folder.printer_name,
            "recursive": folder.recursive,
            "enabled": folder.enabled,
            "available": os.path.isdir(folder.path),
        }
