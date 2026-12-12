# Mistral spike (Phase 0): plan for the owner's machine

Status: plan, 12 Dec 2026. Nothing here has been run. It settles the open **[?]** items in
[`docs/design-mistral-provider.md`](../../docs/design-mistral-provider.md) and writes
`docs/research/mistral-2026-12.md`, in the shape of
[`chatgpt-gpt-6-1-terra-2026-12.md`](../../docs/research/chatgpt-gpt-6-1-terra-2026-12.md).

**It has to run on your Mac.** The cloud session that wrote this cannot reach mistral.ai.

**Order matters: cheapest and most decisive first, each part has a stop.** About two hours
of hands-on time plus unattended runs; expected spend under €5 (extrapolated from the Oct walk:
72 requests, three interviews, Large and Small, €0.13; an estimate, not a quote).

## 0. Before you start

- [ ] **Public data only, for the whole spike.** FOSSDA and the test sessions. The Experiment plan may
      train on requests (Oct walk), and what the paid plan does by default is one of the things
      this spike must read (§C). Never send a real participant's transcript.
- [ ] **Keys.** The existing account is already funded (€10.00 bought 23 Oct 2026, credit history showed €10.00
      remaining on 12 Dec, auto-recharge disabled, credits show no expiry): use it for key (b). **Do not top up
      again.** Key (a), for the free-plan wall (§A.0), needs a **second, never-funded account** (a new organisation
      under another email), because this one can no longer show it. If you would rather not create one, skip A.0
      and say so in the record; the October capture (429, `x-ratelimit-limit-req-minute: 0`) stands.
- [ ] **Billing semantics first (2 minutes).** The October walk recorded about €0.13 of spend, yet the billing page
      still shows the full €10.00 remaining. Before trusting "under €5" read the console's **Usage** page
      and note: does usage appear there, and when does it reduce the credit balance (per request, daily,
      monthly invoice)? Record the answer; it decides whether a spend limit protects you, and what Bristlenose
      can honestly say about "out of credit" (a balance that never falls cannot run out at the call).
- [ ] **Limits.** Open the console's **Billing > Limits** and **API > Rate limits** pages and record what they let you
      set (a spend cap? per-key limits? per-model tokens per minute) and your current tier. Set a spend cap if one
      exists.
- [ ] Keys go in the shell only: `read -rs MISTRAL_API_KEY && export MISTRAL_API_KEY` (and
      `MISTRAL_FREE_KEY` for (a)). Never in a file in the repo; never pasted into this chat.
- [ ] Captures go in a gitignored folder: `export SPIKE=trial-runs/mistral-spike && mkdir -p $SPIKE`.
      **Do not commit raw replies or error bodies.** An error body can carry the transcript back
      (`58dc0deed`); redact before anything is quoted in the research doc.
- [ ] Sandbox venv for the SDK comparison: `python3.12 -m venv $SPIKE/venv && $SPIKE/venv/bin/pip install -U pip`
      first (the bundled pip is slow on extras), never in `.venv`.

## A. Raw API probes (about €0.02)

Use `curl -sS -D $SPIKE/<n>.headers -o $SPIKE/<n>.body -w '%{http_code}\n'` so status, **all response
headers** and body are kept apart. Record each as one line in the results table.

- [ ] **A.0 free plan wall (key a, second unfunded account only).** `POST /v1/chat/completions` with the smallest
      model and `max_tokens: 5`. Expect 429. Record: status, body (`code`, message), and the headers,
      especially `x-ratelimit-limit-req-minute` and whether `Retry-After` exists. **Then
      `GET /v1/models` with the same key: 200 or not?** This decides whether the Settings probe can
      see the free-plan wall (design doc §4.2). Then top up.
- [ ] **A.1 `GET /v1/models` (key b).** Save the whole JSON. Record per model: id, aliases, context
      window, capabilities flags (any structured-output or reasoning flag), deprecation or retirement
      fields. Note which ids `mistral-large-latest`, `mistral-small-latest` and any Magistral alias point at.
- [ ] **A.2 plain call.** Record the response's `model` field against what you asked for (the console bills by
      alias [W]; check the usage page tomorrow, §G), the whole `usage` object, `finish_reason`, and the
      rate-limit headers on a **success**.
- [ ] **A.3 structured output, the real schema.** Write the schema once:
      `.venv/bin/python -c "import json;from bristlenose.llm.structured import QuoteExtractionResult as Q;print(json.dumps(Q.model_json_schema()))" > $SPIKE/schema.json`
      then call with `response_format: {"type":"json_schema","json_schema":{"name":"result","schema":<that>,"strict":true}}`
      on a short fixed transcript. Record: accepted or refused (status and message), whether the
      reply validates against `QuoteExtractionResult`, and what a refusal looks like. Repeat with
      `{"type":"json_object"}` (plus the schema in the prompt). **Also try Bristlenose's flattened form**
      (`openai_strict_schema` in `bristlenose/llm`) in case Mistral refuses `$ref`, `anyOf` or
      `additionalProperties` as DeepSeek refused `json_schema` outright [W].
- [ ] **A.4 parameter matrix** (one tiny call each, record status and message): `max_tokens` vs
      `max_completion_tokens`; `temperature` 0 and 0.1; `top_p`; `stream_options`; `parallel_tool_calls`; an
      unknown extra field; `reasoning_effort` set to `none`, `low`, `high` on Large and Small (we
      believe `low` switches thinking on; **confirm on the wire, and look at `usage` for reasoning tokens**).
- [ ] **A.5 truncation.** `max_tokens: 20` on a long answer. Record `finish_reason` (expect `length`) and
      whether the partial JSON is returned.
- [ ] **A.6 error shapes.** One each: wrong key (expect 401 `Invalid API Key` [W]), unknown model
      (status and body), a malformed body (the 422 shape), and a model your tier may not use
      (`tier_not_allowed`, code 1910 [W], if you can trigger it). Record `code`, `type`, `message`,
      headers. These become the classifier fixtures.
- [ ] **A.7 context overflow.** On Small, send a prompt a little over its context window and record
      the `model_length` error body. Check the price first; if over a euro, skip and note it.
- [ ] **A.8 content filter.** Read the docs for the `finish_reason` list and any `safe_prompt` option; do
      not try to provoke a block. Note whether a block is a `finish_reason`, an error or an empty reply.

**Stop if** A.3 strict `json_schema` is refused for the real schema *and* `json_object` gives unreliable
shape: the native route would need the DeepSeek fallback path, and decision 1 (SDK) changes. Write that up
and stop before §D.

## B. SDK comparison (about €0.05)

Run the **same** A.3 call through both, in `$SPIKE/venv` (`pip install openai mistralai`; record the
versions `pip` picked).

- [ ] **(a) `openai` SDK** with `base_url="https://api.mistral.ai/v1"`: structured call, then force a
      429 or 401 and record the exception class and **where the headers are** (`exc.response.headers`).
      Do the rate-limit headers survive? (The design's header-keyed rule depends on it.)
- [ ] **(b) `mistralai`:** the same call through `chat.complete_async`. Record `from mistralai.client import Mistral`
      works, the exception class and `.headers`, whether `content` is a string or a list of chunks, retries
      (`retry_config`), and whether `httpx2` is imported (`pip list | grep -i httpx`).
- [ ] **Magistral (if the models list shows one):** one call each way; is `content` a **list of chunks**
      (thinking plus text) rather than a string? Does structured output work at all?
- [ ] **Decision 1:** pick (a) unless it lost something (a header, the schema, a param). Write the reason
      in one sentence.

## C. Provider-side facts to read, not probe (no cost; 30 minutes)

Record each answer with the **page URL, the date read and a short quote** (so the claim can be re-checked):

- [ ] Which model ids are current, their **prices** (input and output per million tokens), context windows,
      and any announced **retirement dates**. Alias policy: does `-latest` move silently?
- [ ] **Where is `api.mistral.ai` hosted** (EU or not), and is there a separate EU or regional endpoint?
- [ ] **Data terms for paid API use:** is training on requests off by default? Is **zero data retention**
      available, how is it enabled (per workspace? by request?), and what does it cost? Which
      sub-processors? What does the **Experiment** plan do differently?
- [ ] **Rate-limit tiers:** how a workspace moves between them, and what "per model, tokens per minute" means
      in practice at the Large tier (the **API > Rate limits** page lists yours).
- [ ] **The console's own Privacy pages** (the sidebar has one under API and one under Vibe): read the **API** one and
      record exactly what each setting says and its current state on this account (any training, logging or
      retention toggle). That page is the most direct answer to "what happens to a transcript".
- [ ] **API key format** (any prefix or fixed length?). The Mac key-shape check depends on it.
- [ ] Whether the console has **spend limits** and per-key limits.

Until these are recorded, product copy says "a European provider option" and nothing more
(design doc §6.3).

## D. Quality run: start now through any-llm, confirm natively later

Phase 1 (the native code) does not exist yet, but **the model is the same**, so the quality measurement
need not wait. Through any-llm it measures the model; the native route only adds the SDK path.

Method: exactly the Dec 2026 default records (`docs/research/chatgpt-gpt-6-1-terra-2026-12.md` §Method):
`experiments/chatgpt-default/{run.sh,measure.py,stability.py}` pattern. Copy that folder's `run.sh` to
`experiments/mistral-default/run.sh` and change two things: the command line becomes
`BRISTLENOSE_ANYLLM_MODEL=mistral:<model> $PY analyze transcripts-raw --llm any-llm -p ms-$name`, and drop
the `CG_EFFORT` and `run.py` patch (Mistral's thinking-off is already sent by any-llm). Keep `CG_DIR`-style
gitignored runs, a **copy** of each transcripts folder per run, and `/usr/bin/time -p`.

- [ ] **Studies:** all ten FOSSDA interviews (the cohort corpus); FOSSDA s3 alone; `talismanic-fresh`
      (three UX sessions); `escuela-gastronomica` (Spanish, two short sessions: Mistral's multilingual
      behaviour is one thing a European buyer cares about).
- [ ] **Models:** the Large id from A.1, then Small once as the control. Add the newest Large or Medium
      that A.1 shows, plus Magistral only if B shows structured output works.
- [ ] **References:** reuse the Dec 2026 rows for the current Claude and ChatGPT defaults rather than rerun,
      **provided no prompt or `bristlenose/stages` commit has landed since**
      (`git log --since=2026-12-05 -- bristlenose/llm/prompts bristlenose/stages`). If one has, rerun Claude's
      defaults on the same studies, so both sides see the same prompt.
- [ ] **Measure:** `python experiments/<x>/measure.py <runs> <run>...` for cost, wall-clock, quotes,
      **quote text word for word**, share of participant words quoted, themes; plus `llm-calls.jsonl` for
      retries, 429s, replies cut at the cap, validation failures and salvaged quotes.
- [ ] **Timecode-in-turn:** the October "tc ok" (the quote's timecode lands in the turn that holds its first
      words) came from a private harness, and `experiments/quote-stability/timecode_audit.py` measures a
      different defect (minutes read as hours). **Write a short scorer for the October definition** (this is the
      one new script in the spike) and run it on the Mistral and Sonnet runs alike. Large was 80% against
      Sonnet's 93-94% [W]; this is the number most likely to settle the default.
- [ ] **Stability:** the quote-stability pass, four runs each on FOSSDA s1, s4, s9, s10
      (`experiments/quote-stability/`), to get Mistral's own run-to-run noise.
- [ ] **AutoCode calibration:** run AutoCode with Nielsen's heuristics on the FOSSDA quotes (a framework that does
      not fit oral history). Record how many quotes get a tag above 0.3. Sonnet excludes all [W].
- [ ] **Invented screens** on the interview-only studies (the right number is 0).
- [ ] **Spend:** the console usage page after each batch, against the estimate from `llm-calls.jsonl`.
      Large and Small were never split in October [W].

**Stop if** Large is again clearly below Sonnet on timecode-in-turn and quote count with the same pattern as
October: record it and skip stability, rather than spending on a conclusion already known.

## E. Native confirmation (after Phase 1 exists; about €1)

- [ ] Rerun the same Large run natively and confirm the numbers match §D within run-to-run noise (so the
      any-llm result carries over). `scripts/check-providers-live.py --provider mistral` for the six-stage live
      check.

## F. Free-plan and first-run experience (15 minutes)

- [ ] With key (a) (if still unfunded): what does `bristlenose configure any-llm` print today? (The Oct record
      says it says "Not valid" for a 429.) This is the "before" for the configure path.
- [ ] With the funded key: `bristlenose configure any-llm`, then a one-interview run. Note every message
      a researcher would read.

## G. Next-day checks

- [ ] The console usage page: does it list `mistral-large-latest` or the resolved snapshot? Does the
      euro figure match your token-times-price estimate?
- [ ] Any email from Mistral about the account, the plan or the limits.

## What each result settles

| Result | Settles |
|---|---|
| A.3, A.4, B | Decision 1 (SDK); the request body Phase 1 builds; whether a `json_object` fallback is needed |
| A.0, A.1 (probe 200 or not), A.6, B headers | The §4.2 rule: is the free-plan wall visible to Settings; the exact header; classifier fixtures |
| A.5, A.7, A.8 | Truncation, `model_length` and content-block handling in `_analyze_mistral` |
| A.4 `reasoning_effort` | Whether we send anything for thinking |
| C | Pricing rows, retirement list, residency and retention terms, key shape, privacy-page and consent wording |
| D, E | Decision 3 (default model); the exit criteria thresholds; whether "in testing" is still the right label |
| F | The configure-path fix |

## Results template (for `docs/research/mistral-2026-12.md`)

Outcome (one paragraph, the recommendation). Why we looked. Method (studies, runs, the commit they started at,
the any-llm and SDK versions). Prices and limits table (with page URLs and read dates). Results tables in the
shape of the ChatGPT record, with the Sonnet 4.6 and gpt-6.1-terra rows alongside. Error and header captures (redacted). What did
not match the design doc (each one a doc edit). Open follow-ups. Estimated spend.

**Never in the record:** keys, transcript text, raw reply or error bodies, the private October logs.
