from __future__ import annotations

import logging
import threading
import time

from watchdog.events import FileSystemEventHandler
from watchdog.observers import Observer

from config.store import FolderConfig
from monitoring.engine import MonitorEngine

logger = logging.getLogger("filetrack.watch")


class _Handler(FileSystemEventHandler):
    def __init__(self, engine: MonitorEngine):
        self.engine = engine

    def on_created(self, event):
        if not event.is_directory:
            self.engine.on_created(event.src_path)

    def on_modified(self, event):
        if not event.is_directory:
            self.engine.on_modified(event.src_path)

    def on_deleted(self, event):
        if not event.is_directory:
            self.engine.on_deleted(event.src_path)

    def on_moved(self, event):
        if not event.is_directory:
            self.engine.on_moved(event.src_path, event.dest_path)


class FolderWatcher:
    def __init__(self, engine: MonitorEngine, poll_interval: float = 0.4):
        self.engine = engine
        self.poll_interval = poll_interval
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self, folders: list[FolderConfig]) -> None:
        self.engine.set_folders(folders)
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="folder-watcher", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=8)

    def _run(self) -> None:
        observer = Observer()
        handler = _Handler(self.engine)
        scheduled = 0
        for folder in self.engine.folders:
            try:
                observer.schedule(handler, folder.path, recursive=folder.recursive)
                scheduled += 1
            except OSError:
                logger.exception("Could not watch %s", folder.path)
        if scheduled:
            observer.start()
        try:
            while not self._stop.is_set():
                self.engine.poll()
                time.sleep(self.poll_interval)
        finally:
            if scheduled:
                observer.stop()
                observer.join(timeout=5)
