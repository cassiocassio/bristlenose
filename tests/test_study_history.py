"""Real output stashing/restore/discard with immutable checkpoint continuity."""
from __future__ import annotations

import hashlib
import sqlite3
from pathlib import Path
from uuid import uuid4

import pytest

from bristlenose import study_checkpoint as cp
from bristlenose.study_inventory import publish_report
from bristlenose.study_producer import ProducerBoundary, ProducerBoundaryError
from bristlenose.utils import output_backup


def _seed(boundary, text):
    from bristlenose import study_marker
    from bristlenose.manifest import StageRecord, StageStatus, create_manifest, write_manifest
    from bristlenose.server.db import create_session_factory, get_engine, init_db, sqlite_url
    from bristlenose.server.models import Project, Quote

    out = boundary.root
    with boundary.operation():
        (out / ".bristlenose").mkdir(parents=True, exist_ok=True)
        engine = get_engine(sqlite_url(out / ".bristlenose/bristlenose.db"))
        init_db(engine)
        with create_session_factory(engine)() as db:
            db.add(Project(id=1, study_id=boundary.study_id, name="Synthetic", input_dir=str(out.parent),
                           output_dir=str(out)))
            db.flush()
            db.add(Quote(id=1, project_id=1, session_id="s1", participant_id="p1", text=text,
                         start_timecode=0, end_timecode=1, quote_type="general_context"))
            db.commit()
        engine.dispose()  # Windows also permits renaming the fixture's whole output.
        study_marker.write(out, boundary.study_id, minted_by="run")
        (out / "transcripts-raw").mkdir()
        (out / "transcripts-raw/s1.txt").write_text(text)
        manifest = create_manifest("Synthetic", "test")
        manifest.stages["render"] = StageRecord(status=StageStatus.COMPLETE,
                                               completed_at="2026-10-27T10:00:00Z")
        write_manifest(manifest, out)


@pytest.fixture()
def published(tmp_path):
    boundary = ProducerBoundary(tmp_path / "bristlenose-output", tmp_path / "private/producer.db",
                                str(uuid4()))
    _seed(boundary, "A: synthetic")
    record, seal, _ = publish_report(boundary, boundary.root / ".bristlenose", machine_id="synthetic",
                                     completed_at="2026-10-27T10:00:00Z")
    boundary.reopen(seal)
    return boundary, record


def _received(out, destination, study_id):
    return cp.stage(out / ".bristlenose", destination, expected_study_id=study_id,
                    required_paths=frozenset({".bristlenose/bristlenose.db", ".bristlenose/study.json"}),
                    protected_root=out)


def _tree(root):
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in root.rglob("*") if p.is_file()}


def test_clean_carries_published_payload_then_new_report_names_it(published, tmp_path):
    boundary, first = published
    out = boundary.root
    with boundary.operation():
        backup = output_backup.stash(out)
    assert backup is not None
    assert _received(out, tmp_path / "carried", boundary.study_id) == first
    _seed(boundary, "B: synthetic")
    second, seal, _ = publish_report(boundary, out / ".bristlenose", machine_id="synthetic",
                                     completed_at="2026-10-27T11:00:00Z",
                                     previous_checkpoint_id=first.checkpoint_id)
    assert second.previous_checkpoint_id == first.checkpoint_id
    boundary.reopen(seal)
    with boundary.operation():
        assert output_backup.settle(backup, out, produced=True) == output_backup.RestoreOutcome.REPLACED
    assert not backup.exists()
    assert _received(out, tmp_path / "new-report", boundary.study_id) == second
    with sqlite3.connect(tmp_path / "new-report/.bristlenose/bristlenose.db") as db:
        assert db.execute("SELECT text FROM quotes").fetchone()[0] == "B: synthetic"


def test_failed_fresh_run_restores_entire_original_checkpoint(published, tmp_path):
    boundary, first = published
    out = boundary.root
    original = _tree(out / ".bristlenose/checkpoints" / first.checkpoint_id)
    with boundary.operation():
        backup = output_backup.stash(out)
        (out / "partial.txt").write_text("failed new work")
        assert output_backup.restore(backup, out).report_is_back
    assert _received(out, tmp_path / "restored", boundary.study_id) == first
    assert _tree(out / ".bristlenose/checkpoints" / first.checkpoint_id) == original


@pytest.mark.parametrize("fault", ["archive", "payload_rename", "head_before", "head_after"])
def test_failed_carry_keeps_backup_and_refuses_all_cleanup(published, tmp_path, monkeypatch, fault):
    boundary, first = published
    out = boundary.root
    old_head = (out / ".bristlenose/report-checkpoint.json").read_bytes()
    backup = output_backup.backup_path_for(out)
    write = cp._write_new
    replace = cp._replace_record
    rename = Path.rename

    def fail_write(path, data):
        if fault == "archive" and path.parent.name == cp.HISTORY_DIR and path.is_relative_to(out):
            raise OSError("synthetic archive failure")
        return write(path, data)

    def fail_replace(path, record):
        if path.is_relative_to(out) and fault == "head_before":
            raise OSError("synthetic head failure")
        replace(path, record)
        if path.is_relative_to(out) and fault == "head_after":
            raise OSError("synthetic lost acknowledgement")

    def fail_rename(path, target):
        if fault == "payload_rename" and path.name.startswith("checkpoint-carry-"):
            raise OSError("synthetic payload rename failure")
        return rename(path, target)

    monkeypatch.setattr(cp, "_write_new", fail_write)
    monkeypatch.setattr(cp, "_replace_record", fail_replace)
    monkeypatch.setattr(Path, "rename", fail_rename)
    with boundary.operation() as ticket:
        with pytest.raises(OSError, match="synthetic"):
            output_backup.stash(out)
    assert backup.exists()
    assert (backup / ".bristlenose/report-checkpoint.json").read_bytes() == old_head
    for cleanup in (lambda: output_backup.discard(backup),
                    lambda: output_backup.settle(backup, out, produced=True),
                    lambda: output_backup.reclaim_stale(out)):
        with boundary.operation(ticket), pytest.raises(ProducerBoundaryError):
            cleanup()
        assert backup.exists()
    assert _received(backup, tmp_path / "safe-original", boundary.study_id) == first
    if fault == "head_after":
        assert _received(out, tmp_path / "also-committed", boundary.study_id) == first


def test_missing_head_with_checkpoint_artifacts_is_not_legacy(published):
    boundary, first = published
    out = boundary.root
    (out / ".bristlenose/report-checkpoint.json").unlink()
    with boundary.operation(), pytest.raises(cp.CheckpointError, match="checkpoint_head_missing"):
        output_backup.stash(out)
    backup = output_backup.backup_path_for(out)
    assert (backup / ".bristlenose/checkpoints" / first.checkpoint_id).exists()
    assert not (backup / output_backup._SPENT_MARKER).exists()


def test_discard_cannot_delete_a_broken_or_unrelated_current_checkpoint(published):
    boundary, first = published
    out = boundary.root
    with boundary.operation():
        backup = output_backup.stash(out)
    db_payload = out / ".bristlenose/checkpoints" / first.checkpoint_id / ".bristlenose/bristlenose.db"
    db_payload.write_bytes(b"incomplete sync delivery")
    with boundary.operation(), pytest.raises(cp.CheckpointError):
        output_backup.discard(backup)
    assert backup.exists()
    assert not (backup / output_backup._SPENT_MARKER).exists()


def test_carry_preserves_all_parent_metadata_but_only_current_payload(published, tmp_path):
    boundary, first = published
    out = boundary.root
    second, seal, _ = publish_report(boundary, out / ".bristlenose", machine_id="synthetic",
                                     completed_at="2026-10-27T11:00:00Z",
                                     previous_checkpoint_id=first.checkpoint_id)
    boundary.reopen(seal)
    with boundary.operation():
        backup = output_backup.stash(out)
    assert backup.exists()
    publication = out / ".bristlenose"
    assert {p.name for p in (publication / cp.DATA_DIR).iterdir()} == {second.checkpoint_id}
    assert tuple(cp.ancestors(publication, second)) == (second, first)
    assert _received(out, tmp_path / "latest-only", boundary.study_id) == second


def test_restore_refuses_to_delete_a_published_successor(published, tmp_path):
    boundary, first = published
    out = boundary.root
    with boundary.operation():
        backup = output_backup.stash(out)
    _seed(boundary, "B: published")
    second, seal, _ = publish_report(boundary, out / ".bristlenose", machine_id="synthetic",
                                     completed_at="2026-10-27T11:00:00Z",
                                     previous_checkpoint_id=first.checkpoint_id)
    boundary.reopen(seal)
    with boundary.operation(), pytest.raises(cp.CheckpointError, match="restore_checkpoint_conflict"):
        output_backup.restore(backup, out)
    assert backup.exists()
    assert _received(out, tmp_path / "kept-newer", boundary.study_id) == second
    assert _received(backup, tmp_path / "kept-older", boundary.study_id) == first


def test_leftover_failed_successor_survives_next_clean(published, tmp_path):
    import shutil

    boundary, first = published
    out = boundary.root
    second, seal, _ = publish_report(boundary, out / ".bristlenose", machine_id="synthetic",
                                     completed_at="2026-10-27T11:00:00Z",
                                     previous_checkpoint_id=first.checkpoint_id)
    boundary.reopen(seal)
    failed = output_backup.failed_path_for(out)
    shutil.copytree(out, failed)
    cp._replace_record(out / ".bristlenose/report-checkpoint.json", first)
    with boundary.operation(), pytest.raises(cp.CheckpointError, match="predecessor_changed"):
        output_backup.stash(out)
    assert _received(failed, tmp_path / "kept-failed-successor", boundary.study_id) == second
    assert out.exists()


def test_discard_rejects_payload_staged_from_a_different_head(published, tmp_path, monkeypatch):
    boundary, first = published
    out = boundary.root
    with boundary.operation():
        backup = output_backup.stash(out)
    unrelated = first.model_copy(update={"checkpoint_id": str(uuid4()), "previous_checkpoint_id": None})
    import shutil
    shutil.copytree(out / ".bristlenose/checkpoints" / first.checkpoint_id,
                    out / ".bristlenose/checkpoints" / unrelated.checkpoint_id)
    original = cp.stage
    switched = False

    def switch(publication, *args, **kwargs):
        nonlocal switched
        if publication == out / ".bristlenose" and not switched:
            switched = True
            cp._replace_record(publication / cp.RECORD_NAME, unrelated)
        return original(publication, *args, **kwargs)

    monkeypatch.setattr(cp, "stage", switch)
    with boundary.operation(), pytest.raises(cp.CheckpointError, match="record_changed"):
        output_backup.discard(backup)
    assert backup.exists()
    assert not (backup / output_backup._SPENT_MARKER).exists()


def test_late_restore_cannot_bypass_sealed_producer(published):
    boundary, _ = published
    out = boundary.root
    with boundary.operation() as old_ticket:
        backup = output_backup.stash(out)
    boundary.seal()
    with boundary.operation(old_ticket), pytest.raises(ProducerBoundaryError):
        output_backup.restore(backup, out)
    assert backup.exists()


def test_final_discard_revalidates_after_intervening_export_carry(published, monkeypatch):
    boundary, first = published
    out = boundary.root
    with boundary.operation():
        backup = output_backup.stash(out)
    original = output_backup.carry_exports
    changed = False

    def change(report, output):
        nonlocal changed
        if report == backup and not changed:
            changed = True
            payload = out / ".bristlenose/checkpoints" / first.checkpoint_id / "transcripts-raw/s1.txt"
            payload.write_bytes(b"Z" * len(payload.read_bytes()))
        return original(report, output)

    monkeypatch.setattr(output_backup, "carry_exports", change)
    with boundary.operation(), pytest.raises(cp.CheckpointError, match="hash_mismatch"):
        output_backup.settle(backup, out, produced=True)
    assert backup.exists()
    assert not (backup / output_backup._SPENT_MARKER).exists()


def test_failed_tree_cleanup_revalidates_after_exports(published, monkeypatch):
    boundary, first = published
    out = boundary.root
    with boundary.operation():
        backup = output_backup.stash(out)
    original = output_backup.carry_exports
    changed = False

    def change(report, output):
        nonlocal changed
        if report == backup and not changed:
            changed = True
            payload = out / ".bristlenose/checkpoints" / first.checkpoint_id / "transcripts-raw/s1.txt"
            payload.write_bytes(b"Z" * len(payload.read_bytes()))
        return original(report, output)

    monkeypatch.setattr(output_backup, "carry_exports", change)
    with boundary.operation(), boundary.write(), pytest.raises(cp.CheckpointError, match="hash_mismatch"):
        output_backup._drop_tree(backup, exports_to=out)
    assert backup.exists()
