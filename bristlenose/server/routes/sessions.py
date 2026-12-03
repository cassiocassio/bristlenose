"""Sessions API endpoint."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path as _Path
from urllib.parse import quote as _quote

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session

from bristlenose.server import speaker_slots
from bristlenose.server.journey import derive_journeys_with_anchors
from bristlenose.server.models import (
    Project,
    SessionSpeaker,
    SourceFile,
)
from bristlenose.server.models import (
    Session as SessionModel,
)
from bristlenose.server.routes.reanalyse import needs_reanalysis
from bristlenose.server.speaker_slots import is_recoded_out, is_team, slot_map
from bristlenose.utils.timecodes import iso_utc

router = APIRouter(prefix="/api")


# ---------------------------------------------------------------------------
# Response models
# ---------------------------------------------------------------------------


class SpeakerResponse(BaseModel):
    """A speaker in a session."""

    #: The identity's code (``m2`` for the study's second moderator), or
    #: ``m?`` when nothing has identified this slot — never another session's.
    speaker_code: str
    name: str
    role: str
    #: False while the name is the pipeline's proposal (see SessionSpeaker).
    name_confirmed: bool = False
    #: The two stored names behind ``name``. An undo restores a slot to exactly
    #: what it held, and ``name`` alone cannot say which of the two it was.
    full_name: str = ""
    short_name: str = ""
    #: The transcript's own token for this speaker in this session (``m1``):
    #: the slot. Distinct within a session where ``speaker_code`` may not be.
    slot_code: str = ""
    #: The person a moderator or observer slot points at (their ``uuid``), so
    #: a pick, and the undo of one, can name the person rather than a name two
    #: people may share. Empty on ``m?`` and always on participants: a
    #: participant's uuid would link them across studies in an anonymised export.
    person: str = ""
    #: How many paragraphs of the session are credited to this speaker
    #: (``Slot.paragraphs``). The transcript's Paragraph scope leaves out *New
    #: moderator* on an unknown moderator's only paragraph, where it would make
    #: an unknown out of an unknown and change nothing (design-people.md §L4 P4).
    paragraphs: int = 0


class SourceFileResponse(BaseModel):
    """A source file linked to a session."""

    path: str
    file_type: str
    filename: str


class JourneyStepResponse(BaseModel):
    """One screen in the session journey, with its first-moment anchor.

    ``start_seconds`` deep-links to the transcript (``#t-<seconds>``) so the
    Sessions lens can drill straight into that moment.
    """

    label: str
    start_seconds: float


class SessionResponse(BaseModel):
    """A single session row for the sessions table."""

    session_id: str
    session_number: int
    session_date: str | None
    duration_seconds: float
    has_media: bool
    has_video: bool
    thumbnail_url: str | None = None
    speakers: list[SpeakerResponse]
    #: Moderators and observers no paragraph of the session is credited to
    #: (design-people.md §L4 P1): not drawn, so not in ``speakers``. Read only
    #: where a hidden speaker is still somebody — the people a picker offers
    #: (a hidden "Ana" still blocks a second "Ana", §J8.11) and the Paragraph
    #: scope's move targets (a named one is a place to put a paragraph back).
    #: An export leaves it empty.
    empty_speakers: list[SpeakerResponse] = []
    journey_labels: list[str]
    journey: list[JourneyStepResponse]
    sentiment_counts: dict[str, int]
    source_files: list[SourceFileResponse]
    #: A speaker here was recoded into or out of participant and the run that
    #: extracts the right quotes has not happened (§J7 R3).
    needs_reanalysis: bool = False
    #: During a first analysis (docs/design-progressive-lenses.md §2): open it
    #: (``readable``), being worked on now (``processing``), or known and
    #: waiting its turn (``waiting``). Every row of a finished project is
    #: ``readable``.
    state: str = "readable"
    #: ``state == "failed"`` only: why no transcript came out of the session, as
    #: an ``UnusableReason`` value, or None when the run did not say. The SPA
    #: words it; the row keeps the session's number (ids are stable keys).
    failure_reason: str | None = None


class SessionsListResponse(BaseModel):
    """Full response for the sessions endpoint."""

    sessions: list[SessionResponse]
    moderator_names: list[str]
    observer_names: list[str]
    source_folder_uri: str


class VideoMapResponse(BaseModel):
    """Video/audio map for the popout player."""

    video_map: dict[str, str]
    player_url: str
    #: Sessions whose recording is sound only: the notebook offers them no clip
    #: (docs/design-notebook.md §10). From the file's recorded type, so no client
    #: keeps a second list of audio extensions.
    audio_only: list[str] = []


# ---------------------------------------------------------------------------
# Database dependency
# ---------------------------------------------------------------------------


def _get_db(request: Request) -> Session:
    """Get the database session from app state."""
    db: Session = request.app.state.db_factory()
    return db


# ---------------------------------------------------------------------------
# Endpoint
# ---------------------------------------------------------------------------


@router.get("/projects/{project_id}/sessions", response_model=SessionsListResponse)
def get_sessions(
    project_id: int,
    request: Request,
    db: Session = Depends(_get_db),
) -> SessionsListResponse:
    """Return all sessions for a project with full data for the sessions table."""
    try:
        project = db.get(Project, project_id)
        if not project:
            raise HTTPException(status_code=404, detail="Project not found")

        sessions = (
            db.query(SessionModel)
            .filter_by(project_id=project_id)
            .order_by(SessionModel.session_number)
            .all()
        )

        # --- Build journey steps (label + first-moment anchor) per participant ---
        participant_journeys = derive_journeys_with_anchors(db, project_id)

        # --- Build sentiment counts per session ---
        sentiment_by_session = _aggregate_sentiments(db, project_id)

        # --- Collect moderator/observer names ---
        all_moderator_names: list[str] = []
        all_observer_names: list[str] = []

        slots = slot_map(db, project_id)
        rows: list[SessionResponse] = []
        for sess in sessions:
            # Speakers
            speakers_data: list[SpeakerResponse] = []
            empty_data: list[SpeakerResponse] = []
            for sp in sorted(sess.session_speakers, key=_speaker_sort_key):
                slot = slots[(sess.session_id, sp.speaker_code)]
                name = slot.name

                (speakers_data if slot.shown else empty_data).append(
                    SpeakerResponse(
                        speaker_code=slot.code,
                        name=name,
                        role=sp.speaker_role,
                        name_confirmed=sp.name_confirmed,
                        full_name=slot.full_name,
                        short_name=slot.person.short_name if slot.person else "",
                        slot_code=sp.speaker_code,
                        # A moderator's or observer's only: a participant's
                        # uuid could link them across studies. A recode out of
                        # participant is undone through the slot's own memory
                        # (``participant_person_id``), not the uuid.
                        person=(
                            slot.person.uuid
                            if slot.person is not None and is_team(sp)
                            else ""
                        ),
                        paragraphs=slot.paragraphs,
                    )
                )

                # Track moderators/observers: the ones shown (§L4 P1).
                if not slot.shown:
                    continue
                if sp.speaker_role == "researcher" and name:
                    if name not in all_moderator_names:
                        all_moderator_names.append(name)
                elif sp.speaker_role == "observer" and name:
                    if name not in all_observer_names:
                        all_observer_names.append(name)

            # Source files
            source_files: list[SourceFileResponse] = []
            for sf in sess.source_files:
                filename = _Path(sf.path).name
                source_files.append(
                    SourceFileResponse(
                        path=sf.path,
                        file_type=sf.file_type,
                        filename=filename,
                    )
                )

            # Journey: merge all participants' screen steps for this session.
            # Dedup by label (keep first occurrence + its anchor).
            session_pids = [
                sp.speaker_code for sp in sess.session_speakers
                if sp.speaker_code.startswith("p") and not is_recoded_out(sp)
            ]
            journey: list[JourneyStepResponse] = []
            seen_labels: set[str] = set()
            for pid in session_pids:
                for step in participant_journeys.get(pid, []):
                    if step.label not in seen_labels:
                        seen_labels.add(step.label)
                        journey.append(
                            JourneyStepResponse(
                                label=step.label,
                                start_seconds=step.start_seconds,
                            )
                        )
            journey_labels = [step.label for step in journey]

            # Sentiment counts
            sentiment_counts = sentiment_by_session.get(sess.session_id, {})

            # Thumbnail URL (relative path served by StaticFiles mount).
            thumbnail_url: str | None = None
            if sess.thumbnail_path:
                thumbnail_url = f"/report/{sess.thumbnail_path}"

            rows.append(
                SessionResponse(
                    session_id=sess.session_id,
                    session_number=sess.session_number,
                    session_date=iso_utc(sess.session_date),
                    duration_seconds=sess.duration_seconds,
                    has_media=sess.has_media,
                    has_video=sess.has_video,
                    thumbnail_url=thumbnail_url,
                    speakers=speakers_data,
                    empty_speakers=empty_data,
                    journey_labels=journey_labels,
                    needs_reanalysis=any(
                        needs_reanalysis(slots[(sess.session_id, sp.speaker_code)])
                        for sp in sess.session_speakers
                        if (sess.session_id, sp.speaker_code) in slots
                    ),
                    journey=journey,
                    sentiment_counts=sentiment_counts,
                    source_files=source_files,
                )
            )

        rows = _with_unread_sessions(rows, request)

        # Source folder URI (from first session's first source file).
        source_folder_uri = ""
        for sess in sessions:
            if sess.source_files:
                p = _Path(sess.source_files[0].path).parent.resolve()
                source_folder_uri = p.as_uri()
                break

        return SessionsListResponse(
            sessions=rows,
            moderator_names=all_moderator_names,
            observer_names=all_observer_names,
            source_folder_uri=source_folder_uri,
        )
    finally:
        db.close()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _with_unread_sessions(
    rows: list[SessionResponse], request: Request,
) -> list[SessionResponse]:
    """During a first analysis, every session ingest found, in session order.

    The imported ones keep their rows; the rest come from the session list
    ingest wrote, carrying the facts it knew (number, start, duration, source)
    and nothing it did not — speakers, sentiment and thumbnail stay empty
    until the session is readable.
    """
    from bristlenose.output_paths import project_output_dir
    from bristlenose.server.lens_readiness import read_ingest_facts, session_states

    progress = getattr(request.app.state, "progress", None)
    project_dir = getattr(request.app.state, "project_dir", None)
    if project_dir is None:
        return rows
    facts = read_ingest_facts(project_output_dir(project_dir))
    if not facts:
        return rows
    if progress is None:
        return _with_failed_sessions(rows, facts, project_output_dir(project_dir))
    have = {r.session_id: r for r in rows}
    # A row the database holds is readable: progress only moves forward
    # (§3 principle 4), even when a resumed run's fresh manifest has not yet
    # recorded what an earlier attempt delivered.
    states = session_states(facts, frozenset(have), running=not progress.ended)
    out: list[SessionResponse] = []
    for f in facts:
        sid = str(f.get("session_id", ""))
        row = have.pop(sid, None)
        if row is not None:
            out.append(row)
            continue
        state = states.get(sid, "waiting")
        source = str(f.get("source") or "")
        duration = f.get("duration_seconds")
        number = f.get("session_number")
        start = f.get("start")
        out.append(SessionResponse(
            session_id=sid,
            session_number=number if isinstance(number, int) else 0,
            session_date=iso_utc(_parse_iso(start)) if isinstance(start, str) else None,
            duration_seconds=float(duration) if isinstance(duration, (int, float)) else 0.0,
            has_media=bool(f.get("transcribes")) or bool(f.get("has_video")),
            has_video=bool(f.get("has_video")),
            speakers=[],
            journey_labels=[],
            journey=[],
            sentiment_counts={},
            source_files=[SourceFileResponse(path=source, file_type="", filename=source)]
            if source else [],
            state=state,
        ))
    # Anything imported that ingest did not list (it cannot happen in one run,
    # but never drop a row the database holds).
    out.extend(have.values())
    return out


#: The reasons a session can end with no transcript that the row words. A failure with any other
#: reason (a set-aside duplicate, a file added later, an unsupported format) is not a missing
#: session, and one with no reason is not stated: the row needs evidence, not just a gap.
FAILED_ROW_REASONS = frozenset({
    "empty", "incomplete", "not_a_recording", "no_audio", "no_speech", "no_lines",
    "notes_only", "no_transcript", "unreadable",
})


def _failure_reasons(output_dir: _Path) -> tuple[dict[str, str], dict[str, str]]:
    """The last finished run's per-file failure reasons: by session id and by file name."""
    from bristlenose.events import RunCancelledEvent, RunCompletedEvent, RunFailedEvent, read_events

    by_session: dict[str, str] = {}
    by_file: dict[str, str] = {}
    try:
        events = read_events(output_dir / ".bristlenose" / "pipeline-events.jsonl")
    except OSError:
        return by_session, by_file
    last = next(
        (e for e in reversed(events)
         if isinstance(e, (RunCompletedEvent, RunFailedEvent, RunCancelledEvent))),
        None,
    )
    # Only a run that completed imported its sessions; after a cancelled or failed
    # run an absent session is unfinished, not failed.
    summary = getattr(last, "summary", None) if isinstance(last, RunCompletedEvent) else None
    if summary is None:
        return by_session, by_file
    for stage in (summary.ingest, summary.transcripts):
        for failure in (stage.failed if stage else []):
            reason = failure.cause.reason
            if reason is None or reason.value not in FAILED_ROW_REASONS:
                continue
            if failure.session_id:
                by_session.setdefault(failure.session_id, reason.value)
            if failure.source_file:
                by_file.setdefault(failure.source_file, reason.value)
    return by_session, by_file


def _with_failed_sessions(
    rows: list[SessionResponse], facts: list[dict[str, object]], output_dir: _Path,
) -> list[SessionResponse]:
    """A finished project's sessions that produced no transcript, kept in number order.

    Ingest numbered them and the database never got a row, so the list read
    #1, #3, #5 with the missing numbers unexplained (BR-15). Each comes back as a
    ``failed`` row carrying the facts ingest knew and the reason the run gave.
    """
    have = {r.session_id for r in rows}
    missing = [f for f in facts if str(f.get("session_id", "")) not in have]
    if not missing:
        return rows
    from bristlenose.events import tail_run_state

    # A run in flight has not imported its sessions yet: a gap then is waiting,
    # not failing.
    try:
        if tail_run_state(output_dir / ".bristlenose" / "pipeline-events.jsonl").in_flight:
            return rows
    except OSError:
        return rows  # cannot tell whether a run is in flight: say nothing
    by_session, by_file = _failure_reasons(output_dir)
    out = list(rows)
    for f in missing:
        sid = str(f.get("session_id", ""))
        number = f.get("session_number")
        if not sid or not isinstance(number, int):
            continue
        source = _Path(str(f.get("source") or "")).name
        reason = by_session.get(sid) or by_file.get(source)
        if reason is None:
            continue  # nothing says this session failed: a gap is not evidence
        start = f.get("start")
        out.append(SessionResponse(
            session_id=sid,
            session_number=number,
            session_date=iso_utc(_parse_iso(start)) if isinstance(start, str) and _parse_iso(start) else None,
            duration_seconds=0.0,
            has_media=False,
            has_video=False,
            speakers=[],
            journey_labels=[],
            journey=[],
            sentiment_counts={},
            source_files=[SourceFileResponse(path=source, file_type="", filename=source)]
            if source else [],
            state="failed",
            failure_reason=reason,
        ))
    out.sort(key=lambda r: r.session_number)
    return out


def _parse_iso(value: str) -> datetime | None:
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def _speaker_sort_key(sp: SessionSpeaker) -> tuple[int, int]:
    """Sort speakers: moderators first, then participants, then observers."""
    prefix_order = {"m": 0, "p": 1, "o": 2}
    code = sp.speaker_code
    prefix = prefix_order.get(code[0], 3) if code else 3
    num = int(code[1:]) if len(code) > 1 and code[1:].isdigit() else 0
    return (prefix, num)




def _aggregate_sentiments(
    db: Session,
    project_id: int,
) -> dict[str, dict[str, int]]:
    """Aggregate sentiment counts by session_id.

    Returns session_id → {sentiment: count}. A hidden quote counts nowhere
    (owner, 22 Oct 2026): these are the Sessions lens row's sentiment bars.
    """
    quotes = speaker_slots.analysis_quotes(db, project_id)
    result: dict[str, dict[str, int]] = {}
    for q in quotes:
        if q.sentiment:
            if q.session_id not in result:
                result[q.session_id] = {}
            result[q.session_id][q.sentiment] = (
                result[q.session_id].get(q.sentiment, 0) + 1
            )
    return result


@router.get("/projects/{project_id}/video-map", response_model=VideoMapResponse)
def get_video_map(
    project_id: int,
    request: Request,
    db: Session = Depends(_get_db),
) -> VideoMapResponse:
    """Return the video/audio map and player URL for a project.

    Maps session IDs and participant speaker codes to ``/media/`` HTTP paths.
    Mirrors the logic in ``render_html._build_video_map()`` — prefers video
    files over audio.
    """
    try:
        project = db.get(Project, project_id)
        if not project:
            raise HTTPException(status_code=404, detail="Project not found")

        project_dir: _Path | None = getattr(request.app.state, "project_dir", None)

        sessions = (
            db.query(SessionModel)
            .filter_by(project_id=project_id)
            .all()
        )

        video_map: dict[str, str] = {}
        audio_only: list[str] = []
        for sess in sessions:
            # Prefer video over audio (same heuristic as _build_video_map)
            chosen: SourceFile | None = None
            for ftype in ("video", "audio"):
                for sf in sess.source_files:
                    if sf.file_type == ftype:
                        chosen = sf
                        break
                if chosen is not None:
                    break

            if chosen is None:
                continue

            media_uri = _file_to_media_uri(chosen.path, project_dir)
            video_map[sess.session_id] = media_uri
            if chosen.file_type != "video":
                audio_only.append(sess.session_id)
            # Also key by participant speaker codes (for quote-level lookups)
            for sp in sess.session_speakers:
                if sp.speaker_code.startswith("p"):
                    video_map[sp.speaker_code] = media_uri

        return VideoMapResponse(
            video_map=video_map,
            player_url="/report/assets/bristlenose-player.html",
            audio_only=audio_only,
        )
    finally:
        db.close()


def _file_to_media_uri(file_path: str, project_dir: _Path | None) -> str:
    """Convert an absolute file path to a ``/media/`` HTTP URI.

    Strips the ``project_dir`` prefix so the remainder is a relative path
    under ``/media/``, percent-encoded (``/`` kept). The player assigns this
    string to ``video.src`` as it stands, and the SPA wraps it in
    ``encodeURIComponent`` only to carry it through the player's URL hash —
    which the player decodes once. So the one encoding lives here: an unencoded
    ``#`` in "Participant #3.mp4" started a fragment and a ``?`` a query, the
    browser asked for the cut-off path, and the recording never played (N173).
    """
    p = _Path(file_path)
    if project_dir is not None:
        try:
            rel = p.resolve().relative_to(project_dir.resolve())
            return "/media/" + _quote(rel.as_posix(), safe="/")
        except ValueError:
            pass
    return "/media/" + _quote(p.name, safe="/")
