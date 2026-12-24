"""Match NAS events to Windows audit records. The NAS monitor is not modified."""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.timeutil import ensure_utc, utcnow
from app.models.attribution import AuditServer, Employee, EventAttribution, WindowsAuditEvent
from app.models.nas import NasEvent, NasLocation
from app.services.audit_parse import path_key, share_relative

FILE_OPS = {
    "FILE_ADDED": "write",
    "FILE_MODIFIED": "write",
    "FILE_REPLACED": "write",
    "FOLDER_CREATED": "write",
    "FILE_DELETED": "delete",
    "FOLDER_DELETED": "delete",
    "FILE_RENAMED": "write",
    "FILE_MOVED": "write",
    "FOLDER_RENAMED": "write",
    "FOLDER_MOVED": "write",
}


def correlate_pending(db: Session, *, limit: int = 200) -> int:
    events = (
        db.query(NasEvent)
        .outerjoin(EventAttribution, EventAttribution.nas_event_id == NasEvent.id)
        .filter(NasEvent.event_type.in_(tuple(FILE_OPS)))
        .filter(
            (EventAttribution.id.is_(None))
            | (EventAttribution.status.in_(("PENDING_AUDIT", "UNKNOWN")))
        )
        .order_by(NasEvent.detected_at.desc())
        .limit(limit)
        .all()
    )
    changed = 0
    for event in events:
        if _attribute(db, event):
            changed += 1
    db.commit()
    return changed


def _attribute(db: Session, event: NasEvent) -> bool:
    location = db.get(NasLocation, event.nas_id)
    unc = event.full_path or (location.unc_path if location else "")
    server, share, relative = share_relative(unc)
    row = db.query(EventAttribution).filter(EventAttribution.nas_event_id == event.id).one_or_none()
    if row is None:
        row = EventAttribution(nas_event_id=event.id)
        db.add(row)
    row.nas_server = server
    row.monitoring_computer = event.host_name
    row.monitoring_user = event.host_user
    row.correlated_at = utcnow()
    wanted = FILE_OPS.get(event.event_type)
    if not server or wanted is None:
        _set_status(row, "UNKNOWN", "This NAS event is not a file or folder change on a mapped server.")
        return True
    enabled = {item.name.casefold(): item for item in db.query(AuditServer).filter(AuditServer.enabled.is_(True)).all()}
    audit_server = enabled.get(server)
    collected = (
        db.query(WindowsAuditEvent)
        .filter(WindowsAuditEvent.computer.ilike(audit_server.name))
        .count()
        if audit_server is not None
        else 0
    )
    if audit_server is None or audit_server.last_success_at is None or collected == 0:
        _set_status(row, "PENDING_AUDIT", "Server audit records for this NAS have not been collected yet.")
        return True
    matches = _matches(db, event, server, share, relative, wanted)
    sids = {item.subject_sid or f"{item.subject_domain}\\{item.subject_username}".casefold() for item in matches}
    sids.discard("")
    sids.discard("\\")
    if not matches:
        _set_status(row, "UNKNOWN", "No matching write or delete audit record was found for this path and time.")
        return True
    if len(sids) != 1:
        row.status = "AMBIGUOUS"
        row.employee_id = None
        row.employee_name = ""
        row.windows_username = ""
        row.domain = ""
        row.sid = ""
        row.source_computer = ""
        row.source_ip = ""
        row.audit_event_ids = ",".join(item.id for item in matches)
        row.audit_time = None
        row.notes = "More than one Windows user could have performed this operation."
        return True
    chosen = matches[0]
    employee = None
    if chosen.subject_sid:
        employee = db.query(Employee).filter(Employee.sid == chosen.subject_sid, Employee.active.is_(True)).one_or_none()
    row.status = "VERIFIED"
    row.employee_id = employee.id if employee else None
    row.employee_name = employee.employee_name if employee else ""
    row.windows_username = chosen.subject_username
    row.domain = chosen.subject_domain
    row.sid = chosen.subject_sid
    row.source_ip = next((item.source_ip for item in matches if item.source_ip), "")
    row.source_computer = ""
    row.audit_event_ids = ",".join(item.id for item in matches)
    row.audit_time = chosen.event_time
    row.notes = "Matched to a Windows Security audit record. The NAS time is still when this app noticed the change."
    return True


def _matches(
    db: Session,
    event: NasEvent,
    server: str,
    share: str,
    relative: str,
    wanted: str,
) -> list[WindowsAuditEvent]:
    detected = ensure_utc(event.detected_at)
    window = timedelta(seconds=max(settings.audit_match_window_seconds, 60))
    start = detected - window
    end = detected + timedelta(seconds=30)
    rows = (
        db.query(WindowsAuditEvent)
        .filter(
            WindowsAuditEvent.event_time >= start,
            WindowsAuditEvent.event_time <= end,
            WindowsAuditEvent.operation.in_(("write", "delete")),
        )
        .all()
    )
    monitor = (settings.nas_username or "").strip().casefold()
    found: list[WindowsAuditEvent] = []
    for row in rows:
        if row.computer.casefold() != server:
            continue
        if monitor and row.subject_username.casefold() == monitor:
            continue
        if wanted == "delete" and row.operation != "delete":
            continue
        if wanted == "write" and row.operation not in {"write", "delete"}:
            continue
        if not _path_matches(row, share, relative, event):
            continue
        found.append(row)
    if wanted == "delete":
        found = _with_delete_handles(db, found, server)
    found.sort(key=lambda item: item.event_time, reverse=True)
    return found


def _with_delete_handles(db: Session, rows: list[WindowsAuditEvent], server: str) -> list[WindowsAuditEvent]:
    """Keep 4660 deletes that line up with a 4663 handle, and 4663 delete-mask records."""
    handles = {row.handle_id for row in rows if row.handle_id}
    extra = []
    if handles:
        extra = (
            db.query(WindowsAuditEvent)
            .filter(
                WindowsAuditEvent.computer == server,
                WindowsAuditEvent.handle_id.in_(handles),
                WindowsAuditEvent.event_id.in_((4660, 4663)),
            )
            .all()
        )
    combined = {row.id: row for row in rows}
    for row in extra:
        combined[row.id] = row
    return list(combined.values())


def _path_matches(row: WindowsAuditEvent, share: str, relative: str, event: NasEvent) -> bool:
    candidates = [path_key(row.relative_target), path_key(row.object_name), row.object_key]
    targets = [relative, path_key(event.relative_path), path_key(event.previous_path or "")]
    targets = [item for item in targets if item]
    share_key = path_key(share)
    for candidate in candidates:
        if not candidate:
            continue
        if share_key and share_key not in candidate and row.share_name and share_key not in path_key(row.share_name):
            if not any(candidate.endswith(target) for target in targets):
                continue
        for target in targets:
            if candidate == target or candidate.endswith("\\" + target) or candidate.endswith(target):
                return True
    return False


def _set_status(row: EventAttribution, status: str, notes: str) -> None:
    row.status = status
    row.employee_id = None
    row.employee_name = ""
    row.windows_username = ""
    row.domain = ""
    row.sid = ""
    row.source_computer = ""
    row.source_ip = ""
    row.audit_event_ids = ""
    row.audit_time = None
    row.notes = notes
