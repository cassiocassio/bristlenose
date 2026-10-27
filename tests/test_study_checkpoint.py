"""Checkpoint integrity primitives: opt-in only, not product edit enforcement."""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from pydantic import ValidationError

from bristlenose import study_checkpoint as cp
from bristlenose.study_checkpoint_state import ObservationStore


@pytest.fixture()
def source(tmp_path):
    from bristlenose.server.db import create_session_factory, get_engine, init_db, sqlite_url
    from bristlenose.server.models import Project, Quote, QuoteEdit

    root = tmp_path / "producer"
    internal = root / ".bristlenose"
    internal.mkdir(parents=True)
    study_id = str(uuid4())
    path = internal / "bristlenose.db"
    engine = get_engine(sqlite_url(path))
    init_db(engine)
    with create_session_factory(engine)() as db:
        project = Project(id=1, study_id=study_id, name="Synthetic", input_dir=str(root),
                          output_dir=str(root))
        quote = Quote(id=1, project_id=1, session_id="s1", participant_id="p1", text="A",
                      start_timecode=0, end_timecode=1, quote_type="general_context")
        db.add(project)
        db.flush()
        db.add(quote)
        db.flush()
        db.add(QuoteEdit(quote_id=1, edited_text="saved home edit"))
        db.commit()
    # Keep a genuine committed update WAL-resident until this fixture ends.
    writer = sqlite3.connect(path)
    writer.execute("PRAGMA wal_autocheckpoint=0")
    writer.execute("UPDATE quotes SET text='B'")
    writer.commit()
    transcript = root / "transcripts-raw" / "s1.txt"
    transcript.parent.mkdir()
    transcript.write_text("B: synthetic transcript\n", encoding="utf-8")
    (root / "people.yaml").write_text("", encoding="utf-8")
    yield root, study_id, writer
    writer.close()
    engine.dispose()


def publish(source, tmp_path, *, previous=None):
    root, study_id, _ = source
    publication = tmp_path / "published"
    record = cp.publish(root, publication, study_id=study_id, machine_id="synthetic-machine",
                        database=".bristlenose/bristlenose.db",
                        reports=("transcripts-raw/s1.txt", "people.yaml"),
                        completed_at="2026-10-27T10:00:00Z", previous_checkpoint_id=previous)
    return publication, record


def receive(publication, destination, study_id, observer=None):
    return cp.stage(publication, destination, expected_study_id=study_id,
                    required_paths=frozenset({".bristlenose/bristlenose.db", "transcripts-raw/s1.txt"}),
                    protected_root=publication, observer=observer)


def db_values(path):
    with sqlite3.connect(path.as_uri() + "?immutable=1", uri=True) as db:
        return db.execute("SELECT text FROM quotes").fetchone()[0], db.execute(
            "SELECT edited_text FROM quote_edits").fetchone()[0]


def snapshot(root):
    return {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in root.rglob("*") if p.is_file()}


def test_real_wal_and_curation_are_captured_into_independent_copy(source, tmp_path):
    publication, record = publish(source, tmp_path)
    before = snapshot(publication)
    destination = tmp_path / "private"
    assert receive(publication, destination, source[1]) == record
    assert db_values(destination / ".bristlenose/bristlenose.db") == ("B", "saved home edit")
    assert (destination / "people.yaml").read_bytes() == b""
    assert snapshot(publication) == before  # Consumer creates no source sidecars.
    assert record.previous_checkpoint_id is None
    assert cp.read_record(publication / cp.RECORD_NAME) == record
    if os.name != "nt":
        assert (publication / cp.RECORD_NAME).stat().st_mode & 0o777 == 0o600
        assert (destination / ".bristlenose/bristlenose.db").stat().st_mode & 0o777 == 0o600


def test_incomplete_newer_announcement_survives_restart_and_stale_record(source, tmp_path):
    publication, a = publish(source, tmp_path)
    _, b = publish(source, tmp_path, previous=a.checkpoint_id)
    ledger = tmp_path / "private-state" / "observed.db"
    data = publication / cp.DATA_DIR / b.checkpoint_id / "transcripts-raw/s1.txt"
    held = data.read_bytes()
    data.unlink()
    with pytest.raises(FileNotFoundError):
        receive(publication, tmp_path / "failed", source[1], ObservationStore(ledger, source[1]))
    assert not (tmp_path / "failed").exists()
    (publication / cp.RECORD_NAME).write_bytes(a.encoded())
    with pytest.raises(cp.CheckpointError, match="older_checkpoint"):
        receive(publication, tmp_path / "old", source[1], ObservationStore(ledger, source[1]))
    data.write_bytes(held)
    (publication / cp.RECORD_NAME).write_bytes(b.encoded())
    assert receive(publication, tmp_path / "complete", source[1],
                   ObservationStore(ledger, source[1])) == b


def test_existing_private_work_is_never_overwritten(source, tmp_path):
    publication, _ = publish(source, tmp_path)
    destination = tmp_path / "private"
    destination.mkdir()
    (destination / "saved.txt").write_text("office work")
    with pytest.raises(FileExistsError):
        receive(publication, destination, source[1])
    assert (destination / "saved.txt").read_text() == "office work"


@pytest.mark.parametrize("field,value", [("schema", True), ("schema", 2), ("schema", "1"),
                                         ("checkpoint_id", "not UUID"),
                                         ("completed_at", "2026-10-27T10:00:00")])
def test_strict_records(source, tmp_path, field, value):
    publication, record = publish(source, tmp_path)
    raw = json.loads(record.encoded())
    raw[field] = value
    (publication / cp.RECORD_NAME).write_text(json.dumps(raw))
    with pytest.raises(cp.CheckpointError, match="invalid_record"):
        cp.read_record(publication / cp.RECORD_NAME)


@pytest.mark.parametrize("path", ["../outside", "/absolute", "a/../b", "a//b", "C:/x",
                                 "a\\b", "CON.txt", "a/.", "bad\x00file"])
def test_unsafe_inventory_paths_are_refused_before_writes(tmp_path, path):
    with pytest.raises(ValidationError):
        cp.CheckpointFile(path=path, size=1, sha256="0" * 64, kind="report")
    assert not list(tmp_path.iterdir())


def test_duplicate_json_keys_are_not_last_wins(source, tmp_path):
    publication, record = publish(source, tmp_path)
    (publication / cp.RECORD_NAME).write_bytes(record.encoded().replace(b'{', b'{"schema":2,', 1))
    with pytest.raises(cp.CheckpointError, match="duplicate_json_key"):
        cp.read_record(publication / cp.RECORD_NAME)


def test_required_inventory_and_identity_checked_before_destination(source, tmp_path):
    publication, _ = publish(source, tmp_path)
    with pytest.raises(cp.CheckpointError, match="wrong_study"):
        receive(publication, tmp_path / "wrong", str(uuid4()))
    with pytest.raises(cp.CheckpointError, match="missing_required_files"):
        cp.stage(publication, tmp_path / "missing", expected_study_id=source[1],
                 required_paths=frozenset({"not-in-checkpoint"}), protected_root=publication)
    assert not (tmp_path / "wrong").exists() and not (tmp_path / "missing").exists()


def test_hash_mismatch_removes_only_owned_staging(source, tmp_path):
    publication, record = publish(source, tmp_path)
    (publication / cp.DATA_DIR / record.checkpoint_id / "transcripts-raw/s1.txt").write_bytes(b"C")
    with pytest.raises(cp.CheckpointError, match="hash_mismatch"):
        receive(publication, tmp_path / "candidate", source[1])
    assert not (tmp_path / "candidate").exists()
    assert (publication / cp.RECORD_NAME).exists()


def test_symlink_cannot_capture_or_read_outside_file(source, tmp_path):
    publication, record = publish(source, tmp_path)
    path = publication / cp.DATA_DIR / record.checkpoint_id / "transcripts-raw/s1.txt"
    outside = tmp_path / "outside.txt"
    outside.write_text("do not read me")
    path.unlink()
    path.symlink_to(outside)
    with pytest.raises(cp.CheckpointError, match="symlink"):
        receive(publication, tmp_path / "candidate", source[1])
    assert outside.read_text() == "do not read me"


def test_read_timeout_late_worker_does_not_publish(tmp_path, monkeypatch):
    path = tmp_path / "record.json"
    path.write_text("{}")
    release = threading.Event()
    entered = threading.Event()
    real = cp.open_private

    def stalled(*args):
        entered.set()
        release.wait(5)
        return real(*args)

    monkeypatch.setattr(cp, "open_private", stalled)
    try:
        with pytest.raises(cp.CheckpointError, match="read_timeout"):
            cp.read_bytes(path, timeout=0.03)
        assert entered.is_set()
        assert list(tmp_path.iterdir()) == [path]
    finally:
        release.set()


def test_existing_materialisation_timeout_propagates(source, tmp_path, monkeypatch):
    from bristlenose.utils.fs import CloudFetchTimeoutError

    publication, _ = publish(source, tmp_path)

    def unavailable(path, **kwargs):
        raise CloudFetchTimeoutError("synthetic bound")

    monkeypatch.setattr(cp, "ensure_materialised", unavailable)
    with pytest.raises(CloudFetchTimeoutError):
        receive(publication, tmp_path / "candidate", source[1])
    assert not (tmp_path / "candidate").exists()


def test_failed_final_replace_preserves_previous_payload_and_record(source, tmp_path, monkeypatch):
    publication, a = publish(source, tmp_path)
    old = (publication / cp.RECORD_NAME).read_bytes()

    def failure(*args):
        raise OSError("synthetic rename failure")

    monkeypatch.setattr(cp, "replace_retrying", failure)
    with pytest.raises(OSError, match="rename failure"):
        publish(source, tmp_path, previous=a.checkpoint_id)
    assert (publication / cp.RECORD_NAME).read_bytes() == old
    assert (publication / cp.DATA_DIR / a.checkpoint_id).is_dir()


def test_reader_detects_record_replaced_during_copy(source, tmp_path, monkeypatch):
    publication, a = publish(source, tmp_path)
    _, b = publish(source, tmp_path, previous=a.checkpoint_id)
    (publication / cp.RECORD_NAME).write_bytes(a.encoded())
    real = cp.read_bytes
    fired = False

    def switch(path, **kwargs):
        nonlocal fired
        data = real(path, **kwargs)
        if path.name == "s1.txt" and not fired:
            fired = True
            (publication / cp.RECORD_NAME).write_bytes(b.encoded())
        return data

    monkeypatch.setattr(cp, "read_bytes", switch)
    with pytest.raises(cp.CheckpointError, match="record_changed"):
        receive(publication, tmp_path / "candidate", source[1])
    assert not (tmp_path / "candidate").exists()


def test_ledger_rejects_same_id_changed_contents_and_remembers_after_restart(source, tmp_path):
    _, record = publish(source, tmp_path)
    path = tmp_path / "observed.db"
    ObservationStore(path, source[1]).observe(record)
    changed = record.model_copy(update={"machine_name": "different record, same id"})
    with pytest.raises(cp.CheckpointError, match="contradictory_announcements"):
        ObservationStore(path, source[1]).observe(changed)
    with pytest.raises(cp.CheckpointError, match="contradictory_announcements"):
        ObservationStore(path, source[1]).observe(record)


def test_ledger_serialises_overlapping_callers(source, tmp_path):
    _, a = publish(source, tmp_path)
    _, b = publish(source, tmp_path, previous=a.checkpoint_id)
    state = tmp_path / "observed.db"

    def observe(record):
        try:
            ObservationStore(state, source[1]).observe(record)
            return "remembered"
        except cp.CheckpointError as exc:
            return exc.reason

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(observe, [a, b]))
    assert "remembered" in results
    with pytest.raises(cp.CheckpointError, match="older_checkpoint"):
        ObservationStore(state, source[1]).observe(a)
    ObservationStore(state, source[1]).observe(b)


def test_state_and_staging_cannot_live_in_protected_study(source, tmp_path):
    publication, _ = publish(source, tmp_path)
    with pytest.raises(cp.CheckpointError, match="destination_inside_protected_root"):
        receive(publication, publication / "office", source[1])
    with pytest.raises(cp.CheckpointError, match="state_inside_protected_root"):
        receive(publication, tmp_path / "candidate", source[1],
                ObservationStore(publication / "observed.db", source[1]))
    assert not (publication / "observed.db").exists()


def test_post_replace_error_keeps_payload_that_record_may_already_name(source, tmp_path, monkeypatch):
    publication, a = publish(source, tmp_path)
    real = cp.replace_retrying

    def uncertain_commit(src, dst):
        real(src, dst)
        raise OSError("synthetic lost acknowledgement after rename")

    monkeypatch.setattr(cp, "replace_retrying", uncertain_commit)
    with pytest.raises(OSError, match="lost acknowledgement"):
        publish(source, tmp_path, previous=a.checkpoint_id)
    new = cp.read_record(publication / cp.RECORD_NAME)
    assert new.checkpoint_id != a.checkpoint_id
    assert (publication / cp.DATA_DIR / new.checkpoint_id).exists()
    receive(publication, tmp_path / "still-readable", source[1])


def test_local_ledger_learning_newer_during_copy_blocks_stale_completion(source, tmp_path, monkeypatch):
    publication, a = publish(source, tmp_path)
    _, b = publish(source, tmp_path, previous=a.checkpoint_id)
    (publication / cp.RECORD_NAME).write_bytes(a.encoded())
    store = ObservationStore(tmp_path / "observed.db", source[1])
    real = cp.read_bytes

    def newer_known(path, **kwargs):
        data = real(path, **kwargs)
        if path.name == "s1.txt":
            store.observe(b)
        return data

    monkeypatch.setattr(cp, "read_bytes", newer_known)
    with pytest.raises(cp.CheckpointError, match="older_checkpoint"):
        receive(publication, tmp_path / "stale-candidate", source[1], store)
    assert not (tmp_path / "stale-candidate").exists()


def test_missing_ancestry_bridge_cannot_select_timestamp_winner(source, tmp_path):
    _, a = publish(source, tmp_path)
    _, b = publish(source, tmp_path, previous=a.checkpoint_id)
    _, c = publish(source, tmp_path, previous=b.checkpoint_id)
    path = tmp_path / "observed.db"
    store = ObservationStore(path, source[1])
    store.observe(a)
    with pytest.raises(cp.CheckpointError, match="lineage_unresolved"):
        store.observe(c)
    # B joins the known chain, but C is the newest observed checkpoint, not B.
    with pytest.raises(cp.CheckpointError, match="older_checkpoint"):
        ObservationStore(path, source[1]).observe(b)
    ObservationStore(path, source[1]).observe(c)


def test_unrelated_or_corrupt_ledger_is_not_reinitialised(source, tmp_path):
    _, record = publish(source, tmp_path)
    path = tmp_path / "unrelated.db"
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE keep (value TEXT)")
        db.execute("INSERT INTO keep VALUES ('retained')")
    with pytest.raises(cp.CheckpointError, match="invalid_observation_store"):
        ObservationStore(path, source[1]).observe(record)
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT value FROM keep").fetchone() == ("retained",)


def test_capture_failure_before_publication_preserves_old_record(source, tmp_path, monkeypatch):
    publication, a = publish(source, tmp_path)
    before = snapshot(publication)
    real = cp._write_new

    def disk_full(path, data):
        if path.name == "s1.txt":
            raise OSError("synthetic ENOSPC")
        real(path, data)

    monkeypatch.setattr(cp, "_write_new", disk_full)
    with pytest.raises(OSError, match="ENOSPC"):
        publish(source, tmp_path, previous=a.checkpoint_id)
    assert snapshot(publication) == before


def test_hash_valid_invalid_database_does_not_become_valid_report(source, tmp_path):
    publication, record = publish(source, tmp_path)
    broken = b"not a database"
    first = record.files[0].model_copy(update={"size": len(broken),
                                             "sha256": hashlib.sha256(broken).hexdigest()})
    changed = record.model_copy(update={"files": (first, *record.files[1:])})
    (publication / cp.DATA_DIR / record.checkpoint_id / first.path).write_bytes(broken)
    (publication / cp.RECORD_NAME).write_bytes(changed.encoded())
    with pytest.raises(sqlite3.DatabaseError):
        receive(publication, tmp_path / "invalid-db", source[1])
    assert not (tmp_path / "invalid-db").exists()


def test_real_server_edit_is_included_in_explicit_checkpoint(source, tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from bristlenose.server.app import create_app
    from bristlenose.server.db import sqlite_url

    for key in ("_BRISTLENOSE_PROJECT_DIR", "_BRISTLENOSE_DEV", "_BRISTLENOSE_VERBOSE"):
        monkeypatch.delenv(key, raising=False)
    app = create_app(db_url=sqlite_url(source[0] / ".bristlenose/bristlenose.db"))
    with TestClient(app, base_url="http://127.0.0.1", headers={
        "Authorization": "Bearer " + app.state.auth_token,
    }) as client:
        response = client.patch("/api/projects/1/edits", json={"q-p1-0": "latest real route edit"})
        assert response.status_code == 200
    publication, _ = publish(source, tmp_path)
    destination = tmp_path / "private"
    receive(publication, destination, source[1])
    assert db_values(destination / ".bristlenose/bristlenose.db")[1] == "latest real route edit"


def test_backup_and_validation_close_every_sqlite_connection(source, tmp_path, monkeypatch):
    opened = []
    real = sqlite3.connect

    def tracked(*args, **kwargs):
        kwargs["check_same_thread"] = False  # Inspect closure from the test thread.
        db = real(*args, **kwargs)
        opened.append(db)
        return db

    monkeypatch.setattr(cp.sqlite3, "connect", tracked)
    publication, _ = publish(source, tmp_path)
    receive(publication, tmp_path / "closed-connections", source[1])
    assert len(opened) >= 3
    for db in opened:
        with pytest.raises(sqlite3.ProgrammingError, match="closed"):
            db.execute("SELECT 1")


def test_actual_payload_receiver_handles_all_delivery_orders(source, tmp_path):
    import itertools
    import shutil

    _, _, writer = source
    writer.execute("UPDATE quotes SET text='A'")
    writer.commit()
    (source[0] / "transcripts-raw/s1.txt").write_text("A: synthetic transcript\n")
    publication, a = publish(source, tmp_path)
    writer.execute("UPDATE quotes SET text='B'")
    writer.execute("UPDATE quote_edits SET edited_text='finished home B edit'")
    writer.commit()
    (source[0] / "transcripts-raw/s1.txt").write_text("B: synthetic transcript\n")
    _, b = publish(source, tmp_path, previous=a.checkpoint_id)
    keys = (cp.RECORD_NAME, *(entry.path for entry in b.files))
    for index, order in enumerate(itertools.permutations(keys)):
        incoming = tmp_path / f"incoming-{index}"
        (incoming / cp.DATA_DIR).mkdir(parents=True)
        shutil.copytree(publication / cp.DATA_DIR / a.checkpoint_id,
                        incoming / cp.DATA_DIR / a.checkpoint_id)
        (incoming / cp.RECORD_NAME).write_bytes(a.encoded())
        store = ObservationStore(tmp_path / f"ledger-{index}.db", source[1])
        receive(incoming, tmp_path / f"baseline-{index}", source[1], store)
        for step, key in enumerate(order):
            if key == cp.RECORD_NAME:
                (incoming / key).write_bytes(b.encoded())
            else:
                target = incoming / cp.DATA_DIR / b.checkpoint_id / key
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes((publication / cp.DATA_DIR / b.checkpoint_id / key).read_bytes())
            candidate = tmp_path / f"candidate-{index}-{step}"
            try:
                admitted = receive(incoming, candidate, source[1], store)
            except (FileNotFoundError, cp.CheckpointError):
                assert step < len(order) - 1
                assert not candidate.exists()
            else:
                if step < len(order) - 1:
                    assert admitted.checkpoint_id == a.checkpoint_id
                else:
                    assert admitted.checkpoint_id == b.checkpoint_id
                    assert db_values(candidate / ".bristlenose/bristlenose.db") == (
                        "B", "finished home B edit")


def test_announcement_is_remembered_across_independent_process(source, tmp_path):
    import subprocess
    import sys

    _, a = publish(source, tmp_path)
    _, b = publish(source, tmp_path, previous=a.checkpoint_id)
    path = tmp_path / "local-ledger.db"
    ObservationStore(path, source[1]).observe(a)
    code = (
        "import sys; from pathlib import Path; "
        "from bristlenose.study_checkpoint import ReportCheckpoint; "
        "from bristlenose.study_checkpoint_state import ObservationStore; "
        "r=ReportCheckpoint.model_validate_json(sys.stdin.buffer.read()); "
        "ObservationStore(Path(sys.argv[1]),r.study_id).observe(r)"
    )
    subprocess.run([sys.executable, "-c", code, str(path)], input=b.encoded(),
                   capture_output=True, check=True, timeout=10)
    with pytest.raises(cp.CheckpointError, match="older_checkpoint"):
        ObservationStore(path, source[1]).observe(a)


def test_publisher_will_not_overwrite_unexpected_predecessor(source, tmp_path):
    publication, a = publish(source, tmp_path)
    before = snapshot(publication)
    with pytest.raises(cp.CheckpointError, match="predecessor_changed"):
        publish(source, tmp_path)
    assert snapshot(publication) == before
    publish(source, tmp_path, previous=a.checkpoint_id)


def test_record_change_during_capture_does_not_replace_newer_head(source, tmp_path, monkeypatch):
    publication, a = publish(source, tmp_path)
    _, b = publish(source, tmp_path, previous=a.checkpoint_id)
    # Model a separately received completion landing while this capture reads A.
    (publication / cp.RECORD_NAME).write_bytes(a.encoded())
    real = cp.read_bytes

    def advanced(path, **kwargs):
        data = real(path, **kwargs)
        if path.name == "s1.txt":
            (publication / cp.RECORD_NAME).write_bytes(b.encoded())
        return data

    monkeypatch.setattr(cp, "read_bytes", advanced)
    with pytest.raises(cp.CheckpointError, match="predecessor_changed"):
        publish(source, tmp_path, previous=a.checkpoint_id)
    assert cp.read_record(publication / cp.RECORD_NAME) == b


def test_inventory_collisions_are_platform_independent(source, tmp_path):
    _, record = publish(source, tmp_path)
    base = record.files[0]
    for paths in [("A.txt", "a.txt"), ("café.txt", "cafe\u0301.txt"), ("a", "a/b")]:
        files = (base, *(cp.CheckpointFile(path=p, kind="report", size=0, sha256="0" * 64)
                         for p in paths))
        with pytest.raises(ValidationError):
            cp.ReportCheckpoint.model_validate_json(record.model_copy(update={"files": files}).encoded())


def test_cyclic_announcements_latch_closed_without_discarding_prior_evidence(source, tmp_path):
    _, a = publish(source, tmp_path)
    _, b = publish(source, tmp_path, previous=a.checkpoint_id)
    path = tmp_path / "observed.db"
    ObservationStore(path, source[1]).observe(a.model_copy(update={"previous_checkpoint_id": b.checkpoint_id}))
    with pytest.raises(cp.CheckpointError, match="contradictory_announcements"):
        ObservationStore(path, source[1]).observe(b)
    with pytest.raises(cp.CheckpointError, match="contradictory_announcements"):
        ObservationStore(path, source[1]).observe(a)


@pytest.mark.parametrize("timeout", [0, -1, float("inf"), float("nan")])
def test_read_timeout_must_remain_bounded(tmp_path, timeout):
    with pytest.raises(ValueError, match="finite positive"):
        cp.read_bytes(tmp_path / "absent", timeout=timeout)


@pytest.mark.parametrize("reader", ["record", "database"])
def test_default_reads_keep_existing_run_materialisation_budget(tmp_path, monkeypatch, reader):
    from bristlenose.utils import fs

    path = tmp_path / "placeholder"
    path.write_bytes(b"x")
    waits = []

    class StalledFetch:
        def __init__(self, **kwargs):
            pass

        def start(self):
            pass

        def join(self, timeout):
            waits.append(timeout)

        def is_alive(self):
            return True

    monkeypatch.setattr(fs, "is_dataless", lambda p: True)
    monkeypatch.setattr(fs, "cloud_provider_for", lambda p: "synthetic")
    monkeypatch.setattr(fs, "MATERIALISE_TRIPPED_TIMEOUT_SECONDS", 0.05)
    real_thread = threading.Thread

    def fetch_thread(**kwargs):
        if kwargs.get("name") == "cloud-fetch":
            return StalledFetch(**kwargs)
        return real_thread(**kwargs)

    # Stub only the provider fetch, not the checkpoint's enclosing read worker.
    monkeypatch.setattr(fs.threading, "Thread", fetch_thread)
    with fs.cloud_fetch_budget() as budget:
        budget.trip("synthetic")
        with pytest.raises(fs.CloudFetchTimeoutError):
            if reader == "record":
                cp.read_bytes(path)
            else:
                cp._database_bytes(path, cp.READ_TIMEOUT)
    assert waits == [0.05]


def test_untrusted_kind_cannot_validate_decoy_database(source, tmp_path):
    publication, record = publish(source, tmp_path)
    payload = publication / cp.DATA_DIR / record.checkpoint_id
    canonical = ".bristlenose/bristlenose.db"
    original = (payload / canonical).read_bytes()
    (payload / "decoy.db").write_bytes(original)
    invalid = b"not a database"
    (payload / canonical).write_bytes(invalid)
    files = tuple(entry.model_copy(update={"kind": "report", "size": len(invalid),
                  "sha256": hashlib.sha256(invalid).hexdigest()})
                  if entry.path == canonical else entry for entry in record.files)
    decoy = cp.CheckpointFile(path="decoy.db", kind="database", size=len(original),
                             sha256=hashlib.sha256(original).hexdigest())
    corrupt = record.model_copy(update={"files": (*files, decoy)})
    cp._replace_record(publication / cp.RECORD_NAME, corrupt)
    state = tmp_path / "observation.db"
    observer = ObservationStore(state, record.study_id)
    destination = tmp_path / "receiver"
    with pytest.raises(cp.CheckpointError, match="unexpected_database"):
        receive(publication, destination, record.study_id, observer)
    assert not destination.exists()
    assert not state.exists(), "invalid contract must not poison durable observation"


def test_aggregate_limit_stops_before_next_payload_write(source, tmp_path, monkeypatch):
    root, study_id, _ = source
    database = root / ".bristlenose/bristlenose.db"
    monkeypatch.setattr(cp, "MAX_TOTAL_BYTES", len(cp._database_bytes(database, cp.READ_TIMEOUT)) + 1)
    written = []
    original = cp._write_new

    def track(path, data):
        written.append(path.name)
        return original(path, data)

    monkeypatch.setattr(cp, "_write_new", track)
    with pytest.raises(cp.CheckpointError, match="total_size"):
        publish(source, tmp_path)
    assert written == ["bristlenose.db"]
    assert not (tmp_path / "published" / cp.RECORD_NAME).exists()


def test_receiver_can_bridge_a_missed_completed_checkpoint(source, tmp_path):
    publication, first = publish(source, tmp_path)
    observer = ObservationStore(tmp_path / "private/observed.db", first.study_id)
    observer.observe(first)
    _, second = publish(source, tmp_path, previous=first.checkpoint_id)
    _, third = publish(source, tmp_path, previous=second.checkpoint_id)
    accepted = receive(publication, tmp_path / "receiver", first.study_id, observer)
    assert accepted.checkpoint_id == third.checkpoint_id


def test_missing_bridge_retains_newer_memory_until_metadata_arrives(source, tmp_path):
    publication, first = publish(source, tmp_path)
    observer = ObservationStore(tmp_path / "private/observed.db", first.study_id)
    observer.observe(first)
    _, second = publish(source, tmp_path, previous=first.checkpoint_id)
    _, third = publish(source, tmp_path, previous=second.checkpoint_id)
    bridge = publication / cp.HISTORY_DIR / (second.checkpoint_id + ".json")
    saved = bridge.read_bytes()
    bridge.unlink()
    with pytest.raises(cp.CheckpointError, match="history_incomplete"):
        receive(publication, tmp_path / "pending", first.study_id, observer)
    cp._replace_record(publication / cp.RECORD_NAME, first)
    with pytest.raises(cp.CheckpointError, match="lineage_unresolved"):
        receive(publication, tmp_path / "stale", first.study_id, observer)
    bridge.write_bytes(saved)
    cp._replace_record(publication / cp.RECORD_NAME, third)
    assert receive(publication, tmp_path / "caught-up", first.study_id, observer) == third


def test_ingesting_ancestors_never_erases_a_real_branch(source, tmp_path):
    publication, first = publish(source, tmp_path)
    observer = ObservationStore(tmp_path / "private/observed.db", first.study_id)
    observer.observe(first)
    _, second = publish(source, tmp_path, previous=first.checkpoint_id)
    _, third = publish(source, tmp_path, previous=second.checkpoint_id)
    branch = first.model_copy(update={"checkpoint_id": str(uuid4()), "previous_checkpoint_id": first.checkpoint_id})
    observer.observe(branch)
    with pytest.raises(cp.CheckpointError, match="lineage_unresolved"):
        receive(publication, tmp_path / "refused", first.study_id, observer)
    assert not (tmp_path / "refused").exists()
    with sqlite3.connect(observer.path) as db:
        assert db.execute("SELECT 1 FROM announcements WHERE id=?", (branch.checkpoint_id,)).fetchone()
        assert db.execute("SELECT 1 FROM announcements WHERE id=?", (third.checkpoint_id,)).fetchone()


@pytest.mark.parametrize("fault", ["wrong_id", "wrong_study", "cycle", "count", "bytes"])
def test_history_walk_validates_identity_cycles_and_limits(source, tmp_path, monkeypatch, fault):
    publication, first = publish(source, tmp_path)
    _, second = publish(source, tmp_path, previous=first.checkpoint_id)
    _, third = publish(source, tmp_path, previous=second.checkpoint_id)
    path = publication / cp.HISTORY_DIR / (second.checkpoint_id + ".json")
    expected = {"wrong_id": "history_identity_changed", "wrong_study": "wrong_study",
                "cycle": "history_cycle", "count": "history_limit", "bytes": "history_limit"}[fault]
    if fault == "wrong_id":
        path.write_bytes(first.encoded())
    elif fault == "wrong_study":
        path.write_bytes(second.model_copy(update={"study_id": str(uuid4())}).encoded())
    elif fault == "cycle":
        path.write_bytes(second.model_copy(update={"previous_checkpoint_id": third.checkpoint_id}).encoded())
    elif fault == "count":
        monkeypatch.setattr(cp, "MAX_HISTORY_RECORDS", 2)
    else:
        monkeypatch.setattr(cp, "MAX_HISTORY_BYTES", 1)
    with pytest.raises(cp.CheckpointError, match=expected):
        tuple(cp.ancestors(publication, third))


def test_failed_archive_write_does_not_replace_existing_head(source, tmp_path, monkeypatch):
    publication, first = publish(source, tmp_path)
    head = publication / cp.RECORD_NAME
    original_head = head.read_bytes()
    original_payload = snapshot(publication / cp.DATA_DIR / first.checkpoint_id)
    original = cp._write_new

    def fail(path, data):
        if path.parent.name == cp.HISTORY_DIR and path.name != first.checkpoint_id + ".json":
            raise OSError("synthetic archive refusal")
        return original(path, data)

    monkeypatch.setattr(cp, "_write_new", fail)
    with pytest.raises(OSError, match="archive refusal"):
        publish(source, tmp_path, previous=first.checkpoint_id)
    assert head.read_bytes() == original_head
    assert snapshot(publication / cp.DATA_DIR / first.checkpoint_id) == original_payload


def test_existing_archive_identity_is_never_overwritten(source, tmp_path):
    publication, first = publish(source, tmp_path)
    path = publication / cp.HISTORY_DIR / (first.checkpoint_id + ".json")
    contradiction = first.model_copy(update={"machine_name": "different meaning"}).encoded()
    path.write_bytes(contradiction)
    with pytest.raises(cp.CheckpointError, match="history_identity_changed"):
        publish(source, tmp_path, previous=first.checkpoint_id)
    assert path.read_bytes() == contradiction
    assert cp.read_record(publication / cp.RECORD_NAME) == first


def test_carry_never_deletes_a_colliding_unowned_scratch(source, tmp_path, monkeypatch):
    publication, record = publish(source, tmp_path)
    target = tmp_path / "new-publication"
    ident = uuid4()
    monkeypatch.setattr(cp, "uuid4", lambda: ident)
    collision = target / "temp" / ("checkpoint-carry-" + str(ident))
    collision.mkdir(parents=True)
    marker = collision / "unrelated.txt"
    marker.write_text("preserve")
    with pytest.raises(FileExistsError):
        cp.carry_latest(publication, target, expected_study_id=record.study_id,
                        required_paths=frozenset({".bristlenose/bristlenose.db"}),
                        protected_root=publication)
    assert marker.read_text() == "preserve"


def test_history_walk_has_an_overall_read_deadline(source, tmp_path, monkeypatch):
    import time

    publication, first = publish(source, tmp_path)
    _, second = publish(source, tmp_path, previous=first.checkpoint_id)
    original = cp.read_record

    def delayed(path, **kwargs):
        time.sleep(0.025)
        return original(path, **kwargs)

    monkeypatch.setattr(cp, "read_record", delayed)
    with pytest.raises(cp.CheckpointError, match="read_timeout"):
        tuple(cp.ancestors(publication, second, timeout=0.01))


def test_blocked_read_metadata_times_out_without_late_side_effects(source, tmp_path, monkeypatch):
    import time
    from pathlib import Path

    publication, record = publish(source, tmp_path)
    entered, release, finished = threading.Event(), threading.Event(), threading.Event()
    original = Path.lstat
    selected = publication / cp.HISTORY_DIR / (record.checkpoint_id + ".json")

    def blocked(path, *args, **kwargs):
        if path == selected:
            entered.set()
            assert release.wait(3)
            finished.set()
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, "lstat", blocked)
    before = time.monotonic()
    try:
        with pytest.raises(cp.CheckpointError, match="read_timeout"):
            cp.read_record(selected, timeout=0.03)
        assert entered.is_set()
        assert time.monotonic() - before < 1
    finally:
        release.set()
        assert finished.wait(2)


def test_blocked_ancestor_path_metadata_respects_walk_deadline(source, tmp_path, monkeypatch):
    from pathlib import Path

    publication, first = publish(source, tmp_path)
    _, second = publish(source, tmp_path, previous=first.checkpoint_id)
    entered, release, finished = threading.Event(), threading.Event(), threading.Event()
    original = Path.lstat
    selected = publication / cp.HISTORY_DIR / (first.checkpoint_id + ".json")

    def blocked(path, *args, **kwargs):
        if path == selected:
            entered.set()
            assert release.wait(3)
            finished.set()
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, "lstat", blocked)
    try:
        with pytest.raises(cp.CheckpointError, match="read_timeout"):
            tuple(cp.ancestors(publication, second, timeout=0.03))
        assert entered.is_set()
    finally:
        release.set()
        assert finished.wait(2)


def test_predecessor_arriving_inside_commit_guard_is_preserved(source, tmp_path):
    from contextlib import contextmanager

    publication, a = publish(source, tmp_path)
    _, b = publish(source, tmp_path, previous=a.checkpoint_id)
    cp._replace_record(publication / cp.RECORD_NAME, a)

    @contextmanager
    def changed_at_guard():
        cp._replace_record(publication / cp.RECORD_NAME, b)
        yield

    with pytest.raises(cp.CheckpointError, match="predecessor_changed"):
        cp.publish(source[0], publication, study_id=source[1], machine_id="synthetic",
                   database=".bristlenose/bristlenose.db", reports=("transcripts-raw/s1.txt",),
                   completed_at="2026-10-27T10:00:00Z", previous_checkpoint_id=a.checkpoint_id,
                   expected_predecessor=a, commit_guard=changed_at_guard)
    assert cp.read_record(publication / cp.RECORD_NAME) == b
    assert (publication / cp.DATA_DIR / b.checkpoint_id).is_dir()
