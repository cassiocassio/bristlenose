"""Compare validated private read generations; never grant editing or adoption.

The initial staged generation is durable provenance, not a fresh startup baseline.
Only documented importer timestamps and relocated project paths are ignored.
Every other database column, schema object and required report file participates.
Unsent browser drafts are outside this evidence and need their own handover gate.
"""
from __future__ import annotations

from contextlib import closing
from itertools import zip_longest
from typing import Any

from pydantic import BaseModel, ConfigDict

from bristlenose.study_workspace import CheckpointWorkspace
from bristlenose.study_workspace_read import LocalReadSnapshot, ReadBinding, open_retained_report

# These are written by a no-edit real factory/importer open. Never omit an entire
# table or all timestamps: created_at and researcher-controlled fields still count.
_BOOKKEEPING = {
    "projects": frozenset({"input_dir", "output_dir", "imported_at"}),
    "quotes": frozenset({"last_imported_at"}),
    "screen_clusters": frozenset({"last_imported_at"}),
    "theme_groups": frozenset({"last_imported_at"}),
}


class LocalChanges(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    changed_files: tuple[str, ...]
    database_changed: bool

    @property
    def changed(self) -> bool:
        return bool(self.changed_files) or self.database_changed


def _quote(identifier: str) -> str:
    return '"' + identifier.replace('"', '""') + '"'


def _typed(row: tuple[Any, ...]) -> tuple[tuple[type, Any], ...]:
    return tuple((type(value), value) for value in row)


def _same_database(before: ReadBinding, after: ReadBinding) -> bool:
    # Engine creators supply mode=ro+immutable, query_only and the SQL authorizer.
    with closing(before.engine.raw_connection()) as left, closing(after.engine.raw_connection()) as right:
        schema_sql = "SELECT type, name, tbl_name, sql FROM sqlite_master ORDER BY type, name"
        schema = left.execute(schema_sql).fetchall()
        if schema != right.execute(schema_sql).fetchall():
            return False
        for pragma in ("application_id", "user_version"):
            if left.execute(f"PRAGMA {pragma}").fetchone() != right.execute(f"PRAGMA {pragma}").fetchone():
                return False
        for kind, name, _, _ in schema:
            if kind != "table":
                continue
            columns = [row[1] for row in left.execute(f"PRAGMA table_xinfo({_quote(name)})")
                       if row[1] not in _BOOKKEEPING.get(name, ())]
            if not columns:
                # Unknown empty projections must never imply equal user state.
                return False
            projection = ", ".join(_quote(column) for column in columns)
            order = ", ".join(f"{_quote(column)} COLLATE BINARY" for column in columns)
            query = f"SELECT {projection} FROM {_quote(name)} ORDER BY {order}"
            for a, b in zip_longest(left.execute(query), right.execute(query), fillvalue=None):
                if a is None or b is None or _typed(a) != _typed(b):
                    return False
    return True


def compare_local_report(workspace: CheckpointWorkspace, snapshot: LocalReadSnapshot) -> LocalChanges:
    """Compare saved frozen state to the original staged state, without rebasing.

    Both inputs are revalidated private immutable generations. A clean result
    does NOT prove no drafts, freshness, lineage, stopped clients or re-entry.
    Published local edits remain conservatively changed against this base until
    a future explicit acknowledged-baseline policy is implemented.
    """
    initial = open_retained_report(workspace)
    try:
        current = open_retained_report(workspace, snapshot)
        try:
            def files(binding: ReadBinding) -> dict[str, tuple[int, str, str]]:
                return {entry.path: (entry.size, entry.sha256, entry.kind)
                        for entry in binding.record.files if entry.kind != "database"}

            left, right = files(initial), files(current)
            changed = tuple(sorted(path for path in left.keys() | right.keys() if left.get(path) != right.get(path)))
            return LocalChanges(changed_files=changed, database_changed=not _same_database(initial, current))
        finally:
            current.engine.dispose()
    finally:
        initial.engine.dispose()
