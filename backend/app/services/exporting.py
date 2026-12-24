from datetime import datetime, timedelta
from io import BytesIO

import pandas as pd
from sqlalchemy.orm import Session

from app.models.entities import FileEvent
from app.services.events import event_query

EXPORT_COLUMNS = [
    "File Name",
    "File Path",
    "Printer",
    "Employee",
    "Computer",
    "Activity",
    "Detection Date",
    "Detection Time",
    "Copy Completion Time",
    "File Size (MB)",
    "SHA-256",
    "Status",
    "Timestamp Source",
    "Monitoring Reliable",
    "Server Received (UTC)",
    "Record Class",
]


def _local(moment: datetime | None, tz_offset_minutes: int) -> datetime | None:
    if moment is None:
        return None
    return moment - timedelta(minutes=tz_offset_minutes)


def rows_for_export(events: list[FileEvent], tz_offset_minutes: int) -> list[dict]:
    rows = []
    for event in events:
        detected = _local(event.detected_at, tz_offset_minutes)
        completed = _local(event.copy_completed_at, tz_offset_minutes)
        size_mb = None if event.file_size is None else round(event.file_size / (1024 * 1024), 3)
        source = event.timestamp_source
        reliable = event.monitoring_reliable
        record = "reconciled" if source == "reconciliation" or not reliable else "observed"
        rows.append(
            {
                "File Name": event.file_name,
                "File Path": event.file_path,
                "Printer": event.printer_name,
                "Employee": event.employee_username,
                "Computer": event.computer_name,
                "Activity": event.event_type,
                "Detection Date": detected.date().isoformat() if detected else "",
                "Detection Time": detected.strftime("%H:%M:%S") if detected else "",
                "Copy Completion Time": completed.strftime("%Y-%m-%d %H:%M:%S") if completed else "",
                "File Size (MB)": size_mb,
                "SHA-256": event.sha256 or "",
                "Status": event.status_after,
                "Timestamp Source": source,
                "Monitoring Reliable": "yes" if reliable else "no",
                "Server Received (UTC)": event.server_received_at.strftime("%Y-%m-%d %H:%M:%S"),
                "Record Class": record,
            }
        )
    return rows


def summary_frame(events: list[FileEvent]) -> pd.DataFrame:
    counts: dict[str, int] = {}
    for event in events:
        counts[event.event_type] = counts.get(event.event_type, 0) + 1
    data = [{"Metric": key, "Count": value} for key, value in sorted(counts.items())]
    data.append({"Metric": "Total events", "Count": len(events)})
    return pd.DataFrame(data or [{"Metric": "Total events", "Count": 0}])


def printer_frame(events: list[FileEvent]) -> pd.DataFrame:
    buckets: dict[str, dict[str, int]] = {}
    for event in events:
        name = event.printer_name or "Unassigned"
        bucket = buckets.setdefault(name, {"Added": 0, "Modified": 0, "Deleted": 0, "Other": 0})
        if event.event_type == "FILE_ADDED":
            bucket["Added"] += 1
        elif event.event_type in {"FILE_MODIFIED", "FILE_REPLACED"}:
            bucket["Modified"] += 1
        elif event.event_type == "FILE_DELETED":
            bucket["Deleted"] += 1
        else:
            bucket["Other"] += 1
    data = [{"Printer": name, **values, "Total": sum(values.values())} for name, values in sorted(buckets.items())]
    return pd.DataFrame(data or [{"Printer": "", "Added": 0, "Modified": 0, "Deleted": 0, "Other": 0, "Total": 0}])


def filtered_events(
    db: Session,
    *,
    report_type: str,
    search: str | None,
    printer: str | None,
    employee: str | None,
    computer: str | None,
    date_from: datetime | None,
    date_to: datetime | None,
    activity: str | None,
    file_type: str | None,
    status: str | None,
    file_id: str | None,
) -> list[FileEvent]:
    chosen_activity = activity
    chosen_status = status
    if report_type == "daily_additions":
        chosen_activity = "FILE_ADDED"
    elif report_type == "deleted":
        chosen_activity = "FILE_DELETED"
    elif report_type == "modified":
        chosen_activity = None
    elif report_type == "file_history" and not file_id and not search:
        return []

    query = event_query(
        db,
        search=search,
        printer=printer,
        employee=employee,
        computer=computer,
        date_from=date_from,
        date_to=date_to,
        activity=chosen_activity,
        file_type=file_type,
        status=chosen_status,
        file_id=file_id,
    )
    events = query.order_by(FileEvent.detected_at.asc()).all()
    if report_type == "modified":
        events = [event for event in events if event.event_type in {"FILE_MODIFIED", "FILE_REPLACED"}]
    if report_type == "printer" and printer:
        events = [event for event in events if event.printer_name == printer]
    return events


def build_workbook(events: list[FileEvent], tz_offset_minutes: int) -> bytes:
    activity_df = pd.DataFrame(rows_for_export(events, tz_offset_minutes), columns=EXPORT_COLUMNS)
    buffer = BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        activity_df.to_excel(writer, sheet_name="File Activity", index=False)
        summary_frame(events).to_excel(writer, sheet_name="Summary", index=False)
        printer_frame(events).to_excel(writer, sheet_name="Printer-wise Breakdown", index=False)
    return buffer.getvalue()


def build_csv(events: list[FileEvent], tz_offset_minutes: int) -> bytes:
    frame = pd.DataFrame(rows_for_export(events, tz_offset_minutes), columns=EXPORT_COLUMNS)
    return frame.to_csv(index=False).encode("utf-8")
