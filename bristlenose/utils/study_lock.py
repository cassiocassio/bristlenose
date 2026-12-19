"""One lock per study output: a run holds it shared, a Delete Session exclusive.

A kernel ``flock`` on ``.<output name>.lock`` beside the output folder, so a Re-analyse's
stash, which renames the output folder, never moves it. The file is created once, never
written to and never removed: the lock is the kernel's, released when its holder closes the
file or dies, so no holder is ever found dead or stale by reading anything (found by review,
19 Dec 2026, of a claim file built from existence and process ids).

Where ``flock`` is missing (Windows) or the folder can't hold one (a network share, a
read-only folder), it runs unlocked with a warning, as ``output_backup._settling`` does.
"""

from __future__ import annotations

import contextlib
import logging
import os
import time
from collections.abc import Iterator
from pathlib import Path

logger = logging.getLogger(__name__)

_POLL_S = 0.02

#: Shared holds this process keeps until it exits, by lock path.
_held: dict[str, int] = {}
_warned: set[str] = set()


def lock_path(output_dir: Path) -> Path:
    """Beside the output folder as it really is: every alias of one tree shares one lock.

    ``run --output /disk/out`` and a delete through ``/study/bristlenose-output``, a link
    to it, took two different locks and excluded nothing (found by review, 19 Dec 2026).
    """
    real = output_dir.resolve()
    return real.parent / f".{real.name}.lock"


def _unlocked(path: Path, exc: BaseException | str) -> None:
    if str(path) not in _warned:
        _warned.add(str(path))
        logger.warning("no study lock on %s (%s)", path, exc)


def _open(path: Path) -> int | None:
    try:
        import fcntl  # noqa: F401
    except ImportError:
        _unlocked(path, "no flock on this platform")
        return None
    try:
        return os.open(path, os.O_RDONLY | os.O_CREAT, 0o644)
    except OSError as exc:
        _unlocked(path, exc)
        return None


def _take(fd: int, path: Path, shared: bool, wait: float) -> bool | None:
    """True when taken, False on contention past ``wait``, None when it can't be locked."""
    import fcntl

    mode = (fcntl.LOCK_SH if shared else fcntl.LOCK_EX) | fcntl.LOCK_NB
    deadline = time.monotonic() + wait
    while True:
        try:
            fcntl.flock(fd, mode)
            return True
        except BlockingIOError:
            if time.monotonic() >= deadline:
                return False
            time.sleep(_POLL_S)
        except OSError as exc:
            _unlocked(path, exc)
            return None


@contextlib.contextmanager
def _scoped(output_dir: Path, wait: float, *, shared: bool) -> Iterator[bool]:
    path = lock_path(output_dir)
    fd = _open(path)
    if fd is None:
        yield True
        return
    try:
        yield _take(fd, path, shared=shared, wait=wait) is not False
    finally:
        os.close(fd)


def exclusive(output_dir: Path, wait: float) -> contextlib.AbstractContextManager[bool]:
    """Hold the study's lock exclusively; yields False if another holder outlasts ``wait``."""
    return _scoped(output_dir, wait, shared=False)


def shared(output_dir: Path, wait: float) -> contextlib.AbstractContextManager[bool]:
    """Hold the study's lock shared for a block (a serve's import); False past ``wait``."""
    return _scoped(output_dir, wait, shared=True)


def hold_shared_for_process(output_dir: Path, wait: float) -> bool:
    """Hold the study's lock shared until this process exits; False if a delete outlasts ``wait``."""
    path = lock_path(output_dir)
    key = str(path.absolute())
    if key in _held:
        return True
    fd = _open(path)
    if fd is None:
        return True
    got = _take(fd, path, shared=True, wait=wait)
    if got is not True:
        os.close(fd)
        return got is None
    _held[key] = fd
    return True


def drop_shared(output_dir: Path) -> None:
    """Let go of this process's shared hold: only a run's retake around a recovery."""
    fd = _held.pop(str(lock_path(output_dir).absolute()), None)
    if fd is not None:
        os.close(fd)


def release_all() -> None:
    """Drop every shared hold this process keeps. For tests, which run many studies in one."""
    for key in list(_held):
        os.close(_held.pop(key))
