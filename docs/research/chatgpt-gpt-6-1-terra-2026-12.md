# ChatGPT default: gpt-5.6-terra against the GPT-6 family — 5 Dec 2026

**Outcome:** recommend moving the ChatGPT default from `gpt-5.6-terra` to
`gpt-6.1-terra` at its own default reasoning effort (medium). Of the models
measured, it is the most faithful to what participants said and the cheapest
one that is usable. Today's default rewrites three quarters of its quotes
without marking the changes. The costs of the move: a full analysis takes
about four times longer, one quote-extraction call in two or three stalls
until the 570 s deadline cancels it, and it makes too many small themes.
**The owner agreed the same day, and the default moved on 5 Dec 2026**: the
registry, the Mac picker (6.1 Terra and 5.6 Luna; gpt-6-luna kept out), price
rows for the GPT-6 models, the gpt-5.6-sol price fix, and forecast rows from
the full-FOSSDA medium run. The six-stage live check passed for both picker
models. The stalls and the theme count are open follow-ups (below).

## Why we looked

The policy (owner, 2 Dec 2026) is that researchers stay with their provider, so
each provider needs its own best default, measured. The ChatGPT default had not
been re-measured since September (`experiments/quote-stability/FINDINGS.md`).
Since then OpenAI's model list has gained a newer generation: gpt-6-luna,
gpt-6.1-terra, gpt-6.2-sol and gpt-6.2-astra. OpenAI's models page now
recommends GPT-6.2 Astra as the flagship, GPT-6.2 Sol as the balance of
quality and cost, and GPT-6 Luna for cost. Gemini (`gemini-4-hydrogen-2026-12.md`)
and Claude (`claude-sonnet-5-5-2026-12.md`) were measured the same way this week.

## Method

- **Studies:**
  - FOSSDA, all ten interviews (49,065 participant words, the cohort-baseline
    corpus);
  - FOSSDA s3 alone (14.4k words, the longest interview);
  - `talismanic-fresh` (three moderated UX sessions, 3k to 5.5k words);
  - the two-session Spanish demo (`escuela-gastronomica`, about 500 words
    each).

  Each run used its own copy of the transcripts; nothing was transcribed.
- **Runs:**
  - Every run was `bristlenose analyze transcripts-raw --llm chatgpt` from
    `main`, with `BRISTLENOSE_LLM_MODEL` set per run.
  - The runs started at `efff052af`. The four commits that landed while they
    ran (up to `f54f6f1df`) touched nothing in `bristlenose/llm`,
    `bristlenose/stages`, `pipeline.py` or `providers.py`.
  - Bristlenose sends OpenAI no `reasoning_effort`, so every model runs at its
    own default effort. Where a run names an effort,
    `experiments/chatgpt-default/run.py` set it at the SDK. No product setting
    was added.
- **Run-to-run stability:** `experiments/quote-stability/` re-extracts FOSSDA
  s1, s4, s9 and s10 four times and scores how many of pass 1's quotes come
  back (`analyse.py`). It is the same harness and corpus as the September
  findings.
- **Measures:**
  - Script: `experiments/chatgpt-default/measure.py`, which is the Claude
    record's script with the new models' prices added.
  - Cost: each call's tokens × list price. Every cost figure here is an
    **estimate**.
  - Wall-clock: from `/usr/bin/time`.
  - Fidelity: quotes are checked against the transcript with
    `experiments/ollama-quality/compare.py`'s rule, on the quote text a
    researcher reads. Cuts are allowed only where marked with "…", and
    inserted words only in [brackets].
- **Refusals:** `run.py` logged every non-2xx response verbatim. There were
  none: no refusals, no rate limits and no spending-limit errors.
- **Spend, estimated:**

  | Part | Estimated cost |
  |---|---|
  | Six-stage live checks | under $0.50 |
  | Short studies | $6.27 |
  | Full FOSSDA | $9.80 |
  | Run-to-run passes | about $3.50 |
  | **Total** | **about $20** |

  The run-to-run passes log no tokens. Their figure is the Phase B
  quote-extraction cost of those four sessions, times four passes. The total
  leaves out calls cancelled at the 570 s deadline, which OpenAI may have
  billed but which recorded no tokens.

## Prices and effort levels

From OpenAI's pricing and model pages, read 5 Dec 2026. Standard tier, per
million tokens. Reasoning tokens are billed as output and count against
`max_completion_tokens` (64,000).

| Model | Input | Output | Effort levels (default) |
|---|---|---|---|
| gpt-5.6-terra (today's default) | $2.00 | $12.00 | none to max (medium) |
| gpt-5.6-luna (in the Mac picker) | $0.20 | $1.20 | none to max (medium) |
| gpt-6.1-terra | $1.00 | $5.00 | none to max (medium) |
| gpt-6-luna | $0.10 | $0.50 | (medium) |
| gpt-6.2-sol | $2.00 | $10.00 | low to max; refuses `none` |
| gpt-6.2-astra | $8.00 | $40.00 | low to max; refuses `none` |

All six models passed `scripts/check-providers-live.py`'s six-stage check
(21–40 s each). OpenAI's deprecations page names no shutdown date for any of
them.

`bristlenose/llm/pricing.py` has gpt-5.6-sol at $4 / $20. The pricing page
says $5 / $30; $4 / $20 is the Fast-tier price of a different model.

## Results

### All ten FOSSDA interviews

| | Cost (est.) | Wall-clock | Quotes | Quote text word for word, or cut only at "…" | Share of participant words quoted | Themes |
|---|---|---|---|---|---|---|
| gpt-5.6-terra, as shipped | $2.06 | 4.8 min | 237 | 54 (23%) | 73% | 12 |
| gpt-5.6-terra, medium set explicitly | $2.35 | 5.7 min | 299 | 76 (25%) | 88% | 15 |
| **gpt-6.1-terra, medium** | **$1.21** | **21.0 min** | **321** | **293 (91%)** | **87%** | **35** |
| gpt-6.1-terra, high | $1.43 | 23.6 min | 335 | 301 (90%) | 92% | 32 |
| gpt-6.2-sol, medium | $2.61 | 13.3 min | 364 | 271 (74%) | 95% | 26 |
| gpt-6-luna, medium | $0.14 | 7.3 min | 254 | 23 (9%); 40 invented | 113% | 14 |
| *Gemini 4 Hydrogen, medium (2 Dec)* | *$3.25* | *8.6 min* | *292* | *171 (59%)* | *76%* | *8* |

Every run finished. None had a reply cut off at the output cap, a refusal or a
failed session.

The first two rows are one setting: gpt-5.6-terra's default effort is medium.
The gap between them (237 and 299 quotes, 12 and 15 themes) is run-to-run
variation.

### Short studies

| | FOSSDA s3: cost (est.) | Wall-clock | Quotes | Word for word | Talismanic: cost (est.) | Wall-clock | Quotes | Word for word |
|---|---|---|---|---|---|---|---|---|
| gpt-5.6-terra, as shipped | $0.32 | 1.7 min | 44 | 13 (30%) | $0.64 | 2.0 min | 79 | 35 (44%) |
| gpt-6.1-terra, low | $0.15 | 3.7 min | 50 | 47 (94%) | $0.27 | 3.1 min | 87 | 84 (97%) |
| gpt-6.1-terra, medium | $0.24 | 7.0 min | 75 | 71 (95%) | $0.35 | 13.8 min | 115 | 109 (95%) |
| gpt-6.1-terra, high | $0.27 | 8.0 min | 81 | 75 (93%) | $0.41 | 5.1 min | 126 | 123 (98%) |
| gpt-6.2-sol, medium | $0.54 | 8.0 min | 91 | 53 (58%) | $0.77 | 14.4 min | 143 | 128 (90%) |
| gpt-6-luna, medium | $0.02 | 2.8 min | 41 | 0; 25 invented | $0.04 | 2.4 min | 74 | 17 (23%); 10 invented |
| gpt-6.2-astra, medium | $1.79 | 6.7 min | 84 | 82 (98%) | not run | | | |

On FOSSDA s3, Claude Sonnet 4.6 (the Claude default) returned 78 quotes, 78%
word for word, in 22 minutes.

The Spanish demo does not tell the models apart. Every model returned 18–19
quotes that covered 98% of the participant words, mostly word for word, for
$0.01–0.14. The sessions are too short to need choosing from.

### Run-to-run stability (FOSSDA s1, s4, s9, s10; four passes)

Pass 1 is the reference. "Single" means one quote in a later pass covers at
least 70% of the reference quote's span. "Union" lets a quote that got split
count by its parts. "Same words" means the span is recovered and the text is
also at least 90% similar, which is what a researcher sees as "the same
quote".

| | Quotes per pass | Single | Union | Same words | Text similarity | Lost by every pass | Pass time |
|---|---|---|---|---|---|---|---|
| gpt-5.6-terra, Sep 2026 | 85–97 | 84.4% | 95.6% | 14.4% | 0.43–0.54 | 0% | — |
| gpt-5.6-terra, today | 65–73 | 88.6% | 97.3% | 21.0% | 0.42–0.65 | 1.4% | 1.4–1.6 min |
| **gpt-6.1-terra, medium** | 84–111 | **92.2%** | **97.3%** | **57.5%** | **0.94–0.97** | **0%** | 4.7–24.4 min |
| gpt-6.1-terra, high | 99–120 | 89.9% | 95.9% | 62.3% | 0.97–0.99 | 0.9% | 5.0–14.0 min |

- **Where quotes are found:** both models find much the same places from one
  run to the next.
- **What the quotes say:** this is where they differ. When gpt-5.6-terra
  re-extracts a quote, it usually comes back in different words. When
  gpt-6.1-terra re-extracts a quote, it usually comes back in the same words.

## Findings

- **Today's default rewrites quotes.** gpt-5.6-terra's `verbatim_excerpt` is
  nearly always word for word (229 of 237 on FOSSDA). The quote text the
  researcher reads is a compressed version of it: on s3 the median quote is 53
  words against an excerpt of 180. Clauses are dropped with no "…", and speech
  is joined across gaps. Only 23–44% of its quotes pass the editorial rule,
  against 90–98% for gpt-6.1-terra.
- **gpt-6.1-terra quotes what was said, and costs less.** On full FOSSDA it
  costs about 40% less than today's default ($1.21 against $2.06, estimated),
  with more quotes (321 against 237–299). It covers the participants' speech
  as fully as gpt-5.6-terra did on its fuller run (87% against 88%).
- **It is slow and it stalls.**
  - Full FOSSDA takes 21–24 minutes, against 5 for today's default and 9 for
    Gemini Hydrogen. That is still faster than Claude Sonnet 4.6, which took
    22 minutes on s3 alone.
  - Some quote-extraction calls never answer within the 570 s pass deadline.
    Bristlenose cancels the call and redoes the session in halves, which
    succeed.
  - In the pipeline runs this happened in three of the five runs at medium or
    high (FOSSDA medium on p8, FOSSDA high on p3, Talismanic medium on s2).
    gpt-6.2-sol on Talismanic stalled once as well.
  - In the run-to-run test, three of the four medium passes took 23–24
    minutes, against 4.7 for the fourth; that is consistent with a stall in
    each.
  - gpt-5.6-terra never stalled.
  - We do not know whether this is the model or OpenAI's load on the day.
    Either way the researcher sees a slower analysis, not a failed one.
- **It makes too many themes.** It made 32–35 themes on FOSSDA, several with
  only two or three quotes, against 12–15 for today's default and 8 for Gemini
  Hydrogen. The theme names read as sound. The count is what a researcher has
  to work through. This is a thematic-grouping prompt question, and a prompt
  change made for one model has to be checked on the others
  (`bristlenose/llm/gotchas.md`).
- **Medium is the setting to ship.**
  - High costs 18% more for 4% more quotes.
  - High's run-to-run "same words" score is a little better (62% against
    58%), and its single-quote recovery a little worse (89.9% against 92.2%).
  - High is no faster, and it stalls too.
  - Low under-extracts on s3 (50 quotes against 75).
  - Medium is the model's own default, so shipping it needs no effort setting
    in `request_params`.
- **gpt-6-luna invents quote text.** It produced 40 invented quotes on FOSSDA,
  25 of its 41 on s3, and 10 on Talismanic; 113% "coverage" is quotes counting
  words nobody said. It should not be the default, and it should not be in the
  picker.
- **gpt-6.2-sol finds the most quotes, but joins speech across gaps.** It had
  87 joined quotes on FOSSDA, and 33 of its 91 on s3. It costs twice what
  gpt-6.1-terra does. **gpt-6.2-astra** is excellent on s3 (98% word for word)
  at seven times the price, and was not run on full FOSSDA.
- **FOSSDA s5 is mislabelled.** After an audio glitch, most of the
  interviewee's speech in s5 is labelled as the moderator (`[m1]`, 201 lines
  against 19 for `[p5]`).
  - gpt-6.1-terra and gpt-6.2-sol quote only the labelled participant there:
    7–8 quotes.
  - gpt-5.6-terra quotes 56 and Gemini Hydrogen 51, which means they quote
    speech labelled as the moderator's.
  - The newer models are following the labels. The s5 quote count is a corpus
    artefact, not a coverage loss.

## Recommendation

Switch the ChatGPT default to `gpt-6.1-terra`, at its own default effort
(medium), in a commit shaped like `4f4264629`:

- `providers.py`;
- the Mac picker default in `LLMProvider.swift` and its first slot;
- `pricing.py` rows for gpt-6.1-terra (and the other GPT-6 models), plus the
  gpt-5.6-sol fix to $5 / $30;
- the live check;
- ChatGPT rows in `cohort-baselines.json`, made from the full-FOSSDA medium
  run with `scripts/regenerate-cohort-baselines.py --merge`.

Leave the picker's second slot (`gpt-5.6-luna`) as it is for now. It was not
measured here, and its successor gpt-6-luna invents quotes.

## Open follow-ups

Two follow-ups, separate from the switch, both still open:

- **The stalls.** One option is to stream the quote-extraction call, so that a
  slow answer is told apart from a dead one before 570 s. Another is to start
  with smaller chunks on this model. Either should be measured before it
  ships.
- **The theme count.** It needs a thematic-grouping prompt look, checked on
  all four providers.

## What this does not show

- **gpt-6.2-astra on a full study,** or gpt-6.1-terra at low effort on a full
  study.
- **gpt-5.6-luna,** the picker's current second model. It was not run.
- **Whether the stalls are the model or the day.** All runs were on one
  afternoon.
- **Other stages in depth.** Themes, screen clusters and topic boundaries
  were read for sense, not scored.
- **Long-context behaviour beyond FOSSDA s3.** 14.4k words is the longest
  interview measured.

## Sources

- Runs: a gitignored local runs folder, not tracked, since the runs carry
  transcripts and their `llm-calls.jsonl` files. The stability passes are in
  `experiments/quote-stability/out/`, also gitignored:
  `openai_gpt-5.6-terra__dec5-shipped`,
  `openai_gpt-6.1-terra__effort-medium` and
  `openai_gpt-6.1-terra__effort-high`.
- Harness: `experiments/chatgpt-default/`.
- Prices and effort levels: developers.openai.com pricing, models and
  deprecations pages, read 5 Dec 2026.
