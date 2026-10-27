"""Real producer crash boundaries; witnesses of limits, not recovery acceptance."""
from __future__ import annotations

import json
import sqlite3
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from uuid import uuid4

import pytest

from bristlenose.study_producer import ProducerBoundary, ProducerBoundaryError


@pytest.mark.parametrize("registered_job", [False, True])
def test_death_after_data_commit_before_compound_file_write(tmp_path, registered_job):
    """An uncommitted coordinator transaction is not a durable dirty marker.

    The actual report DB commit survives parent death, but the short coordinator
    transaction rolls back. A registered long job leaves independent evidence.
    Neither case grants recovery permission: these are current-code witnesses.
    """
    root = tmp_path / "working"
    root.mkdir()
    database = root / "report.db"
    companion = root / "people.yaml"
    companion.write_text("name: before\n")
    with closing(sqlite3.connect(database)) as db:
        db.execute("CREATE TABLE names (name TEXT)")
        db.execute("INSERT INTO names VALUES ('before')")
        db.commit()
    state = tmp_path / "control" / "producer.db"
    study = str(uuid4())
    code = """
import contextlib,json,pathlib,sqlite3,sys,time
from bristlenose.study_producer import ProducerBoundary
root,state,study,job=sys.argv[1:]
boundary=ProducerBoundary(pathlib.Path(root),pathlib.Path(state),study)
with boundary.operation():
    with boundary.job() if job=='True' else contextlib.nullcontext():
        with boundary.write():
            with sqlite3.connect(pathlib.Path(root)/'report.db') as db:
                db.execute("UPDATE names SET name='after'")
            print(json.dumps({'committed':True}),flush=True)
            time.sleep(10)
            (pathlib.Path(root)/'people.yaml').write_text('name: after\\n')
"""
    child = subprocess.Popen([sys.executable, "-c", code, str(root), str(state), study,
                              str(registered_job)], stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, text=True, encoding="utf-8")
    reader = ThreadPoolExecutor(max_workers=1)
    try:
        assert child.stdout is not None
        assert json.loads(reader.submit(child.stdout.readline).result(timeout=5)) == {"committed": True}
        child.kill()
        child.wait(timeout=5)
        with closing(sqlite3.connect(database)) as db:
            assert db.execute("SELECT name FROM names").fetchone() == ("after",)
        assert companion.read_text() == "name: before\n"
        restarted = ProducerBoundary(root, state, study)
        # Current admit checks phase/epoch, not orphaned jobs or dirty lifetime.
        assert restarted.admit().study_id == study
        if registered_job:
            with pytest.raises(ProducerBoundaryError, match="producer_busy"):
                restarted.seal()
        else:
            # This succeeds despite the torn compound result. An outer durable
            # owner-lifetime latch is required before restart can certify it.
            assert restarted.seal().study_id == study
    finally:
        if child.poll() is None:
            child.kill()
            child.wait(timeout=5)
        reader.shutdown(wait=True)
        if child.stdout is not None:
            child.stdout.close()
        if child.stderr is not None:
            child.stderr.close()
