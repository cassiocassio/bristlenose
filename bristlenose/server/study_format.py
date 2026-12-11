"""What format a study's database is in, decided before anything writes to it.

The rulebook is ``docs/design-schema-evolution.md``; this module is its R4, R9 and R10
for the database. Three jobs, in the order ``db.init_db`` uses them:

1. ``probe`` reads the database with a plain read-only SQLite connection and says what
   it is: empty, from before Alembic, behind this build, current, from a newer build, or
   not a Bristlenose study. Nothing is created, migrated or set (not even a pragma)
   until this has decided, so a study from a newer build is refused untouched.
2. ``repair_legacy_baseline`` completes revision 001's schema, which Alembic's ``001``
   migration assumes but never built, on a database from before Alembic (0.9.4 to 0.14.3)
   and on one that 0.14.4 to 0.15.x stamped ``001`` or ``002`` without building it.
   The SQL is frozen here, copied from what those releases wrote; it must never be
   generated from today's models (R5).
3. ``make_copy`` copies the database with SQLite's backup API, from the very connection
   that will upgrade it (so it is the same file, whatever happens to its path), and
   checks the copy; ``install_copy`` puts it in place once ``db.run_migrations`` has
   confirmed, under the write lock, that nothing changed since.

The upgrade itself runs in ``db.run_migrations``, inside one SQLite transaction.
"""

from __future__ import annotations

import logging
import os
import secrets
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

logger = logging.getLogger(__name__)

#: The copy made before an upgrade, beside the database, one per revision upgraded
#: from (``pre-upgrade-from-005.sqlite``, ``pre-upgrade-from-pre-alembic.sqlite``): a
#: later upgrade never overwrites an earlier one's copy. Never named ``bristlenose.db*``,
#: so nothing that looks for a study's database (the Mac's readers, the stray-database
#: check) can open it.
BACKUP_PREFIX = "pre-upgrade-from-"


def backup_path(db_path: Path, revision: str | None) -> Path:
    return db_path.with_name(f"{BACKUP_PREFIX}{revision or 'pre-alembic'}.sqlite")

#: Tables every Bristlenose study database has had since 0.9.4. A database without them
#: is not a study, whatever else it holds.
_IDENTITY_TABLES = frozenset({"projects", "quotes"})


class StudyFormat(Enum):
    EMPTY = "empty"  # no file, or no tables and no stamp we can't read: a new study
    PRE_ALEMBIC = "pre-alembic"  # 0.9.4–0.14.3, or one a failed earlier open half-stamped
    BEHIND = "behind"  # a revision this build knows, older than its head
    CURRENT = "current"  # this build's head
    NEWER = "newer"  # a revision this build does not ship
    NOT_A_STUDY = "not-a-study"  # tables, but not Bristlenose's


@dataclass(frozen=True)
class Probe:
    format: StudyFormat
    revision: str | None
    tables: frozenset[str]


class StudyUpgradeError(RuntimeError):
    """An upgrade could not be done safely, and the study was left as it was.

    Carries no path and no study content: the message is shown to the researcher.
    """


class NotAStudyError(RuntimeError):
    """The database file is not a Bristlenose study's. Nothing was changed."""


def read_only_uri(db_path: Path) -> str:
    """The URI that opens ``db_path`` read-only, whatever its folder is called.

    ``as_uri()`` percent-encodes the path. Interpolated raw, a ``#`` or ``?`` in a
    folder name ("Round #2") ends the path early and drops ``mode=ro``, and SQLite
    creates an empty database at the shortened path: the probe then read a real
    study as empty (found 10 Dec 2026; N197 is the same trap in the writer).
    """
    return db_path.absolute().as_uri() + "?mode=ro"


def probe(db_path: Path | None, known: set[str], head: str,
          con: sqlite3.Connection | None = None) -> Probe:
    """Decide what the database is, without writing anything.

    ``db_path`` is read through a fresh ``mode=ro`` connection that sets no pragma. An
    in-memory database (tests) has no path, so the caller passes its connection.
    """
    own = con is None
    if con is None:
        if db_path is None or not db_path.exists() or db_path.stat().st_size == 0:
            return Probe(StudyFormat.EMPTY, None, frozenset())
        con = sqlite3.connect(read_only_uri(db_path), uri=True)
    try:
        tables = frozenset(r[0] for r in con.execute(
            "select name from sqlite_master where type='table' and name not like 'sqlite_%'"))
        user = tables - {"alembic_version"}
        if not user:
            # A version stamp with nothing beside it is still a stamp: one this build
            # doesn't know means a newer build made it, so it is refused untouched
            # rather than filled in by create_all (found by review, 11 Dec 2026).
            stamps = ([r[0] for r in con.execute("select version_num from alembic_version")]
                      if "alembic_version" in tables else [])
            if any(rev not in known for rev in stamps):
                return Probe(StudyFormat.NEWER, stamps[0], tables)
            return Probe(StudyFormat.EMPTY, None, tables)
        if not _IDENTITY_TABLES <= user:
            return Probe(StudyFormat.NOT_A_STUDY, None, tables)
        if "alembic_version" not in tables:
            return Probe(StudyFormat.PRE_ALEMBIC, None, tables)
        revs = [r[0] for r in con.execute("select version_num from alembic_version")]
    finally:
        if own:
            con.close()
    if not revs:
        # A version table with no row and the old tables beside it: an open by an
        # older build stamped a pre-Alembic study and failed, and its rollback kept the
        # table but not the row (the DDL was outside the transaction). Same as before.
        return Probe(StudyFormat.PRE_ALEMBIC, None, tables)
    if len(revs) > 1:
        return Probe(StudyFormat.NOT_A_STUDY, None, tables)
    rev = revs[0]
    if rev == head:
        return Probe(StudyFormat.CURRENT, rev, tables)
    if rev in known:
        return Probe(StudyFormat.BEHIND, rev, tables)
    return Probe(StudyFormat.NEWER, rev, tables)


# --- the frozen pre-Alembic baseline -----------------------------------------------------
#
# Revision 001 is "the schema 0.14.4 created", and its migration is a no-op. Studies from
# 0.9.4 to 0.14.3 got there only if a later pre-Alembic release's ``create_all`` added the
# missing tables and its ``_migrate_schema`` added the missing columns; 0.14.4 removed
# both, so a 0.12.2 study was stamped 001 without ``quote_tags.source`` and migration 003
# failed on it (found 10 Dec 2026 on two real studies and by the corpus test). FROZEN:
# copied from what 0.13.0 wrote and from ``_migrate_schema`` in v0.14.3; never edit.

_LEGACY_TABLES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("autocode_jobs", (
        "CREATE TABLE autocode_jobs (\n\tid INTEGER NOT NULL, \n\tproject_id INTEGER NOT NULL, "
        "\n\tframework_id VARCHAR(50) NOT NULL, \n\tstatus VARCHAR(20) NOT NULL, \n\ttotal_quotes "
        "INTEGER NOT NULL, \n\tprocessed_quotes INTEGER NOT NULL, \n\tproposed_count INTEGER NOT "
        "NULL, \n\terror_message TEXT NOT NULL, \n\tllm_provider VARCHAR(50) NOT NULL, \n\tllm_model "
        "VARCHAR(100) NOT NULL, \n\tinput_tokens INTEGER NOT NULL, \n\toutput_tokens INTEGER NOT "
        "NULL, \n\tstarted_at DATETIME NOT NULL, \n\tcompleted_at DATETIME, \n\tPRIMARY KEY (id), "
        "\n\tCONSTRAINT uq_autocode_project_framework UNIQUE (project_id, framework_id), "
        "\n\tFOREIGN KEY(project_id) REFERENCES projects (id)\n)",
        "CREATE INDEX ix_autocode_jobs_project_id ON autocode_jobs (project_id)",
    )),
    ("proposed_tags", (
        "CREATE TABLE proposed_tags (\n\tid INTEGER NOT NULL, \n\tjob_id INTEGER NOT NULL, "
        "\n\tquote_id INTEGER NOT NULL, \n\ttag_definition_id INTEGER NOT NULL, \n\tconfidence "
        "FLOAT NOT NULL, \n\trationale TEXT NOT NULL, \n\tstatus VARCHAR(20) NOT NULL, "
        "\n\treviewed_at DATETIME, \n\tPRIMARY KEY (id), \n\tCONSTRAINT uq_proposed_tag_job_quote "
        "UNIQUE (job_id, quote_id), \n\tFOREIGN KEY(job_id) REFERENCES autocode_jobs (id), "
        "\n\tFOREIGN KEY(quote_id) REFERENCES quotes (id), \n\tFOREIGN KEY(tag_definition_id) "
        "REFERENCES tag_definitions (id)\n)",
        "CREATE INDEX ix_proposed_tags_quote_id ON proposed_tags (quote_id)",
        "CREATE INDEX ix_proposed_tags_job_id ON proposed_tags (job_id)",
    )),
    ("elaboration_caches", (
        "CREATE TABLE elaboration_caches (\n\tid INTEGER NOT NULL, \n\tproject_id INTEGER NOT "
        "NULL, \n\tsignal_key VARCHAR(500) NOT NULL, \n\tcontent_hash VARCHAR(64) NOT NULL, "
        "\n\tsignal_name VARCHAR(200) NOT NULL, \n\tpattern VARCHAR(20) NOT NULL, \n\telaboration "
        "TEXT NOT NULL, \n\tcreated_at DATETIME NOT NULL, \n\tPRIMARY KEY (id), \n\tCONSTRAINT "
        "uq_elaboration_project_signal UNIQUE (project_id, signal_key)\n)",
        "CREATE INDEX ix_elaboration_caches_project_id ON elaboration_caches (project_id)",
    )),
    ("hidden_tag_groups", (
        "CREATE TABLE hidden_tag_groups (\n\tid INTEGER NOT NULL, \n\tproject_id INTEGER NOT "
        "NULL, \n\tgroup_name VARCHAR(200) NOT NULL, \n\thidden_at DATETIME NOT NULL, \n\tPRIMARY "
        "KEY (id), \n\tCONSTRAINT uq_hidden_tag_group UNIQUE (project_id, group_name), "
        "\n\tFOREIGN KEY(project_id) REFERENCES projects (id)\n)",
    )),
)

#: (table, column, the ALTER v0.14.3's ``_migrate_schema`` ran), in its order.
_LEGACY_COLUMNS: tuple[tuple[str, str, str], ...] = (
    ("codebook_groups", "framework_id",
     "ALTER TABLE codebook_groups ADD COLUMN framework_id VARCHAR(50)"),
    ("quotes", "segment_index", "ALTER TABLE quotes ADD COLUMN segment_index INTEGER DEFAULT -1"),
    ("transcript_segments", "segment_index",
     "ALTER TABLE transcript_segments ADD COLUMN segment_index INTEGER DEFAULT -1"),
    ("transcript_segments", "words_json",
     "ALTER TABLE transcript_segments ADD COLUMN words_json TEXT"),
    ("sessions", "thumbnail_path", "ALTER TABLE sessions ADD COLUMN thumbnail_path VARCHAR(500)"),
    ("quote_tags", "source", "ALTER TABLE quote_tags ADD COLUMN source VARCHAR(20) DEFAULT 'human'"),
)


def missing_baseline(
    tables: set[str], columns_of: Callable[[str], set[str]],
) -> list[tuple[str, tuple[str, ...]]]:
    """What revision 001's frozen baseline has that this study lacks, as (what, SQL).

    Empty for every study made by 0.14.4 or later on an empty file. Not empty for a
    study from before Alembic, and for one that a release from 0.14.4 to 0.49.0 opened
    and stamped 001 blind: 0.14.4 and 0.15.x left those at 001 or 002 (c19 of the
    maintainer's trial studies, 10 Dec 2026); later releases failed at 003 and left
    them unstamped. The chained fixtures hold every such state. No migration drops any
    of these tables or columns, so adding them at any revision is safe.
    """
    user = tables - {"alembic_version"}
    if not user:
        return []
    missing: list[tuple[str, tuple[str, ...]]] = []
    for table, statements in _LEGACY_TABLES:
        if table not in tables:
            missing.append((f"table {table}", statements))
    for table, column, sql in _LEGACY_COLUMNS:
        if table in tables and column not in columns_of(table):
            missing.append((f"column {table}.{column}", (sql,)))
    return missing


def repair_legacy_baseline(
    execute: Callable[[str], object], tables: set[str], columns_of: Callable[[str], set[str]],
) -> list[str]:
    """Add whatever of revision 001's baseline is missing (``missing_baseline``).

    ``execute(sql)`` runs a statement inside the caller's transaction; ``columns_of(t)``
    returns a table's column names. Only adds: a table or column already there is left
    exactly as it is. Returns what it added.
    """
    done: list[str] = []
    for what, statements in missing_baseline(tables, columns_of):
        for sql in statements:
            execute(sql)
        done.append(what)
    return done


# --- the pre-upgrade copy ------------------------------------------------------------------

def _counts(con: sqlite3.Connection) -> dict[str, int]:
    names = [r[0] for r in con.execute(
        "select name from sqlite_master where type='table' and name not like 'sqlite_%'")]
    return {t: con.execute(f'select count(*) from "{t}"').fetchone()[0] for t in names}


def _backup_into(src: sqlite3.Connection, out: sqlite3.Connection) -> None:
    """SQLite's online backup: a consistent copy, the write-ahead log included."""
    src.backup(out)


_COPY_FAILED = ("Bristlenose could not make a safe copy of this study before updating it, "
                "so it left the study as it was. Check there is free space on the disk.")


class CopyChangedError(StudyUpgradeError):
    """The copy's rows differ from the study's: another connection wrote meanwhile.

    ``run_migrations`` copies again when ``PRAGMA data_version`` confirms a commit
    landed; otherwise it is a bad copy and the upgrade does not start (review, 11 Dec).
    """


_MOVED = ("This study was moved while Bristlenose was opening it, so Bristlenose left "
          "it as it was. Open it again.")


def file_identity(path: str | Path) -> tuple[int, int] | None:
    """The file at ``path`` now (device, inode), or None if there is none."""
    try:
        st = os.stat(path)
    except OSError:
        return None
    return (st.st_dev, st.st_ino)


def make_copy(src: sqlite3.Connection, db_path: Path) -> Path:
    """Copy the database ``src`` is connected to, and check the copy. Returns its path.

    ``src`` is the connection that will run the upgrade, outside any transaction (the
    backup API can't read through a connection holding its own write lock). Copying
    from it rather than reopening ``db_path`` means the copy is of the file being
    upgraded even if the study's folder was swapped meanwhile (a Re-analyse restore).
    The copy goes to a ``.partial`` name; ``install_copy`` moves it into place. Raises
    ``StudyUpgradeError`` (and the upgrade does not start) if it can't be made.
    """
    # Its own name per attempt: two processes opening one old study copy at once
    # (the race test caught a shared name, 11 Dec 2026).
    tmp = db_path.with_name(
        f"{BACKUP_PREFIX}{os.getpid()}-{secrets.token_hex(4)}.sqlite.partial")
    from bristlenose.utils.fs import open_private

    try:
        # Owner-only, like the database it copies: participant names and every quote
        # (review, 11 Dec 2026: the copy was created at the umask, readable by all).
        os.close(open_private(tmp, os.O_WRONLY | os.O_CREAT))
        out = sqlite3.connect(tmp)
        try:
            _backup_into(src, out)
            # One self-contained file: the copy inherits the study's WAL mode, and a
            # copy in WAL mode grows -wal and -shm files beside it when read.
            out.execute("PRAGMA journal_mode=DELETE")
            ok = out.execute("pragma integrity_check").fetchone()[0]
            same = _counts(out) == _counts(src)
        finally:
            out.close()
    except (OSError, sqlite3.Error) as exc:
        tmp.unlink(missing_ok=True)
        raise StudyUpgradeError(_COPY_FAILED) from exc
    if ok != "ok":
        tmp.unlink(missing_ok=True)
        raise StudyUpgradeError(_COPY_FAILED)
    if not same:
        tmp.unlink(missing_ok=True)
        raise CopyChangedError(_COPY_FAILED)
    return tmp


def install_copy(tmp: Path, db_path: Path, revision: str | None) -> Path:
    dest = backup_path(db_path, revision)
    try:
        tmp.replace(dest)
    except OSError as exc:
        tmp.unlink(missing_ok=True)
        raise StudyUpgradeError(_COPY_FAILED) from exc
    logger.info("study database copied before upgrade to %s", dest.name)
    return dest


def discard_copy(tmp: Path | None) -> None:
    if tmp is not None:
        tmp.unlink(missing_ok=True)
