"""Install or update File Tracking under the current Windows user."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

APP_URL = "http://127.0.0.1:8000"
HEALTH_URL = APP_URL + "/health"


def install_dir() -> Path:
    root = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    return root / "Programs" / "FileTrack"


def data_dir() -> Path:
    root = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    return root / "FileTrack"


def _hidden_window() -> int:
    if os.name != "nt":
        return 0
    return subprocess.CREATE_NO_WINDOW


def payload_zip() -> Path:
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        bundled = Path(sys._MEIPASS) / "payload.zip"
        if bundled.is_file():
            return bundled
    beside = Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve().parent / "payload.zip"
    if beside.is_file():
        return beside
    raise FileNotFoundError("The installer payload is missing.")


def log(message: str) -> None:
    folder = data_dir()
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "setup.log"
    stamp = time.strftime("%Y-%m-%d %H:%M:%S")
    with path.open("a", encoding="utf-8") as handle:
        handle.write(f"{stamp} {message}\n")


def _running(name: str) -> bool:
    result = subprocess.run(
        ["tasklist", "/FI", f"IMAGENAME eq {name}", "/FO", "CSV", "/NH"],
        capture_output=True,
        text=True,
        check=False,
        creationflags=_hidden_window(),
    )
    return name.lower() in (result.stdout or "").lower()


def _unlocked(path: Path) -> bool:
    if not path.exists():
        return True
    try:
        with path.open("ab"):
            return True
    except OSError:
        return False


def stop_running_app(timeout: float = 25.0) -> None:
    """Close the dashboard and the NAS monitor so program files can be replaced."""
    if _running("FileTrack.exe"):
        log("Stopping FileTrack.exe before replacing program files")
        subprocess.run(
            ["taskkill", "/IM", "FileTrack.exe", "/T", "/F"],
            capture_output=True,
            text=True,
            check=False,
            creationflags=_hidden_window(),
        )
    deadline = time.time() + timeout
    exe = install_dir() / "FileTrack.exe"
    while time.time() < deadline:
        if not _running("FileTrack.exe") and _unlocked(exe):
            return
        time.sleep(0.3)
    raise RuntimeError("File Tracking is still running. Close it from the tray icon and run the setup again.")


def extract(target: Path) -> None:
    target.mkdir(parents=True, exist_ok=True)
    staging = target.parent / "FileTrack-staging"
    if staging.exists():
        shutil.rmtree(staging, ignore_errors=True)
    staging.mkdir(parents=True, exist_ok=True)
    last_error: Exception | None = None
    for _attempt in range(8):
        if staging.exists():
            shutil.rmtree(staging, ignore_errors=True)
        staging.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(payload_zip()) as archive:
            archive.extractall(staging)
        source = staging
        nested = staging / "FileTrack"
        if (nested / "FileTrack.exe").is_file():
            source = nested
        try:
            _replace_tree(source, target)
            last_error = None
            break
        except OSError as exc:
            last_error = exc
            stop_running_app(timeout=8.0)
            time.sleep(0.5)
    if last_error is not None:
        raise last_error
    shutil.rmtree(staging, ignore_errors=True)


def _replace_tree(source: Path, target: Path) -> None:
    for item in source.iterdir():
        destination = target / item.name
        if destination.exists():
            if destination.is_dir():
                shutil.rmtree(destination)
            else:
                destination.unlink()
        shutil.move(str(item), str(destination))


def shortcut(link: Path, target: Path) -> None:
    link.parent.mkdir(parents=True, exist_ok=True)
    script = (
        "$shell = New-Object -ComObject WScript.Shell; "
        f"$shortcut = $shell.CreateShortcut('{link}'); "
        f"$shortcut.TargetPath = '{target}'; "
        f"$shortcut.WorkingDirectory = '{target.parent}'; "
        "$shortcut.Save()"
    )
    subprocess.run(
        ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", script],
        check=False,
        creationflags=_hidden_window(),
    )


def create_shortcuts(exe: Path) -> None:
    desktop = Path.home() / "Desktop" / "File Tracking.lnk"
    start = Path(os.environ.get("APPDATA") or Path.home()) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "File Tracking.lnk"
    shortcut(desktop, exe)
    shortcut(start, exe)


def launch_app(exe: Path) -> None:
    creation = 0
    if os.name == "nt":
        creation = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    subprocess.Popen(
        [str(exe)],
        cwd=str(exe.parent),
        close_fds=True,
        creationflags=creation,
    )


def wait_until_ready(timeout: float = 90.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(HEALTH_URL, timeout=1.5) as response:
                if response.status == 200:
                    return True
        except (urllib.error.URLError, TimeoutError, OSError):
            time.sleep(0.4)
    return False


def open_interface() -> None:
    try:
        os.startfile(APP_URL)  # type: ignore[attr-defined]
        return
    except Exception:
        pass
    try:
        import webbrowser

        webbrowser.open(APP_URL)
    except Exception:
        log("The dashboard address could not be opened automatically")


def show_error(message: str) -> None:
    try:
        import tkinter as tk
        from tkinter import messagebox

        root = tk.Tk()
        root.withdraw()
        messagebox.showerror("File Tracking Setup", message)
        root.destroy()
    except Exception:
        print(message)


def install_and_start() -> None:
    target = install_dir()
    log("Setup started")
    stop_running_app()
    extract(target)
    exe = target / "FileTrack.exe"
    if not exe.is_file():
        raise RuntimeError("FileTrack.exe was not installed.")
    create_shortcuts(exe)
    log("Starting File Tracking")
    launch_app(exe)
    if not wait_until_ready():
        raise RuntimeError(
            "File Tracking was installed, but the interface did not start. "
            "Open File Tracking from the Start menu, or see setup.log in the FileTrack data folder."
        )
    open_interface()
    log("Interface is ready")


def main() -> None:
    silent = "--silent" in sys.argv
    try:
        install_and_start()
    except Exception as exc:
        log(f"{type(exc).__name__}: {exc}")
        if not silent:
            show_error(str(exc))
        raise SystemExit(1) from exc


if __name__ == "__main__":
    main()
