"""The wave marker: the pure part. No I/O, no clock, no network.

A *wave* is the owner's near-term set of work, chosen from the long backlog (docs/private/100days.md). The only record
of membership is a short marker at the end of the item's first line, in the backlog itself:

    - **Title** — description ⚑w3        in the wave, to do
    - **Title** — description ⚑w3›       in the wave, in progress
    - **Title** — description ⚑w3✓       in the wave, done

`w3` is the wave card number: unique in the file, never made from anything a client sends. The board is whatever the
markers say. There is no second store, so nothing to drift from.

Everything here works on BYTES. The backlog is hand-edited, so line endings, a byte-order mark, a missing final newline,
tabs and combining characters must come back exactly as they went in. The one promise this module makes, and the test
suite attacks: with the markers taken off, the file is byte-identical to the original after any sequence of operations,
and every operation changes at most one line, by at most one marker.

Every refusal is a `Refusal` carrying a short code and nothing from the file: the caller shows plain words for the code,
and no item text ever reaches a response or a log.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# Written as bytes so no editor or formatter can quietly change which character a marker uses.
FLAG = b"\xe2\x9a\x91"        # U+2691 black flag
DOING = b"\xe2\x80\xba"       # U+203A single right-pointing angle quotation mark
DONE = b"\xe2\x9c\x93"        # U+2713 check mark

STATES = ("todo", "doing", "done")
_SUFFIX = {"todo": b"", "doing": DOING, "done": DONE}
_FROM_SUFFIX = {b"": "todo", DOING: "doing", DONE: "done"}

MAX_FILE_BYTES = 16 * 1024 * 1024         # the backlog is under 1 MB; refuse anything absurd rather than read it
MAX_ITEM_LINE_BYTES = 16 * 1024           # the longest real first line is about 6.5 KB; refuse, never truncate
MAX_CARD = 999_999

# A marker at the very end of the content (before an optional CR): one space, the flag, w, digits, optional state mark.
_END = re.compile(rb" " + re.escape(FLAG) + rb"w([1-9][0-9]{0,5})(" + re.escape(DOING) + rb"|" + re.escape(DONE) + rb")?\Z")
# The same shape anywhere: used to number new cards past every id already in the file, and to notice a marker that has
# been moved by hand.
_ANY = re.compile(re.escape(FLAG) + rb"w([1-9][0-9]{0,5})")


class Refusal(Exception):  # noqa: N818 - a refusal is a result the caller shows, not an error
    """An operation that was not done, and why, as a short code. Never carries text from the file."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class Marker:
    card: int
    state: str


@dataclass(frozen=True)
class Item:
    index: int            # position in the list of lines
    clean: bytes          # the first line with its marker and its end-of-line removed: the item's identity text
    marker: Marker | None


def _split(data: bytes) -> list[bytes]:
    """Lines with their end-of-line kept, split on LF only (the extractor's splitlines splits on more, and a pasted
    U+2028 or form feed must not shift every later line). A final line with no newline is kept as it is."""
    if not data:
        return []
    parts = data.split(b"\n")
    out = [p + b"\n" for p in parts[:-1]]
    if parts[-1]:
        out.append(parts[-1])
    return out


def _eol(line: bytes) -> tuple[bytes, bytes]:
    """(content, end-of-line) where the end-of-line is LF, CRLF, a lone CR, or nothing."""
    if line.endswith(b"\r\n"):
        return line[:-2], b"\r\n"
    if line.endswith(b"\n"):
        return line[:-1], b"\n"
    if line.endswith(b"\r"):
        return line[:-1], b"\r"
    return line, b""


def _is_item(line: bytes) -> bool:
    return line.startswith(b"- ")


def parse_marker(content: bytes) -> tuple[bytes, Marker | None]:
    """(content without the marker, the marker) for a line's content. A marker only counts at the very end."""
    m = _END.search(content)
    if not m:
        return content, None
    return content[: m.start()], Marker(int(m.group(1)), _FROM_SUFFIX[m.group(2) or b""])


def items(data: bytes) -> list[Item]:
    """Every backlog item: a line that starts `- ` in column 0 (the extractor's definition; nested bullets are not items)."""
    out: list[Item] = []
    for i, line in enumerate(_split(data)):
        if _is_item(line):
            content, _ = _eol(line)
            clean, marker = parse_marker(content)
            out.append(Item(i, clean, marker))
    return out


def check_input(data: bytes) -> None:
    if len(data) > MAX_FILE_BYTES:
        raise Refusal("file_too_large")
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        raise Refusal("not_utf8") from None


def _next_card(data: bytes) -> int:
    ids = [int(m.group(1)) for m in _ANY.finditer(data)]          # past every number in the file, a moved marker's included
    n = (max(ids) if ids else 0) + 1
    if n > MAX_CARD:                                              # a stray huge number in prose must not stop every send
        real = [it.marker.card for it in items(data) if it.marker is not None]
        n = (max(real) if real else 0) + 1
    if n > MAX_CARD:
        raise Refusal("card_numbers_exhausted")
    return n


def _only(found: list[Item], none_code: str, many_code: str) -> Item:
    if not found:
        raise Refusal(none_code)
    if len(found) > 1:
        raise Refusal(many_code)
    return found[0]


def _by_card(data: bytes, card: int) -> Item:
    its = items(data)
    hit = [it for it in its if it.marker and it.marker.card == card]
    if not hit:
        # a card number somewhere that is not a clean end-of-line marker: say so, rather than "not found"
        for m in _ANY.finditer(data):
            if int(m.group(1)) == card:
                raise Refusal("marker_moved")
        raise Refusal("no_such_card")
    if len(hit) > 1:
        raise Refusal("duplicate_card")
    return hit[0]


def _replace_line(data: bytes, index: int, new_content: bytes) -> bytes:
    lines = _split(data)
    _, eol = _eol(lines[index])
    lines[index] = new_content + eol
    return b"".join(lines)


def _line_content(data: bytes, index: int) -> bytes:
    return _eol(_split(data)[index])[0]


def send(data: bytes, key: bytes) -> bytes:
    """Put the item whose marker-free first line is exactly `key` into the wave, to do. Already in the wave: unchanged
    (idempotent). Not found or found more than once: refused, never guessed."""
    check_input(data)
    found = [it for it in items(data) if it.clean == key]
    it = _only(found, "no_match", "ambiguous")
    if it.marker is not None:
        return data
    content = _line_content(data, it.index)
    if len(content) > MAX_ITEM_LINE_BYTES:
        raise Refusal("line_too_long")
    if _ANY.search(content):
        raise Refusal("marker_moved")           # a marker-like mark elsewhere on the line (a hand slip): never add a second
    card = _next_card(data)
    out = _replace_line(data, it.index, content + b" " + FLAG + b"w" + str(card).encode("ascii"))
    _verify(data, out)
    return out


def set_state(data: bytes, card: int, state: str) -> bytes:
    """Move card `card` to `state`. Any state to any other (done back to to do or doing is the undo)."""
    if state not in STATES:
        raise Refusal("bad_state")
    check_input(data)
    it = _by_card(data, card)
    assert it.marker is not None
    if it.marker.state == state:
        return data
    out = _replace_line(data, it.index, it.clean + b" " + FLAG + b"w" + str(card).encode("ascii") + _SUFFIX[state])
    _verify(data, out)
    return out


def unsend(data: bytes, card: int) -> bytes:
    """Take the item out of the wave: exactly the one space and the marker go. A done item cannot be taken out (move it
    back first): done is a record."""
    check_input(data)
    it = _by_card(data, card)
    assert it.marker is not None
    if it.marker.state == "done":
        raise Refusal("done_locked")
    out = _replace_line(data, it.index, it.clean)
    _verify(data, out)
    return out


def strip_markers(data: bytes) -> bytes:
    """The file as it was before any marker. Used by the callers' own checks and by tests, never to decide anything."""
    lines = _split(data)
    for i, line in enumerate(lines):
        if _is_item(line):
            content, eol = _eol(line)
            clean, marker = parse_marker(content)
            if marker is not None:
                lines[i] = clean + eol
    return b"".join(lines)


def board(data: bytes) -> list[dict]:
    """The wave as the file says it, in file order: [{card, state, title_bytes_index}]. Text is never copied out here;
    the caller derives a display title from the item itself with the marker removed."""
    out = []
    for it in items(data):
        if it.marker is not None:
            out.append({"card": it.marker.card, "state": it.marker.state, "index": it.index})
    return out


def _verify(before: bytes, after: bytes) -> None:
    """Defence in depth: whatever the operation did, it changed exactly one line, and only by a marker. If this ever
    fails the result is thrown away and nothing is written."""
    a, b = _split(before), _split(after)
    if len(a) != len(b):
        raise Refusal("internal_line_count")
    diff = [i for i in range(len(a)) if a[i] != b[i]]
    if len(diff) != 1:
        raise Refusal("internal_changed_lines")
    ca, ea = _eol(a[diff[0]])
    cb, eb = _eol(b[diff[0]])
    if ea != eb:
        raise Refusal("internal_eol")
    if parse_marker(ca)[0] != parse_marker(cb)[0]:
        raise Refusal("internal_text_changed")
    if strip_markers(before) != strip_markers(after):
        raise Refusal("internal_strip_mismatch")
