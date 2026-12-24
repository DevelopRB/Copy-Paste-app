from datetime import datetime

from pydantic import BaseModel, Field


class NasLocationIn(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    unc_path: str = Field(min_length=3, max_length=1000)
    enabled: bool = True
    scan_interval_seconds: int = Field(default=300, ge=15, le=86400)
    stable_seconds: float = Field(default=2, ge=0, le=3600)


class NasLocationUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    unc_path: str | None = Field(default=None, min_length=3, max_length=1000)
    enabled: bool | None = None
    scan_interval_seconds: int | None = Field(default=None, ge=15, le=86400)
    stable_seconds: float | None = Field(default=None, ge=0, le=3600)


class NasLocationOut(BaseModel):
    id: str
    name: str
    unc_path: str
    enabled: bool
    status: str
    scan_interval_seconds: int
    stable_seconds: float
    baseline_completed: bool
    notifications_active: bool = False
    folder_count: int
    file_count: int
    checked_folders: int = 0
    last_scan_at: datetime | None
    last_success_at: datetime | None
    disconnected_at: datetime | None
    reconnected_at: datetime | None
    last_error: str

    model_config = {"from_attributes": True}


class NasProbeIn(BaseModel):
    unc_path: str = Field(min_length=3, max_length=1000)


class NasProbeOut(BaseModel):
    reachable: bool
    message: str


class NasAccessOut(BaseModel):
    username: str
    configured: bool


class NasEventOut(BaseModel):
    id: str
    nas_id: str
    node_id: str | None
    nas_name: str
    event_type: str
    file_name: str
    extension: str
    relative_path: str
    full_path: str
    previous_path: str | None
    is_directory: bool
    file_size: int | None
    sha256: str | None
    previous_sha256: str | None
    detected_at: datetime
    copy_completed_at: datetime | None
    server_received_at: datetime
    event_source: str
    monitoring_reliable: bool
    verification_status: str
    host_name: str
    host_user: str
    notes: str

    model_config = {"from_attributes": True}


class NasEventPage(BaseModel):
    items: list[NasEventOut]
    total: int
    page: int
    page_size: int


class NasNodeOut(BaseModel):
    id: str
    nas_id: str
    parent_id: str | None
    name: str
    relative_path: str
    full_path: str
    is_directory: bool
    extension: str
    size: int | None
    status: str
    available: bool
    last_activity: str
    first_seen_at: datetime
    last_seen_at: datetime | None
    sha256: str | None

    model_config = {"from_attributes": True}


class NasNodePage(BaseModel):
    items: list[NasNodeOut]
    total: int
    page: int
    page_size: int


class NasTimelineItem(BaseModel):
    at: datetime
    text: str
    event_type: str
    event_source: str
    verification_status: str
    reconstructed: bool


class NasFileHistory(BaseModel):
    node: NasNodeOut
    nas_name: str
    ancestors: list[NasNodeOut]
    timeline: list[NasTimelineItem]
    events: list[NasEventOut]


class NasSummaryOut(BaseModel):
    locations: int
    connected: int
    disconnected: int
    scanning: int
    folders: int
    files: int
    files_added_today: int
    files_deleted_today: int
    permission_errors: int
    inaccessible_folders: int


class NasAccessIssueOut(BaseModel):
    id: str
    nas_id: str
    nas_name: str
    full_path: str
    kind: str
    message: str
    recorded_at: datetime

    model_config = {"from_attributes": True}
