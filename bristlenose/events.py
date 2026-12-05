"""Run-level event log — Phase 4a-pre.

Append-only NDJSON at ``<output_dir>/.bristlenose/pipeline-events.jsonl``.
One JSON object per line; every mutation is an event.

This is the **single source of truth for run-level outcome data**. The
manifest (``manifest.py``) keeps its existing per-stage-resume job;
"current run state" is derived by tail-reading this log.

See ``docs/design-pipeline-resilience.md`` §"Run outcomes and intent" for
the full design.
"""

from __future__ import annotations

import json
import math
import os
import secrets
import time
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from bristlenose.manifest import (
    PipelineManifest,
    StageStatus,
    load_manifest,
)
from bristlenose.utils.fs import open_private

EVENTS_FILENAME = "pipeline-events.jsonl"
SCHEMA_VERSION = 1

# 4 KB cap on cause.message — protects Swift's 64 KB readLogTail window.
CAUSE_MESSAGE_MAX = 4096

# Max StageFailure entries persisted per StageOutcome.failed list. With
# CAUSE_MESSAGE_MAX (4 KB), a 50-failure stage could otherwise produce a
# 200 KB terminus line and bust the desktop's 64 KB readLogTail window
# (silent event drop → "state unknown" pill). 10 keeps the worst-case
# line under 64 KB while still surfacing enough per-session detail for
# the diagnostic-pill popover. The truncation appends a synthetic
# placeholder entry recording the dropped count, so the desktop can show
# "+ N more failures" without re-reading the original log.
STAGE_FAILED_MAX = 10


# ---------------------------------------------------------------------------
# Enums
# ---------------------------------------------------------------------------


class KindEnum(str, Enum):
    """What was attempted. Render is intentionally absent — see design doc."""

    RUN = "run"
    ANALYZE = "analyze"
    TRANSCRIBE_ONLY = "transcribe-only"


class OutcomeEnum(str, Enum):
    """Terminus outcome. No `running` — in-flight is absence of terminus."""

    COMPLETED = "completed"
    CANCELLED = "cancelled"
    FAILED = "failed"


class ReflowScopeEnum(str, Enum):
    """How much the report display must change after an incremental run.

    Drives the desktop idle-flag reflow hold (design-incremental-analysis §9):
    ``none`` skips the hold entirely (nothing changed downstream of
    transcription); ``additive`` can reflow immediately (new quotes landed but
    no pre-existing quote's section/theme membership shifted); ``restructure``
    waits for the user to be idle (membership may move underneath them). Emit
    ``restructure`` conservatively when additive-vs-restructure can't be
    distinguished — the UX just holds longer than strictly necessary.
    """

    NONE = "none"
    ADDITIVE = "additive"
    RESTRUCTURE = "restructure"


class CauseCategoryEnum(str, Enum):
    """Dispatch enum for failure / cancellation cause.

    The source of the vocabulary. Swift ``CauseCategory`` mirrors it exactly;
    Swift ``PipelineFailureCategory`` mirrors it with named differences. Both,
    and the status page and AutoCode maps, are read and checked by
    ``tests/test_failure_category_parity.py``. Add cases; never rename one.
    """

    USER_SIGNAL = "user_signal"
    AUTH = "auth"
    OUT_OF_CREDIT = "out_of_credit"  # billing exhausted; terminal until top-up
    QUOTA = "quota"  # rate-limited / transient quota; back off and retry
    API_REQUEST = "api_request"
    # The provider doesn't serve the model the run asked for — retired,
    # deprecated, unknown, or no such Azure deployment. Not a malformed request:
    # the remedy is another model (R102).
    MODEL_UNAVAILABLE = "model_unavailable"
    API_SERVER = "api_server"
    NETWORK = "network"
    WHISPER = "whisper"
    MISSING_DEP = "missing_dep"
    MISSING_INPUT = "missing_input"
    MISSING_BINARY = "missing_binary"
    DISK = "disk"
    OUTPUT_TRUNCATED = "output_truncated"
    CLOUD_FETCH = "cloud_fetch"  # cloud placeholder never materialised; NOT a damaged file
    # One input file isn't in the report. Covers both halves of that outcome —
    # a format we decline and a file we can't read — because they are the same
    # consequence for the researcher and must carry the same weight on screen;
    # the specific reason rides in ``Cause.reason``, which is what the desktop
    # localises from — ``Cause.message`` is the English fallback, not the
    # source. See bristlenose/refusals.py.
    UNUSABLE_INPUT = "unusable_input"
    # Not transcribed yet, on purpose: Apple's first-run model was asked to
    # assume the UI language and the recording did not sound like it, so the
    # session waits for Whisper, which detects the language
    # (docs/design-apple-first-transcription.md §2). Retryable: the next run
    # after Whisper is on disk transcribes it. Not a reason to abandon a run.
    DEFERRED = "deferred"
    UNKNOWN = "unknown"


class UnusableReason(str, Enum):
    """Why one input file isn't in the report.

    Lives here, not in ``refusals.py``, because it is **on the wire**:
    ``Cause.reason`` carries it to the desktop, which localises from it.
    ``refusals.py`` re-exports it, so every existing
    ``from bristlenose.refusals import UnusableReason`` still resolves — the
    move is about import direction (``refusals`` imports ``events``, never the
    reverse), not about where the concept belongs conceptually.

    Values are the localisation key suffix on the Swift side
    (``desktop.pipeline.diagnostic.reason.<value>``), so **renaming a value is
    a wire break and a locale break at once**. Adding one obliges a new key in
    all 21 full locales — pinned by
    ``tests/test_pipeline_diagnostic_locale_keys.py``, which parametrises over
    this enum rather than an allow-list precisely so the obligation cannot be
    forgotten.
    """

    #: Extension we don't accept. A decision, not a defect.
    UNSUPPORTED_FORMAT = "unsupported_format"
    #: Zero bytes on disk — the everyday shape of a failed upload.
    EMPTY = "empty"
    #: Has a recognisable container header but won't decode: the tail is
    #: missing. A part-sent file share, a cancelled download.
    INCOMPLETE = "incomplete"
    #: No container header at all. Something else is wearing a media
    #: extension — a text file, a PDF, an HTML error page saved by a browser.
    NOT_A_RECORDING = "not_a_recording"
    #: Decodes fine, carries no audio stream. Nothing to transcribe.
    NO_AUDIO = "no_audio"
    #: A directory we were not allowed to open (``~/.Trash`` is the everyday
    #: one). Recorded and stepped over, never fatal.
    UNREADABLE_FOLDER = "unreadable_folder"
    #: Decoded and transcribed fine, and produced no words. A sound effect, a
    #: test tone, a recording of a room. Distinct from ``NO_AUDIO``: there IS an
    #: audio stream, it simply has nobody talking in it.
    NO_SPEECH = "no_speech"
    #: Couldn't be read and we can't say more than that.
    UNREADABLE = "unreadable"
    #: A second audio or video file in one session — ``interview.mp4`` beside
    #: ``interview.mov``. One is transcribed; this one is set aside, and
    #: stated rather than dropped (12 Oct 2026). A video beside an audio
    #: file is the everyday pair, not this.
    DUPLICATE_RECORDING = "duplicate_recording"
    #: A byte-identical copy of a session's transcript file, with no recording
    #: — the same Teams ``.vtt`` or ``.docx`` downloaded twice. Folded into the
    #: session that owns the bytes, set aside, and stated (decision #97,
    #: 21 Oct 2026). Its own word because "a second recording" is not what a
    #: transcript is.
    DUPLICATE_TRANSCRIPT = "duplicate_transcript"
    #: A transcript or subtitle file that reads and holds no lines: a
    #: Bristlenose ``.txt`` emptied by hand to its header, a VTT with no cues.
    #: Not ``EMPTY`` (its sentence is about a failed transfer) and not
    #: ``UNSUPPORTED_FORMAT`` (the format is one we read) — RE#20, decision
    #: #80, 22 Oct 2026.
    NO_LINES = "no_lines"
    #: A Google Meet "Notes by Gemini" document that holds no timed transcript:
    #: Gemini's summary, not what anyone said. Read as untimed paragraphs its
    #: sentences became quotes nobody said (decision #183, ruling 9, 31 Oct 2026).
    #: Judged by Meet's dated filename tail plus "nothing in it is timed", never
    #: by the localised tab headings.
    NOTES_ONLY = "notes_only"
    #: A ``.docx`` we opened and found no transcript in: nothing timed and no
    #: speaker turns, so a discussion guide, a brief or a screener, not what
    #: anyone said. Read as untimed paragraphs it became a session of quotes
    #: nobody said (the same harm as ``NOTES_ONLY``, which is the Meet-named
    #: special case). A format we offer, so a failure with a reason — unlike an
    #: extension we never offered, which is left alone (6 Nov 2026).
    NO_TRANSCRIPT = "no_transcript"
    #: A file that joined a session after the session was analysed — a
    #: ``.vtt`` dropped beside an analysed recording, a track added to an
    #: analysed Zoom folder. Set aside so the analysis keeps the files it was
    #: made from: read, it re-paid the session, renumbered its speakers and
    #: doubled its curated quotes (decision #129, 23 Oct 2026). A fresh start
    #: (Re-analyse, ``--clean``) reads it.
    ADDED_AFTER_ANALYSIS = "added_after_analysis"


class EventTypeEnum(str, Enum):
    RUN_STARTED = "run_started"
    RUN_PROGRESS = "run_progress"
    RUN_COMPLETED = "run_completed"
    RUN_CANCELLED = "run_cancelled"
    RUN_FAILED = "run_failed"


# Retryable rule — single source of truth (Swift mirrors).
_RETRYABLE: dict[CauseCategoryEnum, bool] = {
    CauseCategoryEnum.USER_SIGNAL: True,
    CauseCategoryEnum.AUTH: False,
    # Out of credit — re-running before a top-up fails identically, like AUTH.
    CauseCategoryEnum.OUT_OF_CREDIT: False,
    CauseCategoryEnum.QUOTA: True,
    CauseCategoryEnum.API_REQUEST: True,  # depends on `code`; default true
    # The same model is refused again on every attempt; the remedy is choosing
    # another one, like OUTPUT_TRUNCATED.
    CauseCategoryEnum.MODEL_UNAVAILABLE: False,
    CauseCategoryEnum.API_SERVER: True,
    CauseCategoryEnum.NETWORK: True,
    CauseCategoryEnum.WHISPER: True,  # depends on `code`; default true
    CauseCategoryEnum.MISSING_DEP: False,
    CauseCategoryEnum.MISSING_INPUT: False,
    CauseCategoryEnum.MISSING_BINARY: False,
    CauseCategoryEnum.DISK: False,
    # Re-running the same provider/model truncates again deterministically;
    # recovery requires switching model or pre-segmenting, so not retryable.
    CauseCategoryEnum.OUTPUT_TRUNCATED: False,
    # A cloud download that failed part-way — the recording is still there and
    # the next attempt may well get it, so this reads like NETWORK.
    CauseCategoryEnum.CLOUD_FETCH: True,
    # A file we refused: zero bytes, a truncated container, a text file wearing
    # a media extension. Re-running refuses it identically, like MISSING_INPUT
    # — the remedy is a different file, not another attempt.
    CauseCategoryEnum.UNUSABLE_INPUT: False,
    # Waiting for Whisper; the run after it lands transcribes the session.
    CauseCategoryEnum.DEFERRED: True,
    CauseCategoryEnum.UNKNOWN: True,
}


def is_retryable(category: CauseCategoryEnum) -> bool:
    """Return whether a cause category is retryable.

    Swift mirrors this rule. Don't store on disk — derive from category.
    """
    return _RETRYABLE[category]


# ---------------------------------------------------------------------------
# Models
# ---------------------------------------------------------------------------


class Cause(BaseModel):
    """Structured forensic cause for cancelled / failed runs."""

    category: CauseCategoryEnum
    code: str | None = None
    message: str | None = None
    #: Which refusal this is, when ``category`` is ``UNUSABLE_INPUT``. None for
    #: every other category, like ``provider`` / ``exit_code`` / ``signal_name``
    #: — ``Cause`` is a row of category-specific slots, and this is one more.
    #:
    #: **This is the field the desktop localises from.** ``message`` is English
    #: on the wire by design (the events log is a forensic record — a run
    #: analysed under one UI language must not render in that language forever),
    #: so without a discriminator the popover had no choice but to render the
    #: English raw, which it did in all 21 non-en locales until Aug 2026. The
    #: comment in ``refusals.py`` promising that "the user-facing surfaces
    #: localise from the reason, not from this text" described a field that did
    #: not exist. It does now.
    #:
    #: Additive: older readers ignore it and fall back to ``message``, and Swift
    #: decodes it as a plain optional string rather than an enum so an
    #: unrecognised value can never fail the decode. ``CauseCategory``'s own doc
    #: comment records what that costs — one unknown raw value took out the
    #: whole summary.
    reason: UnusableReason | None = None
    provider: str | None = None
    #: The model's host behind a gateway, when that host failed rather than the
    #: gateway or the key (any-llm through OpenRouter): its name ("Mistral"),
    #: "" when the gateway didn't name it, None otherwise. Another
    #: category-specific slot, additive like ``reason``: the Mac app doesn't run
    #: any-llm and its decoder ignores the key.
    model_host: str | None = None
    #: True when ``category`` is ``OUT_OF_CREDIT`` because the key reached its own
    #: spend limit (ChatGPT's per-key "Monthly spend limit"), not because the
    #: account ran dry. The remedy differs: raise the limit on the key, since adding
    #: credit to the account does not lift it. None otherwise. Another
    #: category-specific slot, additive like ``reason``: an older reader ignores it
    #: and says "out of credit", which is the old behaviour.
    key_spend_limit: bool | None = None
    stage: str | None = None
    session_id: str | None = None
    exit_code: int | None = None
    signal: int | None = None
    signal_name: str | None = None

    @field_validator("message", mode="before")
    @classmethod
    def _cap_message(cls, v: object) -> object:
        """Cap message at 4 KB at write time — protects Swift's read window."""
        if isinstance(v, str) and len(v.encode("utf-8")) > CAUSE_MESSAGE_MAX:
            # Truncate by bytes, not chars, to keep the cap honest.
            encoded = v.encode("utf-8")[:CAUSE_MESSAGE_MAX]
            # Drop a trailing partial UTF-8 sequence (rare edge case).
            v = encoded.decode("utf-8", errors="ignore")
        return v


class StageFailure(BaseModel):
    """One per-session (or stage-wide) failure caught inside a stage.

    ``session_id`` is None for stage-wide failures that aren't session-scoped
    (e.g. a single LLM call across all quotes in s11). The Cause carries the
    same shape used at run-level so the desktop can reuse its rendering.

    ``source_file`` is the **basename** of the input file this failure is about,
    when there is one. Added Jul 2026 because ``session_id`` alone cannot
    identify the file for failures that happen *before* a session exists — an
    unreadable or never-materialised recording fails at probe/ingest, so it never
    gets a session id at all, and every downstream surface was left unable to
    name it. Three consumers depend on it:

    1. the desktop sidebar row, which must keep a failed file out of the
       "+N unanalysed" drift count (that count is keyed on basename, so without
       this the same file is reported twice — once as waiting, once as failed);
    2. the report dashboard, which lists per-file failure reasons;
    3. the desktop failure pane, which names the file.

    Basename only, never a full path: it is matched against basenames on the
    Swift side, and a full path would leak directory structure into a diagnostic
    the user can copy out.
    """

    session_id: str | None = None
    source_file: str | None = None
    cause: Cause


class StageOutcome(BaseModel):
    """Per-stage rollup: how many were attempted, how many succeeded, what failed.

    ``duration_ms`` is the wall-clock the orchestrator spent in this stage on
    *this* run (not cumulative across resumes). The Swift popover renders it
    Xcode-build-log-style in a monospace trailing column. ``None`` when the
    stage didn't run (cache hit on every entry, or the stage was skipped) —
    distinct from ``0`` which would mean "ran but instantaneous".
    """

    attempted: int = 0
    succeeded: int = 0
    failed: list[StageFailure] = Field(default_factory=list)
    duration_ms: int | None = None
    #: Files in the folder whose format Bristlenose never offered to read (a
    #: ``.py``, a ``.txt``, an ``.xlsx``): not attempted, so not failed and not in
    #: ``attempted``. A count only — the names stay in the log, because this
    #: summary reaches ``pipeline-events.jsonl``. The desktop popover says
    #: "N other files left alone" from it, only when it is already open for a
    #: real failure (6 Nov 2026). Also counts Zoom's per-person audio tracks
    #: beside a meeting's own recording (``s01_ingest.ZOOM_PARTICIPANT_TRACK``,
    #: 16 Nov 2026): an export option, never transcribed, nothing to state.
    left_alone: int = 0


class RunWarning(BaseModel):
    """Something the researcher would expect is missing from a finished run, and why.

    Not a failure of a session (nothing in any ``failed`` list), and not a refusal:
    the run completed and the report exists. The Mac reads it to say "Partial
    completion" and to name the cause in the popover, as the terminal says
    "Done with warnings" (owner, 11 Nov 2026, docs/mockups/done-with-warnings-mac-row.html).

    ``kind`` names what is missing; ``reason`` says why, in a closed vocabulary the Mac
    maps to words: for ``discussion_lens``, ``no_clear_moderator`` (the lens could not tell
    which speaker asked the questions), a ``CauseCategoryEnum`` value (the model could not
    read the sessions) or ``unknown`` (the stage failed and no cause was captured); for
    ``people_file``, ``unreadable``. An
    expected absence (an unmoderated study, no guide) is never a warning. Ids and counts
    only, like the failure entries beside it: no free text, no names.
    """

    kind: Literal["discussion_lens", "people_file"]
    reason: str
    line: int | None = None  # people_file: the line the parser stopped at, when it knows


class PipelineSummary(BaseModel):
    """Per-pipeline-stage outcome rollup attached to terminus events.

    Each field is None when the corresponding stage didn't run (e.g.
    transcripts is None for ``analyze``; quotes / themes are None for
    ``transcribe-only``). Empty ``failed`` list means full success.
    """

    # Stage 1-2. ``attempted`` counts every candidate the scan considered,
    # ``succeeded`` the files that reached a session, ``failed`` one entry per
    # file left out — declined by format, or accepted and then unreadable.
    #
    # The slot did not exist until Aug 2026, which is why refusals reached no
    # surface at all: ``StageFailure.source_file`` had been added in Jul 2026
    # for exactly this case, and three consumers already keyed on it, but there
    # was nowhere in the summary to put one. A non-empty ``failed`` here does
    # NOT mean the run failed — outcome 2 of the taxonomy in
    # docs/design-analysis-lifecycle.md §5.1 is a pass.
    ingest: StageOutcome | None = None
    transcripts: StageOutcome | None = None
    topics: StageOutcome | None = None
    quotes: StageOutcome | None = None
    themes: StageOutcome | None = None
    # Incremental-run deltas — None on a first/full run. ``new_sessions`` drives
    # the desktop "+N new sessions" post-completion subtitle; ``reflow_scope``
    # drives the idle-flag reflow hold. Counts only (re-id-safe). Contract:
    # docs/private/handoffs/incremental-ux-glue.md.
    new_sessions: int | None = None
    reflow_scope: ReflowScopeEnum | None = None
    # Quotes the model got wrong in THIS run's replies and the session went on without
    # (``salvage_items``): session id -> count. None when none were left out. Not a
    # failure (the session is in the report), so it is not in any ``failed`` list; the
    # Mac reads it to say "Done with warnings" as the CLI does (owner, 3 Nov 2026).
    # Ids and counts only, like the failure entries beside it.
    quotes_left_out: dict[str, int] | None = None
    # What a finished run is missing that the researcher would expect, and why: a lens
    # that was not built, a names file that could not be read. None when nothing is.
    warnings: list[RunWarning] | None = None


def sessions_analysed(summary: PipelineSummary | None) -> tuple[int, int] | None:
    """How much of a run's report there is: (sessions with quotes, sessions tried).

    ``total`` is every session the run set out to analyse: the transcripts
    bucket's ``attempted`` (cached and fresh), or the quotes bucket's for
    ``analyze``, which has no transcripts bucket. ``done`` is the sessions that
    reached the report with quotes: the quotes bucket's ``succeeded``, which
    already leaves out a session lost at transcription. Files refused at ingest
    are not sessions and count in neither; topic and theme failures degrade a
    session, they do not remove it. None when there is nothing to count, and
    when no quotes stage ran: a transcribe-only run analysed nothing.

    The run's end line says "8 of 10 sessions analysed" from this, and the Mac
    row says the same from its mirror, ``PipelineSummary.sessionsAnalysed``
    (decisions #134 and #139, 24 Oct 2026).
    """
    if summary is None or summary.quotes is None:
        return None
    total = (summary.transcripts.attempted if summary.transcripts is not None
             else summary.quotes.attempted)
    if total <= 0:
        return None
    return max(0, min(summary.quotes.succeeded, total)), total


class PipelineAbandonedError(Exception):
    """Pipeline produced no usable data; report MUST NOT be written.

    Raised when an entire stage's attempts all failed (e.g. every session's
    transcription raised, or every quote-extraction LLM call raised). The
    ``summary`` carries whatever partial outcome data was accumulated up to
    the abandon point so the terminus event can render a useful diagnostic.
    """

    def __init__(self, cause: Cause, summary: PipelineSummary) -> None:
        super().__init__(cause.message or "Pipeline abandoned")
        self.cause = cause
        self.summary = summary


class Process(BaseModel):
    """Diagnostics envelope captured once on run_started."""

    pid: int
    start_time: str  # opaque per-platform liveness token, equality only (run_lifecycle._ps_start_time)
    hostname: str
    user: str
    bristlenose_version: str
    python_version: str
    os: str  # e.g. "darwin-arm64"


class _EventBase(BaseModel):
    schema_version: int = SCHEMA_VERSION
    ts: str
    event: EventTypeEnum
    run_id: str
    kind: KindEnum
    started_at: str


class RunStartedEvent(_EventBase):
    event: EventTypeEnum = EventTypeEnum.RUN_STARTED
    process: Process


class RunProgressEvent(_EventBase):
    """In-flight progress — NOT a lifecycle/terminus event.

    Emitted per-stage and (for transcription) within-file. Carries counts
    and timings ONLY — never an id, filename, speaker label, or any
    transcript-derived string, so it never becomes a re-identification
    surface (sibling rule to ``pii_summary.txt`` / ``llm-calls.jsonl``).
    Readers that derive run *state* (in-flight vs terminus) MUST skip these
    — see ``tail_run_state`` / ``_reconcile_stranded_run`` and the Swift
    ``EventLogReader``. A trailing progress line is not a terminus.
    """

    event: EventTypeEnum = EventTypeEnum.RUN_PROGRESS
    stage: str | None = None
    sessions_complete: int | None = None
    sessions_total: int | None = None
    # Corpus-level new-vs-cached session breakdown for the whole run: how many
    # of the project's sessions are fresh work this run vs carried over from
    # cache. **Independent of the stage-scoped ``sessions_complete``/
    # ``sessions_total`` above** — those count only the current stage's batch
    # (e.g. transcription's batch excludes subtitle/docx sessions, which are
    # never re-transcribed), so ``sessions_new`` may exceed ``sessions_total``.
    # Matches ``PipelineSummary.new_sessions`` at completion. Counts only
    # (re-id-safe). None only on a full cache-hit run, which emits no progress.
    sessions_new: int | None = None
    sessions_cached: int | None = None
    # How many sessions have a readable transcript so far — a first analysis
    # delivers them one by one (docs/design-progressive-lenses.md, Phase 1).
    # Carried on every progress line once it is non-zero, because readers take
    # the newest line only. A count, never which sessions (re-id rule above).
    sessions_readable: int | None = None
    # 0..1 measured within-stage progress where the backend exposes it
    # (e.g. within-file audio fraction on faster-whisper); None otherwise.
    stage_fraction: float | None = None
    eta_remaining_seconds: float | None = None
    predicted_total_seconds: float | None = None
    # Python-measured elapsed; reserved for the orphan-attach elapsed baseline
    # (Swift can't measure it from a mid-run attach). Not yet read Swift-side.
    elapsed_seconds: float | None = None
    # The slice of the ring ``stage`` owns (R27, `timing.StageBudget`): the
    # share of the run's expected time before it, its own share, and its
    # expected seconds. On every estimator-stage line of a run with timing
    # history; absent on a cold run and on the download stage, where the Mac
    # app keeps its elapsed-over-predicted ring. Shares, never anything that
    # names a session.
    stage_base: float | None = None
    stage_span: float | None = None
    stage_expected_seconds: float | None = None

    @field_validator(
        "stage_fraction",
        "eta_remaining_seconds",
        "predicted_total_seconds",
        "elapsed_seconds",
        "stage_base",
        "stage_span",
        "stage_expected_seconds",
        mode="before",
    )
    @classmethod
    def _finite_or_none(cls, v: object) -> object:
        """Coerce non-finite floats (inf/nan) to None.

        A degenerate Welford profile can yield inf/nan; pydantic would emit
        bare ``Infinity`` / ``NaN`` (invalid JSON) which Swift's JSONDecoder
        silently rejects. None makes "no estimate" explicit instead.
        """
        if isinstance(v, float) and not math.isfinite(v):
            return None
        return v


class _TerminusEvent(_EventBase):
    ended_at: str
    outcome: OutcomeEnum
    cause: Cause | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    cost_usd_estimate: float | None = None
    price_table_version: str | None = None
    # Per-stage outcome rollup. None when the run didn't reach a stage that
    # would have populated it (e.g. crashed in ingest); also None on legacy
    # event lines emitted before this field existed (decode-compatible).
    summary: PipelineSummary | None = None


class RunCompletedEvent(_TerminusEvent):
    event: EventTypeEnum = EventTypeEnum.RUN_COMPLETED
    outcome: OutcomeEnum = OutcomeEnum.COMPLETED
    cause: None = None  # always null


class RunCancelledEvent(_TerminusEvent):
    event: EventTypeEnum = EventTypeEnum.RUN_CANCELLED
    outcome: OutcomeEnum = OutcomeEnum.CANCELLED
    cause: Cause = Field(...)  # required


class RunFailedEvent(_TerminusEvent):
    event: EventTypeEnum = EventTypeEnum.RUN_FAILED
    outcome: OutcomeEnum = OutcomeEnum.FAILED
    cause: Cause = Field(...)  # required

    @field_validator("cause")
    @classmethod
    def _message_required_for_non_user_signal(cls, v: Cause) -> Cause:
        """Writer rule: message must be populated for non-user_signal causes."""
        if v.category != CauseCategoryEnum.USER_SIGNAL and not v.message:
            raise ValueError(
                "Cause.message is required when category != user_signal "
                "(use str(exc) if nothing better is available)",
            )
        return v


# Convenience union — discriminate by `event` field on read.
AnyEvent = (
    RunStartedEvent
    | RunProgressEvent
    | RunCompletedEvent
    | RunCancelledEvent
    | RunFailedEvent
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _now_iso() -> str:
    return datetime.now(tz=timezone.utc).isoformat().replace("+00:00", "Z")


def events_path(output_dir: Path) -> Path:
    return output_dir / ".bristlenose" / EVENTS_FILENAME


# Crockford base32 alphabet — ULID spec.
_CROCKFORD = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"


def new_run_id() -> str:
    """Generate a fresh ULID — 26-char Crockford-base32, sortable by time.

    No external dep — ULIDs are 128 bits = 48-bit ms timestamp + 80 bits
    randomness, encoded in Crockford base32.
    """
    ts_ms = int(time.time() * 1000) & ((1 << 48) - 1)
    rand_bits = secrets.randbits(80)
    value = (ts_ms << 80) | rand_bits
    out: list[str] = []
    for _ in range(26):
        out.append(_CROCKFORD[value & 0x1F])
        value >>= 5
    return "".join(reversed(out))


# ---------------------------------------------------------------------------
# Writer
# ---------------------------------------------------------------------------


def _truncate_failed(outcome: StageOutcome | None) -> StageOutcome | None:
    """Cap ``outcome.failed`` at STAGE_FAILED_MAX and append a placeholder.

    Returns the (possibly new) StageOutcome — caller should swap it in.
    Pure: never mutates the input.
    """
    if outcome is None or len(outcome.failed) <= STAGE_FAILED_MAX:
        return outcome
    # Real failures first (a stable sort), so the ones the researcher must act
    # on are the ones kept, and the dropped tail is deferrals wherever it can
    # be. The tail keeps its kind when it is all deferrals: read as unknown, it
    # put a failure among recordings only waiting for Whisper, so the Mac row
    # said "N of M sessions analysed" instead of "Waiting for Whisper", and a
    # deferral that fell in the tail beside real failures lost the Mac's
    # re-run when Whisper lands (24 Oct 2026). Any other tail stays unknown,
    # as the v3 contract pins.
    ordered = sorted(outcome.failed, key=lambda f: f.cause.category == CauseCategoryEnum.DEFERRED)
    tail = ordered[STAGE_FAILED_MAX:]
    dropped = len(tail)
    every_deferred = all(f.cause.category == CauseCategoryEnum.DEFERRED for f in tail)
    placeholder = StageFailure(
        session_id=None,
        cause=Cause(
            category=CauseCategoryEnum.DEFERRED if every_deferred else CauseCategoryEnum.UNKNOWN,
            message=f"... and {dropped} more failures truncated",
        ),
    )
    return outcome.model_copy(update={
        "failed": [*ordered[:STAGE_FAILED_MAX], placeholder],
    })


#: Every ``PipelineSummary`` field that holds a ``StageOutcome``, derived from
#: the model rather than listed by hand.
#:
#: It *was* listed by hand, in four places inside one function, and adding the
#: ``ingest`` bucket in Aug 2026 walked straight into it: the new bucket was the
#: only one that could plausibly hold dozens of entries (one per declined file
#: in a folder of sixty), and it was the one bucket the cap did not reach. The
#: cap exists to keep the terminus line under 64 KB and to give the popover its
#: "+N more" row; a bucket outside it defeats both, silently.
_OUTCOME_FIELDS: tuple[str, ...] = tuple(
    name
    for name, field in PipelineSummary.model_fields.items()
    if field.annotation is not None and "StageOutcome" in str(field.annotation)
)


def _truncate_event_summary(event: AnyEvent) -> AnyEvent:
    """Apply STAGE_FAILED_MAX to a terminus event's per-stage failed lists.

    No-op for RunStartedEvent (no summary field) and for events whose every
    outcome bucket stays under the cap. Buckets are discovered from the model,
    so a new one is capped the day it is added.
    """
    summary = getattr(event, "summary", None)
    if summary is None:
        return event
    updates = {}
    for name in _OUTCOME_FIELDS:
        current = getattr(summary, name)
        capped = _truncate_failed(current)
        if capped is not current:
            updates[name] = capped
    if not updates:
        return event  # nothing changed
    return event.model_copy(
        update={"summary": summary.model_copy(update=updates)}
    )


def append_event(events_file: Path, event: AnyEvent) -> None:
    """Append one event line atomically.

    Uses ``O_APPEND`` + ``fsync``. POSIX guarantees seek-to-end-and-write
    is atomic per ``write()`` call on regular files; concurrent appenders
    that single-write a line under PIPE_BUF (4 KB on macOS) don't tear.
    The 4 KB cap on ``Cause.message`` keeps individual messages bounded;
    ``STAGE_FAILED_MAX`` (10) caps each per-stage ``failed`` list so a
    50-session failure doesn't produce a 200 KB terminus line that would
    bust the desktop's 64 KB ``readLogTail`` window. The
    ``ConcurrentRunError`` PID-file check is the real guard against
    parallel writers, since the manifest and SQLite DB also race.

    Mode 0o600 + O_NOFOLLOW: events log contains the OS username +
    hostname in the process envelope; restrict readability to the
    project owner and refuse to follow symlink-attacked paths.

    Survives process crashes (fsync). Power-loss durability is NOT
    promised on macOS — that requires F_FULLFSYNC, deferred per design doc.
    """
    events_file.parent.mkdir(parents=True, exist_ok=True)
    event = _truncate_event_summary(event)
    line = event.model_dump_json(exclude_none=False) + "\n"
    data = line.encode("utf-8")

    fd = open_private(events_file, os.O_WRONLY | os.O_CREAT | os.O_APPEND)
    try:
        os.write(fd, data)
        os.fsync(fd)
    finally:
        os.close(fd)


# ---------------------------------------------------------------------------
# Reader / tail
# ---------------------------------------------------------------------------


class RunState(BaseModel):
    """Derived current state from tail of events log + manifest.

    ``stages_complete`` is read from the manifest at display time, not
    stored in the events log (manifest is single source of truth for
    stage state — see design doc).
    """

    # The most recent run_* event, parsed. None if log missing/empty.
    last_event: AnyEvent | None = None
    # True when the tail is run_started without a following terminus.
    in_flight: bool = False
    # Stages marked complete in the manifest (derived at read time).
    stages_complete: list[str] = Field(default_factory=list)


def _parse_event_line(line: str) -> AnyEvent | None:
    """Parse one JSONL line into the right event model. None on malformed."""
    line = line.strip()
    if not line or line.startswith("\x00"):
        return None
    try:
        obj = json.loads(line)
    except json.JSONDecodeError:
        return None
    event_type = obj.get("event")
    try:
        if event_type == EventTypeEnum.RUN_STARTED.value:
            return RunStartedEvent.model_validate(obj)
        if event_type == EventTypeEnum.RUN_PROGRESS.value:
            return RunProgressEvent.model_validate(obj)
        if event_type == EventTypeEnum.RUN_COMPLETED.value:
            return RunCompletedEvent.model_validate(obj)
        if event_type == EventTypeEnum.RUN_CANCELLED.value:
            return RunCancelledEvent.model_validate(obj)
        if event_type == EventTypeEnum.RUN_FAILED.value:
            return RunFailedEvent.model_validate(obj)
    except Exception:
        return None
    return None


def _iter_event_lines(events_file: Path) -> list[str]:
    """Read all lines, discard NUL-padded / malformed trailing line.

    JSONL recovery recipe — power-loss can leave the trailing line as
    NULs; crash mid-write can leave it un-newline-terminated. Either way:
    drop and recover.
    """
    if not events_file.exists():
        return []
    raw = events_file.read_bytes()
    # Strip trailing NUL padding (power-loss tail).
    raw = raw.rstrip(b"\x00")
    if not raw:
        return []
    text = raw.decode("utf-8", errors="replace")
    lines = text.split("\n")
    # If the file didn't end with \n, the last entry is a partial line — drop it.
    if not text.endswith("\n") and lines:
        lines = lines[:-1]
    return [ln for ln in lines if ln.strip()]


def read_events(events_file: Path) -> list[AnyEvent]:
    """Read and parse all valid event lines. Skips malformed."""
    out: list[AnyEvent] = []
    for line in _iter_event_lines(events_file):
        ev = _parse_event_line(line)
        if ev is not None:
            out.append(ev)
    return out


def tail_run_state(events_file: Path, manifest_file: Path | None = None) -> RunState:
    """Derive current state from the tail of the events log + manifest.

    The most recent ``run_*`` event determines the state. If it is
    ``run_started`` with no following terminus, the run is in flight
    (PID liveness check happens in Slice 2 / Swift).
    """
    events = read_events(events_file)
    last_event: AnyEvent | None = None
    in_flight = False

    # Walk from the tail to find the most recent *lifecycle* event.
    # run_progress lines are in-flight telemetry, not state — skip them, or
    # a trailing progress line would mask the real terminus and mark a live
    # run as "not in flight" (Finding 1).
    for ev in reversed(events):
        if isinstance(ev, RunProgressEvent):
            continue
        last_event = ev
        in_flight = isinstance(ev, RunStartedEvent)
        break

    stages_complete: list[str] = []
    if manifest_file is not None and manifest_file.exists():
        # Derive stages_complete from manifest — single source of truth.
        manifest_dir = manifest_file.parent.parent  # .bristlenose/ -> output_dir
        loaded: PipelineManifest | None = load_manifest(manifest_dir)
        if loaded is not None:
            stages_complete = [
                name
                for name, rec in loaded.stages.items()
                if rec.status == StageStatus.COMPLETE
            ]

    return RunState(
        last_event=last_event,
        in_flight=in_flight,
        stages_complete=stages_complete,
    )
