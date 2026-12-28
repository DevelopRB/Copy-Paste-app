"""Collect Windows Security audit events. The dashboard never opens the Security log."""

from __future__ import annotations

import logging
import os
import subprocess
from pathlib import Path

from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.timeutil import utcnow
from app.models.attribution import AuditCheckpoint, AuditServer, WindowsAuditEvent
from app.services.audit_parse import parse_event_xml, split_events

logger = logging.getLogger("filetrack.audit")


def configured_servers() -> list[str]:
    return [item.strip() for item in settings.audit_servers.split(",") if item.strip()]


def ensure_servers(db: Session) -> None:
    wanted = {name.casefold(): name for name in configured_servers()}
    rows = {row.name.casefold(): row for row in db.query(AuditServer).all()}
    for key, name in wanted.items():
        row = rows.get(key)
        if row is None:
            db.add(AuditServer(name=name, enabled=True))
        else:
            row.enabled = True
    for key, row in rows.items():
        if key not in wanted:
            row.enabled = False
    db.commit()


def collect_once(db: Session) -> int:
    """Ingest new forwarded events and any XML dropped for offline collection."""
    ensure_servers(db)
    stored = _ingest_drop_dir(db)
    stored += _ingest_channel(db)
    db.commit()
    return stored


def ingest_xml_records(db: Session, records: list[str], *, channel: str) -> int:
    stored = 0
    allowed = {name.casefold() for name in configured_servers()}
    servers = {row.name.casefold(): row for row in db.query(AuditServer).all()}
    for xml_text in records:
        parsed = parse_event_xml(xml_text)
        if parsed is None:
            continue
        computer_key = parsed["computer"].casefold()
        if parsed["event_id"] != 1102 and allowed and computer_key not in allowed:
            continue
        exists = (
            db.query(WindowsAuditEvent)
            .filter(
                WindowsAuditEvent.computer == parsed["computer"],
                WindowsAuditEvent.channel == parsed["channel"],
                WindowsAuditEvent.record_id == parsed["record_id"],
            )
            .one_or_none()
        )
        if exists is not None:
            continue
        db.add(WindowsAuditEvent(channel=parsed["channel"] or channel, **{k: v for k, v in parsed.items() if k != "channel"}))
        db.flush()
        stored += 1
        server = servers.get(computer_key)
        if server is not None:
            if parsed["record_id"] > server.last_record_id + 1 and server.last_record_id:
                server.gap_detected = True
            server.last_record_id = max(server.last_record_id, parsed["record_id"])
            if parsed["event_id"] == 1102:
                server.log_cleared_at = parsed["event_time"]
                server.gap_detected = True
    return stored


def _ingest_channel(db: Session) -> int:
    channel = settings.audit_channel or "ForwardedEvents"
    checkpoint = _checkpoint(db, channel, "local")
    now = utcnow()
    servers = db.query(AuditServer).filter(AuditServer.enabled.is_(True)).all()
    for server in servers:
        server.last_attempt_at = now
    try:
        blob = _read_channel(channel, checkpoint.last_record_id)
    except Exception as exc:
        message = str(exc)[:400]
        for server in servers:
            server.last_error = message
        logger.info("Audit collection from %s failed: %s", channel, message)
        return 0
    records = split_events(blob)
    stored = ingest_xml_records(db, records, channel=channel)
    highest = checkpoint.last_record_id
    for xml_text in records:
        parsed = parse_event_xml(xml_text)
        if parsed and parsed["record_id"] > highest:
            highest = parsed["record_id"]
    checkpoint.last_record_id = highest
    checkpoint.updated_at = now
    if highest == 0 and stored == 0:
        for server in servers:
            server.last_success_at = None
            server.last_error = "No forwarded Security events have arrived from this server yet."
        return 0
    for server in servers:
        server.last_success_at = now
        server.last_error = ""
    return stored


def _ingest_drop_dir(db: Session) -> int:
    folder = (settings.audit_drop_dir or "").strip()
    if not folder:
        return 0
    root = Path(folder)
    if not root.is_dir():
        return 0
    stored = 0
    for path in sorted(root.glob("*.xml")):
        try:
            blob = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        stored += ingest_xml_records(db, split_events(blob) or [blob], channel="drop")
        done = path.with_suffix(".xml.done")
        try:
            path.replace(done)
        except OSError:
            pass
    return stored


def _checkpoint(db: Session, channel: str, source: str) -> AuditCheckpoint:
    row = (
        db.query(AuditCheckpoint)
        .filter(AuditCheckpoint.channel == channel, AuditCheckpoint.source == source)
        .one_or_none()
    )
    if row is None:
        row = AuditCheckpoint(channel=channel, source=source, last_record_id=0)
        db.add(row)
        db.flush()
    return row


def _read_channel(channel: str, after_record_id: int) -> str:
    query = "*[System[(EventID=4660 or EventID=4663 or EventID=5145 or EventID=1102)"
    if after_record_id:
        query += f" and EventRecordID>{after_record_id}"
    query += "]]"
    completed = subprocess.run(
        ["wevtutil", "qe", channel, f"/q:{query}", "/f:xml", "/c:200", "/rd:true"],
        capture_output=True,
        text=True,
        timeout=40,
        check=False,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
    )
    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout or "wevtutil failed").strip()
        raise RuntimeError(detail[:400])
    return completed.stdout or ""
