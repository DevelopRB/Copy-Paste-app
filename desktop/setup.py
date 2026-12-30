"""Install or update File Tracking under the current Windows user."""

from __future__ import annotations

import ctypes
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
import zipfile
from ctypes import wintypes
from pathlib import Path

APP_URL = "http://127.0.0.1:8000"
HEALTH_URL = APP_URL + "/health"
GITHUB_REPO = "DevelopRB/Copy-Paste-app"
TH32CS_SNAPPROCESS = 0x00000002
PROCESS_TERMINATE = 0x0001


class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wintypes.DWORD),
        ("cntUsage", wintypes.DWORD),
        ("th32ProcessID", wintypes.DWORD),
        ("th32DefaultHeapID", ctypes.POINTER(ctypes.c_ulong)),
        ("th32ModuleID", wintypes.DWORD),
        ("cntThreads", wintypes.DWORD),
        ("th32ParentProcessID", wintypes.DWORD),
        ("pcPriClassBase", ctypes.c_long),
        ("dwFlags", wintypes.DWORD),
        ("szExeFile", wintypes.WCHAR * 260),
    ]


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


def bundled_version() -> str:
    candidates = []
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        candidates.append(Path(sys._MEIPASS) / "VERSION")
    candidates.append(Path(__file__).resolve().parents[1] / "VERSION")
    for candidate in candidates:
        if candidate.is_file():
            text = candidate.read_text(encoding="utf-8").strip()
            if text:
                return text.lstrip("vV")
    return ""


def payload_zip() -> Path:
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        bundled = Path(sys._MEIPASS) / "payload.zip"
        if bundled.is_file():
            return bundled
    beside = Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve().parent / "payload.zip"
    if beside.is_file():
        return beside
    downloaded = data_dir() / "FileTrack-payload.zip"
    download_payload(downloaded)
    return downloaded


def payload_url() -> str:
    version = bundled_version()
    if not version:
        raise FileNotFoundError("The installer payload is missing.")
    return f"https://github.com/{GITHUB_REPO}/releases/download/v{version}/FileTrack-payload.zip"


def download_payload(target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    request = urllib.request.Request(payload_url(), headers={"User-Agent": "FileTrack"})
    with urllib.request.urlopen(request, timeout=180) as response:
        final = str(response.geturl())
        if "github.com" not in final and "githubusercontent.com" not in final:
            raise RuntimeError("The update download left GitHub.")
        target.write_bytes(response.read())
    if not target.is_file() or target.stat().st_size < 1024:
        raise RuntimeError("The downloaded update payload is incomplete.")


def log(message: str) -> None:
    folder = data_dir()
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "setup.log"
    stamp = time.strftime("%Y-%m-%d %H:%M:%S")
    with path.open("a", encoding="utf-8") as handle:
        handle.write(f"{stamp} {message}\n")


def relaunch_outside_parent() -> bool:
    """Start a copy that is not a child of File Tracking. The running app kills its own children."""
    if "--continued" in sys.argv or os.name != "nt":
        return False
    command = subprocess.list2cmdline([sys.executable, "--continued", *[arg for arg in sys.argv[1:] if arg != "--continued"]])
    try:
        import pythoncom
        import win32com.client

        pythoncom.CoInitialize()
        service = win32com.client.GetObject(r"winmgmts:\\.\root\cimv2")
        process = service.Get("Win32_Process")
        params = process.Methods_("Create").InParameters.SpawnInstance_()
        params.CommandLine = command
        created = process.ExecMethod_("Create", params)
        result = int(created.ReturnValue)
        if result != 0:
            raise RuntimeError(f"Windows could not restart the installer ({result}).")
        log("Setup relaunched outside the running app")
        return True
    except Exception as exc:
        log(f"Independent relaunch failed: {exc}")
        return False


def _filetrack_pids() -> list[int]:
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    snapshot = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if snapshot == wintypes.HANDLE(-1).value:
        return []
    entry = PROCESSENTRY32W()
    entry.dwSize = ctypes.sizeof(PROCESSENTRY32W)
    pids: list[int] = []
    try:
        if not kernel32.Process32FirstW(snapshot, ctypes.byref(entry)):
            return []
        while True:
            if entry.szExeFile.lower() == "filetrack.exe":
                pids.append(int(entry.th32ProcessID))
            if not kernel32.Process32NextW(snapshot, ctypes.byref(entry)):
                break
    finally:
        kernel32.CloseHandle(snapshot)
    return pids


def _terminate(pid: int) -> None:
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    handle = kernel32.OpenProcess(PROCESS_TERMINATE, False, pid)
    if not handle:
        return
    try:
        kernel32.TerminateProcess(handle, 1)
    finally:
        kernel32.CloseHandle(handle)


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
    pids = _filetrack_pids()
    if pids:
        log("Stopping FileTrack.exe before replacing program files")
        for pid in pids:
            _terminate(pid)
    deadline = time.time() + timeout
    exe = install_dir() / "FileTrack.exe"
    while time.time() < deadline:
        if not _filetrack_pids() and _unlocked(exe):
            return
        for pid in _filetrack_pids():
            _terminate(pid)
        time.sleep(0.3)
    raise RuntimeError("File Tracking is still running. Close it from the tray icon and run the setup again.")


def extract(target: Path) -> None:
    target.mkdir(parents=True, exist_ok=True)
    staging = target.parent / "FileTrack-staging"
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
        if relaunch_outside_parent():
            return
        install_and_start()
    except Exception as exc:
        log(f"{type(exc).__name__}: {exc}")
        if not silent:
            show_error(str(exc))
        raise SystemExit(1) from exc


if __name__ == "__main__":
    main()
