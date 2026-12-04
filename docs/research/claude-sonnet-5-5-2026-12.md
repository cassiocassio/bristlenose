# Claude Sonnet 5.5 against Sonnet 4.6 — 4 Dec 2026

**Outcome:** the Claude default stays `claude-sonnet-4-6` for now. Sonnet 5.5
runs every stage since `61f52178b` and costs a third to three quarters less,
three to thirty times faster, but with today's quote-extraction prompt its
quotes are not fit to be the default: it rewrites them beyond the editorial
policy, its `verbatim_excerpt` covers only a sentence of each quote, and on a
long interview it returns a fifth as many quotes. These are prompt behaviours,
so the next step is a quote-extraction prompt calibrated on Sonnet 5.5, then
this same comparison again.

## Why we looked

The policy (owner, 2 Dec 2026; `docs/design-llm-live-checking.md`) is that the
Claude default is the latest Sonnet, moved in a patch release in the weeks
after a new one ships. Until 2 Dec Sonnet 5.5 could not run at all: it refuses
the forced tool call Bristlenose was built on with a 400. `61f52178b` gives it
tool choice auto and a strict tool, and it passed the six-stage live check.
This measures whether its output is good enough to move the default, and at
which effort level (Sonnet 5.5 thinks at "high" unless told otherwise, and
Gemini's high cost twice its medium).

## Method

- **Studies:** `talismanic-fresh`, three moderated sessions (3k to 5.5k words)
  of real UX research with screen sharing on the IKEA website, cleared for
  public use; and FOSSDA s3 alone (14.4k words), the longest FOSSDA interview
  and the one where Gemini 4 Hydrogen at high thinking cut two replies off at
  the output cap. Transcripts copied per run; no transcription.
- **Runs:** `bristlenose analyze transcripts-raw --llm claude` from `main` on
  4 Dec, `BRISTLENOSE_LLM_MODEL` per run. Other sessions committed while the
  runs went (`504234983` to `67cd84f64`, all after `61f52178b`); the only
  change in `bristlenose/llm`, `bristlenose/stages` or `pipeline.py` among them
  was to the report renderer's project name, and none of those paths had
  uncommitted edits.
  Sonnet 4.6 as shipped (forced tool, temperature 0.1). Sonnet 5.5 as shipped
  (auto + strict tool), with `output_config.effort` set to medium or high by
  `experiments/claude-default/run.py`; no product setting was added for it.
- **Measures:** `experiments/claude-default/measure.py`. Cost from each call's
  tokens × `PRICING`; wall-clock from `/usr/bin/time`; quotes checked against
  the transcript with `experiments/ollama-quality/compare.py`'s rule, twice:
  on `verbatim_excerpt` (as the Gemini record did) and on the quote text a
  researcher reads (cuts allowed only where marked with "…", inserted words
  only in [brackets]). The script reproduces the Gemini record's medium-run
  figures exactly.
- **Spend:** $3.28 for the six runs, plus at most about $0.55 for a Sonnet 4.6
  extraction call that hit the 570 s deadline and was cancelled (billed, but
  no tokens recorded), plus under $1 of six-stage live checks.

## Results

| | Sonnet 4.6 | Sonnet 5.5, medium | Sonnet 5.5, high |
|---|---|---|---|
| **Talismanic (3 sessions)** | | | |
| Cost | $0.91 | $0.48 | $0.62 |
| Wall-clock | 4 min 45 s | 1 min 12 s | 1 min 50 s |
| Quotes | 78 | 42 | 65 |
| Quote text word for word, or cut only at "…" | 61 (78%) | 7 (17%) | 28 (43%) |
| Median quote length (text) | 76 words | 61 | 61 |
| Excerpt covers the quote (median) | 100% | 18% | 31% |
| Themes | 6 | 3 | 7 (one "Uncategorised") |
| Screen clusters | 11 | 8 | 11 |
| **FOSSDA s3 (one long interview)** | | | |
| Cost | $0.81 (+ cancelled call) | $0.19 | $0.27 |
| Wall-clock | 21 min 55 s | 42 s | 1 min 18 s |
| Quotes | 78 | 17 | 39 |
| Quote text word for word, or cut only at "…" | 61 (78%) | 0 | 5 (13%) |
| Excerpt covers the quote (median) | 98% | 10% | 19% |
| Replies cut off at the output cap | 0 | 0 | 0 |
| Refusals, failures, replies without the tool | 0 | 0 | 0 |

For FOSSDA s3, Gemini 4 Hydrogen at medium returned 44 quotes, every excerpt
word for word.

- **Sonnet 5.5 rewrites quotes.** It keeps the meaning but drops clauses with
  no "…", rewords ("I'm not gonna be able to buy anything here" became "this
  is not [where] I'm going to be able to buy anything"), and joins speech from
  two turns into one quote. The quote prompt says "Never paraphrase or
  summarise"; Sonnet 4.6 follows it far more closely. For quotes that are
  evidence, this is the finding that matters most.
- **Its `verbatim_excerpt` is a pointer, not the passage.** Every excerpt it
  wrote is word for word, but usually only the quote's first sentence. The
  excerpt is what the transcript view highlights (`_highlight_quoted_text`)
  and what duplicate quotes are keyed on, so a 60-word quote would highlight
  one sentence. Measured on excerpts alone, as the Gemini record measured,
  Sonnet 5.5 scores 100% word for word, which is why the text is now checked
  too.
- **It extracts much less from a long interview.** 17 or 39 quotes from FOSSDA
  s3 against 78 from Sonnet 4.6 and 44 from Gemini Hydrogen medium.
- **High is better than medium on every quality measure** and still cheaper
  than Sonnet 4.6. If Sonnet 5.5 becomes the default, high (its own default)
  is the starting point, not medium.
- **Sonnet 4.6 is slow on long interviews.** Its one extraction call on FOSSDA
  s3 hit the 570 s pass deadline, was cancelled and re-run as two halves (5½
  and 6 minutes): 22 minutes for one interview. It also wrote one quote's
  timecodes in the minutes-as-hours shape, which the timecode guard repaired.
  Sonnet 5.5 at high took 78 seconds for the whole study.

## Recommendation

Keep `claude-sonnet-4-6` as the default today. Calibrate the quote-extraction
prompt (`bristlenose/llm/prompts/quote-extraction.md`, 0.3.0) on Sonnet 5.5:
the excerpt is the whole passage the quote comes from; every cut is marked;
no rewording outside [brackets]; one turn per quote; and how much of a long
interview to cover. Then re-run this comparison (about $3) on Sonnet 4.6,
Sonnet 5.5 at high, and Gemini Hydrogen medium, since the prompt is shared by
every provider and a change made for one model has to be checked on the
others (`bristlenose/llm/gotchas.md`, "A length rule in a prompt is calibrated
per model"). Move the default only when Sonnet 5.5's quotes match Sonnet 4.6's
on fidelity and coverage.

## What this does not show

- **Stability across re-runs.** One run per configuration.
- **Other stages in depth.** Themes and screen clusters were read for sense
  (both models' are sound), not scored.
- **Low effort,** not run: medium already under-extracts.
- **Whether a prompt change can fix all three findings.** The next comparison
  answers that.
