import logging
import os
import threading
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.api.router import api_router
from app.core.config import settings
from app.core.version import current_version
from app.database.session import init_db

logger = logging.getLogger("filetrack")


@asynccontextmanager
async def lifespan(_: FastAPI):
    logging.basicConfig(level=logging.INFO)
    init_db()
    threading.Thread(target=_backup_quietly, name="db-backup", daemon=True).start()
    if settings.audit_collector_enabled:
        from app.services.audit_worker import audit_worker

        audit_worker.start()
        logger.info("Audit collector started")
    logger.info("File tracking backend ready")
    yield
    if settings.audit_collector_enabled:
        from app.services.audit_worker import audit_worker

        audit_worker.stop()


def create_app() -> FastAPI:
    app = FastAPI(
        title="File Movement & Audit Tracking",
        version=current_version(),
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(api_router, prefix="/api")

    @app.get("/health")
    def health() -> dict:
        return {"status": "ok", "version": current_version()}

    _serve_dashboard(app)
    return app


def _frontend_dir() -> Path | None:
    configured = (os.environ.get("FILETRACK_FRONTEND_DIR") or "").strip()
    candidates = []
    if configured:
        candidates.append(Path(configured))
    candidates.append(Path(__file__).resolve().parents[2] / "frontend" / "dist")
    for candidate in candidates:
        if (candidate / "index.html").is_file():
            return candidate
    return None


def _serve_dashboard(app: FastAPI) -> None:
    frontend = _frontend_dir()
    if frontend is None:
        return
    assets = frontend / "assets"
    if assets.is_dir():
        app.mount("/assets", StaticFiles(directory=assets), name="assets")

    @app.get("/{path:path}")
    def dashboard(path: str):
        if path == "health" or path.startswith("api/"):
            raise HTTPException(status_code=404, detail="Not found")
        target = (frontend / path).resolve()
        if path and target.is_file() and frontend.resolve() in target.parents:
            return FileResponse(target)
        return FileResponse(frontend / "index.html")



def _backup_quietly() -> None:
    try:
        from app.services.backup import create_backup

        created = create_backup()
        if created is not None:
            logger.info("Database backup written to %s", created.name)
    except Exception:
        logger.exception("Database backup failed")


app = create_app()
