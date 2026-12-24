from __future__ import annotations

import hashlib
import os

IGNORE_SUFFIXES = (
    ".tmp",
    ".temp",
    ".partial",
    ".crdownload",
    ".download",
    ".part",
    ".laccdb",
)
IGNORE_NAMES = {"desktop.ini", "thumbs.db", ".ds_store"}


def is_ignored(path: str) -> bool:
    name = os.path.basename(path).lower()
    if name in IGNORE_NAMES or name.startswith("~$"):
        return True
    return name.endswith(IGNORE_SUFFIXES)


def file_type(path: str) -> str:
    return os.path.splitext(path)[1].lower().lstrip(".")


def sha256_file(path: str, chunk_size: int = 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while True:
            block = handle.read(chunk_size)
            if not block:
                break
            digest.update(block)
    return digest.hexdigest()


def safe_size(path: str) -> int | None:
    try:
        return os.path.getsize(path)
    except OSError:
        return None


def can_read(path: str) -> bool:
    try:
        with open(path, "rb"):
            return True
    except OSError:
        return False
