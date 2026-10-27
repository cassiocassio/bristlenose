"""Machine-local memory of checkpoint announcements, not distributed ownership.

Caller supplies an explicit private state path. Never point it at a synced study.
Records metadata only; no report text, participant names, or payload cache. Keeping
an observed newer announcement survives incomplete delivery and process restart.
"""
from __future__ import annotations

import os
import sqlite3
from pathlib import Path
from uuid import UUID

from bristlenose.study_checkpoint import CheckpointError, ReportCheckpoint
from bristlenose.utils.fs import open_private

_APPLICATION_ID = 0x424E4350  # BNCP; do not initialise an unrelated SQLite database.
_STATE_VERSION = "1"


class ObservationStore:
    """Serialized local ledger. This is not an edit/authority grant."""
    def __init__(self, path: Path, study_id: str) -> None:
        if str(UUID(study_id)) != study_id:
            raise ValueError("expected canonical study UUID")
        self.path = path
        self.study_id = study_id

    def observe(self, record: ReportCheckpoint) -> None:
        """Remember valid metadata BEFORE payload validation; refuse known rollback.

        Unrelated/missing-bridge tips stay unresolved. Contradictory identity or
        cyclic evidence latches closed. No timestamp winner or automatic merge.
        A single transaction prevents two supported local callers losing memory.
        """
        if record.study_id != self.study_id:
            raise CheckpointError("wrong_study")
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        try:
            fd = open_private(self.path, os.O_CREAT | os.O_EXCL | os.O_RDWR)
        except FileExistsError:
            if self.path.is_symlink() or not self.path.is_file():
                raise CheckpointError("invalid_observation_store") from None
        else:
            os.close(fd)
        connection = sqlite3.connect(self.path, timeout=5, isolation_level=None)
        try:
            connection.execute("BEGIN IMMEDIATE")
            application = connection.execute("PRAGMA application_id").fetchone()[0]
            if application == 0:
                tables = connection.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'",
                ).fetchall()
                if tables:
                    raise CheckpointError("invalid_observation_store")
                connection.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
                connection.execute(
                    "CREATE TABLE announcements (id TEXT PRIMARY KEY, parent TEXT, digest TEXT NOT NULL)",
                )
                connection.executemany("INSERT INTO meta VALUES (?, ?)", [
                    ("schema", _STATE_VERSION), ("study_id", self.study_id), ("blocked", ""),
                ])
                connection.execute(f"PRAGMA application_id={_APPLICATION_ID}")
            elif application != _APPLICATION_ID:
                raise CheckpointError("invalid_observation_store")
            meta = dict(connection.execute("SELECT key, value FROM meta"))
            if meta.get("schema") != _STATE_VERSION or meta.get("study_id") != self.study_id:
                raise CheckpointError("invalid_observation_store")
            if meta.get("blocked") != "":
                raise CheckpointError("contradictory_announcements")
            prior = connection.execute(
                "SELECT parent, digest FROM announcements WHERE id=?", (record.checkpoint_id,),
            ).fetchone()
            if prior is not None and prior != (record.previous_checkpoint_id, record.fingerprint()):
                connection.execute("UPDATE meta SET value='identity_changed' WHERE key='blocked'")
                connection.commit()
                raise CheckpointError("contradictory_announcements")
            connection.execute("INSERT OR IGNORE INTO announcements VALUES (?, ?, ?)",
                               (record.checkpoint_id, record.previous_checkpoint_id, record.fingerprint()))
            parents = dict(connection.execute("SELECT id, parent FROM announcements"))
            checked: set[str] = set()
            for node in parents:
                visited = set()
                while node in parents and node not in checked:
                    if node in visited:
                        connection.execute("UPDATE meta SET value='cycle' WHERE key='blocked'")
                        connection.commit()
                        raise CheckpointError("contradictory_announcements")
                    visited.add(node)
                    node = parents[node]
                checked.update(visited)
            tips = set(parents) - set(parents.values())
            # Commit even a not-yet-usable announcement; a later stale record
            # cannot clear it just because its required data arrived first.
            connection.commit()
            if len(tips) != 1:
                raise CheckpointError("lineage_unresolved")
            if record.checkpoint_id not in tips:
                raise CheckpointError("older_checkpoint")
        except BaseException:
            if connection.in_transaction:
                connection.rollback()
            raise
        finally:
            connection.close()
