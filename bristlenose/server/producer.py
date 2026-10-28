"""Opt-in server adapter for the local producer boundary; no new UI mode."""
from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from bristlenose.study_producer import ProducerBoundary, ProducerBoundaryError


def restore_producer_timeout(dbapi_connection: Any, connection_record: Any) -> None:
    """Reset before pooled checkout, including commit/rollback closing the handle."""
    if dbapi_connection is not None:
        cursor = dbapi_connection.cursor()
        try:
            cursor.execute("PRAGMA busy_timeout=5000")
        finally:
            cursor.close()


class ProducerSession(Session):
    """Fence short flush/execute/commit operations, not the lifetime of an LLM job."""
    def __init__(self, *args: Any, producer_boundary: ProducerBoundary, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.producer_boundary = producer_boundary
        self.producer_permit = producer_boundary.current_permit()

    @contextmanager
    def _write(self) -> Iterator[None]:
        try:
            with self.producer_boundary.write(self.producer_permit):
                # Never wait on another SQLite writer while holding coordination:
                # that writer needs coordination to commit. Only this opt-in
                # session fails fast; ordinary sessions retain their 5s timeout.
                connection = super().connection()
                connection.exec_driver_sql("PRAGMA busy_timeout=0")
                try:
                    yield
                except OperationalError as exc:
                    code = getattr(exc.orig, "sqlite_errorcode", None)
                    busy = (code is not None and code & 0xFF in {5, 6}) or str(exc.orig).lower().startswith(
                        ("database is locked", "database table is locked")
                    )  # Python 3.10 has no sqlite_errorcode attribute.
                    if isinstance(exc.orig, sqlite3.OperationalError) and busy:
                        super().rollback()
                        raise ProducerBoundaryError("producer_database_busy") from exc
                    raise
                finally:
                    if not connection.closed:
                        connection.exec_driver_sql("PRAGMA busy_timeout=5000")
        except ProducerBoundaryError:
            super().rollback()  # Uncommitted flushes must never later leak through.
            raise

    def commit(self) -> None:
        with self._write():
            super().commit()

    def flush(self, objects: Any = None) -> None:
        with self._write():
            super().flush(objects)

    def execute(self, statement: Any, params: Any = None, **kwargs: Any) -> Any:
        with self._write():
            return super().execute(statement, params, **kwargs)


async def require_request_generation(scope: Any, receive: Any, send: Any, generation: str | None) -> bool:
    """Shared exact document-context gate; no actor/producer admission inferred."""
    from starlette.responses import JSONResponse

    if (generation is not None and scope.get("path", "").startswith("/api/")
            and not (scope.get("path") == "/api/health" and scope["method"] in {"GET", "HEAD"})):
        supplied = [value for name, value in scope.get("headers", [])
                    if name.lower() == b"x-bristlenose-report-generation"]
        from urllib.parse import parse_qsl

        try:
            query = parse_qsl(scope.get("query_string", b"").decode("ascii"),
                              keep_blank_values=True, max_num_fields=256)
            navigation = [value.encode("utf-8") for key, value in query if key == "bn_generation"]
        except (ValueError, UnicodeError):
            navigation = [b"invalid", b"query"]
        expected = [generation.encode("ascii")]
        if (not supplied and not navigation) or (supplied and supplied != expected) or (navigation and navigation != expected):
            response = JSONResponse({"detail": "This report window is no longer current",
                                     "reason": "report_generation_changed"}, status_code=409)
            await response(scope, receive, send)
            return False
    return True


class ProducerRequestMiddleware:
    """Inner pilot middleware; the app's existing Host/auth gates stay outermost."""
    def __init__(self, app: Any, boundary: ProducerBoundary, generation: str | None = None) -> None:
        self.app = app
        self.boundary = boundary
        self.generation = generation

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        import asyncio

        from starlette.responses import JSONResponse

        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        if not await require_request_generation(scope, receive, send, self.generation):
            return
        if self.generation is not None:
            from bristlenose.server.workspace_access import ACCESS_PATH
            from bristlenose.server.workspace_drafts import DRAFT_PATH

            if ((scope.get("path") == DRAFT_PATH and scope["method"] in {"GET", "PUT", "DELETE"})
                    or (scope.get("path") == ACCESS_PATH and scope["method"] == "GET")
                    or (scope.get("path") == "/api/health" and scope["method"] in {"GET", "HEAD"})):
                # Generation and outer auth/Host checks have already passed.
                # These exact controls never enter report mutation handlers.
                await self.app(scope, receive, send)
                return
        try:
            permit = await asyncio.to_thread(self.boundary.admit)
        except ProducerBoundaryError as exc:
            response = JSONResponse({"detail": "Report producer is fenced", "reason": exc.reason},
                                    status_code=409)
            await response(scope, receive, send)
            return
        with self.boundary.operation(permit):
            await self.app(scope, receive, send)
