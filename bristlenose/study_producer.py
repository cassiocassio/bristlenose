"""Opt-in machine-local producer boundary; no cloud ownership or default hooks.

The state file MUST be outside the study. Only cooperating Python writers using
this boundary are covered. Existing builds, native/raw writers and missing
adapters are not magically fenced. Default application behaviour is unchanged.
"""
from __future__ import annotations

import asyncio
import contextvars
import inspect
import os
import sqlite3
import threading
from collections.abc import AsyncIterator, Callable, Iterator
from contextlib import asynccontextmanager, contextmanager
from functools import wraps
from pathlib import Path
from typing import Any, TypeVar, cast
from uuid import uuid4

from pydantic import BaseModel, ConfigDict

from bristlenose.study_checkpoint import CheckpointError
from bristlenose.utils.fs import open_private

_APP_ID = 0x424E5042  # BNPB; explicit private local coordinator, not the report DB.
_current: contextvars.ContextVar[tuple[ProducerBoundary, ProducerPermit] | None] = contextvars.ContextVar(
    "study_producer_operation", default=None,
)
_local = threading.local()
F = TypeVar("F", bound=Callable[..., Any])


class ProducerBoundaryError(CheckpointError):
    """Internal pilot refusal, never a claim of remote ownership."""


class ProducerPermit(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)
    study_id: str
    actor: str
    epoch: int


class ProducerSeal(ProducerPermit):
    capture: str


class ProducerBoundary:
    def __init__(self, root: Path, state: Path, study_id: str, *, timeout: float = 5) -> None:
        from uuid import UUID

        if str(UUID(study_id)) != study_id:
            raise ValueError("canonical study UUID required")
        self.root = root.resolve()
        self.state = state.resolve()
        if self.state.is_relative_to(self.root):
            raise ValueError("producer state must be outside study")
        self.study_id = study_id
        self.actor = str(uuid4())
        self.timeout = timeout
        self._exclusive = False
        self._retired = False
        self._publication_uncertain = False
        self._source_blocked = False
        self._read_fence: ProducerSeal | None = None
        self._controller_lock = threading.RLock()

    @contextmanager
    def workspace_control(self) -> Iterator[None]:
        """Serialize explicit workspace controllers, never acquire inside a short write."""
        if str(self.state) in getattr(_local, "holds", {}):
            raise ProducerBoundaryError("producer_control_inside_write")
        with self._controller_lock:
            if self._retired:
                raise ProducerBoundaryError("producer_retired")
            yield

    def _block_workspace(self) -> None:
        """Close admission; remember a quiet live-actor fence only after commit."""
        self._source_blocked = True
        candidate = self._read_fence
        with self._transaction() as db:
            epoch, phase, owner = db.execute("SELECT epoch, phase, owner FROM producer").fetchone()
            if not self._exclusive or owner != self.actor:
                raise ProducerBoundaryError("producer_owner_mismatch")
            if phase != "blocked":
                capture = str(uuid4())
                quiet = phase in {"open", "sealed"} and not db.execute("SELECT 1 FROM jobs LIMIT 1").fetchone()
                db.execute("UPDATE producer SET epoch=epoch+1, phase='blocked', capture=?", (capture,))
                candidate = (ProducerSeal(study_id=self.study_id, actor=self.actor,
                                          epoch=epoch + 1, capture=capture) if quiet else None)
        self._read_fence = candidate

    @contextmanager
    def reading_fence(self) -> Iterator[ProducerSeal]:
        """Prove a healthy live actor drained short writes with no active jobs.

        Never reconstructed from PID death, expiry, a caller flag or disk alone.
        This can authorise a private read capture, never mutation/re-entry.
        """
        fence = self._read_fence
        if fence is None:
            raise ProducerBoundaryError("producer_read_fence_unproven")
        with self._transaction() as db:
            row = db.execute("SELECT epoch, phase, capture, owner FROM producer").fetchone()
            if row != (fence.epoch, "blocked", fence.capture, self.actor):
                raise ProducerBoundaryError("producer_read_fence_stale")
            if db.execute("SELECT 1 FROM jobs LIMIT 1").fetchone():
                raise ProducerBoundaryError("producer_busy")
            yield fence

    @contextmanager
    def _transaction(self) -> Iterator[sqlite3.Connection]:
        if self._publication_uncertain:
            raise ProducerBoundaryError("producer_publication_uncertain")
        if self._retired:
            raise ProducerBoundaryError("producer_retired")
        self.state.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        try:
            fd = open_private(self.state, os.O_CREAT | os.O_EXCL | os.O_RDWR)
        except FileExistsError:
            if self.state.is_symlink() or not self.state.is_file():
                raise ProducerBoundaryError("producer_state_invalid") from None
        else:
            os.close(fd)
        db = sqlite3.connect(self.state, isolation_level=None, timeout=self.timeout)
        try:
            db.execute("BEGIN IMMEDIATE")
            if self._publication_uncertain:
                raise ProducerBoundaryError("producer_publication_uncertain")
            if self._retired:
                raise ProducerBoundaryError("producer_retired")
            application = db.execute("PRAGMA application_id").fetchone()[0]
            if application == 0:
                if db.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchone():
                    raise ProducerBoundaryError("producer_state_invalid")
                db.execute("CREATE TABLE producer (study TEXT PRIMARY KEY, epoch INTEGER NOT NULL, "
                           "phase TEXT NOT NULL, capture TEXT NOT NULL, owner TEXT NOT NULL)")
                db.execute("INSERT INTO producer VALUES (?, 0, 'open', '', '')", (self.study_id,))
                db.execute("CREATE TABLE jobs (id TEXT PRIMARY KEY, actor TEXT NOT NULL)")
                db.execute(f"PRAGMA application_id={_APP_ID}")
            elif application != _APP_ID:
                raise ProducerBoundaryError("producer_state_invalid")
            if db.execute("SELECT study FROM producer").fetchall() != [(self.study_id,)]:
                raise ProducerBoundaryError("producer_state_invalid")
            yield db
            db.commit()
        except BaseException:
            if db.in_transaction:
                db.rollback()
            raise
        finally:
            db.close()

    def _permit(self, db: sqlite3.Connection, permit: ProducerPermit) -> None:
        if self._source_blocked:
            raise ProducerBoundaryError("producer_source_changed")
        if self._publication_uncertain:
            raise ProducerBoundaryError("producer_publication_uncertain")
        if self._retired:
            raise ProducerBoundaryError("producer_retired")
        epoch, phase, owner = db.execute("SELECT epoch, phase, owner FROM producer").fetchone()
        if (phase != "open" or (owner and owner != self.actor) or permit.epoch != epoch or permit.actor != self.actor
                or permit.study_id != self.study_id):
            raise ProducerBoundaryError("producer_permit_stale")

    def admit(self) -> ProducerPermit:
        if self._source_blocked:
            raise ProducerBoundaryError("producer_source_changed")
        with self._transaction() as db:
            if self._source_blocked:
                raise ProducerBoundaryError("producer_source_changed")
            epoch, phase, owner = db.execute("SELECT epoch, phase, owner FROM producer").fetchone()
            if phase != "open" or (owner and owner != self.actor):
                raise ProducerBoundaryError("producer_closed")
            return ProducerPermit(study_id=self.study_id, actor=self.actor, epoch=epoch)

    def _claim_clean_lifetime(self, seal: ProducerSeal | None) -> None:
        """Consume clean-close evidence while caller holds exclusive workspace ownership.

        Private lifecycle adapter only; never a crash recovery/takeover API.
        """
        with self._transaction() as db:
            row = db.execute("SELECT epoch, phase, capture, owner FROM producer").fetchone()
            if db.execute("SELECT 1 FROM jobs LIMIT 1").fetchone():
                raise ProducerBoundaryError("producer_busy")
            if seal is None:
                if row != (0, "open", "", ""):
                    raise ProducerBoundaryError("producer_not_pristine")
            elif (seal.study_id != self.study_id
                  or row != (seal.epoch, "sealed", seal.capture, seal.actor)):
                raise ProducerBoundaryError("producer_seal_stale")
            db.execute("UPDATE producer SET epoch=epoch+1, phase='open', capture='', owner=?",
                       (self.actor,))
        self._exclusive = True

    def current_permit(self) -> ProducerPermit:
        current = _current.get()
        if current is None or current[0] is not self:
            raise ProducerBoundaryError("producer_unadmitted")
        return current[1]

    @contextmanager
    def operation(self, permit: ProducerPermit | None = None) -> Iterator[ProducerPermit]:
        """Carry admission across awaits/worker dispatch; holds NO write lock."""
        ticket = permit if permit is not None else self.admit()
        token = _current.set((self, ticket))
        try:
            yield ticket
        finally:
            _current.reset(token)

    @contextmanager
    def write(self, permit: ProducerPermit | None = None) -> Iterator[None]:
        """Hold local coordination through actual commit and compound file writes."""
        ticket = permit if permit is not None else self.current_permit()
        holds = getattr(_local, "holds", None)
        if holds is None:
            holds = _local.holds = {}
        key = str(self.state)
        if key in holds:
            held_ticket, _ = holds[key]
            if ticket != held_ticket:
                raise ProducerBoundaryError("producer_nested_permit")
            self._permit(holds[key][1], ticket)
            yield
            return
        with self._transaction() as db:
            self._permit(db, ticket)
            holds[key] = (ticket, db)
            error: BaseException | None = None
            try:
                yield
            except BaseException as exc:
                if db.execute("SELECT phase FROM producer").fetchone()[0] != "failed":
                    raise
                # Persist a known partial compound failure even when its original
                # exception propagates; do not roll back the protective state.
                error = exc
            finally:
                del holds[key]
        if error is not None:
            raise error

    def taint(self) -> None:
        """A best-effort compound write failed; no later completion may certify it."""
        holds = getattr(_local, "holds", {})
        held = holds.get(str(self.state))
        if held is None:
            raise ProducerBoundaryError("producer_taint_without_write")
        held[1].execute("UPDATE producer SET phase='failed', epoch=epoch+1")

    def _register_job(self, ticket: ProducerPermit) -> str:
        ident = str(uuid4())
        with self._transaction() as db:
            self._permit(db, ticket)
            db.execute("INSERT INTO jobs VALUES (?, ?)", (ident, self.actor))
        return ident

    def _finish_job(self, ident: str, failed: bool) -> None:
        # Deletion and failure are one durable transaction. A failed finalizer
        # leaves the registered job busy, never falsely drained.
        with self._transaction() as db:
            removed = db.execute("DELETE FROM jobs WHERE id=? AND actor=?", (ident, self.actor)).rowcount
            if failed and removed:
                db.execute("UPDATE producer SET phase='failed', epoch=epoch+1")

    @contextmanager
    def job(self, *, clean_errors: tuple[type[Exception], ...] = ()) -> Iterator[None]:
        """Register long work; only explicitly pre-write refusals may be clean.

        A crashed job stays busy until positive local recovery is implemented.
        Never use clean_errors for exceptions possible after canonical mutation.
        """
        ident = self._register_job(self.current_permit())
        failed = True
        try:
            yield
            failed = False
        except clean_errors:
            failed = False
            raise
        finally:
            self._finish_job(ident, failed)

    @asynccontextmanager
    async def async_job(self) -> AsyncIterator[None]:
        ticket = self.current_permit()

        async def finish_thread(function: Callable[..., Any], *args: Any) -> tuple[Any, bool]:
            task = asyncio.create_task(asyncio.to_thread(function, *args))
            cancelled = False
            while True:
                try:
                    return await asyncio.shield(task), cancelled
                except asyncio.CancelledError:
                    if task.cancelled():
                        raise  # Loop shutdown: retain any unknown job as busy.
                    # The worker can still register a job. Wait for its actual
                    # outcome before cleanup; shield alone would abandon it.
                    cancelled = True

        ident, cancelled = await finish_thread(self._register_job, ticket)
        if cancelled:
            await finish_thread(self._finish_job, ident, True)
            raise asyncio.CancelledError
        try:
            yield
        except BaseException:
            await finish_thread(self._finish_job, ident, True)
            raise
        else:
            _, cancelled = await finish_thread(self._finish_job, ident, False)
            if cancelled:
                raise asyncio.CancelledError

    def seal(self) -> ProducerSeal:
        """Wait for short writes; refuse active long jobs; fence queued old work."""
        if str(self.state) in getattr(_local, "holds", {}):
            raise ProducerBoundaryError("producer_capture_inside_write")
        with self._transaction() as db:
            epoch, phase, owner = db.execute("SELECT epoch, phase, owner FROM producer").fetchone()
            if phase != "open" or (owner and owner != self.actor):
                raise ProducerBoundaryError("producer_closed")
            if db.execute("SELECT 1 FROM jobs LIMIT 1").fetchone():
                raise ProducerBoundaryError("producer_busy")
            capture = str(uuid4())
            db.execute("UPDATE producer SET epoch=epoch+1, phase='sealed', capture=?, owner=?",
                       (capture, self.actor))
            return ProducerSeal(study_id=self.study_id, actor=self.actor,
                                epoch=epoch + 1, capture=capture)

    @contextmanager
    def publishing(self, seal: ProducerSeal) -> Iterator[None]:
        with self._transaction() as db:
            row = db.execute("SELECT epoch, phase, capture, owner FROM producer").fetchone()
            if (seal.study_id != self.study_id or seal.actor != self.actor
                    or row != (seal.epoch, "sealed", seal.capture, seal.actor)):
                raise ProducerBoundaryError("producer_seal_stale")
            yield

    def require_seal(self, seal: ProducerSeal) -> None:
        with self._transaction() as db:
            row = db.execute("SELECT epoch, phase, capture, owner FROM producer").fetchone()
            if (seal.study_id != self.study_id or seal.actor != self.actor
                    or row != (seal.epoch, "sealed", seal.capture, seal.actor)):
                raise ProducerBoundaryError("producer_seal_stale")

    def owned_seal(self) -> ProducerSeal:
        """Retrieve this actor's seal after a failed capture; never take over another actor.

        Explicit caller recovery can inspect the failure then call reopen(). A
        process restart has a new actor and cannot claim this proof automatically.
        """
        with self._transaction() as db:
            epoch, phase, capture, owner = db.execute(
                "SELECT epoch, phase, capture, owner FROM producer").fetchone()
            if phase != "sealed" or owner != self.actor:
                raise ProducerBoundaryError("producer_seal_not_owned")
            return ProducerSeal(study_id=self.study_id, actor=self.actor, epoch=epoch, capture=capture)

    def reopen(self, seal: ProducerSeal) -> None:
        """Explicit local re-entry, never an expiry or remote takeover."""
        with self._transaction() as db:
            row = db.execute("SELECT epoch, phase, capture, owner FROM producer").fetchone()
            if (seal.study_id != self.study_id or seal.actor != self.actor
                    or row != (seal.epoch, "sealed", seal.capture, seal.actor)):
                raise ProducerBoundaryError("producer_seal_stale")
            db.execute("UPDATE producer SET epoch=epoch+1, phase='open', capture='', owner=?",
                       (self.actor if self._exclusive else "",))


def current_boundary() -> ProducerBoundary | None:
    current = _current.get()
    return current[0] if current is not None else None


def _writer(function: F, taint_on_error: bool) -> F:
    if inspect.iscoroutinefunction(function):
        raise TypeError("short producer writers must be synchronous")

    @wraps(function)
    def wrapped(*args: Any, **kwargs: Any) -> Any:
        boundary = current_boundary()
        if boundary is None:
            return function(*args, **kwargs)
        with boundary.write():
            try:
                return function(*args, **kwargs)
            except BaseException:
                if taint_on_error:
                    boundary.taint()
                raise
    wrapped.__signature__ = inspect.signature(function, eval_str=True)  # type: ignore[attr-defined]
    return cast(F, wrapped)


def producer_write(function: F) -> F:
    """Short canonical file writer; failed writes block subsequent certification."""
    return _writer(function, True)


def producer_compound(function: F) -> F:
    """Compound route/import: leaf writes flag partial failure; validation may refuse."""
    return _writer(function, False)


def producer_job(function: F) -> F:
    if inspect.iscoroutinefunction(function):
        @wraps(function)
        async def async_wrapped(*args: Any, **kwargs: Any) -> Any:
            boundary = current_boundary()
            if boundary is None:
                return await function(*args, **kwargs)
            async with boundary.async_job():
                return await function(*args, **kwargs)
        if function.__module__.startswith("bristlenose.server.routes."):
            async_wrapped.__signature__ = inspect.signature(function, eval_str=True)  # type: ignore[attr-defined]
        return cast(F, async_wrapped)

    @wraps(function)
    def wrapped(*args: Any, **kwargs: Any) -> Any:
        boundary = current_boundary()
        if boundary is None:
            return function(*args, **kwargs)
        with boundary.job():
            return function(*args, **kwargs)
    return cast(F, wrapped)


def taint_current() -> None:
    boundary = current_boundary()
    if boundary is not None:
        boundary.taint()


@asynccontextmanager
async def async_producer_job() -> AsyncIterator[None]:
    """Register after clean request validation, before any mutation or paid work."""
    boundary = current_boundary()
    if boundary is None:
        yield
    else:
        async with boundary.async_job():
            yield


@contextmanager
def producer_job_scope(*, clean_errors: tuple[type[Exception], ...] = ()) -> Iterator[None]:
    boundary = current_boundary()
    if boundary is None:
        yield
    else:
        with boundary.job(clean_errors=clean_errors):
            yield
