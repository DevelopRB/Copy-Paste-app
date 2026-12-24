from datetime import datetime

from pydantic import BaseModel, Field


class EmployeeIn(BaseModel):
    employee_name: str = Field(min_length=1, max_length=160)
    windows_username: str = Field(default="", max_length=200)
    domain: str = Field(default="", max_length=200)
    sid: str = Field(min_length=3, max_length=200)
    department: str = Field(default="", max_length=160)
    active: bool = True


class EmployeeOut(EmployeeIn):
    id: str
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class AuditServerOut(BaseModel):
    id: str
    name: str
    enabled: bool
    last_success_at: datetime | None
    last_attempt_at: datetime | None
    last_record_id: int
    last_error: str
    gap_detected: bool
    log_cleared_at: datetime | None

    model_config = {"from_attributes": True}


class AttributedNasEvent(BaseModel):
    id: str
    nas_id: str
    node_id: str | None
    nas_name: str
    event_type: str
    file_name: str
    relative_path: str
    full_path: str
    file_size: int | None
    detected_at: datetime
    verification_status: str
    monitoring_computer: str
    monitoring_user: str
    nas_server: str
    employee_name: str
    windows_username: str
    domain: str
    sid: str
    source_computer: str
    source_ip: str
    attribution_status: str
    attribution_notes: str
    audit_time: datetime | None


class AttributedNasEventPage(BaseModel):
    items: list[AttributedNasEvent]
    total: int
    page: int
    page_size: int
