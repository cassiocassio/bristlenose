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

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy.exc import OperationalError

from bristlenose.server import notebook as nbk
from bristlenose.server import notebook_render as render
from bristlenose.server.export_core import attachment_disposition
from bristlenose.server.notebook_schema import NotebookInvalidError
from bristlenose.server.routes.data import _check_project, _get_db
from bristlenose.utils.text import safe_filename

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


@router.get("/projects/{project_id}/notebook/render")
def render_notebook(
    project_id: int,
    request: Request,
    fmt: str = Query("markdown", alias="format", pattern="^(markdown|rich|slack)$"),
    anonymise: bool = False,
    clips: bool = False,
) -> dict[str, Any]:
    """The saved notebook as an output (§12.1), with the frozen clip manifest
    and what was left out. Nothing checks the writing for names (owner, 8 Dec
    2026: the researcher knows the consent and the policy; we don't).

    Reads only. A Slack post is always anonymised (§11), whatever is asked.
    """
    db = _get_db(request)
    try:
        project = _check_project(db, project_id)
        if fmt == "slack":
            anonymise = True
        data = nbk.read(db, project)
        r = render.render(db, project, anonymise=anonymise, include_clips=clips, data=data)
        content: Any
        if fmt == "markdown":
            content = render.to_markdown(r)
        elif fmt == "rich":
            content = render.to_rich_html(r)
        else:
            content = render.to_slack_messages(r)
        out: dict[str, Any] = {
            "format": fmt,
            "anonymise": anonymise,
            "content": content,
            "manifest": [
                {
                    "n": c.n,
                    "blockId": c.block_id,
                    "session": c.session,
                    "participant": c.participant,
                    "start": c.start,
                    "end": c.end,
                    "path": c.path,
                }
                for c in r.manifest
            ],
            "leftOut": r.left_out,
            "clipsLeftOut": r.clips_left_out,
        }
        return out
    finally:
        db.close()


@router.get("/projects/{project_id}/notebook/export.docx")
def export_notebook_docx(project_id: int, request: Request, anonymise: bool = False) -> Response:
    """The saved notebook as a Word document. Clips stay out: a document has
    no folder beside it for them to sit in."""
    db = _get_db(request)
    try:
        project = _check_project(db, project_id)
        r = render.render(db, project, anonymise=anonymise, include_clips=False)
        filename = f"{safe_filename(project.name)}-notebook.docx"
        return Response(
            content=render.to_docx(r),
            media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            headers={"Content-Disposition": attachment_disposition(filename)},
        )
    finally:
        db.close()


@router.get("/projects/{project_id}/notebook/export.md")
def export_notebook_markdown(project_id: int, request: Request, anonymise: bool = False) -> Response:
    """Save Notebook As ▸ Markdown: the saved notebook as a Markdown file, without
    clips (a file has no folder beside it for them to sit in)."""
    db = _get_db(request)
    try:
        project = _check_project(db, project_id)
        r = render.render(db, project, anonymise=anonymise, include_clips=False)
        filename = f"{safe_filename(project.name)}-notebook.md"
        return Response(
            content=render.to_markdown(r),
            media_type="text/markdown; charset=utf-8",
            headers={"Content-Disposition": attachment_disposition(filename)},
        )
    finally:
        db.close()


@router.get("/projects/{project_id}/notebook/export.html")
def export_notebook_page(
    project_id: int, request: Request, anonymise: bool = False, locale: str = ""
) -> Response:
    """Export Notebook…'s page on its own, without clips: the read-only walker
    over the notebook's data, one file that opens from disk (§12.1, §12.3)."""
    from bristlenose.i18n import canonical_locale

    db = _get_db(request)
    try:
        project = _check_project(db, project_id)
        r = render.render(db, project, anonymise=anonymise, include_clips=False)
        page = render.to_page_html(
            r, locale=canonical_locale(locale) if locale else None, fallback_title=project.name or ""
        )
        filename = f"{safe_filename(project.name)}-notebook.html"
        return Response(
            content=page,
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": attachment_disposition(filename)},
        )
    finally:
        db.close()


class _ShareStart(BaseModel):
    anonymise: bool = False
    #: The UI language, for the page's embedded chrome strings (as the report export).
    locale: str = Field(default="", max_length=20)


@router.post("/projects/{project_id}/notebook/share")
async def start_notebook_share(
    project_id: int, request: Request, body: _ShareStart | None = None
) -> dict[str, Any]:
    """Cut and encode the open clips to send, then write the notebook's text
    beside them (§12.4), into ``<output>/notebook/``. Its own job queue."""
    import asyncio
    import uuid

    from starlette.concurrency import run_in_threadpool

    from bristlenose.i18n import canonical_locale
    from bristlenose.server import notebook_share as share
    from bristlenose.server.clip_backend import FFmpegBackend
    from bristlenose.server.routes.clips_export import (
        _load_session_media,
        _resolve_output_dir,
        _safe_clip_cues,
    )

    anonymise = body.anonymise if body else False
    ok, msg = FFmpegBackend().check_available()
    if not ok:
        raise HTTPException(status_code=422, detail=msg)
    existing = share._jobs.get(project_id)
    if existing and existing.get("status") == share.RUNNING:
        raise HTTPException(status_code=409, detail="A notebook export is already running")
    task = existing.get("task") if existing else None
    if task is not None and not task.done():
        raise HTTPException(status_code=409, detail="The last notebook export is still stopping")

    project_dir = request.app.state.project_dir
    output_dir = _resolve_output_dir(project_dir)
    if output_dir is None:
        raise HTTPException(status_code=400, detail="No project directory configured")
    if _writes_refused(request, str(output_dir)):
        # A fresh run has stashed the output: making the folder now would bring
        # back the directory it moved aside.
        return _refused_response()  # type: ignore[return-value]

    def prepare() -> tuple[Any, Any, Any, str]:
        db = _get_db(request)
        try:
            project = _check_project(db, project_id)
            data = nbk.read(db, project)
            rendered = render.render(
                db, project, anonymise=anonymise, include_clips=True, data=data
            )
            session_media, durations = _load_session_media(db, project_id, project_dir)
            planned, no_media = share.plan(
                rendered, session_media, durations,
                lambda spec: _safe_clip_cues(db, project_id, spec),
            )
            return rendered, planned, no_media, project.name or ""
        finally:
            db.close()

    # Reading, rendering and building every clip's subtitles: off the event loop.
    rendered, planned, no_media, rendered_title = await run_in_threadpool(prepare)

    job: dict[str, Any] = {
        "jobId": uuid.uuid4().hex,
        "status": share.RUNNING,
        "progress": 0,
        "total": len(planned),
        "anonymise": anonymise,
        "leftOut": rendered.left_out,
        "locale": canonical_locale(body.locale) if body and body.locale else None,
        "title": rendered_title,
    }
    share._jobs[project_id] = job
    job["task"] = asyncio.create_task(
        share.run(project_id, job, rendered, planned, no_media, output_dir / "notebook")
    )
    return share.status(project_id)


@router.get("/projects/{project_id}/notebook/share")
def notebook_share_status(project_id: int, request: Request) -> dict[str, Any]:
    from bristlenose.server import notebook_share as share

    db = _get_db(request)
    try:
        _check_project(db, project_id)
    finally:
        db.close()
    return share.status(project_id)


def _finished_share(request: Request, project_id: int, job: str | None = None) -> tuple[Path, str]:
    """The folder holding the share export just finished, and the project's
    name. Refused unless that export finished in this server's life, and, when
    ``job`` names one, unless it is that export: a caller fetching file by file
    must never get one file of one export and the next of another (review,
    9 Dec 2026: another window's export could start between two fetches)."""
    from bristlenose.server import notebook_share as share
    from bristlenose.server.routes.clips_export import _resolve_output_dir

    db = _get_db(request)
    try:
        project = _check_project(db, project_id)
        name = project.name or ""
    finally:
        db.close()
    output_dir = _resolve_output_dir(request.app.state.project_dir)
    if output_dir is None:
        raise HTTPException(status_code=400, detail="No project directory configured")
    dest = output_dir / "notebook"
    if share.unsafe_folder(dest):
        raise HTTPException(status_code=409, detail="unsafe_folder")
    # Only the export just made: after a cancel or a failure, or with none made
    # since the server started, the folder holds an earlier export, which may
    # carry names the researcher asked to leave out, or quotes since hidden
    # (security review, 6 Dec 2026).
    st = share.status(project_id)
    if st.get("status") not in (share.COMPLETED, share.INCOMPLETE):
        raise HTTPException(status_code=409, detail="no_finished_export")
    if job is not None and st.get("jobId") != job:
        raise HTTPException(status_code=409, detail="another_export")
    return dest, name


@router.get("/projects/{project_id}/notebook/share/files")
def notebook_share_files(
    project_id: int,
    request: Request,
    fmt: str = Query("html", alias="format", pattern="^(html|md|docx)$"),
    job: str | None = None,
) -> dict[str, Any]:
    """The last share export's files, by name: the chosen file and its clips.
    The Mac's Save Notebook As writes them into the folder the researcher
    named, one at a time (``share/file``), where a browser takes the zip."""
    from bristlenose.server import notebook_share as share

    dest, _name = _finished_share(request, project_id, job)
    try:
        return {"files": share.export_files(dest, fmt)}
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="No notebook export to download") from None


@router.get("/projects/{project_id}/notebook/share/file")
def notebook_share_file(
    project_id: int,
    request: Request,
    name: str,
    fmt: str = Query("html", alias="format", pattern="^(html|md|docx)$"),
    job: str | None = None,
) -> Response:
    """One file of the last share export, by a name ``share/files`` listed.
    Anything else is refused: the list is the only way in."""
    from fastapi.responses import FileResponse

    from bristlenose.server import notebook_share as share

    dest, _name = _finished_share(request, project_id, job)
    try:
        listed = share.export_files(dest, fmt)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="No notebook export to download") from None
    if name not in listed:
        raise HTTPException(status_code=404, detail="Not in the last notebook export")
    return FileResponse(dest / name)


@router.get("/projects/{project_id}/notebook/share/download")
def download_notebook_share(
    project_id: int,
    request: Request,
    fmt: str = Query("html", alias="format", pattern="^(html|md|docx)$"),
) -> Response:
    """The last share export as one zip: the chosen file with its clips beside
    it (owner, 3 Dec 2026: an open clip travels with what is published)."""
    from bristlenose.server import notebook_share as share

    dest, project_name = _finished_share(request, project_id)
    name = safe_filename(f"{project_name} notebook")
    try:
        data = share.zip_export(dest, fmt, name)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="No notebook export to download") from None
    return Response(
        content=data,
        media_type="application/zip",
        headers={"Content-Disposition": attachment_disposition(f"{name}.zip")},
    )


@router.post("/projects/{project_id}/notebook/share/cancel")
def cancel_notebook_share(project_id: int, request: Request) -> dict[str, Any]:
    from bristlenose.server import notebook_share as share

    db = _get_db(request)
    try:
        _check_project(db, project_id)
    finally:
        db.close()
    job = share._jobs.get(project_id)
    if job and job.get("status") == share.RUNNING:
        job["status"] = share.CANCELLED  # the clip being cut finishes; no more start
    return share.status(project_id)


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

    # The envelope adds the block fields to the document, so allow them room.
    cap = limits()["doc_bytes"] + 1000 * (2 * limits()["title_note_chars"] + 200)
    too_large = JSONResponse(status_code=413, content={"detail": "too large", "reason": "too_large"})
    # Refused before it is read, not after: by its declared length, and by
    # what has arrived, so an oversized body is never held whole in memory
    # (security review, 6 Dec 2026).
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > cap:
        return too_large
    chunks: list[bytes] = []
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > cap:
            return too_large
        chunks.append(chunk)
    raw = b"".join(chunks)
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
    except OperationalError:
        # Busy past the timeout: 503, as the save and the add answer (review, 6 Dec).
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
    except OperationalError:
        # Busy past the timeout: 503, as the save and the add answer (review, 6 Dec).
        db.rollback()
        return _locked()
    finally:
        db.close()


@router.post("/projects/{project_id}/notebook/lease/release")
def post_release_lease(project_id: int, body: _Lease, request: Request) -> Any:
    db = _get_db(request)
    try:
        project = _check_project(db, project_id)
        nbk.release_lease(db, project, body.client)
        return {"status": "ok"}
    except OperationalError:
        # Busy past the timeout: 503, as the save and the add answer (review, 6 Dec).
        db.rollback()
        return _locked()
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
    except OperationalError:
        # Busy past the timeout: 503, as the save and the add answer (review, 6 Dec).
        db.rollback()
        return _locked()
    finally:
        db.close()
