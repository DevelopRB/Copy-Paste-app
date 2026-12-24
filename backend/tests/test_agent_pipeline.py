import hashlib

from config.store import FolderConfig
from database.local_db import LocalStore
from monitoring.engine import MonitorEngine


def test_agent_event_is_searchable_history(tmp_path, client, admin_headers):
    folder = tmp_path / "Printer 1"
    folder.mkdir()
    store = LocalStore(tmp_path / "agent.db")
    engine = MonitorEngine(store, stable_seconds=0.3)
    engine.set_folders([FolderConfig(str(folder), "Printer 1", recursive=False, enabled=True)])
    target = folder / "9789354401234.pdf"
    payload_bytes = b"%PDF-1.4\n" + (b"print-job-" * 50_000)
    with target.open("wb") as handle:
        handle.write(payload_bytes[:1000])
        handle.flush()
        engine.on_created(str(target))
        engine.poll()
        assert store.count_pending() == 0
        handle.write(payload_bytes[1000:])
        handle.flush()
        engine.on_modified(str(target))
    deadline_polls = 0
    while store.count_pending() == 0 and deadline_polls < 20:
        engine.poll()
        deadline_polls += 1
        if store.count_pending() == 0:
            import time

            time.sleep(0.2)
    assert store.count_pending() == 1
    event = store.pending()[0]["payload"]
    assert event["file_size"] == len(payload_bytes)
    assert event["sha256"] == hashlib.sha256(payload_bytes).hexdigest()
    assert event["detected_at"] != event["copy_completed_at"]

    registered = client.post(
        "/api/agents/register",
        json={
            "computer_name": "Rahul-PC",
            "windows_username": "Rahul",
            "version": "1.0.0",
            "folders": [
                {"path": str(folder), "printer_name": "Printer 1", "recursive": False, "enabled": True}
            ],
        },
    )
    assert registered.status_code == 200, registered.text
    token = registered.json()["agent_token"]
    posted = client.post("/api/events/bulk", json={"events": [event]}, headers={"X-Agent-Token": token})
    assert posted.status_code == 200, posted.text
    assert posted.json()["accepted"] == [event["event_id"]]

    found = client.get("/api/events", headers=admin_headers, params={"search": "9789354401234"})
    assert found.json()["total"] == 1
    row = found.json()["items"][0]
    assert row["computer_name"] == "Rahul-PC"
    assert row["employee_username"] == "Rahul"
    assert row["printer_name"] == "Printer 1"
    assert row["record_class"] == "observed"
    history = client.get(f"/api/files/{row['file_id']}/history", headers=admin_headers)
    labels = [item["label"] for item in history.json()["timeline"]]
    assert labels == ["File detected", "File copy completed"]
    assert history.json()["file"]["sha256"] == event["sha256"]
