"""SQLAlchemy ORM models — full domain schema.

Instance-scoped tables (no project_id): person, codebook_group, tag_definition.
Project-scoped tables: everything else.

See docs/design-serve-milestone-1.md for the domain model rationale.
"""

from __future__ import annotations

from datetime import datetime
from uuid import uuid4

from sqlalchemy import (
    Boolean,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    false,
    func,
)
from sqlalchemy import (
    text as sa_text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from bristlenose.server.db import Base

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

#: Sentinel name for the default "Uncategorised" codebook group.
#: Tags created from the quotes tab land here by default. The group is
#: always visible, non-editable, and non-deletable.
UNCATEGORISED_GROUP_NAME = "Uncategorised"
UNCATEGORISED_GROUP_SUBTITLE = "Tags not yet assigned to any group"

#: Legacy name — used for DB migration from older databases.
_LEGACY_UNGROUPED_NAME = "Ungrouped"

# ---------------------------------------------------------------------------
# Instance-scoped (no project_id) — shared across projects
# ---------------------------------------------------------------------------


class Person(Base):
    """One identity: a participant, or a moderator or observer across sessions.

    A participant's identity is its code (participant numbers are never
    reused). A moderator or observer is one row however many sessions they
    ran, and each session's slot points at it through
    ``session_speakers.person_id`` — route C (``docs/design-people.md`` §H H9,
    migration 013). ``code`` is that identity's label in the project (``m2``),
    recomputed from the map by ``speaker_slots.renumber``; it is not the
    ``m1`` token in a transcript, which is the slot.
    """

    __tablename__ = "persons"

    id: Mapped[int] = mapped_column(primary_key=True)
    full_name: Mapped[str] = mapped_column(String(200), default="")
    short_name: Mapped[str] = mapped_column(String(100), default="")
    role_title: Mapped[str] = mapped_column(String(200), default="")
    persona: Mapped[str] = mapped_column(String(200), default="")
    notes: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(default=func.now())
    #: The identity's label in its project: ``p3``, ``m2``, ``o1``.
    code: Mapped[str | None] = mapped_column(String(20), nullable=True, default=None)
    #: Stable across renumbering and, later, across studies (the bank).
    uuid: Mapped[str] = mapped_column(String(36), default=lambda: str(uuid4()))
    #: What minted it: ``participant``, ``platform-name``, ``heard``,
    #: ``label``, ``inherited`` or ``pick``.
    origin: Mapped[str | None] = mapped_column(String(20), nullable=True, default=None)
    #: The person running Bristlenose. Nothing sets it yet (Phase 2).
    me: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())

    session_speakers: Mapped[list[SessionSpeaker]] = relationship(back_populates="person")


class CodebookGroup(Base):
    """A reusable analytical category — the atom of codebook reuse.

    Instance-scoped: groups live in a shared library. Projects activate
    them via project_codebook_group. colour_set is a string (not an enum)
    so new colour sets don't require schema changes.

    framework_id links to a codebook template ID ("garrett", "norman", "uxr")
    when the group was imported from a pre-built framework. Null for
    researcher-created groups. Framework groups are non-deletable and
    non-editable.
    """

    __tablename__ = "codebook_groups"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    subtitle: Mapped[str] = mapped_column(String(500), default="")
    colour_set: Mapped[str] = mapped_column(String(50), default="ux")
    sort_order: Mapped[int] = mapped_column(default=0)
    framework_id: Mapped[str | None] = mapped_column(String(50), default=None)
    created_at: Mapped[datetime] = mapped_column(default=func.now())

    tag_definitions: Mapped[list[TagDefinition]] = relationship(back_populates="codebook_group")


class TagDefinition(Base):
    """A tag within a codebook group — the researcher's vocabulary."""

    __tablename__ = "tag_definitions"

    id: Mapped[int] = mapped_column(primary_key=True)
    codebook_group_id: Mapped[int] = mapped_column(ForeignKey("codebook_groups.id"))
    name: Mapped[str] = mapped_column(String(200))

    codebook_group: Mapped[CodebookGroup] = relationship(back_populates="tag_definitions")
    prompt: Mapped[TagPrompt | None] = relationship(
        back_populates="tag_definition",
        uselist=False,
        cascade="all, delete-orphan",
    )


class TagPrompt(Base):
    """A learned inclusion/exclusion prompt for a researcher-built tag.

    This is what turns a manual tag (just a name) into a cultivated *code* —
    a framework entry with operational boundaries. The prompt is synthesised
    from the quotes the researcher coded by hand, then refined through
    accept/reject-with-reasons review. It mirrors the discrimination-prompt
    fields (``definition`` / ``apply_when`` / ``not_this``) that pre-built
    YAML frameworks carry, but for the researcher's *own* vocabulary.

    Instance-scoped, like ``TagDefinition`` — a code's boundaries are a
    property of the concept, reusable across projects. One row per tag.

    ``version`` is the sha256[:8] content hash of the prompt text (the same
    derivation the rejection-telemetry methodology mandates), so a decision
    can be tied to the exact prompt wording that produced it.
    """

    __tablename__ = "tag_prompts"

    id: Mapped[int] = mapped_column(primary_key=True)
    tag_definition_id: Mapped[int] = mapped_column(
        ForeignKey("tag_definitions.id"), unique=True, index=True
    )
    summary: Mapped[str] = mapped_column(Text, default="")
    definition: Mapped[str] = mapped_column(Text, default="")
    apply_when: Mapped[str] = mapped_column(Text, default="")  # inclusion criteria
    not_this: Mapped[str] = mapped_column(Text, default="")  # exclusion criteria
    version: Mapped[str] = mapped_column(String(16), default="")
    status: Mapped[str] = mapped_column(String(20), default="draft")  # draft | active
    example_count: Mapped[int] = mapped_column(default=0)
    created_at: Mapped[datetime] = mapped_column(default=func.now())
    updated_at: Mapped[datetime] = mapped_column(default=func.now(), onupdate=func.now())

    tag_definition: Mapped[TagDefinition] = relationship(back_populates="prompt")


class TagPromptDecision(Base):
    """One accept/reject judgement made while cultivating a tag's prompt.

    Records that the researcher reviewed a candidate quote for a tag and
    accepted or rejected it, with a free-text reason. These reasons feed the
    *local* prompt-refinement loop — they are the per-researcher seed of the
    documented ten-year "cultivation ratchet" (``docs/methodology/
    tag-rejections-are-great.md``).

    Local-only by design: the free-text ``reason`` and the quote it refers to
    never leave the device. The rejection-telemetry methodology only ever
    permits opt-in *aggregate rates* off-device — never reasons, never quote
    content. Project-scoped via ``quote_id``.
    """

    __tablename__ = "tag_prompt_decisions"

    id: Mapped[int] = mapped_column(primary_key=True)
    tag_definition_id: Mapped[int] = mapped_column(
        ForeignKey("tag_definitions.id"), index=True
    )
    quote_id: Mapped[int] = mapped_column(ForeignKey("quotes.id"), index=True)
    decision: Mapped[str] = mapped_column(String(10))  # accept | reject
    reason: Mapped[str] = mapped_column(Text, default="")
    prompt_version: Mapped[str] = mapped_column(String(16), default="")
    created_at: Mapped[datetime] = mapped_column(default=func.now())


# ---------------------------------------------------------------------------
# Project-scoped
# ---------------------------------------------------------------------------


class Project(Base):
    """A research project (one study, one set of interviews)."""

    __tablename__ = "projects"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    slug: Mapped[str] = mapped_column(String(100), default="")
    input_dir: Mapped[str] = mapped_column(String(500))
    output_dir: Mapped[str] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(default=func.now())
    imported_at: Mapped[datetime | None] = mapped_column(default=None)
    # The Anonymise switch for the MCP agent surface — per-surface sticky,
    # same concept as the export/clips/Miro toggles. False (default) = the
    # researcher's names accompany speaker codes in get_project_overview;
    # True = codes only. Read at tool-call time, so flipping it takes
    # effect on the agent's next call without a serve restart.
    mcp_anonymise: Mapped[bool] = mapped_column(default=False)
    # Did the run that produced this output redact PII? Recorded at import from
    # the presence of `transcripts-cooked/`, which is trustworthy since 13 Sep
    # 2026: a run that does NOT redact clears that directory, so it can no
    # longer outlive the setting (`pipeline._discard_stale_redaction`).
    #
    # Stored rather than probed per request so there is ONE reader of that
    # signal at import time instead of a fourth one on every /info call — and
    # so the value survives into the offline export, which has no filesystem.
    #
    # NOT the same thing as `mcp_anonymise` or the export Anonymise checkbox.
    # Those strip participant *display names* at read/export time, by choice,
    # now. This records that personal detail was removed from the transcript
    # *text* before analysis, by a pipeline run, and cannot be changed here.
    pii_redacted: Mapped[bool] = mapped_column(default=False)
    # The study this row is: the id the output folder's marker carries
    # (``bristlenose/study_marker.py``). Written at every import of the study's
    # own database; the marker wins when they disagree. ``None`` on a row that
    # predates it, or in a database that is not a study's own (tests, a future
    # instance database).
    study_id: Mapped[str | None] = mapped_column(String(36), default=None)
    # The analysis this database holds: a hex uuid the importer mints once, when it
    # first imports into a database that has none (docs/design-notebook.md §6.3). A
    # Re-analyse starts a new database, so it gets a new one. A reference minted
    # against another analysis (a notebook block, a reference on the pasteboard)
    # carries a different value, and is refused rather than resolved to whatever
    # quote now shares its id. Not a secret and not shown.
    analysis_gen: Mapped[str | None] = mapped_column(String(32), default=None)

    sessions: Mapped[list[Session]] = relationship(back_populates="project")
    quotes: Mapped[list[Quote]] = relationship(back_populates="project")
    screen_clusters: Mapped[list[ScreenCluster]] = relationship(back_populates="project")
    theme_groups: Mapped[list[ThemeGroup]] = relationship(back_populates="project")


class ProjectCodebookGroup(Base):
    """Which codebook groups are active in this project."""

    __tablename__ = "project_codebook_groups"

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"))
    codebook_group_id: Mapped[int] = mapped_column(ForeignKey("codebook_groups.id"))
    sort_order: Mapped[int] = mapped_column(default=0)


# ---------------------------------------------------------------------------
# The raw material
# ---------------------------------------------------------------------------


class Session(Base):
    """One research session — one or more participants, one or more files."""

    __tablename__ = "sessions"

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"))
    session_id: Mapped[str] = mapped_column(String(50))  # "s1", "s2", ...
    session_number: Mapped[int] = mapped_column()
    session_date: Mapped[datetime | None] = mapped_column(default=None)
    duration_seconds: Mapped[float] = mapped_column(Float, default=0.0)
    has_media: Mapped[bool] = mapped_column(default=False)
    has_video: Mapped[bool] = mapped_column(default=False)
    thumbnail_path: Mapped[str | None] = mapped_column(String(500), default=None)
    #: The spoken language (ISO 639-1, e.g. ``"en"``), read from the
    #: transcript header at import: detected by Whisper, or set with
    #: ``--whisper-language``. ``None`` when nothing knew it: a platform or
    #: docx transcript, or a project transcribed before 0.31.0.
    #: Tags the exported clips' subtitle track, which is what lets a player's
    #: "subtitles in my language" setting find it.
    language: Mapped[str | None] = mapped_column(String(20), default=None)
    # Set once, when the session is first imported; never updated.  Drives the
    # "New" flag (Phase 3 — a section/theme is New when its quotes come from a
    # just-added interview).  The max across sessions is the latest import
    # generation; a later value than the rest means "added since".
    first_imported_at: Mapped[datetime | None] = mapped_column(default=None)

    project: Mapped[Project] = relationship(back_populates="sessions")
    source_files: Mapped[list[SourceFile]] = relationship(back_populates="session")
    session_speakers: Mapped[list[SessionSpeaker]] = relationship(back_populates="session")
    transcript_segments: Mapped[list[TranscriptSegment]] = relationship(
        back_populates="session"
    )
    topic_boundaries: Mapped[list[TopicBoundary]] = relationship(back_populates="session")

    __table_args__ = (
        UniqueConstraint("project_id", "session_id", name="uq_session_project_sid"),
    )


class SourceFile(Base):
    """A source recording or transcript file linked to a session.

    verified_at tracks when we last confirmed the file exists on disk.
    Enables stale-path detection and relinking when files move.
    """

    __tablename__ = "source_files"

    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("sessions.id"))
    file_type: Mapped[str] = mapped_column(String(50))  # audio, video, subtitle_srt, ...
    path: Mapped[str] = mapped_column(String(1000))
    size_bytes: Mapped[int] = mapped_column(default=0)
    duration_seconds: Mapped[float | None] = mapped_column(Float, default=None)
    created_at: Mapped[datetime | None] = mapped_column(default=None)
    verified_at: Mapped[datetime | None] = mapped_column(default=None)

    session: Mapped[Session] = relationship(back_populates="source_files")


class SessionSpeaker(Base):
    """The join between person and session — 'this person in this session'.

    Carries speaker code, role, and per-session stats. This is what makes
    cross-session moderator linking possible: session_speaker rows for the
    same person across sessions point to the same person_id.
    """

    __tablename__ = "session_speakers"

    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("sessions.id"))
    #: The slot's identity; ``None`` is a moderator or observer nothing has
    #: identified, rendered ``m?`` / ``o?``.
    person_id: Mapped[int | None] = mapped_column(ForeignKey("persons.id"), nullable=True)
    speaker_code: Mapped[str] = mapped_column(String(20))  # "p1", "m1", "o1"
    speaker_role: Mapped[str] = mapped_column(String(50))  # researcher, participant, observer
    words_spoken: Mapped[int] = mapped_column(default=0)
    pct_words: Mapped[float] = mapped_column(Float, default=0.0)
    pct_time_speaking: Mapped[float] = mapped_column(Float, default=0.0)
    source_file: Mapped[str] = mapped_column(String(500), default="")
    #: The slot state (``design-people.md`` §C5): ``None`` with no person,
    #: ``proposed`` when the pipeline's evidence named it, ``confirmed`` when a
    #: person said so. A re-run never touches a confirmed slot. Replaced
    #: migration 012's ``name_confirmed`` (013).
    state: Mapped[str | None] = mapped_column(String(20), nullable=True, default=None)
    #: Why the slot points where it does: ``platform-name``, ``heard``,
    #: ``label``, ``inherited``, ``participant`` or ``pick``.
    evidence: Mapped[str | None] = mapped_column(String(20), nullable=True, default=None)
    #: The participant this slot held before a person recoded its participant
    #: tag as a moderator or observer (``design-people.md`` §J7 R2), so the
    #: undo points back at them. ``None`` otherwise. Not a foreign key, so the
    #: ``person`` relationship stays unambiguous (014).
    participant_person_id: Mapped[int | None] = mapped_column(nullable=True, default=None)

    session: Mapped[Session] = relationship(back_populates="session_speakers")
    person: Mapped[Person | None] = relationship(back_populates="session_speakers")

    @property
    def name_confirmed(self) -> bool:
        """The API's name for a confirmed slot, kept until the picker reads
        ``state``."""
        return self.state == "confirmed"

    __table_args__ = (
        UniqueConstraint("session_id", "speaker_code", name="uq_speaker_session_code"),
    )


class TranscriptSegment(Base):
    """A contiguous segment of speech from one speaker."""

    __tablename__ = "transcript_segments"

    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("sessions.id"), index=True)
    speaker_code: Mapped[str] = mapped_column(String(20))
    start_time: Mapped[float] = mapped_column(Float)
    end_time: Mapped[float] = mapped_column(Float)
    text: Mapped[str] = mapped_column(Text)
    source: Mapped[str] = mapped_column(String(50), default="")  # whisper, srt, vtt, docx
    segment_index: Mapped[int] = mapped_column(Integer, default=-1)
    words_json: Mapped[str | None] = mapped_column(Text, nullable=True, default=None)
    #: The slot this paragraph was credited to before the researcher moved it
    #: to another speaker (§K, the picker's Paragraph scope). Set by the
    #: layout edit's replay; a quote from these words leaves the evidence.
    moved_from: Mapped[str | None] = mapped_column(String(20), nullable=True, default=None)
    #: Someone spoke here and nothing usable was heard (``models.TranscriptSegment
    #: .inaudible``): ``text`` is empty, and the SPA draws a gap, never words.
    inaudible: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())

    session: Mapped[Session] = relationship(back_populates="transcript_segments")


# ---------------------------------------------------------------------------
# The AI's analysis
# ---------------------------------------------------------------------------


class TranscriptLayoutEdit(Base):
    """A researcher's split or join of a session's transcript paragraphs
    (design-transcript-editing.md §"Split and join, stage 1").

    The importer rebuilds a session's paragraphs from the pipeline's
    transcript on every import, then replays these in order, so a split
    outlives a re-run. ``position`` is the paragraph's place in the session's
    ordered list when the edit was made, which a replay reproduces; ``verify``
    is the text the edit was made against, so a transcript that changed under
    it (a re-analysis) skips the edit instead of splitting the wrong words.
    Text and timing only: quotes are not split (stage 1).
    """

    __tablename__ = "transcript_layout_edits"

    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("sessions.id"), index=True)
    kind: Mapped[str] = mapped_column(String(10))  # "split" | "join" | "speaker"
    #: The paragraph's place in the session's ordered list: the one split, or
    #: for a join the second paragraph, joined onto the one before it.
    position: Mapped[int] = mapped_column(Integer)
    #: A split's place: how many words stay in the first paragraph.
    token: Mapped[int] = mapped_column(Integer, default=0)
    #: The words the edit was made against — a split's first words after the
    #: cut, a join's first words of the second paragraph.
    verify: Mapped[str] = mapped_column(Text, default="")
    #: A "speaker" edit's target: the slot the paragraph is moved to (§K).
    speaker_code: Mapped[str] = mapped_column(String(20), default="")
    created_at: Mapped[datetime] = mapped_column(default=func.now())


class Quote(Base):
    """A single verbatim quote extracted from participant speech.

    last_imported_at tracks when this quote was last seen in pipeline
    output.  On re-import, quotes not touched (last_imported_at < now)
    are deleted along with their researcher state — they belong to
    sessions that were removed between pipeline runs.
    """

    __tablename__ = "quotes"

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"), index=True)
    session_id: Mapped[str] = mapped_column(String(50))  # "s1" — matches Session.session_id
    participant_id: Mapped[str] = mapped_column(String(50))
    start_timecode: Mapped[float] = mapped_column(Float)
    end_timecode: Mapped[float] = mapped_column(Float)
    text: Mapped[str] = mapped_column(Text)
    verbatim_excerpt: Mapped[str] = mapped_column(Text, default="")
    topic_label: Mapped[str] = mapped_column(String(200), default="")
    quote_type: Mapped[str] = mapped_column(String(50))  # screen_specific, general_context
    researcher_context: Mapped[str | None] = mapped_column(Text, default=None)
    sentiment: Mapped[str | None] = mapped_column(String(50), default=None)
    intensity: Mapped[int] = mapped_column(Integer, default=1)
    segment_index: Mapped[int] = mapped_column(Integer, default=-1)
    # The row's slot among this speaker's quotes that start in the same whole second:
    # stage 9 cuts two quotes from one paragraph with one start, and the start alone
    # named only one of them (R86). Minted once by the importer's pre-pass
    # (``_assign_ordinals``: a quote keeps the ordinal of the row it matches, a new one
    # takes the lowest free; ranked by (start, end, words) only where no row exists yet)
    # and never re-ranked. 0 for the first, so every id and key made before the column
    # reads unchanged. Internal: the UI never shows it.
    ordinal: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    last_imported_at: Mapped[datetime | None] = mapped_column(default=None)

    # --- Curation persistence (Freeze) ----------------------------------
    # Minted on first human touch (star/edit/human-tag) and never re-derived.
    # durable_id: project-scoped stable identity that outlives label/text drift.
    # frozen_form: verbatim display text captured at pin time — the researcher's
    #   words, protected from silent pipeline drift on re-import.  A
    #   re-identification key: excluded from the export/anonymisation boundary,
    #   like pii_summary.  Both are None until the quote is first pinned.
    # is_pinned is NOT stored — it is derived at query time from the presence of
    #   researcher state (see importer._pinned_quote_ids).
    durable_id: Mapped[str | None] = mapped_column(String(32), default=None)
    frozen_form: Mapped[str | None] = mapped_column(Text, default=None)

    project: Mapped[Project] = relationship(back_populates="quotes")

    __table_args__ = (
        # The stable key, unique: two rows with one start used to be one row.
        Index(
            "uq_quote_stable_key",
            "project_id",
            "session_id",
            "participant_id",
            "start_timecode",
            "ordinal",
            unique=True,
        ),
    )


class ScreenCluster(Base):
    """A product-anchored grouping of screen-specific quotes.

    created_by tracks whether this cluster was created by the pipeline
    or the researcher. Pipeline-created clusters are upserted on re-import;
    researcher-created clusters are never touched by import.
    """

    __tablename__ = "screen_clusters"

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"))
    screen_label: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    display_order: Mapped[int] = mapped_column(default=0)
    created_by: Mapped[str] = mapped_column(String(20), default="pipeline")
    last_imported_at: Mapped[datetime | None] = mapped_column(default=None)

    project: Mapped[Project] = relationship(back_populates="screen_clusters")

    # NB: no unique constraint on screen_label.  Section identity is membership
    # (which quotes it holds), not the label — the importer upserts by
    # quote-overlap (see importer._match_by_membership) and the label is free to
    # drift or collide across re-imports.  A label-unique constraint would crash
    # the upsert when a new section reuses a retiring section's label.


class ThemeGroup(Base):
    """An emergent cross-cutting grouping of general-context quotes.

    created_by tracks whether this theme was created by the pipeline
    or the researcher. Pipeline-created themes are upserted on re-import;
    researcher-created themes are never touched by import.
    """

    __tablename__ = "theme_groups"

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"))
    theme_label: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    created_by: Mapped[str] = mapped_column(String(20), default="pipeline")
    last_imported_at: Mapped[datetime | None] = mapped_column(default=None)

    project: Mapped[Project] = relationship(back_populates="theme_groups")

    # NB: no unique constraint on theme_label — see ScreenCluster above. Theme
    # identity is membership, not the label; the importer upserts by overlap.


class ClusterQuote(Base):
    """Join: which quotes belong to which screen cluster.

    assigned_by tracks whether the pipeline or the researcher made this
    assignment. On re-import, pipeline replaces its own assignments but
    never touches researcher assignments.

    Quotes with no ClusterQuote or ThemeQuote row are in the unsorted pool.
    """

    __tablename__ = "cluster_quotes"

    id: Mapped[int] = mapped_column(primary_key=True)
    cluster_id: Mapped[int] = mapped_column(ForeignKey("screen_clusters.id"))
    quote_id: Mapped[int] = mapped_column(ForeignKey("quotes.id"))
    assigned_by: Mapped[str] = mapped_column(String(20), default="pipeline")
    assigned_at: Mapped[datetime] = mapped_column(default=func.now())

    __table_args__ = (
        UniqueConstraint("cluster_id", "quote_id", name="uq_cluster_quote"),
    )


class ThemeQuote(Base):
    """Join: which quotes belong to which theme group.

    assigned_by tracks whether the pipeline or the researcher made this
    assignment. On re-import, pipeline replaces its own assignments but
    never touches researcher assignments.
    """

    __tablename__ = "theme_quotes"

    id: Mapped[int] = mapped_column(primary_key=True)
    theme_id: Mapped[int] = mapped_column(ForeignKey("theme_groups.id"))
    quote_id: Mapped[int] = mapped_column(ForeignKey("quotes.id"))
    assigned_by: Mapped[str] = mapped_column(String(20), default="pipeline")
    assigned_at: Mapped[datetime] = mapped_column(default=func.now())

    __table_args__ = (
        UniqueConstraint("theme_id", "quote_id", name="uq_theme_quote"),
    )


class TopicBoundary(Base):
    """A point in the transcript where the topic changes."""

    __tablename__ = "topic_boundaries"

    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("sessions.id"), index=True)
    timecode_seconds: Mapped[float] = mapped_column(Float)
    topic_label: Mapped[str] = mapped_column(String(200))
    transition_type: Mapped[str] = mapped_column(String(50))
    confidence: Mapped[float] = mapped_column(Float, default=0.0)

    session: Mapped[Session] = relationship(back_populates="topic_boundaries")


# ---------------------------------------------------------------------------
# The researcher's analysis
# ---------------------------------------------------------------------------


class QuoteTag(Base):
    """Join: researcher-applied tag on a quote."""

    __tablename__ = "quote_tags"

    id: Mapped[int] = mapped_column(primary_key=True)
    quote_id: Mapped[int] = mapped_column(ForeignKey("quotes.id"), index=True)
    tag_definition_id: Mapped[int] = mapped_column(ForeignKey("tag_definitions.id"))
    source: Mapped[str] = mapped_column(String(20), default="human")
    created_at: Mapped[datetime] = mapped_column(default=func.now())

    __table_args__ = (
        UniqueConstraint("quote_id", "tag_definition_id", name="uq_quote_tag"),
    )


class QuoteState(Base):
    """Researcher state on a quote: hidden, starred.

    One row per quote. Nullable timestamps — null means not hidden/starred.
    """

    __tablename__ = "quote_states"

    id: Mapped[int] = mapped_column(primary_key=True)
    quote_id: Mapped[int] = mapped_column(ForeignKey("quotes.id"), unique=True)
    is_hidden: Mapped[bool] = mapped_column(default=False)
    hidden_at: Mapped[datetime | None] = mapped_column(default=None)
    is_starred: Mapped[bool] = mapped_column(default=False)
    starred_at: Mapped[datetime | None] = mapped_column(default=None)


class QuoteEdit(Base):
    """Researcher-corrected transcription text for a quote."""

    __tablename__ = "quote_edits"

    id: Mapped[int] = mapped_column(primary_key=True)
    quote_id: Mapped[int] = mapped_column(ForeignKey("quotes.id"), index=True)
    edited_text: Mapped[str] = mapped_column(Text)
    edited_at: Mapped[datetime] = mapped_column(default=func.now())


class QuoteBreak(Base):
    """A researcher's own paragraph breaks in a quote (migration 026).

    Presentation, not wording: stored apart from the words, never as a newline
    in ``Quote.text`` or a ``QuoteEdit`` (owner, 3 Nov 2026;
    docs/design-quote-anchor.md §3.4). ``breaks`` is JSON
    ``[[after_word_index, level], ...]`` counted in the quote's resolved wording
    (the researcher's edit if there is one, else the pipeline's), and ``verify``
    is that wording's hash: when the wording changes, the row is not shown.
    Not curation, so it does not pin the quote; it goes with its quote.
    """

    __tablename__ = "quote_breaks"

    id: Mapped[int] = mapped_column(primary_key=True)
    quote_id: Mapped[int] = mapped_column(ForeignKey("quotes.id"), unique=True)
    breaks: Mapped[str] = mapped_column(Text)
    source: Mapped[str] = mapped_column(String(16), default="researcher")
    verify: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(default=func.now())


class HeadingEdit(Base):
    """Researcher-renamed section or theme title/description.

    heading_key is keyed on the durable cluster/theme id, NOT the label slug, so
    a rename survives pipeline label drift (Phase 2 — section identity):
    "section-cluster-{cluster_id}:title", "section-cluster-{id}:desc",
    "theme-group-{theme_id}:title", "theme-group-{id}:desc".  (Pre-Phase-2 rows
    used the label slug — "section-{slug}:title"; migration 004 re-keys the
    reconstructable ones.  The distinct "-cluster-"/"-group-" infixes keep the
    new id keys unambiguous against the old slug keys.)
    """

    __tablename__ = "heading_edits"

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"))
    heading_key: Mapped[str] = mapped_column(String(500))
    edited_text: Mapped[str] = mapped_column(Text)
    edited_at: Mapped[datetime] = mapped_column(default=func.now())

    __table_args__ = (
        UniqueConstraint("project_id", "heading_key", name="uq_heading_edit"),
    )


class DeletedBadge(Base):
    """Researcher removed an AI-assigned sentiment badge from a quote."""

    __tablename__ = "deleted_badges"

    id: Mapped[int] = mapped_column(primary_key=True)
    quote_id: Mapped[int] = mapped_column(ForeignKey("quotes.id"), index=True)
    sentiment: Mapped[str] = mapped_column(String(50))
    deleted_at: Mapped[datetime] = mapped_column(default=func.now())

    __table_args__ = (
        UniqueConstraint("quote_id", "sentiment", name="uq_deleted_badge"),
    )


class DismissedSignal(Base):
    """Researcher dismissed a signal ('I've seen this, it's not interesting').

    signal_key identifies the signal (e.g. "section:Dashboard|frustration").
    Signals are recomputed, not stored — this table just tracks dismissals.
    """

    __tablename__ = "dismissed_signals"

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"))
    signal_key: Mapped[str] = mapped_column(String(500))
    dismissed_at: Mapped[datetime] = mapped_column(default=func.now())

    __table_args__ = (
        UniqueConstraint("project_id", "signal_key", name="uq_dismissed_signal"),
    )


class HiddenTagGroup(Base):
    """Researcher hid a codebook group's badges from quote cards (eye toggle).

    group_name is the CodebookGroup.name string (e.g. "Behaviour", "Trust").
    When present, badges for tags in this group are suppressed on quote cards.
    """

    __tablename__ = "hidden_tag_groups"

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"))
    group_name: Mapped[str] = mapped_column(String(200))
    hidden_at: Mapped[datetime] = mapped_column(default=func.now())

    __table_args__ = (
        UniqueConstraint("project_id", "group_name", name="uq_hidden_tag_group"),
    )


class ScreenArrangement(Base):
    """The researcher's arrangement of one version of a screen on the Screens lens board.

    A version is the screen's key and the participant's session (``screen_key``, ``session_id``),
    never the still's moment, which a re-read may pick differently. ``cards`` is JSON, the whole
    arrangement of that version as one value: ``{quote dom id: intent}``, where an intent is
    ``{"kind": "edge", "edge": L|R|T|B, "along", "out", "z"}`` or ``{"kind": "over", "x", "y", "z"}``
    (frontend/src/islands/screens/layout.ts). A row exists only while the version is custom; Tidy
    deletes it. Read and written whole, one version per write, so a write can never touch another
    version's arrangement.

    ``screen_key`` is derived from what was on a participant's screen (a page's path), so the rows
    go when the researcher turns reading shared screens off, with the rest of screen text
    (docs/design-screens.md §4.8). Never in an export: the Screens lens is server-only.
    """

    __tablename__ = "screen_arrangements"

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"))
    screen_key: Mapped[str] = mapped_column(Text)
    session_id: Mapped[str] = mapped_column(String(64))
    cards: Mapped[str] = mapped_column(Text, default="{}")
    updated_at: Mapped[datetime] = mapped_column(default=func.now(), onupdate=func.now())

    __table_args__ = (
        UniqueConstraint("project_id", "screen_key", "session_id", name="uq_screen_arrangement"),
    )


class ProjectFrameworkState(Base):
    """Per-project enable/disable state for an applied codebook framework.

    ``framework_id`` is the template id ("garrett", "norman", "uxr", …). A row
    exists only when the researcher has an explicit opinion; **absence means
    enabled** (the default for a freshly-added framework).

    Disable is **functional** — "off means off" (design-codebook-state-model.md §8).
    A disabled framework folds its codebook-lens section, hides its badges
    report-wide, drops out of the tags sidebar + autocomplete, AND stops
    maintaining new sessions (the re-apply gate reads ``enabled``). Its results are
    always kept; re-enabling fires a one-shot catch-up delta over the sessions added
    while it was off. "Stop tracking entirely" is **Remove** (drops the link).
    Distinct from ``hidden_tag_groups`` (per-group eye toggle): hide is a tactical,
    still-reachable declutter (badges hidden, but tags keep autocompleting +
    auto-unhide); disable takes the codebook off the board. Render treats a group's
    badges as hidden if the group is eye-toggled **or** its framework is disabled.
    """

    __tablename__ = "project_framework_states"

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"))
    framework_id: Mapped[str] = mapped_column(String(50))
    enabled: Mapped[bool] = mapped_column(default=True)
    updated_at: Mapped[datetime] = mapped_column(default=func.now())

    __table_args__ = (
        UniqueConstraint(
            "project_id", "framework_id", name="uq_project_framework_state"
        ),
    )


class TagOverviewState(Base):
    """The tag sidebar's AutoCode overview, remembered per study (landing plan D12).

    One row per project, made on the first write; absence means closed, merged, and
    not yet opened by itself. ``auto_opened`` records that the overview has opened by
    itself once, after a first run, so it never does again: from then on ``open`` and
    ``split`` are the researcher's.
    """

    __tablename__ = "tag_overview_states"

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"), unique=True)
    open: Mapped[bool] = mapped_column(default=False)
    split: Mapped[bool] = mapped_column(default=False)
    auto_opened: Mapped[bool] = mapped_column(default=False)
    updated_at: Mapped[datetime] = mapped_column(default=func.now())


class Notebook(Base):
    """The project's notebook: the researcher's page (docs/design-notebook.md §4).

    ``doc`` is the editor's document as JSON, validated against
    ``bristlenose/data/notebook-schema.json`` on every write. It holds the
    researcher's prose and, for each piece of evidence, a node carrying only a
    block id: the evidence itself lives in :class:`NotebookBlock`, so a consent
    withdrawal deletes rows rather than editing the researcher's writing for
    anything but those ids.

    ``revision`` is bumped by every accepted write; a write names the revision it
    was based on and is refused when another write landed first. ``lineage`` is
    minted with the notebook: an editor holding a lineage that no longer exists
    (a Re-analyse discarded the notebook) is told so rather than writing its old
    document into the fresh study. One editor at a time holds the lease.
    """

    __tablename__ = "notebooks"

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"), unique=True)
    doc: Mapped[str] = mapped_column(Text, default="")
    schema_version: Mapped[int] = mapped_column(Integer, default=1)
    revision: Mapped[int] = mapped_column(Integer, default=0)
    lineage: Mapped[str] = mapped_column(String(32))
    lease_holder: Mapped[str | None] = mapped_column(String(64), default=None)
    lease_expires: Mapped[datetime | None] = mapped_column(default=None)
    # Evidence blocks removed with a session (consent withdrawal) since the
    # researcher last dismissed the notice. A count, never which or whose.
    removed_notice: Mapped[int] = mapped_column(Integer, default=0)
    updated_at: Mapped[datetime] = mapped_column(default=func.now())


class NotebookBlock(Base):
    """One piece of evidence in a notebook: its reference, and the researcher's
    title and note about it (docs/design-notebook.md §4.2).

    Created only by the server (``POST /notebook/blocks``), which mints
    ``block_id``. ``attached`` says whether the document currently holds it; a
    detached row is kept for undo and swept by age. An attached quote row pins
    its quote (the fifth arm of ``importer._pinned_quote_ids``), and a quote is
    attached at most once per notebook (the partial unique index).

    Stores no participant text: a block's words are drawn live from its quote,
    or, for a signal card (``kind="signal"``, ``quote_id`` NULL, ``ref`` naming
    its codebook and card key), from the Signals lens's stored report. When the
    quote is deleted (its session withdrawn), the importer deletes the row and
    removes its node from the document.
    """

    __tablename__ = "notebook_blocks"

    id: Mapped[int] = mapped_column(primary_key=True)
    notebook_id: Mapped[int] = mapped_column(ForeignKey("notebooks.id"), index=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"), index=True)
    block_id: Mapped[str] = mapped_column(String(36))
    kind: Mapped[str] = mapped_column(String(20))
    ref: Mapped[str] = mapped_column(Text)
    quote_id: Mapped[int | None] = mapped_column(
        ForeignKey("quotes.id", ondelete="SET NULL"), default=None, index=True
    )
    analysis_gen: Mapped[str | None] = mapped_column(String(32), default=None)
    title: Mapped[str | None] = mapped_column(Text, default=None)
    note: Mapped[str | None] = mapped_column(Text, default=None)
    clip_open: Mapped[bool] = mapped_column(Boolean, default=False)
    #: A signal block's own version of its card (migration 031): JSON with the
    #: researcher's ``finding``, ``claim`` and ``bullets`` (by assertion id), and
    #: the pieces it ``hidden``. NULL is "as generated". This notebook's only,
    #: never written back to the Signals lens (notebook.normalise_card).
    card: Mapped[str | None] = mapped_column(Text, default=None)
    attached: Mapped[bool] = mapped_column(Boolean, default=False)
    detached_at: Mapped[datetime | None] = mapped_column(default=None)
    created_at: Mapped[datetime] = mapped_column(default=func.now())

    __table_args__ = (
        UniqueConstraint("notebook_id", "block_id", name="uq_notebook_block_id"),
        Index(
            "uq_notebook_attached_quote",
            "notebook_id",
            "quote_id",
            unique=True,
            sqlite_where=sa_text("attached = 1 AND quote_id IS NOT NULL"),
        ),
    )


class ElaborationCache(Base):
    """Cached LLM-generated signal elaboration.

    Keyed by (project_id, signal_key) where signal_key encodes
    source_type, location, and group_name.  content_hash is a SHA-256
    of the signal's quote texts, tags and stable provenance references — when
    the underlying evidence or its identity changes, a new elaboration is
    generated.
    """

    __tablename__ = "elaboration_caches"

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(Integer, index=True)
    signal_key: Mapped[str] = mapped_column(String(500))
    content_hash: Mapped[str] = mapped_column(String(64))
    signal_name: Mapped[str] = mapped_column(String(200))
    pattern: Mapped[str] = mapped_column(String(20))
    elaboration: Mapped[str] = mapped_column(Text)
    #: JSON array of validated, attributed evidence assertions. ``[]`` keeps
    #: cache rows written before the narrative-evidence contract readable.
    evidence_assertions: Mapped[str] = mapped_column(Text, default="[]")
    created_at: Mapped[datetime] = mapped_column(default=func.now())

    __table_args__ = (
        UniqueConstraint(
            "project_id", "signal_key", name="uq_elaboration_project_signal"
        ),
    )


class SignalSnapshot(Base):
    """One completed, coherent Signals-lens read model.

    Signal computation used to be a request-time calculation followed by an
    LLM stream, so a title and claim could vanish when a researcher returned
    without the provider configured.  A snapshot is deliberately whole-payload
    JSON: cards, metrics, selected evidence and generated prose remain one
    atomic reader artifact.  It is written after a codebook/new-interview LLM
    run, or a one-time reader-contract upgrade; hand curation leaves the
    latest row frozen in v1.
    """

    __tablename__ = "signal_snapshots"

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"), index=True)
    #: The lifecycle that produced it, e.g. ``codebook_apply``,
    #: ``new_interviews`` or a one-off startup repair/contract upgrade.
    source: Mapped[str] = mapped_column(String(50))
    #: Version of the snapshot payload contract, not the project schema.
    payload_version: Mapped[int] = mapped_column(default=1)
    #: JSON-encoded complete signals response. Text keeps SQLite and export simple.
    payload: Mapped[str] = mapped_column(Text)
    computed_at: Mapped[datetime] = mapped_column(default=func.now(), index=True)


class ImportConflict(Base):
    """Pipeline wanted to change something the researcher touched.

    Written during import when a conflict is detected. The researcher
    reviews and resolves conflicts after re-import.
    """

    __tablename__ = "import_conflicts"

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"))
    import_run_at: Mapped[datetime] = mapped_column(default=func.now())
    entity_type: Mapped[str] = mapped_column(String(50))  # quote, cluster, theme, ...
    entity_id: Mapped[int] = mapped_column()
    conflict_type: Mapped[str] = mapped_column(String(100))
    description: Mapped[str] = mapped_column(Text, default="")
    resolved: Mapped[bool] = mapped_column(default=False)
    resolved_at: Mapped[datetime | None] = mapped_column(default=None)


# ---------------------------------------------------------------------------
# AutoCode — LLM-assisted codebook tag application
# ---------------------------------------------------------------------------


class AutoCodeJob(Base):
    """An AutoCode run — one framework applied to one project's quotes.

    The unique constraint on (project_id, framework_id) enforces "no re-run"
    at the database level. One AutoCode pass per framework per project.
    """

    __tablename__ = "autocode_jobs"

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"), index=True)
    framework_id: Mapped[str] = mapped_column(String(50))  # "garrett", "norman", "uxr"
    status: Mapped[str] = mapped_column(String(20))  # pending, running, completed, failed, cancelled
    total_quotes: Mapped[int] = mapped_column(default=0)
    processed_quotes: Mapped[int] = mapped_column(default=0)
    proposed_count: Mapped[int] = mapped_column(default=0)
    # The last on-enable catch-up's own counts: the quotes it sent and the ones
    # whose batch answered. The catch-up chip reads these, never the cumulative
    # pair above, which keeps any earlier shortfall for good (migration 020).
    catch_up_total: Mapped[int] = mapped_column(default=0)
    catch_up_processed: Mapped[int] = mapped_column(default=0)
    error_message: Mapped[str] = mapped_column(Text, default="")
    # Why it died, as an ``LLMFailureKind`` value. ``error_message`` is the raw
    # exception text and is written for a log; this is what a surface reads to
    # decide whether to say "out of credit" or "rate limited" — two answers a
    # stringified exception cannot distinguish. "" = not classified.
    failure_kind: Mapped[str] = mapped_column(String(30), default="")
    llm_provider: Mapped[str] = mapped_column(String(50), default="")
    llm_model: Mapped[str] = mapped_column(String(100), default="")
    # Apply parameters — captured so a later re-apply to newly-added quotes can
    # reuse the same cutoff + prompt. Thresholds are set when the researcher
    # applies (accept-all/deny-all from the threshold review); prompt_version is
    # stamped when the job runs. See the codebook re-apply plan.
    applied_lower_threshold: Mapped[float | None] = mapped_column(default=None)
    applied_upper_threshold: Mapped[float | None] = mapped_column(default=None)
    # A first apply's live accept line (migration 028, docs/design-autocode-landing-plan.md
    # D6): the highest line its batches have accepted at so far. It never falls during a
    # run, and a resumed run continues from it. NULL before the first batch is saved, and
    # never read once the run has stored lines (``applied_*_threshold``).
    live_accept_line: Mapped[float | None] = mapped_column(default=None)
    prompt_version: Mapped[str] = mapped_column(String(20), default="")
    input_tokens: Mapped[int] = mapped_column(default=0)
    output_tokens: Mapped[int] = mapped_column(default=0)
    started_at: Mapped[datetime] = mapped_column(default=func.now())
    completed_at: Mapped[datetime | None] = mapped_column(default=None)

    proposed_tags: Mapped[list[ProposedTag]] = relationship(back_populates="job")

    __table_args__ = (
        UniqueConstraint(
            "project_id", "framework_id", name="uq_autocode_project_framework"
        ),
    )


class ProposedTag(Base):
    """An LLM-proposed tag assignment, pending researcher review.

    Every quote gets a ProposedTag row — including low-confidence
    assignments. The API filters by min_confidence to control what
    the researcher sees. Denied rows stay for telemetry (analysing
    which tags the LLM consistently gets wrong).
    """

    __tablename__ = "proposed_tags"

    id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("autocode_jobs.id"), index=True)
    quote_id: Mapped[int] = mapped_column(ForeignKey("quotes.id"), index=True)
    tag_definition_id: Mapped[int] = mapped_column(ForeignKey("tag_definitions.id"))
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    rationale: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(20), default="pending")  # pending, accepted, denied
    reviewed_at: Mapped[datetime | None] = mapped_column(default=None)
    # How the decision in ``status`` was made (migration 027, 23 Nov 2026): "threshold"
    # (a cut-off: accept-all, deny-all, the house default's cut, a catch-up's bands),
    # "researcher" (one proposal accepted or excluded by hand, or its tag removed on a
    # quote card), or "unknown" (decided before this column existed). NULL while pending.
    # A researcher's and an unknown decision are pinned against a later re-cut; only a
    # researcher's exclusion is a rejection (docs/design-autocode-landing-plan.md D2, D4).
    decided_by: Mapped[str | None] = mapped_column(String(20), default=None)

    job: Mapped[AutoCodeJob] = relationship(back_populates="proposed_tags")

    __table_args__ = (
        UniqueConstraint("job_id", "quote_id", name="uq_proposed_tag_job_quote"),
    )


class AutoCodeSentQuote(Base):
    """A quote one AutoCode job has sent to the model: the register (ruling 4,
    30 Oct 2026, migration 025).

    A quote that counts and is not on its job's register is owed, and the next
    pass (a finished run's, the catch-up on switching the codebook back on, or
    the one that follows a quote starting to count) sends it. A row is written
    with the proposals it stands for, for every quote in a batch that answered,
    so a quote the model declined to tag is on the register too and is never paid
    for twice. A hidden or recoded-out quote is never sent while it does not
    count, so unhiding it later finds it owed. Until 30 Oct 2026 this was one
    row per (job, session), and a session counted as done whatever it held
    (RE#66, N89, N175). Machine state, not curation: it goes with its job
    (uninstall) and with its quote (a re-import that withdraws it).
    """

    __tablename__ = "autocode_sent_quotes"

    id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("autocode_jobs.id"), index=True)
    quote_id: Mapped[int] = mapped_column(ForeignKey("quotes.id"), index=True)
    sent_at: Mapped[datetime] = mapped_column(default=func.now())

    __table_args__ = (
        UniqueConstraint("job_id", "quote_id", name="uq_autocode_sent_job_quote"),
    )
