#!/usr/bin/env python3
"""Build the study-format corpus: one database per released schema, made by that release.

Each fixture under ``tests/fixtures/study-corpus/`` is a study database created by a
released version's **own** code: the tag's ``bristlenose/`` tree is extracted from git
and its ``init_db`` runs on an empty file, so the schema is the one that release wrote
(``docs/design-schema-evolution.md`` R4: an old database is never manufactured from
today's models). Tags whose databases come out identical share one fixture.

The researcher's work in each fixture is synthetic: every column of every table is
filled with deterministic values (``seed``), so the upgrade test can check that every
value present before an upgrade is still there after it. Nothing comes from a real
study. Provenance (the tags each fixture stands for, the runtime that built it, the
schema signature, row counts) is written beside it in ``fixture.json``.

Fixtures are built once and committed; normal CI never rebuilds them, because an old
release's code is run here against today's SQLAlchemy and Alembic and may stop
importing one day. The fixtures are the evidence; this script is how they were made.

Usage:
    .venv/bin/python scripts/build-study-corpus.py            # build missing fixtures
    .venv/bin/python scripts/build-study-corpus.py --tag v0.49.0
    .venv/bin/python scripts/build-study-corpus.py --check    # writes nothing; exit 1 if a
                                                              # tag has no fixture or the
                                                              # register is behind the tags
    .venv/bin/python scripts/build-study-corpus.py --ref HEAD --label "0.50.0 (7400)"
        # before uploading a build that carries no tag: freeze its migrations and archive
        # its study format (R14), then commit both, then build

Stdlib only, apart from running each tag's code under this venv's interpreter.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CORPUS = ROOT / "tests" / "fixtures" / "study-corpus"
#: Rows seeded per table. Three is enough to catch an off-by-one in a data migration and
#: keeps each fixture small.
ROWS = 3
#: First release with a study database (``bristlenose/server/db.py``).
FIRST_DB_TAG = "v0.9.4"
BUILDER_VERSION = 1

_TAG_RE = re.compile(r"^v(\d+)\.(\d+)\.(\d+)$")

_BUILD = r"""
import sys
sys.path.insert(0, sys.argv[1])
import bristlenose.server.db as db
engine = db.get_engine("sqlite:///" + sys.argv[2])
db.init_db(engine)
engine.dispose()
"""


def _git(*args: str) -> str:
    return subprocess.run(["git", "-C", str(ROOT), *args], check=True,
                          capture_output=True, text=True).stdout


def released_tags() -> list[str]:
    """Every version tag that carries a study database, oldest first."""
    tags = [t for t in _git("tag").split() if _TAG_RE.match(t)]
    tags.sort(key=lambda t: tuple(int(x) for x in _TAG_RE.match(t).groups()))  # type: ignore[union-attr]
    first = tuple(int(x) for x in _TAG_RE.match(FIRST_DB_TAG).groups())  # type: ignore[union-attr]
    return [t for t in tags
            if tuple(int(x) for x in _TAG_RE.match(t).groups()) >= first]  # type: ignore[union-attr]


def schema_signature(db: Path) -> str:
    """Hash of the schema as SQLite stores it, plus the Alembic stamp."""
    con = sqlite3.connect(db.absolute().as_uri() + "?mode=ro", uri=True)
    try:
        rows = sorted(con.execute(
            "select type, name, tbl_name, coalesce(sql, '') from sqlite_master "
            "where name not like 'sqlite_%'").fetchall())
        stamp = []
        if any(r[1] == "alembic_version" for r in rows):
            stamp = [r[0] for r in con.execute("select version_num from alembic_version")]
    finally:
        con.close()
    return hashlib.sha256(json.dumps([rows, stamp]).encode()).hexdigest()


def build_schema(tag: str, out: Path) -> None:
    """Run ``tag``'s own init_db on the database at ``out`` (empty, or an old study)."""
    with tempfile.TemporaryDirectory(prefix="bn-corpus-") as tmp:
        tree = Path(tmp) / "tree"
        tree.mkdir()
        archive = subprocess.run(["git", "-C", str(ROOT), "archive", tag, "bristlenose"],
                                 check=True, capture_output=True).stdout
        subprocess.run(["tar", "-x", "-C", str(tree)], input=archive, check=True)
        env = {"PATH": "/usr/bin:/bin", "HOME": tmp, "PYTHONDONTWRITEBYTECODE": "1"}
        r = subprocess.run([sys.executable, "-I", "-c", _BUILD, str(tree), str(out)],
                           capture_output=True, text=True, env=env, cwd=tmp, timeout=300)
        if r.returncode != 0:
            raise RuntimeError(f"{tag}: its init_db failed:\n{r.stderr[-1500:]}")


# --- seeding ---------------------------------------------------------------------------

def _tables(con: sqlite3.Connection) -> list[str]:
    return [r[0] for r in con.execute(
        "select name from sqlite_master where type='table' "
        "and name not like 'sqlite_%' and name != 'alembic_version' order by name")]


def _fk_order(con: sqlite3.Connection, tables: list[str]) -> list[str]:
    deps = {t: {r[2] for r in con.execute(f'pragma foreign_key_list("{t}")') if r[2] != t}
            for t in tables}
    order: list[str] = []
    while deps:
        ready = sorted(t for t, d in deps.items() if not (d - set(order)) or not (d & set(deps)))
        if not ready:
            raise RuntimeError(f"foreign-key cycle among {sorted(deps)}")
        for t in ready:
            order.append(t)
            del deps[t]
    return order


def _value(table: str, col: str, decl: str, i: int, maxlen: int | None):
    d = decl.upper()
    if "BOOL" in d:
        return i % 2
    if "INT" in d:
        return 1000 + 17 * i + len(col)
    if any(k in d for k in ("FLOAT", "REAL", "DOUBLE", "NUMERIC", "DECIMAL")):
        return 0.25 + i
    if "DATETIME" in d or "TIMESTAMP" in d:
        return f"2026-0{1 + i}-1{i} 0{i}:2{i}:3{i}.000000"
    if d == "DATE":
        return f"2026-0{1 + i}-1{i}"
    if "JSON" in d:
        return json.dumps({"seed": f"{table}.{col}.{i}"})
    if "uuid" in col.lower() or col.lower().endswith("_uid"):
        h = hashlib.sha256(f"{table}.{col}.{i}".encode()).hexdigest()
        return f"{h[:8]}-{h[8:12]}-4{h[13:16]}-8{h[17:20]}-{h[20:32]}"
    v = f"{table}.{col}.{i}"
    if maxlen is not None and len(v) > maxlen:
        v = hashlib.sha256(v.encode()).hexdigest()[:maxlen]
    return v


def seed(db: Path) -> dict[str, int]:
    """Fill every column of every table with ROWS deterministic rows."""
    con = sqlite3.connect(db)
    try:
        con.execute("pragma foreign_keys=ON")
        tables = _tables(con)
        for t in _fk_order(con, tables):
            # A table the build filled itself is left as the build wrote it: since
            # migration 031 the study writes its own `study_format` row (id 1) when
            # the database is made, a seeded id 1 collides with it, and seeded
            # version strings would lie to the newer-study refusal that reads it.
            if con.execute(f'select count(*) from "{t}"').fetchone()[0]:
                continue
            cols = list(con.execute(f'pragma table_info("{t}")'))
            fks = {r[3]: (r[2], r[4]) for r in con.execute(f'pragma foreign_key_list("{t}")')}
            for i in range(ROWS):
                names, values = [], []
                for _cid, name, decl, _notnull, _default, pk in cols:
                    m = re.search(r"\((\d+)\)", decl or "")
                    maxlen = int(m.group(1)) if m else None
                    if name in fks:
                        parent, pcol = fks[name]
                        if parent == t:
                            continue  # self-reference: leave null
                        pcol = pcol or "id"
                        prow = con.execute(
                            f'select "{pcol}" from "{parent}" order by rowid limit 1 offset ?',
                            (i % ROWS,)).fetchone()
                        values.append(prow[0] if prow else None)
                    elif pk and "INT" in (decl or "").upper():
                        values.append(i + 1)
                    else:
                        values.append(_value(t, name, decl or "", i, maxlen))
                    names.append(name)
                q = ", ".join(f'"{n}"' for n in names)
                con.execute(f'insert into "{t}" ({q}) values ({", ".join("?" * len(names))})',
                            values)
        con.commit()
        bad = con.execute("pragma foreign_key_check").fetchall()
        if bad:
            raise RuntimeError(f"seeded rows break foreign keys: {bad[:5]}")
        counts = {t: con.execute(f'select count(*) from "{t}"').fetchone()[0] for t in tables}
        con.execute("pragma journal_mode=DELETE")
    finally:
        con.close()
    con = sqlite3.connect(db)
    con.execute("vacuum")
    con.close()
    return counts


# --- the released-migrations register ----------------------------------------------------
#
# The register is append-only (docs/design-schema-evolution.md R2, R14). An entry, once
# written, keeps its blob and its first release forever; a later tag or upload may only
# add entries, and only on top of the register's one head. Until 11 Dec 2026 the register
# was rebuilt from the tags on every run, newest blob winning, so an edited migration that
# reached a tag would have been blessed by the next run and R2's test would have passed.
# 004_curation_section_identity.py is the one migration whose text changed across tags
# (v0.20.0, v0.30.0, v0.37.0), before the register existed; it is recorded at the blob
# v0.37.0 shipped, and the older tags' blobs are history, not a conflict.

REGISTER = ROOT / "tests" / "fixtures" / "released-migrations.json"
_VERSIONS = "bristlenose/server/alembic/versions/"
_ABOUT = ("Every Alembic migration a build has shipped, release tags and uploaded betas alike, "
          "written by scripts/build-study-corpus.py. Append-only: an entry never changes or "
          "goes (docs/design-schema-evolution.md R2, R14); a mistake in a migration is fixed "
          "by a new migration. Do not edit by hand.")
UPLOAD = "upload:"


class RegisterError(Exception):
    """A tag or upload would change or fork the register; nothing was written."""


def load_register() -> dict[str, dict]:
    if not REGISTER.exists():
        return {}
    return json.loads(REGISTER.read_text(encoding="utf-8"))["migrations"]


def save_register(entries: dict[str, dict]) -> None:
    REGISTER.write_text(json.dumps({"_about": _ABOUT, "migrations": dict(sorted(entries.items()))},
                                   indent=1) + "\n", encoding="utf-8")
    module = released_module_path()
    module.parent.mkdir(parents=True, exist_ok=True)
    module.write_text(released_module(entries), encoding="utf-8")


def released_module_path() -> Path:
    """The revisions a release tag has shipped, in the package, for the beta's question
    before an upgrade (plan step 6): the register isn't shipped, so this travels instead.
    Under ``ROOT`` when asked, so a test that moves the root writes nothing in the tree."""
    return ROOT / "bristlenose" / "server" / "released_revisions.py"


_RELEASED_HEADER = '''"""The migrations a release has shipped. Written by ``scripts/build-study-corpus.py``.

Derived from ``tests/fixtures/released-migrations.json``: a revision whose entry names a
release tag (``v…``), not only an uploaded beta. A ``.dmg`` beta or a Debug build asks
before an upgrade that includes any other revision, because no release could then open
the study (docs/design-schema-evolution.md plan step 6). The register is not shipped in
the package, so the fact travels here; ``tests/test_upgrade_consent.py`` fails if the two
disagree. Do not edit by hand.
"""

'''


def released_module(entries: dict[str, dict]) -> str:
    """``released_revisions.py`` as the register says it should read."""
    revs = sorted(e["revision"] for e in entries.values()
                  if str(e.get("first_released", "")).startswith("v")
                  or str(e.get("latest_release", "")).startswith("v"))
    return (_RELEASED_HEADER + "RELEASED = frozenset({\n"
            + "".join(f'    "{r}",\n' for r in revs) + "})\n")


def _files_at(ref: str) -> dict[str, str]:
    """Migration file name -> git blob id, at ``ref``."""
    out = {}
    for line in _git("ls-tree", ref, _VERSIONS).splitlines():
        meta, path = line.split("\t", 1)
        name = path.rsplit("/", 1)[-1]
        if name.endswith(".py") and name != "__init__.py":
            out[name] = meta.split()[2]
    return out


def _revision_ids(source: str) -> tuple[str, str | None]:
    """(revision, down_revision) read from a migration's text, without importing it."""
    import ast  # noqa: PLC0415
    found: dict[str, object] = {}
    for node in ast.parse(source).body:
        targets = (node.targets if isinstance(node, ast.Assign)
                   else [node.target] if isinstance(node, ast.AnnAssign) and node.value else [])
        for tgt in targets:
            if isinstance(tgt, ast.Name) and tgt.id in ("revision", "down_revision"):
                found[tgt.id] = ast.literal_eval(node.value)  # type: ignore[arg-type]
    rev, down = found.get("revision"), found.get("down_revision")
    if not isinstance(rev, str) or not (down is None or isinstance(down, str)):
        raise RegisterError(f"cannot read revision/down_revision: {rev!r}, {down!r}")
    return rev, down


def _blob_revisions(blob: str) -> tuple[str, str | None]:
    return _revision_ids(_git("cat-file", "blob", blob))


def register_head(entries: dict[str, dict]) -> str | None:
    """The one revision no registered migration names as its parent."""
    revs = {e["revision"] for e in entries.values()}
    downs = {e["down_revision"] for e in entries.values()}
    heads = sorted(revs - downs)
    if len(heads) > 1:
        raise RegisterError(f"the register has {len(heads)} heads: {heads}")
    return heads[0] if heads else None


def _tag_key(label: str) -> tuple[int, ...] | None:
    m = _TAG_RE.match(label)
    return tuple(int(x) for x in m.groups()) if m else None


def _add_new(entries: dict[str, dict], new: dict[str, str], origin: str) -> list[str]:
    """Add unregistered files (name -> blob) shipped by ``origin``, in chain order.

    Each must take the register's head as its parent: one published head (R14). Two
    branches that each freeze a migration on the same parent can never both reach
    researchers, so the second one rebases before it ships.
    """
    pending = {name: (blob, *_blob_revisions(blob)) for name, blob in new.items()}
    added = []
    while pending:
        head = register_head(entries)
        nxt = [n for n, (_b, _rev, down) in pending.items() if down == head]
        if len(nxt) != 1:
            raise RegisterError(
                f"{origin} ships {sorted(pending)}, but the register's head is {head!r} and "
                f"{'none' if not nxt else 'more than one'} of them takes it as its parent. "
                "One published head: rebase the branch onto the newest registered migration")
        name = nxt[0]
        blob, rev, down = pending.pop(name)
        entries[name] = {"first_released": origin, "latest_release": origin, "blob": blob,
                         "revision": rev, "down_revision": down}
        added.append(name)
    return added


def merge_tags(entries: dict[str, dict], tags: list[str]) -> list[str]:
    """Fold release tags into the register; return the names added. Raises on a conflict.

    A tag may add migrations and move an entry's ``latest_release`` forward; it may not
    ship a registered migration with a different blob, unless the tag is no newer than
    the entry's ``latest_release`` (history the register already records past).
    """
    added: list[str] = []
    for tag in tags:
        files = _files_at(tag)
        new = {}
        for name, blob in files.items():
            entry = entries.get(name)
            if entry is None:
                new[name] = blob
                continue
            latest = _tag_key(entry["latest_release"])
            if entry["blob"] != blob:
                if latest is not None and _tag_key(tag) <= latest:  # type: ignore[operator]
                    continue
                raise RegisterError(
                    f"{tag} ships {name} with blob {blob[:12]}, but {entry['first_released']} "
                    f"shipped {entry['blob'][:12]}. A shipped migration never changes (R2)")
            if latest is None or _tag_key(tag) > latest:  # type: ignore[operator]
                entry["latest_release"] = tag
        added += _add_new(entries, new, tag)
    return added


def register_upload(entries: dict[str, dict], commit: str) -> list[str]:
    """Freeze every migration at ``commit`` before a build of it leaves the machine (R14)."""
    files = _files_at(commit)
    origin = UPLOAD + commit
    gone = sorted(set(entries) - set(files))
    if gone:
        raise RegisterError(f"{commit[:12]} lacks registered migrations {gone}: a build without "
                            "them cannot upgrade a study that has them")
    changed = sorted(n for n, b in files.items() if n in entries and entries[n]["blob"] != b)
    if changed:
        raise RegisterError(f"{commit[:12]} changes registered migrations {changed}. A shipped "
                            "migration never changes (R2): put the change in a new migration")
    return _add_new(entries, {n: b for n, b in files.items() if n not in entries}, origin)


def backfill_revisions(entries: dict[str, dict]) -> None:
    """Record each entry's revision ids, read from its own registered blob."""
    for entry in entries.values():
        if "revision" not in entry:
            entry["revision"], entry["down_revision"] = _blob_revisions(entry["blob"])


# --- chained fixtures --------------------------------------------------------------------
#
# A study is not only ever opened by the release that made it. Every release from
# 0.14.4 to 0.49.0, opening a study from before Alembic, ran create_all and stamped
# it 001 blind, without the columns the removed _migrate_schema() used to add; some
# then upgraded it partway, some failed and left their tables behind. Those states
# exist on researchers' disks (the maintainer had one, 10 Dec 2026). Each one is
# made here by the real later release, from the seeded pre-Alembic fixture, and
# kept when its result (schema, revision, outcome) is new.

FIRST_OPENER = (0, 14, 4)


def _key(tag: str) -> tuple[int, ...]:
    return tuple(int(x) for x in tag[1:].split("."))


def _open_with(tag: str, db: Path) -> str:
    """Let ``tag`` open the study at ``db``; return "ok" or its error's last line."""
    try:
        build_schema(tag, db)
        return "ok"
    except RuntimeError as exc:
        lines = [ln for ln in str(exc).splitlines() if ln.strip()]
        return lines[-1][:200] if lines else "failed"


def _settle(db: Path) -> None:
    """Fold any write-ahead log into the file, as a closed study would be."""
    con = sqlite3.connect(db)
    try:
        con.execute("PRAGMA journal_mode=DELETE")
    finally:
        con.close()
    for side in ("-wal", "-shm"):
        Path(str(db) + side).unlink(missing_ok=True)


def build_chains(tags: list[str]) -> None:
    existing = _existing()
    seen = {(f["schema_signature"], f.get("alembic_revision"), f.get("opened", {}).get("outcome"))
            for f in existing.values() if f.get("opened")}
    olds = [(n, f) for n, f in existing.items()
            if f.get("alembic_revision") is None and not f.get("opened")]
    openers = [t for t in tags if _key(t) >= FIRST_OPENER]
    for old_name, old_meta in sorted(olds, key=lambda nf: _key(nf[0])):
        for opener in openers:
            with tempfile.TemporaryDirectory(prefix="bn-chain-") as tmp:
                db = Path(tmp) / "bristlenose.db"
                shutil.copy2(CORPUS / old_name / "bristlenose.db", db)
                outcome = _open_with(opener, db)
                _settle(db)
                sig = schema_signature(db)
                con = sqlite3.connect(db.absolute().as_uri() + "?mode=ro", uri=True)
                try:
                    has = con.execute("select 1 from sqlite_master where name='alembic_version'"
                                      ).fetchone()
                    row = con.execute("select version_num from alembic_version").fetchone() \
                        if has else None
                finally:
                    con.close()
                rev = row[0] if row else None
                if (sig, rev, outcome) in seen:
                    continue
                seen.add((sig, rev, outcome))
                name = f"{old_name}+{opener}"
                dest = CORPUS / name
                dest.mkdir()
                shutil.copy2(db, dest / "bristlenose.db")
                meta = {
                    "built_by": f"scripts/build-study-corpus.py v{BUILDER_VERSION}",
                    "how": f"the {old_name} fixture, then opened once by {opener}'s own "
                           "init_db, left exactly as that release left it",
                    "tags": [],
                    "opened": {"made_by": old_name, "opened_by": opener, "outcome": outcome},
                    "source_commit": _git("rev-list", "-n", "1", opener).strip(),
                    "alembic_revision": rev,
                    "schema_signature": sig,
                    "rows": old_meta["rows"],
                }
                (dest / "fixture.json").write_text(json.dumps(meta, indent=1) + "\n",
                                                   encoding="utf-8")
                print(f"{name}: NEW (alembic {rev}, {outcome})", flush=True)


# --- uploads ---------------------------------------------------------------------------
#
# A build that leaves the machine without a tag (TestFlight, a .dmg) is a release to
# the people who run it (R14). Its study format is archived like a tag's: the commit's
# own init_db, seeded; a commit whose database matches an existing fixture is added to
# that fixture's "uploads" instead.

def _upload_name(commit: str) -> str:
    date = _git("show", "-s", "--format=%cd", "--date=format:%Y%m%d", commit).strip()
    return f"upload-{date}-{commit[:10]}"


def archive_upload(commit: str, label: str | None) -> int:
    record = {"commit": commit, **({"label": label} if label else {})}
    existing = _existing()
    for name, meta in existing.items():
        if any(u.get("commit") == commit for u in meta.get("uploads", [])):
            print(f"{commit[:12]}: already archived in {name}")
            return 0
    with tempfile.TemporaryDirectory(prefix="bn-corpus-db-") as tmp:
        db = Path(tmp) / "bristlenose.db"
        try:
            build_schema(commit, db)
        except RuntimeError as exc:
            print(f"{commit[:12]}: its init_db failed, nothing archived:\n{exc}", file=sys.stderr)
            return 1
        sig = schema_signature(db)
        for name, meta in existing.items():
            if meta.get("opened") or meta["schema_signature"] != sig:
                continue
            meta.setdefault("uploads", []).append(record)
            (CORPUS / name / "fixture.json").write_text(json.dumps(meta, indent=1) + "\n",
                                                       encoding="utf-8")
            print(f"{commit[:12]}: same schema as {name}, recorded there")
            return 0
        import alembic  # noqa: PLC0415
        import sqlalchemy  # noqa: PLC0415 — only for the provenance record
        con = sqlite3.connect(db.absolute().as_uri() + "?mode=ro", uri=True)
        try:
            head = con.execute("select version_num from alembic_version").fetchone()[0]
        finally:
            con.close()
        counts = seed(db)
        name = _upload_name(commit)
        dest = CORPUS / name
        dest.mkdir(parents=True)
        shutil.copy2(db, dest / "bristlenose.db")
        meta = {
            "built_by": f"scripts/build-study-corpus.py v{BUILDER_VERSION}",
            "how": "the uploaded commit's own bristlenose/ tree, its init_db on an empty "
                   "file, then synthetic rows in every column (seed)",
            "tags": [],
            "uploads": [record],
            "source_commit": commit,
            "alembic_revision": head,
            "schema_signature": sig,
            "rows": counts,
            "runtime": {"python": sys.version.split()[0], "sqlite": sqlite3.sqlite_version,
                        "sqlalchemy": sqlalchemy.__version__, "alembic": alembic.__version__},
        }
        (dest / "fixture.json").write_text(json.dumps(meta, indent=1) + "\n", encoding="utf-8")
        print(f"{commit[:12]}: NEW fixture {name} (alembic {head})")
    return 0


# --- driver ----------------------------------------------------------------------------

def _existing() -> dict[str, dict]:
    out = {}
    for f in sorted(CORPUS.glob("*/fixture.json")):
        out[f.parent.name] = json.loads(f.read_text(encoding="utf-8"))
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--tag", action="append", help="build only these tags")
    ap.add_argument("--check", action="store_true", help="list tags no fixture covers; exit 1 if any")
    ap.add_argument("--chains", action="store_true",
                    help="also open each pre-Alembic fixture with every later release")
    ap.add_argument("--ref", metavar="COMMIT",
                    help="freeze the migrations at COMMIT and archive its study format, "
                         "before a build of it is uploaded (TestFlight, a .dmg, PyPI)")
    ap.add_argument("--label", help="with --ref: the version and build, e.g. '0.50.0 (7400)'")
    args = ap.parse_args()

    entries = load_register()
    backfill_revisions(entries)
    before = json.dumps(entries, sort_keys=True)
    try:
        added = merge_tags(entries, released_tags())
    except RegisterError as exc:
        print(f"register: {exc}", file=sys.stderr)
        return 1
    existing = _existing()
    covered = {t for f in existing.values() for t in f["tags"]}
    tags = args.tag or released_tags()
    missing = [t for t in tags if t not in covered]
    if args.check:
        stale = json.dumps(entries, sort_keys=True) != before
        for name in added:
            print(f"the register does not list {name}, which a tag shipped")
        if stale and not added:
            print("the register is out of date with the tags")
        for t in missing:
            print(f"no fixture covers {t}")
        return 1 if (missing or stale) else 0
    if args.ref:
        commit = _git("rev-parse", f"{args.ref}^{{commit}}").strip()
        try:
            added += register_upload(entries, commit)
        except RegisterError as exc:
            print(f"register: {exc}", file=sys.stderr)
            return 1
        save_register(entries)
        for name in added:
            print(f"registered {name}")
        # The files a study keeps (sessions.json, study.json, people.yaml) are frozen by
        # the same command, before archive_upload's early returns: an upload with no new
        # migration still leaves with whatever those writers write (R14).
        files = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "build-file-corpus.py"), "--ref", commit,
             *(["--label", args.label] if args.label else [])], check=False)
        if files.returncode != 0:
            print("file formats: not archived; nothing about this build is frozen yet",
                  file=sys.stderr)
            return 1
        return archive_upload(commit, args.label)
    save_register(entries)

    by_sig = {f["schema_signature"]: name for name, f in existing.items() if not f.get("opened")}
    CORPUS.mkdir(parents=True, exist_ok=True)
    import alembic  # noqa: PLC0415
    import sqlalchemy  # noqa: PLC0415 — only for the provenance record
    for tag in missing:
        with tempfile.TemporaryDirectory(prefix="bn-corpus-db-") as tmp:
            db = Path(tmp) / "bristlenose.db"
            try:
                build_schema(tag, db)
            except RuntimeError as exc:
                print(f"SKIP {tag}: {str(exc).splitlines()[-1]}", file=sys.stderr)
                continue
            sig = schema_signature(db)
            if sig in by_sig:
                name = by_sig[sig]
                meta = json.loads((CORPUS / name / "fixture.json").read_text(encoding="utf-8"))
                meta["tags"] = sorted(set(meta["tags"]) | {tag},
                                      key=lambda t: tuple(int(x) for x in t[1:].split(".")))
                (CORPUS / name / "fixture.json").write_text(
                    json.dumps(meta, indent=1) + "\n", encoding="utf-8")
                print(f"{tag}: same schema as {name}")
                continue
            con = sqlite3.connect(db.absolute().as_uri() + "?mode=ro", uri=True)
            has_alembic = con.execute(
                "select 1 from sqlite_master where name='alembic_version'").fetchone()
            head = con.execute("select version_num from alembic_version").fetchone()[0] \
                if has_alembic else None
            con.close()
            counts = seed(db)
            name = tag
            dest = CORPUS / name
            dest.mkdir()
            shutil.copy2(db, dest / "bristlenose.db")
            meta = {
                "built_by": f"scripts/build-study-corpus.py v{BUILDER_VERSION}",
                "how": "the tag's own bristlenose/ tree, its init_db on an empty file, "
                       "then synthetic rows in every column (seed)",
                "tags": [tag],
                "source_commit": _git("rev-list", "-n", "1", tag).strip(),
                "alembic_revision": head,
                "schema_signature": sig,
                "rows": counts,
                "runtime": {"python": sys.version.split()[0], "sqlite": sqlite3.sqlite_version,
                            "sqlalchemy": sqlalchemy.__version__, "alembic": alembic.__version__},
            }
            (dest / "fixture.json").write_text(json.dumps(meta, indent=1) + "\n", encoding="utf-8")
            by_sig[sig] = name
            print(f"{tag}: NEW fixture (alembic {head})")
    if args.chains:
        build_chains(released_tags())
    return 0


if __name__ == "__main__":
    sys.exit(main())
