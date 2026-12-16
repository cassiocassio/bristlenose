"""What language the pipeline's *generated* text comes back in.

Section names, theme titles and their subtitles are written by the model, and
until 22 Sep 2026 nothing steered the language they came back in. Measured
across three providers and three passes (`experiments/generated-language/`),
the answer was "undefined, leaning English": Claude produced English over
Spanish quotes on every pass of every corpus, while ChatGPT and Gemini drifted
into Spanish on one corpus and not others. A Spanish researcher got English
theme titles sitting over Spanish quotes, inconsistently.

**V1, decided 22 Sep 2026: one language, the UI language.** A study whose
sessions are in different languages is forced into the one the researcher is
working in. A section the participant saw as *Configuració* on a Catalan site
may come back as *Ajustes*; that cost is accepted, and it was measured rather
than assumed — see `experiments/generated-language/FINDINGS.md` §3.

`docs/design-i18n.md` §"PARKED: what language should sections and themes be
generated in" holds the longer argument, including the V2 candidate (the
language of the conversation, per session). **This module is agnostic between
them.** It turns a locale into an instruction; where the locale came from is
the caller's business, and a per-session answer would use the same mechanism
with a different source.

Two properties worth keeping if this is ever rewritten:

**English is the empty string, not "write in English".** An English UI sends
no instruction at all, so the prompt is byte-identical to the one that shipped
before this existed. That makes the rollout a no-op for most users, keeps the
`prompt_sha` cohort baselines comparable for them, and means a study in any
language mixture behaves exactly as it did while the UI is English.

**Three stages use this, and quote extraction has its own sentence.**
`s09_quote_extraction` writes `ExtractedQuote.researcher_context`, the bracketed
lead-in on every quote card, in the same call that returns the verbatim quotes,
so it gets :func:`quote_context_steer` rather than :data:`_STEER`: only the
lead-ins follow the interface language. Until 8 Dec 2026 that stage was
unsteered, and a Spanish report carried English lead-ins under Spanish
sections. Measured 8 and 15 Dec 2026 before it shipped
(`docs/research/non-english-data-side-2026-12.md` §7): lead-ins in the interface
language, every quote still verbatim, a German interface on an English
interview translated nothing.

That is still not the whole set of generated text. Known gap, recorded here
because the next reader will otherwise assume it is:

- **Four serve-time generators are unsteered**: signal names and elaborations,
  AutoCode rationales, codebook definitions and chat answers. They run per
  request rather than per run, so they take the UI language *current when the
  researcher clicks*, not the one the analysis ran under, and a project
  accumulates languages over its life. That is a design question rather than a
  prompt one — `docs/design-i18n.md` §PARKED.

**Telemetry records the template, not the bytes sent.** `prompt_sha` is the
shipped file's hash while `input_chars` counts the composed prompt, so a
non-English row is internally inconsistent by about thirty tokens and cohort
baselines pool steered and unsteered runs together. Left alone deliberately:
the alternative is a new field in `llm-calls.jsonl`, which is a
re-identification key where every field is a disclosure decision.

**The instruction lives at the call site, not in the prompt file.** Prompt
bodies carry a `sha` that telemetry and cohort baselines key on, so steering by
editing `bristlenose/llm/prompts/*.md` would churn `cohort-baselines.json` for
every run in every language. `docs/design-i18n.md` names the call-site
instruction as the cheaper seam; this is it.
"""

from __future__ import annotations

from bristlenose.i18n import SUPPORTED_LOCALES, get_locale

#: Locale code → the language's name **in English**, because the prompt around
#: it is English and a model reads `Write ... in Japanese` more reliably than
#: `Write ... in 日本語`. Must cover `SUPPORTED_LOCALES` exactly:
#: `tests/test_output_language.py` fails on a locale with no name here, which is
#: the gate that stops a newly-added language silently generating English while
#: every locale check stays green.
LANGUAGE_NAMES: dict[str, str] = {
    "en": "English",
    "es": "Spanish",
    "ca": "Catalan",
    "ja": "Japanese",
    "fr": "French",
    "de": "German",
    "ko": "Korean",
    "cs": "Czech",
    "it": "Italian",
    "pl": "Polish",
    "ru": "Russian",
    "uk": "Ukrainian",
    "da": "Danish",
    "sv": "Swedish",
    "nb": "Norwegian Bokmål",
    "tr": "Turkish",
    "nl": "Dutch",
    "fi": "Finnish",
    "pt-BR": "Brazilian Portuguese",
    "pt-PT": "European Portuguese",
    "zh-Hant": "Traditional Chinese",
    # The thin override fork inherits zh-Hant's UI strings, but it is a real
    # choice a researcher can make and its generated text should read as Hong
    # Kong Chinese rather than Taiwan Chinese.
    "zh-Hant-HK": "Traditional Chinese as written in Hong Kong",
}

#: The measured sentence. **Do not reword it casually** — the 100% compliance
#: figure in FINDINGS.md is a measurement of these exact words, and a rewrite is
#: an unmeasured prompt. The last clause is the weakest part and is kept
#: deliberately: it was ignored on the mixed corpus (every on-screen term was
#: translated anyway) but honoured on the Spanish one, where `Checkout` and
#: `Shopping Bag` survived. Unreliable and free, so it stays until something
#: better replaces it — passing the terms in as data, most likely, since asking
#: the model to recognise them demonstrably does not work.
_STEER = (
    "\n\nWrite every generated label, name, title, subtitle and description in "
    "{language} ({code}). Do not translate or alter the quotes themselves. Keep "
    "product names, brand names and on-screen UI labels as the participants "
    "said them."
)


def _language_for(locale: str | None) -> tuple[str, str] | None:
    """``(language name, code)`` to ask for, or ``None`` to ask for nothing.

    ``None`` for English and for any locale with no entry in
    :data:`LANGUAGE_NAMES`: in both cases the prompt is left exactly as it
    ships, which is the honest behaviour for "we do not know what to ask for".
    """
    code = locale if locale is not None else get_locale()
    if code == "en" or code not in SUPPORTED_LOCALES:
        return None
    language = LANGUAGE_NAMES.get(code)
    if language is None:
        return None
    return language, code


def output_language_steer(locale: str | None = None) -> str:
    """The sentence to append to a generating stage's system prompt.

    Returns the empty string for English and for any locale with no entry in
    :data:`LANGUAGE_NAMES`.

    Args:
        locale: A locale code. Defaults to the process locale, which the CLI
            sets from ``--lang`` / ``BRISTLENOSE_LANG`` and the desktop sets
            from the language picker via the same environment variable.
    """
    found = _language_for(locale)
    if found is None:
        return ""
    language, code = found
    return _STEER.format(language=language, code=code)


#: Quote extraction's own sentence, not :data:`_STEER`. That stage returns the
#: verbatim quotes and a set of fixed values (``quote_type``, ``sentiment``, a
#: ``topic_label`` copied from a list) beside the one field a person reads as
#: prose, so "every generated label" would invite the model to translate the
#: values the code validates against. It names ``researcher_context`` and only
#: that, says the quotes stay as spoken, and holds every other field to the
#: instructions above it. Measured 8 and 15 Dec 2026 on the Spanish and Japanese
#: demo interviews and a German interface on an English one, the last with prompt
#: 0.6.0 (`docs/research/non-english-data-side-2026-12.md` §7, "Steering the
#: lead-ins"): **do not reword it casually**, for the same reason as `_STEER`.
_QUOTE_CONTEXT_STEER = (
    "\n\nWrite each researcher_context in {language} ({code}). Do not translate "
    "or alter the quotes themselves: a quote stays exactly as the participant "
    "said it, in the language they spoke. Every other field keeps the exact "
    "values the instructions above give."
)


def quote_context_steer(locale: str | None = None) -> str:
    """The sentence quote extraction appends to its system prompt.

    Same rules as :func:`output_language_steer`: the empty string for English
    and for an unknown locale, so an English run sends the prompt as it ships.
    """
    found = _language_for(locale)
    if found is None:
        return ""
    language, code = found
    return _QUOTE_CONTEXT_STEER.format(language=language, code=code)
