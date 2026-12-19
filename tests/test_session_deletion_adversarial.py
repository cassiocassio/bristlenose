"""Delete Session, attacked: odd files, repeats, races and studies that won't open.

The happy path and the crash recovery are in ``test_session_deletion.py``; this file
tries to break the delete (an overnight probe, 18 Dec 2026). Scratch studies only, and a
fake Trash: nothing here touches a real study or the real Trash.
"""

from __future__ import annotations

import contextlib
import os
import sqlite3
import stat
import threading
from pathlib import Path

import pytest

from bristlenose import session_deletion as sd
from tests.test_session_deletion import (
    CANARY,
    _build_study,
    _client,
    _db,
    _fake_trash,
    _files_holding,
)


@pytest.fixture()
def study(tmp_path: Path):
    """The three-session study of ``test_session_deletion.py``, imported, with a fake Trash."""
    from bristlenose.server.importer import import_project
    from bristlenose.server.models import Quote, QuoteState

    project, sid_of = _build_study(tmp_path)
    engine, factory = _db(project)
    db = factory()
    try:
        import_project(db, project)
        # The researcher's work on the session to be deleted: a row that points at its quote.
        beta_q = db.query(Quote).filter_by(session_id=sid_of["beta.vtt"]).first()
        db.add(QuoteState(quote_id=beta_q.id, is_starred=True))
        db.commit()
    finally:
        db.close()
        engine.dispose()
    yield project, sid_of, tmp_path / "Trash"


def _db_file(project: Path) -> Path:
    return project / "bristlenose-output" / ".bristlenose" / "bristlenose.db"


def _fk_violations(project: Path) -> list[tuple]:
    con = sqlite3.connect(_db_file(project))
    try:
        return con.execute("PRAGMA foreign_key_check").fetchall()
    finally:
        con.close()


def _delete(project: Path, sid: str, trash_dir: Path, **kw) -> sd.Outcome:
    return sd.delete(project, sid, sd.prepare(project, sid).digest,
                     trash=_fake_trash(trash_dir), **kw)


# ── repeats and races ──────────────────────────────────────────────────


def test_the_same_session_twice_is_refused_the_second_time(study) -> None:
    project, sid_of, trash_dir = study
    beta = sid_of["beta.vtt"]
    digest = sd.prepare(project, beta).digest
    sd.delete(project, beta, digest, trash=_fake_trash(trash_dir))
    with pytest.raises(sd.DeletionRefusedError) as e:
        sd.delete(project, beta, digest, trash=_fake_trash(trash_dir))
    assert e.value.code == sd.REFUSE_UNKNOWN


def test_two_deletes_at_once_one_wins_and_the_other_is_refused(study, monkeypatch) -> None:
    project, sid_of, trash_dir = study
    monkeypatch.setattr(sd, "has_system_trash", lambda: True)
    monkeypatch.setattr(sd, "system_trash", _fake_trash(trash_dir))
    beta = sid_of["beta.vtt"]
    with _client(project) as client:
        digest = client.get(f"/api/projects/1/sessions/{beta}/deletion").json()["digest"]
        codes: list[int] = []
        go = threading.Barrier(2)

        def post() -> None:
            go.wait()
            r = client.post(f"/api/projects/1/sessions/{beta}/delete", json={"digest": digest})
            codes.append(r.status_code)

        threads = [threading.Thread(target=post) for _ in range(2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
    assert sorted(codes) == [200, 409]
    assert _fk_violations(project) == []
    assert _files_holding(project, CANARY) == []


def test_two_different_sessions_at_once_both_go(study, monkeypatch) -> None:
    project, sid_of, trash_dir = study
    monkeypatch.setattr(sd, "has_system_trash", lambda: True)
    monkeypatch.setattr(sd, "system_trash", _fake_trash(trash_dir))
    alpha, beta = sid_of["alpha.vtt"], sid_of["beta.vtt"]
    with _client(project) as client:
        digests = {s: client.get(f"/api/projects/1/sessions/{s}/deletion").json()["digest"]
                   for s in (alpha, beta)}
        codes: dict[str, int] = {}
        go = threading.Barrier(2)

        def post(sid: str) -> None:
            go.wait()
            r = client.post(f"/api/projects/1/sessions/{sid}/delete",
                            json={"digest": digests[sid]})
            codes[sid] = r.status_code

        threads = [threading.Thread(target=post, args=(s,)) for s in (alpha, beta)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        left = {s["session_id"] for s in client.get("/api/projects/1/sessions").json()["sessions"]}
    # The second may be refused as changed (the first rewrote the registry), never half done.
    assert codes[alpha] == 200 or codes[beta] == 200
    for sid, code in codes.items():
        assert (sid in left) == (code != 200)
    assert _fk_violations(project) == []


# ── odd source files ───────────────────────────────────────────────────


def test_a_session_whose_file_is_already_gone_still_goes(study) -> None:
    project, sid_of, trash_dir = study
    beta = sid_of["beta.vtt"]
    (project / "beta.vtt").unlink()
    preview = sd.prepare(project, beta)
    assert preview.refusal is None
    outcome = sd.delete(project, beta, preview.digest, trash=_fake_trash(trash_dir))
    assert outcome.trashed == [] and outcome.binned == []
    assert beta not in sd.known_sessions(project / "bristlenose-output")
    assert _files_holding(project, CANARY) == []


def test_a_symlinked_file_trashes_the_link_and_leaves_its_target(study, tmp_path) -> None:
    project, sid_of, trash_dir = study
    beta = sid_of["beta.vtt"]
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    target = elsewhere / "beta.vtt"
    (project / "beta.vtt").replace(target)
    (project / "beta.vtt").symlink_to(target)
    preview = sd.prepare(project, beta)
    assert [f.rel for f in preview.files] == ["beta.vtt"]
    sd.delete(project, beta, preview.digest, trash=_fake_trash(trash_dir))
    assert not (project / "beta.vtt").is_symlink()
    assert target.is_file()  # outside the study: the researcher's, not ours to move


def test_a_read_only_file_still_moves(study) -> None:
    project, sid_of, trash_dir = study
    beta = sid_of["beta.vtt"]
    (project / "beta.vtt").chmod(stat.S_IRUSR)
    _delete(project, beta, trash_dir)
    assert (trash_dir / "beta.vtt").exists()


def test_a_read_only_folder_moves_nothing_and_deletes_nothing(study, tmp_path) -> None:
    project, sid_of, trash_dir = study
    beta = sid_of["beta.vtt"]
    sub = project / "locked"
    sub.mkdir()
    (project / "beta.vtt").replace(sub / "beta.vtt")
    preview = sd.prepare(project, beta)
    if [f.rel for f in preview.files] != ["locked/beta.vtt"]:
        pytest.skip("ingest did not keep the session's id across the move")
    sub.chmod(stat.S_IRUSR | stat.S_IXUSR)
    try:
        with pytest.raises(sd.DeletionFailedError) as e:
            sd.delete(project, beta, preview.digest, trash=_fake_trash(trash_dir))
        assert not e.value.stranded
        assert (sub / "beta.vtt").exists()
        assert beta in sd.known_sessions(project / "bristlenose-output")
    finally:
        sub.chmod(stat.S_IRWXU)


@pytest.mark.parametrize("name", [
    "Ünïcødé interview.vtt", "it's “quoted”.vtt", "\U0001f9d7 climb.vtt", "日本語.vtt",
])
def test_an_odd_file_name_goes_and_comes_back_by_name(study, name) -> None:
    project, sid_of, trash_dir = study
    beta = sid_of["beta.vtt"]
    (project / "beta.vtt").replace(project / name)
    preview = sd.prepare(project, beta)
    if [f.rel for f in preview.files] != [name]:
        pytest.skip("ingest did not keep the session's id across the rename")
    outcome = sd.delete(project, beta, preview.digest, trash=_fake_trash(trash_dir))
    assert outcome.trashed == [name]
    assert (trash_dir / name).exists()


# ── busy refusals ──────────────────────────────────────────────────────


@pytest.mark.parametrize("kind", ["autocode", "signals"])
def test_route_refuses_while_any_paid_pass_works(study, kind) -> None:
    from bristlenose.server import busy

    project, sid_of, _ = study
    beta = sid_of["beta.vtt"]
    with _client(project) as client:
        digest = client.get(f"/api/projects/1/sessions/{beta}/deletion").json()["digest"]
        with busy.working(kind):
            shown = client.get(f"/api/projects/1/sessions/{beta}/deletion").json()
            r = client.post(f"/api/projects/1/sessions/{beta}/delete", json={"digest": digest})
    assert shown["refusal"] == sd.REFUSE_BUSY
    assert r.status_code == 409 and r.json()["detail"] == sd.REFUSE_BUSY
    assert (project / "beta.vtt").exists()


# ── what is left behind ────────────────────────────────────────────────


def test_no_row_points_at_a_deleted_quote_or_session(study) -> None:
    project, sid_of, trash_dir = study
    _delete(project, sid_of["beta.vtt"], trash_dir)
    assert _fk_violations(project) == []
    _delete(project, sid_of["alpha.vtt"], trash_dir)
    _delete(project, sid_of["gamma.vtt"], trash_dir)
    assert _fk_violations(project) == []


def test_a_re_added_file_comes_back_as_a_new_session(study) -> None:
    from bristlenose.session_registry import SessionRegistry
    from bristlenose.stages.s01_ingest import ingest

    project, sid_of, trash_dir = study
    beta = sid_of["beta.vtt"]
    _delete(project, beta, trash_dir)
    (trash_dir / "beta.vtt").replace(project / "beta.vtt")
    out = project / "bristlenose-output"
    sessions = SessionRegistry.load(out).apply(ingest(project), project)
    back = next(s for s in sessions if s.files[0].path.name == "beta.vtt")
    assert back.session_id != beta  # a new session, never the deleted one revived


def test_pre_upgrade_copies_go_with_the_session(study) -> None:
    from bristlenose.server.study_format import backup_path, record_path

    project, sid_of, trash_dir = study
    copy = backup_path(_db_file(project), "0001_old")
    copy.write_bytes(_db_file(project).read_bytes())
    record_path(copy).write_text("{}", encoding="utf-8")
    _delete(project, sid_of["beta.vtt"], trash_dir)
    assert not copy.exists() and not record_path(copy).exists()


def test_pre_upgrade_copies_go_with_the_last_session(study) -> None:
    from bristlenose.server.study_format import backup_path

    project, sid_of, trash_dir = study
    copy = backup_path(_db_file(project), "0001_old")
    copy.write_bytes(_db_file(project).read_bytes())
    for sid in sorted(sid_of.values()):
        _delete(project, sid, trash_dir)
    assert not copy.exists()


# ── a database that will not open ─────────────────────────────────────


def test_a_damaged_database_refuses_before_any_file_moves(study) -> None:
    """The CLI opens the database itself; its refusal must come before the files move.

    Found 18 Dec 2026: the file went to the Trash, the outputs were purged, and then the
    database refused, leaving the rows and a journal that every later start retried.
    """
    from bristlenose.server.study_format import NotAStudyError

    project, sid_of, trash_dir = study
    beta = sid_of["beta.vtt"]
    preview = sd.prepare(project, beta)
    db = _db_file(project)
    for side in (db.with_name(db.name + "-wal"), db.with_name(db.name + "-shm")):
        side.unlink(missing_ok=True)
    db.write_bytes(b"SQLite format 3\x00" + os.urandom(4096))
    inter = project / "bristlenose-output" / ".bristlenose" / "intermediate"
    quotes_before = (inter / "extracted_quotes.json").read_bytes()
    with pytest.raises(NotAStudyError):
        sd.delete(project, beta, preview.digest, trash=_fake_trash(trash_dir))
    assert (project / "beta.vtt").exists()
    assert not (trash_dir / "beta.vtt").exists()
    assert (inter / "extracted_quotes.json").read_bytes() == quotes_before
    assert not (project / "bristlenose-output" / ".bristlenose" / sd.JOURNAL_NAME).exists()


def test_the_cli_says_the_database_sentence_and_moves_nothing(study, monkeypatch) -> None:
    from typer.testing import CliRunner

    from bristlenose.cli import app

    project, sid_of, trash_dir = study
    monkeypatch.setattr(sd, "has_system_trash", lambda: True)
    monkeypatch.setattr(sd, "system_trash", _fake_trash(trash_dir))
    db = _db_file(project)
    real_prepare = sd.prepare

    def damage_then_prepare(*a, **k):
        preview = real_prepare(*a, **k)
        for side in (db.with_name(db.name + "-wal"), db.with_name(db.name + "-shm")):
            side.unlink(missing_ok=True)
        db.write_bytes(b"SQLite format 3\x00" + os.urandom(4096))
        return preview

    # Damaged after the CLI's start-up checks, which is when only the delete itself can notice.
    monkeypatch.setattr(sd, "prepare", damage_then_prepare)
    r = CliRunner().invoke(app, ["delete-session", str(project), sid_of["beta.vtt"], "--yes"])
    assert r.exit_code == 2, r.output
    assert "can't read this study's database" in r.output
    assert "Traceback" not in r.output
    assert (project / "beta.vtt").exists()


def test_route_refuses_while_an_analysis_runs(study, monkeypatch) -> None:
    """The run itself is read by ``run_condition`` (its own tests); here, that the delete heeds it."""
    project, sid_of, _ = study
    beta = sid_of["beta.vtt"]
    with _client(project) as client:
        digest = client.get(f"/api/projects/1/sessions/{beta}/deletion").json()["digest"]
        monkeypatch.setattr(sd, "_run_in_progress", lambda output_dir: True)
        shown = client.get(f"/api/projects/1/sessions/{beta}/deletion").json()
        r = client.post(f"/api/projects/1/sessions/{beta}/delete", json={"digest": digest})
    assert shown["refusal"] == sd.REFUSE_RUNNING
    assert r.status_code == 409 and r.json()["detail"] == sd.REFUSE_RUNNING
    assert (project / "beta.vtt").exists()


def test_an_unreadable_run_condition_refuses_as_running(study, monkeypatch) -> None:
    import bristlenose.run_condition as rc

    project, sid_of, _ = study

    def broken(*a, **k):
        raise ValueError("garbled events")

    monkeypatch.setattr(rc, "read_condition", broken)
    assert sd.prepare(project, sid_of["beta.vtt"]).refusal == sd.REFUSE_RUNNING


# ── a delete and a paid pass that start together ──────────────────────


def test_a_paid_pass_waits_for_a_delete_in_flight() -> None:
    """A pass that started during a delete reads the study only once the delete is done.

    Found 18 Dec 2026: an AutoCode or Signals pass started while a delete purged would read
    the deleted session's quotes, and could send them to the model.
    """
    import asyncio
    import time

    from bristlenose.server import busy

    events: list[str] = []

    @busy.tracked("autocode")
    async def paid_pass() -> None:
        events.append("pass reads the study")

    release = threading.Event()

    def deleting() -> None:
        with busy.working("delete"):
            events.append("delete begins")
            release.wait(5)
            events.append("delete ends")

    t = threading.Thread(target=deleting)
    t.start()
    while "delete begins" not in events:
        time.sleep(0.01)
    threading.Timer(0.3, release.set).start()
    asyncio.run(paid_pass())
    t.join()
    assert events == ["delete begins", "delete ends", "pass reads the study"]


def test_the_delete_marks_itself_before_it_reads_what_else_is_busy(study, monkeypatch) -> None:
    """Both sides mark, then look: a pass that starts in between is seen by one of them."""
    from bristlenose.server import busy

    project, sid_of, trash_dir = study
    monkeypatch.setattr(sd, "has_system_trash", lambda: True)
    monkeypatch.setattr(sd, "system_trash", _fake_trash(trash_dir))
    seen: list[bool] = []
    real = busy.active_kinds

    def watching() -> list[str]:
        seen.append("delete" in real())
        return real()

    beta = sid_of["beta.vtt"]
    with _client(project) as client:
        digest = client.get(f"/api/projects/1/sessions/{beta}/deletion").json()["digest"]
        monkeypatch.setattr(busy, "active_kinds", watching)
        r = client.post(f"/api/projects/1/sessions/{beta}/delete", json={"digest": digest})
    assert r.status_code == 200, r.text
    assert seen and all(seen)


# ── a run that starts while the serve deletes ─────────────────────────


def _live_journal(project: Path, pid: int, start_time: str | None) -> Path:
    import json

    path = project / "bristlenose-output" / ".bristlenose" / sd.JOURNAL_NAME
    path.write_text(json.dumps({
        "version": sd.JOURNAL_VERSION, "session_id": "s2", "state": "moving",
        "moves": [], "pid": pid, "start_time": start_time,
    }), encoding="utf-8")
    return path


def test_a_run_leaves_a_live_delete_alone(study) -> None:
    """A run's start-up clean-up must not undo or repeat a delete another process is making."""
    import subprocess
    import sys

    from bristlenose.run_lifecycle import _ps_start_time

    project, _, _ = study
    owner = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    try:
        start = _ps_start_time(owner.pid)
        if start is None:
            pytest.skip("this platform can't read a process's start time")
        journal = _live_journal(project, owner.pid, start)
        with pytest.raises(sd.DeleteInProgressError):
            sd.finish_unfinished(project, wait_for_owner=0.2)
        assert journal.exists()
    finally:
        owner.kill()
        owner.wait()


def test_a_dead_owners_journal_is_finished(study) -> None:
    import subprocess
    import sys

    from bristlenose.run_lifecycle import _ps_start_time

    project, _, _ = study
    owner = subprocess.Popen([sys.executable, "-c", "pass"])
    start = _ps_start_time(owner.pid) or "gone"
    owner.wait()
    journal = _live_journal(project, owner.pid, start)
    assert sd.finish_unfinished(project, wait_for_owner=0.2) == "moved_back"
    assert not journal.exists()


def test_the_delete_names_its_owner_in_the_journal(study, monkeypatch) -> None:
    project, sid_of, trash_dir = study
    beta = sid_of["beta.vtt"]
    seen: list[dict] = []
    real = sd._write_journal

    def spy(output_dir, data):
        seen.append(dict(data))
        real(output_dir, data)

    monkeypatch.setattr(sd, "_write_journal", spy)
    _delete(project, beta, trash_dir)
    assert seen and all(d.get("pid") == os.getpid() for d in seen)


class _TouchedError(Exception):
    pass


def _entry_points():
    from bristlenose.server.autocode import reapply_to_new_quotes, run_autocode_job
    from bristlenose.server.elaboration import generate_elaborations

    class _Db:
        """Any use of the study's database is the pass reading it."""

        def __getattr__(self, name):
            raise _TouchedError(name)

    def factory():
        raise _TouchedError("db_factory")

    return [
        ("run_autocode_job", lambda: run_autocode_job(factory, 1, "garrett", None)),
        ("reapply_to_new_quotes", lambda: reapply_to_new_quotes(factory, 1, "garrett", None)),
        ("generate_elaborations",
         lambda: generate_elaborations([object()], "garrett", None, _Db(), 1)),
    ]


@pytest.mark.parametrize("name", ["run_autocode_job", "reapply_to_new_quotes",
                                  "generate_elaborations"])
def test_each_paid_entry_point_reads_nothing_until_a_delete_ends(name, monkeypatch) -> None:
    """The callers, not only the helper: each real paid pass waits for the delete first."""
    import asyncio
    import time

    from bristlenose.server import busy

    monkeypatch.setattr(busy, "DELETE_WAIT_SECONDS", 10.0)
    start = dict(_entry_points())[name]
    events: list[str] = []
    release = threading.Event()

    def deleting() -> None:
        with busy.working("delete"):
            events.append("delete begins")
            release.wait(5)
            events.append("delete ends")

    async def run() -> None:
        try:
            await start()
        except Exception:  # _TouchedError, or whatever a pass raises once it reads the study
            pass
        events.append("pass read the study")

    t = threading.Thread(target=deleting)
    t.start()
    while "delete begins" not in events:
        time.sleep(0.01)
    threading.Timer(0.3, release.set).start()
    asyncio.run(run())
    t.join()
    assert events == ["delete begins", "delete ends", "pass read the study"]


@pytest.mark.parametrize("path", [
    "/api/projects/1/signals/codebooks?elaborate=true",
    "/api/projects/1/signals/elaborations",
])
def test_signals_routes_read_no_card_until_a_delete_ends(study, monkeypatch, path) -> None:
    """The route, not only ``generate_elaborations``: the cards are read before it runs.

    Found 18 Dec 2026: the Signals routes built the card list (the deleted session's
    quotes included) before the pass waited, so the wait came too late.
    """
    import time

    from bristlenose.server import busy
    from bristlenose.server.routes import signals as signals_route

    project, _, _ = study
    events: list[str] = []
    real_check = signals_route._check_project

    def watching(db, project_id):
        events.append("route reads the study")
        return real_check(db, project_id)

    release = threading.Event()

    def deleting() -> None:
        with busy.working("delete"):
            events.append("delete begins")
            release.wait(5)
            events.append("delete ends")

    with _client(project) as client:
        monkeypatch.setattr(signals_route, "_check_project", watching)
        t = threading.Thread(target=deleting)
        t.start()
        while "delete begins" not in events:
            time.sleep(0.01)
        threading.Timer(0.3, release.set).start()
        r = client.get(path)
        t.join()
    assert r.status_code == 200, r.text
    assert events[:3] == ["delete begins", "delete ends", "route reads the study"]


def test_a_job_whose_database_will_not_open_leaves_no_first_apply_behind() -> None:
    """Found by review, 19 Dec 2026: the first-apply count was raised before the database
    opened, so a factory that raised left it raised for ever, and later accepts read as a
    first apply still coding (409)."""
    import asyncio

    from bristlenose.server import autocode

    def factory():
        raise _TouchedError("db_factory")

    before = dict(autocode._FIRST_APPLY_CODING)
    with pytest.raises(_TouchedError):
        asyncio.run(autocode.run_autocode_job(factory, 7, "garrett", None))
    assert autocode._FIRST_APPLY_CODING == before
    assert not autocode.first_apply_ending(7, "garrett")


def test_a_signals_snapshot_is_stored_inside_its_busy_mark(monkeypatch) -> None:
    """Found by review, 19 Dec 2026: the build released "signals" on return and the store
    came after, so a delete starting between them saw nothing busy and the stored
    snapshot kept the deleted session's quotes."""
    import asyncio
    from types import SimpleNamespace

    from bristlenose.server import busy
    from bristlenose.server.routes import signals as signals_route

    async def built(*a, **k):
        return SimpleNamespace(model_dump=lambda mode: {"codebooks": []})

    seen: list[list[str]] = []
    monkeypatch.setattr(signals_route, "_build_codebook_analysis", built)
    monkeypatch.setattr(signals_route, "store_completed_snapshot",
                        lambda *a, **k: seen.append(busy.active_kinds()))
    db = SimpleNamespace(commit=lambda: seen.append(busy.active_kinds()))
    asyncio.run(signals_route.materialise_completed_signal_snapshot(db, 1, source="test"))
    assert len(seen) == 2 and all("signals" in kinds for kinds in seen)



def test_a_signals_snapshot_is_built_only_after_a_delete_ends(monkeypatch) -> None:
    """The wait, not only the mark: a delete in flight holds the build off until it ends.

    Found by review, 19 Dec 2026: the mark test above never started a delete, so it
    stayed green with the wait removed.
    """
    import asyncio
    import time
    from types import SimpleNamespace

    from bristlenose.server import busy
    from bristlenose.server.routes import signals as signals_route

    events: list[str] = []

    async def built(*a, **k):
        events.append("snapshot built")
        return SimpleNamespace(model_dump=lambda mode: {"codebooks": []})

    monkeypatch.setattr(signals_route, "_build_codebook_analysis", built)
    monkeypatch.setattr(signals_route, "store_completed_snapshot", lambda *a, **k: None)
    release = threading.Event()

    def deleting() -> None:
        with busy.working("delete"):
            events.append("delete begins")
            release.wait(5)
            events.append("delete ends")

    t = threading.Thread(target=deleting)
    t.start()
    while "delete begins" not in events:
        time.sleep(0.01)
    threading.Timer(0.3, release.set).start()
    db = SimpleNamespace(commit=lambda: None)
    asyncio.run(signals_route.materialise_completed_signal_snapshot(db, 1, source="test"))
    t.join()
    assert events == ["delete begins", "delete ends", "snapshot built"]

# ── a delete that outlasts the wait (found by review, 19 Dec 2026) ─────


@contextlib.contextmanager
def _a_delete_that_never_ends():
    from bristlenose.server import busy

    release = threading.Event()
    started = threading.Event()

    def deleting() -> None:
        with busy.working("delete"):
            started.set()
            release.wait(10)

    t = threading.Thread(target=deleting)
    t.start()
    started.wait(5)
    try:
        yield
    finally:
        release.set()
        t.join()


def test_the_wait_raises_when_a_delete_outlasts_it(monkeypatch) -> None:
    import asyncio

    from bristlenose.server import busy

    monkeypatch.setattr(busy, "DELETE_WAIT_SECONDS", 0.2)
    with _a_delete_that_never_ends(), pytest.raises(busy.DeleteStillRunningError):
        asyncio.run(busy.wait_for_deletes())


def _job(project: Path, status: str, applied: bool):
    from datetime import datetime, timezone

    from bristlenose.server.models import AutoCodeJob

    engine, factory = _db(project)
    db = factory()
    db.add(AutoCodeJob(project_id=1, framework_id="garrett", status=status,
                       completed_at=datetime.now(timezone.utc) if applied else None))
    db.commit()
    db.close()
    return engine, factory


def _status(factory) -> str:
    from bristlenose.server.models import AutoCodeJob

    db = factory()
    try:
        return db.query(AutoCodeJob).filter_by(project_id=1, framework_id="garrett").one().status
    finally:
        db.close()


def test_a_first_apply_fails_its_job_when_a_delete_outlasts_the_wait(study, monkeypatch) -> None:
    import asyncio

    from bristlenose.server import autocode, busy, speaker_slots

    project, _, _ = study
    monkeypatch.setattr(busy, "DELETE_WAIT_SECONDS", 0.2)
    engine, factory = _job(project, "pending", applied=False)
    read: list[int] = []
    monkeypatch.setattr(speaker_slots, "analysis_quotes", lambda *a, **k: read.append(1) or [])
    try:
        with _a_delete_that_never_ends():
            asyncio.run(autocode.run_autocode_job(factory, 1, "garrett", None))
        assert _status(factory) == "failed"
        assert not read
    finally:
        engine.dispose()


def test_a_catch_up_fails_its_job_when_a_delete_outlasts_the_wait(study, monkeypatch) -> None:
    import asyncio
    from types import SimpleNamespace

    from bristlenose.server import autocode, busy

    project, _, _ = study
    monkeypatch.setattr(busy, "DELETE_WAIT_SECONDS", 0.2)
    engine, factory = _job(project, "running", applied=True)
    monkeypatch.setattr(autocode, "owed_quotes", lambda *a, **k: pytest.fail("read the quotes"))
    try:
        with _a_delete_that_never_ends():
            n = asyncio.run(autocode.reapply_to_new_quotes(
                factory, 1, "garrett", SimpleNamespace(llm_provider="anthropic"),
                track_status=True,
            ))
        assert n == 0
        assert _status(factory) == "failed"
    finally:
        engine.dispose()


def test_signals_elaboration_raises_when_a_delete_outlasts_the_wait(monkeypatch) -> None:
    import asyncio

    from bristlenose.server import busy
    from bristlenose.server.elaboration import generate_elaborations

    monkeypatch.setattr(busy, "DELETE_WAIT_SECONDS", 0.2)

    class _Db:
        def __getattr__(self, name):
            raise _TouchedError(name)

    with _a_delete_that_never_ends(), pytest.raises(busy.DeleteStillRunningError):
        asyncio.run(generate_elaborations([object()], "garrett", None, _Db(), 1))


def test_a_serve_start_does_not_import_over_a_live_delete(study, monkeypatch) -> None:
    from bristlenose.server import app as app_module
    from bristlenose.server import importer

    project, _, _ = study

    def live(*a, **k):
        raise sd.DeleteInProgressError("live")

    monkeypatch.setattr(sd, "finish_unfinished", live)
    monkeypatch.setattr(importer, "import_project", lambda *a, **k: pytest.fail("imported"))
    engine, factory = _db(project)
    try:
        assert app_module._import_on_startup(factory, project) is False
    finally:
        engine.dispose()


# ── who owns a journal, and who may finish it (found by review, 19 Dec 2026) ──


def _journal(project: Path) -> Path:
    return project / "bristlenose-output" / ".bristlenose" / sd.JOURNAL_NAME


def test_a_purge_that_fails_leaves_a_journal_another_start_may_finish(study, monkeypatch) -> None:
    import json

    project, sid_of, trash_dir = study

    def broken(*a, **k):
        raise OSError("disk went away")

    monkeypatch.setattr(sd, "purge_outputs", broken)
    with pytest.raises(OSError):
        _delete(project, sid_of["beta.vtt"], trash_dir)
    data = json.loads(_journal(project).read_text(encoding="utf-8"))
    assert data["state"] == "purging"
    assert "pid" not in data and "start_time" not in data


def test_a_delete_whose_files_cannot_go_back_leaves_its_journal_unowned(study, monkeypatch) -> None:
    import json

    project, sid_of, trash_dir = study
    monkeypatch.setattr(sd, "_move_one", lambda *a, **k: (_ for _ in ()).throw(OSError("no")))
    monkeypatch.setattr(sd, "_undo_moves", lambda moves: ["beta.vtt"])
    with pytest.raises(sd.DeletionFailedError):
        _delete(project, sid_of["beta.vtt"], trash_dir)
    data = json.loads(_journal(project).read_text(encoding="utf-8"))
    assert "pid" not in data


def test_the_journal_records_its_process_start_time(study, monkeypatch) -> None:
    from bristlenose.run_lifecycle import _ps_start_time

    project, sid_of, trash_dir = study
    seen: list[dict] = []
    real = sd._write_journal

    def spy(output_dir, data):
        seen.append(dict(data))
        real(output_dir, data)

    monkeypatch.setattr(sd, "_write_journal", spy)
    _delete(project, sid_of["beta.vtt"], trash_dir)
    expected = _ps_start_time(os.getpid())
    assert expected is not None
    assert seen and all(d.get("start_time") == expected for d in seen)


def _dead_journal(project: Path) -> Path:
    import json

    path = _journal(project)
    path.write_text(json.dumps({
        "version": sd.JOURNAL_VERSION, "session_id": "s2", "state": "moving", "moves": [],
    }), encoding="utf-8")
    return path


def test_a_journal_another_live_process_is_finishing_is_left_alone(study) -> None:
    import json
    import subprocess
    import sys

    from bristlenose.run_lifecycle import _ps_start_time

    project, _, _ = study
    journal = _dead_journal(project)
    owner = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    try:
        start = _ps_start_time(owner.pid)
        if start is None:
            pytest.skip("this platform can't read a process's start time")
        claim = journal.with_name(journal.name + ".claim")
        claim.write_text(json.dumps({"pid": owner.pid, "start_time": start}), encoding="utf-8")
        with pytest.raises(sd.DeleteInProgressError):
            sd.finish_unfinished(project, wait_for_owner=0.2)
        assert journal.exists() and claim.exists()
    finally:
        owner.kill()
        owner.wait()


def test_a_claim_a_dead_process_left_is_broken_and_released(study) -> None:
    import json

    project, _, _ = study
    journal = _dead_journal(project)
    claim = journal.with_name(journal.name + ".claim")
    claim.write_text(json.dumps({"pid": 999_999, "start_time": "never"}), encoding="utf-8")
    assert sd.finish_unfinished(project, wait_for_owner=0.2) == "moved_back"
    assert not journal.exists() and not claim.exists()
    assert not list(journal.parent.glob(journal.name + ".claim*"))


def test_a_recovery_never_removes_a_journal_written_while_it_worked(study, monkeypatch) -> None:
    """The second recovery's unlink used to take whatever journal was there by then."""
    import json

    project, _, _ = study
    path = _journal(project)
    path.write_text(json.dumps({
        "version": sd.JOURNAL_VERSION, "session_id": "s2", "state": "purging", "moves": [],
    }), encoding="utf-8")
    newer = {"version": sd.JOURNAL_VERSION, "session_id": "s3", "state": "moving", "moves": []}
    real = sd.purge_outputs

    def a_new_delete_starts(output_dir, sid):
        real(output_dir, sid)
        path.write_text(json.dumps(newer), encoding="utf-8")

    monkeypatch.setattr(sd, "purge_outputs", a_new_delete_starts)
    sd.finish_unfinished(project, wait_for_owner=0.2)
    assert json.loads(path.read_text(encoding="utf-8")) == newer


def test_the_preview_does_not_recover_while_a_pass_is_busy(study) -> None:
    from bristlenose.server import busy

    project, sid_of, _ = study
    beta = sid_of["beta.vtt"]
    with _client(project) as client:
        journal = _dead_journal(project)  # after the start, which would finish it
        with busy.working("autocode"):
            shown = client.get(f"/api/projects/1/sessions/{beta}/deletion").json()
        assert journal.exists()
        # Nothing busy: the same preview finishes it, as before.
        again = client.get(f"/api/projects/1/sessions/{beta}/deletion").json()
    assert not journal.exists()
    assert again["refusal"] is None
    assert shown["refusal"] == sd.REFUSE_UNFINISHED


def test_a_study_another_build_upgraded_refuses_before_any_file_moves(study, monkeypatch) -> None:
    """Found by review, 19 Dec 2026: the commit guard refused only after the files moved and
    the outputs were purged."""
    from bristlenose.server import db as db_module

    project, sid_of, trash_dir = study
    monkeypatch.setattr(sd, "has_system_trash", lambda: True)
    monkeypatch.setattr(sd, "system_trash", _fake_trash(trash_dir))
    inter = project / "bristlenose-output" / ".bristlenose" / "intermediate"
    before = _files_holding(inter, CANARY)
    beta = sid_of["beta.vtt"]
    with _client(project) as client:
        digest = client.get(f"/api/projects/1/sessions/{beta}/deletion").json()["digest"]
        monkeypatch.setattr(db_module, "_shipped", lambda: frozenset())  # another build's head
        r = client.post(f"/api/projects/1/sessions/{beta}/delete", json={"digest": digest})
    assert r.status_code == 409, r.text
    assert (project / "beta.vtt").exists()
    assert not trash_dir.exists() or not any(trash_dir.iterdir())
    assert _files_holding(inter, CANARY) == before
    assert not _journal(project).exists()


# ── a run and a delete that start together (found by review, 19 Dec 2026) ──


def _nothing_moved(project: Path, trash_dir: Path) -> None:
    assert (project / "beta.vtt").exists()
    assert not trash_dir.exists() or not any(trash_dir.iterdir())
    assert not _journal(project).exists()


def test_a_delete_refuses_while_a_run_is_starting(study, monkeypatch) -> None:
    project, sid_of, trash_dir = study
    release = sd.hold_for_run(project)
    try:
        with pytest.raises(sd.DeletionRefusedError) as e:
            _delete(project, sid_of["beta.vtt"], trash_dir)
    finally:
        release()
    assert str(e.value) == sd.REFUSE_RUNNING
    _nothing_moved(project, trash_dir)
    _delete(project, sid_of["beta.vtt"], trash_dir)  # released: the delete goes ahead


def test_a_delete_looks_for_a_run_again_after_it_has_marked_itself(study, monkeypatch) -> None:
    """A run that published "running" between the preview and the claim is seen."""
    project, sid_of, trash_dir = study
    # The helper's preview and the delete's own prepare see no run; the look after the
    # claim does.
    answers = iter([False, False])
    monkeypatch.setattr(sd, "_run_in_progress", lambda output_dir: next(answers, True))
    with pytest.raises(sd.DeletionRefusedError) as e:
        _delete(project, sid_of["beta.vtt"], trash_dir)
    assert str(e.value) == sd.REFUSE_RUNNING
    _nothing_moved(project, trash_dir)
    claim = _journal(project).with_name(sd.JOURNAL_NAME + ".claim")
    assert not claim.exists()


def _held_by(project: Path, kind: str):
    import json
    import subprocess
    import sys

    from bristlenose.run_lifecycle import _ps_start_time

    owner = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    start = _ps_start_time(owner.pid)
    if start is None:
        owner.kill()
        owner.wait()
        pytest.skip("this platform can't read a process's start time")
    claim = _journal(project).with_name(sd.JOURNAL_NAME + ".claim")
    claim.write_text(json.dumps({"pid": owner.pid, "start_time": start, "kind": kind}),
                     encoding="utf-8")
    return owner, claim


def test_a_run_refuses_while_another_process_deletes(study) -> None:
    project, _, _ = study
    owner, claim = _held_by(project, "delete")
    try:
        with pytest.raises(sd.DeleteInProgressError):
            sd.hold_for_run(project, wait_for_delete=0.2)
        assert claim.exists()
    finally:
        owner.kill()
        owner.wait()


def test_a_second_run_is_left_to_the_run_lifecycle(study) -> None:
    project, _, _ = study
    owner, claim = _held_by(project, "run")
    try:
        sd.hold_for_run(project, wait_for_delete=0.2)()  # neither refused nor waited
        assert claim.exists()
    finally:
        owner.kill()
        owner.wait()


def test_a_clean_run_holds_off_a_delete_until_it_is_running(study, monkeypatch) -> None:
    """The caller: `run --clean` holds the claim across the stash, lets it go once running."""
    from typer.testing import CliRunner

    from bristlenose.cli import app
    from bristlenose.utils import output_backup
    from tests.test_cli_output_backup_wiring import _Result, _seed_report

    project, sid_of, trash_dir = study
    for target, value in [
        ("bristlenose.cli._print_header", lambda *a, **k: None),
        ("bristlenose.cli._build_estimator", lambda *a, **k: (None, None)),
        ("bristlenose.config._populate_keys_from_keychain", lambda s: s),
        ("bristlenose.cli._maybe_guide_provider_setup", lambda s: None),
        ("bristlenose.cli._maybe_auto_doctor", lambda s, c: True),
        ("bristlenose.preflight.api_key.preflight_api_key", lambda **kw: None),
        ("bristlenose.cli._refuse_unsafe_study", lambda *a, **k: None),
        ("bristlenose.cli._refuse_unsuitable_input", lambda *a, **k: None),
    ]:
        monkeypatch.setattr(target, value)
    claim = _journal(project).with_name(sd.JOURNAL_NAME + ".claim")
    seen: dict[str, object] = {}
    real_stash = output_backup.stash

    def stash(output_dir, **k):
        # The window the review named: a delete now must refuse, with nothing moved.
        seen["held at the stash"] = claim.exists()
        try:
            _delete(project, sid_of["beta.vtt"], trash_dir)
        except sd.DeletionRefusedError as exc:
            seen["delete"] = str(exc)
        seen["beta stayed"] = (project / "beta.vtt").exists()
        return real_stash(output_dir, **k)

    def estimator(*a, **k):
        # After the stash, before "running": the hold is back, in the new output folder.
        seen["held after the stash"] = claim.exists()
        return (None, None)

    monkeypatch.setattr("bristlenose.cli._build_estimator", estimator)

    async def pipeline_run(_self, _in, out, *a, **k):
        seen["released once running"] = not claim.exists()
        _seed_report(Path(out), "new")
        return _Result()

    monkeypatch.setattr(output_backup, "stash", stash)
    monkeypatch.setattr("bristlenose.pipeline.Pipeline.run", pipeline_run)
    CliRunner().invoke(app, ["run", str(project), "--clean", "--yes", "--no-serve"])
    assert seen.get("held at the stash") is True, seen
    assert seen.get("delete") == sd.REFUSE_RUNNING
    assert seen.get("beta stayed") is True
    assert seen.get("held after the stash") is True
    assert seen.get("released once running") is True


def test_every_claim_file_name_is_registered(study, monkeypatch) -> None:
    """The register's literal sweep can't see a name built at runtime: take one and look.

    ``session-deletion.json.claim`` and its ``.stale-<pid>`` form are built from the
    journal's name, so they went unregistered with a green register test (19 Dec 2026).
    """
    import json
    import subprocess
    import sys

    from tests.test_persisted_files_register import _owner

    project, _, _ = study
    out = project / "bristlenose-output"
    made: list[Path] = []
    real_rename = sd.os.rename

    def rename(src, dst):
        made.append(Path(dst))
        return real_rename(src, dst)

    monkeypatch.setattr(sd.os, "rename", rename)
    release = sd.hold_for_run(project)
    claim = _journal(project).with_name(sd.JOURNAL_NAME + ".claim")
    made.append(claim)
    assert claim.exists()
    release()
    gone = subprocess.Popen([sys.executable, "-c", "pass"])
    gone.wait()
    claim.write_text(json.dumps({"pid": gone.pid, "start_time": "x", "kind": "run"}),
                     encoding="utf-8")
    sd.hold_for_run(project)()  # a dead owner's claim is set aside, under its stale name
    stale = [p for p in made if ".stale-" in p.name]
    assert stale, made
    for p in made:
        rel = p.relative_to(out).as_posix()
        assert _owner(rel, "output") == "session-deletion-claim", rel
