---
status: proposal, direction ruled by the owner on 11 Dec 2026 (R15 in design-schema-evolution.md); not started. Sequenced after the seven-step plan in that rulebook. The decisions in "Open decisions" are the owner's.
last-trued: 2026-12-11
trued-against: HEAD@main on 2026-12-11
---

# Moving a study's state into its database

**The direction (owner, 11 Dec 2026):** a study's researcher work and state live in its SQLite database, where Alembic governs every change. New ones already must ([R15](design-schema-evolution.md#r15-new-researcher-work-and-study-state-go-in-the-database-never-in-a-new-file)); this document plans moving the existing ones in.

Read [`design-schema-evolution.md`](design-schema-evolution.md) first. Everything here is held to its promise and its rules; in particular R5 (migrations import no Bristlenose code), R7 (readers accept every released version of a file), R10 (one transaction after a verified copy) and R12 (no re-running as a migration strategy).

## Why

- **One governed mechanism.** A database change is a migration, run in one transaction, tested against a study from every release. A file change is versioned by hand, read by code in two languages, and tested by nothing until someone builds a fixture for it.
- **Older builds fail safe on a database, not on a file.** An older build refuses a newer database untouched. A file is read by older code that can save over what it doesn't understand: Pydantic drops unknown fields on rewrite in every build up to 0.49.0, and those builds can't be changed.
- **It removes the most dangerous code in the study.** Today the pipeline writes files and the serve rebuilds the database from them on every start (`import_project` in `bristlenose/server/importer.py`). That rebuild deletes any session it can't find on disk, pinned quotes included (the review finding in the rulebook's plan), and it is why the serve writes name edits back to `people.yaml` (`_write_through_people_yaml`). A pipeline that writes the database directly needs neither.
- **Prior art.** SQLite's own essay, "SQLite as an application file format", argues for one database over a pile of files. Lightroom's catalogue, Zotero and Apple Photos each keep their state in one SQLite library beside the media.
- **No new dependency.** SQLAlchemy and Alembic are core dependencies in `pyproject.toml`, not part of the `serve` extra, so the CLI pipeline can write the database as it stands.

## What moves and what stays

The inventory is the persisted-file register (step 4a of the rulebook's plan); until it exists, this is from a sweep on 11 Dec 2026.

| Kind | Files | Fate |
|---|---|---|
| Researcher work and small study state | names (`people.yaml`, machine-owned since 11 Dec 2026), session pins and content keys (`.bristlenose/sessions.json`), `session-speakers.json`, `ingest-facts.json`, `house-codebooks.json`, `carried-starts.json` | **Move, stage 1.** |
| Pipeline outputs read back by the importer | `.bristlenose/intermediate/` extracted quotes, theme groups, screen clusters, topic boundaries, session segments, discussion, metadata, speaker info; transcript headers parsed back from `transcripts-raw/` | **Move, stage 2.** Paid model outputs become versioned tables. |
| Run state | `pipeline-manifest.json` (and its resume file), `pipeline-events.jsonl`, the run condition | **Move, stage 3.** |
| Identity anchor | `study.json`, `bristlenose-study.txt` | **Stays.** Identity must survive the database being lost or recreated (Re-analyse, `run --clean`); Spotlight indexes the text file. |
| Outputs | reports, transcript `.txt` and `.md`, clips, thumbnails | **Stay**, written from the database, never read back once stage 2 lands. |
| Large caches | screen text, scene strips, turn frames, scene colours, Whisper models | **Stay**, named by content and version: in the database they would swell every pre-upgrade copy. |
| Logs and re-identification records | `bristlenose.log`, `last-run-failure.log`, `pii_summary.txt` | **Stay**, apart on purpose so an export cannot carry them by accident. |
| The model-call record | `llm-calls.jsonl` | **Decided during the move** (open decision 3). |
| Per machine | `projects.json`, UserDefaults, Keychain, CLI config, timing histories, the MCP handshake | **Out of scope.** Not part of a study; Alembic governs each study's database. |

## Today's data flow, and the target

**Today.**
1. `bristlenose run` writes transcripts, intermediate JSON (`write_intermediate` defaults to on) and the study's small state files.
2. A serve start runs `import_project`, which reads those files and the transcript headers and reconciles the database to them: it creates what is new and deletes what it can't find.
3. Researcher edits go to the database; name edits are also written back to `people.yaml` so the next run sees them.
4. The Mac reads run state from files while a run is live (`EventLogReader.swift`, `PipelineRunner.swift`, `FreshRunProbe.swift` and about seven others).

**Target.**
1. `bristlenose run` writes the database directly, in short transactions, and writes outputs from it.
2. A serve start upgrades the database (R10) and opens it. No reconcile from files, so nothing is deleted because a file is missing.
3. Researcher edits go to the database only. The next run reads names, pins and decisions from the database.
4. The Mac reads run state from the database, read-only, as it already reads curation counts.

## The transition pattern, for every file that moves

The same four parts each time, so each move is small and reviewable:

1. **Expand.** A migration adds the table (R3: additive).
2. **Absorb, inside the upgrade's transaction.** After the migrations and before the integrity check in `run_migrations`, a step reads the file, at whichever released version it is (R7), and inserts its contents, if the table holds nothing for this study yet. It runs in the same transaction as the migration, so the schema change and the data arrive together or not at all, and the pre-upgrade copy covers both. It is not an Alembic migration, because migrations import no Bristlenose code (R5) and file readers are Bristlenose code. A file it can't read refuses the upgrade (R7's new rule: never save without the part you couldn't read), never absorbs half of it.
3. **Switch readers and writers.** Every reader reads the table; every writer writes the table. The file is no longer written. Older builds need no copy of it: they refuse the newer database anyway.
4. **Contract.** The file is left in place, untouched, for the contract window (rulebook open decision 5), so a researcher who restores a pre-upgrade copy still has the file that copy expects, then deleted by a later release. Nobody reads these files by hand, and a file left beside the table it was moved into is a second copy of the truth that only one side updates (owner, 11 Dec 2026).

**Tests, each mutation-proven:** for each moved file, the corpus test absorbs a fixture of every released version of it (the per-file fixtures, step 4c of the plan) and checks every value arrives; a damaged file refuses the upgrade and leaves the study byte-identical; an absorb that fails midway leaves neither table rows nor a changed revision.

## Stages

**Preconditions:** the rulebook plan's step 2 (the serve's write guard), step 3 (opening a study never deletes a session because a file is missing, which stage 2 makes permanent by retiring the importer) and step 4 (the register and per-file fixtures, which are this plan's inventory and test data).

**Stage 1: researcher work and small state.** Names, session pins and content keys, session speakers, ingest facts, the house-codebooks marker, carried starts. Small files, high value, and the database already has neighbouring tables (`persons`, `session_speakers`). The pipeline gains read access to the database for these (names, pins), which is the first time a run reads the study's database; it runs read-only and before the run writes anything.

**Stage 2: the pipeline writes the database; the importer is retired.** The large one. Each stage that writes an intermediate file writes its table instead (in its own short transaction, so an open report is never blocked for long), and paid model outputs become versioned rows keyed like their cache files today. Transcripts become outputs written from the database. `import_project` and `_write_through_people_yaml` are deleted. This stage removes more code than it adds.

**Stage 3: run state.** The manifest, events and run condition move in; the Swift readers that read them during a run switch to SQLite (read-only, WAL). Last, because the Mac reads these live and the change spans two languages.

**A command that writes a study out as JSON** (owner: yes, 11 Dec 2026). Intermediate JSON can be read by eye today; that goes. The command gives it back, and does more: a CLI user can hand a study to their own agent or another tool without running the serve (the MCP endpoint needs one running). Named `bristlenose export` by the owner; its design is [`design-cli-export.md`](design-cli-export.md). It is a new CLI command, so it lands with the three user-facing surfaces (README, man page, the website's CLI page). What it leaves out is decided with the export's rules: hidden quotes and re-identification records stay out unless asked for.

## The hard parts

- **Two writers.** SQLite allows one writer at a time. A run writing while a researcher edits the open report needs short transactions on both sides and the busy timeout the engine already sets; a run that holds a write transaction for a whole stage would block every edit.
- **The database becomes the single point of loss.** Studies often sit in iCloud Drive, OneDrive or Dropbox, which handle a live SQLite file and its `-wal` side file badly. The pre-upgrade copy, the write guard and the rulebook's known edge about sync clients matter more once everything is in one file.
- **Size of the pre-upgrade copy.** Moving paid model outputs in makes the database, and so each copy, larger. Measure on the largest trial studies before stage 2; if copies grow past a few tens of megabytes, keep the bulkiest outputs as content-named files.
- **Scope during the reliability phase.** Stage 2 touches the pipeline's whole output path. It is reliability work, not a feature, but it is large; it should start only once the seven-step plan is done.

## Decisions

1. **When** (owner, 11 Dec 2026): after the rulebook's seven-step plan; stage 1 first, as its own small piece.
2. **A command that writes a study out as JSON** (owner, 11 Dec 2026): yes, for CLI users handing a study to their agent or other tools as much as for debugging. Named `bristlenose export` (owner, 11 Dec 2026), and widened to every export the Mac app does that is easy to replicate, plus terminal formats: [`design-cli-export.md`](design-cli-export.md).
3. **`llm-calls.jsonl`** (owner, 11 Dec 2026): not yet; decided as part of the move. What reads it today: the Mac's Get Info window (Usage tab: tokens, models and estimated cost per stage of the last run, and calls since), the pre-run cost forecast (this study's own medians, ahead of the shipped baselines), the predicted cost written on each new row, the development-only run inspector (`/api/dev/run`), and `scripts/regenerate-cohort-baselines.py`, which builds the shipped baselines from the maintainer's trial studies. Every reader tolerates a missing or damaged file: Get Info shows no usage, the forecast falls back to the shipped baselines. Nothing a researcher made depends on it. It is capped at 1000 rows and kept out of exports and backups.
4. **Deleting moved files** (owner, 11 Dec 2026): delete once the contents are safely in the database, but only after the contract window, because restoring a pre-upgrade copy is a promise and that copy expects the file.
