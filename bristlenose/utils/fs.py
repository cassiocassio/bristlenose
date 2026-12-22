"""Filesystem helpers — name-based filters, and cloud-materialisation support."""

from __future__ import annotations

import errno
import logging
import os
import sys
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path, PurePath

from bristlenose.utils.text import count_noun

logger = logging.getLogger(__name__)

# BSD/macOS `st_flags` bit meaning "this file has no data extents — the bytes
# live in the cloud and the kernel will fault them in on read." Defined in
# <sys/stat.h> as SF_DATALESS. Not present on Linux, hence the getattr guard
# in `is_dataless` — the CLI is first-class there and st_flags doesn't exist.
SF_DATALESS = 0x40000000

# Outer bound on a materialisation wait. NOT a probe timeout — this exists only
# so a dead provider (client quit, offline, quota full) fails with an honest
# message instead of hanging the run forever. Deliberately generous: a 1.3 GB
# interview on a domestic uplink is minutes, and measured behaviour is that a
# fetch can sit at zero bytes for 90s+ before it starts moving.
MATERIALISE_TIMEOUT_SECONDS = 30 * 60

# The bound for a provider that has already timed out once in this run. The
# 30 minutes above is per file, and a run reads many: stage 2 four at a time,
# stage 5 one at a time, so a stalled provider holding 20 recordings kept a run
# waiting 2.5 h (videos) or 10 h (audio) before those sessions failed. After
# the first timeout, later placeholders from the same provider wait this long
# instead. It must clear the measured 90 s+ a healthy fetch can sit at zero
# bytes; at 2 min, 20 stalled videos fail in ~38 min and 20 audio files in
# ~68 min. The read still starts, so the provider keeps fetching for the next
# run. Other providers keep the full bound. Only a run sets the budget
# (`cloud_fetch_budget`); serve's reads always get the full bound.
MATERIALISE_TRIPPED_TIMEOUT_SECONDS = 2 * 60


def display_path(path: PurePath) -> str:
    """A path the reader can paste: ``~/...`` on macOS and Linux, in full on Windows.

    cmd.exe has no ``~``, and gluing ``~/`` to a Windows relative path printed
    ``~/.config\\bristlenose\\.env`` (Windows 11 VM, 5 Oct 2026). The HF cache banner
    in ``preflight/whisper.py`` had the same bug with ``os.path.join("~", ...)``.
    """
    if sys.platform == "win32":
        return str(path)
    try:
        return "~/" + path.relative_to(Path.home()).as_posix()
    except ValueError:
        return str(path)


class StudyFolderGoneError(FileNotFoundError):
    """A study's ``.bristlenose`` folder is not where a writer expected it: the study was
    moved off the disk, its drive ejected, or its output folder set aside by a run."""


def make_study_dirs(folder: Path) -> None:
    """Create ``folder``, and its missing parents, only below a ``.bristlenose`` that exists.

    A server keeps its study's path, not the folder: when the study moves to another volume
    or its drive is ejected, ``mkdir(parents=True)`` recreates the old path, and the reattach
    then built an empty study there, which the Mac app followed (22 Dec 2026). So a writer
    under a study's output folder creates folders only inside the ``.bristlenose`` folder
    already on disk (which the study folder and its output folder hold), one level at a time:
    if the anchor goes mid-walk, the next ``mkdir`` fails rather than recreating it. Outside
    any ``.bristlenose`` folder, ``folder`` must already exist; nothing is created.

    Raises ``StudyFolderGoneError`` when the anchor is not there.
    """
    anchor = next((p for p in (folder, *folder.parents) if p.name == ".bristlenose"), folder)
    if not anchor.is_dir():
        raise StudyFolderGoneError(errno.ENOENT, "the study's folder is not on disk", str(anchor))
    current = anchor
    for part in folder.relative_to(anchor).parts:
        current = current / part
        try:
            current.mkdir()
        except FileExistsError:
            if not current.is_dir():
                raise
        except FileNotFoundError as exc:
            raise StudyFolderGoneError(errno.ENOENT, "the study's folder went", str(anchor)) from exc


def open_private(path: Path, flags: int) -> int:
    """``os.open`` for the ``.bristlenose/`` record files: mode 0o600, no symlinks.

    ``O_NOFOLLOW`` refuses a symlink planted at the target. It is POSIX-only —
    Windows has no such attribute, and naming it directly raised
    ``AttributeError`` on the first event write of every run there. On Windows
    the flag is dropped (a symlink there needs admin or Developer Mode to plant)
    and ``O_BINARY`` is added, without which ``os.open`` writes in text mode and
    turns each ``\\n`` into ``\\r\\n``. Callers write bytes, so the rest of the
    contract is the same on every platform.
    """
    flags |= getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
    return os.open(path, flags, 0o600)


def write_owner_only_text(path: Path, text: str, *, encoding: str = "utf-8") -> None:
    """Write ``text`` to ``path`` so that only its owner can read it, replacing what was there.

    Through a temporary file beside the target and an atomic replace, so a file an older run left
    at the umask default is replaced by a private one (opening an existing file with a mode does
    not change its mode) and a crash mid-write leaves the old file whole. Text mode, so line
    endings are the platform's, as ``Path.write_text`` has them.
    """
    tmp = path.with_name(f".{path.name}.tmp")
    try:
        with os.fdopen(
            open_private(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC), "w", encoding=encoding
        ) as fh:
            fh.write(text)
        replace_retrying(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


class CloudFetchTimeoutError(RuntimeError):
    """A dataless file did not materialise within `MATERIALISE_TIMEOUT_SECONDS`.

    Distinct from a probe failure on purpose: this means "the bytes never
    arrived", not "the file is corrupt". The two want opposite remedies from
    the researcher, so they must never share a message.
    """


class CloudFetchBudget:
    """One run's record of which providers have already timed out.

    Shared by every lane of a run (stage 2's ``asyncio.to_thread`` workers copy
    the context, so they hold the same object), hence the lock. Keyed by
    `cloud_provider_for`; a path no provider claims is its own key (``None``).
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._tripped: set[str | None] = set()

    def bound_for(self, provider: str | None, timeout: float) -> float:
        with self._lock:
            tripped = provider in self._tripped
        return min(timeout, MATERIALISE_TRIPPED_TIMEOUT_SECONDS) if tripped else timeout

    def trip(self, provider: str | None) -> bool:
        """Record a timeout for *provider*; True only the first time."""
        with self._lock:
            if provider in self._tripped:
                return False
            self._tripped.add(provider)
            return True


#: The running pipeline's budget, or None outside a run (serve, exports).
RUN_CLOUD_BUDGET: ContextVar[CloudFetchBudget | None] = ContextVar(
    "bristlenose_cloud_fetch_budget", default=None,
)


@contextmanager
def cloud_fetch_budget() -> Iterator[CloudFetchBudget]:
    """Give the reads inside this block one shared per-provider budget."""
    budget = CloudFetchBudget()
    token = RUN_CLOUD_BUDGET.set(budget)
    try:
        yield budget
    finally:
        RUN_CLOUD_BUDGET.reset(token)


def is_os_metadata(path: Path) -> bool:
    """True for OS-created metadata files that scanners should skip.

    Most importantly, AppleDouble sidecars (``._<name>``) which macOS Finder
    creates when copying files to filesystems that can't store xattrs/resource
    forks natively (ExFAT, FAT32, SMB shares, some NFS exports). They share the
    same extension as the user file they shadow, so an extension-based scanner
    will happily try to decode `._foo.mp4` as a video or `._s1.txt` as a
    transcript — both fail (binary blob, not the format the extension claims).

    Also filters ``.DS_Store`` for symmetry with Finder, and Office's owner
    files (``~$<name>.docx``): while a document is open Word writes one beside
    it, a few hundred bytes naming who has it open, wearing the document's
    extension, and discovery made a session of it (R120).
    """
    name = path.name
    return name.startswith(("._", "~$")) or name == ".DS_Store"


#: The per-run state directory, written inside every output dir.
STATE_DIR_NAME = ".bristlenose"

#: Files Bristlenose writes for itself. Exact names, because these are ours by
#: construction — a researcher's recording is never called `run.pid`.
_ARTEFACT_NAMES = frozenset(
    {
        "pipeline-events.jsonl",
        "llm-calls.jsonl",
        "pii_summary.txt",
        "run.pid",
        "bristlenose.log",
        "bristlenose.db",
        "manifest.json",
        "study.json",
        "bristlenose-study.txt",
    }
)

#: SQLite's WAL companions — `bristlenose.db-wal`, `bristlenose.db-shm`.
_ARTEFACT_PREFIXES = ("bristlenose.db-",)


def is_bristlenose_artefact(path: Path) -> bool:
    """True for files and directories Bristlenose wrote for its own use.

    Sibling of :func:`is_os_metadata`, and the same argument: a scanner walking a
    user's folder must not report *our* detritus as *their* problem. `s01_ingest`
    already declines to descend into ``bristlenose-output``, which covers the
    default layout; this covers the rest — ``--output`` pointing at some other
    directory inside the input folder, or artefacts copied about by hand.

    The justification is the plain one and it is enough: this is noise the
    researcher did not create and cannot act on, and it crowds out the refusals
    that are genuinely theirs — four of nine files in one observed case.

    (An earlier draft of this docstring claimed ``pii_summary.txt`` would be
    *ingested as a transcript* because it is a ``.txt``. That is wrong and worth
    recording so nobody re-derives it: `classify_file` accepts audio, video,
    ``.srt``, ``.vtt`` and ``.docx`` — **not** ``.txt``. A loose
    ``pii_summary.txt`` is declined like any other unknown extension. It is
    still better not to name a re-identification key in a diagnostic the user
    may paste into a support thread, but that is a mild point, not the alarming
    one it was written as.)

    Matches by name rather than by location deliberately — the point is that
    these are ours wherever they turn up.
    """
    name = path.name
    if name == STATE_DIR_NAME:
        return True
    if name in _ARTEFACT_NAMES:
        return True
    return name.startswith(_ARTEFACT_PREFIXES)


def is_dataless(path: Path) -> bool:
    """True if `path` is a cloud placeholder with no bytes on disk.

    Covers every File Provider — iCloud Drive, OneDrive/SharePoint, Dropbox,
    Google Drive, Box — because "dataless" is a filesystem-level concept, not
    an iCloud one. Verified against a real Dropbox placeholder on 29 Jul 2026.

    Always False on Linux (no `st_flags`), which is correct: cloud clients
    there don't present dataless placeholders to POSIX.
    """
    try:
        st = os.stat(path)
    except OSError:
        return False
    return bool(getattr(st, "st_flags", 0) & SF_DATALESS)


def cloud_provider_for(path: Path) -> str | None:
    """Human-readable provider name for a cloud-backed path, else None.

    Structural rather than an allowlist: everything under
    `~/Library/CloudStorage/` *is* File Provider storage by definition, so any
    provider — including ones added later — resolves without a code change.
    The folder is named `<Provider>-<account>` (`GoogleDrive-a@b.com`,
    `OneDrive-Acme Corp`, `Box-Box`), and we want the family for a status line,
    not the account.
    """
    parts = path.resolve().parts if path.is_absolute() else Path(path).parts
    for i, part in enumerate(parts):
        if part == "Mobile Documents":
            return "iCloud Drive"
        if part == "CloudStorage" and i + 1 < len(parts):
            stem = parts[i + 1].split("-", 1)[0]
            return {
                "GoogleDrive": "Google Drive",
                "OneDrive": "OneDrive",
                "Dropbox": "Dropbox",
                "Box": "Box",
                "ProtonDrive": "Proton Drive",
            }.get(stem, stem or None)
    return None


def ensure_materialised(
    path: Path,
    timeout: float | None = None,
    on_wait: Callable[[Path, str | None], None] | None = None,
) -> bool:
    """Fault a cloud placeholder into local storage before anything reads it.

    Returns True if a fetch was actually waited on, False if the file was
    already resident (the overwhelmingly common case — one `stat`, no I/O).

    **The blocking read IS the trigger.** There is no Python API to request
    materialisation; opening the file and reading a byte is what makes the
    File Provider fetch it. So this doesn't avoid the blocking read — it moves
    it somewhere deliberate, off the 30s probe budget that was never meant to
    cover a download. See `docs/design-project-storage.md` §3 for the
    reproduction that motivated this.

    The read runs on a thread so the caller can bound it. No progress is
    reported because none is observable: providers stage the download and swap
    the file in atomically, so `st_blocks` reads 0 until it reads 100%.

    Raises `CloudFetchTimeoutError` if the bytes never arrive — deliberately NOT a
    probe error, because "still downloading" and "corrupt file" want opposite
    remedies from the researcher.

    *timeout* defaults to `MATERIALISE_TIMEOUT_SECONDS`, shortened to
    `MATERIALISE_TRIPPED_TIMEOUT_SECONDS` inside a run whose budget has already
    seen this provider time out.
    """
    if not is_dataless(path):
        return False

    provider = cloud_provider_for(path)
    budget = RUN_CLOUD_BUDGET.get()
    if timeout is None:
        timeout = MATERIALISE_TIMEOUT_SECONDS
    if budget is not None:
        timeout = budget.bound_for(provider, timeout)
    logger.info(
        "cloud_fetch_start | file=%s | provider=%s | size_bytes=%s | bound_s=%d",
        path.name, provider or "unknown", path.stat().st_size, timeout,
    )
    if on_wait is not None:
        on_wait(path, provider)

    def _touch() -> None:
        with open(path, "rb") as fh:
            fh.read(1)

    worker = threading.Thread(target=_touch, daemon=True, name="cloud-fetch")
    worker.start()
    worker.join(timeout)

    if worker.is_alive():
        # Daemon thread is abandoned deliberately — it's parked in a kernel
        # read we can't interrupt, and the process will exit around it.
        if budget is not None and budget.trip(provider):
            logger.warning(
                "cloud_fetch_budget_tripped | provider=%s | later files from it "
                "wait %d s in this run",
                provider or "unknown", MATERIALISE_TRIPPED_TIMEOUT_SECONDS,
            )
        minutes = int(timeout // 60)
        waited = (
            count_noun(minutes, "minute") if minutes else count_noun(int(timeout), "second")
        )
        raise CloudFetchTimeoutError(
            f"{path.name} was still being fetched from "
            f"{provider or 'the cloud'} after {waited}"
        )

    logger.info("cloud_fetch_done | file=%s | provider=%s", path.name, provider or "unknown")
    return True


def replace_retrying(src: str | os.PathLike[str], dst: str | os.PathLike[str],
                     attempts: int = 20, delay: float = 0.05) -> None:
    """``os.replace``, retried briefly when the target is momentarily held.

    On Windows a rename onto a file another thread has open for reading fails
    with "access denied" until that reader closes it. The report server reads
    ``sessions.json`` and ``study.json`` on every import, so a run writing them
    while a server is live can meet one (measured on CI, 16 Oct 2026). On macOS
    and Linux the rename never waits for a reader, so the retry never runs.
    """
    for attempt in range(attempts):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if attempt == attempts - 1:
                raise
            time.sleep(delay)

