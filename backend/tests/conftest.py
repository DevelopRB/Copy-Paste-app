import os
import tempfile
from pathlib import Path

_root = Path(tempfile.mkdtemp(prefix="filetrack-test-"))
os.environ["DATABASE_URL"] = "sqlite:///" + (_root / "test.db").as_posix()
os.environ["JWT_SECRET"] = "test-secret"
os.environ["SEED_ON_STARTUP"] = "true"
os.environ["ENROLLMENT_KEY"] = ""
os.environ["NAS_WORKER_ENABLED"] = "false"
os.environ["AUDIT_COLLECTOR_ENABLED"] = "false"
os.environ["AUDIT_SERVERS"] = "publishing"
os.environ["NAS_USERNAME"] = ""
os.environ["NAS_PASSWORD"] = ""

import pytest
from fastapi.testclient import TestClient

from app.database.base import Base
from app.database.session import SessionLocal, engine
from app.services.seed import seed_if_empty


@pytest.fixture(autouse=True)
def reset_database():
    import app.models  # noqa: F401

    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    queue_file = _root / "nas_event_queue.db"
    if queue_file.exists():
        queue_file.unlink()
    with SessionLocal() as db:
        seed_if_empty(db)
    yield


@pytest.fixture
def client():
    from app.main import app

    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def admin_headers(client: TestClient) -> dict[str, str]:
    response = client.post("/api/auth/login", json={"username": "admin", "password": "ChangeMeNow!123"})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


@pytest.fixture
def operator_headers(client: TestClient) -> dict[str, str]:
    response = client.post("/api/auth/login", json={"username": "operator", "password": "ChangeMeNow!123"})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}
