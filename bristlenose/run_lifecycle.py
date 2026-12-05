"""Run lifecycle — wires the events log into CLI commands (Slice 2 of Phase 1f).

Provides ``run_lifecycle()``, a context manager that wraps a CLI command
body so that:

- A ``RunStartedEvent`` is appended on entry, with a process diagnostics
  envelope and a Python-side PID file at ``<output_dir>/.bristlenose/run.pid``.
- Stranded ``run_started`` events from prior crashed runs are reconciled
  by appending a synthesised ``RunFailedEvent`` (cause.category=unknown).
- A live concurrent run is refused with a clear error.
- A clean exit appends ``RunCompletedEvent``.
- ``KeyboardInterrupt`` (SIGINT/SIGTERM via the installed handler) appends
  ``RunCancelledEvent`` with ``cause.category=user_signal``.
- Other exceptions append ``RunFailedEvent`` with a categorised cause.

The signal handler **records** the signal number and re-raises
``KeyboardInterrupt`` — it does not write from the handler. The wrapper
catches the resulting exception at the outer scope and writes the event
from there. This is the "flag-and-flush" pattern from the design doc,
in its minimal form. A future slice may push checkpoint-based
cancellation into the pipeline itself for finer-grained mid-stage stop.

See ``docs/design-pipeline-resilience.md`` §"Run outcomes and intent"
and §"Open decisions".
"""

from __future__ import annotations

import ctypes
import ctypes.util
import json
import logging
import os
import platform
import re
import signal
import socket
import subprocess
import sys
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any, TypedDict

from bristlenose import __version__ as _bristlenose_version
from bristlenose.cost import RunCost
from bristlenose.events import (
    AnyEvent,
    Cause,
    CauseCategoryEnum,
    KindEnum,
    PipelineAbandonedError,
    PipelineSummary,
    Process,
    RunCancelledEvent,
    RunCompletedEvent,
    RunFailedEvent,
    RunProgressEvent,
    RunStartedEvent,
    _now_iso,
    append_event,
    events_path,
    new_run_id,
    read_events,
)
from bristlenose.i18n import t_in
from bristlenose.llm import telemetry
from bristlenose.llm.failure_classifier import LLMFailureKind as _LLMFailureKind
from bristlenose.utils.fs import open_private
from bristlenose.utils.machine_identity import friendly_machine_name, machine_id

PID_FILENAME = "run.pid"

log = logging.getLogger("bristlenose")


# ---------------------------------------------------------------------------
# Module-level signal-tracking state
# ---------------------------------------------------------------------------
# The signal handler records the most recent caught signal so the wrapper
# can stamp the right `signal` / `signal_name` on the cancel event. Module
# state is fine — there is one CLI process per run.

_caught_signal: int | None = None
_prev_handlers: dict[int, object] = {}

#: How long a hosted run may take to stop before the backstop ends it. The Mac
#: app's Stop holds its SIGKILL until after this plus the lock wait below, so
#: that the backstop, not the kill, records the stop: mirrored as
#: `PipelineRunner.pythonHostedStopGrace`, pinned by test_swift_python_contract.
_HOSTED_STOP_GRACE_S = 20.0
#: How long the backstop waits for a terminus write already under way: one
#: stuck on a stalled disk must not hold the exit too.
_BACKSTOP_LOCK_TIMEOUT_S = 5.0
#: Held by every terminus write, so the backstop and the normal path never
#: both write one.
_terminus_lock = threading.Lock()
#: The live run's backstop (write run_cancelled unless a terminus is written),
#: set by ``run_lifecycle`` while its run is live.
_hosted_backstop: Callable[[int], None] | None = None
#: Held while a stashed report is put back (``output_backup.restore``): the
#: backstop's exit waits for it, or a restore cut in half leaves the report
#: set aside until the next run. Bounded, so a stuck restore cannot hold it.
_exit_hold = threading.RLock()  # re-entered: the CLI holds it around restore
_EXIT_HOLD_TIMEOUT_S = 30.0
#: What the backstop runs before it exits: set by the CLI once it has set a
#: report aside, cleared (under the exit hold) once the CLI has settled it.
#: ``output_backup.settle``, so the stuck Stop is decided as the CLI would have
#: decided it. A backstop firing while the unwind was stuck short of the CLI's
#: own settle used to exit with the report still set aside (#29).
_backstop_settle: Callable[[], object] | None = None


@contextmanager
def holding_exit() -> Iterator[None]:
    """Keep the hosted backstop from exiting the process until this block ends."""
    with _exit_hold:
        yield


def set_backstop_settle(settle: Callable[[], object] | None) -> None:
    """What the hosted backstop settles before it exits; None once settled.

    Clear it holding the exit (``holding_exit``) before the CLI settles, so the
    backstop never settles a report a second time.
    """
    global _backstop_settle
    _backstop_settle = settle


def _run_backstop_settle() -> None:
    """Called by the backstop holding the exit: the CLI cannot be mid settle."""
    global _backstop_settle
    settle, _backstop_settle = _backstop_settle, None
    if settle is None:
        return
    try:
        outcome = settle()
    except Exception:  # noqa: BLE001 — said; the next run reclaims the report
        log.exception("hosted stop backstop could not settle the previous report")
        return
    log.warning("hosted stop backstop: settling the previous report: %s",
                getattr(outcome, "value", outcome))


def _arm_hosted_backstop(signum: int) -> None:
    """End a hosted run still alive ``_HOSTED_STOP_GRACE_S`` after its first signal.

    A hosted run already stopping ignores further signals (below), so a quit
    whose unwind blocks, such as a pool joining a stalled first-run Whisper
    download, waited out huggingface_hub's own timeouts. A daemon timer, so it
    never holds the process open itself.
    """
    backstop = _hosted_backstop
    if backstop is None:
        return

    def _fire() -> None:
        try:
            backstop(signum)
        except Exception:  # noqa: BLE001 — said, then the exit goes ahead
            log.exception("hosted stop backstop could not record the cancel")
        finally:
            held = _exit_hold.acquire(timeout=_EXIT_HOLD_TIMEOUT_S)
            if not held:
                log.warning("hosted stop backstop: a restore held the exit for %g s; "
                            "exiting anyway", _EXIT_HOLD_TIMEOUT_S)
            else:
                _run_backstop_settle()
            try:
                os._exit(128 + signum)
            finally:  # only reached where _exit is stubbed (tests)
                if held:
                    _exit_hold.release()

    timer = threading.Timer(_HOSTED_STOP_GRACE_S, _fire)
    timer.daemon = True
    timer.start()


def _signal_handler(signum: int, frame: object) -> None:  # noqa: ARG001
    """Record the signal and re-raise KeyboardInterrupt for the main loop.

    Keeps the existing fast-cancel UX (Whisper / asyncio loops break on
    KeyboardInterrupt). Also satisfies the design-doc rule that we don't
    write from the handler — the wrapper handles that on the way out.
    """
    global _caught_signal
    if _caught_signal is not None and os.environ.get("_BRISTLENOSE_HOSTED_BY_DESKTOP") == "1":
        # Already stopping. Quitting the Mac app sends two signals, its own
        # SIGTERM and then the parent-death watcher's SIGTERM, and a second
        # interrupt raised mid-unwind escaped the cancel write or was wrapped
        # by pydantic as an ordinary error: a cancel recorded as a failure
        # (R19). The CLI keeps a second Ctrl-C as the user's force. Quit sends
        # SIGTERM only, never Stop's SIGINT: the first signal is the record's
        # `signal_name`, and the Mac reads a SIGINT cancel as the researcher's
        # Stop and anything else as interrupted (24 Oct 2026,
        # `EventLogReader.endedByLeaving`). The app's Stop, on its own run or an attached one,
        # escalates: SIGINT, SIGTERM at +5 s (ignored here), SIGKILL at +30 s.
        # `_arm_hosted_backstop` ends a stuck unwind first, after Stop and
        # Quit alike, and records it; SIGKILL, which writes nothing, is the
        # last resort (`PipelineRunner.cancelLadder`, pinned against
        # `_HOSTED_STOP_GRACE_S` in tests/test_swift_python_contract.py).
        return
    _caught_signal = signum
    if os.environ.get("_BRISTLENOSE_HOSTED_BY_DESKTOP") == "1":
        _arm_hosted_backstop(signum)
    raise KeyboardInterrupt()


def _handled_signals() -> list[int]:
    """SIGINT and SIGTERM, and SIGHUP unless it is already ignored.

    Closing the terminal tab sends SIGHUP. Unhandled, it killed the run with no
    terminus, which the next reader reconciled as "stopped unexpectedly"
    (R122). Under ``nohup`` it is ignored and stays ignored: that run is meant
    to outlive the terminal. Windows has no SIGHUP.
    """
    sigs: list[int] = [signal.SIGINT, signal.SIGTERM]
    hup = getattr(signal, "SIGHUP", None)
    if hup is not None and signal.getsignal(hup) is not signal.SIG_IGN:
        sigs.append(hup)
    return sigs


def _install_signal_handlers() -> None:
    """Install our SIGINT / SIGTERM / SIGHUP handlers. Idempotent."""
    for sig in _handled_signals():
        if sig not in _prev_handlers:
            _prev_handlers[sig] = signal.signal(sig, _signal_handler)


def _restore_signal_handlers() -> None:
    """Restore previous handlers (used in tests; harmless in CLI)."""
    global _caught_signal
    for sig, prev in list(_prev_handlers.items()):
        try:
            signal.signal(sig, prev)  # type: ignore[arg-type]
        except (ValueError, OSError):
            pass
    _prev_handlers.clear()
    _caught_signal = None


# ---------------------------------------------------------------------------
# PID file helpers
# ---------------------------------------------------------------------------


def pid_file_path(output_dir: Path) -> Path:
    return output_dir / ".bristlenose" / PID_FILENAME


# struct proc_bsdinfo from <sys/proc_info.h>. Only the start_t* fields at the
# tail are read, but the layout up to that point must match exactly.
class _ProcBsdInfo(ctypes.Structure):
    _fields_ = [
        ("pbi_flags", ctypes.c_uint32),
        ("pbi_status", ctypes.c_uint32),
        ("pbi_xstatus", ctypes.c_uint32),
        ("pbi_pid", ctypes.c_uint32),
        ("pbi_ppid", ctypes.c_uint32),
        ("pbi_uid", ctypes.c_uint32),
        ("pbi_gid", ctypes.c_uint32),
        ("pbi_ruid", ctypes.c_uint32),
        ("pbi_rgid", ctypes.c_uint32),
        ("pbi_svuid", ctypes.c_uint32),
        ("pbi_svgid", ctypes.c_uint32),
        ("rfu_1", ctypes.c_uint32),
        ("pbi_comm", ctypes.c_char * 16),
        ("pbi_name", ctypes.c_char * 32),
        ("pbi_nfiles", ctypes.c_uint32),
        ("pbi_pgid", ctypes.c_uint32),
        ("pbi_pjobc", ctypes.c_uint32),
        ("e_tdev", ctypes.c_uint32),
        ("e_tpgid", ctypes.c_uint32),
        ("pbi_nice", ctypes.c_int32),
        ("pbi_start_tvsec", ctypes.c_uint64),
        ("pbi_start_tvusec", ctypes.c_uint64),
    ]


_PROC_PIDTBSDINFO = 3  # from <sys/proc_info.h>
_libproc: ctypes.CDLL | None = None


def _load_libproc() -> ctypes.CDLL | None:
    global _libproc
    if _libproc is not None:
        return _libproc
    path = ctypes.util.find_library("proc")
    if path is None:
        return None
    lib = ctypes.CDLL(path, use_errno=True)
    lib.proc_pidinfo.argtypes = [
        ctypes.c_int, ctypes.c_int, ctypes.c_uint64,
        ctypes.c_void_p, ctypes.c_int,
    ]
    lib.proc_pidinfo.restype = ctypes.c_int
    _libproc = lib
    return lib


def _ps_start_time(pid: int) -> str | None:
    """Return an opaque, stable-per-PID start-time token, or None.

    On macOS, queries libproc ``proc_pidinfo(PROC_PIDTBSDINFO)`` for
    ``pbi_start_tvsec.pbi_start_tvusec`` — the same value Activity
    Monitor reads. Avoids ``/bin/ps``, which is blocked under macOS
    App Sandbox at exec time (the bundled desktop sidecar runs sandboxed).

    On Linux, the process's start time in clock ticks since boot
    (``/proc/<pid>/stat`` field 22) with the boot id, prefixed ``linux:``.
    ``ps -o lstart=`` was the token until N201: local wall-clock text, in the
    reader's time zone and language and recomputed from the boot time on every
    read, so a second run under another ``TZ`` or after a clock step took a live
    run for dead. Where ``/proc`` is not mounted, and on other Unixes, it is
    still ``ps``.

    Caller contract: the string is opaque and only ever compared for
    equality across two reads of the same PID. Format is **not** stable
    across platforms; callers must never parse it.

    Returns None if the PID is dead, libproc isn't loadable, or the
    syscall fails.
    """
    if sys.platform == "darwin":
        lib = _load_libproc()
        if lib is None:
            return None
        info = _ProcBsdInfo()
        n = lib.proc_pidinfo(
            pid, _PROC_PIDTBSDINFO, 0,
            ctypes.byref(info), ctypes.sizeof(info),
        )
        if n != ctypes.sizeof(info):
            return None
        return f"{info.pbi_start_tvsec}.{info.pbi_start_tvusec}"

    if sys.platform == "win32":
        return _win_start_time(pid)

    if sys.platform.startswith("linux"):
        token = _linux_proc_start_time(pid)
        if not isinstance(token, _NoProc):
            return token

    return _ps_lstart(pid)


#: Where Linux keeps its process table. A seam for tests.
_PROC_ROOT = Path("/proc")

#: Marker prefix of the Linux token, so a ``run.pid`` written by a build that
#: recorded ``ps`` text (no such prefix) can still be told apart and read.
_LINUX_TOKEN_PREFIX = "linux:"

class _NoProc:
    """"``/proc`` is not usable here" — distinct from None, "no such process"."""


_NO_PROC = _NoProc()


def _linux_proc_start_time(pid: int) -> str | _NoProc | None:
    """``linux:<boot id>:<start ticks>`` for a live PID, None for a dead one,
    ``_NO_PROC`` when ``/proc`` cannot answer at all (the caller asks ``ps``).

    The ticks count from boot, so they do not move with the wall clock, a time
    zone or a language; the boot id keeps one boot's ticks from matching
    another's after a reboot recycles the PID."""
    try:
        (_PROC_ROOT / "self" / "stat").read_bytes()
    except OSError:
        return _NO_PROC  # /proc is not mounted
    try:
        raw = (_PROC_ROOT / str(pid) / "stat").read_bytes().decode("utf-8", errors="replace")
    except (FileNotFoundError, ProcessLookupError):
        return None  # no such process (or it exited between the open and the read)
    except OSError:
        return _NO_PROC  # hidepid or a confinement rule: ps reads the same table
    # `pid (comm) state …`: comm may hold spaces and parentheses, so split after
    # the LAST ")". Field 22 (starttime) is the 20th after it (state is field 3).
    rest = raw.rpartition(")")[2].split()
    try:
        ticks = int(rest[19])
        boot_id = (_PROC_ROOT / "sys" / "kernel" / "random" / "boot_id").read_text(
            encoding="utf-8").strip()
    except (IndexError, ValueError, OSError):
        return _NO_PROC
    return f"{_LINUX_TOKEN_PREFIX}{boot_id}:{ticks}"


def _ps_lstart(pid: int) -> str | None:
    """``ps -o lstart=`` for a PID: the Linux token before N201, and still the
    answer where ``/proc`` is not there. Wall-clock text; see ``_ps_start_time``."""
    try:
        out = subprocess.run(
            ["/bin/ps", "-o", "lstart=", "-p", str(pid)],
            capture_output=True,
            text=True, encoding="utf-8", errors="replace",
            check=False,
            timeout=2,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return None
    if out.returncode != 0:
        return None
    val = out.stdout.strip()
    return val or None


_WIN_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
_WIN_STILL_ACTIVE = 259


def _win_start_time(pid: int) -> str | None:
    """Windows: the process creation FILETIME, via ``GetProcessTimes``.

    There is no ``/bin/ps`` on Windows, and without this every live run read as
    dead — a second run on the same folder was not refused, and serve reported
    a run in progress as stranded. ``OpenProcess`` can still succeed for a
    process that has exited while a handle to it is open, so the exit code is
    checked too.
    """
    if sys.platform != "win32":  # also how mypy knows WinDLL exists below
        return None
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.restype = wintypes.HANDLE
    handle = kernel32.OpenProcess(_WIN_PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return None
    try:
        code = wintypes.DWORD()
        if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
            return None
        if code.value != _WIN_STILL_ACTIVE:
            return None
        created, exited, kernel, user = (wintypes.FILETIME() for _ in range(4))
        if not kernel32.GetProcessTimes(
            handle, ctypes.byref(created), ctypes.byref(exited),
            ctypes.byref(kernel), ctypes.byref(user),
        ):
            return None
        return f"{created.dwHighDateTime}.{created.dwLowDateTime}"
    finally:
        kernel32.CloseHandle(handle)


def _write_pid_file(output_dir: Path, run_id: str, start_time: str) -> Path:
    """Atomic-write ``run.pid`` with process identity and stable machine ownership.

    Mode 0o600 + O_NOFOLLOW + O_TRUNC: refuses to follow a symlink-attacked
    target and limits readability to the project's owner. Defensive default
    even though the project dir lives inside the user's interview folder.
    """
    path = pid_file_path(output_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "pid": os.getpid(),
        "start_time": start_time,
        "run_id": run_id,
        "machine_id": machine_id(),
    }
    name = friendly_machine_name()
    if name is not None:
        payload["machine_name"] = name
    tmp = path.with_suffix(".tmp")
    fd = open_private(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC)
    try:
        os.write(fd, json.dumps(payload).encode("utf-8"))
    finally:
        os.close(fd)
    tmp.replace(path)
    return path


class _TerminusKwargs(TypedDict, total=False):
    """The cost + summary fields every terminus event shares (events.py)."""

    input_tokens: int | None
    output_tokens: int | None
    cost_usd_estimate: float | None
    price_table_version: str | None
    summary: PipelineSummary | None


def _read_pid_file(output_dir: Path) -> dict[str, Any] | None:
    path = pid_file_path(output_dir)
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return None
    # Valid JSON that is not an object is as unreadable as invalid JSON:
    # callers `.get` on the result.
    return data if isinstance(data, dict) else None


def _remove_pid_file(output_dir: Path) -> None:
    try:
        pid_file_path(output_dir).unlink()
    except FileNotFoundError:
        pass


def _remove_own_pid_file(output_dir: Path, run_id: str) -> None:
    """Remove ``run.pid`` only while it is still this run's.

    For a path that can run after the run has let go of the file: a stopped
    run's normal path removes it, and a new run may write its own before a hung
    exit's backstop fires (decision #51)."""
    existing = _read_pid_file(output_dir)
    if existing is None or existing.get("run_id") != run_id:
        return
    _remove_pid_file(output_dir)


def _is_alive_owned(pid_file: dict[str, Any]) -> bool:
    """True iff the recorded (pid, start_time) matches a live process."""
    pid = pid_file.get("pid")
    recorded_start = pid_file.get("start_time")
    if not isinstance(pid, int) or not isinstance(recorded_start, str):
        return False
    actual_start: str | _NoProc | None
    if sys.platform.startswith("linux") and not recorded_start.startswith(_LINUX_TOKEN_PREFIX):
        # A run.pid from a build that recorded `ps` text (before N201): read the
        # process the way that build did, so a run live across an upgrade still
        # reads as live.
        actual_start = _ps_lstart(pid)
    elif sys.platform.startswith("linux"):
        actual_start = _linux_proc_start_time(pid)
        if isinstance(actual_start, _NoProc):
            # Written where /proc answered, read where it cannot (a mask, hidepid,
            # another mount namespace): the identity cannot be checked, and `ps`
            # text could never equal the token, which would read a live run as
            # dead. A process that exists is taken for the run, as the Mac app
            # does for a process it cannot inspect.
            log.warning(
                "run.pid names pid %s but /proc cannot confirm its start time", pid,
            )
            return _ps_lstart(pid) is not None
    else:
        actual_start = _ps_start_time(pid)
    if actual_start is None:
        return False  # PID dead.
    return actual_start == recorded_start


def run_in_progress(output_dir: Path) -> bool:
    """Whether a pipeline run owns this project right now — its PID file names
    a live process. Serve asks before writing the session registry, which a
    run loads at its start and saves over at the end."""
    pid_file = _read_pid_file(output_dir)
    return pid_file is not None and _is_alive_owned(pid_file)


# ---------------------------------------------------------------------------
# Exception → Cause categoriser
# ---------------------------------------------------------------------------


_AUTH_RE = re.compile(
    r"\b("
    r"unauthorized|401|authentication_error|"
    # Provider-specific 401 phrasings: Anthropic `invalid x-api-key`,
    # OpenAI `incorrect api key`, generic `invalid api key`. The bare token
    # `authentication` was deliberately dropped — it false-positives on
    # benign error bodies (e.g. "two-factor authentication required for the
    # billing portal" in a quota-redirect response, where the correct
    # banner is "top up", not "rotate your key"). All real provider 401
    # strings we've seen are covered by the more specific alternations
    # above; if a new provider surfaces a different phrasing, add it
    # explicitly with a regression test in `test_run_lifecycle.py`.
    r"invalid (x-)?api[-_ ]key|incorrect api key"
    r")\b"
)
# Text fallbacks for LLM errors that bubble up as bare strings with no HTTP
# status for the shared classifier to read. They only fire on the generic
# (provider-less) path. Credit is split from rate-limit per the OUT_OF_CREDIT
# vs QUOTA distinction (credit = terminal top-up; quota/rate = transient retry).
#
# `_CREDIT_RE` matches the SPECIFIC billing-death signals (not a bare "credit",
# which false-positives on "you have $5 credit remaining"): Anthropic's "credit
# balance", OpenAI's `insufficient_quota` / "exceeded your current quota", and
# the documented `billing_error`. `insufficient_quota` lives HERE, not in
# `_RATE_RE` — for OpenAI it means terminal billing, matching the structured
# classifier (a transient rate-limit says "rate limit" / "429" instead).
# A key past its own spend limit (ChatGPT): the code, or the sentence it comes with
# (captured 5 Dec 2026). Before `_CREDIT_RE`, whose `insufficient_quota` it shares.
_KEY_SPEND_LIMIT_RE = re.compile(
    r"\b(api_key_spend_limit_exceeded|reached its configured spend limit)\b"
)
_CREDIT_RE = re.compile(
    r"\b(credit balance|insufficient_quota|exceeded your current quota|billing_error)\b"
)
_RATE_RE = re.compile(r"\b(rate limit|429|quota|resource_exhausted)\b")
_NETWORK_RE = re.compile(r"\b(connection|timeout|dns|unreachable)\b")
_API_SERVER_RE = re.compile(r"\b(internal server|500|502|503|504)\b")

# Semantic LLM-failure kind → the events-log cause category. The shared
# classifier owns the "what kind of failure?" decision; this table is just the
# adapter onto the (Swift-mirrored) CauseCategoryEnum vocabulary.
_LLM_KIND_TO_CAUSE = {
    _LLMFailureKind.OUT_OF_CREDIT: CauseCategoryEnum.OUT_OF_CREDIT,
    # Out of credit as far as the run is concerned; the cause says which wall.
    _LLMFailureKind.KEY_SPEND_LIMIT: CauseCategoryEnum.OUT_OF_CREDIT,
    _LLMFailureKind.INVALID_KEY: CauseCategoryEnum.AUTH,
    _LLMFailureKind.RATE_LIMITED: CauseCategoryEnum.QUOTA,
    _LLMFailureKind.SERVER_ERROR: CauseCategoryEnum.API_SERVER,
    _LLMFailureKind.BAD_REQUEST: CauseCategoryEnum.API_REQUEST,
    _LLMFailureKind.MODEL_UNAVAILABLE: CauseCategoryEnum.MODEL_UNAVAILABLE,
    _LLMFailureKind.NETWORK: CauseCategoryEnum.NETWORK,
}

# Filesystem path token — any run of non-whitespace, non-quote characters
# that starts with `/` and has at least one more `/` so we don't eat an
# isolated leading slash. Matches both POSIX absolute paths and the
# embedded-in-quoted-message variants (`'/Users/.../jane.wav'`). Replaced
# wholesale by `<path>` before building the Cause — the events log is a
# re-identification key (see CLAUDE.md alongside `pii_summary.txt`,
# `llm-calls.jsonl`); category + class name + session_id retain the
# diagnostic value without persisting filenames that may carry participant
# names.
_PATH_RE = re.compile(r"/[^\s'\"<>]*/[^\s'\"<>]*")


def _sanitise_message(msg: str) -> str:
    """Replace absolute filesystem paths in ``msg`` with a literal ``<path>``.

    Run on every exception message before it lands in a ``Cause`` so audio
    filenames (often participant-bearing — `interview-jane-doe.wav`) don't
    leak into ``pipeline-events.jsonl``. Key-shaped text is masked too: a
    provider's error can echo the request's headers.
    """
    from bristlenose.utils.key_redaction import redact_keys

    return redact_keys(_PATH_RE.sub("<path>", msg))


def categorise_exception(exc: BaseException, *, provider: str | None = None) -> Cause:
    """Best-effort mapping of an exception to a structured Cause.

    Conservative: most things land in ``unknown`` with ``str(exc)`` as the
    message. Refine as new failure modes warrant. Provider-specific HTTP
    status codes deserve their own categoriser pass — out of scope here.

    Substring matchers are anchored with `\\b` word boundaries to avoid
    false positives — `"credit"` must not match `"credentials"`,
    `"authentication"` must not match an unrelated `OSError` quoting it.

    The message is run through ``_sanitise_message`` before being attached
    to the Cause so absolute filesystem paths never reach the events log.
    Categorisation runs on the *raw* message so `[Errno 2] '/usr/bin/foo'`
    still carries the slash needed for the MISSING_BINARY path-presence
    check; the sanitised string only feeds the persisted ``cause.message``.
    """
    raw_msg = str(exc) or exc.__class__.__name__
    msg = _sanitise_message(raw_msg)
    name = exc.__class__.__name__.lower()
    haystack = f"{name} {raw_msg}".lower()

    # Output-cap truncation. Local import keeps client.py off the module-load
    # path of run_lifecycle (avoids any import-order fragility). The message is
    # bristlenose-authored (no provider body), so str(exc) is safe to surface.
    from bristlenose.llm.client import TruncatedResponseError

    if isinstance(exc, TruncatedResponseError):
        return Cause(category=CauseCategoryEnum.OUTPUT_TRUNCATED, message=msg)

    # A cloud placeholder whose bytes outlasted the read bound: retryable, and
    # not a broken file or tool. The message is the constant, never str(exc),
    # which names the provider and the file — those stay in log lines
    # (docs/design-cloud-files.md, pattern B). Reached by a decode in s05 (an
    # audio file read straight from the folder) and by the registry's early
    # fetch. Local imports, as above.
    from bristlenose.refusals import CLOUD_FETCH_MESSAGE
    from bristlenose.utils.fs import CloudFetchTimeoutError

    if isinstance(exc, CloudFetchTimeoutError):
        return Cause(category=CauseCategoryEnum.CLOUD_FETCH, message=CLOUD_FETCH_MESSAGE)

    # The Mac app is delivering the Whisper model and it is not here yet: a "not yet", not a
    # failure. Deferred is owner-neutral, and the app re-runs the study when the model lands.
    from bristlenose.preflight import WhisperHostOwnsError

    if isinstance(exc, WhisperHostOwnsError):
        return Cause(category=CauseCategoryEnum.DEFERRED, message=msg)

    # Disk space.
    if isinstance(exc, OSError) and getattr(exc, "errno", None) == 28:  # ENOSPC
        return Cause(category=CauseCategoryEnum.DISK, message=msg)

    # Missing dependency — Python import failure only. FileNotFoundError is
    # NOT a missing dep: pipelines raise it for missing input/audio/people
    # files all the time (would mislead the user with "tool not installed").
    if isinstance(exc, (ImportError, ModuleNotFoundError)):
        return Cause(category=CauseCategoryEnum.MISSING_DEP, message=msg)

    # The PII stack's own "the model isn't here" failures. `FrozenSidecarError`
    # subclasses `PackageInstallError`, so one arm catches both: the frozen
    # sidecar refusing to install, and a CLI download that failed. Both mean the
    # same thing to a reader — the detector is missing — and without this they
    # land in `unknown`, which the desktop cannot route to a useful row. Local
    # import to keep `package_install` off this module's load path, matching the
    # `TruncatedResponseError` arm above.
    #
    # MISSING_DEP even when the underlying cause was the network, and that is
    # deliberate — `network` exists in the enum and was considered. Three things
    # raise this: a refusal under `--no-fetch`, the frozen sidecar declining to
    # install, and a download that genuinely failed. `network` is wrong for the
    # first two and merely imprecise for the third, whereas "the detector is not
    # here" is true of all three and carries the same remedy — fetch it. Don't
    # split this without a structured field on the exception to split it *on*.
    from bristlenose.utils.package_install import PackageInstallError

    if isinstance(exc, PackageInstallError):
        return Cause(category=CauseCategoryEnum.MISSING_DEP, message=msg)

    # Missing binary — bare-name shellout failure. Filename without a path
    # separator means the caller passed a bare name and PATH resolution
    # failed (today's ffmpeg-under-sandbox bug). Slash-containing filenames
    # are different (file genuinely missing on disk) and fall through.
    if isinstance(exc, FileNotFoundError):
        fn = exc.filename
        if isinstance(fn, str) and fn and "/" not in fn:
            return Cause(category=CauseCategoryEnum.MISSING_BINARY, message=msg)

    # Shared LLM-failure detector (single source — also mirrored in the Swift
    # Settings probe + failed-run row, and used by the CLI banner). Structured
    # signals first (HTTP status + the provider's error code), so it splits
    # credit exhaustion (Anthropic 400 "credit balance is too low" / OpenAI 429
    # `insufficient_quota` → OUT_OF_CREDIT) from a transient rate-limit
    # (→ QUOTA) — a distinction the old status-blind regexes conflated (they
    # bucketed every "credit" mention as QUOTA and rendered it "rate limit
    # reached"). `provider` sharpens it at LLM call sites; the generic path
    # (provider=None) still matches distinctive message/code signals.
    # Structured classification runs ONLY when we know the provider (an LLM call
    # site via `_build_cause`). The generic path (provider=None — the top-level
    # catch, or a transcription failure in s05) must NOT run the status-based
    # rules: a non-LLM exception that happens to carry an HTTP-status attribute
    # (e.g. a huggingface_hub 404 while downloading a Whisper model) would
    # otherwise be mislabelled BAD_REQUEST/QUOTA and bypass the WHISPER fallback.
    # The provider-less path relies on the text patterns below, which match only
    # genuine LLM-error strings.
    if provider is not None:
        from bristlenose.llm.failure_classifier import classify_exception

        kind = classify_exception(provider, exc)
        if kind is _LLMFailureKind.KEY_SPEND_LIMIT:
            return Cause(
                category=CauseCategoryEnum.OUT_OF_CREDIT, message=msg, key_spend_limit=True
            )
        if (mapped := _LLM_KIND_TO_CAUSE.get(kind)) is not None:
            return Cause(category=mapped, message=msg)

        # A call that lost its connection (sleep, a network change, a name
        # that won't resolve) is NETWORK on every provider, by the transport
        # class down the chain, not by the words: ChatGPT's "Request timed
        # out." and Gemini's bare httpx errors carry none the text rule knows
        # (R30). Only at an LLM call site, where these names can only be the
        # SDKs' own.
        from bristlenose.llm.anyllm import is_network_error

        if is_network_error(exc):
            return Cause(category=CauseCategoryEnum.NETWORK, message=msg)

    # Text fallbacks — LLM errors that bubbled up as bare strings with no HTTP
    # status for the classifier to read. Credit before rate-limit, and a key's own
    # spend limit before credit.
    if _KEY_SPEND_LIMIT_RE.search(haystack):
        return Cause(
            category=CauseCategoryEnum.OUT_OF_CREDIT, message=msg, key_spend_limit=True
        )
    if _CREDIT_RE.search(haystack):
        return Cause(category=CauseCategoryEnum.OUT_OF_CREDIT, message=msg)
    if _AUTH_RE.search(haystack):
        return Cause(category=CauseCategoryEnum.AUTH, message=msg)
    if _RATE_RE.search(haystack):
        return Cause(category=CauseCategoryEnum.QUOTA, message=msg)
    if _NETWORK_RE.search(haystack):
        return Cause(category=CauseCategoryEnum.NETWORK, message=msg)
    if _API_SERVER_RE.search(haystack):
        return Cause(category=CauseCategoryEnum.API_SERVER, message=msg)

    return Cause(category=CauseCategoryEnum.UNKNOWN, message=msg)


def _is_content_blocked(exc: BaseException) -> bool:
    # Local import: client.py stays off this module's load path (as the arms above).
    from bristlenose.llm.client import is_content_blocked

    return is_content_blocked(exc)


def _build_cause(
    exc: BaseException,
    *,
    stage: str,
    provider: str | None = None,
    http_status: int | str | None = None,
    session_id: str | None = None,
) -> Cause:
    """Build a Cause for a per-stage failure caught at an LLM call site.

    Privacy contract (see CLAUDE.md alongside ``pii_summary.txt`` /
    ``llm-calls.jsonl``): provider error bodies sometimes echo prompt
    fragments — participant names, email/phone tokens lifted from
    transcripts, or LLM response text. ``pipeline-events.jsonl`` is a
    named re-identification surface; ``Cause.message`` is persisted there
    and read by the desktop popover.

    This helper composes ``Cause.message`` from structured fields only —
    the exception's class name, the stage, and the provider slug. It
    NEVER consumes ``str(exc)`` or ``repr(exc)``. Category is inferred via
    ``categorise_exception`` (whose substring matchers are bristlenose-
    controlled patterns like ``\\b401\\b`` / ``\\brate limit\\b`` and will
    not echo participant tokens), but the persisted message is replaced.

    ``http_status`` lands in ``cause.code`` so the desktop can render the
    HTTP status independently of the message.
    """
    categorised = categorise_exception(exc, provider=provider)
    category = categorised.category
    if _is_content_blocked(exc):
        # A provider's filter or refusal is "the provider declined this request", whatever the
        # status or lack of one made of it (N168); `unknown` told the researcher nothing.
        category = CauseCategoryEnum.API_REQUEST
    if (
        category is CauseCategoryEnum.NETWORK
        and provider == "anyllm"
        and stage == "quote_extraction"
    ):
        from bristlenose.stages.s09_quote_extraction import PassDeadlineError

        if isinstance(exc, PassDeadlineError):
            # The provider answered and the model was still writing: through
            # any-llm that is a slow model (usually one thinking at length),
            # not the network, and "check your connection" would send the
            # researcher the wrong way. The built-in providers keep NETWORK.
            category = CauseCategoryEnum.UNKNOWN
    if provider == "local":
        from bristlenose.llm.client import LocalCallTimeoutError

        if isinstance(exc, LocalCallTimeoutError):
            # Ollama answered nothing for an hour on one request: a slow model
            # or a busy Mac, not the network (option 1B, owner 30 Nov 2026).
            # The CLI names it from the class in the message; the Mac says
            # "Something went wrong during analysis."
            category = CauseCategoryEnum.UNKNOWN
    model_host: str | None = None
    if provider == "anyllm" and category in (
        CauseCategoryEnum.QUOTA,
        CauseCategoryEnum.API_REQUEST,
        CauseCategoryEnum.MODEL_UNAVAILABLE,
        CauseCategoryEnum.API_SERVER,
        CauseCategoryEnum.UNKNOWN,
    ):
        from bristlenose.llm import anyllm

        # A gateway's report that the model's host failed: the banner names the
        # host instead of blaming the gateway or the key. Never the key's own
        # failures (AUTH, OUT_OF_CREDIT), which the gateway reports as its own.
        up = anyllm.upstream(exc)
        model_host = up[0] if up is not None else None
    if category is CauseCategoryEnum.OUTPUT_TRUNCATED and stage == "quote_extraction":
        # Actionable, bristlenose-authored, re-id-safe (constant string, no
        # provider body). Surfaces only after smart-split exhausts its depth
        # budget — by then the only recovery is a larger-output model or
        # manual pre-segmentation.
        message = (
            "Quote extraction exceeded the model's output limit even after "
            "splitting the session. Switch to a model with a larger output "
            "capacity (BRISTLENOSE_LLM_MODEL, or `bristlenose use`), or pre-segment the "
            "session into shorter recordings."
        )
    elif category is CauseCategoryEnum.OUTPUT_TRUNCATED:
        # Same cause from a stage that doesn't smart-split (only s09 does
        # today). `stage` is a bristlenose-controlled slug, safe to interpolate.
        message = (
            f"{stage} exceeded the model's output limit. Switch to a model "
            "with a larger output capacity (BRISTLENOSE_LLM_MODEL, or `bristlenose use`)."
        )
    elif _is_content_blocked(exc):
        # The provider's content filter or a refusal declined this session's text (N168). A
        # constant, never the provider's words (a refusal can quote the prompt). Under the
        # category the failure already had; the session retries on the next Analyse.
        parts = [f"{stage} failed: the provider declined this session's text"]
        parts.append("(content filter or refusal)")
        if provider:
            parts.append(f"on {provider}")
        message = " ".join(parts)
    else:
        parts = [f"{stage} failed: {exc.__class__.__name__}"]
        if provider:
            parts.append(f"on {provider}")
        message = " ".join(parts)
    if http_status is None and provider is not None:
        # The HTTP status the provider answered with, when it answered: the first
        # structured fact the host can use to tell a reply from a dropped call (no caller
        # passed one, so ``code`` was always empty). Only at an LLM call site, where a
        # status attribute is the SDK's own.
        resp_status = getattr(getattr(exc, "response", None), "status_code", None)
        for candidate in (getattr(exc, "status_code", None), resp_status):
            if isinstance(candidate, int):
                http_status = candidate
                break
    return Cause(
        category=category,
        stage=stage,
        provider=provider,
        code=str(http_status) if http_status is not None else None,
        message=message,
        session_id=session_id,
        model_host=model_host,
        key_spend_limit=(
            True
            if categorised.key_spend_limit and category is CauseCategoryEnum.OUT_OF_CREDIT
            else None
        ),
    )


# ---------------------------------------------------------------------------
# Public API: run_lifecycle context manager
# ---------------------------------------------------------------------------


class ConcurrentRunError(RuntimeError):
    """Raised when another live run already owns the project's PID file."""


class RunHandle:
    """Handle yielded by ``run_lifecycle`` — lets the CLI attach cost data.

    Mutable because the cost is only known after the pipeline returns.
    Stays ``None`` for runs that didn't make LLM calls (transcribe-only
    with local Whisper) — that's fine; the terminus event records None.
    """

    def __init__(
        self,
        run_id: str,
        *,
        events_file: Path | None = None,
        kind: KindEnum | None = None,
        started_at: str | None = None,
    ) -> None:
        self.run_id = run_id
        self.cost: RunCost | None = None
        self.summary: PipelineSummary | None = None
        # Envelope for in-flight progress events emitted via ``progress``.
        self._events_file = events_file
        self._kind = kind
        self._started_at = started_at
        self._progress_warned = False

    def set_cost(self, cost: RunCost | None) -> None:
        """Attach the cost totals; stamped onto the terminus event."""
        self.cost = cost

    def set_summary(self, summary: PipelineSummary | None) -> None:
        """Attach the per-stage outcome rollup; stamped onto the terminus event."""
        self.summary = summary

    def progress(
        self,
        *,
        stage: str | None = None,
        sessions_complete: int | None = None,
        sessions_total: int | None = None,
        sessions_new: int | None = None,
        sessions_cached: int | None = None,
        sessions_readable: int | None = None,
        stage_fraction: float | None = None,
        eta_remaining_seconds: float | None = None,
        predicted_total_seconds: float | None = None,
        elapsed_seconds: float | None = None,
        stage_base: float | None = None,
        stage_span: float | None = None,
        stage_expected_seconds: float | None = None,
    ) -> None:
        """Emit one in-flight ``run_progress`` event — the pipeline's sink.

        The pipeline computes the numbers (it owns the estimator + session
        loops); the handle owns the envelope (run_id / kind / started_at /
        events_file) and writes through ``append_event`` (the only
        0o600 + O_NOFOLLOW path — never open the file directly).

        Best-effort by design: a progress write must never fail an
        otherwise-healthy run. But the swallow is *narrow* — only the I/O is
        guarded, only ``OSError`` (disk full / fsync / symlink attack), and
        it logs once. The model is built BEFORE the ``try`` so a programmer
        error (bad type) still raises instead of hiding as "no progress".
        """
        if self._events_file is None:
            return
        event = RunProgressEvent(
            ts=_now_iso(),
            run_id=self.run_id,
            kind=self._kind or KindEnum.RUN,
            started_at=self._started_at or _now_iso(),
            stage=stage,
            sessions_complete=sessions_complete,
            sessions_total=sessions_total,
            sessions_new=sessions_new,
            sessions_cached=sessions_cached,
            sessions_readable=sessions_readable,
            stage_fraction=stage_fraction,
            eta_remaining_seconds=eta_remaining_seconds,
            predicted_total_seconds=predicted_total_seconds,
            elapsed_seconds=elapsed_seconds,
            stage_base=stage_base,
            stage_span=stage_span,
            stage_expected_seconds=stage_expected_seconds,
        )
        try:
            append_event(self._events_file, event)
        except OSError as exc:
            if not self._progress_warned:
                self._progress_warned = True
                log.warning(
                    "progress_write_failed run_id=%s stage=%s: %s "
                    "(further progress-write failures suppressed)",
                    self.run_id, stage, exc,
                )


def _process_envelope(start_time: str) -> Process:
    return Process(
        pid=os.getpid(),
        start_time=start_time,
        hostname=socket.gethostname(),
        user=os.environ.get("USER") or os.environ.get("USERNAME") or "unknown",
        bristlenose_version=_bristlenose_version,
        python_version=sys.version.split()[0],
        os=f"{platform.system().lower()}-{platform.machine().lower()}",
    )


def _reconcile_stranded_run(events_file: Path) -> None:
    """If the events log tail is a stranded run_started, append synthesised run_failed.

    Append-only — never rewrites. Preserves prior run_id / kind / started_at
    so the synthesised terminus correlates back to its start.
    """
    events = read_events(events_file)
    if not events:
        return
    # Key off the last *lifecycle* event — skip in-flight run_progress
    # telemetry, or a trailing progress line would suppress reconciliation of
    # a genuinely stranded run_started (Finding 1).
    tail: AnyEvent | None = None
    for ev in reversed(events):
        if isinstance(ev, RunProgressEvent):
            continue
        tail = ev
        break
    if not isinstance(tail, RunStartedEvent):
        return
    now = _now_iso()
    synth = RunFailedEvent(
        ts=now,
        run_id=tail.run_id,
        kind=tail.kind,
        started_at=tail.started_at,
        ended_at=now,
        cause=Cause(
            category=CauseCategoryEnum.UNKNOWN,
            message="Analysis stopped unexpectedly.",
        ),
    )
    append_event(events_file, synth)
    log.info(
        "events.recover_stranded run_id=%s kind=%s",
        tail.run_id, tail.kind.value,
    )


def _mint_study_marker(output_dir: Path) -> None:
    """Give the study its id if the folder carries none (``study_marker.py``).

    Never fails a run: an identity it could not write is minted by the next
    run, or by the serve, and a run is worth more than its label.
    """
    from bristlenose import study_marker

    try:
        study_marker.read_or_mint(output_dir, minted_by="run")
    except (OSError, ValueError) as exc:
        log.warning("could not write the study marker in %s: %s", output_dir, exc)


@contextmanager
def run_lifecycle(
    output_dir: Path,
    kind: KindEnum,
    *,
    install_signal_handlers: bool = True,
    _startup_checked: bool = False,
) -> Iterator[RunHandle]:
    """Wrap a CLI command body with run-level event-log discipline.

    Yields a ``RunHandle``. Use ``handle.set_cost(...)`` after the
    pipeline returns to stamp token + USD totals onto the terminus event.

    Behaviour summary:
        - Refuses if another live run owns the project (PID file +
          start-time match). Raises ``ConcurrentRunError``.
        - Reconciles a stranded prior ``run_started`` (PID dead or
          start-time mismatch) by appending a synthesised ``run_failed``
          before starting the new run.
        - Appends ``run_started`` and writes the PID file.
        - On clean exit: appends ``run_completed``, removes PID file.
        - On ``KeyboardInterrupt`` / ``SystemExit(0)``: cancelled or
          completed as appropriate, removes PID file.
        - On other exceptions: appends ``run_failed`` with categorised
          cause, removes PID file, re-raises.
    """
    from bristlenose.utils.study_startup import require_study_startup

    # CLI run checks before its intentional output-to-backup preparation.
    # Rechecking that owned in-process gap would refuse a normal Re-analyse.
    if not _startup_checked:
        require_study_startup(output_dir)

    global _caught_signal, _hosted_backstop
    # This run has not been signalled: a signal recorded before it (an earlier
    # run in this process) must not make its failure read as a cancel.
    _caught_signal = None
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / ".bristlenose").mkdir(parents=True, exist_ok=True)

    events_file = events_path(output_dir)

    # --- Concurrent-run check.
    existing = _read_pid_file(output_dir)
    if existing is not None and _is_alive_owned(existing):
        raise ConcurrentRunError(
            f"Another run is already in progress for this project "
            f"(pid={existing.get('pid')}, run_id={existing.get('run_id')}). "
            f"Delete {pid_file_path(output_dir)} if you are sure no run is active.",
        )

    # --- Stranded prior run reconciliation.
    _reconcile_stranded_run(events_file)
    if existing is not None:
        # Stale PID file — clean up before writing our own.
        _remove_pid_file(output_dir)

    # --- Start.
    if install_signal_handlers:
        _install_signal_handlers()

    run_id = new_run_id()
    started_at = _now_iso()
    proc_start_time = _ps_start_time(os.getpid()) or started_at
    proc = _process_envelope(proc_start_time)

    started_event = RunStartedEvent(
        ts=started_at,
        run_id=run_id,
        kind=kind,
        started_at=started_at,
        process=proc,
    )
    handle = RunHandle(
        run_id,
        events_file=events_file,
        kind=kind,
        started_at=started_at,
    )

    # The Mac app's pid, for a run it started. A hosted run is never launchd's
    # child, so a parent of 1 at entry means the app had already gone.
    host_ppid = os.getppid() if os.environ.get("_BRISTLENOSE_HOSTED_BY_DESKTOP") == "1" else None

    def _failure_terminus(ended: str, cause: Cause, kw: _TerminusKwargs) -> AnyEvent:
        """``run_failed`` — unless the app that started this run has gone.

        A run outliving the Mac app fails at its next print (stdout was a pipe
        to the app) or is cut short by the parent-death watcher, and a print
        inside the watcher's 0.5 s window used to win: "CLI exited with code
        1" for a run the researcher had quit (R19). Whatever it ended with, it
        ended because they left, so it is recorded as stopped, and resuming
        surfaces any real failure again. The original cause stays in the
        message and the log.
        """
        if _caught_signal is not None:
            # Stopped, and the unwind then failed: a print to the terminal that
            # had just closed raises EIO in place of the stop (R122). It ended
            # because it was stopped.
            name = signal.Signals(_caught_signal).name
            log.warning(
                "run_cancelled run_id=%s by %s — the unwind then ended with category=%s",
                run_id, name, cause.category.value,
            )
            return RunCancelledEvent(
                ts=ended, run_id=run_id, kind=kind, started_at=started_at,
                ended_at=ended,
                cause=Cause(
                    category=CauseCategoryEnum.USER_SIGNAL,
                    signal=int(_caught_signal),
                    signal_name=name,
                    # A forensic record: English whatever the CLI locale.
                    message=f"stopped; the run then ended with: "
                            f"{cause.message or cause.category.value}",
                ),
                **kw,
            )
        if host_ppid is not None and (host_ppid == 1 or os.getppid() != host_ppid):
            log.warning(
                "run_cancelled run_id=%s host_left — the run ended with category=%s",
                run_id, cause.category.value,
            )
            return RunCancelledEvent(
                ts=ended, run_id=run_id, kind=kind, started_at=started_at,
                ended_at=ended,
                cause=Cause(
                    category=CauseCategoryEnum.USER_SIGNAL,
                    # A forensic record: English whatever the CLI locale.
                    message=(
                        "The app running this analysis exited; the run then "
                        f"ended with: {cause.message or cause.category.value}"
                    ),
                ),
                **kw,
            )
        return RunFailedEvent(
            ts=ended, run_id=run_id, kind=kind, started_at=started_at,
            ended_at=ended, cause=cause, **kw,
        )

    def _terminus_kwargs() -> _TerminusKwargs:
        """Render handle-attached cost + summary as terminus-event kwargs."""
        out: _TerminusKwargs = {}
        if handle.cost is not None:
            out["input_tokens"] = handle.cost.input_tokens
            out["output_tokens"] = handle.cost.output_tokens
            out["cost_usd_estimate"] = handle.cost.cost_usd_estimate
            out["price_table_version"] = handle.cost.price_table_version
        if handle.summary is not None:
            out["summary"] = handle.summary
        return out

    terminus_written = False

    def _append_terminus(event: AnyEvent, *, timeout: float = -1) -> bool:
        """Append the run's one terminus; False if one is written, or the lock
        is not had within *timeout* seconds."""
        nonlocal terminus_written
        if not _terminus_lock.acquire(timeout=timeout):
            return False
        try:
            if terminus_written:
                return False
            append_event(events_file, event)
            terminus_written = True
            return True
        finally:
            _terminus_lock.release()

    def _backstop(signum: int) -> None:
        ended = _now_iso()
        wrote = _append_terminus(RunCancelledEvent(
            ts=ended, run_id=run_id, kind=kind, started_at=started_at, ended_at=ended,
            cause=Cause(
                category=CauseCategoryEnum.USER_SIGNAL,
                signal=signum,
                signal_name=signal.Signals(signum).name,
                # A forensic record: English whatever the CLI locale.
                message=f"still stopping {_HOSTED_STOP_GRACE_S:g} s after the signal",
            ),
            **_terminus_kwargs(),
        ), timeout=_BACKSTOP_LOCK_TIMEOUT_S)
        log.warning(
            "run_cancelled run_id=%s backstop — still running %g s after %s%s",
            run_id, _HOSTED_STOP_GRACE_S, signal.Signals(signum).name,
            "" if wrote else " (terminus already written, or its write stuck)",
        )
        _remove_own_pid_file(output_dir, run_id)

    # `append_event` itself is INSIDE the guard, and that placement is the whole
    # point. A signal arriving during startup used to raise KeyboardInterrupt
    # straight out of __enter__ with no terminus ever written: the run read as
    # *stranded*, the next start reconciled it to run_failed, and a researcher
    # who pressed Ctrl-C was told their run had failed.
    #
    # The subtle part is where the window actually begins. The debt is created
    # not when append_event RETURNS but when the line becomes OBSERVABLE — which
    # happens mid-call, before the fsync and close:
    #
    #     write → [a reader can see run_started here] → fsync → close → return
    #
    # A first pass at this fix opened the guard on the statement after
    # append_event, on the reasoning that the remaining gap was one bytecode
    # instruction. It isn't: the gap is that whole tail, milliseconds wide on a
    # contended filesystem. It survived a local 8x stress run and failed on
    # ubuntu 3.11 in CI, inside the very test written to prove the fix.
    #
    # So: everything from the append onwards is guarded. A partially-written
    # run_started plus a cancel is fine — read_events already tolerates a
    # partial tail line.
    #
    # run.pid is written BEFORE run_started. A reader that sees run_started with
    # no live pid file reads the run as stranded, and a Mac scan landing in that
    # gap kept the verdict (20 Oct 2026). The outer finally removes the pid file.
    telemetry_tokens: tuple[object, object] | None = None
    _hosted_backstop = _backstop
    try:
        try:
            _write_pid_file(output_dir, run_id, proc_start_time)
            append_event(events_file, started_event)
            log.info("run_started run_id=%s kind=%s", run_id, kind.value)
            _mint_study_marker(output_dir)
            telemetry_tokens = telemetry.set_run_context(
                run_id, output_dir / ".bristlenose",
            )
            yield handle
        except KeyboardInterrupt as exc:
            sig = _caught_signal or signal.SIGINT
            ended = _now_iso()
            cancel_cause = Cause(
                category=CauseCategoryEnum.USER_SIGNAL,
                signal=int(sig),
                signal_name=signal.Signals(sig).name,
                message=str(exc) or None,
            )
            _append_terminus(RunCancelledEvent(
                ts=ended, run_id=run_id, kind=kind, started_at=started_at,
                ended_at=ended, cause=cancel_cause, **_terminus_kwargs(),
            ))
            log.info("run_cancelled run_id=%s signal=%s", run_id, cancel_cause.signal_name)
            telemetry.trim_run_terminus()
            raise
        except SystemExit as exc:
            code = exc.code if isinstance(exc.code, int) else (1 if exc.code else 0)
            ended = _now_iso()
            if code == 0:
                _append_terminus(RunCompletedEvent(
                    ts=ended, run_id=run_id, kind=kind, started_at=started_at,
                    ended_at=ended, **_terminus_kwargs(),
                ))
                log.info("run_completed run_id=%s exit_code=0", run_id)
            else:
                terminus = _failure_terminus(
                    ended,
                    Cause(
                        category=CauseCategoryEnum.UNKNOWN,
                        # A forensic record: English whatever the CLI locale.
                        message=t_in("en", "server.statusPage.cliExitedWithCode", code=code),
                        exit_code=code,
                    ),
                    _terminus_kwargs(),
                )
                _append_terminus(terminus)
                log.info("%s run_id=%s exit_code=%s", terminus.event.value, run_id, code)
            telemetry.trim_run_terminus()
            raise
        except PipelineAbandonedError as exc:
            # Abandon path: stage produced no usable data. The exception
            # carries its own cause + accumulated summary; prefer those over
            # the handle's (the handle may not have been populated yet).
            ended = _now_iso()
            kw = _terminus_kwargs()
            kw["summary"] = exc.summary
            terminus = _failure_terminus(ended, exc.cause, kw)
            _append_terminus(terminus)
            if isinstance(terminus, RunFailedEvent):
                log.error(
                    "run_abandoned run_id=%s category=%s",
                    run_id, exc.cause.category.value,
                )
            telemetry.trim_run_terminus()
            raise
        except BaseException as exc:
            ended = _now_iso()
            cause = categorise_exception(exc)
            terminus = _failure_terminus(ended, cause, _terminus_kwargs())
            _append_terminus(terminus)
            log.info("%s run_id=%s category=%s", terminus.event.value, run_id, cause.category.value)
            telemetry.trim_run_terminus()
            raise
        else:
            ended = _now_iso()
            _append_terminus(RunCompletedEvent(
                ts=ended, run_id=run_id, kind=kind, started_at=started_at,
                ended_at=ended, **_terminus_kwargs(),
            ))
            log.info("run_completed run_id=%s", run_id)
            telemetry.trim_run_terminus()
    finally:
        # Here, not in each handler: a terminus append that raises (a full disk
        # fails it as surely as run_started) skipped the handler's removal and
        # left run.pid naming a dead process. Guarded so a failed unlink neither
        # replaces the exception unwinding nor skips the rest of this block;
        # readers take a dead pid's file as stale.
        try:
            _remove_pid_file(output_dir)
        except OSError:
            log.warning("run.pid not removed run_id=%s", run_id, exc_info=True)
        # An armed timer keeps its own reference: a hosted exit that hangs
        # after this point is still ended.
        _hosted_backstop = None
        # None when the signal landed before set_run_context ran — there is
        # then no contextvar state to restore.
        if telemetry_tokens is not None:
            telemetry.reset_run_context(telemetry_tokens)
