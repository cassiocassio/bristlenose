"""Which sessions a run left out: the one thing that may delete a session.

An import rebuilds a study's sessions from the files the last run wrote. It used to
delete every session it could not find a transcript for, with its quotes, stars, tags
and edits, so a moved, unsynced or half-copied output folder cost the researcher their
work. Now the run says what it removed: once ingest has found its recordings, and
before it prunes the files of the sessions it no longer has, it stamps
``removed_by_run_at`` on each of the study's sessions it did not take in, and clears the
stamp on each it did. The authority is "this run's ingest did not find the recording".
An import deletes a session only if it is stamped and its files are gone
(``importer._cleanup_stale_data``). Removing a recording, or withdrawing a participant's
consent, and running again still removes the session; nothing else does.

The record is in the study's database, not a file beside it (rulebook R15,
docs/design-schema-evolution.md plan step 3).
"""

from __future__ import annotations

import logging
import sqlite3
from collections.abc import Iterable
from datetime import datetime, timezone
from pathlib import Path

logger = logging.getLogger(__name__)


def _anything_to_record(db_file: Path, keep: set[str]) -> bool:
    """Would recording change anything? Read through a read-only connection."""
    from bristlenose.server.study_format import read_only_uri

    con = sqlite3.connect(read_only_uri(db_file), uri=True)
    try:
        columns = {row[1] for row in con.execute("PRAGMA table_info(sessions)")}
        if not columns:
            return False  # no sessions table: nothing imported yet
        if "removed_by_run_at" in columns:
            rows = con.execute("SELECT session_id, removed_by_run_at FROM sessions").fetchall()
        else:  # a study from before migration 030: nothing is stamped
            rows = [(sid, None) for (sid,) in con.execute("SELECT session_id FROM sessions")]
    finally:
        con.close()
    return any((sid in keep) == (stamp is not None) for sid, stamp in rows)


def record_this_runs_sessions(output_dir: Path, session_ids: Iterable[str]) -> bool:
    """Stamp the study's sessions this run left out; clear the stamp on the rest.

    Call once a run has its final list of sessions, before it prunes the files of the
    ones it left out. Returns False if the record could not be written, and the caller
    then keeps those files: a session with its files and no stamp stays in the report,
    which is the safe way round. No database yet means nothing has been imported, so
    there is nothing to protect and nothing to delete: True.

    Every project row in the study's own database is this study's (a fork from before
    the study marker at most), so the stamp is not narrowed to one of them.

    The database is read read-only first, and opened (which may upgrade it, rulebook
    R10) only when there is a stamp to set or clear: a run that removed nothing leaves
    the study's format alone, so an older build can still open it (Fable review, 11 Dec).
    """
    db_file = output_dir / ".bristlenose" / "bristlenose.db"
    if not db_file.is_file():
        return True
    keep = set(session_ids)
    try:
        if not _anything_to_record(db_file, keep):
            return True
    except sqlite3.Error:
        logger.exception("could not read the study's sessions to record which this run left out")
        return False
    try:
        from sqlalchemy.orm import Session as DBSession

        from bristlenose.server.db import get_engine, init_db, sqlite_url
        from bristlenose.server.models import Session as SessionModel

        engine = get_engine(sqlite_url(db_file))
        try:
            init_db(engine)  # this build opening the study: upgraded under the rulebook
            with DBSession(engine) as db:
                now = datetime.now(timezone.utc)
                left_out = db.query(SessionModel).filter(
                    SessionModel.session_id.notin_(keep),
                    SessionModel.removed_by_run_at.is_(None),
                ).update({SessionModel.removed_by_run_at: now}, synchronize_session=False)
                db.query(SessionModel).filter(
                    SessionModel.session_id.in_(keep),
                    SessionModel.removed_by_run_at.isnot(None),
                ).update({SessionModel.removed_by_run_at: None}, synchronize_session=False)
                db.commit()
        finally:
            engine.dispose()
    except Exception:
        logger.exception(
            "could not record which sessions this run left out; their files are kept, "
            "and so are the sessions, until a run can record it",
        )
        return False
    if left_out:
        logger.info("this run left out %d session(s) of the study; recorded", left_out)
    return True
