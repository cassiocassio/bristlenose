"""The time a person is shown for a quote, and where the recording opens.

A quote's stored start is its paragraph's time. It is the quote's key and
never moves. ``speech_start`` is the time of the quote's first word, worked
out on read by ``quote_place.place`` from the word times the study's database
holds; where that cannot be done it is the stored start, so no caller has a
second branch. Nothing here is written anywhere.
Design: ``docs/design-quote-play-from.md`` §5.2 to §5.4.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import TypeVar

from pydantic import BaseModel
from sqlalchemy.orm import Session as DbSession

from bristlenose.server import quote_place, speaker_slots
from bristlenose.server.models import Quote, TranscriptSegment
from bristlenose.server.models import Session as SessionRow

_EVERYONE = ""
_T = TypeVar("_T")


def speech_starts(db: DbSession, project_id: int, quotes: Iterable[Quote]) -> dict[int, float]:
    """``quote.id`` to the time its first word is said, for every quote given."""
    return {k: span[0] for k, span in speech_spans(db, project_id, quotes).items()}


def speech_spans(
    db: DbSession, project_id: int, quotes: Iterable[Quote],
) -> dict[int, tuple[float, float]]:
    """``quote.id`` to when its first word starts and its last word finishes.

    Each half is the stored time where the words cannot be found, and the end
    is looked for only from a start that was found. The pair can therefore be
    a found start with a stored end; a caller that cuts by it checks that the
    end is after the start.

    The words searched are the quote's own speaker's. Where the study credits
    that speaker with no timed words in the session (an old analysis that put
    every paragraph under one code), everyone's words are searched instead:
    measured 15 Dec 2026, that places 610 more quotes of 1,315 and none wrongly.

    One query for the sessions and one for their paragraphs, whatever the
    number of quotes.
    """
    quotes = list(quotes)
    wanted = {q.session_id for q in quotes}
    if not wanted:
        return {}
    row_ids: dict[int, str] = dict(
        db.query(SessionRow.id, SessionRow.session_id)
        .filter(SessionRow.project_id == project_id, SessionRow.session_id.in_(wanted))
        .all()
    )
    rows: dict[str, list[tuple[str, str | None]]] = {}
    if row_ids:
        for row_id, speaker, words_json in db.query(
            TranscriptSegment.session_id,
            TranscriptSegment.speaker_code,
            TranscriptSegment.words_json,
        ).filter(
            TranscriptSegment.session_id.in_(row_ids),
            TranscriptSegment.words_json.isnot(None),
        ):
            rows.setdefault(row_ids[row_id], []).append((speaker, words_json))

    by_speaker: dict[str, dict[str, quote_place.SpeakerWords]] = {}
    everyone: dict[str, quote_place.SpeakerWords | None] = {}

    def words_for(q: Quote) -> quote_place.SpeakerWords | None:
        session_rows = rows.get(q.session_id)
        if not session_rows:
            return None
        if q.session_id not in by_speaker:
            by_speaker[q.session_id] = quote_place.words_by_speaker(session_rows)
        own = by_speaker[q.session_id].get(q.participant_id)
        if own is not None and own.tokens:
            return own
        if q.session_id not in everyone:
            everyone[q.session_id] = quote_place.words_by_speaker(
                (_EVERYONE, words_json) for _, words_json in session_rows
            ).get(_EVERYONE)
        return everyone[q.session_id]

    out: dict[int, tuple[float, float]] = {}
    for q in quotes:
        words = words_for(q)
        placed = quote_place.place(q.text or "", q.start_timecode, words).speech_start
        # A quote never starts at or after its own stored end: a place found
        # there is a wrong place, and the label, the glow and the assistant's
        # duration would all contradict the row.
        if placed is not None and q.end_timecode > q.start_timecode and placed >= q.end_timecode:
            placed = None
        if placed is None:
            out[q.id] = (q.start_timecode, q.end_timecode)
            continue
        ended = quote_place.place_end(q.text or "", placed, q.end_timecode, words)
        out[q.id] = (placed, q.end_timecode if ended is None else ended)
    return out


# ── Signals ─────────────────────────────────────────────────────────────────
#
# A Signals answer is built by the analysis engine, and the last completed one
# is stored whole (`signal_snapshots.store_completed_snapshot`). Its quotes
# carry the stored start, which is part of their reference hash. The speech
# start is put on them at the route's edge, after any snapshot is read, and
# taken off before one is stored: a stored answer never holds a derived time.

_FIELD = "speech_start"
_CAMEL = "speechStart"


def _read(node: object, name: str, other: str) -> object:
    """A quote entry's value under either of the two names the answers use."""
    if isinstance(node, dict):
        return node.get(name, node.get(other))
    return getattr(node, name, getattr(node, other, None))


def _signal_quotes(root: object) -> list[object]:
    """Every quote entry in a Signals answer, as models or as stored dicts."""
    found: list[object] = []

    def walk(node: object) -> None:
        if isinstance(node, BaseModel):
            fields = type(node).model_fields
            if "start_seconds" in fields and _FIELD in fields:
                found.append(node)
            for name in fields:
                walk(getattr(node, name))
        elif isinstance(node, dict):
            if ("start_seconds" in node or "startSeconds" in node) and (
                "session_id" in node or "sessionId" in node
            ):
                found.append(node)
            for value in node.values():
                walk(value)
        elif isinstance(node, (list, tuple)):
            for value in node:
                walk(value)

    walk(root)
    return found


def attach_to_signals(db: DbSession, project_id: int, root: _T) -> _T:
    """Put ``speech_start`` on every quote of a Signals answer, and return it.

    A quote is found again by session, speaker and stored start; where two
    share those (two quotes cut from one paragraph) the wording decides, and
    where it cannot, the quote keeps its stored start.
    """
    targets = _signal_quotes(root)
    if not targets:
        return root
    # The counted quotes: the only ones a Signals answer can hold.
    quotes = speaker_slots.analysis_quotes(db, project_id)
    speech = speech_starts(db, project_id, quotes)
    index: dict[tuple[str, str, float], list[Quote]] = {}
    for q in quotes:
        index.setdefault((q.session_id, q.participant_id, round(q.start_timecode, 3)), []).append(q)
    for node in targets:
        start = _read(node, "start_seconds", "startSeconds")
        if not isinstance(start, (int, float)):
            continue
        speaker = _read(node, "participant_id", "pid")
        key = (str(_read(node, "session_id", "sessionId")), str(speaker), round(float(start), 3))
        rows = index.get(key, [])
        if len(rows) > 1:
            text = _read(node, "text", "text")
            rows = [q for q in rows if q.text == text]
        value = speech[rows[0].id] if len(rows) == 1 else float(start)
        if isinstance(node, dict):
            node[_CAMEL if "startSeconds" in node else _FIELD] = value
        else:
            setattr(node, _FIELD, value)
    return root


def strip_from_signals(payload: _T) -> _T:
    """Take ``speech_start`` off every quote of an answer about to be stored."""
    for node in _signal_quotes(payload):
        if isinstance(node, dict):
            node.pop(_FIELD, None)
            node.pop(_CAMEL, None)
    return payload
