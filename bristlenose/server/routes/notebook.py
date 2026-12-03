"""Notebook routes (docs/design-notebook.md §4.3).

``GET`` reads; three write paths change it (``bristlenose.server.notebook``):
``POST …/blocks`` creates evidence, ``POST …/blocks/remove`` takes it out from
another lens, and ``PUT`` is the editor's save. Writes are refused while an
import runs, or while a fresh run has stashed the study (its database is about to
be replaced), with the shared ``run_in_progress`` reason the SPA already reads.

``GET /notebook`` is SERVER_ONLY in the HTML export: the notebook has its own
door (Export Notebook…), and the report export never carries it (§12.6).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy.exc import OperationalError

from bristlenose.server import notebook as nbk
from bristlenose.server.notebook_schema import NotebookInvalidError
from bristlenose.server.routes.data import _check_project, _get_db

router = APIRouter(prefix="/api")

_CLIENT = Field(min_length=8, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")


def _writes_refused(request: Request, output_dir: str) -> bool:
    """An import is running, or a fresh run has stashed this study."""
    overlay = getattr(request.app.state, "import_overlay", None) or {}
    if overlay.get("importing"):
        return True
    from bristlenose.run_lifecycle import run_in_progress
    from bristlenose.utils.output_backup import backup_path_for

    out = Path(output_dir)
    try:
        return run_in_progress(out) and backup_path_for(out).exists()
    except OSError:
        return False


def _refused_response() -> JSONResponse:
    return JSONResponse(
        status_code=409,
        content={"detail": "An analysis is running", "reason": "run_in_progress"},
    )


def _conflict(exc: nbk.NotebookConflictError) -> JSONResponse:
    return JSONResponse(
        status_code=409, content={"detail": exc.reason, "reason": exc.reason, **exc.payload}
    )


def _refused(exc: nbk.NotebookRefusedError) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status, content={"detail": exc.message, "reason": exc.reason}
    )


def _locked() -> JSONResponse:
    """Another writer held the database past the busy timeout: try again shortly."""
    return JSONResponse(status_code=503, content={"detail": "busy", "reason": "busy"})


def _invalid(exc: NotebookInvalidError) -> JSONResponse:
    return JSONResponse(
        status_code=422,
        content={"detail": exc.message, "path": exc.path, "reason": "invalid"},
    )


@router.get("/projects/{project_id}/notebook")
def get_notebook(project_id: int, request: Request, client: str | None = None) -> dict[str, Any]:
    db = _get_db(request)
    try:
        project = _check_project(db, project_id)
        return nbk.read(db, project, client)
    finally:
        db.close()


class _SaveEnvelope(BaseModel):
    doc: dict[str, Any]
    base_revision: int = Field(ge=0, le=2**31)
    lineage: str | None = Field(default=None, max_length=32)
    client: str = _CLIENT
    blocks: dict[str, dict[str, Any]] = Field(default_factory=dict, max_length=1000)


@router.put("/projects/{project_id}/notebook")
async def put_notebook(project_id: int, request: Request) -> Any:
    """Reads the raw body here (its size is checked before parsing), then does
    the database work in a worker thread, so a save waiting on the SQLite lock
    never stalls every other request on the event loop."""
    from starlette.concurrency import run_in_threadpool

    from bristlenose.server.notebook_schema import limits

    raw = await request.body()
    # The envelope adds the block fields to the document, so allow them room.
    if len(raw) > limits()["doc_bytes"] + 1000 * (2 * limits()["title_note_chars"] + 200):
        return JSONResponse(status_code=413, content={"detail": "too large", "reason": "too_large"})
    try:
        envelope = _SaveEnvelope.model_validate(json.loads(raw))
    except (ValueError, TypeError, RecursionError) as exc:
        # RecursionError: a body of deep brackets under the size bound.
        raise HTTPException(status_code=422, detail="not a notebook save") from exc
    return await run_in_threadpool(_save, project_id, request, envelope)


def _save(project_id: int, request: Request, envelope: _SaveEnvelope) -> Any:
    db = _get_db(request)
    try:
        project = _check_project(db, project_id)
        if _writes_refused(request, project.output_dir):
            return _refused_response()
        req = nbk.SaveRequest(
            doc=envelope.doc,
            base_revision=envelope.base_revision,
            lineage=envelope.lineage,
            client=envelope.client,
            blocks=envelope.blocks,
            # Measured as it is stored (compact), and with a lone surrogate let
            # through here so the validator can refuse it by path, not crash.
            raw_size=len(
                json.dumps(envelope.doc, ensure_ascii=False, separators=(",", ":")).encode(
                    "utf-8", "surrogatepass"
                )
            ),
        )
        return nbk.save(db, project, req)
    except NotebookInvalidError as exc:
        db.rollback()
        return _invalid(exc)
    except nbk.NotebookConflictError as exc:
        db.rollback()
        return _conflict(exc)
    except OperationalError:
        db.rollback()
        return _locked()
    finally:
        db.close()


class _CreateBlock(BaseModel):
    ref: dict[str, Any]
    place: str = "end"


@router.post("/projects/{project_id}/notebook/blocks")
def post_block(project_id: int, body: _CreateBlock, request: Request) -> Any:
    db = _get_db(request)
    try:
        project = _check_project(db, project_id)
        if _writes_refused(request, project.output_dir):
            return _refused_response()
        return nbk.create_block(db, project, body.ref, body.place)
    except OperationalError:
        db.rollback()
        return _locked()
    except nbk.NotebookConflictError as exc:
        db.rollback()
        return _conflict(exc)
    except nbk.NotebookRefusedError as exc:
        db.rollback()
        return _refused(exc)
    finally:
        db.close()


class _RemoveBlock(BaseModel):
    quoteId: str | None = Field(default=None, max_length=100)  # noqa: N815 (wire name)
    blockId: str | None = Field(default=None, max_length=36)  # noqa: N815 (wire name)


@router.post("/projects/{project_id}/notebook/blocks/remove")
def post_remove_block(project_id: int, body: _RemoveBlock, request: Request) -> Any:
    db = _get_db(request)
    try:
        project = _check_project(db, project_id)
        if _writes_refused(request, project.output_dir):
            return _refused_response()
        return nbk.remove_block(db, project, quote_dom_id=body.quoteId, block_id=body.blockId)
    except nbk.NotebookConflictError as exc:
        db.rollback()
        return _conflict(exc)
    except nbk.NotebookRefusedError as exc:
        db.rollback()
        return _refused(exc)
    finally:
        db.close()


class _Lease(BaseModel):
    client: str = _CLIENT
    #: True: Edit Here, take it from whoever has it. False: renew it only if it
    #: is this editor's or nobody's (the open editor's timer).
    take: bool = True


@router.post("/projects/{project_id}/notebook/lease")
def post_lease(project_id: int, body: _Lease, request: Request) -> Any:
    db = _get_db(request)
    try:
        project = _check_project(db, project_id)
        if _writes_refused(request, project.output_dir):
            return _refused_response()
        if body.take:
            return nbk.take_lease(db, project, body.client)
        return nbk.renew_lease(db, project, body.client)
    finally:
        db.close()


@router.post("/projects/{project_id}/notebook/lease/release")
def post_release_lease(project_id: int, body: _Lease, request: Request) -> Any:
    db = _get_db(request)
    try:
        project = _check_project(db, project_id)
        nbk.release_lease(db, project, body.client)
        return {"status": "ok"}
    finally:
        db.close()


@router.post("/projects/{project_id}/notebook/notice/dismiss")
def post_dismiss_notice(project_id: int, request: Request) -> Any:
    db = _get_db(request)
    try:
        project = _check_project(db, project_id)
        if _writes_refused(request, project.output_dir):
            return _refused_response()
        return nbk.dismiss_notice(db, project)
    finally:
        db.close()
