from collections.abc import Generator

from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings
from app.database.base import Base

engine_kwargs: dict = {"connect_args": settings.sqlite_connect_args, "future": True}
if settings.database_url.startswith("sqlite"):
    engine_kwargs["pool_pre_ping"] = True

engine = create_engine(settings.database_url, **engine_kwargs)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)


if settings.database_url.startswith("sqlite"):

    @event.listens_for(engine, "connect")
    def _sqlite_read_during_scan(dbapi_connection, _connection_record) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA synchronous=NORMAL")
        cursor.execute("PRAGMA busy_timeout=30000")
        cursor.execute("PRAGMA cache_size=-131072")
        cursor.execute("PRAGMA temp_store=MEMORY")
        cursor.execute("PRAGMA mmap_size=268435456")
        cursor.close()


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db() -> None:
    from app import models  # noqa: F401

    if settings.database_url.startswith("sqlite:///./"):
        from pathlib import Path

        Path("data").mkdir(parents=True, exist_ok=True)
    Base.metadata.create_all(bind=engine)
    _ensure_nas_columns()
    if settings.seed_on_startup:
        from app.services.seed import seed_if_empty

        with SessionLocal() as db:
            seed_if_empty(db)


def _ensure_nas_columns() -> None:
    if not settings.database_url.startswith("sqlite"):
        return
    with engine.begin() as conn:
        rows = conn.exec_driver_sql("PRAGMA table_info(nas_locations)").fetchall()
        names = {row[1] for row in rows}
        if "notifications_active" not in names:
            conn.exec_driver_sql("ALTER TABLE nas_locations ADD COLUMN notifications_active BOOLEAN NOT NULL DEFAULT 0")
        event_rows = conn.exec_driver_sql("PRAGMA table_info(nas_events)").fetchall()
        event_names = {row[1] for row in event_rows}
        if event_names and "last_observed_at" not in event_names:
            conn.exec_driver_sql("ALTER TABLE nas_events ADD COLUMN last_observed_at DATETIME")
        if event_names and "event_key" not in event_names:
            conn.exec_driver_sql("ALTER TABLE nas_events ADD COLUMN event_key VARCHAR(80) NOT NULL DEFAULT ''")
        if event_names:
            conn.exec_driver_sql("CREATE UNIQUE INDEX IF NOT EXISTS uq_nas_events_event_key ON nas_events(event_key) WHERE event_key != ''")
