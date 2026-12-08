"""The name check: does the researcher's own writing name a participant?
(docs/design-notebook.md §12.2)

Run before an output that removes names. Anonymise blanks the names the study
holds in its fields; it cannot see a name the researcher typed into a sentence
("Ana couldn't find it"). This reads that writing and lists what it finds, so
the researcher can look before anything leaves.

What it reads: each paragraph's text across its marks, headings, list items,
and every evidence block's title and note. What it does not read: quote text,
which is the participants' own words and the pipeline's redaction's job (the
sheet says so).

How it matches, per script of the name:
- **Latin, Cyrillic, Greek:** a capitalised or all-caps form at a letter
  boundary, so "will", "may" and "mark" in running text do not flood it. A
  name of four letters or more also matches with up to three letters after it,
  and one ending in a vowel matches with that vowel replaced, for inflecting
  languages ("Анны" for "Анна", "Kowalskiej" for "Kowalska"). The copy says
  inflected forms may still be missed.
- **Han, Kana, Hangul, Thai:** substring, since these scripts have no spaces
  between words.

Both sides are folded the same way, character by character so every hit keeps
its place: case folded, compatibility forms decomposed, accents dropped ("Pérez"
finds "Perez", precomposed finds decomposed), a few letters written plainly
("Søren" finds "Soren"), and the Turkish dotted and dotless i taken as one
letter. Not folded: a spelled-out umlaut ("Mueller" for "Müller"). A script
with no capital letters (Arabic, Hebrew, Devanagari) skips the capital test. Never reports "clean" by default: a roster
with no names to look for is ``not_checked``, and an empty result is
``found_none`` (the copy says "found none", never "no names").
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

FOUND = "found"
FOUND_NONE = "found_none"
NOT_CHECKED = "not_checked"

_NO_SPACE_SCRIPTS = ("CJK", "HIRAGANA", "KATAKANA", "HANGUL", "THAI")
_SUFFIX_MAX = 3  # letters an inflected form may add
_SUFFIX_FROM = 4  # a name this long or longer may carry them
_VOWELS = set("aeiouyáéíóúàèìòùâêîôûäëïöüåæøąęıаеёиоуыэюяαεηιουω")


@dataclass(frozen=True)
class NameHit:
    """One place a name was found.

    ``place`` is ``"doc"`` (the writing), ``"title"`` or ``"note"`` (an evidence
    block's fields, with ``block_id``), or ``"card"`` (words the researcher
    put on a generated card in place of the model's, with ``block_id`` and
    ``piece``; docs/design-notebook-editing-generated.md §0). For ``"doc"``, ``path`` is the index
    path of the textblock from the document's root, and ``start``/``end`` are
    offsets in that block's plain text, so the page can mark it.
    """

    place: str
    start: int
    end: int
    name: str
    path: tuple[int, ...] = ()
    block_id: str | None = None
    piece: str | None = None

    def to_json(self) -> dict[str, Any]:
        out: dict[str, Any] = {"place": self.place, "start": self.start, "end": self.end}
        if self.place == "doc":
            out["path"] = list(self.path)
        else:
            out["blockId"] = self.block_id
        if self.piece is not None:
            out["piece"] = self.piece
        # The name itself is not returned: the page shows the hit in place, and a
        # response that lists participants' names is one more place they sit.
        return out


@dataclass
class NameCheck:
    status: str
    hits: list[NameHit] = field(default_factory=list)

    def to_json(self) -> dict[str, Any]:
        return {"status": self.status, "hits": [h.to_json() for h in self.hits]}


# ---------------------------------------------------------------------------
# Folding, with offsets kept
# ---------------------------------------------------------------------------


#: Letters that carry no combining mark to strip but are typed without it.
_PLAIN = {"ø": "o", "æ": "ae", "œ": "oe", "ß": "ss", "đ": "d", "ł": "l", "þ": "th", "ð": "d"}


def _fold_char(ch: str) -> str:
    """One character folded: case, compatibility forms, and accents dropped, so
    "Pérez" finds "Perez", and a name typed precomposed finds one stored
    decomposed (a macOS file name) and the other way round. A combining mark on
    its own folds to nothing."""
    if ch in "İIı":
        return "i"
    low = ch.casefold()
    if low in _PLAIN:
        return _PLAIN[low]
    base = "".join(c for c in unicodedata.normalize("NFKD", ch) if not unicodedata.combining(c))
    return base.casefold()


def _fold(text: str) -> tuple[str, list[int]]:
    """``text`` folded, and for each folded character the index it came from."""
    out: list[str] = []
    origin: list[int] = []
    for i, ch in enumerate(text):
        f = _fold_char(ch)
        out.append(f)
        origin.extend([i] * len(f))
    return "".join(out), origin


def _no_space_script(token: str) -> bool:
    for ch in token:
        if ch.isalpha():
            name = unicodedata.name(ch, "")
            return any(s in name for s in _NO_SPACE_SCRIPTS)
    return False


def name_tokens(names: Iterable[str]) -> list[str]:
    """The name tokens to look for: every word of every full and short name,
    at least two letters (an initial alone matches everything)."""
    seen: dict[str, str] = {}
    for name in names:
        for part in re.split(r"[\s\-‐‑.,'’()]+", name or ""):
            letters = sum(1 for ch in part if ch.isalpha())
            if letters >= 2 or (letters >= 1 and _no_space_script(part)):
                seen.setdefault(_fold(part)[0], part)
    return list(seen.values())


def _hits_in(text: str, tokens: list[str]) -> list[tuple[int, int, str]]:
    if not text:
        return []
    folded, origin = _fold(text)
    found: list[tuple[int, int, str]] = []
    for token in tokens:
        ft = _fold(token)[0]
        if not ft:
            continue
        spaced = not _no_space_script(token)
        stemmed = spaced and len(ft) >= _SUFFIX_FROM and ft[-1] in _VOWELS
        if stemmed:
            ft = ft[:-1]  # the ending an inflected form replaces
        at = folded.find(ft)
        while at != -1:
            end = at + len(ft)
            start_i = origin[at]
            end_i = origin[end - 1] + 1
            ok = True
            if spaced:
                before = text[start_i - 1] if start_i > 0 else " "
                if before.isalpha():
                    ok = False
                first = text[start_i]
                caseless = first.lower() == first.upper()  # Arabic, Hebrew, Devanagari…
                if not (caseless or first.isupper() or first.istitle()):
                    ok = False  # "will", "may", "mark" in running text
                extra = 0
                while end_i + extra < len(text) and text[end_i + extra].isalpha():
                    extra += 1
                long_enough = stemmed or len(ft) >= _SUFFIX_FROM
                if extra and (not long_enough or extra > _SUFFIX_MAX + (1 if stemmed else 0)):
                    ok = False
                end_i += extra if ok else 0
            if ok:
                found.append((start_i, end_i, token))
            at = folded.find(ft, at + 1)
    # One hit per place: overlapping tokens ("Ana" in "Anabel") keep the longest.
    found.sort(key=lambda h: (h[0], -(h[1] - h[0])))
    kept: list[tuple[int, int, str]] = []
    for h in found:
        if kept and h[0] < kept[-1][1]:
            continue
        kept.append(h)
    return kept


# ---------------------------------------------------------------------------
# Reading the notebook
# ---------------------------------------------------------------------------


_TEXTBLOCKS = {"title", "heading", "paragraph"}


def _plain(node: dict[str, Any]) -> str:
    """A textblock's text across its marks; a hard break reads as a space,
    a mention or a tag chip as nothing (codes and tag names are not names)."""
    parts: list[str] = []
    for child in node.get("content") or []:
        kind = child.get("type")
        if kind == "text":
            parts.append(str(child.get("text", "")))
        elif kind == "hardBreak":
            parts.append(" ")
        else:
            parts.append("")
    return "".join(parts)


def _walk(node: dict[str, Any], path: tuple[int, ...]) -> Iterable[tuple[tuple[int, ...], str]]:
    if node.get("type") in _TEXTBLOCKS:
        yield path, _plain(node)
        return
    for i, child in enumerate(node.get("content") or []):
        yield from _walk(child, (*path, i))


def check_names(
    doc: dict[str, Any],
    block_fields: dict[str, tuple[str, str]],
    roster: Iterable[str],
    card_text: dict[str, dict[str, str]] | None = None,
) -> NameCheck:
    """Look for the roster's names in the notebook's own writing.

    ``block_fields`` maps each evidence block id to its (title, note), and
    ``card_text`` to the words the researcher wrote on its card, by piece:
    their writing as much as a note is, once they replace the model's.
    ``roster`` is the participants' full and short names: the names an
    anonymised output removes (``anonymise.name_withheld``).
    """
    tokens = name_tokens(roster)
    if not tokens:
        return NameCheck(NOT_CHECKED)
    hits: list[NameHit] = []
    for path, text in _walk(doc, ()):
        for start, end, token in _hits_in(text, tokens):
            hits.append(NameHit("doc", start, end, token, path=path))
    for block_id, (title, note) in block_fields.items():
        for place, text in (("title", title), ("note", note)):
            for start, end, token in _hits_in(text, tokens):
                hits.append(NameHit(place, start, end, token, block_id=block_id))
    for block_id, pieces in (card_text or {}).items():
        for piece, text in pieces.items():
            for start, end, token in _hits_in(text, tokens):
                hits.append(NameHit("card", start, end, token, block_id=block_id, piece=piece))
    return NameCheck(FOUND if hits else FOUND_NONE, hits)
