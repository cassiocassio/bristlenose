"""Delete Session: the session goes everywhere, nothing else moves (docs/design-delete-session.md).

A three-session study laid out the way a run leaves it (recordings in the folder, the session
registry, transcripts, stage outputs, the manifest, a database the serve imported), with a
canary word planted in one session's words. After the delete the canary appears in no file
and no byte of the database, the other sessions are as they were, and neither a serve start
nor a new run brings the session back. The Trash is faked: a test never touches the real one.
"""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

import pytest
from sqlalchemy.orm import sessionmaker

from bristlenose import session_deletion as sd
from bristlenose.hashing import hash_bytes
from bristlenose.server.db import get_engine, init_db, sqlite_url
from bristlenose.server.importer import import_project
from bristlenose.server.models import ElaborationCache, Quote, QuoteState, SignalSnapshot
from bristlenose.server.models import Session as SessionModel

CANARY = "Zanzibarquux"

_VTT = """WEBVTT

00:00:02.000 --> 00:00:08.000
<v Moderator>Thanks for joining. Tell me about the app.

00:00:10.000 --> 00:00:18.000
<v Guest>{line}
"""


def _quote(sid: str, pid: str, start: float, text: str, qtype: str = "screen_specific") -> dict:
    return {
        "session_id": sid, "participant_id": pid, "start_timecode": start,
        "end_timecode": start + 8.0, "text": text, "verbatim_excerpt": text[:40],
        "topic_label": "Test", "quote_type": qtype, "researcher_context": None,
        "sentiment": "neutral", "intensity": 1,
    }


def _build_study(root: Path) -> tuple[Path, dict[str, str]]:
    """A study of three VTT sessions; returns (project folder, {file name: session id})."""
    from bristlenose.session_registry import SessionRegistry
    from bristlenose.stages.s01_ingest import ingest

    project = root / "study"
    project.mkdir()
    lines = {
        "alpha.vtt": "The login page was easy enough.",
        "beta.vtt": f"I kept thinking about {CANARY} the whole time.",
        "gamma.vtt": "Search was the best part.",
    }
    for i, (name, line) in enumerate(lines.items()):
        p = project / name
        p.write_text(_VTT.format(line=line), encoding="utf-8")
        t = 1_700_000_000 + i * 3600
        os.utime(p, (t, t))
    out = project / "bristlenose-output"
    (out / ".bristlenose" / "intermediate").mkdir(parents=True)
    reg = SessionRegistry.load(out)
    sessions = reg.apply(ingest(project), project)
    reg.save()
    sid_of = {s.files[0].path.name: s.session_id for s in sessions}

    raw = out / "transcripts-raw"
    raw.mkdir()
    quotes: list[dict] = []
    for name, sid in sid_of.items():
        n = int(sid[1:])
        (raw / f"{sid}.txt").write_text(
            f"# Transcript: {sid}\n# Source: {name}\n# Date: 2026-01-2{n}\n# Duration: 00:00:18\n\n"
            f"[00:02] [m1] Thanks for joining. Tell me about the app.\n"
            f"[00:10] [p{n}] {lines[name]}\n",
            encoding="utf-8",
        )
        quotes.append(_quote(sid, f"p{n}", 10.0, lines[name]))
    inter = out / ".bristlenose" / "intermediate"
    (inter / "metadata.json").write_text(json.dumps({"project_name": "Study"}), encoding="utf-8")
    (inter / "extracted_quotes.json").write_text(json.dumps(quotes), encoding="utf-8")
    (inter / "screen_clusters.json").write_text(json.dumps([
        {"screen_label": "Login", "description": "Login", "display_order": 1,
         "quotes": [q for q in quotes if q["session_id"] != sid_of["gamma.vtt"]]},
        {"screen_label": "Only beta", "description": "x", "display_order": 2,
         "quotes": [q for q in quotes if q["session_id"] == sid_of["beta.vtt"]]},
    ]), encoding="utf-8")
    (inter / "theme_groups.json").write_text(json.dumps([
        {"theme_label": "Search", "description": "Search",
         "quotes": [q for q in quotes if q["session_id"] == sid_of["gamma.vtt"]]},
    ]), encoding="utf-8")
    (inter / "session_segments.json").write_text(json.dumps({
        sid: [{"start_time": 10.0, "end_time": 18.0, "text": lines[name]}]
        for name, sid in sid_of.items()
    }), encoding="utf-8")
    (inter / "topic_boundaries.json").write_text(json.dumps([
        {"session_id": sid, "participant_id": "p1", "boundaries": []} for sid in sid_of.values()
    ]), encoding="utf-8")
    # The discussion record keys by ``session`` and lists sessions by ``id`` (its own shape).
    (inter / "discussion.json").write_text(json.dumps({
        "version": 1, "quotes_sha": "",
        "sessions": [{"id": sid, "number": int(sid[1:])} for sid in sid_of.values()],
        "turns": [{"id": f"{sid}@00:02", "session": sid, "sec": 2.0, "time": "00:02",
                   "text": f"Tell me about the app, {CANARY if name == 'beta.vtt' else 'thanks'}.",
                   "kind": "planned"} for name, sid in sid_of.items()],
        "quotes": [{"session": q["session_id"], "participant": q["participant_id"],
                    "sec": 10.0, "time": "00:10", "text": q["text"]} for q in quotes],
    }), encoding="utf-8")
    (out / ".bristlenose" / "pii_summary.txt").write_text(f"[00:10] PERSON {CANARY}\n",
                                                          encoding="utf-8")
    (out / "bristlenose-study-report.html").write_text(f"<p>{CANARY}</p>", encoding="utf-8")
    eq_hash = hash_bytes((inter / "extracted_quotes.json").read_bytes())
    manifest = {
        "schema_version": 1, "project_name": "Study", "pipeline_version": "0", "created_at": "x",
        "updated_at": "x", "total_cost_usd": 0.0,
        "stages": {"quote_extraction": {
            "status": "complete", "content_hash": eq_hash,
            "sessions": {sid: {"status": "complete", "session_id": sid} for sid in sid_of.values()},
        }},
    }
    (out / ".bristlenose" / "pipeline-manifest.json").write_text(json.dumps(manifest),
                                                                 encoding="utf-8")
    return project, sid_of


def _db(project: Path):
    engine = get_engine(sqlite_url(project / "bristlenose-output" / ".bristlenose" / "bristlenose.db"))
    init_db(engine)
    return engine, sessionmaker(bind=engine)


@pytest.fixture()
def study(tmp_path: Path):
    project, sid_of = _build_study(tmp_path)
    engine, factory = _db(project)
    db = factory()
    import_project(db, project)
    # Some of the researcher's work on the session to be deleted.
    beta_q = db.query(Quote).filter_by(session_id=sid_of["beta.vtt"]).first()
    db.add(QuoteState(quote_id=beta_q.id, is_starred=True))
    db.add(SignalSnapshot(project_id=1, source="test", payload_version=4, payload=json.dumps(
        {"codebooks": [{"signals": [{"quotes": [{"quote_id": "nope", "text": CANARY}],
                                     "count": 1}]}]})))
    db.add(ElaborationCache(project_id=1, signal_key="k", content_hash="h", signal_name="n",
                            pattern="p", elaboration=f"They said {CANARY}."))
    db.commit()
    db.close()
    engine.dispose()
    yield project, sid_of, tmp_path / "Trash"


def _fake_trash(trash_dir: Path):
    def trash(path: Path) -> Path:
        trash_dir.mkdir(exist_ok=True)
        dest = trash_dir / path.name
        shutil.move(str(path), str(dest))
        return dest
    return trash


def _files_holding(root: Path, word: str, skip: Path | None = None) -> list[Path]:
    hits = []
    for p in root.rglob("*"):
        if p.is_file() and not (skip and p.is_relative_to(skip)) and word.encode() in p.read_bytes():
            hits.append(p)
    return hits


def test_the_session_goes_everywhere_and_the_others_stay(study) -> None:
    project, sid_of, trash_dir = study
    beta, others = sid_of["beta.vtt"], {sid_of["alpha.vtt"], sid_of["gamma.vtt"]}
    # The canary is really there first: in the recording, transcript, stage outputs, report,
    # PII summary, database (quote, star's quote, Signals report, prose cache).
    held = {p.name for p in _files_holding(project, CANARY)}
    assert {"beta.vtt", "extracted_quotes.json", "pii_summary.txt", "bristlenose.db"} <= held
    preview = sd.prepare(project, beta)
    assert preview.refusal is None
    assert [f.rel for f in preview.files] == ["beta.vtt"]
    assert preview.quotes == 1
    assert preview.counts is not None and preview.counts.starred_quotes == 1

    outcome = sd.delete(project, beta, preview.digest, trash=_fake_trash(trash_dir))

    assert outcome.trashed == ["beta.vtt"] and outcome.binned == []
    assert not (project / "beta.vtt").exists() and (trash_dir / "beta.vtt").exists()
    # The canary is nowhere: no file in the study, no byte of its database.
    assert _files_holding(project, CANARY) == []
    engine, factory = _db(project)
    db = factory()
    try:
        assert {s.session_id for s in db.query(SessionModel)} == others
        assert {q.session_id for q in db.query(Quote)} == others
        assert db.query(ElaborationCache).count() == 0
        # A serve start imports again: it stays gone.
        import_project(db, project)
        assert {s.session_id for s in db.query(SessionModel)} == others
    finally:
        db.close()
        engine.dispose()
    out = project / "bristlenose-output"
    assert not (out / ".bristlenose" / sd.JOURNAL_NAME).exists()
    inter = out / ".bristlenose" / "intermediate"
    clusters = json.loads((inter / "screen_clusters.json").read_text(encoding="utf-8"))
    assert [c["screen_label"] for c in clusters] == ["Login"]  # the beta-only section went
    record = json.loads((inter / "discussion.json").read_text(encoding="utf-8"))
    assert {x["id"] for x in record["sessions"]} == others
    assert {t["session"] for t in record["turns"]} == {q["session"] for q in record["quotes"]} == others
    # The manifest still trusts the other sessions' cached quotes.
    manifest = json.loads((out / ".bristlenose" / "pipeline-manifest.json").read_text("utf-8"))
    stage = manifest["stages"]["quote_extraction"]
    assert stage["content_hash"] == hash_bytes((inter / "extracted_quotes.json").read_bytes())
    assert set(stage["sessions"]) == others


def test_a_new_run_numbers_after_the_deleted_session(study) -> None:
    from bristlenose.session_registry import SessionRegistry
    from bristlenose.stages.s01_ingest import ingest

    project, sid_of, trash_dir = study
    highest = max(sid_of.values(), key=lambda s: int(s[1:]))
    sd.delete(project, highest, sd.prepare(project, highest).digest, trash=_fake_trash(trash_dir))
    (project / "delta.vtt").write_text(_VTT.format(line="New one."), encoding="utf-8")
    out = project / "bristlenose-output"
    reg = SessionRegistry.load(out)
    sessions = reg.apply(ingest(project), project)
    new = next(s for s in sessions if s.files[0].path.name == "delta.vtt")
    assert int(new.session_id[1:]) == int(highest[1:]) + 1
    assert highest not in {s.session_id for s in sessions}
    assert highest not in sd.known_sessions(out)


def test_the_last_session_can_go(study) -> None:
    project, sid_of, trash_dir = study
    for sid in sorted(sid_of.values()):
        sd.delete(project, sid, sd.prepare(project, sid).digest, trash=_fake_trash(trash_dir))
    engine, factory = _db(project)
    db = factory()
    try:
        assert db.query(SessionModel).count() == 0
        assert db.query(Quote).count() == 0
    finally:
        db.close()
        engine.dispose()
    assert _files_holding(project, CANARY) == []


def test_a_file_the_trash_refuses_goes_to_the_bin_folder(study) -> None:
    from bristlenose.stages.s01_ingest import ingest

    project, sid_of, _ = study
    beta = sid_of["beta.vtt"]

    def refusing(path: Path) -> Path:
        raise OSError("no Trash on this volume")

    outcome = sd.delete(project, beta, sd.prepare(project, beta).digest, trash=refusing)
    assert outcome.binned == ["beta.vtt"]
    binned = project / sd.DELETED_DIR_NAME / "beta.vtt"
    assert binned.exists()
    assert "beta.vtt" not in {f.path.name for s in ingest(project) for f in s.files}


def test_a_file_that_goes_nowhere_puts_the_others_back(study, monkeypatch) -> None:
    project, sid_of, trash_dir = study
    beta = sid_of["beta.vtt"]
    (project / "beta.srt").write_text("1\n00:00:01,000 --> 00:00:02,000\nHi\n", encoding="utf-8")
    preview = sd.prepare(project, beta)
    assert [f.rel for f in preview.files] == ["beta.srt", "beta.vtt"]
    calls = []

    def trash_once(path: Path) -> Path:
        calls.append(path.name)
        if len(calls) > 1:
            raise OSError("refused")
        return _fake_trash(trash_dir)(path)

    def no_bin(project_dir: Path, sf) -> Path:
        raise OSError("read-only folder")

    monkeypatch.setattr(sd, "_move_to_bin", no_bin)
    with pytest.raises(sd.DeletionFailedError):
        sd.delete(project, beta, preview.digest, trash=trash_once)
    assert (project / "beta.srt").exists() and (project / "beta.vtt").exists()
    out = project / "bristlenose-output"
    assert not (out / ".bristlenose" / sd.JOURNAL_NAME).exists()
    assert beta in sd.known_sessions(out)


def test_a_stale_preview_is_refused(study) -> None:
    project, sid_of, trash_dir = study
    beta = sid_of["beta.vtt"]
    preview = sd.prepare(project, beta)
    os.utime(project / "beta.vtt", (1_800_000_000, 1_800_000_000))
    with pytest.raises(sd.DeletionRefusedError) as e:
        sd.delete(project, beta, preview.digest, trash=_fake_trash(trash_dir))
    assert e.value.code == sd.REFUSE_CHANGED
    assert (project / "beta.vtt").exists()


def test_refusals(study) -> None:
    project, sid_of, _ = study
    assert sd.prepare(project, "s99").refusal == sd.REFUSE_UNKNOWN
    assert sd.prepare(project, sid_of["beta.vtt"], busy_kinds=["autocode"]).refusal == sd.REFUSE_BUSY
    # Another delete in flight is its own reason, even once it has written its journal.
    out = project / "bristlenose-output"
    (out / ".bristlenose" / sd.JOURNAL_NAME).write_text("{}", encoding="utf-8")
    assert sd.prepare(project, sid_of["beta.vtt"], busy_kinds=["delete"]).refusal == sd.REFUSE_DELETING
    assert sd.prepare(project, sid_of["beta.vtt"]).refusal == sd.REFUSE_UNFINISHED


def test_a_move_that_cannot_be_put_back_says_so(study, monkeypatch) -> None:
    project, sid_of, trash_dir = study
    beta = sid_of["beta.vtt"]

    def refuse(path: Path) -> Path:
        raise OSError("refused")

    monkeypatch.setattr(sd, "_move_to_bin", lambda *a: (_ for _ in ()).throw(OSError("read-only")))
    monkeypatch.setattr(sd, "_undo_moves", lambda moves: ["beta.vtt"])
    with pytest.raises(sd.DeletionFailedError) as e:
        sd.delete(project, beta, sd.prepare(project, beta).digest, trash=refuse)
    assert e.value.stranded
    assert (project / "bristlenose-output" / ".bristlenose" / sd.JOURNAL_NAME).exists()


def test_a_crash_while_moving_is_undone_at_the_next_start(study) -> None:
    project, sid_of, trash_dir = study
    beta = sid_of["beta.vtt"]
    out = project / "bristlenose-output"
    trash_dir.mkdir()
    moved = trash_dir / "beta.vtt"
    shutil.move(str(project / "beta.vtt"), str(moved))
    (out / ".bristlenose" / sd.JOURNAL_NAME).write_text(json.dumps({
        "version": 1, "session_id": beta, "state": "moving",
        "moves": [{"from": str(project / "beta.vtt"), "to": str(moved), "where": "trash"}],
    }), encoding="utf-8")
    assert sd.prepare(project, beta).refusal == sd.REFUSE_UNFINISHED
    assert sd.finish_unfinished(project) == "moved_back"
    assert (project / "beta.vtt").exists()
    assert beta in sd.known_sessions(out)


def test_a_crash_while_purging_is_finished_at_the_next_start(study, monkeypatch) -> None:
    project, sid_of, trash_dir = study
    beta = sid_of["beta.vtt"]
    real = sd._delete_rows

    def crash(*args, **kwargs):
        raise KeyboardInterrupt  # the power going, near enough

    monkeypatch.setattr(sd, "_delete_rows", crash)
    with pytest.raises(KeyboardInterrupt):
        sd.delete(project, beta, sd.prepare(project, beta).digest, trash=_fake_trash(trash_dir))
    monkeypatch.setattr(sd, "_delete_rows", real)
    assert sd.finish_unfinished(project) == "finished"
    engine, factory = _db(project)
    db = factory()
    try:
        assert beta not in {s.session_id for s in db.query(SessionModel)}
    finally:
        db.close()
        engine.dispose()
    assert _files_holding(project, CANARY) == []


def test_no_model_is_called(study, monkeypatch) -> None:
    from bristlenose.llm import client as llm_client

    def boom(*a, **k):
        raise AssertionError("a model was called")

    monkeypatch.setattr(llm_client.LLMClient, "__init__", boom)
    project, sid_of, trash_dir = study
    beta = sid_of["beta.vtt"]
    sd.delete(project, beta, sd.prepare(project, beta).digest, trash=_fake_trash(trash_dir))


def test_nothing_else_is_marked_removed(study) -> None:
    """The stamp is the researcher's, on the deleted session only."""
    project, sid_of, trash_dir = study
    beta = sid_of["beta.vtt"]
    sd.delete(project, beta, sd.prepare(project, beta).digest, trash=_fake_trash(trash_dir))
    engine, factory = _db(project)
    db = factory()
    try:
        assert all(s.removed_by_run_at is None for s in db.query(SessionModel))
    finally:
        db.close()
        engine.dispose()


# ── the CLI ──────────────────────────────────────────────────────────────


def _cli(args: list[str]):
    from typer.testing import CliRunner

    from bristlenose.cli import app

    return CliRunner().invoke(app, args)


def test_cli_deletes_with_yes(study, monkeypatch) -> None:
    project, sid_of, trash_dir = study
    monkeypatch.setattr(sd, "has_system_trash", lambda: True)
    monkeypatch.setattr(sd, "system_trash", _fake_trash(trash_dir))
    beta = sid_of["beta.vtt"]
    r = _cli(["delete-session", str(project), beta[1:], "--yes"])
    assert r.exit_code == 0, r.output
    assert f"Deleted session {beta[1:]}" in r.output
    assert (trash_dir / "beta.vtt").exists()
    assert beta not in sd.known_sessions(project / "bristlenose-output")


def test_cli_without_a_trash_uses_the_bin_folder(study, monkeypatch) -> None:
    project, sid_of, _ = study
    monkeypatch.setattr(sd, "has_system_trash", lambda: False)
    r = _cli(["delete-session", str(project), sid_of["beta.vtt"], "--yes"])
    assert r.exit_code == 0, r.output
    assert (project / sd.DELETED_DIR_NAME / "beta.vtt").exists()


def test_cli_refuses_to_guess_without_a_terminal(study) -> None:
    project, sid_of, _ = study
    r = _cli(["delete-session", str(project), sid_of["beta.vtt"]])
    assert r.exit_code == 2
    assert "--yes" in r.output
    assert (project / "beta.vtt").exists()


def test_the_only_session_left_with_a_transcript_still_loses_its_rows(study) -> None:
    """The others' transcripts are gone (a failed transcription): the importer would keep all."""
    project, sid_of, trash_dir = study
    beta = sid_of["beta.vtt"]
    out = project / "bristlenose-output"
    for name in ("alpha.vtt", "gamma.vtt"):
        (out / "transcripts-raw" / f"{sid_of[name]}.txt").unlink()
    sd.delete(project, beta, sd.prepare(project, beta).digest, trash=_fake_trash(trash_dir))
    engine, factory = _db(project)
    db = factory()
    try:
        others = {sid_of["alpha.vtt"], sid_of["gamma.vtt"]}
        assert {s.session_id for s in db.query(SessionModel)} == others
        # The other sessions' quotes, and their stars, stay.
        assert {q.session_id for q in db.query(Quote)} == others
    finally:
        db.close()
        engine.dispose()
    assert CANARY.encode() not in (out / ".bristlenose" / "bristlenose.db").read_bytes()
    assert not (out / ".bristlenose" / sd.JOURNAL_NAME).exists()


def _session_gone(project: Path, sid: str) -> bool:
    engine, factory = _db(project)
    db = factory()
    try:
        return db.query(SessionModel).filter_by(session_id=sid).first() is None
    finally:
        db.close()
        engine.dispose()


_GONE = {"dir": False, "size": -1, "mtime_ns": -1, "ino": -1}  # a file lost before recovery


def _listed(project: Path, p: Path, *, set_aside: bool = False) -> dict:
    """A journal's entry for ``p``, as a delete records it."""
    return {"path": str(p), "rel": p.relative_to(project).as_posix(), "under_root": True,
            "set_aside": set_aside, "id": sd._identity(p) or _GONE}


def _moving_journal(project: Path, moves: list[dict], files: list[Path] | None = None,
                    **extra) -> Path:
    """A delete cut off while moving. ``files`` is what its preview listed (every move's file
    unless given)."""
    listed = files if files is not None else [Path(m["from"]) for m in moves]
    journal = project / "bristlenose-output" / ".bristlenose" / sd.JOURNAL_NAME
    journal.write_text(json.dumps({
        "version": 1, "session_id": extra.pop("sid"), "state": "moving",
        "files": [_listed(project, p) for p in listed],
        "moves": moves, **extra,
    }), encoding="utf-8")
    return journal


def test_a_file_that_cannot_be_moved_back_finishes_the_delete(study) -> None:
    """Owner, 19 Dec 2026: a delete whose files can't all go back is finished, not left. It
    used to keep its journal for good, and every run refused the study after it."""
    project, sid_of, trash_dir = study
    beta = sid_of["beta.vtt"]
    gone = trash_dir / "beta.vtt"  # recorded, but not there now (the Trash was emptied)
    shutil.move(str(project / "beta.vtt"), str(project.parent / "elsewhere.vtt"))
    journal = _moving_journal(
        project, [{"from": str(project / "beta.vtt"), "to": str(gone), "where": "trash"}],
        sid=beta)
    assert sd.finish_unfinished(project) == "finished"
    assert not journal.exists()
    assert _session_gone(project, beta)
    assert not _session_gone(project, sid_of["alpha.vtt"])
    assert sd.prepare(project, sid_of["alpha.vtt"]).refusal is None


def test_finishing_a_delete_moves_the_files_still_in_place_to_the_bin_folder(study) -> None:
    project, sid_of, _ = study
    beta = sid_of["beta.vtt"]
    lost = project / "beta extra.vtt"  # moved, and its destination gone since
    _moving_journal(
        project, [{"from": str(lost), "to": str(project.parent / "nowhere"), "where": "trash"}],
        files=[lost, project / "beta.vtt"], sid=beta)
    assert sd.finish_unfinished(project) == "finished"
    assert not (project / "beta.vtt").exists()
    assert (project / sd.DELETED_DIR_NAME / "beta.vtt").exists()
    assert _session_gone(project, beta)


def test_a_delete_once_finishing_never_turns_back(study) -> None:
    """A file that comes back later (a drive plugged in again) doesn't undo a delete that
    had started to finish: half its files would be back, the rest in the bin folder."""
    project, sid_of, trash_dir = study
    beta = sid_of["beta.vtt"]
    trash_dir.mkdir()
    shutil.move(str(project / "beta.vtt"), str(trash_dir / "beta.vtt"))  # could go back
    journal = _moving_journal(
        project,
        [{"from": str(project / "beta.vtt"), "to": str(trash_dir / "beta.vtt"), "where": "trash"}],
        sid=beta, forward=True)
    assert sd.finish_unfinished(project) == "finished"
    assert not journal.exists()
    assert not (project / "beta.vtt").exists()
    assert _session_gone(project, beta)


def test_finishing_a_delete_leaves_a_trashed_file_in_the_trash(study) -> None:
    """Not brought back only to be moved out again: a researcher looking in the Trash finds
    it where the delete put it."""
    project, sid_of, trash_dir = study
    beta = sid_of["beta.vtt"]
    trash_dir.mkdir()
    shutil.move(str(project / "beta.vtt"), str(trash_dir / "beta.vtt"))
    _moving_journal(project, [
        {"from": str(project / "beta.vtt"), "to": str(trash_dir / "beta.vtt"), "where": "trash"},
        {"from": str(project / "beta extra.vtt"), "to": str(project.parent / "nowhere"),
         "where": "trash"},
    ], sid=beta)
    assert sd.finish_unfinished(project) == "finished"
    assert (trash_dir / "beta.vtt").exists()
    assert not (project / sd.DELETED_DIR_NAME / "beta.vtt").exists()


def test_a_file_that_wont_move_doesnt_stop_the_finish(study, monkeypatch) -> None:
    project, sid_of, _ = study
    beta = sid_of["beta.vtt"]
    journal = _moving_journal(
        project, [{"from": str(project / "beta extra.vtt"), "to": None, "where": None}],
        files=[project / "beta extra.vtt", project / "beta.vtt"], sid=beta)

    def refuse(*a, **k):
        raise OSError("read-only")

    monkeypatch.setattr(sd, "_move_to_bin", refuse)
    assert sd.finish_unfinished(project) == "finished"
    assert not journal.exists()
    assert (project / "beta.vtt").exists()  # left where it was
    assert _session_gone(project, beta)


def test_a_move_back_that_fails_finishes_the_delete(study, monkeypatch) -> None:
    project, sid_of, trash_dir = study
    beta = sid_of["beta.vtt"]
    trash_dir.mkdir()
    shutil.move(str(project / "beta.vtt"), str(trash_dir / "beta.vtt"))
    _moving_journal(
        project,
        [{"from": str(project / "beta.vtt"), "to": str(trash_dir / "beta.vtt"), "where": "trash"}],
        sid=beta)

    def refuse(*a, **k):
        raise OSError("read-only")

    monkeypatch.setattr(sd, "_move_back", refuse)
    assert sd.finish_unfinished(project) == "finished"
    assert _session_gone(project, beta)


def test_a_crash_before_a_move_is_recorded_names_the_file(study, monkeypatch) -> None:
    """The journal names each file before it moves, so none can leave unrecorded."""
    project, sid_of, trash_dir = study
    beta = sid_of["beta.vtt"]
    journal = project / "bristlenose-output" / ".bristlenose" / sd.JOURNAL_NAME
    seen: list[dict] = []

    def trash(path: Path) -> Path:
        seen.append(json.loads(journal.read_text(encoding="utf-8")))
        raise RuntimeError("not an OSError")  # PyObjC can raise anything

    with pytest.raises(sd.DeletionFailedError):
        sd.delete(project, beta, sd.prepare(project, beta).digest, trash=trash)
    assert seen[0]["moves"] == [{"from": str(project / "beta.vtt"), "to": None, "where": None}]
    assert (project / "beta.vtt").exists() and not journal.exists()


def test_a_journal_that_is_not_an_object_is_set_aside(study) -> None:
    project, _, _ = study
    journal = project / "bristlenose-output" / ".bristlenose" / sd.JOURNAL_NAME
    journal.write_text("[]", encoding="utf-8")
    assert sd.finish_unfinished(project) is None
    assert not journal.exists() and journal.with_suffix(".unreadable").exists()


def test_run_and_transcribe_finish_a_cut_off_delete_before_they_scan(study, monkeypatch) -> None:
    """Pin the callers: without this a run reads a half-moved session's files as the session."""
    import bristlenose.cli as cli

    project, _, _ = study
    seen: list[tuple[Path, Path]] = []

    class StopError(Exception):
        pass

    def spy(input_dir: Path, output_dir: Path) -> None:
        seen.append((input_dir, output_dir))
        raise StopError

    monkeypatch.setattr(cli, "_finish_cut_off_delete", spy)
    for command in ("run", "transcribe"):
        result = _cli([command, str(project)])
        assert isinstance(result.exception, StopError), (command, result.output)
    assert [i for i, _ in seen] == [project, project]


def test_the_run_hook_moves_a_cut_off_move_back(study) -> None:
    import bristlenose.cli as cli

    project, sid_of, trash_dir = study
    beta = sid_of["beta.vtt"]
    out = project / "bristlenose-output"
    trash_dir.mkdir()
    moved = trash_dir / "beta.vtt"
    shutil.move(str(project / "beta.vtt"), str(moved))
    (out / ".bristlenose" / sd.JOURNAL_NAME).write_text(json.dumps({
        "version": 1, "session_id": beta, "state": "moving",
        "moves": [{"from": str(project / "beta.vtt"), "to": str(moved), "where": "trash"}],
    }), encoding="utf-8")
    cli._finish_cut_off_delete(project, project / "elsewhere")  # another output: not ours
    assert not (project / "beta.vtt").exists()
    cli._finish_cut_off_delete(project, out)
    assert (project / "beta.vtt").exists()


def test_cli_names_an_unknown_session(study) -> None:
    project, _, _ = study
    r = _cli(["delete-session", str(project), "42", "--yes"])
    assert r.exit_code == 1
    assert "no session 42" in r.output


# ── the serve route ──────────────────────────────────────────────────────


def _client(project: Path):
    from bristlenose.server.app import create_app
    from tests.conftest import AuthTestClient

    return AuthTestClient(create_app(project_dir=project, dev=False))


def test_a_purge_that_failed_in_this_serve_is_finished_by_the_next_preview(
        study, monkeypatch) -> None:
    project, sid_of, trash_dir = study
    monkeypatch.setattr(sd, "has_system_trash", lambda: True)
    monkeypatch.setattr(sd, "system_trash", _fake_trash(trash_dir))
    beta, alpha = sid_of["beta.vtt"], sid_of["alpha.vtt"]
    real = sd._delete_rows
    with _client(project) as client:
        digest = client.get(f"/api/projects/1/sessions/{beta}/deletion").json()["digest"]
        monkeypatch.setattr(sd, "_delete_rows", lambda *a, **k: (_ for _ in ()).throw(
            RuntimeError("database locked")))
        with pytest.raises(RuntimeError):
            client.post(f"/api/projects/1/sessions/{beta}/delete", json={"digest": digest})
        monkeypatch.setattr(sd, "_delete_rows", real)
        # Any preview finishes it, without a restart; then deletes go ahead again.
        assert client.get(f"/api/projects/1/sessions/{alpha}/deletion").json()["refusal"] is None
        ids = {s["session_id"] for s in client.get("/api/projects/1/sessions").json()["sessions"]}
    assert beta not in ids
    assert not (project / "bristlenose-output" / ".bristlenose" / sd.JOURNAL_NAME).exists()


def test_a_start_that_cannot_finish_a_delete_still_opens_the_study(study, monkeypatch) -> None:
    project, sid_of, _ = study
    journal = project / "bristlenose-output" / ".bristlenose" / sd.JOURNAL_NAME
    journal.write_text(json.dumps({"version": 1, "session_id": sid_of["beta.vtt"],
                                   "state": "purging", "moves": []}), encoding="utf-8")
    monkeypatch.setattr(sd, "_finish_purge", lambda *a, **k: (_ for _ in ()).throw(
        PermissionError("people.yaml")))
    # No database yet, so the sessions are there only if the start's import ran.
    for p in (project / "bristlenose-output" / ".bristlenose").glob("bristlenose.db*"):
        p.unlink()
    with _client(project) as client:
        sessions = client.get("/api/projects/1/sessions").json()["sessions"]
    assert len(sessions) == 3
    assert journal.exists()


def test_the_delete_counts_as_busy_while_it_runs(study, monkeypatch) -> None:
    from bristlenose.server import busy

    project, sid_of, trash_dir = study
    monkeypatch.setattr(sd, "has_system_trash", lambda: True)
    seen: list[list[str]] = []

    def trash(path: Path) -> Path:
        seen.append(busy.active_kinds())
        return _fake_trash(trash_dir)(path)

    monkeypatch.setattr(sd, "system_trash", trash)
    beta = sid_of["beta.vtt"]
    with _client(project) as client:
        digest = client.get(f"/api/projects/1/sessions/{beta}/deletion").json()["digest"]
        assert client.post(f"/api/projects/1/sessions/{beta}/delete",
                           json={"digest": digest}).status_code == 200
    assert seen == [["delete"]]
    assert "delete" not in busy.active_kinds()


def test_route_previews_then_deletes(study, monkeypatch) -> None:
    project, sid_of, trash_dir = study
    monkeypatch.setattr(sd, "has_system_trash", lambda: True)
    monkeypatch.setattr(sd, "system_trash", _fake_trash(trash_dir))
    beta = sid_of["beta.vtt"]
    with _client(project) as client:
        preview = client.get(f"/api/projects/1/sessions/{beta}/deletion").json()
        assert preview["refusal"] is None
        assert preview["files"] == [{"path": "beta.vtt", "added_later": False}]
        assert preview["loss"]["starred_quotes"] == 1
        assert preview["quotes"] == 1
        stale = client.post(f"/api/projects/1/sessions/{beta}/delete", json={"digest": "x"})
        assert stale.status_code == 409 and stale.json()["detail"] == sd.REFUSE_CHANGED
        before = client.get("/api/projects/1/condition").json()["data_version"]
        r = client.post(f"/api/projects/1/sessions/{beta}/delete",
                        json={"digest": preview["digest"]})
        assert r.status_code == 200, r.text
        # Every open window refetches when this moves.
        assert client.get("/api/projects/1/condition").json()["data_version"] == before + 1
        assert r.json()["trashed"] == ["beta.vtt"]
        ids = {s["session_id"] for s in client.get("/api/projects/1/sessions").json()["sessions"]}
        assert beta not in ids and ids
    assert _files_holding(project, CANARY) == []


def test_route_refuses_while_autocode_works(study) -> None:
    from bristlenose.server import busy

    project, sid_of, _ = study
    beta = sid_of["beta.vtt"]
    with _client(project) as client:
        digest = client.get(f"/api/projects/1/sessions/{beta}/deletion").json()["digest"]
        with busy.working("autocode"):
            r = client.post(f"/api/projects/1/sessions/{beta}/delete", json={"digest": digest})
        assert r.status_code == 409 and r.json()["detail"] == sd.REFUSE_BUSY
    assert (project / "beta.vtt").exists()


def test_route_names_a_move_that_could_not_be_put_back(study, monkeypatch) -> None:
    project, sid_of, _ = study
    beta = sid_of["beta.vtt"]
    with _client(project) as client:
        digest = client.get(f"/api/projects/1/sessions/{beta}/deletion").json()["digest"]
        for stranded, code in ((True, "files_stranded"), (False, "files_not_moved")):
            def fail(*a, stranded=stranded, **k):
                raise sd.DeletionFailedError("x", stranded=stranded)

            monkeypatch.setattr(sd, "delete", fail)
            r = client.post(f"/api/projects/1/sessions/{beta}/delete", json={"digest": digest})
            assert r.status_code == 500 and r.json()["detail"] == code


def test_serve_start_finishes_a_cut_off_delete(study, monkeypatch) -> None:
    project, sid_of, trash_dir = study
    beta = sid_of["beta.vtt"]
    monkeypatch.setattr(sd, "_delete_rows", lambda *a, **k: (_ for _ in ()).throw(KeyboardInterrupt))
    with pytest.raises(KeyboardInterrupt):
        sd.delete(project, beta, sd.prepare(project, beta).digest, trash=_fake_trash(trash_dir))
    monkeypatch.undo()
    with _client(project) as client:
        ids = {s["session_id"] for s in client.get("/api/projects/1/sessions").json()["sessions"]}
    assert beta not in ids
    assert not (project / "bristlenose-output" / ".bristlenose" / sd.JOURNAL_NAME).exists()


def _no_rescan(monkeypatch) -> None:
    """Recovery acts on what the delete recorded, never on the folder as it stands now."""
    def rescan(*a, **k):
        raise AssertionError("recovery looked at the folder to learn the session's files")

    monkeypatch.setattr(sd, "_session_files", rescan)


def test_finishing_a_delete_never_touches_another_interview(study, monkeypatch) -> None:
    """Found by review (19 Dec 2026): recovery asked the folder which files were the session's,
    and in a study with no registry losing beta renumbered gamma into beta's id, so gamma's
    recording was binned. Recovery now never asks the folder (the stub fails on any look);
    the registry-less case itself is refused before anything moves, pinned by
    test_a_delete_with_no_registry_to_record_it_is_never_finished."""
    project, sid_of, trash_dir = study
    beta = sid_of["beta.vtt"]
    shutil.move(str(project / "beta.vtt"), str(project.parent / "elsewhere.vtt"))
    _moving_journal(project, [{"from": str(project / "beta.vtt"),
                               "to": str(trash_dir / "gone.vtt"), "where": "trash"}], sid=beta)
    _no_rescan(monkeypatch)
    assert sd.finish_unfinished(project) == "finished"
    assert (project / "gamma.vtt").exists()
    assert (project / "alpha.vtt").exists()
    assert not (project / sd.DELETED_DIR_NAME).exists()
    assert _session_gone(project, beta)
    assert not _session_gone(project, sid_of["gamma.vtt"])


def test_a_delete_with_no_registry_to_record_it_is_never_finished(study) -> None:
    """A journal in a study with no registry (written before the delete seeded one, or the
    registry removed by hand) is kept, and nothing moves or is purged: a tombstone alone
    would renumber every other session on the next run."""
    project, sid_of, trash_dir = study
    beta = sid_of["beta.vtt"]
    out = project / "bristlenose-output"
    (out / ".bristlenose" / "sessions.json").unlink()
    shutil.move(str(project / "beta.vtt"), str(project.parent / "elsewhere.vtt"))
    sibling = project / "beta.wav"
    sibling.write_bytes(b"track")
    journal = _moving_journal(
        project, [{"from": str(project / "beta.vtt"), "to": str(trash_dir / "gone.vtt"),
                   "where": "trash"}], files=[project / "beta.vtt", sibling], sid=beta)
    with pytest.raises(RuntimeError):
        sd.finish_unfinished(project)
    assert journal.exists()
    assert sibling.exists()
    assert not _session_gone(project, beta)
    assert not (out / ".bristlenose" / "sessions.json").exists()


def test_a_crash_while_finishing_leaves_no_file_of_the_session_behind(study, monkeypatch) -> None:
    """Found by review: the primary recording lost, its sibling tracks still there, and recovery
    cut off between them. The restart must move the rest from the record, and the forward mark
    must be on disk before the first move."""
    project, sid_of, _ = study
    beta = sid_of["beta.vtt"]
    lost = project / "beta.m4a"  # recorded, moved, and gone since
    tracks = [project / "beta.mp4", project / "beta.wav"]
    for t in tracks:
        t.write_bytes(b"track")
    journal = _moving_journal(
        project, [{"from": str(lost), "to": str(project.parent / "nowhere"), "where": "trash"}],
        files=[lost, *tracks], sid=beta)
    _no_rescan(monkeypatch)
    real = sd._move_to_bin
    moved: list[str] = []

    def cut_off(project_dir, sf):
        if moved:
            raise KeyboardInterrupt  # the process dies here
        assert json.loads(journal.read_text(encoding="utf-8")).get("forward") is True
        moved.append(sf.rel)
        return real(project_dir, sf)

    monkeypatch.setattr(sd, "_move_to_bin", cut_off)
    with pytest.raises(KeyboardInterrupt):
        sd.finish_unfinished(project)
    assert moved == ["beta.mp4"]
    assert json.loads(journal.read_text(encoding="utf-8")).get("forward") is True
    monkeypatch.setattr(sd, "_move_to_bin", real)
    assert sd.finish_unfinished(project) == "finished"
    assert not any(t.exists() for t in tracks)
    assert {p.name for p in (project / sd.DELETED_DIR_NAME).iterdir()} == {"beta.mp4", "beta.wav"}
    assert not journal.exists()


def test_a_delete_cut_off_mid_move_is_finished_from_its_own_record(study) -> None:
    """The delete dies just after a file reaches the Trash, before the journal says where:
    recovery can't put it back, so it finishes, from the files the delete itself recorded."""
    project, sid_of, trash_dir = study
    beta = sid_of["beta.vtt"]
    moving = _fake_trash(trash_dir)

    def dies(path: Path) -> Path:
        moving(path)
        raise KeyboardInterrupt  # the process ends here

    with pytest.raises(KeyboardInterrupt):
        sd.delete(project, beta, sd.prepare(project, beta).digest, trash=dies)
    assert sd.finish_unfinished(project) == "finished"
    assert _session_gone(project, beta)
    assert (trash_dir / "beta.vtt").exists()


def test_a_link_already_put_back_is_back_even_when_its_target_is_gone(study, tmp_path) -> None:
    """Found by review: recovery put back a link, died before clearing the journal, and the
    link's target went away (a drive unplugged). The link is back; reading it as stranded
    finished the delete and purged the session."""
    project, sid_of, trash_dir = study
    beta = sid_of["beta.vtt"]
    target = tmp_path / "unplugged" / "beta.vtt"  # never there now
    (project / "beta.vtt").unlink()
    (project / "beta.vtt").symlink_to(target)
    _moving_journal(project, [{"from": str(project / "beta.vtt"),
                               "to": str(trash_dir / "beta.vtt"), "where": "trash"}], sid=beta)
    assert sd.finish_unfinished(project) == "moved_back"
    assert not _session_gone(project, beta)
    assert (project / "beta.vtt").is_symlink()
    assert not target.parent.exists()


def test_a_stale_recovery_never_writes_over_a_newer_journal(study) -> None:
    """Narrows, not exclusion. Where flock is missing (Windows, a disk that refuses it),
    recovery is best effort (the fail-open ruling). Found by review: a recovery that read s2's
    journal, then resumed after another had finished s2 and a new delete had written s3's,
    overwrote s3's journal and cleared it, so s3's partial moves had no record. Each of
    recovery's writes now goes only over the journal it read."""
    project, sid_of, trash_dir = study
    beta, gamma = sid_of["beta.vtt"], sid_of["gamma.vtt"]
    out = project / "bristlenose-output"
    stale = {"version": 1, "session_id": beta, "state": "moving",
             "files": [_listed(project, project / "beta.vtt")],
             "moves": [{"from": str(project / "lost.vtt"), "to": None, "where": None}]}
    newer = _moving_journal(project, [{"from": str(project / "gamma.vtt"), "to": None,
                                       "where": None}], sid=gamma)
    on_disk = newer.read_text(encoding="utf-8")
    assert sd._finish_claimed(project, out, newer, stale, None) is None
    assert newer.read_text(encoding="utf-8") == on_disk
    assert (project / "beta.vtt").exists()
    assert not _session_gone(project, beta)


def _lost_first(project: Path, tracks: list[Path], **kw) -> Path:
    """A delete cut off after its first file left without trace; ``tracks`` still in place."""
    lost = project / "beta.m4a"
    return _moving_journal(
        project, [{"from": str(lost), "to": str(project.parent / "nowhere"), "where": "trash"}],
        files=[lost, *tracks], **kw)


@pytest.mark.parametrize("replacement", ["file", "folder"])
def test_finishing_a_delete_leaves_alone_what_replaced_a_recorded_file(
        study, replacement) -> None:
    """Found by review: recovery took a recorded path as proof the file was still the
    session's, so another interview saved over it while the app was down went to the bin."""
    project, sid_of, _ = study
    beta = sid_of["beta.vtt"]
    track = project / "beta.wav"
    track.write_bytes(b"track")
    journal = _lost_first(project, [track], sid=beta)
    track.unlink()
    if replacement == "file":
        track.write_bytes(b"another interview, longer")
    else:
        track.mkdir()
        (track / "inside.vtt").write_text("x", encoding="utf-8")
    assert sd.finish_unfinished(project) == "finished"
    assert track.exists()
    assert not (project / sd.DELETED_DIR_NAME / "beta.wav").exists()
    assert not journal.exists()


def test_finishing_a_delete_finds_its_files_under_the_study_as_it_is_now(study, tmp_path) -> None:
    """Found by review: a delete made through a link to the study, the link removed, then
    the study opened at its real path. Recovery skipped the recorded paths, which no longer
    resolved, and left a track behind to be read as a new session."""
    project, sid_of, _ = study
    beta = sid_of["beta.vtt"]
    track = project / "beta.wav"
    track.write_bytes(b"track")
    alias = tmp_path / "alias"
    alias.symlink_to(project)
    journal = _moving_journal(
        project, [{"from": str(alias / "beta.m4a"), "to": str(tmp_path / "nowhere"),
                   "where": "trash"}], files=[project / "beta.m4a", track], sid=beta)
    data = json.loads(journal.read_text(encoding="utf-8"))
    for f in data["files"]:
        f["path"] = str(alias / f["rel"])
    journal.write_text(json.dumps(data), encoding="utf-8")
    alias.unlink()
    assert sd.finish_unfinished(project) == "finished"
    assert not track.exists()
    assert (project / sd.DELETED_DIR_NAME / "beta.wav").exists()


@pytest.mark.parametrize("files", [[], [{}], [{"path": "x"}]])
def test_a_journal_whose_file_list_says_nothing_is_kept(study, files) -> None:
    """Found by review: an empty list, or entries without a path or identity, passed the
    guard meant for a journal that names no files, and the session was purged."""
    project, sid_of, trash_dir = study
    beta = sid_of["beta.vtt"]
    shutil.move(str(project / "beta.vtt"), str(project.parent / "elsewhere.vtt"))
    journal = _moving_journal(
        project, [{"from": str(project / "beta.vtt"), "to": str(trash_dir / "gone.vtt"),
                   "where": "trash"}], sid=beta)
    data = json.loads(journal.read_text(encoding="utf-8"))
    data["files"] = files
    journal.write_text(json.dumps(data), encoding="utf-8")
    assert sd.finish_unfinished(project) == "stranded"
    assert journal.exists()
    assert not _session_gone(project, beta)


def test_finishing_a_delete_moves_a_set_aside_file_too(study) -> None:
    project, sid_of, _ = study
    beta = sid_of["beta.vtt"]
    late = project / "beta late.wav"
    late.write_bytes(b"late")
    journal = _lost_first(project, [], sid=beta)
    data = json.loads(journal.read_text(encoding="utf-8"))
    data["files"].append(_listed(project, late, set_aside=True))
    journal.write_text(json.dumps(data), encoding="utf-8")
    assert sd.finish_unfinished(project) == "finished"
    assert not late.exists()
    assert (project / sd.DELETED_DIR_NAME / "beta late.wav").exists()


def test_a_two_file_delete_cut_off_mid_move_is_finished_from_its_own_record(study) -> None:
    """A real delete of two files dies after the first reaches the Trash, before the journal
    says where: recovery moves the second, which only the delete's own record names."""
    project, sid_of, trash_dir = study
    beta = sid_of["beta.vtt"]
    (project / "beta.wav").write_bytes(b"track")
    preview = sd.prepare(project, beta)
    assert {sf.rel for sf in preview.files} == {"beta.vtt", "beta.wav"}
    moving = _fake_trash(trash_dir)

    def dies(path: Path) -> Path:
        moving(path)
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        sd.delete(project, beta, preview.digest, trash=dies)
    assert sd.finish_unfinished(project) == "finished"
    assert _session_gone(project, beta)
    first, second = (sf.rel for sf in preview.files)
    assert (trash_dir / first).exists()
    assert (project / sd.DELETED_DIR_NAME / second).exists()


def test_a_rewritten_file_holds_the_bytes_its_hash_was_taken_from(tmp_path, monkeypatch) -> None:
    """Text mode on Windows writes each \\n as \\r\\n; the delete records the hash of the text.

    Found by CI on windows-latest (19 Dec 2026): the manifest's content_hash for a rewritten
    intermediate named bytes the file did not hold, so the next run saw a changed cache.
    Windows' default newline translation is simulated here, so the Mac and Linux runs pin it.
    """
    real_fdopen = os.fdopen

    def windows_fdopen(fd, mode="r", *args, newline=None, **kwargs):  # type: ignore[no-untyped-def]
        if "b" not in mode and newline is None:
            newline = "\r\n"
        return real_fdopen(fd, mode, *args, newline=newline, **kwargs)

    monkeypatch.setattr(sd.os, "fdopen", windows_fdopen)
    target = tmp_path / "extracted_quotes.json"
    text = json.dumps({"quotes": [1, 2]}, indent=2) + "\n"
    sd._atomic_write_text(target, text)
    assert target.read_bytes() == text.encode("utf-8")
    assert hash_bytes(target.read_bytes()) == hash_bytes(text.encode("utf-8"))
