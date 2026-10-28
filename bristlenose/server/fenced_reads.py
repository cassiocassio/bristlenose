"""Explicit running-actor retained-reader integration; no launcher activation.

Labels server dispatch epochs only. Browser late-response handling, all-lens/media
policy, restart recovery and re-entry remain separate mandatory activation gates.
"""
from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI
from starlette.middleware import Middleware
from starlette.responses import JSONResponse

from bristlenose import study_checkpoint as cp
from bristlenose import study_workspace_owner as owner
from bristlenose.server.producer import ProducerRequestMiddleware, require_request_generation
from bristlenose.server.read_surface import create_read_app, read_request_allowed
from bristlenose.server.workspace_access import ACCESS_PATH, ReaderStatus, RetainedReaderFacts
from bristlenose.server.workspace_drafts import DRAFT_PATH
from bristlenose.study_producer import ProducerBoundary
from bristlenose.study_workspace import CheckpointWorkspace
from bristlenose.study_workspace_read import capture_fenced_report


class FencedReads:
    """One owned reader/preparation per actor; request cancellation cannot detach it."""
    def __init__(self, parent: FastAPI, workspace: CheckpointWorkspace, boundary: ProducerBoundary) -> None:
        self.parent, self.workspace, self.boundary = parent, workspace, boundary
        self.active = False
        self.closing = False
        self.closed = False
        self.teardown_ok = False
        self.aborted = False
        self.close_task: asyncio.Task[None] | None = None
        self.reader: FastAPI | None = None
        self.task: asyncio.Task[FastAPI] | None = None
        self.ready: asyncio.Future[FastAPI] | None = None
        self.stop = asyncio.Event()
        self.error: str | None = None
        # Captured now, before environment changes or another logical app exists.
        self.token = parent.state.auth_token
        self.instance = parent.state.mcp_instance_id
        self.mcp_token = parent.state.mcp_token

    @property
    def status(self) -> ReaderStatus:
        if self.error is not None:
            return "unavailable"
        if self.reader is not None:
            return "ready"
        return "preparing" if self.task is not None else "not_requested"

    def _prepare(self) -> FastAPI:
        with self.boundary.workspace_control():
            if not (self.boundary._source_blocked or self.boundary._publication_uncertain):
                raise cp.CheckpointError("workspace_not_fenced")
            snapshot = None
            notice = None
            try:
                snapshot = capture_fenced_report(self.workspace, self.boundary)
            except (OSError, cp.CheckpointError):
                notice = "local_read_unavailable"
            app = create_read_app(self.workspace, snapshot, auth_token=self.token,
                                  request_generation=self.boundary.actor)
            app.state.mcp_instance_id = self.instance
            app.state.mcp_token = self.mcp_token
            app.state.read_selection = "local" if snapshot is not None else "initial"
            app.state.read_selection_notice = notice
            return app

    async def _build(self) -> FastAPI:
        assert self.ready is not None
        try:
            app = await asyncio.to_thread(self._prepare)
            # Enter AND exit in this owned task: lifespan ContextVar/TaskGroup
            # cleanup must not move into an unrelated request/shutdown context.
            async with app.router.lifespan_context(app):
                def publish_facts() -> None:
                    with self.boundary.workspace_control():
                        self.parent.state.retained_reader_facts = RetainedReaderFacts(
                            checkpoint=app.state.retained_binding.record.checkpoint_id,
                            selection=app.state.read_selection, notice=app.state.read_selection_notice,
                        )
                await asyncio.to_thread(publish_facts)
                self.reader = app
                self.ready.set_result(app)
                await self.stop.wait()
            return app
        except BaseException as exc:
            self.error = "retained_report_unavailable"
            if not self.ready.done():
                self.ready.set_exception(exc)
            logging.getLogger(__name__).error("Retained report preparation/lifetime failed: %s", type(exc).__name__)
            raise

    async def get_reader(self) -> FastAPI:
        if not self.active or self.closing or self.boundary._retired:
            raise cp.CheckpointError("workspace_reader_inactive")
        if self.error is not None:
            raise cp.CheckpointError("retained_report_unavailable")
        if self.task is None:
            self.ready = asyncio.get_running_loop().create_future()
            # A disconnected request may leave no waiter on a failed entry.
            self.ready.add_done_callback(lambda value: None if value.cancelled() else value.exception())
            self.task = asyncio.create_task(self._build(), name="workspace-retained-reader")
        assert self.ready is not None
        return await asyncio.shield(self.ready)

    async def _drain(self) -> None:
        self.stop.set()
        if self.task is not None:
            try:
                await asyncio.shield(self.task)
            except Exception:
                # Failed entry is surfaced and disposed by create_read_app.
                # Any failure after successful entry/visibility must propagate.
                if self.ready is None or not self.ready.done() or self.ready.exception() is None:
                    raise
        self.teardown_ok = True

    @asynccontextmanager
    async def running(self) -> AsyncIterator[None]:
        if self.active or self.closed:
            raise cp.CheckpointError("workspace_reader_lifetime_reused")
        self.active = True
        try:
            yield
        except BaseException:
            self.aborted = True
            raise
        finally:
            self.closing = True
            self.close_task = asyncio.create_task(self._drain(), name="workspace-reader-close")
            interrupted: asyncio.CancelledError | None = None
            try:
                while True:
                    try:
                        await asyncio.shield(self.close_task)
                        break
                    except asyncio.CancelledError as exc:
                        self.aborted = True
                        if self.close_task.cancelled():
                            raise
                        # Retain cancellation until owned preparation/cleanup
                        # finishes. A cancelled outer lifespan cannot detach it.
                        interrupted = exc
                if interrupted is not None:
                    raise interrupted
            finally:
                self.active = False
                self.closed = True


class FencedReadMiddleware:
    def __init__(self, app: Any, controller: FencedReads) -> None:
        self.app, self.controller = app, controller

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        c = self.controller
        if scope["type"] != "http":
            if scope["type"] == "websocket" and (c.boundary._source_blocked or c.boundary._publication_uncertain):
                await send({"type": "websocket.close", "code": 1008})
            else:
                await self.app(scope, receive, send)
            return
        if not c.active or c.closing or c.boundary._retired:
            response = JSONResponse({"detail": "Workspace reader inactive", "reason": "workspace_reader_inactive"}, status_code=409)
            await response(scope, receive, send)
            return
        fenced = c.boundary._source_blocked or c.boundary._publication_uncertain
        path, method = scope.get("path"), scope["method"]
        control = ((path == DRAFT_PATH and method in {"GET", "PUT", "DELETE"})
                   or (path == ACCESS_PATH and method == "GET")
                   or (path == "/api/health" and method in {"GET", "HEAD"}))
        target = self.app
        if fenced and not control:
            if not await require_request_generation(scope, receive, send, c.boundary.actor):
                return
            if not read_request_allowed(scope):
                response = JSONResponse({"detail": "Report is read only", "reason": "report_read_only"}, status_code=409)
                await response(scope, receive, send)
                return
            try:
                target = await c.get_reader()
            except Exception:
                response = JSONResponse({"detail": "Retained report unavailable",
                                         "reason": "retained_report_unavailable"}, status_code=503)
                await response(scope, receive, send)
                return

        async def labelled(message: Any) -> None:
            if message["type"] == "http.response.start":
                headers = [(name, value) for name, value in message.get("headers", [])
                           if name.lower() != b"x-bristlenose-view-epoch"]
                message = {**message, "headers": [*headers,
                           (b"x-bristlenose-view-epoch", b"1" if fenced else b"0")]}
            await send(message)

        # A child must not replace the parent's request.app in outer middleware.
        await target(dict(scope), receive, labelled)


def enable_fenced_reads(app: FastAPI, workspace: CheckpointWorkspace, boundary: ProducerBoundary) -> FencedReads:
    """Explicit server-only pilot. Call before lifespan/requests; never late attach."""
    if app.middleware_stack is not None or getattr(app.state, "fenced_reads", None) is not None:
        raise cp.CheckpointError("workspace_reader_late_attach")
    if app.state.request_generation != boundary.actor:
        raise cp.CheckpointError("workspace_owner_mismatch")
    with boundary.workspace_control():
        owner._active_lifetime(workspace, boundary)
    positions = [index for index, item in enumerate(app.user_middleware) if getattr(item, "cls", None) is ProducerRequestMiddleware]
    if len(positions) != 1:
        raise cp.CheckpointError("workspace_reader_middleware_order")
    controller = FencedReads(app, workspace, boundary)
    app.state.fenced_reads = controller
    app.user_middleware.insert(positions[0], Middleware(FencedReadMiddleware, controller=controller))
    original = app.router.lifespan_context

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        try:
            async with original(application):
                async with controller.running():
                    yield
        finally:
            if not controller.teardown_ok or controller.aborted:
                app.state.producer_lifespan_finished = False

    app.router.lifespan_context = lifespan
    return controller
