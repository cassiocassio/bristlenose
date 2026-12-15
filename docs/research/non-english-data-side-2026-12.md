# Analysis on Spanish and Japanese interviews — 5 Dec 2026

**Status:** done. Local checks, then 10 ChatGPT runs ($1.44 estimated).
Harness and corpora: `experiments/non-english-data-side/`.

**Outcome:** without redaction the analysis is sound in Spanish and
Japanese at the shipped ChatGPT default: 103 of 103 quotes verbatim, roles
right, labels and themes in the interface language. The researcher lead-ins
on quote cards stay English. PII redaction is the gap that bites, in two
directions. On Japanese it misses six of seven planted names, four of which
reach the report's quotes, and it removes the participants' closing requests.
On Spanish it catches the names but replaces about a fifth of ordinary speech
with `[NAME]`, which the model then quotes as `[inaudible]`. Two backlog
gaps were already fixed (native-script speaker names, the CJK quote-length
filter); the word counts behind speaker roles and coverage were fixed here.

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
share of turns, not of words, and every Japanese turn is under the
fragment threshold. Fixed 5 Dec 2026 (see "What changed").

## 5. Generated language, Spanish interviews, English interface (free)

The ChatGPT re-measure's run `t56-es` (gpt-5.6-terra as shipped, escuela,
no `--lang`, 5 Dec 2026, $0.14 estimated) measured with `measure.py`:

- All 18 quotes verbatim (`exact` on both `text` and `verbatim_excerpt`).
- Both moderators coded `m1`, participants `p1`.
- Every model-written label is English: section labels, quote topic labels,
  the five researcher lead-ins (*"When asked how she has felt about the cost
  of school"*), seven theme titles and descriptions. Expected: with an
  English interface no steer is sent (`output_language.py`).

## 6. ChatGPT runs: Spanish and Japanese at the shipped default (paid)

gpt-5.6-terra as shipped, `bristlenose run` on copies of the VTT folders
(subtitle parsing, speaker ID and, with `--redact-pii`, stage 7), interface
language set with `BRISTLENOSE_LANG`. 10 runs, **$1.44 estimated** in all
(per run $0.06–$0.20 estimated), 5 Dec 2026. Each run's `measure.json` sits
beside its output folder.

| run | corpus | interface | redact | quotes | verbatim | labels | lead-ins |
|---|---|---|---|---|---|---|---|
| A1, A2 | escuela | es | no | 18, 18 | all exact | Spanish | English (5 of 5) |
| B1, B2 | sapporo | ja | no | 21, 21 | all exact | Japanese | 1 Japanese, 1 English |
| C | sapporo | en | no | 22 | all exact | English | English |
| D | escuela | es | yes | 18 | 16 exact | Spanish | English (4) |
| E | sapporo | ja | yes | 19 | all exact | Japanese | none |
| F | pii-es / pii-ja / pii-en | es / ja / en | yes | 6 / 5 / 6 | 5 / 5 / 5 exact | in language | none |

"Labels" covers every model-written section label, quote topic, screen
cluster, theme title and description; "lead-ins" are the researcher-context
brackets on quote cards. Roles came out right in all 18 sessions.

- **Without redaction the analysis is sound in both languages.** Every quote
  is verbatim (the Unicode-aware check: 103 of 103), and the interface-language
  steer works: Spanish and Japanese labels, themes and descriptions, including
  "未分類" for Uncategorised. With an English interface on Japanese interviews,
  labels are English and quotes stay Japanese and verbatim.
- **The lead-ins do not follow the steer.** Quote extraction is not steered
  (a gap already recorded in `bristlenose/llm/output_language.py`), and the
  runs show what it costs: Spanish cards carry English brackets ("When asked
  what he would tell himself two years earlier") under Spanish headings, every
  time; Japanese was split one and one.
- **Spanish with redaction: the model turns `[NAME]` into `[inaudible]`.**
  The quote prompt says to mark unclear speech as `[inaudible]`, and a
  sentence cut up by stray `[NAME]` placeholders reads as unclear speech:
  12 of the 18 quotes in run D carry `[inaudible]`, against none in the
  transcript, and the report shows *"Dieciocho mil [inaudible], sin contar
  uniformes…"*. A redaction now reads as a recording fault. In English,
  where `[NAME]` replaces real names, placeholders were kept as written
  (10 in pii-en, no `[inaudible]`). The cause is stage 7, not the prompt.
- **Japanese with redaction: the closing requests are gone.** Both
  participants' final asks (the local-shops filter and winter hours; design
  for business travellers) were one span tagged as a person and reach the
  model as `[NAME]。`, so run E has no quote for either; runs B1 and B2 quote
  both.
- **Japanese with redaction: missed names reach the report.** In pii-ja four
  of the planted family names (佐藤和子, 高橋翔太, 佐藤大輔, 中村恵美) are
  printed in the report's quotes with redaction on; the participant's own name
  and an introducer's were not quoted. A Japanese address also survives, as it
  does in every language (out of scope).

## 7. Steering the lead-ins (paid, 8 and 15 Dec 2026)

The output-language sentence for quote extraction (`quote_context_steer` in
`bristlenose/llm/output_language.py`) asks for each `researcher_context` in the
interface language, says the quotes stay as spoken, and holds every other
field to the prompt. It is sent only when the interface is not English. Run
records are in the gitignored `trial-runs/s09-steer-2026-12-08/` and
`trial-runs/s09-steer-2026-12-15/` (scripts `ab2.py`, `summary.py`).

**8 Dec, prompt 0.3.0, six full runs, $1.25 estimated.** Lead-ins in the
interface language 54 of 54 (Claude and ChatGPT, Spanish and Japanese); quotes
verbatim 104 of 104. Claude on Spanish returned 3 of 6 quote-extraction replies
in the wrong shape (`quotes (list_type)`), and one run lost a session's quotes,
with no unsteered Claude run on that corpus to compare. On ChatGPT the sentence
changed nothing: its current default already writes Spanish lead-ins unasked.

**15 Dec, prompt 0.6.0, `claude-sonnet-4-6` (the shipped Claude default),
quote extraction only, 18 calls, $1.39 estimated.**

| Arm | Calls | Malformed | Quotes | Excerpt verbatim | Lead-ins |
|---|---|---|---|---|---|
| escuela s1, Spanish interface, with the sentence | 6 | 0 | 54 | 54 of 54 | 27, all Spanish |
| escuela s1, Spanish interface, without | 6 | 0 | 54 | 54 of 54 | 16, all English |
| Talismanic s1, German interface, with | 3 | 0 | 53 | 53 of 53 | 1, German |
| Talismanic s1, English interface (no sentence) | 3 | 0 | 48 | 48 of 48 | 1, English |

- **The malformed replies were not the sentence.** None in 12 Spanish calls,
  with or without it.
- **It does its job.** Spanish lead-ins with it, English without; quote text,
  topic labels, quote types and sentiments match between the two arms.
- **A mismatch translates nothing.** With a German interface on an English
  interview every quote stayed English and every excerpt matched the
  transcript; topic labels all came from the map.
- **Lead-ins are rare on Talismanic s1 at prompt 0.6.0, with or without the
  sentence:** one card in about sixteen, the same question in both arms
  ("Auf die Frage, ob der Begriff „Shopping Bag" …" / "When asked if
  'shopping bag' is a normal term …"). On 11 Dec the same session had lead-ins
  on 8 of 14 cards, but with `claude-sonnet-5-5` and prompt 0.3.0, so this is a
  question for the quote prompt, not for the sentence.
- Cleaned-up quote text scores "joined" on about a third of the Talismanic
  quotes in both arms: the prompt's own trimming with "…", not a change of words.

## What changed (5 Dec 2026)

Word counting is now script-aware in three places, using `reading_length`
(a no-space character counts 0.4 of a word, as quote extraction already does):

- **Speaker-ID facts and the rule-based roles** (`s05b_identify_speakers.py`),
  which also count `？` and a sentence-final か (`どう感じましたか。`) as a
  question; `そうですか。` ("I see") is not. On the sapporo demo the facts now
  read moderator *"11 turns, 94 words (23%), 9 questions"*, participant
  *"306 words (77%), 0 questions"*, instead of identical lines.
- **Coverage** in the static report (`coverage.py`) and on the dashboard
  (`server/routes/dashboard.py`), and the dashboard's words-spoken total.
  A Japanese answer is no longer one "word", so the moderator share is a share
  of speech and long answers are not listed as fragments.

## Proposed, not done

- **PII redaction by language.** Stage 7 runs an English model on every
  transcript. Japanese leaks names into the report and loses the closing
  requests; Spanish loses a fifth of the speech and then reads as inaudible.
  A fix needs a language per transcript (VTT input carries none) and a
  matching model or recognizer set, which is design work. The cheap
  alternative is to refuse or warn when `--redact-pii` meets a transcript
  that is not English. **Deferred by the owner, 5 Dec 2026:** it needs its
  own session with its own testing, it is not for the Mac app (which does not
  offer redaction), and it is not a priority now.
- ~~**Steer the lead-ins.**~~ Measured 8 and 15 Dec 2026; see §7.
