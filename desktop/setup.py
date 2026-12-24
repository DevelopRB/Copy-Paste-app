"""Install or update File Tracking under the current Windows user."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path


def install_dir() -> Path:
    root = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    return root / "Programs" / "FileTrack"


def payload_zip() -> Path:
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        bundled = Path(sys._MEIPASS) / "payload.zip"
        if bundled.is_file():
            return bundled
    beside = Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve().parent / "payload.zip"
    if beside.is_file():
        return beside
    raise FileNotFoundError("The installer payload is missing.")


def wait_for_app_exit(timeout: float = 45.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if not _running("FileTrack.exe"):
            return
        time.sleep(0.5)


def _running(name: str) -> bool:
    result = subprocess.run(
        ["tasklist", "/FI", f"IMAGENAME eq {name}", "/FO", "CSV", "/NH"],
        capture_output=True,
        text=True,
        check=False,
    )
    return name.lower() in (result.stdout or "").lower()


def extract(target: Path) -> None:
    target.mkdir(parents=True, exist_ok=True)
    staging = target.parent / "FileTrack-staging"
    if staging.exists():
        shutil.rmtree(staging, ignore_errors=True)
    staging.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(payload_zip()) as archive:
        archive.extractall(staging)
    source = staging
    nested = staging / "FileTrack"
    if (nested / "FileTrack.exe").is_file():
        source = nested
    for item in source.iterdir():
        destination = target / item.name
        if destination.exists():
            if destination.is_dir():
                shutil.rmtree(destination)
            else:
                destination.unlink()
        shutil.move(str(item), str(destination))
    shutil.rmtree(staging, ignore_errors=True)


def shortcut(link: Path, target: Path) -> None:
    link.parent.mkdir(parents=True, exist_ok=True)
    script = (
        "$shell = New-Object -ComObject WScript.Shell; "
        f"$shortcut = $shell.CreateShortcut('{link}'); "
        f"$shortcut.TargetPath = '{target}'; "
        f"$shortcut.WorkingDirectory = '{target.parent}'; "
        "$shortcut.Save()"
    )
    subprocess.run(["powershell", "-NoProfile", "-Command", script], check=False)


def create_shortcuts(exe: Path) -> None:
    desktop = Path.home() / "Desktop" / "File Tracking.lnk"
    start = Path(os.environ.get("APPDATA") or Path.home()) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "File Tracking.lnk"
    shortcut(desktop, exe)
    shortcut(start, exe)


def main() -> None:
    silent = "--silent" in sys.argv
    target = install_dir()
    wait_for_app_exit()
    extract(target)
    exe = target / "FileTrack.exe"
    if not exe.is_file():
        raise SystemExit("FileTrack.exe was not installed.")
    create_shortcuts(exe)
    if silent:
        subprocess.Popen([str(exe)], cwd=str(target), close_fds=True)
        return
    subprocess.Popen([str(exe)], cwd=str(target), close_fds=True)


if __name__ == "__main__":
    main()
