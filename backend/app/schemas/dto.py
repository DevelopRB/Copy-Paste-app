from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from app.core.timeutil import ensure_utc

EventType = Literal[
    "FILE_ADDED",
    "FILE_MODIFIED",
    "FILE_DELETED",
    "FILE_REPLACED",
    "FILE_MOVED",
    "FILE_RENAMED",
    "MONITORING_GAP",
]
TimestampSource = Literal["live", "reconciliation"]
FileStatus = Literal["available", "deleted", "processing"]


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=80)
    password: str = Field(min_length=1, max_length=200)


class UserOut(BaseModel):
    id: str
    username: str
    full_name: str
    role: str
    is_active: bool
    must_change_password: bool

    model_config = {"from_attributes": True}


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


class UserCreate(BaseModel):
    username: str = Field(min_length=3, max_length=80)
    full_name: str = ""
    password: str = Field(min_length=8, max_length=200)
    role: Literal["admin", "operator"] = "operator"


class UserUpdate(BaseModel):
    full_name: str | None = None
    role: Literal["admin", "operator"] | None = None
    is_active: bool | None = None
    password: str | None = Field(default=None, min_length=8, max_length=200)


class PasswordChange(BaseModel):
    current_password: str
    new_password: str = Field(min_length=8, max_length=200)


class FolderSyncIn(BaseModel):
    path: str = Field(min_length=1, max_length=1024)
    printer_name: str = Field(min_length=1, max_length=160)
    recursive: bool = False
    enabled: bool = True
    available: bool | None = None


class AgentRegisterIn(BaseModel):
    computer_name: str = Field(min_length=1, max_length=120)
    windows_username: str = Field(min_length=1, max_length=120)
    version: str = Field(default="1.0.0", max_length=40)
    ip_address: str | None = None
    folders: list[FolderSyncIn] = []


class AgentRegisterOut(BaseModel):
    agent_id: str
    agent_token: str
    server_time: datetime


class HeartbeatIn(BaseModel):
    ip_address: str | None = None
    version: str = "1.0.0"
    queue_depth: int = 0
    monitored_folder_count: int = 0
    folders: list[FolderSyncIn] = []
    last_error: str | None = None


class FolderSyncOut(BaseModel):
    id: str
    path: str
    printer_name: str
    printer_id: str | None
    recursive: bool
    enabled: bool


class HeartbeatOut(BaseModel):
    server_time: datetime
    status: str
    folders: list[FolderSyncOut]
    remove_paths: list[str]


class AgentOut(BaseModel):
    id: str
    computer_name: str
    windows_username: str
    ip_address: str | None
    version: str
    last_heartbeat_at: datetime | None
    last_sync_at: datetime | None
    last_error: str | None
    queue_depth: int
    monitored_folder_count: int
    connection_status: str
    folder_count: int
    created_at: datetime

    model_config = {"from_attributes": True}


class EventIn(BaseModel):
    event_id: UUID
    event_type: EventType
    file_name: str = Field(default="", max_length=500)
    file_path: str = Field(default="", max_length=2048)
    previous_path: str | None = None
    previous_name: str | None = None
    printer_name: str = Field(default="", max_length=160)
    folder_path: str = Field(default="", max_length=2048)
    file_size: int | None = Field(default=None, ge=0)
    file_type: str | None = Field(default=None, max_length=40)
    sha256: str | None = None
    previous_sha256: str | None = None
    detected_at: datetime
    copy_completed_at: datetime | None = None
    timestamp_source: TimestampSource = "live"
    monitoring_reliable: bool = True
    status_after: FileStatus | None = None
    notes: str | None = Field(default=None, max_length=2000)

    @field_validator("detected_at", "copy_completed_at")
    @classmethod
    def _utc(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        return ensure_utc(value)

    @field_validator("sha256", "previous_sha256")
    @classmethod
    def _sha(cls, value: str | None) -> str | None:
        if value is None or value == "":
            return None
        text = value.strip().lower()
        if len(text) != 64 or any(ch not in "0123456789abcdef" for ch in text):
            raise ValueError("SHA-256 must be 64 hexadecimal characters")
        return text


class EventBatchIn(BaseModel):
    events: list[EventIn] = Field(min_length=1, max_length=200)


class EventBatchOut(BaseModel):
    accepted: list[str]
    duplicates: list[str]


class EventOut(BaseModel):
    id: str
    file_id: str | None
    agent_id: str | None
    event_type: str
    file_name: str
    file_path: str
    previous_path: str | None
    previous_name: str | None
    printer_name: str
    folder_path: str
    employee_username: str
    computer_name: str
    file_size: int | None
    file_type: str | None
    sha256: str | None
    previous_sha256: str | None
    detected_at: datetime
    copy_completed_at: datetime | None
    server_received_at: datetime
    timestamp_source: str
    monitoring_reliable: bool
    status_after: str
    notes: str | None
    upload_delay_seconds: float | None = None
    record_class: str

    model_config = {"from_attributes": True}


class PageOut(BaseModel):
    items: list[EventOut]
    total: int
    page: int
    page_size: int


class TimelineEntry(BaseModel):
    event_id: str
    label: str
    occurred_at: datetime
    event_type: str
    sha256: str | None
    file_size: int | None
    timestamp_source: str
    monitoring_reliable: bool
    record_class: str
    notes: str | None
    upload_delay_seconds: float | None


class FileOut(BaseModel):
    id: str
    file_name: str
    current_path: str
    printer_name: str
    folder_path: str
    employee_username: str
    computer_name: str
    file_size: int | None
    file_type: str | None
    sha256: str | None
    status: str
    first_detected_at: datetime | None
    last_event_at: datetime | None
    agent_id: str | None

    model_config = {"from_attributes": True}


class HistoryOut(BaseModel):
    file: FileOut
    timeline: list[TimelineEntry]


class PrinterIn(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    description: str = ""
    is_active: bool = True


class PrinterOut(BaseModel):
    id: str
    name: str
    description: str
    is_active: bool
    folder_count: int = 0
    created_at: datetime

    model_config = {"from_attributes": True}


class FolderIn(BaseModel):
    printer_id: str
    agent_id: str | None = None
    path: str = Field(min_length=1, max_length=1024)
    recursive: bool = False
    enabled: bool = True


class FolderUpdate(BaseModel):
    printer_id: str | None = None
    agent_id: str | None = None
    path: str | None = None
    recursive: bool | None = None
    enabled: bool | None = None


class FolderOut(BaseModel):
    id: str
    printer_id: str | None
    printer_name: str
    agent_id: str | None
    agent_computer: str
    agent_username: str
    path: str
    recursive: bool
    enabled: bool
    suppressed: bool
    path_available: bool | None
    connection_status: str

    model_config = {"from_attributes": True}


class SummaryOut(BaseModel):
    total_files: int
    files_added: int
    files_modified: int
    files_deleted: int
    active_agents: int
    monitored_folders: int
    range_start: datetime
    range_end: datetime


class ActivityPoint(BaseModel):
    date: str
    added: int
    modified: int
    deleted: int


class PrinterActivity(BaseModel):
    printer_name: str
    added: int
    modified: int
    deleted: int
    total: int


class AgentHealth(BaseModel):
    connected: int
    disconnected: int
    agents: list[AgentOut]


class DashboardActivity(BaseModel):
    series: list[ActivityPoint]
    printers: list[PrinterActivity]
    agents: AgentHealth


class FacetsOut(BaseModel):
    printers: list[str]
    employees: list[str]
    computers: list[str]
    file_types: list[str]
    activities: list[str]
    statuses: list[str]


class AuditOut(BaseModel):
    id: str
    username: str
    action: str
    entity_type: str
    entity_id: str
    details: dict
    created_at: datetime

    model_config = {"from_attributes": True}
