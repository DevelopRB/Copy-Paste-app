from __future__ import annotations


def classify_stable_file(previous: dict | None, file_name: str, digest: str) -> str | None:
    """Decide what a finished file means compared with the last confirmed snapshot.

    Identical content produces no event. A deleted name that comes back is a replacement,
    not an edit of the deleted bytes. In-place content changes are modifications.
    """
    if previous is None:
        return "FILE_ADDED"
    if previous.get("status") == "deleted":
        if previous.get("file_name") == file_name:
            return "FILE_REPLACED"
        return "FILE_ADDED"
    if previous.get("sha256") == digest:
        return None
    return "FILE_MODIFIED"
