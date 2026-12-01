"""T-shirt sizes: the size is part of the wave marker (`⚑w3.M›`), so the file stays the only store. The promise is the
marker's own: one line changes, by its marker only, and everything else comes back byte for byte."""

from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import wave_api as api  # noqa: E402
import wave_lib as wl  # noqa: E402

FLAG, DOING, DONE = "⚑", "›", "✓"
BASE = "# L\n\n## 2. Broken\n\n### Must\n\n- **One** — first\n  more words\n- **Two** — second\n".encode()


def sent(n=1):
    d = BASE
    d = wl.send(d, wl.items(d)[0].clean)
    if n == 2:
        d = wl.send(d, wl.items(d)[1].clean)
    return d


def test_a_size_goes_in_the_marker_and_nowhere_else():
    d = sent()
    out = wl.set_size(d, 1, "M")
    assert out == BASE.replace(b"first\n", f"first {FLAG}w1.M\n".encode())
    assert wl.strip_markers(out) == BASE
    assert wl.items(out)[0].marker == wl.Marker(1, "todo", "M")
    assert wl.items(out)[0].clean == wl.items(d)[0].clean          # the identity line (and so the hash) is unchanged


def test_changing_state_keeps_the_size_and_changing_size_keeps_the_state():
    d = wl.set_size(sent(), 1, "S")
    for state, suffix in (("doing", DOING), ("done", DONE), ("todo", "")):
        d = wl.set_state(d, 1, state)
        assert f"{FLAG}w1.S{suffix}\n".encode() in d
    d = wl.set_state(d, 1, "doing")
    d = wl.set_size(d, 1, "L")
    assert f"{FLAG}w1.L{DOING}\n".encode() in d and wl.strip_markers(d) == BASE


def test_none_takes_it_off_and_the_same_size_is_a_no_op():
    d = wl.set_size(sent(), 1, "XS")
    assert wl.set_size(d, 1, "XS") is d or wl.set_size(d, 1, "XS") == d
    assert wl.set_size(d, 1, None) == sent()
    assert wl.set_size(sent(), 1, None) == sent()


def test_taking_the_card_out_removes_the_whole_marker_size_included():
    assert wl.unsend(wl.set_size(sent(), 1, "M"), 1) == BASE


@pytest.mark.parametrize("bad", ["xl", "XL", "m", "", "XS ", "Medium", "none", 3])
def test_a_size_the_wave_does_not_have_is_refused(bad):
    with pytest.raises(wl.Refusal) as e:
        wl.set_size(sent(), 1, bad)
    assert e.value.code == "bad_target"


def test_an_unknown_card_is_refused_not_guessed():
    with pytest.raises(wl.Refusal) as e:
        wl.set_size(sent(), 9, "M")
    assert e.value.code == "no_such_card"


@pytest.mark.parametrize("eol", [b"\n", b"\r\n"])
def test_line_endings_and_a_missing_final_newline_survive(eol):
    base = b"## 1. A\n### Must\n- **One** x".replace(b"\n", eol)
    d = wl.send(base, wl.items(base)[0].clean)
    out = wl.set_size(d, 1, "S")
    assert out == base + f" {FLAG}w1.S".encode()
    assert wl.strip_markers(out) == base


@pytest.mark.parametrize("text", [f"{FLAG}w1.XL", f"{FLAG}w1.", f"{FLAG}w1.m", f"{FLAG}w1.M.S", f"{FLAG}w1 .M"])
def test_a_malformed_size_is_not_a_marker_so_nothing_reads_it_as_one(text):
    d = BASE.replace(b"first\n", f"first {text}\n".encode())
    assert wl.items(d)[0].marker is None


def test_send_refuses_a_line_with_a_hand_written_marker_like_mark():
    d = BASE.replace(b"first\n", f"first {FLAG}w1.XL\n".encode())
    with pytest.raises(wl.Refusal) as e:
        wl.send(d, wl.items(d)[0].clean)
    assert e.value.code == "marker_moved"


def test_a_move_carries_the_size_with_the_item():
    base = b"## 2. Broken\n### Must\n- **One** x\n### Could\n- **Two** y\n"
    d = wl.send(base, wl.items(base)[0].clean)
    d = wl.set_size(d, 1, "M")
    out, _ = wl.move_item(d, wl.items(d)[0].clean, "2. Broken", "Could")
    assert f"- **One** x {FLAG}w1.M\n".encode() in out and wl.items(out)[-1].marker == wl.Marker(1, "todo", "M")


def test_status_strike_keeps_a_sized_marker_exactly():
    d = wl.set_size(sent(), 1, "M")
    out, _ = wl.set_status(d, wl.items(d)[0].clean, "done")
    assert f"- **~~One~~** \u2014 first {FLAG}w1.M\n".encode() in out


# ---- the request ------------------------------------------------------------------------------------------------------
H = "a" * 64


def test_the_request_is_strict():
    ok = api.parse(f'{{"op":"size","card":3,"h":"{H}","size":"M"}}'.encode())
    assert ok == {"op": "size", "card": 3, "h": H, "size": "M"}
    assert api.parse(f'{{"op":"size","card":3,"h":"{H}","size":"none"}}'.encode())["size"] == "none"
    for body in (
        f'{{"op":"size","card":3,"h":"{H}","size":"XL"}}',
        f'{{"op":"size","card":3,"h":"{H}"}}',
        f'{{"op":"size","card":3,"h":"{H}","size":"M","x":1}}',
        f'{{"op":"size","card":true,"h":"{H}","size":"M"}}',
        f'{{"op":"size","card":0,"h":"{H}","size":"M"}}',
        f'{{"op":"size","card":3,"h":"zz","size":"M"}}',
        f'{{"op":"size","card":3,"h":"{H}","size":["M"]}}',
        f'{{"op":"size","card":3,"h":"{H}","size":"M","size":"S"}}',
    ):
        with pytest.raises(wl.Refusal) as e:
            api.parse(body.encode())
        assert e.value.code == "bad_request", body


def _file(tmp_path, data):
    p = tmp_path / "100days.md"
    p.write_bytes(data)
    return p


def test_apply_writes_the_size_with_a_backup_and_answers_with_numbers_only(tmp_path):
    d = sent()
    p = _file(tmp_path, d)
    h = api.item_hash(wl.items(d)[0].clean)
    status, out = api.apply(p, f'{{"op":"size","card":1,"h":"{h}","size":"L"}}'.encode(), backup_dir=tmp_path / "bk")
    assert status == 200 and out == {"ok": True, "changed": True, "card": 1, "size": "L"}
    assert p.read_bytes() == wl.set_size(d, 1, "L")
    assert [b.read_bytes() for b in (tmp_path / "bk").rglob("*") if b.is_file()] == [d]
    assert not re.search(r"first|One", str(out))


def test_apply_refuses_when_the_card_now_holds_another_item(tmp_path):
    d = sent(2)
    p = _file(tmp_path, d)
    h_other = api.item_hash(wl.items(d)[1].clean)
    status, out = api.apply(p, f'{{"op":"size","card":1,"h":"{h_other}","size":"S"}}'.encode(), backup_dir=tmp_path / "bk")
    assert status == 409 and out == {"ok": False, "code": "marker_moved"} and p.read_bytes() == d


def test_the_board_answer_carries_the_size(tmp_path):
    d = wl.set_size(sent(), 1, "S")
    p = _file(tmp_path, d)
    status, out = api.board(p)
    assert status == 200 and out["board"][0]["size"] == "S"
    status, out = api.board(_file(tmp_path, sent()))
    assert out["board"][0]["size"] is None
