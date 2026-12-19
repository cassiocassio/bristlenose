"""Researcher-wide preferences that the server resolves (docs/design-user-preferences.md).

A policy preference governs what leaves the machine (exports, what a connected agent
sees), so the server reads it, not the page. Anonymise is the first and only one.

Where it lives depends on who hosts the serve:

- **CLI and its browser SPA**: ``user_config_dir()/preferences.json``, read on every
  resolve, so every serve on the machine (one per study) sees a change at once.
- **The Mac app**: UserDefaults is the truth. The serve starts with it in
  ``BRISTLENOSE_MCP_ANONYMISE``, and the app pushes every change, and again on each
  fleet sync, to ``PUT /api/preferences`` (``set_host_anonymise``). A hosted serve never reads
  the file: the Mac passes the real ``HOME``, so a dev sidecar could otherwise find the
  researcher's CLI choice and obey it instead of the app's.

Not the instance database (``free-to-rebuild`` in the register) and not ``.env``
(it holds keys, and its writer truncates).
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
import tempfile
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from bristlenose.credentials import user_config_dir

logger = logging.getLogger(__name__)

#: The file's format. A file with a higher number is read for the keys this build
#: knows and never rewritten (docs/design-schema-evolution.md R7).
PREFERENCES_VERSION = 1

FILE_NAME = "preferences.json"
LOCK_NAME = ".preferences.json.lock"

_ANONYMISE = "anonymise"
_TRUTHY = {"1", "true", "yes", "on"}


#: The value the Mac app last pushed to this serve (``PUT /api/preferences``), or
#: ``None`` before the first push. Process-wide because grounding and the MCP tools
#: have no app to read it from; the Mac re-pushes on every fleet sync, so a serve
#: restart loses nothing.
_host_anonymise: bool | None = None

#: A study's old agent flag said on and the seed could not be written (unwritable
#: config directory, full disk, a newer build's file). Until a choice is stored, this
#: process withholds names rather than fall back to off and start sharing them.
_unseeded_on: bool = False


def carrier_overrides_file() -> bool:
    """On the CLI's serve, ``BRISTLENOSE_MCP_ANONYMISE`` in its environment wins over
    the file, so a change written there would not apply. Callers refuse it instead of
    reporting a switch that silently stays where it was."""
    return not _hosted() and os.environ.get("BRISTLENOSE_MCP_ANONYMISE") is not None


#: The ``revision`` of the push ``_host_anonymise`` came from. The app numbers its
#: pushes, and two PUTs can arrive out of order: an older one must not undo a newer.
_host_revision: int | None = None


def set_host_anonymise(value: bool | None, revision: int | None = None) -> bool:
    """Record the Mac app's Anonymise for this hosted serve (``None`` clears it).

    Returns False, changing nothing, for a push older than the one already applied,
    or one numbered the same that says otherwise. The same push again (a sync re-sends
    the current revision) is taken.
    """
    global _host_anonymise, _host_revision
    if revision is not None and _host_revision is not None:
        if revision < _host_revision:
            return False
        if revision == _host_revision:
            return value == _host_anonymise
    _host_anonymise = value
    if revision is not None:
        _host_revision = revision
    return True


def host_revision() -> int | None:
    """The number of the Mac push this hosted serve holds, or None before any."""
    return _host_revision


class PreferencesNotWritableError(Exception):
    """The file cannot be updated without losing what is in it."""


def preferences_path() -> Path:
    return user_config_dir() / FILE_NAME


def _hosted() -> bool:
    return os.environ.get("_BRISTLENOSE_HOSTED_BY_DESKTOP") == "1"


def _load() -> dict[str, Any] | None:
    """The file's contents: ``{}`` when there is none, ``None`` when it can't be trusted.

    Untrusted means unreadable, not JSON, not an object, a ``version`` that is not an
    integer, or a known key holding the wrong type.
    """
    path = preferences_path()
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return {}
    # UnicodeDecodeError is a ValueError: a file saved in another encoding is damaged,
    # not a reason for every export to fail.
    except (OSError, ValueError):
        logger.warning("preferences_unreadable path=%s", path, exc_info=True)
        return None
    try:
        data = json.loads(text)
    except (ValueError, RecursionError):
        logger.warning("preferences_unparsable path=%s", path)
        return None
    if (
        not isinstance(data, dict)
        or isinstance(data.get("version"), bool)
        or not isinstance(data.get("version", PREFERENCES_VERSION), int)
        or not isinstance(data.get(_ANONYMISE, False), bool)
    ):
        logger.warning("preferences_malformed path=%s", path)
        return None
    return data


def read_preferences() -> dict[str, Any] | None:
    """What is stored, as read now. ``{}`` for no file; ``None`` for a damaged one."""
    return _load()


#: The no-flock warning is said once per process, not on every write (Windows).
_warned_unlocked = False


@contextlib.contextmanager
def _exclusive(directory: Path) -> Iterator[None]:
    """Hold a kernel ``flock`` on ``LOCK_NAME`` for one read-modify-write, so a second
    writer (another serve, the CLI) reads only after the first has replaced the file.
    os.replace alone keeps a reader from half a file, not a writer from a stale one.
    Where there is no ``flock`` (Windows) or the folder can't hold one, it runs unlocked
    with a warning, as ``utils.study_lock`` does. The file is never written or removed.
    """
    global _warned_unlocked
    try:
        import fcntl
    except ImportError:
        if not _warned_unlocked:
            _warned_unlocked = True
            logger.warning("preferences_unlocked reason=no_flock")
        yield
        return
    try:
        fd = os.open(directory / LOCK_NAME, os.O_RDONLY | os.O_CREAT, 0o600)
    except OSError:
        logger.warning("preferences_unlocked path=%s", directory / LOCK_NAME, exc_info=True)
        yield
        return
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
        except OSError:
            logger.warning("preferences_unlocked path=%s", directory / LOCK_NAME, exc_info=True)
        yield
    finally:
        os.close(fd)


def write_preference(key: str, value: Any) -> None:
    """Store one preference, keeping every other key, atomically and owner-only.

    Raises ``PreferencesNotWritableError`` for a damaged file or one a newer build wrote:
    saving over either would lose what it holds.
    """
    _write(key, value, only_if_absent=False)


def _write(key: str, value: Any, *, only_if_absent: bool) -> bool:
    """The read-modify-write, under the lock. ``only_if_absent`` makes the check that
    nothing is stored part of the same locked operation, so a seed never lands on a
    choice another serve stored after the seed first looked. Returns whether it wrote.
    """
    path = preferences_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with _exclusive(path.parent):
        return _write_locked(path, key, value, only_if_absent)


def _write_locked(path: Path, key: str, value: Any, only_if_absent: bool) -> bool:
    data = _load()
    if data is None:
        raise PreferencesNotWritableError("the preferences file could not be read")
    if only_if_absent and key in data:
        return False
    if int(data.get("version", PREFERENCES_VERSION)) > PREFERENCES_VERSION:
        raise PreferencesNotWritableError("the preferences file was written by a newer Bristlenose")
    merged = {**data, "version": PREFERENCES_VERSION, key: value}
    # mkstemp creates the file 0600; os.replace keeps a reader from seeing half a file.
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".preferences-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(merged, handle, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
    return True


def resolve_anonymise(override: bool | None = None) -> bool:
    """Whether participant names are withheld, for this operation.

    In order: an explicit ``override`` (scripts, tests); on a hosted serve, the value
    the Mac last pushed; the Mac's start-time carrier ``BRISTLENOSE_MCP_ANONYMISE``
    when set, which wins both ways; a hosted serve with neither is off; the stored
    preference; off. A damaged file resolves as on:
    only someone who chose has a file, so it fails toward not sending names.
    """
    if override is not None:
        return override
    if _hosted() and _host_anonymise is not None:
        return _host_anonymise
    carrier = os.environ.get("BRISTLENOSE_MCP_ANONYMISE")
    if carrier is not None:
        return carrier.strip().lower() in _TRUTHY
    if _hosted():
        return False
    data = _load()
    if data is None:
        return True
    if _ANONYMISE not in data:
        return _unseeded_on
    return bool(data[_ANONYMISE])


def seed_anonymise_if_absent(*, project_flag: bool) -> bool:
    """Carry an old per-study agent flag into the global preference, once.

    Only ``True`` is ever seeded, and only while nothing is stored: a study with the
    flag off writes nothing, so a flagged study opened later still seeds, and a stored
    choice (on or off) always wins. Never on a hosted serve, whose truth is the Mac's.
    Returns whether it wrote.
    """
    if not project_flag or _hosted() or "BRISTLENOSE_MCP_ANONYMISE" in os.environ:
        return False
    data = _load()
    if data is None or _ANONYMISE in data:
        return False
    try:
        wrote = _write(_ANONYMISE, True, only_if_absent=True)
    except (PreferencesNotWritableError, OSError):
        global _unseeded_on
        _unseeded_on = True
        logger.warning(
            "preferences_seed_failed path=%s withholding_names_this_process=true",
            preferences_path(),
            exc_info=True,
        )
        return False
    if not wrote:
        return False
    logger.info(
        "preferences_seeded key=anonymise value=true reason=study_agent_flag path=%s",
        preferences_path(),
    )
    return True
