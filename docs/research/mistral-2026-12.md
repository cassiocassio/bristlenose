# Mistral: a European provider option, measured — 15 Dec 2026

Status: **parked research record, partial.** The raw API probes (Stage A), the SDK comparison (§B), the provider terms read (§C) and twelve quote-extraction cells are done. The console pages that need a login, the native confirmation run (§E), the 429 capture and the next-day billing check are not. Nothing here is committed or shipped; any Mistral surface stays behind a flag.

## Outcome

**Mistral is not a drop-in replacement on the shipped quote prompt, and the honest label today is "in testing".** Run through the real stage 9 with prompt 0.6.0-b (`p060b`), unchanged, on four public samples:

- **Mistral Large 4** keeps fidelity best of the two: no unmarked cuts in five of six cells, and quotes found word for word 58% to 100% of the time. It always thinks (reasoning cannot be switched off), so it costs 12k to 32k output tokens and 86 to 256 seconds a cell, and the quote count swings between repeats of the same prompt (`tal-s2`: 54 then 19).
- **Mistral Medium 3.5** is quick and cheap but clips words without marking the cut (116 words in 10 quotes on `tal-s1`; 24 to 25 on `tal-s2`), and only 15% to 89% of its quotes are word for word. **It is also deprecated** (31 Oct 2026, retires 30 Apr 2027), so it cannot be a default.
- Via the `openai` SDK on `https://api.mistral.ai/v1`, strict `json_schema` works for the real `QuoteExtractionResult` schema on Small and Medium. Large needs a large token cap and once answered with a bare list.

The reason to support it is the audience, not the score: a researcher whose client requires European processing or self-hosting. For them the position is "in testing, results differ from Claude, ChatGPT and Gemini", with the EU endpoint offered as a setting. Copy says "a European provider option" and nothing more until the data-terms gaps below are closed.

## Why we looked

The owner expects a few niche users in the EU who want data and models kept in Europe, possibly self-hosted. Mistral publishes open weights for Large 4 (and says Medium 3.5 runs on about four GPUs), which no other provider in the picker offers. The design is `docs/design-mistral-provider.md` (on branch `claude/funny-babbage-l0q1cu`, not on main when this was written).

## Method

- **Probes (Stage A).** Raw calls to `https://api.mistral.ai/v1` with the key from the Bristlenose Keychain item. Public data only. Not done: A.0 (needs an unfunded second account), A.7 (context overflow), A.8.
- **SDKs (§B).** `openai` 3.69.1 against `mistralai` 3.12.0, in a throwaway venv. `mistralai` pulls `httpx2` 2.18.1 (there is no plain `httpx`).
- **Quality.** The quote prompt lab (`experiments/quote-prompt-lab/`): the same prompt `p060b` for every model, no per-model wording or settings (owner ruling, 14 Dec). Through any-llm with `anyllm_model=mistral:<alias>`, the route Bristlenose ships, driven by `experiments/quote-prompt-lab/run_mistral.py`, which registers the two rows in its own process and leaves the lab's files untouched. Samples: `tal-s1` and `tal-s2` (the IKEA sessions, the deciding ones), `fossda-s1`, and `escuela-s1` (Spanish). Repeats (`p060b2`) of `tal-s1` and `tal-s2`. Scored by the lab's own checker, which also scores against the owner's marks on `tal-s2` (62 passages, 1,081 words).
- **Dates.** Runs 14 to 15 Dec 2026; provider pages read 15 Dec 2026.

## Prices, limits and terms (read from Mistral's pages, 15 Dec 2026)

| Fact | Value | Page |
|---|---|---|
| Large 4 price | $0.70 in, $2.10 out, $0.07 cached input per M tokens; 1M context | docs.mistral.ai/inference/pricing |
| Small 4 price | $0.15 in, $0.60 out; 256K context | same |
| Medium 3.5 price | **not stated** on the pages read; 256K context | docs.mistral.ai/models/mistral-medium-3-5-26-04 |
| Conflict | the marketing FAQ says Large is $0.5 in, $1.5 out | mistral.ai/pricing |
| Medium 3.5 lifecycle | deprecated 31 Oct 2026, retires 30 Apr 2027, replacement Large 4 | docs.mistral.ai/inference/model-lifecycle |
| Notice | generally available: 6 months; Labs, Public Preview, third-party: 1 month; `-latest` aliases "may expose you to silent updates" | same |
| Default host | `api.mistral.ai` is global: "does not commit to a specific inference location" | docs.mistral.ai/studio-api/regional-inference |
| EU endpoint | `api.eu.mistral.ai` (US: `api.us.mistral.ai`); 1.1× list price; no Agents, Batch or Files; function calling the only regional tool | same |
| Priority tier | setup with Mistral, 1.75× list; the news post says an uptime SLA, the docs page does not | docs.mistral.ai/inference/priority-tier |
| Free plan | docs: "includes a monthly allowance for trying Vibe and Studio, but no API usage"; API requests fail with **402, code 2314** | docs.mistral.ai/admin/billing-usage/usage-limits |
| Spend limits | per organisation, workspace, user, group and API key; a reached limit gives 402 | docs.mistral.ai/admin/billing-usage/limits |
| Rate limits | per model, tokens a minute; numbers in the console only; higher limits via support | usage-limits page |
| Training | paid API default **not stated**; opt-out "at any time"; Free mode may train; Vibe consumer trains by default, Vibe Enterprise does not | help.mistral.ai article 323757 |
| Retention | default period for API **not stated** (the page that would say, article 156207, is a 404 today) | — |
| ZDR | by request, at Mistral's discretion; pay-as-you-go only; stateless endpoints only; excludes Agents, Batch, Files, Libraries, Labs and Public Preview models; cost **not stated** | docs.mistral.ai/admin/monitor-comply/zero-data-retention |
| Trust and DPA | trust.mistral.ai; legal.mistral.ai/terms/data-processing-addendum; no sub-processor list on the pages read | same |
| API key format | **not documented** | quickstart |

## Wire facts (captures, redacted; no bodies kept in this doc)

- `GET /v1/models`: 200, 63 models. `mistral-large-latest` is `mistral-large-4`; `mistral-medium-latest` is `mistral-medium-3-5` (which also carries the `magistral-medium-latest` alias); `mistral-small-latest` is `mistral-small-2603` (aliasing `magistral-small-latest`). No structured-output flag.
- Successful calls return five rate-limit headers (tokens and requests a minute: limit, remaining, query cost). Errors (401, 400, 422) carry none.
- The response `model` field echoes the alias asked for, not a snapshot. Usage carries `reasoning_tokens` and `service_tier`. A repeated prompt hit the prompt cache (88 of 112 tokens).
- 401 `{"detail":"Invalid API Key"}`; unknown model 400, code `1500`, type `invalid_model`; unknown field 422 (`extra_forbidden` natively, code `3051` through the OpenAI SDK).
- `reasoning_effort` `none` is a 400 on Large ("supported values: high, low, medium") and accepted on Small and Medium. Large and Small at `high` return `content` as a list of thinking and text chunks; Medium returned a plain string. Large's default effort also returns chunks.
- A truncated structured reply (`finish_reason: length`) returns partial JSON.
- With the real schema and a 1,500-token cap, Large spent 1,499 of 1,500 tokens thinking and returned nothing usable. It finished at larger caps (3,893 reasoning tokens for 3 quotes) and in one such call returned a bare list instead of an object.
- SDKs: `openai` raises `AuthenticationError` and friends with `e.response.headers`, `e.code` and a parsed `e.body`. `mistralai` raises one generic `SDKError` with `.headers` and the body only as text. Retries: `max_retries` on `openai`; `retry_config` on the `Mistral()` constructor.
- **Decision 1: the `openai` SDK**, with `base_url` set. Nothing was lost.

## Results (prompt 0.6.0-b, the lab's checker)

| Cell | Model | Quotes | Participant words kept | Found word for word | Words cut with no mark | Out tokens | Seconds |
|---|---|---|---|---|---|---|---|
| `tal-s2` | Large 4 | 54 | 87.9% | 96.3% | 0 | 30,515 | 221 |
| `tal-s2` repeat | Large 4 | 19 | 68.7% | 89.5% | 0 | 21,143 | 160 |
| `tal-s1` | Large 4 | 41 | 88.8% | 95.1% | 0 | 25,423 | 179 |
| `tal-s1` repeat | Large 4 | 26 | 76.2% | 57.7% | 2 | 31,748 | 256 |
| `fossda-s1` | Large 4 | 13 | 68.9% | 69.2% | 0 | 21,455 | 149 |
| `escuela-s1` | Large 4 | 9 | 97.8% | 100% | 0 | 12,058 | 86 |
| `tal-s2` | Medium 3.5 | 13 | 70.7% | 53.8% | 24 (2 quotes) | 4,852 | 29 |
| `tal-s2` repeat | Medium 3.5 | 13 | 69.9% | 38.5% | 25 (3 quotes) | 4,825 | 29 |
| `tal-s1` | Medium 3.5 | 20 | 71.4% | 15.0% | 116 (10 quotes) | 6,864 | 41 |
| `tal-s1` repeat | Medium 3.5 | 31 | 83.1% | 58.1% | 19 (4 quotes) | 8,066 | 44 |
| `fossda-s1` | Medium 3.5 | 9 | 93.8% | 22.2% | 5 (1 quote) | 7,212 | 36 |
| `escuela-s1` | Medium 3.5 | 9 | 97.0% | 88.9% | 0 | 1,867 | 12 |

Against the owner's marks on `tal-s2` (62 passages, 1,081 words): Large 4 kept 97.6% (first run, 61 of 62 passages) and 98.4% (repeat, 60 of 62). Medium 3.5 kept 99.4% (60 of 62) and 98.0% (57 of 62, 5 hollowed). For reference Sonnet 5.5 kept 99.4% and its repeat 98.3%; the four first-run models held 97.6% to 99.8%. Both Mistral models also keep 73 to 88 words that neither the owner nor the four-model consensus kept (the others: 1 to 11), so their quotes run wider than what was approved. Two of Medium's `tal-s2` cuts fall inside passages the owner approved.

Read these with care. Mistral had no vote in the owner's marks, and each cell is one run and one repeat. The gap between Large's two `tal-s2` runs is bigger than the gap between most models. The lab shows no cost for Mistral (no pricing row).

## What this does not show

- **Cost.** From token counts alone, the twelve cells used about 45k input and 142k output tokens on Large (about $0.33 at the docs price) and about 42k input and 34k output on Medium. Medium's price is not stated on the pages read, so any figure for it is a guess. The console Usage page, which the spike plan says to check next day, has not been read.
- **Provider and model per cell.** A cell file does not record which provider and model answered. The run logs show no provider errors or retries, but a rerun with the call log on is needed to confirm each, and to count finish reasons, reasoning tokens and retries per call.
- **Reasoning cost, estimated not measured.** Comparing the size of the saved quotes with the billed output tokens, Large 4 bills 10k to 25k tokens more than its quotes account for in every cell (60 to 80% of its output, even on the nine-quote Spanish cell). Medium 3.5 shows none. Sonnet 5.5 shows about 3k to 5k and Gemini 3k to 10k. No cell looks cut off. A logged rerun of `tal-s2` on Large would give the exact reasoning count and finish reason.
- **The 429 and the header-keyed rule.** Not forced on either SDK; confirmed only on 401 and 400.
- **Native confirmation (§E).** There is no native Mistral code path yet; these results are through any-llm.
- **Stability over four FOSSDA interviews, AutoCode calibration, invented screens, and the timecode-in-turn scorer (§D).** Not run.
- **Self-hosting.** Not tried. Whether any-llm accepts a custom base URL for a vLLM endpoint is unchecked.

## What did not match the design doc

1. **Free plan: 402, not 429.** The design (§4.2) has "429 + `x-ratelimit-limit-req-minute: 0`" meaning no credit, from an October Experiment account. Mistral's docs now say free-mode API requests get 402, code 2314. The plan may have been renamed or the response changed; re-capture with an unfunded key before building the header-keyed rule.
2. **`api.mistral.ai` is not EU.** Anything implying the default endpoint is European is wrong. The EU endpoint is `api.eu.mistral.ai`, at 1.1× price, with feature exclusions. Add a region setting; do not hard-code a host.
3. **Medium 3.5 is deprecated.** The design's candidate defaults must not include it; only Large 4 has a future.
4. **Large always thinks and has no off switch.** A "thinking off" client setting is not available for the model that matters.
5. **`content` can be a list.** The Mistral path must join text chunks and fail on a reply that is not an object.
6. **Magistral is not a separate model.** Its ids are aliases of Medium and Small.

## Open follow-ups

1. Read the console pages that need a login (Privacy for the API, Billing > Limits, API > Rate limits) and set a spend cap.
2. Fetch the opt-out article (help 455207), the Trust Center and the DPA, and settle a paid-plan transcript's defaults for training, retention and sub-processors.
3. Capture the unfunded-key response and `GET /v1/models` with it (A.0).
4. Rerun one Large cell with the call log on.
5. Check the console Usage page the next day: does it list the alias or a snapshot, and does the figure match the token estimate?
6. Try a self-hosted endpoint through any-llm with a custom base URL.
7. Done 15 Dec on the owner's yes (`c643b259b`, by the quote prompt lab session): the lab page shows the two models as columns through a display-only list (`EXTRA_MODELS` in the lab's `run.py`, read by `build.py`), never as rows in `MODELS`: `run.py all` would queue 108 paid Mistral cells, 24 on the private sample. The columns start unticked, and a ticked model votes in the page's consensus.

## Estimated spend

About $0.7 to $0.8 in total, estimated from token counts (not billed): roughly $0.33 on Large and about $0.3 on Medium at an assumed, unverified price, plus under $0.10 for the probes, SDK comparison and first cells. That is well inside the plan's "under €5".

## Sources

Mistral's docs and help pages as listed in the table above, read 15 Dec 2026, and the August 2026 regional inference post (mistral.ai/news/regional-inference-open-models-new-compute). **Never in this record:** keys, transcript text, raw reply or error bodies.
