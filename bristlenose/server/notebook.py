"""Notebook storage: the write paths, attaching and pinning (docs/design-notebook.md §4).

Three ways to write, and nothing else touches the tables:

1. :func:`create_block`, the only creator of evidence. It checks the reference
   belongs to this study and this analysis, mints the block id, and either
   appends the block to the document (an add from another lens) or leaves it
   detached for the editor to place (an add from inside the editor).
2. :func:`remove_block`, a removal from outside the editor (the Quotes card's
   toggle, the outline's ×): it removes the node and detaches the row.
3. :func:`save`, the editor's save. It never re-checks an existing block's
   reference, so a block whose quote has gone saves like any other; it drops a
   block id that has no row, rather than refusing the save.

**Locking.** Every write path's first statement is a write (the insert-or-ignore
of the notebook row), so under WAL the transaction takes the write lock before it
reads anything. A read first and a write after would fail at once with
``SQLITE_BUSY_SNAPSHOT`` when another connection committed in between, and
``busy_timeout`` does not help with that (§4.3).

**Pinning.** :func:`set_attached` is the one place a block is attached or
detached, and attaching a quote mints its pin (``_mint_pin``). The importer's
fifth pin arm counts attached quote rows, so the mint and the arm can never part.
"""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import or_, update
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from bristlenose.server import notebook_schema as schema
from bristlenose.server.grounding import RefIn, resolve_refs, signal_cards
from bristlenose.server.models import (
    Notebook,
    NotebookBlock,
    Project,
    ProjectCodebookGroup,
    Quote,
    QuoteState,
    TagDefinition,
)

LEASE_SECONDS = 60

DETACHED_TTL_DAYS = 30
_MAX_REF_BYTES = 1024


class NotebookConflictError(Exception):
    """A write refused because something else changed first (HTTP 409).

    ``reason`` is one of ``revision_conflict``, ``notebook_replaced``,
    ``lease_held`` and ``already_in_notebook``; ``payload`` is what the client
    needs to recover.
    """

    def __init__(self, reason: str, payload: dict[str, Any] | None = None) -> None:
        super().__init__(reason)
        self.reason = reason
        self.payload = payload or {}


class NotebookRefusedError(Exception):
    """A reference or a field that cannot be stored (HTTP 422 or 404)."""

    def __init__(self, status: int, reason: str, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.reason = reason
        self.message = message



#: A block's own version of the card it shows (owner, 8 Dec 2026;
#: docs/design-notebook-editing-generated.md §0, §6): the researcher's words in
#: place of generated ones (``text``, by field id) and the pieces they removed
#: (``hidden``, by piece id). Generic on purpose: each kind of card names its
#: own ids (a signal card: ``finding``, ``claim``, ``rest``, ``b:<assertion>``,
#: ``q:<quote>``, ``chip``, ``headline``, ``footer``), so the next kind (a
#: discussion item) needs no new storage. Only the renderer knows what an id means.
_CARD_KEYS = frozenset({"text", "hidden"})
_CARD_ID_CHARS = frozenset("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789:_.-")
_CARD_MAX_IDS = 256


def _card_id(value: Any, where: str) -> str:
    if not isinstance(value, str) or not 0 < len(value) <= 96 or not set(value) <= _CARD_ID_CHARS:
        raise schema.NotebookInvalidError(where, "bad piece id")
    return value


def _card_text(value: Any, where: str) -> str:
    lim = schema.limits()["title_note_chars"]
    if (
        not isinstance(value, str)
        or len(value) > lim
        or schema.has_lone_surrogate(value)
        or "\x00" in value
    ):
        raise schema.NotebookInvalidError(where, "too long or not text")
    return value


def normalise_card(value: Any, where: str) -> str | None:
    """A block's own version of its card, as stored: canonical JSON, or None
    for "as generated". Refuses anything but ``text`` (piece id to plain text)
    and ``hidden`` (piece ids)."""
    if value is None:
        return None
    if not isinstance(value, dict):
        raise schema.NotebookInvalidError(where, "not an object")
    unknown = set(value) - _CARD_KEYS
    if unknown:
        raise schema.NotebookInvalidError(where, f"unknown key {sorted(unknown)[0]!r}")
    out: dict[str, Any] = {}
    text = value.get("text")
    if text is not None:
        if not isinstance(text, dict) or len(text) > _CARD_MAX_IDS:
            raise schema.NotebookInvalidError(f"{where}.text", "not an object of words")
        # Blank words are no edit: the piece reads as generated (as the editor
        # treats them; a stored "" would draw an empty piece no one can click into).
        kept = {
            _card_id(k, f"{where}.text"): _card_text(v, f"{where}.text.{k}")
            for k, v in text.items()
            if v is not None and (not isinstance(v, str) or v.strip())
        }
        if kept:
            out["text"] = kept
    hidden = value.get("hidden")
    if hidden is not None:
        if not isinstance(hidden, list) or len(hidden) > _CARD_MAX_IDS:
            raise schema.NotebookInvalidError(f"{where}.hidden", "not a list of pieces")
        names = {_card_id(h, f"{where}.hidden") for h in hidden}
        if names:
            out["hidden"] = sorted(names)
    return json.dumps(out, sort_keys=True, ensure_ascii=False) if out else None


def card_out(row: NotebookBlock) -> dict[str, Any] | None:
    """The block's stored card, as the editor and the outputs read it."""
    return _loads(row.card) if row.card else None


def _now() -> datetime:
    """Naive UTC, as every other timestamp in the database is stored."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _dump(doc: dict[str, Any]) -> str:
    return json.dumps(doc, ensure_ascii=False, separators=(",", ":"))


# ---------------------------------------------------------------------------
# The row, the lock, the claim
# ---------------------------------------------------------------------------


def _lock(db: Session, project_id: int) -> None:
    """Make sure the notebook row exists, as the transaction's first statement.

    An insert takes the write lock even when it inserts nothing, so everything
    the caller reads after this sees the latest committed state.
    """
    db.execute(
        sqlite_insert(Notebook)
        .values(
            project_id=project_id,
            doc=_dump(schema.empty_doc()),
            schema_version=schema.schema_version(),
            revision=0,
            lineage=uuid.uuid4().hex,
            removed_notice=0,
            updated_at=_now(),
        )
        .on_conflict_do_nothing(index_elements=["project_id"])
    )


def _row(db: Session, project_id: int) -> Notebook:
    return db.query(Notebook).filter_by(project_id=project_id).one()


def _claim(
    db: Session,
    project_id: int,
    *,
    base_revision: int | None = None,
    lineage: str | None = None,
    client: str | None = None,
) -> Notebook:
    """Bump the revision if the caller's view is current; else raise the reason.

    One conditional UPDATE, never a read then a write, so two writers racing
    cannot both pass.
    """
    now = _now()
    conds: list[Any] = [Notebook.project_id == project_id]
    values: dict[Any, Any] = {Notebook.revision: Notebook.revision + 1, Notebook.updated_at: now}
    if base_revision is not None:
        conds.append(Notebook.revision == base_revision)
    if lineage is not None:
        conds.append(Notebook.lineage == lineage)
    if client is not None:
        conds.append(
            or_(
                Notebook.lease_holder.is_(None),
                Notebook.lease_holder == client,
                Notebook.lease_expires < now,
            )
        )
        values[Notebook.lease_holder] = client
        values[Notebook.lease_expires] = now + timedelta(seconds=LEASE_SECONDS)
    result = db.execute(update(Notebook).where(*conds).values(values))
    if result.rowcount == 0:  # type: ignore[attr-defined]
        current = _row(db, project_id)
        if lineage is not None and current.lineage != lineage:
            raise NotebookConflictError("notebook_replaced", {"lineage": current.lineage})
        if base_revision is not None and current.revision != base_revision:
            raise NotebookConflictError(
                "revision_conflict",
                {"revision": current.revision, "lineage": current.lineage},
            )
        raise NotebookConflictError("lease_held", {"revision": current.revision})
    nb = _row(db, project_id)
    db.refresh(nb)
    return nb


# ---------------------------------------------------------------------------
# Attach and pin
# ---------------------------------------------------------------------------


def set_attached(db: Session, row: NotebookBlock, attached: bool) -> None:
    """Attach or detach a block: the only place either happens.

    Attaching a quote block pins its quote (``_mint_pin``), so a block the
    document holds is always backed by a pin the importer's fifth arm sees.
    """
    from bristlenose.server.routes.data import _mint_pin

    row.attached = attached
    row.detached_at = None if attached else _now()
    if attached and row.quote_id is not None:
        quote = db.get(Quote, row.quote_id)
        if quote is not None:
            _mint_pin(db, quote)


def _attached_sibling(db: Session, row: NotebookBlock) -> NotebookBlock | None:
    """Another attached block for the same quote in this notebook, if any."""
    if row.quote_id is None:
        return None
    return (
        db.query(NotebookBlock)
        .filter(
            NotebookBlock.notebook_id == row.notebook_id,
            NotebookBlock.quote_id == row.quote_id,
            NotebookBlock.attached.is_(True),
            NotebookBlock.id != row.id,
        )
        .first()
    )


# ---------------------------------------------------------------------------
# Membership of mentions and tags
# ---------------------------------------------------------------------------


def _speaker_codes(db: Session, project_id: int) -> set[str]:
    """Every code a mention may name: the study's speaker slots, and every
    participant a quote is credited to (an older study can have quotes and no
    slot rows)."""
    from bristlenose.server.speaker_slots import project_slots

    codes = {slot.code for slot in project_slots(db, project_id)}
    codes.update(
        pid
        for (pid,) in db.query(Quote.participant_id)
        .filter(Quote.project_id == project_id)
        .distinct()
    )
    return codes


def _project_tag_ids(db: Session, project_id: int) -> set[int]:
    return {
        tid
        for (tid,) in db.query(TagDefinition.id)
        .join(
            ProjectCodebookGroup,
            ProjectCodebookGroup.codebook_group_id == TagDefinition.codebook_group_id,
        )
        .filter(ProjectCodebookGroup.project_id == project_id)
    }


# ---------------------------------------------------------------------------
# Reading
# ---------------------------------------------------------------------------


def _block_out(row: NotebookBlock, resolved: Any) -> dict[str, Any]:
    out: dict[str, Any] = {
        "blockId": row.block_id,
        "kind": row.kind,
        "title": row.title or "",
        "note": row.note or "",
        "clipOpen": bool(row.clip_open),
        "card": card_out(row),
        "attached": bool(row.attached),
        "status": resolved.status,
        "reason": resolved.reason,
    }
    if resolved.display is not None:
        out["signal" if row.kind == "signal" else "quote"] = resolved.display
    return out


def read(db: Session, project: Project, client: str | None = None) -> dict[str, Any]:
    """The notebook as the editor loads it. Writes nothing."""
    nb = db.query(Notebook).filter_by(project_id=project.id).one_or_none()
    if nb is None:
        return {
            "doc": schema.empty_doc(),
            "revision": 0,
            "lineage": None,
            "schemaVersion": schema.schema_version(),
            "removedNotice": 0,
            "lease": {"heldByOther": False},
            "blocks": [],
            "analysisGen": project.analysis_gen,
        }
    rows = db.query(NotebookBlock).filter_by(notebook_id=nb.id).all()
    resolved = resolve_refs(
        db,
        project.id,
        [RefIn(r.kind, r.quote_id, r.analysis_gen, _loads(r.ref)) for r in rows],
    )
    now = _now()
    held_by_other = bool(
        nb.lease_holder
        and nb.lease_holder != client
        and nb.lease_expires is not None
        and nb.lease_expires > now
    )
    return {
        "doc": json.loads(nb.doc) if nb.doc else schema.empty_doc(),
        "revision": nb.revision,
        "lineage": nb.lineage,
        "schemaVersion": nb.schema_version,
        "removedNotice": nb.removed_notice,
        "lease": {"heldByOther": held_by_other},
        "blocks": [_block_out(r, res) for r, res in zip(rows, resolved, strict=True)],
        # Every reference the client sends carries it (create_block refuses one
        # that does not): what a stale copied reference is told apart by.
        "analysisGen": project.analysis_gen,
    }


def attached_quote_ids(db: Session, project_id: int) -> set[int]:
    """Quotes currently in the project's notebook (the Quotes card's toggle)."""
    return {
        qid
        for (qid,) in db.query(NotebookBlock.quote_id).filter(
            NotebookBlock.project_id == project_id,
            NotebookBlock.attached.is_(True),
            NotebookBlock.quote_id.isnot(None),
        )
        if qid is not None
    }


# ---------------------------------------------------------------------------
# Write path 1: create
# ---------------------------------------------------------------------------


@dataclass
class _Ref:
    kind: str
    #: A quote's report id; a signal's card key.
    dom_id: str
    #: A signal's codebook id ("" for a quote).
    codebook: str = ""


def _loads(text: str | None) -> dict[str, Any] | None:
    try:
        out = json.loads(text) if text else None
    except ValueError:
        return None
    return out if isinstance(out, dict) else None


def _parse_ref(ref: Any, project: Project) -> _Ref:
    if not isinstance(ref, dict) or len(_dump(ref).encode("utf-8", "surrogatepass")) > _MAX_REF_BYTES:
        raise NotebookRefusedError(422, "invalid_reference", "not a reference")
    kind = ref.get("kind")
    if kind not in ("quote", "signal"):
        raise NotebookRefusedError(422, "unsupported_kind", f"cannot add a {kind!r} yet")
    if kind == "signal":
        codebook, key = ref.get("codebook"), ref.get("key")
        # Shape only: whether the card exists is the snapshot's to say (a key
        # not in it, mangled text included, is refused before anything is stored).
        if not isinstance(codebook, str) or not isinstance(key, str) or not key:
            raise NotebookRefusedError(
                422, "invalid_reference", "a signal reference needs a codebook and a key"
            )
        dom_id = key
    else:
        quote_id = ref.get("id")
        if not isinstance(quote_id, str) or not quote_id or schema.has_lone_surrogate(quote_id):
            raise NotebookRefusedError(422, "invalid_reference", "a quote reference needs an id")
        dom_id, codebook = quote_id, ""
    study = ref.get("study_id")
    if study is not None and project.study_id is not None and study != project.study_id:
        raise NotebookRefusedError(422, "foreign_study", "that reference is from another study")
    gen = ref.get("gen")
    # Required once the study has an analysis id: a reference carrying none is
    # refused rather than resolved to whatever quote now has that id.
    if project.analysis_gen is not None and gen != project.analysis_gen:
        raise NotebookRefusedError(
            422, "stale_reference", "that reference is from an earlier analysis"
        )
    return _Ref(kind, dom_id, codebook)


def create_block(
    db: Session, project: Project, ref: Any, place: str
) -> dict[str, Any]:
    """Write path 1: make a block for ``ref``. ``place`` is ``end`` or ``detached``."""
    from bristlenose.server.routes.data import _resolve_quote
    from bristlenose.server.speaker_slots import counts, evidence_out

    if place not in ("end", "detached"):
        raise NotebookRefusedError(422, "invalid_place", "place must be end or detached")
    parsed = _parse_ref(ref, project)
    _lock(db, project.id)
    if parsed.kind == "signal":
        return _create_signal_block(db, project, parsed, place)
    quote = _resolve_quote(db, project.id, parsed.dom_id)
    if quote is None:
        raise NotebookRefusedError(404, "not_found", "no such quote in this study")
    state = db.query(QuoteState).filter_by(quote_id=quote.id).one_or_none()
    if state is not None and state.is_hidden:
        raise NotebookRefusedError(422, "hidden", "a hidden quote cannot be added")
    if not counts(quote, evidence_out(db, project.id)):
        raise NotebookRefusedError(422, "set_aside", "not a participant quote")

    nb = _row(db, project.id)
    attached_count = (
        db.query(NotebookBlock.id).filter_by(notebook_id=nb.id, attached=True).count()
    )
    if place == "end" and attached_count >= schema.limits()["evidence"]:
        raise NotebookRefusedError(422, "too_many_blocks", "the notebook holds as much as it can")
    existing = (
        db.query(NotebookBlock)
        .filter_by(notebook_id=nb.id, quote_id=quote.id)
        .order_by(NotebookBlock.attached.desc(), NotebookBlock.id.desc())
        .first()
    )
    if existing is not None and existing.attached:
        raise NotebookConflictError("already_in_notebook", {"blockId": existing.block_id})
    if existing is not None:
        row = existing  # a removed block comes back with its title and note
        row.detached_at = _now()  # its undo window starts again, or a sweep could take it mid-add
    else:
        row = NotebookBlock(
            notebook_id=nb.id,
            project_id=project.id,
            block_id=str(uuid.uuid4()),
            kind="quote",
            ref=_dump({"kind": "quote", "id": parsed.dom_id}),
            quote_id=quote.id,
            analysis_gen=project.analysis_gen,
            attached=False,
            detached_at=_now(),
        )
        db.add(row)
        db.flush()
    if place == "end":
        nb = _claim(db, project.id)
        doc = json.loads(nb.doc) if nb.doc else schema.empty_doc()
        nb.doc = _dump(schema.evidence_appended(doc, row.block_id))
        set_attached(db, row, True)
    db.commit()
    return {"blockId": row.block_id, "revision": nb.revision, "attached": bool(row.attached)}


def _create_signal_block(
    db: Session, project: Project, parsed: _Ref, place: str
) -> dict[str, Any]:
    """Write path 1 for a signal card: one the Signals lens shows now. A card
    already in the notebook answers ``already_in_notebook``, as a quote does; a
    removed one comes back with its title and note. A quote on the card is not
    thereby "in the notebook" (§17 question 11, proposed no): the block has no
    quote row."""
    cards = signal_cards(db, project.id)
    if cards is None:
        raise NotebookRefusedError(422, "no_signals", "this study has no signals yet")
    if (parsed.codebook, parsed.dom_id) not in cards:
        raise NotebookRefusedError(404, "not_found", "no such signal in this study")
    stored = _dump({"kind": "signal", "codebook": parsed.codebook, "key": parsed.dom_id})
    nb = _row(db, project.id)
    attached_count = (
        db.query(NotebookBlock.id).filter_by(notebook_id=nb.id, attached=True).count()
    )
    if place == "end" and attached_count >= schema.limits()["evidence"]:
        raise NotebookRefusedError(422, "too_many_blocks", "the notebook holds as much as it can")
    existing = (
        db.query(NotebookBlock)
        .filter_by(notebook_id=nb.id, kind="signal", ref=stored)
        .order_by(NotebookBlock.attached.desc(), NotebookBlock.id.desc())
        .first()
    )
    if existing is not None and existing.attached:
        raise NotebookConflictError("already_in_notebook", {"blockId": existing.block_id})
    if existing is not None:
        row = existing
        row.analysis_gen = project.analysis_gen
        row.detached_at = _now()
    else:
        row = NotebookBlock(
            notebook_id=nb.id,
            project_id=project.id,
            block_id=str(uuid.uuid4()),
            kind="signal",
            ref=stored,
            analysis_gen=project.analysis_gen,
            attached=False,
            detached_at=_now(),
        )
        db.add(row)
        db.flush()
    if place == "end":
        nb = _claim(db, project.id)
        doc = json.loads(nb.doc) if nb.doc else schema.empty_doc()
        nb.doc = _dump(schema.evidence_appended(doc, row.block_id))
        set_attached(db, row, True)
    db.commit()
    # A removed card comes back with its title and note: the editor shows (and
    # then saves) these, not blanks (review: blanks wiped them on the next save).
    return {
        "blockId": row.block_id,
        "revision": nb.revision,
        "attached": bool(row.attached),
        "title": row.title or "",
        "note": row.note or "",
        "card": card_out(row),
    }


# ---------------------------------------------------------------------------
# Write path 2: remove from outside the editor
# ---------------------------------------------------------------------------


def remove_block(
    db: Session, project: Project, *, quote_dom_id: str | None, block_id: str | None
) -> dict[str, Any]:
    """Write path 2: take an attached block out of the document and detach it."""
    from bristlenose.server.routes.data import _resolve_quote

    _lock(db, project.id)
    nb = _row(db, project.id)
    q = db.query(NotebookBlock).filter_by(notebook_id=nb.id, attached=True)
    row: NotebookBlock | None
    if block_id is not None:
        row = q.filter_by(block_id=block_id).first()
    elif quote_dom_id is not None:
        quote = _resolve_quote(db, project.id, quote_dom_id)
        row = q.filter_by(quote_id=quote.id).first() if quote is not None else None
    else:
        raise NotebookRefusedError(422, "invalid_reference", "name a quote or a block")
    if row is None:
        raise NotebookRefusedError(404, "not_in_notebook", "that is not in the notebook")
    nb = _claim(db, project.id)
    doc, _ = schema.evidence_nodes_removed(json.loads(nb.doc), {row.block_id})
    nb.doc = _dump(doc)
    set_attached(db, row, False)
    db.commit()
    return {"blockId": row.block_id, "revision": nb.revision}


# ---------------------------------------------------------------------------
# Write path 3: the editor's save
# ---------------------------------------------------------------------------


@dataclass
class SaveRequest:
    doc: Any
    base_revision: int
    lineage: str | None
    client: str
    blocks: dict[str, dict[str, Any]] = field(default_factory=dict)
    raw_size: int | None = None


def _keep_first(doc: dict[str, Any], keep: set[str]) -> dict[str, Any]:
    """``doc`` with each kept evidence node once, every other evidence node gone."""
    emitted: set[str] = set()
    content = []
    for node in doc.get("content") or []:
        if isinstance(node, dict) and node.get("type") == "evidence":
            bid = (node.get("attrs") or {}).get("blockId")
            if bid not in keep or bid in emitted:
                continue
            emitted.add(bid)
        content.append(node)
    return {**doc, "content": content}


def _replayed(
    db: Session, project_id: int, req: SaveRequest, doc: dict[str, Any], block_ids: list[str]
) -> dict[str, Any] | None:
    """The answer to a save this server already kept, sent again, or None.

    A save whose reply was lost (the connection dropped after the commit) is
    retried with the same base revision, and would read as a clash with this
    client's own write. When this client holds the lease, the notebook stands
    exactly one revision past the request's base, and it holds exactly what this
    request would write, the save is answered as kept, changing nothing
    (silent-failure review, 6 Dec 2026). Anything else goes through the claim.
    """
    nb = _row(db, project_id)
    if nb.revision != req.base_revision + 1 or nb.lease_holder != req.client:
        return None
    if req.lineage is not None and nb.lineage != req.lineage:
        return None
    stored = _loads(nb.doc) or {}
    kept = {
        str((n.get("attrs") or {}).get("blockId"))
        for n in stored.get("content") or []
        if isinstance(n, dict) and n.get("type") == "evidence"
    }
    if nb.doc != _dump(_keep_first(doc, kept)):
        return None
    rows = {r.block_id: r for r in db.query(NotebookBlock).filter_by(notebook_id=nb.id)}
    for bid, fields in req.blocks.items():
        row = rows.get(bid)
        if row is None:
            continue
        if "title" in fields and (fields.get("title") or None) != row.title:
            return None
        if "note" in fields and (fields.get("note") or None) != row.note:
            return None
        if "clipOpen" in fields and bool(fields.get("clipOpen")) != bool(row.clip_open):
            return None
        # A quote block keeps no card (save skips it), so a card sent on one is
        # no clash with what was kept (review, 8 Dec 2026).
        if "card" in fields and row.kind != "quote" and fields["card"] != row.card:
            return None
    dropped: list[str] = []
    for bid in block_ids:
        if bid not in kept and bid not in dropped:
            dropped.append(bid)
    return {"revision": nb.revision, "lineage": nb.lineage, "dropped": dropped}


def save(db: Session, project: Project, req: SaveRequest) -> dict[str, Any]:
    """Write path 3. Returns the new revision and the block ids it dropped."""
    lim = schema.limits()
    validated = schema.validate(req.doc, raw_size=req.raw_size)
    for bid, fields in req.blocks.items():
        if not isinstance(fields, dict):
            raise schema.NotebookInvalidError(f"blocks.{bid}", "not an object")
        for key in ("title", "note"):
            value = fields.get(key)
            if value is not None and (
                not isinstance(value, str)
                or len(value) > lim["title_note_chars"]
                or schema.has_lone_surrogate(value)
                or "\x00" in value
            ):
                raise schema.NotebookInvalidError(f"blocks.{bid}.{key}", "too long or not text")
        # Canonical before the replay check compares it with the stored one.
        if "card" in fields:
            fields["card"] = normalise_card(fields["card"], f"blocks.{bid}.card")

    _lock(db, project.id)
    replayed = _replayed(db, project.id, req, validated.doc, validated.block_ids)
    if replayed is not None:
        db.commit()
        return replayed
    nb = _claim(
        db, project.id, base_revision=req.base_revision, lineage=req.lineage, client=req.client
    )
    unknown_codes = validated.mention_codes - _speaker_codes(db, project.id)
    if unknown_codes:
        raise schema.NotebookInvalidError("$", f"unknown speaker {sorted(unknown_codes)[0]!r}")
    unknown_tags = validated.tag_ids - _project_tag_ids(db, project.id)
    if unknown_tags:
        raise schema.NotebookInvalidError("$", f"unknown tag {sorted(unknown_tags)[0]}")

    rows = {r.block_id: r for r in db.query(NotebookBlock).filter_by(notebook_id=nb.id)}
    dropped: list[str] = []
    keep: list[str] = []
    for bid in validated.block_ids:
        if bid not in rows or bid in keep:
            if bid not in dropped:
                dropped.append(bid)
            continue
        keep.append(bid)
    keep_set = set(keep)
    # Detach first, so a quote moving from an old block to a re-added one never
    # holds two attached blocks at once.
    for bid, row in rows.items():
        if row.attached and bid not in keep_set:
            set_attached(db, row, False)
    db.flush()
    for bid in keep:
        row = rows[bid]
        if row.attached:
            continue
        if _attached_sibling(db, row) is not None:
            dropped.append(bid)
            keep_set.discard(bid)
            continue
        set_attached(db, row, True)
        db.flush()
    for bid, fields in req.blocks.items():
        target = rows.get(bid)
        if target is None:
            continue
        if "title" in fields:
            target.title = fields.get("title") or None
        if "note" in fields:
            target.note = fields.get("note") or None
        if "clipOpen" in fields:
            target.clip_open = bool(fields.get("clipOpen"))
        # A card's own version; a quote block has none in v1 (its quote is
        # edited as a quote, everywhere: owner, 8 Dec 2026).
        if "card" in fields and target.kind != "quote":
            target.card = fields["card"]
    nb.doc = _dump(_keep_first(validated.doc, keep_set))
    nb.schema_version = schema.schema_version()
    db.commit()
    return {"revision": nb.revision, "lineage": nb.lineage, "dropped": dropped}


# ---------------------------------------------------------------------------
# Lease and notice
# ---------------------------------------------------------------------------


def take_lease(db: Session, project: Project, client: str) -> dict[str, Any]:
    """This client becomes the editor: the pen handed over, or taken when no
    window answers (§4.5.1). No revision bump."""
    _lock(db, project.id)
    nb = _row(db, project.id)
    nb.lease_holder = client
    nb.lease_expires = _now() + timedelta(seconds=LEASE_SECONDS)
    db.commit()
    return {"revision": nb.revision, "lineage": nb.lineage}


def dismiss_notice(db: Session, project: Project) -> dict[str, Any]:
    """The researcher has seen the notice: zero it and take the markers out."""
    _lock(db, project.id)
    nb = _claim(db, project.id)
    nb.removed_notice = 0
    doc = json.loads(nb.doc) if nb.doc else schema.empty_doc()
    nb.doc = _dump(schema.markers_removed(doc))
    db.commit()
    return {"revision": nb.revision}


def renew_lease(db: Session, project: Project, client: str) -> dict[str, Any]:
    """Keep this editor's lease while it is open, without taking it from another.

    Renewed by every save and by this call, which the open editor makes on a
    timer. Answers whether the caller holds the lease now.
    """
    _lock(db, project.id)
    now = _now()
    result = db.execute(
        update(Notebook)
        .where(
            Notebook.project_id == project.id,
            or_(
                Notebook.lease_holder.is_(None),
                Notebook.lease_holder == client,
                Notebook.lease_expires < now,
            ),
        )
        .values(lease_holder=client, lease_expires=now + timedelta(seconds=LEASE_SECONDS))
    )
    held = result.rowcount > 0  # type: ignore[attr-defined]
    db.commit()
    return {"held": held}


def release_lease(db: Session, project: Project, client: str) -> None:
    """The editor's page is going away: give the lease up if it is this one's,
    so a reload, or the next window, can edit at once."""
    _lock(db, project.id)
    db.execute(
        update(Notebook)
        .where(Notebook.project_id == project.id, Notebook.lease_holder == client)
        .values(lease_holder=None, lease_expires=None)
    )
    db.commit()


def notebook_has_writing(db: Session, project_id: int) -> bool:
    """Has anyone written in this project's notebook (any text, or any evidence)?"""
    if db.query(NotebookBlock.id).filter_by(project_id=project_id).first() is not None:
        return True
    doc = db.query(Notebook.doc).filter_by(project_id=project_id).scalar()
    return bool(doc) and '"text":' in doc


# ---------------------------------------------------------------------------
# The importer's side: consent purge and detached sweep
# ---------------------------------------------------------------------------


def purge_quotes(db: Session, project_id: int, quote_ids: list[int]) -> int:
    """Delete the blocks of quotes about to be deleted, and their document nodes.

    A notebook quote is pinned, so the only way it is deleted is with its
    session: a consent withdrawal or a removed recording. Its block, with the
    researcher's title and note about it, goes too, and the notice counts it.
    Returns how many attached blocks were removed. Does not commit.
    """
    if not quote_ids:
        return 0
    rows = (
        db.query(NotebookBlock)
        .filter(NotebookBlock.project_id == project_id, NotebookBlock.quote_id.in_(quote_ids))
        .all()
    )
    if not rows:
        return 0
    by_notebook: dict[int, set[str]] = {}
    for row in rows:
        if row.attached:
            by_notebook.setdefault(row.notebook_id, set()).add(row.block_id)
        db.delete(row)
    for nb_id, block_ids in by_notebook.items():
        nb = db.get(Notebook, nb_id)
        if nb is None:
            continue
        doc, replaced = schema.evidence_nodes_replaced_by_marker(
            json.loads(nb.doc) if nb.doc else schema.empty_doc(), block_ids
        )
        nb.doc = _dump(doc)
        nb.revision = nb.revision + 1
        nb.removed_notice = nb.removed_notice + replaced
    db.flush()
    # Rows deleted, attached or not: a detached block's note is a withdrawn
    # participant's too, and its bytes need the WAL truncate as much.
    return len(rows)


def sweep_detached(db: Session, project_id: int) -> int:
    """Delete detached blocks older than the undo window. Does not commit."""
    cutoff = _now() - timedelta(days=DETACHED_TTL_DAYS)
    return (
        db.query(NotebookBlock)
        .filter(
            NotebookBlock.project_id == project_id,
            NotebookBlock.attached.is_(False),
            NotebookBlock.detached_at.isnot(None),
            NotebookBlock.detached_at < cutoff,
        )
        .delete(synchronize_session="fetch")
    )
