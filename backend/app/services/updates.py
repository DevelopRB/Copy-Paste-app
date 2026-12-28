"""Check GitHub Releases and start the downloaded installer."""

from __future__ import annotations

import os
import subprocess
import tempfile
import threading
from pathlib import Path
from urllib.parse import urlparse

import httpx

from app.core.version import current_version

GITHUB_REPO = os.environ.get("FILETRACK_GITHUB_REPO", "DevelopRB/Copy-Paste-app")
ALLOWED_HOSTS = {"github.com", "objects.githubusercontent.com", "release-assets.githubusercontent.com"}


def parse_version(value: str) -> tuple[int, ...]:
    text = (value or "").strip().lstrip("vV")
    parts: list[int] = []
    for piece in text.split("."):
        digits = "".join(ch for ch in piece if ch.isdigit())
        parts.append(int(digits or 0))
    return tuple(parts or (0,))


def is_newer(latest: str, current: str) -> bool:
    left = parse_version(latest)
    right = parse_version(current)
    width = max(len(left), len(right))
    left += (0,) * (width - len(left))
    right += (0,) * (width - len(right))
    return left > right


def check_for_update() -> dict:
    current = current_version()
    result = {
        "current_version": current,
        "latest_version": current,
        "update_available": False,
        "download_url": "",
        "release_url": f"https://github.com/{GITHUB_REPO}/releases",
        "notes": "",
        "packaged": os.environ.get("FILETRACK_PACKAGED") == "1",
        "error": "",
    }
    try:
        with httpx.Client(timeout=15.0, headers={"Accept": "application/vnd.github+json", "User-Agent": "FileTrack"}) as client:
            response = client.get(f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest")
        if response.status_code == 404:
            return result
        response.raise_for_status()
        payload = response.json()
    except httpx.HTTPError:
        result["error"] = "Could not check GitHub for updates."
        return result

    latest = str(payload.get("tag_name") or payload.get("name") or "").lstrip("vV")
    asset = _setup_asset(payload.get("assets") or [])
    result["latest_version"] = latest or current
    result["notes"] = str(payload.get("body") or "")[:2000]
    result["release_url"] = str(payload.get("html_url") or result["release_url"])
    if asset:
        result["download_url"] = asset
    result["update_available"] = bool(latest and asset and is_newer(latest, current))
    return result


def download_installer(url: str) -> Path:
    if not _allowed_url(url):
        raise ValueError("The update download is not a GitHub release file.")
    folder = Path(tempfile.mkdtemp(prefix="filetrack-update-"))
    target = folder / "FileTrack-Setup.exe"
    with httpx.Client(timeout=120.0, follow_redirects=True, headers={"User-Agent": "FileTrack"}) as client:
        with client.stream("GET", url) as response:
            response.raise_for_status()
            final = str(response.url)
            if not _allowed_url(final):
                raise ValueError("The update download left GitHub.")
            with target.open("wb") as handle:
                for chunk in response.iter_bytes():
                    handle.write(chunk)
    if target.stat().st_size < 1024:
        raise ValueError("The downloaded update is incomplete.")
    return target


def launch_installer(path: Path) -> None:
    creation = 0
    if os.name == "nt":
        creation = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    subprocess.Popen([str(path), "--silent"], close_fds=True, creationflags=creation)
    if os.environ.get("FILETRACK_PACKAGED") == "1":
        threading.Timer(1.5, _stop_for_update).start()


def _stop_for_update() -> None:
    subprocess.run(
        ["taskkill", "/IM", "FileTrack.exe", "/T", "/F"],
        capture_output=True,
        text=True,
        check=False,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
    )
    os._exit(0)


def _setup_asset(assets: list) -> str:
    preferred = ""
    for asset in assets:
        name = str(asset.get("name") or "")
        url = str(asset.get("browser_download_url") or "")
        if not url or not name.lower().endswith(".exe"):
            continue
        if name.lower().startswith("filetrack-setup"):
            return url
        if not preferred:
            preferred = url
    return preferred


def _allowed_url(url: str) -> bool:
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    return parsed.scheme == "https" and (host in ALLOWED_HOSTS or host.endswith(".githubusercontent.com"))
