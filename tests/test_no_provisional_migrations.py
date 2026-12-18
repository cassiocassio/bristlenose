"""A branch's draft migration never reaches main (docs/design-branch-studies.md).

``scripts/new-migration.py`` marks a migration made off ``main`` ``PROVISIONAL = True``.
A study such a draft upgrades opens in no build but that branch's, so the mark makes the
Mac ask first (``db.upgrade_needs_consent``), and this file keeps it out of main: on main,
and on a detached HEAD (how CI checks out a pull request), any mark fails. On a named
branch the drafts are expected, and the test says so instead of passing.
"""

from __future__ import annotations

import importlib.util
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
VERSIONS = ROOT / "bristlenose" / "server" / "alembic" / "versions"


def _branch() -> str:
    out = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--abbrev-ref", "HEAD"],
                         capture_output=True, text=True, timeout=10, check=False)
    return out.stdout.strip() or "HEAD"


def _generator():
    spec = importlib.util.spec_from_file_location("new_migration",
                                                  ROOT / "scripts" / "new-migration.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_main_carries_no_draft_migration() -> None:
    from bristlenose.server.db import provisional_revisions

    drafts = provisional_revisions()
    if not drafts:
        return
    branch = _branch()
    if branch not in ("main", "HEAD"):
        pytest.skip(f"SKIPPED, NOT PASSED: branch {branch!r} carries draft migrations "
                    f"{sorted(drafts)}; renumber them after main's head before merging")
    pytest.fail(f"draft migrations {sorted(drafts)} would reach main: give each a new id "
                "after main's head and delete its PROVISIONAL line "
                "(docs/design-branch-studies.md § Landing a branch's migration)")


@pytest.mark.parametrize("branch, marked", [("main", False), ("notebook-lens", True),
                                            ("HEAD", True)])
def test_the_generator_marks_a_draft_the_reader_can_see(
        branch: str, marked: bool, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    gen = _generator()
    monkeypatch.setattr(gen, "VERSIONS", tmp_path)
    monkeypatch.setattr(gen, "ROOT", tmp_path)
    monkeypatch.setattr(gen, "_branch", lambda: branch)
    (tmp_path / "001_base.py").write_text('revision = "001"\ndown_revision = None\n',
                                          encoding="utf-8")
    monkeypatch.setattr("sys.argv", ["new-migration.py", "add a thing"])
    assert gen.main() == 0
    [made] = list(tmp_path.glob("002_*.py"))
    spec = importlib.util.spec_from_file_location("made", made)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    # db.provisional_revisions reads exactly this attribute, exactly this way.
    assert (getattr(module, "PROVISIONAL", False) is True) is marked
