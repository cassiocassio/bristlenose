---
status: current
last-trued: 2026-12-22
trued-against: HEAD@main on 2026-12-22
---

> **Trued 15 Nov 2026 (the Re-analyse confirmation).** Decision #314 (12 Nov) made the Mac sheet always ask and counted
> only confirmed names; N131 widened the count to nine kinds. The flow in §3.3, the two menu rows in §4, §6.1 and §7 still
> described the earlier rule (silence at zero, five counts, `rmtree`); each now carries a dated note or the corrected
> fact, with the original wording kept where it is history. `run --clean`'s own rule is set down in §6.1.

> **Trued 15 Nov 2026 (row words only).** The sidebar row now names the cause of a failure
> (`f319cedb1`, `6c19cf072`). The three passages below that quoted the row ("Partial completion",
> "Run failed", the stranded state) carry dated notes; their original wording is kept. What each
> surface says, and why, is in `design-pipeline-diagnostic-popover.md` §"Registers and the
> reading ladder".

> **Trued 27 Aug 2026.** The affordance inventory below named *the sheet* as the
> Analyse surface in three rows, and recorded the `+N unanalysed` delta as
> unreachable on the shipped sidebar. Both were true on 21 Aug. §6.2's amendment
> already stated the new position, so the table had come to contradict its own
> document — the summary and the sections having different readers is exactly how
> that happens. Rows corrected; the amendment is the authority.


## Changelog

- _2026-12-22_ — trued against 0.50.1: the Re-analyse confirm is red when work would be lost or can't be counted (§7, `583fe657f`); Delete Session (18 Dec, `87c404761`) added beside the three verbs, to the route table and to §5 as the explicit way to remove one session.
- _2026-11-12_ — decision #314 (N130, owner): **the sheet counts only what a researcher did, and asks even when that is nothing.** (1) A name counts as a rename only when a slot of that person is `confirmed` (typed, picked or accepted; the pipeline writes only `proposed`), and either name field counts, since the report's rename box sends `short_name` alone for a participant. A Zoom or Teams study nobody touched counts zero names, because a re-run reads the same labels. `curation_counts.py` and `CurationCountsReader.swift` hold the one query, and a test compares the two. (2) **Reverses decision #1's "a real zero proceeds":** with nothing counted the Mac sheet still asks, because a re-analysis spends transcription and model time, but draws no "Your work … will be discarded:" over an empty list (`ReAnalyseDecision` has no `.proceed`; mockup C of `docs/mockups/reanalyse-nothing-to-lose.html`). The §3.3 flow's "no modal" branch and §6.1's "silence when there is nothing to lose" were the earlier ruling (both now carry dated notes). It also supersedes the 21 Oct clause below that a missing database file, or a table an older schema lacks, "is still a real zero and runs unasked": on the Mac that now asks. `run --clean` is unchanged: a real zero still proceeds, on purpose (owner, 12 Nov 2026: "the cli people get a bit less handholding"; §6.1). Not counted, by accepted gap: a name typed before 4 Oct 2026 (migration 012 read every earlier name as a proposal) and a name hand-typed into `people.yaml` (the owner: nobody edits it by hand any more).
- _2026-11-06_ — owner ruling: **a file in a format we never offered is left alone, not refused.** Talismanic read "Partial completion" because ~30 scripts, logs and data files each counted as an ingest refusal (`unsupported_format`). Only a format we say we read (audio, video, `.srt`, `.vtt`, `.docx`) can fail, and it fails with a reason from the stage that opened it. Unoffered extensions (`.py`, `.txt`, `.md`, `.pdf`, `.xlsx`, an unlisted media extension such as `.opus`) are counted on `summary.ingest.left_alone`, named only in the log, never in `attempted` or `failed`, and never change the outcome. §5.1 outcome 3 therefore covers refusals of *offered* formats only; the two §5.2 rows below say what changed. `analyze` is unchanged: a `.txt` there is a format it offers, so an untimed one is still refused by name. Mockup: `docs/mockups/ingest-unreadable-files-states.html`.
- _2026-10-23_ — RE#R3 (owner): the per-session *Re-analyse session N?* folds into **Analyse**. A speaker recode into or out of participant is outstanding work: the recode writes the role pins (`routes/data.py` `sync_role_pins`), the Mac counts owed sessions from the database (`UnanalysedState.recodedSessionCount`, `SourceFilesReader.recodedSessionSQL`) and `hasWorkToDo` offers Analyse on it; the Sessions row's button, sheet and `POST …/reanalyse` are gone. A partial completion (`.completedPartial`) now offers Analyse unless every failure is a refusal (`unusable_input`), which the survey found hidden. §4 and §4.1 updated, and corrected: there is no Project ▸ Analyse menu-bar item (both rows said there was; a proposal is in `docs/mockups/owed-work-rows.html` §4). Anchors: `analyseIsOffered`, `hasWorkToDo` (`ProjectSidebarOutline.swift`), `RecodedSessionWorkTests`, `tests/test_swift_python_contract.py` `TestRecodedSessionSqlContract`.
- _2026-10-23_ — decision 1b (owner): Re-analyse is a deliberate fresh start. A `--clean` run replaces the report once it holds an analysed session, other sessions failed or not, and **Analyse** finishes the rest as for any partial run; a run that produced nothing puts the report back, and its tree is deleted, not kept. The 22 Oct hold-back is removed: nothing is kept for a later run to swap in, so no plain run replaces a report. Exported `clips/` and `screens/` move into the new output under the old analysis's date. §3's Re-analyse note and the row-42 caveat updated. Anchors: `settle`, `holds_an_analysed_session`, `carry_exports` (`utils/output_backup.py`), `tests/test_cli_reanalyse_fresh_start.py`.
- _2026-10-22_ — _(superseded 23 Oct 2026, above)_ decision #13 (R108, R109): a Re-analyse replaces the report only when every session was analysed. One that comes back with sessions failed puts the previous report back as a failed run does; the attempt is kept, and the next **Analyse** finishes it instead of re-running the finished report. §3's Re-analyse note and the row-42 caveat updated. Anchors: `resume_attempt` (`utils/output_backup.py`), `summary_left_sessions_unanalysed` (`run_condition.py`), `tests/test_cli_degraded_reanalyse.py`.
- _2026-10-21_ — decision #1: **Re-analyse…** asks when the curation count can't be read. `CurationCountsReader.read` returns nil for a database it could not read — unopenable, not a database, a torn page, an I/O error — where it used to return zero, so `--clean` ran unasked; the sheet then shows one sentence in place of the counted list. No database file, or an older schema missing a table, is still a real zero and runs unasked. §3.3 and §4 updated. Anchors: `ReAnalyseDecision` (`ReAnalyseConfirmSheet.swift`), `desktop.chrome.reAnalyseLossUnknown`, `ReAnalyseDecisionTests`, `ProjectDBReadersTests` (`curationCountsAreNil…`).
- _2026-10-21_ — decision #111 ("match run"): the Mac's count of what a study holds (`UnanalysedState.ingestableFileCount`, and `newFiles` behind the `+N unanalysed` delta) walks the folder with `run`'s file selection, ported to Swift as `ScanSelection` — three levels deep, the same skips, refusals and extensions, list and stat only. A study in per-participant folders now reads "N files to analyse" with **Analyse**, not "Drag Interviews Here"; a recording added to a participant folder rescans; `.txt` notes, which `run` never reads, are no longer listed as unanalysed. Below the top level a folder holding an ingested file counts as analysed whole, because `source_files` records one file per session and the rest of a session (a Zoom folder's audio, a Teams `.vtt`) would otherwise read as unanalysed forever; a file added to an analysed participant folder is therefore not reported (known gap). Anti-drift: `tests/fixtures/scan-selection-contract.json`, asserted by `tests/test_scan_selection_contract.py` (Python, `iter_scanned_files`) and `ScanSelectionContractTests` (Swift). Closes R100-7's count half.
- _2026-10-21_ — decision #82 (R100): the never-run status page's interview check walks the folder with `run`'s own file selection (`s01_ingest.iter_scanned_files`, which `discover_files` consumes), so a study in per-participant subfolders reads "Not analysed yet.", not "No interviews to analyse yet". It stops at the first file and never opens one. The Mac's `.idle` pane still counts the top level only (R100-7, recorded). Anchors: `status_page._holds_interviews`, `tests/test_server_status_page.py`.
- _2026-10-20_ — new §4.3: with no AI provider set up, the Mac no longer spawns a run that can only fail. Found by the guest walk on 0.42.0 (`experiments/guest-walk/`): adding an interview with no key started a run, Python's setup check stopped it, the Mac classified it `unknown`, and the detail pane said "No interviews to analyse yet" over the interview just added. The owner chose *refuse, don't spawn* over keeping the doomed run or asking first. Anchors: `PipelineRunner.providerRefusal`, `BristlenoseShared.apiKeyReadiness`, `PipelineFailureCategory.providerNotSetUp`, `status_page._holds_interviews`.
- _2026-10-14_ — trued up against progressive lenses (12–13 Oct): a first analysis — and so every Mac Re-analyse — now delivers each session as it is readable, which no section said. Pointers added in the owners table, §1.1, §2, §3.1–§3.3 and §5.4; the progressive doc owns the detail. Anchors: `bristlenose/readable_chain.py`, `server/progressive.py`, `server/status_page.py` (`sessions_imported`), commits "progressive lenses phase 1: a first analysis delivers each session's transcript as whisper finishes it" and "progressive lenses: the Mac's lens rail leaves a withheld lens for Sessions; a clean re-analyse is a first analysis".
- _2026-10-13_ — trued up: §2 names the `SubtitleDelta` cases including the forked state and adds the Forked transition; the Re-analyse sequence says stash, not delete. Anchors: `ProjectSubtitle.swift` `SubtitleDelta`, register row 29.
- _2026-10-04_ — **Analyse** gained a fourth reason to appear: an analysed project
  whose Discussion lens has no record, or whose guide folder changed after the
  record was written (`UnanalysedState.discussionWanted`, measured by
  `ProjectFolderWatcher.discussionWanted`). Analyse resumes, so only the
  discussion stage runs and edits are kept; without it the Mac's only re-run was
  **Re-analyse…**, which starts over. Checked before the top-level-files guard in
  `hasWorkToDo`, because a project whose recordings sit in a subfolder has none
  and still has a discussion to build. Pinned by `DiscussionAnalyseTests`.
- _2026-08-22_ — §7's last question answered, and it was a defect rather than a
  design gap: a re-analysis that failed before ingest completed read as *never
  analysed* on the next launch, because `parseManifest` returned `.idle` at the
  manifest guard without reading the events log beside it. §5.2 and §5.4 updated;
  two rows drawn in the lifecycle mockup. Anchors: `PipelineRunner.parseManifest`,
  `EventLogReaderTests.manifestAbsentButRunFailedPresentStillReportsFailure`,
  `pipeline.py:652`/`:672`.
- _2026-08-22_ — §7's title-wrapping question settled by measurement: the long
  name wraps, and adding `.fixedSize` to the title renders byte-identically, so
  the modifier would be a no-op. Sheet heights corrected to the SwiftUI figures
  (314.5 / 330.5pt); the earlier numbers came from the CSS stand-in and ran ~7.5pt
  light. Anchors: `ReAnalyseConfirmSheet.swift`,
  `docs/mockups/reanalyse-sheet-pixels.html` §"Rendered by SwiftUI".
- _2026-08-22_ — the confirmation sheet's buttons made HIG-conformant: Cancel
  loses `.defaultAction` (gains `.cancelAction`), **Re-analyse** becomes the
  trailing default and drops `role: .destructive`, so Return confirms the action
  the researcher chose. §7's button question settled; §3.3 and both mockups
  follow. Anchors: `ReAnalyseConfirmSheet.swift`, HIG *Alerts* (default/Cancel
  guidance, revised 2 Feb 2024), `AccountsSettingsView.swift:100`,
  `ContentView.swift:919`.
- _2026-08-21_ — **Truing pass (`--topic` analysis lifecycle).** Three claims this doc
  made were false against the sidebar that ships. (1) §4's inventory listed the
  `+N unanalysed` pill → sheet route as **Shipped**; it exists only on the SwiftUI
  row and is unreachable on the AppKit outline. _(Closed 27 Aug — but not by
  porting the sheet: the delta opens `ProjectFilesPopover` from the row's ⓘ. See
  the banner at the top of this file.)_ (2) §4.1's matrix said Re-analyse
  was "live since 19 Aug" and cited a line number; the predicate shipped that day
  but refused `.ready` — the exact state the row describes — until 21 Aug. (3)
  §6.2 recorded both of its fixes as done; one never reached the shipped substrate
  and the other's recommendation was reversed without a note. New **§6.1a** records
  the state-gate regression and the "green suite, unvaried axis" reason nothing
  caught it. The through-line worth carrying: **one door, three independent locks**
  — drift gate, state gate, and the unported sheet route — so fixing two of them
  still left the third invisible.
- _2026-08-21_ — trued up: §3.3's "being replaced" now records the sheet as
  shipped and points at the pixel render beside the intent drawing (whose
  commentary now carries the same note); §7's first
  two questions marked settled in place (counting shipped; the codebook answer
  §3.3 already claimed to settle), and the button-weighting delta added as the
  live one. Anchors: `ReAnalyseConfirmSheet.swift`,
  `CurationCountsReader.swift:71-84`, commit "the confirmation measures, and
  the last toast goes with it", `docs/mockups/reanalyse-sheet-pixels.html`.
- _2026-08-20_ — trued up: affordance table's Re-analyse column marked live;
  the count-bearing Analyse label recorded as still unbuilt. Anchors:
  `ProjectSidebarOutline.swift:2087`, `MenuCommands.swift:1064`,
  `NewFilesSheet.swift:141`.

# The analysis lifecycle — analyse, re-analyse, incremental

**What this doc is.** The cross-cutting view: one state machine and one set of
sequences covering all three verbs, the affordances that trigger them, and the
failure modes each can land in. It exists because the per-surface docs each own
a slice and none of them owns the whole:

| Doc | Owns |
|---|---|
| [design-incremental-analysis.md](design-incremental-analysis.md) | *Why* incremental — the physical-stickies model, what's immutable vs fluid, identity reconciliation |
| [design-incremental-analysis-plan.md](design-incremental-analysis-plan.md) | *How* — the level-2 build plan and its scope boundary |
| [design-desktop-project-status.md](design-desktop-project-status.md) | The row's status grammar and the exception-precedence chain |
| [design-sidebar-activity-indicators.md](design-sidebar-activity-indicators.md) | In-flight visual vocabulary (spinner, ring, Stop) |
| [design-pipeline-diagnostic-popover.md](design-pipeline-diagnostic-popover.md) | The failure taxonomy, `MessageKind`, the two-mirror trap |
| [design-pipeline-resilience.md](design-pipeline-resilience.md) | Manifest, event sourcing, resume, provenance |
| [design-progressive-lenses.md](design-progressive-lenses.md) | What the report shows *during* a first analysis (and a clean Re-analyse): sessions delivered one by one, per-lens readiness, a run that ends without a report |

**What this doc is not.** It does not redefine the row grammar, the message
taxonomy, or the incremental rules. Where it needs one, it cites it. If this
doc and one of those disagree, **the owning doc wins** and this one is stale.

---

## 1. Three verbs, and why they must stay three

| Verb | Question it answers | Destructive? | Status |
|---|---|---|---|
| **Analyse** | "There's nothing here yet — do the study." | No | Shipped |
| **Incremental** | "Three new interviews arrived — fold them in." | No | Shipped 0.20.0 (level 2) |
| **Re-analyse** | "Throw the analysis away and start over." | **Yes** | Shipped 19 Aug 2026 — see §6.1 |

_22 Dec 2026: beside the three, **Delete Session** (18 Dec 2026, `87c404761` "delete session:
one session leaves the study, its files go to the trash"; shipped 0.50.0) removes one session
and its files from an analysed study. It is destructive, but it is not an analysis verb: it
removes what was analysed and analyses nothing. See [design-delete-session.md](design-delete-session.md)._

The failure mode to design against is *collapsing them*. If "re-analyse" and
"analyse the new files" become one control, the safe verb disappears and the
researcher's edits become collateral. They share a pipeline; they are not the
same offer.

**Decided 13 Oct 2026: Re-analyse has two jobs and only two.** It is (1) a
deliberate reset — the researcher wants to throw away what they did and start
from the recordings — and (2) first aid, when something built on the recordings
is broken and the report will not open. Its premise is that the raw recordings
are good. It is **not** the route for anything else, and each of these has used
it at some point:

| Need | Route instead | State |
|---|---|---|
| Add an interview | Analyse (incremental) | Shipped. (The file-subset gap closed 22 Oct 2026: that study type was retired, §1.1.) |
| Get a new feature on an old project | Analyse builds what is missing | Shipped for the Discussion lens (`a9f04089`) |
| Apply or remove PII redaction | A display layer; v1 a plain Analyse (the toggle is in the cache key) | Needs redaction applied to curated text first — `design-redact-pii.md` |
| Pick up a schema change | A real migration | Reprocessing is the beta stopgap (codebook v2 D28), not a user path after GA |
| Undo some tagging | Undo, or removing that codebook's tags | — |
| Remove one session (consent withdrawn, a wrong recording) | Delete Session | Shipped 18 Dec 2026 (`87c404761`), [design-delete-session.md](design-delete-session.md) |

The maintainer runs it often, as a development convenience while the schema
and the interface move. A researcher should seldom need it, and the
reliability work (`design-lifecycle-failure-modes.md`) is aimed at making job 2
rare. The counted confirmation (§6.1) stays as it is. What it carries across is
limited to facts about the recordings that cannot be read from them again (a
start time learned from a filename since renamed) — never the session registry
file, never anything identifying, because first aid must not carry the damage
forward. Built 15 Oct 2026: the start times cross by recording content
(`session_registry.starts_by_content`, `carried-starts.json`), and the study's
id crosses with them (`study_marker.py`).

### 1.1 Two project shapes, and why it changes every answer

> **One shape since 22 Oct 2026.** A study is always a folder study. The
> file-subset shape was retired: nothing had created one since 10 Jul 2026
> (`0ac2136d`, loose files go into a new folder chosen in a save panel), and a
> legacy record now reads as a folder study of its `path`, so it may analyse a
> broader folder than the files it once listed. `wasFolderShaped`,
> `Project.inputFiles` and the "can't analyse" pane are gone. The File-subset
> column below, and every file-subset row or paragraph later in this doc, is
> history.

`wasFolderShaped = (project.inputFiles == nil)` (`ContentView.swift:1705`) splits
the lifecycle in two, and nothing below makes sense without it.

| | **Folder-shaped** | **File-subset** |
|---|---|---|
| Origin | a folder was dropped / chosen | individual files were dropped |
| Project *is* | the folder | a list of paths inside a folder |
| New files fold in? | **Yes** — the CLI rescans the folder at run time, so the per-session cache re-transcribes only what's new | **No** — the CLI can't scope a `--files` run |
| Drop onto it when analysed | copied unless already held byte-for-byte, folds in on next Analyse | copied unless already held; the `+N unanalysed` row delta is the whole acknowledgement. *(The toast this cell used to name was removed with the other four — §4.2.)* |
| Route to include new work | **Analyse** (already incremental) | **Re-analyse** (full, destructive) |

**Consequence: for a folder-shaped project, `Analyse` *is* the incremental verb.**
There is no separate command to build, and proposing one would duplicate a
shipped behaviour. What's missing is that the researcher cannot tell, from the
control, that running it is safe.

**What it actually does, measured** (19 Aug 2026, folder-shaped, nothing new):
every LLM stage reports `(cached)`, stages 1–2 and 6 re-run because they're
cheap, stage 12 re-renders, **total 0.1s and no spend**. With new files present
the same command becomes incremental — the new sessions miss the per-session
cache and are processed, the rest load from disk.

**Why curation survives, and when it would stop.** `importer.py` promises that
"researcher state (starred, hidden, tags, edits, deleted badges) is preserved
for quotes that survive the re-import", matched on a stable key —
`(project, session, participant, start_timecode, ordinal)`, the ordinal being the
quote's rank among the speaker's quotes starting in that second (R86, 21 Oct 2026;
`bristlenose/server/CLAUDE.md` § Quote DOM ID) — and its own
line 216 records the caveat: the promise "only holds when the existing row is
matched". So the safety comes from **not redoing the work**, not from
reconciling it. Cached stages don't regenerate quotes, so keys don't move and
state reattaches. If a stage cache were ever invalidated, quotes could return
under different keys and their curation would be orphaned — silently, because
the import would still report success. Any change that can invalidate a stage
cache must be read against that sentence. Two live instances since 13 Oct 2026,
both recorded in [design-progressive-lenses.md](design-progressive-lenses.md): a star on a session whose transcript changes after the
progressive chain analysed it (Phase 3, Known), and curation made *during* a
progressive Re-analyse that then fails. Since 23 Oct 2026 a run that analysed a
session is the report, so curation on its quotes stays; only an edit on a session
that was readable but not yet analysed, in a run that then analysed nothing, goes
with the run's tree (inferred from `utils/output_backup.py`, not measured;
[design-lifecycle-failure-modes.md](design-lifecycle-failure-modes.md) row 42,
open).

**For a file-subset project the honest offer is Re-analyse.** The toast that
used to say "isn't supported yet" is gone (§4.2), so nothing misleads any more
— but nothing offers, either: including the files is entirely possible, it just
costs a full re-run, and the row's `+N unanalysed` delta does not say so.
Saying it would let the researcher choose.

---

## 2. The state machine

States are the project row's, as the researcher sees it. The Swift types behind
them are `ProjectAvailability` (`ready` / `cantFind`) and
`SubtitleVariant` (`ready` / `failed` / `failedDiagnostic` / `completedPartial`
/ `stopping` / `deltaOnly` / `placeholder`); `deltaOnly` carries a `SubtitleDelta`
(`unanalysed` / `missing` / `databaseForked` — the last since 12 Oct 2026, an
**error**-kind state: the report database holds a second project row, so the
report is reading a row the last run did not write).

```mermaid
stateDiagram-v2
    [*] --> Empty: folder added to sidebar

    Empty --> Running: Analyse
    note right of Empty
        No deliverable on disk.
        A husk from a dead run
        counts as Empty ONLY if
        nothing recorded a failure
        — see §5.4
    end note

    Running --> Analysed: run_completed
    Running --> Partial: run_completed (reduced fidelity)
    Running --> Failed: run_failed
    Running --> Stranded: process dies, no terminus
    Running --> Empty: Stop, nothing produced yet

    Stranded --> Failed: reconciled on next app start

    Analysed --> Drifted: watcher sees new files
    Partial --> Drifted: watcher sees new files
    Analysed --> Missing: watcher sees files removed

    Drifted --> Running: Analyse new files (incremental)
    Missing --> Analysed: files restored
    Missing --> Running: Re-analyse

    Analysed --> Running: Re-analyse (confirm)
    Partial --> Running: Re-analyse (confirm)
    Failed --> Running: Analyse (retry)

    Analysed --> Unreachable: volume unmounted / moved / gone
    Unreachable --> Analysed: Locate… or remount
    Analysed --> Forked: folder renamed while serving — the restarted serve re-imports under the new path (register row 29)
    Forked --> Running: Re-analyse (Analyse is hidden)

    Failed --> [*]: Remove from Sidebar
    Analysed --> [*]: Remove from Sidebar
```

**Stop after sessions were delivered.** The only Stop edge drawn is "nothing
produced yet". Since 13 Oct a first analysis stopped or failed after delivering
sessions keeps them in the database: the cancelled or failed page covers them, an
open report keeps them, export is refused. Not a new state here — [design-progressive-lenses.md](design-progressive-lenses.md) §5.2, §5.7
and §7 item 15.

**Why `Stranded` is a state and not an accident.** A run whose process dies
without writing a terminus event is indistinguishable, on disk, from one still
in flight. The reconciliation on next start is what converts it to `Failed`. _(15 Nov 2026: still
`Failed` in the state machine, but the row reads "Interrupted" behind a warning glyph, not
"Run failed", because Resume fixes it.)_
Without that state named, the row shows a spinner forever — which is what an
eleven-hour hang looked like on 19 Aug 2026.

**Why `Drifted` and `Missing` are separate.** `UnanalysedState` carries
`newFiles` and `missingFiles` independently, and they want different verbs:
new files invite incremental, missing files invite *nothing* — they are a
statement, not a prompt. Conflating them produces a call to action for a
situation with no action.

---

## 3. Sequences

### 3.1 Analyse — the happy path

```mermaid
sequenceDiagram
    actor R as Researcher
    participant UI as Sidebar row
    participant PR as PipelineRunner
    participant SC as Sidecar
    participant FS as Project folder

    R->>UI: Analyse
    UI->>PR: run(project, clean: false)
    PR->>SC: spawn: run <path> --no-serve (stdin /dev/null)
    SC->>FS: refuse_reason() — is this a study folder?
    SC->>FS: scan, depth ≤ 3
    SC-->>UI: run_started
    UI->>UI: spinner + Stop
    SC->>SC: stages 1-12
    SC-->>UI: stage progress
    SC-->>UI: run_completed
    UI->>UI: session count + date
```

_Since 13 Oct 2026 a first analysis is progressive:_ each session's transcript, and
on a cloud provider its quotes, reach the report while the run continues, and the
status page and the Mac's shoal give way at the first readable session
(`status_page.py`, `DetailPaneKind.swift`). With the local provider transcripts
still arrive one by one; only the quotes wait for stages 8 and 9. [design-progressive-lenses.md](design-progressive-lenses.md).

### 3.2 Incremental — new files fold in

```mermaid
sequenceDiagram
    actor R as Researcher
    participant W as ProjectFolderWatcher
    participant UI as Sidebar row
    participant SC as Sidecar

    W->>W: NSFilePresenter fires, debounce 300ms
    W->>UI: UnanalysedState(newFiles: 3)
    UI->>R: "+3 unanalysed"
    R->>UI: Analyse new files
    UI->>SC: run (manifest present, cache honoured)
    SC->>SC: cached stages skipped, new sessions only
    Note over SC: curation survives — stars, tags,<br/>named themes, edits
    SC-->>UI: run_completed
    UI->>R: count grows, no edits lost
```

_Incremental runs are not progressive:_ the chain is off when the previous run
rendered a report (`Pipeline._readable_chain`), so serve keeps showing that report
and the new sessions appear at `run_completed`.

### 3.3 Re-analyse — the destructive one

```mermaid
sequenceDiagram
    actor R as Researcher
    participant UI as Row / Project menu
    participant C as Confirmation
    participant PR as PipelineRunner
    participant SC as Sidecar

    R->>UI: Re-analyse…
    UI->>C: count what would be lost
    alt curation exists
        C->>R: "Discards 47 quotes, 12 tags, 3 renamed speakers"
        R->>C: Re-analyse / Cancel
    else the count could not be read
        C->>R: "Bristlenose couldn't count your stars, tags and edits — re-analysing may discard them."
        R->>C: Re-analyse / Cancel
    else nothing counted (since 12 Nov 2026, #314)
        C->>R: the title and the "again from scratch" line, no list
        R->>C: Re-analyse / Cancel
    end
    C->>PR: run(project, clean: true)
    PR->>SC: run <path> --no-serve --clean
    SC->>SC: set output aside (stash), full pipeline
    SC-->>UI: run_completed
```

_Since 13 Oct 2026 this is a progressive first analysis_ ([design-progressive-lenses.md](design-progressive-lenses.md) §7 item 18): sessions
arrive one by one where the status page used to cover the run, the completion
reload is skipped, and a reader on a lens that becomes withheld is moved to the
Sessions root. If the run fails, the stash is restored and the server refetches;
the Mac does nothing further (same item). _Since 23 Oct 2026_ (decision 1b) that
is only for a run that produced nothing, meaning refused, failed, stopped or
crashed before any session's quotes were in (`output_backup.settle`). A run that
analysed one session replaces the report even with other sessions failed. Its
row reads as that run ended (**6 of 8 sessions analysed** on a `run_completed` with
failures, since 24 Oct 2026, decision #139, or **Partial completion** when only
files were refused; **Run failed** or **Stopped** otherwise _(15 Nov 2026: "Partial completion"
is now "Some steps failed" on the row, the popover header keeping "Partial completion"; a failed
run's row names its cause, "Gemini key rejected", "Disk full", with "Run failed" only when the
cause is unknown; a stop the app or the power caused reads "Interrupted")_; the CLI ends "Done
with warnings — 8 of 10 sessions analysed", #134), and **Analyse** finishes the
rest from its manifest, paying only for what is missing. The Mac half of offering
Analyse on such a row is RE#R3's. A crash is settled by the same rule at the next
run or server start. The researcher's exported `clips/` and `screens/` move into
the new output as `clips (from the analysis of <date>)` (draft name), and folders
earlier fresh starts carried move along unchanged.

---

## 4. Affordance inventory

Where each verb can be reached, and what gates it.

| Affordance | Surface | Enabled when | State today |
|---|---|---|---|
| **Analyse** | sidebar context menu (there is no Project ▸ Analyse in the menu bar; proposed, `docs/mockups/owed-work-rows.html` §4) | folder-shaped, has path, not running, **and there is work to do**: new files, a recoded session, a discussion owed, or a run that did not finish | Shipped (`8975254a`, `1c5bebfa`) |
| **Analyse** (auto) | after a cloud-import batch lands | folder-shaped project | Shipped (`1490dcde`) |
| **Analyse** (discussion) | sidebar context menu | analysed, and the discussion record is missing or older than the guide folder | Shipped 4 Oct 2026 — resumes; only the discussion stage runs |
| **Add your guide…** / the guide's file name (Discussion lens, Mac) | the lens's guide tab | always; starts Analyse, or queues it behind another study's run; during this study's own run it owes one more run when that run ends | Shipped 4 Oct 2026 — native open panel, copies the guide into the project, then Analyse (resumes); the tab says "Reading your guide…" until the run ends. 16 Dec 2026: a guide chosen mid-run had started nothing; the owed run is automatic (no paywall, no notifications question), and Stop, a failed run or an orphan's end drops it, leaving the sidebar's Analyse (`PipelineRunner.analyseForNewGuide`) |
| **Analyse** | the project detail pane | never run **and** files present | Shipped (§6.3) |
| **Analyse** | the files popover | the popover is open **and** `analyseIsOffered` | Shipped 27 Aug (§6.2 amendment) — was the sheet |
| **File ▸ Add Files…** | File menu | a project is selected | Shipped |
| **+N unanalysed** ⓘ → files popover | row subtitle — glyph **and** text | `newFiles` non-empty | Shipped 27 Aug on the AppKit sidebar; the fix was a popover, not the sheet |
| **Analyse** (folder-shaped) | context menu | `newFiles` non-empty | Shipped — **already incremental**, but unlabelled as such |
| **Analyse** (recoded session) | context menu | analysed, and a speaker was recoded into or out of participant (`recodedSessionCount > 0`) | Shipped 23 Oct 2026 (RE#R3) — replaces the Sessions row's per-session **Re-analyse…**; the run honours the role pins the recode wrote. How the row says it is unbuilt (mockup) |
| Primary action on the files popover | popover header | `newFiles` non-empty | Shipped (§6.2 amendment) |
| **Stop Analysis** ⌘. | Project menu, row hover-× | running | Shipped |
| **Re-analyse…** | Project menu | `sessionCount > 0`, **pipeline free**, not running | Shipped — dims (§6.1); state gate fixed 21 Aug (`06b57843`); always confirms (12 Nov 2026, #314; from 21 Oct also when the curation can't be counted, decision #1) |
| **Re-analyse…** | sidebar context menu | `sessionCount > 0`, **pipeline free**, not running | Shipped — hides (§6.1); state gate fixed 21 Aug (`06b57843`); always confirms (12 Nov 2026, #314; from 21 Oct also when the curation can't be counted, decision #1) |
| **Locate…** | context menu, Project menu | `cantFind` | Shipped |
| **Show Diagnostics…** | failure glyph, context menu | `failed` / `completedPartial` | Shipped |

### 4.1 Enablement matrix

The two verbs failed in opposite directions, and both are fixed as of 19 Aug
2026. **Re-analyse…** was `.disabled(true)` and could never light up; it now has
a real predicate and both menus (§6.1). **Analyse** was offered whenever the project
was folder-shaped, had a path, and wasn't running: `canAnalyse` never asked
whether there was anything to analyse, so it appeared on a project with no
recordings at all, beside an empty state saying "Add interview recordings or
transcripts to get started". **Fixed 19 Aug 2026** — `hasWorkToDo`
(`ProjectSidebarOutline.swift`) now answers the third question, and the detail
pane reads the same measurement (§6.3).

Both verbs need the same input: *does this project have work to do?*
`UnanalysedState` carries it — `newFiles` (files `run` would analyse, not yet ingested — `ProjectFolderWatcher.newFiles`),
`sessionCount` (rows in `sessions`), and `ingestableFileCount`, which answers
"is there anything here at all" and survives the F14 zeroing that hides
`newFiles` from a never-analysed project.

| Project state | `newFiles` | `sessionCount` | **Analyse** | **Re-analyse…** | **Stop** |
|---|---|---|---|---|---|
| Empty — no media at all | 0 | nil / 0 | **hide** ✅ | hide | hide |
| Has media, never analysed | >0 | nil / 0 | **Analyse** | hide | hide |
| Analysed, nothing new | 0 | >0 | **hide** ✅ — measured: 0.1s, all cached, no visible change | **Re-analyse…** ✅ — shipped 19 Aug but **did not work until 21 Aug**: the predicate's state allowlist excluded `.ready`, the exact state this row describes (see §6.1a) | hide |
| Analysed, new files present | >0 | >0 | **Analyse** — *not* "Analyse *N* New Files": the count-bearing label is still unbuilt, the shipped key is `desktop.menu.project.analyse` and the sheet reuses it (`NewFilesSheet.swift:141`) | Re-analyse… | hide |
| Running | — | — | hide | hide | **Stop Analysis** ⌘. |
| Analysed, a speaker recoded into or out of participant | any | >0 | **Analyse** — re-reads that session with any new files (RE#R3) | Re-analyse… | hide |
| Failed / partial | any | any | Analyse (retry) — a partial completion only when a failure is not a refusal; a declined file or a silent recording is refused by every run | Re-analyse… | hide |
| File-subset, analysed | >0 | >0 | hide *(correct today)* | **Re-analyse…** — the only route | hide |
| `cantFind` (a gone folder, cloud or not; this row said "evicted" until 22 Oct 2026, but an evicted folder still exists and reads `.ready` — `design-cloud-files.md`) | — | — | hide | hide | hide |

Read "hide" as hide in a **context** menu and dim in the **menu bar**, per the
rule below. The one exception is *unimplemented*, which hides in both — a
rule that now applies only to **Archive…**, since Re-analyse shipped.

Two things fell out of writing it down. **"Analysed, nothing new" is the state
that wants Re-analyse and nothing else** — offering Analyse there is offering a
no-op that hits cache and changes nothing, which teaches the researcher that the
button does nothing rather than that they picked the wrong one. And **the empty
project was the clearest false affordance in the app**: the detail pane said
there was nothing to analyse while the context menu's first and highlighted item
said otherwise. Both halves now read one field, so they can state different
things — "is there work" and "how much" — but cannot contradict each other.

**Dim vs hide.** `MenuCommands.swift` states the rule in its own comment —
*"dimmed (not hidden) when it isn't running, per menu-bar HIG (context menus
hide instead)"*. That is right for **Stop Analysis**: state-dependent, so
dimming honestly means "not right now". It was wrong for **Re-analyse…** and is
still wrong for **Archive…**, hardcoded `.disabled(true)` with no state that
could ever enable it. Dimming says "not yet in this situation"; the truth is "not
in this build". A researcher reasonably hunts for the state that lights it up,
and there isn't one. **Unimplemented ⇒ hide.**

---


### 4.2 Drop outcomes — how a refusal is stated

**Decided 19 Aug 2026.** Drag-and-drop is an analysis-triggering affordance, and
until now four of its five outcomes were announced by a floating toast. All five
are removed. The reasoning, once they were drawn in a column
(`docs/mockups/analysis-lifecycle-states.html` §"Dropping files"), is that they
answer at drop-time what the drag itself should have answered — or repeat
something the row already says permanently.

Apple's drag-and-drop guidance is explicit, and it costs no words in any
language:

> Show people whether a destination can accept dragged content. For example, you
> might display an insertion point or highlight a containing view only when the
> destination can accept a dragged item, and show no visual feedback — or an
> explicit "not allowed" image, like the `circle.slash` from SF Symbols — when it
> can't.

…and for the pointer specifically: *"Consider changing the pointer appearance to
indicate what will happen when people drop content… the operation not allowed
pointer."* Returning `[]` from `validateDrop` buys the lot — no row highlight,
the ⊘ pointer, and the item springing back.

| Outcome | Was | Is |
|---|---|---|
| Project is **running** | toast: "Finish or stop the current run…" | ~~not a drop target — `validateDrop → []`~~ Since decision #100 (22 Oct 2026, `8332d20c`): a drop target, as is a **queued** study. The files are copied in under a hidden staging name and renamed, start no run and are not seeded as known, so they wait as `+N unanalysed` for the next analysis (a queued study's own run reads them) |
| Project **failed** | toast: "Use Retry on the toolbar…" | still not a drop target, and no message: Retry is the context menu's **Analyse**, which already accepts `.failed`. Only the *grammar* of the refusal changed here, not the set of things refused |
| Folder **unreachable** | toast: "…isn't reachable right now" | not a drop target; the row's `cantFind` subtitle + glyph already say so, permanently, and outrank all activity |
| **File-subset**, analysed | toast: "Files added. They won't be in the report…" | the row's `+N unanalysed` delta |
| **No project selected** | toast: "Select a project first…" | File ▸ Add Files… dims; unreachable by drag, since you drop *on* something |
| **Folder-shaped** | *(no toast)* | unchanged — the run starts, and the run is the acknowledgement |
| **Already held**, byte-for-byte | *(no outcome — it was copied again, renamed)* | recognised and **not copied**; a 400 ms accent on the row, chosen against this section's own rule rather than a toast (`ContentView.swift`, which cites §4.2 and §5.1 outcome 3b at the call site) |

**The same shape, one layer down, found 26 Sep 2026.** `resolveDestinations`
had a single verdict — rename — so it answered *is there something at this
name?* when the question a re-drop asks is *do I already hold this content?*
Dropping a folder twice minted `clip 2.mov`: free on disk (a same-volume
`copyItem` clones), and expensive everywhere else — the transcription cache
keys on the path, so a renamed copy is a guaranteed miss, and two copies of
one interview become two participants whose identical quotes cluster
together, so the report reads as corroboration rather than as a mistake.
`Resolution` is now `.copy | .skip`, identity proven by size **and** full
SHA-256 with both sides materialised, falling back to the rename whenever the
answer is unknown — a false positive would silently drop a real interview.
Shipped in 0.31.3 (`CopyMachinery.swift`, `holdsSameContent`).

**The original root cause was one line.** `validateDrop` returned `.copy` for any project
row unconditionally and left every question to `ContentView` after the fact, so a
post-hoc message was the only grammar available. The AppKit side's own comment
said as much: *"The AppKit side just collects URLs + target."*

**The file-subset case is the instructive one.** Its toast existed because we had
deliberately switched off the persistent signal: the drop calls
`seedKnownBasenames`, commented *"so the count pill stays hidden — they're
'known,' not surprise drops."* That is right for a folder-shaped project, where a
run starts immediately. On a file-subset project nothing starts, so those files
are precisely the drift the pill exists for. Suppressing the durable signal is
what created the appetite for a transient one.

**Removal, same family.** `UndoableRemovalStore` avoids `NSUndoManager` on
purpose and expires after 8s — so ⌘Z expires too, not only the toast. Remove is
already non-destructive (the folder of real files goes on living), so the fuse
buys nothing and costs the one guarantee a Mac user has about undo. It moves to
the system undo stack, where it survives until the next undoable act and appears
in Edit ▸ Undo for free, and the vanishing row gets `NSAnimationEffect.poof` —
the idiom the same HIG page names: *"scale up and fade out to give the impression
of the item evaporating."*

**The standing rule this implements** is `feedback_native_chrome_vocabulary` §6,
which already said it: *"Existing `toast.show(...)` call sites are 'needed
feedback, hadn't designed the chrome yet' placeholders. Don't add new ones."*
These were those placeholders. What kept them alive was that no mockup had ever
drawn them — the rule was in a memory file, and the review happens on the
drawing.

### 4.3 No AI provider — refused before a spawn

**Decided 20 Oct 2026.** Every route to a run (Add Files, a drop, Analyse,
Re-analyse…, the discussion rerun) goes through `PipelineRunner.start`, and with
no key for the active cloud provider it now refuses there instead of spawning.
The project takes `.failed(category: .providerNotSetUp)`: the row's failure glyph
(the row reads "No AI provider set up" since 15 Nov 2026), the popover's sentence
"No AI provider is set up yet." (or "ChatGPT isn't set up yet." when one was
chosen), and a **Set Up Provider…** button in the diagnostic popover that opens
Settings ▸ LLM Provider, in Show Log's place, as Locate… is for a folder it can't
read. Analyse is the retry once a key is saved.

The question is answered by `BristlenoseShared.apiKeyReadiness`, the same
decision `overlayAPIKeys` injects from, so the refusal and the spawn cannot
disagree about whether a key is there. It covers the key only. An Azure endpoint
or deployment left blank still spawns, and the classifier names that run's
failure the same category from Python's setup-check output.

Two things it does not do, on purpose: it does not start the run when a key is
later saved (Analyse does), and the row still reads "Run failed", the existing
header for *the analysis you asked for didn't happen*. _(15 Nov 2026: superseded. The row
reads "No AI provider set up", owner-approved from `docs/mockups/sidebar-failure-labels.html`.)_

---

## 5. Failure modes

Every row below was observed, not imagined. The corpus that produced them is
built by `experiments/folder-of-horrors/synthesise.sh`.

### 5.1 The taxonomy

Four outcomes, not three. The fourth was found on 19 Aug 2026 and is worse than
the one previously considered worst.

| # | Outcome | Acceptable? |
|---|---|---|
| 1 | Ingested and analysed | ✅ |
| 2 | Refused **by name, with a reason** | ✅ — a stated refusal is a pass |
| 3 | Silently dropped | ❌ the classic failure |
| 3b | Dropped **while the summary reports success** | ❌❌ the same loss, plus a false alibi |
| 3c | Stated honestly, then **laundered into a success by the next run** | ❌❌ the loss outlives the record of it |
| 4 | **Took the whole batch down** | ❌❌ worse at scale |

Outcome 4 matters because it inverts with n: one bad file among a hundred costs
ninety-nine good ones. Outcome 3 costs one participant; outcome 4 costs the study.

**3b was found on 20 Aug 2026 and is worth separating from 3.** A plain silent
drop leaves nothing behind; 3b leaves a *record that says everything worked*.
The terminus read `transcripts: attempted=57 succeeded=57 failed=0` and then
`topics: attempted=42` — fifteen sessions gone between two adjacent lines, with
the stage that lost them reporting a clean sweep. Anyone debugging it starts by
trusting the summary, which is the one artefact actively lying. The tell is
**a bucket whose `attempted` does not match the next bucket's**, and nothing in
the schema requires them to agree.

**3c was found on 11 Sep 2026, and 3b's tell provably cannot catch it.** Here the
failure *is* stated by name with a reason on the run it happens — outcome 2, a
pass. The loss is created one run later, by the previous run's *record*: a
failed session written to the manifest as complete is dropped from the work list
for good, and its cached count is then added to both `attempted` and `succeeded`
(`pipeline.py:1722-1724`), so the next terminus reads a clean sweep. Every number
is internally consistent, on both runs, and the downstream bucket agrees too —
there is no mismatched pair for 3b's tell to find.

What separates 3c from everything above it is that the loss is **permanent** and
not attributable to the stage that suffers it. Every tell this doc owns is
single-run and within-artefact; this one is only visible *across* two artefacts.
The tell for 3c is therefore cross-record: **a session id in the manifest's
completed set for a stage must not appear in any `failed` list in
`pipeline-events.jsonl`.** Half-fixed by `6277eabe`; the stage-level cache still
short-circuits past the honest record. Gate coverage: `docs/testing/gaps.md` G10.
The invariant itself is owned by
[design-pipeline-resilience.md](design-pipeline-resilience.md) §3, whose stated
rule — *"the manifest is never a lie — it may be behind but never ahead"* — is
what this violates at session granularity.

### 5.2 Fixed

| Failure | Shape | Fix |
|---|---|---|
| Zero-byte upload aborted a 42-session run | outcome 4 | `MediaFileDamagedError` — file verdict ≠ tool verdict |
| 16 real recordings silently declined | outcome 3 | formats 16 → 27; `discover_files` records what it declines |
| `.Trash` killed the whole scan | outcome 4 | unreadable directory recorded and stepped over |
| Cloud placeholders downloaded to read their length | invisible cost | discovery no longer materialises |
| >16 sessions prompted a headless sidecar | **11-hour hang** | count guard removed; sidecar stdin `/dev/null` |
| Failed run's husk walled off the retry | dead end | guard tests for a *deliverable*, not for existence |
| **Analyse** offered on a project with no recordings | false affordance | `canAnalyse` asks whether there is work to do |
| The empty-state pane said "add files" to a project with files | the app contradicting itself on screen | the pane counts the same field the menu gates on |
| A stale terminus headlined a fresh attempt | wrong diagnosis, 11 hours old | the terminus must post-date the spawn (§5.3 → fixed) |
| **`--clean` advice in a GUI** | unfollowable — the app cannot pass a flag | Re-analyse… does it, with a confirmation |
| **Re-analyse… permanently dimmed** | false affordance | routed natively, real predicate, both menus |
| Refusals and damaged files reached only the log | a missing participant nobody is told about | `PipelineSummary.ingest` + per-cause reasons |
| An unrecognised cause category failed the **whole** event decode | no summary, no rows, no cause | both Swift enums decode unknown as `.unknown` |
| Refusals rendered as **anonymous rows** in the popover | outcome 3 wearing outcome 2's clothes — a count with extra steps | the pane reads `source_file`, the field added for exactly this |
| Fifteen silent recordings dropped under `succeeded=57` | **outcome 3b** | `NO_SPEECH` — stated, counted out of `succeeded`, excluded from the abandon check |
| The same loss in **`transcribe`**, reported as `42/57` with `failed: 0` | **outcome 3** — honest count, no account | the sibling rollup mirrored: silent sessions stated, and kept out of the abandon predicate |
| `analyze` on a project `run` had analysed: the next `run` re-paid every session | invisible cost | analyze records its stages per session, keyed by the transcript file it read; run keeps every unedited session (22 Oct 2026, #58) |
| A project an older `--skip-transcription` run left read "No speech found" on every run | **outcome 3** — a false reason, forever | a verified stage the cache file does not fully hold takes the per-session path; the sessions count as retries (22 Oct 2026, #76) |
| A failed **re-analysis** read as *never analysed* after relaunch | the failure recorded and never read | `parseManifest` consults the events log when the manifest is absent |
| No AI provider set up: a run spawned, failed in setup, read as `unknown`, under "No interviews to analyse yet" beside the interview | a dead end with the CLI's advice | §4.3: refused before a spawn; `providerNotSetUp`; the never-run page says "Not analysed yet." when interviews are there, wherever `run` would find them (subfolders too, decision #82) |
| A folder of **only** declined files: `run` and `transcribe` stopped before `summary.ingest` was written, so the refusals reached only the log | outcome 3 at the moment the researcher most needs the names | `_record_ingest_outcome` runs before the abort; the "No supported files found." line is unchanged (20 Oct 2026, R119's twin) |
| `analyze` dropped a `.txt` with no timecoded line | outcome 3 | refused by name as `unsupported_format` in `summary.ingest` (20 Oct 2026, R119) |
| ~30 stray scripts, logs and data files in a study folder each stated as a refusal: a run with two good interviews read "Partial completion" and the report "partial" (Talismanic, 5 Nov 2026) | outcome 3 turned into noise: a refusal for a file that was never going to be an interview, which drowns the one that is | `split_left_alone` in `s01_ingest.py` separates what the scan refused from what it left alone; the count rides `StageOutcome.left_alone` and the Mac popover says "Other files left alone: N · Supported formats" only when it is already open for a real failure. The scan-time `Not analysed:` warnings and the CLI refusal block no longer name them (6 Nov 2026) |
| A discussion guide, brief or screener saved as `.docx` read as untimed paragraphs: a session of quotes nobody said | outcome 3b, silent | an untimed `.docx` that does not read as a conversation (fewer than three "Label: text" lines, one label, or no label that recurs) returns no segments and is stated as `no_transcript`; `notes_only` stays for Meet's Gemini notes. Accepted cost: an agency Word transcript that puts the speaker on a line of its own is refused too (6 Nov 2026) |

### 5.3 Open

**Empty again, as of 20 Aug 2026 — and it did not stay empty for a day.**

The note that stood here yesterday said an empty list "means the failure modes
*observed on the corpus* are closed, and the next entry will come from the next
thing someone actually runs." That happened within twenty-four hours, and how it
happened is the useful part: **the corpus harness had been run repeatedly and
found nothing; a single screenshot of the same corpus in the desktop app found
three defects.** Anonymous diagnostic rows, refusals in error red, and fifteen
sessions dropped behind a `succeeded=57` — none visible to 4,037 passing tests,
because a test asserts what someone thought to ask.

So the standing instruction is not "keep this list empty". It is **run the
corpus through the `.app` after any pipeline change, not just the suite**, and
expect this section to refill. A section that stays empty is still a section
nobody is exercising.

**It refilled again on 12 Sep 2026, and this time from neither route** — not the
corpus, not the `.app`, but a cold read of a cached run from four months earlier.
Two items, both measured, both owned by
[design-pipeline-resilience.md](design-pipeline-resilience.md) § Still open:

- ~~**A partially-failed stage is cached as `COMPLETE`,** so the per-session
  resume branch is unreachable and the failed session is never retried.~~
  ✅ **closed 12 Sep 2026** — failures are now recorded as `StageStatus.FAILED`
  rather than omitted, and `mark_stage_complete` derives its status from its own
  session records. Run 2 re-extracts only the failed session. This was outcome
  **3c** above, and it stayed open for a day *after* the fix that was reported as
  closing it — the record was honest and unread. Still open for s05 / s05b.
- **A quote-extraction timeout never splits the session.** `_extract_with_split`
  catches `TruncatedResponseError` only, so the machinery that exists to make an
  over-large session tractable cannot be reached from the failure an over-large
  session actually hits. FOSSDA s3: whole session exceeds the 600 s timeout and
  yields nothing; split in two it yields **91 quotes** in 522 s + 293 s.

### 5.4 Edge cases

| Case | Correct behaviour | Today |
|---|---|---|
| Output dir exists, **no deliverable** | reuse silently — nothing to protect | ✅ fixed 19 Aug |
| Output dir exists **with** a report | refuse, offer Re-analyse… | refuses; offer missing |
| Manifest present, run incomplete | resume | ✅ shipped |
| Run stranded, no terminus | reconcile to `failed` on next start | ✅ shipped |
| **Re-analysis fails before the manifest is written** | keep saying it failed, and keep the cause reachable | ✅ fixed 22 Aug 2026 — the guard consulted the manifest and gave up before reaching the events log |
| Project folder is `/` or `$HOME` | refuse by name, before scanning | ✅ fixed 19 Aug |
| Folder holds a protected subdirectory | step over it, record it | ✅ fixed 19 Aug |
| Media at depth 4+ | not ingested | by design — `_MAX_SCAN_DEPTH = 3` |
| Files removed after analysis | state it, offer nothing | ✅ `missingFiles`. To remove a session on purpose, the explicit route is **Delete Session** (18 Dec 2026, `87c404761`; [design-delete-session.md](design-delete-session.md)) |
| Volume unmounted mid-run | `cantFind` + Locate… | ✅ shipped |
| Drop onto an analysed **folder-shaped** project | copy, fold in next Analyse | ✅ shipped |
| Drop onto an analysed **file-subset** project | say it needs a full re-run, and offer it | the `+N unanalysed` delta, and no offer. The misleading toast was removed (§4.2); the gap it named is still open |
| Files added in **Finder** | detect, report, **and offer the action** | detects and reports; offers nothing |
| Zero sessions found | say so, don't render an empty report | ✅ "No usable content" |
| First analysis stopped or failed **after sessions were delivered** | keep what was delivered, say the run ended | ✅ 13 Oct 2026 — the overlay is marked ended; [design-progressive-lenses.md](design-progressive-lenses.md) §5.7 |
| Crash mid first analysis, then resume | deliver the rest | chain off on resume; serve imports at stage 6 while the Mac's shoal covers it — [design-progressive-lenses.md](design-progressive-lenses.md) §7 item 16 |

---

## 6. Gaps — and what has closed

### 6.1 Re-analyse is a placeholder at both ends — **shipped 19 Aug 2026**

**As of 18 Aug 2026, before the build:** `MenuCommands.swift:1003` is `.disabled(true)  // Future — Phase 2+`, and the
action it fires — `bridgeHandler.menuAction("reAnalyse")` — dispatches an event
into the web layer that **nothing listens for**. Flipping the boolean produces a
control that appears to work and silently does nothing.

Implementing it needs four things, not one:

1. **Route natively.** Its sibling uses `windowCommands?.perform(.stopProject)`;
   Re-analyse uses the web bridge. It is a native project action of exactly
   Stop's shape and should take the same route. The bridge round-trip is
   plausibly *why* it stalled — it needs a React listener with no reason to exist.
2. **An enablement predicate** — has an analysis, not running. Then dimming
   becomes honest and the item can stay visible.
3. **A confirmation that measures the loss**, in the researcher's terms
   ("47 edited quotes, 12 tags, 3 renamed speakers"), and silence when there is
   nothing to lose. The `…` already promises this. _(Reversed on the Mac 12 Nov 2026, decision #314: it
   asks even when nothing is counted, with no list.)_
4. **The context menu**, where by the codebase's own rule it is present or
   absent, never dimmed.

**As built.** Routed via `windowCommands` (`.reAnalyseProject`), not the web
bridge — the bridge event had no listener anywhere in `frontend/src`, and the
act never touched the web view. `reAnalyseIsOffered` is the mirror of
`analyseIsOffered`; a *drifted* project is offered both, deliberately.

**The confirmation is the sheet drawn in §"The confirmation — measured, not
vague"** — counted losses, and, since 12 Nov 2026, the same sheet with no list when there are none (silence was the plan when this was written). An interim
`.alert` shipped first with neither, described in its own commit as "a
deliberate departure from the plan". It was a departure from the **drawn spec**,
decided in code, and that is the thing this document exists to prevent; it was
replaced rather than defended, and **the sheet shipped 19 Aug 2026**
(`ReAnalyseConfirmSheet.swift`, commit "the confirmation measures, and the last
toast goes with it"). No re-analyse `.alert` survives in `ContentView.swift`.

**The drawing is the intent; the pixels are in a second file.**
[`docs/mockups/reanalyse-sheet-pixels.html`](mockups/reanalyse-sheet-pixels.html)
renders the shipped sheet at native metrics — 420 × 314.5pt, macOS 13/12pt type,
six states, the before/after of the 22 Aug button correction, and one frame put
through SwiftUI's own `ImageRenderer` rather than CSS. The drawing and the build
now agree.

**The finding that prompted the departure is real, and does not change the
design.** `--clean` moves `bristlenose-output/` aside and discards it once the
run succeeds (`cli.py`'s `--clean` set-aside, `utils/output_backup.py` — it was
`shutil.rmtree(output_dir)` until 30 Aug 2026, and this sentence said so until
12 Oct 2026), so a re-analysis always destroys the existing analysis, not only
the curation on top of it. But derived
output is not a loss for the researcher to weigh — it is the thing they just
asked to have rebuilt, and the sheet's opening line already states it ("…will
transcribe and analyse all 14 interviews again from scratch"). The counted block
is about *their* work. So "silence when there is nothing to lose" was coherent, and was the rule until 12 Nov 2026, when decision #314 reversed it on the Mac: the sheet now asks without a list, because the re-run spends transcription and model time even when none of their work is at risk. **The CLI keeps the old rule, on purpose.** `run --clean` confirms when their work is at risk and otherwise does what was asked; the owner kept it silent on a real zero ("the cli people get a bit less handholding"), so an unattended `run --clean` never starts refusing. At a terminal it asks; with no terminal it refuses unless `--yes` is given (`_confirm_clean_discards` in `cli.py`). A count that could not be taken counts as at risk: since 21 Oct 2026 it confirms, with its own sentence in place of the list (decision #1); before that, an unreadable database ran `--clean` unasked.

**This also settles §7's codebook question, for now.** "Does Re-analyse keep
the codebook?" has one answer today — nothing is kept, because the mechanism is
a set-aside that is discarded once the run has an analysed session — so the sheet is truthful without waiting on the design call. What
stays open is whether Re-analyse should *learn* to preserve it, which is a
feature and a methodology decision, not a precondition.

### 6.1a Both verbs refused the states they were built for — **fixed 21 Aug 2026**

§6.1 gave **Re-analyse…** a real predicate on 19 Aug. The predicate did not work,
and neither did **Analyse**, for the same reason and in the same shape.

Each verb carried its own copy of a state allowlist naming four terminal states —
`.idle`, `.stopped`, `.failed`, `.failedWithDiagnostic` — and refusing every other
one through a `default`. `.ready` was not in it. So a **successfully analysed
project could be neither analysed nor re-analysed**: the context menu offered
neither verb, and the Project menu showed Re-analyse permanently dimmed. Two
surfaces agreeing, both wrong, exactly as written.

`a1de4e51`'s own message names the target state in as many words — *"the one state
where Analyse is a measured no-op — analysed, nothing new — is exactly the state
this belongs in"* — while the switch it shipped excluded that state.
`.completedPartial` and `.partial` were excluded the same way, so the two states
most likely to *want* a rebuild were the two most reliably refused.

**Why nothing caught it.** `AnalyseAffordanceTests` covered "is there work to do"
thoroughly and passed throughout, because every one of its cases left `state` at
its `.idle` default. The state axis had no coverage at all. A green suite is not
evidence about an axis it never varies.

**As built.** One exhaustive `pipelineIsFree`, no `default`, shared by both verbs
so they cannot drift apart about when a run is possible. It refuses exactly the
four states where a run genuinely cannot start — `.scanning` (the manifest read
has not resolved), `.running` / `.queued` (single-slot FIFO), `.unreachable` (the
folder is not there) — and permits every terminal state. A new `PipelineState`
case must now be classified there rather than inheriting a refusal by falling
through. Pinned by `PipelineFreeGateTests`, six of whose cases fail on the
pre-fix tree.

**This was the second of three locks on the same door.** The first was the drift
gate measuring a different thing from the predicate it fed
(`design-desktop-project-status.md`, the retired `lastPipelineRunAt` trap); the
third is §6.2's sheet route, which never reached the shipped sidebar at all.
Any one of them alone was enough to make a Finder-added recording a dead end,
which is why fixing two of them still left the third invisible.

### 6.2 The Finder-side path dead-ends — **partially shipped 19 Aug 2026**

There are three ways new interviews reach an existing project. Two are wired:

| Route | Folder-shaped | File-subset |
|---|---|---|
| Drag-drop onto the row | ✅ copies, folds in on next Analyse | ⚠️ copies, then the toast |
| **File ▸ Add Files…** | ✅ same path | ⚠️ same toast |
| **Added in Finder** | **⛔ dead end** | **⛔ dead end** |

The third has no drop event and no menu action to hang off — which is precisely
why `ProjectFolderWatcher` exists. It fires, the row shows `+N unanalysed`, the
pill opens `NewFilesSheet`… whose only button is **Close**. `NewFilesSheet.swift`
concedes this in its own header: *"Retire when EITHER (a) incremental processing
lands…"*.

So the app detects the situation, reports it accurately, and offers nothing.

**This is not a missing verb.** For a folder-shaped project, Analyse already
does the incremental work. It is two smaller things:

1. **The sheet needs a primary action** — the thing it is describing. Today a
   researcher who opens it to act must close it and find the action elsewhere.
2. **The control needs to say what it will do in this state.** "Analyse" gives
   no clue whether edits survive. Labelling it for the state — *Analyse 3 New
   Files* — is the same command, named honestly. That is a label, not a feature.

Sequencing note: fix the dead end before adding a menu item. A sheet that can
act on what it reports may make the extra context-menu entry unnecessary.

> **Re-read 21 Aug 2026 — one of the two fixes above never reached the shipped
> sidebar, and this section recorded both as done.**
>
> **(1) The sheet's primary action is unreachable.** `NewFilesSheet` did gain its
> Analyse button, but the only thing that opens it in watcher mode is
> `openUnanalysedSheet`, wired from `ProjectRow.swift:441` — the **SwiftUI** row,
> which is the flag-off path being deleted. The AppKit outline that actually
> renders the sidebar never wired it, so `NewFilesSheetSource.watcher` cannot be
> reached in the app anyone runs. The fix this section describes is live code on a
> surface no one sees. `desktop/CLAUDE.md` warns about exactly this for context-menu
> items ("added only to the SwiftUI menu never appears"); it is broader than menus.
>
> **(2) The label recommendation was reversed without a note.** Item 2 argues for
> naming the control for its state — *Analyse 3 New Files*. The sheet ships
> `desktop.menu.project.analyse`, one word, with a comment justifying cross-surface
> consistency instead. That is a defensible call and §4.1's matrix already records
> the shipped shape; what was missing is that this section still reads as though its
> own recommendation had been taken.
>
> **Where it landed.** The dead end is now closed by the *menu*, not the sheet:
> §6.1a's gate fix plus the drift-gate fix make **Analyse** appear on a drifted
> project, which is the verb this section wanted the sheet to carry. That inverts
> the sequencing note below — which supposed the sheet would come first and might
> make the menu entry unnecessary. The opposite happened, and the surviving half is
> the better one. The sheet is now scaffolding with no route, and its own header
> already asks to be retired; the settled direction (21 Aug) is to retire it rather
> than port it, since a list of files is a data view and the popover is reserved for
> failure diagnostics.
>
> **Amended 27 Aug 2026 — the popover's scope was wider than this line assumed,
> and the sheet is now replaced rather than merely unwired.** "Reserved for
> failure diagnostics" described where the popover had got to, not where it may
> go. Its defining property was never the *category* of the message but the
> *purpose*: **attention, plus detail that has no other home.** Errors were
> simply the first and loudest population of that set.
>
> The operative argument is the one this section already implies without stating:
> **a context menu shows verbs and cannot show a list.** So "which four files are
> new" has nowhere else to live, and a modal is the wrong price to pay for
> reading it. That also answers the discipline this doc was protecting — the
> popover was kept from becoming a control surface *because right-click already
> does controls*, and a file list does not compete with right-click, because
> right-click structurally cannot express it.
>
> Shipped as `ProjectFilesPopover`, opened by the row's ⓘ / ⚠ glyph, listing both
> deltas as labelled sections with **Analyse** in the header. `NewFilesSheet`'s
> watcher mode is unreachable from the shipped sidebar again and its retirement
> conditions are unchanged; only `.copy` mode still has a live route.
>
> **The scope rule, stated so the next person reads it rather than re-derives
> it:** the popover is the row's non-modal detail surface. It may act on **the
> thing it is showing** and nothing else — general project verbs stay in
> right-click. `Show Log` and `Copy details` already obey this; **Analyse**
> joins them.

### 6.3 The detail pane says "add files" to a project that has files — **shipped 19 Aug 2026**

The same defect as §4.1, in the other surface. `dragInterviewsPane` was shown for
any folder-shaped project whose pipeline state is `.idle` — "has never produced
a report" — with no knowledge of whether the folder is empty. So a project
holding two `.mp4`s read *"Add interview recordings or transcripts to get
started."*

Before `canAnalyse` learned to check, both surfaces were wrong together and
looked coherent. Fixing only the menu made the app contradict itself on screen:
the menu offered **Analyse** while the pane said there was nothing to analyse.
The menu was the half that was right, so the pane was brought to it rather than
the other way round.

**Three states, not one:**

| Condition | Copy | Action |
|---|---|---|
| Never run, **no files** | "Drag Interviews Here" + the existing description | — |
| Never run, **files present** | **"6 files to analyse"**, no description | **Analyse** |
| Path empty | "Drag Interviews Here" | — |

**Why "files" and not "sessions".** Files are what we know before stage 1;
sessions are what `group_into_sessions` decides. A folder of six files from a
Teams export can be three sessions (same-stem merge, Zoom local folders), so a
session count here would be a prediction the sidebar could then contradict —
the app disagreeing with itself about the size of the study. Counting files and
calling them files cannot be falsified. It is also the established vocabulary
for this moment: `unanalysedSheetTitle` is already "Unanalysed files in
{{project}}", and the `+N unanalysed` pill counts files too.

**Count the ingestable ones**, using the same filter as `hasIngestableFiles` —
otherwise a folder with five recordings and a `notes.txt` promises six and
analyses five. Needs `_one` / `_other` plural forms, following
`unanalysedSubtitle_one`/`_other`.

**The description line is cut, not rewritten.** With an Analyse button below it,
a sentence explaining how to get started restates the control beside it.

**As built.** `UnanalysedState.ingestableFileCount` replaced the boolean the
menu had been using, and `hasIngestableFiles` became `count > 0` — one
measurement, so the number the pane promises and the flag the menu gates on
cannot drift. The count is taken from the raw enumeration before any drift
logic, minus companion types; since decision #111 (21 Oct 2026) the selection
is `run`'s own (`ScanSelection`, subfolders three deep, pinned to
`iter_scanned_files` by `tests/fixtures/scan-selection-contract.json`), where it
was the top level only and a study in participant folders read "Drag Interviews
Here". The pane reads it through `ContentView.filesToAnalyse`, whose one deliberate
divergence from `hasWorkToDo` is that **unknown resolves to the drop target
rather than to a count** — hiding a menu item leaves no way forward, but the
pane's alternative is not a dead end, and a pane that guessed a number would be
asserting something it had not measured. The button reuses
`desktop.menu.project.analyse`, so the pane and the menu say the same word.
Plurals are `desktop.chrome.filesToAnalyse_one`/`_other` across the 21 full
locales.

---

## 7. Open questions

- ~~**Does the confirmation count, or estimate?**~~ **Settled — it counts.**
  `CurationCountsReader` runs nine `COUNT(*)`s (the original five plus hidden quotes, transcript edits, speaker choices and removed badges, N131) against the project database at
  the moment of asking, and zero-count kinds are omitted from the list. The
  argument recorded here (a terse modal measures) is the one that won.
- ~~**Should Re-analyse offer to keep the codebook?**~~ **Settled for now** —
  §3.3 already says so, and this line contradicted it. Nothing is kept, because
  the mechanism is a set-aside that is discarded once the run succeeds. What stays open is whether Re-analyse should
  *learn* to preserve the codebook, which is a feature and a methodology call;
  `design-incremental-analysis.md` §"What's immutable" is still where that
  lands.
- ~~**Which way should the confirmation's buttons read?**~~ **Settled 22 Aug 2026
  — the sheet was wrong on three counts and is fixed.** It put
  `.keyboardShortcut(.defaultAction)` on **Cancel** and `role: .destructive` on
  the confirm button. Apple's alert guidance says: don't make Cancel the default;
  always place the default on the trailing side; and reserve the destructive
  style for actions people did *not* deliberately choose — Empty Trash is their
  example of exactly this case, and there the convenience of Return-to-confirm
  wins. All three followed from the first. **As built now:** Cancel leads with
  `.cancelAction`, **Re-analyse** is the trailing default and carries no
  destructive style, so Return confirms. _(Superseded 18 Dec 2026, `583fe657f` "re-analyse:
  the confirm is red when work would be lost, blue when only cost is": the trailing default is
  `role: .destructive` and filled red when the loss list counts something or the count could
  not be taken, and the plain blue default only when the sheet warns about time and model
  cost; `ReAnalyseConfirmSheet.swift:104-107` and `:181-190`. Order and keys are unchanged.)_ Two other confirmations in the app
  already conformed (`ContentView.swift`'s Locate-error alert;
  `AccountsSettingsView.swift`'s Disconnect, whose comment cites Empty Trash) —
  this sheet was the outlier of three, and the only one that hand-rolls its
  button row instead of using a native `.alert`. Before/after in
  [`mockups/reanalyse-sheet-pixels.html`](mockups/reanalyse-sheet-pixels.html).
- ~~**Does a long project name wrap or truncate in the confirmation title?**~~
  **Settled 22 Aug 2026 — it wraps, in full, no ellipsis.** The title carries no
  `.fixedSize` while the line beneath it does, and that asymmetry looked like the
  scar of a past truncation. It isn't: rendering the layout chain through
  `ImageRenderer` with and without `.fixedSize(horizontal: false, vertical: true)`
  on the title produces **byte-identical** images, so the modifier is a no-op on
  this layout and its absence is not a latent bug. The sheet grows 16pt to hold
  the second line (420 × 330.5pt, against 314.5pt for a short name). Render in
  [`mockups/reanalyse-sheet-pixels.html`](mockups/reanalyse-sheet-pixels.html).
- ~~**What happens to a project mid-re-analysis that fails?**~~ **Answered
  22 Aug 2026 — and the row was wrong, by a guard order rather than by the state
  machine.** It lands in `Empty` as predicted, but the reason it *stayed* there
  was a defect: `parseManifest` returned `.idle` at its manifest-missing guard
  without consulting the events log sitting beside it. `--clean` deletes the
  manifest and the pipeline writes a new one only *after* ingest
  (`pipeline.py:652` runs `ingest()`; `write_manifest` is at `:672`), so every
  re-analysis passes through a window where `run_failed` is on disk and the
  manifest is not — and ingest is where §5.2's batch-killing failures live. In
  that window the row rendered `.placeholder`: silent, and — because
  **Show Diagnostics…** is gated on the failure state — with the recorded cause
  unreachable through the UI at the same moment. Fixed: a missing manifest now
  falls through to the events log with `stagesComplete: []`. Two rows drawn side
  by side in
  [`mockups/analysis-lifecycle-states.html`](mockups/analysis-lifecycle-states.html)
  §"The morning after a failed re-analysis".
