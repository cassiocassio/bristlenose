# Branch studies: a branch can change the schema without breaking anyone's studies

_18 Dec 2026. Built on `main`; nothing pushed._

## What went wrong

Between 3 and 8 Dec 2026, Debug builds of the `notebook-lens` branch opened four studies and upgraded them with the branch's migrations, plain-numbered `030` and `031`. Main's own `030` and `031` are different migrations with random ids, so main and every release refused the four studies for good. One was Opholdsstue, the study the App Store screenshots are made from. It wasn't in the trial-runs folder: the branch's app reached it through the sidebar, which every build shared.

Two paths led a branch's code to real studies:

1. **Trial-runs links.** `/new-branch` linked each entry of a worktree's trial-runs folder to main's, so one database served every worktree.
2. **The sidebar.** Every build of the app has the same bundle id, so it has the same container, the same `projects.json` and the same studies.

Random migration ids (since 10 Dec) stop a collision passing as "at head", but they don't stop the lock-out: a study stamped with a revision main doesn't know is still refused.

## How it works now

| Layer | What it does | Where |
|---|---|---|
| Branch studies | A worktree's trial-runs entries link to the branch's own APFS clones in `~/bn-branch-studies/<branch>-<hash>/`, not to main's studies. An entry that is itself a link, holds an open database or links to a folder outside itself is skipped and named, because a clone keeps links as links. A clone shares blocks with main's study, so it costs only what the branch writes. | `scripts/branch-studies.sh`, `/new-branch` Step 9 |
| Branch sidebar | A Debug build from any branch but `main` (a detached HEAD, a build that doesn't know its branch) keeps its own sidebar, empty at first launch, with its own Work on a Copy journal, run queue and lock, and selected project, in `…/Application Support/Bristlenose/branches/<slug>/`. Release builds always share. | `SidebarScope.swift` |
| Draft migrations | `scripts/new-migration.py` marks a migration made off `main` `PROVISIONAL = True`. A Debug or `.dmg` build asks (Work on a Copy) before applying a draft, even to a study a development build wrote last, unless the study is already at a draft or is a branch's clone. Main refuses to carry a draft. | `db.upgrade_needs_consent`, `tests/test_no_provisional_migrations.py` |
| The scan | Lists every study main can't open, in main's trial-runs folder and in both sidebar files, read-only. Refuses to run off `main`, whose code would vouch for a branch's own migrations. | `scripts/check-study-stamps.py`, `/close-branch` Step 6.5 |

The clones live outside `~/Code` because the code backup copies `~/Code` file by file, which would store every clone in full (about 43 GB a branch). Each clone carries an empty `.bristlenose-branch-copy` in its study folder, so the upgrade check doesn't offer to copy what is already a copy. It sits beside `bristlenose-output`, not in it, so deleting the output folder to analyse from scratch keeps it. The script refuses a study on another drive (a clone works only within one volume), a study whose database is open, and a study holding a link that leads back into main's studies.

**Debug seed:** `BRISTLENOSE_DEBUG_SIDEBAR=<name>` makes a Debug build use the sidebar of a branch named `<name>`; `main` or `shared` means the shared one. It is read only in Debug, so the name is absent from a Release binary.

### Working in a branch

1. `/new-branch` makes the clones and links them. For a worktree made before 18 Dec 2026, which still links to main's studies, run `scripts/branch-studies.sh convert <branch> <worktree>`.
2. Build and run the branch's Debug app. The sidebar starts empty: drag studies in from the folder `scripts/branch-studies.sh where <branch>` prints. To analyse a study from scratch, delete its `bristlenose-output` folder in the clone.
3. `serve` and `run` from the worktree's trial-runs folder reach the clones.
4. `/close-branch` shows what's in the clones, asks, moves them to the Trash, and runs the scan.

### Landing a branch's migration

Before a branch with drafts merges, merge main into it and, for each draft:

1. Give it a new random id (`python3 -c "import secrets; print(secrets.token_hex(6))"`), set `down_revision` to main's head (or the draft before it), and delete the `PROVISIONAL = True` line.
2. Run `tests/test_schema_rules.py`, `tests/test_no_provisional_migrations.py` and the corpus tests.

The branch's clones are then at revisions nothing knows. They are clones: delete them and run `branch-studies.sh make` again. **Never renumber a migration that reached anyone else's machine** (R2), and never keep a draft's id while moving its parent: a study at that id would look up to date while missing main's migrations.

## Repair

For a study already stamped with a revision main doesn't know (the scan's "unknown to main"), with the owner's yes for each study:

1. Quit every Bristlenose and stop every serve. `lsof` the database: nothing may hold it.
2. Copy the whole `bristlenose-output` folder aside.
3. If `.bristlenose/pre-upgrade-from-<main's revision>.sqlite` exists, restore it as R6 says (`docs/design-schema-evolution.md`). That loses what the branch build changed since.
4. Otherwise undo the branch's migrations by hand, in one transaction: drop exactly what they added, and set `alembic_version` to the revision they started from. Check first that nothing else in `sqlite_master` refers to what you drop. Then run `PRAGMA integrity_check` and `foreign_key_check`, compare the schema with a release's study at that revision (`tests/fixtures/study-corpus/`), and open the study with main's serve to check its quotes and edits.

Never just reset `alembic_version` and leave the branch's tables: that lies about the schema, and the next upgrade may fail or skip a step. It was the recovery `/new-branch` recommended until 18 Dec 2026.

The 18 Dec repair used step 4 on five studies: four found first, and a fifth nested one (`quote-timecode-clicks/projects/project-ikea`) that the widened scan found later the same day. `notebook-lens` had added `projects.analysis_gen`, `notebooks` and `notebook_blocks`, and the notebooks held only test typing. Each study's backup is a `…-backup-20261218-before-notebook-unstamp` folder beside it; where the backup holds a whole output folder, its `.bristlenose` is renamed `.bristlenose-before-unstamp` so no scan or build takes the backup for a study, and a `RESTORE.txt` says how to put it back.

## Not covered

- **A branch's existing migrations.** `new-migration.py` marks only migrations it makes. A migration a branch already has (`notebook-lens`, `route-c-phase1`) carries no `PROVISIONAL = True` until someone adds the line by hand, and until then a real study a main Debug build last wrote upgrades without asking. Add the line to every unmerged branch migration when main is merged in.
- **Old branch binaries.** A Debug app or sidecar built before this change shares the sidebar and migrates in place. Merge main into a branch and rebuild before opening a study with it.
- **A path you pass by hand.** `bristlenose serve ~/Documents/…` from a worktree reaches whatever it is given, and a source build doesn't ask. The draft mark makes the Mac ask; the CLI trusts its operator.
- **The MCP handshake** is still one file per container, so the last build to front a serve is what agents reach, a branch build included.
- **Window restoration** is macOS's, kept per bundle id, so a branch build reopens as many windows as the last copy of the app to quit had, and the next `main` launch gets the branch's count. The windows come up empty, because each names a study only the other sidebar holds (checked 18 Dec 2026).
- **A branch folder that can't be made** (a file in its place, a full disk) leaves that build with an empty sidebar that logs `Failed to save projects.json` on each change and never falls back to the shared one (checked 18 Dec 2026).
- **Two copies of one branch's app** share that branch's sidebar file, as two copies of main always have.
- **`route-c-phase1`** carries a plain-numbered `013`, colliding with main's released `013`. It must be renumbered before it lands; any study it upgraded looks normal and silently skipped a change.

## Owner decisions

- **A draft keeps both answers** (owner, 18 Dec 2026). When a branch build would apply a draft migration to a real study, it offers Work on a Copy and updating the project. The rule is never without asking, and a deliberate experiment on a scratch study stays possible.
- **Debug `main` keeps the shared sidebar** (owner, 18 Dec 2026). A `main` Debug build sees the real studies, and with an unreleased migration it offers Work on a Copy before upgrading one. Only other branches get a sidebar of their own.
