"""Explicit private-workspace lifetime; refuses unclean exits, never takes over.

POSIX directory flock is machine-local only. The directory and metadata must be
caller-owned private storage. No default launcher wiring or exceptional recovery.
"""
from __future__ import annotations

import json
import os
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import TYPE_CHECKING, Literal

from pydantic import BaseModel, ConfigDict, Field

from bristlenose import study_checkpoint as cp
from bristlenose.study_producer import ProducerBoundary, ProducerSeal
from bristlenose.study_workspace import CheckpointWorkspace

if TYPE_CHECKING:
    from bristlenose.study_inventory import ReportInventory

LIFETIME_RECORD = "workspace-lifetime.json"
MAX_LIFETIME_BYTES = cp.MAX_RECORD_BYTES + 4096  # One bounded checkpoint plus lifecycle envelope.


class WorkspaceLifetime(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)
    schema_version: int = Field(alias="schema", ge=1, le=1)
    base_fingerprint: cp.Digest
    phase: Literal["ready", "active", "clean"]
    seal: ProducerSeal | None = None
    actor: str | None = None
    published: cp.ReportCheckpoint | None = None
    publication_pending: bool = False
    source_block: str | None = Field(default=None, max_length=100)
    source_checkpoint: str | None = Field(default=None, max_length=36)
    source_fingerprint: cp.Digest | None = None
    source_machine_name: str | None = Field(default=None, max_length=200)


def _store(workspace: CheckpointWorkspace, record: WorkspaceLifetime) -> None:
    cp._replace_metadata(workspace.directory / LIFETIME_RECORD,
                         record.model_dump_json(by_alias=True).encode("utf-8"), limit=MAX_LIFETIME_BYTES)


def _initial_lifetime(workspace: CheckpointWorkspace) -> None:
    # Only fresh staging calls this; never repair an existing workspace here.
    _store(workspace, WorkspaceLifetime(schema=1, base_fingerprint=workspace.base.fingerprint(),
                                         phase="ready"))


def _read_lifetime(workspace: CheckpointWorkspace) -> WorkspaceLifetime:
    raw = cp.read_bytes(cp._path(workspace.directory, LIFETIME_RECORD), limit=MAX_LIFETIME_BYTES)
    try:
        def pairs(items: list[tuple[str, object]]) -> dict[str, object]:
            value: dict[str, object] = {}
            for key, item in items:
                if key in value:
                    raise ValueError("duplicate lifetime key")
                value[key] = item
            return value

        json.loads(raw, object_pairs_hook=pairs)  # Reject duplicate keys before JSON-mode validation.
        record = WorkspaceLifetime.model_validate_json(raw)
    except ValueError as exc:
        raise cp.CheckpointError("workspace_lifetime_invalid") from exc
    if record.base_fingerprint != workspace.base.fingerprint():
        raise cp.CheckpointError("workspace_base_changed")
    if record.published is not None:
        if len(record.published.encoded()) > cp.MAX_RECORD_BYTES:
            raise cp.CheckpointError("workspace_lifetime_invalid")
        if record.published.study_id != workspace.base.study_id:
            raise cp.CheckpointError("wrong_study")
    return record


@contextmanager
def own_workspace(workspace: CheckpointWorkspace) -> Iterator[ProducerBoundary]:
    """Own the whole factory/lifespan interval; normal exit seals before clean.

    Any exception, crash or busy shutdown retains active evidence and refuses
    the next writable open. No PID tests, stale job removal or timeout unlock.
    """
    import fcntl

    directory = workspace.directory.resolve(strict=True)
    fd = os.open(directory, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0)
                 | getattr(os, "O_NOFOLLOW", 0))
    boundary: ProducerBoundary | None = None
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise cp.CheckpointError("workspace_owned") from exc
        # The lock is held on the directory inode, never the atomically replaced
        # record. Renaming/deleting private storage while owned is unsupported.
        workspace.validate_identity()
        record = _read_lifetime(workspace)
        if (record.phase == "active" or record.publication_pending or record.source_block is not None
                or (record.phase == "ready" and any((record.seal, record.actor, record.published)))
                or (record.phase == "clean" and (record.seal is None
                    or (record.actor is not None and record.actor != record.seal.actor)))):
            raise cp.CheckpointError("workspace_unclean")
        boundary = ProducerBoundary(workspace.root, directory / "producer.db", workspace.base.study_id)
        # Dirty first, outside the coordinator transaction: a death during claim,
        # factory startup, report commit or shutdown cannot roll this back.
        active = WorkspaceLifetime(schema=1, base_fingerprint=record.base_fingerprint, phase="active",
                                   actor=boundary.actor, published=record.published)
        _store(workspace, active)
        boundary._claim_clean_lifetime(record.seal)
        yield boundary
        with boundary.workspace_control():
            if boundary._source_blocked:
                raise cp.CheckpointError("workspace_source_changed")
            if boundary._publication_uncertain:
                raise cp.CheckpointError("workspace_publication_pending")
            try:
                seal = boundary.owned_seal()
            except cp.CheckpointError as exc:
                if exc.reason != "producer_seal_not_owned":
                    raise
                seal = boundary.seal()  # Refuses active jobs/failed compound writes.
            with boundary.publishing(seal):
                current = _active_lifetime(workspace, boundary)
                if current.publication_pending:
                    raise cp.CheckpointError("workspace_publication_pending")
                _store(workspace, current.model_copy(update={"phase": "clean", "seal": seal}))
                boundary._retired = True  # Before queued transactions can acquire the coordinator.

    finally:
        if boundary is not None:
            boundary._retired = True  # Terminal even after failed startup/close.
        os.close(fd)



def _active_lifetime(workspace: CheckpointWorkspace, boundary: ProducerBoundary) -> WorkspaceLifetime:
    if (boundary.root != workspace.root.resolve() or boundary.study_id != workspace.base.study_id
            or not boundary._exclusive):
        raise cp.CheckpointError("workspace_owner_mismatch")
    record = _read_lifetime(workspace)
    if record.phase != "active" or record.actor != boundary.actor:
        raise cp.CheckpointError("workspace_owner_mismatch")
    if record.source_block is not None:
        raise cp.CheckpointError("workspace_source_changed")
    return record


def _publish_workspace(workspace: CheckpointWorkspace, boundary: ProducerBoundary,
                      publication_dir: Path, *, machine_id: str, completed_at: str,
                      machine_name: str | None = None) -> tuple[cp.ReportCheckpoint, ProducerSeal, ReportInventory]:
    """Publish an owned workspace and durably remember its exact acknowledged head.

    No automatic shutdown hook or ambiguous-result recovery. Pending evidence is
    set before capture. Durable active evidence and a sticky actor latch refuse
    clean close after ANY publication error, including a receipt replaced before
    its exception. Never change the staged base or overwrite saved local edits.
    """
    from bristlenose.study_inventory import publish_report

    if boundary._publication_uncertain:
        raise cp.CheckpointError("workspace_publication_pending")
    _active_lifetime(workspace, boundary)  # Refuse a wrong coordinator before it can create state.
    publication = publication_dir.resolve(strict=True)
    if (not publication.is_relative_to(workspace.protected_root)
            or publication.is_relative_to(workspace.directory.resolve())):
        raise cp.CheckpointError("workspace_publication_destination")
    with boundary.operation(), boundary.write():
        current = _active_lifetime(workspace, boundary)
        if current.publication_pending:
            raise cp.CheckpointError("workspace_publication_pending")
        previous = current.published or workspace.base
        _store(workspace, current.model_copy(update={"publication_pending": True}))
    try:
        result = publish_report(boundary, publication, machine_id=machine_id, completed_at=completed_at,
                                previous_checkpoint_id=previous.checkpoint_id, machine_name=machine_name,
                                expected_predecessor=previous)
        record, seal, _ = result
        with boundary.publishing(seal):
            current = _active_lifetime(workspace, boundary)
            _store(workspace, current.model_copy(update={"published": record, "publication_pending": False}))
        return result
    except BaseException:
        # The final receipt or coordinator commit can succeed before reporting
        # failure. Durable active evidence blocks a new lifetime; this sticky
        # actor latch also blocks caught failures in the still-running lifetime.
        boundary._publication_uncertain = True
        raise


def publish_workspace(workspace: CheckpointWorkspace, boundary: ProducerBoundary,
                      publication_dir: Path, *, machine_id: str, completed_at: str,
                      machine_name: str | None = None) -> tuple[cp.ReportCheckpoint, ProducerSeal, ReportInventory]:
    """Serialize explicit publication with source observation and owner close."""
    with boundary.workspace_control():
        return _publish_workspace(workspace, boundary, publication_dir, machine_id=machine_id,
                                   completed_at=completed_at, machine_name=machine_name)
