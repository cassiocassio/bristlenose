"""Pipeline-run readiness endpoint.

Exposes the most recent ``run_completed`` for a project, populated by
``event_watcher`` AFTER the post-completion SQLite re-import finishes.
The SPA polls this endpoint and refetches its content stores when the
``run_id`` changes — see ``frontend/src/contexts/LastRunStore.ts``.

Response shape is intentionally minimal — the events log is sibling to
PII / LLM-call re-identification keys; only what the SPA needs to keep
itself in sync is exposed.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from bristlenose.server.models import Project
from bristlenose.server.models import Session as SessionModel  # noqa: F401

router = APIRouter(prefix="/api")


class LastRunResponse(BaseModel):
    """The DATA VERSION: the run whose import the database holds. Pinned: do not extend.

    Set only after a successful re-import (or seeded from the report at
    startup). It is not "the latest run" — that is ``/condition`` — and a failed
    or running re-run never moves it.
    """

    run_id: str
    outcome: str
    completed_at: str


@router.get(
    "/projects/{project_id}/last-run",
    response_model=LastRunResponse | None,
)
def get_last_run(
    project_id: int,
    request: Request,
) -> LastRunResponse | None:
    """Return the latest ``run_completed`` info, or ``null`` if none yet."""
    db = request.app.state.db_factory()
    try:
        if not db.get(Project, project_id):
            raise HTTPException(status_code=404, detail="Project not found")
    finally:
        db.close()

    last_run = getattr(request.app.state, "last_run", {}) or {}
    entry = last_run.get(project_id)
    if entry is None:
        return None
    return LastRunResponse(**entry)


class ConditionResponse(BaseModel):
    """What the project is doing — the reducer's answer plus server-only facts.

    ``condition`` is ``bristlenose.run_condition.Condition.to_wire()``: the same
    shape the shared fixture pins, so the SPA and the Mac read one vocabulary.
    ``importing`` / ``import_failed_run_id`` are the server's overlay: facts the
    events log cannot carry because only this process knows them.
    ``/last-run`` stays the data version — do not fold this into it.
    """

    condition: dict[str, Any]
    importing: str | None = None
    import_failed_run_id: str | None = None
    policy: str
    #: Bumped after each per-session import during a run; the SPA refetches
    #: when it moves (docs/design-progressive-lenses.md §3.2). Also when a run
    #: ends without a whole report or a restored stash lifts the overlay
    #: (``server/progressive.py``); not at a whole import — ``/last-run`` moves
    #: then. Not a run id, not a time.
    data_version: int = 0
    #: Lens id → selectable now (``server/lens_readiness.py``).
    lenses: dict[str, bool] = Field(default_factory=dict)
    #: The notebook's revision, or ``None`` before it has one. The open editor
    #: fetches the evidence changes when it moves, and never reloads its document
    #: on ``data_version`` (docs/design-notebook.md §4.5).
    notebook_revision: int | None = None


@router.get(
    "/projects/{project_id}/condition",
    response_model=ConditionResponse,
)
def get_condition(project_id: int, request: Request) -> ConditionResponse:
    """The project's condition, as the status page and banner see it."""
    from bristlenose.output_paths import project_output_dir
    from bristlenose.server.models import Notebook
    from bristlenose.server.status_page import policy_from_env

    db = request.app.state.db_factory()
    try:
        if not db.get(Project, project_id):
            raise HTTPException(status_code=404, detail="Project not found")
        notebook_revision = (
            db.query(Notebook.revision).filter(Notebook.project_id == project_id).scalar()
        )
    finally:
        db.close()

    state = request.app.state
    project_dir = getattr(state, "project_dir", None)
    if project_dir is None:
        raise HTTPException(status_code=404, detail="No project directory")
    from bristlenose.server.app import current_condition

    condition = current_condition(request.app, project_output_dir(project_dir))
    overlay = getattr(state, "import_overlay", None) or {}
    from bristlenose.server.lens_readiness import lens_readiness
    from bristlenose.server.signal_snapshots import (
        latest_completed_snapshot,
        signals_preparing,
        snapshot_has_cards,
    )

    # Signals is withheld while its first report with cards is being built.
    # With a report to show (even an older one), the lens stays lit: a rebuild
    # never takes away what is already readable.
    withheld = False
    if signals_preparing(state):
        snapshot_db = state.db_factory()
        try:
            withheld = not snapshot_has_cards(latest_completed_snapshot(snapshot_db, project_id))
        finally:
            snapshot_db.close()

    return ConditionResponse(
        condition=condition.to_wire(),
        importing=overlay.get("importing"),
        import_failed_run_id=overlay.get("failed_run_id"),
        policy=policy_from_env().value,
        data_version=getattr(state, "data_version", 0),
        lenses=lens_readiness(
            getattr(state, "progress", None), signals_preparing=withheld,
        ),
        notebook_revision=notebook_revision,
    )
