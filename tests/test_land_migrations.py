"""scripts/land-migrations.py on scratch repositories with awkward migration files.

Each case builds a tiny git repository: a ``main`` with a few migrations, and a branch
that adds drafts the way real branches have (plain numbers like notebook-lens's 030/031,
annotated assignments, CRLF endings, a file with no ordinal, prose that mentions the old
id). The tool must land what it can exactly, and refuse, changing nothing, the rest.
Every refusal case snapshots the folder before and after.
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "land-migrations.py"
VERSIONS = "bristlenose/server/alembic/versions"

_spec = importlib.util.spec_from_file_location("land_migrations", SCRIPT)
assert _spec and _spec.loader
land = importlib.util.module_from_spec(_spec)
sys.modules["land_migrations"] = land
_spec.loader.exec_module(land)

MARK = land.PROVISIONAL_BLOCK


def _migration(rev: str, down: str | None, title: str = "x", *, extra: str = "",
               doc_extra: str = "") -> str:
    down_lit = "None" if down is None else f'"{down}"'
    return (f'"""{title}.\n{doc_extra}\nRevision ID: {rev}\nRevises: {down}\n'
            f'Create Date: 2026-12-18\n"""\n\nimport sqlalchemy as sa\nfrom alembic import op\n\n'
            f'revision = "{rev}"\ndown_revision = {down_lit}\nbranch_labels = None\n'
            f'depends_on = None\n{extra}\n\ndef upgrade() -> None:\n    pass\n')


def _draft(rev: str, down: str, title: str = "x", *, extra: str = "",
           doc_extra: str = "") -> str:
    return _migration(rev, down, title, extra=MARK + extra, doc_extra=doc_extra)


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True,
                          text=True).stdout


MAIN = {
    "001_base.py": _migration("001", None, "base"),
    "002_main_two.py": _migration("aaaaaaaaaaa2", "001", "main two"),
    "003_main_three.py": _migration("aaaaaaaaaaa3", "aaaaaaaaaaa2", "main three"),
}


def _repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    (repo / VERSIONS).mkdir(parents=True)
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.email", "t@example.invalid")
    _git(repo, "config", "user.name", "t")
    _git(repo, "config", "core.autocrlf", "false")  # byte-exact files on every platform
    (repo / VERSIONS / "__init__.py").write_text("", encoding="utf-8")
    for name, text in MAIN.items():
        (repo / VERSIONS / name).write_bytes(text.encode("utf-8"))
    fixtures = repo / "tests" / "fixtures"
    fixtures.mkdir(parents=True)
    (fixtures / "released-migrations.json").write_text(json.dumps({"migrations": {
        "001_base.py": {"revision": "001"}}}), encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "main")
    _git(repo, "switch", "-q", "-c", "feature")
    return repo


def _add(repo: Path, files: dict[str, bytes | str], *, commit: bool = True) -> None:
    for name, text in files.items():
        data = text if isinstance(text, bytes) else text.encode("utf-8")
        (repo / VERSIONS / name).write_bytes(data)
    if commit:
        _git(repo, "add", "-A")
        _git(repo, "commit", "-q", "-m", "drafts")


def _main_moves_on(repo: Path, *, merge: bool = True) -> None:
    _git(repo, "switch", "-q", "main")
    (repo / VERSIONS / "004_main_four.py").write_text(
        _migration("aaaaaaaaaaa4", "aaaaaaaaaaa3"), encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "main moves on")
    _git(repo, "switch", "-q", "feature")
    if merge:
        _git(repo, "merge", "-q", "--no-edit", "main")


def _graph(repo: Path) -> dict[str, tuple[object, object, bool]]:
    out = {}
    for path in (repo / VERSIONS).glob("*.py"):
        if path.name != "__init__.py":
            m = land.parse(path.name, path.read_bytes().decode("utf-8"))
            out[path.name] = (m.revision, m.down_revision, m.provisional)
    return out


def _snapshot(repo: Path) -> dict[str, bytes]:
    return {p.name: p.read_bytes() for p in sorted((repo / VERSIONS).iterdir()) if p.is_file()}


def _run(repo: Path, action: str, *extra: str) -> tuple[int, str, str]:
    # Both ends of the pipe in UTF-8: CI's Windows test step sets PYTHONIOENCODING=utf-8, so
    # the child writes "…" as UTF-8 while text=True alone decodes the pipe as cp1252.
    out = subprocess.run([sys.executable, str(SCRIPT), action, "--repo", str(repo), *extra],
                         capture_output=True, text=True, encoding="utf-8", timeout=120,
                         check=False, env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    return out.returncode, out.stdout, out.stderr


def _alembic(repo: Path) -> tuple[list[str], set[str], int]:
    """Heads, drafts and count as the app's own loader reads the folder."""
    from alembic.script import ScriptDirectory

    script = ScriptDirectory(str(repo / VERSIONS.rsplit("/", 1)[0]))
    revs = list(script.walk_revisions())
    return (list(script.get_heads()),
            {r.revision for r in revs if getattr(r.module, "PROVISIONAL", False) is True},
            len(revs))


def test_the_block_matches_the_generator() -> None:
    spec = importlib.util.spec_from_file_location("nm", ROOT / "scripts" / "new-migration.py")
    assert spec and spec.loader
    nm = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(nm)
    assert nm.PROVISIONAL_BLOCK == land.PROVISIONAL_BLOCK


def test_notebook_lens_shape_marks_then_lands_after_mains_head(tmp_path: Path) -> None:
    """Unmarked plain-numbered drafts that started from an older head, as on notebook-lens:
    land refuses until mark has run, then both land after main's head, in order."""
    repo = _repo(tmp_path)
    _add(repo, {
        "002_notebook.py": _migration("002", "001", "notebook",
                                      doc_extra="Unlike 002 on main, this adds notebooks.\n"),
        "003_notebook_card.py": _migration("003", "002", "notebook card",
                                           extra='\nNOTE = "keeps 002 in data"\n'),
    })
    code, _, err = _run(repo, "land")
    assert code == 1 and "no draft carries the mark" in err
    assert _run(repo, "mark")[0] == 0
    _git(repo, "commit", "-q", "-am", "marked")
    code, out, err = _run(repo, "land")
    assert code == 0, err
    g = _graph(repo)
    assert "002_notebook.py" not in g and "003_notebook_card.py" not in g
    rev4, down4, prov4 = g["004_notebook.py"]
    rev5, down5, prov5 = g["005_notebook_card.py"]
    assert down4 == "aaaaaaaaaaa3" and down5 == rev4 and not prov4 and not prov5
    assert re.fullmatch(r"[0-9a-f]{12}", str(rev4)) and re.fullmatch(r"[0-9a-f]{12}", str(rev5))
    four = (repo / VERSIONS / "004_notebook.py").read_text(encoding="utf-8")
    assert f"Revision ID: {rev4}\nRevises: aaaaaaaaaaa3\n" in four
    assert "Unlike 002 on main" in four, "prose that mentions the old id is left alone"
    five = (repo / VERSIONS / "005_notebook_card.py").read_text(encoding="utf-8")
    assert 'NOTE = "keeps 002 in data"' in five
    assert "005_notebook_card.py:" in out and 'NOTE = "keeps 002 in data"' in out, \
        "a mention of an old id left in a landed file is listed"
    for name, text in MAIN.items():
        assert (repo / VERSIONS / name).read_text(encoding="utf-8") == text
    assert _alembic(repo) == ([str(rev5)], set(), 5)


def test_a_second_land_finds_no_mark_and_changes_nothing(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    _add(repo, {"004_draft.py": _draft("bbbbbbbbbbb4", "aaaaaaaaaaa3")})
    assert _run(repo, "land")[0] == 0
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "landed")
    before = _snapshot(repo)
    code, _, err = _run(repo, "land")
    assert code == 1 and "no draft carries the mark" in err
    assert _snapshot(repo) == before


def test_mark_then_land_round_trips_the_generators_block(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    original = _migration("cccccccccccc", "aaaaaaaaaaa3", "unmarked")
    _add(repo, {"004_unmarked.py": original})
    assert _run(repo, "mark")[0] == 0
    marked = (repo / VERSIONS / "004_unmarked.py").read_text(encoding="utf-8")
    assert MARK in marked and _alembic(repo)[1] == {"cccccccccccc"}
    _git(repo, "commit", "-q", "-am", "marked")
    assert _run(repo, "mark")[1].strip() == "every draft is already marked"
    assert _run(repo, "land")[0] == 0
    landed = (repo / VERSIONS / "004_unmarked.py").read_text(encoding="utf-8")
    rev = _graph(repo)["004_unmarked.py"][0]
    assert landed == original.replace("cccccccccccc", str(rev)), \
        "landing removes exactly what mark added, and changes the id"


def test_awkward_layouts_mark_and_land(tmp_path: Path) -> None:
    """Annotated assignments, single quotes, CRLF endings, unicode, no ordinal."""
    repo = _repo(tmp_path)
    annotated = (
        '"""Annotated.\n\nRevision ID: 0x1\nRevises: aaaaaaaaaaa3\n"""\n'
        "from typing import Union\n\n"
        "revision: str = '0x1'\ndown_revision: Union[str, None] = 'aaaaaaaaaaa3'\n"
        "branch_labels = None\ndepends_on = None\n\n"
        "def upgrade() -> None:\n    pass\n")
    crlf = _migration("é2", "0x1", "crlf ünïcode").replace("\n", "\r\n").encode("utf-8")
    _add(repo, {"anno.py": annotated, "zz_crlf.py": crlf})
    assert _run(repo, "mark")[0] == 0
    marked_crlf = (repo / VERSIONS / "zz_crlf.py").read_bytes()
    assert b"\n" not in marked_crlf.replace(b"\r\n", b""), "mark keeps CRLF endings"
    _git(repo, "commit", "-q", "-am", "marked")
    code, _, err = _run(repo, "land")
    assert code == 0, err
    g = _graph(repo)
    assert set(g) == set(MAIN) | {"004_anno.py", "005_zz_crlf.py"}
    a_rev, a_down, a_prov = g["004_anno.py"]
    c_rev, c_down, c_prov = g["005_zz_crlf.py"]
    assert (a_down, c_down, a_prov, c_prov) == ("aaaaaaaaaaa3", a_rev, False, False)
    assert (repo / VERSIONS / "004_anno.py").read_text(encoding="utf-8") == annotated.replace(
        "0x1", str(a_rev))
    raw = (repo / VERSIONS / "005_zz_crlf.py").read_bytes()
    assert raw == crlf.replace("é2".encode(), str(c_rev).encode()).replace(
        b"0x1", str(a_rev).encode())


def test_a_line_that_looks_like_the_mark_inside_text_is_kept(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    body = _draft("d4", "aaaaaaaaaaa3",
                  doc_extra="PROVISIONAL = True on a branch means ask first.\n",
                  extra='\nSQL = """\nPROVISIONAL = True\nrevision = "d4"\n"""\n')
    _add(repo, {"004_a.py": body})
    assert _run(repo, "land")[0] == 0
    text = (repo / VERSIONS / "004_a.py").read_text(encoding="utf-8")
    assert "PROVISIONAL = True on a branch means ask first." in text
    assert 'SQL = """\nPROVISIONAL = True\nrevision = "d4"\n"""' in text
    assert _alembic(repo)[1] == set()


DRAFT4 = _draft("d4", "aaaaaaaaaaa3")
LAND_ONLY = {"name taken", "the id twice on its line"}  # mark renames and rewrites nothing


@pytest.mark.parametrize("case, files, expect", [
    ("fork", {"004_a.py": DRAFT4, "005_b.py": _draft("d5", "aaaaaaaaaaa3")},
     "don't form one chain"),
    ("fork below", {"004_a.py": DRAFT4, "005_b.py": _draft("d5", "d4"),
                    "006_c.py": _draft("d6", "d4")}, "the drafts fork"),
    ("unknown parent", {"004_a.py": _draft("d4", "nowhere")}, "neither main nor"),
    ("same revision as main's", {"013_route_c.py": _draft("aaaaaaaaaaa2", "001")},
     "both claim revision"),
    ("two drafts, one revision", {"004_a.py": DRAFT4, "005_b.py": DRAFT4},
     "both claim revision"),
    ("a merge migration", {"004_m.py": DRAFT4.replace(
        'down_revision = "aaaaaaaaaaa3"', 'down_revision = ("aaaaaaaaaaa3", "x")')},
     "not one parent"),
    ("depends_on", {"004_a.py": DRAFT4.replace("depends_on = None", 'depends_on = "001"')},
     "depends_on"),
    ("doesn't parse", {"004_a.py": "revision = (\n"}, "doesn't parse"),
    ("revision from a variable", {"004_a.py": DRAFT4.replace(
        'revision = "d4"', 'REV = "d4"\nrevision = REV')}, "isn't a plain string"),
    ("tuple assignment", {"004_a.py": DRAFT4, "005_b.py": _draft("d5", "d4").replace(
        'revision = "d5"\ndown_revision = "d4"', 'revision, down_revision = "d5", "d4"')},
     "in one statement with other names"),
    ("no revision at all", {"004_a.py": DRAFT4, "005_helper.py": "X = 1\n"},
     "sets no revision"),
    ("mark set twice", {"004_a.py": DRAFT4 + "\nPROVISIONAL = False\n"}, "twice"),
    ("mark set False", {"004_a.py": _migration("d4", "aaaaaaaaaaa3",
                                               extra="PROVISIONAL = False\n")},
     "a draft's mark is True"),
    ("mark changed later", {"004_a.py": DRAFT4 + "\ndel PROVISIONAL\n"}, "after setting it"),
    ("not UTF-8", {"004_a.py": DRAFT4.replace("x.", "caf\xe9.").encode("latin-1")},
     "isn't UTF-8"),
    ("bare carriage return", {"004_a.py": DRAFT4.replace("x.\n", "x.\rtail\n")},
     "bare carriage return"),
    ("name taken", {"009_c.py": DRAFT4, "004_c.py": _draft("d5", "d4")}, "already exists"),
    ("the id twice on its line", {"004_a.py": DRAFT4.replace(
        'revision = "d4"', 'revision = "d4"  # was "d4"')}, "couldn't find revision's value"),
])
def test_refusals_change_nothing(tmp_path: Path, case: str, files: dict[str, str],
                                 expect: str) -> None:
    repo = _repo(tmp_path)
    _add(repo, files)
    before = _snapshot(repo)
    for action in ("land",) if case in LAND_ONLY else ("land", "mark"):
        code, out, err = _run(repo, action)
        assert code == 1, (case, action, out, err)
        assert err.startswith("refused, nothing changed: ")
        assert expect in err, (case, err)
        assert _snapshot(repo) == before, (case, action)


def test_a_shipped_draft_id_is_refused_from_mains_register(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    _add(repo, {"004_a.py": DRAFT4})
    _git(repo, "switch", "-q", "main")
    (repo / "tests" / "fixtures" / "released-migrations.json").write_text(
        json.dumps({"migrations": {"004_a.py": {"revision": "d4"}}}), encoding="utf-8")
    _git(repo, "commit", "-q", "-am", "d4 shipped")
    _git(repo, "switch", "-q", "feature")
    _git(repo, "merge", "-q", "--no-edit", "-X", "ours", "main")
    # The branch's copy of the register says nothing shipped; main's says d4 did.
    (repo / "tests" / "fixtures" / "released-migrations.json").write_text(
        json.dumps({"migrations": {}}), encoding="utf-8")
    _git(repo, "commit", "-q", "-am", "branch forgets")
    code, _, err = _run(repo, "land")
    assert code == 1 and "shipped" in err


def test_no_register_on_main_is_a_refusal(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    _git(repo, "switch", "-q", "main")
    _git(repo, "rm", "-q", "tests/fixtures/released-migrations.json")
    _git(repo, "commit", "-q", "-m", "no register")
    _git(repo, "switch", "-q", "feature")
    _git(repo, "merge", "-q", "--no-edit", "main")
    _add(repo, {"004_a.py": DRAFT4})
    code, _, err = _run(repo, "land")
    assert code == 1 and "can't tell which ids shipped" in err


def test_main_not_merged_in_or_changed_is_refused(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    _add(repo, {"004_a.py": DRAFT4})
    _main_moves_on(repo, merge=False)
    code, _, err = _run(repo, "land")
    assert code == 1 and "main isn't merged in" in err
    # Copying main's file in without merging is still not merged in.
    main_four = _git(repo, "show", f"main:{VERSIONS}/004_main_four.py")
    _add(repo, {"004_main_four.py": main_four})
    code, _, err = _run(repo, "land")
    assert code == 1 and "main isn't merged in" in err

    repo2 = _repo(tmp_path / "two")
    _add(repo2, {"004_a.py": DRAFT4})
    path = repo2 / VERSIONS / "003_main_three.py"
    path.write_text(path.read_text(encoding="utf-8") + "# tweak\n", encoding="utf-8")
    _git(repo2, "commit", "-q", "-am", "edit main's")
    code, _, err = _run(repo2, "land")
    assert code == 1 and "may not change main's migrations" in err


def test_after_merging_main_the_draft_lands_after_the_new_head(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    _add(repo, {"004_a.py": DRAFT4})
    _main_moves_on(repo)
    assert _run(repo, "land")[0] == 0
    g = _graph(repo)
    assert g["005_a.py"][1] == "aaaaaaaaaaa4" and "004_a.py" not in g
    assert _alembic(repo)[0] == [g["005_a.py"][0]]


@pytest.mark.parametrize("how", ["untracked", "ignored", "hidden by config", "modified"])
def test_a_folder_git_doesnt_have_is_refused(tmp_path: Path, how: str) -> None:
    repo = _repo(tmp_path)
    _add(repo, {"004_a.py": DRAFT4})
    if how == "modified":
        (repo / VERSIONS / "004_a.py").write_text(DRAFT4 + "# edit\n", encoding="utf-8")
    else:
        (repo / VERSIONS / "005_u.py").write_text(_draft("d5", "d4"), encoding="utf-8")
    if how == "ignored":
        (repo / ".gitignore").write_text("005_u.py\n", encoding="utf-8")
        _git(repo, "add", ".gitignore")
        _git(repo, "commit", "-q", "-m", "ignore")
    if how == "hidden by config":
        _git(repo, "config", "status.showUntrackedFiles", "no")
    before = _snapshot(repo)
    for action in ("land", "mark"):
        code, _, err = _run(repo, action)
        assert code == 1 and "changes git doesn't have" in err, (how, action, err)
        assert _snapshot(repo) == before


def test_main_and_anything_already_in_main_are_refused(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    _add(repo, {"004_a.py": DRAFT4})
    _git(repo, "tag", "v1", "main")
    _git(repo, "switch", "-q", "main")
    (repo / VERSIONS / "004_m.py").write_text(_migration("eeeeeeeeeee4", "aaaaaaaaaaa3"),
                                               encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "main's own unreleased")
    for onto in ("main", "v1"):
        code, _, err = _run(repo, "land", "--onto", onto, "--dry-run")
        assert code == 1 and "already part of" in err, (onto, err)
    _git(repo, "switch", "-q", "--detach", "main")
    code, _, err = _run(repo, "mark")
    assert code == 1 and "already part of" in err


def test_a_detached_branch_commit_lands(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    _add(repo, {"004_a.py": DRAFT4})
    _git(repo, "switch", "-q", "--detach", "feature")
    assert _run(repo, "land")[0] == 0
    assert "004_a.py" in _graph(repo)


def test_dry_run_writes_nothing_and_names_other_mentions(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    _add(repo, {"004_a.py": DRAFT4})
    (repo / "tests" / "test_a.py").write_text('STAMP = "d4"\n', encoding="utf-8")
    (repo / VERSIONS / "README.md").write_text('The draft "d4" adds notebooks.\n',
                                               encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "files that name the draft")
    (repo / "tests" / "test_new.py").write_text("X = 'd4'\n", encoding="utf-8")
    before = _snapshot(repo)
    code, out, _ = _run(repo, "land", "--dry-run")
    assert code == 0 and "(dry run: nothing written)" in out
    assert "tests/test_a.py:1:" in out
    assert "tests/test_new.py:1:" in out, "an untracked file counts"
    assert f"{VERSIONS}/README.md:1:" in out, "a file in the migrations folder counts"
    assert _snapshot(repo) == before


def test_many_mentions_say_how_many_are_left_out(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    _add(repo, {"004_a.py": _draft("ddddddddddd4", "aaaaaaaaaaa3")})
    (repo / "notes.txt").write_text("ddddddddddd4\n" * 40, encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "notes")
    code, out, _ = _run(repo, "land", "--dry-run")
    assert code == 0 and "…and 10 more" in out


@pytest.mark.skipif(sys.platform == "win32" or os.geteuid() == 0,
                    reason="chmod 0 doesn't stop the owner reading on Windows, or root")
def test_a_search_that_fails_is_a_refusal(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    _add(repo, {"004_a.py": DRAFT4})
    secret = repo / "notes.txt"
    secret.write_text('"d4"\n', encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "notes")
    secret.chmod(0)
    try:
        before = _snapshot(repo)
        code, _, err = _run(repo, "land")
        assert code == 1 and "couldn't search" in err
        assert _snapshot(repo) == before
    finally:
        secret.chmod(0o644)


def test_a_failure_partway_says_what_was_done_and_how_to_undo(tmp_path: Path,
                                                             monkeypatch, capsys) -> None:
    repo = _repo(tmp_path)
    _add(repo, {"010_a.py": DRAFT4, "011_b.py": _draft("d5", "d4")})
    real = Path.replace
    calls = {"n": 0}

    def flaky(self: Path, target: Path) -> Path:
        calls["n"] += 1
        if calls["n"] == 2:
            raise OSError(28, "No space left on device")
        return real(self, target)

    monkeypatch.setattr(Path, "replace", flaky)
    code = land.main(["land", "--repo", str(repo)])
    err = capsys.readouterr()
    assert code == 2
    assert "failed partway" in err.err and "wrote 004_a.py" in err.err
    assert "restore --source=HEAD" in err.err
    assert "->" not in err.out, "the plan isn't printed as if it were done"
    assert not list((repo / VERSIONS).glob(".*.landing")), "staged files are cleaned up"


def test_a_hidden_file_alembic_skips_is_no_draft(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    _add(repo, {"004_a.py": DRAFT4, ".#004_a.py": _draft("d9", "d4")})
    assert _run(repo, "land")[0] == 0
    assert (repo / VERSIONS / ".#004_a.py").read_text(encoding="utf-8") == _draft("d9", "d4")
    assert _alembic(repo)[2] == 4


def test_the_alembic_check_refuses_what_the_plan_did_not_say(tmp_path: Path) -> None:
    """The last line of defence, driven directly: the checks before it always fire first."""
    repo = _repo(tmp_path)
    _add(repo, {"004_a.py": DRAFT4})
    versions = repo / VERSIONS
    land.verify_with_alembic(versions, {}, [], {"d4"}, {"d4"})
    with pytest.raises(land.RefusedError, match="heads"):
        land.verify_with_alembic(versions, {}, [], {"aaaaaaaaaaa3"}, {"d4"})
    with pytest.raises(land.RefusedError, match="reads drafts"):
        land.verify_with_alembic(versions, {}, [], {"d4"}, set())
    with pytest.raises(land.RefusedError, match="couldn't load"):
        land.verify_with_alembic(versions, {"005_b.py": "revision = (\n"}, [], {"d4"}, {"d4"})


def test_a_rewrite_may_touch_only_its_lines() -> None:
    assert land._changed_lines_only("a\nb\nc\n", "a\nB\nc\n", {2})
    assert not land._changed_lines_only("a\nb\nc\n", "A\nB\nc\n", {2})
    assert not land._changed_lines_only("a\nb\n", "a\nb\nc\n", {2, 3})
