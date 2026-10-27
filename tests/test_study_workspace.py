"""Private checkpoint identity and clean-stop edit durability, not crash admission."""
from __future__ import annotations

import hashlib
import json
import sqlite3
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
    producer = ProducerBoundary(out, tmp_path / "source-control/producer.db", study_id)
    record, _, _ = publish_report(producer, out / ".bristlenose", machine_id="synthetic",
                                  completed_at="2026-10-27T10:00:00Z")
    return project, out, record, server


def _app(workspace, server):
    boundary = ProducerBoundary(workspace.root, workspace.directory / "producer.db", workspace.base.study_id)
    return server.create_app(project_dir=workspace.root, producer_boundary=boundary, workspace=workspace)


def _client(app):
    return TestClient(app, base_url="http://127.0.0.1", headers={"Authorization": "Bearer " + app.state.auth_token})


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
with TestClient(app,base_url='http://127.0.0.1',headers={'Authorization':'Bearer '+app.state.auth_token}) as client:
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
