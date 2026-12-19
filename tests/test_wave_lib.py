"""scripts/wave_lib.py: the wave marker, pure. The promise under attack: with markers off, the bytes are the original's, and
an operation changes one line by one marker. The oracle here is written independently of the library (a regex and a line
diff), so a bug that is symmetric in 'add' and 'strip' cannot pass."""

from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import wave_lib as wl  # noqa: E402

FLAG, DOING, DONE = b"\xe2\x9a\x91", b"\xe2\x80\xba", b"\xe2\x9c\x93"
INDEP_MARK = re.compile(rb" \xe2\x9a\x91w[0-9]{1,6}(?:\xe2\x80\xba|\xe2\x9c\x93)?(?=\r?$)", re.M)
SAMPLE = (
    b"# Launch\n\n## 2. Broken\n\n### Must\n\n"
    b"- **Keychain prompt** \xe2\x80\x94 asks twice after an update\n"
    b"  continuation line of the first item\n"
    b"- **Terms of service** \xe2\x80\x94 first copy\n"
    b"  - nested bullet, not an item\n"
    b"- **Terms of service** \xe2\x80\x94 second copy\n"
    b"- **Bare title**\n"
    b"| table | row |\n> a quote\n\n"
    b"- no bold lead, just words\n"
)


def key(data: bytes, n: int) -> bytes:
    return wl.items(data)[n].clean


def oracle_one_change(before: bytes, after: bytes) -> None:
    """Independent of wave_lib: same line count, at most one changed line, and that line differs only by a marker suffix."""
    a, b = before.split(b"\n"), after.split(b"\n")
    assert len(a) == len(b)
    diff = [i for i in range(len(a)) if a[i] != b[i]]
    assert len(diff) <= 1
    if diff:
        x, y = INDEP_MARK.sub(b"", a[diff[0]]), INDEP_MARK.sub(b"", b[diff[0]])
        assert x == y
        assert len(INDEP_MARK.findall(a[diff[0]])) <= 1 and len(INDEP_MARK.findall(b[diff[0]])) <= 1


# ---- the basic operations -------------------------------------------------------------------------------------------

def test_send_appends_one_marker_to_the_first_line_only():
    out = wl.send(SAMPLE, key(SAMPLE, 0))
    assert out.splitlines()[6] == b"- **Keychain prompt** \xe2\x80\x94 asks twice after an update " + FLAG + b"w1"
    assert out.splitlines()[7] == b"  continuation line of the first item"
    oracle_one_change(SAMPLE, out)
    assert INDEP_MARK.sub(b"", out) == SAMPLE


def test_send_twice_is_one_marker_and_the_same_bytes():
    once = wl.send(SAMPLE, key(SAMPLE, 0))
    assert wl.send(once, key(once, 0)) == once


def test_the_state_marks_are_the_documented_ones():
    d = wl.send(SAMPLE, key(SAMPLE, 0))
    assert wl.set_state(d, 1, "doing").splitlines()[6].endswith(FLAG + b"w1" + DOING)
    assert wl.set_state(d, 1, "done").splitlines()[6].endswith(FLAG + b"w1" + DONE)
    assert wl.set_state(wl.set_state(d, 1, "done"), 1, "todo") == d


def test_unsend_restores_the_original_bytes_exactly():
    d = wl.send(SAMPLE, key(SAMPLE, 0))
    assert wl.unsend(d, 1) == SAMPLE


def test_a_done_item_cannot_be_taken_out_until_it_is_moved_back():
    d = wl.set_state(wl.send(SAMPLE, key(SAMPLE, 0)), 1, "done")
    with pytest.raises(wl.Refusal) as e:
        wl.unsend(d, 1)
    assert e.value.code == "done_locked"
    assert wl.unsend(wl.set_state(d, 1, "todo"), 1) == SAMPLE


def test_a_state_the_wave_does_not_have_is_refused():
    d = wl.send(SAMPLE, key(SAMPLE, 0))
    with pytest.raises(wl.Refusal) as e:
        wl.set_state(d, 1, "blocked")
    assert e.value.code == "bad_state"


# ---- identity: never a guess ----------------------------------------------------------------------------------------

def test_a_title_that_appears_twice_is_refused_not_guessed():
    with pytest.raises(wl.Refusal) as e:
        wl.send(SAMPLE, b"- **Terms of service** \xe2\x80\x94 first copy"[:-len(b" \xe2\x80\x94 first copy")] + b"")
    assert e.value.code == "no_match"      # the key is the whole first line, so a partial is not a match
    d = SAMPLE.replace(b"first copy", b"same copy").replace(b"second copy", b"same copy")
    with pytest.raises(wl.Refusal) as e2:
        wl.send(d, b"- **Terms of service** \xe2\x80\x94 same copy")
    assert e2.value.code == "ambiguous"


def test_the_key_is_the_marker_free_line_so_a_marked_item_still_matches():
    d = wl.send(SAMPLE, key(SAMPLE, 0))
    assert key(d, 0) == key(SAMPLE, 0)


def test_an_unknown_line_is_no_match_and_a_nested_bullet_is_not_an_item():
    for k in (b"- **Nothing like this**", b"  - nested bullet, not an item", b"| table | row |"):
        with pytest.raises(wl.Refusal) as e:
            wl.send(SAMPLE, k)
        assert e.value.code == "no_match"
    assert len(wl.items(SAMPLE)) == 5


def test_unknown_card_is_refused():
    with pytest.raises(wl.Refusal) as e:
        wl.set_state(SAMPLE, 7, "doing")
    assert e.value.code == "no_such_card"


def test_new_cards_are_numbered_past_every_id_in_the_file_including_done_and_moved_ones():
    d = SAMPLE.replace(b"first copy", b"first copy " + FLAG + b"w41" + DONE)
    d = d.replace(b"- no bold lead, just words", b"- no bold lead " + FLAG + b"w90 and then words")   # moved by hand: still reserves 90
    out = wl.send(d, key(d, 0))
    assert out.splitlines()[6].endswith(FLAG + b"w91")


def test_a_marker_that_was_moved_by_hand_is_reported_not_missing():
    d = SAMPLE.replace(b"- no bold lead, just words", b"- no bold lead " + FLAG + b"w5 then more")
    with pytest.raises(wl.Refusal) as e:
        wl.set_state(d, 5, "doing")
    assert e.value.code == "marker_moved"


def test_two_lines_with_the_same_card_number_refuse_every_change_to_that_card():
    d = SAMPLE.replace(b"first copy", b"first copy " + FLAG + b"w3").replace(b"second copy", b"second copy " + FLAG + b"w3")
    for op in (lambda: wl.set_state(d, 3, "doing"), lambda: wl.unsend(d, 3)):
        with pytest.raises(wl.Refusal) as e:
            op()
        assert e.value.code == "duplicate_card"


# ---- fidelity ------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("name,data", [
    ("crlf", SAMPLE.replace(b"\n", b"\r\n")),
    ("bom", b"\xef\xbb\xbf" + SAMPLE),
    ("no final newline", SAMPLE.rstrip(b"\n")),
    ("lone cr line end", b"- **Old Mac** \xe2\x80\x94 line\r- **Next** \xe2\x80\x94 line\r"),
    ("tabs and trailing spaces", b"- **Tabbed**\t\xe2\x80\x94 text  \t \n"),
    ("combining marks at the end", "- **Café** — é".encode() + b"\n"),
    ("emoji at the end", "- **Ship it** — \U0001F680\n".encode()),
    ("mixed line endings", b"- **A** \xe2\x80\x94 x\r\n- **B** \xe2\x80\x94 y\n- **C** \xe2\x80\x94 z\r\n"),
    ("empty lines around", b"\n\n- **Only** \xe2\x80\x94 one\n\n\n"),
])
def test_every_byte_outside_the_marker_survives(name, data):
    for n in range(len(wl.items(data))):
        k = key(data, n)
        if sum(1 for it in wl.items(data) if it.clean == k) != 1:
            continue
        sent = wl.send(data, k)
        oracle_one_change(data, sent)
        assert INDEP_MARK.sub(b"", sent) == data, name
        assert wl.unsend(sent, wl.items(sent)[n].marker.card) == data, name
        moved = wl.set_state(sent, wl.items(sent)[n].marker.card, "doing")
        assert INDEP_MARK.sub(b"", moved) == data, name


def test_unsend_removes_exactly_one_space_and_keeps_the_owners_trailing_spaces():
    d = b"- **T** \xe2\x80\x94 text   \n"
    s = wl.send(d, key(d, 0))
    assert s == b"- **T** \xe2\x80\x94 text    " + FLAG + b"w1\n"
    assert wl.unsend(s, 1) == d


def test_the_marker_goes_before_the_line_ending_not_after():
    d = b"- **A** \xe2\x80\x94 x\r\n"
    assert wl.send(d, key(d, 0)) == b"- **A** \xe2\x80\x94 x " + FLAG + b"w1\r\n"


def test_text_the_owner_adds_after_a_marker_makes_it_moved_not_silently_dropped():
    s = wl.send(SAMPLE, key(SAMPLE, 0)).replace(FLAG + b"w1", FLAG + b"w1 (owner note)")
    with pytest.raises(wl.Refusal) as e:
        wl.unsend(s, 1)
    assert e.value.code == "marker_moved"


# ---- refusals before reading too much ------------------------------------------------------------------------------

def test_invalid_utf8_is_refused():
    with pytest.raises(wl.Refusal) as e:
        wl.send(b"- **A** \xff\xfe\n", b"- **A** \xff\xfe")
    assert e.value.code == "not_utf8"


def test_an_absurdly_long_first_line_is_refused_not_truncated():
    d = b"- " + b"x" * (wl.MAX_ITEM_LINE_BYTES + 10) + b"\n"
    with pytest.raises(wl.Refusal) as e:
        wl.send(d, key(d, 0))
    assert e.value.code == "line_too_long"


def test_a_file_over_the_cap_is_refused():
    with pytest.raises(wl.Refusal) as e:
        wl.check_input(b"a" * (wl.MAX_FILE_BYTES + 1))
    assert e.value.code == "file_too_large"


def test_a_refusal_carries_a_code_and_never_text_from_the_file():
    with pytest.raises(wl.Refusal) as e:
        wl.send(SAMPLE.replace(b"first copy", b"same").replace(b"second copy", b"same"), b"- **Terms of service** \xe2\x80\x94 same")
    assert "Terms" not in str(e.value) and "Terms" not in repr(e.value.args)


def test_the_boards_reading_of_the_file_is_file_order_with_no_text_copied_out():
    d = wl.set_state(wl.send(wl.send(SAMPLE, key(SAMPLE, 2)), key(SAMPLE, 0)), 1, "doing")
    assert wl.board(d) == [{"card": 2, "state": "todo", "index": 6}, {"card": 1, "state": "doing", "index": 10}]
    assert all(set(b) == {"card", "state", "index"} for b in wl.board(d))


# ---- the verification guard is itself live -------------------------------------------------------------------------

def test_verify_rejects_a_result_that_changed_text(monkeypatch):
    good = wl.send(SAMPLE, key(SAMPLE, 0))
    tampered = good.replace(b"asks twice", b"asks thrice")
    with pytest.raises(wl.Refusal) as e:
        wl._verify(SAMPLE, tampered)
    assert e.value.code.startswith("internal_")


def test_verify_rejects_two_changed_lines():
    a = wl.send(wl.send(SAMPLE, key(SAMPLE, 0)), key(SAMPLE, 2))
    with pytest.raises(wl.Refusal):
        wl._verify(SAMPLE, a)


# ---- properties over generated files and operation sequences --------------------------------------------------------

_text = st.text(
    alphabet=st.sampled_from(list("abc XYZ .,;:-—é́\U0001F680⚑w0123\t")) , min_size=0, max_size=30
)


@st.composite
def backlog(draw):
    eol = draw(st.sampled_from([b"\n", b"\r\n"]))
    lines: list[bytes] = []
    for _ in range(draw(st.integers(1, 25))):
        kind = draw(st.sampled_from(["item", "item", "item", "head", "nested", "blank", "table", "quote"]))
        if kind == "item":
            lines.append(b"- **" + draw(_text).encode() + b"** \xe2\x80\x94 " + draw(_text).encode())
        elif kind == "head":
            lines.append(b"## " + draw(_text).encode())
        elif kind == "nested":
            lines.append(b"  - " + draw(_text).encode())
        elif kind == "blank":
            lines.append(b"")
        elif kind == "table":
            lines.append(b"| " + draw(_text).encode() + b" |")
        else:
            lines.append(b"> " + draw(_text).encode())
    body = eol.join(lines) + (eol if draw(st.booleans()) else b"")
    return (b"\xef\xbb\xbf" if draw(st.booleans()) else b"") + body


def _clean_original(data: bytes) -> bool:
    return not INDEP_MARK.search(data) and FLAG + b"w" not in data


@settings(max_examples=400, deadline=None, suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much])
@given(backlog(), st.lists(st.tuples(st.sampled_from(["send", "doing", "done", "todo", "unsend"]), st.integers(0, 30)), max_size=25))
def test_any_file_any_operations_keep_every_byte_outside_the_markers(data, ops):
    if not _clean_original(data):
        return
    cur = data
    for op, n in ops:
        its = wl.items(cur)
        try:
            if op == "send":
                if not its:
                    continue
                new = wl.send(cur, its[n % len(its)].clean)
            else:
                cards = [it.marker.card for it in its if it.marker]
                if not cards:
                    continue
                c = cards[n % len(cards)]
                new = wl.unsend(cur, c) if op == "unsend" else wl.set_state(cur, c, op)
        except wl.Refusal:
            continue
        oracle_one_change(cur, new)
        assert INDEP_MARK.sub(b"", new) == data
        cur = new
    assert INDEP_MARK.sub(b"", cur) == data


@settings(max_examples=200, deadline=None)
@given(backlog())
def test_unsending_everything_gives_back_the_original(data):
    if not _clean_original(data):
        return
    cur = data
    for it in wl.items(data):
        try:
            cur = wl.send(cur, it.clean)
        except wl.Refusal:
            continue
    for b in wl.board(cur):
        cur = wl.unsend(cur, b["card"])
    assert cur == data


# ---- what the Fable review found (30 Nov 2026)

def test_a_number_with_a_leading_zero_or_zero_is_not_a_marker_so_the_round_trip_stays_exact():
    for tail in (b"\xe2\x9a\x91w007", b"\xe2\x9a\x91w0"):
        d = b"- **A** one " + tail + b"\n"
        assert wl.items(d)[0].marker is None
        assert wl.strip_markers(d) == d


def test_a_second_marker_is_never_added_to_a_line_that_already_has_one_not_quite_at_the_end():
    d = b"- **A** one \xe2\x9a\x91w3 \n"                       # a trailing space after the marker: easy hand slip
    with pytest.raises(wl.Refusal) as e:
        wl.send(d, wl.items(d)[0].clean)
    assert e.value.code == "marker_moved"


def test_a_huge_number_in_prose_does_not_stop_every_later_send():
    d = b"- **A** mentions \xe2\x9a\x91w999999 in a sentence\n- **B** plain\n"
    out = wl.send(d, b"- **B** plain")
    assert wl.items(out)[1].marker is not None and wl.items(out)[1].marker.card == 1
