# Analysis on Spanish and Japanese interviews — 5 Dec 2026

**Status:** part 1 (no LLM spend) done; part 2 (ChatGPT runs) awaiting the
owner's go-ahead. Harness and corpora: `experiments/non-english-data-side/`.

**Outcome so far:** PII redaction is the gap that bites, and it bites in two
directions. On Japanese it misses six of seven planted names. On Spanish it
catches the names but replaces about a fifth of ordinary speech with `[NAME]`,
so the research data is destroyed instead of protected. Two smaller gaps on
the backlog are already fixed (native-script speaker names, the CJK
quote-length filter); two places still count Japanese words by spaces and
report wrong numbers.

## Why we looked

The interface ships in 21 locales, but several analysis steps were suspected
English-only (backlog item "Test the data-side pipeline across shipped
non-English locales"). The alpha cohort is English-only, so this was deferred;
monthly OpenAI credit now pays for measuring instead of guessing.

## Corpora

- The es-MX and ja-JP demo projects, `demo-escuela-gastronomica` and
  `demo-sapporo-guide` (2 sessions each): fictional demo interviews in WebVTT
  with named voices. Used only as copies.
- `experiments/non-english-data-side/corpora/pii-{es,ja,en}`: one fictional
  interview each with planted personal details, modelled on
  `tests/fixtures/pii_horror_transcript.txt`. `pii-en` is the Spanish
  interview translated with the same invented names and numbers, so a
  difference between `en` and `es` is the language, not the items. Expected
  items in `pii-<lang>-expected.json`, split into the entity types
  Bristlenose redacts (`_DEFAULT_ENTITIES`: names, phones, emails, cards and
  a few US/UK identifiers) and items it never targets in any language
  (addresses, national IDs, organisations, places).

## 1. PII redaction (local, no LLM)

`pii_score.py` runs the shipped stage-7 code (`_init_presidio` plus
`_redact_text`, the calls `remove_pii` makes per segment; spaCy
`en_core_web_lg`, Presidio `language="en"`) and scores each planted item by
the share of its characters inside a redacted span. It also counts the
ordinary, unplanted characters redacted.

| corpus | targeted items caught | ordinary text redacted |
|---|---|---|
| pii-en (control) | 11 / 13 | 0% (5 of 1,085 characters) |
| pii-es | 12 / 13 | **18%** (194 of 1,090) |
| pii-ja | 6 / 12 (names: **1 / 7**) | **13%** (73 of 570) |
| escuela demo p01, p02 (no planted items) | n/a | **21%, 23%** |
| sapporo demo p01, p02 | n/a | **10%, 12%** |

- **Spanish: the names are caught, and so is everything else.** The English
  model tags capitalised and ordinary Spanish phrases as people:
  *"Gracias por venir"*, *"tu nombre completo y a"*, *"Pues la uso sobre"*,
  *"muy amable"*, *"pero la verdad fue muy complicado"*. Each becomes
  `[NAME]`. A researcher who turns on redaction for a Spanish study loses
  about a fifth of what participants said, scattered through every answer.
- **Japanese: the names leak.** 佐藤美咲, 鈴木健太, 佐藤和子, 高橋翔太,
  佐藤大輔 and 中村恵美 survive. The one "catch", 山本, is inside a whole
  sentence tagged as a person. On the demo interviews the spans tagged as
  people are entire sentences, and they are the participants' closing
  requests, the most quotable lines in each session (p01: the filter and
  winter-hours wish list; p02: the request to design for business
  travellers).
- **Pattern-matched items are language-independent and work**: every email,
  card and Japanese phone number was caught. The Mexican mobile written
  internationally (`+52 1 33 1755 2604`) was missed in English and Spanish
  alike, so that miss is Presidio's phone patterns, not the language.
- **Out of scope in every language:** addresses, national IDs (CURP, IMSS,
  My Number), organisations and places are not in `_DEFAULT_ENTITIES`, so
  they survive in English too. The Japanese My Number was removed only
  because it is shaped like a card or phone number.

PII redaction is off by default and not offered in the Mac app, so this is
latent, but it is a privacy control that fails silently in one language and
destroys data in another.

## 2. Speaker names in subtitles (local)

Fixed already (`291329344`, "let a name be any script"). `<v 司会>`,
`<v 田中 由紀>`, `김영희:` and SRT `司会：` (full-width colon) all parse to the
right speaker.

## 3. Rule-based speaker roles (local)

`identify_speaker_roles_heuristic` and the facts it hands the speaker-ID
prompt (`speaker_facts`) were run on the demo sessions with the voice names
replaced by `Speaker A/B`, as diarisation would give them.

- **Spanish works**: the moderator has 7 real questions (`¿…?`) and 12–13%
  of the words; roles come out right.
- **Japanese gets no signal.** Words are counted with `text.split()`, so each
  unspaced turn is one "word": the facts read *"11 turns, 11 words (50% of
  words), 0 questions"* for both speakers. Questions end in `か。`, never
  `?`, so none are counted. The roles came out right on these two sessions
  without any real signal, and the speaker-ID model is handed facts that say
  the two speakers are indistinguishable.

The helper that fixes the word half exists: `reading_length` in
`s06_merge_transcript.py` counts a no-space character as 0.4 of a word, and
quote extraction already uses it (N167: a June gpt-4o run on the Japanese
demo extracted **zero** quotes because every quote was "one word" long;
fixed since).

## 4. Coverage figures (code read)

Both coverage calculations count words with `len(text.split())`:
`bristlenose/coverage.py:45` (static report) and
`bristlenose/server/routes/dashboard.py:328` (the SPA dashboard). For
Japanese, "% of the transcript in the report / moderator / omitted" is a
share of turns, not of words. To be confirmed with the Japanese runs in part 2.

## 5. Generated language, Spanish interviews, English interface (free)

The ChatGPT re-measure's run `t56-es` (gpt-5.6-terra as shipped, escuela,
no `--lang`, 5 Dec 2026, $0.14 estimated) measured with `measure.py`:

- All 18 quotes verbatim (`exact` on both `text` and `verbatim_excerpt`).
- Both moderators coded `m1`, participants `p1`.
- Every model-written label is English: section labels, quote topic labels,
  the five researcher lead-ins (*"When asked how she has felt about the cost
  of school"*), seven theme titles and descriptions. Expected: with an
  English interface no steer is sent (`output_language.py`).

## Part 2: proposed ChatGPT runs (not run yet)

gpt-5.6-terra as shipped, `bristlenose run` on copies of the VTT folders
(exercises subtitle parsing, speaker ID and, with `--redact-pii`, stage 7),
interface language set with `--lang`.

| run | corpus | `--lang` | redact | passes | estimated |
|---|---|---|---|---|---|
| A | escuela | es | no | 2 | $0.30 |
| B | sapporo | ja | no | 2 | $0.40 |
| C | sapporo | en | no | 1 | $0.20 |
| D | escuela | es | yes | 1 | $0.15 |
| E | sapporo | ja | yes | 1 | $0.20 |
| F | pii-es, pii-ja, pii-en | es, ja, en | yes | 1 each | $0.25 |

About $1.50 estimated in all, stop at $3. Per-run figure from `t56-es`
($0.14 estimated for the two Spanish sessions); Japanese assumed about 40%
more tokens.

What each answers. A, B: verbatim quotes and labels under the steer, and
whether the unsteered researcher lead-ins stay English beside Spanish or
Japanese labels. C: the English-interface case for Japanese. D, E: what the
quotes, themes and report look like when a fifth of the text is `[NAME]`.
F: whether names the redaction missed reach quotes and labels.
