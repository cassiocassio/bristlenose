"""The marker library against the owner's real backlog, read once and never written: every operation runs on bytes in memory
or on a copy under tmp_path. Skipped where the private file does not exist (CI, other machines)."""

from __future__ import annotations

import importlib.util
import os
import random
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import wave_io as wio  # noqa: E402
import wave_lib as wl  # noqa: E402

PRIVATE = Path.home() / "Code" / "bristlenose" / "docs" / "private"
REAL = PRIVATE / "100days.md"
EXTRACTOR = PRIVATE / "backlog-viz" / "mockups" / "extract.py"
pytestmark = pytest.mark.skipif(not REAL.exists(), reason="the real backlog is only on the owner's Mac")
_AT_START = REAL.read_bytes() if REAL.exists() else b""
INDEP_MARK = re.compile(rb" \xe2\x9a\x91w[0-9]{1,6}(?:\xe2\x80\xba|\xe2\x9c\x93)?(?=\r?$)", re.M)


@pytest.fixture(scope="module")
def original() -> bytes:
    """The real file as it stood when this run began, with any marker already on it taken out: the owner uses the wave on
    it too, so a marker in it is normal and must not redden the suite."""
    return INDEP_MARK.sub(b"", _AT_START)


def test_the_real_file_is_the_shape_the_plan_assumed(original):
    assert original.endswith(b"\n") and b"\r" not in original and not original.startswith(b"\xef\xbb\xbf")


def test_wave_lib_and_the_atlas_extractor_agree_on_every_item(original):
    if not EXTRACTOR.exists():
        pytest.skip("no extractor")
    spec = importlib.util.spec_from_file_location("atlas_extract_for_wave", EXTRACTOR)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["atlas_extract_for_wave"] = mod
    spec.loader.exec_module(mod)
    theirs = [it["text"] for it in mod.parse(REAL)]
    ours = [it.clean.decode("utf-8") for it in wl.items(original)]
    # the extractor joins continuation lines onto the item; the first line is its prefix
    assert len(theirs) == len(ours)
    assert all(t.startswith(o) for t, o in zip(theirs, ours, strict=True))


def test_send_every_item_then_unsend_every_item_is_byte_identical(original):
    cur = original
    seen: dict[bytes, int] = {}
    for it in wl.items(original):
        seen[it.clean] = seen.get(it.clean, 0) + 1
    sendable = [it for it in wl.items(original) if seen[it.clean] == 1]
    # the identity key is the whole first line, so the four titles the extractor sees twice are four different lines;
    # if the owner ever pastes an identical line twice, send refuses it (tested on a synthetic file) and this test still holds
    assert len(sendable) >= len(wl.items(original)) - 5
    for it in sendable[:400]:
        cur = wl.send(cur, it.clean)
    assert INDEP_MARK.sub(b"", cur) == original
    for b in wl.board(cur):
        cur = wl.unsend(cur, b["card"])
    assert cur == original


def test_random_operations_in_memory_never_break_the_byte_rule(original):
    n_ops = int(os.environ.get("WAVE_STRESS_MEM", "600"))        # 5000 is the full run (about 100 s): WAVE_STRESS_MEM=5000
    rng = random.Random(30112026)
    base = list(wl.items(original))
    counts: dict[bytes, int] = {}
    for it in base:
        counts[it.clean] = counts.get(it.clean, 0) + 1
    keys = [it.clean for it in base if counts[it.clean] == 1]
    cur, refused, applied = original, 0, 0
    for _ in range(n_ops):
        board = wl.board(cur)
        r = rng.random()
        try:
            if r < 0.4 or not board:
                new = wl.send(cur, rng.choice(keys))
            elif r < 0.75:
                new = wl.set_state(cur, rng.choice(board)["card"], rng.choice(wl.STATES))
            else:
                new = wl.unsend(cur, rng.choice(board)["card"])
        except wl.Refusal:
            refused += 1
            continue
        a, b = cur.split(b"\n"), new.split(b"\n")
        assert len(a) == len(b)
        changed = [i for i in range(len(a)) if a[i] != b[i]]
        assert len(changed) <= 1
        assert INDEP_MARK.sub(b"", new) == original
        cur = new
        applied += 1
    assert applied > n_ops * 0.4 and refused > 0           # both paths were really exercised
    cards = [b["card"] for b in wl.board(cur)]
    assert len(cards) == len(set(cards))


def test_the_same_run_through_the_safe_writer_on_a_copy_keeps_the_rule(original, tmp_path):
    n_ops = int(os.environ.get("WAVE_STRESS_OPS", "120"))
    doc = tmp_path / "100days.md"
    doc.write_bytes(original)
    rng = random.Random(7)
    counts: dict[bytes, int] = {}
    for it in wl.items(original):
        counts[it.clean] = counts.get(it.clean, 0) + 1
    keys = [it.clean for it in wl.items(original) if counts[it.clean] == 1]
    applied = 0
    for _ in range(n_ops):
        board = wl.board(doc.read_bytes())
        r = rng.random()

        def mutate(d, r=r, board=board):
            if r < 0.5 or not board:
                return wl.send(d, rng.choice(keys))
            if r < 0.8:
                return wl.set_state(d, rng.choice(board)["card"], rng.choice(wl.STATES))
            return wl.unsend(d, rng.choice(board)["card"])
        try:
            res = wio.safe_write(doc, mutate, backup_dir=tmp_path / "b", forbid=REAL)
            applied += res.changed
        except wl.Refusal:
            pass
        assert INDEP_MARK.sub(b"", doc.read_bytes()) == original
    assert applied > n_ops // 4
    assert not list(tmp_path.glob(".100days.md.*.wave.tmp"))
    assert len(list((tmp_path / "b").iterdir())) <= wio.KEEP_NEWEST + 5


def test_the_real_file_was_not_touched_by_any_of_this(original):
    assert REAL.read_bytes() == _AT_START
