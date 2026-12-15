"""Dashboard API endpoint — stats, featured quotes, nav lists, coverage."""

from __future__ import annotations

from collections import Counter

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session

from bristlenose.output_paths import project_output_dir
from bristlenose.server import quote_times, speaker_slots
from bristlenose.server.db import refuse_if_changed_elsewhere
from bristlenose.server.export_core import pick_featured_quotes
from bristlenose.server.grounding import quote_dom_id
from bristlenose.server.heading_names import HeadingNames, section_anchor, theme_anchor
from bristlenose.server.models import (
    Project,
    Quote,
    QuoteState,
    QuoteTag,
    ScreenCluster,
    SessionSpeaker,
    ThemeGroup,
    TranscriptSegment,
)
from bristlenose.server.models import Session as SessionModel
from bristlenose.server.speaker_slots import slot_map
from bristlenose.stages.s06_merge_transcript import reading_length
from bristlenose.stages.s12_render_output import (
    read_pipeline_metadata,
    write_pipeline_metadata,
)
from bristlenose.utils.timecodes import format_duration_human, format_duration_human_cell, iso_utc

router = APIRouter(prefix="/api")

# Sentiment order for the sparkline (positive → negative, matching render_html)
_SENTIMENT_ORDER = [
    "satisfaction", "delight", "confidence", "surprise",
    "doubt", "confusion", "frustration",
]


# ---------------------------------------------------------------------------
# Response models
# ---------------------------------------------------------------------------


class StatsResponse(BaseModel):
    """Dashboard stat card counts."""

    session_count: int
    total_duration_seconds: float
    total_duration_human: str
    total_words: int
    quotes_count: int
    sections_count: int
    themes_count: int
    ai_tags_count: int
    user_tags_count: int


class DashboardSpeakerResponse(BaseModel):
    """A speaker in a dashboard session row."""

    speaker_code: str
    name: str
    role: str


class DashboardSessionResponse(BaseModel):
    """A compact session row for the dashboard table."""

    session_id: str
    session_number: int
    session_date: str | None
    duration_seconds: float
    duration_human: str
    speakers: list[DashboardSpeakerResponse]
    source_filename: str
    has_media: bool
    sentiment_counts: dict[str, int]


class FeaturedQuoteResponse(BaseModel):
    """A featured quote for the dashboard carousel."""

    dom_id: str
    text: str
    participant_id: str
    session_id: str
    speaker_name: str
    start_timecode: float
    end_timecode: float
    #: When the first word is said: the label and the seek (``quote_times``).
    speech_start: float
    #: When the last word finishes: where the card's glow stops.
    speech_end: float
    sentiment: str | None
    intensity: int
    researcher_context: str | None
    rank: int
    has_media: bool
    is_starred: bool
    is_hidden: bool


class NavItem(BaseModel):
    """A section or theme navigation entry."""

    label: str
    anchor: str


class OmittedSegmentResponse(BaseModel):
    """A transcript segment that wasn't extracted as a quote."""

    speaker_code: str
    start_time: float
    text: str
    session_id: str  # string session ID for navigateToSession()


class SessionOmittedResponse(BaseModel):
    """Omitted content for one session."""

    session_number: int
    session_id: str
    full_segments: list[OmittedSegmentResponse]
    fragments_html: str  # pre-formatted "Okay. (4×), Yeah. (2×)"


class CoverageResponse(BaseModel):
    """Transcript coverage statistics for the dashboard."""

    pct_in_report: int
    pct_moderator: int
    pct_omitted: int
    omitted_by_session: list[SessionOmittedResponse]


class DashboardResponse(BaseModel):
    """Full response for the dashboard endpoint."""

    stats: StatsResponse
    sessions: list[DashboardSessionResponse]
    featured_quotes: list[FeaturedQuoteResponse]
    sections: list[NavItem]
    themes: list[NavItem]
    moderator_header: str
    observer_header: str
    coverage: CoverageResponse | None


class ProjectInfoResponse(BaseModel):
    """Lightweight project info for the report header."""

    project_name: str
    session_count: int
    participant_count: int
    #: Did the run that produced this output redact PII before analysing?
    #: The report header states it when true and says nothing when false —
    #: a "not redacted" line on every report is noise, and faintly alarming
    #: to a client who never asked the question.
    #:
    #: This endpoint is one of the payloads baked into the offline HTML
    #: export, so the same field serves the live report and the file a
    #: researcher hands over. Defaults False so a project whose row predates
    #: the column reads as un-redacted and the header simply stays quiet.
    #:
    #: NOT the export "Anonymise" checkbox, which strips participant display
    #: names at export time by choice. This is a fact about the transcript
    #: text, decided by a pipeline run.
    pii_redacted: bool = False


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _get_db(request: Request) -> Session:
    """Get the database session from app state."""
    db: Session = request.app.state.db_factory()
    return db


def _check_project(db: Session, project_id: int) -> Project:
    """Return the project or raise 404."""
    project = db.get(Project, project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    return project


def _quote_dom_id(quote: Quote) -> str:
    """The quote's DOM id (``grounding.quote_dom_id``)."""
    return quote_dom_id(quote.participant_id, quote.start_timecode, quote.ordinal)


def _format_duration_human(seconds: float) -> str:
    """Delegates to the canonical ``format_duration_human`` in
    ``utils/timecodes.py`` (moved there 12 Sep 2026 so the module named for
    timecodes holds the one true shape; the register points at it). Kept as a
    name because this module's fields and the contract test's registry use it.
    """
    return format_duration_human(seconds)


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
    """Aggregate sentiment counts by session_id. A hidden quote counts nowhere."""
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


def _resolve_speaker_names(
    db: Session, project_id: int,
) -> dict[tuple[str, str], str]:
    """Build (session_id_str, speaker_code) -> display name map."""
    return {key: slot.name for key, slot in slot_map(db, project_id).items()}


# ---------------------------------------------------------------------------
# Coverage calculation
# ---------------------------------------------------------------------------

# Segments with this many words or fewer are collapsed into fragment summaries.
# Matches FRAGMENT_THRESHOLD in bristlenose/coverage.py.
_FRAGMENT_THRESHOLD = 3


def _is_moderator_code(code: str) -> bool:
    """Check if a speaker code is moderator or observer (not participant)."""
    return code.startswith(("m", "o"))


def _format_fragments_html(fragment_counts: list[tuple[str, int]]) -> str:
    """Format fragment counts as HTML for the frontend.

    Returns e.g. '<span class="label">Also omitted: </span><span class="verbatim">Okay.</span>
    (4×), <span class="verbatim">Yeah.</span> (2×)'
    """
    if not fragment_counts:
        return ""
    parts: list[str] = []
    for text, count in fragment_counts:
        escaped = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        if count > 1:
            parts.append(f'<span class="verbatim">{escaped}</span> ({count}×)')
        else:
            parts.append(f'<span class="verbatim">{escaped}</span>')
    joined = ", ".join(parts)
    return f'<span class="label">Also omitted: </span>{joined}'


def _calculate_coverage(
    db: Session,
    project_id: int,
    sessions: list[SessionModel],
) -> CoverageResponse | None:
    """Calculate transcript coverage from the database.

    Mirrors the algorithm in bristlenose/coverage.py but operates on
    SQLAlchemy models instead of pipeline dataclasses.
    """
    if not sessions:
        return None

    # Build session lookup: int PK → (string session_id, session_number)
    session_map: dict[int, tuple[str, int]] = {
        s.id: (s.session_id, s.session_number) for s in sessions
    }
    session_pks = list(session_map.keys())

    # Load all transcript segments for this project
    segments = (
        db.query(TranscriptSegment)
        .filter(TranscriptSegment.session_id.in_(session_pks))
        .order_by(TranscriptSegment.session_id, TranscriptSegment.start_time)
        .all()
    )
    if not segments:
        return None

    # Load all quotes and build coverage ranges: string_session_id → [(start, end)]
    quotes = speaker_slots.evidence_quotes(db, project_id)
    quote_ranges: dict[str, list[tuple[float, float]]] = {}
    for q in quotes:
        quote_ranges.setdefault(q.session_id, []).append(
            (q.start_timecode, q.end_timecode)
        )

    # What each speaker is now: a recode moves their words between the buckets
    # (design-people.md §J7 R2), so the tag's letter is not the answer.
    is_team_by_tag = {
        key: speaker_slots.is_team(slot.row) for key, slot in slot_map(db, project_id).items()
    }

    # Walk segments
    participant_words_total = 0.0
    participant_words_in_quotes = 0.0
    moderator_words_total = 0.0
    # string_session_id → list of (speaker_code, start_time, text, word_count)
    omitted_raw: dict[str, list[tuple[str, float, str, float]]] = {}

    for seg in segments:
        info = session_map.get(seg.session_id)
        if not info or seg.inaudible:
            continue  # a gap holds no words to cover or omit
        str_sid = info[0]
        code = seg.speaker_code
        text = seg.text
        # Characters of an unspaced script count as words (Japanese, Chinese).
        wc = reading_length(text)

        team = is_team_by_tag.get((str_sid, code))
        if team if team is not None else _is_moderator_code(code):
            moderator_words_total += wc
        else:
            # Participant (or unknown code — treat as participant)
            participant_words_total += wc
            ranges = quote_ranges.get(str_sid, [])
            is_covered = any(
                start <= seg.start_time <= end for start, end in ranges
            )
            if is_covered:
                participant_words_in_quotes += wc
            else:
                omitted_raw.setdefault(str_sid, []).append(
                    (code, seg.start_time, text, wc)
                )

    # Percentages
    total_words = participant_words_total + moderator_words_total
    if total_words > 0:
        pct_in_report = round(100 * participant_words_in_quotes / total_words)
        pct_moderator = round(100 * moderator_words_total / total_words)
        pct_omitted = round(
            100 * (participant_words_total - participant_words_in_quotes) / total_words
        )
    else:
        pct_in_report = 0
        pct_moderator = 0
        pct_omitted = 0

    # Build per-session omitted with fragment collapsing
    # Sort by session number for stable output
    str_sid_to_num: dict[str, int] = {
        s.session_id: s.session_number for s in sessions
    }
    sorted_sids = sorted(
        omitted_raw.keys(),
        key=lambda sid: str_sid_to_num.get(sid, 0),
    )

    omitted_sessions: list[SessionOmittedResponse] = []
    for str_sid in sorted_sids:
        raw = omitted_raw[str_sid]
        full_segs: list[OmittedSegmentResponse] = []
        fragments: list[str] = []

        for code, start_time, text, wc in raw:
            if wc > _FRAGMENT_THRESHOLD:
                full_segs.append(OmittedSegmentResponse(
                    speaker_code=code,
                    start_time=start_time,
                    text=text,
                    session_id=str_sid,
                ))
            else:
                fragments.append(text)

        fragment_counts = Counter(fragments).most_common()
        frags_html = _format_fragments_html(fragment_counts)

        # Skip sessions with nothing omitted
        if not full_segs and not fragment_counts:
            continue

        # Prepend "Also omitted:" label only when there are full segments above
        if full_segs and fragment_counts:
            pass  # _format_fragments_html already includes the label
        elif not full_segs and fragment_counts:
            # Fragments only — no "Also omitted:" prefix, just the verbatim list
            parts: list[str] = []
            for text_frag, count in fragment_counts:
                escaped = (
                    text_frag.replace("&", "&amp;")
                    .replace("<", "&lt;")
                    .replace(">", "&gt;")
                )
                if count > 1:
                    parts.append(
                        f'<span class="verbatim">{escaped}</span> ({count}×)'
                    )
                else:
                    parts.append(f'<span class="verbatim">{escaped}</span>')
            frags_html = ", ".join(parts)

        omitted_sessions.append(SessionOmittedResponse(
            session_number=str_sid_to_num.get(str_sid, 0),
            session_id=str_sid,
            full_segments=full_segs,
            fragments_html=frags_html,
        ))

    return CoverageResponse(
        pct_in_report=pct_in_report,
        pct_moderator=pct_moderator,
        pct_omitted=pct_omitted,
        omitted_by_session=omitted_sessions,
    )


# ---------------------------------------------------------------------------
# Endpoint
# ---------------------------------------------------------------------------


@router.get(
    "/projects/{project_id}/dashboard", response_model=DashboardResponse,
)
def get_dashboard(
    project_id: int,
    request: Request,
) -> DashboardResponse:
    """Return all data needed by the Project tab dashboard."""
    db = _get_db(request)
    try:
        _check_project(db, project_id)

        # --- Sessions ---
        sessions = (
            db.query(SessionModel)
            .filter_by(project_id=project_id)
            .order_by(SessionModel.session_number)
            .all()
        )

        sentiment_by_session = _aggregate_sentiments(db, project_id)

        # --- Build session rows ---
        all_moderator_names: list[str] = []
        all_observer_names: list[str] = []

        session_rows: list[DashboardSessionResponse] = []
        total_duration_s = 0.0
        # Every word spoken, counted from the transcript as it is now — not
        # from session_speakers.words_spoken. That column was never written
        # until route C Phase 1 (the importer copies it from
        # session-speakers.json v2), and it is still absent for output from
        # before that file, so the read-time count is the one that always works.
        total_words = round(sum(
            reading_length(text)
            for (text,) in db.query(TranscriptSegment.text).filter(
                TranscriptSegment.session_id.in_([s.id for s in sessions]),
            )
        ))

        slots = slot_map(db, project_id)
        for sess in sessions:
            total_duration_s += sess.duration_seconds

            speakers_data: list[DashboardSpeakerResponse] = []
            for sp in sorted(sess.session_speakers, key=_speaker_sort_key):
                slot = slots[(sess.session_id, sp.speaker_code)]
                # A moderator or observer with no paragraph is not drawn
                # (design-people.md §L4 P1).
                if not slot.shown:
                    continue
                name = slot.name

                speakers_data.append(
                    DashboardSpeakerResponse(
                        # The identity's code (``m2``), or ``m?`` (route C).
                        speaker_code=slot.code,
                        name=name,
                        role=sp.speaker_role,
                    )
                )

                if sp.speaker_role == "researcher" and name:
                    if name not in all_moderator_names:
                        all_moderator_names.append(name)
                elif sp.speaker_role == "observer" and name:
                    if name not in all_observer_names:
                        all_observer_names.append(name)

            # Source filename: first source file's name, or empty.
            source_filename = ""
            if sess.source_files:
                from pathlib import Path as _Path
                source_filename = _Path(sess.source_files[0].path).name

            sentiment_counts = sentiment_by_session.get(sess.session_id, {})

            session_rows.append(
                DashboardSessionResponse(
                    session_id=sess.session_id,
                    session_number=sess.session_number,
                    session_date=iso_utc(sess.session_date),
                    duration_seconds=sess.duration_seconds,
                    # A row's length is a cell: unknown reads —, not 0m (R106).
                    duration_human=format_duration_human_cell(sess.duration_seconds),
                    speakers=speakers_data,
                    source_filename=source_filename,
                    has_media=sess.has_media,
                    sentiment_counts=sentiment_counts,
                )
            )

        # --- Quotes (the counted ones, for stats + featured selection) ---
        # A hidden quote counts nowhere (owner, 22 Oct 2026, #121): the tile
        # agrees with the Quotes lens it links to, whose count leaves hidden
        # quotes out, and the tag pair below counts the same quotes.
        all_quotes = speaker_slots.analysis_quotes(db, project_id)
        n_quotes = len(all_quotes)
        counted = {q.id for q in all_quotes}

        # The tag pair.  Both halves count rows in ``quote_tags`` on the counted
        # quotes, split on provenance, so they are comparable and together
        # account for every tag the report counts — a tag is machine-authored or
        # it is the researcher's, never neither.
        #
        # ``source == "human"`` used to match the desktop Re-analyse sheet's
        # count (``CurationCountsReader``) exactly. Since #121 it no longer
        # does when a hidden or out-of-evidence quote carries a human tag: the
        # sheet counts curation a re-analysis puts at risk, which includes
        # those tags, and this tile counts what the report counts. Note this is
        # deliberately NOT the Freeze pin predicate (``importer._pinned_quote_ids``),
        # which additionally excludes sentiment-framework tags: a hand-applied
        # "frustration" is a user tag here even though it is not researcher
        # commitment there.
        tag_sources = [
            source
            for quote_id, source in (
                db.query(QuoteTag.quote_id, QuoteTag.source)
                .join(Quote, QuoteTag.quote_id == Quote.id)
                .filter(Quote.project_id == project_id)
                .all()
            )
            if quote_id in counted
        ]
        n_user_tags = sum(1 for source in tag_sources if source == "human")
        n_ai_tags = len(tag_sources) - n_user_tags

        # --- Featured quotes ---
        # A hidden quote is never featured: the row drops it anyway, so it
        # would only take a slot a counted quote could fill.
        featured = pick_featured_quotes(all_quotes, n=9)
        speaker_names = _resolve_speaker_names(db, project_id)

        # Batch load starred/hidden state for featured quotes.
        featured_ids = [q.id for q in featured]
        states = (
            db.query(QuoteState)
            .filter(QuoteState.quote_id.in_(featured_ids))
            .all()
        ) if featured_ids else []
        state_by_qid: dict[int, QuoteState] = {s.quote_id: s for s in states}

        speech = quote_times.speech_spans(db, project_id, featured)
        featured_responses: list[FeaturedQuoteResponse] = []
        for rank, q in enumerate(featured):
            state = state_by_qid.get(q.id)
            display_name = speaker_names.get((q.session_id, q.participant_id), "")
            if not display_name:
                display_name = q.participant_id

            featured_responses.append(
                FeaturedQuoteResponse(
                    dom_id=_quote_dom_id(q),
                    text=q.text,
                    participant_id=q.participant_id,
                    session_id=q.session_id,
                    speaker_name=display_name,
                    start_timecode=q.start_timecode,
                    end_timecode=q.end_timecode,
                    speech_start=speech[q.id][0],
                    speech_end=speech[q.id][1],
                    sentiment=q.sentiment,
                    intensity=q.intensity,
                    researcher_context=q.researcher_context,
                    rank=rank,
                    has_media=any(
                        s.has_media
                        for s in sessions
                        if s.session_id == q.session_id
                    ),
                    is_starred=bool(state and state.is_starred),
                    is_hidden=bool(state and state.is_hidden),
                )
            )

        # --- Sections and themes (nav items) ---
        screen_clusters = (
            db.query(ScreenCluster)
            .filter_by(project_id=project_id)
            .order_by(ScreenCluster.display_order)
            .all()
        )
        theme_groups = (
            db.query(ThemeGroup)
            .filter_by(project_id=project_id)
            .order_by(ThemeGroup.id)
            .all()
        )

        names = HeadingNames.load(db, project_id)
        sections = [
            NavItem(label=names.section(c), anchor=section_anchor(c.id))
            for c in screen_clusters
        ]
        themes = [
            NavItem(label=names.theme(t), anchor=theme_anchor(t.id))
            for t in theme_groups
        ]

        # --- Moderator/observer headers ---
        mod_header = ""
        if all_moderator_names:
            names_str = ", ".join(all_moderator_names)
            mod_header = f"Moderated by {names_str}"
        obs_header = ""
        if all_observer_names:
            names_str = ", ".join(all_observer_names)
            label = "Observer" if len(all_observer_names) == 1 else "Observers"
            obs_header = f"{label}: {names_str}"

        # --- Coverage ---
        coverage = _calculate_coverage(db, project_id, sessions)

        return DashboardResponse(
            stats=StatsResponse(
                session_count=len(sessions),
                total_duration_seconds=total_duration_s,
                total_duration_human=_format_duration_human(total_duration_s),
                total_words=total_words,
                quotes_count=n_quotes,
                sections_count=len(screen_clusters),
                themes_count=len(theme_groups),
                ai_tags_count=n_ai_tags,
                user_tags_count=n_user_tags,
            ),
            sessions=session_rows,
            featured_quotes=featured_responses,
            sections=sections,
            themes=themes,
            moderator_header=mod_header,
            observer_header=obs_header,
            coverage=coverage,
        )
    finally:
        db.close()


@router.get(
    "/projects/{project_id}/info", response_model=ProjectInfoResponse,
)
def get_project_info(
    project_id: int,
    request: Request,
) -> ProjectInfoResponse:
    """Return lightweight project metadata for the report header."""
    db = _get_db(request)
    try:
        project = db.get(Project, project_id)
        if not project:
            raise HTTPException(status_code=404, detail="Project not found")

        session_count = (
            db.query(SessionModel).filter_by(project_id=project_id).count()
        )
        # Count distinct participants, by what each speaker is now (a recode
        # moves one in or out, design-people.md §J7 R2).
        participant_codes = len({
            slot.code for slot in speaker_slots.project_slots(db, project_id)
            if not speaker_slots.is_team(slot.row)
        })

        return ProjectInfoResponse(
            project_name=project.name,
            session_count=session_count,
            participant_count=participant_codes,
            pii_redacted=bool(project.pii_redacted),
        )
    finally:
        db.close()


class ProjectRenameRequest(BaseModel):
    """The name the researcher gave the project (the Mac sidebar's)."""

    name: str


class ProjectRenameResponse(BaseModel):
    """The name as stored, and whether this call changed anything."""

    name: str
    changed: bool


@router.patch(
    "/projects/{project_id}", response_model=ProjectRenameResponse,
)
def rename_project(
    project_id: int,
    body: ProjectRenameRequest,
    request: Request,
) -> ProjectRenameResponse:
    """Rename the project: the report's name and the study's own copy of it.

    The one writer of ``projects.name`` after a row is created, beside the
    importer's two narrow heals: from ``"Untitled"``, and to a name a run was
    given with ``-p`` (flagged in ``metadata.json``). Writing the name into
    ``metadata.json`` too is what stops an import overwriting the rename: a
    flagged name then is this name (``server/gotchas.md``). Without a project
    folder only the database is written, and a stale flagged name would win
    the next import; the Mac always serves a folder. The Mac sends this on every fleet sync, so
    an unchanged name must cost nothing and say so (docs/design-project-name.md §2).

    The rule is the sidebar's and no stricter: strip, and refuse an empty
    name. A rule the sidebar does not share would refuse a name on every sync.

    ``metadata.json`` is written first and the database second, so a failure
    between them leaves the copy that travels with the folder right, and the
    next sync heals the database. It is found under the serve's own folder,
    never ``Project.output_dir``, which is a stored hint.
    """
    name = body.name.strip()
    if not name:
        raise HTTPException(status_code=422, detail="A project name cannot be empty.")
    db = _get_db(request)
    try:
        project = _check_project(db, project_id)
        refuse_if_changed_elsewhere(db)  # before metadata.json, not only at the commit
        changed = False
        project_dir = request.app.state.project_dir
        if project_dir is not None:
            output_dir = project_output_dir(project_dir)
            if read_pipeline_metadata(output_dir).get("project_name") != name:
                write_pipeline_metadata(output_dir, name)
                changed = True
        if project.name != name:
            project.name = name
            db.commit()
            changed = True
        return ProjectRenameResponse(name=name, changed=changed)
    finally:
        db.close()
