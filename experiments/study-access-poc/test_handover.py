"""One-person handover witnesses. No simultaneous home/office authors."""
import hashlib
import json

import pytest
from handover import Office, checkpoint, metadata, run, validate
from probe import edited_text


@pytest.fixture(scope="module")
def observed(tmp_path_factory):
    return run(tmp_path_factory.mktemp("one-person-handover"))


def test_all_delivery_orders_admit_complete_b_and_keep_b_home_edits(observed):
    schedules = observed["delivery_orders"]
    assert len(schedules) == 24
    for schedule in schedules:
        for index, step in enumerate(schedule["steps"]):
            if index < 3:
                assert not step["admitted_B"]
        assert schedule["steps"][-1]["admitted_B"]
        assert schedule["home_edit_on_admission"] == "B: home saved edit"
        assert schedule["office_edit_preserved_after_late_A"]
        assert schedule["final_version"] == "B"
        assert schedule["final_state"] == "editable"


def test_marker_first_does_not_unlock_on_old_marker_or_old_request(observed):
    case = observed["cases"]["marker_first_then_old_marker"]
    assert case["early_B"] == case["late_A"] == "waiting"
    assert not case["old_grant_during_wait"]
    assert case["complete_B"] == "editable"
    assert not case["old_A_grant_after_admission"]
    assert case["fresh_B_grant"] and case["final_edit"] == "fresh B edit"


def test_completely_unseen_newer_version_is_not_magically_detected(observed):
    case = observed["cases"]["unseen_newer_completion"]
    assert case["initial_A_was_editable"]
    assert case["state_after_B"] == "newer_version_local_edits_retained"
    assert case["active_version"] == "A"
    assert case["office_edit_retained"] == "office edit before unseen B arrives"


def test_same_synced_db_loses_edit_without_any_new_home_work(observed):
    case = observed["cases"]["manifest_then_edit_synced_database_control"]
    assert case["no_home_activity_after_handover"]
    assert case["edit_before_late_delivery"] == "office edit that should survive"
    assert case["edit_after_reopen"] == "B: home saved edit"


def test_finished_analysis_without_all_writer_stop_is_not_admitted(observed):
    assert not observed["cases"]["analysis_finished_without_writer_quiescence"]["admitted"]
    assert not observed["cases"]["partial_database"]["admitted"]
    assert not observed["clock_skew"]["clock_used_to_order"]
    assert observed["clock_skew"]["B_follows_A_by_parent"]


def test_private_workspace_refuses_reuse_instead_of_erasing_saved_work(tmp_path):
    source = checkpoint(tmp_path / "home", "A")
    office = Office(tmp_path / "office")
    try:
        office.inspect(source)
        assert office.edit(office.grant(), "saved office work")
        with pytest.raises(FileExistsError):
            Office(tmp_path / "office")
        assert edited_text(office.engine) == "saved office work"
        other = Office(tmp_path / "other")
        try:
            other.inspect(source)
            assert not other.edit(office.grant(), "old incarnation")
        finally:
            other.close()
    finally:
        office.close()


def test_invalid_metadata_and_hash_valid_invalid_sqlite_refused(tmp_path):
    source = checkpoint(tmp_path / "home", "A")
    for malformed in [None, [], 1, {"schema": True}, {"schema": 1}]:
        assert metadata({**source, "handover.json": json.dumps(malformed).encode()}) is None
    record = json.loads(source["handover.json"])
    broken = b"not sqlite"
    record["files"]["report.db"] = hashlib.sha256(broken).hexdigest()
    data = {**source, "report.db": broken, "handover.json": json.dumps(record).encode()}
    assert validate(data, tmp_path / "candidate.db") is None


def test_office_edits_make_it_back_home_in_every_return_order(observed):
    assert len(observed["return_trip_orders"]) == 24
    for schedule in observed["return_trip_orders"]:
        assert schedule["state"] == "editable"
        assert schedule["version"] == "C"
        assert schedule["returned_edit"] == "office edit for return trip"
