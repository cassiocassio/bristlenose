"""One human, home finished before handover; only delayed file delivery afterwards.

Compare manifest-only admission against an isolated office working database.
No collaboration, distributed ownership, version archive or merge implementation.
"""
from __future__ import annotations

import argparse
import hashlib
import itertools
import json
import shutil
import sqlite3
import tempfile
import uuid
from pathlib import Path

from probe import edited_text, route_patch, seed_db

FILES = {"report.db", "transcript.txt", "media.bin"}


def checkpoint(root, version, parent=None, stopped=True, clock="2026-10-27T10:00:00Z"):
    """Home prepares a closed checkpoint BEFORE any delivery or office edits."""
    root.mkdir(parents=True)
    live = root / "home.db"
    engine = seed_db(live, generation=version)
    route_patch(engine, version + ": home saved edit")
    engine.dispose()
    snapshot = root / "report.db"
    with sqlite3.connect(live) as source, sqlite3.connect(snapshot) as target:
        source.backup(target)
    data = {"report.db": snapshot.read_bytes(), "transcript.txt": (version + ": transcript").encode(),
            "media.bin": version.encode() * 16}
    manifest = {"schema": 1, "version": version, "parent": parent,
                "producer_writers_stopped": stopped, "completed_at": clock,
                "files": {name: hashlib.sha256(value).hexdigest() for name, value in data.items()}}
    return {**data, "handover.json": json.dumps(manifest, sort_keys=True).encode()}


def metadata(data):
    try:
        record = json.loads(data["handover.json"])
        if not isinstance(record, dict) or type(record.get("schema")) is not int or record.get("schema") != 1:
            return None
        if not isinstance(record.get("version"), str) or not record["version"]:
            return None
        if record.get("parent") is not None and not isinstance(record["parent"], str):
            return None
        if record.get("producer_writers_stopped") is not True:
            return None
        files = record.get("files")
        if not isinstance(files, dict) or set(files) != FILES:
            return None
        if any(not isinstance(h, str) or len(h) != 64 or
               any(c not in "0123456789abcdef" for c in h) for h in files.values()):
            return None
        return record
    except (KeyError, ValueError, TypeError):
        return None


def validate(data, scratch):
    record = metadata(data)
    if record is None:
        return None
    if any(name not in data or hashlib.sha256(data[name]).hexdigest() != digest
           for name, digest in record["files"].items()):
        return None
    # These are independently copied bytes. Never validate by opening a syncing DB.
    scratch.write_bytes(data["report.db"])
    try:
        db = sqlite3.connect(scratch.as_uri() + "?immutable=1", uri=True)
        try:
            if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                return None
            db.execute("SELECT text FROM quotes LIMIT 1").fetchone()
            db.execute("SELECT edited_text FROM quote_edits LIMIT 1").fetchone()
        finally:
            db.close()
    except sqlite3.DatabaseError:
        return None
    return record


class Office:
    """Synchronous experimental admission policy; NOT an all-writer fence.

    Source is an incoming delivery bag. One private DB; no revision history or
    merging. Explicit close-and-publish is tested separately for the return trip.
    """
    def __init__(self, root):
        self.root = root
        root.mkdir(parents=True)
        self.path = root / "office.db"
        self.version = None
        self.observed = None
        self.parents = {}
        self.state = "waiting"
        self.engine = None
        self.local_edits = False
        self.incarnation = str(uuid.uuid4())
        self.trace = []

    def grant(self):
        return self.incarnation

    def descendant(self, child, ancestor):
        visited = set()
        while child is not None and child not in visited:
            if child == ancestor:
                return True
            visited.add(child)
            child = self.parents.get(child)
        return False

    def inspect(self, incoming):
        record = metadata(incoming)
        if record is None:
            self.state = "waiting"
            self.incarnation = str(uuid.uuid4())
            return self.state
        version = record["version"]
        self.parents[version] = record["parent"]
        if self.observed is not None and version != self.observed:
            if self.descendant(self.observed, version):
                # Already saw B. Late A can neither erase this fact nor unlock.
                self.trace.append({"event": "older_record_ignored", "version": version})
                if self.version == self.observed:
                    # Active private B is already verified; late A cannot invalidate it.
                    self.state = "editable"
                return self.state
            if not self.descendant(version, self.observed):
                self.state = "unexpected_lineage"
                self.incarnation = str(uuid.uuid4())
                return self.state
        self.observed = version
        valid = validate(incoming, self.root / "candidate.db")
        if valid is None:
            self.state = "waiting"
            self.incarnation = str(uuid.uuid4())
            return self.state
        if self.engine is not None and self.version != version and self.local_edits:
            self.state = "newer_version_local_edits_retained"
            self.incarnation = str(uuid.uuid4())
            return self.state
        if version != self.version:
            if self.engine is not None:
                self.engine.dispose()
            shutil.copyfile(self.root / "candidate.db", self.path)
            from bristlenose.server.db import get_engine, sqlite_url
            self.engine = get_engine(sqlite_url(self.path))
            self.version = version
            self.incarnation = str(uuid.uuid4())
        self.state = "editable"
        return self.state

    def edit(self, grant, text):
        if self.state != "editable" or grant != self.incarnation:
            return False
        route_patch(self.engine, text)
        self.local_edits = True
        self.trace.append({"event": "real_patch", "text": text, "version": self.version})
        return True

    def close(self):
        self.state = "closed"
        self.incarnation = str(uuid.uuid4())
        if self.engine is not None:
            self.engine.dispose()
            self.engine = None



def publish_office(office, base, target):
    """Single synchronous fixture producer closes before publishing final curation.

    Does NOT implement stopping every actual product writer/worker/process.
    """
    parent = office.version
    previous_grant = office.grant()
    office.close()
    target.mkdir()
    snapshot = target / "report.db"
    with sqlite3.connect(office.path) as source, sqlite3.connect(snapshot) as destination:
        source.backup(destination)
    data = {name: base[name] for name in FILES}
    data["report.db"] = snapshot.read_bytes()
    record = {"schema": 1, "version": "C", "parent": parent,
              "producer_writers_stopped": True, "completed_at": "2026-10-27T12:00:00Z",
              "files": {name: hashlib.sha256(value).hexdigest() for name, value in data.items()}}
    assert not office.edit(previous_grant, "too late after office finished")
    return {**data, "handover.json": json.dumps(record, sort_keys=True).encode()}


def deliver(folder, name, data):
    """Locally injected delayed arrival, not claimed to be provider behaviour."""
    temp = folder / (name + ".incoming")
    temp.write_bytes(data[name])
    temp.replace(folder / name)


def run(root):
    # Both home generations are fully produced before the first office action.
    a = checkpoint(root / "home-a", "A")
    b = checkpoint(root / "home-b", "B", "A", clock="1999-01-01T00:00:00Z")
    result = {"assumption": "One human; no new home writes after handover. All home bytes prepared first.",
              "delivery_orders": [], "cases": {}}
    for index, order in enumerate(itertools.permutations(b)):
        office = Office(root / f"order-{index}")
        bag = dict(a)
        office.inspect(bag)
        # No edit at office yet. Arrival may update the privately browsed baseline.
        steps = []
        for name in order:
            bag[name] = b[name]
            state = office.inspect(bag)
            steps.append({"delivered": name, "state": state, "version": office.version,
                          "admitted_B": state == "editable" and office.version == "B"})
        assert office.version == "B" and office.state == "editable"
        home_edit = edited_text(office.engine)
        assert home_edit == "B: home saved edit"
        assert office.edit(office.grant(), "office edit after complete B")
        # Only OLD previously produced bytes arrive now; home does nothing.
        for name in order:
            bag[name] = a[name]
            office.inspect(bag)
        preserved = edited_text(office.engine) == "office edit after complete B"
        result["delivery_orders"].append({"order": list(order), "steps": steps,
                                           "office_edit_preserved_after_late_A": preserved,
                                           "final_state": office.state,
                                           "final_version": office.version, "home_edit_on_admission": home_edit})
        office.close()

    office = Office(root / "unseen-b")
    office.inspect(a)
    assert office.edit(office.grant(), "office edit before unseen B arrives")
    state = office.inspect(b)
    result["cases"]["unseen_newer_completion"] = {
        "initial_A_was_editable": True, "state_after_B": state,
        "office_edit_retained": edited_text(office.engine), "active_version": office.version}
    office.close()

    office = Office(root / "remember-announcement")
    office.inspect(a)
    old_grant = office.grant()
    only_marker = {**a, "handover.json": b["handover.json"]}
    early = office.inspect(only_marker)
    stale = office.inspect(a)
    stale_allowed = office.edit(old_grant, "must not land")
    complete = office.inspect(b)
    stale_after = office.edit(old_grant, "old A intent after B admission")
    fresh = office.edit(office.grant(), "fresh B edit")
    result["cases"]["marker_first_then_old_marker"] = {
        "early_B": early, "late_A": stale, "old_grant_during_wait": stale_allowed,
        "complete_B": complete, "old_A_grant_after_admission": stale_after,
        "fresh_B_grant": fresh, "final_edit": edited_text(office.engine)}
    office.close()

    # Control: admit B, write real office edit directly in the synced DB; a delayed
    # old B checkpoint replaces it even though NO person writes again at home.
    synced = root / "live-synced-control"
    synced.mkdir()
    for name in b:
        deliver(synced, name, b)
    assert validate(b, root / "validated.db")
    from bristlenose.server.db import get_engine, sqlite_url
    engine = get_engine(sqlite_url(synced / "report.db"))
    route_patch(engine, "office edit that should survive")
    before = edited_text(engine)
    # Close deliberately: avoid undefined behaviour from replacing an OPEN DB;
    # even this clean boundary loses the saved edit on subsequent reopen.
    engine.dispose()
    deliver(synced, "report.db", b)
    engine = get_engine(sqlite_url(synced / "report.db"))
    after = edited_text(engine)
    engine.dispose()
    result["cases"]["manifest_then_edit_synced_database_control"] = {
        "edit_before_late_delivery": before, "edit_after_reopen": after,
        "no_home_activity_after_handover": True,
        "schedule": "complete B; verified; real office PATCH; close DB; delayed pre-edit B DB; reopen"}

    # Home-analysis completion alone is not evidence all server writers stopped.
    unsealed = {**b, "handover.json": json.dumps({**json.loads(b["handover.json"]),
                                               "producer_writers_stopped": False}).encode()}
    result["cases"]["analysis_finished_without_writer_quiescence"] = {
        "admitted": validate(unsealed, root / "unsealed.db") is not None}
    corrupt = dict(b)
    corrupt["report.db"] = b["report.db"][:100]
    result["cases"]["partial_database"] = {
        "admitted": validate(corrupt, root / "corrupt.db") is not None}
    office = Office(root / "round-trip-office")
    office.inspect(b)
    assert office.edit(office.grant(), "office edit for return trip")
    c = publish_office(office, b, root / "office-published-c")
    round_trips = []
    for index, order in enumerate(itertools.permutations(c)):
        home = Office(root / f"return-home-{index}")
        bag = dict(b)
        home.inspect(bag)
        for name in order:
            bag[name] = c[name]
            home.inspect(bag)
        round_trips.append({"order": list(order), "version": home.version,
                            "state": home.state, "returned_edit": edited_text(home.engine)})
        home.close()
    result["return_trip_orders"] = round_trips
    result["clock_skew"] = {"B_finished_at": json.loads(b["handover.json"])["completed_at"],
                             "B_follows_A_by_parent": True, "clock_used_to_order": False}
    result["limits"] = [
        "Delivery is synthetic, not actual remote provider ordering",
        "producer_writers_stopped is a fixture assumption, not an implemented product fence",
        "One human A-to-B-to-C handover only; no simultaneous authors, arbitrary history or merging",
        "Private office DB isolates edits; it does not prove global latest knowledge",
        "File-backed real PATCH, but this policy is not wired into native/serve startup or all writers",
        "No restart persistence of observed generation/admission state is proved",
        "No zero-copy video strategy, source identity fix or OS sandbox implementation"]
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="bn-one-person-handover-") as directory:
        result = run(Path(directory))
    result["harness_sha256"] = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=2))
    print(json.dumps({"schedules": len(result["delivery_orders"]),
                      "all_private_edits_preserved": all(s["office_edit_preserved_after_late_A"]
                                                        for s in result["delivery_orders"]),
                      "return_trip_schedules": len(result["return_trip_orders"]),
                      "cases": result["cases"], "out": str(args.out)}, indent=2))


if __name__ == "__main__":
    main()
