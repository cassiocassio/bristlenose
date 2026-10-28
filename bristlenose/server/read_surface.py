"""Explicit pinned report-data pilot, separate from export mode and editing."""
from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI
from starlette.middleware import Middleware
from starlette.responses import JSONResponse
from starlette.routing import compile_path

from bristlenose.study_workspace import CheckpointWorkspace
from bristlenose.study_workspace_read import LocalReadSnapshot, open_retained_report

# Deliberate read contract. Unknown routes and all methods with side effects
# refuse before handlers. Media, Screens, agents, exports and live computations
# await their policy/capability contract; this is not all-lens release approval.
READ_PROJECT_PATHS = frozenset({
    "/api/projects/{project_id}/info", "/api/projects/{project_id}/dashboard",
    "/api/projects/{project_id}/sessions", "/api/projects/{project_id}/tapestry",
    "/api/projects/{project_id}/quotes", "/api/projects/{project_id}/people",
    "/api/projects/{project_id}/codebook", "/api/projects/{project_id}/edits",
    "/api/projects/{project_id}/tags", "/api/projects/{project_id}/hidden",
    "/api/projects/{project_id}/starred", "/api/projects/{project_id}/deleted-badges",
    "/api/projects/{project_id}/framework-states", "/api/projects/{project_id}/hidden-tag-groups",
    "/api/projects/{project_id}/signals/sentiment", "/api/projects/{project_id}/signals/codebooks",
    "/api/projects/{project_id}/transcripts/{session_id}",
    "/api/projects/{project_id}/quotes/{dom_id}/moderator-question",
    "/api/projects/{project_id}/transcription-quality", "/api/projects/{project_id}/discussion",
})


_READ_PATTERNS = tuple(compile_path(path)[0] for path in READ_PROJECT_PATHS)


def read_request_allowed(scope: Any) -> bool:
    path = scope.get("path", "")
    return bool(scope["type"] == "http" and scope["method"] in {"GET", "HEAD"} and (
        path == "/api/health" or path in {"/report", "/"}
        or path.startswith(("/report/", "/static/"))
        or any(pattern.fullmatch(path) for pattern in _READ_PATTERNS)))


class ReadSurfaceMiddleware:
    def __init__(self, app: Any, checkpoint_id: str) -> None:
        self.app = app
        self.checkpoint_id = checkpoint_id

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        if scope["type"] != "http":
            if scope["type"] == "websocket":
                await send({"type": "websocket.close", "code": 1008})
            else:
                await self.app(scope, receive, send)
            return
        allowed = read_request_allowed(scope)
        if not allowed:
            response = JSONResponse({"detail": "Report is read only", "reason": "report_read_only"}, status_code=409)
            await response(scope, receive, send)
            return

        async def labelled(message: Any) -> None:
            if message["type"] == "http.response.start":
                headers = [(name, value) for name, value in message.get("headers", [])
                           if name.lower() not in {b"x-bristlenose-view-epoch", b"x-bristlenose-read-checkpoint"}]
                headers.extend([(b"x-bristlenose-read-checkpoint", self.checkpoint_id.encode("ascii")),
                                (b"x-bristlenose-view-epoch", b"1")])
                message = {**message, "headers": headers}
            await send(message)

        await self.app(scope, receive, labelled)


def create_read_app(workspace: CheckpointWorkspace, snapshot: LocalReadSnapshot | None = None, *,
                    auth_token: str | None = None, request_generation: str | None = None) -> FastAPI:
    """Use normal report handlers on validated retained bytes; never start writers."""
    from bristlenose.server.app import _create_app

    binding = open_retained_report(workspace, snapshot)
    try:
        app = _create_app(read_binding=binding, auth_token_override=auth_token, request_generation=request_generation)
        app.state.retained_binding = binding
        app.user_middleware.append(Middleware(ReadSurfaceMiddleware,
                                               checkpoint_id=binding.record.checkpoint_id))
    except BaseException:
        binding.engine.dispose()
        raise
    previous = app.router.lifespan_context

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        try:
            async with previous(application):
                yield
        finally:
            binding.engine.dispose()

    app.router.lifespan_context = lifespan
    return app
