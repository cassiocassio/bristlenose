---
status: proposed 11 Dec 2026, revised 12 Dec after a three-way review (Fable, a blind Codex pass, William of Ockham adjudicating); nothing built. Important, not urgent (owner, 11 Dec); parked while the first App Store approval is pending. The submitted frames stay as approved on 29 Nov. Supersedes the capture thinking in `design-docs-system.md` Part D4–D5 where marked DEPRECATED below.
last-trued: 2026-12-12
trued-against: design-docs-system.md D4/D5 (3 Aug 2026), design-lens-system-audit.md §8 (24 Nov), design-guest-walk.md (20 Oct), bristlenose/llm/output_language.py (22 Sep), scripts/asc-listing.py `shots`, desktop/Bristlenose/Bristlenose/I18n.swift, SubscriptionStore.swift
---

# Screenshots: one pipeline for the store and the docs

*A plan, 11 Dec 2026, revised 12 Dec. Every figure is a proposal unless dated. Private launch notes are referred to, never quoted.*

## Why this replaces the old thinking

`design-docs-system.md` Part D was written on 3 Aug 2026 for one consumer (the docs), one language, a handful of shots. Since then the store set was made by hand, the store listing went multilingual, the guest walk and the Playwright and style-guide routes appeared, and generated text started following the UI language. The questions are now: **two consumers with different needs, light and dark, many languages, several app configurations, and data a reader finds credible.** Done by hand that is thousands of images; it has to be a pipeline.

## Old assumptions, marked

| Assumption (where) | Status | Why |
|---|---|---|
| ~~"English-only images; 21 locales × 2 themes is the arithmetic that kills it" (docs D5)~~ | **DEPRECATED** | Once capture is unattended the arithmetic is machine time, and the store already ships per-locale screenshot sets (`asc-listing.py shots`). English stays the docs default; locale is an axis switched on per shot set. |
| ~~"Hand-crop the one or two inline controls. No infrastructure." (D4 step 1)~~ | **DEPRECATED** | The 29 Nov store set was hand-captured and cost a session of judgement calls; it is the thing we do not want to repeat. |
| ~~"Native shots stay small and deliberately chosen" (D4)~~ | **DEPRECATED as a size limit**, kept as a *necessity test* | The catalogue may be large; each shot still has to justify itself on the D1 ladder. |
| ~~Demo data is the Fishkeeping set; the smoke fixture "too small to photograph well" (D4)~~ | **DEPRECATED** | Opholdsstue (fictional shop, sanitised from a real study) is the store set's subject and, from 12 Dec, the docs' too. Fishkeeping stays a stress dataset. |
| ~~"Regenerate web shots every build and never commit" as the whole policy (D4)~~ | **NARROWED** | Holds for web-engine docs shots. Native shots need a GUI session, so they are built per store submission and kept as artefacts. |
| ~~XCUITest for navigation "only if re-shooting proves painful" (D4 step 3)~~ | **DEPRECATED** | The guest walk already drives the app by accessibility element; that is the navigation engine. `screencapture -l<windowID>` stays for the picture. |
| ~~A host-side capture kit tied to one Mac's display geometry~~ | **DEPRECATED** | `shot.sh`/`arrange.applescript` hard-code one machine's coordinates. Capture runs in a clean Tart guest. |
| ~~Storybook as the route to component shots~~ | **DEPRECATED here** | `/report/style-guide` exists as a route (25 Nov) and Playwright is the floor. Audit §8 still lists Storybook as a candidate; this is this doc's ruling, not the audit's. |
| D1 ladder, necessity test, D2 channel rule, D3 SF Symbols (screenshot yes, redraw no) | **STILL TRUE** | They govern *what* is worth shooting. |
| `--screenshot-mode` as "the load-bearing investment" (D4 step 2) | **STILL TRUE, widened** | Now a *scene* (study × locale × theme × size × steps), not one flag. |

## Two consumers, one catalogue

| | Store (App Store) | Docs (public website) |
|---|---|---|
| Job | Persuade in two seconds | Show something the words cannot (necessity test) |
| Unit | A composed 2880×1800 frame: headline, crop, backdrop | A tight crop, light+dark pair, @2x, inline in a page |
| Fidelity | The real app, real macOS chrome | Web engine for report content (D2: document body does not fork); native for chrome |
| Data | One flattering, clean study per locale | Many states: empty, running, failed, misconfigured |
| Count | ~9 frames per locale, **at most 10 per set, one set per locale** | Tens to hundreds of crops |
| Theme | **Chosen per frame and persisted** (owner, 12 Dec: about 7 light and 3 dark in a set of 10). Both themes of every frame are always captured, since the unused one is reused on the website and docs, so the choice costs nothing | Every shot light and dark, as a pair |
| Review | Human, by contact sheet and diff | By exception: deltas and gate failures |
| Landing | Frames compositor → `asc-listing.py shots` | A shot bundle and manifest the website repo consumes |

Both draw on one catalogue, `shots.yaml`. A store frame may layer several raw shots; a docs page takes one.

## Axes

1. **Surface:** web SPA (Playwright) vs native chrome and sheets (the app).
2. **Theme:** light, dark.
3. **Language:** the UI locale **and** the language of the study's generated text (§ Credible test data).
4. **Configuration:** provider and key state (never a key visible), local model (Ollama phase), agent access, project state (empty, running, failed, complete), subscription state, import sources. Seeds that exist: `BRISTLENOSE_DEBUG_DIAGNOSTIC_FIXTURE`, `_OLLAMA_PHASE`, `_SUBSCRIPTION`, `_ALPHA_DAYS`, and `FixtureCloudSource(.storeScreenshot)`. (The Azure scenarios are an experiment, not a seed.)
5. **Window size:** 1440×900 points for the store; docs crops follow content.

Arithmetic: store 9 frames × 21 app locales = 189 captures, uploaded across the store's ~25 locale folders; docs 60 shots × 2 themes = 120 in English, more only if the website is localised. Neither is a hand job.

## Credible test data

Four parts: a plausible subject, realistic dialogue, **real pipeline output** (not hand-edited), and no participant data.

- **Frozen studies, not live runs.** A shot never spends an LLM call. Each fixture study is analysed once and archived. It is *not* the study-upgrade corpus, which is built by each tag's own code and never regenerated: a frozen study is a persisted format that later builds will migrate. So every run opens a **pristine copy**, the manifest records the study's **migration head**, and "a changed shot means the app changed" holds only within one head. Re-analysing a study is a separate, dated act.
- **Studies (decided 12 Dec for the English face):** **Opholdsstue is the one English study, for the store and the docs.** The public site's current IKEA-based pictures get replaced by it, which also removes a third party's brand from the docs. One study means one freeze, one set of fixes and one deny-list. The study itself stays outside git (private path from env); only the images it produces are published. Before any Opholdsstue image goes on the public site: the photo-licence table is filled (owner confirmed 12 Dec; not re-checked here), and the deny-list covers the names of the real study it was sanitised from. Later, *one study per shipped language*, dialogue written in that language.
- **Video.** `test-data-generation.md` produces VTT only. The synced-video and import frames need synthetic video and thumbnails: its own step (1.1b), with a size budget decided before ~21 studies exist.
- **Generated text under the target locale.** `output_language.py` steers sections and themes, but signal names, AutoCode rationales, codebook definitions and chat are unsteered (its docstring lists them), and lead-in steering for quote extraction is uncommitted work. Freezing a localised study must generate all of these under the target locale, **step 4.1 is blocked until that steering lands**, and a check flags English generated text in a non-English study.
- **Safety gate.** A deny-list (real names, the maintainer, clients, emails, paths, keys) swept over the study text **and the text the scene can show: the DOM for web shots, the accessibility tree the scene dumps for native ones.** No OCR (unreliable across 21 scripts, and Vision fails in the guest). `CloudImportStoreScreenshotTests` is the model.

## Architecture

```
study fixtures ─┐
scene           ─┼─►  driver (Playwright | Tart guest)  ─►  raw shots + manifest ─┬─► compositor → store PNGs → asc-listing shots
shots.yaml      ─┘                                                                └─► bundle → website repo
```

- **`shots.yaml`** (public; private paths from env). Start with `id`, `engine` (web|native), `scene`, `crop`, `theme`, `consumers`; the manifest adds `locale`, app version, git sha, scene hash, study id and migration head. Grow it only when a real shot needs a field. Docs pages cite shot ids, never file names; a missing id fails the website build. A shot with no consumer fails the shot command.
- **Scene** = the launch hook (`BRISTLENOSE_DEBUG_SCREENSHOT_SCENE=<scene.json>`, `#if DEBUG`; its row goes into `design-feature-flags.md` §4 in step 2.1): `study`, `locale`, `appearance`, `window`, `lens`/`place`, `seeds`, `steps`, and a `scene-ready.json` handshake. A scene pins **clock, time zone and window scale** (the guest is en_GB/London with relative dates masked, not fixed), shows no debug, alpha or expiry chrome, and grants the sandboxed app its study folder without an Open panel (the walk drives the panel; a scene needs another way, settled in 2.0). `scene-ready` fires on real completion signals, not the 500 ms delay `ContentView` uses for debug fixtures, and reports the **resolved locale**, which the driver asserts.
- **Which build.** Store frames come from a **Debug build of the release commit, run in the guest** with the scene hook. The store build itself cannot run there (StoreKit is off outside the Store channel and the `.dmg` has an alpha expiry), so subscription scenes use the frozen `SubscriptionStore` state, not StoreKit. A release-safe scene mechanism or a Release-vs-Debug pixel comparison was considered and dropped: no Release store build can run in a guest to compare against, and a signed entitlement plus binary gate costs more than the risk it removes. What is checked instead is the on-screen chrome (above).
- **Web engine.** Playwright WebKit **on the Mac**, over a second fixture path in `serve-fixture.cjs` (the existing fixture is the smoke fixture). Linux WebKit has no SF fonts and audit §8 calls it "a tripwire", so no Docker or CI baselines until a docs-drift complaint earns them. Covers document-body shots; native shots cover chrome and anything where the app's embedded layout differs.
- **Native engine.** The Tart guest as the guest walk uses it. Language: set **both** the app's `language` default and `AppleLanguages` on a wiped container, then relaunch (`I18n.swift` reads `language` first; AppKit menus read `AppleLanguages`; an explicit `AppleLanguages` is not overwritten). Scene `steps` use accessibility **identifiers**, not English names (`walk.sh` is English-only), proven on German in step 4.2. The picture is `screencapture -l<id>`; `-o` removes the shadow but **not** the alpha, so raw captures stay transparent and the compositor places them on an opaque backdrop.
- **Compositor** (`frame-layouts.export.cjs` today, saved picks and layouts only). Becomes: read versioned layouts and captions and each frame's **persisted theme choice** (a field of the layout file, so a rebuild reproduces the same light/dark split), resolve each frame's raw shot by `id + theme + locale`, **fail on a missing shot**, write the final PNG, and pass it through `check-store-listing.py`'s size and alpha check.
- **Locale map.** One map, store locale → app locale → study, in one Python place keyed like `asc-listing`'s frame folders (the store has ~25 locales, the app 21 plus `zh-Hant-HK`). Capture once per app locale; fan out at upload. Not a new Seam: it lives in one file.
- **Gates** are hard exits of the shot command that calls them, so none is soft and none needs a `soft-gates.json` row: pixel size, alpha, the deny-list, per-locale clipping and overflow, the on-screen wording rule, the English-in-a-non-English-study check, the contact sheet and diff against the last accepted run (built on the guest walk's `report.py` and masks, not new code). **The wording rule differs by consumer:** a store frame may not describe the app as beta, demo or prerelease; "Start Free Trial" is legitimate in a subscription scene.
- **Storage (open).** Docs shots regenerate and are not committed. Native frames and the per-locale raw library are binary and large: release artefacts outside git, manifest in git.

## Cadence (owner, 11 Dec 2026)

A Mac App Store release **about every other month.** Each one:

- **The store set is rebuilt, not retouched:** every frame, every language, each in the theme the owner chose for it (about 7 light, 3 dark), no hand capture. Both themes are captured for every frame either way. The human reads a contact sheet per locale and the diff against the last accepted set, and signs off by exception.
- **The docs stay illustrated and current in both themes:** a page names shot ids and the bundle is regenerated, so a page cannot silently keep a stale shot's file.

The rebuild is a **pre-submission step of the Mac store flow**, run before uploading the store build, **outside `release.sh` and with no tie to the tag**: the guest walk is deliberately "never inside" the release cycle, and the tag is the PyPI, Homebrew and Snap act, which marketing images must not block. A 21-locale native run is hours of relaunches, not the walk's 4 minutes: it runs the night before, unattended, after a **preflight** (Iona mounted, guest free, Screen Recording grant current; it lapses every 30 days). The store submission waits for the owner's yes on the contact sheet.

### Docs language: English now, every language later (owner, 11 Dec 2026)

Docs are English-only today and meant to be translated one day. Cost of staying ready is two habits, nothing more: **pages cite shot ids, never file names**, and **the manifest carries `locale`**. The machinery to resolve a locale with English fallback, a language-visible flag and per-locale alt text is deferred to Phase 4 or to the day the website localises a page, because none of it has a consumer yet. Preferring words and inline glyphs to screenshots (the D1 ladder) stays the cheapest way to be multilingual.

## Phasing

Each phase ships something useful on its own.

**Order, set by the owner on 12 Dec 2026.** The store set is the small part of the work, and it can be rerun the way it was made on 29 Nov for the next store release, so it does **not** gate anything and needs no new pipeline first. The big jobs are the **homepage rows and carousels** (twelve rows, about twenty images, all hand-made on the old IKEA data, none with alt text) and then **every docs page** (about forty pages, 88 numbered steps, one page illustrated today). The pipeline is built for those, and the store set is moved onto it afterwards, so that the later bimonthly rebuild comes free. The catalogue of what each homepage row and docs page needs is `docs/design-screenshots-catalogue.md`. Read the phases below in this order: **0, then 1 (web shots, now aimed at the homepage and docs), then 2 (native), 3 (states), then the store rebuild, then 4 and 5.**

0. **Rules.** Mark the deprecations in `design-docs-system.md`; the deny-list and shot checker; decide storage.
1. **Web docs shots, English, light and dark.** A frozen public English study, a Playwright driver, a shot bundle and manifest the website repo consumes. Needs no app hook.
2. **The scene hook and native English.** A spike first (does a Debug build run in the guest?), then the hook, the nine 29 Nov store frames rebuilt from scenes and compared with the hand-made set, the compositor, the contact sheet, native docs shots.
3. **Configurations.** Scene `seeds` and `steps` for the state matrix, with a docs shot per state that earns one.
4. **Language.** German end to end (long labels test the gates hardest), then the store locales, with a replace mode in the uploader first. Blocked on generated-text steering.
5. **Unattended.** The nightly-before-submission run with its preflight.

## Open questions for the owner

1. ~~Dark on the store.~~ **Answered 12 Dec:** the owner picks which frames are light and which dark (about 7 and 3), and the choice is persisted. Every frame is captured in both themes regardless, because the other one is used elsewhere.
2. **Debug build for store frames** (the recommendation above, with the on-screen chrome gate), or do you want to pursue a release-safe mechanism despite the cost?
3. ~~A public, committable English study.~~ **Answered 12 Dec:** no separate study; Opholdsstue serves the store and the docs, replacing the IKEA data on the public site. Remaining condition: the photo licences and deny-list check above.
4. **Storage** for the binary raw library: release artefacts, a private bucket, or the private repo?
5. **Localised study text** for ~20 languages the owner cannot proofread: accept model-written dialogue plus the mechanical checks, or add a native-reader pass for some locales?

## Steps, each with something you can use the day it lands

Sizes are rough and **provisional until one complete English-and-German frame exists** (step 4.2); several depend on step 2.0.

| # | Step | Useful output | Size |
|---|---|---|---|
| 0.1 | Mark the deprecations in `design-docs-system.md` D4–D5 and point here | Nobody follows the old plan | an hour |
| 0.2 | The deny-list and `check-shot.py` (pixel size, alpha, deny-list over study text and DOM/accessibility text) | A gate that also checks the nine store frames today | half a day |
| 1.1 | Freeze Opholdsstue: analyse once, archive outside git, record migration head; confirm photo licences and the deny-list | One credible study for every shot, replacing the IKEA data on the public site; a better demo for the CLI and e2e too | 1 day |
| 1.1b | Synthetic video and thumbnails for the study | The synced-video and import frames become possible | 1–2 days |
| 1.2 | A second Playwright fixture path for the frozen study; shot driver, light and dark, five catalogue entries, run in Playwright WebKit on the Mac | Five docs-quality web shots from one command | 3 days |
| 1.3 | Emit a shot bundle and manifest; the website repo consumes it and fails on a missing id | The parked session-timeline page can publish with real pictures | 1–2 days |
| 1.4 | Cover the report-content pages (quotes, tags, signals, codebook, export) | Most docs illustrated in both themes | 3–4 days |
| 2.0 | **Spike:** launch a Debug build in `walk27-base` with env passed in; settle how the sandboxed app gets its study folder | The native engine proven or killed before any scene work | half a day |
| 2.1 | The scene hook, with unit tests, pinned clock/zone/scale, hidden debug chrome, a real-readiness `scene-ready`, and its row in `design-feature-flags.md` §4 | A named scene opens repeatably; hand capture is repeatable even before automation | 2–3 days |
| 2.2 | Scene files for the nine 29 Nov frames, run in the guest | Raw captures matching the hand-made set; the host kit retired | 3 days |
| 2.3 | The compositor step (versioned layouts and captions, fail on a missing shot, size and alpha check) | A reproducible final frame, not just a raw capture | 1–2 days |
| 2.4 | Contact sheet and diff against the last accepted run, on the guest walk's `report.py` and masks | A one-page review of any rebuild | 1–2 days |
| 2.5 | Native docs shots (Settings, sheets, menus) | The chrome pages illustrated | 2 days |
| 3.1 | Scene `seeds` and `steps` for configuration states | Shots of provider, local model, agent access, empty/running/failed | 3–4 days |
| 3.2 | Docs pages for those states get their shots | Troubleshooting and setup pages illustrated | 2 days |
| 4.0 | **Replace mode for `asc-listing.py shots`:** on an editable version, delete and re-upload a locale's set, `en-GB` included, resumable, with a read-back | A rebuilt set can actually replace the live one | 1 day |
| 4.1 | One non-English study (German), analysed in that locale, web engine. **Blocked on generated-text steering** | German docs-style shots; overflow and clipping gates proven on long labels | 3 days |
| 4.2 | German through the native engine, with identifier-based steps and the locale map | A full German store set, built unattended | 2 days |
| 4.3 | Remaining locales, one study each | Every store locale has its own set; `shots` uploads them | 1–2 weeks plus the owner's call on proofreading |
| 5.1 | The pre-submission run with its preflight (Iona, guest, grant) | A bimonthly store submission needs no hand capture | 2 days |

**Useful stopping points:** after 1.4 the docs are illustrated in English, light and dark. After 2.4 the English store set is reproducible. After 4.3 every store language is covered. After 5.1 it needs nobody.

## Left out on purpose

OCR over frames; a Release-vs-Debug comparison and a release-safe scene mechanism; Docker and CI image baselines; freshness inference and warnings in the docs build; carousels; the Edo palette axis; a nightly drift run beside the guest walk; the language-visible flag, locale resolution with fallback and per-locale alt files; a new Seam for the locale map. Each can be added when a consumer or a failure asks for it.

## Hook status, 12 Dec 2026 (overnight run)

Built: parser, tests (6 pass), wiring for index, window size, appearance, Welcome skip, debug flag, project and lens landing (`ScreenshotScene.swift`, `BristlenoseApp.swift`, `WebView.swift`, `ContentView.swift`). Debug build compiles.

**Not verified.** Launched headless with a real scene (one-project `projects.json` pointing at the disposable Opholdsstue copy), the app stayed up but no sidecar started for the study and `screencapture` had no display, so landing was not observed. Next run needs a screen (or a Tart guest) and a look.

**Hazard (fixed in the next commit, in-memory argument-domain override, nothing persisted):** a Debug build shares the bundle id `app.bristlenose` and so the real preferences domain. `applyAppearance()` writes the persisted `appearance` key, which would change the owner's own setting. Run scenes only in a guest, or switch to applying `NSApp.appearance` directly without persisting. The overnight launch did not change the owner's setting (plist untouched at 00:12).

`scene-ready.json` is not written: it needs a real "report is up" signal from the web view.

**`scene-ready.json` (added, 12 Dec, same night).** Written beside the scene file when the SPA mounts (`DocumentState.spa`), with project, lens, appearance, locale and window frame; scripts still add their own settle. Compiles and the scene tests pass. A launch with the scene and `projects.json` in the scratch folder produced no ready file and no sidecar. Correction, same night: the test build is unsigned (`CODE_SIGNING_ALLOWED=NO`), so it carries no sandbox entitlement and the sandbox is not the cause. Listing the process's windows (`CGWindowListCopyWindowInfo`, works without screen-recording permission) showed one on-screen window of **1162x758**, not the scene's 1440x900, and still no ready file and no sidecar. So the scene is not taking effect on the window: either the window is not the main one, or a restored or default frame beats `.defaultSize`, or `ScreenshotScene.active` is not read early enough. Next: print which window it is and log from the hook; this needs a build run from Xcode with its console.

**What the log shows (12 Dec, 01:17, NSLog lines added to the hook, Debug only).** `screenshot scene: active Opholdsstue/quotes` and then `onAppear seed.project=nil known=["Opholdsstue"]`: so the scene is read, its isolated index loads (the app lists only the scene's project), and the window opens with no seed, which is the case the landing code handles. Not yet shown: that the seed takes, that a sidecar starts (an unsigned build run from derived data may have no bundled sidecar to start), and why the window is 1162x758. `scene-ready.json` needs the SPA, so it waits on the sidecar. First thing to check from Xcode: whether `applySeedSelection` selects the study after the seed is assigned in the same `onAppear`.

**Landing, confirmed (12 Dec, 01:25).** A window opened with no value does not keep a seed written in `onAppear`, so the scene now also sets `selection` directly; the log shows `selected Opholdsstue`. Still unseen: a sidecar starting under the unsigned scratch build (the app logs almost nothing about it, and no child process appeared in 60 s), so no `scene-ready.json` and no window-size change (1162x758). Those are the next two checks, from Xcode.

**Launch recipe tried, 12 Dec 01:30, still no sidecar.** `BRISTLENOSE_DEV_SIDECAR_PATH=<repo>/.venv/bin/bristlenose` is needed for an unsigned scratch build (the unified log shows `spawning dev sidecar from env var`, so the mode resolves); `-aiConsentVersion 99` as a launch argument passes the consent gate in memory, without writing the preference. Even so, no child process and no `scene-ready.json` appeared in 90 s, and the one window is still 1162x758. The `os.Logger` lines below warning level are not in `log show` for this build. The next person with a screen should run it from Xcode and read the console; the log lines the hook now prints (`screenshot scene: …`) mark where it gets to.

**Hook works up to the capture (12 Dec, 01:45).** Cause of the missing sidecar: a window that is not key starts none (lazy start in `applySelectionChange`), and a binary launched from a script is not frontmost. The scene now activates and sizes the window (`2258702de`). With `BRISTLENOSE_DEV_SIDECAR_PATH=<repo>/.venv/bin/bristlenose`, `-aiConsentVersion 99` and the scene env var, the app reached `scene-ready.json` (`{"appearance":"dark","frame":[144,137,1440,900],"lens":"quotes","project":"Opholdsstue","state":"spa-mounted"}`) with a sidecar child running, and the window at 1440x900. `screencapture -l<id>` still says "could not create image from window": the capture permission or an unlocked display is what is missing, not the hook. That is the next, and a human-side, step.

**First native frame (12 Dec, 01:55).** The app renders its own window to `scene-shot.png` (`writeShot`, 8 s after the sizing step, `cacheDisplay` of the window's frame view): no screen-recording permission, no display needed. Dark Quotes at 1440x900 @2x came out right, with the real toolbar, sidebar lenses and tags. Defects seen: (1) the one project row paints as a black rectangle (a vibrancy or layer view `cacheDisplay` cannot draw, or the row's own selection state; check against a real screenshot); (2) the ladybug at the sidebar's bottom-left is NOT Debug chrome: it is the Send Feedback button (`SidebarFooter.swift`), present in every build, so it belongs in the frame (corrected); (3) the scene's one project in the list reads as the sidebar's Projects entry, correct but unnamed in the image because of (1). Output kept in `docs/private/screenshots-spike/native/`.

**Black project row: one fix tried, ruled out.** `CGWindowListCreateImage` (the window server's own image, which would paint the row) does not compile on the macOS 15 SDK ("use ScreenCaptureKit"), and ScreenCaptureKit needs the screen-recording permission this route avoids. Left as is; options are drawing the row's backing view directly, or accepting that the sidebar row is composited in a Tart-guest capture instead.

**Layer-tree render tried and dropped.** Rendering `view.layer` straight (`CALayer.render(in:)`) is worse than `cacheDisplay`: the sidebar is missing (it is a vibrancy/AppKit-hosted layer), the web view scrolls out of position and the toolbar overlaps content. The black project row stays; `cacheDisplay` remains the route, and a Tart-guest `screencapture` is the way to get that row right.

### Guest capture scoped, not started (12 Dec 2026, overnight)

Iona was mounted and `tart list` showed `walk27-base`, `sequoia` and `tahoe`. `desktop/scripts/guest-walk/guest-walk.sh` clones a base per night and expects a staged, signed app, a read-only share and grants a person gave once; it is not wired to `BRISTLENOSE_DEBUG_SCREENSHOT_SCENE`. The scratch Debug build points `BRISTLENOSE_DEV_SIDECAR_PATH` at the host venv, which a guest cannot reach, so a guest run needs a bundled-sidecar Debug build plus the 1.2 GB study on the share. That is a day's work with the owner awake, not a night job. It would also give the help-menu shots, which live in the Mac menu bar and are out of reach of the window-only `cacheDisplay` capture.

**12 Dec, later: owner's direction and the state of the capture work.**
- **Step 1 is this Mac** (owner, 12 Dec): grant Screen Recording, a dedicated Space, a set display scaling, a tidy desktop. The Tart guest is phase 2: it can carry the right menu bar extras and the desktop colours that tint the chrome. `docs/private/screenshots-spike/host-preflight.sh` reads the host and lists what is missing; it changes nothing. On 12 Dec it reported: capture failing (no grant or locked screen), a 3456x2234 built-in display (frames assume a 1440x900-point mode), 17 desktop items, Bristlenose already running.
- **Priorities** (owner): 1, the next store submission in several languages, automated as last time; 2, the English about page, carousels included; 3, English end to end docs illustrations. Docs crops are by element (selector plus padding); native chrome shots only where the native part is the subject. A Linux/Windows about page is phase 2 (browser frame once or twice near the top, then content only).
- **Scene hook** gained `open` (a097ff5b1): `settings:<pane>` or `import:<platform>:<scenario>`, validated at load, opened once the SPA mounts. Unit tests pass. A real launch with `settings:llm` wrote `scene-ready.json` and showed a 500x500 window beside the main one, but the Settings pane was not confirmed by eye (no screen permission); check on the first run at the desk.
- **Manifest draft:** `docs/private/screenshots-spike/shots.store.yaml`, the nine 29 Nov frames: four web-only (1, 3, 4, 6), three native (2, 7, 8), two manual (5, 9). Frame 2's player state is not yet in the hook.
- **12 Dec, night: both in-app scenes verified by eye** through the app's own rendering (no screen permission): `open: settings:llm` (the pane shows the owner's real keychain state, ChatGPT online; frame 7 needs a fixed example state, the status-overlay seed in the catalogue) and `open: import:teams:storeScreenshot` (the fixture renders, 11 meetings, nothing ticked and the window wider than the submitted frame; frame 8 needs the eight interviews ticked and the store window size). Relaunch needs `-ApplePersistenceIgnoreState YES`. Still unwired: frame 2's player, and row ticking.
- **Frame 7 status seed built (12 Dec, night):** a scene's `llmStatuses` (`{"anthropic":"online",...}`, `online` or `notSetUp`, validated) fixes the Settings board's statuses at read time in `LLMSettingsView.statusFor`, Debug only, never written. Verified by eye: Claude, ChatGPT, Gemini online; Azure and Ollama not set up. Still real underneath: the selected provider and its masked key (ChatGPT), the model name, "Last verified N minutes ago", and the window draws inactive (grey traffic lights) until it is made key. Frame 8: the interviews now come up ticked ("Import 8 Recordings").
- **Frame 2 (the player), corrected the same night:** the Opholdsstue copy DOES have video (three looped clips, `p1`..`p3 opholdsstue session.mp4`, from `make-loops.sh`), so my first note that it had none was wrong. The popout opens from a timecode click in the page (`window.open`), so the scene step `open: "player"` clicks the first playable timecode. No word timings (VTT origin), so no word-level highlight. Frame 8's store window size is unrecorded: the submitted PNGs are crops, so the size comes from the frames lab layout, not from the app.
- **Frame 2 scene works, the picture needs the grant (12 Dec, night):** `open: "player"` clicks the first playable timecode; the popout opened ("p1 — Bristlenose") at 7:32 of 18:12, playing. The app's own `cacheDisplay` render draws the video area black (the video layer is composited outside the view tree), so this frame needs real screen capture, the same grant as the sidebar row. The scene must also pause on a chosen frame (it is playing when shot); not built.
- **Linux/Windows about page is a decision gate, not a composition task (owner, 12 Dec):** a Mac WebKit shot in an Edge or Chrome border would show Mac fonts, scrollbars and rendering under a foreign title bar. Real captures (Edge on Windows, Chrome on Ubuntu, report served to each) are worth doing well or not at all. Decide after the English about page: render one page on a real Windows or Ubuntu browser beside the Mac one; if a researcher would see the difference, capture for real, else one set of Mac shots serves every platform. Nothing is built before that decision.
- **Linux/Windows, refined (owner, 12 Dec):** low priority. Not a revenue source, and CLI users skip the about page and try the tool, so they are better served by good docs illustrated with the app in general (phase 3, Mac shots). No dedicated Windows or Linux about page now. Platform-native honesty still means true Windows and Linux screenshots one day, captured for real (see the gate above), after the store, the English about page and the English docs.
- **First real native captures (12 Dec, midday), light and dark:** frames 8 (Teams import, eight ticked), 7 (Settings, fixed statuses) and 2 (popout player, video rendered) shot by window id with `screencapture -l` (`docs/private/screenshots-spike/capture-scene.sh`, `win.swift`, output in `native/store/`). Real capture fixed the black sidebar row and the black video area that the app's own render had. Not yet: the window size for the final store crops, pausing the player on a chosen frame (it plays; shot at 7:40), the main-window shots are inactive (grey traffic lights), frames 1, 3, 4, 6 from the web set, and frames 5 and 9 (staged). The player's looped clip carries a Danish desktop with names ("Balivanich", "Kvitteringer") and a Chrome tab: check it against the deny-list before any public use.

### 16 Dec 2026: key window, fixed window size, display target

- The scene now makes the window it opened key before the shot (`writeOpenedWindows`), writes `key` into `scene-windows.json`, and `capture-scene.sh` shoots only that window. A window draws active (coloured traffic lights) only while its app has focus: a run is inactive, and may miss the window entirely, if the owner changes Space or app during it. **Run capture with hands off, on the capture Space.** Last attempt (16 Dec) gave grey traffic lights; not re-run.
- New scene field `openSize` ({width,height}, points) sizes the window `open` creates, so frame 8's import sheet is the same every run. The owner narrowed it by hand to 949x560; both import scenes carry that.
- Display target for this 16-inch MacBook Pro is the 1496x967 scaled mode (the notch splits the app menus at lower scaling). The preflight says so.
- Owner rulings: the player may stay playing for now; the photo and clip licences are all covered, so no deny-list check is owed for the Danish desktop in the clip.
- Open: re-shoot frames 8, 7, 2 light and dark with the app active; web frames 1, 3, 4, 6; pause the player; non-English runs (paid, needs approval).

### 22 Dec 2026: the about page is a standing consumer

The English about (home) page already exists and must stay current with every feature we improve. So the pipeline is a per-release step, not a one-off: each release re-shoots the shots whose features changed (the catalogue, `docs/design-screenshots-catalogue.md`, maps each homepage row to its shot), diffs them against the last release's, and refreshes the page. Framing stays in the website's `framing.json`; Mac chrome only for now. Owner: the orchestrator session ("App store screenshots for BN"). Open: a stale-shot detector (which commit touches which shot) so the refresh is driven by the diff, not by memory.

**Refinement, same day (owner):** the rule is by pixels, not by feature. Anything that changes in the app and happens to be visible in an about-page shot, carousel images included, must be refreshed, whether or not anyone meant it. So every release re-shoots the whole set (home rows, every carousel image, store frames; light and dark), diffs each against the last published set, and a contact sheet shows what moved; an unexpected change is looked at before publishing, and a changed shot refreshes every place it appears. No visible change, nothing published. This replaces the "which commit touches which shot" detector idea above: no mapping to maintain, nothing to forget.

**Light and dark pairs (owner, 22 Dec):** every web and docs shot ships as a matched pair, `<id>-light` and `<id>-dark`, so the page shows the visitor's theme without anyone choosing. The shot-set manifest treats a pair as one entry (a missing half fails the check). The website serves them with `<picture>` and `prefers-color-scheme`, plus a hook so the site's own theme toggle, if it has one, wins over the system setting; that lives in the website repo next to `framing.json`. Store frames are the exception: one theme each, picked per frame, because the store cannot adapt.

**Priority change (owner, 22 Dec): the about page is agenda 1.** Users come to the site to learn about the app, so the English about page, carousels included, is the first deliverable and the store set second; docs crops third. The pipeline is unchanged. The shots overlap heavily (the same captures feed the home rows and the store frames), so the order changes what is finished first, not what is built. Homepage rows and their slides: `design-screenshots-catalogue.md` §1 (H1 to H12).

**Agenda 2: the store submission, every release (owner, 22 Dec).** Each time a release is cut to the store, the whole screenshot set is rebuilt and sent to Apple: every frame, with its headline and subheadline, in every language the listing carries (21 app locales, uploaded across the store's locale folders). Nothing is carried over by hand from the last release. So the unit of work is a release run: capture (per locale: UI language and study language), compose (frame, theme per frame, the locale's headline and subheadline), diff against the last submitted set, contact-sheet review by the owner, then `asc-listing.py shots --replace`. The upload stays a deliberate act: dry run by default, `--apply --version X.Y.Z` only on the owner's explicit go for that release, never submit for review. Open: where the headlines and subheadlines live as per-locale data (the 29 Nov frames lab held them), who translates them (same method as the listing text, `asc-listing.py status` shows stale ones), and the cost of one analysis run per non-English study, which needs the owner's approval each time.

### 22 Dec 2026: the player scene pauses on a chosen frame

- `open: "player"` now parks the popout: after the timecode click the hook waits for the popout's `<video id="bristlenose-video">` (the element `player.html` owns) to have a frame, calls `pause()`, optionally seeks, waits for `seeked` and two animation frames, then waits 0.7 s for the compositor. All of it runs in the popout page through `callAsyncJavaScript`, so no UI is touched and there is no flicker from a visible seek.
- New scene field `playerTimecode` (seconds, a number): the second to park on; absent pauses wherever the click started it. `validate()` rejects it unless `open` is `player`, and rejects negative or non-finite values.
- `scene-ready.json` and the 8 s shot plus `scene-windows.json` now wait for that (`ScreenshotScene.settled`, polled up to 40 s, then written anyway so a stuck player is a wrong frame, not a hang). Scenes without a player are unchanged. The outcome is logged: `screenshot scene: player paused` / `not-loaded` / `did not open`.
- Verified: build-for-testing, `ScreenshotSceneTests` 17 passed. **Not verified:** the pause and seek themselves. A headless `cacheDisplay` render draws video black, so only a real `screencapture -l` run proves the still; the first real capture should check the log line says `paused` and that the frame is at the chosen time.

**Agenda 3: every docs page that describes UI gets at least one image (owner, 22 Dec).** Browsing the docs should give a real feeling of using the app, and a reader mid-task should recognise "I am in the right place" and have a picture of what they are about to do before they start: set expectations, let the picture carry what words cannot. This overrides the catalogue's earlier rule that many pages deserve no shot (`design-screenshots-catalogue.md` "What the three groups agree on", point 1): a page that talks about a piece of UI shows it, once at least, as a light/dark pair, cropped by element (selector plus padding) to the functionality described, native chrome only where the native part is the subject. Pages with no UI (pure concepts, provider billing on a provider's own site) still need none, and say so in the catalogue. English first. Order of agendas: 1 the about page, 2 the store set per release, 3 the docs.

### 22 Dec 2026: web store frames 1, 3, 4, 6 (light and dark)

- Eight PNGs, 2880x1800, in the private kit (`screenshots-spike/store/web/`), manifest statuses set to `done`. Shot by Playwright WebKit, 1440x900 at 2x, against a fresh disposable copy of the Opholdsstue study (rsync without video, then `tidy-copy-fixes.py`; the copy made on 12 Dec was gone from the scratchpad), served on a private port and stopped afterwards. The owner's study was only read. The moderator reads "Signe Holm" in every image; none shows the real name.
- **Reshot rather than reused:** the 12 Dec web set predates two changes. Its header was the old pleco logo with "Bristlenose Opholdsstue", this build shows the blue logo and the project name; and its Codebook panel still said "in Dovetail", a competitor name the codebook text no longer carries. One build for all four frames keeps the header the same across the set. The 12 Dec shots are untouched in `web/`.
- **Frame 4:** the Signals tab alone opens with the Heatmap drawer shut (the matrix is the point of the frame). The `m` key opens it; the shot shows the Sentiment matrix by section, Shopping Bag and Delivery & Collection standing out. Light and dark.
- **Frame 3:** the tag picker (click the quote's `+`, type `fr`, so the Sentiment and Pain points groups show) beside a crop of the Codebook panel with all four visible groups, on a flat backdrop. Content only: headline and final backdrop belong to the compositor. Frame 1 is the plain Quotes viewport, content only.
- **Frame 6 is composition only, as briefed:** the Project shot sits in a drawn Edge (Windows) frame and a drawn Chrome (Ubuntu) frame. The 12 Dec ruling still stands that a Mac WebKit page under a foreign title bar shows Mac fonts and rendering, so these are placeholders for the store set until real Windows and Ubuntu captures exist. The address bar shows a made-up path.
- Needs the owner's eye: light/dark choice per frame; frame 3's crop widths; whether frame 1 wants a tighter close-up (the spike note asked for text of at least 9 pt on a 14-inch screen) than the full viewport.
- Playwright WebKit was not installed on this Mac; installing it put `webkit-2287` and `ffmpeg-1011` in `~/Library/Caches/ms-playwright`.


### 22 Dec 2026: the post-capture tooling (compose, replace, diff, deny-list)

- **Compositor** (in the private kit, `screenshots-spike/kit/`: `compose.py` driving `render.cjs`): takes a frame id, its raw capture (`native/store/` or `store/web/`, named `<id>.<theme>.png` or `<id>-<theme>.png`) and writes the 2880x1800, no-alpha store PNG in the 29 Nov frames-lab look (beige desktop, 140 px headline over 88 px subhead, window with its own macOS shadow, same layouts and group moves, ported from the lab). Captions come from the manifest (`headline`, new `subhead`) or `--locale L` from the listing's `captions.txt`. Rendered by Playwright WebKit, since Chromium is not installed here. Tried on frames 7, 8 and 2 with the old inactive-window native shots, and on the web frames 1 and 4.
- **Theme is one persisted setting per frame:** the `theme:` line in `shots.store.yaml`; `compose.py theme 7 dark` rewrites it. It picks the capture variant, the desktop (light on beige, dark on green) and the caption colours. Nothing is decided: all frames are still `light` until the owner picks (plan: about 7 light, 3 dark).
- **Crops are fractions** in the kit's `frames.json`, copied from the 29 Nov state. They fit the old candidates; frames 1, 2, 3 and 9 need re-tuning once real captures exist, and frame 7's 29 Nov group move was dropped because it overlaps the caption on a fresh capture.
- **`asc-listing.py shots --replace`:** swaps a locale's screenshot set that already holds other frames (was: refused). Dry run by default, executes only with `--apply --version X.Y.Z`, writes the deleted names and checksums to the receipt before deleting, and a second run finds the same frames and does nothing. It is the only `DELETE` in the script (`tests/test_asc_listing.py` pins that). en-GB, the submitted set, is touched only with `--only en-GB`. Nothing was uploaded.
- **`diffsheet.py`:** pixel diff of new frames against the submitted set plus `out/contact-sheet.html` (old, new, diff, and a 28% strip for the thumbnail reading).
- **Deny-list:** `denylist.py` refuses the owner's real name in captions, manifest, file names and PNG metadata, and with OCR (Apple Vision) in the pixels; `compose.py` runs it before and after rendering. The study's fictional names are not listed.

**Owner rulings, 22 Dec (grilling, round 1):** the first full run of the pipeline is the next store submission, with the about page refresh and docs following from the same captures. Capture runs on this Mac for now (owner hands-off on the capture Space); the Tart guest is later. The store set covers all 21 languages. Localised screenshots use a translated Opholdsstue (same story and names, dialogue translated, analysed once per language and frozen), not an English study under translated chrome. Cost is an estimate until the first wave is measured (a rough $30 to $60 for 20 languages); no paid run starts without the owner's go.

**Localised capture constraints (owner, 22 Dec):** menus take their language at launch, so every language run quits and relaunches Bristlenose with the language set at launch rather than switching a running app. Frame 5 (Claude talking to Bristlenose over MCP) shows a second app with its own language: Claude is quit and restarted in each language for that frame, which is staged by hand today; which of our languages Claude Desktop supports decides what that frame shows in the others.

**Deadline and cadence (owner, 22 Dec):** the next store submission is Sunday 3 Jan 2027, then a monthly cadence. The current submission is in review after a technical rejection and main is two releases ahead, so the 3 Jan screenshots come from the release candidate that is submitted. Rehearse on main until about 28 Dec (go/no-go on the languages), freeze the UI at the release candidate about 30 Dec, capture and compose 31 Dec to 2 Jan, review the contact sheet, replace the sets on the owner's explicit go. Plan: private kit `PLANS.md`.

**Owner ruling, 22 Dec (replaces the earlier "translate the study per language"):** names stay Danish and the Opholdsstue study is not translated. Every language's shots show the localised app over the English study. Example studies are added over time, driven by data: one native example the day a paying customer appears in a locale, and meanwhile a small cultural spread (one Romance, one Slavic, one Japanese or Chinese, one Scandinavian), each authored in its language, analysed once and frozen. So the 3 Jan store set needs no paid runs for language work.

**Example studies, second axis (owner, 22 Dec):** besides the cultural spread, fake studies of different kinds of research: usability (Opholdsstue), ethnography, a CLI study and an academic study, each showing its own codebook and kind of material. The two axes can share studies (a Japanese ethnography, a Scandinavian academic study), so the set stays at four to six, not a grid. Authored, analysed once, frozen, one at a time after the store set.

### 22 Dec 2026: about page, the web-reachable shots (Playwright WebKit on `bristlenose serve`)

Ten pairs (light and dark, 2880x1800 = the site's 16:10 slot, so no crop is needed) shot from the disposable Opholdsstue copy: H1 quotes with stars, H2 slide 1 timecode hover, H3 all three slides (tag picker, codebook, AutoCode review), H4 expanded signal card, H6 slide 2 (the exported file from `file://`), H7 slide 1 (Send to Miro sheet), H11 quote edit, and one Export-menu raw that serves H6 slide 1, H8 slide 1 and H12 slide 1 (the ring is a compositor step). The outputs, the manifest `shots.about.yaml`, `alt-text.yaml`, `framing.proposed.json` and the shoot script are in the `about/` folder of the private screenshots kit (gitignored). Nothing in the website repo was touched.

- **Framing arithmetic.** The site scales an image about its focus point (`transform-origin: fx fy`), it does not move that point to the centre. The visible range is `fx(1-1/z)` to `fx(1-1/z)+100/z`, so a centred focus on full-width content clips the left heading; the proposal uses `fx` 0 or 100 for content that hugs an edge and checks every slot in a rendered sheet.
- **Blocked, not shot:** H2 slide 2 (player, scene hook), H5 (native Settings), H7 slides 2 and 3, H8 slide 2 (Finder), H9 (Teams sheet), H10 (no localised study), H12 slide 2 (Numbers).
- **Findings for the owner.** (1) The Miro sheet in the product is the paste / board-file flow; the page's slides "name the board" and "board ready" describe a flow that is only the developer-token mode: the H7 row needs a decision. (2) A starred quote's star is only slightly darker than an unstarred one in light mode (grey 153 against 201), so "three quotes starred" reads weakly at slot size; the hover (blue) is the clearer cue. (3) H11 owes the tag-filter-active and name-correction states, which this shot does not show. (4) The study copy named in the brief no longer existed; the shots came from a copy of a sibling session's disposable study.

**Example studies, third axis (owner, 22 Dec):** what is under test also varies: a mobile app study and a desktop app study (a Windows app, say) besides the website one, so a researcher of apps sees their own world. The three axes (language, kind of research, subject under test) share studies, so the set stays small and each study is chosen for the claim it lets us make. The cost differs: these sessions carry video (portrait recordings of a fictional app, a fictional Windows interface), which is the real work; no real product's screens or brand.

**Owner, 22 Dec: other example studies parked.** Early days; Opholdsstue is the only study for now. The other studies (languages, kinds of research, subject under test) are a backlog to grow with the data.

### 22 Dec 2026: native frames 8, 7, 2 re-shot active, light and dark

Real window capture on the owner's Mac, hands-off, with the key-window change: frame 8 (Teams import, 949x560, eight ticked) and frame 7 (Settings, LLM Provider, Claude, ChatGPT and Gemini online) come out active, with coloured traffic lights and blue controls, both themes. Frame 2 (the popout player) does not: both shots read 07:39 although the scene asked for 07:32, and the video frame differs between the light and dark runs, so the player is not parked deterministically. Sent back to the pause session with the evidence; re-shoot at the owner's next slot. Still real underneath frame 7: the selected provider (ChatGPT), its masked key, the model name and "Last verified N ago". Scenes and the study copy (with the three clips) were rebuilt in the session scratchpad, since the earlier ones had been cleaned: the recipe is in `capture-scene.sh` and this note.

### 22 Dec 2026 (later): why the first real capture was not paused, and the fix

- **Cause, from the capture's `app.log`:** `screenshot scene: player no-video`. The popout window exists on `about:blank` before `player.html` loads, so the park script found no `<video>`, returned at once, and never paused. The clip kept playing (header `p1 @ 07:39`, not the 07:32 asked for), which is also why light and dark showed different frames. The log goes to the app's stdout/`app.log` through `NSLog`, not the unified log, so `log show` never saw it.
- **Fix:** Swift waits until the popout's own `#bristlenose-video` exists and the page has stopped loading; the script then waits until the clip is really playing (`player.html` seeks and calls `play()` on `loadeddata`, which would undo an earlier pause), pauses, seeks, waits for `seeked` and two frames, and reads `currentTime` twice 600 ms apart. A late `play` event re-pauses it.
- **Provable without a screen:** the outcome (`paused` / `moving` / `not-playing` / `no-video` / `script-failed`, plus `paused`, `currentTime`, `readyState`, the header text, `wanted`) is written as `player` in both `scene-ready.json` and `scene-windows.json`, and logged. A capture script should refuse a shot unless `player.outcome == "paused"` and `player.currentTime` is within a second of `playerTimecode`.
- **Checked:** the script run against the real `player.html` and an H.264 clip in headless Playwright WebKit (the same engine as the app): `outcome: paused`, `currentTime: 20` for a request of 20, still 20 a second and a half later; with no timecode it parks at the clip's own start time. Not checked: the popout's actual `about:blank`-then-load sequence inside the app, which only a real run shows.

### 22 Dec 2026 (evening): the player shot hides its controls

- When `playerTimecode` is set, the park script also drops the `controls` attribute and injects CSS hiding `::-webkit-media-controls*` (the volume pill and transport bar are WebKit's, `player.html` has no overlay of its own), and the hook warps the pointer to just below-left of the popout before the ready files are written. `player.controlsHidden` is in the report. A scene with `open: "player"` and no `playerTimecode` is unchanged.
- Checked in headless WebKit against the real `player.html`: `controlsHidden: true`, still paused at the asked time. Not checked: the pointer warp and the drawn result in the app.

### 22 Dec 2026: what sizes we actually use (recorded, for discussion)

Owner: some shots show the app quite wide; sizes must not be left to chance. This is the state today, measured, not a decision.

| Surface | Size in points | Where it is set | Output pixels |
|---|---|---|---|
| Web store frames 1, 3, 4, 6 and the about shots | 1440x900 viewport (Playwright WebKit, 2x) | the shoot scripts | 2880x1800, the store's and the site slot's 16:10 |
| Main window, native (scene `window`) | 1440x900 in the scenes; the app's own default is 1000x700 | `BristlenoseApp.swift` `defaultSize`; scene overrides it | none shot natively yet |
| Frame 8, Teams import sheet | 949x560 (owner narrowed it by hand, 16 Dec; the app default is 900x560) | scene `openSize` | window 1898x1120 plus shadow margin, 2122x1344 file |
| Frame 7, Settings | 660x558 (the pane's own size, no override) | the Settings scene's own sizing | 1544x1340 file with shadow |
| Frame 2, popout player | 720x512 (no override; the app default is 800x600 or 1000x720, the popout sizes itself) | the popout | 1532x1116 file with shadow |
| Capture display | 1496x967 scaled mode on the 16-inch built-in (keeps the menus clear of the notch); this run the 5K external was main, which the window captures ignore | owner, System Settings | n/a |

Gaps this exposes: the native window sizes differ from each other and from the 1440x900 web frames; the 2880x1800 store canvas then scales each differently, so on-screen text size varies from frame to frame. The manifest only says "text at least 9 pt on a 14-inch screen" for frame 1 and nothing for the rest. A deliberate rule is owed: (a) one target on-screen scale, so a 13-pt control reads the same size in every frame, with each window sized so it fills its share of the canvas at that scale, or (b) per-frame sizes chosen by eye and recorded. Not decided.

### 22 Dec 2026 (night): captions off, popout made key last, `isKey` in the report

- The park script disables every text track (and any added later): the viewer's subtitle setting had attached one in the dark run. `player.captionsHidden` reports it.
- The last step of the park is now activating the app and `makeKeyAndOrderFront` on the popout, after the pause, the pointer move and a compositor wait. `player.isKey` (`isKeyWindow && NSApp.isActive`) is read when each ready file is written, not remembered, so a capture can refuse an inactive shot. If a shot is still grey with `isKey: true`, the cause is outside the hook (the capture tool taking focus).
- Checked in headless WebKit: `captionsHidden: true`, paused. Not checked: key state in the app.

### 22 Dec 2026: how big the app's own text is in what we published (measured, no decision)

- Cap height on the 2880x1800 canvas, submitted store set: sidebar nav 21 to 22 in frame 04 (13 to 14 in the recessive background window of frame 05); Quotes-view text 52, 42 to 43 and about 55 in frames 01 to 03, 24 in 04, 20 in 09, 18 to 19 in 06. On the listing (about 0.30x, estimated) the nav is about 6 px.
- About page: a 22 px cap in the 2880 raws reaches the reader at 5.6 to 8.2 CSS px for the new set (z 1.1 to 1.6) and 7.3 to 12.9 for the images served today, at the 669 px slot. No macOS sidebar appears in any about image.
- A floor of about cap 20 px for the two anchors in a frame's hero window is what the submitted set supports; the measured figures and method are in the private text-inventory note.

**Owner, 22 Dec: text floors agreed.** Measured from the 29 Nov submitted set and the site's images (cap height, flat-topped capitals): store, at least cap 20 px on the 2880x1800 canvas for the BN quote text and the macOS sidebar nav in a frame's hero window (about 6 px in the listing, an estimate); about page, quote text at least 8 CSS px at the slot width. Legal text and recessive windows are judged by eye. Register: `docs/screenshot-sizes.json`. The earlier 40 px guess had no source and is dropped. Compositor enforcement is not built yet.

**Owner, 22 Dec: about page first, held back.** The about images are out of date, so the about set (light and dark pairs) is rebuilt now as a held-back version of the page, shot with the AppKit sidebar on. The store set is made at the next submission, from that binary; another rejection is expected. The 28 Dec freeze proposal is withdrawn.

**Owner, 22 Dec: the AppKit sidebar is the only sidebar to show.** The SwiftUI sidebar (`LensRail` above a `List`) is deprecated; shipping it as the default was a mistake that came from the flag being default-off. Every screenshot shows the AppKit sidebar. The shipped builds still default to SwiftUI until the cutover (flag default on, SwiftUI path deleted) is done; that is a code change to scope and prove separately, and it affects the next binary.

**Owner, 22 Dec: Mon 28 Dec stays as the working guess for the next release.** Not a hard freeze and not tied to the store submission date; it is when we might plausibly cut the next binary. Plans work back from it: the sidebar cutover and the about set should be ready by then if possible.

**Owner, 22 Dec: no schedule.** No target dates, no freeze, no work-back plan. Apple's review is out of our hands and it is Christmas. The about set, the store set and the rest get done when they get done, in the order the owner points at; the 28 Dec guess is dropped as a driver.

**Owner, 22 Dec: the sequence.** (1) Bring the about page up to date as a HELD-BACK version, with lots of QA before that design and its images are deployed. (2) Be ready to build the complete new App Store set, in all languages, for exactly the version that ends up being re-submitted to Apple. (3) Keep going on automated screenshots, dark and light, in English, one for every docs page that deserves one. Order, not dates.

### 22 Dec 2026: about-page images as light/dark pairs (private bundle)
Fifteen ids, 30 images at 2880x1800, built in `docs/private/screenshots-spike/about/bundle/` (contact sheet, `framing.json` ready to diff against the site's, alt text, README; nothing deployed). Framings that fell under the 8 CSS px quote-text floor now sit at z 1.6 (h1, h2-timecode, h3, h4, h6, h11), native windows are composed larger so their z is lower (Teams import 1.3, Settings 1.6, player 1.1). Compositor items done: neutral browser frame for the exported report (file name only in the address), rings on the one Export-menu raw for H6, H8 and H12. Still blocked: H7 slides 2 and 3 (owner decision on token vs paste), H5 MCP Agents (the Settings capture is the LLM Provider pane, kept as a provisional stand-in), H8 and H12 slide 2 (staged by hand), H10. Deny-list OCR over every image is clean.

### 22 Dec 2026: the scene hook can press native toolbar controls and leave their popover open
- `open: "popover:<control>"` presses a toolbar control through its accessibility element (the shipped path, as VoiceOver does, no private state flipped) and waits for the popover; `open: "toolbar:<control>"` presses without expecting one (Tags, Heatmap inspector). `<control>` is `export` (matched by its ⇧⌘E help, so any language) or a control's label or help text as the app shows it.
- `scene-ready.json` and `scene-windows.json` carry a `toolbar` object: `found`, `pressed`, `isKey`, and a live `popover` (`showing`, `frameInWindow`, `popoverFrameGlobal`, `captureRectGlobal`, the texts it shows). A capture is refused unless `popover.showing` and `isKey` are true. The popover is a child window, so `screencapture -l<id>` of the main window omits it: capture `captureRectGlobal` with `-R` instead.
- Not done: menu-bar menus (File, View). Opening an `NSMenu` without a real click needs the accessibility permission, which the hook does not assume.
- Later the same day: toolbar items are found as `NSToolbarItem`s by tooltip and pressed with a real click through `NSWindow.sendEvent` (SwiftUI exposes no accessibility children until an assistive client asks). `open: "web"` plus `webSteps` (click, hover, type, wait, scrollTop on CSS selectors) reaches web-content states inside the real Mac window; hover parks the real pointer, offset by the web view's top inset. Native about raws and the capture recipe (`capture-scene.sh`, backdrop beige/blue by reference to the compositor table) are in the private kit, `about/native/`.

### 22 Dec 2026 (later): the about-page bundle from the real Mac app
- A native about bundle (14 ids x light/dark, 2880x1800) is assembled in the private kit (`docs/private/screenshots-spike/about/bundle-native/`, contact sheet `contact.html`); the old web bundle is untouched. Full-window Mac shots, framed per row to the 8 CSS px quote-text floor; rounded-corner slivers painted parchment/slate and the Send Feedback ladybug covered in the composite step (no Swift change).
- Reshot after a look at every native shot: H1 (light and dark showed different card states), H4 dark (collapsed, light was expanded), H3 tag picker light (stray shift-key overlay). **H5 is now Settings > MCP Agents** (`open: settings:mcpAgents`, 660 pt wide), replacing the LLM Provider stand-in; it shows the empty "No projects are shared with agents" state, because turning Agent Access on would write the handshake into the app container.
- Blocked: H7 (the Miro sheet opens from a menu item in the native Export popover, which the hook cannot click, plus the owner's Miro decision), H8 s2 and H12 s2 (owner stages Finder and Numbers), H10 (parked). The scene's star and expanded-card clicks persist in the study copy, so a pair is shot light with the clicks, dark without.
- Follow-up: **H5 now shows Opholdsstue listed with agent access on** (a scratch copy of the study index with `agent_access: true`; the unsandboxed Debug app wrote `mcp-handshake.json` into `~/Library/Application Support/Bristlenose/`, removed after the shots, and minted a token in the Keychain). The plugin version line is painted out in the composite. **H2 player is the native window parked at 257 s**, header `p1 @ 04:17`, matching its frame.

**22 Dec 2026, docs images (Agenda 3).** 11 docs ids shot native, light and dark, in `docs/private/screenshots-spike/docs-shots/` (private, gitignored; manifest, README, contact sheet there): settings General/Appearance/Language, five lenses, tag picker, player. Denylist OCR clean. Owed when the Mac is hands-off: Transcription, Accounts, MCP Agents, the three import sheets, Export and Switch Session popovers, toolbar popovers. Never shoot with `-activeProvider`: it reads the owner's Keychain item and a system password dialog spoils the frame (hook gap H1 covers the LLM panes). Import everyStatus/partialFailure fixtures use non-Danish names (gap H2); Discussion and Screens lenses need a rebuilt study.
Later 22 Dec: the docs player image now shows only the fictional shop page (frame 4:17, same as the about bundle), never the clip's recorded desktop. `docs-shots/finalise-check.py` OCRs every final and fails on the real drive and folder names, localhost, a menu-bar clock, the owner's name and home paths.

**22 Dec 2026, native Send to Miro sheet (about H7 slide 1).** Scene hook `open: "sheet:miro"` (63a9a9e8e): presses the real Export button, then the Miro row, and reports a `sheet` block (showing, isKey, insideMain, frames, texts) that `capture-scene.sh` refuses without. The popover's SwiftUI rows expose no accessibility text, so the row is clicked by its `KeyViewProxy` (last full-size row, one before it while FigJam's row follows); the sheet's own text is the check. A plain Debug build is sandboxed and its sidecar never starts (the scene hangs 40 s, no ready file): build it with `ENABLE_APP_SANDBOX=NO`.
The sheet is in the window's region shot (a sheet is a child window `-l` omits). `about/native/h7-miro-sheet-{light,dark}.png` and `about/bundle-native/h7-miro-sheet-*` (framing 50/50/1.6); no Miro account shown, the sheet needs none. H7 slides 2-3 still wait on the owner's Miro decision.
