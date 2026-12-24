"""Move queued NAS events into nas_events without creating duplicates."""

from __future__ import annotations

import logging
from datetime import datetime

from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.models.nas import NasEvent
from app.services import nas_queue
from app.services.nas_health import record_heartbeat

logger = logging.getLogger("filetrack.nas")

_TIME_FIELDS = ("detected_at", "last_observed_at", "copy_completed_at", "server_received_at")


def drain_queue(db: Session, *, limit: int = 200) -> int:
    written = 0
    try:
        items = nas_queue.pending(limit)
    except Exception:
        logger.exception("NAS event queue could not be read")
        return 0
    for item in items:
        event_id = item["event_id"]
        try:
            if db.get(NasEvent, event_id) is None:
                db.add(_event_from_payload(item["payload"]))
                db.commit()
            nas_queue.mark_written(event_id)
            written += 1
        except IntegrityError:
            db.rollback()
            if db.get(NasEvent, event_id) is not None:
                nas_queue.mark_written(event_id)
                written += 1
            else:
                nas_queue.mark_error(event_id, "The event could not be stored because it conflicted with an existing row.")
                logger.error("Queued NAS event %s stayed pending after a duplicate conflict", event_id)
        except SQLAlchemyError as exc:
            db.rollback()
            nas_queue.mark_error(event_id, str(exc))
            logger.exception("Database write failed for queued NAS event %s. The event stays pending.", event_id)
            break
        except Exception as exc:
            db.rollback()
            nas_queue.mark_error(event_id, str(exc))
            logger.exception("Queued NAS event %s stayed pending", event_id)
            break
    if written:
        try:
            record_heartbeat(db, db_write=True, detail="Queued NAS events were written.")
        except SQLAlchemyError:
            db.rollback()
            logger.exception("NAS events were written, but the health row could not be updated")
    return written


def _event_from_payload(payload: dict) -> NasEvent:
    values = dict(payload)
    for field in _TIME_FIELDS:
        values[field] = _parse_time(values.get(field))
    return NasEvent(**values)


def _parse_time(value):
    if value in (None, ""):
        return None
    if isinstance(value, datetime):
        return value
    text = str(value).replace("Z", "+00:00")
    return datetime.fromisoformat(text)
