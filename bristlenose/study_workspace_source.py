"""Explicit provider-neutral source observation; no polling or adoption policy."""
from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict

from bristlenose import study_checkpoint as cp
from bristlenose import study_workspace_owner as owner
from bristlenose.study_checkpoint_state import ObservationStore
from bristlenose.study_producer import ProducerBoundary
from bristlenose.study_workspace import CheckpointWorkspace


class WorkspaceObservation(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    state: Literal["current", "older"]
    head: cp.ReportCheckpoint


def observe_workspace(workspace: CheckpointWorkspace, boundary: ProducerBoundary,
                      publication_dir: Path) -> WorkspaceObservation:
    """Remember announcements before payload arrival; fence changed/unreadable source.

    Current/known-older evidence never grants a new editing epoch. No payload is
    read, adopted, overwritten or merged. A blocked owner cannot clear itself.
    Explicit controller operations serialize with publication and clean close.
    """
    with boundary.workspace_control():
        if boundary._source_blocked:
            raise cp.CheckpointError("workspace_source_changed")
        if boundary._publication_uncertain:
            raise cp.CheckpointError("workspace_publication_pending")
        if (not boundary._exclusive or boundary.study_id != workspace.base.study_id
                or boundary.root != workspace.root):
            raise cp.CheckpointError("workspace_owner_mismatch")
        current: owner.WorkspaceLifetime | None = None
        observer = ObservationStore(workspace.directory / "observations.db", workspace.base.study_id)
        head: cp.ReportCheckpoint | None = None
        failure: Exception | None = None
        try:
            current = owner._active_lifetime(workspace, boundary)
            if current.publication_pending:
                raise cp.CheckpointError("workspace_publication_pending")
            expected = current.published or workspace.base
            # The staged/confirmed record is trusted local provenance. Existing
            # remembered tips must still be consulted before a stale head read.
            publication = publication_dir.resolve(strict=True)
            if (not publication.is_relative_to(workspace.protected_root)
                    or publication.is_relative_to(workspace.directory.resolve())):
                raise cp.CheckpointError("workspace_publication_destination")
            cp._remember_with_bridges(publication, expected, observer, cp.READ_TIMEOUT)
            head = cp.read_record(cp._path(publication, cp.RECORD_NAME))
            try:
                try:
                    cp._remember_with_bridges(publication, head, observer, cp.READ_TIMEOUT)
                except cp.CheckpointError as exc:
                    if exc.reason not in {"lineage_unresolved", "history_incomplete"}:
                        raise
                    # An older candidate cannot fill a missing bridge by walking
                    # backward from itself. Consult trusted expected ancestry too;
                    # unresolved foreign tips remain in the ledger throughout.
                    cp._remember_with_bridges(publication, expected, observer, cp.READ_TIMEOUT)
                    observer.observe(head)
            except cp.CheckpointError as exc:
                if exc.reason != "older_checkpoint":
                    raise
                observer.observe(expected)  # Refuses a higher/unresolved remembered tip.
                return WorkspaceObservation(state="older", head=head)
            if head == expected:
                return WorkspaceObservation(state="current", head=head)
            reason = "source_changed"
        except (OSError, sqlite3.Error, RuntimeError) as exc:
            failure = exc
            reason = ("source_lineage_unresolved" if isinstance(exc, cp.CheckpointError)
                      and exc.reason in {"lineage_unresolved", "history_incomplete", "older_checkpoint",
                                         "contradictory_announcements"}
                      else "source_observation_failed")
        # Set the in-memory refusal before durable fencing, so a storage error
        # cannot leave this actor admitting writes. Preserve active/job evidence.
        try:
            boundary._block_workspace()
        finally:
            if current is not None:
                blocked = current.model_copy(update={
                    "source_block": reason,
                    "source_checkpoint": head.checkpoint_id if head is not None else None,
                    "source_fingerprint": head.fingerprint() if head is not None else None,
                    "source_machine_name": head.machine_name if head is not None else None,
                })
                owner._store(workspace, blocked)
        raise cp.CheckpointError("workspace_source_changed") from failure
