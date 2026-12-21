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


# A release's tag is labelled in the corpus after the tag, by the close-out
# (`scripts/check-release-closeout.sh`, its "corpus labelled" row runs
# `build-study-corpus.py --check` and `build-file-corpus.py --check` on a full clone).
# Never a test: the tag's own release run checks out a commit that cannot contain its own
# label, and three tag-keyed tests here and in test_file_corpus.py failed 0.50.0's run
# that way (20 Dec 2026). What must hold AT the tag (every migration frozen, the head and
# the file formats archived) is checked from the tree by `check-migrations-frozen.py` and
# `build-file-corpus.py --check-ref`, which `build-all.sh` and release.sh's tag step run.

#: Test files that may read git tags, each skipping a tag it cannot see, never failing.
_MAY_READ_TAGS = {
    "test_file_corpus.py",  # session_keys_v037 against v0.33.0 to v0.37.0; a digest twin covers CI
    "test_schema_rules.py",  # this guard's own pattern
}


def test_no_test_gates_on_git_tags() -> None:
    """A tag-push run sees exactly one tag and no history; a test keyed on tags fails there."""
    pattern = re.compile(r'"tag",\s*"(--list|-l)"|\bgit tag\b|"describe",\s*"--tags"')
    readers = {p.name for p in (ROOT / "tests").rglob("test_*.py")
               if pattern.search(p.read_text(encoding="utf-8"))}
    assert readers <= _MAY_READ_TAGS, (
        f"{sorted(readers - _MAY_READ_TAGS)} read git tags. A check that a release is "
        "labelled belongs in the close-out, not the suite the tag's own run executes")


# --- R14: the register only grows, and every build that left is archived ------------------


def test_every_entry_records_the_revision_ids_of_its_own_file() -> None:
    """The register's chain is what check-migrations-frozen.py reads in an artefact."""
    wrong = []
    for name, entry in _register().items():
        path = VERSIONS / name
        if "revision" not in entry or "down_revision" not in entry:
            wrong.append(f"{name}: no revision ids")
        elif path.exists() and _blob_id(path) == entry["blob"] and (
                entry["revision"], entry["down_revision"]) != (
                _module_attr(path, "revision"), _module_attr(path, "down_revision")):
            wrong.append(f"{name}: ids differ from the file's")
    assert not wrong, "\n".join(wrong)


def test_every_uploaded_build_has_an_archived_study() -> None:
    """A beta that reached testers made studies; their format is in the corpus (R14)."""
    corpus = ROOT / "tests" / "fixtures" / "study-corpus"
    archived = {u["commit"] for f in corpus.glob("*/fixture.json")
                for u in json.loads(f.read_text(encoding="utf-8")).get("uploads", [])}
    uploads = {e[k].split(":", 1)[1] for e in _register().values()
               for k in ("first_released", "latest_release") if e[k].startswith("upload:")}
    assert uploads <= archived, (
        f"uploaded builds {sorted(uploads - archived)} have no archived study. "
        "Run `scripts/build-study-corpus.py --ref <commit>` and commit the corpus")


def _register_history() -> list[tuple[str, dict[str, dict]]]:
    try:
        shas = subprocess.run(
            ["git", "-C", str(ROOT), "log", "--format=%H", "--", str(REGISTER.relative_to(ROOT))],
            capture_output=True, text=True, timeout=30, check=True).stdout.split()
    except (OSError, subprocess.SubprocessError):
        return []
    out = []
    for sha in shas:
        text = subprocess.run(["git", "-C", str(ROOT), "show", f"{sha}:{REGISTER.relative_to(ROOT).as_posix()}"],
                              capture_output=True, text=True, timeout=30, check=True).stdout
        out.append((sha[:10], json.loads(text)["migrations"]))
    return out


def test_the_register_only_ever_grows() -> None:
    """Append-only: no committed version of the register lost or changed an entry (R2, R14)."""
    history = _register_history()
    if not history:
        pytest.skip("the register has no git history in this checkout")
    now = _register()
    lost = []
    for sha, old in history:
        for name, entry in old.items():
            cur = now.get(name)
            if cur is None:
                lost.append(f"{name}: in {sha}, gone now")
            elif (cur["blob"], cur["first_released"]) != (entry["blob"], entry["first_released"]):
                lost.append(f"{name}: changed since {sha}")
    assert not lost, ("The register is append-only; a mistake in a migration is fixed by a new "
                      "migration, never by editing its entry:\n" + "\n".join(lost))


def _load_corpus_script():
    import importlib.util  # noqa: PLC0415
    spec = importlib.util.spec_from_file_location(
        "bn_build_study_corpus", ROOT / "scripts" / "build-study-corpus.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _mig(rev: str, down: str | None, extra: str = "") -> str:
    return f'revision = "{rev}"\ndown_revision = {down!r}\n{extra}'


def test_the_register_freezes_appends_and_refuses_in_a_scratch_repo(tmp_path, monkeypatch) -> None:
    """build-study-corpus.py's rules on a real git history: append, fork, edit, removal."""
    corpus = _load_corpus_script()
    monkeypatch.setattr(corpus, "ROOT", tmp_path)
    versions = tmp_path / "bristlenose" / "server" / "alembic" / "versions"
    versions.mkdir(parents=True)

    def git(*args: str) -> str:
        return subprocess.run(["git", "-C", str(tmp_path), "-c", "user.email=t@t", "-c",
                               "user.name=t", *args], capture_output=True, text=True,
                              check=True).stdout.strip()

    def commit(files: dict[str, str], tag: str | None = None) -> str:
        for f in versions.glob("*.py"):
            f.unlink()
        for name, text in files.items():
            (versions / name).write_text(text, encoding="utf-8")
        git("add", "-A")
        git("commit", "-q", "--allow-empty", "-m", "x")
        if tag:
            git("tag", tag)
        return git("rev-parse", "HEAD")

    git("init", "-q")
    a, b = _mig("001", None), _mig("002", "001")
    commit({"001_a.py": a}, "v1.0.0")
    commit({"001_a.py": a, "002_b.py": b}, "v1.1.0")

    entries: dict[str, dict] = {}
    assert corpus.merge_tags(entries, ["v1.0.0", "v1.1.0"]) == ["001_a.py", "002_b.py"]
    assert entries["001_a.py"]["latest_release"] == "v1.1.0"
    assert entries["002_b.py"]["first_released"] == "v1.1.0"

    # An upload whose new migration follows the head is frozen as upload:<commit>.
    c = _mig("abc123abc123", "002")
    sha = commit({"001_a.py": a, "002_b.py": b, "003_c.py": c})
    assert corpus.register_upload(entries, sha) == ["003_c.py"]
    assert entries["003_c.py"]["first_released"] == f"upload:{sha}"

    # A sibling on the same parent is a fork: two published heads.
    fork = commit({"001_a.py": a, "002_b.py": b, "003_c.py": c,
                   "004_d.py": _mig("def456def456", "002")})
    with pytest.raises(corpus.RegisterError, match="One published head"):
        corpus.register_upload(dict(entries), fork)

    # So are two new migrations on the head: two branches each freezing one on the same parent.
    twins = commit({"001_a.py": a, "002_b.py": b, "003_c.py": c,
                    "005_e.py": _mig("aaa111aaa111", "abc123abc123"),
                    "006_f.py": _mig("bbb222bbb222", "abc123abc123")})
    with pytest.raises(corpus.RegisterError, match="more than one of them"):
        corpus.register_upload(dict(entries), twins)

    # Editing a frozen migration is refused, whoever ships it.
    edited = commit({"001_a.py": a, "002_b.py": b, "003_c.py": c + "# changed\n"})
    with pytest.raises(corpus.RegisterError, match="never changes"):
        corpus.register_upload(dict(entries), edited)
    git("tag", "v1.2.0")
    with pytest.raises(corpus.RegisterError, match="never changes"):
        corpus.merge_tags(dict(entries), ["v1.2.0"])

    # So is a build without a migration a study may already have.
    without = commit({"001_a.py": a, "002_b.py": b})
    with pytest.raises(corpus.RegisterError, match="lacks registered migrations"):
        corpus.register_upload(dict(entries), without)

    # A tag no newer than an entry's latest release is history the register is past.
    entries["001_a.py"]["blob"] = "0" * 40
    assert corpus.merge_tags(entries, ["v1.0.0"]) == []


def test_an_upload_then_its_tag_and_main_never_writes_on_check_or_refusal(tmp_path, monkeypatch) -> None:
    """The tag that follows a beta moves latest_release on and keeps first_released; ``--check``
    writes nothing; a refused tag saves nothing."""
    import sys

    corpus = _load_corpus_script()
    monkeypatch.setattr(corpus, "ROOT", tmp_path)
    monkeypatch.setattr(corpus, "REGISTER", tmp_path / "register.json")
    monkeypatch.setattr(corpus, "CORPUS", tmp_path / "corpus")
    (tmp_path / "corpus").mkdir()
    versions = tmp_path / "bristlenose" / "server" / "alembic" / "versions"
    versions.mkdir(parents=True)

    def git(*args: str) -> str:
        return subprocess.run(["git", "-C", str(tmp_path), "-c", "user.email=t@t", "-c",
                               "user.name=t", *args], capture_output=True, text=True,
                              check=True).stdout.strip()

    git("init", "-q")
    (versions / "001_a.py").write_text(_mig("001", None), encoding="utf-8")
    git("add", "-A")
    git("commit", "-q", "-m", "x")
    git("tag", "v1.0.0")
    (versions / "002_b.py").write_text(_mig("abcabcabcabc", "001"), encoding="utf-8")
    git("add", "-A")
    git("commit", "-q", "-m", "beta")
    beta = git("rev-parse", "HEAD")

    entries: dict[str, dict] = {}
    corpus.merge_tags(entries, ["v1.0.0"])
    corpus.register_upload(entries, beta)
    corpus.save_register(entries)
    git("tag", "v1.1.0")  # the release that follows the beta, same migration
    saved = corpus.REGISTER.read_bytes()

    monkeypatch.setattr(sys, "argv", ["build-study-corpus.py", "--check"])
    assert corpus.main() == 1  # stale: v1.1.0 is not in the register yet
    assert corpus.REGISTER.read_bytes() == saved

    entries = corpus.load_register()
    corpus.merge_tags(entries, ["v1.0.0", "v1.1.0"])
    assert entries["002_b.py"]["first_released"] == f"upload:{beta}"
    assert entries["002_b.py"]["latest_release"] == "v1.1.0"

    (versions / "002_b.py").write_text(_mig("abcabcabcabc", "001", "# edited\n"), encoding="utf-8")
    git("commit", "-qam", "edit a frozen migration")
    git("tag", "v1.2.0")
    monkeypatch.setattr(sys, "argv", ["build-study-corpus.py"])
    assert corpus.main() == 1  # refused: v1.2.0 edits a shipped migration
    assert corpus.REGISTER.read_bytes() == saved


def test_the_corpus_seeder_fills_the_schema_this_tree_makes(tmp_path) -> None:
    """``seed`` on a database made by this tree's own init_db, with nothing mocked.

    The freeze (``build-study-corpus.py --ref HEAD``) is the first thing to run it on a
    new schema, mid-release: 0.50.0's crashed there, because migration 031 writes its own
    ``study_format`` row and the seeder inserted a second id 1 (20 Dec 2026). The
    freeze's unit test stubs ``archive_upload``, so this is the one place it runs for real.
    """
    import sqlite3  # noqa: PLC0415

    import bristlenose.server.db as bn_db  # noqa: PLC0415

    corpus = _load_corpus_script()
    path = tmp_path / "bristlenose.db"
    engine = bn_db.get_engine(f"sqlite:///{path}")
    bn_db.init_db(engine)
    engine.dispose()

    def made_by_init(con: sqlite3.Connection) -> dict[str, list]:
        return {t: con.execute(f'select * from "{t}"').fetchall() for t in corpus._tables(con)
                if con.execute(f'select count(*) from "{t}"').fetchone()[0]}

    con = sqlite3.connect(path)
    before = made_by_init(con)
    con.close()

    counts = corpus.seed(path)

    con = sqlite3.connect(path)
    try:
        for table, rows in before.items():
            assert con.execute(f'select * from "{table}"').fetchall() == rows, (
                f"seed changed {table}, which init_db filled")
    finally:
        con.close()
    empty = [t for t, n in counts.items() if t not in before and n != corpus.ROWS]
    assert not empty, f"seed left {empty} without {corpus.ROWS} rows"
