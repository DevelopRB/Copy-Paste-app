from __future__ import annotations

import os
import sys
from pathlib import Path


def current_version() -> str:
    override = (os.environ.get("FILETRACK_VERSION") or "").strip()
    if override:
        return override.lstrip("vV")
    for candidate in _version_files():
        if candidate.is_file():
            text = candidate.read_text(encoding="utf-8").strip()
            if text:
                return text.lstrip("vV")
    return "0.0.0"


def _version_files() -> list[Path]:
    paths: list[Path] = []
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        paths.append(Path(sys._MEIPASS) / "VERSION")
    here = Path(__file__).resolve()
    paths.append(here.parents[3] / "VERSION")
    paths.append(Path.cwd() / "VERSION")
    return paths
