---
status: rulebook, revision 5. The promise is the owner's (8 and 10 Dec 2026). The rules are the engineering that keeps it; each says what enforces it. Revision 2 applied an independent review (Fable, 10 Dec 2026). Revision 3 (11 Dec 2026) records the implementation: one approach reconciled from this rulebook and an independent one written blind (Codex), then attacked by a second Codex pass. Revision 4 (11 Dec 2026) adds the owner's ruling that betas are releases (R14) and how long pre-upgrade copies are kept, revised the same day after an independent review (Fable). Revision 5 (11 Dec 2026) records plan steps 1 to 3 as built. Open decisions are at the end.
last-trued: 2026-12-11
trued-against: HEAD@main on 2026-12-11
---

# Persisted data: the schema evolution rulebook

**Read this before you add, rename, remove or reinterpret anything Bristlenose writes to disk and reads back later.** That covers a column, a table, a field in a JSON or YAML file, an enum value, a file's location, and what a stored value means. It applies to people and agent sessions alike.

Until December 2026 the schema changed whenever a feature needed it, and the check was "the current build works". That was fine while the only studies were the maintainer's. Once a researcher keeps a study on their own disk, every format Bristlenose has ever written is a published contract: it can't be recalled, and a test of today's code says nothing about last spring's study. This rulebook replaces "remember to be careful" with rules a test can fail on.

The evidence behind it (what a study holds today, how often formats changed, prior art from Firefox, PostgreSQL, SQLite, Git, Delta Lake, Lightroom, Zotero and others) is in [the upgrade research report](research/reports/Seamless%20study%20format%20upgrades.md) and its notes.

## The promise

**Old study, newer Bristlenose: it opens, silently, with all its work, every time.** It doesn't matter which versions the researcher skipped or how long the study sat untouched. If something nobody foresaw goes wrong on a real Mac, the study is left exactly as it was before the upgrade began, and the next release can open it.

**Newer study, older Bristlenose: it says so plainly and touches nothing.** An older build can't understand data written for a feature it doesn't have, so "update to open this" is the honest answer. This case is rare: a second Mac, a colleague's older install, or the CLI lagging the app on the same folder. The older build changes nothing the researcher owns, spends nothing, and shows one calm line, never a crash screen.

No one can promise zero bugs. These rules promise **nothing the researcher had before an upgrade is lost, and no study is left half-upgraded**, and the tests check that mechanically. (Restoring a pre-upgrade copy would discard work done after the upgrade, which is why the copy is a safety net for a failed upgrade, and at most a last-resort way back to an older build, never an undo button.)

**A beta's study opens in the release that follows, silently, with all its work.** A researcher who tries a beta on their key study, or does a day's work in a new feature, gets that work in the release, upgraded like any other study. Beta testers are the keenest researchers; corrupting their study, or throwing their beta work away instead of upgrading it, would abuse their trust, however few they are (owner, 11 Dec 2026). R14 is how: a build is frozen before it leaves the machine, so the release that follows can always read what it wrote.

**Builds already shipped can't be changed.** Every build up to and including 0.49.0 refuses any study whose Alembic revision it doesn't ship, and reads a newer `study.json` as absent. The rules below protect builds from the first release that carries them; for older builds the only protection is to add database migrations rarely.

## Words used here

- **Released**: present in any git tag or any build uploaded anywhere (TestFlight, App Store, a `.dmg`, PyPI, Homebrew, Snap, Copr). A store build can be uploaded by hand before its tag, so "tagged" alone is not enough.
- **A study's format**: the chain of frozen migrations it has run, each known by its name and its fingerprint (`released-migrations.json`), plus the version of each file (R7). This, not a version number, is what decides whether a build can open a study: 125 release tags had written 22 database formats by 11 Dec 2026. A version number names a build, for people and for messages; it says nothing a build can rely on about the format, and "beta" or "release" says even less (owner, 11 Dec 2026).
- **Format epoch**: one combination of every persisted format (Alembic head plus each file's version). Many releases share an epoch.
- **Format number**: an integer constant each build carries, raised by one whenever its formats change.
- **Researcher-work files**: the database's main file plus every file R1 classifies as researcher work. This is the set the "touches nothing" tests check.

## What counts as persisted

Everything below outlives a run and is read back by a later build, possibly a much later one. **This table is incomplete** (about 44 kinds of file by a sweep on 11 Dec 2026, against 14 rows here); step 4 of the plan replaces it with a register the tests hold. The last column is what **shipped builds** do when they meet a newer version of the file; a rule may not assume they do anything better.

| Store | Where | Version today | Shipped builds on a newer one |
|---|---|---|---|
| Study database | `.bristlenose/bristlenose.db`, Alembic | revision id, linear chain 001 to 029; new ones random hex (R6) | refuse (exit 2, one English line, `_create_admitted_app` in `cli.py`) |
| Study marker | `study.json` | `schema` 1 | **read it as absent** (`study_marker.py:91-93`), so may mint a new study id |
| Session registry | `.bristlenose/sessions.json` | `version` 3 | refuse (`session_registry.py:219-222`) |
| Pipeline manifest | `.bristlenose/pipeline-manifest.json` | `schema_version` 1, never read | drop unknown fields on rewrite; an unreadable one reads as absent, so stages re-run (`manifest.py:197-202`) |
| Run events and run condition | `.bristlenose/pipeline-events.jsonl` | `SCHEMA_VERSION` 1 | fail closed on a known event that no longer fits |
| People | `people.yaml`: machine-owned, written and read only by Bristlenose; hand editing is not supported (owner, 11 Dec 2026). It still carries the researcher's name edits into the next run (write-through, `_write_through_people_yaml` in `server/routes/data.py`) | none | read what they know |
| Intermediate JSON, speaker info, metadata | `.bristlenose/intermediate/` | mostly none | a file that fails validation is a cache miss, recomputed and possibly re-paid |
| Screen-text index | `.bristlenose/` | versioned | older indexes deleted |
| Transcripts | `.txt` with parsed headers and timecodes | none | parsed by a fixed reader |
| Re-analyse backup | set-aside tree from the last Re-analyse | whatever wrote it | may be restored by a later build |
| Mac project list | `projects.json` (Application Support) | `Project.currentSchemaVersion` 1 | set the file aside as damaged |
| Mac run queue, preferences | UserDefaults | `runQueue.v1`; preferences none | exact-match decode |
| Report preferences | SPA `localStorage` | per key | per key |
| CLI configuration | `~/.config/bristlenose/` | none | read what they know |

**Readers outside the Python models also depend on the schema.** The Mac app reads the study database with its own SQL (`GetInfoReaders.swift`, `CurationCountsReader.swift`, `SourceFilesReader.swift`), as does `bristlenose/curation_counts.py`. They read studies that may not have been upgraded yet, so they must work on every format, and a contract step (R3) can break them. `curation_counts.py` reads each older schema the way its upgrade will convert it, and `tests/test_curation_counts_kinds.py` holds that, for every archived format, the counts before the upgrade equal the counts after (until 11 Dec 2026, every study from before 0.35 read as "couldn't count"). **The Swift readers are not held yet:** `CurationCountsReader.swift` still returns "couldn't count" for a study from before 0.35 that no build has opened since. That is safe (the Re-analyse sheet asks whenever it can't count) but not seamless; porting the column-aware reading and a Swift test over the corpus is owed.

Every store is one of three kinds, and the kind decides how hard its migration must be:

- **Researcher work**: stars, tags, edits, hidden quotes, names, speaker choices, codebook decisions, arrangements, quote breaks. Must migrate perfectly, forever.
- **Free to rebuild**: anything derivable from files already on disk without a model call. Discard it when stale.
- **Paid to rebuild**: anything that cost an LLM or transcription call (intermediate JSON from LLM stages, elaboration caches, proposed tags, Signals snapshots, cloud transcripts). Keep it, version it, and never rebuild it silently.

## The rules

Each rule has its reason, where Bristlenose stands today, and what enforces it. "Planned" means the test is designed but not written yet.

### R1. Classify before you persist

Every table and every persisted file is registered as researcher work, free to rebuild, or paid to rebuild, in one register that code reads. A table that mixes kinds (`session_speakers`, `proposed_tags` with its `decided_by`, `projects`) is classified per column; every other table is classified whole. Anything that needs "the researcher's tables" derives it from the register.

*Why:* only researcher work needs a flawless migration; the other two can be versioned caches. A hand-kept list goes stale silently.
*Today:* `_CURATION_TABLES` (`bristlenose/server/importer.py:299`) is a hand-kept list, deliberately "named rather than derived" by its comment (`importer.py:296-298`). It already lacks `quote_breaks` (migration 026) and `tag_overview_states` (029). This rulebook overrules the comment: the list's purpose is re-checked against the register when the register lands.
*Enforced by:* a structural test that fails on any unclassified table or file, like `tests/test_serve_export_coverage.py` does for routes. Planned.

### R2. A released migration never changes

Once a migration has been released (see "Words used here"), its file is frozen. A mistake in it is fixed by a new migration.

*Why:* a study already upgraded by the old text will never run the new text. Editing history splits users into two schemas that share a revision id.
*History:* 9 commits edited migration files after they landed on `main`. Only 004's edits (`7aaa7f375`, `fe02a7d29`, typing tidy-ups) came after a release; five others (011, 021, 022, 025, 029) changed on `main` before their first tag, after trial studies could have run the old text. On 11 Dec 2026 all 29 files matched the copy in v0.49.0 exactly.
*Enforced by:* `tests/fixtures/released-migrations.json` records, for every migration a build shipped (a release tag, or an upload frozen with `--ref`, R14), its git blob id, its revision ids and the first and latest build that shipped it. `scripts/build-study-corpus.py` appends to it and never changes an entry; `test_a_released_migration_never_changes` (`tests/test_schema_rules.py`) recomputes each file's blob id from its bytes and fails on any edit or deletion, and `test_the_register_lists_every_migration_a_tag_shipped` fails when a newer tag shipped a migration the register lacks. Mutation-proven.

### R3. Changes are additive; removal goes through expand and contract

Adding a table, or a column that is nullable or has a default, is always allowed. Renaming, dropping, or changing what a stored value means is never done in one step:

1. **Expand**: add the new shape and copy the data into it. Code writes both shapes and reads the new one, falling back to the old.
2. **Contract**: drop the old shape no sooner than the window in open decision 5 (releases and months, since there is no telemetry to say which builds are still in use), and raise the read floor with it (R8).

*Why:* from the first release that carries R8, an additive change keeps later older builds able to read a newer study, and the expand step gives the Mac's own SQL readers a release to catch up. It does nothing for builds up to 0.49.0, which refuse any new migration.
*Today:* 19 of 29 migrations are purely additive; 004, 013 and 025 remove or rebuild.
*Enforced by:* review for meaning changes, which no test can see. A test that any migration dropping a table or column also raises the read floor is planned.

### R4. One route to a schema

There are exactly three starting points, and each has one route (`init_db` in `bristlenose/server/db.py`):

1. **Empty database**: `create_all()`, then stamp `001` and run every migration, each guarded against what `create_all()` already made. This is how a new study has always been built, so a new study and an upgraded one go through the same migration code.
2. **Alembic-managed database**: migrations only. Never `create_all()`.
3. **A database short of revision 001's baseline**: a study from before Alembic (tables, no `alembic_version`; 0.9.4 to 0.14.3), **or one a release from 0.14.4 to 0.49.0 opened and stamped `001` blind**, which may since have been upgraded partway or to head. The frozen repair in `bristlenose/server/study_format.py` (`_LEGACY_TABLES`, `_LEGACY_COLUMNS`, copied from what 0.13.0 wrote and from v0.14.3's `_migrate_schema()`) adds what is missing, inside the upgrade's transaction and after its copy, then the study is stamped `001` if it had no revision, and migrated. No migration drops any of those tables or columns, so adding them at any revision is safe.

A database upgraded from any format must end with a schema **no stricter than a fresh one's**, compared after normalisation (columns with type affinity, nullability and default; unique constraints; indexes; foreign keys; check clauses), never by raw `sqlite_schema` text, because `ADD COLUMN` appends and can't add every constraint `create_all()` does. Looser is allowed: an extra SQL default, or nullable where a fresh study is `NOT NULL` provided no `NULL` is actually stored. Anything missing or stricter fails, unless it is declared in `tests/fixtures/study-corpus/declared-schema-differences.json` (empty on 11 Dec 2026) in a commit that says why; a declaration that no longer occurs also fails, so the register cannot rot.

*Why:* when tables appear in an old database from today's models before the migrations run, the migrations stop being the record of how a study reached its shape, and an older build that is about to refuse a newer study has already written to it.
*History:* until 10 Dec 2026 `init_db` ran `create_all()` and then the migrations on every open, and stamped a pre-Alembic study `001` blind. `001_baseline.py` is a no-op, so a 0.12.2 study never got `quote_tags.source` and two of the maintainer's real studies could not open ("no such column: source"). `tests/test_migrations.py` built its "pre-Alembic" database with today's `create_all()`, so it could not catch this: a gate that could not fail.
*Enforced by:* `tests/test_study_upgrade_corpus.py`, on every archived study, including those made by real pre-Alembic releases and those a later release opened blind (chained fixtures). Mutation-proven: skipping the repair fails it.

### R5. A migration is a frozen snapshot

A migration uses Alembic operations and plain SQL, with any table shapes it needs written out inside the file. It never imports Bristlenose code. (`alembic/env.py` imports `bristlenose.server.db` to find the metadata; that is the environment, not a migration, and is allowed.)

*Why:* app models change after a migration ships; a migration that imports them changes with them, and replays differently for a year-old study.
*Today:* kept. None of the 30 migrations imports from `bristlenose` (three mention it in comments).
*Enforced by:* `test_migrations_never_import_bristlenose` (`tests/test_schema_rules.py`) parses every migration and fails on any `bristlenose` import. Mutation-proven.

### R6. Revision ids are random; there is one head; unreleased migrations never touch a real study in place

New migrations take Alembic's random hex revision ids; filenames keep an ordinal prefix for people. The chain has exactly one head. A build whose head revision is not in `released-migrations.json` (R2) does not migrate a study in place (the register lives in `tests/fixtures/` and isn't shipped, so this check needs it, or a flag derived from it, baked into the package at build time): it migrates a copy, or proceeds in place only when `BRISTLENOSE_DEV_MIGRATE_IN_PLACE=1` is set.

*Why:* sequential ids collide across branches. A study migrated by a branch's `030` looks "at head" to a `main` that later ships a different `030`, so `main`'s migration never runs. The check is mechanical because a build can't know what branch it came from or which studies are "real".
*Today:* 001 to 029 keep their sequential ids (released, so frozen by R2). Every new migration is started with `scripts/new-migration.py`, which takes a random 12-hex-digit id and the current head as its parent and writes the obligations into the file's header. Builds still migrate whatever they open, in place; what an unreleased head does is open decision 6. Meanwhile the pre-upgrade copy (R10) makes a branch build's upgrade of a trial study recoverable: quit Bristlenose, delete `bristlenose.db` and any `bristlenose.db-wal` and `-shm` beside it, and copy `pre-upgrade-from-<revision>.sqlite` (the revision the study was at) to `bristlenose.db`.
*Enforced by:* `tests/test_schema_rules.py`: one root, one head, no two migrations sharing a parent or a revision (`test_one_head_and_a_linear_chain`); a new migration's id is 12 hex digits (`test_a_new_migration_takes_a_random_id`); the sequential ids are closed (`test_every_grandfathered_id_is_released`). Mutation-proven. The "unreleased head migrates a copy" test is planned with decision 6.

### R7. Every persisted file has a version, readers check it, and versions move rarely

- Every JSON or YAML file a later build reads carries a version field.
- **Adding a field never bumps the version.** Readers keep fields they don't understand and write them back unchanged.
- **Bump a version only when an older reader would misread the file**, and check the "shipped builds" column first. `study.json`'s `schema` must not be bumped while builds up to 0.49.0 are in use: they would read the bumped file as absent and could mint a new study id.
- An unknown value or a newer version gets an explicit outcome: open, open read-only, or refuse. **Never "the file isn't there".**
- A newer file is never rewritten by an older build.
- **A reader that fails on part of a file never saves the file without that part** (owner, 11 Dec 2026). A field it knows but can't parse (a bug, or a value it never expected) is written back exactly as it was read, or the whole file opens read-only. "Read what I understand, then save" loses work with no error: a newer build that can't parse an older build's decorations on quotes would otherwise write its next version without them.

*Why:* "treat as absent" is the expensive failure: an unreadable manifest re-runs every stage and can pay for them again; an absent `study.json` can split a study's identity.
*Today:* the manifest's `schema_version` is never read; Pydantic drops unknown fields when the manifest is rewritten; an unknown `StageStatus` makes the whole manifest read as absent (`manifest.py:197-202`); intermediate JSON is mostly unversioned.
*Enforced by:* a test that every persisted model round-trips an unknown field and declares a version, and a test that a known field holding a value its reader can't parse survives a read and a save unchanged (or the file is refused for writing). Planned (step 7 of the plan).

### R8. A study records the oldest build that may read it and the oldest that may write it

Each build carries a **format number** (an integer constant). The database records, outside Alembic's own table:

- `PRAGMA application_id`: a fixed constant marking the file as a Bristlenose study.
- `PRAGMA user_version`: the **read floor**, the lowest format number that can safely read this study.
- A one-row table `study_format`: the **write floor** and the version of the last build that wrote the study.

A build reads these with a plain read-only SQLite connection before anything else (R9). If its format number is below the read floor, it refuses with a typed exit code. If it is at or above the read floor but below the write floor, it may open the study read-only, once read-only opening exists (decision 4); until then it refuses. **Any new migration raises the write floor** to the current format number, because an older build writing into a newer database would skip the newer build's backfills (021's ordinals, 025's sent register, 029's seed) and can fail on new `NOT NULL` columns. Only a contract step (R3) raises the read floor. `application_id` 0 and `user_version` 0 mean a database from before this rule, handled as today.

*Why:* this is the Delta Lake model (separate reader and writer requirements), with the same decision-from-data that SQLite's file header and Git's repository extensions give. It replaces catching Alembic's "locate revision" error text.
*Today:* the only signal is that error, matched as text (`bristlenose/server/db.py`, `run_migrations`). The refusal is one English line (`bristlenose/cli.py:247`) that the Mac shows as "Failed to start".
*Enforced by:* the older-build tests below. Planned.

### R9. Opening a study changes nothing and spends nothing until the version check has decided

The first thing any command does with a study, `serve` and `run` alike, is the R8 check through a raw read-only SQLite open (`mode=ro`, no pragmas) plus reading each file's version. Before it decides, nothing in the researcher-work files is created, migrated, imported, deleted or reindexed, and no pragma is set (`journal_mode=WAL` is a write). The run log is the only file written early, and it lives outside the researcher-work files. Opening a study never calls an LLM or any cloud service, after an upgrade or otherwise.

*Why:* every safeguard today is reached after the build has already written to the study. And a researcher opening a year-old study must not be charged for it.
*Today:* `init_db` first reads the database through `study_format.probe`, a fresh `mode=ro` connection that sets no pragma (its URI built by `read_only_uri`, never by interpolating the path: a `?` or `#` in a folder name otherwise drops `mode=ro` and makes SQLite create an empty file beside the study, 10 Dec 2026). Serve start refuses a study a newer build wrote (its database, or the one a crashed Re-analyse set aside) **before** crash recovery moves or deletes anything (`refuse_a_newer_study`, called in `create_app` ahead of `reclaim_after_crash`; until 11 Dec 2026 recovery ran first). A newer study or a file that isn't a study is refused before the engine's first connection, so `journal_mode=WAL` is never set on it; the only trace a refusal may leave is an empty `-wal` and a `-shm` beside a study already in WAL mode, which SQLite creates for any read. `create_all()` runs only on an empty database. Still open: every command logs to `.bristlenose/bristlenose.log` before the check, and serve start may rebuild Signals snapshots whose `payload_version` is out of date when a cloud key is configured (`_schedule_missing_signal_snapshot`, `bristlenose/server/app.py`); whether that reaches the LLM on a cache miss is not yet measured.
*Enforced by:* `test_a_newer_study_is_refused_untouched` (rollback-journal and WAL studies, every byte compared), `test_a_bare_version_stamp_from_a_newer_build_is_refused_untouched`, `test_a_file_that_is_not_a_study_is_refused_untouched` and `test_a_newer_study_is_refused_before_crash_recovery_moves_anything` (the whole folder compared, both trees) in `tests/test_study_upgrade_safety.py`; `test_no_sqlite_uri_is_built_by_interpolating_a_path` sweeps the package for the URI trap. Mutation-proven: running `create_all()` before the probe, or letting a newer study through to Alembic, fails them. A no-LLM-call check on open is planned.

### R10. An upgrade is one real transaction, after a verified copy, under the write lock

`run_migrations` in `bristlenose/server/db.py`, for a study that exists and is behind (or short of its baseline, R4):

1. Put the driver in manual transaction mode (`isolation_level = None`, set before any transaction is open, because setting it commits one) and switch foreign-key enforcement off (a batch-mode table rebuild needs it; the pragma is ignored inside a transaction).
2. `BEGIN IMMEDIATE`: the write lock. A second process opening the same study waits on SQLite's busy timeout. Nothing else can write until this one commits or rolls back.
3. Read the tables and the revision **again**, inside the lock: the probe's answer may be stale by now. A revision this build doesn't know (a newer build upgraded it meanwhile) is refused here, before any copy is kept. If another process has already upgraded it to this build's head, there is nothing to do.
4. **Copy first.** If no copy has been made yet, let go of the lock and make one: `study_format.make_copy` copies **from this same connection** (the backup API can't read through a connection holding its own write lock, so it runs between transactions), with SQLite's backup API, which includes whatever is committed in the write-ahead log. Copying from the connection, not by reopening the path, means the copy is of the file being upgraded even if a Re-analyse restore has swapped the study's folder since the engine opened it. The copy is switched out of WAL mode (one self-contained file), its `integrity_check` and every table's row count are checked against the original, and it waits under a name unique to this process. Then take the lock again and go back to step 3. If `PRAGMA data_version` shows another connection committed since the copy was made (the serve saving a star, say), the copy is out of date: discard it and copy again (at most five times, then refuse). The same goes for a copy whose row counts don't match the study's because a commit landed while it was being checked. The copy is created owner-only (`0600`), like the database: it holds participant names and every quote.
5. If the file at the study's path is no longer the one this connection opened (a Re-analyse restore swapped the folder), refuse: the copy would land beside another study. Otherwise install the copy as `pre-upgrade-from-<revision>.sqlite` (`pre-upgrade-from-pre-alembic.sqlite` for a study from before Alembic). **One copy per revision upgraded from:** a later upgrade never overwrites an earlier one's copy. If the copy can't be made or installed, the upgrade does not start, and the researcher is told to check disk space.

   **Retention (owner, 11 Dec 2026).** Each copy gets a small record beside it when it is made (`pre-upgrade-from-<revision>.json`: the version and build that made it, and the date). A copy is deleted when **both** hold: a build with a higher version than its maker has opened the study successfully (the cutover), and the copy is more than **90 days** old. 90 days is TestFlight's limit, Apple's and not ours to change: a copy is always made after its build was uploaded, so no TestFlight build that made a copy can still be running when the copy turns 90 days old, and a beta tester's way back outlasts the beta. (A `.dmg` build stops after 30 days, `AlphaBuild.swift`, inside that.) Only a build that opened the study deletes copies; a build that refuses a study touches nothing (R9), so a researcher back on an older build still finds the copy. The rule uses only facts a build has: no build can tell whether it is a beta, because a TestFlight build and the App Store build of the same version are one binary (`DistributionChannel.swift`). Without a cutover, a copy is kept until a later version opens the study; there is no long backstop (owner, 11 Dec 2026). Deleting data through Bristlenose deletes the copies too (owner, 11 Dec 2026; decision 3). Not built yet: today every copy is kept.
6. Complete revision 001's baseline if it is short (R4), stamp `001` if there was no revision, and run the migrations, all inside the same transaction.
7. Before the commit: `PRAGMA integrity_check` must say `ok`, and `foreign_key_check` must report no more problems than it did before the upgrade.
8. Commit. Any exception at any step rolls back everything: every `CREATE`, `ALTER` and row change. A copy not yet installed is deleted.
9. In a `finally`: restore the driver's mode and switch foreign keys back on before the connection returns to the pool.

Every failure reaches the researcher as one sentence (`StudyUpgradeError`): the study was left as it was, or another copy of Bristlenose is using it. The cause and its traceback go to the log. The CLI prints the sentence with exit 2, and the Mac shows that line under "Failed to start". A study is never left half-upgraded.

A database SQLite can't read at all (damaged, or not SQLite) gets one sentence too, and is not touched.

**What "left as it was" means, exactly.** A refused study (newer, or not a study) is byte-identical. A failed upgrade keeps every value, the schema and the revision exactly as they were, but the file may have been switched to WAL journal mode, because the engine's first connection sets it (as every serve has since WAL mode landed). That is a header change, not a change to the researcher's data, and the study opens in any build.

*Why this and not "migrate a copy, then swap it in"* (revision 2's design, and the blind rulebook's): SQLite's own journal already gives all-or-nothing, once the driver stops committing DDL early, and it does so for every reader at once. Swapping a new file over the database breaks what holds the old one open: the serve's pooled connections keep the old inode (the `run --clean` incident, `ensure_schema`), a `-wal`/`-shm` pair belongs to the file it was made for, the Mac's `immutable=1` readers assume the file doesn't change under them, and in iCloud Drive or Dropbox a swap can upload as a conflict copy. In place, inside one transaction, with a verified copy beside it, has none of those problems and is the same promise.

*History:* until 10 Dec 2026 migrations ran in place without a real transaction. pysqlite in its default mode doesn't open a transaction until the first row change, so DDL committed as it ran: verified with SQLAlchemy 2.1.3, a `CREATE TABLE` and `ALTER TABLE` survived `rollback()`, and a failed open of a pre-Alembic study left 6 and 12 new tables behind in two real studies. There was no copy. A latent second bug: after a batch-mode migration, the pooled connection went back with foreign keys off, because the `PRAGMA foreign_keys=ON` ran inside the driver's implicit transaction, where SQLite ignores it.
*Constraints:* the copy must not reuse the Re-analyse "previous" slot in `output_backup.py`, which crash recovery puts back. A conflict copy a sync client makes (`bristlenose 2.db` and the like) is never opened as the study. **Not done yet:** a study folder that shows signs of a past analysis but has no database must not be given a fresh, empty one (today `ensure_schema` and an empty-database open would make it a silently blank study).
*Enforced by:* `tests/test_study_upgrade_safety.py`, on the oldest archived study (the longest path: the repair and all 29 migrations, over 100 statements): an exception injected at 40 points through the upgrade leaves every value and the revision exactly as they were; the process killed (`os._exit`) at 6 points leaves a study that opens and upgrades cleanly; no copy means no upgrade; four processes racing to open one old study end with one upgrade and exactly one copy, equal to the original; a star saved between the copy and the lock is in the copy; another process upgrading between the copy and the lock leaves no stray copy; a newer build upgrading meanwhile is refused and its copy kept; a commit while the copy is checked means a fresh copy, not a refusal; the copy is owner-only; a study whose folder was swapped while opening is refused with both studies untouched; a damaged database gets one sentence; a newer study is refused as newer even when its events can't be read, through the serve and the CLI; a migration that orphans rows is rolled back by the check before the commit; foreign keys are on afterwards on every pooled connection; a study locked by another process gets the "another copy" sentence. Mutation-proven, one mutant per step: removing `BEGIN IMMEDIATE`, the copy, the re-check under the lock, the `data_version` check, the stale-copy discard, copying from the connection, the copy's journal switch, the retry on a changed copy, the copy's permissions, the swapped-folder refusal, the damaged-file sentence, the newer check's place before the startup check, the check before the commit, or the restored foreign keys each fails a test.

### R11. A dormant study is an old starting point, and more than a database

A study untouched for a year meets every change since at once. So:

- every non-database file it holds must upgrade too (R7);
- a parser or prompt version bump must not turn its paid caches into misses that silently re-pay (R9);
- its files may be cloud placeholders (iCloud Drive and Dropbox evict untouched files), so the upgrade materialises what it reads with a bound, through `fs.ensure_materialised`, and never treats a placeholder as damage;
- the Mac's own records of it (`projects.json`, the folder's security-scoped bookmark) were written by an older app and follow R7's keep-what-you-don't-understand rule;
- a Re-analyse backup tree written by an old build is itself an old study if a later build restores it.

*Enforced by:* the archive includes an evicted-study case and the no-repay check. Planned.

### R12. Data is never "re-run" as a migration strategy

A migration that can't carry researcher work across does not ship. "Existing projects are re-run, not migrated", the ruling for migration 013 on 3 Oct 2026, was acceptable with no users. It isn't now.

*Enforced by:* the corpus test compares every value of every row, so lost work fails it; a deliberate conversion is declared with a verifier, never skipped.

### R13. The support floor is declared, and pruning happens only at a watershed

The oldest format Bristlenose upgrades from is written down. Old migrations are removed only at a declared watershed release, never before 1.0, and the release notes say so.

*Why:* Firefox pruned Places migrations from before 68 at 72, and its old test fixtures had already rotted. Pruning silently strands the dormant study.

### R14. A beta is a release: nothing leaves the machine with a migration that isn't frozen

"Released" (see "Words used here") already includes TestFlight builds, `.dmg` builds and anything uploaded anywhere. R14 makes that enforceable: **a migration is frozen by the commit that adds it to `released-migrations.json`, and no build leaves the machine unless every migration it carries is registered with the same blob, from a tree with no modified or untracked migration files.** Freezing then comes before the build, and R2's existing test holds it. From then on:

1. The release that follows must open every study a beta wrote, silently, with all its work. A beta migration that turned out wrong is fixed by a new migration on top, never by editing or replacing it, and a registered migration is never removed from the chain, even if its feature is.
2. A feature dropped before the release keeps its data: what a researcher made in it is researcher work (R1), its data is carried or kept, never dropped with the feature (R12), and its tables go only through expand and contract (R3).
3. The archive gains a study written by each shipped build whose head differs from the last archived one, and the corpus test upgrades it to head like any tagged release's. Going from a beta's format to the release is then tested, not assumed.
4. Two betas in flight are two released formats; a tester moving from the newer to the older is the older-build case (R8).

*Why:* owner, 11 Dec 2026 (see the promise). A shipped migration that changed before the release does one of two things to a tester's study. Changed under the same revision id, it is never re-run, so the study opens silently on a schema that differs from everyone else's (R2's reason). Replaced or dropped, the release doesn't know the revision and refuses the study as newer, and no update exists that reads it. The 8 Dec 2026 incident was this on the maintainer's trial studies, from a branch build; R14 keeps it from reaching a tester. Restoring the pre-upgrade copy is not the answer: it loses the beta work and forks the study (Known edges).
*Today:* enforced since 11 Dec 2026 (plan step 1). The register is append-only and has one published head. `scripts/build-study-corpus.py --ref <commit>` freezes a build's migrations as `upload:<commit>` and archives a study made by that commit's own code, before the build leaves; tags then move `latest_release` on, and never change an entry. There are no CLI pre-release tags; a tag such as `v0.50.0rc1` would publish (`release.yml` fires on `v*`) while the builder ignores it, so register its commit with `--ref` first, like any upload.
*Enforced by:* `scripts/check-migrations-frozen.py` on every route a build leaves by: `build-all.sh` and `build-dmg.sh` pre-flight on the tree, `check-pkg-shippable.sh` and `check-dmg-shippable.sh` on the app inside the artefact, the Release configuration's Copy Sidecar Resources phase (an Organizer upload runs neither script), `release.yml` on the wheel and sdist, and `snap.yml` in a run that can publish (a dispatch for edge, a tag for stable). In a git checkout it also refuses a register or corpus not yet committed: the commit is the freeze. A migration is frozen when a build leaves, not when its file lands, so nothing in the everyday suite requires the tree to be frozen: the gates' test fixtures and the Release archive rehearsal carry the registered migrations (`scripts/copy-frozen-migrations.py`), not the tree's. Its self-test, `scripts/test-check-migrations-frozen.py` (run by `tests/test_gate_selftests.py`), drives each refusal red and fails if a caller stops calling it. `tests/test_schema_rules.py` checks the register only ever grows across its git history, every upload has an archived study, every entry's revision ids match its file, and the builder's rules on a scratch git repository (append, fork, two new heads, edit, removal). Mutation-proven. Not covered: a build copied off the machine by hand without any of these routes; a call left on a live line but disarmed (the caller pin reads text; the pkg and dmg self-tests prove those two by behaviour); and in CI, the register's history test, whose shallow checkout has one commit of it (the maintainer's full run before every commit has all of them).

### R15. New researcher work and study state go in the database, never in a new file

A new kind of researcher work (anything R1 would classify as researcher work) or of study state that a later build reads back goes in the study's database, as a migration. It never gets a new JSON, YAML or text file of its own. Existing files are moved in by a staged plan ([`design-study-state-into-the-database.md`](design-study-state-into-the-database.md)), not one at a time as features touch them.

Files remain for four things only: the study's identity anchor (`study.json`, `bristlenose-study.txt`), which must survive the database being lost or recreated; outputs written from the database and never read back (reports, transcripts, clips); large caches named by content and version (screen text, scene strips, frames); and logs and re-identification records, kept apart so an export can't carry them by accident.

*Why:* owner, 11 Dec 2026. The database has one governed mechanism (Alembic, one transaction, every released format tested), and an older build refuses a newer database untouched; a file is read by older code that can save over what it doesn't understand (R7's gaps, which builds up to 0.49.0 can never close). Every new file is one more format with its own versioning, readers in two languages, and a hole the corpus doesn't cover until someone builds one.
*Today:* about 44 kinds of persisted file (step 4 of the plan); the pipeline writes files and the serve rebuilds the database from them on every start (`importer.import_project`).
*Enforced by:* review, until the register (step 4a) exists; then a register entry of kind researcher work or study state outside the database fails a test unless it is listed as one of the four exceptions or as awaiting the staged move.

## How an upgrade runs

As built (11 Dec 2026). The R8 floors are not built yet; they will join the first step.

```
init_db(engine)
  └─ probe: fresh mode=ro connection, no pragma; classifies the file
       ├─ newer revision            → StudyIsNewerError: "Update to open it." Nothing written.
       ├─ not a study               → NotAStudyError. Nothing written.
       ├─ empty                     → create_all, stamp 001, every migration (guarded)
       ├─ current, baseline whole   → open
       └─ behind, pre-Alembic, or baseline short (blind-stamped by 0.14.4–0.49.0)
            → run_migrations: manual mode, BEGIN IMMEDIATE, re-read revision,
              verified copy (pre-upgrade-from-<rev>.sqlite), repair baseline,
              stamp 001 if unstamped, upgrade to head, integrity + foreign-key check,
              COMMIT — or ROLLBACK and one sentence: the study is as it was
```

## The test apparatus

**Read this before changing anything Bristlenose persists.** It is what turns the promise into something a red test can refuse. A session that edits a migration, `models.py`, the probe, or a reader of the database is reminded by `.claude/hooks/persisted-format-reminder.sh`; Codex and other harnesses are pointed here by `AGENTS.md`.

### The corpus: every study format a release has made

`tests/fixtures/study-corpus/` holds one SQLite study per **distinct schema** among all release tags from 0.9.4 on (22 on 11 Dec 2026, from 125 tags), plus the **chained** states (below). Each is built by `scripts/build-study-corpus.py`, never by hand:

- The release's own code makes it: `git archive <tag> bristlenose`, then that tree's `init_db` on an empty file, in a subprocess with `-I`. Old releases' code runs against today's virtual environment; it worked for all 125 tags, so no dependency pinning was needed (open decision 2 is moot unless that changes).
- Every column of every table is filled, three rows each, with deterministic values of the right type, inserted in foreign-key order: so a migration that drops, truncates or re-types a value has something to lose. Values are synthetic, not meaningful; a reader branch that needs a meaningful combination (a confirmed name in project 1) is exercised by giving the copy real curation in the test (`_curate_everything` in `tests/test_curation_counts_kinds.py`).
- `fixture.json` records the tags it covers, the source commit, the revision, the schema signature, the row counts and the runtime that built it.
- **Chained fixtures** (`v0.12.0+v0.20.0`): a pre-Alembic study, then opened once by a later release, left exactly as that release left it, failure included. Every release from 0.14.4 to 0.49.0 is tried on every pre-Alembic format; a result is kept when its schema, revision or outcome is new. These are the states a real researcher's dormant study can be in, and the corpus missed one until 11 Dec 2026 (c19 among the maintainer's trial studies).

Commands:

```
.venv/bin/python scripts/build-study-corpus.py            # add fixtures for tags not yet covered; append to the register
.venv/bin/python scripts/build-study-corpus.py --chains   # also the chained states (about 10 minutes)
.venv/bin/python scripts/build-study-corpus.py --check    # exit 1 if a tag has no fixture or the register is stale; writes nothing
.venv/bin/python scripts/build-study-corpus.py --ref HEAD --label "0.50.0 (7400)"   # before a build leaves (R14)
```

**After every release tag, run the builder and commit `tests/fixtures/study-corpus/` and `tests/fixtures/released-migrations.json`** before anything else lands. `test_every_release_tag_has_an_archived_study` fails until you do (it skips in CI, whose shallow checkout has no tags; the maintainer's full run before every commit has them). Fixtures are committed and never regenerated in normal work: an old release may not be rebuildable later.

### What the tests demand: the quality bar

Every test below runs in the default `pytest` (not behind `slow`), so CI and the pre-commit full run block on it, and each was proven able to fail by breaking the code on purpose.

| Test | The bar |
|---|---|
| `tests/test_study_upgrade_corpus.py` | Every archived study, opened through the serve's own path, reaches head. **Every value of every row is identical** after the upgrade, except: columns a migration mints (`MINTED` in `tests/study_corpus.py`: random ids, timestamps), and declared conversions (`CONVERSIONS`, each with a verifier that re-derives the expected value from the original, never a skip). Integrity check clean; no new foreign-key problems; schema no stricter than a fresh study's (R4); a pre-upgrade copy equal to the original exists (and none is made when the study was already current); a second open changes nothing; two upgrades of the same study agree except for minted values. |
| `tests/test_study_upgrade_safety.py` | All-or-nothing and refusals, on the oldest study (R10, R9): failure injected at 40 points, process killed at 6, newer and foreign files byte-identical, no copy no upgrade, four racing processes, rolled back on broken references, foreign keys restored, one sentence for every failure, folder names with `#`, `?` and `%`. |
| `tests/test_schema_rules.py` | Released migrations never change; no `bristlenose` import in a migration; one head, linear chain; random ids for new migrations; the sequential ids closed; every release tag archived; the register lists every shipped migration (R2, R5, R6). |
| `tests/test_curation_counts_kinds.py` | For every archived format, `curation_counts` counts the same before the upgrade as after it, with every kind of curation set: an un-upgraded study is never under-counted, so `run --clean` never discards work without asking. |
| `tests/test_migrations.py`, `tests/test_serve_moderator_identities.py` | Per-migration checks written with each migration. |

**When one of these goes red, the change is wrong, not the test.** A red corpus test means a real researcher's study would lose work or fail to open. The only legitimate edits are: a `CONVERSIONS` entry with a verifier for a deliberate change of meaning (R3); a `MINTED` entry for a column a migration fills with a fresh random or time value; a `declared-schema-differences.json` entry for an intended schema difference. Each in a commit that says why. Loosening a comparison, skipping a fixture, or regenerating a fixture to make a test pass is never legitimate.

**When you change a test in this apparatus, prove it can still fail.** Break the code it guards, watch it go red, undo the break (by reverse patch, never by restoring a whole-file copy), and say so in the commit. That is how each row above was established.

### Adding a migration, step by step

1. `.venv/bin/python scripts/new-migration.py "what it does"`: a file with a random id, the head as its parent, and the obligations in its header.
2. Additive only (R3): a new table, or a column that is nullable or has a `server_default`. Guard every step, because it also runs after `create_all()` on a new study. Plain SQL and Alembic operations; never import `bristlenose` (R5).
3. Make the same change in `models.py`, with the same server default, so a new study and an upgraded one agree.
4. If an existing value changes meaning, add a `CONVERSIONS` entry with a verifier, and check every reader of the old meaning, the Mac's SQL readers included.
5. Run `tests/test_study_upgrade_corpus.py tests/test_study_upgrade_safety.py tests/test_schema_rules.py tests/test_curation_counts_kinds.py`, then the full suite.
6. Remember who can't open the result: every build up to 0.49.0 refuses any study your migration touched. Add migrations rarely, and batch them into one release.

### Adding or changing any other persisted data

1. **Does it need to persist?** If it can be computed from what's on disk for free, don't store it, or store it as a free-to-rebuild cache.
2. **Classify it** (R1): researcher work, free to rebuild, or paid to rebuild.
3. **Removing, renaming or changing meaning**: expand now, contract after the window, and raise the read floor with the contract (R3, R8). Check every reader, the Mac's SQL readers included.
4. **A new field in a JSON or YAML file**: add it, don't bump the version (R7). Bump only if an older reader would misread the file, and check the "shipped builds" column before you do.
5. **A new paid cache, or a change to what invalidates one**: confirm an upgraded study doesn't re-pay (R9, R11).

### Planned, not built

These rules have no test yet; a change in their area is reviewed against the rule by hand until one exists.

| Rule | The test it needs |
|---|---|
| R1 | a register classifying every table and persisted file; a structural test failing on anything unclassified |
| R7 | every persisted model round-trips an unknown field and declares a version |
| R8 | read and write floors in the database; synthetic future studies get a typed outcome |
| R9 | opening a study makes no LLM call (Signals rebuild on serve start is unmeasured); `run` checks the study before writing |
| R10 | a folder with signs of a past analysis and no database is refused, never given an empty one |
| R11 | an evicted (cloud placeholder) study; an upgraded study re-analyses with every paid cache a hit |
| Swift | `CurationCountsReader.swift` and the other SQL readers over the corpus; `projects.json` at past versions |

#### The plan, in order (11 Dec 2026)

Each step lands on `main` on its own, with its tests mutation-proven (break the fix, watch a test go red, restore by reverse patch) and the full suite green. The order is by what each protects: step 1 protects TestFlight testers today, steps 2 and 3 prevent a loss rather than explaining one. Revised the same day after two independent reviews of the plan (Fable, and Codex with a separate brief); their raw findings stay private, the verified ones are folded in below.

1. **Freeze before shipping (R14).** *Done 11 Dec 2026; see R14's Enforced by. Where it differs from the bullets below: the Xcode check sits in Copy Sidecar Resources (Ensure Sidecar Fresh exits early for Release); `release.yml` checks the built wheel and sdist, after the build, since they are what PyPI gets; `snap.yml` was added as a route; and **an upload whose database schema an archived study already has is recorded in that study's `uploads` list, not archived as a second, identical database.** A fixture holds only the database today, so a beta that changes only a file format gains nothing from a copy until fixtures carry files (step 4); archiving every upload separately waits for that. A build with no new migration needs no `--ref` to pass the gates. `--label` is written when an upload is first recorded and is not updated afterwards.*
   - **The register becomes append-only first.** Today `write_register` (`scripts/build-study-corpus.py`) rebuilds `released-migrations.json` from the tags on every run, before `--check` and with the newest tag's blob winning, so running the documented command after an edited migration reached a tag would bless the edit and R2's test would pass. Registration may add entries; it refuses to change an existing entry's blob; `--check` writes nothing; upload entries survive a refresh from tags.
   - **One published head.** A migration may be registered only if its parent is the newest registered migration. Two branches that each freeze a different migration after the same parent can never be reunited without breaking R2 (rewriting a frozen parent) or stranding one branch's testers, so the second branch rebases onto the first before it ships.
   - `scripts/build-study-corpus.py --ref <commit>` registers every migration at that commit (`first_released: "upload:<commit>"`; the version and build number are added after upload, since the build number is set by the bump) and archives a study made by that commit's own code. **Every uploaded build is archived**, not only one whose database head changed: a beta that changes only a file format (`sessions.json`, say) must still leave a fixture. Deduplicate later, by the whole format epoch, once the file register (step 4) can say what an epoch is.
   - A new stdlib checker, `scripts/check-migrations-frozen.py` (Python 3.9, so Xcode's `/usr/bin/python3` runs it): every migration file in the tree is registered with the same blob, none is modified or untracked; given an app or a wheel, it checks the migration files the artefact carries (`desktop/bristlenose-sidecar.spec` ships `bristlenose/server/alembic` as data) against the register.
   - **Callers: every route by which a build can leave.** `build-all.sh` preflight (beside the release-hold check), `build-dmg.sh` preflight (new: it calls no gate of this kind today), `check-pkg-shippable.sh` and `check-dmg-shippable.sh` on the artefact, the Release configuration's "Ensure Sidecar Fresh" build phase (so an archive made in Xcode's Organizer, which runs neither script, is covered too), and `release.yml` before the wheel and sdist are built. A refusal prints the one command that fixes it. A self-test drives every refusal red, like `scripts/test-check-release-holds.py`, and lists every caller, so a route added later without the gate fails it.
   - `tests/test_schema_rules.py`: upload origins are accepted; every registered upload has an archived study; the register never loses or changes an entry between commits. `scripts/README.md` and the release runbook gain the step: register, commit, build.
   - Done when: no supported route can ship a build carrying an unregistered or changed migration, and every shipped build's study is in the corpus.
2. **A running serve stops writing when another build upgrades its study** (Known edges). *Done 11 Dec 2026: `guard_commits` in `bristlenose/server/db.py`, attached by `get_engine`, refuses a commit once the study is at a revision this build doesn't ship (a newer build's; a newer build at the same head changed nothing this one can see); tests in `tests/test_serve_write_guard.py`, mutation-proven. The sweep found one file written before its commit, the rename's `metadata.json` (on purpose, `docs/design-project-name.md`); it checks first with `refuse_if_changed_elsewhere`. The researcher sees a 409 whose `detail` is `STUDY_CHANGED_ELSEWHERE`, plain English with no `reason` code, so nothing localises it until the owner approves the wording.*
   - **One engine-level `commit` listener**, registered beside the existing `connect` listener in `bristlenose/server/db.py`: before the commit, it reads `alembic_version` on the same connection and, if it isn't this build's head (a constant, from `known_revisions()`), rolls back and raises a typed error the API returns as one sentence. At commit time a connection that wrote anything holds SQLite's write lock, so the read is exact; a check earlier (a `before_flush` or `begin` hook) runs before the lock, because pysqlite opens no transaction until the first row change, and the other build's upgrade could land between the check and the write. The listener covers the ORM, bulk `query.delete()` (64 call sites), Core and raw SQL alike, including the pipeline's import, which runs on the serve's own session.
   - **No file write-through precedes its commit.** `_write_through_people_yaml` (`server/routes/data.py`) runs after `db.commit()`, so a refused commit stops it; a sweep of `bristlenose/server` checks every other writer of a study file keeps that order.
   - Tests: two engines on one study; the second upgrades **between the first's check and its first write**; the first's commit is refused and leaves no row. A delete-only request (no ORM object dirtied) is refused too. A data-only migration trips it. The Mac's Swift readers open the database read-only (`immutable=1`) and need no guard.
   - The sentence the researcher sees needs a mockup and owner approval before it ships (R114 UX gate); until then it lands behind the existing error path with a plain English line.
3. **Opening a study never deletes a session because a file is missing** (found by the Codex review; placed here by the owner, 11 Dec 2026, because it prevents a loss).
   *Done 11 Dec 2026, with the owner's choice of an explicit record in the database over inferring removal from the manifest (fragile: absence is not a state) or never deleting on open (a new task the researcher never signed up for). Migration 030 (`3ad923b8d287`) adds `sessions.removed_by_run_at`. Once a run's ingest has found its recordings, and before it prunes the files of the sessions it no longer has, `server/removed_sessions.record_this_runs_sessions` stamps every session in the study's database the run did not take in and clears the stamp on those it did (a recording put back). It reads the database read-only first and opens it only when there is a stamp to set or clear, so a run that removed nothing never upgrades a study. If the record cannot be written (the database locked past its timeout, damaged, or upgraded by a newer build mid-run) the files are not pruned either, the run says so on the terminal ("Couldn't record removed sessions: they stay until the next run"), and the import keeps the sessions. `_cleanup_stale_data` deletes only a stamped session whose files are gone; a session merely missing keeps every quote, hidden ones included, with a warning in the log. Tests: `tests/test_session_removal_needs_a_run.py`, including the real serve start (`create_app`) on a study's own database file, a study from before 030 left byte-identical by a run that removed nothing, and a pin that both places a run prunes (the full run and the transcription-only run) go through the record. Mutation-proven. Fable review the same day: 4 findings fixed.*
   *Before:* every serve start ran `import_project`, which took the set of sessions from the quote files and transcript headers on disk and removed every session in the database that wasn't in it, with its transcript, layout edits, speakers and pinned quotes. `_missing_output` stopped this only when the quote files or every transcript were gone; one session's missing transcript (a partial sync, a cloud placeholder, a folder copied mid-run, files from an older generation) passed, and the session went.
   *Edges, named:*
   - **(a)** A session that a run of an older build removed, and that no serve has imported since, has no stamp. It stays until this build's next run stamps it. Until then a withdrawn participant's session stays in the report.
   - **(b)** The authority is "this run's ingest did not find the recording". An input folder that is unmounted or half-synced *at run time* stamps its sessions, and the next import deletes their work. That is the consent path working as built, one step upstream of the import; whether a run that drops sessions holding researcher work should warn or ask first is open decision 7.
   - **(c)** A run that does remove a session upgrades a study from an older build, under R10 (copy first), so that build then refuses it. **Accepted by the owner, 11 Dec 2026**: this build and every later one read it with all its work.
   - **(d)** `transcribe` alone stamps and prunes, but the quote files still list the session, so it stays with its quotes until an analysis runs.
   - **(e)** A kept-but-missing session looks normal in the report; only the log says its files are missing (open decision 7).
   - **(f)** The corpus test still opens studies with `init_db` only; a mixed-generation folder through the real import waits for fixtures that carry files (step 4c).
   - Stage 2 of [`design-study-state-into-the-database.md`](design-study-state-into-the-database.md) retires the importer altogether; this step protects studies until then.
3a. **A missing recording never removes a session; removing one is the researcher's act** (owner, 11 Dec 2026). *The principle, in the owner's words: missing "isn't a catastrophic failure and it's possibly deliberate, possibly an accident and possibly reversible, so it's up to us to be conservative, self-healing and non-destructive".* A recording goes missing because a drive isn't plugged in, a folder moved, the researcher deleted their copy for disk space, or a retention policy says recordings go after a set time while the analysis may stay; only an explicit act means "remove this session". What an analysed session needs from its recording is playback, transcribing again, and screen images not yet cut; its transcript, quotes, stars, tags, edits, names, sections and themes stand without it. So:
   - **A run carries a session whose recording is missing, from its saved transcript**, so sections and themes keep its quotes (quote exclusivity: a kept quote in no section is a defect). Ingest finds such a session through the session registry (`session_registry.py`: its id, content fingerprint and last known place), not only from files on disk. A run never prunes such a session's files.
   - **Self-healing**: a recording that comes back, under any name or folder in the study, is matched by its content fingerprint (`utils/fingerprint.py`, 15 Oct 2026) and plays again. A file whose bytes differ (re-encoded, trimmed) is a different recording, by design; matching it by duration or transcript would be a guess, so a "Locate recording…" the researcher confirms is the later answer if one is needed.
   - **Non-destructive**: nothing taken from a recording (thumbnails, screen images) is deleted because the recording went; they go with the session when it is removed on purpose (owner, same day).
   - **Removing a session is explicit**: a Remove Session act (Mac and CLI) that deletes the session's transcripts, quotes, record and derived files at once. It is also the better consent-withdrawal path: today a withdrawn participant's words stay in the report until the next run. New UX: mockup first.
   - **Analyse keeps work; Re-analyse stays destructive** (owner, same day), and **never discards a transcript it cannot make again**: a session with no recording is analysed again from its saved transcript, and the confirmation says so (wording on the review list).
   - **The report, first version** (owner, same day): a timecode whose recording is not there is plain text, not a link, which is how a transcript-only session already draws (`QuoteCard.tsx`, the transcript page, the sessions table read `has_media`). Missing is quiet information, not a warning glyph on the row. Built as the first part of this step: the import sets `has_media` from whether the recording is there, not from the transcript naming one.
   - **Supersedes** step 3's run-side removal record as the trigger: the `removed_by_run_at` column stays and is written by the researcher's removal instead of being inferred by a run. Open decision 7's warnings for sessions a run removed (cases 1 and 2 of `docs/mockups/sessions-removed-or-missing-mac-row.html`) fall away once a run no longer removes them; case 3 becomes this quiet state.
   - **Retention, future scope**: Bristlenose keeps every session's extracted audio (`.bristlenose/temp/sN_extracted.wav`, a whole interview's voice) after the run; nothing deletes it (found in five trial studies, up to 168 MB). Deleting it after a successful run would honour a retention deletion and save disk; keeping it is the conservative choice if the recording is lost by accident. **Owner, same day: managing retention explicitly is future scope** (filed in the private backlog); the audio stays as it is until then.
4. **The persisted-file register (R1, R7), definitive and enforced** (owner, 11 Dec 2026: moved up from last, because everything after it depends on knowing what the files are). Built in three parts:
   - **4a. The register.** A quick sweep on 11 Dec 2026 found about 44 kinds of persisted file (about 33 in a study, about 11 per machine), about 6 of them versioned; the table under "What counts as persisted" has 14 rows and misses at least ten. One data file both Python and Swift read (the repo's contract-in-data pattern). Each entry: where it lives (study or machine) and its path pattern; who writes and who reads it (Python, Swift, the report); its kind (researcher work, identity, free to rebuild, paid to rebuild); its version field and current version, and what an older build does on meeting a newer one; the release that introduced it. Two tests hold it: (a) run the smoke pipeline and the serve in a scratch folder and fail on any file they create that the register doesn't name, backed by a static sweep of file-name literals in `bristlenose/` and `desktop/`, and on the Swift side a test that lists Application Support and the UserDefaults keys after a scripted launch. **Its limit, stated:** it sees what those runs write, not files written only by paid LLM stages, failure paths or Re-analyse, which the register lists by review. (b) Each versioned entry's version equals the code's constant, so a bump is a register edit.
   - **4b. Admission over every versioned file.** Before anything is written, the database and every versioned file the register lists are probed, and the study is opened or refused (R9). Today `refuse_a_newer_study` probes only the database and its set-aside copy, and `study.json` at an unknown schema reads as absent, so an older build can mint a new study id.
   - **4c. Fixtures per file kind.** For each researcher-work or identity file (`sessions.json` versions 1 to 3, `study.json`, `people.yaml`), call each release's own writer function directly, as `build_schema` already does for `init_db`, at the tags where that writer changed. A whole archived folder is not buildable: it would need 125 old releases to run a pipeline, with transcription and paid model calls, on old dependencies. The corpus test then proves every reader reads every released version of its file.
   - **No eager rewrite of files on open: readers accept every released version, forever** (owner, 11 Dec 2026). The owner first asked for one routine that would upgrade every file when a study opens (admission, database, each file, then a format record). Both reviews found its file-rewriting step could leave a study half-upgraded: a conversion that fails every time, after the database has committed and an earlier file has been replaced, has no copy to go back to. Making it safe would take a copy of every file, every rewrite prepared before the database commits and swapped in after it, a journal so a crash either finishes or restores the whole set, and readers kept out until it completes. Instead, each reader accepts every released version of its file and writes the current version only when it next saves, as `sessions.json` already does, proven by 4c. No file is rewritten just because a study opened, so there is nothing to half-do. What remains of the routine is admission (4b), which answers "can this build read every part of this study?" before anything is written, and the database upgrade (R10), the one place where a rewrite is unavoidable and SQLite's transaction makes it all-or-nothing.
   - `people.yaml` is machine-owned (owner, 11 Dec 2026), so reading or rewriting it need not preserve hand edits, comments or layout. It is researcher work only because it carries name edits into re-runs; once the pipeline reads names from the database instead, it becomes an output.
   - Done when: a new persisted file cannot land without an entry (within 4a's stated limit), and each researcher-work or identity file has a fixture from every release that changed its writer.
5. **Copy records and retention** (R10, retention).
   - `install_copy`, not `make_copy`, writes `pre-upgrade-from-<revision>.json` (maker's version and build, the date): `make_copy` writes a per-process `.partial` that may be discarded and remade, and only `install_copy` gives the final name. The record is written first and the copy renamed after it, so a copy never exists without its record.
   - After a successful open, delete each copy whose maker's version is lower than this build's and whose record is more than 90 days old. Never in a build that refused the study; never a copy without a record (copies made before this step stay); a clock set back deletes nothing early. This runs as the last thing an open does, in the same place as admission, so one place decides what an open does.
   - A deliberate removal through Bristlenose deletes every copy and its record (owner, 11 Dec 2026): first list the actions that remove researcher or participant data, then wire each one; a test per action.
   - Tests: the decision table (version lower/equal/higher × age under/over 90 days × record missing/damaged); a refusing build leaves every copy; an orphan record or an orphan copy is handled by a stated rule (an orphan copy is kept; an orphan record is deleted). The restore recipe in R6 is updated.
6. **The last-writer record and the three refusals** (R8, open decisions 4 and 6). The database records which build last upgraded it, so a refusal can say "a development build", "Bristlenose 0.51" or "the 0.51 beta" instead of "a newer Bristlenose". Where it lives is settled first, because step 4's admission and step 5's records overlap with it: `PRAGMA user_version` and `application_id` are header fields, not migrations, so builds up to 0.49.0 don't refuse a study for them, and they commit atomically inside R10's transaction; only a new table (`study_format`) would make every older build refuse. Then a mockup of the three messages for owner approval. A refusal can only be this specific from the first release that carries the record; older builds keep their one English line.
7. **The rest, deferred by name** so none is forgotten: R7 unknown fields and unparseable known fields (including `projects.json`); the Swift readers over the corpus; R6's unreleased head migrating a copy (a development build opening a trial study, which step 1 doesn't cover: it gates shipping); R9's no model call on open and `run` checking before it writes; R10's folder with an analysis but no database refused; R3's test that a drop raises the read floor; R11's evicted study.

## Known edges

Found and weighed, not fixed, each for a stated reason. Revisit when the reason changes.

- **Migration 004 can strand a renamed heading.** If, before 004, one cluster was named "Checkout" and another literally "Cluster 7", and both headings were renamed, 004's slug rename skips the first edit (its target key is taken) and the edit stays in `heading_edits` under a key nothing reads. Nothing is deleted, so a later repair migration could re-map it. 004 is released and frozen (R2), and refusing the upgrade would be worse than a heading showing its generated name. The corpus can't see it: its heading keys are synthetic. (Codex review, 11 Dec 2026; not reproduced on real data.)
- **`run --clean` counts no names typed before 0.33.** Before `name_confirmed` (012), a name the researcher typed and one the pipeline found are indistinguishable, and since N130 (12 Nov 2026) only confirmed names count, so a study whose only curation is typed speaker names counts zero and `--clean` does not ask. Arranged Screens boards (`screen_arrangements`) and quote breaks (`quote_breaks`) are not counted at all. The owner ruled this a very rare edge and accepted it as it is (11 Dec 2026): no change to which kinds count. Revisit only if a researcher reports losing work to `--clean`.
- **The Mac's SQL readers** read only the current schema (see "What counts as persisted").
- **The run log** (`.bristlenose/bristlenose.log`) is written before any check, by every command.
- **An older build's serve still running on the study.** Nothing stops a newer build upgrading a study while an older build's serve has it open. Since 11 Dec 2026 (plan step 2) a build that carries `db.guard_commits` refuses every commit once the study's `alembic_version` is a revision it doesn't ship, and rolls the write back, so it no longer writes into a newer schema; builds up to 0.49.0 don't carry it and still can, which is what R8's write floor is for. (`PRAGMA schema_version` is the wrong key: a data-only migration doesn't move it, and `VACUUM` does.) The likeliest way to hit this edge is a `.dmg` build or the Homebrew CLI's serve open beside the store app; a TestFlight build replaces the store app, so those two are never both installed.
- **A beta that expires while the researcher is offline.** TestFlight replaces the store app, so a tester whose TestFlight build expires (90 days after upload) may have no working Bristlenose until they are online again. A `.dmg` build stops 30 days after it was built and sends the researcher to the App Store (`AlphaBuild.swift`). The app can't fix either from inside.
- **Restoring a pre-upgrade copy forks the study.** Once a researcher restores the copy to go back to an older build, the beta's version and the restored one each gather different work, and nothing merges them. A restore (a documented manual recovery, R6) keeps the upgraded version under its own name, never deletes it, and says the study now exists twice.
- **Every sandboxed build shares one identity** (`app.bristlenose`; TestFlight, App Store and `.dmg` alike), so they share preferences, the Mac project list and the run queue. A beta that bumps the project list's version makes today's builds set the whole list aside as damaged. R7 (add fields, don't bump versions) covers it; its test is planned.
- **A sync client's conflict copy** (`bristlenose 2.db`) is never opened as the study; nothing tells the researcher it exists.

**The release hold.** `study-upgrade-compat` in `docs/testing/release-holds.json` blocked every App Store and TestFlight build from 8 Dec 2026 until the upgrade tests existed. The owner closed it on 11 Dec 2026, naming `d0dfc27c6` and the two test files that pin the fix (`tests/test_study_upgrade_corpus.py`, `tests/test_study_upgrade_safety.py`). The entry stays in the register as the record of why the channel was stopped; a future format defect of the same kind opens a new hold rather than reopening this one.

## Changing this rulebook

A rule changes only by owner decision, recorded here with a date. A rule may be relaxed for one migration only if that migration's file says which rule, why, and what test covers the gap.

## Open decisions

Recommended answers are in the research report's "Owner decisions"; the ones that bound this rulebook:

1. **Support floor (R13):** how far back "every previous version" reaches. Built to the widest answer: every release from 0.9.4, the first that wrote a database (22 formats and 54 chained states on 11 Dec 2026). Narrowing it is the decision; nothing needs it yet.
2. **Pinning old releases' dependencies when building the archive:** not needed so far. Every tag's own code built its study against today's environment. Revisit if a future tag fails to.
3. **How long pre-upgrade copies are kept (R10):** ruled by the owner on 11 Dec 2026: on a cutover (a higher version has opened the study) and after 90 days, the TestFlight limit (R10, retention). **No long backstop** (owner, 11 Dec 2026): a copy with no cutover is kept. Nothing changes for the researcher between day 179 and day 181 of a copy's life, so any backstop length would be arbitrary, and disk is not the issue (2 to 5 MB a copy). **Deleting data through Bristlenose also deletes the copies** (owner, 11 Dec 2026): the copies hold what the researcher removed (`docs/methodology/consent-gradient.md`), and consent is an event, not an age. Which actions count (a session deleted, `run --clean`, others) is listed when step 5 of the plan is built. Today, until it is built: every copy is kept, one per revision upgraded from, beside the database, never exported.
4. **Older build meets newer study (R8):** refuse calmly now; open read-only once floors exist and a mockup is approved.
5. **The contract window (R3):** recommended no sooner than three releases and six months after the expand step, since nothing reports which builds are still in use.
6. **A build whose newest migration is unreleased (R6):** the owner ruled on 11 Dec 2026 that this is the maintainer's problem, not a researcher's, but that the refusal should say a development build upgraded the study (it needs R8's record of the last writer), so the maintainer recognises the case at once. Wording to be mocked up and approved. A build knows it is one when its head isn't in the shipped register (R6); on the Mac, Debug and `GeneratedBuildInfo`'s `-dirty` say so too. Background: a `main` or branch build carrying a migration no release has shipped upgrades whatever trial study it opens, and every released build then refuses that study (the 8 Dec 2026 incident). Options: refuse to migrate in place unless an environment variable says so; migrate a copy; or rely on the pre-upgrade copy as today. A choice about the maintainer's own daily workflow.
7. **What a run and the report say about a session's removal (plan step 3):** today a run that leaves out a session holding researcher work (stars, edits, tags) stamps it without a word, and a session kept because its files went missing looks normal in the report, with only a log line. A run warns only when it cannot write the record. Open: should a run that drops sessions holding work say so, or ask, and should the report mark a kept-but-missing session? Either is new UX copy, so a mockup and the owner's approval first (R114 gate). **Owner, 11 Dec 2026: it is a researcher's issue, not a log line: it appears in the run's popover and on the project's status line.** The existing channel is `RunWarning` (`bristlenose/events.py`), which already makes the row say "Done with warnings" and the diagnostic popover name the cause (`docs/mockups/done-with-warnings-mac-row.html`); this would be a new kind of it. **A session kept because its files went missing is a warning too** (owner, same day), on the same surfaces. Only the serve's import learns that (the run never sees it), so it needs a path from the import to the popover and status line; the run's `PipelineSummary` can't carry it. **Timing (owner, same day): report after the run.** The warning arrives once the run has removed the sessions, so it reports a loss rather than preventing one (an interview drive not plugged in at run time); holding sessions with work on them was offered and declined, since withdrawing consent would then need an in-app removal. The warning says how many of the removed sessions held the researcher's work. Wording and the import-to-popover path await the mockup. **Superseded in part by plan step 3a (owner, same day):** a run no longer removes a session whose recording is missing, so the removal warnings fall away; a missing recording is quiet information.

## New UX from this work, for the owner's review

Kept by the owner's request (11 Dec 2026): every piece of wording or interface this work adds, with its state, so none ships unreviewed. Updated as each step lands. "Built" means in the code now, without approval; "proposed" means a mockup or design only.

| # | Where the researcher meets it | What it says or does | State |
|---|---|---|---|
| 1 | The report, when a save is refused because a newer Bristlenose upgraded the study while it was open (plan step 2) | The API answers 409 with "Another copy of Bristlenose updated this study while it was open here, so this change was not saved. Close the study and open it again to carry on." (`db.STUDY_CHANGED_ELSEWHERE`). **The report never shows that sentence**: the 409 carries no `reason`, so the SPA falls through to its generic toast, "Couldn’t save your change." (`sync.saveRefused`, `frontend/src/utils/api.ts`). To say why, the refusal needs a reason code. **Where it then shows** (owner asked, 11 Dec: "we don't do toast in the Mac app"; checked against `docs/design-notification-surfaces.md`): this is a lasting state, not a one-off failed save (every later save fails until the study is reopened), so §3b rule 1 puts it on the thing, not in a toast. In the Mac app: the project's row and detail pane, sharing the "opened by a newer Bristlenose" presentation that R8 and open decision 4 need anyway (today the Mac shows that refusal as the CLI's English line under "Failed to start"). In a browser (`bristlenose serve`, no native host) the report's toast is the floor (§3a): held, with the `error` kind, saying why. | Built (generic toast); both presentations need a mockup |
| 2 | The terminal, when a run can’t record which sessions it removed (plan step 3) | "Couldn’t record removed sessions: they stay until the next run" (`pipeline._record_and_prune`). English by design (CLI chrome). Item 3 case 2 proposes rewording it to match the Mac. | Built |
| 3 | **Largely superseded by plan step 3a.** The Mac sidebar row and diagnostic popover: sessions a run removed (1a, 1b), a removal the run couldn’t record (2), a session kept because its files went missing (3) | One more warning row named "Sessions" in the shipped "Done with warnings" popover; four new sentences; no buttons. [`docs/mockups/sessions-removed-or-missing-mac-row.html`](mockups/sessions-removed-or-missing-mac-row.html). Case 3 names every missing file under the session's recording (owner, 11 Dec: "so the user has a chance to find them"); the recording's path is already in `source_files.path`. Names go only from the serve to the app on this machine, behind the bearer token, never into `pipeline-events.jsonl`. Cases 1a/1b list each removed recording with the folder it was in, marking those that held the researcher's work (owner, same day); the serve reads the paths from the database before the import deletes the sessions. Case 3 changes the row line (owner, same day) and, on checking, belongs to the shipped Missing files popover (`ProjectFilesPopover`) and its row line "N files missing", with one new footer sentence; its rows show each missing file's path from the study folder. Open: the wording of the new sentences. | Proposed, awaiting approval |
| 4 | The refusal a development build’s upgrade causes (open decision 6) | Should say that a development build upgraded the study. Not drafted. | Ruled, no mockup yet |
| 5 | The terminal: `bristlenose export` (`docs/design-cli-export.md`) | One command for the app’s exports plus JSON, JSONL and Markdown. | Proposed, five open decisions |
| 7 | The report, when a session's recording is missing (plan step 3a) | Timecodes draw as plain text, as for a transcript-only session; no warning glyph. No new strings. | Built in step 3a |
| 8 | Remove Session (Mac and CLI), and the Re-analyse confirmation saying sessions without a recording are analysed again from their saved transcript (plan step 3a) | Not drafted. | Ruled, needs a mockup |
| 6 | Maintainer only, not researchers: the build gates (plan step 1) | `check-migrations-frozen.py`’s refusal ("migrations frozen: REFUSED" and the fix to run), and step 2b of `docs/release.md`. | Built |

## Relation to other documents

- [`design-study-state-into-the-database.md`](design-study-state-into-the-database.md) (proposal, 11 Dec 2026) plans moving a study's researcher work and state out of files into the database, as R15 requires of new ones.
- [`design-upgrades-and-compatibility.md`](design-upgrades-and-compatibility.md) (proposal, 1 Nov 2026) asked whether to adopt these promises at v1. The owner ruled on 8 Dec 2026 to adopt them now. That document's decisions 1 to 5 are answered here and in the report; decision 6 (deprecation windows) is R13 and decision 5 above.
- [`design-versioned-study-state.md`](design-versioned-study-state.md) needs R1's register for its "no drift" test.
- [`design-channel-version-lag.md`](design-channel-version-lag.md) explains why several builds read one study at once.
