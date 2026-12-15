"""The UI language reaches the model, or generated text is in nobody's language.

Measured 22 Sep 2026 across three providers and three passes
(`experiments/generated-language/FINDINGS.md`): unsteered, a Spanish study's
section and theme names came back English 100% of the time on Claude and
inconsistently on the other two. Steered, Spanish 100% of the time on all three.
The instruction works; these tests are about it still being *there*.

Note what is deliberately not tested: whether a given provider obeys. That is a
measurement, it costs money, and it lives in the spike. A unit test that mocked
a provider into obeying would assert only that the mock was written correctly.
"""

from __future__ import annotations

import inspect
from pathlib import Path

import pytest

from bristlenose.i18n import SUPPORTED_LOCALES, get_locale, set_locale
from bristlenose.llm.output_language import LANGUAGE_NAMES, output_language_steer

STAGES = ("s08_topic_segmentation", "s10_quote_clustering", "s11_thematic_grouping")


@pytest.fixture(autouse=True)
def _restore_locale():
    """`set_locale` mutates a module global; leaking it reorders-breaks the suite."""
    before = get_locale()
    yield
    set_locale(before)


def test_english_sends_no_instruction_at_all() -> None:
    """Not "write in English" — nothing.

    This is what makes the rollout a no-op for most users: the prompt stays
    byte-identical to the one that shipped, so their `prompt_sha` cohort
    baselines stay comparable and a study in any language mixture behaves
    exactly as it did. A steer that said "write in English" would change
    behaviour for everyone to fix a problem only some people have.
    """
    assert output_language_steer("en") == ""


def test_a_non_english_locale_names_its_language_and_code() -> None:
    steer = output_language_steer("es")
    assert "Spanish (es)" in steer
    # The quotes are the participants' and are never touched — the instruction
    # has to say so, or "write everything in Spanish" reads as licence to
    # translate the evidence.
    assert "Do not translate or alter the quotes themselves." in steer


def test_every_supported_locale_can_be_named() -> None:
    """A new language with no entry here generates English in silence.

    `docs/adding-a-language.md` lists nine registration sites and this is a
    tenth. It fails loudly rather than joining them, because the failure it
    prevents is invisible: every locale gate stays green while the researcher's
    themes come back in the wrong language.
    """
    missing = sorted(set(SUPPORTED_LOCALES) - set(LANGUAGE_NAMES))
    assert not missing, f"locales with no English language name: {missing}"
    stale = sorted(set(LANGUAGE_NAMES) - set(SUPPORTED_LOCALES))
    assert not stale, f"named languages that are no longer supported: {stale}"


def test_every_supported_locale_but_english_produces_an_instruction() -> None:
    for locale in SUPPORTED_LOCALES:
        steer = output_language_steer(locale)
        if locale == "en":
            assert steer == "", "English must send nothing"
            continue
        assert LANGUAGE_NAMES[locale] in steer, f"{locale}: language not named"
        assert f"({locale})" in steer, f"{locale}: code not named"


def test_an_unknown_locale_falls_silent_rather_than_guessing() -> None:
    """The honest behaviour for "we do not know what to ask for" is to ask for
    nothing, leaving the prompt as it ships."""
    assert output_language_steer("xx") == ""
    assert output_language_steer("") == ""


def test_it_defaults_to_the_process_locale() -> None:
    """The CLI sets this from `--lang` / `BRISTLENOSE_LANG`; the desktop sets the
    same variable from its picker. Callers pass nothing and get the researcher's
    language."""
    set_locale("de")
    assert "German (de)" in output_language_steer()
    set_locale("en")
    assert output_language_steer() == ""


@pytest.mark.parametrize("stage", STAGES)
def test_the_generating_stages_append_the_steer(stage: str) -> None:
    """Read the source, not a mock.

    The three stages that write what the Quotes lens renders — section
    boundaries, section clusters, theme groups. A stage that stops appending
    this keeps working, keeps its tests green, and quietly generates in
    whatever language the model prefers, which is the exact defect this
    shipped to fix.
    """
    src = Path(f"bristlenose/stages/{stage}.py").read_text(encoding="utf-8")
    assert "system_prompt=_tmpl.system + output_language_steer()" in src, (
        f"{stage} no longer appends the output-language steer to its system "
        "prompt — generated text there is back to whatever the model picks"
    )



def test_the_discussion_stage_steers_what_it_writes() -> None:
    """Its normalised question labels are generated text the lens renders, so
    classify and consolidate carry the steer. Parsing the guide does not: it
    transcribes the researcher's own words, in whatever language they wrote."""
    src = Path("bristlenose/discussion/stage.py").read_text(encoding="utf-8")
    assert src.count("system_prompt=tmpl.system + output_language_steer()") == 2
    assert "system_prompt=tmpl.system,  # transcribes the guide: no language steer" in src


def test_the_fallback_bucket_is_not_english_in_a_spanish_run() -> None:
    """The one English string left in a fully-steered Spanish run was ours.

    `s11` folds thin themes into a catch-all, and both its label and its
    description were hardcoded English. It renders under every locale, steered
    or not, and the spike found it only because it showed up in the results as
    if a provider had disobeyed.
    """
    from bristlenose.stages import s11_thematic_grouping as s11

    src = inspect.getsource(s11.group_by_theme)
    # Match the ASSIGNMENT, not the word. The comment above that code explains
    # what the bucket is and names it, and a test that forbade the word would
    # forbid documenting it — the same shape as the illustration gate, which
    # had to match `.innerHTML=` rather than `innerHTML` for exactly this
    # reason. The logger line names it too, in single quotes.
    assert 'theme_label="Uncategorised"' not in src, (
        "the catch-all theme label is hardcoded English again"
    )
    # Assert the KEYS THIS USES, not words that appear in the file. The first
    # version asserted `uncategorisedHeading`/`uncategorisedIntro` and went on
    # passing after those keys were replaced, because the comment explaining
    # why they were wrong names them both. A test that a comment can satisfy is
    # not a test.
    assert 't_in(locale, "common.quotes.thinThemeLabel")' in src, (
        "the catch-all label is not reading its own key"
    )
    assert 't_in(locale, "common.quotes.thinThemeBody")' in src, (
        "the catch-all description is not reading its own key"
    )
    # No count here. The floor's copy interpolates one and the SPA recomputes
    # it live; this description is persisted, so a number in it is a number
    # nothing recomputes.
    assert "plural_in" not in src, (
        "a count interpolated here freezes into persisted prose that nothing "
        "recomputes — hide one quote and the sentence contradicts the cards"
    )


# --- Quote extraction: the lead-ins follow the interface, the quotes never do ---
#
# `researcher_context` is the bracketed lead-in on every quote card, written by
# the model in s09, the same call that returns the verbatim quotes. Measured
# 8 Dec 2026 (`docs/research/non-english-data-side-2026-12.md`, "Steering the
# lead-ins"): steered, the lead-ins come back in the interface language and the
# quotes stay verbatim. These tests pin that the sentence is still sent, and
# that an English run still sends nothing.


def _one_pass_system_prompt(locale: str) -> str:
    """The system prompt s09 actually sends, under `locale`, via a fake client."""
    import asyncio
    from datetime import datetime, timezone
    from unittest.mock import AsyncMock, MagicMock

    from bristlenose.llm.structured import QuoteExtractionResult
    from bristlenose.models import PiiCleanTranscript, SpeakerRole, TranscriptSegment
    from bristlenose.stages.s09_quote_extraction import _extract_one_pass

    transcript = PiiCleanTranscript(
        participant_id="p1",
        session_id="s1",
        source_file="s1.vtt",
        session_date=datetime(2026, 1, 10, tzinfo=timezone.utc),
        duration_seconds=20.0,
        segments=[
            TranscriptSegment(
                start_time=0.0, end_time=20.0,
                text="Pues la verdad, la app me pareció muy complicada al principio.",
                speaker_label="Speaker A", speaker_role=SpeakerRole.PARTICIPANT,
                speaker_code="p1", source="vtt", segment_index=0,
            )
        ],
    )
    client = MagicMock()
    client.analyze = AsyncMock(return_value=QuoteExtractionResult(quotes=[]))
    set_locale(locale)
    asyncio.run(_extract_one_pass(transcript, None, client, min_quote_words=1))
    return client.analyze.await_args.kwargs["system_prompt"]


def test_an_english_ui_sends_quote_extraction_byte_identical() -> None:
    """Byte for byte the shipped template, so English `prompt_sha` cohort
    baselines keep comparing like with like."""
    from bristlenose.llm.output_language import quote_context_steer
    from bristlenose.llm.prompts import get_prompt_template

    assert quote_context_steer("en") == ""
    assert _one_pass_system_prompt("en") == get_prompt_template("quote-extraction").system


def test_a_non_english_ui_steers_the_lead_ins_and_only_the_lead_ins() -> None:
    from bristlenose.llm.output_language import quote_context_steer
    from bristlenose.llm.prompts import get_prompt_template

    steer = quote_context_steer("es")
    assert "Write each researcher_context in Spanish (es)." in steer
    # The evidence clause. Without it "write in Spanish" is licence to
    # translate a Japanese participant's words, or tidy a Spanish one's.
    assert "Do not translate or alter the quotes themselves" in steer
    assert "exactly as the participant said it, in the language they spoke" in steer
    # quote_type and sentiment are validated against English enum values, and
    # topic_label is copied from a list: none of them may be translated.
    assert "Every other field keeps the exact values" in steer
    # And it is what the stage sends, appended to the shipped template.
    assert _one_pass_system_prompt("es") == get_prompt_template("quote-extraction").system + steer


def test_every_locale_but_english_steers_the_lead_ins() -> None:
    from bristlenose.llm.output_language import quote_context_steer

    for locale in SUPPORTED_LOCALES:
        steer = quote_context_steer(locale)
        if locale == "en":
            assert steer == ""
            continue
        assert f"{LANGUAGE_NAMES[locale]} ({locale})" in steer, locale
    assert quote_context_steer("xx") == ""
