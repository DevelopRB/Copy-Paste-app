from datetime import datetime

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import get_agent_from_header, get_current_user
from app.database.session import get_db
from app.models.entities import FileEvent, TrackedFile, User
from app.schemas.dto import EventBatchIn, EventBatchOut, EventOut, FacetsOut, HistoryOut, PageOut
from app.services.events import build_timeline, event_query, file_to_out, ingest_event, sort_events, to_event_out

router = APIRouter(tags=["events"])


@router.post("/events/bulk", response_model=EventBatchOut)
def ingest_bulk(
    body: EventBatchIn,
    x_agent_token: str = Header(),
    db: Session = Depends(get_db),
) -> EventBatchOut:
    agent = get_agent_from_header(x_agent_token, db)
    accepted: list[str] = []
    duplicates: list[str] = []
    for event in body.events:
        if event.event_type != "MONITORING_GAP" and not event.file_path:
            raise HTTPException(status_code=422, detail=f"Event {event.event_id} is missing file_path")
        try:
            with db.begin_nested():
                result = ingest_event(db, agent, event)
        except IntegrityError:
            result = "duplicate"
        if result == "duplicate":
            duplicates.append(str(event.event_id))
        else:
            accepted.append(str(event.event_id))
    db.commit()
    return EventBatchOut(accepted=accepted, duplicates=duplicates)


@router.get("/events", response_model=PageOut)
def list_events(
    search: str | None = None,
    printer: str | None = None,
    employee: str | None = None,
    computer: str | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    activity: str | None = None,
    file_type: str | None = None,
    status: str | None = Query(default=None),
    sort: str = "detected_at_desc",
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=200),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> PageOut:
    query = sort_events(
        event_query(
            db,
            search=search,
            printer=printer,
            employee=employee,
            computer=computer,
            date_from=date_from,
            date_to=date_to,
            activity=activity,
            file_type=file_type,
            status=status,
        ),
        sort,
    )
    total = query.count()
    rows = query.offset((page - 1) * page_size).limit(page_size).all()
    return PageOut(items=[to_event_out(row) for row in rows], total=total, page=page, page_size=page_size)


@router.get("/events/facets", response_model=FacetsOut)
def facets(db: Session = Depends(get_db), _: User = Depends(get_current_user)) -> FacetsOut:
    def values(column) -> list[str]:
        rows = db.query(column).distinct().all()
        return sorted({row[0] for row in rows if row[0]})

    return FacetsOut(
        printers=values(FileEvent.printer_name),
        employees=values(FileEvent.employee_username),
        computers=values(FileEvent.computer_name),
        file_types=values(FileEvent.file_type),
        activities=[
            "FILE_ADDED",
            "FILE_MODIFIED",
            "FILE_DELETED",
            "FILE_REPLACED",
            "FILE_MOVED",
            "FILE_RENAMED",
            "MONITORING_GAP",
        ],
        statuses=["available", "deleted", "processing"],
    )


@router.get("/events/{event_id}", response_model=EventOut)
def get_event(event_id: str, db: Session = Depends(get_db), _: User = Depends(get_current_user)) -> EventOut:
    row = db.get(FileEvent, event_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Event not found")
    return to_event_out(row)


@router.get("/files/{file_id}/history", response_model=HistoryOut)
def file_history(file_id: str, db: Session = Depends(get_db), _: User = Depends(get_current_user)) -> HistoryOut:
    row = db.get(TrackedFile, file_id)
    if row is None:
        raise HTTPException(status_code=404, detail="File not found")
    events = (
        db.query(FileEvent)
        .filter(FileEvent.file_id == file_id)
        .order_by(FileEvent.detected_at.asc())
        .all()
    )
    return HistoryOut(file=file_to_out(db, row), timeline=build_timeline(events))
