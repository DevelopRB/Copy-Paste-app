from datetime import timedelta

from app.core.timeutil import utcnow
from app.database.session import SessionLocal
from app.models.nas import NasEvent, NasLocation, NasNode
from app.services import nas_queue
from app.services.nas_drain import drain_queue
from app.services.nas_health import health_snapshot, record_heartbeat
from app.services.nas_scanner import scan_location, settle_pending
from app.services.nas_service import acquire_lock
from tests.test_nas import _share, _types


def test_queued_event_survives_a_database_write_failure(tmp_path, monkeypatch):
    root = tmp_path / "Data"
    root.mkdir()
    with SessionLocal() as db:
        location = _share(db, root, stable=0)
        scan_location(db, location)
        event_id = "queued-event-1"
        nas_queue.enqueue(
            {
                "id": event_id,
                "event_key": event_id,
                "nas_id": location.id,
                "node_id": None,
                "nas_name": location.name,
                "event_type": "FILE_ADDED",
                "file_name": "queued.pdf",
                "extension": "pdf",
                "relative_path": "queued.pdf",
                "full_path": str(root / "queued.pdf"),
                "previous_path": None,
                "is_directory": False,
                "file_size": 6,
                "sha256": None,
                "previous_sha256": None,
                "detected_at": utcnow().isoformat(),
                "last_observed_at": None,
                "copy_completed_at": None,
                "server_received_at": utcnow().isoformat(),
                "event_source": "RECONCILIATION",
                "monitoring_reliable": False,
                "verification_status": "reconstructed",
                "host_name": "monitor",
                "host_user": "monitor",
                "notes": "Noticed by a later scan. This is not a verified historical arrival time.",
            }
        )

        def fail_commit():
            raise RuntimeError("database unavailable")

        monkeypatch.setattr(db, "commit", fail_commit)
        drain_queue(db)
        assert nas_queue.pending_count() == 1
        assert db.query(NasEvent).filter(NasEvent.id == event_id).count() == 0

    monkeypatch.undo()
    with SessionLocal() as db:
        written = drain_queue(db)
        assert written == 1
        assert nas_queue.pending_count() == 0
        row = db.query(NasEvent).filter(NasEvent.id == event_id).one()
        assert row.event_source == "RECONCILIATION"
        assert drain_queue(db) == 0
        assert db.query(NasEvent).filter(NasEvent.id == event_id).count() == 1


def test_duplicate_queue_drain_does_not_insert_twice(tmp_path):
    root = tmp_path / "Data"
    root.mkdir()
    with SessionLocal() as db:
        location = _share(db, root, stable=0)
        scan_location(db, location)
        (root / "once.pdf").write_bytes(b"once")
        started = utcnow()
        scan_location(db, location, now=started + timedelta(seconds=2))
        settle_pending(db, location, now=started + timedelta(seconds=3))
        event = db.query(NasEvent).filter(NasEvent.event_type == "FILE_ADDED").one()
        nas_queue.enqueue(
            {
                "id": event.id,
                "event_key": event.event_key or event.id,
                "nas_id": event.nas_id,
                "node_id": event.node_id,
                "nas_name": event.nas_name,
                "event_type": event.event_type,
                "file_name": event.file_name,
                "extension": event.extension,
                "relative_path": event.relative_path,
                "full_path": event.full_path,
                "previous_path": event.previous_path,
                "is_directory": event.is_directory,
                "file_size": event.file_size,
                "sha256": event.sha256,
                "previous_sha256": event.previous_sha256,
                "detected_at": event.detected_at.isoformat(),
                "last_observed_at": None,
                "copy_completed_at": event.copy_completed_at.isoformat() if event.copy_completed_at else None,
                "server_received_at": event.server_received_at.isoformat(),
                "event_source": event.event_source,
                "monitoring_reliable": event.monitoring_reliable,
                "verification_status": event.verification_status,
                "host_name": event.host_name,
                "host_user": event.host_user,
                "notes": event.notes,
            }
        )
        drain_queue(db)
        assert db.query(NasEvent).filter(NasEvent.event_type == "FILE_ADDED").count() == 1
        assert nas_queue.pending_count() == 0


def test_unreachable_share_does_not_delete_and_reconnect_is_reconstructed(tmp_path):
    root = tmp_path / "Data"
    root.mkdir()
    (root / "keep.pdf").write_bytes(b"keep")
    with SessionLocal() as db:
        location = _share(db, root, stable=0)
        scan_location(db, location)
        root.rename(tmp_path / "Data-offline")
        scan_location(db, location, now=utcnow() + timedelta(seconds=5))
        db.refresh(location)
        assert location.status == "disconnected"
        kept = db.query(NasNode).filter_by(nas_id=location.id, name="keep.pdf").one()
        assert kept.status == "present"
        assert "FILE_DELETED" not in _types(db, location)
        (tmp_path / "Data-offline").rename(root)
        (root / "after.pdf").write_bytes(b"after")
        location.scan_requested = True
        db.commit()
        started = utcnow()
        scan_location(db, location, now=started)
        settle_pending(db, location, now=started + timedelta(seconds=2))
        db.refresh(location)
        assert location.status == "connected"
        added = db.query(NasEvent).filter(NasEvent.file_name == "after.pdf", NasEvent.event_type == "FILE_ADDED").one()
        assert added.event_source == "RECONCILIATION"
        assert added.detected_at == started or added.detected_at >= started - timedelta(seconds=1)


def test_second_monitor_lock_is_rejected(tmp_path):
    assert acquire_lock(tmp_path) is True
    assert acquire_lock(tmp_path) is False


def test_health_endpoint_reports_monitor_fields(client, admin_headers):
    with SessionLocal() as db:
        record_heartbeat(db, mode="scan", detail="test heartbeat", db_write=True, reconciled=True)
        snapshot = health_snapshot(db)
    assert snapshot["service_status"] == "running"
    assert snapshot["monitoring_mode"] in {"scan", "live+scan"}
    response = client.get("/api/nas/health", headers=admin_headers)
    assert response.status_code == 200, response.text
    body = response.json()
    for key in (
        "service_status",
        "last_heartbeat_at",
        "last_db_write_at",
        "pending_queue_count",
        "connected",
        "disconnected",
        "monitoring_mode",
        "last_reconciliation_at",
        "locations",
    ):
        assert key in body
