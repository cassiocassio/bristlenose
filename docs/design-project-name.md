# One project name

_Plan, 2 Dec 2026. Status: **implemented 4 Dec 2026**; the [implementation record](#implementation-record) at the end says where the code departs from the plan. Reviewed for
correctness against the code, for proportion, and for test placement; the
[review record](#review-record) says what each review changed. Every "today"
below was read from the code on 2 Dec 2026; once anything is built, the code
is the authority._

## The defect

Rename a project in the Mac sidebar and the report keeps the old name. The Tag
sidebar heading ("Project ‘Opholdsstue’ tags"), the Codebooks left nav, the
header, the browser tab and window subtitle, the chat lens, the agent's
project overview and the export filenames all still say what the folder was
called when the study was first analysed.

A project has one name in the researcher's head and four copies on disk. Only
the sidebar's can be edited, and nothing carries the edit to the others.

| Copy | Where | Written by | Changes when |
|---|---|---|---|
| Sidebar name | `projects.json` (Mac only) | `ProjectIndex.addProject` / `renameProject` | The researcher renames the row |
| `metadata.json` `project_name` | `<output>/.bristlenose/intermediate/` | `write_pipeline_metadata`, at the start of every `run` and `analyze` (`pipeline.py:2350`, `:4737`) | Every `run`: `-p` if given, else the input folder's name (`cli.py:1700`). The Mac never passes `-p` (`PipelineRunner.swift:2791`) |
| `pipeline-manifest.json` `project_name` | `<output>/.bristlenose/` | `create_manifest`, every run (`pipeline.py:2371`) | Every run, same value |
| DB `projects.name` | `bristlenose.db` | The importer, from `metadata.json` (`importer.py:486`) | Only while it still reads `"Untitled"` (`importer.py:504`) |

Who reads which:

- **Sidebar name:** window title, sidebar, native sheets (Miro, FigJam, Run
  banner, Re-analyse), and the MCP handshake `name` an agent sees in its
  chooser (`BristlenoseApp.swift:315`).
- **DB name:** everything in the report, through
  `GET /api/projects/{id}/info`. Seven components fetch `/info` on their own
  for it: `Header.tsx:46`, `TagSidebar.tsx:363`, `CodebookV2Sidebar.tsx:297`,
  `CodebookV2Tab.tsx:50`, `LensSubtitleSync.tsx:81` (`document.title` and the
  window subtitle), `MiroExportPanel.tsx:350`, `FigJamExportPanel.tsx:64`.
  Server side: the export HTML filename (`routes/export.py:795`), the CSV and
  XLSX filenames (`routes/quotes_export.py:157`, `:247`), board titles
  (`export_core.py:77`), the chat lens (`grounding.py:254`) and MCP
  `get_project_overview` (`mcp_server.py:207`).
- **The run's `settings.project_name`:** the report filename on disk
  (`OutputPaths` via `project_slug`) and which old report files are removed.
- **The manifest:** `bristlenose status` (`status.py:242`).

On day one all four hold the folder name. The first sidebar rename splits the
sidebar from the rest: the screenshot. Renaming the folder in Finder and
re-analysing splits `metadata.json` and the manifest (new folder name) from
the DB (first folder name), so the report file on disk and the report inside
it disagree as well.

## What is already decided

- **The name is Bristlenose's own, never the folder's** (ruling 10, 31 Oct
  2026). A typed name never follows a Finder rename; only a row still called
  by its placeholder takes a folder's name (`ContentView.swift:3026`,
  `a62236797`). This plan does not touch the folder.
- **A study is what its folder carries**, not where it sits, so its name
  should travel with it: a study cloned to another Mac or re-added after
  removal should arrive with its name.
- **A copy is a new study named after its folder** ("Talismanic copy",
  `docs/design-project-identity.md` §9). This plan keeps that.
- **The importer heals `projects.name` only from `"Untitled"`, and must not
  become an unconditional refresh** (`bristlenose/server/gotchas.md`,
  `a2a1705ae`), because that would "silently clobber any future SPA-side
  rename". The endpoint in §2 is that rename. The guard stays exactly as it
  is, and `test_reimport_does_not_clobber_an_intentional_name` stays green.
- **No new UX** without a mockup and owner approval (R114 UX gate). This plan
  adds no control, no sheet and no string. Rename stays in the sidebar.

Rejected: two deliberate names, a sidebar label and a separate report title
with its own rename control. Researchers would not know there were two, and
the screenshot is what that looks like.

## The model

- **The sidebar is where a Mac researcher names a project, and on the Mac it
  wins.**
- **The DB name is the report's name.** After a row is created, one thing
  writes it: the rename endpoint. The importer never overwrites a real name.
- **`metadata.json` carries the name with the folder**, so a study entering a
  sidebar (§4) and a later CLI `analyze` find it. The endpoint and every Mac
  run keep it equal to the DB name.
- **The manifest's copy follows the run**, which now carries the sidebar name.
- **The Mac pushes; it never writes study files.** One writer, in one
  language, behind the serve's bearer token.
- **The Mac keeps pushing until it holds.** The push rides the fleet's
  existing self-healing sync, as the agent-scope PUT does
  (`ServeManager.swift:317-341`: "every sync re-pushes to every manager, and
  the 20s poll drives a sync"). That is what makes every window where the two
  could part close by itself: a rename while the serve was down, a failed
  push, a failed `--clean` re-analyse that restores the old output
  (`cli.py:1931`), and a first import racing a rename.

| How the names came to differ | Winner | What closes it |
|---|---|---|
| Renamed in the sidebar, report open | Sidebar | The sync the rename triggers (§3) |
| Renamed while that project's serve was down | Sidebar | The first sync after its serve starts (§3) |
| A failed `--clean` re-analyse restored the old output | Sidebar | The next sync (§3) |
| An analysed study added to the sidebar, not a copy | Study | The new row takes the study's name (§4) |
| A copy added to the sidebar | Folder | Unchanged: identity §9 |
| `bristlenose run -p` from the CLI on a study a Mac also lists | Sidebar, at that Mac's next sync | Accepted: rare, and the CLI user is working under the Mac |
| Two Macs rename one shared study | The last to sync | Accepted |

Two alternatives the reviews raised, and why not:

- **Read the name from `metadata.json` on every request**, with no DB copy.
  That removes a copy but changes every server reader and adds a file read
  per request; with one writer and a sync that re-pushes, the DB copy can no
  longer drift for long.
- **A three-way merge** keeping, per row, the name last agreed with the study,
  to settle the two accepted rows properly. Not worth it until somebody hits
  them.

## The change

Five commits, each green on its own, in this order: §2, §5, §1, §3, §4. The
endpoint and the report's listener land before anything on the Mac calls
them.

### 1. The Mac names every run

`PipelineRunner` passes `-p <sidebar name>` on every `run`
(`PipelineRunner.swift:2791`), and on `analyze` if it uses that verb. From the
next run, `metadata.json`, the manifest (so `bristlenose status`) and the
report filename on disk all carry the sidebar name. A study analysed for the
first time gets the sidebar name at creation, because the importer creates
the row from `metadata.json`.

Nothing changes for CLI users.

### 2. A rename endpoint

`PATCH /api/projects/{project_id}` with `{"name": "…"}`, in
`routes/dashboard.py` beside `GET /info`, following `bristlenose/server/CLAUDE.md`
§ "Adding a new data endpoint" (`_get_db`, `_check_project`, `db.close()` in
`finally`). Behind the bearer token; the auth middleware already treats PATCH
as an unsafe method.

- **Normalises, barely:** strips surrounding whitespace; rejects an empty
  result with 422 and changes nothing. No length cap and no character rule:
  the sidebar has neither, folder-derived names are never trimmed, and a rule
  stricter than the sidebar's would refuse a name on every sync, for ever.
  `project_slug` and `safe_filename` already bound what reaches a filename.
- **Does nothing when the name is unchanged** and says so
  (`{"name": …, "changed": false}`), so a sync can push every time.
- **Writes `metadata.json` first, then `projects.name`**, so a crash between
  the two leaves the travelling copy right and the next sync heals the DB.
  `metadata.json` is found under the serve's own folder,
  `project_output_dir(<the serve's project_dir>)`, never `Project.output_dir`
  (a stored path is a hint, not an identity). The write is atomic: a temp file
  in the same directory and a rename. `write_pipeline_metadata`
  (`s12_render_output.py:302`, a plain `write_text` today) switches to the
  same helper, since two writers now share the file.
- **Allowed during a run.** The run wrote `metadata.json` at its start, so
  nothing overwrites the rename; the manifest and the report file catch up on
  the next run.
- **Returns the stored name.** The Mac adopts it (§3), so if the server
  trimmed a name, the sidebar shows what was stored and the two stop
  differing.

Docs in the same commit: the route in `bristlenose/server/CLAUDE.md`, and the
gotcha in `bristlenose/server/gotchas.md` updated to say the SPA-side rename
it anticipated now exists, writes through this endpoint, and is why the
guard stays.

### 3. The Mac pushes, on the sync it already runs

- `ProjectIndex.renameProject` posts `.bristlenoseProjectRenamed`. The store
  knows nothing about serves; the fleet observes the notification and runs its
  sync.
- On every fleet sync (`ServeFleet.syncHandshake`, which a manager already
  drives the moment it reaches `.running`, cold start or warm re-point,
  `ServeManager.swift:1752`, and on every 20 s health poll, `:1491`; checked
  2 Dec 2026), each running manager
  sends the PATCH with its project's sidebar name, beside the agent-scope PUT.
  The Swift calls already address `/api/projects/1` (`ServeManager.swift:1612`);
  this one does too.
- On a 2xx with `changed: true`: the manager adopts the returned name into the
  sidebar if it differs, and calls `window.__bristlenose.projectRenamed(name)`
  in every web view showing that project. Not on a failure: the next sync
  retries, and a failure is logged at error with the status, never silently,
  as the agent-scope push does.
- The same notification rewrites the MCP handshake (`syncHandshake` already
  reads the sidebar name), so an agent's chooser shows the new name.

### 4. An analysed study entering the sidebar keeps its name

The single-folder drop (`ContentView.swift:2555`,
`createProjectFromURLs`, which its own comment says covers "clone across
machines, prior CLI run, removed-then-re-dropped") and the relocate path
(`:3029`) name the row from the folder. When the folder holds an analysed
study that is **not a copy**, the row takes `metadata.json`'s name instead.
A copy (`StudyMarker.copiedFrom`, re-minted) keeps its folder's name, as
identity §9 says. A folder with no stored name takes the folder's name, as
today. Ruling 10's rule is unchanged: a name the researcher typed is never
replaced.

One helper reads the stored name and decides, called from both sites. The
Mac reads `metadata.json`; it never writes it (§2 is the only writer).

`ContentView.swift:2679` and `:2686` are left alone: that is the save-panel
flow, which makes a new folder and copies loose files into it, so it is never
an analysed study.

**Locate.** `LocateFlow.findUniqueMatch` asks Spotlight for a folder whose
name equals the row's name (`LocateFlow.swift:136`, `:230`), as a fallback
after the study-id search. §4 makes the row name differ from the folder name
more often, so the fallback also tries the basename of the row's last-seen
path.

Docs in the same commit: `docs/design-project-identity.md` line 471 says the
report title "already come[s] from the row's name", which was not true until
this plan; reword it.

### 5. The report hears it

- **One store.** A module-level `projectName` store with a `useProjectName()`
  hook (`useSyncExternalStore`, as `frontend/CLAUDE.md` prescribes) loads
  `/info` once. Unlike `startTagOverview` it also runs in an export, where it
  reads the embedded `/info` like everything else.
- **One event.** `frontend/src/shims/bridge.ts` gains
  `projectRenamed(name)` on `window.__bristlenose`, which sets the store's
  name directly; no refetch. This is the real Mac-to-report channel
  (`menuAction` is its model, called through `callAsyncJavaScript`).
- **Five readers move to the hook:** `Header` (keeps its own `/info` fetch for
  its other fields), `TagSidebar`, `CodebookV2Sidebar`, `CodebookV2Tab`,
  `LensSubtitleSync`.
- **The Miro and FigJam panels stay as they are.** They fetch `/info` each
  time they open and guard a name the researcher has typed, so they are
  already right, and a live name would add a way to change a field under the
  researcher's cursor.

A CLI researcher using `bristlenose serve` has no sidebar and no event, and
sees today's behaviour.

## Left alone

- **The folder.** A sidebar rename never renames it.
- **The report file on disk** keeps its old filename until the next run, which
  writes the new one and removes the old (`remove_superseded_reports`).
  Inside the app the name changes at once; only the sealed static file lags.
- **The importer's `"Untitled"`-only heal.** Kept, by design (above).
- **`BRISTLENOSE_PROJECT_NAME`** (`config.py:120`, default "User Research").
  `run` and `analyze` always pass a name, so neither consults it; `transcribe`
  does, but nothing it writes keeps the name. It looks like a fifth source and
  is not one.
- **CLI renames.** Left out of this plan, and done separately on 5 Dec 2026:
  see [CLI renames](#cli-renames-5-dec-2026) at the end.
- **The dead DB slug** (`importer.py:487`, `:506`; read only by the admin
  column list). Separate cleanup.

## Decided: a de-duplication suffix goes into the study

**Owner, 4 Dec 2026: (a), push it.**

**Does a de-duplication suffix belong in the study?** `uniqueName` makes a
second "Pilot" in the sidebar "Pilot 2". Under §3 that study's report would
then say "Pilot 2" too. If it was a colleague's study added from Drive, their
study is now renamed by your sidebar.

- (a) Push it. The report matches the sidebar.
- (b) Push only names the researcher typed. An added study keeps its own
  name in the report while the sidebar shows "Pilot 2".

Recommendation: (a), because the sidebar and the report disagreeing is the
bug this plan exists to fix.

## Tests

The layer is the cheapest one that sees the outcome. What a researcher would
notice is pinned; call counts are not.

- **Outcome** (pytest, TestClient on the smoke fixture): after
  `PATCH {"name": "Renamed"}`, every server reader says "Renamed": `/info`,
  MCP `get_project_overview`, the chat lens's grounding header, the export
  HTML filename and its embedded `/info`, the CSV and XLSX filenames; and
  `metadata.json` holds it. A re-import afterwards keeps it. This is the
  regression test for the screenshot.
- **Endpoint rules**, one `parametrize`: `""` and `"   "` are 422 and change
  nothing; `"  Acme  "` is stored and returned as `"Acme"`; a 300-character
  name is accepted (no cap); an unchanged name returns `changed: false` and
  leaves `metadata.json`'s mtime alone; a PATCH while `run_in_progress`
  succeeds.
- **No new test** for 401 or export coverage: `test_trust_auth_and_log_policy.py`
  sweeps every route in `app.openapi()`, PATCH included, and
  `test_serve_export_coverage.py` reads only GETs, with `/info` already
  classified.
- **Importer:** unchanged. `TestImportNameHealing` keeps pinning the guard.
- **Seam:** a pytest reading Swift and TypeScript source that the
  `projectRenamed` name the Mac calls is the one `bridge.ts` installs, in the
  style of `test_swift_contract_parity.py`. Without it a mismatch leaves the
  report stale with no error.
- **SPA:** `bridge.test.ts` covers `projectRenamed`. One component test:
  call it, and the Tag sidebar heading shows the new name (`findByText`). The
  existing `/info` mocks in `Header.test.tsx`, `CodebookV2Sidebar.test.tsx`,
  `LensSubtitleSync.test.tsx` and `TagOverview.test.tsx` move to the store in
  the same commit; reset the store in `beforeEach`.
- **Swift**, pure functions only: the run arguments include `-p` and the
  sidebar name; the adoption helper takes the stored name for an analysed
  non-copy, the folder's for a copy and for a folder with no stored name;
  `renameProject` posts the notification. One test that a sync sends the
  PATCH with the sidebar name, if a fake HTTP seam exists in the Swift tests
  (check before promising it).

**Before each commit:** a mutation pass, each change reverted alone and shown
to fail a test.

**Human QA, after:**

1. Rename a project in the sidebar with its report open. The header, the Tag
   sidebar heading, the Codebooks nav, the browser tab and the window title
   change without a reload.
2. Rename a different project whose report is closed, then open it. It shows
   the new name.
3. Re-analyse the renamed project. The report file in the output folder now
   carries the new name, and `bristlenose status` on that folder says it.
4. Export HTML and a CSV. Both filenames carry the new name.
5. Drop a folder holding a study analysed under another name. The row takes
   that name. Duplicate it in Finder and drop the copy: it is named after its
   folder.

## Out of scope

- Renaming the folder, and any name-follows-folder behaviour.
- A rename control inside the report.
- The dead slug (under "Left alone"). The CLI rename path, also listed
  there, was done on 5 Dec 2026 (below).
- A three-way merge for the two accepted rows.

## Review record

Three independent reviews of the first draft, 2 Dec 2026.

**Correctness against the code.** Verified the cited lines and found:

- §4 missed the main path by which an analysed study enters the sidebar, the
  single-folder drop at `ContentView.swift:2555`. The draft's `:2679` and
  `:2686` are the save-panel flow, which never holds an analysed study.
- The draft's §2 (the importer copies the name on every import) undoes a
  documented guard (`server/gotchas.md`) and breaks the test that pins it. It
  also races a rename: an import that read the old name can write it back
  after the PATCH. Dropped; the endpoint is the only writer.
- Reconciling only at serve start leaves gaps while a serve stays up (the
  race, a failed `--clean` restore). The push now rides the fleet's
  self-healing sync.
- `bn:tags-changed` is the SPA talking to itself, not a Mac push. The real
  channel is `window.__bristlenose` in `bridge.ts`.
- §4 as drafted would have renamed copies, contradicting identity §9. Copies
  are now exempt.
- The manifest is `pipeline-manifest.json`; `export_core.py:77` names boards,
  not files; `metadata.json` must be found under the serve's own folder;
  `write_pipeline_metadata` is not atomic; `LocateFlow`'s name fallback gets
  weaker.

**Proportion.**

- The draft rewrote CLI `run` semantics where one Swift argument (`-p`) does
  the Mac's job. CLI changes are now a separate, later change.
- The draft's "re-read before writing" guard protected a window that does not
  exist, since the run writes the name at its start. Cut.
- A length cap and a character rule stricter than the sidebar's would refuse
  a name on every sync, for ever. Cut to strip-and-non-empty.
- The draft's open question 2 answered itself. Cut.
- The dead-slug cleanup is unrelated. Moved out.

**Test placement.**

- Added the outcome test across every server reader, and the seam test for
  the event name.
- Cut the 401 and export-coverage tests, which derived sweeps already cover.
- Cut the call-count assertions.
- Moved the mutation pass out of the test list, into the pre-commit step.

## Implementation record

Built 4 Dec 2026 in five commits, in the plan's order:

1. `6860a8108`: the endpoint.
2. `67cd84f64`: the report's store and bridge call.
3. `0c8acee43`: `-p` from the Mac.
4. `38d713cef`: the Mac's push.
5. The commit carrying this record: an added study's name, and Locate.

**Where the code departs from the plan:**

- **The Mac does not adopt the stored name.** It trims the name before
  sending it, exactly as the endpoint trims, so the stored name is always the
  name sent and there is nothing to adopt. The response's `name` is still
  returned, and is what the report is told.
- **The rename is observed by the window (`ContentView`), not by the fleet.**
  A fleet observing renames would answer renames posted by other tests'
  project indexes and, with no handshake directory set, write the real app's
  handshake file. Each window answers with one sync; a sync is idempotent.
- **The report's store also reads `/info` again when a run ends**
  (LastRunStore's `refreshKey`). Before, the Codebooks nav re-read the name
  with its books after a run; a first analysis can turn an `"Untitled"` row
  into the real name.
- **The Codebooks nav takes the floor book's title from the store at render.**
  It stopped reading `/info` with its books, so a rename reaches it without a
  re-read.
- **The bridge-call check covers every call, not only `projectRenamed`.**
  `tests/test_bridge_call_parity.py` fails if any
  `window.__bristlenose?.<method>` the Mac calls is not installed by
  `bridge.ts`. Today that is eight methods.
- **Copies are recognised only when they arrive beside their original.** A
  Finder duplicate added while the original is not in the sidebar has no
  `copied_from`, so it takes the study's stored name, as a clone from another
  Mac does. The two cannot be told apart from the folder alone.

**Verified:**

- `tests/test_serve_project_rename.py`: 12 tests. They cover every server
  reader, the name rules, an unchanged name, healing, a 404 and the temp
  file.
- Vitest: the whole suite, 252 files.
- Swift: the new suites `PipelineRunnerArgumentsTests`,
  `ProjectNameSyncTests` and `StudyNameTests`, with the neighbouring
  `ServeFleetHandshakeLabelTests`, `ProjectIndexTests` and `LocateFlowTests`.
- Mutation passes on the endpoint (7 of 7 caught) and on the report's store
  and bridge (4 of 4 caught).
- The full gates on the finished tree:
  - Swift: `desktop/scripts/test-swift.sh`, 3940 passed, 0 failed.
  - Python: 11708 passed; the one failure,
    `test_preflight_whisper.py::TestHostOwnsDownload::test_the_run_itself_refuses_when_the_pack_vanished_after_preflight`,
    fails on an untouched commit too.
  - ruff and mypy: clean.

**Not verified:**

- The rename by hand in the running app (human QA, above).
- The Swift mutants, which each need a rebuild.
- That build included other sessions' uncommitted Swift edits
  (`BristlenoseApp.swift`, `WelcomeWindow.swift` and others), so it shows
  this work green beside them, not alone.

## CLI renames (5 Dec 2026)

The CLI half "Left alone" owed. Before it, `run` without `-p` reset
`metadata.json` to the input folder's name on every run, and `run -p New`
renamed the report file on disk but not the report, because the importer
heals `projects.name` only from `"Untitled"`.

- **`run` keeps the stored name, as `analyze` already did.** One helper,
  `_project_name_for_run` in `cli.py`, serves both commands: `-p` if given,
  else `metadata.json`'s name, else the folder's (the input folder for `run`;
  for `analyze`, the project folder when the transcripts sit inside its
  output, else the transcripts folder). It runs above the `--clean` prompt,
  which names the project, and before the stash moves the output, and with
  it the stored name, aside. A blank `-p` is refused, the endpoint's rule.
- **An explicit `-p` reaches the report through the import, by a flag.**
  The run writes `"project_name_given": true` into `metadata.json`
  (`NAME_GIVEN_KEY` in `s12_render_output.py`), and keeps it on a later run
  without `-p` that keeps the name, so a second run before the serve next
  imports does not lose the rename. The importer's `"Untitled"` heal is
  unchanged; beside it, a flagged name that differs from the row's is
  applied. The rename endpoint writes its name into `metadata.json` (without
  the flag) before the database, so a flagged name never differs from a name
  it set, and an import never overwrites one.
- **Why not the endpoint's writer from the CLI.** The CLI would have to open
  the study's database itself: run its migrations, find the study's row by
  marker as the importer does, and write it while a serve may hold it. The
  flag keeps one writer of the database per process that already opens it.
- **The race with a running serve's import.** An import reads
  `metadata.json` at its start and writes the row later; nothing locks the
  row between the two. A Mac rename committed in that window (metadata and
  database both written) is reverted by that import to the run's `-p` name.
  The Mac's next sync, within 20 s, sees the database differ and writes the
  sidebar name again. Only a run given `-p` opens the window, and only while
  `metadata.json` still holds that run's name; the rename replaces it, so the
  import after the sync leaves the name alone.
- **The Mac passes `-p` on every run** (§1), so its runs carry the flag; the
  import then gives the report the sidebar name the run was given, which is
  what the sync would have done.
- **Not covered:** a Finder copy run from the CLI keeps its original's name
  (nothing on the CLI tells a copy from a clone, as on the Mac without the
  original beside it). `-p` names it.

Docs: `-p` help, `man/bristlenose.1` (`run` and `analyze`), `README.md`. The
website's `docs-src/cli.md` is owed.

Tests: `tests/test_cli_project_name.py`.
