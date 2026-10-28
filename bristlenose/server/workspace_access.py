"""Workspace access facts for the existing status surfaces; no re-entry grant."""
from __future__ import annotations

import asyncio
import sqlite3
from typing import Literal

from fastapi import FastAPI
from pydantic import BaseModel, ConfigDict
from starlette.responses import JSONResponse

from bristlenose import study_checkpoint as cp
from bristlenose import study_workspace_owner as owner
from bristlenose.study_producer import ProducerBoundary
from bristlenose.study_workspace import CheckpointWorkspace
from bristlenose.study_workspace_drafts import WorkspaceDrafts

ACCESS_PATH = "/api/workspace/access"


ReaderStatus = Literal["not_requested", "preparing", "ready", "unavailable"]


class RetainedReaderFacts(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    checkpoint: str
    selection: Literal["initial", "local"]
    notice: str | None = None


class WorkspaceAccess(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    schema_version: Literal[1] = 1
    study_id: str
    request_generation: str
    write_state: Literal["writable", "fenced", "checking"]
    reason: str | None
    report_requests_admitted: bool
    working_base_checkpoint: str
    confirmed_source_checkpoint: str | None
    announced_checkpoint: str | None
    announced_machine_name: str | None
    # A working store can include edits since its base. Never label the base
    # checkpoint as the immutable version currently displayed by a browser.
    immutable_displayed_checkpoint: None = None
    recovery_pending: Literal["yes", "no", "unknown"]
    retained_reader: RetainedReaderFacts | None = None
    retained_reader_status: ReaderStatus = "not_requested"
    reentry_supported: Literal[False] = False


def workspace_access(workspace: CheckpointWorkspace, boundary: ProducerBoundary, *,
                     retained_reader: RetainedReaderFacts | None = None,
                     retained_reader_status: ReaderStatus = "not_requested") -> WorkspaceAccess:
    """Serialize facts with observation, draft work and normal owner shutdown.

    Unreadable private provenance closes this actor before returning uncertainty.
    A corrupt recovery journal is UNKNOWN, never evidence that refresh is safe.
    Neither a successful read nor empty recovery proves freshness/adoption.
    """
    with boundary.workspace_control():
        if (boundary.root != workspace.root.resolve() or boundary.study_id != workspace.base.study_id
                or not boundary._exclusive):
            raise cp.CheckpointError("workspace_owner_mismatch")
        lifetime: owner.WorkspaceLifetime | None = None
        reason: str | None = None
        must_fence = False
        journal: WorkspaceDrafts | None = None
        try:
            lifetime = owner._read_lifetime(workspace)
            if lifetime.phase != "active" or lifetime.actor != boundary.actor:
                raise cp.CheckpointError("workspace_owner_mismatch")
            journal = WorkspaceDrafts(workspace)
        except (OSError, ValueError, cp.CheckpointError):
            lifetime = None
            reason = "provenance_unavailable"
            must_fence = True
        if boundary._publication_uncertain or (lifetime is not None and lifetime.publication_pending):
            reason = reason or "publication_unconfirmed"
            must_fence = True
        if boundary._source_blocked or (lifetime is not None and lifetime.source_block is not None):
            reason = reason or (lifetime.source_block if lifetime is not None else None) or "activity_unconfirmed"
            must_fence = True
        admitted = False
        if reason is None:
            try:
                boundary.admit()
                admitted = True
            except (sqlite3.Error, cp.CheckpointError):
                reason = "producer_unavailable"
        if must_fence:
            # Do not display a lock based only on metadata or a failed read.
            # Establish actual sticky write refusal even if durable I/O fails.
            try:
                boundary._block_workspace()
            except (OSError, sqlite3.Error, cp.CheckpointError):
                pass
        recovery: Literal["yes", "no", "unknown"] = "unknown"
        try:
            if journal is not None:
                recovery = "yes" if journal.read() else "no"
        except (OSError, ValueError, cp.CheckpointError):
            pass
        return WorkspaceAccess(
            study_id=workspace.base.study_id, request_generation=boundary.actor,
            write_state=("writable" if admitted else "fenced" if boundary._source_blocked
                         or boundary._publication_uncertain else "checking"), reason=reason,
            report_requests_admitted=admitted, working_base_checkpoint=workspace.base.checkpoint_id,
            confirmed_source_checkpoint=(lifetime.published or workspace.base).checkpoint_id if lifetime else None,
            announced_checkpoint=lifetime.source_checkpoint if lifetime else None,
            announced_machine_name=lifetime.source_machine_name if lifetime else None,
            recovery_pending=recovery, retained_reader=retained_reader, retained_reader_status=retained_reader_status,
        )


def attach_workspace_access(app: FastAPI, workspace: CheckpointWorkspace, boundary: ProducerBoundary) -> None:
    @app.get(ACCESS_PATH, include_in_schema=False)
    async def access() -> JSONResponse:
        try:
            facts = await asyncio.to_thread(workspace_access, workspace, boundary,
                                            retained_reader=getattr(app.state, "retained_reader_facts", None),
                                            retained_reader_status=(app.state.fenced_reads.status
                                                if getattr(app.state, "fenced_reads", None) is not None else "not_requested"))
            return JSONResponse(facts.model_dump())
        except cp.CheckpointError as exc:
            return JSONResponse({"detail": "Workspace access unavailable", "reason": exc.reason}, status_code=409)
        except OSError:
            return JSONResponse({"detail": "Workspace access unavailable",
                                 "reason": "workspace_access_unavailable"}, status_code=503)
