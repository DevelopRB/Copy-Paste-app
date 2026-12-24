from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_admin
from app.core.timeutil import utcnow
from app.database.session import get_db
from app.models.attribution import AuditServer, Employee, EventAttribution
from app.models.entities import User
from app.models.nas import NasEvent
from app.schemas.attribution import (
    AttributedNasEvent,
    AttributedNasEventPage,
    AuditServerOut,
    EmployeeIn,
    EmployeeOut,
)
from app.services.audit import write_audit
from app.services.attribution import FILE_OPS
from app.services.audit_parse import share_relative
from app.services.nas_query import apply_event_filters, sort_events

router = APIRouter(prefix="/attribution", tags=["attribution"])


@router.get("/servers", response_model=list[AuditServerOut])
def list_servers(db: Session = Depends(get_db), _: User = Depends(get_current_user)) -> list[AuditServer]:
    return db.query(AuditServer).order_by(AuditServer.name.asc()).all()


@router.get("/employees", response_model=list[EmployeeOut])
def list_employees(db: Session = Depends(get_db), _: User = Depends(get_current_user)) -> list[Employee]:
    return db.query(Employee).order_by(Employee.employee_name.asc()).all()


@router.post("/employees", response_model=EmployeeOut)
def create_employee(
    body: EmployeeIn,
    db: Session = Depends(get_db),
    user: User = Depends(require_admin),
) -> Employee:
    sid = body.sid.strip()
    if db.query(Employee).filter(Employee.sid == sid).one_or_none():
        raise HTTPException(status_code=409, detail="That SID is already mapped")
    row = Employee(
        employee_name=body.employee_name.strip(),
        windows_username=body.windows_username.strip(),
        domain=body.domain.strip(),
        sid=sid,
        department=body.department.strip(),
        active=body.active,
    )
    db.add(row)
    db.flush()
    write_audit(db, user, "employee.create", "employee", row.id, {"sid": sid})
    db.commit()
    db.refresh(row)
    return row


@router.get("/events", response_model=AttributedNasEventPage)
def attributed_events(
    nas_id: str | None = None,
    search: str | None = None,
    activity: str | None = None,
    employee: str | None = None,
    computer: str | None = None,
    attribution_status: str | None = Query(default=None, pattern="^(VERIFIED|UNKNOWN|AMBIGUOUS|PENDING_AUDIT)$"),
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    folder: str | None = None,
    file_changes: bool = False,
    sort: str = Query(default="detected_at_desc", pattern="^(detected_at_desc|detected_at_asc|name_asc|name_desc|size_desc)$"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> AttributedNasEventPage:
    query = apply_event_filters(
        db.query(NasEvent),
        nas_id=nas_id,
        search=search,
        activity=activity,
        date_from=date_from,
        date_to=date_to,
        folder=folder,
        report_type="activity",
    )
    if file_changes and not activity:
        query = query.filter(NasEvent.event_type.in_(tuple(FILE_OPS)))
    query = query.outerjoin(EventAttribution, EventAttribution.nas_event_id == NasEvent.id)
    if employee:
        like = f"%{employee}%"
        query = query.filter(
            or_(
                EventAttribution.employee_name.ilike(like),
                EventAttribution.windows_username.ilike(like),
            )
        )
    if computer:
        query = query.filter(EventAttribution.source_ip.ilike(f"%{computer}%") | EventAttribution.source_computer.ilike(f"%{computer}%"))
    if attribution_status:
        if attribution_status == "PENDING_AUDIT":
            query = query.filter(or_(EventAttribution.status == "PENDING_AUDIT", EventAttribution.id.is_(None)))
        else:
            query = query.filter(EventAttribution.status == attribution_status)
    total = query.count()
    rows = sort_events(query, sort).offset((page - 1) * page_size).limit(page_size).all()
    attrs = {
        item.nas_event_id: item
        for item in db.query(EventAttribution).filter(EventAttribution.nas_event_id.in_([row.id for row in rows] or [""])).all()
    }
    return AttributedNasEventPage(
        items=[_out(row, attrs.get(row.id)) for row in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/employees/activity", response_model=AttributedNasEventPage)
def employee_activity(
    employee: str | None = None,
    computer: str | None = None,
    nas_id: str | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> AttributedNasEventPage:
    return attributed_events(
        nas_id=nas_id,
        search=None,
        activity=None,
        employee=employee,
        computer=computer,
        attribution_status="VERIFIED",
        date_from=None,
        date_to=None,
        folder=None,
        file_changes=True,
        sort="detected_at_desc",
        page=page,
        page_size=page_size,
        db=db,
        _=user,
    )


def _out(event: NasEvent, attr: EventAttribution | None) -> AttributedNasEvent:
    verified = attr is not None and attr.status == "VERIFIED"
    server, _share, _relative = share_relative(event.full_path)
    file_change = event.event_type in FILE_OPS
    status = attr.status if attr else ("PENDING_AUDIT" if file_change else "UNKNOWN")
    notes = attr.notes if attr else (
        "Waiting for server audit records." if file_change else "This row is a connection event, not an employee file operation."
    )
    return AttributedNasEvent(
        id=event.id,
        nas_id=event.nas_id,
        node_id=event.node_id,
        nas_name=event.nas_name,
        event_type=event.event_type,
        file_name=event.file_name,
        relative_path=event.relative_path,
        full_path=event.full_path,
        file_size=event.file_size,
        detected_at=event.detected_at,
        verification_status=event.verification_status,
        monitoring_computer=event.host_name,
        monitoring_user=event.host_user,
        nas_server=(attr.nas_server if attr and attr.nas_server else server),
        employee_name=attr.employee_name if verified else "",
        windows_username=attr.windows_username if verified else "",
        domain=attr.domain if verified else "",
        sid=attr.sid if verified else "",
        source_computer=attr.source_computer if verified else "",
        source_ip=attr.source_ip if verified else "",
        attribution_status=status,
        attribution_notes=notes,
        audit_time=attr.audit_time if verified else None,
    )
