"""The wave marker: the pure part. No I/O, no clock, no network.

A *wave* is the owner's near-term set of work, chosen from the long backlog (docs/private/100days.md). The only record
of membership is a short marker at the end of the item's first line, in the backlog itself:

    - **Title** — description ⚑w3        in the wave, to do
    - **Title** — description ⚑w3›       in the wave, in progress
    - **Title** — description ⚑w3✓       in the wave, done
    - **Title** — description ⚑w3.M›     the same, with a T-shirt size (XS, S, M or L) after a dot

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
SIZES = ("XS", "S", "M", "L")
_SUFFIX = {"todo": b"", "doing": DOING, "done": DONE}
_FROM_SUFFIX = {b"": "todo", DOING: "doing", DONE: "done"}

MAX_FILE_BYTES = 16 * 1024 * 1024         # the backlog is under 1 MB; refuse anything absurd rather than read it
MAX_ITEM_LINE_BYTES = 16 * 1024           # the longest real first line is about 6.5 KB; refuse, never truncate
MAX_CARD = 999_999

# A marker at the very end of the content (before an optional CR): one space, the flag, w, digits, optional state mark.
_END = re.compile(rb" " + re.escape(FLAG) + rb"w([1-9][0-9]{0,5})(?:\.(XS|S|M|L))?(" + re.escape(DOING) + rb"|" + re.escape(DONE) + rb")?\Z")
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
    size: str | None = None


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
    return content[: m.start()], Marker(int(m.group(1)), _FROM_SUFFIX[m.group(3) or b""], m.group(2).decode("ascii") if m.group(2) else None)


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
    out = _replace_line(data, it.index, it.clean + _marker_bytes(card, it.marker.size, state))
    _verify(data, out)
    return out


def _marker_bytes(card: int, size: str | None, state: str) -> bytes:
    return b" " + FLAG + b"w" + str(card).encode("ascii") + (b"." + size.encode("ascii") if size else b"") + _SUFFIX[state]


def set_size(data: bytes, card: int, size: str | None) -> bytes:
    """Give card `card` a T-shirt size (XS, S, M, L) or take it off (None). The state is kept. Same promise as the others:
    one line changes, by its marker only."""
    if size is not None and size not in SIZES:
        raise Refusal("bad_target")
    check_input(data)
    it = _by_card(data, card)
    assert it.marker is not None
    if it.marker.size == size:
        return data
    out = _replace_line(data, it.index, it.clean + _marker_bytes(card, size, it.marker.state))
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


# ---------------------------------------------------------------------------------------------------------------------
# Category, priority and status. In the backlog these are not fields: the category is the `## ` heading an item sits
# under, the priority is the `### ` heading under that, and "done" is a strike-through on the title. So changing one is
# either moving the item's lines to another place in the file (category, priority) or striking/unstriking the title
# (status). The rules for reading a heading are the extractor's (backlog-viz/mockups/extract.py), copied here and pinned
# against it by a test, because the table and this module must agree about which category an item is in.

PRIORITIES = ("Must", "Should", "Could", "Won't", "Icebox", "none")
_MOSCOW = (("must", "Must"), ("should", "Should"), ("could", "Could"), ("won't", "Won't"), ("icebox", "Icebox"))
_CAT_NUM = re.compile(r"(\d+a?)\.\s+([^—(]+)")
_CAT_NAMED = ("Captured for triage", "Post 100 days", "Investigations")


def short_cat(heading: str) -> str:
    """The extractor's category label for the text after `## `."""
    m = _CAT_NUM.match(heading)
    if m:
        return f"{m.group(1)}. {m.group(2).strip()}"
    for k in _CAT_NAMED:
        if heading.startswith(k):
            return k
    return "Other"


def priority_of(heading: str) -> str:
    key = heading.strip().lower()
    return next((v for k, v in _MOSCOW if key.startswith(k)), "none")


@dataclass(frozen=True)
class Place:
    index: int            # the item's first line
    end: int              # one past its last line (the first line after it that does not start with two spaces)
    sec: int              # the line of its `## ` heading, -1 before any
    sub: int              # the line of its `### ` heading, -1 if it sits directly under the `## `
    cat: str
    mos: str


def layout(data: bytes) -> list[Place]:
    """Where every item sits, by the extractor's reading: the `## ` before it, the `### ` before it, and how far its own
    lines run (its first line, then every line that starts with two spaces)."""
    lines = _split(data)
    out: list[Place] = []
    sec = sub = -1
    cat, mos = "Other", "none"
    for i, line in enumerate(lines):
        if line.startswith(b"## "):
            sec, sub = i, -1
            cat, mos = short_cat(_eol(line)[0][3:].decode("utf-8", "replace")), "none"
        elif line.startswith(b"### "):
            sub = i
            mos = priority_of(_eol(line)[0][4:].decode("utf-8", "replace"))
        elif _is_item(line):
            end = i + 1
            while end < len(lines) and lines[end].startswith(b"  "):
                end += 1
            out.append(Place(i, end, sec, sub, cat, mos))
    return out


def _place_of(data: bytes, key: bytes) -> tuple[Item, Place]:
    its = [it for it in items(data) if it.clean == key]
    it = _only(its, "no_match", "ambiguous")
    pl = [p for p in layout(data) if p.index == it.index]
    if len(pl) != 1:
        raise Refusal("odd_layout")
    return it, pl[0]


def _calm_after(lines: list[bytes], end: int) -> bool:
    """What follows an item's lines must be something that clearly is not part of it: nothing, a blank line, another
    item, a heading or a rule. A loose paragraph there would change owner the moment the item beside it moved."""
    if end >= len(lines):
        return True
    nxt = lines[end]
    return nxt.strip() == b"" or _is_item(nxt) or nxt.startswith((b"#", b"---"))


def move_item(data: bytes, key: bytes, cat: str, mos: str) -> tuple[bytes, bytes]:
    """Move the item whose marker-free first line is `key` to the end of the `mos` list of category `cat` (labels as the
    table shows them). Returns (the new file, the item's identity key: unchanged). The item's lines go as they are, the
    wave marker with them; every other line stays where it was, in the same order. The destination is the end of an
    existing list, never a heading made up here; one that is not there, or is there more than once, is refused."""
    check_input(data)
    if mos not in PRIORITIES:
        raise Refusal("bad_target")
    it, src = _place_of(data, key)
    if src.cat == cat and src.mos == mos:
        return data, key
    lines = _split(data)
    if not _calm_after(lines, src.end) or not lines[src.end - 1].endswith((b"\n", b"\r")):
        raise Refusal("odd_layout")
    places = layout(data)
    buckets = {(p.sec, p.sub) for p in places if p is not src and p.cat == cat and p.mos == mos and (mos != "none" or p.sub == -1)}
    if not buckets:
        raise Refusal("no_place")
    if len(buckets) > 1:
        raise Refusal("ambiguous_target")
    bs = next(iter(buckets))
    last = max((p for p in places if (p.sec, p.sub) == bs and p is not src), key=lambda p: p.index)
    if not _calm_after(lines, last.end) or not lines[last.end - 1].endswith((b"\n", b"\r")):
        raise Refusal("odd_layout")
    block = lines[src.index:src.end]
    rest = lines[:src.index] + lines[src.end:]
    at = last.end if last.end <= src.index else last.end - len(block)
    out_lines = rest[:at] + block + rest[at:]
    out = b"".join(out_lines)
    # Defence in depth, as in the marker operations: the same lines, the block in one piece, everything else in its old
    # order, and the block now under the heading it was meant for. Anything else and nothing is written.
    if len(out_lines) != len(lines) or sorted(out_lines) != sorted(lines):
        raise Refusal("internal_move")
    if out_lines[at:at + len(block)] != block or out_lines[:at] + out_lines[at + len(block):] != rest:
        raise Refusal("internal_move")
    after = [p for p in layout(out) if p.index == at]
    if len(after) != 1 or (after[0].cat, after[0].mos) != (cat, mos):
        raise Refusal("internal_move")
    return out, key


MAX_DELETE_BYTES = 20 * 1024        # the longest real item is about 7 KB; a bigger block is not one item, so it is refused


def delete_item(data: bytes, card: int) -> bytes:
    """Remove the item that holds wave card `card` from the file entirely: its first line and the lines that belong to it,
    nothing else. Not a strike-through (that is "done"): afterwards it is as if the item was never written. Every other
    line stays, in order. Refused, with nothing changed, when the block's edges are not clear (a loose paragraph or an
    indented line on the far side of a blank), when it is not one item's worth of lines, or when the file would not come
    back whole after taking exactly those lines out."""
    check_input(data)
    it = _by_card(data, card)
    lines = _split(data)
    pls = [p for p in layout(data) if p.index == it.index]
    if len(pls) != 1:
        raise Refusal("odd_layout")
    pl = pls[0]
    block = lines[pl.index:pl.end]
    if not _calm_after(lines, pl.end):
        raise Refusal("odd_layout")
    j = pl.end
    while j < len(lines) and lines[j].strip() == b"":            # an indented line after a blank still reads as part of this item
        j += 1
    if j < len(lines) and lines[j].startswith(b"  "):
        raise Refusal("odd_layout")
    if not lines[pl.end - 1].endswith((b"\n", b"\r")):
        raise Refusal("odd_layout")                               # the last line of the file: its end would change too
    if sum(len(x) for x in block) > MAX_DELETE_BYTES:
        raise Refusal("too_big_to_delete")
    out_lines = lines[:pl.index] + lines[pl.end:]
    out = b"".join(out_lines)
    # Defence in depth: exactly the block is gone, once, and the file is otherwise as it was; one item fewer, one marker fewer.
    if b"".join(lines[:pl.index] + block + lines[pl.end:]) != data or len(out_lines) != len(lines) - len(block):
        raise Refusal("internal_delete")
    if len(items(out)) != len(items(data)) - 1 or sum(1 for x in items(out) if x.marker) != sum(1 for x in items(data) if x.marker) - 1:
        raise Refusal("internal_delete")
    if len(out) != len(data) - sum(len(x) for x in block):
        raise Refusal("internal_delete")
    if [x.clean for x in items(out)] != [x.clean for i, x in enumerate(items(data)) if x.index != pl.index]:
        raise Refusal("internal_delete")
    return out


# A title the status can be written on: the line starts `- **Title**` or `- **~~Title~~**`, with nothing in the title that
# could be mistaken for markup. Anything else (a struck `[S5]` tag in front, a half-struck description, prose that says
# done) is written in the owner's own way, and this module will not guess at it.
_PLAIN = re.compile(rb"\A(- \*\*)([^*~\n]+)(\*\*)")
_STRUCK = re.compile(rb"\A(- \*\*)~~([^*~\n]+)~~(\*\*)")


def set_status(data: bytes, key: bytes, want: str) -> tuple[bytes, bytes]:
    """`open` or `done` for the item named by `key`, written as a strike-through of the title. Returns (new file, the
    item's new identity key: striking changes the first line). An item written any other way is refused."""
    if want not in ("open", "done"):
        raise Refusal("bad_target")
    check_input(data)
    it, _ = _place_of(data, key)
    struck, plain = _STRUCK.match(key), _PLAIN.match(key)
    if not struck and not plain:
        raise Refusal("status_unsupported")
    if (want == "done") == bool(struck):
        return data, key
    new_key = (_STRUCK.sub(rb"\1\2\3", key, count=1) if struck else _PLAIN.sub(rb"\1~~\2~~\3", key, count=1))
    content = _line_content(data, it.index)
    suffix = content[len(key):]                    # the wave marker, exactly as it was
    if len(content) > MAX_ITEM_LINE_BYTES:
        raise Refusal("line_too_long")
    out = _replace_line(data, it.index, new_key + suffix)
    a, b = _split(data), _split(out)
    diff = [i for i in range(len(a)) if a[i] != b[i]]
    if len(a) != len(b) or diff != [it.index] or _eol(a[it.index])[1] != _eol(b[it.index])[1] \
            or _eol(a[it.index])[0].replace(b"~~", b"") != _eol(b[it.index])[0].replace(b"~~", b"") \
            or _eol(b[it.index])[0][len(new_key):] != suffix:
        raise Refusal("internal_changed_lines")
    return out, new_key


_DONE_PROSE = re.compile(r"\b(DONE|SHIPPED|RESOLVED)\b|✅")
_UNCERTAIN = re.compile(r"\blooks fixed\b|\bmay (already )?be fixed\b|\bpossibly fixed\b|\bunverified\b", re.I)


def status_of(text: str) -> str:
    """The extractor's reading of an item's words (its first line and continuation lines joined by single spaces)."""
    head = text[:200]
    if re.match(r"- (\*\*~~|~~\*\*)", head):
        return "done"
    if _UNCERTAIN.search(text):
        return "uncertain"
    if _DONE_PROSE.search(text):
        return "done-prose"
    if re.search(r"~~\[[^\]]*\]~~", head):
        return "demoted"
    if "~~" in re.sub(r"~~\[[^\]]*\]~~", "", head):
        return "partial"
    return "open"


def describe(data: bytes, key: bytes) -> dict:
    """Where the item named by `key` is and how its words read, for the answer to a change: category label, priority,
    status. Nothing from the file but those fixed vocabularies and a label already on the page."""
    it, pl = _place_of(data, key)
    lines = _split(data)
    text = " ".join([_eol(lines[pl.index])[0].decode("utf-8", "replace")] + [_eol(x)[0].decode("utf-8", "replace").strip() for x in lines[pl.index + 1:pl.end]])
    return {"cat": pl.cat, "mos": pl.mos, "status": status_of(text)}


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
    """The wave as the file says it, in file order: [{card, state, index}]. Text is never copied out here;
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
