# Gemini 4 Hydrogen against 3.8 Flash — 2 Dec 2026

**Outcome:** Gemini's default moved from `gemini-3.8-flash` to
`gemini-4-hydrogen`, asked to think at **medium** (`_GEMINI_THINKING_LEVEL` in
`bristlenose/llm/client.py`). At medium, Hydrogen was cheaper than 3.8 Flash at
3.8 Flash's 2027 price, about three times faster, and every quote it returned
was word for word.

## Why we looked

3.8 Flash's price is a promotion: $0.75 / $3.75 per million input / output
tokens until 31 Dec 2026, then $1.50 / $7.50. Hydrogen (released 12 Nov 2026)
is $1.50 / $7.50 now, so from 1 Jan the two cost the same per token. Third-party
reviews in November scored Hydrogen far above 3.8 Flash (Artificial Analysis
Intelligence Index about 51 against 31 at high thinking) and reported a much
lower hallucination rate. Google also lists breaking changes for Hydrogen. The
one that matters here is that it thinks at **high** unless told otherwise, and
its thinking counts against the output cap. Bristlenose sent no thinking setting
to Gemini at all.

The larger Gemini 4 models (Neon, Carbon, Argon) cost $3–4 / $15–20 and are
aimed at long agent and coding tasks. They were not tested.

## Method

- **Study:** FOSSDA, all ten interviews, from the existing transcripts
  (`trial-runs/fossda-opensource/bristlenose-output/transcripts-raw/`), copied to
  one folder per run. No transcription, and no real project touched.
- **Runs:** `bristlenose analyze transcripts-raw --llm gemini`, the CLI from
  `main` at `bd6a719b9`, with `BRISTLENOSE_LLM_MODEL` set per run. Thinking
  levels were forced by `experiments/gemini-hydrogen/run.py`, which sets a
  `ThinkingConfig` on every request; no product setting was added for it.
  3.8 Flash ran as Bristlenose sends it: no thinking setting.
- **Measures:** cost from the token counts in `.bristlenose/llm-calls.jsonl`
  (thinking included, since 17 Nov 2026), wall-clock from `/usr/bin/time`, and
  quotes checked against the transcript by `experiments/ollama-quality/compare.py`
  (exact = every fragment found; joined = 90%+ of its 5-word runs found, i.e.
  text stitched across a gap).
- **Spend:** $13.77 for the four runs plus $0.48 for the check run below, on a
  prepaid Tier 1 AI Studio account.

## Results

| | 3.8 Flash | Hydrogen, high | **Hydrogen, medium** | Hydrogen, low |
|---|---|---|---|---|
| Cost today | $2.13 | $6.86 | **$3.25** | $1.53 |
| Cost at 2027 prices | $4.25 | $6.86 | **$3.25** | $1.53 |
| Wall-clock | 24 min 35 s | 21 min 31 s | **8 min 35 s** | 3 min 37 s |
| Quotes | 183 | 431 | **292** | 143 |
| Word for word | 160 (87%) | 430 | **292 (100%)** | 124 (87%) |
| Stitched across a gap | 23 | 1 | **0** | 19 |
| Median quote length | 154 words | 120 | **126** | 119 |
| Themes | 7 | 9 | **8** | 7 |
| Replies cut off at the output cap | 0 | 2 | **0** | 0 |
| Calls | 40 | 54 | **44** | 38 |

For scale, an earlier Claude Sonnet 4 run on nine of the same interviews found
284 quotes, median 118 words, 282 word for word.

- **High** is the trap Google's default sets. Thinking took the whole 64,000-token
  cap on two extraction replies (both on one long interview), so quote
  extraction had to split and retry, and the run cost twice medium.
- **Medium** is the choice: cheaper than Flash will be, nearly three times
  faster, no cut-off replies, every quote exact, and quote count and length
  close to the Claude run's.
- **Low** is cheapest and fastest, but its quotes were fewer and 13% were
  stitched together, the same rate as 3.8 Flash.

Hydrogen's theme names were sound and evenly sized at medium (25–51 quotes per
theme). 3.8 Flash's were too, but it returned fewer, longer quotes.

## The switch, checked

- `scripts/check-providers-live.py --provider google`: 2/2 shipped models pass
  (preflight, clustering, grouping), 2 Dec 2026.
- A stock `bristlenose analyze --llm gemini` on two interviews with no model
  set: every call went to `gemini-4-hydrogen`, extraction output tokens per
  interview matched the medium run (14,452 and 15,148 against 14,350 and
  18,145; high was 24,219 and 30,648), 35 quotes, $0.48, 2 min 11 s.

## What this does not show

- **Stability across re-runs.** `experiments/quote-stability/` measured 3.8
  Flash at 80.4% union recovery; Hydrogen has no passes yet, so the Pipeline
  view keeps Gemini unrated.
- **Refusals.** Reviews report Hydrogen refusing more often without good reason
  (5.57 points above 3.8 Flash). FOSSDA raised none, but it is not sensitive
  material.
- **Retirement risk.** Google classes Hydrogen as a short-term model that can be
  retired on 45 days' notice; 3.8 Flash has no shutdown date.
- **The pre-run cost forecast was 6–13x low for Gemini** (~$0.17 for the 3.8
  Flash run that cost $2.13): Gemini was priced on the pooled, mostly Claude,
  rows, which carry no thinking. **Fixed the same day** with Gemini rows from
  these runs (`docs/design-cost-forecast-phase1.md`, 2 Dec changelog): the
  forecast now reads 0.77x, 1.06x and 0.89x of the three runs. It is calibrated
  on FOSSDA alone, so it should read high on shorter studies. Measuring two
  short demo studies (about $0.50) would settle by how much; not done.

## Thinking, not more quotes

Gemini's extra output is mostly thinking. On quote extraction, over the nine
interviews the April Claude run also covered (Sonnet 4, older prompts, so not a
clean pair; thinking share estimated from the saved quotes' size, since the log
records only total output):

| | Quotes | Quoted words | Participant words quoted | Output that is thinking |
|---|---|---|---|---|
| Claude Sonnet 4 | 284 | 36,300 | 67.5% | ~0% |
| 3.8 Flash | 161 | 28,500 | 56.3% | ~62% |
| Hydrogen, medium | 248 | 29,500 | 63.8% | ~45% |
| Hydrogen, high | 339 | 37,100 | 82.1% | ~60% |
| Hydrogen, low | 126 | 16,800 | 33.0% | ~29% |

At medium, Hydrogen and Claude each quote about 80% of what the other does.
Only high extracts more than Claude, at twice medium's cost and with replies cut
off at the output cap.

## Sources

- AI Studio's model picker, 2 Dec 2026: Hydrogen $1.50 / $7.50, 3.8 Flash's
  2027 rise.
- [aiwiz: Gemini 4 Hydrogen tested](https://aiwiz.uk/blog/gemini-4-hydrogen/),
  [The Decoder](https://the-decoder.com/googles-gemini-4-hydrogen-outscores-the-bigger-argon-just-four-weeks-after-its-launch/),
  [eesel](https://www.eesel.ai/blog/gemini-4-hydrogen-review): benchmarks,
  breaking changes, refusal rate, retirement class. Third-party figures; they
  disagree in places.
