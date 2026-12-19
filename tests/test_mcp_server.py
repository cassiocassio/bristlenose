"""Tests for the MCP endpoint (§9a spike) — tools, auth, and hard exclusions.

Layers:
- direct tool-function tests against the smoke fixture (business behaviour:
  report-view semantics, filter validation, framework resolution);
- the anonymisation sweep (sentinel names seeded in-test — the smoke fixture
  ships no names, so without seeding the sweep would pass vacuously);
- mechanical pins for the design doc's hard exclusions (read-only module,
  no .bristlenose reach, instructions carry every invariant);
- protocol round-trips through the real ASGI stack with lifespan running
  (auth, explainer, per-tool serialization — datetimes fail live, not in
  direct-call tests).
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from bristlenose.preferences import write_preference
from bristlenose.server.app import create_app
from bristlenose.server.grounding import INVARIANTS, load_signals
from bristlenose.server.mcp_server import (
    LIVE_CODEBOOK_ID,
    SEARCH_LIMIT_CAP,
    ToolInputError,
    _tool_get_framework,
    _tool_get_project_overview,
    _tool_get_signals,
    _tool_search_quotes,
    build_instructions,
)
from bristlenose.server.models import (
    ClusterQuote,
    CodebookGroup,
    Person,
    ProjectCodebookGroup,
    Quote,
    QuoteEdit,
    QuoteState,
    QuoteTag,
    ScreenCluster,
    SessionSpeaker,
    TagDefinition,
    TagPrompt,
)
from tests.conftest import AuthTestClient

_FIXTURE_DIR = Path(__file__).parent / "fixtures" / "smoke-test" / "input"
_SERVER_DIR = Path(__file__).parent.parent / "bristlenose" / "server"

# Smoke fixture quotes: q-p1-10 (Dashboard/confusion), q-p1-26
# (Dashboard/frustration), q-p1-46 (Search/delight), q-p1-66
# (Onboarding gaps/frustration).


@pytest.fixture()
def app_fx():
    return create_app(project_dir=_FIXTURE_DIR, dev=True, db_url="sqlite://")


@pytest.fixture()
def db(app_fx):
    session = app_fx.state.db_factory()
    yield session
    session.close()


def _search(db, **kwargs):
    defaults = {
        "project_id": 1, "query": None, "tag": None, "sentiment": None, "participant": None,
        "section": None, "theme": None, "starred_only": False, "limit": 20, "offset": 0,
        "min_duration_seconds": None, "max_duration_seconds": None, "sort": "time",
        "group": None, "session": None,
    }
    defaults.update(kwargs)
    return _tool_search_quotes(db, **defaults)


def _seed_second_frustration(db) -> None:
    """Give Dashboard|frustration two quotes so a signal cell forms."""
    dashboard = db.query(ScreenCluster).filter_by(screen_label="Dashboard").one()
    extra = Quote(
        project_id=1,
        session_id="s1",
        participant_id="p1",
        start_timecode=80.0,
        end_timecode=88.0,
        text="Honestly the dashboard buttons made no sense to me at all.",
        quote_type="screen_specific",
        sentiment="frustration",
        intensity=2,
    )
    db.add(extra)
    db.flush()
    db.add(ClusterQuote(cluster_id=dashboard.id, quote_id=extra.id))
    db.commit()


def _seed_second_in_the_same_second(db) -> Quote:
    """A second frustration quote cut from the same paragraph as ``q-p1-26``: one start,
    ordinal 1, in Dashboard, so the Dashboard|frustration cell holds the pair."""
    dashboard = db.query(ScreenCluster).filter_by(screen_label="Dashboard").one()
    first = (db.query(Quote).filter_by(project_id=1, sentiment="frustration")
             .order_by(Quote.start_timecode).first())
    second = Quote(
        project_id=1, session_id=first.session_id, participant_id="p1",
        start_timecode=first.start_timecode, ordinal=1, end_timecode=first.end_timecode + 9,
        text="And then the second half of what I said about the dashboard buttons.",
        quote_type="screen_specific", sentiment="frustration", intensity=2,
    )
    db.add(second)
    db.flush()
    db.add(ClusterQuote(cluster_id=dashboard.id, quote_id=second.id))
    db.commit()
    return second


class TestSameSecondPair:
    def test_a_same_second_pair_has_two_quote_ids(self, db) -> None:
        """An agent gets one id per quote: the second quote in the second is ``-1``, on
        ``search_quotes`` and on a signal card's supporting quotes (review, item 2)."""
        second = _seed_second_in_the_same_second(db)
        ids = {r["quote_id"]: r["text"] for r in _search(db)["quotes"]}
        assert {"q-p1-26", "q-p1-26-1"} <= set(ids)
        assert ids["q-p1-26-1"] == second.text
        cards = _tool_get_signals(db, 1, "sentiment", 10)["signals"]
        [card] = [c for c in cards if c["location"] == "Dashboard" and c["sentiment"] == "frustration"]
        assert {q["quote_id"] for q in card["supporting_quotes"]} >= {"q-p1-26", "q-p1-26-1"}


def _seed_tagged_group(db) -> None:
    """A hand-rolled group with one tag applied to BOTH Dashboard quotes,
    so the tags lens has a Dashboard|group cell of two."""
    group = CodebookGroup(name="Trust wobbles", subtitle="", colour_set="trust")
    db.add(group)
    db.flush()
    db.add(ProjectCodebookGroup(project_id=1, codebook_group_id=group.id))
    tag = TagDefinition(codebook_group_id=group.id, name="hesitation")
    db.add(tag)
    db.flush()
    for start in (10, 26):
        q = (
            db.query(Quote)
            .filter(Quote.start_timecode >= start, Quote.start_timecode < start + 1)
            .one()
        )
        db.add(QuoteTag(quote_id=q.id, tag_definition_id=tag.id))
    db.commit()


def _hide(db, dom_start: float, participant: str = "p1") -> None:
    q = (
        db.query(Quote)
        .filter(
            Quote.participant_id == participant,
            Quote.start_timecode >= dom_start,
            Quote.start_timecode < dom_start + 1,
        )
        .one()
    )
    db.add(QuoteState(quote_id=q.id, is_hidden=True))
    db.commit()


class TestOverview:
    def test_shape_and_counts(self, db) -> None:
        overview = _tool_get_project_overview(db, 1, {"outcome": "completed"})
        assert overview["quotes"]["visible"] == 4
        assert overview["quotes"]["hidden_by_researcher"] == 0
        assert overview["sessions"]["count"] == 1
        assert overview["last_run"] == {"outcome": "completed"}
        labels = {s["label"] for s in overview["sections"]}
        assert "Dashboard" in labels
        dashboard = next(s for s in overview["sections"] if s["label"] == "Dashboard")
        assert dashboard["quote_count"] == 2

    def test_participants_are_codes_with_roles(self, db) -> None:
        overview = _tool_get_project_overview(db, 1, None)
        speakers = {s["code"]: s["role"] for s in overview["participants"]["speakers"]}
        assert "p1" in speakers
        assert set(speakers.values()) <= {"participant", "researcher", "observer", "moderator"}

    def test_available_frameworks_include_live_codebook(self, db) -> None:
        overview = _tool_get_project_overview(db, 1, None)
        assert LIVE_CODEBOOK_ID in overview["codebook"]["available_framework_ids"]

    def test_hidden_quote_leaves_counts(self, db) -> None:
        _hide(db, 26)
        overview = _tool_get_project_overview(db, 1, None)
        assert overview["quotes"]["visible"] == 3
        assert overview["quotes"]["hidden_by_researcher"] == 1
        dashboard = next(s for s in overview["sections"] if s["label"] == "Dashboard")
        assert dashboard["quote_count"] == 1
        # The buckets are DISJOINT, and the section counts live in the same
        # universe as `visible`. A reader that sums them gets a corpus that
        # doesn't exist — which happened: 14 + 7 was announced as "21 quotes",
        # and the phantom 7 was then reported to the researcher as unsectioned
        # coverage in their own study.
        assert sum(s["quote_count"] for s in overview["sections"]) <= overview["quotes"]["visible"]

    def test_unknown_project_lists_valid_ids(self, db) -> None:
        with pytest.raises(ToolInputError, match=r"unknown project_id 7.*\[1\]"):
            _tool_get_project_overview(db, 7, None)

    def test_empty_db_is_honest(self) -> None:
        app = create_app(dev=True, db_url="sqlite://")
        session = app.state.db_factory()
        try:
            with pytest.raises(ToolInputError, match="no analysed data yet"):
                _tool_get_project_overview(session, 1, None)
        finally:
            session.close()


class TestSearchQuotes:
    def test_returns_all_visible(self, db) -> None:
        result = _search(db)
        assert result["total_matched"] == 4
        assert result["has_more"] is False
        assert {q["quote_id"] for q in result["quotes"]} == {
            "q-p1-10", "q-p1-26", "q-p1-46", "q-p1-66",
        }

    def test_sentiment_filter(self, db) -> None:
        result = _search(db, sentiment="frustration")
        assert result["total_matched"] == 2

    def test_mistyped_sentiment_errors_with_vocabulary(self, db) -> None:
        with pytest.raises(ToolInputError, match="frustration"):
            _search(db, sentiment="frustrated")

    def test_participant_filter_is_case_insensitive(self, db) -> None:
        assert _search(db, participant="P1")["total_matched"] == 4

    def test_hidden_quotes_are_excluded(self, db) -> None:
        _hide(db, 26)
        result = _search(db)
        assert result["total_matched"] == 3
        assert "q-p1-26" not in {q["quote_id"] for q in result["quotes"]}

    def test_researcher_edit_wins(self, db) -> None:
        q = db.query(Quote).filter(Quote.start_timecode >= 10, Quote.start_timecode < 11).one()
        db.add(QuoteEdit(quote_id=q.id, edited_text="The dashboard confused me (edited)."))
        db.commit()
        result = _search(db, query="(edited)")
        assert result["total_matched"] == 1
        assert result["quotes"][0]["quote_id"] == "q-p1-10"

    def test_deleted_badge_suppresses_sentiment_in_rows_and_filter(self, db) -> None:
        from bristlenose.server.models import DeletedBadge

        q = db.query(Quote).filter(Quote.start_timecode >= 26, Quote.start_timecode < 27).one()
        db.add(DeletedBadge(quote_id=q.id, sentiment="frustration"))
        db.commit()
        row = next(r for r in _search(db)["quotes"] if r["quote_id"] == "q-p1-26")
        assert row["sentiment"] is None
        # The filter agrees with the display: only q-p1-66 still matches.
        assert _search(db, sentiment="frustration")["total_matched"] == 1

    def test_starred_only(self, db) -> None:
        q = db.query(Quote).filter(Quote.start_timecode >= 46, Quote.start_timecode < 47).one()
        db.add(QuoteState(quote_id=q.id, is_starred=True))
        db.commit()
        result = _search(db, starred_only=True)
        assert result["total_matched"] == 1
        assert result["quotes"][0]["starred"] is True

    def test_limit_is_clamped_and_paginated(self, db) -> None:
        result = _search(db, limit=99999)
        assert result["returned"] <= SEARCH_LIMIT_CAP
        page = _search(db, limit=2)
        assert page["returned"] == 2
        assert page["has_more"] is True
        assert page["next_offset"] == 2
        rest = _search(db, limit=2, offset=2)
        assert rest["has_more"] is False
        assert {q["quote_id"] for q in page["quotes"]}.isdisjoint(
            {q["quote_id"] for q in rest["quotes"]}
        )


class TestSignals:
    def test_unknown_lens_errors_with_vocabulary(self, db) -> None:
        with pytest.raises(ToolInputError, match="sentiment"):
            _tool_get_signals(db, 1, "vibes", 10)

    def test_sentiment_signal_over_curated_corpus(self, db) -> None:
        _seed_second_frustration(db)
        result = _tool_get_signals(db, 1, "sentiment", 10)
        cell = next(
            (s for s in result["signals"]
             if s["location"] == "Dashboard" and s["sentiment"] == "frustration"),
            None,
        )
        assert cell is not None
        assert cell["quote_count"] == 2
        assert len(cell["supporting_quotes"]) <= 3
        assert cell["supporting_quotes"][0]["quote_id"].startswith("q-p1-")

    def test_deleted_badge_drops_out_of_sentiment_signals(self, db) -> None:
        from bristlenose.server.models import DeletedBadge

        _seed_second_frustration(db)
        q = db.query(Quote).filter(Quote.start_timecode >= 80, Quote.start_timecode < 81).one()
        db.add(DeletedBadge(quote_id=q.id, sentiment="frustration"))
        db.commit()
        result = _tool_get_signals(db, 1, "sentiment", 10)
        assert not any(
            s["location"] == "Dashboard" and s["sentiment"] == "frustration"
            and s["quote_count"] == 2
            for s in result["signals"]
        ), "a de-badged quote must not drive a sentiment cell"

    def test_tool_and_route_agree_on_hidden_quotes(self, app_fx, db) -> None:
        """A hidden quote counts nowhere (owner, 22 Oct 2026): hiding one changes
        the tool's signals and the Signals route's alike. Until then the route
        kept counting it, by design (review contradiction ruling A)."""
        _seed_second_frustration(db)
        before = _tool_get_signals(db, 1, "sentiment", 10)
        assert any(
            s["location"] == "Dashboard" and s["sentiment"] == "frustration"
            and s["quote_count"] == 2
            for s in before["signals"]
        )
        client = AuthTestClient(app_fx)
        cell = "Dashboard|frustration"
        assert client.get("/api/projects/1/signals/sentiment").json()[
            "sectionMatrix"]["cells"][cell]["count"] == 2
        _hide(db, 80)
        after = _tool_get_signals(db, 1, "sentiment", 10)
        assert not any(
            s["location"] == "Dashboard" and s["sentiment"] == "frustration"
            and s["quote_count"] == 2
            for s in after["signals"]
        )
        route = client.get("/api/projects/1/signals/sentiment").json()
        # One frustration quote is left, too few for a signal, so read the cell.
        assert route["sectionMatrix"]["cells"][cell]["count"] == 1, (
            "the Signals route should leave the hidden quote out too"
        )

    def test_numbers_match_direct_analysis_call(self, db) -> None:
        _seed_second_frustration(db)
        tool = _tool_get_signals(db, 1, "sentiment", 10)
        direct = load_signals(db, 1, "sentiment", top_n=10)
        by_key = {
            (s.location, s.source_type, s.sentiment): s for s in direct.signals
        }
        for card in tool["signals"]:
            s = by_key[(card["location"], card["source_type"], card["sentiment"])]
            assert card["quote_count"] == s.count
            assert card["composite_signal"] == round(s.composite_signal, 4)
            assert card["n_eff"] == round(s.n_eff, 2)


class TestTagsLensSignals:
    """The tags-lens branch of load_signals with real data — a matrix-assembly
    bug there returns an empty list, not an exception (Bach, impl-review)."""

    def test_accepted_tags_form_a_signal_cell(self, db) -> None:
        _seed_tagged_group(db)
        result = _tool_get_signals(db, 1, "tags", 10)
        cell = next(
            (s for s in result["signals"]
             if s["location"] == "Dashboard" and s["group"] == "Trust wobbles"),
            None,
        )
        assert cell is not None
        assert cell["quote_count"] == 2
        assert cell["colour_set"] == "trust"
        assert "hesitation" in cell["supporting_quotes"][0]["tags"]

    def test_hidden_quote_drops_out_of_tags_lens(self, db) -> None:
        _seed_tagged_group(db)
        _hide(db, 26)
        result = _tool_get_signals(db, 1, "tags", 10)
        assert not any(
            s["location"] == "Dashboard" and s["group"] == "Trust wobbles"
            and s["quote_count"] == 2
            for s in result["signals"]
        )


class TestElaborationCache:
    """The cache is the ONLY elaboration source under 'no LLM spend' — an
    always-miss would pass every other test while silently dropping the
    feature (silent-failure-hunter, impl-review)."""

    def _seed_cache_row(self, db) -> None:
        from bristlenose.server.elaboration import (
            compute_content_hash,
            compute_quote_reference,
            compute_signal_key,
        )
        from bristlenose.server.models import ElaborationCache

        sig = next(
            s for s in load_signals(db, 1, "sentiment", top_n=10).signals
            if s.location == "Dashboard" and s.sentiment == "frustration"
        )
        # Write-path derivation: duplicates preserved (elaboration.py:300) —
        # this is what pins the reader's derivation against the generate path.
        texts = [q.text for q in sig.quotes]
        tags = [t for q in sig.quotes for t in (q.tag_names or [])]
        db.add(ElaborationCache(
            project_id=1,
            signal_key=compute_signal_key(sig.source_type, sig.location, sig.sentiment),
            content_hash=compute_content_hash(
                texts, tags, [compute_quote_reference(q) for q in sig.quotes],
            ),
            signal_name="Dashboard doubt",
            pattern="gap",
            elaboration="Both participants stall on the dashboard.",
        ))
        db.commit()

    def test_cache_hit_attaches_elaboration(self, db) -> None:
        _seed_second_frustration(db)
        self._seed_cache_row(db)
        card = next(
            s for s in _tool_get_signals(db, 1, "sentiment", 10)["signals"]
            if s["location"] == "Dashboard" and s["sentiment"] == "frustration"
        )
        assert card["elaboration"]["signal_name"] == "Dashboard doubt"
        assert card["elaboration"]["pattern"] == "gap"

    def test_content_drift_degrades_to_a_miss_never_a_wrong_hit(self, db) -> None:
        _seed_second_frustration(db)
        self._seed_cache_row(db)
        # A researcher edit changes the curated text → hash diverges.
        q = db.query(Quote).filter(Quote.start_timecode >= 26, Quote.start_timecode < 27).one()
        db.add(QuoteEdit(quote_id=q.id, edited_text="Edited after elaboration."))
        db.commit()
        card = next(
            s for s in _tool_get_signals(db, 1, "sentiment", 10)["signals"]
            if s["location"] == "Dashboard" and s["sentiment"] == "frustration"
        )
        assert "elaboration" not in card


class TestFramework:
    def test_unknown_id_lists_valid_including_codebook(self, db) -> None:
        with pytest.raises(ToolInputError, match=LIVE_CODEBOOK_ID):
            _tool_get_framework(db, 1, "not-a-framework")

    def test_template_carries_the_stance(self, db) -> None:
        result = _tool_get_framework(db, 1, "uxr")
        assert result["kind"] == "template"
        assert result["groups"], "template should have groups"
        some_tag = result["groups"][0]["tags"][0]
        assert {"name", "definition", "apply_when", "not_this"} <= set(some_tag)
        assert result["applied_to_project"] is False

    def test_live_codebook_with_cultivated_boundaries(self, db) -> None:
        group = CodebookGroup(name="Trust wobbles", subtitle="", colour_set="trust")
        db.add(group)
        db.flush()
        db.add(ProjectCodebookGroup(project_id=1, codebook_group_id=group.id))
        tag = TagDefinition(codebook_group_id=group.id, name="hesitation")
        db.add(tag)
        db.flush()
        db.add(TagPrompt(
            tag_definition_id=tag.id,
            definition="Confidence dips mid-task",
            apply_when="The participant pauses or second-guesses the system",
            not_this="General scepticism about software",
            status="active",
        ))
        q = db.query(Quote).filter(Quote.start_timecode >= 26, Quote.start_timecode < 27).one()
        db.add(QuoteTag(quote_id=q.id, tag_definition_id=tag.id))
        db.commit()

        result = _tool_get_framework(db, 1, LIVE_CODEBOOK_ID)
        assert result["kind"] == "live_codebook"
        group_out = next(g for g in result["groups"] if g["name"] == "Trust wobbles")
        tag_out = next(t for t in group_out["tags"] if t["name"] == "hesitation")
        assert tag_out["origin"] == "hand-rolled"
        assert tag_out["usage_count"] == 1
        assert tag_out["boundaries"]["cultivated"] is True
        assert tag_out["boundaries"]["not_this"] == "General scepticism about software"


class TestAnonymisationSweep:
    """With Anonymise ON, no name-shaped string reaches any tool payload.

    The §7 boundary is now the researcher's per-project switch (per-surface
    sticky, like the export toggles). This sweep pins the ON position;
    TestNamesFollowTheSwitch pins the default (off = names in the overview,
    codes everywhere else)."""

    SENTINEL_FULL = "Zebediah Quackenbush"
    SENTINEL_SHORT = "Zebediah"
    SENTINEL_FILE = "zebediah-quackenbush.mov"
    SENTINEL_PATH = "/Users/zebtest/Clients/AcmeCorp"

    def _seed_names(self, db) -> None:
        from bristlenose.server.models import Project, SourceFile
        from bristlenose.server.models import Session as SessionModel

        persons = db.query(Person).all()
        assert persons, "fixture import should create Person rows"
        for p in persons:
            p.full_name = self.SENTINEL_FULL
            p.short_name = self.SENTINEL_SHORT
            p.role_title = "Chief Quacking Officer"
        for sp in db.query(SessionSpeaker).all():
            sp.source_file = self.SENTINEL_FILE
        # Path-shaped sentinels too: with the §8 route gate out of scope,
        # this sweep IS the coverage for filesystem-path leakage.
        project = db.query(Project).one()
        project.input_dir = self.SENTINEL_PATH
        project.output_dir = self.SENTINEL_PATH + "/bristlenose-output"
        for s in db.query(SessionModel).all():
            s.thumbnail_path = self.SENTINEL_PATH + "/thumbs/zeb.jpg"
        for f in db.query(SourceFile).all():
            f.path = self.SENTINEL_PATH + "/interviews/zeb.mov"
        db.commit()
        write_preference("anonymise", True)  # the position this sweep pins
        # Precondition — without this the sweep passes vacuously.
        assert any(p.full_name for p in db.query(Person).all())

    def test_no_names_in_any_tool_payload(self, db) -> None:
        self._seed_names(db)
        _seed_second_frustration(db)
        payloads = [
            _tool_get_project_overview(db, 1, None),
            _search(db),
            _search(db, sort="strength"),
            _search(db, max_duration_seconds=60, sort="intensity"),
            _tool_get_signals(db, 1, "sentiment", 10),
            _tool_get_signals(db, 1, "tags", 10),
            _tool_get_framework(db, 1, LIVE_CODEBOOK_ID),
        ]
        blob = json.dumps(payloads, default=str).casefold()
        assert "zebediah" not in blob
        assert "quackenbush" not in blob
        assert "quacking" not in blob  # Person.role_title free text stays out too
        assert "zebtest" not in blob  # no filesystem paths either
        assert "/users/" not in blob
        assert ".mov" not in blob
        assert ".jpg" not in blob


def test_a_hidden_quote_is_in_no_tool_payload(db) -> None:
    """Hidden means hidden, whichever tool or ordering asks (owner ruling, 22 Oct
    2026): not its id, not its words, in any search order, signal or overview."""
    _seed_second_frustration(db)
    hidden_text = db.query(Quote).filter(
        Quote.start_timecode >= 26, Quote.start_timecode < 27
    ).one().text
    _hide(db, 26)
    payloads = [
        _tool_get_project_overview(db, 1, None),
        *[_search(db, sort=how) for how in ("time", "intensity", "strength")],
        _search(db, max_duration_seconds=60),
        _tool_get_signals(db, 1, "sentiment", 10),
        _tool_get_signals(db, 1, "tags", 10),
    ]
    blob = json.dumps(payloads, default=str)
    assert "q-p1-26" not in blob
    assert hidden_text not in blob


class TestAgentsAlwaysGetCodes:
    """0.50.0 (owner, 19 Dec 2026): agents get codes whatever Anonymise says, decided
    by the serve, so no push from the Mac has to arrive in time."""

    def _name_people(self, db) -> None:
        for i, p in enumerate(db.query(Person).all()):
            p.full_name = f"Jane Example{i}"
            p.short_name = f"Jane{i}"
        db.commit()

    @pytest.mark.parametrize("anonymise", [False, True])
    def test_every_tool_gives_codes_whichever_way_the_switch_is(
        self, db, anonymise, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        self._name_people(db)
        write_preference("anonymise", anonymise)
        monkeypatch.setenv("BRISTLENOSE_MCP_ANONYMISE", "1" if anonymise else "0")
        overview = _tool_get_project_overview(db, 1, None)
        assert overview["names_withheld"] is True
        blob = json.dumps(overview, default=str) + json.dumps(_search(db), default=str)
        assert "Jane" not in blob, f"a name reached an agent with Anonymise {anonymise}"

    def test_a_hosted_serve_told_off_still_gives_codes(self, db, monkeypatch) -> None:
        from bristlenose.preferences import set_host_anonymise

        self._name_people(db)
        monkeypatch.setenv("_BRISTLENOSE_HOSTED_BY_DESKTOP", "1")
        set_host_anonymise(False, 1)
        overview = _tool_get_project_overview(db, 1, None)
        assert "Jane" not in json.dumps(overview, default=str)

    def test_the_cli_start_line_says_codes_with_anonymise_off(self) -> None:
        write_preference("anonymise", False)
        from bristlenose.server.grounding import _mcp_anonymise_active

        assert _mcp_anonymise_active(None) is True  # what the CLI's line reads


@pytest.mark.usefixtures("mcp_follows_the_switch")
class TestNamesFollowTheSwitch:
    """With the switch governing agents (``MCP_ALWAYS_ANONYMISED`` off, the path
    kept for the release that brings it back). Anonymise off (the default): names ride the overview speaker map only
    — quotes keep codes as the citation currency."""

    def _name_people(self, db) -> None:
        for i, p in enumerate(db.query(Person).all()):
            p.full_name = f"Jane Example{i}"
            p.short_name = f"Jane{i}"
        db.commit()

    def test_default_puts_names_in_overview_speakers_only(self, db) -> None:
        self._name_people(db)
        overview = _tool_get_project_overview(db, 1, None)
        by_code = {s["code"]: s for s in overview["participants"]["speakers"]}
        assert any("name" in s for s in by_code.values())
        assert by_code["p1"]["name"].startswith("Jane")
        # Quotes still cite codes — names never enter search payloads.
        blob = json.dumps(_search(db), default=str)
        assert "Jane" not in blob

    def test_flipping_the_switch_takes_effect_next_call(self, db) -> None:
        self._name_people(db)
        write_preference("anonymise", True)
        overview = _tool_get_project_overview(db, 1, None)
        assert all("name" not in s for s in overview["participants"]["speakers"])
        # ...and back, no restart — read at call time.
        write_preference("anonymise", False)
        overview = _tool_get_project_overview(db, 1, None)
        assert any("name" in s for s in overview["participants"]["speakers"])

    def test_desktop_global_env_switch_wins_both_ways(
        self, db, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """BRISTLENOSE_MCP_ANONYMISE present = the desktop's v1 GLOBAL
        switch; the per-project DB flag is ignored entirely (decided
        1 Aug 2026 — one switch, not a per-project matrix)."""
        from bristlenose.server.models import Project

        self._name_people(db)
        project = db.query(Project).one()

        # Global ON beats a DB flag that says names.
        project.mcp_anonymise = False
        db.commit()
        monkeypatch.setenv("BRISTLENOSE_MCP_ANONYMISE", "1")
        overview = _tool_get_project_overview(db, 1, None)
        assert all("name" not in s for s in overview["participants"]["speakers"])

        # Global OFF beats a DB flag that says anonymise — desktop
        # behaviour is purely the global preference.
        project.mcp_anonymise = True
        db.commit()
        monkeypatch.setenv("BRISTLENOSE_MCP_ANONYMISE", "0")
        overview = _tool_get_project_overview(db, 1, None)
        assert any("name" in s for s in overview["participants"]["speakers"])

        # Env absent (the CLI) → the researcher-wide preference, never the
        # study's own flag (docs/design-user-preferences.md): nothing stored, so
        # the flag left on above no longer withholds names.
        monkeypatch.delenv("BRISTLENOSE_MCP_ANONYMISE")
        overview = _tool_get_project_overview(db, 1, None)
        assert any("name" in s for s in overview["participants"]["speakers"])
        write_preference("anonymise", True)
        overview = _tool_get_project_overview(db, 1, None)
        assert all("name" not in s for s in overview["participants"]["speakers"])


class TestAgentSettingsAPI:
    """The sheet's read/write path for the per-project Anonymise switch."""

    def test_round_trip_reaches_the_tools(self, app_fx) -> None:
        client = AuthTestClient(app_fx)
        assert client.get("/api/projects/1/agent-settings").json() == {
            "anonymise": False,  # the export-precedent default
        }
        assert client.put(
            "/api/projects/1/agent-settings", json={"anonymise": True}
        ).status_code == 200
        assert client.get("/api/projects/1/agent-settings").json() == {
            "anonymise": True,
        }
        # The switch the API set is the one the tools read.
        db = app_fx.state.db_factory()
        try:
            for p in db.query(Person).all():
                p.full_name = "Jane Example"
            db.commit()
            overview = _tool_get_project_overview(db, 1, None)
            assert all(
                "name" not in sp for sp in overview["participants"]["speakers"]
            )
        finally:
            db.close()

    def test_unknown_project_404s(self, app_fx) -> None:
        client = AuthTestClient(app_fx)
        assert client.get("/api/projects/9/agent-settings").status_code == 404


class TestMechanicalPins:
    """Cheap source-level guards for the stated hard exclusions."""

    def test_mcp_modules_never_write(self) -> None:
        for name in ("mcp_server.py", "grounding.py"):
            source = (_SERVER_DIR / name).read_text(encoding="utf-8")
            assert "db.add(" not in source, f"{name} must stay read-only"
            assert ".commit(" not in source, f"{name} must stay read-only"
            assert ".delete(" not in source, f"{name} must stay read-only"
            assert ".flush(" not in source, f"{name} must stay read-only"

    def test_mcp_module_never_reaches_dot_bristlenose(self) -> None:
        source = (_SERVER_DIR / "mcp_server.py").read_text(encoding="utf-8")
        assert ".bristlenose" not in source.replace("bristlenose.log", "")
        assert "pii_summary" not in source
        assert "llm-calls" not in source

    def test_mcp_module_never_reads_reidentifying_tables(self) -> None:
        source = (_SERVER_DIR / "mcp_server.py").read_text(encoding="utf-8")
        assert "TagPromptDecision" not in source  # reasons are local-only
        # Names load only through grounding.resolve_speaker_names (the one
        # gated path, honouring the project's Anonymise switch) — never
        # directly from this module.
        assert "Person" not in source

    def test_instructions_contain_every_invariant(self) -> None:
        instructions = build_instructions()
        for statement in INVARIANTS:
            assert statement in instructions

    def test_invariants_cover_the_brief(self) -> None:
        blob = " ".join(INVARIANTS).casefold()
        assert "exactly one report section" in blob
        assert "comparable within one" in blob
        assert "never join a speaker" in blob
        assert "denominators" in blob
        assert "general knowledge" in blob


_PROTO_HEADERS = {
    "Accept": "application/json, text/event-stream",
    "Content-Type": "application/json",
}


def _rpc(client: TestClient, token: str, method: str, params: dict, id_: int = 1):
    return client.post(
        "/mcp/",
        headers={"Authorization": f"Bearer {token}", **_PROTO_HEADERS},
        json={"jsonrpc": "2.0", "id": id_, "method": method, "params": params},
    )


class TestProtocol:
    """Through the real ASGI stack — lifespan, auth, serialization."""

    @pytest.fixture()
    def live(self):
        # Function-scoped and freshly built: the session manager's run() is
        # once-per-instance, so apps must not be shared across `with` blocks.
        app = create_app(project_dir=_FIXTURE_DIR, dev=True, db_url="sqlite://")
        app.state.auth_token = "test-mcp-token"
        with TestClient(app, base_url="http://127.0.0.1:8150") as client:
            yield app, client

    def test_auth_is_bearer_only(self, live) -> None:
        app, client = live
        assert client.post("/mcp/", json={}).status_code == 401
        cookie_only = client.post(
            "/mcp/", cookies={"bristlenose_auth_8150": "test-mcp-token"}, json={},
        )
        assert cookie_only.status_code == 401, "/mcp must ignore the auth cookie"
        # A tokenless GET that is NOT browser-shaped must 401 too — the
        # explainer exemption is text/html-only, not a GET-wide hole.
        assert client.get("/mcp/", headers={"Accept": "*/*"}).status_code == 401
        assert client.get(
            "/mcp/", headers={"Accept": "text/event-stream"},
        ).status_code == 401
        assert client.get(
            "/mcp/", headers={"Accept": "text/html, text/event-stream"},
        ).status_code == 401

    def test_browser_click_gets_explainer_without_token(self, live) -> None:
        app, client = live
        resp = client.get("/mcp/", headers={"Accept": "text/html"})
        assert resp.status_code == 200
        assert "MCP endpoint" in resp.text
        assert "/report/" in resp.text
        assert "test-mcp-token" not in resp.text

    def test_initialize_and_both_lifespan_halves(self, live) -> None:
        app, client = live
        resp = _rpc(client, "test-mcp-token", "initialize", {
            "protocolVersion": "2025-06-18",
            "capabilities": {},
            "clientInfo": {"name": "pytest", "version": "0"},
        })
        assert resp.status_code == 200
        assert resp.json()["result"]["serverInfo"]["name"] == "bristlenose"
        # The 200 above IS the composition proof: a lost session-manager
        # lifespan makes every protocol call 500 ("Task group is not
        # initialized"). last_run only proves the watcher INSTALL path ran
        # (it's set synchronously in create_app) — the watcher's own runtime
        # behaviour is covered by tests/test_serve_event_watcher.py.
        assert app.state.last_run is not None
        assert app.state.mcp_mounted is True

    def test_every_tool_serializes_through_the_protocol(self, live) -> None:
        app, client = live
        # Seed a session date so the overview's isoformat branch serializes
        # through the protocol (the fixture ships undated sessions).
        from datetime import datetime

        from bristlenose.server.models import Session as SessionModel

        session = app.state.db_factory()
        try:
            row = session.query(SessionModel).first()
            row.session_date = datetime(2026, 3, 1, 10, 30)
            session.commit()
        finally:
            session.close()

        calls = [
            ("get_project_overview", {"project_id": 1}),
            ("search_quotes", {"project_id": 1, "limit": 3}),
            # The new inputs through the real protocol, where FastMCP coerces
            # and validates them (a direct call skips that).
            ("search_quotes", {"project_id": 1, "max_duration_seconds": 30, "sort": "strength"}),
            ("search_quotes", {"project_id": 1, "min_duration_seconds": 1.5, "sort": "intensity"}),
            ("get_signals", {"project_id": 1, "lens": "sentiment"}),
            ("get_signals", {"project_id": 1, "lens": "tags"}),
            ("get_framework", {"project_id": 1, "framework_id": "uxr"}),
            ("get_framework", {"project_id": 1, "framework_id": LIVE_CODEBOOK_ID}),
        ]
        for i, (name, arguments) in enumerate(calls, start=10):
            resp = _rpc(client, "test-mcp-token", "tools/call",
                        {"name": name, "arguments": arguments}, id_=i)
            assert resp.status_code == 200, name
            result = resp.json()["result"]
            assert not result.get("isError"), f"{name}: {result}"

    def test_unexpected_exception_is_sanitised_and_logged(
        self, live, monkeypatch, caplog,
    ) -> None:
        """The one mechanical guard on the wrapper's security purpose:
        str(exc) — which carries SQL and filesystem paths — never reaches
        the model; the traceback lands in the log instead."""
        import logging as _logging

        import bristlenose.server.mcp_server as m

        def _boom(db, project_id, last_run):
            raise RuntimeError("/Users/secret/Clients/acme/state/bristlenose.db exploded")

        monkeypatch.setattr(m, "_tool_get_project_overview", _boom)
        app, client = live
        with caplog.at_level(_logging.ERROR, logger="bristlenose.server.mcp_server"):
            resp = _rpc(client, "test-mcp-token", "tools/call",
                        {"name": "get_project_overview", "arguments": {"project_id": 1}},
                        id_=50)
        result = resp.json()["result"]
        assert result.get("isError") is True
        blob = json.dumps(result)
        assert "/Users/secret" not in blob
        assert "exploded" not in blob
        assert "bristlenose.log" in blob
        assert any("mcp_tool_failed" in r.message for r in caplog.records)

    def test_tool_schemas_take_no_filesystem_paths(self, live) -> None:
        app, client = live
        resp = _rpc(client, "test-mcp-token", "tools/list", {}, id_=2)
        tools = {t["name"]: t for t in resp.json()["result"]["tools"]}
        # The exact-set assertion is the MCP surface's anti-drift gate, not
        # setup for the schema check below — a fifth tool fails the build.
        # It is what design-mcp-server.md §8 relies on after the never-built
        # MCP_EXPOSED/MCP_DENIED route classifier was struck (22 Aug 2026):
        # MCP exposes tools, not routes, so classifying routes would gate the
        # wrong surface. If this test is ever split or renamed, this half is
        # the half that must survive.
        assert set(tools) == {
            "get_project_overview", "search_quotes", "get_signals", "get_framework",
        }
        allowed = {
            "project_id", "query", "tag", "sentiment", "participant", "section",
            "theme", "starred_only", "limit", "offset", "lens", "framework_id",
            "min_duration_seconds", "max_duration_seconds", "sort", "group", "session",
        }
        for name, tool in tools.items():
            params = set(tool["inputSchema"].get("properties", {}))
            assert params <= allowed, f"{name} grew params outside the allowlist"

    def test_openapi_is_unaffected_by_the_mount(self, live) -> None:
        app, client = live
        paths = app.openapi()["paths"]
        assert not any(p.startswith("/mcp") for p in paths)


def test_the_cli_start_line_says_codes_with_the_preference_off(monkeypatch) -> None:
    """The real start-up block, with the researcher's Anonymise Off: agents get
    codes, and the line says so. OWNER COPY: "Anonymise for agents: On" reads as
    the researcher's setting, which is Off here; the wording is the owner's to
    change (B copy list item 3, 19 Dec 2026). Pinned as it is today."""
    from io import StringIO

    from rich.console import Console

    from bristlenose import cli

    write_preference("anonymise", False)
    monkeypatch.delenv("BRISTLENOSE_MCP_ANONYMISE", raising=False)
    stream = StringIO()
    monkeypatch.setattr(cli, "console", Console(file=stream, width=120, color_system=None))
    cli._print_mcp_connect(8150)
    out = stream.getvalue()
    assert "Anonymise for agents: On. MCP tools omit speaker names and use codes." in out
    assert "include available speaker names" not in out


def test_the_model_is_told_names_are_always_withheld() -> None:
    from bristlenose.server.mcp_server import build_instructions

    text = " ".join(build_instructions().split())
    assert "names_withheld is true" in text
    assert "Anonymise switch off" not in text and "whether the researcher's" not in text


@pytest.mark.usefixtures("mcp_follows_the_switch")
class TestCliConnectBlock:
    """The printed connect block stays vendor-neutral (review Finding 18 —
    a reversed decision; nothing else would catch a vendor command creeping
    back into product output)."""

    @pytest.mark.parametrize(
        ("override", "expected"),
        [
            (None, "Anonymise for agents: Off. MCP tools include available speaker names."),
            ("1", "Anonymise for agents: On. MCP tools omit speaker names and use codes."),
            (" true ", "Anonymise for agents: On. MCP tools omit speaker names and use codes."),
            ("0", "Anonymise for agents: Off. MCP tools include available speaker names."),
        ],
    )
    def test_name_sharing_message_matches_policy(self, override, expected, monkeypatch) -> None:
        from io import StringIO

        from rich.console import Console

        from bristlenose import cli

        if override is None:
            monkeypatch.delenv("BRISTLENOSE_MCP_ANONYMISE", raising=False)
        else:
            monkeypatch.setenv("BRISTLENOSE_MCP_ANONYMISE", override)
        stream = StringIO()
        monkeypatch.setattr(cli, "console", Console(file=stream, width=120, color_system=None))
        cli._print_mcp_connect(8150)
        out = stream.getvalue()
        assert expected in out
        assert "Quote text is shared as written and may contain names." in out
        assert "header also grants access to the report API, including names." in out
        assert "speaker codes in place of names" not in out

    def test_name_sharing_message_reads_the_stored_preference(self, monkeypatch) -> None:
        """The CLI has no env carrier: the banner states the researcher-wide choice."""
        from io import StringIO

        from rich.console import Console

        from bristlenose import cli

        write_preference("anonymise", True)
        stream = StringIO()
        monkeypatch.setattr(cli, "console", Console(file=stream, width=120, color_system=None))
        cli._print_mcp_connect(8150)
        assert "Anonymise for agents: On. MCP tools omit speaker names and use codes." in (
            stream.getvalue()
        )

    def test_prints_primitives_and_docs_url_never_a_vendor_command(
        self, capsys, monkeypatch,
    ) -> None:
        monkeypatch.setenv("_BRISTLENOSE_AUTH_TOKEN", "tok-abc123")
        from bristlenose.cli import _print_mcp_connect

        _print_mcp_connect(8150)
        out = capsys.readouterr().out
        assert "http://127.0.0.1:8150/mcp/" in out
        assert "Authorization: Bearer tok-abc123" in out
        assert "bristlenose.app/docs/connect-an-agent" in out
        assert "claude mcp add" not in out
        assert "codex mcp add" not in out

    def test_pre_mints_token_when_none_exists(self, capsys, monkeypatch) -> None:
        """The run path prints before create_app — the helper must mint so
        the header is never silently absent (impl-review finding 31)."""
        import os

        from bristlenose.cli import _print_mcp_connect

        monkeypatch.delenv("_BRISTLENOSE_AUTH_TOKEN", raising=False)
        _print_mcp_connect(8150)
        out = capsys.readouterr().out
        assert "Authorization: Bearer " in out
        minted = os.environ.get("_BRISTLENOSE_AUTH_TOKEN", "")
        assert len(minted) >= 40  # token_urlsafe(32)
        assert minted in out  # printed header IS the one create_app will serve

    def test_unavailable_variant_names_the_fix(self, capsys, monkeypatch) -> None:
        import sys

        from bristlenose.cli import _print_mcp_connect
        from bristlenose.utils import install_channel

        # A None entry makes `import mcp` raise ImportError — the same
        # probe the mount gate uses, so this exercises the real branch.
        monkeypatch.setitem(sys.modules, "mcp", None)
        # The hint keeps whatever extras this venv has; pin none for an exact spec.
        monkeypatch.setattr(install_channel, "installed_extras", list)
        _print_mcp_connect(8150)
        out = capsys.readouterr().out
        assert "unavailable" in out
        assert "bristlenose[mcp]" in out


class TestScopedMcpToken:
    """The desktop injects _BRISTLENOSE_MCP_TOKEN — the one credential that
    leaves the trust boundary. It must open /mcp and nothing else, and the
    server token must stop opening /mcp when a scoped token exists."""

    @pytest.fixture()
    def scoped(self, monkeypatch):
        monkeypatch.setenv("_BRISTLENOSE_MCP_TOKEN", "durable-mcp-token")
        app = create_app(project_dir=_FIXTURE_DIR, dev=True, db_url="sqlite://")
        app.state.auth_token = "rotating-server-token"
        with TestClient(app, base_url="http://127.0.0.1:8150") as client:
            yield client

    def test_mcp_token_opens_mcp_only(self, scoped) -> None:
        ok = _rpc(scoped, "durable-mcp-token", "tools/call",
                  {"name": "get_project_overview", "arguments": {}})
        assert ok.status_code == 200
        # The same credential must NOT reach the persons endpoint or any
        # other /api route — that is the proven leak this scoping closes.
        api = scoped.get(
            "/api/projects/1/people",
            headers={"Authorization": "Bearer durable-mcp-token"},
        )
        assert api.status_code == 401

    def test_server_token_no_longer_opens_mcp(self, scoped) -> None:
        resp = _rpc(scoped, "rotating-server-token", "tools/call",
                    {"name": "get_project_overview", "arguments": {}})
        assert resp.status_code == 401

    def test_cli_fallback_unchanged(self) -> None:
        # No _BRISTLENOSE_MCP_TOKEN → the single printed token still works
        # for /mcp, exactly as the CLI connect block promises.
        app = create_app(project_dir=_FIXTURE_DIR, dev=True, db_url="sqlite://")
        app.state.auth_token = "single-cli-token"
        app.state.mcp_token = None
        with TestClient(app, base_url="http://127.0.0.1:8150") as client:
            resp = _rpc(client, "single-cli-token", "tools/call",
                        {"name": "get_project_overview", "arguments": {}})
            assert resp.status_code == 200


class TestDesktopRefusesMcpWithoutScopedToken:
    """On the desktop host a missing scoped token must close /mcp, not widen it.

    The CLI falls back to the single printed token on purpose. The desktop
    publishes its MCP token into a file another vendor's process reads, so a
    serve that was started without one (a nil token on the cold path, an empty
    standby claim) would otherwise let the all-powerful server token open
    /mcp. Nothing legitimate on desktop presents that token to /mcp.
    """

    @staticmethod
    def _desktop_app(monkeypatch):
        monkeypatch.setenv("_BRISTLENOSE_HOSTED_BY_DESKTOP", "1")
        monkeypatch.delenv("_BRISTLENOSE_MCP_TOKEN", raising=False)
        app = create_app(project_dir=_FIXTURE_DIR, dev=True, db_url="sqlite://")
        app.state.auth_token = "rotating-server-token"
        return app

    def test_server_token_does_not_open_mcp(self, monkeypatch) -> None:
        app = self._desktop_app(monkeypatch)
        with TestClient(app, base_url="http://127.0.0.1:8150") as client:
            resp = _rpc(client, "rotating-server-token", "tools/call",
                        {"name": "get_project_overview", "arguments": {}})
            assert resp.status_code == 401

    def test_server_token_still_opens_api(self, monkeypatch) -> None:
        app = self._desktop_app(monkeypatch)
        with TestClient(app, base_url="http://127.0.0.1:8150") as client:
            resp = client.get(
                "/api/projects/1/people",
                headers={"Authorization": "Bearer rotating-server-token"},
            )
            assert resp.status_code == 200

    def test_empty_token_env_counts_as_missing(self, monkeypatch) -> None:
        monkeypatch.setenv("_BRISTLENOSE_HOSTED_BY_DESKTOP", "1")
        monkeypatch.setenv("_BRISTLENOSE_MCP_TOKEN", "")
        app = create_app(project_dir=_FIXTURE_DIR, dev=True, db_url="sqlite://")
        app.state.auth_token = "rotating-server-token"
        with TestClient(app, base_url="http://127.0.0.1:8150") as client:
            resp = _rpc(client, "rotating-server-token", "tools/call",
                        {"name": "get_project_overview", "arguments": {}})
            assert resp.status_code == 401


class TestHealthAdvertisesMount:
    """The desktop host reads mcp.mounted from /api/health (auth-exempt) to
    decide whether its Connect Agent sheet can offer an address at all."""

    def test_health_reports_mounted(self, app_fx) -> None:
        payload = AuthTestClient(app_fx).get("/api/health").json()
        assert payload["mcp"]["mounted"] is True

    def test_tool_call_marks_activity_in_health(self) -> None:
        # Through the protocol, not a direct tool call — the recorder is
        # wired at mount time, so only the mounted path can prove it.
        app = create_app(project_dir=_FIXTURE_DIR, dev=True, db_url="sqlite://")
        app.state.auth_token = "test-mcp-token"
        with TestClient(app, base_url="http://127.0.0.1:8150") as client:
            before = client.get("/api/health").json()["mcp"]
            assert before["active"] is False
            resp = _rpc(client, "test-mcp-token", "tools/call",
                        {"name": "get_project_overview", "arguments": {}})
            assert resp.status_code == 200
            after = client.get("/api/health").json()["mcp"]
            # A bare bool, deliberately: the auth-exempt health route must
            # not publish an activity timeline (elapsed seconds) to every
            # local process.
            assert after["active"] is True
            assert "active_seconds_ago" not in after

    def test_agent_activity_counter_increments_per_tool_call(self) -> None:
        # The sidebar antenna's animation trigger. Counts, not timestamps —
        # the host animates on the EDGE, and an integer can't be skewed by
        # the monotonic clock's sleep pause.
        app = create_app(project_dir=_FIXTURE_DIR, dev=True, db_url="sqlite://")
        app.state.auth_token = "test-mcp-token"
        with TestClient(app, base_url="http://127.0.0.1:8150") as client:
            hdr = {"Authorization": "Bearer test-mcp-token"}
            assert client.get("/api/agent-activity", headers=hdr).json()["calls"] == 0
            for expected in (1, 2):
                resp = _rpc(client, "test-mcp-token", "tools/call",
                            {"name": "get_project_overview", "arguments": {}})
                assert resp.status_code == 200
                got = client.get("/api/agent-activity", headers=hdr).json()["calls"]
                assert got == expected

    def test_agent_activity_reports_the_proxy_build(self) -> None:
        # The gap this closes: the host could report the .mcpb it BUNDLED but
        # never the proxy actually running, and a `.mcpb` has no auto-update
        # — so a reinstall that quietly re-laid a stale copy looked identical
        # to a working one. The proxy has always sent this header; nothing
        # read it until now.
        app = create_app(project_dir=_FIXTURE_DIR, dev=True, db_url="sqlite://")
        app.state.auth_token = "test-mcp-token"
        with TestClient(app, base_url="http://127.0.0.1:8150") as client:
            hdr = {"Authorization": "Bearer test-mcp-token"}
            resp = client.post(
                "/mcp/",
                headers={
                    **hdr, **_PROTO_HEADERS,
                    "X-Bristlenose-Proxy-Version": "0.26.0+854270a",
                    "X-Bristlenose-Proxy-Contract": "2",
                },
                json={"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                      "params": {"name": "get_project_overview", "arguments": {}}},
            )
            assert resp.status_code == 200, resp.text
            got = client.get("/api/agent-activity", headers=hdr).json()
            assert got["proxy_version"] == "0.26.0+854270a"
            assert got["proxy_contract"] == "2"

    def test_proxy_version_is_null_until_an_agent_calls(self) -> None:
        # "No agent has called yet" and "the agent is running a stale build"
        # are different facts and the host renders them differently. A serve
        # nobody has queried must not read as out-of-date.
        app = create_app(project_dir=_FIXTURE_DIR, dev=True, db_url="sqlite://")
        app.state.auth_token = "test-mcp-token"
        with TestClient(app, base_url="http://127.0.0.1:8150") as client:
            got = client.get(
                "/api/agent-activity",
                headers={"Authorization": "Bearer test-mcp-token"},
            ).json()
            assert got["proxy_version"] is None

    def test_proxy_version_rejects_anything_that_is_not_a_version(self) -> None:
        # Self-reported by another vendor's process and interpolated into a
        # localised sentence in the pane that neighbours Turn On/Off Agent
        # Access. REJECT rather than sanitise: filtering `9.9.9\tevil` down to
        # `9.9.9evil` yields neither what was sent nor an honest "unreadable",
        # just something that looks like a version — the worst outcome for a
        # field whose whole job is "is this the build I packed".
        app = create_app(project_dir=_FIXTURE_DIR, dev=True, db_url="sqlite://")
        app.state.auth_token = "test-mcp-token"
        with TestClient(app, base_url="http://127.0.0.1:8150") as client:
            hdr = {"Authorization": "Bearer test-mcp-token"}
            for hostile in (
                "9.9.9\tevil" + "A" * 400,          # over-long, control char
                "0.26.0 (revoked - re-auth now)",    # a sentence
                "0.26.0 <b>x</b>",                   # markup
                "   ",                               # whitespace only
            ):
                resp = client.post(
                    "/mcp/",
                    headers={**hdr, **_PROTO_HEADERS,
                             "X-Bristlenose-Proxy-Version": hostile},
                    json={"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                          "params": {"name": "get_project_overview", "arguments": {}}},
                )
                assert resp.status_code == 200, resp.text
                got = client.get("/api/agent-activity", headers=hdr).json()
                assert got["proxy_version"] is None, hostile

    def test_unauthenticated_caller_cannot_write_the_proxy_version(self) -> None:
        # The browser-explainer exemption in middleware.py lets an unauthed
        # GET /mcp/ with Accept: text/html through so a naive click gets a
        # human page. That request reaches the recorder, so without a method
        # gate any local process could park chosen text in a native Settings
        # label with no bearer and no tool call — and could write the `None`
        # sentinel that means "no extension build has identified itself".
        app = create_app(project_dir=_FIXTURE_DIR, dev=True, db_url="sqlite://")
        app.state.auth_token = "test-mcp-token"
        with TestClient(app, base_url="http://127.0.0.1:8150") as client:
            page = client.get(
                "/mcp/",
                headers={"Accept": "text/html",
                         "X-Bristlenose-Proxy-Version": "0.26.0-OUT-OF-DATE"},
            )
            # The exemption itself is deliberate and must keep working.
            assert page.status_code == 200
            got = client.get(
                "/api/agent-activity",
                headers={"Authorization": "Bearer test-mcp-token"},
            ).json()
            assert got["proxy_version"] is None
            assert got["calls"] == 0

    def test_a_named_host_keeps_its_own_build_and_leaves_the_extensions_alone(self) -> None:
        # D8: the Claude tab compares against the Node extension's build. A
        # ChatGPT question through the native helper must not overwrite it,
        # or the Claude tab offers an update it does not need.
        app = create_app(project_dir=_FIXTURE_DIR, dev=True, db_url="sqlite://")
        app.state.auth_token = "test-mcp-token"
        with TestClient(app, base_url="http://127.0.0.1:8150") as client:
            hdr = {"Authorization": "Bearer test-mcp-token"}
            body = {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                    "params": {"name": "get_project_overview", "arguments": {}}}
            client.post("/mcp/", headers={**hdr, **_PROTO_HEADERS,
                                          "X-Bristlenose-Proxy-Version": "0.26.0+854270a"}, json=body)
            client.post("/mcp/", headers={**hdr, **_PROTO_HEADERS,
                                          "X-Bristlenose-Proxy-Host": "ChatGPT",
                                          "X-Bristlenose-Proxy-Version": "0.32.0+3950"}, json=body)
            got = client.get("/api/agent-activity", headers=hdr).json()
            assert got["proxy_version"] == "0.26.0+854270a"
            assert got["proxy_versions"] == {"ChatGPT": "0.32.0+3950"}

    def test_an_unreadable_host_records_nothing(self) -> None:
        app = create_app(project_dir=_FIXTURE_DIR, dev=True, db_url="sqlite://")
        app.state.auth_token = "test-mcp-token"
        with TestClient(app, base_url="http://127.0.0.1:8150") as client:
            hdr = {"Authorization": "Bearer test-mcp-token"}
            body = {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                    "params": {"name": "get_project_overview", "arguments": {}}}
            for hostile in ("Chat GPT", "<b>x</b>", "A" * 40, ""):
                client.post("/mcp/", headers={**hdr, **_PROTO_HEADERS,
                                              "X-Bristlenose-Proxy-Host": hostile,
                                              "X-Bristlenose-Proxy-Version": "9.9.9"}, json=body)
            got = client.get("/api/agent-activity", headers=hdr).json()
            assert got["proxy_versions"] == {}
            assert got["proxy_version"] is None

    def test_agent_activity_requires_the_bearer(self) -> None:
        # The whole reason this isn't in the /api/health payload: health is
        # auth-exempt, and a call counter IS the activity timeline health
        # deliberately withholds from every local process.
        app = create_app(project_dir=_FIXTURE_DIR, dev=True, db_url="sqlite://")
        app.state.auth_token = "test-mcp-token"
        with TestClient(app, base_url="http://127.0.0.1:8150") as client:
            assert client.get("/api/agent-activity").status_code == 401
            assert "calls" not in client.get("/api/health").json()["mcp"]

    def test_out_of_scope_refuses_tools_without_reaping_the_serve(self) -> None:
        # The headline safety claim: closing a window makes a project
        # unreadable IMMEDIATELY, not when its sidecar is reaped 90s later,
        # and not merely because a polite proxy stopped routing to it. This
        # replays a call straight at the port with a valid bearer — exactly
        # what an agent holding a cached handshake would do.
        app = create_app(project_dir=_FIXTURE_DIR, dev=True, db_url="sqlite://")
        app.state.auth_token = "test-mcp-token"
        with TestClient(app, base_url="http://127.0.0.1:8150") as client:
            hdr = {"Authorization": "Bearer test-mcp-token"}
            ok = _rpc(client, "test-mcp-token", "tools/call",
                      {"name": "get_project_overview", "arguments": {}})
            assert ok.status_code == 200
            assert "isError" not in ok.json().get("result", {}) or \
                not ok.json()["result"].get("isError")

            client.put("/api/agent-scope", json={"readable": False}, headers=hdr)

            refused = _rpc(client, "test-mcp-token", "tools/call",
                           {"name": "get_project_overview", "arguments": {}})
            body = refused.text
            assert "out of scope" in body, body
            # …and the refusal is not counted as activity, or the sidebar
            # antenna would radiate for a project just taken out of scope.
            assert client.get("/api/agent-activity", headers=hdr).json()["calls"] == 1

    def test_desktop_hosted_serve_starts_out_of_scope(self, monkeypatch) -> None:
        # The Settings register's central claim is that a project with Agent
        # Access off is not shared — it is absent from the table by design.
        # With an unconditional `agent_readable = True` that was true by
        # CONVERGENCE: the host's first PUT closed it, and until then a study
        # answered anything holding its DURABLE Keychain bearer. One localhost
        # round-trip wide, and it is the only state where a project the pane
        # does not list is genuinely readable.
        #
        # A desktop-hosted serve has an owner that derives scope from the
        # window roster, so it starts closed and the host opens it.
        monkeypatch.setenv("_BRISTLENOSE_HOSTED_BY_DESKTOP", "1")
        # The desktop always injects a scoped MCP token; without one /mcp is
        # closed outright (TestDesktopRefusesMcpWithoutScopedToken).
        monkeypatch.setenv("_BRISTLENOSE_MCP_TOKEN", "test-scoped-mcp-token")
        app = create_app(project_dir=_FIXTURE_DIR, dev=True, db_url="sqlite://")
        app.state.auth_token = "test-mcp-token"
        with TestClient(app, base_url="http://127.0.0.1:8150") as client:
            assert app.state.agent_readable is False
            refused = _rpc(client, "test-scoped-mcp-token", "tools/call",
                           {"name": "get_project_overview", "arguments": {}})
            assert "out of scope" in refused.text, refused.text

            # …and the host can open it, which is the whole contract.
            hdr = {"Authorization": "Bearer test-mcp-token"}
            client.put("/api/agent-scope", json={"readable": True}, headers=hdr)
            ok = _rpc(client, "test-scoped-mcp-token", "tools/call",
                      {"name": "get_project_overview", "arguments": {}})
            assert "out of scope" not in ok.text

    def test_cli_serve_stays_in_scope(self, monkeypatch) -> None:
        # A CLI serve has no windows, so there is no roster to derive scope
        # from and nothing will ever PUT. The researcher's own `serve` IS the
        # grant, so the gate stays open — the fail-closed default is desktop
        # only, and getting that backwards would break every CLI agent.
        monkeypatch.delenv("_BRISTLENOSE_HOSTED_BY_DESKTOP", raising=False)
        app = create_app(project_dir=_FIXTURE_DIR, dev=True, db_url="sqlite://")
        app.state.auth_token = "test-mcp-token"
        with TestClient(app, base_url="http://127.0.0.1:8150") as client:
            assert app.state.agent_readable is True
            ok = _rpc(client, "test-mcp-token", "tools/call",
                      {"name": "get_project_overview", "arguments": {}})
            assert "out of scope" not in ok.text

    def test_scope_gate_needs_the_bearer(self) -> None:
        app = create_app(project_dir=_FIXTURE_DIR, dev=True, db_url="sqlite://")
        app.state.auth_token = "test-mcp-token"
        with TestClient(app, base_url="http://127.0.0.1:8150") as client:
            assert client.put("/api/agent-scope", json={"readable": False}).status_code == 401
            assert app.state.agent_readable is True

    def test_absent_mount_reports_false(self, monkeypatch) -> None:
        # create_app imports the symbol at call time, so patch the source
        # module — patching the app module's namespace would silently no-op.
        import bristlenose.server.mcp_mount as mcp_module

        monkeypatch.setattr(mcp_module, "mount_mcp_server", lambda app, sf: None)
        app = create_app(dev=True, db_url="sqlite://")
        assert app.state.mcp_mounted is False
        assert AuthTestClient(app).get("/api/health").json()["mcp"]["mounted"] is False

    def test_instance_id_is_per_serve_and_stable_within_one(self) -> None:
        # The proxy compares this with its handshake BEFORE transmitting the
        # bearer — so a stale handshake naming a recycled ephemeral port
        # cannot hand a durable credential to whatever now owns it.
        a = create_app(dev=True, db_url="sqlite://")
        b = create_app(dev=True, db_url="sqlite://")
        ca, cb = AuthTestClient(a), AuthTestClient(b)
        first = ca.get("/api/health").json()["mcp"]["instance_id"]
        assert first and len(first) == 16
        assert ca.get("/api/health").json()["mcp"]["instance_id"] == first
        assert cb.get("/api/health").json()["mcp"]["instance_id"] != first

    def test_raising_activity_recorder_never_fails_the_tool(self, db) -> None:
        # The recorder is decoration — same non-fatal rule the AutoCode
        # progress write learned the hard way. A recorder that raises must
        # not sink the payload.
        from bristlenose.server.mcp_server import create_mcp_server

        def _boom() -> None:
            raise RuntimeError("recorder exploded")

        server = create_mcp_server(
            lambda: db, lambda: {"outcome": "completed"}, _boom
        )
        assert server is not None
        # Reach the wrapper through a registered tool function.
        import anyio

        async def _call():
            return await server.call_tool("get_project_overview", {"project_id": 1})

        result = anyio.run(_call)
        assert result is not None


class TestProjectIdentityInEveryPayload:
    """`project_id` is a SLOT, not a name.

    It resolves to whichever project is currently exposed, so a researcher
    switching studies mid-conversation silently re-points it. Observed 20 Aug
    2026 through the installed extension: the same id returned "foo" and then
    "IKEA with uxfriends" in one session, and the agent noticed only because
    the overview happened to carry a name to compare.

    The tool that carries the EVIDENCE carried no identity at all — so quotes
    from the second study would arrive under the first study's frame, correctly
    retrieved and wrongly attributed, with no error anywhere. That is the worst
    shape a bug can take in a research deliverable.

    Parametrised over every tool deliberately: a per-tool test invites the NEXT
    tool to ship without an echo, which is exactly how search_quotes came to
    lack one.
    """

    @pytest.fixture()
    def _tools(self):
        return {
            "get_project_overview": lambda db: _tool_get_project_overview(db, 1, None),
            "search_quotes": lambda db: _search(db),
            "get_signals": lambda db: _tool_get_signals(db, 1, "sentiment", 10),
            "get_framework": lambda db: _tool_get_framework(db, 1, LIVE_CODEBOOK_ID),
            "get_framework_template": lambda db: _tool_get_framework(db, 1, "uxr"),
        }

    def test_every_tool_names_its_project(self, db, _tools) -> None:
        missing = []
        for name, call in _tools.items():
            payload = call(db)
            project = payload.get("project")
            if not isinstance(project, dict) or not project.get("name"):
                missing.append(name)
        assert not missing, f"tools returning no project identity: {missing}"

    def test_every_tool_carries_a_stable_key(self, db, _tools) -> None:
        # The name cannot disambiguate — a real sidebar holds "New Project",
        # "New Project 2" and "New Project3". The key is what a citation is
        # anchored on once two studies can be in scope at once.
        keys = {name: call(db)["project"].get("key") for name, call in _tools.items()}
        assert all(keys.values()), f"tools with no project key: {keys}"
        assert len(set(keys.values())) == 1, keys

    def test_two_projects_get_different_keys(self, db) -> None:
        # Distinctness is the ONLY property the key exists for, and it was the
        # one property untested: replacing _project_key's body with a constant
        # left the whole suite green. Sameness, opacity and stability all pass
        # trivially for "deadbeef".
        from bristlenose.server.mcp_server import _project_key

        class _P:
            def __init__(self, d): self.input_dir = d

        assert _project_key(_P("/studies/acme")) != _project_key(_P("/studies/zeta"))
        # …including the shape that actually occurs: same basename, different
        # client. The handshake sorts on basename, so these collide there.
        assert _project_key(_P("/clients/acme/interviews")) != \
            _project_key(_P("/clients/zeta/interviews"))

    def test_a_study_keeps_its_key_across_a_move_and_a_copy_does_not(self, db) -> None:
        """Keyed by the study id when the row carries one
        (docs/design-project-identity.md §11): a moved study is the same
        project to an agent, a re-minted copy is another."""
        from bristlenose.server.mcp_server import _project_key

        class _P:
            def __init__(self, d, sid=None):
                self.input_dir, self.study_id = d, sid

        study, copy = "6f1c2b9e-1111-4000-8000-000000000001", "6f1c2b9e-1111-4000-8000-000000000002"
        assert _project_key(_P("/Studies/Talismanic", study)) == \
            _project_key(_P("/Archive/2026/Talismanic", study))
        assert _project_key(_P("/Studies/Talismanic", study)) != \
            _project_key(_P("/Studies/Talismanic copy", copy))
        assert _project_key(_P("/Studies/Talismanic")) != _project_key(_P("/Studies/Talismanic", study))

    def test_a_project_with_no_input_dir_has_no_key(self, db) -> None:
        # realpath("") is the CWD — a well-formed, stable, WRONG key that every
        # such project collides on. Refuse rather than mint it.
        import pytest as _pytest

        from bristlenose.server.mcp_server import _project_identity, _project_key

        class _P:
            input_dir = ""
            id = 1
            name = "nameless"

        with _pytest.raises(ValueError):
            _project_key(_P())
        # …and the payload omits the key rather than shipping a fake one.
        assert "key" not in _project_identity(_P())

    def test_the_key_is_opaque_and_leaks_no_path(self, db) -> None:
        from bristlenose.server.mcp_server import _project_key
        from bristlenose.server.models import Project

        project = db.query(Project).first()
        key = _project_key(project)
        assert len(key) == 8 and key.isalnum()
        # §7 forbids filesystem paths reaching the agent. A digest is not a path.
        assert "/" not in key
        for part in filter(None, project.input_dir.split("/")):
            assert part not in key

    def test_the_key_is_stable_across_equivalent_spellings(self, db) -> None:
        # /private/var and /var name the same folder; keying one project twice
        # would break every citation that spans a restart.
        from bristlenose.server.mcp_server import _project_key

        class _P:
            def __init__(self, d): self.input_dir = d

        import os
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            real = os.path.realpath(d)
            assert _project_key(_P(d)) == _project_key(_P(real))

    def test_the_name_is_the_real_one(self, db, _tools) -> None:
        # Not just "a name is present" — the SAME name from every tool, so a
        # consumer can compare across calls and notice a switch.
        names = {name: call(db)["project"]["name"] for name, call in _tools.items()}
        assert len(set(names.values())) == 1, names


class TestModeratorsAreNamedPerSession:
    """A transcript's ``m1`` restarts in every session, so the flat code map
    used to give every session's ``m1`` the first session's name. Since route
    C Phase 1 each moderator is an identity with a study-wide code — session
    2's reads ``m2`` — named on each session row and in the flat map, behind
    the same Anonymise gate."""

    def _two_moderators(self, db) -> None:
        from bristlenose.server.models import Session as SessionModel
        from bristlenose.server.speaker_slots import renumber

        first = db.query(SessionModel).one()
        mod = next(sp for sp in first.session_speakers if sp.speaker_code == "m1")
        person = Person(full_name="Martin Storey", short_name="Martin")
        db.add(person)
        db.flush()
        mod.person_id, mod.state = person.id, "proposed"
        jo = Person(full_name="Jo Lee", short_name="Jo")
        db.add(jo)
        db.flush()
        second = SessionModel(
            project_id=first.project_id, session_id="s2", session_number=2,
        )
        db.add(second)
        db.flush()
        db.add(SessionSpeaker(
            session_id=second.id, person_id=jo.id, speaker_code="m1", speaker_role="researcher",
            state="proposed",
        ))
        renumber(db, first.project_id)
        db.commit()

    @pytest.mark.usefixtures("mcp_follows_the_switch")
    def test_each_session_row_names_its_own_moderator(self, db) -> None:
        self._two_moderators(db)
        overview = _tool_get_project_overview(db, 1, None)
        rows = {r["session_id"]: r for r in overview["sessions"]["items"]}
        # A1: a session row lists EVERY speaker, participants too; session 2's
        # moderator is the study's m2 but its transcript tag is still m1.
        assert rows["s1"]["speakers"] == [
            {"code": "m1", "role": "researcher", "name": "Martin", "visible_quotes": 0},
            {"code": "p1", "role": "participant", "visible_quotes": 4},
        ]
        assert rows["s2"]["speakers"] == [
            {"code": "m2", "role": "researcher", "slot_code": "m1", "name": "Jo",
             "visible_quotes": 0},
        ]
        flat = {s["code"]: s for s in overview["participants"]["speakers"]}
        assert (flat["m1"]["name"], flat["m2"]["name"]) == ("Martin", "Jo")

    def test_anonymise_removes_the_session_names_too(self, db) -> None:
        self._two_moderators(db)
        write_preference("anonymise", True)
        overview = _tool_get_project_overview(db, 1, None)
        blob = json.dumps(overview)
        assert "Martin" not in blob and "Jo" not in blob
        rows = {r["session_id"]: r for r in overview["sessions"]["items"]}
        assert rows["s2"]["speakers"] == [
            {"code": "m2", "role": "researcher", "slot_code": "m1", "visible_quotes": 0},
        ]


def _seed_timed_quotes(db) -> dict[str, Quote]:
    """Quotes of known length for the duration tests, all frustration, all in
    one section so the other filters can be combined with the length ones."""
    dashboard = db.query(ScreenCluster).filter_by(screen_label="Dashboard").one()
    spans = {"short": (300.0, 312.5), "edge": (320.0, 350.0), "long": (360.0, 391.0),
             "zero": (400.0, 400.0), "reversed": (420.0, 410.0)}
    made: dict[str, Quote] = {}
    for name, (start, end) in spans.items():
        q = Quote(
            project_id=1, session_id="s1", participant_id="p1", start_timecode=start,
            end_timecode=end, text=f"Login was a pain, {name}.", quote_type="screen_specific",
            sentiment="frustration", intensity=2,
        )
        db.add(q)
        db.flush()
        db.add(ClusterQuote(cluster_id=dashboard.id, quote_id=q.id))
        made[name] = q
    db.commit()
    return made


class TestQuoteTiming:
    """B1/B2 of docs/design-mcp-session-roster.md: where a quote starts and
    ends, and asking for quotes of a given length ("under 30 seconds")."""

    def _by_text(self, result) -> dict[str, dict]:
        return {q["text"].rsplit(", ", 1)[-1].rstrip("."): q for q in result["quotes"]
                if q["text"].startswith("Login")}

    def test_rows_carry_the_end_and_the_length(self, db) -> None:
        _seed_timed_quotes(db)
        rows = self._by_text(_search(db, query="Login"))
        assert (rows["short"]["timecode"], rows["short"]["end_timecode"]) == ("05:00", "05:12")
        assert rows["short"]["duration_seconds"] == 12.5
        assert rows["edge"]["duration_seconds"] == 30.0

    def test_shortest_and_longest_order_by_length_with_unknown_last(self, db) -> None:
        _seed_timed_quotes(db)

        def names(how: str, **kw) -> list[str]:
            found = _search(db, query="Login", sort=how, **kw)
            assert found["sorted_by"] == how
            return [q["text"].rsplit(", ", 1)[-1].rstrip(".") for q in found["quotes"]]

        assert names("shortest") == ["short", "edge", "long", "zero", "reversed"]
        assert names("longest") == ["long", "edge", "short", "zero", "reversed"]
        # Ordered before the page is cut, and together with a length filter.
        assert names("longest", limit=1) == ["long"]
        assert names("longest", max_duration_seconds=30) == ["edge", "short"]

    def test_an_unknown_length_is_null_never_zero(self, db) -> None:
        _seed_timed_quotes(db)
        rows = self._by_text(_search(db, query="Login"))
        assert rows["zero"]["duration_seconds"] is None
        assert rows["reversed"]["duration_seconds"] is None
        # ...and a row never says a quote ended before it began, or at 00:00.
        assert rows["zero"]["end_timecode"] is None
        assert rows["reversed"]["end_timecode"] is None

    def test_a_sliver_is_unknown_not_zero(self, db) -> None:
        sliver = _seed_timed_quotes(db)["short"]
        sliver.start_timecode, sliver.end_timecode = 300.0, 300.04
        db.commit()
        row = self._by_text(_search(db, query="Login"))["short"]
        assert row["duration_seconds"] is None

    def test_a_text_edit_leaves_the_length_alone(self, db) -> None:
        made = _seed_timed_quotes(db)
        db.add(QuoteEdit(quote_id=made["short"].id, edited_text="Login hurt (edited)."))
        db.commit()
        row = _search(db, query="(edited)")["quotes"][0]
        assert row["duration_seconds"] == 12.5

    def test_quote_ids_are_unchanged(self, db) -> None:
        _seed_timed_quotes(db)
        ids = {q["quote_id"] for q in _search(db, query="Login")["quotes"]}
        assert {"q-p1-300", "q-p1-320", "q-p1-360"} <= ids

    def test_max_duration_keeps_the_short_ones_and_the_boundary(self, db) -> None:
        _seed_timed_quotes(db)
        found = _search(db, query="Login", max_duration_seconds=30)
        assert set(self._by_text(found)) == {"short", "edge"}  # 30.0 is "30 or less"

    def test_min_and_max_make_a_band(self, db) -> None:
        _seed_timed_quotes(db)
        found = _search(db, query="Login", min_duration_seconds=20, max_duration_seconds=30.5)
        assert set(self._by_text(found)) == {"edge"}
        just_over = _search(db, query="Login", max_duration_seconds=29.9)
        assert set(self._by_text(just_over)) == {"short"}

    def test_a_length_filter_combines_with_the_others(self, db) -> None:
        _seed_timed_quotes(db)
        found = _search(db, sentiment="frustration", query="Login", max_duration_seconds=30)
        assert set(self._by_text(found)) == {"short", "edge"}
        none = _search(db, sentiment="delight", query="Login", max_duration_seconds=30)
        assert none["total_matched"] == 0

    def test_unknown_lengths_are_left_out_counted_and_named(self, db) -> None:
        made = _seed_timed_quotes(db)
        found = _search(db, query="Login", max_duration_seconds=30)
        assert found["duration_unknown_excluded"] == 2  # the zero-length and the reversed
        assert set(found["duration_unknown_quote_ids"]) == {"q-p1-400", "q-p1-420"}
        assert made["zero"].start_timecode == 400.0
        assert "duration_unknown_excluded" not in _search(db, query="Login")

    def test_a_bad_bound_teaches_the_unit(self, db) -> None:
        with pytest.raises(ToolInputError, match="seconds"):
            _search(db, max_duration_seconds=0)
        with pytest.raises(ToolInputError, match="seconds"):
            _search(db, min_duration_seconds=-5)
        with pytest.raises(ToolInputError, match="above"):
            _search(db, min_duration_seconds=40, max_duration_seconds=10)


class TestRanking:
    """B3 of docs/design-mcp-session-roster.md: "best" has one stated meaning.
    Starred first (the researcher's judgement), then the strength of the signal
    a quote supports (corroborated by several quotes about the same thing),
    then intensity, then time; and the basis is always said."""

    @pytest.fixture()
    def ranked(self, db):
        """The smoke project with a Dashboard|frustration signal (two quotes:
        q-p1-26 and the seeded one at 80s) and two quotes outside every signal:
        a high-intensity unclustered one, and a late, low-intensity one."""
        _seed_second_frustration(db)
        loud = Quote(
            project_id=1, session_id="s1", participant_id="p1", start_timecode=500.0,
            end_timecode=510.0, text="LOUD but in no signal.", quote_type="screen_specific",
            sentiment="frustration", intensity=3,
        )
        late = Quote(
            project_id=1, session_id="s1", participant_id="p1", start_timecode=900.0,
            end_timecode=910.0, text="Late and quiet, but the researcher starred it.",
            quote_type="screen_specific", sentiment="confusion", intensity=1,
        )
        db.add_all([loud, late])
        db.commit()
        # Precondition: the pair really is a signal, and the loud one is not in any.
        signalled = {
            f"q-{q.participant_id}-{int(q.start_seconds)}"
            for lens in ("sentiment", "tags")
            for s_ in load_signals(db, 1, lens, top_n=10_000).signals for q in s_.quotes
        }
        assert {"q-p1-26", "q-p1-80"} <= signalled
        assert "q-p1-500" not in signalled
        return {"loud": loud, "late": late}

    def _ids(self, db, **kw) -> list[str]:
        return [q["quote_id"] for q in _search(db, **kw)["quotes"]]

    def test_the_basis_is_always_said(self, db) -> None:
        assert _search(db)["sorted_by"] == "time"
        assert _search(db, sort="intensity")["sorted_by"] == "intensity"
        assert _search(db, sort="strength")["sorted_by"].startswith("strength")

    def test_time_is_the_default_order(self, db, ranked) -> None:
        ids = self._ids(db)
        assert ids == sorted(ids, key=lambda i: int(i.split("-")[2]))

    def test_intensity_puts_the_loudest_first(self, db, ranked) -> None:
        assert self._ids(db, sort="intensity")[0] == "q-p1-500"

    def test_a_signal_beats_a_louder_quote_in_none(self, db, ranked) -> None:
        ids = self._ids(db, sort="strength")
        assert ids.index("q-p1-26") < ids.index("q-p1-500")
        assert ids.index("q-p1-80") < ids.index("q-p1-500")

    def test_a_star_beats_everything_even_late_and_quiet(self, db, ranked) -> None:
        db.add(QuoteState(quote_id=ranked["late"].id, is_starred=True))
        db.commit()
        assert self._ids(db, sort="strength")[0] == "q-p1-900"

    def test_the_sort_comes_before_the_page(self, db, ranked) -> None:
        """"The best one" is the best of everything matched, not of page one."""
        db.add(QuoteState(quote_id=ranked["late"].id, is_starred=True))
        db.commit()
        assert self._ids(db, sort="strength", limit=1) == ["q-p1-900"]
        assert self._ids(db, sort="strength", limit=1, offset=1) != ["q-p1-900"]

    def test_a_hidden_quote_never_ranks(self, db, ranked) -> None:
        db.add(QuoteState(quote_id=ranked["loud"].id, is_starred=True, is_hidden=True))
        db.commit()
        for how in ("strength", "intensity", "time"):
            assert "q-p1-500" not in self._ids(db, sort=how)

    def test_a_removed_badge_does_not_rank_on_its_old_intensity(self, db, ranked) -> None:
        from bristlenose.server.models import DeletedBadge

        db.add(DeletedBadge(quote_id=ranked["loud"].id, sentiment="frustration"))
        db.commit()
        assert self._ids(db, sort="intensity")[0] != "q-p1-500"
        # The row says what was ranked: no sentiment, so no intensity either.
        row = next(q for q in _search(db, sort="intensity")["quotes"]
                   if q["quote_id"] == "q-p1-500")
        assert (row["sentiment"], row["intensity"]) == (None, None)

    def test_an_unknown_sort_teaches_the_valid_ones(self, db) -> None:
        with pytest.raises(ToolInputError, match="strength"):
            _search(db, sort="best")

    def test_the_instructions_say_what_best_means(self) -> None:
        text = build_instructions().casefold()
        assert "starred" in text and "signal" in text and "sort" in text

    def test_the_instructions_carry_the_research_vocabulary_rules(self) -> None:
        """B4: a researcher's words map to the codebook first; "pain points" is
        a real group with a named fallback; "things to fix" is evidence, not a
        decision; answers take the shape of the report's signal cards."""
        text = build_instructions().casefold()
        for phrase in ("codebook", "pain points", "things to fix", "signal cards",
                       "say which tag or group", "fall back", "speaker_not_in_session",
                       "unattributed"):
            assert phrase in text, phrase


class TestGroupFilter:
    """C2: ask by codebook group ("mental models") instead of one tag at a time."""

    @pytest.fixture()
    def groups(self, db):
        """Two applied groups: 'Mental models' (two tags) and 'Pain points' (one)."""
        made: dict[str, tuple[CodebookGroup, dict[str, TagDefinition]]] = {}
        for name, tags in (("Mental models", ("borrowed model", "folk theory")),
                           ("Pain points", ("auth friction",)), ("Unused group", ())):
            group = CodebookGroup(name=name, subtitle="", colour_set="ux")
            db.add(group)
            db.flush()
            db.add(ProjectCodebookGroup(project_id=1, codebook_group_id=group.id))
            defs = {}
            for t in tags:
                td = TagDefinition(codebook_group_id=group.id, name=t)
                db.add(td)
                db.flush()
                defs[t] = td
            made[name] = (group, defs)
        by_time = {int(q.start_timecode): q for q in db.query(Quote).all()}
        for start, group_name, tag in ((10, "Mental models", "borrowed model"),
                                       (26, "Mental models", "folk theory"),
                                       (46, "Pain points", "auth friction")):
            db.add(QuoteTag(quote_id=by_time[start].id,
                            tag_definition_id=made[group_name][1][tag].id))
        db.commit()
        return made

    def _ids(self, db, **kw) -> set[str]:
        return {q["quote_id"] for q in _search(db, **kw)["quotes"]}

    def test_a_group_returns_the_union_of_its_tags(self, db, groups) -> None:
        assert self._ids(db, group="Mental models") == {"q-p1-10", "q-p1-26"}
        assert self._ids(db, group="Pain points") == {"q-p1-46"}

    def test_the_group_name_is_case_insensitive(self, db, groups) -> None:
        assert self._ids(db, group="mental MODELS") == {"q-p1-10", "q-p1-26"}

    def test_it_combines_with_the_other_filters(self, db, groups) -> None:
        both = self._ids(db, group="Mental models", sentiment="frustration")
        assert both == {"q-p1-26"}  # q-p1-10 is confusion

    def test_a_group_with_no_tagged_quotes_is_empty_not_an_error(self, db, groups) -> None:
        assert _search(db, group="Unused group")["total_matched"] == 0

    def test_an_unknown_group_lists_the_groups_the_project_has(self, db, groups) -> None:
        with pytest.raises(ToolInputError) as caught:
            _search(db, group="Delight")
        assert "Mental models" in str(caught.value) and "Pain points" in str(caught.value)

    def test_a_hidden_quote_is_not_returned_by_its_group(self, db, groups) -> None:
        _hide(db, 10)
        assert self._ids(db, group="Mental models") == {"q-p1-26"}


class TestNamesWithheldStatus:
    """Round-3 live agents (c3) could not tell "no names exist" from "names are
    withheld by Anonymise": the overview now says which."""

    @pytest.mark.usefixtures("mcp_follows_the_switch")
    def test_it_says_names_are_not_withheld_by_default(self, db) -> None:
        assert _tool_get_project_overview(db, 1, None)["names_withheld"] is False

    def test_it_says_so_under_the_stored_preference(self, db) -> None:
        write_preference("anonymise", True)
        assert _tool_get_project_overview(db, 1, None)["names_withheld"] is True

    def test_it_says_so_under_the_desktop_switch_with_the_flag_off(
        self, db, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setenv("BRISTLENOSE_MCP_ANONYMISE", "1")
        assert _tool_get_project_overview(db, 1, None)["names_withheld"] is True

    def test_the_instructions_say_what_to_do_about_it_and_about_hidden_quotes(self) -> None:
        text = build_instructions().casefold()
        assert "names_withheld" in text
        assert "hidden_by_researcher" in text and "cannot be read" in text


class TestSessionFilterAndReconciliation:
    """A speaker tag restarts in every session, so a participant filter alone
    cannot reproduce one session's roster count; the session filter can."""

    def _second_session_quote(self, db) -> None:
        db.add(Quote(
            project_id=1, session_id="s2", participant_id="p1", start_timecode=60.0,
            end_timecode=70.0, text="Same tag, another session.", quote_type="screen_specific",
            sentiment="confusion", intensity=1,
        ))
        from bristlenose.server.models import Session as SessionModel

        db.add(SessionModel(project_id=1, session_id="s2", session_number=2))
        db.commit()

    def test_a_session_scopes_a_search(self, db) -> None:
        self._second_session_quote(db)
        assert {q["session_id"] for q in _search(db, session="s2")["quotes"]} == {"s2"}
        assert _search(db, session="S1")["total_matched"] == 4  # case-insensitive

    def test_the_roster_count_equals_participant_plus_session(self, db) -> None:
        self._second_session_quote(db)
        overview = _tool_get_project_overview(db, 1, None)
        for row in overview["sessions"]["items"]:
            for sp in row["speakers"]:
                tag = sp.get("slot_code", sp["code"])
                if _search(db, participant=tag, session=row["session_id"])["total_matched"] or \
                        sp["visible_quotes"]:
                    found = _search(db, participant=tag, session=row["session_id"])
                    assert found["total_matched"] == sp["visible_quotes"]
        # ...and the participant filter alone spans both sessions, which is why
        # the session filter exists.
        assert _search(db, participant="p1")["total_matched"] == 5

    def test_an_unknown_session_lists_the_valid_ones(self, db) -> None:
        with pytest.raises(ToolInputError, match="s1"):
            _search(db, session="s9")


class TestRoundTwoFixes:
    """Findings of the independent review of the built work, 14 Nov 2026."""

    def test_a_hidden_quote_is_not_counted_as_set_aside(self, db) -> None:
        quote = db.query(Quote).filter_by(participant_id="p1").first()
        db.add(QuoteState(quote_id=quote.id, is_hidden=True))
        slot = db.query(SessionSpeaker).filter_by(speaker_code="p1").one()
        slot.speaker_role, slot.person_id, slot.state = "observer", None, "cleared"
        db.commit()
        row = _tool_get_project_overview(db, 1, None)["sessions"]["items"][0]
        observer = next(s for s in row["speakers"] if s.get("slot_code") == "p1")
        assert observer["quotes_set_aside"] == 3  # four quotes, one the researcher hid

    def test_an_identity_code_that_matches_nothing_is_not_called_valid(self, db) -> None:
        """m? is a roster code, not a tag any quote carries; accepting it would
        be the silent empty answer the unknown-code error exists to remove."""
        with pytest.raises(ToolInputError):
            _search(db, participant="m?")

    def test_a_disabled_frameworks_group_is_not_the_researchers(self, db) -> None:
        from bristlenose.server.models import ProjectFrameworkState

        mine = CodebookGroup(name="Pain points", subtitle="", colour_set="emo")
        theirs = CodebookGroup(name="pain points", subtitle="", colour_set="emo",
                               framework_id="uxr")
        db.add_all([mine, theirs])
        db.flush()
        db.add_all([ProjectCodebookGroup(project_id=1, codebook_group_id=mine.id),
                    ProjectCodebookGroup(project_id=1, codebook_group_id=theirs.id)])
        mine_tag = TagDefinition(codebook_group_id=mine.id, name="my tag")
        their_tag = TagDefinition(codebook_group_id=theirs.id, name="their tag")
        db.add_all([mine_tag, their_tag])
        db.flush()
        by_time = {int(q.start_timecode): q for q in db.query(Quote).all()}
        db.add(QuoteTag(quote_id=by_time[10].id, tag_definition_id=mine_tag.id))
        db.add(QuoteTag(quote_id=by_time[26].id, tag_definition_id=their_tag.id))
        db.commit()

        both = _search(db, group="Pain points")
        assert {q["quote_id"] for q in both["quotes"]} == {"q-p1-10", "q-p1-26"}
        assert {(g["name"], g["framework_id"]) for g in both["groups_matched"]} == {
            ("Pain points", None), ("pain points", "uxr")}

        db.add(ProjectFrameworkState(project_id=1, framework_id="uxr", enabled=False))
        db.commit()
        only_mine = _search(db, group="Pain points")
        assert {q["quote_id"] for q in only_mine["quotes"]} == {"q-p1-10"}
        assert only_mine["groups_matched"] == [{"name": "Pain points", "framework_id": None}]

    def test_strength_is_not_borrowed_across_sessions_by_a_shared_report_id(self, db) -> None:
        """q-p1-26 exists in s1 (inside a signal) and, by the same tag and second,
        in s2 (inside none). The s2 quote must not inherit s1's strength."""
        _seed_second_frustration(db)
        db.add(Quote(
            project_id=1, session_id="s2", participant_id="p1", start_timecode=26.0,
            end_timecode=30.0, text="Same id, another session.", quote_type="screen_specific",
            sentiment="confusion", intensity=1,
        ))
        db.add(Quote(
            project_id=1, session_id="s1", participant_id="p1", start_timecode=700.0,
            end_timecode=705.0, text="Unsignalled but louder.", quote_type="screen_specific",
            sentiment="frustration", intensity=2,
        ))
        db.commit()
        found = _search(db, sort="strength")["quotes"]
        order = [(q["session_id"], q["quote_id"]) for q in found]
        assert order.index(("s1", "q-p1-700")) < order.index(("s2", "q-p1-26"))


class TestSignalCardTags:
    """Round-1 live agents (a4, b4) saw tags: [] on a sentiment card's supporting
    quotes while search_quotes showed them tagged, and 3 shown of 5 with no note."""

    def test_a_supporting_quote_carries_the_same_tags_as_a_search(self, db) -> None:
        _seed_second_frustration(db)
        group = CodebookGroup(name="Pain points", subtitle="", colour_set="emo")
        db.add(group)
        db.flush()
        db.add(ProjectCodebookGroup(project_id=1, codebook_group_id=group.id))
        tag = TagDefinition(codebook_group_id=group.id, name="auth friction")
        db.add(tag)
        db.flush()
        quote = db.query(Quote).filter(Quote.start_timecode >= 26, Quote.start_timecode < 27).one()
        db.add(QuoteTag(quote_id=quote.id, tag_definition_id=tag.id))
        db.commit()
        cards = _tool_get_signals(db, 1, "sentiment", 10)["signals"]
        shown = {q["quote_id"]: q["tags"] for c in cards for q in c["supporting_quotes"]}
        assert "auth friction" in shown["q-p1-26"]
        searched = next(q for q in _search(db)["quotes"] if q["quote_id"] == "q-p1-26")
        assert shown["q-p1-26"] == searched["tags"]

    def test_a_card_says_when_it_shows_fewer_quotes_than_it_has(self, db) -> None:
        _seed_second_frustration(db)
        dashboard = db.query(ScreenCluster).filter_by(screen_label="Dashboard").one()
        for start in (100.0, 110.0, 120.0):
            q = Quote(
                project_id=1, session_id="s1", participant_id="p1", start_timecode=start,
                end_timecode=start + 5, text=f"Another frustrating moment at {int(start)}.",
                quote_type="screen_specific", sentiment="frustration", intensity=2,
            )
            db.add(q)
            db.flush()
            db.add(ClusterQuote(cluster_id=dashboard.id, quote_id=q.id))
        db.commit()
        card = next(c for c in _tool_get_signals(db, 1, "sentiment", 10)["signals"]
                    if c["location"] == "Dashboard" and c["sentiment"] == "frustration")
        assert card["quote_count"] == len(card["supporting_quotes"]) + card["supporting_quotes_omitted"]
        assert card["supporting_quotes_omitted"] > 0


class TestSpeakerNotInSession:
    """A quote credited to a tag nobody in its session holds says so itself, so an
    agent reading one quote is warned, not only an agent that read the overview."""

    def test_such_a_quote_carries_the_warning_and_others_do_not(self, db) -> None:
        db.add(Quote(
            project_id=1, session_id="s1", participant_id="p9", start_timecode=200.0,
            end_timecode=205.0, text="Credited to a tag nobody holds.",
            quote_type="screen_specific", sentiment="confusion", intensity=1,
        ))
        db.commit()
        rows = {q["quote_id"]: q for q in _search(db, limit=50)["quotes"]}
        assert rows["q-p9-200"]["speaker_not_in_session"] is True
        assert all("speaker_not_in_session" not in q for k, q in rows.items() if k != "q-p9-200")


class TestUnknownParticipant:
    """C1: an empty search for a code nobody holds is different from an empty
    search for a participant with no quotes, and the agent must be told which."""

    def test_an_unknown_code_raises_and_lists_the_valid_ones(self, db) -> None:
        with pytest.raises(ToolInputError) as caught:
            _search(db, participant="p9")
        message = str(caught.value)
        assert "p9" in message and "p1" in message and "m1" in message
        assert "slot_code" in message

    def test_a_known_code_with_no_quotes_is_just_empty(self, db) -> None:
        # m1 is a real slot in the smoke study and says nothing.
        result = _search(db, participant="m1")
        assert result["total_matched"] == 0 and result["quotes"] == []

    def test_the_match_is_case_insensitive(self, db) -> None:
        assert _search(db, participant="P1")["total_matched"] == 4

    def test_a_tag_only_quotes_carry_is_not_refused(self, db) -> None:
        """What a renamed code leaves behind: quotes credited to a tag no slot
        holds. They are visible, so the tag is valid and finds them."""
        db.add(Quote(
            project_id=1, session_id="s1", participant_id="p9", start_timecode=200.0,
            end_timecode=205.0, text="Credited to a tag nobody holds.",
            quote_type="screen_specific", sentiment="confusion", intensity=1,
        ))
        db.commit()
        assert _search(db, participant="p9")["total_matched"] == 1

    def test_a_long_value_is_cut_in_the_message(self, db) -> None:
        with pytest.raises(ToolInputError) as caught:
            _search(db, participant="x" * 500)
        assert len(str(caught.value)) < 400

    def test_no_name_in_the_error_even_when_names_are_on(self, db) -> None:
        for person in db.query(Person).all():
            person.full_name, person.short_name = "Zebediah Zed", "Zeb"
        db.commit()
        with pytest.raises(ToolInputError) as caught:
            _search(db, participant="p9")
        assert "zeb" not in str(caught.value).casefold()


class TestSessionRoster:
    """A1 of docs/design-mcp-session-roster.md: "who was in which session?"
    The overview's session rows used to list moderators and observers only, so
    an agent could not see a session's participants at all."""

    @staticmethod
    def _rows(db) -> dict:
        overview = _tool_get_project_overview(db, 1, None)
        return {r["session_id"]: r for r in overview["sessions"]["items"]}

    @staticmethod
    def _slot(db, tag: str) -> SessionSpeaker:
        return db.query(SessionSpeaker).filter_by(speaker_code=tag).one()

    def test_a_session_lists_every_speaker_in_slot_order(self, db) -> None:
        speakers = self._rows(db)["s1"]["speakers"]
        # The smoke moderator is nobody anyone has identified, so it reads m?
        # (its transcript tag is still m1); the participant is its own tag.
        assert speakers == [
            {"code": "m?", "role": "researcher", "slot_code": "m1", "visible_quotes": 0},
            {"code": "p1", "role": "participant", "visible_quotes": 4},
        ]

    def test_a_session_with_no_speakers_still_carries_the_key(self, db) -> None:
        from bristlenose.server.models import Session as SessionModel

        db.add(SessionModel(project_id=1, session_id="s3", session_number=3))
        db.commit()
        assert self._rows(db)["s3"]["speakers"] == []

    @pytest.mark.parametrize("named, code", [(True, "o1"), (False, "o?")])
    def test_a_participant_recoded_as_observer_is_listed_as_what_it_is_now(
        self, db, named: bool, code: str,
    ) -> None:
        """A recode moves the speaker out of the participants. Its transcript
        tag (and its quotes' tag) stays p1, so the row says so."""
        slot = self._slot(db, "p1")
        slot.speaker_role = "observer"
        if named:
            person = Person(full_name="Olive Observer", short_name="Olive")
            db.add(person)
            db.flush()
            slot.person_id, slot.state = person.id, "confirmed"
        else:
            slot.person_id, slot.state = None, "cleared"
        db.commit()
        speakers = self._rows(db)["s1"]["speakers"]
        assert [s["role"] for s in speakers] == ["researcher", "observer"]
        observer = next(s for s in speakers if s["role"] == "observer")
        assert (observer["code"], observer["slot_code"]) == (code, "p1")
        # Its quotes are set aside, not lost, and the row says how many, so a
        # session that suddenly shows no quotes explains itself (the 14 Nov
        # incident: a participant and a moderator had their roles swapped).
        assert observer["visible_quotes"] == 0
        assert observer["quotes_set_aside"] == 4
        # ...and a speaker nobody recoded carries no such key.
        assert all("quotes_set_aside" not in s for s in speakers if s is not observer)

    # --- A2: how many visible quotes each speaker has, per session ---------

    def _agrees_with_search(self, db) -> dict:
        """Every roster count equals the matching `search_quotes` rows. The
        search has no session filter and a tag such as m1 restarts in every
        session, so the rows are filtered by their session_id here."""
        rows = self._rows(db)
        found = _search(db, limit=50)["quotes"]
        for sid, row in rows.items():
            here = [q for q in found if q["session_id"] == sid]
            assert row["visible_quotes"] == len(here)
            for sp in row["speakers"]:
                tag = sp.get("slot_code", sp["code"]).lower()
                mine = [q for q in here if q["participant"].lower() == tag]
                assert sp["visible_quotes"] == len(mine)
        return rows

    def test_a_count_equals_what_a_search_returns(self, db) -> None:
        rows = self._agrees_with_search(db)
        assert rows["s1"]["visible_quotes"] == 4
        assert [(s["code"], s["visible_quotes"]) for s in rows["s1"]["speakers"]] == [
            ("m?", 0), ("p1", 4),
        ]

    def test_hiding_a_quote_moves_the_count_and_the_search_together(self, db) -> None:
        quote = db.query(Quote).filter_by(participant_id="p1").first()
        db.add(QuoteState(quote_id=quote.id, is_hidden=True))
        db.commit()
        rows = self._agrees_with_search(db)
        assert rows["s1"]["visible_quotes"] == 3
        assert next(s for s in rows["s1"]["speakers"] if s["code"] == "p1")["visible_quotes"] == 3

    def test_a_quote_whose_paragraph_was_moved_to_someone_else_does_not_count(self, db) -> None:
        """The researcher moved the paragraph a quote came from to the moderator
        (picker's Paragraph scope): those words are no longer the participant's
        evidence, so neither the roster nor the search counts them."""
        from bristlenose.server.models import TranscriptSegment

        quote = db.query(Quote).filter(
            Quote.start_timecode >= 26, Quote.start_timecode < 27
        ).one()
        before = self._agrees_with_search(db)["s1"]["visible_quotes"]
        # Every paragraph the quote's words overlap goes to the moderator: a
        # quote spanning a moved and an unmoved paragraph would stay.
        for seg in db.query(TranscriptSegment).all():
            if seg.start_time < quote.end_timecode and seg.end_time > quote.start_timecode:
                seg.speaker_code, seg.moved_from = "m1", "p1"
        db.commit()
        rows = self._agrees_with_search(db)  # roster == search
        after = rows["s1"]["visible_quotes"]
        assert after < before
        # The roster says why the count fell: those quotes are set aside, not lost.
        p1 = next(s for s in rows["s1"]["speakers"] if s["code"] == "p1")
        assert p1["quotes_set_aside"] == before - after
        assert "q-p1-26" not in {q["quote_id"] for q in _search(db, limit=50)["quotes"]}

    def test_a_quote_credited_to_nobody_shows_as_the_gap_in_the_session_total(self, db) -> None:
        """A quote whose tag matches no slot in its session (what a renamed
        code leaves behind) belongs to no roster row; the session total
        exceeds the speakers' sum by exactly that quote, so the gap says it."""
        db.add(Quote(
            project_id=1, session_id="s1", participant_id="p9", start_timecode=200.0,
            end_timecode=205.0, text="Said by a tag nobody holds.",
            quote_type="screen_specific", sentiment="confusion", intensity=1,
        ))
        db.commit()
        row = self._agrees_with_search(db)["s1"]
        assert row["visible_quotes"] == 5
        assert sum(s["visible_quotes"] for s in row["speakers"]) == 4
        # ...and the row names the tag those quotes carry, so nobody has to guess.
        assert row["quotes_with_no_speaker"] == [{"tag": "p9", "visible_quotes": 1}]

    def test_a_speaker_row_carries_no_hidden_or_extracted_count(self, db) -> None:
        """Which participant's quotes were hidden is a side channel to what the
        researcher found sensitive: only the visible count is ever sent."""
        allowed = {"code", "role", "slot_code", "name", "visible_quotes", "quotes_set_aside"}
        for row in self._rows(db).values():
            for sp in row["speakers"]:
                assert set(sp) <= allowed
            assert "quotes_with_no_speaker" not in row  # nothing orphaned in the smoke study

    def _name_people(self, db) -> None:
        for i, p in enumerate(db.query(Person).all()):
            p.full_name = f"Jane Example{i}"
            p.short_name = f"Jane{i}"
        db.commit()

    @pytest.mark.usefixtures("mcp_follows_the_switch")
    def test_participant_names_ride_the_row_when_the_switch_is_off(self, db) -> None:
        self._name_people(db)
        participant = next(s for s in self._rows(db)["s1"]["speakers"] if s["code"] == "p1")
        assert participant["name"].startswith("Jane")

    def test_no_name_on_any_row_under_the_stored_preference(self, db) -> None:
        self._name_people(db)
        write_preference("anonymise", True)
        overview = _tool_get_project_overview(db, 1, None)
        for row in overview["sessions"]["items"]:
            assert all("name" not in s for s in row["speakers"])
        assert "jane" not in json.dumps(overview).casefold()

    def test_no_name_on_any_row_under_the_desktop_switch_with_the_flag_off(
        self, db, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """The Mac sets BRISTLENOSE_MCP_ANONYMISE and usually leaves the project
        flag False; a helper that read the flag directly would pass the test
        above and leak here."""
        from bristlenose.server.models import Project

        self._name_people(db)
        db.query(Project).one().mcp_anonymise = False
        db.commit()
        monkeypatch.setenv("BRISTLENOSE_MCP_ANONYMISE", "1")
        overview = _tool_get_project_overview(db, 1, None)
        for row in overview["sessions"]["items"]:
            assert all("name" not in s for s in row["speakers"])
        assert "jane" not in json.dumps(overview).casefold()


def test_every_result_carries_coverage_while_the_delivery_is_partial(db) -> None:
    """§5.5 of docs/design-progressive-lenses.md: mid-run, the agent is told how much
    the data covers, on every tool, and an invariant tells it to say so."""
    import anyio

    from bristlenose.server.mcp_server import create_mcp_server

    note = {"analysis": "running", "sessions_readable": 1, "sessions_total": 3,
            "sessions_with_quotes": 1}
    for coverage, expected in ((lambda: None, None), (lambda: note, note)):
        server = create_mcp_server(
            lambda: db, lambda: {"outcome": "in_progress"}, None, None, coverage=coverage,
        )

        async def _call(server=server):
            return await server.call_tool("get_project_overview", {"project_id": 1})

        result = anyio.run(_call)
        structured = result[1] if isinstance(result, tuple) else result.structured_content
        assert structured.get("coverage") == expected
    assert any("coverage note" in s for s in INVARIANTS)


def test_delivery_coverage_counts_from_the_overlay_and_the_ingest_facts(tmp_path) -> None:
    from types import SimpleNamespace

    from bristlenose.server.grounding import delivery_coverage
    from bristlenose.server.lens_readiness import Progress

    assert delivery_coverage(SimpleNamespace(progress=None)) is None
    state = SimpleNamespace(
        progress=Progress(readable=frozenset({"s1", "s2"}), quoted=frozenset({"s1"}), ended=True),
        project_dir=None,
    )
    assert delivery_coverage(state) == {
        "analysis": "stopped", "sessions_readable": 2, "sessions_total": 2,
        "sessions_with_quotes": 1,
    }


class TestPeopleSplit:
    """"How many participants said X" is a count of people, and total_matched
    counts quotes: one participant can give every one of them. The split is
    over everything matched, and names the participants with no match."""

    def _three_participants(self, db) -> None:
        """s1 keeps p1 and its four quotes; s2 adds p2 (two quotes, one of them
        frustration) and p3 (no quotes), with a moderator of its own."""
        from bristlenose.server.models import Session as SessionModel
        from bristlenose.server.speaker_slots import renumber

        second = SessionModel(project_id=1, session_id="s2", session_number=2)
        db.add(second)
        db.flush()
        for code, role in (("m1", "researcher"), ("p2", "participant"), ("p3", "participant")):
            db.add(SessionSpeaker(session_id=second.id, speaker_code=code, speaker_role=role))
        for start, feeling in ((30.0, "frustration"), (90.0, "delight")):
            db.add(Quote(
                project_id=1, session_id="s2", participant_id="p2", start_timecode=start,
                end_timecode=start + 8, text=f"A second participant on the dashboard at {start}.",
                quote_type="screen_specific", sentiment=feeling, intensity=2,
            ))
        renumber(db, 1)
        db.commit()

    def test_people_are_counted_apart_from_quotes(self, db) -> None:
        self._three_participants(db)
        result = _search(db)
        people = result["participants"]
        assert result["total_matched"] == 6
        assert people["considered"] == 3 and people["with_a_match"] == 2
        assert [(p["code"], p["sessions"], p["quotes"]) for p in people["matched"]] == [
            ("p1", ["s1"], 4), ("p2", ["s2"], 2),
        ]
        assert people["matched"][0]["sentiments"] == {
            "confusion": 1, "frustration": 2, "delight": 1,
        }
        assert people["without_a_match"] == [{"code": "p3", "sessions": ["s2"]}]
        assert "quotes_from_no_participant" not in people

    def test_the_split_is_over_everything_matched_not_the_page(self, db) -> None:
        self._three_participants(db)
        result = _search(db, limit=1)
        assert result["returned"] == 1
        assert [p["quotes"] for p in result["participants"]["matched"]] == [4, 2]

    def test_a_filter_moves_people_from_matched_to_without(self, db) -> None:
        self._three_participants(db)
        people = _search(db, sentiment="delight")["participants"]
        assert [(p["code"], p["quotes"], p["sentiments"]) for p in people["matched"]] == [
            ("p1", 1, {"delight": 1}), ("p2", 1, {"delight": 1}),
        ]
        people = _search(db, query="second participant")["participants"]
        assert [p["code"] for p in people["matched"]] == ["p2"]
        assert [p["code"] for p in people["without_a_match"]] == ["p1", "p3"]
        assert people["considered"] == 3

    def test_a_session_or_a_speaker_narrows_who_was_considered(self, db) -> None:
        """Nobody the search did not look at is reported as having no match."""
        self._three_participants(db)
        people = _search(db, session="s2")["participants"]
        assert people["considered"] == 2
        assert [p["code"] for p in people["without_a_match"]] == ["p3"]
        people = _search(db, participant="p3")["participants"]
        assert people["considered"] == 1 and people["matched"] == []
        assert people["without_a_match"] == [{"code": "p3", "sessions": ["s2"]}]

    def test_moderators_are_in_neither_list(self, db) -> None:
        self._three_participants(db)
        people = _search(db)["participants"]
        codes = [p["code"] for p in people["matched"] + people["without_a_match"]]
        assert codes == ["p1", "p2", "p3"]

    def test_a_removed_badge_counts_as_no_sentiment(self, db) -> None:
        from bristlenose.server.models import DeletedBadge

        quote = db.query(Quote).filter_by(project_id=1, sentiment="delight").one()
        db.add(DeletedBadge(quote_id=quote.id, sentiment="delight"))
        db.commit()
        (p1,) = _search(db)["participants"]["matched"]
        assert p1["sentiments"] == {"confusion": 1, "frustration": 2, "none": 1}

    def test_a_quote_nobody_holds_is_counted_for_no_one(self, db) -> None:
        db.add(Quote(
            project_id=1, session_id="s1", participant_id="p9", start_timecode=200.0,
            end_timecode=205.0, text="Credited to a tag nobody holds.",
            quote_type="screen_specific", sentiment="confusion", intensity=1,
        ))
        db.commit()
        result = _search(db)
        people = result["participants"]
        assert result["total_matched"] == 5
        assert people["quotes_from_no_participant"] == 1
        assert [(p["code"], p["quotes"]) for p in people["matched"]] == [("p1", 4)]
        assert people["considered"] == 1

    def test_the_count_agrees_with_the_overview(self, db) -> None:
        self._three_participants(db)
        overview = _tool_get_project_overview(db, 1, None)
        assert _search(db)["participants"]["considered"] == overview["participants"]["count"]

    def test_codes_sort_by_number(self, db) -> None:
        from bristlenose.server.mcp_server import _code_order

        assert sorted(["p10", "p2", "p?", "p1"], key=_code_order) == ["p1", "p2", "p10", "p?"]

    def test_the_agent_is_told_to_count_people(self) -> None:
        text = build_instructions()
        for phrase in ("count people and not quotes", "your reading", "on neither side"):
            assert phrase in text

    def test_two_unidentified_participants_are_two_people(self, db) -> None:
        """Two p? are not known to be the same person, so they never merge."""
        from bristlenose.server.models import Session as SessionModel
        from bristlenose.server.speaker_slots import renumber

        for number in (2, 3):
            added = SessionModel(project_id=1, session_id=f"s{number}", session_number=number)
            db.add(added)
            db.flush()
            db.add(SessionSpeaker(
                session_id=added.id, speaker_code="m1", speaker_role="participant",
            ))
        renumber(db, 1)
        db.commit()
        people = _search(db)["participants"]
        assert people["considered"] == 3
        # ...and the overview's total is the same three, one denominator.
        assert _tool_get_project_overview(db, 1, None)["participants"]["count"] == 3
        assert people["without_a_match"] == [
            {"code": "p?", "sessions": ["s2"], "slot_code": "m1"},
            {"code": "p?", "sessions": ["s3"], "slot_code": "m1"},
        ]

    def test_the_lists_run_in_code_order(self, db) -> None:
        from bristlenose.server.models import Session as SessionModel

        self._three_participants(db)
        second = db.query(SessionModel).filter_by(session_id="s2").one()
        db.add(SessionSpeaker(session_id=second.id, speaker_code="p10", speaker_role="participant"))
        db.commit()
        people = _search(db)["participants"]
        assert [p["code"] for p in people["without_a_match"]] == ["p3", "p10"]

    def test_a_participant_in_two_sessions_is_one_person(self, db) -> None:
        """p1 comes back for a second session: one person, both sessions, and
        the quotes of both counted together."""
        from bristlenose.server.models import Session as SessionModel
        from bristlenose.server.speaker_slots import renumber

        second = SessionModel(project_id=1, session_id="s2", session_number=2)
        db.add(second)
        db.flush()
        db.add(SessionSpeaker(session_id=second.id, speaker_code="p1", speaker_role="participant"))
        db.add(Quote(
            project_id=1, session_id="s2", participant_id="p1", start_timecode=60.0,
            end_timecode=70.0, text="Back for a second session.", quote_type="screen_specific",
            sentiment="confusion", intensity=1,
        ))
        renumber(db, 1)
        db.commit()
        result = _search(db)
        people = result["participants"]
        assert result["total_matched"] == 5
        assert people["considered"] == 1 and people["with_a_match"] == 1
        assert [(p["code"], p["sessions"], p["quotes"]) for p in people["matched"]] == [
            ("p1", ["s1", "s2"], 5),
        ]
        assert _tool_get_project_overview(db, 1, None)["participants"]["count"] == 1
        # One session searched: still that one person, with that session's quote.
        (only,) = _search(db, session="s2")["participants"]["matched"]
        assert (only["sessions"], only["quotes"]) == (["s2"], 1)
