from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_admin
from app.core.paths import path_key
from app.database.session import get_db
from app.models.entities import Agent, MonitoredFolder, Printer, User
from app.schemas.dto import FolderIn, FolderOut, FolderUpdate, PrinterIn, PrinterOut
from app.services.audit import write_audit
from app.services.dashboard import agent_is_online

router = APIRouter(tags=["printers"])


def printer_out(db: Session, printer: Printer) -> PrinterOut:
    count = (
        db.query(MonitoredFolder)
        .filter(MonitoredFolder.printer_id == printer.id, MonitoredFolder.suppressed.is_(False))
        .count()
    )
    return PrinterOut(
        id=printer.id,
        name=printer.name,
        description=printer.description,
        is_active=printer.is_active,
        folder_count=count,
        created_at=printer.created_at,
    )


def folder_out(db: Session, folder: MonitoredFolder) -> FolderOut:
    printer_name = ""
    if folder.printer_id:
        printer = db.get(Printer, folder.printer_id)
        printer_name = printer.name if printer else ""
    computer = ""
    username = ""
    status = "offline"
    if folder.agent_id:
        agent = db.get(Agent, folder.agent_id)
        if agent:
            computer = agent.computer_name
            username = agent.windows_username
            status = "online" if agent_is_online(agent) else "offline"
    return FolderOut(
        id=folder.id,
        printer_id=folder.printer_id,
        printer_name=printer_name,
        agent_id=folder.agent_id,
        agent_computer=computer,
        agent_username=username,
        path=folder.path,
        recursive=folder.recursive,
        enabled=folder.enabled,
        suppressed=folder.suppressed,
        path_available=folder.path_available,
        connection_status=status,
    )


@router.get("/printers", response_model=list[PrinterOut])
def list_printers(db: Session = Depends(get_db), _: User = Depends(get_current_user)) -> list[PrinterOut]:
    return [printer_out(db, printer) for printer in db.query(Printer).order_by(Printer.name).all()]


@router.post("/printers", response_model=PrinterOut, status_code=201)
def create_printer(
    body: PrinterIn,
    db: Session = Depends(get_db),
    user: User = Depends(require_admin),
) -> PrinterOut:
    if db.query(Printer).filter(Printer.name == body.name.strip()).first():
        raise HTTPException(status_code=409, detail="A printer with that name already exists")
    printer = Printer(name=body.name.strip(), description=body.description.strip(), is_active=body.is_active)
    db.add(printer)
    db.flush()
    write_audit(db, user, "create_printer", "printer", printer.id, {"name": printer.name})
    db.commit()
    db.refresh(printer)
    return printer_out(db, printer)


@router.put("/printers/{printer_id}", response_model=PrinterOut)
def update_printer(
    printer_id: str,
    body: PrinterIn,
    db: Session = Depends(get_db),
    user: User = Depends(require_admin),
) -> PrinterOut:
    printer = db.get(Printer, printer_id)
    if printer is None:
        raise HTTPException(status_code=404, detail="Printer not found")
    printer.name = body.name.strip()
    printer.description = body.description.strip()
    printer.is_active = body.is_active
    write_audit(db, user, "update_printer", "printer", printer.id, body.model_dump())
    db.commit()
    db.refresh(printer)
    return printer_out(db, printer)


@router.delete("/printers/{printer_id}", status_code=204)
def delete_printer(
    printer_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(require_admin),
) -> None:
    printer = db.get(Printer, printer_id)
    if printer is None:
        raise HTTPException(status_code=404, detail="Printer not found")
    printer.is_active = False
    for folder in db.query(MonitoredFolder).filter(MonitoredFolder.printer_id == printer.id).all():
        folder.enabled = False
        folder.suppressed = True
    write_audit(db, user, "delete_printer", "printer", printer.id, {"name": printer.name})
    db.commit()


@router.get("/folders", response_model=list[FolderOut])
def list_folders(db: Session = Depends(get_db), _: User = Depends(get_current_user)) -> list[FolderOut]:
    rows = db.query(MonitoredFolder).filter(MonitoredFolder.suppressed.is_(False)).all()
    return [folder_out(db, row) for row in rows]


@router.post("/folders", response_model=FolderOut, status_code=201)
def create_folder(
    body: FolderIn,
    db: Session = Depends(get_db),
    user: User = Depends(require_admin),
) -> FolderOut:
    printer = db.get(Printer, body.printer_id)
    if printer is None:
        raise HTTPException(status_code=404, detail="Printer not found")
    if body.agent_id and db.get(Agent, body.agent_id) is None:
        raise HTTPException(status_code=404, detail="Agent not found")
    key = path_key(body.path)
    existing = (
        db.query(MonitoredFolder)
        .filter(MonitoredFolder.agent_id == body.agent_id, MonitoredFolder.path_key == key)
        .one_or_none()
    )
    if existing and not existing.suppressed:
        raise HTTPException(status_code=409, detail="That folder is already assigned")
    if existing:
        existing.suppressed = False
        existing.enabled = body.enabled
        existing.recursive = body.recursive
        existing.printer_id = printer.id
        existing.path = body.path.strip()
        folder = existing
    else:
        folder = MonitoredFolder(
            printer_id=printer.id,
            agent_id=body.agent_id,
            path=body.path.strip(),
            path_key=key,
            recursive=body.recursive,
            enabled=body.enabled,
        )
        db.add(folder)
        db.flush()
    write_audit(db, user, "create_folder", "folder", folder.id, {"path": folder.path, "printer": printer.name})
    db.commit()
    db.refresh(folder)
    return folder_out(db, folder)


@router.put("/folders/{folder_id}", response_model=FolderOut)
def update_folder(
    folder_id: str,
    body: FolderUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(require_admin),
) -> FolderOut:
    folder = db.get(MonitoredFolder, folder_id)
    if folder is None or folder.suppressed:
        raise HTTPException(status_code=404, detail="Folder not found")
    if body.printer_id is not None:
        if db.get(Printer, body.printer_id) is None:
            raise HTTPException(status_code=404, detail="Printer not found")
        folder.printer_id = body.printer_id
    if body.agent_id is not None:
        if body.agent_id and db.get(Agent, body.agent_id) is None:
            raise HTTPException(status_code=404, detail="Agent not found")
        folder.agent_id = body.agent_id
    if body.path is not None:
        folder.path = body.path.strip()
        folder.path_key = path_key(folder.path)
    if body.recursive is not None:
        folder.recursive = body.recursive
    if body.enabled is not None:
        folder.enabled = body.enabled
    write_audit(db, user, "update_folder", "folder", folder.id, body.model_dump(exclude_none=True))
    db.commit()
    db.refresh(folder)
    return folder_out(db, folder)


@router.delete("/folders/{folder_id}", status_code=204)
def delete_folder(
    folder_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(require_admin),
) -> None:
    folder = db.get(MonitoredFolder, folder_id)
    if folder is None:
        raise HTTPException(status_code=404, detail="Folder not found")
    folder.enabled = False
    folder.suppressed = True
    write_audit(db, user, "delete_folder", "folder", folder.id, {"path": folder.path})
    db.commit()
