# Study access fault laboratory — spike, not a feature

## Current implementation checkpoint

28 Oct current: opt-in source fence, immutable retained reads, saved-work comparison,
fixed document context, private journal/API and owned server reader are implemented.
Recovery enrolls quote/heading/crop, inline Sessions names, codebook text and browser
person-picker names; per-opening picker identity distinguishes cancel from unmount.
TagInput, final DOM/composition capture, recovery discovery/UI/retention, coherent
browser response/store reset, all-lens/current-policy/native integration and safe
re-entry remain unbuilt. Native picker typing remains uncovered. No launcher
activates the runtime; default OFF. Latest plan/FINDINGS own exact source/test
scopes, and earlier package evidence below is historical.

The source/test trees now contain checkpoint primitives, durable announcement
memory, shared local producer coordination, output classification and explicit
server adapters, bounded ancestry/clean carry, explicit private workspace identity
and opt-in clean lifetime ownership. Crash/child recovery and supported launcher
integration remain unbuilt. The default application remains unchanged: automatic publication
is OFF. Six-lane implementation review plus compose/William found eight concrete
pilot defects; fixes and rechecks are recorded in FINDINGS. This is not a released
read-only feature or an editable grant.

See [writer inventory](../../docs/design-study-read-only-writers.md) and
[implementation plan](../../docs/design-study-read-only-plan.md) for proven
coverage and remaining native/CLI, exceptional restart, policy/media and managed
workspace-placement gates. Raw verification/source hashes stay ignored under
`out/package-1/producer-verification.json`.

```sh
.venv/bin/python -m pytest tests/test_study_history.py tests/test_study_producer.py tests/test_study_checkpoint.py tests/test_cloud_materialisation.py tests/test_cloud_files_policy.py tests/test_serve_wal_visibility.py experiments/study-access-poc/test_probe.py experiments/study-access-poc/test_adversarial.py experiments/study-access-poc/test_pinned_startup.py experiments/study-access-poc/test_handover.py -q
```

Final result: 112 passed without warnings. This includes prior failure witnesses;
it is not a feature-safety certificate. No workflow/review receipt was advanced.


## Start here: design → plan → experiment

The durable owner design and implementation plan live on main:
[owner design](/Users/cassio/Code/bristlenose/docs/design-study-read-only.md),
[implementation plan](/Users/cassio/Code/bristlenose/docs/design-study-read-only-plan.md).
Public plan/writer docs are now mirrored in this spike; main remains the canonical
owner of planning. Source helpers have not merged to main.

- [HANDOVER.md](HANDOVER.md): latest single-person iteration and its boundaries.
- [FINDINGS.md](FINDINGS.md): cumulative measured findings and counterexamples.
- [RESEARCH.md](RESEARCH.md): background; its provider-integration recommendation
  is explicitly retracted in favour of the settled cloud policy.
- Baseline laboratory: [probe.py](probe.py), [replay.json](replay.json),
  [test_probe.py](test_probe.py).
- Hostile witnesses: [adversarial.py](adversarial.py),
  [test_adversarial.py](test_adversarial.py).
- Real startup: [pinned_startup.py](pinned_startup.py),
  [test_pinned_startup.py](test_pinned_startup.py).
- Sequential handover: [handover.py](handover.py), [test_handover.py](test_handover.py).
- Provider test tools: [live_providers.py](live_providers.py),
  [provider_status.swift](provider_status.swift), retained as measurement tools only.
- Generated JSON/traces: ignored `out/`, with exact regeneration instructions below.

Mockups stay on main under docs/mockups/, not in this experiment directory.
The root HANDOFF.md alias is the branch pickup brief, not another specification.


## Settled-policy correction — 27 Oct 2026

The owner reaffirmed the existing cloud-file policy. Canonical sources on main:
`docs/design-cloud-files.md` (decided 21–22 Oct), `docs/design-project-storage.md`
§§1/3, and `docs/design-copy-error-surfacing.md` §5. Those decisions govern this
spike; general vendor documentation and fresh probe results do not reopen them.

The earlier recommendation to integrate cloud upload/download/conflict status or
NSFileCoordinator as the solution was mistaken and is retracted. Native probes
are historical observations only, not a production prerequisite or permission to
add provider-specific behaviour, cloud-state gates or cloud-status UX. The app's
blocking-read fix is its existing bounded read/materialisation machinery, not a
new coordinator layer. This correction does not change that machinery.

Continue with a provider-neutral Bristlenose completion/manifest contract: copied
bytes must match the announced finished generation; stale, missing, malformed or
partially delivered evidence never authorises destructive recovery or editing.
Read the done file and required files through the existing bounded read policy.
Report only observed Bristlenose state through existing status/popover/cartouche
surfaces. Do not infer or narrate what a sync service is doing. Keep the single-
human sequential-handover assumption. Cloud drives are test environments for file
arrival/replacement behaviour, not a new feature to integrate or manage.


Branch: `codex/study-access-poc`, forked from `f1b937bba`.
Purpose: falsify the enforced-lock plan's assumptions before building it.
All studies, quotes and recording bytes are synthetic, in a fresh temporary
folder per run. No real study folder, LLM, media tool, iCloud account, network
server or native app is used. The only persistent outputs are the requested
report/trace files. Never run against a real study: there is no study-path input.

## Run

From this worktree:

```sh
.venv/bin/python experiments/study-access-poc/probe.py \
  --schedule experiments/study-access-poc/replay.json \
  --out experiments/study-access-poc/out/head --rows 10000 --repeat 7

.venv/bin/python -m pytest experiments/study-access-poc/test_probe.py -q
```

Compare the same harness against the current, uncommitted recovery guard on
main (separate process, otherwise Python's import cache would invalidate the
comparison):

```sh
.venv/bin/python experiments/study-access-poc/probe.py \
  --source-root /Users/cassio/Code/bristlenose \
  --schedule experiments/study-access-poc/replay.json \
  --out experiments/study-access-poc/out/current-guard --rows 10000 --repeat 7
```

`--source-root` selects CODE, never research data. The runner asserts the actual
imported module is in that checkout. Reports record the checkout HEAD, tracked
production diff hash, untracked production Python hashes and harness hash.
They do not claim that a dirty checkout is exactly the commit named by HEAD.

Outputs:

- `report.md`: measured observations with the exercised layer stated per probe.
- `report.json`: results plus ordered microsecond event trace.
- `replay.json`: editable synthetic input. `capture` retains the original intent;
  `lock` closes admission; `switch` supplies a new generation; `mutate` invokes
  the REAL curation PATCH handler; `authority_loss` invalidates the old instance.
  `expect_candidate` is an assertion, not an instruction forcing the answer.

`validated_by_harness: true` is **an explicit assumed precondition**. It does not
prove that production can establish a safe generation or unlock. Omitting it
keeps the candidate non-writable. Unknown events and unmet expectations fail
loudly rather than producing a successful-looking report.

## What runs, and what is simulated

| Probe | Real code exercised | Experimental / simulated part |
|---|---|---|
| Startup writes | `server.app.create_app`, database setup/migrations, marker/log creation | Empty synthetic study, factory only; lifespan/jobs not launched |
| Foreign recovery | `reclaim_after_crash`, real events/stash/output files | Remote PID/machine marker on one host; no cloud sync |
| Delayed PATCH | Production `routes.data.patch_edits`, project schema and SQLite commit | Request intent held by harness; prototype gate wraps handler |
| Admitted worker | Production PATCH and real SQLite from a controlled thread | Explicit barriers replace a real LLM/job lifecycle |
| WAL capture | Real project schema, sqlite3 transactions/backup | Small local fixture; not whole-study publication |
| Reordered delivery | Real SQLite file bytes and real integrity check | Four-file bundle, candidate hash manifest, 24 delivery permutations |
| Range replacement | Actual `_mount_media_route` / FileResponse / Range handling | Minimal ASGI app; auth and video decoding excluded; ASCII media bytes |
| Authority restart | — | Gate micro-model, not real IPC/sandbox coordination |
| External replay | Real PATCH operations and DB effects | Gate/state inputs supplied by JSON |

The gate checks content generation + authority instance + **access epoch** at
publication under a short mutex. It is NOT installed in production middleware,
background writers, CLI or Swift. It does not prove a complete writer census.

The bundle manifest is NOT produced by current Bristlenose. It demonstrates
what copied-byte validation can distinguish if a trustworthy complete manifest
is obtainable. It does not prove live capture, atomic multi-file publication,
compatibility with legacy studies, policy-safe exposure or useful automatic
re-entry. It deliberately reports a legacy bundle without manifest as unknown.

## Instrumentation and honesty

- Python audit hook records write intents beneath the generated synthetic root.
- SQLAlchemy's before-cursor event records startup SQL verbs (not parameter
  values). Final hashes and actual DB/HTTP contents check effects.
- Explicit scheduler events, no arbitrary sleeps, place the lock between a
  worker's admission and publication, or hold an intent across generation change.
- Delivery trace records every filename/version arrival, candidate decision and
  displayed generation. No random seed is needed for the exhaustive 24 orders.

The audit hook misses C-level SQLite I/O; SQL events plus postconditions are
complementary, not a complete syscall monitor. A successful event trace is not
proof of no writes. No claim of complete startup/lifespan/write coverage.
For a later signed-app probe, filesystem tracing and process/job identifiers
must supplement this; a temp-file model cannot prove App Sandbox or real sync.

## Measurements and interpretation

See `FINDINGS.md` for the recorded run. SQLite timings cover local DB backup
only: report every sample, bytes and row count. They exclude media copying,
cloud materialisation, concurrent writers, startup imports and native UI.
Startup time is one instrumented factory observation, not a performance comparison
between two different code checkouts. No benchmark threshold is invented here.

Controls matter: baseline unsafe behaviour is expected and must be observed;
candidate refusal must leave DB state unchanged; a fresh valid intent must still
write. Disabling everything is not a passing usable solution.

The initial gate failed same-generation lock/re-entry: the old content/authority
pair was valid again. A failing real-DB test reproduced this, then the access
epoch correction made it pass. This was a POC defect, not a production change.

## Questions still to prove before implementing v1

1. Can the production writer/importer create a trustworthy coherent generation
   without a cloud coordination service or excessive copying?
2. How does a completed legacy study get its first safe baseline?
3. How are every actual native/API/CLI/background/GET writer and late commit fenced?
4. Can a signed app and separately launched supported CLI share authority safely?
5. What current-policy, retained-draft and native/browser presentation rules are
   needed around the snapshot? See the usual-suspects ledger on main.
6. How does an ordinary completed home→office handover safely return to editing?

Next bounded experiment: real synthetic importer/serve bootstrap from a pinned
local report and a write-refusing source policy, trace an actual lifespan and
representative lazy reads. Measure original byte stability and API usefulness
before adding native UI. Do not merge the micro-model as the feature or infer
that the full read-only design is proven from these nine probes.

## Environment

Own Python 3.12 venv and editable install point at this worktree. To keep the
spike on the exact existing dependency versions without a broad reinstall,
`poc-dependency-runtime.pth` reads dependencies from main's existing venv.
Main's environment is not modified. This dependency runtime is intentionally
shared and is not an independent/reproducibly locked environment. Rebuild the
venv with `pip install -e '.[dev,serve]'` when independent setup is needed.

An unchanged frontend bundle was copied from main for the factory smoke test;
no frontend was rebuilt. No trial-run study folders were linked. Resource links
exist only for tools/models, and no sidecar was copied. The native packaged app
is not ready to run from this worktree; this POC is Python/ASGI-only. CLI version,
imports and `doctor` smoke checks passed. No full project suite or native tests
are claimed for experiment-only changes.


## Adversarial and live-provider follow-up

Run only synthetic data; passing witness tests include deliberately reproduced
limits of the candidate. Read FINDINGS.md before interpreting green results.

```sh
.venv/bin/python -m pytest experiments/study-access-poc/test_probe.py experiments/study-access-poc/test_adversarial.py -q
.venv/bin/python experiments/study-access-poc/adversarial.py --out experiments/study-access-poc/out/adversarial/report.json
.venv/bin/python experiments/study-access-poc/live_providers.py
```

The last command writes fresh `Bristlenose-POC-<date>-<random>` folders on this
Mac's iCloud, Dropbox, OneDrive and /private/tmp roots. It leaves synthetic files
there for inspection; no existing folder is reused and no provider configuration
is changed. Workers have timeouts. It is not a two-Mac sync test and cannot prove
remote upload completion or lack of conflicts. Raw report paths are printed.

## Pinned importer/server startup (completed follow-up)

```sh
.venv/bin/python experiments/study-access-poc/pinned_startup.py --out experiments/study-access-poc/out/pinned-startup
.venv/bin/python -m pytest experiments/study-access-poc/test_pinned_startup.py -q
```

Three scenarios: completed legacy without DB, existing DB/curation with original
present, and existing DB/curation with original absent at startup. Each exercises
real import and watcher lifespan, then seven read routes before/after source
replacement and removal. Temporary synthetic source/snapshot trees are removed;
JSON traces and worker stderr remain in `--out`. No real studies, paid calls,
frontend render, native sandbox or coherent capture under a live writer is tested.
The candidate source refusal is Python-audit based, not OS enforcement.

Read FINDINGS.md's pinned-startup section: the experiment reproduced an important
identity difference between original-present and original-absent startup. This
must be designed explicitly before using an ordinary copied study as a private
browse snapshot. The earlier “next bounded experiment” paragraph describes the
sequence before this follow-up; this step is now complete within these limits.

## Narrow single-person handover iteration

HANDOVER.md is the current scenario framing and results: no new activity at home
after handover, delayed files only. `handover.py` tests final checkpoint admission,
private editing, and publishing saved office work for a return home. It compares
a deliberately unsafe synced-DB control; it is not a production write fence.

```sh
.venv/bin/python experiments/study-access-poc/handover.py --out experiments/study-access-poc/out/handover/report.json
.venv/bin/python -m pytest experiments/study-access-poc/test_handover.py -q
```

`provider_status.swift` probes native Foundation coordination/status on the
previously owned provider canaries. `--fresh` adds one tiny uniquely named file
per folder. Read HANDOVER.md for exact paths, observations and limitations.

**27 Oct — shared producer boundary and file inventory, Codex:** The
`codex/study-access-poc` spike adds opt-in `study_producer.py`, `study_inventory.py`
and `server/producer.py`. Private local coordination serializes short writers,
registers long jobs without holding a lock across awaits, fences stale permits
across local reopen/processes, and protects final record publication. Explicit
server pilot covers factory startup, HTTP/ORM (including GET writes), people
DB+YAML/registry, importer, stage outputs, background jobs and settling helpers.
Every encountered output file is classified; unknown internal files refuse;
private/operational/user files are excluded. External recordings remain metadata
references, never blanket-fetched/hashed. See docs/design-study-read-only-writers.md
for adapter matrix, exact categories and activation gates. Tests include real
HTTP/YAML compound capture, stale independent process, partial failure, job awaits,
changed bytes/required set, refused pending flush and outer Host/auth ordering.
Automatic publication is OFF. Native/raw writers, actual CLI admission,
--clean predecessor carry, crashed-job/restart recovery, external-media pinning,
current privacy/cache policy and private snapshot identity remain open. Existing
13 review findings stay open; self-review only. No UI, cloud integration,
migration, commit, push or release. Verification: full free Python suite 8,928 passed, 46 skipped, 133 deselected,
9 xfailed, 474 warnings, 648.64s; final focused producer/checkpoint/read/WAL/POC
and Screens regressions 206 passed in 46.53s (no warnings). Full suite started
before the last reviewed guard/cache additions; final focused run covers those
final edits. Producer suite now 26 cases. Ruff on all bristlenose plus touched
tests clean; four new integration/checkpoint modules mypy clean; diff whitespace
clean. Native app not built/tested; independent review not rerun. Source hashes
and commands/results: spike out/package-1/producer-verification.json (ignored).

## Reviewed producer pilot close-out — 27 October

Verification: post-review full free Python suite 8,944 passed, 46 skipped,
133 deselected, 9 expected failures, 474 warnings (651.80s). Final focused suite
on the latest fixes: 353 passed without warnings (64.09s); covers 39 producer
and50 checkpoint cases, importer/WAL/read-policy/codebook/Screens and prior POC.
The full run began before the last follow-up edits; final focused tests cover
those edits. Whole-repo Ruff, four-module focused mypy, inventory/policy/proof
and ratchet gates pass (43 local mypy errors vs149 CI ceiling; not claimed
project-wide type-clean). Additional mockup-register gate has18 verified baseline
omissions unchanged by this work; both study mockups are registered. Native/UI
untested. No paid calls. Eight implementation findings fixed/rechecked, old13
feature findings open. Implementation committed `e23ae0e8a`; no push/merge/release.

The independent review covered Python primitives/adapters, not the full pending
native/read-only feature or historical HTML UX. Findings14–21 have regression
proof and rechecks; no old release gate is closed. Continue first with safe
history/payload carry and restart/identity proof. No automatic publication hook
or wholesale working-store migration is enabled. Private raw results remain
ignored; source hashes and commands are in out/package-1/producer-verification.json.

## Restart assumption witness — 27 October

`experiments/study-access-poc/test_restart_witness.py` starts a finite child,
kills and reaps its parent, then releases a gate. The child atomically writes
into the old working directory only after that gate. Standalone test passes;
Bach confirms the passing result proves post-parent-death file publication.
Startup IPC is bounded, and atomic file replacement avoids observing a partial
write. This is generic OS evidence, not a demonstrated Bristlenose launcher bug.

Next recovery proof must include child writers/launcher cleanup or fresh epoch-
scoped output isolation. Do not equate parent-PID absence or a released parent
lease with all writers gone; do not reset the coordinator into writable state
on that evidence alone. Preserve old mutable data for recovery. Existing native
kill/process-group behavior still needs inspection. No production recovery API,
private workspace migration or default activation has been added by this witness.

## Latest lifetime and crash witnesses

```sh
.venv/bin/python -m pytest tests/test_study_workspace.py tests/test_study_producer.py tests/test_study_checkpoint.py tests/test_study_history.py -q
.venv/bin/python -m pytest experiments/study-access-poc/test_producer_crash_witness.py experiments/study-access-poc/test_restart_witness.py -q
```

Final focused owner run:150 passed in26.82s. Crash witnesses:3 passed in6.90s.
The second command exposes unsafe unowned producer crash schedules; passing is
not recovery approval. Use `own_workspace` around the entire actual factory and
lifespan for the tested clean-lifetime pilot. It refuses unclean exit, never takes
over or clears crashed jobs. Default identity-only factory does not acquire it.

## Explicit owned server runner

Internal `_start_server(..., workspace=...)` holds lifetime ownership around both port paths; positive full lifespan receipts prevent false clean close after swallowed server failures.138 combined regressions pass30.60s, including a permitted real socket saved edit and SIGTERM. No public/native/default activation. See current plan runner section.

## Completed-edit return

Real owned A→B→C HTTP edit/publication/staging proof and full-record predecessor refusal are in tests/test_study_workspace.py; final-guard head arrival is in tests/test_study_checkpoint.py.162 core +84 cleanup/materialisation tests pass. No automatic publication, rebase receipt or default consumer activation. See plan return-proof section.

## Durable publication pickup

`publish_workspace` stores confirmed cursor/pending evidence in the private lifetime record; same-workspace clean restart/publish and four acknowledgement faults are covered in tests/test_study_workspace.py.244 combined focused tests pass42.41s. No auto controller, uncertain-result recovery or default activation. Latest plan/writer section owns the contract.

## Explicit source observation

Source observation/fencing is tested in tests/test_study_workspace.py: new metadata without payload, kept local edits/jobs, late PATCH refusal, stale/self-publication ancestry and provenance/storage failures.261 combined tests pass43.98s. No automatic watcher, adoption, pinned browsing or default activation; current pilot fence refuses all HTTP. See latest plan/writer section.

## Retained core reader

Initial validated report bytes now retained privately at staging; explicit read app uses normal core handlers with immutable SQL and side-effect refusal after source loss/fencing.9,059 broad rerun passes (before final read-branch fix);285 final focused/12 retained checks pass. Earlier full restore timeout preserved in evidence. Current read view can be older than saved working edits. No all-lens policy/UI/switch/re-entry activation; latest plan/writers section is authoritative.


### Explicit runtime latency probe (28 October)

`runtime_latency.py --quotes 100 10000 --out /tmp/bn-runtime-latency.json` runs from
the repository root with the worktree Python. Disposable synthetic studies only;
no provider volumes or paid LLM work. Measures first fenced core read and concurrent
health/access plus warm read. One stress sample is not a latency guarantee; it
found a real health project-key/admission defect. See latest FINDINGS/plan for the
red initial run, correction, measured numbers and verification source scopes.


28 October #179 pickup: `0a66f0f15` adds browser TagInput/new-code/quote-tag recovery; 3,793 frontend passes, builds/lint and210,550/222,000byte gate. Review63–65 resolved. Defaults OFF; DOM/composition, recovery discovery/retention, coherent reset/native/all-lens/adoption/re-entry remain OPEN. Canonical current pickup: docs/private/handoffs/study-access-poc.md (main checkout); implementation evidence in docs/design-study-read-only-plan.md.


28 October transport checkpoint: `affd8574c` holds old-document utils/api dispatch at explicit sticky transition stop; no production caller, private recovery/status separate, in-flight read application remains an OPEN gate. Full3,806pass+2expectedfail; final14targeted; builds/lint0errors51warnings;210,611/222,000bytes. Defaults OFF; final editor capture/stop, recovery UI/retention, coherent replacement/native/re-entry remain OPEN. Main canonical handoff and100days§9 current.


28 October editor-stop checkpoint: `4fb33f0ff` final DOM/portal capture, terminal edit/capture/discard stop, conservative IME/unknown refusal and pending-work warning; no production caller/default activation.3,829frontend passes+2expectedfail, builds/lint0errors51warnings,211,768/222,000bytes. Recovery discovery/UI/retention, coherent replacement/old-response application, native/all-lens/adoption/re-entry remain OPEN. Canonical main handoff/100days§9 current.
