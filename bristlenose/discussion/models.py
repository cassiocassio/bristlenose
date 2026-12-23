"""Discussion lens — the stage's record and its LLM response schemas.

Kept in this package rather than ``models.py`` / ``llm/structured.py`` while the
stage is built behind its off switch (plan §1.2; moved here 3 Oct 2026 to stay
out of files concurrent identity work is changing). They graduate when the
stage does.

The record is the "lens data contract", version 1, that the dev-gated SPA lens
already reads from a fixture (``frontend/src/islands/discussion/types.ts``) —
with one deliberate difference (plan §9.C): it carries **speaker codes, never
names**. Codes are per session (s1's m1 and s2's m1 can be different people), so
display keys on (session, code); names come per session from the session-speaker
rows (``people.load_session_speakers``, the DB in serve), which the export
anonymiser already handles — never from ``/people``.
"""

from __future__ import annotations

from typing import ClassVar, Literal

from pydantic import BaseModel, Field, PrivateAttr, field_validator

RECORD_VERSION = 1


def clip_words(s: str, cap: int) -> str:
    """*s* in at most *cap* characters, cut at the last whole word with "…".

    A label cut mid-word reads as broken ("Usually have something in min…", 23
    Dec 2026), so the cut falls at a space or slash when there is one in the
    second half of the room; a single long word (or a script written without
    spaces, such as Japanese) is cut where it must be."""
    if len(s) <= cap:
        return s
    head = s[: cap - 1]
    if s[cap - 1] not in " /":  # the cut is inside a word: back up to its start
        brk = max(head.rfind(" "), head.rfind("/"))
        if brk >= (cap - 1) // 2:
            head = head[:brk]
    return head.rstrip(" ,;:–—-/&") + "…"


def _clip(v: object, cap: int) -> object:
    """An over-long label is clipped, never a validation error: one long field
    must not fail a whole session's response (silent-failure review, 3 Oct)."""
    if isinstance(v, str):
        return clip_words(v, cap)
    return v


# ── LLM response schemas ─────────────────────────────────────────────────────


class SpineItemOut(BaseModel):
    text: str
    terse: str = ""

    @field_validator("terse", mode="before")
    @classmethod
    def _terse(cls, v: object) -> object:
        return _clip(v, 30)


class SpineSectionOut(BaseModel):
    title: str
    # The title in sentence case, names and acronyms kept (prompt 1.1.0, 23 Nov
    # 2026). Summary and Normalised questions show it; Original shows `title`.
    heading: str = ""
    kind: Literal["questions", "task", "instruction"] = "questions"
    items: list[SpineItemOut] = Field(default_factory=list)


class SpineOut(BaseModel):
    sections: list[SpineSectionOut]


class TurnLabelOut(BaseModel):
    turn_id: str
    kind: Literal["planned", "adlib", "new", "instruction", "chat"]
    item_id: str = ""
    section_id: str = ""
    cluster: str = ""
    role: Literal["opening", "core", "closing"] = "core"
    terse: str = ""

    # A JSON null in an optional field means "none", not a failed label: read it as
    # the field's default. Measured 28 Nov 2026 (d-classify-v11): gemma4:e4b wrote
    # `section_id: null` 88 times, and one session lost all 57 labels to it where
    # reading null as "" kept 54.
    @field_validator("item_id", "section_id", "cluster", mode="before")
    @classmethod
    def _null_is_empty(cls, v: object) -> object:
        return "" if v is None else v

    @field_validator("role", mode="before")
    @classmethod
    def _null_role_is_core(cls, v: object) -> object:
        return "core" if v is None else v

    @field_validator("terse", mode="before")
    @classmethod
    def _terse(cls, v: object) -> object:
        return "" if v is None else _clip(v, 30)


class SessionLabelsOut(BaseModel):
    # One label outside the enum must not cost the session its other 63: on the
    # last attempt `salvage_items` keeps the labels that validate (most of them,
    # or none), and a turn left without one is "unclassified", never chat
    # (stage.py). Measured 27 Nov 2026 on gemma4:e4b without a grammar: 1 bad
    # kind of 29 and 1 of 64 failed whole sessions after 3 attempts.
    salvage_field: ClassVar[str] = "labels"

    labels: list[TurnLabelOut]

    # How many labels `salvage_items` left out; 0 when the reply validated whole.
    _dropped_items: int = PrivateAttr(default=0)


class TopicOut(BaseModel):
    name: str
    nav: str = ""
    heading: str = ""

    @field_validator("nav", mode="before")
    @classmethod
    def _nav(cls, v: object) -> object:
        return _clip(v, 24)

    @field_validator("heading", mode="before")
    @classmethod
    def _heading(cls, v: object) -> object:
        return _clip(v, 48)


class ConsolidatedItemOut(BaseModel):
    turn_ids: list[str]
    terse: str = ""
    where: str

    @field_validator("terse", mode="before")
    @classmethod
    def _terse(cls, v: object) -> object:
        return _clip(v, 30)


class ConsolidateOut(BaseModel):
    # topics FIRST: the model settles the lines of enquiry, then assigns
    # questions to them (measured in the spike, 3 Oct 2026)
    topics: list[TopicOut] = Field(default_factory=list)
    items: list[ConsolidatedItemOut] = Field(default_factory=list)


class RouteOut(BaseModel):
    quote_id: str
    section_id: str
    confidence: float = 0.0

    @field_validator("confidence", mode="before")
    @classmethod
    def _conf(cls, v: object) -> object:  # out of range is clamped, not a failed batch
        try:  # a numeric string ("0.9") is a number, not a zero
            return min(1.0, max(0.0, float(v))) if isinstance(v, (int, float, str)) else 0.0
        except ValueError:
            return 0.0


class RouteBatchOut(BaseModel):
    routes: list[RouteOut]


# ── the record (lens data contract v1) ───────────────────────────────────────


SessionState = Literal["ok", "failed", "no_moderator", "moderator_unreliable"]


class RecordSession(BaseModel):
    id: str
    number: int
    participants: list[str] = Field(default_factory=list)  # codes only; names per (session, code)
    duration: str = ""
    seconds: float = 0.0
    # Why a session contributes nothing, so absence never reads as "no
    # questions asked" (plan §9.A). "ok" sessions are in the structure.
    state: SessionState = "ok"


class RecordAsk(BaseModel):
    turn: str
    session: str
    sec: float


class RecordItem(BaseModel):
    id: str
    terse: str
    verbatim: str = ""
    source: Literal["planned", "asked", "both"] = "planned"
    placed: Literal["", "flow"] = ""
    role: Literal["opening", "core", "closing"] = "core"
    asks: list[RecordAsk] = Field(default_factory=list)


class RecordSection(BaseModel):
    id: str
    title: str
    heading: str = ""
    kind: Literal["questions", "task", "instruction"] = "questions"
    origin: Literal["planned", "emergent"] = "planned"
    items: list[RecordItem] = Field(default_factory=list)


class RecordSpineItem(BaseModel):
    id: str
    terse: str
    text: str


class RecordSpineSection(BaseModel):
    id: str
    title: str  # as written in the guide: the Original view
    heading: str = ""  # sentence case: Summary; empty in records before 23 Nov 2026
    kind: Literal["questions", "task", "instruction"] = "questions"
    # Instruction sections keep their title only: consent, logistics and
    # welfare text is not evidence and must not ride into exports (§9.C).
    items: list[RecordSpineItem] = Field(default_factory=list)


class RecordTurn(BaseModel):
    id: str
    session: str
    sec: float
    time: str
    text: str
    kind: Literal["planned", "adlib", "new", "instruction", "chat", "unclassified"]
    item: str | None = None
    speaker: str = ""  # this turn's moderator code — a session can have m1 and m2


class RecordQuote(BaseModel):
    """A quote, keyed the way the importer keys quotes (session, participant,
    start) — never by list position (§9.F)."""

    session: str
    participant: str
    sec: float
    time: str
    text: str
    after_item: str | None = None
    section: str | None = None
    how: Literal["agree", "topic", "anchor", "unrouted"] = "unrouted"
    sentiment: str | None = None


class DiscussionRecord(BaseModel):
    version: int = RECORD_VERSION
    # complete: every session contributed; partial: some sessions failed or
    # were unreliable; failed: nothing usable. Never inferred from absence.
    status: Literal["complete", "partial", "failed"] = "complete"
    guide: bool = False
    guide_sha: str = ""          # the guide this was built from ("" = none)
    # A guide that was there and went unread, and why (guide.Guide.problem;
    # "empty_parse" when the model found no structure). "" = read, or none.
    guide_problem: str = ""
    # The guide's file name (never its path), shown on the lens's guide tab and
    # used to choose a different one. Blanked in an anonymised export: a file
    # name can name the client. "" = no guide, or a record from before 4 Oct 2026.
    guide_file: str = ""
    quotes_sha: str = ""         # the quotes it was built from: a stale record is refused
    sessions: list[RecordSession] = Field(default_factory=list)
    spine: list[RecordSpineSection] = Field(default_factory=list)
    sections: list[RecordSection] = Field(default_factory=list)
    standalone: list[RecordItem] = Field(default_factory=list)
    turns: list[RecordTurn] = Field(default_factory=list)
    quotes: list[RecordQuote] = Field(default_factory=list)
    # degraded-run counts the lens must surface (silent-failure review, §9.A)
    stats: dict[str, int] = Field(default_factory=dict)
