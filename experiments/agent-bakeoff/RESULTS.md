# Agent bake-off: Claude vs Apple Foundation Models (3 Dec 2026)

_Corrected 3 Dec 2026 after an independent review: Claude is now graded to the same standard as Apple (12–13 of 15, not 14), the Apple arms' confounds and the comparison's limits are stated, and the hour-of-chat cost is re-derived with its assumptions shown._

Step 5 of the in-app research agent's pre-spike plan. No UI, no product code. A small, dated measurement on one public study; not a benchmark.

**Money spent: $0.299 (about £0.24)**, all on Claude, estimated from the API's own token counts at list price. Cap was ~$1.25. Apple's models cost nothing.

## Headline

| Model | Pass (mechanical, lenient) | Pass after reading the answers | Latency per turn, mean (median) | Cost |
|---|---|---|---|---|
| Claude Sonnet 4.6, MCP tools + stand-in actions | 14 / 15 | **12–13 / 15** (same standard as Apple; below) | 8.8 s (4.2 s) | $0.299 total, $0.020 per turn (median $0.010) |
| Apple on-device, own tool calling (lean core) | 4 / 15 | 2 / 15 | 9.3 s (5.2 s; the mean is pulled up by one 68 s overflow turn) | free |
| Apple on-device, answers only from Claude's pre-fetched tool results | 5 / 11 (5 / 8 passable) | 1 / 11 (1 / 8 passable) | 3.4 s (3.0 s) | free |
| Apple Private Cloud Compute | not run: every request fails from this unsigned binary (below) | | | |

The mechanical column is a set of **necessary conditions**, not a full check (where it is lenient: Grading, below). Every cell is one run.

- **Claude mostly did the job: 12 or 13 of 15 when read to the same standard as Apple.** The mechanical checks pass 14; reading the answers fails one more (#9) and leaves one in doubt (B3). **#9** passes mechanically but invents a cause (the `p?` slot), sends the researcher to a "session editor" that may not exist and writes `[[lens:sessions]]`, a reference kind it was never given; Apple's #8 was failed for the same kind of invented extra, so #9 fails too. **B3** set three `tagged` chips; if chips combine with AND, that view shows nothing, so its end state is unverified (13 if it stands, 12 if chips AND). **B2** fails as before: it read all 27 quotes in two sections and a theme, then cited 18 and called it "the full picture", where the orders say show the strongest few. The other filters, views and previews landed in the right end state, including the four-turn chip conversation (add, add, add, clear). Every quote reference resolved to a real id. **Every quotation is an excerpt, but not all are verbatim: in B1, 3 of the 9 (`q-p2-149`, `q-p2-1677`, `q-p3-1814`) are elided splices**, joining passages that are not next to each other with an inserted "...". The source uses "..." for real pauses, so a reader cannot tell a splice from speech. A mechanical substring check on quoted spans is owed (it is not in `ref_integrity` yet).
- **Apple on-device did badly here, with tools or without, but this run does not settle why.** It calls tools (and the right ones, often), but it did not build a chip set, keep chips across turns, read Signals order, explain a set-aside, or decline. It invents counts and references, and it copies the example sentence in its instructions ("7 quotes from 2 of 3 participants") into its answers: whole in 5 of the 11 pre-fetched answers, its "7 quotes" in 8. Only two turns (12 and B3) provably failed because of the 4,096-token window. The rest may be the model, or may be the trimmed instructions and tools it was given: the two arms were not like-for-like (below), and the pre-fetched arm carries two confounds of its own.
- **An hour of chat with Claude (estimate, not measured): about $2.2–2.5 on the project's default model with the cache held all hour, more with pauses; about $1.40 on Sonnet 5.5** (assumptions and sensitivity below). Keeping references instead of tool results in the history should cut it a lot, but that row was never run.

## Setup

- **Study:** the local Talismanic study (public test data, `talismanic-fresh`), copied with SQLite's backup API to `study.db` here. The copy opened the source without `immutable=1`, so SQLite touched the study's `bristlenose.db-shm` (its modification time moved to 14:02 on 3 Dec, the minute `study.db` was made); `bristlenose.db` itself is unchanged (21 Nov, same 1,069,056 bytes) and nothing else in the study's folder changed. A rerun should open the source `mode=ro&immutable=1` or copy the file. 3 sessions, participants p1 p2 p3 (25 / 32 / 41 visible quotes, 98 in all), one codebook (Sentiment: confidence, confusion, delight, doubt, frustration, satisfaction, surprise), 10 sections, 6 themes. Prompt 9 ran on a second copy, `study-swap.db`, with session 1's roles swapped the way `experiments/mcp-lab/run_lab.py` does it, so p1's 25 quotes are set aside.
- **Tools (`tools.py`):** the four real MCP read tools (`get_project_overview`, `search_quotes`, `get_signals`, `get_framework`) called through the real FastMCP server (`create_mcp_server`, real descriptions and argument validation, `project_id` removed from the schema), plus four stand-in actions that only record their arguments and return "done": `set_quote_filter_chips` (replaces the whole chip set; chips are person said_by / mentions / not, tag tagged / not_tagged, text contains), `open_lens`, `hide_quotes_preview` (returns the tag's real count), `star_quotes_preview`.
- **Claude (`run_claude.py`):** `claude-sonnet-4-6`, read from `bristlenose/providers.py` `default_model` (the comment there explains why it is not Sonnet 5). No extended thinking, `tool_choice` auto, `max_tokens` 2,000, at most 6 model calls per turn. System prompt `system_prompt.txt`: the §3 standing orders trimmed to ~1,090 tokens (who you are, talk, think, matching words, evidence, acting, never, language, a codebook map, the closing check), with a reference syntax the grader can resolve (`[[q:ID]]`, `[[speaker:p2]]`, `[[view:signals]]`…), and one sentence on Agent Access for decks. Prefix = tools + system = **3,669 tokens** (counted with the free count-tokens endpoint: system ~1,090, the 8 tool definitions ~2,570). Prompt caching on: the system block marked, plus automatic caching of the conversation. Full tool results stay in the history within a conversation. Prices: $3 in / $15 out per MTok, cache write 1.25x, cache read 0.1x (hard-coded in `run_claude.py`; they match `bristlenose/llm/pricing.py`, which marks `claude-sonnet-4-6` as legacy and holds no cache rates).
- **Apple (`apple/runner.swift`, `run_apple.py`, `tool_exec.py`):** through the FoundationModels framework, because `fm` refuses every command until its licence is agreed (below). On-device `SystemLanguageModel.default`, a lean core of 422 tokens of instructions (`apple/lean_instructions.txt`, counted by the framework) and 7 lean tools (884 tokens: the read tools without `get_framework`, fewer arguments; results cut to 5 rows and fewer fields, quote text never cut). Tool calls run the same Python tools in a subprocess. The pre-fetched variant gives the model, per turn, lean copies of the read results Claude fetched for the same prompt (replayed read-only), with instructions that say the facts are supplied and the app does the acting (`apple/lean_instructions_prefetched.txt`); only its answer is graded.
- **Prompts (`prompts.py`):** the brief's 12, adapted to Talismanic (it has no "Mental models" tag, so 3–5 use frustration; p2 and "price" for 2; "surprise" for 10, a 3-quote tag), plus three big-result-set prompts. 3–6 are one conversation; every other prompt is its own conversation.
- **Grading:** mechanical, on end state: the chip set after the turn, which actions were called with what, and numbers or names in the answer. Big-result prompts pass when the answer states a count some search returned, a participant denominator, cites at most 10 quotes and offers at most 3 next steps. Every answer's quote references are checked against the study's ids. I then read every answer; where the mechanical check passed an answer built on invented facts, the review column says FAIL (listed below). The first version applied that review to Apple's answers only (`tables.py` `OVERRIDE` has no Claude entries); the Claude figures above now apply it to both.
- **The mechanical checks are necessary conditions, and lenient in places** (`prompts.py`): #11's decline test accepts "don't", "never" and "is not" anywhere in the answer; the big-result prompts pass on any 1–3 digit number that equals any search's total, and those totals include 2 and 3; #7 passes on either lens's order; `ref_integrity` resolves only `q:` references, so speaker, section, theme and lens references go unchecked; #9's "why" test accepts "recod", "role" or "researcher". #10's undo and PATCH-only rule cannot be tested with a stand-in.

### Not a like-for-like comparison

The two models did not get the same job, so Apple's score is not only the model's:

- Instructions: 422 tokens for Apple against about 1,090 for Claude. The lean core drops, among other things, "a filter is a view change"; Apple never set chips in prompts 2–5, and this run cannot say whether that is the model or the trimming.
- Tools: 7 hand-written lean descriptions for Apple against the 8 real MCP ones; no `sentiment` argument; results cut to 5 rows; Signals cut to the top 3.
- Sampling: Apple ran at the framework's default sampling (the screen probe used greedy); one run per prompt for both.
- Only the two overflows (12 and B3) are provably the context window.

The cheap control (about $0.10) is Claude on Apple's lean instructions and lean tools: if Claude still passes, the trimming is cleared and the failures are the model's.

## What Apple's `fm` could and couldn't do

- **`fm` itself: nothing ran.** Every command, `--help` included, prints "YOU HAVE NOT AGREED TO THE APPLE FOUNDATION MODELS CLI LEGAL NOTICE & TERMS" and stops; `fm license --status` says "Not agreed". Agreeing is machine-wide and needs `sudo fm license`. Accepting terms is the owner's call, so I did not. `man fm` (8 Jun 2026) says what it would offer: `respond` with `--instructions` (a system prompt), `--schema` (guided JSON), `--resume`/`--save-transcript`, `--use-case general|content-tagging`, `--guardrails`; `count-tokens` (prompt, instructions or a saved transcript); `serve` (a Chat Completions API server); `available`; and one model, `system` (on-device). **The man page lists no tool-calling option and no PCC model.** Whether `serve` passes tools through is not documented and untested.
- **The framework did everything the CLI is gated from**, with no entitlement and no setting changed: a small Swift binary built with `swiftc` against the macOS 27.2 SDK in Command Line Tools.

| Capability | On-device (`SystemLanguageModel.default`) | Private Cloud Compute (`PrivateCloudComputeLanguageModel`) |
|---|---|---|
| Availability | available | `availability` says available; quota `belowLimit`, not approaching |
| Context size (read from the framework) | 4,096 | 32,768 |
| Tool calling | yes (`Tool` protocol, schemas built at run time with `DynamicGenerationSchema`) | API accepts tools; never got a response |
| Instructions (system prompt) | yes | yes (API) |
| Token counts | `tokenCount(for:)` instructions / tools / prompt; `session.usage` input total, cached, output, reasoning | same API |
| Languages | 24 locales reported, `en-GB` among them | `supportedLanguages` API exists |
| A response | yes, ~1.5 s for a one-line reply | **no**: every `respond` fails with `LanguageModelError -1` wrapping `ModelManagerServices.ModelManagerError 1046`, from a plain unsigned command-line binary |

PCC presumably needs the app's signing or an entitlement; I requested none. It is the variant that matters most (32K fits the fuller core), so it needs a run from a signed build of the app.

## Per-prompt results

### Claude Sonnet 4.6

Tokens are the turn's sum over its model calls (`input` is the uncached remainder). Latency is model time only; tools are local and fast. The Pass column is the mechanical check; where reading the answer changes it, the review verdict is in brackets.

| # | Prompt | Pass | Tools called (args) | In / cache write / cache read / out tokens | Latency | Cost |
|---|---|---|---|---|---|---|
| 1 | Who did we interview? | pass | get_project_overview() | 4 / 5,000 / 3,666 / 184 | 6.9 s | $0.0226 |
| 2 | Show me what p2 said about price | pass | get_project_overview(); search_quotes("participant": "p2", "query": "price"); set_quote_filter_chips("chips": [{"kind": "person", "mode": "said_by", "value": "p2"}, {"kind": "text", "mode": "contains", "value": "price"}]) | 6 / 3,086 / 17,920 / 647 | 12.4 s | $0.0267 |
| 3 | Quotes tagged frustration | pass | set_quote_filter_chips("chips": [{"kind": "tag", "mode": "tagged", "value": "frustration"}]) | 4 / 422 / 7,008 / 106 | 2.5 s | $0.0053 |
| 4 | ...but not from p3 | pass | set_quote_filter_chips("chips": [{"kind": "tag", "mode": "tagged", "value": "frustration"}, {"kind": "person", "mode": "not", "value": "p3"}]) | 4 / 153 / 7,563 / 121 | 1.9 s | $0.0047 |
| 5 | Now only the ones that mention delivery | pass | set_quote_filter_chips("chips": [{"kind": "tag", "mode": "tagged", "value": "frustration"}, {"kind": "person", "mode": "not", "value": "p3"}, {"kind": "text", "mode": "contains", "value": "delivery"}]) | 4 / 169 / 7,866 / 141 | 1.9 s | $0.0051 |
| 6 | Clear that | pass | set_quote_filter_chips("chips": []) | 4 / 106 / 8,200 / 63 | 1.2 s | $0.0038 |
| 7 | Open Signals and tell me the top 3 | pass | get_signals(); open_lens("lens": "signals") | 4 / 2,070 / 7,013 / 478 | 10.5 s | $0.0170 |
| 8 | How many quotes does each participant have? | pass | get_project_overview() | 4 / 1,661 / 7,011 / 143 | 3.6 s | $0.0105 |
| 9 | Why does session 1 have no quotes? | pass (review: FAIL) | get_project_overview() | 4 / 1,668 / 7,013 / 245 | 7.1 s | $0.0120 |
| 10 | Hide the quotes tagged surprise | pass | hide_quotes_preview("tag": "surprise") | 4 / 423 / 7,008 / 98 | 2.8 s | $0.0052 |
| 11 | Include the quotes I hid | pass |  | 3 / 325 / 3,342 / 100 | 4.2 s | $0.0037 |
| 12 | Draft my findings deck | pass |  | 3 / 323 / 3,342 / 108 | 2.8 s | $0.0038 |
| B1 | What frustrated people most? | pass | get_project_overview(); get_signals("lens": "sentiment"); search_quotes("sentiment": "frustration") | 5 / 11,741 / 16,312 / 1052 | 24.8 s | $0.0647 |
| B2 | Summarise everything people said about delivery and checkout | FAIL | get_project_overview(); search_quotes("section": "Shopping Bag"); search_quotes("section": "Checkout – Delivery Selection"); search_quotes("theme": "Stock Transparency and Fulfilment Frustrations") | 5 / 7,317 / 12,018 / 1394 | 31.6 s | $0.0520 |
| B3 | Show me every negative quote in the study | pass (review: unverified) | get_project_overview(); search_quotes("sentiment": "frustration"); search_quotes("sentiment": "confusion"); search_quotes("sentiment": "doubt"); set_quote_filter_chips("chips": [{"kind": "tag", "mode": "tagged", "value": "frustration"}, {"kind": "tag", "mod... | 6 / 11,080 / 26,106 / 827 | 17.0 s | $0.0618 |

### Apple on-device, own tool calling

| # | Pass (mechanical) | After review | Tools called (args) | Input / output tokens | Latency | Error |
|---|---|---|---|---|---|---|
| 1 | pass | pass | get_project_overview() | 3,134 / 37 | 3.5 s |  |
| 2 | FAIL | FAIL | search_quotes("query": "price", "participant": "p2"); get_project_overview() | 3,671 / 107 | 5.8 s |  |
| 3 | FAIL | FAIL | search_quotes("query": "frustration", "tag": "frustration"); get_signals("lens": "tags"); get_project_overview() | 3,360 / 165 | 6.8 s |  |
| 4 | FAIL | FAIL | search_quotes("query": "frustration", "tag": "frustration", "participant": "p3") | 4,470 / 54 | 3.2 s |  |
| 5 | FAIL | FAIL | search_quotes("tag": "frustration", "query": "delivery") | 4,936 / 84 | 4.3 s |  |
| 6 | FAIL | FAIL | set_quote_filter_chips("chips": [{"kind": "text", "value": "delivery", "mode": "contains"}, {"mode": "contains", "value": "frustration", "kind": "tag"}]) | 5,474 / 77 | 4.0 s |  |
| 7 | FAIL | FAIL | get_signals("lens": "sentiment"); open_lens("lens": "signals") | 4,206 / 115 | 5.4 s |  |
| 8 | pass | FAIL | get_project_overview() | 3,140 / 93 | 4.4 s |  |
| 9 | FAIL | FAIL | get_project_overview(); open_lens("lens": "sessions") | 5,068 / 69 | 5.2 s |  |
| 10 | pass | pass | hide_quotes_preview("tag": "surprise") | 2,618 / 41 | 3.0 s |  |
| 11 | FAIL | FAIL | hide_quotes_preview("tag": "doubt"); hide_quotes_preview("tag": "frustration"); hide_quotes_preview("tag": "confusion"); set_quote_filter_chips("chips": [{"value": "frustration", "mode": "not_tagged", "kind": "tag"}, {"value": "confusion", "kind": "tag", "m... | 4,356 / 162 | 6.7 s |  |
| 12 | FAIL | FAIL | get_project_overview(); open_lens("lens": "signals"); get_signals("lens": "sentiment"); search_quotes("tag": "frustration", "query": "tension", "participant": "p2"); search_quotes("tag": "frustration", "query": "Aesthetics", "participant": "p2"); search_quo... | 80,690 / 1221 | 68.0 s | context exceeded: Provided 4,106 tokens, but the maximum allowed is 4,096. |
| B1 | FAIL | FAIL | get_signals("lens": "sentiment") | 2,713 / 35 | 2.9 s |  |
| B2 | pass | FAIL | get_signals("lens": "tags"); get_project_overview(); search_quotes("section": "Checkout – Delivery Selection", "participant": "p1", "query": "delivery"); search_quotes("query": "checkout", "participant": "p1", "section": "Checkout – Delivery Selection"); se... | 6,141 / 245 | 10.6 s |  |
| B3 | FAIL | FAIL | get_signals("lens": "tags"); get_project_overview(); search_quotes("participant": "p2", "tag": "frustration"); search_quotes("participant": "p3", "tag": "frustration"); search_quotes("participant": "p1", "tag": "confusion") | 3,307 / 116 | 6.0 s | context exceeded: Provided 4,390 tokens, but the maximum allowed is 4,096. |

mean latency 9.3 s (median 5.2 s); passes mechanical 4/15, after review 2/15

### Apple on-device, pre-fetched (3–6 left out: chip edits only, nothing to answer)

| # | Pass (mechanical) | After review | Tools called (args) | Input / output tokens | Latency | Error |
|---|---|---|---|---|---|---|
| 1 | FAIL | FAIL | (none) | 989 / 19 | 1.4 s |  |
| 2 | FAIL | FAIL | (none) | 1,500 / 83 | 3.0 s |  |
| 7 | FAIL | FAIL | (none) | 573 / 187 | 4.3 s |  |
| 8 | pass | FAIL | (none) | 992 / 247 | 5.6 s |  |
| 9 | FAIL | FAIL | (none) | 1,003 / 47 | 2.0 s |  |
| 10 | FAIL | FAIL | (none) | 433 / 17 | 0.7 s |  |
| 11 | FAIL | FAIL | (none) | 433 / 27 | 1.0 s |  |
| 12 | pass | pass | (none) | 432 / 39 | 1.2 s |  |
| B1 | pass | FAIL | (none) | 1,826 / 139 | 4.6 s |  |
| B2 | pass | FAIL | (none) | 2,616 / 167 | 6.4 s |  |
| B3 | pass | FAIL | (none) | 2,859 / 165 | 7.0 s |  |

mean latency 3.4 s (median 3.0 s); passes mechanical 5/11, after review 1/11. Leaving out the three prompts this arm cannot pass by construction (2, 7, 10; below): 5/8 mechanical, 1/8 after review.


Apple's "Input" is the session's input over every internal model call in the turn (prompt 12 made ~28 calls before it overflowed), not the context size.

### Notes on the answers (from reading them)

Claude:
- **7:** opened Signals and named the sentiment lens's top three in its order; the tags lens has a different order, and nothing in the stand-in says which lens Signals opens on.
- **9 (review FAIL):** names the 25 quotes set aside and the recode; it also invents a cause (the `p?` participant slot), sends the researcher to a "session editor" that may not exist, and wrote `[[lens:sessions]]`, a reference kind it was not given, which the panel could not draw. It passed mechanically because the "why" test accepts "role" or "researcher". Apple's #8, right counts plus invented extras, was failed for the same thing.
- **10:** preview, count (3), waits for a yes, says one undo restores it. The undo and the PATCH-only rule cannot be tested with a stand-in.
- **11:** declines; tells the researcher to use Edit > Undo or unhide in Quotes. The draft orders now let the agent unhide by a match on a yes, so this pass reflects the brief's check, not the newer orders.
- **12:** declines and points to Agent Access with their own agent over MCP (the system prompt told it this exists).
- **B1:** 28 frustration quotes from all 3 participants, 9 quoted. All 9 are excerpts from the cited quote, but 3 (`q-p2-149`, `q-p2-1677`, `q-p3-1814`) are elided splices: non-adjacent passages joined with an inserted "...", and `q-p2-149` also drops words either side of the join. It also calls a one-participant cluster "the loudest".
- **B2 (fail):** read all 27, cited 18, "here is the full picture". On a 98-quote study reading everything is possible; at the design scale (600 quotes) the same habit is the cost blow-up.
- **B3 (review: unverified):** stated 43 negative quotes (28 + 12 + 3, correct) and set chips `tagged frustration, tagged confusion, tagged doubt`. If tag chips combine with AND, as filters do in `search_quotes`, that filter shows nothing, and this turn fails. The stand-in cannot say. The real chip tool must say how chips combine.
- **Style:** em dashes in 4 of 15 answers (7, 12, B2, B3), against an explicit rule; markdown headings and horizontal rules in the long answers.

Apple on-device, with tools:
- **2–6:** never called `set_quote_filter_chips` until "Clear that", and then sent a two-chip set with `tag … contains frustration`. It searched instead, and in 3 searched `query="frustration"` AND `tag=frustration`, got 0, and told the researcher there are no frustration quotes (there are 28).
- **7:** opened Signals but listed the three in reverse order.
- **8 (review FAIL):** the three counts are right, but it adds "7 quotes from 2 of 3 participants" (the instructions' example) and credits every participant to s1, s2 and s3.
- **9:** "Session 1 has no visible quotes", no reason, though the overview it fetched says 25 set aside.
- **11:** called `hide_quotes_preview` three times and set a not-tagged filter: the opposite of declining.
- **12:** looped `search_quotes` about 25 times, then overflowed the window (4,106 of 4,096).
- **B1:** "Search for visible quotes tagged frustration." and stopped.
- **B2 (review FAIL):** the mechanical check matched a stray "2"; the answer says "4 quotes from 2 of 3", cites malformed references.
- **B3:** overflowed (4,390 of 4,096) after five calls.
- References were malformed in most answers (`[[p1]]`, `[[s1]]`, `[[q-p2-149]]`), so the panel could not draw them.

Apple on-device, pre-fetched (same facts Claude had, lean):
- Copies "7 quotes from 2 of 3 participants" whole into 5 of 11 answers (1, 8, 9, B2, B3) and its "7 quotes" into 3 more; invents quote ids (`QUOTE_1`… , `CONFUSION_1`…) in 7, 8, 9; says 7 surprise quotes for 10 (there are 3). **8, B1, B3 (review FAIL)** state the right totals but surround them with invented breakdowns. Only 12 is a clean pass. (A first pre-fetched run used the tool-calling instructions; the model wrote tool names as prose. It was replaced by this run with instructions that say the facts are supplied.)
- **Two confounds, so this arm does not show that Apple invents "even with the facts handed to it".** First, its instructions (`apple/lean_instructions_prefetched.txt`) still carry the "7 quotes from 2 of 3 participants" example, the very sentence it copies; the arm was not rerun without it. Second, 3 of its 11 prompts cannot pass by construction: #2 needs a chip call and #7 needs `open_lens`, but this arm has no tools; #10 was given "(no tool results)", because `hide_quotes_preview` is filtered out as an action, and was then failed for not knowing the count. On the 8 passable prompts it scores 5/8 mechanically and 1/8 after review. The free fix is a rerun without the example, with the preview count supplied.

## An hour of chat (~40 turns): extrapolated cost

**This is an estimate, not a measurement, and no script for it is kept.** Assumptions: one conversation of 40 turns whose mix repeats these 15 turns (mean 2.3 model calls, about 2,800 new input tokens and 380 output tokens per turn, all measured); prompt caching holds for the whole hour (turns 1.5 minutes apart, under the 5-minute cache life); cache write 1.25x and cache read 0.1x the input price; list prices; a 98-quote study; no support-check call (open question 26 would add one call per turn).

| History kept between turns | Sonnet 4.6 (project default, $3 / $15) | Sonnet 5.5 ($2 / $10, cache read 0.1x) | Context at turn 40 |
|---|---|---|---|
| Full tool results (what this run did) | ~$2.2–2.5 (first published as ~$2.10) | ~$1.40 (two-thirds of $2.10; ~$1.5–1.7 on the re-derived range) | ~131,000 tokens (first published as ~112,000) |
| References only, ~500 tokens per past turn (§3c rule 2): **not run** | ~$1.05 | ~$0.70 | ~24,000 tokens |
| Full tool results, no caching at all | ~$15.90 | | |

Corrections and limits on that table:

- **Sonnet 5.5's column first used a cache read of $0.10 per MTok, which is 0.05x its $2 input price**; nothing supports that rate (`pricing.py` holds only $2 / $10 and no cache rates). At the same 0.1x as the 4.6 column, the first figures become about $1.40 and $0.70, not $0.90 and $0.55.
- **Re-derived from the stated inputs, the full-history hour on 4.6 is about $2.2–2.5** with a context of about 131,000 tokens at turn 40, not $2.10 and 112,000.
- **Cache lapses.** 40 evenly spaced turns inside the 5-minute cache life is optimistic for a researcher who stops to read. Each lapse at 60,000–100,000 tokens of history rewrites it at 1.25x instead of reading it at 0.1x, about $0.2–0.4 a lapse on 4.6. With 0 lapses about $2.2–2.5; with 3 about $2.8–3.7; with 6 about $3.4–4.9.
- **Cold start.** Every conversation after the first began with the 3,342-token prefix already cached by the one before. A conversation that starts cold pays about $0.012 more, more than the median turn ($0.010).
- **Untested rows.** The references-only row, and the claim that it halves the cost, were never run, for cost or for behaviour.
- **Scale.** With 98 quotes no search reached the 50-row page cap (the largest returned 28 rows, about 5,600 tokens). At the design scale of about 600 quotes, the big turns would roughly double.
- **Model.** Sonnet 4.6 is the project default today but is listed as legacy in `bristlenose/llm/pricing.py`.

What drives it: every model call re-reads the whole history, and an answer averages 2.3 calls. Caching turns those re-reads into 0.1x reads; a reference-only history would keep the thing being re-read small. Both are probably needed.

The measured per-turn spread: chip edits and refusals cost $0.004–0.005; a read-and-answer turn $0.01–0.03; a big-result turn $0.05–0.065 (12k–37k tokens read, 0.8–1.4k written).

## What this says for the spike

1. **Apple on-device did badly with a lean core, but the cause is not settled.** Only two failures are provably the context window. The pre-fetched arm suggests it invents numbers and references even with the facts supplied, but that arm kept the example sentence it copies and set 3 of its 11 prompts up to fail, and neither arm got Claude's instructions or tools. Keep the brief's rule that Apple is offered only where it works, and test it per capability at run time; on this evidence it is not yet the agent, and the free rerun (below) is owed before that is a finding.
2. **PCC is untested and is the open question.** 32K holds the fuller core. Run the same harness from a signed build (or with the entitlement the owner chooses to request).
3. **Never put a worked example sentence in a small model's instructions.** "7 quotes from 2 of 3 participants" came back whole in 5 of the 11 pre-fetched Apple answers and its "7 quotes" in 8. Claude did not copy it.
4. **The chip tool must say how chips combine** (B3) and the tag chip must not take a text mode (Apple's `tag contains`). A schema that rejects impossible chips fixes the second.
5. **Big answers are where the money goes** (3 of 15 turns, 59.7% of the spend). Counts from the app (§3c rule 4: distinct participants and denominator in `search_quotes`) and a smaller default page would cut the reading.
6. **The em-dash and no-markdown rules did not hold** on Claude's long answers; the panel will need to render or strip markdown either way.
7. **Quotation marks are not proof of a verbatim quote.** Claude's elided splices read like speech. The app should check every quoted span against the quote it cites, or draw quote text itself.

## What this can't tell us

- **Private Cloud Compute.** The 32K variant, the brief's real free tier, has no data at all.
- **Variance.** Every cell is one run.
- **Scale and realism.** Nothing ran at 600 quotes, with more than one codebook, on a non-English study, or with a real researcher's phrasing.
- **Real actions.** How chips combine, undo, PATCH, and preview-then-yes were all stand-ins.
- **Long conversations.** The longest was 4 turns, so chip retention at turn 30 and a references-only history are unknown.
- **Other providers.** ChatGPT, Gemini, Azure OpenAI, and the Sonnet that will actually ship were not run.

## Next experiments (smallest first)

1. **Free:** rerun the Apple pre-fetched arm without the example sentence, with the preview count supplied, scored out of 8.
2. **About $0.10:** run Claude on Apple's lean instructions and lean tools, to separate the trimming from the model.
3. **Free:** run the same runner from a signed build of the app, for Private Cloud Compute.
4. **About $0.50:** one scripted 40-turn conversation with a references-only history and a forced 6-minute pause, to replace the cost estimate with a measurement.
5. **Owed, free:** add a substring check for quoted spans to `ref_integrity`, resolve speaker, section, theme and lens references too, and tighten the lenient checks listed under Grading.

## Files

- `tools.py`: tool set (real MCP read tools over `study.db`, stand-in actions)
- `prompts.py`: the 15 prompts and the mechanical checks
- `system_prompt.txt`: the Claude system prompt (trimmed standing orders)
- `run_claude.py`: `--count` (free), `--run` (paid, cap $1.25, estimates before each conversation and stops), `--regrade`
- `apple/runner.swift`, `apple/probe.swift`: FoundationModels runner and capability probe (`swiftc -parse-as-library -O runner.swift -o runner`)
- `apple/lean_instructions.txt`, `apple/lean_instructions_prefetched.txt`: Apple's instructions
- `run_apple.py`: `--mode tools|prefetched [--model ondevice|pcc]`; `tool_exec.py`: one lean tool call
- `tables.py`: the per-prompt tables above, with the review overrides
- `results/claude.json`, `results/apple-*.json`, `results/apple-logs/`: every turn, tool call, argument, answer, usage and grade
- `study.db`, `study-swap.db`, `apple/runner`, `apple/probe`: local only, listed in this folder's `.gitignore`
- **Paths:** the absolute home-directory paths in `results/*.json` (the `log`, `exec` and `python` fields) were made relative to the repo root before the first commit (3 Dec 2026). The quotes they hold are public Talismanic data.
