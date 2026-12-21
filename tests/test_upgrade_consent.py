"""A .dmg beta or Debug build asks before an upgrade no release could open (plan step 6).

Owner, 12 Dec 2026: before a beta or Debug build changes a project's format in a way no
released version could open, it asks "Work on a copy of this project?" (the Mac's alert,
docs/mockups/beta-copy-before-upgrade.html). It asks only when the upgrade includes a
migration no release has shipped, never twice, and never once answered. Python stops
before writing anything; the Mac asks and starts again with the answer.
"""

from __future__ import annotations

import importlib.util
import json
import sqlite3
import sys
from pathlib import Path

import pytest
import typer

from tests import study_corpus as sc

ROOT = Path(__file__).resolve().parent.parent
NEWEST_RELEASED = sc.newest_old_study()


@pytest.fixture
def mac(monkeypatch: pytest.MonkeyPatch):  # type: ignore[no-untyped-def]
    """Set the Mac's channel the way Swift does for its sidecar.

    Also make the chain's head unreleased, as it is between releases. Reading the real
    list instead made every test here fail the moment a release tagged its migrations
    (0.50.0, 20 Dec 2026), until the next migration landed.
    """
    from bristlenose.server import released_revisions
    from bristlenose.server.db import UPGRADE_CONSENT_ENV, known_revisions
    from bristlenose.utils.install_channel import DESKTOP_CHANNEL_ENV

    monkeypatch.delenv(UPGRADE_CONSENT_ENV, raising=False)
    revisions, head = known_revisions()
    monkeypatch.setattr(released_revisions, "RELEASED", frozenset(revisions - {head}))

    def set_channel(channel: str) -> None:
        monkeypatch.setenv(DESKTOP_CHANNEL_ENV, channel)

    return set_channel


def _old_study(tmp_path: Path) -> tuple[Path, Path]:
    project = tmp_path / "study"
    project.mkdir()
    return project, sc.place(NEWEST_RELEASED, project)


def _open(db: Path) -> None:
    from bristlenose.server.db import get_engine, init_db, sqlite_url

    engine = get_engine(sqlite_url(db))
    try:
        init_db(engine)
    finally:
        engine.dispose()


def _revision(db: Path) -> str:
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        return con.execute("select version_num from alembic_version").fetchone()[0]
    finally:
        con.close()


def test_the_shipped_list_is_what_the_register_says() -> None:
    """The package carries which migrations a release shipped; the register is the truth."""
    from bristlenose.server.released_revisions import RELEASED

    spec = importlib.util.spec_from_file_location(
        "build_study_corpus", ROOT / "scripts" / "build-study-corpus.py")
    assert spec is not None and spec.loader is not None
    corpus = importlib.util.module_from_spec(spec)
    sys.modules["build_study_corpus"] = corpus
    spec.loader.exec_module(corpus)
    entries = corpus.load_register()
    assert corpus.released_module(entries) == corpus.released_module_path().read_text(
        encoding="utf-8")
    tagged = {e["revision"] for e in entries.values()
              if e["first_released"].startswith("v") or e["latest_release"].startswith("v")}
    assert tagged == RELEASED


@pytest.mark.parametrize("channel", ["dmg", "debug"])
def test_a_beta_or_debug_build_stops_before_writing(
        channel: str, mac, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    from bristlenose.server.db import StudyUpgradeNeedsConsentError

    mac(channel)
    _project, db = _old_study(tmp_path)
    before = db.read_bytes()
    with pytest.raises(StudyUpgradeNeedsConsentError):
        _open(db)
    assert db.read_bytes() == before
    assert not list(db.parent.glob("pre-upgrade-from-*")), "nothing written, not even a copy"


@pytest.mark.parametrize("channel", ["store", "source", "brew", "pipx", "uv", "pip", "snap"])
def test_every_other_build_upgrades_without_asking(
        channel: str, mac, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:  # type: ignore[no-untyped-def]
    from bristlenose.utils import install_channel as ic

    if channel in ic.DESKTOP_CHANNELS:
        mac(channel)
    else:
        monkeypatch.setattr(ic, "writer_channel", lambda: channel)
    _project, db = _old_study(tmp_path)
    _open(db)
    assert _revision(db) == sc.head_revision()


def test_the_answer_lets_it_upgrade_and_the_record_says_so(
        mac, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:  # type: ignore[no-untyped-def]
    from bristlenose.server.db import UPGRADE_CONSENT_ENV
    from bristlenose.server.study_format import read_last_writer

    mac("dmg")
    _project, db = _old_study(tmp_path)
    monkeypatch.setenv(UPGRADE_CONSENT_ENV, str(db.parent.parent))
    _open(db)
    assert _revision(db) == sc.head_revision()
    writer = read_last_writer(db)
    assert writer is not None and writer.channel == "dmg"


@pytest.mark.parametrize("given", ["1", "another"])
def test_an_answer_for_another_study_is_no_answer(
        given: str, mac, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:  # type: ignore[no-untyped-def]
    """A standby engine claims whichever study opens next, so an answer that names no
    folder, or another one, must not upgrade this study (beta-copy-flow-logic.html L1)."""
    from bristlenose.server.db import UPGRADE_CONSENT_ENV, StudyUpgradeNeedsConsentError

    mac("dmg")
    _project, db = _old_study(tmp_path)
    other = tmp_path / "other" / "bristlenose-output"
    monkeypatch.setenv(UPGRADE_CONSENT_ENV, given if given == "1" else str(other))
    before = _revision(db)
    with pytest.raises(StudyUpgradeNeedsConsentError):
        _open(db)
    assert _revision(db) == before


def test_a_work_on_a_copy_copy_never_asks_and_the_mark_answers_one_upgrade(
        mac, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    """The owner's walk, 18 Dec 2026: Work on a Copy made the copy, and opening it asked
    the same question again, because the start that opened it had lost the Mac's answer.
    The copy carries the answer itself (``UPGRADE_COPY_MARKER``), with no answer in the
    environment, and the mark goes once the upgrade it answered is done."""
    from bristlenose.server.db import UPGRADE_COPY_MARKER, is_upgrade_copy

    mac("dmg")
    _project, db = _old_study(tmp_path)
    tree = db.parent.parent
    mark = tree / UPGRADE_COPY_MARKER
    mark.write_text(f"{tree}\n", encoding="utf-8")
    assert is_upgrade_copy(tree)
    _open(db)
    assert _revision(db) == sc.head_revision()
    assert not mark.exists(), "one answer, one upgrade"


@pytest.mark.parametrize("written", ["", "elsewhere"])
def test_a_mark_naming_another_folder_is_no_answer(
        written: str, mac, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    """A copy of the copy made in Finder carries a mark naming the folder it came from: it
    is a study like any other, and asks."""
    from bristlenose.server.db import UPGRADE_COPY_MARKER, StudyUpgradeNeedsConsentError

    mac("debug")
    _project, db = _old_study(tmp_path)
    tree = db.parent.parent
    named = str(tmp_path / "the copy it came from" / "bristlenose-output") if written else ""
    (tree / UPGRADE_COPY_MARKER).write_text(named, encoding="utf-8")
    before = db.read_bytes()
    with pytest.raises(StudyUpgradeNeedsConsentError):
        _open(db)
    assert db.read_bytes() == before


def test_a_mark_from_another_day_is_no_answer(mac, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    """A mark found long after the copy was made (its first upgrade failed, or a released
    build worked in the copy first) answered another moment: a later beta asks again."""
    import os
    import time

    from bristlenose.server.db import (
        UPGRADE_COPY_MARK_LIFETIME,
        UPGRADE_COPY_MARKER,
        StudyUpgradeNeedsConsentError,
    )

    mac("dmg")
    _project, db = _old_study(tmp_path)
    tree = db.parent.parent
    mark = tree / UPGRADE_COPY_MARKER
    mark.write_text(str(tree), encoding="utf-8")
    old = time.time() - UPGRADE_COPY_MARK_LIFETIME - 60
    os.utime(mark, (old, old))
    with pytest.raises(StudyUpgradeNeedsConsentError):
        _open(db)


def test_the_mark_is_spent_even_when_the_upgrade_fails(
        mac, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:  # type: ignore[no-untyped-def]
    """It answers one attempt. Left behind by a failed upgrade, it would let a build weeks
    later upgrade the copy, with all the work done in it since, without a word (review)."""
    from bristlenose.server import db as dbmod
    from bristlenose.server.study_format import StudyUpgradeError

    mac("dmg")
    _project, db = _old_study(tmp_path)
    tree = db.parent.parent
    mark = tree / dbmod.UPGRADE_COPY_MARKER
    mark.write_text(str(tree), encoding="utf-8")
    before = _revision(db)

    def fail(engine, back_up_first: bool = False) -> None:  # type: ignore[no-untyped-def]
        raise StudyUpgradeError("failed on purpose")

    monkeypatch.setattr(dbmod, "run_migrations", fail)
    with pytest.raises(StudyUpgradeError):
        _open(db)
    assert not mark.exists()
    assert _revision(db) == before


def test_the_mark_covers_the_tree_a_crashed_run_set_aside(
        mac, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    """The answer in the environment covers the set-aside tree; the mark must too, or the
    serve's gate asks about it and the copy asks again (both reviews, 18 Dec 2026)."""
    import shutil

    from bristlenose.server.db import UPGRADE_COPY_MARKER, refuse_an_unconsented_upgrade
    from bristlenose.utils.output_backup import backup_path_for

    mac("dmg")
    _project, db = _old_study(tmp_path)
    tree = db.parent.parent
    aside = backup_path_for(tree)
    shutil.copytree(tree, aside)
    (tree / UPGRADE_COPY_MARKER).write_text(str(tree), encoding="utf-8")
    refuse_an_unconsented_upgrade(tree)   # raises if either tree would ask
    # A run on the copy set the tree aside, mark and all, then crashed before writing a
    # database of its own: the set-aside tree's mark still answers for it.
    shutil.move(str(tree / UPGRADE_COPY_MARKER), str(aside / UPGRADE_COPY_MARKER))
    shutil.rmtree(tree / ".bristlenose")
    refuse_an_unconsented_upgrade(tree)


def test_the_mac_writes_the_mark_the_engine_reads() -> None:
    """One file name in two languages: Work on a Copy writes it (Swift), the engine reads
    it. A rename on one side would bring the second question back with every test green."""
    import re

    from bristlenose.server.db import UPGRADE_COPY_MARKER

    swift = (ROOT / "desktop/Bristlenose/Bristlenose/ProjectCopy.swift").read_text(encoding="utf-8")
    found = re.search(r'static let upgradeCopyMarker = "([^"]+)"', swift)
    assert found is not None, "ProjectCopy.upgradeCopyMarker is gone"
    assert found.group(1) == UPGRADE_COPY_MARKER


def test_serve_admission_takes_the_copys_mark_too(
        mac, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    """The serve's own gate, before crash recovery (``refuse_an_unconsented_upgrade``),
    reads the same answer, or a copy would be stopped at the door it now passes."""
    from bristlenose.server.db import UPGRADE_COPY_MARKER, refuse_an_unconsented_upgrade

    mac("dmg")
    _project, db = _old_study(tmp_path)
    tree = db.parent.parent
    (tree / UPGRADE_COPY_MARKER).write_text(str(tree), encoding="utf-8")
    refuse_an_unconsented_upgrade(tree)   # raises if it would ask


def test_the_answer_covers_the_tree_a_crashed_run_set_aside(
        mac, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:  # type: ignore[no-untyped-def]
    from bristlenose.server.db import UPGRADE_CONSENT_ENV, upgrade_needs_consent
    from bristlenose.utils.output_backup import backup_path_for

    mac("dmg")
    output = tmp_path / "study" / "bristlenose-output"
    monkeypatch.setenv(UPGRADE_CONSENT_ENV, str(output))
    set_aside = backup_path_for(output) / ".bristlenose" / "bristlenose.db"
    assert upgrade_needs_consent(set_aside, "029") is False
    elsewhere = tmp_path / "x" / "bristlenose-output" / ".bristlenose" / "bristlenose.db"
    assert upgrade_needs_consent(elsewhere, "029") is True


@pytest.mark.parametrize("last", ["dmg", "debug", "source"])
def test_never_twice(last: str, mac, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    """A study a beta or development build already changed carries an unreleased format:
    asking again before the next such upgrade would protect nothing."""
    from bristlenose.server.db import upgrade_needs_consent

    mac("dmg")
    _project, db = _old_study(tmp_path)
    con = sqlite3.connect(db)
    con.execute("create table study_format (id integer primary key, version text, build text, "
                "head text, channel text, written_at text)")
    con.execute("insert into study_format values (1, '0.50.0', 'x', '029', ?, '')", (last,))
    con.commit()
    con.close()
    assert not upgrade_needs_consent(db, "029")


def test_an_upgrade_a_release_would_make_too_needs_no_question(
        mac, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:  # type: ignore[no-untyped-def]
    from bristlenose.server import released_revisions
    from bristlenose.server.db import known_revisions, upgrade_needs_consent

    mac("dmg")
    _project, db = _old_study(tmp_path)
    assert upgrade_needs_consent(db, "029")
    monkeypatch.setattr(released_revisions, "RELEASED", frozenset(known_revisions()[0]))
    assert not upgrade_needs_consent(db, "029")
    # A study from before Alembic crosses every migration, the unreleased ones included.
    monkeypatch.setattr(released_revisions, "RELEASED", frozenset({"001"}))
    assert upgrade_needs_consent(db, None)


def test_admission_asks_about_the_report_a_crashed_run_set_aside(
        mac, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    """Crash recovery would put that report back, and init_db would then upgrade it."""
    from bristlenose.output_paths import project_output_dir
    from bristlenose.server.db import StudyUpgradeNeedsConsentError, refuse_an_unconsented_upgrade
    from bristlenose.utils.output_backup import backup_path_for

    mac("debug")
    project = tmp_path / "study"
    project.mkdir()
    output = project_output_dir(project)
    aside = backup_path_for(output) / ".bristlenose" / "bristlenose.db"
    aside.parent.mkdir(parents=True)
    aside.write_bytes((NEWEST_RELEASED / "bristlenose.db").read_bytes())
    with pytest.raises(StudyUpgradeNeedsConsentError):
        refuse_an_unconsented_upgrade(output)


@pytest.mark.parametrize("door", ["serve", "run"])
def test_hosted_by_the_mac_both_doors_ask_and_exit_75(
        door: str, mac, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str]) -> None:  # type: ignore[no-untyped-def]
    from bristlenose.cli import _create_admitted_app, _refuse_unsafe_study
    from bristlenose.output_paths import project_output_dir
    from bristlenose.utils.study_startup import STUDY_STARTUP_REFUSAL_EXIT_CODE

    mac("dmg")
    monkeypatch.setenv("_BRISTLENOSE_HOSTED_BY_DESKTOP", "1")
    project, db = _old_study(tmp_path)
    before = db.read_bytes()
    with pytest.raises(typer.Exit) as exit_info:
        if door == "serve":
            _create_admitted_app(project, False, False)
        else:
            _refuse_unsafe_study(project_output_dir(project))
    assert exit_info.value.exit_code == STUDY_STARTUP_REFUSAL_EXIT_CODE
    line = next(x for x in capsys.readouterr().out.splitlines()
                if x.startswith("@study-startup-refused "))
    assert json.loads(line.removeprefix("@study-startup-refused ")) == {
        "reason": "upgrade_needs_consent"}
    assert db.read_bytes() == before


def test_the_terminal_says_how_to_answer_and_following_it_works(
        mac, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str]) -> None:  # type: ignore[no-untyped-def]
    """It said "set …=1" after the answer came to name its folder, and "1" is no answer."""
    from bristlenose.cli import _refuse_unsafe_study
    from bristlenose.output_paths import project_output_dir
    from bristlenose.server.db import UPGRADE_CONSENT_ENV

    mac("debug")
    monkeypatch.delenv("_BRISTLENOSE_HOSTED_BY_DESKTOP", raising=False)
    project, _db = _old_study(tmp_path)
    output = project_output_dir(project)
    with pytest.raises(typer.Exit) as exit_info:
        _refuse_unsafe_study(output)
    assert exit_info.value.exit_code == 2
    said = " ".join(capsys.readouterr().out.split())
    assert f"set {UPGRADE_CONSENT_ENV} to the study's bristlenose-output folder" in said
    monkeypatch.setenv(UPGRADE_CONSENT_ENV, str(output))
    _refuse_unsafe_study(output)  # no refusal: the instruction works


def test_serve_asks_before_crash_recovery_moves_anything(
        mac, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:  # type: ignore[no-untyped-def]
    """If recovery ran first, a Cancel would leave the study rearranged by a build that
    was told no (Codex review, 12 Dec 2026)."""
    from bristlenose.output_paths import project_output_dir
    from bristlenose.server.app import create_app
    from bristlenose.server.db import StudyUpgradeNeedsConsentError
    from bristlenose.utils.output_backup import backup_path_for

    mac("dmg")
    project = tmp_path / "study"
    project.mkdir()
    aside = backup_path_for(project_output_dir(project))
    db = aside / ".bristlenose" / "bristlenose.db"
    db.parent.mkdir(parents=True)
    db.write_bytes((NEWEST_RELEASED / "bristlenose.db").read_bytes())
    with pytest.raises(StudyUpgradeNeedsConsentError):
        create_app(project_dir=project)
    assert db.is_file(), "the set-aside report was moved before the question"
    assert not project_output_dir(project).exists()



def _sequential_released(monkeypatch: pytest.MonkeyPatch) -> None:
    """Pretend only the plain-numbered migrations are released, as before main's first
    random-id migration ships, so these tests don't depend on what the next release adds."""
    from bristlenose.server import released_revisions
    from bristlenose.server.db import known_revisions

    monkeypatch.setattr(released_revisions, "RELEASED",
                        frozenset(r for r in known_revisions()[0] if r.isdigit()))


def _last_written_by(db: Path, channel: str) -> None:
    con = sqlite3.connect(db)
    con.execute("create table study_format (id integer primary key, version text, build text, "
                "head text, channel text, written_at text)")
    con.execute("insert into study_format values (1, '0.50.0', 'x', '029', ?, '')", (channel,))
    con.commit()
    con.close()


@pytest.mark.parametrize("last", ["debug", "source"])
def test_a_branch_draft_asks_even_after_a_development_build(
        last: str, mac, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:  # type: ignore[no-untyped-def]
    """A study a main Debug build last wrote is no branch's copy: a branch build adding its
    draft migration must ask, or it locks the study out of main for good (the 3-8 Dec 2026
    notebook-lens studies, docs/design-branch-studies.md)."""
    from bristlenose.server import db as db_module
    from bristlenose.server.db import known_revisions, upgrade_needs_consent

    _sequential_released(monkeypatch)
    mac("debug")
    _project, db = _old_study(tmp_path)
    _last_written_by(db, last)
    _known, head = known_revisions()
    assert not upgrade_needs_consent(db, "029"), "without a draft, never twice holds"
    monkeypatch.setattr(db_module, "provisional_revisions", lambda: {head})
    assert upgrade_needs_consent(db, "029")


def test_a_study_already_at_a_draft_is_the_branchs_copy(
        mac, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:  # type: ignore[no-untyped-def]
    """From one draft to the next asks nothing: the study is already the branch's."""
    from alembic.script import ScriptDirectory

    from bristlenose.server import db as db_module
    from bristlenose.server.db import _alembic_config, known_revisions, upgrade_needs_consent

    _sequential_released(monkeypatch)
    mac("debug")
    _project, db = _old_study(tmp_path)
    _last_written_by(db, "debug")
    _known, head = known_revisions()
    before = ScriptDirectory.from_config(_alembic_config()).get_revision(head).down_revision
    assert isinstance(before, str) and not before.isdigit(), "needs two random-id revisions"
    monkeypatch.setattr(db_module, "provisional_revisions", lambda: {head, before})
    assert not upgrade_needs_consent(db, before)
    monkeypatch.setattr(db_module, "provisional_revisions", lambda: {head})
    assert upgrade_needs_consent(db, before), "at a main revision, a draft on top must ask"


def test_a_branch_clone_never_asks_and_a_copy_of_one_does(
        mac, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:  # type: ignore[no-untyped-def]
    """scripts/branch-studies.sh marks each clone with its own path. Copying a copy
    protects nothing; a clone copied elsewhere is a real study again."""
    import shutil

    from bristlenose.server import db as db_module
    from bristlenose.server.db import BRANCH_COPY_MARKER, known_revisions, upgrade_needs_consent

    _sequential_released(monkeypatch)
    mac("debug")
    project, db = _old_study(tmp_path)
    _known, head = known_revisions()
    monkeypatch.setattr(db_module, "provisional_revisions", lambda: {head})
    assert upgrade_needs_consent(db, "029")
    (project / BRANCH_COPY_MARKER).write_text(f"{project}\n", encoding="utf-8")
    assert not upgrade_needs_consent(db, "029")
    (project / BRANCH_COPY_MARKER).write_text("", encoding="utf-8")
    assert upgrade_needs_consent(db, "029"), "an empty mark names no folder"

    (project / BRANCH_COPY_MARKER).write_text(f"{project}\n", encoding="utf-8")
    elsewhere = tmp_path / "Documents" / "study"
    shutil.copytree(project, elsewhere)
    moved_db = elsewhere / db.relative_to(project)
    assert upgrade_needs_consent(moved_db, "029")


def test_provisional_revisions_reads_the_mark_the_generator_writes(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The real reader, on a real Alembic folder, not a stand-in."""
    from alembic.config import Config

    from bristlenose.server import db as db_module

    gen_spec = importlib.util.spec_from_file_location("new_migration_c",
                                                      ROOT / "scripts" / "new-migration.py")
    assert gen_spec and gen_spec.loader
    gen = importlib.util.module_from_spec(gen_spec)
    gen_spec.loader.exec_module(gen)
    versions = tmp_path / "alembic" / "versions"
    versions.mkdir(parents=True)
    (tmp_path / "alembic" / "script.py.mako").write_text("", encoding="utf-8")
    (versions / "001_base.py").write_text(
        'revision = "001"\ndown_revision = None\nbranch_labels = None\ndepends_on = None\n',
        encoding="utf-8")
    monkeypatch.setattr(gen, "VERSIONS", versions)
    monkeypatch.setattr(gen, "ROOT", tmp_path)
    monkeypatch.setattr(gen, "_branch", lambda: "notebook-lens")
    monkeypatch.setattr(sys, "argv", ["new-migration.py", "a draft"])
    assert gen.main() == 0

    def config() -> Config:
        cfg = Config()
        cfg.set_main_option("script_location", str(tmp_path / "alembic"))
        return cfg

    monkeypatch.setattr(db_module, "_alembic_config", config)
    [draft] = db_module.provisional_revisions()
    assert draft != "001"
