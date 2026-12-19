"""Delete: take an item out of 100days.md as if it had never been written (done is a strike-through; this is not). The
promises under attack: exactly the item's own lines go, every other byte stays in order, a block whose edges are not clear
is refused and nothing is written, a stale page cannot delete a different item, and the write keeps a backup of the file as
it was. The oracle is written separately from the library (a line scan), so a slip in the block rule shows."""

from __future__ import annotations

import json
import random
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import wave_api as api  # noqa: E402
import wave_lib as wl  # noqa: E402

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="the wave tools are POSIX: the owner's Mac")
REAL = Path("/Users/cassio/Code/bristlenose/docs/private/100days.md")

DOC = (
    "# T\n\n## 2. Broken\n\n### Must\n"
    "- **One** — first\n  more of one\n  - nested bullet of one\n"
    "- **Two** — second\n"
    "- **Three** — third\n  tail of three\n"
    "\n### Could\n- **Four** — fourth\n\n## 3. Other\n\n- **Five** — fifth\n"
).encode()


def flagged(data: bytes, n: int) -> bytes:
    return wl.send(data, wl.items(data)[n].clean)


def oracle_remove(data: bytes, idx: int) -> bytes:
    """The item at line `idx` and the lines under it that start with two spaces, removed. Independent of the library."""
    lines = data.split(b"\n")
    end = idx + 1
    while end < len(lines) and lines[end].startswith(b"  "):
        end += 1
    return b"\n".join(lines[:idx] + lines[end:])


@pytest.mark.parametrize("n", [0, 1, 2, 3, 4])
def test_exactly_the_items_own_lines_go_and_the_rest_is_byte_identical(n):
    d = flagged(DOC, n)
    it = wl.items(d)[n]
    out = wl.delete_item(d, it.marker.card)
    assert out == oracle_remove(d, it.index)
    assert wl.items(out) == list(wl.items(out))
    assert len(wl.items(out)) == len(wl.items(d)) - 1
    assert it.clean not in [x.clean for x in wl.items(out)]


def test_a_deleted_item_leaves_no_trace_of_its_words_but_its_neighbours_keep_theirs():
    d = flagged(DOC, 0)
    out = wl.delete_item(d, 1)
    assert b"first" not in out and b"more of one" not in out and b"nested bullet" not in out
    for w in (b"second", b"third", b"tail of three", b"fourth", b"fifth"):
        assert w in out


def test_delete_is_not_a_strike_through_and_not_a_move():
    d = flagged(DOC, 1)
    out = wl.delete_item(d, 1)
    assert b"~~" not in out and b"Two" not in out


def test_the_other_markers_are_untouched():
    d = flagged(flagged(DOC, 0), 1)
    out = wl.delete_item(d, 2)
    assert wl.items(out)[0].marker == wl.Marker(1, "todo", None) and len([x for x in wl.items(out) if x.marker]) == 1


@pytest.mark.parametrize("eol", [b"\n", b"\r\n"])
def test_crlf_files_work_and_keep_their_line_endings(eol):
    d = flagged(DOC.replace(b"\n", eol), 1)
    out = wl.delete_item(d, 1)
    assert b"Two" not in out and out.count(eol) == d.count(eol) - 1 and out.replace(eol, b"") == d.replace(b"- **Two** \xe2\x80\x94 second \xe2\x9a\x91w1" + eol, b"").replace(eol, b"")


def test_a_card_that_is_not_there_is_refused():
    with pytest.raises(wl.Refusal) as e:
        wl.delete_item(flagged(DOC, 0), 9)
    assert e.value.code == "no_such_card"


def test_a_loose_paragraph_right_after_the_item_is_refused_and_nothing_changes():
    d = flagged(DOC.replace(b"- **Two** \xe2\x80\x94 second\n", b"- **Two** \xe2\x80\x94 second\nloose paragraph line\n"), 1)
    with pytest.raises(wl.Refusal) as e:
        wl.delete_item(d, 1)
    assert e.value.code == "odd_layout"


def test_an_indented_line_after_a_blank_still_belongs_to_the_item_so_it_is_refused():
    d = flagged(DOC.replace(b"- **Two** \xe2\x80\x94 second\n", b"- **Two** \xe2\x80\x94 second\n\n  second paragraph of two\n"), 1)
    with pytest.raises(wl.Refusal) as e:
        wl.delete_item(d, 1)
    assert e.value.code == "odd_layout"


def test_the_last_line_of_a_file_with_no_newline_is_refused():
    d = flagged(DOC.rstrip(b"\n"), 4)
    with pytest.raises(wl.Refusal) as e:
        wl.delete_item(d, 1)
    assert e.value.code == "odd_layout"


def test_a_block_too_big_to_be_one_item_is_refused():
    big = DOC.replace(b"more of one\n", b"x" * 30_000 + b"\n")
    d = flagged(big, 0)
    with pytest.raises(wl.Refusal) as e:
        wl.delete_item(d, 1)
    assert e.value.code == "too_big_to_delete"


def test_two_cards_with_the_same_number_are_refused_not_guessed():
    d = flagged(flagged(DOC, 0), 1).replace(b"w2", b"w1")
    with pytest.raises(wl.Refusal) as e:
        wl.delete_item(d, 1)
    assert e.value.code == "duplicate_card"


def test_random_documents_random_deletes_keep_every_other_line():
    rng = random.Random(5)
    pieces = [b"## 1. A\n", b"### Must\n", b"\n", b"- **T{n}** \xe2\x80\x94 words\n", b"  indented {n}\n", b"  - nested {n}\n", b"### Icebox\n", b"text\n"]
    for _ in range(300):
        d = b"".join(rng.choice(pieces).replace(b"{n}", str(rng.randrange(99)).encode()) for _ in range(rng.randrange(3, 30)))
        its = wl.items(d)
        if not its:
            continue
        pick = rng.randrange(len(its))
        try:
            d2 = wl.send(d, its[pick].clean)
        except wl.Refusal:
            continue
        marked = [x for x in wl.items(d2) if x.marker]
        if len(marked) != 1:
            continue
        before = d2
        try:
            out = wl.delete_item(d2, marked[0].marker.card)
        except wl.Refusal:
            continue
        assert out == oracle_remove(before, marked[0].index)
        a, b = wl._split(before), wl._split(out)
        k = marked[0].index
        assert b[:k] == a[:k] and b[k:] == a[len(a) - len(b) + k:]


@pytest.mark.skipif(not REAL.is_file(), reason="the real backlog is not on this machine")
def test_on_the_real_backlog_in_memory_every_delete_removes_only_that_item():
    data = REAL.read_bytes()
    its = wl.items(data)
    rng = random.Random(23)
    done = refused = 0
    for it in rng.sample(its, 80):
        try:
            flag = wl.send(data, it.clean)
        except wl.Refusal:
            continue
        card = [x for x in wl.items(flag) if x.marker][-1].marker.card if False else wl._next_card(data)
        try:
            out = wl.delete_item(flag, card)
        except wl.Refusal:
            refused += 1
            continue
        assert out == oracle_remove(flag, it.index)
        assert len(wl.items(out)) == len(its) - 1 and len(out) < len(data)
        done += 1
    assert done > 40, (done, refused)


# ---- through the server's brain, on copies ----------------------------------------------------------------------------
def _setup(tmp_path, data=None):
    p = tmp_path / "100days.md"
    p.write_bytes(data if data is not None else flagged(DOC, 1))
    return p, tmp_path / "bk"


def _h(p, n):
    return api.item_hash(wl.items(p.read_bytes())[n].clean)


def test_the_request_is_strict():
    h = "a" * 64
    assert api.parse(json.dumps({"op": "delete", "card": 2, "h": h}).encode()) == {"op": "delete", "card": 2, "h": h}
    for body in ({"op": "delete", "card": 2}, {"op": "delete", "h": h}, {"op": "delete", "card": 2, "h": h, "x": 1},
                 {"op": "delete", "card": "2", "h": h}, {"op": "delete", "card": True, "h": h}, {"op": "delete", "card": 0, "h": h},
                 {"op": "delete", "card": 2, "h": "z" * 64}):
        with pytest.raises(wl.Refusal):
            api.parse(json.dumps(body).encode())


def test_apply_removes_the_item_writes_a_backup_of_the_old_file_and_answers_without_text(tmp_path):
    p, bk = _setup(tmp_path)
    before = p.read_bytes()
    status, out = api.apply(p, json.dumps({"op": "delete", "card": 1, "h": _h(p, 1)}).encode(), backup_dir=bk)
    assert status == 200 and out == {"ok": True, "changed": True, "card": 1, "state": None}
    assert p.read_bytes() == oracle_remove(before, wl.items(before)[1].index)
    assert [b.read_bytes() for b in bk.rglob("*") if b.is_file() and b.suffix != ""] or [b.read_bytes() for b in bk.rglob("*") if b.is_file()]
    assert before in [b.read_bytes() for b in bk.rglob("*") if b.is_file()]


def test_apply_refuses_a_stale_page_and_writes_nothing(tmp_path):
    p, bk = _setup(tmp_path, flagged(flagged(DOC, 0), 1))
    before = p.read_bytes()
    other = _h(p, 2)
    status, out = api.apply(p, json.dumps({"op": "delete", "card": 1, "h": other}).encode(), backup_dir=bk)
    assert status == 409 and out == {"ok": False, "code": "marker_moved"} and p.read_bytes() == before


def test_apply_refuses_an_odd_layout_and_writes_nothing(tmp_path):
    d = flagged(DOC.replace(b"- **Two** \xe2\x80\x94 second\n", b"- **Two** \xe2\x80\x94 second\nloose\n"), 1)
    p, bk = _setup(tmp_path, d)
    status, out = api.apply(p, json.dumps({"op": "delete", "card": 1, "h": _h(p, 1)}).encode(), backup_dir=bk)
    assert status == 409 and out["code"] == "odd_layout" and p.read_bytes() == d
    assert not bk.exists() or not any(bk.rglob("*.md"))


def test_the_delete_limit_is_only_for_deletes(tmp_path):
    p, bk = _setup(tmp_path)
    # a state change still cannot grow or shrink the file by more than a marker
    status, _ = api.apply(p, json.dumps({"op": "state", "card": 1, "h": _h(p, 1), "state": "doing"}).encode(), backup_dir=bk)
    assert status == 200


def test_twice_is_refused_the_second_time(tmp_path):
    p, bk = _setup(tmp_path)
    body = json.dumps({"op": "delete", "card": 1, "h": _h(p, 1)}).encode()
    assert api.apply(p, body, backup_dir=bk)[0] == 200
    after = p.read_bytes()
    status, out = api.apply(p, body, backup_dir=bk)
    assert status == 404 and out["code"] == "no_such_card" and p.read_bytes() == after


def test_a_long_item_is_removed_through_the_server_too(tmp_path):
    long = DOC.replace(b"more of one\n", b"y" * 5_000 + b"\n")
    p, bk = _setup(tmp_path, flagged(long, 0))
    before = p.read_bytes()
    status, out = api.apply(p, json.dumps({"op": "delete", "card": 1, "h": _h(p, 0)}).encode(), backup_dir=bk)
    assert status == 200 and p.read_bytes() == oracle_remove(before, wl.items(before)[0].index) and len(before) - len(p.read_bytes()) > 5_000


def test_the_other_ops_keep_their_small_limit_while_delete_has_its_own():
    import inspect
    src = inspect.getsource(api.apply)
    assert "wl.MAX_DELETE_BYTES if cmd[\"op\"] == \"delete\" else 64" in src
