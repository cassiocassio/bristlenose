---
status: proposed 11 Dec 2026; nothing built. Important, not urgent (owner, 11 Dec); parked while the first App Store approval is pending. The submitted frames stay as approved on 29 Nov. Supersedes the capture thinking in `design-docs-system.md` Part D4–D5 where marked DEPRECATED below.
last-trued: 2026-12-11
trued-against: design-docs-system.md D4/D5 (3 Aug 2026), design-lens-system-audit.md §8 (24 Nov), design-guest-walk.md (20 Oct), bristlenose/llm/output_language.py (22 Sep), the App Store frames work (29 Nov), scripts/asc-listing.py `shots`
---

# Screenshots: one pipeline for the store, the docs and the website

*A plan, 11 Dec 2026. Every figure is a proposal unless dated. Private launch notes are referred to, never quoted.*

## Why this replaces the old thinking

`design-docs-system.md` Part D was written on 3 Aug 2026 for one consumer (the docs), one language, a handful of shots. Since then the store set was made by hand, the store listing went multilingual, the guest walk and the Playwright and style-guide routes appeared, and generated text started following the UI language. The questions are now: **two consumers with different needs, light and dark, any of 21 languages, several app configurations, and data a reader finds credible.** Done by hand that is thousands of images; it has to be a pipeline.

## Old assumptions, marked

| Assumption (where) | Status | Why |
|---|---|---|
| ~~"English-only images; 21 locales × 2 themes is the arithmetic that kills it" (docs D5)~~ | **DEPRECATED** | The arithmetic is machine time once capture is unattended, and the store already ships per-locale screenshot sets (`asc-listing.py shots`). English stays the default; locale becomes an axis you switch on per shot set (§ Axes). |
| ~~"Hand-crop the one or two inline controls. No infrastructure." (D4 step 1)~~ | **DEPRECATED** | The store set was hand-captured on 29 Nov and cost a session of judgement calls; it is the thing we do not want to repeat. |
| ~~"Native shots stay small and deliberately chosen" (D4)~~ | **DEPRECATED as a size limit**, kept as a *necessity test*. | The catalogue below is allowed to be large; each shot still has to justify itself on the D1 ladder. |
| ~~Demo data is the Fishkeeping set; "the smoke fixture is too small to photograph well" (D4)~~ | **DEPRECATED** | Opholdsstue (fictional shop, sanitised from a real study) is now the subject of the store set. Fishkeeping stays a stress dataset, not a face. |
| ~~"Regenerate web shots every build and never commit" as the whole policy (D4)~~ | **NARROWED** | Holds for web-engine shots. Native shots need a GUI session, so they are regenerated per release and stored as build artefacts, not per website build. |
| ~~XCUITest for navigation "only if re-shooting proves painful" (D4 step 3)~~ | **DEPRECATED** | The guest walk already drives the signed app by accessibility names; that is the navigation engine. Keep `screencapture -l<windowID>` for the picture. |
| ~~A host-side capture kit tied to one Mac's display geometry~~ | **DEPRECATED** | `shot.sh`/`arrange.applescript` hard-code one machine's coordinates. Capture runs in a clean Tart guest (clean desktop, chosen wallpaper, nothing behind the window). |
| ~~Storybook as the route to component shots~~ | **DEPRECATED** | `/report/style-guide` exists as a route (25 Nov); Playwright is the floor (audit §8). |
| D1 ladder (words, glyph, cropped shot, nothing), the necessity test, D2 channel rule, D3 SF Symbols (screenshot yes, redraw no) | **STILL TRUE** | Unchanged; they govern *what* is worth shooting. |
| `--screenshot-mode` as "the load-bearing investment" (D4 step 2) | **STILL TRUE, widened** | Now a *scene* (state × locale × theme × size × steps), not a single launch flag. See Phase 2. |

## Two consumers, one shot library

| | Marketing (App Store, later website hero) | Documentation (public website) |
|---|---|---|
| Job | Persuade in two seconds | Show something the words cannot (necessity test) |
| Unit | A composed 2880×1800 frame: headline, crop, backdrop | A tight crop, light+dark pair, @2x, inline in a page |
| Fidelity | Real signed app, real macOS chrome | Web-engine fine for report content (D2: document body does not fork); native for chrome |
| Data | One flattering, fully clean study, per locale | Many states, including empty, running, failed, misconfigured |
| Count | ~9 frames × locales × themes | Tens to hundreds of crops, many configurations |
| Review | Human, every frame, at full size | By exception: only deltas and gate failures |
| Landing | Frames lab → `asc-listing.py shots` | Website `assets/shots/` (WebP), referenced by page + shot id |

Both draw on **one catalogue of raw shots** (`shots.yaml`, below); the frames lab and the docs build are consumers. A store frame may layer several raw shots; a docs page takes one.

## Axes (what a shot varies over)

1. **Surface:** web SPA (Playwright) vs native chrome and sheets (the app).
2. **Theme:** light, dark; also Edo palettes when a shot is *about* a theme.
3. **Language:** the UI locale **and** the language of the study's generated text. `output_language.py` (22 Sep) makes sections and themes come back in the UI language, so a German UI over an English-analysed study is not credible. A localised shot needs a study analysed in that locale (§ Data).
4. **Configuration:** provider chosen and key state (never a key visible); local model (Ollama phase); agent access on/off; platform channel (CLI, Mac); project state (empty, running, failed, complete); subscription state; import sources. Most already have seeds: `BRISTLENOSE_DEBUG_DIAGNOSTIC_FIXTURE`, `_OLLAMA_PHASE`, `_SUBSCRIPTION`, the Azure scenarios, `FixtureCloudSource(.storeScreenshot)`.
5. **Window size and scale:** 1440×900 points for store; docs crops follow content.

Arithmetic, to size the thing honestly: store 9 frames × 2 themes × 21 locales = 378 captures; docs 60 shots × 2 themes × 21 = 2,520. Neither is a hand job, and neither needs to be generated on day one: the catalogue says which shots take which axes (most docs shots: English, light+dark; a few "language-visible" ones: all locales).

## Credible test data

Credibility has four parts: a plausible subject, realistic dialogue, **real pipeline output** (analysis the product actually produced, not hand-edited), and no participant data.

- **Frozen studies, not live runs.** A shot must never spend an LLM call or drift with a prompt change. Each fixture study is analysed once, then archived as a committed, versioned study (the same shape the study-upgrade corpus uses, `tests/fixtures/study-corpus/`). Re-analysing is a deliberate, dated act, because it changes every shot.
- **Set of studies (proposed):**
  - *Opholdsstue* (English): the store face. Stays private (derived from a real study); store frames only.
  - *A public, committable English study* for docs: generated per `docs/testing/test-data-generation.md`, topic chosen for photogenic quotes and a full tag/sentiment/signal spread; clean of profanity (store rule 2.3.8) and brands.
  - *One study per shipped language*, dialogue written in that language (the generator already supports "any language"), analysed with that UI locale so themes and sections are native. Start with a small number of locales, not 21 (Phase 4).
- **Safety gate on every capture:** a deny-list sweep (real names, maintainer's name, client names, emails, paths, keys) over the study text *and* the captured frame text (OCR on the host; the guest's Vision OCR fails on macOS 27, so OCR runs after the frames come out). The Teams fixture test (`CloudImportStoreScreenshotTests`) is the model: read every string the scene can show.

## Architecture

```
study fixtures  ─┐
scene (state)   ─┼─►  driver (guest or Playwright)  ─►  raw shots + manifest  ─►  consumers
shots.yaml      ─┘                                                                ├─ frames lab → store PNGs → asc-listing shots
                                                                                  ├─ docs build  → WebP crops → website assets/shots
                                                                                  └─ carousels
```

- **`shots.yaml`** (public, in the repo; private paths come from env): one entry per shot: `id`, `feature`, `step` (for carousels), `consumers` (store frame n / docs page), `ladder` rung, `engine` (web|native), `scene`, `axes` it varies over, `crop`, `alt` text key. A shot with no consumer fails a gate (no orphans); a docs page cites shot ids and the build fails on a missing one.
- **Scene** = the approved launch-hook plan (`BRISTLENOSE_DEBUG_SCREENSHOT_SCENE=<scene.json>`, Debug-only, `#if DEBUG`), widened: `study`, `locale`, `appearance`, `palette`, `window`, `lens`/`place`, `seeds` (a list of the existing debug seeds above), `steps` (optional accessibility-name script for open sheets and menus), and a `scene-ready.json` handshake. Debug chrome is hidden in a scene.
- **Web engine** (Playwright, already boots `serve` on a fixture): `colorScheme × locale` matrix over `locator.screenshot()`, in the pinned Docker image so baselines are deterministic. Covers all document-body shots. Cheap, parallel, runs in CI.
- **Native engine** (Tart guest, as the guest walk): needs the hook for state, the walker for steps, `screencapture -o -l<id>` for an alpha-free window picture. Language is passed at launch (`-AppleLanguages`) *and* the app's own language setting; the app latches `Bundle.preferredLocalizations` at launch, so a locale change is a relaunch, never a live switch (to verify per `desktop/gotchas.md`).
- **Gates, mechanical:** exact pixel size; no alpha; PII deny-list; no "beta/trial/demo" wording on screen; clipping and overflow per locale (extends `no-horizontal-overflow.spec.ts`); image diff against the last accepted run, masked like the guest walk's `masks.json`; a contact sheet per locale for the human pass.
- **Freshness:** each raw shot records the app version, git sha, scene hash and study id. The docs build warns when a page's shots predate the last release that touched their screen.
- **Storage (open):** web docs shots regenerate and are not committed. Native store frames and the per-locale raw library are binary and large; keep them as release artefacts outside git, with the manifest in git.

## Cadence: the requirement that sets the design (owner, 11 Dec 2026)

A Mac App Store release **every other month**. At each one:

- **The store set is rebuilt, not retouched:** every frame, **every language, light and dark**, with no hand capture. Nothing is judged shot by shot; the human looks at a contact sheet per locale and at the diff against the last accepted set, and signs off by exception.
- **The docs are illustrated and current in both themes.** Docs shots are never "taken once": a page names shot ids, the build regenerates them, and a page whose screen changed since its shot was made is flagged, not left to rot.

So the rebuild is **a release step**, not a project: `release.sh` runs it on the release candidate (the signed build, in the guest), it posts the contact-sheet diff, and the tag waits for the owner's yes on that diff. Budget per run, to be measured in Phase 2: capture is machine time overnight; review is minutes per locale on deltas only. Two consequences:

- **Release builds are what get shot, eventually.** The Debug-only hook is right for Phases 1–3 (docs and development), but a store set taken from a Debug build with chrome hidden is a standing risk at every release. Before Phase 5, decide between a release-safe scene mechanism (a signed, entitlement-free way to select a scene, with a new binary gate) and a mandatory Release-vs-Debug pixel comparison per release. This is Open question 5, now with a deadline.
- **The study fixtures are the stable ground.** Prompts and models change between releases; a frozen analysed study per language does not, so a changed screenshot means the *app* changed. Re-analysing a fixture is a separate, announced act.

### Docs language: English now, every language later (owner, 11 Dec 2026)

The public docs are English-only today and are meant to be translated one day. So the docs pipeline is built **locale-ready but English-only**, which costs almost nothing now and avoids a rebuild later:

- A docs page cites a shot by **id, never by file name**; the build resolves `id + theme + locale`, and falls back to English when a locale has no shot. Turning on a language is then a catalogue change, not a page edit.
- Every docs shot already carries `locale` in its manifest and runs through the same scene/locale mechanism the store uses. Only English is *scheduled* for docs; the store's per-locale runs prove the machinery every other month.
- Alt text and captions live in the page's locale file, not in the image or the catalogue.
- A shot is marked **language-visible** (its pixels contain translated UI or generated text) or **language-neutral** (an icon, a glyph crop, a diagram). Neutral shots are captured once and shared by all locales; only language-visible ones multiply. That flag is what keeps "all languages, one day" affordable, and it is the first thing to decide when a shot is added.
- The D5 argument returns in a smaller form: cost scales with the number of language-visible docs shots × themes × locales, so the ladder's habit of preferring words and inline glyphs (which need no locale variant) over screenshots stays the cheapest way to be multilingual.

## Phasing

Each phase ships something useful on its own and does not need the next.

0. **Settle the rules (days).** Mark the deprecations above in `design-docs-system.md`; fix the `shots.yaml` schema; write the deny-list; decide storage. No code.
1. **Web docs shots, English, light+dark (about a week).** Playwright matrix over a frozen public English study; WebP output into the website build. Needs no app hook. First consumer: the parked session-timeline page, then the report-content pages. Proves the manifest, the gates and the data.
2. **The scene hook + native English (the approved plan).** Build `ScreenshotScene.swift`, run it in the guest, reproduce the 29 Nov store frames from scenes and compare to the hand-made set. Retires the host kit. Adds native chrome shots to the docs.
3. **Configurations.** Scene `seeds` and `steps` for the state matrix (provider, Ollama phases, agent access, empty/running/failed, import sources, subscription), with a docs shot per state that earns a rung-3 slot.
4. **Language.** One non-English study end to end (pick a language with long labels, e.g. German, so the gates are tested hardest), both engines, light+dark; then store locales (all of them, every release); docs locales stay unscheduled until the website localises its pages, but nothing in Phases 1–3 may assume English (ids not file names, `locale` in the manifest, language-visible flag).
5. **Unattended, per release.** The release step that rebuilds the whole store set (all locales, light and dark) from the release candidate and posts the contact-sheet diff; a nightly guest run beside the guest walk to catch drift between releases; freshness warnings in the docs build; carousels for the website. Done when a bimonthly release needs no hand capture.

## Open questions for the owner

1. ~~Which locales get their own store screenshot set?~~ **Answered 11 Dec: all of them, rebuilt every release.** What remains is order of delivery (Phase 4) and whether Apple's fallback should cover any locale while it waits.
2. Is a public, committable English study acceptable as the face of the docs, separate from Opholdsstue?
3. Storage for the binary raw library: release artefacts, a private bucket, or the private repo?
4. Do docs shots of report content come from Playwright (WebKit trunk, not WKWebView), or must every docs shot be the real app? The D2 channel rule says content does not fork, so Playwright is enough for content; the cost is a slightly different font rasteriser.
5. Is the Debug-only hook still acceptable given store frames then come from a Debug build with chrome hidden, and each store set gets a one-off Release comparison?

## Steps, each with something you can use the day it lands

The phases above, cut into steps. Every step ends in an output that is useful even if the next step never happens.

| # | Step | Useful output | Size |
|---|---|---|---|
| 0.1 | Mark the deprecations in `design-docs-system.md` D4–D5 and point them here | Nobody follows the old English-only, hand-crop plan | an hour |
| 0.2 | Write the PII deny-list and a `check-shot.py` (pixel size, no alpha, deny-list over a study's text) | A gate that also checks the existing nine store frames today | half a day |
| 1.1 | Freeze a public English study: generate per `test-data-generation.md`, analyse once, archive | A committable, credible, photogenic study every later step uses; also a better demo for the CLI and e2e | 1–2 days |
| 1.2 | Playwright shot driver over that study, light and dark, `shots.yaml` with five entries | Five docs-quality web shots, reproducible with one command | 2 days |
| 1.3 | Website build step: resolve shot ids to WebP, fail on a missing id | The parked session-timeline page can publish, with real pictures | 1 day |
| 1.4 | Cover the report-content docs pages (quotes, tags, signals, codebook, export) | Most of the docs illustrated in both themes; first freshness warnings | 3–4 days |
| 2.1 | Build the scene hook (the approved plan) with unit tests | A Debug build that opens a named scene and writes `scene-ready.json`; hand capture becomes repeatable even before automation | 2–3 days |
| 2.2 | Scene files for the nine 29 Nov store frames; run them in the Tart guest with `screencapture -o -l` | Raw captures that match the hand-made set; the host kit retired | 3 days |
| 2.3 | Contact sheet plus diff-against-last-accepted | A one-page review of any rebuild; also catches drift nightly | 1–2 days |
| 2.4 | Native docs shots (Settings, sheets, menus) | The chrome pages of the docs illustrated | 2 days |
| 3.1 | Scene `seeds` and `steps` for configuration states | Shots of provider, local model, agent access, empty/running/failed states | 3–4 days |
| 3.2 | Docs pages for those states get their rung-3 shots | Troubleshooting and setup pages illustrated | 2 days |
| 4.1 | One non-English study, analysed in that locale (German first), web engine | German docs-style shots; the overflow and clipping gates proven on long labels | 3 days |
| 4.2 | Same locale through the native engine, light and dark | A full German store set, built unattended | 2 days |
| 4.3 | Fan out to the remaining store locales, one study each | Every store locale has its own set; `asc-listing.py shots` uploads them | 1–2 weeks, mostly study writing |
| 5.1 | Decide the release-safe scene mechanism, or the Debug-vs-Release comparison | The standing risk closed | 1–2 days |
| 5.2 | Wire the rebuild into `release.sh`; nightly run beside the guest walk | A bimonthly release needs no hand capture | 2–3 days |

**Useful stopping points:** after 1.4 the docs are illustrated in English, light and dark. After 2.3 the store set is reproducible in English. After 4.3 every store language is covered. After 5.2 it needs nobody.
