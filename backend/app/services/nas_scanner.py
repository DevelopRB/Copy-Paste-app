"""Recursive NAS reconciliation.

The first successful walk records a baseline and does not invent arrivals.
Later walks compare the tree with nas_nodes. Scan findings are reconstructed:
the clock is when this server noticed the change, not a verified copy time.
Filesystem notifications can still record a live observation for the same file.
"""

from __future__ import annotations

import hashlib
import os
import threading
from collections.abc import Callable, Iterator
from datetime import datetime

from sqlalchemy.orm import Session

from app.core.paths import path_key
from app.core.timeutil import utcnow
from app.models.entities import new_id
from app.models.nas import NasAccessIssue, NasEvent, NasLocation, NasNode, NasPending, NasScanCheckpoint
from app.services.nas_credentials import ensure_connected
from app.services.nas_drain import drain_queue
from app.services import nas_queue

LIVE = "LIVE_MONITOR"
RECON = "RECONCILIATION"
RECON_NOTE = "Noticed by a later scan. This is not a verified historical arrival time."
OUTAGE_NOTE = "The share was not accessible, so nothing on it was marked deleted."

WalkFn = Callable[..., Iterator[tuple[str, list[str], list[str]]]]


class WalkPaused(Exception):
    """The walk stopped before the tree was finished. Finished folders stay saved."""


class WalkDeferred(Exception):
    """Stop a re-check so a NAS that has never been scanned can start."""

_guard = threading.Lock()
_locks: dict[str, threading.Lock] = {}


def nas_lock(nas_id: str) -> threading.Lock:
    with _guard:
        lock = _locks.get(nas_id)
        if lock is None:
            lock = threading.Lock()
            _locks[nas_id] = lock
        return lock


def ignored_name(name: str) -> bool:
    lowered = name.casefold()
    if lowered in {"desktop.ini", "thumbs.db", ".ds_store"}:
        return True
    if lowered.startswith("~$"):
        return True
    return lowered.endswith((".tmp", ".partial", ".crdownload", ".download"))


def extension_of(name: str) -> str:
    ext = os.path.splitext(name)[1].lower().lstrip(".")
    return ext[:32]


def relative_of(root: str, full: str) -> str:
    try:
        rel = os.path.relpath(full, root)
    except ValueError:
        return ""
    if rel in {".", ""}:
        return ""
    return rel


def under_root(root: str, full: str) -> bool:
    rel = relative_of(root, full)
    return not rel.startswith("..")


def _host() -> tuple[str, str]:
    import getpass
    import socket

    try:
        user = getpass.getuser()
    except Exception:
        user = ""
    try:
        computer = socket.gethostname()
    except Exception:
        computer = ""
    return user, computer


def probe_path(path: str, timeout: float = 20) -> tuple[bool, str]:
    """Return whether this server can list the path. Does not walk the tree."""
    box: dict[str, object] = {}

    def work() -> None:
        try:
            failure = ensure_connected(path)
            if failure:
                box["ok"] = False
                box["msg"] = failure
                return
            if not os.path.isdir(path):
                box["ok"] = False
                box["msg"] = "The path is not accessible from this server."
                return
            os.listdir(path)
            box["ok"] = True
            box["msg"] = "Connection succeeded."
        except OSError as exc:
            box["ok"] = False
            box["msg"] = str(exc)

    thread = threading.Thread(target=work, daemon=True)
    thread.start()
    thread.join(timeout)
    if thread.is_alive():
        return False, "Connection timed out. The share may be offline."
    return bool(box.get("ok")), str(box.get("msg") or "Connection failed.")


def _readable(path: str) -> bool:
    try:
        with open(path, "rb"):
            return True
    except OSError:
        return False


def _sha256(path: str) -> str | None:
    digest = hashlib.sha256()
    try:
        with open(path, "rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
    except OSError:
        return None
    return digest.hexdigest()


def _mtime_close(left: float | None, right: float | None) -> bool:
    if left is None or right is None:
        return False
    return abs(left - right) <= 2


def scan_location(
    db: Session,
    location: NasLocation,
    *,
    now: datetime | None = None,
    walk: WalkFn | None = None,
) -> None:
    with nas_lock(location.id):
        _scan(db, location, now=now or utcnow(), walk=walk or os.walk)
        drain_queue(db)


def settle_pending(db: Session, location: NasLocation, *, now: datetime | None = None, limit: int = 25) -> None:
    with nas_lock(location.id):
        _settle(db, location, now or utcnow(), limit=limit)
        db.commit()
        drain_queue(db)


def confirm_missing(
    db: Session,
    location: NasLocation,
    *,
    now: datetime | None = None,
    after_id: str = "",
    limit: int = 250,
) -> str:
    """Notice files that disappeared since the last walk.

    Returns the last checked id, or an empty string when this pass is finished.
    An unreachable share marks nothing deleted.
    """
    with nas_lock(location.id):
        db.refresh(location)
        if not location.enabled or location.removed or not location.baseline_completed:
            return ""
        if location.status in {"scanning", "disconnected", "disabled"}:
            return after_id
        moment = now or utcnow()
        if not _share_listable(location.unc_path):
            return after_id
        rows = (
            db.query(NasNode)
            .filter(
                NasNode.nas_id == location.id,
                NasNode.status.in_(("present", "processing")),
                NasNode.id > after_id,
            )
            .order_by(NasNode.id.asc())
            .limit(limit)
            .all()
        )
        if not rows:
            return ""
        missing: list[NasNode] = []
        for node in rows:
            state = _path_state(node)
            if state is False and _parent_listable(node.full_path):
                missing.append(node)
        if not _share_listable(location.unc_path):
            return after_id
        present = max(location.file_count + location.folder_count, 1)
        if len(missing) >= 100 and len(missing) > present * 0.10:
            location.last_error = "A presence check looked incomplete, so no files were marked deleted."
            db.commit()
            return rows[-1].id if len(rows) == limit else ""
        files_gone = 0
        folders_gone = 0
        for node in missing:
            if _path_state(node) is not False or not _parent_listable(node.full_path):
                continue
            db.query(NasPending).filter(NasPending.nas_id == location.id, NasPending.path_key == node.path_key).delete()
            _mark_missing(db, location, node, moment, source=RECON, reliable=False)
            if node.is_directory:
                folders_gone += 1
            else:
                files_gone += 1
        if files_gone or folders_gone:
            location.file_count = max(0, location.file_count - files_gone)
            location.folder_count = max(0, location.folder_count - folders_gone)
            location.last_error = ""
        db.commit()
        drain_queue(db)
        return rows[-1].id if len(rows) == limit else ""


def confirm_arrivals(
    db: Session,
    location: NasLocation,
    *,
    now: datetime | None = None,
    after_id: str = "",
    limit: int = 40,
) -> str:
    """Notice files and folders that appeared since the last walk.

    Returns the last checked folder id, or an empty string when this pass is finished.
    An unreachable share records nothing.
    """
    with nas_lock(location.id):
        db.refresh(location)
        if not location.enabled or location.removed or not location.baseline_completed:
            return ""
        if location.status in {"scanning", "disconnected", "disabled"}:
            return after_id
        moment = now or utcnow()
        if not _share_listable(location.unc_path):
            return after_id
        folders = (
            db.query(NasNode)
            .filter(
                NasNode.nas_id == location.id,
                NasNode.is_directory.is_(True),
                NasNode.status != "missing",
                NasNode.id > after_id,
            )
            .order_by(NasNode.id.asc())
            .limit(limit)
            .all()
        )
        directories = []
        if not after_id:
            directories.append(location.unc_path)
        directories.extend(folder.full_path for folder in folders)
        discovered: list[str] = []
        for directory in directories:
            try:
                names = os.listdir(directory)
            except OSError:
                continue
            for name in names:
                if ignored_name(name):
                    continue
                discovered.append(os.path.join(directory, name))
        if not _share_listable(location.unc_path):
            return after_id
        keys = [path_key(full) for full in discovered]
        parent_keys = [path_key(os.path.dirname(full)) for full in discovered]
        known = (
            db.query(NasNode)
            .filter(NasNode.nas_id == location.id, NasNode.path_key.in_(keys + parent_keys or [""]))
            .all()
        )
        by_key = {node.path_key: node for node in known}
        for full in discovered:
            key = path_key(full)
            existing = by_key.get(key)
            if os.path.isdir(full):
                if existing is not None and existing.status != "missing":
                    continue
                _remember_dir(db, location, by_key, full, moment, location.scan_generation, fresh=None)
                node = by_key[key]
                _emit_tree_event(db, location, node, "FOLDER_CREATED", moment, previous=None)
                continue
            if not os.path.isfile(full):
                continue
            if existing is not None and existing.status != "missing":
                continue
            _upsert_file(
                db,
                location,
                by_key,
                full,
                moment,
                location.scan_generation,
                baseline=False,
                source=RECON,
            )
        _settle(db, location, moment)
        db.commit()
        drain_queue(db)
        if len(folders) == limit:
            return folders[-1].id
        return ""


def observe_live(
    db: Session,
    location: NasLocation,
    full_path: str,
    kind: str,
    *,
    now: datetime | None = None,
    dest_path: str | None = None,
) -> None:
    """Record a filesystem notification. Ignored until the baseline exists."""
    with nas_lock(location.id):
        if not location.enabled or location.removed or not location.baseline_completed:
            return
        moment = now or utcnow()
        if kind == "moved" and dest_path:
            _live_move(db, location, full_path, dest_path, moment)
        elif kind == "deleted":
            _live_delete(db, location, full_path, moment)
        elif kind in {"created", "modified"}:
            _live_touch(db, location, full_path, kind, moment)
        db.commit()
        drain_queue(db)


def _scan(db: Session, location: NasLocation, *, now: datetime, walk: WalkFn) -> None:
    if not location.enabled or location.removed:
        return
    db.expire_on_commit = False
    was_disconnected = location.status == "disconnected"
    location.status = "scanning"
    db.commit()
    root = location.unc_path
    failure = ensure_connected(root)
    if failure or not _root_available(root):
        _mark_disconnected(
            db,
            location,
            now,
            failure or "Path is not accessible from this server.",
            announce=not was_disconnected,
        )
        location.scan_requested = False
        db.commit()
        return
    if was_disconnected:
        _mark_reconnected(db, location, now)
    if not location.baseline_completed:
        _baseline(db, location, now, walk)
    else:
        _reconcile(db, location, now, walk)
    location.scan_requested = False
    db.commit()


def _root_available(root: str) -> bool:
    try:
        return os.path.isdir(root)
    except OSError:
        return False


def _share_listable(root: str) -> bool:
    failure = ensure_connected(root)
    if failure or not _root_available(root):
        return False
    try:
        os.listdir(root)
    except OSError:
        return False
    return True


def _path_state(node: NasNode) -> bool | None:
    try:
        if node.is_directory:
            return os.path.isdir(node.full_path)
        return os.path.isfile(node.full_path)
    except OSError:
        return None


def _parent_listable(full_path: str) -> bool:
    parent = os.path.dirname(full_path)
    if not parent:
        return False
    try:
        os.listdir(parent)
    except OSError:
        return False
    return True


def _mark_disconnected(
    db: Session,
    location: NasLocation,
    now: datetime,
    detail: str = "Path is not accessible from this server.",
    *,
    announce: bool = True,
) -> None:
    if announce and location.status != "disconnected":
        location.disconnected_at = now
        _emit(
            db,
            location,
            node=None,
            event_type="NAS_DISCONNECTED",
            file_name=location.name,
            relative_path="",
            full_path=location.unc_path,
            is_directory=True,
            detected_at=now,
            source=RECON,
            reliable=False,
            notes=OUTAGE_NOTE,
        )
    location.status = "disconnected"
    location.last_scan_at = now
    location.last_error = detail


def _mark_reconnected(db: Session, location: NasLocation, now: datetime) -> None:
    location.reconnected_at = now
    location.status = "connected"
    _emit(
        db,
        location,
        node=None,
        event_type="NAS_RECONNECTED",
        file_name=location.name,
        relative_path="",
        full_path=location.unc_path,
        is_directory=True,
        detected_at=now,
        source=RECON,
        reliable=False,
        notes="Share responded again. Changes found by the following scan were reconstructed.",
    )


def _load_nodes(db: Session, nas_id: str) -> dict[str, NasNode]:
    rows = db.query(NasNode).filter(NasNode.nas_id == nas_id).all()
    return {row.path_key: row for row in rows}


def _baseline(db: Session, location: NasLocation, now: datetime, walk: WalkFn) -> None:
    generation = location.scan_generation + 1
    by_key = _load_nodes(db, location.id)
    skipped: list[str] = []
    issues: list[tuple[str, str, str]] = []
    if _walk_failed(db, location, now, walk, by_key, generation, skipped, fresh_dirs=None, fresh_files=None, baseline=True, issues=issues):
        return
    _finish_counts(db, location, generation, now, skipped, issues)
    location.baseline_completed = True
    location.status = "connected"


def _reconcile(db: Session, location: NasLocation, now: datetime, walk: WalkFn) -> None:
    generation = location.scan_generation + 1
    by_key = _load_nodes(db, location.id)
    fresh_dirs: list[NasNode] = []
    fresh_files: list[NasNode] = []
    skipped: list[str] = []
    issues: list[tuple[str, str, str]] = []
    finished: set[str] = set()
    if _walk_failed(db, location, now, walk, by_key, generation, skipped, fresh_dirs, fresh_files, baseline=False, issues=issues, finished=finished):
        return
    for folder in skipped:
        _protect(by_key, folder, generation)
    missing = [
        node
        for node in by_key.values()
        if node.generation != generation and node.status != "missing" and not _under_checkpoint(node.path_key, finished)
    ]
    present = sum(1 for node in by_key.values() if node.status != "missing") - len(missing)
    if len(missing) >= 100 and len(missing) > (len(missing) + max(present, 0)) * 0.10:
        location.last_error = "Scan looked incomplete, so no files were marked deleted."
        missing = []
    paired_ids = _pair(db, location, by_key, missing, fresh_dirs, fresh_files, generation, now)
    missing = [node for node in missing if node.id not in paired_ids and node.generation != generation]
    fresh_dirs = [node for node in fresh_dirs if node.id not in paired_ids]
    for folder in fresh_dirs:
        if folder.status == "missing":
            continue
        _emit_tree_event(db, location, folder, "FOLDER_CREATED", now, previous=None)
    for node in missing:
        _mark_missing(db, location, node, now, source=RECON, reliable=False)
    _settle(db, location, now)
    _finish_counts(db, location, generation, now, skipped, issues)
    location.status = "connected"


def _walk_failed(
    db: Session,
    location: NasLocation,
    now: datetime,
    walk: WalkFn,
    by_key: dict[str, NasNode],
    generation: int,
    skipped: list[str],
    fresh_dirs: list[NasNode] | None,
    fresh_files: list[NasNode] | None,
    *,
    baseline: bool,
    issues: list[tuple[str, str, str]] | None = None,
    finished: set[str] | None = None,
) -> bool:
    """Walk the share and release the database lock every few hundred files.

    Folders that were fully read in this same scan are skipped, so a restart
    continues at the next unfinished folder instead of the top of the share.
    """
    seen = 0
    step = 0
    done = _completed_dirs(db, location, by_key, generation)
    if finished is not None:
        finished.update(done)
        done = finished
    stack: list[str] = []
    try:
        for dirpath, dirnames, filenames in walk(location.unc_path, topdown=True, onerror=_collect(skipped, issues if issues is not None else [])):
            step += 1
            if step % 20 == 0 and location.baseline_completed and _another_needs_first_scan(db, location.id):
                raise WalkDeferred()
            _retire_finished(db, location, stack, dirpath, generation, done)
            if path_key(dirpath) in done:
                dirnames[:] = []
                continue
            _remember_dir(db, location, by_key, dirpath, now, generation, fresh=fresh_dirs)
            dirnames[:] = [name for name in dirnames if not ignored_name(name)]
            for name in filenames:
                if ignored_name(name):
                    continue
                full = os.path.join(dirpath, name)
                node = _upsert_file(
                    db,
                    location,
                    by_key,
                    full,
                    now,
                    generation,
                    baseline=baseline,
                    source=RECON,
                )
                if fresh_files is not None and node is not None and getattr(node, "_nas_fresh", False):
                    fresh_files.append(node)
                seen += 1
                if seen % 200 == 0:
                    _note_progress(location, by_key)
                    db.commit()
            stack.append(dirpath)
        return False
    except WalkPaused:
        _note_progress(location, by_key)
        db.commit()
        return True
    except WalkDeferred:
        location.status = "connected"
        location.scan_requested = False
        db.commit()
        return True
    except OSError as exc:
        location.status = "error"
        location.last_error = str(exc)
        location.last_scan_at = now
        db.commit()
        return True


def _another_needs_first_scan(db: Session, nas_id: str) -> bool:
    waiting = (
        db.query(NasLocation.id)
        .filter(
            NasLocation.id != nas_id,
            NasLocation.enabled.is_(True),
            NasLocation.removed.is_(False),
            NasLocation.baseline_completed.is_(False),
            NasLocation.status.notin_(("disabled", "disconnected")),
        )
        .first()
    )
    return waiting is not None


def _under_checkpoint(key: str, finished: set[str]) -> bool:
    current = key
    while current:
        if current in finished:
            return True
        if "\\" not in current:
            return False
        current = current.rsplit("\\", 1)[0]
    return False


def _contains(parent: str, child: str) -> bool:
    parent_key = path_key(parent)
    child_key = path_key(child)
    return child_key == parent_key or child_key.startswith(parent_key + "\\")


def _retire_finished(
    db: Session,
    location: NasLocation,
    stack: list[str],
    dirpath: str,
    generation: int,
    done: set[str],
) -> None:
    while stack and not _contains(stack[-1], dirpath):
        finished = stack.pop()
        key = path_key(finished)
        if key == path_key(location.unc_path) or key in done:
            continue
        done.add(key)
        db.add(NasScanCheckpoint(nas_id=location.id, path_key=key, generation=generation))
        if len(done) % 25 == 0:
            db.commit()


def _completed_dirs(db: Session, location: NasLocation, by_key: dict[str, NasNode], generation: int) -> set[str]:
    rows = (
        db.query(NasScanCheckpoint.path_key)
        .filter(NasScanCheckpoint.nas_id == location.id, NasScanCheckpoint.generation == generation)
        .all()
    )
    if rows:
        return {row[0] for row in rows}
    db.query(NasScanCheckpoint).filter(NasScanCheckpoint.nas_id == location.id).delete(synchronize_session=False)
    if not location.baseline_completed:
        return set()
    done = _infer_completed(location, by_key, generation)
    for key in done:
        db.add(NasScanCheckpoint(nas_id=location.id, path_key=key, generation=generation))
    if done:
        db.commit()
    return done


def _infer_completed(location: NasLocation, by_key: dict[str, NasNode], generation: int) -> set[str]:
    """Recover finished folders from a scan that was saved before checkpoints existed."""
    root_key = path_key(location.unc_path)
    blocked: set[str] = set()
    for node in by_key.values():
        if node.generation == generation:
            continue
        key = node.path_key if node.is_directory else path_key(os.path.dirname(node.full_path))
        while key and key != root_key and key not in blocked:
            blocked.add(key)
            parent = path_key(os.path.dirname(key))
            if parent == key:
                break
            key = parent
    return {
        node.path_key
        for node in by_key.values()
        if node.is_directory and node.relative_path and node.generation == generation and node.path_key not in blocked
    }


def _note_progress(location: NasLocation, by_key: dict[str, NasNode]) -> None:
    """Keep the saved totals and only mark the location scanning.

    Recounting every node on a million-file share makes the scan slower than the network.
    """
    del by_key
    location.status = "scanning"


def _issue_kind(err: OSError) -> str:
    winerror = getattr(err, "winerror", None)
    number = getattr(err, "errno", None)
    if winerror in {5, 32} or number in {1, 13}:
        return "permission"
    return "unreachable"


def _collect(skipped: list[str], issues: list[tuple[str, str, str]]):
    def onerror(err: OSError) -> None:
        filename = getattr(err, "filename", None) or ""
        if filename:
            skipped.append(filename)
        issues.append((filename, _issue_kind(err), str(err)[:500]))

    return onerror


def _protect(by_key: dict[str, NasNode], folder: str, generation: int) -> None:
    prefix = path_key(folder)
    for key, node in by_key.items():
        if key == prefix or key.startswith(prefix + "\\"):
            node.generation = generation


def _remember_dir(
    db: Session,
    location: NasLocation,
    by_key: dict[str, NasNode],
    dirpath: str,
    now: datetime,
    generation: int,
    fresh: list[NasNode] | None,
) -> None:
    rel = relative_of(location.unc_path, dirpath)
    if not rel:
        return
    key = path_key(dirpath)
    node = by_key.get(key)
    created = node is None
    was_missing = node is not None and node.status == "missing"
    if node is None:
        node = NasNode(
            id=new_id(),
            nas_id=location.id,
            name=os.path.basename(rel),
            relative_path=rel,
            full_path=dirpath,
            path_key=key,
            is_directory=True,
            first_seen_at=now,
        )
        db.add(node)
        by_key[key] = node
    parent = _parent(by_key, location.unc_path, rel)
    node.parent_id = parent.id if parent else None
    node.name = os.path.basename(rel)
    node.relative_path = rel
    node.full_path = dirpath
    node.generation = generation
    node.status = "present"
    node.available = True
    node.last_seen_at = now
    try:
        node.mtime = os.stat(dirpath).st_mtime
    except OSError:
        pass
    db.flush()
    if created:
        location.folder_count += 1
    if fresh is not None and (created or was_missing):
        fresh.append(node)


def _upsert_file(
    db: Session,
    location: NasLocation,
    by_key: dict[str, NasNode],
    full: str,
    now: datetime,
    generation: int,
    *,
    baseline: bool,
    source: str,
) -> NasNode | None:
    try:
        stat = os.stat(full)
    except OSError:
        return None
    rel = relative_of(location.unc_path, full)
    key = path_key(full)
    node = by_key.get(key)
    created = node is None
    was_missing = node is not None and node.status == "missing"
    if node is None:
        node = NasNode(
            id=new_id(),
            nas_id=location.id,
            name=os.path.basename(rel),
            relative_path=rel,
            full_path=full,
            path_key=key,
            is_directory=False,
            extension=extension_of(os.path.basename(rel)),
            first_seen_at=now,
        )
        db.add(node)
        by_key[key] = node
        location.file_count += 1
    parent = _parent(by_key, location.unc_path, rel)
    node.parent_id = parent.id if parent else None
    node.name = os.path.basename(rel)
    node.relative_path = rel
    node.full_path = full
    node.extension = extension_of(node.name)
    node.generation = generation
    node.last_seen_at = now
    node._nas_fresh = False  # type: ignore[attr-defined]
    if baseline:
        node.size = stat.st_size
        node.mtime = stat.st_mtime
        node.status = "present"
        node.available = True
        db.flush()
        return node
    changed = node.size != stat.st_size or not _mtime_close(node.mtime, stat.st_mtime)
    if created or was_missing or (changed and node.status != "processing"):
        if created or was_missing:
            node.size = stat.st_size
            node.mtime = stat.st_mtime
            node.status = "processing"
            node.available = False
            node._nas_fresh = created  # type: ignore[attr-defined]
            kind = "replaced" if was_missing else "added"
        else:
            node.status = "processing"
            node._nas_fresh = False  # type: ignore[attr-defined]
            kind = "modified"
        _queue(
            db,
            location,
            node,
            kind=kind,
            size=stat.st_size,
            now=now,
            source=source,
        )
    else:
        if node.status != "processing":
            node.size = stat.st_size
            node.mtime = stat.st_mtime
            node.status = "present"
            node.available = True
    db.flush()
    return node


def _parent(by_key: dict[str, NasNode], root: str, relative: str) -> NasNode | None:
    parent_rel = os.path.dirname(relative)
    if not parent_rel:
        return None
    return by_key.get(path_key(os.path.join(root, parent_rel)))


def _queue(
    db: Session,
    location: NasLocation,
    node: NasNode,
    *,
    kind: str,
    size: int,
    now: datetime,
    source: str,
) -> None:
    row = (
        db.query(NasPending)
        .filter(NasPending.nas_id == location.id, NasPending.path_key == node.path_key)
        .one_or_none()
    )
    if row is None:
        db.add(
            NasPending(
                nas_id=location.id,
                node_id=node.id,
                path_key=node.path_key,
                full_path=node.full_path,
                relative_path=node.relative_path,
                name=node.name,
                kind=kind,
                source=source,
                detected_at=now,
                last_size=size,
                stable_since=now,
            )
        )
        return
    row.node_id = node.id
    row.full_path = node.full_path
    row.relative_path = node.relative_path
    row.name = node.name
    if row.last_size != size:
        row.last_size = size
        row.stable_since = None
    if row.kind == "added" and kind == "modified":
        row.kind = "added"


def _pair(
    db: Session,
    location: NasLocation,
    by_key: dict[str, NasNode],
    missing: list[NasNode],
    fresh_dirs: list[NasNode],
    fresh_files: list[NasNode],
    generation: int,
    now: datetime,
) -> set[str]:
    paired: set[str] = set()
    for old, fresh, event_type in _folder_pairs(missing, fresh_dirs) + _file_pairs(missing, fresh_files):
        if old.id in paired or fresh.id in paired:
            continue
        covered = _retarget(db, location, by_key, old, fresh, event_type, generation, now, source=RECON)
        paired.update(covered)
    return paired


def _folder_pairs(missing: list[NasNode], fresh: list[NasNode]) -> list[tuple[NasNode, NasNode, str]]:
    return _unique_pairs(
        [node for node in missing if node.is_directory],
        fresh,
        "FOLDER_RENAMED",
        "FOLDER_MOVED",
        match_size=False,
    )


def _file_pairs(missing: list[NasNode], fresh: list[NasNode]) -> list[tuple[NasNode, NasNode, str]]:
    return _unique_pairs(
        [node for node in missing if not node.is_directory],
        fresh,
        "FILE_RENAMED",
        "FILE_MOVED",
        match_size=True,
    )


def _unique_pairs(
    missing: list[NasNode],
    fresh: list[NasNode],
    rename_type: str,
    move_type: str,
    *,
    match_size: bool,
) -> list[tuple[NasNode, NasNode, str]]:
    pairs: list[tuple[NasNode, NasNode, str]] = []
    used_m: set[str] = set()
    used_f: set[str] = set()
    by_parent_m: dict[str | None, list[NasNode]] = {}
    by_parent_f: dict[str | None, list[NasNode]] = {}
    for node in missing:
        by_parent_m.setdefault(node.parent_id, []).append(node)
    for node in fresh:
        by_parent_f.setdefault(node.parent_id, []).append(node)
    for parent, left in by_parent_m.items():
        right = by_parent_f.get(parent, [])
        if len(left) == 1 and len(right) == 1 and _same_item(left[0], right[0], match_size):
            pairs.append((left[0], right[0], rename_type))
            used_m.add(left[0].id)
            used_f.add(right[0].id)
    by_name_m: dict[tuple, list[NasNode]] = {}
    by_name_f: dict[tuple, list[NasNode]] = {}
    for node in missing:
        if node.id in used_m:
            continue
        by_name_m.setdefault(_name_key(node, match_size), []).append(node)
    for node in fresh:
        if node.id in used_f:
            continue
        by_name_f.setdefault(_name_key(node, match_size), []).append(node)
    for key, left in by_name_m.items():
        right = by_name_f.get(key, [])
        if len(left) == 1 and len(right) == 1 and left[0].parent_id != right[0].parent_id and _same_item(left[0], right[0], match_size):
            pairs.append((left[0], right[0], move_type))
    return pairs


def _name_key(node: NasNode, match_size: bool) -> tuple:
    if match_size:
        return (node.name.casefold(), node.size)
    return (node.name.casefold(),)


def _same_item(old: NasNode, fresh: NasNode, match_size: bool) -> bool:
    if match_size and old.size != fresh.size:
        return False
    return _mtime_close(old.mtime, fresh.mtime)


def _retarget(
    db: Session,
    location: NasLocation,
    by_key: dict[str, NasNode],
    old: NasNode,
    fresh: NasNode,
    event_type: str,
    generation: int,
    now: datetime,
    *,
    source: str,
) -> set[str]:
    """Point the old row at the new path and drop the duplicate walk created."""
    new_rel = fresh.relative_path
    new_parent = fresh.parent_id
    old_rel = old.relative_path
    catalog = list(by_key.values())
    if old.is_directory:
        dupes = [
            node
            for node in catalog
            if node.id != old.id and (node.relative_path == new_rel or node.relative_path.startswith(new_rel + "\\"))
        ]
        dupe_ids = {node.id for node in dupes}
        descendants = [
            node
            for node in catalog
            if node.id not in dupe_ids and (node.relative_path == old_rel or node.relative_path.startswith(old_rel + "\\"))
        ]
    else:
        dupes = [fresh]
        dupe_ids = {fresh.id}
        descendants = [old]
    for node in dupes:
        db.query(NasPending).filter(NasPending.nas_id == location.id, NasPending.path_key == node.path_key).delete()
        by_key.pop(node.path_key, None)
        db.delete(node)
    db.flush()
    for node in descendants:
        suffix = node.relative_path[len(old_rel) :]
        previous = old_rel + suffix
        by_key.pop(node.path_key, None)
        node.relative_path = new_rel + suffix
        node.full_path = os.path.join(location.unc_path, node.relative_path)
        node.path_key = path_key(node.full_path)
        node.generation = generation
        node.status = "present"
        node.available = True
        node.last_seen_at = now
        if node.id == old.id:
            node.parent_id = new_parent
            node.name = os.path.basename(node.relative_path)
        by_key[node.path_key] = node
        kind = event_type if node.id == old.id else ("FOLDER_MOVED" if node.is_directory else "FILE_MOVED")
        if node.id != old.id and os.path.dirname(previous) == os.path.dirname(node.relative_path):
            kind = "FOLDER_RENAMED" if node.is_directory else "FILE_RENAMED"
        _emit_tree_event(db, location, node, kind, now, previous=previous, source=source)
    db.flush()
    return dupe_ids | {old.id}


def _emit_tree_event(
    db: Session,
    location: NasLocation,
    node: NasNode,
    event_type: str,
    now: datetime,
    *,
    previous: str | None,
    source: str = RECON,
) -> None:
    reliable = source == LIVE
    signature = f"{event_type}|{node.size or 0}|{node.relative_path}"
    if node.last_event_key == signature:
        return
    node.last_event_key = signature
    node.last_activity = event_type
    _emit(
        db,
        location,
        node=node,
        event_type=event_type,
        file_name=node.name,
        relative_path=node.relative_path,
        full_path=node.full_path,
        previous_path=previous,
        is_directory=node.is_directory,
        file_size=node.size,
        sha256=node.sha256,
        detected_at=now,
        last_observed_at=node.last_seen_at if source == RECON else None,
        source=source,
        reliable=reliable,
        notes="" if reliable else RECON_NOTE,
    )


def _mark_missing(
    db: Session,
    location: NasLocation,
    node: NasNode,
    now: datetime,
    *,
    source: str,
    reliable: bool,
) -> None:
    event_type = "FOLDER_DELETED" if node.is_directory else "FILE_DELETED"
    signature = f"{event_type}|{node.path_key}"
    node.status = "missing"
    node.available = False
    observed = node.last_seen_at
    node.last_seen_at = now
    if node.last_event_key == signature:
        return
    node.last_event_key = signature
    node.last_activity = event_type
    note = "" if reliable else "The file was missing when the share was scanned. The deletion time was not observed."
    if node.is_directory and not reliable:
        note = "The folder was missing when the share was scanned. The deletion time was not observed."
    _emit(
        db,
        location,
        node=node,
        event_type=event_type,
        file_name=node.name,
        relative_path=node.relative_path,
        full_path=node.full_path,
        is_directory=node.is_directory,
        file_size=node.size,
        sha256=node.sha256,
        detected_at=now,
        last_observed_at=observed,
        source=source,
        reliable=reliable,
        notes=note,
    )


def _settle(db: Session, location: NasLocation, now: datetime, limit: int = 25) -> None:
    rows = (
        db.query(NasPending)
        .filter(NasPending.nas_id == location.id)
        .order_by(NasPending.detected_at.desc())
        .limit(limit)
        .all()
    )
    for row in rows:
        if not os.path.isfile(row.full_path):
            db.delete(row)
            continue
        if not _readable(row.full_path):
            row.stable_since = None
            continue
        try:
            size = os.path.getsize(row.full_path)
            mtime = os.stat(row.full_path).st_mtime
        except OSError:
            row.stable_since = None
            continue
        if size != row.last_size:
            row.last_size = size
            row.stable_since = None
            continue
        if row.stable_since is None:
            row.stable_since = now
            continue
        elapsed = (now - row.stable_since).total_seconds()
        if elapsed < location.stable_seconds:
            continue
        digest = _sha256(row.full_path)
        if digest is None:
            continue
        node = db.get(NasNode, row.node_id) if row.node_id else None
        if node is None:
            node = (
                db.query(NasNode)
                .filter(NasNode.nas_id == location.id, NasNode.path_key == row.path_key)
                .one_or_none()
            )
        if node is None:
            db.delete(row)
            continue
        previous_sha = node.sha256
        same_content = previous_sha == digest and node.size == size
        same_mtime = _mtime_close(node.mtime, mtime)
        if row.kind == "modified" and same_content and same_mtime:
            node.status = "present"
            node.available = True
            db.delete(row)
            continue
        if row.kind == "added":
            event_type = "FILE_ADDED"
        elif row.kind == "replaced":
            event_type = "FILE_REPLACED"
        else:
            event_type = "FILE_MODIFIED"
        reliable = row.source == LIVE
        signature = f"{event_type}|{size}|{digest}|{node.path_key}"
        observed = node.last_seen_at
        node.size = size
        node.mtime = mtime
        node.sha256 = digest
        node.status = "present"
        node.available = True
        node.last_seen_at = now
        if node.last_event_key == signature:
            db.delete(row)
            continue
        node.last_event_key = signature
        node.last_activity = event_type
        _emit(
            db,
            location,
            node=node,
            event_type=event_type,
            file_name=node.name,
            relative_path=node.relative_path,
            full_path=node.full_path,
            is_directory=False,
            file_size=size,
            sha256=digest,
            previous_sha256=previous_sha,
            detected_at=row.detected_at,
            last_observed_at=observed,
            copy_completed_at=now,
            source=row.source,
            reliable=reliable,
            notes="" if reliable else RECON_NOTE,
        )
        db.delete(row)


def _finish_counts(
    db: Session,
    location: NasLocation,
    generation: int,
    now: datetime,
    skipped: list[str],
    issues: list[tuple[str, str, str]] | None = None,
) -> None:
    files = (
        db.query(NasNode)
        .filter(
            NasNode.nas_id == location.id,
            NasNode.is_directory.is_(False),
            NasNode.status.in_(("present", "processing")),
        )
        .count()
    )
    folders = (
        db.query(NasNode)
        .filter(NasNode.nas_id == location.id, NasNode.is_directory.is_(True), NasNode.status != "missing")
        .count()
    )
    location.file_count = files
    location.folder_count = folders
    db.query(NasScanCheckpoint).filter(NasScanCheckpoint.nas_id == location.id).delete(synchronize_session=False)
    location.scan_generation = generation
    location.last_scan_at = now
    location.last_success_at = now
    recorded = issues or []
    db.query(NasAccessIssue).filter(NasAccessIssue.nas_id == location.id).delete(synchronize_session=False)
    for path, kind, message in recorded[:200]:
        db.add(
            NasAccessIssue(
                nas_id=location.id,
                full_path=path,
                kind=kind,
                message=message,
                recorded_at=now,
            )
        )
    permissions = sum(1 for _, kind, _ in recorded if kind == "permission")
    unreachable = len(recorded) - permissions
    if recorded:
        location.last_error = f"{permissions} permission errors, {unreachable} inaccessible folders"
    elif not str(location.last_error).startswith("Scan looked incomplete"):
        location.last_error = ""


def _emit(
    db: Session,
    location: NasLocation,
    *,
    node: NasNode | None,
    event_type: str,
    file_name: str,
    relative_path: str,
    full_path: str,
    is_directory: bool,
    detected_at: datetime,
    source: str,
    reliable: bool,
    notes: str,
    previous_path: str | None = None,
    file_size: int | None = None,
    sha256: str | None = None,
    previous_sha256: str | None = None,
    copy_completed_at: datetime | None = None,
    last_observed_at: datetime | None = None,
) -> None:
    user, computer = _host()
    received = utcnow()
    event_id = new_id()
    nas_queue.enqueue(
        {
            "id": event_id,
            "event_key": event_id,
            "nas_id": location.id,
            "node_id": node.id if node else None,
            "nas_name": location.name,
            "event_type": event_type,
            "file_name": file_name,
            "extension": "" if is_directory else extension_of(file_name),
            "relative_path": relative_path,
            "full_path": full_path,
            "previous_path": previous_path,
            "is_directory": is_directory,
            "file_size": file_size,
            "sha256": sha256,
            "previous_sha256": previous_sha256,
            "detected_at": detected_at.isoformat(),
            "last_observed_at": last_observed_at.isoformat() if last_observed_at else None,
            "copy_completed_at": copy_completed_at.isoformat() if copy_completed_at else None,
            "server_received_at": received.isoformat(),
            "event_source": source,
            "monitoring_reliable": reliable,
            "verification_status": "observed" if reliable else "reconstructed",
            "host_name": computer,
            "host_user": user,
            "notes": notes,
        }
    )


def _live_touch(db: Session, location: NasLocation, full_path: str, kind: str, now: datetime) -> None:
    if not under_root(location.unc_path, full_path):
        return
    name = os.path.basename(full_path)
    if ignored_name(name):
        return
    if os.path.isdir(full_path):
        if kind != "created":
            return
        by_key = _load_nodes(db, location.id)
        before = path_key(full_path) in by_key and by_key[path_key(full_path)].status != "missing"
        _remember_dir(db, location, by_key, full_path, now, location.scan_generation, fresh=None)
        node = by_key[path_key(full_path)]
        if not before:
            _emit_tree_event(db, location, node, "FOLDER_CREATED", now, previous=None, source=LIVE)
        return
    if not os.path.isfile(full_path):
        return
    by_key = _load_nodes(db, location.id)
    _upsert_file(
        db,
        location,
        by_key,
        full_path,
        now,
        location.scan_generation,
        baseline=False,
        source=LIVE,
    )


def _live_delete(db: Session, location: NasLocation, full_path: str, now: datetime) -> None:
    if ignored_name(os.path.basename(full_path)):
        return
    key = path_key(full_path)
    node = db.query(NasNode).filter(NasNode.nas_id == location.id, NasNode.path_key == key).one_or_none()
    if node is None or node.status == "missing":
        return
    db.query(NasPending).filter(NasPending.nas_id == location.id, NasPending.path_key == key).delete()
    was_directory = node.is_directory
    counted = node.status in {"present", "processing"}
    _mark_missing(db, location, node, now, source=LIVE, reliable=True)
    if counted:
        if was_directory:
            location.folder_count = max(0, location.folder_count - 1)
        else:
            location.file_count = max(0, location.file_count - 1)


def _live_move(db: Session, location: NasLocation, src: str, dest: str, now: datetime) -> None:
    if not under_root(location.unc_path, dest):
        _live_delete(db, location, src, now)
        return
    if not under_root(location.unc_path, src):
        _live_touch(db, location, dest, "created", now)
        return
    node = db.query(NasNode).filter(NasNode.nas_id == location.id, NasNode.path_key == path_key(src)).one_or_none()
    if node is None:
        _live_touch(db, location, dest, "created", now)
        return
    fresh = NasNode(
        id=new_id(),
        nas_id=location.id,
        name=os.path.basename(dest),
        relative_path=relative_of(location.unc_path, dest),
        full_path=dest,
        path_key=path_key(dest),
        is_directory=node.is_directory,
        size=node.size,
        mtime=node.mtime,
        parent_id=node.parent_id,
        status="present",
    )
    parent_rel = os.path.dirname(fresh.relative_path)
    if parent_rel:
        parent = (
            db.query(NasNode)
            .filter(NasNode.nas_id == location.id, NasNode.path_key == path_key(os.path.join(location.unc_path, parent_rel)))
            .one_or_none()
        )
        fresh.parent_id = parent.id if parent else None
    by_key = _load_nodes(db, location.id)
    by_key[fresh.path_key] = fresh
    db.add(fresh)
    db.flush()
    event_type = ("FOLDER" if node.is_directory else "FILE") + (
        "_RENAMED" if os.path.dirname(src) == os.path.dirname(dest) else "_MOVED"
    )
    _retarget(db, location, by_key, node, fresh, event_type, location.scan_generation, now, source=LIVE)
