from datetime import datetime, timedelta

from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.core.paths import path_key
from app.core.timeutil import utcnow
from app.models.entities import Agent, FileEvent, MonitoredFolder, Printer, TrackedFile
from app.schemas.dto import EventIn, EventOut, FileOut, TimelineEntry

FILE_EVENT_TYPES = {
    "FILE_ADDED",
    "FILE_MODIFIED",
    "FILE_DELETED",
    "FILE_REPLACED",
    "FILE_MOVED",
    "FILE_RENAMED",
}

NEAR_REALTIME_SECONDS = 120


def record_class(event: FileEvent) -> str:
    if event.timestamp_source == "reconciliation" or not event.monitoring_reliable:
        return "reconciled"
    delay = upload_delay_seconds(event)
    if delay is not None and delay > NEAR_REALTIME_SECONDS:
        return "delayed_upload"
    return "observed"


def upload_delay_seconds(event: FileEvent) -> float | None:
    if event.detected_at is None or event.server_received_at is None:
        return None
    return (event.server_received_at - event.detected_at).total_seconds()


def to_event_out(event: FileEvent) -> EventOut:
    return EventOut(
        id=event.id,
        file_id=event.file_id,
        agent_id=event.agent_id,
        event_type=event.event_type,
        file_name=event.file_name,
        file_path=event.file_path,
        previous_path=event.previous_path,
        previous_name=event.previous_name,
        printer_name=event.printer_name,
        folder_path=event.folder_path,
        employee_username=event.employee_username,
        computer_name=event.computer_name,
        file_size=event.file_size,
        file_type=event.file_type,
        sha256=event.sha256,
        previous_sha256=event.previous_sha256,
        detected_at=event.detected_at,
        copy_completed_at=event.copy_completed_at,
        server_received_at=event.server_received_at,
        timestamp_source=event.timestamp_source,
        monitoring_reliable=event.monitoring_reliable,
        status_after=event.status_after,
        notes=event.notes,
        upload_delay_seconds=upload_delay_seconds(event),
        record_class=record_class(event),
    )


def default_status(event_type: str) -> str:
    if event_type == "FILE_DELETED":
        return "deleted"
    if event_type == "MONITORING_GAP":
        return "processing"
    return "available"


def get_or_create_printer(db: Session, name: str) -> Printer | None:
    clean = (name or "").strip()
    if not clean:
        return None
    printer = db.query(Printer).filter(func.lower(Printer.name) == clean.casefold()).one_or_none()
    if printer:
        return printer
    printer = Printer(name=clean, description="Created from monitoring agent", is_active=True)
    db.add(printer)
    db.flush()
    return printer


def get_or_create_folder(
    db: Session,
    agent: Agent,
    printer: Printer | None,
    folder_path: str,
) -> MonitoredFolder | None:
    if not folder_path:
        return None
    key = path_key(folder_path)
    folder = (
        db.query(MonitoredFolder)
        .filter(MonitoredFolder.agent_id == agent.id, MonitoredFolder.path_key == key)
        .one_or_none()
    )
    if folder:
        return folder
    folder = MonitoredFolder(
        printer_id=printer.id if printer else None,
        agent_id=agent.id,
        path=folder_path,
        path_key=key,
        recursive=False,
        enabled=True,
    )
    db.add(folder)
    db.flush()
    return folder


def _apply_current_file(
    db: Session,
    agent: Agent,
    event: EventIn,
    printer: Printer | None,
    folder: MonitoredFolder | None,
) -> TrackedFile | None:
    if event.event_type == "MONITORING_GAP":
        return None

    status = event.status_after or default_status(event.event_type)
    employee = agent.windows_username
    computer = agent.computer_name

    if event.event_type in {"FILE_MOVED", "FILE_RENAMED"} and event.previous_path:
        previous = db.query(TrackedFile).filter(TrackedFile.path_key == path_key(event.previous_path)).one_or_none()
        if previous is not None:
            destination = path_key(event.file_path)
            occupant = db.query(TrackedFile).filter(TrackedFile.path_key == destination).one_or_none()
            if occupant is not None and occupant.id != previous.id:
                occupant.path_key = f"{destination}#superseded#{occupant.id}"
                occupant.status = "deleted"
            previous.path_key = destination
            previous.current_path = event.file_path
            previous.file_name = event.file_name or previous.file_name
            _fill_file(previous, agent, event, printer, folder, status, employee, computer)
            return previous

    key = path_key(event.file_path)
    row = db.query(TrackedFile).filter(TrackedFile.path_key == key).one_or_none()
    if row is None:
        row = TrackedFile(
            path_key=key,
            file_name=event.file_name,
            current_path=event.file_path,
            employee_username=employee,
            computer_name=computer,
            status=status,
            first_detected_at=event.detected_at,
        )
        db.add(row)
    _fill_file(row, agent, event, printer, folder, status, employee, computer)
    return row


def _fill_file(
    row: TrackedFile,
    agent: Agent,
    event: EventIn,
    printer: Printer | None,
    folder: MonitoredFolder | None,
    status: str,
    employee: str,
    computer: str,
) -> None:
    row.file_name = event.file_name or row.file_name
    row.current_path = event.file_path or row.current_path
    row.agent_id = agent.id
    row.employee_username = employee
    row.computer_name = computer
    if printer is not None:
        row.printer_id = printer.id
    if folder is not None:
        row.folder_id = folder.id
    if event.file_size is not None:
        row.file_size = event.file_size
    if event.file_type:
        row.file_type = event.file_type
    if event.sha256:
        row.sha256 = event.sha256
    row.status = status
    if row.first_detected_at is None:
        row.first_detected_at = event.detected_at
    row.last_event_at = event.detected_at


def ingest_event(db: Session, agent: Agent, event: EventIn) -> str:
    """Insert one event. Returns 'accepted' or 'duplicate'. Caller commits."""
    existing = db.get(FileEvent, str(event.event_id))
    if existing is not None:
        return "duplicate"

    reliable = event.monitoring_reliable and event.timestamp_source != "reconciliation"
    notes = event.notes or ""
    received = utcnow()
    if event.detected_at > received + timedelta(minutes=5):
        notes = (notes + " Detection time is ahead of the server clock.").strip()

    printer = get_or_create_printer(db, event.printer_name)
    folder = get_or_create_folder(db, agent, printer, event.folder_path)
    tracked = _apply_current_file(db, agent, event, printer, folder)
    if tracked is not None:
        db.flush()

    row = FileEvent(
        id=str(event.event_id),
        file_id=tracked.id if tracked else None,
        agent_id=agent.id,
        folder_id=folder.id if folder else None,
        printer_id=printer.id if printer else None,
        event_type=event.event_type,
        file_name=event.file_name,
        file_path=event.file_path,
        previous_path=event.previous_path,
        previous_name=event.previous_name,
        printer_name=event.printer_name,
        folder_path=event.folder_path,
        employee_username=agent.windows_username,
        computer_name=agent.computer_name,
        file_size=event.file_size,
        file_type=event.file_type,
        sha256=event.sha256,
        previous_sha256=event.previous_sha256,
        detected_at=event.detected_at,
        copy_completed_at=event.copy_completed_at,
        server_received_at=received,
        timestamp_source="reconciliation" if not reliable else event.timestamp_source,
        monitoring_reliable=reliable,
        status_after=event.status_after or default_status(event.event_type),
        notes=notes or None,
    )
    db.add(row)
    agent.last_sync_at = received
    return "accepted"


def event_query(
    db: Session,
    *,
    search: str | None = None,
    printer: str | None = None,
    employee: str | None = None,
    computer: str | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    activity: str | None = None,
    file_type: str | None = None,
    status: str | None = None,
    file_id: str | None = None,
):
    query = db.query(FileEvent)
    if search:
        term = search.strip()
        if len(term) == 64 and all(ch in "0123456789abcdefABCDEF" for ch in term):
            query = query.filter(FileEvent.sha256 == term.lower())
        else:
            like = f"%{term}%"
            query = query.filter(
                or_(
                    FileEvent.file_name.ilike(like),
                    FileEvent.file_path.ilike(like),
                    FileEvent.sha256.ilike(like),
                )
            )
    if printer:
        query = query.filter(FileEvent.printer_name == printer)
    if employee:
        query = query.filter(FileEvent.employee_username == employee)
    if computer:
        query = query.filter(FileEvent.computer_name == computer)
    if date_from:
        query = query.filter(FileEvent.detected_at >= date_from)
    if date_to:
        query = query.filter(FileEvent.detected_at <= date_to)
    if activity:
        query = query.filter(FileEvent.event_type == activity)
    if file_type:
        query = query.filter(FileEvent.file_type == file_type.lower().lstrip("."))
    if status:
        query = query.filter(FileEvent.status_after == status)
    if file_id:
        query = query.filter(FileEvent.file_id == file_id)
    return query


def sort_events(query, sort: str):
    if sort == "detected_at_asc":
        return query.order_by(FileEvent.detected_at.asc(), FileEvent.server_received_at.asc())
    if sort == "name_asc":
        return query.order_by(FileEvent.file_name.asc(), FileEvent.detected_at.desc())
    if sort == "name_desc":
        return query.order_by(FileEvent.file_name.desc(), FileEvent.detected_at.desc())
    if sort == "size_desc":
        return query.order_by(FileEvent.file_size.desc(), FileEvent.detected_at.desc())
    return query.order_by(FileEvent.detected_at.desc(), FileEvent.server_received_at.desc())


def build_timeline(events: list[FileEvent]) -> list[TimelineEntry]:
    entries: list[TimelineEntry] = []
    for event in events:
        delay = upload_delay_seconds(event)
        klass = record_class(event)
        pairs = _timeline_points(event)
        for label, moment in pairs:
            entries.append(
                TimelineEntry(
                    event_id=event.id,
                    label=label,
                    occurred_at=moment,
                    event_type=event.event_type,
                    sha256=event.sha256,
                    file_size=event.file_size,
                    timestamp_source=event.timestamp_source,
                    monitoring_reliable=event.monitoring_reliable,
                    record_class=klass,
                    notes=event.notes,
                    upload_delay_seconds=delay,
                )
            )
    entries.sort(key=lambda item: item.occurred_at)
    return entries


def _timeline_points(event: FileEvent) -> list[tuple[str, datetime]]:
    detected = event.detected_at
    completed = event.copy_completed_at
    separate = (
        completed is not None
        and completed != detected
        and event.event_type in {"FILE_ADDED", "FILE_MODIFIED", "FILE_REPLACED"}
    )
    if event.timestamp_source == "reconciliation":
        return [("Presence confirmed when monitoring resumed", detected)]
    if event.event_type == "FILE_ADDED":
        if separate and completed is not None:
            return [("File detected", detected), ("File copy completed", completed)]
        return [("File added", detected)]
    if event.event_type == "FILE_MODIFIED":
        if separate and completed is not None:
            return [("Modification detected", detected), ("Modification completed", completed)]
        return [("File modified", detected)]
    if event.event_type == "FILE_REPLACED":
        if separate and completed is not None:
            return [("Replacement detected", detected), ("Replacement copy completed", completed)]
        return [("File replaced", detected)]
    if event.event_type == "FILE_DELETED":
        return [("File deleted", detected)]
    if event.event_type == "FILE_MOVED":
        return [("File moved", detected)]
    if event.event_type == "FILE_RENAMED":
        return [("File renamed", detected)]
    if event.event_type == "MONITORING_GAP":
        return [("Monitoring was unavailable", detected)]
    return [(event.event_type, detected)]


def file_to_out(db: Session, row: TrackedFile) -> FileOut:
    printer_name = ""
    folder_path = ""
    if row.printer_id:
        printer = db.get(Printer, row.printer_id)
        printer_name = printer.name if printer else ""
    if row.folder_id:
        folder = db.get(MonitoredFolder, row.folder_id)
        folder_path = folder.path if folder else ""
    latest = (
        db.query(FileEvent)
        .filter(FileEvent.file_id == row.id)
        .order_by(FileEvent.detected_at.desc())
        .first()
    )
    if latest and not printer_name:
        printer_name = latest.printer_name
    if latest and not folder_path:
        folder_path = latest.folder_path
    return FileOut(
        id=row.id,
        file_name=row.file_name,
        current_path=row.current_path,
        printer_name=printer_name,
        folder_path=folder_path,
        employee_username=row.employee_username,
        computer_name=row.computer_name,
        file_size=row.file_size,
        file_type=row.file_type,
        sha256=row.sha256,
        status=row.status,
        first_detected_at=row.first_detected_at,
        last_event_at=row.last_event_at,
        agent_id=row.agent_id,
    )
