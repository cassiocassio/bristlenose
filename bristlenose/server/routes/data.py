"""Data API endpoints — researcher state (edits, tags, hidden, starred, etc.).

These endpoints mirror the localStorage keys used by the vanilla JS modules.
Each GET returns the full state map; each PUT replaces it.  The curation maps
(edits, tags, hidden, starred, deleted badges) also take a PATCH that changes
only the keys it names, and that is what the SPA sends: a whole-map PUT erased
whatever the client didn't hold.  The PUTs stay as the whole-map contract.
"""

from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from bristlenose.server import quote_breaks
from bristlenose.server.autocode import (
    _REAPPLY_IN_FLIGHT,
    coding_ended,
    coding_started,
    live_reapply,
    register_reapply,
)
from bristlenose.server.autocode_catch_up import note_quotes_counting
from bristlenose.server.grounding import parse_quote_dom_id, quote_dom_id
from bristlenose.server.models import (
    _LEGACY_UNGROUPED_NAME,
    UNCATEGORISED_GROUP_NAME,
    UNCATEGORISED_GROUP_SUBTITLE,
    ClusterQuote,
    CodebookGroup,
    DeletedBadge,
    HeadingEdit,
    HiddenTagGroup,
    Person,
    Project,
    ProjectFrameworkState,
    ProposedTag,
    Quote,
    QuoteBreak,
    QuoteEdit,
    QuoteState,
    QuoteTag,
    ScreenCluster,
    SessionSpeaker,
    TagDefinition,
    ThemeGroup,
    ThemeQuote,
)
from bristlenose.server.models import Session as SessionModel
from bristlenose.utils.text import nfc, tag_name_key

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api")


# ---------------------------------------------------------------------------
# Request / response models
# ---------------------------------------------------------------------------


class QuoteBreaksWrite(BaseModel):
    """A quote's own paragraph breaks, and the wording they were placed in."""

    breaks: list[int]
    text: str


class PersonData(BaseModel):
    full_name: str = ""
    short_name: str = ""
    role: str = ""


class SpeakerNameEdit(BaseModel):
    """A per-session rename: only the fields sent are changed."""

    full_name: str | None = None
    short_name: str | None = None
    role: str | None = None
    #: Saying yes to the name as it stands (the picker's Enter on a proposed
    #: name). A name that is sent is confirmed whether or not this is.
    confirmed: bool | None = None
    #: Picking a person: their ``uuid`` (``/sessions`` reports it as
    #: ``person``), or their identity code (``m1``). Same role only. A pick is
    #: confirmed unless ``confirmed`` says otherwise (an undo).
    person: str | None = None
    #: With ``person``: that uuid is someone new, made for this slot, named by
    #: the names sent. A client-made uuid, so a redo points at the same person
    #: instead of making a second one.
    create: bool | None = None
    #: This slot is nobody we know (``m?``): an undo back to unknown, and the
    #: picker's "not this person".
    clear: bool | None = None
    #: The cross-role recode (design-people.md §J7): what this session's
    #: speaker was. Held on the slot; never reaches the pipeline and
    #: re-analyses nothing. Out of participant (R2), the session's quotes leave
    #: the evidence until it is re-analysed (``speaker_slots.evidence_out``);
    #: into participant, the speaker has no quotes until then. Into
    #: participant takes the slot's own person or someone new — never another
    #: participant, which would join two people.
    kind: Literal["moderator", "observer", "participant"] | None = None
    #: The swap (design-people.md §J7 call 4): this session's participant and
    #: its moderator or observer were the other way round. The other slot's
    #: code; the two slots exchange their roles and their people in one write,
    #: so there is never a moment with no participant, and a swap undoes
    #: itself. Every other field is ignored.
    swap_with: str | None = None


def _is_session_scoped(speaker_code: str) -> bool:
    """Moderators and observers are named through their session's slot
    (``PUT …/sessions/{sid}/speakers/{code}``), never through ``/people``: the
    Sessions table sends the whole code-keyed map on every participant rename."""
    return speaker_code[:1] in ("m", "o")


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


# A curation PATCH (one gesture's change) is bounded: a select-all on the
# largest project seen is under 2,000 quotes.
_MAX_DELTA_QUOTES = 10_000
_MAX_DELTA_OPS = 100

_TagName = Annotated[str, Field(min_length=1, max_length=200)]  # TagDefinition.name
_BadgeName = Annotated[str, Field(min_length=1, max_length=50)]  # DeletedBadge.sentiment


class TagDelta(BaseModel):
    """One quote's change of tags: what the gesture added and removed, by name or by tag id."""

    add: list[_TagName] = Field(default_factory=list, max_length=_MAX_DELTA_OPS)
    remove: list[_TagName] = Field(default_factory=list, max_length=_MAX_DELTA_OPS)
    # The same change by tag identity (N146): a tag picked from a list, or the one a
    # badge's × points at, is named by its row, because two tags can share a name. A
    # removal by id takes only that tag; by name it still takes every same-named tag on
    # the quote (the legacy path). An ADD of an id this project has no tag for refuses the
    # whole request (404, nothing written); an unknown id to remove is harmless.
    add_ids: list[int] = Field(default_factory=list, max_length=_MAX_DELTA_OPS)
    remove_ids: list[int] = Field(default_factory=list, max_length=_MAX_DELTA_OPS)
    # How the added tags were applied. A gesture adds by hand; an undo of a
    # removal puts the tag back as it was, so an accepted suggestion comes back
    # autocode and pins nothing (decision #14). The four values QuoteTag holds.
    # An undo field only: no forward gesture sets it, since a hand-made tag sent
    # as autocode would go unpinned and a re-analysis could drop it.
    source: Literal["human", "autocode", "pipeline", "codebook-builder"] = "human"


class BadgeDelta(BaseModel):
    """One quote's change of deleted sentiment badges."""

    add: list[_BadgeName] = Field(default_factory=list, max_length=_MAX_DELTA_OPS)
    remove: list[_BadgeName] = Field(default_factory=list, max_length=_MAX_DELTA_OPS)


def _quote_state(db: Session, quote_id: int) -> QuoteState:
    """The quote's state row, made if it has none.

    Insert-or-ignore, then read: a star and a hide on a quote that had neither
    are written at once on two paths, and each found no row and made one, so
    the second commit hit the unique index and its gesture was refused.
    """
    db.execute(
        sqlite_insert(QuoteState)
        .values(quote_id=quote_id, is_hidden=False, is_starred=False)
        .on_conflict_do_nothing(index_elements=["quote_id"])
    )
    return db.query(QuoteState).filter_by(quote_id=quote_id).one()


def _check_delta_size(data: dict[str, Any]) -> None:
    if len(data) > _MAX_DELTA_QUOTES:
        raise HTTPException(status_code=422, detail="Too many quotes in one change")


def _resolve_quote(db: Session, project_id: int, dom_id: str) -> Quote | None:
    """Resolve a DOM quote ID to a Quote row.

    The timecode in the DOM ID is ``int(start_timecode)``, so any quote whose
    start rounds down to it matches; the ordinal picks among the speaker's
    quotes that start in that second (0, the first, when the id carries none).
    """
    try:
        participant_id, timecode, ordinal = parse_quote_dom_id(dom_id)
    except ValueError:
        return None
    return (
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


def _quote_dom_id(quote: Quote) -> str:
    """The quote's DOM id (``grounding.quote_dom_id``)."""
    return quote_dom_id(quote.participant_id, quote.start_timecode, quote.ordinal)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _effective_text(db: Session, quote: Quote) -> str:
    """The researcher-facing text of a quote: its latest edit, else the
    pipeline text.  This is what gets frozen at pin time."""
    # no_autoflush: this read runs mid-``put_tags``/``put_starred`` after a
    # QuoteTag/QuoteState was ``db.add``ed but before flush; letting autoflush
    # fire here emits a spurious identity-map-replace SAWarning.
    with db.no_autoflush:
        edit = (
            db.query(QuoteEdit)
            .filter_by(quote_id=quote.id)
            .order_by(QuoteEdit.edited_at.desc())
            .first()
        )
    return edit.edited_text if edit else quote.text


def _mint_pin(db: Session, quote: Quote, frozen_text: str | None = None) -> None:
    """Freeze a quote on first human touch (star / edit / human-tag).

    Mints a project-scoped ``durable_id`` and snapshots ``frozen_form`` — the
    researcher's verbatim words, protected from silent pipeline drift on
    re-import.  Idempotent and first-touch-wins: once a quote has a
    ``durable_id`` this is a no-op, so re-pinning after a full un-pin keeps the
    original frozen words rather than re-capturing drifted text.

    ``frozen_form`` is a re-identification key — never include it in an export
    or anonymised artefact (see the export/anonymisation boundary).
    """
    if quote.durable_id is not None:
        return
    quote.durable_id = uuid.uuid4().hex
    quote.frozen_form = (
        frozen_text if frozen_text is not None else _effective_text(db, quote)
    )


def _is_sentiment_tag(db: Session, tag_definition_id: int) -> bool:
    """True if this tag definition belongs to the machine-authored sentiment
    framework — the one tag family that never counts as researcher commitment.

    Mirrors the sentiment exclusion in ``importer._pinned_quote_ids`` so the
    mint site and the pin predicate cannot drift.  A sentiment tag applied by
    hand (picked by its id) arrives as ``source="human"`` and would otherwise
    mint a spurious ``durable_id`` / ``frozen_form`` on a quote the pin predicate
    refuses to pin.  (A hand-TYPED sentiment name no longer reaches this tag: a
    typed name never resolves to a sentiment definition, ``_name_resolver``.)
    """
    # no_autoflush: called mid-``put_tags`` after a QuoteTag is ``db.add``ed
    # but before flush; letting autoflush fire emits a spurious SAWarning.
    with db.no_autoflush:
        framework_id: str | None = (
            db.query(CodebookGroup.framework_id)
            .join(TagDefinition, TagDefinition.codebook_group_id == CodebookGroup.id)
            .filter(TagDefinition.id == tag_definition_id)
            .scalar()
        )
    return framework_id == "sentiment"


def _name_resolver(db: Session) -> dict[str, int]:
    """Which tag a TYPED name means: lower-cased name -> definition id (N146).

    A name is only how a tag is typed; the tag is its row. When several share a
    name, the researcher's own wins (a group with no framework: their hand-made tags
    and the Uncategorised floor, oldest first), then a codebook's (oldest first). The
    machine-authored sentiment tags are never the answer to a typed name, so a typed
    "frustration" makes the researcher's own tag instead of landing on the sentiment
    one (the first thing a researcher types, ``_is_sentiment_tag``'s docstring); the
    sentiment tag is reached only by its id. Last-wins by name, the old rule, let a
    codebook installed after the researcher's own "trust" take their tagging.
    """
    rows = (
        db.query(TagDefinition.id, TagDefinition.name, CodebookGroup.framework_id)
        .join(CodebookGroup, CodebookGroup.id == TagDefinition.codebook_group_id)
        .order_by(TagDefinition.id)
        .all()
    )
    manual: dict[str, int] = {}
    framework: dict[str, int] = {}
    for td_id, name, framework_id in rows:
        key = tag_name_key(name)
        if framework_id is None:
            manual.setdefault(key, td_id)
        elif framework_id != "sentiment":
            framework.setdefault(key, td_id)
    return {**framework, **manual}


def _known_tag_ids(db: Session, ids: list[int]) -> set[int]:
    """The ids among ``ids`` that name a tag definition in this project's database."""
    if not ids:
        return set()
    return {
        row[0]
        for row in db.query(TagDefinition.id).filter(TagDefinition.id.in_(ids)).all()
    }


def _session_ids_for_project(db: Session, project_id: int) -> list[int]:
    """Return DB session IDs (not session_id strings) for a project."""
    return [
        s.id
        for s in db.query(SessionModel).filter_by(project_id=project_id).all()
    ]


def _quote_ids_for_project(db: Session, project_id: int) -> list[int]:
    """Return DB quote primary keys for a project."""
    return [q.id for q in db.query(Quote).filter_by(project_id=project_id).all()]


def _get_or_create_uncategorised(db: Session) -> CodebookGroup:
    """Return the default 'Uncategorised' codebook group, creating if needed.

    Also migrates the legacy 'Ungrouped' name from older databases.
    User-defined tags that don't belong to a codebook group are assigned here.
    """
    group = db.query(CodebookGroup).filter_by(name=UNCATEGORISED_GROUP_NAME).first()
    if group:
        return group
    # Migrate legacy "Ungrouped" → "Uncategorised"
    legacy = db.query(CodebookGroup).filter_by(name=_LEGACY_UNGROUPED_NAME).first()
    if legacy:
        legacy.name = UNCATEGORISED_GROUP_NAME
        legacy.subtitle = UNCATEGORISED_GROUP_SUBTITLE
        db.flush()
        return legacy
    group = CodebookGroup(
        name=UNCATEGORISED_GROUP_NAME,
        subtitle=UNCATEGORISED_GROUP_SUBTITLE,
        colour_set="",
    )
    db.add(group)
    db.flush()
    return group


def _write_through_people_yaml(
    output_dir_str: str,
    edits: dict[str, PersonData],
) -> None:
    """Write name edits back to ``people.yaml`` (best-effort).

    Loads the existing file, updates only the editable fields that were
    changed, and writes atomically (temp file + rename).  If the file
    doesn't exist or the write fails, logs a warning but doesn't raise —
    the DB write already succeeded, so the UI update is not lost.
    """
    import logging
    import os
    import tempfile
    from pathlib import Path

    import yaml

    logger = logging.getLogger(__name__)
    output_dir = Path(output_dir_str)
    people_path = output_dir / "people.yaml"
    if not people_path.exists():
        return

    try:
        raw = yaml.safe_load(people_path.read_text(encoding="utf-8"))
        if not raw or "participants" not in raw:
            return

        changed = False
        for speaker_code, person_data in edits.items():
            entry = raw["participants"].get(speaker_code)
            if not entry:
                continue
            ed = entry.setdefault("editable", {})
            if (
                ed.get("full_name", "") != person_data.full_name
                or ed.get("short_name", "") != person_data.short_name
                or ed.get("role", "") != person_data.role
            ):
                ed["full_name"] = person_data.full_name
                ed["short_name"] = person_data.short_name
                ed["role"] = person_data.role
                changed = True

        if not changed:
            return

        # Preserve the header comment from the original file.
        original_text = people_path.read_text(encoding="utf-8")
        header_lines: list[str] = []
        for line in original_text.splitlines(keepends=True):
            if line.startswith("#") or line.strip() == "":
                header_lines.append(line)
            else:
                break
        header = "".join(header_lines)

        yaml_content = yaml.dump(
            raw,
            default_flow_style=False,
            sort_keys=False,
            allow_unicode=True,
        )

        # Atomic write: temp file + rename.
        fd, tmp_path = tempfile.mkstemp(
            dir=str(output_dir), prefix=".people-", suffix=".yaml",
        )
        try:
            with open(fd, "w", encoding="utf-8") as f:
                f.write(header + yaml_content)
                # Flushed to disk before the rename, as the pipeline's writer
                # does (decision #17): a crash after the rename must not leave
                # an empty people.yaml the next run cannot read (N84).
                f.flush()
                os.fsync(f.fileno())
            Path(tmp_path).replace(people_path)
        except Exception:
            Path(tmp_path).unlink(missing_ok=True)
            raise
    except Exception:
        logger.warning("Could not write-through to people.yaml", exc_info=True)


# ---------------------------------------------------------------------------
# People (names.js)
# ---------------------------------------------------------------------------


@router.get("/projects/{project_id}/people")
def get_people(
    project_id: int,
    request: Request,
) -> dict[str, dict[str, str]]:
    """Every identity in the project: identity code → name/role.

    Keyed by the code the other routes emit (``m2`` for the study's second
    moderator), so a lookup by code finds that person and no other. An
    unidentified slot (``m?``) has no entry, nor does a moderator or observer
    no paragraph is credited to anywhere (design-people.md §L4 P1): this map is
    what the Quotes search offers and what an export embeds. ``put_people``
    writes participants only, so a missing team code there deletes nothing.
    """
    from bristlenose.server.speaker_slots import shown_identities

    db = _get_db(request)
    try:
        _check_project(db, project_id)
        return {
            code: {
                "full_name": person.full_name,
                "short_name": person.short_name,
                "role": person.role_title,
            }
            for code, person in shown_identities(db, project_id).items()
        }
    finally:
        db.close()


@router.put("/projects/{project_id}/people")
def put_people(
    project_id: int,
    request: Request,
    data: dict[str, PersonData],
) -> dict[str, str]:
    """Write people edits (speaker_code -> name/role).

    Updates both the DB (immediate, for UI responsiveness) and
    ``people.yaml`` (write-through, so pipeline re-runs see edits).

    Participant codes only. A moderator or observer code names a different
    person in each session, so applying it here would rename whichever
    session's ``m1`` came first — and the Sessions table sends the whole map,
    so every participant rename used to do exactly that. Those entries are
    ignored; ``PUT …/sessions/{sid}/speakers/{code}`` renames one session's.
    """
    from bristlenose.server import speaker_slots

    db = _get_db(request)
    try:
        project = _check_project(db, project_id)
        session_ids = _session_ids_for_project(db, project_id)
        data = {code: pd for code, pd in data.items() if not _is_session_scoped(code)}
        for speaker_code, person_data in data.items():
            sp = (
                db.query(SessionSpeaker)
                .filter(
                    SessionSpeaker.session_id.in_(session_ids),
                    SessionSpeaker.speaker_code == speaker_code,
                )
                .first()
            )
            if not sp:
                continue
            # A participant's tag recoded as a moderator or observer (§J7 R2) is
            # named through its session's slot, like any moderator.
            if speaker_slots.is_recoded_out(sp):
                continue
            person = db.get(Person, sp.person_id) if sp.person_id is not None else None
            if not person:
                continue
            # The whole map is sent on every write, so only a name that changed
            # is a person's yes — confirming every entry would confirm them all.
            renamed = (person.full_name, person.short_name) != (
                person_data.full_name, person_data.short_name,
            )
            person.full_name = person_data.full_name
            person.short_name = person_data.short_name
            person.role_title = person_data.role
            if renamed:
                sp.state = "confirmed"
        db.commit()

        # Write-through: update people.yaml so pipeline re-runs see edits.
        _write_through_people_yaml(project.output_dir, data)

        return {"status": "ok"}
    finally:
        db.close()


#: The role a picker ``kind`` stores: a moderator is a ``researcher`` on disk.
_ROLE_FOR_KIND = {"moderator": "researcher", "observer": "observer", "participant": "participant"}


@router.put("/projects/{project_id}/sessions/{session_id}/speakers/{speaker_code}")
def put_session_speaker(
    project_id: int,
    session_id: str,
    speaker_code: str,
    request: Request,
    data: SpeakerNameEdit,
) -> dict[str, Any]:
    """Name, confirm or pick one session's speaker.

    ``speaker_code`` is the **slot** code — the transcript's own token in this
    session, ``slot_code`` in ``/sessions`` — never the identity's code the
    routes display. The two namespaces are both ``mN``, and a pick renumbers
    identities, so accepting either would let a stale display code land on a
    different slot. Three acts, each explicit (``docs/design-people.md`` §J8,
    answer 2 — a name never decides which act it is, because names clash):

    - ``person``: this slot is that person (same role) — or, with ``create``,
      someone new by that uuid. Confirmed unless ``confirmed`` says otherwise.
    - a name, with no ``person``: a spelling fix for the person this slot
      points at, everywhere they appear. On ``m?`` there is nobody to fix, so
      it is someone new for this slot.
    - ``clear``: this slot is nobody we know (``m?``) — and stays so: the state
      is ``cleared``, which a re-run does not re-propose over.

    ``confirmed`` alone is yes (or no) to the person the slot holds; 409 on
    ``m?``. A participant's name is its identity's. Changes only the fields
    sent. Not written through to ``people.yaml``. A person no slot points at
    any more is kept, hidden (``speaker_slots.release``).
    """
    from bristlenose.run_lifecycle import run_in_progress
    from bristlenose.server import speaker_slots
    from bristlenose.server.refusal import analysis_running

    db = _get_db(request)
    try:
        project = _check_project(db, project_id)
        if (
            db.query(SessionModel)
            .filter_by(project_id=project_id, session_id=session_id)
            .first()
        ) is None:
            raise HTTPException(status_code=404, detail="Session not found")
        slot = next(
            (s for s in speaker_slots.session_slots(db, project_id, session_id)
             if s.slot_code == speaker_code),
            None,
        )
        if slot is None:
            raise HTTPException(status_code=404, detail="Speaker not found")
        sp = slot.row
        recodes = data.kind is not None and _ROLE_FOR_KIND[data.kind] != sp.speaker_role
        if (recodes or data.swap_with is not None) and run_in_progress(
            Path(project.output_dir)
        ):
            # A recode writes the session registry (its re-analysis pins), which
            # the running analysis loaded at its start and saves over at its end.
            # A name lives in the database, which the run does not write, so a
            # rename or a pick goes through — including one that carries the
            # slot's role unchanged as ``kind``, which every SPA pick does.
            # (Under ``--clean`` the run moves the database aside with its
            # folder; the serve reattaches within a poll, and a pick in that
            # second lands in the copy set aside — row 44 of
            # docs/design-lifecycle-failure-modes.md.)
            raise analysis_running()
        if data.swap_with is not None:
            _swap(db, project_id, session_id, sp, data.swap_with)
            sync_role_pins(db, project_id, session_id)
            # A swap can return a speaker to the evidence: name the codebooks that will
            # code their quotes, as the hide route does.
            return _answer_ok(note_quotes_counting(request.app, project_id))
        person = slot.person
        named = data.full_name is not None or data.short_name is not None
        left: set[int | None] = set()
        chose = False

        was_team = speaker_slots.is_team(sp)
        if data.kind is not None:
            sp.speaker_role = _ROLE_FOR_KIND[data.kind]
        # A moderator or observer *now*: the role, which a recode just set,
        # not the tag's letter.
        team = speaker_slots.is_team(sp)
        # Into participant from a moderator or observer tag (§J7 R2): picked
        # like a team slot — the speaker's own person, or someone new.
        recoded_in = not team and speaker_slots.is_team_code(slot.slot_code)
        restored = False
        own_tag_participant = not speaker_slots.is_team_code(slot.slot_code)
        if own_tag_participant and team and not was_team:
            # Out of participant: the write must say who they were — a person,
            # or nobody (``clear``). Left on the participant's own record, the
            # slot would read as a named moderator, and an anonymised export,
            # which blanks by role, would keep the participant's name.
            if data.person is None and not data.clear:
                db.rollback()
                raise HTTPException(
                    status_code=409, detail="Say who they were: a person, or nobody",
                )
            # Remember who the slot held, so the undo can point back at them
            # without the participant's uuid ever leaving the server
            # (``participant_person_id``).
            if person is not None:
                sp.participant_person_id = person.id
        elif own_tag_participant and not team and was_team:
            # Back to participant: the participant it held, unless a person is
            # named in the same write.
            # The person the slot holds now is the moderator it was recoded as;
            # naming them again here means "back to who they were", never "make
            # the moderator a participant", which would orphan the participant.
            held = db.get(Person, sp.participant_person_id) if sp.participant_person_id else None
            sp.participant_person_id = None
            back = data.person is None or (
                slot.person is not None and data.person == slot.person.uuid
            )
            if back and held is not None:
                left.add(speaker_slots.point(
                    sp, held, state=speaker_slots.CONFIRMED, evidence="participant",
                ))
                person = held
                chose = True
                restored = True

        if data.clear and (team or recoded_in):
            left.add(speaker_slots.point(sp, None, state=None, evidence=None))
            # Sticky: the next run must not propose the name that was refused.
            sp.state = speaker_slots.CLEARED
            person = None
        elif data.person is not None and not restored:
            if not team and not recoded_in and data.kind is None:
                raise HTTPException(status_code=409, detail="A participant is not picked")
            target = speaker_slots.by_uuid(db, data.person) or speaker_slots.identities(
                db, project_id,
            ).get(data.person)
            if target is None and data.create:
                target = Person(uuid=data.person, origin=speaker_slots.PICK)
                db.add(target)
                db.flush()
            if target is None:
                raise HTTPException(status_code=404, detail="Person not found")
            if not team and target is not slot.person and not data.create and (
                db.query(SessionSpeaker)
                .filter(SessionSpeaker.person_id == target.id, SessionSpeaker.id != sp.id)
                .first() is not None
            ):
                # A participant is the slot's own person, someone new, or the one
                # it held before a recode (an undo, pointing back at a person no
                # slot holds): never someone another slot holds, which would join
                # two people (§J7).
                raise HTTPException(status_code=409, detail="A participant is not picked here")
            # A moderator or observer may be anyone who is not a participant
            # elsewhere: one person can moderate one session and observe another
            # (§J7, call 3).
            if team and speaker_slots.is_participant(db, target, but=sp):
                raise HTTPException(status_code=409, detail="A participant is not picked here")
            left.add(speaker_slots.point(
                sp, target, state=speaker_slots.CONFIRMED, evidence=speaker_slots.PICK,
            ))
            person = target
            chose = True
        elif named and (team or recoded_in) and person is None:
            person = Person(origin=speaker_slots.PICK)
            db.add(person)
            db.flush()
            left.add(speaker_slots.point(
                sp, person, state=speaker_slots.CONFIRMED, evidence=speaker_slots.PICK,
            ))
        elif person is None:
            raise HTTPException(status_code=409, detail="Nobody is identified here")

        if not team and person is not None and person.origin != "participant" and (
            recoded_in
            or db.query(SessionSpeaker)
            .filter(SessionSpeaker.person_id == person.id, SessionSpeaker.id != sp.id)
            .first() is not None
        ):
            # Into participant as a member of the team: the participant gets a
            # record of their own, named the same, so no person is ever both a
            # research subject and a moderator or observer — an anonymised export
            # blanks the one and names the other, and the team identity stays
            # free to moderate elsewhere (§J7 R2).
            own = Person(
                full_name=person.full_name, short_name=person.short_name,
                role_title=person.role_title, origin="participant",
            )
            db.add(own)
            db.flush()
            left.add(speaker_slots.point(
                sp, own, state=speaker_slots.CONFIRMED, evidence=speaker_slots.PICK,
            ))
            person = own

        if person is not None and named and team:
            clash = speaker_slots.label_taken(
                db, project_id, [data.full_name, data.short_name], but=person,
            )
            if clash is not None:
                db.rollback()
                raise HTTPException(
                    status_code=409, detail={"reason": "name-taken", "name": clash},
                )
        if person is not None:
            # Names always land on the person: a spelling fix everywhere.
            if data.full_name is not None:
                person.full_name = data.full_name
            if data.short_name is not None:
                person.short_name = data.short_name
            if data.role is not None:
                person.role_title = data.role
            # A typed or picked name is a person's yes; an explicit confirmed
            # wins, so an undo can put a proposal back.
            if data.confirmed is not None:
                sp.state = speaker_slots.CONFIRMED if data.confirmed else speaker_slots.PROPOSED
            elif named or chose:
                sp.state = speaker_slots.CONFIRMED

        speaker_slots.release(db, left)
        speaker_slots.renumber(db, project_id)
        db.commit()
        sync_role_pins(db, project_id, session_id)
        if recodes:  # a recode back in counts again
            return _answer_ok(note_quotes_counting(request.app, project_id))
        return {"status": "ok"}
    finally:
        db.close()


def _answer_ok(catch_up: list[dict[str, str]]) -> dict[str, Any]:
    """``{"status": "ok"}``, naming the codebooks that will code quotes that count
    again (only when there are some, so the answer is what it was)."""
    answer: dict[str, Any] = {"status": "ok"}
    if catch_up:
        answer["catchUp"] = catch_up
    return answer


def sync_role_pins(db: Session, project_id: int, session_id: str) -> None:
    """Make the session's re-analysis pins say what its speakers now are (§J7 R3).

    A recode into or out of participant leaves the session's quotes from the
    wrong speaker until it is analysed again, and that is now the ordinary
    Analyse, not a per-session act (owner, 23 Oct 2026). So the recode writes
    the pin as it lands: the next run, from the Mac or ``bristlenose run``,
    honours it. A pin whose recode the researcher has undone is taken away, or
    any later run would still apply it; one the run has honoured agrees with
    its slot's role, so it stays.

    The database already holds the recode, so nothing here fails the write: a
    registry that cannot be read or saved is said in the log, and the session
    reads as owed until a later recode writes its pin.
    """
    from bristlenose.run_lifecycle import run_in_progress
    from bristlenose.server import speaker_slots
    from bristlenose.server.importer import turn_starts
    from bristlenose.server.routes.reanalyse import needs_reanalysis
    from bristlenose.session_registry import RolePin, SessionRegistry, pin_starts

    project = db.get(Project, project_id)
    if project is None:
        return
    output_dir = Path(project.output_dir)
    if run_in_progress(output_dir):
        # The run saves over the registry at its end; a write now is lost. A
        # recode or swap, the writes that change a pin, was refused above, so
        # what reaches here under a run is a rename or a pick: INFO, not a
        # warning on every name typed while an analysis runs.
        logger.info("A run owns %s; pins were not checked", output_dir)
        return
    try:
        registry = SessionRegistry.load(output_dir)
    except ValueError:
        logger.warning("Could not read the session registry; pins were not checked",
                       exc_info=True)
        return
    held = registry.pins.get(session_id, {})
    changed = False
    for slot in speaker_slots.session_slots(db, project_id, session_id):
        label = registry.label_for(session_id, slot.slot_code)
        if label is None:
            if needs_reanalysis(slot):
                # A slot the run never named (a speaker split off in serve, a
                # study from before the registry): no label to pin, so the run
                # cannot re-read it, and the session stays owed.
                logger.warning("%s: %s has no speaker label in the registry; its role "
                               "was not pinned", session_id, slot.slot_code)
            continue
        pin = held.get(label)
        person = slot.person.uuid if slot.person is not None else ""
        if needs_reanalysis(slot):
            if pin is not None and pin.role == slot.row.speaker_role:
                # Already pinned for this role. Its evidence stays the turns the
                # label had when the recode was made, which is what lets the run
                # refuse a label that has since moved; the person follows the
                # researcher's latest pick, which the importer carries.
                if pin.person != person:
                    pin.person = person
                    changed = True
                continue
            try:
                starts = turn_starts(project, session_id, slot.slot_code)
            except (OSError, ValueError):
                # An unreadable transcript (a gone volume, a refusal, bytes that
                # are not UTF-8): the recode is already in the database, so the
                # write must not fail on it.
                logger.warning("%s: the transcript could not be read for %s; its role "
                               "was not pinned", session_id, slot.slot_code, exc_info=True)
                continue
            if not starts:
                logger.warning("%s: no transcript turns for %s; its role was not pinned",
                               session_id, slot.slot_code)
                continue
            registry.pin(session_id, label, RolePin(
                role=slot.row.speaker_role, starts=pin_starts(starts),
                from_code=slot.slot_code, person=person,
            ))
            changed = True
        elif pin is not None and pin.role != slot.row.speaker_role:
            del held[label]
            changed = True
    if not changed:
        return
    if not registry.pins.get(session_id):
        registry.pins.pop(session_id, None)
    try:
        registry.save()
    except OSError:
        logger.warning("%s: the session registry could not be written; pins were not saved",
                       session_id, exc_info=True)


def _swap(
    db: Session, project_id: int, session_id: str, sp: SessionSpeaker, other_code: str,
) -> None:
    """Exchange two of one session's slots: roles, people and their states.

    One must be the participant and the other a moderator or observer — the
    common inversion, where the pipeline called the moderator ``p3`` and the
    participant ``m1``. The tags stay put, so the session's quotes, credited to
    the participant's tag, leave the evidence until it is re-analysed, as any
    recode out of participant does (``speaker_slots.evidence_out``). Swapping
    again puts everything back, which is the undo.
    """
    from bristlenose.server import speaker_slots

    other = next(
        (s.row for s in speaker_slots.session_slots(db, project_id, session_id)
         if s.slot_code == other_code and s.row is not sp),
        None,
    )
    if other is None:
        raise HTTPException(status_code=404, detail="Speaker not found")
    if speaker_slots.is_team(sp) == speaker_slots.is_team(other):
        raise HTTPException(
            status_code=409, detail="A swap is a participant and a moderator or observer",
        )
    for field in ("speaker_role", "person_id", "state", "evidence"):
        a, b = getattr(sp, field), getattr(other, field)
        setattr(sp, field, b)
        setattr(other, field, a)
    # ``participant_person_id`` stays with its tag: it matters only when a
    # participant's tag goes back to participant, and clearing it here would
    # leave an earlier recode's undo nowhere to go after this swap is undone.
    db.flush()
    db.expire(sp, ["person"])
    db.expire(other, ["person"])
    speaker_slots.renumber(db, project_id)
    db.commit()


# ---------------------------------------------------------------------------
# Edits (editing.js — quote text + heading text)
# ---------------------------------------------------------------------------


@router.get("/projects/{project_id}/edits")
def get_edits(
    project_id: int,
    request: Request,
) -> dict[str, str]:
    """Read all edits — quote text and heading text."""
    db = _get_db(request)
    try:
        _check_project(db, project_id)

        result: dict[str, str] = {}

        # Quote edits: resolve DB quote IDs back to DOM IDs
        quotes = db.query(Quote).filter_by(project_id=project_id).all()
        quote_by_id = {q.id: q for q in quotes}
        for qe in db.query(QuoteEdit).filter(
            QuoteEdit.quote_id.in_(quote_by_id)
        ).all():
            quote = quote_by_id.get(qe.quote_id)
            if quote:
                result[_quote_dom_id(quote)] = qe.edited_text

        # Heading edits
        for he in db.query(HeadingEdit).filter_by(project_id=project_id).all():
            result[he.heading_key] = he.edited_text

        return result
    finally:
        db.close()


@router.put("/projects/{project_id}/edits")
def put_edits(
    project_id: int,
    request: Request,
    data: dict[str, str],
) -> dict[str, str]:
    """Write all edits — quote text and heading text.

    Keys starting with ``q-`` are quote edits; others are heading edits.
    """
    db = _get_db(request)
    try:
        _check_project(db, project_id)

        # Clear existing edits for this project, then re-insert from the map
        quote_ids = _quote_ids_for_project(db, project_id)
        if quote_ids:
            db.query(QuoteEdit).filter(QuoteEdit.quote_id.in_(quote_ids)).delete(
                synchronize_session=False
            )
        db.query(HeadingEdit).filter_by(project_id=project_id).delete(
            synchronize_session=False
        )

        for key, text in data.items():
            if key.startswith("q-"):
                quote = _resolve_quote(db, project_id, key)
                if not quote:
                    continue
                db.add(QuoteEdit(quote_id=quote.id, edited_text=text, edited_at=_now()))
                # Freeze on first edit: the edited text IS the frozen form.
                _mint_pin(db, quote, frozen_text=text)
            else:
                db.add(
                    HeadingEdit(
                        project_id=project_id,
                        heading_key=key,
                        edited_text=text,
                        edited_at=_now(),
                    )
                )
        db.commit()
        return {"status": "ok"}
    finally:
        db.close()


@router.patch("/projects/{project_id}/edits")
def patch_edits(
    project_id: int,
    request: Request,
    data: dict[str, str | None],
) -> dict[str, Any]:
    """Change the edits named, and only those: text sets one, ``null`` clears it.

    The SPA's write. ``PUT`` replaces the whole map, so it erased the edits of
    any quote the client didn't hold (one a speaker recode keeps off
    ``/quotes``, R2); a ``PATCH`` names one gesture's keys.

    Every curation PATCH answers ``unresolved``: the quote ids it named that the
    project no longer has (a re-run removed them), for which nothing was
    written, so the client takes that change back rather than drawing it.
    """
    _check_delta_size(data)
    db = _get_db(request)
    try:
        _check_project(db, project_id)
        unresolved: list[str] = []  # quotes the server no longer has
        for key, text in data.items():
            if key.startswith("q-"):
                quote = _resolve_quote(db, project_id, key)
                if not quote:
                    unresolved.append(key)
                    continue
                db.query(QuoteEdit).filter_by(quote_id=quote.id).delete(
                    synchronize_session=False
                )
                if text is not None:
                    db.add(QuoteEdit(quote_id=quote.id, edited_text=text, edited_at=_now()))
                    _mint_pin(db, quote, frozen_text=text)
            else:
                db.query(HeadingEdit).filter_by(
                    project_id=project_id, heading_key=key
                ).delete(synchronize_session=False)
                if text is not None:
                    db.add(
                        HeadingEdit(
                            project_id=project_id,
                            heading_key=key,
                            edited_text=text,
                            edited_at=_now(),
                        )
                    )
        db.commit()
        return {"status": "ok", "unresolved": unresolved}
    finally:
        db.close()


@router.patch("/projects/{project_id}/quote-breaks")
def patch_quote_breaks(
    project_id: int,
    request: Request,
    data: dict[str, QuoteBreaksWrite | None],
) -> dict[str, Any]:
    """Set (or with ``null``, clear) the researcher's own paragraph breaks of the quotes named.

    The breaks are word positions in ``text``, the wording the researcher was
    looking at; the row keeps that wording's hash, so it stops showing if the
    wording changes later (``quote_breaks``). An empty list is a choice too: the
    researcher took every automatic break out. Answers ``unresolved`` as the
    other curation PATCHes do.
    """
    _check_delta_size(data)
    db = _get_db(request)
    try:
        _check_project(db, project_id)
        unresolved: list[str] = []
        for key, write in data.items():
            if write is not None and not quote_breaks.valid(write.breaks, write.text):
                raise HTTPException(status_code=422, detail="Breaks must fall between words")
            quote = _resolve_quote(db, project_id, key)
            if not quote:
                unresolved.append(key)
                continue
            db.query(QuoteBreak).filter_by(quote_id=quote.id).delete(synchronize_session=False)
            if write is not None:
                db.add(QuoteBreak(
                    quote_id=quote.id,
                    breaks=quote_breaks.encode(write.breaks),
                    source="researcher",
                    verify=quote_breaks.verify_of(write.text),
                    created_at=_now(),
                ))
        db.commit()
        return {"status": "ok", "unresolved": unresolved}
    finally:
        db.close()


# ---------------------------------------------------------------------------
# Tags (tags.js — user-defined tags)
# ---------------------------------------------------------------------------


@router.get("/projects/{project_id}/tags")
def get_tags(
    project_id: int,
    request: Request,
) -> dict[str, list[str]]:
    """Read user-defined tags: {quote-dom-id: ["tag1", ...]}."""
    db = _get_db(request)
    try:
        _check_project(db, project_id)

        quotes = db.query(Quote).filter_by(project_id=project_id).all()
        quote_by_id = {q.id: q for q in quotes}

        result: dict[str, list[str]] = {}
        for qt in db.query(QuoteTag).filter(QuoteTag.quote_id.in_(quote_by_id)).all():
            quote = quote_by_id.get(qt.quote_id)
            tag_def = db.get(TagDefinition, qt.tag_definition_id)
            if quote and tag_def:
                dom_id = _quote_dom_id(quote)
                if dom_id not in result:
                    result[dom_id] = []
                result[dom_id].append(tag_def.name)

        return result
    finally:
        db.close()


def _exclude_removed_autocode_tags(db: Session, removed: set[tuple[int, int]]) -> None:
    """A tag the researcher removed from a quote is their exclusion of it (review 1).

    For each (quote, tag) removed whose AutoCode proposal on that quote, for that tag, is
    accepted, the proposal becomes denied by the researcher: pinned, so no re-cut of the
    review's lines and no end-of-run top-up puts the tag back (D2), and counted as a
    rejection when rejections are counted (D4). A proposal for a tag not removed is not
    touched. Uncommitted: in the transaction that deleted the tags.
    """
    if not removed:
        return
    now = datetime.now(timezone.utc)
    for proposal in db.query(ProposedTag).filter(
        ProposedTag.quote_id.in_({quote_id for quote_id, _ in removed}),
        ProposedTag.status == "accepted",
    ):
        if (proposal.quote_id, proposal.tag_definition_id) in removed:
            proposal.status = "denied"
            proposal.decided_by = "researcher"
            proposal.reviewed_at = now


def _restore_readded_autocode_tags(db: Session, added: set[tuple[int, int]]) -> None:
    """A tag put back on a quote whose AutoCode proposal for it was excluded undoes the
    exclusion (D30): the proposal is accepted again, by the researcher, since putting a
    tag on a card is a person's act (D2). Undo of "remove tag" sends its add in a
    request of its own (``restoreTag``), after the removal's request marked the proposal
    denied; without this the tag came back and the exclusion stayed, so a re-cut could
    take it off again. Any source: a tag typed back by hand is the same decision.
    Uncommitted: in the transaction that added the tags.
    """
    if not added:
        return
    now = datetime.now(timezone.utc)
    for proposal in db.query(ProposedTag).filter(
        ProposedTag.quote_id.in_({quote_id for quote_id, _ in added}),
        ProposedTag.status == "denied",
    ):
        if (proposal.quote_id, proposal.tag_definition_id) in added:
            proposal.status = "accepted"
            proposal.decided_by = "researcher"
            proposal.reviewed_at = now


@router.put("/projects/{project_id}/tags")
def put_tags(
    project_id: int,
    request: Request,
    data: dict[str, list[str]],
) -> dict[str, str]:
    """Write user-defined tags: {quote-dom-id: ["tag1", ...]}."""
    db = _get_db(request)
    try:
        _check_project(db, project_id)

        # A typed name -> the tag it means (the researcher's own first, N146)
        tag_defs = _name_resolver(db)

        # Clear existing user tags for this project's quotes, then re-insert.
        # Snapshot provenance before delete so it survives the bulk-replace.
        quote_ids = _quote_ids_for_project(db, project_id)
        existing_sources: dict[tuple[int, int], str] = {}
        # The tags each quote already carries under each name, in the order the map GET
        # lists them: a round trip of that map (names only) keeps the very tags it came
        # from, including the machine's sentiment tags, which a typed name never resolves
        # to. A quote can carry two tags of one name (the researcher's "frustration"
        # beside the pipeline's), so each occurrence of the name consumes one row.
        existing_by_name: dict[tuple[int, str], list[int]] = {}
        if quote_ids:
            for qt, td_name in (
                db.query(QuoteTag, TagDefinition.name)
                .join(TagDefinition, TagDefinition.id == QuoteTag.tag_definition_id)
                .filter(QuoteTag.quote_id.in_(quote_ids))
                .order_by(QuoteTag.id)
                .all()
            ):
                existing_sources[(qt.quote_id, qt.tag_definition_id)] = qt.source
                existing_by_name.setdefault((qt.quote_id, tag_name_key(td_name)), []).append(
                    qt.tag_definition_id
                )
            db.query(QuoteTag).filter(QuoteTag.quote_id.in_(quote_ids)).delete(
                synchronize_session=False
            )

        uncategorised: CodebookGroup | None = None
        kept: set[tuple[int, int]] = set()
        resolved: set[int] = set()  # the quotes the body named and the server has

        for dom_id, tag_names in data.items():
            quote = _resolve_quote(db, project_id, dom_id)
            if not quote:
                continue
            resolved.add(quote.id)
            seen_td_ids: set[int] = set()
            for tag_name in tag_names:
                carried = existing_by_name.get((quote.id, tag_name_key(tag_name)))
                td_id = carried.pop(0) if carried else tag_defs.get(tag_name_key(tag_name))
                if td_id is None:
                    if uncategorised is None:
                        uncategorised = _get_or_create_uncategorised(db)
                    td = TagDefinition(name=nfc(tag_name), codebook_group_id=uncategorised.id)
                    db.add(td)
                    db.flush()
                    td_id = td.id
                    tag_defs[tag_name_key(tag_name)] = td_id
                if td_id not in seen_td_ids:
                    seen_td_ids.add(td_id)
                    kept.add((quote.id, td_id))
                    source = existing_sources.get((quote.id, td_id), "human")
                    db.add(QuoteTag(
                        quote_id=quote.id,
                        tag_definition_id=td_id,
                        source=source,
                    ))
                    # Freeze on first genuinely-human tag.  Match the pin
                    # predicate (importer._pinned_quote_ids) exactly: machine
                    # tags (autocode / codebook-builder / sentiment "pipeline")
                    # don't pin, AND a sentiment-framework tag never pins even
                    # when it carries source="human" — else the two drift.
                    if source == "human" and not _is_sentiment_tag(db, td_id):
                        _mint_pin(db, quote)

        # A tag the body no longer carries, on a quote the body named, was removed by the
        # researcher (review 1). A quote the body named by an id that no longer resolves
        # lost its tags to the whole-map replace, not to a researcher's judgement.
        _exclude_removed_autocode_tags(
            db, {pair for pair in set(existing_sources) - kept if pair[0] in resolved},
        )
        # A tag the body carries that the quote did not have was added (D30).
        _restore_readded_autocode_tags(db, kept - set(existing_sources))
        db.commit()
        return {"status": "ok"}
    finally:
        db.close()


@router.patch("/projects/{project_id}/tags")
def patch_tags(
    project_id: int,
    request: Request,
    data: dict[str, TagDelta],
) -> dict[str, Any]:
    """Add and remove tags on the quotes named, and touch nothing else.

    By name (``add`` / ``remove``) or by tag identity (``add_ids`` / ``remove_ids``, N146):
    two tags in a project can share a name, so a tag picked from a list or pointed at by a
    badge's × is named by its row. An ``add_ids`` entry this project has no tag for refuses
    the whole request (404, nothing written), so the client takes the change back rather
    than draw a tag that does not exist (an undo after the codebook was uninstalled).

    The SPA's write. ``PUT`` deletes every tag of the project and re-inserts
    the body, so it erased what the client didn't hold: AutoCode tags
    re-applied after new sessions (R1), the tags of quotes a speaker recode
    keeps off ``/quotes`` (R2), and a deleted tag still in the client's map
    came back under Uncategorised (R3). A delta names only what the gesture
    changed. An added name nobody has made yet is the new-tag path, as in
    ``put_tags``; a name already on the quote keeps its provenance. An add is
    human unless the delta says otherwise (an undo putting a removed tag back).
    """
    _check_delta_size(data)
    db = _get_db(request)
    try:
        _check_project(db, project_id)
        unresolved: list[str] = []  # quotes the server no longer has

        wanted = {i for delta in data.values() for i in delta.add_ids}
        if wanted - _known_tag_ids(db, list(wanted)):
            raise HTTPException(status_code=404, detail="Tag not found")

        tag_defs = _name_resolver(db)
        uncategorised: CodebookGroup | None = None
        removed: set[tuple[int, int]] = set()  # (quote, tag) taken off by this request
        added: set[tuple[int, int]] = set()  # (quote, tag) put on by this request

        for dom_id, delta in data.items():
            quote = _resolve_quote(db, project_id, dom_id)
            if not quote:
                unresolved.append(dom_id)
                continue
            if delta.remove or delta.remove_ids:
                # By id takes only the tag pointed at. By name (a caller that holds
                # no id: a tag typed since the last read) it takes every same-named
                # definition on the quote EXCEPT the machine's sentiment tag, which a
                # typed name never means (``_name_resolver``) and so cannot be pointing
                # at: a typed "frustration" sits beside the pipeline's, and its × must
                # not take both.
                names = {tag_name_key(n) for n in delta.remove}
                ids = set(delta.remove_ids)
                # Plain values, not rows: a row held here stays in the identity map,
                # and a tag put back in the same request then collides with it.
                gone = [
                    (qt_id, qt_quote_id, qt_td_id)
                    for qt_id, qt_quote_id, qt_td_id, td_name, fw in db.query(
                        QuoteTag.id, QuoteTag.quote_id, QuoteTag.tag_definition_id,
                        TagDefinition.name, CodebookGroup.framework_id,
                    )
                    .join(TagDefinition, TagDefinition.id == QuoteTag.tag_definition_id)
                    .join(CodebookGroup, CodebookGroup.id == TagDefinition.codebook_group_id)
                    .filter(QuoteTag.quote_id == quote.id)
                    .all()
                    if (tag_name_key(td_name) in names and fw != "sentiment")
                    or qt_td_id in ids
                ]
                if gone:
                    removed.update((quote_id, td_id) for _, quote_id, td_id in gone)
                    db.query(QuoteTag).filter(QuoteTag.id.in_([g[0] for g in gone])).delete(
                        synchronize_session=False
                    )
            add_td_ids: list[int] = sorted(_known_tag_ids(db, delta.add_ids))
            for tag_name in delta.add:
                td_id = tag_defs.get(tag_name_key(tag_name))
                if td_id is None:
                    if uncategorised is None:
                        uncategorised = _get_or_create_uncategorised(db)
                    td = TagDefinition(name=nfc(tag_name), codebook_group_id=uncategorised.id)
                    db.add(td)
                    db.flush()
                    td_id = td.id
                    tag_defs[tag_name_key(tag_name)] = td_id
                add_td_ids.append(td_id)
            for td_id in add_td_ids:
                # Taken off and put back in one request is not a removal.
                removed.discard((quote.id, td_id))
                added.add((quote.id, td_id))
                if db.query(QuoteTag).filter_by(
                    quote_id=quote.id, tag_definition_id=td_id
                ).first():
                    continue
                db.add(QuoteTag(quote_id=quote.id, tag_definition_id=td_id, source=delta.source))
                # The pin predicate, as in put_tags.
                if delta.source == "human" and not _is_sentiment_tag(db, td_id):
                    _mint_pin(db, quote)

        # Removed on a quote card: the researcher's exclusion, so no re-cut brings it back.
        _exclude_removed_autocode_tags(db, removed)
        # Put back on a quote card, in this request or after one that removed it (Undo):
        # the exclusion is undone (D30).
        _restore_readded_autocode_tags(db, added - removed)
        db.commit()
        return {"status": "ok", "unresolved": unresolved}
    finally:
        db.close()


# ---------------------------------------------------------------------------
# Hidden (hidden.js)
# ---------------------------------------------------------------------------


@router.get("/projects/{project_id}/hidden")
def get_hidden(
    project_id: int,
    request: Request,
) -> dict[str, bool]:
    """Read hidden quote IDs: {quote-dom-id: true}."""
    db = _get_db(request)
    try:
        _check_project(db, project_id)

        quotes = db.query(Quote).filter_by(project_id=project_id).all()
        quote_by_id = {q.id: q for q in quotes}

        result: dict[str, bool] = {}
        for qs in db.query(QuoteState).filter(
            QuoteState.quote_id.in_(quote_by_id),
            QuoteState.is_hidden.is_(True),
        ).all():
            quote = quote_by_id.get(qs.quote_id)
            if quote:
                result[_quote_dom_id(quote)] = True

        return result
    finally:
        db.close()


@router.put("/projects/{project_id}/hidden")
def put_hidden(
    project_id: int,
    request: Request,
    data: dict[str, bool],
) -> dict[str, str]:
    """Write hidden quote state: {quote-dom-id: true}."""
    db = _get_db(request)
    try:
        _check_project(db, project_id)

        # Resolve which quotes should be hidden
        hidden_db_ids: set[int] = set()
        for dom_id, is_hidden in data.items():
            if not is_hidden:
                continue
            quote = _resolve_quote(db, project_id, dom_id)
            if quote:
                hidden_db_ids.add(quote.id)

        # Update or create QuoteState rows for all project quotes
        restored = False
        for qid in _quote_ids_for_project(db, project_id):
            qs = db.query(QuoteState).filter_by(quote_id=qid).first()
            should_hide = qid in hidden_db_ids
            if qs:
                restored = restored or (qs.is_hidden and not should_hide)
                qs.is_hidden = should_hide
                qs.hidden_at = _now() if should_hide else None
            elif should_hide:
                db.add(QuoteState(quote_id=qid, is_hidden=True, hidden_at=_now()))

        db.commit()
        if restored:
            note_quotes_counting(request.app, project_id)  # a quote counts again
        return {"status": "ok"}
    finally:
        db.close()


@router.patch("/projects/{project_id}/hidden")
def patch_hidden(
    project_id: int,
    request: Request,
    data: dict[str, bool],
) -> dict[str, Any]:
    """Hide (``true``) or restore (``false``) the quotes named, and no others.

    The SPA's write; ``PUT`` resets every project quote, including the ones a
    speaker recode keeps off ``/quotes`` (R2).
    """
    _check_delta_size(data)
    db = _get_db(request)
    try:
        _check_project(db, project_id)
        unresolved: list[str] = []  # quotes the server no longer has
        restored = False  # a hidden quote that counts again
        for dom_id, is_hidden in data.items():
            quote = _resolve_quote(db, project_id, dom_id)
            if not quote:
                unresolved.append(dom_id)
                continue
            if is_hidden:
                qs: QuoteState | None = _quote_state(db, quote.id)
            else:
                qs = db.query(QuoteState).filter_by(quote_id=quote.id).first()
            if qs:
                restored = restored or (qs.is_hidden and not is_hidden)
                qs.is_hidden = is_hidden
                qs.hidden_at = _now() if is_hidden else None
        db.commit()
        # A quote that counts again is owed to every codebook that never sent it
        # (ruling 4): the codebooks that will code it are named, so the page can
        # look for the catch-up and show its tags when it ends.
        answer = _answer_ok(note_quotes_counting(request.app, project_id) if restored else [])
        answer["unresolved"] = unresolved
        return answer
    finally:
        db.close()


# ---------------------------------------------------------------------------
# Starred (starred.js)
# ---------------------------------------------------------------------------


@router.get("/projects/{project_id}/starred")
def get_starred(
    project_id: int,
    request: Request,
) -> dict[str, bool]:
    """Read starred quote IDs: {quote-dom-id: true}."""
    db = _get_db(request)
    try:
        _check_project(db, project_id)

        quotes = db.query(Quote).filter_by(project_id=project_id).all()
        quote_by_id = {q.id: q for q in quotes}

        result: dict[str, bool] = {}
        for qs in db.query(QuoteState).filter(
            QuoteState.quote_id.in_(quote_by_id),
            QuoteState.is_starred.is_(True),
        ).all():
            quote = quote_by_id.get(qs.quote_id)
            if quote:
                result[_quote_dom_id(quote)] = True

        return result
    finally:
        db.close()


@router.put("/projects/{project_id}/starred")
def put_starred(
    project_id: int,
    request: Request,
    data: dict[str, bool],
) -> dict[str, str]:
    """Write starred quote state: {quote-dom-id: true}."""
    db = _get_db(request)
    try:
        _check_project(db, project_id)

        starred_db_ids: set[int] = set()
        for dom_id, is_starred in data.items():
            if not is_starred:
                continue
            quote = _resolve_quote(db, project_id, dom_id)
            if quote:
                starred_db_ids.add(quote.id)

        for qid in _quote_ids_for_project(db, project_id):
            qs = db.query(QuoteState).filter_by(quote_id=qid).first()
            should_star = qid in starred_db_ids
            if qs:
                qs.is_starred = should_star
                qs.starred_at = _now() if should_star else None
            elif should_star:
                db.add(QuoteState(quote_id=qid, is_starred=True, starred_at=_now()))
            if should_star:
                quote = db.get(Quote, qid)
                if quote:
                    _mint_pin(db, quote)  # freeze on first human touch

        db.commit()
        return {"status": "ok"}
    finally:
        db.close()


@router.patch("/projects/{project_id}/starred")
def patch_starred(
    project_id: int,
    request: Request,
    data: dict[str, bool],
) -> dict[str, Any]:
    """Star (``true``) or unstar (``false``) the quotes named, and no others.

    The SPA's write; ``PUT`` resets every project quote, including the ones a
    speaker recode keeps off ``/quotes`` (R2).
    """
    _check_delta_size(data)
    db = _get_db(request)
    try:
        _check_project(db, project_id)
        unresolved: list[str] = []  # quotes the server no longer has
        for dom_id, is_starred in data.items():
            quote = _resolve_quote(db, project_id, dom_id)
            if not quote:
                unresolved.append(dom_id)
                continue
            if is_starred:
                qs: QuoteState | None = _quote_state(db, quote.id)
            else:
                qs = db.query(QuoteState).filter_by(quote_id=quote.id).first()
            if qs:
                qs.is_starred = is_starred
                qs.starred_at = _now() if is_starred else None
            if is_starred:
                _mint_pin(db, quote)  # freeze on first human touch
        db.commit()
        return {"status": "ok", "unresolved": unresolved}
    finally:
        db.close()


# ---------------------------------------------------------------------------
# Manual re-assignment (Phase 0) — move quote(s) into a section or theme
# ---------------------------------------------------------------------------


class ReassignRequest(BaseModel):
    """Move one or more quotes into a single section or theme.

    ``quotes`` are DOM ids (``q-p1-123``); ``target_kind`` selects the axis
    (sections and themes are independent groupings); ``target_id`` is the
    durable ``cluster_id`` / ``theme_id`` the quotes API already exposes.
    """

    quotes: list[str]
    target_kind: Literal["section", "theme"]
    target_id: int


@router.post("/projects/{project_id}/reassign")
def reassign_quotes(
    project_id: int,
    request: Request,
    data: ReassignRequest,
) -> dict[str, object]:
    """Re-file quote(s) into a section/theme as a *researcher* placement.

    The researcher is the analyst; the machine's grouping is a draft.  A move
    (a) removes the quote's existing join **on that axis** (quote exclusivity —
    one section join, one theme join) and (b) creates a fresh join marked
    ``assigned_by="researcher"``.  Researcher joins survive every re-import for
    free (the importer rebuild deletes only ``pipeline`` joins and never re-adds
    a competing one for a researcher-owned quote), so the placement sticks.

    Moving also **freezes** the quote (mints its durable id + frozen form) —
    committing a placement is human investment, so a later run that stops
    emitting the quote can't clean it up as stale.  The pin predicate's
    placement arm keeps the two in step.
    """
    db = _get_db(request)
    try:
        _check_project(db, project_id)

        # Validate the target exists and belongs to this project.
        target: ScreenCluster | ThemeGroup | None
        if data.target_kind == "section":
            target = db.get(ScreenCluster, data.target_id)
        else:
            target = db.get(ThemeGroup, data.target_id)
        if target is None or target.project_id != project_id:
            raise HTTPException(status_code=404, detail="Target group not found")

        moved: list[str] = []
        for dom_id in data.quotes:
            quote = _resolve_quote(db, project_id, dom_id)
            if quote is None:
                continue  # unknown quote id — skip, don't fail the batch
            if data.target_kind == "section":
                db.query(ClusterQuote).filter_by(quote_id=quote.id).delete(
                    synchronize_session="fetch"
                )
                db.add(
                    ClusterQuote(
                        cluster_id=data.target_id,
                        quote_id=quote.id,
                        assigned_by="researcher",
                    )
                )
            else:
                db.query(ThemeQuote).filter_by(quote_id=quote.id).delete(
                    synchronize_session="fetch"
                )
                db.add(
                    ThemeQuote(
                        theme_id=data.target_id,
                        quote_id=quote.id,
                        assigned_by="researcher",
                    )
                )
            _mint_pin(db, quote)  # a committed placement is human investment
            moved.append(dom_id)

        db.commit()
        return {"status": "ok", "moved": moved}
    finally:
        db.close()


# ---------------------------------------------------------------------------
# Deleted badges (tags.js — AI badge deletions)
# ---------------------------------------------------------------------------


@router.get("/projects/{project_id}/deleted-badges")
def get_deleted_badges(
    project_id: int,
    request: Request,
) -> dict[str, list[str]]:
    """Read deleted AI badges: {quote-dom-id: ["sentiment", ...]}."""
    db = _get_db(request)
    try:
        _check_project(db, project_id)

        quotes = db.query(Quote).filter_by(project_id=project_id).all()
        quote_by_id = {q.id: q for q in quotes}

        result: dict[str, list[str]] = {}
        for badge in db.query(DeletedBadge).filter(
            DeletedBadge.quote_id.in_(quote_by_id),
        ).all():
            quote = quote_by_id.get(badge.quote_id)
            if quote:
                dom_id = _quote_dom_id(quote)
                if dom_id not in result:
                    result[dom_id] = []
                result[dom_id].append(badge.sentiment)

        return result
    finally:
        db.close()


@router.put("/projects/{project_id}/deleted-badges")
def put_deleted_badges(
    project_id: int,
    request: Request,
    data: dict[str, list[str]],
) -> dict[str, str]:
    """Write deleted AI badges: {quote-dom-id: ["sentiment", ...]}."""
    db = _get_db(request)
    try:
        _check_project(db, project_id)

        # Clear existing deleted badges for this project's quotes
        quote_ids = _quote_ids_for_project(db, project_id)
        if quote_ids:
            db.query(DeletedBadge).filter(
                DeletedBadge.quote_id.in_(quote_ids)
            ).delete(synchronize_session=False)

        for dom_id, sentiments in data.items():
            quote = _resolve_quote(db, project_id, dom_id)
            if not quote:
                continue
            seen_sentiments: set[str] = set()
            for sentiment in sentiments:
                if sentiment not in seen_sentiments:
                    seen_sentiments.add(sentiment)
                    db.add(
                        DeletedBadge(
                            quote_id=quote.id, sentiment=sentiment, deleted_at=_now()
                        )
                    )

        db.commit()
        return {"status": "ok"}
    finally:
        db.close()


@router.patch("/projects/{project_id}/deleted-badges")
def patch_deleted_badges(
    project_id: int,
    request: Request,
    data: dict[str, BadgeDelta],
) -> dict[str, Any]:
    """Delete (``add``) or restore (``remove``) sentiment badges on the quotes named.

    The SPA's write; ``PUT`` clears every project quote's deleted badges, so
    the transcript margin's one-quote body wiped all the others.
    """
    _check_delta_size(data)
    db = _get_db(request)
    try:
        _check_project(db, project_id)
        unresolved: list[str] = []  # quotes the server no longer has
        for dom_id, delta in data.items():
            quote = _resolve_quote(db, project_id, dom_id)
            if not quote:
                unresolved.append(dom_id)
                continue
            if delta.remove:
                db.query(DeletedBadge).filter(
                    DeletedBadge.quote_id == quote.id,
                    DeletedBadge.sentiment.in_(delta.remove),
                ).delete(synchronize_session=False)
            for sentiment in delta.add:
                if not db.query(DeletedBadge).filter_by(
                    quote_id=quote.id, sentiment=sentiment
                ).first():
                    db.add(
                        DeletedBadge(
                            quote_id=quote.id, sentiment=sentiment, deleted_at=_now()
                        )
                    )
        db.commit()
        return {"status": "ok", "unresolved": unresolved}
    finally:
        db.close()


# ---------------------------------------------------------------------------
# Hidden tag groups (eye toggle — badge visibility on quote cards)
# ---------------------------------------------------------------------------


@router.get("/projects/{project_id}/hidden-tag-groups")
def get_hidden_tag_groups(
    project_id: int,
    request: Request,
) -> list[str]:
    """Read hidden tag group names (eye toggle state)."""
    db = _get_db(request)
    try:
        _check_project(db, project_id)
        rows = (
            db.query(HiddenTagGroup)
            .filter_by(project_id=project_id)
            .all()
        )
        return [r.group_name for r in rows]
    finally:
        db.close()


@router.put("/projects/{project_id}/hidden-tag-groups")
def put_hidden_tag_groups(
    project_id: int,
    request: Request,
    data: list[str],
) -> dict[str, str]:
    """Write hidden tag group names (full replacement)."""
    db = _get_db(request)
    try:
        _check_project(db, project_id)
        # Delete all existing rows
        db.query(HiddenTagGroup).filter_by(project_id=project_id).delete(
            synchronize_session=False
        )
        # Insert new set (deduplicated)
        seen: set[str] = set()
        for name in data:
            if name not in seen:
                seen.add(name)
                db.add(
                    HiddenTagGroup(
                        project_id=project_id,
                        group_name=name,
                        hidden_at=_now(),
                    )
                )
        db.commit()
        return {"status": "ok"}
    finally:
        db.close()


@router.patch("/projects/{project_id}/hidden-tag-groups")
def patch_hidden_tag_groups(
    project_id: int,
    request: Request,
    data: dict[_TagName, bool],
) -> dict[str, Any]:
    """Hide (``true``) or show (``false``) the groups named, and no others.

    The SPA's write. ``PUT`` replaces the whole set, so an eye clicked before the
    client's first read landed, or after a failed one, erased every other group
    hidden on the server. Groups are names, not rows, so nothing is unresolved;
    the answer keeps the curation PATCH's shape.
    """
    _check_delta_size(data)
    db = _get_db(request)
    try:
        _check_project(db, project_id)
        for name, hidden in data.items():
            if hidden:
                # Insert-or-ignore: a second client hiding the same group at once
                # would otherwise hit the unique index and be refused.
                db.execute(
                    sqlite_insert(HiddenTagGroup)
                    .values(project_id=project_id, group_name=name, hidden_at=_now())
                    .on_conflict_do_nothing(index_elements=["project_id", "group_name"])
                )
            else:
                db.query(HiddenTagGroup).filter_by(
                    project_id=project_id, group_name=name
                ).delete(synchronize_session=False)
        db.commit()
        return {"status": "ok", "unresolved": []}
    finally:
        db.close()


@router.get("/projects/{project_id}/framework-states")
def get_framework_states(
    project_id: int,
    request: Request,
) -> dict[str, bool]:
    """Read per-framework enable/disable state (the codebook switch).

    Returns only frameworks with an explicit stored opinion; any framework not in
    the map is enabled (the default). Drives the codebook-lens fold, the report-wide
    badge hide, the tags-sidebar/autocomplete drop, AND the re-apply gate
    (design-codebook-state-model.md §8 — "off means off").
    """
    db = _get_db(request)
    try:
        _check_project(db, project_id)
        rows = (
            db.query(ProjectFrameworkState)
            .filter_by(project_id=project_id)
            .all()
        )
        return {r.framework_id: r.enabled for r in rows}
    finally:
        db.close()


# Strong references to in-flight catch-up tasks (see _schedule_catch_up).
_CATCH_UP_TASKS: set[Any] = set()
# The live re-apply task per (project, framework), which _start_catch_ups asks
# before starting another. The same dict as autocode's: a finished run's
# re-apply registers there too, so no catch-up starts over a run's re-apply,
# and a run's re-apply waits for a live catch-up (R12 wave 6).
_CATCH_UP_IN_FLIGHT = _REAPPLY_IN_FLIGHT


def _schedule_catch_up(
    request: Request, project_id: int, framework_id: str
) -> None:
    """Fire one delta re-apply for a just-re-enabled framework (best-effort).

    A framework flipped disabled → enabled catches up on the sessions it owes:
    those added while it was off, and any a failed pass left
    (design-codebook-state-model.md §4a). Reuses the same non-clobbering delta the
    ``run_completed`` path uses, scoped to this one framework; a safe no-op when it
    was never applied or owes nothing. Fire-and-forget — never
    blocks or fails the PUT.
    """
    launch_catch_up(request.app, project_id, framework_id)


def launch_catch_up(app: Any, project_id: int, framework_id: str) -> None:
    """Start the delta re-apply task for ``framework_id`` and register it as the
    one coding it. Shared by the switch-on catch-up and the one a quote counting
    again schedules (``autocode_catch_up``). The caller has set the job "running"
    (``_start_catch_ups``)."""
    import asyncio
    import logging

    from bristlenose.config import load_settings
    from bristlenose.server.autocode import reapply_to_new_quotes

    logger = logging.getLogger(__name__)
    db_factory = app.state.db_factory
    settings = getattr(app.state, "settings", None) or load_settings()

    async def _run() -> None:
        try:
            n = await reapply_to_new_quotes(
                db_factory, project_id, framework_id, settings, track_status=True
            )
            logger.info(
                "catch-up re-apply on enable | framework=%s | new_tags=%d",
                framework_id,
                n,
            )
        except Exception:
            logger.exception(
                "catch-up re-apply on enable failed | framework=%s", framework_id
            )
        finally:
            # A catch-up asks for no rebuild of its own (D31). While it codes, an apply
            # that ends leaves its rebuild to the last pass, which may be this one
            # (D21): started as its own task, not run here.
            await coding_ended(app, project_id, snapshot_source=None)

    # Hold a strong reference: the event loop only weakly references a bare task, so
    # a suspended one can be GC'd mid-flight — which here would skip its finally and
    # strand the job "running". Discard on completion.
    task = asyncio.create_task(_run())
    coding_started(project_id, task)
    _CATCH_UP_TASKS.add(task)
    task.add_done_callback(_CATCH_UP_TASKS.discard)
    register_reapply(project_id, framework_id, task)


def _start_catch_ups(
    db: Session, project_id: int, framework_ids: list[str]
) -> list[str]:
    """Of the re-enabled frameworks, pick the ones with a real catch-up to run and
    mark their job "running" now.

    A framework catches up only if it has an applied job AND it owes at least one
    quote (one that counts and is not on the job's register of sent quotes; §4a). Setting the
    job "running" here — synchronously, before the async delta starts — means the
    frontend activity chip's first poll already sees "running", closing the race
    where it would otherwise see the stale "completed" and resolve instantly. A
    catch-up whose task is still live (off and on again while it codes), or a
    codebook a finished run's re-apply is coding, is not started again; a row left
    "running" with no task behind it is started again. Zeroes the catch-up's own
    counts, which the chip reads. Cheap: two indexed queries per framework, no LLM.
    """
    from bristlenose.server.autocode import owed_quotes
    from bristlenose.server.models import AutoCodeJob

    started: list[str] = []
    for fid in framework_ids:
        job = (
            db.query(AutoCodeJob)
            .filter_by(project_id=project_id, framework_id=fid)
            .first()
        )
        if job is None or job.completed_at is None:
            continue  # never applied → nothing to catch up
        if live_reapply(project_id, fid) is not None:
            # A re-apply still coding this delta: a catch-up (the switch went off
            # and on while it ran), whose chip is already up and resolves when it
            # ends, or a finished run's, which codes these sessions without one.
            # A second would code the same sessions again on the same job. One
            # gap (RE#66, open): a run's re-apply skips the batches it reaches
            # while the switch is off, so an off-and-on during it leaves those
            # owed until the next run or switch-on.
            continue
        if not owed_quotes(db, job):
            continue  # nothing owed → silent no-op
        job.status = "running"
        job.started_at = _now()
        job.catch_up_total = 0
        job.catch_up_processed = 0
        started.append(fid)
    if started:
        db.commit()
    return started


@router.put("/projects/{project_id}/framework-states")
async def put_framework_states(
    project_id: int,
    request: Request,
    data: dict[str, bool],
) -> dict[str, object]:
    """Write per-framework enable/disable state (full replacement).

    Mirrors the other data endpoints: PUT replaces the entire stored map. Absence
    means enabled, so a re-enabled framework may be sent as ``true`` or simply
    omitted — both restore the default.

    Enable is functional ("off means off", design-codebook-state-model.md §8): a
    framework flipped disabled → enabled fires one **catch-up delta** — coding just
    the sessions added while it was off, at its stored cutoff. Disabling stops that
    maintenance; work already done is always kept.
    """
    db = _get_db(request)
    catch_up: list[str] = []
    try:
        _check_project(db, project_id)
        # Frameworks explicitly OFF before this write (enabled=False rows).
        was_disabled = {
            r.framework_id
            for r in db.query(ProjectFrameworkState)
            .filter_by(project_id=project_id, enabled=False)
            .all()
        }
        db.query(ProjectFrameworkState).filter_by(project_id=project_id).delete(
            synchronize_session=False
        )
        seen: set[str] = set()
        for framework_id, enabled in data.items():
            if framework_id in seen:
                continue
            seen.add(framework_id)
            db.add(
                ProjectFrameworkState(
                    project_id=project_id,
                    framework_id=framework_id,
                    enabled=enabled,
                    updated_at=_now(),
                )
            )
        # ON → OFF stops a first apply that is still coding (owner, 24 Nov 2026), as
        # its Stop does: the job reads "cancelled" and the run halts before its next
        # batch, keeping what it coded, and the slot offers AutoCode again to resume.
        # A catch-up (an applied job) needs nothing here: it re-reads the switch
        # before every batch and stops by itself.
        from bristlenose.server.models import AutoCodeJob

        switched_off = [
            fw for fw, enabled in data.items() if not enabled and fw not in was_disabled
        ]
        if switched_off:
            db.query(AutoCodeJob).filter(
                AutoCodeJob.project_id == project_id,
                AutoCodeJob.framework_id.in_(switched_off),
                AutoCodeJob.status.in_(("pending", "running")),
                AutoCodeJob.completed_at.is_(None),
            ).update({AutoCodeJob.status: "cancelled"}, synchronize_session=False)
        db.commit()
        # OFF → ON transition: was explicitly disabled, now enabled (sent true or
        # omitted → default enabled). Of those, only the ones owing sessions to
        # code get a catch-up (job marked "running" synchronously so the chip catches
        # it); the rest are silent no-ops.
        reenabled = [fw for fw in was_disabled if data.get(fw, True)]
        catch_up = _start_catch_ups(db, project_id, reenabled)
    finally:
        db.close()

    for framework_id in catch_up:
        _schedule_catch_up(request, project_id, framework_id)
    return {"status": "ok", "catchUp": catch_up}


# ---------------------------------------------------------------------------
# Agent settings: the researcher-wide Anonymise, as the agent surface reads it.
# One switch for exports and agents (docs/design-user-preferences.md); the
# study's own `projects.mcp_anonymise` is no longer read or written here. No
# client calls these today; they keep their wire shape until the removals slice.
# ---------------------------------------------------------------------------


class AgentSettings(BaseModel):
    anonymise: bool


@router.get("/projects/{project_id}/agent-settings")
def get_agent_settings(project_id: int, request: Request) -> dict[str, bool]:
    """Whether connected agents get codes in place of names."""
    from bristlenose.preferences import resolve_anonymise

    db = _get_db(request)
    try:
        _check_project(db, project_id)
        return {"anonymise": resolve_anonymise()}
    finally:
        db.close()


@router.put("/projects/{project_id}/agent-settings")
def put_agent_settings(
    project_id: int, data: AgentSettings, request: Request
) -> dict[str, str]:
    """Store the researcher-wide Anonymise. Every serve on the machine reads it on
    its next call, no restart. Refused on a serve the Mac hosts, whose truth is the
    app's own setting, and on a preferences file that cannot be saved over."""
    import os

    from bristlenose.preferences import (
        PreferencesNotWritableError,
        carrier_overrides_file,
        write_preference,
    )

    db = _get_db(request)
    try:
        _check_project(db, project_id)
    finally:
        db.close()
    if os.environ.get("_BRISTLENOSE_HOSTED_BY_DESKTOP") == "1":
        raise HTTPException(status_code=409, detail="Anonymise is set in the app's Settings")
    if carrier_overrides_file():
        raise HTTPException(status_code=409, detail="BRISTLENOSE_MCP_ANONYMISE is set where this server started, and it decides Anonymise")
    try:
        write_preference("anonymise", data.anonymise)
    except PreferencesNotWritableError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None
    return {"status": "ok"}
