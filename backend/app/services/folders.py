from sqlalchemy.orm import Session

from app.core.paths import path_key
from app.core.timeutil import utcnow
from app.models.entities import Agent, MonitoredFolder, Printer
from app.schemas.dto import FolderSyncIn, FolderSyncOut


def sync_folders(db: Session, agent: Agent, folders: list[FolderSyncIn]) -> None:
    for item in folders:
        key = path_key(item.path)
        printer = (
            db.query(Printer).filter(Printer.name == item.printer_name).one_or_none()
        )
        if printer is None:
            from app.services.events import get_or_create_printer

            printer = get_or_create_printer(db, item.printer_name)
        existing = (
            db.query(MonitoredFolder)
            .filter(MonitoredFolder.agent_id == agent.id, MonitoredFolder.path_key == key)
            .one_or_none()
        )
        if existing and existing.suppressed:
            continue
        if existing is None:
            existing = MonitoredFolder(
                agent_id=agent.id,
                path=item.path,
                path_key=key,
                printer_id=printer.id if printer else None,
                recursive=item.recursive,
                enabled=item.enabled,
                path_available=item.available,
            )
            db.add(existing)
        else:
            existing.path = item.path
            existing.recursive = item.recursive
            existing.enabled = item.enabled
            existing.path_available = item.available
            if printer is not None:
                existing.printer_id = printer.id
        existing.updated_at = utcnow()


def folder_directives(db: Session, agent: Agent) -> tuple[list[FolderSyncOut], list[str]]:
    rows = db.query(MonitoredFolder).filter(MonitoredFolder.agent_id == agent.id).all()
    active: list[FolderSyncOut] = []
    remove_paths: list[str] = []
    for row in rows:
        if row.suppressed:
            remove_paths.append(row.path)
            continue
        printer_name = ""
        if row.printer_id:
            printer = db.get(Printer, row.printer_id)
            printer_name = printer.name if printer else ""
        active.append(
            FolderSyncOut(
                id=row.id,
                path=row.path,
                printer_name=printer_name,
                printer_id=row.printer_id,
                recursive=row.recursive,
                enabled=row.enabled,
            )
        )
    return active, remove_paths
