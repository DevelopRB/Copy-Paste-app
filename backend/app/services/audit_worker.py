"""Background audit collection and attribution. Independent of the NAS scanner."""

from __future__ import annotations

import logging
import threading

from app.database.session import SessionLocal
from app.services.attribution import correlate_pending
from app.services.audit_collector import collect_once

logger = logging.getLogger("filetrack.audit")


class AuditWorker:
    def __init__(self) -> None:
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="audit-collector", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=3)
            self._thread = None

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                with SessionLocal() as db:
                    collect_once(db)
                    correlate_pending(db)
            except Exception:
                logger.exception("Audit collection tick failed")
            self._stop.wait(5)


audit_worker = AuditWorker()
