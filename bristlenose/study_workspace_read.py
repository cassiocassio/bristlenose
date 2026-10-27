"""Retained private report bytes and an immutable database binding for browsing.

No source reads after retention; no editing grant or media/agent policy inferred.
"""
from __future__ import annotations

import hashlib
import sqlite3
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict
from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.orm.attributes import set_committed_value
from sqlalchemy.pool import NullPool

from bristlenose import study_checkpoint as cp
from bristlenose.study_workspace import CheckpointWorkspace


class RetainedConnection(sqlite3.Connection):
    _bristlenose_read_only = True


READ_CACHE = "read-cache"


def retain_initial_report(workspace: CheckpointWorkspace) -> None:
    """Retain exact staged bytes before working mutations; never overwrite a cache."""
    publication = workspace.directory / READ_CACHE
    publication.mkdir(mode=0o700, exist_ok=False)
    destination = publication / "bristlenose-output"
    destination.mkdir(parents=True, mode=0o700)
    for entry in workspace.base.files:
        data = cp.read_bytes(cp._path(workspace.root, entry.path), limit=entry.size)
        if len(data) != entry.size or hashlib.sha256(data).hexdigest() != entry.sha256:
            raise cp.CheckpointError("retained_report_changed")
        cp._write_new(destination / entry.path, data)
    cp._check_database(destination / ".bristlenose/bristlenose.db", workspace.base.study_id)
    cp._replace_record(publication / cp.RECORD_NAME, workspace.base)


class ReadBinding(BaseModel):
    model_config = ConfigDict(frozen=True, arbitrary_types_allowed=True)
    root: Path
    record: cp.ReportCheckpoint
    engine: Engine
    factory: Any


def open_retained_report(workspace: CheckpointWorkspace) -> ReadBinding:
    """Validate retained private bytes, then open only that immutable DB."""
    directory = workspace.directory.resolve(strict=True)
    if directory.is_relative_to(workspace.protected_root) or workspace.protected_root.is_relative_to(directory):
        raise cp.CheckpointError("workspace_overlaps_source")
    publication = cp._path(directory, READ_CACHE)
    record = cp.read_record(cp._path(publication, cp.RECORD_NAME))
    if record != workspace.base:
        raise cp.CheckpointError("retained_report_changed")
    root = cp._path(publication, "bristlenose-output")
    for entry in record.files:
        path = cp._path(root, entry.path)
        if cp._regular(path).st_nlink != 1:
            raise cp.CheckpointError("retained_report_shared_file")
        data = cp.read_bytes(path, limit=entry.size)
        if len(data) != entry.size or hashlib.sha256(data).hexdigest() != entry.sha256:
            raise cp.CheckpointError("retained_report_changed")
    database = cp._path(root, ".bristlenose/bristlenose.db")
    cp._check_database(database, record.study_id)

    def connect() -> sqlite3.Connection:
        db = sqlite3.connect(database.as_uri() + "?mode=ro&immutable=1", uri=True,
                             check_same_thread=False, timeout=5, factory=RetainedConnection)
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA query_only=ON")

        def authorise(action: int, first: str | None, second: str | None,
                      name: str | None, trigger: str | None) -> int:
            denied = {sqlite3.SQLITE_INSERT, sqlite3.SQLITE_UPDATE, sqlite3.SQLITE_DELETE,
                      sqlite3.SQLITE_ATTACH, sqlite3.SQLITE_DETACH, sqlite3.SQLITE_ALTER_TABLE,
                      sqlite3.SQLITE_CREATE_TABLE, sqlite3.SQLITE_DROP_TABLE,
                      sqlite3.SQLITE_CREATE_INDEX, sqlite3.SQLITE_DROP_INDEX,
                      sqlite3.SQLITE_CREATE_TRIGGER, sqlite3.SQLITE_DROP_TRIGGER,
                      sqlite3.SQLITE_CREATE_VIEW, sqlite3.SQLITE_DROP_VIEW,
                      sqlite3.SQLITE_REINDEX, sqlite3.SQLITE_ANALYZE}
            if action in denied:
                return sqlite3.SQLITE_DENY
            if action == sqlite3.SQLITE_PRAGMA and second is not None and first not in {
                "table_info", "table_xinfo", "index_info", "index_xinfo", "index_list", "foreign_key_list",
            }:
                return sqlite3.SQLITE_DENY
            return sqlite3.SQLITE_OK

        db.set_authorizer(authorise)
        return db

    engine = create_engine("sqlite://", creator=connect, poolclass=NullPool)
    factory = sessionmaker(bind=engine, autoflush=False)

    def local_paths(session: Session, instance: Any) -> None:
        from bristlenose.server.models import Project

        if isinstance(instance, Project):
            # Report-file readers must not follow the original stored output path.
            # This changes only loaded ORM state, never the retained database.
            set_committed_value(instance, "output_dir", str(root))

    event.listen(factory, "loaded_as_persistent", local_paths)
    return ReadBinding(root=root, record=record, engine=engine, factory=factory)
