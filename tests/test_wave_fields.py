"""Category, priority and status edits: moving an item's lines between lists, and striking its title.

Everything runs on bytes made here, or on the real backlog read-only and in memory (nothing in this file writes anywhere
but tmp_path). The promises under test: an edit only ever moves one item's own lines (or adds/removes one title strike),
every other line keeps its order, a request that cannot be done exactly is refused with a code, and the table and this
module agree about which category and priority an item is in."""

from __future__ import annotations

import importlib.util
import json
import random
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import wave_api as api  # noqa: E402
import wave_lib as wl  # noqa: E402

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="the wave tools are POSIX: the owner's Mac")

REAL = Path("/Users/cassio/Code/bristlenose/docs/private/100days.md")
EXTRACT = Path("/Users/cassio/Code/bristlenose/docs/private/backlog-viz/mockups/extract.py")

TEXT = (
    "# Title\n\nintro line\n\n"
    "## 1. Missing — gaps\n\n"
    "### Must\n"
    "- **A1** — first\n"
    "  continued a1\n"
    "- **A2** — second ⚑w4\n"
    "\n"
    "### Should\n"
    "- **A3** — third\n"
    "\n"
    "### Icebox\n"
    "- **A4** — iced\n"
    "\n"
    "## 2. Broken — bugs\n\n"
    "- **B0** — no priority list\n"
    "\n"
    "### Must\n"
    "- **B1** — broken one\n"
    "  continued b1\n"
    "  continued again\n"
    "- **~~B2~~** — done one\n"
    "\n"
    "### Should\n"
    "- **B3** — three\n"
    "- ~~[S5]~~ **B4** — struck tag\n"
    "\n"
    "### Icebox\n"
    "- **B5** — iced\n"
    "\n"
    "### Icebox (later)\n"
    "- **B6** — iced again\n"
    "\n"
    "## 3. Embarrassing — ugly\n\n"
    "### Must\n"
    "- **C1** — ugly\n"
    "loose paragraph that belongs to nobody\n"
    "- **C2** — ugly two\n"
    "\n"
    "## Other thing one\n"
    "- **O1** — other\n"
    "\n"
    "## Other thing two\n"
    "- **O2** — other\n"
)
DATA = TEXT.encode("utf-8")


def key(title_part: str, data: bytes = DATA) -> bytes:
    hit = [it for it in wl.items(data) if title_part.encode() in it.clean]
    assert len(hit) == 1, title_part
    return hit[0].clean


def where(data: bytes, title_part: str) -> tuple[str, str]:
    d = wl.describe(data, key(title_part, data))
    return d["cat"], d["mos"]


def order_without(data: bytes, title_part: str) -> list[bytes]:
    """Every line of the file in order, minus the item's own lines."""
    k = key(title_part, data)
    pl = [p for p in wl.layout(data) if wl._eol(wl._split(data)[p.index])[0].startswith(k)][0]
    lines = wl._split(data)
    return lines[:pl.index] + lines[pl.end:]


# ---- reading: the same categories and priorities as the extractor

def test_layout_reads_headings_the_way_the_table_does():
    assert where(DATA, "A1") == ("1. Missing", "Must")
    assert where(DATA, "A3") == ("1. Missing", "Should")
    assert where(DATA, "B0") == ("2. Broken", "none")
    assert where(DATA, "B6") == ("2. Broken", "Icebox")          # "Icebox (later)" is still the Icebox list
    assert where(DATA, "O1") == ("Other", "none")


def test_an_items_own_lines_are_its_first_line_and_the_lines_indented_by_two_spaces():
    pl = {wl._eol(wl._split(DATA)[p.index])[0].decode()[:9]: p for p in wl.layout(DATA)}
    b1 = pl["- **B1** "]
    assert b1.end - b1.index == 3
    c1 = pl["- **C1** "]
    assert c1.end - c1.index == 1                                # the loose paragraph is nobody's


@pytest.mark.skipif(not EXTRACT.is_file() or not REAL.is_file(), reason="the private backlog and its extractor are not here")
def test_the_library_agrees_with_the_extractor_on_every_item_of_the_real_backlog():
    spec = importlib.util.spec_from_file_location("extract_for_fields", EXTRACT)
    ex = importlib.util.module_from_spec(spec)
    sys.modules["extract_for_fields"] = ex
    spec.loader.exec_module(ex)
    theirs = ex.parse(REAL)
    data = REAL.read_bytes()
    mine = wl.layout(data)
    assert len(mine) == len(theirs)
    for p, t in zip(mine, theirs, strict=True):
        assert (p.cat, p.mos) == (t["cat"], t["mos"])
    texts = []
    lines = wl._split(data)
    for p in mine:
        texts.append(" ".join([wl._eol(lines[p.index])[0].decode()] + [wl._eol(x)[0].strip().decode() for x in lines[p.index + 1:p.end]]))
    for t, s in zip(theirs, texts, strict=True):
        assert wl.status_of(s) == ex.status_of(t["text"]), t["text"][:60]


# ---- moving between priority lists and categories

def test_priority_moves_the_item_to_the_end_of_the_other_list_and_nothing_else_moves():
    k = key("B1")
    out, nk = wl.move_item(DATA, k, "2. Broken", "Should")
    assert nk == k
    assert where(out, "B1") == ("2. Broken", "Should")
    assert order_without(out, "B1") == order_without(DATA, "B1")
    lines = wl._split(out)
    i = [n for n, ln in enumerate(lines) if ln.startswith(b"- **B1**")][0]
    assert lines[i + 1].startswith(b"  continued b1") and lines[i + 2].startswith(b"  continued again")   # its own lines came with it
    assert lines[i - 1].startswith(b"- ~~[S5]~~ **B4**")                                              # at the end of the list
    assert lines[i + 3].strip() == b""


def test_category_moves_into_the_same_priority_of_another_category():
    out, _ = wl.move_item(DATA, key("A1"), "2. Broken", "Must")
    assert where(out, "A1") == ("2. Broken", "Must")
    assert order_without(out, "A1") == order_without(DATA, "A1")


def test_a_moved_item_keeps_its_wave_marker():
    out, _ = wl.move_item(DATA, key("A2"), "2. Broken", "Must")
    assert b"- **A2** \xe2\x80\x94 second \xe2\x9a\x91w4\n" in out


def test_a_move_to_where_it_already_is_changes_nothing():
    out, nk = wl.move_item(DATA, key("A1"), "1. Missing", "Must")
    assert out == DATA and nk == key("A1")


def test_a_move_in_either_direction_round_trips_to_a_permutation_of_the_same_lines():
    for t, c, m in (("B1", "1. Missing", "Should"), ("A3", "2. Broken", "Must"), ("B3", "2. Broken", "Must")):
        out, _ = wl.move_item(DATA, key(t), c, m)
        assert sorted(wl._split(out)) == sorted(wl._split(DATA))
        assert len(out) == len(DATA)


def test_no_priority_list_to_put_it_in_is_refused_never_made_up():
    with pytest.raises(wl.Refusal) as e:
        wl.move_item(DATA, key("A1"), "3. Embarrassing", "Could")
    assert e.value.code == "no_place"
    with pytest.raises(wl.Refusal) as e:
        wl.move_item(DATA, key("A1"), "1. Missing", "Could")
    assert e.value.code == "no_place"
    with pytest.raises(wl.Refusal) as e:
        wl.move_item(DATA, key("A1"), "No such category", "Must")
    assert e.value.code == "no_place"


def test_two_lists_that_both_fit_are_refused_not_guessed():
    # the Icebox and "Icebox (later)" lists of category 2 are both Icebox
    with pytest.raises(wl.Refusal) as e:
        wl.move_item(DATA, key("B1"), "2. Broken", "Icebox")
    assert e.value.code == "ambiguous_target"
    # and two headings that read as the same category label
    with pytest.raises(wl.Refusal) as e:
        wl.move_item(DATA, key("A1"), "Other", "none")
    assert e.value.code == "ambiguous_target"


def test_none_means_directly_under_the_category_heading_only():
    out, _ = wl.move_item(DATA, key("B1"), "2. Broken", "none")
    assert where(out, "B1") == ("2. Broken", "none")
    lines = wl._split(out)
    i = [n for n, ln in enumerate(lines) if ln.startswith(b"- **B1**")][0]
    j = [n for n, ln in enumerate(lines) if ln.startswith(b"- **B0**")][0]
    assert i == j + 1


def test_a_loose_paragraph_next_to_the_item_or_the_destination_stops_the_move():
    with pytest.raises(wl.Refusal) as e:
        wl.move_item(DATA, key("C1"), "1. Missing", "Must")        # C1 is followed by a loose line
    assert e.value.code == "odd_layout"
    data = DATA.replace(b"- **C2** \xe2\x80\x94 ugly two\n", b"- **C2** \xe2\x80\x94 ugly two\nloose again\n")
    with pytest.raises(wl.Refusal) as e:
        wl.move_item(data, key("A1", data), "3. Embarrassing", "Must")   # the last item there is followed by one
    assert e.value.code == "odd_layout"


def test_a_last_line_without_a_newline_stops_the_move():
    data = b"## 1. A\n### Must\n- **X** one\n### Should\n- **Y** two"
    with pytest.raises(wl.Refusal) as e:
        wl.move_item(data, key("X", data), "1. A", "Should")           # the destination's last line has no newline
    assert e.value.code == "odd_layout"
    with pytest.raises(wl.Refusal) as e:
        wl.move_item(data, key("Y", data), "1. A", "Must")             # the item's own last line has none
    assert e.value.code == "odd_layout"


def test_crlf_files_come_back_with_their_line_endings():
    data = TEXT.replace("\n", "\r\n").encode("utf-8")
    out, _ = wl.move_item(data, key("B1", data), "2. Broken", "Should")
    assert out.count(b"\r\n") == data.count(b"\r\n") and out.count(b"\n") == out.count(b"\r\n")
    assert sorted(wl._split(out)) == sorted(wl._split(data))


def test_a_bad_priority_is_refused():
    with pytest.raises(wl.Refusal) as e:
        wl.move_item(DATA, key("A1"), "2. Broken", "Urgent")
    assert e.value.code == "bad_target"


def test_an_item_that_is_not_there_or_is_twice_is_refused():
    with pytest.raises(wl.Refusal) as e:
        wl.move_item(DATA, b"- **Nope**", "2. Broken", "Must")
    assert e.value.code == "no_match"
    twice = DATA + b"- **A1** \xe2\x80\x94 first\n"
    with pytest.raises(wl.Refusal) as e:
        wl.move_item(twice, key("A1"), "2. Broken", "Must")
    assert e.value.code == "ambiguous"


def test_random_move_sequences_never_lose_reorder_or_duplicate_a_line():
    rng = random.Random(7)
    data = DATA
    titles = ["A1", "A2", "A3", "A4", "B0", "B1", "B3", "B5"]
    targets = [("1. Missing", "Must"), ("1. Missing", "Should"), ("2. Broken", "Must"), ("2. Broken", "Should"),
               ("2. Broken", "none"), ("1. Missing", "Icebox")]
    done = 0
    for _ in range(300):
        t, (c, m) = rng.choice(titles), rng.choice(targets)
        try:
            new, _ = wl.move_item(data, key(t, data), c, m)
        except wl.Refusal:
            continue
        assert order_without(new, t) == order_without(data, t)
        assert sorted(wl._split(new)) == sorted(wl._split(data))
        assert where(new, t) == (c, m)
        data = new
        done += 1
    assert done > 50                                           # the loop really did move things


# ---- status

def test_done_strikes_the_title_and_open_takes_it_off_again_byte_for_byte():
    k = key("A1")
    out, nk = wl.set_status(DATA, k, "done")
    assert nk == b"- **~~A1~~** \xe2\x80\x94 first"
    assert wl.describe(out, nk)["status"] == "done"
    back, bk = wl.set_status(out, nk, "open")
    assert back == DATA and bk == k


def test_status_keeps_the_wave_marker_exactly():
    out, nk = wl.set_status(DATA, key("A2"), "done")
    assert b"- **~~A2~~** \xe2\x80\x94 second \xe2\x9a\x91w4\n" in out
    assert wl.parse_marker(nk)[1] is None                        # the key is marker-free, as an identity key must be


def test_status_already_as_asked_changes_nothing():
    assert wl.set_status(DATA, key("B2"), "done")[0] == DATA
    assert wl.set_status(DATA, key("A1"), "open")[0] == DATA


def test_status_changes_one_line_by_four_bytes():
    out, _ = wl.set_status(DATA, key("A1"), "done")
    a, b = wl._split(DATA), wl._split(out)
    assert len(a) == len(b) and len([i for i in range(len(a)) if a[i] != b[i]]) == 1
    assert len(out) - len(DATA) == 4


@pytest.mark.parametrize("title", ["B4"])
def test_a_title_written_any_other_way_is_refused(title):
    with pytest.raises(wl.Refusal) as e:
        wl.set_status(DATA, key(title), "done")
    assert e.value.code == "status_unsupported"


def test_titles_with_markup_in_them_are_refused_not_mangled():
    data = b"- **a `*b*` c** \xe2\x80\x94 x\n- **~~d~~ e** \xe2\x80\x94 y\n- not bold at all\n"
    for it in wl.items(data):
        with pytest.raises(wl.Refusal) as e:
            wl.set_status(data, it.clean, "done")
        assert e.value.code == "status_unsupported"


def test_status_other_than_open_or_done_is_refused():
    with pytest.raises(wl.Refusal) as e:
        wl.set_status(DATA, key("A1"), "uncertain")
    assert e.value.code == "bad_target"


def test_status_reading_matches_the_extractors_rules():
    cases = {"- **~~x~~** y": "done", "- ~~**x**~~ y": "done", "- **x** looks fixed": "uncertain", "- **x** ✅ yes": "done-prose",
             "- ~~[S5]~~ **x**": "demoted", "- **x** ~~part~~ y": "partial", "- **x** y": "open"}
    for text, want in cases.items():
        assert wl.status_of(text) == want, text


# ---- the request

def test_the_field_request_is_parsed_strictly():
    h = "a" * 64
    ok = json.dumps({"op": "field", "h": h, "field": "mos", "value": "Must"}).encode()
    assert api.parse(ok)["field"] == "mos"
    for bad in (
        {"op": "field", "h": h, "field": "mos", "value": "Urgent"},
        {"op": "field", "h": h, "field": "status", "value": "uncertain"},
        {"op": "field", "h": h, "field": "title", "value": "x"},
        {"op": "field", "h": h, "field": "cat", "value": ""},
        {"op": "field", "h": h, "field": "cat", "value": "x" * 121},
        {"op": "field", "h": h, "field": "cat", "value": "a\nb"},
        {"op": "field", "h": h, "field": "cat", "value": 5},
        {"op": "field", "h": h, "field": "cat"},
        {"op": "field", "h": "short", "field": "cat", "value": "x"},
        {"op": "field", "h": h, "field": "cat", "value": "x", "card": 1},
    ):
        with pytest.raises(wl.Refusal) as e:
            api.parse(json.dumps(bad).encode())
        assert e.value.code == "bad_request", bad


def _apply(tmp_path, data, **req):
    f = tmp_path / "100days.md"
    f.write_bytes(data)
    body = json.dumps(req).encode()
    return f, api.apply(f, body, backup_dir=tmp_path / "bk", now=datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc))


def test_a_priority_change_is_written_with_a_backup_and_answers_with_the_new_place(tmp_path):
    h = api.item_hash(key("B1"))
    f, (code, obj) = _apply(tmp_path, DATA, op="field", h=h, field="mos", value="Should")
    assert code == 200 and obj["ok"] and obj["mos"] == "Should" and obj["cat"] == "2. Broken" and obj["h"] == h
    assert where(f.read_bytes(), "B1") == ("2. Broken", "Should")
    assert len(list((tmp_path / "bk").iterdir())) == 1
    assert next((tmp_path / "bk").iterdir()).read_bytes() == DATA


def test_a_status_change_answers_with_the_items_new_hash(tmp_path):
    h = api.item_hash(key("A1"))
    f, (code, obj) = _apply(tmp_path, DATA, op="field", h=h, field="status", value="done")
    assert code == 200 and obj["status"] == "done" and obj["h"] != h
    assert obj["h"] == api.item_hash(b"- **~~A1~~** \xe2\x80\x94 first")
    assert b"**~~A1~~**" in f.read_bytes()


def test_a_stale_hash_is_refused_and_nothing_is_written(tmp_path):
    f, (code, obj) = _apply(tmp_path, DATA, op="field", h="0" * 64, field="mos", value="Should")
    assert (code, obj["code"]) == (404, "no_such_item") and f.read_bytes() == DATA
    assert not (tmp_path / "bk").exists() or not list((tmp_path / "bk").iterdir())


def test_a_refused_move_writes_nothing(tmp_path):
    h = api.item_hash(key("A1"))
    f, (code, obj) = _apply(tmp_path, DATA, op="field", h=h, field="mos", value="Could")
    assert code == 409 and obj["code"] in ("no_place", "odd_layout") and f.read_bytes() == DATA


def test_an_answer_never_carries_text_from_the_file(tmp_path):
    h = api.item_hash(key("B1"))
    _, (_, obj) = _apply(tmp_path, DATA, op="field", h=h, field="mos", value="Should")
    assert set(obj) <= {"ok", "changed", "card", "cat", "mos", "status", "h"}


# ---- the real backlog, in memory only: every kind of edit on many real items, nothing written

@pytest.mark.skipif(not REAL.is_file(), reason="the private backlog is not here")
def test_edits_on_the_real_backlog_in_memory_keep_every_line_and_its_order():
    data = REAL.read_bytes()
    its = wl.items(data)
    rng = random.Random(11)
    places = wl.layout(data)
    cats = sorted({p.cat for p in places})
    moved = struck = 0
    for it in rng.sample(its, 60):
        k = it.clean
        pl = [p for p in places if p.index == it.index][0]
        for c, m in ((pl.cat, "Should"), (pl.cat, "Could"), (rng.choice(cats), pl.mos)):
            try:
                out, _ = wl.move_item(data, k, c, m)
            except wl.Refusal:
                continue
            assert sorted(wl._split(out)) == sorted(wl._split(data)) and len(out) == len(data)
            lines = wl._split(data)
            assert wl._split(out).count(lines[it.index]) == lines.count(lines[it.index])
            moved += 1
        try:
            out, nk = wl.set_status(data, k, "done")
        except wl.Refusal:
            continue
        assert len(out) - len(data) in (0, 4)
        assert wl.strip_markers(out).replace(b"~~", b"") == wl.strip_markers(data).replace(b"~~", b"")
        struck += 1
    assert moved > 20 and struck > 5
