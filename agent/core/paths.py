import os
from pathlib import Path


def app_home() -> Path:
    override = os.environ.get("FILETRACK_HOME")
    if override:
        path = Path(override)
    else:
        base = os.environ.get("APPDATA") or str(Path.home())
        path = Path(base) / "FileTrackingAgent"
    path.mkdir(parents=True, exist_ok=True)
    return path


def path_key(path: str) -> str:
    text = (path or "").strip().replace("/", "\\")
    unc = text.startswith("\\\\")
    body = text[2:] if unc else text
    while "\\\\" in body:
        body = body.replace("\\\\", "\\")
    body = body.rstrip("\\")
    if len(body) >= 2 and body[1] == ":":
        body = body[0].upper() + body[1:]
    if unc:
        body = "\\\\" + body
    return body.casefold()
