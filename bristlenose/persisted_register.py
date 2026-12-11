"""The register of persisted files, read at run time (docs/design-schema-evolution.md).

``bristlenose/data/persisted-files.json`` lists every file Bristlenose persists. Plan
step 4b reads it here: before anything is written to a study, every versioned file
whose entry says a newer version must be refused is read, and a study holding one
this build is too old for is refused, as a newer database is (R9). Without this,
``study.json`` at a newer ``schema`` reads as absent and an older build may mint the
study a new id (R7).

Only a version this build can see is newer than its own counts: a file that is
unreadable, or carries no version, or a version that isn't a whole number, is left to
its reader, which says what it makes of it. Nothing here writes a file; a newer file
is logged at INFO, so before logging is set up it prints nothing ahead of the
researcher's one line.
"""

from __future__ import annotations

import fnmatch
import json
import logging
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

REGISTER_PATH = Path(__file__).parent / "data" / "persisted-files.json"

@dataclass(frozen=True)
class VersionedFile:
    entry: str
    pattern: str  # relative to the output folder
    field: str
    current: int


@lru_cache(maxsize=1)
def refused_when_newer() -> tuple[VersionedFile, ...]:
    """The study's versioned files whose register entry refuses a newer version.

    An entry marked ``refuse`` that this can't turn into a file to probe raises,
    rather than quietly dropping out: a refusal nobody probes is a gate that can't
    fail (root CLAUDE.md, Gate policy).
    """
    data = json.loads(REGISTER_PATH.read_text(encoding="utf-8"))
    out: list[VersionedFile] = []
    for e in data["entries"]:
        versions: list[tuple[str, dict[str, Any]]] = []
        if isinstance(e.get("version"), dict) and "constant" in e["version"]:
            versions = [(p, e["version"]) for p in e["paths"]]
        for name, v in (e.get("versions") or {}).items():
            paths = [p for p in e["paths"] if p.rsplit("/", 1)[-1] == name]
            if not paths and v.get("on_newer") == "refuse":
                raise ValueError(f"{e['id']}: versions names {name}, which no path ends in")
            versions += [(p, v) for p in paths]
        for pattern, v in versions:
            if v.get("on_newer") != "refuse":
                continue
            if e["scope"] != "study" or e["root"] != "output":
                raise ValueError(f"{e['id']}: only a file in the output folder can refuse a study")
            if any(c in pattern.rpartition("/")[0] for c in "*?["):
                raise ValueError(f"{e['id']}: a refusing pattern may glob only its file name")
            out.append(VersionedFile(e["id"], pattern, v["field"], int(v["current"])))
    return tuple(out)


def _found_versions(path: Path, field: str) -> list[object]:
    """The version values a file carries: one for JSON, one a line for JSONL."""
    if path.suffix == ".jsonl":
        # Append-only: a newer build's lines are the last ones, so the whole file is
        # read, and each line decoded on its own, so one torn line (a crash mid-write)
        # doesn't hide the rest.
        found: list[object] = []
        for raw in path.read_bytes().splitlines():
            try:
                record = json.loads(raw.decode("utf-8", errors="replace"))
            except ValueError:
                continue
            if isinstance(record, dict) and field in record:
                found.append(record[field])
        return found
    data = json.loads(path.read_text(encoding="utf-8"))
    return [data[field]] if isinstance(data, dict) and field in data else []


def _matches(output_dir: Path, pattern: str) -> list[Path]:
    if not any(c in pattern for c in "*?["):
        candidate = output_dir / pattern
        return [candidate] if candidate.is_file() else []
    folder, _, name = pattern.rpartition("/")
    base = output_dir / folder if folder else output_dir
    if not base.is_dir():
        return []
    return sorted(p for p in base.iterdir() if p.is_file() and fnmatch.fnmatchcase(p.name, name))


def newer_files(output_dir: Path) -> list[tuple[Path, object]]:
    """Each file in the study that a newer build wrote at a version this one refuses."""
    newer: list[tuple[Path, object]] = []
    for vf in refused_when_newer():
        for path in _matches(output_dir, vf.pattern):
            try:
                values = _found_versions(path, vf.field)
            except (OSError, ValueError, UnicodeDecodeError):
                continue  # unreadable here: its reader will say so
            for value in values:
                if isinstance(value, int) and not isinstance(value, bool) and value > vf.current:
                    logger.info(
                        "%s is at version %s; this build reads up to %s (%s)",
                        path.name, value, vf.current, vf.entry,
                    )
                    newer.append((path, value))
                    break
    return newer
