from datetime import datetime, timedelta
from io import BytesIO

import pandas as pd

from app.models.nas import NasEvent, NasLocation


COLUMNS = [
    "NAS Name",
    "File Name",
    "File Extension",
    "Complete Path",
    "Activity Type",
    "File Size",
    "Detection Date",
    "Detection Time",
    "Completion Time",
    "SHA-256",
    "Employee",
    "Computer",
    "Event Source",
    "Verification Status",
]


def _local(moment: datetime | None, tz_offset_minutes: int) -> datetime | None:
    if moment is None:
        return None
    return moment - timedelta(minutes=tz_offset_minutes)


def activity_rows(events: list[NasEvent], tz_offset_minutes: int) -> list[dict]:
    rows = []
    for event in events:
        detected = _local(event.detected_at, tz_offset_minutes)
        completed = _local(event.copy_completed_at, tz_offset_minutes)
        size_mb = None if event.file_size is None else round(event.file_size / (1024 * 1024), 3)
        rows.append(
            {
                "NAS Name": event.nas_name,
                "File Name": event.file_name,
                "File Extension": event.extension,
                "Complete Path": event.full_path or event.relative_path,
                "Activity Type": event.event_type,
                "File Size": size_mb,
                "Detection Date": detected.date().isoformat() if detected else "",
                "Detection Time": detected.strftime("%H:%M:%S") if detected else "",
                "Completion Time": completed.strftime("%Y-%m-%d %H:%M:%S") if completed else "",
                "SHA-256": event.sha256 or "",
                "Employee": event.host_user,
                "Computer": event.host_name,
                "Event Source": event.event_source,
                "Verification Status": event.verification_status,
            }
        )
    return rows


def summary_rows(events: list[NasEvent], locations: list[NasLocation]) -> list[dict]:
    by_name: dict[str, dict[str, int]] = {}
    for event in events:
        bucket = by_name.setdefault(
            event.nas_name,
            {"Added": 0, "Deleted": 0, "Modified": 0, "Other": 0},
        )
        if event.event_type == "FILE_ADDED":
            bucket["Added"] += 1
        elif event.event_type in {"FILE_DELETED", "FOLDER_DELETED"}:
            bucket["Deleted"] += 1
        elif event.event_type in {"FILE_MODIFIED", "FILE_REPLACED"}:
            bucket["Modified"] += 1
        else:
            bucket["Other"] += 1
    known = {location.name: location for location in locations}
    names = list(dict.fromkeys([*known.keys(), *by_name.keys()]))
    rows = []
    for name in names:
        location = known.get(name)
        counts = by_name.get(name, {"Added": 0, "Deleted": 0, "Modified": 0, "Other": 0})
        rows.append(
            {
                "NAS Name": name,
                "Status": location.status if location else "",
                "Folders": location.folder_count if location else "",
                "Files": location.file_count if location else "",
                "Added": counts["Added"],
                "Deleted": counts["Deleted"],
                "Modified": counts["Modified"],
                "Other Events": counts["Other"],
                "Last Successful Scan (UTC)": location.last_success_at.strftime("%Y-%m-%d %H:%M:%S")
                if location and location.last_success_at
                else "",
            }
        )
    return rows or [{"NAS Name": "", "Status": "", "Folders": 0, "Files": 0, "Added": 0, "Deleted": 0, "Modified": 0, "Other Events": 0, "Last Successful Scan (UTC)": ""}]


def build_workbook(events: list[NasEvent], locations: list[NasLocation], tz_offset_minutes: int) -> bytes:
    rows = activity_rows(events, tz_offset_minutes)
    frame = pd.DataFrame(rows, columns=COLUMNS)
    added = frame[frame["Activity Type"] == "FILE_ADDED"] if not frame.empty else frame
    deleted = frame[frame["Activity Type"].isin(["FILE_DELETED", "FOLDER_DELETED"])] if not frame.empty else frame
    modified = frame[frame["Activity Type"].isin(["FILE_MODIFIED", "FILE_REPLACED"])] if not frame.empty else frame
    buffer = BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        frame.to_excel(writer, sheet_name="Complete Activity", index=False)
        added.to_excel(writer, sheet_name="Added Files", index=False)
        deleted.to_excel(writer, sheet_name="Deleted Files", index=False)
        modified.to_excel(writer, sheet_name="Modified Files", index=False)
        pd.DataFrame(summary_rows(events, locations)).to_excel(writer, sheet_name="NAS Summary", index=False)
        pd.DataFrame(date_rows(rows)).to_excel(writer, sheet_name="Date Summary", index=False)
    return buffer.getvalue()


def date_rows(rows: list[dict]) -> list[dict]:
    buckets: dict[str, dict[str, int]] = {}
    for row in rows:
        day = str(row.get("Detection Date") or "")
        bucket = buckets.setdefault(day, {"Added": 0, "Deleted": 0, "Modified": 0, "Other": 0})
        kind = row.get("Activity Type")
        if kind == "FILE_ADDED":
            bucket["Added"] += 1
        elif kind in {"FILE_DELETED", "FOLDER_DELETED"}:
            bucket["Deleted"] += 1
        elif kind in {"FILE_MODIFIED", "FILE_REPLACED"}:
            bucket["Modified"] += 1
        else:
            bucket["Other"] += 1
    return [
        {"Date": day, "Added": counts["Added"], "Deleted": counts["Deleted"], "Modified": counts["Modified"], "Other Events": counts["Other"]}
        for day, counts in sorted(buckets.items())
    ] or [{"Date": "", "Added": 0, "Deleted": 0, "Modified": 0, "Other Events": 0}]


def build_csv(events: list[NasEvent], tz_offset_minutes: int) -> bytes:
    frame = pd.DataFrame(activity_rows(events, tz_offset_minutes), columns=COLUMNS)
    return frame.to_csv(index=False).encode("utf-8")
