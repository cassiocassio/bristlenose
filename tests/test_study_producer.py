"""Producer fencing on real writers; no paid work, remote sync or UI claims."""
from __future__ import annotations

import json
import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest

from bristlenose.study_checkpoint import CheckpointError
from bristlenose.study_inventory import inventory, publish_report
from bristlenose.study_producer import (
    ProducerBoundary,
    ProducerBoundaryError,
    producer_job,
    producer_write,
)


@pytest.fixture()
def boundary(tmp_path):
    root = tmp_path / "report"
    root.mkdir()
    return ProducerBoundary(root, tmp_path / "local/producer.db", str(uuid4()), timeout=1)


@pytest.fixture()
def served(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from bristlenose import study_marker
    from bristlenose.manifest import StageRecord, StageStatus, create_manifest, write_manifest
    from bristlenose.server import app as server

    for key in ("_BRISTLENOSE_PROJECT_DIR", "_BRISTLENOSE_DEV", "_BRISTLENOSE_VERBOSE"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("BRISTLENOSE_SCENE_STRIPS", "0")
    monkeypatch.setenv("BRISTLENOSE_SCREEN_TEXT", "0")
    monkeypatch.setenv("BRISTLENOSE_VOICE_PASS", "false")
    project = tmp_path / "input"
    out = project / "bristlenose-output"
    internal = out / ".bristlenose/intermediate"
    internal.mkdir(parents=True)
    (internal / "metadata.json").write_text('{"project_name":"Synthetic"}')
    (internal / "theme_groups.json").write_text("[]")
    (internal / "screen_clusters.json").write_text(json.dumps([
        {"screen_label": "Synthetic", "display_order": 1, "description": "Synthetic",
         "quotes": [{"session_id": "s1", "participant_id": "p1", "text": "synthetic quote",
                     "start_timecode": 0, "end_timecode": 10, "quote_type": "screen_specific"}]}]))
    transcripts = out / "transcripts-raw"
    transcripts.mkdir()
    (transcripts / "s1.txt").write_text(
        "# Session 1\n# Date: 2026-10-27\n# Duration: 00:01:00\n\n[00:00] [p1] synthetic quote\n")
    (out / "people.yaml").write_text("participants:\n  p1:\n    computed:\n      participant_id: p1\n      session_id: s1\n"
        "      session_date: '2026-10-27T00:00:00Z'\n      duration_seconds: 60\n"
        "      words_spoken: 2\n      pct_words: 100\n      pct_time_speaking: 100\n"
        "      source_file: synthetic.wav\n    editable:\n      full_name: Original\n      short_name: Original\n")
    study_id = str(uuid4())
    study_marker.write(out, study_id, minted_by="run")
    manifest = create_manifest("Synthetic", "test")
    manifest.stages["render"] = StageRecord(status=StageStatus.COMPLETE,
                                           completed_at="2026-10-27T10:00:00Z")
    write_manifest(manifest, out)
    static = tmp_path / "static"
    (static / "assets").mkdir(parents=True)
    (static / "index.html").write_text('<html><head></head><body><div id="bn-app-root"></div></body></html>')
    monkeypatch.setattr(server, "_STATIC_DIR", static)
    producer = ProducerBoundary(out, tmp_path / "local/producer.db", study_id, timeout=3)
    app = server.create_app(project_dir=project, producer_boundary=producer)
    with TestClient(app, base_url="http://127.0.0.1", headers={
        "Authorization": "Bearer " + app.state.auth_token,
    }) as client:
        yield producer, app, client, out


def test_seal_drains_held_short_write_and_fences_late_permit(boundary):
    admitted = boundary.admit()
    entered, release, capturing = threading.Event(), threading.Event(), threading.Event()
    target = boundary.root / "report.txt"

    def write():
        with boundary.write(admitted):
            target.write_text("before seal")
            entered.set()
            assert release.wait(3)
            target.write_text("writer completed")

    def seal():
        capturing.set()
        return boundary.seal()

    with ThreadPoolExecutor(max_workers=2) as workers:
        writer = workers.submit(write)
        assert entered.wait(2)
        capture = workers.submit(seal)
        assert capturing.wait(2)
        assert not capture.done()
        release.set()
        writer.result(timeout=3)
        sealed = capture.result(timeout=3)
    assert target.read_text() == "writer completed"
    with pytest.raises(ProducerBoundaryError):
        with boundary.write(admitted):
            target.write_text("late overwrite")
    boundary.reopen(sealed)
    with pytest.raises(ProducerBoundaryError):
        with boundary.write(admitted):
            target.write_text("old permit resurrected")
    with boundary.operation():
        with boundary.write():
            target.write_text("fresh operation")


def test_active_long_job_refuses_capture_without_holding_write_lock(boundary):
    entered, release = threading.Event(), threading.Event()

    @producer_job
    def slow():
        entered.set()
        assert release.wait(3)

    def worker():
        with boundary.operation():
            slow()

    with ThreadPoolExecutor(max_workers=1) as workers:
        job = workers.submit(worker)
        assert entered.wait(2)
        # Another short mutation can progress during the mocked network work.
        with boundary.operation():
            with boundary.write():
                (boundary.root / "short.txt").write_text("no network lock")
        with pytest.raises(ProducerBoundaryError, match="producer_busy"):
            boundary.seal()
        release.set()
        job.result(timeout=3)
    boundary.seal()


def test_reentrant_capture_refuses_instead_of_deadlocking(boundary):
    with boundary.operation():
        with boundary.write():
            with pytest.raises(ProducerBoundaryError, match="capture_inside_write"):
                boundary.seal()


def test_failed_partial_file_write_blocks_certification_across_restart(boundary):
    @producer_write
    def partial():
        (boundary.root / "partial.txt").write_text("first write")
        raise OSError("injected ENOSPC")

    with boundary.operation():
        with pytest.raises(OSError):
            partial()
    reopened = ProducerBoundary(boundary.root, boundary.state, boundary.study_id)
    with pytest.raises(ProducerBoundaryError, match="producer_closed"):
        reopened.seal()
    assert (boundary.root / "partial.txt").read_text() == "first write"


def test_other_actor_and_late_file_helper_cannot_bypass_seal(boundary):
    from bristlenose.stages.s12_render_output import write_pipeline_metadata

    other = ProducerBoundary(boundary.root, boundary.state, boundary.study_id)
    with other.operation() as old:
        write_pipeline_metadata(boundary.root, "before")
    boundary.seal()
    with other.operation(old):
        with pytest.raises(ProducerBoundaryError):
            write_pipeline_metadata(boundary.root, "late")
    data = json.loads((boundary.root / ".bristlenose/intermediate/metadata.json").read_text())
    assert data["project_name"] == "before"


def test_actual_http_edits_and_get_codebook_are_fenced(served):
    producer, app, client, out = served
    assert client.get("/api/projects/1/codebook").status_code == 200
    assert client.patch("/api/projects/1/edits", json={"q-p1-0": "saved before"}).status_code == 200
    producer.seal()
    assert client.patch("/api/projects/1/edits", json={"q-p1-0": "late"}).status_code == 409
    # GET seeds database state; method alone must not bypass the fence.
    assert client.get("/api/projects/1/codebook").status_code == 409
    with sqlite3.connect(out / ".bristlenose/bristlenose.db") as db:
        assert db.execute("SELECT edited_text FROM quote_edits").fetchone()[0] == "saved before"


def test_capture_waits_for_db_commit_plus_yaml_write_through(served, tmp_path, monkeypatch):
    import yaml

    from bristlenose.server.routes import data as routes

    producer, app, client, out = served
    entered, release = threading.Event(), threading.Event()
    original = routes._write_through_people_yaml

    def delayed(*args, **kwargs):
        entered.set()  # The real DB commit has happened; YAML has not.
        assert release.wait(3)
        return original(*args, **kwargs)

    monkeypatch.setattr(routes, "_write_through_people_yaml", delayed)
    with ThreadPoolExecutor(max_workers=2) as workers:
        request = workers.submit(client.put, "/api/projects/1/people", json={
            "p1": {"full_name": "Finished Name", "short_name": "Finished", "role": "Research"}})
        assert entered.wait(2)
        capture = workers.submit(publish_report, producer, out / ".bristlenose",
                                 machine_id="synthetic", completed_at="2026-10-27T11:00:00Z")
        assert not capture.done()
        release.set()
        assert request.result(timeout=5).status_code == 200
        record, seal, selected = capture.result(timeout=8)
    payload = out / ".bristlenose/checkpoints" / record.checkpoint_id
    people = yaml.safe_load((payload / "people.yaml").read_text())
    assert people["participants"]["p1"]["editable"]["full_name"] == "Finished Name"
    with sqlite3.connect(payload / ".bristlenose/bristlenose.db") as db:
        assert db.execute("SELECT full_name FROM persons").fetchone()[0] == "Finished Name"
    assert selected.required.issubset({f.path for f in record.files})


def test_stale_db_session_cannot_commit_after_seal_or_reopen(served):
    from bristlenose.server.models import Quote

    producer, app, client, out = served
    with producer.operation():
        db = app.state.db_factory()
        quote = db.query(Quote).first()
        quote.text = "late task"
    seal = producer.seal()
    with pytest.raises(ProducerBoundaryError):
        db.commit()
    producer.reopen(seal)
    with pytest.raises(ProducerBoundaryError):
        db.commit()
    db.close()
    assert client.get("/api/projects/1/quotes").json()["sections"][0]["quotes"][0]["text"] == "synthetic quote"


def test_inventory_classifies_every_owned_file_without_copying_keys(served):
    _, _, _, out = served
    (out / ".bristlenose/pii_summary.txt").write_text("PRIVATE KEY")
    (out / ".bristlenose/llm-calls.jsonl").write_text("PRIVATE DIAGNOSTIC")
    (out / ".bristlenose/temp").mkdir()
    (out / ".bristlenose/temp/incomplete.bin").write_bytes(b"scratch")
    (out / "user-notes.txt").write_text("user owned")
    found = inventory(out)
    roles = {e.path: e.role for e in found.entries}
    assert roles[".bristlenose/pii_summary.txt"] == "private"
    assert roles[".bristlenose/llm-calls.jsonl"] == "private"
    assert roles[".bristlenose/temp"] == "operational"
    assert roles["user-notes.txt"] == "user_file"
    assert not any("pii_summary" in p or "llm-calls" in p for p in found.required)


def test_unknown_internal_file_refuses_capture_and_preserves_prior_record(served):
    producer, _, _, out = served
    first, seal, _ = publish_report(producer, out / ".bristlenose", machine_id="test",
                                    completed_at="2026-10-27T10:00:00Z")
    head = out / ".bristlenose/report-checkpoint.json"
    prior = head.read_bytes()
    payload = out / ".bristlenose/checkpoints" / first.checkpoint_id / "transcripts-raw/s1.txt"
    payload_bytes = payload.read_bytes()
    producer.reopen(seal)
    (out / ".bristlenose/future-state.dat").write_bytes(b"unknown format")
    with pytest.raises(CheckpointError, match="unclassified_internal_file"):
        publish_report(producer, out / ".bristlenose", machine_id="test",
                       completed_at="2026-10-27T11:00:00Z", previous_checkpoint_id=first.checkpoint_id)
    assert head.read_bytes() == prior
    assert payload.read_bytes() == payload_bytes
    with pytest.raises(ProducerBoundaryError):
        producer.admit()


def test_old_file_writer_in_independent_process_is_refused_after_reentry(boundary):
    import subprocess
    import sys

    from bristlenose.stages.s12_render_output import write_pipeline_metadata

    with boundary.operation():
        write_pipeline_metadata(boundary.root, "before")
    code = """
import sys
from pathlib import Path
from bristlenose.study_producer import ProducerBoundary, ProducerBoundaryError
from bristlenose.stages.s12_render_output import write_pipeline_metadata
b=ProducerBoundary(Path(sys.argv[1]),Path(sys.argv[2]),sys.argv[3])
with b.operation():
    print('READY',flush=True)
    sys.stdin.readline()
    try:
        write_pipeline_metadata(b.root,'stale child')
    except ProducerBoundaryError:
        print('REFUSED',flush=True)
"""
    child = subprocess.Popen([sys.executable, "-c", code, str(boundary.root), str(boundary.state),
                              boundary.study_id], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, text=True)
    reader = ThreadPoolExecutor(max_workers=1)
    try:
        assert reader.submit(child.stdout.readline).result(timeout=5).strip() == "READY"
        seal = boundary.seal()
        boundary.reopen(seal)
        child.stdin.write("continue\n")
        child.stdin.flush()
        output, error = child.communicate(timeout=5)
        assert child.returncode == 0, error
        assert output.strip() == "REFUSED"
    finally:
        if child.poll() is None:
            child.kill()
            child.wait(timeout=3)
        reader.shutdown(wait=True)
    assert json.loads((boundary.root / ".bristlenose/intermediate/metadata.json").read_text())["project_name"] == "before"


def test_best_effort_yaml_failure_prevents_later_certificate(served, monkeypatch):
    from bristlenose.server.routes import data as routes

    producer, _, client, out = served

    def cannot_dump(*args, **kwargs):
        raise OSError("injected YAML write failure")

    monkeypatch.setattr(routes.yaml if hasattr(routes, "yaml") else __import__("yaml"), "dump", cannot_dump)
    # Existing route contract remains best effort, but it must not certify the
    # mismatched DB/YAML pair after saying the DB edit was accepted.
    response = client.put("/api/projects/1/people", json={
        "p1": {"full_name": "DB changed", "short_name": "Changed", "role": ""}})
    assert response.status_code == 200
    with pytest.raises(ProducerBoundaryError, match="producer_closed"):
        publish_report(producer, out / ".bristlenose", machine_id="test",
                       completed_at="2026-10-27T11:00:00Z")
    assert not (out / ".bristlenose/report-checkpoint.json").exists()


def test_external_recordings_are_inventoried_without_fetching_bytes(served, monkeypatch):
    from bristlenose import study_checkpoint as cp
    from bristlenose.server.models import Session, SourceFile

    producer, app, _, out = served
    external = str(out.parent / "large-recording.mp4")
    with producer.operation():
        db = app.state.db_factory()
        session = db.query(Session).first()
        db.add(SourceFile(session_id=session.id, path=external, file_type="video", size_bytes=8_000_000_000))
        db.commit()
        db.close()
    real = cp.read_bytes

    def guarded(path, **kwargs):
        assert str(path) != external, "inventory tried to fetch recording bytes"
        return real(path, **kwargs)

    monkeypatch.setattr(cp, "read_bytes", guarded)
    selected = inventory(out)
    assert selected.external_inputs[0].path == external
    assert selected.external_inputs[0].recorded_size == 8_000_000_000
    assert external not in selected.required


def test_unregistered_file_change_during_copy_is_detected(served, monkeypatch):
    from bristlenose import study_checkpoint as cp

    producer, _, _, out = served
    real = cp._write_new
    changed = False

    def alter(path, data):
        nonlocal changed
        real(path, data)
        if path.name == "s1.txt" and not changed:
            changed = True
            # Deliberately bypass the protocol: this schedule must be detected,
            # although detection alone is not an OS-wide write fence.
            (out / "transcripts-raw/s1.txt").write_text("changed outside protocol")

    monkeypatch.setattr(cp, "_write_new", alter)
    with pytest.raises(CheckpointError, match="source_changed_during_capture"):
        publish_report(producer, out / ".bristlenose", machine_id="test",
                       completed_at="2026-10-27T11:00:00Z")
    assert not (out / ".bristlenose/report-checkpoint.json").exists()


def test_early_local_reentry_invalidates_capture_before_record_publication(served, monkeypatch):
    from bristlenose import study_checkpoint as cp

    producer, _, _, out = served
    real_seal = producer.seal
    seal_holder = []

    def remember():
        token = real_seal()
        seal_holder.append(token)
        return token

    monkeypatch.setattr(producer, "seal", remember)
    real_write = cp._write_new
    reopened = False

    def reenter(path, data):
        nonlocal reopened
        real_write(path, data)
        if path.name == "s1.txt" and not reopened:
            reopened = True
            producer.reopen(seal_holder[0])

    monkeypatch.setattr(cp, "_write_new", reenter)
    with pytest.raises(ProducerBoundaryError, match="producer_seal_stale"):
        publish_report(producer, out / ".bristlenose", machine_id="test",
                       completed_at="2026-10-27T11:00:00Z")
    assert not (out / ".bristlenose/report-checkpoint.json").exists()


def test_failed_capture_seal_is_recoverable_only_by_same_actor(served):
    producer, _, _, out = served
    (out / ".bristlenose/unknown.dat").write_text("unknown data")
    with pytest.raises(CheckpointError):
        publish_report(producer, out / ".bristlenose", machine_id="test",
                       completed_at="2026-10-27T11:00:00Z")
    own = producer.owned_seal()
    other = ProducerBoundary(out, producer.state, producer.study_id)
    with pytest.raises(ProducerBoundaryError, match="seal_not_owned"):
        other.owned_seal()
    # This explicit local producer recovery is not a remote takeover/unlock UI.
    producer.reopen(own)
    producer.admit()


def test_unfinished_lifecycle_refuses_capture_without_closing_normal_admission(served):
    from bristlenose.events import KindEnum, Process, RunStartedEvent, append_event, events_path

    producer, _, _, out = served
    process = Process(pid=99999999, start_time="unknown", hostname="synthetic", user="test",
                      bristlenose_version="test", python_version="3.12", os="test")
    append_event(events_path(out), RunStartedEvent(ts="2026-10-27T10:00:00Z", run_id="unfinished",
                 kind=KindEnum.RUN, started_at="2026-10-27T10:00:00Z", process=process))
    with pytest.raises(CheckpointError, match="report_not_finished"):
        publish_report(producer, out / ".bristlenose", machine_id="test",
                       completed_at="2026-10-27T11:00:00Z")
    producer.admit()


def test_async_job_remains_registered_while_awaiting(boundary):
    import asyncio

    async def scenario():
        entered, release = asyncio.Event(), asyncio.Event()

        @producer_job
        async def paid_shaped_work():
            entered.set()
            await release.wait()  # No model call; proves no write lock across await.

        with boundary.operation():
            task = asyncio.create_task(paid_shaped_work())
            await entered.wait()
            with pytest.raises(ProducerBoundaryError, match="producer_busy"):
                boundary.seal()
            with boundary.write():
                (boundary.root / "other.txt").write_text("short write during wait")
            release.set()
            await task
        boundary.seal()

    asyncio.run(scenario())


def test_inventory_reuses_asset_read_contract_and_ignores_legacy_index_alias(served):
    _, _, _, out = served
    assets = out / "assets"
    assets.mkdir()
    (assets / "image.png").write_bytes(b"synthetic image")
    (assets / ".secret").write_text("private")
    (assets / "notes.txt").write_text("not a report resource")
    (out / "index.html").symlink_to("missing-legacy-report.html")
    roles = {e.path: e.role for e in inventory(out).entries}
    assert roles["assets/image.png"] == "resource"
    assert roles["assets/.secret"] == "private"
    assert roles["assets/notes.txt"] == "user_file"
    assert roles["index.html"] == "operational"


def test_app_rejects_unbound_database_before_startup(boundary, tmp_path):
    from bristlenose.server.app import create_app

    with pytest.raises(ValueError, match="served output"):
        create_app(producer_boundary=boundary)
    (boundary.root / ".bristlenose").mkdir()
    (boundary.root / ".bristlenose" / "pipeline-events.jsonl").touch()
    with pytest.raises(ValueError, match="canonical database"):
        create_app(project_dir=boundary.root, db_url="sqlite://", producer_boundary=boundary)
    assert not (boundary.root / ".bristlenose" / "bristlenose.db").exists()


def test_required_file_added_during_capture_refuses_head(served, monkeypatch):
    from bristlenose import study_checkpoint as cp

    producer, _, _, out = served
    original = cp._write_new
    changed = False

    def add(path, data):
        nonlocal changed
        original(path, data)
        if path.name == "s1.txt" and not changed:
            changed = True
            (out / "transcripts-raw/late.txt").write_text("late source")

    monkeypatch.setattr(cp, "_write_new", add)
    with pytest.raises(CheckpointError, match="inventory_changed"):
        publish_report(producer, out / ".bristlenose", machine_id="test",
                       completed_at="2026-10-27T11:00:00Z")
    assert not (out / ".bristlenose/report-checkpoint.json").exists()


def test_closed_pilot_preserves_outer_host_and_auth_gates(served):
    producer, _, client, _ = served
    producer.seal()
    assert client.get("/api/projects", headers={"Host": "attacker.example"}).status_code == 400
    assert client.get("/api/projects", headers={"Authorization": "Bearer wrong"}).status_code == 401
    assert client.get("/api/projects").status_code == 409


def test_uncommitted_flush_cannot_escape_after_seal(served):
    from bristlenose.server.models import Quote

    producer, app, _, out = served
    with producer.operation():
        db = app.state.db_factory()
        quote = db.query(Quote).first()
        original_text = quote.text
        quote.text = "uncommitted change"
        db.flush()
    seal = producer.seal()
    producer.reopen(seal)
    with pytest.raises(ProducerBoundaryError):
        db.commit()
    db.close()
    with sqlite3.connect(out / ".bristlenose/bristlenose.db") as check:
        assert check.execute("SELECT text FROM quotes").fetchone()[0] == original_text


def test_incomplete_directory_walk_refuses_capture(served, monkeypatch):
    from bristlenose import study_inventory

    producer, _, _, out = served

    def interrupted(*args, **kwargs):
        kwargs["onerror"](PermissionError("synthetic unreadable directory"))
        return iter(())

    monkeypatch.setattr(study_inventory.os, "walk", interrupted)
    with pytest.raises(CheckpointError, match="inventory_unreadable"):
        publish_report(producer, out / ".bristlenose", machine_id="test",
                       completed_at="2026-10-27T11:00:00Z")
    assert not (out / ".bristlenose/report-checkpoint.json").exists()


def test_failed_factory_cannot_certify_partial_startup(boundary, monkeypatch):
    from bristlenose.server import app as server

    (boundary.root / ".bristlenose").mkdir()
    (boundary.root / ".bristlenose/pipeline-events.jsonl").touch()

    def fail(**kwargs):
        (boundary.root / "partial.txt").write_text("startup changed files")
        raise OSError("synthetic startup failure")

    monkeypatch.setattr(server, "_create_app", fail)
    with pytest.raises(OSError, match="startup failure"):
        server.create_app(project_dir=boundary.root, producer_boundary=boundary)
    with pytest.raises(ProducerBoundaryError, match="producer_closed"):
        boundary.admit()


def test_on_demand_still_registers_its_cache_write_as_long_job(served, monkeypatch):
    from types import SimpleNamespace

    from bristlenose.server.routes import screens

    producer, _, _, out = served
    video = out.parent / "synthetic-video.mp4"
    video.write_bytes(b"synthetic input; decoder mocked")

    def decode(*args, **kwargs):
        with pytest.raises(ProducerBoundaryError, match="producer_busy"):
            producer.seal()
        return SimpleNamespace(stdout=b"synthetic jpg")

    monkeypatch.setattr(screens, "ensure_materialised", lambda path: None)
    monkeypatch.setattr(screens.subprocess, "run", decode)
    with producer.operation():
        assert screens.render_still(out, "s1", video, 0, (0, 0, 1, 1), 100) == b"synthetic jpg"
    assert list((out / ".bristlenose/intermediate/screen-text/stills").glob("*.jpg"))
    producer.seal()


@pytest.mark.parametrize("endpoint,body", [
    ("synthesize", None), ("candidates", {}),
    ("decisions", {"decisions": [{"quote_id": "q1", "decision": "invalid"}]}),
])
def test_clean_builder_refusal_does_not_lock_study(served, endpoint, body):
    producer, _, client, out = served
    response = client.post("/api/projects/1/codebook/tags/999999/builder/" + endpoint, json=body)
    assert response.status_code in {400, 404}
    assert client.get("/api/projects/1/quotes").status_code == 200
    publish_report(producer, out / ".bristlenose", machine_id="test",
                   completed_at="2026-10-27T11:00:00Z")


def test_missing_still_is_clean_but_cache_write_failure_taints(served, monkeypatch):
    from types import SimpleNamespace

    from bristlenose.server.routes import screens

    producer, _, _, out = served
    with producer.operation(), pytest.raises(screens.StillError):
        screens.render_still(out, "s1", out / "missing.mp4", 0, (0, 0, 1, 1), 100)
    producer.admit()
    video = out.parent / "synthetic.mp4"
    video.write_bytes(b"decoder mocked")
    monkeypatch.setattr(screens, "ensure_materialised", lambda path: None)
    monkeypatch.setattr(screens.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout=b"jpg"))
    from pathlib import Path
    original = Path.write_bytes

    def fail_cache(path, data):
        if path.suffix == ".tmp":
            raise OSError("synthetic cache write failure")
        return original(path, data)

    monkeypatch.setattr(Path, "write_bytes", fail_cache)
    with producer.operation():
        assert screens.render_still(out, "s1", video, 0, (0, 0, 1, 1), 100) == b"jpg"
    with pytest.raises(ProducerBoundaryError, match="producer_closed"):
        producer.admit()


def test_busy_session_refuses_without_coordinator_deadlock_or_losing_first_edit(served):
    from sqlalchemy import text

    producer, app, _, out = served
    with producer.operation():
        first = app.state.db_factory()
        first.execute(text("UPDATE quotes SET text='first transaction'"))
        second = app.state.db_factory()
        with pytest.raises(ProducerBoundaryError, match="producer_database_busy"):
            second.execute(text("UPDATE quotes SET text='losing transaction'"))
        second.close()
        first.commit()
        first.close()
    producer.admit()
    with sqlite3.connect(out / ".bristlenose/bristlenose.db") as db:
        assert db.execute("SELECT text FROM quotes").fetchone()[0] == "first transaction"


def test_failed_required_role_pin_read_blocks_publication(served, monkeypatch):
    from bristlenose.session_registry import SessionRegistry

    producer, _, client, out = served
    original = SessionRegistry.load

    def fail(*args):
        raise ValueError("synthetic registry read failure")

    monkeypatch.setattr(SessionRegistry, "load", fail)
    response = client.put("/api/projects/1/sessions/s1/speakers/p1",
                          json={"kind": "moderator", "clear": True})
    assert response.status_code in {200, 409}
    monkeypatch.setattr(SessionRegistry, "load", original)
    with pytest.raises(ProducerBoundaryError, match="producer_closed"):
        publish_report(producer, out / ".bristlenose", machine_id="test",
                       completed_at="2026-10-27T11:00:00Z")


@pytest.mark.anyio
async def test_async_job_registration_does_not_block_heartbeat_and_cancellation_drains(boundary, monkeypatch):
    import asyncio

    entered, release = threading.Event(), threading.Event()
    original = boundary._register_job

    def slow(ticket):
        entered.set()
        assert release.wait(3)
        return original(ticket)

    monkeypatch.setattr(boundary, "_register_job", slow)
    body_entered = False

    @producer_job
    async def job():
        nonlocal body_entered
        body_entered = True

    with boundary.operation():
        task = asyncio.create_task(job())
        assert await asyncio.to_thread(entered.wait, 2)
        await asyncio.wait_for(asyncio.sleep(0.01), 0.2)
        task.cancel()
        await asyncio.sleep(0)
        assert not task.done(), "cancellation abandoned ongoing registration"
        release.set()
        with pytest.raises(asyncio.CancelledError):
            await task
    assert not body_entered
    with sqlite3.connect(boundary.state) as db:
        assert db.execute("SELECT count(*) FROM jobs").fetchone()[0] == 0
        assert db.execute("SELECT phase FROM producer").fetchone()[0] == "failed"


def test_pooled_connection_timeout_restored_after_producer_commit(served):
    from sqlalchemy import text

    producer, app, _, _ = served
    with producer.operation():
        db = app.state.db_factory()
        db.execute(text("UPDATE quotes SET text='committed'"))
        engine = db.get_bind()
        db.commit()
        db.close()
    with engine.connect() as connection:
        assert connection.exec_driver_sql("PRAGMA busy_timeout").scalar_one() == 5000


def test_undo_role_pin_read_failure_cannot_certify_stale_pin(served, monkeypatch):
    from bristlenose.session_registry import SessionRegistry

    producer, _, client, out = served
    registry = SessionRegistry.load(out)
    registry.record_speakers("s1", {"Speaker 1": "p1"})
    with producer.operation():
        registry.save()
    assert client.put("/api/projects/1/sessions/s1/speakers/p1",
                      json={"kind": "moderator", "clear": True}).status_code == 200
    registry = SessionRegistry.load(out)
    assert registry.pins["s1"]["Speaker 1"].role == "researcher"
    original = SessionRegistry.load

    def fail(*args):
        raise ValueError("synthetic undo read failure")

    monkeypatch.setattr(SessionRegistry, "load", fail)
    response = client.put("/api/projects/1/sessions/s1/speakers/p1", json={"kind": "participant"})
    assert response.status_code in {200, 409}
    monkeypatch.setattr(SessionRegistry, "load", original)
    with pytest.raises(ProducerBoundaryError, match="producer_closed"):
        producer.admit()


@pytest.mark.parametrize("turns", [None, []])
def test_required_role_pin_turn_failure_blocks_publication(served, monkeypatch, turns):
    from bristlenose.server import importer
    from bristlenose.session_registry import SessionRegistry

    producer, _, client, out = served
    registry = SessionRegistry.load(out)
    registry.record_speakers("s1", {"Speaker 1": "p1"})
    with producer.operation():
        registry.save()

    def fail(*args):
        if turns is None:
            raise OSError("synthetic transcript read failure")
        return turns

    monkeypatch.setattr(importer, "turn_starts", fail)
    assert client.put("/api/projects/1/sessions/s1/speakers/p1",
                      json={"kind": "moderator", "clear": True}).status_code in {200, 409}
    with pytest.raises(ProducerBoundaryError, match="producer_closed"):
        producer.admit()


def test_unrelated_name_edit_does_not_taint_on_registry_read_failure(served, monkeypatch):
    from bristlenose.session_registry import SessionRegistry

    producer, _, client, out = served
    original = SessionRegistry.load

    def fail(*args):
        raise ValueError("synthetic irrelevant registry read failure")

    monkeypatch.setattr(SessionRegistry, "load", fail)
    assert client.put("/api/projects/1/sessions/s1/speakers/p1",
                      json={"full_name": "Renamed"}).status_code == 200
    monkeypatch.setattr(SessionRegistry, "load", original)
    publish_report(producer, out / ".bristlenose", machine_id="test",
                   completed_at="2026-10-27T11:00:00Z")


@pytest.mark.asyncio
async def test_cancellation_waits_for_successful_job_finalization(boundary, monkeypatch):
    import asyncio

    entered, release = threading.Event(), threading.Event()
    original = boundary._finish_job

    def slow(ident, failed):
        entered.set()
        assert release.wait(3)
        return original(ident, failed)

    monkeypatch.setattr(boundary, "_finish_job", slow)

    @producer_job
    async def work():
        pass

    with boundary.operation():
        task = asyncio.create_task(work())
        assert await asyncio.to_thread(entered.wait, 2)
        task.cancel()
        await asyncio.sleep(0.01)
        assert not task.done()
        release.set()
        with pytest.raises(asyncio.CancelledError):
            await task
    boundary.admit()  # Body completed; cancellation did not abandon cleanup.
    with sqlite3.connect(boundary.state) as db:
        assert db.execute("SELECT count(*) FROM jobs").fetchone()[0] == 0
