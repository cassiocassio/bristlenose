"""Discussion lens: a generated label never stops part-way through a word.

The lens shows a short label per question (prompt ``terse``, at most 24
characters asked, 30 kept). Until 23 Dec 2026 an over-long label was cut at
character 29 wherever that fell, and a question with no label showed the first
24 characters of the moderator's words; both left rows such as "Usually have
something in min…" and "Good. Uh, but if you can".
"""

import pytest

from bristlenose.discussion.models import (
    ConsolidatedItemOut,
    SpineItemOut,
    TurnLabelOut,
    clip_words,
)
from bristlenose.discussion.structure import Consolidated, Item, Label, Section, Turn, apply_labels

# Labels the model returned, as stored before the fix (Talismanic, public test data).
SEEN = [
    "Usually have something in mind when visiting?",
    "Best way to find what you need?",
    "Positive thing about IKEA site today?",
    "Price, material, colour — what else matters?",
    "Balance: connection/aesthetic/function",
    "How far in the process are you now?",
]


@pytest.mark.parametrize("text", SEEN)
def test_cut_falls_between_words(text):
    out = clip_words(text, 30)
    assert len(out) <= 30 and out.endswith("…")
    kept = out[:-1]
    assert text.startswith(kept)
    assert text[len(kept)] in " /,—", f"{out!r} stops inside a word of {text!r}"


def test_short_label_is_unchanged_and_one_long_word_is_still_capped():
    assert clip_words("Favourite object", 24) == "Favourite object"
    assert clip_words("x" * 40, 24) == "x" * 23 + "…"
    assert len(clip_words("お気に入りの家庭用品について詳しく教えてください", 24)) == 24


@pytest.mark.parametrize("model", [SpineItemOut, TurnLabelOut, ConsolidatedItemOut])
def test_every_reply_schema_cuts_its_label_at_a_word(model):
    extra = {"text": "x"} if model is SpineItemOut else {}
    extra |= {"turn_id": "s1@00:01", "kind": "new"} if model is TurnLabelOut else {}
    extra |= {"turn_ids": ["s1@00:01"], "where": "x"} if model is ConsolidatedItemOut else {}
    out = model(terse=SEEN[0], **extra).terse
    assert out == "Usually have something in…"


def _spine():
    return [Section("s1", "Visit", items=[Item("s1.1", "Visit")])]


def test_consolidated_item_with_no_label_takes_the_sessions_label():
    tt = {"a@00:10": Turn("a@00:10", "a", 10.0, "Good. Uh, but if you can hear me, tell me about it.")}
    labels = [Label("a@00:10", "adlib", section_id="s1", terse="Favourite object")]
    secs, _ = apply_labels(_spine(), labels, [Consolidated(["a@00:10"], "", "s1")], [], tt)
    assert secs[0].items[-1].terse == "Favourite object"


def test_question_with_no_label_anywhere_is_cut_at_a_word():
    tt = {"a@00:10": Turn("a@00:10", "a", 10.0, "Good. Uh, but if you can hear me, tell me about it.")}
    secs, _ = apply_labels(_spine(), [Label("a@00:10", "adlib", section_id="s1")], [], [], tt)
    assert secs[0].items[-1].terse == "Good. Uh, but if you…"
