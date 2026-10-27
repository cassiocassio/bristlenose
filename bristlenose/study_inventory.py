"""Explicit report-output inventory for the opt-in producer capture pilot.

Every file in the output folder is classified. Unknown INTERNAL state refuses
capture; no blind copy of private re-identification/diagnostic material. User
files, recordings and existing export folders are classified but not ingested.
"""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict

from bristlenose import study_checkpoint as cp
from bristlenose.study_producer import ProducerBoundary, ProducerSeal
from bristlenose.utils.fs import is_os_metadata


class InventoryEntry(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True)
    path: str
    role: Literal["database", "report", "resource", "operational", "private", "user_file"]
    subtree: bool = False


class InputReference(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True)
    path: str
    file_type: str
    recorded_size: int
    # Metadata references only; checkpoint hashes do not pin recording bytes.


class ReportInventory(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True)
    entries: tuple[InventoryEntry, ...]
    external_inputs: tuple[InputReference, ...] = ()

    @property
    def required(self) -> frozenset[str]:
        return frozenset(e.path for e in self.entries if e.role in {"database", "report", "resource"})


def _role(path: str) -> str:
    if path == ".bristlenose/bristlenose.db":
        return "database"
    if path in {".bristlenose/pii_summary.txt", ".bristlenose/llm-calls.jsonl"}:
        return "private"
    if path.startswith((".bristlenose/checkpoints/", ".bristlenose/records/", ".bristlenose/temp/")):
        return "operational"
    if path.startswith((".bristlenose/bristlenose.db-", ".bristlenose/bristlenose.log")):
        return "operational"
    if path in {"index.html", ".bristlenose/run.pid", ".bristlenose/pipeline-events.jsonl",
                ".bristlenose/report-checkpoint.json", ".bristlenose/pipeline-manifest.resume.json"}:
        return "operational"
    if path in {"people.yaml", "bristlenose-study.txt", ".bristlenose/study.json",
                ".bristlenose/sessions.json", ".bristlenose/carried-starts.json",
                ".bristlenose/pipeline-manifest.json"}:
        return "report"
    if path.startswith(("transcripts-raw/", "transcripts-cooked/", "sessions/")):
        return "report"
    if path.startswith("assets/"):
        # Reuse the actual report route contract; do not turn a stray key or
        # diagnostic file in assets into a new persistent report resource.
        from bristlenose.server.app import _REPORT_ASSET_EXTENSIONS
        if any(part.startswith(".") for part in Path(path).parts):
            return "private"
        return "resource" if Path(path).suffix.lower() in _REPORT_ASSET_EXTENSIONS else "user_file"
    if path.startswith(".bristlenose/intermediate/"):
        if path.startswith((".bristlenose/intermediate/scene-strips/",
                            ".bristlenose/intermediate/turn-frames/",
                            ".bristlenose/intermediate/screen-text/")):
            return "resource"
        if path.endswith(".json"):
            return "report"
        raise cp.CheckpointError("unclassified_internal_file")
    if path.startswith(".bristlenose/"):
        raise cp.CheckpointError("unclassified_internal_file")
    if "/" not in path and path.startswith("bristlenose-") and path.endswith(("-report.html", "-report.md")):
        return "report"
    return "user_file"


def inventory(root: Path) -> ReportInventory:
    root = root.resolve(strict=True)
    entries = []

    def unreadable(error: OSError) -> None:
        raise cp.CheckpointError("inventory_unreadable") from error

    for folder, directories, filenames in os.walk(root, followlinks=False, onerror=unreadable):
        base = Path(folder)
        for name in list(directories):
            path = base / name
            relative = path.relative_to(root).as_posix()
            if relative in {".bristlenose/checkpoints", ".bristlenose/records", ".bristlenose/temp"}:
                entries.append(InventoryEntry(path=relative, role="operational", subtree=True))
                directories.remove(name)
            elif path.is_symlink():
                raise cp.CheckpointError("symlink")
        for name in sorted(filenames):
            path = base / name
            relative = path.relative_to(root).as_posix()
            role = "operational" if is_os_metadata(path) else _role(relative)
            if role in {"database", "report", "resource"} and path.is_symlink():
                raise cp.CheckpointError("symlink")
            entries.append(InventoryEntry.model_validate({"path": relative, "role": role}))
    found = ReportInventory(entries=tuple(entries))
    if not {".bristlenose/bristlenose.db", ".bristlenose/study.json"}.issubset(found.required):
        raise cp.CheckpointError("missing_report_baseline")
    # Read metadata from an independent DB backup, not the external recordings.
    # This also includes subtitle/document source references, not just video.
    data = cp._database_bytes(root / ".bristlenose/bristlenose.db", cp.READ_TIMEOUT)
    with tempfile.TemporaryDirectory(prefix="bristlenose-inventory-") as directory:
        database = Path(directory) / "database.db"
        cp._write_new(database, data)
        with closing(sqlite3.connect(database.as_uri() + "?immutable=1", uri=True)) as db:
            references = tuple(InputReference(path=row[0], file_type=row[1], recorded_size=row[2])
                               for row in db.execute("SELECT path, file_type, size_bytes FROM source_files"))
    return found.model_copy(update={"external_inputs": references})


def _validate_content(root: Path, selected: ReportInventory, study_id: str) -> None:
    # Validate syntax and identity of all selected JSON, and YAML used for future
    # analysis. Format-specific image/cache policy still belongs to its reader.
    from bristlenose.people import read_people_file

    for entry in selected.entries:
        if entry.path not in selected.required or entry.role == "database":
            continue
        path = root / entry.path
        if path.suffix == ".json":
            try:
                value = json.loads(cp.read_bytes(path, limit=cp.MAX_FILE_BYTES))
            except (ValueError, RecursionError) as exc:
                raise cp.CheckpointError("invalid_report_json") from exc
            if entry.path == ".bristlenose/study.json" and (
                not isinstance(value, dict) or type(value.get("schema")) is not int
                or value.get("schema") != 1 or value.get("study_id") != study_id
            ):
                raise cp.CheckpointError("wrong_study")
        if entry.path == "people.yaml":
            data = cp.read_bytes(path, limit=cp.MAX_FILE_BYTES)
            with tempfile.TemporaryDirectory(prefix="bristlenose-people-check-") as directory:
                copied_root = Path(directory)
                cp._write_new(copied_root / "people.yaml", data)
                _, problem = read_people_file(copied_root)
                if problem is not None:
                    raise cp.CheckpointError("invalid_people_yaml")


def require_finished_report(root: Path) -> None:
    """Shared lifecycle precondition for publication and local read capture."""
    from bristlenose.run_condition import RunStateEnum, read_condition

    for name in ("pipeline-events.jsonl", "pipeline-manifest.json"):
        path = root / ".bristlenose" / name
        if path.exists():
            cp.read_bytes(path, limit=cp.MAX_FILE_BYTES)
    condition = read_condition(root)
    if condition.report is None or (condition.latest is not None
                                   and condition.latest.state != RunStateEnum.COMPLETED):
        raise cp.CheckpointError("report_not_finished")


def verify_report_capture(root: Path, selected: ReportInventory, record: cp.ReportCheckpoint) -> None:
    """Compare the complete required inventory and captured bytes; no authority grant."""
    current = inventory(root)
    if current.required != selected.required:
        raise cp.CheckpointError("inventory_changed")
    for entry in record.files:
        path = root / entry.path
        data = (cp._database_bytes(path, cp.READ_TIMEOUT) if entry.kind == "database"
                else cp.read_bytes(path, limit=cp.MAX_FILE_BYTES))
        if len(data) != entry.size or hashlib.sha256(data).hexdigest() != entry.sha256:
            raise cp.CheckpointError("source_changed_during_capture")


def publish_report(
    boundary: ProducerBoundary, publication_dir: Path, *, machine_id: str,
    completed_at: str, previous_checkpoint_id: str | None = None,
    machine_name: str | None = None, run_id: str | None = None,
    expected_predecessor: cp.ReportCheckpoint | None = None,
) -> tuple[cp.ReportCheckpoint, ProducerSeal, ReportInventory]:
    """Drain/fence participating writers, classify ALL output files, then publish.

    Source stays sealed on success OR failure. Re-entry requires explicit local
    reopen with the returned seal. Failed captures need retained local recovery;
    there is no forced takeover, timeout unlock or default application activation.
    """
    require_finished_report(boundary.root)  # Do not close admission just to discover an unfinished run.
    seal = boundary.seal()
    require_finished_report(boundary.root)  # Recheck after fencing to close the local start/capture race.
    selected = inventory(boundary.root)
    _validate_content(boundary.root, selected, boundary.study_id)
    def validate_capture(record: cp.ReportCheckpoint) -> None:
        boundary.require_seal(seal)
        require_finished_report(boundary.root)
        verify_report_capture(boundary.root, selected, record)

    record = cp.publish(boundary.root, publication_dir, study_id=boundary.study_id,
                        machine_id=machine_id, machine_name=machine_name, run_id=run_id,
                        database=".bristlenose/bristlenose.db",
                        reports=tuple(sorted(selected.required - {".bristlenose/bristlenose.db"})),
                        completed_at=completed_at, previous_checkpoint_id=previous_checkpoint_id,
                        commit_guard=lambda: boundary.publishing(seal),
                        validate_capture=validate_capture, expected_predecessor=expected_predecessor)
    # Comparison detects selected bypass schedules, but is not an OS barrier
    # against noncooperating/native/raw writers between checks.
    return record, seal, selected
