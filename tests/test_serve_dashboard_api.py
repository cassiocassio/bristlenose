"""Tests for the dashboard API endpoint."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from bristlenose.server.app import create_app
from bristlenose.server.models import CodebookGroup, Quote, QuoteTag, TagDefinition
from tests.conftest import AuthTestClient

_FIXTURE_DIR = Path(__file__).parent / "fixtures" / "smoke-test" / "input"

# Smoke-test fixture has 1 session (s1) with 2 speakers (m1, p1),
# 4 quotes (q-p1-10, q-p1-26, q-p1-46, q-p1-66),
# 2 sections (Dashboard, Search), 1 theme (Onboarding gaps).


@pytest.fixture()
def app_fx():
    return create_app(project_dir=_FIXTURE_DIR, dev=True, db_url="sqlite://")


@pytest.fixture()
def client(app_fx) -> TestClient:
    """Create a test client with imported smoke-test data."""
    return AuthTestClient(app_fx)


@pytest.fixture()
def client_empty() -> TestClient:
    """Create a test client with no project data."""
    app = create_app(dev=True, db_url="sqlite://")
    return AuthTestClient(app)


# ---------------------------------------------------------------------------
# Basic endpoint
# ---------------------------------------------------------------------------


class TestDashboardEndpoint:
    def test_returns_200(self, client: TestClient) -> None:
        resp = client.get("/api/projects/1/dashboard")
        assert resp.status_code == 200

    def test_response_has_top_level_fields(self, client: TestClient) -> None:
        data = client.get("/api/projects/1/dashboard").json()
        expected = {
            "stats", "sessions", "featured_quotes",
            "sections", "themes", "moderator_header", "observer_header",
            "coverage",
        }
        assert set(data.keys()) == expected


# ---------------------------------------------------------------------------
# Stats
# ---------------------------------------------------------------------------


class TestDashboardStats:
    def test_session_count(self, client: TestClient) -> None:
        data = client.get("/api/projects/1/dashboard").json()
        assert data["stats"]["session_count"] == 1

    def test_quotes_count(self, client: TestClient) -> None:
        data = client.get("/api/projects/1/dashboard").json()
        assert data["stats"]["quotes_count"] == 4

    def test_sections_count(self, client: TestClient) -> None:
        data = client.get("/api/projects/1/dashboard").json()
        assert data["stats"]["sections_count"] == 2

    def test_themes_count(self, client: TestClient) -> None:
        data = client.get("/api/projects/1/dashboard").json()
        assert data["stats"]["themes_count"] == 1

    def test_total_duration_seconds(self, client: TestClient) -> None:
        data = client.get("/api/projects/1/dashboard").json()
        assert data["stats"]["total_duration_seconds"] == 78.0

    def test_total_duration_human(self, client: TestClient) -> None:
        data = client.get("/api/projects/1/dashboard").json()
        assert data["stats"]["total_duration_human"] == "1m"

    def test_total_words(self, app_fx, client: TestClient) -> None:
        """Every word spoken in the study — counted from the transcript.

        Asserted as a value: the old ``isinstance`` check passed for a total
        that was always 0, because nothing wrote ``words_spoken`` and the
        dashboard hid the card.
        """
        from bristlenose.server.models import TranscriptSegment
        from bristlenose.stages.s06_merge_transcript import reading_length

        db = app_fx.state.db_factory()
        try:
            expected = round(
                sum(reading_length(t) for (t,) in db.query(TranscriptSegment.text))
            )
        finally:
            db.close()
        assert expected > 0, "fixture has no transcript words; this test asserts nothing"
        data = client.get("/api/projects/1/dashboard").json()
        assert data["stats"]["total_words"] == expected

    def test_total_words_counts_japanese_by_characters(self, app_fx, client: TestClient) -> None:
        """An unspaced Japanese turn is many words, not one (counted as 0.4 a character)."""
        from bristlenose.server.models import Session as SessionModel
        from bristlenose.server.models import TranscriptSegment
        from bristlenose.stages.s06_merge_transcript import reading_length

        before = client.get("/api/projects/1/dashboard").json()["stats"]["total_words"]
        text = "地元の人が行ってる店を、ちゃんと上に出してほしいです。"  # 26 characters
        db = app_fx.state.db_factory()
        try:
            sess = db.query(SessionModel).first()
            assert sess is not None
            db.add(TranscriptSegment(
                session_id=sess.id, speaker_code="p1", start_time=900.0, end_time=905.0,
                text=text,
            ))
            db.commit()
        finally:
            db.close()
        after = client.get("/api/projects/1/dashboard").json()["stats"]["total_words"]
        assert after - before == pytest.approx(reading_length(text), abs=1)
        assert after - before > 5  # by spaces it was 1

    def test_ai_tags_count(self, client: TestClient) -> None:
        data = client.get("/api/projects/1/dashboard").json()
        # Sentiment auto-import creates one source="pipeline" tag per quote.
        assert data["stats"]["ai_tags_count"] == 4

    def test_user_tags_count_excludes_machine_tags(self, client: TestClient) -> None:
        """A project the researcher has not tagged reports zero user tags.

        The smoke fixture's 4 tags are all sentiment auto-import
        (``source="pipeline"``).  Counting those as the researcher's work is
        what made the dashboard say "30 user tags" for a project whose
        Re-analyse sheet counted none.
        """
        data = client.get("/api/projects/1/dashboard").json()
        assert data["stats"]["user_tags_count"] == 0

    def test_user_tags_count_after_tagging(self, client: TestClient) -> None:
        """After adding user tags, the count updates."""
        client.put(
            "/api/projects/1/tags",
            json={"q-p1-10": ["accessibility", "navigation"]},
        )
        data = client.get("/api/projects/1/dashboard").json()
        assert data["stats"]["user_tags_count"] == 2

    def test_accepted_autocode_tag_counts_as_ai_not_user(
        self, client: TestClient, app_fx
    ) -> None:
        """A machine tag outside the sentiment framework lands in the AI half.

        Guards the gap the provenance split could otherwise open: filtering
        user tags to ``source == "human"`` without widening the AI half to
        ``source != "human"`` would leave an accepted AutoCode tag counted in
        neither column.
        """
        db = app_fx.state.db_factory()
        try:
            group = CodebookGroup(name="Trust wobbles", subtitle="", colour_set="trust")
            db.add(group)
            db.flush()
            tag = TagDefinition(codebook_group_id=group.id, name="hesitation")
            db.add(tag)
            db.flush()
            quote = db.query(Quote).filter_by(project_id=1).first()
            db.add(QuoteTag(
                quote_id=quote.id, tag_definition_id=tag.id, source="autocode"
            ))
            db.commit()
        finally:
            db.close()

        stats = client.get("/api/projects/1/dashboard").json()["stats"]
        assert stats["ai_tags_count"] == 5
        assert stats["user_tags_count"] == 0

    def test_stats_has_all_fields(self, client: TestClient) -> None:
        data = client.get("/api/projects/1/dashboard").json()
        expected = {
            "session_count", "total_duration_seconds", "total_duration_human",
            "total_words", "quotes_count", "sections_count", "themes_count",
            "ai_tags_count", "user_tags_count",
        }
        assert set(data["stats"].keys()) == expected


# ---------------------------------------------------------------------------
# Sessions
# ---------------------------------------------------------------------------


class TestDashboardSessions:
    def test_session_count(self, client: TestClient) -> None:
        data = client.get("/api/projects/1/dashboard").json()
        assert len(data["sessions"]) == 1

    def test_session_fields(self, client: TestClient) -> None:
        data = client.get("/api/projects/1/dashboard").json()
        session = data["sessions"][0]
        assert session["session_id"] == "s1"
        assert session["session_number"] == 1
        assert session["duration_seconds"] == 78.0
        assert session["duration_human"] == "1m"

    def test_an_unmeasured_session_reads_a_dash_and_the_total_0m(
        self, app_fx, client: TestClient,
    ) -> None:
        """A row's length is a cell, so an unknown one reads "—"; the stat is a total (R106)."""
        from bristlenose.server.models import Session as SessionModel

        db = app_fx.state.db_factory()
        try:
            db.query(SessionModel).update({SessionModel.duration_seconds: 0.0})
            db.commit()
        finally:
            db.close()
        data = client.get("/api/projects/1/dashboard").json()
        assert data["sessions"][0]["duration_human"] == "—"
        assert data["stats"]["total_duration_human"] == "0m"

    def test_session_speakers(self, client: TestClient) -> None:
        data = client.get("/api/projects/1/dashboard").json()
        session = data["sessions"][0]
        codes = {sp["speaker_code"] for sp in session["speakers"]}
        assert codes == {"m?", "p1"}  # route C: nothing names the smoke fixture's moderator

    def test_speaker_ordering(self, client: TestClient) -> None:
        """Moderators before participants."""
        data = client.get("/api/projects/1/dashboard").json()
        speakers = data["sessions"][0]["speakers"]
        assert speakers[0]["speaker_code"] == "m?"  # route C: nothing names the smoke fixture's moderator
        assert speakers[1]["speaker_code"] == "p1"

    def test_session_has_all_fields(self, client: TestClient) -> None:
        data = client.get("/api/projects/1/dashboard").json()
        session = data["sessions"][0]
        expected = {
            "session_id", "session_number", "session_date",
            "duration_seconds", "duration_human", "speakers",
            "source_filename", "has_media", "sentiment_counts",
        }
        assert set(session.keys()) == expected

    def test_speaker_has_all_fields(self, client: TestClient) -> None:
        data = client.get("/api/projects/1/dashboard").json()
        speaker = data["sessions"][0]["speakers"][0]
        expected = {"speaker_code", "name", "role"}
        assert set(speaker.keys()) == expected

    def test_sentiment_counts(self, client: TestClient) -> None:
        data = client.get("/api/projects/1/dashboard").json()
        sentiments = data["sessions"][0]["sentiment_counts"]
        # Fixture: confusion, frustration, delight, frustration
        assert "confusion" in sentiments
        assert "frustration" in sentiments
        assert "delight" in sentiments


# ---------------------------------------------------------------------------
# Featured quotes
# ---------------------------------------------------------------------------


class TestDashboardFeaturedQuotes:
    def test_featured_quotes_returned(self, client: TestClient) -> None:
        data = client.get("/api/projects/1/dashboard").json()
        assert len(data["featured_quotes"]) > 0

    def test_featured_quotes_max_nine(self, client: TestClient) -> None:
        data = client.get("/api/projects/1/dashboard").json()
        assert len(data["featured_quotes"]) <= 9

    def test_featured_quote_has_all_fields(self, client: TestClient) -> None:
        data = client.get("/api/projects/1/dashboard").json()
        fq = data["featured_quotes"][0]
        expected = {
            "dom_id", "text", "participant_id", "session_id",
            "speaker_name", "start_timecode", "end_timecode", "speech_start", "speech_end",
            "sentiment", "intensity", "researcher_context",
            "rank", "has_media", "is_starred", "is_hidden",
        }
        assert set(fq.keys()) == expected

    def test_featured_quotes_have_sequential_ranks(self, client: TestClient) -> None:
        data = client.get("/api/projects/1/dashboard").json()
        ranks = [fq["rank"] for fq in data["featured_quotes"]]
        assert ranks == list(range(len(ranks)))

    def test_featured_quote_dom_id_format(self, client: TestClient) -> None:
        data = client.get("/api/projects/1/dashboard").json()
        for fq in data["featured_quotes"]:
            assert fq["dom_id"].startswith("q-")

    def test_a_starred_second_quote_in_the_second_is_featured_under_its_own_id(
        self, client: TestClient,
    ) -> None:
        """Two quotes with one start are two featured cards, not one id twice (R86)."""
        from bristlenose.server.models import Quote

        db = client.app.state.db_factory()  # type: ignore[union-attr]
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
        assert client.put("/api/projects/1/starred", json={"q-p1-10-1": True}).status_code == 200
        # The picker prefers 12–33-word quotes and never forces a star in; the id is the point.
        with patch("bristlenose.server.routes.dashboard.pick_featured_quotes",
                   side_effect=lambda quotes, n=9: list(quotes)):
            data = client.get("/api/projects/1/dashboard").json()
        featured = {fq["dom_id"]: fq for fq in data["featured_quotes"]}
        assert featured["q-p1-10-1"]["is_starred"] is True
        assert featured["q-p1-10-1"]["text"] == "the second half"
        assert "q-p1-10" in featured and featured["q-p1-10"]["is_starred"] is False

    def test_featured_quotes_not_starred_initially(self, client: TestClient) -> None:
        data = client.get("/api/projects/1/dashboard").json()
        for fq in data["featured_quotes"]:
            assert fq["is_starred"] is False

    def test_featured_quotes_not_hidden_initially(self, client: TestClient) -> None:
        data = client.get("/api/projects/1/dashboard").json()
        for fq in data["featured_quotes"]:
            assert fq["is_hidden"] is False

    def test_starred_reflected_in_featured(self, client: TestClient) -> None:
        """Star a quote, then check it shows as starred in featured."""
        data = client.get("/api/projects/1/dashboard").json()
        first_dom_id = data["featured_quotes"][0]["dom_id"]

        client.put(
            "/api/projects/1/starred",
            json={first_dom_id: True},
        )
        data = client.get("/api/projects/1/dashboard").json()
        matching = [fq for fq in data["featured_quotes"] if fq["dom_id"] == first_dom_id]
        assert len(matching) == 1
        assert matching[0]["is_starred"] is True

    def test_hidden_quote_leaves_featured(self, client: TestClient) -> None:
        """A hidden quote counts nowhere, so it is never featured (22 Oct 2026).
        Until then it was featured with ``is_hidden`` and the row dropped it."""
        data = client.get("/api/projects/1/dashboard").json()
        first_dom_id = data["featured_quotes"][0]["dom_id"]

        client.put(
            "/api/projects/1/hidden",
            json={first_dom_id: True},
        )
        data = client.get("/api/projects/1/dashboard").json()
        assert first_dom_id not in [fq["dom_id"] for fq in data["featured_quotes"]]
        assert data["featured_quotes"]


# ---------------------------------------------------------------------------
# Navigation items (sections + themes)
# ---------------------------------------------------------------------------


class TestDashboardNavItems:
    def test_sections_count(self, client: TestClient) -> None:
        data = client.get("/api/projects/1/dashboard").json()
        assert len(data["sections"]) == 2

    def test_section_labels(self, client: TestClient) -> None:
        data = client.get("/api/projects/1/dashboard").json()
        labels = [s["label"] for s in data["sections"]]
        assert "Dashboard" in labels
        assert "Search" in labels

    def test_section_ordering(self, client: TestClient) -> None:
        """Sections ordered by display_order."""
        data = client.get("/api/projects/1/dashboard").json()
        labels = [s["label"] for s in data["sections"]]
        assert labels.index("Dashboard") < labels.index("Search")

    def test_section_anchor_format(self, client: TestClient) -> None:
        data = client.get("/api/projects/1/dashboard").json()
        for s in data["sections"]:
            assert s["anchor"].startswith("section-")

    def test_dashboard_section_anchor(self, client: TestClient) -> None:
        data = client.get("/api/projects/1/dashboard").json()
        dashboard = [s for s in data["sections"] if s["label"] == "Dashboard"][0]
        # The Quotes lens's heading id: the cluster id, never a slug of the name.
        quotes = client.get("/api/projects/1/quotes").json()
        cid = next(s["cluster_id"] for s in quotes["sections"] if s["screen_label"] == "Dashboard")
        assert dashboard["anchor"] == f"section-{cid}"

    def test_themes_count(self, client: TestClient) -> None:
        data = client.get("/api/projects/1/dashboard").json()
        assert len(data["themes"]) == 1

    def test_theme_label(self, client: TestClient) -> None:
        data = client.get("/api/projects/1/dashboard").json()
        assert data["themes"][0]["label"] == "Onboarding gaps"

    def test_theme_anchor_format(self, client: TestClient) -> None:
        data = client.get("/api/projects/1/dashboard").json()
        theme_id = client.get("/api/projects/1/quotes").json()["themes"][0]["theme_id"]
        assert data["themes"][0]["anchor"] == f"theme-{theme_id}"

    def test_nav_item_has_all_fields(self, client: TestClient) -> None:
        data = client.get("/api/projects/1/dashboard").json()
        for item in data["sections"] + data["themes"]:
            assert set(item.keys()) == {"label", "anchor"}


# ---------------------------------------------------------------------------
# Headers
# ---------------------------------------------------------------------------


class TestDashboardHeaders:
    def test_moderator_header_present(self, client: TestClient) -> None:
        data = client.get("/api/projects/1/dashboard").json()
        # m1 has no name in fixture, so header should be empty.
        assert isinstance(data["moderator_header"], str)

    def test_observer_header_present(self, client: TestClient) -> None:
        data = client.get("/api/projects/1/dashboard").json()
        assert isinstance(data["observer_header"], str)

    def test_moderator_header_after_rename(self, client: TestClient) -> None:
        """After renaming m1, the header should include the name.

        A moderator is renamed per session (its code restarts in every
        session); ``PUT /people`` ignores ``m*``/``o*`` since 3 Oct 2026."""
        client.put(
            "/api/projects/1/sessions/s1/speakers/m1",
            json={"full_name": "Sarah Chen", "short_name": "Sarah", "role": ""},
        )
        data = client.get("/api/projects/1/dashboard").json()
        assert "Sarah" in data["moderator_header"]


# ---------------------------------------------------------------------------
# Error handling
# ---------------------------------------------------------------------------


class TestDashboardErrors:
    def test_404_nonexistent_project(self, client: TestClient) -> None:
        resp = client.get("/api/projects/999/dashboard")
        assert resp.status_code == 404

    def test_404_on_empty_db(self, client_empty: TestClient) -> None:
        resp = client_empty.get("/api/projects/1/dashboard")
        assert resp.status_code == 404


# ---------------------------------------------------------------------------
# Coverage
# ---------------------------------------------------------------------------


class TestDashboardCoverage:
    def test_coverage_present_in_response(self, client: TestClient) -> None:
        data = client.get("/api/projects/1/dashboard").json()
        # Smoke-test fixture has transcript segments, so coverage should exist.
        assert "coverage" in data

    def test_coverage_has_all_fields(self, client: TestClient) -> None:
        data = client.get("/api/projects/1/dashboard").json()
        cov = data["coverage"]
        assert cov is not None, "the smoke fixture has transcript segments; coverage went missing"
        expected = {"pct_in_report", "pct_moderator", "pct_omitted", "omitted_by_session"}
        assert set(cov.keys()) == expected

    def test_a_long_japanese_turn_is_omitted_text_not_a_fragment(
        self, app_fx, client: TestClient,
    ) -> None:
        """Unspaced Japanese is counted by characters, so a whole answer is not one "word".

        Counting by spaces put every Japanese turn under the fragment threshold.
        """
        from bristlenose.server.models import Session as SessionModel
        from bristlenose.server.models import TranscriptSegment

        text = "地元の人が行ってる店を、ちゃんと上に出してほしいです。"
        db = app_fx.state.db_factory()
        try:
            sess = db.query(SessionModel).first()
            assert sess is not None
            db.add(TranscriptSegment(
                session_id=sess.id, speaker_code="p1", start_time=900.0, end_time=905.0,
                text=text,
            ))
            db.commit()
        finally:
            db.close()
        cov = client.get("/api/projects/1/dashboard").json()["coverage"]
        assert cov is not None
        full = [seg["text"] for s in cov["omitted_by_session"] for seg in s["full_segments"]]
        frags = "".join(s["fragments_html"] for s in cov["omitted_by_session"])
        assert text in full
        assert "地元" not in frags

    def test_coverage_percentages_are_integers(self, client: TestClient) -> None:
        data = client.get("/api/projects/1/dashboard").json()
        cov = data["coverage"]
        assert cov is not None, "the smoke fixture has transcript segments; coverage went missing"
        assert isinstance(cov["pct_in_report"], int)
        assert isinstance(cov["pct_moderator"], int)
        assert isinstance(cov["pct_omitted"], int)

    def test_coverage_percentages_sum_roughly_to_100(self, client: TestClient) -> None:
        data = client.get("/api/projects/1/dashboard").json()
        cov = data["coverage"]
        assert cov is not None, "the smoke fixture has transcript segments; coverage went missing"
        total = cov["pct_in_report"] + cov["pct_moderator"] + cov["pct_omitted"]
        # Rounding can cause ±1 deviation.
        assert 98 <= total <= 102

    def test_coverage_omitted_sessions_are_list(self, client: TestClient) -> None:
        data = client.get("/api/projects/1/dashboard").json()
        cov = data["coverage"]
        assert cov is not None, "the smoke fixture has transcript segments; coverage went missing"
        assert isinstance(cov["omitted_by_session"], list)

    @pytest.fixture()
    def client_with_omitted(self, client: TestClient, app_fx) -> TestClient:
        """The smoke fixture quotes every participant segment, so it omits nothing.

        Until 19 Nov 2026 the two omitted-session tests read it as it is: one
        skipped every run ("No omitted sessions in fixture") and the other looped
        over an empty list. One participant segment no quote covers, long enough
        to be a full segment rather than a fragment, gives them something to read.
        """
        from bristlenose.server.models import Session as SessionModel
        from bristlenose.server.models import TranscriptSegment

        db = app_fx.state.db_factory()
        try:
            sess = db.query(SessionModel).filter_by(session_id="s1").one()
            db.add(TranscriptSegment(
                session_id=sess.id, speaker_code="p1", start_time=90.0, end_time=99.0,
                text="And then I gave up and rang the helpline instead of using the app.",
            ))
            db.commit()
        finally:
            db.close()
        return client

    def test_omitted_session_has_all_fields(self, client_with_omitted: TestClient) -> None:
        data = client_with_omitted.get("/api/projects/1/dashboard").json()
        cov = data["coverage"]
        assert cov is not None, "the smoke fixture has transcript segments; coverage went missing"
        assert cov["omitted_by_session"], "an uncovered participant segment was not omitted"
        sess = cov["omitted_by_session"][0]
        expected = {"session_number", "session_id", "full_segments", "fragments_html"}
        assert set(sess.keys()) == expected

    def test_omitted_segment_has_all_fields(self, client_with_omitted: TestClient) -> None:
        data = client_with_omitted.get("/api/projects/1/dashboard").json()
        cov = data["coverage"]
        assert cov is not None, "the smoke fixture has transcript segments; coverage went missing"
        assert any(sess["full_segments"] for sess in cov["omitted_by_session"]), (
            "an uncovered fourteen-word participant segment is not a full omitted segment"
        )
        for sess in cov["omitted_by_session"]:
            for seg in sess["full_segments"]:
                expected = {"speaker_code", "start_time", "text", "session_id"}
                assert set(seg.keys()) == expected
