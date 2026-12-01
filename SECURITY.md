# Security

## Where Bristlenose runs, and what it sends

Bristlenose runs on your laptop. There is no Bristlenose server and no account. Two things reach us: the Mac app's daily news check, with opt-in analytics (item 11), and the feedback form when you press Send. Nothing from your research is ever sent to us.

It is **not** a tool where nothing leaves your machine, and you should not choose it believing that. The analysis is an outbound call to a cloud LLM provider, and that is the normal, recommended path. Every case where data does leave is listed below under [Data leaves your machine only when](#data-leaves-your-machine-only-when) — all of them, in full. Ollama closes the largest one, at the cost of speed and analysis quality.

**Transcription** happens locally using Whisper (faster-whisper or MLX Whisper). Audio never leaves your machine.

**LLM analysis** requires API calls to your configured provider (Claude, ChatGPT, Azure OpenAI, or Gemini; on the command line, also a provider you name through any-llm). Transcript text is sent to those APIs and is subject to each provider's data-handling policy. If you need fully offline analysis, use Ollama with a local model — no data leaves your machine.

## Credential storage

API keys are stored in your operating system's secure credential store:

- **macOS (CLI)** — Keychain (via `security` CLI). The library that ships through PyPI / Homebrew / Snap is signed by the package channel.
- **macOS (desktop app, Apr 2026 onwards)** — Keychain via Security.framework (`SecItemAdd`/`SecItemCopyMatching`). The SwiftUI host reads your key from Keychain at the moment it starts the local analysis process, passes it to that process as an environment variable, and the process holds it in memory for the lifetime of the local serve process. Keys are read from Keychain only at launch and never persisted to disk.
- **Linux** — Secret Service (GNOME Keyring / KDE Wallet, via `secret-tool`)
- **Fallback** — environment variables or `.env` file

Keys go to the system credential store (Keychain, Secret Service). Where there is none (Windows, a Linux box without Secret Service), `bristlenose configure` writes them to `~/.config/bristlenose/.env`, readable only by you (mode `0600`). A `.env` in a project folder is read, never written.

## Code signing and runtime hardening (macOS desktop app)

The desktop app is distributed through the Mac App Store. Every Mach-O in the bundle — the SwiftUI host, the bundled Python runtime, FFmpeg, every `.dylib` and Python C-extension `.so` — is signed under our Apple Distribution identity (Team ID `Z56GZVA2QB`) with Hardened Runtime enabled. App Store Connect validates the upload server-side before distribution; users only ever receive bundles that have passed Apple's automated security review.

The Hardened Runtime entitlement table requests **one** entitlement: `com.apple.security.cs.disable-library-validation`. This is empirically required, not defensive. Apple's bundled `Python.framework` carries an internal code signature that AMFI's library-validation check reads at `dlopen` time, distinct from the per-binary signatures we apply during build. The framework's nested signature does not match our Team ID, so dyld would refuse to load it without the entitlement. Disabling library validation is the standard pattern for embedded-Python apps on macOS — Apple Developer Support documents it explicitly. The mitigation: every binary in the bundle is signed by us under one identity, the rest of Hardened Runtime remains enabled (no `allow-jit`, no `allow-unsigned-executable-memory`, no `allow-dyld-environment-variables`), and the App Sandbox (when enabled) constrains the process. The specific framework path that triggers the requirement is documented in `desktop/bristlenose-sidecar.entitlements`.

The build pipeline lives in `desktop/scripts/build-all.sh`. Pre-archive gates scan every Mach-O for the `BRISTLENOSE_DEV_*` developer-only environment variable references and reject any binary carrying the `get-task-allow` debugger entitlement. FFmpeg/ffprobe are built from SHA256-pinned source tarballs (`desktop/scripts/build-ffmpeg-lgpl.sh`, an LGPL-2.1 build), and a sign-manifest emitted on every build gives per-binary supply-chain provenance.

Privacy manifests cover the entire bundle: `Contents/Resources/PrivacyInfo.xcprivacy` for the SwiftUI host and FFmpeg, and `Contents/Resources/bristlenose-sidecar/PrivacyInfo.xcprivacy` for the embedded Python runtime and its native extensions. Both declare `NSPrivacyTracking = false` and the specific required-reason API categories triggered by bundled code. The sidecar's `NSPrivacyCollectedDataTypes` is empty; the host's declares Product Interaction, Purchase History and Customer Support, for the opt-in analytics and the feedback form, matching the app's App Store privacy label. The build pipeline rejects any release archive that's missing either manifest or fails `plutil -lint`.

A complete inventory of every third-party binary and Python wheel that ships in the desktop app — origin URL, version, SHA256 (where applicable), licence — is maintained at [`THIRD-PARTY-BINARIES.md`](THIRD-PARTY-BINARIES.md). The Python-wheel section is auto-regenerated from the venv install via `scripts/generate-third-party-binaries.py`. CVE monitoring runs through GitHub Dependabot for Python dependencies + a quarterly manual review for native binaries; the cadence is documented in the same file.

## Data leaves your machine only when:

1. **You use a cloud LLM provider.** Transcript text is sent to the provider you selected in Settings (Claude, ChatGPT, Azure OpenAI, or Gemini), using your own API key, at the moment you trigger an analysis. Using Ollama with a local model eliminates even this. On the command line you can instead name another provider through [any-llm](https://github.com/mozilla-ai/any-llm) (Mistral, OpenRouter, DeepSeek and others): the transcript goes to the provider you name, under your key and its terms. A gateway such as OpenRouter passes it on to the host of the model you pick, a further company chosen by choosing the model. `bristlenose configure any-llm` and the header of every run name the destination, including a host set by a `*_API_BASE` variable in your environment, and warn when it is plain HTTP to another machine. `bristlenose serve`'s chat, AutoCode and signal elaboration use the same provider. The any-llm library itself sends nothing anywhere else: it has no telemetry (read in its source on 23 Oct 2026 for 1.27.0, and again on 6 Nov 2026 for 1.44.0 and Mistral SDK 3.3.0, the versions Bristlenose pins), and nor does the Mistral SDK it installs unless you set `MISTRAL_SDK_TELEMETRY` and install an OpenTelemetry exporter yourself. Leave `MISTRAL_DEBUG` unset: it makes that SDK log whole requests, transcripts included.
2. **You open the LLM settings tab.** Bristlenose pings each configured cloud provider with a minimal auth-check request to confirm your key still works. No transcript data is sent — just an empty or minimal request that the provider answers with a 200 or 401. Capped at once per minute per provider (verdict cache). Ollama is never contacted off-machine — the URL is hardwired to localhost in the desktop GUI.
3. **Whisper downloads its transcription model**, once per model: in the Mac app, in the background once you have acknowledged the AI disclosure (and only with at least 10 GB free; Settings ▸ Transcription can stop or start it); from the command line, on first transcription. **Where it comes from:** in the Mac App Store app on macOS 26 or later, Apple hosts the model as the app's Background Assets pack and macOS downloads it; the app makes no request of its own for it, and Apple's hosting may update an installed pack in the background. Everywhere else (macOS 15, the `.dmg`, the command line), and in the store app whenever Whisper is needed and no verified pack is on the Mac (for example when Apple's delivery fails), model files are downloaded from huggingface.co into the Hugging Face cache (inside the app's container on the Mac: `~/Library/Containers/app.bristlenose/Data/.cache/huggingface/hub/`); that request exposes your IP address and the library's User-Agent to Hugging Face. Neither route carries a recording, transcript or project name. This is data, not code — the download is consumed by the transcription library that already ships signed inside the app. **Integrity:** for the default Apple Silicon model (`mlx-community/whisper-large-v3-turbo`) Bristlenose pins the revision and checks each file's size and SHA-256, for the Apple-hosted pack and the Hugging Face download alike (`bristlenose/whisper_pins.py`, kept equal to the app's manifest by a test). Any other model relies on Hugging Face Hub's own LFS hash verification against `huggingface.co`'s manifest endpoint. If you set `HF_ENDPOINT` to a third-party mirror, that mirror's integrity story is the one that applies to unpinned models.
4. **You start a CLI pipeline run.** Before transcription begins, Bristlenose makes a one-token request to your configured cloud provider to verify the key works and has billing balance, so the run aborts up-front instead of failing six minutes in. The request body is the literal character `.` — no transcript content. Capped at one call per 24h per provider (validation cache). Skipped when the provider is Ollama, or when `BRISTLENOSE_SKIP_PREFLIGHT=1` is set.
5. **(Desktop app only) iCloud Keychain syncs your stored credentials.** If you have iCloud Keychain enabled, macOS replicates Bristlenose's stored credentials to your other Macs as synchronizable Keychain items. This is iCloud **Keychain**, not iCloud Drive: it is end-to-end encrypted, so the contents are not readable by Apple. No transcript or research data is involved. Two kinds of credential are covered, and the second is worth reading separately if you work with client organisations.

    **Your provider API key** — your own credential, under your own account, revocable at the provider.

    **Your cloud meeting sign-ins**, if you use `File ▸ Import` to bring recordings in from Microsoft Teams or Google Meet. These are OAuth grants, one Keychain item per signed-in account, and they are scoped to reading your own files and calendar (`Files.Read` and `Calendars.Read` on Microsoft; the equivalent read-only scopes on Google) — not to acting as you. **Where this differs from an API key: the account may belong to a client's organisation rather than to you**, so a client's IT policy may have a view on that grant being replicated to your other Macs, even end-to-end encrypted. It is the same grant you would hold by signing in to Teams or Drive on those Macs directly, but it is worth knowing it is there rather than discovering it during a supplier assessment.

    To prevent replication: disable iCloud Keychain, or use the CLI (file-based, non-synchronizing) — cloud import is a macOS-app feature and does not exist on the CLI. To revoke a meeting sign-in outright rather than merely removing Bristlenose's copy of it: **Settings ▸ Accounts ▸ Disconnect** removes the stored grant from this Mac, and revocation at the provider is Microsoft Entra ▸ Enterprise Applications, or your Google Account ▸ Security ▸ Third-party apps. Bristlenose's own disconnect confirmation says the same thing, because removing our copy is not revocation.
6. **You send a board to Miro or FigJam.** Export → Send to Miro has two routes. The **Miro app** route, which it opens on, sends nothing itself: it copies or saves a board file, and the quotes reach Miro only when you paste it into the Bristlenose app inside a Miro board, which Miro stores under your own Miro account. The **developer access token** route uploads the board from Bristlenose to your own Miro account, authorised by a Miro access token you provide. **Export → Send to FigJam sends nothing itself**: it saves a board file to your computer, and the quotes reach Figma only when you open that file with the Bristlenose board plugin inside a FigJam board, which Figma stores under your own Figma account. The plugin declares no network access (`networkAccess: none` in its manifest; its source is `figjam-plugin/` in this repository), so it draws what the file holds and nothing else. A quotes board carries quote text, speaker codes (p1, p2), sentiment, and — only if you opt in — links to clips you host. **Send to Miro from the Screens page also uploads screengrabs** (token route only; a board file carries none): for each screen, a still cut from the recording, showing whatever the participant had on screen at that moment, titled with the screen's name, beside the quotes about it with their speaker codes and timecodes. Look at the stills before you send a board somewhere others can see it. **Participant display names are never sent**, and hidden quotes are excluded from every board. A board file stays where you saved it, an ordinary file holding the same content as the board, so treat it as you would the board. These are the only exports that put content into a third-party service, and only when you trigger them.

7. **You turn on Agent Access for a project.** `bristlenose serve` can expose a read-only MCP endpoint (`/mcp/`, loopback only, bearer-token-gated). On the CLI it exists only when the separate `bristlenose[mcp]` extra is installed; the macOS app ships it, inert until you act. Exposure is an explicit, per-project act: **Turn On Agent Access** (right-click a project, or the list in Settings ▸ MCP Agents). While an exposed project is open, the app writes a small runtime handshake file (`mcp-handshake.json`, `0600`, inside Bristlenose's own container) carrying the serve's port and an **MCP-scoped** credential; the Claude Desktop plugin (packaged in Claude's `.mcpb` extension format) — and any client running the same proxy — reads it at connect time, so no token is pasted into another vendor's config, and none of it survives the app closing. A project with access off has no handshake and cannot be reached, no matter what is open. When a connected agent (Claude Desktop via the plugin; Claude Code, Codex, or any MCP client via the Settings ▸ MCP Agents tabs) asks questions, the tools return quote text (**verbatim**), speaker codes, section/theme labels, signals, and codebook definitions to that agent — which sends them to its own model vendor under that vendor's terms. Whether participant names accompany the speaker codes is the **Anonymise** switch in Settings ▸ MCP Agents — one global switch for everything agents read, off by default (the same word and default as the export surfaces; the command line does not yet expose it). Quotes always cite speaker codes; names appear only in the overview's speaker map. No tool accepts a filesystem path, and the connection is read-only in data and in cost (no writes, no LLM calls from Bristlenose's side). The scoped credential opens the four read-only `/mcp` tools and nothing else — it cannot reach `/api/*` (participant names, curation writes). **To revoke: Turn Off Agent Access** — the handshake is deleted on the spot and the project is unreachable again (a raw URL+token copied from the Generic MCP tab dies with the serve's port; the durable Keychain token can additionally be removed by deleting the "Bristlenose MCP Token" Keychain item). The Node plugin's proxy runs under the agent client's own Node runtime, which is outside Bristlenose's signing boundary. Builds that carry the native helper (`bristlenose-mcp`, shipped in 0.32.0) replace it: a sandboxed executable signed with Bristlenose's own identity, which the agent app launches, and which reads a copy of the same handshake file from Bristlenose's team app group container (`Z56GZVA2QB.app.bristlenose`). Its entitlements are the sandbox, outgoing network and that group, nothing else. Corollary: what the agent reads becomes part of that agent's conversation history — deleting the project later does not delete the agent's history. Bristlenose's own record of what it served — and the three things it deliberately does not record, including which agent asked — is under **Agent access record** below.
8. **The voice pass downloads its speaker model** (Mac app, the Snap, the Fedora package, and a pip install with the `voice` extra), once, the first time a run needs it — automatically, on any provider including Ollama — unless, on the CLI, you pass `--no-fetch` or fetch it ahead of time with `bristlenose doctor --fetch`. The file is TitaNet-small (40 MB, Apache-2.0 via NVIDIA NeMo), fetched over HTTPS from the k2-fsa release on `github.com`, which redirects to `release-assets.githubusercontent.com` (measured 4 Oct 2026); allow both if you filter egress. Its SHA-256 is pinned in the code: the download is verified before it is kept, and the cached file is verified again at the start of every run that uses it. A file named by `BRISTLENOSE_VOICE_MODEL` (a bundled or mirrored copy) is **not** hash-checked — that override is the operator's responsibility. The pass itself runs locally and sends nothing anywhere. Speaker embeddings are computed in memory, used only to tell the two voices in one recording apart, and never written to disk; only the resulting speaker labels are kept.
9. **(Mac app only) A call to your AI provider fails to connect.** To tell a blocking network from a bad key, the app makes one HTTPS request to Apple's connectivity page (`captive.apple.com`) and one request with no key to the provider's public models address (`api.anthropic.com`, `api.openai.com` or `generativelanguage.googleapis.com`). No key, transcript or project data is sent, and it runs only after a failed call.
10. **You send feedback.** The feedback form posts the Bristlenose version, your rating and the message you typed to bristlenose.app, only when you press Send; a problem report adds the word `problem` and starts the message with the error's own sentence and the page it happened on, which you can edit before sending. No transcript data is attached.
11. **(Mac app) The daily news check.** At most once a day, when the app launches, wakes or is brought to the front, it fetches one small file from `https://bristlenose.app/app/news` (a plain `GET ?s=1` with `User-Agent: Bristlenose`, no other headers, no cookies, redirects refused; the version appears in the User-Agent only with analytics on). It carries nothing about you or your projects; the host sees your IP address and keeps the request in its access log for 7 days, and a daily job there keeps only totals. **Analytics** are off unless you turn them on (first run, or Settings ▸ General): then the same request also carries the marketing version, the channel (`store` or `dmg`), whether it is the first check ever or this month, how many times the welcome window opened, and once a month how many days the app was opened and whether you subscribe (`1`) or are in the free trial (`t`). No identifier of any kind, and nothing from projects. **What the file can do:** it is an Ed25519-signed envelope (`desktop/Bristlenose/Bristlenose/NewsCheck.swift`) whose public keys are compiled into the app; an unsigned, re-signed, replayed, future-dated or expired file is refused, and its content is plain text shown on the welcome screen with one link to `bristlenose.app`. It cannot run code, change settings or deliver an update. A second, backup key can revoke the signing key without an app update, provided the host still serves our file: someone holding a stolen signing key *and* control of the host could keep the revocation from arriving, so a leaked key is also answered with an app update that drops it. **Switches:** Settings ▸ General has one for the check and one for analytics; an organisation can force both off with a managed preference (`news.enabled`, `news.counts`, domain `app.bristlenose`). Builds whose signing keys are empty, every build up to and including 0.48.0, make no request at all.

Bristlenose itself has no sub-processors for its core operation — no cloud database, no third-party analytics service, no error-tracking vendor, and no auth provider. The news check (item 11) is a static file on our own website's host, counted from that host's ordinary logs. Three exceptions, all opt-in: using **Export → Send to Miro** makes **Miro Inc. a sub-processor** for the quotes, and on the Screens board the screengrabs, that you choose to send, held under your own Miro account and governed by Miro's terms rather than Bristlenose's; building a board from a **Send to FigJam** file puts the same kind of content into a FigJam file held by **Figma, Inc.** under your own Figma account and Figma's terms; and connecting an **MCP agent** (item 7) makes that agent's model vendor a recipient of the quote content the agent reads, governed by the agent vendor's terms.

### What Bristlenose writes to your machine

Per-user state lives outside your project directories and persists across runs:

- **API keys** — macOS Keychain (`security`) or Linux Secret Service (`secret-tool`). Service names listed in `bristlenose/llm/CLAUDE.md`.
- **Whisper model cache** — `~/.cache/huggingface/hub/` (CLI) or `~/Library/Containers/app.bristlenose/Data/.cache/huggingface/hub/` (desktop). Several GB depending on chosen model.
- **Voice model cache** — `~/.cache/bristlenose/models/` on the CLI (or `$XDG_CACHE_HOME/bristlenose/models/`; `$SNAP_USER_COMMON/models/` under Snap); `~/Library/Containers/app.bristlenose/Data/Library/Caches/bristlenose/models/` in the Mac app (not backed up; macOS may purge it, and it is fetched again). 40 MB.
- **Validation state** — `~/Library/Application Support/Bristlenose/state.json` on macOS, `$XDG_DATA_HOME/Bristlenose/state.json` (default `~/.local/share/Bristlenose/state.json`) on Linux. Contains last-validated timestamps per provider — no keys, no transcript data. Mode `0o600`.

Project artefacts (transcripts, reports, intermediates) live under your input folder's `bristlenose-output/`, with two exceptions.

**The first is short-lived.** `bristlenose run --clean` no longer deletes the previous report before starting — a run that crashed used to leave you with neither the old report nor a new one. It now *moves* it to a hidden sibling, `.bristlenose-output-previous/`, and deletes that only once the run has produced a replacement. The run replaces the report once it has produced a session; if it produces nothing, the report is put back. A run that crashes leaves the copy in place until the next run, or the next start of the report server, settles it the same way. The exported `clips/` and `screens/` folders are not deleted with the old report: they move into the new output, named with the old analysis's date. A put-back cut short can leave the failed run's tree at `.bristlenose-output-failed/`; the next run deletes it.

**The second was a defect, fixed on 12 Oct 2026 and not yet in a release.** A report server (`bristlenose serve`, or the Mac app) started while `bristlenose-output/` was absent — before the first run, or while a `--clean` run had moved it aside — wrote its database, its log and any `llm-calls.jsonl` to `<project>/.bristlenose/` in the interview folder instead, and those files stayed there after the run. The database holds participant names; the log holds file paths. The server now always writes under `bristlenose-output/.bristlenose/`, creating that folder before the first run when it has to. A project served by an earlier version may still carry the stray folder, so the deletion procedure below still names it.

While a stash exists it holds a full copy of the output directory, **including `pii_summary.txt` and `llm-calls.jsonl`** — so during that window `rm -rf bristlenose-output` alone does not remove every byte. To be certain, and this is the form to use in a deletion procedure (the last entry is the stray folder from the second exception; it is harmless to name when absent):

```sh
rm -rf bristlenose-output .bristlenose-output-previous .bristlenose-output-failed .bristlenose
find . -maxdepth 1 -name '.bristlenose-output-*' -exec rm -rf {} +
```

The second line removes what a delete or a put-back cut short can leave beside them (`.bristlenose-output-previous-discarding-…`, `.bristlenose-output-failed-…`); `bristlenose status` names any it finds. It is a separate line because zsh, the macOS shell, refuses a whole command when a wildcard matches nothing.

`bristlenose status` reports either directory when it finds one. They are dot-prefixed so Bristlenose can never re-ingest a stashed report as interview material — which also means Finder will not show them to you.

#### Event log (`pipeline-events.jsonl`)

`<output_dir>/.bristlenose/pipeline-events.jsonl` is an append-only schema-versioned log of run lifecycle events (started / completed / cancelled / failed). The desktop app reads its tail to render the diagnostic pill and popover.

**Privacy contract:** `cause.message` strings are bristlenose-constructed from structured fields only — exception class name, stage slug, provider slug, and HTTP status. They never carry `str(exc)`, raw provider response bodies, LLM output text, transcript substrings, or participant-derived tokens. This matters because provider error bodies (Anthropic on rate-limit / content-policy; OpenAI BadRequest; Azure content filters) sometimes echo prompt fragments — without the contract, an abandoned run could persist participant names or transcript text into the event log. Implementation: `_build_cause()` in [`bristlenose/run_lifecycle.py`](bristlenose/run_lifecycle.py); contract test in [`tests/test_run_lifecycle.py`](tests/test_run_lifecycle.py) (`test_build_cause_redacts_pii_from_exception_body`).

Each message is capped at 4 KB; each stage's `failed` list is capped at 10 entries (with a synthetic "+ N more" overflow placeholder). These caps protect the desktop's 64 KB log-tail read window from a 50-session failure producing a 200 KB terminus line.

**This file is a re-identification key** when combined with the transcript files in the same project (session ordinals correlate to participant codes). Never include in any export, support bundle, or shareable archive. Mode `0o600` + `O_NOFOLLOW` enforced. To purge: `rm <project>/bristlenose-output/.bristlenose/pipeline-events.jsonl` (deleting the project folder removes it automatically). The file is local-only and never transmitted.

#### Agent access record (`bristlenose.log`)

When a project has Agent Access on (item 7 above), every MCP tool call an agent makes is recorded in that project's log at `<output_dir>/.bristlenose/bristlenose.log` — one timestamped line per call, at the default INFO level, rotating at 5 MB with two backups:

```
2026-07-30 17:14:33 | INFO | bristlenose.server.mcp_server | mcp_tool | tool=search_quotes | project=1 | elapsed_ms=65 | result_bytes=7975
```

Refusals (a call arriving for a project whose window has been closed), malformed inputs, and tool failures are logged alongside. This is Bristlenose's durable answer to *what was an agent served, and when*.

**Three things it deliberately does not record, and one of them is not a gap.**

- **Which agent.** The MCP protocol's client identification is self-asserted and unauthenticated — any client can claim any name — so recording it would put an unverifiable identity claim into a security record. Bristlenose knows the protocol and never the client: it can offer an endpoint, it cannot observe who connected. **If you need to know which assistant read a study, that record exists in the assistant's own conversation history, under your account** — not here.
- **What was returned.** `result_bytes` is a payload size. Quote text, participant codes and names are never written to the log.
- **Whether you or the assistant initiated the call.** That distinction lives entirely inside the assistant.

**No separate MCP audit file is written, by decision rather than omission.** A second per-project artefact listing which studies were read and when would duplicate the record above, and would itself become a re-identification key subject to the same never-export discipline as `pii_summary.txt` and `llm-calls.jsonl` — additional sensitive material to protect, answering nothing the log does not already answer.

**The grant itself is durable and is the fact that matters most.** Which projects you have opened to agents is stored state, survives a restart, and is listed in Settings ▸ MCP Agents. What is deliberately *not* stored is the "Last asked" time shown in that list: it is held in memory while a project is open and is gone when it closes, and the pane says so.

**Data-controller note.** The log lives in the same hidden `.bristlenose/` directory as the other re-identification keys and is excluded from every export and support bundle. It is readable by you, on your machine; there is no export of it and no way to send it anywhere from inside Bristlenose. If a data-protection assessment requires an access record for agent reads, this file is it — and the "which agent" column it cannot supply is a limit of the protocol, not a setting.


## Prompt injection via transcripts

Bristlenose feeds participant speech into a third-party LLM (Claude, ChatGPT, Azure OpenAI, Gemini, or local Ollama) for quote extraction, theme clustering, and elaboration. A participant who knows their words will be analysed by an LLM — or a third party who hands the researcher a doctored `.docx` / `.srt` transcript — could craft text designed to override the system prompt and produce off-topic, misleading, or embarrassing content in the rendered report. This is a known property of any system that places untrusted text into LLM context.

**Mitigation shipped (alpha):** every prompt template that interpolates transcript text or quote data wraps the untrusted content in a per-call random-nonce sentinel envelope (`<untrusted_transcript_a8f3>…</untrusted_transcript_a8f3>`), with a system-prompt directive to treat content inside the envelope as data rather than instructions. Closing-tag-shaped substrings inside the content are escaped as defence-in-depth. Implementation: [`bristlenose/llm/boundary.py`](bristlenose/llm/boundary.py); enforcement test: [`tests/test_prompt_boundary.py`](tests/test_prompt_boundary.py).

**Residual risk (beta — explicitly accepted):** sentinel-tagging reduces but does not eliminate the surface. The highest-impact failure mode — a fabricated quote attributed to a real participant — is bounded by structured output schemas but not eliminated. Bristlenose does not currently apply allowlist validation to free-form theme or cluster labels in the rendered report; an attack that survives the sentinel could produce off-topic headings that the researcher must scrub manually before sharing.

**Local LLM (Ollama) caveat:** users selecting `--llm local` get materially weaker protection. Local models adhere less consistently to role separation, and there is no provider-side safety filter. Picking Local in the picker is an informed trade-off.

**What to do if you see suspicious output in your report:** re-run the affected stage (`bristlenose run --resume`), and if the issue recurs raise an issue on GitHub with the offending transcript (redacted as needed). Do not share the report until the affected sections are reviewed.

Threat model and roadmap for stronger mitigations (label allowlist, red-team fixture corpus, span-grounded quotes): [`docs/design-prompt-injection-defence.md`](docs/design-prompt-injection-defence.md).

## PII redaction

PII redaction is **opt-in** — enable it with `--redact-pii` from the command line. **In the desktop app,** PII redaction settings will be available in a future Settings update. When enabled, Bristlenose uses Microsoft Presidio (spaCy NLP) to detect and replace personally identifiable information in transcripts before LLM analysis. It is off by default because false positives (redacting research-relevant text) damage data accuracy.

**Configurable threshold:** `BRISTLENOSE_PII_SCORE_THRESHOLD` (default 0.7, range 0.0–1.0). Lower values catch more PII at the cost of more false positives. See [Presidio analyzer docs](https://microsoft.github.io/presidio/analyzer/).

### What PII redaction catches reliably

Person names in clear context (~90% recall), email addresses, phone numbers in standard formats, credit card numbers, US Social Security numbers, UK NHS numbers, IBAN codes, and IP addresses.

**Deliberately excluded:** location names — redacting these destroys research data (e.g. "Oxford Street IKEA" becomes "[ADDRESS] IKEA").

### What PII redaction misses

- **Non-Western names** — the spaCy English model has significantly lower recall for names from South Asian, East Asian, African, and Arabic naming traditions
- **Nicknames and diminutives** — informal names like "Bazza", "Deano" are invisible to NER
- **Names that are common words** — "Grace", "Will", "Hope" in ambiguous context
- **Misspelled names** — NER relies on lexical match
- **Dictated contact details** — "john dot smith at company dot co dot uk" is not recognised as an email
- **Phone numbers spoken in words** — "oh seven seven double-oh three six nine"
- **Social media handles, usernames** — not in default entity types
- **UK National Insurance numbers** — no Presidio recogniser
- **Vehicle registrations** — no recogniser

### What PII redaction cannot detect

**GDPR special category data (Article 9):** health conditions, racial or ethnic origin, political opinions, religious beliefs, trade union membership, sexual orientation. No automated tool reliably detects these in conversational speech. They require human review before sharing transcripts externally.

**Indirect identification (GDPR Recital 26):** individually harmless facts that together identify someone — for example, "38-year-old accessibility tester at [employer] in [town] with ADHD" may narrow to one person. Job title combined with employer, rare conditions combined with location, or school names combined with children's ages can all enable re-identification. Automated tools cannot detect these; they require researcher judgement.

### Speaker identification and PII timing

Speaker identification (Stage 5b) sends raw transcript to the LLM **before** PII redaction runs (Stage 7), because it needs names and turn-taking to work correctly. How much depends on the source:

- **A recording with no platform transcript** (Whisper does the transcription): the **whole transcript** is sent, in parts, to work out who is speaking. Until 3 Oct 2026 this was the first 5–8 minutes; reading the whole transcript is what fixed speakers being mislabelled after the opening minutes.
- **Every session**: the first 5 minutes are sent to tell the researcher from the participant and pick up names.

With Ollama (local models), this stays on your machine. With cloud LLM providers, this text is sent unredacted. Redaction applies from Stage 7 on: the analysis stages after it, and the report, use the redacted text.

### Audit trail

`pii_summary.txt` is written to the `.bristlenose/` hidden directory inside the output folder. It contains every original PII value with replacement labels, confidence scores, and timecodes — **this file is a re-identification key and must not be shared outside the research team.** Review it to catch false positives or missed items.

`llm-calls.jsonl` is written to the same `.bristlenose/` directory. Each row records one LLM call's cost, timing, model, and participant code (`p1`, `p2` …) for the cost-forecasting feature. The file does **not** contain transcript text, quotes, or LLM prompt/response bodies. **It is a re-identification key when combined with the transcript files in the same project — must not be shared outside the research team, never include in any export or support bundle.** Mode `0o600` and `O_NOFOLLOW` are enforced. The file is local-only and never transmitted; there is no Bristlenose backend that sees this data. To purge: `rm <project>/bristlenose-output/.bristlenose/llm-calls.jsonl` (deletion of the project folder removes it automatically; see the second exception under "What Bristlenose writes to your machine" for the one case where a copy sits at `<project>/.bristlenose/` instead). Kill switch: `BRISTLENOSE_LLM_TELEMETRY=0` stops new appends. Retention is bounded by `BRISTLENOSE_LLM_CALLS_RETAIN` (default 1000 rows).

### Testing

The test suite includes an adversarial transcript (`tests/fixtures/pii_horror_transcript.txt`) with PII planted across 8 categories designed to stress-test every known weakness in NER-based detection. Expected results are documented in `tests/fixtures/pii_horror_expected.yaml`.

PII redaction is heuristic-based and not guaranteed to catch every instance. Always review the audit summary before sharing transcripts externally.

## Anonymisation boundary

Bristlenose uses two layers of identity: **speaker codes** (p1, p2) and optional **display names** (short names, either set by the researcher or derived from a name found in the recording).

**Always present, never stripped:**

- Speaker codes appear on every quote and in every export. Anonymisation never removes them — they are what lets you trace a quote back to a person using your own records
- The **Send to Miro** and **Send to FigJam** exports carry codes only; display names are never part of either board

**Governed by anonymisation, which is OFF by default:**

- Quote attributions in the report show the display name beside the code, wherever one is set
- The offline HTML export, CSV export, clipboard copy, and video-clip filenames all carry display names
- Turning on **Remove participant names from labels** in the export dialog drops *participant* display names from all of these, leaving codes. Moderator and observer names are kept — they are the research team, not its subjects

So an export shared outside the research team carries participant names unless you turn anonymisation on. Turning it on is what makes quotes safe to paste into a deck or hand to stakeholders without exposing participant identity — and what prevents stakeholders looking participants up, forming biases from names or perceived demographics, or dismissing feedback based on who said it rather than what was said.

**Also contains names:**

- The HTML report file embeds display names in the page source and session table — these help the research team recall who's who ("p3 — Mary — remember, she didn't like the pricing"). Share the `.html` file outside the team and they will see these names
- The sessions grid reveals the **full name**, surname included, as a hover tooltip wherever it differs from the display name
- The Markdown summary includes display names when available
- `people.yaml` in the output directory stores both display names and full names

**Design intent:** Display names are a working tool for the research team (researchers, moderators, observers who were on the call). When findings are presented to a wider audience — product teams, stakeholders, executives — the speaker codes provide the anonymisation boundary. Anonymisation is controlled by a checkbox in the export dialog — **it is off by default**, so an export carries display names unless the researcher ticks it. (An earlier version of this paragraph said the export strips names by default. It does not, and never did: both the query parameter and the dialog checkbox default off. Corrected 25 Aug 2026.)

Moderator and observer names (m1, m2, o1) are not stripped. The boundary is **participant / not-participant**, not team membership: the ethics of anonymisation apply to research subjects, not to colleagues and collaborators. A client-side observer is not on the research team and is still named, because they are not a subject — you may see their clarifying questions attributed in an exported transcript and see them in the people list. They never appear in the Quotes lens, because quotes are participant evidence. See `docs/design-people.md` §E decision 2.

## Serve mode API access control

`bristlenose serve` runs a local HTTP server on `127.0.0.1` (loopback only — traffic never leaves the machine). API endpoints serve research data: participant names, interview quotes, themes, sentiment analysis, and media files.

**Request validation token:** Each server instance generates a random 32-byte token (`secrets.token_urlsafe`, 256 bits of entropy) at startup. If `_BRISTLENOSE_AUTH_TOKEN` is set in the process environment, it overrides the random token — this path exists so CI test fixtures can pin a known token and so `uvicorn --reload` can preserve session continuity across code saves. A future hardening task will gate this override behind an explicit `BRISTLENOSE_DEV_MODE=test` flag so production serve runs ignore environment tokens inherited from the parent shell; tracked in project planning. The token is:

- Kept in process memory (and exported to the process environment for reload recovery) — never written to disk
- Injected into the SPA HTML served to the browser
- Printed to stdout only when the desktop app hosts the server, for it to capture (a CLI `serve` never prints it; the desktop keeps the line out of its own diagnostics)
- Required as `Authorization: Bearer <token>` on all `/api/*` and `/mcp/*` requests (media routes are protected by a path-traversal guard and extension allowlist instead — `<video>` elements cannot send headers)
- Exempt for `/api/health` (version/status only, no project data), `/report/*`, and a browser-shaped `GET /mcp/` (a static explainer page carrying directions only — no project data, no token). `/report/*` is not only static assets: the SPA page it serves **carries the token** (`window.__BRISTLENOSE_AUTH_TOKEN__`) and sets the `bristlenose_auth` cookie, so anything that can read `/report/` can call the API. That is why the page must never be readable from another origin — see *DNS rebinding* below. Its files come only from the output directory's `assets/`. After a failed or cancelled run, `/report/` answers with a status page carrying the structured cause (category, stage, provider, a bristlenose-constructed message — see the privacy contract under *Event log* above) and never the log: before 28 Sep 2026 it appended the last 4 KB of `bristlenose.log`, which holds absolute paths and input filenames

**DNS rebinding:** a web page on an attacker's domain can have that name re-resolved to `127.0.0.1`, after which the browser treats the loopback server as same-origin with the attacker's page. CORS never fires, because there is no cross-origin request, and the token is no defence, because `/report/` hands it out. Serve therefore refuses (HTTP 400) any request whose `Host` header is not `127.0.0.1`, `localhost` or `[::1]`, on any port. A page cannot forge `Host`, and a rebound page's `Host` still names the attacker's domain. The check is the outermost middleware, so it runs before routing, authentication, `/mcp/`, `/admin/` and `/media/`. Before 28 Sep 2026 only `/mcp/` had it: a rebound page could read the SPA HTML, take the token and cookie, and read `/api/*`. On the Developer-ID build it could also read the `/admin/` panel.

**Requests from another local port:** cookies ignore the port, so a page served by any other local web server on `127.0.0.1` would have the `bristlenose_auth` cookie sent with its requests, even though it cannot read the answers. The cookie exists only for the report's own file downloads, so serve honours it only for `GET`/`HEAD` and refuses it when the browser marks the request as coming from another origin (`Sec-Fetch-Site: same-site` or `cross-site`). Before 28 Sep 2026 such a page could start an AutoCode run, accept or deny its proposals, or disconnect Miro. The `Authorization` header, which only the report itself holds, is unaffected.

**MCP endpoint (`/mcp/`):** present when the `bristlenose[mcp]` extra is installed (always, in the macOS app's bundled sidecar); the auth prefix is enforced even when it isn't (fail closed). When the desktop injects a scoped MCP token, `/mcp` validates against that token alone and it opens nothing else; without one (the CLI), `/mcp` accepts the single server token. Bearer-only — the browser auth cookie deliberately does not authenticate it. The MCP SDK's DNS-rebinding protection is active (loopback-only allowed hosts and origins). Tools are read-only and take no filesystem paths (pinned by an input-schema test); participant names follow the project's Anonymise switch (codes-only when it is on), and the only path to the persons table is grounding's gated resolver.

**What this protects against:** Opportunistic API scraping by unrelated local processes. A process that doesn't know the token cannot call `curl http://127.0.0.1:8484/api/projects/1/quotes` — the request returns 401.

**What this does not protect against:** A determined attacker with same-user privileges who fetches the HTML first, extracts the token, and then calls the API. The token is a defence-in-depth speed bump, not an authentication boundary. The real security boundary is OS-level process isolation. This is the standard approach for localhost development servers (VS Code, JupyterLab, Electron apps).

**No TLS:** Serve mode uses HTTP on the loopback interface. Traffic on `127.0.0.1` never hits a network interface, NIC, switch, or router. It cannot be intercepted by network-based attackers. TLS is not used because the loopback interface is not routable — adding TLS would add certificate management complexity without security benefit for same-machine communication.

**Additional protections:**

- **CORS:** `allow_origins=[]` blocks all cross-origin browser requests
- **Media allowlist:** `/media/` serves recordings only — the audio and video formats ingest accepts (`.mp4`, `.mov`, `.wav`, `.mp3`, etc.) — behind a path-traversal guard that also refuses every dot-directory, so `.bristlenose/` is unreachable. Transcripts, subtitles, `.docx` and images are refused. Before 28 Sep 2026 the list also admitted `.txt`, `.docx`, `.srt`, `.vtt` and images, so with PII redaction on, the unredacted transcript under `transcripts-raw/` was one unauthenticated request away
- **Desktop environment scrubbing:** The macOS app passes only essential environment variables (`PATH`, `HOME`, `LANG`, etc.) to the Python subprocess — no cloud tokens, database passwords, or Xcode debug variables
- **Auditable CI suppressions:** every suppression in the Playwright e2e gate is source-controlled, justified inline with a register ID, and indexed in `e2e/ALLOWLIST.md` with a category and tracker — so the distinction between "CI lubricant we learned to live with" and "real product debt" stays visible over time
- **Debug verbosity is opt-in and double-gated:** unhandled server exceptions always log a traceback to `bristlenose.log`, but the response body returns the generic `Internal Server Error` message by default. Setting `BRISTLENOSE_DEBUG_500=1` returns the traceback in the response body only when the server is also started with `dev=True` (i.e. `bristlenose serve --dev` or a development sidecar build). A shipped sidecar bound to a researcher's laptop ignores the env var. Useful for diagnosing sandbox / packaging issues; not intended to be set in production. See `docs/design-desktop-asset-serving.md`.

## Output files

Bristlenose creates output inside the input folder (`<folder>/bristlenose-output/` by default). Output includes:

- Raw and optionally PII-redacted transcripts
- Intermediate JSON (consumed by `bristlenose serve` to re-open the project without re-running the pipeline)
- HTML report, Markdown summary, CSV of quotes
- `people.yaml` with participant display names

These files persist until you delete them. Bristlenose does not automatically clean up output directories. If your research data is sensitive, manage these files according to your organisation's data-handling policy.

## Vulnerability management

Bristlenose uses automated scanning to detect known vulnerabilities in dependencies:

- **Python** — `pip-audit` runs on every CI build (informational: a finding is reported, not blocking)
- **JavaScript** — `npm audit` runs on every CI build; for the dependencies that ship in the app and in reports (`npm audit --omit=dev`) a finding fails the build, and the full audit including build-time tools is informational
- **Static analysis** — CodeQL (`security-extended` suite) runs on every push and weekly
- **Dependency updates** — Dependabot opens PRs weekly for both Python and JavaScript dependencies
- **Secret scanning** — gitleaks pre-commit hook locally and in CI on every push and pull request; GitHub server-side scanning on the remote

**Remediation targets:**

| Severity | Direct dependencies | Transitive dependencies |
|----------|-------------------|------------------------|
| Critical | Patch within 7 days | Patch within 7 days if fix available; track in pinned issue if not |
| High | Patch within 30 days | Patch within 30 days if fix available; track in pinned issue if not |
| Medium/Low | Next scheduled release | Review quarterly |

Transitive dependencies with no upstream fix (e.g. advisories in torch or protobuf that only affect training workloads, not Bristlenose's inference-only usage) are reviewed at the quarterly dependency review. None is suppressed today.

**SBOM:** CycloneDX Software Bills of Materials for both Python and JavaScript are generated on every CI build and available as build artifacts.

## Reporting a vulnerability

If you find a security issue, please email **security@bristlenose.app** with a description of the vulnerability and steps to reproduce. You should receive a response within 7 days.

Please do not open a public GitHub issue for security vulnerabilities.
