#!/usr/bin/env python3
"""Mark a branch's migrations as drafts, and land them after main's head before it merges.

    .venv/bin/python scripts/land-migrations.py mark [--repo DIR] [--onto main] [--dry-run]
    .venv/bin/python scripts/land-migrations.py land [--repo DIR] [--onto main] [--dry-run]

A migration main doesn't have is a branch's draft (docs/design-branch-studies.md). It
carries ``PROVISIONAL = True`` so a Debug build asks before applying it to a real study.

``mark`` adds that line to every draft that lacks it: a migration a branch wrote before
``scripts/new-migration.py`` marked drafts, or wrote by hand. Run it on the branch once
main is merged in, and commit.

``land`` is the merge step, and acts only on marked drafts. With main merged into the
branch, it gives each draft, in chain order, a new random id and the next number after
main's newest migration, points the first at main's head, and deletes the mark. A second
run finds no mark and says so.

Both refuse, changing nothing, unless the checkout is a branch with ``--onto`` merged in
(git ancestry, not file contents), its migrations folder holds no change git doesn't
have, every file there reads as one migration, main's migrations are byte for byte main's,
and the drafts form one chain. ``land`` also refuses a draft whose id has shipped. Every
result is loaded with Alembic's own loader before anything is written. Other files that
still mention an old id are listed for you to change by hand: a short id like "030" also
matches unrelated text, so they are never rewritten.

``--repo`` points at another checkout (a worktree), so main's copy of this script can
work on a branch that doesn't have it yet. Nothing outside the migrations folder changes.
"""

from __future__ import annotations

import argparse
import ast
import json
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

VERSIONS_REL = "bristlenose/server/alembic/versions"
RELEASED_REL = "tests/fixtures/released-migrations.json"
ORDINAL = re.compile(r"^(\d{3})_(.+\.py)$")
HEX_ID = re.compile(r"^[0-9a-f]{12}$")
WATCHED = ("revision", "down_revision", "branch_labels", "depends_on", "PROVISIONAL")
REFERENCE_LIMIT = 30

# The block scripts/new-migration.py writes; kept in step with it by
# tests/test_land_migrations.py.
PROVISIONAL_BLOCK = """
# A branch's draft: renumber after main's head and delete this line before merging
# (docs/design-branch-studies.md § Landing a branch's migration).
PROVISIONAL = True
"""
_BLOCK_COMMENTS = [x for x in PROVISIONAL_BLOCK.splitlines() if x.startswith("#")]
DOC_LINE = re.compile(r"^(Revision ID|Revises):(\s*)(\S+)\s*$")


class RefusedError(Exception):
    """A reason to change nothing."""


@dataclass(frozen=True)
class Unreadable:
    """A value that isn't a literal, such as ``revision = REV``."""

    source: str


@dataclass
class Migration:
    name: str
    text: str
    values: dict[str, object]
    spans: dict[str, tuple[int, int]]  # name -> (first line, last line), 1-based
    doc: tuple[int, int] | None

    @property
    def revision(self) -> object:
        return self.values.get("revision")

    @property
    def down_revision(self) -> object:
        return self.values.get("down_revision")

    @property
    def provisional(self) -> bool:
        return self.values.get("PROVISIONAL") is True


def _names(target: ast.expr) -> list[str]:
    if isinstance(target, ast.Name):
        return [target.id]
    if isinstance(target, (ast.Tuple, ast.List)):
        return [n for elt in target.elts for n in _names(elt)]
    if isinstance(target, ast.Starred):
        return _names(target.value)
    return []


def parse(name: str, text: str) -> Migration:
    """One migration file, read strictly: anything unusual is a refusal, not a guess."""
    if re.search(r"\r(?!\n)", text):
        raise RefusedError(f"{name} has a bare carriage return; fix its line endings")
    try:
        tree = ast.parse(text)
    except SyntaxError as exc:
        raise RefusedError(f"{name} doesn't parse ({exc.msg}, line {exc.lineno})") from None
    values: dict[str, object] = {}
    spans: dict[str, tuple[int, int]] = {}
    for node in tree.body:
        if isinstance(node, ast.Assign):
            groups = [_names(t) for t in node.targets]
            value = node.value
        elif isinstance(node, ast.AnnAssign):
            groups = [_names(node.target)]
            value = node.value
        elif isinstance(node, (ast.AugAssign, ast.Delete)):
            touched = _names(node.target) if isinstance(node, ast.AugAssign) else [
                n for t in node.targets for n in _names(t)]
            if set(touched) & set(WATCHED):
                raise RefusedError(f"{name} changes {sorted(set(touched) & set(WATCHED))} "
                                   "after setting it; land it by hand")
            continue
        else:
            continue
        for names in groups:
            hit = set(names) & set(WATCHED)
            if not hit:
                continue
            if len(names) != 1 or value is None:
                raise RefusedError(f"{name} sets {sorted(hit)} in one statement with other "
                                   "names; write each on its own line")
            key = names[0]
            if key in values:
                raise RefusedError(f"{name} sets {key} twice; Python keeps the last, so "
                                   "keep one")
            try:
                values[key] = ast.literal_eval(value)
            except ValueError:
                values[key] = Unreadable(ast.unparse(value))
            spans[key] = (node.lineno, node.end_lineno or node.lineno)
    if "revision" not in values:
        raise RefusedError(f"{name} sets no revision at module level, so this tool can't "
                           "read it (Alembic would still load it); fix it by hand")
    first = tree.body[0] if tree.body else None
    doc = None
    if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) \
            and isinstance(first.value.value, str):
        doc = (first.lineno, first.end_lineno or first.lineno)
    return Migration(name, text, values, spans, doc)


def _decode(name: str, data: bytes) -> str:
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        raise RefusedError(f"{name} isn't UTF-8; save it as UTF-8 first") from None


def _git(repo: Path, *args: str) -> str:
    out = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True,
                         timeout=60, check=False)
    if out.returncode != 0:
        raise RefusedError(f"git {' '.join(args)}: {out.stderr.strip() or 'failed'}")
    return out.stdout


def _git_yes(repo: Path, *args: str) -> bool:
    """A git question whose exit code is the answer: 0 yes, 1 no, anything else fails."""
    out = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True,
                         timeout=60, check=False)
    if out.returncode not in (0, 1):
        raise RefusedError(f"git {' '.join(args)}: {out.stderr.strip() or 'failed'}")
    return out.returncode == 0


def _bytes_at(repo: Path, ref: str, path: str) -> bytes | None:
    out = subprocess.run(["git", "-C", str(repo), "cat-file", "blob", f"{ref}:{path}"],
                         capture_output=True, timeout=60, check=False)
    return out.stdout if out.returncode == 0 else None


def _is_migration_file(name: str) -> bool:
    """Alembic's own rule: a ``.py`` file, not ``__init__``, not hidden (an editor's lock
    file ``.#030_x.py`` is never loaded, so it is never a draft)."""
    return name.endswith(".py") and name != "__init__.py" and not name.startswith(".")


def _unique(migrations: list[Migration], where: str) -> dict[str, Migration]:
    by_rev: dict[str, Migration] = {}
    for m in migrations:
        if not isinstance(m.revision, str) or not m.revision:
            raise RefusedError(f"{where}{m.name}: its revision isn't a plain string")
        if m.revision in by_rev:
            raise RefusedError(f"{where}{by_rev[m.revision].name} and {m.name} both claim "
                               f"revision {m.revision!r}; give the branch's one a new id by "
                               "hand first")
        by_rev[m.revision] = m
    return by_rev


def main_migrations(repo: Path, onto: str) -> dict[str, Migration]:
    listing = _git(repo, "ls-tree", "--name-only", f"{onto}:{VERSIONS_REL}").split("\n")
    found = []
    for name in filter(_is_migration_file, listing):
        data = _bytes_at(repo, onto, f"{VERSIONS_REL}/{name}")
        if data is None:
            raise RefusedError(f"can't read {name} at {onto}")
        found.append(parse(f"{onto}:{name}", _decode(name, data)))
        found[-1].name = name
    if not found:
        raise RefusedError(f"{onto} has no migrations at {VERSIONS_REL}")
    return _unique(found, f"{onto}: ")


def tree_migrations(versions: Path) -> list[Migration]:
    found = []
    for path in sorted(versions.iterdir()):
        if path.is_symlink():
            raise RefusedError(f"{path.name} is a link; the migrations folder holds files")
        if not path.is_file() or not _is_migration_file(path.name):
            continue
        found.append(parse(path.name, _decode(path.name, path.read_bytes())))
    return found


def head_of(by_rev: dict[str, Migration], label: str) -> str:
    downs = {m.down_revision for m in by_rev.values()}
    heads = [r for r in by_rev if r not in downs]
    if len(heads) != 1:
        raise RefusedError(f"{label} has {len(heads)} heads ({sorted(heads)})")
    return heads[0]


def draft_chain(drafts: dict[str, Migration], known: set[str]) -> list[Migration]:
    """The drafts in upgrade order, refusing anything but one straight chain."""
    for m in drafts.values():
        if m.values.get("branch_labels") is not None or m.values.get("depends_on") is not None:
            raise RefusedError(f"{m.name} sets branch_labels or depends_on; land it by hand")
        if not isinstance(m.down_revision, str):
            raise RefusedError(f"{m.name}: down_revision is {m.down_revision!r}, not one "
                               "parent")
        if m.down_revision not in drafts and m.down_revision not in known:
            raise RefusedError(f"{m.name} revises {m.down_revision!r}, which neither main "
                               "nor the branch has")
        if "PROVISIONAL" in m.values and m.values["PROVISIONAL"] is not True:
            raise RefusedError(f"{m.name} sets PROVISIONAL to {m.values['PROVISIONAL']!r}; "
                               "a draft's mark is True")
    roots = [m for m in drafts.values() if m.down_revision not in drafts]
    if len(roots) != 1:
        raise RefusedError("the branch's migrations don't form one chain: "
                           f"{len(roots)} start from main ({sorted(m.name for m in roots)})")
    children: dict[str, list[Migration]] = {}
    for m in drafts.values():
        children.setdefault(str(m.down_revision), []).append(m)
    order = [roots[0]]
    while True:
        nxt = children.get(str(order[-1].revision), [])
        if len(nxt) > 1:
            raise RefusedError(f"{order[-1].name} has {len(nxt)} children "
                               f"({sorted(m.name for m in nxt)}); the drafts fork")
        if not nxt:
            break
        order.append(nxt[0])
    if len(order) != len(drafts):
        raise RefusedError("the branch's migrations don't form one chain")
    return order


def _lines(text: str) -> list[str]:
    """Lines with their endings, split only where Python splits them (\n and \r\n)."""
    return [x for x in re.split(r"(?<=\n)", text) if x]


def _ending(text: str) -> str:
    return "\r\n" if "\r\n" in text else "\n"


def mark_text(m: Migration) -> str:
    lines = _lines(m.text)
    nl = _ending(m.text)
    after = max(end for key, (_, end) in m.spans.items() if key != "PROVISIONAL")
    if not lines[after - 1].endswith("\n"):
        lines[after - 1] += nl
    block = PROVISIONAL_BLOCK.replace("\n", nl)
    return "".join(lines[:after]) + block + "".join(lines[after:])


def unmark_text(m: Migration) -> str:
    first, last = m.spans["PROVISIONAL"]
    lines = _lines(m.text)
    start = first - 1
    above = [x.rstrip("\r\n") for x in lines[max(0, start - len(_BLOCK_COMMENTS)):start]]
    if above == _BLOCK_COMMENTS:
        start -= len(_BLOCK_COMMENTS)
        if start > 0 and not lines[start - 1].strip():
            start -= 1
    return "".join(lines[:start] + lines[last:])


def retarget_text(m: Migration, new: dict[str, str]) -> str:
    """New ids on exactly the assignment lines and the docstring's two header lines."""
    lines = _lines(m.text)
    old = {"revision": str(m.revision), "down_revision": str(m.down_revision)}
    for key in ("revision", "down_revision"):
        first, last = m.spans[key]
        chunk = "".join(lines[first - 1:last])
        quoted = re.compile(r"(['\"])" + re.escape(old[key]) + r"\1")
        if len(quoted.findall(chunk)) != 1:
            raise RefusedError(f"{m.name}: couldn't find {key}'s value on its own line; "
                               "land it by hand")
        value = new[key]
        chunk = quoted.sub(lambda g, v=value: g.group(1) + v + g.group(1), chunk)
        replaced = _lines(chunk)
        if len(replaced) != last - first + 1:
            raise RefusedError(f"{m.name}: rewriting {key} changed its line count")
        lines[first - 1:last] = replaced
    if m.doc:
        for i in range(m.doc[0] - 1, m.doc[1]):
            body = lines[i].rstrip("\r\n")
            d = DOC_LINE.match(body)
            key = "revision" if d and d.group(1) == "Revision ID" else "down_revision"
            if d and d.group(3) == old[key]:
                lines[i] = f"{d.group(1)}:{d.group(2)}{new[key]}" + lines[i][len(body):]
    return "".join(lines)


def _changed_lines_only(before: str, after: str, allowed: set[int]) -> bool:
    """Whether ``after`` differs from ``before`` only on the given 1-based lines."""
    a, b = _lines(before), _lines(after)
    return len(a) == len(b) and all(x == y for i, (x, y) in enumerate(zip(a, b, strict=True), 1)
                                    if i not in allowed)


def _released_revisions(repo: Path, onto: str) -> set[str]:
    data = _bytes_at(repo, onto, RELEASED_REL)
    if data is None:
        raise RefusedError(f"{onto} has no {RELEASED_REL}, so this can't tell which ids "
                           "shipped")
    found: set[str] = set()
    local = repo / RELEASED_REL
    for blob in (data, local.read_bytes() if local.exists() else b"{}"):
        entries = json.loads(blob.decode("utf-8")).get("migrations", {})
        found |= {e.get("revision") for e in entries.values() if isinstance(e, dict)}
    return found


def _references(repo: Path, old_ids: list[str], skip: set[str]) -> list[str]:
    hits: list[str] = []
    for rev in old_ids:
        pattern = rev if HEX_ID.match(rev) else f"[\"']{re.escape(rev)}[\"']"
        out = subprocess.run(["git", "-C", str(repo), "grep", "--untracked", "-n", "-I",
                              "-E", pattern, "--", ".",
                              *(f":!{VERSIONS_REL}/{name}" for name in sorted(skip))],
                             capture_output=True, timeout=60, check=False)
        if out.returncode not in (0, 1) or out.stderr.strip():
            raise RefusedError("couldn't search the checkout for other mentions of "
                               f"{rev!r}: {out.stderr.decode('utf-8', 'replace').strip()}")
        hits += out.stdout.decode("utf-8", "replace").splitlines()
    shown = [f"  {line}" for line in hits[:REFERENCE_LIMIT]]
    if len(hits) > REFERENCE_LIMIT:
        shown.append(f"  …and {len(hits) - REFERENCE_LIMIT} more")
    return shown


def verify_with_alembic(versions: Path, writes: dict[str, str], removes: list[str],
                        heads: set[str], provisional: set[str]) -> None:
    """Load the result the way the app does, and check it is what the plan says."""
    try:
        from alembic.script import ScriptDirectory
    except ImportError:
        raise RefusedError("needs alembic: run it with the project's .venv/bin/python") \
            from None
    with tempfile.TemporaryDirectory(prefix="land-migrations-") as tmp:
        target = Path(tmp) / "versions"
        target.mkdir()
        for path in versions.iterdir():
            if path.is_file() and _is_migration_file(path.name) and path.name not in removes:
                shutil.copyfile(path, target / path.name)
        for name, text in writes.items():
            (target / name).write_bytes(text.encode("utf-8"))
        expected = sum(1 for p in target.iterdir() if _is_migration_file(p.name))
        try:
            script = ScriptDirectory(tmp)
            revisions = list(script.walk_revisions())
            found_heads = set(script.get_heads())
        except Exception as exc:  # noqa: BLE001 - any loader failure is a refusal
            raise RefusedError(f"Alembic couldn't load the result: {exc}") from None
        if len(revisions) != expected:
            raise RefusedError(f"Alembic loaded {len(revisions)} migrations, the folder "
                               f"holds {expected}")
        if found_heads != heads:
            raise RefusedError(f"Alembic sees heads {sorted(found_heads)}, not "
                               f"{sorted(heads)}")
        marked = {r.revision for r in revisions
                  if getattr(r.module, "PROVISIONAL", False) is True}
        if marked != provisional:
            raise RefusedError(f"Alembic reads drafts {sorted(marked)}, not "
                               f"{sorted(provisional)}")


@dataclass
class Plan:
    writes: dict[str, str]
    removes: list[str]
    report: list[str]


def _check_clean(repo: Path) -> None:
    status = _git(repo, "status", "--porcelain", "--untracked-files=all", "--ignored",
                  "--", VERSIONS_REL)
    dirty = [line for line in status.splitlines()
             if line.strip() and "__pycache__/" not in line and not line.endswith(".pyc")]
    if dirty:
        raise RefusedError("the migrations folder has changes git doesn't have; commit or "
                           "remove them first, so the result is one diff you can read and "
                           "revert:\n" + "\n".join(dirty))


def plan(repo: Path, onto: str, action: str) -> Plan:
    versions = repo / VERSIONS_REL
    if not versions.is_dir() or versions.is_symlink():
        raise RefusedError(f"no {VERSIONS_REL} folder in {repo}")
    branch = _git(repo, "rev-parse", "--abbrev-ref", "HEAD").strip()
    _git(repo, "rev-parse", "--verify", "--quiet", f"{onto}^{{commit}}")
    if branch in (onto, onto.split("/")[-1], "main") \
            or _git_yes(repo, "merge-base", "--is-ancestor", "HEAD", onto):
        raise RefusedError(f"this checkout ({branch}) is already part of {onto}; run it on "
                           "the branch being landed")
    if not _git_yes(repo, "merge-base", "--is-ancestor", onto, "HEAD"):
        raise RefusedError(f"{onto} isn't merged in: merge it into the branch and commit "
                           "first")
    _check_clean(repo)
    main = main_migrations(repo, onto)
    main_head = head_of(main, onto)
    tree = tree_migrations(versions)
    by_rev = _unique(tree, "")
    on_disk = {p.name for p in versions.iterdir()}

    missing = [m.name for r, m in main.items() if r not in by_rev]
    if missing:
        raise RefusedError(f"{onto} isn't merged in: this checkout lacks "
                           f"{', '.join(missing)}")
    for rev, m in main.items():
        mine = by_rev[rev]
        if mine.name != m.name or mine.text != m.text:
            raise RefusedError(f"{mine.name} differs from {onto}'s {m.name}; the branch may "
                               "not change main's migrations")
    drafts = {r: m for r, m in by_rev.items() if r not in main}
    if not drafts:
        return Plan({}, [], ["no draft migrations: the branch adds none"])
    order = draft_chain(drafts, set(main))
    # Before landing, a branch that started from an older main has two heads after the
    # merge, main's and its own; mark leaves that as it is.
    downs = {m.down_revision for m in by_rev.values()}
    heads_now = {r for r in by_rev if r not in downs}

    if action == "mark":
        todo = [m for m in order if not m.provisional]
        writes = {m.name: mark_text(m) for m in todo}
        verify_with_alembic(versions, writes, [], heads_now, set(drafts))
        report = [f"marked {m.name}" for m in todo] or ["every draft is already marked"]
        return Plan(writes, [], report)

    shipped = sorted(set(drafts) & _released_revisions(repo, onto))
    if shipped:
        raise RefusedError(f"{shipped} shipped in a build; a shipped migration never gets "
                           "a new id")
    unmarked = [m.name for m in order if not m.provisional]
    if len(unmarked) == len(order):
        raise RefusedError("no draft carries the mark: if this branch's migrations are "
                           "landed already, there is nothing to do; otherwise run `mark`, "
                           "commit, and run `land` again")
    if unmarked:
        raise RefusedError(f"{', '.join(unmarked)} carry no mark; run `mark`, commit, and "
                           "run `land` again")

    max_main = max((int(o.group(1)) for n in (m.name for m in main.values())
                    if (o := ORDINAL.match(n))), default=0)
    taken = set(by_rev)
    writes: dict[str, str] = {}
    removes: list[str] = []
    report = []
    parent = main_head
    old_names = {m.name for m in order}
    for i, m in enumerate(order, 1):
        rev = secrets.token_hex(6)
        while rev in taken:
            rev = secrets.token_hex(6)
        taken.add(rev)
        o = ORDINAL.match(m.name)
        new_name = f"{max_main + i:03d}_{o.group(2) if o else m.name}"
        if new_name in on_disk and new_name != m.name:
            raise RefusedError(f"{new_name} already exists; rename {m.name} by hand")
        retargeted = retarget_text(m, {"revision": rev, "down_revision": parent})
        allowed = {n for key in ("revision", "down_revision")
                   for n in range(m.spans[key][0], m.spans[key][1] + 1)}
        if m.doc:
            allowed |= set(range(m.doc[0], m.doc[1] + 1))
        if not _changed_lines_only(m.text, retargeted, allowed):
            raise RefusedError(f"{m.name}: the rewrite reached beyond its revision lines")
        unmarked_text = unmark_text(Migration(m.name, retargeted, m.values, m.spans, m.doc))
        landed = parse(new_name, unmarked_text)
        if (landed.revision, landed.down_revision, landed.provisional) != (rev, parent, False):
            raise RefusedError(f"{m.name}: the landed file doesn't read back as planned")
        writes[new_name] = unmarked_text
        if new_name != m.name:
            removes.append(m.name)
        report.append(f"{m.name} ({m.revision}, after {m.down_revision}) -> "
                      f"{new_name} ({rev}, after {parent})")
        parent = rev

    landed_graph = dict(main)
    for name, text in writes.items():
        mig = parse(name, text)
        landed_graph[str(mig.revision)] = mig
    if head_of(landed_graph, "the landed chain") != parent:
        raise RefusedError("the landed chain doesn't end at the last draft")
    verify_with_alembic(versions, writes, removes, {parent}, set())

    old_ids = [str(m.revision) for m in order]
    refs = _references(repo, old_ids, old_names)
    inside = []
    for name, text in writes.items():
        for n, line in enumerate(_lines(text), 1):
            if any(re.search(r"(?<![0-9A-Za-z])" + re.escape(r) + r"(?![0-9A-Za-z])", line)
                   for r in old_ids):
                inside.append(f"  {VERSIONS_REL}/{name}:{n}:{line.rstrip()}")
    if refs or inside:
        report += ["these lines still name an old id; change them by hand if they mean it:",
                   *refs, *inside]
    report += ["the branch's clones are now at revisions nothing knows: delete them and run "
               "scripts/branch-studies.sh make again (docs/design-branch-studies.md)"]
    return Plan(writes, removes, report)


def apply(repo: Path, p: Plan) -> None:
    """Stage every file first, then swap them in, then remove the old names."""
    versions = repo / VERSIONS_REL
    staged: list[tuple[Path, Path]] = []
    done: list[str] = []
    try:
        for name, text in p.writes.items():
            tmp = versions / f".{name}.landing"
            tmp.write_bytes(text.encode("utf-8"))
            staged.append((tmp, versions / name))
        for tmp, final in staged:
            tmp.replace(final)
            done.append(f"wrote {final.name}")
        for name in p.removes:
            (versions / name).unlink()
            done.append(f"removed {name}")
    except OSError as exc:
        for tmp, _ in staged:
            tmp.unlink(missing_ok=True)
        raise OSError(f"{exc}; done before it failed: {', '.join(done) or 'nothing'}") \
            from exc


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("action", choices=["mark", "land"])
    ap.add_argument("--repo", type=Path, default=Path(__file__).resolve().parent.parent)
    ap.add_argument("--onto", default="main")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)
    repo = args.repo.resolve()
    try:
        p = plan(repo, args.onto, args.action)
    except RefusedError as exc:
        print(f"refused, nothing changed: {exc}", file=sys.stderr)
        return 1
    if args.dry_run:
        print("\n".join(p.report))
        if p.writes:
            print("(dry run: nothing written)")
        return 0
    try:
        apply(repo, p)
    except OSError as exc:
        print(f"failed partway: {exc}\nput the folder back with: git -C {repo} restore "
              f"--source=HEAD --staged --worktree -- {VERSIONS_REL} && git -C {repo} clean "
              f"-n -- {VERSIONS_REL}", file=sys.stderr)
        return 2
    print("\n".join(p.report))
    return 0


if __name__ == "__main__":
    sys.exit(main())
