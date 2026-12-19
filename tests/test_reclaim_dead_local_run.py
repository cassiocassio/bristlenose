"""A Re-analyse killed on this Mac, put back by the next start, opens again.

Row 61 (19 Dec 2026): `run --clean` set the report aside and was killed. The next
serve start put the report back with the dead run's history appended but not its
`run.pid`, so the history ended in a `run_started` nobody could vouch for and every
later start refused the study as unverifiable. Built for real here: a real stash, a
real run lifecycle in a second process, a SIGKILL, the real reclaim and the real
startup check. A run another Mac started still refuses.
"""

from __future__ import annotations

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


@pytest.fixture()
def out(tmp_path: Path) -> Path:
    return tmp_path / "study" / "bristlenose-output"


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
# "Cannot inspect" is not "dead": a process another user owns answers EPERM, and a live
# run closed by a put-back would let a second writer in. Each kind of inspection answer
# is faked at the module's two seams: does the pid exist, and what started it.


def _fake_inspection(monkeypatch, *, exists: bool | None, token: str | None = None,
                     same_start: bool = False) -> None:
    def pid_exists(pid: int) -> bool | None:
        return exists

    def start_token(pid: int, recorded: str) -> str | None:
        return recorded if same_start else token

    monkeypatch.setattr(output_backup, "_pid_exists", pid_exists)
    monkeypatch.setattr(output_backup, "_start_token", start_token)


def _closed(out: Path) -> bool:
    return isinstance(read_events(events_path(out))[-1], RunFailedEvent)


@pytest.mark.parametrize(
    ("exists", "token", "same_start", "closed"),
    [
        (False, None, False, True),  # ESRCH: no such process
        (True, "another process", False, True),  # the pid was reused
        (None, None, False, False),  # EPERM or anything else: cannot inspect
        (True, None, False, False),  # it exists, its start time cannot be read
        (True, None, True, False),  # it is the run, alive
    ],
    ids=["no-such-process", "reused-pid", "cannot-inspect", "unreadable-start", "alive"],
)
def test_a_put_back_closes_the_run_only_on_proof_it_is_gone(
    out: Path, monkeypatch, exists, token, same_start, closed,
) -> None:
    _strand_a_reanalyse(out)
    _fake_inspection(monkeypatch, exists=exists, token=token, same_start=same_start)
    assert output_backup.reclaim_stale(out) is output_backup.RestoreOutcome.RESTORED
    assert _closed(out) is closed
    expected = None if closed else StartupRefusal.UNVERIFIED_UNFINISHED
    assert startup_refusal(out) is expected


@pytest.mark.skipif(sys.platform == "win32" or os.geteuid() == 0,
                    reason="root may signal pid 1; Windows has no signal 0")
def test_a_process_this_user_cannot_signal_is_not_proof_of_death() -> None:
    """The real answer for pid 1 (launchd/init, another user's): it exists, unprovably."""
    assert output_backup._pid_exists(1) is None


@pytest.mark.skipif(sys.platform == "win32", reason="nothing is proof on Windows")
def test_a_process_that_has_gone_is_proof_of_death() -> None:
    p = subprocess.Popen([sys.executable, "-c", "pass"])
    p.wait(timeout=30)
    assert output_backup._pid_exists(p.pid) is False


# ── a put-back cut off or failing part-way leaves no lock-out (review, 19 Dec 2026) ──


class _Killed(BaseException):
    """A kill -9 between two steps: nothing after it runs, no handler catches it."""


def _serve_twice(out: Path) -> None:
    for _ in range(2):
        _serve_start(out)
        assert startup_refusal(out) is None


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
