---
status: partial
last-trued: 2026-12-22
trued-against: HEAD@main on 2026-12-22
---

# Design Decisions

## Changelog

- _2026-12-22_ — trued against 0.50.1: §Anonymisation boundary no longer says exports strip
  names by default (they follow the researcher-wide Anonymise preference, default off; agents
  always get codes).
- _2026-12-18_ — added "In the Mac app, dialogs are native where they can be; the codebook's
  stay web for now" (owner).
- _2026-09-20_ — added "The content-nav tint stays; the native sidebar material
  is not a target".
- _2026-09-20_ — trued up: the `Local-first` guiding principle reframed —
  it claimed "no telemetry" and "nothing leaves your machine", which was
  never true of the recommended path and which root `CLAUDE.md` forbids in
  terms; six entries inherited from it. Two entries marked superseded with
  their bodies kept (`Export as DOM snapshot` — it is a dedicated
  single-file Vite build, not a snapshot; `One card per set of quotes` — the
  rule now folds at pairwise Jaccard 0.6 rather than hiding). Five decisions
  taken 19–20 Sep added, which had been taken, shipped and left unrecorded.
  Anchors: `frontend/vite.export.config.ts:43`, `routes/export.py`
  `_build_export_html`, `frontend/src/utils/signalDedup.ts:115`,
  `bristlenose/signals/sentiment_label.py`; commits `54b80a65`, `96323e58`,
  `08b4bb93`, `9e9af6fd`, `66d18bc7`.
- _2026-09-13_ — eight signals entries added (`79571352`), describing what
  `docs/design-signal-card.md` now calls generation 3.

**Status is `partial`, not `current`.** The signals entries at
[A signal card is a location and a tag group](#a-signal-card-is-a-location-and-a-tag-group)
onward describe generation 3 of the card, which `docs/design-signal-card.md`
records as superseded by generation 4 on 20 Sep. They remain *true at HEAD* —
a card is still a location × tag group, location still organises the
navigation, sections and themes still interleave — so they are not marked
superseded. They are simply one generation behind the doc that owns the
subject, and a reader should go there for the current drawing.

Why Bristlenose works the way it does. Each entry captures a choice where alternatives existed and a non-obvious path was taken, with enough rationale to understand the reasoning.

This is not an ADR log (no numbers, no lifecycle ceremony). It is not a CLAUDE.md duplicate (no gotchas, no import patterns). It is a curated narrative that explains the "why" behind major product, UX, and architectural choices, with links to the detailed design docs.

## Adding a new decision

When making a decision worth recording, add an entry in the appropriate category. An entry needs: a heading (2-6 words), a bold one-sentence summary, and 2-4 sentences of rationale. Link to the detailed design doc if one exists. If a decision supersedes an older one, add _Superseded by [X]_ to the old entry — don't delete it.

Not every choice is a design decision. Conventions (code style, import patterns, naming) belong in CLAUDE.md. Gotchas (things that break if you do X) belong in the relevant CLAUDE.md child file. A design decision has alternatives that were considered and a rationale for why this alternative was chosen.

---

## Guiding principles

Five values that recur across many individual decisions. Each one shaped multiple entries below.

### The researcher owns the artefact

**No Bristlenose service and no accounts: the pipeline runs on the researcher's own machine and the report is a file they keep.** The analysis itself is an outbound call to a cloud LLM — Claude, ChatGPT, Azure OpenAI or Gemini — and that is the normal, recommended, everyday path. Ollama is a supported minority option, slower and wanting a capable machine, never the proud default. What is owned is the *outcome*: a browsable report the researcher edits, shares, and keeps, with no seat to renew and nothing to lose access to.

Being precise about what moves, because the old framing was not: audio and video stay put — transcription is local. Transcript **text** goes to the configured provider, which is the whole analysis. `llm-calls.jsonl` is written beside the output and never sent anywhere, which also makes it a re-identification key and is why it lives in `.bristlenose/` rather than the shareable root.

None of this relaxes participant-data governance. PII redaction, re-identification keys and retention are craft obligations that survive the reframing intact — see [`docs/methodology/consent-gradient.md`](methodology/consent-gradient.md).

This shapes: [LLM provider selection](#llm-provider-selection), [Credential storage](#credential-storage), [PII redaction](#pii-redaction), [Serve mode stack](#serve-mode-stack), [Export as a dedicated single-file build](#export-as-dom-snapshot), [Output inside input folder](#output-inside-input-folder).

> **Reframed 20 Sep 2026.** This principle read **"Local-first — No Bristlenose server, no accounts, no telemetry. Audio never leaves your machine … if you use Ollama, nothing leaves your machine at all."** It was not a decision that changed; it was a pitch that was never true of the recommended path, and root `CLAUDE.md` now forbids it in terms. The identical claim was struck from the repo's walkthrough on 19 Aug (`54b80a65`) and survived here for a month **as a guiding principle six entries inherit from** — which is the cost of putting a slogan where a decision goes. Kept visible rather than deleted: anyone wondering why the marketing voice changed is owed the before.

### Dignity without distortion

**Participants deserve to look articulate without having their words changed.** Interview transcripts are messy — fillers, false starts, tangled grammar. The editorial cleanup philosophy is: remove noise (um, uh, filler "like"), preserve meaning (self-corrections, tone, emotional register), and insert `[clarifying context]` only where meaning would be lost. Never change what the participant said; change how clearly they said it.

This shapes: [Quote extraction](#quote-extraction), [Anonymisation boundary](#anonymisation-boundary).

_See also: `docs/design-research-methodology.md` §Editorial cleanup_

### Pre-flight catches everything catchable

**Never waste 30 minutes of pipeline time before revealing a missing dependency.** If FFmpeg is missing, the user finds out in 2 seconds, not after attempting to process 10 video files. The doctor command runs automatically on first use and checks everything upfront — FFmpeg, transcription backend, API keys, network, disk space — before any slow work begins.

This shapes: [Doctor command](#doctor-command), [Session-count guard](#session-count-guard).

_See also: `docs/design-doctor-and-snap.md` §Design principles_

### Researcher-first, then stakeholders

**Display names are a working tool for the research team; speaker codes are the anonymisation boundary for everyone else.** The research team (who were on the call) needs "p3 — Mary" to recall context. Product managers and executives receiving findings need "p3" — no names, no demographics, no opportunity for bias. Two audiences, two levels of detail, enforced by the export path.

This shapes: [Anonymisation boundary](#anonymisation-boundary), [Export as DOM snapshot](#export-as-dom-snapshot), [Speaker role identification](#speaker-role-identification), [Product-name convention](#product-name-convention).

### Respect the user's intelligence

**Show the fix command, not a paragraph explaining what went wrong.** The CLI output feels like `git status`: clean checkmark lines, minimal colour (green checkmarks, dim timing), width capped at 80. Doctor fix instructions give the command to run, not a tutorial. No emoji. No boxes. No dashboards. Researchers and developers are busy; respect their time and reading level.

This shapes: [CLI output style](#cli-output-style), [Doctor command](#doctor-command), [Quote editing](#quote-editing).

---

## Product and audience

### Product-name convention

**User-facing text says "Claude" and "ChatGPT", not "Anthropic" and "OpenAI".** Researchers know the products (they use Claude, they use ChatGPT), not the companies behind them. Internal code uses `"anthropic"` / `"openai"` / `"azure"` as config values — that's fine, only human-readable strings need product names. This avoids the awkward moment when a non-technical user sees "Anthropic" and has no idea what it refers to.

### Desktop app: SwiftUI + sidecar

**macOS native shell wrapping the CLI as a PyInstaller sidecar, targeting macOS 15 + Apple Silicon (M1+).** The desktop app exists to remove the terminal barrier. Researchers see "open your terminal" in a README and bounce. The app is a folder picker, one button, and a report in their browser — no Python, no Homebrew, no API key signup (bundled capped key as fallback).

The compatibility target covers ~90% of professional Mac users. Intel is ~5-10% of the installed base and falling; Sequoia (macOS 15) will be n-1 by launch.

**Audience note, corrected 3 Sep 2026.** Earlier framing described managed
fleets in agencies upgrading over months. That is the wrong model for the
actual buyer: the freelance researcher who owns their machine, pays for
software on their own card, and upgrades on day one. That argues the floor
*could* move sooner than a fleet model implies — which is precisely why the
decision to hold it is recorded on cost and focus grounds, not adoption
grounds. See `docs/design-platform-policy.md` §"Pillar 3 — macOS".

These percentages are estimates carried forward without a cited measurement.
If the floor decision ever does turn on them, measure first. Targeting it avoids SwiftUI contortion for older APIs. The chip floor will bump to M2+ when local inference features arrive (Neural Engine improvements, unified memory bandwidth).

_See also: `docs/archive/design-desktop-app.md`_

### LLM provider selection

**Five providers: Claude, ChatGPT, Azure OpenAI, Gemini, and Ollama (local).** The interactive first-run prompt offers three choices with cost estimates: Local (free, no account), Claude (~$1.50/study), ChatGPT (~$1.00/study). This covers the full spectrum: enterprise security requirements (Azure), cost-sensitive teams (Ollama), and the default path (Claude/ChatGPT for quality).

The local provider (Ollama) is the zero-friction fallback — it runs on the user's machine with no API key, no account, no cost. Reliability is lower (~85% valid JSON vs ~99% for cloud providers), with 3 retries and exponential backoff, but it's good enough for users who can't or won't use cloud APIs.

_See also: `bristlenose/llm/CLAUDE.md`, `docs/design-llm-call-telemetry.md`, `docs/archive/design-llm-providers.md` (historical roadmap)_

### Export as DOM snapshot

> **Superseded 20 Sep 2026 — the mechanism named in the heading was never built.** Export is a **dedicated single-file Vite build** (`frontend/vite.export.config.ts`, `inlineDynamicImports: true`) assembled by `_build_export_html` in `bristlenose/server/routes/export.py`; there is no `outerHTML` anywhere in it. A blob/data-URL module bootstrap does not work from an opaque `file://` origin, which is why snapshotting could not have worked. **The reasoning below still holds and is the reason the build exists** — the served app is canonical, the static renderer is not the export engine — so only the how is wrong. Full spec: [`docs/design-export-html.md`](design-export-html.md), not the `design-export-sharing.md` linked below.

**Export is a DOM snapshot from the served React app, not a second render path.** The served app is the canonical experience — it has all the user's edits, stars, tags, and curated state. The static renderer (`bristlenose/stages/s12_render/`) is a legacy offline fallback, not the export engine. Exporting by snapshotting the served DOM means the export always matches what the user sees, with embedded state as JSON and inlined CSS for standalone viewing.

Two export modes match two audiences: "report only" (curated findings, optional anonymisation, optional video clips) for managers and PMs, and "full archive" (everything, including transcripts and media) for research team handoff.

_See also: `docs/design-export-sharing.md`_

---

## Architecture and stack

### React as primary rendering path

**All visual and design work targets the React serve version; the static HTML renderer is legacy.** The framework decision came down to technical fit vs business risk. Svelte was the better technical fit (compiles to imperative DOM updates, handles contentEditable natively, ~2 KB runtime), but React is too big to fail. Meta runs Facebook, Instagram, WhatsApp Web, and Threads on it. The Angular 1-to-2 lesson applies: choosing a framework that fades means spending years rewriting while shipping nothing.

The contentEditable and TreeWalker pain with React is real but bounded — a few hundred lines of careful ref management, not a fundamental impossibility. The price is boilerplate. The price you don't pay is ever worrying whether your framework exists next year.

Rules: (1) New features and design changes: React only. (2) CSS is shared — changes apply to both paths. (3) Vanilla JS is frozen — data-integrity fixes only. (4) When a section becomes a React component, its Jinja2 equivalent is dead code. (5) Post-A3 (12 May 2026): the `bristlenose render` command was removed; stage 12 still writes the static HTML to disk as a sealed byproduct but the path is never surfaced. Offline share happens via `bristlenose serve` → toolbar **Export HTML** (self-contained file with the React bundle embedded). Future direction: repurpose `--static` as a markdown deliverable for CLI users (post-100-days; see `docs/design-cli-improvements.md` §Future direction).

_See also: `docs/archive/design-reactive-ui.md` §Business risk assessment, `docs/design-react-migration.md`_

### Module-level store

**`useSyncExternalStore` with module-level state, not React Context.** Originally required because quote islands mounted as separate `createRoot()` calls — Context doesn't cross root boundaries. In serve mode they now share a single React tree via `RouterProvider`, so Context would work, but the module-level store remains. It's proven, simpler, and doesn't depend on tree structure.

The store is the single source of truth for quote mutations (star, hide, edit, tag, badge, proposed tags) and toolbar filter state (view mode, search query, tag filter). The same pattern was used for `SidebarStore` (sidebar open/close, widths, hidden groups). Both are lightweight, testable, and have no provider nesting to reason about.

### Serve mode stack

**FastAPI + SQLite + React Router with pathname-based routing.** The server runs on localhost, auto-imports pipeline output into SQLite on startup (idempotent upsert), and serves a React Router SPA. Pathname routing (`/report/`, `/report/quotes/`, `/report/sessions/:id`) frees hash fragments for scroll targets and player parameters — the previous hash routing (`#quotes`, `#t-123`, `#src=...&t=...`) created conflicts between navigation, timecodes, and player state.

A single `RouterProvider` replaces 11 separate `createRoot()` calls from the island era. The SPA catch-all route returns the same transformed HTML for all `/report/*` paths; React Router handles client-side navigation.

_See also: `bristlenose/server/CLAUDE.md`_

### Bulk data API

**GET/PUT of full state maps, not per-item PATCH.** Each data endpoint mirrors one localStorage key — `PUT /projects/{id}/starred` replaces the entire starred map, just like `localStorage.setItem()` replaces the entire JSON blob. Larger payloads but simpler code: no partial-state bugs, no optimistic-update rollback, no PATCH merge logic. The tradeoff works because these maps are small (hundreds of entries, not thousands) and writes are infrequent (user clicks, not real-time streaming).

**Reversed for curation, 20 Oct 2026.** "No partial-state bugs" held only while the client held the whole state, and it stopped holding: AutoCode re-applied tags the client never loaded, a speaker recode kept quotes off `/quotes`, and a codebook delete left stale names in the client's map. Each whole-map write then erased what the client didn't hold or put back what the server had removed. The curation maps now take a `PATCH` of one gesture's change, queued per path, with rollback on failure; the `PUT`s stay as the whole-map contract.

_See also: `bristlenose/server/CLAUDE.md` §Bulk maps_

### Pipeline as build system + event store

**Stages form a dependency DAG (like Make); edits form event history (like event sourcing).** The key insight is that pipeline resilience is a well-studied CS problem. Stage caching uses verifying traces: record input/output hashes, skip stages where inputs haven't changed, re-run from the first point of divergence. This is the same model as Shake and Bazel.

Human edits (tags, renames, hidden quotes) will eventually form an immutable event log. The current state is a projection rebuilt by replaying events. This gives provenance (who changed what), undo/redo (drop last N events), and merge after re-run (replay human edits on new LLM outputs).

Currently implemented: crash recovery, stage-level caching, per-session tracking within stages, transcription caching. Future: source change detection via file hashing, incremental session addition, analytical context preservation.

_See also: `docs/design-pipeline-resilience.md`_

### Fixed 12-stage pipeline

**Topological scheduler with within-stage concurrency.** The 12 stages execute in fixed order: ingest, extract audio, parse subtitles, parse docx, transcribe, identify speakers, merge transcript, PII removal, topic segmentation, quote extraction, quote clustering, thematic grouping, render. Per-participant LLM calls within a stage run concurrently (bounded by `asyncio.Semaphore(3)` + `asyncio.gather()`), but stages are sequential — topic maps from Stage 8 feed quote extraction in Stage 9.

Error isolation: a failed participant gets empty results (empty topic map, empty quote list), logged and skipped. The pipeline continues with the remaining participants. No cross-stage semaphore, no global error state.

### Pydantic for data, dataclasses for ephemeral

**Pydantic models for all persisted data structures; plain dataclasses for ephemeral computation.** Pipeline models, API schemas, and configuration use Pydantic — type safety, validation, serialization are all needed for data that crosses boundaries (disk, network, process). The analysis module uses plain dataclasses because its computations are ephemeral (signal concentration metrics computed on the fly, never persisted to disk).

### Atomic CSS design system

**Tokens, atoms, molecules, organisms, templates — all values via `--bn-*` custom properties, never hard-coded.** The design system uses CSS custom properties as a single source of truth for colours, spacing, typography, and breakpoints. Dark mode uses the CSS `light-dark()` function (no JavaScript). Four font-weight tiers (420/490/520/700) and five type-size pairs (12px–22px) with line-height decreasing per Bringhurst as size increases.

File boundaries are aligned to match React component boundaries, so CSS refactoring and component development track each other.

_See also: `bristlenose/theme/CLAUDE.md`, `docs/design-react-component-library.md`_

---

## Pipeline and analysis

### Speaker role identification

**Two-pass approach: fast heuristic, then LLM refinement.** Three roles — researcher (never quoted), participant (primary data), observer (excluded). The heuristic pass scores speakers by question ratio and researcher-phrase frequency; the LLM refines on the first ~5 minutes of transcript. The heuristic catches obvious cases (the person asking all the questions is the researcher); the LLM handles ambiguous ones (a chatty participant who asks a lot of questions back).

Why three roles? User-research sessions have a clear power dynamic: one person asks, another answers. Enterprise sessions often include silent stakeholders on the call. Misidentifying who is who contaminates the report with researcher questions presented as participant opinions.

_See also: `docs/design-research-methodology.md` §Speaker roles_

### Topic segmentation types

**Four transition types reflecting how moderated sessions actually flow.** `screen_change` (participant navigates to a new screen), `task_change` (researcher assigns a new task), `topic_shift` (discussion shifts within the same screen), `general_context` (conversation leaves screens entirely — job role, daily workflow, life context).

The `general_context` type is the mechanism that separates product-specific data from general data. Screen-specific quotes feed the clustering stage (organised by screen/task); general-context quotes feed thematic grouping (organised by emerging patterns). Without this separation, clustering would try to assign life-context quotes to screens they have nothing to do with.

_See also: `docs/design-research-methodology.md` §Topic segmentation_

### Quote extraction

**Deliberately over-extract, then let clustering and theming organise.** The extraction bar is low: anything revealing experience, opinion, behaviour, confusion, delight, or frustration. Think-aloud narration ("Home textiles and rugs. Bedding. Duvets.") is data — it shows the user journey through the interface. Minimum quote length is 5 words (below this, utterances rarely carry enough meaning to stand alone).

The philosophy is that a missed quote is worse than an extra quote. Extra quotes get organised into report sections where they strengthen patterns. Missed quotes are lost data that no downstream stage can recover.

_See also: `docs/design-research-methodology.md` §Quote extraction_

### Quote exclusivity

**Every quote appears in exactly one report section, enforced at three levels.** Level 1: quote type separation — screen-specific quotes go to clustering (Stage 10), general-context quotes go to theming (Stage 11). Level 2: within-cluster deduplication. Level 3: within-theme deduplication. This matches researcher expectations for handoff: each quote appears once, suitable for non-researchers who would be confused by duplicates.

_See also: `bristlenose/stages/CLAUDE.md`_

### Analysis thresholds

**Strict `>` comparisons, not `>=`.** Strong signal requires concentration > 2, moderate > 1.5. The analysis module is pure math — no LLM calls. Using strict inequality avoids edge-case ambiguity at threshold boundaries. Cell keys use `"label|sentiment"` format (pipe in labels is a known limitation, documented but not guarded).

### Backend quality scale: four levels, not three or five

**Four ordinal levels: `excellent` / `good` / `marginal` / `avoid`.** Three (WCAG-style) is too coarse for the editorial gradient researchers want; five (ITU-T MOS for audio) assumes A/B rater comparison, not glance-at-a-glyph reading; six was considered and rejected during the v1.9 design discussion. Four is the empirical sweet spot for ordinal decision buckets the user must act on — GRADE evidence quality and GitHub security advisories both land here. The `marginal` level is verbatim-defined in [design-research-methodology.md](design-research-methodology.md) §Backend quality scale with the user's "65th parallel / Sahel" metaphor — load-bearing wording for what "borderline acceptable" actually means.

_See also: [design-pipeline-view.md](design-pipeline-view.md), [design-research-methodology.md](design-research-methodology.md) §Backend quality scale_

### Default vs recommended: two orthogonal axes

**Backend endorsement splits into `default: bool` (singular) and `recommended: bool` (plural).** Default is necessarily singular because dispatch is singular — there is exactly one cell that runs when `bristlenose run` fires for a stage. Recommended is plural by design — Bristlenose can endorse multiple in-bounds production choices and let researchers pick what fits their constraints. Invariant: `default ⇒ recommended`. Collapsing the axes (the v1.9 first-cut) produced a monolithic feel where the default's authority outshone every other option even when Bristlenose would happily endorse two or three of them. The split is the architectural form of the autonomy commitment in [methodology/consent-gradient.md](methodology/consent-gradient.md) §"Default to professional norms" — multiple cells endorsed, the researcher picks.

_See also: [design-pipeline-view.md](design-pipeline-view.md) §Worked example — default vs recommended_

### Editorial as a source value

**Quality-rating provenance ships an `editorial` value to acknowledge subjectivity honestly.** A `QualityRating.source` of `editorial` means "Bristlenose's subjective opinion, not measured, not benchmarked." All v1.9 cells ship this — explicit honesty until the eval harness ([design-pluggable-llm-routing.md](design-pluggable-llm-routing.md) §3) produces `internal_bench` measurements. The alternative — calling unmeasured judgements `default` or omitting source entirely — would conflate "we measured this" with "we have an opinion," which is exactly the audit-trail confusion the field is designed to prevent. When evidence arrives, the cell's source flips; the rating updates if it needs to.

_See also: [design-pipeline-view.md](design-pipeline-view.md) §Honesty about provenance: `source`_

### Catalogue before resolver

**The read-only Pipeline view shipped before any auto-pick resolver.** [design-stage-backends.md](design-stage-backends.md) §"Recommendation: don't build the resolver, build the evidence" advised against auto-pick logic before there was empirical signal to drive it. The catalogue surface is a slightly different reading of the same recommendation: build the **visible** side that shows researchers what would be picked and how good each option is, defer the **selecting** side until evidence + the `optimise_for` axis exist. Two benefits: researchers stay in control (consistent with [methodology/consent-gradient.md](methodology/consent-gradient.md) §Level 1+ "researchers are adults"), and whatever resolver v2 eventually introduces inherits the catalogue as its knowledge base — no separate spec to maintain.

_See also: [design-pipeline-view.md](design-pipeline-view.md) §Why catalogue before resolver_

### Session-count guard

**If ingest discovers more than 16 sessions, prompt before proceeding.** Prevents accidentally transcribing an entire multi-project directory. The guard applies to all three pipeline methods (`run`, `transcribe-only`, `analyze-only`). `--yes` / `-y` CLI flag bypasses the prompt for scripting and CI.

### Video thumbnail heuristic

**Use the end of the first participant segment within 3 minutes.** Segment boundary means mouth likely closed; face visible before screen sharing typically begins. Fallback: 60 seconds for longer videos, 0.0 for very short ones, grey placeholder for audio-only. File existence is the cache — no manifest tracking needed. Future: manual "set keyframe" override.

### LLM prompt versioning

**Prompts as Markdown files with `## System` and `## User` sections, archived with date-stamped names.** When iterating on a prompt, the old version is archived to `bristlenose/llm/prompts-archive/` with naming convention `prompts_YYYY-MM-DD_description.md`. This keeps history browsable without digging through git commits. Future goal: user-customisable prompts via config.

---

## User interface

### React migration sequencing

**Trivial to heavyweight, unless dependencies force otherwise.** Settings panel (105 lines, self-contained) first, then About panel, then QuotesStore (infrastructure, unblocks toolbar), then Toolbar (first user-facing surface), then Router (the hinge), then Player, Keyboard, JS stripping, full shell, Export. Each step self-contained and shippable. The vanilla JS modules are frozen for feature work, so there was no pressure to migrate everything at once — each step just shrank the vanilla surface.

_See also: `docs/design-react-migration.md`_

### Quote editing

**Single unified mode: click enters edit and crop simultaneously.** No pencil icon, no separate crop toggle, no mode switching. The report is primarily a reading surface; every idle-state affordance (pencil icons, dotted borders, hover outlines) was removed to reduce visual noise. Edit discoverability comes from the `text` cursor on hover and `...` ellipsis on previously cropped quotes.

Design details: caret placed at click position (not select-all, which destroys the quote on accidental keystroke); gold bracket crop handles appear after 250ms delay (lets yellow editing background register first, creating a two-beat sequence: "this is editable" then "you can also trim").

_See also: `docs/design-quote-editing.md`_

### Dark mode: CSS-only

**No JavaScript involved in theme switching.** The CSS `light-dark()` function resolves light and dark values automatically from `color-scheme`. The cascade: OS preference by default, user override via config (`bristlenose.toml`), `data-theme` HTML attribute for forced mode, print always light. No localStorage, no toggle button, no runtime colour calculations.

This was a deliberate choice to avoid the flash-of-wrong-theme problem. CSS-native colour scheme resolution happens before first paint. Browser support is ~87%+ globally (mid-2024 onwards); older browsers get light-only fallback from the plain `:root` values.

_See also: `bristlenose/theme/CLAUDE.md` §Dark mode_

### Dual sidebar layout

**5-column CSS grid on the Quotes tab only: rail, sidebar, center, sidebar, rail.** Left sidebar: table of contents with scroll spy (IntersectionObserver, RAF-throttled). Right sidebar: tag filter with codebook tree and eye toggles for badge hiding. Drag-to-resize with pointer events and snap-close at 120px threshold. Keyboard shortcuts (`[` left, `]` right, `\` both, `Cmd-.` tag sidebar) route-guarded to `/report/quotes`.

The sidebar is active only on the Quotes tab — other tabs have full-width content. This avoids the complexity of a global sidebar that would need to adapt its content per tab.

### Tag autocomplete with codebook

**Grouped suggestions with section headers and codebook colours.** When adding tags to quotes, the autocomplete dropdown groups suggestions by codebook section with colour-coded headers. Hidden-group tags (eye-toggled off in the sidebar) show a grey closed-eye icon in the suggestion list; accepting a hidden-group tag auto-unhides the group so the badge is immediately visible. Case-insensitive dedup guard prevents duplicate tags at the single point of entry (`addTag()`).

_See also: `docs/design-codebook-autocomplete.md`_

### Project creation naming: drag adopts, "+ New Project" prompts

**A folder dropped onto the sidebar becomes a project with the folder's own name and no inline-rename field; only "+ New Project" opens inline rename.** A researcher organises interviews into a deliberately-named folder (hours of conducting, fishing files out of Downloads) — that name is already the one they want, so popping a rename field over a freshly-queued run is a papercut. "+ New Project"'s placeholder ("New Project") is never the intended name, so that path keeps the rename. Loose-file drops adopt the first file's name (defensible — the first interview has a meaningful, unique name; revisit on user feedback). Mirrors the pre-existing analysed-folder adoption path, which already skipped rename for the same reason. (`09f8625`, 18 Jun 2026; `ContentView.createProjectFromURLs`.)

### Speaker identity lives in the transcript's sticky header

**Participant badges carry the name in the sticky header; every segment badge in the body is code-only.** The body used to name a speaker on their first turn only — the one placement guaranteed to scroll away, leaving "who is p2?" unanswerable for the rest of the session. It also cost regularity: the segment badge column is a fixed `2.2rem` track with `justify-self: end` (`templates/transcript.css`), so a named badge overflows leftward into the timecode gutter. That's one ragged row per speaker, and it's the top row — the one that sets the reader's expectation for the whole column.

Moderators and observers stay in the roles line below the header. Their turns are already visually receded, so "who is m1?" is a weaker question, and the header's width is contested by the journey chain, which scrolls horizontally and absorbs whatever the badges don't take. (29 Jul 2026; `TranscriptPage.tsx`.)

### A signal card is a location and a tag group

**Every card answers "what is going on with this tag group, in this place?" — and sentiment is a tag group like any other.** Individual sentiment values (confusion, frustration) are tags *inside* the Sentiment card, not cards of their own. The alternative — sentiment analysed at tag level beside codebooks at group level — is what shipped, and across the five busiest places in a five-codebook trial project it added exactly one card: a duplicate, with no written summary, of something the Sentiment card already said. A card per tag is also something no codebook gets, so the asymmetry had no defence. (13 Sep 2026; `docs/mockups/signals-sidebar-row-layouts.html` §S.)

### Location organises the analysis navigation

**Sections and themes are the top level; places rank by their strongest signal, cards rank within a place.** Strongest-signal-first and by-codebook are useful slices and stay as view-menu options, but neither is the organising principle. The researcher's job is holistic — everything needed to fix Shopping Bag belongs in one place, so the fixes can be considered together. Measured on a five-codebook trial project, grouping by location gives 12 rows and 43 navigable targets against 12 and 12 as shipped. (13 Sep 2026; `docs/mockups/signals-sidebar-row-layouts.html` §U, §T.)

### One card per set of quotes

> **Superseded 20 Sep 2026 by the fold rule** (`96323e58`; `frontend/src/utils/signalDedup.ts`). Three things changed. The loser is **folded, not hidden** — it surfaces as an `alternates` entry on the kept card, which is the distinction the whole rule turns on. The test is **pairwise quote-set Jaccard at `FOLD_THRESHOLD = 0.6`**, or a union-coverage test, whichever fires. And the Sentiment exemption is gone by construction rather than by guard. The measurement below was also the argument against itself: the union-subset walk hid 14 cards and **11 of the 19 it hid matched no single kept card at all**, so "costs no evidence" was true of the quotes and false of the readings. The entry stays because its *premise* — attention is the expensive thing — is why the replacement exists.

**Where several cards point at the same quotes, only the strongest is shown — and the Sentiment card is never hidden.** Attention is the expensive thing: a researcher asked to read the same two quotes under five headings spends it five times for one answer, and the answer they reach the fifth time is the one they reached the first. On a whiteboard you do not duplicate a sticky across five clusters; you put it in the strongest group under the strongest interpretation. Measured over nine trial projects, 74 locations and 106 cards, the rule hides 21 and costs **no evidence at all**, because every quote keeps a card pointing at it — and it is purely a multi-codebook effect, since every single-codebook project already draws exactly one card per location. The Sentiment exemption is an interim guard, not the design: a one-group framework's concentration is structurally 1.00, which handicaps it against every codebook card, and unguarded the rule deletes the Sentiment card in 5 of the 74 locations. (13 Sep 2026; `docs/mockups/signals-sidebar-row-layouts.html` §R; the metric itself is `docs/design-signal-strength.md`.)

### Sections and themes interleave in the analysis navigation

**One run of locations ranked by strongest signal — no Section / Theme sub-headings, and no visual distinction between the two.** The words carry it: a researcher reads "Shopping Bag" against "Homepage content and navigation experience" and knows which is which. The demarcation still exists sharply in the Quotes lens, which is the namespace that owns it, and a signal card's location links straight back into the right half — `anchorPrefix` already resolves to `section-<slug>` or `theme-<slug>` (since 16 Oct 2026 the anchor is the group's id, `section-<id>`, so a renamed section is still found). The Signals lens offers something different and cross-links rather than restating. Measured on the five-codebook trial project, ranked by strength the three themes land at positions 4, 5 and 8 among seven sections, so splitting would override the ordering principle to say what the labels already say. (13 Sep 2026; supersedes the shipped `SignalGroup` sub-headings.)

### Navigation rows wrap, they never truncate

**A signal row in the analysis sidebar gives a long name a second line rather than an ellipsis.** Measured over the 58 named rows that survive de-duplication, a row runs 34 characters at the median once the group chip is beside it, 42 at p90 and 50 at its longest — so against a 28-character line, 90% of rows truncate. The shipped ellipsis is textbook-correct CSS (`flex:1; min-width:0; overflow:hidden`), so the mechanism was never broken; the outcome was. The chip is `flex-shrink:0`, so what a reader got was the words cut and the label kept — "Goal-driven Category Naviga… `Motivation`". An ellipsis that fires on nine rows in ten is a haircut, not an affordance. The cost is height, and de-duplication has already paid it: the busiest trial project drops from 29 rows to 19, and 85% of locations carry a single row. (13 Sep 2026; `docs/mockups/signals-sidebar-row-layouts.html` §V1 for the fitting, §T6b for the content.)

### A nameless signal row shows its group, and nothing else

**A card with no elaborated name appears in the navigation as its group chip alone — clickable, landing on a real card.** No fallback to the location name, no placeholder. Measured after de-duplication across 60 locations in the trial corpus, 38 carry a single named row and 13 a single bare chip, so the bare case is 22% and reads as what it is: a place with one group under it. Two readings died on the data — the shipped fallback repeats the location under a heading that already says it, and the "title plus subordinate tags" shape does not occur at all, because where a place has several rows they are usually all named and the named row is first in only 77% of locations. (13 Sep 2026; elaboration ranks across the whole project while the navigation ranks within a place, so naming is not monotonic down a location's list.)

### A signal's valence is computed but not shown

**Every elaborated card is classified `success`, `gap`, `tension` or `recovery` against the tag's own definition — and none of it reaches the screen.** The construct is sound: it asks whether the quotes satisfy the ideal a tag definition describes or fall short, which is the sense a researcher wants — is this place working or not. The presentation failed. An all-caps coloured chip reading TENSION shouts, reads as a category label, and competes with the score for the top right of the card. The data keeps flowing into `elaboration_caches`, so nothing needs regenerating when a better treatment arrives. (13 Sep 2026; a second, undisplayed valence vocabulary also exists — `classify_flag`'s Win/Problem/Niggle/Success/Surprising, which is sentiment-only and gates nothing. Settle both together.)

### One chip carries the group and the score

**A card's top right is a single chip naming the tag group or sentiment and carrying the score, and that chip is the control that opens the working.** The four-metric block is minimised by default; the text goes on flowing beside it, because the card's top was already two columns. Both card kinds share that one right column — the elaborated card's badge stack and the nameless card's bare metrics block are the same thing now. Measured across a trial project's 24 signals, Agreement takes 3 distinct values and Intensity 4, both clustered at the bottom of their scales, while Signal is close to collinear with Concentration — two of the four metrics are captions, not columns. One number is enough for most readers; the rest is for whoever wants to audit it. (13 Sep 2026; `docs/mockups/signals-sidebar-row-layouts.html` §C, §N.)

---

### The chip never says "Sentiment"

**A sentiment card's chip names one of the seven values, or `Positive` / `Negative` / `Mixed sentiments`, and nothing else.** "Sentiment" is the framework's own name, and naming the framework tells a researcher nothing they did not already know — they can see they are reading sentiment. What they need is *which* one, or, when no single one is honest, which direction. Every other tag group names itself perfectly well, so this is a sentiment-only resolution rather than a general rule. The label rule was fitted to 27 judgements a researcher made on real cards with the chip blanked, and every constant in it carries a MEASURED / STATED / GUESS marker so a guess cannot be promoted to a fact by being used for a while. (20 Sep 2026; `bristlenose/signals/sentiment_label.py`, `docs/design-signal-card.md` §5; `9e9af6fd`.)

### The headline is a finding or it is absent

**A card shows its elaborated finding, a skeleton while one is loading, or no headline at all — never its location.** Falling back to the location looked harmless and was not: the lens fetches twice, so for three to five seconds on first paint *every* card displayed the name of the place it already sat under, which reads as a page of repeated headings rather than as loading. A card with nothing to say should say nothing; the location is already the heading above it. (20 Sep 2026; `frontend/src/islands/SignalsPage.tsx`; `08b4bb93`.)

### Quote selection is editorial, not top-N

**A card shows the strongest quotes that carry its finding, plus one slot held for the dissenting voice, marked as dissent.** Ordering by `(participant, start_seconds)` is a filing order, not an argument: it let a card lead with a quote that supported nothing it claimed, and it buried disagreement below the fold where a researcher would never meet it. Measured over 20 corpus cards, cards showing no supporting quote went 3 → 0 and cards showing dissent went 13 → 16. The held slot is the point — an editor who only quotes agreement is not summarising, they are campaigning. (20 Sep 2026; `frontend/src/utils/quoteSelection.ts`; `96323e58`.)

### Near-duplicate cards fold, they do not disappear

**When two cards rest on substantially the same quotes, the weaker folds into the stronger as a named alternate rather than being deleted.** The two readings are rarely the same reading — they are the same evidence seen through two codebooks — so deleting one destroys an interpretation while claiming only to remove a repeat. Measured: of 19 cards the earlier delete-rule removed, **11 matched no single kept card at all**. Folding keeps the researcher's attention cost down without deciding on their behalf which lens was right. (20 Sep 2026; `frontend/src/utils/signalDedup.ts`; `96323e58`. Supersedes [One card per set of quotes](#one-card-per-set-of-quotes).)

### The score stays a score, with its cost accepted

**The chip shows the composite signal as it is, not as a percentage of what was attainable.** The known cost is real and was chosen rather than overlooked: the attainable ceiling falls as a study grows — 92.9 at three participants against 36.0 at twenty — so a properly-sized study reads as a weaker one than a thin study does. Attainment was the portable alternative and would have fixed exactly that. It was declined because a number a researcher can compare across their own projects is worth more than one that is internally fair and externally meaningless, and because rescaling invites reading the chip as a grade. (20 Sep 2026; `docs/design-signal-card.md` §4; `66d18bc7`.)

## Data and privacy

### Anonymisation boundary

**Speaker codes (p1, p2) are the external boundary; display names are internal team tools.** The HTML report embeds first names in the page source and session table — these help the research team recall who's who. When findings are presented to a wider audience, the speaker codes provide the anonymisation boundary. Exports follow one researcher-wide Anonymise preference, off by default: switched on, every export (HTML report, quotes CSV and XLSX, clips) leaves names out (since 18 Dec 2026, `164f5eb86` "anonymise slices 2-5: every export and agent follows one researcher-wide switch"; the default is `bristlenose/preferences.py:55`; `docs/design-user-preferences.md`). Connected agents always get speaker codes, whatever the switch says (since 19 Dec 2026, `cf90db68e` "anonymise: 0.50.0 agents always get codes…"; `grounding.py:508`). _Corrected 22 Dec 2026: this paragraph said "Export strips names by default", which was not true after 18 Dec._

Moderator and observer names are never stripped — they are part of the research team, not research subjects. Full names and surnames are never shown in the report UI; they exist only in `people.yaml` for the researcher's reference.

_1 Oct 2026: `people.yaml` is retired as the store for names under route C — names, identities and the per-session moderator slot move to the project database, and a legacy file is read once on upgrade (`docs/design-people.md` §C2 and §E decision 1; delivery plan §H H9). Not built yet, so the sentence above still describes what ships. The boundary itself is unchanged: participants anonymised, moderators and observers named._

_See also: `SECURITY.md` §Anonymisation boundary_

### Credential storage

**Native keychain on macOS (Keychain via Security.framework from the desktop app's Swift host; `security` CLI from Python-only CLI distributions) and Linux (Secret Service), with env var fallback.** Keys are never persisted to disk in plaintext by Bristlenose. The `.env` fallback is read-only — Bristlenose reads it if present but does not create or modify it. Priority order for Python settings: env var, `.env`, keychain. On the sandboxed desktop sidecar the Swift host reads Keychain once at process launch and injects `BRISTLENOSE_<PROVIDER>_API_KEY` env vars — Python never touches Keychain there. Keys are validated before storing to catch typos and truncation.

_See also: `docs/design-keychain.md`_

### PII redaction

**Opt-in, with location names deliberately excluded.** When enabled (`--redact-pii`), Microsoft Presidio + spaCy detect and replace personal information in transcripts before LLM analysis. Location names are excluded because redacting them would destroy research data — "Oxford Street IKEA" becomes "[ADDRESS] IKEA", which is useless for understanding user behaviour in physical spaces. An audit trail (`pii_summary.txt`) lists every redaction for review.

_See also: `SECURITY.md` §PII redaction_

### Output inside input folder

**`<folder>/bristlenose-output/` by default.** The researcher's files stay in their folder structure. Override with `--output` for cases where the input directory is read-only. Report filenames include the project name (`bristlenose-{slug}-report.html`) so multiple reports in Downloads are distinguishable.

---

## Developer experience

### Doctor command

**Three modes: explicit `bristlenose doctor`, first-run auto-doctor, and per-command pre-flight.** Seven checks: FFmpeg, transcription backend (faster-whisper/MLX), API keys, network, disk space, local LLM (Ollama), PII redaction (spaCy). Each returns ok, warn, or fail. Fix instructions are install-method-aware — they suggest `brew install` vs `apt-get` vs `curl` based on what's available on the user's system.

The auto-doctor on first run is critical: most users won't run `doctor` unprompted. The per-command pre-flight runs the full setup table on every pipeline invocation so the user always sees their setup context before committing to a long run.

_See also: `docs/design-doctor-and-snap.md`_

### CLI output style

**Cargo/uv-inspired: clean checkmark lines with per-stage timing.** `console.status()` spinner during work, `_print_step()` checkmark when done. Width capped at 80 characters. Minimal colour: green checkmarks, dim timing and stats. No emoji, no boxes, no progress bars (yet — `PipelineEvent` infrastructure exists for future visual UI).

The aesthetic is: the pipeline should feel like a build tool, not an app. Researchers using the CLI are comfortable with terminal output that looks like `cargo build` or `uv pip install`. The warning style uses bold yellow (not red) — yellow means "action needed", red means "something broke right now".

### Time estimation

**Welford's online algorithm with progressive disclosure.** After ingest, the pipeline prints an upfront time estimate (e.g. "~8 min (+/- 2 min)") using running mean and variance per metric. Profiles are keyed by hardware + config combo.

Progressive disclosure prevents nonsensical early estimates: no estimate until n >= 4 runs (insufficient data), point estimate only until n >= 8 (Welford variance with few samples produces absurdly wide ranges — e.g. +/- 16 min on a 14 min estimate with n=2). This means users see increasingly precise estimates as they use the tool more, rather than getting a misleading number on their first run.

_See also: `bristlenose/timing.py`_

## Diagnostics ships English-only, and may not ship at all

**22 Aug 2026 — settled, do not reopen.** The Diagnostics menu's Section 1
(`MenuCommands.swift`:134–149, above the `exposesDebugTools` guard at :151) and
the System Health window it opens (`DoctorReportView.swift`, zero `i18n.t` call
sites) ship on **every channel** and render English in all 21 non-en locales.
That is accepted for TestFlight, and the whole surface is a **trim / reduce /
possibly remove entirely** candidate for the Mac App Store build — so localising
it would be work on a surface that may not ship. Decide its fate first.

**8 Dec 2026 — decided (owner):** off the App Store/TestFlight build, machinery kept
(`898c7ac8f`, `DiagnosticsPreference.isAvailable`). It may come back to the store build
once it is useful to a regular researcher; the English-only ruling above stands for the
`.dmg` meanwhile, and would need revisiting before any return.

This is worth writing down because it looks exactly like a defect and was
surfaced as one. It is a different class from the project's accepted
machine-seeded-pending-native-review standard: these strings were **never
enrolled in English**, so `check-locales.py` and
`test_pipeline_diagnostic_locale_keys.py` were green throughout — the blind spot
root `CLAUDE.md` §i18n documents, and the recurrence
`docs/design-cloud-import.md`:1320 predicted after the Accounts pane. Being
invisible to the gates is why it is worth recording; the adjudication is why it
should not be raised again.

_See also: `docs/design-diagnostics-menu.md` (the audience tiers), `TODO.md`
(the 18 Aug Settings ▸ General item, which carries the re-runnable checks)_

## Destructive confirmations: Cancel is never the default

**Decided 22 Aug 2026**, after the Re-analyse sheet shipped doing the opposite
and a render made it visible. Applies to every confirmation in the Mac app, not
just that one — recorded here rather than only in
`design-analysis-lifecycle.md` §7 because the next confirmation someone builds
will not be an analysis one.

Three rules, from the HIG's *Alerts* guidance (its default/Cancel section was
revised 2 Feb 2024):

1. **Don't make Cancel the default button.** If the worry is people pressing
   Return without reading, Apple's answer is to give *no* button the default —
   not to move the default onto Cancel.
2. **The default button goes on the trailing side.** Cancel sits leading.
3. ~~**The destructive style is for actions people did _not_ deliberately
   choose.**~~ **Overturned 18 Dec 2026 (owner).** Apple's own apps on Tahoe
   draw a chosen deletion red: Calendar's "Delete Only This Event" is a solid
   red default button, TextEdit's Delete in its keep-or-delete sheet is pale red
   beside a blue Save. So a button that deletes the researcher's work is red,
   whether or not they chose it, and when the delete is what the sheet is about
   it is also the default, so Return does it and the red says so. In a custom
   sheet the role alone isn't relied on: ask for the fill
   (`role: .destructive`, `.keyboardShortcut(.defaultAction)`,
   `.buttonStyle(.borderedProminent)`, `.tint(.red)`), as `DeleteSessionSheet`
   does. Revisited the same day: Re-analyse is red when its list counts a loss
   or the count could not be taken, and the blue default when it only warns
   about cost (decision #314), the order and keys unchanged; Accounts ▸
   Disconnect stays blue, because it removes only Bristlenose's saved sign-in
   and nothing of the researcher's work.

The Re-analyse sheet broke all three, and all three followed from breaking the
first — `.keyboardShortcut(.defaultAction)` sat on Cancel, so the accent fill
landed on the escape hatch, to the *left* of a red-labelled destructive button.
Fixed in `ReAnalyseConfirmSheet.swift`.

**Two confirmations already conformed and are the pattern to copy:**
`ContentView.swift`'s Locate-error alert (default on the action) and
`AccountsSettingsView.swift`'s Disconnect (destructive role omitted; since
18 Dec 2026 the reason is that nothing of the researcher's is lost). Both are native
`.alert`s, so AppKit places their buttons. The Re-analyse sheet hand-rolls its
row — which is how it drifted out of a convention it never opted into, and is
the tell to watch for in any future custom sheet.

**Nothing mechanical catches a breach of this.** Both arms typecheck, the suite
stays green, and the sheet had a comment confidently explaining the wrong
choice. It was found by rendering the sheet and looking at it.

_See also: `docs/design-analysis-lifecycle.md` §7,
`docs/mockups/reanalyse-sheet-pixels.html` (before/after)_

## A confirmation is for a real loss — and "nothing to lose" must be complete

**Decided 3 Sep 2026** (`477050c2`, `23ab6a36`), from a user instruction given
twice in one session: *"no confirm needed if deleting a group with no tags"*,
then *"same for deleting a tag with no quotes"*. Sibling to the section above —
that one is *how* a confirmation is built, this is *whether* it is shown at all.

**The rule.** A destructive confirmation fires only when the action destroys
something. Deleting an empty codebook group, or a tag nothing points at, goes
straight through: a dialog taxes every delete to catch the rare misfire, and one
that names no loss is pure friction. Same principle as the sidebar's
absence-is-information — chrome for the exception, nothing for the norm.

**One recorded exception (12 Nov 2026, decision #314).** The Mac's Re-analyse sheet
asks even when nothing is counted, because the re-run spends transcription and
model time: there the trigger is cost, not loss, and the sheet draws no list over
an empty count. `run --clean` keeps the rule above and stays silent on a real zero
(`design-analysis-lifecycle.md` §6.1).

**The corollary, which is where it actually goes wrong.** The predicate deciding
"nothing to lose" must enumerate *every* kind of loss. The tag gate read
`tag.count`, which counts **accepted** quotes only; a tag with no accepted quotes
and twelve pending AutoCode proposals was on twelve quotes the researcher had not
ruled on, and deleted them silently. The field is called `count`, the rule is
about "quotes", and the two are not the same set — nothing in the name says so. _A second case, 12 Nov
2026:_ the Re-analyse count missed four kinds of loss until N131 (hidden quotes,
transcript edits, speaker choices, removed badges), and over-counted another, taking
names the pipeline had filled in itself for the researcher's renames until N130.

**Why nothing was red.** The suite pinned the rule *as written* — a test named
"deletes a zero-count tag with no confirmation at all" passes whether or not
zero-count means zero-loss — so the incomplete predicate was green from the day it
shipped. The inverse failure is the expensive one: an unearned dialog is
friction, a skipped one destroys work with no warning and no undo.

**And the dialog grows with the gate.** Where two independent counts can each be
zero, each gets its own sentence; neither may stand in for the other, or a
pending-only delete renders a confirmation naming no reason.

_Implemented in `frontend/src/components/CodebookAuthoring.tsx`
(`handleRequestDeleteGroup`, `handleRequestDeleteTag`, `deleteTagBody`); pinned by
`frontend/src/islands/CodebookAuthoringParity.test.tsx`_

## Codebook group names are unique — numbered on create, refused on rename

**Decided 31 Aug 2026** (`824b78ab`), after the manual codebook let every
unrenamed group land as another "New group". Two different behaviours for the
two ways a clash can happen, both the user's explicit call:

1. **Creation auto-numbers.** A new group takes the first free name — "New
   group", then "New group 2", "New group 3" — read from the *current* names,
   so renaming the first frees the plain name again. No dialog: the user didn't
   type anything, so there is nothing to hand back.
2. **Rename is refused, Finder-style.** Committing a name another group already
   holds writes nothing, shows a single-OK dialog ("The name "X" is already
   taken. Please choose another name."), and the title snaps back — the display
   always renders the stored name, so the revert is free. Not auto-suffixed:
   silently changing a name the user deliberately typed is worse than telling
   them. OK-only because there is no choice to make — Cancel would be a second
   way to say the one thing OK says (`ConfirmDialog` grew `hideCancel` for
   this).

"Uncategorised" counts as a clash on purpose: the server looks the floor group
up *by that name* (`_get_or_create_uncategorised` in `routes/codebook.py`), so
a group renamed to it would be adopted as the floor. The check lives in
`useCodebookAuthoring` — the single write path — and the parity tests pin the
POST/PATCH payloads, not just that a call happened.

_See also: `frontend/src/hooks/useCodebookAuthoring.ts`,
`frontend/src/islands/CodebookAuthoringParity.test.tsx`_

## Temperature is not a control we ship

**Decided 3 Sep 2026.** The Settings ▸ AI temperature slider is removed
(`fe145d32`). The parameter survives as a tuned default of 0.1, still sent to
ChatGPT, Azure OpenAI, Gemini and Ollama, and to Claude on the models that
accept it. Only the dial goes; nobody's analysis changes.

Four things had to be true at once, and were:

1. **The label was unexplained jargon**, in 21 languages — "Low = focused, high
   = creative" against a glossary rule that says no jargon without inline
   explanation. ja and ko never translated the word at all.
2. **It bought no determinism.** The Jul 2026 quote-stability validation ran
   *at* 0.1 and still measured a ~9% genuinely-fragile quote tail and theme
   membership ARI of 0.43 (`design-incremental-analysis.md` §Validation). The
   stability that exists comes from the position-overlap matcher and the union
   merge rule, not the sampler. Anthropic says the same thing from the other
   side: `temperature = 0` "never guaranteed identical outputs on prior
   models."
3. **The vendor path is removal.** Sampling parameters are rejected with a 400
   on every Claude model after 4.6. One of the three the picker offers
   (`claude-opus-4-8`) failed on every call until `bb9e201d`.
4. **The house rule.** Tune defaults, don't expose threshold UIs — make the
   screen good rather than making the user tune it.

**`output_config.effort` is not the successor, and must not be relabelled into
the slider's slot.** It is a reasoning-depth and token-spend control (five
stops, default `high`), not a sampling control. "Low = focused" is wrong about
it in both directions: `low` is shallower and cheaper, not more precise, and
Anthropic's own advice to callers who used temperature for determinism is
`effort: "low"` — the stop that caption would sell as the careless end. A
five-stop control wearing this label would be a subtler lie than the one being
removed. If effort is adopted, adopt it at a tuned default, unexposed, after a
measured pass against the stability corpus. Considered and rejected alongside:
a disabled-with-explanation slider on Claude (spends i18n budget explaining a
control nobody asked for) and a single abstract dial mapped per provider (the
two quantities are orthogonal, so one position would mean two different things).

**Sampling capability is per-model, not per-provider.** `client.py`'s
`_ANTHROPIC_ACCEPTS_SAMPLING` is a *sunset list* — it only ever shrinks, so
unknown models fail closed (parameter dropped, call succeeds at the API
default) rather than open. When it empties, delete it and the kwarg.

**The env var survives deliberately.** `BRISTLENOSE_LLM_TEMPERATURE` still
resolves through pydantic-settings, so CLI and CI keep the escape hatch and its
config-reference row stays accurate — the same shape as `BRISTLENOSE_LOCAL_URL`,
whose GUI field was hardwired while the override remained. Deleting
documentation for a still-working env var makes it undocumented, not removed.

_See also: `bristlenose/llm/client.py` (`_ANTHROPIC_ACCEPTS_SAMPLING`),
`tests/test_llm_sampling_params.py`, `docs/dependency-premortem-log.md` Entry 6._

## The content-nav tint stays; the native sidebar material is not a target

Decided 20 Sep 2026, in the app, after the white gutter beside the content-nav
panel was removed (`5851bbb6`). The panel keeps `--bn-colour-inspector-bg` as it
is. We do not try to make it match the macOS sidebar beside it, by colour or by
painting the material natively behind the transparent webview.

Reason: the native sidebar is a material, not a colour — it blends the wallpaper
behind the window and changes with active state, accessibility settings and
each release (Sequoia flat, Tahoe inset plateau, 27 edge-anchored with
refraction), so any token value is right for one wallpaper on one release.
Painting the real material under the panel is possible (one bridge message, a
few dozen lines of Swift) but two sidebar-material columns side by side is not
an Apple idiom, and on Tahoe it would be the same material in the wrong shape.
Apple's own three-column apps — Mail's message list, Notes' note list, Finder's
column view — give the second column a content-level surface with a divider,
not sidebar material. What made ours look wrong was never the colour difference
but the white strip that turned a deliberate boundary into a failed join.

Revisit trigger: the navigator moving into the split view as a native content
column (the sidebar→AppKit direction), at which point Apple styles it per release
and the question dissolves. Until then, a second column that is visibly a
different surface, joined by an honest keyline, is the platform grain.

_See also: `docs/mockups/sidebar-seam-window-edge.html` (status banner),
`bristlenose/theme/CLAUDE.md` § Cross-seam alignment, TODO.md § Ideas (the
two CSS defects, both closed 20 Sep 2026)._

## The window is the only thing that moves the projects column

Decided 20 Sep 2026 (`5bdabf8d`). Native owns one fact, the window width, and
one decision, the projects column: it collapses on window shrink when the
report would fall below the width its open panels need, and comes back on
growth — the Mail behaviour, done explicitly rather than by declaring a
detail-column minimum (which `NSSplitView` honours by overflowing the window; see
`desktop/CLAUDE.md` § Gotchas). The projects column itself declares 200–300,
which a 700-pt window always holds, and the rule ignores any split narrower
than that window (a mount reading, 25 Sep 2026).

The split view stays SwiftUI's `NavigationSplitView` (decided 25 Sep 2026, four
sessions agreeing): every defect that reached a measurement was either a
measurement defect in our code or a platform behaviour we had not modelled
(the column's width is restored from AppKit's autosave, not its ideal), and
nothing measured needed `NSSplitViewController`. Moving to it is on the shelf,
not rejected: it is the last rung of the ladder in
`docs/sidebar-column-diagnosis.md` § Session 4, and it comes off the shelf only if
the unreproduced symptoms there recur with a named ingredient. A panel opening, a lens change and the column
toggling are **not** triggers: the web copes with the width it is given, with
the panel just opened exempt so a press never opens nothing. If even that leaves
the centre under its floor, the centre squeezes visibly rather than refusing
invisibly.

**Order changed 15 Oct 2026** (owner, from `docs/mockups/fit-cascade-lab.html`):
what the reader did not choose goes first. In the browser: the tab bar condenses,
then its icon tabs move into the report header, then the minimap hides, then
Contents closes, then Tags; the tabs wrap only after that. The centre's floor
there is the tab bar's one-row width when that is wider than a quote card,
measured by the bar itself (it moves with the language and the lenses). On the
Mac, which draws no tab bar, the minimap goes first, then the projects column
folds, then Contents, then Tags. Native tells the web when it folds the column
(`setProjectsColumnFolded`), and the minimap counts as taken while the fold
holds, so the detail growing by the column's width does not bring it back. (For
the first few hours of 15 Oct the column folded first, because the web could not
see the fold.) The cascade takes
the shortest run of steps that fits, so it is one-way. Until that day the grid's
own fit omitted the exemption, so it had never shown on screen. Was: Contents,
then Tags, then the minimap.

Overlay (rail hover-peek) is a browser idiom and stays browser-only; it was
considered for the Mac and rejected as not sitting with a native sidebar. The
timecode does not reflow above the quote text at narrow widths: the transcript
margin's version of that is tolerated, not wanted more of. Spec and
measurements: `docs/design-sidebar-playground.md` § Fit to width.

## A bulk star is decided by the selection, not by the card you clicked

_22 Sep 2026 (`87de20d7`)._

Star and unstar over a selection take their direction from
`starActionIsUnstar` in `QuotesContext`: the action **unstars only when the
whole target set is already starred**, so a mixed selection stars. That is the
macOS idiom — Mail's Mark as Read on a mixed selection marks all read — and it
is the rule the native Quotes menu has always rendered its Star/Unstar label
from, because `AppLayout` pushes that value over the bridge.

**What changed, and why it could look like a regression.** Clicking the star on
an already-starred card inside a mixed selection now stars every selected quote
rather than unstarring them. Before, the clicked card's own toggle intent was
the direction, and the `s` key used a third rule again — it followed the
*focused* quote's state whenever focus sat inside the selection. So selecting
one starred and one unstarred quote with focus on the starred one showed a menu
saying "Star" and unstarred both.

Three surfaces, three rules, and one of them was a label making a promise the
other two did not keep. The label was correct; the actions were changed to match
it. A future pass that restores "the card you clicked decides" would reintroduce
the divergence — it is pinned by `QuoteGroupBulkActions.test.tsx`, whose click
case reddens on exactly that mutation and reddened nothing at all before the fix.

## A renamed section or theme shows its new name everywhere; anchors key on the id

_16 Oct 2026 (owner's rule; `9e9f585a`)._

When a researcher renames a section or theme, every lens and every output shows
the new name: the transcript margin, both journeys, the Dashboard, Signals, the
chat lens, MCP agents and the CSV/XLS/Miro exports. The pipeline's name stays on
the row, for reset-to-original and the "edited" indicator, and is never what the
researcher sees once they have renamed it. One resolution serves all of them,
`bristlenose/server/heading_names.py`. A second one is how the gap opened: the
Quotes lens resolved renames and nothing else did.

**Anchors are the id, not a slug of the name.** `section-<cluster_id>` and
`theme-<theme_id>`, built by `groupAnchor` on the web and `section_anchor` on
the server. A slug moved every time a researcher renamed the group, so any link
built from the other name missed it (Signals and Dashboard links did). It also
gave two groups with the same name one anchor. The cost was paid once at the
change: a saved `#section-<slug>` link, and the Mac's stored reading position,
land at the top the first time.

**Not settled:** Signals still key cards, matrix rows and the elaboration cache
by the shown name, so two groups renamed to one name merge into one row, as
identical pipeline names always did. Keying Signals by id is the deeper fix and
an owner call. A rename also re-elaborates that location's cards on the next
visit (one paid call), with the new name in the prompt.

## In the Mac app, a web control's pulldown is a native menu

_18 Oct 2026 (owner: alignment B, sentence case accepted; `bd3698ea`, `7435256f`)._

The transcript timeline's split control stays drawn by the web, next to the
slot it changes; only its pulldown goes native. In the Mac app the caret posts
`timeline-menu` with the state, the control's rect and every string already
localised, and native pops an NSMenu, as WebKit itself does for a `<select>`.
Picks come back as the View menu's own actions, so the web keeps every rule
about what a pick means. Moving the whole control into the toolbar was
rejected: it would sit away from the slot it changes, and the menu bar already
carries View ▸ Show/Hide Session Timeline and Timeline Detail.

**The menu hangs from the control's right edge, not its left.** A Mac pull-down
normally opens left-aligned under its button, but this control sits at the
window's trailing edge, and a left-aligned menu would hang outside the window
and over the tag sidebar. **The words are the web's**, sentence case, so the
menu needs no keys of its own; the section header is the web's "Timeline
detail", not the menu bar's "Timeline Detail".

**Not settled:** the menu opens on the web click's mouse-up, where a native
pull-down opens on mouse-down; and picks toggle against the state at the click
rather than setting it. Both are in TODO.md (18 Oct) for the owner.
Mockup: `docs/mockups/transcript-timeline-native-menu.html`.

## In the Mac app, dialogs are native where they can be; the codebook's stay web for now

_18 Dec 2026 (owner: "leave those web (for the moment)")._

**A dialog Bristlenose raises in the Mac app is a SwiftUI sheet when it can be, and the page
asks for it through the bridge.** The Re-analyse confirmation (`ReAnalyseConfirmSheet.swift`) is the
sibling, and Delete Session is built the same way (18 Dec 2026) (`docs/design-delete-session.md` §Surfaces):
native sheets get SF Symbols, the system's buttons and keyboard handling for free. The report's
right-click menu is already native (`ReportContextMenu.swift`), and so are Export Report, Send to
Miro, Send to FigJam and Send Feedback (`MiroSheet`, `FigJamSheet`, `FeedbackSheet`, opened from
`ContentView.swift`; checked 18 Dec 2026: the web toolbar that opens the web panels is not drawn in
the app, and no Swift sends the page's `sendToMiro` bridge action, whose comment says it does).

**For the moment these stay drawn by the web inside the app:** the codebook's confirmations
(delete tag, delete group, merge, name taken: `ConfirmDialog` in `CodebookAuthoring.tsx`), the
codebook uninstall sheet (`CodebookV2UninstallSheet.tsx`) and the AutoCode review
(`ThresholdReviewModal.tsx`). Revisit when the codebook surfaces are next worked on; not before.

## The Display control: one reading width, Focus Mode persists, Break on (4 Nov 2026)

Owner decisions from building the quotes Display control
(`docs/design-display-preferences.md`; commits `cfe9697c3` and after).

- **One reading width, not one per lens.** Quotes' Single column and the Signals
  card stack take Discussion's `--bn-max-width` (52rem); a 44rem token of its own
  was dropped. Columns, Sessions and Codebook stay fluid. Full width was weighed
  (the reader who picks Single column wants long lines) and not chosen. Reason: the
  product already had one reading cap and a second one is how the lenses drift.
- **Single column never switches `display`.** It sets only the track, so a
  masonry container stays masonry with one lane; switching grid-lanes to grid over
  laid-out `content-visibility: auto` cards left their contents unpainted in the
  Mac app.
- **Break long paragraphs defaults ON**, and the choice is saved. A follow-up the
  owner asked for (100days) moves it to Settings and applies it on every surface.
- **Focus Mode persists** (`bn-focus-mode`, mirrored), reversing the earlier
  "boots off" rule in `design-focus-mode.md`.
- **The Uncategorised floor follows Display fully; a search highlight does not
  span a block break** (owner: unlikely to matter).
- **Break and Focus Mode are plain tick rows** with a tick on the left; icons are
  for Layout and Density only, and Density's are a small A and a big A (people read
  it as text size), with the three words written under the Mac slider.
- **The toolbar's "Display" and Settings' "Display" differ in nine locales, and
  that is correct:** Apple's word for how content looks is *View*, never *Display*
  (the monitor). Whether English should also say View/View Options is open.
