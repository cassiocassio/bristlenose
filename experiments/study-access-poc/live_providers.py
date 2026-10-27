"""Bounded real-volume runs. Only new uniquely named synthetic folders are written.

No provider settings, eviction, user studies, or remote device operations.
Outputs intentionally retained for inspection; no cleanup traverses provider roots.
"""
from __future__ import annotations

import concurrent.futures
import hashlib
import json
import subprocess
import sys
import time
import uuid
from pathlib import Path


def main():
    roots = {
        "local": Path("/private/tmp"),
        "icloud": Path.home() / "Library/Mobile Documents/com~apple~CloudDocs",
        "dropbox": Path.home() / "Library/CloudStorage/Dropbox",
        "onedrive": Path.home() / "Library/CloudStorage/OneDrive-Personal",
    }
    run_id = "Bristlenose-POC-" + time.strftime("%Y%m%d") + "-" + uuid.uuid4().hex[:8]
    out = Path(__file__).parent / "out" / "adversarial" / run_id
    out.mkdir(parents=True, exist_ok=False)

    def run(item):
        name, parent = item
        path = parent / run_id
        command = [sys.executable, str(Path(__file__).with_name("adversarial.py")),
                   "--filesystem", str(path), "--out", str(out / (name + ".json"))]
        started = time.monotonic()
        try:
            result = subprocess.run(command, capture_output=True, text=True, timeout=45)
            if result.returncode:
                return {"provider": name, "path": str(path), "exit": result.returncode,
                        "stderr": result.stderr[-2500:]}
            observed = json.loads(result.stdout)
            # Watch only our own canary, bound each filesystem read in a child too.
            unexpected = []
            samples = []
            for sample in range(15):
                program = ("import pathlib,hashlib,sys; p=pathlib.Path(sys.argv[1]); "
                           "print(hashlib.sha256(p.read_bytes()).hexdigest())")
                readback = subprocess.run([sys.executable, "-c", program,
                                           str(path / "synthetic-media.bin")],
                                          capture_output=True, text=True, timeout=3)
                value = readback.stdout.strip()
                samples.append({"at_seconds": time.monotonic() - started,
                                "sha256": value, "exit": readback.returncode})
                if readback.returncode or value != observed["canary_sha256"]:
                    unexpected.append(sample)
                time.sleep(2)
            observed["watch_samples"] = samples
            observed["unexpected_delayed_readbacks"] = unexpected
            observed["watch_seconds"] = time.monotonic() - started
            (out / (name + ".json")).write_text(json.dumps(observed, indent=2))
            return {"provider": name, "path": str(path), "observations": observed}
        except subprocess.TimeoutExpired as exc:
            return {"provider": name, "path": str(path), "timeout_seconds": exc.timeout}

    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(run, roots.items()))
    report = {"run_id": run_id, "harness_sha256": hashlib.sha256(
        Path(__file__).read_bytes()).hexdigest(), "runs": results,
        "scope": "Local filesystem operations on live provider paths; no remote writer, "
                 "upload completion, eviction or remote conflict is proved."}
    (out / "provider-runs.json").write_text(json.dumps(report, indent=2))
    print(json.dumps({"report": str(out / "provider-runs.json"), "runs": results}, indent=2))


if __name__ == "__main__":
    main()
