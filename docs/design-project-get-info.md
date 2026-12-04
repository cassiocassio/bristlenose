# Project Get Info: build plan

**Status: v1 built, uncommitted review pending (4 Dec 2026).** The spec is the mockup,
[`mockups/project-get-info.html`](mockups/project-get-info.html): frames 4a–4e
(three tabs, the window) and section 6 (run states). Where this plan and the
mockup disagree, the mockup is the spec and this plan is wrong.

## What it is

Get Info for a study: ⌘I, or **Get Info** in the sidebar row's context menu,
opens a popover beside the row (arrow on its left, `preferredEdge: .maxX`). Drag
it by its background and it detaches into its own window, titled "{name} Info".
The study's header (icon, name, facts line, state line) sits above a standard
tab view with three tabs:

- **Project**: Where (path control), Analysis, History, Files, Agents.
- **Usage**: per-stage model, tokens and estimated cost for the newest run;
  "After the run" (Signals, AutoCode, Screens); Total; the list-price footnote
  and a link to the provider's billing page.
- **Performance**: three figures (Analysed in, Recordings, Faster than real
  time) and a timeline of the run's stages.

**Show in Finder** sits under the tab box, on every tab.

## Owner decisions this plan builds on (2–4 Dec 2026)

1. Three tabs; Usage is cost, Performance is time (the combined tab, 5a, was set aside).
2. Header first, then a standard tab view (`NSTabView` look, SwiftUI `TabView`).
3. A popover that detaches into a window (`NSPopover` detaching, as Calendar's
   event popovers). One window per study; it stays on its study, not the selection.
4. Only the detached window resizes, and only on the Project tab (the Files list
   takes the height). The popover opens at the default height (up to eight
   recordings). Zoom (green) on the Project tab fits every file.
5. Every tab describes the **newest attempt**, as the sidebar row does. When a
   Re-analyse finished nothing and the old report is back, Project ▸ Analysis
   adds "Report: from {date}" (only then). A Previous/Latest toggle in the main
   window is future work (backlog, 4 Dec).
6. Space, not rules, between the Project tab's sections.
7. The run-length wording is "Analysed in" everywhere.
8. Stage name `desktop.chrome.stage.discussion` becomes "Discussion guide"
   everywhere it shows (sidebar progress row included).

## Principle: read the project's files, no new serve endpoints

Get Info opens from any sidebar row, and a project's serve is usually running
only for the open study. So Swift reads the project's own files and database
directly, as the sidebar already does: `EventLogReader` reads
`pipeline-events.jsonl`; `SourceFilesReader` and `CurationCountsReader` open
`bristlenose.db` read-only. Reads happen off the main actor when Get Info opens
and when the project's pipeline state changes; nothing polls.

## Data, field by field

| Shown | Source | Status |
|---|---|---|
| Header facts (sessions, participants, length) | DB `sessions`, `persons`/`session_speakers` | Swift: extend the `SourceFilesReader` pattern |
| State line + glyph | `ProjectSubtitle` / `SidebarSubtitleText`, `MessageKind` | Exists: reuse the row's resolved words and glyph |
| Where | the project's folder URL | Swift: path items view (below) |
| Analysed, Analysed in | the newest run's `run_started` and terminus events | Swift: `EventLogReader` extension |
| Tokens / Estimated cost | terminus event `input_tokens`, `output_tokens`, `cost_usd_estimate`, per `AnalysisUsageDisplay` | Exists in the event; row hidden when the setting is Off. Also Usage's Analysis subtotal: the call log is trimmed to 1000 rows at each terminus and can be switched off (`BRISTLENOSE_LLM_TELEMETRY=0`), so the rows may not sum to it; when no rows exist Usage says so |
| LLM Model | `llm-calls.jsonl`, `gen_ai.request.model` for the newest `run_id` | Swift: new `LLMCallsReader` |
| History: Interviews | DB `sessions.session_date` range | Swift SQL |
| History: Added, Last opened | `projects.json` `createdAt`, `lastOpened` | Exists |
| History: Edited | newest of `quote_edits.edited_at`, `heading_edits.edited_at`, `quote_states.hidden_at`/`starred_at`, `quote_tags.created_at`, `deleted_badges.deleted_at`, `hidden_tag_groups.hidden_at` | Swift SQL; hidden when the WAL cannot be vouched (`CurationCountsReader.walVouch`), since `immutable=1` cannot see an uncheckpointed edit |
| History: Runs | `run_started` + terminus pairs in `pipeline-events.jsonl` | Swift: `EventLogReader` extension |
| Recordings + lengths | DB `source_files` (`path`, `duration_seconds`, `file_type`) | Swift SQL |
| Not used, with reasons | terminus `summary` (`PipelineSummary`, `SessionFailure` with `Cause.reason`) | Exists; reasons are shipped strings |
| Left alone | `StageOutcome.leftAlone` (a count; names are only in the log) | v1 shows the count; names need Python (v2) |
| Agents checkbox, Last asked | `Project.agentAccess`; `ServeFleet.lastAgentCallAt` (memory only) | Exists; persisting Last asked is v2 |
| Usage per stage | `llm-calls.jsonl` grouped by `stage` for the newest `run_id` | Swift: `LLMCallsReader`, stage map below |
| After the run | `llm-calls.jsonl` serve stages since the newest run started (their own run ids): Signals (`serve_signal_elaboration`), AutoCode (`serve_autocode`, `serve_autocode_reapply`), Ask (`serve_chat_lens`, `_support`), Codebook builder (`serve_codebook_synthesize`, `_candidates`) | Swift; one AutoCode row in v1 (per-codebook needs Python, v2). No Screens row: Screens spends no tokens and its time is memory-only |
| Billing link | `LLMProvider.links.billing` (else `.console`) | Exists |
| Timeline | `run_progress` events of the newest run | Swift: port `run_inspector.reconstruct_stages` |
| Speed figure | recordings' total length ÷ run length | Swift |

**Stage map** (call-log `stage` → shipped label key): `s05b_identify_speakers` →
speakers; `s08_topic_segmentation` → topics; `s09_quote_extraction` → quotes;
`s10_quote_clustering` + `s11_thematic_grouping` → cluster ("Grouping themes");
`s11b_discussion` + `s11c_discussion_classify` → discussion; anything else
counts in the total under its raw id only in Debug builds and is folded into
the Analysis subtotal in Release (never a dropped cost).

## Python changes

- **v1:** `output_backup._APPEND_ONLY` gains `.bristlenose/llm-calls.jsonl`, so
  a Re-analyse that finished nothing keeps the failed attempt's per-call record
  when the old report is put back (today only the events and the log are kept).
  Test beside the existing restore tests.
- **v2 (live states):** session-start marks (which recordings are in work);
  left-alone file names and reasons in the ingest outcome; `framework_id` on
  AutoCode call records; optionally a seconds form of `duration_human`.

## Swift structure (v1)

- `ProjectInfo.swift`: the plain value the view draws (no I/O), and
  `ProjectInfoReader`, which assembles it from the readers below. Pure functions
  where possible, so tests feed fixture files.
- `LLMCallsReader.swift`: bounded read of `llm-calls.jsonl`; per-stage sums for
  a run id; the top model; post-run rows since a date.
- `RunTimeline.swift`: stage spans from `run_progress` events (port of
  `reconstruct_stages`), plus the run list.
- `ProjectInfoDB.swift`: the read-only SQL (sessions, source files, edit times),
  same open/close discipline as `SourceFilesReader`.
- `GetInfoView.swift`: SwiftUI header + `TabView` + the three panes, Swift
  Charts for the timeline, `ViewThatFits` for the path's collapse steps.
- `GetInfoPresenter.swift`: the `NSPopover` (transient, `.maxX`, detachable),
  `detachableWindow(for:)` returning our own titled window, the per-study window
  registry, per-tab size limits and zoom.
- Entry points: a **Get Info** item leading the housekeeping group of the
  project context menu (`ProjectSidebarOutline.buildProjectMenu`), and
  Project ▸ Get Info ⌘I, beside Show in Finder (the menu that already acts on
  the selected study; Finder keeps it in File).

## AppKit checks (done 4 Dec 2026, a throwaway harness)

- A SwiftUI `TabView` with `.fixedSize()` in a popover sizes to the selected
  tab (330×454, 410×204, 550×274 pt measured).
- A `.maxX` popover **re-centres vertically** on its arrow when its height
  changes (window top moved 752 → 627 pt). So the popover keeps one height:
  the Project pane's, measured, as every tab's minimum. Width still follows
  the tab. The detached window keeps its top edge and resizes per tab.
- Detaching (custom `detachableWindow(for:)`): AppKit does not move the content
  controller, so the window gets its own hosting controller drawing the same
  `GetInfoModel` (the tab survives). Still to confirm by hand: a drag from the
  header starts the detach (the tab view, list and chart take their own drags).

## Review folded in (Fable, 4 Dec 2026)

Stale WAL reads (Edited gated by the WAL vouch), Edited's missing tables, the
serve stages the first stage map dropped, the terminus as the Analysis
subtotal, the timeline needing `elapsed_seconds` and a bounded scan that skips
stage-less progress lines, one popover height, privacy rules (below), and the
stage rename in all 21 locales. Run lengths ("9 min 24 s") use Foundation's
localised `Duration` units: a Swift-only display, so not a shared format.
Known limit: on a first run, topics and quotes run inside the transcribe span
(`readable_chain.py` emits no progress there), so those bars under-read.

## Privacy

File names, paths and run ids stay in the view; nothing logs them (`MARK: PII`
in `GetInfoReaders.swift`). `llm-calls.jsonl` is read for sums only (stage,
model, tokens, cost). Fixtures are synthetic. The window is not restorable.

## Strings

New `desktop.getInfo.*` keys (59, including the column header "Est. cost") in all 21 full locales, plus two zh-Hant-HK overrides where Finder differs, (tab names, section heads,
labels, column heads, figures' captions, the footnote, the billing link, the
window title). Reuse shipped keys wherever the mockup does (state words, stage
names, "Show in Finder", "Choose Icon…", "Last asked", "Never", reasons).

## Tests

- Swift Testing: `LLMCallsReader` (fixture lines; unknown stage; run-id
  filter; bounded read), `RunTimeline` (fixture events from the Talismanic run →
  expected spans), `ProjectInfoDB` (a fixture DB built in the test), the stage
  map's coverage of every stage id the Python writes (a contract fixture under
  `tests/fixtures/`, read by pytest too).
- pytest: the restore keeps `llm-calls.jsonl`.

## Phases

0. AppKit checks inside the build: popover re-centring on a height change;
   detaching; the tab view in a resizing popover. Each fallback is written
   next to the code it affects.
1. Window + Project tab. 2. Usage. 3. Performance. 4. Failed / partial / stopped.
5. (v2) Live running states, after the Python additions.

## Not in v1

Owed from the Mac review (4 Dec): the state line opening the same diagnostics
popover as the row's glyph; "Last asked" in relative words ("2 hours ago").

Live counting during a run (the window refreshes on state change, not per
call); shimmer on recordings in work; skipped-file animation; per-codebook
AutoCode rows; left-alone names; persisted Last asked; the clock-step axis's
live rescale (v1 draws a finished or ended run on the fitted step).
