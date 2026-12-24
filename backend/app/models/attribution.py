from datetime import datetime

from sqlalchemy import Boolean, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.timeutil import utcnow
from app.database.base import Base
from app.database.types import UTCDateTime
from app.models.entities import new_id


class AuditServer(Base):
    """One Windows file server whose Security events can be collected."""

    __tablename__ = "audit_servers"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(160), unique=True, index=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    last_success_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    last_attempt_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    last_record_id: Mapped[int] = mapped_column(Integer, default=0)
    last_error: Mapped[str] = mapped_column(Text, default="")
    gap_detected: Mapped[bool] = mapped_column(Boolean, default=False)
    log_cleared_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)


class AuditCheckpoint(Base):
    """Last ingested EventRecordID for one collection channel."""

    __tablename__ = "audit_checkpoints"
    __table_args__ = (UniqueConstraint("channel", "source", name="uq_audit_checkpoint"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    channel: Mapped[str] = mapped_column(String(80))
    source: Mapped[str] = mapped_column(String(160), default="")
    last_record_id: Mapped[int] = mapped_column(Integer, default=0)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class WindowsAuditEvent(Base):
    """One collected Security event. The original XML is kept with the parsed fields."""

    __tablename__ = "windows_audit_events"
    __table_args__ = (
        UniqueConstraint("computer", "channel", "record_id", name="uq_windows_audit_record"),
        Index("ix_windows_audit_time", "computer", "event_time"),
        Index("ix_windows_audit_path", "object_key"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    event_id: Mapped[int] = mapped_column(Integer, index=True)
    record_id: Mapped[int] = mapped_column(Integer)
    channel: Mapped[str] = mapped_column(String(80), default="Security")
    computer: Mapped[str] = mapped_column(String(160), default="", index=True)
    event_time: Mapped[datetime] = mapped_column(UTCDateTime)
    subject_username: Mapped[str] = mapped_column(String(200), default="")
    subject_domain: Mapped[str] = mapped_column(String(200), default="")
    subject_sid: Mapped[str] = mapped_column(String(200), default="", index=True)
    object_name: Mapped[str] = mapped_column(Text, default="")
    object_key: Mapped[str] = mapped_column(String(1000), default="")
    share_name: Mapped[str] = mapped_column(String(300), default="")
    relative_target: Mapped[str] = mapped_column(Text, default="")
    access_mask: Mapped[int] = mapped_column(Integer, default=0)
    handle_id: Mapped[str] = mapped_column(String(80), default="", index=True)
    process_name: Mapped[str] = mapped_column(Text, default="")
    process_id: Mapped[str] = mapped_column(String(40), default="")
    source_ip: Mapped[str] = mapped_column(String(80), default="")
    operation: Mapped[str] = mapped_column(String(32), default="other", index=True)
    raw_xml: Mapped[str] = mapped_column(Text, default="")
    ingested_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class Employee(Base):
    """A person mapped to a Windows identity. SID is the stable key."""

    __tablename__ = "employees"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    employee_name: Mapped[str] = mapped_column(String(160))
    windows_username: Mapped[str] = mapped_column(String(200), default="", index=True)
    domain: Mapped[str] = mapped_column(String(200), default="")
    sid: Mapped[str] = mapped_column(String(200), unique=True, index=True)
    department: Mapped[str] = mapped_column(String(160), default="")
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)


class EventAttribution(Base):
    """Server-side attribution for one NAS event. The NAS event row is not rewritten."""

    __tablename__ = "event_attributions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    nas_event_id: Mapped[str] = mapped_column(ForeignKey("nas_events.id"), unique=True, index=True)
    status: Mapped[str] = mapped_column(String(32), default="PENDING_AUDIT", index=True)
    employee_id: Mapped[str | None] = mapped_column(ForeignKey("employees.id"), nullable=True)
    employee_name: Mapped[str] = mapped_column(String(160), default="")
    windows_username: Mapped[str] = mapped_column(String(200), default="")
    domain: Mapped[str] = mapped_column(String(200), default="")
    sid: Mapped[str] = mapped_column(String(200), default="")
    source_computer: Mapped[str] = mapped_column(String(200), default="")
    source_ip: Mapped[str] = mapped_column(String(80), default="")
    nas_server: Mapped[str] = mapped_column(String(160), default="")
    monitoring_computer: Mapped[str] = mapped_column(String(200), default="")
    monitoring_user: Mapped[str] = mapped_column(String(200), default="")
    audit_event_ids: Mapped[str] = mapped_column(Text, default="")
    audit_time: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    notes: Mapped[str] = mapped_column(Text, default="")
    correlated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
