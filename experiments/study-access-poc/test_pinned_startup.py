"""Integration witnesses for pinned browsing, not product read-only certification."""
import json
import subprocess
import sys
from collections import Counter
from pathlib import Path

import pytest


@pytest.fixture(scope="module")
def pinned(tmp_path_factory):
    out = tmp_path_factory.mktemp("pinned-results")
    script = Path(__file__).with_name("pinned_startup.py")
    subprocess.run([sys.executable, str(script), "--out", str(out)],
                   check=True, capture_output=True, text=True, timeout=90)
    return json.loads((out / "report.json").read_text())["scenarios"]


def test_direct_original_startup_is_refused_but_snapshot_startup_works(pinned):
    for scenario in pinned:
        assert scenario["direct_control"]["direct_startup_refused"]
        assert scenario["snapshot_initially_byte_identical"]
        assert scenario["source_unchanged_by_server_at_every_checkpoint"]
        assert scenario["snapshot_files_changed"]


def test_real_import_and_lifespan_are_exercised(pinned):
    for scenario in pinned:
        kinds = Counter(e["kind"] for e in scenario["trace"])
        assert kinds["import_started"] == kinds["import_completed"] == 1
        assert kinds["watcher_started"] == kinds["watcher_stopped"] == 1
        assert kinds["lifespan_entered"] == kinds["lifespan_exited"] == 1
        assert kinds["watcher_poll"] >= 9
        for phase in ["baseline", "source_changed", "source_absent"]:
            assert any(e["kind"] == "watcher_poll" and e["phase"] == phase
                       for e in scenario["trace"])
        sql = [e for e in scenario["trace"] if e["kind"] == "sql"]
        assert sql
        assert all("/snapshot/" in e["database"] for e in sql)
        assert any(e["verb"] in {"INSERT", "UPDATE"} for e in sql)


def test_all_reads_stay_on_a_after_b_arrives_and_original_disappears(pinned):
    for scenario in pinned:
        baseline = scenario["phases"][0]["responses"]
        assert len(baseline["sessions"]["body"]["sessions"]) == 1
        quote = baseline["quotes"]["body"]["sections"][0]["quotes"][0]
        assert quote["text"] == "A: synthetic quote"
        assert baseline["/media/synthetic.mp4"] == {"status": 206, "body": "AAAAAAAA"}
        assert baseline["/report/"] == {"status": 200, "body": "SPA"}
        assert baseline["transcripts/s1"]["body"]["segments"][0]["text"] == "A: synthetic transcript."
        tapestry_text = "A: saved researcher edit" if scenario["prepared"] else "A: synthetic quote"
        assert baseline["tapestry"]["body"]["sessions"][0]["quotes"][0]["text"] == tapestry_text
        assert scenario["phases"][1]["controller_source_observation"]["media_prefix"] == "BBBBBBBB"
        assert scenario["phases"][1]["controller_source_observation"]["quote"] == "B: synthetic quote"
        assert not scenario["phases"][2]["controller_source_observation"]["at_original_path"]
        for phase in scenario["phases"]:
            assert phase["responses"] == baseline
            assert all(v["status"] in {200, 206} for v in phase["responses"].values())
            paths = phase["stored_paths"]
            assert len(paths["projects"]) == 1
            assert "/snapshot/" in paths["projects"][0]["output"]
            assert all("/snapshot/" in p for p in paths["source_files"])


def test_saved_researcher_edit_survives_copied_database_import(pinned):
    for scenario in pinned:
        quote = scenario["phases"][0]["responses"]["quotes"]["body"]["sections"][0]["quotes"][0]
        expected = "A: saved researcher edit" if scenario["prepared"] else None
        assert quote["edited_text"] == expected


def test_copy_identity_depends_on_original_availability_limit(pinned):
    online, offline = pinned[1:]
    online_id = online["phases"][0]["stored_paths"]["projects"][0]["study_id"]
    offline_id = offline["phases"][0]["stored_paths"]["projects"][0]["study_id"]
    assert online_id != online["prepared"]["study_id"]
    assert offline_id == offline["prepared"]["study_id"]
    # No route-phase read of original bytes; online startup still reads its marker.
    for scenario in pinned:
        accesses = [e for e in scenario["trace"] if e["kind"] == "source_access"
                    and e["phase"] != "canaries"]
        assert not any(e["writing"] for e in accesses)
        assert not any(e["phase"] != "startup" for e in accesses)


def test_refusal_canaries_prove_guard_is_active(pinned):
    for scenario in pinned:
        events = scenario["trace"]
        assert {e["operation"] for e in events if e["kind"] == "canary_refused"} == {
            "open", "sqlite", "remove", "rename"}
        assert not any(e["kind"] in {"canary_failed_to_refuse", "network_refused"} for e in events)
