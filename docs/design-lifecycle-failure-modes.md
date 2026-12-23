---
status: current
last-trued: 2026-12-22
trued-against: HEAD@main on 2026-12-22, rows 61 and 63 only
---

## Changelog

- _2026-12-23_ — row 63: the LLM call log joins the guarded writers (`4d2f201ad`); the three export writers that still use `mkdir(parents=True)` are named as open. No row recounted.
- _2026-12-22_ — trued against 0.50.1: row 61 moved to designed out (`28032258f`, measured on a clone of a real study, then fixed); row 63 added and designed out (`196947aea`, a study moved to another volume while its serve ran was rebuilt empty at its old path). The score and "What can still trip us up" are marked as not recomputed; no row was recounted.
- _2026-12-19_ — trued for Delete Session only: row 60 added (designed out, by pointer to `design-delete-session.md`), rows 61–62 open (61 inferred from code, unmeasured), row 32 narrowed to its status half, row 54's xfail note removed. The score, "By how often" and "What can still trip us up" were **not** re-read in this pass and still name rows 27, 29–31 and 34 as open, which are designed out; recompute them before trusting them.
- _2026-11-10_ — row 59 added and designed out: a Re-analyse stopped or killed between setting the report aside and its first event left a backup that every later Analyse and every serve start refused as "the Mac that started it could not be verified", for good (QA study, 2 Nov; reproduced 9 Nov). The `try` that puts the report back now opens before the stash, with the run's signal handlers, and the stash writes an owner note into the report, so a run killed there is recognised as this Mac's and put back by the next start; another Mac's note is refused in its own words. A backup from an older build, with no note, is put back once its folder has been quiet ten minutes. Score recomputed: 46 of 59. Anchors: `SetAside` and `set_aside_owner` in `utils/output_backup.py`, `TestTheWindowBeforeTheRunStarts`, scenario `killed-before-first-event-put-back`.
- _2026-10-24, night_ — row 53 designed out (N133): the watcher's baseline of what the pool is attached to is read straight after `init_db`, not after the startup import, so a restore landing during that import is healed. Anchor: `test_a_restore_that_lands_during_the_startup_import_is_followed`, red before, red again with the baseline read late. Score recomputed: 45 of 58.
- _2026-10-24_ — row 32 measured and engineered (R114): a live run on another Mac, synced in, reads as a crash, and opening the study, an Analyse or the status on this Mac acts on that. Moved to *Open, engineered*; score unchanged. Anchors: `tests/test_run_on_another_mac.py` (four strict xfails and three controls).
- _2026-10-23, night_ — row 57 added and designed out (decision #129): a file that joined an analysed session (a `.vtt` beside its recording, a track or `.vtt` in its Zoom folder, a video beside its audio) replaced the transcript, re-paid the session, renumbered its speakers and doubled its curated quotes, or re-ran Whisper; it is now set aside and named. Row 58 added, open and engineered (decision #130, a known v1 limit): a recode out of participant and back. Score recomputed. Anchors: `pipeline._set_aside_late_files`, `SessionRegistry._held_primary`, `tests/test_late_file_set_aside.py`.
- _2026-10-23, later_ — fresh-eyes check of the above, four holes closed, score unchanged: a put-back carries the exports of a run tree already beside it rather than deleting them; `--clean` refuses while a replaced report's export is still to carry, where it quietly resumed instead; a settle, reclaim or stash holds an `flock` on the study folder, so the serve's reclaim at launch and a queue-restored run's no longer race; a delete cut short (`-discarding-…`) is swept by the next run and named by `status` and SECURITY.md; a replaced backup is marked, so a later reclaim never puts it back. Anchors: `_settling`, `_REPLACED_MARKER`, `leftovers_for` in `utils/output_backup.py`, `TestTheFreshEyesFindings`.
- _2026-10-23_ — the 22 Oct hold-back is gone (owner, decision 1b: Re-analyse is a deliberate fresh start). A `--clean` run replaces the report once it holds an analysed session, failed sessions or not; one that produced nothing puts it back, and its tree is deleted rather than kept. Row 54 reworded to the ruling; row 56 added and designed out (a plain run that swapped a kept attempt in discarded the report and the curation made on it since, unreleased); row 42 narrowed again. Score recomputed. Anchors: `output_backup.settle` and `holds_an_analysed_session`, `tests/test_cli_reanalyse_fresh_start.py`.
- _2026-10-22, evening_ — row 36 narrowed (decision #19): a `projects.json` set aside at launch is now said once, in a sheet alert, so an empty sidebar is no longer silent; the newer-build-as-damage half stays open and the score does not move. Anchors: `ProjectIndex.listWasSetAside`, `ProjectListSetAsideAlert` (`ContentView.swift`), `DamagedFilesTests`.
- _2026-10-22_ — _(superseded 23 Oct 2026, above)_ row 54 designed out (owner decision #13, option C): a `--clean` Re-analyse replaces the report only when every session was analysed; otherwise the report is put back and the attempt kept, and the next run without `--clean` finishes it (R109). Row 42 narrowed by the same mechanism. Score recomputed. Anchors: `resume_attempt` and `summary_left_sessions_unanalysed`, `tests/test_cli_degraded_reanalyse.py`.
- _2026-10-21, night_ — row 35 widened (decision #115): `wal_autocheckpoint=1` does not reach a star committed while another statement is in flight, because a checkpoint cannot pass a reader's snapshot and comes back only at the next commit. The Mac reads the `-shm` WAL index and confirms when it cannot vouch for the main file. Measured, not reasoned: three tests in `tests/test_serve_wal_visibility.py`. Anchors: `CurationCountsReader.walVouch`, `ProjectDBReadersTests`.
- _2026-10-21_ — row 55 widened: identical transcript files with no recording fold into one session too, the copy stated as `duplicate_transcript` (decision #97). Anchors: `TestDuplicateTranscript` in `tests/test_pipeline_duplicate_recording.py`, `TestDuplicateRecordings`.
- _2026-10-20, night_ — row 55 designed out: the same recording under two names was two sessions, transcribed twice and counted as agreement; the registry now folds the copy into the session that owns its bytes and states it as `duplicate_recording` (reliability wave 7, R49). Anchors: `tests/test_pipeline_duplicate_recording.py`, `TestDuplicateRecordings`, [design-project-identity.md](design-project-identity.md) §11a.
- _2026-10-20, evening_ — row 54 open: a degraded Re-analyse discards the previous report. Not fixed, because keeping the backup forces a decision about the next run; the decision's options are in the row. Anchors: `tests/test_cli_degraded_reanalyse.py` (strict xfail), `cli.py` run outcome block.
- _2026-10-20_ — row 35 designed out: the serve's connections now checkpoint after every commit, so the Mac app's `?immutable=1` curation count sees this session's stars and tags and **Re-analyse…** asks before discarding them. Found again by the 19 Oct reliability sweep and reproduced against the real serve. Score recomputed. Anchors: `PRAGMA wal_autocheckpoint` in `server/db.py`, `tests/test_serve_wal_visibility.py`.
- _2026-10-19_ — row 53 open: row 49's race, one step earlier. The serve records the files its pool is attached to after `init_db` and the startup import, so a restore landing during a slow startup import is recorded as attached while the pool holds the set-aside tree. Inferred from code, not reproduced. Score recomputed.
- _2026-10-18_ — rows 51–52 designed out, found while building Apple-first transcription ([design-apple-first-transcription.md](design-apple-first-transcription.md)): a session whose transcription failed was marked complete in the manifest, so its empty result was served from the cache on every later run; and the deferred session that work introduces. Score recomputed. Anchors: `mark_session_failed` in the stage-5 loop of `pipeline.py`, `tests/test_lifecycle_deferred_transcription.py`.
- _2026-10-17_ — rows 49–50 designed out: two races between a failed run's restore and the serve, both seen on CI as intermittent reds of tests that pass locally (`test_serve_while_the_output_is_stashed_then_restored`, scenario `reanalyse-fails-curation-survives`). Each now has a test that injects the restore into the window, so it is red every time without its fix. Score recomputed. Anchors: `_reattach_if_moved` and `_REATTACH_ROUNDS` in `server/app.py`, `completed_run_ids` and `run_event_watcher(imported=…)` in `server/event_watcher.py`.
- _2026-10-14, evening_ — four defects from one `--clean` Re-analyse in the Mac app: rows 45–47 designed out (the shoal lifted on the previous run's count; the serve's log lost with the set-aside folder; a mid-run pick refused as a recode), rows 44 and 48 open (a pick in the second before the serve reattaches; a 74 s status page the lost log could not explain). Row 8 recounted. Score recomputed. Anchors: `PipelineRunnerProgressTests`, `logging.reopen_log_file`, `refusal.analysis_running`, commit "review fixes: tests that could not fail, a log reopen that could lose the log, a silent paragraph move".
- _2026-10-14_ — trued up against progressive lenses (12–13 Oct): a proof-scope caveat (no scenario delivers a session mid-run, and every Mac Re-analyse now does); row 41 indexes the progressive lifecycle fixes by pointer; rows 42–43 open (curation made during a failed progressive Re-analyse; the progressive doc's known gaps); score recomputed. Anchors: `tests/test_progressive_lenses.py`, `tests/test_progressive_quotes.py`, `utils/output_backup.py`, commit "progressive lenses review: nothing unredacted is readable mid-run, and a run that ends without a report keeps what it delivered".
- _2026-10-13_ — trued up: rows 19–25 anchored to the tests and commits that closed them; rows 28–29 reworded for the live-rename fork measured 13 Oct; six Open rows (35–40) from the Mac-half review; score recomputed. Anchors: `eb8509e1`, TODO.md 13 Oct entry, `desktop/CLAUDE.md` renamed-folder entry.

# Lifecycle failure modes: what is designed out, what is proven, what is left

A project lives through first analysis, re-analysis, crashes, server restarts,
renames, moves and copies, and the Mac app, the CLI, the report server and the
pipeline each touch its folder at different moments. On 12 Oct 2026 one of those
moments — the report server starting while a re-analysis had moved
`bristlenose-output/` aside — produced a report with every lens at zero while
every signal was green. An audit of the whole lifecycle followed, the same day,
and three workstreams fixed what it found. This document is the register of
those failure modes: one row each, with the test that proves it is gone or the
reason it is not.

**Read it as a contract.** A row marked *designed out* names a test that was
red before the fix (measured, not assumed) and is green now. A row marked
*open* is understood, and either has a strict-xfail scenario that will flip
loudly when someone fixes it, or says why it has none.

## How the proof is built

- **`tests/test_lifecycle_scenarios.py`** — the storage and serve half, as one
  table. Each scenario builds the folder state that broke, then drives the real
  `create_app` (without `db_url`, so the server chooses where its database
  lives), the real `output_backup` stash, restore, discard and reclaim, and real
  events through the real watcher. No LLM; nothing under test is mocked. Every
  row ends on the same four checks: the database is under
  `bristlenose-output/.bristlenose/`, nothing was written to
  `<project>/.bristlenose/`, one project row, and project 1 — the only row the
  report reads — holds the sessions.
- **The pipeline half** — `tests/test_pipeline_lifecycle_paths.py` (a move, through
  the real `Pipeline.run` with Whisper and the LLM stubbed),
  `test_pipeline_removed_interview.py`, `test_pipeline_report_name.py`,
  `test_pipeline_stage2_cache.py`, and additions to `test_ingest.py`,
  `test_extract_audio.py` and `test_video_thumbnails.py`.
- **`tests/test_serve_project_root.py`, `tests/test_serve_lifecycle_robustness.py`,
  `tests/test_cli_project_paths.py`** — the individual serve and CLI fixes.
- **Swift** — `ProjectDBReadersTests`, `ProjectSubtitleForkTests`,
  `ServeFleetLifecycleTests`, `PipelineRunnerOrphanTests`,
  `ProjectFolderWatcherMoveTests`, `ProjectIndexPathChangedTests`,
  `ProjectIndexDamagedFileTests`.

**Evidence that the table bites.** Run against `41237cae` (the tree before any
fix, in a scratch `git archive` export with the current test files copied in):
6 of the 8 passing scenarios fail. The other two (a re-analysis that succeeds,
and one that fails without losing a star) already held, and are regression
guards rather than proof. Separately, each fix was reverted on its own against
the full set of lifecycle tests; four guards survived that pass and each now has
a test proved red on its mutant (`a4140b48`, `75a56841`).

**Proof scope since 13 Oct 2026.** No scenario in the table writes a manifest, so
none delivers a session mid-run. Since progressive lenses every Mac **Re-analyse…**
is a first analysis that does ([design-progressive-lenses.md](design-progressive-lenses.md) §7 item 18). Rows 2, 3 and 26 are therefore
proven for a re-analysis that delivers nothing before it ends; the delivering case
is covered by the progressive tests row 41 names, and the gap between the two is
row 42.

## The register

### Designed out and proven

| # | Failure mode (what the researcher saw) | Proof | Red before |
|---|---|---|---|
| 1 | First analysis in the Mac app: report empty, everything green | scenario `first-analysis-serve-before-output` | 41237cae |
| 2 | Report server (re)started during a re-analysis: report empty | scenario `server-restarted-mid-reanalyse` | 41237cae |
| 3 | …and the run then fails: report empty | scenario `server-restarted-mid-reanalyse-run-fails` | 41237cae |
| 4 | Crash, relaunch, next run reclaims the old report under a live server: report empty | scenario `crash-then-next-run-reclaims` | 41237cae |
| 5 | `serve <p>/bristlenose-output` then `serve <p>`: two projects; recordings 404 from the first | scenario `output-entry-then-root-entry`; `test_media_is_rooted_at_the_interview_folder_from_either_entry` | 41237cae |
| 6 | Folder renamed under a live server: nothing said, later runs never reach the report | scenario `rename-under-live-serve-is-said` (now a WARNING) | 41237cae |
| 7 | An import landing in a second project row reported as healthy | `test_a_forked_import_is_logged_and_published_under_its_own_row` | mutant |
| 8 | Speaker swaps, recodes, reassigns, pin withdrawals and the importer's pick carry written under a live run, then overwritten by it | `TestWritesRefusedWhileARunOwnsTheProject` (8 tests: six refusals, each now named `run_in_progress`, and the two writes that must still go through — a rename, and a pick whose `kind` is the slot's own role, row 47) | mutant |
| 9 | `run --clean` moved a live run's output out from under it | `test_stash_refuses_to_move_a_live_runs_output` | mutant |
| 10 | `status` reported litter instead of the report, and offered `rm -rf` for the only copy of it | `tests/test_cli_project_paths.py` | red-first |
| 11 | `serve` on an `-o` output folder re-ingested its parent, crashing on the home folder | `test_an_output_folder_elsewhere_is_not_rendered_from_its_parent` | red-first |
| 12 | A transcript-only session never gained its recording | `test_a_transcript_only_session_that_gains_a_recording` | red-first |
| 13 | Moving, renaming or copying the folder re-transcribed everything | `test_a_moved_project_is_not_re_transcribed` + migration test | red-first, mutant |
| 14 | A removed or renamed interview came back into the report | `tests/test_pipeline_removed_interview.py` | red-first |
| 15 | Same-named recordings in two folders merged; the second dropped silently | `tests/test_ingest.py`, `tests/test_extract_audio.py` | red-first |
| 16 | Renaming the folder left a report per name | `tests/test_pipeline_report_name.py` | red-first |
| 17 | Every run re-decoded every video (iCloud: re-downloaded); thumbnails never updated | `tests/test_pipeline_stage2_cache.py`, `tests/test_video_thumbnails.py` | red-first |
| 18 | `analyze` on a project's own transcripts named it `transcripts-raw` — and, with 16, would have deleted the real report | `TestAnalyzeProjectName` | red-first, mutant |
| 19 | Mac sidebar counted sessions across every project row, so it agreed with a forked database | `ProjectDBReadersTests`, `ProjectSubtitleForkTests`; measured live 13 Oct 2026 (row 29) | red-first — the `immutable=1` read lags the WAL, row 35 |
| 20 | Mac app kept a report server from before a sidecar rebuild all day | `ServeManagerFreshnessTests` (in `ServeFleetLifecycleTests.swift`) | mutation-proved |
| 21 | Relaunch mid-analysis: Analysing with an inert Stop, and Analyse could start a second run | `PipelineRunnerOrphanTests` (`ac1415fc`; closed in `eb8509e1` — the caller's sweep had undone the callee's keep) | red-first; `/bin/ps` refusal measured 12 Oct |
| 22 | Finder rename while open: the app served the old path | `ProjectFolderWatcherMoveTests`, `ProjectIndexPathChangedTests`; the window's restart (`pendingStart` when no window is key, `eb8509e1`) has no unit seam | red-first; the serve following measured 13 Oct on the Debug build — and following leads into row 29 |
| 23 | The server for a project left behind was never stopped on a selection change | `ContentView` change, `4ecf1437` | review |
| 24 | A folder moved to the Bin was followed and served from there | `ProjectIndexPathChangedTests` (`eb8509e1`) | review; mutation-proved |
| 25 | A `projects.json` that failed to decode was overwritten with an empty list | `ProjectIndexDamagedFileTests` | red-first; the set-aside is said since 22 Oct 2026, row 36 |
| 26 | A failed re-analysis lost the researcher's curation under a live server | scenario `reanalyse-fails-curation-survives` | held before; regression guard |
| 41 | Progressive first analysis (13 Oct 2026): a serve started or restarted mid-run imported unredacted rows or forgot what it had; a run that ended without a report showed "processing" for ever; a restored stash left the report holding a partial delivery; the previous run's manifest read as this run's | `test_progressive_lenses.py`: `…serve_started_during_a_first_analysis_imports_nothing_at_startup`, `…serve_restarted_mid_run_shows_what_it_already_imported`, `…stopped_first_analysis_keeps_what_it_delivered_as_it_was`, `…whole_import_that_fails_ends_the_overlay_without_lifting_it`, `…report_put_back_under_the_partial_delivery_is_refetched`, `…event_timestamp_in_z_form_compares`; `test_progressive_quotes.py`: `…previous_runs_manifest_is_not_this_runs`, `…serve_restarted_mid_run_does_not_make_the_run_new_to_itself`. Detail: [design-progressive-lenses.md](design-progressive-lenses.md) §5.7 | review of 17259fcb; mutation-proved |
| 45 | A Re-analyse in the Mac app: the shoal gave way within seconds, to an "Analysing…" cover over the serve's status page. The runner read the **previous** run's last progress line ("8 sessions readable") before the new run wrote its start, and the run-id gate compared it with a `run_started` that was still the previous run's (14 Oct 2026) | `PipelineRunnerProgressTests` (the runner's capture at spawn, `beginSpawnedRun`); `RunProgressReaderTests.thePreviousRunsProgressIsNotTheNewRuns` (`EventLogReader.currentRunProgress`) | red-first; mutant (both halves) |
| 46 | `run --clean` under a live serve: the serve went on logging into the set-aside folder, which the run deletes when it succeeds — the serve's whole log for the run was lost | `test_the_serve_log_follows_the_output_folder`; `TestFollowTheLogFile` (`logging.reopen_log_file`: a failed reopen keeps the old handler and is retried; it never creates the folder) | red-first; mutant |
| 47 | "That's Me" on a moderator during a run failed as "check your connection": every SPA pick sends the slot's role as `kind`, and the run guard refused any `kind` as a recode. The toast blamed the connection for every failure | `test_naming_yourself_the_moderator_is_allowed`, `test_a_recode_is_still_refused`; `frontend/src/utils/api.test.ts` (the toast names a running analysis, a refusal, or the connection); `paragraphEdits.test.ts` (a refused paragraph move is no longer silent) | red-first; mutant |
| 49 | After a failed Re-analyse the report came back empty, and the researcher's stars looked lost. The restore landed while the serve was recreating the run's missing schema (`create_all` and every migration take a while), and the serve read the folder's identities after the heal. That recorded the restored folder as attached while its pool held the run's tree, which the restore had set aside, so nothing further was noticed and curation went into the set-aside copy (CI, 17 Oct 2026, macOS and Linux). The reattach now records the folder the heal looked at, and goes round again when that folder moved under it (`_reattach_if_moved`) | `test_a_restore_that_lands_during_the_reattach_is_followed` (the restore injected inside the heal); scenario `reanalyse-fails-curation-survives` was the intermittent witness | red-first; mutant (the second round, and what it records, each alone) |
| 50 | A restore landing while the serve started put back a `run_completed` the watcher counted as already imported, because the watcher read its baseline when its task first ran, after the startup import. With a backup carrying no database, the report stayed empty (CI, 17 Oct 2026). The baseline is now read before the startup import, and a completion in the log at the watcher's start that is not in it is imported then (`completed_run_ids`, `run_event_watcher(imported=…)`) | `test_a_restore_before_the_watcher_first_reads_the_log_is_imported` (the restore injected straight after the startup import); `test_serve_while_the_output_is_stashed_then_restored` was the intermittent witness | red-first; mutant (baseline read by the task, baseline read after the import, no dispatch at start, each alone) |
| 53 | A restore landing while the serve started, during its startup import, left the report on the set-aside copy: `_install_event_watcher` read the identities of the folder, database and events log the pool is attached to after `init_db` and the startup import had run, so they named the restored tree while the pool held the one the restore had moved aside, and the reattach saw nothing to do. Row 49's race, one step earlier. Seen on CI on 19 and 20 Oct 2026 (about 1 run in 12 locally). The baseline is now read in `create_app` straight after `init_db` and handed to the watcher (`attached_at_connect`, required) | `test_a_restore_that_lands_during_the_startup_import_is_followed` (the restore injected inside `_import_on_startup`; the witness is a star that must land in the file on disk, read by a fresh connection); `test_serve_while_the_output_is_stashed_then_restored` was the intermittent witness | red-first (3 of 3); mutant (the baseline read after the import, alone) |
| 51 | A recording whose transcription failed never came back: the pipeline marked every freshly transcribed session complete, failed ones included, and stamped the stage complete, so each later run served its empty result from the cache and the participant stayed missing for good. A failed session is now recorded FAILED (`mark_session_failed`), the stage derives PARTIAL, and the next run transcribes it again (18 Oct 2026) | `test_a_failed_whisper_session_is_tried_again`, `test_a_deferred_session_is_transcribed_on_the_next_run` (`tests/test_lifecycle_deferred_transcription.py`, through the real `bristlenose run`) | red-first; mutant |
| 52 | Apple's first-run speech model assumed the UI language and the recording was in another: kept, it would have been a transcript in the wrong language; or, as the run's only recording, the run would have been abandoned. The session is now deferred (`CauseCategoryEnum.DEFERRED`), kept out of the abandon predicate, said plainly ("Waiting for Whisper" in the CLI, *Waiting for download* on the Mac row), and transcribed by Whisper on the run the app starts when the download lands (18 Oct 2026, behind `experimental_apple_speech`) | `test_a_deferred_only_recording_is_not_an_abandoned_run`, `test_a_deferred_session_is_transcribed_on_the_next_run`; `test_stage_5_defers_a_session_in_the_wrong_language`; Swift `WaitingForDownloadRowTests` | red-first (the abandon and the cache); the Mac re-run on download has no unit seam beyond `isWaitingForWhisper` |
| 27 | After a crash, the previous report stayed hidden until the next run started. The server now puts it back on start, but only over a **stranded** run (started, no terminus, no live owner): an absent output folder or one holding only a log is also a run's own start-up, and reclaiming there would put the old report back under it (15 Oct 2026, `output_backup.reclaim_after_crash`) | scenarios `crash-report-visible-before-rerun`, `server-in-run-start-up-leaves-backup`, `server-under-live-run-leaves-backup`; `server-restarted-mid-reanalyse` is the absent-folder guard | red-first; mutant (each guard alone) |
| 34 | More than 50 projects: the 51st got no folder lease, so anything borrowing its folder got a bare path with no sandbox scope. The 50 watchers now go to the most recently opened projects, and opening a project or asking for its folder takes a lease on demand, the least recently opened giving way (15 Oct 2026, `ProjectIndex.ensureLease`). Masked in practice by row 39's leaked scope, which is why the cap never showed | `ProjectLeaseOnDemandTests` (4 tests, cap lowered to 1) | mutant (each of order, on-demand and eviction alone) |
| 35 | The Mac app's `?immutable=1` reads see only the main database file, and the serve checkpointed its WAL only after an import: curation made in this session counted as zero, so **Re-analyse…** skipped its confirmation and discarded it, and a repaired fork's *Report out of date* row stayed until the serve stopped. Every serve connection now checkpoints after each commit (`PRAGMA wal_autocheckpoint=1`, `server/db.py`, 20 Oct 2026). A checkpoint cannot pass another connection's open snapshot and comes back only at the next commit, so a star committed under a statement in flight still stayed in `-wal`. The Mac now trusts the main file only when the `-shm` WAL index says every frame is backfilled (`mxFrame == nBackfill`) and otherwise confirms with "couldn't count" (`CurationCountsReader.walVouch`, decision #115, 21 Oct 2026) | `tests/test_serve_wal_visibility.py`; `ProjectDBReadersTests` (the eight WAL tests: stale, foreign-era and unheld indexes, a commit mid-count), mutation-proved | b2b0f8e2; R115 |
| 29 | A folder moved or renamed forked the project, with the app closed or open; the report showed the stale first row. A study's own database now holds one study, found by its marker (`<output>/.bristlenose/study.json`, minted by the first run or serve, kept across Re-analyse), never matched by path; stored paths are healed; a fork left by an older release is removed at the next import unless curation hangs off it (15 Oct 2026, [design-project-identity.md](design-project-identity.md) §3–4, §10) | scenario `moved-while-closed`; `test_lifecycle_end_to_end.py` (`…moved_while_closed_keeps_its_curation`); `tests/test_study_identity.py` | strict xfail flipped; mutant (six changes, each alone) |
| 30 | A copied folder forked the same way. A copy now opens as the study it was copied from, with its curation, in its own database, so nothing written in one reaches the other; the app re-mints its id on arrival (phase 4) | scenario `copied-elsewhere`; `…a_copy_is_an_independent_duplicate` | strict xfail flipped |
| 55 | The same recording under two names (`P3.mp4` and `P3 (1).mp4`, a Finder copy, a renamed download) was two sessions: transcribed and paid for twice, and the copy's quotes counted as a second participant agreeing. Identical bytes are now one session: the registry folds the copy that does not own the content key into the one that does, sets its recording aside as `duplicate_recording` (stated, as row 15 asks), and keeps set-aside files out of the transcription fingerprint, so adding or removing the copy later runs nothing again; deleting the used copy leaves the session to the other, found by content (20 Oct 2026, [design-project-identity.md](design-project-identity.md) §5 and §11a). Identical transcript files with no recording (a Teams `.vtt` or `.docx` downloaded twice) fold the same way, set aside as `duplicate_transcript` and never parsed, a `.vtt` + `.docx` pair downloaded twice included (decision #97, 21 Oct 2026) | `tests/test_pipeline_duplicate_recording.py` (real `Pipeline.run`, `TestDuplicateRecording` and `TestDuplicateTranscript`); `TestDuplicateRecordings` (`test_session_registry.py`); `…set_aside_at_ingest…` (`test_extract_audio.py`) | red-first; mutant (five anchored, each killed; #97: nine more) |
| 54 | A Re-analyse that came back **degraded** — some quotes, most sessions failed — discarded the previous report and its database: `cli.py` counted any quote as a replacement (reproduced 19 Oct 2026: 9 of 10 sessions failed, 4 quotes back against 353; "Done", exit 0). _Ruled 23 Oct 2026 (owner):_ Re-analyse is a deliberate fresh start, so a run that holds one analysed session replaces the report, and the curation lost is what the **Re-analyse…** sheet counted and the researcher confirmed; the rest is an ordinary Analyse away. What stays designed out: a run that produced nothing, or only quote-less (silent) sessions, never replaces a report (`output_backup.holds_an_analysed_session`, R116), and a run that ends partly analysed says "Done with warnings — no quotes from …" where its quotes failed. A partial run whose only failures are recordings that did not transcribe still ends on "Done" (worded since 24 Oct 2026, `20a5ce0dc`; the xfail is gone) | `tests/test_cli_reanalyse_fresh_start.py` (`TestAFreshStartReplacesTheReport`, `TestAFreshStartThatProducedNothing`); end to end, `test_a_partial_re_analyse_replaces_the_report_and_analyse_finishes_it` (Analyse then transcribes only the failed recording) | red-first; mutants |
| 57 | A file that ingest groups into an **already-analysed** session changed it: `Interview 3.vtt` beside an analysed `Interview 3.mp4` (or a `.vtt` into a Zoom folder) replaced the transcript, re-paid the session and the study-wide clustering, renumbered its speakers (a VTT names people where Whisper said "Speaker B"), gave every curated quote an uncurated twin, brought a hidden quote back and left a phantom participant; a recording added to a Zoom folder re-ran Whisper; a video beside an analysed audio file made the session "new" (measured 23 Oct 2026). Ruled for v1 (owner, decision #129): an analysed session keeps the files it was analysed from. Such a file is set aside as `added_after_analysis`, stated on the summary, never read, out of the fingerprint; which files the session was analysed from is read back exactly from its transcription record, and a session found by nothing changes nothing. A new session and `--clean` read everything; a recording joining a transcript-only session is left to join (pending the owner) | `tests/test_late_file_set_aside.py` (real `bristlenose run`, `transcribe` and serve: Case A, Zoom `.vtt`, Case B, a video beside audio, and the controls); `test_late_transcript_with_new_recording_is_set_aside_and_named` (`test_pipeline_platform_transcripts.py`) | red-first; mutant (twenty anchored, each killed) |
| 56 | A plain run (Analyse, Analyse new files, the Whisper re-run, a queue restore) after a Re-analyse the 22 Oct hold-back had put back swapped the kept attempt in and, once it finished, discarded the report the researcher had gone on curating, with no question asked: the Re-analyse sheet guards only `--clean` (found by RE#13's review of `f3aebc07`, never released). The attempt is no longer kept and nothing swaps one in; a leftover `.bristlenose-output-failed` is deleted by the next run (23 Oct 2026) | `TestNoPlainRunReplacesAReport` in `tests/test_cli_reanalyse_fresh_start.py`; `TestSettle` in `tests/test_output_backup.py` | red-first; mutants |
| 31 | A renamed interview got a new session id, so its stars, tags and edits were deleted, and it was transcribed again. A session is now found by its recording's content first (`utils/fingerprint.py`, registry version 3), then by its last known place (a cloud placeholder), then by name; transcription is keyed by content, and the stored file path is healed. Filing interviews into a subfolder is the same case (15 Oct 2026, [design-project-identity.md](design-project-identity.md) §5–7) | `…renamed_interview_keeps_its_curation…`, `…filed_into_a_subfolder…` (`test_lifecycle_end_to_end.py`); `TestContentKeys`; `test_fingerprint.py`; the 12-Oct manifest migration test | strict xfail flipped; mutant (six of seven changes; the seventh was redundant and removed) |
| 59 | A Re-analyse stopped or killed in the second or so between setting the report aside and writing its first event (the pipeline being imported and built) left the report set aside with nothing naming its owner. The startup guard (R114) read that as an unverifiable run and refused every later Analyse and every serve start, so the study could not be opened again (QA study, 2 Nov 2026; reproduced 9 Nov with SIGINT, the app's Stop). The serve also minted a new study id into the empty folder | `TestTheWindowBeforeTheRunStarts` (`tests/test_cli_output_backup_wiring.py`); owner-note cases in `tests/test_study_startup.py`; scenarios `killed-before-first-event-put-back`, `server-in-run-start-up-leaves-backup`, `uncertain-stash-refuses-startup` (a note-less, moments-old stash still refuses); a real `run --clean` signalled in the window with SIGINT, SIGTERM and SIGKILL, 10 Nov | red-first; mutant (each of seven changes alone, and the `try` move) |
| 60 | Delete Session (18–19 Dec 2026): a run, a paid pass or a serve's import starting mid-delete; a run and a delete starting together; a claim file found dead or stale; a terminal run holding the study while it served; a delete cut off by a crash, including one whose files could not all go back; a database that won't open, or a study another build upgraded, after files had moved. One kernel `flock` per study (`bristlenose/utils/study_lock.py`): a run holds it shared, a delete and the recovery of a cut-off one exclusive; a journal puts the files back or finishes forward | `tests/test_session_deletion.py`, `tests/test_session_deletion_adversarial.py`. Detail and the open edges: [design-delete-session.md](design-delete-session.md) §"Concurrency and recovery" | blind Codex reviews each round; mutation-proved, each fix alone |
| 61 | A Delete Session on a study holding a stranded Re-analyse backup (`.bristlenose-output-previous`): the delete purged the dead run's partial output, and the next serve start put the set-aside report back with the session in it, its words and pages back, its recording gone. Open 19 Dec 2026 as inferred from code; measured the same day on a clone of a real study (a `run --clean` killed after its ingest wrote the new registry) | `28032258f` ("delete session: a report a crashed Re-analyse set aside is put back first, and the delete refuses"): under the study's lock the delete runs the run's own reclaim (`bristlenose/session_deletion.py:527`), then refuses whatever came of it; the retry previews the report. In the shared delete path, so the CLI and the serve both take it. `test_a_delete_puts_back_a_report_a_crashed_reanalyse_set_aside`, `test_the_serve_delete_puts_back_a_set_aside_report_too` (`tests/test_session_deletion_adversarial.py`) | real state (a real stash from a `run --clean` child, SIGKILL); removing the check, the reclaim or the refusal each reddens it |
| 63 | A study moved to another volume while its serve ran (22 Dec 2026, own use): the Screens job finished its recording and wrote its index with `mkdir(parents=True)`, which recreated the old path; the reattach found an output folder there and made a database in it, and the Mac app followed its folder reference to that empty study, reading the real one as not analysed with 0 sessions | `196947aea` ("serve never rebuilds a study that left the disk at its old path"): `utils.fs.make_study_dirs` creates folders only below a `.bristlenose` folder already on disk, else raises `StudyFolderGoneError`; the five serve writers use it; the Screens job stops its pass on that error; the LLM call log (`llm/telemetry.py` `_make_run_dir`, `4d2f201ad`) makes folders only below the folder that holds the output folder, so a first run still logs and a moved study is not rebuilt, and a call it cannot record logs a WARNING; the clip and screen-shot export writers (`clip_backend.py`, `clips_export.py`, `screens_export.py`) still use `mkdir(parents=True)` (open, after 0.51.0); the reattach waits when the folder holds neither a database nor an events log. `tests/test_serve_study_moved_away.py`, `tests/test_scene_strip.py` | red-first; mutant (each fix alone) |

### Open, engineered (strict xfail in the scenario table)

| # | Failure mode | Why it is open | What fixes it |
|---|---|---|---|
| 28 | A CLI `serve` does not follow its folder to a new name | by design; it says so (row 6), and the Mac app restarts it at the new path — which is what forks row 29 | restart the server; or re-derive the root from the open database's path |
| 58 | A participant recoded to observer and back, with an Analyse after each, returns under a new number (numbers are never reissued) with fresh, uncurated quotes; their curated quotes stay hidden under the old code, which has no slot, so each has an exact duplicate, and a quote that was only hidden comes back. Strict xfails in `tests/test_late_file_set_aside.py`, not the scenario table, because they need a run | a known v1 limit (owner, decision #130, 23 Oct 2026); [design-people.md](design-people.md) §J8.22 | move the curation onto the new quotes by turn start when a pin brings the speaker back; or give a returning speaker their old number |
| 32 | *Narrowed 19 Dec 2026: three of the four strict xfails now pass (`e83c68c79`, `b9f60812f`, 28–29 Oct, machine ownership before crash recovery, `bristlenose/utils/machine_identity.py`; [design-study-recovery-guard.md](design-study-recovery-guard.md)); only the status half is open, `test_the_status_here_does_not_call_a_run_on_another_mac_stranded`. The study lock (`bristlenose/utils/study_lock.py`) is a local `flock` too, so on a synced folder a Delete Session on one Mac does not see a run on another.* As first written: Two Macs on one synced study folder: each reads the other's live run as a crash. Liveness is judged on this machine's process table (`_is_alive_owned`, Swift `pythonRunPID`) and the settle lock is a local `flock`, which no sync provider carries. Measured 24 Oct 2026 (R114): opening the study on A mid B's Re-analyse puts the old report back and deletes B's live tree (`reclaim_after_crash`); Analyse on A records B's run as failed, takes its `run.pid` and runs in its tree; the status and the Mac row read *stranded*. Two serves writing one `bristlenose.db` through sync is not reached by these tests | a live run elsewhere and a real crash elsewhere have identical files here; telling them apart needs a machine identity and words for "analysing on another Mac", an owner call. Strict xfails in `tests/test_run_on_another_mac.py`, not the scenario table, because two need a run | record a stable machine id with the run and decline another machine's run (refuse to reclaim or fail it) until it ends or the researcher says it is dead; or document one Mac per study at a time |

### Open, not engineered

| # | Failure mode | Why there is no scenario yet |
|---|---|---|
| 33 | Network shares, ExFAT, iCloud-evicted databases | WAL is unsupported on network filesystems; needs real volumes, not a temp dir |
| 36 | Valid JSON from a newer build is treated as damage: an older `.dmg` opening a TestFlight-written `projects.json` sets it aside, and the newer build then opens empty too. The other half of this row, an empty Welcome with nothing said, is closed: the window shows a once-only alert after a set-aside ("Your project list couldn't be read", decision #19, 22 Oct 2026, `DamagedFilesTests`) | the newer-build half is parked (12 Oct 2026); it wants a per-record decode or a version gate, and the owner declined salvage on 22 Oct |
| 37 | A rename during a live run: Python holds the old path while the app follows and restarts the serve at the new one | product call: follow at once (report honest) or defer until no run (run honest) — open question 12 Oct 2026 |
| 38 | A serve restart on a path change while the researcher is mid-edit in the report | rare and correct until shown otherwise — open question 12 Oct 2026 |
| 39 | `ProjectIndex.resolveBookmark` starts a security scope it never stops, at launch and on volume mount | pre-existing; the per-activation multiplier was removed in `eb8509e1`; a leaked extension per project per event, bounded by relaunch |
| 40 | A cross-volume rename or move: whether the security-scoped extension follows | a same-volume rename is measured to follow (13 Oct 2026); cross-volume is not, and Finder does it as copy + delete |
| 42 | Curation made **during** a progressive Re-analyse that then fails. _Narrowed 23 Oct 2026:_ stars, tags, hides and edits sit on quotes, quotes exist only on analysed sessions, and a run that holds one analysed session is the report now, so that curation stays (`output_backup.settle`). What is still lost: a name, speaker pick or transcript layout edit made on a session that was readable but not yet analysed, in a run that then produced no analysed session, goes with the run's tree | inferred from code, not measured: no test curates a readable-only session mid-run and then fails the run |
| 43 | The progressive doc's known gaps: `data_version` restarts at 0 with the server (one refetch skipped); a resumed run imports at stage 6 while the Mac's shoal covers it; the chain can count a session the server refused, and the shoal then drops to an empty status page; a failed Re-analyse's restore reaches the server but not the Mac | indexed by pointer, not copied: [design-progressive-lenses.md](design-progressive-lenses.md) §5.7 "Known, not fixed" and §7 items 16 and 18 |
| 44 | A pick or rename made in the second after `run --clean` moves the output folder, before the serve's next poll reattaches, returns 200 and lands in the set-aside database, which a successful run deletes | inferred from code (review of `4f6f71d0`), not measured; a run-owned window of about one poll. Fix would be to refuse every curation write until the reattach, or to reattach on the stash itself |
| 48 | A report mounted while the serve is importing the first sessions showed the "in progress" status page for 74 s, not the ≤3 s its own poll allows (14 Oct 2026, 22:09:22 → 22:10:36). The serve's log for that window was lost (row 46), so the cause is unexplained | not reproduced; re-measure with the log now following the folder |
| 62 | The Delete Session edges its own doc lists as open: an `--output` given as the study's real path against a delete through its link takes two locks; a move cut off before its destination was recorded cannot be found; a serve holds the lock only across its import, so the CLI cannot see its AutoCode or Signals work | anchored in [design-delete-session.md](design-delete-session.md) §"Concurrency and recovery"; each needs its own fixture |

**Checked and not a failure mode:** only the two **Re-analyse…** call sites pass
`clean: true` (`ContentView.swift`, the confirmation sheet and the no-curation
path); every other start, Retry included, resumes. Since 13 Oct 2026 those two
sites start a progressive first analysis (row 42's context).

**Proven on macOS and Linux only: rows 3, 4, 6 and 26, and the scenario
`reanalyse-succeeds-live-serve`.** Each scenario moves
`bristlenose-output/`, or the project around it, while a server holds
`.bristlenose/bristlenose.db` and its log open, and Windows refuses to move a
folder with an open file in it (WinError 5 / 32). The scenarios skip there
(`_MOVES_AN_OPEN_DATABASE`, 13 Oct 2026, after they turned the Windows CI cell
red). What a Windows CLI user gets instead is a refusal, not a loss: `run
--clean` under a live `serve` cannot set the report aside, says *"this run will
write over it"*, and resumes in place; a restore or reclaim under one leaves the
previous report in `.bristlenose-output-previous` and logs where. Listed as an
open item in `docs/design-windows-port.md`.

**Accepted consequence, not a defect.** Selecting a project that has never been
analysed now creates an empty `bristlenose-output/` beside the interviews
straight away (the database is created eagerly so the first run and the server
share it). It used to leave a hidden `.bristlenose/` folder in the interview
folder instead.

## The score

> **Not recomputed as of 22 Dec 2026.** The figures below predate rows 29–30 being designed
> out and rows 60–63 being added (61 and 63 designed out, 62 open). Recount every row before
> trusting the count, the percentage or the estimate.

**By count:** of 59 failure modes, 46 are designed out and proven (25 fixed on
12 Oct 2026, one that already held and is now guarded, row 41's progressive
fixes of 13 Oct counted as one, rows 45–47 of 14 Oct, rows 27, 29, 30, 31 and 34 of 15 Oct, rows 49–50 of 17 Oct, rows 51–52 of 18 Oct, row 53 of 24 Oct, rows 35 and 55 of 20 Oct, row 54 of 22 Oct as ruled on 23 Oct, rows 56 and 57 of 23 Oct, and row 59 of 10 Nov) — **78%**. Thirteen are
open: three engineered, ten not. _(13 Oct 2026: rows 35–40 added from the review
of the Mac half; 14 Oct: rows 41–43 from the progressive-lenses truing, then 44–48
from a `--clean` Re-analyse in the app; 17 Oct: rows 49–50 from two CI flakes; 18 Oct: rows 51–52 from Apple-first transcription; 19 Oct: row 53 from the row 49 fix; 20 Oct: row 54, a degraded Re-analyse, and row 55, the same recording under two names; 23 Oct: row 56, the hold-back's plain-run promotion, then rows 57 and 58, a file joining an analysed session and a recode out and back; 10 Nov: row 59, a Re-analyse killed before its first event. The denominator moved each time.)_

**By how often a researcher would meet them**, which is the number that
matters, it is higher. Rows 1–4 sat on the path every Mac user takes: a first
analysis and every re-analysis. Rows 13–17 hit anyone who adds, removes or
renames interviews, or moves a study folder. Those two groups are where nearly
all real failures would have come from, and both are closed. Of what is left,
only 29–30 (moving or copying a study) is something researchers do routinely;
27, 28, 32 and 34 need an unusual sequence; 31 is a design limit with a
visible cause; 33 depends on where the study lives. My estimate — a judgement,
not a measurement — is that the fixes remove **85–90% of the lifecycle failures
a researcher would actually hit**. The single largest remaining item is 29–30,
and it is one design change (WS4), not a list.

## What can still trip us up

> **Not recomputed as of 22 Dec 2026.** Item 1 below (rows 29–30) is designed out, and row 61
> has moved to designed out; the list has not been re-ranked since.

In order of likely cost:

1. **Moving or copying a study (29–30).** Researchers archive finished studies,
   move them between client drives, and copy them to colleagues. Today that
   gives a report showing the last state before the move, and new analysis
   landing where the report cannot see it. The sidebar now names the fork
   (row 19), so it is loud rather than silent, which is the main reason it is
   not worse. [design-project-identity.md](design-project-identity.md) is the fix,
   decided 13 Oct 2026.
2. **The Mac app has no end-to-end lifecycle test.** Rows 19–25 are proven by
   unit tests of each piece; nothing drives the built app through
   add → analyse → re-analyse → quit mid-run → relaunch → rename. The 12 Oct
   incident was exactly an interaction between pieces. One scripted pass with the
   Debug build against a copy of the smoke fixture would close most of this. A
   partial pass was done by hand on 13 Oct 2026 (sandboxed Debug build, a real
   drop, a Finder rename, a cold relaunch): it found row 29 live. Still not
   scripted.
3. **Storage we do not control (33).** A study on SMB, or a database iCloud has
   evicted, has not been run. The likely failures are slow or locked rather than
   lost, but that is a prediction.
4. **The scenario table checks storage, not the screen.** It proves that project
   1 holds the sessions; it does not render the report. The SPA reading project
   1 is pinned elsewhere (`app.py` injects `data-project-id="1"`), but a future
   change to how the SPA picks its project would bypass these checks.

## Keeping it true

- A new lifecycle defect gets a row here **and** a scenario (or a reason it has
  none) before its fix lands.
- When WS4 or the stash reclaim lands, the matching xfail flips and fails the
  run; move the row to *designed out* in the same commit.
- The pipeline-side and Swift-side proofs live with their code; this register is
  the index, not a copy.
