"""An empty speaker is not shown (design-people.md §L4 P1, owner 1 Dec 2026).

A moderator or observer slot that no paragraph of its session is credited to is
not drawn: not in the transcript's header, the Sessions grid, "Moderated by",
the dashboard, the agent's session roster or an export. Nothing is deleted and
no write changes: the slot stays in the table, an undo (or a move back) shows it
again, and identity reads (``label_taken``, the people a picker offers) still
see a named one. Numbers stay counted over every slot with a person; letters
count the speakers shown (§L5, owner call 1). Every empty team slot, minted or
heard (owner call 2).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from bristlenose.server.routes import export as export_mod
from tests.test_serve_moderator_identities import _client, _reimport
from tests.test_serve_participant_recode import _with_quotes

V = "Thanks for having me, it is"


def _new(client: TestClient, position: int = 1, verify: str = V) -> int:
    resp = client.post("/api/projects/1/transcripts/s1/reassign",
                       json={"position": position, "verify": verify, "new": "moderator"})
    assert resp.status_code == 200, resp.text
    return resp.json()["id"]


def _move(client: TestClient, position: int, verify: str, slot: str) -> int:
    resp = client.post("/api/projects/1/transcripts/s1/reassign",
                       json={"position": position, "verify": verify, "slot": slot})
    assert resp.status_code == 200, resp.text
    return resp.json()["id"]


def _s1(client: TestClient) -> dict[str, Any]:
    body = client.get("/api/projects/1/sessions")
    assert body.status_code == 200, body.text
    return next(s for s in body.json()["sessions"] if s["session_id"] == "s1")


def _shown(client: TestClient) -> list[str]:
    return sorted(sp["slot_code"] for sp in _s1(client)["speakers"])


def _empty(client: TestClient) -> dict[str, dict[str, Any]]:
    return {sp["slot_code"]: sp for sp in _s1(client).get("empty_speakers", [])}


def _header(client: TestClient) -> list[str]:
    body = client.get("/api/projects/1/transcripts/s1")
    assert body.status_code == 200, body.text
    return [sp["code"] for sp in body.json()["speakers"]]


def _loop(client: TestClient) -> None:
    """The owner's report: New moderator twice on the same paragraph. The first
    makes m2 and moves the paragraph to it; the second makes m3 and leaves m2
    with nothing."""
    _new(client)
    _new(client)


class TestTheLoopLeavesNothingOnScreen:
    def test_the_emptied_unknown_is_not_drawn(self, tmp_path: Path) -> None:
        client = _client(_with_quotes(tmp_path))
        _loop(client)
        assert _shown(client) == ["m1", "m3", "p1"]
        assert "m2" in _empty(client), "kept, not deleted"
        assert "mC?" not in _header(client)

    def test_letters_close_up(self, tmp_path: Path) -> None:
        """Without P1 the survivor read mC?, a letter for a speaker nobody sees."""
        client = _client(_with_quotes(tmp_path))
        _loop(client)
        codes = {sp["slot_code"]: sp["speaker_code"] for sp in _s1(client)["speakers"]}
        assert codes["m3"] == "mB?"
        assert _header(client) == ["m1", "mB?", "p1"]

    def test_undo_shows_it_again(self, tmp_path: Path) -> None:
        client = _client(_with_quotes(tmp_path))
        _new(client)
        second = _new(client)
        client.delete(f"/api/projects/1/transcripts/s1/layout-edits/{second}")
        assert _shown(client) == ["m1", "m2", "p1"]
        assert _empty(client) == {}

    def test_a_re_import_keeps_it_hidden(self, tmp_path: Path) -> None:
        project = _with_quotes(tmp_path)
        client = _client(project)
        _loop(client)
        _reimport(client, project)
        assert _shown(client) == ["m1", "m3", "p1"]


class TestANamedSpeakerWithNoParagraphs:
    """Martin moderated s1; every paragraph of his is moved to the participant."""

    def _empty_martin(self, client: TestClient) -> None:
        _move(client, 0, "Welcome, thanks for coming in today.", "p1")
        _move(client, 2, "Shall we start?", "p1")

    def test_he_leaves_the_header_the_grid_and_moderated_by(self, tmp_path: Path) -> None:
        client = _client(_with_quotes(tmp_path))
        before = client.get("/api/projects/1/sessions").json()["moderator_names"]
        assert "Martin" in before
        self._empty_martin(client)
        assert _shown(client) == ["p1"]
        assert _empty(client)["m1"]["name"] == "Martin"
        assert "Martin" not in client.get("/api/projects/1/sessions").json()["moderator_names"]
        assert [c for c in _header(client) if c.startswith("m")] == []
        dash = client.get("/api/projects/1/dashboard")
        assert dash.status_code == 200, dash.text
        assert "Martin" not in json.dumps(
            [s for s in dash.json()["sessions"] if s["session_id"] == "s1"],
        )

    def test_his_number_stays_and_his_name_is_still_taken(self, tmp_path: Path) -> None:
        """Numbers count every slot with a person, so s2's Kerri stays m2; and
        a second "Martin Storey" is still refused (§J8.11)."""
        client = _client(_with_quotes(tmp_path))
        self._empty_martin(client)
        assert _empty(client)["m1"]["speaker_code"] == "m1"
        s2 = next(s for s in client.get("/api/projects/1/sessions").json()["sessions"]
                  if s["session_id"] == "s2")
        assert [sp["speaker_code"] for sp in s2["speakers"] if sp["slot_code"] == "m1"] == ["m2"]
        clash = client.put("/api/projects/1/sessions/s2/speakers/m1",
                           json={"full_name": "Martin Storey", "short_name": "Martin"})
        assert clash.status_code == 409, clash.text

    def test_a_move_back_brings_him_back(self, tmp_path: Path) -> None:
        client = _client(_with_quotes(tmp_path))
        self._empty_martin(client)
        _move(client, 2, "Shall we start?", "m1")
        assert _shown(client) == ["m1", "p1"]

    def test_the_agent_roster_leaves_him_out(self, tmp_path: Path) -> None:
        from bristlenose.server.grounding import resolve_session_speaker_names, session_team

        client = _client(_with_quotes(tmp_path))
        self._empty_martin(client)
        db = client.app.state.db_factory()
        try:
            assert session_team(db, 1).get("s1", []) == []
            assert "s1" not in resolve_session_speaker_names(db, 1)
        finally:
            db.close()


def test_a_write_to_a_hidden_slot_lands_and_nothing_breaks(tmp_path: Path) -> None:
    """The slot PUT, the swap and the pin sync read every slot: a hidden one is
    still a slot, and naming it keeps it hidden (it has no words)."""
    client = _client(_with_quotes(tmp_path))
    _loop(client)
    resp = client.put("/api/projects/1/sessions/s1/speakers/m2",
                      json={"full_name": "Ana Ruiz", "short_name": "Ana"})
    assert resp.status_code == 200, resp.text
    assert _empty(client)["m2"]["name"] == "Ana"
    for path in ("/sessions", "/dashboard", "/transcripts/s1", "/people"):
        assert client.get(f"/api/projects/1{path}").status_code == 200, path


def test_a_session_with_no_paragraphs_shows_every_speaker(tmp_path: Path) -> None:
    """The guard: a transcript that failed to import is not a session of empty
    speakers."""
    from bristlenose.server.models import Session as SessionModel
    from bristlenose.server.models import TranscriptSegment

    client = _client(_with_quotes(tmp_path))
    db = client.app.state.db_factory()
    try:
        s2 = db.query(SessionModel).filter_by(session_id="s2").one()
        db.query(TranscriptSegment).filter_by(session_id=s2.id).delete()
        db.commit()
    finally:
        db.close()
    s2 = next(s for s in client.get("/api/projects/1/sessions").json()["sessions"]
              if s["session_id"] == "s2")
    assert sorted(sp["slot_code"] for sp in s2["speakers"]) == ["m1", "p2"]


def test_the_export_carries_no_hidden_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The sweep: a name given to a speaker who is not shown is nowhere in the
    file, in any payload, today's or one added later."""
    client = _client(_with_quotes(tmp_path))
    _loop(client)
    assert client.put("/api/projects/1/sessions/s1/speakers/m2",
                      json={"full_name": "Zelda Quorn", "short_name": "Zelda"}).status_code == 200
    box: dict[str, Any] = {}

    def capture(export_data: dict[str, Any], theme_css: str) -> str:
        box["data"] = export_data
        return "<html></html>"

    monkeypatch.setattr(export_mod, "_build_export_html", capture)
    # Not vacuous: shown, she is in the file.
    _move(client, 1, V, "m2")
    assert client.get("/api/projects/1/export").status_code == 200
    assert "Zelda" in json.dumps(box["data"])
    _move(client, 1, V, "m3")
    assert client.get("/api/projects/1/export").status_code == 200
    assert "Zelda" not in json.dumps(box["data"])


class TestListsOfPeopleLeaveAHiddenModeratorOut:
    """``GET /people`` (the Quotes search's names, embedded in an export) and the
    agent's flat name map list people; ``label_taken`` asks who is somebody."""

    def _empty_martin(self, client: TestClient) -> None:
        _move(client, 0, "Welcome, thanks for coming in today.", "p1")
        _move(client, 2, "Shall we start?", "p1")

    def test_people_and_the_agent_names(self, tmp_path: Path) -> None:
        from bristlenose.server.grounding import resolve_speaker_names

        client = _client(_with_quotes(tmp_path))
        assert "m1" in client.get("/api/projects/1/people").json()
        self._empty_martin(client)
        people = client.get("/api/projects/1/people").json()
        assert "Martin" not in json.dumps(people)
        assert "p1" in people, "a participant is always shown"
        db = client.app.state.db_factory()
        try:
            assert "Martin" not in resolve_speaker_names(db, 1).values()
        finally:
            db.close()

    def test_a_re_import_keeps_him_hidden_and_known(self, tmp_path: Path) -> None:
        from bristlenose.server.speaker_slots import identities, label_taken

        project = _with_quotes(tmp_path)
        client = _client(project)
        self._empty_martin(client)
        _reimport(client, project)
        assert _shown(client) == ["p1"]
        assert _empty(client)["m1"]["name"] == "Martin"
        db = client.app.state.db_factory()
        try:
            assert any(p.full_name == "Martin Storey" for p in identities(db, 1).values())
            assert label_taken(db, 1, ["martin storey"], but=None) == "Martin Storey"
        finally:
            db.close()


def test_each_speaker_carries_its_paragraph_count(tmp_path: Path) -> None:
    """What the Paragraph scope reads to leave out a no-op New moderator (P4)."""
    client = _client(_with_quotes(tmp_path))
    _new(client)
    counts = {sp["slot_code"]: sp["paragraphs"] for sp in _s1(client)["speakers"]}
    # A participant moved off every paragraph is still drawn: P1 is the team's.
    assert counts == {"m1": 2, "m2": 1, "p1": 0}
    _new(client)
    assert _empty(client)["m2"]["paragraphs"] == 0


def test_no_two_speakers_shown_in_a_session_read_the_same_unknown_code(tmp_path: Path) -> None:
    """A hidden unknown reads a bare ``m?``; it must never share a code with
    one that is drawn (a badge is matched by code)."""
    client = _client(_with_quotes(tmp_path))
    for _ in range(4):
        _new(client)
    shown = [sp["speaker_code"] for sp in _s1(client)["speakers"]]
    assert len(shown) == len(set(shown))
    assert sorted(_empty(client)) == ["m2", "m3", "m4"]
    assert {sp["speaker_code"] for sp in _empty(client).values()} == {"m?"}


def test_a_recoded_participant_with_no_paragraphs_stays_shown(tmp_path: Path) -> None:
    """§J7 R2: a participant's tag recoded as a moderator owes its session a
    re-analysis, and the recode is undone from its badge. Hidden, the session
    would say it is owed one with nothing on screen to undo (Fable review,
    1 Dec 2026)."""
    client = _client(_with_quotes(tmp_path))
    _new(client)  # p1's only paragraph goes to a new moderator
    resp = client.put("/api/projects/1/sessions/s1/speakers/p1", json={"kind": "moderator", "clear": True})
    assert resp.status_code == 200, resp.text
    assert "p1" in _shown(client)
    assert _s1(client)["needs_reanalysis"] is True


def test_the_agent_overview_leaves_a_hidden_speaker_out(tmp_path: Path) -> None:
    """The MCP project overview's per-session roster, not only the helpers."""
    from bristlenose.server.mcp_server import _tool_get_project_overview

    client = _client(_with_quotes(tmp_path))
    _loop(client)  # m2 is left with no paragraph
    db = client.app.state.db_factory()
    try:
        overview = _tool_get_project_overview(db, 1, {"outcome": "completed"})
    finally:
        db.close()
    s1 = next(r for r in overview["sessions"]["items"] if r["session_id"] == "s1")
    slots = sorted(sp.get("slot_code", sp["code"]) for sp in s1["speakers"])
    assert "m2" not in slots and "m3" in slots, s1["speakers"]
