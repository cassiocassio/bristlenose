"""Every surface that shows a quote's time shows the same one, and it is the
time the quote is said, not its paragraph's.

Design: docs/design-quote-play-from.md §5.2, §5.5. The smoke study stores no
word times, so on its own every quote would keep its stored start and these
tests could not fail. Each test gives the first participant paragraph word
times in which the quote starts after a lead-in ("Sure."), as a real
transcript does.
"""

from __future__ import annotations

import csv
import inspect
import io
import json
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from bristlenose.server import quote_times
from bristlenose.server.app import create_app
from bristlenose.server.models import Quote, TranscriptSegment
from bristlenose.utils.timecodes import format_timecode
from tests.conftest import AuthTestClient

_FIXTURE_DIR = Path(__file__).parent / "fixtures" / "smoke-test" / "input"

STORED = 10.0  # the paragraph's time: the quote's key, q-p1-10
SAID = 11.4  # when "I found the dashboard…" begins, after "Sure."
QUOTE = "q-p1-10"


def _time_the_first_answer(db, speaker: str = "p1") -> None:  # type: ignore[no-untyped-def]
    seg = db.query(TranscriptSegment).filter_by(speaker_code="p1", start_time=STORED).one()
    assert seg.text.startswith("Sure. I found the dashboard")
    words = seg.text.split()
    timed = [{"t": words[0], "s": STORED, "e": STORED + 0.4}]
    timed += [
        {"t": w, "s": round(SAID + 0.3 * i, 2), "e": round(SAID + 0.3 * i + 0.25, 2)}
        for i, w in enumerate(words[1:])
    ]
    seg.words_json = json.dumps(timed)
    seg.speaker_code = speaker
    db.commit()


@pytest.fixture()
def client() -> Iterator[TestClient]:
    app = create_app(project_dir=_FIXTURE_DIR, dev=True, db_url="sqlite://")
    db = app.state.db_factory()
    try:
        _time_the_first_answer(db)
    finally:
        db.close()
    yield AuthTestClient(app)


def _rows(client: TestClient) -> dict[str, dict]:
    data = client.get("/api/projects/1/quotes").json()
    groups = data["sections"] + data["themes"]
    return {q["dom_id"]: q for g in groups for q in g["quotes"]}


def test_the_row_says_when_the_quote_is_said_and_keeps_its_key(client: TestClient) -> None:
    row = _rows(client)[QUOTE]
    assert row["speech_start"] == SAID
    assert row["start_timecode"] == STORED  # the id above is built from this
    # Where the glow stops: the last word's end, which is not the stored end.
    last_word_ends = round(SAID + 0.3 * (len(row["text"].split()) - 1) + 0.25, 2)
    assert row["speech_end"] == last_word_ends != row["end_timecode"]
    (featured,) = [f for f in client.get("/api/projects/1/dashboard").json()["featured_quotes"]
                   if f["dom_id"] == QUOTE]
    assert featured["speech_end"] == last_word_ends


def test_a_quote_that_cannot_be_placed_says_its_stored_start(client: TestClient) -> None:
    others = [q for dom, q in _rows(client).items() if dom != QUOTE]
    assert others
    for q in others:
        assert q["speech_start"] == q["start_timecode"]


def test_the_csv_the_board_and_the_assistant_say_the_same_time(client: TestClient) -> None:
    from bristlenose.server.mcp_server import _tool_search_quotes
    from bristlenose.server.miro_export import build_columns

    said = "00:11"

    body = client.get("/api/projects/1/export/quotes.csv").text
    cells = [row for row in csv.reader(io.StringIO(body)) if any("dashboard pretty" in c for c in row)]
    assert len(cells) == 1
    assert said in cells[0] and "00:10" not in cells[0]

    db = client.app.state.db_factory()  # type: ignore[attr-defined]
    try:
        cards = [q for col in build_columns(db, 1, None, clips_base="https://x.example/c")
                 for q in col.quotes if q.text.startswith("I found the dashboard")]
        found = _tool_search_quotes(db, 1, "dashboard pretty", None, None, None, None, None,
                                    False, 10, 0)
        quote = db.query(Quote).filter_by(start_timecode=STORED).one()
        seg = db.query(TranscriptSegment).filter_by(start_time=STORED).one()
        last_word_ends = json.loads(seg.words_json)[len(quote.text.split())]["e"]
        spoken_for = round(last_word_ends - SAID, 1)
        assert spoken_for != round(quote.end_timecode - quote.start_timecode, 1)
        just_fits, too_long = (
            _tool_search_quotes(db, 1, "dashboard pretty", None, None, None, None, None,
                                False, 10, 0, max_duration_seconds=limit)["quotes"]
            for limit in (spoken_for, spoken_for - 0.1)
        )
        # A page sorted by length carries the same spoken times: the sort works
        # its spans out for every match and the rows reuse them.
        (by_length,) = _tool_search_quotes(db, 1, "dashboard pretty", None, None, None, None,
                                           None, False, 10, 0, sort="shortest")["quotes"]
        from bristlenose.server.grounding import assemble_corpus_context

        cited = assemble_corpus_context(db, 1).quotes_by_id[QUOTE]
    finally:
        db.close()
    assert [(c.start_timecode, c.speech_start) for c in cards] == [(STORED, SAID)]
    # A clip's file name stays on the stored second.
    assert cards[0].link_url == "https://x.example/c/s1-p1-10.mp4"
    assert [(q["quote_id"], q["timecode"]) for q in found["quotes"]] == [(QUOTE, said)]
    # Its end and its length are of the words said, and a length filter uses them.
    (row,) = found["quotes"]
    assert row["duration_seconds"] == spoken_for
    assert row["end_timecode"] == format_timecode(last_word_ends)
    assert [q["quote_id"] for q in just_fits] == [QUOTE] and too_long == []
    assert (by_length["timecode"], by_length["duration_seconds"]) == (said, spoken_for)
    # The in-app assistant's cited quote: the key, and the time to show.
    assert (cited.start_timecode, cited.speech_start) == (STORED, SAID)
    from bristlenose.server.routes.chat_lens import _quote_payload

    assert _quote_payload(cited)["speech_start"] == SAID

    featured = client.get("/api/projects/1/dashboard").json()["featured_quotes"]
    assert [f["speech_start"] for f in featured if f["dom_id"] == QUOTE] == [SAID]


def test_shortest_orders_by_the_words_said_not_by_the_stored_pair(client: TestClient) -> None:
    """Two quotes whose spoken lengths and stored lengths rank opposite ways."""
    from bristlenose.server.mcp_server import _tool_search_quotes

    db = client.app.state.db_factory()  # type: ignore[attr-defined]
    try:
        timed = db.query(Quote).filter_by(start_timecode=STORED).one()
        other = db.query(Quote).filter_by(start_timecode=26.0).one()
        spoken = quote_times.speech_spans(db, 1, [timed])[timed.id]
        said_for, stored_for = spoken[1] - spoken[0], timed.end_timecode - timed.start_timecode
        assert abs(said_for - stored_for) > 1.0
        # The other quote has no word times: its length is its stored pair, set between the two.
        other.end_timecode = other.start_timecode + (said_for + stored_for) / 2
        db.commit()
        found = _tool_search_quotes(db, 1, None, None, None, None, None, None, False, 50, 0,
                                    sort="shortest")["quotes"]
    finally:
        db.close()
    order = [q["quote_id"] for q in found if q["quote_id"] in (QUOTE, "q-p1-26")]
    assert order == ([QUOTE, "q-p1-26"] if said_for < stored_for else ["q-p1-26", QUOTE])


def test_a_place_at_or_after_the_quotes_own_end_is_not_used(client: TestClient) -> None:
    db = client.app.state.db_factory()  # type: ignore[attr-defined]
    try:
        quote = db.query(Quote).filter_by(start_timecode=STORED).one()
        quote.end_timecode = SAID  # the stored span now ends where the words are found
        db.commit()
    finally:
        db.close()
    assert _rows(client)[QUOTE]["speech_start"] == STORED


def test_a_clip_is_cut_by_when_the_quote_is_said_and_named_by_its_key(client: TestClient) -> None:
    from pathlib import Path

    from bristlenose.server import quote_times
    from bristlenose.server.clip_manifest import build_clip_filename, build_clip_manifest
    from bristlenose.server.routes.clips_export import _quotes_to_quotelike

    db = client.app.state.db_factory()  # type: ignore[attr-defined]
    try:
        quote = db.query(Quote).filter_by(start_timecode=STORED).one()
        said_from, said_to = quote_times.speech_spans(db, 1, [quote])[quote.id]
        seg = db.query(TranscriptSegment).filter_by(start_time=STORED).one()
        assert said_from == SAID
        assert said_to == json.loads(seg.words_json)[len(quote.text.split())]["e"]
        likes = _quotes_to_quotelike([quote], set(), set(), {quote.id: (said_from, said_to)})
        (spec,) = build_clip_manifest(
            likes, {}, {"s1": (Path("/m/v.mp4"), False)}, {"s1": 600.0},
        )
        assert (spec.start, spec.end) == (said_from - 3.0, said_to + 2.0)
        assert "00m10" in build_clip_filename(spec, 1, False)

        # An end that is not after the start: no clip, where there was a clip
        # of the padding and nothing of the quote.
        likes = _quotes_to_quotelike([quote], set(), set(), {quote.id: (SAID, SAID)})
        assert build_clip_manifest(
            likes, {}, {"s1": (Path("/m/v.mp4"), False)}, {"s1": 600.0},
        ) == []
    finally:
        db.close()


def test_the_tapestry_bar_and_the_autocode_review_row_say_it_too(client: TestClient) -> None:
    from bristlenose.server.models import AutoCodeJob, ProposedTag, TagDefinition

    db = client.app.state.db_factory()  # type: ignore[attr-defined]
    try:
        quote = db.query(Quote).filter_by(start_timecode=STORED).one()
        seg = db.query(TranscriptSegment).filter_by(start_time=STORED).one()
        last_word_ends = json.loads(seg.words_json)[len(quote.text.split())]["e"]
        job = AutoCodeJob(project_id=1, framework_id="garrett", status="completed")
        db.add(job)
        db.flush()
        tag = db.query(TagDefinition).first()
        db.add(ProposedTag(job_id=job.id, quote_id=quote.id, tag_definition_id=tag.id,
                           confidence=0.9, rationale="r"))
        db.commit()
    finally:
        db.close()

    (session,) = client.get("/api/projects/1/tapestry").json()["sessions"]
    first = min(session["quotes"], key=lambda q: q["t0"])
    assert (first["t0"], first["t1"]) == (SAID, last_word_ends)

    body = client.get("/api/projects/1/autocode/garrett/proposals?min_confidence=0").json()
    (row,) = [p for p in body["proposals"] if p["dom_id"] == QUOTE]
    assert (row["start_timecode"], row["speech_start"]) == (STORED, SAID)


def test_words_credited_to_another_speaker_are_used_when_the_speaker_has_none() -> None:
    """An old analysis that put every paragraph under one code."""
    app = create_app(project_dir=_FIXTURE_DIR, dev=True, db_url="sqlite://")
    db = app.state.db_factory()
    try:
        _time_the_first_answer(db, speaker="m1")
        quote = db.query(Quote).filter_by(start_timecode=STORED).one()
        assert quote_times.speech_starts(db, 1, [quote]) == {quote.id: SAID}
    finally:
        db.close()


def test_a_speaker_with_words_of_their_own_is_not_given_anothers() -> None:
    app = create_app(project_dir=_FIXTURE_DIR, dev=True, db_url="sqlite://")
    db = app.state.db_factory()
    try:
        _time_the_first_answer(db, speaker="m1")
        later = db.query(TranscriptSegment).filter_by(speaker_code="p1", start_time=26.0).one()
        later.words_json = json.dumps([{"t": "The", "s": 26.0, "e": 26.2}])
        db.commit()
        quote = db.query(Quote).filter_by(start_timecode=STORED).one()
        assert quote_times.speech_starts(db, 1, [quote]) == {quote.id: STORED}
    finally:
        db.close()


# ── Signals ─────────────────────────────────────────────────────────────────


def test_signals_quotes_carry_the_time_at_the_route_and_never_in_a_stored_report(
    client: TestClient,
) -> None:
    db = client.app.state.db_factory()  # type: ignore[attr-defined]
    try:
        quote = db.query(Quote).filter_by(start_timecode=STORED).one()
        entry = {"text": quote.text, "participant_id": "p1", "session_id": "s1",
                 "start_seconds": STORED, "intensity": 2}
        camel = {"text": quote.text, "pid": "p1", "sessionId": "s1", "startSeconds": STORED}
        stranger = {"text": "x", "participant_id": "p9", "session_id": "s1", "start_seconds": 3.0}
        report = {"codebooks": [{"signals": [{"quotes": [entry, stranger]}, {"quotes": [camel]}]}]}

        quote_times.attach_to_signals(db, 1, report)
        assert entry["speech_start"] == SAID
        assert camel["speechStart"] == SAID
        assert stranger["speech_start"] == 3.0  # unknown to the study: its own start
        assert entry["start_seconds"] == STORED  # the reference hash reads this

        quote_times.strip_from_signals(report)
        assert "speech_start" not in json.dumps(report)
        assert "speechStart" not in json.dumps(report)
    finally:
        db.close()


def test_the_live_signals_answers_carry_it_on_their_models(client: TestClient) -> None:
    """The smoke study is too small to raise a signal, so the routes' own
    quote models are handed to the function each route ends with."""
    from bristlenose.server.routes import signals

    db = client.app.state.db_factory()  # type: ignore[attr-defined]
    try:
        text = db.query(Quote).filter_by(start_timecode=STORED).one().text
        tag = signals.TagSignalQuote(text=text, participant_id="p1", session_id="s1",
                                     start_seconds=STORED, intensity=2)
        sentiment = signals._SentimentSignalQuoteOut(
            text=text, pid="p1", session_id="s1", start_seconds=STORED, intensity=2,
            segment_index=0,
        )
        quote_times.attach_to_signals(db, 1, [tag, {"nested": [sentiment]}])
    finally:
        db.close()
    assert tag.speech_start == SAID
    assert sentiment.model_dump(by_alias=True)["speechStart"] == SAID
    # A stopgap, read from the source: the smoke study raises no signal, so
    # the three live routes cannot be asked for one. The stored report's
    # route, the one the page reads, is asked below.
    for route in (signals.get_sentiment_analysis, signals.get_tag_analysis,
                  signals.get_codebook_analysis):
        assert "quote_times.attach_to_signals(" in inspect.getsource(route)


def test_the_stored_report_is_read_with_the_time_and_left_without_it(client: TestClient) -> None:
    from bristlenose.server.signal_snapshots import (
        latest_completed_snapshot,
        quote_reference_for_row,
        store_completed_snapshot,
    )

    db = client.app.state.db_factory()  # type: ignore[attr-defined]
    try:
        quote = db.query(Quote).filter_by(start_timecode=STORED).one()
        entry = {"text": quote.text, "participant_id": "p1", "session_id": "s1",
                 "start_seconds": STORED, "intensity": 2,
                 "quote_id": quote_reference_for_row(quote)}
        store_completed_snapshot(db, 1, source="t", payload={"codebooks": [
            {"codebook_id": "c", "signals": [{"signal_name": "n", "quotes": [entry]}]},
        ]})
        db.commit()
    finally:
        db.close()
    client.app.state.initial_signal_snapshot_pending = False  # type: ignore[attr-defined]

    for _ in range(2):  # reading twice: the first read must not have changed what is stored
        body = client.get("/api/projects/1/signals/snapshot").json()
        (sent,) = body["snapshot"]["codebooks"][0]["signals"][0]["quotes"]
        assert sent["speech_start"] == SAID and sent["start_seconds"] == STORED

    db = client.app.state.db_factory()  # type: ignore[attr-defined]
    try:
        assert "speech_start" not in latest_completed_snapshot(db, 1).payload
    finally:
        db.close()


def test_the_stored_signals_report_is_written_without_it() -> None:
    """Read from the source, a stopgap: the one writer runs the whole analysis
    and a model call before it stores, so it is not run here. What it pins is
    that the answer is stripped before `store_completed_snapshot` is called."""
    from bristlenose.server.routes import signals

    body = inspect.getsource(signals.materialise_completed_signal_snapshot)
    assert "strip_from_signals(result.model_dump" in body
    assert body.index("strip_from_signals") < body.index("store_completed_snapshot(")
