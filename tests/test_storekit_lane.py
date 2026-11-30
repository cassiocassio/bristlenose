"""test-storekit.sh must put every App Store/TestFlight copy back, whatever the suite does.

The lane unregisters the maintainer's installed TestFlight copy of the app for the
length of one Swift suite (desktop/scripts/test-storekit.sh). The suite is a
detail here; what these tests pin is that the copy is registered again after a
green run, a red run, a skipped run, and the next start after a crash, and that
a skip never reads as green. lsregister, the LaunchServices listing, pkill and
xcodebuild are all stand-ins: nothing here touches the real LaunchServices.
"""

from __future__ import annotations

import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(
    sys.platform == "win32", reason="the lane is macOS-only; its stand-ins are POSIX sh"
)

SCRIPT = Path(__file__).resolve().parents[1] / "desktop" / "scripts" / "test-storekit.sh"
_BASH = shutil.which("bash") or "bash"

# Registration state is a file of paths, one per line: the stand-in lsregister
# edits it and the stand-in lister prints it.
# It reads its stdin, as a real tool may: a caller loop that lets it would lose the rest
# of its list.
_LSREGISTER = """#!/bin/sh
echo "lsregister $*" >> "$CALLS"
cat > /dev/null
case "$1" in
  -u) [ "${LS_SLOW:-0}" = 1 ] && sleep 1
      grep -vxF -- "$2" "$REG" > "$REG.tmp"; mv "$REG.tmp" "$REG" ;;
  -f) [ "${LS_BROKEN:-0}" = 1 ] || echo "$3" >> "$REG" ;;
esac
exit 0
"""
_LISTER = """#!/bin/sh
[ "${LIST_FAIL:-0}" = 1 ] && exit 1
cat "$REG"
"""
_PKILL = """#!/bin/sh
echo "pkill $*" >> "$CALLS"
exit 0
"""
# Prints the verdict the MODE asks for, but only as "skipped" unless the lane's
# switch reached it the way xcodebuild hands it to the test host.
_XCODEBUILD = """#!/bin/sh
case " $* " in *" build-for-testing "*) exit 0 ;; esac
echo "registered during the run: $(tr '\\n' ',' < "$REG")" >> "$CALLS"
t="Test case 'EarlyAdopterStoreKitTests/renews()'"
if [ "${TEST_RUNNER_BN_STOREKIT_LANE:-}" != 1 ]; then
  echo "$t skipped on 'My Mac - Bristlenose (1)' (0.000 seconds)"; exit 0
fi
case "$MODE" in
  green) echo "$t passed on 'My Mac - Bristlenose (1)' (0.100 seconds)" ;;
  red) echo "$t failed on 'My Mac - Bristlenose (1)' (3.000 seconds)"; exit 65 ;;
  skip) echo "$t skipped on 'My Mac - Bristlenose (1)' (0.000 seconds)" ;;
  partial) echo "$t passed on 'My Mac - Bristlenose (1)' (0.100 seconds)"
           echo "Test case 'EarlyAdopterStoreKitTests/lapses()' skipped on 'My Mac - Bristlenose (1)' (0.000 seconds)" ;;
  empty) ;;
  slow) sleep 20; echo "$t passed on 'My Mac - Bristlenose (1)' (20.000 seconds)" ;;
esac
exit 0
"""


def _write_exec(path: Path, body: str) -> Path:
    path.write_text(body, encoding="utf-8")
    path.chmod(0o755)
    return path


def _app(root: Path, name: str, receipted: bool) -> str:
    app = root / name
    (app / "Contents").mkdir(parents=True)
    if receipted:
        (app / "Contents" / "_MASReceipt").mkdir()
        (app / "Contents" / "_MASReceipt" / "receipt").write_bytes(b"r")
    return str(app)


@pytest.fixture()
def lane(tmp_path: Path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    _write_exec(bin_dir / "xcodebuild", _XCODEBUILD)
    _write_exec(bin_dir / "pkill", _PKILL)
    lsregister = _write_exec(tmp_path / "lsregister", _LSREGISTER)
    lister = _write_exec(tmp_path / "list-copies", _LISTER)
    apps = tmp_path / "apps"
    testflight = _app(apps, "Bristlenose 2.app", receipted=True)
    store_copy = _app(apps, "Store/Bristlenose.app", receipted=True)
    dev_build = _app(apps, "Bristlenose.app", receipted=False)
    reg = tmp_path / "registered.txt"
    reg.write_text(f"{dev_build}\n{testflight}\n{store_copy}\n", encoding="utf-8")
    calls = tmp_path / "calls.txt"
    calls.write_text("", encoding="utf-8")
    marker = tmp_path / "cache" / "unregistered.txt"
    env = {
        **os.environ,
        "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
        "BN_LSREGISTER": str(lsregister),
        "BN_STOREKIT_LIST": str(lister),
        "BN_STOREKIT_MARKER": str(marker),
        "BN_LOG_DIR": str(tmp_path / "logs"),
        "REG": str(reg),
        "CALLS": str(calls),
    }

    def run(mode: str, **extra: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [_BASH, str(SCRIPT)],
            env={**env, "MODE": mode, **extra},
            capture_output=True,
            text=True,
            timeout=60,
        )

    def start(mode: str, **kwargs) -> subprocess.Popen[str]:
        return subprocess.Popen([_BASH, str(SCRIPT)], env={**env, "MODE": mode}, text=True,
                                **kwargs)

    def registered() -> list[str]:
        return [p for p in reg.read_text(encoding="utf-8").splitlines() if p]

    return {
        "run": run,
        "start": start,
        "env": env,
        "store_copy": store_copy,
        "registered": registered,
        "calls": lambda: calls.read_text(encoding="utf-8"),
        "marker": marker,
        "reg": reg,
        "testflight": testflight,
        "dev_build": dev_build,
    }


def test_green_run_unregisters_only_the_receipted_copy_then_puts_it_back(lane):
    result = lane["run"]("green")
    assert result.returncode == 0, result.stderr
    calls = lane["calls"]()
    # During the suite only the dev build is registered: the receipted copy is out.
    assert f"registered during the run: {lane['dev_build']}," in calls
    assert f"lsregister -u {lane['testflight']}" in calls
    assert f"lsregister -u {lane['dev_build']}" not in calls
    assert "pkill -9 -x storekitagent" in calls
    assert f"lsregister -f -R {lane['testflight']}" in calls
    # Both receipted copies go out and come back: a loop that let a child eat its
    # stdin would stop after the first.
    assert f"lsregister -u {lane['store_copy']}" in calls
    assert f"lsregister -f -R {lane['store_copy']}" in calls
    assert lane["testflight"] in lane["registered"]()
    assert lane["store_copy"] in lane["registered"]()
    assert not lane["marker"].exists()
    assert "registered again:" in result.stdout


def test_red_run_still_puts_the_copy_back(lane):
    result = lane["run"]("red")
    assert result.returncode == 1
    assert "STOREKIT SUITE RED" in result.stderr
    assert lane["testflight"] in lane["registered"]()
    assert not lane["marker"].exists()


@pytest.mark.parametrize("mode", ["skip", "partial", "empty"])
def test_a_skipped_or_silent_suite_is_red(lane, mode):
    result = lane["run"](mode)
    assert result.returncode == 1
    assert lane["testflight"] in lane["registered"]()


def test_the_switch_reaches_the_test_host(lane):
    # The stand-in reports "skipped" unless TEST_RUNNER_BN_STOREKIT_LANE=1 arrived;
    # a green verdict here therefore proves the script passed it.
    assert lane["run"]("green").returncode == 0


def test_a_copy_that_will_not_register_again_fails_the_run_and_keeps_the_marker(lane):
    result = lane["run"]("green", LS_BROKEN="1")
    assert result.returncode == 4
    assert "NOT registered again" in result.stderr
    assert lane["testflight"] in lane["marker"].read_text(encoding="utf-8")


def test_a_crashed_run_is_put_back_at_the_next_start(lane):
    # What a run killed between unregister and re-register leaves behind: the copy
    # unregistered, and its path in the marker.
    lane["reg"].write_text(lane["dev_build"] + "\n", encoding="utf-8")
    lane["marker"].parent.mkdir(parents=True)
    lane["marker"].write_text(lane["testflight"] + "\n", encoding="utf-8")

    result = lane["run"]("green")
    assert result.returncode == 0, result.stderr
    assert "an earlier run left copies unregistered" in result.stdout
    assert lane["testflight"] in lane["registered"]()
    assert not lane["marker"].exists()


def test_a_lister_that_fails_stops_the_run_before_anything_is_unregistered(lane):
    result = lane["run"]("green", LIST_FAIL="1")
    assert result.returncode == 2
    assert "could not list" in result.stderr
    assert "lsregister -u" not in lane["calls"]()


def test_a_closed_stdout_does_not_stop_the_restore(lane):
    # `build-all.sh | tee log`, then tee dies: every later write to stdout fails.
    # The reader takes the first line and exits while the first -u sleeps, so the
    # next line the script writes goes to a closed pipe.
    result = subprocess.run(
        [_BASH, "-c", f"'{_BASH}' '{SCRIPT}' | head -1 >/dev/null"],
        env={**lane["env"], "MODE": "green", "LS_SLOW": "1"},
        capture_output=True, text=True, timeout=60,
    )
    assert "lsregister -u" in lane["calls"](), result.stderr
    assert lane["testflight"] in lane["registered"]()
    assert lane["store_copy"] in lane["registered"]()
    assert not lane["marker"].exists()


def test_term_mid_suite_restores_at_once(lane):
    # bash runs a trap only after its foreground child returns; the suite runs in
    # the background so a TERM is acted on now, not when xcodebuild finishes.
    proc = lane["start"]("slow", stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    deadline = time.monotonic() + 10
    while "registered during the run" not in lane["calls"]():
        assert time.monotonic() < deadline, "the suite never started"
        time.sleep(0.05)
    proc.send_signal(signal.SIGTERM)
    proc.communicate(timeout=5)
    assert proc.returncode == 143
    assert lane["testflight"] in lane["registered"]()
    assert not lane["marker"].exists()
