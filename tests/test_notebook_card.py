"""A notebook block's own version of its card (docs/design-notebook-editing-generated.md §0).

What a researcher would notice if these broke: words they changed on a signal
card in the notebook come back as the model's after a reload, or leak into the
Signals lens; a piece they removed still turns up in the Markdown, Word, Slack
or page they hand to stakeholders; Revert leaves something behind; or a
hostile save stores more than words and piece names.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from bristlenose.server import notebook_schema as schema
from bristlenose.server.notebook import normalise_card
from tests.conftest import AuthTestClient
from tests.server_fixtures import dom_id as dom
from tests.test_notebook_api import _add, _app, _two_sessions
from tests.test_notebook_signals import _add_signal, _cards, _key
from tests.test_signal_snapshot_filter import _stored_project

A = "aaaaaaaa"


def _nb(client: TestClient) -> dict[str, Any]:
    r = client.get(f"/api/projects/1/notebook?client={A}")
    assert r.status_code == 200
    return r.json()


def _save_card(client: TestClient, block_id: str, card: Any) -> Any:
    nb = _nb(client)
    return client.put(
        "/api/projects/1/notebook",
        json={
            "doc": nb["doc"],
            "base_revision": nb["revision"],
            "lineage": nb["lineage"],
            "client": A,
            "blocks": {block_id: {"card": card}},
        },
    )


def _signal_block(client: TestClient) -> tuple[str, dict[str, Any]]:
    codebook, sig = _cards(client)[0]
    r = _add_signal(client, codebook, _key(sig))
    assert r.status_code == 200, r.text
    return r.json()["blockId"], sig


def _render(client: TestClient) -> Any:
    from bristlenose.server import notebook_render
    from bristlenose.server.models import Project

    db = client.app.state.db_factory()
    try:
        return notebook_render.render(db, db.get(Project, 1), anonymise=False, include_clips=False)
    finally:
        db.close()


class TestTheBlocksOwnVersion:
    def test_words_and_removed_pieces_are_kept_and_read_back(self) -> None:
        client = _stored_project()
        bid, _sig = _signal_block(client)
        card = {"text": {"finding": "Bank details, before a price"}, "hidden": ["chip", "q:q-p1-10"]}
        r = _save_card(client, bid, card)
        assert r.status_code == 200, r.text
        [block] = _nb(client)["blocks"]
        assert block["card"] == {"text": {"finding": "Bank details, before a price"},
                                 "hidden": ["chip", "q:q-p1-10"]}

    def test_revert_is_null_and_reads_as_generated(self) -> None:
        client = _stored_project()
        bid, _sig = _signal_block(client)
        _save_card(client, bid, {"text": {"claim": "Mine"}})
        assert _save_card(client, bid, None).status_code == 200
        assert _nb(client)["blocks"][0]["card"] is None
        # An empty version is no version: nothing stored.
        _save_card(client, bid, {"text": {}, "hidden": []})
        assert _nb(client)["blocks"][0]["card"] is None

    def test_nothing_is_written_back_to_the_signals_lens(self) -> None:
        client = _stored_project()
        bid, sig = _signal_block(client)
        _save_card(client, bid, {"text": {"finding": "Mine now", "claim": "Mine too"}})
        after = [s for _cb, s in _cards(client) if _key(s) == _key(sig)][0]
        assert after.get("signal_name") == sig.get("signal_name")
        assert after.get("elaboration") == sig.get("elaboration")
        # And the block's card still reads the generated one underneath.
        assert _nb(client)["blocks"][0]["signal"]["key"] == _key(sig)

    def test_a_removed_and_re_added_card_comes_back_with_its_version(self) -> None:
        client = _stored_project()
        bid, sig = _signal_block(client)
        _save_card(client, bid, {"hidden": ["footer"]})
        assert client.post("/api/projects/1/notebook/blocks/remove", json={"blockId": bid}).status_code == 200
        codebook = _cards(client)[0][0]
        again = _add_signal(client, codebook, _key(sig))
        assert again.status_code == 200
        assert again.json()["card"] == {"hidden": ["footer"]}

    def test_a_save_sent_twice_is_one_save(self) -> None:
        client = _stored_project()
        bid, _sig = _signal_block(client)
        nb = _nb(client)
        body = {
            "doc": nb["doc"], "base_revision": nb["revision"], "lineage": nb["lineage"],
            "client": A, "blocks": {bid: {"card": {"hidden": ["chip"], "text": {"claim": "x"}}}},
        }
        first = client.put("/api/projects/1/notebook", json=body)
        # The same version in another key order is the same save (canonical JSON).
        body["blocks"] = {bid: {"card": {"text": {"claim": "x"}, "hidden": ["chip", "chip"]}}}
        again = client.put("/api/projects/1/notebook", json=body)
        assert first.status_code == again.status_code == 200
        assert again.json()["revision"] == first.json()["revision"]


class TestOutputs:
    def test_the_researchers_words_go_out_and_removed_pieces_do_not(self) -> None:
        client = _stored_project()
        bid, sig = _signal_block(client)
        _save_card(client, bid, {"text": {"claim": "Two of five gave up."}, "hidden": ["chip", "headline"]})
        [block] = [b for b in _render(client).blocks if b.kind == "signal"]
        assert block.narrative == "Two of five gave up."
        assert block.label == "" and block.place == "" and block.finding == ""

    def test_every_writer_copes_with_a_card_that_kept_only_its_claim(self) -> None:
        import io

        import docx

        from bristlenose.server.notebook_render import (
            to_docx,
            to_ir,
            to_markdown,
            to_rich_html,
            to_slack_messages,
        )

        client = _stored_project()
        bid, sig = _signal_block(client)
        _save_card(client, bid, {"text": {"claim": "Only this."}, "hidden": ["chip", "headline"]})
        r = _render(client)
        md = to_markdown(r)
        assert "Only this." in md and "****" not in md and sig["location"] not in md
        html = to_rich_html(r)
        assert "Only this." in html and "<strong></strong>" not in html
        slack = str(to_slack_messages(r))
        assert "Only this." in slack and "**" not in slack
        word = "\n".join(p.text for p in docx.Document(io.BytesIO(to_docx(r))).paragraphs)
        assert "Only this." in word and sig["location"] not in word
        assert "Only this." in str(to_ir(r))

    def test_unchanged_it_reads_exactly_as_the_lens_shows_it(self) -> None:
        from bristlenose.server.notebook_render import _shown_narrative, _signal_block

        for sig in (
            {"elaboration": "Claim. || Evidence.", "evidence_assertions": [{"id": "a"}]},
            {"elaboration": "Claim. || Evidence."},
            {"elaboration": "Only a claim."},
            {"elaboration": ""},
        ):
            row = {"signal": sig, "title": "", "note": "", "card": None}
            assert _signal_block(row).narrative == _shown_narrative(sig), sig

    def test_the_rest_is_a_piece_of_its_own_where_the_lens_shows_it(self) -> None:
        from bristlenose.server.notebook_render import _signal_block

        sig = {"elaboration": "Claim. || Evidence."}
        row = {"signal": sig, "title": "", "note": "", "card": {"text": {"rest": "Mine."}}}
        assert _signal_block(row).narrative == "Claim. Mine."
        row["card"] = {"hidden": ["rest"]}
        assert _signal_block(row).narrative == "Claim."

    def test_a_card_with_every_output_piece_removed_draws_no_empty_quote(self) -> None:
        from bristlenose.server.notebook_render import to_rich_html

        client = _stored_project()
        bid, _sig = _signal_block(client)
        _save_card(client, bid, {"hidden": ["chip", "headline", "claim"]})
        assert "<blockquote></blockquote>" not in to_rich_html(_render(client))


class TestWhatASaveMayStore:
    @pytest.mark.parametrize(
        "card",
        [
            "words",
            {"text": "words"},
            {"text": {"finding": 3}},
            {"text": {"finding": "x" * 2001}},
            {"text": {"finding": "a\x00b"}},
            {"text": {"<script>": "x"}},
            {"text": {"": "x"}},
            {"hidden": "chip"},
            {"hidden": ["no spaces allowed"]},
            {"hidden": ["x" * 97]},
            {"hidden": [f"q:{i}" for i in range(257)]},
            {"html": "<b>x</b>"},
        ],
    )
    def test_anything_but_words_and_piece_names_is_refused(self, card: Any) -> None:
        with pytest.raises(schema.NotebookInvalidError):
            normalise_card(card, "blocks.x.card")

    def test_a_refused_card_refuses_the_save(self) -> None:
        client = _stored_project()
        bid, _sig = _signal_block(client)
        r = _save_card(client, bid, {"hidden": ["no spaces allowed"]})
        assert r.status_code == 422

    def test_a_quote_block_keeps_no_card(self, tmp_path: Path) -> None:
        # In v1 a quote is edited as a quote, everywhere (owner, 8 Dec 2026).
        client = AuthTestClient(_app(tmp_path, _two_sessions()))
        bid = _add(client, dom("p1", 10)).json()["blockId"]
        assert _save_card(client, bid, {"hidden": ["chip"]}).status_code == 200
        assert _nb(client)["blocks"][0]["card"] is None


class TestTheNameCheckReadsTheResearchersWords:
    """Review, 8 Dec 2026: words the researcher puts on a card are their writing,
    as a note is, and go out in every output; the name check must read them."""

    def test_a_name_typed_into_a_finding_is_found_and_a_removed_one_is_not(self) -> None:
        from bristlenose.server.names import check_names
        from bristlenose.server.notebook_render import _card_words_out

        doc = {"type": "doc", "content": [{"type": "title"}]}
        row = {"card": {"text": {"finding": "Sarah gave up", "b:ea_1": "Sarah again"}}}
        words = _card_words_out(row)
        assert words == {"finding": "Sarah gave up"}  # a bullet never goes out
        res = check_names(doc, {}, ["Sarah Jones"], card_text={"blk": words}).to_json()
        assert res["status"] == "found"
        [hit] = res["hits"]
        assert hit["place"] == "card" and hit["blockId"] == "blk" and hit["piece"] == "finding"
        row["card"]["hidden"] = ["headline"]
        assert _card_words_out(row) == {}

    def test_the_check_over_a_notebook_reads_its_cards(self, monkeypatch) -> None:
        from bristlenose.server import notebook as nb_store
        from bristlenose.server import notebook_render
        from bristlenose.server.models import Project

        monkeypatch.setattr(notebook_render, "participant_roster", lambda db, pid: ["Maya Patel"])
        client = _stored_project()
        bid, _sig = _signal_block(client)
        db = client.app.state.db_factory()
        try:
            project = db.get(Project, 1)
            before = notebook_render.check_names_for(db, project, nb_store.read(db, project))
            _save_card(client, bid, {"text": {"claim": "Maya gave up"}})
            after = notebook_render.check_names_for(db, project, nb_store.read(db, project))
        finally:
            db.close()
        assert before["status"] == "found_none"
        assert after["status"] == "found"
        assert [(h["place"], h["piece"]) for h in after["hits"]] == [("card", "claim")]


class TestMarkdownLeavesNoBlankLines:
    def test_a_card_with_nothing_left_to_carry_writes_nothing(self) -> None:
        from bristlenose.server.notebook_render import Block, _md_blocks

        empty = Block("signal", title="", note="", label="", place="", finding="", narrative="")
        assert _md_blocks([empty]) == []
