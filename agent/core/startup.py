"""Windows logon startup. Tests can pass a fake registry module."""

from __future__ import annotations

import sys

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_VALUE = "FileTrackingAgent"


def set_run_at_startup(enabled: bool, command: str, registry=None) -> None:
    if sys.platform != "win32":
        return
    if registry is None:
        import winreg

        registry = winreg
    with registry.OpenKey(registry.HKEY_CURRENT_USER, RUN_KEY, 0, registry.KEY_SET_VALUE) as key:
        if enabled:
            registry.SetValueEx(key, RUN_VALUE, 0, registry.REG_SZ, command)
        else:
            try:
                registry.DeleteValue(key, RUN_VALUE)
            except FileNotFoundError:
                return


def startup_command() -> str:
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}"'
    main = Path_to_main()
    python = sys.executable
    return f'"{python}" "{main}"'


def Path_to_main() -> str:
    from pathlib import Path

    return str(Path(__file__).resolve().parents[1] / "main.py")
