"""Sign in to a Windows share before the scanner touches it.

The username and password come from NAS_USERNAME and NAS_PASSWORD.
They are never written to the database or the activity log.
"""

from __future__ import annotations

import os

from app.core.config import settings


def share_root(path: str) -> str:
    """Return \\\\server\\share for a UNC path. Local paths return an empty string."""
    text = (path or "").strip().replace("/", "\\")
    if not text.startswith("\\\\"):
        return ""
    parts = [part for part in text.split("\\") if part]
    if len(parts) < 2:
        return ""
    return "\\\\" + parts[0] + "\\" + parts[1]


def ensure_connected(path: str) -> str:
    """Open a temporary SMB session. Empty string means the caller can use the path."""
    remote = share_root(path)
    if not remote:
        return ""
    if os.name != "nt":
        return "Network shares can only be mounted on Windows."
    username = (settings.nas_username or "").strip()
    password = settings.nas_password or ""
    if not username or not password:
        return "This share needs a login. Set NAS_USERNAME and NAS_PASSWORD for the server."
    code = _add_connection(remote, username, password)
    if code in (0, 85):
        return ""
    if code == 1219 and _path_exists(path):
        return ""
    return _login_message(code, username)


def _path_exists(path: str) -> bool:
    try:
        return os.path.isdir(path)
    except OSError:
        return False


def _add_connection(remote: str, username: str, password: str) -> int:
    import ctypes
    from ctypes import wintypes

    class NETRESOURCEW(ctypes.Structure):
        _fields_ = [
            ("dwScope", wintypes.DWORD),
            ("dwType", wintypes.DWORD),
            ("dwDisplayType", wintypes.DWORD),
            ("dwUsage", wintypes.DWORD),
            ("lpLocalName", wintypes.LPWSTR),
            ("lpRemoteName", wintypes.LPWSTR),
            ("lpComment", wintypes.LPWSTR),
            ("lpProvider", wintypes.LPWSTR),
        ]

    net = NETRESOURCEW()
    net.dwType = 1  # RESOURCETYPE_DISK
    net.lpRemoteName = remote
    mpr = ctypes.WinDLL("mpr", use_last_error=True)
    mpr.WNetAddConnection2W.argtypes = [
        ctypes.POINTER(NETRESOURCEW),
        wintypes.LPCWSTR,
        wintypes.LPCWSTR,
        wintypes.DWORD,
    ]
    mpr.WNetAddConnection2W.restype = wintypes.DWORD
    return int(mpr.WNetAddConnection2W(ctypes.byref(net), password, username, 4))


def _login_message(code: int, username: str) -> str:
    if code in (86, 1326):
        return f"The NAS rejected the login for {username}."
    if code == 1219:
        return "Windows already has a different login to this server. Disconnect that session, then try again."
    if code in (53, 67):
        return "The server or the share name was not found. Paste the path from the Explorer address bar, such as \\\\publishing\\gph\\Gyan Publishing House_97881212."
    if code == 5:
        return f"The account {username} can sign in, but it cannot open this share."
    system = _system_message(code)
    if system:
        return system
    return f"Could not sign in to the share (Windows error {code})."


def _system_message(code: int) -> str:
    if os.name != "nt":
        return ""
    import ctypes
    from ctypes import wintypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    buffer = ctypes.create_unicode_buffer(400)
    kernel.FormatMessageW.argtypes = [
        wintypes.DWORD,
        wintypes.LPVOID,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.LPWSTR,
        wintypes.DWORD,
        wintypes.LPVOID,
    ]
    kernel.FormatMessageW.restype = wintypes.DWORD
    length = kernel.FormatMessageW(0x00001000, None, code, 0, buffer, len(buffer), None)
    if not length:
        return ""
    return buffer.value.strip()
