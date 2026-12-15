"""Where a quote's first word is spoken (``bristlenose/server/quote_place.py``).

The promise under test: a placed time is the time of the quote's first word,
said by the quote's own speaker; and when that cannot be known for certain the
answer is a refusal, never a guess. All words here are invented.
"""

from __future__ import annotations

import ast
import json
from pathlib import Path

import pytest

from bristlenose.server import quote_place as qp


def _para(speaker: str, start: float, text: str, gap: float = 0.5) -> tuple[str, str]:
    """A paragraph row as the database holds it: one timed word every ``gap`` s."""
    words = [
        {"t": w, "s": round(start + i * gap, 2), "e": round(start + i * gap + 0.3, 2)}
        for i, w in enumerate(text.split())
    ]
    return speaker, json.dumps(words)


def _place(text: str, stored: float, rows: list[tuple[str, str | None]], who: str = "p1"):
    return qp.place(text, stored, qp.words_by_speaker(rows).get(who))


# The moderator asks, the participant warms up, then says the thing.
SESSION = [
    _para("m1", 100.0, "What are the moments that have caused you trouble?"),
    _para("p1", 105.0, "Okay. Well, look, most of all, I'm just completely baffled by the settings."),
]
FIRST_WORD_AT = 105.0 + 6 * 0.5  # "I'm" is the participant's seventh word


def test_a_quote_that_starts_its_paragraph_is_placed_on_its_first_word() -> None:
    got = _place("Okay. Well, look, most of all", 105.0, SESSION)
    assert got == qp.Placement(105.0, qp.PLACED)


def test_a_quote_after_a_lead_in_is_placed_on_its_own_first_word_not_the_paragraphs() -> None:
    got = _place("I'm just completely baffled by the settings.", 105.0, SESSION)
    assert got == qp.Placement(FIRST_WORD_AT, qp.PLACED)


@pytest.mark.parametrize(
    "text",
    [
        "“I’m just completely baffled by the settings.”",  # curly marks
        "'I'm just completely baffled'",  # straight marks at the edges
        "I'M JUST COMPLETELY baffled",  # case
        "… I'm just completely baffled",  # opens on a cut
        "I'm just completely baffled ... and later something never said",  # cut later
        "I'm just completely [laughs] something never said",  # insertion later
    ],
)
def test_marks_case_and_cuts_do_not_change_the_place(text: str) -> None:
    assert _place(text, 105.0, SESSION) == qp.Placement(FIRST_WORD_AT, qp.PLACED)


def test_the_time_is_the_same_wherever_in_the_window_the_stored_start_sits() -> None:
    w = qp.WINDOW_SECONDS
    for stored in (FIRST_WORD_AT - w, FIRST_WORD_AT - 29.0, FIRST_WORD_AT, FIRST_WORD_AT + w):
        assert _place("I'm just completely baffled", stored, SESSION).speech_start == FIRST_WORD_AT


def test_outside_the_window_is_a_refusal() -> None:
    for stored in (
        FIRST_WORD_AT + qp.WINDOW_SECONDS + 1,
        FIRST_WORD_AT - qp.WINDOW_SECONDS - 1,
    ):
        got = _place("I'm just completely baffled", stored, SESSION)
        assert got == qp.Placement(None, qp.NOT_FOUND)


def test_a_repeated_opening_is_settled_by_the_words_that_follow() -> None:
    rows = [
        _para("p1", 10.0, "I think that the menu is fine."),
        _para("p1", 20.0, "I think that the search is broken."),
    ]
    got = _place("I think that the search is broken.", 10.0, rows)
    assert got == qp.Placement(20.0, qp.PLACED)


def test_the_same_words_twice_is_a_refusal_not_the_first_or_the_nearest() -> None:
    rows = [
        _para("p1", 10.0, "I don't know really."),
        _para("p1", 20.0, "I don't know really."),
    ]
    assert _place("I don't know really.", 19.0, rows) == qp.Placement(None, qp.AMBIGUOUS)


def test_a_late_stored_start_is_not_moved_to_a_later_repeat() -> None:
    """The stored start is late: the real first word is before it, a repeat after.
    A search that only looked forward would take the repeat and open later still."""
    rows = [
        _para("p1", 10.0, "it was really hard to find anything"),
        _para("p1", 30.0, "it was really hard to find anything"),
    ]
    assert _place("it was really hard to find", 18.0, rows) == qp.Placement(None, qp.AMBIGUOUS)


def test_two_places_that_both_part_from_the_wording_are_a_refusal() -> None:
    rows = [
        _para("p1", 10.0, "I think that maybe yes"),
        _para("p1", 20.0, "I think that perhaps no"),
    ]
    assert _place("I think that the kitchen", 10.0, rows) == qp.Placement(None, qp.AMBIGUOUS)


def test_words_after_a_cut_do_not_settle_a_repeated_opening() -> None:
    """After " ... " the quote's words come from somewhere else in the answer, so
    they say nothing about which of two places the opening belongs to."""
    rows = [
        _para("p1", 10.0, "it was hard to say"),
        _para("p1", 20.0, "it was hard for me"),
    ]
    assert _place("it was hard ... to say", 10.0, rows) == qp.Placement(None, qp.AMBIGUOUS)


def test_an_unmarked_cut_is_still_a_cut() -> None:
    rows = [
        _para("p1", 10.0, "it was hard to say"),
        _para("p1", 20.0, "it was hard for me"),
    ]
    for cut in (". . .", "\u2014", "--", "..", "(...)"):
        got = _place(f"it was hard {cut} to say", 10.0, rows)
        assert got == qp.Placement(None, qp.AMBIGUOUS), cut


def test_a_quote_may_open_on_marks_and_a_cut() -> None:
    for text in ("\u201c\u2026 I'm just completely baffled", ".... I'm just completely baffled"):
        assert _place(text, 105.0, SESSION) == qp.Placement(FIRST_WORD_AT, qp.PLACED), text


def test_a_cleaned_opening_is_not_matched_to_a_later_repeat() -> None:
    """The extraction dropped a filler from the opening, so the real place no
    longer fits and a later, similar sentence is the one place that does."""
    rows = [
        _para("p1", 10.0, "So it it was really confusing to use"),
        _para("p1", 30.0, "so it was fine in the end"),
    ]
    got = _place("So it was really confusing to use", 10.0, rows)
    assert got == qp.Placement(None, qp.AMBIGUOUS)


def test_a_place_after_the_quotes_own_last_words_is_refused() -> None:
    """The later sentence fits for six words, more than any fixed number of
    confirming words would catch; but the quote's ending was said before it."""
    rows = [
        _para("p1", 10.0, "I, um, think the menu is fine."),
        _para("p1", 25.0, "I think the menu is broken though."),
    ]
    got = _place("I think the menu is fine.", 10.0, rows)
    assert got == qp.Placement(None, qp.AMBIGUOUS)


def test_the_words_after_the_unique_point_must_fit_too() -> None:
    """As above, but the quote's ending was reworded too, so only the words
    straight after the opening can show the later place is the wrong one."""
    rows = [
        _para("p1", 10.0, "So it it was really confusing honestly"),
        _para("p1", 30.0, "so it was fine in the end"),
    ]
    got = _place("So it was really confusing to me", 10.0, rows)
    assert got == qp.Placement(None, qp.AMBIGUOUS)


def test_a_word_that_trails_off_ends_the_opening_run() -> None:
    """After "So..." the extraction has often dropped words without a mark."""
    rows = [_para("p1", 10.0, "So, I mean, this is the site. So this is interesting.")]
    assert _place("So... this is interesting to me", 10.0, rows) == qp.Placement(None, qp.TOO_SHORT)


def test_an_ending_also_said_earlier_does_not_refuse_a_right_place() -> None:
    rows = [
        _para("p1", 5.0, "it is fine to say"),
        _para("p1", 20.0, "I think the menu is fine to say"),
    ]
    assert _place("I think the menu is fine to say", 20.0, rows) == qp.Placement(20.0, qp.PLACED)


def test_another_speakers_identical_words_are_never_the_place() -> None:
    rows = [
        _para("m1", 10.0, "so you found it easy"),
        _para("p1", 20.0, "so you found it easy she said"),
    ]
    assert _place("so you found it easy", 10.0, rows) == qp.Placement(20.0, qp.PLACED)
    only_moderator = [_para("m1", 10.0, "so you found it easy")]
    assert _place("so you found it easy", 10.0, only_moderator) == qp.Placement(
        None, qp.NO_WORD_TIMES
    )


def test_wording_the_speaker_never_said_is_a_refusal() -> None:
    got = _place("The dashboard confused me entirely", 105.0, SESSION)
    assert got == qp.Placement(None, qp.NOT_FOUND)


@pytest.mark.parametrize("text", ["", "   ", "Yes.", "I think", "... [laughs] …", "- - -"])
def test_fewer_than_three_opening_words_is_a_refusal(text: str) -> None:
    assert _place(text, 105.0, SESSION) == qp.Placement(None, qp.TOO_SHORT)


@pytest.mark.parametrize(
    "rows",
    [
        [],
        [("p1", None)],  # a redacted study: the words were removed from the database
        [("p1", "")],
        [("p1", "not json")],
        [("p1", json.dumps({"t": "a"}))],
        [("p1", json.dumps([{"t": "word"}, {"t": "word", "s": "soon"}, "word", None]))],
        [("p1", json.dumps([{"t": "word", "s": True}]))],
    ],
)
def test_no_readable_word_times_is_a_refusal_and_never_an_error(
    rows: list[tuple[str, str | None]],
) -> None:
    assert _place("I'm just completely baffled", 105.0, rows) == qp.Placement(
        None, qp.NO_WORD_TIMES
    )


def test_words_out_of_order_across_paragraphs_are_read_in_time_order() -> None:
    rows = [
        _para("p1", 20.0, "completely baffled by it"),
        _para("p1", 19.0, "I'm just"),
    ]
    got = _place("I'm just completely baffled by it", 20.0, rows)
    assert got == qp.Placement(19.0, qp.PLACED)


def test_every_stretch_of_a_speakers_words_is_placed_where_it_starts() -> None:
    words = qp.words_by_speaker(SESSION)["p1"]
    for start in range(len(words.tokens) - qp.MIN_RUN + 1):
        text = " ".join(words.tokens[start:])
        assert qp.place(text, 105.0, words) == qp.Placement(words.starts[start], qp.PLACED)


def test_a_time_that_is_not_a_number_is_a_refusal() -> None:
    words = qp.words_by_speaker(SESSION)["p1"]
    for stored in (float("nan"), float("inf")):
        assert qp.place("I'm just completely baffled", stored, words).speech_start is None


def test_the_module_imports_nothing_that_reads_a_study() -> None:
    """Its only source is the rows it is handed. A redacted study's intermediate
    files still hold the words redaction removed, so this module opens nothing:
    it may import these names and no others."""
    tree = ast.parse(Path(qp.__file__).read_text(encoding="utf-8"))
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            imported.add(node.module)
    assert imported == {
        "__future__", "bisect", "json", "math", "re",
        "collections.abc", "dataclasses", "bristlenose.board_layout",
    }
    calls = {n.func.id for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
    assert "open" not in calls
