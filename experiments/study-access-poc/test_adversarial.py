"""Regression witnesses for the POC's limits, NOT production safety assertions."""
import pytest
from adversarial import filesystem_probe, laboratory


@pytest.fixture(scope="module")
def limits(tmp_path_factory):
    return laboratory(tmp_path_factory.mktemp("brutal"))


def test_restart_reproduces_real_stale_patch(limits):
    assert limits["restart_accepts_previous_instance_grant"]
    assert limits["restart_real_patch_text"] == "OLD INTENT AFTER RESTART"


def test_failure_and_reentrancy_are_not_safe(limits):
    assert limits["failed_action_leaves_partial_write_and_gate_editable"]
    assert limits["reentrant_stop_deadlocks"]
    assert limits["another_process_ignores_parent_stop"]


def test_integrity_is_not_schema_or_freshness(limits):
    assert limits["hash_valid_invalid_database_accepted"]
    assert limits["sqlite_rejects_hash_valid_database"]
    assert limits["older_complete_generation_still_accepted"]
    assert limits["invalid_generation_type_accepted"]


def test_torn_manifest_rejected_but_bad_shape_raises(limits):
    assert limits["truncated_manifest_rejected"]["all"]
    assert any(v.get("exception") == "AttributeError"
               for v in limits["malformed_manifest_outcomes"])


def test_seeded_delivery_includes_accepted_regression(limits):
    storm = limits["seeded_delivery_storm"]
    assert 0 < storm["accepted"] < storm["events"]
    assert storm["accepted_regressions"] > 0


def test_real_filesystem_counterexamples_and_ownership(tmp_path):
    root = tmp_path / "owned"
    result = filesystem_probe(root)
    assert result["raw_copy"] == "A"
    assert result["backup"] == "B"
    assert result["wal_readonly_value"] == "B"
    assert result["readonly_created_sidecars"] == ["wal-copy.db-shm"]
    assert result["crash_injected_after_uncommitted_write"]
    assert result["crash_recovered_value"] == "committed"
    assert result["crash_integrity"] == "ok"
    assert result["separate_reads_mix_generations"]
    assert result["held_descriptor"] == "B" and result["new_descriptor"] == "C"
    assert not result["unexpected_immediate_readbacks"]
    assert (root / "OWNERSHIP.json").exists()
    with pytest.raises(FileExistsError):
        filesystem_probe(root)
    assert not (tmp_path / "unrelated").exists()
