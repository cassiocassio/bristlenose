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


def test_the_guard_refuses_the_file_it_is_told_to_protect_and_a_hard_link_to_it(doc, tmp_path):
    """On a stand-in file, never the owner's real one: a regression in the guard must not write their backlog."""
    with pytest.raises(wl.Refusal) as e:
        wio.safe_write(doc, send(0), backup_dir=tmp_path / "b", forbid=doc)
    assert e.value.code == "forbidden_target" and doc.read_bytes() == BODY
    link = tmp_path / "other-name.md"
    os.link(doc, link)
    with pytest.raises(wl.Refusal) as e:
        wio.safe_write(link, send(0), backup_dir=tmp_path / "b", forbid=doc)
    assert e.value.code == "forbidden_target" and doc.read_bytes() == BODY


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
    with pytest.raises(wl.Refusal) as e:                      # said plainly, not as a crash the page can only call "internal"
        w(doc, send(0), tmp_path)
    assert e.value.code == "write_failed"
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
    kept = {p.name for p in made[: wio.KEEP_NEWEST]}
    assert kept <= left                                                   # the newest KEEP_NEWEST are all still there
    assert made[-1].name in left                                          # and so is the oldest of that day: the file before the day's first write
    assert sum(n.startswith("100days-2026") for n in left) == wio.KEEP_NEWEST + 1 + 1     # + the oldest of the day + the older day's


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


# ---- what the Fable review found (30 Nov 2026) ------------------------------------------------------------------------

def test_a_file_name_that_matches_the_pattern_but_is_no_date_does_not_stop_every_write(doc, tmp_path):
    b = tmp_path / "backups"
    b.mkdir()
    odd = b / "100days-20261399T999999Z-deadbeef.md"
    odd.write_bytes(b"x")
    assert w(doc, send(0), tmp_path).changed and odd.exists()


def test_the_backup_just_taken_is_never_the_one_pruned(doc, tmp_path):
    b = tmp_path / "backups"
    b.mkdir()
    now = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)
    for i in range(wio.KEEP_NEWEST + 5):               # fifty-five backups stamped LATER than now (a clock stepped back)
        ts = now + timedelta(hours=1, minutes=i)
        (b / f"100days-{ts:%Y%m%dT%H%M%S}Z-{i:08x}.md").write_bytes(b"x")
    r = wio.safe_write(doc, send(0), backup_dir=b, forbid=REAL, now=now)
    assert r.backup.exists() and r.backup.read_bytes() == BODY


def test_the_first_backup_of_a_day_survives_a_day_of_clicks(doc, tmp_path):
    """Hand edits made overnight exist only in the backup taken before the day's first write: it must not be pruned."""
    b = tmp_path / "backups"
    now = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)
    first = wio.safe_write(doc, send(0), backup_dir=b, forbid=REAL, now=now).backup
    for i in range(wio.KEEP_NEWEST + 5):
        t = now + timedelta(minutes=i + 1)
        wio.safe_write(doc, lambda d, i=i: wl.set_state(d, 1, "doing" if i % 2 == 0 else "todo"), backup_dir=b, forbid=REAL, now=t)
    assert first.exists() and first.read_bytes() == BODY


def test_a_program_that_wrote_into_the_old_file_after_our_replace_is_not_lost_silently(doc, tmp_path, monkeypatch):
    """An editor with the file open appends after we replaced it: its bytes go to the old, unnamed file. They are saved."""
    theirs = open(doc, "r+b")                         # their open descriptor, from before our write
    real_replace = os.replace

    def replace_then_they_write(src, dst):
        real_replace(src, dst)
        if Path(dst) == doc:                          # not the backup's own rename
            theirs.seek(0, 2)
            theirs.write(b"- their late line\n")
            theirs.flush()
    monkeypatch.setattr(wio.os, "replace", replace_then_they_write)
    try:
        with pytest.raises(wl.Refusal) as e:
            w(doc, send(0), tmp_path)
    finally:
        theirs.close()
    assert e.value.code == "file_changed_late"
    rescue = [p for p in (tmp_path / "backups").iterdir() if "LATE" in p.name]
    assert len(rescue) == 1 and rescue[0].read_bytes() == BODY + b"- their late line\n"
    assert wio._BACKUP_NAME.match(rescue[0].name) is None            # the pruner never counts or deletes it


def test_a_file_with_two_names_is_refused_not_split(doc, tmp_path):
    os.link(doc, tmp_path / "second-name.md")
    with pytest.raises(wl.Refusal) as e:
        w(doc, send(0), tmp_path)
    assert e.value.code == "hard_linked" and doc.read_bytes() == BODY


def test_two_processes_writing_one_file_lose_nothing(tmp_path):
    """The server and the board sync are separate processes: each flags half the items at once, retrying a refusal."""
    import subprocess
    items = b"".join(b"- **Item %02d** text\n" % i for i in range(40))
    p = tmp_path / "100days.md"
    p.write_bytes(items)
    code = (
        "import sys; sys.path.insert(0, __SCRIPTS__)\n"
        "import wave_io as wio, wave_lib as wl\n"
        "from pathlib import Path\n"
        "path, parity, bk = Path(sys.argv[1]), int(sys.argv[2]), Path(sys.argv[3])\n"
        "for i in range(parity, 40, 2):\n"
        "    key = b'- **Item %02d** text' % i\n"
        "    while True:\n"
        "        try:\n"
        "            wio.safe_write(path, lambda d: wl.send(d, key), backup_dir=bk); break\n"
        "        except wl.Refusal as e:\n"
        "            assert e.code == 'file_changed', e.code\n").replace("__SCRIPTS__", repr(str(ROOT / "scripts")))
    procs = [subprocess.Popen([sys.executable, "-c", code, str(p), str(k), str(tmp_path / "bk")]) for k in (0, 1)]
    assert [pr.wait(timeout=120) for pr in procs] == [0, 0]
    out = p.read_bytes()
    cards = sorted(it.marker.card for it in wl.items(out))
    assert cards == list(range(1, 41)) and wl.strip_markers(out) == items


# ---- the review's finds (30 Nov 2026) -------------------------------------------------------------------------------

def test_a_second_writer_that_cannot_get_the_lock_in_time_is_told_busy_and_writes_nothing(doc, tmp_path, monkeypatch):
    import fcntl
    monkeypatch.setattr(wio, "LOCK_WAIT_SECONDS", 0.2)
    lock_dir = (tmp_path / "backups").parent
    lock_dir.mkdir(exist_ok=True)
    holder = os.open(lock_dir / ".wave.lock", os.O_RDWR | os.O_CREAT, 0o600)       # another process holds the lock
    fcntl.flock(holder, fcntl.LOCK_EX)
    try:
        with pytest.raises(wl.Refusal) as e:
            w(doc, send(0), tmp_path)
    finally:
        os.close(holder)
    assert e.value.code == "busy" and doc.read_bytes() == BODY


@pytest.mark.parametrize("fail_at", ["open", "replace"])
def test_a_locked_or_unwritable_file_is_a_plain_refusal_not_a_crash(doc, tmp_path, monkeypatch, fail_at):
    if fail_at == "replace":
        def nope(src, dst):
            if Path(dst) == doc:
                raise PermissionError(1, "Operation not permitted")
            return os.rename(src, dst)
        monkeypatch.setattr(wio.os, "replace", nope)
    else:
        real_open = os.open

        def no_temp(path, flags, *a, **k):
            if str(path).endswith(".wave.tmp"):
                raise OSError(errno.EROFS, "Read-only file system")
            return real_open(path, flags, *a, **k)
        monkeypatch.setattr(wio.os, "open", no_temp)
    with pytest.raises(wl.Refusal) as e:
        w(doc, send(0), tmp_path)
    assert e.value.code == "write_failed" and doc.read_bytes() == BODY and not list(doc.parent.glob(".100days.md.*.wave.tmp"))


def _late_writer(doc, monkeypatch):
    theirs = open(doc, "r+b")
    real_replace = os.replace

    def replace_then_they_write(src, dst):
        real_replace(src, dst)
        if Path(dst) == doc:
            theirs.seek(0, 2)
            theirs.write(b"- their late line\n")
            theirs.flush()
    monkeypatch.setattr(wio.os, "replace", replace_then_they_write)
    return theirs


def test_the_rescue_file_is_private_and_a_failure_to_keep_it_is_said_not_hidden(doc, tmp_path, monkeypatch):
    theirs = _late_writer(doc, monkeypatch)
    try:
        with pytest.raises(wl.Refusal) as e:
            w(doc, send(0), tmp_path)
    finally:
        theirs.close()
    assert e.value.code == "file_changed_late"
    (rescue,) = [p for p in (tmp_path / "backups").iterdir() if "LATE" in p.name]
    assert stat.S_IMODE(rescue.stat().st_mode) == 0o600


def test_when_the_rescue_file_cannot_be_written_the_answer_says_the_marker_is_written_and_the_bytes_are_not(doc, tmp_path, monkeypatch):
    theirs = _late_writer(doc, monkeypatch)
    real_open = os.open

    def no_late(path, flags, *a, **k):
        if "LATE" in str(path):
            raise OSError(errno.ENOSPC, "No space left on device")
        return real_open(path, flags, *a, **k)
    monkeypatch.setattr(wio.os, "open", no_late)
    try:
        with pytest.raises(wl.Refusal) as e:
            w(doc, send(0), tmp_path)
    finally:
        theirs.close()
    assert e.value.code == "file_changed_late_lost"
    assert b"\xe2\x9a\x91w1" in doc.read_bytes()                           # the marker did land: the page must not say "nothing was written"


def test_each_file_has_its_own_backup_folder_so_a_trial_copy_cannot_push_the_real_ones_out(tmp_path):
    a, b = tmp_path / "a" / "100days.md", tmp_path / "b" / "100days.md"
    for f in (a, b):
        f.parent.mkdir()
        f.write_bytes(BODY)
    assert wio.backup_dir_for(a) != wio.backup_dir_for(b) and wio.backup_dir_for(a) == wio.backup_dir_for(a)
    assert wio.backup_dir_for(a).parent == wio.DEFAULT_BACKUP_DIR


def test_the_autouse_redirect_keeps_tests_out_of_the_owners_backup_folder():
    assert Path.home() / "bristlenose-home" not in wio.DEFAULT_BACKUP_DIR.parents and wio.DEFAULT_BACKUP_DIR != Path.home() / "bristlenose-home" / "backups" / "100days"
