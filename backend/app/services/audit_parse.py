"""Parse Windows Security event XML and classify the file operation.

A 4663 record is not treated as a modification unless the access mask shows a write or delete.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from xml.etree import ElementTree

WATCHED_IDS = {4660, 4663, 5145, 1102}

READ_MASK = 0x1 | 0x8 | 0x20 | 0x80 | 0x20000
WRITE_MASK = 0x2 | 0x4 | 0x10 | 0x100 | 0x40000 | 0x80000
DELETE_MASK = 0x10000 | 0x40


def split_events(blob: str) -> list[str]:
    parts = re.findall(r"<Event\b.*?</Event>", blob or "", flags=re.DOTALL)
    return parts


def parse_event_xml(xml_text: str) -> dict | None:
    try:
        root = ElementTree.fromstring(xml_text)
    except ElementTree.ParseError:
        return None
    system = _child(root, "System")
    if system is None:
        return None
    event_id = _int(_text(_child(system, "EventID")))
    if event_id not in WATCHED_IDS:
        return None
    data = _event_data(root)
    computer = _short_host(_text(_child(system, "Computer")))
    record_id = _int(_text(_child(system, "EventRecordID")))
    channel = _text(_child(system, "Channel")) or "Security"
    created = _child(system, "TimeCreated")
    stamp = created.get("SystemTime") if created is not None else ""
    event_time = _parse_time(stamp)
    if event_time is None or record_id <= 0:
        return None
    access_mask = _mask(data.get("AccessMask") or data.get("AccessList") or "")
    object_name = data.get("ObjectName") or data.get("RelativeTargetName") or ""
    relative = data.get("RelativeTargetName") or ""
    share = data.get("ShareName") or data.get("ShareLocalPath") or ""
    operation = classify(event_id, access_mask)
    return {
        "event_id": event_id,
        "record_id": record_id,
        "channel": channel,
        "computer": computer,
        "event_time": event_time,
        "subject_username": data.get("SubjectUserName") or "",
        "subject_domain": data.get("SubjectDomainName") or "",
        "subject_sid": data.get("SubjectUserSid") or "",
        "object_name": object_name,
        "object_key": path_key(relative or object_name),
        "share_name": share,
        "relative_target": relative,
        "access_mask": access_mask,
        "handle_id": (data.get("HandleId") or "").lower(),
        "process_name": data.get("ProcessName") or "",
        "process_id": data.get("ProcessId") or data.get("ProcessID") or "",
        "source_ip": _ip(data.get("IpAddress") or data.get("SourceAddress") or ""),
        "operation": operation,
        "raw_xml": xml_text,
    }


def classify(event_id: int, access_mask: int) -> str:
    if event_id == 1102:
        return "log_cleared"
    if event_id == 4660:
        return "delete"
    if access_mask & DELETE_MASK:
        return "delete"
    if access_mask & WRITE_MASK:
        return "write"
    if access_mask & READ_MASK:
        return "read"
    return "other"


def path_key(value: str) -> str:
    text = (value or "").strip().replace("/", "\\")
    text = text.replace("\\??\\", "\\")
    while "\\\\" in text[2:]:
        text = text[:2] + text[2:].replace("\\\\", "\\")
    return text.rstrip("\\").casefold()


def share_relative(unc_path: str) -> tuple[str, str, str]:
    """Return server, share, and the path under the share."""
    text = (unc_path or "").strip().replace("/", "\\")
    parts = [part for part in text.split("\\") if part]
    if len(parts) < 2:
        return "", "", path_key(text)
    server = parts[0].casefold()
    share = parts[1]
    rest = "\\".join(parts[2:])
    return server, share, path_key(rest)


def _event_data(root: ElementTree.Element) -> dict[str, str]:
    found: dict[str, str] = {}
    for node in root.iter():
        if _local(node.tag) != "Data":
            continue
        name = node.get("Name")
        if name:
            found[name] = (node.text or "").strip()
    return found


def _child(node: ElementTree.Element | None, name: str) -> ElementTree.Element | None:
    if node is None:
        return None
    for child in list(node):
        if _local(child.tag) == name:
            return child
    return None


def _text(node: ElementTree.Element | None) -> str:
    if node is None or node.text is None:
        return ""
    return node.text.strip()


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _int(value: str) -> int:
    try:
        return int(value)
    except ValueError:
        return 0


def _mask(value: str) -> int:
    text = (value or "").strip().lower()
    if not text:
        return 0
    try:
        return int(text, 16) if text.startswith("0x") else int(text)
    except ValueError:
        match = re.search(r"0x[0-9a-f]+", text)
        if match:
            return int(match.group(0), 16)
        return 0


def _parse_time(value: str) -> datetime | None:
    text = (value or "").strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _short_host(value: str) -> str:
    host = (value or "").strip().split(".")[0]
    return host


def _ip(value: str) -> str:
    text = (value or "").strip()
    if text in {"", "-", "::1", "127.0.0.1"}:
        return ""
    return text
