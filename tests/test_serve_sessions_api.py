"""Tests for the sessions API endpoint."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from bristlenose.server.app import create_app
from tests.conftest import AuthTestClient

_FIXTURE_DIR = Path(__file__).parent / "fixtures" / "smoke-test" / "input"


@pytest.fixture()
def client() -> TestClient:
    """Create a test client with imported smoke-test data."""
    app = create_app(project_dir=_FIXTURE_DIR, dev=True, db_url="sqlite://")
    return AuthTestClient(app)


@pytest.fixture()
def client_empty() -> TestClient:
    """Create a test client with no project data."""
    app = create_app(dev=True, db_url="sqlite://")
    return AuthTestClient(app)


class TestSessionsEndpoint:
    def test_returns_200(self, client: TestClient) -> None:
        resp = client.get("/api/projects/1/sessions")
        assert resp.status_code == 200

    def test_returns_sessions_list(self, client: TestClient) -> None:
        data = client.get("/api/projects/1/sessions").json()
        assert "sessions" in data
        assert "moderator_names" in data
        assert "observer_names" in data
        assert "source_folder_uri" in data

    def test_session_count(self, client: TestClient) -> None:
        data = client.get("/api/projects/1/sessions").json()
        assert len(data["sessions"]) == 1

    def test_session_fields(self, client: TestClient) -> None:
        data = client.get("/api/projects/1/sessions").json()
        session = data["sessions"][0]
        assert session["session_id"] == "s1"
        assert session["session_number"] == 1
        assert session["duration_seconds"] == 78.0
        assert session["session_date"] is not None

    def test_session_speakers(self, client: TestClient) -> None:
        data = client.get("/api/projects/1/sessions").json()
        session = data["sessions"][0]
        speakers = session["speakers"]
        assert len(speakers) == 2
        codes = {sp["speaker_code"] for sp in speakers}
        assert codes == {"m?", "p1"}  # route C: nothing names the smoke fixture's moderator

    def test_speaker_roles(self, client: TestClient) -> None:
        data = client.get("/api/projects/1/sessions").json()
        speakers = data["sessions"][0]["speakers"]
        roles = {sp["slot_code"]: sp["role"] for sp in speakers}
        assert roles["m1"] == "researcher"
        assert roles["p1"] == "participant"

    def test_speaker_ordering(self, client: TestClient) -> None:
        """Moderators should come before participants."""
        data = client.get("/api/projects/1/sessions").json()
        speakers = data["sessions"][0]["speakers"]
        assert speakers[0]["slot_code"] == "m1"
        assert speakers[1]["slot_code"] == "p1"

    def test_journey_labels(self, client: TestClient) -> None:
        data = client.get("/api/projects/1/sessions").json()
        session = data["sessions"][0]
        # p1 has quotes in Dashboard and Search clusters
        assert "Dashboard" in session["journey_labels"]
        assert "Search" in session["journey_labels"]

    def test_journey_label_order(self, client: TestClient) -> None:
        """Journey labels should be ordered by cluster display_order."""
        data = client.get("/api/projects/1/sessions").json()
        session = data["sessions"][0]
        labels = session["journey_labels"]
        # Dashboard has display_order=1, Search has display_order=2
        assert labels.index("Dashboard") < labels.index("Search")

    def test_journey_steps_carry_anchors(self, client: TestClient) -> None:
        """Each journey step has a label + start_seconds deep-link anchor."""
        data = client.get("/api/projects/1/sessions").json()
        session = data["sessions"][0]
        journey = session["journey"]
        # Parallel to journey_labels — same labels, same order.
        assert [s["label"] for s in journey] == session["journey_labels"]
        for step in journey:
            assert isinstance(step["start_seconds"], (int, float))
            assert step["start_seconds"] >= 0

    def test_journey_anchor_is_earliest_quote(self, client: TestClient) -> None:
        """A screen's anchor is its earliest quote start-timecode.

        Fixture p1 quotes: Dashboard q-p1-10 (10s) + q-p1-26 (26s),
        Search q-p1-46 (46s). So Dashboard anchors at 10, Search at 46.
        """
        data = client.get("/api/projects/1/sessions").json()
        session = data["sessions"][0]
        anchors = {s["label"]: s["start_seconds"] for s in session["journey"]}
        assert anchors["Dashboard"] == 10
        assert anchors["Search"] == 46

    def test_sentiment_counts(self, client: TestClient) -> None:
        data = client.get("/api/projects/1/sessions").json()
        session = data["sessions"][0]
        sentiments = session["sentiment_counts"]
        # From the fixture: confusion, frustration, delight, frustration
        assert "confusion" in sentiments
        assert "frustration" in sentiments
        assert "delight" in sentiments

    def test_source_files(self, client: TestClient) -> None:
        data = client.get("/api/projects/1/sessions").json()
        session = data["sessions"][0]
        assert len(session["source_files"]) == 1
        sf = session["source_files"][0]
        assert sf["file_type"] == "subtitle_vtt"
        assert "Session 1.vtt" in sf["filename"]

    def test_has_media_flags(self, client: TestClient) -> None:
        data = client.get("/api/projects/1/sessions").json()
        session = data["sessions"][0]
        # VTT files don't set has_media
        assert session["has_media"] is False
        assert session["has_video"] is False

    def test_source_folder_uri(self, client: TestClient) -> None:
        data = client.get("/api/projects/1/sessions").json()
        uri = data["source_folder_uri"]
        assert uri.startswith("file:///")
        assert "smoke-test" in uri or "input" in uri


class TestSessionsErrors:
    def test_404_nonexistent_project(self, client: TestClient) -> None:
        resp = client.get("/api/projects/999/sessions")
        assert resp.status_code == 404

    def test_404_on_empty_db(self, client_empty: TestClient) -> None:
        resp = client_empty.get("/api/projects/1/sessions")
        assert resp.status_code == 404


class TestSessionsResponseShape:
    """Verify the response matches the Pydantic models exactly."""

    def test_session_has_all_fields(self, client: TestClient) -> None:
        data = client.get("/api/projects/1/sessions").json()
        session = data["sessions"][0]
        expected_keys = {
            "session_id",
            "session_number",
            "session_date",
            "duration_seconds",
            "has_media",
            "has_video",
            "thumbnail_url",
            "speakers",
            "empty_speakers",
            "journey_labels",
            "journey",
            "sentiment_counts",
            "source_files",
            "needs_reanalysis",
            "state",
            "failure_reason",
        }
        assert set(session.keys()) == expected_keys

    def test_speaker_has_all_fields(self, client: TestClient) -> None:
        data = client.get("/api/projects/1/sessions").json()
        speaker = data["sessions"][0]["speakers"][0]
        expected_keys = {
            "speaker_code", "name", "role", "name_confirmed", "full_name", "short_name",
            "slot_code", "person", "paragraphs",
        }
        assert set(speaker.keys()) == expected_keys

    def test_source_file_has_all_fields(self, client: TestClient) -> None:
        data = client.get("/api/projects/1/sessions").json()
        sf = data["sessions"][0]["source_files"][0]
        expected_keys = {"path", "file_type", "filename"}
        assert set(sf.keys()) == expected_keys


class TestFailedSessionRows:
    """BR-15: a finished project lists the sessions that produced no transcript."""

    @staticmethod
    def _project(tmp_path: Path, *, reason: bool = False) -> TestClient:
        import json
        import shutil

        proj = tmp_path / "proj"
        shutil.copytree(_FIXTURE_DIR, proj)
        inter = proj / "bristlenose-output" / ".bristlenose" / "intermediate"
        inter.mkdir(parents=True, exist_ok=True)
        facts = [
            {"session_id": "s1", "session_number": 1, "start": "2026-01-01T10:00:00+00:00",
             "source": "ok.vtt"},
            {"session_id": "s2", "session_number": 2, "start": "2026-01-02T10:00:00+00:00",
             "source": "/abs/dir/empty.vtt"},
        ]
        (inter / "ingest-facts.json").write_text(json.dumps({"sessions": facts}), encoding="utf-8")
        if reason:
            from bristlenose.events import (
                Cause,
                CauseCategoryEnum,
                PipelineSummary,
                RunCompletedEvent,
                StageFailure,
                StageOutcome,
                UnusableReason,
                append_event,
            )

            cause = Cause(
                category=CauseCategoryEnum.UNUSABLE_INPUT, reason=UnusableReason.EMPTY,
                message="The file is empty.",
            )
            append_event(inter.parent / "pipeline-events.jsonl", RunCompletedEvent(
                ts="2026-01-03T00:05:00Z", run_id="r1", kind="run",
                started_at="2026-01-03T00:00:00Z", ended_at="2026-01-03T00:05:00Z",
                summary=PipelineSummary(ingest=StageOutcome(
                    attempted=2, succeeded=1,
                    failed=[StageFailure(source_file="empty.vtt", cause=cause)],
                )),
            ))
        app = create_app(project_dir=proj, dev=True, db_url="sqlite://")
        return AuthTestClient(app)

    def test_the_failed_row_carries_the_runs_reason(self, tmp_path: Path) -> None:
        data = self._project(tmp_path, reason=True).get("/api/projects/1/sessions").json()
        row = next(r for r in data["sessions"] if r["session_number"] == 2)
        assert row["failure_reason"] == "empty"

    def test_gap_comes_back_as_a_failed_row_keeping_its_number(self, tmp_path: Path) -> None:
        data = self._project(tmp_path, reason=True).get("/api/projects/1/sessions").json()
        rows = {r["session_number"]: r for r in data["sessions"]}
        assert sorted(rows) == [1, 2]
        assert rows[1]["state"] == "readable"
        assert rows[2]["state"] == "failed"
        assert rows[2]["source_files"][0]["filename"] == "empty.vtt"

    def test_a_gap_with_no_recorded_failure_is_not_called_failed(self, tmp_path: Path) -> None:
        """No events, a cancelled run or a failed import all leave gaps that prove nothing."""
        data = self._project(tmp_path).get("/api/projects/1/sessions").json()
        assert [r["session_number"] for r in data["sessions"]] == [1]

    def test_no_failed_row_while_a_run_is_in_flight(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        from bristlenose import events
        from bristlenose.events import RunState

        monkeypatch.setattr(events, "tail_run_state", lambda *a, **k: RunState(in_flight=True))
        data = self._project(tmp_path, reason=True).get("/api/projects/1/sessions").json()
        assert [r["session_number"] for r in data["sessions"]] == [1]
