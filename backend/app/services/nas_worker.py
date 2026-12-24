"""Background NAS monitor. Dashboard requests never walk the shares."""

from __future__ import annotations

import logging
import threading
from datetime import datetime

from app.core.timeutil import utcnow
from app.database.session import SessionLocal
from app.models.nas import NasLocation
from app.services.nas_scanner import observe_live, scan_location, settle_pending

logger = logging.getLogger("filetrack.nas")


class _ShareHandler:
    def __init__(self, nas_id: str) -> None:
        self.nas_id = nas_id

    def dispatch(self, event) -> None:
        kind = "moved" if getattr(event, "event_type", "") == "moved" else ""
        if not kind:
            name = type(event).__name__.lower()
            if "delete" in name:
                kind = "deleted"
            elif "move" in name or "rename" in name:
                kind = "moved"
            elif "modif" in name:
                kind = "modified"
            else:
                kind = "created"
        dest = getattr(event, "dest_path", None)
        try:
            with SessionLocal() as db:
                location = db.get(NasLocation, self.nas_id)
                if location is None or not location.enabled or location.removed:
                    return
                observe_live(db, location, event.src_path, kind, dest_path=dest)
        except Exception:
            logger.exception("NAS notification failed for %s", self.nas_id)


class NasWorker:
    def __init__(self) -> None:
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._observer = None
        self._signature: tuple | None = None
        self._booted = utcnow()

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._booted = utcnow()
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="nas-monitor", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._stop_observer()
        if self._thread is not None:
            self._thread.join(timeout=3)
            self._thread = None

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                self._tick()
            except Exception:
                logger.exception("NAS monitor tick failed")
            self._stop.wait(1)

    def _tick(self) -> None:
        now = utcnow()
        with SessionLocal() as db:
            locations = _scan_order(
                db.query(NasLocation)
                .filter(NasLocation.enabled.is_(True), NasLocation.removed.is_(False))
                .all()
            )
            waiting_first = any(_needs_first_scan(location) for location in locations)
            if waiting_first:
                released = False
                for location in locations:
                    if _defer_recheck(location, True) and (location.status == "scanning" or location.scan_requested):
                        location.status = "connected"
                        location.scan_requested = False
                        released = True
                if released:
                    db.commit()
            watching: list[tuple[str, str]] = []
            for location in locations:
                due = False if _defer_recheck(location, waiting_first) else _due(location, now, self._booted)
                if due:
                    scan_location(db, location, now=now)
                    db.refresh(location)
                elif location.baseline_completed:
                    settle_pending(db, location, now=now)
                if location.baseline_completed and location.enabled:
                    watching.append((location.id, location.unc_path))
        self._sync_watchers(tuple(sorted(watching)))

    def _sync_watchers(self, signature: tuple) -> None:
        if signature == self._signature:
            return
        self._signature = signature
        self._stop_observer()
        if not signature:
            self._remember_watchers(set())
            return
        try:
            from watchdog.events import FileSystemEventHandler
            from watchdog.observers import Observer
        except ImportError:
            logger.info("Watchdog is not installed. NAS monitoring will use scans only.")
            self._remember_watchers(set())
            return

        class Handler(FileSystemEventHandler):
            def __init__(self, nas_id: str) -> None:
                self._bridge = _ShareHandler(nas_id)

            def on_any_event(self, event) -> None:
                if getattr(event, "is_directory", False) and type(event).__name__ == "DirModifiedEvent":
                    return
                self._bridge.dispatch(event)

        observer = Observer()
        scheduled = False
        active: set[str] = set()
        for nas_id, path in signature:
            try:
                observer.schedule(Handler(nas_id), path, recursive=True)
                scheduled = True
                active.add(nas_id)
            except OSError:
                logger.info("Filesystem notifications are unavailable for %s. Scans will cover it.", path)
        if scheduled:
            observer.start()
            self._observer = observer
        self._remember_watchers(active if scheduled else set())

    def _stop_observer(self) -> None:
        if self._observer is None:
            return
        self._observer.stop()
        self._observer.join(timeout=2)
        self._observer = None

    def _remember_watchers(self, active: set[str]) -> None:
        with SessionLocal() as db:
            rows = (
                db.query(NasLocation)
                .filter(NasLocation.removed.is_(False), NasLocation.baseline_completed.is_(True))
                .all()
            )
            for row in rows:
                row.notifications_active = row.id in active
            db.commit()


def _needs_first_scan(location: NasLocation) -> bool:
    """A disconnected share that has never been inventoried stays as it is until Scan is clicked."""
    return not location.baseline_completed and location.status not in {"disabled", "disconnected"}


def _defer_recheck(location: NasLocation, others_waiting: bool) -> bool:
    """A finished inventory should not keep a new NAS waiting behind a re-check."""
    return bool(location.baseline_completed and others_waiting)


def _scan_order(locations: list[NasLocation]) -> list[NasLocation]:
    return sorted(locations, key=lambda location: (location.baseline_completed, location.name.casefold()))


def _due(location: NasLocation, now: datetime, booted: datetime) -> bool:
    if location.status == "disconnected" and not location.baseline_completed and not location.scan_requested:
        return False
    if location.scan_requested or location.status == "scanning" or location.last_scan_at is None:
        return True
    # Time the process was stopped is not a reason to walk the share from the first folder.
    if (now - booted).total_seconds() < location.scan_interval_seconds:
        return False
    anchor = location.last_scan_at if location.last_scan_at > booted else booted
    return (now - anchor).total_seconds() >= location.scan_interval_seconds


nas_worker = NasWorker()
