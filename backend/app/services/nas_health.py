"""Heartbeat and health rows for the independent NAS monitor."""

from __future__ import annotations

import logging
import os
from datetime import datetime

from sqlalchemy.orm import Session

from app.core.timeutil import utcnow
from app.models.nas import NasLocation, NasMonitorHealth
from app.services import nas_queue

logger = logging.getLogger("filetrack.nas")
HEALTH_ID = 1
STALE_SECONDS = 90


def record_heartbeat(
    db: Session,
    *,
    status: str = "running",
    mode: str = "scan",
    detail: str = "",
    reconciled: bool = False,
    db_write: bool = False,
) -> None:
    now = utcnow()
    row = db.get(NasMonitorHealth, HEALTH_ID)
    if row is None:
        row = NasMonitorHealth(id=HEALTH_ID)
        db.add(row)
    row.service_status = status
    row.last_heartbeat_at = now
    row.monitoring_mode = mode
    row.process_id = os.getpid()
    row.detail = detail
    row.pending_queue_count = _pending()
    row.last_db_write_at = now
    if reconciled:
        row.last_reconciliation_at = now
    db.commit()


def mark_stopped(db: Session, detail: str = "Monitor stopped.") -> None:
    row = db.get(NasMonitorHealth, HEALTH_ID)
    if row is None:
        row = NasMonitorHealth(id=HEALTH_ID)
        db.add(row)
    row.service_status = "stopped"
    row.monitoring_mode = "stopped"
    row.detail = detail
    row.pending_queue_count = _pending()
    db.commit()


def health_snapshot(db: Session) -> dict:
    row = db.get(NasMonitorHealth, HEALTH_ID)
    locations = db.query(NasLocation).filter(NasLocation.removed.is_(False)).all()
    heartbeat = row.last_heartbeat_at if row else None
    fresh = heartbeat is not None and (utcnow() - heartbeat).total_seconds() <= STALE_SECONDS
    live = any(location.notifications_active for location in locations)
    mode = row.monitoring_mode if row and fresh else "stopped"
    if fresh and live:
        mode = "live+scan"
    elif fresh:
        mode = "scan"
    return {
        "service_status": "running" if fresh else "stopped",
        "last_heartbeat_at": heartbeat,
        "last_db_write_at": row.last_db_write_at if row else None,
        "last_reconciliation_at": row.last_reconciliation_at if row else None,
        "pending_queue_count": _pending(),
        "connected": sum(1 for location in locations if location.status == "connected"),
        "disconnected": sum(1 for location in locations if location.status == "disconnected"),
        "monitoring_mode": mode,
        "process_id": row.process_id if row and fresh else None,
        "detail": row.detail if row else "The NAS monitor has not reported a heartbeat yet.",
        "locations": [
            {
                "id": location.id,
                "name": location.name,
                "status": location.status,
                "last_success_at": location.last_success_at,
                "last_scan_at": location.last_scan_at,
                "notifications_active": location.notifications_active,
            }
            for location in sorted(locations, key=lambda item: item.name.casefold())
        ],
    }


def _pending() -> int:
    try:
        return nas_queue.pending_count()
    except Exception:
        logger.exception("Could not read the NAS event queue count")
        return -1
