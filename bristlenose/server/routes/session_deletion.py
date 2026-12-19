"""Delete Session over HTTP: what it would delete, then the delete (docs/design-delete-session.md).

``GET …/deletion`` is the confirmation's content: the files that go, the work that goes with
them, and a refusal code when it can't be done now. ``POST …/delete`` takes the digest that
answer carried and refuses (409) when the folder no longer matches it, so a sheet left open
while files changed never deletes what it didn't list. Both surfaces word the refusal
themselves; the codes are ``session_deletion.REFUSE_*``.
"""

from __future__ import annotations

import logging
import re
import threading
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session

from bristlenose.server import busy
from bristlenose.server.models import Project
from bristlenose.stages.s01_ingest import DELETED_DIR_NAME

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api")

_SID = re.compile(r"s[1-9]\d*")
#: One delete at a time in this serve; a preview never finishes a cut-off delete under one.
_deleting = threading.Lock()


class DeletionFile(BaseModel):
    #: Relative to the study's folder, as the sheet lists it.
    path: str
    #: Ingest set it aside (a copy, or added after the session was analysed).
    added_later: bool = False


class DeletionLoss(BaseModel):
    """The researcher's work that goes with the session, in the Re-analyse sheet's words."""

    edited_quotes: int = 0
    tags: int = 0
    starred_quotes: int = 0
    renamed_speakers: int = 0
    hidden_quotes: int = 0
    transcript_edits: int = 0
    speaker_picks: int = 0
    removed_badges: int = 0


class DeletionPreview(BaseModel):
    session_id: str
    session_number: int
    project_name: str
    quotes: int
    #: Null when the study's database could not be counted: the sheet says so.
    loss: DeletionLoss | None
    files: list[DeletionFile]
    last_session: bool
    #: Null when the delete can go ahead; otherwise a ``REFUSE_*`` code.
    refusal: str | None
    digest: str


class DeleteRequest(BaseModel):
    digest: str


class DeleteOutcome(BaseModel):
    trashed: list[str]
    #: Moved to the "Deleted by Bristlenose" folder: the sheet says so and offers to show it.
    binned: list[str]
    bin_folder: str


def _project(db: Session, project_id: int) -> Project:
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    return project


def _checked_sid(session_id: str) -> str:
    if not _SID.fullmatch(session_id):
        raise HTTPException(status_code=404, detail="Session not found")
    return session_id


@router.get(
    "/projects/{project_id}/sessions/{session_id}/deletion", response_model=DeletionPreview,
)
def get_deletion(project_id: int, session_id: str, request: Request) -> DeletionPreview:
    from bristlenose import session_deletion as sd

    sid = _checked_sid(session_id)
    db: Session = request.app.state.db_factory()
    try:
        project = _project(db, project_id)
        project_dir, name = Path(project.input_dir), project.name
    finally:
        db.close()
    preview = sd.prepare(project_dir, sid, busy_kinds=busy.active_kinds())
    if preview.refusal == sd.REFUSE_UNFINISHED and _deleting.acquire(blocking=False):
        # An earlier delete in this serve stopped partway (its purge raised): finish it here,
        # rather than refuse every delete until the serve restarts.
        try:
            # Marked, then read, as the POST does: a recovery purges and deletes rows, so it
            # must not run under a pass that reads them (found by review, 19 Dec 2026).
            with busy.working("delete"):
                if not [k for k in busy.active_kinds() if k != "delete"]:
                    # Never waited for: another process holding the lock leaves it
                    # unfinished, and the preview says so.
                    sd.finish_unfinished(project_dir, request.app.state.db_factory, wait=0)
                    request.app.state.data_version = (
                        getattr(request.app.state, "data_version", 0) + 1
                    )
        except sd.DeleteInProgressError:
            logger.info("a delete is in flight in another process; left unfinished")
        except Exception:
            logger.warning("could not finish a delete that was cut off", exc_info=True)
        finally:
            _deleting.release()
        preview = sd.prepare(project_dir, sid, busy_kinds=busy.active_kinds())
    loss = None
    if preview.counts is not None:
        c = preview.counts
        loss = DeletionLoss(
            edited_quotes=c.edited_quotes, tags=c.tags, starred_quotes=c.starred_quotes,
            renamed_speakers=c.renamed_speakers, hidden_quotes=c.hidden_quotes,
            transcript_edits=c.transcript_edits, speaker_picks=c.speaker_picks,
            removed_badges=c.removed_badges,
        )
    return DeletionPreview(
        session_id=sid, session_number=preview.session_number, project_name=name,
        quotes=preview.quotes, loss=loss,
        files=[DeletionFile(path=f.rel, added_later=f.set_aside) for f in preview.files],
        last_session=preview.last_session, refusal=preview.refusal, digest=preview.digest,
    )


@router.post(
    "/projects/{project_id}/sessions/{session_id}/delete", response_model=DeleteOutcome,
)
def post_delete(
    project_id: int, session_id: str, body: DeleteRequest, request: Request,
) -> DeleteOutcome:
    from bristlenose import session_deletion as sd

    sid = _checked_sid(session_id)
    db: Session = request.app.state.db_factory()
    try:
        project_dir = Path(_project(db, project_id).input_dir)
    finally:
        db.close()
    trash = sd.system_trash if sd.has_system_trash() else None
    try:
        # Busy while it runs, so the Mac doesn't stop this serve mid-purge.
        with _deleting:
            # Marked first, then read: a paid pass marks itself and then waits for a delete
            # (``busy.wait_for_deletes``), so of two that start together one sees the other.
            with busy.working("delete"):
                kinds = [k for k in busy.active_kinds() if k != "delete"]
                outcome = sd.delete(
                    project_dir, sid, body.digest, busy_kinds=kinds, trash=trash,
                    db_factory=request.app.state.db_factory,
                )
    except sd.DeletionRefusedError as exc:
        raise HTTPException(status_code=409, detail=exc.code) from None
    except sd.DeletionFailedError as exc:
        if exc.stranded:
            logger.warning("a session's files couldn't be moved, nor all put back", exc_info=True)
            raise HTTPException(status_code=500, detail="files_stranded") from None
        logger.warning("a session's files couldn't be moved; nothing was deleted", exc_info=True)
        raise HTTPException(status_code=500, detail="files_not_moved") from None
    # Every open window polls the condition and refetches its lenses when this moves.
    request.app.state.data_version = getattr(request.app.state, "data_version", 0) + 1
    return DeleteOutcome(
        trashed=outcome.trashed, binned=outcome.binned,
        bin_folder=str(project_dir / DELETED_DIR_NAME),
    )
