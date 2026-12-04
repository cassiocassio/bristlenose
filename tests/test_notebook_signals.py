"""Signal cards in the notebook (docs/design-notebook.md §5.2, §6.1).

What a researcher would notice if these broke: a signal they put in the
notebook shows something the Signals lens no longer does (a quote hidden
since), or comes in twice; adding one fails for a card the lens shows; a card
that has gone takes their title and note with it; or a quote on the card is
taken as already in the notebook, so Quotes' button lies.
"""

from __future__ import annotations

from typing import Any

from fastapi.testclient import TestClient

from bristlenose.server import grounding
from bristlenose.server.models import Quote
from bristlenose.server.notebook import attached_quote_ids
from tests.test_serve_signals_api import _create_tagged_project
from tests.test_signal_snapshot_filter import _set_hidden, _stored_project


def _gen(client: TestClient) -> str | None:
    return client.get("/api/projects/1/notebook").json()["analysisGen"]


def _cards(client: TestClient) -> list[tuple[str, dict[str, Any]]]:
    snap = client.get("/api/projects/1/signals/snapshot").json()["snapshot"]
    return [(cb["codebook_id"], s) for cb in snap["codebooks"] for s in cb["signals"]]


def _key(sig: dict[str, Any]) -> str:
    return f"{sig['source_type']}|{sig['location']}|{sig['group_name']}"


def _add_signal(client: TestClient, codebook: str, key: str, place: str = "end") -> Any:
    return client.post(
        "/api/projects/1/notebook/blocks",
        json={
            "ref": {"kind": "signal", "codebook": codebook, "key": key, "gen": _gen(client)},
            "place": place,
        },
    )


def _blocks(client: TestClient) -> list[dict[str, Any]]:
    return client.get("/api/projects/1/notebook?client=aaaaaaaa").json()["blocks"]


class TestAddingASignal:
    def test_a_card_the_lens_shows_goes_in_and_reads_as_the_lens_draws_it(self) -> None:
        client = _stored_project()
        codebook, sig = _cards(client)[0]
        r = _add_signal(client, codebook, _key(sig))
        assert r.status_code == 200, r.text
        assert r.json()["attached"] is True
        [block] = _blocks(client)
        assert block["kind"] == "signal" and block["status"] == "ok"
        assert "quote" not in block
        card = block["signal"]
        assert card["key"] == _key(sig) and card["codebook_id"] == codebook
        assert card["label"] == sig["label"] and card["location"] == sig["location"]
        assert [q["text"] for q in card["quotes"]] == [q["text"] for q in sig["quotes"]]
        assert card["codebook_name"] and isinstance(card["participant_ids"], list)

    def test_twice_is_the_one_block(self) -> None:
        client = _stored_project()
        codebook, sig = _cards(client)[0]
        first = _add_signal(client, codebook, _key(sig)).json()["blockId"]
        again = _add_signal(client, codebook, _key(sig))
        assert again.status_code == 409
        assert again.json()["reason"] == "already_in_notebook"
        assert again.json()["blockId"] == first
        assert len(_blocks(client)) == 1

    def test_the_same_key_in_another_codebook_is_another_card(self) -> None:
        client = _stored_project()
        codebook, sig = _cards(client)[0]
        r = _add_signal(client, codebook + "-other", _key(sig))
        assert r.status_code == 404 and r.json()["reason"] == "not_found"

    def test_a_card_the_lens_does_not_show_is_refused(self) -> None:
        client = _stored_project()
        codebook, _sig = _cards(client)[0]
        r = _add_signal(client, codebook, "section|Nowhere|Nothing")
        assert r.status_code == 404 and r.json()["reason"] == "not_found"

    def test_a_study_with_no_signals_yet_says_so(self) -> None:
        client = _create_tagged_project()  # no snapshot stored
        r = _add_signal(client, "any", "section|A|B")
        assert r.status_code == 422 and r.json()["reason"] == "no_signals"

    def test_a_reference_without_a_codebook_or_key_is_refused(self) -> None:
        client = _stored_project()
        for ref in ({"kind": "signal", "key": "x"}, {"kind": "signal", "codebook": "c"},
                    {"kind": "signal", "codebook": "c", "key": ""}):
            r = client.post(
                "/api/projects/1/notebook/blocks",
                json={"ref": {**ref, "gen": _gen(client)}, "place": "end"},
            )
            assert r.status_code == 422 and r.json()["reason"] == "invalid_reference", ref

    def test_a_quote_on_the_card_is_not_thereby_in_the_notebook(self) -> None:
        """§17 question 11, proposed no: Quotes' Add to Notebook stays truthful."""
        client = _stored_project()
        codebook, sig = _cards(client)[0]
        _add_signal(client, codebook, _key(sig))
        db = client.app.state.db_factory()
        try:
            assert attached_quote_ids(db, 1) == set()
        finally:
            db.close()


class TestWhatTheCardShowsLater:
    def test_a_quote_hidden_since_leaves_the_card_and_all_hidden_leaves_it_gone(self) -> None:
        client = _stored_project()
        codebook, sig = max(_cards(client), key=lambda c: len(c[1]["quotes"]))
        _add_signal(client, codebook, _key(sig))
        texts = [q["text"] for q in sig["quotes"]]
        db = client.app.state.db_factory()
        try:
            rows = db.query(Quote).filter(Quote.project_id == 1, Quote.text.in_(texts)).all()
            ids = [q.id for q in rows]
        finally:
            db.close()
        assert ids, "the card's quotes are rows in the study"
        _set_hidden(client, ids[0], True)
        [block] = _blocks(client)
        if len(texts) > 1:
            assert block["status"] == "ok"
            shown = [q["text"] for q in block["signal"]["quotes"]]
            assert rows[0].text not in shown or texts.count(rows[0].text) > 1
        for qid in ids:
            _set_hidden(client, qid, True)
        [block] = _blocks(client)
        assert block["status"] == "gone" and block["reason"] == "signal_gone"
        assert "signal" not in block  # if not in the lens, not shared

    def test_a_removed_card_comes_back_with_its_title_and_note(self) -> None:
        client = _stored_project()
        codebook, sig = _cards(client)[0]
        bid = _add_signal(client, codebook, _key(sig)).json()["blockId"]
        nb = client.get("/api/projects/1/notebook?client=aaaaaaaa").json()
        client.post("/api/projects/1/notebook/lease", json={"client": "aaaaaaaa", "take": True})
        nb = client.get("/api/projects/1/notebook?client=aaaaaaaa").json()
        saved = client.put(
            "/api/projects/1/notebook",
            json={
                "doc": nb["doc"], "base_revision": nb["revision"], "lineage": nb["lineage"],
                "client": "aaaaaaaa",
                "blocks": {bid: {"title": "Why the bank step stalls", "note": "Ask design", "clipOpen": False}},
            },
        )
        assert saved.status_code == 200, saved.text
        removed = client.post("/api/projects/1/notebook/blocks/remove", json={"blockId": bid})
        assert removed.status_code == 200, removed.text
        back = _add_signal(client, codebook, _key(sig)).json()
        assert back["blockId"] == bid
        # The answer carries them, so the editor shows (and saves) them, not blanks.
        assert back["title"] == "Why the bank step stalls" and back["note"] == "Ask design"
        [block] = _blocks(client)
        assert block["title"] == "Why the bank step stalls" and block["note"] == "Ask design"

    def test_the_cards_are_read_once_for_any_number_of_signal_blocks(self, monkeypatch) -> None:
        client = _stored_project()
        cards = _cards(client)
        for codebook, sig in cards[:3]:
            _add_signal(client, codebook, _key(sig))
        calls = []
        real = grounding.signal_cards

        def counted(db: Any, project_id: int) -> Any:
            calls.append(project_id)
            return real(db, project_id)

        monkeypatch.setattr(grounding, "signal_cards", counted)
        _blocks(client)
        assert calls == [1]


class TestASignalInWhatIsPublished:
    """Every output carries the card as the lens heads it and its finding,
    with the researcher's title and note; none counts it as left out."""

    def _rendered(self) -> Any:
        from bristlenose.server.notebook_render import Block, Rendered

        card = Block(
            "signal", title="Why the bank step stalls", note="Ask design",
            label="Frustration", place="Checkout", finding="The bank step loses people",
            narrative="Three of five stopped at the bank link.",
        )
        return Rendered(blocks=[card], manifest=[], left_out={}, anonymise=False)

    def test_each_writer_carries_the_card(self) -> None:
        import io

        import docx

        from bristlenose.server.notebook_render import (
            to_docx,
            to_ir,
            to_markdown,
            to_rich_html,
            to_slack_messages,
        )

        r = self._rendered()
        words = ["Why the bank step stalls", "Frustration", "Checkout",
                 "The bank step loses people", "Three of five stopped", "Ask design"]
        texts = {
            "markdown": to_markdown(r),
            "html": to_rich_html(r),
            "slack": str(to_slack_messages(r)),
            "page": str(to_ir(r)),
            "docx": "\n".join(p.text for p in docx.Document(io.BytesIO(to_docx(r))).paragraphs),
        }
        for name, text in texts.items():
            for w in words:
                assert w in text, (name, w)

    def test_an_ok_signal_block_is_drawn_not_counted_as_left_out(self) -> None:
        from bristlenose.server import notebook_render
        from bristlenose.server.models import Project

        client = _stored_project()
        codebook, sig = _cards(client)[0]
        _add_signal(client, codebook, _key(sig))
        db = client.app.state.db_factory()
        try:
            project = db.get(Project, 1)
            rendered = notebook_render.render(db, project, anonymise=False, include_clips=False)
        finally:
            db.close()
        kinds = [b.kind for b in rendered.blocks]
        assert "signal" in kinds
        assert rendered.left_out == {}
        [block] = [b for b in rendered.blocks if b.kind == "signal"]
        assert block.label == (sig["label"] or sig["group_name"]) and block.place == sig["location"]


class TestTheNarrativeAsTheLensShowsIt:
    """§6.1: if not in the lens, not shared. The lens shows the claim alone once
    a card has evidence assertions (the evidence half was written over every
    quote, a hidden one included); outputs must not carry more."""

    def test_the_claim_alone_once_the_card_has_evidence_assertions(self) -> None:
        from bristlenose.server.notebook_render import _shown_narrative

        text = "Bank linking stalls sign-up. || Maya stopped at it, and so did Priya."
        assert _shown_narrative({"elaboration": text, "evidence_assertions": [{"id": "a"}]}) == (
            "Bank linking stalls sign-up."
        )
        assert _shown_narrative({"elaboration": text, "had_evidence_assertions": True}) == (
            "Bank linking stalls sign-up."
        )
        # No assertions: both halves, never the marker.
        both = _shown_narrative({"elaboration": text})
        assert "||" not in both and "Priya" in both
        assert _shown_narrative({}) == ""

    def test_an_export_leaves_out_what_the_lens_withholds(self, monkeypatch) -> None:
        from bristlenose.server import notebook_render
        from bristlenose.server.models import Project

        client = _stored_project()
        codebook, sig = _cards(client)[0]
        _add_signal(client, codebook, _key(sig))
        real = grounding.signal_cards

        def with_prose(db: Any, project_id: int) -> Any:
            cards = real(db, project_id)
            for card in cards.values():
                card["elaboration"] = "The claim. || Words over a hidden quote."
                card["had_evidence_assertions"] = True
            return cards

        monkeypatch.setattr(grounding, "signal_cards", with_prose)
        db = client.app.state.db_factory()
        try:
            rendered = notebook_render.render(db, db.get(Project, 1), anonymise=False, include_clips=False)
        finally:
            db.close()
        md = notebook_render.to_markdown(rendered)
        assert "The claim." in md
        assert "hidden quote" not in md and "||" not in md
