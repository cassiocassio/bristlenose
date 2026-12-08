"""Pipeline manifest — records which stages have completed.

The manifest lives at `<output_dir>/.bristlenose/pipeline-manifest.json`.
It is written after each stage completes so that interrupted runs can
resume from the last completed stage.

On startup, ``run()`` loads an existing manifest and skips stages marked
complete — loading cached intermediate JSON from disk instead of
re-computing.  Stages 1–7 always re-run (fast, no intermediate JSON).
Stages 8–11 are skippable when ``write_intermediate`` was True on the
original run.  Stage 12 (render) always re-runs.
"""

from __future__ import annotations

import json
import logging
import os
from collections.abc import Iterable
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path

from pydantic import BaseModel

logger = logging.getLogger(__name__)


class StageStatus(str, Enum):
    """Status of a single pipeline stage."""

    PENDING = "pending"
    RUNNING = "running"
    COMPLETE = "complete"
    PARTIAL = "partial"  # some sessions (or calls) done, some not
    FAILED = "failed"


class SessionRecord(BaseModel):
    """Completion record for one session within a per-session stage."""

    status: StageStatus
    session_id: str
    completed_at: str | None = None
    provider: str | None = None  # "anthropic", "google", etc.
    model: str | None = None  # "claude-sonnet-4-20250514", etc.
    content_hash: str | None = None  # SHA-256 of the session output file
    #: Fingerprint of what this session's output was computed FROM — its file
    #: list for transcription, its segments for speaker ID, its transcript (and
    #: topic map) for topics and quotes. ``fresh_session_ids`` reuses a record
    #: only when the fingerprint still matches; ``None`` (a record written
    #: before 1 Oct 2026) means "unknown", and unknown is recomputed, never
    #: trusted. The stage-level ``input_hashes`` could not tell one session's
    #: change from another's, which is how a transcript dropped beside an
    #: analysed video was served from the Whisper cache whenever a sibling's
    #: change kept the stage off the full-cache path.
    input_hash: str | None = None
    #: Quote extraction only: how many quotes the model's reply got wrong and the
    #: session went on without (``salvage_items``). ``None`` is none. Kept so a
    #: resumed run, which serves the session from cache, can still say so (owner,
    #: 3 Nov 2026); before, only the run that did the extraction ever did.
    quotes_left_out: int | None = None
    #: Transcription only: what turned this session's recording into words, in
    #: ``TranscriptSegment.source``'s vocabulary (``"apple-speech"``,
    #: ``"mlx-whisper"``, ``"faster-whisper"``), and the model it ran: Whisper's
    #: model name (``whisper_model``), or Apple's asset version when the helper
    #: reports one (it does not yet, so Apple's model is None). Recorded now
    #: because it cannot be backfilled (D6, owner 18 Nov 2026); carried with
    #: the record on a cache hit. An engine of None is no engine (a session
    #: read from a transcript file) or unknown (transcribed before 26 Nov
    #: 2026). Never guessed. Nothing user-facing reads these yet.
    transcription_engine: str | None = None
    transcription_model: str | None = None
    # Phase 1f cost extension — additive, defaults to None for back-compat.
    input_tokens: int | None = None
    output_tokens: int | None = None
    cost_usd_estimate: float | None = None
    price_table_version: str | None = None


class StageRecord(BaseModel):
    """Record for one pipeline stage."""

    status: StageStatus = StageStatus.PENDING
    started_at: str | None = None
    completed_at: str | None = None
    error: str | None = None
    sessions: dict[str, SessionRecord] | None = None  # only for per-session stages
    content_hash: str | None = None  # SHA-256 of the stage output file
    input_hashes: dict[str, str] | None = None  # Phase 2c: hashes of stage inputs


class PipelineManifest(BaseModel):
    """Top-level manifest model.

    Persisted to ``pipeline-manifest.json`` in the ``.bristlenose/``
    directory of the output folder.
    """

    schema_version: int = 1
    project_name: str
    pipeline_version: str
    created_at: str
    updated_at: str
    stages: dict[str, StageRecord] = {}
    total_cost_usd: float = 0.0


# ---------------------------------------------------------------------------
# Stage name constants — keep in sync with pipeline.py
# ---------------------------------------------------------------------------

STAGE_INGEST = "ingest"
STAGE_EXTRACT_AUDIO = "extract_audio"
STAGE_TRANSCRIBE = "transcribe"
STAGE_IDENTIFY_SPEAKERS = "identify_speakers"
STAGE_MERGE_TRANSCRIPT = "merge_transcript"
STAGE_PII_REMOVAL = "pii_removal"
STAGE_TOPIC_SEGMENTATION = "topic_segmentation"
STAGE_QUOTE_EXTRACTION = "quote_extraction"
STAGE_CLUSTER_AND_GROUP = "cluster_and_group"
# Switched by `discussion_lens`; a run with it off writes no record.
STAGE_DISCUSSION = "discussion"
STAGE_RENDER = "render"

# Ordered list for the full `run()` pipeline.
STAGE_ORDER = [
    STAGE_INGEST,
    STAGE_EXTRACT_AUDIO,
    STAGE_TRANSCRIBE,
    STAGE_IDENTIFY_SPEAKERS,
    STAGE_MERGE_TRANSCRIPT,
    STAGE_PII_REMOVAL,
    STAGE_TOPIC_SEGMENTATION,
    STAGE_QUOTE_EXTRACTION,
    STAGE_CLUSTER_AND_GROUP,
    STAGE_DISCUSSION,
    STAGE_RENDER,
]


# ---------------------------------------------------------------------------
# Manifest file name (relative to .bristlenose/)
# ---------------------------------------------------------------------------

MANIFEST_FILENAME = "pipeline-manifest.json"
# The previous run's manifest, held for resume until a run completes. Each run
# writes a fresh manifest and each stage writes its record when it ends, so a
# run stopped part-way leaves no record of the stages it never reached; without
# this the next run redid them for every session. Only the resume decision reads
# it (``resume_manifest``): the manifest itself keeps describing the latest run.
RESUME_FILENAME = "pipeline-manifest.resume.json"


# ---------------------------------------------------------------------------
# Read / write helpers
# ---------------------------------------------------------------------------


def _now_iso() -> str:
    return datetime.now(tz=timezone.utc).isoformat()


def _manifest_path(output_dir: Path) -> Path:
    return output_dir / ".bristlenose" / MANIFEST_FILENAME


def create_manifest(project_name: str, pipeline_version: str) -> PipelineManifest:
    """Create a fresh manifest with all stages pending."""
    now = _now_iso()
    return PipelineManifest(
        project_name=project_name,
        pipeline_version=pipeline_version,
        created_at=now,
        updated_at=now,
    )


def load_manifest(output_dir: Path, *, strict: bool = False) -> PipelineManifest | None:
    """Load the manifest from disk, or return None if it doesn't exist.

    A manifest that will not read (truncated by a power cut or a full disk,
    edited by hand) is treated as absent, with a warning, as an unreadable held
    copy is in ``resume_manifest``: a stage with no record is recomputed, never
    trusted, and the run's next write replaces the file. Until 20 Oct 2026 it
    raised, and ``run`` and ``status`` printed a traceback until the file was
    deleted by hand (R111). ``strict`` raises instead, for a reader that tells
    "not readable yet" from "absent" (the progressive importer).
    """
    path = _manifest_path(output_dir)
    if not path.exists():
        return None
    if strict:
        return PipelineManifest.model_validate_json(path.read_text(encoding="utf-8"))
    try:
        return PipelineManifest.model_validate_json(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:  # ValidationError, UnicodeDecodeError
        # One line, no traceback: `status` has no log handler, so a traceback
        # here reaches the terminal, which is the crash this replaces.
        logger.warning("manifest | unreadable at %s (%s), treated as absent",
                       path, type(exc).__name__)
        return None


def set_aside_unreadable(output_dir: Path) -> Path | None:
    """Keep a copy of a manifest that will not read as ``<name>.damaged-<stamp>``.

    Returns the copy's path, or ``None`` when there was nothing to keep: no
    manifest, one that reads, or one that could not even be opened (an
    ``OSError`` says nothing about its contents). A run calls this before it
    writes its own, so the damaged bytes survive the write (decision #18,
    22 Oct 2026, the rule ``projects.json`` already follows).

    A copy, not a move: the original stays until the run's first write
    replaces it, so a run that ends before that write (an empty folder, a
    Stop during ingest) still leaves a manifest, and the next ``run`` resumes
    rather than refusing the folder for want of ``--clean`` (R111's guard;
    code review of RE#17). If the copy fails, the run's write replaces the
    file as before, and that is logged.
    """
    import shutil

    path = _manifest_path(output_dir)
    try:
        PipelineManifest.model_validate_json(path.read_text(encoding="utf-8"))
        return None
    except OSError:  # absent, or not openable: nothing known about the bytes
        return None
    except ValueError:  # ValidationError, UnicodeDecodeError: it will not read
        pass
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H-%M-%S")
    aside = path.with_name(f"{path.name}.damaged-{stamp}")
    try:
        shutil.copy2(path, aside)
    except OSError:
        logger.warning("manifest | unreadable at %s and could not be copied aside; "
                       "the run's next write replaces it", path, exc_info=True)
        return None
    logger.warning("manifest | unreadable, a copy kept as %s", aside.name)
    return aside


def held_resume_vouches(output_dir: Path) -> bool:
    """A held copy from an unfinished run reads and records a finished stage,
    so ``resume_manifest`` may reuse something from it. A held copy with no
    finished stage vouches for nothing: every stage runs again."""
    held = _resume_path(output_dir)
    try:
        manifest = PipelineManifest.model_validate_json(held.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return any(r.status == StageStatus.COMPLETE for r in manifest.stages.values())


def has_manifest(output_dir: Path) -> bool:
    """A run has been here: the manifest file exists, readable or not."""
    return _manifest_path(output_dir).exists()


def write_manifest(manifest: PipelineManifest, output_dir: Path) -> None:
    """Write the manifest to disk (atomic: write tmp, then replace).

    `replace`, not `rename`: rename onto an existing file raises
    FileExistsError on Windows, and every stage after the first rewrites the
    manifest, so a Windows run died at its second stage (found by the first
    Windows CI run, 5 Oct 2026). `replace` overwrites atomically on both. Retried, because on
    Windows a server reading the manifest (`run_condition`) holds it for the length of the
    read and the replace is refused meanwhile (strict CI, 19 Oct 2026).
    """
    _write_manifest_to(manifest, _manifest_path(output_dir))


def _write_manifest_to(manifest: PipelineManifest, path: Path) -> None:
    from bristlenose.utils.fs import replace_retrying

    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with tmp.open("w", encoding="utf-8") as fh:
        fh.write(manifest.model_dump_json(indent=2))
        # On disk before the replace: otherwise a power cut can leave the
        # renamed file empty, which reads as no record and re-pays every stage.
        fh.flush()
        os.fsync(fh.fileno())
    replace_retrying(tmp, path)


def _resume_path(output_dir: Path) -> Path:
    return output_dir / ".bristlenose" / RESUME_FILENAME


def resume_manifest(output_dir: Path) -> PipelineManifest | None:
    """What the last runs completed, for deciding what this run can reuse.

    The manifest on disk, with every stage it has no record of filled from the
    held copy (``hold_for_resume``). A record on disk always wins: it is newer.
    A filled-in stage is still only reused if its inputs and output file pass
    the checks every cached stage passes, so a stale record costs a recompute,
    never a wrong result. An unreadable held copy is ignored.
    """
    current = load_manifest(output_dir)
    held_path = _resume_path(output_dir)
    if not held_path.exists():
        return current
    try:
        held = PipelineManifest.model_validate_json(held_path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001 — a damaged copy only loses reuse
        logger.warning("resume | held manifest unreadable at %s, ignored", held_path,
                       exc_info=True)
        return current
    if current is None:
        return held
    for stage, record in held.stages.items():
        current.stages.setdefault(stage, record)
    return current


def hold_for_resume(manifest: PipelineManifest | None, output_dir: Path) -> None:
    """Keep ``manifest`` for the next run's resume until a run completes."""
    if manifest is not None:
        _write_manifest_to(manifest, _resume_path(output_dir))


def release_resume(output_dir: Path) -> None:
    """A run completed: its manifest holds everything, so drop the held copy."""
    _resume_path(output_dir).unlink(missing_ok=True)


def mark_stage_running(manifest: PipelineManifest, stage: str) -> None:
    """Mark a stage as running and update the manifest timestamp."""
    manifest.stages[stage] = StageRecord(
        status=StageStatus.RUNNING,
        started_at=_now_iso(),
    )
    manifest.updated_at = _now_iso()


def _is_content_empty(path: Path | None) -> bool:
    """True iff ``path`` exists and is empty / content-equivalent-to-empty.

    Used by ``mark_stage_complete`` to refuse recording completion when the
    stage produced no usable output. Without this guard, a stage that
    abandoned mid-flight could still stamp the manifest as COMPLETE with a
    valid ``content_hash`` of an empty intermediate JSON file (`b"[]"`),
    and the next run would read `(cached)` and re-render an empty report —
    the cache-poisoning bug A4 closes structurally at the source.

    Returns False when ``path`` is None or absent: nothing to refuse, caller
    proceeds as usual. Non-JSON paths return False unless zero-byte (rare
    for our intermediates; defensive).
    """
    if path is None or not path.exists():
        return False
    if path.stat().st_size == 0:
        return True
    if path.suffix == ".json":
        try:
            parsed = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return False  # malformed — let the next layer fail loudly
        # Empty array / empty object / explicit null / whitespace-only string
        if parsed in ([], {}, None):
            return True
        if isinstance(parsed, str) and not parsed.strip():
            return True
    return False


def mark_stage_complete(
    manifest: PipelineManifest,
    stage: str,
    content_hash: str | None = None,
    input_hashes: dict[str, str] | None = None,
    output_path: Path | None = None,
    partial: bool = False,
) -> None:
    """Mark a stage as complete and update the manifest timestamp.

    ``partial=True`` records a stage that finished with some of its work
    failed — one of cluster and group's two calls, whose fallback is on
    disk — as PARTIAL, with no ``completed_at``: the output stays for the
    report, and the next run does the stage again rather than serve the
    fallback from cache.

    When ``output_path`` is provided and the file is empty (zero-length OR
    content-equivalent-to-empty for JSON: ``[]`` / ``{}`` / ``null``), the
    manifest is **not** mutated — a warning is logged and the next run will
    re-execute the stage. This closes the A4 cache-poisoning bug at the
    source: even if a caller forgets to add an abandon-check, the manifest
    refuses to record completion for empty output.

    Callers should always pass ``output_path`` when the stage writes an
    intermediate file. Legacy callers without the kwarg get the old
    behaviour (always-mark-complete) and are protected by the call-site
    abandon-checks in pipeline.py.
    """
    if _is_content_empty(output_path):
        logger.warning(
            "manifest.refuse_empty_complete stage=%s path=%s — "
            "next run will re-execute this stage",
            stage,
            output_path,
        )
        return
    record = manifest.stages.get(stage, StageRecord())
    # A per-session stage may NOT claim COMPLETE over its own session records.
    # `_is_stage_cached` gates on `status == COMPLETE` and short-circuits the
    # whole per-session resume path, so a stage that lost a session and marked
    # itself complete is cached whole and the lost session is never retried —
    # which is exactly what happened between `6277eabe` and this change:
    # excluding the failed session from `sessions` made the record honest and
    # left it unread. Deriving instead means one failure of ten yields PARTIAL,
    # `_is_stage_cached` says no, and the per-session branch runs.
    #
    # Non-per-session stages (`sessions is None`) keep the old behaviour
    # unchanged — there is nothing to derive from.
    if partial:
        derived = StageStatus.PARTIAL
        record.completed_at = None  # even over an earlier COMPLETE record
    else:
        derived = (
            _derive_stage_status(record) if record.sessions else StageStatus.COMPLETE
        )
    record.status = derived
    if derived == StageStatus.COMPLETE:
        record.completed_at = _now_iso()
    if content_hash is not None:
        record.content_hash = content_hash
    if input_hashes is not None:
        record.input_hashes = input_hashes
    manifest.stages[stage] = record
    manifest.updated_at = _now_iso()


def mark_session_complete(
    manifest: PipelineManifest,
    stage: str,
    session_id: str,
    provider: str | None = None,
    model: str | None = None,
    content_hash: str | None = None,
    input_hash: str | None = None,
    left_out: int | None = None,
    engine: str | None = None,
    engine_model: str | None = None,
) -> None:
    """Mark a single session as complete within a per-session stage.

    The overall stage status stays RUNNING — call ``mark_stage_complete()``
    after all sessions are done.  If the pipeline crashes before that call,
    the stage is left as RUNNING and ``_is_stage_cached()`` returns False,
    which triggers the per-session resume path on the next run.

    ``input_hash`` is the fingerprint of what the session was computed from
    (see ``SessionRecord.input_hash``); pass it so the next run can tell a
    still-valid record from a stale one.
    """
    record = manifest.stages.get(stage)
    if record is None:
        record = StageRecord(status=StageStatus.RUNNING, started_at=_now_iso())
        manifest.stages[stage] = record
    if record.sessions is None:
        record.sessions = {}
    record.sessions[session_id] = SessionRecord(
        status=StageStatus.COMPLETE,
        session_id=session_id,
        completed_at=_now_iso(),
        provider=provider,
        model=model,
        content_hash=content_hash,
        input_hash=input_hash,
        quotes_left_out=left_out or None,
        transcription_engine=engine,
        transcription_model=engine_model,
    )
    manifest.updated_at = _now_iso()


def quotes_left_out_by_session(
    manifest: PipelineManifest | None, stage: str, session_ids: set[str],
) -> dict[str, int]:
    """``{session_id: n}`` for the sessions in *session_ids* whose COMPLETE record
    says the stage went on without *n* quotes. Reads only; never mutates."""
    record = manifest.stages.get(stage) if manifest is not None else None
    if record is None or not record.sessions:
        return {}
    return {
        sid: rec.quotes_left_out
        for sid, rec in record.sessions.items()
        if sid in session_ids and rec.status == StageStatus.COMPLETE and rec.quotes_left_out
    }


def fresh_session_ids(
    manifest: PipelineManifest | None,
    stage: str,
    current: dict[str, str],
    *,
    accept: dict[str, str] | list[dict[str, str]] | None = None,
) -> set[str]:
    """Session ids whose cached output can be reused: COMPLETE, and computed
    from exactly the inputs they would be computed from now.

    ``current`` maps every session the run holds to its present fingerprint.
    A record whose ``input_hash`` is ``None`` is never fresh: it was written
    before fingerprints existed and cannot say what it is good for, so it is
    recomputed. A session absent from ``current`` is not fresh either — it is
    no longer in the project.

    ``accept`` is an older spelling of the same inputs, per session, or a list
    of them — the transcription fingerprints manifests carried before content
    keys (the relative-path form of 12–15 Oct 2026, the absolute-path form
    before it). A record matching it is fresh too; ``carry_forward_sessions``
    then stamps the record with ``current``, which is the whole migration: the
    first run after the upgrade pays nothing and the project is move-safe
    from then on.
    """
    olds = [accept] if isinstance(accept, dict) else (accept or [])
    fresh: set[str] = set()
    for sid in get_completed_session_ids(manifest, stage):
        record = manifest.stages[stage].sessions[sid]  # type: ignore[union-attr, index]
        if record.input_hash is None:
            continue
        if current.get(sid) == record.input_hash:
            fresh.add(sid)
        elif any(old.get(sid) == record.input_hash for old in olds):
            fresh.add(sid)
    return fresh


def carry_forward_sessions(
    manifest: PipelineManifest,
    prev_manifest: PipelineManifest | None,
    stage: str,
    keep: set[str],
    input_hashes: dict[str, str],
) -> None:
    """Copy the per-session records in ``keep`` from the previous manifest into
    this run's, each stamped with its current fingerprint.

    A session in ``keep`` that the previous manifest has no record for (a
    manifest written before per-session records, or a full-cache hit on a
    stage that never recorded sessions) gets a fresh COMPLETE record. That is
    honest on the one path that calls it with such a manifest — the
    full-cache hit, whose stage-level hash has just proved every input
    unchanged — and it is what gives a legacy project fingerprints to work
    from on its next run instead of recomputing everything.

    Never mutates ``prev_manifest``.
    """
    record = manifest.stages.get(stage)
    if record is None:
        record = StageRecord(status=StageStatus.RUNNING, started_at=_now_iso())
        manifest.stages[stage] = record
    if record.sessions is None:
        record.sessions = {}
    prev_sessions: dict[str, SessionRecord] = {}
    if prev_manifest is not None:
        prev_record = prev_manifest.stages.get(stage)
        if prev_record is not None and prev_record.sessions:
            prev_sessions = prev_record.sessions
    for sid in sorted(keep):
        prev = prev_sessions.get(sid)
        if prev is not None and prev.status == StageStatus.COMPLETE:
            record.sessions[sid] = prev.model_copy(update={"input_hash": input_hashes.get(sid)})
        else:
            record.sessions[sid] = SessionRecord(
                status=StageStatus.COMPLETE,
                session_id=sid,
                completed_at=_now_iso(),
                input_hash=input_hashes.get(sid),
            )
    manifest.updated_at = _now_iso()


def mark_session_failed(
    manifest: PipelineManifest,
    stage: str,
    session_id: str,
    provider: str | None = None,
    model: str | None = None,
) -> None:
    """Record that one session of a per-session stage did NOT succeed.

    The counterpart to ``mark_session_complete``, and the reason it exists:
    **absence is not a state.** Omitting a failed session leaves a map that
    reads `{COMPLETE, COMPLETE}` — indistinguishable from a stage where the
    third session was never attempted — so ``_derive_stage_status`` returns
    COMPLETE and the stage caches whole. Writing FAILED makes the same map
    derive PARTIAL, which is what routes the next run down the per-session
    branch so the session is retried.

    ``get_completed_session_ids`` filters on ``status == COMPLETE``, so a
    FAILED record is still correctly excluded from the cached set — recording
    the failure costs nothing and buys the derivation.
    """
    record = manifest.stages.get(stage)
    if record is None:
        record = StageRecord(status=StageStatus.RUNNING, started_at=_now_iso())
        manifest.stages[stage] = record
    if record.sessions is None:
        record.sessions = {}
    record.sessions[session_id] = SessionRecord(
        status=StageStatus.FAILED,
        session_id=session_id,
        provider=provider,
        model=model,
    )
    manifest.updated_at = _now_iso()


def _derive_stage_status(record: StageRecord) -> StageStatus:
    """Derive overall stage status from session-level records.

    If there are no session records, returns the current status unchanged.
    """
    if record.sessions is None:
        return record.status
    statuses = {s.status for s in record.sessions.values()}
    if all(s == StageStatus.COMPLETE for s in statuses):
        return StageStatus.COMPLETE
    if any(s == StageStatus.COMPLETE for s in statuses):
        return StageStatus.PARTIAL
    return StageStatus.PENDING


def sessions_still_to_analyse(
    manifest: PipelineManifest | None,
    session_ids: Iterable[str],
) -> int:
    """How many of these sessions the LLM stages will have to run for: those the manifest does
    not record as through quote extraction (N170).

    The pre-run cost estimate used to price every session in the study, so adding one interview
    to thirty printed the price of thirty (about $2.35 for about $0.11). The per-session caches
    are decided stage by stage, later, from fingerprints that need upstream output the estimate
    cannot wait for; the manifest's own record is the nearest answer, and the same one that
    decides what is skipped for a transcript that has not changed. A session whose transcript was
    edited since still reads as done here, so the figure is the cost of the new work, not a quote.
    No manifest (a first run) is every session.
    """
    return len(session_ids_still_to_analyse(manifest, session_ids))


def session_ids_still_to_analyse(
    manifest: PipelineManifest | None,
    session_ids: Iterable[str],
) -> list[str]:
    """The sessions `sessions_still_to_analyse` counts, by id, in the order given, so the
    estimate can price each by its length."""
    done = get_completed_session_ids(manifest, STAGE_QUOTE_EXTRACTION)
    return [sid for sid in session_ids if sid not in done]


def get_completed_session_ids(
    manifest: PipelineManifest | None,
    stage: str,
) -> set[str]:
    """Return session_ids marked complete in a per-session stage."""
    if manifest is None:
        return set()
    record = manifest.stages.get(stage)
    if record is None or record.sessions is None:
        return set()
    return {
        sid
        for sid, sr in record.sessions.items()
        if sr.status == StageStatus.COMPLETE
    }
