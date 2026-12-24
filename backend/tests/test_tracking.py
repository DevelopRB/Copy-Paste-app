from datetime import datetime, timedelta, timezone
from uuid import uuid4

from fastapi.testclient import TestClient
from openpyxl import load_workbook
from io import BytesIO

PRINTER = "Printer 1"
FOLDER = r"C:\Users\Rahul\Desktop\Printer 1"
FILE_PATH = r"C:\Users\Rahul\Desktop\Printer 1\9789354401234.pdf"
HASH_A = "a" * 64
HASH_B = "b" * 64


def register_agent(client: TestClient, computer: str = "Rahul-PC", user: str = "Rahul") -> dict:
    response = client.post(
        "/api/agents/register",
        json={
            "computer_name": computer,
            "windows_username": user,
            "version": "1.0.0",
            "ip_address": "10.0.0.21",
            "folders": [
                {"path": FOLDER, "printer_name": PRINTER, "recursive": False, "enabled": True},
            ],
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


def event_payload(**overrides) -> dict:
    detected = datetime(2026, 11, 6, 5, 0, 15, tzinfo=timezone.utc)
    completed = detected + timedelta(seconds=27)
    body = {
        "event_id": str(uuid4()),
        "event_type": "FILE_ADDED",
        "file_name": "9789354401234.pdf",
        "file_path": FILE_PATH,
        "printer_name": PRINTER,
        "folder_path": FOLDER,
        "file_size": 2048000,
        "file_type": "pdf",
        "sha256": HASH_A,
        "detected_at": detected.isoformat(),
        "copy_completed_at": completed.isoformat(),
        "timestamp_source": "live",
        "monitoring_reliable": True,
        "status_after": "available",
    }
    body.update(overrides)
    return body


def post_events(client: TestClient, token: str, events: list[dict]):
    response = client.post("/api/events/bulk", json={"events": events}, headers={"X-Agent-Token": token})
    assert response.status_code == 200, response.text
    return response.json()


def test_login_and_roles(client: TestClient, admin_headers, operator_headers):
    denied = client.post("/api/printers", json={"name": "Secret", "description": ""}, headers=operator_headers)
    assert denied.status_code == 403
    created = client.post("/api/printers", json={"name": "Press A", "description": "Main"}, headers=admin_headers)
    assert created.status_code == 201
    assert created.json()["name"] == "Press A"


def test_file_lifecycle_keeps_independent_history(client: TestClient, admin_headers):
    agent = register_agent(client)
    token = agent["agent_token"]
    detected = datetime(2026, 11, 6, 5, 0, 15, tzinfo=timezone.utc)
    added = event_payload()
    modified = event_payload(
        event_type="FILE_MODIFIED",
        sha256=HASH_B,
        previous_sha256=HASH_A,
        detected_at=(detected + timedelta(minutes=45)).isoformat(),
        copy_completed_at=(detected + timedelta(minutes=45, seconds=4)).isoformat(),
        file_size=2100000,
    )
    deleted = event_payload(
        event_type="FILE_DELETED",
        sha256=HASH_B,
        detected_at=(detected + timedelta(hours=2)).isoformat(),
        copy_completed_at=(detected + timedelta(hours=2)).isoformat(),
        status_after="deleted",
        file_size=2100000,
    )
    result = post_events(client, token, [added, modified, deleted])
    assert result["accepted"] == [added["event_id"], modified["event_id"], deleted["event_id"]]
    assert result["duplicates"] == []

    again = post_events(client, token, [added, modified])
    assert again["accepted"] == []
    assert set(again["duplicates"]) == {added["event_id"], modified["event_id"]}

    listed = client.get("/api/events", headers=admin_headers, params={"search": "9789354401234"})
    assert listed.status_code == 200
    body = listed.json()
    assert body["total"] == 3
    file_id = body["items"][0]["file_id"]

    by_hash = client.get("/api/events", headers=admin_headers, params={"search": HASH_A})
    assert by_hash.json()["total"] == 1
    assert by_hash.json()["items"][0]["sha256"] == HASH_A

    history = client.get(f"/api/files/{file_id}/history", headers=admin_headers)
    assert history.status_code == 200
    timeline = history.json()["timeline"]
    labels = [item["label"] for item in timeline]
    assert labels == [
        "File detected",
        "File copy completed",
        "Modification detected",
        "Modification completed",
        "File deleted",
    ]
    assert history.json()["file"]["status"] == "deleted"
    assert history.json()["file"]["sha256"] == HASH_B
    stored_hashes = {item["sha256"] for item in timeline}
    assert HASH_A in stored_hashes
    assert HASH_B in stored_hashes

    gone = client.delete(f"/api/events/{added['event_id']}", headers=admin_headers)
    assert gone.status_code == 405


def test_replacement_and_readd_do_not_erase_events(client: TestClient, admin_headers):
    agent = register_agent(client)
    token = agent["agent_token"]
    base = datetime(2026, 11, 6, 6, 0, 0, tzinfo=timezone.utc)
    first = event_payload(detected_at=base.isoformat(), copy_completed_at=base.isoformat(), sha256=HASH_A)
    removed = event_payload(
        event_type="FILE_DELETED",
        detected_at=(base + timedelta(minutes=10)).isoformat(),
        copy_completed_at=(base + timedelta(minutes=10)).isoformat(),
        status_after="deleted",
        sha256=HASH_A,
    )
    replaced = event_payload(
        event_type="FILE_REPLACED",
        detected_at=(base + timedelta(minutes=11)).isoformat(),
        copy_completed_at=(base + timedelta(minutes=11, seconds=20)).isoformat(),
        sha256=HASH_B,
        previous_sha256=HASH_A,
        file_size=3000000,
        status_after="available",
    )
    post_events(client, token, [first, removed, replaced])
    page = client.get("/api/events", headers=admin_headers, params={"search": "9789354401234", "sort": "detected_at_asc"})
    assert [item["event_type"] for item in page.json()["items"]] == ["FILE_ADDED", "FILE_DELETED", "FILE_REPLACED"]
    assert page.json()["items"][0]["sha256"] == HASH_A
    assert page.json()["items"][2]["sha256"] == HASH_B


def test_filters_sort_and_reconciliation_marker(client: TestClient, admin_headers):
    agent = register_agent(client)
    token = agent["agent_token"]
    early = event_payload(
        file_name="early.pdf",
        file_path=FOLDER + r"\early.pdf",
        detected_at="2026-11-01T00:00:00+00:00",
        copy_completed_at="2026-11-01T00:00:02+00:00",
        file_size=100,
    )
    late = event_payload(
        file_name="late.pdf",
        file_path=FOLDER + r"\late.pdf",
        detected_at="2026-11-06T00:00:00+00:00",
        copy_completed_at="2026-11-06T00:00:02+00:00",
        file_size=9000,
        timestamp_source="reconciliation",
        monitoring_reliable=True,
    )
    post_events(client, token, [early, late])
    ranged = client.get(
        "/api/events",
        headers=admin_headers,
        params={"date_from": "2026-11-05T00:00:00+00:00", "date_to": "2026-11-07T00:00:00+00:00"},
    )
    assert ranged.json()["total"] == 1
    assert ranged.json()["items"][0]["record_class"] == "reconciled"
    assert ranged.json()["items"][0]["monitoring_reliable"] is False

    largest = client.get("/api/events", headers=admin_headers, params={"sort": "size_desc"})
    assert largest.json()["items"][0]["file_name"] == "late.pdf"

    named = client.get("/api/events", headers=admin_headers, params={"sort": "name_asc"})
    assert [item["file_name"] for item in named.json()["items"]] == ["early.pdf", "late.pdf"]


def test_move_keeps_one_file_and_two_agents_stay_separate(client: TestClient, admin_headers):
    first = register_agent(client, "Rahul-PC", "Rahul")
    second = register_agent(client, "Neha-PC", "Neha")
    added = event_payload()
    post_events(client, first["agent_token"], [added])
    file_id = client.get("/api/events", headers=admin_headers).json()["items"][0]["file_id"]
    moved = event_payload(
        event_type="FILE_MOVED",
        file_path=r"C:\Users\Rahul\Desktop\Printer 1\Archive\9789354401234.pdf",
        previous_path=FILE_PATH,
        folder_path=r"C:\Users\Rahul\Desktop\Printer 1\Archive",
        detected_at="2026-11-06T07:00:00+00:00",
        copy_completed_at="2026-11-06T07:00:00+00:00",
    )
    post_events(client, first["agent_token"], [moved])
    history = client.get(f"/api/files/{file_id}/history", headers=admin_headers).json()
    assert history["file"]["current_path"].endswith("9789354401234.pdf")
    assert "Archive" in history["file"]["current_path"]
    assert [item["label"] for item in history["timeline"]] == [
        "File detected",
        "File copy completed",
        "File moved",
    ]

    other = event_payload(
        file_name="other.pdf",
        file_path=r"C:\Users\Neha\Desktop\Printer 2\other.pdf",
        folder_path=r"C:\Users\Neha\Desktop\Printer 2",
        printer_name="Printer 2",
    )
    post_events(client, second["agent_token"], [other])
    rahul = client.get("/api/events", headers=admin_headers, params={"employee": "Rahul"})
    neha = client.get("/api/events", headers=admin_headers, params={"computer": "Neha-PC"})
    assert rahul.json()["total"] == 2
    assert neha.json()["total"] == 1
    assert neha.json()["items"][0]["employee_username"] == "Neha"


def test_excel_and_csv_export(client: TestClient, admin_headers):
    agent = register_agent(client)
    post_events(
        client,
        agent["agent_token"],
        [
            event_payload(),
            event_payload(
                event_type="FILE_DELETED",
                detected_at="2026-11-06T08:00:00+00:00",
                copy_completed_at="2026-11-06T08:00:00+00:00",
                status_after="deleted",
            ),
        ],
    )
    workbook = client.get(
        "/api/reports/export",
        headers=admin_headers,
        params={"format": "xlsx", "report_type": "activity", "tz_offset_minutes": -330},
    )
    assert workbook.status_code == 200
    book = load_workbook(BytesIO(workbook.content))
    assert book.sheetnames == ["File Activity", "Summary", "Printer-wise Breakdown"]
    header = [cell.value for cell in next(book["File Activity"].iter_rows(max_row=1))]
    assert "SHA-256" in header
    assert "Detection Time" in header
    assert "Copy Completion Time" in header
    # 05:00:15 UTC is 10:30:15 in IST (offset -330 from JS getTimezoneOffset).
    times = [row[7] for row in book["File Activity"].iter_rows(min_row=2, values_only=True)]
    assert "10:30:15" in times

    deleted = client.get(
        "/api/reports/export",
        headers=admin_headers,
        params={"format": "csv", "report_type": "deleted"},
    )
    assert deleted.status_code == 200
    text = deleted.text
    assert "FILE_DELETED" in text
    assert "FILE_ADDED" not in text.splitlines()[1]


def test_dashboard_counts_and_heartbeat(client: TestClient, admin_headers):
    agent = register_agent(client)
    post_events(client, agent["agent_token"], [event_payload()])
    beat = client.post(
        "/api/agents/heartbeat",
        headers={"X-Agent-Token": agent["agent_token"]},
        json={"version": "1.0.0", "queue_depth": 0, "monitored_folder_count": 1, "folders": []},
    )
    assert beat.status_code == 200
    summary = client.get(
        "/api/dashboard/summary",
        headers=admin_headers,
        params={"date_from": "2026-11-06T00:00:00+00:00", "date_to": "2026-11-07T00:00:00+00:00"},
    )
    assert summary.status_code == 200
    assert summary.json()["files_added"] == 1
    assert summary.json()["active_agents"] == 1
    assert summary.json()["monitored_folders"] >= 1
    agents = client.get("/api/agents", headers=admin_headers)
    assert agents.json()[0]["connection_status"] == "online"
    assert agents.json()[0]["windows_username"] == "Rahul"


def test_monitoring_gap_and_operator_export(client: TestClient, operator_headers):
    agent = register_agent(client)
    gap = event_payload(
        event_type="MONITORING_GAP",
        file_name="",
        file_path="",
        folder_path="",
        printer_name="",
        sha256=None,
        file_size=None,
        file_type=None,
        detected_at="2026-11-06T04:00:00+00:00",
        copy_completed_at=None,
        notes="Agent was stopped",
        timestamp_source="reconciliation",
        monitoring_reliable=False,
    )
    post_events(client, agent["agent_token"], [gap])
    listed = client.get("/api/events", headers=operator_headers, params={"activity": "MONITORING_GAP"})
    assert listed.json()["total"] == 1
    assert listed.json()["items"][0]["notes"] == "Agent was stopped"
    exported = client.get("/api/reports/export", headers=operator_headers, params={"format": "csv"})
    assert exported.status_code == 200
    audit = client.get("/api/audit", headers=operator_headers)
    assert audit.status_code == 403
