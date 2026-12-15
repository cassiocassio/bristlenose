---
status: current
last-trued: 2026-12-15
previous-trued: 2026-11-26
trued-against: HEAD@main (aacec42a7) on 2026-12-15
---

# Desktop Python Runtime — sidecar mechanics

How the Mac app carries, signs, starts and talks to its bundled Python: the **sidecar**. Mac-specific mechanics only; what ships on which channel and why is in [`design-modularity.md`](./design-modularity.md).

The doc has three parts. **Part 1** is the shape of the thing on one page: start there. **Part 2** is the current mechanics, one section per concern. **Part 3** is history: the April 2026 spike results, retests, superseded plans and the changelog, kept as written. Notes marked _Checked 15 Dec 2026_ record where the text and the tree disagreed when this doc was restructured.

---

# Part 1 — Start here

## The sidecar in one page

**What it is.** The Mac app is two programs. The window you see is a SwiftUI app. Behind it, the analysis pipeline and the report server are the same Python code the CLI runs, frozen by PyInstaller into a folder, `bristlenose-sidecar/`, that lives inside `Bristlenose.app/Contents/Resources/`. That folder holds its own CPython 3.12, every library it needs, and one executable, `bristlenose-sidecar`, which takes the same commands as `bristlenose` on the command line.

**Why it is a separate process.**

- **One codebase.** The Mac app and the CLI run the same Python, with no Mac fork. Anything Mac-specific is resolved by Swift and handed over as an environment variable (the no-fork principle in `design-modularity.md`).
- **The report is a web app.** The sidecar runs `bristlenose serve`, a FastAPI server on `127.0.0.1`, and the app shows it in a WKWebView. Runs are a second kind of sidecar process, `run <folder> --no-serve`.
- **Isolation.** A crash or a hung run in Python does not take the window down, and the app can kill and restart it.
- **The sandbox carries over.** The sidecar is a child of the sandboxed app and inherits its sandbox (`com.apple.security.inherit`), so it asks for no file or network rights of its own.

**How it is built.** `desktop/scripts/build-sidecar.sh` makes a fresh virtual environment, `.venv-sidecar/`, so nothing a contributor installed by hand leaks in. It then runs PyInstaller in `--onedir` mode against [`desktop/bristlenose-sidecar.spec`](../desktop/bristlenose-sidecar.spec). PyInstaller follows Python imports but not data files, so every data folder is listed in the spec by hand, and a gate checks that list. FFmpeg and ffprobe are built from source (LGPL, static, arm64) and sit beside the sidecar folder, not inside it. `desktop/scripts/ensure-sidecar.sh` decides what needs rebuilding. It is the one entry point for both Xcode's "Ensure Sidecar Fresh" build phase and a release build.

**How it is signed.** `sign-sidecar.sh` signs every Mach-O in the folder (about 190 libraries, then the outer executable) under one identity, with Hardened Runtime and a trusted timestamp, and writes a SHA256 manifest. The sidecar carries three entitlements: `app-sandbox` and `inherit` (it runs inside the app's sandbox) and **one** Hardened Runtime exception, `cs.disable-library-validation`. Apple's own framework layout forces that exception, as [§Why DLV survives unified-identity signing](#why-dlv-survives-unified-identity-signing-28-apr-2026-retest) explains.

**How it ships.** Two channels, one sidecar:

- **Mac App Store and TestFlight.** `desktop/scripts/build-all.sh` runs the pre-flight gates, builds and signs the sidecar, runs `xcodebuild archive` and exports a `.pkg` signed with two certificates. It then runs a final verification battery. `desktop/scripts/upload-testflight.sh` gates the `.pkg` again (`check-pkg-shippable.sh`) and uploads it. Apple validates it on their servers; there is no local notarisation.
- **Direct download `.dmg`.** `desktop/scripts/build-dmg.sh` signs with Developer ID, notarises, staples and checks with `spctl`. See [`design-dmg-build.md`](./design-dmg-build.md).

**What happens at run time.**

1. The app decides once where the sidecar is (`SidecarMode.resolve`): the bundled one in a shipped build, or a developer's binary or server in Debug.
2. It starts `bristlenose-sidecar serve --no-open --port 0 <project>` with a minimal environment. That environment carries the active provider's API key from the Keychain, the paths to FFmpeg and the Whisper models, and `_BRISTLENOSE_HOSTED_BY_DESKTOP=1`.
3. The sidecar binds a port the kernel picks and prints `Report: http://127.0.0.1:<port>/…` and an auth-token line. The app reads both from stdout, after redacting anything shaped like an API key.
4. The app keeps one serve per open project (`ServeFleet`). Each manager also keeps one recently used sidecar warm, so switching back is instant.
5. If the app dies, the sidecar notices its parent is gone and shuts itself down (`bristlenose/server/lifecycle.py`). The sandboxed app cannot list processes, so the orphan has to clean up after itself.

## Where each part lives

| Part | Where |
|---|---|
| PyInstaller recipe (imports, `datas`, `excludes`, `target_arch="arm64"`) | [`desktop/bristlenose-sidecar.spec`](../desktop/bristlenose-sidecar.spec), entry point [`desktop/sidecar_entry.py`](../desktop/sidecar_entry.py) |
| Sidecar entitlements, with the evidence for each key in its header comment | [`desktop/bristlenose-sidecar.entitlements`](../desktop/bristlenose-sidecar.entitlements) |
| FFmpeg entitlements (`app-sandbox` + `inherit`) | [`desktop/bristlenose-ffmpeg.entitlements`](../desktop/bristlenose-ffmpeg.entitlements) |
| Host app entitlements (Keychain group, app group, associated domains); sandbox and network switches are build settings | `desktop/Bristlenose/Bristlenose/{Bristlenose,BristlenoseDebug,BristlenoseDeveloperID}.entitlements`, chosen by `BN_APP_ENTITLEMENTS` in `project.pbxproj`; split pinned by `tests/test_entitlements_split.py` |
| Privacy manifests | host `desktop/Bristlenose/Bristlenose/PrivacyInfo.xcprivacy`; sidecar `desktop/bristlenose-sidecar.PrivacyInfo.xcprivacy` |
| Build orchestration | `desktop/scripts/ensure-sidecar.sh` → `build-sidecar.sh`, `fetch-ffmpeg.sh` (→ `build-ffmpeg-lgpl.sh`), `sign-ffmpeg.sh`, `sign-sidecar.sh`; design in [`design-desktop-build-orchestration.md`](./design-desktop-build-orchestration.md) |
| Release build, App Store | `desktop/scripts/build-all.sh`, [`desktop/Bristlenose/ExportOptions.plist`](../desktop/Bristlenose/ExportOptions.plist), `upload-testflight.sh`, `check-pkg-shippable.sh` |
| Release build, `.dmg` | `desktop/scripts/build-dmg.sh`, `check-dmg-shippable.sh` |
| Every gate script | `desktop/scripts/check-*.sh` / `check-*.py`; index in [`desktop/scripts/README.md`](../desktop/scripts/README.md) |
| Where the app finds the sidecar | `desktop/Bristlenose/Bristlenose/SidecarMode.swift` |
| Spawn, readiness, port, token, warm slot | `ServeManager.swift`, `ParkedSidecar.swift`, `ServeFleet.swift` |
| Runs | `PipelineRunner.swift` (`resolveSidecar(for:)`, `run … --no-serve`) |
| Environment handed to the sidecar (keys, FFmpeg, preferences), key redactor | `BristlenoseShared.swift` (`overlayAPIKeys`, `bundledBinaryEnvironment`, `redactKeys`) |
| Sidecar side of the lifecycle | `bristlenose/server/lifecycle.py` (exit logger, parent-death watcher, MCP handshake cleanup) |
| Python side of resource lookup | `bristlenose/utils/bundled_binary.py`, `bristlenose/utils/package_install.py` (`installs_forbidden()`) |
| Supply-chain inventory | `THIRD-PARTY-BINARIES.md`, regenerated by `scripts/generate-third-party-binaries.py` |

## Read this section if you are…

| Doing | Read |
|---|---|
| Answering a security or procurement questionnaire | [§Entitlement table](#entitlement-table), [§Why DLV survives unified-identity signing](#why-dlv-survives-unified-identity-signing-28-apr-2026-retest), [§Credential flow](#credential-flow-c3-apr-2026), [§Supply-chain provenance](#supply-chain-provenance-c5-28-apr-2026) |
| Adding, removing or justifying an entitlement | [§Entitlement table](#entitlement-table), the entitlements file headers, then [§`codesign --force` entitlement trap](#codesign---force-entitlement-trap) before any experiment |
| Adding a Python dependency, or a data file the sidecar reads | [§Bundle data requirements](#bundle-data-requirements), [§What the bundle holds today](#what-the-bundle-holds-today), [§Privacy manifest coverage](#privacy-manifest-coverage-c4-28-apr-2026) (re-audit triggers) |
| Trying to make the bundle smaller | [§What the bundle holds today](#what-the-bundle-holds-today), then [§Lesson — `excludes` doesn't kill a package](#lesson--excludes-doesnt-kill-a-package-only-one-named-import-path) and [§Bundle-size findings](#bundle-size-findings-deferred-to-background-assets) in Part 3 |
| Making the app download something (model, pack, tool) | [§Resource resolution](#resource-resolution-forward-reference): the data-not-code line, App Store §2.5.2 |
| Changing how signing works, or a signing build fails | [§Signing strategy](#signing-strategy-c2-19-apr-2026) and its subsections |
| Shipping to TestFlight or the App Store | [§App Store distribution flow](#app-store-distribution-flow-28-apr-2026-1ee30eb), [§Final verification battery](#final-verification-battery-build-allsh-step-10), [§Validation gates](#validation-gates) |
| Shipping the `.dmg` | [`design-dmg-build.md`](./design-dmg-build.md); the plan it grew from is [§Deferred — Developer ID flow](#deferred--developer-id-flow-revisit-at-10k-paying-users) in Part 3 |
| Debugging "the sidecar won't start", a wrong port or a missing token | [§SidecarMode resolution contract](#sidecarmode-resolution-contract-c1-output), [§Process lifecycle](#process-lifecycle), [§Failure modes observed during C0](#failure-modes-observed-during-c0) |
| Touching API keys, the Keychain or logging | [§Credential flow](#credential-flow-c3-apr-2026), then [`design-keychain.md`](./design-keychain.md) |
| Working on project switching or the warm sidecar | [§Warm-sidecar pool](#warm-sidecar-pool-phase-a2--lifecycle-addendum), then [`design-desktop-switch-performance.md`](./design-desktop-switch-performance.md) |

## Scope

This doc is the canonical source for:

- Which Hardened Runtime entitlements the sidecar needs and why
- How the sidecar is laid out inside `Bristlenose.app/Contents/Resources/`
- How Swift spawns and supervises it (ServeManager contract)
- How resources (FFmpeg, Whisper models, credentials) are located at runtime
- How codesigning is layered (inner `.dylib`/`.so` → outer binary → outer `.app`)

It is **not** the implementation plan — per-checkpoint work was tracked in the maintainer's private Track C sprint plan and session-specific `~/.claude/plans/*.md` files (C1 implementation plan, C3 closeout, C3 empty-ents retest, C4 privacy manifests). Session notes for the finished tracks are the private `c2-session-notes.md` and `c3-session-notes.md`.

The milestone names that appear throughout (C0–C5, Track A, A1/A1c/A2, S1–S3, BUG-3…6) are from the April–May 2026 sprint: **Track C** was the sidecar (C0 spike, C1 resolution and integration, C2 signing, C3 credentials and smoke test, C4 privacy manifests, C5 supply chain), **Track A** was turning on App Sandbox, **S1–S3** were the bundle-trim passes, and **BUG-3…6** were found in the C3 smoke test.

---

# Part 2 — Current mechanics

## Entitlement table

Each row: what the sidecar requests, which dependency forces it, and how to justify it to App Review.

> _Checked 15 Dec 2026._ Three things in the table below were behind the tree. (1) The sidecar's own entitlements are `app-sandbox`, `inherit` and `cs.disable-library-validation`. The `app-sandbox` key, added 14 Jul 2026 for the App Store upload gate, had no row; it has one now. (2) The host rows marked "Debug-only" are on in **both** configurations: `ENABLE_APP_SANDBOX`, `ENABLE_OUTGOING_NETWORK_CONNECTIONS`, `ENABLE_INCOMING_NETWORK_CONNECTIONS` and `ENABLE_USER_SELECTED_FILES` are set in the Debug and Release blocks of `project.pbxproj`, and Release has `ENABLE_HARDENED_RUNTIME = YES`. The labels are kept as written, with this note. (3) The host does have `.entitlements` files, for keys that are not build settings: `keychain-access-groups`, `com.apple.security.application-groups` and `com.apple.developer.associated-domains`, in `Bristlenose.entitlements` (Release), `BristlenoseDebug.entitlements` and `BristlenoseDeveloperID.entitlements` (the `.dmg`). Which group goes on which channel is pinned by `tests/test_entitlements_split.py`; the root `CLAUDE.md` "Standing facts a release needs" has the rule.

| Key | Status | Triggered by | App Review justification |
|---|---|---|---|
| `com.apple.security.cs.disable-library-validation` | **Required** (empirically, 28 Apr 2026 retest) | PyInstaller's bundled `Python.framework/Versions/3.12/Python` carries an internal `_CodeSignature/` seal distinct from the per-binary signatures applied by `sign-sidecar.sh`. AMFI reads the framework's nested seal at dlopen, not the per-binary resign. Result: even after a full remove-then-resign cycle across all 240+1 inner+outer Mach-Os under one Apple Distribution identity (`Z56GZVA2QB`), the framework's `Python` binary is rejected with "mapping process and mapped file (non-platform) have different Team IDs". | "Our app bundles a Python runtime (CPython 3.12) inside Apple's Framework structure. We sign every Mach-O in the bundle — including every `.so`, every `.dylib`, FFmpeg, and the framework's own `Python` binary — with our Apple Distribution identity (Team ID `Z56GZVA2QB`). However, `Python.framework` carries an internal `_CodeSignature/` seal as part of the macOS framework convention, and AMFI's library-validation check at dlopen reads that nested seal rather than the per-binary signature. The framework's internal identifier does not match our Team ID, so dyld rejects the load. Disabling library validation is the standard pattern for embedded-Python apps on macOS — Apple Developer Support documents it explicitly. The mitigation is robust: every loaded binary is signed by us under one identity, our Hardened Runtime is otherwise enabled, App Sandbox (when Track A flips it on) constrains the process. Future work to drop this entitlement is `codesign --force` on the framework directory as a unit (parked; non-trivial — Apple's framework versioned-symlink layout is fussy)." |
| `com.apple.security.app-sandbox` (sidecar) | ✅ **Required** (since 14 Jul 2026; row added 15 Dec 2026) | App Store Connect rejects an upload in which any nested executable lacks `app-sandbox=true` ("App sandbox not enabled"). It must go with `inherit` on a nested helper. FFmpeg and ffprobe carry the same pair (`bristlenose-ffmpeg.entitlements`). | "Every executable in the bundle declares App Sandbox. The sidecar is a helper launched only by the sandboxed app and inherits its sandbox; it requests no resource entitlements of its own." |
| `com.apple.security.cs.allow-jit` | ❌ **Removed 1 Dec 2026** (required 7 Jun – 1 Dec 2026 for the run path; history in this row) | mlx-whisper → numba → llvmlite JIT-compiles word-timestamp kernels at transcription time; under Hardened Runtime the sidecar SIGKILLs (`EXC_BAD_ACCESS` / "Code Signature Invalid") without it. The C0 "not needed" finding was **serve-only** (no transcription). Apple DTS documents `allow-jit` as unrestricted + sandbox-compatible + MAS-permitted (forums thread 805941). | None needed: the key is gone. The justification it carried is kept as history in the `desktop/bristlenose-sidecar.entitlements` header. The `allow-jit`-alone experiment this column proposed is moot. `check-accelerate-imports.sh` (gate row 6h) now refuses a JIT import or a bundled `libllvmlite`, so a dependency cannot bring the need back unseen. |
| `com.apple.security.cs.allow-unsigned-executable-memory` | ❌ **Removed 1 Dec 2026** (required 7 Jun – 1 Dec 2026 for the run path; history in this row) | Paired with `allow-jit` for numba/llvmlite's legacy MCJIT (W+X pages rather than the hardened `MAP_JIT` dance). Apple calls this the "less secure legacy" JIT key — preferred is `allow-jit` alone, but numba currently needs both on arm64. | Same as `allow-jit`: removed, and the same gate row refuses a dependency that would need it. |
| `com.apple.security.cs.allow-dyld-environment-variables` | ❌ Not needed | PyInstaller `--onedir` bundles don't need `DYLD_*` tweaks; rpath is embedded by the installer. | — (don't request) |
| `com.apple.security.cs.debugger` | ❌ Not needed | Only useful for attaching debuggers; shipping code doesn't need it. | — (don't request) |
| `com.apple.security.inherit` (sidecar) | ✅ **Required** (verified Track A: A1 add `cd4a5c6`, A1c spawn, A2 bind `49cb600`) | Required once the parent `.app` enables App Sandbox, so the sidecar inherits the parent's sandbox rather than being evaluated standalone. | "The sidecar runs as a child of the sandboxed parent process. Inheriting the parent's sandbox is the standard pattern for a non-UI helper binary; the sidecar requests no additional entitlements of its own." |
| `com.apple.security.app-sandbox` (host) | ✅ **Required** — now BOTH configs | Top-level App Sandbox enable. `ENABLE_APP_SANDBOX = YES` in Debug **and Release** (Release flipped 2 Jul 2026, mirroring Debug's network/file settings + `ENABLE_HARDENED_RUNTIME = YES`). A non-sandboxed MAS upload is an `ITMS-90296` rejection. | "Standard App Sandbox enable for the host UI process. Sidecar inherits this scope via `com.apple.security.inherit`." |
| `com.apple.security.network.client` (host, Debug-only) | ✅ **Required** (Track A baseline) | LLM provider HTTPS calls (Anthropic / OpenAI / Azure / Gemini) + Ollama localhost loopback probe. Build-setting `ENABLE_OUTGOING_NETWORK_CONNECTIONS = YES`. | "Outgoing connections to user-configured LLM provider APIs over HTTPS, and to user-installed Ollama on 127.0.0.1. No connections to Bristlenose-controlled servers." |
| `com.apple.security.network.server` (host, Debug-only) | ✅ **Required** (verified A2 `49cb600`, 1 May 2026) | The bundled sidecar runs `uvicorn.run(host="127.0.0.1", port=…)` for the local FastAPI report server. Without `network.server`, kernel logs `Sandbox: bristlenose-sidecar deny(1) network-bind local:*:9131` and the sidecar crashes at startup. Loopback-only — Python pins `host="127.0.0.1"`. Build-setting `ENABLE_INCOMING_NETWORK_CONNECTIONS = YES`. | "Bristlenose's local report viewer is a FastAPI server bound to 127.0.0.1 (loopback only — verified by `uvicorn.run(host=\"127.0.0.1\")` in `bristlenose/cli.py`). The host's WKWebView connects via `http://127.0.0.1:<port>/report/`. No external listening; no firewall surface. The entitlement is required because macOS's sandbox treats `bind()` as a server operation regardless of the bind address." |
| `com.apple.security.files.user-selected.read-write` (host, Debug-only) | ✅ **Required** (verified A1) | User-picked interview folders via `NSOpenPanel` and drag-and-drop; security-scoped bookmarks for re-launch persistence. Without it, A1 saw `Sandbox: Bristlenose deny(1) mach-lookup com.apple.scopedbookmarksagent.xpc` on first folder pick. Build-setting `ENABLE_USER_SELECTED_FILES = readwrite`. | "Researchers pick a folder of interview recordings via the standard macOS folder picker. The entitlement grants access to that user-selected folder only; we do not request broad disk access. Bookmarks let researchers re-open the project across launches without re-authorising." |
| `com.apple.security.print` (host) | ❌ **Not requested — printing is post-v1** (added 21 Oct 2026 for R69, removed 23 Oct 2026 with File ▸ Print and Page Setup; `docs/design-printing.md`). `ENABLE_RESOURCE_ACCESS_PRINTING = NO` in both configurations, held there by `PrintEntitlementTests`, `tests/test_entitlements_split.py::TestTheSandboxRefusesPrinting` and both artefact gates, which fail an artefact that carries it. The rest of this row is the R69 record, for when printing comes back. | File ▸ Print… prints the report web view through `NSPrintOperation`. Without it the sandbox refuses the print panel and AppKit says "This application does not support printing. Please contact the application's developer." — raised from `PMPrepareAppKitPrintPanelPrivate` inside `NSPrintPanel.beginSheet…`, measured in the sandboxed Debug test host. Build-setting `ENABLE_RESOURCE_ACCESS_PRINTING = YES` (it was `NO` in both configurations, so printing never worked in a sandboxed build). (R69 pinned it present; those pins are inverted now.) | _Not submitted for v1._ R69's draft: "Researchers print the report they are reading with File ▸ Print. The entitlement lets the standard macOS print panel open; the app prints only what is on screen." |

**Update, 1 Dec 2026.** The sidecar no longer bundles numba, llvmlite or scipy (word timing in numpy: `bristlenose/utils/word_alignment.py`, bit-identical to mlx-whisper's, `tests/test_word_alignment.py`), so the two JIT rows above (`allow-jit`, `allow-unsigned-executable-memory`) lost their reason and both keys were removed the same day. Under Hardened Runtime with only `disable-library-validation`, a full run (transcription, the voice speaker pass, PII redaction, the LLM stages) and serve (report, API, HTML export, MCP) completed; the old numba sidecar was SIGKILLed in llvmlite. The evidence is in the `desktop/bristlenose-sidecar.entitlements` header. The sidecar is back to the one exception `SECURITY.md` has always described.

**Summary.** Track C C0 established that **serve-only** needs just one Hardened Runtime exception (`disable-library-validation`). But the **run path** (transcription) re-adds two: `allow-jit` + `allow-unsigned-executable-memory` for numba/llvmlite (7 Jun 2026 crash fix). So from 7 Jun to 1 Dec 2026 the shipping sidecar carried **three** HR exceptions, not one (back to one since, per the update above) — the C0 four-run table (Part 3, [§How this was determined](#how-this-was-determined-c0-spike-18-apr-2026--historical-baseline)) is correct for its serve-only scope but does NOT reflect the run-path reality. All three are documented + App-Review-justified in the `desktop/bristlenose-sidecar.entitlements` header. See the next subsection for the framework-nested-seal finding.

### Why DLV survives unified-identity signing (28 Apr 2026 retest)

Hypothesis going into the retest: now that `desktop/scripts/sign-sidecar.sh` runs a full remove-then-resign cycle across every Mach-O in the bundle (240 inner + 1 outer) under one Apple Distribution identity (`Z56GZVA2QB`), the per-binary Team-ID mismatch that originally forced `cs.disable-library-validation` should be gone, and we should be able to drop the entitlement.

Procedure: cleared `desktop/bristlenose-sidecar.entitlements` to `<dict/>`, ran `desktop/scripts/build-all.sh`, exercised the bundle.

Result: **RED.** First sidecar `dlopen` failed with kernel AMFI library validation rejection on `Python.framework/Versions/3.12/Python`:

> `'.../bristlenose-sidecar/_internal/Python.framework/Versions/3.12/Python' not valid for use in process: mapping process and mapped file (non-platform) have different Team IDs`

Root cause (no longer hypothetical): macOS frameworks carry their own internal `_CodeSignature/` seal at `Python.framework/Versions/3.12/_CodeSignature/`, distinct from the per-Mach-O signatures applied by `sign-sidecar.sh`. AMFI's library-validation check at dlopen reads the framework's nested seal, not the per-binary resign — so the unified-identity cycle, however thorough across individual Mach-Os, doesn't reach the framework's internal identifier. The framework continues to present whatever identifier upstream PyInstaller's framework copy carried, and AMFI rejects.

Implications:

- **DLV stays.** The empirical comment block in [`desktop/bristlenose-sidecar.entitlements`](../desktop/bristlenose-sidecar.entitlements) (commit `8cfd2ee`) is the canonical record. App Review justification text is in the entitlement table above and reflects this empirical reasoning.
- **Path forward (parked).** Drop DLV by treating `Python.framework` as a unit: `codesign --force --options=runtime --sign "Apple Distribution: …"` on the framework directory itself, properly resealing the internal `_CodeSignature`. Non-trivial — Apple's framework versioned-symlink layout is fussy, and `codesign` requires the version structure to be coherent before it will reseal. Future `sign-sidecar.sh` enhancement; not on the alpha critical path.
- **Procurement talking point.** "Bristlenose's only Hardened Runtime exception is `cs.disable-library-validation`, empirically forced by Apple's framework seal layout for embedded-Python apps. Every Mach-O in the bundle is signed under our Apple Distribution identity. The exception is documented in our entitlements file with the specific framework path that triggers it." Clean answer for a security questionnaire.

> _Checked 15 Dec 2026._ `sign-sidecar.sh` now names the framework case in a comment ("PyInstaller ships Python.framework whose main Mach-O is named 'Python'… only Python.framework today") and signs it among the inner files, with no `--entitlements`. The directory-level reseal above is still not done, so DLV is still required. The "240 inner" count is the 28 Apr bundle; the 15 Dec local build has 192 `.so` and `.dylib` files.

## What the bundle holds today

_Measured 15 Dec 2026 on a local build made the same day (`desktop/Bristlenose/Resources/bristlenose-sidecar/`)._ 372 MB on disk, 192 `.so` and `.dylib` files. The largest packages are `mlx` (176 MB, most of it `mlx.metallib`, the compiled Metal shaders), `onnxruntime` (42 MB, for the voice speaker pass's TitaNet model) and `spacy` (16 MB). There is no `torch`, `llvmlite`, `numba` or `scipy`.

```
bristlenose-sidecar/
├── bristlenose-sidecar       (the outer Mach-O)
├── PrivacyInfo.xcprivacy     (the sidecar's privacy manifest, copied in by build-sidecar.sh)
└── _internal/
    ├── Python                (dyld stub → Python.framework)
    ├── Python.framework/     (CPython 3.12 runtime)
    ├── base_library.zip      (pure-Python stdlib frozen)
    ├── mlx/                  (MLX + mlx.metallib, via collect_all)
    ├── onnxruntime/          (voice pass; ships again since 4 Oct 2026)
    ├── spacy/, presidio_*/   (PII redaction code; the en_core_web_lg weights are not bundled)
    ├── bristlenose/          (theme, data, locales, prompts, server/static, server/alembic, codebooks)
    └── … every signed .so and .dylib
```

The flat `_internal/` layout is PyInstaller `--onedir`. Swift finds the outer binary at a fixed path; dyld resolves everything inside `_internal/` via embedded rpath. FFmpeg and ffprobe are **not** in here: they sit beside the folder at `Contents/Resources/{ffmpeg,ffprobe}`. No Whisper model is bundled ([§Resource resolution](#resource-resolution-forward-reference)).

What the spec does to get there, in short (the spec's comments carry the reasons and dates):

- **Built from a fresh `.venv-sidecar/`**, never the contributor's `.venv` (S2, 4 May 2026).
- **`collect_all`** for packages whose data or native parts PyInstaller misses: `mlx` (the S3 sidequest in Part 3), `mlx_whisper`, `sqladmin`, `mcp`, `jsonschema`, `jsonschema_specifications` and `budoux`; `collect_data_files("presidio_analyzer")` for its recogniser YAML.
- **`excludes`**: `en_core_web_lg` (425 MB of data, fetched at run time, App Store §2.5.2), `mlx_whisper.torch_whisper` (S1), `numba`, `llvmlite` and `scipy` (1 Dec 2026), the unused parts of `onnxruntime` (`.transformers`, `.quantization`, `.tools`), and the torch family.
- **`target_arch="arm64"`.**

Two checks run inside `build-sidecar.sh` on the built folder: `check-bundle-integrity.py` (a file that is present is not necessarily intact; about 4 s over the Mach-Os) and `check-sidecar-mlx-floor.sh` (MLX must be built for the app's minimum macOS, not the build machine's).

Before trimming anything, read [§Lesson — `excludes` doesn't kill a package](#lesson--excludes-doesnt-kill-a-package-only-one-named-import-path) in Part 3: start from PyInstaller's xref report, not from a grep for `import`.

## Bundle data requirements

PyInstaller's `Analysis` traces Python imports but doesn't discover non-`.py` files. Every runtime data directory must appear explicitly in `datas` in `desktop/bristlenose-sidecar.spec`. The C3 smoke test (20–21 Apr 2026) uncovered three missing entries that produced functional (not cosmetic) breakage in the bundled sidecar. All three are now hard requirements.

| Source dir | Purpose | How it broke before the fix |
|---|---|---|
| `bristlenose/theme/` | CSS + JS assets for the static render scaffold | Cosmetic only |
| `bristlenose/data/` | Built-in codebook and sample data | Cosmetic only |
| `bristlenose/locales/` | i18n JSON (en, es, fr, de, ko, ja) | Translation fallback to key names |
| `bristlenose/llm/prompts/` | Markdown prompt templates loaded by every LLM-using stage (topic-segmentation, quote-extraction, thematic-grouping, autocode, …) | **BUG-5** (`08a0664`) — every LLM call raised `FileNotFoundError` before reaching the provider |
| `bristlenose/server/alembic/` | Migration scripts read by `server/db.py` via `ScriptDirectory.from_config` | `CommandError: Path doesn't exist: …/_internal/bristlenose/server/alembic` at first DB init |
| `bristlenose/server/static/` | React SPA build output (`cd frontend && npm run build`) | **BUG-3** (`5aae47c`) — sidecar served the deprecated static-render HTML for everything. Now a hard requirement with a fail-loud contract (see below) |
| `bristlenose/server/codebook/` | YAML codebook templates (garrett, morville, norman, uxr, plato) loaded by `routes/codebook.py` and exposed via the Browse Codebooks modal | **BUG-4** (`08a0664`) — `CODEBOOK FRAMEWORKS` list empty |

> _Checked 15 Dec 2026._ The table is the April list, and it is not the whole `datas` today. The spec is the list, and `check-bundle-manifest.sh` checks it against the source tree. The locales row names six languages; `bristlenose/locales/` now holds 21 full locales.

The regression gate `desktop/scripts/check-bundle-manifest.sh` (BUG-6, `673ddee`) is now the `build-all.sh` pre-flight step 2a: it AST-parses the spec, walks `bristlenose/` for any directory containing runtime-data file extensions (yaml, yml, json, md, html, css, js, txt, png, svg, ico, csv, toml, mako, 1, sqlite, bin, pt, onnx, ttf, woff2), and asserts every uncovered dir appears in `datas` or in `desktop/scripts/bundle-manifest-allowlist.md`. Unit tests can't catch this class of bug — they run against an editable install where every source dir is present — so the gate is source-vs-spec, not source-vs-runtime. _(Checked 15 Dec 2026: it is pre-flight step **1b** now; `build-all.sh` step 2a is the bundle self-test.)_

**One spec-gate adjustment:** `desktop/scripts/check-bundle-manifest.sh` AST-parses the `datas=[…]` list and was strict about every element being a 2-tuple literal. `collect_all` returns a list of tuples that we splat in via `*_MLX_DATAS`, which is `ast.Starred`. The gate now skips Starred elements (they don't represent bristlenose source dirs, so they aren't relevant to its source→spec coverage check).

### Lesson

PyInstaller's Analysis only picks up `.py` imports. Any runtime data dir — even obvious ones like a React SPA build output — has to be listed explicitly. Manual end-to-end smoke tests are the only audit that surfaces this class of issue; the bundle-manifest gate now enforces the pattern at build time so we can't regress silently.

## Smaller bundling notes

- **`--host` is not a `bristlenose serve` option.** The server hardcodes `127.0.0.1`. Fine for sidecar-over-localhost.
- **Sentiment framework YAML not found** warning at startup — cosmetic; the YAML is optional user config.
- **Sidecar ignores `BRISTLENOSE_AUTH_TOKEN` env var** — the server always generates a fresh per-run token. Swift scrapes the token out of the sidecar's stdout (see "Resource resolution" below). _Checked 15 Dec 2026: the variable is `_BRISTLENOSE_AUTH_TOKEN` (leading underscore), and serve **does** use an inherited value (`os.environ.setdefault` in `bristlenose/cli.py`; `bristlenose doctor` warns when one is set in a shell). The host does not set it, so a hosted sidecar still makes a fresh token per run, and `ServeManager` reads it from the `[bristlenose] auth-token: <token>` stdout line._

## SidecarMode resolution contract (C1 output)

`ServeManager` no longer searches the filesystem for a `bristlenose` binary. Mode is decided once at init by `SidecarMode.resolve(externalPortRaw:sidecarPathRaw:bundleResourceURL:fileManager:)` — a pure function in `desktop/Bristlenose/Bristlenose/SidecarMode.swift` — returning one of:

- `.bundled(path:)` — `Bundle.main.resourceURL/bristlenose-sidecar/bristlenose-sidecar`. What TestFlight ships.
- `.devSidecar(path:)` — a dev-specified binary (Debug-only, via `BRISTLENOSE_DEV_SIDECAR_PATH`).
- `.external(port:)` — an externally-running `bristlenose serve` on localhost (Debug-only, via `BRISTLENOSE_DEV_EXTERNAL_PORT`).

Both dev env vars are read only inside `#if DEBUG` guards in `ServeManager.init`; in Release, the resolver receives `nil`/`nil` and can only return `.bundled`. `desktop/scripts/check-release-binary.sh` asserts the env-var string literals are absent from the Release Mach-O — a refactor that moves a read outside `#if DEBUG` fails the gate rather than silently shipping.

Runs go through the same resolver: `PipelineRunner.resolveSidecar(for:)` calls `SidecarMode.resolve` (the old `findBristlenoseBinary()` path is gone) and launches `run <folder> --no-serve`.

Three Xcode shared schemes wrap the env vars so developers see the choice in the Run-button dropdown:

| Scheme | Env var set | Mode |
|---|---|---|
| Bristlenose | _(none)_ | `.bundled` |
| Bristlenose (Dev Sidecar) | `BRISTLENOSE_DEV_SIDECAR_PATH` | `.devSidecar` |
| Bristlenose (External Server) | `BRISTLENOSE_DEV_EXTERNAL_PORT` | `.external` |

> _Checked 15 Dec 2026._ There are five shared schemes now. `Bristlenose Store` and `Bristlenose default` also resolve to `.bundled`; `Bristlenose` and `Bristlenose Store` set `BRISTLENOSE_DEBUG_*` seed variables, which are a separate mechanism ([`design-feature-flags.md`](./design-feature-flags.md)).

Both env vars set at once → `SidecarResolveError.bothDevEnvVarsSet` → `.failed` state at init (no fatalError; the app renders a SwiftUI error card via `LocalizedError.errorDescription`).

### Warm-sidecar pool (Phase A2) — lifecycle addendum

> Added 2026-06-21. `ServeManager` no longer always tears down the outgoing sidecar on a project switch. It keeps a **single parked slot** (`ParkedSidecar.swift`): switching *away* parks the current sidecar (still running, no signal), and switching *back* re-points to it synchronously instead of spawning a fresh one. Cold spawn (first visit, a third distinct project, or an evicted slot) is unchanged from the contract above. This doc owns the *spawn / port / credential* mechanics, which the A2 rewrite did **not** change (`bind(0)` kernel-assigned port, `Report:` stdout parse, per-run token injection all intact); the parking / re-point *lifecycle* and its perf rationale live in `design-desktop-switch-performance.md` and `desktop/CLAUDE.md` → "Warm-sidecar pool (Phase A2)" — not duplicated here. Code: `ServeManager.swift` (`switchProject`, `parked`, `drainParked`), `ParkedSidecar.swift`, `RepointDecisionTests.swift`.

> _Checked 15 Dec 2026._ Since `4ec46822c` (19 Aug 2026) the app holds one `ServeManager` per project in `ServeFleet.swift`, and app-wide facts (the MCP handshake, `mcpMounted`) moved up to the fleet. The parked slot is still a `ServeManager` field (`parked`, `drainParked()`).

## Process lifecycle

The sandboxed app cannot list or inspect other processes, so the sidecar looks after its own end. `bristlenose/server/lifecycle.py` has three pieces:

- **`install_exit_logger()`**, always on: one structured INFO line on every exit giving the reason (`sigterm`, `sigint`, `parent_death`, `uncaught_exception`, `normal_shutdown`), so "why did it die?" is one grep.
- **`install_parent_death_watcher()`**, only when `_BRISTLENOSE_HOSTED_BY_DESKTOP=1`: a daemon thread polls `os.getppid()` (every 2 s for serve; `cli.py` passes 0.5 s on one path) and, when the process has been reparented to launchd, records `parent_death` and sends itself SIGTERM, so uvicorn shuts down normally. It is off in the CLI, because a CLI user may `nohup` a serve on purpose.
- **`install_handshake_cleanup()`**, called from `server/app.py` when MCP is mounted: on a graceful exit it deletes the host's `mcp-handshake.json`, but only if the file names this serve. SIGKILL can't run it; the host sweeps at launch for that case.

On the Swift side, zombie and orphan cleanup uses libproc only (`proc_pidpath`, `proc_listpids`, `proc_pidfdinfo`), with no `/bin/ps` or `lsof` exec; the sandbox refuses those. The orphan-attach PID file and its start-time token are in [`design-subprocess-lifecycle.md`](./design-subprocess-lifecycle.md); the history is in the Part 3 status list.

## Signing strategy (C2, 19 Apr 2026)

Four-script chain, orchestrated by `desktop/scripts/build-all.sh`:

> _Checked 15 Dec 2026._ The four scripts below are the same, but nothing calls them one by one any more. `ensure-sidecar.sh` (since `cd964b84e`, 29 Jun 2026) runs fetch-FFmpeg, build, sign-FFmpeg and sign-sidecar, skipping what is already fresh. Xcode's "Ensure Sidecar Fresh" build phase calls it for development with ad-hoc signing. `build-all.sh` step 2 ("Sidecar — fetch · build · sign") calls it with `_BRISTLENOSE_RELEASE=1` and the real identity; ensure-sidecar refuses a non-ad-hoc identity without that flag. The step numbers 2–4 in the `build-all.sh` header comment describe the old split.

- `build-sidecar.sh` — PyInstaller `--onedir` only.
- `sign-sidecar.sh` — parallel inner-Mach-O sign, sequential outer sign, strict + deep verify, SHA256 manifest. Inner loop is a bash `wait -n` job pool, **not `xargs -P`**: BSD `xargs` on macOS drops child exit codes under concurrent jobs, so a single failed codesign would be masked in interleaved stderr (the script would "succeed" while shipping an unsigned dylib). Requires bash 4.3+ for `wait -n`; Apple's default `/bin/bash` is 3.2, so the shebang is `#!/usr/bin/env bash` + a Homebrew bash in `$PATH`.
- `fetch-ffmpeg.sh` — installs FFmpeg 8.1.3 built by `build-ffmpeg-lgpl.sh`: an LGPL-2.1, static arm64 build from six SHA256-pinned source tarballs (FFmpeg, libass, FreeType, FriBidi, HarfBuzz, dav1d; the pins are also in `THIRD-PARTY-BINARIES.md`). A mismatched tarball fails closed, and the build refuses a binary that fails `check-ffmpeg-licence.sh` (a GPL, nonfree, version3, x264 or x265 configure flag, or any `lib… license:` string other than LGPL 2.1 or later) or links outside the OS. Built once, then from `desktop/build/ffmpeg-cache/`. _Until 25 Nov 2026 this downloaded martin-riedl.de's GPL build (x264, x265), pinned by SHA256; before 4 Sep 2026 this line said evermeet.cx. A GPL binary can't ship under Apple's EULA, and no reputable source publishes a static LGPL arm64 build with libass._
- `sign-ffmpeg.sh` — signs the two FFmpeg siblings with the same identity and Hardened Runtime. Notarisation rejects the outer bundle otherwise.

`SIGN_IDENTITY` defaults to `-` (ad-hoc). For release: `"Apple Distribution: Martin Storey (Z56GZVA2QB)"`. `SIGN_JOBS` defaults to `$(sysctl -n hw.ncpu)`; override if Keychain contention matters at `SIGN_JOBS≥16`. _(Checked 15 Dec 2026: true of `sign-sidecar.sh` and `ensure-sidecar.sh`. `build-all.sh` has **no** default: it needs `SIGN_IDENTITY_APPSTORE`, and an ad-hoc build must say `SIGN_IDENTITY_APPSTORE=-`. `build-dmg.sh` wants a Developer ID Application identity; the two are not interchangeable.)_

Ordering: inner `.dylib`/`.so` first and in parallel, then outer `bristlenose-sidecar`, then outer `.app` via `xcodebuild archive`. Every codesign call uses `--options=runtime`. Timestamps come from Apple's TSA per-binary via `--timestamp`.

Inner Mach-Os do **not** receive `--entitlements`. The kernel ignores inner entitlements for Hardened Runtime; passing the flag on every binary cluttered `codesign -d` audit output with DLV-granted noise on 240 dylibs.

Output manifest (`desktop/build/sign-manifest.json`): path + SHA256 + identity + UTC timestamp per signed Mach-O. C2's sliver of the SBOM story (full CycloneDX is C5).

### `codesign --force` entitlement trap

Noted during C0 (commit `8bd6883`). When probing minimum entitlement sets, `codesign --force --entitlements <file>` without a preceding `codesign --remove-signature` is unreliable: if the outer binary already carried a signature that granted (say) `disable-library-validation`, re-signing with `--force` and a trimmed entitlements file will appear to succeed (`codesign -dv` reports the new entitlements) but the process still runs because the inner `.dylib` / `.so` / `Python.framework` files retain their own signatures with the old entitlements. To genuinely test a minimum set:

```bash
codesign --remove-signature <binary>
codesign --force --options=runtime --entitlements <file> --sign - <binary>
```

The production `sign-sidecar.sh` flow doesn't hit this trap because it signs fresh PyInstaller output, but every entitlement-spike run has to start from `--remove-signature`.

### One-time Mac setup before signing works silently

**Partition list ACL.** `codesign`'s Keychain access races against "Always Allow" when run in parallel — `SIGN_JOBS=12` can trigger twelve prompts. The canonical fix (every CI uses this):

```bash
security set-key-partition-list -S apple-tool:,apple: -s ~/Library/Keychains/login.keychain-db
```

Prompts once for the login password, then all Apple-signed tools (including `codesign`) can use signing keys without further GUI prompts. Re-run if the cert is rotated or reinstalled. On a single-user dev Mac this is the documented indie pattern; a dedicated `build.keychain` is the CI/shared-machine equivalent (post-alpha refactor).

**Note on output:** the command above dumps metadata for every signing key it touches (one `keychain: …` block per key). That's expected, not an error.

### Timestamp assertion (guards against silent TSA failure)

After every successful `codesign --sign`, `sign-sidecar.sh` and `sign-ffmpeg.sh` assert `codesign -dvv | grep "Timestamp="`. If the Apple TSA is unreachable, `codesign` succeeds silently with `--timestamp=none` — producing an un-notarisable signature that would surface as a notarisation failure hours later. The assertion fails fast.

Implementation gotcha: `codesign -dvv | grep -q` trips `pipefail` via SIGPIPE. `grep -q` exits on first match, `codesign` keeps writing, gets SIGPIPE, returns 141. Pipeline is non-zero → false "no timestamp" alarm. The scripts capture codesign output into a variable first, then grep the here-string.

### App Store distribution flow (28 Apr 2026, `1ee30eb`)

`build-all.sh` ships an alpha-ready `.pkg` end-to-end via the App Store path. Three structural pieces, all guarded by `method=app-store` in [`desktop/Bristlenose/ExportOptions.plist`](../desktop/Bristlenose/ExportOptions.plist):

**Dual signing identities in `ExportOptions.plist`.** App Store submissions need two certs because Mac apps are uploaded as `.pkg` installers (not raw `.app` bundles):

```xml
<key>signingCertificate</key>
<string>Apple Distribution</string>
<key>installerSigningCertificate</key>
<string>3rd Party Mac Developer Installer</string>
```

The first signs every Mach-O in the `.app` bundle. The second signs the `.pkg` wrapper. `xcodebuild -exportArchive` looks both up by name in the login keychain (`security find-identity -v -p basic` lists them; the installer cert appears under the legacy display name `3rd Party Mac Developer Installer` — same cert family).

**xcarchive-`.app` fallback for downstream gates.** With `method=app-store`, the export step produces only a `.pkg` (276 MB at this version). The script's downstream gates (release-binary scan, embedded-profile sanity, signing battery) need a `.app` to inspect. `build-all.sh` falls back to the `.app` inside the xcarchive at `desktop/build/Bristlenose.xcarchive/Products/Applications/Bristlenose.app` — same signed bundle, just unwrapped:

```bash
EXPORTED_APP=$(find "$EXPORT_DIR" -maxdepth 2 -name "*.app" -type d | head -1)
if [ -z "$EXPORTED_APP" ]; then
    ARCHIVE_APP=$(find "$ARCHIVE_PATH/Products/Applications" -maxdepth 1 -name "*.app" -type d | head -1)
    if [ -n "$ARCHIVE_APP" ] && [ -n "$EXPORTED_PKG" ]; then
        EXPORTED_APP="$ARCHIVE_APP"
        echo "    note: app-store export produced .pkg only — using .app from xcarchive for downstream gates"
    fi
fi
```

Methods that emit `.app` directly (`developer-id`, `mac-application`) keep using `$EXPORT_DIR` as before — the fallback is conditional.

**`pkgutil --check-signature` replaces `spctl` for App Store builds.** `spctl -a -t exec` on a non-stapled Apple Distribution `.app` always rejects with "rejected" — Gatekeeper's `exec` policy expects either App Store provenance OR notarised Developer ID, neither of which applies pre-upload. The replacement is `pkgutil --check-signature` on the `.pkg`:

```bash
pkgutil --check-signature "$EXPORTED_PKG"
# Status: signed by a developer certificate issued by Apple (Development)
# Certificate Chain:
#   1. 3rd Party Mac Developer Installer: Martin Storey (Z56GZVA2QB)
#   2. Apple Worldwide Developer Relations Certification Authority
#   3. Apple Root CA
```

The `(Development)` label in pkgutil output is misleading nomenclature — the Mac Installer Distribution cert is a production cert, but pkgutil's status string categorises it under "developer certificate issued by Apple". The success string we assert against is `signed by a developer certificate issued by Apple`.

**Notarisation + stapling are skipped on this path.** `notarytool` rejects Apple Distribution-signed binaries with "not signed with a valid Developer ID certificate" — it accepts only the Developer ID cert family. App Store submissions are validated server-side by App Store Connect after upload (which includes notarisation as a subset of the review pipeline), so notarytool isn't part of the App Store flow. `build-all.sh` guards steps 9 (notarise) and 10[a] (stapler validate) by export method:

```bash
case "$EXPORT_METHOD" in
    app-store|app-store-connect) SKIP_NOTARISE=1 ;;
    *) SKIP_NOTARISE=0 ;;
esac
```

**Standalone-launch constraint.** Apple Distribution-signed `.app` bundles with App Store provisioning profiles refuse to launch standalone on any user account — even on the dev's own Mac. The error: `RBSRequestErrorDomain Code=5 "Launch failed."` with `NSPOSIXErrorDomain Code=163` (Launchd job spawn failed). Profile expects App Store provenance; standalone double-click doesn't satisfy. To run the bundle locally for empirical work (e.g., the empty-ents retest), use the Xcode Debug Swift host (ad-hoc-signed, launchable) wrapping the empty-ents-signed sidecar from `desktop/Bristlenose/Resources/bristlenose-sidecar/`. AMFI's library-validation check happens at sidecar-internal `dlopen`, independent of the Swift host's signing identity, so the result is valid.

**Upload command.** From `build-all.sh`'s end-of-run banner:

```bash
xcrun altool --upload-app -f "desktop/build/export/Bristlenose.pkg" --type macos \
    --apiKey <KEY_ID> --apiIssuer <ISSUER_ID>
```

(Track B's job. Transporter.app is the GUI alternative.)

> _Checked 15 Dec 2026._ The banner now names `desktop/scripts/upload-testflight.sh` (since `5fc0e739a`, 8 Aug 2026). It runs `check-pkg-shippable.sh` on the `.pkg` first, then uploads with `altool` using the App Store Connect API key (`BRISTLENOSE_ASC_KEY_ID`, `~/.private_keys/AuthKey_<id>.p8`). Its header explains why a zero exit from `altool` is not proof the build arrived. Transporter.app is still the manual alternative.

The direct-download `.dmg` (Developer ID, notarised, stapled) is a second live channel: [`design-dmg-build.md`](./design-dmg-build.md). The April plan for it, with the notarisation steps it grew from, is [§Deferred — Developer ID flow](#deferred--developer-id-flow-revisit-at-10k-paying-users) in Part 3.

### Final verification battery (`build-all.sh` step 10)

Different battery per export method. App Store flow (current shipping path):

- `pkgutil --check-signature <pkg>` — assert `Status: signed by a developer certificate issued by Apple` on the `.pkg` wrapper. Replaces `spctl -a -t exec` because Gatekeeper's `exec` policy rejects Apple Distribution-signed `.app` bundles standalone (they require App Store provenance, which only arrives after upload).
- `codesign --verify --deep --strict --verbose=2 <app>` — seals match through every nested Mach-O.
- `codesign -d --entitlements :- <outer>` — assert **no** `get-task-allow=TRUE` (Debug debuggability entitlement, silently App-Store-rejected).
- `codesign -d --requirements - <outer>` — assert designated requirement includes Team ID `Z56GZVA2QB`.
- `check-ffmpeg-licence.sh <app>/Contents/Resources/{ffmpeg,ffprobe}` — assert both are LGPL-2.1+ builds, read from their strings (since 26 Nov 2026; the build stops otherwise).

Developer ID flow (deferred — would run instead of `pkgutil` if `method=developer-id`):

- `xcrun stapler validate <app>` — ticket present and valid.
- `spctl -a -t exec -vv <app>` — Gatekeeper accepts; expected phrase is "source=Notarized Developer ID".

The `SKIP_NOTARISE` guard in `build-all.sh` selects between the two batteries based on `method` in `ExportOptions.plist`.

> _Checked 15 Dec 2026._ The script labels the gates **a**–**g**: a stapler validate (skipped on the App Store path), b `spctl` or `pkgutil`, c `codesign --deep --strict`, d no `get-task-allow`, **d2 Hardened Runtime flag present on the outer binary** (not listed above), e designated requirement, **f privacy manifests present and `plutil -lint` clean** (described in [§Privacy manifest coverage](#privacy-manifest-coverage-c4-28-apr-2026)), g FFmpeg licence.

### Privacy manifest coverage (C4, 28 Apr 2026)

Apple requires `PrivacyInfo.xcprivacy` on App Store / TestFlight uploads since 1 May 2024. App Store Connect parses each manifest at upload time and rejects (`ITMS-91056`/`ITMS-91061`) on invalid reason codes or missing manifests for SDKs on Apple's named hard-rejection list.

**Two manifests** cover the entire bundle:

- **Host** at `Contents/Resources/PrivacyInfo.xcprivacy` (Xcode Copy Bundle Resources from `desktop/Bristlenose/Bristlenose/PrivacyInfo.xcprivacy`). Covers the SwiftUI shell **and** FFmpeg + ffprobe (which ship at `Contents/Resources/`, the host bundle level). Declares `CA92.1` (UserDefaults / `@AppStorage`), `C617.1` + `DDA9.1` (FileTimestamp — sidebar "last opened" display + FFmpeg source-mtime reads), `E174.1` (DiskSpace — FFmpeg statfs), `35F9.1` (SystemBootTime — FFmpeg `mach_absolute_time` for encode-speed timeline).
- **Sidecar** at `Contents/Resources/bristlenose-sidecar/PrivacyInfo.xcprivacy` (copied by `desktop/scripts/build-sidecar.sh` from `desktop/bristlenose-sidecar.PrivacyInfo.xcprivacy` post-PyInstaller). Single bundle-root manifest covering the embedded `Python.framework` and 222 `.so` files. Declares `DDA9.1`, `E174.1`, `35F9.1`. **No `UserDefaults`** — the sidecar is pure Python; a 244-Mach-O `nm` sweep found zero `NSUserDefaults` / `CFPreferences` symbols.

**Why one sidecar manifest, not 222.** Apple's bar is API-category coverage at the bundle level, not one manifest per vendored library. The named-SDK list that triggers `ITMS-91061` (~90 entries: Firebase, Adjust, Branch, OneSignal, etc.) does not include any of Bristlenose's Python deps. Per-package sub-manifests would be gold-plating without a rejection lever to defend against.

**Why two manifests, not one.** The host signs and ships under one Apple Distribution identity; the sidecar is a separable PyInstaller `--onedir` bundle that's bootloader-launched as a child process. Mirroring the framework convention (manifest at the embedded bundle's root) keeps the two scopes parseable independently — useful for procurement reviewers grepping the `.pkg`, and a clean structural fit with how `codesign --deep` walks the bundle.

**Triage method (Phase 1, kept for repeatability):**

```bash
SIDECAR="desktop/Bristlenose/Resources/bristlenose-sidecar"
APP="desktop/build/Bristlenose.xcarchive/Products/Applications/Bristlenose.app"
find "$SIDECAR" -type f \( -name "*.so" -o -name "*.dylib" -o -name "Python" -o -name "bristlenose-sidecar" \) > /tmp/macho-list.txt
find "$APP/Contents/Resources" -maxdepth 1 -type f \( -name "ffmpeg" -o -name "ffprobe" \) >> /tmp/macho-list.txt
while IFS= read -r f; do nm -u "$f" 2>/dev/null | awk -v F="$f" '{print F"\t"$NF}'; done < /tmp/macho-list.txt > /tmp/symbols-raw.txt
# Then grep for the four required-reason symbol families:
#   FileTimestamp:    _stat _fstat _lstat _fstatat _getattrlist _getattrlistbulk _fgetattrlist _getattrlistat
#   DiskSpace:        _statfs _fstatfs _statvfs _fstatvfs
#   SystemBootTime:   _mach_absolute_time _mach_continuous_time _clock_gettime_nsec_np
#   UserDefaults:     _NSUserDefaults _CFPreferences*
```

**Build-time enforcement.** `desktop/scripts/build-all.sh` step [f] runs `find ... -name PrivacyInfo.xcprivacy` (always-echo for debuggability) then asserts presence at the two expected paths and `plutil -lint` clean. Any new release archive that lacks either manifest fails the gate before the `.pkg` is exported. `check-pkg-shippable.sh` row 8 checks the manifests again inside the `.pkg`.

**Re-audit triggers** — situations that may invalidate the current manifest set and require a fresh sweep:

- Sandbox flip (Track A): file-access entitlements may bring new required-reason API categories into scope.
- Dependency upgrades adding new symbol families (`pip install --upgrade torch` etc.). A periodic `nm`-vs-reason-codes regression script is parked as a low-priority follow-up — would catch this class automatically rather than relying on next-upload App Store rejection.
- New bundled binaries (e.g. a custom-built FFmpeg with different codec set). _(Fired 25 Nov 2026: the bundled FFmpeg is now our own LGPL build, `build-ffmpeg-lgpl.sh`. The privacy-manifest re-audit for it is owed.)_

> _Checked 15 Dec 2026._ The "222 `.so`" and "244-Mach-O" counts are from the 28 Apr bundle. Since then the bundle has lost numba, llvmlite, scipy and torch and gained presidio, spaCy, onnxruntime and others; the 15 Dec local build has 192 `.so` and `.dylib` files. A re-sweep would also cover the dependency-change trigger above.

**Out of scope (post-alpha):**

- Per-Python-package sub-manifests inside `_internal/<package>/` — promote only if a future dep lands on Apple's named-SDK list.
- `NSPrivacyCollectedDataTypes` — currently empty in both manifests, defensible because Bristlenose collects nothing first-party. The user-configured LLM passthrough is third-party data flow under the user's own provider account, disclosed in `AIConsentView.swift` (Apple Guideline 5.1.2(i)). A pre-written reply for the App Store reviewer who asks about this is kept with the rest of the launch-time notes.

### Supply-chain provenance (C5, 28 Apr 2026)

`THIRD-PARTY-BINARIES.md` at the repo root is the canonical inventory of everything non-Bristlenose that ships in `Bristlenose.app/Contents/Resources/`. Three sections:

1. **Native binaries (hand-curated)** — FFmpeg, ffprobe, `Python.framework`, the PyInstaller bootloader. Origin URL, version, SHA256 (FFmpeg's source tarballs are pinned in `desktop/scripts/build-ffmpeg-lgpl.sh`), and licence per row.
2. **Python wheels (auto-generated)** — every package the venv install pulls in, minus the PyInstaller spec excludes (parsed from `desktop/bristlenose-sidecar.spec`) minus an obvious-tooling deny-list. Regenerated by `scripts/generate-third-party-binaries.py` (requires the `[release]` extra: `pip install -e '.[dev,serve,apple,release]'`).
3. **First-run downloads** — Whisper model from HuggingFace; verification delegated to `hf_hub_download`'s built-in SHA chain.

The Python-wheel section is **slightly over-inclusive** by design: a small number of transitive deps of excluded packages (e.g. some spaCy dependencies) remain in the venv even though PyInstaller's modulegraph won't pull them into the bundle. Over-estimating is the safer error direction for procurement-readiness. Rerun `scripts/generate-third-party-binaries.py --check` before each release; CI can wire the `--check` flag to fail the build when the file is stale relative to the venv. _(Checked 15 Dec 2026: on a signed build `build-all.sh` step 2b, "Supply-chain inventory", does this; it is skipped on an ad-hoc build without `pip-licenses`.)_

**CVE-monitoring cadence.** Dependabot auto-PRs known CVEs against Python deps; the FFmpeg security mailing list covers the native side, together with the advisories of the five libraries statically linked into it since 25 Nov 2026 (libass, FreeType, FriBidi, HarfBuzz, dav1d: bump the pins in `build-ffmpeg-lgpl.sh`); a quarterly manual review (`pip list --outdated` + `pip-licenses` re-run) covers everything else. No automated gate beyond Dependabot; the cadence is the gate.

**Deferred (honest disclosure):** wheel hash pinning (`pip install --require-hashes`) and CycloneDX SBOM emission. Both have a stated path forward in `THIRD-PARTY-BINARIES.md` §"Deferred decisions". Flagging them here so a procurement reviewer asking the questions gets a yes/no with reasoning rather than silence.

### Pre-archive gate (`check-release-binary.sh`)

Scans every Mach-O in the archived/exported `.app` for two Release-forbidden conditions:

1. `BRISTLENOSE_DEV_*` string literals — the Debug-only dev escape-hatch env vars. A Release build that references them means a `#if DEBUG` guard was accidentally removed.
2. `get-task-allow=TRUE` entitlement — Debug-only debuggability.

Skips `Contents/Resources/bristlenose-sidecar/*` (Python strings expected; no Swift `#if DEBUG` invariant applies). Wired into `build-all.sh` post-export (not as an Xcode Run Script phase — merge-hostile pbxproj pollution, and the build-all script is the canonical release path anyway). _(It is step 7, "Release-binary scan".)_

### `get-task-allow` "<false/>" entries

Xcode sometimes emits `<key>get-task-allow</key><false/>` in the entitlements dict (rather than omitting the key). That's fine — the check in `check-release-binary.sh` only fires on `<true/>`.

## Resource resolution (forward reference)

Per `design-modularity.md`, single-source lookup functions live in the Python code. For the sidecar path specifically:

- **FFmpeg + ffprobe** — Swift's `BristlenoseShared.bundledBinaryEnvironment(for:)` reads `Contents/Resources/{ffmpeg,ffprobe}` (siblings of the sidecar dir, not under a `/bin/` subdir) and passes them via `BRISTLENOSE_FFMPEG` / `BRISTLENOSE_FFPROBE` env vars at sidecar spawn time. Python's `bristlenose.utils.bundled_binary.bundled_binary_path(name)` resolves in three branches: env var → bundle-relative path under `_BRISTLENOSE_HOSTED_BY_DESKTOP=1` → `shutil.which`. CLI users skip the env vars and fall through to `which`. Shipped `bundled-binary-helper` merge `670a002`.
- **Whisper models** — env var `BRISTLENOSE_WHISPER_MODEL_DIR` → `~/Library/Application Support/Bristlenose/models/` → HuggingFace cache. Background Assets writes to Application Support in public beta. _As built (18 Nov 2026): the pack lives in the system's container and the host hands its path to the sidecar in `BRISTLENOSE_WHISPER_MODEL_DIR`; on the store build it is the only model, `large-v3-turbo` (`docs/design-whisper-delivery.md` §11 D16)._ No model is bundled in the `.app`: until 1 Dec 2026 every build carried a faster-whisper `small.en` (483 MB) that the MLX-only sidecar could not load, and the shippable gates now refuse `Contents/Resources/models`.
- **Credentials (implemented, C3)** — `BristlenoseShared.overlayAPIKeys()` (moved here from `ServeManager`) reads the **active** provider's Keychain entry via Security.framework (`SecItemCopyMatching`) at sidecar launch and injects its `BRISTLENOSE_<PROVIDER>_API_KEY` env var. (Active-provider-scoped at spawn time; the LLM Settings *status board* reads all providers eagerly — a separate path. Host store is the data-protection keychain, plus — since 4 Sep 2026 — a login-keychain copy of each CLI-shared key so a terminal `bristlenose run` sees the same key; `design-keychain.md` §"One keyspace, two keychains".) Python reads them via pydantic-settings before `_populate_keys_from_keychain` runs. **The sidecar does not call `SecItemCopyMatching`, does not exec `/usr/bin/security`, and does not need any keychain-access-groups or Security.framework entitlement.** It reads plain env vars. See the "Credential flow" section below for details, residual risks, and rationale vs. `pyobjc-framework-Security`.
- **Auth token** — server prints once at startup; Swift greps the token out of the sidecar's stdout. C1 may add structured-stdout (JSON line for handshake) if scraping proves fragile. _(The line is `[bristlenose] auth-token: <token>`; still scraped, no JSON handshake, 15 Dec 2026.)_

All four patterns are "Swift resolves via platform API, passes via env var, Python reads env." That's the no-fork principle from `design-modularity.md`.

**What the app downloads is data, never code (App Store §2.5.2; owner, 28 Nov 2026).** The Whisper weights, the voice model and the PII pack are data, not code, under guideline 2.5.2. They are weights read by libraries already in the signed bundle: no Python, no wheel, no executable. Today two of them download inside the app: the Whisper weights from Hugging Face (`hf_hub_download`, see §C5; the store build on macOS 26+ gets `large-v3-turbo` by Background Assets instead) and the voice model, TitaNet-small ONNX, hash-pinned and fetched on first use into the container (`stages/s05b_voice.py`). The PII pack, `en_core_web_lg`, has no Mac acquirer yet ([design-redact-pii.md](design-redact-pii.md)); the line covers it when one lands. Installing code is the other side of the line, and it refuses: every brew, pip, `spacy download` and `curl | sh` shellout raises `HostedInstallRefusedError` when `_BRISTLENOSE_HOSTED_BY_DESKTOP=1` (`installs_forbidden()` in `utils/package_install.py`, 26 Nov 2026). `tests/test_hosted_installers_refused.py` pins both answers, and its AST sweep fails on any new unguarded installer command in `bristlenose/`. A future download that is not plain data, such as a wheel, a `.so` or a script, crosses the line and needs its own ruling.

## Credential flow (C3, Apr 2026)

The sidecar never touches the macOS Keychain. Instead:

1. User enters an LLM API key via the app's Settings (Cmd+,) → LLM pane.
2. `LLMSettingsView` writes the key via `KeychainHelper.set()` to **both** the **data-protection keychain** (Security.framework, `SecItemAdd`/`SecItemUpdate`; `kSecUseDataProtectionKeychain`, team-scoped access group, iCloud-synced) **and** the login keychain — the copy `/usr/bin/security` can read — and reads both back (`design-keychain.md` §"One keyspace, two keychains"). Service names: "Bristlenose Anthropic API Key", "Bristlenose OpenAI API Key", etc. — one table, `bristlenose/providers.py` `CREDENTIALS`, mirrored by `KeychainHelper.serviceNames` and pinned by `tests/test_swift_python_contract.py`.
3. On project open, `ServeManager.start(projectPath:)` builds a minimal env dict (`PATH`, `HOME`, locale, preferences overlay) and calls `overlayAPIKeys(into:using:)`.
4. `overlayAPIKeys` reads the **active** provider's key (`KeychainStore.get`); when non-empty it sets `BRISTLENOSE_<PROVIDER>_API_KEY` on the env dict and logs presence only, never the value. When no provider is active it falls back to the Python default provider's key (`BristlenoseShared.pythonDefaultProvider`), so Python's default + the injected key stay coherent. (Eager all-four reads were reverted from this spawn path — that breadth lives only in the Settings status board.)
5. The env dict is attached to a `Process`, which spawns the sidecar. Foundation copies the strings into `posix_spawn` argv.
6. Python's pydantic-settings reads each `BRISTLENOSE_*_API_KEY` into the corresponding `BristlenoseSettings.*_api_key` field before `_populate_keys_from_keychain` runs. The keychain-fallback path in `credentials_macos.py` never triggers in the sandboxed sidecar because the field is already populated.

**The sidecar requires no `keychain-access-groups` entitlement, no Security.framework linkage, and no temporary-exception entitlements.** It is a consumer of env vars. Under App Sandbox this path just works. The *unsandboxed CLI* on the same Mac is the other consumer: it reads the login-keychain copy the app maintains, so a key entered in Settings works in a terminal too. (The **host** carries `keychain-access-groups`, in its `.entitlements` files; see the note under [§Entitlement table](#entitlement-table).)

**Why env-var injection instead of `pyobjc-framework-Security`:**
- Adding `pyobjc-framework-Security` to `pyproject.toml` would either (a) break CLI install on Linux/Windows, or (b) sit in a `[macos]` extra that CLI users must remember to add — both violate the no-fork principle from `design-modularity.md`.
- Env var injection is symmetric with the existing `BristlenoseShared.overlayPreferences` pattern (LLM provider, model, Azure endpoint etc. are already passed this way).
- Keys live in-process only; no disk write.

**Residual risks (documented, not fixed in alpha):**
- `ps -E <pid>` shows the full env block to any same-UID process. An attacker with same-UID code execution can therefore scrape keys from the sidecar's environment while it runs. But that same attacker can also call `SecItemCopyMatching` directly against the login keychain, so the net attack-surface delta is small. Honest framing in SECURITY.md: keys "never persist to disk," not "never leave Keychain."
- Crash dumps may contain the Swift-side `env` dictionary. Zeroing Swift `String` memory is not reliably possible without dropping to C; we rely on the same-process-access-equals-keychain-access argument above.
- **Log redaction is two-layered (C3, `8a41f60` + `c17954d`):**
  - **Runtime regex** — `ServeManager.handleLine` applies `redactKeys(in:)` before appending lines to `outputLines`. Three key shapes matched: Anthropic (`sk-ant-...`), OpenAI (`sk-proj-...` and classic `sk-...`), and Google (`AIza...`). Azure is deliberately skipped — its 32-char hex format collides with UUIDs and SHAs producing too many false positives; a pre-beta re-audit is tracked in the maintainer's private backlog. Auth-token parse runs *before* redaction so base64url tokens can't collide. _(Checked 15 Dec 2026: the function is now `BristlenoseShared.redactKeys(in:)`, called by `ServeManager` for serve output and by `PipelineRunner` for run output.)_
  - **Source-level grep** — `desktop/scripts/check-logging-hygiene.sh` scans `.swift` files under `desktop/Bristlenose/Bristlenose/` (excluding `*Tests.swift`) for logger calls and `print()`/`os_log`/`NSLog` calls that interpolate credential-shaped identifiers (`key|secret|token|credential|password`) without a `privacy: .private|.sensitive` marker, and for `print(env ...)` dumps. Allowlist at `desktop/scripts/logging-hygiene-allowlist.md` uses `HYG-<N>` markers. Wired as `build-all.sh` pre-flight step 1a — fails fast before archive. Runtime and source gates are belt-and-braces: one catches active regressions, the other prevents them being introduced.

**Post-alpha knobs (not scheduled):**
- Biometric gate on Keychain access (`kSecAttrAccessControl` + `.biometryCurrentSet`) — post-alpha Settings toggle.
- Key rotation / revocation flow — manual today (re-enter in Settings → `bristlenosePrefsChanged` notification → `ServeFleet.applyEnvChange()` → fresh env dict on next spawn).

## Validation gates

Four gates run at different points in the build. Each exists because a specific class of defect shipped or nearly shipped, and can't be caught by unit tests against the editable install.

| Gate | Stage | Commit | Catches |
|---|---|---|---|
| `check-logging-hygiene.sh` | `build-all.sh` pre-flight (step 1a) | `c17954d` (C3) | Swift logger / `print` / `os_log` calls that interpolate credential-shaped identifiers without `privacy: .private|.sensitive` marker; `print(env ...)` env-dict dumps |
| `check-bundle-manifest.sh` | `build-all.sh` pre-flight (step 2a) | `673ddee` (C3, BUG-6) | Runtime-data directories (yaml/md/json/etc.) present in `bristlenose/` but absent from `datas` in the PyInstaller spec. AST-parses the spec; walks the source tree; requires every covered dir or an allowlist entry (`BMAN-<N>` marker) |
| `check-release-binary.sh` | Post-archive + post-export | `73093ff` (C1), extended `cd04ee9` (C2) | `BRISTLENOSE_DEV_*` string literals in any Release Mach-O (a `#if DEBUG` guard accidentally removed); `get-task-allow=TRUE` entitlement (Debug-only debuggability, silently App-Store-rejected). Skips the Python sidecar's `Contents/Resources/bristlenose-sidecar/*` subtree — Python strings are expected there and no Swift `#if DEBUG` invariant applies |
| `bristlenose doctor --self-test` | Runtime (sidecar self-check) | `52024f8` (C3) | Bundle-integrity drift at deployment time — the sidecar verifies its own `datas` payload is present and shaped as expected. Gives the `doctor` command a sidecar-aware path rather than assuming a CLI install |

Ordering matters. The logging-hygiene and bundle-manifest gates fail fast (seconds) before the 3-minute PyInstaller build. The strings/`get-task-allow` gate runs after archive because it's scanning the built artefact.

> _Checked 15 Dec 2026._ The table is the four C3 gates. Two of its "Stage" cells have moved: `check-bundle-manifest.sh` is pre-flight **1b**, and `doctor --self-test` runs **before signing**, in `ensure-sidecar.sh` step 3a. It cannot run once the sidecar is signed with the sandbox entitlement, and `build-all.sh` step 2a only asserts that it ran against this bundle. Many more gates have joined since. Where they run today:
>
> | Where | Gates |
> |---|---|
> | `build-all.sh` pre-flight (1, 1a–1c-ter) | `check-build-env.sh`, `check-logging-hygiene.sh`, `check-appearance-seam.sh`, `check-window-surfaces.sh`, `check-menu-routing.sh`, `check-bundle-manifest.sh`, `check-deployment-floors.sh`, `scripts/check-release-holds.py`, `scripts/check-migrations-frozen.py`, `scripts/build-file-corpus.py --check-tree` |
> | `build-all.sh` 1c, 1d | Swift unit suite (`test-swift.sh`), StoreKit suite (`test-storekit.sh`); signed builds only |
> | Inside the sidecar build (`build-sidecar.sh`, `ensure-sidecar.sh`) | `check-bundle-integrity.py`, `check-sidecar-mlx-floor.sh`, `doctor --self-test` (pre-sign), `check-ffmpeg-licence.sh` (inside `build-ffmpeg-lgpl.sh`) |
> | `build-all.sh` 2a–2d | self-test assertion, supply-chain inventory, `check-sidecar-appstore-strings.sh`, `.mcpb` packing and its gate |
> | `build-all.sh` 7, 8, 10 | `check-release-binary.sh`, provisioning profile, the battery (a–g) |
> | Before upload | `check-pkg-shippable.sh` (App Store `.pkg`, run by `upload-testflight.sh`; rows include nested executables, the MCP and speech helpers, the MLX floor, Background Assets, no bundled model, and 6h no Accelerate or JIT via `check-accelerate-imports.sh`), `check-dmg-shippable.sh` (`.dmg`) |
>
> [`desktop/scripts/README.md`](../desktop/scripts/README.md) is the index of what each script checks.

## Fail-loud contracts

The C3 smoke test surfaced that **silent fallback to the deprecated static render masked a functional regression (BUG-3)**. The architectural response: fail loud at every layer where a missing or malformed bundle component could hide a real bug.

| Contract | Enforced by | What used to happen instead |
|---|---|---|
| **React bundle missing** → HTTP 500 + clear error page | `bristlenose/server/app.py:_mount_prod_report` (`3a9bc6a`) | Silently served the deprecated Jinja2 static-render HTML. Masked the BUG-3 regression — the C3 smoke test saw a plausible-looking Bristlenose UI without noticing it wasn't the React SPA |
| **Bundle data missing** → `build-all.sh` fails pre-PyInstaller | `check-bundle-manifest.sh` | Bundle would build successfully, sidecar would crash at runtime with `FileNotFoundError` on first use of the missing data (BUG-4, BUG-5 class) |
| **Dev env-var leak into Release Mach-O** → archive gate fails | `check-release-binary.sh` | Release binary would carry `BRISTLENOSE_DEV_*` string literals readable via `strings <binary>`. Potentially exploitable; certainly an App-Store-review smell |
| **Log hygiene violation** → pre-flight fails | `check-logging-hygiene.sh` | Swift-side API-key interpolation without a `privacy: .private` marker would ship into production and leak keys to Console.app / unified logging archives |
| **Both dev env vars set** → `SidecarMode.resolve` returns `.failed` | `SidecarMode.swift` | Silent misconfiguration; mode selection would have been ambiguous |
| **`codesign --timestamp` silently degrades to `--timestamp=none`** → sign-script asserts and fails | `sign-sidecar.sh` / `sign-ffmpeg.sh` post-sign `grep "Timestamp="` | Un-notarisable signature; notarisation failure hours later |

Lesson from the smoke test: treat "the pipeline produced an artefact" as weak evidence. A gate that fails loud at the earliest layer prevents a downstream audit (human or reviewer) from being the first thing to notice.

## Open questions (C2 onwards)

- ~~**What extra entitlements does App Sandbox need?** Track A's violation log will tell us.~~ _Answered — the entitlement table above is the set, both configs sandboxed since 2 Jul 2026._ The sidecar itself only needs `inherit`; all user-facing entitlements (files, network, bookmarks) go on the parent `.app`.
- ~~**Does mlx_whisper need any runtime-allow keys?** Not observed in C0 (no inference run). Surface in C2 integration test.~~ _Answered: it did, through numba and llvmlite (`allow-jit` and `allow-unsigned-executable-memory`, 7 Jun – 1 Dec 2026). Since numba left the bundle on 1 Dec 2026 it needs none; see the entitlement table._
- **What happens when the user's Mac has no Metal GPU support** (e.g. x86_64 Mac running Rosetta on the arm64 sidecar)? The sidecar is `target_arch="arm64"`; Rosetta shouldn't apply. Still worth a compatibility matrix.

## Cross-references

- [`docs/design-modularity.md`](./design-modularity.md) — what gets bundled
- [`docs/design-desktop-build-orchestration.md`](./design-desktop-build-orchestration.md) — `ensure-sidecar.sh`, the incremental build
- [`docs/design-dmg-build.md`](./design-dmg-build.md) — the Developer ID `.dmg`
- [`docs/design-keychain.md`](./design-keychain.md) — the two keychains
- [`docs/design-subprocess-lifecycle.md`](./design-subprocess-lifecycle.md) — orphan attach, PID file format
- [`docs/design-whisper-delivery.md`](./design-whisper-delivery.md) — Whisper models and Background Assets
- The maintainer's private notes (gitignored, not in this repo): the Track C C0–C5 sprint plan; the App Store checkpoint list, §3–§5 (sandbox, signing, Hardened Runtime checkpoints); `c2-session-notes.md` (C2 session notes, gotchas, resume-cold guide); `c3-session-notes.md` (C3 session notes: Keychain injection, redactor, BUG-3..6 smoke-test findings)
- [`desktop/bristlenose-sidecar.spec`](../desktop/bristlenose-sidecar.spec), [`desktop/bristlenose-sidecar.entitlements`](../desktop/bristlenose-sidecar.entitlements), [`desktop/sidecar_entry.py`](../desktop/sidecar_entry.py) — sidecar packaging
- [`desktop/scripts/build-all.sh`](../desktop/scripts/build-all.sh) — C2 end-to-end orchestrator
- [`desktop/scripts/build-sidecar.sh`](../desktop/scripts/build-sidecar.sh), [`desktop/scripts/sign-sidecar.sh`](../desktop/scripts/sign-sidecar.sh), [`desktop/scripts/fetch-ffmpeg.sh`](../desktop/scripts/fetch-ffmpeg.sh), [`desktop/scripts/sign-ffmpeg.sh`](../desktop/scripts/sign-ffmpeg.sh) — C2 build + sign chain
- [`desktop/scripts/ensure-sidecar.sh`](../desktop/scripts/ensure-sidecar.sh) — runs the chain above, only what changed
- [`desktop/scripts/check-release-binary.sh`](../desktop/scripts/check-release-binary.sh) — post-archive gate (strings + `get-task-allow`)
- [`desktop/scripts/check-bundle-manifest.sh`](../desktop/scripts/check-bundle-manifest.sh) — C3 source→spec coverage gate (BUG-6)
- [`desktop/scripts/check-logging-hygiene.sh`](../desktop/scripts/check-logging-hygiene.sh) — C3 Swift-side credential-string hygiene gate
- [`desktop/scripts/check-pkg-shippable.sh`](../desktop/scripts/check-pkg-shippable.sh) — the `.pkg` gate before upload
- [`desktop/Bristlenose/ExportOptions.plist`](../desktop/Bristlenose/ExportOptions.plist) — `xcodebuild -exportArchive` options
- [`desktop/Bristlenose/Bristlenose/SidecarMode.swift`](../desktop/Bristlenose/Bristlenose/SidecarMode.swift) — mode resolution contract
- [`desktop/Bristlenose/Bristlenose/ServeManager.swift`](../desktop/Bristlenose/Bristlenose/ServeManager.swift) — spawn, readiness, token, warm slot
- [`desktop/Bristlenose/Bristlenose/BristlenoseShared.swift`](../desktop/Bristlenose/Bristlenose/BristlenoseShared.swift) — `overlayAPIKeys`, `bundledBinaryEnvironment`, `redactKeys` (C3)
- [`bristlenose/server/lifecycle.py`](../bristlenose/server/lifecycle.py) — exit logger, parent-death watcher, handshake cleanup
- [`desktop/v0.1-archive/bristlenose-sidecar.spec`](../desktop/v0.1-archive/bristlenose-sidecar.spec) — prior art

---

# Part 3 — History

Kept as written, for the reasoning and the evidence. Nothing here describes the current build unless a dated note says so; Part 2 is the current state.

## Origin and truing banners

_Written 18 Apr 2026 as Track C C0 spike output; updated through C3 (21 Apr 2026) with post-smoke-test bundle-data requirements, validation gates, and fail-loud contracts. Trued 28 Apr 2026 against the empty-ents retest (RED), the App-Store-flow `build-all.sh` end-to-end fixes, and the App-Store-only / Developer-ID-deferred distribution decision. Covers entitlements, signing, bundling, and runtime resource resolution for the bundled PyInstaller sidecar on macOS. Cross-channel component decisions (what ships where, and why) live in [`design-modularity.md`](./design-modularity.md) — this doc is strictly Mac-specific mechanics._

> **Trued 28 Apr 2026 against `sidecar-signing` HEAD `8cfd2ee`.** Status block, entitlement-table justification, and verification battery updated to reflect: empty-ents retest result (RED — Python.framework's nested `_CodeSignature/` seal is the empirical reason DLV stays); `build-all.sh` end-to-end working for App Store flow (Mac Installer Distribution cert added; notarisation + stapling + spctl correctly skipped because notarytool only accepts Developer ID); SECURITY #5/#8 unblocker shipped; libproc-only zombie cleanup. New §"App Store distribution flow" section. §"Notarisation + stapling" preserved verbatim under a "Deferred — Developer ID flow" header (revisit at ~10k paying users per memory `project_developer_id_revisit.md`).

## Status (C2–C3 + post-C3 hardening, 28 Apr 2026)

_The checklist as it stood at the end of the April sprint, with the corrections added later. For today's state read Part 2._

- ✅ Trimmed PyInstaller spec at `desktop/bristlenose-sidecar.spec` (MLX-only; ctranslate2 / faster-whisper excluded). **Corrected 20 Sep 2026:** this bullet also listed presidio / spaCy as excluded, which was true when written and stopped being true on 12 Sep 2026 — they are **bundled** (`bristlenose-sidecar.spec:248`, which warns against re-excluding them). Only the ~425 MB `en_core_web_lg` weights are excluded and fetched at runtime; that code/data split is what keeps the download clear of App Store §2.5.2. See [design-redact-pii.md](design-redact-pii.md). _(The spec has grown since; the warning is around line 312 on 15 Dec 2026.)_
- ✅ Sidecar builds, real-identity codesigns with Hardened Runtime, serves HTTP on localhost under `bristlenose serve`.
- ✅ **Minimum entitlement set empirically confirmed:** one key only (`cs.disable-library-validation`). Empty-entitlements retest ran 28 Apr 2026 — RED. PyInstaller's bundled `Python.framework/Versions/3.12/Python` carries an internal `_CodeSignature/` seal distinct from the per-binary signatures applied by `sign-sidecar.sh`. AMFI reads the framework's nested seal at dlopen, not the per-binary resign — so unified-identity signing across individual Mach-Os does not reach the framework's identifier. DLV stays. Path forward (parked): treat Python.framework as a unit with `codesign --force` on the directory itself, properly resealing the internal `_CodeSignature`. The empirical comment block in [`desktop/bristlenose-sidecar.entitlements`](../desktop/bristlenose-sidecar.entitlements) is the canonical record (commit `8cfd2ee`).
- ✅ **Sidecar resolution** refactored to pure `SidecarMode.resolve(…)` (C1).
- ✅ **Parallel per-Mach-O signing** via bash `wait -n` pool, SHA256 manifest, trusted-timestamp assertion per file (C2).
- ✅ **ExportOptions.plist + pbxproj Manual signing** — Release flipped to Apple Distribution + Bristlenose Mac App Store profile + Team `Z56GZVA2QB`; Debug stays Automatic (C2). `installerSigningCertificate` (`3rd Party Mac Developer Installer`) added 28 Apr (`1ee30eb`) to sign the `.pkg` wrapper; required for App Store upload.
- ✅ **`build-all.sh` end-to-end** for the App Store flow (28 Apr 2026, `1ee30eb`). See §"App Store distribution flow" below for the dual-cert ExportOptions, the xcarchive-`.app` fallback when `method=app-store` exports only a `.pkg`, and the `pkgutil --check-signature` replacement for `spctl`.
- ✅ **Strings gate + `get-task-allow` gate** on every archived Mach-O (`check-release-binary.sh`, C2).
- ✅ **Keychain credential flow** — Swift reads Keychain via `Security.framework` and injects `BRISTLENOSE_<PROVIDER>_API_KEY` env vars at sidecar launch (C3). Python `credentials_macos.py` subprocess-exception broadened to cover sandbox-denied cases. Runtime log redactor + source-level `check-logging-hygiene.sh` CI gate for Anthropic/OpenAI/Google key shapes.
- ✅ **Bundle-data coverage** — BUG-3/4/5 fixed in C3 (React SPA `static/`, codebook YAMLs, llm/prompts all now hard-required in the spec). `check-bundle-manifest.sh` regression gate (BUG-6) added as `build-all.sh` pre-flight. `bristlenose doctor --self-test` gives the sidecar a runtime self-check path.
- ✅ **Fail-loud on missing React bundle** — `_mount_prod_report` returns HTTP 500 with a clear error page rather than silently falling back to the deprecated static-render HTML (which masked BUG-3 in the C3 smoke test).
- ✅ **SECURITY #5 + #8 unblocked** (26 Apr 2026, commits `823f9be` `fdf90dc` `92a1d36` `38808fe`). Both `SecurityChecklist.swift` `#error` directives gone; Release archives compile. _(The emptied `SecurityChecklist.swift` was deleted on 15 Dec 2026, `e5f91e2d8`.)_
- ✅ **Zombie cleanup is libproc-only** (`5471b35`, 28 Apr 2026). `proc_listpids` + `proc_pidfdinfo(PROC_PIDFDSOCKETINFO)` replace the `lsof` exec; combined with the earlier `proc_pidpath` replacement for `/bin/ps` (`38808fe`), the entire supervisor path survives the Track A sandbox flip with no further changes. _Corrected 13 Oct 2026: not the entire path. The orphan-attach probe (`PipelineRunner.aliveOwnedRunPID`) kept two `/bin/ps` execs, which the sandbox refused on every launch from 14 Jul (`Operation not permitted`, measured 12 Oct 2026 from the sandboxed Debug test host); the refusal read as "not ours" and deleted the PID file, so a relaunch mid-run never re-attached. Libproc with a start-time token since `ac1415fc`; `design-subprocess-lifecycle.md` carries the as-shipped format._
- 🟡 **C3 smoke test (manual, Step 6)** parked for human — Xcode Cmd+R with a throwaway Anthropic key; procedure in `~/.claude/plans/c3-closeout.md`.
- ✅ Bundle size 425 MB (S3 torch eviction landed 4 May 2026 — torch + onnxruntime + the four upstream torch importers excluded; mlx packaging fixed via `collect_all`). See §"Bundle-size findings". _(372 MB on the 15 Dec 2026 local build; see Part 2, [§What the bundle holds today](#what-the-bundle-holds-today).)_
- ✅ **`com.apple.security.inherit`** verified end-to-end through Track A — A1 added the key (`cd4a5c6` on `sandbox-debug`), A1c confirmed the bundled sidecar spawns under inherited sandbox, A2 (`49cb600` on `track-a-a2-network-server`) confirmed FastAPI `bind()` on 127.0.0.1:9131 succeeds with the parent's `network.server` reaching the child via `inherit`. Sidecar requests no sandbox keys of its own.
- ✅ **Host App Sandbox set (Debug-only)** — empirical floor as of A2: `app-sandbox` + `network.client` (LLM HTTPS + Ollama localhost) + `network.server` (sidecar `bind()`) + `files.user-selected.read-write` (folder picker + bookmark XPC bootstrap). All four are build-setting-driven in `Bristlenose.xcodeproj/project.pbxproj` (`ENABLE_APP_SANDBOX`, `ENABLE_OUTGOING_NETWORK_CONNECTIONS`, `ENABLE_INCOMING_NETWORK_CONNECTIONS`, `ENABLE_USER_SELECTED_FILES`); no host `.entitlements` file. **Release now matches Debug (flipped 2 Jul 2026)** — same four settings + `ENABLE_HARDENED_RUNTIME = YES`, required for a sandboxed MAS/TestFlight upload. _(Checked 15 Dec 2026: "no host `.entitlements` file" is no longer true; see the note under Part 2's [§Entitlement table](#entitlement-table).)_
- 🟢 **Sandbox iteration helper** — `desktop/scripts/reset-sandbox-state.sh` (`ff96766` / `ff57801` / `730367d`). Wipes `~/Library/Containers/app.bristlenose/Data/*`, drops UserDefaults, kills zombies, frees ports. Required because stale Container state reproducibly trips `EXC_BREAKPOINT` in `_libsecinit_appsandbox.cold.*` between launches even when entitlements are correct. Documented in `desktop/CLAUDE.md` "Sandbox iteration" gotcha.

## How this was determined (C0 spike, 18 Apr 2026 — historical baseline)

> **Status: superseded as a justification but retained as evidence.** The four-run table below was produced at C0 against an ad-hoc-signed bundle, before the C2 unified-identity sign chain existed. The clean outcome ("only DLV is load-bearing") was correct in shape but its *reason* was not the one we hypothesised. The §"Why DLV survives unified-identity signing" subsection (Part 2) replaces the reasoning while keeping the original evidence visible.

Test rig: `desktop/scripts/build-sidecar.sh` produces a `--onedir` PyInstaller bundle, signs it (default ad-hoc for local iteration; `SIGN_IDENTITY="Apple Distribution: …"` for TestFlight) with `codesign --force --options=runtime --entitlements …`, and runs it as `./bristlenose-sidecar --port 18150 --no-open /tmp/scratch`.

Four signing runs:

| Entitlements | Outcome |
|---|---|
| `cs.disable-library-validation` + `cs.allow-unsigned-executable-memory` (v0.1 set) | HTTP 404 on `/` at t=1s — alive |
| `cs.allow-unsigned-executable-memory` only | HTTP 404 at t=1s — alive (library validation didn't fire despite entitlement absent, but this turned out to be because we hadn't first `--remove-signature`'d the outer binary; the inner re-signs still had full entitlements from the previous run. After `codesign --remove-signature` + re-sign, this config DIES at load with "different Team IDs") |
| `cs.disable-library-validation` only | HTTP 404 at t=2s — alive |
| Empty `<dict/>` | `[PYI-XXXX:ERROR] Failed to load Python shared library … code signature … not valid for use in process: mapping process and mapped file (non-platform) have different Team IDs` |

Clean outcome: `cs.disable-library-validation` is the only load-bearing key.

### What wasn't tested

- **App Sandbox.** ~~Hardened Runtime fires without the sandbox; the sandbox only engages when the parent `.app` opts in. Track A will re-exercise the MVP flow with sandbox on and enumerate file/network/bookmark entitlements from Console `deny(1) …` entries.~~ **Updated 1 May 2026:** Track A has now exercised the MVP flow with sandbox on for Debug builds — A1 (29 Apr) added the `app-sandbox` + `inherit` baseline and cleared the bookmark XPC deny via `files.user-selected.read-write`; A1c (30 Apr) verified bundled-sidecar spawn under inherited sandbox and surfaced the `network-bind` deny on 9131; A2 (1 May, this branch) granted `network.server` and verified `bind()` succeeds. Beats 1 + 3 reachable end-to-end under sandbox-on Debug. ~~**Still not tested under sandbox-on:** beats 6+ (pipeline run — gated by an unrelated stale code path in `PipelineRunner.findBristlenoseBinary()` that wasn't migrated to `SidecarMode.resolve()` when C1 landed); FFmpeg subprocess; Whisper model download; LLM call telemetry path; Release config sandbox flip.~~ _All exercised since: Release sandbox flipped 2 Jul 2026 (entitlement table above), and every TestFlight build from 0.20.0 runs the full pipeline sandboxed. Two things the sandbox was found to refuse that nothing here predicted: `Process()` exec of `/bin/ps` (orphan attach, fixed 12 Oct 2026) and `/usr/bin/security` (the CLI keychain path, `design-keychain.md`). Measured 13 Oct 2026: a security-scoped extension follows a same-volume Finder rename of the granted folder, and the bookmark minted at the new path resolves from a cold relaunch._
- **Grandchildren.** FFmpeg launched by Python launched by Swift — signed separately per C2 with `bristlenose-ffmpeg.entitlements` (app-sandbox + inherit) by `sign-ffmpeg.sh`. _(This said the requirements "will be audited when the trimmed FFmpeg build lands"; our own build landed 25 Nov 2026, an LGPL build with the full native codec set rather than a trimmed one, and takes the same two entitlements.)_
- **Actual transcription.** The spike exercised `bristlenose serve` only — DB init, static routing, auth middleware. MLX inference was not run. If mlx-whisper turns out to need an extra key at model-load time, it'll surface in C1 when the integration test harness runs a real 10 s clip through. _(It did, on 7 Jun 2026: the two JIT keys in the entitlement table, removed again on 1 Dec 2026.)_

## Failure modes observed during C0

- Without `cs.disable-library-validation`: Python.framework fails to dlopen; `[PYI-XXXX:ERROR] Failed to load Python shared library`. Exit code 0 (PyInstaller swallows). Silent failure on the Swift side unless it polls health.
- Alembic path missing: `CommandError` at first DB init, process exits 0 with a Rich traceback on stderr. Caught by `datas` fix.
- Sidecar up but on the wrong port: HTTP connection refused from Swift, no error from sidecar. C1 shipped the `ServeManager.handleLine` "Report: http://…" readiness parser with a generation-guarded port-poll before state transitions to `.running`.

## Spike bundle layout

_The C0 bundle, 18 Apr 2026. Today's layout is in Part 2, [§What the bundle holds today](#what-the-bundle-holds-today): torch and onnxruntime left in May (onnxruntime came back in October for the voice pass), llvmlite and scipy on 1 Dec 2026._

The sidecar bundle builds into `desktop/Bristlenose/Resources/bristlenose-sidecar/` (gitignored). Xcode's "Copy Sidecar Resources" build phase stages it into `Bristlenose.app/Contents/Resources/bristlenose-sidecar/`. Shape:

```
bristlenose-sidecar/
├── bristlenose-sidecar       (the outer Mach-O, 5 MB)
└── _internal/
    ├── Python                (dyld stub → Python.framework)
    ├── Python.framework/     (CPython 3.12 runtime)
    ├── base_library.zip      (pure-Python stdlib frozen)
    ├── torch/                (288 MB — transitive; Background Assets candidate)
    ├── llvmlite/             (110 MB — transitive; Background Assets candidate)
    ├── onnxruntime/          (58 MB — transitive; Background Assets candidate)
    ├── mlx/                  (24 MB — ours)
    ├── scipy/                (37 MB — transitive; Background Assets candidate)
    ├── bristlenose/          (theme, data, locales, server/alembic)
    └── … every signed .so and .dylib
```

The flat `_internal/` layout is PyInstaller `--onedir`. Swift finds the outer binary at a fixed path; dyld resolves everything inside `_internal/` via embedded rpath.

## Bundle-size findings (deferred to Background Assets)

C0 baseline (18 Apr 2026): **644 MB**. By 4 May the bundle had drifted to **771 MB** because the build script (`build-sidecar.sh`) ran PyInstaller against the contributor's `.venv` — and BERTopic-spike packages (`sentence-transformers`, `transformers`, `bertopic`, `umap-learn`, `hdbscan`, `pynndescent`) plus `pytest-cov`'s `coverage` module had been pip-installed manually for the April spike. PyInstaller's analysis sees all of them.

**Surgical pass S1 + S2 (4 May 2026, branch `bundle-trim-s1-s2`):**

- **S1** — added `mlx_whisper.torch_whisper` to `excludes=[]`. It's an orphan checkpoint-conversion utility that does `import torch` at module top level; nothing else in `mlx_whisper` imports it. Verified via grep over the installed package.
- **S2** — `desktop/scripts/build-sidecar.sh` now creates a dedicated `.venv-sidecar/` from scratch on every run, installing only `.[serve,apple,desktop]`. The contributor's `.venv` (with `dev` extras) is left alone for tests/lint, but its drift no longer leaks into the bundle. Rebuild cost: ~30 s of pip install per build.

Result: 771 → **645 MB** (≈ −126 MB, matching the C0 baseline). BERTopic-spike packages and `coverage` are gone. Torch is **still** bundled — see corrected import paths below.

Transitive deps PyInstaller still pulls despite the `excludes` (pre-S3):

| Package | Size | Actual import path (verified via PyInstaller xref, 4 May 2026) |
|---|---|---|
| `torch` | 288 MB | Reached via four paths simultaneously: `huggingface_hub.serialization._torch` (mlx-whisper → huggingface_hub), `scipy._lib.array_api_compat.torch.*` (scipy probes torch on import), `onnxruntime.transformers.machine_info` (faster-whisper → onnxruntime, even though faster_whisper itself is in `excludes`), and `functorch.*` (torch's own internal subpackage). The S1 `mlx_whisper.torch_whisper` exclude was a contributor but not the sole cause — the doc previously claimed `tiktoken → transformers`, which is wrong; `transformers` was a contributor-venv leak now fixed by S2. |
| `llvmlite` | 110 MB | Via `numba`, which `mlx-whisper` requires as a runtime dep |
| `onnxruntime` | 58 MB | Via `faster-whisper`'s `vad.py` — `faster_whisper` is in `excludes` but PyInstaller's modulegraph still walks `onnxruntime` because it's also reached from `torch.onnx._internal.*` |
| `scipy` | 37 MB | Via `numba` (`scipy._lib.array_api_compat`) |

**Surgical pass S3 (4 May 2026, branch `bundle-trim-s3`):** kill all four torch incoming edges and let the package fall out:

| Step | Exclude added to spec | Bundle size after | Remaining torch incoming edges |
|---|---|---|---|
| baseline (S1+S2) | — | 645 MB | huggingface_hub.serialization._torch, huggingface_hub.hub_mixin, scipy._lib.array_api_compat.torch.*, onnxruntime.transformers.machine_info, functorch.* |
| S3.1 | `huggingface_hub.serialization._torch` | 645 MB | hub_mixin still hits torch; surgical step had to chase it next |
| S3.2 | `huggingface_hub.hub_mixin`, `scipy._lib.array_api_compat.torch` | 645 MB | onnxruntime, functorch (no surface drop yet — torch + onnxruntime still bundled) |
| S3.3 | `onnxruntime` (whole package) | 586 MB | functorch only |
| S3.4 | `torch`, `torchgen`, `torchvision`, `functorch` | **269 MB** | scipy._lib.array_api_compat.common._helpers (xref-only — torch is gone from disk) |
| S3.fix | `collect_all("mlx")` for libjaccl + metallib + missing pure-python submodules | **425 MB** | same — mlx packaging fix, see "MLX packaging" below |

Result post-S3: 645 → **425 MB** (≈ **−220 MB**). Torch (288 MB) and onnxruntime (58 MB) gone. The +156 MB rebound from `collect_all("mlx")` is `mlx.metallib` (157 MB of compiled Metal shaders) which the prior bundle had been silently dropping — see next subsection.

_Later, for the record (checked 15 Dec 2026): onnxruntime came back on 4 Oct 2026 for the voice speaker pass, with only `.transformers`, `.quantization` and `.tools` excluded. numba, llvmlite and scipy were excluded on 1 Dec 2026, about 156 MB, once word timing moved to numpy. The local build on 15 Dec 2026 is 372 MB._

### MLX packaging (S3 sidequest)

PyInstaller's default modulegraph analysis copies `mlx/core.cpython-312-darwin.so` and `mlx/lib/libmlx.dylib` but misses three bits the source venv layout assumes:

1. `mlx/lib/libjaccl.dylib` — sibling dylib that `libmlx.dylib` references via `@rpath/libjaccl.dylib`. Missing → `import mlx_whisper` raises `dlopen … Library not loaded: @rpath/libjaccl.dylib`.
2. `mlx/lib/mlx.metallib` — ~157 MB compiled Metal shader library that libmlx loads at first kernel dispatch. Distributed via the separate `mlx-metal` wheel, which installs into the same `mlx/` directory (its `top_level.txt` is `mlx`). Missing → opaque `nanobind: Encountered an error while initializing the extension.`
3. Pure-python submodules like `mlx.nn`, `mlx.optimizers`, `mlx.utils`, `mlx._distributed_utils` that mlx's native init probes via Py_ImportModule.

The fix is a single `collect_all("mlx")` call in the spec, mirroring the `pip install` view of the package. We bundle as binaries / datas / hiddenimports the three lists `collect_all` returns and pass them through to `Analysis()`.

**Why this didn't surface before S3:** torch was the first thing to fail in the import chain inside the bundle (`mlx_whisper.torch_whisper` → torch dylib trail, even though `torch_whisper` was in excludes the `from .audio import …` etc. paths still traverse). `bristlenose doctor` returned "mlx-whisper not installed" because of the torch failure, masking the libjaccl/metallib problem. Once torch was excluded the metallib failure became the surface error — which is when S3 caught it.

The spec-gate adjustment this needed (`check-bundle-manifest.sh` skipping `ast.Starred` elements) is in Part 2, [§Bundle data requirements](#bundle-data-requirements).

**C1 decision (18 Apr 2026): size optimisation deferred to Background Assets.** Still applies for everything below 425 MB. Per `design-modularity.md` §"Acquisition strategy: trickle to full capability", the alpha story is Apple Background Assets — Whisper models and large optional deps trickle in post-install (Wi-Fi-opportunistic, Apple-hosted, OS-scheduled) rather than bloating the initial `.app` download. S3 was a one-shot opportunity to get the bundle into a healthier shape without touching the dep graph; deeper trims (S4+ — splitting `faster-whisper` to a non-core extra, or moving `mlx.metallib` to a Background Asset) remain deferred.

What we ship in the alpha: whatever the post-S3 spec produces (425 MB). Track C C5 (post-alpha) may revisit if TestFlight reports cite bundle size as a friction point; more likely the work moves to Background Assets integration.

### Lesson — `excludes` doesn't kill a package, only one named import path

The 4 May surgical pass exposed a flawed mental model: "exclude `mlx_whisper.torch_whisper` and torch goes away." PyInstaller's `excludes=[…]` removes the named module from the bundle, and modulegraph won't *follow* imports from inside the excluded module — but if any **other** reachable module imports `torch` directly, torch is still pulled. Diagnosing requires reading `desktop/build/pyinstaller/bristlenose-sidecar/xref-bristlenose-sidecar.html` for the actual incoming-edge list, not assuming a single canonical hop. Future trim attempts must start with the xref, not with grep over `import torch`.

The dedicated `.venv-sidecar/` is the orthogonal lesson: any time the build inputs include a venv that humans can write to, the bundle drifts. CI-style builds run against a recreated-from-scratch venv so the bundle is a function of `pyproject.toml` + the spec, nothing else.

## Deferred — Developer ID flow (revisit at ~10k paying users)

> **Section status: deferred to future commercial scale.** Distribution decision (28 Apr 2026): the App Store flow above is Bristlenose's only distribution channel for alpha + beta + early commercial. Developer ID (direct download with notarisation + stapling + Sparkle updates) is **not** a parallel path being maintained alongside — it's deferred until ~10k paying users when the App Store cut becomes material relative to the engineering+ops cost of running a parallel direct-distribution channel. Trigger conditions, cost model, and a quick how-to for adding the cert when we revisit live in the user's `project_developer_id_revisit.md` memory note.
>
> **The Notarisation + stapling subsection below is preserved verbatim** as the design baseline for the eventual revisit. None of these scripts run today; `build-all.sh` skips them when `method=app-store` (the only method we use). Reading guide: treat the subsection as **specification of a future flow**, not a description of current behaviour.
>
> **Post-script, 4 Sep 2026 (truing):** superseded in August 2026 — the Developer ID `.dmg` is a live channel (`desktop/scripts/build-dmg.sh`: Developer ID Application identity, notarised via the `bristlenose-notary` keychain profile, stapled, `spctl`-validated; `docs/design-dmg-build.md`, `docs/release-channels.md`). "None of these scripts run today" and "the only method we use" are no longer true; the ~10k-users trigger was overtaken by the alpha `.dmg` decision. The subsection stays as the baseline the `.dmg` build grew from.

### Notarisation + stapling

`build-all.sh` steps 9–10:

1. `ditto -c -k --sequesterRsrc --keepParent <app> <app>.zip` — **never** plain `zip`, which mangles xattrs and symlinks inside `.app`.
2. `xcrun notarytool submit <zip> --keychain-profile bristlenose-notary --wait --output-format plist` — captures submission UUID from `:id`.
3. `xcrun notarytool log <UUID> --keychain-profile bristlenose-notary <log.json>` — assert `status == "Accepted"` explicitly. Don't trust `notarytool history` — it can show cached prior runs.
4. `xcrun stapler staple <app>`.

Credentials live as a `bristlenose-notary` profile in the login keychain. One-time setup:

```bash
xcrun notarytool store-credentials "bristlenose-notary" \
  --apple-id <your-apple-id> \
  --team-id Z56GZVA2QB \
  --password <app-specific-password>
```

App-specific password generated at [appleid.apple.com](https://appleid.apple.com) — revocable and regeneratable; no need to save outside the keychain.

**Shipped (Aug 2026).** The App Store Connect API key (`.p8` + key ID + issuer ID — `BRISTLENOSE_ASC_KEY_ID` / `_ISSUER_ID` / `_APPLE_ID`, `~/.private_keys/AuthKey_<id>.p8`) is what `desktop/scripts/upload-testflight.sh` authenticates with; the app-specific password now serves only the `bristlenose-notary` profile above. _This line said the key was deferred to post-alpha until 4 Sep 2026._

## Changelog

_Newest first. Kept at the end since the 15 Dec 2026 restructure, so the doc opens on the overview._

- _2026-12-15_ — restructured for reading from the top, with no content dropped: Part 1 (overview, where each part lives, a read-this-if map), Part 2 (current mechanics), Part 3 (history: the April status list, the C0 spike, bundle-size passes, the Developer ID plan, this changelog). Every heading cited from another file is unchanged. New sections: §What the bundle holds today (measured on the 15 Dec local build: 372 MB, 192 `.so`/`.dylib`), §Process lifecycle (`bristlenose/server/lifecycle.py`). Checked against the tree and flagged in dated notes rather than rewritten: the sidecar's own `app-sandbox` key had no table row; host rows labelled "Debug-only" are on in both configurations; the host has three `.entitlements` files; `build-all.sh` steps moved (fetch, build and sign through `ensure-sidecar.sh`; bundle manifest at 1b; self-test before signing); gate letters d2 and f; upload by `upload-testflight.sh`; five Xcode schemes; `_BRISTLENOSE_AUTH_TOKEN` is honoured when inherited; `redactKeys` lives in `BristlenoseShared`; the mlx-whisper open question marked answered. Pointers to the maintainer's private files are now described in words rather than by path (the leak-scan hook refuses those paths in new text); the earlier wording is in git history. Anchors: `desktop/scripts/build-all.sh`, `desktop/scripts/ensure-sidecar.sh`, `desktop/bristlenose-sidecar.entitlements`, `desktop/bristlenose-sidecar.spec`, `bristlenose/server/lifecycle.py`.
- _2026-11-28_ — §Resource resolution records the §2.5.2 boundary the owner approved: Whisper weights, the voice model and the PII pack are data, not code; installing code refuses inside the app. Anchors: `bristlenose/utils/package_install.py` `installs_forbidden()`, `tests/test_hosted_installers_refused.py`.
- _2026-11-27_ — the `fetch-ffmpeg.sh` bullet and the final verification battery name the licence gate, `check-ffmpeg-licence.sh` (`799d1a88b`). Anchor: `desktop/scripts/build-all.sh` gate g.
- _2026-11-26_ — trued for the LGPL FFmpeg (`--topic ffmpeg`): the `fetch-ffmpeg.sh` bullet and §C5 now describe our own build from six pinned source tarballs (`build-ffmpeg-lgpl.sh`) instead of martin-riedl.de's GPL download; the grandchild-entitlements bullet marked landed; the CVE cadence names the statically linked libraries; the privacy-manifest re-audit trigger marked as fired. Anchors: `desktop/scripts/build-ffmpeg-lgpl.sh`, `THIRD-PARTY-BINARIES.md`.
- _2026-10-13_ — trued up: the 28 Apr "entire supervisor path survives the sandbox" claim corrected (orphan attach exec'd `/bin/ps` until 12 Oct 2026); the untested-under-sandbox list and the first open question marked answered; the renamed-folder measurement recorded. Anchors: `ac1415fc`, `desktop/CLAUDE.md` renamed-folder entry.
- _2026-09-20_ — corrected the §shipped-state bullet that listed presidio / spaCy among the sidecar's PyInstaller excludes. They have been bundled since 12 Sep 2026 (commit "bundle presidio and spaCy; the weights still download"); only `en_core_web_lg` is excluded, as data. Anchors: `desktop/bristlenose-sidecar.spec:248-258`.
- _2026-09-04_ — trued for the two-keychain change (`--topic keychain`): §Credential flow step 2 writes **both** the data-protection keychain and a login-keychain copy the CLI reads, both read back; the resource-resolution bullet says so; the sidecar still needs no keychain entitlement but is no longer the only consumer. Two "deferred" claims about credential-bearing scripts were false: the Developer ID `.dmg` has been a live channel since August (`build-dmg.sh`, notarised, stapled) and TestFlight uploads authenticate with the App Store Connect API key, not an app-specific password — both marked with dated post-scripts, bodies kept. `fetch-ffmpeg.sh` downloads from `ffmpeg.martin-riedl.de`, not evermeet.cx. Two commits on 3 Sep had edited the body without a changelog line; recorded here.
- _2026-06-21_ — trued against `main` (warm-sidecar-pool merge `78b2d40`): added a "Warm-sidecar pool (Phase A2)" lifecycle addendum to the SidecarMode contract (park-on-switch + synchronous re-point; spawn / port / credential mechanics unchanged and still accurate). Cross-refs `design-desktop-switch-performance.md` rather than duplicating the perf model. Anchors: `ServeManager.swift`, `ParkedSidecar.swift`.
- _2026-04-28_ — see the "Trued 28 Apr 2026" banner (Part 3, §Origin and truing banners) (Track C C0–C3 spike + App-Store distribution flow; entitlement-table empirical result).
