"""Destructive schedules on owned synthetic data only. Green can mean a limit reproduced."""
from __future__ import annotations

import argparse
import hashlib
import json
import random
import sqlite3
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

from probe import CandidateGate, edited_text, route_patch, seed_db, validate_materialised


def packed(generation="A", **overrides):
    files = {"report.db": b"not a database", "transcript.json": b"{}", "recording.mp4": b"AAAAAAAA"}
    files.update(overrides)
    manifest = {"generation": generation, "files": {
        k: hashlib.sha256(v).hexdigest() for k, v in files.items()}}
    return {**files, "manifest.json": json.dumps(manifest).encode()}


def laboratory(root):
    results = {}
    engine = seed_db(root / "restart.db")
    try:
        old = CandidateGate().grant()
        fresh = CandidateGate()
        results["restart_accepts_previous_instance_grant"] = fresh.commit(
            old, lambda: route_patch(engine, "OLD INTENT AFTER RESTART"))
        results["restart_real_patch_text"] = edited_text(engine)
    finally:
        engine.dispose()
    gate = CandidateGate()
    partial = root / "partial.txt"

    def broken_action():
        partial.write_text("first write survived")
        raise OSError("injected ENOSPC before second write")

    try:
        gate.commit(gate.grant(), broken_action)
    except OSError:
        pass
    results["failed_action_leaves_partial_write_and_gate_editable"] = (
        partial.exists() and gate.editable)
    program = (
        "from probe import CandidateGate; g=CandidateGate(); "
        "print('entered', flush=True); g.commit(g.grant(), g.stop)"
    )
    try:
        subprocess.run([sys.executable, "-c", program], cwd=Path(__file__).parent,
                       capture_output=True, timeout=2, check=True)
        results["reentrant_stop_deadlocks"] = False
    except subprocess.TimeoutExpired as exc:
        results["reentrant_stop_deadlocks"] = b"entered" in (exc.stdout or b"")
    gate.stop()
    isolated = root / "other-process.txt"
    program = (
        "from pathlib import Path; from probe import CandidateGate; "
        "g=CandidateGate(); g.commit(g.grant(), lambda: Path(__import__('sys').argv[1])"
        ".write_text('independent writer'))"
    )
    subprocess.run([sys.executable, "-c", program, str(isolated)],
                   cwd=Path(__file__).parent, capture_output=True, timeout=10, check=True)
    results["another_process_ignores_parent_stop"] = isolated.exists()
    files = packed()
    results["hash_valid_invalid_database_accepted"] = validate_materialised(files) == "A"
    bad_db = root / "invalid.db"
    bad_db.write_bytes(files["report.db"])
    try:
        with sqlite3.connect(bad_db) as db:
            db.execute("PRAGMA integrity_check").fetchall()
        results["sqlite_rejects_hash_valid_database"] = False
    except sqlite3.DatabaseError:
        results["sqlite_rejects_hash_valid_database"] = True
    results["older_complete_generation_still_accepted"] = (
        validate_materialised(packed("B")) == "B" and validate_materialised(packed("A")) == "A")
    manifest = files["manifest.json"]
    truncations = []
    for n in range(len(manifest)):
        truncations.append(validate_materialised({**files, "manifest.json": manifest[:n]}) is None)
    results["truncated_manifest_rejected"] = {"count": len(truncations), "all": all(truncations)}
    malformed = []
    for value in [None, [], 42, {"files": list(files.keys())[:3], "generation": "A"},
                  {"files": [], "generation": "A"}]:
        try:
            outcome = validate_materialised({**files, "manifest.json": json.dumps(value).encode()})
            malformed.append({"input": value, "outcome": outcome})
        except Exception as exc:
            malformed.append({"input": value, "exception": type(exc).__name__})
    results["malformed_manifest_outcomes"] = malformed
    results["invalid_generation_type_accepted"] = validate_materialised(packed(["A"])) == ["A"]
    rng = random.Random(179)
    generations = [packed(g, **{"report.db": (g * 32).encode(),
                                     "transcript.json": json.dumps({"generation": g}).encode(),
                                     "recording.mp4": (g * 64).encode()}) for g in "ABC"]
    current = dict(generations[0])
    accepted = 0
    regressed = 0
    last = "A"
    for _ in range(10000):
        source = rng.choice(generations)
        key = rng.choice(list(source))
        current[key] = source[key]
        value = validate_materialised(current)
        if value is not None:
            accepted += 1
            regressed += value < last
            last = value
    results["seeded_delivery_storm"] = {"seed": 179, "events": 10000,
                                         "accepted": accepted, "accepted_regressions": regressed}
    return results


def filesystem_probe(root):
    """Real SQLite and replacement operations; no sync API or unrelated files."""
    root.mkdir(exist_ok=False)
    token = str(uuid.uuid4())
    (root / "OWNERSHIP.json").write_text(json.dumps({
        "purpose": "Bristlenose disposable synthetic reliability POC", "token": token,
        "no_participant_data": True, "created": time.time()}))
    start = time.monotonic()
    path = root / "study.db"
    db = sqlite3.connect(path)
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("PRAGMA wal_autocheckpoint=0")
    db.execute("CREATE TABLE synthetic (value TEXT)")
    db.execute("INSERT INTO synthetic VALUES ('A')")
    db.commit()
    db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    db.execute("UPDATE synthetic SET value='B'")
    db.commit()
    raw = root / "raw-copy.db"
    raw.write_bytes(path.read_bytes())
    backup = root / "backup.db"
    with sqlite3.connect(backup) as target:
        db.backup(target)

    def read(p):
        connection = sqlite3.connect(f"file:{p}?mode=ro", uri=True)
        try:
            return connection.execute("SELECT value FROM synthetic").fetchone()[0]
        finally:
            connection.close()

    results = {"path": str(root), "raw_copy": read(raw), "backup": read(backup)}
    # Keep source WAL active, copy only DB+WAL, observe read-only-created sidecars.
    walcopy = root / "wal-copy.db"
    walcopy.write_bytes(path.read_bytes())
    Path(str(walcopy) + "-wal").write_bytes(Path(str(path) + "-wal").read_bytes())
    before = {p.name for p in root.iterdir()}
    results["wal_readonly_value"] = read(walcopy)
    results["readonly_created_sidecars"] = sorted({p.name for p in root.iterdir()} - before)
    db.close()
    crash = root / "crash.db"
    with sqlite3.connect(crash) as setup:
        setup.execute("CREATE TABLE synthetic (value TEXT)")
        setup.execute("INSERT INTO synthetic VALUES ('committed')")
    crash_program = (
        "import sqlite3,sys,time; d=sqlite3.connect(sys.argv[1]); "
        "d.execute('BEGIN IMMEDIATE'); "
        "d.execute(\"UPDATE synthetic SET value='uncommitted'\"); "
        "print('UNCOMMITTED_READY',flush=True); time.sleep(60)"
    )
    try:
        subprocess.run([sys.executable, "-c", crash_program, str(crash)],
                       capture_output=True, timeout=2, check=True)
        results["crash_injected_after_uncommitted_write"] = False
    except subprocess.TimeoutExpired as exc:
        results["crash_injected_after_uncommitted_write"] = (
            b"UNCOMMITTED_READY" in (exc.stdout or b""))
    results["crash_recovered_value"] = read(crash)
    with sqlite3.connect(crash) as recovered:
        results["crash_integrity"] = recovered.execute("PRAGMA integrity_check").fetchone()[0]
    media = root / "synthetic-media.bin"
    media.write_bytes(b"A" * 4096)
    first = media.read_bytes()[:2048]
    replacement = root / "replacement.tmp"
    replacement.write_bytes(b"B" * 4096)
    replacement.replace(media)
    second = media.read_bytes()[2048:]
    results["separate_reads_mix_generations"] = first + second == b"A" * 2048 + b"B" * 2048
    # Open fd survives replacement; separate path opens need not share its generation.
    with media.open("rb") as held:
        replacement.write_bytes(b"C" * 4096)
        replacement.replace(media)
        results["held_descriptor"] = held.read(1).decode()
        results["new_descriptor"] = media.read_bytes()[:1].decode()
    anomalies = []
    for n in range(200):
        expected = hashlib.sha256(f"synthetic-{n}".encode()).hexdigest().encode() * 64
        replacement.write_bytes(expected)
        replacement.replace(media)
        actual = media.read_bytes()
        if actual != expected:
            anomalies.append(n)
    results["atomic_replace_iterations"] = 200
    results["unexpected_immediate_readbacks"] = anomalies
    results["canary_sha256"] = hashlib.sha256(media.read_bytes()).hexdigest()
    results["canary_size"] = media.stat().st_size
    results["elapsed_seconds"] = time.monotonic() - start
    (root / "OBSERVATIONS.json").write_text(json.dumps(results, indent=2))
    return results


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--filesystem", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    if args.filesystem:
        result = filesystem_probe(args.filesystem)
    else:
        with tempfile.TemporaryDirectory(prefix="bn-adversarial-") as directory:
            result = laboratory(Path(directory))
    rendered = json.dumps(result, indent=2)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(rendered + "\n")
    print(rendered)


if __name__ == "__main__":
    main()
