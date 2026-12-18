"""SQLAlchemy database setup — SQLite for now, Postgres later."""

from __future__ import annotations

import functools
import logging
import os
import sqlite3
from collections.abc import Generator
from pathlib import Path
from typing import TYPE_CHECKING

from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.engine import URL, Engine, make_url
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.pool import StaticPool

if TYPE_CHECKING:
    from alembic.config import Config

    from bristlenose.server.study_format import LastWriter, Probe

logger = logging.getLogger(__name__)

_CONFIG_DIR = Path("~/.config/bristlenose").expanduser()


class Base(DeclarativeBase):
    """Declarative base for all ORM models."""


def _default_db_url() -> URL:
    """Fallback DB URL when no project directory is available."""
    _CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    db_path = _CONFIG_DIR / "bristlenose.db"
    return sqlite_url(db_path)


def sqlite_url(db_path: Path) -> URL:
    """A SQLAlchemy URL for a SQLite file, carrying the path as it is on disk.

    ``f"sqlite:///{path}"`` is parsed as a URL: SQLAlchemy ends the database at
    the first ``?`` and percent-decodes the rest, so a study under ``Who? Inc/``
    kept its database in a stray file named ``Who`` beside the folder (shared with
    every other study under it) and ``Interview%20recordings`` could not be
    opened at all. ``URL.create`` holds the path verbatim; ``#`` and a bare ``%``
    were always safe. ``curation_counts`` and the Mac's readers escape the same
    path with ``as_uri()``, so every reader names one file (N197).

    The URL is returned as an object, never rendered to a string: only
    SQLAlchemy 2.1 percent-escapes the database when rendering and unescapes it
    when parsing. On 2.0 (what Python 3.10 installs, since 2.1 needs 3.11) a
    string does neither, so no spelling of a ``?`` path survives the round trip
    and the rendered form put the database back in the stray file (strict CI,
    2 Nov 2026).
    """
    return URL.create("sqlite", database=str(db_path))


def db_url_for_project(project_dir: Path) -> URL:
    """Return the SQLite URL for a per-project database.

    The DB lives at ``<output_dir>/.bristlenose/bristlenose.db`` so each
    project gets its own database with no cross-project contamination — and it
    is created there **eagerly**, before the first run, so a serve started first
    and the run that follows share one database and one project row. (A serve
    that rooted itself at the interview folder instead forked a second row on the
    run's import; ``tests/test_serve_project_root.py``.)
    """
    from bristlenose.output_paths import project_output_dir

    db_path = project_output_dir(project_dir) / ".bristlenose" / "bristlenose.db"
    db_path.parent.mkdir(parents=True, exist_ok=True)
    if not db_path.exists():
        _note_stray_database(db_path)
    return sqlite_url(db_path)


def _note_stray_database(db_path: Path) -> None:
    """Say, once, where an earlier version put this study's database (N197).

    A path with a ``?`` in it was parsed as a URL, so the database ended at the
    first ``?`` and lived in a stray file beside the folder. The study now opens
    its own empty database and that file is left alone: it may have been shared
    by every study under the folder, so adopting it could show one study another's
    work (ruling 7, 31 Oct 2026). Only the log says where it is, and only on the
    open that creates the study's database.
    """
    stray = Path(str(db_path).split("?", 1)[0])
    if not stray.is_file():
        return
    try:
        with stray.open("rb") as f:
            is_database = f.read(16) == b"SQLite format 3\x00"
    except OSError:
        return
    if is_database:
        logger.warning(
            "An earlier version kept the data of studies under this folder in %s, which this "
            "version no longer reads; this study opened with an empty database and that file "
            "was left alone",
            stray,
        )


def get_engine(
    db_url: str | URL | None = None, *, study_output_dir: Path | None = None,
) -> Engine:
    """Create a SQLAlchemy engine.

    Args:
        db_url: Database URL, a string or the ``URL`` ``sqlite_url`` builds.
                Defaults to the standard SQLite path.
                Pass "sqlite://" for an in-memory database (tests).
        study_output_dir: When the database is a study's own (``db_url_for_project``),
                the output folder it lives in. Each connection then binds to its
                files under the folder's settle lock, shared, so a run's ``stash``
                or ``restore`` — which hold it exclusive — never swaps the folder
                between a connection's main file and its write-ahead log
                (``output_backup.binding``).
    """
    url = db_url or _default_db_url()
    # In-memory SQLite needs StaticPool so all connections share the
    # same database (otherwise each connection gets its own empty DB).
    # ``hide_parameters``: a statement error's text otherwise ends "[parameters: …]", the
    # row it was writing, which for an AutoCode proposal is the model's rationale quoting a
    # participant, and that text reaches the log (and, through a failure summary, a job's
    # stored message). The SQL and the error stay; the values do not (23 Nov 2026).
    if url == "sqlite://":
        memory = create_engine(
            url,
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
            hide_parameters=True,
        )
        guard_commits(memory)
        return memory
    _make_owner_only(url)
    engine = create_engine(
        url, connect_args={"check_same_thread": False}, hide_parameters=True,
    )
    if study_output_dir is not None:
        _bind_under_settle_lock(engine, study_output_dir)
    guard_commits(engine)
    return engine


def _make_owner_only(url: str | URL) -> None:
    """Create a SQLite database file 0o600, or tighten one an older version left at the umask.

    It holds participant names and every quote, like ``people.yaml`` and the transcripts,
    which are written owner-only. SQLite gives the ``-wal`` and ``-shm`` it creates the main
    file's mode, so only ones already on disk need tightening here.
    """
    from bristlenose.utils.fs import open_private

    parsed = make_url(url)
    if not parsed.drivername.startswith("sqlite") or parsed.database in (None, "", ":memory:"):
        return
    db_path = Path(parsed.database)
    if not db_path.exists():
        os.close(open_private(db_path, os.O_WRONLY | os.O_CREAT))
        return
    for path in (db_path, Path(f"{db_path}-wal"), Path(f"{db_path}-shm")):
        try:
            mode = path.stat().st_mode & 0o777
            # Take away everyone else's access; leave the owner's as it is. A plain 0o600
            # made a study the researcher had made read-only writable, and upgraded it
            # (attack battery, 12 Dec 2026). Unchanged files are not touched at all.
            if mode & 0o077:
                os.chmod(path, mode & 0o700)
        except FileNotFoundError:
            continue
        except OSError as exc:  # someone else's file, a read-only volume: still open it
            logger.warning("Could not make %s readable by its owner only: %s", path, exc)


class StudyChangedElsewhereError(RuntimeError):
    """Another Bristlenose upgraded this study while this one had it open.

    This build's code writes this build's schema; once the study is at another
    revision, a write could put a value where the other build's schema means
    something else, or be lost under it. The write is rolled back before it commits
    (docs/design-schema-evolution.md, Known edges). Carries no path and no content.
    """


#: Plain English until the owner approves the wording (R114 UX gate); served as the
#: 409's ``detail``, with no ``reason`` code, so no surface localises it yet.
STUDY_CHANGED_ELSEWHERE = (
    "Another copy of Bristlenose updated this study while it was open here, so this "
    "change was not saved. Close the study and open it again to carry on.")


@functools.cache
def _shipped() -> frozenset[str]:
    """Every revision this build ships: a study at one of them is in a format it knows."""
    return frozenset(known_revisions()[0])


def guard_commits(engine: Engine) -> None:
    """Refuse any commit once the study is at a revision this build doesn't ship.

    That is a newer build's upgrade: this build's code writes this build's schema. A
    newer build at the same head changed nothing this build can see, so it may write.

    Checked at commit, on the committing connection: a connection that wrote holds
    SQLite's write lock by then, so no other build can change ``alembic_version``
    between the read and the commit. A check any earlier (a ``before_flush`` or
    ``begin`` hook) runs before the lock, because the driver opens no transaction
    until the first row change. One engine-level listener covers the ORM, bulk
    ``query.delete()``, Core and raw SQL alike. A connection with nothing to commit,
    or a database with no ``alembic_version`` yet (a study being made), passes.
    """

    @event.listens_for(engine, "commit")
    def _refuse_a_commit_to_a_changed_study(conn):  # type: ignore[no-untyped-def]
        dbapi = conn.connection.dbapi_connection
        if dbapi is None or not getattr(dbapi, "in_transaction", False):
            return
        try:
            row = dbapi.execute("SELECT version_num FROM alembic_version").fetchone()
        except sqlite3.OperationalError as exc:
            if "no such table" in str(exc):
                return
            raise
        if row is None or row[0] in _shipped():
            return
        # Roll back here, not leave it to the caller: on a shared connection (the pool's
        # StaticPool) the refused rows stayed visible, and a later commit kept them.
        dbapi.rollback()
        logger.error("a write was refused: the study is at revision %s, which this build "
                     "doesn't ship; a newer Bristlenose upgraded it", row[0])
        raise StudyChangedElsewhereError(STUDY_CHANGED_ELSEWHERE)


def refuse_if_changed_elsewhere(session: Session) -> None:
    """The guard's check, made early, for a route that writes a study file before it
    commits (the rename writes ``metadata.json`` first, on purpose): so a refused
    write leaves the file alone too. The commit is still checked."""
    try:
        row = session.execute(text("SELECT version_num FROM alembic_version")).first()
    except OperationalError as exc:
        if "no such table" in str(exc.orig):
            return
        raise
    if row is not None and row[0] not in _shipped():
        raise StudyChangedElsewhereError(STUDY_CHANGED_ELSEWHERE)


_BOUND = "bristlenose_bound"
_OPENED = "bristlenose_opened_file"


def _bind_under_settle_lock(engine: Engine, output_dir: Path) -> None:
    """Open each of ``engine``'s connections, pragmas and a first read included,
    under the shared settle lock. The read is what opens the ``-wal`` and ``-shm``
    on a fresh file — there the WAL pragma writes page 1 through a rollback
    journal and opens neither (measured 2 Nov 2026) — so the connection leaves
    the lock bound to one tree's three files. The ``connect`` listener below sees
    the mark and does not run the pragmas again."""

    @event.listens_for(engine, "do_connect")
    def _connect(dialect, connection_record, cargs, cparams):  # type: ignore[no-untyped-def]
        from bristlenose.utils.output_backup import binding

        with binding(output_dir):
            dbapi_connection = dialect.connect(*cargs, **cparams)
            _set_sqlite_pragma(dbapi_connection, None)
            dbapi_connection.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchall()
            identity = _opened_file(dbapi_connection)
        if connection_record is not None:
            connection_record.info[_BOUND] = True
            connection_record.info[_OPENED] = identity
        return dbapi_connection


@event.listens_for(Engine, "connect")
def _set_sqlite_pragma(dbapi_connection, connection_record):  # type: ignore[no-untyped-def]
    """Enable WAL mode, foreign keys, and a write-lock busy timeout.

    ``busy_timeout`` is load-bearing, not tuning. WAL allows one writer at a time;
    AutoCode runs its batches concurrently (``asyncio.gather``), each writing
    ProposedTags + a ``processed_quotes`` progress update on its own connection.
    With no busy timeout SQLite returns ``OperationalError: database is locked`` the
    instant two writers collide — the batch raises, ``gather`` swallows it as an
    exception, its proposals are discarded, and the job reports a serene
    "0 proposals" while 38 real ones were lost (verified 26 Jul 2026 — every
    JJG/Nielsen tag stuck at count 0). A 5 s timeout makes the loser wait for the
    lock instead of erroring; the writes finish in milliseconds, so contention just
    resolves. Applies to every connection (the event fires on each connect).
    """
    if connection_record is not None and connection_record.info.get(_BOUND):
        return  # already run, under the settle lock (_bind_under_settle_lock)
    cursor = dbapi_connection.cursor()
    # The timeout first: ``journal_mode=WAL`` takes a write lock, and a connection
    # opened while ``init_db`` is creating a replaced database's schema (the
    # serve's reattach) died at once with "database is locked" before the timeout
    # it was about to set could apply (macOS CI, 12 Oct 2026).
    cursor.execute("PRAGMA busy_timeout=5000")
    cursor.execute("PRAGMA journal_mode=WAL")
    # Checkpoint after every commit, not every 1000 pages. The Mac app reads
    # this database with ``?immutable=1``, which sees only the main file, so a
    # star or tag left in ``-wal`` was invisible to it for as long as the serve
    # ran: Re-analyse counted zero curation, skipped its confirmation and
    # discarded the work (19 Oct 2026, tests/test_serve_wal_visibility.py).
    cursor.execute("PRAGMA wal_autocheckpoint=1")
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()
    if connection_record is not None:
        connection_record.info[_OPENED] = _opened_file(dbapi_connection)


def _opened_file(dbapi_connection) -> tuple[int, int] | None:  # type: ignore[no-untyped-def]
    """Which file (device, inode) this connection opened, for the upgrade's copy.

    A Re-analyse restore can swap the study's folder while a connection is open; the
    connection keeps the old file. ``run_migrations`` compares this with the path's
    file before putting the copy beside it, so a copy never lands beside another study.
    """
    from bristlenose.server.study_format import file_identity

    row = dbapi_connection.execute("PRAGMA database_list").fetchone()
    return file_identity(row[2]) if row and row[2] else None


def create_session_factory(engine: Engine) -> sessionmaker[Session]:
    """Create a sessionmaker bound to the given engine."""
    return sessionmaker(bind=engine)


class StudyIsNewerError(RuntimeError):
    """The study was written by a newer Bristlenose than this one.

    Its database is stamped at a revision this build does not ship, so Alembic can't
    find it (N147, 1 Nov 2026); or, since plan step 4b, one of its versioned files is
    at a version this build can't read (``persisted_register.newer_files``). Opening it
    would mean guessing at a format we have not seen, so it is refused. Carries no
    path and no study content.

    ``last_writer`` is the study's format record when it has one (plan step 6), so
    the refusal can name who made it newer; ``copy`` is the pre-upgrade copy that
    build made, if one is still there (a development build's refusal offers it).
    """

    def __init__(self, message: str, last_writer: LastWriter | None = None,
                 copy: Path | None = None) -> None:
        super().__init__(message)
        self.last_writer = last_writer
        self.copy = copy


def _newer(message: str, db_path: Path | str | None) -> StudyIsNewerError:
    """The refusal for a newer study, carrying what its database says about its writer."""
    from bristlenose.server.study_format import copy_made_by, read_last_writer

    if db_path is None or db_path in ("", ":memory:"):
        return StudyIsNewerError(message)
    db_file = Path(db_path)
    writer = read_last_writer(db_file)
    return StudyIsNewerError(message, writer, copy_made_by(db_file, writer))


#: Set by the Mac when the researcher has answered "Work on a copy of this project?":
#: on the copy, or on the original after Update This Project (plan step 6). Its value
#: is the output folder the answer was given for, and it answers for that study only
#: (and the tree a crashed run set aside beside it): a standby engine claims whichever
#: study opens next, and an answer with no folder would reach the wrong one
#: (docs/mockups/beta-copy-flow-logic.html, leak L1).
UPGRADE_CONSENT_ENV = "_BRISTLENOSE_UPGRADE_CONSENT"

#: The builds that ask before an upgrade no release could open: the Mac's ``.dmg``
#: beta and Debug builds. A store build upgrades silently (its format ships, R14); the
#: command line has no betas and never asks; a source checkout is the maintainer's own.
ASKING_CHANNELS = frozenset({"dmg", "debug"})

#: A study one of these last changed already carries a format no release may open, so
#: asking again before the next such upgrade would protect nothing.
_UNRELEASED_WRITERS = frozenset({"dmg", "debug", "source"})


class StudyUpgradeNeedsConsentError(RuntimeError):
    """A ``.dmg`` beta or Debug build would upgrade a study to a format no release opens.

    Raised before anything is written, unless the Mac passed the researcher's answer
    (``UPGRADE_CONSENT_ENV``). The Mac asks "Work on a copy of this project?" and starts
    again with the answer (docs/mockups/beta-copy-before-upgrade.html, approved 12 Dec
    2026). Carries no path and no study content.
    """


def _unreleased_from(revision: str | None) -> list[str]:
    """The migrations an upgrade from ``revision`` runs that no release has shipped."""
    from alembic.script import ScriptDirectory

    from bristlenose.server.released_revisions import RELEASED

    _known, head = known_revisions()
    script = ScriptDirectory.from_config(_alembic_config())
    return [r.revision for r in script.iterate_revisions(head, revision or "base")
            if r.revision not in RELEASED]


def _answered_for(db_path: Path | None) -> bool:
    """Whether the researcher's answer was given for the study holding ``db_path``.

    Either for this start (``UPGRADE_CONSENT_ENV``), or once and for all when Work on a
    Copy made the study (``UPGRADE_COPY_MARKER``): the copy exists to be upgraded, so a
    start that lost the Mac's answer must not ask again (owner's walk, 18 Dec 2026).
    """
    from bristlenose.utils.output_backup import backup_path_for

    if db_path is None:
        return False
    tree = db_path.resolve().parent.parent
    if is_upgrade_copy(tree):
        return True
    given = os.environ.get(UPGRADE_CONSENT_ENV, "")
    if not given:
        return False
    answered = Path(given).resolve()
    return tree in (answered, backup_path_for(answered))


UPGRADE_COPY_MARKER = ".bristlenose-upgrade-copy"
"""The file Work on a Copy leaves in the copy's output folder, naming that folder.

The researcher chose to work on a copy so that the copy could be upgraded: the mark is
that answer, kept with the study, so no start of the copy asks the question again. It
counts only in the folder it names (a copy of the copy made in Finder is a study like any
other), counts for a day, and is deleted as the upgrade it answered starts, so it answers one.
"""


UPGRADE_COPY_MARK_LIFETIME = 24 * 60 * 60
"""Seconds a mark answers for. The copy is opened the moment it is made; a mark found
later (the first upgrade failed, or a released build worked in the copy first) is an
answer given for another moment, and a later beta asks again (review, 18 Dec 2026)."""


def _upgrade_copy_marks(tree: Path) -> list[Path]:
    """The marks that speak for ``tree``: its own, and, for the tree a crashed run set
    aside, the mark of the output folder it was set aside from (moved with it, or not)."""
    from bristlenose.utils.output_backup import backup_path_for

    resolved = tree.resolve()
    marks = [resolved / UPGRADE_COPY_MARKER]
    name = resolved.name
    if name.startswith(".") and name.endswith("-previous"):
        output = resolved.parent / name[1:-len("-previous")]
        if backup_path_for(output) == resolved:
            marks.append(output / UPGRADE_COPY_MARKER)
    return marks


def is_upgrade_copy(tree: Path) -> bool:
    """Whether ``tree`` carries Work on a Copy's mark, made for this copy, recently."""
    import time

    from bristlenose.utils.output_backup import backup_path_for

    resolved = tree.resolve()
    for mark in _upgrade_copy_marks(tree):
        try:
            if time.time() - mark.stat().st_mtime > UPGRADE_COPY_MARK_LIFETIME:
                continue
            written = mark.read_text(encoding="utf-8").strip()
        except (OSError, ValueError):
            continue
        if not written:
            continue
        named = Path(written).resolve()
        if resolved in (named, backup_path_for(named)):
            return True
    return False


def _spend_upgrade_copy_mark(db_path: Path) -> None:
    """The mark answers one attempt: gone before the upgrade runs, whatever happens."""
    tree = db_path.resolve().parent.parent
    for mark in _upgrade_copy_marks(tree):
        try:
            mark.unlink(missing_ok=True)
        except OSError:
            logger.warning("could not delete %s", UPGRADE_COPY_MARKER, exc_info=True)


BRANCH_COPY_MARKER = ".bristlenose-branch-copy"
"""The file ``scripts/branch-studies.sh`` leaves in each study it clones for a branch.

A branch's clone is already a copy nobody else reads, so Work on a Copy would only copy
the copy. One sits in the output folder and one in the folder holding it, so it survives
deleting ``bristlenose-output`` to analyse from scratch. Each holds the path of its own
folder and counts only there: a clone copied anywhere else is a real study again.
"""


def is_branch_copy(folder: Path) -> bool:
    """Whether ``folder`` carries a branch-copy mark made for this very folder."""
    try:
        written = (folder / BRANCH_COPY_MARKER).read_text(encoding="utf-8").strip()
        return bool(written) and Path(written).resolve() == folder.resolve()
    except (OSError, ValueError):
        return False


def _is_branch_copy(db_path: Path | None) -> bool:
    if db_path is None:
        return False
    tree = db_path.resolve().parent.parent
    return any(is_branch_copy(folder) for folder in (tree, tree.parent))


def upgrade_needs_consent(db_path: Path | None, revision: str | None) -> bool:
    """Whether this build must ask before upgrading the study from ``revision``.

    Only a ``.dmg`` beta or a Debug build asks; only when the upgrade includes a
    migration no release has shipped (an upgrade a store build would make the same way
    needs no question); never twice, so not when a beta or development build already
    changed the study, unless this upgrade adds a branch's draft migration; never once
    the researcher has answered; never in a branch's own clone (``BRANCH_COPY_MARKER``).
    """
    from bristlenose.server.study_format import read_last_writer
    from bristlenose.utils.install_channel import writer_channel

    if _answered_for(db_path) or writer_channel() not in ASKING_CHANNELS:
        return False
    if _is_branch_copy(db_path):
        return False
    ahead = _unreleased_from(revision)
    if not ahead:
        return False
    drafts = provisional_revisions()
    if drafts.intersection(ahead) and revision not in drafts:
        # A branch's draft migration (docs/design-branch-studies.md) onto a study that
        # isn't already that branch's copy: ask even when a development build wrote it
        # last, because main renumbers the draft and no build but this branch's would
        # ever open the study again.
        return True
    writer = read_last_writer(db_path) if db_path is not None else None
    return not (writer is not None and writer.channel in _UNRELEASED_WRITERS)


def provisional_revisions() -> set[str]:
    """The migrations this build ships as a branch's drafts (``PROVISIONAL = True``).

    ``scripts/new-migration.py`` marks a migration made off ``main``; before the branch
    merges, its author gives it a new id after main's head and deletes the mark, and
    ``tests/test_no_provisional_migrations.py`` fails on main while any mark is left.
    """
    from alembic.script import ScriptDirectory

    script = ScriptDirectory.from_config(_alembic_config())
    return {r.revision for r in script.walk_revisions()
            if getattr(r.module, "PROVISIONAL", False) is True}


def refuse_an_unconsented_upgrade(output_dir: Path) -> None:
    """Ask, through the caller, before any start-up step writes to a study it would upgrade.

    Run beside ``refuse_a_newer_study``, before crash recovery moves anything, on both
    the study and the tree a crashed run set aside (whichever ``init_db`` later opens).
    ``init_db`` asks again at the upgrade itself, for any door that skipped this.
    """
    from bristlenose.server.study_format import StudyFormat, probe
    from bristlenose.utils.output_backup import backup_path_for

    known, head = known_revisions()
    for tree in (output_dir, backup_path_for(output_dir)):
        db_file = tree / ".bristlenose" / "bristlenose.db"
        if not db_file.is_file():
            continue
        try:
            found = probe(db_file, known, head)
        except (sqlite3.Error, OSError):
            continue  # unreadable: init_db will say so
        if (found.format in (StudyFormat.BEHIND, StudyFormat.PRE_ALEMBIC)
                and upgrade_needs_consent(db_file, found.revision)):
            raise StudyUpgradeNeedsConsentError(
                "This build would update the study to a format no released Bristlenose "
                "can open, so it asks first.")


def _alembic_config() -> Config:
    from alembic.config import Config

    cfg = Config()
    cfg.set_main_option("script_location", str(Path(__file__).parent / "alembic"))
    return cfg


def known_revisions() -> tuple[set[str], str]:
    """Every revision this build ships, and its single head."""
    from alembic.script import ScriptDirectory

    script = ScriptDirectory.from_config(_alembic_config())
    heads = script.get_heads()
    if len(heads) != 1:
        raise RuntimeError(f"the migration chain must have one head, it has {heads}")
    return {rev.revision for rev in script.walk_revisions()}, heads[0]


def probe_study(engine: Engine) -> Probe:
    """What format the engine's database is in, read without writing to it.

    A file is read through its own ``mode=ro`` connection, never the engine, whose
    connect handler sets pragmas (``journal_mode=WAL`` is a write). An in-memory
    database has no file, so it is read through the engine.
    """
    from bristlenose.server.study_format import probe

    known, head = known_revisions()
    path = engine.url.database
    if path in (None, "", ":memory:"):
        raw = engine.raw_connection()
        try:
            return probe(None, known, head, con=raw.driver_connection)
        finally:
            raw.close()
    return probe(Path(path), known, head)


class StudyUpgradeCheckError(RuntimeError):
    """A migration ran but its result failed SQLite's checks; it was rolled back."""


def run_migrations(engine: Engine, *, back_up_first: bool = False) -> None:
    """Bring the database to this build's head, all in one SQLite transaction.

    - ``alembic_version`` has a revision: upgrade from it to head.
    - Tables but no revision: a study from before Alembic (0.9.4 to 0.14.3), or the
      schema ``create_all()`` just made for a new study. It is stamped 001 and upgraded.
      This is how a new study has always been built: every migration runs after
      ``create_all()``, and each guards against what that already made.
    - Either way, whatever revision 001's frozen baseline has and the study lacks is
      added first (``study_format.missing_baseline``): releases from 0.14.4 stamped
      pre-Alembic studies 001 blind, and some took them on to 002.

    **One transaction, really.** Python's ``sqlite3`` driver, in its default mode, does
    not open a transaction until the first row change, so DDL ran outside the
    ``BEGIN`` SQLAlchemy thought it had, and a migration failing halfway left the
    study half-upgraded (measured 10 Dec 2026, ``docs/design-schema-evolution.md``
    R10). The driver is put in manual mode and ``BEGIN IMMEDIATE`` is issued here, so
    every ``CREATE``, ``ALTER`` and row change commits together or not at all, and
    another writer waits rather than slipping in between. Before the commit, SQLite's
    integrity check must pass and no foreign-key problem may have been added.

    ``back_up_first`` (``init_db`` sets it for an existing study): copy the database
    before changing it. The copy is made from this same connection, outside the
    transaction (SQLite's backup API can't read through its own write lock), and kept
    only if, once the lock is held, ``PRAGMA data_version`` shows no other connection
    committed since and the revision is one this build knows. So a second process
    that upgraded the study meanwhile, or a newer build that did, never has its
    original's copy replaced by an upgraded one (found by review, 11 Dec 2026).
    """
    from alembic import command
    from alembic.util.exc import CommandError

    from bristlenose.server.study_format import (
        _MOVED,
        CopyChangedError,
        StudyUpgradeError,
        discard_copy,
        file_identity,
        install_copy,
        make_copy,
        missing_baseline,
        record_writer,
        repair_legacy_baseline,
    )

    alembic_cfg = _alembic_config()
    known, head = known_revisions()
    is_sqlite = engine.dialect.name == "sqlite"
    path = engine.url.database
    file_backed = path not in (None, "", ":memory:")
    with engine.connect() as connection:
        # Foreign-key enforcement off for the migration: batch mode rebuilds a table
        # by DROPping it while child rows still point at it (004). The pragma only
        # takes effect outside a transaction, so it is set here and restored in the
        # finally; the foreign-key check before commit proves references held.
        dbapi = connection.connection.dbapi_connection if is_sqlite else None
        saved_isolation = None
        fk_before = 0
        if dbapi is not None:
            dbapi.execute("PRAGMA foreign_keys=OFF")
            # Manual transaction control. Setting this commits any open transaction,
            # so it is set before ours begins.
            saved_isolation = dbapi.isolation_level
            dbapi.isolation_level = None

        alembic_cfg.attributes["connection"] = connection

        def columns_of(table: str) -> set[str]:
            return {c["name"] for c in inspect(connection).get_columns(table)}

        def data_version() -> int:
            assert dbapi is not None
            return int(dbapi.execute("PRAGMA data_version").fetchone()[0])

        copy: Path | None = None
        copied_at: int | None = None
        trans = None
        try:
            for _attempt in range(5):
                trans = connection.begin()
                if dbapi is not None:
                    dbapi.execute("BEGIN IMMEDIATE")
                tables = set(inspect(connection).get_table_names())
                revision = None
                if "alembic_version" in tables:
                    row = connection.exec_driver_sql(
                        "SELECT version_num FROM alembic_version").first()
                    revision = row[0] if row else None
                if revision is not None and revision not in known:
                    # A newer build stamped it, perhaps while this one waited for the
                    # lock. Refused before any copy is kept or anything is written.
                    raise _newer("This study's database is from a newer Bristlenose.", path)
                short = missing_baseline(tables, columns_of)
                wanted = (back_up_first and file_backed and dbapi is not None
                          and (revision != head or bool(short)))
                if not wanted or (copy is not None and data_version() == copied_at):
                    break
                # No copy yet, or another connection committed since it was made:
                # let go of the lock, copy from this connection, and look again.
                trans.rollback()
                trans = None
                discard_copy(copy)
                copied_at = data_version()
                try:
                    copy = make_copy(dbapi, Path(path))  # type: ignore[arg-type]
                except CopyChangedError:
                    if data_version() == copied_at:
                        raise  # nothing committed meanwhile: the copy itself is bad
                    copy = None  # a commit landed while it was checked: copy again
            else:
                raise StudyUpgradeError(
                    "This study kept changing while Bristlenose tried to update it, so "
                    "it left the study as it was. Close other copies of Bristlenose, "
                    "then open it again.")
            if wanted:
                opened = connection.connection.info.get(_OPENED)
                if opened is not None and file_identity(path) != opened:  # type: ignore[arg-type]
                    # The study's folder was swapped since this connection opened it:
                    # the copy would land beside another study (review, 11 Dec 2026).
                    raise StudyUpgradeError(_MOVED)
                install_copy(copy, Path(path), revision)  # type: ignore[arg-type]
            else:
                # Another process upgraded it while this one was copying: nothing to do,
                # and the copy just made is of a study that no longer exists.
                discard_copy(copy)
            copy = None
            if dbapi is not None:
                fk_before = len(dbapi.execute("PRAGMA foreign_key_check").fetchall())
            if short:
                done = repair_legacy_baseline(
                    lambda sql: connection.exec_driver_sql(sql), tables, columns_of)
                logger.info("revision 001's baseline completed: %s", ", ".join(done))
            if revision is not None:
                try:
                    command.upgrade(alembic_cfg, "head")
                except CommandError as exc:
                    if "locate revision" in str(exc):
                        raise _newer(
                            "This study's database is from a newer Bristlenose.", path
                        ) from exc
                    raise
            elif tables - {"alembic_version"}:
                command.stamp(alembic_cfg, "001")
                command.upgrade(alembic_cfg, "head")
            else:
                command.stamp(alembic_cfg, "head")
            if (revision != head or short) and "study_format" in set(
                    inspect(connection).get_table_names()):
                # The format changed: say who changed it (R8, plan step 6), in this
                # same transaction, so the record and the format can't disagree.
                record_writer(lambda sql, params: connection.execute(text(sql), params), head)
            if dbapi is not None:
                ok = dbapi.execute("PRAGMA integrity_check").fetchone()[0]
                fk_after = dbapi.execute("PRAGMA foreign_key_check").fetchall()
                if ok != "ok" or len(fk_after) > fk_before:
                    raise StudyUpgradeCheckError(
                        f"upgrade check failed: integrity {ok!r}, "
                        f"{len(fk_after) - fk_before} new foreign-key problems"
                    )
            trans.commit()
        except Exception:
            if trans is not None:
                trans.rollback()
            discard_copy(copy)
            raise
        finally:
            if dbapi is not None:
                # Restore driver mode and enforcement before the connection returns
                # to the pool. No transaction is open here, so neither commits.
                dbapi.isolation_level = saved_isolation
                dbapi.execute("PRAGMA foreign_keys=ON")


def refuse_a_newer_study(output_dir: Path) -> None:
    """Refuse, before start-up touches anything, a study a newer build has written.

    Serve start puts back a crashed run's set-aside report (``reclaim_after_crash``),
    which moves and deletes folders, before ``init_db`` decides about the database.
    For a study a newer Bristlenose wrote, that recovery is the newer build's to do,
    by its own rules: an older build doing it first broke "a newer study is refused
    untouched" (found by review, 11 Dec 2026). In the study and in the set-aside tree,
    the versioned files the register marks ``on_newer: refuse`` are read first (plan
    step 4b), then the databases, with a plain read-only connection; nothing is
    written.
    """
    from bristlenose.persisted_register import newer_files
    from bristlenose.server.study_format import StudyFormat, probe
    from bristlenose.utils.output_backup import backup_path_for

    trees = (output_dir, backup_path_for(output_dir))
    # A study is newer in its files too (plan step 4b): ``study.json`` at an unknown
    # schema used to read as absent, so this build could mint the study a new id.
    for tree in trees:
        if newer_files(tree):
            raise _newer("This study has files from a newer Bristlenose.",
                         tree / ".bristlenose" / "bristlenose.db")
    files = [tree / ".bristlenose" / "bristlenose.db" for tree in trees]
    files = [f for f in files if f.is_file()]
    if not files:
        return
    known, head = known_revisions()
    for db_file in files:
        try:
            found = probe(db_file, known, head)
        except (sqlite3.Error, OSError):
            continue  # unreadable here: init_db, or the recovery, will say so
        if found.format is StudyFormat.NEWER:
            raise _newer("This study's database is from a newer Bristlenose.", db_file)


_UNREADABLE = ("Bristlenose can't read this study's database, so it left it alone. "
               "The details are in the study's log.")


def init_db(engine: Engine) -> None:
    """Open a study's database: create it, upgrade it, or refuse it. Safe to repeat.

    The order is the rulebook's (``docs/design-schema-evolution.md`` R4, R9, R10):

    1. Decide what the database is, reading it without writing (``probe_study``).
    2. A study from a newer Bristlenose, or a file that is not a study: refuse, and
       nothing has been written to it.
    3. Empty: a new study. ``create_all()`` makes today's schema, then the
       migrations are stamped and run as they always have been.
    4. Already at this build's head: nothing to do. ``create_all()`` never runs on a
       study that exists, so migrations stay the only record of how a study got its
       shape, and an old study's upgrade path is the one the corpus test checks.
    5. Behind, or from before Alembic: copy it first (``study_format.make_copy``), then
       upgrade it in one transaction (``run_migrations``). A failure leaves the study
       as it was, and the copy beside it.
    6. Opened: delete the pre-upgrade copies the retention rule says may go
       (``study_format.prune_copies``). A refusal above never gets here, nor does an
       empty or missing database, whose copies may be all that is left (R10).
    """
    from bristlenose.server import models  # noqa: F401 — registers all tables
    from bristlenose.server.study_format import NotAStudyError, StudyFormat

    try:
        found = probe_study(engine)
    except sqlite3.DatabaseError as exc:
        # Damaged, or not SQLite at all: one sentence, never a traceback (review,
        # 11 Dec 2026). Nothing has written to it.
        logger.error("could not read the study's database: %s", exc, exc_info=True)
        raise NotAStudyError(_UNREADABLE) from exc
    if found.format is StudyFormat.NEWER:
        raise _newer("This study's database is from a newer Bristlenose.", engine.url.database)
    if found.format is StudyFormat.NOT_A_STUDY:
        raise NotAStudyError(
            "This study's database file wasn't made by Bristlenose, so Bristlenose "
            "left it alone.")
    if found.format is StudyFormat.EMPTY:
        # A new study, or one whose database is missing or empty. If something beside
        # it shows a database was there (sync lost it, a disk filled, the restore
        # recipe half done), refuse rather than give the study a blank one (R10). The
        # copies are never pruned here: nothing was opened to earn the cutover, and
        # they may be all that is left of it (review, 12 Dec 2026).
        _refuse_a_lost_database(engine)
        Base.metadata.create_all(bind=engine)
        run_migrations(engine)
        return
    if found.format is not StudyFormat.CURRENT:
        path = engine.url.database
        db_file = Path(path) if path and path != ":memory:" else None
        if upgrade_needs_consent(db_file, found.revision):
            raise StudyUpgradeNeedsConsentError(
                "This build would update the study to a format no released Bristlenose "
                "can open, so it asks first.")
        if db_file is not None:
            _spend_upgrade_copy_mark(db_file)
        _upgrade(engine)
    # Last, and only once the study is open: a refusal above leaves every copy (R10).
    path = engine.url.database
    if path and path != ":memory:":
        from bristlenose.server.study_format import prune_copies

        prune_copies(Path(path))


def _refuse_a_lost_database(engine: Engine) -> None:
    from bristlenose.server.study_format import NotAStudyError, signs_of_a_lost_database

    path = engine.url.database
    if not path or path == ":memory:":
        return
    signs = signs_of_a_lost_database(Path(path))
    if not signs:
        return
    copies = [s for s in signs if s.endswith(".sqlite")]
    if copies:
        # Names sort by revision, not age; the newest copy is the last one made.
        newest = max(copies, key=lambda name: (Path(path).parent / name).stat().st_mtime)
        way_back = (f"to bring the study back as it was before its last upgrade, quit "
                    f"Bristlenose and copy {newest} to bristlenose.db")
    else:
        way_back = ("the log holds the study's latest changes, not the study: restore "
                    "bristlenose.db from a backup and keep bristlenose.db-wal beside it")
    logger.error(
        "the study's database is missing or empty, but %s beside it show it held a "
        "study; Bristlenose made no new one. %s%s. To start the study afresh instead, "
        "delete %s", ", ".join(signs), way_back[0].upper(), way_back[1:], " and ".join(signs))
    raise NotAStudyError(_UNREADABLE)


def _upgrade(engine: Engine) -> None:
    """Upgrade an existing study; any failure reaches the researcher as one sentence.

    Every failure here leaves the study as it was (one transaction, rolled back), so
    the sentence can say so. The cause goes to the log, with its traceback.
    """
    from bristlenose.server.study_format import StudyUpgradeError

    try:
        run_migrations(engine, back_up_first=True)
    except (StudyIsNewerError, StudyUpgradeError):
        raise
    except OperationalError as exc:
        logger.error("study upgrade could not start or finish", exc_info=True)
        if "locked" in str(exc.orig):
            raise StudyUpgradeError(
                "Another copy of Bristlenose is using this study. Close it there, "
                "then open the study again.") from exc
        raise StudyUpgradeError(_UPGRADE_FAILED) from exc
    except Exception as exc:
        logger.error("study upgrade failed and was rolled back", exc_info=True)
        raise StudyUpgradeError(_UPGRADE_FAILED) from exc


_UPGRADE_FAILED = (
    "Bristlenose couldn't update this study to this version, so it left the study as "
    "it was. The details are in the study's log."
)


def ensure_schema(engine: Engine) -> None:
    """Reattach the engine to the file on disk and re-create a lost schema.

    ``run --clean`` deletes the whole output directory — the database
    included — while a serve may hold pooled connections to it. Those
    connections pin the deleted inode, and every NEW connection opens the
    fresh, empty file the next writer creates: no tables, so every request
    500s with "no such table" until the server restarts (project-ikea,
    29 Aug 2026). Disposing the pool reattaches the engine to whatever is on
    disk now; if that file has no schema, create it. When the file was never
    replaced this is a no-op beyond one pool recycle.

    In-memory engines are left untouched: there is no file to replace, and
    disposing a ``StaticPool`` connection would erase the database itself.
    """
    if engine.url.database in (None, "", ":memory:"):
        return
    engine.dispose()
    if not inspect(engine).get_table_names():
        logger.warning(
            "Database file was replaced under the running server — "
            "re-creating schema at %s", engine.url.database,
        )
        init_db(engine)


def get_db(engine: Engine) -> Generator[Session, None, None]:
    """Dependency that yields a database session and closes it after use."""
    session_factory = create_session_factory(engine)
    db = session_factory()
    try:
        yield db
    finally:
        db.close()
