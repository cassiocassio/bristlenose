"""What this serve is doing that must not be cut off: paid calls, and passes that cannot start themselves again.

The Mac app reaps a study's server a little after its last window closes (``ServeReaping``, 90 s).
That is right for an idle one and wrong for one in the middle of a paid pass: the calls already made
are lost, and nothing here runs on a timer, so an interrupted AutoCode pass leaves its quotes owed
until something triggers it again. The host asks, on its 20-second poll, ``GET /api/background-work``
and holds the reap while the answer is busy (for at most a ceiling, so a wedged job cannot keep a
server alive for ever).

**Busy means paid or unrecoverable, on purpose.** AutoCode (an apply pass, and a catch-up that is
waiting or running) and Signals elaboration. Screens reading and the scene strips are not listed:
they spend nothing, they are cached by recording and pick up where they were at the next start, and
keeping a server alive for a study nobody is looking at would hold the Vision engine and the disk
for hours. Add a kind only if an interrupted pass costs money or loses work that nothing restarts.

Behind the bearer token, not on ``/api/health``: health is auth-exempt and refuses to publish when
the researcher is working (see ``routes/health.py``). The answer here is coarse kinds, no timestamps.

**Progress, so a moving run can be told from a stuck one** (D16 as refined, review 11): a counter
of the quotes AutoCode passes have had answered since this serve started, bumped as each batch
answers. It only grows, and starts again at 0 with the serve (a host treats a decrease as a new
serve). A host holds the reap while it moves, and a run whose counter stands still meets the ceiling.
A count, not a timestamp, for the reason ``/api/agent-activity`` gives: the host needs only the edge.
"""

from __future__ import annotations

import functools
import inspect
import threading
from collections import Counter
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any, TypeVar

_lock = threading.Lock()
_active: Counter[str] = Counter()
_progress = 0

F = TypeVar("F", bound=Callable[..., Any])


@contextmanager
def working(kind: str) -> Iterator[None]:
    """Mark ``kind`` busy for the length of the block, however it ends."""
    with _lock:
        _active[kind] += 1
    try:
        yield
    finally:
        with _lock:
            _active[kind] -= 1
            if _active[kind] <= 0:
                del _active[kind]


#: How long a paid pass waits for a delete in flight before going on regardless. A delete
#: takes about a second; this only bounds a wedged one.
DELETE_WAIT_SECONDS = 120.0


class DeleteStillRunningError(RuntimeError):
    """A delete was still in flight when :data:`DELETE_WAIT_SECONDS` ran out."""


def _deleting() -> bool:
    with _lock:
        return _active.get("delete", 0) > 0


async def wait_for_deletes() -> None:
    """Wait while a Delete Session is in flight, for at most :data:`DELETE_WAIT_SECONDS`.

    A paid pass marks itself busy first and then waits here, and the delete marks itself
    and then reads what else is busy, so of a pass and a delete that start together one
    always sees the other: the delete refuses, or the pass reads the study once the
    session has gone. Without it a pass that started during a delete's purge could read
    the deleted session's quotes and send them to the model (found 18 Dec 2026).

    Raises :class:`DeleteStillRunningError` if the delete outlasts the wait: the pass must
    not read the study then, and ends through its own failure path (found by review,
    19 Dec 2026: the wait returned and the pass read anyway).
    """
    import asyncio
    import time

    deadline = time.monotonic() + DELETE_WAIT_SECONDS
    while _deleting():
        if time.monotonic() >= deadline:
            raise DeleteStillRunningError("a session is still being deleted from this study")
        await asyncio.sleep(0.05)


def tracked(kind: str, *, wait: bool = True) -> Callable[[F], F]:
    """Decorate a function (sync or async) so it counts as busy for as long as it runs.

    An async one (every paid pass) also waits for a delete in flight before it starts,
    unless ``wait=False``: a pass that owns a job row waits itself, inside the block that
    marks the job failed, so a wait that runs out fails the job rather than stranding it.
    """

    def wrap(fn: F) -> F:
        if inspect.iscoroutinefunction(fn):

            @functools.wraps(fn)
            async def async_inner(*args: Any, **kwargs: Any) -> Any:
                with working(kind):
                    if wait:
                        await wait_for_deletes()
                    return await fn(*args, **kwargs)

            async_inner._busy_kind = kind  # type: ignore[attr-defined]
            return async_inner  # type: ignore[return-value]

        @functools.wraps(fn)
        def inner(*args: Any, **kwargs: Any) -> Any:
            with working(kind):
                return fn(*args, **kwargs)

        inner._busy_kind = kind  # type: ignore[attr-defined]
        return inner  # type: ignore[return-value]

    return wrap


def note_progress(quotes: int) -> None:
    """``quotes`` more were answered by a paid pass (an AutoCode batch)."""
    global _progress
    with _lock:
        _progress += max(0, quotes)


def progress() -> int:
    """Quotes answered by paid passes since this serve started; never decreases."""
    with _lock:
        return _progress


def active_kinds() -> list[str]:
    """The kinds busy now, sorted, each once. Includes a catch-up that is waiting to fire."""
    with _lock:
        kinds = set(_active)
    from bristlenose.server import autocode_catch_up

    if autocode_catch_up.is_active():
        kinds.add("autocode")
    return sorted(kinds)
