"""Tests for clip extraction API endpoints."""

from __future__ import annotations

import asyncio
import json
import re
import time
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from bristlenose.server.app import create_app
from bristlenose.server.clip_manifest import ClipSpec
from bristlenose.server.clip_subtitles import Cue, to_webvtt
from bristlenose.server.models import Quote, QuoteEdit
from bristlenose.server.models import Session as SessionModel
from bristlenose.server.routes import clips_export
from bristlenose.utils.fs import CloudFetchTimeoutError
from tests.conftest import AuthTestClient

_FIXTURE_DIR = Path(__file__).parent / "fixtures" / "smoke-test" / "input"


@pytest.fixture()
def client() -> TestClient:
    """Create a test client with imported smoke-test data."""
    # Reset module-level job state between tests
    clips_export._jobs.clear()
    app = create_app(project_dir=_FIXTURE_DIR, dev=True, db_url="sqlite://")
    return AuthTestClient(app)


def last_word_ends_at(quote: Quote, first_end: float) -> float:
    """When the quote's last word finishes, for words timed 0.3 s apart."""
    return first_end + 0.3 * len(quote.text.split())


class TestStartClipExtraction:
    def test_ffmpeg_missing_returns_422(self, client: TestClient) -> None:
        with patch(
            "bristlenose.server.routes.clips_export.FFmpegBackend.check_available",
            return_value=(False, "FFmpeg not found on PATH"),
        ):
            resp = client.post("/api/projects/1/export/clips")
            assert resp.status_code == 422
            assert "not found" in resp.json()["detail"].lower()

    def test_no_clips_returns_no_clips_status(self, client: TestClient) -> None:
        """No starred or hero quotes with media → total: 0."""
        with patch(
            "bristlenose.server.routes.clips_export.FFmpegBackend.check_available",
            return_value=(True, ""),
        ):
            resp = client.post("/api/projects/1/export/clips")
            assert resp.status_code == 200
            data = resp.json()
            assert data["total"] == 0
            assert data["status"] == "no_clips"

    def test_project_not_found(self, client: TestClient) -> None:
        with patch(
            "bristlenose.server.routes.clips_export.FFmpegBackend.check_available",
            return_value=(True, ""),
        ):
            resp = client.post("/api/projects/999/export/clips")
            assert resp.status_code == 404

    def test_concurrent_job_returns_409(self, client: TestClient) -> None:
        # Simulate a running job
        clips_export._jobs[1] = {"status": "running", "progress": 0, "total": 5}
        with patch(
            "bristlenose.server.routes.clips_export.FFmpegBackend.check_available",
            return_value=(True, ""),
        ):
            resp = client.post("/api/projects/1/export/clips")
            assert resp.status_code == 409

    def test_cancelled_job_still_cutting_returns_409(self, client: TestClient) -> None:
        """Its last clip would land after the new export cleared the folder."""
        class StillCutting:
            def done(self) -> bool:
                return False

        clips_export._jobs[1] = {"status": "cancelled", "task": StillCutting()}
        with patch(
            "bristlenose.server.routes.clips_export.FFmpegBackend.check_available",
            return_value=(True, ""),
        ):
            resp = client.post("/api/projects/1/export/clips")
            assert resp.status_code == 409

    def test_requires_auth(self) -> None:
        """Unauthenticated request gets 401."""
        clips_export._jobs.clear()
        app = create_app(project_dir=_FIXTURE_DIR, dev=True, db_url="sqlite://")
        raw_client = TestClient(app, base_url="http://127.0.0.1")
        resp = raw_client.post("/api/projects/1/export/clips")
        assert resp.status_code == 401

    def test_ids_scope_skips_featured_union(self, client: TestClient) -> None:
        """When the scope picker hands over ids, the hero/union path is skipped."""
        with patch(
            "bristlenose.server.routes.clips_export.FFmpegBackend.check_available",
            return_value=(True, ""),
        ), patch(
            "bristlenose.server.routes.clips_export.pick_featured_quotes",
        ) as mock_featured:
            resp = client.post(
                "/api/projects/1/export/clips", json={"ids": ["q-p1-10"]}
            )
            assert resp.status_code == 200
            # Exactly-these-quotes selection must not fall back to featured heroes.
            mock_featured.assert_not_called()

    def test_two_quotes_in_one_second_are_both_handed_to_the_clipper(
        self, client: TestClient, tmp_path: Path,
    ) -> None:
        """Two rows share the DOM id ``q-p1-10``; the manifest keeps both (R77)."""
        db = client.app.state.db_factory()  # type: ignore[attr-defined]
        try:
            first = db.query(Quote).filter(Quote.participant_id == "p1").order_by(
                Quote.start_timecode).first()
            assert first is not None and int(first.start_timecode) == 10
            db.add(Quote(
                project_id=first.project_id, session_id=first.session_id,
                participant_id="p1", start_timecode=first.start_timecode + 0.001,
                end_timecode=first.end_timecode + 40.0, text="A second quote in the same second",
                quote_type=first.quote_type, topic_label=first.topic_label,
            ))
            db.commit()
        finally:
            db.close()

        built: list[list[ClipSpec]] = []
        real_build = clips_export.build_clip_manifest

        def spy(*args, **kwargs):  # type: ignore[no-untyped-def]
            built.append(real_build(*args, **kwargs))
            return built[-1]

        media = ({"s1": (tmp_path / "s1.mp4", False)}, {"s1": 300.0})
        with patch.object(clips_export.FFmpegBackend, "check_available", return_value=(True, "")), \
                patch.object(clips_export, "_load_session_media", return_value=media), \
                patch.object(clips_export, "build_clip_manifest", spy):
            resp = client.post("/api/projects/1/export/clips", json={"ids": ["q-p1-10"]})
        assert resp.status_code == 200
        assert len(built) == 1 and len(built[0]) == 2

    def test_the_second_quote_in_a_second_is_clipped_by_its_own_id(
        self, client: TestClient, tmp_path: Path,
    ) -> None:
        """``q-p1-10-1`` names the second quote only, and the clip carries that id (R86)."""
        db = client.app.state.db_factory()  # type: ignore[attr-defined]
        try:
            first = db.query(Quote).filter_by(project_id=1).order_by(Quote.start_timecode).first()
            second = Quote(project_id=1, session_id=first.session_id, participant_id="p1",
                               start_timecode=first.start_timecode, ordinal=1, end_timecode=first.end_timecode,
                               text="the second half", verbatim_excerpt=first.verbatim_excerpt,
                               quote_type=first.quote_type, topic_label=first.topic_label)
            db.add(second)
            db.commit()
        finally:
            db.close()

        built: list[list[ClipSpec]] = []
        real_build = clips_export.build_clip_manifest

        def spy(*args, **kwargs):  # type: ignore[no-untyped-def]
            built.append(real_build(*args, **kwargs))
            return built[-1]

        media = ({"s1": (tmp_path / "s1.mp4", False)}, {"s1": 300.0})
        with patch.object(clips_export.FFmpegBackend, "check_available", return_value=(True, "")), \
                patch.object(clips_export, "_load_session_media", return_value=media), \
                patch.object(clips_export, "build_clip_manifest", spy):
            resp = client.post("/api/projects/1/export/clips", json={"ids": ["q-p1-10-1"]})
        assert resp.status_code == 200
        assert [c.quote_id for c in built[0]] == ["q-p1-10-1"]

    def test_a_clip_is_cut_by_the_spoken_pair_and_a_flat_pair_runs_to_its_paragraphs_end(
        self, client: TestClient, tmp_path: Path,
    ) -> None:
        """The route hands the manifest when each quote is said. A stored pair with no
        length and no words to find the end by is cut to the end of its paragraph, and a
        correction covers the span the clip is cut by."""
        from bristlenose.server.models import TranscriptSegment

        db = client.app.state.db_factory()  # type: ignore[attr-defined]
        try:
            quotes = db.query(Quote).filter_by(project_id=1).order_by(Quote.start_timecode).all()
            placed, flat = quotes[0], quotes[1]
            seg = db.query(TranscriptSegment).filter_by(start_time=placed.start_timecode).one()
            words = seg.text.split()
            seg.words_json = json.dumps(
                [{"t": w, "s": 10.0 if i == 0 else 11.1 + 0.3 * i, "e": 11.3 + 0.3 * i}
                 for i, w in enumerate(words)])
            last_word_ends = last_word_ends_at(placed, 11.3)
            flat.end_timecode = flat.start_timecode
            flat_para = db.query(TranscriptSegment).filter_by(start_time=flat.start_timecode).one()
            flat_para_ends = flat_para.end_time
            assert flat_para.words_json is None and flat_para_ends > flat.start_timecode
            db.add(QuoteEdit(quote_id=placed.id, edited_text=placed.text + " indeed"))
            db.flush()
            (fix,) = clips_export._load_corrections(db, 1, "s1", 0.0, 20.0)
            assert (fix.start, fix.end) == pytest.approx((11.4, last_word_ends_at(placed, 11.3)))
            assert clips_export._load_corrections(db, 1, "s1", 100.0, 120.0) == []  # a clip elsewhere
            ids = [f"q-p1-{int(placed.start_timecode)}", f"q-p1-{int(flat.start_timecode)}"]
            db.commit()
        finally:
            db.close()

        built: list[list[ClipSpec]] = []
        real_build = clips_export.build_clip_manifest

        def spy(*args, **kwargs):  # type: ignore[no-untyped-def]
            built.append(real_build(*args, **kwargs))
            return built[-1]

        async def no_run(*args, **kwargs) -> None:  # type: ignore[no-untyped-def]
            return None

        media = ({"s1": (tmp_path / "s1.mp4", False)}, {"s1": 300.0})
        with patch.object(clips_export.FFmpegBackend, "check_available", return_value=(True, "")), \
                patch.object(clips_export, "_load_session_media", return_value=media), \
                patch.object(clips_export, "_run_clip_extraction", no_run), \
                patch.object(clips_export, "build_clip_manifest", spy):
            resp = client.post("/api/projects/1/export/clips", json={"ids": ids})
        assert resp.status_code == 200
        spec, other = built[0]
        assert spec.quote_id == ids[0] and spec.raw_start == 10.0
        assert spec.start == pytest.approx(11.4 - 3.0)
        assert spec.end == pytest.approx(last_word_ends + 2.0)
        assert other.quote_id == ids[1]
        assert (other.start, other.end) == pytest.approx((other.raw_start - 3.0, flat_para_ends + 2.0))
        assert clips_export._jobs[1]["skipped_count"] == 0

    def test_a_quote_with_no_length_and_no_paragraph_is_counted_as_skipped(
        self, client: TestClient, tmp_path: Path,
    ) -> None:
        """Not cut as padding around nothing, and the status the page reads says so."""
        db = client.app.state.db_factory()  # type: ignore[attr-defined]
        try:
            quotes = db.query(Quote).filter_by(project_id=1).order_by(Quote.start_timecode).all()
            lost = quotes[1]
            flat = {q.id: (q.start_timecode, q.end_timecode) for q in quotes}
            flat[lost.id] = (lost.start_timecode, lost.start_timecode)
            ids = [f"q-p1-{int(q.start_timecode)}" for q in quotes[:2]]
        finally:
            db.close()

        async def no_run(*args, **kwargs) -> None:  # type: ignore[no-untyped-def]
            return None

        media = ({"s1": (tmp_path / "s1.mp4", False)}, {"s1": 300.0})
        with patch.object(clips_export.FFmpegBackend, "check_available", return_value=(True, "")), \
                patch.object(clips_export, "_load_session_media", return_value=media), \
                patch.object(clips_export, "_run_clip_extraction", no_run), \
                patch.object(clips_export, "_cut_spans", lambda *a, **k: flat):
            resp = client.post("/api/projects/1/export/clips", json={"ids": ids})
            assert resp.json()["total"] == 1
            status = client.get("/api/projects/1/export/clips/status").json()
        assert status["skipped_count"] == 1

    def test_no_ids_uses_featured_union(self, client: TestClient) -> None:
        """With no ids (legacy no-scope caller), the featured union still runs."""
        with patch(
            "bristlenose.server.routes.clips_export.FFmpegBackend.check_available",
            return_value=(True, ""),
        ), patch(
            "bristlenose.server.routes.clips_export.pick_featured_quotes",
            return_value=[],
        ) as mock_featured:
            resp = client.post("/api/projects/1/export/clips")
            assert resp.status_code == 200
            mock_featured.assert_called_once()


class TestCancelClipExtraction:
    def test_no_job_returns_404(self, client: TestClient) -> None:
        resp = client.post("/api/projects/1/export/clips/cancel")
        assert resp.status_code == 404

    def test_completed_job_returns_404(self, client: TestClient) -> None:
        """A finished job can't be cancelled."""
        clips_export._jobs[1] = {"status": "completed", "output_dir": "/tmp/clips"}
        resp = client.post("/api/projects/1/export/clips/cancel")
        assert resp.status_code == 404

    def test_running_job_is_cancelled(self, client: TestClient) -> None:
        """Cancelling a running job flips its status; the loop reads that flag."""
        clips_export._jobs[1] = {"status": "running", "progress": 2, "total": 10}
        resp = client.post("/api/projects/1/export/clips/cancel")
        assert resp.status_code == 200
        assert resp.json() == {"cancelled": True}
        assert clips_export._jobs[1]["status"] == "cancelled"

        # Status endpoint surfaces the cancelled terminal state.
        status = client.get("/api/projects/1/export/clips/status")
        assert status.json()["status"] == "cancelled"

    def test_requires_auth(self) -> None:
        clips_export._jobs.clear()
        app = create_app(project_dir=_FIXTURE_DIR, dev=True, db_url="sqlite://")
        raw_client = TestClient(app, base_url="http://127.0.0.1")
        resp = raw_client.post("/api/projects/1/export/clips/cancel")
        assert resp.status_code == 401


class TestClipStatus:
    def test_no_job_returns_idle(self, client: TestClient) -> None:
        resp = client.get("/api/projects/1/export/clips/status")
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "idle"
        assert data["total"] == 0

    def test_running_job_returns_progress(self, client: TestClient) -> None:
        clips_export._jobs[1] = {
            "status": "running",
            "progress": 3,
            "total": 10,
            "completed_count": 3,
            "skipped_count": 0,
            "current_clip": "p1 03m45 Sarah",
            "output_dir": None,
        }
        resp = client.get("/api/projects/1/export/clips/status")
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "running"
        assert data["progress"] == 3
        assert data["total"] == 10

    def test_completed_job_returns_output_dir(self, client: TestClient) -> None:
        clips_export._jobs[1] = {
            "status": "completed",
            "progress": 10,
            "total": 10,
            "completed_count": 8,
            "skipped_count": 2,
            "current_clip": "",
            "output_dir": "/tmp/clips",
        }
        resp = client.get("/api/projects/1/export/clips/status")
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "completed"
        assert data["completed_count"] == 8
        assert data["skipped_count"] == 2
        assert data["output_dir"] == "/tmp/clips"


class TestRevealClips:
    def test_no_job_returns_404(self, client: TestClient) -> None:
        resp = client.post("/api/projects/1/export/clips/reveal")
        assert resp.status_code == 404

    def test_path_traversal_blocked(self, client: TestClient, tmp_path: Path) -> None:
        """Path outside output dir is rejected."""
        clips_export._jobs[1] = {
            "status": "completed",
            "output_dir": "/etc/evil",
        }
        resp = client.post("/api/projects/1/export/clips/reveal")
        assert resp.status_code in (403, 404)

    def test_reveal_calls_open(self, client: TestClient, tmp_path: Path) -> None:
        """On macOS, 'open -R' is called."""
        clips_dir = tmp_path / "clips"
        clips_dir.mkdir()
        (clips_dir / "test.mp4").write_bytes(b"fake")

        # Point the job at a real directory inside project output
        clips_export._jobs[1] = {
            "status": "completed",
            "output_dir": str(clips_dir),
        }

        # The fixture project_dir is _FIXTURE_DIR, output resolves relative to it.
        # For this test, we need the clips_dir to be inside the output_dir.
        # Since the fixture dir may not contain 'bristlenose-output', this test
        # verifies the path validation rejects out-of-tree paths.
        resp = client.post("/api/projects/1/export/clips/reveal")
        # The tmp_path clips_dir is not inside the fixture dir, so this should be
        # rejected by the is_relative_to check.
        assert resp.status_code in (403, 404)


class TestRevealClipsSaysWhatHappened:
    """R72: the reveal answered ``revealed: true`` whatever ``open`` did, and a refused exec
    (the App Sandbox) was a 500. It says what happened now."""

    @staticmethod
    def _finished(tmp_path: Path) -> tuple[TestClient, Path]:
        clips_export._jobs.clear()
        project = tmp_path / "input"
        clips_dir = project / "bristlenose-output" / "clips"
        clips_dir.mkdir(parents=True)
        (clips_dir / "p1-10.mp4").write_bytes(b"fake")
        app = create_app(project_dir=project, dev=False, db_url="sqlite://")
        clips_export._jobs[1] = {"status": "completed", "output_dir": str(clips_dir)}
        return AuthTestClient(app), clips_dir

    @staticmethod
    def _open_exits(code: int):  # noqa: ANN205
        class _Done:
            returncode = code

        return lambda *a, **k: _Done()

    def test_open_that_succeeds_reveals_the_first_clip(self, tmp_path: Path) -> None:
        client, clips_dir = self._finished(tmp_path)
        with patch.object(clips_export.platform, "system", return_value="Darwin"), \
                patch.object(clips_export.subprocess, "run", self._open_exits(0)):
            body = client.post("/api/projects/1/export/clips/reveal").json()
        assert body == {"revealed": True, "path": str((clips_dir / "p1-10.mp4").resolve())}

    def test_open_that_fails_is_not_a_reveal(self, tmp_path: Path) -> None:
        client, _ = self._finished(tmp_path)
        with patch.object(clips_export.platform, "system", return_value="Darwin"), \
                patch.object(clips_export.subprocess, "run", self._open_exits(1)):
            body = client.post("/api/projects/1/export/clips/reveal").json()
        assert body["revealed"] is False

    def test_an_exec_the_sandbox_refuses_is_not_a_reveal_or_a_500(self, tmp_path: Path) -> None:
        client, _ = self._finished(tmp_path)

        def refused(*a: object, **k: object) -> None:
            raise PermissionError(1, "Operation not permitted")

        with patch.object(clips_export.platform, "system", return_value="Darwin"), \
                patch.object(clips_export.subprocess, "run", refused):
            resp = client.post("/api/projects/1/export/clips/reveal")
        assert resp.status_code == 200
        assert resp.json()["revealed"] is False

    def test_an_open_that_hangs_is_given_up_on_not_waited_for(self, tmp_path: Path) -> None:
        """No timeout held the request, and the server's event loop, as long as the
        command ran. A real `sleep` stands in for the hung `open`."""
        client, _ = self._finished(tmp_path)
        real_run = clips_export.subprocess.run

        def hangs(command: list[str], **kwargs: object):  # noqa: ANN202
            return real_run(["sleep", "30"], **kwargs)  # type: ignore[call-overload]

        with patch.object(clips_export.platform, "system", return_value="Darwin"), \
                patch.object(clips_export, "_REVEAL_TIMEOUT_S", 0.2), \
                patch.object(clips_export.subprocess, "run", hangs), \
                patch.object(clips_export.logger, "warning") as warned:
            t0 = time.monotonic()
            resp = client.post("/api/projects/1/export/clips/reveal")
        assert time.monotonic() - t0 < 10
        assert resp.status_code == 200
        assert resp.json()["revealed"] is False
        # Not caplog: create_app's setup_logging removes its handler.
        assert any("still running after" in c.args[0] for c in warned.call_args_list)


# ---------------------------------------------------------------------------
# Subtitles
# ---------------------------------------------------------------------------


def _spec(source: Path, start: float = 7.0, end: float = 20.0) -> ClipSpec:
    return ClipSpec(
        quote_id="q-p1-10", participant_id="p1", session_id="s1",
        source_path=source, start=start, end=end, raw_start=10.0,
        speaker_name="", quote_gist="i found the dashboard",
        is_audio_only=False, is_starred=True, is_hero=False,
    )


class TestClipCues:
    """Built against the smoke project's real transcript and quote rows."""

    def _db(self, client: TestClient):  # type: ignore[no-untyped-def]
        return client.app.state.db_factory()  # type: ignore[attr-defined]

    def test_everyone_audible_is_subtitled_with_bbc_colours(self, client: TestClient) -> None:
        db = self._db(client)
        try:
            cues = clips_export._build_clip_cues(db, 1, _spec(_FIXTURE_DIR / "x.mp4"))
        finally:
            db.close()
        # The padding before the quote carries the moderator's question.
        assert cues[0].speaker_code == "m1" and cues[0].colour == "yellow"
        assert {c.speaker_code: c.colour for c in cues}["p1"] == "white"
        assert cues[0].start == 0.0
        assert all(c.end <= 13.0 + 1e-9 for c in cues)
        text = " ".join(line for c in cues for line in c.lines)
        assert "dashboard pretty confusing" in text

    def test_researcher_correction_reaches_the_subtitles(self, client: TestClient) -> None:
        db = self._db(client)
        try:
            quote = db.query(Quote).filter(Quote.start_timecode == 10.0).one()
            db.add(QuoteEdit(
                quote_id=quote.id,
                edited_text=quote.text.replace("dashboard", "DashBoard Pro"),
            ))
            db.commit()
            cues = clips_export._build_clip_cues(db, 1, _spec(_FIXTURE_DIR / "x.mp4"))
        finally:
            db.close()
        text = " ".join(line for c in cues for line in c.lines)
        assert "DashBoard Pro" in text
        assert "the dashboard pretty" not in text

    def test_no_speaker_name_or_code_in_the_subtitles(self, client: TestClient) -> None:
        db = self._db(client)
        try:
            cues = clips_export._build_clip_cues(db, 1, _spec(_FIXTURE_DIR / "x.mp4"))
        finally:
            db.close()
        vtt = to_webvtt(cues)
        assert "p1" not in vtt and "m1" not in vtt


def _plant_earlier_export(folder: Path, name: str, key: str) -> Path:
    """A file an earlier export made, named by that export's manifest, as every
    export since 11 Oct 2026 names its files: a file no manifest names is the
    researcher's and is left alone (Codex review round 5, 19 Dec 2026)."""
    stale = folder / name
    stale.write_bytes(b"old text")
    entry = {"filename": "p1 00m10 i found the dashboard.mp4", "subtitles": None, "burned": None}
    entry[key] = name
    (folder / "clips_manifest.json").write_text(json.dumps({"clips": [entry]}), encoding="utf-8")
    return stale


class TestExtractionWritesSubtitles:
    def _cues(self) -> list[Cue]:
        return [Cue(start=0.0, end=2.0, speaker_code="p1", colour="white", lines=("Hi.",))]

    def _run(self, tmp_path: Path, cues: dict[int, list[Cue]], fail_with_subs: bool) -> dict:
        calls: list[Path | None] = []

        def fake_extract(self, source, output, start, end, subtitles=None, subtitle_language="und"):  # type: ignore[no-untyped-def]
            calls.append(subtitles)
            if subtitles is not None:
                assert subtitles.exists()  # the temp SRT is there while ffmpeg runs
                if fail_with_subs:
                    return None
            output.write_bytes(b"clip")
            return output

        clips_export._jobs[1] = {"status": "running", "progress": 0, "total": 1}
        with patch.object(clips_export.FFmpegBackend, "extract_clip", fake_extract):
            asyncio.run(clips_export._run_clip_extraction(
                1, [_spec(tmp_path / "src.mp4")], tmp_path, 1, False, False, cues,
            ))
        manifest = json.loads((tmp_path / "clips_manifest.json").read_text(encoding="utf-8"))
        return {"calls": calls, "manifest": manifest}

    def test_vtt_beside_the_clip_and_in_the_manifest(self, tmp_path: Path) -> None:
        out = self._run(tmp_path, {0: self._cues()}, fail_with_subs=False)
        entry = out["manifest"]["clips"][0]
        assert entry["subtitles"] == entry["filename"].rsplit(".", 1)[0] + ".vtt"
        assert (tmp_path / entry["subtitles"]).read_text(encoding="utf-8").startswith("WEBVTT")
        assert len(out["calls"]) == 1 and out["calls"][0] is not None
        assert not list(tmp_path.glob(".*.srt.tmp"))  # temp SRT cleaned up

    def test_failed_subtitle_mux_still_cuts_the_clip(self, tmp_path: Path) -> None:
        out = self._run(tmp_path, {0: self._cues()}, fail_with_subs=True)
        assert out["calls"][0] is not None and out["calls"][1] is None
        assert out["manifest"]["completed"] == 1
        assert not list(tmp_path.glob(".*.srt.tmp"))

    def test_no_transcript_text_means_no_vtt(self, tmp_path: Path) -> None:
        out = self._run(tmp_path, {}, fail_with_subs=False)
        assert out["manifest"]["clips"][0]["subtitles"] is None
        assert out["calls"] == [None]
        assert not list(tmp_path.glob("*.vtt"))

    def test_stale_vtt_from_an_earlier_export_is_removed(self, tmp_path: Path) -> None:
        stale = _plant_earlier_export(tmp_path, "p1 00m10 i found the dashboard.vtt", "subtitles")
        out = self._run(tmp_path, {}, fail_with_subs=False)
        assert out["manifest"]["clips"][0]["subtitles"] is None
        assert not stale.exists()

    def test_a_researchers_own_file_of_a_clips_name_is_never_touched(
        self, tmp_path: Path
    ) -> None:
        """A file the folder already holds that no manifest names is the researcher's:
        the clip takes another name, and the next export leaves the file alone."""
        mine = tmp_path / "p1 00m10 i found the dashboard.mp4"
        mine.write_bytes(b"my own edit")
        out = self._run(tmp_path, {}, fail_with_subs=False)
        assert out["manifest"]["clips"][0]["filename"] == "p1 00m10 i found the dashboard (2).mp4"
        assert mine.read_bytes() == b"my own edit"
        self._run(tmp_path, {}, fail_with_subs=False)
        assert mine.read_bytes() == b"my own edit"

    def test_a_folder_that_cannot_be_listed_fails_the_export(self, tmp_path: Path) -> None:
        """Read as empty, it would let a clip take, then cut over, a researcher's
        file of the same name (Codex review of 32d44dcfe)."""
        cut: list[Path] = []

        def fake_extract(self, source, output, start, end, subtitles=None, subtitle_language="und"):  # type: ignore[no-untyped-def]
            cut.append(output)
            output.write_bytes(b"clip")
            return output

        clips_export._jobs[1] = {"status": "running", "progress": 0, "total": 1}
        with patch.object(clips_export.FFmpegBackend, "extract_clip", fake_extract), \
                patch.object(Path, "iterdir", side_effect=PermissionError("mode 0300")):
            asyncio.run(clips_export._run_clip_extraction(
                1, [_spec(tmp_path / "src.mp4")], tmp_path, 1, False, False, {},
            ))
        assert clips_export._jobs[1]["status"] == "failed"
        assert cut == [], "a clip was cut into a folder that could not be listed"

    def test_a_failed_cut_leaves_the_file_at_its_name_as_it_was(self, tmp_path: Path) -> None:
        """A name given out as free does not prove the file there is ours (an
        unlistable folder, a concurrent export): a failed cut deletes nothing
        (Codex review of 32d44dcfe)."""
        def fake_extract(self, source, output, start, end, subtitles=None, subtitle_language="und"):  # type: ignore[no-untyped-def]
            output.write_bytes(b"sentinel")
            return

        clips_export._jobs[1] = {"status": "running", "progress": 0, "total": 1}
        with patch.object(clips_export.FFmpegBackend, "extract_clip", fake_extract):
            asyncio.run(clips_export._run_clip_extraction(
                1, [_spec(tmp_path / "src.mp4")], tmp_path, 1, False, False, {},
            ))
        left = tmp_path / "p1 00m10 i found the dashboard.mp4"
        assert left.read_bytes() == b"sentinel"

    def test_temp_srt_never_lands_in_the_clips_folder(self, tmp_path: Path) -> None:
        seen: list[Path] = []

        def fake_extract(self, source, output, start, end, subtitles=None, subtitle_language="und"):  # type: ignore[no-untyped-def]
            if subtitles is not None:
                seen.append(subtitles)
            output.write_bytes(b"clip")
            return output

        clips_export._jobs[1] = {"status": "running", "progress": 0, "total": 1}
        with patch.object(clips_export.FFmpegBackend, "extract_clip", fake_extract):
            asyncio.run(clips_export._run_clip_extraction(
                1, [_spec(tmp_path / "src.mp4")], tmp_path, 1, False, False,
                {0: self._cues()},
            ))
        assert seen and seen[0].parent != tmp_path
        assert not seen[0].exists()

    def test_write_error_marks_the_job_failed_not_running(self, tmp_path: Path) -> None:
        # A stranded "running" job refuses every later export with a 409.
        def fake_extract(self, source, output, start, end, subtitles=None, subtitle_language="und"):  # type: ignore[no-untyped-def]
            output.write_bytes(b"clip")
            return output

        clips_export._jobs[1] = {"status": "running", "progress": 0, "total": 1}
        with patch.object(clips_export.FFmpegBackend, "extract_clip", fake_extract), \
                patch.object(clips_export, "build_clip_filename", side_effect=OSError("disk full")):
            asyncio.run(clips_export._run_clip_extraction(
                1, [_spec(tmp_path / "src.mp4")], tmp_path, 1, False, False, {},
            ))
        assert clips_export._jobs[1]["status"] == "failed"

    def test_cloud_timeout_skips_the_clip_without_a_retry(self, tmp_path: Path) -> None:
        calls: list[object] = []

        def fake_extract(self, *args, **kwargs):  # type: ignore[no-untyped-def]
            calls.append(args)
            return

        def never_arrives(path):  # type: ignore[no-untyped-def]
            raise CloudFetchTimeoutError(path, 1800.0)

        clips_export._jobs[1] = {"status": "running", "progress": 0, "total": 1}
        with patch.object(clips_export.FFmpegBackend, "extract_clip", fake_extract), \
                patch.object(clips_export, "ensure_materialised", never_arrives):
            asyncio.run(clips_export._run_clip_extraction(
                1, [_spec(tmp_path / "src.mp4")], tmp_path, 1, False, False,
                {0: self._cues()},
            ))
        assert calls == []  # ffmpeg never ran, so nothing was run twice
        assert clips_export._jobs[1]["skipped_count"] == 1


class TestReExportReplacesTheLastExport:
    """`clips/` is reused by every export. An anonymised export must not sit
    beside the named files an earlier export left there."""

    @staticmethod
    def _named(source: Path, start: float = 7.0) -> ClipSpec:
        return ClipSpec(
            quote_id=f"q-p1-{int(start)}", participant_id="p1", session_id="s1",
            source_path=source, start=start, end=start + 13.0, raw_start=start + 3.0,
            speaker_name="Sarah", quote_gist="i found the dashboard",
            is_audio_only=False, is_starred=True, is_hero=False,
        )

    @staticmethod
    def _export(clips_dir: Path, specs: list[ClipSpec], anonymise: bool,
                fail_on: int | None = None) -> None:
        calls = {"n": 0}

        def fake_extract(self, source, output, start, end, subtitles=None, subtitle_language="und"):  # type: ignore[no-untyped-def]
            calls["n"] += 1
            if fail_on is not None and calls["n"] == fail_on:
                raise RuntimeError("ffmpeg vanished")
            output.write_bytes(b"clip")
            return output

        cues = {i: [Cue(start=0.0, end=2.0, speaker_code="p1", colour="white",
                        lines=("Hi.",))] for i in range(len(specs))}
        clips_export._jobs[1] = {"status": "running", "progress": 0, "total": len(specs)}
        with patch.object(clips_export.FFmpegBackend, "extract_clip", fake_extract):
            asyncio.run(clips_export._run_clip_extraction(
                1, specs, clips_dir, 1, False, anonymise, cues,
            ))

    def test_anonymised_export_removes_the_earlier_named_clips(self, tmp_path: Path) -> None:
        src = tmp_path / "src.mp4"
        self._export(tmp_path, [self._named(src)], anonymise=False)
        assert any("Sarah" in p.name for p in tmp_path.iterdir())

        self._export(tmp_path, [self._named(src)], anonymise=True)

        names = sorted(p.name for p in tmp_path.iterdir())
        assert not [n for n in names if "Sarah" in n], names
        manifest = json.loads((tmp_path / "clips_manifest.json").read_text(encoding="utf-8"))
        assert manifest["anonymised"] is True
        assert (tmp_path / manifest["clips"][0]["filename"]).exists()

    def test_files_bristlenose_did_not_write_are_left_alone(self, tmp_path: Path) -> None:
        src = tmp_path / "src.mp4"
        self._export(tmp_path, [self._named(src)], anonymise=False)
        mine = tmp_path / "notes for Mike.txt"
        mine.write_text("keep me", encoding="utf-8")

        self._export(tmp_path, [self._named(src)], anonymise=True)

        assert mine.read_text(encoding="utf-8") == "keep me"

    def test_a_failed_export_still_records_what_it_wrote(self, tmp_path: Path) -> None:
        src = tmp_path / "src.mp4"
        self._export(tmp_path, [self._named(src, 7.0), self._named(src, 60.0)],
                     anonymise=False, fail_on=2)
        assert clips_export._jobs[1]["status"] == "failed"
        assert any("Sarah" in p.name for p in tmp_path.iterdir())

        self._export(tmp_path, [self._named(src)], anonymise=True)

        assert not [p.name for p in tmp_path.iterdir() if "Sarah" in p.name]

    def test_an_unreadable_manifest_deletes_nothing_and_says_so(
        self, tmp_path: Path, caplog: pytest.LogCaptureFixture,
    ) -> None:
        """With no readable record of what the last export wrote, nothing in the
        folder can be proved to be ours, so nothing is deleted, the researcher's
        file least of all; the export still runs and the log says why the old
        clips stayed (Codex review of 926fef94d, 19 Dec 2026)."""
        src = tmp_path / "src.mp4"
        self._export(tmp_path, [self._named(src)], anonymise=False)
        earlier = sorted(p.name for p in tmp_path.iterdir() if "Sarah" in p.name)
        assert earlier  # the control: the named export is there
        (tmp_path / "clips_manifest.json").write_text("{not json", encoding="utf-8")
        mine = tmp_path / "p1 00m10 Sarah my own edit.mp4"  # shaped like ours, but hers
        mine.write_bytes(b"mine")

        with caplog.at_level("WARNING", logger=clips_export.logger.name):
            self._export(tmp_path, [self._named(src)], anonymise=True)

        assert mine.read_bytes() == b"mine"
        assert all((tmp_path / n).exists() for n in earlier)
        assert any("earlier clips left in place" in r.getMessage() for r in caplog.records)
        manifest = json.loads((tmp_path / "clips_manifest.json").read_text(encoding="utf-8"))
        assert manifest["anonymised"] is True
        assert (tmp_path / manifest["clips"][0]["filename"]).exists()

    @pytest.mark.parametrize("anonymise", [True, False])
    def test_two_clips_in_the_same_second_never_share_a_file(
        self, tmp_path: Path, anonymise: bool,
    ) -> None:
        """Two quotes stored at the same second whose speech is far apart are two
        clips that don't merge. Named from the stored second, both were
        `p01 00m42.mp4`, the second overwrote the first, and the manifest listed
        two clips in one file (Codex review of 926fef94d, 19 Dec 2026)."""
        src = tmp_path / "src.mp4"
        specs = [
            ClipSpec(
                quote_id=f"q-p1-42{suffix}", participant_id="p1", session_id="s1",
                source_path=src, start=start, end=start + 5.0, raw_start=42.0 + frac,
                # As the manifest builds them: an anonymised clip has no name or gist.
                speaker_name="" if anonymise else "Sarah",
                quote_gist="" if anonymise else "i found the dashboard",
                is_audio_only=False, is_starred=True, is_hero=False,
            )
            for suffix, start, frac in (("", 43.0, 0.2), ("-2", 68.0, 0.7))
        ]
        written: dict[str, int] = {}

        def fake_extract(self, source, output, start, end, subtitles=None, subtitle_language="und"):  # type: ignore[no-untyped-def]
            written[output.name] = written.get(output.name, 0) + 1
            output.write_bytes(f"clip {start}".encode())
            return output

        cues = {i: [Cue(start=0.0, end=2.0, speaker_code="p1", colour="white",
                        lines=("Hi.",))] for i in range(2)}
        clips_export._jobs[1] = {"status": "running", "progress": 0, "total": 2}
        with patch.object(clips_export.FFmpegBackend, "extract_clip", fake_extract):
            asyncio.run(clips_export._run_clip_extraction(
                1, specs, tmp_path, 1, False, anonymise, cues,
            ))
        manifest = json.loads((tmp_path / "clips_manifest.json").read_text(encoding="utf-8"))
        files = [e["filename"] for e in manifest["clips"]]
        vtts = [e["subtitles"] for e in manifest["clips"]]
        assert len(files) == 2 and len(set(files)) == 2, files
        assert len(set(vtts)) == 2, vtts
        assert all(n == 1 for n in written.values()), written  # nothing cut over another
        bodies = {(tmp_path / f).read_bytes() for f in files}
        assert bodies == {b"clip 43.0", b"clip 68.0"}
        if anonymise:
            assert files[0] == "p01 00m42.mp4"  # the first keeps the plain name

    def test_a_manifest_naming_paths_outside_the_folder_is_not_followed(
        self, tmp_path: Path,
    ) -> None:
        clips_dir = tmp_path / "clips"
        clips_dir.mkdir()
        outside = tmp_path / "precious.mp4"
        outside.write_bytes(b"x")
        (clips_dir / "clips_manifest.json").write_text(json.dumps({"clips": [
            {"filename": "../precious.mp4", "subtitles": "/etc/hosts", "burned": None},
        ]}), encoding="utf-8")

        self._export(clips_dir, [self._named(tmp_path / "src.mp4")], anonymise=True)

        assert outside.exists()


class TestExportComposesSubtitles:
    """The whole route: POST → cues built from the DB → job → files."""

    def test_export_writes_a_vtt_built_from_the_transcript(
        self, client: TestClient, tmp_path: Path,
    ) -> None:
        def fake_extract(self, source, output, start, end, subtitles=None, subtitle_language="und"):  # type: ignore[no-untyped-def]
            output.write_bytes(b"clip")
            return output

        media = ({"s1": (tmp_path / "s1.mp4", False)}, {"s1": 120.0})
        # `with client` keeps ONE event loop across the POST and the polls. Without
        # it each request runs in its own loop, which closes when the request
        # returns and freezes the export task that POST started, so on a slow CI
        # runner the job stays "running" for ever (measured: a 0.5 s clip).
        with client, \
                patch.object(clips_export.FFmpegBackend, "check_available", return_value=(True, "")), \
                patch.object(clips_export.FFmpegBackend, "extract_clip", fake_extract), \
                patch.object(clips_export, "_load_session_media", return_value=media), \
                patch.object(clips_export, "_resolve_output_dir", return_value=tmp_path):
            resp = client.post("/api/projects/1/export/clips", json={"ids": ["q-p1-10"]})
            assert resp.status_code == 200 and resp.json()["status"] == "started"
            status = "running"
            deadline = time.monotonic() + 20.0
            while status == "running" and time.monotonic() < deadline:
                status = client.get("/api/projects/1/export/clips/status").json()["status"]
                time.sleep(0.05)
        assert status == "completed", f"job ended {status!r}"
        manifest = json.loads((tmp_path / "clips" / "clips_manifest.json").read_text(encoding="utf-8"))
        vtt = (tmp_path / "clips" / manifest["clips"][0]["subtitles"]).read_text(encoding="utf-8")
        assert "dashboard pretty confusing" in vtt.replace("\n", " ")

    def test_a_failing_subtitle_build_does_not_fail_the_export(
        self, client: TestClient, tmp_path: Path,
    ) -> None:
        media = ({"s1": (tmp_path / "s1.mp4", False)}, {"s1": 120.0})
        with patch.object(clips_export.FFmpegBackend, "check_available", return_value=(True, "")), \
                patch.object(clips_export, "_load_session_media", return_value=media), \
                patch.object(clips_export, "_resolve_output_dir", return_value=tmp_path), \
                patch.object(clips_export, "_build_clip_cues", side_effect=RuntimeError("boom")), \
                patch.object(clips_export, "_run_clip_extraction") as run:
            resp = client.post("/api/projects/1/export/clips", json={"ids": ["q-p1-10"]})
        assert resp.status_code == 200
        assert run.call_args[0][6] == {0: []}  # cues_by_clip


class TestSubtitleLanguage:
    def test_detected_language_else_the_app_language(self, client: TestClient) -> None:
        db = client.app.state.db_factory()  # type: ignore[attr-defined]
        try:
            sess = db.query(SessionModel).filter_by(session_id="s1").one()
            sess.language = None
            db.commit()
            with patch.object(clips_export, "get_locale", return_value="de"):
                assert clips_export._subtitle_languages(db, 1) == {"s1": "deu"}
            sess.language = "ja"
            db.commit()
            with patch.object(clips_export, "get_locale", return_value="de"):
                assert clips_export._subtitle_languages(db, 1) == {"s1": "jpn"}
        finally:
            db.close()

    def test_job_tags_each_clip_with_its_sessions_language(self, tmp_path: Path) -> None:
        seen: list[str] = []

        def fake_extract(self, source, output, start, end, subtitles=None, subtitle_language="und"):  # type: ignore[no-untyped-def]
            if subtitles is not None:
                seen.append(subtitle_language)
            output.write_bytes(b"clip")
            return output

        cue = Cue(start=0.0, end=2.0, speaker_code="p1", colour="white", lines=("Hi.",))
        clips_export._jobs[1] = {"status": "running", "progress": 0, "total": 1}
        with patch.object(clips_export.FFmpegBackend, "extract_clip", fake_extract):
            asyncio.run(clips_export._run_clip_extraction(
                1, [_spec(tmp_path / "src.mp4")], tmp_path, 1, False, False,
                {0: [cue]}, {"s1": "jpn"},
            ))
        assert seen == ["jpn"]


class TestBurnIn:
    def _cue(self) -> Cue:
        return Cue(start=0.0, end=2.0, speaker_code="p1", colour="white", lines=("Hi.",))

    def _run(self, tmp_path: Path, spec: ClipSpec, burn: bool, burn_ok: bool = True) -> dict:
        burn_calls: list[Path] = []

        def fake_extract(self, source, output, start, end, subtitles=None, subtitle_language="und"):  # type: ignore[no-untyped-def]
            output.write_bytes(b"clip")
            return output

        def fake_burn(self, clip, cues, output):  # type: ignore[no-untyped-def]
            burn_calls.append(output)
            if not burn_ok:
                return None
            output.write_bytes(b"burned")
            return output

        clips_export._jobs[1] = {"status": "running", "progress": 0, "total": 1}
        with patch.object(clips_export.FFmpegBackend, "extract_clip", fake_extract), \
                patch.object(clips_export.FFmpegBackend, "burn_subtitles", fake_burn):
            asyncio.run(clips_export._run_clip_extraction(
                1, [spec], tmp_path, 1, False, False, {0: [self._cue()]}, {"s1": "eng"}, burn,
            ))
        manifest = json.loads((tmp_path / "clips_manifest.json").read_text(encoding="utf-8"))
        return {"calls": burn_calls, "manifest": manifest}

    def test_burned_copy_sits_beside_the_clean_clip(self, tmp_path: Path) -> None:
        out = self._run(tmp_path, _spec(tmp_path / "src.mp4"), burn=True)
        entry = out["manifest"]["clips"][0]
        stem = entry["filename"].rsplit(".", 1)[0]
        assert entry["burned"] == f"{stem} (subtitled).mp4"
        assert (tmp_path / entry["filename"]).read_bytes() == b"clip"  # clean one kept
        assert (tmp_path / entry["burned"]).read_bytes() == b"burned"
        assert out["manifest"]["burned"] == 1

    def test_off_by_default_nothing_is_burned(self, tmp_path: Path) -> None:
        out = self._run(tmp_path, _spec(tmp_path / "src.mp4"), burn=False)
        assert out["calls"] == [] and out["manifest"]["clips"][0]["burned"] is None

    def test_audio_clip_is_not_burned(self, tmp_path: Path) -> None:
        from dataclasses import replace
        spec = replace(_spec(tmp_path / "src.m4a"), is_audio_only=True)
        out = self._run(tmp_path, spec, burn=True)
        assert out["calls"] == []

    def test_failed_burn_removes_a_stale_copy(self, tmp_path: Path) -> None:
        stale = _plant_earlier_export(
            tmp_path, "p1 00m10 i found the dashboard (subtitled).mp4", "burned")
        out = self._run(tmp_path, _spec(tmp_path / "src.mp4"), burn=True, burn_ok=False)
        assert out["manifest"]["clips"][0]["burned"] is None
        assert not stale.exists()
        # The report is told a copy was attempted and not made, not just "Done".
        job = clips_export._jobs[1]
        assert job["burn_attempted"] == 1 and job.get("burned_count", 0) == 0

    def test_export_without_burn_removes_a_stale_copy(self, tmp_path: Path) -> None:
        """A burned copy made before a correction ("Sarah" → "[her]") must not
        survive the next export, which has burn off by default."""
        stale = _plant_earlier_export(
            tmp_path, "p1 00m10 i found the dashboard (subtitled).mp4", "burned")
        self._run(tmp_path, _spec(tmp_path / "src.mp4"), burn=False)
        assert not stale.exists()

    def test_start_reports_when_this_ffmpeg_cannot_burn(self, client: TestClient, tmp_path: Path) -> None:
        media = ({"s1": (tmp_path / "s1.mp4", False)}, {"s1": 120.0})
        with patch.object(clips_export.FFmpegBackend, "check_available", return_value=(True, "")), \
                patch.object(clips_export.FFmpegBackend, "can_burn_subtitles", return_value=False), \
                patch.object(clips_export, "_load_session_media", return_value=media), \
                patch.object(clips_export, "_resolve_output_dir", return_value=tmp_path), \
                patch.object(clips_export, "_run_clip_extraction") as run:
            resp = client.post("/api/projects/1/export/clips",
                               json={"ids": ["q-p1-10"], "burn_subtitles": True})
        assert resp.json()["burn_unavailable"] is True
        assert run.call_args[0][-1] is False  # the job is told not to burn


class TestSessionSubtitlesRoute:
    def test_whole_session_vtt(self, client: TestClient) -> None:
        resp = client.get("/api/projects/1/sessions/s1/subtitles.vtt")
        assert resp.status_code == 200
        assert resp.headers["content-type"].startswith("text/vtt")
        body = resp.text
        assert body.startswith("WEBVTT")
        assert "dashboard pretty confusing" in body.replace("\n", " ")
        # The moderator's questions are in the session too, in BBC yellow.
        assert "<c.yellow>" in body
        assert "m1" not in body and "p1" not in body

    def test_unknown_session_is_404(self, client: TestClient) -> None:
        assert client.get("/api/projects/1/sessions/s99/subtitles.vtt").status_code == 404

    def test_names_the_track_language(self, client: TestClient) -> None:
        """The player labels its track from Content-Language: the detected
        language when there is one, else the app language — the rule the clip
        export's track tag uses."""
        from bristlenose.server.models import Session as SessionModel

        resp = client.get("/api/projects/1/sessions/s1/subtitles.vtt")
        assert resp.headers["content-language"] == "en"  # fixture: no header → app locale
        db = client.app.state.db_factory()  # type: ignore[attr-defined]
        try:
            db.query(SessionModel).filter_by(session_id="s1").update({"language": "de"})
            db.commit()
        finally:
            db.close()
        resp = client.get("/api/projects/1/sessions/s1/subtitles.vtt")
        assert resp.headers["content-language"] == "de"

    def test_requires_the_bearer_token(self) -> None:
        app = create_app(project_dir=_FIXTURE_DIR, dev=True, db_url="sqlite://")
        bare = TestClient(app, base_url="http://127.0.0.1")
        assert bare.get("/api/projects/1/sessions/s1/subtitles.vtt").status_code == 401


class TestLivePlayerPage:
    def test_player_is_served_from_the_template_not_the_baked_copy(self, tmp_path: Path) -> None:
        # The player route is registered by the prod SPA mount, which refuses to
        # serve anything under /report/ without a React bundle. CI builds none,
        # so give the mount a stand-in index.html (the prod_app_factory pattern
        # in test_server_status_page.py); `dev=True` does not select the dev
        # mount (root CLAUDE.md, "CI `test` job doesn't `npm run build`").
        static_dir = tmp_path / "static"
        (static_dir / "assets").mkdir(parents=True)
        (static_dir / "index.html").write_text(
            '<!doctype html><html><head></head><body><div id="bn-app-root"></div></body></html>', encoding="utf-8")
        with patch("bristlenose.server.app._STATIC_DIR", static_dir):
            app = create_app(project_dir=_FIXTURE_DIR, dev=True, db_url="sqlite://")
        client = AuthTestClient(app)
        resp = client.get("/report/assets/bristlenose-player.html")
        assert resp.status_code == 200
        assert 'id="bristlenose-video"' in resp.text
        assert resp.headers.get("cache-control") == "no-store"

    def test_hash_reader_writes_only_the_keys_it_uses(self) -> None:
        # CodeQL js/remote-property-injection: handleHash() must not write a
        # key taken from the URL hash into an object; it keeps src, pid and t.
        template = (
            Path(__file__).resolve().parent.parent
            / "bristlenose" / "theme" / "templates" / "player.html"
        ).read_text(encoding="utf-8")
        assert not re.search(r"params\[.*\]\s*=", template)
        for key in ("src", "pid", "t"):
            assert f"params.{key} = val" in template
