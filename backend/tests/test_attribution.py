from datetime import timedelta

from app.core.timeutil import utcnow
from app.database.session import SessionLocal
from app.models.attribution import AuditServer, EventAttribution, WindowsAuditEvent
from app.models.nas import NasEvent, NasLocation
from app.services.attribution import correlate_pending
from app.services.audit_collector import ingest_xml_records
from app.services.audit_parse import classify, parse_event_xml


def _xml(event_id: int, record_id: int, **fields: str) -> str:
    data = "".join(f'<Data Name="{key}">{value}</Data>' for key, value in fields.items())
    stamp = fields.get("stamp", "2026-12-24T11:00:00.0000000Z")
    computer = fields.get("computer", "publishing")
    return f"""<Event>
      <System>
        <EventID>{event_id}</EventID>
        <TimeCreated SystemTime="{stamp}" />
        <EventRecordID>{record_id}</EventRecordID>
        <Channel>Security</Channel>
        <Computer>{computer}</Computer>
      </System>
      <EventData>{data}</EventData>
    </Event>"""


def test_read_mask_is_not_a_modification():
    assert classify(4663, 0x1) == "read"
    assert classify(4663, 0x2) == "write"
    assert classify(4663, 0x10000) == "delete"
    assert classify(4660, 0) == "delete"


def test_parse_keeps_subject_path_and_raw_xml():
    xml = _xml(
        4663,
        15,
        SubjectUserName="asha",
        SubjectDomainName="OFFICE",
        SubjectUserSid="S-1-5-21-1-2-3-1001",
        ObjectName=r"D:\Shares\GPHNEW\Book\file.pdf",
        AccessMask="0x2",
        HandleId="0xabc",
        ProcessName=r"C:\Windows\explorer.exe",
    )
    parsed = parse_event_xml(xml)
    assert parsed is not None
    assert parsed["subject_username"] == "asha"
    assert parsed["subject_sid"].endswith("1001")
    assert parsed["operation"] == "write"
    assert parsed["handle_id"] == "0xabc"
    assert "explorer.exe" in parsed["process_name"]
    assert parsed["raw_xml"] == xml


def test_duplicate_audit_records_are_not_stored_twice():
    xml = _xml(5145, 21, SubjectUserName="asha", SubjectUserSid="S-1-5-21-9", ShareName=r"\\*\GPHNEW", RelativeTargetName=r"Book\file.pdf", AccessMask="0x2", IpAddress="192.168.2.40")
    with SessionLocal() as db:
        db.add(AuditServer(name="publishing", enabled=True))
        db.commit()
        first = ingest_xml_records(db, [xml], channel="Security")
        second = ingest_xml_records(db, [xml], channel="Security")
        db.commit()
        assert first == 1
        assert second == 0
        assert db.query(WindowsAuditEvent).count() == 1
        row = db.query(WindowsAuditEvent).one()
        assert row.source_ip == "192.168.2.40"
        assert row.raw_xml


def _nas_event(db, *, event_type="FILE_ADDED", host_user="abhis"):
    location = NasLocation(
        name="Gyan Publishing House_978936780",
        unc_path=r"\\publishing\GPHNEW\Gyan Publishing House_978936780",
        path_key="loc-1",
        status="connected",
        baseline_completed=True,
    )
    db.add(location)
    db.flush()
    event = NasEvent(
        nas_id=location.id,
        nas_name=location.name,
        event_type=event_type,
        file_name="file.pdf",
        relative_path=r"Gyan Publishing House_978936780\file.pdf",
        full_path=r"\\publishing\GPHNEW\Gyan Publishing House_978936780\file.pdf",
        detected_at=utcnow(),
        server_received_at=utcnow(),
        event_source="RECONCILIATION",
        host_name="Asus_Tuf",
        host_user=host_user,
    )
    db.add(event)
    db.commit()
    return event


def test_one_matching_sid_is_verified_and_monitor_user_is_not_used():
    with SessionLocal() as db:
        event = _nas_event(db)
        server = AuditServer(name="publishing", enabled=True, last_success_at=utcnow())
        db.add(server)
        db.add(
            WindowsAuditEvent(
                event_id=5145,
                record_id=3,
                channel="Security",
                computer="publishing",
                event_time=event.detected_at - timedelta(seconds=20),
                subject_username="asha",
                subject_domain="OFFICE",
                subject_sid="S-1-5-21-1-2-3-1001",
                object_name=r"Gyan Publishing House_978936780\file.pdf",
                object_key=r"gyan publishing house_978936780\file.pdf",
                share_name=r"\\*\GPHNEW",
                relative_target=r"Gyan Publishing House_978936780\file.pdf",
                access_mask=0x2,
                operation="write",
                source_ip="192.168.2.40",
                raw_xml="<Event />",
            )
        )
        db.commit()
        correlate_pending(db)
        row = db.query(EventAttribution).filter_by(nas_event_id=event.id).one()
        assert row.status == "VERIFIED"
        assert row.windows_username == "asha"
        assert row.source_ip == "192.168.2.40"
        assert row.monitoring_user == "abhis"
        assert row.windows_username != row.monitoring_user
        assert row.nas_server == "publishing"


def test_two_users_are_ambiguous():
    with SessionLocal() as db:
        event = _nas_event(db)
        db.add(AuditServer(name="publishing", enabled=True, last_success_at=utcnow()))
        for index, name in enumerate(("asha", "ravi"), start=1):
            db.add(
                WindowsAuditEvent(
                    event_id=4663,
                    record_id=index,
                    channel="Security",
                    computer="publishing",
                    event_time=event.detected_at - timedelta(seconds=10),
                    subject_username=name,
                    subject_domain="OFFICE",
                    subject_sid=f"S-1-5-21-1-2-3-100{index}",
                    object_name=r"D:\GPHNEW\Gyan Publishing House_978936780\file.pdf",
                    object_key=r"d:\gphnew\gyan publishing house_978936780\file.pdf",
                    access_mask=0x2,
                    operation="write",
                    raw_xml="<Event />",
                )
            )
        db.commit()
        correlate_pending(db)
        row = db.query(EventAttribution).filter_by(nas_event_id=event.id).one()
        assert row.status == "AMBIGUOUS"
        assert row.windows_username == ""
        assert row.employee_name == ""


def test_missing_collection_stays_pending():
    with SessionLocal() as db:
        event = _nas_event(db)
        db.add(AuditServer(name="publishing", enabled=True, last_success_at=None))
        db.commit()
        correlate_pending(db)
        row = db.query(EventAttribution).filter_by(nas_event_id=event.id).one()
        assert row.status == "PENDING_AUDIT"
        assert row.windows_username == ""
