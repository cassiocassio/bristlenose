"""A Re-analyse killed on this Mac, put back by the next start, opens again.

Row 61 (19 Dec 2026): `run --clean` set the report aside and was killed. The next
serve start put the report back with the dead run's history appended but not its
`run.pid`, so the history ended in a `run_started` nobody could vouch for and every
later start refused the study as unverifiable. Built for real here: a real stash, a
real run lifecycle in a second process, a SIGKILL, the real reclaim and the real
startup check. A run another Mac started still refuses.
"""

from __future__ import annotations

import errno
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from bristlenose.events import RunFailedEvent, RunStartedEvent, events_path, read_events
from bristlenose.run_lifecycle import pid_file_path
from bristlenose.utils import output_backup
from bristlenose.utils.study_startup import (
    StartupRefusal,
    StudyStartupRefusedError,
    require_study_startup,
    startup_refusal,
)

_REPO = Path(__file__).resolve().parent.parent

#: A finished analysis: one completed run, as the report set aside will hold.
_ANALYSE = '''
import sys
from pathlib import Path
from bristlenose.events import KindEnum
from bristlenose.run_lifecycle import run_lifecycle
out = Path(sys.argv[1])
with run_lifecycle(out, KindEnum.RUN, install_signal_handlers=False):
    (out / "report.html").write_text("the old report", encoding="utf-8")
'''

#: A Re-analyse as the CLI orders it: check, set the report aside, start the run
#: (run_started + run.pid), then wait on stdin to be killed.
_REANALYSE = '''
import os, sys
from pathlib import Path
from bristlenose.events import KindEnum
from bristlenose.run_lifecycle import run_lifecycle
from bristlenose.utils import output_backup
from bristlenose.utils.study_startup import require_study_startup
out = Path(sys.argv[1])
require_study_startup(out)
assert output_backup.stash(out) is not None
with run_lifecycle(out, KindEnum.RUN, _startup_checked=True):
    os.write(1, b"running\\n")
    sys.stdin.readline()
'''


def _python(code: str, out: Path) -> subprocess.Popen[str]:
    return subprocess.Popen(
        [sys.executable, "-c", code, str(out)], cwd=_REPO, text=True,
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    )


def _strand_a_reanalyse(out: Path) -> None:
    """The row-61 state: a report set aside, and the run that set it aside SIGKILLed."""
    p = _python(_ANALYSE, out)
    _, err = p.communicate(timeout=120)
    assert p.returncode == 0, err
    child = _python(_REANALYSE, out)
    line = child.stdout.readline().strip() if child.stdout else ""
    if line != "running":
        child.kill()
        _, err = child.communicate(timeout=30)
        raise AssertionError(f"child said {line!r}:\n{err}")
    child.kill()  # SIGKILL: no handler, no terminus, the marker stays
    child.communicate(timeout=30)
    assert output_backup.backup_path_for(out).is_dir()
    assert pid_file_path(out).is_file()
    assert isinstance(read_events(events_path(out))[-1], RunStartedEvent)


def _serve_start(out: Path) -> output_backup.RestoreOutcome:
    """What `create_app` does with a study before anything writes to it."""
    require_study_startup(out)
    return output_backup.reclaim_after_crash(out)


#: A test that needs a run closed: off macOS nothing is proof of death, so none is.
_CLOSES = pytest.mark.skipif(sys.platform != "darwin",
                             reason="only macOS (no PID namespaces) has a proof of death")


@pytest.fixture()
def out(tmp_path: Path) -> Path:
    return tmp_path / "study" / "bristlenose-output"


@_CLOSES
def test_a_killed_reanalyse_put_back_by_serve_opens_again(out: Path) -> None:
    _strand_a_reanalyse(out)
    dead_run = read_events(events_path(out))[-1].run_id

    assert _serve_start(out) is output_backup.RestoreOutcome.RESTORED
    assert (out / "report.html").read_text(encoding="utf-8") == "the old report"
    assert not output_backup.backup_path_for(out).exists()
    # The dead run is closed with the terminus a later run would have given it.
    tail = read_events(events_path(out))[-1]
    assert isinstance(tail, RunFailedEvent) and tail.run_id == dead_run

    assert startup_refusal(out) is None
    assert _serve_start(out) is output_backup.RestoreOutcome.NOTHING_TO_DO
    assert startup_refusal(out) is None
    assert sum(isinstance(e, RunFailedEvent) for e in read_events(events_path(out))) == 1


@_CLOSES
def test_a_killed_reanalyse_put_back_by_the_next_run_opens_again(out: Path) -> None:
    _strand_a_reanalyse(out)
    assert output_backup.reclaim_stale(out) is output_backup.RestoreOutcome.RESTORED
    assert isinstance(read_events(events_path(out))[-1], RunFailedEvent)
    assert startup_refusal(out) is None


def _make_foreign(out: Path) -> None:
    marker = json.loads(pid_file_path(out).read_text(encoding="utf-8"))
    marker["machine_id"] = "another-mac"
    pid_file_path(out).write_text(json.dumps(marker), encoding="utf-8")


def test_a_reanalyse_another_mac_started_still_refuses_at_serve_start(out: Path) -> None:
    _strand_a_reanalyse(out)
    _make_foreign(out)
    with pytest.raises(StudyStartupRefusedError) as e:
        _serve_start(out)
    assert e.value.reason is StartupRefusal.FOREIGN_UNFINISHED
    assert output_backup.backup_path_for(out).is_dir()  # nothing moved


def test_a_put_back_never_closes_another_macs_run(out: Path) -> None:
    """Even where a reclaim puts the report back, a foreign run stays unfinished."""
    _strand_a_reanalyse(out)
    _make_foreign(out)
    assert output_backup.reclaim_stale(out) is output_backup.RestoreOutcome.RESTORED
    assert isinstance(read_events(events_path(out))[-1], RunStartedEvent)
    assert startup_refusal(out) is StartupRefusal.UNVERIFIED_UNFINISHED


# ── a run is closed only on proof that its process is gone (review, 19 Dec 2026) ──
#
# "Cannot inspect" is not "dead", and a start string that differs is not a reused pid: a
# live run's marker can carry the ISO time its first lookup fell back to, or `ps` text read
# in another time zone. Closing a live run lets a second writer in, which 0.49.0 never did.
# So only "no such process" closes one; everything else stays open and refuses as in 0.49.0.

def _closed(out: Path) -> bool:
    return isinstance(read_events(events_path(out))[-1], RunFailedEvent)


def _name_in_marker(out: Path, pid: int, start_time: str) -> None:
    marker = json.loads(pid_file_path(out).read_text(encoding="utf-8"))
    marker.update(pid=pid, start_time=start_time)
    pid_file_path(out).write_text(json.dumps(marker), encoding="utf-8")


@pytest.mark.parametrize(
    ("exists", "closed"),
    [
        pytest.param(False, True, id="no-such-process", marks=_CLOSES),
        pytest.param(None, False, id="cannot-inspect"),  # EPERM, or anything unknown
        pytest.param(True, False, id="exists"),  # the run, or a reused pid: no telling
    ],
)
def test_a_put_back_closes_the_run_only_when_no_process_has_its_pid(
    out: Path, monkeypatch, exists, closed,
) -> None:
    _strand_a_reanalyse(out)
    monkeypatch.setattr(output_backup, "_pid_exists", lambda pid: exists)
    assert output_backup.reclaim_stale(out) is output_backup.RestoreOutcome.RESTORED
    assert _closed(out) is closed
    expected = None if closed else StartupRefusal.UNVERIFIED_UNFINISHED
    assert startup_refusal(out) is expected


def test_a_live_run_whose_marker_holds_an_iso_start_time_is_not_closed(out: Path) -> None:
    """Codex's repro: a run whose first lookup failed records its ISO start time, so the
    reclaim reads it as dead and puts the report back under it. It must stay open."""
    from bristlenose.events import _now_iso

    _strand_a_reanalyse(out)
    _name_in_marker(out, os.getpid(), _now_iso())
    assert output_backup.reclaim_stale(out) is output_backup.RestoreOutcome.RESTORED
    assert not _closed(out)
    assert startup_refusal(out) is StartupRefusal.UNVERIFIED_UNFINISHED


def test_a_live_run_whose_marker_holds_ps_text_is_not_closed(out: Path) -> None:
    _strand_a_reanalyse(out)
    live = _python("import sys; sys.stdin.readline()", out)
    try:
        _name_in_marker(out, live.pid, "Sat Dec 19 09:00:00 2026")
        assert output_backup.reclaim_stale(out) is output_backup.RestoreOutcome.RESTORED
        assert not _closed(out)
        assert startup_refusal(out) is StartupRefusal.UNVERIFIED_UNFINISHED
    finally:
        live.kill()
        live.communicate(timeout=30)


@pytest.mark.parametrize(
    ("field", "value"),
    [("run_id", "another-run"), ("start_time", ""), ("start_time", "   ")],
    ids=["another-run-id", "empty-start-time", "blank-start-time"],
)
def test_a_marker_that_does_not_name_this_run_is_not_closed(out: Path, field, value) -> None:
    """Its process is gone, but the marker is not this run's, or proves nothing."""
    _strand_a_reanalyse(out)
    gone = subprocess.Popen([sys.executable, "-c", "pass"])
    gone.wait(timeout=30)
    marker = json.loads(pid_file_path(out).read_text(encoding="utf-8"))
    marker.update({"pid": gone.pid, field: value})
    pid_file_path(out).write_text(json.dumps(marker), encoding="utf-8")
    assert output_backup.reclaim_stale(out) is output_backup.RestoreOutcome.RESTORED
    assert not _closed(out)
    assert startup_refusal(out) is StartupRefusal.UNVERIFIED_UNFINISHED


def test_a_mac_that_cannot_name_itself_closes_nothing(out: Path, monkeypatch) -> None:
    """No machine id here, none in the marker: two unknowns are not a match."""
    _strand_a_reanalyse(out)
    gone = subprocess.Popen([sys.executable, "-c", "pass"])
    gone.wait(timeout=30)
    marker = json.loads(pid_file_path(out).read_text(encoding="utf-8"))
    assert marker["run_id"] == read_events(events_path(out))[-1].run_id
    assert marker["start_time"].strip()
    marker.update(pid=gone.pid, machine_id=None)
    pid_file_path(out).write_text(json.dumps(marker), encoding="utf-8")
    monkeypatch.setattr("bristlenose.utils.machine_identity.machine_id", lambda: None)
    assert output_backup.reclaim_stale(out) is output_backup.RestoreOutcome.RESTORED
    assert not _closed(out)
    assert startup_refusal(out) is StartupRefusal.UNVERIFIED_UNFINISHED


@_CLOSES
def test_a_run_whose_process_has_gone_is_closed(out: Path) -> None:
    _strand_a_reanalyse(out)
    gone = subprocess.Popen([sys.executable, "-c", "pass"])
    gone.wait(timeout=30)
    _name_in_marker(out, gone.pid, "Sat Dec 19 09:00:00 2026")
    assert output_backup.reclaim_stale(out) is output_backup.RestoreOutcome.RESTORED
    assert _closed(out)
    assert startup_refusal(out) is None


@pytest.mark.skipif(sys.platform != "darwin" or os.geteuid() == 0,
                    reason="root may signal pid 1; off macOS nothing is proof")
def test_a_process_this_user_cannot_signal_is_not_proof_of_death() -> None:
    """The real answer for pid 1 (launchd/init, another user's): it exists, unprovably."""
    assert output_backup._pid_exists(1) is None


@pytest.mark.parametrize("platform", ["linux", "win32", "freebsd14"])
def test_off_macos_nothing_is_proof_of_death(monkeypatch, platform: str) -> None:
    """Linux: a container or cloned VM sharing the machine id sees ESRCH for a writer alive
    in another PID namespace. Windows: `os.kill` would end the process. Even a pid that has
    gone proves nothing there."""
    gone = subprocess.Popen([sys.executable, "-c", "pass"])
    gone.wait(timeout=30)
    monkeypatch.setattr(sys, "platform", platform)
    assert output_backup._pid_exists(gone.pid) is None


@pytest.mark.parametrize("err", [errno.EIO, errno.EINVAL], ids=["EIO", "EINVAL"])
def test_an_unknown_signal_error_is_not_proof_of_death(monkeypatch, err: int) -> None:
    def kill(pid: int, sig: int) -> None:
        raise OSError(err, os.strerror(err))

    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(os, "kill", kill)
    assert output_backup._pid_exists(12345) is None


@pytest.mark.skipif(sys.platform == "darwin", reason="the put-back off macOS")
def test_off_macos_a_killed_reanalyse_put_back_still_refuses(out: Path) -> None:
    """Linux and Windows keep 0.49.0's refusal on purpose: no proof of death there."""
    _strand_a_reanalyse(out)
    assert _serve_start(out) is output_backup.RestoreOutcome.RESTORED
    assert not _closed(out)
    assert startup_refusal(out) is StartupRefusal.UNVERIFIED_UNFINISHED


# ── a put-back cut off or failing part-way leaves no lock-out (review, 19 Dec 2026) ──


class _Killed(BaseException):
    """A kill -9 between two steps: nothing after it runs, no handler catches it."""


def _serve_twice(out: Path) -> None:
    for _ in range(2):
        _serve_start(out)
        assert startup_refusal(out) is None


@_CLOSES
def test_a_put_back_killed_after_the_history_is_across_still_opens(out: Path, monkeypatch) -> None:
    _strand_a_reanalyse(out)
    real = output_backup._append_onto

    def append_then_die(src: Path, dest: Path) -> bool:
        ok = real(src, dest)
        if dest.name == "pipeline-events.jsonl":
            raise _Killed
        return ok

    monkeypatch.setattr(output_backup, "_append_onto", append_then_die)
    with pytest.raises(_Killed):
        _serve_start(out)
    monkeypatch.undo()
    assert _closed(out)
    _serve_twice(out)


def test_a_put_back_killed_before_the_history_is_across_still_opens(out: Path, monkeypatch) -> None:
    _strand_a_reanalyse(out)

    def die(src: Path, dest: Path) -> bool:
        raise _Killed

    monkeypatch.setattr(output_backup, "_append_onto", die)
    with pytest.raises(_Killed):
        _serve_start(out)
    monkeypatch.undo()
    _serve_twice(out)


@_CLOSES
def test_a_terminus_that_will_not_write_is_not_a_plain_restore(out: Path, monkeypatch) -> None:
    """A full disk while closing the run: the restore says the history was not kept, and
    the run's tree, its marker in it, stays for the next run rather than being deleted."""
    import errno

    _strand_a_reanalyse(out)
    failed = output_backup.failed_path_for(out)

    def full(events_file: Path, event: object) -> None:
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr("bristlenose.run_lifecycle.append_event", full)
    outcome = _serve_start(out)
    monkeypatch.undo()
    assert outcome is output_backup.RestoreOutcome.RESTORED_WITHOUT_HISTORY
    assert pid_file_path(failed).is_file()
    assert not isinstance(read_events(events_path(out))[-1], RunStartedEvent)
    _serve_twice(out)
