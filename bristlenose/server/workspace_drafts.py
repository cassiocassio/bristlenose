"""Explicit private recovery surface; never a report write or editing grant."""
from __future__ import annotations

import asyncio
import json
from collections.abc import Callable
from typing import Any, TypeVar

from fastapi import APIRouter, FastAPI, Request
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator
from starlette.responses import JSONResponse

from bristlenose import study_checkpoint as cp
from bristlenose.study_producer import ProducerBoundary
from bristlenose.study_workspace import CheckpointWorkspace
from bristlenose.study_workspace_drafts import MAX_DRAFT_BYTES, RecoveryDraft, WorkspaceDrafts

DRAFT_PATH = "/api/workspace/drafts"


class _Put(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", hide_input_in_errors=True)
    draft: RecoveryDraft
    expected_revision: str | None = None

    @field_validator("expected_revision")
    @classmethod
    def uuid(cls, value: str | None) -> str | None:
        return cp._uuid(value) if value is not None else None


class _Ack(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", hide_input_in_errors=True)
    document_id: str
    field: str = Field(min_length=1, max_length=256)
    revision: str

    @field_validator("document_id", "revision")
    @classmethod
    def uuid(cls, value: str) -> str:
        return cp._uuid(value)


T = TypeVar("T", bound=BaseModel)


async def _body(request: Request, model: type[T]) -> T:
    raw = bytearray()
    async for chunk in request.stream():
        if len(raw) + len(chunk) > MAX_DRAFT_BYTES:
            raise cp.CheckpointError("workspace_draft_request_too_large")
        raw.extend(chunk)

    def pairs(items: list[tuple[str, object]]) -> dict[str, object]:
        result: dict[str, object] = {}
        for key, value in items:
            if key in result:
                raise ValueError("duplicate key")
            result[key] = value
        return result

    try:
        value = json.loads(raw, object_pairs_hook=pairs)
        return model.model_validate(value)
    except (ValueError, ValidationError):
        # Invalid values can be participant text: no validation detail/traceback.
        raise cp.CheckpointError("workspace_draft_request_invalid") from None


def attach_workspace_drafts(app: FastAPI, workspace: CheckpointWorkspace, boundary: ProducerBoundary) -> None:
    """Mount only on an explicit workspace actor, behind existing auth/context.

    A blocked report producer may retain recovery text in this separate private
    destination. All other routes keep normal producer admission. No endpoint
    applies a draft to a report or infers that an acknowledged draft was saved.
    """
    journal = WorkspaceDrafts(workspace)
    generation = boundary.actor
    router = APIRouter(include_in_schema=False)

    async def run(function: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
        def guarded() -> Any:
            # Check inside the actual worker, not only before body read or task
            # scheduling: cancellation cannot stop a running to_thread callback.
            with boundary.workspace_control():
                return function(*args, **kwargs)
        return await asyncio.to_thread(guarded)

    async def operation(request: Request) -> JSONResponse:
        try:
            if request.method == "GET":
                drafts = await run(journal.read)
                return JSONResponse({"drafts": [draft.model_dump() for draft in drafts]},
                                    headers={"Cache-Control": "no-store"})
            if request.method == "PUT":
                body = await _body(request, _Put)
                if body.draft.generation != generation:
                    raise cp.CheckpointError("report_generation_changed")
                await run(journal.put, body.draft, expected_revision=body.expected_revision)
                return JSONResponse({"revision": body.draft.revision})
            body_ack = await _body(request, _Ack)
            removed = await run(journal.acknowledge, body_ack.document_id,
                                              body_ack.field, revision=body_ack.revision)
            return JSONResponse({"removed": removed})
        except cp.CheckpointError as exc:
            return JSONResponse({"detail": "Recovery draft operation refused", "reason": exc.reason}, status_code=409)
        except OSError:
            return JSONResponse({"detail": "Recovery draft storage unavailable",
                                 "reason": "workspace_drafts_unavailable"}, status_code=503)

    router.add_api_route(DRAFT_PATH, operation, methods=["GET", "PUT", "DELETE"])
    app.include_router(router)
