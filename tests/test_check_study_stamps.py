"""``scripts/check-study-stamps.py`` names every study main can no longer open.

The scan exists because four studies sat locked for ten days before anyone noticed
(docs/design-branch-studies.md). These pin that it finds such a study wherever the Mac
or ``trial-runs`` keeps it, that it never writes beside a database, and that it refuses
to run on a branch, whose code would call that branch's studies fine.
"""

from __future__ import annotations

import importlib.util
import json
import sqlite3
from pathlib import Path

import pytest

from bristlenose.server.db import known_revisions

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def scan():
    spec = importlib.util.spec_from_file_location(
        "check_study_stamps", ROOT / "scripts" / "check-study-stamps.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _study(parent: Path, name: str, stamp: str | None) -> Path:
    folder = parent / name
    bn = folder / "bristlenose-output" / ".bristlenose"
    bn.mkdir(parents=True)
    con = sqlite3.connect(bn / "bristlenose.db")
    con.execute("CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL)")
    if stamp is not None:
        con.execute("INSERT INTO alembic_version VALUES (?)", (stamp,))
    con.commit()
    con.close()
    return folder


def _run(scan, monkeypatch, capsys, *args: str) -> tuple[int, str]:
    monkeypatch.setattr(scan, "_branch", lambda: "main")
    code = scan.main(list(args))
    return code, capsys.readouterr().out


def test_a_branch_stamped_study_fails_the_scan_wherever_it_is(
        scan, tmp_path, monkeypatch, capsys) -> None:
    from bristlenose.server import released_revisions

    known, head = known_revisions()
    # The head unreleased, as it is between releases: read for real, this failed the
    # moment 0.50.0 tagged its migrations (20 Dec 2026), until the next one landed.
    monkeypatch.setattr(released_revisions, "RELEASED", frozenset(known - {head}))
    trial = tmp_path / "trial-runs"
    _study(trial, "released-study", "029")
    _study(trial, "main-only-study", head)
    _study(trial, "notebook-study", "030")          # notebook-lens's plain-numbered 030
    (trial / "never-analysed").mkdir()
    elsewhere = tmp_path / "Documents"
    _study(elsewhere, "client-study", "031")        # reached only through the sidebar
    sidebar = tmp_path / "projects.json"
    sidebar.write_text(json.dumps({"projects": [{"path": str(elsewhere / "client-study")},
                                                {"path": str(tmp_path / "gone")}]}),
                       encoding="utf-8")

    code, out = _run(scan, monkeypatch, capsys, "--trial-runs", str(trial),
                     "--sidebar", str(sidebar))

    assert code == 1
    assert "unknown to main: 2" in out
    assert "notebook-study" in out and "client-study" in out
    assert "main only: 1" in out and "released: 1" in out


def test_all_openable_passes_and_nothing_is_written_beside_a_database(
        scan, tmp_path, monkeypatch, capsys) -> None:
    trial = tmp_path / "trial-runs"
    folder = _study(trial, "fine", "029")
    bn = folder / "bristlenose-output" / ".bristlenose"
    before = sorted(p.name for p in bn.iterdir())

    code, out = _run(scan, monkeypatch, capsys, "--trial-runs", str(trial),
                     "--sidebar", str(tmp_path / "no-sidebar.json"))

    assert code == 0, out
    assert "All 1 studies open in main." in out
    assert sorted(p.name for p in bn.iterdir()) == before, "the scan wrote a -shm or -wal"


def test_a_damaged_database_is_named_not_fatal(scan, tmp_path, monkeypatch, capsys) -> None:
    trial = tmp_path / "trial-runs"
    bn = trial / "broken" / "bristlenose-output" / ".bristlenose"
    bn.mkdir(parents=True)
    (bn / "bristlenose.db").write_bytes(b"not a database at all, just bytes" * 10)

    code, out = _run(scan, monkeypatch, capsys, "--trial-runs", str(trial),
                     "--sidebar", str(tmp_path / "none.json"))

    assert code == 3, "a database it couldn't read is not a pass"
    assert "unreadable: 1" in out and "broken" in out
    assert "All " not in out


def test_on_a_branch_it_refuses_rather_than_trust_that_branchs_migrations(
        scan, tmp_path, monkeypatch, capsys) -> None:
    monkeypatch.setattr(scan, "_branch", lambda: "notebook-lens")
    code = scan.main(["--trial-runs", str(tmp_path)])
    assert code == 2
    assert "not main" in capsys.readouterr().err


@pytest.mark.parametrize("content", ["{ half a file", "[1, 2]", '{"projects": 3}'])
def test_a_sidebar_it_cant_read_fails_the_scan(scan, tmp_path, monkeypatch, capsys,
                                               content: str) -> None:
    bad = tmp_path / "projects.json"
    bad.write_text(content, encoding="utf-8")
    trial = tmp_path / "trial-runs"
    _study(trial, "fine", "029")
    code, out = _run(scan, monkeypatch, capsys, "--trial-runs", str(trial),
                     "--sidebar", str(bad))
    assert code == 3 and "unreadable: 1" in out and str(bad) in out
    assert scan.sidebar_studies(tmp_path / "missing.json") == [], "absent is fine"


def test_a_branch_clone_ahead_of_main_is_expected_not_locked(
        scan, tmp_path, monkeypatch, capsys) -> None:
    from bristlenose.server.db import BRANCH_COPY_MARKER

    clones = tmp_path / "clones"
    clone = _study(clones, "project-ikea", "a1b2c3d4e5f6")   # a branch's draft revision
    (clone / BRANCH_COPY_MARKER).write_text(f"{clone}\n", encoding="utf-8")
    real = _study(tmp_path / "Documents", "client-study", "a1b2c3d4e5f6")
    sidebar = tmp_path / "branch-projects.json"
    sidebar.write_text(json.dumps({"projects": [{"path": str(clone)}, {"path": str(real)}]}),
                       encoding="utf-8")

    code, out = _run(scan, monkeypatch, capsys, "--trial-runs", str(tmp_path / "none"),
                     "--sidebar", str(sidebar))

    assert code == 1, "a real study a branch reached must still fail the scan"
    assert "unknown to main: 1" in out and "client-study" in out
    assert "branch copy: 1" in out


def test_branch_sidebars_are_read_beside_the_shared_one(scan, tmp_path, monkeypatch) -> None:
    support = tmp_path / "Bristlenose"
    (support / "branches" / "nb-abc123").mkdir(parents=True)
    (support / "projects.json").write_text('{"projects": []}', encoding="utf-8")
    real = _study(tmp_path / "Documents", "client-study", "030")
    (support / "branches" / "nb-abc123" / "projects.json").write_text(
        json.dumps({"projects": [{"path": str(real)}]}), encoding="utf-8")
    monkeypatch.setattr(scan, "SIDEBARS", (support / "projects.json",))
    monkeypatch.setattr(scan, "_branch", lambda: "main")
    assert scan.main(["--trial-runs", str(tmp_path / "none"), "--quiet"]) == 1


def test_nested_studies_and_odd_output_names_are_found(scan, tmp_path, monkeypatch,
                                                       capsys) -> None:
    trial = tmp_path / "trial-runs"
    deep = trial / "speaker-split" / "p3-run"
    _study(deep.parent, deep.name, "030")
    odd = trial / "plato" / "output" / ".bristlenose"
    odd.mkdir(parents=True)
    con = sqlite3.connect(odd / "bristlenose.db")
    con.execute("CREATE TABLE persons (id INTEGER)")            # from before Alembic
    con.commit()
    con.close()
    code, out = _run(scan, monkeypatch, capsys, "--trial-runs", str(trial),
                     "--sidebar", str(tmp_path / "none.json"))
    assert code == 1 and "p3-run" in out
    assert "unstamped: 1" in out and "plato" in out


def test_a_stamp_still_in_the_write_ahead_log_is_seen(scan, tmp_path, monkeypatch,
                                                      capsys) -> None:
    trial = tmp_path / "trial-runs"
    folder = _study(trial, "mid-upgrade", "029")
    db = folder / "bristlenose-output" / ".bristlenose" / "bristlenose.db"
    holder = sqlite3.connect(db)
    holder.execute("PRAGMA journal_mode=WAL")
    holder.execute("PRAGMA wal_autocheckpoint=0")
    holder.execute("UPDATE alembic_version SET version_num = 'deadbeef0001'")
    holder.commit()                                 # in the log, not yet in the file
    try:
        assert (db.parent / "bristlenose.db-wal").stat().st_size > 0
        before = sorted(p.name for p in db.parent.iterdir())
        code, out = _run(scan, monkeypatch, capsys, "--trial-runs", str(trial),
                         "--sidebar", str(tmp_path / "none.json"))
        assert sorted(p.name for p in db.parent.iterdir()) == before
    finally:
        holder.close()
    assert code == 1 and "deadbeef0001" in out


def test_a_listed_study_that_isnt_there_is_not_a_pass(scan, tmp_path, monkeypatch,
                                                      capsys) -> None:
    sidebar = tmp_path / "projects.json"
    sidebar.write_text(json.dumps({"projects": [
        {"path": "/Volumes/NotMounted-bn-test-7c1/client"}]}), encoding="utf-8")
    trial = tmp_path / "trial-runs"
    _study(trial, "fine", "029")
    code, out = _run(scan, monkeypatch, capsys, "--trial-runs", str(trial),
                     "--sidebar", str(sidebar))
    assert code == 3 and "not reachable: 1" in out and "NotMounted-bn-test-7c1" in out


def test_finding_nothing_is_not_a_pass(scan, tmp_path, monkeypatch, capsys) -> None:
    code, out = _run(scan, monkeypatch, capsys, "--trial-runs", str(tmp_path / "typo"),
                     "--sidebar", str(tmp_path / "none.json"))
    assert code == 3 and "Found no study" in out
    monkeypatch.setattr(scan, "_branch", lambda: "main")
    assert scan.main(["--also", str(tmp_path / "nope")]) == 2


def test_a_copied_clone_is_a_real_study_again(scan, tmp_path, monkeypatch, capsys) -> None:
    from bristlenose.server.db import BRANCH_COPY_MARKER

    clone = _study(tmp_path / "clones", "study", "a1b2c3d4e5f6")
    (clone / BRANCH_COPY_MARKER).write_text(f"{clone}\n", encoding="utf-8")
    rescued = tmp_path / "Documents" / "study"
    rescued.parent.mkdir()
    import shutil
    shutil.copytree(clone, rescued)                  # the mark comes along, naming the clone
    sidebar = tmp_path / "projects.json"
    sidebar.write_text(json.dumps({"projects": [{"path": str(clone)}, {"path": str(rescued)}]}),
                       encoding="utf-8")
    code, out = _run(scan, monkeypatch, capsys, "--trial-runs", str(tmp_path / "none"),
                     "--sidebar", str(sidebar))
    assert code == 1
    assert "branch copy: 1" in out and "unknown to main: 1" in out
    assert str(rescued) in out
