from datetime import datetime

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_admin
from app.core.timeutil import utcnow
from app.database.session import get_db
from app.models.entities import AuditLog, User
from app.schemas.dto import AuditOut
from app.services.exporting import build_csv, build_workbook, filtered_events

router = APIRouter(tags=["reports"])


@router.get("/reports/export")
def export_report(
    report_type: str = Query(
        default="activity",
        pattern="^(activity|daily_additions|printer|employee|deleted|modified|file_history)$",
    ),
    export_format: str = Query(default="xlsx", alias="format", pattern="^(xlsx|csv)$"),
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
    tz_offset_minutes: int = 0,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> Response:
    events = filtered_events(
        db,
        report_type=report_type,
        search=search,
        printer=printer,
        employee=employee,
        computer=computer,
        date_from=date_from,
        date_to=date_to,
        activity=activity,
        file_type=file_type,
        status=status,
        file_id=file_id,
    )
    stamp = utcnow().strftime("%Y%m%d")
    if export_format == "csv":
        payload = build_csv(events, tz_offset_minutes)
        return Response(
            content=payload,
            media_type="text/csv",
            headers={"Content-Disposition": f'attachment; filename="{report_type}-{stamp}.csv"'},
        )
    payload = build_workbook(events, tz_offset_minutes)
    return Response(
        content=payload,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{report_type}-{stamp}.xlsx"'},
    )


@router.get("/audit", response_model=list[AuditOut])
def list_audit(
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
) -> list[AuditOut]:
    rows = db.query(AuditLog).order_by(AuditLog.created_at.desc()).limit(200).all()
    return [AuditOut.model_validate(row) for row in rows]
