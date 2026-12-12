"""Pre-upgrade copies: each has a record, and goes only when the rulebook says so.

Plan step 5 of ``docs/design-schema-evolution.md`` (R10, retention; open decision 3). A
copy is deleted after a successful open when **both** hold: the build opening the study
has a higher version than the one that made the copy, and the copy is more than 90 days
old. A copy with no record is kept; a record with no copy is deleted; anything the build
can't read keeps the copy. A build that refuses the study touches nothing.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from tests import study_corpus as sc

NOW = datetime(2027, 6, 1, 12, 0, tzinfo=timezone.utc)


def _copy(state: Path, revision: str, *, version: str | None, age_days: float | None,
          record: str | None = None) -> Path:
    """A copy beside a study's database, with a record unless ``version`` is None.

    Makes the database too, a sound one, if there is none: pruning checks it first.
    """
    import sqlite3

    from bristlenose.server.study_format import backup_path, record_path

    if not (state / "bristlenose.db").exists():
        with sqlite3.connect(state / "bristlenose.db") as con:
            con.execute("create table t (x)")
        con.close()
    copy = backup_path(state / "bristlenose.db", revision)
    copy.write_bytes(b"a copy")
    if record is not None:
        record_path(copy).write_text(record, encoding="utf-8")
    elif version is not None:
        made = NOW - timedelta(days=age_days or 0)
        record_path(copy).write_text(json.dumps(
            {"version": version, "build": "abc1234", "made_at": made.isoformat()}),
            encoding="utf-8")
    return copy


# --- the decision table -----------------------------------------------------------------

_VERSIONS = {"lower": "0.48.2", "equal": "0.49.0", "higher": "0.50.0"}


@pytest.mark.parametrize("maker", list(_VERSIONS))
@pytest.mark.parametrize("age", [89.9, 90.1])
def test_a_copy_goes_only_when_a_higher_version_opens_it_after_90_days(
        tmp_path: Path, maker: str, age: float) -> None:
    from bristlenose.server.study_format import prune_copies, record_path

    copy = _copy(tmp_path, "005", version=_VERSIONS[maker], age_days=age)
    prune_copies(tmp_path / "bristlenose.db", now=NOW, version="0.49.0")
    due = maker == "lower" and age > 90
    assert copy.exists() is not due
    assert record_path(copy).exists() is not due


@pytest.mark.parametrize("record", [
    "{not json",
    "[]",
    json.dumps({"version": "0.40.0"}),  # no date
    json.dumps({"version": "0.40.0", "made_at": "last spring"}),
    json.dumps({"version": "0.40.0", "made_at": "2026-01-01T00:00:00"}),  # no zone
    json.dumps({"version": "0.40", "made_at": "2026-01-01T00:00:00+00:00"}),
    json.dumps({"version": "0.40.0.dev1", "made_at": "2026-01-01T00:00:00+00:00"}),
    json.dumps({"version": None, "made_at": "2026-01-01T00:00:00+00:00"}),
], ids=["damaged", "not-an-object", "no-date", "bad-date", "naive-date", "short-version",
        "dev-version", "null-version"])
def test_a_record_it_cannot_read_keeps_the_copy(tmp_path: Path, record: str) -> None:
    from bristlenose.server.study_format import prune_copies, record_path

    copy = _copy(tmp_path, "005", version=None, age_days=None, record=record)
    assert prune_copies(tmp_path / "bristlenose.db", now=NOW, version="0.49.0") == []
    assert copy.exists() and record_path(copy).exists()


def test_a_copy_with_no_record_is_kept(tmp_path: Path) -> None:
    """Copies made before records existed (up to this step) stay."""
    from bristlenose.server.study_format import prune_copies

    copy = _copy(tmp_path, "pre-alembic", version=None, age_days=None)
    assert prune_copies(tmp_path / "bristlenose.db", now=NOW, version="9.0.0") == []
    assert copy.exists()


def test_a_record_with_no_copy_is_left(tmp_path: Path) -> None:
    """No participant data in it, and deleting it raced a concurrent upgrade (review,
    12 Dec 2026): a pruner deleted the record of a copy about to be renamed into place,
    and that copy then had no record and was kept for ever."""
    from bristlenose.server.study_format import prune_copies, record_path

    copy = _copy(tmp_path, "005", version="0.30.0", age_days=400)
    copy.unlink()
    assert prune_copies(tmp_path / "bristlenose.db", now=NOW, version="0.49.0") == []
    assert record_path(copy).exists()


def test_a_clock_set_back_deletes_nothing(tmp_path: Path) -> None:
    from bristlenose.server.study_format import prune_copies

    copy = _copy(tmp_path, "005", version="0.40.0", age_days=-400)  # made "in the future"
    prune_copies(tmp_path / "bristlenose.db", now=NOW, version="0.49.0")
    assert copy.exists()


def test_each_copy_is_judged_on_its_own(tmp_path: Path) -> None:
    from bristlenose.server.study_format import prune_copies

    old = _copy(tmp_path, "005", version="0.30.0", age_days=400)
    recent = _copy(tmp_path, "020", version="0.48.0", age_days=10)
    bare = _copy(tmp_path, "pre-alembic", version=None, age_days=None)
    prune_copies(tmp_path / "bristlenose.db", now=NOW, version="0.49.0")
    assert (old.exists(), recent.exists(), bare.exists()) == (False, True, True)


# --- the record is made with the copy ---------------------------------------------------


def test_an_upgrade_leaves_its_copy_with_a_record_of_who_made_it(tmp_path: Path) -> None:
    from bristlenose import __version__
    from bristlenose.server.study_format import backup_path, record_path

    project = tmp_path / "study"
    project.mkdir()
    oldest = sc.fixtures()[0]
    db = sc.place(oldest, project)
    sc.open_like_serve(project)
    copy = backup_path(db, sc.revision(oldest / "bristlenose.db"))
    record = json.loads(record_path(copy).read_text(encoding="utf-8"))
    assert copy.exists()
    assert record["version"] == __version__
    assert record["build"]
    made = datetime.fromisoformat(record["made_at"])
    assert made.tzinfo is not None
    assert abs(datetime.now(timezone.utc) - made) < timedelta(minutes=5)


def test_a_record_is_in_place_before_its_copy(tmp_path: Path,
                                              monkeypatch: pytest.MonkeyPatch) -> None:
    """If putting the copy in place fails, there is no copy without a record."""
    from bristlenose.server import study_format

    tmp = tmp_path / "pre-upgrade-from-1-abcd.sqlite.partial"
    tmp.write_bytes(b"copy")
    seen: list[bool] = []
    real_replace = Path.replace

    def spy(self: Path, target: Path) -> Path:  # type: ignore[override]
        if str(target).endswith(".sqlite"):
            seen.append(study_format.record_path(Path(target)).exists())
        return real_replace(self, target)

    monkeypatch.setattr(Path, "replace", spy)
    dest = study_format.install_copy(tmp, tmp_path / "bristlenose.db", "005")
    assert seen == [True]
    assert dest.exists() and study_format.record_path(dest).exists()


# --- wiring: only an open that succeeded prunes -----------------------------------------


def test_opening_a_current_study_prunes_a_due_copy(tmp_path: Path) -> None:
    """``init_db`` ends with the pruning, on a study that needed no upgrade too."""
    from bristlenose.server.study_format import record_path

    project = tmp_path / "study"
    project.mkdir()
    db = sc.place(sc.fixtures()[-1], project)
    sc.open_like_serve(project)  # brings it to head
    due = _copy(db.parent, "005", version="0.1.0", age_days=10_000)
    sc.open_like_serve(project)
    assert not due.exists() and not record_path(due).exists()


def test_a_build_that_refuses_the_study_leaves_every_copy(tmp_path: Path) -> None:
    from bristlenose.server.db import StudyIsNewerError

    project = tmp_path / "study"
    project.mkdir()
    db = sc.place(sc.fixtures()[-1], project)
    sc.open_like_serve(project)
    due = _copy(db.parent, "005", version="0.1.0", age_days=10_000)
    con = sqlite3_connect(db)
    con.execute("update alembic_version set version_num = 'zzzz_from_the_future'")
    con.commit()
    con.close()
    with pytest.raises(StudyIsNewerError):
        sc.open_like_serve(project)
    assert due.exists()


def sqlite3_connect(path: Path):  # noqa: ANN201
    import sqlite3

    return sqlite3.connect(path)


# --- a deliberate removal ---------------------------------------------------------------


def test_delete_all_copies_leaves_no_copy_record_or_partial(tmp_path: Path) -> None:
    from bristlenose.server.study_format import delete_all_copies

    db = tmp_path / "bristlenose.db"
    db.write_bytes(b"the study")
    _copy(tmp_path, "005", version="0.49.0", age_days=1)
    _copy(tmp_path, "pre-alembic", version=None, age_days=None)
    (tmp_path / "pre-upgrade-from-77-beef.sqlite.partial").write_bytes(b"half")
    delete_all_copies(db)
    assert sorted(p.name for p in tmp_path.iterdir()) == ["bristlenose.db"]


# --- each action that removes the researcher's data takes the copies with it -------------
#
# The list (docs/design-schema-evolution.md plan step 5): (1) an import that removes a
# session a run left out; (2) a fresh start (`run --clean`, the Mac's Re-analyse), which
# discards the whole report set aside, copies included, keeping only the exports. Deleting
# the study folder takes them by itself. Codebook and name edits are not on it (open
# decision 11).


@pytest.fixture
def file_db(tmp_path: Path):  # noqa: ANN201
    from bristlenose.server.db import create_session_factory, get_engine, init_db, sqlite_url

    state = tmp_path / "state"
    state.mkdir()
    engine = get_engine(sqlite_url(state / "bristlenose.db"))
    init_db(engine)
    session = create_session_factory(engine)()
    try:
        yield session, state
    finally:
        session.close()
        engine.dispose()


def _with_copies(state: Path) -> list[Path]:
    from bristlenose.server.study_format import record_path

    recent = _copy(state, "020", version="0.49.0", age_days=1)
    bare = _copy(state, "pre-alembic", version=None, age_days=None)
    return [recent, record_path(recent), bare]


def test_an_import_that_removes_a_session_deletes_every_copy(file_db, tmp_path: Path) -> None:
    from bristlenose.server.importer import import_project
    from tests.test_serve_importer import _run_left_out
    from tests.test_session_removal_needs_a_run import _two_sessions_then_one

    db, state = file_db
    project = tmp_path / "project"
    project.mkdir()
    _two_sessions_then_one(db, project)
    copies = _with_copies(state)
    _run_left_out(db, "s2")
    import_project(db, project)
    assert not any(p.exists() for p in copies)


def test_an_import_that_removes_nothing_keeps_the_copies(file_db, tmp_path: Path) -> None:
    from bristlenose.server.importer import import_project
    from tests.test_session_removal_needs_a_run import _two_sessions_then_one

    db, state = file_db
    project = tmp_path / "project"
    project.mkdir()
    _two_sessions_then_one(db, project)
    copies = _with_copies(state)
    import_project(db, project)  # s2's files are missing, but no run removed it
    assert all(p.exists() for p in copies)


def test_an_import_that_fails_after_removing_has_already_deleted_the_copies(
        file_db, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Deleted inside the removal's transaction, so no crash after the commit can leave
    them (review, 12 Dec 2026). Rolled back, the session is still stamped, and goes at
    the next import."""
    from bristlenose.server import speaker_slots
    from bristlenose.server.importer import import_project
    from tests.test_serve_importer import _run_left_out
    from tests.test_session_removal_needs_a_run import _two_sessions_then_one

    db, state = file_db
    project = tmp_path / "project"
    project.mkdir()
    _two_sessions_then_one(db, project)
    copies = _with_copies(state)
    _run_left_out(db, "s2")

    def boom(*_a: object, **_k: object) -> None:
        raise RuntimeError("the import failed after the removal, before the commit")

    monkeypatch.setattr(speaker_slots, "renumber", boom)
    with pytest.raises(RuntimeError):
        import_project(db, project)
    db.rollback()
    assert not any(p.exists() for p in copies)
    monkeypatch.undo()
    from bristlenose.server.models import Session as SessionModel

    import_project(db, project)
    assert {s.session_id for s in db.query(SessionModel)} == {"s1"}


def test_a_fresh_start_discards_the_copies_with_the_report(tmp_path: Path) -> None:
    from bristlenose.utils import output_backup

    out = tmp_path / "bristlenose-output"
    state = out / ".bristlenose"
    state.mkdir(parents=True)
    (state / "bristlenose.db").write_bytes(b"the old study")
    _with_copies(state)
    (out / "clips").mkdir()
    (out / "clips" / "a.mp4").write_bytes(b"an export")
    backup = output_backup.stash(out)
    assert backup is not None
    (out / ".bristlenose").mkdir(parents=True)
    (out / ".bristlenose" / "bristlenose.db").write_bytes(b"the fresh analysis")
    output_backup.settle(backup, out, produced=True)
    assert not list(tmp_path.rglob("pre-upgrade-from-*")), "a copy outlived the report"
    assert list(tmp_path.rglob("a.mp4")), "the export was not carried"


# --- review fixes, 12 Dec 2026 ----------------------------------------------------------


@pytest.mark.parametrize("database", [None, b""], ids=["missing", "empty"])
def test_an_open_that_finds_no_study_keeps_every_copy(tmp_path: Path, database: bytes | None) -> None:
    """A missing or empty database beside copies is refused (R10), and the copies stay:
    nothing was opened, and they may be all that's left."""
    from bristlenose.server.db import get_engine, init_db, sqlite_url
    from bristlenose.server.study_format import NotAStudyError

    state = tmp_path / "state"
    state.mkdir()
    db = state / "bristlenose.db"
    due = _copy(state, "020", version="0.1.0", age_days=400)
    db.unlink()
    if database is not None:
        db.write_bytes(database)
    engine = get_engine(sqlite_url(db))
    try:
        with pytest.raises(NotAStudyError):
            init_db(engine)
    finally:
        engine.dispose()
    assert due.exists()


def test_a_copy_that_cannot_be_deleted_keeps_its_record(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from bristlenose.server.study_format import delete_all_copies, record_path

    copy = _copy(tmp_path, "020", version="0.49.0", age_days=1)
    real_unlink = Path.unlink

    def stuck(self: Path, missing_ok: bool = False) -> None:
        if self.suffix == ".sqlite":
            raise PermissionError("locked")
        real_unlink(self, missing_ok=missing_ok)

    monkeypatch.setattr(Path, "unlink", stuck)
    with pytest.raises(OSError):
        delete_all_copies(tmp_path / "bristlenose.db")
    assert copy.exists() and record_path(copy).exists()


def test_a_damaged_study_keeps_a_due_copy(tmp_path: Path) -> None:
    """A study whose pages fail SQLite's check: no open has earned the cutover (review,
    12 Dec 2026: a damaged page under a CURRENT study reached the prune)."""
    from bristlenose.server.study_format import prune_copies

    due = _copy(tmp_path, "005", version="0.30.0", age_days=400)
    db = tmp_path / "bristlenose.db"
    data = bytearray(db.read_bytes())
    data[4096] = 0x99  # the table's page: a page type SQLite doesn't know
    db.write_bytes(bytes(data))
    assert prune_copies(db, now=NOW, version="0.49.0") == []
    assert due.exists()


def test_the_check_runs_only_when_a_copy_is_due(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """An ordinary open pays for a glob, never a read of the whole study."""
    from bristlenose.server import study_format

    _copy(tmp_path, "020", version="0.48.0", age_days=10)
    checked: list[Path] = []
    monkeypatch.setattr(study_format, "_study_is_sound", lambda p: checked.append(p) or True)
    study_format.prune_copies(tmp_path / "bristlenose.db", now=NOW, version="0.49.0")
    assert checked == []


def test_the_signs_of_a_lost_database(tmp_path: Path) -> None:
    from bristlenose.server.study_format import backup_path, signs_of_a_lost_database

    db = tmp_path / "bristlenose.db"
    assert signs_of_a_lost_database(db) == []
    Path(f"{db}-wal").write_bytes(b"")
    assert signs_of_a_lost_database(db) == [], "an empty log is what any read leaves"
    Path(f"{db}-wal").write_bytes(b"frames")
    assert signs_of_a_lost_database(db) == ["bristlenose.db-wal"]
    backup_path(db, "005").write_bytes(b"a copy")
    assert signs_of_a_lost_database(db) == ["pre-upgrade-from-005.sqlite", "bristlenose.db-wal"]
