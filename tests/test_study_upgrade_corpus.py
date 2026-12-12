"""Every released study format opens in this build with every value intact.

The promise (``docs/design-schema-evolution.md``): a study written by any released
Bristlenose opens in every later one, silently, with all its work, however many versions
the researcher skipped. Each fixture in ``tests/fixtures/study-corpus/`` is a database
made by a released version's own code (``scripts/build-study-corpus.py``) with every
column of every table filled. For each one this test:

1. lays it out as a study folder and opens it the way ``bristlenose serve`` does;
2. checks it reached this build's head revision;
3. checks every value that was in it is still in it, in the same row and column. The
   only exceptions are the conversions in ``CONVERSIONS`` below: a migration that moved
   data to a new shape on purpose. Each names the migration, says why, and runs a check
   that the data arrived in the new shape, so a conversion is verified, never skipped;
4. checks SQLite's integrity check, and that no foreign-key problem was introduced;
5. checks the upgraded schema against the one a brand-new study gets (``schema rule``
   below);
6. opens it again and checks nothing changed (an upgrade is done once);
7. checks the copy made before the upgrade holds exactly what the study held.

**The schema rule.** Every unit test in this repository runs on a brand-new study, so an
upgraded study must accept everything a new one accepts. It may be *more permissive*: a
column may carry an SQL default the new schema lacks, or allow NULL where the new schema
forbids it, provided no NULL is actually in it. Anything *stricter* or *missing* (a
column, table, index, unique constraint or foreign key a new study has, or a stricter
type) fails, unless ``declared-schema-differences.json`` names it with a reason; and a
declared difference that no longer occurs fails too, so that register cannot rot.

**If this test is red, a researcher's study is broken.** Fix the code, never the expected
data. A genuine, intended change gets a ``CONVERSIONS`` entry with a verifier, or a
declared-schema entry, in a commit that says why.
"""

from __future__ import annotations

import fnmatch
import json
import sqlite3
from collections.abc import Callable
from pathlib import Path

import pytest

from tests import study_corpus as sc

FIXTURES = sc.fixtures()

Dump = dict[str, dict[str, dict[str, object]]]


# --- deliberate conversions, each with the check that the data arrived ----------------

def _verify_013_name_confirmed(before: Dump, after: Dump, db_before: Path) -> list[str]:
    """013 turned ``session_speakers.name_confirmed`` into ``state``."""
    problems = []
    for key, row in before.get("session_speakers", {}).items():
        if row.get("person_id") is None or "name_confirmed" not in row:
            continue
        want = "confirmed" if row["name_confirmed"] else "proposed"
        got = after["session_speakers"].get(key, {}).get("state")
        if got != want:
            problems.append(f"session_speakers {key}: name_confirmed={row['name_confirmed']} "
                            f"became state={got!r}, expected {want!r}")
    return problems


def _verify_025_session_stamps(before: Dump, after: Dump, db_before: Path) -> list[str]:
    """025 built the sent register from proposals and session stamps: exactly these rows.

    Computed independently from the study before the upgrade, in 025's order with its
    first-wins ``INSERT OR IGNORE``: every proposal's (job, quote), then every quote of
    a stamped session that counted (not hidden, not a researcher's or observer's own
    line). Rows and times must match exactly: a missing row re-sends a quote and
    re-pays; an extra one stops a quote ever being coded (review, 11 Dec 2026).
    """
    if "autocode_sent_quotes" in before:
        return []  # 025 did not run on this study; the rows are compared as values
    con = sqlite3.connect(db_before.absolute().as_uri() + "?mode=ro", uri=True)
    try:
        tables = {r[0] for r in con.execute("select name from sqlite_master where type='table'")}
        rows: list[tuple[int, int, str | None]] = []
        if {"proposed_tags", "autocode_jobs"} <= tables:
            rows += con.execute(
                "SELECT p.job_id, p.quote_id, COALESCE(p.reviewed_at, j.started_at)"
                " FROM proposed_tags p JOIN autocode_jobs j ON j.id = p.job_id").fetchall()
        if "autocode_session_stamps" in tables:
            rows += con.execute(
                "SELECT st.job_id, q.id, st.coded_at FROM autocode_session_stamps st"
                " JOIN sessions s ON s.id = st.session_id"
                " JOIN quotes q ON q.project_id = s.project_id AND q.session_id = s.session_id"
                " WHERE NOT EXISTS (SELECT 1 FROM quote_states qs"
                "   WHERE qs.quote_id = q.id AND qs.is_hidden = 1)"
                " AND NOT EXISTS (SELECT 1 FROM session_speakers sp WHERE sp.session_id = s.id"
                "   AND sp.speaker_code = q.participant_id AND sp.speaker_code LIKE 'p%'"
                "   AND sp.speaker_role IN ('researcher', 'observer'))").fetchall()
    finally:
        con.close()
    want: dict[tuple[int, int], str | None] = {}
    for job, quote, at in rows:
        want.setdefault((job, quote), at)
    have = {(r["job_id"], r["quote_id"]): r["sent_at"]
            for r in after.get("autocode_sent_quotes", {}).values()}
    problems = [f"sent register lacks {k}" for k in sorted(set(want) - set(have))]
    problems += [f"sent register has an invented row {k}" for k in sorted(set(have) - set(want))]
    problems += [f"sent {k} at {have[k]!r}, expected {at!r}" for k, at in sorted(want.items())
                 if k in have and at is not None and str(have[k]) != str(at)]
    if "autocode_session_stamps" in before:
        jobs = {r["job_id"] for r in before["autocode_session_stamps"].values()}
        problems += [f"stamped job {j} gone" for j in sorted(
            jobs - {r["id"] for r in after["autocode_jobs"].values()})]
    return problems


#: (table, column or "*" for the whole table, migration, why, verifier)
CONVERSIONS: tuple[tuple[str, str, str, str, Callable[[Dump, Dump, Path], list[str]]], ...] = (
    ("session_speakers", "name_confirmed", "013",
     "a confirmed name became state 'confirmed', the rest 'proposed'",
     _verify_013_name_confirmed),
    ("autocode_session_stamps", "*", "025",
     "a session stamp became sent-register rows for the quotes that counted",
     _verify_025_session_stamps),
)


def _converted(table: str, col: str) -> bool:
    return any(t == table and c in (col, "*") for t, c, *_ in CONVERSIONS)


# --- the schema rule ---------------------------------------------------------------------

def _declared_schema() -> list[dict]:
    if not sc.DECLARED_SCHEMA.exists():
        return []
    return json.loads(sc.DECLARED_SCHEMA.read_text(encoding="utf-8"))["entries"]


def _applies(entry: dict, fixture: str) -> bool:
    return any(fnmatch.fnmatchcase(fixture, pat) for pat in entry["fixtures"])


def classify(fact: str, got: dict[str, str], fresh: dict[str, str]) -> str:
    """'permissive' if the upgraded fact accepts everything the fresh one does, else
    'stricter'. Only a column can be permissive; any other missing or extra fact is not.
    """
    _table, kind, *_ = fact.split("|")
    if kind != "column" or fact not in got or fact not in fresh:
        return "stricter"
    g, f = json.loads(got[fact]), json.loads(fresh[fact])
    if g["type"] != f["type"] or g["pk"] != f["pk"]:
        return "stricter"
    if g["notnull"] and not f["notnull"]:
        return "stricter"
    if g["default"] != f["default"] and f["default"] is not None:
        return "stricter"  # a different default changes what a new row gets
    return "permissive"


def _nulls(db: Path, table: str, column: str) -> int:
    con = sqlite3.connect(db.absolute().as_uri() + "?mode=ro", uri=True)
    try:
        return con.execute(f'select count(*) from "{table}" where "{column}" is null').fetchone()[0]
    finally:
        con.close()


def schema_problems(db: Path, fixture: str, fresh: dict[str, str]) -> list[str]:
    got = sc.schema(db)
    declared = {e["fact"] for e in _declared_schema() if _applies(e, fixture)}
    problems = []
    for fact, detail in sc.schema_differences(got, fresh).items():
        if fact in declared:
            continue
        if classify(fact, got, fresh) == "stricter":
            problems.append(f"{fact}: {detail}")
            continue
        table, _kind, column = fact.split("|")
        if json.loads(fresh[fact])["notnull"] and not json.loads(got[fact])["notnull"]:
            n = _nulls(db, table, column)
            if n:
                problems.append(f"{fact}: {n} NULLs where a new study requires a value")
    return problems


# --- the tests ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def fresh(tmp_path_factory) -> dict[str, str]:
    return sc.fresh_schema(tmp_path_factory.mktemp("fresh"))


def test_the_corpus_is_not_empty() -> None:
    assert len(FIXTURES) >= 22, "the study corpus has lost fixtures"


@pytest.mark.parametrize("fixture", FIXTURES, ids=lambda p: p.name)
def test_old_study_upgrades_with_every_value(fixture: Path, tmp_path: Path, fresh) -> None:
    from bristlenose.server.study_format import BACKUP_PREFIX, backup_path, record_path

    project = tmp_path / "study"
    project.mkdir()
    db = sc.place(fixture, project)
    sc.link_logical_keys(db)
    original = tmp_path / "original.db"
    original.write_bytes(db.read_bytes())
    before = sc.dump(db)
    fk_before = len(sc.integrity(db)[1])
    was_current = sc.revision(db) == sc.head_revision()

    sc.open_like_serve(project)

    assert sc.revision(db) == sc.head_revision(), "the study did not reach this build's head"

    after = sc.dump(db)
    lost: list[str] = []
    for table, rows in before.items():
        for key, rec in rows.items():
            for col, value in rec.items():
                if _converted(table, col):
                    continue
                if table not in after:
                    lost.append(f"{table}: table gone")
                    break
                got = after[table].get(key)
                if got is None:
                    lost.append(f"{table} row {key}: row gone")
                    break
                if col not in got:
                    lost.append(f"{table}.{col}: column gone")
                elif got[col] != value:
                    lost.append(f"{table}.{col} row {key}: {value!r} -> {got[col]!r}")
    for *_, verify in CONVERSIONS:
        lost += verify(before, after, original)
    assert not lost, f"{len(lost)} values lost or changed:\n" + "\n".join(lost[:40])

    ok, fk_after = sc.integrity(db)
    assert ok == "ok", ok
    assert len(fk_after) <= fk_before, f"the upgrade added foreign-key problems: {fk_after[:10]}"

    problems = schema_problems(db, fixture.name, fresh)
    assert not problems, (f"{len(problems)} schema differences a new study would not "
                          "tolerate:\n" + "\n".join(problems))

    copies = sorted(p.name for p in db.parent.iterdir() if p.name.startswith(BACKUP_PREFIX))
    if was_current:
        assert not copies, "a study already at head was copied for no upgrade"
    else:
        backup = backup_path(db, sc.revision(fixture / "bristlenose.db"))
        assert copies == sorted([backup.name, record_path(backup).name]), (
            f"expected one finished copy and its record, found {copies}")
        assert sc.dump(backup) == before, "the pre-upgrade copy differs from the study"

    sc.open_like_serve(project)
    assert sc.dump(db) == after, "opening the upgraded study again changed it"


def test_every_declared_schema_difference_still_occurs(tmp_path: Path, fresh) -> None:
    """A declared difference that no fixture shows any more is stale: delete it."""
    entries = _declared_schema()
    if not entries:
        return
    seen: set[tuple[str, str]] = set()
    for fixture in FIXTURES:
        project = tmp_path / fixture.name
        project.mkdir()
        db = sc.place(fixture, project)
        sc.open_like_serve(project)
        for fact in sc.schema_differences(sc.schema(db), fresh):
            seen.add((fixture.name, fact))
    stale = []
    for e in entries:
        matched = [f.name for f in FIXTURES if _applies(e, f.name)]
        if not matched or not any((f, e["fact"]) in seen for f in matched):
            stale.append(e["fact"])
    assert not stale, f"declared but no longer different: {stale}"


def test_classify_is_strict_in_the_right_direction() -> None:
    """The schema rule itself: pin which direction is allowed, so it cannot drift."""
    col = lambda **k: json.dumps({"type": "TEXT", "notnull": True, "default": None,  # noqa: E731
                                  "pk": 0, **k})
    f = "t|column|c"
    assert classify(f, {f: col(default="''")}, {f: col()}) == "permissive"
    assert classify(f, {f: col(notnull=False)}, {f: col()}) == "permissive"
    assert classify(f, {f: col()}, {f: col(notnull=False)}) == "stricter"
    assert classify(f, {f: col(type="INTEGER")}, {f: col()}) == "stricter"
    assert classify(f, {f: col(default="'a'")}, {f: col(default="'b'")}) == "stricter"
    assert classify(f, {}, {f: col()}) == "stricter"  # column missing
    assert classify(f, {f: col()}, {}) == "stricter"  # extra NOT NULL column
    assert classify("t|unique|a,b", {}, {"t|unique|a,b": "{}"}) == "stricter"
    assert classify("t|index|a", {}, {"t|index|a": "{}"}) == "stricter"


@pytest.mark.parametrize("fixture", FIXTURES, ids=lambda p: p.name)
def test_upgrades_are_deterministic_but_for_minted_values(fixture: Path, tmp_path: Path) -> None:
    """Two upgrades of one study agree on every value except the registered minted ones.

    So "the next open finishes the job" can be checked against a reference upgrade, and
    a migration that starts minting something new must say so in ``sc.MINTED``.
    """
    dumps = []
    for i in range(2):
        project = tmp_path / f"study{i}"
        project.mkdir()
        db = sc.place(fixture, project)
        sc.open_like_serve(project)
        dumps.append(sc.dump(db))
    assert sc.without_minted(dumps[0]) == sc.without_minted(dumps[1])


def _has_stamps(fixture: Path) -> bool:
    con = sqlite3.connect((fixture / "bristlenose.db").absolute().as_uri() + "?mode=ro", uri=True)
    try:
        return ("autocode_session_stamps" in sc.user_tables(con) and con.execute(
            "select count(*) from autocode_session_stamps").fetchone()[0] > 0)
    finally:
        con.close()


#: Studies whose session-stamp table has rows (the chained ones a later release opened
#: have the table, made empty by that release's create_all, and nothing to convert).
_STAMPED = [f for f in FIXTURES if _has_stamps(f)]


@pytest.mark.parametrize("fixture", _STAMPED, ids=lambda p: p.name)
def test_025_sends_exactly_the_stamped_quotes_that_counted(fixture: Path, tmp_path: Path) -> None:
    """Migration 025's session-stamp half, alone and with meaning (review, 11 Dec 2026).

    In the corpus the seeded proposals already name every quote, so the stamp half
    could convert nothing and the general check still passed. Here the proposals are
    removed, quote *i* belongs to session *i*, and the study's own hidden flags decide:
    the register must hold exactly the stamped quotes that are not hidden, each with
    its stamp's time.
    """
    project = tmp_path / "study"
    project.mkdir()
    db = sc.place(fixture, project)
    sc.link_logical_keys(db)
    with sqlite3.connect(db) as conn:
        conn.execute("DELETE FROM proposed_tags")
        conn.execute("UPDATE session_speakers SET speaker_role = 'participant'")
        expected = set(conn.execute(
            "SELECT st.job_id, q.id, st.coded_at FROM autocode_session_stamps st"
            " JOIN sessions s ON s.id = st.session_id"
            " JOIN quotes q ON q.project_id = s.project_id AND q.session_id = s.session_id"
            " WHERE COALESCE((SELECT is_hidden FROM quote_states WHERE quote_id = q.id), 0) = 0"
        ).fetchall())
        hidden_stamped = conn.execute(
            "SELECT count(*) FROM autocode_session_stamps st"
            " JOIN sessions s ON s.id = st.session_id"
            " JOIN quotes q ON q.project_id = s.project_id AND q.session_id = s.session_id"
            " JOIN quote_states qs ON qs.quote_id = q.id AND qs.is_hidden = 1").fetchone()[0]
    assert expected, f"{fixture.name}: no stamped session has a quote to convert"
    assert hidden_stamped, "the scenario needs a hidden stamped quote to prove exclusion"
    sc.open_like_serve(project)
    with sqlite3.connect(db) as conn:
        got = set(conn.execute("SELECT job_id, quote_id, sent_at FROM autocode_sent_quotes"))
    assert got == expected
