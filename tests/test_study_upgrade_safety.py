"""An upgrade is all or nothing, an older build touches nothing, and nothing is lost.

The corpus test (``test_study_upgrade_corpus.py``) proves every released format reaches
this build intact when nothing goes wrong. This file proves what happens when something
does (``docs/design-schema-evolution.md`` R9, R10):

- **interrupted at every statement** of the longest upgrade, by an exception and by the
  process dying outright, the study is either exactly as it was or fully upgraded, never
  between, and the next open finishes the job;
- **a study from a newer build** is refused and its files are byte-identical afterwards;
- **a file that is not a study** is refused the same way;
- **when the pre-upgrade copy cannot be made**, the upgrade does not start;
- **two processes opening one old study at once** both succeed, the study is upgraded
  once, and the copy beside it is the pre-upgrade state, not the upgraded one.
"""

from __future__ import annotations

import os
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest
from sqlalchemy import event
from sqlalchemy.engine import Engine

from bristlenose.server.study_format import StudyUpgradeError
from tests import study_corpus as sc

OLDEST = sc.fixtures()[0]  # the longest upgrade path: every migration, plus the repair


class _InjectedFailureError(RuntimeError):
    pass


def _statements_in_upgrade(tmp: Path) -> int:
    project = tmp / "count"
    project.mkdir()
    sc.place(OLDEST, project)
    n = 0

    def count(*_a, **_k) -> None:
        nonlocal n
        n += 1

    event.listen(Engine, "before_cursor_execute", count)
    try:
        sc.open_like_serve(project)
    finally:
        event.remove(Engine, "before_cursor_execute", count)
    return n


@pytest.fixture(scope="module")
def upgraded_reference(tmp_path_factory) -> dict:
    tmp = tmp_path_factory.mktemp("reference")
    project = tmp / "study"
    project.mkdir()
    db = sc.place(OLDEST, project)
    sc.open_like_serve(project)
    return sc.dump(db)


@pytest.fixture(scope="module")
def statement_count(tmp_path_factory) -> int:
    return _statements_in_upgrade(tmp_path_factory.mktemp("count"))


def test_the_upgrade_runs_enough_statements_to_be_worth_interrupting(statement_count) -> None:
    assert statement_count > 100, statement_count


@pytest.mark.parametrize("fraction", [i / 40 for i in range(40)])
def test_an_exception_at_any_statement_leaves_the_study_as_it_was(
        fraction: float, tmp_path: Path, statement_count: int, upgraded_reference) -> None:
    stop_at = max(1, int(statement_count * fraction))
    project = tmp_path / "study"
    project.mkdir()
    db = sc.place(OLDEST, project)
    before = sc.dump(db)
    rev_before = sc.revision(db)
    n = 0

    def explode(*_a, **_k) -> None:
        nonlocal n
        n += 1
        if n == stop_at:
            raise _InjectedFailureError(f"stopped at statement {n}")

    event.listen(Engine, "before_cursor_execute", explode)
    try:
        # Whatever fails, the researcher gets one sentence, never a traceback.
        with pytest.raises(StudyUpgradeError) as caught:
            sc.open_like_serve(project)
        assert isinstance(caught.value.__cause__, _InjectedFailureError)
    finally:
        event.remove(Engine, "before_cursor_execute", explode)

    assert sc.revision(db) == rev_before, f"half-stamped after a failure at statement {stop_at}"
    assert sc.dump(db) == before, f"study changed by a failed upgrade (statement {stop_at})"
    assert sc.integrity(db)[0] == "ok"

    sc.open_like_serve(project)  # the next open finishes the job
    assert sc.revision(db) == sc.head_revision()
    assert sc.without_minted(sc.dump(db)) == sc.without_minted(upgraded_reference)


_DIE = r"""
import os, sys
sys.path.insert(0, sys.argv[1])
from pathlib import Path
from sqlalchemy import event
from sqlalchemy.engine import Engine
from tests import study_corpus as sc
stop_at, n = int(sys.argv[3]), 0
def die(*a, **k):
    global n
    n += 1
    if n == stop_at:
        os._exit(9)  # no rollback, no cleanup, no atexit: as if the Mac lost power
event.listen(Engine, "before_cursor_execute", die)
sc.open_like_serve(Path(sys.argv[2]))
"""


@pytest.mark.parametrize("fraction", [0.02, 0.15, 0.4, 0.6, 0.85, 0.99])
def test_the_process_dying_mid_upgrade_leaves_the_study_recoverable(
        fraction: float, tmp_path: Path, statement_count: int, upgraded_reference) -> None:
    stop_at = max(1, int(statement_count * fraction))
    project = tmp_path / "study"
    project.mkdir()
    db = sc.place(OLDEST, project)
    before = sc.dump(db)
    r = subprocess.run([sys.executable, "-c", _DIE, str(sc.ROOT), str(project), str(stop_at)],
                       capture_output=True, text=True, timeout=120,
                       env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
    assert r.returncode == 9, f"the process did not die where intended:\n{r.stderr[-800:]}"
    # SQLite rolls a dead writer's journal back on the next connection.
    assert sc.dump(db) == before, f"a dead upgrade left the study changed (statement {stop_at})"
    sc.open_like_serve(project)
    assert sc.without_minted(sc.dump(db)) == sc.without_minted(upgraded_reference)


def _study_files(project: Path) -> dict[str, bytes]:
    root = project / "bristlenose-output" / ".bristlenose"
    return {p.name: p.read_bytes() for p in sorted(root.iterdir()) if p.is_file()}


def _make_newer(db: Path, wal: bool) -> None:
    con = sqlite3.connect(db)
    con.execute("update alembic_version set version_num = 'f00dfeedbeef'")
    con.commit()
    if wal:
        con.execute("pragma journal_mode=WAL")
    con.close()


@pytest.mark.parametrize("wal", [False, True], ids=["rollback-journal", "wal"])
def test_a_newer_study_is_refused_untouched(tmp_path: Path, wal: bool) -> None:
    from bristlenose.server.db import StudyIsNewerError

    project = tmp_path / "study"
    project.mkdir()
    db = sc.place(sc.fixtures()[-1], project)
    _make_newer(db, wal)
    before = _study_files(project)

    with pytest.raises(StudyIsNewerError):
        sc.open_like_serve(project)

    after = _study_files(project)
    # Reading a WAL database at all, even read-only, makes SQLite create its
    # shared-memory index and, if absent, an empty log. Neither holds data, and both
    # exist whenever the study is open. That is the whole allowance: the -shm, and a
    # -wal only if it is empty. Everything else, the database above all, is
    # byte-identical. (The alternative, ``immutable=1``, can miss committed data.)
    after.pop("bristlenose.db-shm", None)
    before.pop("bristlenose.db-shm", None)
    if "bristlenose.db-wal" not in before and after.get("bristlenose.db-wal") == b"":
        del after["bristlenose.db-wal"]
    assert after == before, "a refused study was changed"


def test_a_file_that_is_not_a_study_is_refused_untouched(tmp_path: Path) -> None:
    from bristlenose.server.study_format import NotAStudyError

    project = tmp_path / "study"
    project.mkdir()
    db = project / "bristlenose-output" / ".bristlenose" / "bristlenose.db"
    db.parent.mkdir(parents=True)
    con = sqlite3.connect(db)
    con.execute("create table recipes (id integer primary key, name text)")
    con.execute("insert into recipes (name) values ('soup')")
    con.commit()
    con.close()
    before = _study_files(project)
    with pytest.raises(NotAStudyError):
        sc.open_like_serve(project)
    assert _study_files(project) == before


def test_no_copy_no_upgrade(tmp_path: Path, monkeypatch) -> None:
    from bristlenose.server import study_format
    project = tmp_path / "study"
    project.mkdir()
    db = sc.place(OLDEST, project)
    before = sc.dump(db)

    def full_disk(*_a, **_k) -> None:
        raise sqlite3.OperationalError("database or disk is full")

    monkeypatch.setattr(study_format, "_backup_into", full_disk)
    with pytest.raises(StudyUpgradeError):
        sc.open_like_serve(project)
    assert sc.revision(db) == sc.revision(OLDEST / "bristlenose.db")
    assert sc.dump(db) == before
    assert not [p for p in db.parent.iterdir() if p.name.startswith(study_format.BACKUP_PREFIX)]


_OPEN = r"""
import sys
sys.path.insert(0, sys.argv[1])
from pathlib import Path
from tests import study_corpus as sc
sc.open_like_serve(Path(sys.argv[2]))
"""


def test_two_processes_opening_one_old_study_at_once(tmp_path: Path, upgraded_reference) -> None:
    from bristlenose.server.study_format import BACKUP_PREFIX, backup_path, record_path

    project = tmp_path / "study"
    project.mkdir()
    db = sc.place(OLDEST, project)
    before = sc.dump(db)
    procs = [subprocess.Popen([sys.executable, "-c", _OPEN, str(sc.ROOT), str(project)],
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
             for _ in range(4)]
    results = [p.communicate(timeout=120) for p in procs]
    for p, (_out, err) in zip(procs, results, strict=True):
        assert p.returncode == 0, err[-800:]
    assert sc.without_minted(sc.dump(db)) == sc.without_minted(upgraded_reference)
    backup = backup_path(db, sc.revision(OLDEST / "bristlenose.db"))
    assert sc.dump(backup) == before, "the copy beside the study is not its pre-upgrade state"
    copies = [p.name for p in db.parent.iterdir() if p.name.startswith(BACKUP_PREFIX)]
    assert sorted(copies) == sorted([backup.name, record_path(backup).name]), (
        f"leftover copies: {copies}")


def test_foreign_keys_are_enforced_after_an_upgrade(tmp_path: Path) -> None:
    """The connection an upgrade used goes back to the pool with enforcement on.

    Until 10 Dec 2026 it went back with foreign keys OFF whenever a migration had
    rebuilt a table: the ``PRAGMA foreign_keys=ON`` that should have restored it ran
    inside the driver's implicit transaction, where SQLite ignores it, and the serve
    then wrote through that connection unchecked.
    """
    from sqlalchemy import create_engine

    project = tmp_path / "study"
    project.mkdir()
    db = sc.place(OLDEST, project)
    from bristlenose.server.db import init_db

    engine = create_engine(f"sqlite:///{db}")
    try:
        init_db(engine)
        for _ in range(3):  # whichever pooled connection comes back
            with engine.connect() as conn:
                assert conn.exec_driver_sql("pragma foreign_keys").scalar() == 1
    finally:
        engine.dispose()


def test_an_upgrade_that_breaks_references_is_rolled_back(tmp_path: Path, monkeypatch) -> None:
    """The check before commit: a migration that orphans rows never lands.

    Foreign keys are off while migrations run (batch-mode rebuilds need it), so nothing
    stops a migration deleting a parent its children still point at. The integrity and
    foreign-key checks inside the transaction do, and the study is left as it was.
    """
    from alembic import command

    from bristlenose.server.db import StudyUpgradeCheckError

    real = command.upgrade

    def orphaning_upgrade(cfg, rev, *a, **k):  # noqa: ANN001
        real(cfg, rev, *a, **k)
        cfg.attributes["connection"].exec_driver_sql("DELETE FROM projects")

    monkeypatch.setattr(command, "upgrade", orphaning_upgrade)
    project = tmp_path / "study"
    project.mkdir()
    db = sc.place(OLDEST, project)
    before = sc.dump(db)
    with pytest.raises(StudyUpgradeError) as caught:
        sc.open_like_serve(project)
    assert isinstance(caught.value.__cause__, StudyUpgradeCheckError)
    assert sc.dump(db) == before
    assert sc.revision(db) == sc.revision(OLDEST / "bristlenose.db")


def _serve_line(project: Path, capsys: pytest.CaptureFixture[str]) -> str:
    import typer

    from bristlenose.cli import _create_admitted_app

    with pytest.raises(typer.Exit) as exit_info:
        _create_admitted_app(project, False, False)
    assert exit_info.value.exit_code == 2
    out = " ".join(capsys.readouterr().out.split())
    assert "Traceback" not in out
    return out


def test_serve_says_one_sentence_when_an_upgrade_fails(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str]) -> None:
    """What the Mac shows under "Failed to start" is this line (it shows the ✕ line)."""
    from alembic import command

    def failing_upgrade(*_a: object, **_k: object) -> None:
        raise RuntimeError("a migration bug")

    monkeypatch.setattr(command, "upgrade", failing_upgrade)
    project = tmp_path / "study"
    project.mkdir()
    db = sc.place(OLDEST, project)
    before = sc.dump(db)
    out = _serve_line(project, capsys)
    assert "couldn't update this study to this version, so it left the study as it was" in out
    assert "a migration bug" not in out
    assert sc.dump(db) == before


def test_serve_says_another_copy_has_the_study_when_it_is_locked(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str]) -> None:
    project = tmp_path / "study"
    project.mkdir()
    db = sc.place(OLDEST, project)
    from bristlenose.server import db as db_module

    real = db_module.get_engine

    def quick_engine(*a: object, **k: object):  # noqa: ANN202 — no 5 s wait in a test
        engine = real(*a, **k)
        from sqlalchemy import event as sa_event

        sa_event.listen(engine, "connect",
                        lambda conn, _r: conn.execute("PRAGMA busy_timeout=50"))
        return engine

    monkeypatch.setattr(db_module, "get_engine", quick_engine)
    holder = sqlite3.connect(db)
    holder.execute("BEGIN IMMEDIATE")  # another process mid-write
    try:
        out = _serve_line(project, capsys)
    finally:
        holder.rollback()
        holder.close()
    assert "Another copy of Bristlenose is using this study" in out


def test_serve_says_one_sentence_for_a_file_that_is_not_a_study(
        tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    project = tmp_path / "study"
    project.mkdir()
    db = sc.place(OLDEST, project)
    db.unlink()
    with sqlite3.connect(db) as conn:
        conn.execute("CREATE TABLE recipes (id INTEGER PRIMARY KEY)")
    out = _serve_line(project, capsys)
    assert "wasn't made by Bristlenose" in out


_NOT_WINDOWS = pytest.mark.skipif(sys.platform == "win32", reason="Windows file names cannot hold a ?")


@pytest.mark.parametrize("folder", ["Round #2", pytest.param("what? why", marks=_NOT_WINDOWS), "50% done"])
def test_an_old_study_in_a_folder_with_uri_characters_upgrades(tmp_path: Path, folder: str) -> None:
    """The read-only probe and the copy open the file by URI (N197's trap, 10 Dec 2026).

    Interpolated raw, a ``#`` or ``?`` in a folder name cuts the path short.
    """
    project = tmp_path / folder
    project.mkdir()
    db = sc.place(OLDEST, project)
    before = sc.dump(db)
    sc.open_like_serve(project)
    assert sc.revision(db) == sc.head_revision()
    from bristlenose.server.study_format import backup_path

    assert sc.dump(backup_path(db, sc.revision(OLDEST / "bristlenose.db"))) == before


def test_a_bare_version_stamp_from_a_newer_build_is_refused_untouched(tmp_path: Path) -> None:
    """Only ``alembic_version``, stamped with a revision this build doesn't ship."""
    from bristlenose.server.db import StudyIsNewerError

    project = tmp_path / "study"
    project.mkdir()
    db = sc.place(OLDEST, project)
    db.unlink()
    with sqlite3.connect(db) as conn:
        conn.execute("CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL)")
        conn.execute("INSERT INTO alembic_version VALUES ('f00dfeedbeef')")
    before = db.read_bytes()
    with pytest.raises(StudyIsNewerError):
        sc.open_like_serve(project)
    assert db.read_bytes() == before


def test_a_newer_build_upgrading_meanwhile_keeps_its_copy(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """This build saw an old study; a newer build upgraded it before this one got the lock.

    Under the lock this build reads a revision it doesn't know. It must refuse without
    making or keeping a copy: the copy beside the study is the newer build's, of the
    original, and replacing it with the upgraded study would lose the only way back.
    """
    from bristlenose.server import db as db_module
    from bristlenose.server.db import StudyIsNewerError
    from bristlenose.server.study_format import BACKUP_PREFIX, Probe, StudyFormat

    project = tmp_path / "study"
    project.mkdir()
    db = sc.place(OLDEST, project)
    original = sc.dump(db)
    sc.open_like_serve(project)  # the "newer build": upgrades and keeps its copy
    with sqlite3.connect(db) as conn:
        conn.execute("UPDATE alembic_version SET version_num = 'f00dfeedbeef'")
    copies_before = {p.name: p.read_bytes() for p in db.parent.iterdir()
                     if p.name.startswith(BACKUP_PREFIX)}
    study_before = sc.dump(db)
    stale = Probe(StudyFormat.PRE_ALEMBIC, None, frozenset({"projects", "quotes"}))
    monkeypatch.setattr(db_module, "probe_study", lambda _engine: stale)
    with pytest.raises(StudyIsNewerError):
        sc.open_like_serve(project)
    copies_after = {p.name: p.read_bytes() for p in db.parent.iterdir()
                    if p.name.startswith(BACKUP_PREFIX)}
    assert copies_after == copies_before
    assert sc.dump(next(db.parent / n for n in copies_before if n.endswith(".sqlite"))) == original
    assert sc.dump(db) == study_before


@pytest.mark.skipif(sys.platform == "win32", reason="Windows refuses to rename a folder with an open file")
def test_a_study_whose_folder_moved_while_opening_is_refused_untouched(tmp_path: Path) -> None:
    """A Re-analyse restore can swap the study's folder after the engine opened it.

    The serve's engine binds each connection to one folder's files, so the upgrade would
    run on the file that moved away, and its copy would be put beside the other study
    now at the path: restoring that copy there would bring back the wrong study. So the
    open is refused before anything is written, and the next open starts afresh (found
    by review, 11 Dec 2026).
    """
    from bristlenose.output_paths import project_output_dir
    from bristlenose.server.db import db_url_for_project, get_engine, run_migrations
    from bristlenose.server.study_format import StudyUpgradeError

    project = tmp_path / "study"
    project.mkdir()
    db = sc.place(OLDEST, project)
    moved_before = sc.dump(db)
    out = project_output_dir(project)
    engine = get_engine(db_url_for_project(project), study_output_dir=out)
    try:
        with engine.connect() as conn:  # bound: this tree's three files held open
            conn.exec_driver_sql("select 1")
        state = db.parent
        set_aside = state.with_name("set-aside")
        state.rename(set_aside)
        state.mkdir()
        other = sc.fixtures()[-1] / "bristlenose.db"
        (state / db.name).write_bytes(other.read_bytes())  # another study at the path
        other_before = sc.dump(db)
        with pytest.raises(StudyUpgradeError, match="moved"):
            run_migrations(engine, back_up_first=True)
    finally:
        engine.dispose()
    moved = set_aside / db.name
    assert sc.revision(moved) == sc.revision(OLDEST / "bristlenose.db")
    assert sc.dump(moved) == moved_before, "the study that moved was changed"
    assert sc.dump(db) == other_before, "the study now at the path was touched"
    leftovers = sorted(state.glob("pre-upgrade-from-*")) + sorted(set_aside.glob("pre-upgrade-from-*"))
    assert leftovers == []


def _after_the_copy(monkeypatch: pytest.MonkeyPatch, action) -> None:  # noqa: ANN001
    """Run ``action`` once, right after the first copy is made, before the lock."""
    from bristlenose.server import study_format

    real = study_format.make_copy
    done = []

    def make_copy_then_act(src, db_path):  # noqa: ANN001, ANN202
        tmp = real(src, db_path)
        if not done:
            done.append(True)
            action()
        return tmp

    monkeypatch.setattr(study_format, "make_copy", make_copy_then_act)


def test_a_write_between_the_copy_and_the_lock_is_in_the_copy(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The serve may commit a star while the copy is being made, outside the lock.

    ``PRAGMA data_version`` shows another connection committed, so the copy is made
    again: the copy beside the upgraded study is what the study held at the upgrade.
    """
    from bristlenose.server.study_format import backup_path

    project = tmp_path / "study"
    project.mkdir()
    db = sc.place(OLDEST, project)

    def a_curation_edit() -> None:
        with sqlite3.connect(db) as conn:
            conn.execute("UPDATE quote_states SET is_starred = 1 - is_starred")

    _after_the_copy(monkeypatch, a_curation_edit)
    sc.open_like_serve(project)
    copy = backup_path(db, sc.revision(OLDEST / "bristlenose.db"))
    starred = {r[0]: r[1] for r in sqlite3.connect(copy).execute(
        "select quote_id, is_starred from quote_states")}
    original = {r[0]: r[1] for r in sqlite3.connect(OLDEST / "bristlenose.db").execute(
        "select quote_id, is_starred from quote_states")}
    assert starred == {k: 1 - v for k, v in original.items()}, "the copy missed the edit"


def test_another_process_upgrading_between_the_copy_and_the_lock(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The other process upgrades and keeps its copy; this one finds nothing to do.

    Its own copy, of a study that no longer exists, must not be left beside it.
    """
    from bristlenose.server.study_format import BACKUP_PREFIX, backup_path, record_path

    project = tmp_path / "study"
    project.mkdir()
    db = sc.place(OLDEST, project)
    before = sc.dump(db)
    other = subprocess.run  # the other process: a real one, so no shared state

    def another_process_upgrades() -> None:
        r = other([sys.executable, "-c", _OPEN, str(sc.ROOT), str(project)],
                  capture_output=True, text=True, timeout=120)
        assert r.returncode == 0, r.stderr[-800:]

    _after_the_copy(monkeypatch, another_process_upgrades)
    sc.open_like_serve(project)
    copies = sorted(p.name for p in db.parent.iterdir() if p.name.startswith(BACKUP_PREFIX))
    expected = backup_path(db, sc.revision(OLDEST / "bristlenose.db"))
    assert copies == sorted([expected.name, record_path(expected).name]), copies
    assert sc.dump(expected) == before
    assert sc.revision(db) == sc.head_revision()


@pytest.mark.parametrize("newer_tree", ["study", "set-aside"])
def test_a_newer_study_is_refused_before_crash_recovery_moves_anything(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, newer_tree: str) -> None:
    """Serve start's crash recovery used to run before the database check (review, 11 Dec).

    A newer build's crashed Re-analyse is its own to recover. Whether the study's
    database or the set-aside one is newer, the older build refuses first.
    """
    from bristlenose.output_paths import project_output_dir
    from bristlenose.server.app import create_app
    from bristlenose.server.db import StudyIsNewerError
    from bristlenose.utils import output_backup

    project = tmp_path / "study"
    project.mkdir()
    db = sc.place(sc.fixtures()[-1], project)
    out = project_output_dir(project)
    set_aside = output_backup.backup_path_for(out)
    (set_aside / ".bristlenose").mkdir(parents=True)
    (set_aside / ".bristlenose" / "bristlenose.db").write_bytes(db.read_bytes())
    target = db if newer_tree == "study" else set_aside / ".bristlenose" / "bristlenose.db"
    with sqlite3.connect(target) as conn:
        conn.execute("UPDATE alembic_version SET version_num = 'f00dfeedbeef'")

    def snapshot() -> dict[str, bytes]:
        return {str(p.relative_to(tmp_path)): p.read_bytes()
                for p in sorted(tmp_path.rglob("*")) if p.is_file()}

    def must_not_run(_out: Path) -> None:
        raise AssertionError("crash recovery ran before the newer study was refused")

    from bristlenose.utils import study_startup

    # The machine-ownership check refuses this hand-made layout earlier still; out of
    # the way, so what is tested is the database check against recovery.
    monkeypatch.setattr(study_startup, "require_study_startup", lambda _out: None)
    monkeypatch.setattr(output_backup, "reclaim_after_crash", must_not_run)
    before = snapshot()
    with pytest.raises(StudyIsNewerError):
        create_app(project_dir=project)
    assert snapshot() == before


def test_a_commit_while_the_copy_is_checked_is_copied_again(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The copy's rows are compared with the study's after the backup; a commit landing
    between the two used to refuse the open as "check free space" (review, 11 Dec 2026).
    It is copied again, and the copy kept is of the study as it was upgraded."""
    from bristlenose.server import study_format

    project = tmp_path / "study"
    project.mkdir()
    db = sc.place(OLDEST, project)
    real = study_format._backup_into
    calls = []

    def backup_then_commit(src, out):  # noqa: ANN001, ANN202
        real(src, out)
        calls.append(True)
        if len(calls) == 1:
            with sqlite3.connect(db) as other:
                other.execute("DELETE FROM quote_tags WHERE rowid = "
                              "(SELECT max(rowid) FROM quote_tags)")

    monkeypatch.setattr(study_format, "_backup_into", backup_then_commit)
    sc.open_like_serve(project)
    assert len(calls) == 2, "the copy was not made again"
    assert sc.revision(db) == sc.head_revision()
    copies = sorted(db.parent.glob("pre-upgrade-from-*.sqlite"))
    assert len(copies) == 1, copies
    with sqlite3.connect(copies[0]) as conn:
        assert conn.execute("select count(*) from quote_tags").fetchone()[0] == 2


@pytest.mark.skipif(sys.platform == "win32",
                    reason="Windows has no mode bits; the copy takes the folder's access, like the database")
def test_the_copy_is_readable_only_by_its_owner(tmp_path: Path) -> None:
    """The copy holds participant names and every quote, like the database (review,
    11 Dec 2026: it was created at the umask, readable by every account)."""
    import stat

    project = tmp_path / "study"
    project.mkdir()
    db = sc.place(OLDEST, project)
    sc.open_like_serve(project)
    (copy,) = db.parent.glob("pre-upgrade-from-*.sqlite")
    assert stat.S_IMODE(copy.stat().st_mode) == 0o600


@pytest.mark.parametrize("content", [b"not a database at all" * 50, b"SQLite format 3\x00" + b"\xff" * 4000])
def test_a_damaged_database_gets_one_sentence(
        tmp_path: Path, capsys: pytest.CaptureFixture[str], content: bytes) -> None:
    """A file SQLite can't read escaped as a traceback (review, 11 Dec 2026)."""
    project = tmp_path / "study"
    project.mkdir()
    db = sc.place(OLDEST, project)
    db.write_bytes(content)
    out = _serve_line(project, capsys)
    assert "can't read this study's database" in out
    assert db.read_bytes() == content


def test_a_newer_study_is_refused_as_newer_even_with_events_this_build_cant_read(
        tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """A newer build's event kinds made the startup check refuse its studies as an
    unverifiable analysis, with no word that updating fixes it (review, 11 Dec 2026)."""
    from bristlenose.output_paths import project_output_dir

    project = tmp_path / "study"
    project.mkdir()
    db = sc.place(sc.newest_old_study(), project)
    with sqlite3.connect(db) as conn:
        conn.execute("UPDATE alembic_version SET version_num = 'f00dfeedbeef'")
    events = project_output_dir(project) / ".bristlenose" / "pipeline-events.jsonl"
    events.write_text('{"schema_version": 99, "kind": "a_kind_from_the_future"}\n',
                      encoding="utf-8")
    out = _serve_line(project, capsys)
    assert "newer Bristlenose" in out


def test_the_cli_admission_refuses_a_newer_study_as_newer(
        tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """`run`, `analyze`, `transcribe` and `serve` check a study before anything else."""
    import typer

    from bristlenose.cli import _refuse_unsafe_study
    from bristlenose.output_paths import project_output_dir

    project = tmp_path / "study"
    project.mkdir()
    db = sc.place(sc.newest_old_study(), project)
    with sqlite3.connect(db) as conn:
        conn.execute("UPDATE alembic_version SET version_num = 'f00dfeedbeef'")
    out_dir = project_output_dir(project)
    (out_dir / ".bristlenose" / "pipeline-events.jsonl").write_text(
        '{"schema_version": 99, "kind": "a_kind_from_the_future"}\n', encoding="utf-8")
    before = db.read_bytes()
    with pytest.raises(typer.Exit) as exit_info:
        _refuse_unsafe_study(out_dir)
    assert exit_info.value.exit_code == 2
    assert "newer Bristlenose" in " ".join(capsys.readouterr().out.split())
    assert db.read_bytes() == before
