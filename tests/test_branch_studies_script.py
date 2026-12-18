"""``scripts/branch-studies.sh`` gives a branch worktree its own clones of the trial studies.

The point is that a branch's writes never reach main's studies (docs/design-branch-studies.md),
so the central check writes through the worktree's path and reads main's file back. macOS
only: the script makes APFS clones with ``cp -c`` and reads ``stat -f``.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "darwin", reason="APFS clones are macOS-only")

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "branch-studies.sh"


@pytest.fixture
def layout(tmp_path: Path) -> dict[str, Path]:
    main = tmp_path / "main" / "trial-runs"
    study = main / "project-ikea"
    (study / "bristlenose-output" / ".bristlenose").mkdir(parents=True)
    (study / "p1.mp4").write_bytes(b"recording" * 1000)
    (study / "bristlenose-output" / ".bristlenose" / "bristlenose.db").write_bytes(b"main's db")
    (main / "fossda-opensource").mkdir()
    (main / "loose recording.m4a").write_bytes(b"loose")
    wt = tmp_path / "bristlenose_branch nb"
    (wt / "trial-runs" / "fossda-opensource").mkdir(parents=True)   # tracked: a real folder
    return {"main": main, "study": study, "wt": wt, "clones": tmp_path / "clones",
            "trash": tmp_path / "trash"}


def _run(layout: dict[str, Path], *args: str) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "BN_BRANCH_STUDIES_ROOT": str(layout["clones"]),
           "BN_MAIN_TRIAL_RUNS": str(layout["main"]), "BN_TRASH_DIR": str(layout["trash"])}
    return subprocess.run(["/bin/bash", str(SCRIPT), *args], capture_output=True, text=True,
                          env=env, timeout=60, check=False)


def _clones(layout: dict[str, Path], branch: str = "nb") -> Path:
    """The branch's clone folder, as the script names it.

    Fails rather than return a relative path: an empty answer would point a test's
    writes at the working directory, which is the repository.
    """
    done = _run(layout, "where", branch)
    folder = Path(done.stdout.strip())
    assert done.returncode == 0 and folder.is_absolute(), done.stdout + done.stderr
    assert folder.parent == layout["clones"], folder
    return folder


def _summary(done: subprocess.CompletedProcess[str]) -> str:
    return next(line for line in done.stdout.splitlines() if line.startswith("branch studies:"))


def test_a_branchs_write_never_reaches_mains_study(layout) -> None:
    done = _run(layout, "make", "claude/nb-x1", str(layout["wt"]))
    assert done.returncode == 0, done.stdout + done.stderr
    linked = layout["wt"] / "trial-runs" / "project-ikea"
    assert linked.is_symlink(), "the worktree should link to its clone"
    target = Path(os.readlink(linked))
    assert target.parent == _clones(layout, "claude/nb-x1")
    assert target.parent.name.startswith("claude-nb-x1-")
    assert target.resolve() != layout["study"].resolve()

    (linked / "bristlenose-output" / ".bristlenose" / "bristlenose.db").write_bytes(b"branch")

    main_db = layout["study"] / "bristlenose-output" / ".bristlenose" / "bristlenose.db"
    assert main_db.read_bytes() == b"main's db"
    assert (linked / "p1.mp4").read_bytes() == b"recording" * 1000


def test_tracked_folders_are_left_and_a_second_run_changes_nothing(layout) -> None:
    assert _run(layout, "make", "nb", str(layout["wt"])).returncode == 0
    trial = layout["wt"] / "trial-runs"
    assert (trial / "fossda-opensource").is_dir() and not (trial / "fossda-opensource").is_symlink()
    assert (trial / "loose recording.m4a").is_symlink(), "a loose file is cloned too"

    again = _run(layout, "make", "nb", str(layout["wt"]))
    assert again.returncode == 0
    assert "branch studies: 0 cloned and linked, 3 already in place, 0 skipped" in _summary(again)


def test_make_leaves_a_shared_link_and_convert_replaces_it(layout) -> None:
    trial = layout["wt"] / "trial-runs"
    (trial / "project-ikea").symlink_to(layout["study"])        # the old /new-branch layout

    made = _run(layout, "make", "nb", str(layout["wt"]))
    assert made.returncode == 1, "make must not quietly keep a shared study"
    assert "left project-ikea as it was" in made.stdout
    assert Path(os.readlink(trial / "project-ikea")) == layout["study"]

    converted = _run(layout, "convert", "nb", str(layout["wt"]))
    assert converted.returncode == 0, converted.stdout + converted.stderr
    assert Path(os.readlink(trial / "project-ikea")).parent == _clones(layout)


def test_a_half_made_clone_is_not_taken_for_a_finished_one(layout) -> None:
    partial = _clones(layout) / "project-ikea.partial"
    partial.mkdir(parents=True)
    (partial / "junk").write_text("interrupted", encoding="utf-8")
    assert _run(layout, "make", "nb", str(layout["wt"])).returncode == 0
    clone = _clones(layout) / "project-ikea"
    assert (clone / "p1.mp4").exists() and not (clone / "junk").exists()
    assert not partial.exists()


def test_it_refuses_mains_own_checkout(layout) -> None:
    done = _run(layout, "make", "nb", str(layout["main"].parent))
    assert done.returncode == 1
    assert "main's own checkout" in done.stderr


def test_remove_moves_the_clones_away_and_leaves_main(layout) -> None:
    assert _run(layout, "make", "nb", str(layout["wt"])).returncode == 0
    clones = _clones(layout)
    done = _run(layout, "remove", "nb")
    assert done.returncode == 0, done.stderr
    assert not clones.exists()
    assert (layout["trash"] / clones.name / "project-ikea" / "p1.mp4").exists()
    assert (layout["study"] / "p1.mp4").exists()


def test_a_clone_is_marked_and_a_link_back_into_main_is_refused(layout) -> None:
    from bristlenose.server.db import BRANCH_COPY_MARKER

    other = layout["main"] / "leaky"
    other.mkdir()
    (other / "p1.mp4").symlink_to(layout["study"] / "p1.mp4")         # absolute, into main
    (other / "inner.mp4").symlink_to("p1.mp4")                           # relative, harmless
    tidy = layout["main"] / "tidy"
    tidy.mkdir()
    (tidy / "index.html").write_text("x", encoding="utf-8")
    (tidy / "link.html").symlink_to("index.html")                        # relative, inside

    done = _run(layout, "make", "nb", str(layout["wt"]))

    assert done.returncode == 1
    assert "skipped leaky: its link p1.mp4 leads outside it" in done.stdout
    assert not (layout["wt"] / "trial-runs" / "leaky").exists()
    clones = _clones(layout)
    assert (clones / "tidy" / "link.html").read_text(encoding="utf-8") == "x"
    assert (clones / "tidy" / BRANCH_COPY_MARKER).read_text(encoding="utf-8") == f"{clones / 'tidy'}\n"
    assert (clones / "project-ikea" / BRANCH_COPY_MARKER).is_file()
    assert not (layout["study"] / BRANCH_COPY_MARKER).exists(), "main's study was marked"


def test_a_dead_link_to_main_is_removed_and_others_are_left(layout) -> None:
    trial = layout["wt"] / "trial-runs"
    (trial / "gone-from-main").symlink_to(layout["main"] / "gone-from-main")
    (trial / "elsewhere").symlink_to(layout["main"].parent / "not-main" / "x")
    done = _run(layout, "convert", "nb", str(layout["wt"]))
    assert done.returncode == 0, done.stdout + done.stderr
    assert "removed 1 dead links" in done.stdout
    assert not (trial / "gone-from-main").is_symlink()
    assert (trial / "elsewhere").is_symlink(), "a link that isn't ours to judge was removed"


def test_a_linked_entry_is_skipped_and_its_target_never_marked(layout, tmp_path) -> None:
    """A clone of a link is the link: the branch would write the real study (review, 18 Dec)."""
    from bristlenose.server.db import BRANCH_COPY_MARKER

    real = tmp_path / "Documents" / "real-study"
    (real / "bristlenose-output" / ".bristlenose").mkdir(parents=True)
    (layout["main"] / "linked").symlink_to(real)
    done = _run(layout, "make", "nb", str(layout["wt"]))
    assert done.returncode == 1
    assert "skipped linked: it is a link" in done.stdout
    assert not (real / BRANCH_COPY_MARKER).exists()
    assert not (layout["wt"] / "trial-runs" / "linked").exists()


def test_a_folder_link_out_of_a_study_is_refused(layout, tmp_path) -> None:
    out = tmp_path / "Documents" / "client recordings"
    out.mkdir(parents=True)
    escapes = layout["main"] / "escapes"
    escapes.mkdir()
    (escapes / "media").symlink_to(out)
    done = _run(layout, "make", "nb", str(layout["wt"]))
    assert done.returncode == 1 and "skipped escapes: its link media leads outside it" in done.stdout


def test_a_worktree_whose_trial_runs_is_mains_is_refused(layout) -> None:
    wt = layout["wt"].parent / "linked worktree"
    wt.mkdir()
    (wt / "trial-runs").symlink_to(layout["main"])
    done = _run(layout, "convert", "nb", str(wt))
    assert done.returncode == 1 and "is main's trial-runs itself" in done.stderr
    assert not any(p.name == ".bristlenose-branch-copy" for p in layout["main"].rglob("*"))


def test_nested_studies_are_marked_where_the_upgrade_check_looks(layout) -> None:
    from bristlenose.server.db import _is_branch_copy

    nested = layout["main"] / "speaker-split" / "p3-run" / "bristlenose-output" / ".bristlenose"
    nested.mkdir(parents=True)
    (nested / "bristlenose.db").write_bytes(b"x")
    assert _run(layout, "make", "nb", str(layout["wt"])).returncode == 0
    db = (layout["wt"] / "trial-runs" / "speaker-split" / "p3-run" / "bristlenose-output"
          / ".bristlenose" / "bristlenose.db")
    assert _is_branch_copy(db)
    assert not _is_branch_copy(nested / "bristlenose.db"), "main's nested study counts as a copy"


def test_an_open_nested_database_is_not_cloned(layout) -> None:
    nested = layout["main"] / "busy" / "inner" / "bristlenose-output" / ".bristlenose"
    nested.mkdir(parents=True)
    db = nested / "bristlenose.db"
    db.write_bytes(b"x")
    with db.open("rb"):
        done = _run(layout, "make", "nb", str(layout["wt"]))
    assert done.returncode == 1 and "skipped busy: a database in it is open" in done.stdout
    assert not (_clones(layout) / "busy").exists()


def test_branch_names_that_look_alike_get_their_own_folders(layout) -> None:
    folders = {_clones(layout, b) for b in ("claude/foo", "claude-foo", "Claude-Foo", "claude//foo")}
    assert len(folders) == 4
    assert all(f.parent == layout["clones"] and f.name.startswith("claude-foo-") for f in folders)
