"""Pipeline orchestrator: runs all stages in sequence."""

from __future__ import annotations

import asyncio
import functools
import json
import logging
import re
import shutil
from collections.abc import Callable, Iterable, Mapping, Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any

from rich.console import Console
from rich.markup import escape as rich_escape

# tqdm / huggingface_hub progress-bar suppression lives in
# `bristlenose/__init__.py` (must be set before any HF import, including
# the doctor preflight that runs before pipeline.py is reached).
from bristlenose import __version__, shoal_feed
from bristlenose.config import BristlenoseSettings, reported_model
from bristlenose.events import (
    Cause,
    CauseCategoryEnum,
    PipelineAbandonedError,
    PipelineSummary,
    ReflowScopeEnum,
    RunWarning,
    StageFailure,
    StageOutcome,
)
from bristlenose.hashing import hash_bytes, hash_file_metadata, verify_file_hash
from bristlenose.llm import telemetry as _llm_telemetry
from bristlenose.manifest import (
    STAGE_CLUSTER_AND_GROUP,
    STAGE_DISCUSSION,
    STAGE_EXTRACT_AUDIO,
    STAGE_IDENTIFY_SPEAKERS,
    STAGE_INGEST,
    STAGE_MERGE_TRANSCRIPT,
    STAGE_PII_REMOVAL,
    STAGE_QUOTE_EXTRACTION,
    STAGE_TOPIC_SEGMENTATION,
    PipelineManifest,
    SessionRecord,
    StageStatus,
    carry_forward_sessions,
    create_manifest,
    fresh_session_ids,
    get_completed_session_ids,
    held_resume_vouches,
    hold_for_resume,
    mark_session_complete,
    mark_session_failed,
    mark_stage_complete,
    mark_stage_running,
    quotes_left_out_by_session,
    release_resume,
    resume_manifest,
    session_ids_still_to_analyse,
    set_aside_unreadable,
    write_manifest,
)
from bristlenose.manifest import STAGE_RENDER as _M_STAGE_RENDER
from bristlenose.manifest import STAGE_TRANSCRIBE as _M_STAGE_TRANSCRIBE
from bristlenose.models import (
    ExtractedQuote,
    FileType,
    FullTranscript,
    InputFile,
    InputSession,
    PiiCleanTranscript,
    PipelineResult,
    ScreenCluster,
    SessionTopicMap,
    SpeakerRole,
    ThemeGroup,
    TranscriptSegment,
)
from bristlenose.refusals import UnusableReason, cloud_fetch_failure
from bristlenose.refusals import stage_failure as refusal_stage_failure
from bristlenose.session_registry import SessionRegistry
from bristlenose.ui_kinds import MessageKind, cli_prefix
from bristlenose.utils.fs import cloud_fetch_budget, is_os_metadata
from bristlenose.utils.text import count_noun

if TYPE_CHECKING:  # annotation only — s01 stays a lazy import
    from collections.abc import AsyncIterator, Awaitable

    from bristlenose.discussion.models import DiscussionRecord
    from bristlenose.llm.client import LLMClient
    from bristlenose.readable_chain import ReadableChain
    from bristlenose.stages.s01_ingest import SkippedFile
    from bristlenose.stages.s05_transcribe import (
        ProgressCallback,
        SegmentCallback,
        SessionTranscription,
    )
    from bristlenose.stages.s05b_identify_speakers import SpeakerInfo
    from bristlenose.timing import PipelineEvent, TimingEstimator

    #: ``(session_id, segments or None)`` — one session's transcript, handed on.
    SessionCallback = Callable[[str, list[TranscriptSegment] | None], Awaitable[None]]

logger = logging.getLogger(__name__)
console = Console(width=min(80, Console().width))

#: The ``# Language: ja (detected)`` / ``(set)`` line stage 6 writes.
_LANGUAGE_LINE_RE = re.compile(r"^#\s*Language:\s*(\S+)\s*\((detected|set)\)", re.MULTILINE)



def _dominant_cause(
    failures: list[StageFailure],
    *,
    default_category: CauseCategoryEnum,
    message: str,
) -> Cause:
    """Pick the dominant Cause from a list of StageFailures.

    Strategy: most common category wins. If tied, prefer non-retryable —
    those are the ones the user actually needs to act on. Specific
    precedence within non-retryable, in descending action-priority:
    AUTH > MODEL_UNAVAILABLE > MISSING_BINARY > MISSING_DEP > MISSING_INPUT > DISK. Within
    retryable, just pick the first encountered. Falls back to a synthetic
    Cause built from ``default_category`` + ``message`` when ``failures``
    is empty (shouldn't happen on the abandon path, but defensive).
    """
    from collections import Counter

    if not failures:
        return Cause(category=default_category, message=message)

    # Pull the underlying Cause out of each StageFailure. An unknown cause
    # never outvotes a known one: after three consecutive failures the rest of
    # a stage's sessions are recorded as skipped (UNKNOWN), and on a project of
    # eight or more they outnumbered the failures that said why, so an
    # out-of-credit, bad-key or busy-host banner read "unknown" (decided
    # 23 Oct 2026, review round 2, finding 46).
    causes = [f.cause for f in failures]
    known = [c for c in causes if c.category != CauseCategoryEnum.UNKNOWN]
    if known:
        causes = known
    counter = Counter(c.category for c in causes)
    top_count = counter.most_common(1)[0][1]
    contenders = [cat for cat, n in counter.items() if n == top_count]

    if len(contenders) == 1:
        chosen_cat = contenders[0]
    else:
        # Tie — prefer non-retryable in priority order.
        priority = [
            CauseCategoryEnum.AUTH,
            # Non-retryable like AUTH: every call refuses the same model (R102).
            CauseCategoryEnum.MODEL_UNAVAILABLE,
            CauseCategoryEnum.MISSING_BINARY,
            CauseCategoryEnum.MISSING_DEP,
            CauseCategoryEnum.MISSING_INPUT,
            CauseCategoryEnum.DISK,
        ]
        chosen_cat = next(
            (p for p in priority if p in contenders),
            contenders[0],
        )

    # Use the first cause matching the chosen category, but stamp the
    # abandon-level message so the terminus event reads cleanly.
    chosen = next(c for c in causes if c.category == chosen_cat)
    return chosen.model_copy(update={"message": message})


# ---------------------------------------------------------------------------
# CLI output helpers
# ---------------------------------------------------------------------------


def _format_duration(seconds: float) -> str:
    """CLI stage timing: '0.1s', '3m 41s', '1h 01m 01s'.

    Sub-second precision matters here (a cached stage takes 0.1s), so this is
    deliberately not ``format_duration_human``. It did overflow minutes past an
    hour (``1103m 00s``) — a long transcription can cross one.
    """
    if seconds >= 3600:
        h, rem = divmod(int(seconds), 3600)
        m, sec = divmod(rem, 60)
        return f"{h}h {m:02d}m {sec:02d}s"
    if seconds >= 60:
        m, sec = divmod(int(seconds), 60)
        return f"{m}m {sec:02d}s"
    return f"{seconds:.1f}s"


def _print_stage(
    message: str,
    kind: MessageKind,
    elapsed: float | None = None,
    *,
    suffix: str = "",
) -> None:
    """Single-source-of-truth CLI step printer.

    Glyph and colour come from :data:`bristlenose.ui_kinds.cli_prefix`. Time
    string trails right-aligned; ``suffix`` (e.g. ``"(cached)"``) replaces
    the time string when ``elapsed`` is ``None``.
    """
    if suffix:
        trailing = f"[dim]{suffix}[/dim]"
    elif elapsed is not None:
        trailing = f"[dim]{_format_duration(elapsed)}[/dim]"
    else:
        trailing = ""
    padding = max(1, 58 - len(message))
    console.print(f" {cli_prefix(kind)} {message}{' ' * padding}{trailing}")


def _has_recording(session: InputSession) -> bool:
    """Whether the session holds an audio or video file Whisper would transcribe."""
    return any(f.file_type in (FileType.AUDIO, FileType.VIDEO) for f in session.files)


def _any_recording(sessions: Sequence[InputSession]) -> bool:
    """Whether any session needs its recording read: else no audio was extracted or transcribed.

    A video beside its own transcript (a Teams or Zoom export) is not decoded and not
    sent to Whisper (``has_existing_transcript``), so it does not count.
    """
    return any(_has_recording(s) and not s.has_existing_transcript for s in sessions)


def _transcribed_verb(sessions: Sequence[InputSession]) -> str:
    """"Transcribed" for a folder with recordings, "Read" for transcripts alone (BR-25).

    A folder of subtitle or Teams transcripts goes through the same stage, which only
    parses them; "Transcribed 3 sessions" claimed Whisper had run.
    """
    return "Transcribed" if _any_recording(sessions) else "Read"


def _refused_recording_sids(
    sessions: list[InputSession],
    session_segments: Mapping[str, Sequence[object]],
    failed_sids: set[str],
) -> set[str]:
    """Sessions whose every recording stage 2 set aside as unusable (empty, unreadable,
    soundless, a timed-out extraction). They are stated once, with their own reason, on
    the ingest bucket; they never reached Whisper, so the transcripts bucket must neither
    count them as attempts nor call them silent: "nothing was said in this recording"
    about a file that was never heard. A recording that is merely a duplicate beside a
    used one does not make its session refused, and neither does a transcript file that
    gave the session words (or a transcription that failed for its own reason)."""
    from bristlenose.stages.s01_ingest import ZOOM_PARTICIPANT_TRACK

    # A Zoom participant track left alone was never heard either.
    reasons = {r.value for r in UnusableReason} | {ZOOM_PARTICIPANT_TRACK}
    out: set[str] = set()
    for s in sessions:
        recordings = [f for f in s.files if f.file_type in (FileType.AUDIO, FileType.VIDEO)]
        if (
            recordings
            and all(f.error in reasons for f in recordings)
            and not session_segments.get(s.session_id)
            and s.session_id not in failed_sids
        ):
            out.add(s.session_id)
    return out


#: What a run that found files and refused every one says, after naming them.
#: The Mac's missing-input line in the same words (RE#20, decisions #81, #34).
NOTHING_ANALYSABLE = "No analysable interviews found."


def _nothing_found_line(refused: Sequence[object], empty_line: str) -> str:
    """*empty_line* for a folder with nothing in it; else :data:`NOTHING_ANALYSABLE`.

    "No supported files found." straight after naming the files it refused read
    as a contradiction (decision #81).
    """
    return NOTHING_ANALYSABLE if refused else empty_line


def _print_refusals(failed: list[StageFailure]) -> None:
    """Name every file that isn't in the report, and why.

    **WARNING, not SKIPPED.** A refused format and a damaged upload have
    different causes and the same consequence — a participant missing from the
    findings — so they read at the same weight. Dimming one of them to
    "skipped" grey would rank a policy decision as less important than a defect,
    when to the researcher chasing a missing interview they are the same event.

    Every entry is listed rather than counted. A count tells a researcher that
    something is missing; only the name tells them *which participant*, which is
    the whole difference between a number and an action. The desktop popover
    truncates at ten plus an overflow row — this is where the full list lives.

    Filenames go through `escape()`: Rich eats `[...]` as style markup, so a
    file named `p07 [pilot].mp4` would otherwise print as `p07 .mp4` with no
    error anywhere.
    """
    from rich.markup import escape

    console.print()
    console.print(
        f"   {cli_prefix(MessageKind.WARNING)} "
        f"[dim yellow]{count_noun(len(failed), 'file')} not analysed[/dim yellow]"
    )
    for entry in failed:
        name = escape(entry.source_file or "(unnamed)")
        console.print(f"     [dim yellow]{name} — {entry.cause.message}[/dim yellow]")


def _print_step(message: str, elapsed: float) -> None:
    """Completed pipeline step (SUCCESS)."""
    _print_stage(message, MessageKind.SUCCESS, elapsed)


def _print_error_step(message: str, elapsed: float) -> None:
    """Failed pipeline step (ERROR)."""
    _print_stage(message, MessageKind.ERROR, elapsed)


def _print_warn_step(message: str, elapsed: float) -> None:
    """Partially-succeeded pipeline step (WARNING)."""
    _print_stage(message, MessageKind.WARNING, elapsed)


def _print_cached_step(message: str) -> None:
    """Cached pipeline step — SUCCESS with ``(cached)`` suffix."""
    _print_stage(message, MessageKind.SUCCESS, suffix="(cached)")


def _discussion_line(record: DiscussionRecord, *, retry: bool) -> tuple[str, MessageKind]:
    """The Discussion stage's CLI line: what it built, and what fell short."""
    unread = sum(s.state == "failed" for s in record.sessions)
    if record.status == "failed":
        if record.sessions and all(s.state == "no_moderator" for s in record.sessions):
            # An unmoderated study (solo think-aloud, diary): nothing to build,
            # nothing wrong, and re-running cannot change it.
            return "Discussion lens skipped — no session has a moderator", MessageKind.SKIPPED
        why = "no session could be read" if unread else "no session had a clear moderator"
        tail = " · retried next run" if retry else ""
        return f"Discussion lens not built — {why}{tail}", MessageKind.WARNING
    n_asked = sum(t.kind in ("planned", "adlib", "new") for t in record.turns)
    line = f"Placed quotes under {count_noun(n_asked, 'question')} asked"
    short: list[str] = []
    if record.guide_problem:
        short.append("guide not read")
    unclear = sum(s.state in ("no_moderator", "moderator_unreliable") for s in record.sessions)
    if unread:
        short.append(f"{count_noun(unread, 'session')} not read")
    if unclear:
        short.append(f"{count_noun(unclear, 'session')} without a clear moderator")
    if retry:
        short.append("retried next run")
    if record.status == "complete" and not short:
        return line, MessageKind.SUCCESS
    return " · ".join([line, *short]), MessageKind.WARNING


# Sentinel for missing upstream hash — won't match any real SHA-256 digest,
# so downstream stages always re-run when their upstream didn't produce output.
_MISSING_HASH = "MISSING"


def _is_stage_cached(manifest: PipelineManifest | None, stage: str) -> bool:
    """Return True if *stage* is marked complete in an existing manifest."""
    if manifest is None:
        return False
    record = manifest.stages.get(stage)
    return record is not None and record.status == StageStatus.COMPLETE


def _inputs_changed(
    stored: dict[str, str] | None,
    current: dict[str, str] | None,
) -> bool:
    """Did a stage's watched inputs change since the record was written?

    Compared key by key. A key the stored record never recorded is a
    **newly watched input**, not a change: the record is compared on what it
    knew, stamped with the full current set on the hit, and strict from the
    next run. Strict comparison here would have re-extracted every existing
    project's quotes once when the quote stage began watching the
    transcripts (1 Oct 2026) — paid LLM calls and a reshuffled report nobody
    asked for, on a record that is no worse than it was the day before. A
    key the record watched and the current run no longer does IS a change:
    the contract moved under it.

    Either side ``None`` means a legacy manifest with no inputs recorded at
    all, which passes as before (backward compat).
    """
    if stored is None or current is None:
        return False
    if any(key not in current for key in stored):
        return True
    return any(stored[key] != value for key, value in current.items() if key in stored)


def _demote_stage(manifest: PipelineManifest, stage: str) -> None:
    """Take *stage* off the full-cache path but keep its per-session records.

    An input change used to POP the record, so the per-session resume that
    followed saw no completed sessions and recomputed every one — adding a
    single recording re-Whispered the whole project. Demoting to PARTIAL
    keeps ``get_completed_session_ids`` working; ``fresh_session_ids`` then
    decides session by session from the fingerprints.
    """
    record = manifest.stages.get(stage)
    if record is not None:
        record.status = StageStatus.PARTIAL


def _likely_cached_stages(
    prev: PipelineManifest | None,
    session_ids: set[str],
    *,
    guide_sha: str,
    pii_enabled: bool,
    discussion_enabled: bool,
) -> set[str]:
    """Timing stages the previous run finished for every current session.

    For the opening estimate only (``TimingEstimator.initial_estimate``): a
    resumed run used to open on the whole pipeline's time ("~15 min" for a
    one-minute discussion pass on 4 Oct 2026) and correct itself a few seconds
    later. Read in pipeline order and stopped at the first stage that will run,
    since everything after it runs too. A guide changed since the discussion was
    built breaks the chain there. Render is never left out. A guess, and a
    cautious one: stage entries make the figure exact once they arrive.
    """
    from bristlenose import manifest as m
    from bristlenose import timing as t

    if prev is None:
        return set()
    chain = [
        (t.STAGE_TRANSCRIBE, m.STAGE_TRANSCRIBE, True),
        (t.STAGE_SPEAKERS, m.STAGE_IDENTIFY_SPEAKERS, True),
        (t.STAGE_PII, m.STAGE_PII_REMOVAL, True),
        (t.STAGE_TOPICS, m.STAGE_TOPIC_SEGMENTATION, True),
        (t.STAGE_QUOTES, m.STAGE_QUOTE_EXTRACTION, True),
        (t.STAGE_CLUSTER, m.STAGE_CLUSTER_AND_GROUP, False),
        (t.STAGE_DISCUSSION, m.STAGE_DISCUSSION, False),
    ]
    cached: set[str] = set()
    for timing_stage, manifest_stage, per_session in chain:
        if (timing_stage == t.STAGE_PII and not pii_enabled) or (
                timing_stage == t.STAGE_DISCUSSION and not discussion_enabled):
            continue  # will not run either way: neither cached nor a break
        if timing_stage == t.STAGE_PII:
            continue  # no cache: it always runs when on, so it is counted — but
            # its output is deterministic, so the stages after it may still be cached
        rec = prev.stages.get(manifest_stage)
        if rec is None or rec.status != m.StageStatus.COMPLETE:
            break
        if per_session and rec.sessions is not None and not all(
                (s := rec.sessions.get(sid)) is not None and s.status == m.StageStatus.COMPLETE
                for sid in session_ids):
            break
        if timing_stage == t.STAGE_DISCUSSION and (rec.input_hashes or {}).get("guide") != guide_sha:
            break
        cached.add(timing_stage)
    return cached


def _is_stage_verified(
    manifest: PipelineManifest | None,
    stage: str,
    output_paths: list[Path],
    current_input_hashes: dict[str, str] | None = None,
) -> bool:
    """Return True if *stage* is complete AND all output files pass hash check.

    Combines the old ``_is_stage_cached`` status check with Phase 2b
    integrity verification: every file in *output_paths* must exist on
    disk and its SHA-256 must match the hash stored in the manifest.

    Phase 2c adds input change detection: if *current_input_hashes* is
    provided and differs from the stored ``input_hashes`` (per
    ``_inputs_changed``), the stage is stale even though its output file is
    intact — it is demoted, keeping its per-session records for the
    fingerprint-aware resume that follows.

    Old manifests with ``content_hash=None`` or ``input_hashes=None``
    pass unconditionally (backward compat).

    On a CONTENT hash mismatch the stage is removed from *manifest*: nothing
    in a corrupt file can be trusted, per-session records included, so
    ``get_completed_session_ids`` must not load from it.
    """
    if not _is_stage_cached(manifest, stage):
        return False
    record = manifest.stages[stage]  # type: ignore[union-attr]

    # Phase 2c: input change detection — before the files, so a missing
    # output cannot hide a changed input behind a plain False.
    if _inputs_changed(record.input_hashes, current_input_hashes):
        # The log only: the per-session check that follows reports what
        # actually re-runs. A terminal line here claimed a whole-stage re-run
        # that a fingerprint-aware resume mostly skips (decision #118).
        logger.info("Stage %s inputs changed — checking each session", stage)
        _demote_stage(manifest, stage)  # type: ignore[arg-type]
        return False

    for p in output_paths:
        if not p.exists():
            return False

    expected = record.content_hash
    if expected is None:
        return True
    # Multi-file stages (cluster+group) store a combined hash
    mismatch = False
    if len(output_paths) == 1:
        if not verify_file_hash(output_paths[0], expected):
            _print_hash_mismatch(stage, output_paths[0])
            mismatch = True
    else:
        combined = b"".join(p.read_bytes() for p in output_paths)
        if hash_bytes(combined) != expected:
            _print_hash_mismatch(stage, output_paths[0])
            mismatch = True
    if mismatch:
        # Invalidate so per-session resume won't load corrupt data
        manifest.stages.pop(stage, None)  # type: ignore[union-attr]
        return False
    return True


def _is_speaker_stage_verified(
    manifest: PipelineManifest | None,
    stage: str,
    session_files: dict[str, Path],
    current_input_hashes: dict[str, str] | None = None,
) -> bool:
    """Return True if speaker-id stage is complete and per-session hashes match.

    Speaker identification stores per-session content hashes on
    ``SessionRecord.content_hash``.  Each session file is verified
    independently.

    Inputs are checked BEFORE the files exist-loop: with the loop first, a
    missing per-session file returned False before the input check ran, so
    the stage stayed COMPLETE while its inputs had changed, and the
    per-session path then trusted every record it held. An input change
    demotes the stage (keeping its records for the fingerprint-aware resume);
    a content-hash mismatch removes it, so nothing is loaded from a corrupt
    file.
    """
    if not _is_stage_cached(manifest, stage):
        return False
    record = manifest.stages[stage]  # type: ignore[union-attr]

    # Phase 2c: input change detection
    if _inputs_changed(record.input_hashes, current_input_hashes):
        # The log only: the per-session check that follows reports what
        # actually re-runs. A terminal line here claimed a whole-stage re-run
        # that a fingerprint-aware resume mostly skips (decision #118).
        logger.info("Stage %s inputs changed — checking each session", stage)
        _demote_stage(manifest, stage)  # type: ignore[arg-type]
        return False

    for path in session_files.values():
        if not path.exists():
            return False

    if record.sessions is None:
        return True
    for sid, path in session_files.items():
        sess_rec = record.sessions.get(sid)
        if sess_rec is None:
            continue
        if not verify_file_hash(path, sess_rec.content_hash):
            _print_hash_mismatch(stage, path)
            manifest.stages.pop(stage, None)  # type: ignore[union-attr]
            return False
    return True


def _print_hash_mismatch(stage: str, path: Path) -> None:
    """Log a warning when a cached file fails hash verification."""
    _print_warn(f"{stage}: {path.name} changed on disk — re-running stage")


# ---------------------------------------------------------------------------
# Per-session input fingerprints (0a, docs/design-cloud-import-transcripts.md)
# ---------------------------------------------------------------------------
#
# The stage-level ``input_hashes`` say whether ANYTHING changed; these say
# WHICH session changed, so the per-session resume can keep the others.
# Read dynamically rather than bound at import, so a test can bump a version
# between two runs of the same process.


def _transcript_parser_version() -> str:
    from bristlenose.stages import s03_parse_subtitles, s04_parse_docx

    return (
        f"s03={s03_parse_subtitles.SUBTITLE_PARSER_VERSION};"
        f"s04={s04_parse_docx.DOCX_PARSER_VERSION}"
    )


def _session_input_fingerprint(
    session: InputSession, input_dir: Path | None,
    last_known: Callable[[Path], str | None] | None = None,
) -> str:
    """What transcription of *session* depends on: its files' content
    (``utils.fingerprint``) and, when any of them is a transcript file, the
    parser that reads it. Renaming, moving or copying a recording leaves it;
    re-exporting or trimming one moves it (docs/design-project-identity.md §5).
    A Whisper-only session's fingerprint does not move on a parser bump.

    A file with no bytes on disk (a cloud placeholder) takes the fingerprint
    last seen at its place (``last_known``, the session registry's hints), so an
    evicted recording is neither downloaded nor transcribed again. Only when
    that is unknown too does this fall back to the file-metadata form,
    ``_session_metadata_fingerprint``, which is also what
    a manifest written between 12 and 15 Oct 2026 carries. ``input_dir=None`` is
    the absolute-path metadata form manifests carried before 12 Oct 2026. Both
    older forms are accepted once (``fresh_session_ids(accept=…)``) and the
    record rewritten, so no project re-pays Whisper on upgrade.
    """
    if input_dir is None:
        return _session_metadata_fingerprint(session, None)
    fps = [fp for _f, fp in _file_fingerprints(session, last_known)]
    if not fps or any(fp is None for fp in fps):
        return _session_metadata_fingerprint(session, input_dir)
    return _content_fingerprint_of(
        [fp for fp in fps if fp is not None], session.has_existing_transcript,
    )


def _file_fingerprints(
    session: InputSession, last_known: Callable[[Path], str | None] | None = None,
) -> list[tuple[InputFile, str | None]]:
    """Each file transcription reads, with its content fingerprint — or the
    one last seen at its place, for a file whose bytes are not on disk."""
    from bristlenose.utils.fingerprint import content_fingerprint

    return [
        (f, content_fingerprint(f.path) or (last_known(f.path) if last_known else None))
        for f in _transcribed_files(session)
    ]


def _content_fingerprint_of(fps: Sequence[str], has_transcript: bool) -> str:
    """The content form of a session's transcription fingerprint, from its
    files' fingerprints: the one spelling, shared by the record a run writes
    and the search that reads it back (``_set_aside_late_files``)."""
    parts = "content=" + "|".join(sorted(fps))
    if has_transcript:
        parts += f"|parser={_transcript_parser_version()}"
    return hash_bytes(parts.encode("utf-8"))


_MEDIA_TYPES = frozenset({FileType.AUDIO, FileType.VIDEO})
_TRANSCRIPT_TYPES = frozenset({FileType.SUBTITLE_SRT, FileType.SUBTITLE_VTT, FileType.DOCX})

#: How many subsets of one session's files ``_set_aside_late_files`` tries
#: before it gives up and reads them all, as a run did before the freeze.
_LATE_FILE_SEARCH_BOUND = 4096


def _set_aside_late_files(
    sessions: list[InputSession],
    prev_manifest: PipelineManifest | None,
    input_dir: Path,
    registry: SessionRegistry,
    *,
    fresh_start: bool = False,
) -> list[InputSession]:
    """Set aside each file that joined a session after it was analysed.

    Decision #129 (owner, 23 Oct 2026): for v1 an analysed session keeps
    exactly the files it was analysed from. A ``.vtt`` dropped beside an
    analysed recording, or a track added to an analysed Zoom folder, used to
    change the session under the researcher's feet: the transcript was
    replaced, the session and the study-wide clustering paid for again, its
    speakers renumbered (the registry keys codes by label) and every curated
    quote doubled by an uncurated twin; a recording re-ran Whisper. Such a
    file is now set aside like a duplicate copy (``ADDED_AFTER_ANALYSIS``):
    never read, out of the transcription fingerprint, and named on the run's
    summary. A fresh start has no previous manifest, so it reads everything.

    **Analysed** is the previous run's per-session records: quote extraction
    COMPLETE (what RE#13 counts as an analysed session) and transcription
    COMPLETE with a fingerprint. Never a stage-level status, never a path. A
    session only ever transcribed (``transcribe`` writes no manifest) or whose
    quotes failed is not analysed, and reads a file added to it.

    **Which files it was analysed from** is read back from that fingerprint,
    which hashes the content of exactly those files: the session's files whose
    subset hashes to it, largest subset first. A match is exact, not a guess.
    No match — a file edited (#58), one removed, a parser bump, a manifest
    written before content keys — reads every file, as before.

    One join is left alone: a recording arriving for a session analysed from
    transcript files only. Its transcript is still read from those files, so
    nothing it was analysed from changes, and the session gains playback — a
    path the registry and the importer were built for (judgement call, RE#129,
    pending the owner).

    ``fresh_start`` (``--clean``) never freezes, whatever became of the stash:
    a stash that failed leaves the previous manifest in place, and the man page
    promises that ``--clean`` reads every file.

    **Returns the sessions whose files it could not attribute**: analysed (or,
    with no per-session quote records, known to an analysed study), holding
    more than one file, so one of them may have joined late, and with no
    fingerprint that says which. Nothing is set aside in them. Whether they
    are then read again is the transcription cache's call, not this
    function's; the caller says so where that call is made
    (``_say_read_unconfirmed``), so a session the cache serves is not named.
    """
    from bristlenose.stages.s01_ingest import ZOOM_PARTICIPANT_TRACK, is_zoom_participant_track

    if prev_manifest is None or fresh_start:
        return []
    analysed = (
        get_completed_session_ids(prev_manifest, STAGE_QUOTE_EXTRACTION)
        & get_completed_session_ids(prev_manifest, _M_STAGE_TRANSCRIBE)
    )
    tx_stage = prev_manifest.stages.get(_M_STAGE_TRANSCRIBE)
    records = (tx_stage.sessions if tx_stage is not None else None) or {}
    if not analysed:
        # No per-session quote records (a manifest from before 1 Oct 2026, or a
        # full-cache run before then): nothing says which sessions were
        # analysed, so nothing is set aside.
        quote_stage = prev_manifest.stages.get(STAGE_QUOTE_EXTRACTION)
        if quote_stage is None or quote_stage.status != StageStatus.COMPLETE:
            return []
        return [
            s for s in sessions
            if _may_hold_a_late_file(s, records.get(s.session_id), not records)
        ]
    unconfirmed: list[InputSession] = []
    for session in sessions:
        record = records.get(session.session_id)
        if session.session_id not in analysed or record is None:
            continue
        if not record.input_hash:
            # A record that names no files: nothing to read back.
            if len(_transcribed_files(session)) > 1:
                unconfirmed.append(session)
            continue
        pairs = _file_fingerprints(
            session, lambda f: registry.last_known_fingerprint(f, input_dir),
        )
        known: list[tuple[InputFile, str | None]] = [(f, fp) for f, fp in pairs if fp is not None]
        # A cloud placeholder with no fingerprint on record: if the files that
        # can be fingerprinted are the analysed set without it, it joined later.
        unknown = [f for f, fp in pairs if fp is None]
        if not known:
            continue

        def matches(
            kept: Sequence[tuple[InputFile, str | None]], recorded: str = record.input_hash,
        ) -> bool:
            return _content_fingerprint_of(
                [fp for _f, fp in kept if fp is not None],
                any(f.file_type in _TRANSCRIPT_TYPES for f, _fp in kept),
            ) == recorded

        if matches(known):
            if not unknown:
                continue  # unchanged
            late: list[InputFile] | None = []
        else:
            late = _late_files(known, matches)
        if late is None:
            # Not silent: on this path a file added beside an edit (or to a
            # session recorded before content keys) is read, as before #129.
            # A record in an older spelling that still vouches for every file
            # (12–15 Oct 2026) is no change: the cache serves the session.
            if _record_vouches(session, record.input_hash, input_dir, registry):
                continue
            logger.warning(
                "%s has changed since it was analysed, not only by files added to it, "
                "so every file it holds is read", session.session_id,
            )
            if len(pairs) > 1:
                unconfirmed.append(session)
            continue
        late = late + unknown
        kept_media = any(
            f.file_type in _MEDIA_TYPES for f, _fp in known if f not in late
        )
        set_aside = 0
        for f in late:
            if f.file_type in _MEDIA_TYPES and not kept_media:
                logger.info(
                    "%s: %s joins a session analysed from its transcript; the "
                    "transcript is still read from %s",
                    session.session_id, f.path.name,
                    ", ".join(g.path.name for g, _fp in known if g not in late),
                )
                continue
            set_aside += 1
            if is_zoom_participant_track(f, session.files):
                # Never transcribed beside the meeting's recording, late or not,
                # so it is left alone quietly, not stated as late (16 Nov 2026).
                f.error = ZOOM_PARTICIPANT_TRACK
                logger.info(
                    "%s: %s is a Zoom participant track, left alone",
                    session.session_id, f.path.name,
                )
                continue
            f.error = UnusableReason.ADDED_AFTER_ANALYSIS.value
            f.error_stage = "s01_ingest"
            logger.warning(
                "%s: %s was added after the session was analysed — set aside",
                session.session_id, f.path.name,
            )
        if not set_aside:
            continue  # only a recording joined a transcript-only session
        kept = _transcribed_files(session)
        session.has_existing_transcript = any(f.file_type in _TRANSCRIPT_TYPES for f in kept)
        # What the session's files say about it comes from the files it keeps:
        # the first file names its transcript's source (s06), and its start is
        # theirs, not a late file's container clock.
        session.files.sort(key=lambda f: f.error is not None)
        from bristlenose.utils.session_start import resolve_session_start

        start = resolve_session_start(kept)
        session.session_date = start.instant
        session.session_start_source = start.source.value
    return unconfirmed


def _record_vouches(
    session: InputSession, recorded: str, input_dir: Path, registry: SessionRegistry,
) -> bool:
    """Whether a transcription record still vouches for every file *session*
    holds, in any spelling ``fresh_session_ids`` accepts: then the cache serves
    the session and nothing in it is read again."""
    current = _session_input_fingerprint(
        session, input_dir, lambda f: registry.last_known_fingerprint(f, input_dir),
    )
    return recorded in {
        current,
        _session_metadata_fingerprint(session, input_dir),
        _session_metadata_fingerprint(session, None),
    }


def _may_hold_a_late_file(
    session: InputSession, record: SessionRecord | None, no_session_records: bool,
) -> bool:
    """For a manifest with no per-session quote records: whether *session* was
    in the analysed study and could hold a file that joined it later.

    It holds more than one file, and the previous run transcribed it: a COMPLETE
    record of its own, or, when the manifest kept none for any session (a
    full-cache run before 1 Oct 2026), nothing to tell it from a new one. A
    session missing from a manifest that has records is new.
    """
    if len(_transcribed_files(session)) < 2:
        return False
    if record is not None:
        return record.status == StageStatus.COMPLETE
    return no_session_records


#: What the CLI says of a session whose files could not be attributed and that
#: is read again (#129's fallback). Terminal chrome, English by design.
READ_UNCONFIRMED = (
    "Couldn't tell which files this session was analysed from — every file in it "
    "was read."
)


def _say_read_unconfirmed(
    unconfirmed: Sequence[InputSession], read_again: set[str],
) -> None:
    """Name each session ``_set_aside_late_files`` could not attribute that the
    transcription cache is about to read again, so a file added to it is not
    read in silence. Its own warning line, never under "N files not analysed"
    and never on the run summary as a failure: nothing was left out.

    Called where the cache decides (``run``, ``transcribe``), so a session it
    serves whole is not named.
    """
    from rich.markup import escape

    for s in unconfirmed:
        if s.session_id not in read_again or not s.files:
            continue
        logger.warning(
            "%s: couldn't tell which files it was analysed from, so every file it "
            "holds is read again", s.session_id,
        )
        console.print(
            f"   {cli_prefix(MessageKind.WARNING)} "
            f"[dim yellow]{escape(s.files[0].path.name)} — {READ_UNCONFIRMED}[/dim yellow]"
        )


def _late_files(
    known: list[tuple[InputFile, str | None]],
    matches: Callable[[Sequence[tuple[InputFile, str | None]]], bool],
) -> list[InputFile] | None:
    """The fewest files whose removal leaves a set that ``matches``, or None.

    Tried by how many are dropped, one first, and among equals the files
    listed last first, so which of two byte-identical files is set aside is
    decided, not left to chance. Gives up after ``_LATE_FILE_SEARCH_BOUND``
    subsets.
    """
    from itertools import combinations

    tried = 0
    order = list(reversed(range(len(known))))
    for n_dropped in range(1, len(known)):
        for dropped in combinations(order, n_dropped):
            tried += 1
            if tried > _LATE_FILE_SEARCH_BOUND:
                logger.warning(
                    "%d files in one session: too many to tell which were added after "
                    "it was analysed", len(known),
                )
                return None
            drop = set(dropped)
            kept = [pair for i, pair in enumerate(known) if i not in drop]
            if matches(kept):
                return [known[i][0] for i in sorted(drop)]
    return None


def _session_metadata_fingerprint(session: InputSession, input_dir: Path | None) -> str:
    """The file-metadata form: path inside the project folder (or absolute,
    with ``input_dir=None``), size and mtime, plus the parser for transcript
    files. The transcription key from 12 to 15 Oct 2026, and the fallback for
    a session whose bytes are not on disk."""
    parts = hash_file_metadata(
        [f.path for f in _transcribed_files(session)], relative_to=input_dir,
    )
    if session.has_existing_transcript:
        parts += f"|parser={_transcript_parser_version()}"
    return hash_bytes(parts.encode("utf-8"))


def _transcribed_files(session: InputSession) -> list[InputFile]:
    """The files transcription reads: not one set aside at ingest. A copy of
    the recording folded into the session (``fold_duplicate_recording``) is
    not an input, so a copy added or removed beside an analysed interview
    does not send it through Whisper again, and the run's totals (files by
    type, hours of audio, the time estimate) count the interview once. Before
    stage 2 nothing else sets ``error``."""
    return [f for f in session.files if f.error is None]


def _cloud_fetch_failures(
    sessions: list[InputSession], *, stage: str,
) -> list[StageFailure]:
    """One ``CLOUD_FETCH`` failure per recording stage 2 could not read in time.

    Stage 2 writes the ``cloud_fetch`` token on the ``InputFile`` when a cloud
    placeholder's bytes outlast the read bound, and leaves the session without
    audio. Folded into the transcript outcome, the session is recorded FAILED in
    the manifest (so the next run reads it again), kept out of the silent
    sessions (it is not "no speech"), and counted by the abandon check. The
    message is the constant, never the provider or the file
    (docs/design-cloud-files.md, pattern B).
    """
    return [
        cloud_fetch_failure(
            source_file=f.path.name, stage=stage, session_id=s.session_id,
        )
        for s in sessions
        for f in s.files
        if f.error == CauseCategoryEnum.CLOUD_FETCH.value
    ]


def _with_cloud_fetch_failures(
    outcome: StageOutcome, sessions: list[InputSession],
) -> StageOutcome:
    """*outcome* with ``_cloud_fetch_failures(sessions)`` folded in, each one an
    attempt that failed."""
    extra = _cloud_fetch_failures(sessions, stage="s02_extract_audio")
    if not extra:
        return outcome
    return outcome.model_copy(update={
        "attempted": outcome.attempted + len(extra),
        "failed": [*outcome.failed, *extra],
    })


def _transcription_fingerprints(
    sessions: list[InputSession], input_dir: Path, registry: SessionRegistry,
) -> tuple[dict[str, str], list[dict[str, str]]]:
    """Per session, what its transcription was computed from, and the older
    spellings of the same thing a manifest may still carry.

    The current form is keyed by content (``_session_input_fingerprint``); the
    legacy forms are the relative-path metadata form (12–15 Oct 2026) and the
    absolute-path form before it, for ``fresh_session_ids(accept=…)``. Shared
    by ``run`` and ``transcribe`` so the two agree on what is unchanged.
    """
    current = {
        s.session_id: _session_input_fingerprint(
            s, input_dir, lambda f: registry.last_known_fingerprint(f, input_dir),
        )
        for s in sessions
    }
    legacy = [
        {s.session_id: _session_metadata_fingerprint(s, input_dir) for s in sessions},
        {s.session_id: _session_metadata_fingerprint(s, None) for s in sessions},
    ]
    return current, legacy


def _json_dumps_sorted(obj: object) -> str:
    """Canonical JSON for fingerprinting: sorted keys, no whitespace."""
    import json as _json

    return _json.dumps(obj, sort_keys=True, separators=(",", ":"))


def _segments_fingerprint(segments: list[TranscriptSegment]) -> str:
    """What speaker identification of a session depends on: its segments."""
    payload = _json_dumps_sorted([seg.model_dump(mode="json") for seg in segments])
    return hash_bytes(payload.encode("utf-8"))


def _assign_session_codes(
    sessions: list[InputSession],
    session_segments: dict[str, list[TranscriptSegment]],
    registry: SessionRegistry,
    dropped_pins: list[str] | None = None,
    *,
    placeholders: bool = True,
) -> dict[str, dict[str, str]]:
    """Give every speaker its code, and every session its primary participant.

    The registry keeps numbering stable across runs: a known speaker keeps
    their code, and a new participant is numbered after every code ever
    handed out. Returns each session's label → code map.

    ``placeholders=False`` is the readable chain's one-session call
    (``readable_chain.py``): a placeholder number reserved for a session that
    heard no participant must not be taken before a later session's real
    participant is numbered, so only the whole-run call reserves them.
    """
    from bristlenose.stages.s05b_identify_speakers import assign_speaker_codes

    maps: dict[str, dict[str, str]] = {}
    next_pnum = registry.next_participant_number()
    for session in sessions:
        sid = session.session_id
        segments = session_segments.get(sid, [])
        if not segments:
            continue
        dropped = apply_role_pins(sid, segments, registry)
        if dropped_pins is not None:
            dropped_pins.extend(f"{sid} {label}" for label in dropped)
        label_map, next_pnum = assign_speaker_codes(
            next_pnum, segments, known=registry.speakers_for(sid),
        )
        registry.record_speakers(sid, label_map)
        maps[sid] = label_map
        # Update session's participant_id from assigned codes
        p_codes = [c for c in label_map.values() if c.startswith("p")]
        if p_codes:
            session.participant_id = p_codes[0]
            session.participant_number = int(p_codes[0][1:])
    # A session that heard no participant still needs one — but not ingest's
    # provisional p<session number>, which can be anyone's real code. Taken
    # after the loop so a number reserved here cannot be issued above.
    if not placeholders:
        return maps
    for session in sessions:
        sid = session.session_id
        if any(c.startswith("p") for c in maps.get(sid, {}).values()):
            continue
        code = registry.placeholder_participant(sid)
        session.participant_id = code
        session.participant_number = int(code[1:])
    return maps


def _paragraph_starts(
    segments: list[TranscriptSegment], max_gap: float = 2.0,
) -> dict[str, list[float]]:
    """Where each label's paragraphs start, in whole seconds — the evidence a
    role pin carries, because serve reads it from the transcript file.

    Stage 6 merges a label's consecutive segments within *max_gap* into one
    paragraph and the file writes its start rounded down to the second, so the
    raw segments' own fractional starts never match. This mirrors that merge
    (``_merge_same_speaker``) without running it: that function extends the
    first segment's word list in place, and these are the live segments.
    """
    out: dict[str, list[float]] = {}
    prev_label: str | None = None
    prev_end = 0.0
    for seg in sorted(segments, key=lambda s: s.start_time):
        label = seg.speaker_label
        if label is not None and label == prev_label and seg.start_time - prev_end <= max_gap:
            prev_end = max(prev_end, seg.end_time)
            continue
        out.setdefault(label or "Unknown", []).append(float(int(max(0.0, seg.start_time))))
        prev_label, prev_end = label, seg.end_time
    return out


def _may_order_by_start(output_dir: Path) -> bool:
    """Whether ingest may number this project's sessions by their start.

    Yes for a new project, and for one with a session registry (its numbers are
    pinned, so order only places sessions it has not seen). No for a project
    analysed before the registry existed (3 Oct 2026): it has transcripts and
    no ``sessions.json``, and it is numbered by ingest's order on its next run —
    changing that order would carry stars and names between interviews.
    """
    from bristlenose.session_registry import registry_path

    if registry_path(output_dir).exists():
        return True
    return not (output_dir / "transcripts-raw").exists()


def apply_role_pins(
    sid: str, segments: list[TranscriptSegment], registry: SessionRegistry,
) -> list[str]:
    """Give each pinned label the role a person said it has (§J7 R3).

    Before codes are assigned, so a pinned label's code follows its role — a
    participant recoded as the moderator takes a moderator code, and the session
    is analysed with the right speaker as its participant. A pin is honoured only
    while its label still covers the turns it was set on; one whose turns moved
    (speaker identification re-ran and handed the label to another voice) is
    dropped, logged and returned, never applied to whoever holds the label now.
    """
    from bristlenose.models import SpeakerRole
    from bristlenose.session_registry import pin_starts

    pins = registry.pins.get(sid) or {}
    if not pins:
        return []
    starts = _paragraph_starts(segments)
    dropped: list[str] = []
    for label, pin in list(pins.items()):
        mine = [seg for seg in segments if (seg.speaker_label or "Unknown") == label]
        evidence = pin_starts(starts.get(label, []))
        if evidence != pin.starts:
            del pins[label]
            dropped.append(label)
            logger.warning(
                "%s: the role set on %r no longer matches its turns; it was not applied",
                sid, label,
            )
            continue
        role = SpeakerRole(pin.role)
        for seg in mine:
            seg.speaker_role = role
    return dropped


def _passthrough_clean(t: FullTranscript) -> PiiCleanTranscript:
    """A transcript as stages 8 and 9 see it when redaction is off.

    One spelling for the stage 7 pass-through and the readable chain's topics
    and quotes (Phase 3): the fingerprints that decide whether stage 8 may take
    the chain's result are computed over this, so the two must build it alike.
    """
    return PiiCleanTranscript(
        session_id=t.session_id,
        participant_id=t.participant_id,
        source_file=t.source_file,
        session_date=t.session_date,
        duration_seconds=t.duration_seconds,
        segments=t.segments,
    )


def _transcript_fingerprint(transcript: FullTranscript, *extra: str) -> str:
    """What topics (and, with the topic map, quotes) of a session depend on:
    the transcript as the stage sees it — text, roles and codes — plus any
    *extra* inputs the caller names."""
    payload = _json_dumps_sorted(transcript.model_dump(mode="json"))
    return hash_bytes("|".join([payload, *extra]).encode("utf-8"))


def _transcript_file_fingerprint(file_hash: str, *extra: str) -> str:
    """What a session's topics (and quotes) depend on, as ``analyze`` sees it:
    the transcript file it read (``file_hash``, its bytes' hash), plus any
    *extra* inputs the caller names.

    A transcript read back from its ``.txt`` never fingerprints as the run's
    own does — end times, speaker labels and words do not round-trip — so
    ``analyze`` keys its records by the file, and ``run`` accepts a record
    whose key is the file it has just written for that session. An unedited
    transcript keeps what ``analyze`` paid for; a hand-edited one is analysed
    again, since ``run`` analyses the recording's transcript (decision #58).
    """
    return hash_bytes("|".join(["transcript-file", file_hash, *extra]).encode("utf-8"))


def _transcript_file_hashes(transcripts_dir: Path, session_ids: Iterable[str]) -> dict[str, str]:
    """Each session's ``<sid>.txt`` in *transcripts_dir*, by its bytes' hash —
    the files ``analyze`` would read, as ``run`` has just written them."""
    hashes: dict[str, str] = {}
    for sid in session_ids:
        try:
            hashes[sid] = hash_bytes((transcripts_dir / f"{sid}.txt").read_bytes())
        except FileNotFoundError:
            continue  # no file, nothing analyze could have read: no key
    return hashes


def _fingerprints_key(fingerprints: dict[str, str]) -> str:
    """One value for a stage's per-session fingerprints, in session order."""
    return hash_bytes("|".join(f"{sid}={fp}" for sid, fp in sorted(fingerprints.items())).encode())


def _record_analyzed_stage(
    manifest: PipelineManifest,
    stage: str,
    output_dir: Path,
    paths: list[Path],
    *,
    session_ids: Iterable[str] | None = None,
    outcome: StageOutcome | None = None,
    fingerprints: dict[str, str] | None = None,
    input_hashes: dict[str, str],
    provider: str | None = None,
    model: str | None = None,
    partial: bool = False,
    left_out: dict[str, int] | None = None,
) -> None:
    """Record over the run's record what ``analyze`` has just written for
    *stage*, so the next ``run`` does not read it as changed on disk.

    ``partial`` records a stage that kept a fallback for a failed call as
    PARTIAL, so the next ``run`` does it again (``mark_stage_complete``).

    A per-session stage gets one record per session keyed by its transcript
    file (``_transcript_file_fingerprint``), and stage-level inputs the run
    never watches: the run then takes the per-session path and keeps every
    session whose file it writes unchanged, rather than verify the stage
    whole, which would serve the analysis of a hand-edited transcript as the
    recording's (decision #58).
    """
    mark_stage_running(manifest, stage)  # replaces the run's record, sessions too
    if session_ids is not None and outcome is not None:
        _record_session_outcomes(
            manifest, stage, session_ids, outcome,
            provider=provider, model=model, input_hashes=fingerprints, left_out=left_out,
        )
    present = [p.read_bytes() for p in paths if p.exists()]
    mark_stage_complete(
        manifest, stage,
        content_hash=hash_bytes(b"".join(present)) if present else None,
        input_hashes=input_hashes,
        output_path=paths[0] if len(paths) == 1 else None,
        partial=partial,
    )
    write_manifest(manifest, output_dir)


# `.*`, not `.+`: before 2 Dec 2026 a name with no ASCII letter slugged to
# nothing, and its report was `bristlenose--report.html`.
_REPORT_FILE_RE = re.compile(r"^bristlenose-.*-report\.(?:html|md)$")


def _same_file(a: Path, b: Path) -> bool:
    """Is ``a`` the file ``b``? An error other than "not there" says yes:
    a transient stat failure (an SMB share) must keep the fresh report, not
    delete it. A stale file left behind is cheap; a lost report is not."""
    try:
        return a.samefile(b)
    except FileNotFoundError:
        return False
    except OSError:
        return True


def remove_superseded_reports(output_dir: Path, report_path: Path) -> list[Path]:
    """Remove report files written under another project name.

    The report is named after the project, and the project after its folder
    unless ``--project`` says otherwise, so a renamed folder writes a new
    ``bristlenose-<slug>-report.html`` beside the old one — three of them
    after two renames (lifecycle handoff §1.2 P8, measured 12 Oct 2026). The
    name follows the folder on purpose, as the Mac app's sidebar does; what
    is removed is the stale pair, never anything but our own report files.
    """
    keep_paths = (report_path, report_path.with_suffix(".md"))
    keep = {p.name for p in keep_paths}
    removed: list[Path] = []
    for path in sorted(output_dir.glob("bristlenose-*-report.*")):
        if path.name in keep or not _REPORT_FILE_RE.match(path.name) or not path.is_file():
            continue
        # A name is not a file. On a case-insensitive volume (APFS, NTFS) a
        # report written as `…-οδος-…` over an old `…-οδοσ-…` lands in the old
        # file and keeps its name; on HFS+ glob returns names decomposed. Either
        # way the name differs from `keep` and the report just written would go.
        if any(_same_file(path, p) for p in keep_paths):
            continue
        try:
            path.unlink()
        except OSError as exc:
            logger.warning("Could not remove superseded report %s: %s", path, exc)
            continue
        removed.append(path)
    if removed:
        logger.info(
            "Removed %d report file(s) from a previous project name: %s",
            len(removed), ", ".join(p.name for p in removed),
        )
    return removed


#: The output folders that hold one file (or two) per session, by session id.
_PER_SESSION_DIRS = (
    "transcripts-raw",
    "transcripts-cooked",
    "sessions",
    "assets/thumbnails",
    ".bristlenose/intermediate/speaker-info",
    ".bristlenose/intermediate/scene-colours",
    ".bristlenose/intermediate/transcription-quality",
    ".bristlenose/intermediate/screen-text",
    ".bristlenose/intermediate/screen-text/stills",
    # serve's, not the pipeline's, and a removed interview's go all the same (the frames
    # are the participant's screens)
    ".bristlenose/intermediate/scene-strips",
    ".bristlenose/intermediate/turn-frames",
    ".bristlenose/temp",
)
_PER_SESSION_FILE_RE = re.compile(r"^(?:transcript_)?(s\d+)(?:[._]|$)")


def _record_and_prune(output_dir: Path, sessions: Iterable[InputSession]) -> None:
    """Record in the study's database which sessions this run's ingest left out, then prune.

    The record is what lets an import delete a session (``server/removed_sessions.py``);
    a missing file alone never does. If it cannot be written the files stay too, so the
    import keeps the sessions, and the next run records it.
    """
    from bristlenose.server.removed_sessions import record_this_runs_sessions

    ids = [s.session_id for s in sessions]
    if record_this_runs_sessions(output_dir, ids):
        prune_stale_session_files(output_dir, ids)
    else:  # a withdrawn participant still in the report is not only a log line's business
        _print_warn("Couldn't record removed sessions: they stay until the next run")


def prune_stale_session_files(output_dir: Path, keep: Iterable[str]) -> list[Path]:
    """Remove the per-session artefacts of sessions that are not in this run.

    Nothing pruned them until 12 Oct 2026: deleting or renaming an interview
    left its ``transcripts-raw/sN.txt``, transcript page, thumbnail and
    speaker-info behind, and the serve importer — which rebuilds sessions
    from every transcript header it finds — brought the deleted interview back
    into the report (lifecycle handoff §1.2 P5). A renamed recording is a new
    session with a new id, so its old files go the same way.

    Only files whose name is a session id (``s2.txt``, ``transcript_s2.html``,
    ``s2.jpg.src``, ``s2_extracted.wav``) in the folders that hold one per
    session. The manifest, the session registry and the intermediate JSON
    are never touched: the registry keeps the id reserved so it is not
    reissued, and the caches are rewritten by the stages that own them.
    Called once the run has succeeded; returns what was removed.
    """
    keep_ids = set(keep)
    removed: list[Path] = []
    for rel in _PER_SESSION_DIRS:
        folder = output_dir / rel
        if not folder.is_dir():
            continue
        for path in sorted(folder.iterdir()):
            if not path.is_file():
                continue
            m = _PER_SESSION_FILE_RE.match(path.name)
            if m is None or m.group(1) in keep_ids:
                continue
            try:
                path.unlink()
            except OSError as exc:
                logger.warning("Could not remove stale %s: %s", path, exc)
                continue
            removed.append(path)
    if removed:
        gone = sorted({_PER_SESSION_FILE_RE.match(p.name).group(1) for p in removed})  # type: ignore[union-attr]
        logger.info(
            "Removed %d file(s) of sessions no longer in the project: %s",
            len(removed), ", ".join(gone),
        )
    # The exported screengrabs are named by participant code (p3-07-checkout.jpg), which the match above
    # cannot see; their manifest says which session each came from.
    from bristlenose.screen_text.export_folder import prune_removed_sessions

    screens = prune_removed_sessions(output_dir, keep_ids)
    if screens:
        logger.info("Removed %d exported screengrab(s) of sessions no longer in the project", len(screens))
    return removed + screens


def _discard_stale_redaction(output_dir: Path) -> None:
    """Remove a previous run's redaction output when this run is not redacting.

    Called from the ``pii_enabled is False`` branch of stage 7, immediately
    after stage 6 has rewritten ``transcripts-raw/`` — so anything in
    ``transcripts-cooked/`` is by definition out of date with the transcripts
    beside it, whatever happens later in this run.

    **Why deleting is the fix and not merely tidying.** Three readers infer
    "is this project redacted?" from "does ``transcripts-cooked/`` exist?":
    ``server/importer._find_transcripts_dir``, ``run_render_only``'s coverage
    loader, and the importer's word-timing guard. That inference is sound only
    while the directory cannot outlive the setting. It could, and two of the
    three then failed *unsafe* — the report was built from the earlier run's
    redacted text and any session added since was absent from it, with no
    warning (measured 13 Sep 2026). Clearing here restores the invariant those
    readers already assume, which is cheaper and less fragile than teaching
    each of them to consult the manifest.

    ``pii_summary.txt`` goes too. It lists every original PII value with its
    timecode, so once the redacted transcripts it describes are gone it audits
    nothing and is only a concentrated re-identification key (CLAUDE.md names
    it as one) left behind in the project.

    ``transcripts-raw/`` is never touched. Redaction is an onward-flow
    convenience, not on-disk infosec (decision D4, docs/design-redact-pii.md) —
    the researcher was in the room, and the originals stay.
    """
    targets = [
        output_dir / "transcripts-cooked",
        output_dir / "cooked_transcripts",  # pre-v2 layout; same readers accept it
        output_dir / ".bristlenose" / "pii_summary.txt",
    ]
    for target in targets:
        if not target.exists():
            continue
        try:
            if target.is_dir():
                shutil.rmtree(target)
            else:
                target.unlink()
        except OSError as exc:
            # Never fail the run over cleanup — but say what the consequence is
            # rather than shrugging, because the surviving directory is exactly
            # what makes the three readers above wrong.
            _print_warn(
                f"could not remove stale {target.name} ({type(exc).__name__}) — "
                "the report may be built from the previous run's redacted text",
            )
        else:
            logger.info("Removed stale redaction output: %s", target.name)


def _load_cached_json(
    path: Path, *, recomputes: bool = True, expect: type | None = None,
    convert: Callable[[Any], Any] | None = None,
) -> Any | None:
    """Parse an intermediate-cache JSON file, tolerating a corrupt/truncated one.

    Returns the parsed object, or ``None`` if the file is missing, truncated,
    or otherwise unreadable — e.g. a power cut mid-write leaving a half-written
    ``extracted_quotes.json``. Callers treat ``None`` as a cache miss and
    recompute that stage/session, rather than crashing the resume on
    ``json.JSONDecodeError``.

    Defence-in-depth over Phase 2b hash verification (``_is_stage_verified``),
    which does *not* protect every read: the per-session resume path runs while
    the stage status is still RUNNING, so ``_is_stage_verified`` short-circuits
    before the hash check; and backward-compat manifests with
    ``content_hash=None`` pass verification unconditionally. Both reach a raw
    parse of a file that a power loss may have truncated.

    ``recomputes=False`` for a caller that falls back rather than recompute
    (``transcribe``'s speaker cache): the log line stays, the terminal line,
    which says "recomputing", does not.

    ``expect``: the type the file must parse to (``dict`` for
    ``session_segments.json``). Valid JSON of another type is discarded as a
    corrupt file is, rather than handed on to fail at ``.items()``.

    ``convert``: built from the parsed data inside the same guard, so data of
    the wrong shape further down (pydantic's ``ValidationError`` is a
    ``ValueError``; a ``TypeError`` too) is a corrupt file as well.
    """
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if expect is not None and not isinstance(data, expect):
            raise ValueError(f"expected {expect.__name__}, found {type(data).__name__}")
        return convert(data) if convert is not None else data
    except (OSError, ValueError, TypeError) as exc:
        # ValueError covers json.JSONDecodeError and UnicodeDecodeError — the
        # two ways a half-written/encoding-mangled file fails to parse.
        if recomputes:
            _print_warn(
                f"{path.name}: cache unreadable ({type(exc).__name__}) — recomputing",
            )
        logger.warning("Discarding corrupt intermediate cache %s: %s", path, exc)
        # The traceback, to the log file only (INFO; the terminal shows
        # WARNING): a bug in ``convert`` must not pass for a damaged file,
        # which re-pays the stage on every run with one line to show.
        logger.info("Discarding corrupt intermediate cache %s (traceback)", path, exc_info=True)
        return None


def _read_session_segments(path: Path) -> dict[str, list[TranscriptSegment]] | None:
    """The transcription cache (``session_segments.json``), every session's
    segments validated, or ``None`` if the file is missing, unreadable, not an
    object, or holds a session of the wrong shape: a corrupt file, discarded
    whole and recomputed (``_load_cached_json``)."""
    if not path.exists():
        return None
    result: dict[str, list[TranscriptSegment]] | None = _load_cached_json(
        path, expect=dict,
        convert=lambda raw: {
            sid: [TranscriptSegment.model_validate(seg) for seg in segs]
            for sid, segs in raw.items()
        },
    )
    return result


def _read_speaker_cache(
    path: Path, *, recomputes: bool = True,
) -> tuple[list[SpeakerInfo], list[TranscriptSegment]] | None:
    """One session's speaker cache (``speaker-info/<sid>.json``): its speaker
    infos and its segments with roles, or ``None`` if the file is missing,
    unreadable, or holds data of the wrong shape.

    A wrong shape used to escape as a traceback from ``run`` and
    ``transcribe`` alike; ``None`` sends the session back to be identified
    (``run``) or to the heuristic (``transcribe``), as a missing file does.
    ``recomputes``: as ``_load_cached_json``'s; ``transcribe`` passes False.
    """
    from bristlenose.stages.s05b_identify_speakers import speaker_info_from_dict

    data = _load_cached_json(path, recomputes=recomputes) if path.exists() else None
    if data is None:
        return None
    try:
        return (
            [speaker_info_from_dict(d) for d in data["speaker_infos"]],
            [TranscriptSegment.model_validate(seg) for seg in data["segments_with_roles"]],
        )
    except (KeyError, TypeError, ValueError) as exc:  # pydantic's error is a ValueError
        logger.warning("speaker cache | %s unusable: %s", path.name, type(exc).__name__)
        return None


def _retried_transcription_sids(
    prev: PipelineManifest | None, lost: set[str],
) -> set[str]:
    """Sessions transcribed this time that are retries, not new interviews.

    One the last run tried and failed (or deferred to Whisper), and one the
    cache file lost (``lost``: recorded complete, not held by the file).
    Counting either as new would say "+1 new session" on every run of a
    recording that keeps failing. ``run`` and ``transcribe`` both count by it.
    """
    prev_tx = prev.stages.get(_M_STAGE_TRANSCRIBE) if prev else None
    return {
        sid for sid, rec in ((prev_tx.sessions or {}) if prev_tx else {}).items()
        if rec.status == StageStatus.FAILED
    } | lost


_printed_warnings: set[str] = set()


def _print_warn(message: str, link: str = "") -> None:
    """Print a warning line below the most recent step (deduplicated)."""
    if message in _printed_warnings:
        return
    _printed_warnings.add(message)
    console.print(f"   {cli_prefix(MessageKind.WARNING)} [dim yellow]{message}[/dim yellow]")
    if link:
        console.print(f"   [dim yellow][link={link}]{link}[/link][/dim yellow]")


_MAX_WARN_LEN = 74  # 80 col - 3 indent - small margin


_BILLING_URLS: dict[str, str] = {
    "anthropic": "https://platform.claude.com/settings/billing",
    "openai": "https://platform.openai.com/settings/organization/billing/overview",
    "azure": "https://portal.azure.com/#view/Microsoft_Azure_Billing",
}


def _record_session_outcomes(
    manifest: PipelineManifest,
    stage: str,
    session_ids: Iterable[str],
    outcome: StageOutcome,
    *,
    provider: str | None = None,
    model: str | None = None,
    input_hashes: dict[str, str] | None = None,
    left_out: dict[str, int] | None = None,
) -> set[str]:
    """Write one manifest record per session: COMPLETE, or FAILED for those the
    stage's outcome named. Returns the set recorded as failed.

    ``input_hashes`` maps session id → the fingerprint the session was
    computed from (``SessionRecord.input_hash``), stamped on each COMPLETE
    record so the next run can tell a still-valid one from a stale one.

    Named for what it writes, not for what it skips: it does not *omit* failed
    sessions, it *records* them, and the difference is the whole fix — an
    omitted session is indistinguishable from one never attempted, derives to
    COMPLETE, and caches the stage whole. See ``mark_session_failed``.

    Per-session manifest marking is a claim that the session's work is done and
    cached; ``get_completed_session_ids`` reads it back on the next run and
    drops those sessions from the work list. So marking a FAILED session is not
    merely untidy — it is how a transient failure becomes a permanent one. The
    session is never retried, and the per-session rollup goes on counting it as
    a success, so the honest "N-1 of N, one failed" record is overwritten by a
    clean sweep on the very next run and the loss stops being visible anywhere.

    This exists as one function, rather than the rule inline at each call site,
    because the rule was inline: s08 had it (with the reasoning in a comment)
    and s09 did not, sixty lines apart, and nothing anywhere compared them. The
    whole-stage guards from 1e1ec118 do not cover this — when a SINGLE session
    of a batch fails, the intermediate JSON is non-empty and ``succeeded == 0``
    is false, so both pass and the failed session is cached as done.

    Measured on the FOSSDA run of 30 Apr 2026: s3's quote extraction timed out
    (3 x 600s), recorded a StageFailure, and was written to the manifest as
    ``quote_extraction -> s3: complete`` in the same breath.
    """
    failed_sids = {
        f.session_id for f in outcome.failed if f.session_id is not None
    }
    skipped: set[str] = set()
    for sid in session_ids:
        if sid in failed_sids:
            # Recorded, not omitted. Absence reads as "never attempted", which
            # derives to COMPLETE and caches the whole stage — see
            # `mark_session_failed`. This is the half that makes the retry
            # actually happen.
            mark_session_failed(
                manifest, stage, sid, provider=provider, model=model,
            )
            skipped.add(sid)
            continue
        mark_session_complete(
            manifest, stage, sid, provider=provider, model=model,
            input_hash=(input_hashes or {}).get(sid),
            left_out=(left_out or {}).get(sid),
        )
    return skipped


def _short_reason(errors: list[str], provider: str = "") -> tuple[str, str]:
    """Extract a short human-readable reason from the first error message.

    Returns:
        (message, link) — link is a billing URL when applicable, else "".
    """
    if not errors:
        return "", ""
    msg = errors[0]
    link = ""
    # Anthropic API errors embed a JSON 'message' field
    if "'message':" in msg:
        import re
        m = re.search(r"'message':\s*'([^']+)'", msg)
        if m:
            msg = m.group(1)
    # One line: the CLI prints this after an em dash, and a multi-line exception
    # (pydantic's are) was cut mid-word on its second line.
    msg = msg.strip().split("\n", 1)[0]
    # A gateway that echoes the request's headers puts the key in the error; masked
    # before the length cut, so the cut cannot leave half a key behind.
    from bristlenose.utils.key_redaction import redact_keys

    msg = redact_keys(msg)
    # Detect billing issues and provide a direct link
    if "credit balance" in msg.lower() and provider in _BILLING_URLS:
        link = _BILLING_URLS[provider]
        msg = "API credit balance too low"
    if len(msg) > _MAX_WARN_LEN:
        msg = msg[:_MAX_WARN_LEN - 1] + "\u2026"
    # Provider text, printed through Rich: any-llm's "[openrouter] …" prefix
    # read as a style tag, a "[/b]" raised MarkupError after the paid calls,
    # and "[link=…]" drew a live link. Escaped after the cut, so the cut can't
    # split an escape.
    return rich_escape(msg), link


def _session_list(sids: Iterable[str]) -> str:
    """``s1, s6, s10`` in session order; past six, the first five and a count."""
    ordered = sorted(set(sids), key=lambda s: (len(s), s))
    if len(ordered) > 6:
        return f"{', '.join(ordered[:5])} and {len(ordered) - 5} more"
    return ", ".join(ordered)


#: A session whose quotes per unit of transcript length fall below this share of
#: the study's median is named as having few quotes. A warning, never a failure
#: (owner, 5 Dec 2026): a failure is retried on every run, and a session that is
#: thin for a lasting reason (FOSSDA s5, most of its participant's speech filed
#: under the moderator) would come back thin each time, paid for again, with the
#: quotes it did get thrown away.
_THIN_SESSION_SHARE = 0.25
#: Below this many sessions the study has no median worth comparing against.
_THIN_SESSION_MIN_STUDY = 3


def _thin_sessions(
    quotes: Iterable[ExtractedQuote],
    transcripts: Iterable[PiiCleanTranscript],
    failed: Iterable[str] = (),
) -> list[str]:
    """Sessions with implausibly few quotes for their length, against their own study.

    Measured 5 Dec 2026, ChatGPT at scale: one pass gave FOSSDA s9 a single quote
    where the other eleven gave 22–29, with no failure and nothing said. Length is
    ``reading_length`` over every turn, so Japanese counts by characters. A failed
    session is left out: it has already been said, as "no quotes".
    """
    from statistics import median

    from bristlenose.stages.s06_merge_transcript import reading_length

    failed = set(failed)
    lengths = {
        t.session_id: sum(reading_length(s.text) for s in t.segments)
        for t in transcripts if t.session_id not in failed
    }
    lengths = {sid: n for sid, n in lengths.items() if n > 0}
    if len(lengths) < _THIN_SESSION_MIN_STUDY:
        return []
    counts: dict[str, int] = {}
    for q in quotes:
        counts[q.session_id] = counts.get(q.session_id, 0) + 1
    density = {sid: counts.get(sid, 0) / n for sid, n in lengths.items()}
    floor = _THIN_SESSION_SHARE * median(density.values())
    thin = [sid for sid, d in density.items() if d < floor]
    for sid in thin:
        logger.warning(
            "quote_extraction_thin_session | session=%s | quotes=%d | length=%.0f | "
            "study_median_per_1k=%.2f",
            sid, counts.get(sid, 0), lengths[sid], 1000 * floor / _THIN_SESSION_SHARE,
        )
    return thin


def _quote_shortfall(outcome: StageOutcome, dropped: dict[str, int]) -> tuple[str, str]:
    """What stage 9 lost, in plain words: ``(no_quotes, left_out)``, ``""`` for none.

    Measured on the any-llm Mistral walk, 23 Oct 2026: two of three sessions
    came back with no quotes and the run said only "Extracted 15 quotes", then
    a cut-off pydantic message. A researcher read that as fifteen quotes across
    the study. Name the sessions.
    """
    failed = [f.session_id for f in outcome.failed if f.session_id is not None]
    no_quotes = f"no quotes from {_session_list(failed)}" if failed else ""
    left_out = ""
    if total := sum(dropped.values()):
        left_out = (
            f"{count_noun(total, 'unusable quote')} left out ({_session_list(dropped)})"
        )
    return no_quotes, left_out


def _print_quote_shortfall(
    outcome: StageOutcome, dropped: dict[str, int], errors: list[str], provider: str,
) -> None:
    """The lines under stage 9's step: sessions with no quotes, then quotes left out."""
    no_quotes, left_out = _quote_shortfall(outcome, dropped)
    if errors:
        reason, link = _short_reason(errors, provider)
        _print_warn(f"{no_quotes[:1].upper()}{no_quotes[1:]} — {reason}" if no_quotes
                    else reason, link)
    if left_out:
        _print_warn(left_out)


def _summary_warning(
    outcome: StageOutcome, dropped: dict[str, int], errors: list[str], provider: str,
    thin: Sequence[str] = (),
) -> str:
    """What follows "Done with warnings —": the sessions with no quotes first,
    then those with few (``_thin_sessions``)."""
    no_quotes, left_out = _quote_shortfall(outcome, dropped)
    few = f"few quotes from {_session_list(thin)}" if thin else ""
    return no_quotes or few or _short_reason(errors, provider)[0] or left_out


def _discussion_warning(record: DiscussionRecord, outcome: StageOutcome) -> RunWarning | None:
    """Why the Discussion lens is missing when the researcher would expect it, or None.

    None for a lens that was built (even partly) and for an unmoderated study, where no
    session has a moderator and nothing is wrong. Otherwise the reason is the model's
    dominant failure category when it could not read the sessions, or
    ``no_clear_moderator`` when moderators exist but none could be told from the rest.
    """
    if record.status != "failed" or not record.sessions:
        return None
    states = [s.state for s in record.sessions]
    if all(st == "no_moderator" for st in states):
        return None
    if any(st == "failed" for st in states):
        cause = _dominant_cause(
            outcome.failed, default_category=CauseCategoryEnum.UNKNOWN, message="")
        return RunWarning(kind="discussion_lens", reason=cause.category.value)
    return RunWarning(kind="discussion_lens", reason="no_clear_moderator")


#: What the end line says when the discussion lens could not be built (N128).
_LENS_NOT_BUILT = "the discussion lens wasn't built"

#: And when ``people.yaml`` would not read (N82); the full sentence, with the
#: line to fix, is the warning step printed when it was found.
_PEOPLE_UNREADABLE = "people.yaml couldn't be read"


def _with_lens_warning(warning: str, lens_failed: bool) -> str:
    """Add the lens failure to what follows "Done with warnings —"."""
    if not lens_failed:
        return warning
    return f"{warning} · {_LENS_NOT_BUILT}" if warning else _LENS_NOT_BUILT


def _compute_analysis(
    screen_clusters: list[ScreenCluster],
    theme_groups: list[ThemeGroup],
    all_quotes: list[ExtractedQuote],
    sessions: list[InputSession] | None = None,
) -> object | None:
    """Compute analysis data if quotes have sentiments.

    Returns an SignalsResult or None if no sentiment data is available.
    Pure computation — no LLM calls.
    """
    if not screen_clusters and not theme_groups:
        return None
    if not any(q.sentiment is not None for q in all_quotes):
        return None

    from bristlenose.signals.detect import detect_signals
    from bristlenose.signals.matrix import build_section_matrix, build_theme_matrix

    section_matrix = build_section_matrix(screen_clusters)
    theme_matrix = build_theme_matrix(theme_groups)

    if sessions:
        total_participants = sum(1 for s in sessions if s.participant_id.startswith("p"))
    else:
        total_participants = len({q.participant_id for q in all_quotes if q.participant_id.startswith("p")})

    return detect_signals(
        section_matrix, theme_matrix,
        screen_clusters, theme_groups,
        total_participants,
    )


def _with_cloud_budget(fn: Callable[..., Any]) -> Callable[..., Any]:
    """Run an entry point with one cloud-fetch budget for the whole run.

    Once a provider's placeholder times out, its later files wait the short
    bound instead of the full 30 minutes (`fs.CloudFetchBudget`). Tasks and
    threads the run starts copy the context, so they share the budget.
    """
    @functools.wraps(fn)
    async def wrapper(*args: Any, **kwargs: Any) -> Any:
        with cloud_fetch_budget():
            return await fn(*args, **kwargs)

    return wrapper


class Pipeline:
    """Orchestrates the full Bristlenose processing pipeline."""

    #: Set when the Discussion stage raised: the run is still a success, but its
    #: end line says the lens is missing instead of a plain "Done" (N128).
    _discussion_failed: bool = False
    #: Set when ``people.yaml`` would not read: the run carried on without its
    #: names, so a plain "Done" would hide it (N82).
    _people_unreadable: bool = False

    def _note_warning(self, warning: RunWarning) -> None:
        """Record something the researcher would expect is missing: the terminal's end line
        says "Done with warnings", and the Mac reads it from the run summary."""
        if warning.kind == "discussion_lens":
            self._discussion_failed = True
        elif warning.kind == "people_file":
            self._people_unreadable = True
        self._summary.warnings = [*(self._summary.warnings or []), warning]

    def _end_warning(self, error: str, warning: str) -> str:
        """What follows "Done with warnings —", once the run's own error and its
        quote shortfall are known. A run that ended in error says nothing here:
        its own line already does."""
        if error:
            return warning
        if self._people_unreadable:
            warning = f"{warning} · {_PEOPLE_UNREADABLE}" if warning else _PEOPLE_UNREADABLE
        return _with_lens_warning(warning, self._discussion_failed)

    def __init__(
        self,
        settings: BristlenoseSettings,
        verbose: bool = False,
        on_event: Callable[[PipelineEvent], None] | None = None,
        estimator: TimingEstimator | None = None,
        *,
        project_name_given: bool = False,
    ) -> None:
        self.settings = settings
        self.verbose = verbose
        # The CLI was told the name with -p, or kept one that was: recorded in
        # metadata.json so the report takes it (docs/design-project-name.md).
        self._project_name_given = project_name_given
        # timing is imported for annotations only (TYPE_CHECKING), keeping
        # the lazy-import pattern at runtime.
        self._on_event = on_event
        self._estimator = estimator
        # Structured progress sink (RunHandle.progress) — set inside the
        # run_lifecycle block by the CLI. None on no-lifecycle paths.
        self._progress_sink: object | None = None
        self._model_download_seen = False
        self._download_started: float | None = None
        # Seconds the first-run speech-model download took. Left out of every
        # predicted total, which the Mac app measures from the download's end.
        self._download_seconds = 0.0
        #: Sessions the readable chain has delivered this run (a count only).
        self._sessions_readable = 0
        self._transcription_held = 0.0
        # perf_counter at run() entry, for elapsed/predicted-total emit.
        self._run_start_perf: float | None = None
        # Last-known ETA, carried onto estimator-independent stage-entry
        # emits (_emit_stage_entry) so cache-verified / cold-start runs still
        # advance the sidebar verb. None when no estimate is in effect (cold
        # estimator, or late-run remaining<10s) so a stale, too-large ETA from
        # an earlier stage isn't propagated to every later stage entry.
        self._last_eta_remaining: float | None = None
        self._last_predicted_total: float | None = None

        # Per-stage outcome accumulator. Reset at the top of run / analyze /
        # transcribe-only; populated as each stage finishes; stamped onto
        # PipelineResult.summary at the end. Carried into
        # PipelineAbandonedError on abandon paths so the terminus event
        # includes whatever ran before the failing stage.
        self._summary = PipelineSummary()

        #: session_id -> the language Whisper DETECTED (populated only when the
        #: language was left to the backend, never when pinned). Written by
        #: `_gather_all_segments`, read at the two `merge_transcripts` call
        #: sites — see the note there for why it is not a return value.
        self._detected_languages: dict[str, str] = {}
        #: session_id -> the language a run PINNED with ``--whisper-language``,
        #: for sessions Whisper transcribed. Recorded as ``(set)`` in the
        #: transcript header, never as a detection.
        self._pinned_languages: dict[str, str] = {}
        #: session_id -> (engine, model) for sessions transcribed this run, as
        #: ``SessionTranscription`` reports them; written to the session's
        #: transcribe record (D6). A cached session keeps the record it has.
        self._transcription_engines: dict[str, tuple[str, str | None]] = {}
        #: The run's transcription engine, chosen at the Whisper preflight so
        #: the preflight and stage 5 agree (``s05_transcribe.decide_engine``).
        #: None until then; stage 5 decides for itself if nothing pinned it.
        self._engine_choice: Any = None

        # Logging is configured later (once output_dir is known) via
        # _configure_logging().  Pipeline methods call it at the top of
        # run() / run_analysis_only() / run_transcription_only() /
        # run_render_only() where output_dir is available.
        self._logging_configured = False

    def _configure_logging(self, output_dir: Path) -> None:
        """Set up terminal + log file handlers (idempotent)."""
        if self._logging_configured:
            return
        from bristlenose.logging import setup_logging

        setup_logging(output_dir=output_dir, verbose=self.verbose)
        self._logging_configured = True

    def _emit(self, event: PipelineEvent) -> None:
        """Fire a PipelineEvent to the registered callback (if any)."""
        if self._on_event is not None:
            self._on_event(event)

    def _emit_remaining(self, stage: str, elapsed: float) -> None:
        """Emit a revised remaining-time estimate after a stage completes."""
        if self._estimator is None:
            return
        from bristlenose.timing import PipelineEvent

        remaining = self._estimator.stage_completed(stage, elapsed)
        if remaining is None:
            # Cold estimator (<4 history) or late-run remaining<10s →
            # stage_completed returns None. Clear the carried ETA so a stale,
            # too-large estimate isn't propagated to later stage-entry emits.
            self._last_eta_remaining = None
            self._last_predicted_total = None
            return
        self._emit(PipelineEvent(
            kind="remaining", stage=stage, elapsed=elapsed,
            estimate=remaining,
        ))
        total_elapsed = self._analysis_elapsed()
        predicted = (
            total_elapsed + remaining.total_seconds
            if total_elapsed is not None else None
        )
        self._last_eta_remaining = remaining.total_seconds
        self._last_predicted_total = predicted
        # The stage is over: its slice reads held at its end (R27), so a stage
        # that finished early does not sit mid-slice until the next entry.
        fields: dict[str, object] = {
            "stage": stage,
            "eta_remaining_seconds": remaining.total_seconds,
            "predicted_total_seconds": predicted,
        }
        self._put_budget(fields, self._estimator.stage_budget(stage, completed=True))
        self._emit_progress(**fields)

    def set_progress_sink(self, sink: object | None) -> None:
        """Register the structured progress sink (``RunHandle.progress``).

        Set inside the ``run_lifecycle`` block in the CLI, after the handle
        (and thus the run_id envelope) exists. The pipeline computes the
        numbers; the handle writes the ``run_progress`` event. None on paths
        with no lifecycle (tests / render-only) — emits become no-ops.
        """
        self._progress_sink = sink

    def _elapsed_seconds(self) -> float | None:
        """Seconds since run() started, or None if not started."""
        if self._run_start_perf is None:
            return None
        import time

        return time.perf_counter() - self._run_start_perf

    def _emit_progress(self, **fields: object) -> None:
        """Best-effort structured progress emit to the registered sink.

        No-op when no sink is registered. The sink (RunHandle.progress) is
        itself best-effort against I/O errors — see run_lifecycle.py.
        """
        if self._progress_sink is None:
            return
        fields.setdefault("elapsed_seconds", self._elapsed_seconds())
        self._attach_stage_budget(fields)
        if self._sessions_readable:
            # Every line, not only the one that moved it: readers take the
            # newest line, and the next heartbeat would otherwise hide it.
            fields.setdefault("sessions_readable", self._sessions_readable)
        self._progress_sink(**fields)  # type: ignore[operator]

    def _attach_stage_budget(self, fields: dict[str, object]) -> None:
        """Put the ring slice the event's stage owns on the line (R27).

        Every estimator-stage event carries it, so the Mac app always has the
        current stage's slice on the newest line it reads; the download stage
        and the opening estimate carry none (no stage, or not an estimator
        stage), and a cold estimator offers none, which leaves the app on its
        whole-run time ring. A line that already names its slice (a stage's
        completion, ``_emit_remaining``) keeps it.
        """
        from bristlenose.timing import ALL_STAGES

        stage = fields.get("stage")
        if "stage_base" in fields or self._estimator is None:
            return
        if not isinstance(stage, str) or stage not in ALL_STAGES:
            return
        self._put_budget(fields, self._estimator.stage_budget(stage))

    @staticmethod
    def _put_budget(fields: dict[str, object], budget: Any) -> None:
        if budget is None:
            return
        fields["stage_base"] = budget.base
        fields["stage_span"] = budget.span
        fields["stage_expected_seconds"] = budget.expected_seconds

    def _on_model_download_progress(self, done: int, total: int) -> None:
        """Emit the first-run speech-model download as its own progress stage.

        ``download`` is not an estimator stage: the Welford estimate never
        contains it, so the Mac app fills the ring from the bytes while it runs
        and measures the analysis from where it ends (R32).
        """
        self._model_download_seen = True
        if self._download_started is None:
            import time

            self._download_started = time.perf_counter()
        from bristlenose.timing import PROGRESS_STAGE_DOWNLOAD

        self._emit_progress(
            stage=PROGRESS_STAGE_DOWNLOAD,
            stage_fraction=(min(done, total) / total if total else None),
        )

    def _end_model_download(self) -> None:
        """Move the progress record on from the download once it has finished.

        Transcription reports nothing until its first session ends, and audio
        extraction, which the estimator counts as transcription, sits between
        the two. Without this the row went on saying it was downloading.
        """
        if self._model_download_seen:
            from bristlenose.timing import STAGE_TRANSCRIBE as _T_STAGE_TRANSCRIBE

            self._model_download_seen = False
            if self._download_started is not None:
                import time

                self._download_seconds = time.perf_counter() - self._download_started
            self._emit_stage_entry(_T_STAGE_TRANSCRIBE)

    def _analysis_elapsed(self) -> float | None:
        """Run time less the speech-model download: the frame of a predicted total.

        The estimate never contains the download, and the Mac app's ring measures
        from where it ends; a total counted from the run's start would carry the
        download and freeze the ring for the second half of the run (R32 review).
        """
        elapsed = self._elapsed_seconds()
        return None if elapsed is None else elapsed - self._download_seconds

    def _on_session_progress(
        self, stage: str, status: Any, label: str, *, remaining: int, cached: int = 0,
        done_early: int = 0,
    ) -> Callable[[int, int], None]:
        """Build the per-session progress callback three stages share.

        Identical in shape to `_on_transcribe_progress` and `_on_pii_progress`
        — `callback(completed, total)` fired as each session finishes — but
        those two are written inline because each also carries something of its
        own (a within-file heartbeat; a different noun). These three differ
        only in verb, so a builder beats three copies.

        **`completed` counts completions, not position.** s05b, s08 and s09 all
        run `llm_concurrency` sessions at once behind a semaphore and gather
        them, so sessions finish out of order and "3 of 8" means *three are
        done*, never *now on the third*. That is what the "N of M" display
        needs — it never names a session — but it is a weaker claim than
        transcription's, where the loop really is sequential.

        **`remaining` is the work this run is doing, not the whole study.**
        These stages skip cached sessions, so a resumed run passes the size of
        what is actually being processed; `cached` carries the rest for any
        surface that wants it. Reporting the study would read "0 of 8" while six
        were already finished. Same convention as transcription's
        `sessions_new`/`sessions_cached`.

        The callback's own `total` is what the *stage* counted, and equals
        `remaining` at every call site today. Both are emitted rather than one:
        if they ever disagree, the stage and the orchestrator disagree about how
        much work there is, and that is worth being able to see.

        **`done_early`: this run's sessions the readable chain already did**
        (progressive lenses, Phase 3). They are this run's work, so they count
        as finished and new, not cached; the stage counts on from them.
        """

        def _cb(completed: int, total: int) -> None:
            completed, total = done_early + completed, done_early + total
            status.update(
                f"[dim]{label}..."
                f" ({completed}/{count_noun(total, 'session')})[/dim]"
            )
            self._emit_progress(
                stage=stage,
                sessions_complete=completed,
                sessions_total=total,
                sessions_new=done_early + remaining,
                sessions_cached=cached,
                stage_fraction=(completed / total if total else None),
            )

        return _cb

    def _emit_stage_entry(self, stage: str) -> None:
        """Emit an estimator-independent "entering stage X" progress event.

        Carries the last-known ETA so warm runs keep their ring fill and ETA
        unchanged (re-emits the in-effect predicted_total — no backward jump,
        no blanking); cold/cached runs advance the verb with the ETA simply
        absent. This is the only per-stage signal on cache-verified and
        cold-estimator paths, where ``_emit_remaining`` never fires. Use the
        timing.py stage names (STAGE_SPEAKERS…STAGE_RENDER) — the Swift
        RunProgressSubtitle.knownStages silently drops the manifest names.

        Entering a stage also retires the stages before it that never reported
        completion (cache-verified ones), so a resumed run's ETA covers only
        what is left to run, not the whole pipeline.
        """
        if self._estimator is not None:
            changed, remaining = self._estimator.skip_to(stage)
            if changed:
                self._carry_eta(remaining)
        self._emit_progress(
            stage=stage,
            eta_remaining_seconds=self._last_eta_remaining,
            predicted_total_seconds=self._last_predicted_total,
        )

    def _stage_runs(self, stage: str) -> None:
        """The stage is doing real work, not loading its cache. Called at the top
        of each fresh branch: a stage the opening estimate guessed was cached is
        counted from here, and the corrected figure goes out at once."""
        if self._estimator is None:
            return
        changed, remaining = self._estimator.stage_runs(stage)
        if changed:
            self._carry_eta(remaining)
            self._emit_progress(
                stage=stage,
                eta_remaining_seconds=self._last_eta_remaining,
                predicted_total_seconds=self._last_predicted_total,
            )

    def _carry_eta(self, remaining: Any) -> None:
        """The figure stage-entry emits carry. None: no useful estimate — offer none."""
        if remaining is None:
            self._last_eta_remaining = None
            self._last_predicted_total = None
            return
        elapsed = self._analysis_elapsed()
        self._last_eta_remaining = remaining.total_seconds
        self._last_predicted_total = elapsed + remaining.total_seconds if elapsed is not None else None

    async def _run_discussion(
        self,
        transcripts: Sequence[FullTranscript],
        quotes: list[ExtractedQuote],
        project_dir: Path,
        output_dir: Path,
        llm_client: LLMClient | None,
        manifest: PipelineManifest | None,
        prev_manifest: PipelineManifest | None,
    ) -> float | None:
        """The Discussion lens's stage, after themes and before render.

        Off unless ``discussion_lens`` is set — and then truly off: no file is
        read, written or removed. Optional by design, so it never abandons the
        run; a failure is recorded on the lens's own record (plan §9.A) and
        not in the run summary. Nothing in this process reads its output —
        serve does — so a cache hit has nothing to load.

        Returns the seconds a fresh run took, for the timing actuals, or None
        when it did not run (off, cached, or failed before finishing).
        """
        self._discussion_failed = False
        if not self.settings.discussion_lens:
            return None
        import time

        from bristlenose.discussion.guide import NO_GUIDE_SHA, find_guide
        from bristlenose.discussion.models import DiscussionRecord
        from bristlenose.discussion.moderator import whole_transcript_split
        from bristlenose.discussion.stage import quotes_sha, run_discussion
        from bristlenose.timing import STAGE_DISCUSSION as _T_STAGE_DISCUSSION

        path = output_dir / ".bristlenose" / "intermediate" / "discussion.json"
        guide = find_guide(project_dir)  # never raises: a bad guide is a recorded problem
        # Which sessions' speakers were split over the whole transcript: the
        # under-attribution check is for older caches only (discussion/moderator.py).
        whole_split = whole_transcript_split(
            output_dir / ".bristlenose" / "intermediate" / "speaker-info",
            (t.session_id for t in transcripts))
        input_hashes = {
            "quotes": quotes_sha(quotes),
            "guide": guide.sha if guide else NO_GUIDE_SHA,
            # The record carries the moderator's questions verbatim, so it is
            # stale whenever a transcript is — a redaction switched on included.
            "transcripts": hash_bytes("|".join(
                _transcript_fingerprint(t)
                for t in sorted(transcripts, key=lambda t: t.session_id)).encode()),
            # A re-split speaker cache can change which sessions are trusted.
            "whole_split": hash_bytes("|".join(sorted(whole_split)).encode()),
        }
        if _is_stage_verified(
            prev_manifest, STAGE_DISCUSSION, [path], current_input_hashes=input_hashes,
        ):
            self._emit_stage_entry(_T_STAGE_DISCUSSION)
            if manifest is not None and prev_manifest is not None:
                # carry the record into this run's manifest, or the next run
                # finds no record and pays for the whole stage again
                manifest.stages[STAGE_DISCUSSION] = (
                    prev_manifest.stages[STAGE_DISCUSSION].model_copy(deep=True))
                write_manifest(manifest, output_dir)
            cached = DiscussionRecord.model_validate_json(path.read_text(encoding="utf-8"))
            # A lens with no clear moderator is cached (nothing to retry) and is as
            # missing on this run as on the one that found it: say so again, or a
            # re-run ends on a plain Done and the Mac row forgets the warning.
            cached_warning = _discussion_warning(cached, StageOutcome(attempted=0, succeeded=0))
            if cached_warning is not None:
                self._note_warning(cached_warning)
            line, kind = _discussion_line(cached, retry=False)
            _print_stage(line, kind, suffix="(cached)")
            return None

        # A record built from other inputs must not outlive this attempt.
        path.unlink(missing_ok=True)
        if manifest is not None:
            mark_stage_running(manifest, STAGE_DISCUSSION)
        self._emit_stage_entry(_T_STAGE_DISCUSSION)
        self._stage_runs(_T_STAGE_DISCUSSION)
        t0 = time.perf_counter()
        try:
            from bristlenose.llm.client import LLMClient

            client = llm_client or LLMClient(self.settings)
            record, outcome = await run_discussion(
                transcripts, quotes, project_dir, client, whole_split=whole_split)
        except Exception as exc:  # noqa: BLE001 — optional stage: never abandons the run
            logger.error("discussion stage failed: %s", type(exc).__name__, exc_info=True)
            # Leave a failed record, not none: no record reads as "never run".
            # The manifest stays RUNNING, so the next run tries again.
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(DiscussionRecord(
                status="failed", quotes_sha=input_hashes["quotes"], guide_sha=input_hashes["guide"],
            ).model_dump_json(indent=2), encoding="utf-8")
            self._note_warning(RunWarning(kind="discussion_lens", reason="unknown"))
            _print_warn_step("Discussion lens not built", time.perf_counter() - t0)
            # The stage ran, whatever it produced: told it is over, the estimate
            # drops it from the time left and the ring keeps its share, rather
            # than render's entry retiring it as cache-served and the ring
            # sitting below where it already was.
            self._emit_remaining(_T_STAGE_DISCUSSION, time.perf_counter() - t0)
            return None
        # A lens that was not built when the researcher would expect it is a warning:
        # the model could not read the sessions, or no moderator could be told from the
        # rest. An unmoderated study (every session `no_moderator`) is skipped, nothing
        # wrong, and says nothing. The terminal's end line and the Mac's row both read
        # this (N128, owner 11 Nov 2026).
        lens_warning = _discussion_warning(record, outcome)
        if lens_warning is not None:
            self._note_warning(lens_warning)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(record.model_dump_json(indent=2), encoding="utf-8")
        elapsed = time.perf_counter() - t0

        # A failed call on the guide, the consolidation or the routing belongs
        # to no session, so the session map cannot carry it: such a run is left
        # RUNNING and runs again, rather than cached as complete for good.
        run_level_failure = any(f.session_id is None for f in outcome.failed)
        if manifest is not None:
            for sess in record.sessions:
                # Only a failed call is retried; a session with no usable
                # moderator turns is a finding about the transcript, not a fault.
                if sess.state == "failed":
                    mark_session_failed(manifest, STAGE_DISCUSSION, sess.id)
                else:
                    mark_session_complete(manifest, STAGE_DISCUSSION, sess.id)
            if not run_level_failure:
                mark_stage_complete(
                    manifest, STAGE_DISCUSSION,
                    content_hash=hash_bytes(path.read_bytes()),
                    input_hashes=input_hashes,
                )
            write_manifest(manifest, output_dir)

        retry = run_level_failure or any(s.state == "failed" for s in record.sessions)
        line, kind = _discussion_line(record, retry=retry)
        _print_stage(line, kind, elapsed)
        self._emit_remaining(_T_STAGE_DISCUSSION, elapsed)
        return elapsed

    @_with_cloud_budget
    async def run(
        self, input_dir: Path, output_dir: Path, *, fresh_start: bool = False,
    ) -> PipelineResult:
        """Run the full pipeline: ingest → transcribe → analyse → output.

        Args:
            input_dir: Directory containing input files.
            output_dir: Directory for all output.
            fresh_start: ``--clean`` asked for: every file is read, whether or
                not the previous output could be set aside (#129).

        Returns:
            PipelineResult with all data and paths.
        """
        import time
        from collections import Counter

        from bristlenose.llm.client import LLMClient
        from bristlenose.stages.s01_ingest import ingest, split_left_alone
        from bristlenose.stages.s06_merge_transcript import (
            merge_transcripts,
            sentence_paragraph_sessions,
            write_raw_transcripts,
            write_raw_transcripts_md,
        )
        from bristlenose.stages.s07_pii_removal import (
            remove_pii,
            write_cooked_transcripts,
            write_cooked_transcripts_md,
            write_pii_summary,
        )
        from bristlenose.stages.s08_topic_segmentation import segment_topics
        from bristlenose.stages.s09_quote_extraction import extract_quotes
        from bristlenose.stages.s10_quote_clustering import cluster_by_screen
        from bristlenose.stages.s11_thematic_grouping import group_by_theme
        from bristlenose.stages.s12_render import render_html
        from bristlenose.stages.s12_render_output import (
            render_markdown,
            write_intermediate_json,
            write_pipeline_metadata,
        )

        pipeline_start = time.perf_counter()
        self._run_start_perf = pipeline_start
        _printed_warnings.clear()
        # Reset the per-stage summary accumulator at the start of each run.
        self._summary = PipelineSummary()
        # Truncate any decorative shoal feed left by a prior run (desktop-only,
        # best-effort — a failure here never affects the run).
        shoal_feed.start(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)
        self._configure_logging(output_dir)
        write_pipeline_metadata(
            output_dir, self.settings.project_name, name_given=self._project_name_given
        )

        # ── Manifest tracking ────────────────────────────────────
        # Load existing manifest for resume, or create fresh. The previous
        # run's records are held aside until this run completes, so a stop
        # part-way does not erase the stages it never reached.
        # A manifest that will not read is set aside first, never written over,
        # and the researcher is told what it costs (decision #18).
        _aside = set_aside_unreadable(output_dir) if output_dir.exists() else None
        if _aside is not None:
            _said = (
                f"The pipeline manifest couldn't be read, so it was set aside as "
                f"{_aside.name}."
            )
            # A readable held copy from an unfinished run still vouches for the
            # stages it records, so "every stage" would be untrue then.
            if not held_resume_vouches(output_dir):
                _said += " Every stage runs again, including the LLM stages."
            _print_warn(rich_escape(_said))
        _prev_manifest = resume_manifest(output_dir) if output_dir.exists() else None
        hold_for_resume(_prev_manifest, output_dir)
        manifest = create_manifest(self.settings.project_name, __version__)

        # ── Stage 1: Ingest ──────────────────────────────────────
        # Runs before the spinner — ingest is fast (directory scan) and
        # the session-count guard needs terminal input if triggered.
        mark_stage_running(manifest, STAGE_INGEST)
        t0 = time.perf_counter()
        declined: list[SkippedFile] = []
        sessions = ingest(
            input_dir, declined, order_by_start=_may_order_by_start(output_dir)
        )
        # Formats we never offered are left alone, not refused: counted here,
        # named only in the log (`split_left_alone`).
        declined, left_alone = split_left_alone(declined)
        if not sessions:
            # A failed run, as `run_transcription_only` has it: returning an
            # empty result ended "Done" with an empty report (R116). The files
            # it declined are named first, in the files bucket too (R119's twin).
            self._record_ingest_outcome([], declined, left_alone=left_alone)
            if not declined:  # else the failure line says it, after the list (#81)
                console.print("[red]No supported files found.[/red]")
            raise PipelineAbandonedError(
                cause=Cause(
                    category=CauseCategoryEnum.MISSING_INPUT,
                    message=_nothing_found_line(
                        declined, "No supported files found in input directory."
                    ),
                    stage="s01_ingest",
                ),
                summary=self._summary,
            )
        # Sticky ids: a session keeps its number across runs, so a recording
        # older than the ones already analysed cannot renumber them.
        session_registry = SessionRegistry.load(output_dir)
        # The registry may fetch an unseen cloud placeholder only because
        # transcription would fetch it anyway.
        sessions = session_registry.apply(
            sessions, input_dir, fetch=not self.settings.skip_transcription,
        )
        # An analysed session keeps the files it was analysed from (#129):
        # before anything dates, counts, fingerprints or reads them.
        _unconfirmed = _set_aside_late_files(
            sessions, _prev_manifest, input_dir, session_registry,
            fresh_start=fresh_start,
        )
        session_registry.settle_starts(sessions, input_dir)
        session_registry.save()
        # What the Sessions lens shows from the first second of a first
        # analysis: every session, with whatever ingest knows about it.
        from bristlenose.readable_chain import write_ingest_facts

        write_ingest_facts(output_dir, sessions)

        ingest_elapsed = time.perf_counter() - t0

        # ── Print found-sessions line, then ingest checkmark ──
        console.print(
            f"  [dim]{count_noun(len(sessions), 'session')} in {input_dir.resolve().name}/[/dim]\n",
        )
        type_counts = Counter(
            f.file_type.value for s in sessions for f in _transcribed_files(s)
        )
        type_parts = [f"{n} {t}" for t, n in type_counts.most_common()]
        _print_step(
            f"Ingested {count_noun(len(sessions), 'session')} ({', '.join(type_parts)})",
            ingest_elapsed,
        )
        mark_stage_complete(manifest, STAGE_INGEST)
        write_manifest(manifest, output_dir)

        with console.status("", spinner="dots") as status:
            status.renderable.frames = [" " + f for f in status.renderable.frames]

            # ── Time estimate ────────────────────────────────────────
            from bristlenose.timing import (
                STAGE_CLUSTER,
                STAGE_PII,
                STAGE_QUOTES,
                STAGE_RENDER,
                STAGE_SPEAKERS,
                STAGE_TOPICS,
                STAGE_TRANSCRIBE,
                PipelineEvent,
                StageActual,
            )

            total_audio_mins = sum(
                (f.duration_seconds or 0) for s in sessions for f in _transcribed_files(s)
            ) / 60.0

            _est = None
            if self._estimator is not None:
                from bristlenose.discussion.guide import NO_GUIDE_SHA, find_guide

                _guide = find_guide(input_dir) if self.settings.discussion_lens else None
                _est = self._estimator.initial_estimate(
                    total_audio_mins, len(sessions),
                    skip_transcription=self.settings.skip_transcription,
                    pii_enabled=self.settings.pii_enabled,
                    discussion_enabled=self.settings.discussion_lens,
                    likely_cached=_likely_cached_stages(
                        _prev_manifest, {s.session_id for s in sessions},
                        guide_sha=_guide.sha if _guide else NO_GUIDE_SHA,
                        pii_enabled=self.settings.pii_enabled,
                        discussion_enabled=self.settings.discussion_lens,
                    ),
                )
                if _est is not None:
                    self._emit(PipelineEvent(
                        kind="estimate", estimate=_est,
                    ))
                    self._last_eta_remaining = _est.total_seconds
                    self._last_predicted_total = _est.total_seconds
                    self._emit_progress(
                        predicted_total_seconds=_est.total_seconds,
                        eta_remaining_seconds=_est.total_seconds,
                    )

            _stage_actuals: dict[str, StageActual] = {}
            _n_sessions = float(len(sessions))

            # ── Front-loaded preflights ──────────────────────────────
            # All user-interactive prompts (and any native subprocess
            # output — `brew install`, HF Hub progress) fire here, in
            # one block, after ingest and before any further stage
            # runs. The closing "No more questions" line guarantees no
            # later stage will pause to ask anything. See
            # docs/design-cli-just-works.md → "Front-load the entire
            # decision tree".
            _needs_ffmpeg = any(
                f.file_type == FileType.VIDEO and not s.has_existing_transcript
                for s in sessions for f in _transcribed_files(s)
            )
            if _needs_ffmpeg:
                from bristlenose.preflight.ffmpeg import preflight_ffmpeg
                preflight_ffmpeg(
                    console=console,
                    status=status,
                    allow_install=not self.settings.no_fetch,
                )

            _needs_whisper = (
                not self.settings.skip_transcription
                and any(not s.has_existing_transcript for s in sessions)
                and not self._apple_speech_run()
            )
            if _needs_whisper:
                from bristlenose.preflight.whisper import preflight_whisper
                preflight_whisper(
                    settings=self.settings,
                    console=console,
                    status=status,
                    allow_fetch=not self.settings.no_fetch,
                    on_download_progress=self._on_model_download_progress,
                )
                self._end_model_download()

            # Closing line — guarantees no further prompt this run.
            from bristlenose.i18n import t as _i18n_t
            _suffix = f" {_est.range_str} to your report." if _est is not None else ""
            _closing = _i18n_t(
                "preflight.closing.no_more_questions",
                estimate_suffix=_suffix,
            )
            console.print()
            console.print("  " + _closing)
            console.print()

            # ── Stage 2: Extract audio from video ────────────────────
            mark_stage_running(manifest, STAGE_EXTRACT_AUDIO)
            status.update("[dim]Extracting audio...[/dim]")
            t0 = time.perf_counter()
            # Temp files go in .bristlenose/temp/
            temp_dir = output_dir / ".bristlenose" / "temp"
            temp_dir.mkdir(parents=True, exist_ok=True)
            # ── Intermediate directory for cached JSON ────────────────
            intermediate = output_dir / ".bristlenose" / "intermediate"
            _ss_path = intermediate / "session_segments.json"
            # Per session: what ITS transcription was computed from, so the
            # per-session resume below can keep the sessions whose files did
            # not change and redo only the ones whose did — a transcript
            # dropped beside an analysed video, a parser bump.
            # With the older spellings of the same thing, for a manifest
            # written before transcription was keyed by content.
            _tx_session_fps, _tx_session_fps_legacy = _transcription_fingerprints(
                sessions, input_dir, session_registry,
            )
            # A session the transcription cache will serve is not decoded: on
            # iCloud a decode is a download, and until 12 Oct 2026 every run
            # re-decoded every video whatever the cache held. Anything the
            # cache then turns out not to hold is extracted on demand just
            # before Whisper (`_ensure_audio`), so skipping here can never
            # lose a session.
            _cached_before_decode = (
                fresh_session_ids(
                    _prev_manifest, _M_STAGE_TRANSCRIBE, _tx_session_fps,
                    accept=_tx_session_fps_legacy,
                )
                if _ss_path.exists() else set()
            )
            _to_decode = [s for s in sessions if s.session_id not in _cached_before_decode]
            await self._extract_audio_or_abandon(_to_decode, temp_dir)
            if _any_recording(sessions):  # a transcript-only folder has no audio to extract
                _print_step(
                    f"Extracted audio from {count_noun(len(_to_decode), 'session')}"
                    + (
                        f" ({count_noun(len(_cached_before_decode), 'session')} cached)"
                        if _cached_before_decode else ""
                    ),
                    time.perf_counter() - t0,
                )
            self._record_ingest_outcome(
                sessions, declined, elapsed_s=ingest_elapsed, left_alone=left_alone
            )
            mark_stage_complete(manifest, STAGE_EXTRACT_AUDIO)
            write_manifest(manifest, output_dir)

            # ── Stages 3-5: Parse existing transcripts + Transcribe ──
            _source_paths = [f.path for s in sessions for f in s.files]
            _tx_input_hashes = {
                "source_files": hash_file_metadata(_source_paths, relative_to=input_dir),
            }
            if any(s.has_existing_transcript for s in sessions):
                # The parser is an input to any session read from a transcript
                # file. Folded into the existing value rather than added as a
                # key so that a parser fix REACHES a project that has one
                # (`_inputs_changed` tolerates a new key; it does not tolerate a
                # changed value), while a Whisper-only project's record is
                # untouched by it.
                _tx_input_hashes["source_files"] = hash_bytes(
                    f"{_tx_input_hashes['source_files']}|parser={_transcript_parser_version()}"
                    .encode()
                )
            if self.settings.skip_transcription:
                # A run that skipped Whisper left its recordings untranscribed
                # and unrecorded. Watched only when on, so the next run without
                # it reads as changed inputs and transcribes them, rather than
                # verify the stage and call every recording silent; a project
                # never run with it keeps its record as it is.
                _tx_input_hashes["skip_transcription"] = "on"
            # Outer-scope defaults — both branches below populate these.
            # ``_transcribe_elapsed`` stays None on full-cache-hit (stage
            # didn't run this invocation; ``duration_ms`` reflects only
            # work this run actually did, per the contract).
            _fresh_transcript_outcome = StageOutcome()
            # The progressive run's per-session chain (readable_chain.py);
            # stages 5b and 6 pick up what it did.
            _chain: ReadableChain | None = None
            _transcribe_elapsed: float | None = None
            _ss_verified = _is_stage_verified(
                _prev_manifest, _M_STAGE_TRANSCRIBE, [_ss_path],
                current_input_hashes=_tx_input_hashes,
            )
            # Sessions the stage verified but the file does not hold: on inputs
            # it has just proved unchanged, retries, not new.
            _left_tx_sids: set[str] = set()
            # Recordings a --skip-transcription run left alone: not attempted,
            # so neither transcribed nor silent (decision #74).
            _skipped_tx_sids: set[str] = set()
            if _ss_verified:
                import json as _json

                # Unreadable, or not segments: the per-session path below
                # discards it and transcribes again, as a corrupt file.
                _ss_raw = _read_session_segments(_ss_path)
                # A session the file does not hold, on a stage verified whole,
                # was lost by an earlier run (recorded complete) or left by a
                # skip-transcription run before the stage watched skip (never
                # recorded; a FAILED record would not verify). The per-session
                # path below transcribes it rather than report it as silent;
                # after that it is held, or recorded FAILED.
                _left_tx_sids = {s.session_id for s in sessions} - set(_ss_raw or ())
                _ss_verified = _ss_raw is not None and not _left_tx_sids
            if _ss_verified and _ss_raw is not None:
                session_segments = _ss_raw
                total_segments = sum(len(s) for s in session_segments.values())
                _print_cached_step(
                    f"{_transcribed_verb(sessions)} {count_noun(len(sessions), 'session')}"
                    f" ({count_noun(total_segments, 'segment')})",
                )
                # The stage-level hash has just proved every input unchanged:
                # carry the per-session records into this run's manifest with
                # their current fingerprints. Without this a full-cache run
                # wrote a record with no sessions, and the next change
                # recomputed everything.
                carry_forward_sessions(
                    manifest, _prev_manifest, _M_STAGE_TRANSCRIBE,
                    set(session_segments), _tx_session_fps,
                )
            else:
                import json as _json

                self._stage_runs(STAGE_TRANSCRIBE)
                # Per-session resume: keep the sessions whose fingerprint still
                # matches and only transcribe the rest.
                _cached_tx_sids = fresh_session_ids(
                    _prev_manifest, _M_STAGE_TRANSCRIBE, _tx_session_fps,
                    accept=_tx_session_fps_legacy,
                )
                _cached_segments: dict[str, list[TranscriptSegment]] = {}
                if _cached_tx_sids and _ss_path.exists():
                    _ss_raw = _read_session_segments(_ss_path)
                    if _ss_raw is None:
                        # Corrupt/truncated cache (e.g. power loss mid-write):
                        # drop the cached set so every session is re-transcribed
                        # rather than silently skipped from _remaining_sessions.
                        _cached_tx_sids = set()
                    else:
                        _cached_segments = {
                            sid: segs for sid, segs in _ss_raw.items()
                            if sid in _cached_tx_sids
                        }
                # Cached means served: a session recorded complete that the
                # file does not hold (or no file at all) is transcribed, not
                # reported as a recording with no speech, as transcribe does.
                _lost_tx_sids = _cached_tx_sids - set(_cached_segments)
                _cached_tx_sids = set(_cached_segments)

                _remaining_sessions = [
                    s for s in sessions
                    if s.session_id not in _cached_tx_sids
                ]
                # #129's fallback, said where the read is decided.
                _say_read_unconfirmed(
                    _unconfirmed, {s.session_id for s in _remaining_sessions},
                )

                # A retry is not a new interview (_retried_transcription_sids).
                _retried_tx_sids = _retried_transcription_sids(
                    _prev_manifest, _lost_tx_sids | _left_tx_sids,
                )
                _new_tx_sessions = [
                    s for s in _remaining_sessions if s.session_id not in _retried_tx_sids
                ]
                if _cached_tx_sids and _new_tx_sessions:
                    # Incremental add: new sessions on top of an already-
                    # analysed corpus. Drives the desktop "+N new sessions"
                    # post-completion delta. reflow_scope is conservative —
                    # added material may reshuffle downstream section/theme
                    # membership, so the UX holds (restructure) until the
                    # persistence layer can prove a run purely additive.
                    self._summary.new_sessions = len(_new_tx_sessions)
                    self._summary.reflow_scope = ReflowScopeEnum.RESTRUCTURE

                mark_stage_running(manifest, _M_STAGE_TRANSCRIBE)
                # Carry forward the still-fresh session records only.
                carry_forward_sessions(
                    manifest, _prev_manifest, _M_STAGE_TRANSCRIBE,
                    _cached_tx_sids, _tx_session_fps,
                )

                # Whisper preflight is front-loaded (runs right after
                # ingest), so by the time we hit transcribe stage 5 the
                # model is guaranteed to be cached (or the pipeline
                # already aborted with the banner).

                status.update("[dim]Transcribing...[/dim]")
                t0 = time.perf_counter()

                if _remaining_sessions:
                    # Stage 2 skipped what the cache promised; a session the
                    # cache then failed to serve is decoded now.
                    await self._ensure_audio(_remaining_sessions, temp_dir)

                    def _on_transcribe_progress(
                        current: int, total: int,
                    ) -> None:
                        word = "file" if total == 1 else "files"
                        status.update(
                            f"[dim]Transcribing..."
                            f" ({current}/{total} {word})[/dim]"
                        )
                        self._emit_progress(
                            stage=STAGE_TRANSCRIBE,
                            sessions_complete=current,
                            sessions_total=total,
                            sessions_new=len(_remaining_sessions),
                            sessions_cached=len(_cached_tx_sids),
                            stage_fraction=(current / total if total else None),
                        )

                    def _on_transcribe_segment(
                        file_index: int, file_total: int,
                        seconds_done: float, file_seconds: float,
                    ) -> None:
                        # Within-file heartbeat (faster-whisper only; mlx is a
                        # single blocking call). stage_fraction is the whole
                        # transcription-stage 0..1: completed files plus this
                        # file's audio fraction.
                        file_frac = (
                            seconds_done / file_seconds if file_seconds else 0.0
                        )
                        file_frac = max(0.0, min(1.0, file_frac))
                        stage_frac = (
                            (file_index - 1 + file_frac) / file_total
                            if file_total else None
                        )
                        self._emit_progress(
                            stage=STAGE_TRANSCRIBE,
                            sessions_complete=file_index - 1,
                            sessions_total=file_total,
                            sessions_new=len(_remaining_sessions),
                            sessions_cached=len(_cached_tx_sids),
                            stage_fraction=stage_frac,
                        )

                    if not _cached_tx_sids:
                        # Codes fold in session order across the whole study, so
                        # the chain runs only when every session is this run's.
                        _chain = self._readable_chain(
                            _remaining_sessions,
                            prev_manifest=_prev_manifest,
                            manifest=manifest,
                            output_dir=output_dir,
                            input_dir=input_dir,
                            registry=session_registry,
                            tx_fingerprints=_tx_session_fps,
                            segments_path=_ss_path,
                            status=status,
                        )
                    _fresh_segments, _fresh_transcript_outcome = (
                        await self._gather_all_segments(
                            _remaining_sessions,
                            on_progress=_on_transcribe_progress,
                            on_segment=_on_transcribe_segment,
                            on_session=_chain.offer if _chain is not None else None,
                            quality_output_dir=output_dir,
                        )
                    )
                    if _chain is not None:
                        _chain.stop()  # every session was offered; nothing should be left
                    # A recording stage 2 (or `_ensure_audio`) could not read in
                    # time produced nothing and raised nothing that reached
                    # here: without this it would read as silent (NO_SPEECH),
                    # be recorded complete, and never be tried again.
                    _fresh_transcript_outcome = _with_cloud_fetch_failures(
                        _fresh_transcript_outcome, _remaining_sessions,
                    )
                    # A session whose transcription FAILED is not complete: its
                    # record would make the next run serve the empty result from
                    # the cache instead of trying again. That made a failed
                    # Whisper session permanent until 18 Oct 2026, and it is
                    # what lets a deferred session (Apple's model, wrong
                    # language) be transcribed by Whisper on the next run.
                    _tx_failed = {
                        f.session_id for f in _fresh_transcript_outcome.failed
                        if f.session_id is not None
                    }
                    for sid in _fresh_segments:
                        # Judged by how the session ended, not by whether a
                        # failure names it: an unreadable .docx beside a
                        # recording Whisper transcribed, or beside a .vtt that
                        # read, is a complete session. Recorded failed, it was
                        # transcribed again on every run.
                        if sid in _tx_failed and not _fresh_segments[sid]:
                            # FAILED, not absent: absence derives COMPLETE and
                            # caches the stage whole (`mark_session_failed`).
                            mark_session_failed(manifest, _M_STAGE_TRANSCRIBE, sid)
                            continue
                        _engine, _engine_model = self._transcription_engines.get(
                            sid, (None, None),
                        )
                        mark_session_complete(
                            manifest, _M_STAGE_TRANSCRIBE, sid,
                            input_hash=_tx_session_fps.get(sid),
                            engine=_engine, engine_model=_engine_model,
                        )
                    # A session whose only transcript failed to parse produced
                    # nothing, so the loop above never saw it. Unrecorded, the
                    # stage verified whole next run and said "no speech" for it.
                    for sid in sorted(_tx_failed - set(_fresh_segments)):
                        mark_session_failed(manifest, _M_STAGE_TRANSCRIBE, sid)
                else:
                    _fresh_segments = {}
                    _fresh_transcript_outcome = StageOutcome()

                session_segments = {**_cached_segments, **_fresh_segments}

                # Write intermediate JSON for resume
                if self.settings.write_intermediate:
                    intermediate.mkdir(parents=True, exist_ok=True)
                    _ss_data = {
                        sid: [seg.model_dump(mode="json") for seg in segs]
                        for sid, segs in session_segments.items()
                    }
                    _ss_path.write_text(
                        _json.dumps(_ss_data, indent=2), encoding="utf-8",
                    )

                if self.settings.skip_transcription:
                    # A recording with no words because it was never sent to
                    # Whisper; one that failed (a cloud fetch) says so instead.
                    _tx_failed_sids = {
                        f.session_id for f in _fresh_transcript_outcome.failed
                    }
                    _skipped_tx_sids = {
                        s.session_id for s in sessions
                        if _has_recording(s)
                        and s.session_id not in _tx_failed_sids
                        and not session_segments.get(s.session_id)
                    }
                    # Not transcribed is not new yet: the next plain run adds it.
                    _new_tx_sessions = [
                        s for s in _new_tx_sessions if s.session_id not in _skipped_tx_sids
                    ]
                    if self._summary.new_sessions is not None:
                        self._summary.new_sessions = len(_new_tx_sessions) or None
                        if not _new_tx_sessions:
                            self._summary.reflow_scope = None
                _tx_sessions = [s for s in sessions if s.session_id not in _skipped_tx_sids]
                total_segments = sum(
                    len(s) for s in session_segments.values()
                )
                total_audio = sum(
                    f.duration_seconds or 0
                    for s in _tx_sessions for f in _transcribed_files(s)
                )
                audio_str = (
                    _format_duration(total_audio) if total_audio else ""
                )
                # New as the summary counts it: a retry is not a new session.
                _n_new_tx = len(_new_tx_sessions)
                if _cached_segments and _n_new_tx:
                    msg = (
                        f"{_transcribed_verb(_tx_sessions)} {count_noun(len(_tx_sessions), 'session')}"
                        f" ({count_noun(total_segments, 'segment')},"
                        f" {count_noun(_n_new_tx, 'new session')})"
                    )
                else:
                    msg = (
                        f"{_transcribed_verb(_tx_sessions)} {count_noun(len(_tx_sessions), 'session')}"
                        f" ({count_noun(total_segments, 'segment')}"
                    )
                    if audio_str:
                        msg += f", {audio_str} audio"
                    msg += ")"
                # The readable chain worked inside this window, mostly alongside
                # Whisper; only the time it held transcription up comes off, and
                # its speaker time is the speakers stage's (line and estimates).
                _transcribe_elapsed = time.perf_counter() - t0 - (
                    self._transcription_held if _chain is not None else 0.0
                )
                if _tx_sessions:
                    _print_step(msg, _transcribe_elapsed)
                if _skipped_tx_sids:
                    _print_stage(
                        f"{count_noun(len(_skipped_tx_sids), 'recording')} not transcribed"
                        " (--skip-transcription)",
                        MessageKind.SKIPPED,
                    )
                _stage_actuals[STAGE_TRANSCRIBE] = StageActual(
                    elapsed=_transcribe_elapsed,
                    input_size=total_audio_mins,
                )
                self._emit_remaining(STAGE_TRANSCRIBE, _transcribe_elapsed)
            _tx_hash = hash_bytes(_ss_path.read_bytes()) if _ss_path.exists() else None
            mark_stage_complete(
                manifest, _M_STAGE_TRANSCRIBE,
                content_hash=_tx_hash,
                input_hashes=_tx_input_hashes,
            )
            write_manifest(manifest, output_dir)

            # ── Transcript outcome rollup + abandon check ──────────────
            # Success semantics: a session is "succeeded" when transcription
            # did NOT record a StageFailure for it. Whisper returning zero
            # segments on legitimate silent input is a success (Pass 3 lock);
            # only a real exception in the transcribe stage routes through
            # `_fresh_transcript_outcome.failed`. The previous predicate
            # `session_segments.get(sid)` was value-truthy and fired the
            # abandon check on every silent recording — false-positive
            # abandons. Drive the predicate off the explicit failure list
            # instead.
            _failed_sids = {
                f.session_id for f in _fresh_transcript_outcome.failed
                if f.session_id is not None
            }
            # A session that raised nothing and produced no words is neither a
            # success nor a reason to abandon — it is an *outcome*, and it has
            # to be stated. Counting it as a success is how fifteen sessions
            # disappeared between `transcripts: 57/57` and `topics: 42/42` on
            # the torture corpus while the summary reported zero failures: the
            # researcher saw gaps in the session numbering and had nothing
            # anywhere telling them which files, or why. Silently dropped is
            # outcome 3 in docs/design-analysis-lifecycle.md §5.1 — the classic
            # failure this whole surface exists to end.
            #
            # The comment above records why `succeeded` was moved off
            # `session_segments` in the first place: doing it naively fired the
            # abandon check on every silent recording. That fix is preserved —
            # these are excluded from `succeeded` **and** from the abandon
            # predicate below.
            _refused_sids = _refused_recording_sids(sessions, session_segments, _failed_sids)
            _silent_sids = {
                s.session_id for s in sessions
                if s.session_id not in _failed_sids
                and s.session_id not in _skipped_tx_sids
                and s.session_id not in _refused_sids
                and not session_segments.get(s.session_id)
            }
            _silent_failures = [
                refusal_stage_failure(
                    source_file=next((f.path.name for f in s.files), s.session_id),
                    reason=UnusableReason.NO_SPEECH,
                    stage="s05_transcribe",
                    session_id=s.session_id,
                )
                for s in sessions if s.session_id in _silent_sids
            ]
            _succeeded_sids = [
                s.session_id for s in sessions
                if s.session_id not in _failed_sids
                and s.session_id not in _silent_sids
                and s.session_id not in _skipped_tx_sids
                and s.session_id not in _refused_sids
            ]
            self._summary.transcripts = StageOutcome(
                attempted=len(sessions) - len(_skipped_tx_sids | _refused_sids),
                succeeded=len(_succeeded_sids),
                failed=list(_fresh_transcript_outcome.failed) + _silent_failures,
                duration_ms=(
                    int(_transcribe_elapsed * 1000)
                    if _transcribe_elapsed is not None else None
                ),
            )
            # Abandon only when nothing came back at all. A run of entirely
            # silent recordings is a *stated* outcome, not a crash — the
            # researcher gets a report saying so rather than an abandoned run.
            # A session deferred to Whisper (Apple's model, the wrong language)
            # is the same kind of outcome: stated, retryable, and no reason to
            # throw away a run whose only recording is waiting for a download.
            _deferred_sids = {
                f.session_id for f in _fresh_transcript_outcome.failed
                if f.cause.category == CauseCategoryEnum.DEFERRED
            }
            # …but only when nothing else failed: one deferral must not hide a
            # run whose every other session failed for real.
            _only_deferred = bool(_deferred_sids) and all(
                f.cause.category == CauseCategoryEnum.DEFERRED
                for f in _fresh_transcript_outcome.failed
            )
            if (
                self._summary.transcripts.attempted > 0
                and self._summary.transcripts.succeeded == 0
                and not _silent_sids
                # Left by choice (--skip-transcription), like a silent one: a
                # stated outcome, not a reason to throw the run away (#74).
                and not _skipped_tx_sids
                and not _only_deferred
            ):
                raise PipelineAbandonedError(
                    cause=_dominant_cause(
                        self._summary.transcripts.failed,
                        default_category=CauseCategoryEnum.WHISPER,
                        message="All sessions failed to transcribe.",
                    ),
                    summary=self._summary,
                )

            # ── Cost estimate before LLM stages ──────────────────────
            from bristlenose.llm.pricing import (
                estimate_pipeline_cost,
                session_length_tokens,
            )

            # The sessions the LLM stages will work on, not every session in the study (N170).
            _ids_to_price = session_ids_still_to_analyse(
                _prev_manifest, [s.session_id for s in sessions],
            )
            _n_to_price = len(_ids_to_price)
            # Priced by length: a two-minute interview is not a fifty-minute one.
            _lengths = {
                sid: session_length_tokens("".join(seg.text for seg in segs))
                for sid, segs in session_segments.items()
            }
            est = estimate_pipeline_cost(
                self.settings.llm_model, _n_to_price,
                run_dir=output_dir / ".bristlenose",
                session_lengths=(
                    [_lengths[sid] for sid in _ids_to_price]
                    if all(sid in _lengths for sid in _ids_to_price) else None
                ),
                study_length=sum(_lengths.values()),
            )
            if est is not None:
                console.print(
                    f"  [dim]Estimated LLM cost: ~${est:.2f}"
                    f" for {count_noun(_n_to_price, 'session')}"
                    f" ({self.settings.llm_model})[/dim]\n"
                )

            # ── Stage 5b: Speaker role identification ────────────────
            import json as _json

            _si_dir = intermediate / "speaker-info"
            llm_client: LLMClient | None = None
            concurrency = self.settings.llm_concurrency

            # Check for fully cached speaker ID stage
            _si_session_files = {
                s.session_id: _si_dir / f"{s.session_id}.json"
                for s in sessions
                if s.session_id in session_segments
            }
            _si_input_hashes = {"upstream": _tx_hash or _MISSING_HASH}
            # Per session: the segments as they enter this stage. Taken now,
            # before the cached path swaps in the role-bearing copies.
            _si_session_fps = {
                sid: _segments_fingerprint(segs) for sid, segs in session_segments.items()
            }
            # Verb-advance: both the cached and fresh paths flow from the
            # check below (no enable-gate), so this is the one site that fires
            # on every run including cache-verified / transcript-only.
            self._emit_stage_entry(STAGE_SPEAKERS)
            _si_verified = _is_speaker_stage_verified(
                _prev_manifest, STAGE_IDENTIFY_SPEAKERS, _si_session_files,
                current_input_hashes=_si_input_hashes,
            )
            _si_loaded: dict[str, tuple[list[SpeakerInfo], list[TranscriptSegment]]] = {}
            all_speaker_infos: dict[str, list[SpeakerInfo]] = {}
            if _si_verified:
                # Load all cached speaker info + segments with roles
                for s in sessions:
                    sid = s.session_id
                    if sid not in session_segments:
                        continue
                    _si_read = _read_speaker_cache(_si_dir / f"{sid}.json")
                    if _si_read is None:
                        # Passed its hash check and still unreadable: the
                        # per-session path below identifies it again.
                        _si_verified = False
                        break
                    _si_loaded[sid] = _si_read
            if _si_verified:
                for sid, (_si_infos, _si_segs) in _si_loaded.items():
                    all_speaker_infos[sid] = _si_infos
                    # Restore segments with speaker roles
                    session_segments[sid] = _si_segs
                _print_cached_step("Identified speakers")
                carry_forward_sessions(
                    manifest, _prev_manifest, STAGE_IDENTIFY_SPEAKERS,
                    set(session_segments), _si_session_fps,
                )
            else:
                self._stage_runs(STAGE_SPEAKERS)
                # Per-session resume: keep the sessions whose segments are
                # unchanged and only run the LLM on the rest.
                _cached_si_sids = fresh_session_ids(
                    _prev_manifest, STAGE_IDENTIFY_SPEAKERS, _si_session_fps,
                )
                # Sessions the readable chain identified during transcription,
                # whose segments are still the ones it saw: loaded from the
                # speaker cache it wrote, exactly as a resume would.
                _chain_si_sids = {
                    sid for sid, fp in (_chain.identified.items() if _chain else ())
                    if _si_session_fps.get(sid) == fp
                }
                _cached_si_sids |= _chain_si_sids
                all_speaker_infos = {}
                if _cached_si_sids and _si_dir.is_dir():
                    _usable_si_sids: set[str] = set()
                    for sid in _cached_si_sids:
                        _si_read = _read_speaker_cache(_si_dir / f"{sid}.json")
                        if _si_read is None:
                            # Missing, corrupt (e.g. power loss mid-write) or
                            # the wrong shape: leave this sid out of the cached
                            # set so it falls into _remaining_si_sids and is
                            # recomputed, rather than silently dropped.
                            continue
                        _usable_si_sids.add(sid)
                        # Restore segments with speaker roles
                        all_speaker_infos[sid], session_segments[sid] = _si_read
                    _cached_si_sids = _usable_si_sids

                _remaining_si_sids = {
                    sid for sid in session_segments
                    if sid not in _cached_si_sids
                }
                # The voice pass listens to the recording; a session stage 2
                # left undecoded because its transcription was cached gets
                # its audio here, so a re-identified speaker is still voiced.
                await self._ensure_audio(
                    [s for s in sessions if s.session_id in _remaining_si_sids], temp_dir,
                )

                # The chain's records carry its provider, model and cache hash;
                # `mark_stage_running` replaces the stage record, so keep them.
                _si_before = manifest.stages.get(STAGE_IDENTIFY_SPEAKERS)
                _chain_si_records = {
                    sid: rec
                    for sid, rec in ((_si_before.sessions or {}) if _si_before else {}).items()
                    if sid in _chain_si_sids and sid in _cached_si_sids
                }
                mark_stage_running(manifest, STAGE_IDENTIFY_SPEAKERS)
                # Carry forward the still-fresh session records only.
                carry_forward_sessions(
                    manifest, _prev_manifest, STAGE_IDENTIFY_SPEAKERS,
                    _cached_si_sids, _si_session_fps,
                )
                _si_now = manifest.stages[STAGE_IDENTIFY_SPEAKERS]
                if _chain_si_records and _si_now.sessions is not None:
                    _si_now.sessions.update(_chain_si_records)

                status.update("[dim]Identifying speakers...[/dim]")
                t0 = time.perf_counter()
                if _chain is not None:
                    _speakers = _chain.speaker_pass
                else:
                    from bristlenose.speaker_pass import SpeakerPass

                    _speakers = SpeakerPass(
                        self.settings, LLMClient(self.settings),
                        {s.session_id: s.audio_path for s in sessions},
                        warn=_print_warn, status=status.update,
                    )
                llm_client = _speakers.llm_client  # type: ignore[assignment]
                _speaker_errors = _speakers.errors
                _split_records = _speakers.split_records
                if _chain_si_sids and not _remaining_si_sids:
                    # The chain identified every session during transcription.
                    # Say so with this stage's own pair, or the Mac row keeps
                    # transcription's count under "Identifying speakers".
                    _n_chain = len(_chain_si_sids)
                    self._on_session_progress(
                        STAGE_SPEAKERS, status, "Identifying speakers",
                        remaining=_n_chain, cached=len(_cached_si_sids) - _n_chain,
                    )(_n_chain, _n_chain)

                if _remaining_si_sids:
                    # One session's passes run end to end (speaker_pass.py);
                    # sessions run concurrently behind its semaphores.
                    _si_done = 0
                    _si_progress = self._on_session_progress(
                        STAGE_SPEAKERS, status, "Identifying speakers",
                        remaining=len(_remaining_si_sids),
                        cached=len(_cached_si_sids),
                    )

                    async def _identify_counted(
                        sid: str, segments: list[TranscriptSegment],
                    ) -> tuple[str, list[SpeakerInfo]]:
                        # `finally`, so a handled failure still advances the
                        # count — the session is done being attempted either
                        # way, and a counter that stalls on the one that failed
                        # is worse than none.
                        nonlocal _si_done
                        try:
                            return sid, await _speakers.run(sid, segments)
                        finally:
                            _si_done += 1
                            _si_progress(_si_done, len(_remaining_si_sids))

                    _results_5b = await asyncio.gather(*(
                        _identify_counted(sid, session_segments[sid])
                        for sid in sorted(_remaining_si_sids)
                    ))
                    for sid, infos in _results_5b:
                        all_speaker_infos[sid] = infos
                        if sid in _speakers.failed:
                            # Its heuristic roles stand for this run; recorded
                            # failed so the next run asks again (R97).
                            mark_session_failed(
                                manifest, STAGE_IDENTIFY_SPEAKERS, sid,
                                provider=self.settings.llm_provider,
                                model=reported_model(self.settings),
                            )
                            continue
                        mark_session_complete(
                            manifest, STAGE_IDENTIFY_SPEAKERS, sid,
                            provider=self.settings.llm_provider,
                            model=reported_model(self.settings),
                            input_hash=_si_session_fps.get(sid),
                        )

                    # Write speaker info cache for fresh sessions
                    if self.settings.write_intermediate:
                        from bristlenose.readable_chain import speaker_cache_bytes

                        _si_dir.mkdir(parents=True, exist_ok=True)
                        for sid in _remaining_si_sids:
                            _si_bytes = speaker_cache_bytes(
                                all_speaker_infos.get(sid, []),
                                session_segments[sid],
                                _split_records.get(sid),
                            )
                            (_si_dir / f"{sid}.json").write_bytes(_si_bytes)
                            # Update session record with content hash
                            _si_rec = manifest.stages.get(
                                STAGE_IDENTIFY_SPEAKERS,
                            )
                            if (
                                _si_rec
                                and _si_rec.sessions
                                and sid in _si_rec.sessions
                            ):
                                _si_rec.sessions[sid].content_hash = (
                                    hash_bytes(_si_bytes)
                                )

                _speakers_elapsed = time.perf_counter() - t0 + (
                    _chain.seconds if _chain is not None else 0.0
                )
                # The chain's sessions are this run's work, done earlier.
                _n_new_si = len(_remaining_si_sids | _chain_si_sids)
                _only_cached_si = _cached_si_sids - _chain_si_sids
                _n_voice = sum(
                    1 for r in _split_records.values() if r.get("method") == "voice+text"
                )
                # Counts this run's sessions only; cached ones keep their own
                # record in the speaker cache.
                _detail = [
                    f"{_n_new_si} new sessions" if _only_cached_si and _n_new_si else "",
                    (f"voice-checked: {_n_voice} of the new" if _only_cached_si
                     else f"voice-checked: {count_noun(_n_voice, 'session')}") if _n_voice else "",
                ]
                _detail_s = ", ".join(d for d in _detail if d)
                _print_step(
                    f"Identified speakers ({_detail_s})" if _detail_s else "Identified speakers",
                    _speakers_elapsed,
                )
                _stage_actuals[STAGE_SPEAKERS] = StageActual(
                    elapsed=_speakers_elapsed, input_size=_n_sessions,
                )
                self._emit_remaining(STAGE_SPEAKERS, _speakers_elapsed)
                _voice_failed = [
                    (sid, str(r.get("reason", ""))) for sid, r in sorted(_split_records.items())
                    if str(r.get("reason", "")).startswith("voice pass failed")
                ]
                if _voice_failed:
                    _print_warn(
                        f"Voice pass failed for {count_noun(len(_voice_failed), 'session')}; "
                        "they keep the text split"
                    )
                    _print_warn(rich_escape(f"{_voice_failed[0][0]}: {_voice_failed[0][1]}"))
                if _speaker_errors:
                    _print_warn(
                        *_short_reason(
                            _speaker_errors, self.settings.llm_provider,
                        )
                    )

            # assign_speaker_codes() always re-runs — global numbering, kept
            # stable by the registry: a known speaker keeps their code, and a
            # new participant is numbered after every code ever handed out.
            _dropped_pins: list[str] = []
            all_label_code_maps = _assign_session_codes(
                sessions, session_segments, session_registry, _dropped_pins,
            )
            session_registry.save()
            if _dropped_pins:
                # A role a person set (§J7 R3) whose speaker no longer holds the
                # same turns: said, not applied to someone else.
                _print_warn(
                    f"A speaker role you set no longer matches its speaker's turns, so it "
                    f"was not applied: {', '.join(_dropped_pins)}. Check the speakers "
                    "in those sessions."
                )

            mark_stage_complete(
                manifest, STAGE_IDENTIFY_SPEAKERS,
                input_hashes=_si_input_hashes,
            )
            write_manifest(manifest, output_dir)

            # ── Stage 6: Merge and write raw transcripts ─────────────
            mark_stage_running(manifest, STAGE_MERGE_TRANSCRIPT)
            status.update("[dim]Merging transcripts...[/dim]")
            t0 = time.perf_counter()
            raw_dir = output_dir / "transcripts-raw"
            # Sessions served from the transcription cache were not detected
            # this run; their language is in the header the previous run
            # wrote, which this stage is about to overwrite.
            self._recover_languages(raw_dir, session_segments)
            # Before the files are rewritten: a session keeps the paragraphs
            # its splits and joins were made against. The readable chain read
            # this before it wrote any file; reading it now would see its files.
            sentence_paragraphs = (
                _chain.sentence_paragraphs if _chain is not None else
                sentence_paragraph_sessions(
                    raw_dir, [s.session_id for s in sessions],
                    analysed=(
                        get_completed_session_ids(_prev_manifest, STAGE_TOPIC_SEGMENTATION)
                        | get_completed_session_ids(_prev_manifest, STAGE_QUOTE_EXTRACTION)
                    ),
                )
            )
            transcripts = merge_transcripts(
                sessions, session_segments, input_dir,
                session_languages=self._detected_languages,
                pinned_languages=self._pinned_languages,
                sentence_paragraphs=sentence_paragraphs,
            )
            write_raw_transcripts(
                transcripts, raw_dir, sentence_paragraphs=sentence_paragraphs,
            )
            write_raw_transcripts_md(
                transcripts, raw_dir, sentence_paragraphs=sentence_paragraphs,
            )
            # Feed the desktop shoal animation a sample of real transcript words.
            shoal_feed.emit_words(
                output_dir, (seg.text for t in transcripts for seg in t.segments)
            )
            _print_step("Merged transcripts", time.perf_counter() - t0)
            # Per session, as the readable chain records it: the server imports
            # a session whose transcript the manifest calls merged. Never under
            # redaction — these files are the unredacted ones, and a session is
            # readable only once it is redacted (the chain is off for the same
            # reason). The server would show them for the rest of the run.
            if not self.settings.pii_enabled:
                for t in transcripts:
                    mark_session_complete(manifest, STAGE_MERGE_TRANSCRIPT, t.session_id)
            mark_stage_complete(manifest, STAGE_MERGE_TRANSCRIPT)
            write_manifest(manifest, output_dir)

            # ── Stage 7: PII removal ────────────────────────────────
            if self.settings.pii_enabled:
                mark_stage_running(manifest, STAGE_PII_REMOVAL)
                self._emit_stage_entry(STAGE_PII)
                status.update("[dim]Removing PII...[/dim]")
                t0 = time.perf_counter()

                # The same per-unit progress shape transcription uses, and for
                # the same reason: redaction is a per-transcript loop that can
                # run for minutes, so without it both surfaces sit frozen on
                # the bare verb. On the Mac it was worse than frozen —
                # `RunProgressMath.apply` overwrites the session pair only on an
                # event that carries one, so the row showed transcription's
                # finished "8 of 8" beside "Redacting personal information" and
                # read as already complete.
                #
                # `count_noun` rather than the sibling's hand-rolled
                # `"file" if total == 1 else "files"`: it already carries the
                # number, so f"{current}/{count_noun(total, 'transcript')}"
                # composes to the identical "2/8 transcripts" shape while
                # honouring the house plural rule. Don't "fix" it back.
                def _on_pii_progress(current: int, total: int) -> None:
                    status.update(
                        f"[dim]Removing PII..."
                        f" ({current}/{count_noun(total, 'transcript')})[/dim]"
                    )
                    self._emit_progress(
                        stage=STAGE_PII,
                        sessions_complete=current,
                        sessions_total=total,
                        stage_fraction=(current / total if total else None),
                    )

                try:
                    clean_transcripts, pii_redactions = remove_pii(
                        transcripts, self.settings, status=status,
                        on_progress=_on_pii_progress,
                    )
                except Exception as exc:
                    # ABANDON, never continue — and note this differs on purpose
                    # from every sibling stage. s08/s09/s10/s11 record a failure
                    # and carry on, because a partial analysis is still worth
                    # something. Redaction is not like that: the researcher
                    # asked for it, and continuing would send unredacted
                    # participant speech to the language model and into the
                    # report. There is no partial success to preserve, so the
                    # predicate is "any failure", not the usual
                    # "every attempt failed".
                    #
                    # Until 12 Sep 2026 this block had no handler at all. That
                    # was fail-stop by accident — the raise escaped to the run
                    # terminus, so nothing analysed unredacted text — but it
                    # arrived as an unclassified crash the project row could not
                    # render, reading to the researcher as "the app broke"
                    # rather than "your redaction did not run".
                    #
                    # `_build_cause`, NOT `categorise_exception`: the latter puts
                    # `str(exc)` in `cause.message`, and spaCy raises E064/E085
                    # with the *looked-up token* interpolated — a transcript word
                    # — which would then be persisted to pipeline-events.jsonl, a
                    # named re-identification surface.
                    from bristlenose.run_lifecycle import _build_cause

                    cause = _build_cause(exc, stage="pii_removal")
                    raise PipelineAbandonedError(
                        cause=cause, summary=self._summary
                    ) from exc
                cooked_dir = output_dir / "transcripts-cooked"
                write_cooked_transcripts(clean_transcripts, cooked_dir)
                write_cooked_transcripts_md(clean_transcripts, cooked_dir)
                write_pii_summary(pii_redactions, output_dir)
                _pii_elapsed = time.perf_counter() - t0
                _print_step(
                    f"Redacted PII ({count_noun(len(pii_redactions), 'entity')})",
                    _pii_elapsed,
                )
                # Same two calls every sibling makes: the estimator learns this
                # stage's rate, and the sidebar ETA/ring advance past it.
                _stage_actuals[STAGE_PII] = StageActual(
                    elapsed=_pii_elapsed, input_size=_n_sessions,
                )
                self._emit_remaining(STAGE_PII, _pii_elapsed)
                # Per session, so the server can import the redacted transcripts
                # of a first analysis (docs/design-progressive-lenses.md,
                # Phase 2): while this stage record exists, readable means redacted.
                for t in clean_transcripts:
                    mark_session_complete(manifest, STAGE_PII_REMOVAL, t.session_id)
                mark_stage_complete(manifest, STAGE_PII_REMOVAL)
                write_manifest(manifest, output_dir)
                # The chain is off under redaction, so this is where a first
                # analysis's sessions become readable: say so, as the chain
                # does, or the Mac's shoal covers a report the server is serving.
                _rendered = (
                    _prev_manifest.stages.get(_M_STAGE_RENDER) if _prev_manifest else None
                )
                if _rendered is None or _rendered.status != StageStatus.COMPLETE:
                    self._sessions_readable = max(
                        self._sessions_readable, len(clean_transcripts),
                    )
                    self._emit_progress(sessions_readable=self._sessions_readable)
            else:
                # Redaction is off, so any transcripts-cooked/ on disk is from
                # an earlier run — and stage 6 has just rewritten
                # transcripts-raw/ a few lines above, so those cooked files are
                # already stale against it. Clear them.
                #
                # This is not tidiness. THREE readers infer "is this project
                # redacted?" from "does transcripts-cooked/ exist?" — the serve
                # importer's `_find_transcripts_dir`, `run_render_only`'s
                # coverage loader, and the word-timing guard in the importer.
                # Leaving a stale directory made two of them build the report
                # from the OLD redacted text with any newly-added session
                # silently absent (measured 13 Sep 2026: 2 cooked files read, 3
                # raw files current). Deleting it here makes their inference
                # *true* rather than teaching each of them to ask the manifest.
                #
                # pii_summary.txt goes with it: it lists every original PII
                # value with timecodes, so once the redacted transcripts it
                # describes are gone it audits nothing and is simply a
                # concentrated re-identification key left in the project.
                #
                # No confirmation, on the house rule that a confirm is for a
                # real loss: the action that regenerates these is switching
                # redaction back on and re-analysing, which is exactly what
                # someone who wanted them would do. transcripts-raw/ is
                # untouched either way (D4 — redaction protects the onward
                # artefact, not the disk).
                _discard_stale_redaction(output_dir)

                # Pass through without PII removal
                clean_transcripts = [_passthrough_clean(t) for t in transcripts]

            # ── Stage 8: Topic segmentation ──────────────────────────
            # The chain's topics and quotes (Phase 3) for the sessions it made
            # readable: wait for the ones still running, then take each whose
            # transcript is the one stage 8 sees, as the per-session resume does.
            _analysis = _chain.analysis if _chain is not None else None
            _seg_errors: list[str] = []
            _tb_path = intermediate / "topic_boundaries.json"
            # Outer-scope defaults — both branches below populate. Cache-hit
            # branch treats every cached topic-map as attempted+succeeded;
            # per-session branch only counts truly cached items here, and
            # combines with `_seg_outcome` from the fresh call below.
            _seg_outcome = StageOutcome()
            _cached_topic_count = 0
            _topics_elapsed: float | None = None
            # Track both upstream transcript hash and PII config — toggling
            # --redact-pii changes the transcript content that topics see.
            _topic_input_hashes = {
                "upstream": _tx_hash or _MISSING_HASH,
                "pii_enabled": str(self.settings.pii_enabled),
            }
            # Per session: the transcript as this stage sees it (text, roles,
            # codes — redacted when redaction is on).
            _topic_session_fps = {
                t.session_id: _transcript_fingerprint(t) for t in clean_transcripts
            }
            # The same transcripts as files, as `analyze` reads them: a session
            # `analyze` analysed from an unedited file keeps its topics.
            _analyzed_file_hashes = _transcript_file_hashes(
                output_dir / ("transcripts-cooked" if self.settings.pii_enabled
                              else "transcripts-raw"),
                _topic_session_fps,
            )
            _topic_file_fps = {
                sid: _transcript_file_fingerprint(h) for sid, h in _analyzed_file_hashes.items()
            }
            self._emit_stage_entry(STAGE_TOPICS)
            if _analysis is not None:
                # After the entry, so the row says topics while the last
                # sessions' calls finish.
                await _analysis.finish()
            if _is_stage_verified(
                _prev_manifest, STAGE_TOPIC_SEGMENTATION, [_tb_path],
                current_input_hashes=_topic_input_hashes,
            ):
                import json as _json

                topic_maps = [
                    SessionTopicMap.model_validate(obj)
                    for obj in _json.loads(_tb_path.read_text(encoding="utf-8"))
                ]
                total_boundaries = sum(len(m.boundaries) for m in topic_maps)
                _cached_topic_count = len(topic_maps)
                _print_cached_step(
                    f"Segmented {count_noun(total_boundaries, 'topic boundary')}",
                )
                carry_forward_sessions(
                    manifest, _prev_manifest, STAGE_TOPIC_SEGMENTATION,
                    {tm.session_id for tm in topic_maps}, _topic_session_fps,
                )
            else:
                self._stage_runs(STAGE_TOPICS)
                # Per-session resume: keep the sessions whose transcript is
                # unchanged and only run the LLM on the rest.
                _cached_topic_sids = fresh_session_ids(
                    _prev_manifest, STAGE_TOPIC_SEGMENTATION, _topic_session_fps,
                    accept=_topic_file_fps,
                )
                _cached_topic_maps: list[SessionTopicMap] = []
                if _cached_topic_sids and _tb_path.exists():
                    _tb_raw = _load_cached_json(_tb_path)
                    if _tb_raw is None:
                        # Corrupt/truncated cache (e.g. power loss mid-write):
                        # recompute every session rather than drop them.
                        _cached_topic_sids = set()
                    else:
                        _cached_topic_maps = [
                            SessionTopicMap.model_validate(obj)
                            for obj in _tb_raw
                            if obj.get("session_id") in _cached_topic_sids
                        ]

                _chain_topic_fps = {
                    sid: fp for sid, (_tm, fp) in (
                        _analysis.topic_maps.items() if _analysis is not None else ()
                    )
                    if sid not in _cached_topic_sids and _topic_session_fps.get(sid) == fp
                }
                _cached_topic_maps += [
                    _analysis.topic_maps[t.session_id][0] for t in clean_transcripts
                    if _analysis is not None and t.session_id in _chain_topic_fps
                ]
                _cached_topic_sids = set(_cached_topic_sids) | set(_chain_topic_fps)
                _cached_topic_count = len(_cached_topic_maps)
                _remaining_transcripts = [
                    t for t in clean_transcripts
                    if t.session_id not in _cached_topic_sids
                ]

                mark_stage_running(manifest, STAGE_TOPIC_SEGMENTATION)
                # Carry forward the still-fresh session records only.
                carry_forward_sessions(
                    manifest, _prev_manifest, STAGE_TOPIC_SEGMENTATION,
                    _cached_topic_sids - set(_chain_topic_fps), _topic_session_fps,
                )
                # The chain's sessions are this run's work, done earlier.
                for sid, fp in _chain_topic_fps.items():
                    mark_session_complete(
                        manifest, STAGE_TOPIC_SEGMENTATION, sid,
                        provider=self.settings.llm_provider,
                        model=reported_model(self.settings), input_hash=fp,
                    )

                status.update("[dim]Segmenting topics...[/dim]")
                t0 = time.perf_counter()
                _topics_progress = self._on_session_progress(
                    STAGE_TOPICS, status, "Segmenting topics",
                    remaining=len(_remaining_transcripts),
                    cached=_cached_topic_count - len(_chain_topic_fps),
                    done_early=len(_chain_topic_fps),
                )
                if _chain_topic_fps:
                    # Say what the chain finished, or the row keeps the previous
                    # stage's count until the first remaining session is done.
                    _topics_progress(0, len(_remaining_transcripts))
                if _remaining_transcripts:
                    if llm_client is None:
                        llm_client = LLMClient(self.settings)
                    with _llm_telemetry.stage("s08_topic_segmentation"):
                        _fresh_topic_maps, _seg_outcome = await segment_topics(
                            _remaining_transcripts, llm_client,
                            concurrency=concurrency, errors=_seg_errors,
                            on_progress=_topics_progress,
                        )
                    # Record per-session completion only for sessions whose
                    # boundaries were actually produced — a skip-after-failure
                    # entry returns an empty SessionTopicMap that is NOT a
                    # success. See _record_session_outcomes.
                    _record_session_outcomes(
                        manifest, STAGE_TOPIC_SEGMENTATION,
                        [tm.session_id for tm in _fresh_topic_maps],
                        _seg_outcome,
                        provider=self.settings.llm_provider,
                        model=reported_model(self.settings),
                        input_hashes=_topic_session_fps,
                    )
                else:
                    _fresh_topic_maps = []

                topic_maps = _cached_topic_maps + _fresh_topic_maps

                # Feed the shoal the section/topic labels as they resolve.
                shoal_feed.emit_themes(
                    output_dir, (b.topic_label for tm in topic_maps for b in tm.boundaries)
                )

                if self.settings.write_intermediate:
                    write_intermediate_json(
                        topic_maps, "topic_boundaries.json", output_dir,
                        self.settings.project_name,
                    )
                total_boundaries = sum(len(m.boundaries) for m in topic_maps)
                # The chain's topic calls are this stage's time, spent earlier.
                _topics_elapsed = time.perf_counter() - t0 + (
                    _analysis.topic_seconds if _analysis is not None else 0.0
                )

                # The chain's sessions are this run's work, not cached.
                _n_new = len(_remaining_transcripts) + len(_chain_topic_fps)
                if _cached_topic_count - len(_chain_topic_fps) and _n_new:
                    _msg_8 = (
                        f"Segmented {count_noun(total_boundaries, 'topic boundary')}"
                        f" ({count_noun(_n_new, 'new session')})"
                    )
                else:
                    _msg_8 = f"Segmented {count_noun(total_boundaries, 'topic boundary')}"
                if _seg_errors and total_boundaries == 0:
                    _print_error_step(_msg_8, _topics_elapsed)
                elif _seg_errors:
                    _print_warn_step(_msg_8, _topics_elapsed)
                else:
                    _print_step(_msg_8, _topics_elapsed)

                _stage_actuals[STAGE_TOPICS] = StageActual(
                    elapsed=_topics_elapsed, input_size=_n_sessions,
                )
                self._emit_remaining(STAGE_TOPICS, _topics_elapsed)
                if _seg_errors:
                    _print_warn(*_short_reason(_seg_errors, self.settings.llm_provider))

            # ── Topic outcome rollup + abandon check ────────────────────
            # MUST run BEFORE mark_stage_complete: writing the manifest
            # before raising would poison the cache (empty
            # topic_boundaries.json reads back as "stage already done") and
            # downstream stages run on zero topic data, producing an empty
            # report on every subsequent run.
            self._summary.topics = StageOutcome(
                attempted=_cached_topic_count + _seg_outcome.attempted,
                succeeded=_cached_topic_count + _seg_outcome.succeeded,
                failed=list(_seg_outcome.failed),
                duration_ms=(
                    int(_topics_elapsed * 1000)
                    if _topics_elapsed is not None else None
                ),
            )
            if (
                self._summary.topics.attempted > 0
                and self._summary.topics.succeeded == 0
            ):
                raise PipelineAbandonedError(
                    cause=_dominant_cause(
                        self._summary.topics.failed,
                        default_category=CauseCategoryEnum.UNKNOWN,
                        message="All topic segmentation calls failed.",
                    ),
                    summary=self._summary,
                )

            _tb_hash = (
                hash_bytes(_tb_path.read_bytes()) if _tb_path.exists() else None
            )
            mark_stage_complete(
                manifest, STAGE_TOPIC_SEGMENTATION,
                content_hash=_tb_hash,
                input_hashes=_topic_input_hashes,
                output_path=_tb_path,
            )
            write_manifest(manifest, output_dir)

            # ── Stage 9: Quote extraction ────────────────────────────
            _quote_errors: list[str] = []
            _quote_drops: dict[str, int] = {}
            #: Left out by an EARLIER run, read back from the manifest for sessions served
            #: from cache. Printed so a resume still says it, but never counted as this
            #: run's warning: otherwise one salvaged quote would hold the study at "Done
            #: with warnings" on every unchanged re-run, with nothing the researcher can do.
            _cached_quote_drops: dict[str, int] = {}
            #: Sessions with few quotes for their length, over the whole study (cached
            #: ones too: the median needs them all). Every one is printed under the
            #: step; only those extracted by THIS run reach "Done with warnings", for
            #: the reason given for `_cached_quote_drops` above.
            _thin_q: list[str] = []
            _thin_q_fresh: list[str] = []
            _eq_path = intermediate / "extracted_quotes.json"
            # Quotes depend on the transcripts as well as the topic map. With
            # only the map watched, a changed transcript whose boundaries came
            # back identical served the OLD quotes (measured: stale quotes).
            _topic_maps_by_sid = {tm.session_id: tm for tm in topic_maps}
            _quote_session_fps = {
                t.session_id: _transcript_fingerprint(
                    t,
                    _json_dumps_sorted(
                        _topic_maps_by_sid[t.session_id].model_dump(mode="json")
                    ) if t.session_id in _topic_maps_by_sid else "",
                )
                for t in clean_transcripts
            }
            _quote_file_fps = {
                sid: _transcript_file_fingerprint(
                    h,
                    _json_dumps_sorted(_topic_maps_by_sid[sid].model_dump(mode="json"))
                    if sid in _topic_maps_by_sid else "",
                )
                for sid, h in _analyzed_file_hashes.items()
            }
            _qe_input_hashes = {
                "upstream": _tb_hash or _MISSING_HASH,
                "transcripts": hash_bytes(
                    "|".join(f"{sid}={fp}" for sid, fp in sorted(_topic_session_fps.items()))
                    .encode("utf-8")
                ),
            }
            # Outer-scope defaults — both branches below populate these.
            # `_cached_q_count` carries the number of SESSIONS whose quotes came
            # from cache (full-cache-hit branch: all of them; per-session branch:
            # some). The rollup below treats them as successes so cache-hit runs
            # report attempted == succeeded. Sessions, not quotes: the bucket's
            # unit is the session, and a full cache hit counted quotes, so a
            # study with fewer quotes than sessions read "2 of 3 sessions
            # analysed" on an unchanged re-run (decision #134 review).
            _fresh_quote_outcome = StageOutcome()
            _cached_q_count = 0
            _quotes_elapsed: float | None = None
            self._emit_stage_entry(STAGE_QUOTES)
            if _is_stage_verified(
                _prev_manifest, STAGE_QUOTE_EXTRACTION, [_eq_path],
                current_input_hashes=_qe_input_hashes,
            ):
                import json as _json

                all_quotes = [
                    ExtractedQuote.model_validate(obj)
                    for obj in _json.loads(_eq_path.read_text(encoding="utf-8"))
                ]
                # Full cache hit: every session's quotes were loaded from
                # disk. Count the sessions as both attempted and succeeded so
                # the rollup tells the truth ("all cached, all good").
                _cached_q_count = len(clean_transcripts)
                _print_cached_step(f"Extracted {count_noun(len(all_quotes), 'quote')}")
                carry_forward_sessions(
                    manifest, _prev_manifest, STAGE_QUOTE_EXTRACTION,
                    {t.session_id for t in clean_transcripts}, _quote_session_fps,
                )
                # What the run that did the extraction said (owner call 48).
                _cached_quote_drops.update(quotes_left_out_by_session(
                    _prev_manifest, STAGE_QUOTE_EXTRACTION,
                    {t.session_id for t in clean_transcripts},
                ))
                if _left_out_line := _quote_shortfall(StageOutcome(), _cached_quote_drops)[1]:
                    _print_warn(_left_out_line)
                _thin_q = _thin_sessions(all_quotes, clean_transcripts)
                if _thin_q:
                    _print_warn(f"Few quotes from {_session_list(_thin_q)}")
            else:
                self._stage_runs(STAGE_QUOTES)
                # Per-session resume: keep the sessions whose transcript and
                # topic map are unchanged and only run the LLM on the rest.
                _cached_quote_sids = fresh_session_ids(
                    _prev_manifest, STAGE_QUOTE_EXTRACTION, _quote_session_fps,
                    accept=_quote_file_fps,
                )
                _cached_quotes: list[ExtractedQuote] = []
                if _cached_quote_sids and _eq_path.exists():
                    _eq_raw = _load_cached_json(_eq_path)
                    if _eq_raw is None:
                        # Corrupt/truncated cache (e.g. power loss mid-write):
                        # recompute every session rather than drop them.
                        _cached_quote_sids = set()
                    else:
                        _cached_quotes = [
                            ExtractedQuote.model_validate(obj)
                            for obj in _eq_raw
                            if obj.get("session_id") in _cached_quote_sids
                        ]
                _chain_quote_fps = {
                    sid: fp for sid, (_qs, fp) in (
                        _analysis.quotes.items() if _analysis is not None else ()
                    )
                    if sid not in _cached_quote_sids and _quote_session_fps.get(sid) == fp
                }
                _cached_quotes += [
                    q for t in clean_transcripts if t.session_id in _chain_quote_fps
                    for q in (_analysis.quotes[t.session_id][0] if _analysis else [])
                ]
                _cached_quote_sids = set(_cached_quote_sids) | set(_chain_quote_fps)
                if _analysis is not None:
                    _quote_drops.update({
                        sid: n for sid, n in _analysis.quote_drops.items()
                        if sid in _chain_quote_fps
                    })
                # A session served from the cache was salvaged by an earlier run;
                # that run said so, and this one must not read as if nothing was left
                # out (owner call 48).
                _cached_quote_drops.update(quotes_left_out_by_session(
                    _prev_manifest, STAGE_QUOTE_EXTRACTION,
                    _cached_quote_sids - set(_chain_quote_fps),
                ))
                _cached_q_count = len(_cached_quote_sids)

                _remaining_transcripts_q = [
                    t for t in clean_transcripts
                    if t.session_id not in _cached_quote_sids
                ]
                _remaining_topic_maps = [
                    tm for tm in topic_maps
                    if tm.session_id not in _cached_quote_sids
                ]

                mark_stage_running(manifest, STAGE_QUOTE_EXTRACTION)
                # Carry forward the still-fresh session records only.
                carry_forward_sessions(
                    manifest, _prev_manifest, STAGE_QUOTE_EXTRACTION,
                    _cached_quote_sids - set(_chain_quote_fps), _quote_session_fps,
                )
                for sid, fp in _chain_quote_fps.items():
                    mark_session_complete(
                        manifest, STAGE_QUOTE_EXTRACTION, sid,
                        provider=self.settings.llm_provider,
                        model=reported_model(self.settings), input_hash=fp,
                        left_out=_quote_drops.get(sid),
                    )

                status.update("[dim]Extracting quotes...[/dim]")
                t0 = time.perf_counter()
                _quotes_progress = self._on_session_progress(
                    STAGE_QUOTES, status, "Extracting quotes",
                    remaining=len(_remaining_transcripts_q),
                    cached=len(_cached_quote_sids) - len(_chain_quote_fps),
                    done_early=len(_chain_quote_fps),
                )
                if _chain_quote_fps:
                    _quotes_progress(0, len(_remaining_transcripts_q))

                if _remaining_transcripts_q:
                    if llm_client is None:
                        llm_client = LLMClient(self.settings)
                    _delivered_quotes: list[ExtractedQuote] = []

                    def _deliver_quotes(sid: str, quotes: list[ExtractedQuote]) -> None:
                        # Each session's quotes as it finishes: the file first,
                        # then the record that says they are there. The server
                        # imports them during a first analysis (Phase 2), and a
                        # run that stops here resumes from them.
                        if not self.settings.write_intermediate:
                            return
                        _delivered_quotes.extend(quotes)
                        write_intermediate_json(
                            _cached_quotes + _delivered_quotes, "extracted_quotes.json",
                            output_dir, self.settings.project_name,
                        )
                        mark_session_complete(
                            manifest, STAGE_QUOTE_EXTRACTION, sid,
                            provider=self.settings.llm_provider,
                            model=reported_model(self.settings),
                            input_hash=_quote_session_fps.get(sid),
                            left_out=_quote_drops.get(sid),
                        )
                        write_manifest(manifest, output_dir)

                    with _llm_telemetry.stage("s09_quote_extraction"):
                        _fresh_quotes, _fresh_quote_outcome = await extract_quotes(
                            _remaining_transcripts_q,
                            _remaining_topic_maps,
                            llm_client,
                            min_quote_words=self.settings.min_quote_words,
                            concurrency=concurrency,
                            errors=_quote_errors,
                            dropped=_quote_drops,
                            on_progress=_quotes_progress,
                            on_session_done=_deliver_quotes,
                        )
                    # Record per-session completion only for sessions that
                    # actually produced quotes — same rule as s08 above, and
                    # the case that was missing it until 11 Sep 2026. See
                    # _record_session_outcomes.
                    _record_session_outcomes(
                        manifest, STAGE_QUOTE_EXTRACTION,
                        [t.session_id for t in _remaining_transcripts_q],
                        _fresh_quote_outcome,
                        provider=self.settings.llm_provider,
                        model=reported_model(self.settings),
                        input_hashes=_quote_session_fps,
                        left_out=_quote_drops,
                    )
                else:
                    _fresh_quotes = []

                all_quotes = _cached_quotes + _fresh_quotes

                # Feed the shoal short sentiment-tagged fragments from the quotes.
                shoal_feed.emit_sentiment(
                    output_dir,
                    ((q.text, q.sentiment.value if q.sentiment else None) for q in all_quotes),
                )

                if self.settings.write_intermediate:
                    write_intermediate_json(
                        all_quotes, "extracted_quotes.json", output_dir,
                        self.settings.project_name,
                    )
                _quotes_elapsed = time.perf_counter() - t0 + (
                    _analysis.quote_seconds if _analysis is not None else 0.0
                )

                _n_new_q = len(_remaining_transcripts_q) + len(_chain_quote_fps)
                if len(_cached_quote_sids) - len(_chain_quote_fps) and _n_new_q:
                    _msg_9 = (
                        f"Extracted {count_noun(len(all_quotes), 'quote')}"
                        f" ({count_noun(_n_new_q, 'new session')})"
                    )
                else:
                    _msg_9 = f"Extracted {count_noun(len(all_quotes), 'quote')}"
                _thin_q = _thin_sessions(
                    all_quotes, clean_transcripts,
                    (f.session_id for f in _fresh_quote_outcome.failed if f.session_id),
                )
                _fresh_q_sids = {t.session_id for t in _remaining_transcripts_q} | set(
                    _chain_quote_fps
                )
                _thin_q_fresh = [sid for sid in _thin_q if sid in _fresh_q_sids]
                if _quote_errors and len(all_quotes) == 0:
                    _print_error_step(_msg_9, _quotes_elapsed)
                elif _quote_errors or _quote_drops or _thin_q_fresh:
                    _print_warn_step(_msg_9, _quotes_elapsed)
                else:
                    _print_step(_msg_9, _quotes_elapsed)

                _stage_actuals[STAGE_QUOTES] = StageActual(
                    elapsed=_quotes_elapsed, input_size=_n_sessions,
                )
                self._emit_remaining(STAGE_QUOTES, _quotes_elapsed)
                _print_quote_shortfall(
                    _fresh_quote_outcome, {**_cached_quote_drops, **_quote_drops},
                    _quote_errors, self.settings.llm_provider,
                )
                if _thin_q:
                    _print_warn(f"Few quotes from {_session_list(_thin_q)}")
            # ── Quote outcome rollup + abandon check ───────────────────
            # MUST run BEFORE mark_stage_complete: if we mark the stage
            # complete first and then raise, the manifest poisons the next
            # run's cache (empty extracted_quotes.json reads back as
            # "stage already done"). Order is non-negotiable — A4 fix #1.
            #
            # Each transcript that reached s09 is one attempt. Cached
            # quotes from prior runs count as successes. If every quote
            # extraction call failed, abandon: a report with no quotes is
            # the symptom we're guarding against.
            self._summary.quotes = StageOutcome(
                attempted=_cached_q_count + _fresh_quote_outcome.attempted,
                succeeded=_cached_q_count + _fresh_quote_outcome.succeeded,
                failed=list(_fresh_quote_outcome.failed),
                duration_ms=(
                    int(_quotes_elapsed * 1000)
                    if _quotes_elapsed is not None else None
                ),
            )
            # This run's drops only (a session served from cache was said at its own
            # run): the Mac reads it to say "Done with warnings", as the CLI does.
            self._summary.quotes_left_out = {
                sid: n for sid, n in _quote_drops.items() if n
            } or None
            if (
                self._summary.quotes.attempted > 0
                and self._summary.quotes.succeeded == 0
            ):
                raise PipelineAbandonedError(
                    cause=_dominant_cause(
                        self._summary.quotes.failed,
                        default_category=CauseCategoryEnum.UNKNOWN,
                        message="All quote extraction calls failed.",
                    ),
                    summary=self._summary,
                )

            _eq_hash = (
                hash_bytes(_eq_path.read_bytes()) if _eq_path.exists() else None
            )
            mark_stage_complete(
                manifest, STAGE_QUOTE_EXTRACTION,
                content_hash=_eq_hash,
                input_hashes=_qe_input_hashes,
                output_path=_eq_path,
            )
            write_manifest(manifest, output_dir)

            # ── Stages 10+11: Cluster by screen + thematic grouping ──
            _sc_path = intermediate / "screen_clusters.json"
            _tg_path = intermediate / "theme_groups.json"
            _cg_input_hashes = {"upstream": _eq_hash or _MISSING_HASH}
            # Defaults — populated by either branch below. Cache hit treats
            # both stages as one attempt + one success each (the cached
            # result IS the success). Fresh path captures real outcomes.
            _cluster_outcome = StageOutcome()
            _theme_outcome = StageOutcome()
            _cluster_elapsed: float | None = None
            self._emit_stage_entry(STAGE_CLUSTER)
            if _is_stage_verified(
                _prev_manifest, STAGE_CLUSTER_AND_GROUP,
                [_sc_path, _tg_path],
                current_input_hashes=_cg_input_hashes,
            ):
                import json as _json

                screen_clusters = [
                    ScreenCluster.model_validate(obj)
                    for obj in _json.loads(_sc_path.read_text(encoding="utf-8"))
                ]
                theme_groups = [
                    ThemeGroup.model_validate(obj)
                    for obj in _json.loads(_tg_path.read_text(encoding="utf-8"))
                ]
                _cluster_outcome = StageOutcome(attempted=1, succeeded=1)
                _theme_outcome = StageOutcome(attempted=1, succeeded=1)
                _print_cached_step(
                    f"Clustered {count_noun(len(screen_clusters), 'screen')}"
                    f" · Grouped {count_noun(len(theme_groups), 'theme')}",
                )
            else:
                self._stage_runs(STAGE_CLUSTER)
                mark_stage_running(manifest, STAGE_CLUSTER_AND_GROUP)
                status.update("[dim]Clustering and grouping...[/dim]")
                t0 = time.perf_counter()
                # Lazily, as topics and quotes do: when both were served from
                # cache, no client exists yet (a stage retried after a call
                # failed, or a cluster file that no longer matches its hash).
                if llm_client is None:
                    llm_client = LLMClient(self.settings)
                _client_cg = llm_client

                async def _run_clustering() -> tuple[list[ScreenCluster], StageOutcome]:
                    with _llm_telemetry.stage("s10_quote_clustering"):
                        return await cluster_by_screen(all_quotes, _client_cg)

                async def _run_grouping() -> tuple[list[ThemeGroup], StageOutcome]:
                    with _llm_telemetry.stage("s11_thematic_grouping"):
                        return await group_by_theme(all_quotes, _client_cg)

                _clustering, _grouping = await asyncio.gather(
                    _run_clustering(), _run_grouping(),
                )
                screen_clusters, _cluster_outcome = _clustering
                theme_groups, _theme_outcome = _grouping
                if self.settings.write_intermediate:
                    write_intermediate_json(
                        screen_clusters, "screen_clusters.json", output_dir,
                        self.settings.project_name,
                    )
                    write_intermediate_json(
                        theme_groups, "theme_groups.json", output_dir,
                        self.settings.project_name,
                    )
                _cluster_elapsed = time.perf_counter() - t0
                _print_step(
                    f"Clustered {count_noun(len(screen_clusters), 'screen')}"
                    f" · Grouped {count_noun(len(theme_groups), 'theme')}",
                    _cluster_elapsed,
                )
                _stage_actuals[STAGE_CLUSTER] = StageActual(
                    elapsed=_cluster_elapsed, input_size=_n_sessions,
                )
                self._emit_remaining(STAGE_CLUSTER, _cluster_elapsed)

            # ── Cluster+group outcome rollup + abandon check ────────────
            # MUST run BEFORE mark_stage_complete (cache-poisoning guard).
            # Pass 3 flips this from soft to hard: a fallback-clustered
            # report that LOOKS real is worse than honest abandon. Fallback
            # output still flows to render so partial state survives, but
            # the orchestrator reads outcome.succeeded and abandons when
            # both stages' LLM calls failed.
            self._summary.themes = StageOutcome(
                attempted=_cluster_outcome.attempted + _theme_outcome.attempted,
                succeeded=_cluster_outcome.succeeded + _theme_outcome.succeeded,
                failed=list(_cluster_outcome.failed) + list(_theme_outcome.failed),
                duration_ms=(
                    int(_cluster_elapsed * 1000)
                    if _cluster_elapsed is not None else None
                ),
            )
            if (
                self._summary.themes.attempted > 0
                and self._summary.themes.succeeded == 0
            ):
                raise PipelineAbandonedError(
                    cause=_dominant_cause(
                        self._summary.themes.failed,
                        default_category=CauseCategoryEnum.UNKNOWN,
                        message="All cluster and group calls failed.",
                    ),
                    summary=self._summary,
                )

            # Hash both output files; combine into a single stage hash
            _cg_parts: list[bytes] = []
            if _sc_path.exists():
                _cg_parts.append(_sc_path.read_bytes())
            if _tg_path.exists():
                _cg_parts.append(_tg_path.read_bytes())
            _cg_hash = hash_bytes(b"".join(_cg_parts)) if _cg_parts else None
            # One call of the two failed: its fallback is on disk for the
            # report, and the record is PARTIAL so the next run makes both
            # calls again rather than serve the fallback from cache (R30 Q3).
            mark_stage_complete(
                manifest, STAGE_CLUSTER_AND_GROUP,
                content_hash=_cg_hash,
                input_hashes=_cg_input_hashes,
                partial=bool(self._summary.themes.failed),
            )
            write_manifest(manifest, output_dir)

            # ── Discussion lens (switch: discussion_lens) ──────────────
            _discussion_elapsed = await self._run_discussion(
                clean_transcripts, all_quotes, input_dir, output_dir,
                llm_client, manifest, _prev_manifest,
            )
            if _discussion_elapsed is not None:
                from bristlenose.timing import STAGE_DISCUSSION as _T_STAGE_DISCUSSION

                _stage_actuals[_T_STAGE_DISCUSSION] = StageActual(
                    elapsed=_discussion_elapsed, input_size=_n_sessions,
                )

            # ── People file ───────────────────────────────────────────
            # Timed as render, with the scene colours below: the tail between
            # grouping and the report used to belong to no stage, so the
            # estimate never counted it and the ring sat through it (R27).
            # Render is unconditional (no cached branch, no _emit_remaining),
            # so this entry-emit is the only event that advances the verb to
            # "Rendering". ETA is the one carried from the last stage that
            # reported its completion (grouping, or discussion when on). The
            # manifest says the same from here, so the two records agree.
            mark_stage_running(manifest, _M_STAGE_RENDER)
            self._emit_stage_entry(STAGE_RENDER)
            t0 = time.perf_counter()
            status.update("[dim]Updating people file...[/dim]")
            from bristlenose.people import (
                auto_populate_names,
                build_display_name_map,
                compute_participant_stats,
                extract_names_from_labels,
                merge_people,
                read_people_file,
                session_speaker_names,
                session_speaker_stats,
                suggest_short_names,
                write_people_file,
                write_session_speakers,
            )

            existing_people, people_unreadable = read_people_file(output_dir)
            if people_unreadable is not None:
                self._note_warning(
                    RunWarning(kind="people_file", reason="unreadable", line=people_unreadable.line)
                )
                _print_warn(rich_escape(people_unreadable.message()))
            computed_stats = compute_participant_stats(sessions, transcripts)
            people = merge_people(existing_people, computed_stats)

            # Auto-populate names from speaker labels and LLM extraction. A
            # name the platform wrote (Teams, Meet, Zoom, a .docx export) is
            # the record; the LLM's person_name is a guess and ranks below it.
            label_names = extract_names_from_labels(transcripts)
            platform_names = extract_names_from_labels(transcripts, platform_only=True)
            pid_speaker_info: dict[str, SpeakerInfo] = {}
            for sid, infos in all_speaker_infos.items():
                label_code_map = all_label_code_maps.get(sid, {})
                for info in infos:
                    code = label_code_map.get(info.speaker_label, "")
                    if not code:
                        continue
                    if info.role == SpeakerRole.PARTICIPANT:
                        pid_speaker_info[code] = info
                    elif info.role == SpeakerRole.RESEARCHER and code.startswith("m"):
                        pid_speaker_info[code] = info
            # Never over a file that would not read: it is the researcher's
            # edit, and the line the warning names is theirs to fix (#17). Nor
            # are names filled in for it: a detected name may be the real one
            # the researcher replaced with a pseudonym, so the report shows
            # codes until the file reads again.
            if people_unreadable is None:
                auto_populate_names(
                    people, pid_speaker_info, label_names, platform_names=platform_names,
                )
                suggest_short_names(people)
                write_people_file(people, output_dir)
            # Moderator and observer codes restart per session, so the people
            # file can hold one name for all of them; serve identifies each
            # session's from this instead, and takes its stats from it.
            write_session_speakers(
                session_speaker_names(transcripts, all_speaker_infos, all_label_code_maps),
                output_dir,
                stats=session_speaker_stats(sessions, transcripts),
            )
            display_names = build_display_name_map(people)

            # Scene colour per speaker turn, for the session tapestry (utils/scene_colour.py).
            # Cosmetic like thumbnails: cached by video + turn boundaries, ~1.5 s per hour of
            # video when it does run, and a failure leaves the session without colours.
            from bristlenose.utils.scene_colour import extract_scene_colours

            try:
                extract_scene_colours(
                    sessions, transcripts,
                    output_dir / ".bristlenose" / "intermediate" / "scene-colours",
                )
            except Exception:  # noqa: BLE001 — must never fail a run
                logger.warning("Scene colours skipped", exc_info=True)

            # ── Stage 12: Render output ──────────────────────────────
            status.update("[dim]Rendering output...[/dim]")
            analysis = _compute_analysis(
                screen_clusters, theme_groups, all_quotes, sessions,
            )
            render_markdown(
                screen_clusters,
                theme_groups,
                sessions,
                self.settings.project_name,
                output_dir,
                all_quotes=all_quotes,
                display_names=display_names,
                people=people,
            )
            report_path = render_html(
                screen_clusters,
                theme_groups,
                sessions,
                self.settings.project_name,
                output_dir,
                all_quotes=all_quotes,
                color_scheme=self.settings.color_scheme,
                display_names=display_names,
                people=people,
                transcripts=transcripts,
                analysis=analysis,
            )
            remove_superseded_reports(output_dir, report_path)
            _render_elapsed = time.perf_counter() - t0
            _print_step("Rendered report", _render_elapsed)
            _stage_actuals[STAGE_RENDER] = StageActual(
                elapsed=_render_elapsed, input_size=_n_sessions,
            )
            mark_stage_complete(manifest, _M_STAGE_RENDER)
            write_manifest(manifest, output_dir)
            release_resume(output_dir)
            # The run succeeded: what it did not produce is not in the project.
            _record_and_prune(output_dir, sessions)

        elapsed = time.perf_counter() - pipeline_start

        # Record actuals for future estimates.
        if self._estimator is not None:
            self._estimator.record_run(_stage_actuals)

        # Extract root-cause error/warning for the CLI summary.
        _p_error, _p_error_link = "", ""
        _p_warning = ""
        if len(all_quotes) == 0 and (_quote_errors or _seg_errors):
            _p_error, _p_error_link = _short_reason(
                _quote_errors or _seg_errors, self.settings.llm_provider,
            )
        elif len(all_quotes) > 0 and (
            _quote_errors or _seg_errors or _quote_drops or _thin_q_fresh
        ):
            _p_warning = _summary_warning(
                _fresh_quote_outcome, _quote_drops, _quote_errors or _seg_errors,
                self.settings.llm_provider, thin=_thin_q_fresh,
            )
        _p_warning = self._end_warning(_p_error, _p_warning)

        # Delete the decorative shoal feed on success (desktop-only, best-effort).
        # A failed/abandoned run leaves it in .bristlenose/ for the next run's
        # start() to truncate — consistent with the pii_summary/llm-calls siblings.
        shoal_feed.finish(output_dir)

        return PipelineResult(
            project_name=self.settings.project_name,
            participants=sessions,
            raw_transcripts=transcripts,
            clean_transcripts=clean_transcripts,
            screen_clusters=screen_clusters,
            theme_groups=theme_groups,
            output_dir=output_dir,
            report_path=report_path,
            people=people,
            elapsed_seconds=elapsed,
            llm_input_tokens=llm_client.tracker.input_tokens if llm_client else 0,
            llm_output_tokens=llm_client.tracker.output_tokens if llm_client else 0,
            llm_calls=llm_client.tracker.calls if llm_client else 0,
            llm_cancelled_calls=llm_client.tracker.cancelled_calls if llm_client else 0,
            llm_model=reported_model(self.settings),
            llm_provider=self.settings.llm_provider,
            total_quotes=len(all_quotes),
            pipeline_error=_p_error,
            pipeline_error_link=_p_error_link,
            pipeline_warning=_p_warning,
            summary=self._summary,
        )

    @_with_cloud_budget
    async def run_transcription_only(
        self, input_dir: Path, output_dir: Path, *, reuse_transcription: bool = True,
    ) -> PipelineResult:
        """Run only ingestion and transcription (no LLM analysis).

        Useful for producing raw transcripts without needing an API key.

        ``reuse_transcription``: serve unchanged sessions from an earlier run's
        transcription. The CLI turns it off when ``--whisper-model`` or
        ``--whisper-language`` is given: the fingerprint does not carry either,
        and asking for them is asking for the recordings to be transcribed again.
        """
        import time
        from collections import Counter

        from bristlenose.stages.s01_ingest import ingest, split_left_alone
        from bristlenose.stages.s05b_identify_speakers import identify_speaker_roles_heuristic
        from bristlenose.stages.s06_merge_transcript import (
            merge_transcripts,
            sentence_paragraph_sessions,
            write_raw_transcripts,
            write_raw_transcripts_md,
        )

        pipeline_start = time.perf_counter()
        self._summary = PipelineSummary()
        output_dir.mkdir(parents=True, exist_ok=True)
        self._configure_logging(output_dir)

        # ── Stage 1: Ingest ──
        t0 = time.perf_counter()
        declined: list[SkippedFile] = []
        sessions = ingest(
            input_dir, declined, order_by_start=_may_order_by_start(output_dir)
        )
        # Formats we never offered are left alone, not refused: counted here,
        # named only in the log (`split_left_alone`).
        declined, left_alone = split_left_alone(declined)
        if not sessions:
            # Named first, in the files bucket too (R119's twin).
            self._record_ingest_outcome([], declined, left_alone=left_alone)
            if not declined:  # else the failure line says it, after the list (#81)
                console.print("[red]No supported files found.[/red]")
            raise PipelineAbandonedError(
                cause=Cause(
                    category=CauseCategoryEnum.MISSING_INPUT,
                    message=_nothing_found_line(
                        declined, "No supported files found in input directory."
                    ),
                    stage="s01_ingest",
                ),
                summary=self._summary,
            )
        session_registry = SessionRegistry.load(output_dir)
        sessions = session_registry.apply(sessions, input_dir, fetch=True)
        # A project `run` has analysed: what it read is what `transcribe`
        # reads too (#129), and the per-session cache check below relies on it.
        _prev = resume_manifest(output_dir) if output_dir.exists() else None
        # No stage-level cache here: a record that cannot vouch is read again.
        _unconfirmed = _set_aside_late_files(
            sessions, _prev, input_dir, session_registry,
        )
        session_registry.settle_starts(sessions, input_dir)
        session_registry.save()

        ingest_elapsed = time.perf_counter() - t0

        # ── Print found-sessions line, then ingest checkmark ──
        console.print(
            f"  [dim]{count_noun(len(sessions), 'session')} in {input_dir.resolve().name}/[/dim]\n",
        )
        type_counts = Counter(
            f.file_type.value for s in sessions for f in _transcribed_files(s)
        )
        type_parts = [f"{n} {t}" for t, n in type_counts.most_common()]
        _print_step(
            f"Ingested {count_noun(len(sessions), 'session')} ({', '.join(type_parts)})",
            ingest_elapsed,
        )

        # ── Transcription cache ──
        # A project `run` has transcribed: reuse its transcription for every
        # session whose inputs have not changed, the per-session check run()
        # makes, rather than send every recording through Whisper again
        # (R115). Read only: `transcribe` writes no manifest and no cache.
        # (`_prev` is read above, before the late files were set aside.)
        _ss_path = output_dir / ".bristlenose" / "intermediate" / "session_segments.json"
        _tx_fps, _tx_fps_legacy = _transcription_fingerprints(
            sessions, input_dir, session_registry,
        )
        _cached_segments: dict[str, list[TranscriptSegment]] = {}
        _cached_sids: set[str] = set()
        if reuse_transcription and _ss_path.exists():
            _cached_sids = fresh_session_ids(
                _prev, _M_STAGE_TRANSCRIBE, _tx_fps, accept=_tx_fps_legacy,
            )
            _ss_raw = _read_session_segments(_ss_path) if _cached_sids else None
            if _ss_raw is not None:
                # A session the file does not hold is transcribed, not lost.
                _cached_segments = {
                    sid: segs for sid, segs in _ss_raw.items() if sid in _cached_sids
                }
        _remaining = [s for s in sessions if s.session_id not in _cached_segments]
        # #129's fallback, said where the read is decided.
        _say_read_unconfirmed(_unconfirmed, {s.session_id for s in _remaining})
        # New as run() counts it: a retry, or a session the file lost, is not.
        _retried = _retried_transcription_sids(_prev, _cached_sids - set(_cached_segments))
        _n_new = sum(1 for s in _remaining if s.session_id not in _retried)

        with console.status("", spinner="dots") as status:
            status.renderable.frames = [" " + f for f in status.renderable.frames]

            # ── Whisper preflight ──
            # As in run(): fetch the model here, with its banner and HF's own
            # progress bars, so a first `transcribe` does not download ~1.6 GB
            # silently inside the "Transcribing..." spinner.
            _needs_whisper = (
                any(not s.has_existing_transcript for s in _remaining)
                and not self._apple_speech_run()
            )
            if _needs_whisper:
                from bristlenose.preflight.whisper import preflight_whisper
                preflight_whisper(
                    settings=self.settings,
                    console=console,
                    status=status,
                    allow_fetch=not self.settings.no_fetch,
                    on_download_progress=self._on_model_download_progress,
                )
                self._end_model_download()

            # ── Stage 2: Extract audio ──
            status.update("[dim]Extracting audio...[/dim]")
            t0 = time.perf_counter()
            temp_dir = output_dir / ".bristlenose" / "temp"
            temp_dir.mkdir(parents=True, exist_ok=True)
            await self._extract_audio_or_abandon(_remaining, temp_dir)
            if _any_recording(sessions):  # a transcript-only folder has no audio to extract
                _print_step(
                    f"Extracted audio from {count_noun(len(_remaining), 'session')}"
                    + (
                        f" ({count_noun(len(_cached_segments), 'session')} cached)"
                        if _cached_segments else ""
                    ),
                    time.perf_counter() - t0,
                )
            self._record_ingest_outcome(
                sessions, declined, elapsed_s=ingest_elapsed, left_alone=left_alone
            )

            # ── Stages 3-5: Transcribe ──
            status.update("[dim]Transcribing...[/dim]")
            t0 = time.perf_counter()

            def _on_transcribe_progress(current: int, total: int) -> None:
                word = "file" if total == 1 else "files"
                status.update(f"[dim]Transcribing... ({current}/{total} {word})[/dim]")

            if _remaining:
                _fresh_segments, _transcript_outcome_t = await self._gather_all_segments(
                    _remaining, on_progress=_on_transcribe_progress,
                    quality_output_dir=output_dir,
                )
            else:
                _fresh_segments, _transcript_outcome_t = {}, StageOutcome()
            # As run() does: a recording not downloaded in time is a retryable
            # failure, not a silent session.
            _transcript_outcome_t = _with_cloud_fetch_failures(
                _transcript_outcome_t, _remaining,
            )
            session_segments = {**_cached_segments, **_fresh_segments}
            # Mirror the run() rollup — and it must be the *post-6497711a*
            # shape, not the one this comment used to describe. Counting
            # success as "has segments" is right as far as it goes, but it
            # leaves a silent recording in no bucket at all: excluded from
            # `succeeded` because it has no words, absent from `failed`
            # because nothing raised. The researcher gets `42/57` and no
            # account anywhere of which fifteen files or why — outcome 3 in
            # docs/design-analysis-lifecycle.md §5.1, reached by a different
            # road than run()'s `57/57` but costing the same participant.
            #
            # Two things follow, both mirrored from run(): a silent session is
            # *stated* as NO_SPEECH rather than merely omitted, and it is kept
            # out of the abandon predicate — a folder of entirely silent
            # recordings is an outcome to report, not a crash.
            _failed_sids_t = {
                f.session_id for f in _transcript_outcome_t.failed
                if f.session_id is not None
            }
            _refused_sids_t = _refused_recording_sids(sessions, session_segments, _failed_sids_t)
            _silent_sids_t = {
                s.session_id for s in sessions
                if s.session_id not in _failed_sids_t
                and s.session_id not in _refused_sids_t
                and not session_segments.get(s.session_id)
            }
            _silent_failures_t = [
                refusal_stage_failure(
                    source_file=next((f.path.name for f in s.files), s.session_id),
                    reason=UnusableReason.NO_SPEECH,
                    stage="s05_transcribe",
                    session_id=s.session_id,
                )
                for s in sessions if s.session_id in _silent_sids_t
            ]
            _succeeded_sids_t = [
                s.session_id for s in sessions
                if s.session_id not in _failed_sids_t
                and s.session_id not in _silent_sids_t
                and s.session_id not in _refused_sids_t
            ]
            self._summary.transcripts = StageOutcome(
                attempted=len(sessions) - len(_refused_sids_t),
                succeeded=len(_succeeded_sids_t),
                failed=list(_transcript_outcome_t.failed) + _silent_failures_t,
                duration_ms=int((time.perf_counter() - t0) * 1000),
            )
            _only_deferred_t = bool(_transcript_outcome_t.failed) and all(
                f.cause.category == CauseCategoryEnum.DEFERRED
                for f in _transcript_outcome_t.failed
            )
            if (
                self._summary.transcripts.attempted > 0
                and self._summary.transcripts.succeeded == 0
                and not _silent_sids_t
                and not _only_deferred_t
            ):
                raise PipelineAbandonedError(
                    cause=_dominant_cause(
                        self._summary.transcripts.failed,
                        default_category=CauseCategoryEnum.WHISPER,
                        message="All sessions failed to transcribe.",
                    ),
                    summary=self._summary,
                )
            total_segments = sum(len(s) for s in session_segments.values())
            total_audio = sum(
                f.duration_seconds or 0 for s in sessions for f in _transcribed_files(s)
            )
            audio_str = _format_duration(total_audio) if total_audio else ""
            # The sessions that transcribed, not every session: a failed, refused
            # or silent one is counted in the summary's failures, not here.
            _n_transcribed = len(_succeeded_sids_t)
            if _cached_segments and not _remaining:
                # As run() says it: nothing was transcribed this time.
                _print_cached_step(
                    f"{_transcribed_verb(sessions)} {count_noun(_n_transcribed, 'session')}"
                    f" ({count_noun(total_segments, 'segment')})",
                )
            else:
                msg = (
                    f"{_transcribed_verb(sessions)} {count_noun(_n_transcribed, 'session')}"
                    f" ({count_noun(total_segments, 'segment')}"
                )
                if _cached_segments and _n_new:
                    msg += f", {count_noun(_n_new, 'new session')}"
                elif audio_str:
                    msg += f", {audio_str} audio"
                msg += ")"
                _print_step(msg, time.perf_counter() - t0)

            # ── Heuristic speaker identification (no LLM) ──
            status.update("[dim]Identifying speakers...[/dim]")
            t0 = time.perf_counter()
            # A session served from run's transcription keeps the speakers
            # run identified, read from its speaker cache by the check run()'s
            # resume makes. The heuristic sees one speaker where run split two,
            # and its turns would be coded as new participants.
            _si_dir = output_dir / ".bristlenose" / "intermediate" / "speaker-info"
            _si_kept: set[str] = set()
            for sid in fresh_session_ids(
                _prev, STAGE_IDENTIFY_SPEAKERS,
                {sid: _segments_fingerprint(segs) for sid, segs in _cached_segments.items()},
            ):
                _si_read = _read_speaker_cache(_si_dir / f"{sid}.json", recomputes=False)
                if _si_read is not None:
                    session_segments[sid] = _si_read[1]
                    _si_kept.add(sid)
                else:
                    # run() would ask the model again; transcribe has none.
                    logger.warning(
                        "transcribe | %s: speaker cache missing or unusable,"
                        " heuristic roles instead of run's", sid,
                    )
            for sid, segments in session_segments.items():
                if sid not in _si_kept:
                    identify_speaker_roles_heuristic(segments)
            # Code them as a full run does, and record the codes: an unrecorded
            # number would be issued again to someone else by the next run.
            _assign_session_codes(sessions, session_segments, session_registry)
            session_registry.save()
            if _si_kept and _si_kept >= set(session_segments):
                # As run() says it: nothing was identified this time.
                _print_cached_step("Identified speakers")
            else:
                _print_step("Identified speakers (heuristic)", time.perf_counter() - t0)

            # ── Merge and write transcripts ──
            status.update("[dim]Merging transcripts...[/dim]")
            t0 = time.perf_counter()
            raw_dir = output_dir / "transcripts-raw"
            # A session served from the cache was not detected this run; its
            # language is in the header about to be rewritten.
            self._recover_languages(raw_dir, _cached_segments)
            # An earlier full run's analysis says which sessions are not new.
            sentence_paragraphs = sentence_paragraph_sessions(
                raw_dir, [s.session_id for s in sessions],
                analysed=(
                    get_completed_session_ids(_prev, STAGE_TOPIC_SEGMENTATION)
                    | get_completed_session_ids(_prev, STAGE_QUOTE_EXTRACTION)
                ),
            )
            transcripts = merge_transcripts(
                sessions, session_segments, input_dir,
                session_languages=self._detected_languages,
                pinned_languages=self._pinned_languages,
                sentence_paragraphs=sentence_paragraphs,
            )
            write_raw_transcripts(
                transcripts, raw_dir, sentence_paragraphs=sentence_paragraphs,
            )
            write_raw_transcripts_md(
                transcripts, raw_dir, sentence_paragraphs=sentence_paragraphs,
            )
            _record_and_prune(output_dir, sessions)
            _print_step("Merged transcripts", time.perf_counter() - t0)

        # People file (stats only, no rendering)
        from bristlenose.people import (
            auto_populate_names,
            compute_participant_stats,
            extract_names_from_labels,
            merge_people,
            read_people_file,
            suggest_short_names,
            write_people_file,
        )

        existing_people, people_unreadable = read_people_file(output_dir)
        if people_unreadable is not None:
            self._note_warning(
                RunWarning(kind="people_file", reason="unreadable", line=people_unreadable.line)
            )
            _print_warn(rich_escape(people_unreadable.message()))
        computed_stats = compute_participant_stats(sessions, transcripts)
        people = merge_people(existing_people, computed_stats)

        if people_unreadable is None:
            label_names = extract_names_from_labels(transcripts)
            auto_populate_names(people, {}, label_names)
            suggest_short_names(people)
            write_people_file(people, output_dir)

        elapsed = time.perf_counter() - pipeline_start

        return PipelineResult(
            project_name=self.settings.project_name,
            participants=sessions,
            raw_transcripts=transcripts,
            clean_transcripts=[],
            screen_clusters=[],
            theme_groups=[],
            output_dir=output_dir,
            people=people,
            elapsed_seconds=elapsed,
            summary=self._summary,
            # No quote shortfall or run error on this path; what is left is
            # people.yaml not reading (N82), which was warned above.
            pipeline_warning=self._end_warning("", ""),
        )

    async def run_analysis_only(
        self, transcripts_dir: Path, output_dir: Path
    ) -> PipelineResult:
        """Run LLM analysis on existing transcript files.

        Loads .txt transcripts from a directory and runs stages 8-12.
        """
        import time

        from bristlenose.llm.client import LLMClient
        from bristlenose.stages.s08_topic_segmentation import segment_topics
        from bristlenose.stages.s09_quote_extraction import extract_quotes
        from bristlenose.stages.s10_quote_clustering import cluster_by_screen
        from bristlenose.stages.s11_thematic_grouping import group_by_theme
        from bristlenose.stages.s12_render import render_html
        from bristlenose.stages.s12_render_output import (
            render_markdown,
            write_intermediate_json,
            write_pipeline_metadata,
        )

        pipeline_start = time.perf_counter()
        self._run_start_perf = pipeline_start
        _printed_warnings.clear()
        self._summary = PipelineSummary()
        output_dir.mkdir(parents=True, exist_ok=True)
        self._configure_logging(output_dir)
        write_pipeline_metadata(
            output_dir, self.settings.project_name, name_given=self._project_name_given
        )

        # Load existing transcripts from text files. One with no timecoded
        # line is refused by name in the files bucket, as `run` refuses a
        # format it declines, never dropped without a word (R119).
        declined: list[SkippedFile] = []
        _file_hashes: dict[str, str] = {}
        clean_transcripts = load_transcripts_from_dir(
            transcripts_dir, skipped=declined, file_hashes=_file_hashes,
            # The record beside the transcripts names their speaker labels, as
            # the serve importer reads it (transcripts_dir.parent there too).
            labels_from=transcripts_dir.parent,
        )
        # A project `run` has analysed: what this writes over the files its
        # manifest vouches for, it records there, per session, against the
        # transcript file it read, so the next run keeps it rather than pay
        # for every session again (decision #58). With no manifest it starts
        # none; with no intermediates written the run's still hold.
        from bristlenose.manifest import load_manifest

        _manifest = load_manifest(output_dir) if self.settings.write_intermediate else None
        _intermediate = output_dir / ".bristlenose" / "intermediate"
        _topic_fps = {
            sid: _transcript_file_fingerprint(h) for sid, h in _file_hashes.items()
        }
        if declined:
            refused = [
                refusal_stage_failure(
                    source_file=entry.path.name, reason=entry.reason, stage="s01_ingest"
                )
                for entry in declined
            ]
            self._summary.ingest = StageOutcome(
                attempted=len(clean_transcripts) + len(refused),
                succeeded=len(clean_transcripts),
                failed=refused,
            )
            _print_refusals(refused)
        if not clean_transcripts:
            # A failed run, as `run` has it on an empty folder (R116).
            if not declined:  # else the failure line says it, after the list (#81)
                console.print("[red]No transcript files found.[/red]")
            raise PipelineAbandonedError(
                cause=Cause(
                    category=CauseCategoryEnum.MISSING_INPUT,
                    message=_nothing_found_line(declined, "No transcript files found."),
                ),
                summary=self._summary,
            )

        # `analyze` has no stage 7 — it starts at topic segmentation — so a
        # requested redaction cannot be *performed* here, only honoured or
        # betrayed. Betraying it is silent and total: every transcript goes to
        # the LLM unredacted and nothing anywhere says redaction did not run.
        # `pii_enabled` is reachable by env (`BRISTLENOSE_PII_ENABLED=1`), so
        # this is a configuration away, not a code change away.
        #
        # Fail-stop, per the same rule that makes an unimplemented PII control
        # refuse rather than warn (s07_pii_removal.py). The only safe input for
        # a redacted analysis is stage 7's own output.
        if self.settings.pii_enabled and transcripts_dir.name != "transcripts-cooked":
            raise ValueError(
                "PII redaction is enabled, but `analyze` cannot redact — it "
                "starts after the redaction stage.\n\n"
                f"The transcripts in {transcripts_dir.name}/ would be sent to "
                "the language model exactly as they are.\n\n"
                "Point `analyze` at the redacted transcripts "
                "(<output>/transcripts-cooked/), or run the full pipeline, or "
                "unset PII redaction to analyse the raw text deliberately."
            )

        llm_client = LLMClient(self.settings)
        concurrency = self.settings.llm_concurrency

        console.print(
            f"[dim]{count_noun(len(clean_transcripts), 'transcript')} in"
            f" {transcripts_dir.name}/[/dim]",
        )

        from bristlenose.llm.pricing import estimate_pipeline_cost, session_length_tokens

        _ids_to_price = session_ids_still_to_analyse(
            load_manifest(output_dir) if output_dir.exists() else None,
            [t.session_id for t in clean_transcripts],
        )
        _n_to_price = len(_ids_to_price)
        _lengths = {
            t.session_id: session_length_tokens("".join(seg.text for seg in t.segments))
            for t in clean_transcripts
        }
        est = estimate_pipeline_cost(
            self.settings.llm_model, _n_to_price,
            run_dir=output_dir / ".bristlenose",
            session_lengths=[_lengths[sid] for sid in _ids_to_price],
            study_length=sum(_lengths.values()),
        )
        if est is not None:
            console.print(
                f"  [dim]Estimated LLM cost: ~${est:.2f}"
                f" for {count_noun(_n_to_price, 'session')}"
                f" ({self.settings.llm_model})[/dim]\n"
            )
        else:
            console.print()  # blank line before stages

        with console.status("", spinner="dots") as status:
            status.renderable.frames = [" " + f for f in status.renderable.frames]

            # ── Topic segmentation ──
            status.update("[dim]Segmenting topics...[/dim]")
            t0 = time.perf_counter()
            _seg_errors_a: list[str] = []
            with _llm_telemetry.stage("s08_topic_segmentation"):
                topic_maps, _seg_outcome_a = await segment_topics(
                    clean_transcripts, llm_client, concurrency=concurrency,
                    errors=_seg_errors_a,
                )
            total_boundaries = sum(len(m.boundaries) for m in topic_maps)
            _seg_elapsed_a = time.perf_counter() - t0
            _msg_8a = f"Segmented {count_noun(total_boundaries, 'topic boundary')}"
            if _seg_errors_a and total_boundaries == 0:
                _print_error_step(_msg_8a, _seg_elapsed_a)
            elif _seg_errors_a:
                _print_warn_step(_msg_8a, _seg_elapsed_a)
            else:
                _print_step(_msg_8a, _seg_elapsed_a)
            if _seg_errors_a:
                _print_warn(*_short_reason(_seg_errors_a, self.settings.llm_provider))

            # Topic abandon-check — Pass 3 addition. `bristlenose analyze`
            # with a bad API key used to waste s09 LLM calls when s08 had
            # already 100%-failed. Gate s09 entry on s08 success.
            self._summary.topics = _seg_outcome_a.model_copy(update={
                "duration_ms": int(_seg_elapsed_a * 1000),
            })
            if (
                _seg_outcome_a.attempted > 0
                and _seg_outcome_a.succeeded == 0
            ):
                raise PipelineAbandonedError(
                    cause=_dominant_cause(
                        _seg_outcome_a.failed,
                        default_category=CauseCategoryEnum.UNKNOWN,
                        message="All topic segmentation calls failed.",
                    ),
                    summary=self._summary,
                )

            # ── Quote extraction ──
            status.update("[dim]Extracting quotes...[/dim]")
            t0 = time.perf_counter()
            _quote_errors_a: list[str] = []
            _quote_drops_a: dict[str, int] = {}
            with _llm_telemetry.stage("s09_quote_extraction"):
                all_quotes, _quote_outcome_a = await extract_quotes(
                    clean_transcripts, topic_maps, llm_client,
                    min_quote_words=self.settings.min_quote_words,
                    concurrency=concurrency,
                    errors=_quote_errors_a,
                    dropped=_quote_drops_a,
                )
            # Stamp duration_ms before the abandon check so the partial
            # summary on the abandoned terminus event carries timing too.
            self._summary.quotes = _quote_outcome_a.model_copy(update={
                "duration_ms": int((time.perf_counter() - t0) * 1000),
            })
            self._summary.quotes_left_out = {
                sid: n for sid, n in _quote_drops_a.items() if n
            } or None
            if (
                _quote_outcome_a.attempted > 0
                and _quote_outcome_a.succeeded == 0
            ):
                raise PipelineAbandonedError(
                    cause=_dominant_cause(
                        _quote_outcome_a.failed,
                        default_category=CauseCategoryEnum.UNKNOWN,
                        message="All quote extraction calls failed.",
                    ),
                    summary=self._summary,
                )
            # After both abandon checks: an analysis that failed leaves the
            # run's topics and quotes where they were.
            if self.settings.write_intermediate:
                write_intermediate_json(
                    topic_maps, "topic_boundaries.json", output_dir,
                    self.settings.project_name,
                )
            if _manifest is not None:
                _record_analyzed_stage(
                    _manifest, STAGE_TOPIC_SEGMENTATION, output_dir,
                    [_intermediate / "topic_boundaries.json"],
                    session_ids=[tm.session_id for tm in topic_maps],
                    outcome=_seg_outcome_a, fingerprints=_topic_fps,
                    input_hashes={"analyzed_transcripts": _fingerprints_key(_topic_fps)},
                    provider=self.settings.llm_provider, model=reported_model(self.settings),
                )
            if self.settings.write_intermediate:
                write_intermediate_json(
                    all_quotes, "extracted_quotes.json", output_dir,
                    self.settings.project_name,
                )
            if _manifest is not None:
                _maps_by_sid = {tm.session_id: tm for tm in topic_maps}
                _quote_fps = {
                    sid: _transcript_file_fingerprint(
                        h,
                        _json_dumps_sorted(_maps_by_sid[sid].model_dump(mode="json"))
                        if sid in _maps_by_sid else "",
                    )
                    for sid, h in _file_hashes.items()
                }
                _record_analyzed_stage(
                    _manifest, STAGE_QUOTE_EXTRACTION, output_dir,
                    [_intermediate / "extracted_quotes.json"],
                    session_ids=[t.session_id for t in clean_transcripts],
                    outcome=_quote_outcome_a, fingerprints=_quote_fps,
                    input_hashes={"analyzed_transcripts": _fingerprints_key(_quote_fps)},
                    provider=self.settings.llm_provider, model=reported_model(self.settings),
                    left_out=_quote_drops_a,
                )
            _quotes_elapsed_a = time.perf_counter() - t0
            _msg_9a = f"Extracted {count_noun(len(all_quotes), 'quote')}"
            _thin_a = _thin_sessions(
                all_quotes, clean_transcripts,
                (f.session_id for f in _quote_outcome_a.failed if f.session_id),
            )
            if _quote_errors_a and len(all_quotes) == 0:
                _print_error_step(_msg_9a, _quotes_elapsed_a)
            elif _quote_errors_a or _quote_drops_a or _thin_a:
                _print_warn_step(_msg_9a, _quotes_elapsed_a)
            else:
                _print_step(_msg_9a, _quotes_elapsed_a)
            _print_quote_shortfall(
                _quote_outcome_a, _quote_drops_a, _quote_errors_a,
                self.settings.llm_provider,
            )
            if _thin_a:
                _print_warn(f"Few quotes from {_session_list(_thin_a)}")

            # ── Cluster + group ──
            status.update("[dim]Clustering and grouping...[/dim]")
            t0 = time.perf_counter()
            async def _run_clustering_a() -> tuple[list[ScreenCluster], StageOutcome]:
                with _llm_telemetry.stage("s10_quote_clustering"):
                    return await cluster_by_screen(all_quotes, llm_client)

            async def _run_grouping_a() -> tuple[list[ThemeGroup], StageOutcome]:
                with _llm_telemetry.stage("s11_thematic_grouping"):
                    return await group_by_theme(all_quotes, llm_client)

            _clustering_a, _grouping_a = await asyncio.gather(
                _run_clustering_a(),
                _run_grouping_a(),
            )
            screen_clusters, _cluster_outcome_a = _clustering_a
            theme_groups, _theme_outcome_a = _grouping_a
            _cg_elapsed_a = time.perf_counter() - t0
            # Combined cluster+group rollup. Pass 3 flip: soft → hard. If
            # both LLM calls failed, abandon honestly instead of shipping a
            # fallback-clustered "degraded" report dressed up as the real
            # thing. Fallback output still flows to render (so the partial
            # state survives if A4 isn't fully wired everywhere), but the
            # orchestrator reads outcome.succeeded and abandons.
            self._summary.themes = StageOutcome(
                attempted=_cluster_outcome_a.attempted + _theme_outcome_a.attempted,
                succeeded=_cluster_outcome_a.succeeded + _theme_outcome_a.succeeded,
                failed=list(_cluster_outcome_a.failed) + list(_theme_outcome_a.failed),
                duration_ms=int(_cg_elapsed_a * 1000),
            )
            if (
                self._summary.themes.attempted > 0
                and self._summary.themes.succeeded == 0
            ):
                raise PipelineAbandonedError(
                    cause=_dominant_cause(
                        self._summary.themes.failed,
                        default_category=CauseCategoryEnum.UNKNOWN,
                        message="All cluster and group calls failed.",
                    ),
                    summary=self._summary,
                )
            if self.settings.write_intermediate:
                write_intermediate_json(
                    screen_clusters, "screen_clusters.json", output_dir,
                    self.settings.project_name,
                )
                write_intermediate_json(
                    theme_groups, "theme_groups.json", output_dir,
                    self.settings.project_name,
                )
            if _manifest is not None:
                # As run records it: upstream is the quotes file, so a run that
                # keeps every session's quotes keeps these too.
                _eq_file = _intermediate / "extracted_quotes.json"
                _record_analyzed_stage(
                    _manifest, STAGE_CLUSTER_AND_GROUP, output_dir,
                    [_intermediate / "screen_clusters.json", _intermediate / "theme_groups.json"],
                    input_hashes={"upstream": (
                        hash_bytes(_eq_file.read_bytes()) if _eq_file.exists() else _MISSING_HASH
                    )},
                    partial=bool(self._summary.themes.failed),
                )
            _print_step(
                f"Clustered {count_noun(len(screen_clusters), 'screen')}"
                f" · Grouped {count_noun(len(theme_groups), 'theme')}",
                _cg_elapsed_a,
            )

            # ── Discussion lens (switch: discussion_lens) ──
            # `analyze` has no project folder of its own. Its output is the
            # project folder (the default for `transcripts-raw/`) or
            # `bristlenose-output/` inside it, so look in both, then beside the
            # transcripts. Measured 3 Oct 2026: parent-only missed the guide.
            from bristlenose.discussion.guide import guide_home

            await self._run_discussion(
                clean_transcripts, all_quotes,
                guide_home(output_dir, output_dir.parent, transcripts_dir.parent),
                output_dir, llm_client, None, None,
            )

            # ── Render ──
            status.update("[dim]Rendering output...[/dim]")
            t0 = time.perf_counter()

            from bristlenose.people import build_display_name_map, read_people_file

            people, people_unreadable = read_people_file(output_dir)
            if people_unreadable is not None:
                self._note_warning(
                    RunWarning(kind="people_file", reason="unreadable", line=people_unreadable.line)
                )
                _print_warn(rich_escape(people_unreadable.message()))
            display_names = build_display_name_map(people) if people else {}

            analysis = _compute_analysis(
                screen_clusters, theme_groups, all_quotes,
            )
            render_markdown(
                screen_clusters, theme_groups, [],
                self.settings.project_name, output_dir,
                all_quotes=all_quotes,
                display_names=display_names,
                people=people,
            )
            report_path = render_html(
                screen_clusters, theme_groups, [],
                self.settings.project_name, output_dir,
                all_quotes=all_quotes,
                color_scheme=self.settings.color_scheme,
                display_names=display_names,
                people=people,
                transcripts=clean_transcripts,
                analysis=analysis,
            )
            remove_superseded_reports(output_dir, report_path)
        _print_step("Rendered report", time.perf_counter() - t0)

        elapsed = time.perf_counter() - pipeline_start

        # Extract root-cause error/warning for the CLI summary.
        _p_error_a, _p_error_link_a = "", ""
        _p_warning_a = ""
        if len(all_quotes) == 0 and (_quote_errors_a or _seg_errors_a):
            _p_error_a, _p_error_link_a = _short_reason(
                _quote_errors_a or _seg_errors_a, self.settings.llm_provider,
            )
        elif len(all_quotes) > 0 and (
            _quote_errors_a or _seg_errors_a or _quote_drops_a or _thin_a
        ):
            _p_warning_a = _summary_warning(
                _quote_outcome_a, _quote_drops_a, _quote_errors_a or _seg_errors_a,
                self.settings.llm_provider, thin=_thin_a,
            )
        _p_warning_a = self._end_warning(_p_error_a, _p_warning_a)

        return PipelineResult(
            project_name=self.settings.project_name,
            participants=[],
            raw_transcripts=[],
            clean_transcripts=clean_transcripts,
            screen_clusters=screen_clusters,
            theme_groups=theme_groups,
            output_dir=output_dir,
            report_path=report_path,
            people=people,
            elapsed_seconds=elapsed,
            llm_input_tokens=llm_client.tracker.input_tokens,
            llm_output_tokens=llm_client.tracker.output_tokens,
            llm_calls=llm_client.tracker.calls,
            llm_cancelled_calls=llm_client.tracker.cancelled_calls,
            llm_model=reported_model(self.settings),
            llm_provider=self.settings.llm_provider,
            total_quotes=len(all_quotes),
            pipeline_error=_p_error_a,
            pipeline_error_link=_p_error_link_a,
            pipeline_warning=_p_warning_a,
            summary=self._summary,
        )

    async def _extract_audio_or_abandon(
        self, sessions: list[InputSession], temp_dir: Path
    ) -> None:
        """Stage 2, with a media toolchain that will not run reported as a clean stop.

        ``AudioToolError`` is fail-loud by design (stages/gotchas.md): a broken
        FFmpeg must never read as "no audio". Raised bare it reached the terminal
        as a Python traceback that named the recording as if the file were at
        fault (an Intel Mac whose Homebrew FFmpeg lost a library, 28 Nov 2026).
        The Cause says only what is true of the toolchain: the exception's text
        names the recording, often after a participant, and the Cause is written
        to ``pipeline-events.jsonl``. The full text goes to the local log.
        """
        from bristlenose.stages.s02_extract_audio import extract_audio_for_sessions
        from bristlenose.utils.audio import AudioToolError

        try:
            await extract_audio_for_sessions(sessions, temp_dir)
        except AudioToolError as exc:
            logger.error("stage 2: the media toolchain failed to run: %s", exc)
            raise PipelineAbandonedError(
                cause=Cause(
                    category=CauseCategoryEnum.MISSING_BINARY,
                    message=(
                        "FFmpeg or ffprobe is installed but failed to run. "
                        "Run `bristlenose doctor` to see why."
                    ),
                    stage="s02_extract_audio",
                ),
                summary=self._summary,
            ) from exc

    async def _ensure_audio(self, sessions: list[InputSession], temp_dir: Path) -> None:
        """Decode the audio of any session stage 2 skipped that is about to be
        transcribed or voiced after all.

        Stage 2 leaves a session undecoded when the transcription cache says it
        will serve it; a corrupt cache file, or a speaker record that needs
        recomputing, can still want the audio later. A file stage 2 already
        judged unusable (``InputFile.error`` set) is not retried, and a session
        read from a transcript file never needs audio.
        """
        pending = [
            s for s in sessions
            if s.audio_path is None
            and not s.has_existing_transcript
            and any(
                f.file_type in (FileType.AUDIO, FileType.VIDEO) and f.error is None
                for f in s.files
            )
        ]
        if pending:
            await self._extract_audio_or_abandon(pending, temp_dir)

    def _record_ingest_outcome(
        self,
        sessions: list[InputSession],
        declined: list[SkippedFile],
        *,
        elapsed_s: float | None = None,
        left_alone: int = 0,
    ) -> None:
        """Put stages 1-2's per-file outcomes on the run summary.

        Two halves, one rollup, because they are one thing to the researcher: a
        recording that isn't in the findings. The scan **declined** some files
        for a reason of their own (an unopenable folder; a format we never offered
        is *left alone* instead, and only counted: ``left_alone``); s02 **accepted**
        others and then couldn't read them. Both are named, with a reason, on the
        terminus summary — the difference
        between "17 files were silently dropped" and "17 files were refused, and
        here they are" (docs/design-analysis-lifecycle.md §5.1, outcomes 2 and 3).

        **A non-empty ``failed`` here does not mean the run failed.** Nothing in
        this method raises, changes control flow, or touches the run's outcome;
        it only records. The run that produced 38 good sessions out of 58 files
        is a success that has something to say.

        Called after s02 so both halves are known. Directories the scan couldn't
        open are included: a `.Trash` inside the study folder is not a
        participant, but a *permission-denied* on a folder the researcher chose
        is worth stating rather than quietly walking past.
        """
        from bristlenose.stages.s01_ingest import ZOOM_PARTICIPANT_TRACK

        failed: list[StageFailure] = [
            refusal_stage_failure(
                source_file=entry.path.name, reason=entry.reason, stage="s01_ingest"
            )
            for entry in declined
        ]
        succeeded = 0
        for session in sessions:
            for input_file in session.files:
                if input_file.error is None:
                    succeeded += 1
                    continue
                if input_file.error == ZOOM_PARTICIPANT_TRACK:
                    # One person's Zoom track beside the meeting's recording:
                    # never attempted, so left alone and only counted, like a
                    # format we do not read. Nothing went wrong.
                    left_alone += 1
                    continue
                if input_file.error == CauseCategoryEnum.CLOUD_FETCH.value:
                    # Not a refusal: the file was not here in time, and the
                    # transcripts bucket states it as a retryable failure
                    # (`_cloud_fetch_failures`). Stated here too, it would
                    # read as a file Bristlenose could not use.
                    continue
                # s01's folds or s02 wrote the reason token; unrecognised values are possible
                # only if that contract drifts, and a shrug beats a KeyError
                # inside failure reporting.
                try:
                    reason = UnusableReason(input_file.error)
                except ValueError:
                    reason = UnusableReason.UNREADABLE
                failed.append(
                    refusal_stage_failure(
                        source_file=input_file.path.name,
                        reason=reason,
                        # Stage 2 unless the file says otherwise: a copy
                        # folded at ingest is set aside by s01.
                        stage=input_file.error_stage or "s02_extract_audio",
                        session_id=session.session_id,
                    )
                )
        self._summary.ingest = StageOutcome(
            attempted=succeeded + len(failed),
            succeeded=succeeded,
            failed=failed,
            duration_ms=int(elapsed_s * 1000) if elapsed_s is not None else None,
            left_alone=left_alone,
        )
        if failed:
            _print_refusals(failed)

    def _readable_chain(
        self,
        order: list[InputSession],
        *,
        prev_manifest: PipelineManifest | None,
        manifest: PipelineManifest,
        output_dir: Path,
        input_dir: Path,
        registry: SessionRegistry,
        tx_fingerprints: dict[str, str],
        segments_path: Path,
        status: Any,
    ) -> ReadableChain | None:
        """The progressive run's per-session chain, or None where it stays off.

        On for a first analysis only: a project with a report shows that report
        while it re-runs, so delivering transcripts early buys nothing and costs
        the speaker pass its concurrency. Off under redaction (a transcript is
        readable only once redacted) and without intermediate files (stage 5b
        reuses the chain's work through its speaker cache).
        """
        from bristlenose.llm.client import LLMClient
        from bristlenose.readable_chain import ChainAnalysis, ReadableChain
        from bristlenose.speaker_pass import SpeakerPass
        from bristlenose.stages.s06_merge_transcript import sentence_paragraph_sessions

        if self.settings.pii_enabled or not self.settings.write_intermediate:
            return None
        rendered = prev_manifest.stages.get(_M_STAGE_RENDER) if prev_manifest else None
        if rendered is not None and rendered.status == StageStatus.COMPLETE:
            return None
        client = LLMClient(self.settings)
        # Sessions a previous run analysed: their topic and quote records may
        # still be fresh, and stages 8 and 9 read extracted_quotes.json as that
        # cache. The chain's analysis rewrites the file with its own quotes
        # only, so it runs on a true first analysis alone.
        analysed_before = (
            get_completed_session_ids(prev_manifest, STAGE_TOPIC_SEGMENTATION)
            | get_completed_session_ids(prev_manifest, STAGE_QUOTE_EXTRACTION)
        )
        speaker_pass = SpeakerPass(
            self.settings, client,
            {s.session_id: s.audio_path for s in order},
            warn=_print_warn, status=status.update,
        )
        analysis = None if analysed_before or not self._whisper_overlaps() else ChainAnalysis(
            settings=self.settings,
            llm_client=client,
            manifest=manifest,
            output_dir=output_dir,
            clean=_passthrough_clean,
            # The fingerprints stages 8 and 9 compute for their per-session resume.
            topic_fingerprint=_transcript_fingerprint,
            quote_fingerprint=lambda t, tm: _transcript_fingerprint(
                t, _json_dumps_sorted(tm.model_dump(mode="json")),
            ),
            concurrency=self.settings.llm_concurrency,
        )

        def _emit(readable: int) -> None:
            self._sessions_readable = readable
            self._emit_progress(sessions_readable=readable)

        return ReadableChain(
            order=order,
            settings=self.settings,
            speaker_pass=speaker_pass,
            manifest=manifest,
            output_dir=output_dir,
            input_dir=input_dir,
            registry=registry,
            # Read before the chain writes a single transcript file: a session
            # keeps the paragraphs its splits and joins were made against.
            sentence_paragraphs=sentence_paragraph_sessions(
                output_dir / "transcripts-raw",
                [s.session_id for s in order],
                analysed=analysed_before,
            ),
            languages=lambda: (self._detected_languages, self._pinned_languages),
            engines=lambda: self._transcription_engines,
            fingerprint=_segments_fingerprint,
            assign_codes=_assign_session_codes,
            tx_fingerprints=tx_fingerprints,
            segments_path=segments_path,
            emit=_emit,
            analysis=analysis,
        )

    def _whisper_overlaps(self) -> bool:
        """Whether a chained run decodes on its own thread, overlapping the LLM.

        Not with the local provider: a local model and MLX Whisper compete for
        the same GPU and unified memory, so the run keeps Phase 1's shape there —
        Whisper on the loop, the chain's speaker pass between files, topics and
        quotes in stages 8 and 9 (docs/design-progressive-lenses.md, Phase 3).
        """
        return self.settings.llm_provider != "local"

    async def _gather_all_segments(
        self,
        sessions: list[InputSession],
        *,
        on_progress: ProgressCallback | None = None,
        on_segment: SegmentCallback | None = None,
        on_session: SessionCallback | None = None,
        quality_output_dir: Path | None = None,
    ) -> tuple[dict[str, list[TranscriptSegment]], StageOutcome]:
        """Gather transcript segments from all sources (subtitle, docx, whisper).

        Args:
            sessions: Input sessions.
            on_progress: Optional callback(current, total) for transcription progress.
            quality_output_dir: The run's output folder. When given, each recording
                Whisper transcribes leaves its transcription-quality record
                there (``bristlenose/transcription_quality.py``).
            on_session: Optional coroutine called once per session, with its
                segments (None when it produced none) as soon as they are known:
                parsed transcripts before Whisper starts, each recording as
                Whisper finishes it. The progressive run's readable chain.

        Returns:
            Tuple of (session_segments, transcript_outcome). Subtitle / docx
            sources are recorded as successes in the outcome (one per session
            that produced segments); Whisper failures come from
            ``iter_transcribe_sessions``, one per session.
        """
        import time

        from bristlenose.stages.s01_ingest import is_meet_notes_name
        from bristlenose.stages.s03_parse_subtitles import (
            empty_subtitle_reason,
            parse_subtitle_file,
        )
        from bristlenose.stages.s04_parse_docx import DocxParseRefusedError, parse_docx_file
        from bristlenose.stages.transcript_choice import (
            ParsedTranscriptFile,
            choose_transcript,
        )
        from bristlenose.utils.fs import CloudFetchTimeoutError, ensure_materialised

        session_segments: dict[str, list[TranscriptSegment]] = {}
        parse_failures: list[StageFailure] = []

        def _record_parse_failure(
            session_id: str, f: InputFile, stage: str, exc: Exception
        ) -> None:
            """State a transcript-parse failure instead of dropping it silently.

            A session whose only transcript fails to parse produces no segments
            AND is excluded from ``needs_transcription`` below (audio extraction
            was skipped for it in s02, so ``audio_path`` is None) — so without
            this it vanishes from the run with nothing recorded anywhere. That is
            the failure mode ``docs/design-cloud-import.md`` names: "a parse
            refusal must produce a stated row, never a silent drop."

            ``Cause.message`` is built from structured fields only. The one
            exception is ``DocxParseRefusedError``, whose message bristlenose authors
            itself and which quotes no document content — everything else could
            carry file content into ``pipeline-events.jsonl``, a named
            re-identification surface.
            """
            logger.error("%s: Failed to parse %s: %s", session_id, f.path.name, exc)
            # A subtitle file that holds nothing (0 bytes, no cues, no timings)
            # makes the parser raise before it can return "no segments", so the
            # reason `empty_subtitle_reason` gives the zero-segment path never
            # applied. Say it here too, with the same words, rather than the
            # parser's exception class.
            if f.file_type in (FileType.SUBTITLE_SRT, FileType.SUBTITLE_VTT) and (
                reason := empty_subtitle_reason(f.path)
            ) is not None:
                parse_failures.append(
                    refusal_stage_failure(
                        source_file=f.path.name, reason=reason, stage=stage,
                        session_id=session_id,
                    )
                )
                return
            if isinstance(exc, DocxParseRefusedError):
                message = str(exc)
            else:
                message = f"{f.path.name} could not be parsed: {type(exc).__name__}"
            parse_failures.append(
                StageFailure(
                    session_id=session_id,
                    source_file=f.path.name,
                    cause=Cause(
                        category=CauseCategoryEnum.MISSING_INPUT,
                        message=message,
                        stage=stage,
                        session_id=session_id,
                    ),
                )
            )

        for session in sessions:
            # Every transcript file the session carries is parsed, and then
            # exactly ONE is used (0d, docs/design-cloud-import-transcripts.md).
            # Concatenating them gave every turn twice when Teams' .vtt and
            # .docx sat side by side.
            candidates: list[ParsedTranscriptFile] = []
            for f in session.files:
                if f.error is not None:
                    # Set aside at ingest — a copy of the transcript folded
                    # in (decision #97) — and stated there; never read.
                    continue
                if f.file_type in (FileType.SUBTITLE_SRT, FileType.SUBTITLE_VTT):
                    stage, parse = "s03_parse_subtitles", parse_subtitle_file
                elif f.file_type == FileType.DOCX:
                    stage, parse = "s04_parse_docx", parse_docx_file
                else:
                    continue
                try:
                    # A transcript offloaded to iCloud or OneDrive is fetched with
                    # a bound first: an unbounded read of a placeholder blocks with
                    # no limit under the sandbox (docs/design-cloud-files.md). It
                    # either arrives, or it is the same retryable cloud_fetch
                    # failure a recording gets, and the next run reads it again.
                    await asyncio.to_thread(ensure_materialised, f.path)
                    parsed = parse(f)
                except CloudFetchTimeoutError as exc:
                    logger.warning(
                        "%s: %s — not downloaded in time, skipping this file, "
                        "the run continues. (%s)",
                        session.session_id, f.path.name, exc,
                    )
                    parse_failures.append(cloud_fetch_failure(
                        source_file=f.path.name, stage=stage, session_id=session.session_id,
                    ))
                    continue
                except Exception as exc:
                    _record_parse_failure(session.session_id, f, stage, exc)
                    continue
                logger.info(
                    "%s: Parsed %d segments from %s",
                    session.session_id,
                    len(parsed),
                    f.path.name,
                )
                candidates.append(ParsedTranscriptFile(f, parsed))

            if candidates:
                chosen, superseded = choose_transcript(candidates)
                if chosen.segments:
                    session_segments[session.session_id] = chosen.segments
                elif (
                    session.audio_path is None
                    and chosen.file.file_type in (FileType.SUBTITLE_SRT, FileType.SUBTITLE_VTT)
                    and (empty := empty_subtitle_reason(chosen.file.path)) is not None
                ):
                    # Read, and nothing in it: said as an empty or unreadable
                    # file, not as a recording in which nothing was said (R117).
                    parse_failures.append(refusal_stage_failure(
                        source_file=chosen.file.path.name, reason=empty,
                        stage="s03_parse_subtitles", session_id=session.session_id,
                    ))
                elif chosen.file.file_type == FileType.DOCX:
                    # A Word document with no transcript in it reads as nothing
                    # (s04 returns no segments): said as that, not as a recording
                    # in which nothing was said. A Meet "Notes by Gemini" Doc is
                    # `notes_only` (ruling 9); any other, a discussion guide or a
                    # brief, is `no_transcript` (6 Nov 2026). Whether or not a
                    # recording sits beside it: the realistic case is the Doc
                    # dropped next to its .mp4, whose audio_path stage 2 sets.
                    parse_failures.append(refusal_stage_failure(
                        source_file=chosen.file.path.name,
                        reason=(
                            UnusableReason.NOTES_ONLY
                            if is_meet_notes_name(chosen.file.path.name)
                            else UnusableReason.NO_TRANSCRIPT
                        ),
                        stage="s04_parse_docx", session_id=session.session_id,
                    ))
                for other in superseded:
                    # Stated, never silent: the researcher dropped this file in
                    # and would otherwise believe it was read.
                    msg = (
                        f"{session.session_id}: {other.file.path.name} superseded by "
                        f"{chosen.file.path.name} (one transcript per session)"
                    )
                    logger.warning(msg)
                    _print_warn(msg)
            # If no existing transcript, audio will be transcribed below

        # Sessions whose transcript failed to parse and that produced nothing
        # else are attempts that failed — count them, or `attempted` reports
        # only the successes and the abandon check can never fire.
        lost_sessions = {
            fail.session_id
            for fail in parse_failures
            if fail.session_id is not None and fail.session_id not in session_segments
        }

        # Pre-existing-transcript sessions count as transcript successes —
        # they don't go through Whisper, but they did produce segments.
        transcript_outcome = StageOutcome(
            attempted=len(session_segments) + len(lost_sessions),
            succeeded=len(session_segments),
            failed=parse_failures,
        )

        # Transcribe sessions that still need it
        needs_transcription = [] if self.settings.skip_transcription else [
            s for s in sessions
            if s.session_id not in session_segments and s.audio_path is not None
        ]
        if quality_output_dir is not None:
            # A session read from a platform transcript has no Whisper numbers,
            # and an older record would describe a transcript it no longer has.
            from bristlenose.transcription_quality import remove_record

            for sid in session_segments:
                remove_record(quality_output_dir, sid)
        #: How long the chain held transcription up: the parsed transcripts'
        #: hand-over before Whisper starts, and whatever it still had to do after
        #: Whisper finished. The rest of its work overlapped Whisper (Phase 3).
        self._transcription_held = 0.0
        if on_session is not None:
            # Everything that will not wait for Whisper is known now. Handed
            # over together, so their speaker passes run concurrently; the
            # chain delivers them in session order.
            whisper_ids = {s.session_id for s in needs_transcription}
            t_held = time.perf_counter()
            await asyncio.gather(*(
                on_session(s.session_id, session_segments.get(s.session_id))
                for s in sessions if s.session_id not in whisper_ids
            ))
            self._transcription_held += time.perf_counter() - t_held
        if needs_transcription:
            from bristlenose.stages.s05_transcribe import (
                aiter_transcribe_sessions,
                iter_transcribe_sessions,
            )

            pinned = (self.settings.whisper_language or "").strip().lower()
            finished: list[float] = []

            from bristlenose.stages.s05_transcribe import RUN_ENGINE

            _engine_token = (
                RUN_ENGINE.set(self._engine_choice) if self._engine_choice is not None else None
            )

            async def _each() -> AsyncIterator[SessionTranscription]:
                # With a chain, Whisper runs on its own thread so the chain's
                # LLM calls for session N run while N+1 decodes. Without one
                # nothing waits on a session, and the run stays as it was.
                if on_session is None or not self._whisper_overlaps():
                    for done in iter_transcribe_sessions(
                        needs_transcription, self.settings,
                        on_progress=on_progress, on_segment=on_segment,
                    ):
                        yield done
                    return
                async for done in aiter_transcribe_sessions(
                    needs_transcription, self.settings,
                    on_progress=on_progress, on_segment=on_segment,
                    on_finished=finished.append,
                ):
                    yield done

            # One session at a time, so each can be handed on (``on_session``)
            # as soon as it is decoded. Languages are instance state rather
            # than a third return value: `_gather_all_segments` has two callers
            # and `merge_transcripts` two more; widening all four to carry an
            # optional map would cost more than it explains. Per-run derived
            # data on a per-run object, read at the `merge_transcripts` sites.
            async for done in _each():
                transcript_outcome.attempted += 1
                session_segments[done.session_id] = done.segments
                if done.detected_language:
                    self._detected_languages[done.session_id] = done.detected_language
                if done.engine is not None:
                    self._transcription_engines[done.session_id] = (
                        done.engine, done.engine_model,
                    )
                else:
                    self._transcription_engines.pop(done.session_id, None)
                if quality_output_dir is not None:
                    from bristlenose.transcription_quality import remove_record, write_record

                    if done.quality is not None:
                        write_record(quality_output_dir, done.session_id, done.quality)
                    else:
                        # Failed, or measured nothing: no numbers beat old ones.
                        remove_record(quality_output_dir, done.session_id)
                if pinned and pinned != "auto":
                    self._pinned_languages[done.session_id] = pinned
                if done.failure is None:
                    transcript_outcome.succeeded += 1
                else:
                    transcript_outcome.failed.append(done.failure)
                if on_session is not None:
                    await on_session(done.session_id, done.segments or None)
            if on_session is not None:
                # A session the backend declined to take is still owed its
                # turn, or the chain would hold every session after it for good.
                for s in needs_transcription:
                    if s.session_id not in session_segments:
                        await on_session(s.session_id, None)
            if finished:
                self._transcription_held += max(0.0, time.perf_counter() - finished[0])
            if _engine_token is not None:
                RUN_ENGINE.reset(_engine_token)

        return session_segments, transcript_outcome

    def _apple_speech_run(self) -> bool:
        """Choose this run's engine now; True when it is Apple's model.

        Called at the Whisper preflight. On the Apple path Python never fetches
        Whisper: the Mac app owns the one download, and two fetchers of one
        repo each write their own partial under hf_xet
        (docs/design-apple-first-transcription.md §3 C).
        """
        from bristlenose.stages.s05_transcribe import decide_engine

        try:
            self._engine_choice = decide_engine(self.settings)
        except Exception:  # noqa: BLE001 — never cost the run its Whisper path
            logger.warning("engine decision failed; using Whisper", exc_info=True)
            self._engine_choice = None
            return False
        import os

        if (
            os.environ.get("_BRISTLENOSE_HOSTED_BY_DESKTOP") == "1"
            and self.settings.experimental_apple_speech
        ):
            # For the Mac app, which starts the one Whisper download when a run
            # goes to Apple's model (and must not when the run fetches itself).
            print(
                f"@transcription-engine {self._engine_choice.engine}", flush=True,
            )
        return bool(self._engine_choice.is_apple)

    def _recover_languages(self, raw_dir: Path, session_ids: Iterable[str]) -> None:
        """Read back the ``Language:`` line of sessions not transcribed this run.

        The language is known only while Whisper runs; a session loaded from
        the transcription cache would otherwise be rewritten without the line,
        and its clips and player track then tagged with the app's language.
        """
        for sid in session_ids:
            if sid in self._detected_languages or sid in self._pinned_languages:
                continue
            path = raw_dir / f"{sid}.txt"
            try:
                head = path.read_text(encoding="utf-8")[:2000]
            except OSError:
                continue
            match = _LANGUAGE_LINE_RE.search(head)
            if match is None:
                continue
            code, source = match.group(1), match.group(2)
            target = self._detected_languages if source == "detected" else self._pinned_languages
            target[sid] = code

    def run_render_only(
        self,
        output_dir: Path,
        input_dir: Path,
    ) -> PipelineResult:
        """Re-render reports from existing intermediate JSON.

        No transcription or LLM calls — just reads the JSON files written by
        a previous pipeline run and regenerates the HTML and Markdown output.

        Args:
            output_dir: Output directory containing ``intermediate/`` JSON.
            input_dir:  Original input directory. Sessions are re-ingested
                        (fast, no transcription) so the report can link
                        clickable timecodes to video files.

        Returns:
            PipelineResult (with empty transcripts — only clusters/themes populated).

        Raises:
            FileNotFoundError: screen_clusters.json or theme_groups.json is missing.
        """
        import json as _json
        import time

        from bristlenose.models import ExtractedQuote, ScreenCluster, ThemeGroup
        from bristlenose.stages.s12_render import render_html
        from bristlenose.stages.s12_render_output import render_markdown

        self._configure_logging(output_dir)

        # Try new layout first (.bristlenose/intermediate/), fall back to legacy (intermediate/)
        intermediate = output_dir / ".bristlenose" / "intermediate"
        if not intermediate.is_dir():
            intermediate = output_dir / "intermediate"

        # --- Load intermediate JSON ---
        sc_path = intermediate / "screen_clusters.json"
        tg_path = intermediate / "theme_groups.json"
        eq_path = intermediate / "extracted_quotes.json"

        if not sc_path.exists() or not tg_path.exists():
            console.print(
                "[red]Missing intermediate files.[/red] "
                "Expected screen_clusters.json and theme_groups.json in "
                f"{intermediate}"
            )
            # Raised, not an empty result: serve's caller printed "Rendered
            # report 0 quotes" straight after the red line above.
            raise FileNotFoundError(
                f"screen_clusters.json or theme_groups.json missing in {intermediate}"
            )

        screen_clusters = [
            ScreenCluster.model_validate(obj)
            for obj in _json.loads(sc_path.read_text(encoding="utf-8"))
        ]
        theme_groups = [
            ThemeGroup.model_validate(obj)
            for obj in _json.loads(tg_path.read_text(encoding="utf-8"))
        ]
        all_quotes: list[ExtractedQuote] = []
        if eq_path.exists():
            all_quotes = [
                ExtractedQuote.model_validate(obj)
                for obj in _json.loads(eq_path.read_text(encoding="utf-8"))
            ]

        # --- Re-ingest input files for video linking ---
        from bristlenose.stages.s01_ingest import ingest

        sessions = ingest(input_dir, order_by_start=_may_order_by_start(output_dir))
        # Read-only: the ids and starts the run gave these sessions.
        _registry = SessionRegistry.load(output_dir)
        sessions = _registry.apply(sessions, input_dir)
        # No `_set_aside_late_files` here, deliberately (#129): this re-render
        # reads no transcript and pays for nothing; the ingest only links
        # media in the sealed static render, so a late file can at most change
        # which video a session links to — presentation, not the analysis.
        _registry.settle_starts(sessions, input_dir)

        # --- Load existing people file for display names ---
        from bristlenose.people import build_display_name_map, read_people_file

        people, people_unreadable = read_people_file(output_dir)
        if people_unreadable is not None:
            self._note_warning(
                RunWarning(kind="people_file", reason="unreadable", line=people_unreadable.line)
            )
            _print_warn(rich_escape(people_unreadable.message()))
        display_names = build_display_name_map(people) if people else {}

        # --- Load transcripts for coverage calculation ---
        # Use same preference as render_transcript_pages: cooked > raw
        # Try new layout first (transcripts-cooked/), fall back to legacy (cooked_transcripts/)
        cooked_dir = output_dir / "transcripts-cooked"
        if not cooked_dir.is_dir():
            cooked_dir = output_dir / "cooked_transcripts"
        raw_dir = output_dir / "transcripts-raw"
        if not raw_dir.is_dir():
            raw_dir = output_dir / "raw_transcripts"
        if cooked_dir.is_dir() and any(cooked_dir.glob("*.txt")):
            transcripts_dir = cooked_dir
        elif raw_dir.is_dir():
            transcripts_dir = raw_dir
        else:
            transcripts_dir = None
        transcripts = (
            load_transcripts_from_dir(transcripts_dir)
            if transcripts_dir
            else []
        )

        # --- Render ---
        t0 = time.perf_counter()
        analysis = _compute_analysis(
            screen_clusters, theme_groups, all_quotes, sessions,
        )
        render_markdown(
            screen_clusters, theme_groups, sessions,
            self.settings.project_name, output_dir,
            all_quotes=all_quotes,
            display_names=display_names,
            people=people,
        )
        report_path = render_html(
            screen_clusters, theme_groups, sessions,
            self.settings.project_name, output_dir,
            all_quotes=all_quotes,
            color_scheme=self.settings.color_scheme,
            display_names=display_names,
            people=people,
            transcripts=transcripts,
            analysis=analysis,
        )
        remove_superseded_reports(output_dir, report_path)
        _print_step("Rendered report", time.perf_counter() - t0)

        return PipelineResult(
            project_name=self.settings.project_name,
            participants=sessions,
            raw_transcripts=[],
            clean_transcripts=[],
            screen_clusters=screen_clusters,
            theme_groups=theme_groups,
            output_dir=output_dir,
            report_path=report_path,
            people=people,
            total_quotes=len(all_quotes),
        )


def load_transcripts_from_dir(
    transcripts_dir: Path,
    skipped: list[SkippedFile] | None = None,
    file_hashes: dict[str, str] | None = None,
    labels_from: Path | None = None,
) -> list[PiiCleanTranscript]:
    """Load transcript .txt files from a directory into PiiCleanTranscript objects.

    Expects files named like s1.txt (new layout) or s1_raw.txt (legacy layout)
    with the format::

        # Transcript: s1
        # Source: ...
        # Date: ...
        # Duration: ...

        [HH:MM:SS] [p1] text...

    The bracket token after the timecode is the speaker code (e.g. ``p1``,
    ``m1``).  Legacy files with speaker roles (e.g. ``[PARTICIPANT]``) are
    also accepted.

    A file with no timecoded line (a plain-text transcript, "Interviewer: …")
    yields nothing, and goes in *skipped*, when given, as a format this reader
    does not read, so `analyze` can say so by name rather than drop it (R119).

    *file_hashes*, when given, gets each loaded session's file by its bytes'
    hash, which is how `analyze` records what it analysed (decision #58). A
    session two files claim (a copy beside its original, header unchanged) gets
    no hash: both are loaded as before, and nothing vouches for the pair.

    *labels_from*, when given, is the output folder whose record names each
    session's speaker labels (``speaker_labels.session_speaker_labels``). The
    writer puts a line's label after its code, ``[00:55] [p1] (Speaker A) Um…``;
    a recorded label is then moved out of the words into ``speaker_label``, so
    it never reaches a prompt as speech (27 Nov 2026: a local model copied
    "(Speaker A)" into 58 of 105 quotes' ``verbatim_excerpt``). Anything else in
    a leading bracket, "(laughs)", stays the transcript's own. Without it, the
    label stays in the text, as before.
    """
    import re
    from datetime import datetime, timezone

    from bristlenose.models import INAUDIBLE_TOKEN, SpeakerRole
    from bristlenose.stages.s03_parse_subtitles import decode_text_any_encoding
    from bristlenose.utils.timecodes import parse_header_datetime, parse_timecode

    transcripts: list[PiiCleanTranscript] = []
    claimed: set[str] = set()

    for path in sorted(transcripts_dir.glob("*.txt")):
        if is_os_metadata(path):
            continue
        segments: list[TranscriptSegment] = []
        session_id = ""
        source_file = ""
        session_date = datetime.now(tz=timezone.utc)
        duration = 0.0
        has_lines = False  # anything beyond the `#` header

        # A transcript saved from a Windows editor is UTF-16 or 1252 (R118).
        # One read: the hash below vouches for the bytes parsed here.
        data = path.read_bytes()
        for line in decode_text_any_encoding(data, path.name).splitlines():
            line = line.strip()
            if not line:
                continue

            # Parse header comments
            if line.startswith("# Transcript"):
                # Accept both "s1" (new) and "p1" (legacy) in header
                match = re.search(r":\s*([sp]\d+)", line)
                if match:
                    session_id = match.group(1)
                continue
            if line.startswith("# Source:"):
                source_file = line.split(":", 1)[1].strip()
                continue
            if line.startswith("# Date:"):
                # One reader shared with the server importer — converts an
                # offset rather than overwriting it (H8, docs/time-defects.md).
                parsed = parse_header_datetime(line.split(":", 1)[1])
                if parsed is not None:
                    session_date = parsed
                continue
            if line.startswith("# Duration:"):
                try:
                    duration = parse_timecode(line.split(":", 1)[1].strip())
                except ValueError:
                    pass
                continue
            if line.startswith("#"):
                continue
            has_lines = True

            # Parse transcript lines: [MM:SS] or [H:MM:SS] [speaker_code] text
            # The bracket token is the speaker code (p1, m1, o1, ...) or
            # a legacy speaker role (PARTICIPANT, RESEARCHER, etc.).
            #
            # The leading field is `\d{1,2}` and must stay tolerant. Transcripts
            # are a ROUND-TRIP format — the pipeline writes them and reads them
            # back on resume and re-analysis — so this regex is the reader half
            # of a contract with `format_timecode`. It was `\d{2}` until 22 Aug
            # 2026, when the hour field stopped being zero-padded; a segment at
            # `[1:00:00]` then failed to match and was dropped **silently**, with
            # no error and a short transcript as the only symptom. Tolerance is
            # also permanent backward compatibility: transcripts already on disk
            # carry the old `[01:00:00]` form and must keep loading forever.
            match = re.match(
                r"\[(\d{1,2}:\d{2}(?::\d{2})?)\]\s*(?:\[(\w+)\])?\s*(.*)", line
            )
            if match:
                tc_str, bracket_token, text = match.groups()
                start_time = parse_timecode(tc_str)

                # Interpret bracket token: moderator codes (m1, m2),
                # observer codes (o1), participant codes (p1), or
                # legacy speaker roles (PARTICIPANT, RESEARCHER).
                role = SpeakerRole.UNKNOWN
                speaker_code = ""
                if bracket_token:
                    if bracket_token[0] == "m" and bracket_token[1:].isdigit():
                        role = SpeakerRole.RESEARCHER
                        speaker_code = bracket_token
                    elif bracket_token[0] == "o" and bracket_token[1:].isdigit():
                        role = SpeakerRole.OBSERVER
                        speaker_code = bracket_token
                    elif bracket_token[0] == "p" and bracket_token[1:].isdigit():
                        speaker_code = bracket_token
                    else:
                        try:
                            role = SpeakerRole(bracket_token.lower())
                        except ValueError:
                            pass

                # Our own inaudible token, optionally after a speaker label,
                # is the flag on the way back in: never words.
                inaudible = bool(re.fullmatch(
                    r"(?:\([^)]*\)\s*)?" + re.escape(INAUDIBLE_TOKEN), text.strip(),
                ))
                segments.append(
                    TranscriptSegment(
                        start_time=start_time,
                        end_time=start_time,
                        text="" if inaudible else text,
                        speaker_role=role,
                        speaker_code=speaker_code,
                        source="file",
                        inaudible=inaudible,
                    )
                )

        if not session_id:
            # Derive from filename (s1_raw.txt → s1, legacy p1_raw.txt → p1)
            stem = path.stem.replace("_raw", "").replace("_cooked", "").replace("_clean", "")
            session_id = stem

        # Derive primary participant_id from first p-code in segments
        participant_id = ""
        for seg in segments:
            if seg.speaker_code.startswith("p"):
                participant_id = seg.speaker_code
                break
        if not participant_id:
            # Legacy fallback: if session_id is a p-code, use it
            participant_id = session_id if session_id.startswith("p") else ""

        if segments and labels_from is not None:
            from bristlenose.speaker_labels import session_speaker_labels, split_speaker_label

            # After the loop: the session id may come from the file name, last.
            labels = session_speaker_labels(labels_from, session_id)
            for seg in segments:
                label, words = split_speaker_label(seg.text, labels)
                if label is not None:
                    seg.speaker_label = label
                    # A label the inaudible check above could not see past
                    # ("(Robert (Bob) Smith) [inaudible]") leaves the token.
                    seg.inaudible = words == INAUDIBLE_TOKEN
                    seg.text = "" if seg.inaudible else words

        if segments:
            if file_hashes is not None:
                if session_id in claimed:
                    file_hashes.pop(session_id, None)
                else:
                    file_hashes[session_id] = hash_bytes(data)
            claimed.add(session_id)
            transcripts.append(
                PiiCleanTranscript(
                    session_id=session_id,
                    participant_id=participant_id,
                    source_file=source_file,
                    session_date=session_date,
                    duration_seconds=duration,
                    segments=segments,
                )
            )
        elif skipped is not None:
            from bristlenose.stages.s01_ingest import SkippedFile

            # Lines with no timecodes are a format this reader doesn't read
            # (R119); a header and nothing else is a transcript with nothing in
            # it, emptied by hand (decision #80).
            # Zero bytes is a failed transfer, as for a subtitle file.
            skipped.append(
                SkippedFile(path, UnusableReason.UNSUPPORTED_FORMAT, "no timecoded lines")
                if has_lines
                else SkippedFile(path, UnusableReason.NO_LINES, "no lines")
                if data
                else SkippedFile(path, UnusableReason.EMPTY, "0 bytes")
            )

    return transcripts
