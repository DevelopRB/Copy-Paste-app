from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

from core.paths import app_home, path_key


@dataclass
class FolderConfig:
    path: str
    printer_name: str
    recursive: bool = False
    enabled: bool = True


@dataclass
class AgentConfig:
    server_url: str = "http://127.0.0.1:8000"
    agent_id: str = ""
    agent_token: str = ""
    stable_seconds: float = 2.0
    poll_interval_seconds: float = 0.4
    sync_interval_seconds: float = 5.0
    heartbeat_interval_seconds: float = 30.0
    start_with_windows: bool = False
    folders: list[FolderConfig] = field(default_factory=list)

    @property
    def path(self) -> Path:
        return app_home() / "config.json"

    def save(self) -> None:
        payload = asdict(self)
        self.path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    @classmethod
    def load(cls) -> "AgentConfig":
        path = app_home() / "config.json"
        if not path.exists():
            config = cls()
            config.save()
            return config
        raw = json.loads(path.read_text(encoding="utf-8"))
        folders = [FolderConfig(**item) for item in raw.get("folders", [])]
        raw["folders"] = folders
        known = {item.name for item in cls.__dataclass_fields__.values()}
        return cls(**{key: value for key, value in raw.items() if key in known})

    def upsert_folder(self, folder: FolderConfig) -> None:
        key = path_key(folder.path)
        for index, existing in enumerate(self.folders):
            if path_key(existing.path) == key:
                self.folders[index] = folder
                return
        self.folders.append(folder)

    def remove_folder(self, folder_path: str) -> None:
        key = path_key(folder_path)
        self.folders = [folder for folder in self.folders if path_key(folder.path) != key]
