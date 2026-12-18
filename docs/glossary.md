# Glossary — Terminology & Tone Guide

Single source of truth for vocabulary, voice, and writing mechanics across all user-facing text: locale files, help modal, man page, README, SECURITY.md, CLI `--help`, and the future website.

Consumers: human writers, translators (Weblate glossary seed), user-documentation-review agent, Vale linter (future).

---

## Tone guide

**Voice.** Conversational expert. Second person ("you") preferred over passive or third person. Active voice. Sound like a knowledgeable colleague explaining something useful — not a professor lecturing, not a marketer selling, not a developer documenting an API.

**Register.** Explain *why* before *how*. Name the research principle, then show the button. Cite frameworks on first use ("thematic analysis (Braun & Clarke, 2006)"). No jargon without inline explanation — "Presidio" always needs "(an open-source text scanner)" on first mention. Researchers need to understand the research logic, not just the button sequence.

**Anti-patterns.** No superlatives ("best", "powerful", "revolutionary"). No minimisers ("simply", "just", "easily" — these dismiss real complexity researchers face). No marketing language. No exclamation marks in help text. No "click here" link text — describe the destination. No idioms or cultural references that don't translate across our seven languages.

---

## Core research concepts

| Canonical | Forbidden | Why | Cross-ref |
|---|---|---|---|
| **turn** | segment, block, utterance, passage | One unbroken stretch of one speaker's speech in a transcript. **Load-bearing beyond terminology:** a menu item naming a *turn* or a *quote* moves words to a different person; an item naming a *speaker* only relabels. Locales must pin a turn-noun distinct from the quote-noun or the safety rule dies — see `glossary.csv`. | `design-people.md` §B2 |
| **quote** | snippet, excerpt, verbatim (in English) | Honours the participant's voice — their words, not an extract from a document. French exception: "verbatim" is the natural product-level noun in French research. | `design-i18n.md` lines 55–63 |
| **codebook** | code book, coding scheme, coding framework | One word, no hyphen. Matches ATLAS.ti/MAXQDA convention. A codebook is the container; codes are the items inside it. | `design-i18n.md` lines 49–50 |
| **code** | category, label (when referring to codebook entries) | A code is a named concept in a codebook that can be applied to quotes. Distinct from "tag" (see below). | `design-i18n.md` lines 46–47 |
| **tag** | code (when referring to user-applied labels on quotes) | A tag is a label applied to a specific quote — either manually ("human") or by AI proposal ("autocode"). Tags come from codebook codes, but "tag" is the applied instance, "code" is the definition. This distinction doesn't exist in academic QDA; it's a Bristlenose UX choice. | `design-i18n.md` line 53 |
| **session** | interview, recording | A session is one research encounter (one recording, one transcript). "Interview" is the German/French UI term (Interviews/Entretiens) but English uses "session" to cover non-interview formats (diary studies, usability tests). | `design-i18n.md` lines 64–65 |
| **theme** | category, cluster, group; **colour theme** (as a UI setting) | An emergent pattern requiring at least two quotes. A single quote is an observation, not a theme. Follows Braun & Clarke (2006) thematic analysis. **Reserved for research** — never reuse "theme" for a colour/UI setting; that control is **palette** (see Display settings). | `design-research-methodology.md` lines 150–175 |
| **signal** | pattern, insight, finding | A Bristlenose-specific concept: statistically notable concentration of sentiment or codebook tags within a report section. No equivalent in any QDA tradition — we coined it. | `design-research-methodology.md`; `design-i18n.md` lines 67–68 |
| **lens** | view, page, tab | Bristlenose's word for one of the six report views (Project, Sessions, Quotes, Codebooks, Signals, Discussion — the last added 3 Oct 2026). **Translators: never the optical word** — Apple ships *Lens* as the camera part in all 21 of our locales (*Objektiv*, *objectif*, 鏡頭, measured from the `.loctable` corpus 21 Sep 2026). Render it as the platform's **View** noun with the lens's name (de *die Ansicht „Signale“*, fr *la vue Signaux*, sv *vyn Signaler*), or the bare name in the locale's UI-name quoting (ja 「シグナル」では…, zh-Hant 「訊號」會…). Build on the same noun as `nav.*`, never a fresh coinage — the same rule as **All Sessions** below. `glossary.csv` carries a `Lens` row per locale. | `bristlenose/locales/glossary.csv`; `design-signals-rename.md` §1 |
| **discussion guide** | interview guide, topic guide, script | The researcher's own plan for the sessions: the questions they meant to ask, in order. The Discussion lens merges it with what was actually asked. Its folder is literally named “Discussion guide” — keep the *folder name* in English in every translation, because the code finds the folder by it. The UI's name for the guide is translated (`discussion.navigator`, e.g. ja インタビューガイド), and the Mac's toolbar and View menu use that same word. On screen the lens's two tabs are **Normalised questions** and **Your guide** (**Add your guide** when there is none). | `design-discussion-lens.md`; `bristlenose/discussion/guide.py` |
| **sentiment** | emotion, feeling, affect | One of seven UX-specific categories (see below). "Sentiment" was chosen over "emotion" because it maps to actionable UX insights, not universal affect theory. | `design-research-methodology.md` lines 94–133 |

### The seven sentiments

Fixed taxonomy. Do not add new categories without research justification.

| Sentiment | Definition | Design problem it points to |
|---|---|---|
| **frustration** | Difficulty, annoyance, friction | Performance or interaction problems |
| **confusion** | Not understanding, uncertainty | Information architecture or labelling |
| **doubt** | Scepticism, worry, distrust | Credibility or trust problems |
| **surprise** | Expectation mismatch (neutral valence) | Researcher judges positive/negative from context |
| **satisfaction** | Met expectations, task success | Validation that something works |
| **delight** | Exceeded expectations, pleasure | Opportunities to replicate |
| **confidence** | Trust, feeling in control | Evidence of good UX |

**Doubt != confusion.** Confusion means "I don't understand"; doubt means "I understand but don't trust". They require different design responses. This is the most common conflation to watch for.

---

## Identity & privacy

| Canonical | Forbidden | Why | Cross-ref |
|---|---|---|---|
| **moderator** | researcher, interviewer, facilitator, host (when naming the person who ran the session) | The person who ran the session — on the study-conducting side of the participant line, with the objectives and the discussion guide in hand. Every shipped surface already says Moderator. The stored enum value is `researcher` and stays internal-only — renaming it would break the `[RESEARCHER]` transcript round-trip. "Researcher" remains correct for *the tool's user*; the two senses must not be merged. | `design-people.md` §H1 |
| **participant** | interviewee, subject, respondent, user (when naming the person in the session) | **The source of the data — the subject of the study.** That, and only that, is what makes someone a participant. They know what has been shared with them; they respond to questions from the moderator and observers and do not direct the session. **Commercial relationship is irrelevant**: a participant may be paid an incentive, a moderator may be salaried or contracted, an observer may be a volunteer, and the work may sit in an agency, a university or a company — none of it bears on the classification. Carries the `p` prefix; the only speaker kind whose quotes are evidence, and the only kind anonymisation protects. | `design-people.md` §E decision 2 |
| **observer** | note-taker, silent participant, attendee | Present in the session but neither running it nor being studied — often client-side. **Never a data source.** Most say very little and many are silent throughout, never entering the transcript at all; when one does speak they do so as a collaborator of the moderator, with the goals of the project in hand. Carries the `o` prefix. Like a moderator they know the objectives and the guide, so they sit on the study-conducting side of the participant line and **are named in exports** — being an observer says nothing about who employs them. | `design-people.md` §E decision 2 |
| **speaker** | person, voice, channel, diarisation label | A turn-taking identity within one transcript. A *speaker* is scoped to a session; a *person* can hold several speaker codes across a study. Do not use the two interchangeably. | `design-people.md` §E decision 1 |
| **speaker code** | participant ID, anonymous ID, anon code | The system-assigned identity (p1, p2, m1, o1). Immutable. Public-facing in quotes, exports, CSV. | `SECURITY.md` lines 65–83 |
| **display name** | real name, actual name, first name | Editable short name, derived from the full name and overridable. Appears in exports **unless** the researcher turns anonymisation on (off by default) — codes always travel, names travel by choice. A working tool, not an identity. | `design-html-report.md` lines 156–169 |
| **PII redaction** | anonymisation (when meaning Presidio), data masking, scrubbing | Opt-in automated detection of personal data (names, emails, phone numbers) using Microsoft Presidio. Applied before LLM analysis. Distinct from anonymisation. | `SECURITY.md` lines 21–63 |
| **anonymisation** | PII redaction (when meaning export control), de-identification | Researcher-controlled removal of participant names from exports. Speaker codes remain. A narrative/export control choice, not a safety mechanism. | `design-export-html.md` lines 213–274 |
| **auth token** | API key, access token, session token | Short-lived bearer token protecting the localhost `bristlenose serve` API. Generated per-process at startup (random by default); may be pinned via `_BRISTLENOSE_AUTH_TOKEN` for CI fixtures and uvicorn `--reload` continuity. Not a user-visible concept — researchers never see it. | `SECURITY.md` "Serve mode API access control", `design-localhost-auth.md` |
| **CI test mode** | debug mode, dev mode (in this context) | The pinned-token path used by CI fixtures, activated today by setting `_BRISTLENOSE_AUTH_TOKEN` in the environment. A future hardening task will gate this behind `BRISTLENOSE_DEV_MODE=test`. Distinct from the CLI `--dev` flag (which starts Vite + enables live reload). | `SECURITY.md`, `docs/private/100days.md` §6 Risk |

**The distinction matters.** PII redaction is safety/compliance (automated, before LLM). Anonymisation is researcher choice (manual, at export time). Using one word for both causes real confusion in compliance contexts.

---

## Product & provider names

| Canonical (user-facing) | Forbidden (in user text) | Internal code value | Why |
|---|---|---|---|
| **Bristlenose** | BRISTLENOSE, bristlenose (in prose) | — | Product brand. Lowercase only in code identifiers and file paths. |
| **Claude** | Anthropic | `"anthropic"` | Researchers know products, not companies. "Anthropic" is fine in developer docs and code. |
| **ChatGPT** | OpenAI | `"openai"` | Same reasoning. "OpenAI" is the company, "ChatGPT" is what researchers signed up for. |
| **Azure OpenAI** | Azure, Microsoft AI | `"azure"` | The full product name. Researchers using it know it's Azure-specific. |
| **Gemini** | Google, Google AI | `"gemini"` | Product name. |
| **Ollama** | Local, local models (as a proper noun) | `"ollama"` / `"local"` | "Ollama" when referring to the tool. "Local models" or "local (Ollama)" when describing the mode. |
| **any-llm** | AnyLLM, Any-LLM, any_llm, anyllm (in prose) | `"anyllm"` | Mozilla AI's library, lowercase as its makers write it, also at the start of a sentence. Name it only where the thing meant is the library (the provider option, install, credit). An account, a key or a bill belongs to the provider behind it: "Mistral rejected the key", never "any-llm rejected the key". |

### Other products' names (competitors, tools, trademarks)

**Name another product only when Bristlenose works with it, and the name tells the reader something they can use.** That covers:

- **an integration we offer**: Miro, FigJam, the Figma plugin, Zoom, Teams, Meet;
- **a provider we call**: Claude, ChatGPT, Gemini, Ollama;
- **a format or behaviour we match so our output works there**, where the name explains why we chose it: "a CSV that pastes into Miro, Mural or Lucidspark", "Otter and Rev number speakers past nine", "a WhatsApp video is named by when the message was sent", "iCloud, Dropbox and OneDrive placeholders".

**Never as a reference point.** Dovetail, Marvin, Condens, NVivo, ATLAS.ti, MAXQDA and their peers, and any other product named only for comparison or precedent ("like Photoshop's Tab", "the Gmail key", "Figma gets away with…"). Naming one, even approvingly, implies we offer the same thing or modelled ourselves on it, and it uses someone else's trademark in our product. Describe the practice instead:

| Don't write | Write |
|---|---|
| the vocabulary researchers use in Dovetail | the vocabulary working UX researchers use |
| the term MAXQDA's Turkish UI uses | the term Turkish researchers already use |
| ATLAS.ti/MAXQDA convention | established QDA convention |
| YouTube's ⇧, ⇧. keys | the speed keys web video players use |

**Where it applies:** everything that ships or that a user, translator or reviewer reads: the app, CLI, codebooks, LLM prompts, locale strings and `glossary.csv` notes, store metadata, README, CHANGELOG, SECURITY, TRANSLATING, the website, **and code comments in `bristlenose/`, `frontend/src/` and `desktop/`, which ship in the bundle**. Apple's own apps are the platform, not competitors, so "Finder's shape" or "the Final Cut precedent" may stay. Prior-art research in `docs/design-*.md`, `docs/research/` and `experiments/` may name anyone: it never ships. Found 18 Dec 2026, when "in Dovetail" in the default UXR codebook went out in the 0.49.0 store build.

---

## Platforms, vendors and architectures

**Spell each name the way its owner spells it, in prose.** The data is [`docs/platform-terms.json`](platform-terms.json), `scripts/check-docs-terms.py` reads it to flag the forbidden spellings in docs (prose only; code, links and URLs are never touched), and `tests/test_check_docs_terms.py` pins every canonical below to this table. Evidence and the date checked are in the JSON. Settled 20 Nov 2026 after "ARM" and "Arm" shared one install page: **do not re-research a row, use it**, and edit the JSON and this table together if a vendor renames itself.

| Canonical (prose) | Forbidden (in prose) | Fine as written in code, paths and file names | Why |
|---|---|---|---|
| **Arm** (Windows on Arm, Arm-based, an Arm computer) | ARM | `arm64`, `aarch64`, `ARM64` | Arm Ltd's own spelling since the 2017 rebrand; Microsoft writes "Windows on Arm". Architecture identifiers keep the case the system gives them. |
| **macOS** | MacOS, Mac OS, OSX, OS X | — | Apple's spelling. |
| **Apple silicon** | Apple Silicon | — | Apple writes a lowercase *s* in running text. |
| **Raspberry Pi OS** | Raspbian | a package or repository named `raspbian` | Renamed in 2020. |
| **Pop!\_OS** | PopOS, Pop OS, Pop!OS, Pop\_OS | — | System76's spelling. |
| **openSUSE** | OpenSUSE, Opensuse, OpenSuse | — | Lowercase *o*, also at the start of a sentence. |
| **elementary OS** | Elementary OS | — | Lowercase *e*. |
| **Red Hat** | RedHat, Redhat | `redhat` in a path or package name | Red Hat's prose spelling. |
| **AlmaLinux** | Alma Linux, Almalinux | — | One word, as the project writes it. |
| **FFmpeg** | FFMPEG, ffmpeg, Ffmpeg | `ffmpeg` (the command), `ffmpeg-free` (the Fedora package) | The project's spelling in prose. |
| **Homebrew** | homebrew, HomeBrew | `brew`, the tap name `homebrew-bristlenose` | brew.sh's spelling. |
| **PowerShell** | Powershell, powershell | `powershell` as a command or path | Microsoft's spelling. |
| **GitHub** | Github | — | GitHub's spelling. |
| **PyPI** | Pypi, PyPi | `pypi` in a URL | The index's spelling. |
| **Snap Store** (and "the Snap" for our package) | SnapStore, snap store | `snap` as the command | Canonical's spelling; `snap` is the command, so it goes in code. |
| **x64** (Windows prose) / **x86\_64** (Linux prose) | — | `amd64` where Debian or the Snap names it | A usage rule, not a spelling. For a lay reader, "64-bit Intel and AMD". |
| **winget** | — (neither "winget" nor "WinGet" is banned) | `winget` the command | Microsoft's own pages mix the two; we write the command's spelling. |
| **Copr** | — | `copr` the command | Fedora's build service, capital *C* in prose. Not machine-checked. |

Names we write exactly as their owners do, with no row of their own: Ubuntu, Debian, Fedora, Linux Mint, Arch Linux, Rocky Linux, CentOS Stream, NixOS, CachyOS, Manjaro, Windows 11, Windows on Arm, Snapdragon, Surface, Intel, AMD, pipx and uv (lowercase, as their makers write them, which is why neither is checked at the start of a sentence).

**Exceptions.** A line that must quote a forbidden spelling, such as a changelog entry about the old name, carries the marker `terms:ignore` and is skipped.

---

## Display settings (appearance · palette · typography)

Three orthogonal display axes. Same internal/external split as provider names above: internal identifiers keep "theme"; **user-facing surfaces never say "theme"** — it means research findings (the Themes tab). One public word per axis, identical across CLI flag, env var, and the SPA/Mac pulldown label. Approved Jul 2026 — see `docs/mockups/control-surface-parity.html` for the cross-surface × cross-locale mockup.

| Canonical (user-facing) | Forbidden (in user text) | CLI flag / env var | Internal code value | Values |
|---|---|---|---|---|
| **Application appearance** (light/dark) | theme, colour scheme | `--appearance` / `BRISTLENOSE_APPEARANCE` | `data-theme`, `color_scheme` | auto · light · dark |
| **Colour palette** | theme, colour theme, colour scheme, colour set | `--palette` / `BRISTLENOSE_PALETTE` | `data-color-theme`, `color_theme`, `palette-*.css` | default · Edo |
| **Typography** | font (as the control name) | `--typography` / `BRISTLENOSE_TYPOGRAPHY` | `data-typography` | system (SF Pro) · Inter |

**Never "theme" for the palette — in any language.** In ja/ko/zh-Hant the software word for a colour "theme" (テーマ / 테마 / 主題) is the *same* word already shipped for research Themes, so the palette label must use the "palette" loanword: カラーパレット / 색상 팔레트 / 調色盤 (never 主題 / 佈景主題). Latin-script locales are collision-free. Appearance reuses the OS term per locale (Erscheinungsbild / 外観 / 外觀 / Vzhled …). "Edo" is a proper noun (native CJK script 江戸 / 에도, Latin "Edo" elsewhere); "Default" translates via each platform's Apple term (Predeterminada / Predefinida / 기본값 / 預設).

**Migration.** Current env vars are `BRISTLENOSE_COLOR_SCHEME` (appearance) and `BRISTLENOSE_COLOR_THEME` (palette) — near-homophones for different axes; no CLI flags exist yet. Rename the user-typed surfaces to the above; keep old env names as deprecated aliases (the desktop Swift sidecar sets them — `grep desktop/` first).

---

## Actions & UI

| Canonical | Forbidden | Why |
|---|---|---|
| **star** / **unstar** | favourite, favorite, bookmark | Star is the visual metaphor (icon). Avoids US/UK spelling debate. |
| **hide** / **unhide** | archive, delete, remove | Hide is reversible and explicit. "Archive" implies a destination; "delete" implies permanence. |
| **export** | download, share, save as | Export is the action. "Download" is a browser mechanic. "Share" implies sending to someone. |
| **add tag** | tag (as a verb without "add"), code (for the action) | "Add tag" is the explicit UI label. "Tag this quote" is acceptable in prose. Never "code this quote" (confuses code/tag distinction). |
| **show** (in Finder, in Transcript) | reveal, open in, locate | Apple's shipped verb — "Show in Finder" ships in Finder, Music, Photos, Safari, Notes, Xcode; the "Reveal" survivors are fossils (Console, removed Xcode Snapshots). Apple keeps *reveal* for its scripting/Intents vocabulary only. See [`design-finder-verb.md`](design-finder-verb.md). |
| **All Sessions** | Sessions index, sessions grid, sessions table, sessions list | The user-facing name for the sessions overview (the row at the top of the macOS session-switcher popover that returns to it). Mac convention: the plural noun with "All", named by content — Mail "All Inboxes", Photos "All Photos". "Index" was rejected: it already carries a *statistical* sense in this product (Simpson's diversity index) and the two senses translate differently in every target language. Translators: build on the same noun as the Sessions lens (`nav.sessions`) — de *Alle Interviews*, fr *Tous les entretiens* — never a fresh coinage. "Sessions grid/table" remain internal implementation words only. |

**"Send feedback" — the control's own act (owner, 10 Nov 2026).** Every control that sends feedback says **Send**: "Send Feedback…" on the Mac (title case, with an ellipsis when it opens a sheet still to be filled in), "Send feedback" on the web (sentence case). Never "Give", "Leave" or "Share feedback". A button names what the control does, not what we'd like the user to do; "give feedback" reads as an instruction to the user. "Send" matches Apple's Help menus and Google, and it matches our own toasts ("Feedback sent", "Couldn't send your feedback"). The bare noun "Feedback" is fine for a passive link that names a place, such as the report footer. The confirming button inside the sheet is just "Send".

**"Show in Finder" — one verb, name the object only when ambiguous.** Leave the primary object bare ("Show in Finder"); name a secondary one ("Show Transcripts in Finder"), following Photos ("Show in Finder" / "Show Referenced File in Finder") and Music ("Show in Finder" / "Show Album in Library"). Lowercase `in`.

**Translators: do not render "reveal" as a distinct verb.** Apple ships English "Reveal in Finder" in five bundles and translates all five *identically* to its "Show in Finder" string in every one of our 20 languages — the distinction carries no semantic weight outside English. Match Apple's shipped form per locale (`Zobrazit ve Finderu`, `Im Finder zeigen`, `Mostrar en el Finder`, `Finderに表示`, `Finder’da Göster` …); note that cs/pl/fi/tr **decline** "Finder" while ru/uk keep it bare. Never interpolate the object — it must decline, and word order varies across five positions.

---

## Export & file naming

| Context | Use | Not | Why | Code |
|---|---|---|---|---|
| Internal filenames, config keys, screen-shot export names | `slugify()` | `safe_filename()` | Lowercase, hyphens, ASCII only, max 50 chars. Machine-readable. | `bristlenose/utils/text.py` |
| Human-facing export artifacts | `safe_filename()` | `slugify()` | Preserves spaces, case, accents. Readable in Finder. | `bristlenose/utils/text.py` |
| Report HTML filename | `bristlenose-{slug}-report.html`, slug from `project_slug()` | `slugify()` | Includes project slug so multiple reports in Downloads are distinguishable. Keeps letters in any script (`日本語の調査`, `ærø`); ASCII names slug as `slugify()` does. | `bristlenose/utils/text.py`, `bristlenose/output_paths.py` |

These need not agree with each other: each serves its reader. Output must match only where one site writes a filename and another rebuilds it to find the file (`docs/design-slug-plan.md`).

---

## Analysis

| Canonical | Definition | Notes |
|---|---|---|
| **concentration** | Observed rate of a sentiment/tag in a section divided by its expected rate across the whole study. A ratio of 2x means it appears twice as often as you'd expect. | |
| **agreement** | How many participants share a signal. Simpson's diversity index distinguishes group consensus from one person's repeated reaction. | Also called "agreement breadth". |
| **intensity** | Average strength on the 1–3 sentiment scale within a signal. | |
| **signal score** | Composite of concentration, agreement, and intensity (normalised and multiplied). | |
| **pattern type** | Classification of a signal's direction: **success** (positive), **gap** (negative), **tension** (mixed), **recovery** (negative then positive). | `design-signal-elaboration.md` |

---

## Process & architecture vocabulary

| Canonical (user-facing) | Forbidden (in user text) | Where "pipeline" IS fine | Why |
|---|---|---|---|
| **analysis** / **analyse** (verb) / **run** (noun for an instance) | pipeline (in user-facing chrome) | CLI command verbs (`bristlenose run` / `analyse`); design docs; commit messages; man page; code identifiers (`pipeline.py`, `PipelineRunner`); CHANGELOG | Researchers don't have "pipelines"; they have analyses. "Pipeline" is a Pythonista / CS term — correct internally, wrong in chrome. "Running analysis on these interviews" reads naturally; "running the pipeline on these interviews" reads like a developer talking to themselves. |

Examples:
- ✓ "Analysing…" (popover, sidebar) ✗ "Running pipeline…"
- ✓ "Analysis finished with failures for {{project}}" (tooltip) ✗ "Pipeline finished with failures"
- ✓ "Run failed" / "Partial completion" (popover header) ✗ "Pipeline failed"
- ✓ "Analysis stages" (settings panel label) ✗ "Pipeline stages"
- ✓ `bristlenose run <folder>` (CLI command) — "run" as a verb here is the command name, not the chrome word
- ✓ commit message "fix pipeline early-exit when …" — internal audience, no problem

Existing leak in `bristlenose/cli.py:857` prints `"Pipeline failed."` — pre-existing main-branch issue; small sweep when convenient.


### Vendor labels

| Canonical (user-facing) | Forbidden (in user text) | Where "extension" IS fine | Why |
|---|---|---|---|
| **plugin** (Claude Desktop and ChatGPT agent connection), **per vendor and per language**: use the row in `bristlenose/locales/vendor-terms.json` | extension, "Claude extension" (in user text) | `.mcpb` / "Desktop extension" when naming Claude Desktop's own package format; `MCPExtension*` type names; design docs | Each vendor's word is the one the user sees on its screen (Spanish: Claude *Plugins*, ChatGPT *Complementos*), so it is not a shared noun and not a platform term (Apple's noun is "Extension"). Rule and evidence: `docs/i18n-vendor-terms.md`. |

---

## Spelling & mechanics

- **British English**: analyse, colour, organisation, behaviour, licence (noun), categorise
- **Oxford comma**: yes ("quotes, themes, and signals")
- **Headings**: sentence case ("What PII redaction catches"), not title case ("What PII Redaction Catches")
- **Numbers**: spell out one–nine, digits for 10+. Exception: technical values ("0.7 threshold", "3 participants")
- **Dashes**: em dash (—) for parenthetical asides, no spaces. En dash (–) for ranges ("1–3 scale"). Never hyphens for either.
- **Dates**: `D Mon YYYY` (7 Feb 2026). No leading zero on day. No hyphens. Bold version, italic date in changelog: `**0.14.2** — _7 Feb 2026_`
- **Lists**: parallel structure. If first item starts with a verb, all items start with a verb.
- **Links**: descriptive text, never "click here" or bare URLs. "See the [contributing guide](url)" not "[click here](url) for the contributing guide".

---

## Cross-language terminology

For translated terms (Codes→Kodes, Quotes→Verbatim, Sessions→Entretiens, etc.), see the authoritative table in [`docs/design-i18n.md`](design-i18n.md) lines 35–42. This glossary covers English canonical forms only.

Key cross-language notes:
- **French "verbatim"** is the single most important translation choice — it's the warm, natural term French researchers use daily for participant quotes
- **Japanese and Korean** transliterate nearly everything into katakana/Hangul
- **German, French, Spanish** have genuine native vocabulary — use it for academic credibility
- **"Tags"** is borrowed as an English loanword in all target languages; no native QDA equivalent exists
- **"Signals"** is a Bristlenose-coined concept; transliterate in all languages (Signale, Signaux, etc.)
