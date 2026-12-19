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
