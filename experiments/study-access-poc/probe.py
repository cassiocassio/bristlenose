"""Synthetic fault laboratory. Baseline is production code; candidate is NOT.

Run with --source-root to compare clean HEAD with a dirty checkout. All writes
are to TemporaryDirectory. No LLM, media tools, real studies or real sync calls.
"""

from __future__ import annotations

import argparse
import hashlib
import itertools
import json
import logging
import os
import platform
import shutil
import sqlite3
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch


@dataclass(frozen=True)
class Grant:
    generation: str
    authority: int
    access_epoch: int


class CandidateGate:
    """Experimental primitive only; no production writer is wired to this."""

    def __init__(self, generation: str = "A") -> None:
        self.generation = generation
        self.authority = 1
        self.access_epoch = 0
        self.editable = True
        self._mutex = threading.Lock()

    def grant(self) -> Grant:
        return Grant(self.generation, self.authority, self.access_epoch)

    def stop(self) -> None:
        with self._mutex:
            self.editable = False
            self.access_epoch += 1

    def switch(self, generation: str) -> None:
        """Harness supplies already-validated source; NOT proof of re-entry."""
        with self._mutex:
            self.generation = generation
            self.access_epoch += 1
            self.editable = True

    def lose_authority(self) -> None:
        with self._mutex:
            self.authority += 1
            self.access_epoch += 1
            self.editable = False

    def commit(self, grant: Grant, action: Any) -> bool:
        with self._mutex:
            if not self.editable or grant != self.grant():
                return False
            action()
            return True


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def tree(path: Path) -> dict[str, str]:
    return {str(p.relative_to(path)): digest(p) for p in path.rglob("*") if p.is_file()}


class Recorder:
    def __init__(self) -> None:
        self.start = time.perf_counter_ns()
        self.events: list[dict[str, Any]] = []
        self.root: Path | None = None
        self.active = False

    def emit(self, event: str, **fields: Any) -> None:
        self.events.append(
            {
                "n": len(self.events),
                "us": (time.perf_counter_ns() - self.start) // 1000,
                "event": event,
                **fields,
            }
        )

    def audit(self, event: str, args: tuple[Any, ...]) -> None:
        if not self.active or self.root is None:
            return
        if event not in {"open", "os.rename", "os.remove", "os.mkdir", "os.rmdir"}:
            return
        if event == "open":
            mode, flags = args[1:3]
            if not (
                isinstance(flags, int)
                and flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC)
            ):
                return
        paths = []
        for arg in args[:2] if event == "os.rename" else args[:1]:
            if isinstance(arg, (str, bytes, os.PathLike)):
                p = Path(os.fsdecode(arg)).absolute()
                if p.is_relative_to(self.root):
                    paths.append(str(p.relative_to(self.root)))
        if paths:
            self.emit("python_fs_write_intent", operation=event, paths=paths)


def seed_db(path: Path, generation: str = "A", rows: int = 1) -> Any:
    from bristlenose.server.db import create_session_factory, get_engine, init_db, sqlite_url
    from bristlenose.server.models import Project, Quote

    path.parent.mkdir(parents=True, exist_ok=True)
    engine = get_engine(sqlite_url(path))
    init_db(engine)
    factory = create_session_factory(engine)
    with factory() as db:
        db.add(
            Project(id=1, name="SYNTHETIC", input_dir=str(path.parent), output_dir=str(path.parent))
        )
        db.flush()
        db.add_all(
            [
                Quote(
                    project_id=1,
                    session_id="s1",
                    participant_id="p1",
                    start_timecode=float(i),
                    end_timecode=float(i + 1),
                    text=f"{generation}: synthetic quote {i}",
                    quote_type="general_context",
                )
                for i in range(rows)
            ]
        )
        db.commit()
    return engine


def read_quote(path: Path) -> str:
    with sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True) as db:
        return db.execute("SELECT text FROM quotes ORDER BY id LIMIT 1").fetchone()[0]


def route_patch(engine: Any, text: str) -> dict[str, Any]:
    from starlette.requests import Request

    from bristlenose.server.db import create_session_factory
    from bristlenose.server.routes.data import patch_edits

    app = SimpleNamespace(state=SimpleNamespace(db_factory=create_session_factory(engine)))
    request = Request({"type": "http", "app": app})
    return patch_edits(1, request, {"q-p1-0": text})


def edited_text(engine: Any) -> str | None:
    from sqlalchemy import text

    with engine.connect() as db:
        return db.execute(text("SELECT edited_text FROM quote_edits LIMIT 1")).scalar()


def startup_probe(root: Path, rec: Recorder) -> dict[str, Any]:
    from sqlalchemy import event

    import bristlenose.server.app as server

    project = root / "startup"
    project.mkdir()
    static = root / "static"
    static.mkdir()
    (static / "assets").mkdir()
    (static / "index.html").write_text('<div id="bn-app-root"></div>', encoding="utf-8")
    before = tree(project)
    engines = []
    sql = []
    real_engine = server.get_engine

    def instrumented_engine(*args: Any, **kwargs: Any) -> Any:
        engine = real_engine(*args, **kwargs)
        engines.append(engine)

        def statement(conn: Any, cursor: Any, stmt: str, params: Any, ctx: Any, many: bool) -> None:
            verb = stmt.lstrip().split(None, 1)[0].upper()
            sql.append(verb)
            if verb not in {"SELECT", "PRAGMA"}:
                rec.emit("startup_sql", verb=verb)

        event.listen(engine, "before_cursor_execute", statement)
        return engine

    logger = logging.getLogger()
    old_handlers = set(logger.handlers)
    rec.active = True
    started = time.perf_counter()
    try:
        with (
            patch.object(server, "get_engine", instrumented_engine),
            patch.object(server, "_STATIC_DIR", static),
        ):
            app = server.create_app(project_dir=project, dev=False)
            # Factory path only: no lifespan/jobs/paid model work started.
            assert app.state.db_factory is not None
    finally:
        rec.active = False
        for engine in engines:
            engine.dispose()
        for handler in list(logger.handlers):
            if handler not in old_handlers:
                logger.removeHandler(handler)
                handler.close()
    after = tree(project)
    changed = sorted(k for k in set(before) | set(after) if before.get(k) != after.get(k))
    return {
        "name": "production_startup_writes",
        "layer": "real create_app factory (no lifespan)",
        "changed_files": changed,
        "sql_statements": len(sql),
        "sql_write_statements": sum(v not in {"SELECT", "PRAGMA"} for v in sql),
        "elapsed_ms": (time.perf_counter() - started) * 1000,
        "observation": "writes observed" if changed else "no final file change observed",
    }


def recovery_probe(root: Path, rec: Recorder) -> dict[str, Any]:
    from bristlenose.events import (
        KindEnum,
        Process,
        RunCompletedEvent,
        RunStartedEvent,
        append_event,
        events_path,
    )
    from bristlenose.run_lifecycle import pid_file_path
    from bristlenose.utils.output_backup import backup_path_for, reclaim_after_crash

    out = root / "recovery" / "bristlenose-output"
    backup = backup_path_for(out)
    proc = Process(
        pid=990000,
        start_time="synthetic",
        hostname="OTHER-MAC",
        user="synthetic",
        bristlenose_version="poc",
        python_version="3.12",
        os="synthetic",
    )
    for folder, rid, complete in [(backup, "old", True), (out, "remote", False)]:
        (folder / ".bristlenose").mkdir(parents=True)
        (folder / "bristlenose-report.html").write_text(rid, encoding="utf-8")
        append_event(
            events_path(folder),
            RunStartedEvent(ts="t", run_id=rid, kind=KindEnum.RUN, started_at="t", process=proc),
        )
        if complete:
            append_event(
                events_path(folder),
                RunCompletedEvent(
                    ts="t", run_id=rid, kind=KindEnum.RUN, started_at="t", ended_at="t"
                ),
            )
    pid_file_path(out).write_text(
        json.dumps(
            {
                "pid": 990000,
                "start_time": "synthetic",
                "run_id": "remote",
                "machine_id": "synthetic-other-machine",
            }
        ),
        encoding="utf-8",
    )
    before = tree(out.parent)
    result = reclaim_after_crash(out)
    after = tree(out.parent)
    rec.emit("production_recovery", outcome=result.value, preserved=before == after)
    return {
        "name": "production_foreign_recovery",
        "layer": "real reclaim_after_crash",
        "outcome": result.value,
        "all_files_preserved": before == after,
        "report_after": (out / "bristlenose-report.html").read_text(encoding="utf-8"),
        "observation": "protected" if before == after else "destructive recovery observed",
    }


def delayed_patch_probe(root: Path, rec: Recorder) -> dict[str, Any]:
    from sqlalchemy import text

    baseline = seed_db(root / "delayed-baseline.db")
    candidate = seed_db(root / "delayed-candidate.db")
    try:
        # The intent is constructed in A and held OUTSIDE the server until B.
        gate = CandidateGate()
        intent = gate.grant()
        for engine in [baseline, candidate]:
            with engine.begin() as db:
                db.execute(text("UPDATE quotes SET text='B: replacement content'"))
        gate.stop()
        gate.switch("B")
        before = edited_text(candidate)
        response = route_patch(baseline, "A: delayed edit")
        accepted = gate.commit(intent, lambda: route_patch(candidate, "A: delayed edit"))
        got = edited_text(baseline)
        rec.emit(
            "delayed_patch",
            intent=asdict(intent),
            current=asdict(gate.grant()),
            baseline=response,
            candidate_accepted=accepted,
        )
        assert got == "A: delayed edit", (
            f"baseline route did not exercise real quote edit: {response}"
        )
        assert not accepted and edited_text(candidate) == before
        return {
            "name": "delayed_patch_after_reentry",
            "layer": "real PATCH handler; experimental outer gate",
            "baseline_late_edit_landed": got is not None,
            "candidate_rejected": not accepted,
            "candidate_unchanged": edited_text(candidate) == before,
        }
    finally:
        baseline.dispose()
        candidate.dispose()


def _publish_worker(
    engine: Any,
    gate: CandidateGate,
    grant: Grant,
    guarded: bool,
    admitted: threading.Event,
    release: threading.Event,
    errors: list[str],
) -> None:
    try:
        admitted.set()
        if not release.wait(5):
            raise RuntimeError("scheduler did not release worker")

        def action() -> dict[str, Any]:
            return route_patch(engine, "A: background result")

        if guarded:
            gate.commit(grant, action)
        else:
            action()
    except BaseException as error:
        errors.append(repr(error))


def admitted_job_probe(root: Path, rec: Recorder) -> dict[str, Any]:
    results = {}
    for name, guarded in [("baseline", False), ("candidate", True)]:
        engine = seed_db(root / f"job-{name}.db")
        gate = CandidateGate()
        grant = gate.grant()
        admitted = threading.Event()
        release = threading.Event()
        errors: list[str] = []
        thread = threading.Thread(
            target=_publish_worker,
            args=(engine, gate, grant, guarded, admitted, release, errors),
        )
        thread.start()
        try:
            if not admitted.wait(5):
                raise RuntimeError("worker never reached admission barrier")
            gate.stop()
            rec.emit("lock_before_job_publication", guarded=guarded)
            release.set()
            thread.join(5)
            if thread.is_alive() or errors:
                raise RuntimeError(f"worker failed: {errors}")
            results[name + "_committed_after_lock"] = edited_text(engine) is not None
        finally:
            release.set()
            thread.join(5)
            engine.dispose()
    assert results == {
        "baseline_committed_after_lock": True,
        "candidate_committed_after_lock": False,
    }
    return {
        "name": "admitted_worker_after_lock",
        "layer": "deterministic thread calling real PATCH; experimental gate",
        **results,
    }


def wal_probe(root: Path, rows: int, repeat: int) -> dict[str, Any]:
    db_path = root / "wal.db"
    engine = seed_db(db_path, rows=rows)
    engine.dispose()
    writer = sqlite3.connect(db_path)
    writer.execute("PRAGMA journal_mode=WAL")
    writer.execute("PRAGMA wal_autocheckpoint=0")
    writer.execute("UPDATE quotes SET text='B: committed in WAL' WHERE id=1")
    writer.commit()
    raw = root / "raw-copy.db"
    shutil.copyfile(db_path, raw)
    timings = []
    backup_path = root / "backed-up.db"
    for _ in range(repeat):
        start = time.perf_counter()
        with sqlite3.connect(backup_path) as dst:
            writer.backup(dst)
        timings.append((time.perf_counter() - start) * 1000)
    a = read_quote(raw)
    b = read_quote(backup_path)
    writer.close()
    assert a.startswith("A:") and b.startswith("B:")
    return {
        "name": "wal_capture",
        "layer": "real project schema; sqlite3 backup vs bare DB copy",
        "raw_db_copy_quote": a,
        "sqlite_backup_quote": b,
        "db_bytes": backup_path.stat().st_size,
        "quote_rows": rows,
        "samples_ms": timings,
        "median_ms": statistics.median(timings),
        "max_ms": max(timings),
        "note": "Local committed snapshot timing; no concurrent writer or File Provider latency proof",
    }


def bundle(root: Path, generation: str) -> dict[str, bytes]:
    path = root / f"bundle-{generation}.db"
    engine = seed_db(path, generation)
    engine.dispose()
    data = {
        "report.db": path.read_bytes(),
        "transcript.json": json.dumps({"generation": generation}).encode(),
        "recording.mp4": (generation * 16).encode(),
    }
    manifest = {
        "generation": generation,
        "files": {k: hashlib.sha256(v).hexdigest() for k, v in data.items()},
    }
    return {**data, "manifest.json": json.dumps(manifest, sort_keys=True).encode()}


def validate_materialised(files: dict[str, bytes]) -> str | None:
    """Candidate: check COPIED bytes, not the source after it can change."""
    try:
        manifest = json.loads(files["manifest.json"])
        if set(manifest["files"]) != {"report.db", "transcript.json", "recording.mp4"}:
            return None
        if any(
            hashlib.sha256(files[k]).hexdigest() != value for k, value in manifest["files"].items()
        ):
            return None
        return manifest["generation"]
    except (KeyError, TypeError, ValueError):
        return None


def sync_probe(root: Path, rec: Recorder) -> dict[str, Any]:
    a = bundle(root, "A")
    b = bundle(root, "B")
    false_ready = 0
    rejected = 0
    accepted = 0
    valid_db_mixed = False
    for order in itertools.permutations(b):
        # These byte objects model files copied to local staging at each step.
        # Real sync/provider behaviour and live multi-file capture remain unproved.
        office = dict(a)
        arrived = set()
        displayed = "A"
        for name in order:
            office[name] = b[name]
            arrived.add(name)
            naive_ready = "manifest.json" in arrived
            valid = validate_materialised(office)
            complete = len(arrived) == len(b)
            if "report.db" in arrived and not complete and not valid_db_mixed:
                mixed = root / "mixed-integrity.db"
                mixed.write_bytes(office["report.db"])
                with sqlite3.connect(f"{mixed.as_uri()}?mode=ro", uri=True) as db:
                    valid_db_mixed = db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
            if naive_ready and not complete:
                false_ready += 1
            if valid == "B":
                assert complete
                accepted += 1
                displayed = "B"
            elif valid is None:
                rejected += 1
            assert displayed == ("B" if complete else "A")
            rec.emit(
                "sync_delivery",
                order=list(order),
                delivered=name,
                naive_ready=naive_ready,
                validated=valid,
                displayed=displayed,
                all_b_files=complete,
            )
    damaged = dict(b)
    damaged["transcript.json"] = b"{torn"
    legacy = dict(a)
    legacy.pop("manifest.json")
    assert validate_materialised(damaged) is None and validate_materialised(legacy) is None
    return {
        "name": "reordered_bundle_delivery",
        "layer": "candidate content manifest over real DB bytes; synthetic delivery model",
        "schedules": 24,
        "delivery_steps": 96,
        "completion_only_false_ready_steps": false_ready,
        "mixed_candidates_rejected": rejected,
        "complete_b_candidates": accepted,
        "corrupt_rejected": True,
        "sqlite_integrity_ok_while_bundle_mixed": valid_db_mixed,
        "legacy_without_manifest": "unknown; bootstrap NOT solved",
        "note": "Production does not publish this manifest. This proves validation within the supplied contract, not that the contract is already obtainable.",
    }


def range_probe(root: Path) -> dict[str, Any]:
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from bristlenose.server.app import _mount_media_route

    source = root / "media-original"
    pinned = root / "media-pinned"
    source.mkdir()
    pinned.mkdir()
    (source / "video.mp4").write_bytes(b"AAAAAAAA")
    shutil.copyfile(source / "video.mp4", pinned / "video.mp4")

    def pair(folder: Path) -> bytes:
        app = FastAPI()
        _mount_media_route(app, folder)
        with TestClient(app) as client:
            first = client.get("/media/video.mp4", headers={"Range": "bytes=0-3"})
            # Atomic source replacement between requests, independent of folder served.
            replacement = source / "next.mp4"
            replacement.write_bytes(b"BBBBBBBB")
            replacement.replace(source / "video.mp4")
            second = client.get("/media/video.mp4", headers={"Range": "bytes=4-7"})
            assert first.status_code == second.status_code == 206
            return first.content + second.content

    baseline = pair(source)
    (source / "video.mp4").write_bytes(b"AAAAAAAA")
    candidate = pair(pinned)
    assert baseline == b"AAAABBBB" and candidate == b"AAAAAAAA"
    return {
        "name": "media_range_replacement",
        "layer": "real production media route, minimal ASGI app (transport auth excluded)",
        "baseline_combined_bytes": baseline.decode(),
        "pinned_combined_bytes": candidate.decode(),
        "note": "Only byte-range source consistency, not video decoding, real File Provider or sandbox proof",
    }


def authority_probe(rec: Recorder) -> dict[str, Any]:
    gate = CandidateGate()
    old = gate.grant()
    gate.lose_authority()
    gate.switch("A")
    writes = []
    accepted = gate.commit(old, lambda: writes.append("old intent"))
    assert not accepted and not writes
    rec.emit(
        "authority_restarted", old=asdict(old), current=asdict(gate.grant()), accepted=accepted
    )
    return {
        "name": "authority_restart_same_content",
        "layer": "candidate gate model only; real IPC NOT tested",
        "old_grant_rejected": not accepted,
    }


def replay(root: Path, schedule: list[dict[str, Any]], rec: Recorder) -> dict[str, Any]:
    """External synthetic input; validated_by_harness is an ASSUMPTION, not proof."""
    from sqlalchemy import text

    baseline = seed_db(root / "replay-baseline.db")
    candidate = seed_db(root / "replay-candidate.db")
    gate = CandidateGate()
    intents: dict[str, Grant] = {}
    outputs = []
    try:
        for step in schedule:
            op = step["op"]
            answer: dict[str, Any] = {"input": step}
            if op == "capture":
                intents[step["id"]] = gate.grant()
            elif op == "lock":
                gate.stop()
            elif op == "authority_loss":
                gate.lose_authority()
            elif op == "switch":
                if step.get("validated_by_harness") is not True:
                    gate.stop()
                    answer["candidate"] = "validation not supplied; remains locked"
                else:
                    generation = step["generation"]
                    if generation not in {"A", "B", "C"}:
                        raise ValueError("generation must be A/B/C")
                    for engine in [baseline, candidate]:
                        with engine.begin() as db:
                            db.execute(
                                text("UPDATE quotes SET text=:value"),
                                {"value": generation + ": synthetic replacement"},
                            )
                    gate.switch(generation)
            elif op == "mutate":
                grant = intents[step["id"]]
                before = edited_text(candidate)
                route_patch(baseline, step["text"])
                from functools import partial

                accepted = gate.commit(grant, partial(route_patch, candidate, step["text"]))
                answer.update(
                    candidate_accepted=accepted,
                    baseline_text=edited_text(baseline),
                    candidate_text=edited_text(candidate),
                )
                if not accepted:
                    assert edited_text(candidate) == before
                if "expect_candidate" in step:
                    assert accepted is step["expect_candidate"], answer
            else:
                raise ValueError("unknown operation: " + str(op))
            answer["gate"] = {**asdict(gate.grant()), "editable": gate.editable}
            rec.emit("external_replay", **answer)
            outputs.append(answer)
        return {
            "name": "external_state_replay",
            "layer": "real PATCH plus candidate gate; explicit assumed validation",
            "steps": outputs,
        }
    finally:
        baseline.dispose()
        candidate.dispose()


def run(
    source: Path, rows: int, repeat: int, schedule: list[dict[str, Any]] | None = None
) -> dict[str, Any]:
    source = source.resolve()
    sys.path.insert(0, str(source))
    os.environ["BRISTLENOSE_VOICE_PASS"] = "false"
    os.environ["BRISTLENOSE_SCREEN_TEXT"] = "0"
    os.environ.pop("_BRISTLENOSE_PROJECT_DIR", None)
    os.environ.pop("_BRISTLENOSE_DEV", None)
    import bristlenose

    assert Path(bristlenose.__file__).resolve().is_relative_to(source), "wrong checkout imported"
    rec = Recorder()
    sys.addaudithook(rec.audit)
    with tempfile.TemporaryDirectory(prefix="bn-access-poc-") as temp:
        root = Path(temp).resolve()
        rec.root = root
        probes = [
            startup_probe(root, rec),
            recovery_probe(root, rec),
            delayed_patch_probe(root, rec),
            admitted_job_probe(root, rec),
            wal_probe(root, rows, repeat),
            sync_probe(root, rec),
            range_probe(root),
            authority_probe(rec),
        ]
        if schedule is not None:
            probes.append(replay(root, schedule, rec))
    head = subprocess.check_output(
        ["git", "-C", str(source), "rev-parse", "HEAD"], text=True, encoding="utf-8"
    ).strip()
    diff = subprocess.check_output(
        ["git", "-C", str(source), "diff", "--", "bristlenose"], encoding="utf-8"
    )
    return {
        "probe_sha256": digest(Path(__file__)),
        "candidate_grant_fields": ["generation", "authority", "access_epoch"],
        "source_root": str(source),
        "source_head": head,
        "tracked_production_diff_sha256": hashlib.sha256(diff.encode()).hexdigest(),
        "untracked_production_files": {
            name: digest(source / name)
            for name in subprocess.check_output(
                [
                    "git",
                    "-C",
                    str(source),
                    "ls-files",
                    "--others",
                    "--exclude-standard",
                    "--",
                    "bristlenose",
                ],
                text=True,
                encoding="utf-8",
            ).splitlines()
            if name.endswith(".py")
        },
        "source_module": str(bristlenose.__file__),
        "python": platform.python_version(),
        "platform": platform.platform(),
        "limits": [
            "not real multi-Mac/iCloud or App Sandbox proof",
            "no full normal-lens/draft/native UI integration",
            "no complete writer census or real authority IPC",
            "no legacy bootstrap or production publication/re-entry proof",
            "Python audit misses C-level filesystem writes; complemented by SQL trace and file/DB/HTTP assertions",
            "candidate gate and manifest are experimental, not wired into production",
        ],
        "probes": probes,
        "trace": rec.events,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-root", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--schedule", type=Path, help="JSON list of controlled events")
    parser.add_argument("--rows", type=int, default=1000)
    parser.add_argument("--repeat", type=int, default=5)
    args = parser.parse_args()
    if args.rows < 1 or args.repeat < 1:
        parser.error("rows/repeat must be positive")
    schedule = json.loads(args.schedule.read_text(encoding="utf-8")) if args.schedule else None
    report = run(args.source_root, args.rows, args.repeat, schedule)
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    lines = [
        "# Study access POC — measured observations",
        "",
        f"Source: `{report['source_root']}`",
        f"HEAD: `{report['source_head']}`",
        "",
    ]
    for probe in report["probes"]:
        lines += [
            "## " + probe["name"],
            "",
            "Layer: " + probe["layer"],
            "",
            "```json",
            json.dumps(probe, indent=2),
            "```",
            "",
        ]
    lines += ["## Not proved", ""] + ["- " + limit for limit in report["limits"]]
    (args.out / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                "report": str(args.out / "report.md"),
                "probes": len(report["probes"]),
                "trace_events": len(report["trace"]),
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
