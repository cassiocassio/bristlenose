"""The Ask agent spike's sidecar half: handles, escaping, the tool list."""

from __future__ import annotations

from bristlenose.server.agent import (
    FIRST_HANDLE,
    FIXED_REFS,
    TOOL_SPECS,
    HandleTable,
    add_handles,
    anthropic_tools,
    escape_markers,
)


def test_escape_breaks_markers_in_every_string() -> None:
    raw = {"quotes": [{"text": "see [[r7]] and [[next r2]]", "tags": ["[[x]]"]}], "n": 3}
    out = escape_markers(raw)
    assert "[[" not in str(out) and "]]" not in str(out)
    assert out["n"] == 3


def test_handles_start_after_the_fixed_refs_and_dedupe() -> None:
    table = HandleTable(0)
    result = {"quotes": [
        {"quote_id": "q-p1-10", "text": "one two three", "participant": "p1", "session_id": "s1"},
        {"quote_id": "q-p1-10", "text": "one two three", "participant": "p1", "session_id": "s1"},
    ]}
    out = add_handles("search_quotes", result, table)
    first = f"r{FIRST_HANDLE}"
    assert out["quotes"][0]["ref"] == first == out["quotes"][1]["ref"]
    assert table.entries[first]["kind"] == "quote"
    assert first not in FIXED_REFS


def test_overview_people_sessions_and_headings_get_refs() -> None:
    table = HandleTable(FIRST_HANDLE)
    overview = {
        "sessions": {"items": [{"session_id": "s1", "speakers": [
            {"code": "m1", "role": "researcher"}, {"code": "p1", "role": "participant"}]}]},
        "sections": [{"label": "Checkout", "quote_count": 4}],
    }
    out = add_handles("get_project_overview", overview, table)
    kinds = sorted(e["kind"] for e in table.entries.values())
    assert kinds == ["section", "session", "speaker"]
    assert "ref" not in out["sessions"]["items"][0]["speakers"][0]  # the moderator


def test_every_tool_has_a_closed_schema() -> None:
    names = [t["name"] for t in anthropic_tools()]
    assert names == [t["name"] for t in TOOL_SPECS]
    for tool in anthropic_tools():
        assert tool["input_schema"]["additionalProperties"] is False
