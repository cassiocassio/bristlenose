"""Explicit private-workspace lifetime; refuses unclean exits, never takes over.

POSIX directory flock is machine-local only. The directory and metadata must be
caller-owned private storage. No default launcher wiring or exceptional recovery.
"""
from __future__ import annotations

import json
import os
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from bristlenose import study_checkpoint as cp
from bristlenose.study_producer import ProducerBoundary, ProducerSeal
from bristlenose.study_workspace import CheckpointWorkspace

LIFETIME_RECORD = "workspace-lifetime.json"


class WorkspaceLifetime(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)
    schema_version: int = Field(alias="schema", ge=1, le=1)
    base_fingerprint: cp.Digest
    phase: Literal["ready", "active", "clean"]
    seal: ProducerSeal | None = None


def _store(workspace: CheckpointWorkspace, record: WorkspaceLifetime) -> None:
    cp._replace_metadata(workspace.directory / LIFETIME_RECORD,
                         record.model_dump_json(by_alias=True).encode("utf-8"))


def _initial_lifetime(workspace: CheckpointWorkspace) -> None:
    # Only fresh staging calls this; never repair an existing workspace here.
    _store(workspace, WorkspaceLifetime(schema=1, base_fingerprint=workspace.base.fingerprint(),
                                         phase="ready"))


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
        raw = cp.read_bytes(cp._path(directory, LIFETIME_RECORD))
        try:
            def pairs(items: list[tuple[str, object]]) -> dict[str, object]:
                value: dict[str, object] = {}
                for key, item in items:
                    if key in value:
                        raise ValueError("duplicate lifetime key")
                    value[key] = item
                return value

            record = WorkspaceLifetime.model_validate(json.loads(raw, object_pairs_hook=pairs))
        except ValueError as exc:
            raise cp.CheckpointError("workspace_lifetime_invalid") from exc
        if record.base_fingerprint != workspace.base.fingerprint():
            raise cp.CheckpointError("workspace_base_changed")
        if (record.phase == "active" or (record.phase == "ready" and record.seal is not None)
                or (record.phase == "clean" and record.seal is None)):
            raise cp.CheckpointError("workspace_unclean")
        boundary = ProducerBoundary(workspace.root, directory / "producer.db", workspace.base.study_id)
        # Dirty first, outside the coordinator transaction: a death during claim,
        # factory startup, report commit or shutdown cannot roll this back.
        active = WorkspaceLifetime(schema=1, base_fingerprint=record.base_fingerprint, phase="active")
        _store(workspace, active)
        boundary._claim_clean_lifetime(record.seal)
        yield boundary
        try:
            seal = boundary.owned_seal()
        except cp.CheckpointError as exc:
            if exc.reason != "producer_seal_not_owned":
                raise
            seal = boundary.seal()  # Refuses active jobs/failed compound writes.
        with boundary.publishing(seal):
            _store(workspace, WorkspaceLifetime(schema=1, base_fingerprint=record.base_fingerprint,
                                                 phase="clean", seal=seal))
            boundary._retired = True  # Before queued transactions can acquire the coordinator.

    finally:
        if boundary is not None:
            boundary._retired = True  # Terminal even after failed startup/close.
        os.close(fd)

