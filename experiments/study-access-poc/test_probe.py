"""Behavioural checks for the laboratory, not a production read-only gate."""

import json
from pathlib import Path

import pytest
from probe import CandidateGate, Recorder, edited_text, replay, route_patch, run, seed_db


@pytest.fixture(scope="module")
def observed():
    source = Path(__file__).resolve().parents[2]
    schedule = json.loads(Path(__file__).with_name("replay.json").read_text(encoding="utf-8"))
    report = run(source, rows=20, repeat=2, schedule=schedule)
    return {p["name"]: p for p in report["probes"]}


def test_real_startup_is_not_read_only(observed):
    assert observed["production_startup_writes"]["changed_files"]
    assert observed["production_startup_writes"]["sql_write_statements"] > 0


def test_experiment_has_positive_and_negative_write_controls(observed):
    late = observed["delayed_patch_after_reentry"]
    assert late["baseline_late_edit_landed"] and late["candidate_rejected"]
    worker = observed["admitted_worker_after_lock"]
    assert worker["baseline_committed_after_lock"] and not worker["candidate_committed_after_lock"]
    attempts = [
        s for s in observed["external_state_replay"]["steps"] if s["input"]["op"] == "mutate"
    ]
    assert [s["candidate_accepted"] for s in attempts] == [False, False, True, False, False]


def test_wal_copy_and_media_replacement_are_real_counterexamples(observed):
    assert observed["wal_capture"]["raw_db_copy_quote"].startswith("A:")
    assert observed["wal_capture"]["sqlite_backup_quote"].startswith("B:")
    media = observed["media_range_replacement"]
    assert media["baseline_combined_bytes"] == "AAAABBBB"
    assert media["pinned_combined_bytes"] == "AAAAAAAA"


def test_every_delivery_permutation_has_only_coherent_acceptance(observed):
    sync = observed["reordered_bundle_delivery"]
    assert sync["schedules"] == 24
    assert sync["completion_only_false_ready_steps"] > 0
    assert sync["mixed_candidates_rejected"] == 72
    assert sync["complete_b_candidates"] == 24
    assert sync["corrupt_rejected"]
    assert sync["sqlite_integrity_ok_while_bundle_mixed"]


def test_same_generation_reentry_cannot_resurrect_an_old_intent(tmp_path):
    engine = seed_db(tmp_path / "same-generation.db")
    try:
        gate = CandidateGate()
        old = gate.grant()
        gate.stop()
        gate.switch("A")
        assert not gate.commit(old, lambda: route_patch(engine, "stale intent"))
        assert edited_text(engine) is None
    finally:
        engine.dispose()


def test_unvalidated_reentry_is_not_permission(tmp_path):
    report = replay(
        tmp_path,
        [
            {"op": "capture", "id": "old"},
            {"op": "switch", "generation": "B"},
            {"op": "mutate", "id": "old", "text": "late", "expect_candidate": False},
        ],
        Recorder(),
    )
    assert report["steps"][-1]["candidate_text"] is None


def test_unknown_replay_event_fails_loudly(tmp_path):
    with pytest.raises(ValueError, match="unknown operation"):
        replay(tmp_path, [{"op": "invented"}], Recorder())


def test_baseline_fixture_reproduces_foreign_restore(observed):
    recovery = observed["production_foreign_recovery"]
    # This branch deliberately starts at f1b937bba, BEFORE the main guard.
    # Green here means the counterexample is reproduced, not that it is safe.
    assert not recovery["all_files_preserved"]
    assert recovery["report_after"] == "old"
