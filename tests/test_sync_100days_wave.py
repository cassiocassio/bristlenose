"""The board sync (scripts/sync_100days.py) next to wave markers: it still finds every item with a marker on it, never
erases one, and writes through the safe writer so it cannot write a stale copy back over someone else's change."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import wave_io as wio  # noqa: E402
import wave_lib as wl  # noqa: E402

spec = importlib.util.spec_from_file_location("sync_100days_for_wave", ROOT / "scripts" / "sync_100days.py")
sync = importlib.util.module_from_spec(spec)
sys.modules["sync_100days_for_wave"] = sync
spec.loader.exec_module(sync)

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="the safe writer is POSIX: the owner's Mac")
FLAG = b"\xe2\x9a\x91"
DOC = (
    b"# Inventory\n\n## 2. Broken\n\n### Must\n\n"
    b"- [S3] **Keychain prompt** \xe2\x80\x94 asks twice after an update\n"
    b"- **Bare title**\n"
    b"- **Terms of service** \xe2\x80\x94 words\n"
    b"- **Last item** \xe2\x80\x94 no newline after me"
)


@pytest.fixture
def doc(tmp_path, monkeypatch):
    monkeypatch.setattr(wio, "DEFAULT_BACKUP_DIR", tmp_path / "backups")
    p = tmp_path / "100days.md"
    p.write_bytes(DOC)
    return p


def mark_all(path: Path) -> bytes:
    data = path.read_bytes()
    for it in wl.items(data):
        data = wl.send(data, it.clean)
    path.write_bytes(data)
    return data


def titles(path: Path):
    return [(i["title"], i["description"], i["sprint"], i["priority"]) for i in sync.parse_doc(str(path))]


def test_every_item_is_still_found_with_a_marker_on_it_including_the_bare_title(doc):
    before = titles(doc)
    assert len(before) == 4 and ("Bare title", "", None, "Must") in [(t, d, s, p) for t, d, s, p in before]
    marked = mark_all(doc)
    assert FLAG in marked
    assert titles(doc) == before            # the bare-title item used to drop out of the sync the moment it was flagged


def test_a_marker_is_not_part_of_a_description(doc):
    mark_all(doc)
    assert all("⚑" not in d for _, d, _, _ in titles(doc))


def test_striking_an_item_keeps_its_marker_and_changes_nothing_else(doc):
    marked = mark_all(doc)
    board = [{"normalized": sync.normalize("Terms of service"), "status": "Done"}]
    assert sync.sync_done_to_doc(board, str(doc), apply=True) == 1
    out = doc.read_bytes()
    assert b"**~~Terms of service~~** \xe2\x80\x94 words " + FLAG + b"w3" in out
    assert wl.strip_markers(out).replace(b"**~~Terms of service~~**", b"**Terms of service**") == wl.strip_markers(marked)
    assert out.endswith(b"no newline after me " + FLAG + b"w4")          # the last line still has no newline


def test_an_unchanged_file_is_not_rewritten_and_leaves_no_backup(doc, tmp_path):
    before = doc.stat().st_mtime_ns
    assert sync.sync_done_to_doc([], str(doc), apply=True) == 0
    assert doc.stat().st_mtime_ns == before and not wio.backup_dir_for(doc).exists()


def test_a_marker_added_after_the_sync_looked_is_not_erased_by_the_sync_writing(doc):
    """The old script read the whole file, computed, and wrote its stale copy back: a marker put on in between vanished."""
    board = [{"normalized": sync.normalize("Terms of service"), "status": "Done"}]
    assert sync.sync_done_to_doc(board, str(doc), apply=False) == 1            # it looked: one line to strike
    wio.safe_write(doc, lambda d: wl.send(d, wl.items(d)[0].clean), backup_dir=doc.parent / "b")     # then a card is sent
    assert sync.sync_done_to_doc(board, str(doc), apply=True) == 1
    out = doc.read_bytes()
    assert FLAG + b"w1" in out and b"**~~Terms of service~~**" in out


def test_the_sync_writes_a_backup_of_what_it_overwrote(doc, tmp_path):
    board = [{"normalized": sync.normalize("Terms of service"), "status": "Done"}]
    sync.sync_done_to_doc(board, str(doc), apply=True)
    backups = list(wio.backup_dir_for(doc).iterdir())
    assert len(backups) == 1 and backups[0].read_bytes() == DOC


def test_crlf_and_a_missing_final_newline_survive_a_strike(tmp_path, monkeypatch):
    monkeypatch.setattr(wio, "DEFAULT_BACKUP_DIR", tmp_path / "backups")
    p = tmp_path / "100days.md"
    p.write_bytes(DOC.replace(b"\n", b"\r\n"))
    board = [{"normalized": sync.normalize("Terms of service"), "status": "Done"}]
    sync.sync_done_to_doc(board, str(p), apply=True)
    out = p.read_bytes()
    assert out.count(b"\r\n") == DOC.count(b"\n") and not out.endswith(b"\n")
    assert b"**~~Terms of service~~** \xe2\x80\x94 words\r\n" in out


def test_a_bulk_strike_is_not_blocked_by_the_marker_size_guard(tmp_path, monkeypatch):
    monkeypatch.setattr(wio, "DEFAULT_BACKUP_DIR", tmp_path / "backups")
    body = b"## 2. Broken\n\n### Must\n\n" + b"".join(b"- **Item %03d** \xe2\x80\x94 x\n" % i for i in range(80))
    p = tmp_path / "100days.md"
    p.write_bytes(body)
    board = [{"normalized": sync.normalize(f"Item {i:03d}"), "status": "Done"} for i in range(80)]
    assert sync.sync_done_to_doc(board, str(p), apply=True) == 80
    assert p.read_bytes().count(b"~~") == 160


# ---- the other sync script (mark-done), which had no test at all

spec2 = importlib.util.spec_from_file_location("sync_mark_done_for_wave", ROOT / "scripts" / "sync-100days-mark-done.py")
mark_done = importlib.util.module_from_spec(spec2)
sys.modules["sync_mark_done_for_wave"] = mark_done
spec2.loader.exec_module(mark_done)


def test_mark_done_strikes_through_the_item_keeps_its_marker_and_writes_one_backup(doc, monkeypatch):
    marked = mark_all(doc)
    monkeypatch.setattr(mark_done, "FILE", str(doc))
    n = mark_done.strike_in_doc({"Terms of service"}, apply=True)
    after = doc.read_bytes()
    assert n == 1 and b"**~~Terms of service~~**" in after
    assert wl.strip_markers(after).replace(b"~~", b"") == wl.strip_markers(marked)        # only the strike changed
    marker_before = [i.marker for i in wl.items(marked)]
    assert [i.marker for i in wl.items(after)] == marker_before                           # every marker survived, same cards
    backups = list(wio.backup_dir_for(doc).iterdir())
    assert len(backups) == 1 and backups[0].read_bytes() == marked


def test_mark_done_without_apply_writes_nothing(doc, monkeypatch):
    monkeypatch.setattr(mark_done, "FILE", str(doc))
    before = doc.read_bytes()
    assert mark_done.strike_in_doc({"Terms of service"}, apply=False) == 1
    assert doc.read_bytes() == before and not wio.backup_dir_for(doc).exists()
