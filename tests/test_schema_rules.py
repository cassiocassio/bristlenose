"""The rules a migration must follow, checked on the files themselves.

``docs/design-schema-evolution.md`` is the rulebook; these are its mechanical rules, so
a person or an AI session that has not read it is stopped by a red test instead:

- R2  a migration a release has shipped never changes (``released-migrations.json``);
- R5  a migration never imports Bristlenose code (app models change; it must not);
- R6  there is one head; a new migration takes a random hex id, never the next number,
      because two branches each adding "030" collide (the 8 Dec 2026 refusal);
- the corpus covers every release tag this checkout has (once a release is tagged,
  ``scripts/build-study-corpus.py`` must archive it before the next commit).
"""

from __future__ import annotations

import ast
import hashlib
import json
import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
VERSIONS = ROOT / "bristlenose" / "server" / "alembic" / "versions"
REGISTER = ROOT / "tests" / "fixtures" / "released-migrations.json"
#: The sequential ids from before 10 Dec 2026. Every migration after them is random hex.
GRANDFATHERED_IDS = {f"{n:03d}" for n in range(1, 30)}
_RANDOM_ID = re.compile(r"^[0-9a-f]{12}$")


def _migrations() -> list[Path]:
    return sorted(p for p in VERSIONS.glob("*.py") if p.name != "__init__.py")


def _blob_id(path: Path) -> str:
    """Git's blob id for a file's bytes, computed without git."""
    data = path.read_bytes()
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()  # noqa: S324


def _module_attr(path: Path, name: str) -> object:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
                isinstance(t, ast.Name) and t.id == name for t in node.targets):
            return ast.literal_eval(node.value)
    raise AssertionError(f"{path.name} has no {name}")


def _register() -> dict[str, dict]:
    return json.loads(REGISTER.read_text(encoding="utf-8"))["migrations"]


def test_a_released_migration_never_changes() -> None:
    changed = []
    for name, entry in _register().items():
        path = VERSIONS / name
        if not path.exists():
            changed.append(f"{name}: deleted, but {entry['first_released']} shipped it")
        elif _blob_id(path) != entry["blob"]:
            changed.append(f"{name}: edited since {entry['latest_release']} shipped it")
    assert not changed, (
        "A migration a release shipped has changed. Studies already upgraded by the old "
        "text will never run the new text. Put the change in a NEW migration "
        "(docs/design-schema-evolution.md R2):\n" + "\n".join(changed))


def test_migrations_never_import_bristlenose() -> None:
    offenders = []
    for path in _migrations():
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            mods = ([a.name for a in node.names] if isinstance(node, ast.Import)
                    else [node.module or ""] if isinstance(node, ast.ImportFrom) else [])
            offenders += [f"{path.name}: imports {m}" for m in mods
                          if m == "bristlenose" or m.startswith("bristlenose.")]
    assert not offenders, (
        "A migration must be a frozen snapshot: Alembic operations and plain SQL, with "
        "any table shape it needs written out inside the file (R5):\n" + "\n".join(offenders))


def test_one_head_and_a_linear_chain() -> None:
    revs = {}
    for path in _migrations():
        rev = _module_attr(path, "revision")
        assert rev not in revs, f"revision {rev!r} is used by {revs.get(rev)} and {path.name}"
        revs[rev] = (path.name, _module_attr(path, "down_revision"))
    parents = [down for _name, down in revs.values()]
    roots = [r for r, (_n, down) in revs.items() if down is None]
    heads = [r for r in revs if r not in parents]
    assert roots == ["001"], roots
    assert len(heads) == 1, f"the chain has {len(heads)} heads: {heads}. Rebase one onto the other"
    branched = {p for p in parents if p is not None and parents.count(p) > 1}
    assert not branched, f"two migrations share a parent: {branched}"


def test_a_new_migration_takes_a_random_id() -> None:
    released = set(_register())
    bad = []
    for path in _migrations():
        rev = _module_attr(path, "revision")
        if path.name in released or rev in GRANDFATHERED_IDS:
            continue
        if not isinstance(rev, str) or not _RANDOM_ID.match(rev):
            bad.append(f"{path.name}: revision {rev!r}")
    assert not bad, (
        "A new migration's revision is 12 random hex digits, not the next number: two "
        "branches that each add 030 collide, and a study one of them upgraded looks "
        "current to the other. Make one with `scripts/new-migration.py` (R6):\n"
        + "\n".join(bad))


def test_every_grandfathered_id_is_released() -> None:
    """The sequential ids are closed: no new migration may slip in as 030."""
    released_ids = {_module_attr(VERSIONS / n, "revision") for n in _register() if (VERSIONS / n).exists()}
    assert released_ids >= GRANDFATHERED_IDS


def _local_tags() -> list[str]:
    try:
        out = subprocess.run(["git", "-C", str(ROOT), "tag", "--list", "v*"],
                             capture_output=True, text=True, timeout=30, check=True).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    return [t for t in out.split() if re.fullmatch(r"v\d+\.\d+\.\d+", t)]


def test_every_release_tag_has_an_archived_study() -> None:
    """After a release is tagged, its study format is archived before anything else.

    CI's checkout has no tags, so this runs where tags exist: the maintainer's machine,
    which runs the full suite before every commit. The fix is one command.
    """
    tags = _local_tags()
    if not tags:
        pytest.skip("no release tags in this checkout (CI's shallow clone)")
    corpus = ROOT / "tests" / "fixtures" / "study-corpus"
    covered = {t for f in corpus.glob("*/fixture.json")
               for t in json.loads(f.read_text(encoding="utf-8"))["tags"]}

    def key(t: str) -> tuple[int, ...]:
        return tuple(int(x) for x in t[1:].split("."))

    missing = [t for t in tags if key(t) >= (0, 9, 4) and t not in covered]
    assert not missing, (
        f"No archived study for {missing}. Run `.venv/bin/python scripts/build-study-corpus.py` "
        "and commit tests/fixtures/study-corpus/ and tests/fixtures/released-migrations.json")


def test_the_register_lists_every_migration_a_tag_shipped() -> None:
    tags = _local_tags()
    if not tags:
        pytest.skip("no release tags in this checkout (CI's shallow clone)")
    newest = max(tags, key=lambda t: tuple(int(x) for x in t[1:].split(".")))
    shipped = {line.split("\t", 1)[1].rsplit("/", 1)[-1] for line in subprocess.run(
        ["git", "-C", str(ROOT), "ls-tree", newest, "bristlenose/server/alembic/versions/"],
        capture_output=True, text=True, check=True).stdout.splitlines()}
    shipped = {n for n in shipped if n.endswith(".py") and n != "__init__.py"}
    assert shipped <= set(_register()), (
        f"{newest} shipped {sorted(shipped - set(_register()))} but the register does not "
        "list them. Run scripts/build-study-corpus.py")
