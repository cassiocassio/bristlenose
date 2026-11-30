"""scripts/wave_io.py: the only safe way to change the backlog file. Every test works on a copy under tmp_path; the
`forbid` guard is what stops a test from ever reaching the real file."""

from __future__ import annotations

import errno
import os
import stat
import sys
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import wave_io as wio  # noqa: E402
import wave_lib as wl  # noqa: E402

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="fchmod, O_NOFOLLOW and POSIX permissions: the owner's Mac")
REAL = Path.home() / "Code" / "bristlenose" / "docs" / "private" / "100days.md"
FLAG = b"\xe2\x9a\x91"
# fsync calls in one write: 1 the backup file, 2 the backup folder, 3 our temp file (the moment before the final check)
TEMP_FSYNC = 3
BODY = (b"# T\n\n## 2. Broken\n\n### Must\n\n- **One** \xe2\x80\x94 first\n- **Two** \xe2\x80\x94 second\n"
        b"- **Three** \xe2\x80\x94 third\n")


@pytest.fixture
def doc(tmp_path):
    p = tmp_path / "100days.md"
    p.write_bytes(BODY)
    os.chmod(p, 0o644)
    return p


def send(n):
    return lambda data: wl.send(data, wl.items(data)[n].clean)


def w(doc, mutate, tmp_path, **kw):
    return wio.safe_write(doc, mutate, backup_dir=tmp_path / "backups", forbid=REAL, **kw)


def test_a_write_changes_the_file_and_makes_a_verified_backup_of_the_bytes_before(doc, tmp_path):
    r = w(doc, send(0), tmp_path)
    assert r.changed and doc.read_bytes() == wl.send(BODY, wl.items(BODY)[0].clean)
    assert r.backup.read_bytes() == BODY and stat.S_IMODE(r.backup.stat().st_mode) == 0o600
    assert r.backup.parent == tmp_path / "backups"


def test_a_backup_that_did_not_come_out_whole_stops_the_write_and_leaves_the_file_and_no_backup(doc, tmp_path, monkeypatch):
    """The mutation check found nothing failing when the backup check was removed: a disk that loses a byte must stop us."""
    real_fdopen = os.fdopen

    class Short:
        def __init__(self, fh):
            self._fh = fh

        def __enter__(self):
            self._fh.__enter__()
            return self

        def __exit__(self, *a):
            return self._fh.__exit__(*a)

        def write(self, b):
            return self._fh.write(b[:-1])             # the disk drops the last byte

        def __getattr__(self, name):
            return getattr(self._fh, name)

    monkeypatch.setattr(wio.os, "fdopen", lambda fd, mode="r", *a, **k: Short(real_fdopen(fd, mode, *a, **k)))
    with pytest.raises(wl.Refusal) as e:
        w(doc, send(0), tmp_path)
    assert e.value.code == "backup_failed"
    assert doc.read_bytes() == BODY
    backups = tmp_path / "backups"
    assert not backups.exists() or list(backups.iterdir()) == []


def test_an_operation_that_changes_nothing_writes_and_backs_up_nothing(doc, tmp_path):
    first = w(doc, send(0), tmp_path)
    before = sorted((tmp_path / "backups").iterdir())
    m = doc.stat().st_mtime_ns
    r = w(doc, send(0), tmp_path)                        # already in the wave: idempotent
    assert not r.changed and r.backup is None
    assert sorted((tmp_path / "backups").iterdir()) == before and doc.stat().st_mtime_ns == m and first.changed


def test_the_files_permissions_are_kept(doc, tmp_path):
    os.chmod(doc, 0o640)
    w(doc, send(0), tmp_path)
    assert stat.S_IMODE(doc.stat().st_mode) == 0o640


def test_a_symlinked_target_is_refused_and_the_link_is_left_alone(tmp_path):
    real = tmp_path / "real.md"
    real.write_bytes(BODY)
    link = tmp_path / "100days.md"
    link.symlink_to(real)
    with pytest.raises(wl.Refusal) as e:
        w(link, send(0), tmp_path)
    assert e.value.code == "symlink" and link.is_symlink() and real.read_bytes() == BODY


def test_a_missing_file_is_refused(tmp_path):
    with pytest.raises(wl.Refusal) as e:
        w(tmp_path / "nope.md", send(0), tmp_path)
    assert e.value.code == "file_missing"


@pytest.mark.skipif(not REAL.exists(), reason="the real backlog is only on the owner's Mac")
def test_the_guard_refuses_the_real_file_and_a_hard_link_to_it(tmp_path):
    with pytest.raises(wl.Refusal) as e:
        wio.safe_write(REAL, send(0), backup_dir=tmp_path / "b", forbid=REAL)
    assert e.value.code == "forbidden_target"


def test_a_change_that_is_not_a_marker_sized_edit_is_refused(doc, tmp_path):
    with pytest.raises(wl.Refusal) as e:
        w(doc, lambda d: d + b"x" * 200, tmp_path)
    assert e.value.code == "internal_size_change" and doc.read_bytes() == BODY


def test_a_refusal_from_the_mutation_leaves_the_file_and_makes_no_backup(doc, tmp_path):
    with pytest.raises(wl.Refusal):
        w(doc, lambda d: wl.send(d, b"- **Nobody**"), tmp_path)
    assert doc.read_bytes() == BODY and not (tmp_path / "backups").exists()


# ---- someone else writes while we do ---------------------------------------------------------------------------------

def _edit_on_nth_fsync(monkeypatch, doc, n, new_bytes):
    real_fsync, calls = os.fsync, {"n": 0}

    def fsync(fd):
        calls["n"] += 1
        if calls["n"] == n:
            doc.write_bytes(new_bytes)                    # an editor saves between our last write and the final check
        return real_fsync(fd)
    monkeypatch.setattr(os, "fsync", fsync)


def test_an_external_save_before_the_final_check_is_never_overwritten(doc, tmp_path, monkeypatch):
    theirs = BODY + b"- **Added by someone else** \xe2\x80\x94 now\n"
    _edit_on_nth_fsync(monkeypatch, doc, TEMP_FSYNC, theirs)
    with pytest.raises(wl.Refusal) as e:
        w(doc, send(0), tmp_path)
    assert e.value.code == "file_changed" and doc.read_bytes() == theirs
    assert not list(doc.parent.glob(".100days.md.*.wave.tmp"))


def test_an_external_edit_that_keeps_size_and_mtime_is_still_caught_by_content(doc, tmp_path, monkeypatch):
    same_size = BODY.replace(b"first", b"FIRST")
    st = doc.stat()
    real_fsync, calls = os.fsync, {"n": 0}

    def fsync(fd):
        calls["n"] += 1
        if calls["n"] == TEMP_FSYNC:
            doc.write_bytes(same_size)
            os.utime(doc, ns=(st.st_atime_ns, st.st_mtime_ns))   # an editor that preserves the time
        return real_fsync(fd)
    monkeypatch.setattr(os, "fsync", fsync)
    with pytest.raises(wl.Refusal) as e:
        w(doc, send(0), tmp_path)
    assert e.value.code == "file_changed" and doc.read_bytes() == same_size


def test_the_file_removed_and_recreated_mid_write_is_caught(doc, tmp_path, monkeypatch):
    real_fsync, calls = os.fsync, {"n": 0}

    def fsync(fd):
        calls["n"] += 1
        if calls["n"] == TEMP_FSYNC:
            os.unlink(doc)
            doc.write_bytes(BODY)                          # same bytes, new inode (an editor that saves by replacing)
        return real_fsync(fd)
    monkeypatch.setattr(os, "fsync", fsync)
    with pytest.raises(wl.Refusal) as e:
        w(doc, send(0), tmp_path)
    assert e.value.code == "file_changed" and doc.read_bytes() == BODY


# ---- failure leaves the original -------------------------------------------------------------------------------------

def test_a_full_disk_while_writing_leaves_the_original_and_no_temp(doc, tmp_path, monkeypatch):
    real_fsync, calls = os.fsync, {"n": 0}

    def fsync(fd):
        calls["n"] += 1
        if calls["n"] == TEMP_FSYNC:
            raise OSError(errno.ENOSPC, "No space left on device")
        return real_fsync(fd)
    monkeypatch.setattr(os, "fsync", fsync)
    with pytest.raises(OSError):
        w(doc, send(0), tmp_path)
    assert doc.read_bytes() == BODY and not list(doc.parent.glob(".100days.md.*.wave.tmp"))


def test_a_crash_at_the_replace_leaves_the_original_and_no_temp(doc, tmp_path, monkeypatch):
    def boom(src, dst):
        raise KeyboardInterrupt
    monkeypatch.setattr(os, "replace", boom)
    with pytest.raises(KeyboardInterrupt):
        w(doc, send(0), tmp_path)
    assert doc.read_bytes() == BODY and not list(doc.parent.glob(".100days.md.*.wave.tmp"))


def test_a_stale_temp_from_a_killed_run_is_cleaned_and_a_fresh_one_is_left(doc, tmp_path):
    old = doc.parent / ".100days.md.1.2.wave.tmp"
    new = doc.parent / ".100days.md.3.4.wave.tmp"
    mine = doc.parent / "100days.md.pre-launch"                 # the owner's own hand-made backup: never touched
    for p in (old, new, mine):
        p.write_bytes(b"x")
    os.utime(old, (time.time() - 7200,) * 2)
    w(doc, send(0), tmp_path)
    assert not old.exists() and new.exists() and mine.exists()


def test_a_backup_failure_stops_the_write(doc, tmp_path, monkeypatch):
    monkeypatch.setattr(wio, "_write_backup", lambda *a, **k: (_ for _ in ()).throw(wl.Refusal("backup_failed")))
    with pytest.raises(wl.Refusal):
        w(doc, send(0), tmp_path)
    assert doc.read_bytes() == BODY


# ---- backups --------------------------------------------------------------------------------------------------------

def test_prune_keeps_the_newest_and_the_newest_per_london_day_and_only_touches_its_own_names(tmp_path):
    b = tmp_path / "b"
    b.mkdir()
    now = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)
    made = []
    for i in range(wio.KEEP_NEWEST + 20):
        ts = now - timedelta(minutes=i)
        p = b / f"100days-{ts:%Y%m%dT%H%M%S}Z-{i:08x}.md"
        p.write_bytes(b"x")
        made.append(p)
    day_old = b / f"100days-{now - timedelta(days=5):%Y%m%dT%H%M%S}Z-{999:08x}.md"
    day_old.write_bytes(b"x")
    foreign = [b / "100days.md.pre-launch", b / "notes.txt", b / "100days-bad-name.md"]
    for f in foreign:
        f.write_bytes(b"x")
    wio.prune_backups(b, now)
    left = {p.name for p in b.iterdir()}
    assert day_old.name in left                                           # the newest of an older day survives
    assert all(f.name in left for f in foreign)
    assert sum(n.startswith("100days-2026") for n in left) < wio.KEEP_NEWEST + 20 + 1


def test_a_day_is_a_london_day(tmp_path):
    # 23:30 UTC on 30 June is 00:30 on 1 July in London; the first backup of 1 July, not the last of 30 June
    a = datetime(2026, 6, 30, 22, 0, tzinfo=timezone.utc)
    b = datetime(2026, 6, 30, 23, 30, tzinfo=timezone.utc)
    assert wio._london_day(a) != wio._london_day(b)


# ---- many writers in one process ------------------------------------------------------------------------------------

def test_threads_hammering_one_file_lose_no_update_and_keep_every_other_byte(doc, tmp_path):
    big = b"".join(b"- **Item %03d** \xe2\x80\x94 text %d\n" % (i, i) for i in range(60))
    doc.write_bytes(big)
    errors: list[BaseException] = []

    def work(start):
        for i in range(start, 60, 6):
            try:
                w(doc, lambda d, i=i: wl.send(d, wl.items(d)[i].clean), tmp_path)
            except BaseException as e:      # noqa: BLE001
                errors.append(e)

    ts = [threading.Thread(target=work, args=(s,)) for s in range(6)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert not errors
    final = doc.read_bytes()
    assert wl.strip_markers(final) == big
    cards = [b["card"] for b in wl.board(final)]
    assert sorted(cards) == list(range(1, 61))                           # 60 items, 60 distinct cards, nothing lost
