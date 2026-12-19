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
  meantime, nothing is written and the caller is told. Two writers that both take our file lock (the server and the board
  sync, in separate processes) cannot overlap at all. An editor that does not take the lock can still save between that
  last check and the replace (the time to read and compare the file, a millisecond or so): its save is then replaced by
  ours. No mechanism closes that for a program that ignores the lock, and this module does not pretend to.
* What it does do about a program that already has the file open for writing: after the replace it reads the old file
  once more through the descriptor it first read from. If that program wrote into it in the meantime, those bytes are
  saved to a rescue file in the backup folder and the caller gets `file_changed_late`, so nothing is lost silently.
* Not kept across the replace: extended attributes (Finder tags), ACLs and the creation date belong to the old file.
  A file with more than one hard link is refused rather than split.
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
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

try:
    import fcntl
except ImportError:       # Windows: the lock and the full fsync are the Mac's
    fcntl = None

import wave_lib
from wave_lib import MAX_FILE_BYTES, Refusal

LOCK = threading.Lock()
_BACKUP_NAME = re.compile(r"^100days-(\d{8})T(\d{6})Z-([0-9a-f]{8})\.md$")
_TEMP_GLOB = ".{name}.*.wave.tmp"
DEFAULT_BACKUP_DIR = Path.home() / "bristlenose-home" / "backups" / "100days"     # private (0700 parent), outside the repo
KEEP_NEWEST = 50                 # backups kept regardless of age
KEEP_DAYS = 60                   # and the newest of each London day this far back
STALE_TEMP_SECONDS = 3600
LOCK_WAIT_SECONDS = 15           # a hung writer must not hold every other one for ever
LATE_WAIT_SECONDS = 0.25         # how long after the swap we look for a save that was still in flight into the old file


def backup_dir_for(path: Path) -> Path:
    """Backups of one file live in a folder of their own, so a trial copy's writes can never push the real file's out."""
    key = hashlib.sha256(os.path.realpath(str(path)).encode("utf-8", "surrogateescape")).hexdigest()[:8]
    return DEFAULT_BACKUP_DIR / f"for-{key}"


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


def _fsync(fd: int) -> None:
    """Flush to the disk. On a Mac plain fsync only reaches the drive's cache, so ask for the full flush where it exists."""
    if fcntl is not None and hasattr(fcntl, "F_FULLFSYNC"):
        try:
            fcntl.fcntl(fd, fcntl.F_FULLFSYNC)
        except OSError:
            pass
    os.fsync(fd)                                          # always, too: it is the call that reports a failed write


def _read(path: Path) -> tuple[bytes, os.stat_result]:
    data, st, fd = _read_fd(path)
    os.close(fd)
    return data, st


def _read_fd(path: Path) -> tuple[bytes, os.stat_result, int]:
    """Read the file's bytes without following a symlink; also the stat of the very file read and the descriptor, which
    the caller closes (a writer that holds this file open is detected through it after a replace)."""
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
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
    except OSError:
        raise Refusal("unreadable") from None
    try:
        fst = os.fstat(fd)
        if not stat.S_ISREG(fst.st_mode):             # swapped for a pipe or device between the lstat and the open
            raise Refusal("not_a_file")
        with os.fdopen(fd, "rb", closefd=False) as fh:
            data = fh.read(MAX_FILE_BYTES + 1)
    except BaseException:
        os.close(fd)
        raise
    if len(data) > MAX_FILE_BYTES:
        os.close(fd)
        raise Refusal("file_too_large")
    return data, fst, fd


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
        try:
            os.close(fd)
        except OSError:
            pass


def _london_day(ts: datetime) -> str:
    try:
        from zoneinfo import ZoneInfo  # noqa: PLC0415,I001 - here, so a machine without tzdata can still import this module

        return ts.astimezone(ZoneInfo("Europe/London")).strftime("%Y-%m-%d")
    except Exception:  # noqa: BLE001 - no tz database: the UTC day is close enough for choosing which backups to keep
        return ts.astimezone(timezone.utc).strftime("%Y-%m-%d")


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
            _fsync(fh.fileno())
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


def prune_backups(backup_dir: Path, now: datetime, keep_also: Path | None = None) -> None:
    """Keep the newest KEEP_NEWEST backups, plus the oldest and the newest of each London day for KEEP_DAYS (the oldest
    is the file as it stood before that day's first write, so hand edits made overnight exist in some backup), plus
    `keep_also`. Only files that match our own name pattern are ever considered; a name that matches it but is not a real
    date is not ours and is left alone."""
    if not backup_dir.is_dir():
        return
    mine = []
    for p in backup_dir.iterdir():
        m = _BACKUP_NAME.match(p.name)
        if m and p.is_file() and not p.is_symlink():
            mine.append((m.group(1) + m.group(2), p))
    mine.sort(reverse=True)
    keep = {p for _, p in mine[:KEEP_NEWEST]}
    if keep_also is not None:
        keep.add(keep_also)
    cutoff = now.timestamp() - KEEP_DAYS * 86400
    dated = []
    for stamp, p in mine:
        try:
            ts = datetime.strptime(stamp, "%Y%m%d%H%M%S").replace(tzinfo=timezone.utc)
        except ValueError:
            continue
        dated.append((ts, p))
    mine = [(stamp, p) for stamp, p in mine if any(p == q for _, q in dated)]
    by_day: dict[str, list[Path]] = {}
    for ts, p in dated:                                   # newest first
        if ts.timestamp() >= cutoff:
            by_day.setdefault(_london_day(ts), []).append(p)
    for paths in by_day.values():
        keep.add(paths[0])
        keep.add(paths[-1])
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
    with LOCK, _file_lock(backup_dir):
        _clear_stale_temps(path)
        data, st, rfd = _read_fd(path)
        try:
            return _write(path, mutate, data, st, rfd, backup_dir, now, max_delta)
        finally:
            os.close(rfd)


@contextmanager
def _file_lock(backup_dir: Path):
    """One writer at a time across processes too (the server and the board sync): an flock on a file beside the backup folder."""
    if fcntl is None:
        yield
        return
    lock_dir = backup_dir.parent                          # beside the backup folder, so that folder holds only backups
    lock_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd = os.open(lock_dir / ".wave.lock", os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o600)
    try:
        deadline = time.monotonic() + LOCK_WAIT_SECONDS
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                if time.monotonic() > deadline:
                    raise Refusal("busy") from None
                time.sleep(0.05)
        yield
    finally:
        os.close(fd)                                      # closing releases the lock


def _write(path, mutate, data, st, rfd, backup_dir, now, max_delta) -> Written:
    wave_lib.check_input(data)
    if st.st_nlink > 1:
        raise Refusal("hard_linked")
    new = mutate(data)
    if new == data:
        return Written(False, _sha(data), _sha(data), None)
    if len(new) > MAX_FILE_BYTES or (max_delta is not None and abs(len(new) - len(data)) > max_delta):
        raise Refusal("internal_size_change")
    backup = _write_backup(backup_dir, data, now)
    prune_backups(backup_dir, now, keep_also=backup)
    mode = stat.S_IMODE(st.st_mode)
    tmp = path.parent / f".{path.name}.{os.getpid()}.{threading.get_ident()}.wave.tmp"
    try:
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o600)
    except OSError:
        raise Refusal("write_failed") from None          # a read-only folder, a full disk: said plainly, nothing written
    try:
        try:
            with os.fdopen(fd, "wb") as fh:
                if hasattr(os, "fchmod"):
                    os.fchmod(fh.fileno(), mode)
                fh.write(new)
                fh.flush()
                _fsync(fh.fileno())
        except OSError:
            raise Refusal("write_failed") from None
        again, st2 = _read(path)                                              # the last look before the swap
        if again != data or _sig(st2) != _sig(st):
            raise Refusal("file_changed")
        try:
            os.replace(tmp, path)                                             # a locked file (uchg) fails here, with the old one intact
        except OSError:
            raise Refusal("write_failed") from None
        late = _late_write(rfd, data)
        if late is not None:
            raise Refusal(_save_late(backup_dir, late, now))
    except BaseException:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise
    _fsync_dir(path.parent)
    return Written(True, _sha(data), _sha(new), backup)


def _save_late(backup_dir: Path, late: bytes, now: datetime) -> str:
    """Keep the bytes a program wrote into the old file after our read. 0600, never over an existing file, flushed.
    The code says whether they are safe: if even this fails, say so, because the marker is written and those bytes are not."""
    name = f"100days-LATE-{now.astimezone(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}-{_sha(late)[:8]}.md"
    try:
        fd = os.open(backup_dir / name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o600)
        with os.fdopen(fd, "wb") as fh:
            fh.write(late)
            fh.flush()
            _fsync(fh.fileno())
    except FileExistsError:
        return "file_changed_late"                       # the same bytes were already kept
    except OSError:
        return "file_changed_late_lost"
    return "file_changed_late"


def _late_write(rfd: int, data: bytes) -> bytes | None:
    """After the replace, read the old file again through the descriptor we first read it with. A program that had it
    open for writing and wrote after our read has written into this old file, which no longer has a name: those bytes
    are returned so they can be saved. None when it is what we read."""
    time.sleep(LATE_WAIT_SECONDS)                         # let an editor that was mid-save finish its write
    try:
        os.lseek(rfd, 0, os.SEEK_SET)
        chunks, total = [], 0
        while True:
            c = os.read(rfd, 1 << 20)
            if not c:
                break
            chunks.append(c)
            total += len(c)
            if total > MAX_FILE_BYTES + 1:
                break
    except OSError:
        return None
    now = b"".join(chunks)
    return None if now == data else now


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

    safe_write(Path(path), mutate, backup_dir=backup_dir or backup_dir_for(path), max_delta=None)
    return n[0]
