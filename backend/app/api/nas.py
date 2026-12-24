from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_admin
from app.core.config import settings
from app.core.paths import path_key
from app.core.timeutil import utcnow
from app.database.session import get_db
from app.models.entities import User
from app.models.nas import NasAccessIssue, NasEvent, NasLocation, NasNode, NasPending, NasScanCheckpoint
from app.schemas.nas import (
    NasAccessOut,
    NasEventPage,
    NasFileHistory,
    NasLocationIn,
    NasAccessIssueOut,
    NasLocationOut,
    NasLocationUpdate,
    NasSummaryOut,
    NasNodePage,
    NasProbeIn,
    NasProbeOut,
    NasTimelineItem,
)
from app.services.audit import write_audit
from app.services.backup import create_backup, list_backups, verify_backup
from app.services.nas_export import build_csv, build_workbook
from app.services.nas_query import ACTIVITY_TYPES, ancestors, apply_event_filters, sort_events, timeline
from app.services.nas_scanner import probe_path, scan_location

router = APIRouter(prefix="/nas", tags=["nas"])


def _clean_path(value: str) -> str:
    text = value.strip().replace("/", "\\")
    unc = text.startswith("\\\\")
    body = text[2:] if unc else text
    while "\\\\" in body:
        body = body.replace("\\\\", "\\")
    text = ("\\\\" + body if unc else body).rstrip("\\")
    drive = len(text) >= 3 and text[1] == ":"
    if not unc and not drive:
        raise HTTPException(status_code=422, detail="Paste the full path from File Explorer, for example \\\\publishing\\gph\\Gyan Publishing House_97881212")
    return text


def _get_location(db: Session, nas_id: str) -> NasLocation:
    location = db.get(NasLocation, nas_id)
    if location is None or location.removed:
        raise HTTPException(status_code=404, detail="NAS location not found")
    return location


def _checked_folders(db: Session) -> dict[str, int]:
    rows = (
        db.query(NasScanCheckpoint.nas_id, func.count(NasScanCheckpoint.path_key))
        .group_by(NasScanCheckpoint.nas_id)
        .all()
    )
    return {nas_id: count for nas_id, count in rows}


def _location_out(location: NasLocation, checked: int) -> NasLocationOut:
    return NasLocationOut.model_validate(location).model_copy(update={"checked_folders": checked})


@router.get("", response_model=list[NasLocationOut])
def list_locations(db: Session = Depends(get_db), _: User = Depends(get_current_user)) -> list[NasLocationOut]:
    checked = _checked_folders(db)
    rows = (
        db.query(NasLocation)
        .filter(NasLocation.removed.is_(False))
        .order_by(NasLocation.name.asc())
        .all()
    )
    return [_location_out(row, checked.get(row.id, 0)) for row in rows]


@router.post("", response_model=NasLocationOut)
def create_location(
    body: NasLocationIn,
    db: Session = Depends(get_db),
    user: User = Depends(require_admin),
) -> NasLocation:
    path = _clean_path(body.unc_path)
    key = path_key(path)
    if db.query(NasLocation).filter(NasLocation.path_key == key, NasLocation.removed.is_(False)).first():
        raise HTTPException(status_code=409, detail="That network path is already configured")
    location = NasLocation(
        name=body.name.strip(),
        unc_path=path,
        path_key=key,
        enabled=body.enabled,
        status="pending" if body.enabled else "disabled",
        scan_interval_seconds=body.scan_interval_seconds,
        stable_seconds=body.stable_seconds,
        scan_requested=body.enabled,
    )
    db.add(location)
    db.flush()
    write_audit(db, user, "nas.create", "nas_location", location.id, {"name": location.name, "path": path})
    db.commit()
    db.refresh(location)
    return location


@router.put("/{nas_id}", response_model=NasLocationOut)
def update_location(
    nas_id: str,
    body: NasLocationUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(require_admin),
) -> NasLocation:
    location = _get_location(db, nas_id)
    if body.name is not None:
        location.name = body.name.strip()
    if body.scan_interval_seconds is not None:
        location.scan_interval_seconds = body.scan_interval_seconds
    if body.stable_seconds is not None:
        location.stable_seconds = body.stable_seconds
    if body.unc_path is not None:
        path = _clean_path(body.unc_path)
        key = path_key(path)
        clash = (
            db.query(NasLocation)
            .filter(NasLocation.path_key == key, NasLocation.removed.is_(False), NasLocation.id != location.id)
            .first()
        )
        if clash:
            raise HTTPException(status_code=409, detail="That network path is already configured")
        if key != location.path_key:
            db.query(NasNode).filter(NasNode.nas_id == location.id).delete()
            db.query(NasPending).filter(NasPending.nas_id == location.id).delete()
            db.query(NasScanCheckpoint).filter(NasScanCheckpoint.nas_id == location.id).delete()
            location.unc_path = path
            location.path_key = key
            location.baseline_completed = False
            location.scan_generation = 0
            location.folder_count = 0
            location.file_count = 0
            location.status = "pending"
            location.scan_requested = True
    if body.enabled is not None:
        location.enabled = body.enabled
        if body.enabled:
            location.scan_requested = True
            if location.status == "disabled":
                location.status = "pending"
        else:
            location.status = "disabled"
    write_audit(db, user, "nas.update", "nas_location", location.id, {"name": location.name})
    db.commit()
    db.refresh(location)
    return location


@router.delete("/{nas_id}", status_code=204)
def remove_location(
    nas_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(require_admin),
) -> None:
    location = _get_location(db, nas_id)
    location.removed = True
    location.enabled = False
    location.status = "disabled"
    write_audit(db, user, "nas.remove", "nas_location", location.id, {"name": location.name})
    db.commit()


@router.get("/access", response_model=NasAccessOut)
def access_status(_: User = Depends(get_current_user)) -> NasAccessOut:
    username = settings.nas_username.strip()
    return NasAccessOut(username=username, configured=bool(username and settings.nas_password))


@router.post("/probe", response_model=NasProbeOut)
def probe(body: NasProbeIn, _: User = Depends(require_admin)) -> NasProbeOut:
    reachable, message = probe_path(_clean_path(body.unc_path))
    return NasProbeOut(reachable=reachable, message=message)


@router.post("/{nas_id}/probe", response_model=NasProbeOut)
def probe_location(
    nas_id: str,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
) -> NasProbeOut:
    location = _get_location(db, nas_id)
    reachable, message = probe_path(location.unc_path)
    return NasProbeOut(reachable=reachable, message=message)


@router.post("/{nas_id}/scan")
def request_scan(
    nas_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(require_admin),
) -> dict:
    location = _get_location(db, nas_id)
    if not location.enabled:
        raise HTTPException(status_code=409, detail="Enable monitoring before scanning")
    write_audit(db, user, "nas.scan", "nas_location", location.id, {})
    if settings.nas_worker_enabled:
        already = location.status == "scanning"
        location.scan_requested = True
        db.commit()
        if already:
            message = "Already scanning. The folder and file totals stay at the saved count until a new folder is reached. The checked number is the folders this pass has finished."
        else:
            message = "Scan queued. It will start when the monitor is free."
        return {"status": "queued", "message": message}
    scan_location(db, location)
    db.refresh(location)
    return {"status": "scanned", "connection": location.status}


@router.get("/backups")
def backups(_: User = Depends(require_admin)) -> dict:
    return {
        "backups": list_backups(),
        "restore": "Stop the server, replace data/tracking.db with the backup file, and delete data/tracking.db-wal and data/tracking.db-shm before starting again.",
    }


@router.post("/backups")
def backup_now(_: User = Depends(require_admin)) -> dict:
    created = create_backup()
    if created is None:
        raise HTTPException(status_code=409, detail="This database cannot be backed up from here")
    return {"file": created.name, "bytes": created.stat().st_size, "check": verify_backup(Path(created))}


@router.get("/summary", response_model=NasSummaryOut)
def nas_summary(
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> NasSummaryOut:
    locations = db.query(NasLocation).filter(NasLocation.removed.is_(False)).all()
    added = db.query(NasEvent).filter(NasEvent.event_type == "FILE_ADDED")
    deleted = db.query(NasEvent).filter(NasEvent.event_type.in_(("FILE_DELETED", "FOLDER_DELETED")))
    if date_from is not None:
        added = added.filter(NasEvent.detected_at >= date_from)
        deleted = deleted.filter(NasEvent.detected_at >= date_from)
    if date_to is not None:
        added = added.filter(NasEvent.detected_at <= date_to)
        deleted = deleted.filter(NasEvent.detected_at <= date_to)
    return NasSummaryOut(
        locations=len(locations),
        connected=sum(1 for row in locations if row.status == "connected"),
        disconnected=sum(1 for row in locations if row.status == "disconnected"),
        scanning=sum(1 for row in locations if row.status == "scanning"),
        folders=sum(row.folder_count for row in locations),
        files=sum(row.file_count for row in locations),
        files_added_today=added.count(),
        files_deleted_today=deleted.count(),
        permission_errors=db.query(NasAccessIssue).filter(NasAccessIssue.kind == "permission").count(),
        inaccessible_folders=db.query(NasAccessIssue).filter(NasAccessIssue.kind == "unreachable").count(),
    )


@router.get("/issues", response_model=list[NasAccessIssueOut])
def list_issues(
    nas_id: str | None = None,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> list[NasAccessIssueOut]:
    query = db.query(NasAccessIssue, NasLocation.name).join(NasLocation, NasLocation.id == NasAccessIssue.nas_id)
    if nas_id:
        query = query.filter(NasAccessIssue.nas_id == nas_id)
    rows = query.order_by(NasAccessIssue.recorded_at.desc()).limit(200).all()
    return [
        NasAccessIssueOut(
            id=issue.id,
            nas_id=issue.nas_id,
            nas_name=name,
            full_path=issue.full_path,
            kind=issue.kind,
            message=issue.message,
            recorded_at=issue.recorded_at,
        )
        for issue, name in rows
    ]


@router.get("/events", response_model=NasEventPage)
def list_events(
    nas_id: str | None = None,
    search: str | None = None,
    activity: str | None = None,
    extension: str | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    employee: str | None = None,
    computer: str | None = None,
    folder: str | None = None,
    report_type: str = Query(default="activity", pattern="^(activity|added|deleted|modified|history|folder|date|nas)$"),
    node_id: str | None = None,
    sort: str = Query(default="detected_at_desc", pattern="^(detected_at_desc|detected_at_asc|name_asc|name_desc|size_desc)$"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> NasEventPage:
    query = apply_event_filters(
        db.query(NasEvent),
        nas_id=nas_id,
        search=search,
        activity=activity,
        extension=extension,
        date_from=date_from,
        date_to=date_to,
        employee=employee,
        computer=computer,
        folder=folder,
        node_id=node_id,
        report_type=report_type,
    )
    total = query.count()
    rows = sort_events(query, sort).offset((page - 1) * page_size).limit(page_size).all()
    return NasEventPage(
        items=rows,
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/events/types")
def event_types(_: User = Depends(get_current_user)) -> list[str]:
    return list(ACTIVITY_TYPES)


@router.get("/{nas_id}/children", response_model=NasNodePage)
def list_children(
    nas_id: str,
    parent_id: str | None = None,
    include_missing: bool = False,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=100),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> NasNodePage:
    _get_location(db, nas_id)
    query = db.query(NasNode).filter(NasNode.nas_id == nas_id)
    if parent_id:
        query = query.filter(NasNode.parent_id == parent_id)
    else:
        query = query.filter(NasNode.parent_id.is_(None))
    if not include_missing:
        query = query.filter(NasNode.status != "missing")
    total = query.count()
    rows = (
        query.order_by(NasNode.is_directory.desc(), NasNode.name.asc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    return NasNodePage(items=rows, total=total, page=page, page_size=page_size)


@router.get("/nodes/{node_id}", response_model=NasFileHistory)
def file_history(
    node_id: str,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> NasFileHistory:
    node = db.get(NasNode, node_id)
    if node is None:
        raise HTTPException(status_code=404, detail="File not found")
    location = db.get(NasLocation, node.nas_id)
    events = (
        db.query(NasEvent)
        .filter(NasEvent.node_id == node.id)
        .order_by(NasEvent.detected_at.asc(), NasEvent.id.asc())
        .all()
    )
    return NasFileHistory(
        node=node,
        nas_name=location.name if location else "",
        ancestors=ancestors(db, node),
        timeline=[NasTimelineItem(**item) for item in timeline(events)],
        events=events,
    )


@router.get("/reports/export")
def export_nas(
    report_type: str = Query(default="activity", pattern="^(activity|nas|date|folder|added|deleted|modified|history)$"),
    export_format: str = Query(default="xlsx", alias="format", pattern="^(xlsx|csv)$"),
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
    tz_offset_minutes: int = 0,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> Response:
    events = sort_events(
        apply_event_filters(
            db.query(NasEvent),
            nas_id=nas_id,
            search=search,
            activity=activity,
            extension=extension,
            date_from=date_from,
            date_to=date_to,
            employee=employee,
            computer=computer,
            folder=folder,
            node_id=node_id,
            report_type=report_type,
        ),
        "detected_at_asc",
    ).all()
    locations = db.query(NasLocation).filter(NasLocation.removed.is_(False)).all()
    if nas_id:
        locations = [row for row in locations if row.id == nas_id]
    stamp = utcnow().strftime("%Y%m%d")
    if export_format == "csv":
        payload = build_csv(events, tz_offset_minutes)
        media = "text/csv"
        filename = f"nas-{report_type}-{stamp}.csv"
    else:
        payload = build_workbook(events, locations, tz_offset_minutes)
        media = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        filename = f"nas-{report_type}-{stamp}.xlsx"
    return Response(content=payload, media_type=media, headers={"Content-Disposition": f'attachment; filename="{filename}"'})
