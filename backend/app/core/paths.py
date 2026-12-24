def path_key(path: str) -> str:
    """Stable identity for a Windows path, independent of slash style and case."""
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
