"""The last-writer record (docs/design-schema-evolution.md R8, plan step 6).

A study carries which build last created or upgraded its format, so a build too old to
open it can say who made it newer. These tests hold the record's facts, when it is
written, which channel it names, and that a refusal carries them and the copy a
development build left (docs/mockups/newer-study-refusal.html, approved 12 Dec 2026).
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from tests import study_corpus as sc

OLDEST = sc.fixtures()[0]
NEWEST = sc.fixtures()[-1]


@pytest.fixture(autouse=True)
def _fresh_build_lookup():
    """Each test reads the build itself. ``build_sha`` is cached for the process, so a
    first call made under another test's environment (a ``PATH`` with no git) or on a
    loaded runner stayed "unknown" for every later test on that worker: the record
    held no build and the checkout no longer read as ``source`` (ubuntu 3.13 CI, 16 Dec
    2026)."""
    from bristlenose._build import build_sha

    build_sha.cache_clear()
    yield
    build_sha.cache_clear()


def _record(db: Path) -> dict[str, str] | None:
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        row = con.execute(
            "select version, build, head, channel, written_at from study_format").fetchall()
    finally:
        con.close()
    assert len(row) <= 1, "the record is one row"
    keys = ("version", "build", "head", "channel", "written_at")
    return dict(zip(keys, row[0], strict=True)) if row else None


def _application_id(db: Path) -> int:
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        return con.execute("pragma application_id").fetchone()[0]
    finally:
        con.close()


def _new_study(tmp_path: Path) -> Path:
    from bristlenose.server.db import get_engine, init_db, sqlite_url

    db = tmp_path / "bristlenose.db"
    engine = get_engine(sqlite_url(db))
    try:
        init_db(engine)
    finally:
        engine.dispose()
    return db


def test_the_application_id_is_one_number() -> None:
    import importlib

    from bristlenose.server.study_format import APPLICATION_ID

    migration = importlib.import_module(
        "bristlenose.server.alembic.versions.031_study_format_record")
    assert migration.APPLICATION_ID == APPLICATION_ID


def test_a_new_study_records_the_build_that_made_it(tmp_path: Path) -> None:
    from bristlenose import __version__
    from bristlenose._build import build_sha
    from bristlenose.server.study_format import APPLICATION_ID

    db = _new_study(tmp_path)
    record = _record(db)
    assert record is not None
    # A build that cannot name itself records "" (study_format.write_record), as on
    # the Windows runner when `git rev-parse` failed (CI, 18 Dec 2026).
    expected_build = "" if build_sha() == "unknown" else build_sha()
    assert (record["version"], record["build"], record["head"]) == (
        __version__, expected_build, sc.head_revision())
    assert _application_id(db) == APPLICATION_ID


def test_an_upgrade_records_the_build_that_upgraded_it(tmp_path: Path) -> None:
    from bristlenose import __version__

    project = tmp_path / "study"
    project.mkdir()
    db = sc.place(OLDEST, project)
    sc.open_like_serve(project)
    record = _record(db)
    assert record is not None and record["version"] == __version__
    assert record["head"] == sc.head_revision()


def test_opening_a_current_study_leaves_the_record_alone(tmp_path: Path) -> None:
    """The record names who last changed the format, not who last looked."""
    from bristlenose.server.db import get_engine, init_db, sqlite_url

    db = _new_study(tmp_path)
    con = sqlite3.connect(db)
    con.execute("update study_format set version = '0.0.1', build = 'earlier'")
    con.commit()
    con.close()
    engine = get_engine(sqlite_url(db))
    try:
        init_db(engine)
    finally:
        engine.dispose()
    record = _record(db)
    assert record is not None and (record["version"], record["build"]) == ("0.0.1", "earlier")


def _made_newer(tmp_path: Path, *, with_record: bool) -> tuple[Path, Path]:
    """A study as a newer build leaves it: a head this build doesn't know."""
    project = tmp_path / "study"
    project.mkdir()
    db = sc.place(NEWEST, project)
    sc.open_like_serve(project)
    con = sqlite3.connect(db)
    con.execute("update alembic_version set version_num = 'ffffffffffff'")
    if with_record:
        con.execute("update study_format set version = '0.99.0', build = 'abc1234', "
                    "head = 'ffffffffffff'")
    else:
        con.execute("drop table study_format")
    con.commit()
    con.close()
    return project, db


@pytest.mark.parametrize("entry", ["init_db", "admission"])
def test_a_refusal_carries_who_made_the_study_newer(tmp_path: Path, entry: str) -> None:
    from bristlenose.output_paths import project_output_dir
    from bristlenose.server.db import (
        StudyIsNewerError,
        get_engine,
        init_db,
        refuse_a_newer_study,
        sqlite_url,
    )

    project, db = _made_newer(tmp_path, with_record=True)
    with pytest.raises(StudyIsNewerError) as refused:
        if entry == "init_db":
            engine = get_engine(sqlite_url(db))
            try:
                init_db(engine)
            finally:
                engine.dispose()
        else:
            refuse_a_newer_study(project_output_dir(project))
    assert refused.value.last_writer is not None
    assert (refused.value.last_writer.version, refused.value.last_writer.build,
            refused.value.last_writer.head) == ("0.99.0", "abc1234", "ffffffffffff")


def test_a_newer_study_without_the_record_refuses_as_before(tmp_path: Path) -> None:
    from bristlenose.output_paths import project_output_dir
    from bristlenose.server.db import StudyIsNewerError, refuse_a_newer_study

    project, _db = _made_newer(tmp_path, with_record=False)
    with pytest.raises(StudyIsNewerError) as refused:
        refuse_a_newer_study(project_output_dir(project))
    assert refused.value.last_writer is None
    assert str(refused.value) == "This study's database is from a newer Bristlenose."


@pytest.mark.parametrize("channel", ["store", "dmg", "debug"])
def test_the_mac_channel_comes_from_the_variable_swift_sets(
        channel: str, monkeypatch: pytest.MonkeyPatch) -> None:
    from bristlenose.utils.install_channel import DESKTOP_CHANNEL_ENV, writer_channel

    monkeypatch.setenv(DESKTOP_CHANNEL_ENV, channel)
    assert writer_channel() == channel


def test_a_checkout_is_a_development_build(monkeypatch: pytest.MonkeyPatch) -> None:
    """Tests run from a git checkout with no baked build file: ``source``, never ``pip``."""
    from bristlenose.utils.install_channel import DESKTOP_CHANNEL_ENV, writer_channel

    monkeypatch.setenv(DESKTOP_CHANNEL_ENV, "made-up")
    assert writer_channel() == "source"


def test_a_checkout_stays_a_development_build_when_git_is_slow(
        monkeypatch: pytest.MonkeyPatch) -> None:
    """``git rev-parse`` timed out on a loaded machine and a checkout read as ``pip``
    (full suite and Windows CI, 18 Dec 2026): the answer comes from the tree."""
    from bristlenose import _build
    from bristlenose.utils.install_channel import DESKTOP_CHANNEL_ENV, writer_channel

    monkeypatch.delenv(DESKTOP_CHANNEL_ENV, raising=False)
    monkeypatch.setattr(_build, "_from_git", lambda: None)
    _build.build_sha.cache_clear()
    try:
        assert _build.build_sha() == "unknown"
        assert writer_channel() == "source"
    finally:
        _build.build_sha.cache_clear()


def test_an_installed_build_names_its_installer(monkeypatch: pytest.MonkeyPatch) -> None:
    from bristlenose import _build
    from bristlenose.utils import install_channel as ic

    monkeypatch.delenv(ic.DESKTOP_CHANNEL_ENV, raising=False)
    monkeypatch.setattr(_build, "_from_generated", lambda: ("abc1234", ""))
    monkeypatch.setattr("bristlenose.doctor_fixes.detect_install_method", lambda: "snap")
    assert ic.writer_channel() == "snap"
    monkeypatch.setattr("bristlenose.doctor_fixes.detect_install_method", lambda: "pip")
    monkeypatch.setattr(ic, "install_channel", lambda: "pipx")
    assert ic.writer_channel() == "pipx"


def test_the_record_names_the_channel(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from bristlenose.utils.install_channel import DESKTOP_CHANNEL_ENV

    monkeypatch.setenv(DESKTOP_CHANNEL_ENV, "dmg")
    record = _record(_new_study(tmp_path))
    assert record is not None and record["channel"] == "dmg"


def _copy(db: Path, name: str, build: str, made_at: str) -> Path:
    import json

    copy = db.parent / f"pre-upgrade-from-{name}.sqlite"
    copy.write_bytes(b"")
    copy.with_suffix(".json").write_text(
        json.dumps({"version": "0.50.0", "build": build, "made_at": made_at}), encoding="utf-8")
    return copy


def test_only_a_copy_the_writer_made_is_offered(tmp_path: Path) -> None:
    from bristlenose.server.study_format import LastWriter, copy_made_by

    db = tmp_path / "bristlenose.db"
    db.write_bytes(b"")
    writer = LastWriter("0.50.0", "3f9c2a1", "ffffffffffff", "debug")
    assert copy_made_by(db, writer) is None
    _copy(db, "029", "someone-else", "2026-12-10T10:00:00+00:00")
    assert copy_made_by(db, writer) is None
    older = _copy(db, "028", "3f9c2a1", "2026-12-01T10:00:00+00:00")
    newer = _copy(db, "030", "3f9c2a1", "2026-12-11T10:00:00+00:00")
    assert copy_made_by(db, writer) == newer != older
    assert copy_made_by(db, LastWriter("0.52.0", "", "x", "store")) is None
    assert copy_made_by(db, None) is None


def test_a_development_builds_refusal_carries_its_copy(tmp_path: Path) -> None:
    from bristlenose.output_paths import project_output_dir
    from bristlenose.server.db import StudyIsNewerError, refuse_a_newer_study

    project, db = _made_newer(tmp_path, with_record=True)
    copy = _copy(db, "029", "abc1234", "2026-12-11T10:00:00+00:00")
    with pytest.raises(StudyIsNewerError) as refused:
        refuse_a_newer_study(project_output_dir(project))
    assert refused.value.copy == copy


def test_a_second_process_that_finds_the_study_upgraded_leaves_the_record(
        tmp_path: Path) -> None:
    """Two builds race to open an old study: the one that finds it already at head (it
    waited for the lock) changed nothing, so it must not claim the upgrade."""
    from bristlenose.server.db import get_engine, run_migrations, sqlite_url

    db = _new_study(tmp_path)
    con = sqlite3.connect(db)
    con.execute("update study_format set version = '0.0.1', build = 'the-winner'")
    con.commit()
    con.close()
    engine = get_engine(sqlite_url(db))
    try:
        run_migrations(engine, back_up_first=True)
    finally:
        engine.dispose()
    record = _record(db)
    assert record is not None and record["build"] == "the-winner"


def test_a_slow_status_keeps_the_build(monkeypatch: pytest.MonkeyPatch) -> None:
    """``git status`` walking a large tree on a loaded runner can outlast its timeout; the
    SHA, already read, is kept without ``-dirty`` rather than lost."""
    import subprocess

    from bristlenose import _build

    real = subprocess.run

    def run(cmd, *args, **kwargs):
        if "status" in cmd:
            raise subprocess.TimeoutExpired(cmd, kwargs.get("timeout", 0))
        return real(cmd, *args, **kwargs)

    head = real(["git", "-C", str(sc.ROOT), "rev-parse", "--short", "HEAD"],
                capture_output=True, text=True, encoding="utf-8").stdout.strip()
    monkeypatch.setattr(subprocess, "run", run)
    assert _build._from_git() == (head, "")
