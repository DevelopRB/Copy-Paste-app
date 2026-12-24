from datetime import datetime, timedelta

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.timeutil import utcnow
from app.models.entities import Agent, FileEvent, MonitoredFolder
from app.schemas.dto import (
    ActivityPoint,
    AgentHealth,
    AgentOut,
    DashboardActivity,
    PrinterActivity,
    SummaryOut,
)
from app.services.events import event_query


def agent_is_online(agent: Agent, now: datetime | None = None) -> bool:
    if agent.last_heartbeat_at is None:
        return False
    moment = now or utcnow()
    return (moment - agent.last_heartbeat_at).total_seconds() <= settings.agent_offline_seconds


def agent_to_out(db: Session, agent: Agent) -> AgentOut:
    folder_count = (
        db.query(MonitoredFolder)
        .filter(MonitoredFolder.agent_id == agent.id, MonitoredFolder.suppressed.is_(False))
        .count()
    )
    return AgentOut(
        id=agent.id,
        computer_name=agent.computer_name,
        windows_username=agent.windows_username,
        ip_address=agent.ip_address,
        version=agent.version,
        last_heartbeat_at=agent.last_heartbeat_at,
        last_sync_at=agent.last_sync_at,
        last_error=agent.last_error,
        queue_depth=agent.queue_depth,
        monitored_folder_count=agent.monitored_folder_count,
        connection_status="online" if agent_is_online(agent) else "offline",
        folder_count=folder_count,
        created_at=agent.created_at,
    )


def summary(db: Session, start: datetime, end: datetime) -> SummaryOut:
    base = event_query(db, date_from=start, date_to=end).filter(FileEvent.event_type != "MONITORING_GAP")
    distinct_files = (
        base.filter(FileEvent.file_id.is_not(None))
        .with_entities(func.count(func.distinct(FileEvent.file_id)))
        .scalar()
    )
    def count_type(event_type: str) -> int:
        return base.filter(FileEvent.event_type == event_type).count()

    active = 0
    for agent in db.query(Agent).all():
        if agent_is_online(agent):
            active += 1
    folders = (
        db.query(MonitoredFolder)
        .filter(MonitoredFolder.enabled.is_(True), MonitoredFolder.suppressed.is_(False))
        .count()
    )
    return SummaryOut(
        total_files=int(distinct_files or 0),
        files_added=count_type("FILE_ADDED"),
        files_modified=count_type("FILE_MODIFIED") + count_type("FILE_REPLACED"),
        files_deleted=count_type("FILE_DELETED"),
        active_agents=active,
        monitored_folders=folders,
        range_start=start,
        range_end=end,
    )


def activity(db: Session, start: datetime, end: datetime, tz_offset_minutes: int) -> DashboardActivity:
    events = (
        event_query(db, date_from=start, date_to=end)
        .filter(FileEvent.event_type != "MONITORING_GAP")
        .all()
    )
    buckets: dict[str, dict[str, int]] = {}
    printers: dict[str, dict[str, int]] = {}
    day = start
    while day.date() <= end.date() and (end - start) <= timedelta(days=370):
        local = day - timedelta(minutes=tz_offset_minutes)
        buckets.setdefault(local.date().isoformat(), {"added": 0, "modified": 0, "deleted": 0})
        day += timedelta(days=1)
        if len(buckets) > 370:
            break

    for event in events:
        local = event.detected_at - timedelta(minutes=tz_offset_minutes)
        key = local.date().isoformat()
        bucket = buckets.setdefault(key, {"added": 0, "modified": 0, "deleted": 0})
        if event.event_type == "FILE_ADDED":
            bucket["added"] += 1
        elif event.event_type in {"FILE_MODIFIED", "FILE_REPLACED"}:
            bucket["modified"] += 1
        elif event.event_type == "FILE_DELETED":
            bucket["deleted"] += 1
        name = event.printer_name or "Unassigned"
        printer_bucket = printers.setdefault(name, {"added": 0, "modified": 0, "deleted": 0})
        if event.event_type == "FILE_ADDED":
            printer_bucket["added"] += 1
        elif event.event_type in {"FILE_MODIFIED", "FILE_REPLACED"}:
            printer_bucket["modified"] += 1
        elif event.event_type == "FILE_DELETED":
            printer_bucket["deleted"] += 1

    series = [
        ActivityPoint(date=key, added=value["added"], modified=value["modified"], deleted=value["deleted"])
        for key, value in sorted(buckets.items())
    ]
    printer_rows = [
        PrinterActivity(
            printer_name=name,
            added=value["added"],
            modified=value["modified"],
            deleted=value["deleted"],
            total=value["added"] + value["modified"] + value["deleted"],
        )
        for name, value in sorted(printers.items())
    ]
    agents = [agent_to_out(db, agent) for agent in db.query(Agent).order_by(Agent.computer_name).all()]
    connected = sum(1 for item in agents if item.connection_status == "online")
    return DashboardActivity(
        series=series,
        printers=printer_rows,
        agents=AgentHealth(connected=connected, disconnected=len(agents) - connected, agents=agents),
    )
