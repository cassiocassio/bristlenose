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
    .venv/bin/python scripts/build-study-corpus.py --check    # list tags with no fixture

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

REGISTER = ROOT / "tests" / "fixtures" / "released-migrations.json"
_VERSIONS = "bristlenose/server/alembic/versions/"


def write_register(tags: list[str]) -> dict:
    """Record every migration file each release shipped, as git blob ids.

    For each file: the first release that shipped it, and its blob id in the newest
    release that did. ``tests/test_schema_rules.py`` recomputes the blob id of the file
    on disk and fails on any difference: a released migration never changes (R2).
    """
    files: dict[str, dict] = {}
    for tag in tags:
        for line in _git("ls-tree", tag, _VERSIONS).splitlines():
            meta, path = line.split("\t", 1)
            name = path.rsplit("/", 1)[-1]
            if not name.endswith(".py") or name == "__init__.py":
                continue
            blob = meta.split()[2]
            entry = files.setdefault(name, {"first_released": tag})
            entry["latest_release"] = tag
            entry["blob"] = blob
    REGISTER.write_text(json.dumps({
        "_about": "Every Alembic migration a release has shipped, written by "
                  "scripts/build-study-corpus.py from the release tags. A file listed "
                  "here never changes (docs/design-schema-evolution.md R2); a mistake "
                  "in one is fixed by a new migration. Do not edit by hand.",
        "migrations": dict(sorted(files.items())),
    }, indent=1) + "\n", encoding="utf-8")
    return files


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
    args = ap.parse_args()

    write_register(released_tags())
    existing = _existing()
    covered = {t for f in existing.values() for t in f["tags"]}
    tags = args.tag or released_tags()
    missing = [t for t in tags if t not in covered]
    if args.check:
        for t in missing:
            print(f"no fixture covers {t}")
        return 1 if missing else 0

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
