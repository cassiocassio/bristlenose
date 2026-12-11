"""Opening a study never deletes a session because its files are missing (plan step 3).

An import rebuilt a study's sessions from the files on disk and deleted every session it
could not find, with its quotes, stars, tags and edits: a moved, unsynced or half-copied
output folder cost the researcher their work (found by a Codex attack review, 11 Dec
2026). Now a session goes only when a completed run recorded leaving it out
(``Session.removed_by_run_at``, ``bristlenose/server/removed_sessions.py``), which is
what removing a recording, or withdrawing a participant's consent, and running again
does. docs/design-schema-evolution.md, plan step 3; owner's choice of an explicit record
in the database, 11 Dec 2026.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path

import pytest
from sqlalchemy.orm import Session

from bristlenose.server.db import create_session_factory, get_engine, init_db, sqlite_url
from bristlenose.server.importer import import_project
from bristlenose.server.models import Project, Quote, QuoteState
from bristlenose.server.models import Session as SessionModel
from bristlenose.server.removed_sessions import record_this_runs_sessions
from tests.test_serve_importer import _make_quote, _run_left_out, _write_pipeline_output


@pytest.fixture
def db() -> Iterator[Session]:
    """An in-memory study, as the importer tests use."""
    engine = get_engine("sqlite://")
    init_db(engine)
    session = create_session_factory(engine)()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


def _two_sessions_then_one(db: Session, tmp_path: Path) -> int:
    """Import s1 and s2, star s2's quote, then write an output that has only s1.

    Returns the starred quote's id.
    """
    _write_pipeline_output(tmp_path, [{
        "screen_label": "Login", "description": "", "display_order": 1,
        "quotes": [_make_quote("s1", "p1", 10.0, "Login was easy"),
                   _make_quote("s2", "p2", 15.0, "Login was confusing")],
    }], [])
    import_project(db, tmp_path)
    starred = db.query(Quote).filter_by(session_id="s2").one()
    db.add(QuoteState(quote_id=starred.id, is_starred=True))
    db.commit()
    _write_pipeline_output(tmp_path, [{
        "screen_label": "Login", "description": "", "display_order": 1,
        "quotes": [_make_quote("s1", "p1", 10.0, "Login was easy")],
    }], [])
    return starred.id


def test_a_session_whose_files_went_missing_keeps_its_work(db: Session, tmp_path: Path) -> None:
    starred_id = _two_sessions_then_one(db, tmp_path)

    import_project(db, tmp_path)  # no run recorded leaving s2 out

    assert {s.session_id for s in db.query(SessionModel)} == {"s1", "s2"}
    assert db.get(Quote, starred_id) is not None
    assert db.query(QuoteState).filter_by(quote_id=starred_id).one().is_starred


def test_a_session_a_run_left_out_goes_with_its_work(db: Session, tmp_path: Path) -> None:
    starred_id = _two_sessions_then_one(db, tmp_path)

    _run_left_out(db, "s2")
    import_project(db, tmp_path)

    assert {s.session_id for s in db.query(SessionModel)} == {"s1"}
    assert db.get(Quote, starred_id) is None
    assert db.query(QuoteState).filter_by(quote_id=starred_id).count() == 0


def test_a_left_out_session_whose_files_are_still_there_stays(db: Session, tmp_path: Path) -> None:
    """A run that recorded and was stopped before pruning: the files win, nothing goes."""
    starred_id = _two_sessions_then_one(db, tmp_path)
    _run_left_out(db, "s2")
    _write_pipeline_output(tmp_path, [{
        "screen_label": "Login", "description": "", "display_order": 1,
        "quotes": [_make_quote("s1", "p1", 10.0, "Login was easy"),
                   _make_quote("s2", "p2", 15.0, "Login was confusing")],
    }], [])

    import_project(db, tmp_path)

    assert {s.session_id for s in db.query(SessionModel)} == {"s1", "s2"}
    assert db.get(Quote, starred_id) is not None


# --- The run's side: record_this_runs_sessions -------------------------------


def _study(tmp_path: Path, sessions: dict[str, datetime | None]) -> Path:
    """A study database with these sessions, each with its removed_by_run_at."""
    output = tmp_path / "bristlenose-output"
    db_file = output / ".bristlenose" / "bristlenose.db"
    db_file.parent.mkdir(parents=True)
    engine = get_engine(sqlite_url(db_file))
    init_db(engine)
    with Session(engine) as s:
        project = Project(name="p", slug="p", input_dir=".", output_dir=".")
        s.add(project)
        s.flush()
        for n, (sid, removed) in enumerate(sessions.items(), start=1):
            s.add(SessionModel(project_id=project.id, session_id=sid, session_number=n,
                                removed_by_run_at=removed))
        s.commit()
    engine.dispose()
    return output


def _stamps(output: Path) -> dict[str, bool]:
    con = sqlite3.connect(output / ".bristlenose" / "bristlenose.db")
    try:
        return {sid: removed is not None for sid, removed in
                con.execute("SELECT session_id, removed_by_run_at FROM sessions")}
    finally:
        con.close()


def test_a_run_stamps_what_it_left_out_and_clears_what_came_back(tmp_path: Path) -> None:
    output = _study(tmp_path, {"s1": None, "s2": None, "s3": datetime(2026, 12, 1)})

    assert record_this_runs_sessions(output, ["s1", "s3"])

    assert _stamps(output) == {"s1": False, "s2": True, "s3": False}


def test_no_study_database_is_nothing_to_record(tmp_path: Path) -> None:
    output = tmp_path / "bristlenose-output"
    output.mkdir()

    assert record_this_runs_sessions(output, ["s1"])
    assert not (output / ".bristlenose" / "bristlenose.db").exists()


def test_a_database_it_cannot_open_is_reported_and_left_alone(tmp_path: Path) -> None:
    output = tmp_path / "bristlenose-output"
    db_file = output / ".bristlenose" / "bristlenose.db"
    db_file.parent.mkdir(parents=True)
    db_file.write_bytes(b"not a database")

    assert not record_this_runs_sessions(output, ["s1"])
    assert db_file.read_bytes() == b"not a database"


@pytest.mark.parametrize("recorded", [True, False])
def test_a_run_prunes_only_once_it_has_recorded(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, recorded: bool,
) -> None:
    """If the record can't be written the files stay, so the import keeps the session."""
    import bristlenose.server.removed_sessions as removed_sessions
    from bristlenose.models import InputSession
    from bristlenose.pipeline import _record_and_prune

    raw = tmp_path / "transcripts-raw"
    raw.mkdir()
    (raw / "s1.txt").write_text("kept", encoding="utf-8")
    (raw / "s2.txt").write_text("left out", encoding="utf-8")
    import bristlenose.pipeline as pipeline

    monkeypatch.setattr(removed_sessions, "record_this_runs_sessions", lambda *_: recorded)
    warned: list[str] = []
    monkeypatch.setattr(pipeline, "_print_warn", lambda message, *_: warned.append(message))
    session = InputSession.model_construct(session_id="s1")

    _record_and_prune(tmp_path, [session])

    assert (raw / "s1.txt").exists()
    assert (raw / "s2.txt").exists() is not recorded
    assert bool(warned) is not recorded  # said on the terminal, not only in the log


def test_every_prune_in_the_pipeline_goes_through_the_record() -> None:
    """Pin the callers: the full run and the transcription-only run each record first.

    A prune called directly would delete a left-out session's files with no record,
    and the next import would then keep the session forever.
    """
    import ast
    import inspect

    import bristlenose.pipeline as pipeline

    tree = ast.parse(inspect.getsource(pipeline))
    prunes, records = [], []
    for fn in ast.walk(tree):
        if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for node in ast.walk(fn):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                if node.func.id == "prune_stale_session_files":
                    prunes.append(fn.name)
                elif node.func.id == "_record_and_prune":
                    records.append(fn.name)
    assert prunes == ["_record_and_prune"]
    assert sorted(records) == ["run", "run_transcription_only"]


def test_a_serve_start_keeps_a_session_whose_transcript_went_missing(tmp_path: Path) -> None:
    """Through the real startup path (create_app imports the study), on its own database
    file. The session keeps its researcher layout edit; a run's record then removes it."""
    from bristlenose.server.app import create_app
    from tests.conftest import AuthTestClient
    from tests.test_serve_moderator_identities import _TWO, _project

    def sessions() -> list[str]:
        client = AuthTestClient(create_app(project_dir=project, dev=True))
        return [s["session_id"] for s in client.get("/api/projects/1/sessions").json()["sessions"]]

    def layout_edits() -> int:
        con = sqlite3.connect(output / ".bristlenose" / "bristlenose.db")
        try:
            return con.execute("SELECT COUNT(*) FROM transcript_layout_edits").fetchone()[0]
        finally:
            con.close()

    project = _project(tmp_path, _TWO)
    output = project / "bristlenose-output"
    client = AuthTestClient(create_app(project_dir=project, dev=True))
    resp = client.post("/api/projects/1/transcripts/s2/split",
                       json={"position": 1, "token": 4, "verify": "it is good to be here."})
    assert resp.status_code == 200, resp.text
    (output / "transcripts-raw" / "s2.txt").unlink()  # not a run: a sync that hasn't finished

    assert sessions() == ["s1", "s2"]
    assert layout_edits() == 1

    assert record_this_runs_sessions(output, ["s1"])  # a run that left the recording out
    assert sessions() == ["s1"]
    assert layout_edits() == 0


def test_a_missing_session_keeps_its_hidden_quotes_too(db: Session, tmp_path: Path) -> None:
    """Hidden is not a pin: without the kept session's own exemption, a hidden quote the
    older quote files don't list went, and came back visible with the files (Fable)."""
    _write_pipeline_output(tmp_path, [{
        "screen_label": "Login", "description": "", "display_order": 1,
        "quotes": [_make_quote("s1", "p1", 10.0, "Login was easy"),
                   _make_quote("s2", "p2", 15.0, "Login was confusing")],
    }], [])
    import_project(db, tmp_path)
    hidden = db.query(Quote).filter_by(session_id="s2").one()
    db.add(QuoteState(quote_id=hidden.id, is_hidden=True))
    db.commit()
    _write_pipeline_output(tmp_path, [{
        "screen_label": "Login", "description": "", "display_order": 1,
        "quotes": [_make_quote("s1", "p1", 10.0, "Login was easy")],
    }], [])

    import_project(db, tmp_path)

    assert db.get(Quote, hidden.id) is not None
    assert db.query(QuoteState).filter_by(quote_id=hidden.id).one().is_hidden


def _behind(output: Path) -> Path:
    """Make the study look as a build before migration 030 left it."""
    db_file = output / ".bristlenose" / "bristlenose.db"
    con = sqlite3.connect(db_file)
    con.execute("ALTER TABLE sessions DROP COLUMN removed_by_run_at")
    con.execute("UPDATE alembic_version SET version_num = '029'")
    con.commit()
    con.close()
    return db_file


def _revision(db_file: Path) -> str:
    con = sqlite3.connect(db_file)
    try:
        return con.execute("SELECT version_num FROM alembic_version").fetchone()[0]
    finally:
        con.close()


def test_a_run_that_removed_nothing_leaves_an_older_study_as_it_was(tmp_path: Path) -> None:
    """Every run used to open the database and so upgrade it, locking older builds out of
    a study as a side effect of a run that changed nothing (Fable review, 11 Dec)."""
    output = _study(tmp_path, {"s1": None, "s2": None})
    db_file = _behind(output)
    before = db_file.read_bytes()

    assert record_this_runs_sessions(output, ["s1", "s2"])

    assert db_file.read_bytes() == before
    assert _revision(db_file) == "029"
    assert not list(db_file.parent.glob("pre-upgrade-from-*"))


def test_a_run_that_removed_a_session_upgrades_an_older_study_and_records_it(
    tmp_path: Path,
) -> None:
    from tests.test_migrations import MIGRATION_HEAD

    output = _study(tmp_path, {"s1": None, "s2": None})
    db_file = _behind(output)

    assert record_this_runs_sessions(output, ["s1"])

    assert _revision(db_file) == MIGRATION_HEAD
    assert _stamps(output) == {"s1": False, "s2": True}
