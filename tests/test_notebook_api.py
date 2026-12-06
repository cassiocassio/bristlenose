"""The notebook's storage and write paths (docs/design-notebook.md §4–§6).

What a researcher would notice if these broke: their writing is lost or
overwritten; a quote they put in the notebook vanishes on a re-run; a withdrawn
participant's words survive in the notebook or the file; a hidden quote's text
is handed out; one quote appears twice. Each test names the outcome it guards.
"""

from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from bristlenose.server.app import create_app
from bristlenose.server.importer import _pinned_quote_ids, import_project
from bristlenose.server.models import Notebook, NotebookBlock, Quote
from tests.conftest import AuthTestClient
from tests.server_fixtures import cluster, quote, quote_at, write_intermediate
from tests.server_fixtures import dom_id as dom

A, B = "aaaaaaaa", "bbbbbbbb"  # two editors' client ids


def _app(tmp_path: Path, clusters: list[dict], *, db_url: str = "sqlite://") -> Any:
    write_intermediate(tmp_path, clusters)
    return create_app(project_dir=tmp_path, dev=True, db_url=db_url)


def _two_sessions() -> list[dict]:
    return [
        cluster(
            "Dashboard",
            [
                quote("p1", 10, "Stays: the bank link was confusing"),
                quote("p1", 20, "Also stays"),
                quote("p2", 30, "Session two speaks", session="s2"),
            ],
        )
    ]


def _add(client: TestClient, qid: str, place: str = "end") -> Any:
    gen = client.get("/api/projects/1/notebook").json()["analysisGen"]
    return client.post(
        "/api/projects/1/notebook/blocks",
        json={"ref": {"kind": "quote", "id": qid, "gen": gen}, "place": place},
    )


def _get(client: TestClient, who: str = A) -> dict[str, Any]:
    r = client.get(f"/api/projects/1/notebook?client={who}")
    assert r.status_code == 200
    return r.json()


def _save(client: TestClient, nb: dict[str, Any], doc: dict[str, Any] | None = None,
          who: str = A, blocks: dict[str, Any] | None = None, base: int | None = None) -> Any:
    return client.put(
        "/api/projects/1/notebook",
        json={
            "doc": doc if doc is not None else nb["doc"],
            "base_revision": nb["revision"] if base is None else base,
            "lineage": nb["lineage"],
            "client": who,
            "blocks": blocks or {},
        },
    )


def _ev(block_id: str) -> dict[str, Any]:
    return {"type": "evidence", "attrs": {"blockId": block_id}}


def _para(text: str) -> dict[str, Any]:
    return {"type": "paragraph", "content": [{"type": "text", "text": text}]}


def _doc(*nodes: dict[str, Any], title: str = "Findings") -> dict[str, Any]:
    return {
        "type": "doc",
        "content": [{"type": "title", "content": [{"type": "text", "text": title}]}, *nodes],
    }


class TestAddingAndSaving:
    def test_an_empty_notebook_reads_as_a_title_and_nothing_else(self, tmp_path: Path) -> None:
        client = AuthTestClient(_app(tmp_path, _two_sessions()))
        nb = _get(client)
        assert nb["doc"] == {"type": "doc", "content": [{"type": "title"}]}
        assert nb["revision"] == 0 and nb["blocks"] == []

    def test_adding_a_quote_places_it_pins_it_and_draws_its_live_words(
        self, tmp_path: Path
    ) -> None:
        app = _app(tmp_path, _two_sessions())
        client = AuthTestClient(app)
        r = _add(client, dom("p1", 10))
        assert r.status_code == 200, r.text
        block_id = r.json()["blockId"]
        nb = _get(client)
        assert nb["doc"]["content"][-1] == _ev(block_id)
        [block] = nb["blocks"]
        assert block["status"] == "ok" and block["attached"] is True
        assert block["quote"]["text"] == "Stays: the bank link was confusing"
        db = app.state.db_factory()
        try:
            q = quote_at(db, 10)
            assert q.durable_id is not None, "adding to the notebook pins the quote"
            assert q.id in _pinned_quote_ids(db, 1)
        finally:
            db.close()

    def test_a_quote_is_in_the_notebook_once(self, tmp_path: Path) -> None:
        client = AuthTestClient(_app(tmp_path, _two_sessions()))
        first = _add(client, dom("p1", 10)).json()["blockId"]
        again = _add(client, dom("p1", 10))
        assert again.status_code == 409
        assert again.json()["reason"] == "already_in_notebook"
        assert again.json()["blockId"] == first
        assert len(_get(client)["blocks"]) == 1

    def test_the_researchers_writing_saves_and_reads_back(self, tmp_path: Path) -> None:
        client = AuthTestClient(_app(tmp_path, _two_sessions()))
        block_id = _add(client, dom("p1", 10)).json()["blockId"]
        nb = _get(client)
        doc = _doc(_para("Asking for bank details is where momentum goes."), _ev(block_id))
        r = _save(client, nb, doc, blocks={block_id: {"title": "The stop", "note": "No reason given"}})
        assert r.status_code == 200, r.text
        after = _get(client)
        assert after["doc"] == doc
        assert after["revision"] == nb["revision"] + 1
        assert after["blocks"][0]["title"] == "The stop"
        assert after["blocks"][0]["note"] == "No reason given"

    def test_a_stale_save_is_refused_and_told_the_current_revision(self, tmp_path: Path) -> None:
        client = AuthTestClient(_app(tmp_path, _two_sessions()))
        nb = _get(client)
        assert _save(client, nb, _doc(_para("first"))).status_code == 200
        stale = _save(client, nb, _doc(_para("written against the old copy")))
        assert stale.status_code == 409
        assert stale.json()["reason"] == "revision_conflict"
        assert stale.json()["revision"] == nb["revision"] + 1
        assert "first" in json.dumps(_get(client)["doc"]), "the stale save wrote nothing"

    def test_a_save_sent_again_after_its_reply_was_lost_is_answered_as_kept(
        self, tmp_path: Path
    ) -> None:
        """The connection dropped after the server kept the save, so the client
        sends it again with the same base: it is the client's own write, not a
        clash (silent-failure review, 6 Dec 2026). Nothing changes, no bump."""
        client = AuthTestClient(_app(tmp_path, _two_sessions()))
        block_id = _add(client, dom("p1", 10)).json()["blockId"]
        nb = _get(client)
        doc = _doc(_para("kept, but the reply was lost"), _ev(block_id))
        fields = {block_id: {"title": "The stop", "note": "", "clipOpen": False}}
        first = _save(client, nb, doc, blocks=fields)
        assert first.status_code == 200, first.text
        again = _save(client, nb, doc, blocks=fields)  # the same base, the same words
        assert again.status_code == 200, again.text
        assert again.json() == first.json()
        assert _get(client)["revision"] == nb["revision"] + 1  # not bumped twice

    def test_a_different_save_on_the_same_old_base_is_still_a_clash(self, tmp_path: Path) -> None:
        """Only the very save the server kept is answered as kept: anything else
        on the old base, from this client or another, is refused as before."""
        client = AuthTestClient(_app(tmp_path, _two_sessions()))
        block_id = _add(client, dom("p1", 10)).json()["blockId"]
        nb = _get(client)
        doc = _doc(_para("kept"), _ev(block_id))
        assert _save(client, nb, doc, blocks={block_id: {"title": "One"}}).status_code == 200
        # The same client, other words; the same words, another title; another client.
        other_words = _save(client, nb, _doc(_para("kept, then more"), _ev(block_id)))
        other_title = _save(client, nb, doc, blocks={block_id: {"title": "Two"}})
        other_client = _save(client, nb, doc, who=B)
        for r in (other_words, other_title):
            assert r.status_code == 409 and r.json()["reason"] == "revision_conflict", r.text
        assert other_client.status_code == 409, other_client.text
        assert _get(client)["blocks"][0]["title"] == "One"

    def test_an_unknown_block_id_is_dropped_not_refused(self, tmp_path: Path) -> None:
        """An undo can restore a node whose row has been swept; the save must
        still go through, or every later keystroke is lost."""
        client = AuthTestClient(_app(tmp_path, _two_sessions()))
        nb = _get(client)
        ghost = str(uuid.uuid4())
        r = _save(client, nb, _doc(_para("kept"), _ev(ghost)))
        assert r.status_code == 200, r.text
        assert r.json()["dropped"] == [ghost]
        assert _get(client)["doc"] == _doc(_para("kept"))

    def test_removing_then_adding_again_brings_back_title_and_note(self, tmp_path: Path) -> None:
        client = AuthTestClient(_app(tmp_path, _two_sessions()))
        block_id = _add(client, dom("p1", 10)).json()["blockId"]
        nb = _get(client)
        _save(client, nb, _doc(_ev(block_id)), blocks={block_id: {"note": "my reading"}})
        removed = client.post("/api/projects/1/notebook/blocks/remove", json={"quoteId": dom("p1", 10)})
        assert removed.status_code == 200
        nb = _get(client)
        assert nb["doc"] == _doc(), "the node left the document"
        back = _add(client, dom("p1", 10)).json()
        assert back["blockId"] == block_id
        assert _get(client)["blocks"][0]["note"] == "my reading"

    def test_undo_of_a_removal_by_saving_the_node_back_reattaches_and_repins(
        self, tmp_path: Path
    ) -> None:
        app = _app(tmp_path, _two_sessions())
        client = AuthTestClient(app)
        block_id = _add(client, dom("p1", 10)).json()["blockId"]
        nb = _get(client)
        assert _save(client, nb, _doc()).status_code == 200  # the editor deleted it
        nb = _get(client)
        assert nb["blocks"][0]["attached"] is False
        assert _save(client, nb, _doc(_ev(block_id))).status_code == 200  # ⌘Z
        assert _get(client)["blocks"][0]["attached"] is True

    def test_two_blocks_for_one_quote_never_both_attach(self, tmp_path: Path) -> None:
        """Remove from the card, add again from Quotes, then ⌘Z in the editor
        restores the old node: one block survives, the save does not fail."""
        client = AuthTestClient(_app(tmp_path, _two_sessions()))
        old = _add(client, dom("p1", 10)).json()["blockId"]
        nb = _get(client)
        assert _save(client, nb, _doc()).status_code == 200
        # A second block row for the same quote cannot be made while one exists
        # detached: the add reuses it, so the editor's restore and the add agree.
        new = _add(client, dom("p1", 10)).json()["blockId"]
        assert new == old
        nb = _get(client)
        r = _save(client, nb, _doc(_ev(old), _ev(old)))
        assert r.status_code == 200
        assert _get(client)["doc"] == _doc(_ev(old)), "a duplicated node is kept once"


class TestQuotesShowTheNotebook:
    def test_a_card_says_whether_its_quote_is_in_the_notebook(self, tmp_path: Path) -> None:
        client = AuthTestClient(_app(tmp_path, _two_sessions()))
        _add(client, dom("p1", 10))
        body = client.get("/api/projects/1/quotes").json()
        flags = {q["dom_id"]: q["in_notebook"] for s in body["sections"] for q in s["quotes"]}
        assert flags[dom("p1", 10)] is True
        assert flags[dom("p1", 20)] is False


class TestTheSchema:
    @pytest.mark.parametrize(
        "bad",
        [
            {"type": "doc", "content": [_para("no title first")]},
            _doc({"type": "html", "content": [{"type": "text", "text": "<script>"}]}),
            _doc({"type": "paragraph", "attrs": {"style": "x"}}),
            _doc({"type": "paragraph", "content": [
                {"type": "text", "text": "click", "marks": [{"type": "link", "attrs": {"href": "javascript:alert(1)"}}]}
            ]}),
            _doc({"type": "evidence", "attrs": {"blockId": "not-a-uuid"}}),
            _doc({"type": "paragraph", "content": [{"type": "mention", "attrs": {"code": "Maya"}}]}),
            _doc({"type": "paragraph", "content": [{"type": "text", "text": ""}]}),
        ],
    )
    def test_a_document_outside_the_schema_is_refused_with_a_path(
        self, tmp_path: Path, bad: dict[str, Any]
    ) -> None:
        client = AuthTestClient(_app(tmp_path, _two_sessions()))
        r = _save(client, _get(client), bad)
        assert r.status_code == 422, r.text
        assert r.json()["reason"] == "invalid" and r.json()["path"].startswith("$")

    def test_a_mention_must_be_a_speaker_of_this_study(self, tmp_path: Path) -> None:
        client = AuthTestClient(_app(tmp_path, _two_sessions()))
        nb = _get(client)
        mention = {"type": "paragraph", "content": [{"type": "mention", "attrs": {"code": "p9"}}]}
        assert _save(client, nb, _doc(mention)).status_code == 422
        ok = {"type": "paragraph", "content": [{"type": "mention", "attrs": {"code": "p1"}}]}
        assert _save(client, nb, _doc(ok)).status_code == 200


class TestOneEditorAtATime:
    def test_a_second_editor_is_refused_until_it_takes_the_lease(self, tmp_path: Path) -> None:
        client = AuthTestClient(_app(tmp_path, _two_sessions()))
        assert _save(client, _get(client), _doc(_para("A writes"))).status_code == 200
        nb_b = _get(client, B)
        assert nb_b["lease"]["heldByOther"] is True
        refused = _save(client, nb_b, _doc(_para("B writes")), who=B)
        assert refused.status_code == 409 and refused.json()["reason"] == "lease_held"
        assert client.post("/api/projects/1/notebook/lease", json={"client": B}).status_code == 200
        assert _save(client, _get(client, B), _doc(_para("B writes")), who=B).status_code == 200
        a_again = _save(client, _get(client, A), _doc(_para("A again")))
        assert a_again.json()["reason"] == "lease_held"

    def test_a_page_that_goes_away_releases_its_lease(self, tmp_path: Path) -> None:
        """A reload must not lock the researcher out of their own notebook."""
        client = AuthTestClient(_app(tmp_path, _two_sessions()))
        assert _save(client, _get(client), _doc(_para("A writes"))).status_code == 200
        assert _get(client, B)["lease"]["heldByOther"] is True
        # Another editor cannot release A's lease.
        client.post("/api/projects/1/notebook/lease/release", json={"client": B})
        assert _get(client, B)["lease"]["heldByOther"] is True
        client.post("/api/projects/1/notebook/lease/release", json={"client": A})
        assert _get(client, B)["lease"]["heldByOther"] is False

    def test_an_editor_whose_notebook_was_replaced_is_told_so(self, tmp_path: Path) -> None:
        client = AuthTestClient(_app(tmp_path, _two_sessions()))
        nb = _get(client)
        assert _save(client, nb, _doc(_para("x"))).status_code == 200
        nb = _get(client)
        nb["lineage"] = "0" * 32  # a notebook discarded by a Re-analyse
        r = _save(client, nb, _doc(_para("old text")))
        assert r.status_code == 409 and r.json()["reason"] == "notebook_replaced"


class TestEvidenceStatus:
    def test_a_hidden_quote_cannot_be_added(self, tmp_path: Path) -> None:
        client = AuthTestClient(_app(tmp_path, _two_sessions()))
        client.put("/api/projects/1/hidden", json={dom("p1", 10): True})
        r = _add(client, dom("p1", 10))
        assert r.status_code == 422 and r.json()["reason"] == "hidden"

    def test_hiding_a_notebook_quote_hands_out_its_status_never_its_words(
        self, tmp_path: Path
    ) -> None:
        client = AuthTestClient(_app(tmp_path, _two_sessions()))
        _add(client, dom("p1", 10))
        client.put("/api/projects/1/hidden", json={dom("p1", 10): True})
        [block] = _get(client)["blocks"]
        assert block["status"] == "hidden"
        assert "quote" not in block
        assert "bank link" not in json.dumps(block)

    def test_a_reference_without_its_analysis_is_refused(self, tmp_path: Path) -> None:
        client = AuthTestClient(_app(tmp_path, _two_sessions()))
        bare = client.post(
            "/api/projects/1/notebook/blocks", json={"ref": {"kind": "quote", "id": dom("p1", 10)}}
        )
        assert bare.status_code == 422 and bare.json()["reason"] == "stale_reference"

    def test_a_reference_from_another_study_or_analysis_is_refused(self, tmp_path: Path) -> None:
        client = AuthTestClient(_app(tmp_path, _two_sessions()))
        foreign = client.post(
            "/api/projects/1/notebook/blocks",
            json={"ref": {"kind": "quote", "id": dom("p1", 10), "gen": "f" * 32}},
        )
        assert foreign.status_code == 422 and foreign.json()["reason"] == "stale_reference"

    def test_the_condition_poll_carries_the_notebook_revision(self, tmp_path: Path) -> None:
        client = AuthTestClient(_app(tmp_path, _two_sessions()))
        assert client.get("/api/projects/1/condition").json()["notebook_revision"] is None
        _add(client, dom("p1", 10))
        assert client.get("/api/projects/1/condition").json()["notebook_revision"] == 1


class TestAcrossReimports:
    def test_a_notebook_quote_survives_a_reimport_that_drops_it(self, tmp_path: Path) -> None:
        app = _app(tmp_path, _two_sessions())
        client = AuthTestClient(app)
        _add(client, dom("p2", 30))
        db = app.state.db_factory()
        try:
            kept_id = quote_at(db, 30).id
            # The pipeline stops emitting the quote; its session is still there.
            write_intermediate(
                tmp_path,
                [cluster("Dashboard", [quote("p1", 10, "Stays"), quote("p2", 99, "New", session="s2")])],
            )
            import_project(db, tmp_path)
            db.commit()
            assert db.get(Quote, kept_id) is not None, "the notebook arm pins it"
        finally:
            db.close()
        assert _get(client)["blocks"][0]["status"] == "ok"

    def test_withdrawing_a_session_takes_its_evidence_out_of_the_notebook(
        self, tmp_path: Path
    ) -> None:
        app = _app(tmp_path, _two_sessions())
        client = AuthTestClient(app)
        gone = _add(client, dom("p2", 30)).json()["blockId"]
        stays = _add(client, dom("p1", 10)).json()["blockId"]
        nb = _get(client)
        _save(client, nb, _doc(_para("Prose stays"), _ev(gone), _ev(stays)),
              blocks={gone: {"note": "about the withdrawn one"}})
        db = app.state.db_factory()
        try:
            write_intermediate(tmp_path, [cluster("Dashboard", [quote("p1", 10, "Stays")])])
            import_project(db, tmp_path)
            db.commit()
            assert db.query(NotebookBlock).filter_by(block_id=gone).first() is None
        finally:
            db.close()
        after = _get(client)
        # A marker where the evidence was, carrying nothing, until dismissed.
        assert after["doc"] == _doc(_para("Prose stays"), {"type": "removedEvidence"}, _ev(stays))
        assert after["removedNotice"] == 1
        assert "withdrawn" not in json.dumps(after)
        dismissed = client.post("/api/projects/1/notebook/notice/dismiss")
        assert dismissed.status_code == 200
        after = _get(client)
        assert after["doc"] == _doc(_para("Prose stays"), _ev(stays))
        assert after["removedNotice"] == 0

    def test_a_reimport_that_drifts_a_quote_keeps_a_removed_blocks_note(
        self, tmp_path: Path
    ) -> None:
        """Only a withdrawn session's evidence is purged. A removed (detached)
        block whose quote the pipeline stops emitting keeps its note, so undo
        across an Analyse still has something to bring back."""
        app = _app(tmp_path, _two_sessions())
        client = AuthTestClient(app)
        block = _add(client, dom("p1", 20)).json()["blockId"]
        nb = _get(client)
        _save(client, nb, _doc(_ev(block)), blocks={block: {"note": "kept across drift"}})
        nb = _get(client)
        _save(client, nb, _doc())  # removed in the editor: detached, unpinned
        db = app.state.db_factory()
        try:
            write_intermediate(
                tmp_path,
                [cluster("Dashboard", [quote("p1", 10, "Stays"), quote("p2", 30, "s2 stays", session="s2")])],
            )
            import_project(db, tmp_path)
            db.commit()
            row = db.query(NotebookBlock).filter_by(block_id=block).one()
            assert row.note == "kept across drift"
            assert row.quote_id is None, "its quote went; the row stays and draws as gone"
        finally:
            db.close()
        assert _get(client)["removedNotice"] == 0, "drift is not a withdrawal"


class TestConsentBytes:
    @pytest.mark.parametrize("detached", [False, True], ids=["attached", "removed-first"])
    def test_a_withdrawn_participants_block_leaves_no_bytes_in_the_file(
        self, tmp_path: Path, detached: bool
    ) -> None:
        """The title and note a researcher wrote about a withdrawn participant's
        quote, edited twice, are gone from the database file and its WAL after
        the purge. Negative control: the same sweep finds them before it."""
        sentinel_note = "ZQXJNOTESENTINEL"
        sentinel_old = "ZQXJOLDERSENTINEL"
        db_path = tmp_path / "study.db"
        app = _app(tmp_path, _two_sessions(), db_url=f"sqlite:///{db_path}")
        client = AuthTestClient(app)
        gone = _add(client, dom("p2", 30)).json()["blockId"]
        nb = _get(client)
        _save(client, nb, _doc(_ev(gone)), blocks={gone: {"note": sentinel_old}})
        nb = _get(client)
        _save(client, nb, _doc(_ev(gone)), blocks={gone: {"note": sentinel_note}})

        def sweep() -> bytes:
            found = b""
            for p in tmp_path.glob("study.db*"):
                found += p.read_bytes()
            return found

        if detached:  # the researcher removed the block before the withdrawal
            nb = _get(client)
            assert _save(client, nb, _doc()).status_code == 200
        before = sweep()
        assert sentinel_note.encode() in before, "negative control: present before the purge"

        db = app.state.db_factory()
        try:
            write_intermediate(tmp_path, [cluster("Dashboard", [quote("p1", 10, "Stays")])])
            import_project(db, tmp_path)
            db.commit()
        finally:
            db.close()
        app.state.db_engine.dispose() if hasattr(app.state, "db_engine") else None
        after = sweep()
        assert sentinel_note.encode() not in after
        assert sentinel_old.encode() not in after, "an earlier version of the note too"


class TestRobustness:
    @pytest.mark.parametrize(
        "body",
        [
            '{"doc": {"type": "doc", "content": [{"type": "title", "content": [{"type": "text", "text": "\\ud800"}]}]}, "base_revision": 0, "client": "aaaaaaaa"}',
            '{"doc": {"type": "doc", "content": [{"type": "title"}]}, "base_revision": 0, "client": "aaaaaaaa", "blocks": {"x": {"note": "\\udc00"}}}',
            "[" * 200_000,
        ],
    )
    def test_hostile_saves_are_refused_not_crashed(self, tmp_path: Path, body: str) -> None:
        client = AuthTestClient(_app(tmp_path, _two_sessions()))
        r = client.put("/api/projects/1/notebook", content=body, headers={"Content-Type": "application/json"})
        assert r.status_code == 422, r.text

    def test_a_lone_surrogate_in_a_reference_is_refused(self, tmp_path: Path) -> None:
        client = AuthTestClient(_app(tmp_path, _two_sessions()))
        r = client.post(
            "/api/projects/1/notebook/blocks",
            content='{"ref": {"kind": "quote", "id": "q-p1-\\ud800"}}',
            headers={"Content-Type": "application/json"},
        )
        assert r.status_code == 422, r.text

    @pytest.mark.parametrize(
        ("fn", "path", "body"),
        [
            ("remove_block", "/notebook/blocks/remove", {"quoteId": "q-p1-10"}),
            ("take_lease", "/notebook/lease", {"client": "aaaaaaaa"}),
            ("release_lease", "/notebook/lease/release", {"client": "aaaaaaaa"}),
            ("dismiss_notice", "/notebook/notice/dismiss", None),
        ],
    )
    def test_a_busy_database_is_busy_on_every_write(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fn: str, path: str, body: Any
    ) -> None:
        """Review, 6 Dec: these answered 500 where the save and the add answer
        503 busy, so a lock held past the timeout read as a server fault."""
        from sqlalchemy.exc import OperationalError

        from bristlenose.server import notebook as nbk

        def locked(*_a: Any, **_k: Any) -> Any:
            raise OperationalError("UPDATE", {}, Exception("database is locked"))

        monkeypatch.setattr(nbk, fn, locked)
        client = AuthTestClient(_app(tmp_path, _two_sessions()), raise_server_exceptions=False)
        r = client.post(f"/api/projects/1{path}", json=body)
        assert (r.status_code, r.json().get("reason")) == (503, "busy"), r.text

    def test_the_open_editor_renews_its_lease_without_taking_anothers(self, tmp_path: Path) -> None:
        client = AuthTestClient(_app(tmp_path, _two_sessions()))
        assert client.post("/api/projects/1/notebook/lease", json={"client": A, "take": False}).json() == {"held": True}
        assert client.post("/api/projects/1/notebook/lease", json={"client": B, "take": False}).json() == {"held": False}
        assert client.post("/api/projects/1/notebook/lease", json={"client": A, "take": False}).json() == {"held": True}


class TestNotebookRowSurvivesAsCuration:
    def test_evidence_counts_as_curation(self) -> None:
        from bristlenose.server.importer import _CURATION_TABLES

        assert "notebook_blocks" in _CURATION_TABLES

    def test_an_empty_notebook_is_not_curation_but_writing_is(self, tmp_path: Path) -> None:
        from bristlenose.server.notebook import notebook_has_writing

        app = _app(tmp_path, _two_sessions())
        client = AuthTestClient(app)
        client.post("/api/projects/1/notebook/lease", json={"client": A})  # opened the editor
        db = app.state.db_factory()
        try:
            assert notebook_has_writing(db, 1) is False
        finally:
            db.close()
        assert _save(client, _get(client), _doc(_para("a thought"))).status_code == 200
        db = app.state.db_factory()
        try:
            assert notebook_has_writing(db, 1) is True
        finally:
            db.close()


def test_the_row_exists_after_a_write(tmp_path: Path) -> None:
    app = _app(tmp_path, _two_sessions())
    client = AuthTestClient(app)
    _add(client, dom("p1", 10))
    db = app.state.db_factory()
    try:
        assert db.query(Notebook).count() == 1
    finally:
        db.close()


class TestOversizedSave:
    """An oversized save is refused before it is held in memory (security review,
    6 Dec 2026): by its declared length unread, and by what has arrived."""

    @staticmethod
    def _call(headers: list[tuple[bytes, bytes]], chunks: int, chunk: int) -> tuple[Any, int]:
        import asyncio

        from starlette.requests import Request

        from bristlenose.server.routes.notebook import put_notebook

        read = 0

        async def receive() -> dict[str, Any]:
            nonlocal read
            read += 1
            return {"type": "http.request", "body": b"x" * chunk, "more_body": read < chunks}

        scope = {"type": "http", "method": "PUT", "path": "/api/projects/1/notebook",
                 "headers": headers, "query_string": b""}
        return asyncio.run(put_notebook(1, Request(scope, receive))), read

    def test_a_declared_oversized_body_is_refused_unread(self) -> None:
        response, read = self._call([(b"content-length", b"999999999")], chunks=1, chunk=10)
        assert response.status_code == 413
        assert read == 0

    def test_an_undeclared_oversized_body_is_cut_off_once_past_the_cap(self) -> None:
        response, read = self._call([], chunks=100, chunk=1_000_000)  # 100 MB offered
        assert response.status_code == 413
        assert read < 10  # stopped a few megabytes in, not at the end
