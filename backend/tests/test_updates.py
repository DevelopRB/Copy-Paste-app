from app.services.updates import is_newer, parse_version


def test_version_compare():
    assert parse_version("v1.2.0") == (1, 2, 0)
    assert is_newer("1.0.1", "1.0.0")
    assert is_newer("1.1.0", "1.0.9")
    assert not is_newer("1.0.0", "1.0.0")
    assert not is_newer("1.0.0", "1.0.1")


def test_update_status_requires_login(client):
    assert client.get("/api/updates").status_code == 401


def test_update_status_reports_current_version(client, admin_headers, monkeypatch):
    monkeypatch.setattr(
        "app.api.updates.check_for_update",
        lambda: {
            "current_version": "1.0.0",
            "latest_version": "1.0.0",
            "update_available": False,
            "download_url": "",
            "release_url": "https://github.com/DevelopRB/Copy-Paste-app/releases",
            "notes": "",
            "packaged": False,
            "error": "",
        },
    )
    response = client.get("/api/updates", headers=admin_headers)
    assert response.status_code == 200
    assert response.json()["current_version"] == "1.0.0"
    assert response.json()["update_available"] is False
