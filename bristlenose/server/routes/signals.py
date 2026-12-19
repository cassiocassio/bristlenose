"""Signals API endpoints — sentiment and tag-based signal concentration.

Four endpoints:

- ``GET /signals/sentiment`` — sentiment-based signal analysis (same data as
  ``window.BRISTLENOSE_ANALYSIS`` in the static render path)
- ``GET /signals/tags`` — flat analysis across all active groups (backward compat)
- ``GET /signals/codebooks`` — per-codebook analysis (groups partitioned by framework)
- ``GET /signals/elaborations`` — cached LLM elaborations, streamed

Tag-based endpoints compute the same concentration / agreement / intensity
maths as the pipeline's sentiment analysis, but using codebook groups as
the column dimension instead of sentiments.  A quote counts in a group
column if it has *any* tag from that group.

Quotes tagged in multiple groups count in each group column — this
inflates ``grand_total`` relative to the number of unique quotes.  The
trade-off is documented in the response and the signal maths remains
internally consistent.

Tag sources and weighting:
- **Accepted tags** (``QuoteTag`` rows): weight 1.0
- **Pending proposed tags** (``ProposedTag`` with status="pending", of an applied
  job only, ``autocode.of_applied_jobs``): weight = LLM confidence (0.0–1.0)
- **Denied proposed tags**: excluded entirely
- Accepted proposals already have a ``QuoteTag`` row — the endpoint
  de-duplicates to avoid double-counting.
"""

from __future__ import annotations

import asyncio
import logging
from collections import Counter, defaultdict
from collections.abc import AsyncIterator
from pathlib import Path
from typing import TYPE_CHECKING, Any

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from bristlenose.server import busy, quote_times, speaker_slots
from bristlenose.server.active_codebooks import active_project_groups
from bristlenose.server.autocode import of_applied_jobs
from bristlenose.server.heading_names import HeadingNames, section_anchor, theme_anchor
from bristlenose.server.signal_snapshots import (
    filter_snapshot_to_counted,
    latest_completed_snapshot,
    quote_reference_for_row,
    signal_quote_record,
    signals_preparing,
    snapshot_has_cards,
    snapshot_payload,
    store_completed_snapshot,
)
from bristlenose.signals.generic_detect import QuoteRecord, detect_signals_generic
from bristlenose.signals.generic_matrix import QuoteContribution, build_matrix_from_contributions
from bristlenose.signals.metrics import classify_flag

if TYPE_CHECKING:
    from bristlenose.server.elaboration import ElaborationResult
    from bristlenose.signals.models import Matrix, Signal
from bristlenose.server.models import (
    ClusterQuote,
    CodebookGroup,
    Project,
    ProposedTag,
    Quote,
    QuoteTag,
    ScreenCluster,
    TagDefinition,
    ThemeGroup,
    ThemeQuote,
)
from bristlenose.signals.sentiment_label import sentiment_label

router = APIRouter(prefix="/api")

# Lifecycle completion events can arrive while a prior Signals synthesis is
# still awaiting its model.  Keep each project's writes in arrival order: a
# newer event computes after the older one and therefore cannot be overwritten
# by a late result from that older event.  The server is single-process; the
# database remains the durability boundary.
_SNAPSHOT_WRITE_LOCKS: defaultdict[int, asyncio.Lock] = defaultdict(asyncio.Lock)

_TRADE_OFF_NOTE = (
    "Quotes tagged with codes from multiple groups count in each group column."
    " This inflates grand_total relative to the number of unique quotes."
    " Signal strengths are internally consistent within this analysis —"
    " compare them to each other, not against sentiment-based analysis."
)


# ---------------------------------------------------------------------------
# Response models
# ---------------------------------------------------------------------------


class TagSignalQuote(BaseModel):
    """One quote attached to a signal card."""

    text: str
    participant_id: str
    session_id: str
    start_seconds: float
    #: When the first word is said: the label and the seek. Put on at the
    #: route's edge and never stored (`quote_times.attach_to_signals`).
    speech_start: float | None = None
    intensity: int
    tag_names: list[str] = []
    segment_index: int = -1
    #: Stable reference for the immutable snapshot/card; not a database row ID.
    quote_id: str = ""


class SignalEvidenceFragmentOut(BaseModel):
    """An optional actionable phrase in a generated evidence playback."""

    start: int
    end: int
    text: str
    rationale: str


class SignalEvidenceAssertionOut(BaseModel):
    """Validated narrative evidence with its durable source pointer."""

    id: str
    ordinal: int
    text: str
    source_quote_id: str
    participant_id: str
    source_excerpt: str
    intervention_fragment: SignalEvidenceFragmentOut | None = None


class TagSignal(BaseModel):
    """A notable concentration pattern for a codebook group."""

    location: str
    source_type: str
    #: The Quotes lens anchor for ``location`` (``section-<id>``), keyed on
    #: the durable id so a rename cannot break the link.
    anchor: str = ""
    group_name: str
    colour_set: str = ""
    count: int
    participants: list[str]
    n_eff: float
    mean_intensity: float
    concentration: float
    composite_signal: float
    confidence: str
    flag: str | None = None
    #: What the chip says. For a sentiment card this is a feeling, a direction,
    #: or "Mixed sentiments" — never the group's own name, which tells a
    #: researcher nothing. For a codebook card it is the group name, which
    #: does. `label_kind` is "value" | "valence" | "mixed" | "group".
    label: str = ""
    label_kind: str = "group"
    quotes: list[TagSignalQuote]
    # Elaboration fields (populated when elaborate=True)
    signal_name: str | None = None
    pattern: str | None = None
    elaboration: str | None = None
    #: Generated and validated with title/claim; never inferred by the reader.
    evidence_assertions: list[SignalEvidenceAssertionOut] = []


class MatrixCellOut(BaseModel):
    """A single cell in the contingency table."""

    count: int
    weighted_count: float
    participants: dict[str, int]
    intensities: list[int]


class MatrixOut(BaseModel):
    """A row × column contingency matrix serialised for the client."""

    cells: dict[str, MatrixCellOut]
    row_totals: dict[str, int]
    col_totals: dict[str, int]
    grand_total: int
    row_labels: list[str]


class SourceBreakdown(BaseModel):
    """How many tag associations come from each source."""

    accepted: int
    pending: int
    total: int


class TagSignalsResponse(BaseModel):
    """Full tag-based analysis result (flat, all groups merged)."""

    signals: list[TagSignal]
    section_matrix: MatrixOut
    theme_matrix: MatrixOut
    total_participants: int
    columns: list[str]
    participant_ids: list[str]
    source_breakdown: SourceBreakdown
    trade_off_note: str


class CodebookSignalsOut(BaseModel):
    """Analysis result for one codebook (framework or user-created)."""

    codebook_id: str
    codebook_name: str
    colour_set: str
    signals: list[TagSignal]
    section_matrix: MatrixOut
    theme_matrix: MatrixOut
    columns: list[str]
    participant_ids: list[str]
    source_breakdown: SourceBreakdown
    tag_colour_indices: dict[str, int]


class CodebookSignalsListResponse(BaseModel):
    """All per-codebook analyses for a project."""

    codebooks: list[CodebookSignalsOut]
    total_participants: int
    trade_off_note: str


class StoredSignalSnapshotResponse(BaseModel):
    """The last completed card set, or no snapshot for a new project."""

    snapshot: dict[str, object] | None
    source: str | None
    computed_at: str | None
    #: True only while the desktop sidecar is recovering a missing first
    #: snapshot.  The reader uses it to receive that quiet background result
    #: without ever treating offline/no-provider as a retryable user task.
    pending: bool = False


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


def _natural_sort_pids(pids: set[str]) -> list[str]:
    """Sort participant IDs naturally: p1, p2, …, p10."""
    return sorted(pids, key=lambda p: (p[0], int(p[1:]) if p[1:].isdigit() else 0))


def _serialize_matrix(matrix: object) -> MatrixOut:
    """Convert a Matrix dataclass to the response model."""
    from bristlenose.signals.models import Matrix

    assert isinstance(matrix, Matrix)
    cells_out: dict[str, MatrixCellOut] = {}
    for key, cell in matrix.cells.items():
        cells_out[key] = MatrixCellOut(
            count=cell.count,
            weighted_count=round(cell.weighted_count, 2),
            participants=dict(cell.participants),
            intensities=list(cell.intensities),
        )
    return MatrixOut(
        cells=cells_out,
        row_totals=dict(matrix.row_totals),
        col_totals=dict(matrix.col_totals),
        grand_total=matrix.grand_total,
        row_labels=list(matrix.row_labels),
    )


_EMPTY_BREAKDOWN = SourceBreakdown(accepted=0, pending=0, total=0)

_EMPTY_MATRIX = MatrixOut(
    cells={}, row_totals={}, col_totals={}, grand_total=0, row_labels=[],
)


#: The sentiment framework's group, whatever a codebook chooses to call it.
#: Matched on the group name because that is what reaches this function; the
#: framework's *display* name is "Emotional & Cognitive Signals" and never
#: appears here.
def _is_sentiment_group(group_name: str) -> bool:
    return group_name == "Sentiment"


def _serialize_signal(
    s: object,
    group_colour_sets: dict[str, str],
    total_participants: int,
    anchors: dict[str, str] | None = None,
) -> TagSignal:
    """Convert a Signal dataclass to the response model."""
    from bristlenose.server.elaboration import compute_quote_reference
    from bristlenose.signals.models import Signal

    assert isinstance(s, Signal)

    # The chip's own words. The sentiment framework's group is literally named
    # "Sentiment", which is the framework talking rather than the finding — so
    # a sentiment card resolves to what its quotes actually say. Every other
    # group names itself perfectly well.
    label, label_kind, flag = s.sentiment, "group", s.flag
    if _is_sentiment_group(s.sentiment):
        resolved = sentiment_label(s.quotes)
        if resolved is not None:
            label, label_kind = resolved.text, resolved.kind
            # classify_flag keys on a sentiment VALUE, so it has returned None
            # for every rendered card since the group card replaced the value
            # cards. Give it the subset the label names and it works again.
            if resolved.kind == "value":
                # `total_participants` is the STUDY's count, not the card's.
                # Passing `len(s.participants)` made breadth `n_eff / its own
                # participants`, which is <= 1 by construction and sits near it
                # whenever contributions are even — so FLAG_BREADTH (0.30)
                # could not bind, every positive card above FLAG_MIN_SIGNAL
                # read "Win" rather than sometimes "Success", and every
                # negative one at intensity >= 2.0 read "Problem" rather than
                # "Niggle". The broad/narrow split is the whole point of the
                # vocabulary, and it was collapsed on the only path that
                # renders. The pipeline's own call sites always passed the
                # study count (signals.py:111, generic_signals.py:121).
                flag = classify_flag(
                    resolved.text, s.composite_signal, s.n_eff,
                    total_participants, s.mean_intensity,
                )

    return TagSignal(
        location=s.location,
        source_type=s.source_type,
        anchor=(anchors or {}).get(f"{s.source_type}|{s.location}", ""),
        group_name=s.sentiment,  # carries group name (historical field name)
        colour_set=group_colour_sets.get(s.sentiment, ""),
        count=s.count,
        participants=s.participants,
        n_eff=round(s.n_eff, 2),
        mean_intensity=round(s.mean_intensity, 2),
        concentration=round(s.concentration, 2),
        composite_signal=round(s.composite_signal, 4),
        confidence=s.confidence,
        flag=flag,
        label=label,
        label_kind=label_kind,
        quotes=[
            TagSignalQuote(
                text=q.text,
                participant_id=q.participant_id,
                session_id=q.session_id,
                start_seconds=q.start_seconds,
                intensity=q.intensity,
                tag_names=list(q.tag_names),
                segment_index=q.segment_index,
                quote_id=compute_quote_reference(q),
            )
            for q in s.quotes
        ],
    )


# ---------------------------------------------------------------------------
# Shared data loading
# ---------------------------------------------------------------------------


class _SharedProjectData:
    """Data shared across per-codebook computations."""

    def __init__(
        self,
        all_quotes: list[Quote],
        quote_by_id: dict[int, Quote],
        quote_section: dict[int, str],
        quote_theme: dict[int, str],
        section_row_labels: list[str],
        theme_row_labels: list[str],
        total_participants: int,
        anchors: dict[str, str],
        names: HeadingNames,
    ) -> None:
        self.all_quotes = all_quotes
        self.quote_by_id = quote_by_id
        self.quote_section = quote_section
        self.quote_theme = quote_theme
        self.section_row_labels = section_row_labels
        self.theme_row_labels = theme_row_labels
        self.total_participants = total_participants
        self.anchors = anchors
        self.names = names


def _load_shared_data(db: Session, project_id: int) -> _SharedProjectData | None:
    """Load quotes, section/theme mappings — shared across codebook partitions."""
    all_quotes = speaker_slots.analysis_quotes(db, project_id)
    if not all_quotes:
        return None

    quote_by_id: dict[int, Quote] = {q.id: q for q in all_quotes}

    clusters = (
        db.query(ScreenCluster)
        .filter_by(project_id=project_id)
        .order_by(ScreenCluster.display_order)
        .all()
    )
    # Signals are keyed by the name the researcher sees, renames included.
    names = HeadingNames.load(db, project_id)
    cluster_id_to_label = {c.id: names.section(c) for c in clusters}
    section_row_labels = list(cluster_id_to_label.values())

    cqs = db.query(ClusterQuote).filter(
        ClusterQuote.cluster_id.in_(cluster_id_to_label.keys())
    ).all() if cluster_id_to_label else []
    quote_section: dict[int, str] = {
        cq.quote_id: cluster_id_to_label[cq.cluster_id] for cq in cqs
    }

    themes = db.query(ThemeGroup).filter_by(project_id=project_id).all()
    theme_id_to_label = {t.id: names.theme(t) for t in themes}
    theme_row_labels = list(theme_id_to_label.values())

    tqs = db.query(ThemeQuote).filter(
        ThemeQuote.theme_id.in_(theme_id_to_label.keys())
    ).all() if theme_id_to_label else []
    quote_theme: dict[int, str] = {
        tq.quote_id: theme_id_to_label[tq.theme_id] for tq in tqs
    }

    all_pids: set[str] = set()
    for q in all_quotes:
        if q.participant_id.startswith("p"):
            all_pids.add(q.participant_id)

    return _SharedProjectData(
        all_quotes=all_quotes,
        quote_by_id=quote_by_id,
        quote_section=quote_section,
        quote_theme=quote_theme,
        section_row_labels=section_row_labels,
        theme_row_labels=theme_row_labels,
        total_participants=len(all_pids),
        anchors=_location_anchors(clusters, themes, names),
        names=names,
    )


def _location_anchors(
    clusters: list[ScreenCluster], themes: list[ThemeGroup], names: HeadingNames,
) -> dict[str, str]:
    """``"section|<shown name>"`` → that section's Quotes lens anchor.

    A signal carries its location as a name, so this is how a card finds its
    way back to the group by id. Two groups shown under one name are one row
    in the matrix; the link goes to the first.
    """
    anchors: dict[str, str] = {}
    for c in clusters:
        anchors.setdefault(f"section|{names.section(c)}", section_anchor(c.id))
    for t in themes:
        anchors.setdefault(f"theme|{names.theme(t)}", theme_anchor(t.id))
    return anchors


# ---------------------------------------------------------------------------
# Sentiment analysis endpoint
# ---------------------------------------------------------------------------


def _to_camel(name: str) -> str:
    """Convert snake_case to camelCase for JSON serialisation."""
    parts = name.split("_")
    return parts[0] + "".join(w.capitalize() for w in parts[1:])


class _CamelModel(BaseModel):
    """Base model that serialises field names as camelCase."""

    model_config = {"alias_generator": _to_camel, "populate_by_name": True}


class _SentimentMatrixCellOut(_CamelModel):
    """A single cell in the sentiment contingency table."""

    count: int


class _SentimentMatrixOut(_CamelModel):
    """A row x column sentiment matrix serialised for the client."""

    cells: dict[str, _SentimentMatrixCellOut]
    row_totals: dict[str, int]
    col_totals: dict[str, int]
    grand_total: int
    row_labels: list[str]


class _SentimentSignalQuoteOut(_CamelModel):
    """One quote attached to a sentiment signal card."""

    text: str
    pid: str
    session_id: str
    start_seconds: float
    #: As `TagSignalQuote.speech_start`.
    speech_start: float | None = None
    intensity: int
    segment_index: int


class _SentimentSignalOut(_CamelModel):
    """A notable sentiment concentration pattern."""

    location: str
    source_type: str
    anchor: str = ""  # see TagSignal.anchor
    sentiment: str
    count: int
    participants: list[str]
    n_eff: float
    mean_intensity: float
    concentration: float
    composite_signal: float
    confidence: str
    flag: str | None = None
    quotes: list[_SentimentSignalQuoteOut]


class SentimentSignalsResponse(_CamelModel):
    """Full sentiment-based analysis result (matches SentimentSignalsData TS type)."""

    signals: list[_SentimentSignalOut]
    section_matrix: _SentimentMatrixOut
    theme_matrix: _SentimentMatrixOut
    total_participants: int
    sentiments: list[str]
    participant_ids: list[str]


def _serialize_sentiment_matrix(matrix: object) -> _SentimentMatrixOut:
    """Convert a Matrix dataclass to the camelCase response model."""
    from bristlenose.signals.models import Matrix

    assert isinstance(matrix, Matrix)
    cells_out: dict[str, _SentimentMatrixCellOut] = {}
    for key, cell in matrix.cells.items():
        cells_out[key] = _SentimentMatrixCellOut(count=cell.count)
    return _SentimentMatrixOut(
        cells=cells_out,
        row_totals=dict(matrix.row_totals),
        col_totals=dict(matrix.col_totals),
        grand_total=matrix.grand_total,
        row_labels=list(matrix.row_labels),
    )


def _serialize_sentiment_signal(s: object, anchors: dict[str, str]) -> _SentimentSignalOut:
    """Convert a Signal dataclass to the camelCase response model."""
    from bristlenose.signals.models import Signal

    assert isinstance(s, Signal)
    return _SentimentSignalOut(
        location=s.location,
        source_type=s.source_type,
        anchor=anchors.get(f"{s.source_type}|{s.location}", ""),
        sentiment=s.sentiment,
        count=s.count,
        participants=s.participants,
        n_eff=round(s.n_eff, 2),
        mean_intensity=round(s.mean_intensity, 2),
        concentration=round(s.concentration, 2),
        composite_signal=round(s.composite_signal, 4),
        confidence=s.confidence,
        flag=s.flag,
        quotes=[
            _SentimentSignalQuoteOut(
                text=q.text,
                pid=q.participant_id,
                session_id=q.session_id,
                start_seconds=q.start_seconds,
                intensity=q.intensity,
                segment_index=q.segment_index,
            )
            for q in s.quotes
        ],
    )


@router.get(
    "/projects/{project_id}/signals/sentiment",
    response_model=SentimentSignalsResponse,
)
def get_sentiment_analysis(
    project_id: int,
    request: Request,
    top_n: int = Query(default=12, ge=1, le=100),
) -> SentimentSignalsResponse:
    """Compute sentiment-based signal analysis for a project.

    Returns the same data shape as ``window.BRISTLENOSE_ANALYSIS`` in the
    static render path.  Uses lightweight adapter objects to bridge DB
    models to the pipeline analysis functions.
    """
    from dataclasses import dataclass, field

    from bristlenose.models import Sentiment
    from bristlenose.signals.detect import detect_signals
    from bristlenose.signals.matrix import build_section_matrix, build_theme_matrix

    db = _get_db(request)
    try:
        _check_project(db, project_id)

        shared = _load_shared_data(db, project_id)
        if shared is None:
            return _empty_sentiment_response()

        # Build lightweight adapter objects matching pipeline model interfaces.
        # Only the fields used by build_section_matrix / build_theme_matrix /
        # detect_signals are needed.

        @dataclass
        class _QuoteAdapter:
            text: str
            participant_id: str
            session_id: str
            start_timecode: float
            sentiment: Sentiment | None
            intensity: int
            segment_index: int

        @dataclass
        class _ClusterAdapter:
            screen_label: str
            display_order: int
            quotes: list[_QuoteAdapter] = field(default_factory=list)

        @dataclass
        class _ThemeAdapter:
            theme_label: str
            quotes: list[_QuoteAdapter] = field(default_factory=list)

        # Build adapter quotes from DB quotes
        adapter_quotes: dict[int, _QuoteAdapter] = {}
        for q in shared.all_quotes:
            sent: Sentiment | None = None
            if q.sentiment:
                try:
                    sent = Sentiment(q.sentiment)
                except ValueError:
                    pass
            adapter_quotes[q.id] = _QuoteAdapter(
                text=q.text,
                participant_id=q.participant_id,
                session_id=q.session_id,
                start_timecode=q.start_timecode,
                sentiment=sent,
                intensity=q.intensity,
                segment_index=q.segment_index,
            )

        # Build cluster adapters
        clusters = (
            db.query(ScreenCluster)
            .filter_by(project_id=project_id)
            .order_by(ScreenCluster.display_order)
            .all()
        )
        names = shared.names
        cluster_adapters: list[_ClusterAdapter] = []
        for c in clusters:
            ca = _ClusterAdapter(
                screen_label=names.section(c),
                display_order=c.display_order,
            )
            cluster_adapters.append(ca)

        # Attach quotes to clusters via ClusterQuote join
        cluster_id_to_adapter = {c.id: ca for c, ca in zip(clusters, cluster_adapters, strict=True)}
        cqs = (
            db.query(ClusterQuote)
            .filter(ClusterQuote.cluster_id.in_(cluster_id_to_adapter.keys()))
            .all()
        ) if cluster_id_to_adapter else []
        for cq in cqs:
            aq = adapter_quotes.get(cq.quote_id)
            cluster_adapter = cluster_id_to_adapter.get(cq.cluster_id)
            if aq and cluster_adapter:
                cluster_adapter.quotes.append(aq)

        # Build theme adapters
        themes = db.query(ThemeGroup).filter_by(project_id=project_id).all()
        theme_adapters: list[_ThemeAdapter] = []
        for t in themes:
            ta = _ThemeAdapter(theme_label=names.theme(t))
            theme_adapters.append(ta)

        # Attach quotes to themes via ThemeQuote join
        theme_id_to_adapter = {t.id: ta for t, ta in zip(themes, theme_adapters, strict=True)}
        tqs = (
            db.query(ThemeQuote)
            .filter(ThemeQuote.theme_id.in_(theme_id_to_adapter.keys()))
            .all()
        ) if theme_id_to_adapter else []
        for tq in tqs:
            aq = adapter_quotes.get(tq.quote_id)
            theme_adapter = theme_id_to_adapter.get(tq.theme_id)
            if aq and theme_adapter:
                theme_adapter.quotes.append(aq)

        # Run analysis pipeline functions
        section_matrix = build_section_matrix(cluster_adapters)  # type: ignore[arg-type]
        theme_matrix = build_theme_matrix(theme_adapters)  # type: ignore[arg-type]

        result = detect_signals(
            section_matrix,
            theme_matrix,
            cluster_adapters,  # type: ignore[arg-type]
            theme_adapters,  # type: ignore[arg-type]
            shared.total_participants,
            top_n=top_n,
        )

        # Collect participant IDs
        all_pids: set[str] = set()
        for s in result.signals:
            all_pids.update(s.participants)

        return quote_times.attach_to_signals(db, project_id, SentimentSignalsResponse(
            signals=[_serialize_sentiment_signal(s, shared.anchors) for s in result.signals],
            section_matrix=_serialize_sentiment_matrix(result.section_matrix),
            theme_matrix=_serialize_sentiment_matrix(result.theme_matrix),
            total_participants=result.total_participants,
            sentiments=result.sentiments,
            participant_ids=_natural_sort_pids(all_pids),
        ))
    finally:
        db.close()


def _empty_sentiment_response() -> SentimentSignalsResponse:
    """Return an empty sentiment analysis result."""
    empty = _SentimentMatrixOut(
        cells={}, row_totals={}, col_totals={}, grand_total=0, row_labels=[],
    )
    return SentimentSignalsResponse(
        signals=[],
        section_matrix=empty,
        theme_matrix=empty,
        total_participants=0,
        sentiments=[],
        participant_ids=[],
    )


# ---------------------------------------------------------------------------
# Core analysis logic (used by both tag endpoints)
# ---------------------------------------------------------------------------


def _compute_group_analysis(
    active_groups: list[CodebookGroup],
    shared: _SharedProjectData,
    db: Session,
    top_n: int,
) -> tuple[
    list[Signal],
    Matrix,  # section_matrix
    Matrix,  # theme_matrix
    list[str],  # col_labels
    SourceBreakdown,
    dict[str, str],  # group_name -> colour_set
    dict[int, dict[str, list[str]]],  # quote_id -> {group_name: [tag_names]}
] | None:
    """Run signal analysis for a set of codebook groups.

    Returns None if no tag data available.
    """
    group_id_to_name = {g.id: g.name for g in active_groups}
    group_name_to_colour_set = {g.name: g.colour_set for g in active_groups}
    col_labels = [g.name for g in active_groups]

    # Load tag definitions
    tag_defs = (
        db.query(TagDefinition)
        .filter(TagDefinition.codebook_group_id.in_(group_id_to_name.keys()))
        .all()
    )
    tag_def_to_group: dict[int, str] = {
        td.id: group_id_to_name[td.codebook_group_id] for td in tag_defs
    }
    tag_def_to_name: dict[int, str] = {td.id: td.name for td in tag_defs}

    if not tag_def_to_group:
        return None

    # Accepted tags (QuoteTag) — weight 1.0
    accepted_tags = (
        db.query(QuoteTag)
        .filter(QuoteTag.tag_definition_id.in_(tag_def_to_group.keys()))
        .all()
    )

    # quote_id -> {group_name: weight} — highest weight wins per group
    quote_group_weights: dict[int, dict[str, float]] = {}
    # quote_id -> {group_name: [tag_name, ...]}
    quote_tag_names: dict[int, dict[str, list[str]]] = {}
    accepted_count = 0
    for qt in accepted_tags:
        # A tag on a quote that isn't counted (hidden, out of evidence, or in
        # another project: this query has no project filter) contributes
        # nothing, not even to the "based on N tags" footer.
        if qt.quote_id not in shared.quote_by_id:
            continue
        gname = tag_def_to_group.get(qt.tag_definition_id)
        tname = tag_def_to_name.get(qt.tag_definition_id, "")
        if gname:
            weights = quote_group_weights.setdefault(qt.quote_id, {})
            weights[gname] = max(weights.get(gname, 0.0), 1.0)
            names = quote_tag_names.setdefault(qt.quote_id, {}).setdefault(gname, [])
            if tname and tname not in names:
                names.append(tname)
            accepted_count += 1

    # Pending proposed tags — weight = confidence
    accepted_pairs: set[tuple[int, int]] = {
        (qt.quote_id, qt.tag_definition_id) for qt in accepted_tags
    }

    pending_proposals = (
        db.query(ProposedTag)
        .filter(
            ProposedTag.tag_definition_id.in_(tag_def_to_group.keys()),
            ProposedTag.status == "pending",
            of_applied_jobs(),  # never a run still coding, stopped or failed (D32)
        )
        .all()
    )

    pending_count = 0
    for pt in pending_proposals:
        if pt.quote_id not in shared.quote_by_id:
            continue
        if (pt.quote_id, pt.tag_definition_id) in accepted_pairs:
            continue
        gname = tag_def_to_group.get(pt.tag_definition_id)
        tname = tag_def_to_name.get(pt.tag_definition_id, "")
        if gname and pt.confidence > 0:
            weights = quote_group_weights.setdefault(pt.quote_id, {})
            weights[gname] = max(weights.get(gname, 0.0), pt.confidence)
            names = quote_tag_names.setdefault(pt.quote_id, {}).setdefault(gname, [])
            if tname and tname not in names:
                names.append(tname)
            pending_count += 1

    if not quote_group_weights:
        return None

    source_breakdown = SourceBreakdown(
        accepted=accepted_count,
        pending=pending_count,
        total=accepted_count + pending_count,
    )

    # Build contributions and quote lookups
    section_contributions: list[QuoteContribution] = []
    theme_contributions: list[QuoteContribution] = []
    section_quote_lookup: dict[str, list[QuoteRecord]] = {}
    theme_quote_lookup: dict[str, list[QuoteRecord]] = {}

    for qid, group_weights in quote_group_weights.items():
        q = shared.quote_by_id.get(qid)
        if q is None:
            continue

        section_label = shared.quote_section.get(qid)
        theme_label = shared.quote_theme.get(qid)

        for gname, weight in group_weights.items():
            tag_names_for_quote = quote_tag_names.get(qid, {}).get(gname, [])
            qr = signal_quote_record(q, tag_names_for_quote)

            if section_label:
                section_contributions.append(
                    QuoteContribution(
                        row_label=section_label,
                        col_label=gname,
                        participant_id=q.participant_id,
                        intensity=q.intensity,
                        weight=weight,
                    )
                )
                section_quote_lookup.setdefault(
                    f"{section_label}|{gname}", [],
                ).append(qr)

            if theme_label:
                theme_contributions.append(
                    QuoteContribution(
                        row_label=theme_label,
                        col_label=gname,
                        participant_id=q.participant_id,
                        intensity=q.intensity,
                        weight=weight,
                    )
                )
                theme_quote_lookup.setdefault(
                    f"{theme_label}|{gname}", [],
                ).append(qr)

    # Build matrices
    section_matrix = build_matrix_from_contributions(
        section_contributions, shared.section_row_labels, col_labels,
    )
    theme_matrix = build_matrix_from_contributions(
        theme_contributions, shared.theme_row_labels, col_labels,
    )

    # Detect signals
    signals, section_matrix, theme_matrix = detect_signals_generic(
        section_matrix,
        theme_matrix,
        col_labels,
        shared.total_participants,
        section_quote_lookup,
        theme_quote_lookup,
        top_n=top_n,
    )

    return (
        signals,
        section_matrix,
        theme_matrix,
        col_labels,
        source_breakdown,
        group_name_to_colour_set,
        quote_tag_names,
    )


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------


@router.get(
    "/projects/{project_id}/signals/tags",
    response_model=TagSignalsResponse,
)
def get_tag_analysis(
    project_id: int,
    request: Request,
    groups: str | None = Query(
        default=None, description="Comma-separated group IDs to include",
    ),
    top_n: int = Query(default=12, ge=1, le=100),
) -> TagSignalsResponse:
    """Compute tag-based signal analysis for a project (flat, all groups merged).

    Backward-compatible endpoint — merges all codebook groups into one analysis.
    """
    db = _get_db(request)
    try:
        _check_project(db, project_id)
        active_groups = _resolve_active_groups(db, project_id, groups)
        if not active_groups:
            return _empty_tag_response()

        shared = _load_shared_data(db, project_id)
        if shared is None:
            return _empty_tag_response()

        result = _compute_group_analysis(active_groups, shared, db, top_n)
        if result is None:
            return _empty_tag_response()

        signals, section_matrix, theme_matrix, col_labels, breakdown, colour_sets, _ = result

        signal_pids: set[str] = set()
        for s in signals:
            signal_pids.update(s.participants)

        return quote_times.attach_to_signals(db, project_id, TagSignalsResponse(
            signals=[
                _serialize_signal(s, colour_sets, shared.total_participants, shared.anchors)
                for s in signals
            ],
            section_matrix=_serialize_matrix(section_matrix),
            theme_matrix=_serialize_matrix(theme_matrix),
            total_participants=shared.total_participants,
            columns=col_labels,
            participant_ids=_natural_sort_pids(signal_pids),
            source_breakdown=breakdown,
            trade_off_note=_TRADE_OFF_NOTE,
        ))
    finally:
        db.close()


@router.get("/projects/{project_id}/signals/elaborations")
async def stream_elaborations(
    project_id: int,
    request: Request,
    top_n: int = Query(default=12, ge=1, le=100),
) -> StreamingResponse:
    """Findings, sent as each one is written, instead of all at the end.

    The lens draws its cards from `/signals/codebooks` immediately and then
    opens this, so a headline appears on a card that is already on screen
    rather than the whole page waiting behind a skeleton. On a warm cache every
    event arrives at once and the reader sees nothing happen, which is correct.

    **The client must read this with `fetch`, not `EventSource`.** Every API
    call here carries a bearer token and `EventSource` cannot set headers —
    which is the kind of thing that is discovered after the endpoint is built,
    so it is recorded before it.

    Deliberately NOT embedded in the export: an exported report is a file with
    no server, and its findings are already written into the payload. Listed in
    `SERVER_ONLY_PATH_TEMPLATES`; `tests/test_serve_export_coverage.py` fails
    the build if a new project GET is classified as neither.
    """
    import json as _json

    async def _events() -> AsyncIterator[str]:
        # Marked and waited before the cards are read, as `_build_codebook_analysis`
        # does for `elaborate`: this route builds with `elaborate=False` and sends the
        # cards to the model itself.
        with busy.working("signals"):
            await busy.wait_for_deletes()
            async for event in _stream_events():
                yield event

    async def _stream_events() -> AsyncIterator[str]:
        db = _get_db(request)
        try:
            base = await get_codebook_analysis(
                project_id, request, top_n=top_n, elaborate=False,
            )
            if not base.codebooks:
                yield "event: done\ndata: {}\n\n"
                return

            sent = 0
            async for key, elab in _elaborate_signals(
                base.codebooks, db, project_id,
                project_dir=getattr(request.app.state, "project_dir", None),
            ):
                sent += 1
                payload = _json.dumps({
                    "key": key,
                    "signal_name": elab.signal_name,
                    "pattern": elab.pattern,
                    "elaboration": elab.elaboration,
                    "evidence_assertions": elab.evidence_assertions,
                })
                yield f"event: elaboration\ndata: {payload}\n\n"

            # `done` is not a courtesy. A card with no finding is
            # indistinguishable from one whose finding has not arrived yet, so
            # without a terminator the reader keeps a placeholder for ever on
            # every card the model declined to name — which is exactly the
            # motionless-grey-bar defect this endpoint exists to end.
            yield f"event: done\ndata: {_json.dumps({'count': sent})}\n\n"
        except Exception:  # noqa: BLE001 - the stream must terminate, always
            logging.getLogger(__name__).exception("elaboration stream failed")
            # Same reasoning as `done`: a client left hanging shows placeholders
            # for ever. It is told the stream ended badly and stops waiting.
            yield "event: error\ndata: {}\n\n"
        finally:
            db.close()

    return StreamingResponse(
        _events(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            # nginx and friends buffer a stream into one response, which turns
            # progressive delivery back into the wait it replaced.
            "X-Accel-Buffering": "no",
        },
    )


@router.get(
    "/projects/{project_id}/signals/snapshot",
    response_model=StoredSignalSnapshotResponse,
)
def get_stored_signal_snapshot(project_id: int, request: Request) -> StoredSignalSnapshotResponse:
    """Read the last completed analysis; never calculate or call an LLM."""
    db = _get_db(request)
    try:
        _check_project(db, project_id)
        snapshot = latest_completed_snapshot(db, project_id)
        if snapshot is None:
            return StoredSignalSnapshotResponse(
                snapshot=None,
                source=None,
                computed_at=None,
                pending=signals_preparing(request.app.state),
            )
        # A hide made after the snapshot was built must show here too: keep only
        # what counts now. Filtering only removes, so this stays a read.
        counted = Counter(
            quote_reference_for_row(q) for q in speaker_slots.analysis_quotes(db, project_id)
        )
        return StoredSignalSnapshotResponse(
            snapshot=quote_times.attach_to_signals(
                db, project_id, filter_snapshot_to_counted(snapshot_payload(snapshot), counted),
            ),
            source=snapshot.source,
            computed_at=snapshot.computed_at.isoformat(),
            # An empty report (a study with nothing to show yet) is not the
            # report: while the first one with cards is on its way, say so.
            pending=signals_preparing(request.app.state) and not snapshot_has_cards(snapshot),
        )
    finally:
        db.close()


async def _build_codebook_analysis(
    project_id: int,
    request: Request | None = None,
    top_n: int = 12,
    elaborate: bool = False,
    *,
    db: Session | None = None,
    project_dir: Path | None = None,
    _waited: bool = False,
) -> CodebookSignalsListResponse:
    """Compute per-codebook signal analysis for a project.

    Groups are partitioned by framework — each framework becomes a separate
    codebook entry. User-created groups (framework_id=None) are collected
    into a single "Custom" codebook.

    With ``elaborate``, the cards are sent to the model, so the build marks itself busy
    and waits for a Delete Session in flight BEFORE reading the study: the quotes are
    read here, not in ``generate_elaborations``, so its own wait came too late to keep a
    deleted session's quotes out of the prompt (found 18 Dec 2026).
    """
    if elaborate and not _waited:
        with busy.working("signals"):
            await busy.wait_for_deletes()
            return await _build_codebook_analysis(
                project_id, request, top_n, elaborate,
                db=db, project_dir=project_dir, _waited=True,
            )
    owns_db = db is None
    if db is None:
        if request is None:
            raise ValueError("request or database session required for signal analysis")
        db = _get_db(request)
    if project_dir is None and request is not None:
        project_dir = getattr(request.app.state, "project_dir", None)
    try:
        _check_project(db, project_id)
        active_groups = _resolve_active_groups(db, project_id, groups=None)
        if not active_groups:
            return CodebookSignalsListResponse(
                codebooks=[], total_participants=0, trade_off_note=_TRADE_OFF_NOTE,
            )

        shared = _load_shared_data(db, project_id)
        if shared is None:
            return CodebookSignalsListResponse(
                codebooks=[], total_participants=0, trade_off_note=_TRADE_OFF_NOTE,
            )

        # Partition groups by codebook identity
        partitions: dict[str, list[CodebookGroup]] = defaultdict(list)
        for g in active_groups:
            key = g.framework_id or "custom"
            partitions[key].append(g)

        codebooks: list[CodebookSignalsOut] = []
        for codebook_id, cb_groups in partitions.items():
            result = _compute_group_analysis(cb_groups, shared, db, top_n)
            if result is None:
                continue

            (
                signals, section_matrix, theme_matrix,
                col_labels, breakdown, colour_sets, quote_tag_names,
            ) = result

            signal_pids: set[str] = set()
            for s in signals:
                signal_pids.update(s.participants)

            # Resolve codebook name and representative colour_set
            codebook_name, codebook_colour = _resolve_codebook_identity(
                codebook_id, cb_groups,
            )

            # Build tag_colour_indices: tag_name -> slot index within its group
            tag_colour_indices = _build_tag_colour_indices(cb_groups, db)

            codebooks.append(CodebookSignalsOut(
                codebook_id=codebook_id,
                codebook_name=codebook_name,
                colour_set=codebook_colour,
                signals=[
                    _serialize_signal(s, colour_sets, shared.total_participants, shared.anchors)
                    for s in signals
                ],
                section_matrix=_serialize_matrix(section_matrix),
                theme_matrix=_serialize_matrix(theme_matrix),
                columns=col_labels,
                participant_ids=_natural_sort_pids(signal_pids),
                source_breakdown=breakdown,
                tag_colour_indices=tag_colour_indices,
            ))

        # Generate elaborations for top N framework signals
        if elaborate and codebooks:
            # Drain the generator: this endpoint answers once, with
            # everything. The streaming sibling forwards the same yields.
            async for _key, _elab in _elaborate_signals(
                codebooks, db, project_id,
                project_dir=project_dir,
            ):
                pass

        return CodebookSignalsListResponse(
            codebooks=codebooks,
            total_participants=shared.total_participants,
            trade_off_note=_TRADE_OFF_NOTE,
        )
    finally:
        if owns_db:
            db.close()


async def materialise_completed_signal_snapshot(
    db: Session,
    project_id: int,
    *,
    source: str,
    project_dir: Path | None = None,
) -> None:
    """Calculate and persist a complete card set after an LLM coding lifecycle.

    This function is intentionally not called by either Signals reader route.
    It is the only bridge from a successful AutoCode/reapply completion to the
    durable lens artifact.

    Marked busy, and waited for a delete, across the build AND the store: a delete that
    started after the build but before the store would otherwise find nothing busy, and
    the stored snapshot keep its session's quotes (found by review, 19 Dec 2026).
    """
    with busy.working("signals"):
        await busy.wait_for_deletes()
        async with _SNAPSHOT_WRITE_LOCKS[project_id]:
            result = await _build_codebook_analysis(
                project_id,
                db=db,
                elaborate=True,
                project_dir=project_dir,
                _waited=True,
            )
            # The answer as the engine made it: a stored report holds no derived time.
            payload = quote_times.strip_from_signals(result.model_dump(mode="json"))
            # A snapshot is the reader's frozen last-good report.  The elaboration
            # layer deliberately returns cache hits on a provider failure, which is
            # right for an interactive reader but not sufficient to replace this
            # artifact: a partial answer would erase completed findings offline.
            if not _signal_snapshot_has_complete_narratives(payload):
                logging.getLogger(__name__).warning(
                    "Signal snapshot materialisation skipped for project %s: "
                    "not every computed card has a narrative",
                    project_id,
                )
                return
            store_completed_snapshot(
                db,
                project_id,
                source=source,
                payload=payload,
            )
            db.commit()


def _signal_snapshot_has_complete_narratives(payload: dict[str, Any]) -> bool:
    """Whether every materialised card has its complete narrative bundle.

    An empty analysis is a valid, complete snapshot.  For a non-empty one,
    title and claim are an atomic reader contract: retain the previous snapshot
    rather than publishing partially generated metric cards.
    """
    for codebook in payload.get("codebooks", []):
        # Custom groups intentionally have no framework definition, therefore
        # cannot be sent through the interpretation prompt yet. They are
        # complete as metrics-only cards; their absence must not prevent a
        # framework snapshot from being frozen.
        if codebook.get("codebook_id") == "custom":
            continue
        for signal in codebook.get("signals", []):
            if not signal.get("signal_name") or not signal.get("elaboration"):
                return False
    return True


@router.get(
    "/projects/{project_id}/signals/codebooks",
    response_model=CodebookSignalsListResponse,
)
async def get_codebook_analysis(
    project_id: int,
    request: Request,
    top_n: int = Query(default=12, ge=1, le=100),
    elaborate: bool = Query(default=False),
) -> CodebookSignalsListResponse:
    """Compute live analysis for legacy callers; it never persists a snapshot."""
    result = await _build_codebook_analysis(
        project_id,
        request,
        top_n=top_n,
        elaborate=elaborate,
    )
    db = _get_db(request)
    try:
        return quote_times.attach_to_signals(db, project_id, result)
    finally:
        db.close()


# ---------------------------------------------------------------------------
# Private helpers
# ---------------------------------------------------------------------------


def _resolve_active_groups(
    db: Session, project_id: int, groups: str | None,
) -> list[CodebookGroup]:
    """Resolve which codebook groups to include."""
    if groups:
        try:
            group_ids = [int(g.strip()) for g in groups.split(",") if g.strip()]
        except ValueError:
            raise HTTPException(
                status_code=400, detail="groups must be comma-separated integers",
            ) from None
        return active_project_groups(db, project_id, group_ids=group_ids)

    return active_project_groups(db, project_id)


def _resolve_codebook_identity(
    codebook_id: str, groups: list[CodebookGroup],
) -> tuple[str, str]:
    """Return (display_name, representative_colour_set) for a codebook partition."""
    if codebook_id == "custom":
        colour = groups[0].colour_set if groups else "ux"
        return ("Custom", colour)

    from bristlenose.server.codebook import get_template

    template = get_template(codebook_id)
    name = template.title if template else codebook_id.title()
    colour = groups[0].colour_set if groups else "ux"
    return (name, colour)


def _build_tag_colour_indices(
    groups: list[CodebookGroup], db: Session,
) -> dict[str, int]:
    """Build tag_name -> colour slot index for all tags in the given groups."""
    indices: dict[str, int] = {}
    group_ids = [g.id for g in groups]
    if not group_ids:
        return indices

    tag_defs = (
        db.query(TagDefinition)
        .filter(TagDefinition.codebook_group_id.in_(group_ids))
        .order_by(TagDefinition.id)
        .all()
    )

    # Group tag defs by their group, assign index within each group
    group_counters: dict[int, int] = {}
    for td in tag_defs:
        idx = group_counters.get(td.codebook_group_id, 0)
        indices[td.name] = idx
        group_counters[td.codebook_group_id] = idx + 1

    return indices


def _empty_tag_response() -> TagSignalsResponse:
    """Return an empty flat analysis result."""
    return TagSignalsResponse(
        signals=[],
        section_matrix=_EMPTY_MATRIX,
        theme_matrix=_EMPTY_MATRIX,
        total_participants=0,
        columns=[],
        participant_ids=[],
        source_breakdown=_EMPTY_BREAKDOWN,
        trade_off_note=_TRADE_OFF_NOTE,
    )


#: How many cards one LLM call writes findings for. GUESS — no measurement
#: sets this yet. Smaller lands the first headline sooner and loses less to a
#: refusal; larger repeats the prompt preamble less often. Six is chosen so a
#: typical location's worth of cards arrives together.
ELABORATION_CHUNK = 6


async def _elaborate_signals(
    codebooks: list[CodebookSignalsOut],
    db: Session,
    project_id: int,
    chunk_size: int = ELABORATION_CHUNK,
    project_dir: Path | None = None,
) -> AsyncIterator[tuple[str, ElaborationResult]]:
    """Write findings for every framework signal, yielding each as it lands.

    One code path, two consumers: the blocking endpoint drains it, and the
    streaming one forwards it. They must not diverge — the whole reason the
    skeleton shipped motionless for a day is that the pending state existed on
    a path nothing exercised.

    Modifies ``TagSignal`` objects in place — sets ``signal_name``,
    ``pattern``, and ``elaboration`` fields — AND yields ``(signal_key,
    result)`` so a caller that has already sent those cards to the client can
    send the finding after them.

    **It used to be the top ten, pooled project-wide.** A card below that line
    printed its *location* as its headline, which differentiates nothing and is
    the thing the reader is meant to triage on — and the cut was global, so it
    sliced through locations arbitrarily: one card at a location could assert
    something while three beside it just presented quotes, for a reason nobody
    could see and that had nothing to do with that location.

    Lifting it is cheap. It is one batched call cached on a content hash, and
    MEASURED the busiest real project carries 29 cards on 4,791 characters of
    evidence — about 1,200 tokens. ``ELABORATION_BUDGET_CHARS`` is a guard
    against a pathological project, not a display rule; nothing real reaches
    it.

    Custom codebooks are still skipped, which is a separate and unexamined
    decision: a researcher who writes their own codebook gets cards that can
    never carry a finding, at any score.
    """
    import logging

    from bristlenose.config import load_settings
    from bristlenose.server.elaboration import (
        ELABORATION_BUDGET_CHARS,
        compute_signal_key,
        generate_elaborations,
    )

    logger = logging.getLogger(__name__)

    try:
        settings = load_settings()
    except Exception:
        logger.exception("Failed to load settings for elaboration")
        return

    # Custom codebooks are skipped, and the reason is load-bearing rather than
    # an oversight: **a custom tag is a name and nothing else.** The
    # `tag_definitions` table carries `id`, `codebook_group_id` and `name` —
    # there is no definition column, because a researcher types a tag rather
    # than authoring one. Definitions come from the framework YAML, and
    # `get_template("custom")` finds no file.
    #
    # Step 2 of the prompt requires one: "interpret it through its tag's
    # definition... You must reference the tag definition, not just the quote
    # text." With no definition there is nothing to interpret against, so
    # lifting the skip would not produce findings for custom codebooks — it
    # would produce confident sentences with nothing behind them, which is the
    # defect already on the board.
    #
    # Giving custom codebooks a real elaboration therefore needs tags to carry
    # definitions first. That is a codebook-authoring change, not an analysis
    # one. Recorded in docs/design-signal-card.md §7.
    all_framework: list[tuple[TagSignal, str]] = []
    for cb in codebooks:
        if cb.codebook_id == "custom":
            continue
        for sig in cb.signals:
            all_framework.append((sig, cb.codebook_id))

    if not all_framework:
        return

    # Strongest first, so a budget cut (if one is ever reached) takes the
    # cards a researcher would look at last.
    all_framework.sort(key=lambda x: x[0].composite_signal, reverse=True)

    # Every card, up to a payload guard. A count was the wrong shape: quote
    # length varies far more than card count does — MEASURED, one project
    # carries 16.5 KB of evidence on 5 cards while another carries 4.8 KB on
    # 29 — so ten cards can be a bigger ask than thirty.
    top_signals: list[tuple[TagSignal, str]] = []
    budget = ELABORATION_BUDGET_CHARS
    for sig, cb_id in all_framework:
        cost = sum(len(q.text) for q in sig.quotes)
        if top_signals and budget - cost < 0:
            logger.info(
                "elaboration budget reached: %d of %d signals",
                len(top_signals), len(all_framework),
            )
            break
        budget -= cost
        top_signals.append((sig, cb_id))

    # Group by codebook_id, then walk each codebook in CHUNKS.
    #
    # It was one call per codebook. That is the cheapest way to get every
    # finding and the worst way to get the FIRST one: the reader waited on the
    # whole set, behind a skeleton, for the length of a batched serve-time LLM
    # call — `serve_autocode`, the closest measured analogue, runs a median
    # 25.8s and a max of 54.3s. Chunking trades a little prompt overhead for a
    # headline that lands in a fraction of that, and it bounds the blast radius
    # of a refusal to one chunk instead of a codebook.
    #
    # Cards are independent, so this costs nothing in quality: the prompt's
    # only cross-cutting instruction ("across all evidence") is about the
    # quotes WITHIN a card, and the schema is "one elaboration per input
    # signal, in order". Verified before chunking, because if the model needed
    # to see the whole set to differentiate names, this would quietly degrade
    # them.
    by_codebook: dict[str, list[TagSignal]] = {}
    for sig, cb_id in top_signals:
        by_codebook.setdefault(cb_id, []).append(sig)

    for cb_id, sigs in by_codebook.items():
        for i in range(0, len(sigs), chunk_size):
            chunk = sigs[i:i + chunk_size]
            elaborations = await generate_elaborations(
                chunk, cb_id, settings, db, project_id, project_dir,
            )
            for sig in chunk:
                key = compute_signal_key(sig.source_type, sig.location, sig.group_name)
                elab = elaborations.get(key)
                if elab:
                    sig.signal_name = elab.signal_name
                    sig.pattern = elab.pattern
                    sig.elaboration = elab.elaboration
                    sig.evidence_assertions = [
                        SignalEvidenceAssertionOut.model_validate(assertion)
                        for assertion in getattr(elab, "evidence_assertions", [])
                    ]
                    yield key, elab
