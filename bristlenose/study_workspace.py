"""Opt-in checkpoint-copy identity; not workspace admission or crash recovery.

Only an explicitly registered, machine-private destination uses this API.
Ordinary study copies never discover this metadata or inherit its identity mode.
Callers still own lifecycle/exclusivity, current policy and media capabilities.
"""
from __future__ import annotations

import json
import logging
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from bristlenose import study_checkpoint as cp

_binding: ContextVar[tuple[Path, str] | None] = ContextVar("checkpoint_workspace_identity", default=None)
BASE_RECORD = "base-checkpoint.json"
ORIGIN_RECORD = "workspace-origin.json"
logger = logging.getLogger(__name__)


class WorkspaceOrigin(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    schema_version: int = Field(alias="schema", ge=1, le=1)
    protected_root: str
    base_fingerprint: cp.Digest

    @field_validator("protected_root")
    @classmethod
    def absolute_root(cls, value: str) -> str:
        if not Path(value).is_absolute():
            raise ValueError("absolute source root required")
        return value


class CheckpointWorkspace(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    directory: Path
    protected_root: Path
    base: cp.ReportCheckpoint

    @property
    def root(self) -> Path:
        return self.directory / "bristlenose-output"

    def validate_identity(self) -> None:
        """Validate current local identity, allowing saved curation to differ from base.

        The SQLite backup is allowed only because this is caller-owned private
        working storage. Never use this check to open a protected original.
        """
        root = self.root.resolve(strict=True)
        protected = self.protected_root
        if not protected.is_absolute():
            raise cp.CheckpointError("invalid_workspace_origin")
        if root.is_relative_to(protected) or protected.is_relative_to(root):
            raise cp.CheckpointError("workspace_overlaps_source")
        marker = json.loads(cp.read_bytes(cp._path(root, ".bristlenose/study.json")))
        if (not isinstance(marker, dict) or type(marker.get("schema")) is not int
                or marker.get("schema") != 1 or marker.get("study_id") != self.base.study_id):
            raise cp.CheckpointError("workspace_identity_changed")
        database = cp._path(root, ".bristlenose/bristlenose.db")
        for path in (database, Path(str(database) + "-wal"), Path(str(database) + "-shm")):
            if path.exists() and cp._regular(path).st_nlink != 1:
                raise cp.CheckpointError("workspace_shared_database_file")
        data = cp._database_bytes(database, cp.READ_TIMEOUT)
        with tempfile.TemporaryDirectory(prefix="bristlenose-workspace-identity-") as folder:
            copied = Path(folder) / "database.db"
            cp._write_new(copied, data)
            cp._check_database(copied, self.base.study_id)

    @contextmanager
    def _identity_binding(self) -> Iterator[None]:
        self.validate_identity()
        token = _binding.set((self.root.resolve(strict=True), self.base.study_id))
        try:
            yield
        finally:
            _binding.reset(token)


def preserves_identity(root: Path, study_id: str) -> bool:
    bound = _binding.get()
    return bound is not None and bound == (root.resolve(), study_id)


def stage_workspace(publication: Path, directory: Path, *, protected_root: Path,
                    expected_study_id: str) -> CheckpointWorkspace:
    """Create a fresh caller-owned private copy; never overwrite previous work."""
    directory = directory.resolve()
    protected = protected_root.resolve(strict=True)
    if directory.is_relative_to(protected) or protected.is_relative_to(directory):
        raise cp.CheckpointError("workspace_overlaps_source")
    directory.mkdir(parents=True, exist_ok=False, mode=0o700)
    try:
        record = cp.stage(publication, directory / "bristlenose-output",
                          expected_study_id=expected_study_id, protected_root=protected_root,
                          required_paths=frozenset({".bristlenose/bristlenose.db", ".bristlenose/study.json"}))
    except BaseException:
        try:
            directory.rmdir()  # Only this invocation's empty outer directory.
        except OSError:
            logger.warning("Failed workspace staging retained %s; cleanup could not remove it",
                           directory, exc_info=True)
        raise
    # A completed copy is retained on later metadata failure, never restaged
    # over. Atomic metadata avoids accepting a torn base record on clean load.
    cp._replace_record(directory / BASE_RECORD, record)
    origin = WorkspaceOrigin(schema=1, protected_root=str(protected), base_fingerprint=record.fingerprint())
    cp._replace_metadata(directory / ORIGIN_RECORD, origin.model_dump_json(by_alias=True).encode("utf-8"))
    workspace = load_workspace(directory, expected_study_id=expected_study_id)
    from bristlenose.study_workspace_owner import _initial_lifetime
    from bristlenose.study_workspace_read import retain_initial_report

    retain_initial_report(workspace)
    _initial_lifetime(workspace)
    return workspace


def load_workspace(directory: Path, *, expected_study_id: str) -> CheckpointWorkspace:
    """Load after clean stop; never restage over committed edits.

    This establishes identity, not exclusive ownership or permission to edit.
    Crash/child-worker recovery and pending newer versions require their own gate.
    """
    directory = directory.resolve(strict=True)
    record = cp.read_record(cp._path(directory, BASE_RECORD))
    if record.study_id != expected_study_id:
        raise cp.CheckpointError("wrong_study")
    def pairs(items: list[tuple[str, object]]) -> dict[str, object]:
        result: dict[str, object] = {}
        for key, value in items:
            if key in result:
                raise cp.CheckpointError("invalid_workspace_origin")
            result[key] = value
        return result

    try:
        origin = WorkspaceOrigin.model_validate(json.loads(
            cp.read_bytes(cp._path(directory, ORIGIN_RECORD)), object_pairs_hook=pairs,
        ))
    except (ValueError, ValidationError) as exc:
        raise cp.CheckpointError("invalid_workspace_origin") from exc
    if origin.base_fingerprint != record.fingerprint():
        raise cp.CheckpointError("workspace_base_changed")
    # Staging recorded the canonical boundary. Loading never probes an absent
    # or inaccessible original just to establish the private copy's identity.
    workspace = CheckpointWorkspace(directory=directory, protected_root=Path(origin.protected_root), base=record)
    workspace.validate_identity()
    return workspace
