"""FastAPI application factory."""

from __future__ import annotations

import asyncio
import json
import logging
import mimetypes
import os
import re
import secrets
import traceback
from collections.abc import AsyncIterator, Awaitable, Callable
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.engine import URL, Engine
from starlette.middleware.cors import CORSMiddleware
from starlette.middleware.gzip import GZipMiddleware
from starlette.requests import Request
from starlette.responses import PlainTextResponse, Response

from bristlenose import startup_trace
from bristlenose.models import AUDIO_EXTENSIONS, VIDEO_EXTENSIONS
from bristlenose.ports import DEFAULT_SERVE_PORT
from bristlenose.run_condition import Condition
from bristlenose.server.db import (
    StudyChangedElsewhereError,
    create_session_factory,
    db_url_for_project,
    get_engine,
    init_db,
)
from bristlenose.server.middleware import (
    BearerTokenMiddleware,
    LoopbackHostMiddleware,
    auth_cookie_name,
)
from bristlenose.server.perf_timing import ServerTimingMiddleware
from bristlenose.server.perf_timing import enabled as server_timing_enabled
from bristlenose.server.refusal import RefusalError, refusal_handler
from bristlenose.server.routes.autocode import router as autocode_router
from bristlenose.server.routes.clips_export import router as clips_export_router
from bristlenose.server.routes.codebook import router as codebook_router
from bristlenose.server.routes.codebook_builder import (
    router as codebook_builder_router,
)
from bristlenose.server.routes.dashboard import router as dashboard_router
from bristlenose.server.routes.data import router as data_router
from bristlenose.server.routes.discussion import router as discussion_router
from bristlenose.server.routes.doctor import router as doctor_router
from bristlenose.server.routes.export import router as export_router
from bristlenose.server.routes.figjam import router as figjam_router
from bristlenose.server.routes.health import router as health_router
from bristlenose.server.routes.miro import router as miro_router
from bristlenose.server.routes.pipeline import router as pipeline_router
from bristlenose.server.routes.preferences import router as preferences_router
from bristlenose.server.routes.quotes import router as quotes_router
from bristlenose.server.routes.quotes_export import router as quotes_export_router
from bristlenose.server.routes.reanalyse import router as reanalyse_router
from bristlenose.server.routes.runs import router as runs_router
from bristlenose.server.routes.screens import router as screens_router
from bristlenose.server.routes.screens_export import router as screens_export_router
from bristlenose.server.routes.session_deletion import router as session_deletion_router
from bristlenose.server.routes.sessions import router as sessions_router
from bristlenose.server.routes.signals import router as analysis_router
from bristlenose.server.routes.tag_overview import router as tag_overview_router
from bristlenose.server.routes.tapestry import router as tapestry_router
from bristlenose.server.routes.transcript import router as transcript_router
from bristlenose.server.status_page import detect_status, render_page

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

    from bristlenose.events import RunCompletedEvent

logger = logging.getLogger(__name__)

_STATIC_DIR = Path(__file__).parent / "static"
# Repo root — two levels up from bristlenose/server/app.py
_REPO_ROOT = Path(__file__).resolve().parent.parent.parent

#: On every token-bearing HTML page: no other site may frame it. The token comes from the
#: HTML, so a framed report is fully authenticated and an overlay could steer its clicks.
#: 'self', not 'none': the style guide and keyline lab frame /report/ pages themselves.
_FRAME_HEADERS: dict[str, str] = {
    "Content-Security-Policy": "frame-ancestors 'self'",
    "X-Frame-Options": "SAMEORIGIN",
}


def _schedule_missing_signal_snapshot(
    app: FastAPI,
    session_factory: Callable[[], Session],
    project_dir: Path,
) -> asyncio.Task[None]:
    """Create the first durable Signals artifact without making it a user task.

    A study that predates durable signal snapshots already has the meaningful
    research work (codebooks and accepted tags), but no reader-facing
    narrative.  A later release can also tighten the *narrative contract* —
    for example, adding attributable causal fragments to the evidence bullets.
    When a cloud model becomes available, opening that study is enough to
    quietly materialise the missing or superseded artifact.

    This is deliberately a lifecycle repair, not a reader-route side effect.
    It runs once per sidecar lifetime, skips offline/local providers, and
    replaces an existing snapshot only when its explicit reader-contract
    version is older. Subsequent meaningful research changes are owned by
    their normal codebook/new-interview lifecycle hooks.
    """

    # The reader route uses this only to decide whether an otherwise-absent
    # first snapshot is genuinely on its way.  It is never product chrome.
    app.state.initial_signal_snapshot_pending = True

    async def _materialise_missing() -> None:
        from bristlenose.config import load_settings
        from bristlenose.server.elaboration import _has_api_key
        from bristlenose.server.models import Project
        from bristlenose.server.routes.signals import materialise_completed_signal_snapshot
        from bristlenose.server.signal_snapshots import (
            SIGNAL_SNAPSHOT_PAYLOAD_VERSION,
            latest_completed_snapshot,
        )

        db: Session | None = None
        try:
            settings = getattr(app.state, "settings", None) or load_settings()
            if settings.llm_provider == "local" or not _has_api_key(settings):
                return

            db = session_factory()
            # The app normally serves project row 1, but keeping this per row
            # makes an imported or repaired database no less self-healing.
            project_ids = [project_id for (project_id,) in db.query(Project.id).order_by(Project.id)]
            for project_id in project_ids:
                snapshot = latest_completed_snapshot(db, project_id)
                if (
                    snapshot is not None
                    and snapshot.payload_version >= SIGNAL_SNAPSHOT_PAYLOAD_VERSION
                ):
                    continue
                source = (
                    "startup_missing_snapshot"
                    if snapshot is None
                    else "startup_snapshot_upgrade"
                )
                logger.info(
                    "materialising durable Signals snapshot for project %s (%s)",
                    project_id,
                    source,
                )
                await materialise_completed_signal_snapshot(
                    db,
                    project_id,
                    source=source,
                    project_dir=project_dir,
                )
        except asyncio.CancelledError:
            raise
        except Exception:
            # A first narrative is an enhancement to an otherwise readable
            # report.  It must never make the sidecar fail to start.
            logger.exception("could not materialise a missing Signals snapshot on startup")
        finally:
            if db is not None:
                db.close()
            app.state.initial_signal_snapshot_pending = False

    return asyncio.create_task(
        _materialise_missing(), name="bristlenose-initial-signals-snapshot",
    )


def create_app(
    project_dir: Path | None = None,
    dev: bool = False,
    db_url: str | URL | None = None,
    verbose: bool = False,
    report_gate_disabled: bool = False,
) -> FastAPI:
    """Create and configure the FastAPI application.

    Args:
        project_dir: Path to a project's bristlenose-output/ directory.
                     When provided, serves the report files.
        dev: When True, enable dev features (playground, admin, dev routes).
             When the Vite dev server is running (``serve --dev``), also uses
             HMR HTML instead of the built bundle.
        db_url: Override database URL (e.g. "sqlite://" for in-memory tests).
        verbose: When True, terminal handler shows DEBUG-level messages.

    In ``serve --dev`` mode uvicorn calls this factory with no arguments on
    reload.  The CLI stashes ``project_dir`` in ``_BRISTLENOSE_PROJECT_DIR``
    so the factory can recover it.
    """
    # Recover project_dir, dev, and verbose flags from env when called by uvicorn reload
    if project_dir is None:
        env_dir = os.environ.get("_BRISTLENOSE_PROJECT_DIR")
        if env_dir:
            project_dir = Path(env_dir)
    if not dev and os.environ.get("_BRISTLENOSE_DEV") == "1":
        dev = True
    if not verbose and os.environ.get("_BRISTLENOSE_VERBOSE") == "1":
        verbose = True

    # HMR mode: serve --dev uses uvicorn reload with a factory pattern.
    # When the _BRISTLENOSE_DEV env var is set, the Vite dev server should be
    # running alongside — use HMR HTML.  When dev=True is passed directly
    # (e.g. from run --dev), use the built bundle with the dev flag injected.
    hmr = os.environ.get("_BRISTLENOSE_DEV") == "1"

    # Persistent log file — writes to <output_dir>/.bristlenose/bristlenose.log
    # alongside the per-project SQLite DB.  Controlled by BRISTLENOSE_LOG_LEVEL
    # (default INFO).  Terminal verbosity is separate (-v on the CLI).
    if project_dir is not None:
        # The log sits beside the database, which is created eagerly under the
        # (possibly future) output folder — so the log is too.
        from bristlenose.logging import setup_logging
        from bristlenose.output_paths import project_output_dir
        from bristlenose.server.db import refuse_a_newer_study, refuse_an_unconsented_upgrade
        from bristlenose.utils.output_backup import RestoreOutcome, reclaim_after_crash
        from bristlenose.utils.study_startup import require_study_startup

        # A study a newer build wrote is refused first: before the recovery below moves
        # anything, and before the startup check, which can't read a newer build's
        # events and would refuse it for the wrong reason (docs/design-schema-evolution.md
        # R9; review, 11 Dec 2026).
        refuse_a_newer_study(project_output_dir(project_dir))
        # A .dmg beta or Debug build asks before an upgrade no release could open
        # (plan step 6), before the recovery below moves anything.
        refuse_an_unconsented_upgrade(project_output_dir(project_dir))
        require_study_startup(project_output_dir(project_dir))

        # A crashed run's backup goes back BEFORE anything creates the output
        # folder: once the log and database exist there, the folder looks like
        # a run's start-up and the reclaim declines (output_backup docstring).
        reclaimed = reclaim_after_crash(project_output_dir(project_dir))
        setup_logging(output_dir=project_output_dir(project_dir), verbose=verbose)
        # The reclaim ran before the log file existed, so its own lines went to
        # stderr only, which nobody reads in the Mac app. Say it again where
        # the project's log is (review, 15 Oct 2026) — and never reassuringly
        # when it failed.
        if reclaimed.report_is_back:
            logging.getLogger(__name__).warning(
                "put back the report a crashed run had set aside: %s", reclaimed.value,
            )
        elif reclaimed is RestoreOutcome.REPLACED:
            logging.getLogger(__name__).warning(
                "a crashed Re-analyse had analysed a session, so its analysis is the "
                "report and the one it set aside is deleted",
            )
        elif reclaimed is RestoreOutcome.CARRY_INCOMPLETE:
            logging.getLogger(__name__).warning(
                "a crashed Re-analyse had analysed a session, so its analysis is the "
                "report; the one it set aside is kept until an exported folder in it moves",
            )
        elif reclaimed is RestoreOutcome.FAILED:
            from bristlenose.utils.output_backup import backup_path_for

            logging.getLogger(__name__).error(
                "could not put back the report a crashed run had set aside; it is at %s",
                backup_path_for(project_output_dir(project_dir)),
            )

    # Swagger and the schema are a developer convenience: they answer without a token and
    # Swagger loads its page from a CDN, so a normal serve has neither (T24).
    app = FastAPI(
        title="Bristlenose",
        docs_url="/api/docs" if dev else None,
        openapi_url="/openapi.json" if dev else None,
        redoc_url=None,
    )

    # A refusal names itself on the wire: `detail` stays the English string every
    # existing reader expects, and `reason` rides alongside it so the UI can
    # localise without grepping prose. See bristlenose/server/refusal.py.
    app.add_exception_handler(RefusalError, refusal_handler)

    # Another build upgraded the study under this serve (db.guard_commits): the write
    # was rolled back. One sentence, never a 500 (docs/design-schema-evolution.md).
    @app.exception_handler(StudyChangedElsewhereError)
    async def _study_changed_elsewhere(_request: Request, exc: Exception) -> JSONResponse:
        return JSONResponse(status_code=409, content={"detail": str(exc)})

    # Surface tracebacks for unhandled exceptions — FastAPI's default 500
    # handler swallows them.  Always logs to bristlenose.log; returns the
    # traceback in the response body only when BOTH dev=True AND
    # BRISTLENOSE_DEBUG_500=1 (debugging sandbox / packaging issues).  The
    # double gate stops a stale env var in a shipping sidecar from leaking
    # tracebacks.  See docs/design-desktop-asset-serving.md and SECURITY.md.
    _debug_500 = dev and os.environ.get("BRISTLENOSE_DEBUG_500") == "1"

    @app.exception_handler(Exception)
    async def _log_unhandled(request: Request, exc: Exception) -> PlainTextResponse:
        tb = traceback.format_exc()
        logger.error(
            "unhandled %s on %s", type(exc).__name__, request.url.path, exc_info=exc
        )
        if _debug_500:
            return PlainTextResponse(tb, status_code=500)
        return PlainTextResponse("Internal Server Error", status_code=500)

    # --- Localhost access control token ---
    # Separates other local accounts from report data; same-user processes
    # can still obtain the token. See SECURITY.md.
    # Recover existing token on uvicorn reload, or generate a fresh one.
    auth_token = os.environ.get("_BRISTLENOSE_AUTH_TOKEN") or secrets.token_urlsafe(32)
    os.environ["_BRISTLENOSE_AUTH_TOKEN"] = auth_token
    app.state.auth_token = auth_token
    # MCP-scoped token: the one credential that deliberately leaves the
    # trust boundary (the Connect Agent sheet puts it in another vendor's
    # config file). When the host injects one, /mcp validates against it
    # ONLY and it opens nothing else — an agent holding it cannot reach
    # /api/* (participant names, curation writes). Absent (the CLI), /mcp
    # falls back to the server token and behaviour is unchanged.
    app.state.mcp_token = os.environ.get("_BRISTLENOSE_MCP_TOKEN") or None
    # On the desktop the scoped token is not optional: the host publishes it
    # into a file another vendor's process reads, so a serve that never got
    # one (nil on the cold path, empty in a standby claim) must close /mcp
    # rather than fall back to the server token, which opens /api/* too.
    app.state.mcp_requires_scoped_token = (
        os.environ.get("_BRISTLENOSE_HOSTED_BY_DESKTOP") == "1"
    )
    # Identifies THIS serve process, fresh every start. A proxy that reads a
    # handshake file off disk compares it against /api/health before sending
    # the bearer anywhere: the port is kernel-assigned and ephemeral, so a
    # handshake surviving a SIGKILL can name a port something else now owns,
    # and transmitting a durable credential to that squatter is the failure
    # this closes. It also catches PID reuse (stronger than a pid, and
    # readable from a JS proxy with no libproc binding) and makes a
    # handshake that names project A while B is served detectable rather
    # than silent. A nonce, not a secret — safe on the auth-exempt route.
    app.state.mcp_instance_id = secrets.token_hex(8)
    # Desktop-hosted sidecars delete their own handshake file on graceful
    # exit (the instance_id match means we can never delete a successor's).
    # Gated on the host env var: only a desktop host ever writes one, and
    # the gate keeps test-suite create_app churn from stacking atexit
    # handlers. Symmetric with install_parent_death_watcher's gate in cli.
    if os.environ.get("_BRISTLENOSE_HOSTED_BY_DESKTOP") == "1":
        from bristlenose.server.lifecycle import install_handshake_cleanup

        install_handshake_cleanup(app.state.mcp_instance_id)
    # Print BEFORE the "Report:" readiness line so ServeManager.swift
    # has the token before transitioning to .running. Only the desktop host
    # reads this machine line; CLI users receive the token in the entry link.
    if os.environ.get("_BRISTLENOSE_HOSTED_BY_DESKTOP") == "1":
        print(f"[bristlenose] auth-token: {auth_token}", flush=True)
        # Tell the host when a call this sidecar makes on its own is refused (a signal
        # refresh, the re-apply after a run): nothing else carries it there. Registered
        # only here, so a run subprocess and a CLI serve print nothing.
        import sys
        import threading

        from bristlenose.llm.refusal_report import set_refusal_sink

        _refusal_lock = threading.Lock()

        def _say_refusal(line: str) -> None:
            # One write under a lock: print() writes the text and the newline apart, and
            # concurrent batches could fuse two lines into one the host cannot read.
            with _refusal_lock:
                sys.stdout.write(line + "\n")
                sys.stdout.flush()

        set_refusal_sink(_say_refusal)

    # Cache-Control: no-store on /api/projects/* — defence-in-depth for the
    # desktop multi-project switch. WKWebView is torn down on project change
    # (SwiftUI `.id(project.id)` reset), but a stale HTTP cache entry could
    # still leak project A's data into project B's first paint. no-store
    # prevents any cache layer (WKWebView HTTP cache, intermediate proxy,
    # browser back/forward cache) from holding /api/projects/* responses
    # across the switch. See `desktop/Bristlenose/Bristlenose/ServeManager.swift`
    # `switchProject(to:)` for the Swift side.
    @app.middleware("http")
    async def _no_store_for_project_api(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        response = await call_next(request)
        if request.url.path.startswith("/api/projects/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    # Bearer token middleware — must be added before CORS so it runs after CORS
    # in the middleware stack (Starlette processes middleware in reverse order).
    app.add_middleware(BearerTokenMiddleware)

    # Block cross-origin requests — serve mode is localhost-only, no reason for
    # any other origin to call the API.  Same-origin requests are unaffected.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # GZip: compresses text responses (JSON, HTML, CSS, JS).  Added after
    # CORS/auth so it wraps outermost (compresses the final response).  BREACH
    # is not a concern — no user input is reflected in token-bearing responses.
    app.add_middleware(GZipMiddleware, minimum_size=500, compresslevel=1)

    # Server-Timing (perf moment timer): off unless --dev or BRISTLENOSE_SERVER_TIMING=1.
    # Added before the loopback gate so that gate stays outermost.
    if server_timing_enabled(dev):
        app.add_middleware(ServerTimingMiddleware)

    # DNS-rebinding gate: refuse any Host that is not loopback. Added LAST so it
    # wraps outermost — a foreign Host is refused before routing, auth, /mcp,
    # /admin or the token-bearing SPA HTML ever run. CORS cannot do this job:
    # a rebound page is same-origin to the browser. See LoopbackHostMiddleware.
    app.add_middleware(LoopbackHostMiddleware)

    # Per-project DB: derive path from project_dir unless explicitly overridden.
    # A study's own database binds its connections under the study folder's
    # settle lock, so a run swapping the output folder cannot land between a
    # connection's main file and its write-ahead log (db.get_engine).
    study_output_dir: Path | None = None
    if db_url is None and project_dir is not None:
        from bristlenose.output_paths import project_output_dir

        db_url = db_url_for_project(project_dir)
        study_output_dir = project_output_dir(project_dir)

    startup_trace.mark("create-app-start")
    engine = get_engine(db_url, study_output_dir=study_output_dir)
    init_db(engine)
    startup_trace.mark("database-ready")
    # What the pool is attached to is what is on disk NOW, before anything else
    # runs: read after the startup import, a restore landing during it was
    # recorded as attached while the pool held the tree the restore set aside
    # (lifecycle register row 53).
    attached_at_connect = (
        _attached_files(project_dir, engine) if project_dir is not None else None
    )
    session_factory = create_session_factory(engine)

    # Store session factory, DB URL, and project dir in app state for dependency injection
    app.state.db_factory = session_factory
    app.state.db_url = db_url or ""
    app.state.project_dir = project_dir
    app.state.dev = dev
    app.state.report_gate_disabled = report_gate_disabled

    app.include_router(health_router)
    app.include_router(preferences_router)
    app.include_router(doctor_router)
    app.include_router(analysis_router)
    app.include_router(autocode_router)
    app.include_router(clips_export_router)
    app.include_router(screens_export_router)
    app.include_router(codebook_router)
    app.include_router(codebook_builder_router)
    app.include_router(dashboard_router)
    app.include_router(export_router)
    app.include_router(quotes_export_router)
    app.include_router(runs_router)
    app.include_router(sessions_router)
    app.include_router(session_deletion_router)
    app.include_router(tapestry_router)
    app.include_router(tag_overview_router)
    app.include_router(screens_router)
    app.include_router(reanalyse_router)
    app.include_router(discussion_router)
    app.include_router(quotes_router)
    app.include_router(transcript_router)
    app.include_router(data_router)
    app.include_router(miro_router)
    app.include_router(figjam_router)
    app.include_router(pipeline_router)

    # Codebook lab — the dynamic-codebook-builder experiment. Gated on a feature
    # flag (default OFF since 20 Sep 2026) rather than --dev; enable with
    # BRISTLENOSE_EXPERIMENTAL_CODEBOOK_LAB=1. Default-off honours the graduation
    # gate in docs/design-dynamic-codebook-builder.md — the page is English-only
    # inline CSS and had been reaching public channels. Because the gate is the
    # flag alone, --dev does not bring it back: set the env var. The page is
    # served outside /api so
    # a plain browser nav isn't blocked by the bearer-token middleware; it embeds
    # the token for its own fetches. The lab endpoints ride codebook_lab_router
    # (same /api/dev prefix), so only those dev-prefixed paths exist in prod.
    from bristlenose.config import load_settings

    # Read through the app.state.settings-or-load_settings seam (per
    # server/CLAUDE.md) so an injected settings object is honoured.
    startup_trace.mark("settings-begin")
    _settings = getattr(app.state, "settings", None) or load_settings()
    startup_trace.mark("settings-loaded")
    if _settings.experimental_codebook_lab:
        from bristlenose.server.routes.dev import (
            build_codebook_lab_html,
            codebook_lab_router,
        )

        app.include_router(codebook_lab_router)

        @app.get("/codebook-lab", include_in_schema=False)
        def _codebook_lab() -> HTMLResponse:
            return HTMLResponse(build_codebook_lab_html(app.state.auth_token))

    # Chat lens lab — the cited-question-box experiment (docs/design-chat-lens.md
    # §6). Same shipping shape and page/token pattern as the codebook lab above;
    # disable with BRISTLENOSE_EXPERIMENTAL_CHAT_LENS=0.
    if _settings.experimental_chat_lens:
        from bristlenose.server.routes.chat_lens import (
            build_chat_lens_html,
            chat_lens_router,
        )

        app.include_router(chat_lens_router)

        @app.get("/chat-lens", include_in_schema=False)
        def _chat_lens() -> HTMLResponse:
            return HTMLResponse(
                build_chat_lens_html(app.state.auth_token), headers=_FRAME_HEADERS
            )

    # Dev API router (/api/dev/*, incl. the Run Inspector). Mounted under
    # `serve --dev` OR when `_BRISTLENOSE_DEV_ENDPOINTS=1` — the latter is set
    # by the DEBUG desktop build's sidecar so its native Run Inspector window
    # can reach /api/dev/run without flipping the whole app into Vite/HMR dev
    # mode. The Release desktop build never sets it, so production stays clean.
    # Heavier dev surfaces (SQLAdmin, playground) stay gated on real `dev`.
    if dev or os.environ.get("_BRISTLENOSE_DEV_ENDPOINTS") == "1":
        from bristlenose.server.routes.dev import router as dev_router

        app.include_router(dev_router)

    # SQLAdmin database browser. Mounted under full `serve --dev` (browser
    # contributor, full CRUD) OR when `_BRISTLENOSE_ADMIN_PANEL=1` — the latter
    # set by the desktop host's non-App-Store beta channels so a bundled
    # sidecar can serve a *read-only* /admin from the Debug menu. Never mounted
    # in the App Store build (the env var is never set there).
    if dev or os.environ.get("_BRISTLENOSE_ADMIN_PANEL") == "1":
        from sqladmin import Admin as SQLAdmin

        from bristlenose.server.admin import register_admin_views

        sqladmin_app = SQLAdmin(app, engine, base_url="/admin")
        register_admin_views(sqladmin_app, read_only=not dev)
        if not dev:
            # A bundled beta build (T21): /admin opens only with the server token or a
            # single-use code the app fetches here, which the middleware swaps for a cookie.
            from bristlenose.server.admin_gate import AdminGate

            admin_gate = AdminGate()
            app.state.admin_gate = admin_gate

            @app.post("/api/admin/open", include_in_schema=False)
            def _admin_open() -> dict[str, str]:
                return {"path": f"/admin/?t={admin_gate.issue()}"}

    # Import project data into SQLite on startup
    if project_dir is not None:
        # Before the import: a completion that reaches the log after this read
        # is the watcher's to import, whenever its task first runs.
        from bristlenose.events import events_path
        from bristlenose.output_paths import project_output_dir
        from bristlenose.server.event_watcher import completed_run_ids

        assert attached_at_connect is not None  # read above, for this same project_dir
        already_imported = completed_run_ids(events_path(project_output_dir(project_dir)))
        startup_trace.mark("startup-import-begin")
        imported = _import_on_startup(session_factory, project_dir)
        startup_trace.mark("startup-import-end")
        _seed_preferences_from_study(session_factory)
        _reconcile_orphaned_autocode_jobs(session_factory)
        _install_event_watcher(
            app, session_factory, project_dir, engine=engine, already_imported=already_imported,
            attached_at_connect=attached_at_connect, startup_import_failed=not imported,
        )

    # Serve the React islands bundle (built by Vite).
    # In HMR mode the Vite dev server handles these.
    #
    # Custom byte-reading routes instead of StaticFiles: under macOS App
    # Sandbox the bundled sidecar's StaticFiles mount returns 500 for every
    # existing file (Starlette streams via aiofiles/sendfile, the syscall is
    # blocked by the sandbox).  Plain bytes-in-memory `read_bytes()` works.
    # Bundle chunks are <1 MB each so memory cost is negligible.
    # See docs/design-desktop-asset-serving.md (Plan A).
    if not hmr and _STATIC_DIR.is_dir():
        _register_static_routes(app, _STATIC_DIR)

    # Serve media files (video/audio) from the project input directory so the
    # popout player can load them over HTTP instead of file:// URIs.
    # Extension allowlist prevents serving .env, .git, .db, etc.
    if project_dir is not None:
        from bristlenose.output_paths import project_input_dir

        # The interview folder, whether serve was handed it or its output folder
        # (``serve <p>/bristlenose-output`` used to root /media/ at the output
        # folder, and every recording 404'd).
        _mount_media_route(app, project_input_dir(project_dir))

    # Browsers ask for /favicon.ico on every page load whatever the markup says;
    # a 404 there was a console error on every route (BR-21). Registered for the
    # whole origin, not the report mount, so the no-report and bundle-missing
    # pages answer it too. A link tag in index.html is no answer: the
    # single-file export has no server to serve it and must not make a request
    # (it carries the SVG as a data URI instead, routes/export.py). Both icons
    # are the website's own files: the SVG, which index.html links and which
    # turns light blue in dark mode, and the .ico for a browser that wants it.
    @app.get("/favicon.ico", include_in_schema=False)
    def serve_favicon() -> FileResponse:
        return FileResponse(
            _FAVICON_ICO,
            media_type="image/x-icon",
            headers={"Cache-Control": "public, max-age=3600"},
        )

    @app.get("/favicon.svg", include_in_schema=False)
    def serve_favicon_svg() -> FileResponse:
        return FileResponse(
            _FAVICON_SVG,
            media_type="image/svg+xml",
            headers={"Cache-Control": "public, max-age=3600"},
        )

    # Serve the report SPA from the Vite build output
    if project_dir is not None:
        from bristlenose.output_paths import project_output_dir

        output_dir = project_output_dir(project_dir)
        if output_dir.is_dir():
            if hmr:
                _mount_dev_report(app, output_dir)
            else:
                _mount_prod_report(app, output_dir, dev=dev)
        else:
            logger.warning("report mount skipped — %s does not exist", output_dir)

    # MCP endpoint (§9a spike) — mounted whenever the mcp package is
    # importable: the dedicated `mcp` extra, or the `dev` extra (which
    # carries it so contributors and CI run the tests). Installation is the
    # opt-in; the endpoint is inert without the token.
    from bristlenose.server.mcp_mount import mount_mcp_server

    _mcp_server = mount_mcp_server(app, session_factory)
    app.state.mcp_mounted = _mcp_server is not None
    if _mcp_server is not None:
        _compose_mcp_lifespan(app, _mcp_server)

    if hmr:
        _print_dev_urls()

    startup_trace.mark("create-app-end")
    return app


def create_dev_app() -> FastAPI:
    """Factory exclusively for ``serve --dev`` and its external desktop scheme."""
    return create_app(dev=True, report_gate_disabled=True)


def _compose_mcp_lifespan(app: FastAPI, mcp_server: object) -> None:
    """Wrap the router lifespan so the lazily started MCP session manager is stopped on exit.

    MUST be the LAST lifespan touch in ``create_app``: ``_install_event_watcher``
    ASSIGNS ``app.router.lifespan_context`` (it does not compose), so anything
    wrapped earlier gets silently overwritten — every ``/mcp`` request then
    500s ("Task group is not initialized") in production while a test app
    built without ``project_dir`` (no watcher) stays green. Starlette does
    not run mounted sub-app lifespans, so the session manager must ride the
    parent's.
    """
    from contextlib import asynccontextmanager

    previous = app.router.lifespan_context

    @asynccontextmanager
    async def _with_mcp(app_: FastAPI) -> AsyncIterator[None]:
        async with previous(app_):
            startup_trace.mark("lifespan-ready")
            try:
                yield
            finally:
                # The session manager starts on the first /mcp request (LazyMCP); stop it here
                # so it leaves before the lifespan beneath it, as it did when it started here.
                await mcp_server.aclose()  # type: ignore[attr-defined]

    app.router.lifespan_context = _with_mcp


def _register_static_routes(app: FastAPI, static_dir: Path) -> None:
    """Serve the React bundle from ``static_dir`` via in-memory ``read_bytes``.

    Replaces ``StaticFiles`` because Starlette's streaming path (sendfile /
    aiofiles) returns 500 under macOS App Sandbox.  Mounts:

    - ``GET /static/{path}`` — the bundle root (index.html, chunks under
      ``assets/``, plus any non-asset siblings)
    - ``GET /assets/{path}`` — alias for ``static/assets/`` so Vite's lazy-load
      runtime, which resolves chunks against base ``/``, finds them without
      requiring HTML rewrites inside the JS

    Both routes apply a path-traversal guard.
    """
    resolved_root = static_dir.resolve()

    @app.get("/static/{path:path}")
    async def _serve_static(path: str) -> Response:
        return await _read_bundle_file(resolved_root, path)

    assets_dir = static_dir / "assets"
    if assets_dir.is_dir():
        resolved_assets = assets_dir.resolve()

        @app.get("/assets/{path:path}")
        async def _serve_assets(path: str) -> Response:
            return await _read_bundle_file(resolved_assets, path)


async def _read_bundle_file(root: Path, path: str) -> Response:
    """Resolve ``path`` under ``root`` and return its bytes, with guards.

    Uses ``asyncio.to_thread`` to keep the event loop responsive while
    reading from disk.  Vite-hashed chunks get a one-year ``immutable``
    cache header; ``index.html`` (not content-hashed) gets ``no-cache`` so
    bundle updates take effect immediately.
    """

    target = (root / path).resolve()
    if not target.is_relative_to(root):
        raise HTTPException(status_code=403)
    if not target.is_file():
        raise HTTPException(status_code=404)
    media_type, _ = mimetypes.guess_type(target.name)
    cache_control = (
        "no-cache"
        if target.name == "index.html"
        else "public, max-age=31536000, immutable"
    )
    content = await asyncio.to_thread(target.read_bytes)
    return Response(
        content=content,
        media_type=media_type or "application/octet-stream",
        headers={"Cache-Control": cache_control},
    )


# Recordings only. /media/ is gated and rooted at the project dir,
# and its one producer (_file_to_media_uri, via the video map) points only at
# video/audio source files. Transcripts, subtitles, .docx and images were
# once allowed here too — with --redact-pii on, transcripts-raw/ holds every
# original PII value in context. Derived from ingest's own sets so a format
# ingest accepts is one the player can load.
_MEDIA_EXTENSIONS = frozenset(AUDIO_EXTENSIONS | VIDEO_EXTENSIONS)


# What the SPA loads from the output dir under /report/ — theme CSS, logos,
# thumbnails, the player page — all of it from assets/. Nothing else in the
# output dir is served: the static report and transcript pages carry full
# names.
_REPORT_ASSET_EXTENSIONS = frozenset({
    ".css", ".html",
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".ico",
})


def _contained_path(root: Path, path: str, allowed_suffixes: frozenset[str]) -> Path | None:
    """Resolve ``path`` under ``root`` for a file route, or ``None``.

    ``/report/*`` and ``/media/*`` are also gated by middleware. This guard
    constrains what an authenticated request can read. Refuses:

    - any component starting with ``.`` — ``..`` and every dot-directory,
      above all ``.bristlenose/``, which holds ``pii_summary.txt`` and
      ``llm-calls.jsonl`` (re-identification keys) under suffixes an
      allowlist would otherwise pass;
    - anything that resolves outside ``root`` (encoded ``..``, symlinks);
    - a suffix not in ``allowed_suffixes``.

    ``root`` must already be resolved. Existence is the caller's check.
    """
    if any(part.startswith(".") for part in PurePosixPath(path).parts):
        return None
    try:
        full = (root / path).resolve()
    except (OSError, ValueError):  # e.g. an embedded NUL
        return None
    if not full.is_relative_to(root):
        return None
    # A symlink can land in a dot-directory without naming one.
    if any(part.startswith(".") for part in full.relative_to(root).parts):
        return None
    if full.suffix.lower() not in allowed_suffixes:
        return None
    return full


def _player_page_response() -> Response:
    """The popout video player, rendered from the template on every request.

    The sealed static renderer bakes a copy into each project's ``assets/``
    (``_write_player_html``), so a change to the player never reached a
    project rendered before it — the subtitles support included. Serving it
    live, ahead of the ``/report/{path}`` catch-all, gives every project the
    current player. No-store, so an open popout picks up a new build on reload.
    """
    from bristlenose.stages.s12_render.theme_assets import _jinja_env

    return HTMLResponse(
        _jinja_env.get_template("player.html").render(),
        headers={"Cache-Control": "no-store"},
    )


#: The tab icons, the website's own (bristlenose.app's favicon.ico and favicon.svg).
_FAVICON_SVG = Path(__file__).resolve().parent.parent / "data" / "favicon.svg"
_FAVICON_ICO = _FAVICON_SVG.with_name("favicon.ico")


#: The header and footer logos the SPA asks for, by the name it asks with.
#: Served from the package like the theme CSS, never from the study's
#: ``assets/`` copy: serve stopped re-rendering at startup on 28 Oct 2026, so a
#: study whose render never ran (a first analysis under way, a transcribe-only
#: study, a run that failed before its render stage) had no copy and showed a
#: broken image in the header of every page.
def _logo_response(dark: bool) -> FileResponse:
    from bristlenose.stages.s12_render.theme_assets import _LOGO_DARK_PATH, _LOGO_PATH

    return FileResponse(
        _LOGO_DARK_PATH if dark else _LOGO_PATH,
        media_type="image/png",
        headers={"Cache-Control": "public, max-age=3600"},
    )


def _mount_live_logos(app: FastAPI) -> None:
    """Register the two logo routes ahead of a ``/report/{path}`` catch-all."""

    @app.get("/report/assets/bristlenose-logo.png")
    def serve_logo() -> FileResponse:
        return _logo_response(dark=False)

    @app.get("/report/assets/bristlenose-logo-dark.png")
    def serve_logo_dark() -> FileResponse:
        return _logo_response(dark=True)


def _report_asset_path(resolved_assets: Path, path: str) -> Path | None:
    """Map a ``/report/<path>`` request onto ``<output_dir>/assets/``, or ``None``."""
    head, _, rest = path.partition("/")
    if head != "assets" or not rest:
        return None
    return _contained_path(resolved_assets, rest, _REPORT_ASSET_EXTENSIONS)


def _mount_media_route(app: FastAPI, project_dir: Path) -> None:
    """Register a /media/ route with extension allowlist and path-traversal guard."""
    resolved_root = project_dir.resolve()

    @app.get("/media/{path:path}")
    async def serve_media(path: str) -> FileResponse:
        full = _contained_path(resolved_root, path, _MEDIA_EXTENSIONS)
        if full is None:
            raise HTTPException(status_code=403, detail="Forbidden")
        if not full.is_file():
            raise HTTPException(status_code=404, detail="Not found")
        resp = FileResponse(full)
        # Prevent GZipMiddleware from compressing pre-compressed media codecs
        # (wastes CPU, breaks Range/byte-seek for video playback).
        resp.headers["Content-Encoding"] = "identity"
        return resp


def _print_dev_urls() -> None:
    """Print all dev-mode URLs on startup (Cmd-clickable in iTerm)."""
    port = int(os.environ.get("_BRISTLENOSE_PORT", str(DEFAULT_SERVE_PORT)))
    b = f"http://localhost:{port}"
    # One record per line: the log formatter escapes newlines inside a message.
    for line in (
        "Dev URLs (Cmd-click to open):",
        f"  Report:           {b}/report/",
        f"  Database browser: {b}/admin/",
        f"  API docs:         {b}/api/docs",
        f"  Sessions API:     {b}/api/projects/1/sessions",
        f"  Sessions HTML:    {b}/api/dev/sessions-table-html?project_id=1",
        f"  Dev info:         {b}/api/dev/info",
        f"  Health:           {b}/api/health",
        "Design:",
        f"  Mockups:          {b}/mockups/",
        f"  Experiments:      {b}/experiments/",
        f"  Design system:    {b}/design-system/",
    ):
        logger.info("%s", line)


# The Google-Fonts <link> tags in the Vite-built index.html. Matched on the
# HOST, not on the exact tag text: a Vite reformat or a family change must not
# silently stop matching and quietly restore the stall this strip exists to
# prevent (same trap as the stale export-CSS selectors).
_FONT_CDN_LINK_RE = re.compile(
    r"[ \t]*<link[^>]*\bfonts\.g(?:oogleapis|static)\.com[^>]*>\n?"
)


def _wants_inter_webfont() -> bool:
    """Whether the served HTML should pull Inter from the Google Fonts CDN.

    The web/CLI SPA is set in Inter; the macOS app is set in SF Pro, which ships
    on every Mac that can run the app. ``tokens-desktop.css`` already makes that
    switch on ``[data-platform="desktop"]:not([data-typography="inter"])`` — this
    makes the ``<link>`` follow it, because the link is *render-blocking*: until
    it settles, the module bundle cannot execute, React never mounts, and the SPA
    never posts ``ready`` — which is the desktop app's gate for uncovering the
    pane.

    Measured 14 Sep 2026: a degraded route to fonts.googleapis.com held that one
    request for 71.7s, and the app sat on its boot surface for all of it —
    waiting on a face it was going to discard. The download was never wanted on
    desktop; nothing about the typography decision changes here.

    A desktop user who opts back into Inter (``BRISTLENOSE_TYPOGRAPHY=inter``)
    does need it, and still gets it. The env var is read at sidecar spawn, so
    changing the setting re-renders this HTML — there is no runtime case where
    the attribute says Inter and the link is absent.
    """
    platform = os.environ.get("BRISTLENOSE_PLATFORM", "")
    typography = os.environ.get("BRISTLENOSE_TYPOGRAPHY", "")
    return platform != "desktop" or typography == "inter"


def _html_root_attrs() -> str:
    """Build extra attributes for the <html> element.

    Reads platform, palette, and typography from environment:
    - BRISTLENOSE_PLATFORM: "desktop" when launched from the macOS app
    - BRISTLENOSE_PALETTE: colour-palette name (e.g. "edo", "default"). The
      canonical name; BRISTLENOSE_COLOR_THEME is the deprecated alias, still set
      by older desktop builds (grep desktop/). The internal attribute stays
      data-color-theme — only the user-facing env/CLI name was renamed.
    - BRISTLENOSE_TYPOGRAPHY: "inter" opts the desktop app back to the web/Inter
      type scale. SF Pro is the default and is implied by the attribute's
      absence (CSS gates on :not([data-typography="inter"])); SF Pro is licensed
      for Apple platforms only.

    Desktop defaults to "edo" palette if no explicit palette is set.
    """
    parts: list[str] = []
    platform = os.environ.get("BRISTLENOSE_PLATFORM", "")
    palette = os.environ.get("BRISTLENOSE_PALETTE") or os.environ.get(
        "BRISTLENOSE_COLOR_THEME", ""
    )
    typography = os.environ.get("BRISTLENOSE_TYPOGRAPHY", "")
    if platform:
        parts.append(f'data-platform="{platform}"')
    if not palette and platform == "desktop":
        palette = "edo"
    if palette:
        parts.append(f'data-color-theme="{palette}"')
    if typography:
        parts.append(f'data-typography="{typography}"')
    return " ".join(parts)


def _build_spa_html(
    output_dir: Path, *, dev: bool = False, auth_token: str = ""
) -> str:
    """Read the Vite-built index.html and prepare it for serving.

    - Leaves the bundle's ``/assets/`` paths as Vite wrote them (see the comment below)
    - Injects ``<link>`` for the theme CSS (from the pipeline output dir)
    - Injects platform/theme attributes on ``<html>``
    - Injects auth token for API access control
    - When *dev* is True, injects ``window.__BRISTLENOSE_DEV__ = true`` so the
      responsive playground loads (without requiring the Vite dev server)
    """
    index_path = _STATIC_DIR / "index.html"
    html = index_path.read_text(encoding="utf-8")
    # The page keeps Vite's own /assets/ paths. Rewriting them to /static/assets/ made the entry
    # and its modulepreloads one URL space while the lazy chunks, which Vite resolves against
    # /assets/, were another: every shared chunk (common, i18n, jsx-runtime, settings, enums)
    # was downloaded twice and evaluated as two module instances. Both routes serve the same
    # files; the page just has to use one.
    # SF Pro on desktop — see _wants_inter_webfont. Strip before anything else
    # rewrites the head: this is the one render-blocking external request the
    # page makes, and on desktop it buys nothing.
    if not _wants_inter_webfont():
        html = _FONT_CDN_LINK_RE.sub("", html)
    # Inject platform/theme attributes on <html>
    extra = _html_root_attrs()
    if extra:
        html = html.replace("<html", f"<html {extra}", 1)
    # Inject theme CSS before </head> — served from output dir at /report/assets/
    theme_link = '<link rel="stylesheet" href="/report/assets/bristlenose-theme.css">'
    html = html.replace("</head>", f"{theme_link}\n</head>")
    # Auth token for localhost API access control (json.dumps for safe serialisation)
    if auth_token:
        token_script = (
            "<script>window.__BRISTLENOSE_AUTH_TOKEN__"
            f" = {json.dumps(auth_token)}</script>"
        )
        html = html.replace("</head>", f"{token_script}\n</head>")
    # Dev flag — enables responsive playground without Vite HMR
    if dev:
        dev_script = "<script>window.__BRISTLENOSE_DEV__ = true</script>"
        html = html.replace("</head>", f"{dev_script}\n</head>")
    return html


def _spa_response(html: str, auth_token: str, request: Request) -> HTMLResponse:
    """Return the SPA HTML with the auth cookie attached.

    The same token already lives in ``window.__BRISTLENOSE_AUTH_TOKEN__`` for
    JS-side ``fetch()`` calls; the cookie covers plain navigations (e.g. the
    export ``<a download>`` anchor click). SameSite ignores the port, so a page
    on another loopback port gets this cookie sent too; the middleware honours
    it only for the SPA's own GETs (``_is_own_navigation`` in middleware.py).
    """
    response = HTMLResponse(html, headers=_FRAME_HEADERS)
    cookie_name = auth_cookie_name(request)
    if auth_token and cookie_name is not None:
        response.set_cookie(
            key=cookie_name,
            value=auth_token,
            httponly=True,
            secure=False,  # localhost only — never traverses the network
            samesite="strict",
            path="/",
        )
    return response


def _build_dev_html(output_dir: Path, *, auth_token: str = "") -> str:
    """Build a self-contained dev HTML page with Vite HMR scripts.

    No baked HTML reading, no regex surgery.  Includes:
    - React Refresh preamble (required by @vitejs/plugin-react)
    - Vite HMR client
    - App entry point (src/main.tsx)
    - Theme CSS from the pipeline output dir
    """
    vite = "http://localhost:5173"
    extra = _html_root_attrs()
    html_open = f'<html lang="en" {extra}>\n' if extra else '<html lang="en">\n'
    return (
        "<!doctype html>\n"
        f"{html_open}"
        "<head>\n"
        '<meta charset="UTF-8" />\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1.0" />\n'
        '<meta name="color-scheme" content="light dark" />\n'
        + (
            '<link rel="preconnect" href="https://fonts.googleapis.com">\n'
            '<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>\n'
            '<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400..700'
            '&display=swap" rel="stylesheet">\n'
            if _wants_inter_webfont() else ""
        )
        + '<link rel="stylesheet" href="/report/assets/bristlenose-theme.css">\n'
        "<title>Bristlenose</title>\n"
        "</head>\n"
        "<body>\n"
        '<div id="bn-app-root" data-project-id="1"></div>\n'
        '<script type="module">\n'
        f"  import RefreshRuntime from '{vite}/@react-refresh'\n"
        "  RefreshRuntime.injectIntoGlobalHook(window)\n"
        "  window.$RefreshReg$ = () => {}\n"
        "  window.$RefreshSig$ = () => (type) => type\n"
        "  window.__vite_plugin_react_preamble_installed__ = true\n"
        + (f"  window.__BRISTLENOSE_AUTH_TOKEN__ = {json.dumps(auth_token)}\n"
           if auth_token else "")
        + "  window.__BRISTLENOSE_DEV__ = true\n"
        "</script>\n"
        f'<script type="module" src="{vite}/@vite/client"></script>\n'
        f'<script type="module" src="{vite}/src/main.tsx"></script>\n'
        "</body>\n"
        "</html>\n"
    )


def current_condition(app: FastAPI, output_dir: Path) -> Condition:
    """The project's condition, with liveness re-checked when it matters.

    The watcher refreshes ``app.state.condition`` on every change to the log.
    But a run that dies without a terminus — SIGKILL, OOM, a crash — changes
    nothing on disk, so a cached ``in_progress`` would never become
    ``stranded``; and a run observed in the gap between ``run_started`` and its
    PID file would read ``stranded`` for its whole life. So whenever the latest
    run has no terminus, this re-reads (one small file plus the PID file) rather
    than trusting the cache. Settled states are served from the cache.
    """
    from bristlenose.run_condition import RunStateEnum, read_condition

    cached: Condition | None = getattr(app.state, "condition", None)
    if cached is not None and not (
        cached.latest is not None
        and cached.latest.state in (RunStateEnum.IN_PROGRESS, RunStateEnum.STRANDED)
    ):
        return cached
    fresh = read_condition(output_dir)
    app.state.condition = fresh
    return fresh


def _maybe_status_response(app: FastAPI, output_dir: Path, request: Request) -> HTMLResponse | None:
    """Return a server-rendered status page when the SPA can't render.

    Intercepts the SPA catch-all route when the project has no completed
    run, or the latest run failed / was cancelled. ``None`` lets the SPA
    handle the request as today. See ``status_page.detect_status`` for the
    decision matrix.
    """
    from bristlenose.output_paths import project_output_dir
    from bristlenose.server.status_page import condition_key, policy_from_env

    # The condition, not ``last_run``: ``last_run`` is the data version (what
    # the database holds), the condition is what the project is doing.
    project_dir = getattr(app.state, "project_dir", None)
    if project_dir is not None:
        output_dir = project_output_dir(project_dir)
    condition = current_condition(app, output_dir)
    overlay = getattr(app.state, "import_overlay", None) or {}
    status = detect_status(
        output_dir,
        condition,
        platform=os.environ.get("BRISTLENOSE_PLATFORM", ""),
        policy=policy_from_env(),
        importing=overlay.get("importing") is not None,
        # Sessions a run in progress imported are data too: the run's own
        # completion must not put the status page over them while the whole
        # report imports.
        has_data=bool(getattr(app.state, "last_run", None))
        or bool(getattr(app.state, "sessions_imported", False)),
        # A server fact, not the manifest's: a session can be readable on disk
        # before its rows are in the database. The per-session import sets it.
        sessions_imported=bool(getattr(app.state, "sessions_imported", False)),
        project_dir=project_dir,
    )
    if status is None:
        return None
    from bristlenose.server.routes.health import (
        DEFAULT_HELP_URL,
        build_health_payload,
    )

    # Single source of truth: the status page's feedback config is the same
    # config /api/health exposes (URL, enabled flag, version) — so the inline
    # browser form, the native sheet (which reads /api/health), and the React
    # modal all agree. Help is the docs site; "report a bug" (GitHub) is a
    # separate footer affordance, not Help.
    health = build_health_payload()
    feedback = health["feedback"]
    help_url = os.environ.get("BRISTLENOSE_HELP_URL", DEFAULT_HELP_URL)
    html_str = render_page(
        status,
        feedback_url=str(feedback["url"]),  # type: ignore[index]
        feedback_enabled=bool(feedback["enabled"]),  # type: ignore[index]
        help_url=help_url,
        version=str(health["version"]),
        html_root_attrs=_html_root_attrs(),
        condition_key=condition_key(condition),
    )
    # Match the SPA response's cookie contract — every /report/* HTML response
    # sets the auth cookie so subsequent /api/* fetches from the same origin
    # work even if/when the SPA mounts (e.g. user reruns and reloads).
    return _spa_response(html_str, app.state.auth_token, request)


def _mount_dev_report(app: FastAPI, output_dir: Path) -> None:
    """Mount the report SPA in dev mode with Vite HMR.

    Serves a self-contained HTML page with Vite dev scripts.  No baked HTML
    reading or regex surgery — React renders everything (header, nav, content,
    footer).  Data comes from API endpoints.
    """
    dev_html = _build_dev_html(output_dir, auth_token=app.state.auth_token)
    resolved_assets = (output_dir / "assets").resolve()

    # Live CSS: re-read theme source files on every request (no caching).
    # Defined before the catch-all so it takes priority.
    @app.get("/report/assets/bristlenose-theme.css")
    def serve_live_theme_css() -> Response:
        """Dev only: concatenate CSS from source on every request."""
        from bristlenose.stages.s12_render.theme_assets import load_default_css

        return Response(
            load_default_css(),
            media_type="text/css",
            headers={"Cache-Control": "no-store"},
        )

    @app.get("/report/assets/bristlenose-player.html")
    def serve_live_player_dev() -> Response:
        return _player_page_response()

    _mount_live_logos(app)

    @app.get("/report")
    def redirect_report_to_slash() -> RedirectResponse:
        return RedirectResponse("/report/", status_code=301)

    @app.get("/report/{path:path}", response_model=None)
    def serve_report_spa(request: Request, path: str = "") -> Response:
        """SPA catch-all: serve dev HTML for all /report/* paths.

        Paths with file extensions (CSS, images, thumbnails, player HTML)
        are served from the output directory.
        """
        if PurePosixPath(path).suffix:
            asset_path = _report_asset_path(resolved_assets, path)
            if asset_path is not None and asset_path.is_file():
                return FileResponse(asset_path)
            raise HTTPException(status_code=404, detail="Asset not found")

        status_resp = _maybe_status_response(app, output_dir, request)
        if status_resp is not None:
            return status_resp
        return _spa_response(dev_html, app.state.auth_token, request)

    # No StaticFiles mount on /report: the catch-all above answers every
    # /report/* path, so one would be unreachable — and unguarded, serving
    # .bristlenose/ the moment route order changed.

    # Serve design artifacts (mockups, experiments, design system)
    design_mounts = [
        ("/mockups", _REPO_ROOT / "docs" / "mockups"),
        ("/experiments", _REPO_ROOT / "experiments"),
        ("/design-system", _REPO_ROOT / "docs" / "design-system"),
    ]
    for url_path, dir_path in design_mounts:
        if dir_path.is_dir():
            app.mount(url_path, StaticFiles(directory=dir_path, html=True), name=url_path[1:])


def _mount_prod_report(app: FastAPI, output_dir: Path, *, dev: bool = False) -> None:
    """Mount the report SPA in production serve mode.

    Reads the Vite-built index.html once at startup, rewrites asset paths,
    and injects theme CSS.  When *dev* is True, injects
    ``window.__BRISTLENOSE_DEV__`` so the responsive playground loads without
    the Vite dev server.

    **Fail-loud contract (C3 post-mortem, 21 Apr 2026):** if the React bundle
    is missing from ``static/``, this mount refuses to serve — it returns 500
    with a clear error page explaining the bundle is broken. The previous
    behaviour silently fell back to serving the static-rendered HTML from the
    output dir, which looked like the app was working but had no data APIs,
    no video playback, no React islands. That fallback masked bundle-
    packaging bugs (BUG-3 in the C3 smoke test) and is not a valid
    degradation path.

    The static render (``bristlenose/stages/s12_render/``) remains a
    first-class product for CLI users via ``bristlenose render`` and the
    on-disk HTML report written by ``bristlenose run``. It is deliberately
    **never** served by ``bristlenose serve``.
    """
    index_path = _STATIC_DIR / "index.html"
    if not index_path.is_file():
        logger.error(
            "React bundle not found at %s — serve mode refusing to start. "
            "Run 'npm run build' in frontend/, OR if this is a bundled "
            "sidecar, the .app is incomplete (BUG-3 class). See "
            "docs/walkthroughs/c3-smoke-test results.md.",
            _STATIC_DIR,
        )

        # Drawn with the status-page template like every other page the serve
        # shows in place of the report (docs/mockups/detail-pane-states.html,
        # W05). English, because only a developer or a broken build sees it.
        # The theme's stylesheet route is registered below, after this return,
        # so this branch serves its own.
        @app.get("/report/assets/bristlenose-theme.css")
        def serve_bundle_error_css() -> Response:
            from bristlenose.stages.s12_render.theme_assets import get_default_css

            return Response(get_default_css(), media_type="text/css")

        @app.get("/report")
        @app.get("/report/{path:path}", response_model=None)
        def serve_bundle_error(path: str = "") -> Response:
            from bristlenose.server.status_page import StatusInfo, render_page
            from bristlenose.ui_kinds import MessageKind

            status = StatusInfo(
                kind=MessageKind.ERROR,
                short="Build incomplete",
                long=(
                    "The Bristlenose React bundle is missing from this build. "
                    "Serve mode refuses to start without it."
                ),
                details=(
                    "If you are running the desktop app, this build is broken — "
                    "reinstall or report a bug.\n"
                    "If you are a developer: run npm run build in frontend/ and "
                    "restart bristlenose serve. If running from the PyInstaller "
                    "sidecar, check that bristlenose/server/static/ is in the "
                    "spec's datas.\n"
                    "BUG-3 class — see the C3 smoke test post-mortem for context."
                ),
                outcome="unknown",
                footer=False,
            )
            return HTMLResponse(render_page(status), status_code=500)

        return

    spa_html = _build_spa_html(output_dir, dev=dev, auth_token=app.state.auth_token)
    resolved_assets = (output_dir / "assets").resolve()

    @app.get("/report")
    def redirect_report_to_slash_prod() -> RedirectResponse:
        return RedirectResponse("/report/", status_code=301)

    @app.get("/report/assets/bristlenose-player.html")
    def serve_live_player() -> Response:
        return _player_page_response()

    _mount_live_logos(app)

    # Theme CSS: always the running version's, never the copy the static
    # render baked into `<output_dir>/assets/` at analysis time. That copy is
    # never newer than the running code and nothing else writes it, so
    # preferring it served every project analysed before an upgrade the old
    # CSS — the palettes added on 17 Oct 2026 matched nothing in the app until
    # the project was re-analysed. The cache is process-scoped, so the theme's
    # disk read happens at most once per server process.
    _theme_cache_headers = {"Cache-Control": "public, max-age=3600"}

    @app.get("/report/assets/bristlenose-theme.css")
    def serve_theme_css() -> Response:
        from bristlenose.stages.s12_render.theme_assets import get_default_css

        return Response(
            get_default_css(),
            media_type="text/css",
            headers=_theme_cache_headers,
        )

    @app.get("/report/{path:path}", response_model=None)
    def serve_report_spa_prod(request: Request, path: str = "") -> Response:
        """SPA catch-all (production): serve SPA HTML for all /report/* paths.

        Paths with file extensions (CSS, images, thumbnails, player HTML)
        are served from the output directory.
        """
        if PurePosixPath(path).suffix:
            asset_path = _report_asset_path(resolved_assets, path)
            if asset_path is not None and asset_path.is_file():
                return FileResponse(asset_path)
            raise HTTPException(status_code=404, detail="Asset not found")

        status_resp = _maybe_status_response(app, output_dir, request)
        if status_resp is not None:
            return status_resp
        return _spa_response(spa_html, app.state.auth_token, request)

    # No StaticFiles mount on /report: the catch-all above answers every
    # /report/* path, so one would be unreachable — and unguarded, serving
    # .bristlenose/ the moment route order changed.


def _ensure_index_symlink(output_dir: Path) -> None:
    """Create an index.html symlink to the main report file if needed.

    The report filename includes the project slug (e.g.
    ``bristlenose-project-ikea-report.html``), so there's no ``index.html``
    for ``StaticFiles(html=True)`` to find.  A relative symlink keeps the
    output directory portable.
    """
    index = output_dir / "index.html"
    if index.exists():
        return
    report_files = list(output_dir.glob("*-report.html"))
    if not report_files:
        return
    # Relative symlink so the output dir stays self-contained
    index.symlink_to(report_files[0].name)


def _import_on_startup(
    session_factory: Callable[[], Session],
    project_dir: Path,
) -> bool:
    """Import project data into SQLite during app startup; False if it raised.

    Not during a first analysis: the whole-project import reads whatever
    transcripts are on disk, which under redaction can be the unredacted ones
    stage 7 has not reached yet. The progressive importer brings in each
    session as the run records it readable (``server/progressive.py``), and the
    watcher calls it once at start.
    """
    from bristlenose.output_paths import project_output_dir
    from bristlenose.run_condition import read_condition
    from bristlenose.server.importer import import_project, import_readable_sessions
    from bristlenose.server.progressive import is_progressive

    progressive = is_progressive(read_condition(project_output_dir(project_dir)))
    db = session_factory()
    try:
        if progressive:
            # The project row only: every route reads it, and the condition
            # endpoint is how the SPA and the Mac follow the run.
            logger.info("A first analysis is in progress: sessions import as it delivers them")
            import_readable_sessions(db, project_dir, set())
            return True
        # A Delete Session a crash cut off is undone or finished first, so the
        # import below sees the study as the researcher left it; and the study's lock is
        # held shared from that look to the end of the import, so a delete can neither
        # start between them nor purge what the import has read (found by review,
        # 19 Dec 2026). A running analysis holds it shared too: no wait beside one.
        from bristlenose.session_deletion import DeleteInProgressError, settled

        try:
            with settled(project_dir, session_factory, wait=60.0):
                import_project(db, project_dir)
        except DeleteInProgressError:
            # Another process is deleting a session now: importing over its journal would
            # read a half-moved session as the study (found by review, 19 Dec 2026).
            logger.error("A session is being deleted from this study by another process: "
                         "not imported")
            return False
    except Exception:
        logger.exception("Failed to import project from %s", project_dir)
        return False
    finally:
        db.close()
    return True


def _seed_preferences_from_study(session_factory: Callable[[], Session]) -> None:
    """A study whose agent flag was on turns the researcher-wide Anonymise on, once.

    Before there was one switch, ``projects.mcp_anonymise`` gave agents codes for
    that study alone. Nothing reads it now, so a researcher who set it must not
    start sending names: if nothing is stored yet, store on (docs/design-user-
    preferences.md). Never off, never over a stored choice, never on a hosted serve.
    Best-effort: a failure here never blocks startup.
    """
    from bristlenose.preferences import seed_anonymise_if_absent
    from bristlenose.server.models import Project

    db = session_factory()
    try:
        flagged = (
            db.query(Project.id).filter(Project.mcp_anonymise.is_(True)).first() is not None
        )
        seed_anonymise_if_absent(project_flag=flagged)
    except Exception:
        logger.exception("Seeding the Anonymise preference from the study failed")
    finally:
        db.close()


def _reconcile_orphaned_autocode_jobs(session_factory: Callable[[], Session]) -> None:
    """Reset AutoCode jobs stranded 'running'/'pending' by a prior crash.

    No AutoCode job survives a serve restart (each is an in-process asyncio
    task), so a row still in-flight at startup is an orphan whose status the UI
    would otherwise show forever. Best-effort — a reconcile failure never blocks
    startup. See ``autocode.reconcile_orphaned_jobs``.
    """
    from bristlenose.server.autocode import reconcile_orphaned_jobs
    from bristlenose.server.codebook_sync import sync_installed_frameworks

    db = session_factory()
    try:
        n = reconcile_orphaned_jobs(db)
        if n:
            logger.info("Reconciled %d orphaned AutoCode job(s) on startup", n)
    except Exception:
        logger.exception("Failed to reconcile orphaned AutoCode jobs")
    finally:
        db.close()

    # A framework YAML may have been reworded since this instance imported it
    # (norman 2.3 renamed eight tags and two groups). Rename the rows in place
    # now, so the UI and the next AutoCode run agree with the YAML.
    db = session_factory()
    try:
        for report in sync_installed_frameworks(db):
            if report.changed:
                logger.info("codebook %s brought up to its YAML on startup", report.framework_id)
    except Exception:
        logger.exception("Failed to sync installed codebook frameworks")
    finally:
        db.close()


# Strong references to the after-run re-apply tasks (see _make_run_completed_handler).
_REAPPLY_AFTER_RUN_TASKS: set[asyncio.Task[None]] = set()


def _make_run_completed_handler(
    app: FastAPI,
    session_factory: Callable[[], Session],
    project_dir: Path,
    engine: Engine | None = None,
) -> Callable[[RunCompletedEvent], Awaitable[None]]:
    """Build the watcher callback: re-import THEN publish ``last_run``.

    Extracted to module level so the race ordering (import before
    ``last_run`` assignment) is testable without standing up a full
    server lifecycle. SPA polling is keyed off ``run_id``; flipping the
    key before the DB is fresh would race the refetch and show stale or
    empty data.

    ``engine`` (when given) lets the re-import heal a database whose file
    the run deleted — see ``ensure_schema``.
    """
    from bristlenose.server.db import ensure_schema
    from bristlenose.server.importer import import_project, one_generation

    def _reimport_sync(first_analysis: bool = False) -> int | None:
        """Re-import; the id of the project row that now holds the run, or None.

        ``first_analysis``: the run delivered its sessions one by one, and
        nothing it delivered is New against the rest (``one_generation``).
        """
        # `run --clean` rmtrees the output dir — database included — under
        # the live serve, leaving the pool pinned to a deleted inode and the
        # on-disk path holding a fresh, schema-less file. Heal before
        # importing, or the import (and every request after it) dies on
        # "no such table" until the server restarts.
        if engine is not None:
            try:
                ensure_schema(engine)
            except Exception:
                logger.exception(
                    "Schema heal before re-import failed for %s", project_dir,
                )
        db = session_factory()
        try:
            project = import_project(db, project_dir)
            if first_analysis and getattr(project, "id", None) is not None:
                one_generation(db, project.id)
            # A test double may return nothing; a real import always returns its row.
            return getattr(project, "id", 1)
        except Exception:
            logger.exception(
                "Re-import after run_completed failed for %s", project_dir,
            )
            return None
        finally:
            db.close()

    async def _on_run_completed(ev: RunCompletedEvent) -> None:
        overlay = getattr(app.state, "import_overlay", None)
        if overlay is not None:
            overlay.update(importing=ev.run_id)
        first_analysis = getattr(app.state, "progress", None) is not None
        # The import rebuilds the quotes: let a re-apply of the run before this one bank what
        # answered and stop first, or its commit fails after every batch was paid for (N92).
        from bristlenose.server.autocode import reapplies_paused_for_import

        async with reapplies_paused_for_import():
            project_id = await asyncio.to_thread(_reimport_sync, first_analysis)
        if overlay is not None:
            overlay.update(importing=None, failed_run_id=None if project_id is not None else ev.run_id)
        if project_id is None:
            # ``last_run`` is the data version — "the database holds this run".
            # A failed import must not claim it; the SPA would refetch into
            # stale or empty data and call it the new analysis. A progressive
            # run's overlay stays, ended: no session is still processing.
            from bristlenose.server.progressive import mark_ended

            mark_ended(app.state)
            return
        if project_id != 1:
            # The SPA reads project 1. A second row means the import forked the
            # project (server/CLAUDE.md, "The SPA always reads project 1"), and the
            # report the researcher sees is empty while everything else is green.
            logger.error(
                "run %s imported into project row %s, not 1 — the project forked; "
                "the report reads row 1", ev.run_id, project_id,
            )
        app.state.last_run[project_id] = {
            "run_id": ev.run_id,
            "outcome": ev.outcome.value,
            "completed_at": ev.ended_at,
        }
        # A progressive run's overlay ends here, with the whole report in the
        # database — not at the terminus, when the lenses would say ready over
        # tables that are still empty.
        app.state.progress = None
        app.state.sessions_imported = False
        # New sessions want scene strips; a running pass is asked to go round again.
        job = getattr(app.state, "scene_strips", None)
        if job is not None:
            job.start()
        # A completed run in this serve arms the house default: when screen reading next ends,
        # a study with screens gets the UXR codebook (autocode_house_default).
        from bristlenose.server.autocode_house_default import arm as arm_house_default

        arm_house_default(app)
        st_job = getattr(app.state, "screen_text", None)
        if st_job is not None:
            st_job.start()
        # After the new sessions import + publish, re-apply already-applied
        # codebooks to the sessions they owe — delta only, at each job's stored
        # cutoff, no review. A safe no-op when nothing was applied or nothing is
        # owed, so it's fine to fire on every run_completed. Publish above happens
        # first (the SPA polls it); tags land on a later poll. Guarded — a
        # re-apply failure never breaks the import/publish contract.
        #
        # On its own task, never awaited here: the watcher awaits this handler,
        # so while a re-apply spent (or waited on a live catch-up, which has no
        # time limit) the serve read no events, and a second run's progress and
        # completion went unseen until it ended (#67, RE#66).
        try:
            from bristlenose.config import load_settings
            from bristlenose.server.autocode import reapply_active_frameworks
            from bristlenose.server.elaboration import _has_api_key as elaboration_has_api_key

            settings = getattr(app.state, "settings", None) or load_settings()
            # The durable card set is a cloud-LLM artifact.  A researcher may
            # deliberately turn their provider off after the initial study and
            # continue curating tags; leave the last complete set untouched in
            # that mode rather than replacing it with metrics-only cards.
            if settings.llm_provider == "local" or not elaboration_has_api_key(settings):
                logger.info("Skipping codebook re-apply and Signals refresh: no cloud LLM")
                return
            reapply = reapply_active_frameworks(session_factory, project_id, settings)
        except Exception:
            logger.exception("Auto re-apply after run_completed failed")
            return

        # Signals is withheld until the report this run's quotes make has been
        # written. The run's overlay ended above, which would light the lens at
        # once, and the build only starts when the codebook re-apply has finished
        # (which can take minutes), so the lens would light and then go dim.
        # Note the build here, before the task exists, and end it in the task's
        # finally. Not noted when there is no cloud model: nothing will be built.
        from bristlenose.server.signal_snapshots import (
            begin_signals_preparing,
            end_signals_preparing,
        )

        begin_signals_preparing(app.state)

        async def _reapply_after_run() -> None:
            from bristlenose.server.autocode import coding_ended
            from bristlenose.server.busy import working

            try:
                # Paid work end to end, so the gap between the re-apply and the
                # snapshot build is not a moment the study can be reaped.
                with working("autocode"):
                    source: str | None = None
                    try:
                        await reapply
                        source = "new_interviews"
                    finally:
                        # Built here, or by the last of the project's AutoCode passes
                        # if another still codes (D21).
                        await coding_ended(
                            app, project_id, snapshot_source=source, own_build=True,
                        )
            except Exception:
                logger.exception("Auto re-apply or signal snapshot after run_completed failed")
            finally:
                end_signals_preparing(app.state)

        from bristlenose.server.autocode import coding_started

        task = asyncio.create_task(_reapply_after_run())
        coding_started(project_id, task)
        _REAPPLY_AFTER_RUN_TASKS.add(task)  # a bare task can be GC'd mid-flight
        task.add_done_callback(_REAPPLY_AFTER_RUN_TASKS.discard)

    return _on_run_completed


def _let_go_of_the_project(engine: Engine | None, output_dir: Path) -> None:
    """A stopped server holds nothing open in the study's folder.

    The pooled database connections and the log file stay open until closed,
    and Windows refuses to move or rename a folder holding an open file, so a
    project "closed" in the app could not then be moved (CI, 16 Oct 2026). An
    in-memory database is left alone: disposing it would discard it.
    """
    if engine is not None and engine.url.database not in (None, "", ":memory:"):
        engine.dispose()
    try:
        base = output_dir.resolve()
    except OSError:
        return
    root = logging.getLogger()
    for handler in root.handlers[:]:
        if isinstance(handler, logging.FileHandler):
            try:
                inside = Path(handler.baseFilename).resolve().is_relative_to(base)
            except OSError:
                continue
            if inside:
                root.removeHandler(handler)
                handler.close()


#: How many times a reattach heals before leaving it to the next change: a
#: restore landing inside one heal costs one more round, never two.
_REATTACH_ROUNDS = 3


def _identity(path: Path | None) -> tuple[int, int] | None:
    if path is None:
        return None
    try:
        st = path.stat()
    except OSError:
        return None
    return (st.st_dev, st.st_ino)


def _attached_files(
    project_dir: Path, engine: Engine | None,
) -> tuple[tuple[int, int] | None, ...]:
    """The identities of the folder, database and events log the pool is attached to.

    The folder too: a swap moves the whole tree, so the folder's identity is what
    tells a heal that landed where it looked from one that did not.
    """
    from bristlenose.events import events_path
    from bristlenose.output_paths import project_output_dir

    db_file: Path | None = None
    if engine is not None and engine.url.database not in (None, "", ":memory:"):
        db_file = Path(engine.url.database)
    folder = db_file.parent if db_file is not None else None
    return (
        _identity(folder), _identity(db_file),
        _identity(events_path(project_output_dir(project_dir))),
    )


def _install_event_watcher(
    app: FastAPI,
    session_factory: Callable[[], Session],
    project_dir: Path,
    engine: Engine | None = None,
    already_imported: set[str] | None = None,
    *,
    attached_at_connect: tuple[tuple[int, int] | None, ...],
    startup_import_failed: bool = False,
) -> None:
    """Tail ``pipeline-events.jsonl`` and re-import on ``run_completed``.

    Without this, a pipeline run that completes *while* serve is running
    leaves SQLite empty until the next serve restart — the React UI shows
    "0 sessions / 0 quotes" despite full data on disk. Wired via
    FastAPI's lifespan so the polling task is started at app startup and
    cancelled cleanly on shutdown.

    ``already_imported``: the completions in the log when the startup import
    read the disk. Read there, not when the watcher's task first runs, which
    is later: a restore landing in between put back a ``run_completed`` the
    watcher then counted as imported (CI, 17 Oct 2026).

    ``attached_at_connect``: the identities the pool attached to, read where it
    connected (``create_app``, straight after ``init_db``) and not here, after the
    startup import. A restore landing during the import moved the tree the pool
    holds aside, and a read here named the restored one, so nothing was seen to
    have moved (register row 53). Required: a caller that did not read it where the
    pool connected would bring the race back.

    ``startup_import_failed``: the startup import raised, so the database does
    not hold the condition's report. Treated as the watcher treats a failed
    re-import: ``last_run`` is not seeded and the overlay names the run.
    """
    from contextlib import asynccontextmanager

    from bristlenose.events import events_path
    from bristlenose.output_paths import project_input_dir, project_output_dir
    from bristlenose.run_condition import read_condition
    from bristlenose.server.db import ensure_schema
    from bristlenose.server.event_watcher import run_event_watcher

    # Resolved on every poll: a serve started before the project's first run
    # must follow ``bristlenose-output/`` into existence, not watch the
    # interview folder for its whole life (design-project-condition.md §4).
    def _events_file() -> Path:
        return events_path(project_output_dir(project_dir))

    # The output folder moves under a live serve: ``--clean`` stashes it, a
    # failed run's ``restore`` and the next run's ``reclaim_stale`` put the
    # previous one back. The pool's connections follow the moved database
    # file (the fd follows the inode), so the serve goes on answering from a
    # set-aside copy and writing curation into it — while the file on disk,
    # the one the next serve and the Mac sidebar read, holds something else.
    # ``run_completed`` healed this; a failed run writes no such event, and a
    # restored log may carry nothing new to import. So: whenever the database
    # file or the events log changes identity, reattach. One pool recycle.
    db_file: Path | None = None
    if engine is not None and engine.url.database not in (None, "", ":memory:"):
        db_file = Path(engine.url.database)

    # None: a heal failed, so what the pool holds is unknown until the next heal.
    attached: dict[str, tuple[tuple[int, int] | None, ...] | None] = {
        "files": attached_at_connect,
    }

    async def _reattach_if_moved() -> None:
        # The log first, and on every change: the moved copy is deleted when the
        # run succeeds, the run creates its own log a moment after the stash,
        # and a reopen that failed is retried here rather than lost for good.
        from bristlenose.logging import reopen_log_file

        try:
            reopen_log_file(project_output_dir(project_dir))
        except OSError:
            logger.warning("could not reopen the log in the output folder", exc_info=True)
        # Rounds, not one pass: the heal takes a while (a missing schema means
        # create_all and every migration), and a failed run's restore can land
        # inside it. The pool then holds the tree the restore set aside, while a
        # fresh read of the identities names the restored one, so recording that
        # read left the report empty with nothing more to notice (CI, 17 Oct
        # 2026). What is recorded is what the heal attached to: the folder it
        # looked at, still in place after it.
        for _ in range(_REATTACH_ROUNDS):
            now = _attached_files(project_dir, engine)
            if now == attached["files"]:
                return
            if (engine is None or db_file is None or not db_file.parent.is_dir()
                    or (now[1] is None and now[2] is None)):
                # Mid-stash: nothing on disk to attach to yet. The next change
                # (the run creating its tree) comes back here. A folder with
                # neither a database nor an events log is not a study either: a
                # run's tree starts with its log, and a restored one has both. A
                # writer that recreated the folder after the study left the disk
                # made one, and creating a database in it built an empty study
                # at the old path, which the Mac app then followed (22 Dec 2026).
                attached["files"] = now
                return
            logger.warning(
                "output folder replaced under the running server (database %s, events log %s) "
                "— reattaching to what is on disk now",
                "present" if now[1] else "absent", "present" if now[2] else "absent",
            )
            try:
                await asyncio.to_thread(ensure_schema, engine)
            except Exception:
                # Recorded as unknown, so the next change to the log tries again
                # whatever it finds. Left as it was, a restore that followed put
                # the original inodes back, equal to the stale record, and the
                # pool stayed on the tree the failed heal had opened (2 Nov 2026).
                attached["files"] = None
                logger.exception("could not reattach the database after the output folder moved")
                return
            healed = _attached_files(project_dir, engine)
            if healed[0] == now[0]:
                attached["files"] = healed
                return
            # Moved under the heal: the pool holds the tree it looked at. Recorded
            # as that, so the next round does not mistake a restored tree (the
            # original inodes, back in place) for the one already attached.
            attached["files"] = now

    # The project's condition — what it is doing, derived by one reducer.
    # Status page and the condition endpoint read it; the watcher refreshes it
    # on every lifecycle event, failures and cancels included.
    app.state.condition = read_condition(project_output_dir(project_dir))

    # Facts only the server knows, layered over the condition.
    app.state.import_overlay = {"importing": None, "failed_run_id": None}

    # The SPA's refresh key while a run is in progress: bumped after each
    # per-session import (docs/design-progressive-lenses.md §3.2), never at run
    # end, where ``/last-run`` already moves and the SPA would refetch twice.
    app.state.data_version = 0
    # Whether that import has put any session in the database yet (page_for).
    app.state.sessions_imported = False
    # The per-session overlay for a progressive run (§3.1), kept by
    # ``server/progressive.py``; None means every lens is available.
    app.state.progress = None

    # ``last_run`` is the DATA VERSION: "the database holds this run". Set only
    # after a successful import, seeded from the condition's report — never
    # from a failed or cancelled run, which it used to carry so the status page
    # could find it (the page reads the condition now).
    app.state.last_run = {}
    report = app.state.condition.report
    if report is not None and startup_import_failed:
        app.state.import_overlay["failed_run_id"] = report.run_id
    elif report is not None:
        app.state.last_run[1] = {
            "run_id": report.run_id,
            "outcome": "completed",
            # A legacy (manifest) report may carry no timestamp; the pinned
            # response model requires a string.
            "completed_at": report.ended_at or "",
        }

    from bristlenose.server.progressive import ProgressiveImport

    progressive = ProgressiveImport(app, session_factory, project_dir)

    async def _on_change() -> None:
        app.state.condition = read_condition(project_output_dir(project_dir))
        await _reattach_if_moved()
        # A first analysis delivers its sessions one by one: import each as the
        # run records it readable (docs/design-progressive-lenses.md, Phase 1).
        await progressive.follow(current_condition(app, project_output_dir(project_dir)))
        # Any change to the log re-arms the scene-strip job: a run's start defers it, and a run
        # that fails, is cancelled or dies writes no run_completed, so only this can start it
        # again. A no-op while a pass runs or a run is in progress.
        job = getattr(app.state, "scene_strips", None)
        if job is not None:
            job.start()
        st_job = getattr(app.state, "screen_text", None)
        if st_job is not None:
            st_job.start()

    _on_run_completed = _make_run_completed_handler(
        app, session_factory, project_dir, engine=engine,
    )

    # The tapestry's scene strips: decoded on a thread after the report is readable, at startup
    # and after each run completes (server/scene_strips.py). Deferred while a run is in progress.
    from bristlenose.run_condition import RunStateEnum
    from bristlenose.server.scene_strips import SceneStripJob

    def _run_in_progress() -> bool:
        # Liveness re-checked: a run that died without a terminus must not defer the job for good.
        latest = current_condition(app, project_output_dir(project_dir)).latest
        return latest is not None and latest.state == RunStateEnum.IN_PROGRESS

    app.state.scene_strips = SceneStripJob(
        session_factory, lambda: project_output_dir(project_dir), _run_in_progress,
    )
    # Screen text (on when asked for, which the Mac app does by default): the same shape of job,
    # after the strips'. Explicitly off (BRISTLENOSE_SCREEN_TEXT=0, the researcher's switch) deletes
    # what was read for this project before anything else can read it; unset deletes nothing.
    from bristlenose import screen_text as _screen_text
    from bristlenose.screen_text.index import delete_at_rest, purge_stale
    from bristlenose.server.autocode_house_default import schedule as _house_default_schedule
    from bristlenose.server.screen_text_job import ScreenTextJob

    if _screen_text.explicitly_off():
        delete_at_rest(project_output_dir(project_dir))
        from bristlenose.server.routes.screens import delete_arrangements
        delete_arrangements(session_factory())
    else:  # an older index keeps more than the current rules; never left for the next pass
        purge_stale(project_output_dir(project_dir))
    app.state.screen_text = ScreenTextJob(
        session_factory, lambda: project_output_dir(project_dir), _run_in_progress,
        enabled=lambda: _screen_text.wanted(bool(getattr(app.state, "dev", False))),
        busy=lambda: app.state.scene_strips.running,
        on_idle=lambda: _house_default_schedule(app),
    )

    @asynccontextmanager
    async def _lifespan(_: FastAPI) -> AsyncIterator[None]:
        startup_trace.mark("lifespan-begin")
        app.state.event_loop = asyncio.get_running_loop()  # the screen-text thread hops here
        app.state.scene_strips.start()
        app.state.screen_text.start()
        # A key saved since quotes were owed codes them (the Mac restarts the serve on a key save).
        from bristlenose.server.autocode_catch_up import resume_after_key

        resume_after_key(app)
        initial_signals = _schedule_missing_signal_snapshot(
            app, session_factory, project_dir,
        )
        task = asyncio.create_task(
            run_event_watcher(
                _events_file, _on_run_completed, on_change=_on_change,
                imported=already_imported,
                # Said once at WARNING when the project folder is renamed or
                # moved under the serve; the interview folder, so a ``--clean``
                # stash of the output folder is not mistaken for it.
                root=project_input_dir(project_dir),
            ),
            name="bristlenose-event-watcher",
        )
        startup_trace.mark("lifespan-tasks-started")
        try:
            yield
        finally:
            initial_signals.cancel()
            try:
                await initial_signals
            except asyncio.CancelledError:
                pass
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
            _let_go_of_the_project(engine, project_output_dir(project_dir))

    app.router.lifespan_context = _lifespan
