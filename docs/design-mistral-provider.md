# Mistral as a built-in provider

Status: proposal, 12 Dec 2026. Nothing here is built. **Owner ruling, 12 Dec 2026: ship "in testing": exposed and marked on the CLI and in the SPA, built and usable in the Mac app for the owner's channels only, hidden by default in the App Store build, enabled there only by a deliberate `defaults write` (§6).** Mockup: [`mockups/mistral-settings-states.html`](mockups/mistral-settings-states.html).

Mistral already works as an inner provider of any-llm (`--llm any-llm`, `mistral:mistral-large-latest`; [design-any-llm.md](design-any-llm.md)): CLI only, behind the optional `bristlenose[any-llm]` extra, not in the Mac app. This makes it the seventh built-in provider (Claude, ChatGPT, Azure OpenAI, Gemini, Local, any-llm, then Mistral) and retires the any-llm route for Mistral only. any-llm keeps its other inner providers.

**Why (owner, 12 Dec 2026).** The owner is convinced Mistral is serious and that its models will improve, and expects it to be an important niche player: a European provider, with visible London presence, for researchers whose clients ask where the data goes. That is a reason to build it now and a reason not to oversell it: the only measured quality (Large, Oct 2026) is a step below Sonnet, and its EU residency and zero-retention terms are unverified [?]. Say "a European provider option" in product copy, never "private" or "sovereign", until the terms are read and recorded (CLAUDE.md: Bristlenose does not pitch itself as privacy-first, and the analysis is still an outbound call).

**Evidence marks.** **[W]** measured on the 23 Oct 2026 paid walk (`design-any-llm-models.md` §3.2). **[C file]** read from code. **[R]** verified by the 12 Dec 2026 web research (`mistralai/client-python` README, issue #279, PR #335, PyPI). **[?]** unverified: this cloud session could not reach mistral.ai, and the research found nothing on these. Every [?] is a spike item, not a fact.

## 1. Decisions

| # | Question | Recommendation | Settled by |
|---|---|---|---|
| 1 | SDK | **(a) the `openai` SDK with `base_url=https://api.mistral.ai/v1`.** No new dependency, already in the sidecar spec, the Ollama path works this way. Fall back to **(b) `mistralai`** if the spike shows a gap. | Spike |
| 2 | Id and name | `mistral` as the config value, "Mistral" in user text. No aliases. | Owner |
| 3 | Default model | Chosen from a measured native run on the FOSSDA interviews, as Gemini and ChatGPT were. Large unless measured otherwise (Small drops required fields on long output [W]). | Spike |
| 4 | Existing users | Migrate `anyllm` + `mistral:*` to `mistral`, and adopt the stored `anyllm_mistral` key so nobody re-enters it. | Owner (when "in testing" ends) |
| 5 | Release | **In testing (§6).** CLI and SPA expose Mistral, marked "in testing" in help and man page. The Mac app hides it behind a `BristlenoseFlags` key, default off in every build including the App Store's, switched on by `defaults write`. No Python hide-flag; no "beta" or "testing" word in the Mac app's own strings. | Owner ruling, 12 Dec 2026 (the Mac mechanism revised the same day, twice) |

Why (a) over (b): option (b) means a PyInstaller hiddenimport for the sidecar, a CVE-tracking cost on the Snap and Copr wheelhouses, and the `httpx2` quirk (§3.2). Why a spike first: Mistral's own SDK is the documented path, and OpenAI-compatibility on `json_schema`, error shapes and `finish_reason` is unverified [?].

## 2. Phases

**Phase 0, spike (on the owner's machine; half a day). The runnable plan is [`experiments/mistral-default/README.md`](../experiments/mistral-default/README.md).** One live structured-output call through both SDKs. Record, in `docs/research/mistral-<month>-2026.md`:

- Does `response_format: json_schema` with `strict` work through the `openai` SDK; what does a schema Mistral refuses return (compare DeepSeek's 400 and the `json_object` fallback, [W]).
- Which params are refused (`max_completion_tokens` vs `max_tokens`, `temperature`, `stream_options`, extra fields).
- `finish_reason` for truncation and for a content block; the `model_length` error shape.
- Whether `GET /v1/models` answers 200 for a free-plan key (decides §4.2).
- Whether the 429 header `x-ratelimit-limit-req-minute` reaches the exception, on each SDK.
- The default-model measurement reuses the walks' method (`design-any-llm-models.md` §1): three FOSSDA interviews (right screen count is 0) and the 18-minute UX session, Sonnet 4.6 run twice as the reference (its A-vs-B agreement, 90% and 85%, is the noise floor no model can beat), scored on faith, coverage overlap, timecode-in-turn and invented screens. Large's cost was never split from Small's, so measure it.
- Model list, context windows, structured-output support per model, verified prices, key format, retirement dates.
- Magistral (reasoning) models: is `content` a list of chunks rather than a string.

**Phase 1, Python core.** `providers.py` (`ProviderSpec`, `CredentialSpec`); `config.py` (`mistral_api_key`, aliases `BRISTLENOSE_MISTRAL_API_KEY` / `MISTRAL_API_KEY`, key-field map, `_populate_keys_from_keychain`); `llm/client.py` (`_analyze_mistral`, lazy import, timeout, our own retry loop, endpoint and key maps, dispatch); `llm/pricing.py`, `billing_hints.py`, `failure_classifier.py`, `telemetry.py`; `preflight/api_key.py` (`_validate_mistral`, `_SUPPORTED_PROVIDERS`); `doctor.py` and `doctor_fixes.py` (key row, host probe, `api_key_missing_mistral`, `api_key_invalid_mistral`); `cli.py` (`configure`, `use`, first-run guidance, and the "For Mistral, OpenRouter and others" hint at line 700, which becomes wrong); cohort baselines; `output_language.py`, `run_lifecycle.py`, `events.py`, `pipeline_view/catalogue.py` and its fixtures, `server/status_page.py`, `server/run_inspector.py`.

Phase 1 traps the walk review already paid for (`design-any-llm-models.md` §5):

- Log a provider error as status and message, never its body, and never the reply text at stage sites: a body can carry the transcript back (`58dc0deed`).
- Escape provider text in CLI warning lines (`markup=False` or `escape()`); `[name]` is eaten and a stray `[/b]` can crash a run after the paid calls (`f61c62c8a`).
- Salvage keeps a reply only when more quotes pass than fail, and is tested through the Mistral call path, not only the helper (`35fa67388`).
- Match a thinking refusal by its own words, never a model id (`663399814`); and never send `reasoning_effort="low"` (gotcha 3).
- A `.env` can outrank `use` and `configure`; `configure mistral` must name the overriding file, and walks pass `--llm` (`ac926c395`).
- A native `mistral` row starts "untested" in `pipeline_view/catalogue.py`: the catalogue rates a route, not a model.
- Free-tier key help says a paid top-up is needed: Mistral's free plan has no API quota [W].

**Phase 2, migration (when "in testing" ends, §6, not before: until then any-llm's Mistral route keeps working untouched).** A settings migration from `anyllm` + `mistral:*`, started with `scripts/new-migration.py`, held to `docs/design-schema-evolution.md`. Decide what `use mistral:<model>` does for anyone who typed it before.

**Phase 3, Mac app.** `LLMProvider.swift` (case, name, icon, default, models, links); `KeychainHelper.swift` (service name, env-var name, `sharedWithCLI`) with `tests/test_swift_python_contract.py` failing on disagreement; `LLMValidator.swift` (probe `GET api.mistral.ai/v1/models`, status mapping); `NetworkBlock.swift`, `BristlenoseShared.swift` (`cloudProviders`, key shape: Mistral keys have no distinctive prefix [?]); `PipelineRunner.swift` regexes; `LLMSettingsView`, `AIConsentView`, `ProviderProblem`, `FailureMessage`, `SidebarSubtitleText`, `EventLogReader`; the sidecar spec only under option (b). Reuse the existing key-only pane; invent no new UX (R114 gate).

**Phase 4, frontend, locales, links.** `SettingsModal.tsx` config-reference row; any new string in all 21 full locales (`check-locales.py --strict`); `provider-links.json` first, then `scripts/check-provider-links.py` and `tests/test_provider_links.py`; check the vendor-terms rule for "Mistral".

**Phase 5, tests.** `tests/test_mistral.py` modelled on `test_gemini.py`; extend `test_providers`, `test_provider_horror_scenarios`, `test_provider_resolution`, `test_credentials`, `test_doctor`, `test_preflight_api_key`, `test_llm_failure_classifier`; Swift `LLMProviderTests`, `LLMValidatorTests`, `ActiveProviderChoiceTests`, `ProviderNotSetUpTests`, `FailureCategory*`, `ModelUnavailable*`. Add Mistral to `scripts/test-providers-live.py` and `check-providers-live.py` (paid, opt-in). Prove each new test can fail. Add an AutoCode calibration check: with a framework that does not fit the data (Nielsen's heuristics on oral history), a well-calibrated model gives every quote 0.10-0.20 and excludes it, as Sonnet 4.6 and DeepSeek Flash did; Mistral Large proposed a tag at 0.3-0.7 for every quote [W]. Do not offer AutoCode on Mistral as equal until measured. Do not offer Small as a cheaper default: it dropped required fields on long output and the schema retry recovered 0 of 1 sessions [W].

**Phase 6, docs and packaging.** The privacy and terms edits below gate the *first release carrying the CLI exposure* (§6.3), not the end of testing. `README.md`, `INSTALL.md`, `SECURITY.md`, `ACKNOWLEDGEMENTS.md`, the man page, `llm/CLAUDE.md` and `gotchas.md`. Owed in the website repo: `docs-src/cli.md` and **all three** privacy and terms pages, because Mistral AI becomes a new recipient of transcripts (an EU company). `scripts/check-store-listing.py` for the App Store listing. Snap and Copr change only under option (b).

Release shape: a minor bump (it adds a capability). No push, tag or release is authorised by this document.

## 3. Gotchas to design around

### 3.1 From our own walks (first-hand)

1. **The free plan has no API quota [W].** A new Experiment account gets 429 `Rate limit exceeded`; only `x-ratelimit-limit-req-minute: 0` shows it is permanent. A one-off €10 prepaid top-up turned it on.
2. **Error shapes [W].** 401 `{"detail":"Invalid API Key"}`; 429 code `1300`; 403 `tier_not_allowed`, code `1910`.
3. **Never send `reasoning_effort="low"`.** Mistral maps every level except `auto`/`none` to `"high"`, so "low" switches thinking on (`llm/gotchas.md`). Send nothing, or `"none"` where the model accepts it, and verify per model [?].
4. **Limits are per model**, in tokens a minute (console ▸ API ▸ Limits), 20K to 5M [W]. A native 429 is therefore mostly a per-model throttle.
5. **The 38-minute shared pool with no `Retry-After` was measured through OpenRouter**, not native [W]. Do not assume it for a native key; do keep the short backoff budget (about 44 s) rather than waiting for a pool.
6. **Large has the weakest timecodes in the table [W].** Its timecode landed in the right speaker turn for 80% of quotes on FOSSDA (Sonnet 93-94%, every other finisher 83-99%). Large also extracted 35 quotes against Sonnet's 70-76, each about twice as long, at 81% overlap with Sonnet's coverage (noise floor 90%). Timecodes drive the deep-linked transcript pages, so the default-model run (§2, Phase 0) must score timecodes against `timecode_guard.py`, not only parseability.
6a. **Small drops required fields on long outputs** (`start_timecode`, `topic_label`; `screen_label` in one of four clustering calls) [W]. Large was clean. Salvage (`_validate_repairing`) applies, but the default must not be Small.
7. **Billing reports under the requested alias** (`mistral-large-latest`), not the snapshot it resolved to [W]. Cost accounting keys on the alias; a pinned snapshot may not match the console.
8. **Cost on the walk:** 72 requests, €0.13 [W]. Cheap to test; not a reason to skip the measured default.
9. **Experiment-plan requests may be used for training** [W]. Consent and privacy copy (owner-written).
10. **Out-of-credit 402 was not captured** [W]. The rule exists (`status=402` in `failure_classifier.py`); the wire is unverified for native Mistral.
11. **The SDK retries once**, and `Mistral(...)` rejects a uniform `max_retries` on any-llm 1.27 [C `llm/gotchas.md`]. We own the retry loop and honour `Retry-After` (kept as a string).
12. **`mistralai` logs whole request bodies at DEBUG when `MISTRAL_DEBUG` is set** [C `logging.py`, R]. Keep the logger at WARNING so a debug run log never holds a transcript. Applies to option (b) only.
13. **`mistralai` imports `httpx2` as `httpx`; its `ConnectError` is not httpx's** [C `anyllm.py`, R]. Match network failures by class name, as `_NETWORK_NAMES` does. Applies to option (b) only.
14. **Stage-9 shortfalls must be named.** On the walk, two of three sessions came back with no quotes and the run said only "Extracted 15 quotes" (`pipeline.py` `_quote_shortfall`, since fixed). Keep that path under test for Mistral.

### 3.2 From the web research (12 Dec 2026; narrow)

15. **Do not use the SDK's Pydantic parse helpers (`chat.parse_async`) for strict schemas.** `conlist(min_length/max_length)` raised `ValueError: Unexpected type: 3` in `rec_strict_json_schema` (mistralai 1.9.11); fixed by PR #302, issue #279 closed 10 Mar 2026 [R]. Build the schema ourselves and validate with Pydantic locally, as the other providers do.
16. **The SDK moved.** The official SDK imports from `mistralai.client` (v1 used top-level `mistralai`); Azure and GCP moved to `mistralai.azure.client` and `mistralai.gcp.client`; the error root is `MistralError` (`status_code`, `body`, `headers`, `raw_response`), 422 is `HTTPValidationError`, and there is no `SDKError` [R]. `billing_hints.py` and `anyllm.py` reference `SDKError` today and need checking against the pinned version.
17. **The SDK is regenerated, and minor bumps break things.** 1.12.0 shipped as a minor with breaking beta changes and a new optional `websockets` dependency [R]. Pin exactly and test on upgrade, as any-llm already is.

Two research claims were refuted and are not relied on: that Pydantic's own schema generation is a more robust alternative to the SDK's rewriter, and a specific description of `retry_config` behaviour.

### 3.3 Unknown, to settle in the spike

`json_schema` strictness and refusals; refused parameters; `finish_reason` values; Magistral chunked `content`; model aliases vs pinned snapshots and the retirement schedule; context windows; EU residency and zero-data-retention terms; usage and token-count fields; key format. Plan nothing that depends on these until they are recorded.

## 4. Settings and errors

### 4.1 Settings

Mistral is key plus model: no endpoint, deployment or API version, so no Azure-style section and no taller window. The mockup's frame A is the existing key-only pane with Mistral's name, links and model list. The links, the model list and the default are unverified until the spike.

### 4.2 Errors: reuse the existing states, add no category

The one new behaviour is a state, not a field: a free-plan key may pass the Settings check (a free `GET /v1/models` likely answers 200 [?]) and then fail every run. Only a run can see it, which is the key-spend-limit precedent (`recordsKeySpendLimit`).

| Mistral wire | Python kind | Settings state | Run-failure pill | New strings |
|---|---|---|---|---|
| 401 `Invalid API Key` | `INVALID_KEY` | Invalid key | Key rejected | none |
| 429 + `x-ratelimit-limit-req-minute: 0` | `OUT_OF_CREDIT` (new Mistral-scoped, header-keyed rule) | Out of credit | no credit, Add funds… | none |
| 429 otherwise | `RATE_LIMITED` | Unavailable, shipped `rateLimited` copy | rate limit reached | none |
| 403 `tier_not_allowed` (1910) | `MODEL_UNAVAILABLE` | Unavailable | doesn't offer the chosen model | none |
| 402, if it occurs | `OUT_OF_CREDIT` (existing rule) | Out of credit | no credit | none |

The same rule must cover **every path that classifies a Mistral 429**, not only the run: `configure` (today a 429 reads "Not valid", [W] open item), the run preflight, `doctor`, and the Mac `LLMValidator`/`classify` (which scopes credit detection to Claude and ChatGPT by design and needs a Mistral arm). A free-plan key must never be told its key is invalid, and never told to wait.

Rules that follow:

- **Do not use the shipped rate-limit sentence for the free plan.** "Try again in a minute" is wrong for a permanent zero.
- **No "no quota" category.** It is a five-site change across the Swift mirrors and 21 locales, and the remedy (add credit) is the same as out of credit.
- **Classify on the structured signal first** (code, then header, then message, then status), as the classifier header requires. Never on the status alone: a 429 is both a throttle and the free-plan wall.
- **Key the new rule to Mistral's wire signal, not to a Mistral-only idea.** "This plan has nothing to spend" is a general class, and the classifier already holds its precedent: an OpenAI account with no credit gets a 429 `insufficient_quota`, classified `OUT_OF_CREDIT` (`failure_classifier.py`). What is Mistral-specific is only how it says so (a limit of 0 in a response header, on an otherwise ordinary 429) and that its free plan is zero rather than capped. Each provider gets its own arm keyed on its own signal, so a 429 elsewhere never gets a top-up story.
- **A free tier with a real cap is a different thing and stays `RATE_LIMITED`.** Gemini folds rate limit, quota and free-tier cap into one `RESOURCE_EXHAUSTED`, so we say "rate limit reached" and do not invent a top-up (`failure_classifier.py` header); OpenRouter's free models (50 requests a day until $10 has been bought, [W]) are the same shape. The test for the Mistral arm is "the limit is zero and permanent", not "it is a free plan". Free-tier key help is then per provider: Gemini's tier is usable for a trial (check its data terms first), Mistral's is not.
- **A content block is `ContentBlockedError`, never an empty reply** (`llm/gotchas.md`), once the spike shows what Mistral returns.

## 5. Open points for the owner

1. SDK choice (decision 1), after the spike.
2. The training notice: wording for the consent screen and the three privacy pages.
3. Whether to migrate any-llm Mistral users automatically (decision 4) or leave them on any-llm.
4. The default model, from the measured native run.
5. Whether the free plan should be refused at `configure` time when the spike shows a reliable signal, or only reported after a run.

## 6. Shipping "in testing"

Ruled by the owner on 12 Dec 2026, revised twice the same day (first a hidden Python `Config` flag, then a Mac build-channel gate; this is the settled shape). Two aims: nobody is nudged into Mistral before its output is recommendable, and Apple is not given a reason to read the app as a "beta". The owner is content for a determined user of the App Store build to switch it on, and prefers the same mechanism the app already uses for niche choices.

| Surface | Who sees Mistral | Mechanism |
|---|---|---|
| CLI (PyPI, Homebrew, Snap, Copr) | everyone who installs it, marked "in testing" | no gate; wording in `--help`, the man page and the `configure`/`use` output |
| React SPA in a browser (`serve`, export) | everyone, marked "in testing" | no gate |
| React SPA inside the Mac app's web view | nobody unless the Mac flag is on | `isEmbedded()` (§6.2) |
| Mac app, every channel (Debug, `.dmg`, TestFlight, App Store) | only someone who switches it on; full working UX when they do | `BristlenoseFlags` key, default off everywhere |

**There is no `experimental_mistral` flag.** A Python hide-flag would contradict "the CLI exposes it".

### 6.1 The Mac flag

- **Mechanism:** a `BristlenoseFlags` key, `BristlenoseMistralProvider`, a `UserDefaults` bool, **default off in every build configuration including Debug and the App Store's** (so the Swift suite runs against the shipped state). Read by views through `@AppStorage` so a flip redraws live. This is the parked-feature mechanism of `design-feature-flags.md` §6, used for the Finder-tags and AppKit-sidebar flags. Not `DistributionChannel`: that is a build-identity gate for debug tools, and using it here would make the owner's test build and a user's build different in ways a `defaults write` cannot bridge.
- **Flipping it:** `defaults write app.bristlenose BristlenoseMistralProvider -bool YES` (which may miss the sandboxed app's container, as `BristlenoseFlags.swift` warns), or per run in Xcode (Edit Scheme > Run > Arguments Passed On Launch: `-BristlenoseMistralProvider YES`). No Diagnostics toggle by default; add one (the `CloudPlatform.zoomOffered(flag:diagnostics:)` pattern) only if the owner wants a tester to flip it from the app, because every Diagnostics menu entry is more surface for App Review to read.
- **No "beta" or "testing" word in the Mac app.** Apple's Guideline 2.2 is, as I recall it and have not re-read it, against betas and trial versions on the Store; that is the sniffiness to avoid. With the flag off nothing about Mistral is on screen. With it on, the pane is the ordinary key-only pane, with no marker: whoever enabled it knows what it is. So the Mac adds **no new "in testing" string and no new locale key.** The marker lives only on the CLI and in the browser SPA.
- **One chokepoint.** `LLMProvider.allCases` is read directly in at least `LLMSettingsView` (provider groups, `commitAPIKeys`, key sync, around lines 257, 931, 1078, 1092) and `AIConsentView` (~191). Adding the enum case would put Mistral in all of them regardless of the flag. Add `LLMProvider.offered(mistral: Bool)`, a pure function that filters `allCases`, take the flag from one place, and replace every `allCases` read with it. A test fails if any source file reads `LLMProvider.allCases` outside that function, so a later provider cannot bypass the flag by accident.
- **Keys follow the flag.** `KeychainHelper.sharedWithCLI` is a static set the app uses to adopt and write login-keychain copies. Mistral joins it only while the flag is on; otherwise a default App Store user with a Mistral key stored by the CLI would have it adopted and copied. Also check what else enumerates providers: the env-var map (~line 242), `BristlenoseShared.cloudProviders` (527), the key-shape check (583), the `PipelineRunner` no-key regex (3577) and `NetworkBlock`.
- **Turning the flag off must not strand a run.** If the active provider was saved as Mistral and the flag is now off, fall back to "not set up" with the shipped message and never run it. Check first whether the app reads the CLI's current provider at all; if not, this is a one-line guard.
- **The pane is real when the flag is on.** Phase 3's work is complete behind it: validator, key pane, consent, error pills, sidebar subtitle. "Ready" means the owner can configure a key, run an analysis and see every failure state, even if the output is not yet recommendable.

### 6.2 CLI and SPA

- **Help and man page:** Mistral is listed as `mistral (in testing)`, with one sentence: "Quality on long interviews is still being measured; use `--llm claude` or `--llm chatgpt` for work you will rely on." Owner-written; the man page is validated with `mandoc -Tlint`.
- **`configure mistral` and `use mistral`** print the same marker once. The first-run guidance does **not** list Mistral among the recommended providers; it is reachable, not suggested.
- **The pipeline catalogue** shows the native `mistral` row as "untested" (it rates a route, not a model).
- **Default model** stays whatever the Phase 0 run names, and the doc for it says "in testing" until the exit criteria below are met.
- **SPA:** the config-reference row for `BRISTLENOSE_MISTRAL_API_KEY` in `SettingsModal.tsx` carries the "in testing" label, and is rendered only when `!isEmbedded()`. `SettingsModal` is mounted by `AppLayout`, so inside the Mac app's web view it would otherwise show the label to App Store users, flag or no flag. The label is one SPA key in 21 locales, wording owner-written.

### 6.3 What "in testing" does not change

- **The data flow is real.** Anyone on the CLI who picks Mistral sends transcripts to Mistral. So the three privacy and terms pages and the consent text must be edited **before the first release that carries the CLI exposure**, not at the end of testing (an earlier draft of this section had that backwards). The Experiment-plan training notice needs the owner's wording. The Mac flag keeps Mistral out of the app's default UI; it does not cover the CLI.
- **Say "a European provider option", never "private" or "sovereign",** until the spike records residency and retention terms (CLAUDE.md).
- **The any-llm Mistral route is unaffected** and keeps working through testing.
- **Release shape:** the CLI exposure is a feature, so a minor bump, with a changelog line under **New** that says "in testing".

### 6.4 Exit criteria (owner to set; proposed measures)

Run the Phase 0 method natively and decide against: timecode-in-turn (Large was 80% against Sonnet's 93-94% [W]); quote count and length; invented screens; AutoCode calibration; faith; cost per interview; and the spike's verified answers on residency and retention. When met, in one change: drop the "in testing" label and its locale key, delete the Mac flag and `LLMProvider.offered(mistral:)`, so Mistral is offered everywhere, run the Phase 2 migration, update README and `docs-src`, and bump the minor. If quality does not arrive, nothing needs retiring beyond the label: the any-llm route covers the long tail.
