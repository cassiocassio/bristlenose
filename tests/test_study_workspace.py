"""Private checkpoint identity and clean-stop edit durability, not crash admission."""
from __future__ import annotations

import hashlib
import json
import sqlite3
from contextlib import closing
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from bristlenose import study_checkpoint as cp
from bristlenose import study_marker
from bristlenose.study_inventory import publish_report
from bristlenose.study_producer import ProducerBoundary
from bristlenose.study_workspace import load_workspace, stage_workspace


def _tree(root):
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in root.rglob("*") if p.is_file()}


@pytest.fixture()
def source(tmp_path, monkeypatch):
    from bristlenose.manifest import StageRecord, StageStatus, create_manifest, write_manifest
    from bristlenose.server import app as server

    for key in ("_BRISTLENOSE_PROJECT_DIR", "_BRISTLENOSE_DEV", "_BRISTLENOSE_VERBOSE"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("BRISTLENOSE_SCENE_STRIPS", "0")
    monkeypatch.setenv("BRISTLENOSE_SCREEN_TEXT", "0")
    monkeypatch.setenv("BRISTLENOSE_VOICE_PASS", "false")
    project = tmp_path / "study"
    out = project / "bristlenose-output"
    intermediate = out / ".bristlenose/intermediate"
    intermediate.mkdir(parents=True)
    (intermediate / "metadata.json").write_text('{"project_name":"Private identity"}')
    (intermediate / "theme_groups.json").write_text("[]")
    (intermediate / "screen_clusters.json").write_text(json.dumps([
        {"screen_label": "Synthetic", "display_order": 1, "description": "Synthetic",
         "quotes": [{"session_id": "s1", "participant_id": "p1", "text": "A: original quote",
                     "start_timecode": 0, "end_timecode": 10, "quote_type": "screen_specific"}]}]))
    (out / "transcripts-raw").mkdir()
    (out / "transcripts-raw/s1.txt").write_text(
        "# Session 1\n# Date: 2026-10-27\n# Duration: 00:01:00\n\n[00:00] [p1] A: original quote\n")
    study_id = str(uuid4())
    study_marker.write(out, study_id, minted_by="run")
    manifest = create_manifest("Private identity", "test")
    manifest.stages["render"] = StageRecord(status=StageStatus.COMPLETE,
                                           completed_at="2026-10-27T10:00:00Z")
    write_manifest(manifest, out)
    static = tmp_path / "static"
    (static / "assets").mkdir(parents=True)
    (static / "index.html").write_text('<html><head></head><body><div id="bn-app-root"></div></body></html>')
    monkeypatch.setattr(server, "_STATIC_DIR", static)
    original = server.create_app(project_dir=project)
    server._let_go_of_the_project(original.state.db_factory.kw["bind"], out)
    with closing(sqlite3.connect(out / ".bristlenose/bristlenose.db")) as db:
        session_id = db.execute("SELECT id FROM sessions LIMIT 1").fetchone()[0]
        db.execute("INSERT INTO source_files (session_id, file_type, path, size_bytes) VALUES (?, ?, ?, 0)",
                   (session_id, "video", str(project / "recordings/interview.mp4")))
        db.commit()
    producer = ProducerBoundary(out, tmp_path / "source-control/producer.db", study_id)
    record, _, _ = publish_report(producer, out / ".bristlenose", machine_id="synthetic",
                                  completed_at="2026-10-27T10:00:00Z")
    return project, out, record, server


def _app(workspace, server):
    boundary = ProducerBoundary(workspace.root, workspace.directory / "producer.db", workspace.base.study_id)
    return server.create_app(project_dir=workspace.root, producer_boundary=boundary, workspace=workspace)


def _client(app):
    headers = {"Authorization": "Bearer " + app.state.auth_token}
    generation = getattr(app.state, "request_generation", None)
    if generation is not None:
        headers["X-Bristlenose-Report-Generation"] = generation
    return TestClient(app, base_url="http://127.0.0.1", headers=headers)


@pytest.mark.parametrize("source_state", ["present", "gone", "changed"])
def test_private_identity_and_saved_edit_survive_clean_restart(source, tmp_path, source_state):
    project, out, record, server = source
    source_before = _tree(project)
    workspace = stage_workspace(out / ".bristlenose", tmp_path / "private", protected_root=project,
                                 expected_study_id=record.study_id)
    app = _app(workspace, server)
    with _client(app) as client:
        for route in ("quotes", "sessions", "transcripts/s1", "people", "tapestry"):
            assert client.get("/api/projects/1/" + route).status_code == 200
        assert client.patch("/api/projects/1/edits", json={"q-p1-0": "saved private edit"}).status_code == 200
    assert study_marker.read(workspace.root) == record.study_id
    assert _tree(project) == source_before
    if source_state == "gone":
        project.rename(tmp_path / "moved-study")
        observed_source = tmp_path / "moved-study"
    else:
        observed_source = project
        if source_state == "changed":
            with sqlite3.connect(out / ".bristlenose/bristlenose.db") as db:
                db.execute("UPDATE quotes SET text='B: late source replacement'")
    before = _tree(observed_source)
    reopened = load_workspace(workspace.directory, expected_study_id=record.study_id)
    with _client(_app(reopened, server)) as client:
        assert client.get("/api/projects/1/edits").json()["q-p1-0"] == "saved private edit"
        response = client.get("/api/projects/1/quotes")
        assert response.status_code == 200
        assert "A: original quote" in response.text
        assert "B: late source replacement" not in response.text
    assert _tree(observed_source) == before
    assert study_marker.read(reopened.root) == record.study_id
    with sqlite3.connect(reopened.root / ".bristlenose/bristlenose.db") as db:
        assert db.execute("SELECT study_id FROM projects").fetchall() == [(record.study_id,)]
        assert db.execute("SELECT count(*) FROM projects").fetchone()[0] == 1
        assert db.execute("SELECT edited_text FROM quote_edits").fetchone()[0] == "saved private edit"
    with sqlite3.connect(workspace.directory / "producer.db") as control:
        assert control.execute("SELECT count(*) FROM jobs").fetchone()[0] == 0


def test_ordinary_copy_still_remints_even_with_workspace_sidecar(source, tmp_path):
    project, out, record, server = source
    workspace = stage_workspace(out / ".bristlenose", tmp_path / "ordinary-copy", protected_root=project,
                                 expected_study_id=record.study_id)
    app = server.create_app(project_dir=workspace.root)  # No explicit identity binding.
    server._let_go_of_the_project(app.state.db_factory.kw["bind"], workspace.root)
    assert study_marker.read(workspace.root) != record.study_id
    assert study_marker.read(out) == record.study_id


def test_bad_local_identity_refuses_before_factory_mutates_workspace(source, tmp_path):
    project, out, record, server = source
    workspace = stage_workspace(out / ".bristlenose", tmp_path / "private", protected_root=project,
                                 expected_study_id=record.study_id)
    study_marker.write(workspace.root, str(uuid4()), minted_by="app")
    before = _tree(workspace.root)
    with pytest.raises(cp.CheckpointError, match="workspace_identity_changed"):
        _app(workspace, server)
    assert _tree(workspace.root) == before


def test_workspace_binding_cannot_cross_producer_or_source_root(source, tmp_path):
    project, out, record, server = source
    workspace = stage_workspace(out / ".bristlenose", tmp_path / "private", protected_root=project,
                                 expected_study_id=record.study_id)
    with pytest.raises(ValueError, match="workspace must match"):
        server.create_app(project_dir=workspace.root, workspace=workspace,
                          producer_boundary=ProducerBoundary(workspace.root, tmp_path / "wrong.db", str(uuid4())))
    with pytest.raises(cp.CheckpointError, match="workspace_overlaps_source"):
        stage_workspace(out / ".bristlenose", project / "private", protected_root=project,
                        expected_study_id=record.study_id)
    with pytest.raises(FileExistsError):
        stage_workspace(out / ".bristlenose", workspace.directory, protected_root=project,
                        expected_study_id=record.study_id)



def test_identity_binding_is_scoped_to_one_root(source, tmp_path):
    project, out, record, server = source
    bound = stage_workspace(out / ".bristlenose", tmp_path / "bound", protected_root=project,
                             expected_study_id=record.study_id)
    other = stage_workspace(out / ".bristlenose", tmp_path / "other", protected_root=project,
                             expected_study_id=record.study_id)
    with bound._identity_binding():
        app = server.create_app(project_dir=other.root)
    server._let_go_of_the_project(app.state.db_factory.kw["bind"], other.root)
    assert study_marker.read(other.root) != record.study_id
    assert study_marker.read(bound.root) == record.study_id


def test_bad_workspace_database_identity_is_not_repaired(source, tmp_path):
    project, out, record, server = source
    workspace = stage_workspace(out / ".bristlenose", tmp_path / "private", protected_root=project,
                                 expected_study_id=record.study_id)
    with sqlite3.connect(workspace.root / ".bristlenose/bristlenose.db") as db:
        db.execute("UPDATE projects SET study_id=?", (str(uuid4()),))
    with pytest.raises(cp.CheckpointError, match="database_study_identity"):
        _app(workspace, server)
    assert study_marker.read(workspace.root) == record.study_id


def test_real_startup_and_edit_refuse_any_source_write(source, tmp_path):
    import subprocess
    import sys
    from pathlib import Path

    project, out, record, _ = source
    workspace = stage_workspace(out / ".bristlenose", tmp_path / "private", protected_root=project,
                                 expected_study_id=record.study_id)
    before = _tree(project)
    code = """
import json,pathlib,sys
sys.path.insert(0,str(pathlib.Path.cwd()/'experiments/study-access-poc'))
from pinned_startup import SourceGuard
from bristlenose.study_workspace import load_workspace
from bristlenose.study_producer import ProducerBoundary
from bristlenose.server import app as server
from fastapi.testclient import TestClient
source,private,static=map(pathlib.Path,sys.argv[1:4])
guard=SourceGuard(source,private)
sys.addaudithook(guard.audit)
workspace=load_workspace(private,expected_study_id=sys.argv[4])
server._STATIC_DIR=static
boundary=ProducerBoundary(workspace.root,private/'producer.db',workspace.base.study_id)
app=server.create_app(project_dir=workspace.root,producer_boundary=boundary,workspace=workspace)
with TestClient(app,base_url='http://127.0.0.1',headers={'Authorization':'Bearer '+app.state.auth_token,'X-Bristlenose-Report-Generation':app.state.request_generation}) as client:
    assert client.get('/api/projects/1/quotes').status_code==200
    assert client.patch('/api/projects/1/edits',json={'q-p1-0':'guarded private edit'}).status_code==200
assert not any(e['kind']=='source_refused' for e in guard.events)
print(json.dumps({'source_writes':sum(e['kind']=='source_access' and e['writing'] for e in guard.events)}))
"""
    result = subprocess.run([sys.executable, "-c", code, str(project), str(workspace.directory),
                             str(tmp_path / "static"), record.study_id], cwd=Path.cwd(),
                            capture_output=True, text=True, encoding="utf-8", timeout=20)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["source_writes"] == 0
    assert _tree(project) == before


@pytest.mark.parametrize("suffix", ["", "-wal", "-shm"])
def test_shared_database_inode_is_refused_before_startup(source, tmp_path, suffix):
    import os

    project, out, record, server = source
    workspace = stage_workspace(out / ".bristlenose", tmp_path / "private", protected_root=project,
                                 expected_study_id=record.study_id)
    shared = out / ".bristlenose/checkpoints" / record.checkpoint_id / ".bristlenose/bristlenose.db"
    private = workspace.root / (".bristlenose/bristlenose.db" + suffix)
    private.unlink(missing_ok=True)
    os.link(shared, private)
    before = _tree(project)
    with pytest.raises(cp.CheckpointError, match="workspace_shared_database_file"):
        _app(workspace, server)
    assert _tree(project) == before



def test_missing_payload_can_be_retried_without_deleting_user_work(source, tmp_path):
    project, out, record, _ = source
    selected = out / ".bristlenose/checkpoints" / record.checkpoint_id / "transcripts-raw/s1.txt"
    data = selected.read_bytes()
    selected.unlink()
    target = tmp_path / "retry"
    with pytest.raises(FileNotFoundError):
        stage_workspace(out / ".bristlenose", target, protected_root=project, expected_study_id=record.study_id)
    assert not target.exists()
    selected.write_bytes(data)
    assert stage_workspace(out / ".bristlenose", target, protected_root=project,
                           expected_study_id=record.study_id).base == record


def test_failed_stage_never_removes_unexpected_contents(source, tmp_path, monkeypatch):
    project, out, record, _ = source
    target = tmp_path / "retry"

    def fail(*args, **kwargs):
        (target / "unexpected.txt").write_text("preserve")
        raise OSError("synthetic copy failure")

    monkeypatch.setattr(cp, "stage", fail)
    with pytest.raises(OSError, match="copy failure"):
        stage_workspace(out / ".bristlenose", target, protected_root=project, expected_study_id=record.study_id)
    assert (target / "unexpected.txt").read_text() == "preserve"


def test_sidecar_failure_keeps_completed_copy(source, tmp_path, monkeypatch):
    project, out, record, _ = source
    target = tmp_path / "private"
    original = cp._replace_record

    def fail(path, data):
        if path.name == "base-checkpoint.json":
            raise OSError("synthetic metadata failure")
        return original(path, data)

    monkeypatch.setattr(cp, "_replace_record", fail)
    with pytest.raises(OSError, match="metadata failure"):
        stage_workspace(out / ".bristlenose", target, protected_root=project, expected_study_id=record.study_id)
    assert study_marker.read(target / "bristlenose-output") == record.study_id
    assert not (target / "base-checkpoint.json").exists()



def test_loading_private_identity_does_not_probe_inaccessible_original(source, tmp_path, monkeypatch):
    from pathlib import Path

    project, out, record, _ = source
    workspace = stage_workspace(out / ".bristlenose", tmp_path / "private", protected_root=project,
                                 expected_study_id=record.study_id)
    original = Path.resolve

    def denied(path, *args, **kwargs):
        if path == project:
            raise PermissionError("original is unavailable")
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, "resolve", denied)
    assert load_workspace(workspace.directory, expected_study_id=record.study_id).base == record


@pytest.mark.parametrize("fault", ["fingerprint", "schema", "duplicate_root"])
def test_bad_origin_metadata_never_repairs_private_or_source_data(source, tmp_path, fault):
    project, out, record, _ = source
    workspace = stage_workspace(out / ".bristlenose", tmp_path / "private", protected_root=project,
                                 expected_study_id=record.study_id)
    path = workspace.directory / "workspace-origin.json"
    value = json.loads(path.read_text())
    if fault == "fingerprint":
        value["base_fingerprint"] = "0" * 64
    elif fault == "schema":
        value["schema"] = 99
    if fault == "duplicate_root":
        path.write_text(path.read_text().replace('{', '{"protected_root":"/untrusted",', 1))
    else:
        path.write_text(json.dumps(value))
    before = _tree(workspace.directory)
    with pytest.raises(cp.CheckpointError):
        load_workspace(workspace.directory, expected_study_id=record.study_id)
    assert _tree(workspace.directory) == before


def test_owned_factory_clean_restart_retires_old_actor(source, tmp_path):
    from bristlenose.study_workspace_owner import own_workspace

    project, out, record, server = source
    workspace = stage_workspace(out / ".bristlenose", tmp_path / "owned", protected_root=project,
                                 expected_study_id=record.study_id)
    before = _tree(project)
    with own_workspace(workspace) as old:
        stale = old.admit()
        app = server.create_app(project_dir=workspace.root, producer_boundary=old, workspace=workspace)
        with _client(app) as client:
            assert client.patch("/api/projects/1/edits", json={"q-p1-0": "owned saved edit"}).status_code == 200
    with own_workspace(workspace) as current:
        with pytest.raises(cp.CheckpointError, match="producer_retired"):
            old.admit()
        with old.operation(stale), pytest.raises(cp.CheckpointError, match="producer_retired"):
            with old.write():
                pytest.fail("retired writer admitted")
        app = server.create_app(project_dir=workspace.root, producer_boundary=current, workspace=workspace)
        with _client(app) as client:
            assert client.get("/api/projects/1/edits").json()["q-p1-0"] == "owned saved edit"
    assert _tree(project) == before


@pytest.mark.parametrize("failure", ["exception", "busy", "tainted"])
def test_unclean_workspace_never_automatically_reopens(source, tmp_path, failure):
    from bristlenose.study_workspace_owner import own_workspace

    project, out, record, _ = source
    workspace = stage_workspace(out / ".bristlenose", tmp_path / "owned", protected_root=project,
                                 expected_study_id=record.study_id)
    with pytest.raises((RuntimeError, cp.CheckpointError)):
        with own_workspace(workspace) as boundary:
            if failure == "exception":
                raise RuntimeError("startup failed")
            if failure == "busy":
                boundary._register_job(boundary.admit())
            else:
                with boundary.operation(), boundary.write():
                    boundary.taint()
    lifetime = workspace.directory / "workspace-lifetime.json"
    before = lifetime.read_bytes()
    assert json.loads(before)["phase"] == "active"
    with pytest.raises(cp.CheckpointError, match="workspace_unclean"):
        with own_workspace(workspace):
            pytest.fail("unclean owner admitted")
    assert lifetime.read_bytes() == before


@pytest.mark.parametrize("kill_owner", [False, True])
def test_real_process_owner_excludes_competitor_and_crash_refuses_reentry(source, tmp_path, kill_owner):
    import subprocess
    import sys
    from concurrent.futures import ThreadPoolExecutor

    from bristlenose.study_workspace_owner import own_workspace

    project, out, record, _ = source
    workspace = stage_workspace(out / ".bristlenose", tmp_path / "owned", protected_root=project,
                                 expected_study_id=record.study_id)
    code = """
import pathlib,sys,time
from bristlenose.study_workspace import load_workspace
from bristlenose.study_workspace_owner import own_workspace
workspace=load_workspace(pathlib.Path(sys.argv[1]),expected_study_id=sys.argv[2])
with own_workspace(workspace):
    print('owned',flush=True)
    sys.stdin.readline()
"""
    child = subprocess.Popen([sys.executable, "-c", code, str(workspace.directory), record.study_id],
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                             text=True, encoding="utf-8")
    reader = ThreadPoolExecutor(max_workers=1)
    try:
        assert child.stdout is not None
        assert reader.submit(child.stdout.readline).result(timeout=5).strip() == "owned"
        with pytest.raises(cp.CheckpointError, match="workspace_owned"):
            with own_workspace(workspace):
                pytest.fail("second owner admitted")
        if kill_owner:
            child.kill()
        else:
            assert child.stdin is not None
            child.stdin.write("close\n")
            child.stdin.flush()
        child.wait(timeout=5)
        if kill_owner:
            with pytest.raises(cp.CheckpointError, match="workspace_unclean"):
                with own_workspace(workspace):
                    pytest.fail("crashed owner reset")
        else:
            assert child.returncode == 0
            with own_workspace(workspace):
                pass
    finally:
        if child.poll() is None:
            child.kill()
            child.wait(timeout=5)
        reader.shutdown(wait=True)
        for stream in (child.stdin, child.stdout, child.stderr):
            if stream is not None:
                stream.close()


def test_competing_boundary_cannot_steal_owned_lifetime_or_taint_it(source, tmp_path):
    from bristlenose.study_workspace_owner import own_workspace

    project, out, record, _ = source
    workspace = stage_workspace(out / ".bristlenose", tmp_path / "owned", protected_root=project,
                                 expected_study_id=record.study_id)
    with own_workspace(workspace) as owner:
        competitor = ProducerBoundary(workspace.root, workspace.directory / "producer.db", record.study_id)
        with sqlite3.connect(competitor.state) as db:
            before = db.execute("SELECT * FROM producer").fetchall()
        with pytest.raises(cp.CheckpointError, match="producer_closed"):
            competitor.seal()
        competitor._finish_job("not-a-job", True)
        assert owner.admit().actor == owner.actor
        with sqlite3.connect(competitor.state) as db:
            assert db.execute("SELECT * FROM producer").fetchall() == before
    for action in (owner.admit, owner.seal, owner.owned_seal):
        with pytest.raises(cp.CheckpointError, match="producer_retired"):
            action()


def test_failed_clean_record_keeps_workspace_unclean_and_retires_actor(source, tmp_path, monkeypatch):
    from bristlenose import study_workspace_owner as owners

    project, out, record, _ = source
    workspace = stage_workspace(out / ".bristlenose", tmp_path / "owned", protected_root=project,
                                 expected_study_id=record.study_id)
    store = owners._store

    def fail(workspace, record):
        if record.phase == "clean":
            raise OSError("clean close failed")
        store(workspace, record)

    monkeypatch.setattr(owners, "_store", fail)
    with pytest.raises(OSError, match="clean close failed"):
        with owners.own_workspace(workspace) as owner:
            seal = owner.seal()
    with pytest.raises(cp.CheckpointError, match="producer_retired"):
        owner.reopen(seal)
    with pytest.raises(cp.CheckpointError, match="workspace_unclean"):
        with owners.own_workspace(workspace):
            pytest.fail("failed clean close admitted")


@pytest.mark.parametrize("corruption", ["duplicate", "missing", "wrong_base"])
def test_lifetime_corruption_refuses_without_repair(source, tmp_path, corruption):
    from bristlenose.study_workspace_owner import own_workspace

    project, out, record, _ = source
    workspace = stage_workspace(out / ".bristlenose", tmp_path / "owned", protected_root=project,
                                 expected_study_id=record.study_id)
    path = workspace.directory / "workspace-lifetime.json"
    if corruption == "missing":
        path.unlink()
    elif corruption == "duplicate":
        path.write_text(path.read_text().replace('{', '{"phase":"active",', 1))
    else:
        value = json.loads(path.read_text())
        value["base_fingerprint"] = "0" * 64
        path.write_text(json.dumps(value))
    before = _tree(workspace.directory)
    with pytest.raises((cp.CheckpointError, FileNotFoundError)):
        with own_workspace(workspace):
            pytest.fail("corrupt lifetime admitted")
    assert _tree(workspace.directory) == before


def test_retirement_rechecks_after_a_waiting_database_open(source, tmp_path, monkeypatch):
    import threading
    from concurrent.futures import ThreadPoolExecutor

    from bristlenose.study_workspace_owner import own_workspace

    project, out, record, _ = source
    workspace = stage_workspace(out / ".bristlenose", tmp_path / "owned", protected_root=project,
                                 expected_study_id=record.study_id)
    entered = threading.Event()
    release = threading.Event()
    connect = sqlite3.connect

    def delayed(*args, **kwargs):
        if threading.current_thread().name.startswith("old-owner"):
            entered.set()
            assert release.wait(5)
        return connect(*args, **kwargs)

    executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="old-owner")
    try:
        with own_workspace(workspace) as owner:
            seal = owner.seal()
            monkeypatch.setattr(sqlite3, "connect", delayed)
            pending = executor.submit(owner.reopen, seal)
            assert entered.wait(5)
        # The old transaction passed its first check before retirement.
        release.set()
        with pytest.raises(cp.CheckpointError, match="producer_retired"):
            pending.result(timeout=5)
        with own_workspace(workspace):
            pass  # Old queued work did not invalidate the clean-close evidence.
    finally:
        release.set()
        executor.shutdown(wait=True)


def test_clean_record_publication_and_retirement_are_one_fenced_interval(source, tmp_path, monkeypatch):
    import threading
    from concurrent.futures import ThreadPoolExecutor

    from bristlenose import study_workspace_owner as owners

    project, out, record, _ = source
    workspace = stage_workspace(out / ".bristlenose", tmp_path / "owned", protected_root=project,
                                 expected_study_id=record.study_id)
    store = owners._store
    connect = sqlite3.connect
    entered = threading.Event()
    executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="clean-racer")
    pending = []

    def observed_connect(*args, **kwargs):
        db = connect(*args, **kwargs)
        if threading.current_thread().name.startswith("clean-racer"):
            entered.set()
        return db

    def interleaved_store(workspace, record):
        if record.phase == "clean":
            pending.append(executor.submit(owner.reopen, record.seal))
            assert entered.wait(5)
        store(workspace, record)

    monkeypatch.setattr(sqlite3, "connect", observed_connect)
    monkeypatch.setattr(owners, "_store", interleaved_store)
    try:
        with owners.own_workspace(workspace) as owner:
            pass
        with pytest.raises(cp.CheckpointError, match="producer_retired"):
            pending[0].result(timeout=5)
        monkeypatch.setattr(owners, "_store", store)
        with owners.own_workspace(workspace):
            pass
    finally:
        executor.shutdown(wait=True)


@pytest.mark.parametrize("port", [0, 8150])
def test_server_runner_requires_completed_lifespan(source, tmp_path, monkeypatch, port):
    import uvicorn

    from bristlenose import cli
    from bristlenose.study_workspace_owner import own_workspace

    project, out, record, _ = source
    workspace = stage_workspace(out / ".bristlenose", tmp_path / "owned", protected_root=project,
                                 expected_study_id=record.study_id)
    if port:
        monkeypatch.setattr(uvicorn, "run", lambda *args, **kwargs: None)
    else:
        monkeypatch.setattr(cli, "_serve_dynamic_port", lambda *args, **kwargs: None)
    with pytest.raises(cp.CheckpointError, match="workspace_server_unclean"):
        cli._start_server(workspace.root, port=port, open_browser=False, workspace=workspace)
    with pytest.raises(cp.CheckpointError, match="workspace_unclean"):
        with own_workspace(workspace):
            pytest.fail("server without completed lifespan marked clean")


def test_fixed_server_runner_holds_owner_through_factory_and_shutdown(source, tmp_path, monkeypatch):
    import uvicorn

    from bristlenose import cli
    from bristlenose.study_workspace_owner import own_workspace

    project, out, record, _ = source
    workspace = stage_workspace(out / ".bristlenose", tmp_path / "owned", protected_root=project,
                                 expected_study_id=record.study_id)

    def run(app, **kwargs):
        assert kwargs["port"] == 8150
        with pytest.raises(cp.CheckpointError, match="workspace_owned"):
            with own_workspace(workspace):
                pytest.fail("runner lost ownership")
        with _client(app) as client:
            assert client.patch("/api/projects/1/edits", json={"q-p1-0": "runner saved edit"}).status_code == 200

    monkeypatch.setattr(uvicorn, "run", run)
    cli._start_server(workspace.root, port=8150, open_browser=False, workspace=workspace)
    with own_workspace(workspace):
        pass


def test_dynamic_socket_runner_preserves_edit_and_clean_shutdown(source, tmp_path):
    import os
    import signal
    import subprocess
    import sys
    import urllib.request
    from concurrent.futures import ThreadPoolExecutor

    from bristlenose.study_workspace_owner import own_workspace

    project, out, record, _ = source
    workspace = stage_workspace(out / ".bristlenose", tmp_path / "owned", protected_root=project,
                                 expected_study_id=record.study_id)
    before = _tree(project)
    code = """
import pathlib,sys
args=sys.argv[1:]  # CLI shorthand injection intentionally mutates sys.argv on import.
from bristlenose import cli
from bristlenose.server import app as server
from bristlenose.study_workspace import load_workspace
workspace=load_workspace(pathlib.Path(args[0]),expected_study_id=args[1])
server._STATIC_DIR=pathlib.Path(args[2])
cli._print_mcp_connect=lambda port: print('OWNEDPORT:'+str(port),flush=True)
cli._start_server(workspace.root,port=0,open_browser=False,workspace=workspace)
"""
    env = dict(os.environ, _BRISTLENOSE_AUTH_TOKEN="synthetic-owned-server")
    env.pop("_BRISTLENOSE_HOSTED_BY_DESKTOP", None)
    child = subprocess.Popen([sys.executable, "-c", code, str(workspace.directory), record.study_id,
                              str(tmp_path / "static")], env=env, stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, text=True, encoding="utf-8")
    reader = ThreadPoolExecutor(max_workers=1)

    def ready():
        assert child.stdout is not None
        for line in child.stdout:
            if line.startswith("OWNEDPORT:"):
                return int(line.partition(":")[2])
        raise AssertionError("server exited before binding: " + (child.stderr.read() if child.stderr else ""))

    try:
        port = reader.submit(ready).result(timeout=15)
        import re

        with urllib.request.urlopen(f"http://127.0.0.1:{port}/report/", timeout=5) as response:
            match = re.search(r'__BRISTLENOSE_REPORT_GENERATION__ = "([a-f0-9-]+)"', response.read().decode())
        assert match is not None
        generation = match.group(1)
        url = f"http://127.0.0.1:{port}/api/projects/1/edits"
        request = urllib.request.Request(url, data=json.dumps({"q-p1-0": "socket saved edit"}).encode(),
                                         method="PATCH", headers={"Authorization": "Bearer synthetic-owned-server",
                                                                  "Content-Type": "application/json",
                                                                  "X-Bristlenose-Report-Generation": generation})
        with urllib.request.urlopen(request, timeout=5) as response:
            assert response.status == 200
        with pytest.raises(cp.CheckpointError, match="workspace_owned"):
            with own_workspace(workspace):
                pytest.fail("live socket server lost ownership")
        child.send_signal(signal.SIGTERM)
        child.wait(timeout=15)
        assert child.returncode == 0, child.stderr.read() if child.stderr else ""
        assert json.loads((workspace.directory / "workspace-lifetime.json").read_bytes())["phase"] == "clean"
        with own_workspace(workspace):
            pass
        with sqlite3.connect(workspace.root / ".bristlenose/bristlenose.db") as db:
            assert db.execute("SELECT edited_text FROM quote_edits").fetchone() == ("socket saved edit",)
        assert _tree(project) == before
    finally:
        if child.poll() is None:
            child.kill()
            child.wait(timeout=5)
        reader.shutdown(wait=True)
        for stream in (child.stdout, child.stderr):
            if stream is not None:
                stream.close()


@pytest.mark.parametrize("phase", ["startup", "shutdown"])
def test_swallowed_lifespan_error_cannot_publish_clean_lifetime(source, tmp_path, monkeypatch, phase):
    from contextlib import asynccontextmanager

    import uvicorn

    from bristlenose import cli

    project, out, record, server = source
    workspace = stage_workspace(out / ".bristlenose", tmp_path / "owned", protected_root=project,
                                 expected_study_id=record.study_id)
    create = server._create_app

    def failing_factory(*args, **kwargs):
        app = create(*args, **kwargs)
        previous = app.router.lifespan_context

        @asynccontextmanager
        async def failed_lifespan(application):
            async with previous(application):
                if phase == "startup":
                    raise RuntimeError("synthetic startup failure")
                yield
            if phase == "shutdown":
                raise RuntimeError("synthetic shutdown failure")

        app.router.lifespan_context = failed_lifespan
        return app

    def swallowed_run(app, **kwargs):
        try:
            with _client(app):
                pass
        except Exception as exc:
            import traceback

            # MCP/AnyIO may wrap the original lifespan error in an ExceptionGroup.
            assert f"synthetic {phase} failure" in "".join(traceback.format_exception(exc))
        else:
            pytest.fail("lifespan did not fail")

    monkeypatch.setattr(server, "_create_app", failing_factory)
    monkeypatch.setattr(uvicorn, "run", swallowed_run)
    with pytest.raises(cp.CheckpointError, match="workspace_server_unclean"):
        cli._start_server(workspace.root, port=8150, open_browser=False, workspace=workspace)
    assert json.loads((workspace.directory / "workspace-lifetime.json").read_bytes())["phase"] == "active"


@pytest.mark.parametrize("environment", [False, True])
def test_owned_runner_refuses_reload_before_claiming_workspace(source, tmp_path, monkeypatch, environment):
    from bristlenose import cli

    project, out, record, _ = source
    workspace = stage_workspace(out / ".bristlenose", tmp_path / "owned", protected_root=project,
                                 expected_study_id=record.study_id)
    if environment:
        monkeypatch.setenv("_BRISTLENOSE_DEV", "1")
    before = _tree(workspace.directory)
    with pytest.raises(ValueError, match="does not support reload"):
        cli._start_server(workspace.root, port=0, dev=not environment, workspace=workspace)
    assert _tree(workspace.directory) == before


def test_actual_saved_edits_publish_and_return_through_two_owned_workspaces(source, tmp_path):
    from bristlenose.study_workspace_owner import own_workspace

    project, out, first, server = source
    publication = out / ".bristlenose"
    original_database = (publication / "bristlenose.db").read_bytes()
    previous = first
    for number, edit in enumerate(("office edit", "home return edit"), start=1):
        workspace = stage_workspace(publication, tmp_path / f"private-{number}", protected_root=project,
                                     expected_study_id=first.study_id)
        assert workspace.base == previous
        with own_workspace(workspace) as boundary:
            app = server.create_app(project_dir=workspace.root, producer_boundary=boundary, workspace=workspace)
            with _client(app) as client:
                if number == 2:
                    assert client.get("/api/projects/1/edits").json()["q-p1-0"] == "office edit"
                assert client.patch("/api/projects/1/edits", json={"q-p1-0": edit}).status_code == 200
            completed, _, inventory = publish_report(
                boundary, publication, machine_id=f"synthetic-{number}",
                completed_at="2026-10-27T10:00:00Z", previous_checkpoint_id=workspace.base.checkpoint_id,
                expected_predecessor=workspace.base)
            assert completed.previous_checkpoint_id == previous.checkpoint_id
            assert inventory.required <= {f.path for f in completed.files}
        assert cp.read_record(publication / cp.RECORD_NAME) == completed
        assert json.loads((workspace.directory / "workspace-lifetime.json").read_bytes())["phase"] == "clean"
        previous = completed
    # Publication is a new payload/head, not in-place mutation of the syncing DB.
    assert (publication / "bristlenose.db").read_bytes() == original_database
    final = stage_workspace(publication, tmp_path / "final", protected_root=project,
                             expected_study_id=first.study_id)
    with sqlite3.connect(final.root / ".bristlenose/bristlenose.db") as db:
        assert db.execute("SELECT edited_text FROM quote_edits").fetchone() == ("home return edit",)
    assert [r.checkpoint_id for r in cp.ancestors(publication, previous)] == [previous.checkpoint_id, previous.previous_checkpoint_id, first.checkpoint_id]


@pytest.mark.parametrize("conflict", ["same_id", "newer_head"])
def test_workspace_publication_refuses_changed_predecessor_and_keeps_local_edits(source, tmp_path, conflict):
    from bristlenose.study_workspace_owner import own_workspace

    project, out, record, server = source
    publication = out / ".bristlenose"
    workspace = stage_workspace(publication, tmp_path / "owned", protected_root=project,
                                 expected_study_id=record.study_id)
    changed = record.model_copy(update={"machine_name": "Different metadata, same id"})
    if conflict == "newer_head":
        import shutil

        changed = record.model_copy(update={"checkpoint_id": str(uuid4()),
                                            "previous_checkpoint_id": record.checkpoint_id})
        shutil.copytree(publication / cp.DATA_DIR / record.checkpoint_id,
                        publication / cp.DATA_DIR / changed.checkpoint_id)
    cp._replace_record(publication / cp.RECORD_NAME, changed)
    before = _tree(publication)
    with own_workspace(workspace) as boundary:
        app = server.create_app(project_dir=workspace.root, producer_boundary=boundary, workspace=workspace)
        with _client(app) as client:
            assert client.patch("/api/projects/1/edits", json={"q-p1-0": "retain on refusal"}).status_code == 200
        with pytest.raises(cp.CheckpointError, match="predecessor_changed"):
            publish_report(boundary, publication, machine_id="synthetic",
                           completed_at="2026-10-27T10:00:00Z", previous_checkpoint_id=record.checkpoint_id,
                           expected_predecessor=workspace.base)
    assert _tree(publication) == before
    with sqlite3.connect(workspace.root / ".bristlenose/bristlenose.db") as db:
        assert db.execute("SELECT edited_text FROM quote_edits").fetchone() == ("retain on refusal",)


def test_confirmed_publication_survives_clean_restart_without_restaging(source, tmp_path):
    from bristlenose.study_workspace_owner import own_workspace, publish_workspace

    project, out, first, server = source
    publication = out / ".bristlenose"
    workspace = stage_workspace(publication, tmp_path / "owned", protected_root=project,
                                 expected_study_id=first.study_id)
    base_bytes = (workspace.directory / "base-checkpoint.json").read_bytes()
    previous = first
    for edit in ("first local publish", "second local publish"):
        workspace = load_workspace(workspace.directory, expected_study_id=first.study_id)
        with own_workspace(workspace) as boundary:
            app = server.create_app(project_dir=workspace.root, producer_boundary=boundary, workspace=workspace)
            with _client(app) as client:
                if previous != first:
                    assert client.get("/api/projects/1/edits").json()["q-p1-0"] == "first local publish"
                assert client.patch("/api/projects/1/edits", json={"q-p1-0": edit}).status_code == 200
            completed, _, _ = publish_workspace(workspace, boundary, publication, machine_id="synthetic",
                                                 completed_at="2026-10-27T10:00:00Z")
            assert completed.previous_checkpoint_id == previous.checkpoint_id
        lifetime = json.loads((workspace.directory / "workspace-lifetime.json").read_bytes())
        assert lifetime["phase"] == "clean"
        assert lifetime["publication_pending"] is False
        assert lifetime["published"]["checkpoint_id"] == completed.checkpoint_id
        previous = completed
    assert (workspace.directory / "base-checkpoint.json").read_bytes() == base_bytes
    assert workspace.base == first
    assert cp.read_record(publication / cp.RECORD_NAME) == previous
    staged = stage_workspace(publication, tmp_path / "receiver", protected_root=project,
                              expected_study_id=first.study_id)
    with sqlite3.connect(staged.root / ".bristlenose/bristlenose.db") as db:
        assert db.execute("SELECT edited_text FROM quote_edits").fetchone() == ("second local publish",)


@pytest.mark.parametrize("fault", ["before_head", "after_head", "receipt", "receipt_after"])
def test_caught_publication_failure_keeps_pending_and_blocks_clean_restart(source, tmp_path, monkeypatch, fault):
    from bristlenose import study_workspace_owner as owners

    project, out, first, server = source
    publication = out / ".bristlenose"
    workspace = stage_workspace(publication, tmp_path / "owned", protected_root=project,
                                 expected_study_id=first.study_id)
    replace = cp._replace_record
    store = owners._store

    def fail_replace(path, record):
        if path == publication / cp.RECORD_NAME:
            if fault == "after_head":
                replace(path, record)
            raise OSError("synthetic publication failure")
        return replace(path, record)

    def fail_store(workspace, record):
        if record.published is not None and not record.publication_pending:
            if fault == "receipt_after":
                store(workspace, record)
            raise OSError("synthetic receipt failure")
        return store(workspace, record)

    if fault in {"receipt", "receipt_after"}:
        monkeypatch.setattr(owners, "_store", fail_store)
    else:
        monkeypatch.setattr(cp, "_replace_record", fail_replace)
    with pytest.raises(cp.CheckpointError, match="workspace_publication_pending"):
        with owners.own_workspace(workspace) as boundary:
            app = server.create_app(project_dir=workspace.root, producer_boundary=boundary, workspace=workspace)
            with _client(app) as client:
                assert client.patch("/api/projects/1/edits", json={"q-p1-0": "retain uncertain edit"}).status_code == 200
            with pytest.raises(OSError, match="synthetic"):
                owners.publish_workspace(workspace, boundary, publication, machine_id="synthetic",
                                          completed_at="2026-10-27T10:00:00Z")
            with pytest.raises(cp.CheckpointError, match="producer_publication_uncertain"):
                boundary.admit()
            # A caught error must not let the context publish a clean receipt.
    lifetime = json.loads((workspace.directory / "workspace-lifetime.json").read_bytes())
    assert lifetime["phase"] == "active"
    assert lifetime["publication_pending"] is (fault != "receipt_after")
    with pytest.raises(cp.CheckpointError, match="workspace_unclean"):
        with owners.own_workspace(workspace):
            pytest.fail("uncertain publication restarted writable")
    with sqlite3.connect(workspace.root / ".bristlenose/bristlenose.db") as db:
        assert db.execute("SELECT edited_text FROM quote_edits").fetchone() == ("retain uncertain edit",)
    head = cp.read_record(publication / cp.RECORD_NAME)
    if fault == "before_head":
        assert head == first
    else:
        assert head.previous_checkpoint_id == first.checkpoint_id
        assert (publication / cp.DATA_DIR / head.checkpoint_id).is_dir()


def test_lifetime_envelope_preserves_checkpoint_limit(source, tmp_path):
    from bristlenose import study_workspace_owner as owners

    project, out, base, _ = source
    workspace = stage_workspace(out / ".bristlenose", tmp_path / "owned", protected_root=project,
                                 expected_study_id=base.study_id)
    # Metadata-only envelope boundary: no giant file/path is materialised.
    entry = base.files[-1]
    padding = cp.MAX_RECORD_BYTES - len(base.encoded()) - 32
    padded = entry.model_copy(update={"path": entry.path + "x" * padding})
    published = base.model_copy(update={"files": (*base.files[:-1], padded)})
    published = cp.ReportCheckpoint.model_validate_json(published.encoded())
    assert cp.MAX_RECORD_BYTES - 64 < len(published.encoded()) <= cp.MAX_RECORD_BYTES
    lifetime = owners.WorkspaceLifetime(schema=1, base_fingerprint=base.fingerprint(), phase="active",
                                        actor="synthetic", published=published)
    assert len(lifetime.model_dump_json().encode()) > cp.MAX_RECORD_BYTES
    owners._store(workspace, lifetime)
    assert owners._read_lifetime(workspace).published == published
    oversized = published.model_copy(update={"files": (*published.files[:-1],
        padded.model_copy(update={"path": padded.path + "y" * 100}))})
    owners._store(workspace, lifetime.model_copy(update={"published": oversized}))
    with pytest.raises(cp.CheckpointError, match="workspace_lifetime_invalid"):
        owners._read_lifetime(workspace)


def test_foreign_head_after_confirmed_publish_keeps_local_edit_and_pending(source, tmp_path):
    from bristlenose.study_workspace_owner import own_workspace, publish_workspace

    project, out, first, server = source
    publication = out / ".bristlenose"
    workspace = stage_workspace(publication, tmp_path / "owned", protected_root=project,
                                 expected_study_id=first.study_id)
    with own_workspace(workspace) as boundary:
        completed, _, _ = publish_workspace(workspace, boundary, publication, machine_id="synthetic",
                                             completed_at="2026-10-27T10:00:00Z")
    foreign = completed.model_copy(update={"checkpoint_id": str(uuid4()),
                                           "previous_checkpoint_id": completed.checkpoint_id})
    cp._replace_record(publication / cp.RECORD_NAME, foreign)
    with pytest.raises(cp.CheckpointError, match="workspace_publication_pending"):
        with own_workspace(workspace) as boundary:
            app = server.create_app(project_dir=workspace.root, producer_boundary=boundary, workspace=workspace)
            with _client(app) as client:
                assert client.patch("/api/projects/1/edits", json={"q-p1-0": "retain against foreign"}).status_code == 200
            with pytest.raises(cp.CheckpointError, match="predecessor_changed"):
                publish_workspace(workspace, boundary, publication, machine_id="synthetic",
                                   completed_at="2026-10-27T10:00:00Z")
    assert cp.read_record(publication / cp.RECORD_NAME) == foreign
    with sqlite3.connect(workspace.root / ".bristlenose/bristlenose.db") as db:
        assert db.execute("SELECT edited_text FROM quote_edits").fetchone() == ("retain against foreign",)


def test_publication_rejects_unowned_coordinator_before_creating_source_state(source, tmp_path):
    from bristlenose.study_workspace_owner import own_workspace, publish_workspace

    project, out, base, _ = source
    workspace = stage_workspace(out / ".bristlenose", tmp_path / "owned", protected_root=project,
                                 expected_study_id=base.study_id)
    unexpected = project / "unexpected-coordinator.db"
    with own_workspace(workspace):
        wrong = ProducerBoundary(workspace.root, unexpected, base.study_id)
        with pytest.raises(cp.CheckpointError, match="workspace_owner_mismatch"):
            publish_workspace(workspace, wrong, out / ".bristlenose", machine_id="synthetic",
                               completed_at="2026-10-27T10:00:00Z")
    assert not unexpected.exists()


def test_new_source_announcement_fences_old_writes_and_keeps_jobs_and_edits(source, tmp_path):
    from bristlenose.study_workspace_owner import own_workspace
    from bristlenose.study_workspace_source import observe_workspace

    project, out, base, server = source
    publication = out / ".bristlenose"
    workspace = stage_workspace(publication, tmp_path / "owned", protected_root=project,
                                 expected_study_id=base.study_id)
    incoming = base.model_copy(update={"checkpoint_id": str(uuid4()), "previous_checkpoint_id": base.checkpoint_id,
                                       "machine_name": "Home Mac"})
    with pytest.raises(cp.CheckpointError, match="workspace_source_changed"):
        with own_workspace(workspace) as boundary:
            app = server.create_app(project_dir=workspace.root, producer_boundary=boundary, workspace=workspace)
            with _client(app) as client:
                assert client.patch("/api/projects/1/edits", json={"q-p1-0": "keep local edit"}).status_code == 200
                assert observe_workspace(workspace, boundary, publication).state == "current"
                permit = boundary.admit()
                boundary._register_job(permit)
                cp._replace_record(publication / cp.RECORD_NAME, incoming)
                # No payload exists for the newly arrived announcement.
                assert not (publication / cp.DATA_DIR / incoming.checkpoint_id).exists()
                with pytest.raises(cp.CheckpointError, match="workspace_source_changed"):
                    observe_workspace(workspace, boundary, publication)
                assert client.patch("/api/projects/1/edits", json={"q-p1-0": "late overwrite"}).status_code == 409
                with boundary.operation(permit), pytest.raises(cp.CheckpointError, match="producer_source_changed"):
                    with boundary.write():
                        pytest.fail("old permit wrote after source change")
    with sqlite3.connect(workspace.root / ".bristlenose/bristlenose.db") as db:
        assert db.execute("SELECT edited_text FROM quote_edits").fetchone() == ("keep local edit",)
    with sqlite3.connect(workspace.directory / "producer.db") as db:
        assert db.execute("SELECT phase FROM producer").fetchone() == ("blocked",)
        assert db.execute("SELECT count(*) FROM jobs").fetchone() == (1,)
    lifetime = json.loads((workspace.directory / "workspace-lifetime.json").read_bytes())
    assert lifetime["source_checkpoint"] == incoming.checkpoint_id
    assert lifetime["source_machine_name"] == "Home Mac"
    cp._replace_record(publication / cp.RECORD_NAME, base)  # Late old arrival cannot erase memory.
    with pytest.raises(cp.CheckpointError, match="workspace_unclean"):
        with own_workspace(workspace):
            pytest.fail("rollback cleared source-change fence")


def test_known_older_delivery_does_not_fence_confirmed_local_version(source, tmp_path):
    from bristlenose.study_workspace_owner import own_workspace, publish_workspace
    from bristlenose.study_workspace_source import observe_workspace

    project, out, base, _ = source
    publication = out / ".bristlenose"
    workspace = stage_workspace(publication, tmp_path / "owned", protected_root=project,
                                 expected_study_id=base.study_id)
    with own_workspace(workspace) as boundary:
        assert observe_workspace(workspace, boundary, publication).state == "current"
        completed, seal, _ = publish_workspace(workspace, boundary, publication, machine_id="synthetic",
                                               completed_at="2026-10-27T10:00:00Z")
        boundary.reopen(seal)
        cp._replace_record(publication / cp.RECORD_NAME, base)
        result = observe_workspace(workspace, boundary, publication)
        assert result.state == "older" and result.head == base
        assert boundary.admit().study_id == base.study_id
        assert completed.previous_checkpoint_id == base.checkpoint_id


@pytest.mark.parametrize("failure", ["missing", "invalid", "timeout", "ledger"])
def test_source_observation_failure_cannot_leave_writable_owner(source, tmp_path, monkeypatch, failure):
    from bristlenose.study_checkpoint_state import ObservationStore
    from bristlenose.study_workspace_owner import own_workspace
    from bristlenose.study_workspace_source import observe_workspace

    project, out, base, _ = source
    publication = out / ".bristlenose"
    workspace = stage_workspace(publication, tmp_path / "owned", protected_root=project,
                                 expected_study_id=base.study_id)
    with pytest.raises(cp.CheckpointError, match="workspace_source_changed"):
        with own_workspace(workspace) as boundary:
            if failure == "missing":
                (publication / cp.RECORD_NAME).unlink()
            elif failure == "invalid":
                (publication / cp.RECORD_NAME).write_text("{")
            elif failure == "timeout":
                def timeout(*args, **kwargs):
                    raise cp.CheckpointError("read_timeout")
                monkeypatch.setattr(cp, "read_record", timeout)
            else:
                def failed_ledger(*args, **kwargs):
                    raise sqlite3.OperationalError("synthetic full disk")
                monkeypatch.setattr(ObservationStore, "observe", failed_ledger)
            with pytest.raises(cp.CheckpointError, match="workspace_source_changed"):
                observe_workspace(workspace, boundary, publication)
            with pytest.raises(cp.CheckpointError, match="producer_source_changed"):
                boundary.admit()


def test_source_observation_serializes_with_own_publication_confirmation(source, tmp_path, monkeypatch):
    import threading
    from concurrent.futures import ThreadPoolExecutor

    from bristlenose.study_workspace_owner import own_workspace, publish_workspace
    from bristlenose.study_workspace_source import observe_workspace

    project, out, base, _ = source
    publication = out / ".bristlenose"
    workspace = stage_workspace(publication, tmp_path / "owned", protected_root=project,
                                 expected_study_id=base.study_id)
    replaced = threading.Event()
    release = threading.Event()
    original = cp._replace_record

    def pause_after_head(path, record):
        original(path, record)
        if path == publication / cp.RECORD_NAME:
            replaced.set()
            assert release.wait(5)

    monkeypatch.setattr(cp, "_replace_record", pause_after_head)
    executor = ThreadPoolExecutor(max_workers=2)
    try:
        with own_workspace(workspace) as boundary:
            publishing = executor.submit(publish_workspace, workspace, boundary, publication,
                                          machine_id="synthetic", completed_at="2026-10-27T10:00:00Z")
            assert replaced.wait(5)
            observing = executor.submit(observe_workspace, workspace, boundary, publication)
            release.set()
            completed = publishing.result(timeout=5)[0]
            observed = observing.result(timeout=5)
            assert observed.state == "current" and observed.head == completed
    finally:
        release.set()
        executor.shutdown(wait=True)


@pytest.mark.parametrize("restart", [False, True])
def test_multiple_confirmed_publications_bridge_between_observations(source, tmp_path, restart):
    from bristlenose.study_workspace_owner import own_workspace, publish_workspace
    from bristlenose.study_workspace_source import observe_workspace

    project, out, base, _ = source
    publication = out / ".bristlenose"
    workspace = stage_workspace(publication, tmp_path / "owned", protected_root=project,
                                 expected_study_id=base.study_id)
    with own_workspace(workspace) as boundary:
        assert observe_workspace(workspace, boundary, publication).state == "current"
        for _ in range(2):
            completed, seal, _ = publish_workspace(workspace, boundary, publication, machine_id="synthetic",
                                                   completed_at="2026-10-27T10:00:00Z")
            boundary.reopen(seal)
        if not restart:
            observed = observe_workspace(workspace, boundary, publication)
            assert observed.state == "current" and observed.head == completed
    if restart:
        with own_workspace(workspace) as boundary:
            observed = observe_workspace(workspace, boundary, publication)
            assert observed.state == "current" and observed.head == completed


@pytest.mark.parametrize("failure", ["symlink_loop", "missing_lifetime", "invalid_lifetime"])
def test_observation_provenance_and_resolution_errors_immediately_fence(source, tmp_path, failure):
    from bristlenose.study_workspace_owner import own_workspace
    from bristlenose.study_workspace_source import observe_workspace

    project, out, base, _ = source
    publication = out / ".bristlenose"
    workspace = stage_workspace(publication, tmp_path / "owned", protected_root=project,
                                 expected_study_id=base.study_id)
    with pytest.raises(cp.CheckpointError, match="workspace_source_changed"):
        with own_workspace(workspace) as boundary:
            if failure == "symlink_loop":
                loop = project / "loop"
                loop.symlink_to("loop")
                publication = loop
            elif failure == "missing_lifetime":
                (workspace.directory / "workspace-lifetime.json").unlink()
            else:
                (workspace.directory / "workspace-lifetime.json").write_text("{")
            with pytest.raises(cp.CheckpointError, match="workspace_source_changed"):
                observe_workspace(workspace, boundary, publication)
            with pytest.raises(cp.CheckpointError, match="producer_source_changed"):
                boundary.admit()
    with sqlite3.connect(workspace.directory / "producer.db") as db:
        assert db.execute("SELECT phase FROM producer").fetchone() == ("blocked",)


def test_workspace_controller_cannot_invert_short_write_lock_order(source, tmp_path):
    from bristlenose.study_workspace_owner import own_workspace
    from bristlenose.study_workspace_source import observe_workspace

    project, out, base, _ = source
    workspace = stage_workspace(out / ".bristlenose", tmp_path / "owned", protected_root=project,
                                 expected_study_id=base.study_id)
    with own_workspace(workspace) as boundary:
        with boundary.operation(), boundary.write():
            with pytest.raises(cp.CheckpointError, match="producer_control_inside_write"):
                observe_workspace(workspace, boundary, out / ".bristlenose")


def test_first_observation_of_older_head_uses_confirmed_expected_ancestry(source, tmp_path):
    from bristlenose.study_workspace_owner import own_workspace, publish_workspace
    from bristlenose.study_workspace_source import observe_workspace

    project, out, base, _ = source
    publication = out / ".bristlenose"
    workspace = stage_workspace(publication, tmp_path / "owned", protected_root=project,
                                 expected_study_id=base.study_id)
    with own_workspace(workspace) as boundary:
        for _ in range(2):
            _, seal, _ = publish_workspace(workspace, boundary, publication, machine_id="synthetic",
                                            completed_at="2026-10-27T10:00:00Z")
            boundary.reopen(seal)
        cp._replace_record(publication / cp.RECORD_NAME, base)
        result = observe_workspace(workspace, boundary, publication)
        assert result.state == "older" and result.head == base
        assert boundary.admit().study_id == base.study_id


@pytest.mark.parametrize("failure", ["coordinator", "notice_before", "notice_after"])
def test_observation_fencing_failure_still_refuses_admission(source, tmp_path, monkeypatch, failure):
    from contextlib import contextmanager

    from bristlenose import study_workspace_owner as owners
    from bristlenose.study_workspace_source import observe_workspace

    project, out, base, _ = source
    publication = out / ".bristlenose"
    workspace = stage_workspace(publication, tmp_path / "owned", protected_root=project,
                                 expected_study_id=base.study_id)
    incoming = base.model_copy(update={"checkpoint_id": str(uuid4()), "previous_checkpoint_id": base.checkpoint_id})
    with pytest.raises(cp.CheckpointError, match="workspace_source_changed"):
        with owners.own_workspace(workspace) as boundary:
            cp._replace_record(publication / cp.RECORD_NAME, incoming)
            if failure == "coordinator":
                @contextmanager
                def failed_transaction():
                    raise sqlite3.OperationalError("synthetic fence failure")
                    yield
                monkeypatch.setattr(boundary, "_transaction", failed_transaction)
            else:
                store = owners._store

                def failed_notice(workspace, record):
                    if record.source_block is not None:
                        if failure == "notice_after":
                            store(workspace, record)
                        raise OSError("synthetic notice failure")
                    store(workspace, record)

                monkeypatch.setattr(owners, "_store", failed_notice)
            with pytest.raises((OSError, sqlite3.Error), match="synthetic"):
                observe_workspace(workspace, boundary, publication)
            with pytest.raises(cp.CheckpointError, match="producer_source_changed"):
                boundary.admit()
    with pytest.raises(cp.CheckpointError, match="workspace_unclean"):
        with owners.own_workspace(workspace):
            pytest.fail("failed source fence was cleanly reopened")


def test_retained_read_surface_survives_fence_and_missing_source_without_writes(source, tmp_path):
    from bristlenose.server.read_surface import create_read_app
    from bristlenose.study_workspace_owner import own_workspace
    from bristlenose.study_workspace_source import observe_workspace

    project, out, base, server = source
    workspace = stage_workspace(out / ".bristlenose", tmp_path / "owned", protected_root=project,
                                 expected_study_id=base.study_id)
    with pytest.raises(cp.CheckpointError, match="workspace_source_changed"):
        with own_workspace(workspace) as boundary:
            app = server.create_app(project_dir=workspace.root, producer_boundary=boundary, workspace=workspace)
            with _client(app) as client:
                assert client.patch("/api/projects/1/edits", json={"q-p1-0": "retained dirty work"}).status_code == 200
            incoming = base.model_copy(update={"checkpoint_id": str(uuid4()),
                                               "previous_checkpoint_id": base.checkpoint_id})
            cp._replace_record(out / ".bristlenose" / cp.RECORD_NAME, incoming)
            with pytest.raises(cp.CheckpointError, match="workspace_source_changed"):
                observe_workspace(workspace, boundary, out / ".bristlenose")
    project.rename(tmp_path / "source-gone")
    before = _tree(workspace.directory)
    read = create_read_app(workspace)
    with _client(read) as client:
        for route in ("info", "dashboard", "sessions", "quotes", "people", "tapestry", "transcripts/s1",
                      "codebook", "signals/sentiment", "signals/codebooks", "edits", "tags", "hidden",
                      "starred", "deleted-badges", "framework-states", "hidden-tag-groups"):
            response = client.get("/api/projects/1/" + route)
            assert response.status_code == 200, (route, response.text)
            assert response.headers["x-bristlenose-read-checkpoint"] == base.checkpoint_id
        assert "A: original quote" in client.get("/api/projects/1/quotes").text
        assert "retained dirty work" not in client.get("/api/projects/1/quotes").text
        assert client.get("/report/").status_code == 200
        assert client.get("/api/health").status_code == 200
        assert read.state.mcp_mounted is False
        assert not hasattr(read.state, "scene_strips")
        assert client.patch("/api/projects/1/edits", json={"q-p1-0": "forbidden"}).status_code == 409
        assert client.post("/api/projects/1/anything", json={}).status_code == 409
        for path in ("/mcp/", "/media/recording.mp4", "/api/projects/1/screens/still",
                     "/api/projects/1/signals/elaborations", "/api/projects/1/export"):
            assert client.get(path).status_code == 409
        client.cookies.clear()  # /report/ sets the normal valid browser auth cookie.
        assert client.get("/api/projects/1/quotes", headers={"Authorization": "Bearer wrong"}).status_code == 401
        assert client.get("/report/", headers={"Host": "evil.example"}).status_code == 400
    assert _tree(workspace.directory) == before
    with sqlite3.connect(workspace.root / ".bristlenose/bristlenose.db") as db:
        assert db.execute("SELECT edited_text FROM quote_edits").fetchone() == ("retained dirty work",)


def test_retained_database_refuses_raw_sql_writes_and_attach(source, tmp_path):
    from sqlalchemy import text
    from sqlalchemy.exc import DatabaseError

    from bristlenose.study_workspace_read import open_retained_report

    project, out, base, _ = source
    workspace = stage_workspace(out / ".bristlenose", tmp_path / "owned", protected_root=project,
                                 expected_study_id=base.study_id)
    before = _tree(workspace.directory / "read-cache")
    binding = open_retained_report(workspace)
    destination = tmp_path / "forbidden.db"
    try:
        with binding.factory() as db:
            assert db.execute(text("SELECT text FROM quotes")).fetchone() == ("A: original quote",)
            assert db.execute(text("PRAGMA query_only")).fetchone() == (1,)
        for statement in ("UPDATE quotes SET text='forbidden'", "PRAGMA query_only=OFF",
                          f"ATTACH DATABASE '{destination}' AS forbidden"):
            with binding.factory() as db, pytest.raises(DatabaseError):
                db.execute(text(statement))
                db.commit()
    finally:
        binding.engine.dispose()
    assert not destination.exists()
    assert _tree(workspace.directory / "read-cache") == before


@pytest.mark.parametrize("damage", ["hash", "hardlink", "symlink_root"])
def test_retained_read_refuses_changed_or_shared_bytes_before_database_open(source, tmp_path, monkeypatch, damage):
    import os

    from bristlenose.study_workspace_read import open_retained_report

    project, out, base, _ = source
    workspace = stage_workspace(out / ".bristlenose", tmp_path / "owned", protected_root=project,
                                 expected_study_id=base.study_id)
    cache = workspace.directory / "read-cache"
    database = cache / "bristlenose-output/.bristlenose/bristlenose.db"
    if damage == "hash":
        data = database.read_bytes()
        database.write_bytes(b"x" + data[1:])
    elif damage == "hardlink":
        database.unlink()
        os.link(workspace.root / ".bristlenose/bristlenose.db", database)
    else:
        cache.rename(workspace.directory / "old-cache")
        cache.symlink_to("old-cache", target_is_directory=True)

    def no_database(*args, **kwargs):
        pytest.fail("invalid retained bytes reached SQLite")

    monkeypatch.setattr(sqlite3, "connect", no_database)
    with pytest.raises(cp.CheckpointError):
        open_retained_report(workspace)


@pytest.mark.parametrize("query", ["true", "1", "yes", "on", "TRUE"])
def test_retained_signals_cannot_start_elaboration_via_query(source, tmp_path, monkeypatch, query):
    from bristlenose.server.read_surface import create_read_app
    from bristlenose.server.routes import signals

    project, out, base, _ = source
    workspace = stage_workspace(out / ".bristlenose", tmp_path / "owned", protected_root=project,
                                 expected_study_id=base.study_id)
    app = create_read_app(workspace)

    async def forbidden(*args, **kwargs):
        pytest.fail("retained request entered live elaboration")
        yield

    def no_database(request):
        pytest.fail("elaboration refusal must happen before data-dependent analysis")

    monkeypatch.setattr(signals, "_elaborate_signals", forbidden)
    monkeypatch.setattr(signals, "_get_db", no_database)
    with _client(app) as client:
        response = client.get(f"/api/projects/1/signals/codebooks?elaborate={query}")
        assert response.status_code == 409
        assert response.json()["reason"] == "report_read_only"


def test_retained_sessions_never_resolves_original_recording_folder(source, tmp_path, monkeypatch):
    from pathlib import Path

    from bristlenose.server.read_surface import create_read_app

    project, out, base, _ = source
    workspace = stage_workspace(out / ".bristlenose", tmp_path / "owned", protected_root=project,
                                 expected_study_id=base.study_id)
    original = Path.resolve

    def forbidden(path, *args, **kwargs):
        if path == project or path.is_relative_to(project):
            pytest.fail("retained read probed original study")
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, "resolve", forbidden)
    with _client(create_read_app(workspace)) as client:
        response = client.get("/api/projects/1/sessions")
        assert response.status_code == 200
        assert response.json()["sessions"][0]["source_files"]
        assert response.json()["source_folder_uri"] == ""


def test_retained_codebook_preserves_current_default_and_legacy_named_group(source, tmp_path):
    from bristlenose.server.models import CodebookGroup, ProjectCodebookGroup
    from bristlenose.server.read_surface import create_read_app
    from bristlenose.study_workspace_owner import own_workspace, publish_workspace

    project, out, base, server = source
    workspace = stage_workspace(out / ".bristlenose", tmp_path / "working", protected_root=project,
                                 expected_study_id=base.study_id)
    with own_workspace(workspace) as boundary:
        app = server.create_app(project_dir=workspace.root, producer_boundary=boundary, workspace=workspace)
        with _client(app) as client:
            with boundary.operation(), app.state.db_factory() as db:
                # Both names may exist; the current default must win regardless
                # of row/scan order, while the legacy-named user group stays visible.
                for existing in db.query(CodebookGroup).filter(
                    CodebookGroup.name.in_(["Ungrouped", "Uncategorised"]),
                ).all():
                    existing.name = "Bootstrap group"
                db.flush()
                legacy = CodebookGroup(name="Ungrouped")
                current = CodebookGroup(name="Uncategorised")
                db.add_all([legacy, current])
                db.flush()
                db.add_all([ProjectCodebookGroup(project_id=1, codebook_group_id=legacy.id, sort_order=0),
                            ProjectCodebookGroup(project_id=1, codebook_group_id=current.id, sort_order=1)])
                db.commit()
            expected = client.get("/api/projects/1/codebook").json()
        publish_workspace(workspace, boundary, out / ".bristlenose", machine_id="synthetic",
                           completed_at="2026-10-27T10:00:00Z")
    receiver = stage_workspace(out / ".bristlenose", tmp_path / "reader", protected_root=project,
                                expected_study_id=base.study_id)
    with _client(create_read_app(receiver)) as client:
        response = client.get("/api/projects/1/codebook")
        assert response.status_code == 200
        assert response.json() == expected


def test_quiet_source_fence_can_preserve_saved_local_changes_in_read_view(source, tmp_path):
    from bristlenose.server.read_surface import create_read_app
    from bristlenose.study_workspace_owner import own_workspace
    from bristlenose.study_workspace_read import capture_fenced_report
    from bristlenose.study_workspace_source import observe_workspace

    project, out, base, server = source
    publication = out / ".bristlenose"
    workspace = stage_workspace(publication, tmp_path / "owned", protected_root=project,
                                 expected_study_id=base.study_id)
    initial = _tree(workspace.directory / "read-cache")
    with pytest.raises(cp.CheckpointError, match="workspace_source_changed"):
        with own_workspace(workspace) as boundary:
            with pytest.raises(cp.CheckpointError, match="producer_read_fence_unproven"):
                capture_fenced_report(workspace, boundary)
            app = server.create_app(project_dir=workspace.root, producer_boundary=boundary, workspace=workspace)
            with _client(app) as client:
                assert client.patch("/api/projects/1/edits", json={"q-p1-0": "my saved local work"}).status_code == 200
            incoming = base.model_copy(update={"checkpoint_id": str(uuid4()),
                                               "previous_checkpoint_id": base.checkpoint_id})
            cp._replace_record(publication / cp.RECORD_NAME, incoming)
            source_before = _tree(project)
            with pytest.raises(cp.CheckpointError, match="workspace_source_changed"):
                observe_workspace(workspace, boundary, publication)
            snapshot = capture_fenced_report(workspace, boundary)
            assert capture_fenced_report(workspace, boundary) == snapshot
            assert _tree(project) == source_before
            assert cp.read_record(publication / cp.RECORD_NAME) == incoming
            with _client(create_read_app(workspace, snapshot)) as client:
                assert client.get("/api/projects/1/edits").json()["q-p1-0"] == "my saved local work"
                response = client.get("/api/projects/1/quotes")
                assert "my saved local work" in response.text
                assert response.headers["x-bristlenose-read-checkpoint"] == snapshot.record.checkpoint_id
                assert client.patch("/api/projects/1/edits", json={"q-p1-0": "forbidden"}).status_code == 409
    project.rename(tmp_path / "source-gone")
    before = _tree(snapshot.root)
    with _client(create_read_app(workspace, snapshot)) as client:
        assert client.get("/api/projects/1/edits").json()["q-p1-0"] == "my saved local work"
    assert _tree(snapshot.root) == before
    assert _tree(workspace.directory / "read-cache") == initial
    with pytest.raises(cp.CheckpointError, match="producer_retired"):
        capture_fenced_report(workspace, boundary)


@pytest.mark.parametrize("state", ["busy", "failed", "unfinished"])
def test_uncertain_local_work_uses_old_fallback_not_a_new_read_capture(source, tmp_path, state):
    from bristlenose.manifest import StageStatus, load_manifest, write_manifest
    from bristlenose.server.read_surface import create_read_app
    from bristlenose.study_workspace_owner import own_workspace
    from bristlenose.study_workspace_read import capture_fenced_report
    from bristlenose.study_workspace_source import observe_workspace

    project, out, base, _ = source
    publication = out / ".bristlenose"
    workspace = stage_workspace(publication, tmp_path / "owned", protected_root=project,
                                 expected_study_id=base.study_id)
    with pytest.raises(cp.CheckpointError, match="workspace_source_changed"):
        with own_workspace(workspace) as boundary:
            if state == "busy":
                job = boundary._register_job(boundary.admit())
            elif state == "failed":
                with boundary.operation(), boundary.write():
                    boundary.taint()
            else:
                manifest = load_manifest(workspace.root)
                assert manifest is not None
                manifest.stages["render"].status = StageStatus.RUNNING
                with boundary.operation():
                    write_manifest(manifest, workspace.root)
            incoming = base.model_copy(update={"checkpoint_id": str(uuid4()),
                                               "previous_checkpoint_id": base.checkpoint_id})
            cp._replace_record(publication / cp.RECORD_NAME, incoming)
            with pytest.raises(cp.CheckpointError, match="workspace_source_changed"):
                observe_workspace(workspace, boundary, publication)
            reason = "report_not_finished" if state == "unfinished" else "producer_read_fence_unproven"
            with pytest.raises(cp.CheckpointError, match=reason):
                capture_fenced_report(workspace, boundary)
            if state == "busy":
                boundary._finish_job(job, False)
                with pytest.raises(cp.CheckpointError, match="producer_read_fence_unproven"):
                    capture_fenced_report(workspace, boundary)
            with _client(create_read_app(workspace)) as client:
                assert "A: original quote" in client.get("/api/projects/1/quotes").text
            assert not (workspace.directory / "read-views").exists()


@pytest.mark.parametrize("fault", ["capture_changed", "marker_failed"])
def test_local_read_capture_fault_preserves_working_and_initial_fallback(source, tmp_path, monkeypatch, fault):
    from bristlenose.server.read_surface import create_read_app
    from bristlenose.study_workspace_owner import own_workspace
    from bristlenose.study_workspace_read import capture_fenced_report
    from bristlenose.study_workspace_source import observe_workspace

    project, out, base, server = source
    publication = out / ".bristlenose"
    workspace = stage_workspace(publication, tmp_path / "owned", protected_root=project,
                                 expected_study_id=base.study_id)
    initial = _tree(workspace.directory / "read-cache")
    with pytest.raises(cp.CheckpointError, match="workspace_source_changed"):
        with own_workspace(workspace) as boundary:
            app = server.create_app(project_dir=workspace.root, producer_boundary=boundary, workspace=workspace)
            with _client(app) as client:
                assert client.patch("/api/projects/1/edits", json={"q-p1-0": "saved before fault"}).status_code == 200
            incoming = base.model_copy(update={"checkpoint_id": str(uuid4()),
                                               "previous_checkpoint_id": base.checkpoint_id})
            cp._replace_record(publication / cp.RECORD_NAME, incoming)
            with pytest.raises(cp.CheckpointError, match="workspace_source_changed"):
                observe_workspace(workspace, boundary, publication)
            source_before = _tree(project)
            database = workspace.root / ".bristlenose/bristlenose.db"
            db_before = cp._database_bytes(database, cp.READ_TIMEOUT)
            working_before = _tree(workspace.root)
            changed_paths = []
            if fault == "capture_changed":
                original_publish = cp.publish

                def changed(*args, **kwargs):
                    original_validate = kwargs["validate_capture"]

                    def validate(record):
                        entry = next(item for item in record.files if item.kind != "database")
                        changed_paths.append(entry.path)
                        (workspace.root / entry.path).write_text("changed during capture")
                        original_validate(record)

                    kwargs["validate_capture"] = validate
                    return original_publish(*args, **kwargs)

                monkeypatch.setattr(cp, "publish", changed)
                reason = "source_changed_during_capture"
            else:
                original_replace = cp._replace_record

                def fail_marker(path, record):
                    if path.parent.parent.name == "read-views":
                        raise OSError("synthetic final marker failure")
                    return original_replace(path, record)

                monkeypatch.setattr(cp, "_replace_record", fail_marker)
                reason = "synthetic final marker failure"
            with pytest.raises((cp.CheckpointError, OSError), match=reason):
                capture_fenced_report(workspace, boundary)
            working_after = _tree(workspace.root)
            assert {k: v for k, v in working_after.items() if k not in changed_paths and not k.endswith((".db-shm", ".db-wal"))} == {
                k: v for k, v in working_before.items() if k not in changed_paths and not k.endswith((".db-shm", ".db-wal"))
            }
            assert cp._database_bytes(database, cp.READ_TIMEOUT) == db_before
            with closing(sqlite3.connect(database)) as db:
                assert db.execute("SELECT edited_text FROM quote_edits").fetchall() == [("saved before fault",)]
            working_after = _tree(workspace.root)
            # An incomplete attempt must never be silently overwritten/repaired.
            with pytest.raises((cp.CheckpointError, OSError)):
                capture_fenced_report(workspace, boundary)
            assert _tree(workspace.root) == working_after
            assert _tree(project) == source_before
            assert _tree(workspace.directory / "read-cache") == initial
            with _client(create_read_app(workspace)) as client:
                assert "A: original quote" in client.get("/api/projects/1/quotes").text


@pytest.mark.parametrize("change", ["none", "quote", "privacy", "created_at", "file", "schema"])
def test_frozen_local_change_comparison_ignores_only_import_bookkeeping(source, tmp_path, change):
    from bristlenose.study_workspace_changes import compare_local_report
    from bristlenose.study_workspace_owner import own_workspace
    from bristlenose.study_workspace_read import capture_fenced_report
    from bristlenose.study_workspace_source import observe_workspace

    project, out, base, server = source
    publication = out / ".bristlenose"
    workspace = stage_workspace(publication, tmp_path / "owned", protected_root=project,
                                 expected_study_id=base.study_id)
    # First real startup relocates paths and reimports timestamps. A clean restart
    # must not create a new baseline that can erase knowledge of saved edits.
    with own_workspace(workspace) as boundary:
        app = server.create_app(project_dir=workspace.root, producer_boundary=boundary, workspace=workspace)
        with _client(app) as client:
            if change == "quote":
                assert client.patch("/api/projects/1/edits", json={"q-p1-0": "saved local change"}).status_code == 200
        if change in {"privacy", "created_at", "schema"}:
            with boundary.operation(), boundary.write(), closing(sqlite3.connect(
                workspace.root / ".bristlenose/bristlenose.db",
            )) as db:
                if change == "privacy":
                    db.execute("UPDATE projects SET mcp_anonymise=1")
                elif change == "created_at":
                    db.execute("UPDATE projects SET created_at='2026-01-01 00:00:00'")
                else:
                    db.execute("CREATE TABLE future_curation (id INTEGER PRIMARY KEY, text TEXT)")
                db.commit()
        if change == "file":
            with boundary.operation(), boundary.write():
                (workspace.root / "transcripts-raw/s1.txt").write_text("changed transcript")
    workspace = load_workspace(workspace.directory, expected_study_id=base.study_id)
    with pytest.raises(cp.CheckpointError, match="workspace_source_changed"):
        with own_workspace(workspace) as boundary:
            app = server.create_app(project_dir=workspace.root, producer_boundary=boundary, workspace=workspace)
            with _client(app) as client:
                assert client.get("/api/projects/1/info").status_code == 200
            incoming = base.model_copy(update={"checkpoint_id": str(uuid4()),
                                               "previous_checkpoint_id": base.checkpoint_id})
            cp._replace_record(publication / cp.RECORD_NAME, incoming)
            with pytest.raises(cp.CheckpointError, match="workspace_source_changed"):
                observe_workspace(workspace, boundary, publication)
            snapshot = capture_fenced_report(workspace, boundary)
            before = _tree(workspace.directory)
            source_before = _tree(project)
            result = compare_local_report(workspace, snapshot)
            assert result.changed == (change != "none")
            assert result.database_changed == (change in {"quote", "privacy", "created_at", "file", "schema"})
            if change == "file":
                assert "transcripts-raw/s1.txt" in result.changed_files
            assert _tree(workspace.directory) == before
            assert _tree(project) == source_before


@pytest.mark.parametrize("change", ["update", "delete", "insert", "file_delete", "file_insert"])
def test_local_comparison_includes_unfamiliar_saved_rows_and_complete_files(source, tmp_path, change):
    from bristlenose.study_workspace_changes import compare_local_report
    from bristlenose.study_workspace_owner import own_workspace
    from bristlenose.study_workspace_read import capture_fenced_report
    from bristlenose.study_workspace_source import observe_workspace

    project, out, original, server = source
    with closing(sqlite3.connect(out / ".bristlenose/bristlenose.db")) as db:
        db.execute("CREATE TABLE future_curation (id INTEGER PRIMARY KEY, value BLOB)")
        db.execute("INSERT INTO future_curation VALUES (1, ?)", (b"saved initial data",))
        db.commit()
    producer = ProducerBoundary(out, tmp_path / "future-producer.db", original.study_id)
    base, _, _ = publish_report(producer, out / ".bristlenose", machine_id="synthetic",
                                completed_at="2026-10-27T11:00:00Z",
                                previous_checkpoint_id=original.checkpoint_id, expected_predecessor=original)
    publication = out / ".bristlenose"
    workspace = stage_workspace(publication, tmp_path / "owned", protected_root=project,
                                 expected_study_id=base.study_id)
    with pytest.raises(cp.CheckpointError, match="workspace_source_changed"):
        with own_workspace(workspace) as boundary:
            app = server.create_app(project_dir=workspace.root, producer_boundary=boundary, workspace=workspace)
            with _client(app) as client:
                assert client.get("/api/projects/1/info").status_code == 200
            with boundary.operation(), boundary.write():
                if change.startswith("file_"):
                    if change == "file_delete":
                        (workspace.root / "transcripts-raw/s1.txt").unlink()
                    else:
                        (workspace.root / "transcripts-raw/new.txt").write_text("new data")
                else:
                    with closing(sqlite3.connect(workspace.root / ".bristlenose/bristlenose.db")) as db:
                        if change == "update":
                            db.execute("UPDATE future_curation SET value=?", (b"edited data",))
                        elif change == "delete":
                            db.execute("DELETE FROM future_curation")
                        else:
                            db.execute("INSERT INTO future_curation VALUES (2, ?)", (b"extra data",))
                        db.commit()
            incoming = base.model_copy(update={"checkpoint_id": str(uuid4()),
                                               "previous_checkpoint_id": base.checkpoint_id})
            cp._replace_record(publication / cp.RECORD_NAME, incoming)
            with pytest.raises(cp.CheckpointError, match="workspace_source_changed"):
                observe_workspace(workspace, boundary, publication)
            snapshot = capture_fenced_report(workspace, boundary)
            result = compare_local_report(workspace, snapshot)
            assert result.changed
            assert result.database_changed == (not change.startswith("file_"))
            assert bool(result.changed_files) == change.startswith("file_")


def test_previous_report_document_cannot_write_after_clean_workspace_restart(source, tmp_path):
    from bristlenose.study_workspace_owner import own_workspace

    project, out, base, server = source
    workspace = stage_workspace(out / ".bristlenose", tmp_path / "owned", protected_root=project,
                                 expected_study_id=base.study_id)
    with own_workspace(workspace) as boundary:
        app = server.create_app(project_dir=workspace.root, producer_boundary=boundary, workspace=workspace)
        old_generation = app.state.request_generation
        with _client(app) as client:
            html = client.get("/report/").text
            assert f'window.__BRISTLENOSE_REPORT_GENERATION__ = "{old_generation}"' in html
            assert client.patch("/api/projects/1/edits", json={"q-p1-0": "saved first lifetime"}).status_code == 200
    workspace = load_workspace(workspace.directory, expected_study_id=base.study_id)
    with own_workspace(workspace) as boundary:
        app = server.create_app(project_dir=workspace.root, producer_boundary=boundary, workspace=workspace)
        assert app.state.request_generation != old_generation
        with _client(app) as client:
            old_headers = {"X-Bristlenose-Report-Generation": old_generation}
            late = client.patch("/api/projects/1/edits", json={"q-p1-0": "late old-window save"}, headers=old_headers)
            assert late.status_code == 409
            assert late.json()["reason"] == "report_generation_changed"
            assert client.get("/api/projects/1/edits", headers=old_headers).status_code == 409
            assert client.get("/api/projects/1/edits").json()["q-p1-0"] == "saved first lifetime"
            assert client.patch("/api/projects/1/edits", json={"q-p1-0": "fresh window save"}).status_code == 200
            # Valid authentication alone cannot accidentally acquire the new
            # context; duplicate generation headers are ambiguous and refuse.
            client.headers.pop("X-Bristlenose-Report-Generation")
            assert client.get("/api/projects/1/edits").status_code == 409
            assert client.get("/api/health").status_code == 200
            current_generation = app.state.request_generation
            download = "/api/projects/1/export/quotes.csv"
            assert client.get(download + "?bn_generation=" + current_generation).status_code == 200
            assert client.get(download + "?bn_generation=" + old_generation).status_code == 409
            assert client.get(download + "?bn_generation=" + current_generation + "&bn_generation=" + current_generation).status_code == 409
            assert client.get(download + "?bn_generation=" + current_generation, headers=old_headers).status_code == 409
            duplicate = [("X-Bristlenose-Report-Generation", app.state.request_generation)] * 2
            assert client.get("/api/projects/1/edits", headers=duplicate).status_code == 409
            assert client.get("/api/projects/1/edits", headers={
                "X-Bristlenose-Report-Generation": app.state.request_generation,
            }).json()["q-p1-0"] == "fresh window save"


def test_workspace_draft_revisions_survive_restart_without_touching_report(source, tmp_path):
    from bristlenose.study_workspace_drafts import RecoveryDraft, WorkspaceDrafts

    project, out, base, _ = source
    workspace = stage_workspace(out / ".bristlenose", tmp_path / "owned", protected_root=project,
                                 expected_study_id=base.study_id)
    source_before, report_before = _tree(project), _tree(workspace.root)
    draft = RecoveryDraft(document_id=str(uuid4()), generation=str(uuid4()), field="q-p1-0:text",
                          revision=str(uuid4()), original="A: original quote", text="unsaved ⌘ words\n")
    journal = WorkspaceDrafts(workspace)
    assert journal.read() == ()
    journal.put(draft, expected_revision=None)
    journal.put(draft, expected_revision=None)  # Exact uncertain-result retry.
    newer = draft.model_copy(update={"revision": str(uuid4()), "text": "newer typing"})
    journal.put(newer, expected_revision=draft.revision)
    assert not journal.acknowledge(draft.document_id, draft.field, revision=draft.revision)
    with pytest.raises(cp.CheckpointError, match="workspace_draft_revision_changed"):
        journal.put(draft, expected_revision=draft.revision)
    reloaded = WorkspaceDrafts(load_workspace(workspace.directory, expected_study_id=base.study_id))
    assert reloaded.read() == (newer,)
    # Separate interpreter, not just a new Python object; stdout contains only
    # synthetic revision metadata, never a production participant-text log.
    import subprocess
    import sys

    code = """
import pathlib,sys
from bristlenose.study_workspace import load_workspace
from bristlenose.study_workspace_drafts import WorkspaceDrafts
workspace=load_workspace(pathlib.Path(sys.argv[1]),expected_study_id=sys.argv[2])
assert WorkspaceDrafts(workspace).read()[0].revision == sys.argv[3]
"""
    subprocess.run([sys.executable, "-c", code, str(workspace.directory), base.study_id, newer.revision], check=True)
    assert reloaded.acknowledge(newer.document_id, newer.field, revision=newer.revision)
    assert reloaded.read() == ()
    assert b"newer typing" not in (workspace.directory / "workspace-drafts.json").read_bytes()
    # Clearing is durable: a delayed initial request cannot resurrect text.
    with pytest.raises(cp.CheckpointError, match="workspace_draft_revision_changed"):
        reloaded.put(draft, expected_revision=None)
    with pytest.raises(cp.CheckpointError, match="workspace_draft_revision_cleared"):
        reloaded.put(newer, expected_revision=draft.revision)
    next_edit = newer.model_copy(update={"revision": str(uuid4()), "original": "newer typing", "text": "next edit"})
    reloaded.put(next_edit, expected_revision=newer.revision)
    assert not reloaded.acknowledge(newer.document_id, newer.field, revision=newer.revision)
    assert reloaded.read() == (next_edit,)
    assert _tree(project) == source_before
    assert _tree(workspace.root) == report_before


@pytest.mark.parametrize("fault", ["replace", "corrupt", "hardlink", "symlink", "full", "busy", "byte_limit", "missing"])
def test_workspace_drafts_refuse_faults_without_erasing_existing_work(source, tmp_path, monkeypatch, fault):
    import os

    from bristlenose import study_workspace_drafts as drafts

    project, out, base, _ = source
    workspace = stage_workspace(out / ".bristlenose", tmp_path / "owned", protected_root=project,
                                 expected_study_id=base.study_id)
    journal = drafts.WorkspaceDrafts(workspace)
    original = drafts.RecoveryDraft(document_id=str(uuid4()), generation=str(uuid4()), field="quote",
                                    revision=str(uuid4()), original="before", text="saved recovery text")
    journal.put(original, expected_revision=None)
    path = workspace.directory / "workspace-drafts.json"
    initial = path.read_bytes()
    if fault == "replace":
        def fail(*args, **kwargs):
            raise OSError("synthetic draft storage failure")
        monkeypatch.setattr(cp, "_replace_metadata", fail)
    elif fault == "corrupt":
        path.write_bytes(b'{"schema":1,"schema":1}')
    elif fault in {"hardlink", "symlink"}:
        path.unlink()
        external = tmp_path / "external-draft.json"
        external.write_bytes(initial)
        if fault == "hardlink":
            os.link(external, path)
        else:
            path.symlink_to(external)
    elif fault == "full":
        monkeypatch.setattr(drafts, "MAX_DRAFTS", 1)
    if fault == "byte_limit":
        monkeypatch.setattr(drafts, "MAX_DRAFT_BYTES", len(initial) + 10)
    replacement = original.model_copy(update={"field": "another", "revision": str(uuid4())})
    before_attempt = path.read_bytes()
    if fault == "missing":
        path.unlink()
        with pytest.raises(cp.CheckpointError, match="workspace_drafts_missing"):
            journal.read()
        with pytest.raises(cp.CheckpointError, match="workspace_drafts_missing"):
            journal.put(replacement, expected_revision=None)
        assert not path.exists()
        return
    if fault == "busy":
        with journal._locked(), pytest.raises(cp.CheckpointError, match="workspace_drafts_busy"):
            drafts.WorkspaceDrafts(workspace).put(replacement, expected_revision=None)
    else:
        with pytest.raises((cp.CheckpointError, OSError)):
            journal.put(replacement, expected_revision=None)
    assert path.read_bytes() == before_attempt
    if fault in {"hardlink", "symlink"}:
        assert external.read_bytes() == initial



def test_workspace_draft_uncertain_replace_can_retry_without_erasing_new_text(source, tmp_path, monkeypatch):
    from bristlenose.study_workspace_drafts import RecoveryDraft, WorkspaceDrafts

    project, out, base, _ = source
    workspace = stage_workspace(out / ".bristlenose", tmp_path / "owned", protected_root=project,
                                 expected_study_id=base.study_id)
    journal = WorkspaceDrafts(workspace)
    original = RecoveryDraft(document_id=str(uuid4()), generation=str(uuid4()), field="quote",
                              revision=str(uuid4()), original="before", text="first typing")
    journal.put(original, expected_revision=None)
    replacement = original.model_copy(update={"revision": str(uuid4()), "text": "latest typing"})
    replace = cp._replace_metadata

    def uncertain(*args, **kwargs):
        replace(*args, **kwargs)
        raise OSError("synthetic error after successful replacement")

    monkeypatch.setattr(cp, "_replace_metadata", uncertain)
    with pytest.raises(OSError, match="after successful replacement"):
        journal.put(replacement, expected_revision=original.revision)
    assert WorkspaceDrafts(workspace).read() == (replacement,)
    journal.put(replacement, expected_revision=original.revision)
    assert journal.read() == (replacement,)



@pytest.mark.parametrize("fail_on", [1, 2, 3])
def test_first_workspace_draft_storage_failure_can_retry_buffered_text(source, tmp_path, monkeypatch, fail_on):
    from bristlenose.study_workspace_drafts import RecoveryDraft, WorkspaceDrafts

    project, out, base, _ = source
    workspace = stage_workspace(out / ".bristlenose", tmp_path / "owned", protected_root=project,
                                 expected_study_id=base.study_id)
    journal = WorkspaceDrafts(workspace)
    draft = RecoveryDraft(document_id=str(uuid4()), generation=str(uuid4()), field="quote",
                          revision=str(uuid4()), original="before", text="buffered first edit")
    replace = cp._replace_metadata
    calls = 0

    def failing(*args, **kwargs):
        nonlocal calls
        calls += 1
        if calls == fail_on:
            raise OSError("synthetic first storage failure")
        replace(*args, **kwargs)

    monkeypatch.setattr(cp, "_replace_metadata", failing)
    with pytest.raises(OSError, match="first storage failure"):
        journal.put(draft, expected_revision=None)
    assert journal.read() == ()
    monkeypatch.setattr(cp, "_replace_metadata", replace)
    WorkspaceDrafts(workspace).put(draft, expected_revision=None)
    assert journal.read() == (draft,)


def test_private_draft_api_remains_available_when_report_writes_are_fenced(source, tmp_path):
    from bristlenose.study_workspace_drafts import RecoveryDraft
    from bristlenose.study_workspace_owner import own_workspace
    from bristlenose.study_workspace_source import observe_workspace

    project, out, base, server = source
    publication = out / ".bristlenose"
    workspace = stage_workspace(publication, tmp_path / "owned", protected_root=project,
                                 expected_study_id=base.study_id)
    with pytest.raises(cp.CheckpointError, match="workspace_source_changed"):
        with own_workspace(workspace) as boundary:
            app = server.create_app(project_dir=workspace.root, producer_boundary=boundary, workspace=workspace)
            draft = RecoveryDraft(document_id=str(uuid4()), generation=boundary.actor, field="q-p1-0:text",
                                  revision=str(uuid4()), original="A: original quote", text="unsent words")
            with _client(app) as client:
                assert client.put("/api/workspace/drafts", json={"draft": draft.model_dump()}).status_code == 200
                incoming = base.model_copy(update={"checkpoint_id": str(uuid4()),
                                                   "previous_checkpoint_id": base.checkpoint_id})
                cp._replace_record(publication / cp.RECORD_NAME, incoming)
                with pytest.raises(cp.CheckpointError, match="workspace_source_changed"):
                    observe_workspace(workspace, boundary, publication)
                source_before = _tree(project)
                # Existing HTTP diagnostics append only to the private working
                # operational log; report data itself must remain unchanged.
                report_before = {k: v for k, v in _tree(workspace.root).items()
                                 if k != ".bristlenose/bristlenose.log"}
                assert client.patch("/api/projects/1/edits", json={"q-p1-0": "forbidden"}).status_code == 409
                newer = draft.model_copy(update={"revision": str(uuid4()), "text": "later unsent typing"})
                body = {"draft": newer.model_dump(), "expected_revision": draft.revision}
                assert client.put("/api/workspace/drafts", json=body).status_code == 200
                assert client.get("/api/workspace/drafts").json()["drafts"] == [newer.model_dump()]
                old_ack = {"document_id": draft.document_id, "field": draft.field, "revision": draft.revision}
                assert client.request("DELETE", "/api/workspace/drafts", json=old_ack).json() == {"removed": False}
                assert client.post("/api/workspace/drafts", json=body).status_code == 409
                assert _tree(project) == source_before
                assert {k: v for k, v in _tree(workspace.root).items()
                        if k != ".bristlenose/bristlenose.log"} == report_before
                # Recovery is still the authenticated current document surface.
                assert client.get("/api/workspace/drafts", headers={"Host": "evil.example"}).status_code == 400
                client.cookies.clear()
                assert client.get("/api/workspace/drafts", headers={"Authorization": "Bearer wrong"}).status_code == 401
                assert client.get("/api/workspace/drafts", headers={
                    "X-Bristlenose-Report-Generation": str(uuid4()),
                }).status_code == 409


def test_private_draft_api_bounds_payload_and_refuses_body_generation_and_corruption(source, tmp_path):
    from bristlenose.study_workspace_drafts import RecoveryDraft
    from bristlenose.study_workspace_owner import own_workspace

    project, out, base, server = source
    workspace = stage_workspace(out / ".bristlenose", tmp_path / "owned", protected_root=project,
                                 expected_study_id=base.study_id)
    with own_workspace(workspace) as boundary:
        app = server.create_app(project_dir=workspace.root, producer_boundary=boundary, workspace=workspace)
        draft = RecoveryDraft(document_id=str(uuid4()), generation=boundary.actor, field="quote",
                              revision=str(uuid4()), original="before", text="unsent private text")
        with _client(app) as client:
            wrong = draft.model_copy(update={"generation": str(uuid4())})
            assert client.put("/api/workspace/drafts", json={"draft": wrong.model_dump()}).status_code == 409
            assert client.put("/api/workspace/drafts", content=b"x" * (cp.MAX_RECORD_BYTES + 1)).status_code == 409
            assert client.put("/api/workspace/drafts", content=b'{"draft":null,"draft":null}').status_code == 409
            assert client.put("/api/workspace/drafts", json={"draft": draft.model_dump()}).status_code == 200
            invalid = {"draft": draft.model_dump(), "expected_revision": "not-a-uuid"}
            assert client.put("/api/workspace/drafts", json=invalid).status_code == 409
            for field in ("document_id", "revision"):
                ack = {"document_id": draft.document_id, "field": draft.field, "revision": draft.revision}
                ack[field] = "not-a-uuid"
                assert client.request("DELETE", "/api/workspace/drafts", json=ack).status_code == 409
            journal = workspace.directory / "workspace-drafts.json"
            journal.write_bytes(b"corrupt recovery data")
            response = client.get("/api/workspace/drafts")
            assert response.status_code == 409
            assert "unsent private text" not in response.text
            assert journal.read_bytes() == b"corrupt recovery data"



def test_retired_workspace_app_cannot_change_private_draft_evidence(source, tmp_path):
    from bristlenose.study_workspace_drafts import RecoveryDraft
    from bristlenose.study_workspace_owner import own_workspace

    project, out, base, server = source
    workspace = stage_workspace(out / ".bristlenose", tmp_path / "owned", protected_root=project,
                                 expected_study_id=base.study_id)
    with own_workspace(workspace) as boundary:
        app = server.create_app(project_dir=workspace.root, producer_boundary=boundary, workspace=workspace)
        draft = RecoveryDraft(document_id=str(uuid4()), generation=boundary.actor, field="quote",
                              revision=str(uuid4()), original="before", text="recoverable typing")
        with _client(app) as client:
            assert client.put("/api/workspace/drafts", json={"draft": draft.model_dump()}).status_code == 200
    journal = workspace.directory / "workspace-drafts.json"
    before = journal.read_bytes()
    # Deliberately retain the old ASGI app without starting another lifespan:
    # this models a callback that survived teardown, not a new writable open.
    old_client = _client(app)
    try:
        response = old_client.request("DELETE", "/api/workspace/drafts", json={
            "document_id": draft.document_id, "field": draft.field, "revision": draft.revision,
        })
        assert response.status_code == 409
        assert response.json()["reason"] == "producer_retired"
        assert old_client.put("/api/workspace/drafts", json={"draft": draft.model_dump()}).status_code == 409
    finally:
        old_client.close()
    assert journal.read_bytes() == before



def test_draft_body_delayed_past_owner_retirement_cannot_store(source, tmp_path):
    import threading
    from concurrent.futures import ThreadPoolExecutor

    from bristlenose.study_workspace_drafts import RecoveryDraft
    from bristlenose.study_workspace_owner import own_workspace

    project, out, base, server = source
    workspace = stage_workspace(out / ".bristlenose", tmp_path / "owned", protected_root=project,
                                 expected_study_id=base.study_id)
    entered, release = threading.Event(), threading.Event()
    owner = own_workspace(workspace)
    boundary = owner.__enter__()
    app = server.create_app(project_dir=workspace.root, producer_boundary=boundary, workspace=workspace)
    client = _client(app)
    draft = RecoveryDraft(document_id=str(uuid4()), generation=boundary.actor, field="quote",
                          revision=str(uuid4()), original="before", text="delayed typing")
    encoded = json.dumps({"draft": draft.model_dump()}).encode()

    def body():
        entered.set()
        assert release.wait(timeout=10)
        yield encoded

    executor = ThreadPoolExecutor(max_workers=1)
    try:
        pending = executor.submit(client.put, "/api/workspace/drafts", content=body())
        assert entered.wait(timeout=10)
        owner.__exit__(None, None, None)
        release.set()
        response = pending.result(timeout=10)
        assert response.status_code == 409
        assert response.json()["reason"] == "producer_retired"
        assert not (workspace.directory / "workspace-drafts.json").exists()
    finally:
        release.set()
        executor.shutdown(wait=True)
        client.close()
        if not boundary._retired:
            owner.__exit__(None, None, None)


def test_workspace_access_reports_actual_fence_and_unicode_machine_without_draft_text(source, tmp_path):
    from bristlenose.study_workspace_drafts import RecoveryDraft
    from bristlenose.study_workspace_owner import own_workspace
    from bristlenose.study_workspace_source import observe_workspace

    project, out, base, server = source
    publication = out / ".bristlenose"
    workspace = stage_workspace(publication, tmp_path / "owned", protected_root=project,
                                 expected_study_id=base.study_id)
    with pytest.raises(cp.CheckpointError, match="workspace_source_changed"):
        with own_workspace(workspace) as boundary:
            app = server.create_app(project_dir=workspace.root, producer_boundary=boundary, workspace=workspace)
            with _client(app) as client:
                initial = client.get("/api/workspace/access")
                assert initial.status_code == 200
                assert initial.json()["write_state"] == "writable"
                assert initial.json()["recovery_pending"] == "no"
                assert initial.json()["immutable_displayed_checkpoint"] is None
                assert initial.json()["reentry_supported"] is False
                draft = RecoveryDraft(document_id=str(uuid4()), generation=boundary.actor, field="quote",
                                      revision=str(uuid4()), original="before", text="private unsent participant words")
                assert client.put("/api/workspace/drafts", json={"draft": draft.model_dump()}).status_code == 200
                assert client.get("/api/workspace/access").json()["recovery_pending"] == "yes"
                incoming = base.model_copy(update={"checkpoint_id": str(uuid4()),
                    "previous_checkpoint_id": base.checkpoint_id, "machine_name": "Cassio’s Mac Studio"})
                cp._replace_record(publication / cp.RECORD_NAME, incoming)
                with pytest.raises(cp.CheckpointError, match="workspace_source_changed"):
                    observe_workspace(workspace, boundary, publication)
                facts = client.get("/api/workspace/access")
                assert facts.status_code == 200
                body = facts.json()
                assert body["write_state"] == "fenced"
                assert not body["report_requests_admitted"]
                assert body["announced_machine_name"] == "Cassio’s Mac Studio"
                assert body["announced_checkpoint"] == incoming.checkpoint_id
                assert body["confirmed_source_checkpoint"] == base.checkpoint_id
                assert "private unsent participant words" not in facts.text
                assert client.patch("/api/projects/1/edits", json={"q-p1-0": "refused"}).status_code == 409
                assert client.post("/api/workspace/access").status_code == 409


@pytest.mark.parametrize("fault", ["recovery_corrupt", "provenance_corrupt", "publication_pending", "reason_collision", "origin_corrupt"])
def test_workspace_access_unknown_never_certifies_empty_or_false_lock(source, tmp_path, fault):
    from bristlenose import study_workspace_owner as owner

    project, out, base, server = source
    workspace = stage_workspace(out / ".bristlenose", tmp_path / "owned", protected_root=project,
                                 expected_study_id=base.study_id)
    manager = owner.own_workspace(workspace)
    boundary = manager.__enter__()
    try:
        app = server.create_app(project_dir=workspace.root, producer_boundary=boundary, workspace=workspace)
        with _client(app) as client:
            if fault == "recovery_corrupt":
                (workspace.directory / "workspace-drafts.json").write_bytes(b"corrupt private text")
            elif fault == "origin_corrupt":
                (workspace.directory / "workspace-origin.json").write_bytes(b"corrupt origin")
            elif fault == "provenance_corrupt":
                (workspace.directory / owner.LIFETIME_RECORD).write_bytes(b"corrupt lifetime")
            else:
                lifetime = owner._read_lifetime(workspace)
                updates = {"source_block": "producer_unavailable"} if fault == "reason_collision" else {"publication_pending": True}
                owner._store(workspace, lifetime.model_copy(update=updates))
            response = client.get("/api/workspace/access")
            assert response.status_code == 200
            body = response.json()
            assert not body["reentry_supported"]
            assert body["immutable_displayed_checkpoint"] is None
            if fault == "recovery_corrupt":
                assert body["recovery_pending"] == "unknown"
                assert "corrupt private text" not in response.text
            else:
                assert body["write_state"] == "fenced"
                assert boundary._source_blocked
                assert client.patch("/api/projects/1/edits", json={"q-p1-0": "refused"}).status_code == 409
    finally:
        if fault == "recovery_corrupt":
            manager.__exit__(None, None, None)
        else:
            with pytest.raises(cp.CheckpointError, match="workspace_source_changed"):
                manager.__exit__(None, None, None)



def test_workspace_access_does_not_turn_healthy_publication_seal_into_permanent_lock(source, tmp_path):
    from bristlenose.study_workspace_owner import own_workspace, publish_workspace

    project, out, base, server = source
    workspace = stage_workspace(out / ".bristlenose", tmp_path / "owned", protected_root=project,
                                 expected_study_id=base.study_id)
    with own_workspace(workspace) as boundary:
        app = server.create_app(project_dir=workspace.root, producer_boundary=boundary, workspace=workspace)
        with _client(app) as client:
            record, seal, _ = publish_workspace(workspace, boundary, out / ".bristlenose", machine_id="synthetic",
                                                completed_at="2026-10-28T01:00:00Z")
            facts = client.get("/api/workspace/access").json()
            assert facts["write_state"] == "checking"
            assert facts["confirmed_source_checkpoint"] == record.checkpoint_id
            assert not boundary._source_blocked
            boundary.reopen(seal)
            assert client.get("/api/workspace/access").json()["write_state"] == "writable"



def test_no_edit_import_preserves_pipeline_membership_ids_and_timestamps(source):
    project, out, _, server = source
    intermediate = out / ".bristlenose/intermediate"
    quote = json.loads((intermediate / "screen_clusters.json").read_text())[0]["quotes"][0]
    (intermediate / "theme_groups.json").write_text(json.dumps([
        {"theme_label": "Synthetic theme", "description": "", "quotes": [quote]},
    ]))
    first = server.create_app(project_dir=project)
    server._let_go_of_the_project(first.state.db_factory.kw["bind"], out)
    database = out / ".bristlenose/bristlenose.db"
    before = {}
    with closing(sqlite3.connect(database)) as db:
        for table in ("cluster_quotes", "theme_quotes"):
            db.execute(f"UPDATE {table} SET assigned_at='2001-01-01 00:00:00' WHERE assigned_by='pipeline'")
            before[table] = db.execute(f"SELECT * FROM {table} ORDER BY id").fetchall()
            assert before[table]
        db.commit()
    second = server.create_app(project_dir=project)
    server._let_go_of_the_project(second.state.db_factory.kw["bind"], out)
    with closing(sqlite3.connect(database)) as db:
        for table in ("cluster_quotes", "theme_quotes"):
            assert db.execute(f"SELECT * FROM {table} ORDER BY id").fetchall() == before[table]


def test_explicit_fenced_runtime_keeps_saved_core_report_and_recovery_reachable(source, tmp_path, monkeypatch):
    from bristlenose.server.fenced_reads import enable_fenced_reads
    from bristlenose.study_workspace_owner import own_workspace
    from bristlenose.study_workspace_source import observe_workspace

    project, out, base, server = source
    publication = out / ".bristlenose"
    workspace = stage_workspace(publication, tmp_path / "owned", protected_root=project,
                                 expected_study_id=base.study_id)
    with pytest.raises(cp.CheckpointError, match="workspace_source_changed"):
        with own_workspace(workspace) as boundary:
            app = server.create_app(project_dir=workspace.root, producer_boundary=boundary, workspace=workspace)
            runtime = enable_fenced_reads(app, workspace, boundary)
            token, instance = app.state.auth_token, app.state.mcp_instance_id
            with _client(app) as client:
                assert client.patch("/api/projects/1/edits", json={"q-p1-0": "saved private curation"}).status_code == 200
                assert client.get("/api/projects/1/quotes").headers["x-bristlenose-view-epoch"] == "0"
                incoming = base.model_copy(update={"checkpoint_id": str(uuid4()),
                                                   "previous_checkpoint_id": base.checkpoint_id})
                cp._replace_record(publication / cp.RECORD_NAME, incoming)
                with pytest.raises(cp.CheckpointError, match="workspace_source_changed"):
                    observe_workspace(workspace, boundary, publication)
                source_before, report_before = _tree(project), _tree(workspace.root)
                monkeypatch.setenv("_BRISTLENOSE_AUTH_TOKEN", "different-environment-credential")
                assert client.get("/api/health").status_code == 200
                assert runtime.task is None  # Health never prepares/copies.
                assert client.get("/api/health", headers={"Authorization": "Bearer wrong"}).status_code == 200
                assert client.get("/api/projects/1/quotes", headers={"Host": "evil.example"}).status_code == 400
                client.cookies.clear()
                assert client.get("/api/projects/1/quotes", headers={"Authorization": "Bearer wrong"}).status_code == 401
                assert client.get("/api/projects/1/quotes", headers={"X-Bristlenose-Report-Generation": str(uuid4())}).status_code == 409
                generation = client.headers.pop("X-Bristlenose-Report-Generation")
                assert client.get("/api/projects/1/quotes").status_code == 409
                client.headers["X-Bristlenose-Report-Generation"] = generation
                assert client.get("/api/projects/1/export").status_code == 409
                assert client.get("/media/not-a-recording").status_code == 409
                assert runtime.task is None
                assert client.patch("/api/projects/1/edits", json={"q-p1-0": "forbidden"}).status_code == 409
                assert runtime.task is None
                response = client.get("/api/projects/1/quotes")
                assert response.status_code == 200
                assert "saved private curation" in response.text
                assert response.headers["x-bristlenose-view-epoch"] == "1"
                checkpoint = response.headers["x-bristlenose-read-checkpoint"]
                assert runtime.reader.state.auth_token == token
                assert runtime.reader.state.mcp_instance_id == instance
                html = client.get("/report/").text
                assert token in html and "different-environment-credential" not in html
                assert boundary.actor in html
                facts = client.get("/api/workspace/access").json()
                assert facts["write_state"] == "fenced"
                assert facts["immutable_displayed_checkpoint"] is None
                assert facts["retained_reader"] == {"checkpoint": checkpoint, "selection": "local", "notice": None}
                assert facts["retained_reader_status"] == "ready"
                assert client.get("/api/workspace/drafts").status_code == 200
                assert client.get("/api/projects/1/sessions").status_code == 200
                assert client.get("/api/projects/1/transcripts/s1").status_code == 200
                assert _tree(project) == source_before
                assert {k: v for k, v in _tree(workspace.root).items() if k != ".bristlenose/bristlenose.log"} == {
                    k: v for k, v in report_before.items() if k != ".bristlenose/bristlenose.log"
                }
            assert runtime.closed and runtime.teardown_ok
            assert app.state.producer_lifespan_finished


@pytest.mark.parametrize("state", ["busy", "corrupt_cache"])
def test_explicit_fenced_runtime_initial_fallback_and_invalid_cache_refusal(source, tmp_path, state):
    from bristlenose.server.fenced_reads import enable_fenced_reads
    from bristlenose.study_workspace_owner import own_workspace
    from bristlenose.study_workspace_source import observe_workspace

    project, out, base, server = source
    publication = out / ".bristlenose"
    workspace = stage_workspace(publication, tmp_path / "owned", protected_root=project,
                                 expected_study_id=base.study_id)
    with pytest.raises(cp.CheckpointError, match="workspace_source_changed"):
        with own_workspace(workspace) as boundary:
            app = server.create_app(project_dir=workspace.root, producer_boundary=boundary, workspace=workspace)
            runtime = enable_fenced_reads(app, workspace, boundary)
            with _client(app) as client:
                boundary._register_job(boundary.admit())  # Retain unresolved worker evidence.
                if state == "corrupt_cache":
                    (workspace.directory / "read-cache/bristlenose-output/transcripts-raw/s1.txt").write_text("corrupt")
                incoming = base.model_copy(update={"checkpoint_id": str(uuid4()),
                                                   "previous_checkpoint_id": base.checkpoint_id})
                cp._replace_record(publication / cp.RECORD_NAME, incoming)
                with pytest.raises(cp.CheckpointError, match="workspace_source_changed"):
                    observe_workspace(workspace, boundary, publication)
                response = client.get("/api/projects/1/quotes")
                task = runtime.task
                if state == "busy":
                    assert response.status_code == 200
                    assert response.headers["x-bristlenose-read-checkpoint"] == base.checkpoint_id
                    assert client.get("/api/workspace/access").json()["retained_reader"]["selection"] == "initial"
                else:
                    assert response.status_code == 503
                    assert client.get("/api/projects/1/quotes").status_code == 503
                    assert runtime.task is task  # Failed preparation is terminal, not repeated.
                    assert client.get("/api/workspace/access").json()["retained_reader_status"] == "unavailable"
                assert client.patch("/api/projects/1/edits", json={"q-p1-0": "forbidden"}).status_code == 409



def test_explicit_fenced_runtime_concurrent_reads_prepare_once(source, tmp_path, monkeypatch):
    import threading
    from concurrent.futures import ThreadPoolExecutor

    from bristlenose.server import fenced_reads
    from bristlenose.study_workspace_owner import own_workspace
    from bristlenose.study_workspace_source import observe_workspace

    project, out, base, server = source
    publication = out / ".bristlenose"
    workspace = stage_workspace(publication, tmp_path / "owned", protected_root=project,
                                 expected_study_id=base.study_id)
    entered, release = threading.Event(), threading.Event()
    create = fenced_reads.create_read_app
    count = 0

    def paused(*args, **kwargs):
        nonlocal count
        count += 1
        entered.set()
        assert release.wait(timeout=10)
        return create(*args, **kwargs)

    monkeypatch.setattr(fenced_reads, "create_read_app", paused)
    with pytest.raises(cp.CheckpointError, match="workspace_source_changed"):
        with own_workspace(workspace) as boundary:
            app = server.create_app(project_dir=workspace.root, producer_boundary=boundary, workspace=workspace)
            runtime = fenced_reads.enable_fenced_reads(app, workspace, boundary)
            with _client(app) as client, ThreadPoolExecutor(max_workers=4) as pool:
                incoming = base.model_copy(update={"checkpoint_id": str(uuid4()),
                                                   "previous_checkpoint_id": base.checkpoint_id})
                cp._replace_record(publication / cp.RECORD_NAME, incoming)
                with pytest.raises(cp.CheckpointError, match="workspace_source_changed"):
                    observe_workspace(workspace, boundary, publication)
                pending = [pool.submit(client.get, "/api/projects/1/quotes") for _ in range(4)]
                try:
                    assert entered.wait(timeout=10)
                    release.set()
                    replies = [future.result(timeout=15) for future in pending]
                    assert all(reply.status_code == 200 for reply in replies)
                    assert len({reply.headers["x-bristlenose-read-checkpoint"] for reply in replies}) == 1
                    assert count == 1
                finally:
                    release.set()
            assert runtime.teardown_ok


def test_fenced_reader_child_has_no_new_hosted_process_registration(source, tmp_path, monkeypatch, capsys):
    from bristlenose.server.fenced_reads import enable_fenced_reads
    from bristlenose.study_workspace_owner import own_workspace
    from bristlenose.study_workspace_source import observe_workspace

    project, out, base, server = source
    publication = out / ".bristlenose"
    workspace = stage_workspace(publication, tmp_path / "owned", protected_root=project,
                                 expected_study_id=base.study_id)
    with pytest.raises(cp.CheckpointError, match="workspace_source_changed"):
        with own_workspace(workspace) as boundary:
            app = server.create_app(project_dir=workspace.root, producer_boundary=boundary, workspace=workspace)
            enable_fenced_reads(app, workspace, boundary)
            with _client(app) as client:
                monkeypatch.setenv("_BRISTLENOSE_HOSTED_BY_DESKTOP", "1")
                from bristlenose.server import lifecycle

                def unexpected(*args, **kwargs):
                    raise AssertionError("Child must not register process cleanup")

                monkeypatch.setattr(lifecycle, "install_handshake_cleanup", unexpected)
                capsys.readouterr()
                incoming = base.model_copy(update={"checkpoint_id": str(uuid4()),
                                                   "previous_checkpoint_id": base.checkpoint_id})
                cp._replace_record(publication / cp.RECORD_NAME, incoming)
                with pytest.raises(cp.CheckpointError, match="workspace_source_changed"):
                    observe_workspace(workspace, boundary, publication)
                assert client.get("/api/projects/1/quotes").status_code == 200
                assert "[bristlenose] auth-token:" not in capsys.readouterr().out


@pytest.mark.parametrize("failure", ["start", "exit", "during"])
def test_fenced_reader_child_lifecycle_failure_cannot_claim_clean_shutdown(source, tmp_path, monkeypatch, failure):
    from contextlib import asynccontextmanager
    from contextvars import ContextVar

    from bristlenose.server import fenced_reads
    from bristlenose.study_workspace_owner import own_workspace
    from bristlenose.study_workspace_source import observe_workspace

    project, out, base, server = source
    publication = out / ".bristlenose"
    workspace = stage_workspace(publication, tmp_path / "owned", protected_root=project,
                                 expected_study_id=base.study_id)
    create = fenced_reads.create_read_app
    events = []
    child_context = ContextVar("child-lifespan-context", default=None)

    def child(*args, **kwargs):
        app = create(*args, **kwargs)
        original = app.router.lifespan_context

        @asynccontextmanager
        async def broken(application):
            token = child_context.set("owned")
            try:
                async with original(application):
                    try:
                        events.append("entered")
                        if failure == "start":
                            raise RuntimeError("synthetic child start")
                        yield
                        raise RuntimeError("synthetic child exit")
                    finally:
                        events.append("exited")
            finally:
                child_context.reset(token)

        app.router.lifespan_context = broken
        return app

    monkeypatch.setattr(fenced_reads, "create_read_app", child)
    reason = "synthetic child exit" if failure != "start" else "workspace_source_changed"
    with pytest.raises(BaseException) as captured:
        with own_workspace(workspace) as boundary:
            app = server.create_app(project_dir=workspace.root, producer_boundary=boundary, workspace=workspace)
            runtime = fenced_reads.enable_fenced_reads(app, workspace, boundary)
            with _client(app) as client:
                incoming = base.model_copy(update={"checkpoint_id": str(uuid4()),
                                                   "previous_checkpoint_id": base.checkpoint_id})
                cp._replace_record(publication / cp.RECORD_NAME, incoming)
                with pytest.raises(cp.CheckpointError, match="workspace_source_changed"):
                    observe_workspace(workspace, boundary, publication)
                response = client.get("/api/projects/1/quotes")
                assert response.status_code == (503 if failure == "start" else 200)
                if failure == "during":
                    assert client.portal is not None
                    client.portal.call(runtime.stop.set)

                    async def failed_child():
                        with pytest.raises(RuntimeError, match="synthetic child exit"):
                            await runtime.task

                    client.portal.call(failed_child)
                    assert client.get("/api/projects/1/quotes").status_code == 503
                    assert runtime.status == "unavailable"
    def leaves(error):
        nested = getattr(error, "exceptions", None)
        return [item for child in nested for item in leaves(child)] if nested is not None else [error]

    errors = leaves(captured.value)
    assert len(errors) == 1
    assert isinstance(errors[0], RuntimeError) and str(errors[0]) == reason
    assert events == ["entered", "exited"]
    assert app.state.producer_lifespan_finished == (failure == "start")
    assert runtime.teardown_ok == (failure == "start")
    with pytest.raises(cp.CheckpointError, match="workspace_unclean"):
        with own_workspace(workspace):
            pytest.fail("Child failure/source fence cannot grant a writable successor")


@pytest.mark.parametrize("cancel_shutdown", [False, True])
def test_cancelled_fenced_request_does_not_detach_reader_preparation_from_shutdown(source, tmp_path, monkeypatch, cancel_shutdown):
    import asyncio
    import threading

    import httpx

    from bristlenose.server import fenced_reads
    from bristlenose.study_workspace_owner import own_workspace
    from bristlenose.study_workspace_source import observe_workspace

    project, out, base, server = source
    publication = out / ".bristlenose"
    workspace = stage_workspace(publication, tmp_path / "owned", protected_root=project,
                                 expected_study_id=base.study_id)
    entered, release = threading.Event(), threading.Event()
    create = fenced_reads.create_read_app

    def paused(*args, **kwargs):
        entered.set()
        assert release.wait(timeout=15)
        return create(*args, **kwargs)

    monkeypatch.setattr(fenced_reads, "create_read_app", paused)
    with pytest.raises(cp.CheckpointError, match="workspace_source_changed"):
        with own_workspace(workspace) as boundary:
            app = server.create_app(project_dir=workspace.root, producer_boundary=boundary, workspace=workspace)
            runtime = fenced_reads.enable_fenced_reads(app, workspace, boundary)

            async def scenario():
                ready, stop = asyncio.Event(), asyncio.Event()

                async def lifetime():
                    async with app.router.lifespan_context(app):
                        ready.set()
                        await stop.wait()

                life = asyncio.create_task(lifetime())
                try:
                    await asyncio.wait_for(ready.wait(), 10)
                    incoming = base.model_copy(update={"checkpoint_id": str(uuid4()),
                                                       "previous_checkpoint_id": base.checkpoint_id})
                    cp._replace_record(publication / cp.RECORD_NAME, incoming)
                    with pytest.raises(cp.CheckpointError, match="workspace_source_changed"):
                        observe_workspace(workspace, boundary, publication)
                    headers = {"Authorization": "Bearer " + app.state.auth_token,
                               "X-Bristlenose-Report-Generation": boundary.actor}
                    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                                  base_url="http://127.0.0.1", headers=headers) as client:
                        request = asyncio.create_task(client.get("/api/projects/1/quotes"))
                        assert await asyncio.to_thread(entered.wait, 10)
                        request.cancel()
                        with pytest.raises(asyncio.CancelledError):
                            await request
                        assert runtime.task is not None and not runtime.task.cancelled()
                        stop.set()

                        async def closing():
                            while not runtime.closing:
                                await asyncio.sleep(0)

                        await asyncio.wait_for(closing(), 10)
                        assert not life.done()
                        assert not app.state.producer_lifespan_finished
                        if cancel_shutdown:
                            life.cancel()
                            await asyncio.sleep(0)
                            assert not life.done()
                        release.set()
                    if cancel_shutdown:
                        with pytest.raises(asyncio.CancelledError):
                            await asyncio.wait_for(asyncio.shield(life), 15)
                    else:
                        await asyncio.wait_for(asyncio.shield(life), 15)
                    assert runtime.closed and runtime.teardown_ok
                    assert app.state.producer_lifespan_finished == (not cancel_shutdown)
                finally:
                    release.set()
                    stop.set()
                    try:
                        await asyncio.wait_for(asyncio.shield(life), 15)
                    except asyncio.CancelledError:
                        if not cancel_shutdown:
                            raise

            asyncio.run(scenario())


def test_fenced_runtime_labels_late_old_read_for_future_browser_response_guard(source, tmp_path):
    import asyncio
    import threading
    from concurrent.futures import ThreadPoolExecutor

    from bristlenose.server.fenced_reads import enable_fenced_reads
    from bristlenose.study_workspace_owner import own_workspace
    from bristlenose.study_workspace_source import observe_workspace

    project, out, base, server = source
    publication = out / ".bristlenose"
    workspace = stage_workspace(publication, tmp_path / "owned", protected_root=project,
                                 expected_study_id=base.study_id)
    entered, release = threading.Event(), threading.Event()
    with pytest.raises(cp.CheckpointError, match="workspace_source_changed"):
        with own_workspace(workspace) as boundary:
            app = server.create_app(project_dir=workspace.root, producer_boundary=boundary, workspace=workspace)

            @app.get("/api/projects/1/slow-working-read")
            async def old_read():
                entered.set()
                assert await asyncio.to_thread(release.wait, 10)
                return {"old_working_response": True}

            enable_fenced_reads(app, workspace, boundary)
            with _client(app) as client, ThreadPoolExecutor(max_workers=1) as pool:
                old = pool.submit(client.get, "/api/projects/1/slow-working-read")
                try:
                    assert entered.wait(timeout=10)
                    incoming = base.model_copy(update={"checkpoint_id": str(uuid4()),
                                                       "previous_checkpoint_id": base.checkpoint_id})
                    cp._replace_record(publication / cp.RECORD_NAME, incoming)
                    with pytest.raises(cp.CheckpointError, match="workspace_source_changed"):
                        observe_workspace(workspace, boundary, publication)
                    current = client.get("/api/projects/1/quotes")
                    assert current.status_code == 200
                    assert current.headers["x-bristlenose-view-epoch"] == "1"
                    release.set()
                    stale = old.result(timeout=10)
                    assert stale.status_code == 200
                    assert stale.headers["x-bristlenose-view-epoch"] == "0"
                    # This is evidence WHY browser response invalidation remains
                    # mandatory; labels alone do not discard old UI callbacks.
                finally:
                    release.set()


@pytest.mark.parametrize("identity_unavailable", [False, True])
def test_workspace_health_keeps_cached_project_key_without_database_admission(source, tmp_path, monkeypatch, identity_unavailable):
    from bristlenose.server.fenced_reads import enable_fenced_reads
    from bristlenose.study_workspace_owner import own_workspace
    from bristlenose.study_workspace_source import observe_workspace

    project, out, base, server = source
    publication = out / ".bristlenose"
    workspace = stage_workspace(publication, tmp_path / "owned", protected_root=project,
                                 expected_study_id=base.study_id)
    with pytest.raises(cp.CheckpointError, match="workspace_source_changed"):
        with own_workspace(workspace) as boundary:
            from bristlenose.server.routes import health

            with monkeypatch.context() as startup:
                if identity_unavailable:
                    startup.setattr(health, "cache_project_key", lambda app: None)
                app = server.create_app(project_dir=workspace.root, producer_boundary=boundary, workspace=workspace)
            runtime = enable_fenced_reads(app, workspace, boundary)
            expected = getattr(app.state, "project_key", None)
            if identity_unavailable:
                assert expected is None
            else:
                assert isinstance(expected, str) and expected
            with _client(app) as client:
                database_calls = []

                def forbidden_factory():
                    database_calls.append(True)
                    raise AssertionError("health must not open the working database")
                monkeypatch.setattr(app.state, "db_factory", forbidden_factory)
                before = client.get("/api/health").json()
                assert before["mcp"]["project_key"] == expected
                incoming = base.model_copy(update={"checkpoint_id": str(uuid4()),
                                                   "previous_checkpoint_id": base.checkpoint_id})
                cp._replace_record(publication / cp.RECORD_NAME, incoming)
                with pytest.raises(cp.CheckpointError, match="workspace_source_changed"):
                    observe_workspace(workspace, boundary, publication)
                after = client.get("/api/health").json()
                assert after["mcp"]["project_key"] == expected
                assert after["mcp"]["instance_id"] == before["mcp"]["instance_id"]
                assert database_calls == []
                assert runtime.task is None


def test_private_recovery_discovery_contract_survives_actor_restart(source, tmp_path):
    """The real API returns earlier documents verbatim; reads never adopt them."""
    from pathlib import Path

    from bristlenose.study_workspace_drafts import RecoveryDraft, WorkspaceDrafts

    project, out, base, server = source
    source_before = _tree(project)
    contract = json.loads((Path(__file__).parent / "fixtures/workspace-recovery-contract.json").read_text())
    workspace = stage_workspace(out / ".bristlenose", tmp_path / "recovery-contract",
                                 protected_root=project, expected_study_id=base.study_id)
    journal = WorkspaceDrafts(workspace)
    for draft in contract["drafts"]:
        journal.put(RecoveryDraft.model_validate(draft), expected_revision=None)
    before = (workspace.directory / "workspace-drafts.json").read_bytes()
    actors = []
    for _ in range(2):
        app = _app(workspace, server)
        actors.append(app.state.request_generation)
        with _client(app) as client:
            response = client.get("/api/workspace/drafts")
            assert response.status_code == 200
            assert response.headers["cache-control"] == "no-store"
            assert response.headers["content-type"] == "application/json"
            assert response.json() == contract
        assert (workspace.directory / "workspace-drafts.json").read_bytes() == before
    assert actors[0] != actors[1]
    assert all(draft["generation"] not in actors for draft in contract["drafts"])
    assert _tree(project) == source_before


def test_fenced_runtime_html_and_responses_bind_one_actual_view(source, tmp_path):
    import re

    from bristlenose.server.fenced_reads import enable_fenced_reads
    from bristlenose.study_workspace_owner import own_workspace
    from bristlenose.study_workspace_source import observe_workspace

    project, out, base, server = source
    publication = out / ".bristlenose"
    workspace = stage_workspace(publication, tmp_path / "view-contract", protected_root=project,
                                 expected_study_id=base.study_id)

    def document_view(response):
        matches = re.findall(r'window\.__BRISTLENOSE_REPORT_VIEW__ = (\{.*?\})</script>', response.text)
        assert len(matches) == 1
        return json.loads(matches[0])

    with pytest.raises(cp.CheckpointError, match="workspace_source_changed"):
        with own_workspace(workspace) as boundary:
            app = server.create_app(project_dir=workspace.root, producer_boundary=boundary, workspace=workspace)
            enable_fenced_reads(app, workspace, boundary)
            with _client(app) as client:
                working = client.get("/report/")
                assert working.status_code == 200
                assert document_view(working) == {"epoch": 0, "checkpoint": None}
                assert working.headers.get_list("x-bristlenose-view-epoch") == ["0"]
                assert "x-bristlenose-read-checkpoint" not in working.headers
                incoming = base.model_copy(update={"checkpoint_id": str(uuid4()),
                                                   "previous_checkpoint_id": base.checkpoint_id})
                cp._replace_record(publication / cp.RECORD_NAME, incoming)
                with pytest.raises(cp.CheckpointError, match="workspace_source_changed"):
                    observe_workspace(workspace, boundary, publication)
                source_before = _tree(project)
                retained = client.get("/report/")
                assert retained.status_code == 200
                checkpoint = retained.headers["x-bristlenose-read-checkpoint"]
                assert document_view(retained) == {"epoch": 1, "checkpoint": checkpoint}
                assert retained.headers.get_list("x-bristlenose-view-epoch") == ["1"]
                assert retained.headers.get_list("x-bristlenose-read-checkpoint") == [checkpoint]
                data = client.get("/api/projects/1/quotes")
                assert data.headers.get_list("x-bristlenose-view-epoch") == ["1"]
                assert data.headers.get_list("x-bristlenose-read-checkpoint") == [checkpoint]
                assert _tree(project) == source_before


def test_view_html_uses_app_role_not_current_fence_or_mutable_environment(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from fastapi import FastAPI

    from bristlenose.server import app as server

    app = FastAPI()
    actor = str(uuid4())
    app.state.request_generation = actor
    html = "<html><head></head><body></body></html>"
    assert server._report_view_html(app, html) == html
    marker = SimpleNamespace(boundary=SimpleNamespace(_source_blocked=False))
    app.state.fenced_reads = marker
    before = server._report_view_html(app, html)
    assert '"epoch": 0, "checkpoint": null' in before
    # Pure metadata fixture: no real producer is unfenced or given authority.
    marker.boundary._source_blocked = True
    monkeypatch.setenv("_BRISTLENOSE_REPORT_VIEW", "foreign-view")
    assert server._report_view_html(app, html) == before
    dev = server._build_dev_html(tmp_path, auth_token="synthetic", request_generation=actor)
    assert f'window.__BRISTLENOSE_REPORT_GENERATION__ = "{actor}"' in dev
