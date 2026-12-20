"""Delete Session, attacked: odd files, repeats, races and studies that won't open.

The happy path and the crash recovery are in ``test_session_deletion.py``; this file
tries to break the delete (an overnight probe, 18 Dec 2026). Scratch studies only, and a
fake Trash: nothing here touches a real study or the real Trash.
"""

from __future__ import annotations

import contextlib
import importlib.util
import json
import os
import shutil
import sqlite3
import stat
import sys
import threading
from pathlib import Path

import pytest

from bristlenose import session_deletion as sd
from tests.test_session_deletion import (
    CANARY,
    _build_study,
    _cli,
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


@pytest.mark.skipif(sys.platform == "win32" or os.geteuid() == 0,
                    reason="a folder's mode bits don't stop writes on Windows, or for root")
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


# ── a journal left behind (found by review, 19 Dec 2026) ──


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


def test_a_delete_whose_files_cannot_go_back_leaves_its_journal(study, monkeypatch) -> None:
    import json

    project, sid_of, trash_dir = study
    monkeypatch.setattr(sd, "_move_one", lambda *a, **k: (_ for _ in ()).throw(OSError("no")))
    monkeypatch.setattr(sd, "_undo_moves", lambda moves: ["beta.vtt"])
    with pytest.raises(sd.DeletionFailedError):
        _delete(project, sid_of["beta.vtt"], trash_dir)
    data = json.loads(_journal(project).read_text(encoding="utf-8"))
    assert "pid" not in data


def _dead_journal(project: Path) -> Path:
    import json

    path = _journal(project)
    path.write_text(json.dumps({
        "version": sd.JOURNAL_VERSION, "session_id": "s2", "state": "moving", "moves": [],
    }), encoding="utf-8")
    return path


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
    sd.finish_unfinished(project, wait=0.2)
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


# ── the study's lock, across real processes (found by review, 19 Dec 2026) ──
#
# Each child is a real second Python process. It says "ready" (or another word) on stdout at
# the point under test and waits there for a line on stdin: a pipe barrier, never a sleep.

_REPO = Path(__file__).resolve().parent.parent

#: The lock is a flock: on Windows there is none, and every test of who excludes whom is
#: about a lock that isn't there. The fail-open test still runs there.
needs_flock = pytest.mark.skipif(
    importlib.util.find_spec("fcntl") is None, reason="no flock here")

_PAUSE = '''
import os, sys
_IN = sys.stdin
def pause(word="ready"):
    os.write(1, (word + "\\n").encode())
    _IN.readline()
'''


class _Child:
    def __init__(self, code: str, *args: str) -> None:
        import subprocess
        import sys

        self.p = subprocess.Popen(
            [sys.executable, "-c", _PAUSE + code, *args], cwd=_REPO, text=True,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        )

    def expect(self, word: str = "ready") -> None:
        line = self.p.stdout.readline().strip()
        if line != word:
            self.p.kill()
            _, err = self.p.communicate(timeout=30)
            raise AssertionError(f"child said {line!r}, not {word!r}:\n{err}")

    def go(self) -> None:
        self.p.stdin.write("go\n")
        self.p.stdin.flush()

    def finish(self) -> str:
        out, err = self.p.communicate("go\n", timeout=120)
        assert self.p.returncode == 0, err
        return out

    def kill(self) -> None:
        self.p.kill()
        self.p.communicate(timeout=30)


def _out(project: Path) -> Path:
    return project / "bristlenose-output"


def _lock_is_free(project: Path) -> bool:
    """Whether a delete could have the study's lock now. Only free if nobody holds it."""
    from bristlenose.utils import study_lock

    with study_lock.exclusive(_out(project), wait=0) as taken:
        return taken


_RUN_CLEAN = '''
from pathlib import Path
project = Path(sys.argv[1])  # before importing bristlenose.cli, which inserts "run" into argv
from unittest import mock
from typer.testing import CliRunner
from bristlenose.cli import app
from bristlenose.utils import output_backup
real_stash = output_backup.stash
def stash(output_dir, **k):
    moved = real_stash(output_dir, **k)
    pause("stashed")
    return moved
async def running(*a, **k):
    pause("running")
    raise RuntimeError("stopped by the test")
stubs = [
    ("bristlenose.cli._print_header", lambda *a, **k: None),
    ("bristlenose.cli._build_estimator", lambda *a, **k: (None, None)),
    ("bristlenose.config._populate_keys_from_keychain", lambda s: s),
    ("bristlenose.cli._maybe_guide_provider_setup", lambda s: None),
    ("bristlenose.cli._maybe_auto_doctor", lambda s, c: True),
    ("bristlenose.preflight.api_key.preflight_api_key", lambda **kw: None),
    ("bristlenose.cli._refuse_unsafe_study", lambda *a, **k: None),
    ("bristlenose.cli._refuse_unsuitable_input", lambda *a, **k: None),
    ("bristlenose.utils.output_backup.stash", stash),
    ("bristlenose.pipeline.Pipeline.run", running),
]
for target, value in stubs:
    mock.patch(target, value).start()
r = CliRunner().invoke(app, ["run", str(project), "--clean", "--yes", "--no-serve"])
sys.stderr.write(r.output)
os.write(1, ("exit %s\\n" % r.exit_code).encode())
'''


@needs_flock
def test_t1_a_clean_run_holds_the_lock_from_before_its_stash_until_it_ends(study) -> None:
    """A delete in another process, while a `run --clean` sets the report aside and while it
    runs, refuses with run_in_progress and moves nothing."""
    project, sid_of, trash_dir = study
    beta = sid_of["beta.vtt"]
    digest = sd.prepare(project, beta).digest
    child = _Child(_RUN_CLEAN, str(project))
    try:
        child.expect("stashed")
        assert not _lock_is_free(project)
        with pytest.raises(sd.DeletionRefusedError) as e:
            sd.delete(project, beta, digest, trash=_fake_trash(trash_dir))
        assert e.value.code == sd.REFUSE_RUNNING
        child.go()
        child.expect("running")
        assert not _lock_is_free(project)  # still held once "running" is published
        child.go()
        child.expect("exit 1")
    finally:
        child.kill()
    assert (project / "beta.vtt").exists()
    assert not trash_dir.exists() or not any(trash_dir.iterdir())
    assert not _journal(project).exists()
    assert _lock_is_free(project)  # released when the run's process ended


_DELETE_PAUSED = '''
from pathlib import Path
from bristlenose import session_deletion as sd
project, sid, where = Path(sys.argv[1]), sys.argv[2], sys.argv[3].split(",")
real_prepare, real_move = sd.prepare, sd._move_one
def prepare(*a, **k):
    if "prepare" in where:
        pause()
    return real_prepare(*a, **k)
def move_one(*a, **k):
    if "move" in where:
        pause()
    return real_move(*a, **k)
def purge(*a, **k):
    pause()
sd.prepare, sd._move_one = prepare, move_one
if "purge" in where:
    sd.purge_outputs = purge
digest = real_prepare(project, sid).digest
sd.delete(project, sid, digest, trash=None)
'''


def _short(monkeypatch, wait: float = 0.3) -> None:
    """The run's 60 s waits, made short: a test must not sit out a real deadline."""
    from bristlenose.utils import study_lock

    real_hold, real_finish = study_lock.hold_shared_for_process, sd.finish_unfinished
    real_shared = study_lock.shared
    monkeypatch.setattr(study_lock, "hold_shared_for_process",
                        lambda output_dir, wait_=None, **k: real_hold(output_dir, wait))
    monkeypatch.setattr(study_lock, "shared",
                        lambda output_dir, wait_=None, **k: real_shared(output_dir, wait))
    monkeypatch.setattr(sd, "finish_unfinished",
                        lambda project_dir, db_factory=None, **k: real_finish(
                            project_dir, db_factory, wait=wait))


@needs_flock
def test_t2_a_run_refuses_while_another_process_deletes(study, monkeypatch) -> None:
    """The delete holds its lock from before it looks; a starting run waits, then refuses."""
    import typer

    import bristlenose.cli as cli

    project, sid_of, _ = study
    _short(monkeypatch)
    child = _Child(_DELETE_PAUSED, str(project), sid_of["beta.vtt"], "prepare")
    try:
        child.expect()
        assert not _journal(project).exists()  # nothing a look before the take could see
        with pytest.raises(typer.Exit) as e:
            cli._finish_cut_off_delete(project, _out(project))
        assert e.value.exit_code == 1
    finally:
        child.kill()


@needs_flock
def test_t2b_a_run_looks_for_a_journal_only_after_it_holds_the_lock(study, monkeypatch) -> None:
    """A delete that dies between a run's look and its take leaves a journal: a run that
    looked first would never see it, and read the half-moved session as the study."""
    import bristlenose.cli as cli
    from bristlenose.utils import study_lock

    project, sid_of, _ = study
    child = _Child(_DELETE_PAUSED, str(project), sid_of["beta.vtt"], "prepare,move")
    child.expect()  # holds the lock; no journal yet, so a look now sees nothing
    real_hold = study_lock.hold_shared_for_process
    calls: list[int] = []

    def hold(output_dir, wait):
        if not calls:
            # Between a look and the take: the delete writes its journal, then dies with
            # it, its lock released by the kernel.
            child.go()
            child.expect()
            child.kill()
        calls.append(1)
        return real_hold(output_dir, wait)

    monkeypatch.setattr(study_lock, "hold_shared_for_process", hold)
    assert not _journal(project).exists()
    cli._finish_cut_off_delete(project, _out(project))
    assert not _journal(project).exists()  # undone: nothing had moved
    assert (project / "beta.vtt").exists()


@needs_flock
def test_t3_a_run_finishes_a_delete_killed_mid_purge_then_holds_the_lock(study) -> None:
    import signal

    import bristlenose.cli as cli

    project, sid_of, _ = study
    beta = sid_of["beta.vtt"]
    child = _Child(_DELETE_PAUSED, str(project), beta, "purge")
    child.expect()
    child.p.send_signal(signal.SIGKILL)
    child.p.communicate(timeout=30)
    data = json.loads(_journal(project).read_text(encoding="utf-8"))
    assert data["state"] == "purging"
    cli._finish_cut_off_delete(project, _out(project))
    assert not _journal(project).exists()
    assert beta not in sd.known_sessions(_out(project))
    assert not _lock_is_free(project)  # the run holds it again after the recovery
    with pytest.raises(sd.DeletionRefusedError):
        sd.delete(project, beta, "any", trash=None)


_RECOVER = '''
from pathlib import Path
from bristlenose import session_deletion as sd
project, role = Path(sys.argv[1]), sys.argv[2]
if role == "first":
    real = sd.purge_outputs
    def purge(*a, **k):
        pause()
        return real(*a, **k)
    sd.purge_outputs = purge
else:
    pause("trying")
print(sd.finish_unfinished(project, wait=60.0))
'''


@needs_flock
def test_t4_of_two_recoveries_at_once_exactly_one_finishes_the_delete(study, monkeypatch) -> None:
    project, sid_of, trash_dir = study
    beta = sid_of["beta.vtt"]
    monkeypatch.setattr(sd, "purge_outputs", lambda *a, **k: (_ for _ in ()).throw(OSError("x")))
    with pytest.raises(OSError):
        _delete(project, beta, trash_dir)
    monkeypatch.undo()
    assert json.loads(_journal(project).read_text(encoding="utf-8"))["state"] == "purging"
    first = _Child(_RECOVER, str(project), "first")
    second = _Child(_RECOVER, str(project), "second")
    try:
        first.expect()        # holds the lock, mid-purge
        second.expect("trying")
        second.go()           # reads and waits for the lock
        results = {first.finish().strip(), second.finish().strip()}
    finally:
        first.kill()
        second.kill()
    assert results == {"finished", "None"}
    assert not _journal(project).exists()
    assert beta not in sd.known_sessions(_out(project))


_HOLD = '''
from pathlib import Path
from bristlenose.utils import study_lock
out, how = Path(sys.argv[1]), sys.argv[2]
if how == "exclusive":
    with study_lock.exclusive(out, wait=0) as taken:
        assert taken
        pause()
else:
    assert study_lock.hold_shared_for_process(out, wait=0)
    pause()
'''


@needs_flock
def test_t5_the_preview_recovers_nothing_while_another_process_holds_the_lock(study) -> None:
    import time

    project, sid_of, _ = study
    beta = sid_of["beta.vtt"]
    with _client(project) as client:
        child = _Child(_HOLD, str(_out(project)), "exclusive")
        try:
            child.expect()
            journal = _dead_journal(project)  # after the start: it would finish it
            started = time.monotonic()
            shown = client.get(f"/api/projects/1/sessions/{beta}/deletion").json()
            took = time.monotonic() - started
        finally:
            child.kill()
    assert shown["refusal"] == sd.REFUSE_UNFINISHED
    assert journal.exists()
    assert took < 10, took  # never waited for the lock


@needs_flock
def test_t6_a_serve_start_beside_a_running_analysis_does_not_wait(study) -> None:
    import time

    from bristlenose.server import app as app_module

    project, _, _ = study
    child = _Child(_HOLD, str(_out(project)), "shared")
    try:
        child.expect()
        engine, factory = _db(project)
        try:
            started = time.monotonic()
            assert app_module._import_on_startup(factory, project) is True
            took = time.monotonic() - started
        finally:
            engine.dispose()
    finally:
        child.kill()
    assert took < 10, took


@needs_flock
def test_t6b_a_serve_start_does_not_import_over_a_live_delete(study, monkeypatch) -> None:
    from bristlenose.server import app as app_module
    from bristlenose.server import importer

    project, _, _ = study
    _short(monkeypatch)
    monkeypatch.setattr(importer, "import_project", lambda *a, **k: pytest.fail("imported"))
    child = _Child(_HOLD, str(_out(project)), "exclusive")
    try:
        child.expect()
        _dead_journal(project)
        engine, factory = _db(project)
        try:
            assert app_module._import_on_startup(factory, project) is False
        finally:
            engine.dispose()
    finally:
        child.kill()


@needs_flock
def test_t7_a_contended_delete_names_what_holds_the_study(study) -> None:
    project, sid_of, trash_dir = study
    beta = sid_of["beta.vtt"]
    digest = sd.prepare(project, beta).digest
    child = _Child(_HOLD, str(_out(project)), "exclusive")
    try:
        child.expect()
        with pytest.raises(sd.DeletionRefusedError) as e:
            sd.delete(project, beta, digest, trash=_fake_trash(trash_dir))
        assert e.value.code == sd.REFUSE_RUNNING
        _dead_journal(project)
        with pytest.raises(sd.DeletionRefusedError) as e:
            sd.delete(project, beta, digest, trash=_fake_trash(trash_dir))
        assert e.value.code == sd.REFUSE_DELETING
    finally:
        child.kill()
    assert (project / "beta.vtt").exists()


@pytest.mark.parametrize(("code", "sentence"), [
    (sd.REFUSE_RUNNING, "An analysis is running on this study."),
    (sd.REFUSE_CHANGED, "The session's files changed while you were asked."),
    (sd.REFUSE_DELETING, "Bristlenose can't delete the session now."),
])
def test_t8_the_cli_says_why_a_delete_refused_late(study, monkeypatch, code, sentence) -> None:
    project, sid_of, _ = study

    def refused(*a, **k):
        raise sd.DeletionRefusedError(code)

    monkeypatch.setattr(sd, "delete", refused)
    r = _cli(["delete-session", str(project), sid_of["beta.vtt"], "--yes"])
    assert r.exit_code == 1
    assert sentence in " ".join(r.output.split()), r.output


@needs_flock
def test_t9_the_lock_file_stays_one_file_across_holds(study) -> None:
    from bristlenose.utils import study_lock

    project, _, _ = study
    path = study_lock.lock_path(_out(project))
    with study_lock.exclusive(_out(project), wait=0) as taken:
        assert taken
    inode = path.stat().st_ino
    assert study_lock.hold_shared_for_process(_out(project), wait=0)
    study_lock.drop_shared(_out(project))
    with study_lock.exclusive(_out(project), wait=0):
        pass
    assert path.stat().st_ino == inode
    assert path.stat().st_size == 0


@pytest.mark.parametrize("why", ["no fcntl", "ENOTSUP"])
def test_t10_a_folder_that_cannot_be_locked_deletes_unlocked_with_a_warning(
        study, monkeypatch, caplog, why) -> None:
    """Fail-open on purpose, as the settle lock does; failing closed is the owner's call."""
    import errno
    import logging
    import sys

    from bristlenose.utils import study_lock

    project, sid_of, trash_dir = study
    if why == "no fcntl":
        monkeypatch.setitem(sys.modules, "fcntl", None)
    else:
        fcntl = pytest.importorskip("fcntl")

        def unsupported(fd, op):
            raise OSError(errno.ENOTSUP, "Operation not supported")

        monkeypatch.setattr(fcntl, "flock", unsupported)
    monkeypatch.setattr(study_lock, "_warned", set())
    with caplog.at_level(logging.WARNING, logger="bristlenose.utils.study_lock"):
        _delete(project, sid_of["beta.vtt"], trash_dir)
    assert not (project / "beta.vtt").exists()
    assert any("no study lock on" in r.getMessage() for r in caplog.records)


@needs_flock
def test_the_lock_file_is_registered(study) -> None:
    from bristlenose.utils import study_lock
    from tests.test_persisted_files_register import _owner

    project, _, _ = study
    with study_lock.exclusive(_out(project), wait=0):
        pass
    rel = study_lock.lock_path(_out(project)).relative_to(project).as_posix()
    assert _owner(rel, "output-parent") == "study-lock", rel


@needs_flock
def test_a_terminal_run_lets_go_of_the_lock_before_it_serves_the_report(study, monkeypatch) -> None:
    """Found by review, 19 Dec 2026: `run` in a terminal goes on to serve the report in the
    same process, still holding its shared lock, so every delete in that report conflicted
    with its own process and refused run_in_progress for the life of the serve."""
    from typer.testing import CliRunner

    from bristlenose.cli import app
    from tests.test_cli_output_backup_wiring import _Result, _seed_report

    project, sid_of, trash_dir = study
    beta = sid_of["beta.vtt"]
    digest = sd.prepare(project, beta).digest
    for target, value in [
        ("bristlenose.cli._print_header", lambda *a, **k: None),
        ("bristlenose.cli._build_estimator", lambda *a, **k: (None, None)),
        ("bristlenose.config._populate_keys_from_keychain", lambda s: s),
        ("bristlenose.cli._maybe_guide_provider_setup", lambda s: None),
        ("bristlenose.cli._maybe_auto_doctor", lambda s, c: True),
        ("bristlenose.preflight.api_key.preflight_api_key", lambda **kw: None),
        ("bristlenose.cli._refuse_unsafe_study", lambda *a, **k: None),
        ("bristlenose.cli._refuse_unsuitable_input", lambda *a, **k: None),
        ("bristlenose.cli._stdin_is_a_terminal", lambda: True),
        ("bristlenose.cli._find_open_port", lambda *a, **k: 1),
        ("bristlenose.cli._print_pipeline_summary", lambda *a, **k: None),
    ]:
        monkeypatch.setattr(target, value)
    seen: dict[str, object] = {}

    async def ran(_self, _in, out, *a, **k):
        _seed_report(Path(out) / "report-marker-dir", "new")
        return _Result()

    def serving(*a, **k):
        # The report is up: a delete from its Sessions table must go ahead.
        seen["free"] = _lock_is_free(project)
        try:
            sd.delete(project, beta, digest, trash=_fake_trash(trash_dir))
            seen["deleted"] = True
        except sd.DeletionRefusedError as exc:
            seen["deleted"] = exc.code

    monkeypatch.setattr("bristlenose.pipeline.Pipeline.run", ran)
    monkeypatch.setattr("bristlenose.cli._start_server", serving)
    r = CliRunner().invoke(app, ["run", str(project), "--yes"])
    assert "deleted" in seen, r.output
    assert seen == {"free": True, "deleted": True}


# ── the third review (19 Dec 2026): a look after every retake, the serve's import ──


@needs_flock
def test_a_run_looks_again_after_a_delete_dies_between_its_recovery_and_its_retake(
        study, monkeypatch) -> None:
    """Found by review: after recovering a journal the run took its hold again and went on,
    so a delete that started and died in between left a journal the run scanned past."""
    import bristlenose.cli as cli

    project, sid_of, _ = study
    _dead_journal(project)
    real = sd.finish_unfinished
    calls: list[str | None] = []

    def recovering(*a, **k):
        result = real(*a, **k)
        if not calls:
            # Nothing held: a delete starts, writes its journal, and dies with it.
            child = _Child(_DELETE_PAUSED, str(project), sid_of["beta.vtt"], "move")
            child.expect()
            child.kill()
            assert _journal(project).exists()
        calls.append(result)
        return result

    monkeypatch.setattr(sd, "finish_unfinished", recovering)
    cli._finish_cut_off_delete(project, _out(project))
    assert calls == ["moved_back", "moved_back"]
    assert not _journal(project).exists()
    assert (project / "beta.vtt").exists()
    assert not _lock_is_free(project)


@needs_flock
def test_a_run_refuses_a_journal_recovery_cannot_finish(study, monkeypatch) -> None:
    import typer

    import bristlenose.cli as cli

    project, _, _ = study
    _dead_journal(project)
    monkeypatch.setattr(sd, "finish_unfinished", lambda *a, **k: "stranded")
    with pytest.raises(typer.Exit) as e:
        cli._finish_cut_off_delete(project, _out(project))
    assert e.value.exit_code == 1
    assert _lock_is_free(project)  # refused, holding nothing


@needs_flock
def test_a_run_refuses_a_journal_that_keeps_coming_back(study, monkeypatch) -> None:
    import typer

    import bristlenose.cli as cli

    project, _, _ = study
    _dead_journal(project)
    calls: list[int] = []
    monkeypatch.setattr(sd, "finish_unfinished",
                        lambda *a, **k: calls.append(1) or "moved_back")  # leaves the journal
    with pytest.raises(typer.Exit):
        cli._finish_cut_off_delete(project, _out(project))
    assert len(calls) == 3


_DELETE_NOW = '''
from pathlib import Path
from bristlenose import session_deletion as sd
project, sid, digest = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
try:
    sd.delete(project, sid, digest, trash=None)
    print("deleted")
except sd.DeletionRefusedError as exc:
    print(exc.code)
'''


@needs_flock
def test_a_serve_start_holds_off_a_delete_until_its_import_is_done(study, monkeypatch) -> None:
    """Found by review: the start looked for a journal unlocked and imported after, so a
    delete that ran between them purged the session and the import put it back."""
    from bristlenose.server import app as app_module
    from bristlenose.server import importer

    project, sid_of, _ = study
    beta = sid_of["beta.vtt"]
    digest = sd.prepare(project, beta).digest
    real_import = importer.import_project
    seen: dict[str, str] = {}

    def importing(db, project_dir, *a, **k):
        # After the start's look, before the import reads: a delete from the terminal.
        child = _Child(_DELETE_NOW, str(project), beta, digest)
        seen["delete"] = child.p.communicate(timeout=120)[0].strip()
        return real_import(db, project_dir, *a, **k)

    monkeypatch.setattr(importer, "import_project", importing)
    engine, factory = _db(project)
    try:
        assert app_module._import_on_startup(factory, project) is True
    finally:
        engine.dispose()
    assert seen["delete"] == sd.REFUSE_RUNNING
    assert (project / "beta.vtt").exists()
    assert _lock_is_free(project)  # the serve let go after its import


@needs_flock
def test_analyze_holds_the_lock_while_it_analyses(study, monkeypatch) -> None:
    from typer.testing import CliRunner

    from bristlenose.cli import app

    project, _, _ = study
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
    seen: dict[str, bool] = {}

    async def analysing(*a, **k):
        seen["free"] = _lock_is_free(project)
        raise RuntimeError("stopped by the test")

    monkeypatch.setattr("bristlenose.pipeline.Pipeline.run_analysis_only", analysing)
    transcripts = _out(project) / "transcripts-raw"
    r = CliRunner().invoke(app, ["analyze", str(transcripts)])
    assert seen == {"free": False}, r.output


@needs_flock
def test_a_clean_run_on_a_linked_output_keeps_its_lock_across_the_stash(study, tmp_path) -> None:
    """Found by the fourth review: a lock named from the resolved output was the link's
    target's, and the stash moves the link itself, so after it every delete looked beside
    the study, found that lock free, and landed before the run's restore."""
    import shutil

    project, sid_of, trash_dir = study
    real = tmp_path / "disk" / "out"
    real.parent.mkdir()
    shutil.move(str(_out(project)), str(real))
    _out(project).symlink_to(real, target_is_directory=True)
    beta = sid_of["beta.vtt"]
    digest = sd.prepare(project, beta).digest
    child = _Child(_RUN_CLEAN, str(project))
    try:
        child.expect("stashed")
        with pytest.raises(sd.DeletionRefusedError) as e:
            sd.delete(project, beta, digest, trash=_fake_trash(trash_dir))
        assert e.value.code == sd.REFUSE_RUNNING
    finally:
        child.kill()
    assert (project / "beta.vtt").exists()


@needs_flock
def test_a_serve_start_that_recovers_a_journal_imports_under_the_lock(study, monkeypatch) -> None:
    """The recovering branch of the start, which the no-journal test doesn't reach: the
    import still runs under the shared hold, and the hold goes once it is done."""
    from bristlenose.server import app as app_module
    from bristlenose.server import importer

    project, _, _ = study
    _dead_journal(project)
    real_import = importer.import_project
    seen: dict[str, bool] = {}

    def importing(*a, **k):
        seen["free during"] = _lock_is_free(project)
        return real_import(*a, **k)

    monkeypatch.setattr(importer, "import_project", importing)
    engine, factory = _db(project)
    try:
        assert app_module._import_on_startup(factory, project) is True
    finally:
        engine.dispose()
    assert not _journal(project).exists()
    assert seen == {"free during": False}
    assert _lock_is_free(project)


@needs_flock
def test_the_cli_refuses_a_delete_during_a_run_at_once_and_says_why(study) -> None:
    """Found in the orchestrator's walk, 19 Dec 2026: with no journal to finish, the CLI
    still waited 60 s for the study's lock behind a run, then said another session was
    being deleted."""
    import time

    project, sid_of, _ = study
    child = _Child(_HOLD, str(_out(project)), "shared")  # a run, waiting at its question
    try:
        child.expect()
        started = time.monotonic()
        r = _cli(["delete-session", str(project), sid_of["beta.vtt"], "--yes"])
        took = time.monotonic() - started
    finally:
        child.kill()
    assert r.exit_code == 1, r.output
    assert "An analysis is running on this study." in " ".join(r.output.split()), r.output
    assert took < 5, took
    assert (project / "beta.vtt").exists()


@needs_flock
def test_a_run_finishes_a_delete_whose_files_cannot_go_back(study) -> None:
    """Owner, 19 Dec 2026: such a study used to refuse every run, for good."""
    import shutil

    import bristlenose.cli as cli

    project, sid_of, trash_dir = study
    beta = sid_of["beta.vtt"]
    shutil.move(str(project / "beta.vtt"), str(project.parent / "elsewhere.vtt"))
    _journal(project).write_text(json.dumps({
        "version": 1, "session_id": beta, "state": "moving",
        "files": [{"path": str(project / "beta.vtt"), "rel": "beta.vtt", "under_root": True,
                   "set_aside": False, "id": {"dir": False, "size": -1, "mtime_ns": -1,
                                              "ino": -1}}],
        "moves": [{"from": str(project / "beta.vtt"), "to": str(trash_dir / "gone.vtt"),
                   "where": "trash"}],
    }), encoding="utf-8")
    cli._finish_cut_off_delete(project, _out(project))  # no refusal
    assert not _journal(project).exists()
    assert not _lock_is_free(project)


# ── a report set aside by a crashed Re-analyse (row 61, 19 Dec 2026) ─────


def _strand_a_reanalyse(project: Path) -> Path:
    """The real row-61 state: a `run --clean` sets the report aside, its ingest writes the new
    output's registry, and the run is killed -9. Returns the set-aside report's path."""
    import shutil

    from bristlenose.utils import output_backup

    out = _out(project)
    child = _Child(_RUN_CLEAN, str(project))
    child.expect("stashed")
    child.go()
    child.expect("running")
    backup = output_backup.backup_path_for(out)
    assert backup.is_dir()
    shutil.copy2(backup / ".bristlenose" / "sessions.json", out / ".bristlenose" / "sessions.json")
    child.kill()
    assert not (out / ".bristlenose" / "bristlenose.db").exists()
    return backup


@needs_flock
def test_a_delete_puts_back_a_report_a_crashed_reanalyse_set_aside(study, monkeypatch) -> None:
    """Found by measuring row 61 (19 Dec 2026): a delete purged the crashed run's partial
    output, then the next start put the set-aside report back with the session in it."""
    from bristlenose.utils import output_backup

    project, sid_of, trash_dir = study
    monkeypatch.setattr(sd, "has_system_trash", lambda: True)
    monkeypatch.setattr(sd, "system_trash", _fake_trash(trash_dir))
    beta = sid_of["beta.vtt"]
    out = _out(project)
    backup = _strand_a_reanalyse(project)

    r = _cli(["delete-session", str(project), beta[1:], "--yes"])
    assert r.exit_code == 1, r.output
    assert "The session's files changed while you were asked. Nothing was deleted." in \
        " ".join(r.output.split()), r.output
    assert (project / "beta.vtt").exists()  # the recording didn't move
    assert not backup.exists()  # the report is back
    assert (out / ".bristlenose" / "bristlenose.db").is_file()

    r = _cli(["delete-session", str(project), beta[1:], "--yes"])
    if sys.platform != "darwin":
        # Only macOS takes ESRCH as proof the run is gone (output_backup._pid_exists):
        # elsewhere the put-back run stays open and the study refuses, as in 0.49.0.
        assert r.exit_code == 75, r.output
        assert "could not be verified" in " ".join(r.output.split()), r.output
        assert (project / "beta.vtt").exists()
        return
    assert r.exit_code == 0, r.output
    assert not (project / "beta.vtt").exists()
    assert _files_holding(out, CANARY) == []
    assert output_backup.reclaim_after_crash(out) is output_backup.RestoreOutcome.NOTHING_TO_DO
    assert _files_holding(out, CANARY) == []


@needs_flock
def test_the_serve_delete_puts_back_a_set_aside_report_too(study, monkeypatch) -> None:
    """Through the POST route, as the Mac app deletes: the Re-analyse is cut off while the
    serve is up, so the serve's own start never reclaimed it."""
    project, sid_of, trash_dir = study
    monkeypatch.setattr(sd, "has_system_trash", lambda: True)
    monkeypatch.setattr(sd, "system_trash", _fake_trash(trash_dir))
    beta = sid_of["beta.vtt"]
    with _client(project) as client:
        digest = client.get(f"/api/projects/1/sessions/{beta}/deletion").json()["digest"]
        backup = _strand_a_reanalyse(project)
        r = client.post(f"/api/projects/1/sessions/{beta}/delete", json={"digest": digest})
    assert r.status_code == 409, r.text
    assert r.json()["detail"] == sd.REFUSE_CHANGED
    assert not backup.exists()
    assert (project / "beta.vtt").exists()


@needs_flock
def test_a_journal_that_names_no_files_is_kept_and_a_run_refuses(study) -> None:
    """A moving journal with no record of the session's files can't be finished without
    asking a folder that has lost some of them, so it is kept: the study says a delete is
    unfinished, and a run refuses. (No released build wrote a journal: 87c404761, 18 Dec.)"""
    import shutil

    import typer

    import bristlenose.cli as cli

    project, sid_of, trash_dir = study
    beta = sid_of["beta.vtt"]
    shutil.move(str(project / "beta.vtt"), str(project.parent / "elsewhere.vtt"))
    _journal(project).write_text(json.dumps({
        "version": 1, "session_id": beta, "state": "moving",
        "moves": [{"from": str(project / "beta.vtt"), "to": str(trash_dir / "gone.vtt"),
                   "where": "trash"}],
    }), encoding="utf-8")
    assert sd.finish_unfinished(project) == "stranded"
    assert _journal(project).exists()
    assert not (project / sd.DELETED_DIR_NAME).exists()
    assert sd.prepare(project, sid_of["alpha.vtt"]).refusal == sd.REFUSE_UNFINISHED
    with pytest.raises(typer.Exit):
        cli._finish_cut_off_delete(project, _out(project))
    assert _journal(project).exists()


# ── a study with no session registry (19 Dec 2026) ───────────────────────


@pytest.mark.skipif(shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
                    reason="runs a real `bristlenose transcribe`, whose preflight needs FFmpeg "
                           "(the macOS CI cells install none)")
def test_a_study_without_a_registry_is_numbered_by_a_run_before_a_delete(
        study, monkeypatch) -> None:
    """Found by review, confirmed with a real `transcribe`: in a study last analysed before
    `sessions.json`, the delete left a gap the next run closed, numbering alpha (s1) s3 and
    gamma (s3) s4, its transcript written over gamma's. Writing the numbering down at the
    delete can't keep gamma's participant code (the database holds no speaker labels), so
    the delete refuses until a run has numbered the study; after that it keeps s3 and p3."""
    import os
    import subprocess
    import sys

    from bristlenose.server.importer import import_project
    from bristlenose.server.models import Quote, QuoteState
    from bristlenose.session_registry import SessionRegistry

    project, sid_of, trash_dir = study
    monkeypatch.setattr(sd, "has_system_trash", lambda: True)
    monkeypatch.setattr(sd, "system_trash", _fake_trash(trash_dir))
    alpha, beta, gamma = sid_of["alpha.vtt"], sid_of["beta.vtt"], sid_of["gamma.vtt"]
    assert (alpha, beta, gamma) == ("s1", "s2", "s3")
    out = _out(project)
    engine, factory = _db(project)
    db = factory()
    try:
        for sid in (alpha, gamma):
            q = db.query(Quote).filter_by(session_id=sid).first()
            db.add(QuoteState(quote_id=q.id, is_starred=True))
        db.commit()
    finally:
        db.close()
        engine.dispose()
    registry_file = out / ".bristlenose" / "sessions.json"
    registry_file.unlink()
    for name, who in (("alpha.vtt", "Ana"), ("beta.vtt", "Ben"), ("gamma.vtt", "Cy")):
        # Each a named participant who says enough not to be read as an observer.
        vtt = project / name
        st = vtt.stat()
        more = " And then I spent quite a while poking at every menu to see what else it does."
        text = vtt.read_text(encoding="utf-8").replace("<v Guest>", f"<v {who}>")
        vtt.write_text(text.rstrip("\n") + more + "\n", encoding="utf-8")
        os.utime(vtt, ns=(st.st_atime_ns, st.st_mtime_ns))

    r = _cli(["delete-session", str(project), "2", "--yes"])
    assert r.exit_code == 1, r.output
    assert (project / "beta.vtt").exists()
    assert not registry_file.exists()
    assert not _journal(project).exists()

    def transcribe(sessions: int) -> None:
        r = subprocess.run(
            [sys.executable, "-m", "bristlenose", "transcribe", str(project)],
            capture_output=True, text=True, timeout=300, encoding="utf-8",
        )
        assert r.returncode == 0, r.stdout + r.stderr
        assert f"Ingested {sessions} sessions" in r.stdout, r.stdout  # it read the folder

    def transcript(sid: str) -> str:
        return (out / "transcripts-raw" / f"{sid}.txt").read_text(encoding="utf-8")

    transcribe(3)  # the run that writes the registry, as any run does
    assert registry_file.exists()
    assert "# Source: gamma.vtt" in transcript("s3")

    r = _cli(["delete-session", str(project), "2", "--yes"])
    assert r.exit_code == 0, r.output
    transcribe(2)
    assert sorted(p.name for p in (out / "transcripts-raw").glob("*.txt")) == ["s1.txt", "s3.txt"]
    assert "# Source: alpha.vtt" in transcript("s1") and "[p1]" in transcript("s1")
    assert "# Source: gamma.vtt" in transcript("s3") and "[p3]" in transcript("s3")
    reg = SessionRegistry.load(out)
    assert reg.sessions["stem:alpha"] == "s1" and reg.sessions["stem:gamma"] == "s3"
    assert "p3" in reg.speakers["s3"].values()
    assert reg.participants_issued >= 3

    engine, factory = _db(project)
    db = factory()
    try:
        import_project(db, project)
        starred = {
            (q.session_id, q.participant_id, q.text) for q, _ in db.query(Quote, QuoteState)
            .filter(QuoteState.quote_id == Quote.id, QuoteState.is_starred.is_(True))
        }
        per_session = {sid: db.query(Quote).filter_by(session_id=sid).count()
                       for sid in ("s1", "s2", "s3")}
    finally:
        db.close()
        engine.dispose()
    assert starred == {("s1", "p1", "The login page was easy enough."),
                       ("s3", "p3", "Search was the best part.")}
    assert per_session == {"s1": 1, "s2": 0, "s3": 1}
    assert _files_holding(out, CANARY) == []
