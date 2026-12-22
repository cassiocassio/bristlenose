---
status: current
last-trued: 2026-12-22
trued-against: HEAD@main on 2026-12-22
---

_Trued 22 Dec 2026: Delete Session shipped in 0.50.0, so the journal's shape is now a released format; the deferred list is still open as of 0.50.1; `eddffbda5` recorded._

# Delete Session

**Status:** built 18 Dec 2026 (`87c404761`, "one session leaves the study, its files go to the
trash"), on the CLI, the serve, the browser and the Mac. Cross-process exclusion and recovery
were rebuilt on 19 Dec: §"Concurrency and recovery (19 Dec 2026)". The UX shipped is the
mockup's (`docs/mockups/missing-recordings-keep-sessions.html` §3), owner-approved; R2 and R3
were not built (§"Build plan"). Parent: plan step 3a in `docs/design-schema-evolution.md`.

> **Trued 19 Dec 2026.** The status line said "plan, not built" after the build; the
> concurrency rows below said "no lock in v1" after one shipped. "The operation" is the
> pre-build plan: where it departs from what shipped, §"Build plan" is the record.

## Why

A researcher could not delete one interview. The only way was to take the recording
out of the folder by hand and run Analyse again, and that same path deletes, by
accident, every other session whose recording is away (step 3a). Once 3a lands, an
explicit delete is the only way a session is removed, and it is the
consent-withdrawal path. Owner: "we need to offer this in the simplest and most
reliable way".

## Owner rulings (17 Dec 2026)

1. It is **Delete Session…** (the session is destroyed: Delete, not Remove).
2. It deletes the session's transcript, quotes, curation, record and every file
   Bristlenose made from it.
3. It moves **every file the session was made from** to the Mac's Trash: recordings,
   separate tracks, platform transcripts, chat logs. The folder is the study: no
   hidden "skip this file" list.
4. A file that won't go to the Trash is moved into **`Deleted by Bristlenose`** at the
   top of the project folder instead. The file scan skips that folder by name. No
   "deleted immediately" path, and no Trash of Bristlenose's own.
5. One gesture and one confirmation. No new run, no model call, and the next Analyse
   doesn't bring the session back.

## Evidence

- **Trash probe** (17 Dec, `FileManager.trashItem`, plain and sandboxed): worked on the
  internal disk, an external APFS drive, iCloud Drive, Dropbox and OneDrive. Asking for
  the Trash first (`url(for: .trashDirectory, appropriateFor:)`) said "not supported"
  for Dropbox, OneDrive and the drive where the move then worked, so the only check is
  to try. Untried: a network share, FAT/exFAT, a read-only folder, and the packaged
  sidecar (the sandboxed probe had temporary-exception entitlements, not the app's
  bookmarks).
- **What lists a session's files today: nothing, completely.** `SourceFile` holds the
  named recording (`importer.py:1025-1040`); `ingest-facts.json` holds `source`, the named
  media only (`readable_chain.py:455`); the registry holds identity and a primary-file
  fingerprint. Only ingest's own grouping (`s01_ingest.group_into_sessions`) knows the
  whole group, and chat logs and other unknown extensions fall outside it.
- **The importer rebuilds sessions from files** on every import: transcript headers plus
  the quotes in `screen_clusters.json` and `theme_groups.json` (`importer.py:576-586`).
  Deleting database rows alone is undone at the next serve start.

## How the plan was made

Claude wrote a plan first; Codex wrote one blind from a clean copy of HEAD, with the
same brief and rulings; Claude checked Codex's claims in the code. Agreement: one
shared Python operation, preview then commit, refuse while work is running, reuse the
existing pruning, test that the session doesn't come back across an import and a run.
The rest:

| Question | Claude | Codex | Ruling | Why |
|---|---|---|---|---|
| Who moves files on the Mac | Swift (`trashItem`) | Python, `trashItem` through PyObjC | **Python**, gated on a probe of the packaged sidecar; Swift only if that fails | The sidecar ships the `apple` extra, whose PyObjC Vision and Quartz bring Foundation (declare `pyobjc-framework-Cocoa` outright); one mover for Mac, browser and CLI. A CLI installed without `[apple]` has no PyObjC: decision 4 |
| Durable intent | the run's `removed_by_run_at` stamp | an operation journal table | **A small `session_deletions` table**, one migration | 3a retires the stamp's authority; a borrowed stamp can't be told from a run's |
| Which files | ingest's grouping at delete time | a new ownership record in the database, backfilled | **Ingest's grouping at delete time**, set-aside and folded files included, plus a Zoom folder's companions; refuse what can't be attributed | The folder is the authority; a backfilled record is a second truth to keep in step |
| A file that won't move at all | move the others back, stop | stay incomplete, resume | **Move the others back, stop** | A clean "nothing happened" beats a visible half state |
| Concurrent writers | refuse during a run or AutoCode | a new cross-process lock, generation fencing | **Refuse while busy**; no new lock in v1 (**reversed 19 Dec 2026**: a kernel lock shipped, §"Concurrency and recovery") | Covers the paid cases; a lock across every writer is its own project |
| Commit's input | the session id | ids plus a generation-bound token | **Id plus the preview's inventory digest**; a mismatch refuses | Files changed since the sheet opened can't be moved by a stale yes |

Taken from Codex, each checked in the code:

- `TagPromptDecision` has a `quote_id` foreign key (`models.py:183`) and no cleanup
  deletes it: a pre-existing gap in `_cleanup_stale_data` (fix on its own).
- `_PER_SESSION_DIRS` (`pipeline.py:1319`) omits `scene-strips/` and `turn-frames/`: a
  removed interview's strips stay today (pre-existing; fix on its own).
- `shoal-feed.jsonl` holds sampled transcript words (`shoal.py:1`).
- The registry numbers new sessions from the highest surviving id
  (`session_registry.py:325`): keep the deleted session's number, drop its paths,
  fingerprints and speakers, or the next session reuses `sN`.
- Deleting must make **zero model calls**, and a startup must not either: the Signals
  snapshot is rebuilt by its arithmetic, and elaborations that mention the session are
  dropped, not regenerated (`app.py:93`, `_schedule_missing_signal_snapshot`).
- A **canary test**: plant a unique word in the session's transcript, delete, and
  search the whole output folder and database for it.
- Mockup states for busy, a file sent to the bin, and the last session.

Rejected from Codex: an ownership table with a backfill, a cross-process lock and
generation counter (the lock shipped on 19 Dec 2026; the counter did not), secure deletion and compaction (decision 13), and scrubbing exports
and set-aside trees in v1 (owner decisions below).

## The operation

> **The pre-build plan (17 Dec 2026).** It shipped with departures: no `session_deletions`
> table (a journal file instead), static outputs deleted rather than re-rendered, and the
> browser dialog `DeleteSessionDialog.tsx` rather than `ConfirmDialog`. §"Build plan" and
> §"As built" are the record; the plan stays as the reasoning.

One module, `bristlenose/session_deletion.py`, called by a serve route (Mac and
browser) and by the CLI.

1. **Prepare** (moves nothing). Run ingest's grouping over the folder, match the group
   to the session through the registry, and list: every file, with set-aside ones
   marked; the counts (quotes, starred, tagged, edited); and a refusal if a run, an
   AutoCode or elaboration pass, or an export is in progress, or a file can't be
   attributed to this session alone. Returns the list and its digest.
2. **Commit** (id and digest). Re-run prepare; a different digest refuses. Write the
   `session_deletions` row.
3. **Move the files**: each to the Trash; one that won't goes to
   `Deleted by Bristlenose/`, keeping its relative path and never overwriting. If one
   won't go there either, move the moved ones back and stop with nothing changed.
4. **Purge what Bristlenose made**: `prune_stale_session_files` (with `scene-strips/`
   and `turn-frames/` added); filter the session out of every intermediate JSON the
   register names; the registry, `carried-starts.json`, `people.yaml`, the manifest's
   per-session entries, `pii_summary.txt` entries, `shoal-feed.jsonl`. Each write atomic.
5. **Delete the rows** in one transaction: the existing cleanup's list plus
   `TagPromptDecision`, people no other session uses, and the session's Signals
   elaborations; then the pre-upgrade copies.
6. **Re-render the free outputs** (report `.md` and `.html`, `analysis.html`,
   `codebook.html`), or delete them if that fails: they hold the participant's words.
7. **Finish**: the row keeps no paths. The summary says what went where, and names the
   bin folder if it was used.

A serve start finishes an unfinished row before it imports (and after a crashed run's
backup is reclaimed, which happens first). A crash in step 3 leaves the row at "moving"
with each destination recorded; the start moves them back. (As built: the journal file, and
when a file can't go back the delete is finished instead, §"Concurrency and recovery".)

**The next Analyse** doesn't find the files. Put Back from Finder makes the recording a
new session, which costs a run: honest under "the folder is the study".

## Surfaces (as approved, 18 Dec 2026)

- Sessions grid: a grey trash on hover and focus at the row's right; hidden in an export.
  - **In the Mac app it is the real SF Symbol `trash`**, by the path the lens icons already take (`78ab7a14b`, `ReportSymbolImages.swift` → `window.__BRISTLENOSE_REPORT_SYMBOLS__` → `Icon.tsx`, a mask painted in the text colour). The browser falls back to Lucide `Trash2`, as a new `delete` concept in `Icon.tsx`. Two changes to that path: its list is keyed by sidebar lens, so it takes a symbol name for a non-lens icon; and it draws at 15 pt for the transcript gutter, so the grid's size goes with the name.
- Mac: "Delete Session…" on the row's context menu too; one sheet. **Delete is the default and
  solid red, Cancel grey, as Calendar's "Delete Only This Event"** (owner, 18 Dec 2026). It had no
  default and no red until then, from a reading of the HIG that Apple's own Tahoe alerts don't follow.
- **Native on the Mac, everything but the row's icon** (checked 18 Dec 2026; owner: "good", 18 Dec):
  - **The context menu is already native:** `ReportContextMenu.swift` builds an `NSMenu` from the
    place the page reports (`frontend/src/utils/contextPlace.ts`, a session's number or filename
    already gives Open Transcript). Delete Session… is one more command there, and dims the
    native way while busy.
  - **The confirmation is a SwiftUI sheet**, sibling `ReAnalyseConfirmSheet.swift`: same layout,
    Delete the red default (above), its icon `Image(systemName: "trash")` at the sibling's size 26,
    `.secondary`. The row's trash and the menu item open it (Project ▸ Delete Session…, R2, was
    not built): the
    web page asks through the bridge, and never draws a confirmation of its own inside the app.
  - **The bin notice is a SwiftUI sheet** too, `Image(systemName: "folder")`, Show in Finder and OK.
  - **Only the row's trash is web**, so only it needs the symbol hand-off above.
- Browser: the same sheet as a `ConfirmDialog`; the bin notice there is open (decision 6).
- CLI: `bristlenose delete-session <folder> <session>`, a counted prompt, `--yes`.
- Not the toolbar's sessions popover (a chooser).

## Tests

- **Outcome, Python:** a multi-session study; delete one; after a serve restart and
  after a run with the paid stages stubbed, it is absent from files, rows, routes and
  the registry, and every other session is unchanged. The canary word appears nowhere.
  The last session too.
- **Crash injection** after each step, then a start: converges, no model call.
- **Mover:** the Trash; a failing Trash falls back to the bin; a failing bin moves the
  others back. Through the packaged sidecar once, by hand.
- **Scan contract:** `Deleted by Bristlenose` skipped, a row in
  `tests/fixtures/scan-selection-contract.json`, Python and Swift.
- **Surfaces:** no control in an export; one confirmation; mutation-prove each fix.

## Build plan (18 Dec 2026, under the owner's `/goal`: "plan, build, fable review, fix, report")

Built without pausing for the owner, so every open choice took the recommended default and every
departure from the plan above is written here, with why.

**Departures from "The operation":**

- **No `session_deletions` table.** Step 3a's supersedes note already makes `removed_by_run_at` the
  record "written by the researcher's removal", and the importer's `_cleanup_stale_data` deletes
  every row of a stamped session that is gone from the files (quotes, curation, segments, speakers,
  orphan people, layout edits, boundaries, then the pre-upgrade copies). So the delete stamps the
  session and re-imports: one tested cleanup, not a second. Crash safety for the file moves is a
  journal file, `.bristlenose/session-deletion.json` (registered), written before the first move with
  each destination, removed when the delete is done. No migration, so no schema risk.
- **The last session** can't go through the re-import: with no transcripts left, `_missing_output`
  keeps everything (it guards a half-copied folder). Then the cleanup is called directly with no
  current sessions, which is the same code with the same meaning.
- **Static report files are deleted, not re-rendered** (`bristlenose-*-report.html/.md`,
  `analysis.html`, `codebook.html`, `sessions/transcript_sN.html`): the static render is a sealed
  byproduct, serve mode is the report, and the next Analyse writes them again. They hold the
  participant's words, so they can't stay.
- **Intermediates are filtered in place** (every list item carrying the session's id, every map keyed
  by it), and the manifest follows: a stage or session record holding a rewritten file's old hash
  gets the new one, and the session's per-session records go, so the next Analyse trusts its caches
  for the other sessions. Clustering and theming may still run again at the next Analyse, as they do
  today when a recording is removed; the delete itself calls no model.
- **`pii_summary.txt` and `shoal-feed.jsonl` are deleted whole**: neither marks which session a line
  came from. The summary is rewritten by the next redacting run; the feed is the in-run animation's.
- **Signals**: every stored snapshot is rewritten through `filter_snapshot_to_counted` (arithmetic,
  the reader's own filter), and the project's elaboration cache is emptied (it can't say which
  quotes its prose drew on). No startup model call follows: a snapshot still exists.
- **The database is vacuumed** after the delete, best effort, so the deleted words don't sit in free
  pages; the canary test reads the file's bytes.

**Open owner decisions, defaults taken:** 1 build the delete now, 3a's run side stays separate;
2 `clips/` left as the researcher's own; 3 set-aside trees left; 4 a CLI without PyObjC uses the
bin folder always (no new dependency); 5 generated prose left; 6 the browser's bin notice is the
existing toast. Not built: R2 (Project ▸ Delete Session…) and R3 (Re-analyse's default button), not
approved. Copy: the mockup's string plan as drawn, plus one sentence it lacks, for a session with no
files left to move ("Its transcript and its N quotes are deleted from this study."): flagged for the
owner.

**Slices:**

1. `bristlenose/session_deletion.py`: `prepare` (ingest + registry, read-only; the session's files with
   set-aside ones marked, Zoom-folder companions, curation counts, refusals, digest) and `delete`
   (journal, move, purge, stamp, rows, Signals, vacuum, journal gone), `finish_unfinished` (a start
   moves an unfinished move back). Mover: PyObjC `trashItemAtURL` when importable, else the bin folder;
   rollback. Scan skips `Deleted by Bristlenose` (Python and Swift, contract row). Tests: outcome,
   canary, last session, crash, mover, scan.
2. CLI `bristlenose delete-session <folder> <session>` (counted prompt, `--yes`), README, man page.
3. Serve: `GET …/sessions/{sid}/deletion` (the preview) and `POST …/sessions/{sid}/delete` (id + digest),
   refusing while busy; a start finishes an unfinished delete before it imports.
4. Web: the row trash (SF Symbol in the app, Lucide in the browser), a `ConfirmDialog` in the browser,
   the bridge to the native sheet in the app; locale keys in all 21 locales.
5. Mac: `DeleteSessionSheet` (sibling of `ReAnalyseConfirmSheet`; Delete the red default since 18 Dec), the context-menu
   command, the bin notice sheet.

**As built (18 Dec 2026), where the surfaces settled a detail the plan left open:**

- **The browser's confirmation is `DeleteSessionDialog.tsx` on the shared `Dialog`**, not
  `ConfirmDialog`: `ConfirmDialog` has a primary button, and the shared `Dialog` gives Return to
  `.bn-btn-primary`. Delete is a plain `bn-btn`, focus starts on Cancel, so Return deletes nothing.
- **The page asks; the Mac decides.** In the app the row's trash posts `project-action`
  `delete-session`; `BridgeHandler.askDeleteSession` (also reached from the context menu) is
  observed by `DeleteSessionPresentation` in `DeleteSessionSheet.swift`, which reads the preview,
  shows the sheet, posts the delete and then the bin notice. A preview refused (a run started) or
  a failed delete shows an alert titled `deleteSessionNotDeleted` with the reason
  `deleteSessionWhy.<code>` beneath (a toast with the same title in the browser); a code with no
  sentence, or no answer at all, falls back to `deleteSessionFailed`. The codes are Python's
  (`REFUSE_*`, the route's `files_not_moved` and `files_stranded`), and `tests/test_session_deletion_wording.py` holds
  the sentences to them (18 Dec 2026).
- **The context menu learns of the row from the page**: a Sessions row carries
  `data-bn-session-row` (`{id, busy}`, app only), read into the right-click target's new `session`
  field (`tests/fixtures/context-target-contract.json`). Delete Session… comes last, after the row's
  Open Transcript items, and is dimmed (no action) while `busy`.
- **Busy** on the page is: a pipeline run in progress (the condition poll's `latest.state`,
  `useRunInProgress`), an AutoCode or catch-up job in the activity store, or any
  row not yet readable. Signals generating its cards is not on the list: only the Signals page
  knows it, so that case is the serve's refusal, whose alert says why. Until 18 Dec 2026 the list
  read `useSignalWorkingOpen`, which is the cards' metrics-chart preference, not work: anyone who
  left the chart open never saw the trash, on any study, across relaunches. The trash is not drawn then, its box kept (`bn-session-delete-reserved`,
  hidden) so the file cell doesn't reflow when the work ends; the serve refuses anyway. A run was
  missing from this list until 18 Dec 2026: past transcription every row is readable, so the trash
  showed and the serve refused with a bare "wasn't deleted".
- **Refresh**: the POST bumps the serve's data version, so every window's condition poll refetches;
  the window that deleted refetches at once (the web dialog calls `bumpRefreshKey`, the Mac sheet
  sends the `sessionDeleted` menu action).
- **Registered**: `session-deletion-journal` and `deleted-by-bristlenose` in
  `bristlenose/data/persisted-files.json`, and since 19 Dec `study-lock`.
- **Every start finishes a cut-off delete first**: a serve start, `delete-session`, and `run` and
  `transcribe` (`_finish_cut_off_delete`, for the study's own output folder only), so a run never
  reads a half-moved session's remaining files as the session. `analyze` reads transcripts only and
  does not. (**Superseded 19 Dec 2026:** `analyze` holds the study's lock and finishes one too, and
  `delete-session` recovers only when a journal is there, §"Concurrency and recovery".)

**Review, 18 Dec 2026** (an independent review of the build; each fix below has a test that
fails without it):

- The discussion record (`discussion.json`, keyed `session` and listing sessions by `id`) is
  filtered like every other stage output; before, the Discussion lens kept the deleted quotes.
- The database delete never reports success it didn't make. The importer is used while any
  transcript remains; otherwise its cleanup runs aimed at the one session (its quotes marked
  unimported, a cut-off before any real import), so a study whose other sessions lost their
  transcripts keeps their quotes. If the session's rows survive, the delete raises and the
  journal stays.
- Freed database pages are zeroed as the rows go (`secure_delete`), so the words do not wait on
  the VACUUM, which can fail while another connection reads.
- The journal names each file before it moves; any exception from the Trash undoes the moves;
  a file that can't be put back keeps the journal (`finish_unfinished` returns `stranded`).
  (**Superseded 19 Dec 2026:** recovery then finishes the delete, §"Concurrency and recovery".)
- An unreadable run state refuses the delete; a journal that is not an object is set aside; a
  start that can't finish a cut-off delete still opens the study.
- In a running serve, a purge that raised is finished by the next preview, under the route's
  lock; the delete is a `busy` kind while it runs, so the Mac doesn't stop the serve mid-purge.
- The per-session folders are swept again after the rows go, for a scene-strip or Screens pass
  that was reading the recording (those passes are not busy kinds).
- Cancel and Escape wait while the delete is posted, on the web dialog and the Mac sheet.

**Open after the review:**

1. **Failure copy after a partial delete.** `deleteSessionFailed` says "Nothing was changed".
   That is false in one narrow case: the files moved and the purge raised (or the Mac's request
   timed out). The study finishes the delete at the next preview or start. A second string,
   or a change to this one, is the owner's call.
2. **A browser serve without the Mac's Trash** (a CLI install without `[apple]`, Linux) moves
   every file to the "Deleted by Bristlenose" folder, but the dialog says "moved to the Trash".
   Needs a preview field and alternative wording (owner's call).
3. **The CLI and a serve on the same study at once.** `delete-session` cannot see the serve's
   AutoCode or Signals work, and does not bump its data version; a cross-process lock is out of v1.
   (**Partly fixed 19 Dec 2026:** a run and a delete now exclude each other through the study's
   lock. Still open: a serve holds the lock only across its import, so the CLI still can't see
   its AutoCode or Signals passes, nor bump its data version.)
4. **The log keeps source file names** (often a participant's name) after a delete; so does a
   set-aside `.unreadable` journal.

## Concurrency and recovery (19 Dec 2026)

Built over one night of review rounds (`d8aeb0dcb` to `1dbed99ee`), each fix with a test that
fails without it and a mutation that proves the test.

- **One study lock, held by the kernel** (`bristlenose/utils/study_lock.py`): a `flock` on
  `.<output-name>.lock` beside the output folder, never removed, registered as `study-lock`.
  `run`, `transcribe` and `analyze` hold it shared for the whole process (dropped before a
  terminal run serves its report). A delete takes it exclusive and never waits: a run holds it
  for hours. Recovery takes it exclusive and waits up to 60 s. A serve start holds it shared
  from its look for a journal through the end of its import. Where `flock` is missing or the
  disk refuses it, everything runs unlocked, with a warning.
- **Why a kernel lock and not a claim file:** a claim file (`ed0af48d8`) lived an hour. A file
  built from existence and process ids can be found dead, stale or reused; a kernel lock is
  released when its holder dies, whatever killed it. Don't bring back a pid or claim file.
- **Taken, then looked**: every check runs under the lock, so nothing can fall between a look
  and an act. A run that recovers a journal looks again after it retakes the lock (another
  delete may have started and died while nothing was held), at most three times, then refuses.
- **The lock is named from the output path as given, not the resolved one**: a resolved name
  let `run --clean` on a linked output lose its own lock when the stash moved the link
  (`8b2aa4751`, reverted in `5da3b1977`). A hold is dropped by the name it was taken under.
  Open: `--output <real path>` against a delete through the study's link takes two locks.
- **A delete whose files can't all go back is finished** (owner, 19 Dec 2026): when recovery
  finds a moved file gone (the Trash emptied, a file removed), it marks the journal `forward`,
  moves the session's remaining files to the bin folder, and purges the session, as the
  researcher asked. "Remaining" means the files the delete recorded in its first journal write
  (`files`, from the preview), never a fresh look at the folder, which has lost some of them by
  then and can read another interview as this session (`99a178d4f`). A journal with no `files`
  is never finished forward: it is kept, and the study refuses with "A session is being deleted
  from this study." No released build wrote a journal, so `JOURNAL_VERSION` stays 1. (As of 22 Dec
  2026 that no longer holds: 0.50.0 shipped Delete Session and writes version-1 journals,
  `session_deletion.py:51`. From now on a change to the journal's shape is a versioned change
  under R7 of `design-schema-evolution.md`.) A trashed file that could go back stays in the Trash; a file that won't
  move stays in place, and the delete goes on. Before, the journal stayed for good and every
  run refused the study. A live delete that fails this way still reports the failure; the
  next start finishes it.
- **Refusals** (CLI): a run during a delete, "A session is being deleted from this study. Try
  again once it has finished."; a delete during a run, "An analysis is running on this study.
  Delete the session once it has finished.", at once (`1dbed99ee`).
- **Before any file moves**: a database that won't open refuses (`fd0087aa5`), and so does a
  study another build upgraded (`f007b391b`). A paid pass that starts mid-delete waits for it,
  and fails if the wait runs out (`busy.wait_for_deletes`, `d8aeb0dcb`).
- **A report set aside by a crashed Re-analyse is put back first** (`28032258f`, measured as
  row 61): with `.bristlenose-output-previous` beside the output, the study on disk is the dead
  run's partial output, and a delete purged that while the report kept the session. A delete
  now runs the run's reclaim under its exclusive lock, then refuses with "The session's files
  changed while you were asked. Nothing was deleted." whatever came of it; the retry previews
  the report. It is in the shared delete path, so the CLI and the serve both take it. A backup
  kept for good (an incomplete carry) gets that refusal on every try: the wording is the
  owner's.
- **A link counts as present whether or not its target is there** (`_present`, `82f1130a8`):
  every move and look back uses it, so a link recovery put back is not read as lost.
- **Recovery bins a recorded file only while it is still that file**: each entry records its
  identity (size, modification time, inode, whether a folder) and whether it is under the
  study's folder, which recovery then finds it under as it is now. Something saved over a
  recorded path is left in place; a journal whose entries lack a path or identity is kept.
- **Recovery writes the journal only over the one it read** (`37b2ddce9`), as the removal
  already did. This narrows a race and does not exclude one: without `flock`, recovery is best
  effort (the fail-open ruling).
- **Open**: a file whose move was cut off before its destination was recorded (`to: null`) can't
  be found; recording the planned destination before a bin-folder move would close that for the
  bin folder, not the Trash (filed). The live failure's copy ("tries again the next time it
  opens this study") predates finishing forward: owner's wording.
- **Open, owned by the reclaim work**: once a reclaim puts a crashed Re-analyse's report back,
  the study's startup check refuses it ("An unfinished analysis was found, but the Mac that
  started it could not be verified."): the report carries the dead run's history without its
  PID file. Found while building `28032258f`; until it is fixed, that test's retry goes through
  the shared delete path rather than the CLI.
- **A rewritten file holds the bytes its hash was taken from on Windows** (`eddffbda5`, 20 Dec
  2026, "delete session: a rewritten file holds the bytes its hash was taken from on windows"):
  the atomic writer opened its temp file in text mode, so Windows wrote each `\n` as `\r\n`
  while the manifest recorded the hash of the text, and the next run saw a changed cache. It
  now writes with `newline=""` (`session_deletion.py:421-423`); a test simulates the
  translation so the Mac and Linux pin it.
- **Deferred from the 19 Dec review** (recorded, not built; still open as of 0.50.1):
  - **ds-6, from our own writer:** a file that vanishes, or can't be read, between the
    preview and the journal write is recorded with `id: null`, and a crash after that
    strands the journal for good (every entry must have an identity). Record a lost
    file's entry in a valid form, or drop it, before the first move.
  - **ds-7, permanent data loss:** the purge follows a parent link. If `transcripts-raw` is
    replaced by a link after a crash, the purge unlinks a file of the same name, such as
    `s2.wav`, wherever the link points, outside the study.
  - **ds-8, consent withdrawal:** a study copied to another volume before recovery has new
    inodes, so recovery reads a surviving recording as a replacement and leaves it, purges
    the session and clears the journal. The next scan ingests that recording as a new
    session: a participant who withdrew comes back.
  - ds-1: undo trusts whatever is at the bin-folder, Trash or source path now, with no
    identity check, so an unrelated file there is moved into the study.
  - ds-4: `st_dev` is missing from a file's identity (one line).
  - An undo that half-succeeds then finishes forward sends a file that could have gone back to
    the Trash into the bin folder instead.
  - Reserving the bin-folder destination before the move, so a cut-off move can be found.
  - Locking on Windows (`msvcrt`): there the delete and a run don't exclude each other.
  - The serve start's reclaim of a set-aside report (`reclaim_after_crash`) runs outside the
    study's lock.
  - Binding recovery to the database the journal was written against, and re-entrancy of the
    serve's `_settling`.
  - Holding a run's ingest back when a recorded file won't move to the bin folder, so it isn't
    read as a new session.
  - A journal written by a build before `28032258f` against a crashed Re-analyse's partial
    output is finished by recovery before the set-aside check runs. No released build wrote
    one. (As of 22 Dec 2026: every released build with Delete Session, 0.50.0 on, has
    `28032258f`, so this case can only come from an unreleased build.)
  - Without `flock`, two recoveries can abandon moved files with no journal (review, 19 Dec
    2026; best effort by the fail-open ruling). The schedule, as the review gave it: A's
    restore fails transiently, so A takes the forward path. B restores successfully and
    passes `_unlink_if()`'s comparison, but pauses before unlinking. A writes `forward` and
    bins the restored file. B resumes and unlinks A's journal. A's second comparison fails, so
    A returns without purging. The file is binned, the session remains, and no journal
    survives.
  - An undo still moves a file back to the path recorded at the delete, so a delete made
    through a link to the study since removed puts it back under the old path, not the
    study as it is now. Forward recovery finds files under the current study.
  - ~~Renumbering in a study with no `sessions.json`~~: a delete there left a gap the next
    run closed (a real `transcribe` made alpha s3 and gamma s4). `670080d3d` seeded the
    registry at the delete; review found it couldn't keep participant codes (the database has
    no speaker labels, so gamma's p3 became p2 and its quotes came back uncurated) nor a name
    shared across two folders. Replaced: a delete in a study with no registry refuses, and
    any run writes the registry, after which it goes ahead. It refuses with "files changed",
    which a retry won't change: the sentence is the owner's call. Only studies last analysed
    before 0.33.0 have no registry.
  - A recovery that finds no registry (a journal from before that refusal, or a registry
    removed by hand) keeps its journal and refuses for good, even where its moved files can't
    come back. No released build wrote a journal, so it has no way out yet. (As of 22 Dec
    2026 that reasoning no longer holds: 0.50.0 writes journals, so a researcher's study can
    reach this state, and a way out is owed rather than optional.)

## Related: the parked in-app Bin

`docs/design-delete-and-bin.md` (parked 16 Oct 2026) is a different thing: struck passages and deleted quotes, marked and never removed, listed in an in-app **Bin** with Put Back. Its ruling 1 names this feature as the real delete ("removing a recording … the honest unit, because it takes the video too"). Keep the words apart: the in-app place is the Bin; this feature's fallback is a Finder folder named "Deleted by Bristlenose" and is never called a bin in copy.

## Owner decisions

1. **Order against 3a's run side.** Recommendation: the same release, so the delete
   becomes the only way out at once.
2. **The researcher's exports** (`clips/`, which hold the participant's video):
   delete them with the session, or leave them as the researcher's own files.
   `screens/` are pruned already.
3. **Set-aside Re-analyse trees** (`.*-previous/**`): decision 12.
4. **CLI without PyObjC** (Linux, Windows, a Mac install without `[apple]`): a system
   recycle bin (`send2trash`, a new dependency) or the bin folder always.
5. **Generated prose** (section and theme descriptions) that may quote the
   participant: leave, or flag for rewriting.
6. **The bin notice in the browser.** The Mac shows a native sheet; the browser report has no sheet
   of its own for an after-the-fact note. A `ConfirmDialog` with one OK, or the existing toast.

## Out of v1

Undo inside Bristlenose (Finder's Put Back is the undo), several sessions at once, the
popover, a cross-process lock (shipped 19 Dec 2026, §"Concurrency and recovery"), secure
deletion (shipped as `secure_delete` plus a vacuum, §"Review, 18 Dec 2026").
