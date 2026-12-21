"""Shared helpers for the study-format corpus tests (``docs/design-schema-evolution.md``).

Everything here reads databases with the stdlib ``sqlite3`` module and never through
Bristlenose's own code, so a bug in the code under test cannot also hide itself in the
measurement.
"""

from __future__ import annotations

import json
import re
import shutil
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CORPUS = ROOT / "tests" / "fixtures" / "study-corpus"
DECLARED_SCHEMA = CORPUS / "declared-schema-differences.json"
DECLARED_VALUES = CORPUS / "declared-value-changes.json"


def fixtures() -> list[Path]:
    """Every archived study database, oldest release first.

    A chained fixture (``v0.12.0+v0.20.0``: made by one release, then opened by a later
    one) sorts after the fixture it started from. Only a folder with both files counts,
    so a fixture half-written by the builder is not picked up.
    """
    def part_key(part: str) -> tuple[object, ...]:
        # "v0.49.0" sorts by version; "upload-20261212-0a1b2c3d4e" (an uploaded build
        # with no tag, R14) after every tag, by its commit date.
        if part.startswith("upload-"):
            _, date, sha = part.split("-", 2)
            return (1, int(date), sha)
        return (0, *(int(x) for x in part[1:].split(".")))

    def key(p: Path) -> tuple[tuple[object, ...], ...]:
        return tuple(part_key(part) for part in p.name.split("+"))
    return sorted((p for p in CORPUS.iterdir()
                   if (p / "bristlenose.db").is_file() and (p / "fixture.json").is_file()),
                  key=key)


def newest_old_study() -> Path:
    """The newest archived study that this build must upgrade and that names no writer.

    Chosen by what the consent and newer-study tests need, never by directory order: an
    uploaded build's fixture (R14) sorts after every tag and is made at head, and one
    made since migration 031 carries a ``study_format`` record, which changes the
    refusal wording and can exempt the upgrade question (both found when 0.50.0 froze
    its migrations, 20 Dec 2026).
    """
    head = head_revision()

    def names_a_writer(fixture: Path) -> bool:
        con = sqlite3.connect(f"file:{fixture / 'bristlenose.db'}?mode=ro", uri=True)
        try:
            return con.execute("select 1 from sqlite_master where type='table' "
                               "and name='study_format'").fetchone() is not None
        finally:
            con.close()

    old = [p for p in fixtures()
           if fixture_meta(p).get("alembic_revision") != head and not names_a_writer(p)]
    assert old, "no archived study older than head without a writer record"
    return old[-1]


def fixture_meta(fixture: Path) -> dict:
    return json.loads((fixture / "fixture.json").read_text(encoding="utf-8"))


def head_revision() -> str:
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    cfg = Config()
    cfg.set_main_option("script_location", str(ROOT / "bristlenose" / "server" / "alembic"))
    heads = ScriptDirectory.from_config(cfg).get_heads()
    assert len(heads) == 1, f"the migration chain has {len(heads)} heads: {heads}"
    return heads[0]


def _ro(db: Path) -> sqlite3.Connection:
    return sqlite3.connect(db.absolute().as_uri() + "?mode=ro", uri=True)


def user_tables(con: sqlite3.Connection) -> list[str]:
    return [r[0] for r in con.execute(
        "select name from sqlite_master where type='table' and name not like 'sqlite_%' "
        "and name != 'alembic_version' order by name")]


def revision(db: Path) -> str | None:
    con = _ro(db)
    try:
        if not con.execute("select 1 from sqlite_master where name='alembic_version'").fetchone():
            return None
        row = con.execute("select version_num from alembic_version").fetchone()
        return row[0] if row else None
    finally:
        con.close()


def dump(db: Path) -> dict[str, dict[str, dict[str, object]]]:
    """Every value in every user table: ``{table: {row key: {column: value}}}``.

    A row's key is its declared primary key (or its rowid where it has none), so a value
    is compared with the same row's value after the upgrade, not with whatever row now
    sits in its position.
    """
    con = _ro(db)
    try:
        out: dict[str, dict[str, dict[str, object]]] = {}
        for t in user_tables(con):
            info = list(con.execute(f'pragma table_info("{t}")'))
            cols = [r[1] for r in info]
            pk = [r[1] for r in sorted(info, key=lambda r: r[5]) if r[5]]
            sel = ", ".join(f'"{c}"' for c in cols)
            rows: dict[str, dict[str, object]] = {}
            if pk:
                for row in con.execute(f'select {sel} from "{t}"'):
                    rec = dict(zip(cols, row, strict=True))
                    rows[json.dumps([rec[c] for c in pk])] = rec
            else:
                for row in con.execute(f'select rowid, {sel} from "{t}"'):
                    rows[json.dumps(["rowid", row[0]])] = dict(zip(cols, row[1:], strict=True))
            out[t] = rows
        return out
    finally:
        con.close()


def _affinity(decl: str) -> str:
    """SQLite's own type-affinity rules (https://www.sqlite.org/datatype3.html §3.1).

    Two declarations with one affinity store and compare values identically, so
    ``FLOAT`` and ``DOUBLE``, or ``VARCHAR(36)`` and ``VARCHAR(40)``, are the same column
    to SQLite. Nullability, defaults, keys and indexes are NOT normalised away.
    """
    d = decl.upper()
    if "INT" in d:
        return "INTEGER"
    if any(k in d for k in ("CHAR", "CLOB", "TEXT")):
        return "TEXT"
    if not d or "BLOB" in d:
        return "BLOB"
    if any(k in d for k in ("REAL", "FLOA", "DOUB")):
        return "REAL"
    return "NUMERIC"


def _default(v: object) -> object:
    if isinstance(v, str):
        v = v.strip()
        while len(v) > 1 and v[0] == "(" and v[-1] == ")":
            v = v[1:-1].strip()
        if len(v) > 1 and v[0] == v[-1] and v[0] in "'\"":
            v = "'" + v[1:-1] + "'"
    return v


def schema(db: Path) -> dict[str, str]:
    """The schema as a flat set of comparable facts, ``{fact key: detail}``.

    Keys name one column, index, foreign key or CHECK clause, so a difference reads as
    one line and can be declared in ``declared-schema-differences.json`` on its own.
    """
    con = _ro(db)
    try:
        facts: dict[str, str] = {}
        for t in user_tables(con):
            facts[f"{t}|table"] = "present"
            for _cid, name, decl, notnull, default, pk in con.execute(f'pragma table_info("{t}")'):
                facts[f"{t}|column|{name}"] = json.dumps(
                    {"type": _affinity(decl or ""), "notnull": bool(notnull),
                     "default": _default(default), "pk": pk})
            for _seq, iname, unique, origin, partial in con.execute(f'pragma index_list("{t}")'):
                if origin == "pk":
                    continue
                cols = [r[2] for r in con.execute(f'pragma index_info("{iname}")')]
                kind = "unique" if unique else "index"
                facts[f"{t}|{kind}|{','.join(map(str, cols))}"] = json.dumps(
                    {"partial": bool(partial)})
            fk_groups: dict[int, list] = {}
            for r in con.execute(f'pragma foreign_key_list("{t}")'):
                fk_groups.setdefault(r[0], []).append(r)
            for rows in fk_groups.values():
                src = ",".join(r[3] for r in rows)
                facts[f"{t}|fk|{src}"] = json.dumps(
                    {"to": rows[0][2], "cols": [r[4] for r in rows],
                     "on_update": rows[0][5], "on_delete": rows[0][6]})
            sql = con.execute("select sql from sqlite_master where name=?", (t,)).fetchone()[0]
            for clause in re.findall(r"CHECK\s*\((.+?)\)\s*(?:,|\)\s*$)", sql or "", re.S):
                facts[f"{t}|check|{' '.join(clause.split())}"] = "present"
        return facts
    finally:
        con.close()


def schema_differences(got: dict[str, str], fresh: dict[str, str]) -> dict[str, str]:
    """Facts that differ between an upgraded schema and a fresh one."""
    out = {}
    for k in sorted(set(got) | set(fresh)):
        if k not in got:
            out[k] = f"missing (fresh: {fresh[k]})"
        elif k not in fresh:
            out[k] = f"extra (upgraded: {got[k]})"
        elif got[k] != fresh[k]:
            out[k] = f"upgraded {got[k]} / fresh {fresh[k]}"
    return out


def integrity(db: Path) -> tuple[str, list]:
    con = _ro(db)
    try:
        return (con.execute("pragma integrity_check").fetchone()[0],
                con.execute("pragma foreign_key_check").fetchall())
    finally:
        con.close()


def place(fixture: Path, project: Path) -> Path:
    """Lay a fixture out as a study folder; return the database path it opens."""
    from bristlenose.output_paths import project_output_dir

    db = project_output_dir(project) / ".bristlenose" / "bristlenose.db"
    db.parent.mkdir(parents=True)
    shutil.copyfile(fixture / "bristlenose.db", db)
    return db


def open_like_serve(project: Path) -> None:
    """Open a study the way ``bristlenose serve`` does at start (``app.py``)."""
    from bristlenose.output_paths import project_output_dir
    from bristlenose.server.db import db_url_for_project, get_engine, init_db

    engine = get_engine(db_url_for_project(project),
                        study_output_dir=project_output_dir(project))
    try:
        init_db(engine)
    finally:
        engine.dispose()


def fresh_schema(tmp: Path) -> dict[str, str]:
    """The schema a brand-new study gets from this build."""
    project = tmp / "fresh-study"
    project.mkdir()
    open_like_serve(project)
    from bristlenose.output_paths import project_output_dir

    return schema(project_output_dir(project) / ".bristlenose" / "bristlenose.db")


#: Columns a migration fills with a fresh value each time it runs: a random id, or "now".
#: Two upgrades of one study differ in these and nothing else
#: (``test_study_upgrade_corpus.test_upgrades_are_deterministic_but_for_minted_values``).
#: A value the study already had in these columns is still checked like any other.
MINTED: dict[tuple[str, str], str] = {
    ("persons", "uuid"): "013 mints an identity id for each person that had none",
    ("quotes", "durable_id"): "a migration mints a durable id for each quote that had none",
    ("sessions", "first_imported_at"): "a migration stamps sessions that had no import time",
    ("tag_overview_states", "updated_at"): "029 seeds its rows with the time it ran",
    ("study_format", "written_at"): "an upgrade records when it changed the format",
    # The build is read per process, and a dev checkout's "-dirty" flag is `git status` at
    # that moment: a parallel test writing in the tree made one upgrade record
    # "856ca7f-dirty" and its reference "856ca7f" (ubuntu 3.12 CI, 16 Dec 2026).
    ("study_format", "build"): "an upgrade records the build that ran it",
}


def without_minted(d: dict) -> dict:
    """``d`` with every MINTED column blanked, to compare two separate upgrades."""
    return {t: {k: {c: (None if (t, c) in MINTED else v) for c, v in row.items()}
                for k, row in rows.items()} for t, rows in d.items()}


def link_logical_keys(db: Path) -> None:
    """Make the links the schema doesn't declare hold in the synthetic rows.

    The seeder fills each column on its own, so ``quotes.session_id`` ("quotes.session_id.0")
    never equals ``sessions.session_id``: a migration that joins on them (025) found
    nothing to convert, and its check passed vacuously (found by review, 11 Dec 2026).
    Quote *i* is given session *i*'s ``session_id`` and project, so every row stays
    distinct and the joins see real rows.
    """
    con = sqlite3.connect(db)
    try:
        cols = {t: {r[1] for r in con.execute(f'pragma table_info("{t}")')}
                for t in ("quotes", "sessions")}
        if not ({"session_id", "project_id"} <= cols["quotes"] & cols["sessions"]):
            return
        sessions = con.execute(
            "select session_id, project_id from sessions order by rowid").fetchall()
        quotes = [r[0] for r in con.execute("select rowid from quotes order by rowid")]
        con.execute("PRAGMA foreign_keys=OFF")
        for rowid, (session_id, project_id) in zip(quotes, sessions, strict=False):
            con.execute("update quotes set session_id = ?, project_id = ? where rowid = ?",
                        (session_id, project_id, rowid))
        con.commit()
    finally:
        con.close()
