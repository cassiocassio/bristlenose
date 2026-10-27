"""Real serve/importer/lifespan against owned pinned bytes; not production read-only mode."""
from __future__ import annotations

import argparse
import hashlib
import json
import logging
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

from probe import tree


def seed(source, generation="A"):
    from bristlenose.manifest import StageRecord, StageStatus, create_manifest, write_manifest

    output = source / "bristlenose-output"
    internal = output / ".bristlenose" / "intermediate"
    internal.mkdir(parents=True, exist_ok=True)
    transcripts = output / "transcripts-raw"
    transcripts.mkdir(exist_ok=True)
    (source / "synthetic.mp4").write_bytes(generation.encode() * 16)
    (transcripts / "s1.txt").write_text(
        "# Session 1\n# Date: 2026-10-27\n# Duration: 00:01:00\n"
        "# Source: synthetic.mp4\n\n[00:00] [p1] " + generation + ": synthetic transcript.\n")
    (internal / "metadata.json").write_text(json.dumps({"project_name": "Synthetic pinned " + generation}))
    quote = {"session_id": "s1", "participant_id": "p1", "start_timecode": 0.0,
             "end_timecode": 10.0, "text": generation + ": synthetic quote",
             "topic_label": "Synthetic", "quote_type": "screen_specific"}
    (internal / "screen_clusters.json").write_text(json.dumps([
        {"screen_label": "Synthetic", "description": "Synthetic", "display_order": 1,
         "quotes": [quote]}]))
    (internal / "theme_groups.json").write_text("[]")
    manifest = create_manifest("Synthetic pinned " + generation, "poc")
    manifest.stages["render"] = StageRecord(status=StageStatus.COMPLETE,
                                           completed_at="2026-10-27T10:00:00Z")
    write_manifest(manifest, output)
    (output / "bristlenose-synthetic-report.html").write_text("<p>Synthetic report</p>")


class SourceGuard:
    """Process-wide Python audit refusal, including SQLite source connections.

    Not an OS sandbox: native extensions/raw syscalls/pre-opened descriptors can
    evade Python audit. Only enabled inside disposable worker processes.
    """
    def __init__(self, source, snapshot):
        self.source = source.resolve()
        self.snapshot = snapshot.resolve()
        self.started = time.perf_counter_ns()
        self.phase = "startup"
        self.events = []

    def record(self, kind, **data):
        self.events.append({"n": len(self.events), "us": (time.perf_counter_ns() - self.started) // 1000,
                            "phase": self.phase, "kind": kind, **data})

    def audit(self, event, args):
        if event == "socket.connect":
            self.record("network_refused")
            raise PermissionError("POC prohibits outbound connections")
        if event not in {"open", "os.mkdir", "os.rename", "os.remove", "os.rmdir",
                         "os.symlink", "os.link", "os.chmod", "os.utime", "sqlite3.connect"}:
            return
        writing = event != "open"
        if event == "open":
            flags = args[2]
            writing = isinstance(flags, int) and bool(flags & (
                os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND))
        count = 2 if event in {"os.rename", "os.symlink", "os.link"} else 1
        for raw in args[:count]:
            if not isinstance(raw, (str, bytes, os.PathLike)):
                continue
            name = os.fsdecode(raw)
            if event == "sqlite3.connect" and name.startswith("file:"):
                from urllib.parse import unquote
                name = unquote(name[5:].split("?", 1)[0])
            path = Path(name).resolve()
            if path.is_relative_to(self.source):
                self.record("source_access", operation=event, writing=writing,
                            path=str(path.relative_to(self.source)))
                if writing:
                    self.record("source_refused", operation=event)
                    raise PermissionError("POC source-write refusal: " + event)
            elif writing and path.is_relative_to(self.snapshot):
                self.record("snapshot_write_intent", operation=event,
                            path=str(path.relative_to(self.snapshot)))


def worker(source, snapshot, static, direct=False):
    os.environ["BRISTLENOSE_VOICE_PASS"] = "false"
    os.environ["BRISTLENOSE_SCENE_STRIPS"] = "0"
    os.environ["BRISTLENOSE_SCREEN_TEXT"] = "0"
    for name in ["_BRISTLENOSE_PROJECT_DIR", "_BRISTLENOSE_DEV", "_BRISTLENOSE_VERBOSE"]:
        os.environ.pop(name, None)
    import anyio
    from fastapi.testclient import TestClient
    from sqlalchemy import event
    from sqlalchemy.engine import Engine

    import bristlenose.server.app as server
    import bristlenose.server.event_watcher as watcher
    import bristlenose.server.importer as importer

    guard = SourceGuard(source, snapshot)
    sys.addaudithook(guard.audit)
    engines = []
    real_get_engine = server.get_engine
    real_import = importer.import_project
    real_watch = watcher.run_event_watcher

    def get_engine(*args, **kwargs):
        engine = real_get_engine(*args, **kwargs)
        engines.append(engine)
        return engine

    def import_project(*args, **kwargs):
        guard.record("import_started")
        result = real_import(*args, **kwargs)
        guard.record("import_completed", project_id=result.id)
        return result

    async def watch(*args, **kwargs):
        guard.record("watcher_started")
        kwargs["poll_interval"] = 0.05
        original_path = args[0]

        def events_path():
            path = original_path() if callable(original_path) else original_path
            guard.record("watcher_poll", path=str(path))
            return path

        args = (events_path, *args[1:])
        try:
            await real_watch(*args, **kwargs)
        finally:
            guard.record("watcher_stopped")

    def sql(conn, cursor, statement, params, ctx, many):
        guard.record("sql", verb=statement.lstrip().split(None, 1)[0].upper(),
                     database=str(conn.engine.url.database))

    event.listen(Engine, "before_cursor_execute", sql)
    old_handlers = set(logging.getLogger().handlers)
    try:
        with (patch.object(server, "get_engine", get_engine),
              patch.object(server, "_STATIC_DIR", static),
              patch.object(importer, "import_project", import_project),
              patch.object(watcher, "run_event_watcher", watch)):
            if direct:
                try:
                    server.create_app(project_dir=source, dev=False)
                    result = {"direct_startup_refused": False}
                except PermissionError as exc:
                    result = {"direct_startup_refused": True, "exception": str(exc)}
                print(json.dumps({**result, "trace": guard.events}), flush=True)
                return
            app = server.create_app(project_dir=snapshot, dev=False)
            with TestClient(app, base_url="http://127.0.0.1", headers={
                "Authorization": "Bearer " + app.state.auth_token}) as client:
                guard.record("lifespan_entered")
                print(json.dumps({"ready": True}), flush=True)
                for line in sys.stdin:
                    command = line.strip()
                    if command == "finish":
                        break
                    guard.phase = command
                    # Let the real event watcher take several polls in every state.
                    client.portal.call(anyio.sleep, 0.2)
                    responses = {}
                    for endpoint in ["sessions", "quotes", "transcripts/s1", "tapestry", "people"]:
                        response = client.get("/api/projects/1/" + endpoint)
                        responses[endpoint] = {"status": response.status_code,
                                               "body": response.json()}
                    for url, headers in [("/report/", {}), ("/media/synthetic.mp4", {"Range": "bytes=0-7"})]:
                        response = client.get(url, headers=headers)
                        responses[url] = {"status": response.status_code,
                                          "body": response.text if "media" in url else
                                          "SPA" if "bn-app-root" in response.text else "OTHER"}
                    # Actual DB rows expose source paths even if APIs encode file URIs.
                    with app.state.db_factory() as db:
                        from bristlenose.server.models import Project, SourceFile
                        rows = {"projects": [{"input": p.input_dir, "output": p.output_dir,
                                               "study_id": p.study_id} for p in db.query(Project)],
                                "source_files": [s.path for s in db.query(SourceFile)]}
                    print(json.dumps({"phase": command, "responses": responses,
                                      "stored_paths": rows}), flush=True)
                guard.phase = "canaries"
                for name, action in [
                    ("open", lambda: (source / "forbidden.txt").write_text("no")),
                    ("sqlite", lambda: sqlite3.connect(source / "forbidden.db")),
                    ("remove", lambda: (source / "synthetic.mp4").unlink()),
                    ("rename", lambda: (source / "synthetic.mp4").rename(source / "forbidden.mp4")),
                ]:
                    try:
                        action()
                        guard.record("canary_failed_to_refuse", operation=name)
                    except PermissionError:
                        guard.record("canary_refused", operation=name)
            guard.record("lifespan_exited")
    finally:
        for engine in engines:
            engine.dispose()
        event.remove(Engine, "before_cursor_execute", sql)
        for handler in list(logging.getLogger().handlers):
            if handler not in old_handlers:
                logging.getLogger().removeHandler(handler)
                handler.close()
    print(json.dumps({"trace": guard.events}), flush=True)


def run(root, warm=False, source_offline_at_start=False):
    source = root / "source"
    source.mkdir(parents=True)
    seed(source)
    static = root / "static"
    (static / "assets").mkdir(parents=True)
    (static / "index.html").write_text('<html><head></head><body><div id="bn-app-root"></div></body></html>')
    preparation = None
    if warm:
        from bristlenose.server.db import (
            create_session_factory,
            db_url_for_project,
            get_engine,
            init_db,
        )
        from bristlenose.server.importer import import_project
        from bristlenose.server.models import Quote, QuoteEdit
        engine = get_engine(db_url_for_project(source))
        init_db(engine)
        with create_session_factory(engine)() as db:
            project = import_project(db, source)
            quote = db.query(Quote).first()
            db.add(QuoteEdit(quote_id=quote.id,
                             edited_text="A: saved researcher edit"))
            db.commit()
            preparation = {"study_id": project.study_id}
        engine.dispose()
    before = tree(source)
    snapshot = root / "snapshot"
    # Quiescent synthetic fixture only: no claim of coherent capture under live writes.
    shutil.copytree(source, snapshot)
    copied = tree(snapshot)
    assert before == copied
    command = [sys.executable, str(Path(__file__).resolve()), "--worker",
               "--source", str(source), "--snapshot", str(snapshot), "--static", str(static)]
    direct = subprocess.run([*command, "--direct"], capture_output=True, text=True,
                            timeout=30, check=True)
    assert tree(source) == before
    if source_offline_at_start:
        source.rename(root / "source-held")
    stderr = root / "worker.stderr"
    phases = []
    stability = []
    with stderr.open("w+") as err:
        process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                   stderr=err, text=True)
        # Every protocol read bounded; kill only this owned process on failure.
        import select

        def receive():
            if not select.select([process.stdout], [], [], 30)[0]:
                raise TimeoutError("worker protocol read exceeded 30 seconds")
            line = process.stdout.readline()
            if not line:
                raise RuntimeError("worker ended unexpectedly; inspect worker.stderr")
            return json.loads(line)

        try:
            assert receive()["ready"]
            stability.append(tree(root / "source-held" if source_offline_at_start else source) == before)
            for phase in ["baseline", "source_changed", "source_absent"]:
                if phase == "source_changed":
                    if source_offline_at_start:
                        (root / "source-held").rename(source)
                    seed(source, "B")
                if phase == "source_absent":
                    source.rename(root / "source-held")
                target = source if source.exists() else root / "source-held"
                expected = tree(target)
                process.stdin.write(phase + "\n")
                process.stdin.flush()
                observed = receive()
                observed["controller_source_observation"] = {
                    "at_original_path": source.exists(),
                    "media_prefix": (target / "synthetic.mp4").read_bytes()[:8].decode(),
                    "quote": json.loads((target / "bristlenose-output" / ".bristlenose" /
                                         "intermediate" / "screen_clusters.json").read_text())[0]["quotes"][0]["text"],
                }
                phases.append(observed)
                stability.append(tree(target) == expected)
            # Bring it back so refusal canaries target existing source files.
            (root / "source-held").rename(source)
            expected = tree(source)
            process.stdin.write("finish\n")
            process.stdin.flush()
            trace = receive()["trace"]
            process.wait(timeout=15)
            assert process.returncode == 0
            stability.append(tree(source) == expected)
        finally:
            if process.poll() is None:
                process.kill()
                process.wait(timeout=5)
    return {"mode": ("warm_existing_database_source_absent_at_start" if source_offline_at_start
                     else "warm_existing_database" if warm else "completed_legacy_without_database"),
              "prepared": preparation, "direct_control": json.loads(direct.stdout),
              "source_unchanged_by_server_at_every_checkpoint": all(stability),
              "snapshot_initially_byte_identical": before == copied,
              "snapshot_files_changed": [p for p in sorted(set(copied) | set(tree(snapshot)))
                                         if copied.get(p) != tree(snapshot).get(p)],
              "phases": phases, "trace": trace,
              "limits": ["Python audit is not an OS sandbox or complete syscall trace",
                         "No live-writer coherent capture proved; source quiescent when copied",
                         "Real ASGI TestClient lifespan, not socket listener or signed native app",
                         "Scene-strip decoding disabled, screen text explicitly off, no paid/network calls",
                         "No API/UI read-only enforcement or automatic re-entry implemented"]}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--worker", action="store_true")
    parser.add_argument("--direct", action="store_true")
    parser.add_argument("--source", type=Path)
    parser.add_argument("--snapshot", type=Path)
    parser.add_argument("--static", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    if args.worker:
        worker(args.source, args.snapshot, args.static, args.direct)
        return
    if not args.out:
        parser.error("--out required")
    args.out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="bn-pinned-startup-") as temp:
        root = Path(temp)
        reports = []
        for name, warm, offline in [("legacy", False, False), ("warm", True, False),
                                    ("warm-offline", True, True)]:
            try:
                report = run(root / name, warm, offline)
                reports.append(report)
                (args.out / (name + ".json")).write_text(json.dumps(report, indent=2))
            finally:
                if (root / name / "worker.stderr").exists():
                    shutil.copy2(root / name / "worker.stderr", args.out / (name + "-worker.stderr"))
        result = {"harness_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                  "scenarios": reports}
        (args.out / "report.json").write_text(json.dumps(result, indent=2))
        print(json.dumps({"out": str(args.out), "scenarios": [
            {"mode": r["mode"], "source_unchanged": r["source_unchanged_by_server_at_every_checkpoint"],
             "phases": [{"phase": p["phase"], "statuses": {k: v["status"] for k, v in p["responses"].items()}}
                        for p in r["phases"]], "trace_events": len(r["trace"])} for r in reports]}, indent=2))


if __name__ == "__main__":
    main()
