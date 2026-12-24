from datetime import datetime

from sqlalchemy import or_
from sqlalchemy.orm import Query, Session

from app.models.nas import NasEvent, NasNode

ACTIVITY_TYPES = (
    "FILE_ADDED",
    "FILE_DELETED",
    "FILE_MODIFIED",
    "FILE_REPLACED",
    "FILE_RENAMED",
    "FILE_MOVED",
    "FOLDER_CREATED",
    "FOLDER_DELETED",
    "FOLDER_RENAMED",
    "FOLDER_MOVED",
    "NAS_DISCONNECTED",
    "NAS_RECONNECTED",
)


def apply_event_filters(
    query: Query,
    *,
    nas_id: str | None = None,
    search: str | None = None,
    activity: str | None = None,
    extension: str | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    employee: str | None = None,
    computer: str | None = None,
    folder: str | None = None,
    node_id: str | None = None,
    report_type: str = "activity",
) -> Query:
    if nas_id:
        query = query.filter(NasEvent.nas_id == nas_id)
    if node_id or report_type == "history":
        query = query.filter(NasEvent.node_id == node_id)
    if activity:
        query = query.filter(NasEvent.event_type == activity)
    if extension:
        query = query.filter(NasEvent.extension == extension.lower().lstrip("."))
    if date_from is not None:
        query = query.filter(NasEvent.detected_at >= date_from)
    if date_to is not None:
        query = query.filter(NasEvent.detected_at <= date_to)
    if employee:
        query = query.filter(NasEvent.host_user.ilike(f"%{employee}%"))
    if computer:
        query = query.filter(NasEvent.host_name.ilike(f"%{computer}%"))
    if folder:
        prefix = folder.replace("/", "\\").strip("\\")
        query = query.filter(
            or_(NasEvent.relative_path == prefix, NasEvent.relative_path.ilike(prefix + "\\%"))
        )
    if search:
        like = f"%{search}%"
        query = query.filter(
            or_(
                NasEvent.file_name.ilike(like),
                NasEvent.relative_path.ilike(like),
                NasEvent.full_path.ilike(like),
                NasEvent.sha256.ilike(like),
            )
        )
    if report_type == "added":
        query = query.filter(NasEvent.event_type == "FILE_ADDED")
    elif report_type == "deleted":
        query = query.filter(NasEvent.event_type == "FILE_DELETED")
    elif report_type == "modified":
        query = query.filter(NasEvent.event_type.in_(("FILE_MODIFIED", "FILE_REPLACED")))
    return query


def sort_events(query: Query, sort: str) -> Query:
    if sort == "detected_at_asc":
        return query.order_by(NasEvent.detected_at.asc(), NasEvent.id.asc())
    if sort == "name_asc":
        return query.order_by(NasEvent.file_name.asc(), NasEvent.detected_at.desc())
    if sort == "name_desc":
        return query.order_by(NasEvent.file_name.desc(), NasEvent.detected_at.desc())
    if sort == "size_desc":
        return query.order_by(NasEvent.file_size.desc(), NasEvent.detected_at.desc())
    return query.order_by(NasEvent.detected_at.desc(), NasEvent.id.desc())


def timeline(events: list[NasEvent]) -> list[dict]:
    """One history line per stored fact. Reconstructed lines say they are not arrival times."""
    lines: list[dict] = []
    for event in events:
        observed = event.verification_status == "observed"
        if event.event_type == "FILE_ADDED":
            lines.append(_line(event, event.detected_at, "File detected." if observed else "File noticed during a scan. This is not a verified arrival time."))
            if event.copy_completed_at and event.copy_completed_at != event.detected_at:
                done = "Copy completed." if observed else "File size was stable and the hash was calculated."
                lines.append(_line(event, event.copy_completed_at, done))
        elif event.event_type == "FILE_MODIFIED":
            lines.append(_line(event, event.detected_at, "File modified." if observed else "File content or timestamp differed on a later scan."))
        elif event.event_type == "FILE_REPLACED":
            lines.append(_line(event, event.detected_at, "File replaced." if observed else "A different file was found at this path on a later scan."))
        elif event.event_type == "FILE_DELETED":
            lines.append(_line(event, event.detected_at, "File deleted." if observed else "File was missing when the share was scanned. Deletion time was not observed."))
        elif event.event_type == "FILE_RENAMED":
            lines.append(_line(event, event.detected_at, f"File renamed. Previous path: {event.previous_path or '—'}."))
        elif event.event_type == "FILE_MOVED":
            lines.append(_line(event, event.detected_at, f"File moved. Previous path: {event.previous_path or '—'}."))
        elif event.event_type == "FOLDER_CREATED":
            lines.append(_line(event, event.detected_at, "Folder created." if observed else "Folder was first seen on a scan."))
        elif event.event_type == "FOLDER_DELETED":
            lines.append(_line(event, event.detected_at, "Folder deleted." if observed else "Folder was missing when the share was scanned."))
        elif event.event_type == "FOLDER_RENAMED":
            lines.append(_line(event, event.detected_at, "Folder renamed."))
        elif event.event_type == "FOLDER_MOVED":
            lines.append(_line(event, event.detected_at, "Folder moved."))
        else:
            lines.append(_line(event, event.detected_at, event.event_type.replace("_", " ").title() + "."))
    return lines


def _line(event: NasEvent, moment: datetime, text: str) -> dict:
    return {
        "at": moment,
        "text": text,
        "event_type": event.event_type,
        "event_source": event.event_source,
        "verification_status": event.verification_status,
        "reconstructed": event.verification_status != "observed",
    }


def ancestors(db: Session, node: NasNode) -> list[NasNode]:
    chain: list[NasNode] = []
    seen: set[str] = set()
    parent_id = node.parent_id
    while parent_id and parent_id not in seen and len(chain) < 100:
        seen.add(parent_id)
        parent = db.get(NasNode, parent_id)
        if parent is None:
            break
        chain.append(parent)
        parent_id = parent.parent_id
    chain.reverse()
    return chain
