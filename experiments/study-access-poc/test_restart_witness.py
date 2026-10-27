"""A parent-death witness, not a production recovery guarantee."""
from __future__ import annotations

import json
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor


def test_parent_death_does_not_fence_an_already_started_child_writer(tmp_path):
    """A completed PID/lease check cannot stand in for an all-writer barrier."""
    target = tmp_path / "old-workspace" / "late-derived-resource.bin"
    target.parent.mkdir()
    # The child is harmless and finite. It represents a decoder writing its
    # output file directly; no framework state is inherited or consulted.
    gate = tmp_path / "parent-confirmed-dead"
    child_code = """
import pathlib,sys,time
file,gate=map(pathlib.Path,sys.argv[1:])
deadline=time.monotonic()+10
while not gate.exists() and time.monotonic()<deadline:
    time.sleep(0.01)
if not gate.exists():
    sys.exit(2)
temporary=file.with_suffix('.tmp')
temporary.write_bytes(b'late child output')
temporary.replace(file)
"""
    parent_code = """
import json,subprocess,sys,time
child = subprocess.Popen([sys.executable, '-c', sys.argv[1], sys.argv[2], sys.argv[3]],
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL)
print(json.dumps({'child':child.pid}), flush=True)
time.sleep(10)
"""
    parent = subprocess.Popen([sys.executable, "-c", parent_code, child_code, str(target), str(gate)],
                              stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, text=True, encoding="utf-8")
    reader = ThreadPoolExecutor(max_workers=1)
    try:
        assert parent.stdout is not None
        ready = json.loads(reader.submit(parent.stdout.readline).result(timeout=3))
        assert ready["child"] != parent.pid
        parent.kill()
        parent.wait(timeout=3)
        assert not target.exists()
        gate.write_text("parent reaped; child may now write")
        deadline = time.monotonic() + 4
        while not target.exists() and time.monotonic() < deadline:
            time.sleep(0.01)
        assert target.read_bytes() == b"late child output"
        assert parent.returncode is not None
    finally:
        if parent.poll() is None:
            parent.kill()
            parent.wait(timeout=3)
        reader.shutdown(wait=True)  # Parent is reaped, so its private pipe has EOF.
        if parent.stdout is not None:
            parent.stdout.close()
        if parent.stderr is not None:
            parent.stderr.close()
