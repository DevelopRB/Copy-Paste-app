from datetime import datetime

from sqlalchemy import BigInteger, Boolean, Float, ForeignKey, Index, Integer, PrimaryKeyConstraint, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.timeutil import utcnow
from app.database.base import Base
from app.database.types import UTCDateTime
from app.models.entities import new_id


class NasLocation(Base):
    """A configured UNC share or other root the server monitors recursively."""

    __tablename__ = "nas_locations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(160))
    unc_path: Mapped[str] = mapped_column(Text)
    path_key: Mapped[str] = mapped_column(String(1000), unique=True, index=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    removed: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(32), default="pending")
    scan_interval_seconds: Mapped[int] = mapped_column(Integer, default=300)
    stable_seconds: Mapped[float] = mapped_column(Float, default=2.0)
    baseline_completed: Mapped[bool] = mapped_column(Boolean, default=False)
    notifications_active: Mapped[bool] = mapped_column(Boolean, default=False)
    scan_generation: Mapped[int] = mapped_column(Integer, default=0)
    scan_requested: Mapped[bool] = mapped_column(Boolean, default=False)
    folder_count: Mapped[int] = mapped_column(Integer, default=0)
    file_count: Mapped[int] = mapped_column(Integer, default=0)
    last_scan_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    last_success_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    disconnected_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    reconnected_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    last_error: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)


class NasNode(Base):
    """Last known file or folder inside a NAS location. Rows are kept after deletion."""

    __tablename__ = "nas_nodes"
    __table_args__ = (
        UniqueConstraint("nas_id", "path_key", name="uq_nas_node_path"),
        Index("ix_nas_nodes_parent", "nas_id", "parent_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    nas_id: Mapped[str] = mapped_column(ForeignKey("nas_locations.id"), index=True)
    parent_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    name: Mapped[str] = mapped_column(String(500))
    relative_path: Mapped[str] = mapped_column(Text, default="")
    full_path: Mapped[str] = mapped_column(Text)
    path_key: Mapped[str] = mapped_column(String(1000))
    is_directory: Mapped[bool] = mapped_column(Boolean, default=False)
    extension: Mapped[str] = mapped_column(String(32), default="")
    size: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    mtime: Mapped[float | None] = mapped_column(Float, nullable=True)
    sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="present")
    available: Mapped[bool] = mapped_column(Boolean, default=False)
    generation: Mapped[int] = mapped_column(Integer, default=0)
    last_activity: Mapped[str] = mapped_column(String(40), default="")
    last_event_key: Mapped[str] = mapped_column(String(600), default="")
    first_seen_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    last_seen_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)


class NasScanCheckpoint(Base):
    """A folder whose subtree was fully read during the scan that is still open."""

    __tablename__ = "nas_scan_checkpoints"
    __table_args__ = (PrimaryKeyConstraint("nas_id", "path_key"),)

    nas_id: Mapped[str] = mapped_column(ForeignKey("nas_locations.id"))
    path_key: Mapped[str] = mapped_column(String(1000))
    generation: Mapped[int] = mapped_column(Integer)


class NasAccessIssue(Base):
    """A folder the scan could not read. Permission denials are stored apart from other failures."""

    __tablename__ = "nas_access_issues"
    __table_args__ = (Index("ix_nas_access_issues_nas", "nas_id", "kind"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    nas_id: Mapped[str] = mapped_column(ForeignKey("nas_locations.id"), index=True)
    full_path: Mapped[str] = mapped_column(Text, default="")
    kind: Mapped[str] = mapped_column(String(32), default="unreachable")
    message: Mapped[str] = mapped_column(Text, default="")
    recorded_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class NasPending(Base):
    """A file whose size is still changing. Other folders are not blocked on it."""

    __tablename__ = "nas_pending"
    __table_args__ = (UniqueConstraint("nas_id", "path_key", name="uq_nas_pending_path"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    nas_id: Mapped[str] = mapped_column(ForeignKey("nas_locations.id"), index=True)
    node_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    path_key: Mapped[str] = mapped_column(String(1000))
    full_path: Mapped[str] = mapped_column(Text)
    relative_path: Mapped[str] = mapped_column(Text, default="")
    name: Mapped[str] = mapped_column(String(500))
    kind: Mapped[str] = mapped_column(String(32))
    source: Mapped[str] = mapped_column(String(32), default="RECONCILIATION")
    detected_at: Mapped[datetime] = mapped_column(UTCDateTime)
    last_size: Mapped[int] = mapped_column(BigInteger, default=0)
    stable_since: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)


class NasEvent(Base):
    """Append-only NAS activity. Normal API routes never delete these rows."""

    __tablename__ = "nas_events"
    __table_args__ = (Index("ix_nas_events_detected", "nas_id", "detected_at"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    nas_id: Mapped[str] = mapped_column(ForeignKey("nas_locations.id"), index=True)
    node_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    nas_name: Mapped[str] = mapped_column(String(160), default="")
    event_type: Mapped[str] = mapped_column(String(40), index=True)
    file_name: Mapped[str] = mapped_column(String(500), default="")
    extension: Mapped[str] = mapped_column(String(32), default="")
    relative_path: Mapped[str] = mapped_column(Text, default="")
    full_path: Mapped[str] = mapped_column(Text, default="")
    previous_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_directory: Mapped[bool] = mapped_column(Boolean, default=False)
    file_size: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    previous_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    detected_at: Mapped[datetime] = mapped_column(UTCDateTime)
    last_observed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    copy_completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    server_received_at: Mapped[datetime] = mapped_column(UTCDateTime)
    event_key: Mapped[str] = mapped_column(String(80), default="", index=True)
    event_source: Mapped[str] = mapped_column(String(32))
    monitoring_reliable: Mapped[bool] = mapped_column(Boolean, default=False)
    verification_status: Mapped[str] = mapped_column(String(32), default="reconstructed")
    host_name: Mapped[str] = mapped_column(String(200), default="")
    host_user: Mapped[str] = mapped_column(String(200), default="")
    notes: Mapped[str] = mapped_column(Text, default="")


class NasMonitorHealth(Base):
    """One row describing the independent NAS monitor."""

    __tablename__ = "nas_monitor_health"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    service_status: Mapped[str] = mapped_column(String(32), default="stopped")
    last_heartbeat_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    last_db_write_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    last_reconciliation_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    pending_queue_count: Mapped[int] = mapped_column(Integer, default=0)
    monitoring_mode: Mapped[str] = mapped_column(String(40), default="stopped")
    process_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    detail: Mapped[str] = mapped_column(Text, default="")
