"""Disposable real-browser view-binding proof; synthetic data, no default launch.

Uses existing pytest/E2E dependencies and built SPA. Never accepts a real study.
The Node probe manually reloads documents; it does not test automatic handover.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import socket
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from uuid import uuid4

import pytest
import uvicorn

from bristlenose import study_checkpoint as cp
from bristlenose.server.fenced_reads import enable_fenced_reads
from bristlenose.study_workspace import stage_workspace
from bristlenose.study_workspace_owner import own_workspace
from bristlenose.study_workspace_source import observe_workspace

ROOT = Path(__file__).resolve().parents[2]
TOKEN = "synthetic-view-browser-token"


def stop_probe(probe: subprocess.Popen[bytes]) -> None:
    """Terminate only this owned probe; exceptional cleanup has the same bound."""
    if probe.poll() is not None:
        return
    probe.terminate()
    try:
        probe.wait(timeout=10)
    except subprocess.TimeoutExpired:
        probe.kill()
        probe.wait(timeout=5)


def run(output: Path, e2e_root: Path, node: str) -> None:
    if not (e2e_root / "node_modules/playwright").is_dir():
        raise RuntimeError("Existing E2E dependencies required; install them or supply --e2e-root")
    if not (ROOT / "bristlenose/server/static/index.html").is_file():
        raise RuntimeError("Build the actual SPA before running this proof")
    output.mkdir(parents=True, exist_ok=False)  # No stale successful receipt.
    result_code = None
    closed = {}
    with tempfile.TemporaryDirectory(prefix="bn-view-browser-") as raw, pytest.MonkeyPatch.context() as patch:
        work = Path(raw)
        patch.delenv("_BRISTLENOSE_HOSTED_BY_DESKTOP", raising=False)
        patch.setenv("_BRISTLENOSE_AUTH_TOKEN", TOKEN)
        patch.setenv("_BRISTLENOSE_MCP_TOKEN", "synthetic-view-browser-agent")
        patch.setenv("BRISTLENOSE_PLATFORM", "desktop")
        patch.delenv("BRISTLENOSE_TYPOGRAPHY", raising=False)
        spec = importlib.util.spec_from_file_location("browser_view_fixture", ROOT / "tests/test_study_workspace.py")
        assert spec is not None and spec.loader is not None
        fixture = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(fixture)
        project, out, base, server = fixture.source.__wrapped__(work, patch)
        patch.setattr(server, "_STATIC_DIR", ROOT / "bristlenose/server/static")
        workspace = stage_workspace(out / ".bristlenose", work / "private", protected_root=project,
                                    expected_study_id=base.study_id)
        try:
            with own_workspace(workspace) as boundary:
                app = server.create_app(project_dir=workspace.root, producer_boundary=boundary, workspace=workspace)
                runtime = enable_fenced_reads(app, workspace, boundary)
                sock = socket.socket()
                sock.bind(("127.0.0.1", 0))
                sock.listen(128)
                port = sock.getsockname()[1]
                runner = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port,
                                                       log_level="warning", lifespan="on"))
                worker = threading.Thread(target=runner.run, kwargs={"sockets": [sock]}, daemon=True)
                worker.start()
                probe = None
                try:
                    deadline = time.monotonic() + 30
                    while not runner.started and worker.is_alive() and time.monotonic() < deadline:
                        time.sleep(0.05)
                    if not runner.started:
                        raise RuntimeError("Synthetic server did not start")
                    live = output / "live.json"
                    live.write_text(json.dumps({"url": f"http://127.0.0.1:{port}", "actor": boundary.actor,
                                                "control": str(work), "project": "Private identity"}))
                    command = [node, str(Path(__file__).with_name("browser_view_probe.cjs")),
                               str(live), str(output), str(e2e_root)]
                    with (output / "probe.log").open("w") as log:
                        probe = subprocess.Popen(command, stdout=log, stderr=subprocess.STDOUT)
                        deadline = time.monotonic() + 120
                        fenced = False
                        while probe.poll() is None and worker.is_alive() and time.monotonic() < deadline:
                            if (work / "fence").exists() and not fenced:
                                incoming = base.model_copy(update={"checkpoint_id": str(uuid4()),
                                                                   "previous_checkpoint_id": base.checkpoint_id})
                                cp._replace_record(out / ".bristlenose" / cp.RECORD_NAME, incoming)
                                try:
                                    observe_workspace(workspace, boundary, out / ".bristlenose")
                                except cp.CheckpointError as exc:
                                    if exc.reason != "workspace_source_changed":
                                        raise
                                fenced = True
                                (work / "fenced").write_text("workspace_source_changed")
                            time.sleep(0.05)
                        stop_probe(probe)
                        result_code = probe.returncode
                finally:
                    if probe is not None:
                        stop_probe(probe)
                    runner.should_exit = True
                    worker.join(15)
                    sock.close()
                    if worker.is_alive():
                        raise RuntimeError("Synthetic server failed to stop")
                    closed = {"reader_prepared": runtime.reader is not None,
                              "reader_closed": runtime.closed, "teardown_ok": runtime.teardown_ok}
                    (output / "closed.json").write_text(json.dumps(closed))
        except cp.CheckpointError as exc:
            if exc.reason != "workspace_source_changed":
                raise
    if result_code != 0 or not all(closed.values()) or not (output / "result.json").is_file():
        raise RuntimeError(f"Browser view proof failed; inspect {output / 'probe.log'}")
    print((output / "result.json").read_text())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True, help="New receipt directory; must not exist")
    parser.add_argument("--e2e-root", type=Path, default=ROOT / "e2e")
    parser.add_argument("--node", default="node")
    args = parser.parse_args()
    run(args.out.resolve(), args.e2e_root.resolve(), args.node)
