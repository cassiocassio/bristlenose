"""A study that leaves the disk under its server is not rebuilt, empty, at its old path.

Found by hand on 22 Dec 2026: a study was moved to an external drive while its
server ran. The Screens reading job finished the recording it was reading and
wrote its index through ``mkdir(parents=True)``, which recreated the old path;
the reattach then found an output folder there, created a database in it (every
migration), and the Mac app followed its folder reference to that empty study,
reading the real, analysed one as "not analysed" with 0 sessions.

A rename inside one tmp folder stands in for the move off the volume: what the
server sees is the same, a path that no longer leads anywhere. (A move within one
disk is followed by the Mac app, not the server; that is not what is pinned here.)
"""

from __future__ import annotations

import sqlite3
import time
from pathlib import Path

import pytest

from bristlenose.screen_text.engine import FakeEngine
from bristlenose.server.models import Session as SessionModel
from bristlenose.server.models import SourceFile
from tests.test_serve_project_root import _app, _project, _wait
from tests.test_serve_project_root import _client as _polling_client
from tests.test_serve_project_root import fast_watcher as fast_watcher  # noqa: F401

# The watcher polls every 0.05 s here (fast_watcher); this is many polls, enough
# for it to see the folder come back and reattach, which the failing build did.
_SETTLE_S = 1.0


def _session_count(db_file: Path) -> int:
    con = sqlite3.connect(db_file)
    try:
        return con.execute("SELECT COUNT(*) FROM sessions").fetchone()[0]
    finally:
        con.close()


def _give_s1_a_video(app, proj: Path) -> Path:
    video = proj / "s1.mp4"
    video.write_bytes(b"x")
    db = app.state.db_factory()
    try:
        sess = db.query(SessionModel).filter_by(session_id="s1").one()
        sess.duration_seconds = 60.0
        db.add(SourceFile(session_id=sess.id, file_type="video", path=str(video), size_bytes=1))
        db.commit()
    finally:
        db.close()
    return video


# Windows will not move a folder whose database the serve holds open, so the
# study cannot leave under a live serve there.
@pytest.mark.usefixtures("open_files_movable")
class TestAStudyThatLeavesTheDisk:

    def test_the_screens_job_finishing_a_read_does_not_rebuild_the_old_path(
        self, tmp_path: Path, fast_watcher, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """The whole chain: the study leaves mid-read, the read ends, the watcher keeps
        polling. The old path stays absent, and the study where it went keeps its sessions."""
        monkeypatch.setenv("BRISTLENOSE_SCREEN_TEXT", "1")
        proj = _project(tmp_path)
        app = _app(proj, tmp_path)
        _give_s1_a_video(app, proj)
        job = app.state.screen_text
        job.engine = FakeEngine(lambda t: [])
        elsewhere = tmp_path / "Other volume" / proj.name
        elsewhere.parent.mkdir()
        moved = {"done": False}

        def read_while_the_study_leaves(frames, engine, every=4.0):
            # ffmpeg holds the recording open, so the read finishes after the move.
            proj.rename(elsewhere)
            moved["done"] = True
            return {"version": 0, "moments": [], "episodes": []}

        monkeypatch.setattr("bristlenose.screen_text.index.index_frames", read_while_the_study_leaves)
        with _polling_client(app):
            assert _wait(lambda: moved["done"] and not job.running), "the job never read s1"
            time.sleep(_SETTLE_S)
            assert not proj.exists(), (
                "the server rebuilt the study's old path after it left the disk: "
                f"{sorted(str(p.relative_to(proj)) for p in proj.rglob('*'))}"
            )
        assert "s1" not in job.failed, "a study that left is not a recording that failed to read"
        db = elsewhere / "bristlenose-output" / ".bristlenose" / "bristlenose.db"
        assert _session_count(db) > 0

    def test_a_folder_a_stray_writer_made_gets_no_database(
        self, tmp_path: Path, fast_watcher,
    ) -> None:
        """The reattach on its own: whatever recreates the old output folder (an older
        build's writer, anything outside this one), a folder with neither a database nor
        an events log is not a study, and the server does not make it one."""
        proj = _project(tmp_path)
        app = _app(proj, tmp_path)
        with _polling_client(app):
            time.sleep(_SETTLE_S / 4)  # the watcher has read the log
            proj.rename(tmp_path / "elsewhere")
            time.sleep(_SETTLE_S / 4)  # and seen the folder go
            stray = proj / "bristlenose-output" / ".bristlenose" / "intermediate" / "screen-text"
            stray.mkdir(parents=True)
            (stray / "s1.json").write_text("{}", encoding="utf-8")
            time.sleep(_SETTLE_S)
            made = proj / "bristlenose-output" / ".bristlenose" / "bristlenose.db"
            assert not made.exists(), "the reattach built an empty study in a stray folder"


def test_study_folders_are_made_only_below_a_bristlenose_folder_on_disk(tmp_path: Path) -> None:
    from bristlenose.utils.fs import StudyFolderGoneError, make_study_dirs

    dot = tmp_path / "study" / "bristlenose-output" / ".bristlenose"
    for folder in (dot, dot / "intermediate" / "screen-text"):
        with pytest.raises(StudyFolderGoneError):
            make_study_dirs(folder)
    assert not (tmp_path / "study").exists()
    dot.mkdir(parents=True)
    make_study_dirs(dot / "intermediate" / "screen-text")
    make_study_dirs(dot / "intermediate" / "screen-text")  # already there: fine
    assert (dot / "intermediate" / "screen-text").is_dir()
