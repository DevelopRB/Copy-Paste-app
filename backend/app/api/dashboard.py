from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.timeutil import utcnow
from app.database.session import get_db
from app.models.entities import User
from app.schemas.dto import DashboardActivity, SummaryOut
from app.services.dashboard import activity, summary

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


def _range(date_from: datetime | None, date_to: datetime | None) -> tuple[datetime, datetime]:
    end = date_to or utcnow()
    start = date_from or (end - timedelta(days=1))
    return start, end


@router.get("/summary", response_model=SummaryOut)
def dashboard_summary(
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> SummaryOut:
    start, end = _range(date_from, date_to)
    return summary(db, start, end)


@router.get("/activity", response_model=DashboardActivity)
def dashboard_activity(
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    tz_offset_minutes: int = Query(default=0),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> DashboardActivity:
    start, end = _range(date_from, date_to)
    if date_from is None:
        start = end - timedelta(days=13)
    return activity(db, start, end, tz_offset_minutes)
