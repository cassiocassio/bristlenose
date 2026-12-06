"""The notebook's outputs (docs/design-notebook.md §12): what leaves the app.

What a researcher would notice if these broke: a participant named in a file
they chose to anonymise; a hidden quote's words in something they sent; a link
to a clip that was never made; a Slack post refused for its size; their writing
mangled into a heading or a list it never was. Each test names the outcome.
"""

from __future__ import annotations

import io
import json
from pathlib import Path
from typing import Any

from bristlenose.server.anonymise import name_withheld, shown_name
from bristlenose.server.models import NotebookBlock, Person, QuoteState, SessionSpeaker
from bristlenose.server.models import Session as SessionModel
from bristlenose.server.names import FOUND, FOUND_NONE, NOT_CHECKED, check_names
from bristlenose.server.notebook_render import SLACK_BLOCKS_MAX, SLACK_TEXT_MAX
from tests.conftest import AuthTestClient
from tests.server_fixtures import dom_id as dom
from tests.test_notebook_api import _add, _app, _doc, _ev, _get, _para, _save, _two_sessions

NAME = "Ana Pérez"


def _study(tmp_path: Path) -> tuple[Any, AuthTestClient]:
    """The two-session study, with p1 named and a named moderator."""
    app = _app(tmp_path, _two_sessions())
    db = app.state.db_factory()
    s1 = db.query(SessionModel).filter_by(session_id="s1").one()
    ana = Person(full_name=NAME, short_name="Ana", code="p1")
    mod = Person(full_name="Rosa Moderator", short_name="Rosa", code="m1")
    db.add_all([ana, mod])
    db.flush()
    db.add_all(
        [
            SessionSpeaker(session_id=s1.id, person_id=ana.id, speaker_code="p1",
                           speaker_role="participant"),
            SessionSpeaker(session_id=s1.id, person_id=mod.id, speaker_code="m1",
                           speaker_role="researcher"),
        ]
    )
    db.commit()
    db.close()
    return app, AuthTestClient(app)


def _write(client: AuthTestClient, *nodes: dict[str, Any], blocks: dict[str, Any] | None = None,
           title: str = "Findings") -> None:
    nb = _get(client)
    r = _save(client, nb, _doc(*nodes, title=title), blocks=blocks)
    assert r.status_code == 200, r.text


def _render(client: AuthTestClient, fmt: str = "markdown", **params: Any) -> dict[str, Any]:
    q = "&".join(f"{k}={str(v).lower()}" for k, v in params.items())
    r = client.get(f"/api/projects/1/notebook/render?format={fmt}&{q}")
    assert r.status_code == 200, r.text
    return r.json()


class TestNamesRule:
    def test_a_participant_is_unnamed_and_a_moderator_keeps_their_name(self) -> None:
        assert shown_name("p3", "Ana", anonymise=True) == ""
        assert shown_name("m1", "Rosa", anonymise=True) == "Rosa"
        assert shown_name("o2", "Lee", anonymise=True) == "Lee"
        assert shown_name("p3", "Ana", anonymise=False) == "Ana"
        assert name_withheld("p12") and not name_withheld("m1")


class TestMarkdown:
    def test_writing_and_evidence_read_as_written_with_code_name_and_time(
        self, tmp_path: Path
    ) -> None:
        _app_, client = _study(tmp_path)
        bid = _add(client, dom("p1", 10)).json()["blockId"]
        heading = {"type": "heading", "attrs": {"level": 2},
                   "content": [{"type": "text", "text": "Banking"}]}
        olist = {"type": "orderedList", "attrs": {"start": 3}, "content": [
            {"type": "listItem", "content": [_para("third")]},
            {"type": "listItem", "content": [_para("fourth")]},
        ]}
        _write(client, heading, _para("Why they stall."), _ev(bid), olist,
               blocks={bid: {"title": "Linking a bank", "note": "Seen in 3 of 5."}})
        md = _render(client)["content"]
        assert md.startswith("# Findings\n")
        assert "## Banking" in md and "Why they stall." in md
        assert "**Linking a bank**" in md
        assert "> [00:10] “Stays: the bank link was confusing” — p1, Ana Pérez" in md
        assert "Seen in 3 of 5." in md
        assert "3. third\n4. fourth" in md

    def test_anonymise_leaves_the_code_and_drops_the_name(self, tmp_path: Path) -> None:
        _app_, client = _study(tmp_path)
        bid = _add(client, dom("p1", 10)).json()["blockId"]
        _write(client, _ev(bid))
        out = _render(client, anonymise=True)
        assert NAME not in out["content"] and "Ana" not in out["content"]
        assert "— p1" in out["content"]

    def test_text_that_looks_like_markdown_stays_text(self, tmp_path: Path) -> None:
        _app_, client = _study(tmp_path)
        _write(client, _para("# not a heading"), _para("1. not a list"), _para("- nor this"))
        md = _render(client)["content"]
        assert "\\# not a heading" in md
        assert "1\\. not a list" in md
        assert "\\- nor this" in md


class TestWhatIsLeftOut:
    def test_a_hidden_quote_is_counted_and_its_words_are_in_no_output(
        self, tmp_path: Path
    ) -> None:
        app, client = _study(tmp_path)
        bid = _add(client, dom("p1", 10)).json()["blockId"]
        _write(client, _para("Before"), _ev(bid))
        assert "bank link" in _render(client)["content"]  # shown until hidden
        db = app.state.db_factory()
        row = db.query(NotebookBlock).filter_by(block_id=bid).one()
        db.add(QuoteState(quote_id=row.quote_id, is_hidden=True))
        db.commit()
        db.close()
        for fmt in ("markdown", "rich", "slack"):
            out = _render(client, fmt)
            assert "bank link" not in json.dumps(out), fmt
            assert out["leftOut"] == {"hidden": 1}
        docx = client.get("/api/projects/1/notebook/export.docx")
        assert docx.status_code == 200
        assert b"bank link" not in _docx_text(docx.content).encode()


class TestClips:
    def test_open_clips_are_numbered_in_the_manifest_and_linked_by_its_path(
        self, tmp_path: Path
    ) -> None:
        _app_, client = _study(tmp_path)
        b1 = _add(client, dom("p1", 10)).json()["blockId"]
        b2 = _add(client, dom("p1", 20)).json()["blockId"]
        _write(client, _ev(b1), _ev(b2), blocks={b1: {"clipOpen": True}, b2: {"clipOpen": True}})
        out = _render(client, clips=True)
        assert [c["n"] for c in out["manifest"]] == [1, 2]
        for c in out["manifest"]:
            assert c["path"] in out["content"]
        assert out["clipsLeftOut"] == 0

    def test_clips_left_out_are_counted_and_never_linked(self, tmp_path: Path) -> None:
        _app_, client = _study(tmp_path)
        b1 = _add(client, dom("p1", 10)).json()["blockId"]
        _write(client, _ev(b1), blocks={b1: {"clipOpen": True}})
        out = _render(client, clips=False)
        assert out["manifest"] == [] and out["clipsLeftOut"] == 1
        assert "clips/" not in out["content"]


class TestSlack:
    def test_a_slack_post_is_always_anonymised_and_checked(self, tmp_path: Path) -> None:
        _app_, client = _study(tmp_path)
        bid = _add(client, dom("p1", 10)).json()["blockId"]
        _write(client, _para("Ana said it twice."), _ev(bid))
        out = _render(client, "slack", anonymise=False)
        assert out["anonymise"] is True
        assert NAME not in json.dumps(out["content"])
        assert out["names"]["status"] == FOUND  # "Ana" in the writing

    def test_long_writing_fits_slacks_limits(self, tmp_path: Path) -> None:
        _app_, client = _study(tmp_path)
        long = "word " * 1500  # 7,500 characters in one paragraph
        _write(client, *[_para(f"{i} {long}") for i in range(30)])
        messages = _render(client, "slack")["content"]
        assert messages
        for blocks in messages:
            assert len(blocks) <= SLACK_BLOCKS_MAX
            for b in blocks:
                if b["type"] == "section":
                    assert len(b["text"]["text"]) <= SLACK_TEXT_MAX


class TestRich:
    def test_typed_markup_is_text_not_markup(self, tmp_path: Path) -> None:
        _app_, client = _study(tmp_path)
        _write(client, _para("<img src=x onerror=alert(1)>"))
        html = _render(client, "rich")["content"]
        assert "<img" not in html and "&lt;img" in html

    def test_a_stored_unsafe_link_reaches_no_output_but_its_words_do(
        self, tmp_path: Path
    ) -> None:
        """A study folder from someone else brings its own database, whose notebook
        this server never validated: a javascript: link stored there must not
        become a link in any writer (security review, 6 Dec 2026)."""
        from bristlenose.server.models import Notebook

        app, client = _study(tmp_path)
        _write(client, _para("placeholder"))
        bad = {"type": "text", "text": "click here",
               "marks": [{"type": "link", "attrs": {"href": "javascript:alert(1)"}}]}
        good = {"type": "text", "text": " and the study site",
                "marks": [{"type": "link", "attrs": {"href": "https://example.org/study"}}]}
        db = app.state.db_factory()
        row = db.query(Notebook).one()
        row.doc = json.dumps(_doc({"type": "paragraph", "content": [bad, good]}))
        db.commit()
        db.close()
        for fmt in ("markdown", "rich", "slack"):  # the exported page filters its own (SAFE_HREF)
            out = json.dumps(_render(client, fmt))
            assert "javascript:" not in out, fmt
            assert "click here" in out, fmt
            assert "https://example.org/study" in out, fmt


class TestNameCheck:
    def _doc(self, text: str) -> dict[str, Any]:
        return _doc(_para(text))

    def test_finds_a_name_in_the_writing_and_says_where(self) -> None:
        res = check_names(self._doc("Then Ana gave up."), {}, ["Ana Pérez"])
        assert res.status == FOUND
        [hit] = res.hits
        assert hit.place == "doc" and hit.path == (1,) and (hit.start, hit.end) == (5, 8)

    def test_reads_titles_and_notes(self) -> None:
        res = check_names(_doc(), {"b1": ("", "Pérez again")}, ["Ana Pérez"])
        assert [(h.place, h.block_id) for h in res.hits] == [("note", "b1")]

    def test_never_says_clean_when_it_had_nothing_to_look_for(self) -> None:
        assert check_names(self._doc("Ana"), {}, []).status == NOT_CHECKED
        assert check_names(self._doc("nothing here"), {}, ["Ana"]).status == FOUND_NONE

    def test_does_not_flood_on_ordinary_words(self) -> None:
        res = check_names(self._doc("we will mark it, and may do so"), {}, ["Will", "Mark", "May"])
        assert res.status == FOUND_NONE

    def test_matches_scripts_without_spaces_and_inflected_forms(self) -> None:
        assert check_names(self._doc("田中さんは"), {}, ["田中 太郎"]).status == FOUND
        assert check_names(self._doc("Без Анны"), {}, ["Анна"]).status == FOUND
        assert check_names(self._doc("ILKAY said"), {}, ["İlkay"]).status == FOUND

    def test_the_answer_does_not_carry_the_names_it_found(self) -> None:
        res = check_names(self._doc("Then Ana gave up."), {}, ["Ana Pérez"]).to_json()
        assert "Ana" not in json.dumps(res)


class TestWord:
    def test_the_document_opens_and_carries_the_writing_and_the_quote(
        self, tmp_path: Path
    ) -> None:
        _app_, client = _study(tmp_path)
        bid = _add(client, dom("p1", 10)).json()["blockId"]
        _write(client, _para("Why they stall."), _ev(bid))
        r = client.get("/api/projects/1/notebook/export.docx?anonymise=true")
        assert r.status_code == 200
        assert "attachment" in r.headers["content-disposition"]
        text = _docx_text(r.content)
        assert "Why they stall." in text and "bank link was confusing" in text
        assert NAME not in text


def _docx_text(data: bytes) -> str:
    from docx import Document

    return "\n".join(p.text for p in Document(io.BytesIO(data)).paragraphs)



class TestReviewFixes:
    """Second review of the outputs (3 Dec 2026)."""

    def test_a_name_from_a_meeting_label_is_text_in_markdown(self) -> None:
        from bristlenose.server.notebook_render import Block, Rendered, to_markdown

        b = Block("evidence", quote="q", code="m1", name="Ana [x](http://evil) *b*", timecode="00:01")
        md = to_markdown(Rendered([b], [], {}, False))
        assert "x](http" not in md and "x\\](http" in md  # a link no more

    def test_a_quote_or_title_with_a_line_break_cannot_make_a_heading(self) -> None:
        from bristlenose.server.notebook_render import Block, Rendered, to_markdown

        b = Block("evidence", title="T\n\n# H", quote="first\n# second", code="p1", timecode="00:01")
        md = to_markdown(Rendered([b], [], {}, False))
        assert "\n# " not in md

    def test_a_tag_cannot_ping_a_slack_channel(self) -> None:
        from bristlenose.server.notebook_render import Block, Inline, Rendered, to_slack_messages

        b = Block("paragraph", [Inline("tag", "<!channel> R&D")])
        [[section]] = to_slack_messages(Rendered([b], [], {}, True))
        assert "<!channel>" not in section["text"]["text"]

    def test_a_long_quote_split_in_slack_stays_a_quote(self) -> None:
        from bristlenose.server.notebook_render import (
            SLACK_TEXT_MAX,
            Block,
            Rendered,
            _units,
            to_slack_messages,
        )

        b = Block("evidence", quote="R&D " * 1200, code="p1", timecode="00:01")
        sections = [x["text"]["text"] for m in to_slack_messages(Rendered([b], [], {}, True)) for x in m]
        assert len(sections) > 1
        for text in sections:
            assert _units(text) <= SLACK_TEXT_MAX
            assert text.startswith("> ")
            assert "&am\n" not in text and not text.rstrip().endswith("&am")

    def test_a_control_character_does_not_break_the_word_file(self) -> None:
        from bristlenose.server.notebook_render import Block, Inline, Rendered, to_docx

        blocks = [
            Block("paragraph", [Inline("text", "a\x01b")]),
            Block("evidence", title="t\x0b", note="n\x00", quote="q\x1f", code="p1", timecode="00:01"),
        ]
        assert _docx_text(to_docx(Rendered(blocks, [], {}, True))).startswith("ab")

    def test_accents_decomposed_forms_and_caseless_scripts_are_checked(self) -> None:
        import unicodedata

        cases = [
            ("Zoë", unicodedata.normalize("NFD", "Zoë said")),
            (unicodedata.normalize("NFD", "Renée"), "Renée said"),
            ("Pérez", "Perez said"),
            ("Søren", "Soren said"),
            ("محمد", "قال محمد"),
            ("דוד", "אמר דוד"),
        ]
        for name, text in cases:
            assert check_names(_doc(_para(text)), {}, [name]).status == FOUND, name
