"""A running serve stops writing once another build upgrades its study.

Two builds on one study (the Mac app and a CLI ``serve``, or an old and a new app): the
newer one upgrades the database while the older still has it open. The older build's
code writes the older schema, so every commit it attempts afterwards is refused and
rolled back (``db.guard_commits``, docs/design-schema-evolution.md plan step 2).

"The other build" is a plain sqlite3 connection that moves ``alembic_version``, the
one thing any upgrade, schema or data-only, always does.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from bristlenose.server.app import create_app
from bristlenose.server.db import (
    STUDY_CHANGED_ELSEWHERE,
    StudyChangedElsewhereError,
    get_engine,
    init_db,
    known_revisions,
    sqlite_url,
)
from bristlenose.server.models import Project
from tests.conftest import AuthTestClient

_FIXTURE_DIR = Path(__file__).parent / "fixtures" / "smoke-test" / "input"
NEWER = "f00df00df00d"


def _study(tmp_path: Path):  # type: ignore[no-untyped-def]
    db = tmp_path / "bristlenose.db"
    engine = get_engine(sqlite_url(db))
    init_db(engine)
    with Session(engine) as s:
        s.add(Project(name="kept", input_dir="in", output_dir="out"))
        s.commit()
    return engine, db


def _other_build_upgrades(db: Path, revision: str = NEWER) -> None:
    con = sqlite3.connect(db)
    try:
        con.execute("UPDATE alembic_version SET version_num = ?", (revision,))
        con.commit()
    finally:
        con.close()


def _names(db: Path) -> list[str]:
    con = sqlite3.connect(db)
    try:
        return [r[0] for r in con.execute("SELECT name FROM projects ORDER BY id")]
    finally:
        con.close()


def test_a_write_after_another_build_upgraded_is_refused_and_leaves_no_row(tmp_path) -> None:
    engine, db = _study(tmp_path)
    with Session(engine) as s:
        assert s.query(Project).count() == 1  # the session is open and has read
        _other_build_upgrades(db)  # between this session's read and its first write
        s.add(Project(name="lost", input_dir="in", output_dir="out"))
        with pytest.raises(StudyChangedElsewhereError):
            s.commit()
    assert _names(db) == ["kept"]
    engine.dispose()


def test_a_delete_only_request_is_refused_too(tmp_path) -> None:
    """A bulk ``query.delete()`` dirties no ORM object; the guard is on the connection."""
    engine, db = _study(tmp_path)
    _other_build_upgrades(db)
    with Session(engine) as s:
        s.query(Project).delete()
        with pytest.raises(StudyChangedElsewhereError):
            s.commit()
    assert _names(db) == ["kept"]
    engine.dispose()


def test_raw_sql_on_the_engine_is_refused(tmp_path) -> None:
    engine, db = _study(tmp_path)
    _other_build_upgrades(db)
    with pytest.raises(StudyChangedElsewhereError):
        with engine.begin() as c:
            c.execute(text("UPDATE projects SET name = 'renamed'"))
    assert _names(db) == ["kept"]
    engine.dispose()


def test_a_data_only_upgrade_trips_it(tmp_path) -> None:
    """No schema change, only a newer revision: the guard reads the revision, not tables."""
    engine, db = _study(tmp_path)
    con = sqlite3.connect(db)
    schema_before = con.execute("SELECT sql FROM sqlite_master ORDER BY name").fetchall()
    con.close()
    _other_build_upgrades(db)
    with Session(engine) as s:
        s.query(Project).update({"name": "renamed"})
        with pytest.raises(StudyChangedElsewhereError):
            s.commit()
    con = sqlite3.connect(db)
    assert con.execute("SELECT sql FROM sqlite_master ORDER BY name").fetchall() == schema_before
    con.close()
    assert _names(db) == ["kept"]
    engine.dispose()


def test_writes_and_reads_carry_on_while_the_study_is_at_this_builds_head(tmp_path) -> None:
    engine, db = _study(tmp_path)
    _other_build_upgrades(db, known_revisions()[1])  # an upgrade to the same head: no change
    with Session(engine) as s:
        s.add(Project(name="second", input_dir="in", output_dir="out"))
        s.commit()
    _other_build_upgrades(db)
    with Session(engine) as s:  # reading a changed study is not refused, nor is a no-op commit
        assert s.query(Project).count() == 2
        s.commit()
    assert _names(db) == ["kept", "second"]
    engine.dispose()


def test_the_api_answers_409_with_one_sentence(tmp_path) -> None:
    app = create_app(project_dir=_FIXTURE_DIR, dev=True, db_url="sqlite://")
    client = AuthTestClient(app)
    assert client.put("/api/projects/1/hidden", json={"q-p1-10": True}).status_code == 200
    engine = app.state.db_factory.kw["bind"]
    raw = engine.raw_connection()  # the other build, beneath SQLAlchemy's events
    try:
        raw.driver_connection.execute("UPDATE alembic_version SET version_num = ?", (NEWER,))
        raw.driver_connection.commit()
    finally:
        raw.close()
    res = client.put("/api/projects/1/hidden", json={})
    assert res.status_code == 409
    assert res.json() == {"detail": STUDY_CHANGED_ELSEWHERE}
    assert client.get("/api/projects/1/hidden").json() == {"q-p1-10": True}


def test_a_refused_rename_leaves_metadata_json_alone(tmp_path) -> None:
    """The rename writes metadata.json before its commit (docs/design-project-name.md),
    so it checks first: a refused rename changes no file either."""
    import shutil

    from bristlenose.output_paths import project_output_dir
    from bristlenose.server.routes.dashboard import read_pipeline_metadata

    project = tmp_path / "study"
    shutil.copytree(_FIXTURE_DIR, project, ignore=shutil.ignore_patterns("*.db", "*.db-*"))
    app = create_app(project_dir=project, dev=True, db_url="sqlite://")
    client = AuthTestClient(app)
    before = read_pipeline_metadata(project_output_dir(project)).get("project_name")
    engine = app.state.db_factory.kw["bind"]
    raw = engine.raw_connection()
    try:
        raw.driver_connection.execute("UPDATE alembic_version SET version_num = ?", (NEWER,))
        raw.driver_connection.commit()
    finally:
        raw.close()
    res = client.patch("/api/projects/1", json={"name": "A new name"})
    assert res.status_code == 409
    assert read_pipeline_metadata(project_output_dir(project)).get("project_name") == before
