"""Studies built to break the upgrade machinery, each asserting what perfect would be.

docs/design-schema-evolution.md promises that an old study opens in any newer build with
all its work, or is refused untouched; never half-upgraded. The other test files check
the machinery on the studies releases wrote. This one attacks it with the studies a real
disk produces anyway: damaged or odd files, special files where files should be, stray
journal files, read-only folders, a study with its database gone, a newer build's extra
fields, a researcher's hand edits. Each test states the perfect outcome. Where today falls
short, the test is a strict expected failure whose reason names the gap, so the list of
gaps is this file's ``xfail`` marks, and closing one turns it red until the mark goes.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from tests import study_corpus as sc

OLDEST = sc.fixtures()[0]
NEWEST = sc.fixtures()[-1]


_EMPTY = hashlib.sha256(b"").hexdigest()
# What the rulebook allows a refusal to leave (R9 'Today'): SQLite's empty -wal and its
# -shm, which any read of a WAL study creates, and the log, written before the check.
_ALLOWED_TRACES = ("bristlenose.db-shm", "bristlenose.log")


def _snapshot(root: Path) -> dict[str, str]:
    """Every file under ``root``, by content: what "untouched" means."""
    out = {}
    for p in sorted(root.rglob("*")):
        if p.name in _ALLOWED_TRACES or (p.name.endswith("-wal") and p.stat().st_size == 0):
            continue
        if p.is_symlink():
            out[str(p.relative_to(root))] = "link:" + os.readlink(p)
        elif p.is_file():
            out[str(p.relative_to(root))] = hashlib.sha256(p.read_bytes()).hexdigest()
    return out


def _study(tmp_path: Path, fixture: Path = NEWEST) -> tuple[Path, Path]:
    """A study folder holding an archived database; returns (project, output folder)."""
    from bristlenose.output_paths import project_output_dir

    project = tmp_path / "study"
    project.mkdir()
    sc.place(fixture, project)
    return project, project_output_dir(project)


def _open(project: Path) -> str:
    """Start a serve on the study, as the app does; say how it went."""
    from bristlenose.server.app import create_app

    try:
        create_app(project_dir=project)
    except Exception as exc:  # noqa: BLE001 — the outcome is the answer
        return f"refused: {type(exc).__name__}: {exc}"
    return "opened"


_OPEN_IN_A_CHILD = textwrap.dedent("""
    import sys
    sys.path.insert(0, sys.argv[1])
    from pathlib import Path
    from bristlenose.server.db import refuse_a_newer_study
    refuse_a_newer_study(Path(sys.argv[2]))
    print("probed")
""")


def _probe_in_a_child(out: Path, timeout: float = 20) -> str:
    """The admission probe in its own process, so a hang shows as a timeout."""
    root = Path(__file__).resolve().parent.parent
    try:
        r = subprocess.run([sys.executable, "-c", _OPEN_IN_A_CHILD, str(root), str(out)],
                           capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return "hung"
    return r.stdout.strip() or r.stderr.strip().splitlines()[-1]


# --- admission: special and odd files where a versioned file should be ------------------


def test_a_fifo_where_the_events_log_should_be_does_not_hang_the_probe(tmp_path: Path) -> None:
    _project, out = _study(tmp_path)
    os.mkfifo(out / ".bristlenose" / "pipeline-events.jsonl")
    assert _probe_in_a_child(out) == "probed"


def test_a_link_to_an_endless_device_does_not_hang_the_probe(tmp_path: Path) -> None:
    _project, out = _study(tmp_path)
    (out / ".bristlenose" / "study.json").symlink_to("/dev/zero")
    assert _probe_in_a_child(out) == "probed"


def test_a_link_loop_where_the_marker_should_be_does_not_stop_the_probe(tmp_path: Path) -> None:
    _project, out = _study(tmp_path)
    loop = out / ".bristlenose" / "study.json"
    loop.symlink_to(loop)
    assert _probe_in_a_child(out) == "probed"


def test_an_unreadable_newer_marker_is_left_alone(tmp_path: Path) -> None:
    """A marker this build can't read is neither refused for nor overwritten."""
    project, out = _study(tmp_path)
    marker = out / ".bristlenose" / "study.json"
    marker.write_text('{"schema": "2", "study_id": "not-a-uuid"}', encoding="utf-8")
    before = marker.read_bytes()
    _open(project)
    assert marker.read_bytes() == before


def test_a_newer_events_line_after_windows_line_ends_and_a_nul_is_still_seen(
        tmp_path: Path) -> None:
    from bristlenose.server.db import StudyIsNewerError, refuse_a_newer_study

    _project, out = _study(tmp_path)
    (out / ".bristlenose" / "pipeline-events.jsonl").write_bytes(
        b'{"event":"run_started","schema_version":1}\r\n\x00garbage\r\n'
        b'{"event":"run_started","schema_version":2}\r\n')
    with pytest.raises(StudyIsNewerError):
        refuse_a_newer_study(out)


def test_a_newer_registry_given_twice_in_one_file_is_refused(tmp_path: Path) -> None:
    """Duplicate keys: JSON keeps the last, and so must the probe."""
    from bristlenose.server.db import StudyIsNewerError, refuse_a_newer_study

    _project, out = _study(tmp_path)
    (out / ".bristlenose" / "sessions.json").write_text(
        '{"version": 1, "sessions": {}, "version": 4}', encoding="utf-8")
    with pytest.raises(StudyIsNewerError):
        refuse_a_newer_study(out)


def test_a_long_events_log_is_probed_quickly(tmp_path: Path) -> None:
    """A study run hundreds of times: the probe reads the whole log, so time it."""
    import time

    from bristlenose.server.db import refuse_a_newer_study

    _project, out = _study(tmp_path)
    line = json.dumps({"event": "stage_completed", "schema_version": 1,
                       "stage": "s09", "detail": "x" * 400}) + "\n"
    (out / ".bristlenose" / "pipeline-events.jsonl").write_text(line * 100_000,
                                                                 encoding="utf-8")
    started = time.monotonic()
    refuse_a_newer_study(out)
    assert time.monotonic() - started < 5, "a 45 MB events log made the probe slow"


# --- the database: files beside it, permissions, a missing or empty database -----------


@pytest.mark.xfail(strict=True, reason=(
    "gap: an empty database file in a folder that holds an analysis opens as a new, "
    "blank study (R10 'Not done yet'); perfect would refuse it untouched"))
def test_an_empty_database_beside_an_analysis_is_not_opened_as_a_new_study(
        tmp_path: Path) -> None:
    project, out = _study(tmp_path)
    db = out / ".bristlenose" / "bristlenose.db"
    db.write_bytes(b"")
    (out / ".bristlenose" / "sessions.json").write_text(json.dumps(
        {"version": 3, "sessions": {"stem:a": "s1"}, "speakers": {}, "participants_issued": 1}),
        encoding="utf-8")
    before = _snapshot(out)
    result = _open(project)
    assert result.startswith("refused") and _snapshot(out) == before, result


def test_a_write_ahead_log_from_another_database_does_not_reach_this_one(
        tmp_path: Path) -> None:
    """A stray -wal (a sync client, a copy by hand) must not be replayed into the study."""
    project, out = _study(tmp_path, OLDEST)
    db = out / ".bristlenose" / "bristlenose.db"
    before = sc.dump(db)
    other = tmp_path / "other.db"
    con = sqlite3.connect(other)
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA wal_autocheckpoint=0")
    con.execute("create table t (x)")
    con.executemany("insert into t values (?)", [(i,) for i in range(500)])
    con.commit()
    shutil.copyfile(str(other) + "-wal", str(db) + "-wal")
    con.close()
    result = _open(project)
    if result == "opened":
        after = sc.dump(db)
        assert "t" not in after, "another database's rows were replayed into the study"
        for table, rows in before.items():
            if table in after:
                assert set(rows) <= set(after[table]), f"{table} lost rows"
    else:
        assert "Traceback" not in result


def test_a_read_only_old_study_is_refused_with_one_sentence_and_left_as_it_was(
        tmp_path: Path) -> None:
    project, out = _study(tmp_path, OLDEST)
    db = out / ".bristlenose" / "bristlenose.db"
    db.chmod(0o444)
    before = _snapshot(out)
    try:
        result = _open(project)
    finally:
        db.chmod(0o644)
    assert result.startswith("refused: StudyUpgradeError"), result
    leftovers = sorted(p.name for p in db.parent.glob("pre-upgrade-from-*"))
    assert _snapshot(out) == before or leftovers == [], (result, leftovers)


def test_a_study_whose_folder_cannot_hold_a_copy_is_not_upgraded(tmp_path: Path) -> None:
    project, out = _study(tmp_path, OLDEST)
    state = out / ".bristlenose"
    revision = sc.revision(state / "bristlenose.db")
    state.chmod(0o555)
    try:
        result = _open(project)
    finally:
        state.chmod(0o755)
    assert result.startswith("refused"), result
    assert sc.revision(state / "bristlenose.db") == revision


def test_an_alembic_stamp_with_no_row_is_not_taken_for_a_new_study(tmp_path: Path) -> None:
    project, out = _study(tmp_path, NEWEST)
    db = out / ".bristlenose" / "bristlenose.db"
    before = sc.dump(db)
    con = sqlite3.connect(db)
    con.execute("delete from alembic_version")
    con.commit()
    con.close()
    result = _open(project)
    if result == "opened":
        after = sc.dump(db)
        for table, rows in before.items():
            if table != "alembic_version" and table in after:
                assert len(after[table]) >= len(rows), f"{table} lost rows"


def test_two_alembic_stamps_are_refused_untouched(tmp_path: Path) -> None:
    project, out = _study(tmp_path, NEWEST)
    db = out / ".bristlenose" / "bristlenose.db"
    sc.open_like_serve(project)
    con = sqlite3.connect(db)
    con.execute("insert into alembic_version values ('0000aaaa0000')")
    con.commit()
    con.close()
    before = _snapshot(out)
    result = _open(project)
    assert result.startswith("refused") and _snapshot(out) == before, result


# --- pre-upgrade copies: odd records and many copies ------------------------------------


def test_a_record_that_is_a_folder_keeps_its_copy_and_the_open_succeeds(
        tmp_path: Path) -> None:
    from bristlenose.server.study_format import backup_path, record_path

    project, out = _study(tmp_path)
    copy = backup_path(out / ".bristlenose" / "bristlenose.db", "005")
    copy.write_bytes(b"copy")
    record_path(copy).mkdir()
    assert _open(project) == "opened"
    assert copy.exists()


def test_many_old_copies_are_pruned_without_slowing_the_open(tmp_path: Path) -> None:
    import time

    from bristlenose.server.study_format import backup_path, record_path

    project, out = _study(tmp_path)
    sc.open_like_serve(project)  # at head first: this open must only prune
    for p in (out / ".bristlenose").glob("pre-upgrade-from-*"):
        p.unlink()
    for i in range(300):
        copy = backup_path(out / ".bristlenose" / "bristlenose.db", f"{i:03d}")
        copy.write_bytes(b"copy")
        record_path(copy).write_text(json.dumps(
            {"version": "0.1.0", "build": "x", "made_at": "2020-01-01T00:00:00+00:00"}),
            encoding="utf-8")
    started = time.monotonic()
    assert _open(project) == "opened"
    assert time.monotonic() - started < 30
    assert not list((out / ".bristlenose").glob("pre-upgrade-from-*"))


@pytest.mark.xfail(strict=True, reason=(
    "gap: a session removed while a failed run's set-aside report exists stays in that "
    "tree's copies until the set-aside is discarded or restored"))
def test_a_removed_session_leaves_no_copy_in_the_set_aside_tree(tmp_path: Path) -> None:
    from bristlenose.server.importer import _delete_pre_upgrade_copies
    from bristlenose.server.study_format import backup_path
    from bristlenose.utils.output_backup import backup_path_for

    _project, out = _study(tmp_path)
    aside = backup_path_for(out) / ".bristlenose"
    aside.mkdir(parents=True)
    copy = backup_path(aside / "bristlenose.db", "005")
    copy.write_bytes(b"holds the withdrawn interview")
    from bristlenose.server.db import create_session_factory, get_engine, sqlite_url

    engine = get_engine(sqlite_url(out / ".bristlenose" / "bristlenose.db"))
    try:
        _delete_pre_upgrade_copies(create_session_factory(engine)())
    finally:
        engine.dispose()
    assert not copy.exists()


# --- researcher work in files: hand edits and a newer build's additions -----------------


@pytest.mark.xfail(strict=True, reason=(
    "gap: people.yaml invites hand edits, and a name YAML reads as a number or a yes/no "
    "(short_name: 2024, full_name: No) makes the run's reader refuse the whole file "
    "(UnreadablePeopleFileError), while serve's importer keeps 2024 and False, not text"))
def test_a_hand_edited_name_yaml_reads_as_a_number_keeps_every_name(tmp_path: Path) -> None:
    from bristlenose.people import load_people_file
    from bristlenose.server.importer import _load_people_for_import

    out = tmp_path / "bristlenose-output"
    shutil.copytree(sc.ROOT / "tests" / "fixtures" / "file-corpus" / "people" / "v0.47.0"
                    / "bristlenose-output", out)
    path = out / "people.yaml"
    text = path.read_text(encoding="utf-8")
    text = text.replace("short_name: short_name value", "short_name: 2024", 1)
    text = text.replace("full_name: full_name value", "full_name: No", 1)
    path.write_text(text, encoding="utf-8")
    imported = _load_people_for_import(out)
    assert imported is not None
    assert (imported["p1"]["short_name"], imported["p1"]["full_name"]) == ("2024", "No")
    people = load_people_file(out)
    assert people is not None
    assert people.participants["p1"].editable.short_name == "2024"


@pytest.mark.xfail(strict=True, reason=(
    "gap: a field a newer build added to sessions.json without a version bump is dropped "
    "when an older build saves the file (R7 allows additive fields only with a bump)"))
def test_a_newer_builds_extra_field_in_the_registry_survives_an_older_save(
        tmp_path: Path) -> None:
    from bristlenose.session_registry import SessionRegistry

    out = tmp_path / "bristlenose-output"
    state = out / ".bristlenose"
    state.mkdir(parents=True)
    (state / "sessions.json").write_text(json.dumps({
        "version": 3, "sessions": {"stem:a": "s1"}, "speakers": {"s1": {"A": "p1"}},
        "participants_issued": 1, "from_a_newer_build": {"s1": "kept?"}}), encoding="utf-8")
    SessionRegistry.load(out).save()
    saved = json.loads((state / "sessions.json").read_text(encoding="utf-8"))
    assert saved.get("from_a_newer_build") == {"s1": "kept?"}


# --- size --------------------------------------------------------------------------------


def test_a_large_old_study_upgrades_with_every_quote_in_reasonable_time(tmp_path: Path) -> None:
    """20,000 quotes, about a hundred interviews' worth, from the oldest format."""
    import time

    project, out = _study(tmp_path, OLDEST)
    db = out / ".bristlenose" / "bristlenose.db"
    con = sqlite3.connect(db)
    cols = [r[1] for r in con.execute("pragma table_info(quotes)") if r[1] != "id"]
    listed = ", ".join(cols)
    for _ in range(13):  # doubles the table each time
        con.execute(f"insert into quotes ({listed}) select {listed} from quotes")
    con.commit()
    count = con.execute("select count(*) from quotes").fetchone()[0]
    con.close()
    assert count >= 20_000
    started = time.monotonic()
    sc.open_like_serve(project)
    took = time.monotonic() - started
    assert sc.revision(db) == sc.head_revision()
    con = sqlite3.connect(db)
    assert con.execute("select count(*) from quotes").fetchone()[0] == count
    con.close()
    assert took < 60, f"the upgrade took {took:.0f} s"
