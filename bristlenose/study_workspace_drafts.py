"""Bounded recovery drafts in registered private workspace storage.

Not report data, a publication, a replay queue or editing authority. Retention is
owned with the private workspace: no browser-global cache, cloud copy or logging
of participant text. Callers must surface write failures and recover explicitly.
"""
from __future__ import annotations

import json
import os
import stat
from collections.abc import Iterator
from contextlib import contextmanager

from pydantic import BaseModel, ConfigDict, Field, field_validator

from bristlenose import study_checkpoint as cp
from bristlenose.study_workspace import (
    BASE_RECORD,
    ORIGIN_RECORD,
    CheckpointWorkspace,
    WorkspaceOrigin,
)
from bristlenose.utils.fs import open_private

MAX_DRAFTS = 128
MAX_DRAFT_BYTES = cp.MAX_RECORD_BYTES
MAX_DRAFT_KEYS = 4096


class _DraftStamp(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid", hide_input_in_errors=True)
    document_id: str
    generation: str
    field: str = Field(min_length=1, max_length=256)
    revision: str

    @field_validator("document_id", "generation", "revision")
    @classmethod
    def uuid(cls, value: str) -> str:
        return cp._uuid(value)


class RecoveryDraft(_DraftStamp):
    original: str = Field(max_length=65536)
    text: str = Field(max_length=65536)


class _Journal(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid", hide_input_in_errors=True)
    schema_version: int = Field(alias="schema", ge=1, le=1)
    study_id: str
    base_fingerprint: cp.Digest
    drafts: tuple[RecoveryDraft, ...] = Field(max_length=MAX_DRAFTS)
    cleared: tuple[_DraftStamp, ...] = Field(default=(), max_length=MAX_DRAFT_KEYS)


class WorkspaceDrafts:
    """Compare-and-replace drafts; stale saves/acks never clear newer typing.

    One stable local lock serializes cooperating instances. Missing first-use
    journal means empty; corrupt existing journals refuse rather than reset.
    This API alone makes no promise that current UI typing reaches this store.
    """
    def __init__(self, workspace: CheckpointWorkspace) -> None:
        self.workspace = workspace
        self.directory = workspace.directory.resolve(strict=True)
        protected = workspace.protected_root
        if self.directory.is_relative_to(protected) or protected.is_relative_to(self.directory):
            raise cp.CheckpointError("workspace_overlaps_source")
        if cp.read_record(cp._path(self.directory, BASE_RECORD)) != workspace.base:
            raise cp.CheckpointError("workspace_base_changed")
        origin = WorkspaceOrigin.model_validate_json(cp.read_bytes(cp._path(self.directory, ORIGIN_RECORD)))
        if origin.base_fingerprint != workspace.base.fingerprint() or origin.protected_root != str(protected):
            raise cp.CheckpointError("invalid_workspace_origin")

    @contextmanager
    def _locked(self) -> Iterator[None]:
        import fcntl

        path = cp._path(self.directory, "workspace-drafts.lock")
        fd = open_private(path, os.O_CREAT | os.O_RDWR)
        try:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                raise cp.CheckpointError("workspace_drafts_shared_file")
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise cp.CheckpointError("workspace_drafts_busy") from exc
            yield
        finally:
            os.close(fd)

    def _read(self) -> _Journal:
        path = cp._path(self.directory, "workspace-drafts.json")
        try:
            info = cp._regular(path)
        except FileNotFoundError:
            if cp._path(self.directory, "workspace-drafts.started").exists():
                raise cp.CheckpointError("workspace_drafts_missing") from None
            return _Journal(schema=1, study_id=self.workspace.base.study_id,
                            base_fingerprint=self.workspace.base.fingerprint(), drafts=())
        if info.st_nlink != 1:
            raise cp.CheckpointError("workspace_drafts_shared_file")
        raw = cp.read_bytes(path, limit=MAX_DRAFT_BYTES)
        try:
            def pairs(items: list[tuple[str, object]]) -> dict[str, object]:
                result: dict[str, object] = {}
                for key, value in items:
                    if key in result:
                        raise ValueError("duplicate draft key")
                    result[key] = value
                return result

            json.loads(raw, object_pairs_hook=pairs)
            journal = _Journal.model_validate_json(raw)
        except ValueError:
            raise cp.CheckpointError("workspace_drafts_invalid") from None
        if (journal.study_id != self.workspace.base.study_id
                or journal.base_fingerprint != self.workspace.base.fingerprint()):
            raise cp.CheckpointError("workspace_drafts_wrong_generation")
        entries = (*journal.drafts, *journal.cleared)
        keys = {(draft.document_id, draft.field) for draft in entries}
        if len(keys) != len(entries) or len(keys) > MAX_DRAFT_KEYS:
            raise cp.CheckpointError("workspace_drafts_invalid")
        return journal

    def _store(self, drafts: tuple[RecoveryDraft, ...], cleared: tuple[_DraftStamp, ...]) -> None:
        journal = _Journal(schema=1, study_id=self.workspace.base.study_id,
                           base_fingerprint=self.workspace.base.fingerprint(), drafts=drafts, cleared=cleared)
        data = journal.model_dump_json(by_alias=True).encode("utf-8")
        if len(data) > MAX_DRAFT_BYTES:
            raise cp.CheckpointError("record_too_large")
        started = cp._path(self.directory, "workspace-drafts.started")
        if not started.exists():
            path = cp._path(self.directory, "workspace-drafts.json")
            if not path.exists():
                # Only uninitialized empty state: make first-write failures
                # retryable without ever repairing missing acknowledged work.
                empty = _Journal(schema=1, study_id=self.workspace.base.study_id,
                                 base_fingerprint=self.workspace.base.fingerprint(), drafts=())
                cp._replace_metadata(path, empty.model_dump_json(by_alias=True).encode("utf-8"))
            cp._replace_metadata(started, b"draft-journal-v1\n")
        elif cp._regular(started).st_nlink != 1 or cp.read_bytes(started) != b"draft-journal-v1\n":
            raise cp.CheckpointError("workspace_drafts_invalid")
        cp._replace_metadata(cp._path(self.directory, "workspace-drafts.json"), data, limit=MAX_DRAFT_BYTES)

    def read(self) -> tuple[RecoveryDraft, ...]:
        with self._locked():
            return self._read().drafts

    def put(self, draft: RecoveryDraft, *, expected_revision: str | None) -> None:
        if expected_revision is not None:
            cp._uuid(expected_revision)
        with self._locked():
            journal = self._read()
            drafts = journal.drafts
            previous = next((item for item in drafts if (item.document_id, item.field)
                             == (draft.document_id, draft.field)), None)
            if previous == draft:
                return  # Exact retry after an uncertain acknowledgement.
            tombstone = next((item for item in journal.cleared if (item.document_id, item.field)
                              == (draft.document_id, draft.field)), None)
            predecessor = previous or tombstone
            if tombstone is not None and tombstone.revision == draft.revision:
                raise cp.CheckpointError("workspace_draft_revision_cleared")
            if (predecessor.revision if predecessor else None) != expected_revision:
                raise cp.CheckpointError("workspace_draft_revision_changed")
            if previous is not None and (previous.generation != draft.generation
                                          or previous.original != draft.original
                                          or previous.revision == draft.revision):
                raise cp.CheckpointError("workspace_draft_origin_changed")
            if predecessor is not None and predecessor.generation != draft.generation:
                raise cp.CheckpointError("workspace_draft_origin_changed")
            updated = tuple(item for item in drafts if item is not previous) + (draft,)
            cleared = tuple(item for item in journal.cleared if item is not tombstone)
            if len(updated) + len(cleared) > MAX_DRAFT_KEYS:
                raise cp.CheckpointError("workspace_drafts_full")
            if len(updated) > MAX_DRAFTS:
                raise cp.CheckpointError("workspace_drafts_full")
            self._store(updated, cleared)

    def acknowledge(self, document_id: str, field: str, *, revision: str) -> bool:
        """Remove only this exact saved/discarded revision; never replay it."""
        cp._uuid(document_id)
        cp._uuid(revision)
        with self._locked():
            journal = self._read()
            drafts = journal.drafts
            matching = next((item for item in drafts if item.document_id == document_id and item.field == field), None)
            if matching is None or matching.revision != revision:
                return False
            stamp = _DraftStamp(document_id=matching.document_id, generation=matching.generation,
                                field=matching.field, revision=matching.revision)
            self._store(tuple(item for item in drafts if item is not matching), journal.cleared + (stamp,))
            return True
