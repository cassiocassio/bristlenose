---
status: partial
last-trued: 2026-10-13
trued-against: HEAD@main (eb8509e1, 030b568b) on 2026-10-13
---

## Changelog

- _2026-10-13_ — trued up: a dated banner records the PID-file trust model, the damaged-file copy, the bookmark scope leak and the measured rename-following; no finding renumbered. Anchors: `ac1415fc`, `eb8509e1`, register rows 21–25, 35–40.

# Desktop App Security Audit — March 2026

> **Trued 28 Sep 2026 (--topic serve file routes)** — Attack Surface item 10 said the server middleware was confirmed clean; four exposures were found and fixed behind the same guards on 28 Sep, recorded as a postscript under the item with the original verdict kept. The "Bearer token auth" row now names the `Host` check and the recordings-only `/media/` guard. **Known stale, not trued this pass (different topic):** Blocker #2 and Constraint #16 / Opportunity O still describe App Sandbox as in progress (it has shipped since 0.20.0); #13 / Opportunity M's `CFBundleVersion = 1`; Opportunity I (consent dialog — shipped, see #4); the Swift file and call-site counts in Attack Surface items 1–2.

> **Trued 4 Sep 2026 (--topic keychain)** — the Keychain row records the login-keychain copy the app now keeps of each CLI-shared key (a deliberate widening: readable past macOS's ACL dialog, which the data-protection item never was), the environment-scrubbing row stops saying "no cloud tokens" (the Miro token is injected), and the Settings row's "prompt-free" is scoped to the app's own items. Attack-surface item 3 now points at the row rather than restating it. Front-matter added; this audit had none.

> **Trued 13 Oct 2026 (--topic lifecycle, Mac half)** — four observations from the 12 Oct lifecycle work and its review, none a new finding number: **(a)** the orphan-attach PID file (`<App Support>/Bristlenose/pids/<uuid>.pid`) is now `"<pid>\n<start-token>"` and its verdict is three-valued; an *indeterminate* read (libproc refused, or the `noStartToken` sentinel) never upgrades a pid to "ours" and never deletes the file — a verifier that cannot verify must not act (`PipelineRunner.ownedRunVerdict`, `ac1415fc`, `eb8509e1`). Finding #7's "sandbox blocks process enumeration" is still true for `proc_listpids`; `proc_pidinfo` on a known pid works under the sandbox, measured. **(b)** A `projects.json` that fails to decode is kept beside the original as `projects.json.damaged-<timestamp>` — it holds the same folder paths and display names as the live file, in the same Application Support directory, so no change of sensitivity, but a second copy. **(c)** `ProjectIndex.resolveBookmark` starts a security scope it never stops, at launch and on volume mount; the per-activation multiplier was removed (`eb8509e1`), the base leak remains, bounded by relaunch (register row 39). **(d)** Measured 13 Oct 2026: a security-scoped extension follows a same-volume Finder rename of the granted folder, so following a rename needs no new grant; a move into the Bin is deliberately not followed (`ProjectIndex.isInTrash`). Register: `design-lifecycle-failure-modes.md` rows 21–25, 35–40.

> **Trued 7 Jun 2026** — reconciled the desktop credential surface to the data-protection keychain migration (`8b2ef51`, 2 Jun): the Keychain rows below now reflect `kSecAttrAccessibleAfterFirstUnlock` + `kSecUseDataProtectionKeychain` + team-scoped `keychain-access-groups` + **deliberate iCloud Keychain sync** (which *reverses* Opportunity S). The LLM Settings tab's new eager all-providers Keychain read (provider-resolution slice, `1fe904e`) is enumerated as a cleared item, and the verdict cache now also holds a sticky `.outOfCredit`. Opportunity B (PID-before-zombie-kill) marked obviated by Finding #7. See `design-keychain.md` for the storage-model detail.

> **Trued 1 May 2026** — Track A A2 lands `com.apple.security.network.server` for the Debug host (`49cb600`), unblocking sandboxed sidecar `bind()` on 127.0.0.1:9131. Distribution Blocker #2 status updated; Constraint #17 cross-references the now-shipped sandbox entitlement set; new "What's Already Strong" row for sandboxed-sidecar bind verification.

> **Trued 30 Apr 2026** — Beat 3 + 3b first-run round of fixes: Finding #12 (Ollama URL accepts arbitrary HTTP) and Opportunity G closed by the desktop GUI hardwire (commit `dbd54ec`); new auth-check trust surface enumerated under "What's Already Strong" (verdict cache, TTL gate, privacy-marked logging); HTTP-only Ollama detection ✅ row added.

> **Trued 28 Apr 2026.** Multiple Distribution Blockers and Medium gaps shipped in Track C C0–C3 plus the SECURITY #5/#8 unblocker; rows below flipped to ✅ with commit anchors. Constraint #17 (Hardened Runtime entitlement) reframed: DLV is empirically required (Python.framework's nested `_CodeSignature/` seal is the binding reason), not "kept defensively". Distribution Prep row H ("Code signing + notarization CI pipeline") is half-done, half-rejected: code signing shipped, notarisation rejected for the App Store-only path. Canonical post-Track-C docs: `design-desktop-python-runtime.md` (sidecar mechanics, entitlements, signing), `design-modularity.md` (channels), `desktop/scripts/build-all.sh` (orchestrator).

Comprehensive security review of the macOS desktop app (`desktop/Bristlenose/`), combining:
- Internal security review agent (attacker/blocker/defender personas)
- Apple's official guidelines (Sandbox, Hardened Runtime, ATS, Keychain, Notarization)
- DASVS (Desktop Application Security Verification Standard, AFINE Nov 2025)
- Community patterns (WKWebView+localhost, PyInstaller sidecar, Tauri comparison)
- Third-party tooling (Semgrep, Objective-See, SwiftLint)

**Items from this audit are prioritised in `docs/private/100days.md`** — see §6 Risk, §11 Operations, §12 Legal/Compliance.

---

## What's Already Strong

| Area | Assessment | Evidence |
|------|------------|----------|
| Keychain credential storage | Excellent | Native Security.framework, **data-protection keychain** (`kSecUseDataProtectionKeychain`, `kSecAttrAccessibleAfterFirstUnlock`, team-scoped `keychain-access-groups`; **`kSecAttrSynchronizable` = iCloud Keychain sync by design** — a revocable credential that survives a damaged login keychain), no biometric ACL, no plaintext fallback (migration `8b2ef51`, 2 Jun 2026; see `design-keychain.md`). **C3 (Apr 2026)**: Swift reads Keychain at sidecar launch and injects `BRISTLENOSE_<PROVIDER>_API_KEY` env vars; the sandboxed sidecar never reaches `MacOSCredentialStore`. `credentials_macos.py` remains the CLI-Mac happy path. **4 Sep 2026:** the five CLI-shared keys (`KeychainHelper.sharedWithCLI`) also have a **login-keychain copy** — file-based, non-synchronizable, ACL trusting the app and `/usr/bin/security` — so `bristlenose run` in a terminal reads the same key. A deliberate widening: that copy is readable past macOS's ACL dialog, which the data-protection item never was (measured, `design-keychain.md` §"One keyspace, two keychains"). Reads are quiet by default; only Settings ▸ LLM Provider may raise the dialog. See `design-desktop-python-runtime.md` §"Credential flow" |
| Environment scrubbing | Excellent | Sidecar receives an allowlisted env dict. No DYLD. **One cloud token:** `overlayMiroToken` injects `BRISTLENOSE_MIRO_ACCESS_TOKEN` whenever a Miro token exists (`BristlenoseShared.swift`), and the stdout redactor matches LLM key shapes only — recorded as open in `design-keychain.md` §Secret-leak defences. **API keys are now intentional, allowlisted entries** (`BRISTLENOSE_<PROVIDER>_API_KEY`) fetched by Swift from Keychain at spawn time — keys live in-process only; no disk write |
| Bearer token auth | Strong | 256-bit random token per instance on `/api/*` and `/mcp`, CORS blocks cross-origin, `LoopbackHostMiddleware` refuses non-loopback `Host` (DNS rebinding, which CORS cannot see; since 28 Sep 2026). `/media/` and `/report/<file>` carry no token and go through `_contained_path` — recordings only / `assets/` only, dot-directories refused (since 28 Sep 2026; see item 10's postscript) |
| JS bridge design | Strong | All 5 `callAsyncJavaScript` sites use parameterised `arguments:` dicts. Zero `evaluateJavaScript` calls |
| Ephemeral WKWebView | Strong | `.nonPersistent()` data store per project — no cross-project leakage |
| SecurityChecklist.swift (retired) | Served its purpose | A compile-time gate: each open audit finding was a `#warning` in Debug and an `#error` in Release, so no Release archive could be built while one stayed open. All seven were fixed by May 2026 and the empty file was deleted on 15 Dec 2026 (`e5f91e2d8`). The pattern is worth reusing for a future blocking finding |
| No phone-home | Major differentiator | Zero telemetry, zero phone-home, zero crash reporting — nothing is reported to us. Distinct from "nothing leaves the machine", which is false: the analysis is an outbound provider call. Ollama escape hatch for those who need the stronger claim |
| Settings auth-check trust surface | Strong | Beat 3 round-trip key validation (`LLMValidator.swift`, `LLMSettingsView.swift`). Verdict cache stores 8-byte SHA256 hash + verdict only — no key material. 60s TTL gate caps outbound traffic (verified by `LLMValidatorTests.swift`). All `os.Logger` calls covering `error.localizedDescription` are `privacy: .private`. Provider-specific HTTP semantics (Anthropic 4xx-not-401-is-online forward-compat, Azure 404 → invalid, OpenAI standard codes). User-facing disclosure in `SECURITY.md` §"Data leaves your machine only when" item 2. **Provider-resolution slice (7 Jun, `1fe904e`)**: the tab now eagerly reads *all* providers' Keychain entries on open (was selected+active) to paint the status board — more keys read into process memory on open, but none logged and Gemini's key-in-URL stays `privacy: .private`; the read of the app's own items is prompt-free on the data-protection keychain (Team-ID validation, not binary hash); since 4 Sep 2026 the same board is the one reader allowed to raise the *login*-keychain dialog, once per item `bristlenose configure` created (`interaction: .allowed`). Verdict cache gained a sticky `.outOfCredit` (402) value alongside `.ok`/`.invalid` — still hash+verdict+timestamp, no key material |
| Ollama URL hardwired in desktop GUI | Strong | Trust-boundary closure (commit `dbd54ec`, 30 Apr 2026). Settings shows static read-only `localhost:11434`; no editable field. CLI/CI override path preserved via parent-process `BRISTLENOSE_LOCAL_URL` env var (`ServeManager.swift:351-357`, `BristlenoseShared.swift:122-127`). Replaces what would otherwise be a social-engineering footgun (paste an attacker URL → silent transcript exfil) |
| Ollama detection HTTP-only | Strong | First-run install/probe via `OllamaSetupSheet.swift` uses HTTP GET `127.0.0.1:11434/api/tags` exclusively. No `Process()` exec, no `/usr/sbin/lsof`, no `/Applications/Ollama.app` filesystem polling — sandbox-clean and Homebrew-friendly. `failureMessage(for:)` catalogues `URLError.notConnectedToInternet` / `.timedOut` / `.cannotConnectToHost` |

---

## Challenges Found

### Distribution Blockers

| # | Challenge | Status | 100days |
|---|-----------|--------|---------|
| 1 | ~~No code signing or notarization~~ ✅ **CODE SIGNING DONE — C2 (`cd04ee9`, `0db0b28`); NOTARISATION REJECTED for App Store path (`1ee30eb`)** — Per-Mach-O Apple Distribution signing on every binary in the bundle. ExportOptions declares both `signingCertificate` (Apple Distribution) and `installerSigningCertificate` (Mac Installer Distribution). `notarytool` only accepts Developer ID, not Apple Distribution; App Store flow validates server-side after upload via App Store Connect. Developer ID notarytool flow preserved as deferred future-state in `design-desktop-python-runtime.md` §"Deferred — Developer ID flow" | §11 Must |
| 2 | App Sandbox disabled in Release (`ENABLE_APP_SANDBOX = NO`) | 🟡 **Track A in progress** — Debug-only sandbox-on landed across A1 (29 Apr), A1c (30 Apr), A2 (1 May `49cb600`). Empirical Debug entitlement floor: `app-sandbox` + `network.client` + `network.server` + `files.user-selected.read-write` (host) + `inherit` + `cs.disable-library-validation` (sidecar). Beats 1 + 3 reachable end-to-end; beats 6+ gated by an unrelated stale `PipelineRunner.findBristlenoseBinary()` code path (not migrated to `SidecarMode.resolve()` when C1 landed). Release flip pending A4/A6 (file-access + doctor probes) and the PipelineRunner migration. See `design-desktop-python-runtime.md` §"Entitlement table" for the empirical justification text. | §12 Must |
| 3 | ~~No Privacy Manifest (`PrivacyInfo.xcprivacy`)~~ ✅ **DONE — C4 (`765b111`..`f6c3170`, 28 Apr 2026)**. Host manifest at `Contents/Resources/` covers SwiftUI shell + FFmpeg; sidecar manifest at `Contents/Resources/bristlenose-sidecar/` covers embedded Python + 222 `.so` files. Single sidecar bundle-root manifest (per-package sub-manifests rejected as gold-plating after symbol-sweep triage). Build pipeline rejects archives missing either file or failing `plutil -lint`. See `docs/design-desktop-python-runtime.md` §"Privacy manifest coverage (C4)" | §12 Must |
| 4 | No AI data disclosure dialog | ✅ Done — `AIConsentView.swift` shipped C3, gates serve start until version acknowledged | §6 Must |
| 5 | ~~PyInstaller sidecar unsigned nested binaries~~ ✅ **DONE — C2 (`sign-sidecar.sh`)** — parallel per-binary loop signs all 240 inner `.dylib`/`.so`/framework binaries plus the outer Mach-O under one Apple Distribution identity. Note (28 Apr retest, `8cfd2ee`): per-Mach-O resigning is **necessary but not sufficient** to drop `cs.disable-library-validation` — Python.framework's internal `_CodeSignature/` seal is read by AMFI at dlopen and presents an identifier that doesn't match our Team ID. DLV stays. The empirical comment in `desktop/bristlenose-sidecar.entitlements` is the procurement-relevant record | §11 Must |

### Security Gaps — Medium

| # | Challenge | File | 100days |
|---|-----------|------|---------|
| 6 | ~~Navigation allows any localhost port~~ ✅ **DONE — SECURITY #8 (`fdf90dc`, `92a1d36`)** — `WebView.swift` now restricts navigation to `127.0.0.1` on the assigned serve port only; external opens go to `NSWorkspace.shared.open()`; port-mismatch rejections logged | `WebView.swift` (was: `:170`; now `:163, :266`) |
| 7 | ~~Zombie cleanup kills arbitrary PIDs without process name verification~~ ✅ **OBVIATED — A6 redesign (May 2026)** — host no longer enumerates orphans (sandbox blocks `proc_listpids` anyway). Sidecar self-terminates on parent-death via `os.getppid()` polling in `bristlenose/server/lifecycle.py`; host uses `bind(0)` so a slow-dying orphan can't collide. Whole `killOrphanedServeProcesses` + libproc helpers deleted (~150 lines). Earlier SECURITY #5 / libproc swap is no longer in the tree | `ServeManager.swift`, `bristlenose/server/lifecycle.py` |
| 8 | No Content Security Policy on WKWebView | WebView config | §6 Should |
| 9 | ~~SecurityChecklist.swift stale (items #1, #3, #7 resolved but listed)~~ ✅ **DONE — file deleted (`e5f91e2d8`, 15 Dec 2026)**: no `#warning`/`#error` was left in it (#5/#8 went in `fdf90dc` and `823f9be`). See Opportunity C | `SecurityChecklist.swift` (deleted) | §6 Should |

### Security Gaps — Low

| # | Challenge | 100days |
|---|-----------|---------|
| 10 | ~~Auth token prefix (8 chars) logged to stdout~~ ✅ **FIXED — C3 (`8a41f60`, `c17954d`)** | Runtime log redactor in `ServeManager.handleLine` masks Anthropic/OpenAI/Google key shapes (Azure deferred, pre-beta re-audit); source-level `check-logging-hygiene.sh` CI gate prevents Swift-side regressions. Auth-token parse runs before redaction so base64url tokens can't collide |
| 11 | Hardcoded dev paths in release binary (`~/Code/bristlenose/...`) | §6 Should (new) |
| 12 | ~~Ollama URL accepts arbitrary HTTP without warning~~ ✅ **DONE — first-run branch (`dbd54ec`, 30 Apr 2026)** — chosen mitigation was hardwire-not-warn (stronger than the original ticket): the editable URL field was removed from the desktop GUI entirely, replaced with a static `localhost:11434` display. CLI/CI override via parent-process `BRISTLENOSE_LOCAL_URL` env var only. Closes the trust boundary that would otherwise allow a social-engineered user to paste an attacker URL and silently exfiltrate transcripts over plain HTTP. Anchor: `LLMSettingsView.swift:331-348`, `ServeManager.swift:351-357` |
| 13 | CFBundleVersion = 1 (blocks Sparkle/App Store updates) | §11 Should |
| 14 | PyInstaller malware association → AV false positives | §11 Should |
| 15 | Bundled fallback API key extractable from binary | §6 Should |

### Architectural Constraints

| # | Constraint | Why It's Hard |
|---|-----------|---------------|
| 16 | Sandbox vs subprocess spawning | Python sidecar, arbitrary directory access, dynamic localhost ports. Requires security-scoped bookmarks + XPC |
| 17 | ~~Hardened Runtime vs Python JIT: `com.apple.security.cs.allow-unsigned-executable-memory` required~~ ✅ **FIXED — C0 (`7d121fa`)**: empirically not required. Single entitlement `com.apple.security.cs.disable-library-validation` is sufficient. `allow-unsigned-executable-memory` and `allow-jit` both unnecessary (ctranslate2 excluded; MLX runs on Metal GPU kernels). **DLV is empirically required (28 Apr retest, `8cfd2ee`), not "kept defensively":** PyInstaller's bundled Python.framework carries an internal `_CodeSignature/` seal AMFI reads at dlopen, distinct from the per-binary signatures applied by `sign-sidecar.sh`. See `design-desktop-python-runtime.md` §"Why DLV survives unified-identity signing" — this is the procurement talking point: every Mach-O in the bundle is signed under our Apple Distribution identity (Z56GZVA2QB), DLV exists to defer to Apple's own framework seal layout, and the future-work to drop it is `codesign --force` on the framework directory as a unit |
| 18 | No DASVS audit done | The right standard for desktop apps (not MASVS/ASVS). 150+ requirements across 12 domains |

---

## Opportunities — Quick Wins (< 1 day each)

| # | Opportunity | Effort | Impact |
|---|-------------|--------|--------|
| A | Port-restrict navigation policy | ~10 lines | Closes SECURITY #8 |
| B | ~~Verify PID before zombie kill~~ ✅ **OBVIATED** — the A6 zombie-cleanup redesign removed host-side process enumeration entirely (the sidecar self-terminates via a parent-death watcher); the libproc PID-verify helper was deleted. See Finding #7. | — | — |
| C | ~~Clean up SecurityChecklist.swift (remove #1, #3, #7)~~ ✅ **DONE — file deleted (`e5f91e2d8`, 15 Dec 2026)** — every item had been resolved, so the file held only comments; its own header said to delete it once empty | Trivial | Clearer release gate |
| D | Wrap dev paths in `#if DEBUG` | Trivial | No info disclosure |
| E | Strip token prefix from release logs | 1 line | No token fragment in Console.app |
| F | Add `NSAllowsLocalNetworking` to Info.plist | Config | Correct ATS (not implicit via sandbox-off) |
| G | ~~Warn on non-localhost Ollama URL~~ ✅ **DONE — first-run branch (`dbd54ec`)** — closed by Finding #12 hardwire. Stronger mitigation than warn (no editable field at all in the desktop GUI). |
| H1 | ~~Broaden `MacOSCredentialStore` subprocess exception handling for sandbox-denied cases~~ ✅ **DONE — C3 (`f44ac52`)** | 1 commit | `credentials_macos.py` `get`/`set`/`delete` now also catch `FileNotFoundError` / `PermissionError` / `OSError` alongside `CalledProcessError`, with DEBUG-level diagnostic logging. Sandbox regressions surface as "No API key configured" rather than unhandled tracebacks |
| H2 | ~~Source-level logging-hygiene CI gate~~ ✅ **DONE — C3 (`c17954d`)** | 1 script | `check-logging-hygiene.sh` scans Swift for credential-shaped interpolations without `privacy: .private` markers; wired as `build-all.sh` pre-flight step 1a |
| H3 | ~~Bundle-data coverage gate~~ ✅ **DONE — C3 (`673ddee`, BUG-6)** | 1 script | `check-bundle-manifest.sh` AST-parses the PyInstaller spec, walks the source tree, fails closed on any runtime-data directory missing from `datas`. Prevents the BUG-3/4/5 class (React SPA, codebook YAMLs, llm/prompts shipped missing because Analysis only discovers `.py` imports) |

## Opportunities — Distribution Prep

| # | Opportunity | Effort | Impact |
|---|-------------|--------|--------|
| H | ~~Code signing + notarization CI pipeline~~ ✅ **CODE SIGNING DONE** (C2 `cd04ee9` + 28 Apr `1ee30eb` end-to-end fixes); **notarisation rejected for App Store path** — server-side validation by App Store Connect after upload replaces it | done | Distribution unblocked via App Store flow |
| I | First-run AI data consent dialog | 1 day | Apple Guideline 5.1.2(i) compliance |
| J | ~~Privacy Manifest (`PrivacyInfo.xcprivacy`)~~ ✅ **DONE — C4 (28 Apr 2026)** | done | App Store requirement |
| K | Inject CSP via WKUserScript | Half day | Restrict script sources in WKWebView |
| L | DASVS Level 1 checklist audit | 2-3 days | Purpose-built standard for desktop apps |
| M | Build number auto-increment | CI | Unblocks Sparkle and App Store |

## Opportunities — Longer-Term

| # | Opportunity | Notes |
|---|-------------|-------|
| N | Custom URL scheme (`bristlenose://`) | Eliminates localhost attack surface entirely (Tauri pattern). Major refactor |
| O | App Sandbox migration | Security-scoped bookmarks, XPC sidecar. Major architecture work |
| P | Semgrep CI (Swift experimental + Python mature) | Catches injection, path traversal, insecure crypto |
| Q | Objective-See QA (KnockKnock + LuLu) | Verify system footprint pre-release |
| R | AV false-positive testing | PyInstaller bundles get flagged |
| S | ~~`kSecAttrAccessibleWhenUnlockedThisDeviceOnly`~~ | ❌ **REVERSED (2 Jun 2026)** — shipped the *opposite*: `kSecAttrAccessibleAfterFirstUnlock` + `kSecAttrSynchronizable: true`, so keys **do** sync via iCloud Keychain *by design* (a user's own revocable credential; `*ThisDeviceOnly` can't sync). Kept as the reasoning trail — a reviewer asking "why do keys sync?" should land on the data-protection-keychain rationale in `design-keychain.md`, not implement this. |

---

## Attack Surface — Confirmed Clean

1. All 12 Swift source files — zero `evaluateJavaScript`, `NSAppleScript`, `osascript`, `shell=True`
2. `callAsyncJavaScript` — 5 call sites, all use parameterised `arguments:`
3. Keychain — see the "Keychain credential storage" row in §What's Already Strong (one statement, not two; the pair drifted apart once)
4. Subprocess spawning — 2 `Process()` instances, neither uses shell mode
5. WKWebView — ephemeral data store, main-frame-only user scripts, navigation delegate with origin restriction
6. Bridge messages — typed dictionary lookups with safe casting (`as? String`, `as? Bool`)
7. I18n locale handling — allowlist prevents path traversal
8. Find pasteboard — validates non-empty string
9. UserDefaults — no sensitive data
10. Server middleware — bearer token, CORS, media extension allowlist, path traversal guard

    > **Postscript, 28 Sep 2026 — this verdict did not hold.** With these guards in place, four exposures were found and fixed: `/report/<path>` served the whole output dir, including `.bristlenose/pii_summary.txt`, and `..%2F` escaped it ("serve no longer hands out the pii re-identification key on /report/ without a token"); `/media/`'s allowlist admitted `.txt`/`.docx`/`.srt`/`.vtt`/images, so the pre-redaction `transcripts-raw/*.txt` was unauthenticated ("/media/ serves recordings only, no longer the unredacted transcript"); the status page on `/report/` showed the last 4 KB of `bristlenose.log` ("status page no longer shows the run log to unauthenticated callers"); and a DNS-rebound page could read the token-bearing SPA HTML and then `/api/*` and `/admin` ("serve refuses any non-loopback host, closing dns rebinding"). The lesson for the next audit: an allowlist is only as good as the list, and "path traversal guard" says nothing about what the root *contains*. Current model: `docs/design-localhost-auth.md` §"As built".

---

## Consent Audit Trail (DPIA anchor)

The AI-disclosure sheet (`AIConsentView`, Apple Guideline 5.1.2(i)) records an
acknowledgement entry every time the user acts on the disclosure. This is the
evidence a customer's DPIA (GDPR Art. 35) cites to show informed consent was
obtained before any interview data reached an LLM.

- **Location**: `UserDefaults` (standard suite), key `consentLog` — an array of
  entries. Written by `AIConsentView.recordConsent(action:)`. Local to the
  machine; never uploaded, exported, or included in any support bundle
  (consistent with the local-first model — same discipline as the
  re-identification keys in `.bristlenose/`).
- **Schema**: each entry is a flat `[String: String]` with four fields —
  `version` (consent-disclosure version acknowledged), `date` (ISO 8601),
  `provider` (the active provider at acknowledgement time), `action`
  (`continue` / `ollama` / `switch`).
- **Semantics**: the entry records *acknowledgement of the disclosure*, not an
  activation event. `provider` reflects the active provider when the user
  acknowledged (the cloud default if nothing was switched); a `continue` entry
  does not assert that a provider was activated on that click.
- **Retention**: unbounded and local-only — entries accumulate across consent
  versions and are cleared only by resetting the app's defaults (e.g. deleting
  the app's preferences). No automatic pruning.
- **Threat model**: a user with shell access can edit `consentLog` directly,
  but such a user already has direct access to all research data on the
  machine. The record protects against *uninformed* use, not determined
  circumvention (see the docstring on `recordConsent`).

---

## Relevant Standards & Tools

| Standard/Tool | Applicability | Link |
|---------------|---------------|------|
| **DASVS** (AFINE, Nov 2025) | Primary — purpose-built for desktop apps | [github.com/afine-com/DASVS](https://github.com/afine-com/DASVS) |
| **Apple App Review Guidelines** | Mandatory for App Store | [developer.apple.com](https://developer.apple.com/app-store/review/guidelines/) |
| **Semgrep** (Swift + Python) | Static analysis | [semgrep.dev](https://semgrep.dev) |
| **Objective-See** (LuLu, KnockKnock) | QA testing | [objective-see.org](https://objective-see.org/tools.html) |
| **OWASP MASVS** | Reference only (mobile, not desktop) | [mas.owasp.org](https://mas.owasp.org/MASVS/) |

### Key Sources

- [DASVS — Desktop Application Security Verification Standard](https://github.com/afine-com/DASVS)
- [DASVS Introduction (AFINE)](https://afine.com/desktop-application-security-standard-introducing-dasvs)
- [Apple Guideline 5.1.2(i) — AI Data Sharing (TechCrunch)](https://techcrunch.com/2025/11/13/apples-new-app-review-guidelines-clamp-down-on-apps-sharing-personal-data-with-third-party-ai/)
- [PyInstaller macOS Code Signing Recipe](https://github.com/pyinstaller/pyinstaller/wiki/Recipe-OSX-Code-Signing)
- [Signing and Notarizing a Python macOS App (haim.dev)](https://haim.dev/posts/2020-08-08-python-macos-app)
- [Tauri Security Architecture](https://medium.com/tauri-apps/we-want-smaller-faster-more-secure-native-apps-77222f590c64)
- [Secure WebView Implementation (Securing.pl)](https://www.securing.pl/en/secure-implementation-of-webview-in-ios-applications/)
- [App Sandbox](https://developer.apple.com/documentation/security/app-sandbox)
- [Hardened Runtime](https://developer.apple.com/documentation/security/hardened-runtime)

---

*Generated 24 Mar 2026 by security review agent (attacker/blocker/defender) + web research.*
