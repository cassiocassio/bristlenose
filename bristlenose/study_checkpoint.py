"""Provider-neutral report checkpoint primitives; not automatic access enforcement.

Opt-in only. Callers supply a coherent, quiescent producer staging tree and its
explicit file inventory. study_inventory supplies an opt-in cooperating-producer
pilot; no automatic lifecycle or UI activation is enabled. A validated checkpoint
is a complete COPIED version, never a grant to edit the synced original.
"""
from __future__ import annotations

import contextvars
import hashlib
import json
import math
import os
import queue
import re
import shutil
import sqlite3
import stat
import tempfile
import threading
import time
import unicodedata
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager, closing, nullcontext
from datetime import datetime
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING, Annotated, Literal, TypeVar
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from bristlenose.utils.fs import (
    MATERIALISE_TIMEOUT_SECONDS,
    ensure_materialised,
    open_private,
    replace_retrying,
)

if TYPE_CHECKING:
    from bristlenose.study_checkpoint_state import ObservationStore

RECORD_NAME = "report-checkpoint.json"
DATA_DIR = "checkpoints"
HISTORY_DIR = "records"
MAX_HISTORY_RECORDS = 256
MAX_HISTORY_BYTES = 16 * 1024 * 1024
MAX_RECORD_BYTES = 1024 * 1024
MAX_FILE_BYTES = 256 * 1024 * 1024
MAX_TOTAL_BYTES = 512 * 1024 * 1024
MAX_FILES = 4096
READ_TIMEOUT = float(MATERIALISE_TIMEOUT_SECONDS)
T = TypeVar("T")
Digest = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]


class CheckpointError(RuntimeError):
    """Internal reason, deliberately not new user-facing copy or cloud state."""
    def __init__(self, reason: str) -> None:
        self.reason = reason
        super().__init__(reason)


def _uuid(value: str) -> str:
    if str(UUID(value)) != value:
        raise ValueError("expected canonical UUID")
    return value


def _relative(value: str) -> str:
    parts = value.split("/")
    if (not value or "\\" in value or ":" in value or "\x00" in value
            or any(p in {"", ".", ".."} or p.endswith((" ", ".")) for p in parts)
            or PurePosixPath(value).is_absolute()):
        raise ValueError("expected safe relative path")
    for part in parts:
        if any(ord(c) < 32 for c in part) or re.fullmatch(
            r"(?i)(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\..*)?", part,
        ):
            raise ValueError("nonportable path")
    return value


class CheckpointFile(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    path: str
    size: Annotated[int, Field(ge=0, le=MAX_FILE_BYTES)]
    sha256: Digest
    kind: Literal["database", "report"]

    _safe_path = field_validator("path")(_relative)


class ReportCheckpoint(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    schema_version: int = Field(alias="schema")
    study_id: str
    checkpoint_id: str
    previous_checkpoint_id: str | None
    machine_id: Annotated[str, Field(min_length=1, max_length=200)]
    machine_name: Annotated[str, Field(max_length=200)] | None = None
    completed_at: str
    run_id: Annotated[str, Field(max_length=200)] | None = None
    files: Annotated[tuple[CheckpointFile, ...], Field(min_length=1, max_length=MAX_FILES)]

    _ids = field_validator("study_id", "checkpoint_id")(_uuid)

    @field_validator("schema_version")
    @classmethod
    def supported_schema(cls, value: int) -> int:
        if value != 1:
            raise ValueError("unsupported schema")
        return value

    @field_validator("previous_checkpoint_id")
    @classmethod
    def previous_id(cls, value: str | None) -> str | None:
        return _uuid(value) if value is not None else None

    @field_validator("completed_at")
    @classmethod
    def aware_timestamp(cls, value: str) -> str:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.utcoffset() is None:
            raise ValueError("timestamp must have offset")
        return value

    @model_validator(mode="after")
    def inventory(self) -> ReportCheckpoint:
        paths = [unicodedata.normalize("NFC", f.path).casefold() for f in self.files]
        if len(set(paths)) != len(paths):
            raise ValueError("duplicate paths")
        path_set = set(paths)
        if any(str(parent) in path_set for path in paths for parent in PurePosixPath(path).parents):
            raise ValueError("file is also a directory")
        if sum(f.kind == "database" for f in self.files) != 1:
            raise ValueError("exactly one database required")
        if sum(f.size for f in self.files) > MAX_TOTAL_BYTES:
            raise ValueError("checkpoint too large")
        if self.previous_checkpoint_id == self.checkpoint_id:
            raise ValueError("self predecessor")
        return self

    def encoded(self) -> bytes:
        return (self.model_dump_json(by_alias=True) + "\n").encode("utf-8")

    def fingerprint(self) -> str:
        return hashlib.sha256(self.encoded()).hexdigest()


def _bounded(action: Callable[[], T], timeout: float) -> T:
    """Late workers own only reads/private scratch, never publish files."""
    if timeout <= 0:
        raise CheckpointError("read_timeout")
    result: queue.Queue[tuple[bool, object]] = queue.Queue(maxsize=1)

    def work() -> None:
        try:
            result.put((True, action()))
        except Exception as exc:
            result.put((False, exc))

    context = contextvars.copy_context()
    threading.Thread(target=lambda: context.run(work), daemon=True, name="checkpoint-read").start()
    try:
        okay, value = result.get(timeout=timeout)
    except queue.Empty as exc:
        raise CheckpointError("read_timeout") from exc
    if not okay:
        assert isinstance(value, Exception)
        raise value
    return value  # type: ignore[return-value]


def _regular(path: Path) -> os.stat_result:
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode):
        raise CheckpointError("not_regular_file")
    return info


def _path(root: Path, relative: str) -> Path:
    _relative(relative)
    path = root
    for part in relative.split("/"):
        path = path / part
        if path.is_symlink():
            raise CheckpointError("symlink")
    return path


def read_bytes(path: Path, *, limit: int = MAX_RECORD_BYTES, timeout: float = READ_TIMEOUT) -> bytes:
    """Bounded ordinary-file read; reuse existing placeholder handling unchanged."""
    if not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("finite positive timeout required")
    deadline = time.monotonic() + timeout

    def read() -> bytes:
        # Metadata and placeholder handling can block too. The worker owns only
        # reads; if it returns late it cannot publish, delete or repair anything.
        _regular(path)
        if time.monotonic() >= deadline:
            raise CheckpointError("read_timeout")
        if timeout == READ_TIMEOUT:
            ensure_materialised(path)  # Copy the caller's shared run budget.
        else:
            ensure_materialised(path, timeout=max(0.001, deadline - time.monotonic()))
        if time.monotonic() >= deadline:
            raise CheckpointError("read_timeout")
        fd = open_private(path, os.O_RDONLY | getattr(os, "O_NONBLOCK", 0))
        with os.fdopen(fd, "rb") as stream:
            before = os.fstat(stream.fileno())
            if not stat.S_ISREG(before.st_mode) or before.st_size > limit:
                raise CheckpointError("file_size_or_type")
            data = stream.read(limit + 1)
            after = os.fstat(stream.fileno())
            if (len(data) > limit or len(data) != before.st_size
                    or (before.st_size, before.st_mtime_ns, before.st_ctime_ns)
                    != (after.st_size, after.st_mtime_ns, after.st_ctime_ns)):
                raise CheckpointError("file_changed")
            return data

    return _bounded(read, timeout)


def read_record(path: Path, *, timeout: float = READ_TIMEOUT) -> ReportCheckpoint:
    data = read_bytes(path, timeout=timeout)
    # Duplicate JSON keys would otherwise silently change the meaning of a record.
    def pairs(items: list[tuple[str, object]]) -> dict[str, object]:
        result: dict[str, object] = {}
        for key, value in items:
            if key in result:
                raise CheckpointError("duplicate_json_key")
            result[key] = value
        return result

    try:
        json.loads(data, object_pairs_hook=pairs)
        return ReportCheckpoint.model_validate_json(data)
    except (ValueError, ValidationError, RecursionError) as exc:
        raise CheckpointError("invalid_record") from exc



def _archive_record(publication: Path, record: ReportCheckpoint, *, timeout: float = READ_TIMEOUT) -> None:
    """Keep immutable ancestry metadata; never overwrite another meaning of an id."""
    path = _path(publication, f"{HISTORY_DIR}/{record.checkpoint_id}.json")
    if path.exists():
        if read_record(path, timeout=timeout) != record:
            raise CheckpointError("history_identity_changed")
        return
    data = record.encoded()
    if len(data) > MAX_RECORD_BYTES:
        raise CheckpointError("record_too_large")
    _write_new(path, data)


def ancestors(publication: Path, head: ReportCheckpoint, *, timeout: float = READ_TIMEOUT) -> Iterator[ReportCheckpoint]:
    """Follow only the named chain, with bounded metadata and no invented root.

    Includes the supplied head. Lazy traversal lets a receiver stop once the
    bridge to its already remembered evidence is proved. Carry callers consume
    the whole chain so a missing ancestor cannot be discarded with the backup.
    """
    if not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("finite positive timeout required")
    deadline = time.monotonic() + timeout
    record = head
    seen: set[str] = set()
    total = 0
    while True:
        if time.monotonic() >= deadline:
            raise CheckpointError("read_timeout")
        if record.study_id != head.study_id:
            raise CheckpointError("wrong_study")
        if record.checkpoint_id in seen:
            raise CheckpointError("history_cycle")
        seen.add(record.checkpoint_id)
        total += len(record.encoded())
        if len(seen) > MAX_HISTORY_RECORDS or total > MAX_HISTORY_BYTES:
            raise CheckpointError("history_limit")
        yield record
        parent = record.previous_checkpoint_id
        if parent is None:
            return
        # Contain lstat/symlink checks as well as record bytes. These workers
        # are read-only even if a stalled filesystem returns after the deadline.
        def parent_path(parent_id: str = parent) -> Path:
            return _path(publication, f"{HISTORY_DIR}/{parent_id}.json")

        path = _bounded(parent_path, deadline - time.monotonic())
        try:
            record = read_record(path, timeout=max(0.001, deadline - time.monotonic()))
        except FileNotFoundError as exc:
            raise CheckpointError("history_incomplete") from exc
        if record.checkpoint_id != parent:
            raise CheckpointError("history_identity_changed")


def _remember_with_bridges(publication: Path, record: ReportCheckpoint, observer: ObservationStore,
                           timeout: float) -> None:
    try:
        observer.observe(record)  # Remember the head even if bridges are missing.
        return
    except CheckpointError as exc:
        if exc.reason != "lineage_unresolved":
            raise
    chain = ancestors(publication, record, timeout=timeout)
    next(chain)  # Already submitted the captured head, not another head read.
    for ancestor in chain:
        try:
            observer.observe(ancestor)
        except CheckpointError as exc:
            if exc.reason not in {"older_checkpoint", "lineage_unresolved"}:
                raise
        try:
            observer.observe(record)
            return
        except CheckpointError as exc:
            if exc.reason != "lineage_unresolved":
                raise
    raise CheckpointError("lineage_unresolved")

def _write_new(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd = open_private(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL)
    with os.fdopen(fd, "wb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())


def _replace_record(path: Path, record: ReportCheckpoint) -> None:
    _replace_metadata(path, record.encoded())


def _replace_metadata(path: Path, data: bytes, *, limit: int = MAX_RECORD_BYTES) -> None:
    # A refused replace leaves the existing record in place; only our temp is removed.
    fd, temporary = tempfile.mkstemp(prefix=".checkpoint-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            if len(data) > limit:
                raise CheckpointError("record_too_large")
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        replace_retrying(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def _database_bytes(path: Path, timeout: float) -> bytes:
    deadline = time.monotonic() + timeout
    if _regular(path).st_size > MAX_FILE_BYTES:
        raise CheckpointError("file_size_or_type")
    if timeout == READ_TIMEOUT:
        ensure_materialised(path)
    else:
        ensure_materialised(path, timeout=timeout)
    if time.monotonic() >= deadline:
        raise CheckpointError("read_timeout")
    wal = Path(str(path) + "-wal")
    if wal.exists():
        _regular(wal)
        if timeout == READ_TIMEOUT:
            ensure_materialised(wal)
        else:
            ensure_materialised(wal, timeout=max(0.001, deadline - time.monotonic()))

    def backup() -> bytes:
        def progress(status: int, remaining: int, total: int) -> None:
            if time.monotonic() >= deadline:
                raise CheckpointError("read_timeout")

        # Producer-owned source only. SQLite may manage its SHM bookkeeping;
        # this function must never be used to open a protected/foreign original.
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=min(timeout, 5))) as source:
            # Python 3.10 has backup(), but not Connection.serialize(). A late
            # timed-out worker owns this private UUID temp dir until it finishes;
            # it can never publish or write into the consumer's destination.
            with tempfile.TemporaryDirectory(prefix="bristlenose-checkpoint-db-") as temp:
                copied = Path(temp) / "database.db"
                os.close(open_private(copied, os.O_WRONLY | os.O_CREAT | os.O_EXCL))
                with closing(sqlite3.connect(copied)) as target:
                    if source.execute("PRAGMA page_count").fetchone()[0] * source.execute(
                        "PRAGMA page_size").fetchone()[0] > MAX_FILE_BYTES:
                        raise CheckpointError("file_size_or_type")
                    source.backup(target, pages=128, progress=progress, sleep=0.01)
                if copied.stat().st_size > MAX_FILE_BYTES:
                    raise CheckpointError("file_size_or_type")
                return copied.read_bytes()

    return _bounded(backup, deadline - time.monotonic())


def _check_database(path: Path, study_id: str) -> None:
    # Private, fully copied file. Immutable is safe HERE, never on the syncing source.
    with closing(sqlite3.connect(path.as_uri() + "?immutable=1", uri=True)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        tables = dict(db.execute("SELECT name, type FROM sqlite_master WHERE name IN "
                                 "('projects', 'quotes', 'quote_edits')"))
        if tables != {"projects": "table", "quotes": "table", "quote_edits": "table"}:
            raise CheckpointError("invalid_database")
        if db.execute("PRAGMA quick_check").fetchone() != ("ok",):
            raise CheckpointError("invalid_database")
        rows = db.execute("SELECT study_id FROM projects").fetchall()
        if rows != [(study_id,)]:
            raise CheckpointError("database_study_identity")
        db.execute("SELECT id, text FROM quotes LIMIT 1").fetchall()
        db.execute("SELECT quote_id, edited_text FROM quote_edits LIMIT 1").fetchall()
        if db.execute("PRAGMA foreign_key_check").fetchone() is not None:
            raise CheckpointError("invalid_database")


def publish(
    source_root: Path, publication_dir: Path, *, study_id: str, machine_id: str,
    database: str, reports: tuple[str, ...], completed_at: str,
    previous_checkpoint_id: str | None = None, machine_name: str | None = None,
    run_id: str | None = None, timeout: float = READ_TIMEOUT,
    commit_guard: Callable[[], AbstractContextManager[object]] | None = None,
    validate_capture: Callable[[ReportCheckpoint], None] | None = None,
    expected_predecessor: ReportCheckpoint | None = None,
) -> ReportCheckpoint:
    """Publish a new sealed payload, then replace its record last LOCALLY.

    An opt-in staging API, not a generation lock: the caller must own/drain ALL
    relevant producer writers and supply the full inventory. No automatic hooks
    until that boundary is implemented. Media/retention policy is not invented here.
    Editing callers supply expected_predecessor from their staged base, not just
    its id. Final head rechecks detect observed changes, not distributed CAS.
    """
    if not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("finite positive timeout required")
    if expected_predecessor is not None and (
        expected_predecessor.study_id != study_id
        or expected_predecessor.checkpoint_id != previous_checkpoint_id
    ):
        raise CheckpointError("predecessor_changed")
    root = source_root.resolve(strict=True)
    logical = (database, *reports)
    # Validate all metadata/inventory before writing to the publication destination.
    entries = tuple(CheckpointFile(path=p, kind="database" if i == 0 else "report",
                                   size=1, sha256="0" * 64) for i, p in enumerate(logical))
    record = ReportCheckpoint(schema=1, study_id=study_id, checkpoint_id=str(uuid4()),
                              previous_checkpoint_id=previous_checkpoint_id, machine_id=machine_id,
                              machine_name=machine_name, run_id=run_id, completed_at=completed_at,
                              files=entries)
    paths = tuple(_path(root, p) for p in logical)
    publication_dir = publication_dir.resolve()
    # Explicitly refuse recursively capturing a previously published payload.
    if any(p.is_relative_to(publication_dir / DATA_DIR) or p.is_relative_to(publication_dir / HISTORY_DIR)
           or p == publication_dir / RECORD_NAME
           for p in paths):
        raise CheckpointError("recursive_inventory")
    publication_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    head = _path(publication_dir, RECORD_NAME)
    prior = read_record(head, timeout=timeout) if head.exists() else None
    if prior is not None and prior.study_id != study_id:
        raise CheckpointError("wrong_study")
    if ((prior.checkpoint_id if prior is not None else None) != previous_checkpoint_id
            or (expected_predecessor is not None and prior != expected_predecessor)):
        raise CheckpointError("predecessor_changed")
    data_root = publication_dir / DATA_DIR
    if data_root.is_symlink():
        raise CheckpointError("symlink")
    data_root.mkdir(exist_ok=True, mode=0o700)
    # Exclusive generation directory: never overwrite a previous payload.
    destination = data_root / record.checkpoint_id
    destination.mkdir(mode=0o700)
    publication_attempted = False
    try:
        files = []
        total_bytes = 0
        for entry, path in zip(entries, paths, strict=True):
            data = (_database_bytes(path, timeout) if entry.kind == "database"
                    else read_bytes(path, limit=MAX_FILE_BYTES, timeout=timeout))
            total_bytes += len(data)
            if total_bytes > MAX_TOTAL_BYTES:
                raise CheckpointError("total_size")
            updated = entry.model_copy(update={"size": len(data), "sha256": hashlib.sha256(data).hexdigest()})
            files.append(updated)
            _write_new(destination / entry.path, data)
        # Revalidate rather than allowing model_copy to bypass size/total constraints.
        record = ReportCheckpoint.model_validate_json(record.model_copy(update={"files": tuple(files)}).encoded())
        _check_database(destination / database, study_id)
        if validate_capture is not None:
            validate_capture(record)
        current = read_record(head, timeout=timeout) if head.exists() else None
        if current != prior:
            raise CheckpointError("predecessor_changed")
        # A configured producer guard serializes local reopen against the final
        # write, without holding a coordinator transaction across source reads.
        # This still is NOT distributed compare-and-swap with a sync transport.
        with commit_guard() if commit_guard is not None else nullcontext():
            if prior is not None:
                _archive_record(publication_dir, prior, timeout=timeout)  # Upgrade a legacy head without changing its id.
            _archive_record(publication_dir, record, timeout=timeout)
            current = read_record(head, timeout=timeout) if head.exists() else None
            if current != prior:
                raise CheckpointError("predecessor_changed")
            publication_attempted = True
            _replace_record(head, record)
        return record
    except BaseException:
        # Before publication, only our UUID staging directory may be removed.
        # Once replacement is attempted its acknowledgement may be uncertain:
        # retain that payload rather than leave a possibly committed head dangling.
        if not publication_attempted:
            shutil.rmtree(destination)
        raise


def stage(
    publication_dir: Path, destination: Path, *, expected_study_id: str,
    required_paths: frozenset[str], protected_root: Path, timeout: float = READ_TIMEOUT,
    observer: ObservationStore | None = None,
    expected_database: str = ".bristlenose/bristlenose.db",
) -> ReportCheckpoint:
    """Verify COPIED bytes in a fresh private destination; never unlock anything.

    `observer` can durably remember a valid announcement BEFORE payload arrival.
    Its refusal is propagated. The complete canonical inventory is a caller
    contract; required_paths must include everything needed by that read surface.
    """
    protected = protected_root.resolve(strict=True)
    if not publication_dir.resolve(strict=True).is_relative_to(protected):
        raise CheckpointError("publication_outside_protected_root")
    if destination.resolve().is_relative_to(protected):
        raise CheckpointError("destination_inside_protected_root")
    if observer is not None and observer.path.resolve().is_relative_to(protected):
        raise CheckpointError("state_inside_protected_root")
    record_path = _path(publication_dir, RECORD_NAME)
    record = read_record(record_path, timeout=timeout)
    if record.study_id != expected_study_id:
        raise CheckpointError("wrong_study")
    if not required_paths or not required_paths.issubset({f.path for f in record.files}):
        raise CheckpointError("missing_required_files")
    # The caller's read contract chooses the database, never untrusted kinds.
    CheckpointFile(path=expected_database, kind="database", size=1, sha256="0" * 64)
    database = next(f for f in record.files if f.kind == "database")
    if database.path != expected_database or expected_database not in required_paths:
        raise CheckpointError("unexpected_database")
    if observer is not None:
        _remember_with_bridges(publication_dir, record, observer, timeout)
    source = _path(publication_dir, f"{DATA_DIR}/{record.checkpoint_id}")
    # A fresh private destination is mandatory; the caller owns its retention.
    resolved = destination.absolute()
    if resolved.resolve().is_relative_to(publication_dir.resolve()):
        raise CheckpointError("destination_inside_publication")
    destination = destination.absolute()
    destination.mkdir(parents=True, exist_ok=False, mode=0o700)
    try:
        for entry in record.files:
            data = read_bytes(_path(source, entry.path), limit=entry.size, timeout=timeout)
            if len(data) != entry.size or hashlib.sha256(data).hexdigest() != entry.sha256:
                raise CheckpointError("hash_mismatch")
            _write_new(destination / entry.path, data)
        _check_database(destination / expected_database, expected_study_id)
        if read_record(record_path, timeout=timeout) != record:
            raise CheckpointError("record_changed")
        if observer is not None:
            _remember_with_bridges(publication_dir, record, observer, timeout)
        return record
    except BaseException:
        shutil.rmtree(destination)
        raise


def carry_latest(
    publication: Path, destination: Path, *, expected_study_id: str,
    protected_root: Path, required_paths: frozenset[str], timeout: float = READ_TIMEOUT,
) -> ReportCheckpoint:
    """Carry the current immutable payload + linked metadata, preserving its id.

    Caller owns the producer boundary and destination. Never copies all old
    payloads, invents a new root, replaces an occupied publication or deletes
    the source. Failed/uncertain carries retain their owned evidence; retry and
    recovery policy are separate from this primitive.
    """
    head = read_record(_path(publication, RECORD_NAME), timeout=timeout)
    if head.study_id != expected_study_id:
        raise CheckpointError("wrong_study")
    chain = tuple(ancestors(publication, head, timeout=timeout))
    protected = protected_root.resolve(strict=True)
    destination = destination.resolve()
    if destination.is_relative_to(protected):
        raise CheckpointError("destination_inside_protected_root")
    if any(_path(destination, name).exists() for name in (RECORD_NAME, DATA_DIR, HISTORY_DIR)):
        raise CheckpointError("publication_occupied")
    destination.mkdir(parents=True, exist_ok=True, mode=0o700)
    scratch = _path(destination, f"temp/checkpoint-carry-{uuid4()}")
    staged = False
    try:
        copied = stage(publication, scratch, expected_study_id=expected_study_id,
                       required_paths=required_paths, protected_root=protected_root, timeout=timeout)
        staged = True
        if copied != head or tuple(ancestors(publication, head, timeout=timeout)) != chain:
            raise CheckpointError("history_changed")
        if read_record(_path(publication, RECORD_NAME), timeout=timeout) != head:
            raise CheckpointError("record_changed")
        for record in reversed(chain):
            _archive_record(destination, record, timeout=timeout)
        data = _path(destination, DATA_DIR)
        data.mkdir(mode=0o700)
        # Same filesystem: the already validated private copy becomes the payload.
        scratch.rename(_path(data, head.checkpoint_id))
        if read_record(_path(publication, RECORD_NAME), timeout=timeout) != head:
            raise CheckpointError("record_changed")
        _replace_record(_path(destination, RECORD_NAME), head)
        return head
    finally:
        # Only this invocation's exclusively created private staging directory.
        if staged and scratch.exists():
            shutil.rmtree(scratch)
