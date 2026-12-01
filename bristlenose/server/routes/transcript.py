"""Transcript page API endpoint — full transcript with quote annotations."""

from __future__ import annotations

import html
import json
import logging
import re
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session

from bristlenose.server import speaker_slots, transcript_layout
from bristlenose.server.autocode_catch_up import note_quotes_counting
from bristlenose.server.grounding import quote_dom_id
from bristlenose.server.heading_names import HeadingNames, section_anchor, theme_anchor
from bristlenose.server.journey import derive_journeys
from bristlenose.server.models import (
    ClusterQuote,
    CodebookGroup,
    DeletedBadge,
    Project,
    Quote,
    QuoteState,
    QuoteTag,
    ScreenCluster,
    SessionSpeaker,
    TagDefinition,
    ThemeGroup,
    ThemeQuote,
    TranscriptLayoutEdit,
    TranscriptSegment,
)
from bristlenose.server.models import Session as SessionModel
from bristlenose.server.refusal import RefusalError, RefusalReason

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api")


# ---------------------------------------------------------------------------
# Response models
# ---------------------------------------------------------------------------


class TagResponse(BaseModel):
    id: int | None = None
    name: str
    codebook_group: str
    colour_set: str
    colour_index: int


class TranscriptSpeakerResponse(BaseModel):
    code: str
    name: str
    role: str


class WordTimingResponse(BaseModel):
    text: str
    start: float
    end: float


class TranscriptSegmentResponse(BaseModel):
    speaker_code: str
    start_time: float
    end_time: float
    text: str
    html_text: str | None
    is_moderator: bool
    is_quoted: bool
    quote_ids: list[str]
    segment_index: int = -1
    words: list[WordTimingResponse] | None = None
    #: Someone spoke here and nothing usable was heard: ``text`` is empty and
    #: the SPA draws a gap of this span, never words.
    inaudible: bool = False


class QuoteAnnotationResponse(BaseModel):
    label: str
    label_type: str
    sentiment: str
    participant_id: str
    start_timecode: float
    end_timecode: float
    verbatim_excerpt: str
    tags: list[TagResponse]
    deleted_badges: list[str]
    #: The Quotes lens's scroll anchor for the quote's section or theme (``section-<id>``,
    #: ``theme-<id>``; ``heading_names``), or "" for a quote in neither. The transcript links
    #: to it; keyed on the id, so a rename moves no link.
    anchor: str = ""
    #: The researcher hid the quote (``QuoteState``): the transcript draws it in grey.
    is_hidden: bool = False


class TranscriptPageResponse(BaseModel):
    session_id: str
    session_number: int
    duration_seconds: float
    has_media: bool
    project_name: str
    report_filename: str
    speakers: list[TranscriptSpeakerResponse]
    segments: list[TranscriptSegmentResponse]
    annotations: dict[str, QuoteAnnotationResponse]
    journey_labels: list[str]
    #: The session's spoken language (ISO 639-1) when known — the page sets it
    #: as the paragraphs' ``lang`` so a drawn capital follows the language.
    language: str | None = None


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _get_db(request: Request) -> Session:
    db: Session = request.app.state.db_factory()
    return db


def _check_project(db: Session, project_id: int) -> Project:
    project = db.get(Project, project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    return project


def _esc(text: str) -> str:
    return html.escape(text, quote=False)


def _highlight_quoted_text(
    segment_text: str,
    annotations: list[tuple[str, str]],
) -> str | None:
    """Apply <mark class="bn-cited"> to quoted portions of segment text.

    annotations is a list of (quote_dom_id, verbatim_excerpt) tuples.
    Returns HTML string, or None if no highlights apply.
    """
    ranges: list[tuple[int, int, str]] = []
    has_any_match = False

    for qid, excerpt in annotations:
        if not excerpt:
            continue
        idx = segment_text.lower().find(excerpt.lower())
        if idx >= 0:
            ranges.append((idx, idx + len(excerpt), qid))
            has_any_match = True

    if not has_any_match:
        if annotations:
            qid = annotations[0][0]
            return (
                f'<mark class="bn-cited" data-quote-id="{_esc(qid)}">'
                f"{_esc(segment_text)}</mark>"
            )
        return None

    ranges.sort(key=lambda r: r[0])
    merged: list[tuple[int, int, str]] = []
    for start, end, qid in ranges:
        if merged and start <= merged[-1][1]:
            prev_start, prev_end, prev_qid = merged[-1]
            merged[-1] = (prev_start, max(prev_end, end), prev_qid)
        else:
            merged.append((start, end, qid))

    parts: list[str] = []
    pos = 0
    for start, end, qid in merged:
        if pos < start:
            parts.append(_esc(segment_text[pos:start]))
        parts.append(
            f'<mark class="bn-cited" data-quote-id="{_esc(qid)}">'
            f"{_esc(segment_text[start:end])}</mark>"
        )
        pos = end
    if pos < len(segment_text):
        parts.append(_esc(segment_text[pos:]))
    return "".join(parts)


def _quote_dom_id(q: Quote) -> str:
    """The quote's DOM id (``grounding.quote_dom_id``)."""
    return quote_dom_id(q.participant_id, q.start_timecode, q.ordinal)


# ---------------------------------------------------------------------------
# Endpoint
# ---------------------------------------------------------------------------


@router.get("/projects/{project_id}/transcripts/{session_id}")
def get_transcript(
    request: Request, project_id: int, session_id: str,
) -> TranscriptPageResponse:
    db = _get_db(request)
    try:
        project = _check_project(db, project_id)

        # Find the session
        sess = (
            db.query(SessionModel)
            .filter_by(project_id=project_id, session_id=session_id)
            .first()
        )
        if not sess:
            raise RefusalError(404, RefusalReason.SESSION_NOT_FOUND, "Session not found")

        # Speakers: every slot shown, identified or not (an unidentified
        # moderator reads ``m?``), under the identity's code (route C,
        # speaker_slots). A moderator or observer no paragraph is credited to is
        # not drawn in the header (design-people.md §L4 P1).
        slots = speaker_slots.session_slots(db, project_id, session_id)
        by_slot = {s.slot_code: s for s in slots}
        speakers = [
            TranscriptSpeakerResponse(
                code=slot.code,
                name=(slot.name or slot.code),
                role=slot.role,
            )
            for slot in slots
            if slot.shown
        ]

        # Transcript segments in reading order — the order a split or join
        # counts its position in (``transcript_layout.ordered``).
        segments = transcript_layout.ordered(db, sess.id)

        # Quotes for this session + their cluster/theme assignments
        out = speaker_slots.evidence_out(db, project_id)
        quotes = [
            q for q in db.query(Quote).filter_by(project_id=project_id, session_id=session_id).all()
            if speaker_slots.counts(q, out)
        ]
        quote_ids = [q.id for q in quotes]

        # Build assignment lookup: quote_id -> (label, label_type, anchor)
        assignment: dict[int, tuple[str, str, str]] = {}
        if quote_ids:
            names = HeadingNames.load(db, project_id)
            cluster_rows = (
                db.query(ClusterQuote, ScreenCluster)
                .join(ScreenCluster, ClusterQuote.cluster_id == ScreenCluster.id)
                .filter(ClusterQuote.quote_id.in_(quote_ids))
                .all()
            )
            for cq, sc in cluster_rows:
                assignment[cq.quote_id] = (names.section(sc), "section", section_anchor(sc.id))

            theme_rows = (
                db.query(ThemeQuote, ThemeGroup)
                .join(ThemeGroup, ThemeQuote.theme_id == ThemeGroup.id)
                .filter(ThemeQuote.quote_id.in_(quote_ids))
                .all()
            )
            for tq, tg in theme_rows:
                assignment[tq.quote_id] = (names.theme(tg), "theme", theme_anchor(tg.id))

        hidden_ids: set[int] = (
            {s.quote_id for s in db.query(QuoteState).filter(QuoteState.quote_id.in_(quote_ids))
             if s.is_hidden}
            if quote_ids else set()
        )

        # Tags and deleted badges per quote
        tags_map: dict[int, list[TagResponse]] = {}
        badges_map: dict[int, list[str]] = {}
        if quote_ids:
            tag_rows = (
                db.query(
                    QuoteTag,
                    TagDefinition.name,
                    TagDefinition.id,
                    TagDefinition.codebook_group_id,
                    CodebookGroup.name,
                    CodebookGroup.colour_set,
                )
                .join(TagDefinition, QuoteTag.tag_definition_id == TagDefinition.id)
                .join(
                    CodebookGroup,
                    TagDefinition.codebook_group_id == CodebookGroup.id,
                )
                .filter(QuoteTag.quote_id.in_(quote_ids))
                .all()
            )
            # Build colour_index lookup
            t_group_ids = {row[3] for row in tag_rows}
            t_group_td_order: dict[int, list[int]] = {}
            for gid in t_group_ids:
                tds = (
                    db.query(TagDefinition.id)
                    .filter_by(codebook_group_id=gid)
                    .order_by(TagDefinition.id)
                    .all()
                )
                t_group_td_order[gid] = [td_id for (td_id,) in tds]

            for qt, tag_name, td_id, group_id, group_name, colour_set in tag_rows:
                td_ids = t_group_td_order.get(group_id, [])
                cidx = td_ids.index(td_id) if td_id in td_ids else 0
                tags_map.setdefault(qt.quote_id, []).append(
                    TagResponse(
                        id=td_id,
                        name=tag_name,
                        codebook_group=group_name,
                        colour_set=colour_set,
                        colour_index=cidx,
                    )
                )

            badge_rows = (
                db.query(DeletedBadge)
                .filter(DeletedBadge.quote_id.in_(quote_ids))
                .all()
            )
            for b in badge_rows:
                badges_map.setdefault(b.quote_id, []).append(b.sentiment)

        # Build annotations dict keyed by quote DOM ID
        annotations: dict[str, QuoteAnnotationResponse] = {}
        # Also build a lookup for segment-quote matching
        # quote_data: list of (dom_id, participant_id, start_tc, end_tc, verbatim)
        quote_data: list[tuple[str, str, float, float, str, Quote]] = []
        for q in quotes:
            dom_id = _quote_dom_id(q)
            label, label_type, anchor = assignment.get(q.id, ("", "", ""))
            annotations[dom_id] = QuoteAnnotationResponse(
                label=label,
                label_type=label_type,
                sentiment=q.sentiment or "",
                participant_id=q.participant_id,
                start_timecode=q.start_timecode,
                end_timecode=q.end_timecode,
                verbatim_excerpt=q.verbatim_excerpt,
                tags=tags_map.get(q.id, []),
                deleted_badges=badges_map.get(q.id, []),
                anchor=anchor,
                is_hidden=q.id in hidden_ids,
            )
            quote_data.append(
                (dom_id, q.participant_id, q.start_timecode, q.end_timecode,
                 q.verbatim_excerpt, q)
            )

        # Build segment responses with quote overlap detection
        seg_responses: list[TranscriptSegmentResponse] = []
        for seg in segments:
            # The slot's role, not the tag's: a recoded m1 is an observer.
            seg_slot = by_slot.get(seg.speaker_code)
            is_moderator = (
                seg_slot.role == "researcher" if seg_slot is not None
                else seg.speaker_code.startswith("m")
            )

            # Find overlapping quotes (same logic as render/transcript_pages.py)
            seg_quotes = [
                (dom_id, pid, s_tc, e_tc, excerpt, q)
                for dom_id, pid, s_tc, e_tc, excerpt, q in quote_data
                if s_tc <= seg.start_time <= e_tc and pid == seg.speaker_code
            ]
            is_quoted = bool(seg_quotes) and not is_moderator

            qids = [dom_id for dom_id, *_ in seg_quotes] if is_quoted else []

            # Pre-render HTML text with <mark> highlights
            html_text: str | None = None
            if is_quoted:
                mark_data = [(dom_id, excerpt) for dom_id, _, _, _, excerpt, _ in seg_quotes]
                html_text = _highlight_quoted_text(seg.text, mark_data)

            # Deserialise word-level timing from compact JSON
            words: list[WordTimingResponse] | None = None
            if seg.words_json:
                try:
                    raw_words = json.loads(seg.words_json)
                    words = [
                        WordTimingResponse(text=w["t"], start=w["s"], end=w["e"])
                        for w in raw_words
                    ]
                except (json.JSONDecodeError, KeyError, TypeError):
                    words = None

            slot = by_slot.get(seg.speaker_code)
            seg_responses.append(TranscriptSegmentResponse(
                speaker_code=slot.code if slot else seg.speaker_code,
                start_time=seg.start_time,
                end_time=seg.end_time,
                text=seg.text,
                html_text=html_text,
                is_moderator=is_moderator,
                is_quoted=is_quoted,
                quote_ids=qids,
                segment_index=seg.segment_index,
                words=words,
                inaudible=bool(seg.inaudible),
            ))

        # Journey labels for this session
        participant_screens = derive_journeys(db, project_id)
        session_pids = [
            s.slot_code for s in slots
            if s.slot_code.startswith("p") and not speaker_slots.is_recoded_out(s.row)
        ]
        journey_labels: list[str] = []
        for pid in session_pids:
            for label in participant_screens.get(pid, []):
                if label not in journey_labels:
                    journey_labels.append(label)

        # Report filename for back link
        slug = re.sub(r"[^a-z0-9]+", "-", project.name.lower()).strip("-")[:50]
        report_filename = f"bristlenose-{slug}-report.html"

        return TranscriptPageResponse(
            session_id=session_id,
            session_number=sess.session_number,
            duration_seconds=sess.duration_seconds,
            has_media=sess.has_media,
            project_name=project.name,
            report_filename=report_filename,
            speakers=speakers,
            segments=seg_responses,
            annotations=annotations,
            journey_labels=journey_labels,
            language=sess.language,
        )
    finally:
        db.close()


# ---------------------------------------------------------------------------
# Split and join (design-transcript-editing.md §"Split and join, stage 1")
# ---------------------------------------------------------------------------


class SplitBody(BaseModel):
    #: The paragraph's place in the transcript, as GET returned it.
    position: int
    #: How many words stay in the first paragraph.
    token: int
    #: The first words after the cut, as the page drew them.
    verify: str


class JoinBody(BaseModel):
    #: The second paragraph's place: it joins the one above.
    position: int
    #: Its first words, as the page drew them.
    verify: str


class ReassignBody(BaseModel):
    #: The paragraph's place in the transcript, as GET returned it.
    position: int
    #: Its first words, as the page drew them.
    verify: str
    #: The speaker it moves to: a **slot** code of this session (``slot_code``
    #: in ``/sessions``), never the identity code a route displays.
    slot: str = ""
    #: Or someone new in a role, made by the move: ``"moderator"``, for a
    #: session that has none to move to.
    new: str | None = None


class LayoutEditResult(BaseModel):
    id: int
    #: The codebooks that will code a quote this edit returned to the evidence.
    catchUp: list[dict[str, str]] = []  # noqa: N815 — the wire name the page reads


def _layout_session(db: Session, project_id: int, session_id: str) -> SessionModel:
    sess = db.query(SessionModel).filter_by(project_id=project_id, session_id=session_id).first()
    if sess is None:
        raise HTTPException(status_code=404, detail="Session not found")
    return sess


def _record(db: Session, edit: TranscriptLayoutEdit) -> LayoutEditResult:
    db.add(edit)
    db.flush()
    try:
        transcript_layout.apply(db, edit)
    except transcript_layout.LayoutRefusedError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    db.commit()
    return LayoutEditResult(id=edit.id)


@router.post("/projects/{project_id}/transcripts/{session_id}/split",
             response_model=LayoutEditResult)
def split_paragraph(project_id: int, session_id: str, body: SplitBody,
                    request: Request) -> LayoutEditResult:
    """Split one paragraph in two at a word boundary, same speaker. Recorded,
    so the split is made again after every re-import."""
    db = _get_db(request)
    try:
        sess = _layout_session(db, project_id, session_id)
        return _record(db, TranscriptLayoutEdit(
            session_id=sess.id, kind="split", position=body.position, token=body.token,
            verify=body.verify,
        ))
    finally:
        db.close()


@router.post("/projects/{project_id}/transcripts/{session_id}/join",
             response_model=LayoutEditResult)
def join_paragraphs(project_id: int, session_id: str, body: JoinBody,
                    request: Request) -> LayoutEditResult:
    """Join a paragraph onto the one above it — the same speaker's only."""
    db = _get_db(request)
    try:
        sess = _layout_session(db, project_id, session_id)
        return _record(db, TranscriptLayoutEdit(
            session_id=sess.id, kind="join", position=body.position, verify=body.verify,
        ))
    finally:
        db.close()


@router.post("/projects/{project_id}/transcripts/{session_id}/reassign",
             response_model=LayoutEditResult)
def reassign_paragraph(project_id: int, session_id: str, body: ReassignBody,
                       request: Request) -> LayoutEditResult:
    """Credit one paragraph to another speaker of this session (§K, the
    picker's Paragraph scope). Recorded and replayed like a split; a quote from
    a paragraph moved off its participant leaves the evidence. Undone like a
    split, by forgetting the edit."""
    db = _get_db(request)
    try:
        sess = _layout_session(db, project_id, session_id)
        slot, creates = body.slot, 0
        if body.new is not None:
            if body.new not in transcript_layout.NEW_ROLES:
                raise HTTPException(status_code=422, detail="Unknown role")
            slot, creates = transcript_layout.mint_code(
                db, sess.id, body.new, _issued_codes(db, project_id, session_id),
            ), 1
        if not slot:
            raise HTTPException(status_code=422, detail="No speaker named")
        if creates:
            # A new code is reserved in the session registry, which a running
            # analysis loaded at its start and saves over at its end — the
            # reservation would be lost, and the code reissued to another voice.
            from bristlenose.run_lifecycle import run_in_progress
            from bristlenose.server.refusal import analysis_running

            project = db.get(Project, project_id)
            if project is not None and run_in_progress(Path(project.output_dir)):
                raise analysis_running()
        result = _record(db, TranscriptLayoutEdit(
            session_id=sess.id, kind="speaker", position=body.position, verify=body.verify,
            speaker_code=slot, token=creates,
        ))
        if creates:
            _reserve_code(db, project_id, session_id, slot)
        result.catchUp = note_quotes_counting(request.app, project_id)  # moved back: counts again
        return result
    finally:
        db.close()


def _drop_unused_slot(db: Session, sess: SessionModel, code: str) -> None:
    """After undoing the move that made a speaker: let the speaker go too, if
    no paragraph is theirs and nobody has confirmed who they are."""
    if db.query(TranscriptSegment).filter_by(session_id=sess.id, speaker_code=code).first():
        return
    sp = db.query(SessionSpeaker).filter_by(session_id=sess.id, speaker_code=code).first()
    if sp is None or sp.state == speaker_slots.CONFIRMED:
        return
    left = {sp.person_id}
    db.delete(sp)
    speaker_slots.release(db, left)


def _issued_codes(db: Session, project_id: int, session_id: str) -> list[str]:
    """Every code the pipeline has issued this session, from its registry."""
    from bristlenose.session_registry import SessionRegistry

    project = db.get(Project, project_id)
    if project is None:
        return []
    try:
        registry = SessionRegistry.load(Path(project.output_dir))
    except ValueError:
        logger.warning("Could not read the session registry; minting from the slots alone",
                       exc_info=True)
        return []
    return list(registry.speakers.get(session_id, {}).values())


def _reserve_code(db: Session, project_id: int, session_id: str, code: str) -> None:
    """Keep a code the researcher made out of the pipeline's hands. The
    pipeline gives a newly heard voice the lowest code its registry has not
    issued in the session; without this, a re-run could hand a named new
    moderator's code to a different voice, who would inherit the name. Kept
    like a retired code: issued, never reissued."""
    from bristlenose.session_registry import SessionRegistry, retired_label

    project = db.get(Project, project_id)
    if project is None:
        return
    try:
        registry = SessionRegistry.load(Path(project.output_dir))
        if code not in registry.speakers.get(session_id, {}).values():
            registry.record_speakers(session_id, {retired_label(code): code})
            registry.save()
    except (ValueError, OSError):
        logger.warning("Could not reserve %s in %s's registry", code, session_id, exc_info=True)


@router.delete("/projects/{project_id}/transcripts/{session_id}/layout-edits/{edit_id}")
def undo_layout_edit(project_id: int, session_id: str, edit_id: int,
                     request: Request) -> dict[str, Any]:
    """Take a split, join or reassignment back: forget it, then rebuild the session's
    paragraphs from the transcript and make the edits that remain."""
    from bristlenose.server.importer import rebuild_session_paragraphs
    db = _get_db(request)
    try:
        sess = _layout_session(db, project_id, session_id)
        edit = db.query(TranscriptLayoutEdit).filter_by(id=edit_id, session_id=sess.id).first()
        if edit is None:
            raise HTTPException(status_code=404, detail="Edit not found")
        was_a_move = edit.kind == "speaker"
        made = edit.speaker_code if was_a_move and edit.token == 1 else None
        db.delete(edit)
        db.flush()
        project = db.get(Project, project_id)
        assert project is not None
        rebuild_session_paragraphs(db, project, sess)
        if made is not None:
            _drop_unused_slot(db, sess, made)
        db.commit()
        if was_a_move:  # the move is undone: its quotes count again
            catch_up = note_quotes_counting(request.app, project_id)
            if catch_up:
                return {"status": "ok", "catchUp": catch_up}
        return {"status": "ok"}
    finally:
        db.close()
