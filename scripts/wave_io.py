"""The one safe way to change the backlog file. Everything that writes docs/private/100days.md goes through here.

The file is hand-edited, outside git, and also written by other Claude sessions and by the board sync, so this is the
only place where a mistake loses the owner's work. The rules:

* Bytes in, bytes out. Nothing is decoded and re-encoded, so no line ending, byte-order mark or character changes.
* Never through a symlink, never from or to anything over the size cap.
* One lock for every writer in this process; the lock covers read, change, check and replace.
* A dated backup of exactly the bytes read, verified, BEFORE every write. The backup folder is ours, with a name pattern
  that cannot match the owner's own hand-made `100days.md.pre-*` files.
* The new file is written beside the real one (same folder, so the replace is atomic), with the original's permissions,
  fsynced, and checked once more against the file on disk immediately before it replaces it: if anything changed in the
  meantime, nothing is written and the caller is told. The window that remains is the few microseconds between that last
  check and the replace; no mechanism closes it for an editor that does not take our lock, and this module does not
  pretend to.
* A failed or killed write leaves the original in place. A leftover temp file is removed on the next run.

`mutate` is a function from the bytes read to the bytes to write; it raises `wave_lib.Refusal` to say no.
"""

from __future__ import annotations

import hashlib
import os
import re
import stat
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import wave_lib
from wave_lib import MAX_FILE_BYTES, Refusal

LOCK = threading.Lock()
_BACKUP_NAME = re.compile(r"^100days-(\d{8})T(\d{6})Z-([0-9a-f]{8})\.md$")
_TEMP_GLOB = ".{name}.*.wave.tmp"
DEFAULT_BACKUP_DIR = Path.home() / "bristlenose-home" / "backups" / "100days"     # private (0700 parent), outside the repo
KEEP_NEWEST = 50                 # backups kept regardless of age
KEEP_DAYS = 60                   # and the newest of each London day this far back
STALE_TEMP_SECONDS = 3600


@dataclass(frozen=True)
class Written:
    changed: bool
    before_sha: str
    after_sha: str
    backup: Path | None


def _sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def _sig(st: os.stat_result) -> tuple[int, int, int]:
    return (st.st_ino, st.st_size, st.st_mtime_ns)


def _read(path: Path) -> tuple[bytes, os.stat_result]:
    """Read the file's bytes without following a symlink, and the stat of the very file read."""
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        raise Refusal("file_missing") from None
    if stat.S_ISLNK(st.st_mode):
        raise Refusal("symlink")
    if not stat.S_ISREG(st.st_mode):
        raise Refusal("not_a_file")
    if st.st_size > MAX_FILE_BYTES:
        raise Refusal("file_too_large")
    try:
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    except OSError:
        raise Refusal("unreadable") from None
    try:
        fst = os.fstat(fd)
        with os.fdopen(fd, "rb", closefd=False) as fh:
            data = fh.read(MAX_FILE_BYTES + 1)
    finally:
        os.close(fd)
    if len(data) > MAX_FILE_BYTES:
        raise Refusal("file_too_large")
    return data, fst


def _fsync_dir(d: Path) -> None:
    try:
        fd = os.open(d, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)


def _london_day(ts: datetime) -> str:
    from zoneinfo import ZoneInfo  # noqa: PLC0415,I001 - here, so a machine without tzdata can still import this module

    return ts.astimezone(ZoneInfo("Europe/London")).strftime("%Y-%m-%d")


def _write_backup(backup_dir: Path, data: bytes, now: datetime) -> Path:
    backup_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    sha8 = _sha(data)[:8]
    name = f"100days-{now.astimezone(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}-{sha8}.md"
    dest = backup_dir / name
    tmp = backup_dir / f".{name}.{os.getpid()}.tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0), 0o600)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        if tmp.read_bytes() != data:                      # verified against the bytes just read, before anything else happens
            raise Refusal("backup_failed")
        os.replace(tmp, dest)
    except BaseException:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise
    _fsync_dir(backup_dir)
    return dest


def prune_backups(backup_dir: Path, now: datetime) -> None:
    """Keep the newest KEEP_NEWEST backups, plus the newest of each London day for KEEP_DAYS. Only files that match our
    own name pattern are ever considered."""
    if not backup_dir.is_dir():
        return
    mine = []
    for p in backup_dir.iterdir():
        m = _BACKUP_NAME.match(p.name)
        if m and p.is_file() and not p.is_symlink():
            mine.append((m.group(1) + m.group(2), p))
    mine.sort(reverse=True)
    keep = {p for _, p in mine[:KEEP_NEWEST]}
    seen_days: set[str] = set()
    cutoff = now.timestamp() - KEEP_DAYS * 86400
    for stamp, p in mine:
        ts = datetime.strptime(stamp, "%Y%m%d%H%M%S").replace(tzinfo=timezone.utc)
        if ts.timestamp() < cutoff:
            continue
        day = _london_day(ts)
        if day not in seen_days:
            seen_days.add(day)
            keep.add(p)
    for _, p in mine:
        if p not in keep:
            try:
                p.unlink()
            except OSError:
                pass


def _clear_stale_temps(target: Path) -> None:
    now = time.time()
    for p in target.parent.glob(_TEMP_GLOB.format(name=target.name)):
        try:
            if p.is_file() and not p.is_symlink() and now - p.stat().st_mtime > STALE_TEMP_SECONDS:
                p.unlink()
        except OSError:
            pass


def safe_write(
    path: Path,
    mutate: Callable[[bytes], bytes],
    *,
    backup_dir: Path,
    forbid: Path | None = None,
    now: datetime | None = None,
    max_delta: int | None = 64,
) -> Written:
    """Apply `mutate` to the file at `path` and write the result, or write nothing.

    `forbid` is for tests: refuse if `path` is that same file, so a test run can never reach the real backlog.
    `max_delta` is the most the file may grow or shrink in bytes (a marker is a few; None for a caller whose job is a
    larger edit, such as the board sync striking through many lines)."""
    path = Path(path)
    now = now or datetime.now(timezone.utc)
    if forbid is not None and path.exists() and forbid.exists() and os.path.samefile(path, forbid):
        raise Refusal("forbidden_target")
    with LOCK:
        _clear_stale_temps(path)
        data, st = _read(path)
        wave_lib.check_input(data)
        new = mutate(data)
        if new == data:
            return Written(False, _sha(data), _sha(data), None)
        if len(new) > MAX_FILE_BYTES or (max_delta is not None and abs(len(new) - len(data)) > max_delta):
            raise Refusal("internal_size_change")
        backup = _write_backup(backup_dir, data, now)
        prune_backups(backup_dir, now)
        mode = stat.S_IMODE(st.st_mode)
        tmp = path.parent / f".{path.name}.{os.getpid()}.{threading.get_ident()}.wave.tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o600)
        try:
            with os.fdopen(fd, "wb") as fh:
                if hasattr(os, "fchmod"):
                    os.fchmod(fh.fileno(), mode)
                fh.write(new)
                fh.flush()
                os.fsync(fh.fileno())
            again, st2 = _read(path)                                              # the last look before the swap
            if again != data or _sig(st2) != _sig(st):
                raise Refusal("file_changed")
            os.replace(tmp, path)
        except BaseException:
            try:
                tmp.unlink()
            except OSError:
                pass
            raise
        _fsync_dir(path.parent)
        return Written(True, _sha(data), _sha(new), backup)


def lines_of(text: str) -> list[str]:
    """Lines with their line endings kept, split on LF only, like reading a file in binary mode."""
    parts = text.split("\n")
    out = [p + "\n" for p in parts[:-1]]
    if parts[-1]:
        out.append(parts[-1])
    return out


def rewrite(path: Path, transform: Callable[[str], tuple[str, int]], *, backup_dir: Path | None = None) -> int:
    """For scripts that edit many lines at once (the board sync): `transform` takes the file's text as it is NOW and
    returns (new text, number of changes). It runs inside the lock on freshly read bytes, so a change made by someone
    else since the script started cannot be written back over. Returns the number of changes."""
    n = [0]

    def mutate(data: bytes) -> bytes:
        new, n[0] = transform(data.decode("utf-8"))
        return new.encode("utf-8")

    safe_write(Path(path), mutate, backup_dir=backup_dir or DEFAULT_BACKUP_DIR, max_delta=None)
    return n[0]
