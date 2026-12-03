"""SQLAlchemy database setup — SQLite for now, Postgres later."""

from __future__ import annotations

import logging
import os
from collections.abc import Generator
from pathlib import Path

from sqlalchemy import create_engine, event, inspect
from sqlalchemy.engine import URL, Engine, make_url
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.pool import StaticPool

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
        return create_engine(
            url,
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
            hide_parameters=True,
        )
    _make_owner_only(url)
    engine = create_engine(
        url, connect_args={"check_same_thread": False}, hide_parameters=True,
    )
    if study_output_dir is not None:
        _bind_under_settle_lock(engine, study_output_dir)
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
        if not path.exists():
            continue
        try:
            os.chmod(path, 0o600)
        except OSError as exc:  # someone else's file, a read-only volume: still open it
            logger.warning("Could not make %s readable by its owner only: %s", path, exc)


_BOUND = "bristlenose_bound"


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
        if connection_record is not None:
            connection_record.info[_BOUND] = True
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
    # Freed pages are overwritten with zeros, on every connection, so a deleted
    # row's words do not linger in the file's free space. A consent withdrawal
    # deletes a participant's quotes, and a notebook block's title and note are
    # rewritten on every save; zeroing only during the purge would leave every
    # earlier version behind (docs/design-notebook.md §4.6).
    cursor.execute("PRAGMA secure_delete=ON")
    cursor.close()


def create_session_factory(engine: Engine) -> sessionmaker[Session]:
    """Create a sessionmaker bound to the given engine."""
    return sessionmaker(bind=engine)


class StudyIsNewerError(RuntimeError):
    """The study's database was migrated by a newer Bristlenose than this one.

    Alembic cannot find the revision the database is stamped at, because this build
    does not ship it. Opening it would mean guessing at a schema we have not seen,
    so it is refused (N147, 1 Nov 2026). Carries no path and no study content.
    """


def run_migrations(engine: Engine) -> None:
    """Run Alembic migrations. Handles fresh, pre-Alembic, and managed DBs.

    Detection logic:
    - ``alembic_version`` exists → already managed, upgrade to head
    - No ``alembic_version`` + user tables exist → pre-Alembic DB, stamp
      at baseline (001) then upgrade to head
    - No ``alembic_version`` + no user tables → brand-new DB,
      ``create_all()`` already ran, stamp at head
    """
    from alembic import command
    from alembic.config import Config
    from alembic.util.exc import CommandError

    alembic_cfg = Config()
    alembic_cfg.set_main_option(
        "script_location", str(Path(__file__).parent / "alembic")
    )

    is_sqlite = engine.dialect.name == "sqlite"
    with engine.connect() as connection:
        # Migration 004 drops a UNIQUE constraint by rebuilding the table
        # (Alembic SQLite batch mode: create temp -> copy -> DROP old -> rename).
        # The connect handler enables foreign keys, so DROPping the parent while
        # child join rows (cluster_quotes / theme_quotes) still reference it
        # aborts with "FOREIGN KEY constraint failed". Disable enforcement for
        # the migration: the pragma only takes effect outside a transaction, so
        # set it at the DBAPI level (bypassing SQLAlchemy autobegin) before
        # Alembic opens its transaction, and restore it in the finally. Data is
        # preserved by batch mode (it copies rows); FK references stay valid.
        dbapi = connection.connection.dbapi_connection if is_sqlite else None
        if dbapi is not None:
            dbapi.execute("PRAGMA foreign_keys=OFF")

        alembic_cfg.attributes["connection"] = connection

        insp = inspect(engine)
        tables = set(insp.get_table_names())
        has_alembic = "alembic_version" in tables

        trans = connection.begin()
        try:
            if has_alembic:
                # Already managed — upgrade to head. A revision this build does
                # not ship means a newer Bristlenose migrated it: say so by name.
                try:
                    command.upgrade(alembic_cfg, "head")
                except CommandError as exc:
                    if "locate revision" in str(exc):
                        raise StudyIsNewerError(
                            "This study's database is from a newer Bristlenose."
                        ) from exc
                    raise
            elif tables:
                # Pre-Alembic DB: tables exist from create_all() + old _migrate_schema()
                command.stamp(alembic_cfg, "001")
                command.upgrade(alembic_cfg, "head")
            else:
                # Brand-new empty DB: create_all() just ran, stamp at head
                command.stamp(alembic_cfg, "head")
            trans.commit()
        except Exception:
            trans.rollback()
            raise
        finally:
            if dbapi is not None:
                # Restore enforcement before the connection returns to the pool.
                dbapi.execute("PRAGMA foreign_keys=ON")


def init_db(engine: Engine) -> None:
    """Create all tables and run migrations. Safe to call repeatedly."""
    from bristlenose.server import models  # noqa: F401 — registers all tables

    Base.metadata.create_all(bind=engine)
    run_migrations(engine)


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
