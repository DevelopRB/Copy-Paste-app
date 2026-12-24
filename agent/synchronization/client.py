from __future__ import annotations

import httpx


class SyncClient:
    def __init__(self, server_url: str, token: str = "", client: httpx.Client | None = None):
        self.server_url = server_url.rstrip("/")
        self.token = token
        self.client = client or httpx.Client(timeout=30.0)
        self._owns_client = client is None

    def close(self) -> None:
        if self._owns_client:
            self.client.close()

    def register(self, payload: dict, enrollment_key: str = "") -> dict:
        headers = {}
        if enrollment_key:
            headers["X-Enrollment-Key"] = enrollment_key
        response = self.client.post(f"{self.server_url}/api/agents/register", json=payload, headers=headers)
        response.raise_for_status()
        return response.json()

    def heartbeat(self, payload: dict) -> dict:
        response = self.client.post(
            f"{self.server_url}/api/agents/heartbeat",
            json=payload,
            headers=self._agent_headers(),
        )
        response.raise_for_status()
        return response.json()

    def send_events(self, events: list[dict]) -> dict:
        response = self.client.post(
            f"{self.server_url}/api/events/bulk",
            json={"events": events},
            headers=self._agent_headers(),
        )
        response.raise_for_status()
        return response.json()

    def _agent_headers(self) -> dict[str, str]:
        return {"X-Agent-Token": self.token}


class SyncWorker:
    def __init__(self, store, client: SyncClient):
        self.store = store
        self.client = client
        self.last_error = ""

    def sync_once(self) -> bool:
        batch = self.store.pending(50)
        if not batch:
            return True
        ids = [item["event_id"] for item in batch]
        try:
            result = self.client.send_events([item["payload"] for item in batch])
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 401:
                raise
            self.last_error = str(exc)
            self.store.mark_retry(ids, self.last_error)
            return False
        except Exception as exc:  # network, timeout, HTTP
            self.last_error = str(exc)
            self.store.mark_retry(ids, self.last_error)
            return False
        done = set(result.get("accepted", [])) | set(result.get("duplicates", []))
        self.store.mark_sent([event_id for event_id in ids if event_id in done])
        missed = [event_id for event_id in ids if event_id not in done]
        if missed:
            self.store.mark_retry(missed, "Server did not acknowledge the event")
            return False
        self.last_error = ""
        return True
