"""Where a quote's first word is spoken.

A quote's stored start (``quotes.start_timecode``) is the model's answer at
extraction, in practice the time of the paragraph the quote sits in. It is the
quote's key and must never move. This module answers a different question,
from the transcript's word times: when does the speaker say the quote's first
word? Design and measurements: ``docs/design-quote-play-from.md``.

Nothing calls this yet (step 2 of that plan); ``scripts/report-quote-place.py``
measures it on a study.

Rules, each of which the design doc argues for:

- The only source of words is ``transcript_segments.words_json``. This module
  takes rows and never opens a file: a redacted study has no word times in its
  database, and its intermediate files still hold the words redaction removed.
- Only the quote's own speaker's words are searched.
- The match begins at the quote's first word. The run of opening words is
  lengthened until exactly one place within ``WINDOW_SECONDS`` of the stored
  start fits. No place, or more than one, is a refusal: an unplaced quote keeps
  its stored time, which is early but inside the right paragraph.
- The text matched is the quote as extracted (``quotes.text``), never a
  researcher's edit of it: trimming a card must not move its time.
"""

from __future__ import annotations

import bisect
import json
import math
import re
from collections.abc import Iterable
from dataclasses import dataclass

from bristlenose.board_layout import _word

#: How far either side of the stored start a quote's first word may be. Counted
#: on both sides so that a stored start which is already late cannot be matched
#: to a later repeat of the same words while the real one sits just before it.
WINDOW_SECONDS = 30.0

#: The fewest opening words that can place a quote. Two words ("I think")
#: recur too often for one hit to mean anything.
MIN_RUN = 3

#: A run this long that still fits more than one place is the speaker
#: repeating themselves; longer would not settle it.
MAX_RUN = 12

#: Words past the point of uniqueness that must also fit before a place is
#: believed. Measured 15 Dec 2026 on every study on hand (400 placed quotes):
#: with none, 3 placements were wrong; with two, none, for 10 fewer placed.
CONFIRM = 2

#: The quote's last words, and how far either side of a place they are looked
#: for. A place that comes after the quote's own ending is not its beginning.
TAIL_RUN = 4
TAIL_BEFORE = 120.0
TAIL_AFTER = 300.0

PLACED = "placed"
NO_WORD_TIMES = "no_word_times"
TOO_SHORT = "too_short"
NOT_FOUND = "not_found"
AMBIGUOUS = "ambiguous"

_BRACKETED = re.compile(r"\[[^\]]*\]")
_TRAILS_OFF = re.compile(r"(\.\.\.|…)\W*$")
_SPOKEN_FLOOR = 0.85
_SPOKEN_CEILING = 1.4
_ENDS_BRACKETED = re.compile(r"\[[^\]]*\]\W*$")


@dataclass(frozen=True)
class Placement:
    """``speech_start`` is None unless ``reason`` is ``PLACED``."""

    speech_start: float | None
    reason: str


@dataclass(frozen=True)
class SpeakerWords:
    """One speaker's timed words in a session, in time order."""

    tokens: tuple[str, ...]
    starts: tuple[float, ...]
    #: When each word finishes; its start where the transcript gives no end.
    ends: tuple[float, ...] = ()


def _norm(token: str) -> str:
    """A word as both sides hold it: the board's folding, without the straight
    apostrophes that quotation marks leave at a word's edge."""
    return _word(token).strip("'")


def opening_words(text: str) -> list[str]:
    """The quote's first run of spoken words: up to its first cut (" ... "),
    bracketed insertion, or word that trails off ("So..."). The speaker did not
    say the first two there, and after the third the extraction has often
    dropped words without marking it, so what follows may be from further on
    (measured 15 Dec 2026: the one quote the rule opened late did this)."""
    out: list[str] = []
    for raw in _BRACKETED.sub(" [] ", text).split():
        word = _norm(raw)
        if not word:
            # A cut however it is written ("...", ". . .", a dash), an
            # insertion, or a stray mark: the run cannot be trusted across it.
            if out:
                break
            continue  # a quote may open on one; its first word follows it
        out.append(word)
        if _TRAILS_OFF.search(raw):
            break
    return out


def words_by_speaker(rows: Iterable[tuple[str, str | None]]) -> dict[str, SpeakerWords]:
    """Each speaker's timed words from one session's paragraphs.

    ``rows`` are ``(speaker_code, words_json)`` for every paragraph of the
    session. A paragraph with no word times, or with ones that cannot be read,
    contributes nothing.
    """
    said: dict[str, list[tuple[float, str, float]]] = {}
    for speaker, words_json in rows:
        if not words_json:
            continue
        try:
            timed = json.loads(words_json)
        except ValueError:
            continue
        if not isinstance(timed, list):
            continue
        for w in timed:
            if not isinstance(w, dict):
                continue
            start = w.get("s")
            if isinstance(start, bool) or not isinstance(start, (int, float)):
                continue
            token = _norm(str(w.get("t", "")))
            if token:
                end = w.get("e")
                if isinstance(end, bool) or not isinstance(end, (int, float)) or end < start:
                    end = start
                said.setdefault(speaker, []).append((float(start), token, float(end)))
    out: dict[str, SpeakerWords] = {}
    for speaker, pairs in said.items():
        pairs.sort(key=lambda p: p[0])
        out[speaker] = SpeakerWords(
            tokens=tuple(p[1] for p in pairs),
            starts=tuple(p[0] for p in pairs),
            ends=tuple(p[2] for p in pairs),
        )
    return out


def place(text: str, stored_start: float, words: SpeakerWords | None) -> Placement:
    """When the speaker says the first word of ``text``, or why that is unknown.

    ``words`` are the quote's own speaker's words for its session
    (``words_by_speaker(...).get(speaker_code)``).
    """
    if words is None or not words.tokens:
        return Placement(None, NO_WORD_TIMES)
    if not math.isfinite(stored_start):
        return Placement(None, NOT_FOUND)
    opening = opening_words(text)
    if len(opening) < MIN_RUN:
        return Placement(None, TOO_SHORT)

    lo = bisect.bisect_left(words.starts, stored_start - WINDOW_SECONDS)
    hi = bisect.bisect_right(words.starts, stored_start + WINDOW_SECONDS)
    tokens = words.tokens
    head = opening[0]
    candidates = [i for i in range(lo, hi) if tokens[i] == head]

    for n in range(2, min(len(opening), MAX_RUN) + 1):
        want = opening[n - 1]
        candidates = [i for i in candidates if i + n <= len(tokens) and tokens[i + n - 1] == want]
        if not candidates:
            # Nothing fits at all, or several places fitted a shorter run and
            # the transcript then parts from the quote's wording at each.
            return Placement(None, NOT_FOUND if n <= MIN_RUN else AMBIGUOUS)
        if n >= MIN_RUN and len(candidates) == 1:
            at = candidates[0]
            # One place fits the first words. It is the place only if the next
            # words fit too: when the extraction has cleaned a filler or a
            # false start out of the opening, the real place no longer matches
            # and a later repeat can be the one survivor.
            upto = min(len(opening), n + CONFIRM)
            if tuple(tokens[at:at + upto]) != tuple(opening[:upto]):
                return Placement(None, AMBIGUOUS)
            if _ends_before(text, at, words):
                return Placement(None, AMBIGUOUS)
            return Placement(words.starts[at], PLACED)
    return Placement(None, AMBIGUOUS)


def _ends_before(text: str, at: int, words: SpeakerWords) -> bool:
    """Whether the quote's last words are spoken shortly before ``at`` and not
    after it: the sign that ``at`` is a later repeat of a reworded opening."""
    closing = [w for w in (_norm(raw) for raw in _BRACKETED.sub(" ", text).split()) if w]
    if len(closing) < TAIL_RUN:
        return False
    tail = tuple(closing[-TAIL_RUN:])
    tokens, starts = words.tokens, words.starts
    lo = bisect.bisect_left(starts, starts[at] - TAIL_BEFORE)
    hi = min(bisect.bisect_right(starts, starts[at] + TAIL_AFTER), len(tokens) - TAIL_RUN + 1)

    def said(i: int) -> bool:
        return tokens[i:i + TAIL_RUN] == tail

    return any(said(i) for i in range(lo, at)) and not any(said(i) for i in range(at, hi))


def closing_words(text: str) -> list[str]:
    """The quote's last run of spoken words: back to its last cut (" ... "),
    bracketed insertion, or word that trails off. The mirror of
    ``opening_words``."""
    run: list[str] = []
    for raw in reversed(_BRACKETED.sub(" [] ", text).split()):
        word = _norm(raw)
        if not word or (run and _TRAILS_OFF.search(raw)):
            if run:
                break
            continue
        run.append(word)
    run.reverse()
    return run


def place_end(
    text: str, speech_start: float, stored_end: float, words: SpeakerWords | None,
) -> float | None:
    """When the speaker finishes the last word of ``text``, or None.

    Asked only for a quote whose start ``place`` found, with the same words.
    The last words are looked for from the speech start to ``WINDOW_SECONDS``
    past the stored end, and the answer is given only when they are said in
    exactly one place there: a quote whose closing words recur gets None, and
    the caller keeps the stored end.
    """
    if words is None or not words.tokens or len(words.ends) != len(words.tokens):
        return None
    if not (math.isfinite(speech_start) and math.isfinite(stored_end)):
        return None
    if _ENDS_BRACKETED.search(text):
        # The quote's own last word is an editor's: the transcript's last
        # matching word is not where the speaker finished.
        return None
    closing = closing_words(text)
    quoted = sum(1 for raw in _BRACKETED.sub(" ", text).split() if _norm(raw))
    uncut = len(closing) == quoted
    closing = closing[-MAX_RUN:]
    # Enough closing words that the place found can be confirmed: with fewer, a
    # later repeat is the one survivor when a filler was cleaned out of the
    # real ending ("was um too slow", then "was too slow" again).
    if len(closing) < MIN_RUN + CONFIRM:
        return None
    tokens = words.tokens
    lo = bisect.bisect_left(words.starts, speech_start)
    hi = bisect.bisect_right(words.starts, max(stored_end, speech_start) + WINDOW_SECONDS)
    last = closing[-1]
    # ``j`` is the index of the quote's last word.
    candidates = [j for j in range(lo, hi) if tokens[j] == last]
    for n in range(2, len(closing) + 1):
        want = closing[-n]
        candidates = [j for j in candidates if j - n + 1 >= lo and tokens[j - n + 1] == want]
        if not candidates:
            return None
        if n >= MIN_RUN and len(candidates) == 1:
            j = candidates[0]
            upto = min(len(closing), n + CONFIRM)
            if j - upto + 1 < lo or tuple(tokens[j - upto + 1:j + 1]) != tuple(closing[-upto:]):
                return None
            # The words spoken from the start to here, against the words in
            # the quote. Far fewer: these closing words are an earlier repeat
            # and the real ending is out of reach. Far more, in a quote with
            # no cut: a later repeat. Measured on 176 quotes of three public
            # studies, 15 Dec 2026: never under 0.93, and 0.93 to 1.21 uncut.
            spoken = j - lo + 1
            if spoken < _SPOKEN_FLOOR * quoted or (uncut and spoken > _SPOKEN_CEILING * quoted):
                return None
            end = words.ends[j]
            return end if end > speech_start else None
    return None
