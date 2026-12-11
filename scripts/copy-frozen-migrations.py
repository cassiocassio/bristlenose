#!/usr/bin/env python3
"""Copy the frozen migrations into DEST, for a fixture that stands in for a built sidecar.

The test fixtures of the shipping gates and the Release archive rehearsal need a sidecar
whose migrations check-migrations-frozen.py accepts. Copying the working tree's would make
every test run require the tree to be frozen, but a migration is frozen when a build
leaves the machine, not when its file lands (docs/design-schema-evolution.md R14). So this
copies only the files tests/fixtures/released-migrations.json registers, each the tree's
copy with the registered blob.

Stdlib only, Python 3.9. Usage: copy-frozen-migrations.py DEST
Exit: 0 copied · 1 a registered migration is missing or edited in the tree · 2 usage.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VERSIONS = ROOT / "bristlenose" / "server" / "alembic" / "versions"
REGISTER = ROOT / "tests" / "fixtures" / "released-migrations.json"


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print(__doc__, file=sys.stderr)
        return 2
    dest = Path(argv[0])
    dest.mkdir(parents=True, exist_ok=True)
    entries = json.loads(REGISTER.read_text(encoding="utf-8"))["migrations"]
    for name, entry in sorted(entries.items()):
        path = VERSIONS / name
        data = path.read_bytes() if path.is_file() else None
        if data is None or hashlib.sha1(  # noqa: S324 — git's blob id
                b"blob %d\0" % len(data) + data).hexdigest() != entry["blob"]:
            print(f"{name}: missing or edited in the tree; it is registered", file=sys.stderr)
            return 1
        (dest / name).write_bytes(data)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
