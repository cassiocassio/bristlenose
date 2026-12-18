#!/usr/bin/env python3
"""Say which studies on this Mac main can no longer open, before anyone needs them.

    .venv/bin/python scripts/check-study-stamps.py [--also <folder> ...] [--quiet]

Finds every study database (``.bristlenose/bristlenose.db``) under main's trial-runs
folder, nested studies and set-aside reports included, and in every study the Mac
sidebars list (``projects.json``, sandboxed and not, and each branch Debug build's own
under ``branches/``). Sorts each by the revision its database is stamped with:

- **released**: a release shipped it; every build from then on opens the study.
- **main only**: main has it and no release yet; the next release opens the study.
- **branch copy**: a branch's own clone (``scripts/branch-studies.sh``), ahead of main as
  expected, and the branch's to throw away.
- **unknown to main**: a branch build upgraded the study. No build of main opens it, and
  none ever will, because the branch renumbers its migrations when it merges. The 3–8 Dec
  2026 ``notebook-lens`` builds did this to four studies (docs/design-branch-studies.md).

Exit 1 when any study is unknown to main; 3 when it couldn't check everything (a study
or sidebar it couldn't read, a folder that isn't there, a drive that is away), with each
named; 0 only when it checked every study it was pointed at. Read-only: a database is
opened ``immutable=1``, or, when its write-ahead log holds changes, through a copy in a
temporary folder, so the stamp read is the one main would see and nothing is written
beside it. Run it from main's checkout: another branch's code knows that branch's
migrations and would call its studies fine.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sqlite3
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

#: The Mac sidebar, sandboxed (every build since the alpha) and not (early Debug builds).
SIDEBARS = (
    Path.home() / "Library/Containers/app.bristlenose/Data/Library/Application Support"
    / "Bristlenose/projects.json",
    Path.home() / "Library/Application Support/Bristlenose/projects.json",
)
#: Each branch Debug build's own sidebar (SidebarScope.swift), beside the shared one.
BRANCH_SIDEBARS = "branches/*/projects.json"

#: ``SF_DATALESS`` from ``<sys/stat.h>``: a cloud placeholder whose bytes aren't on disk.
SF_DATALESS = 0x40000000


def _branch() -> str:
    try:
        out = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--abbrev-ref", "HEAD"],
                             capture_output=True, text=True, timeout=10, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return out.stdout.strip()


class UnreadableError(Exception):
    """A sidebar file that exists but can't be read as one."""


def sidebar_studies(index: Path) -> list[Path]:
    """The study folders a sidebar file lists; nothing when the file is absent.

    Raises ``UnreadableError`` when it is there but can't be read or isn't a sidebar.
    """
    try:
        text = index.read_text(encoding="utf-8")
    except FileNotFoundError:
        return []
    except OSError as err:
        raise UnreadableError(f"{index}: {err.strerror or err}") from err
    try:
        data = json.loads(text)
    except ValueError as err:
        raise UnreadableError(f"{index}: not JSON ({err})") from err
    if not isinstance(data, dict) or not isinstance(data.get("projects", []), list):
        raise UnreadableError(f"{index}: not a sidebar file")
    return [Path(r["path"]) for r in data.get("projects", [])
            if isinstance(r, dict) and r.get("path")]


#: Folders a study never hides in, and that are big to walk.
SKIP_DIRS = {".git", "node_modules", "venv", ".venv", "__pycache__", ".bristlenose"}


def study_databases(folder: Path, depth: int) -> list[Path]:
    """Every ``.bristlenose/bristlenose.db`` at most ``depth`` folders below ``folder``.

    Doesn't follow links to folders, so a link can't loop or lead the walk off the disk.
    """
    found: list[Path] = []
    level = [folder]
    for _ in range(depth + 1):
        below: list[Path] = []
        for here in level:
            db = here / ".bristlenose" / "bristlenose.db"
            if db.is_file() or db.is_symlink():
                found.append(db)
            try:
                children = list(here.iterdir())
            except OSError:
                continue
            below += [c for c in children
                      if c.name not in SKIP_DIRS and c.is_dir() and not c.is_symlink()]
        level = below
    return found


def stamp_of(db: Path) -> str | None:
    """The database's revision as main would read it, writing nothing beside it.

    ``immutable=1`` ignores the write-ahead log, so a stamp a running or killed build
    committed there would be missed. When the log holds anything, read a copy instead.
    """
    wal = db.with_name(db.name + "-wal")
    if wal.exists() and wal.stat().st_size > 0:
        with tempfile.TemporaryDirectory(prefix="check-study-stamps-") as tmp:
            copy = Path(tmp) / "bristlenose.db"
            shutil.copyfile(db, copy)
            shutil.copyfile(wal, Path(tmp) / "bristlenose.db-wal")
            return _read_stamp(sqlite3.connect(copy))
    return _read_stamp(sqlite3.connect(f"file:{db.as_posix()}?immutable=1", uri=True))


def _read_stamp(con: sqlite3.Connection) -> str | None:
    """The stamp, or None for a study from before Alembic (no ``alembic_version`` table)."""
    try:
        has_table = con.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' "
                                "AND name = 'alembic_version'").fetchone()
        row = con.execute("SELECT version_num FROM alembic_version").fetchone() \
            if has_table else None
    finally:
        con.close()
    return row[0] if row else None


def classify(stamp: str | None, known: set[str], released: frozenset[str]) -> str:
    if stamp is None:
        return "unstamped"
    if stamp in released:
        return "released"
    if stamp in known:
        return "main only"
    return "unknown to main"


#: Kinds that mean the scan couldn't look, so it can't say "all fine".
COULDNT_CHECK = ("unreadable", "not reachable")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--also", action="append", default=[], type=Path,
                    help="another study folder, or a folder of studies, to check")
    ap.add_argument("--sidebar", action="append", type=Path,
                    help="read this sidebar file instead of the Mac's (for tests)")
    ap.add_argument("--trial-runs", type=Path, default=ROOT / "trial-runs",
                    help="the trial-runs folder to read (default: this checkout's)")
    ap.add_argument("--any-branch", action="store_true",
                    help="run on a branch other than main anyway (its migrations count)")
    ap.add_argument("--quiet", action="store_true", help="print only problems")
    args = ap.parse_args(argv)

    branch = _branch()
    if branch != "main" and not args.any_branch:
        print(f"check-study-stamps: this checkout is on {branch or 'no branch'}, not main. "
              "Run it from main's checkout: a branch's code knows its own migrations and "
              "would call the studies it locked fine. (--any-branch to run anyway.)",
              file=sys.stderr)
        return 2
    missing = [p for p in args.also if not p.exists()]
    if missing:
        print(f"check-study-stamps: no such folder: {', '.join(map(str, missing))}",
              file=sys.stderr)
        return 2

    from bristlenose.server.db import is_branch_copy, known_revisions
    from bristlenose.server.released_revisions import RELEASED

    known, _head = known_revisions()
    found: dict[str, list[tuple[str | None, Path]]] = {}

    def note(kind: str, folder: Path, stamp: str | None = None) -> None:
        found.setdefault(kind, []).append((stamp, folder))

    databases: list[Path] = []
    if args.trial_runs.is_dir():
        databases += study_databases(args.trial_runs, depth=5)
    indexes = list(args.sidebar or SIDEBARS)
    if not args.sidebar:
        for shared in SIDEBARS:
            indexes += sorted(shared.parent.glob(BRANCH_SIDEBARS))
    for index in indexes:
        try:
            listed = sidebar_studies(index)
        except UnreadableError as err:
            note("unreadable", Path(str(err)))
            continue
        for folder in listed:
            try:
                folder.stat()
            except OSError:
                # Moved, deleted, or on a drive that is away (ENOENT for an unmounted
                # /Volumes path, EIO for a failing one, 18 Dec 2026).
                note("not reachable", folder)
                continue
            databases += study_databases(folder, depth=2)
    for extra in args.also:
        databases += study_databases(extra, depth=5)

    seen: set[Path] = set()
    for db in databases:
        tree = db.parent.parent
        try:
            key = db.resolve()
            st = db.stat()
        except OSError:
            note("not reachable", tree)
            continue
        if key in seen:
            continue
        seen.add(key)
        if not stat.S_ISREG(st.st_mode):
            note("unreadable", tree)
            continue
        if getattr(st, "st_flags", 0) & SF_DATALESS:
            # In the cloud only: reading it would start a download, and could hang.
            note("not reachable", tree)
            continue
        try:
            stamp = stamp_of(db)
            kind = classify(stamp, known, RELEASED)
        except (sqlite3.Error, OSError):
            stamp, kind = None, "unreadable"
        if kind == "unknown to main" and any(is_branch_copy(f) for f in (tree, tree.parent)):
            kind = "branch copy"
        note(kind, tree, stamp)

    order = ("unknown to main", "unreadable", "not reachable", "unstamped", "branch copy",
             "main only", "released")
    quiet_kinds = ("unstamped", "branch copy", "main only", "released")
    for kind in order:
        rows = found.get(kind, [])
        if not rows or (args.quiet and kind in quiet_kinds):
            continue
        print(f"{kind}: {len(rows)}")
        if kind != "released":
            for stamp, folder in rows:
                print(f"    {stamp or '-':>14}  {folder}")
    locked = len(found.get("unknown to main", []))
    blind = sum(len(found.get(k, [])) for k in COULDNT_CHECK)
    if locked:
        print(f"\n{locked} {'study' if locked == 1 else 'studies'} can't be opened by main or "
              "any release. A branch build upgraded them; see docs/design-branch-studies.md "
              "§ Repair.")
        return 1
    if blind:
        print(f"\nCouldn't check {blind}: see above. The {len(seen)} studies it could read "
              "all open in main.")
        return 3
    if not seen:
        print("\nFound no study to check: is this the right trial-runs folder?")
        return 3
    if not args.quiet:
        print(f"\nAll {len(seen)} studies open in main.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
