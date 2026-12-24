import os
import shutil
from datetime import timedelta
from io import BytesIO

from openpyxl import load_workbook

from app.core.paths import path_key
from app.core.timeutil import utcnow
from app.database.session import SessionLocal
from app.models.nas import NasAccessIssue, NasEvent, NasLocation, NasNode, NasScanCheckpoint
from app.services.nas_scanner import WalkPaused, confirm_arrivals, confirm_missing, observe_live, scan_location, settle_pending
from app.services.nas_worker import _defer_recheck, _due, _scan_order


def _share(db, root, name="FP2026", stable=1.0):
    root.mkdir(parents=True, exist_ok=True)
    location = NasLocation(
        name=name,
        unc_path=str(root),
        path_key=path_key(str(root)),
        enabled=True,
        stable_seconds=stable,
        scan_interval_seconds=30,
        status="pending",
    )
    db.add(location)
    db.commit()
    db.refresh(location)
    return location


def _types(db, location):
    rows = db.query(NasEvent).filter(NasEvent.nas_id == location.id).all()
    return [row.event_type for row in rows]


def test_baseline_does_not_record_existing_nested_files(tmp_path):
    root = tmp_path / "Data"
    nested = root / "Books" / "Fiction"
    nested.mkdir(parents=True)
    (nested / "Book1.pdf").write_bytes(b"one")
    (root / "Books" / "NonFiction").mkdir()
    (root / "Books" / "NonFiction" / "Book2.psd").write_bytes(b"two")
    (root / "Production" / "Jackets").mkdir(parents=True)
    (root / "Production" / "Jackets" / "9789354401234.pdf").write_bytes(b"isbn")
    with SessionLocal() as db:
        location = _share(db, root)
        scan_location(db, location)
        db.refresh(location)
        assert location.baseline_completed is True
        assert location.status == "connected"
        assert location.file_count == 3
        assert location.folder_count == 5
        assert "FILE_ADDED" not in _types(db, location)
        scan_location(db, location, now=utcnow() + timedelta(seconds=5))
        assert "FILE_ADDED" not in _types(db, location)


def test_new_folder_and_file_are_discovered_without_extra_config(tmp_path):
    root = tmp_path / "Data"
    (root / "Books").mkdir(parents=True)
    with SessionLocal() as db:
        location = _share(db, root, stable=1)
        started = utcnow()
        scan_location(db, location, now=started)
        target = root / "Books" / "Fiction"
        target.mkdir()
        (target / "Book3.xlsx").write_bytes(b"sheet")
        scan_location(db, location, now=started + timedelta(seconds=10))
        assert "FILE_ADDED" not in _types(db, location)
        assert "FOLDER_CREATED" in _types(db, location)
        settle_pending(db, location, now=started + timedelta(seconds=12))
        added = db.query(NasEvent).filter(NasEvent.nas_id == location.id, NasEvent.event_type == "FILE_ADDED").one()
        assert added.extension == "xlsx"
        assert added.event_source == "RECONCILIATION"
        assert added.verification_status == "reconstructed"
        assert added.monitoring_reliable is False
        assert "not a verified" in added.notes.lower()
        assert added.sha256
        assert added.copy_completed_at is not None
        assert added.detected_at < added.copy_completed_at


def test_modify_replace_delete_keep_history_and_hash(tmp_path):
    root = tmp_path / "Data"
    root.mkdir()
    with SessionLocal() as db:
        location = _share(db, root, stable=1)
        started = utcnow()
        scan_location(db, location, now=started)
        file_path = root / "Cover.psd"
        file_path.write_bytes(b"version-1")
        scan_location(db, location, now=started + timedelta(seconds=5))
        settle_pending(db, location, now=started + timedelta(seconds=7))
        added = db.query(NasEvent).filter_by(nas_id=location.id, event_type="FILE_ADDED").one()
        first_hash = added.sha256
        file_path.write_bytes(b"version-2-changed")
        scan_location(db, location, now=started + timedelta(seconds=20))
        settle_pending(db, location, now=started + timedelta(seconds=22))
        modified = db.query(NasEvent).filter_by(nas_id=location.id, event_type="FILE_MODIFIED").one()
        assert modified.previous_sha256 == first_hash
        assert modified.sha256 != first_hash
        db.refresh(added)
        assert added.sha256 == first_hash
        file_path.unlink()
        scan_location(db, location, now=started + timedelta(seconds=40))
        file_path.write_bytes(b"replacement")
        scan_location(db, location, now=started + timedelta(seconds=48))
        settle_pending(db, location, now=started + timedelta(seconds=50))
        assert db.query(NasEvent).filter_by(nas_id=location.id, event_type="FILE_REPLACED").count() == 1
        file_path.unlink()
        scan_location(db, location, now=started + timedelta(seconds=60))
        deleted = (
            db.query(NasEvent)
            .filter_by(nas_id=location.id, event_type="FILE_DELETED")
            .order_by(NasEvent.detected_at.desc())
            .first()
        )
        assert deleted.verification_status == "reconstructed"
        assert "not observed" in deleted.notes.lower()
        history = db.query(NasEvent).filter(NasEvent.node_id == added.node_id).count()
        assert history >= 4


def test_rename_move_and_folder_delete(tmp_path):
    root = tmp_path / "Data"
    books = root / "Books"
    books.mkdir(parents=True)
    source = books / "Book1.pdf"
    source.write_bytes(b"same-bytes")
    with SessionLocal() as db:
        location = _share(db, root, stable=1)
        started = utcnow()
        scan_location(db, location, now=started)
        renamed = books / "Book2.pdf"
        os.replace(source, renamed)
        scan_location(db, location, now=started + timedelta(seconds=5))
        assert "FILE_RENAMED" in _types(db, location)
        assert "FILE_DELETED" not in _types(db, location)
        moved_dir = root / "Archive"
        moved_dir.mkdir()
        os.replace(renamed, moved_dir / "Book2.pdf")
        scan_location(db, location, now=started + timedelta(seconds=15))
        assert "FILE_MOVED" in _types(db, location)
        os.replace(moved_dir / "Book2.pdf", books / "Book2.pdf")
        scan_location(db, location, now=started + timedelta(seconds=25))
        shutil_tree = root / "TempBox"
        shutil_tree.mkdir()
        (shutil_tree / "note.txt").write_bytes(b"n")
        scan_location(db, location, now=started + timedelta(seconds=30))
        settle_pending(db, location, now=started + timedelta(seconds=32))
        shutil.rmtree(shutil_tree)
        scan_location(db, location, now=started + timedelta(seconds=40))
        kinds = set(_types(db, location))
        assert "FOLDER_DELETED" in kinds
        assert "FILE_DELETED" in kinds


def test_disconnect_does_not_invent_deletes_and_reconnect_is_reconstructed(tmp_path):
    root = tmp_path / "Data"
    root.mkdir()
    (root / "Book1.pdf").write_bytes(b"stay")
    parked = tmp_path / "offline"
    with SessionLocal() as db:
        location = _share(db, root)
        started = utcnow()
        scan_location(db, location, now=started)
        os.rename(root, parked)
        scan_location(db, location, now=started + timedelta(seconds=30))
        db.refresh(location)
        assert location.status == "disconnected"
        assert location.disconnected_at is not None
        assert "FILE_DELETED" not in _types(db, location)
        node = db.query(NasNode).filter_by(nas_id=location.id, name="Book1.pdf").one()
        assert node.status == "present"
        os.rename(parked, root)
        (root / "Book1.pdf").unlink()
        observed = started + timedelta(minutes=10)
        scan_location(db, location, now=observed)
        db.refresh(location)
        assert location.status == "connected"
        assert location.reconnected_at is not None
        deleted = db.query(NasEvent).filter_by(nas_id=location.id, event_type="FILE_DELETED").one()
        assert deleted.detected_at == observed
        assert deleted.verification_status == "reconstructed"
        assert deleted.monitoring_reliable is False
        assert "NAS_RECONNECTED" in _types(db, location)


def test_bulk_copy_does_not_block_on_a_growing_file(tmp_path):
    root = tmp_path / "Data"
    folder = root / "Incoming"
    folder.mkdir(parents=True)
    with SessionLocal() as db:
        location = _share(db, root, stable=1)
        started = utcnow()
        scan_location(db, location, now=started)
        for index in range(12):
            (folder / f"job-{index}.pdf").write_bytes(b"small")
        big = folder / "large.bin"
        big.write_bytes(b"a" * 1000)
        scan_location(db, location, now=started + timedelta(seconds=3))
        big.write_bytes(b"a" * 8000)
        settle_pending(db, location, now=started + timedelta(seconds=5))
        added = db.query(NasEvent).filter_by(nas_id=location.id, event_type="FILE_ADDED").all()
        names = {row.file_name for row in added}
        assert len(names) == 12
        assert "large.bin" not in names
        settle_pending(db, location, now=started + timedelta(seconds=5))
        settle_pending(db, location, now=started + timedelta(seconds=8))
        finished = db.query(NasEvent).filter_by(nas_id=location.id, file_name="large.bin").one()
        assert finished.sha256
        assert finished.file_size == 8000
        assert finished.detected_at < finished.copy_completed_at
        again = db.query(NasEvent).filter_by(nas_id=location.id, event_type="FILE_ADDED").count()
        settle_pending(db, location, now=started + timedelta(seconds=30))
        scan_location(db, location, now=started + timedelta(seconds=40))
        assert db.query(NasEvent).filter_by(nas_id=location.id, event_type="FILE_ADDED").count() == again


def test_unreadable_folder_is_not_treated_as_deleted(tmp_path):
    root = tmp_path / "Data"
    locked = root / "locked"
    locked.mkdir(parents=True)
    (locked / "secret.pdf").write_bytes(b"keep")
    (root / "open").mkdir()
    (root / "open" / "seen.txt").write_bytes(b"ok")
    with SessionLocal() as db:
        location = _share(db, root)
        scan_location(db, location, now=utcnow())

        def guarded_walk(path, topdown=True, onerror=None):
            denied = str(locked)
            if onerror:
                onerror(PermissionError(13, "Access is denied", denied))
            yield str(root), ["open"], []
            yield str(root / "open"), [], ["seen.txt"]

        scan_location(db, location, now=utcnow() + timedelta(seconds=5), walk=guarded_walk)
        secret = db.query(NasNode).filter_by(nas_id=location.id, name="secret.pdf").one()
        assert secret.status == "present"
        assert "FILE_DELETED" not in _types(db, location)


def test_live_notification_is_not_duplicated_by_the_scan(tmp_path):
    root = tmp_path / "Data"
    root.mkdir()
    with SessionLocal() as db:
        location = _share(db, root, stable=1)
        started = utcnow()
        scan_location(db, location, now=started)
        path = root / "live.pdf"
        path.write_bytes(b"arrived")
        observe_live(db, location, str(path), "created", now=started + timedelta(seconds=2))
        settle_pending(db, location, now=started + timedelta(seconds=4))
        rows = db.query(NasEvent).filter_by(nas_id=location.id, event_type="FILE_ADDED").all()
        assert len(rows) == 1
        assert rows[0].event_source == "LIVE_MONITOR"
        assert rows[0].verification_status == "observed"
        assert rows[0].monitoring_reliable is True
        scan_location(db, location, now=started + timedelta(seconds=10))
        settle_pending(db, location, now=started + timedelta(seconds=12))
        assert db.query(NasEvent).filter_by(nas_id=location.id, event_type="FILE_ADDED").count() == 1


def test_presence_check_records_a_delete_without_waiting_for_the_next_scan(tmp_path):
    root = tmp_path / "Data"
    root.mkdir()
    target = root / "new test status.xlsx"
    target.write_bytes(b"paste")
    (root / "keep.pdf").write_bytes(b"stay")
    with SessionLocal() as db:
        location = _share(db, root, stable=0)
        scan_location(db, location)
        db.refresh(location)
        before = location.file_count
        target.unlink()
        confirm_missing(db, location)
        db.refresh(location)
        deleted = db.query(NasEvent).filter_by(nas_id=location.id, event_type="FILE_DELETED").one()
        assert deleted.file_name == "new test status.xlsx"
        assert deleted.verification_status == "reconstructed"
        assert location.file_count == before - 1
        kept = db.query(NasNode).filter_by(nas_id=location.id, name="keep.pdf").one()
        assert kept.status == "present"


def test_arrival_check_records_a_new_file_without_waiting_for_the_next_scan(tmp_path):
    root = tmp_path / "Data"
    root.mkdir()
    (root / "keep.pdf").write_bytes(b"stay")
    with SessionLocal() as db:
        location = _share(db, root, stable=0)
        scan_location(db, location)
        added = root / "Test ISBNs.xlsx"
        added.write_bytes(b"isbn-list")
        confirm_arrivals(db, location)
        settle_pending(db, location)
        row = db.query(NasEvent).filter_by(nas_id=location.id, event_type="FILE_ADDED", file_name="Test ISBNs.xlsx").one()
        assert row.relative_path == "Test ISBNs.xlsx"
        db.refresh(location)
        assert location.file_count == 2


def test_disconnected_share_is_not_retried_until_scan_is_requested():
    now = utcnow()
    location = NasLocation(
        status="disconnected",
        baseline_completed=True,
        last_scan_at=now - timedelta(hours=2),
        scan_interval_seconds=300,
        scan_requested=False,
    )
    assert _due(location, now + timedelta(hours=1), now) is False
    location.scan_requested = True
    assert _due(location, now, now) is True


def test_failed_scan_clears_the_scan_request(tmp_path):
    root = tmp_path / "gone"
    root.mkdir()
    with SessionLocal() as db:
        location = _share(db, root)
        root.rmdir()
        location.scan_requested = True
        db.commit()
        scan_location(db, location)
        db.refresh(location)
        assert location.status == "disconnected"
        assert location.scan_requested is False
        scan_location(db, location)
        assert db.query(NasEvent).filter_by(nas_id=location.id, event_type="NAS_DISCONNECTED").count() == 1


def test_presence_check_does_not_delete_when_the_share_is_gone(tmp_path):
    root = tmp_path / "Data"
    root.mkdir()
    (root / "Book1.pdf").write_bytes(b"stay")
    parked = tmp_path / "offline"
    with SessionLocal() as db:
        location = _share(db, root, stable=0)
        scan_location(db, location)
        os.rename(root, parked)
        confirm_missing(db, location)
        node = db.query(NasNode).filter_by(nas_id=location.id, name="Book1.pdf").one()
        assert node.status == "present"
        assert "FILE_DELETED" not in _types(db, location)


def test_locations_are_independent_and_temp_files_are_ignored(tmp_path):
    first = tmp_path / "one"
    second = tmp_path / "two"
    (first).mkdir()
    (second).mkdir()
    with SessionLocal() as db:
        left = _share(db, first, name="ADMIN2-PC", stable=0)
        right = _share(db, second, name="BACKUP3", stable=0)
        started = utcnow()
        scan_location(db, left, now=started)
        scan_location(db, right, now=started)
        (first / "only-here.pdf").write_bytes(b"a")
        (first / "copy.tmp").write_bytes(b"temp")
        (second / "other.docx").write_bytes(b"b")
        scan_location(db, left, now=started + timedelta(seconds=2))
        scan_location(db, right, now=started + timedelta(seconds=2))
        left_names = {row.file_name for row in db.query(NasEvent).filter_by(nas_id=left.id)}
        right_names = {row.file_name for row in db.query(NasEvent).filter_by(nas_id=right.id)}
        assert "only-here.pdf" in left_names
        assert "copy.tmp" not in left_names
        assert left_names.isdisjoint(right_names)
        assert "other.docx" in right_names


def test_share_login_uses_the_server_account_without_storing_it(monkeypatch):
    from app.core.config import settings
    from app.services import nas_credentials

    calls: list[tuple[str, str]] = []

    def fake_add(remote: str, username: str, password: str) -> int:
        calls.append((remote, username))
        assert password == "secret"
        return 0

    monkeypatch.setattr(settings, "nas_username", "view")
    monkeypatch.setattr(settings, "nas_password", "secret")
    monkeypatch.setattr(nas_credentials, "_add_connection", fake_add)
    assert nas_credentials.share_root(r"\\FP2026\Data\Books\Fiction") == r"\\FP2026\Data"
    assert nas_credentials.share_root(r"\\publishing\gph\GyanKalpazGennextOwn\Gyan Publishing House_97881212") == r"\\publishing\gph"
    assert nas_credentials.share_root(r"\\fp10\97893328") == r"\\fp10\97893328"
    assert nas_credentials.share_root(r"\\wdmycloudex4100\fp\44440000") == r"\\wdmycloudex4100\fp"
    assert nas_credentials.share_root(r"C:\Printer folder") == ""
    assert nas_credentials.ensure_connected(r"\\FP2026\Data\Books") == ""
    assert calls == [(r"\\FP2026\Data", "view")]
    assert nas_credentials.ensure_connected(r"C:\Printer folder") == ""
    assert len(calls) == 1


def test_api_permissions_explorer_and_excel(client, admin_headers, operator_headers, tmp_path):
    root = tmp_path / "share"
    root.mkdir()
    for index in range(30):
        (root / f"file-{index:02d}.pdf").write_bytes(b"x")
    (root / "Books").mkdir()
    denied = client.post(
        "/api/nas",
        headers=operator_headers,
        json={"name": "FP2026", "unc_path": str(root), "scan_interval_seconds": 30, "stable_seconds": 0},
    )
    assert denied.status_code == 403
    created = client.post(
        "/api/nas",
        headers=admin_headers,
        json={"name": "FP2026", "unc_path": str(root), "scan_interval_seconds": 30, "stable_seconds": 0},
    )
    assert created.status_code == 200, created.text
    nas_id = created.json()["id"]
    scanned = client.post(f"/api/nas/{nas_id}/scan", headers=admin_headers)
    assert scanned.status_code == 200, scanned.text
    assert scanned.json()["status"] == "queued"
    with SessionLocal() as db:
        location = db.get(NasLocation, nas_id)
        scan_location(db, location)
    listing = client.get("/api/nas", headers=admin_headers).json()
    assert listing[0]["file_count"] == 30
    assert listing[0]["folder_count"] == 1
    page = client.get(f"/api/nas/{nas_id}/children?page=1&page_size=10", headers=admin_headers)
    assert page.status_code == 200, page.text
    body = page.json()
    assert body["total"] == 31
    assert len(body["items"]) == 10
    (root / "Books" / "added.pdf").write_bytes(b"new-file")
    again = client.post(f"/api/nas/{nas_id}/scan", headers=admin_headers)
    assert again.status_code == 200
    with SessionLocal() as db:
        location = db.get(NasLocation, nas_id)
        scan_location(db, location)
        settle_pending(db, location)
    exported = client.get("/api/nas/reports/export?format=xlsx&report_type=activity&tz_offset_minutes=-330", headers=operator_headers)
    assert exported.status_code == 200
    workbook = load_workbook(BytesIO(exported.content))
    assert workbook.sheetnames == ["Complete Activity", "Added Files", "Deleted Files", "Modified Files", "NAS Summary", "Date Summary"]
    added_sheet = workbook["Added Files"]
    assert added_sheet["A1"].value == "NAS Name"
    assert any(added_sheet.cell(row=row, column=2).value == "added.pdf" for row in range(2, added_sheet.max_row + 1))
    activity = client.get("/api/nas/events?search=added.pdf&extension=pdf", headers=admin_headers).json()
    assert activity["total"] == 1
    assert activity["items"][0]["verification_status"] == "reconstructed"
    node_id = activity["items"][0]["node_id"]
    history = client.get(f"/api/nas/nodes/{node_id}", headers=admin_headers).json()
    assert history["nas_name"] == "FP2026"
    assert history["timeline"]
    assert history["timeline"][0]["reconstructed"] is True
    access = client.get("/api/nas/access", headers=admin_headers)
    assert access.status_code == 200
    assert access.json()["configured"] is False
    removed = client.delete(f"/api/nas/{nas_id}", headers=admin_headers)
    assert removed.status_code == 204
    assert client.get("/api/nas", headers=admin_headers).json() == []


def test_shutdown_resumes_from_the_last_finished_folder(tmp_path, monkeypatch):
    root = tmp_path / "Data"
    for name in ("a", "b", "c"):
        folder = root / name
        folder.mkdir(parents=True)
        (folder / "book.pdf").write_bytes(name.encode())

    def walk(path, topdown=True, onerror=None):
        seen = 0
        for item in os.walk(path, topdown=topdown, onerror=onerror):
            seen += 1
            yield item
            if seen == 3:
                raise WalkPaused()

    with SessionLocal() as db:
        location = _share(db, root)
        scan_location(db, location, walk=walk)
        db.refresh(location)
        assert location.baseline_completed is False
        assert location.status == "scanning"
        saved = db.query(NasScanCheckpoint).filter_by(nas_id=location.id).one()
        finished_file = path_key(os.path.join(saved.path_key, "book.pdf"))
        stated: list[str] = []
        real_stat = os.stat

        def tracking(target, *args, **kwargs):
            stated.append(target)
            return real_stat(target, *args, **kwargs)

        monkeypatch.setattr("app.services.nas_scanner.os.stat", tracking)
        scan_location(db, location)
        db.refresh(location)
        assert location.baseline_completed is True
        assert location.status == "connected"
        assert location.file_count == 3
        assert location.folder_count == 3
        assert db.query(NasScanCheckpoint).filter_by(nas_id=location.id).count() == 0
        stated_keys = {path_key(str(item)) for item in stated}
        remaining = {path_key(str(root / name / "book.pdf")) for name in ("a", "b", "c")} - {finished_file}
        assert finished_file not in stated_keys
        assert remaining <= stated_keys


def test_restart_continues_a_scan_that_was_saved_without_checkpoints(tmp_path, monkeypatch):
    root = tmp_path / "Data"
    for name in ("a", "b", "c"):
        folder = root / name
        folder.mkdir(parents=True)
        (folder / "book.pdf").write_bytes(name.encode())
    with SessionLocal() as db:
        location = _share(db, root)
        scan_location(db, location)
        db.refresh(location)
        generation = location.scan_generation + 1
        for relative in ("a", os.path.join("a", "book.pdf")):
            node = db.query(NasNode).filter_by(nas_id=location.id, path_key=path_key(str(root / relative))).one()
            node.generation = generation
        location.status = "scanning"
        db.commit()
        stated: list[str] = []
        real_stat = os.stat

        def tracking(target, *args, **kwargs):
            stated.append(target)
            return real_stat(target, *args, **kwargs)

        monkeypatch.setattr("app.services.nas_scanner.os.stat", tracking)
        scan_location(db, location)
        db.refresh(location)
        assert location.status == "connected"
        assert location.file_count == 3
        stated_keys = {path_key(str(item)) for item in stated}
        assert path_key(str(root / "a" / "book.pdf")) not in stated_keys
        assert path_key(str(root / "b" / "book.pdf")) in stated_keys
        assert path_key(str(root / "c" / "book.pdf")) in stated_keys


def test_permission_error_is_logged_and_does_not_stop_another_nas(tmp_path):
    locked = tmp_path / "LockedShare"
    open_share = tmp_path / "OpenShare"
    locked.mkdir()
    (locked / "visible.pdf").write_bytes(b"ok")
    open_share.mkdir()
    (open_share / "other.pdf").write_bytes(b"ok")

    def walk(path, topdown=True, onerror=None):
        if onerror and str(path) == str(locked):
            err = PermissionError(13, "Access is denied", str(locked / "Private"))
            err.filename = str(locked / "Private")
            onerror(err)
        yield from os.walk(path, topdown=topdown, onerror=onerror)

    with SessionLocal() as db:
        first = _share(db, locked, name="Locked")
        second = _share(db, open_share, name="Open")
        scan_location(db, first, walk=walk)
        scan_location(db, second, walk=walk)
        db.refresh(first)
        db.refresh(second)
        issue = db.query(NasAccessIssue).filter_by(nas_id=first.id).one()
        assert issue.kind == "permission"
        assert issue.full_path.endswith("Private")
        assert "permission errors" in first.last_error
        assert db.query(NasAccessIssue).filter_by(nas_id=second.id).count() == 0
        assert second.status == "connected"
        assert second.file_count == 1
        assert "FILE_ADDED" not in _types(db, first)


def test_a_new_nas_is_scanned_before_a_finished_share_is_rechecked():
    done = NasLocation(name="Gyan 97881212", baseline_completed=True, status="scanning", enabled=True)
    fresh = NasLocation(name="Gyan 978936208", baseline_completed=False, status="pending", enabled=True)
    ordered = _scan_order([done, fresh])
    assert ordered[0] is fresh
    assert _defer_recheck(done, True) is True
    assert _defer_recheck(fresh, True) is False


def test_unreachable_nas_is_left_alone_until_scan_is_requested():
    now = utcnow()
    parked = NasLocation(
        status="disconnected",
        baseline_completed=False,
        last_scan_at=now - timedelta(hours=2),
        scan_interval_seconds=300,
        scan_requested=False,
    )
    assert _due(parked, now, now - timedelta(hours=1)) is False
    parked.scan_requested = True
    assert _due(parked, now, now) is True
    ready = NasLocation(status="disconnected", baseline_completed=True, last_scan_at=now - timedelta(hours=2), scan_interval_seconds=300, scan_requested=False)
    assert _due(ready, now, now - timedelta(hours=1)) is False


def test_incomplete_scan_does_not_mark_the_inventory_deleted(tmp_path):
    root = tmp_path / "Data"
    root.mkdir()
    for index in range(120):
        (root / f"file-{index}.pdf").write_bytes(b"x")
    with SessionLocal() as db:
        location = _share(db, root)
        scan_location(db, location)

        def empty_walk(path, topdown=True, onerror=None):
            yield str(path), [], []

        scan_location(db, location, now=utcnow() + timedelta(minutes=5), walk=empty_walk)
        db.refresh(location)
        assert "FILE_DELETED" not in _types(db, location)
        assert "incomplete" in location.last_error.lower()
        assert location.file_count == 120


def test_opening_the_app_does_not_restart_a_finished_share():
    now = utcnow()
    finished = NasLocation(
        status="connected",
        last_scan_at=now - timedelta(hours=12),
        scan_interval_seconds=300,
        scan_requested=False,
    )
    assert _due(finished, now, now) is False
    assert _due(finished, now + timedelta(seconds=301), now) is True
    interrupted = NasLocation(
        status="scanning",
        last_scan_at=now - timedelta(hours=12),
        scan_interval_seconds=300,
        scan_requested=False,
    )
    assert _due(interrupted, now, now) is True
