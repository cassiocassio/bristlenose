#!/usr/bin/env python3
"""Refuse to ship a build whose database migrations are not frozen.

WHY THIS EXISTS

A migration upgrades a researcher's study in place. Once a build carrying it has run on
someone else's machine, its text is history: the studies it upgraded will never run a
corrected copy. A TestFlight beta or a .dmg reaches researchers without a release tag,
so "frozen at the release" is too late. The owner's ruling (11 Dec 2026,
docs/design-schema-evolution.md R14): a beta is a release, and nothing leaves the
machine carrying a migration that is not frozen.

"Frozen" means listed in tests/fixtures/released-migrations.json with the same git blob
id. The register is append-only. A new migration is frozen by
`scripts/build-study-corpus.py --ref HEAD`, which also archives the build's study
format, and by committing what it wrote.

WHAT IT CHECKS, on the working tree or on a built artefact:
  1. every migration file is registered, with the same blob id (none new, none edited)
  2. every registered migration is present (a build without one cannot open a study
     that has it)
  3. the files form one chain whose head is the register's head
  4. a study at that head is archived in tests/fixtures/study-corpus/ (made by that
     build's own code), so the upgrade test covers the format being shipped
  5. on a built app or sidecar: the stamp build-sidecar.sh wrote (.file-formats.json, the
     digest of what the bundle's own code writes as sessions.json, study.json and
     people.yaml) names only formats tests/fixtures/file-corpus/ archives. A missing stamp
     is a refusal: the bundle carries no Python source this script could run instead.
     On the tree, the same check is `scripts/build-file-corpus.py --check-tree`, which
     needs the project's venv; build-all.sh and build-dmg.sh run both.

CALLERS (a gate nothing calls is a comment; scripts/test-check-migrations-frozen.py
fails if one of these stops calling it):
  desktop/scripts/build-all.sh             pre-flight, signed builds
  desktop/scripts/build-dmg.sh             pre-flight
  desktop/scripts/check-pkg-shippable.sh   on the .app inside the App Store .pkg
  desktop/scripts/check-dmg-shippable.sh   on the .app inside the .dmg
  desktop/Bristlenose/Bristlenose.xcodeproj  "Copy Sidecar Resources", Release only,
                                           on the sidecar about to be embedded (an
                                           archive made in Xcode's Organizer)
  .github/workflows/release.yml            on the wheel and sdist, before PyPI
  .github/workflows/snap.yml               on the tree, in a run that can publish (a
                                           dispatch for edge, a tag for stable)
  scripts/release.sh                       the tag step, before `git tag` (release.yml
                                           checks the wheel only after the tag is pushed)
The register and the corpora must also be committed (in a git checkout): a migration is
frozen by the commit that registers it.

Usage:
  check-migrations-frozen.py                 the working tree
  check-migrations-frozen.py PATH...         artefacts: an .app or any directory, a
                                             .whl, an sdist .tar.gz
  --root PATH                                the repository (register and corpus);
                                             default: this script's parent

Exit: 0 frozen · 1 not frozen · 2 usage, or an unreadable register or artefact (the
callers treat any non-zero as a refusal, so a broken input fails closed).
Standard library only, Python 3.9+ (Xcode's /usr/bin/python3).
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import subprocess
import sys
import tarfile
import zipfile
from collections.abc import Callable, Iterable
from functools import partial
from pathlib import Path
from typing import Any

SUFFIX = "bristlenose/server/alembic/versions/"
FIX = ("Freeze it before building: `.venv/bin/python scripts/build-study-corpus.py --ref HEAD`, "
       "commit tests/fixtures/released-migrations.json and tests/fixtures/study-corpus/, "
       "then build again (docs/design-schema-evolution.md R14).")
FILE_FIX = ("Freeze it before building: `.venv/bin/python scripts/build-study-corpus.py --ref HEAD`, "
            "commit tests/fixtures/file-corpus/, rebuild the sidecar, then build again "
            "(docs/design-schema-evolution.md R14).")
#: Where build-sidecar.sh leaves the stamp: the sidecar folder, or that folder in an .app.
STAMP = ".file-formats.json"
STAMP_PLACES = (STAMP, "Contents/Resources/bristlenose-sidecar/" + STAMP)


class UnreadableError(Exception):
    pass


def blob_id(data: bytes) -> str:
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()  # noqa: S324


def revision_ids(data: bytes, name: str) -> tuple[str, str | None]:
    found: dict[str, object] = {}
    try:
        tree = ast.parse(data.decode("utf-8"))
    except (SyntaxError, UnicodeDecodeError) as exc:
        raise UnreadableError(f"{name}: not readable Python ({exc})") from exc
    for node in tree.body:
        value: ast.expr | None
        if isinstance(node, ast.Assign):
            targets, value = node.targets, node.value
        elif isinstance(node, ast.AnnAssign):
            targets, value = [node.target], node.value
        else:
            continue
        for tgt in targets:
            if value is not None and isinstance(tgt, ast.Name) and tgt.id in (
                    "revision", "down_revision"):
                try:
                    found[tgt.id] = ast.literal_eval(value)
                except ValueError as exc:
                    raise UnreadableError(f"{name}: {tgt.id} is not a literal") from exc
    top = {id(n) for n in tree.body}
    for node in ast.walk(tree):
        if id(node) in top or not isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
            continue
        names = node.targets if isinstance(node, ast.Assign) else [node.target]
        if any(isinstance(n, ast.Name) and n.id in ("revision", "down_revision") for n in names):
            # Alembic reads the module's attribute after it runs; a second assignment
            # inside an if or a function would make it load a revision this check never
            # saw (synthetic attack, 12 Dec 2026).
            raise UnreadableError(f"{name}: revision ids must be set once, at the top level")
    rev, down = found.get("revision"), found.get("down_revision")
    if not isinstance(rev, str) or not (down is None or isinstance(down, str)):
        raise UnreadableError(f"{name}: no readable revision/down_revision")
    return rev, down


def _keep(name: str) -> bool:
    return name.endswith(".py") and name != "__init__.py" and "/" not in name


def from_directory(base: Path) -> dict[str, dict[str, bytes]]:
    """Every migration set under ``base``, keyed by where it sits."""
    sets: dict[str, dict[str, bytes]] = {}
    for f in sorted(base.rglob("*.py")):
        rel = f.relative_to(base).as_posix()
        i = rel.rfind(SUFFIX)
        if i < 0 or not _keep(rel[i + len(SUFFIX):]):
            continue
        sets.setdefault(rel[:i + len(SUFFIX)], {})[rel[i + len(SUFFIX):]] = f.read_bytes()
    return sets


def from_members(
        names_and_data: Iterable[tuple[str, Callable[[], bytes]]],
) -> dict[str, dict[str, bytes]]:
    sets: dict[str, dict[str, bytes]] = {}
    for rel, read in names_and_data:
        i = rel.rfind(SUFFIX)
        if i < 0 or not _keep(rel[i + len(SUFFIX):]):
            continue
        sets.setdefault(rel[:i + len(SUFFIX)], {})[rel[i + len(SUFFIX):]] = read()
    return sets


def _tar_read(t: tarfile.TarFile, m: tarfile.TarInfo) -> bytes:
    f = t.extractfile(m)
    if f is None:
        raise UnreadableError(f"{m.name}: not a regular file")
    return f.read()


def migration_sets(path: Path) -> dict[str, dict[str, bytes]]:
    try:
        if path.is_dir():
            return from_directory(path)
        if path.suffix == ".whl" or path.suffix == ".zip":
            with zipfile.ZipFile(path) as z:
                return from_members((n, partial(z.read, n)) for n in z.namelist())
        if path.name.endswith((".tar.gz", ".tgz", ".tar")):
            with tarfile.open(path) as t:
                members = t.getmembers()
                odd = [m.name for m in members if SUFFIX in m.name and not m.isfile()
                       and not m.isdir()]
                if odd:  # a link pip would materialise as a file: can't vouch for it
                    raise UnreadableError(f"{path}: not a regular file: {odd[0]}")
                return from_members((m.name, partial(_tar_read, t, m))
                                    for m in members if m.isfile())
    except (OSError, zipfile.BadZipFile, tarfile.TarError) as exc:
        raise UnreadableError(f"{path}: {exc}") from exc
    raise UnreadableError(f"{path}: not a directory, wheel or sdist")


def archived_heads(root: Path) -> dict[str, str]:
    """alembic revision -> the archived fixture made by a build at that head."""
    out: dict[str, str] = {}
    for f in sorted((root / "tests" / "fixtures" / "study-corpus").glob("*/fixture.json")):
        if not (f.parent / "bristlenose.db").is_file():
            continue
        meta = json.loads(f.read_text(encoding="utf-8"))
        if not meta.get("opened") and meta.get("alembic_revision"):
            out.setdefault(meta["alembic_revision"], f.parent.name)
    return out


def chain_problems(where: str, revs: dict[str, str | None]) -> list[str]:
    """One chain: a single root, every parent present, every migration reached from it.

    Checking heads alone passes a migration whose parent is absent and a loop of
    migrations hanging off nothing, since neither adds a head (Codex review, 12 Dec 2026).
    """
    missing = sorted(f"{rev} -> {down}" for rev, down in revs.items()
                     if down is not None and down not in revs)
    if missing:
        return [f"{where}: a migration's parent is not among the migrations: {missing}"]
    roots = sorted(r for r, d in revs.items() if d is None)
    if len(roots) != 1:
        return [f"{where}: the chain needs one first migration, found {roots}"]
    children: dict[str, list[str]] = {}
    for rev, down in revs.items():
        if down is not None:
            children.setdefault(down, []).append(rev)
    seen, todo = set(), [roots[0]]
    while todo:
        rev = todo.pop()
        if rev not in seen:
            seen.add(rev)
            todo += children.get(rev, [])
    stray = sorted(set(revs) - seen)
    if stray:
        return [f"{where}: migrations not reached from the first one: {stray}"]
    return []


def check_set(where: str, files: dict[str, bytes], register: dict[str, dict[str, Any]],
              archived: dict[str, str]) -> list[str]:
    problems: list[str] = []
    for name in sorted(files):
        entry = register.get(name)
        if entry is None:
            problems.append(f"{where}{name}: not frozen (no build has shipped it). {FIX}")
        elif blob_id(files[name]) != entry["blob"]:
            problems.append(f"{where}{name}: edited since {entry['first_released']} shipped it. "
                            "A shipped migration never changes (R2): restore it and put the "
                            "change in a new migration.")
    for name in sorted(set(register) - set(files)):
        problems.append(f"{where}{name}: missing, but {register[name]['first_released']} shipped "
                        "it; this build could not open a study that has it.")
    if problems:
        return problems
    revs: dict[str, str | None] = {}
    for name, data in sorted(files.items()):
        rev, down = revision_ids(data, where + name)
        if rev in revs:
            problems.append(f"{where}{name}: revision {rev} is used by another migration too")
        revs[rev] = down
    if problems:
        return problems
    problems += chain_problems(where, revs)
    if problems:
        return problems
    downs = set(revs.values())
    heads = sorted(r for r in revs if r not in downs)
    reg_heads = sorted({e["revision"] for e in register.values()}
                       - {e["down_revision"] for e in register.values()})
    if len(heads) != 1 or heads != reg_heads:
        problems.append(f"{where}: the chain's heads are {heads}, the register's are {reg_heads}")
    elif heads[0] not in archived:
        problems.append(f"{where}: no study at revision {heads[0]} is archived in "
                        f"tests/fixtures/study-corpus/, so nothing tests the format this build "
                        f"ships. {FIX}")
    return problems


_FROZEN_BY = ["tests/fixtures/released-migrations.json", "tests/fixtures/study-corpus",
              "tests/fixtures/file-corpus"]


def archived_formats(root: Path) -> dict[str, set[str]]:
    """Per kind of file, the digests of the formats tests/fixtures/file-corpus/ archives."""
    out: dict[str, set[str]] = {}
    base = root / "tests" / "fixtures" / "file-corpus"
    for meta in sorted(base.glob("*/*/fixture.json")):
        out.setdefault(meta.parent.parent.name, set()).add(
            json.loads(meta.read_text(encoding="utf-8"))["digest"])
    return out


def stamp_problems(label: str, base: Path, formats: dict[str, set[str]]) -> list[str]:
    """A built app or sidecar folder writes only archived formats, by its stamp."""
    found = [base / rel for rel in STAMP_PLACES if (base / rel).is_file()]
    if not found:
        return [f"{label}: no {STAMP}, so nothing says which file formats it writes. "
                "Rebuild the sidecar with `desktop/scripts/build-sidecar.sh --force`, which writes it "
                "(without --force, a bundle whose source is unchanged is kept as it is)."]
    if len(found) > 1:
        # One bundle, one stamp: a second could hide the true one (synthetic attack).
        return [f"{label}: two {STAMP} files ({', '.join(str(f) for f in found)})"]
    try:
        digests = json.loads(found[0].read_text(encoding="utf-8"))["digests"]
        if not isinstance(digests, dict) or not all(
                isinstance(k, str) and isinstance(v, str) for k, v in digests.items()):
            raise TypeError("digests is not a mapping of names to digests")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise UnreadableError(f"{found[0]}: {exc}") from exc
    problems = [f"{label}: its stamp does not say what it writes as {kind}"
                for kind in sorted(set(formats) - set(digests))]
    problems += [f"{label}: it writes a {kind} format no fixture archives. {FILE_FIX}"
                 for kind, d in sorted(digests.items()) if d not in formats.get(kind, set())]
    return problems


def uncommitted(root: Path) -> list[str]:
    """Changes to the register or the corpus not yet committed.

    A migration is frozen by the commit that registers it (R14), so a build made while the
    registration is only in the working tree would leave with nothing holding it: a lost
    edit, and the migration is with testers and unregistered. A root that is not a git
    checkout (the self-test's scratch roots) has nothing to commit; one that is must answer.
    """
    if not (root / ".git").exists():
        return []
    try:
        out = subprocess.run(
            ["git", "-C", str(root), "status", "--porcelain", "--untracked-files=all", "--",
             *_FROZEN_BY], capture_output=True, text=True, timeout=60, check=True).stdout
    except (OSError, subprocess.SubprocessError) as exc:
        raise UnreadableError(f"git status: {exc}") from exc
    return [line[3:] for line in out.splitlines() if line.strip()]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("artefacts", nargs="*", type=Path)
    ap.add_argument("--root", type=Path, default=Path(__file__).resolve().parent.parent)
    args = ap.parse_args(argv)

    try:
        register = json.loads((args.root / "tests" / "fixtures" / "released-migrations.json")
                              .read_text(encoding="utf-8"))["migrations"]
        if any("revision" not in e for e in register.values()):
            raise UnreadableError("the register has entries without revision ids: run "
                             "scripts/build-study-corpus.py once")
        archived = archived_heads(args.root)
        formats = archived_formats(args.root)
        pending = uncommitted(args.root)
        if args.artefacts:
            targets = [(str(p), migration_sets(p)) for p in args.artefacts]
        else:
            versions = args.root / SUFFIX
            targets = [("working tree", {SUFFIX: {
                f.name: f.read_bytes() for f in sorted(versions.glob("*.py")) if _keep(f.name)}})]
    except (OSError, ValueError, KeyError, UnreadableError) as exc:
        print(f"migrations frozen: cannot check: {exc}", file=sys.stderr)
        return 2

    problems: list[str] = []
    if pending:
        problems.append(
            f"the freeze is not committed ({', '.join(pending[:3])}"
            f"{' …' if len(pending) > 3 else ''}): commit the register and the corpora, "
            "then build again (R14: a migration is frozen by the commit that registers it).")
    checked = 0
    for label, sets in targets:
        if not sets:
            problems.append(f"{label}: no migrations found in it (expected {SUFFIX}*.py)")
            continue
        for prefix, files in sorted(sets.items()):
            where = f"{label}: {prefix}" if len(sets) > 1 or label != "working tree" else ""
            try:
                problems += check_set(where, files, register, archived)
            except UnreadableError as exc:
                print(f"migrations frozen: cannot check: {exc}", file=sys.stderr)
                return 2
            checked += len(files)
    for path in args.artefacts:
        if path.is_dir():
            try:
                problems += stamp_problems(str(path), path, formats)
            except UnreadableError as exc:
                print(f"migrations frozen: cannot check: {exc}", file=sys.stderr)
                return 2
    if problems:
        print("migrations frozen: REFUSED", file=sys.stderr)
        for p in problems:
            print(f"  {p}", file=sys.stderr)
        return 1
    stamped = sum(p.is_dir() for p in args.artefacts)
    print(f"migrations frozen: {checked} migration files, all registered; head archived"
          + (f"; file formats archived in {stamped} bundle{'s' if stamped != 1 else ''}"
             if stamped else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
