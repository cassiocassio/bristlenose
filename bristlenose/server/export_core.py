"""Shared extraction layer for quote exports (CSV, XLSX, clips, future Miro).

Provides:
- ``ExportableQuote`` — flat dataclass: the export columns, and the quote's two start times.
- ``extract_quotes_for_export()`` — single query joining the full quote graph.
- ``pick_featured_quotes()`` — select top quotes for dashboard / clip extraction.
- ``csv_safe()`` — defence against CSV formula injection (CWE-1236).
- ``excel_sheet_name()`` — sanitise project name for Excel sheet tab.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from urllib.parse import quote

from sqlalchemy.orm import Session as DbSession

from bristlenose.server import quote_times, speaker_slots
from bristlenose.server.grounding import parse_quote_dom_id
from bristlenose.server.heading_names import HeadingNames
from bristlenose.server.models import (
    ClusterQuote,
    Person,
    Quote,
    QuoteEdit,
    QuoteState,
    QuoteTag,
    ScreenCluster,
    SessionSpeaker,
    TagDefinition,
    ThemeGroup,
    ThemeQuote,
)
from bristlenose.server.models import (
    Session as SessionModel,
)
from bristlenose.utils.timecodes import format_timecode

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

#: Characters that trigger formula interpretation in Excel / Google Sheets.
_FORMULA_TRIGGERS = frozenset("=+-@\t\r")

#: Characters illegal in Excel sheet names: ``: \\ / ? * [ ]`` (Excel's own list; the
#: colon was missing until 25 Oct 2026) and the control characters, which the file's
#: XML cannot hold, so the workbook refuses to save.
_EXCEL_SHEET_ILLEGAL = re.compile(r"[\[\]\*\?/\\:\x00-\x1f\x7f]")


def csv_safe(value: str) -> str:
    """Prefix values that start with formula-trigger characters.

    Excel, LibreOffice, and Google Sheets interpret cells starting with
    ``=``, ``+``, ``-``, ``@``, tab, or carriage return as formulas.
    Prefixing with a tab character neutralises this without altering the
    visible text in most spreadsheet applications.
    """
    if value and value[0] in _FORMULA_TRIGGERS:
        return "\t" + value
    return value


def parse_quote_ids(quote_ids: str | None) -> list[str] | None:
    """Comma-separated DOM ids from a query string, or None for 'all'."""
    if not quote_ids:
        return None
    ids = [qid.strip() for qid in quote_ids.split(",") if qid.strip()]
    return ids or None


def project_display_name(project: object) -> str:
    """The name a board or file is titled with."""
    return getattr(project, "name", None) or getattr(project, "project_name", None) or "Research"


#: Which way Anonymise went for the file a download carries, as ``true`` / ``false``:
#: what the Mac's save panel says, read from the file it is saving rather than from
#: the app's setting, which may have moved since the request left.
ANONYMISED_HEADER = "X-Bristlenose-Anonymised"


def anonymised_header(anonymised: bool) -> str:
    return "true" if anonymised else "false"


def attachment_disposition(filename: str) -> str:
    """A ``Content-Disposition`` header that survives any project name.

    Starlette encodes header values as Latin-1, so ``filename="駅…"`` raises
    and the download is a 500. RFC 6266: an ASCII ``filename`` for old
    readers and the real name, percent-encoded, in ``filename*`` — the same
    form Starlette's own ``FileResponse`` uses. Expects a ``safe_filename``
    result, which already has no quote marks, separators or CR/LF.

    Three things ``safe_filename`` leaves that a header must not carry, or
    should not trust (review, 17 Oct 2026): other control characters, which
    h11 refuses outright (a 500); bidi overrides, which make a name read in
    the wrong order in the save dialog; and a bare ``filename`` read on its
    own, which Chromium percent-decodes ("100%20 study" saves as "100 study")
    — so ``filename*`` is always sent, even for an ASCII name.
    """
    clean = "".join(c for c in filename if c not in _HEADER_UNSAFE and c >= " ")
    fallback = clean.encode("ascii", "replace").decode("ascii").replace("?", "_")
    return f"attachment; filename=\"{fallback}\"; filename*=UTF-8''{quote(clean, safe='')}"


# DEL and the Unicode bidi embeddings, overrides and isolates.
_HEADER_UNSAFE = frozenset("\x7f\u200e\u200f\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069")


def excel_sheet_name(name: str, max_length: int = 31) -> str:
    """Sanitise a project name for use as an Excel sheet tab name.

    Excel sheet names must not:
    - Contain ``: [ ] * ? / \\`` or a control character
    - Start or end with ``'``, or be called ``History``
    - Exceed 31 characters

    Returns ``"Quotes"`` if the input reduces to nothing.
    """
    result = _EXCEL_SHEET_ILLEGAL.sub("", name)
    result = result.strip("' ")
    if len(result) > max_length:
        result = result[:max_length].rstrip("' ")
    # "History" is reserved by Excel (shared-workbook change history), any case.
    # The library accepts it, so no round-trip test can see it.
    if result.casefold() == "history":
        return "Quotes"
    return result or "Quotes"


# ---------------------------------------------------------------------------
# Data model
# ---------------------------------------------------------------------------


@dataclass
class ExportableQuote:
    """Flat representation of a quote with all 11 export columns."""

    text: str
    participant_code: str
    participant_name: str
    section: str
    theme: str
    sentiment: str
    tags: str
    starred: bool
    #: When the quote's first word is said, as the card shows it (`quote_times`).
    timecode: str
    session: str
    source_file: str
    #: The stored start: the quote's key, and the second in a clip's file name. Never the label.
    start_seconds: float
    #: `timecode` as a number, for a board's label. A consumer reads these two; it never
    #: parses `timecode` back.
    speech_seconds: float
    #: The quote's row, for a board that times its words (`miro_export.load_pauses`); not one of
    #: the export columns, which `quotes_export` lists by name.
    quote_id: int = 0
    #: Its rank within its second, for the board's DOM id (`grounding.quote_dom_id`); not a column.
    ordinal: int = 0


# ---------------------------------------------------------------------------
# Extraction
# ---------------------------------------------------------------------------


def extract_quotes_for_export(
    db: DbSession,
    project_id: int,
    quote_ids: list[str] | None = None,
    anonymise: bool = False,
) -> list[ExportableQuote]:
    """Extract quotes as flat export rows.

    Parameters
    ----------
    db:
        Open SQLAlchemy session (caller manages lifecycle).
    project_id:
        Project to export from.
    quote_ids:
        Optional list of DOM IDs (e.g. ``["q-p1-10", "q-p1-26"]``).
        When provided, only these quotes are exported, leaving out any the
        researcher hid (owner, 22 Oct 2026, #122: as clips do).
        When ``None``, all non-hidden quotes are exported.
    anonymise:
        When ``True``, ``participant_name`` is set to ``""``.

    Returns
    -------
    list[ExportableQuote]
        Ordered by section display_order, then start_timecode.
    """
    # ── Resolve quote rows ─────────────────────────────────────────────
    if quote_ids is not None:
        quotes = _resolve_quote_ids(db, project_id, quote_ids)
    else:
        quotes = _load_all_visible(db, project_id)

    if not quotes:
        return []

    quote_db_ids = [q.id for q in quotes]

    # ── Bulk-load related data ─────────────────────────────────────────
    edits_map = _load_edits(db, quote_db_ids)
    state_map = _load_states(db, quote_db_ids)
    names = HeadingNames.load(db, project_id)
    speech = quote_times.speech_starts(db, project_id, quotes)
    section_map = _load_sections(db, quote_db_ids, names)
    theme_map = _load_themes(db, quote_db_ids, names)
    tags_map = _load_tags(db, quote_db_ids)
    speaker_map = _load_speakers(db, project_id)

    # ── Build section ordering ─────────────────────────────────────────
    section_order = _load_section_order(db, project_id, names)

    # ── Assemble rows ──────────────────────────────────────────────────
    results: list[ExportableQuote] = []
    for q in quotes:
        text = edits_map.get(q.id, q.text)
        state = state_map.get(q.id)
        starred = state.is_starred if state else False

        section = section_map.get(q.id, "")
        themes = theme_map.get(q.id, [])
        theme_str = " / ".join(themes)

        tag_names = tags_map.get(q.id, [])
        tags_str = "; ".join(tag_names)

        speaker_info = speaker_map.get((q.session_id, q.participant_id))
        participant_name = ""
        source_file = ""
        if speaker_info:
            participant_name = "" if anonymise else speaker_info[0]
            # Blank the source filename too when anonymising — a recording name
            # like "jane-doe.mov" otherwise re-carries the name we just stripped.
            if anonymise:
                source_file = ""
            else:
                source_file = os.path.basename(speaker_info[1]) if speaker_info[1] else ""

        results.append(
            ExportableQuote(
                text=text,
                participant_code=q.participant_id,
                participant_name=participant_name,
                section=section,
                theme=theme_str,
                sentiment=q.sentiment or "",
                tags=tags_str,
                starred=starred,
                timecode=format_timecode(speech.get(q.id, q.start_timecode)),
                session=q.session_id,
                source_file=source_file,
                start_seconds=q.start_timecode,
                speech_seconds=speech.get(q.id, q.start_timecode),
                quote_id=q.id,
                ordinal=q.ordinal,
            )
        )

    # ── Sort by section display order, then time ───────────────────────
    # By seconds, not by the formatted timecode: as text "1:00:05" sorts before "59:00".
    start = {q.id: q.start_timecode for q in quotes}
    results.sort(key=lambda eq: (section_order.get(eq.section, 999), start[eq.quote_id]))

    return results


# ---------------------------------------------------------------------------
# Internal loaders
# ---------------------------------------------------------------------------


def _resolve_quote_ids(
    db: DbSession, project_id: int, dom_ids: list[str]
) -> list[Quote]:
    """Resolve DOM IDs to Quote rows (order preserved), leaving out any that
    don't count (``speaker_slots.analysis_quotes``): out of evidence, or hidden.

    Each quote appears once, however many times its id was sent: a repeated id
    used to put the same quote in an export twice. Two quotes from one speaker
    within the same second are two ids (``q-p1-10``, ``q-p1-10-1``), each
    naming its own row."""
    counted = {q.id for q in speaker_slots.analysis_quotes(db, project_id)}
    quotes: list[Quote] = []
    seen: set[int] = set()
    for dom_id in dict.fromkeys(dom_ids):
        try:
            participant_id, timecode, ordinal = parse_quote_dom_id(dom_id)
        except ValueError:
            continue
        q = (
            db.query(Quote)
            .filter(
                Quote.project_id == project_id,
                Quote.participant_id == participant_id,
                Quote.start_timecode >= timecode,
                Quote.start_timecode < timecode + 1,
                Quote.ordinal == ordinal,
            )
            .order_by(Quote.start_timecode, Quote.id)
            .first()
        )
        if q and q.id not in seen and q.id in counted:
            seen.add(q.id)
            quotes.append(q)
    return quotes


def _load_all_visible(db: DbSession, project_id: int) -> list[Quote]:
    """Load all non-hidden quotes for a project that count as evidence."""
    out = speaker_slots.evidence_out(db, project_id)
    return [q for q in (
        db.query(Quote)
        .outerjoin(QuoteState, QuoteState.quote_id == Quote.id)
        .filter(
            Quote.project_id == project_id,
            (QuoteState.is_hidden == False) | (QuoteState.id == None),  # noqa: E711, E712
        )
        .all()
    ) if speaker_slots.counts(q, out)]


def _load_edits(db: DbSession, quote_ids: list[int]) -> dict[int, str]:
    """Map quote_id → latest edited_text."""
    rows = (
        db.query(QuoteEdit.quote_id, QuoteEdit.edited_text)
        .filter(QuoteEdit.quote_id.in_(quote_ids))
        .order_by(QuoteEdit.edited_at.desc())
        .all()
    )
    # First row per quote_id wins (latest edit)
    result: dict[int, str] = {}
    for qid, text in rows:
        if qid not in result:
            result[qid] = text
    return result


def _load_states(db: DbSession, quote_ids: list[int]) -> dict[int, QuoteState]:
    """Map quote_id → QuoteState."""
    rows = (
        db.query(QuoteState)
        .filter(QuoteState.quote_id.in_(quote_ids))
        .all()
    )
    return {s.quote_id: s for s in rows}


def _load_sections(
    db: DbSession, quote_ids: list[int], names: HeadingNames,
) -> dict[int, str]:
    """Map quote_id → section name as the researcher sees it."""
    rows = (
        db.query(ClusterQuote.quote_id, ScreenCluster)
        .join(ScreenCluster, ScreenCluster.id == ClusterQuote.cluster_id)
        .filter(ClusterQuote.quote_id.in_(quote_ids))
        .all()
    )
    return {qid: names.section(cluster) for qid, cluster in rows}


def _load_themes(
    db: DbSession, quote_ids: list[int], names: HeadingNames,
) -> dict[int, list[str]]:
    """Map quote_id → names of its themes, as the researcher sees them."""
    rows = (
        db.query(ThemeQuote.quote_id, ThemeGroup)
        .join(ThemeGroup, ThemeGroup.id == ThemeQuote.theme_id)
        .filter(ThemeQuote.quote_id.in_(quote_ids))
        .all()
    )
    result: dict[int, list[str]] = {}
    for qid, theme in rows:
        result.setdefault(qid, []).append(names.theme(theme))
    return result


def _load_tags(db: DbSession, quote_ids: list[int]) -> dict[int, list[str]]:
    """Map quote_id → list of tag names."""
    rows = (
        db.query(QuoteTag.quote_id, TagDefinition.name)
        .join(TagDefinition, TagDefinition.id == QuoteTag.tag_definition_id)
        .filter(QuoteTag.quote_id.in_(quote_ids))
        .order_by(TagDefinition.name)
        .all()
    )
    result: dict[int, list[str]] = {}
    for qid, name in rows:
        result.setdefault(qid, []).append(name)
    return result


def _load_speakers(
    db: DbSession, project_id: int
) -> dict[tuple[str, str], tuple[str, str]]:
    """Map (session_id, speaker_code) → (full_name, source_file).

    Keyed by the transcript's slot code, as quotes are. Joins Session →
    SessionSpeaker → Person, the last an outer join: a moderator nobody has
    identified (``person_id`` null, route C) is a speaker with no name, not a
    missing one.  Scoped to project.
    """
    rows = (
        db.query(
            SessionModel.session_id,
            SessionSpeaker.speaker_code,
            Person.full_name,
            SessionSpeaker.source_file,
        )
        .join(SessionSpeaker, SessionSpeaker.session_id == SessionModel.id)
        .outerjoin(Person, Person.id == SessionSpeaker.person_id)
        .filter(SessionModel.project_id == project_id)
        .all()
    )
    return {(sid, code): (name or "", sf) for sid, code, name, sf in rows}


def _load_section_order(
    db: DbSession, project_id: int, names: HeadingNames,
) -> dict[str, int]:
    """Map section name (as shown) → display_order for sorting."""
    clusters = db.query(ScreenCluster).filter(ScreenCluster.project_id == project_id).all()
    return {names.section(c): c.display_order for c in clusters}


# ---------------------------------------------------------------------------
# Featured quote selection (shared by dashboard + clip export)
# ---------------------------------------------------------------------------

_NEGATIVE_SENTIMENTS = {"frustration", "confusion", "doubt"}
_POSITIVE_SENTIMENTS = {"satisfaction", "confidence", "delight"}


def pick_featured_quotes(
    all_quotes: list[Quote],
    n: int = 9,
) -> list[Quote]:
    """Select the most interesting quotes for the dashboard or clip export.

    Word-count filter → score → diversify by participant and polarity.
    """
    if not all_quotes:
        return []

    # Filter: prefer quotes between 12–33 words.
    preferred = [q for q in all_quotes if 12 <= len(q.text.split()) <= 33]
    if len(preferred) >= n:
        candidates = preferred
    else:
        longer = [
            q for q in all_quotes
            if len(q.text.split()) >= 12 and q not in preferred
        ]
        candidates = preferred + longer
    if not candidates:
        candidates = list(all_quotes)

    def _score(q: Quote) -> float:
        s = 0.0
        s += min(q.intensity, 3)
        if q.sentiment in _NEGATIVE_SENTIMENTS:
            s += 2
        elif q.sentiment == "surprise":
            s += 2
        elif q.sentiment == "delight":
            s += 2
        elif q.sentiment in _POSITIVE_SENTIMENTS:
            s += 1
        if q.researcher_context:
            s += 1
        word_count = len(q.text.split())
        if word_count > 33:
            s -= min((word_count - 33) / 10, 2.0)
        return s

    scored = sorted(
        candidates,
        key=lambda q: (-_score(q), q.start_timecode),
    )

    picked: list[Quote] = []
    used_pids: set[str] = set()
    used_polarities: set[str] = set()

    def _polarity(q: Quote) -> str:
        if q.sentiment in _POSITIVE_SENTIMENTS:
            return "positive"
        if q.sentiment in _NEGATIVE_SENTIMENTS:
            return "negative"
        if q.sentiment == "surprise":
            return "surprise"
        return "neutral"

    # Pass 1: one per participant, different polarities.
    for q in scored:
        if len(picked) >= n:
            break
        pid = q.participant_id
        pol = _polarity(q)
        if pid not in used_pids and pol not in used_polarities:
            picked.append(q)
            used_pids.add(pid)
            used_polarities.add(pol)

    # Pass 2: relax polarity, still different participants.
    if len(picked) < n:
        for q in scored:
            if len(picked) >= n:
                break
            if q in picked:
                continue
            if q.participant_id not in used_pids:
                picked.append(q)
                used_pids.add(q.participant_id)

    # Pass 3: relax all constraints.
    if len(picked) < n:
        for q in scored:
            if len(picked) >= n:
                break
            if q not in picked:
                picked.append(q)

    return picked[:n]
