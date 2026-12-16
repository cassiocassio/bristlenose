# ChatGPT at scale: stability, forecast rows and cost by length — 5 Dec 2026

**Outcome:** the ChatGPT default, `gpt-6.1-terra`, clears the ≥90% re-analysis
target on twelve stability passes, and its quotes keep their wording far better
than 5.6 Terra's. `gpt-5.6-luna`, still in the picker and unrated, only just
clears the target. ChatGPT now has forecast rows from all four public studies.
The backtest shows those rows cannot make the forecast right, because the
forecast counts sessions and never looks at how long they are. On these runs,
length is most of the cost. Along the way, one full run lost a whole interview,
and one stability pass came back nearly empty for an interview with no warning.

This follows `chatgpt-gpt-6-1-terra-2026-12.md`, which moved the default the
same day. It ran on the owner's ChatGPT Pro API credit. **Every cost here is an
estimate**: each call's reported tokens × the list price in `pricing.py`.

## Method

- **Runs:** `experiments/chatgpt-default/run.sh` with no `CG_EFFORT`, so each
  request is exactly what the product sends: no `reasoning_effort`, so the
  model's own default (medium). Each run used its own copy of the study's
  `transcripts-raw/`; nothing was transcribed.
- **Studies:** FOSSDA (10 interviews, 3.2k–14.4k words), `talismanic-fresh`
  (3 sessions, 3.1k–5.5k words), `demo-escuela-gastronomica` (2 Spanish
  sessions, ~500 words each), `demo-sapporo-guide` (2 Japanese sessions,
  ~1.7k characters each).
- **Two independent sets** (A and B) of `analyze` on all four studies.
  Set A, plus the re-measure's full-FOSSDA run (`t61m-fossda`), built the rows
  (`scripts/regenerate-cohort-baselines.py --merge`). Set B was held out to
  backtest the forecast. The Gemini backtest of 2 Dec scored its rows against
  the runs they came from.
- **Stability:** `experiments/quote-stability/` on FOSSDA s1 s4 s9 s10, as in
  September. Passes ran with the current prompt (quote-extraction 0.3.0). The
  September padded passes used an older prompt and are not pooled with these.
  For time, the twelve `gpt-6.1-terra` passes ran as three groups of four
  (`__dec5-default-1..3`), copied in order into `__dec5-default`. Read with
  `analyse.py`, pass 1 of group 1 as the reference.
- Raw run folders were kept out of git and are reproducible from the harness.

## Spend

| What | Estimated |
|---|---:|
| `analyze`, set A (four studies) | $1.59 |
| `analyze`, set B (four studies) | $1.62 |
| 12 stability passes, `gpt-6.1-terra` (plan figure; the harness logs no tokens) | ~$1.26 |
| 12 stability passes, `gpt-5.6-luna` (plan figure) | ~$0.29 |
| `gpt-5.6-terra` runs stopped when the default moved at 14:14 | $0.56 + one unfinished pass |
| **Total** | **~$5.5** |

Calls cancelled at the 570 s deadline log no tokens (finding 5), so OpenAI may
have billed more than this. Only the organisation's usage page can say.

## 1. Stability: `gpt-6.1-terra` clears the target, Luna barely does

Twelve passes each, FOSSDA s1 s4 s9 s10.

| model | single ≥70% | union ≥70% | text also ≥0.90 | median text sim | fragile tail | quotes |
|---|---:|---:|---:|---:|---:|---|
| **`gpt-6.1-terra`** (default) | 84.5% (worst 64.8%) | **92.3%** (worst 68.2%) | **53.2%** | 0.93–0.99 | 0.0% | 62–104 |
| `gpt-6.1-terra`, pass 8 left out | 86.5% | **94.7%** (worst 88.6%) | 54.7% | | | 85–104 |
| `gpt-5.6-luna` (picker, unrated) | 78.6% (worst 71.1%) | **91.2%** (worst 88.0%) | 33.3% | 0.60–0.87 | 1.2% | 75–98 |
| _for comparison: `gpt-5.6-terra`, 4 passes today_ | 88.6% | 97.3% | 21.0% | 0.42–0.65 | 1.4% | 65–73 |
| _the re-measure's `gpt-6.1-terra` at effort medium, 4 passes_ | 92.2% | 97.3% | 57.5% | 0.96 | 0.0% | 84–111 |

- **`gpt-6.1-terra` clears the ≥90% union target** that the incremental merge
  rule rests on. Its one bad pass is pass 8, where s9 came back with **one
  quote** where other passes found 22–29 (finding 3). Leave it out and the
  union mean is 94.7%. Two other passes sit just under 90% (89.8%, 88.6%).
- **Its quotes keep their words.** Text stability is 53% against 21% for
  5.6 Terra and 33% for Luna, and median text similarity is 0.93–0.99. This is
  the same fidelity the default change was made for, now measured across
  re-runs.
- **Luna's mean clears the target, but 3 of its 11 re-runs fall below it**
  (88.0%, 89.2%, 89.2%), and its text stability is a third. It also put a
  timecode in hours that should have been in minutes (finding 6). Whether that
  earns a rating is an editorial call; this is the evidence for it.
- Three of the 48 `gpt-6.1-terra` calls ran past the 570 s deadline (s1, s4,
  s9) and were rescued by splitting. One pass took 903 s, the others ~255–290 s.

## 2. Forecast rows across studies, and the backtest

The new `gpt-6.1-terra` rows come from 27 per-session samples across four
studies, up from 10–11 on FOSSDA alone, and they add an `s11` row. Against the
held-out set B:

| set B run | measured | forecast, FOSSDA-only rows | forecast, four-study rows |
|---|---:|---:|---:|
| FOSSDA, 10 sessions | $1.18 | $0.74 (0.63×) | $0.75 (**0.64×**) |
| talismanic, 3 | $0.31 | $0.23 (0.73×) | $0.23 (**0.75×**) |
| escuela, 2 (Spanish) | $0.06 | $0.16 (2.61×) | $0.16 (**2.70×**) |
| sapporo, 2 (Japanese) | $0.07 | $0.16 (2.11×) | $0.16 (**2.18×**) |

Set A gives the same picture (0.66×, 0.72×, 2.65×, 2.18×). **Only talismanic
lands within 1.5× either way.** More rows did not move the forecast, and more
rows cannot: it is one median per stage times the session count. A study of
long interviews is under-forecast and a study of short ones over-forecast, even
with rows built from those very studies.

`tests/test_llm_usage.py::test_chatgpt_forecast_is_near_what_the_run_cost`
holds the set B totals. Talismanic passes; the other three are strict xfails
that will flip when the forecast learns length.

**Update, 8 Dec 2026: the forecast learned length** (`docs/design-cost-forecast-phase1.md`
§Length). Rows rebuilt from the same runs (set A + `t61m-fossda`, so set B is
still held out), each with a line of tokens against session length, put set B
at 1.23×, 0.89×, 1.17× and 1.08× for the whole forecast (FOSSDA, talismanic,
escuela, sapporo), and the three xfails pass.

Before these rows, with only the pooled cohort, the old default `gpt-5.6-terra`
read about 4× low on FOSSDA and talismanic (the re-measure's runs: $0.51
forecast against $2.06 measured on FOSSDA).

## 3. How cost per session changes with interview length

The per-session stages (s08 topic segmentation, s09 quote extraction, s11c turn
classification) on all 34 sessions of sets A and B. For length, use the s08
input tokens, which is roughly the transcript plus a fixed prompt.

| session | length | s08 input | per-session cost |
|---|---:|---:|---:|
| escuela s1/s2 | ~3.1k chars (~500 words) | 2.1k tok | $0.022 |
| sapporo s1/s2 | ~1.7k chars (Japanese) | 2.3k tok | $0.025–0.029 |
| FOSSDA s6, s10 | ~18k chars (3.2k words) | 5.0–5.3k tok | $0.052–0.066 |
| talismanic s1–s3 | 17–29k chars | 5.8–9.4k tok | $0.066–0.104 |
| FOSSDA s2, s7 | 42–46k chars (7.4–8.7k words) | 10.4–11.9k tok | $0.120–0.135 |
| FOSSDA s3 | 76k chars (14.4k words) | 19.4k tok | $0.178–0.182 |

**Fit: about $0.017 + $0.0077 per 1,000 transcript tokens, per session
(R² 0.80, n = 34).** The 14k-word interview costs about 8× a 500-word one. On
top of that, the run-level stages (s10, s11, and s11b's discussion batches)
come to about $0.02 a session on FOSSDA and talismanic and $0.01 on the short
studies.

Two notes for whoever makes the forecast length-aware:

- **Count length in tokens or characters, not words.** The Japanese sessions
  are 1.7k characters and 2.3k tokens; whitespace word counts call them
  "194 words".
- **The residual is mostly under-extraction, not noise.** FOSSDA s5 (12.9k
  words, 19.2k tokens) costs $0.11, below the line, because it returns 7–8
  quotes (finding 4). A forecast fitted on length will over-forecast such a
  session, which is the safe direction.

## Findings on the larger data

1. **The forecast is length-blind** (§2, §3). This is the one finding here that
   needs a product change: `estimate_pipeline_cost` takes a session count, but
   the CLI already has the transcripts when it prints `Estimated LLM cost`.

2. **A whole interview was lost to the deadline (set A, FOSSDA s9).** The pass
   ran past 570 s at depth 0, and `_split_transcript` could not split it:

   ```
   WARNING | bristlenose.stages.s09_quote_extraction | quote_extraction_pass_deadline | session=s9 | depth=0 | segments=25 | deadline_s=570
    ⚠ Extracted 294 quotes                                      15m 28s
      ⚠ No quotes from s9 — quote extraction timeout: a pass at split depth 0 ran past 570 s
     ⚠ Done with warnings in 18m 56s — no quotes from s9
   exit 0
   ```

   No `quote_extraction_split` line follows, so the split raised "empty chunk":
   one half had no participant speech. This transcript's diarisation filed much
   of the participant's speech under `[m1]` (17 moderator turns to 8
   participant turns, in 25 long segments). Set B got 9 quotes from the same
   interview, against 18 on 5.6 Terra. The run reports the loss and the
   researcher can re-run, so it is not silent. But a stall on a mis-diarised
   interview currently costs the whole interview.

   **Fixed 8 Dec 2026:** the split now keeps the half that has participant
   speech and drops the moderator-only half, which can never yield a quote.
   On this transcript it keeps 19 of 25 turns, then splits normally. It still
   refuses when neither half has the participant (`TODO.md`, 8 Dec).

3. **One stability pass came back nearly empty, with no warning.**
   `__dec5-default-2` pass 4: s9 returned **1 quote** (other passes: 22–29).
   No deadline line, no stage failure. This is the 62-quote pass that pulls the
   union worst case down to 68.2%.

4. **FOSSDA s5 gets very few quotes on every model.** 12.9k words, yet 7–8
   quotes on `gpt-6.1-terra` (sets A and B), 11 on `gpt-5.6-terra`, 8 on
   `gpt-6.2-sol`, against 56 on 5.6 Terra at effort medium and 36 on 6 Luna
   (the re-measure's runs). No error and no truncation (`finish_reason=stop`).
   **Explained 8 Dec 2026: speaker separation, not the model.** Only 765 of
   s5's 12,454 words are `[p5]`. From about 8 minutes in, the recognizer
   files both voices as "Speaker A" (201 turns, against 19 for Speaker B),
   and Speaker A is correctly the moderator, so the prompt is right not to
   quote it. s9 is the same at 16%. These source transcripts date from April
   2026, when the speaker splitter read only the first 5–8 minutes and
   carried the last label to the end, which is this symptom exactly. The
   chunked splitter (3 Oct 2026) and the voice pass (4 Oct) replaced it
   (`docs/design-speaker-splitting.md` § Measured). So s5 and s9 measure an
   old splitter, not today's pipeline, and the FOSSDA copies used for at-scale
   and stability work want re-splitting before their per-session numbers
   are read again. Not yet re-run (the split is an LLM call).

5. **Calls cancelled at the deadline log no tokens.** `llm-calls.jsonl` records
   `outcome: cancelled`, `elapsed_ms: 570006`, and usage `None`. That was 3
   calls in sets A and B, 4 in the stopped 5.6 Terra runs, and 4 in the
   re-measure's runs. The model may have generated, and OpenAI billed, up to
   570 s of output for each. So the logged and printed `~$… estimated` for a
   `gpt-6.1-terra` run is a floor, and the forecast rows (which keep only `ok`
   rows) undercount it too.
   **Addressed 8 Dec 2026 (CLI):** the tracker counts cut-off calls
   (`29b592c87`), and when there are any the run summary adds, under the cost
   line, "Not counted: 2 calls stopped after running too long. Your provider
   may still bill them." (owner-approved wording). **Mac, 16 Dec 2026:** Get
   Info ▸ Usage says "Not counted: 2 calls stopped after running too long."
   under the table, for a completed run only (a stop or a failure cancels
   calls too), in all 21 locales; the owner trimmed the billing sentence there.
   Still open: how much the provider really bills (compare the OpenAI usage
   page for 5 Dec with what the runs logged).

6. **Luna still confuses minutes with hours, rarely.** One timecode in 12
   passes (48 calls), on the padded prompt that ended the September defect:

   ```
   quote_timecode_repair | session=s9 | field=end | raw='05:11:00' | was=18660.0 | now=311.0 | ceiling=1390.9 | signature=minutes-as-hours
   quote_timecode_out_of_range | session=s9 | field=start | raw='05:04:40' | was=18280.0 | clamped=1390.9 | ceiling=1390.9
   ```

   The guard repaired the end. The start (`05:04:40`) is not a whole number of
   minutes, so it was clamped to the end of the session, not divided by 60. That
   quote's deep link points at the end of the recording.

   **Fixed 8 Dec 2026:** when repairing inverts the pair, a clamped start now
   takes the repaired end's value (05:11), not the other way round, so the link
   lands within seconds of the quote. The start is still not divided, as before.

7. **The cohort normaliser does not know the GPT-6 names.**
   `normalise_model("openai", "gpt-6.1-terra")` gives
   `("gpt-6.1-terra", "0")`. Today's rows still match, because both sides use
   the same function and OpenAI returns bare names. But a `gpt-6.2-terra`
   would find no rows and fall back to the pooled cohort, which read about 4×
   low on the last default.

   **Fixed 8 Dec 2026:** the tier names now normalise to `("gpt-terra", "6")`,
   `("gpt-luna", "6")` and so on, the shipped rows are rekeyed, and the
   forecast's project-log scan recomputes each row's key (the same function
   `scripts/regenerate-cohort-baselines.py` uses), so logs written under the
   old key still count.

## Reproducing

```bash
export CG_DIR=<a gitignored folder holding src-<study>/ copies of transcripts-raw>
experiments/chatgpt-default/run.sh a-fossda gpt-6.1-terra $CG_DIR/src-fossda
cd experiments/quote-stability
../../.venv/bin/python run.py --provider openai --model gpt-6.1-terra --passes 12 --tag <tag> --plan
../../.venv/bin/python analyse.py --model openai_gpt-6.1-terra__<tag>
```
