"""Independent NAS monitor process.

This process owns the scan and notification loops. The dashboard and FastAPI
only read the database. A second copy exits without starting another monitor.
"""

from __future__ import annotations

import logging
import os
import sys
import time
from pathlib import Path

logger = logging.getLogger("filetrack.nas")
_lock_handle = None


def app_home() -> Path:
    root = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    return root / "FileTrack"


def prepare_environment() -> Path:
    home = app_home()
    data = home / "data"
    data.mkdir(parents=True, exist_ok=True)
    env_path = home / ".env"
    if env_path.is_file():
        _load_env(env_path)
    os.environ.setdefault("DATABASE_URL", "sqlite:///" + (data / "tracking.db").as_posix())
    backend = Path(__file__).resolve().parents[2]
    if str(backend) not in sys.path:
        sys.path.insert(0, str(backend))
    return home


def acquire_lock(home: Path | None = None) -> bool:
    """Return True when this process is the only monitor."""
    global _lock_handle
    folder = home or app_home()
    folder.mkdir(parents=True, exist_ok=True)
    lock_path = folder / "nas-monitor.lock"
    handle = open(lock_path, "a+b")
    try:
        if os.name == "nt":
            import msvcrt

            handle.seek(0)
            if handle.read(1) == b"":
                handle.write(b"0")
                handle.flush()
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        handle.close()
        return False
    _lock_handle = handle
    return True


def run_monitor(stop_event=None) -> None:
    home = prepare_environment()
    _configure_logging(home)
    if not acquire_lock(home):
        logger.info("Another NAS monitor is already running. This process will exit.")
        return
    from app.database.session import init_db
    from app.services.nas_worker import nas_worker

    init_db()
    nas_worker.start()
    logger.info("NAS monitor started independently of the dashboard")
    try:
        while stop_event is None or not stop_event.is_set():
            time.sleep(1)
    finally:
        nas_worker.stop()
        logger.info("NAS monitor stopped")


def _configure_logging(home: Path) -> None:
    log_path = home / "nas-monitor.log"
    handlers: list[logging.Handler] = [logging.FileHandler(log_path, encoding="utf-8")]
    if sys.stderr is not None:
        handlers.append(logging.StreamHandler())
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
        handlers=handlers,
    )


def _load_env(path: Path) -> None:
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip())


if __name__ == "__main__":
    run_monitor()
