"""Start the installed File Tracking app, then watch GitHub for a newer release."""

from __future__ import annotations

import os
import secrets
import socket
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path


def app_home() -> Path:
    root = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    return root / "FileTrack"


def bundle_dir() -> Path:
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS)
    return Path(__file__).resolve().parents[1]


def install_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[1]


def prepare_environment() -> Path:
    home = app_home()
    data = home / "data"
    data.mkdir(parents=True, exist_ok=True)
    env_path = home / ".env"
    if not env_path.exists():
        env_path.write_text(
            "\n".join(
                [
                    f"JWT_SECRET={secrets.token_urlsafe(48)}",
                    "NAS_USERNAME=",
                    "NAS_PASSWORD=",
                    "",
                ]
            ),
            encoding="utf-8",
        )
    _load_env(env_path)
    os.chdir(home)
    os.environ["DATABASE_URL"] = "sqlite:///" + (data / "tracking.db").as_posix()
    os.environ["FILETRACK_PACKAGED"] = "1"
    os.environ["FILETRACK_INSTALL_DIR"] = str(install_dir())
    built = bundle_dir() / "frontend" / "dist"
    packaged = bundle_dir() / "frontend"
    frontend = built if (built / "index.html").is_file() else packaged
    os.environ["FILETRACK_FRONTEND_DIR"] = str(frontend)
    version_file = bundle_dir() / "VERSION"
    if version_file.is_file():
        os.environ["FILETRACK_VERSION"] = version_file.read_text(encoding="utf-8").strip()
    backend = Path(__file__).resolve().parents[1] / "backend"
    if backend.is_dir() and str(backend) not in sys.path:
        sys.path.insert(0, str(backend))
    desktop = Path(__file__).resolve().parent
    if str(desktop) not in sys.path:
        sys.path.insert(0, str(desktop))
    return home


def _load_env(path: Path) -> None:
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip())


def port_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.5)
        return sock.connect_ex(("127.0.0.1", port)) != 0


def start_server() -> None:
    import traceback

    import uvicorn

    log_path = app_home() / "filetrack.log"
    if sys.stdout is None or sys.stderr is None:
        stream = open(log_path, "a", encoding="utf-8")
        if sys.stdout is None:
            sys.stdout = stream
        if sys.stderr is None:
            sys.stderr = stream
    try:
        uvicorn.run("app.main:app", host="127.0.0.1", port=8000, log_level="info")
    except Exception:
        with log_path.open("a", encoding="utf-8") as handle:
            handle.write(traceback.format_exc())


def health_ok(timeout: float = 1.5) -> bool:
    try:
        import urllib.request

        with urllib.request.urlopen("http://127.0.0.1:8000/health", timeout=timeout) as response:
            return response.status == 200
    except Exception:
        return False


def wait_until_ready(timeout: float = 90.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if health_ok():
            return True
        time.sleep(0.3)
    return False


def open_interface() -> None:
    url = "http://127.0.0.1:8000"
    try:
        os.startfile(url)  # type: ignore[attr-defined]
        return
    except Exception:
        pass
    webbrowser.open(url)


def notify_update() -> None:
    time.sleep(8)
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
        from app.services.updates import check_for_update

        info = check_for_update()
    except Exception:
        return
    if not info.get("update_available"):
        return
    try:
        from tray_icon import notify

        notify(f"Version {info['latest_version']} is available. Open File Tracking to install it.")
    except Exception:
        pass


_ui_lock_handle = None


def acquire_ui_lock(home: Path) -> bool:
    """Keep one dashboard process. A second start only reopens the browser."""
    global _ui_lock_handle
    home.mkdir(parents=True, exist_ok=True)
    lock_path = home / "filetrack-ui.lock"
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
    _ui_lock_handle = handle
    return True


def start_monitor() -> None:
    """Start the NAS monitor in its own process. A second copy exits on its own lock."""
    creation = 0
    if os.name == "nt":
        creation = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW
    if getattr(sys, "frozen", False):
        command = [sys.executable, "--nas-monitor"]
    else:
        command = [sys.executable, str(Path(__file__).resolve()), "--nas-monitor"]
    subprocess.Popen(
        command,
        cwd=str(app_home()),
        close_fds=True,
        creationflags=creation,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def main() -> None:
    if "--nas-monitor" in sys.argv:
        prepare_environment()
        from app.services.nas_service import run_monitor

        run_monitor()
        return
    home = prepare_environment()
    log_path = home / "filetrack.log"
    try:
        if not acquire_ui_lock(home):
            if health_ok() or wait_until_ready(timeout=20.0):
                open_interface()
                return
            _fail("File Tracking is already starting.")
            return
        if not port_free(8000):
            if health_ok() or wait_until_ready(timeout=20.0):
                open_interface()
                start_monitor()
                return
            _fail("Port 8000 is already in use, so File Tracking could not start.")
            return
        thread = threading.Thread(target=start_server, name="filetrack-server", daemon=True)
        thread.start()
        if not wait_until_ready():
            _fail("File Tracking could not start on port 8000.")
            thread.join(timeout=1)
            return
        start_monitor()
        open_interface()
        threading.Thread(target=notify_update, name="filetrack-update", daemon=True).start()
        try:
            from tray_icon import run_tray

            run_tray()
        except Exception:
            thread.join()
    except Exception as exc:
        with log_path.open("a", encoding="utf-8") as handle:
            handle.write(f"{type(exc).__name__}: {exc}\n")
        _fail("File Tracking could not start. See filetrack.log in the FileTrack data folder.")


def _fail(message: str) -> None:
    try:
        import tkinter as tk
        from tkinter import messagebox

        root = tk.Tk()
        root.withdraw()
        messagebox.showerror("File Tracking", message)
        root.destroy()
    except Exception:
        print(message)


if __name__ == "__main__":
    main()
