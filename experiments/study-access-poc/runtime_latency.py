"""Disposable local measurement; no provider folders or paid/network activity."""

import concurrent.futures
import json
import os
import tempfile
import threading
import time
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient
from pinned_startup import seed

from bristlenose import study_checkpoint as cp
from bristlenose import study_marker
from bristlenose.server import app as server
from bristlenose.server import fenced_reads
from bristlenose.study_inventory import publish_report
from bristlenose.study_producer import ProducerBoundary
from bristlenose.study_workspace import stage_workspace
from bristlenose.study_workspace_owner import own_workspace
from bristlenose.study_workspace_source import observe_workspace


def timed(call):
    start = time.perf_counter()
    answer = call()
    return answer, round((time.perf_counter() - start) * 1000, 2)


def run(count):
    os.environ.update(
        BRISTLENOSE_VOICE_PASS="false", BRISTLENOSE_SCENE_STRIPS="0", BRISTLENOSE_SCREEN_TEXT="0"
    )
    for key in (
        "_BRISTLENOSE_PROJECT_DIR",
        "_BRISTLENOSE_DEV",
        "_BRISTLENOSE_VERBOSE",
        "_BRISTLENOSE_HOSTED_BY_DESKTOP",
    ):
        os.environ.pop(key, None)

    with tempfile.TemporaryDirectory(prefix="bn-runtime-measure-") as raw:
        root = Path(raw)
        project = root / "source"
        seed(project)
        out = project / "bristlenose-output"
        internal = out / ".bristlenose"
        path = internal / "intermediate/screen_clusters.json"
        cluster = json.loads(path.read_text())[0]
        quote = cluster["quotes"][0]
        cluster["quotes"] = [
            {
                **quote,
                "start_timecode": float(i),
                "end_timecode": float(i + 1),
                "text": f"Synthetic quote {i}. " + ("Local synthetic participant text. " * 12),
            }
            for i in range(count)
        ]
        path.write_text(json.dumps([cluster]))
        static = root / "static"
        (static / "assets").mkdir(parents=True)
        (static / "index.html").write_text(
            '<html><head></head><body><div id="bn-app-root"></div></body></html>'
        )
        with patch.object(server, "_STATIC_DIR", static):
            original = server.create_app(project_dir=project)
            server._let_go_of_the_project(original.state.db_factory.kw["bind"], out)
            sid = study_marker.read(out)
            producer = ProducerBoundary(out, root / "source-control/producer.db", sid)
            base, _, _ = publish_report(
                producer, internal, machine_id="synthetic", completed_at="2026-10-28T10:00:00Z"
            )
            workspace = stage_workspace(
                internal, root / "owned", protected_root=project, expected_study_id=base.study_id
            )
            manager = own_workspace(workspace)
            boundary = manager.__enter__()
            try:
                app = server.create_app(
                    project_dir=workspace.root, producer_boundary=boundary, workspace=workspace
                )
                runtime = fenced_reads.enable_fenced_reads(app, workspace, boundary)
                headers = {
                    "Authorization": "Bearer " + app.state.auth_token,
                    "X-Bristlenose-Report-Generation": boundary.actor,
                }
                started = threading.Event()
                real = fenced_reads.capture_fenced_report

                def capture(*args, **kwargs):
                    started.set()
                    return real(*args, **kwargs)

                with TestClient(app, base_url="http://127.0.0.1", headers=headers) as client:
                    incoming = base.model_copy(
                        update={
                            "checkpoint_id": str(uuid4()),
                            "previous_checkpoint_id": base.checkpoint_id,
                        }
                    )
                    cp._replace_record(internal / cp.RECORD_NAME, incoming)
                    try:
                        observe_workspace(workspace, boundary, internal)
                    except cp.CheckpointError as exc:
                        assert exc.reason == "workspace_source_changed"
                    with (
                        patch.object(fenced_reads, "capture_fenced_report", capture),
                        concurrent.futures.ThreadPoolExecutor(max_workers=3) as executor,
                    ):
                        first = executor.submit(timed, lambda: client.get("/api/projects/1/quotes"))
                        assert started.wait(10), "reader preparation did not start"
                        health = executor.submit(timed, lambda: client.get("/api/health"))
                        status = executor.submit(timed, lambda: client.get("/api/workspace/access"))
                        report, report_ms = first.result(timeout=60)
                        h, health_ms = health.result(timeout=60)
                        s, status_ms = status.result(timeout=60)
                        assert report.status_code == h.status_code == s.status_code == 200
                        assert h.json()["mcp"]["project_key"] == app.state.project_key
                        assert report.json()["total_quotes"] == count
                        facts = client.get("/api/workspace/access").json()
                        _, warm_ms = timed(lambda: client.get("/api/projects/1/quotes"))
                    result = {
                        "quotes": count,
                        "db_bytes": (internal / "bristlenose.db").stat().st_size,
                        "initial_fenced_get_ms": report_ms,
                        "concurrent_health_ms": health_ms,
                        "concurrent_access_ms": status_ms,
                        "warm_get_ms": warm_ms,
                        "selection": facts["retained_reader"]["selection"],
                        "response_bytes": len(report.content),
                        "source_write_assertion": "not instrumented in this timing-only run",
                    }
            finally:
                try:
                    manager.__exit__(None, None, None)
                except cp.CheckpointError as exc:
                    assert exc.reason == "workspace_source_changed"
            assert runtime.closed and runtime.teardown_ok
            return result


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--quotes", type=int, nargs="+", default=[100, 10000])
    parser.add_argument(
        "--out", type=Path, required=True, help="JSON timing receipt; parent must exist"
    )
    args = parser.parse_args()
    if any(count < 1 or count > 10000 for count in args.quotes):
        parser.error("quote counts must be between 1 and 10000")
    results = []
    for count in args.quotes:
        results.append(run(count))
        args.out.write_text(json.dumps(results, indent=2) + "\n")
        print(json.dumps(results[-1]), flush=True)
