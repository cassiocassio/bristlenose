# First POC findings — 27 Oct 2026

## Retained core reader verification

Full rerun:9,059 passed,46 skipped,133 deselected,9 xfailed,474 warnings
in689.21s. This broad run predates the final read-only codebook precedence fix;
final focused285 tests pass in56.65s, plus12 final retained-reader checks in3.99s.
The initial full run remains recorded red (9,058pass/1restore-watcher timeout);
its actual delay remains unestablished despite passing repeated baseline/current
checks and a controlled baseline reproduction. No test timeout/gate was changed.
Normal core report handlers now read retained initial checkpoint bytes through immutable SQL, without source bootstrap or background writers. Actual read generation is labelled; working edits remain separate. Query-controlled elaboration, original-folder probe and current/legacy default precedence fixes passed rechecks. Full policy/lens/UI activation remains gated. See plan/writer latest section for storage/performance and boundaries.


## Explicit source observation and write fencing — 27 October

`study_workspace_source.py:observe_workspace` now connects existing durable
announcement memory to an owned workspace. It records valid completion metadata
before payload arrival, compares against staged/confirmed provenance, and uses
bounded ancestry from both candidate and expected record. Current or provably
older delivery retains the existing epoch; it is not a fresh editing grant.
Multiple skipped self-publications, clean restart and first-observation older
head cases are covered without timestamps or a second lineage system.

Changed, unresolved, unreadable or invalid source/provenance evidence sets a
sticky refusal and closes the coordinator epoch, including while long jobs are
registered. Existing jobs and private saved edits remain; late permits/HTTP PATCH
refuse. A bounded diagnostic notice retains checkpoint fingerprint and friendly
machine name when known. Missing/corrupt private provenance is not reconstructed.
Coordinator/notice write failures still refuse admission and clean restart.
A newly observed head cannot be forgotten by later stale delivery.

A workspace controller lock serializes explicit observation, publication and
clean close, preventing an in-flight self-publication from appearing foreign.
It is separate from short writer coordination; controller entry inside a short
write refuses rather than invert lock order. Ordinary writes do not hold this
lock while source files are read.

Verification:261 combined workspace/producer/checkpoint/history/backup/discard/
materialisation tests pass in43.98s. Code/failure/fresh-eyes/security, compose and
William reviewed; three findings fixed/rechecked (expected ancestry gaps,
resolution RuntimeError, failed local provenance read). Focused three-module
mypy and whole Ruff/gates recorded at close-out. No new whole-suite receipt.

**Remaining:** this is an explicit observation operation, not an automatic poll
or runtime watcher. No source payload adoption, dirty/draft comparison, current
policy/media admission, read-only surface, native/default activation or re-entry
is implemented here. The existing pilot middleware currently refuses ALL HTTP
requests after fencing; normal browsing still requires the planned pinned read
surface. Data preservation is not a claim that the desired locked UX is delivered.
No user-facing cloud-status state or provider-specific API was added.


## Durable confirmed-publication pickup — 27 October

The existing private lifetime record now stores the latest confirmed published
checkpoint, its active actor and pending-publication evidence. The immutable
staged base and origin fingerprint are not rewritten. `publish_workspace` requires
the actual owned boundary, validates it before coordinator mutation, restricts
the explicit destination to the registered protected study, and persists pending
before capture. Publication compares the latest confirmed record (or original
base for the first publish). Confirmation is stored under the producer seal.

Clean close rereads the active record under the same coordinator fence, retains
the confirmed checkpoint, and refuses pending results. A sticky actor uncertainty
latch also fences admission/queued/nested writes and clean close after any error
from publication, receipt replacement or guard exit. This covers a receipt that
was successfully replaced before reporting failure: the pending bit may already
be false, but the durable lifetime stays active and the actor cannot certify clean.
New ownership refuses active regardless of whether the caller caught the error.
No attempt is made to infer success or clear uncertainty automatically.

Tests prove repeated saved HTTP edit/publication across clean restarts of the
SAME workspace, exact predecessor chaining, unchanged base metadata, and receiver
retrieval of the latest edit. Faults before head replacement, after replacement,
before receipt and after receipt replacement retain saved edits and refuse clean
restart. Foreign-head arrival preserves that head and local work. The bounded
lifetime envelope allows one existing1MiB checkpoint plus4KiB lifecycle metadata,
while still rejecting an embedded checkpoint above its original1MiB limit.

Final combined workspace/producer/checkpoint/history/backup/discard/materialisation:
244 passed in42.41s. Whole-repo Ruff and focused three-module mypy/gates are
recorded at close-out. This is focused evidence, not a new whole-suite receipt.
One confirmed review finding (lost receipt acknowledgement) was fixed and rechecked.

This completes explicit confirmed-publication pickup across clean local lifetimes,
not an automatic controller. Default/native activation, source observation and
incoming-version/dirty/draft handling, current policy/media admission, scheduled
or shutdown publication, exceptional crash/uncertain-result recovery, retention
and lock/re-entry UX remain gated. A confirmed cursor is provenance, not proof the
sync folder is latest or permission to overwrite an incoming study.


## Completed-edit checkpoint return proof — 27 October

Actual owned server/edit integration now proves A→B→C: stage A, save an HTTP
quote edit, publish B from the sealed private workspace, stage B into a second
owned workspace, verify/save its edit, publish C, then stage C and verify the
latest edit and complete predecessor chain. Source mutable DB bytes stay
unchanged: the new payload/head carry edits; a default legacy server opening the
old mutable DB is not an activated checkpoint consumer.

`publish(..., expected_predecessor=workspace.base)` and the forwarding
`publish_report` argument compare the complete predecessor record as well as
study/id before payload creation. Editing controllers must supply this evidence;
the optional legacy contract alone is not sufficient for workspace publication.
The publisher rereads the head inside the local final guard after archive work
before replacement. Tests preserve a newly delivered head at guard acquisition,
and preserve saved local edits/all source payloads when either same-id metadata
changes or a different newer head blocks publication.

Verification:162 checkpoint/producer/workspace/history tests pass in31.82s;
84 backup/discard/CLI-clean/materialisation tests pass in11.10s. Three review
lanes (code, silent-failure, security) report no new confirmed defects. Whole
Ruff and focused two-module mypy pass; repository gates recorded at close-out.
These are current focused results, not a new whole-suite receipt.

This proves the sequential edited return through existing explicit APIs. It
adds no automatic shutdown publication, durable per-workspace publication/rebase
receipt, ambiguity/crash recovery, source DB overwrite, retention compaction,
policy/media admission, native/default activation or edit grant. Repeated local
editing after publishing still needs a durable controller pickup contract; do not
silently reset the base file over unsent work. Sync may still deliver another head
between the final read and rename; no distributed CAS claim is made.


Full free suite:9,009 passed,46 skipped,133 deselected,9 xfailed,474 warnings in675.55s. This run began before the two final retirement concurrency fixes; the final150 focused tests in26.82s cover final source. Independent workspace recheck32 passed. Whole-repo Ruff, focused no-incremental3module mypy, inventory/policy/proofs/ratchet pass;43 mypy errors versus149ceiling, not globally type-clean.

Latest explicit lifetime pilot: machine-private directory exclusion, durable active latch, clean successor actor/epoch fencing and terminal retirement.150 final focused tests pass26.82s; four review findings fixed/rechecked. See current plan/writer inventory and README commands. Default launchers, exceptional crash recovery and lock UI remain gated. The unowned crash witnesses below remain deliberately unsafe counterexamples.


## Crash admission evidence and next lifecycle constraint — 27 October

`experiments/study-access-poc/test_producer_crash_witness.py` uses the real
ProducerBoundary in a subprocess. It commits a report DB change, signals that
commit, and is killed/reaped before the companion YAML write. Both cases leave
the DB new and YAML old. Without a registered long job, a new boundary currently
admits and seals this torn compound result. With a registered job, admit still
succeeds but seal refuses busy. These passing witness tests expose current limits;
they are not recovery acceptance tests or a new supported activation path.
Combined with the finite post-parent-death child witness:3 passed in6.90s.

The short coordinator transaction rolls back on death; it cannot serve as a
persistent dirty-lifetime marker. A job row protects capture, not admission.
Do not reset job rows or infer safe reopen from parent PID/lease absence.

**Next implementation contract (not built):** acquire one machine-local private
workspace lifetime owner before factory/import writes; durably record active
before admitting any work; retain active/dirty after crashes or failed shutdown.
Only mark clean after request admission closes, background jobs are drained or
refused, the producer is sealed, and the matching local DB/files are safely
retained. Bind clean-close evidence to the workspace base, actor and producer
epoch. A subsequent owner must consume matching clean evidence under exclusivity,
advance the producer epoch, and keep the retired app/requests fenced. Missing,
corrupt, stale or active records refuse writable startup; no automatic takeover.
A failed clean-close write must leave the workspace unclean, not silently unlock.
This clean-lifetime path must be proved before defining exceptional crash recovery.

Launcher inspection: PipelineRunner Stop signals the process group; app Quit
signals without escalation. ServeManager contains parent-only SIGKILL paths.
Scene strips/stills decode to captured stdout then parent-written caches, while
clip backend can pass an output path directly to ffmpeg. This is call-site evidence,
not proof of an actual escaped Bristlenose child. Lifetime cleanliness must not
rely on generic parent death; preserve old output and use positive quiescence or
fresh epoch-scoped child output when implementing exceptional recovery.


## Private workspace identity pilot — 27 October

Full free Python suite: **8,998 passed,46 skipped,133 deselected,9 xfailed,474 warnings** in662.73s. Final focused producer/checkpoint/history/workspace/backup/materialisation: **211 passed** in34.36s. Whole-repo Ruff, focused three-module mypy, inventory/policy/proof and ratchet checks pass (43 mypy errors versus149 ceiling; not globally type-clean). No native/UI validation or default activation.

Explicit `stage_workspace` / `load_workspace` and `create_app(workspace=...,
producer_boundary=...)` preserve the checkpoint StudyUID only for the exact
validated private root. Ordinary copies still remint. Real server startup,
HTTP saved edits and clean-stop restart are covered with the original present,
removed or changed; original source bytes remain untouched. A subprocess audit
refuses source writes/connections during startup and edit. This is Python audit
evidence, not a native sandbox proof. DB/WAL/SHM hardlinks are refused.

The private origin record retains the canonical protected boundary and base
fingerprint; loading does not probe an unavailable original. Staging failure
removes only its empty owned outer directory, allowing retry. Unexpected contents
and completed copies survive failure. A current edited DB need not hash to its
base checkpoint: the base is provenance, not a claim of freshness or edit authority.

Caller-owned private placement/exclusivity, sealed/crashed-job recovery, child
writers, incoming-version reconciliation, privacy/media admission and retention
remain gates. This proves clean-stop identity/edit durability, not managed-store
lifecycle or full re-entry. Default/CLI/native activation remains OFF.



## History and clean continuity — 27 October follow-up

The explicit Python producer pilot now archives immutable completion metadata at
`.bristlenose/records/<checkpoint-id>.json` before replacing the head. A legacy
head is archived unchanged; conflicting meanings of one id refuse publication.
Receivers remember a newly observed head before loading missing parent records.
They follow only its named ancestors and never erase unrelated remembered tips.

Metadata traversal is bounded to256records/16MiB and its read deadline includes
symlink/stat checks and bytes. Read-only workers inherit the run's existing
materialisation budget; timed-out workers cannot publish/delete/repair files.
These bounds can refuse long histories: compaction/retention policy remains an
activation gate, not permission to invent a root or silently drop old evidence.

Under explicit producer configuration, stash carries the current validated
payload and linked metadata into the fresh output, keeping its UUID. Older
payloads are not all recopied. The backup stays intact until the destination's
same captured head, lineage and copied bytes prove it is retained/superseded.
Missing head plus checkpoint artifacts is uncertainty, not a legacy exemption.
Restore refuses rolling a published B back to A before any rename. Shared failed-
tree deletion, PID-suffixed cleanup, spent/discarding cleanup and direct discard
all preserve continuity; export movement is followed by a final proof before
irreversible deletion. A failed carry raises and taints the producer rather than
returning the old ambiguous stash-None result. Ordinary unconfigured paths retain
legacy behavior.

Six usual-suspects lanes, compose and William reviewed this delta. Three concrete
findings were fixed and rechecked: missed cleanup/restore paths, mismatched
ancestry-vs-payload heads, and synchronous read metadata outside the deadline.
The shared deletion reproof was added after compose found the intervening-export
variant. Final focused run:186passed in26.71s, no warnings. Final source verification:8,979passed /46skipped /133deselected /9expected
failures /474warnings in654.17s (full free Python suite, final source, exit0).
Focused history/checkpoint/producer/backup/materialisation:186passed in26.71s,
no warnings. Whole-repo Ruff, four-module focused mypy, inventory/policy/proof
and ratchet gates pass (43local mypy errors versus149ceiling; not globally clean).
Implementation committed `fca24cfb0`; local only, no push/merge/release. Native/UI
untested. Earlier interrupted runs are explicitly not passing evidence.

Measured cost: a synthetic64MiB report required134ms settle and two proofs,
93ms in copying/validation. Both are retained because exports intervene; a test
corrupting the target during export carry proves the final proof is needed.
Representative slow-storage/large-study responsiveness remains an activation
check. Slow-stat reproduction now times out in21ms for20ms budget (formerly320ms).
Some legacy filesystem metadata/writes in clean itself are still synchronous;
this is not an OS-wide deadline or a distributed write fence.

Still unbuilt: process/crashed-job recovery, durable isolated working storage and
identity/re-entry, actual CLI/native admission, current privacy/media contract
and the approved lock UX. Original13whole-feature findings remain open. Main's
separate pendingR114guard must be preserved on integration. No provider-specific
calls, merge, easy Duplicate path, migration or release is enabled.

## Current reviewed implementation checkpoint

The Python producer/receiver pilot is implemented and opt-in; automatic lifecycle
publication and the full feature remain OFF. See the source writer inventory and
private review ledger for current scope. Six independent lanes plus compose and
William found eight concrete pilot defects, repaired and rechecked: harmless
refusals locking the study, coordinator/ORM inversion, incomplete role pins
(including undo), async lifecycle stalls/cancellation, late aggregate limit,
decoy database validation, an overstated test and pooled timeout leakage.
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


The experiments below are chronological evidence, including counterexample
witnesses. A passing witness is not feature certification. No private working
migration, restart recovery, native/CLI activation, full lock UX or distributed
coordination has been implemented. No warning-only release is authorised.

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


Local branch `codex/study-access-poc`; baseline `f1b937bba` and current dirty main.
Both final runs used the same harness SHA-256 `209abb35344b812aa91158b8c65075631499ab64dfc6c0726d7ad3837f762dd4`.
Nine probes per run; 217 trace events per run. Synthetic data only.

| Question | Observed result | Meaning / limit |
|---|---|---|
| Can merely opening invoke writes? | Real empty-study create_app factory changed 4 files and emitted 94 non-SELECT/non-PRAGMA SQL statements | Startup must be intercepted before writable DB/log/marker setup. This is a factory bootstrap observation, not a census of all existing-study opens or lifespan jobs |
| Does the narrow recovery guard help? | Committed baseline restored old report over remote attempt; current main guard returned `nothing`, preserving every fixture file byte-for-byte | Confirms the specific recovery fix, not a whole write barrier |
| Can an old edit land on newer data? | Real PATCH handler accepted an A intent after quote content became B; experimental gate refused it with no candidate edit row | Caller generation must reach the actual mutation boundary; no production integration yet |
| Can an admitted worker publish after a UI-only lock? | Controlled worker wrote via real PATCH when ungated; candidate commit gate refused after stop | Cancelling/hiding UI is not a commit fence. This models a worker, not all actual job lifecycles |
| Does copying a DB file capture current committed content? | Bare DB copy read A; SQLite backup read B held in WAL | A healthy-looking DB file can be old; backup captures committed DB state, not the entire study |
| Is a completion marker enough? | Across 24 four-file delivery orders, marker-only rule had 36 false-ready steps. Candidate rejected all 72 mixed steps and accepted 24 final B states | Within the synthetic new-manifest contract. Bristlenose does not currently publish that contract |
| Can SQLite integrity detect mixed study generations? | Integrity check returned `ok` while the bundle was mixed | DB integrity is not cross-file/generation coherence |
| Can media change during reading? | Actual Range route returned combined `AAAABBBB` across replacement; serving an independent pinned local file returned `AAAAAAAA` | Demonstrates source-byte pinning need. Not video decoding or a File Provider test |
| Can old authority be reused after invalidation in one instance? | Experimental gate rejected a grant after mutating authority in the same object | This was not a real restart. The adversarial follow-up below reproduces acceptance after constructing a fresh instance |

## Measurement

10,000 synthetic quote rows; SQLite backup output 1,314,816 bytes.
Current-guard run: **2.63 ms median**, 3.51 ms max,
7 local backup samples. Baseline median 3.16 ms.
All samples are in raw JSON; this is not a statistically supported comparison
between checkouts and excludes assets, media, concurrent writers and cloud I/O.
It suggests small DB capture itself is inexpensive on this Mac; it says nothing
about the cost of a complete coherent study snapshot.

## An assumption the POC disproved in itself

Initial behavioural checks: **1 failed, 6 passed**. The first candidate used
content generation + authority instance. Locking and reopening the *same*
generation made an old intent valid again. The test invoked the real PATCH and
observed the unwanted edit. Added an access-transition epoch, then reran the
negative controls and positive fresh-intent case. Final checks: **8 passed**.
No production read-only code was changed.

## Instrumentation limits

Python filesystem audit events + SQL cursor events + final hashes and actual
DB/HTTP contents are complementary. SQLite's C-level file writes are not all
visible to Python auditing. No complete syscall or writer census is claimed.
The two source checkouts and production diff/untracked-source hashes are recorded
in the reports, rather than pretending dirty main is identical to its HEAD.

Raw reports/traces: `out/head/report.md`, `out/head/report.json`,
`out/current-guard/report.md`, `out/current-guard/report.json` (gitignored,
regenerable). The explicit replay file is tracked and can be edited/repeated.

## Decision this supports

Continue the feasibility spike, not the full UI implementation. First integrate
local snapshot bootstrap and a source-write refusing policy with a real synthetic
serve/importer lifespan and representative lazy reads, then trace the actual
writers. The POC establishes useful counterexamples and a validation mechanism;
it **does not yet prove coherent production publication, completed-legacy
bootstrap or usable automatic re-entry**. Those remain the architecture gates.
No finding from usual-suspects is marked resolved by these prototype results.


## Adversarial follow-up — 27 Oct 2026

`adversarial.py`, `test_adversarial.py` and `live_providers.py` extend the spike.
The candidate gate/manifest are deliberately unchanged: these are executable
counterexamples, not fixes or production safety tests. **14 checks pass** across
both test files: green includes successful reproduction of unsafe behaviour.
Explicit Ruff check of the three new files passes. No production/native tests
or independent review claimed for this follow-up.

| Attack | Observed limit | Consequence for the next prototype |
| --- | --- | --- |
| Construct fresh gate, replay previous gate's grant | Accepted; real PATCH wrote `OLD INTENT AFTER RESTART` | A process/authority incarnation must not restart at the same constants. The earlier same-object authority test overstated restart coverage; corrected above |
| Inject an exception after first write | First file survives, gate remains editable | The mutex is neither rollback nor an error latch. Specify transaction boundaries and failure handling before claiming atomicity |
| Stop from inside admitted callback | Child entered callback and timed out after 2 s; child killed/reaped | Non-reentrant mutex deadlocks. Lock/drain coordination and callback contracts need proof |
| Stop parent, start independent writer process | Child gate still writes | Python mutex has no cross-process authority. No CLI/native fencing proof |
| Hash-valid bytes that are not SQLite | Validator accepts; real SQLite rejects | Validate database/schema and bundle semantics as well as hashes |
| Replay valid older generation | Accepted | Completeness does not establish freshness, causal order or permission to edit |
| 283 manifest truncations | All refused | Useful negative control, within this small format only |
| Right filenames in a list rather than mapping | Unhandled AttributeError | Malformed metadata must produce a locked/unavailable result, not crash the observer |
| Generation is a list | Accepted | Strict metadata schema still missing |
| Seed 179, 10,000 A/B/C file deliveries with distinct DB/transcript/media bytes | 384 complete candidates accepted; 73 accepted generation regressions | Hash validation rejects mixtures in this schedule but permits rollback. A/B/C ordering is harness ground truth, not a proposed production ordering algorithm |

The ENOSPC-style failure is injected explicitly; it does not fill a disk. The
cross-process witness writes a synthetic file, not a product API bypass test.
The deadlock witness runs only in a bounded owned subprocess. These limitations
matter: the spike establishes what this primitive cannot promise, not a census
of every Bristlenose production failure.

### Actual cloud-volume observations

Created **only new synthetic folders** on the actual iCloud, Dropbox and OneDrive
paths, with ownership markers. Initial run `Bristlenose-POC-20261027-75b700d9`;
extended crash/observation run `Bristlenose-POC-20261027-6ef01348`. Both are retained
for inspection, roughly tens of kilobytes each. No existing study was touched,
no sync settings changed, no real participant data or paid analysis used.

Extended roots:

- `/Users/cassio/Library/Mobile Documents/com~apple~CloudDocs/Bristlenose-POC-20261027-6ef01348`
- `/Users/cassio/Library/CloudStorage/Dropbox/Bristlenose-POC-20261027-6ef01348`
- `/Users/cassio/Library/CloudStorage/OneDrive-Personal/Bristlenose-POC-20261027-6ef01348`
- Local control: `/private/tmp/Bristlenose-POC-20261027-6ef01348`

| Real filesystem operation | iCloud | Dropbox | OneDrive | Local control |
| --- | --- | --- | --- | --- |
| Raw DB-only copy after committed WAL update | Stale A | Stale A | Stale A | Stale A |
| SQLite backup of same live DB | Current B | Current B | Current B | Current B |
| Open copied DB+WAL with `mode=ro` | Creates `-shm` | Creates `-shm` | Creates `-shm` | Creates `-shm` |
| Kill child after uncommitted update | Committed value retained, integrity OK | Same | Same | Same |
| Separate reads across file replacement | Mixed A/B | Mixed A/B | Mixed A/B | Mixed A/B |
| Held descriptor versus new path open | Old B / new C | Same | Same | Same |
| 200 atomic replacements / immediate readback | No anomaly | No anomaly | No anomaly | No anomaly |
| 15 delayed canary samples over ~33 s | No anomaly | No anomaly | No anomaly | No anomaly |

The SQLite shared-memory file appeared even though SQL access was read-only.
This strengthens the requirement to browse an independent local copy rather
than assuming SQLite's read-only URI means zero writes to a synced original.

These are **one-machine operations on live FileProvider paths**. Replacement and
crash events were injected locally by us. No spontaneous remote conflict,
download eviction, upload completion, offline handover or two-device sync was
observed/proven. A short quiet observation is not evidence of cloud safety;
provider behaviour matched the local control during this run.

Raw results: `out/adversarial/report.json`, initial `provider-runs.json`, and
`out/adversarial/Bristlenose-POC-20261027-6ef01348/provider-runs.json` plus individual
provider JSONs. Outputs are gitignored. `live_providers.py` is rerunnable and
creates fresh folders; it refuses to reuse a filesystem probe destination and
bounds each worker and watched read in a subprocess. It intentionally leaves
its owned folders, without cleanup traversals over provider roots.

### Next engineering boundary

Do not build the native UI around this primitive yet. First replace its assumed
authority with a non-repeating incarnation, strict fail-closed snapshot admission,
a coherent generation/freshness contract and transactional writer fencing. Then
prove real serve/importer bootstrap against a private local snapshot while the
original changes. Cross-process authority, legacy bootstrap, production publication
and usable re-entry remain open; none of the 13 review findings is resolved here.

## Pinned importer/server startup — 27 Oct 2026

The previously named next experiment is now implemented in `pinned_startup.py`,
with six integration witnesses in `test_pinned_startup.py`. This is real
`create_app`, `import_project`, DB migrations/reconciliation, event-watcher
lifespan, authenticated API requests and media Range serving. It is not merely
the earlier factory smoke test. No production code was changed.

Three wholly synthetic completed studies:

1. Legacy render-complete pipeline manifest, transcripts and quote intermediates,
   no events log, study marker or existing SQLite DB.
2. Existing imported SQLite DB, study identity and saved researcher quote edit;
   original available during snapshot startup.
3. Same existing-DB setup, but original path absent during snapshot startup.

The fixture is quiescent when copied in full to an independent temporary local
snapshot. No symlinks/hardlinks to originals are used. The warm DB's connection
is closed before copying; this experiment does not replace the WAL backup
requirement or establish coherent capture under a live writer.

Each worker installs a process-wide Python audit refusal for source filesystem
write attempts and **all SQLite connections to the source**. Outbound socket
connections are refused. SQLAlchemy cursor events and Python filesystem intents
are recorded with relative microsecond timestamps. A separate controller changes
source A into B, then renames the source away, while the server continues running.
The controller checks source-tree file hashes before/after each server phase and
shutdown; its own intentional changes are recorded separately. The real watcher
polls every 50 ms, with a 200 ms async interval in each request phase so it has
opportunity to react. Worker protocol reads and processes have timeouts.

### Observations

- Direct-control startup on the guarded original is refused on log setup. The
  original's bytes remain unchanged. This establishes that the guard is active,
  rather than inferring source safety from an unused path.
- All three snapshot startups/imports and watcher lifespans complete. Startup
  writes occur in the snapshot. Cold legacy import creates a usable database.
- Sessions, quotes, transcript, tapestry, people and report routes answer 200;
  media Range answers 206. Seven routes × three phases × three scenarios =
  **63 successful responses**. Response payloads stay identical across phases,
  including A quote/transcript text, meaningful session/tapestry data and
  `AAAAAAAA` media, while controller observations confirm source B bytes/text.
- The warm saved quote edit survives import in both source-availability cases.
- Exactly one Project row remains; stored project and recording paths are
  rewritten to the snapshot. Every SQLAlchemy-observed statement targets its DB.
- Source bytes remain unchanged by the server at all checkpoints, including
  shutdown. Open-for-write, SQLite, delete and rename canaries are each refused.
  No request-phase source-byte opens appear in the audit trace.
- **Important limit: the ordinary copy-identity heuristic still runs.** When the
  original is present at startup, importer `_remint_if_a_copy` reads its marker
  and gives the snapshot a new study ID. With the original absent, the snapshot
  retains the original ID. The private browse snapshot therefore needs an
  explicit identity contract; it cannot simply be passed off as an ordinary
  duplicated study. Do not disable normal duplicate-study protection globally.

The startup source-marker read is a remaining original dependency, even though
no original write occurs. Both outcomes are asserted as counterexamples, not
silently patched in the experiment. The current heuristic is reasonable for
actual duplicates; the private-snapshot role is new.

### What remains unproved

The audit policy is **not an OS sandbox**: native/raw syscalls, pre-opened file
descriptors and uninstrumented operations are outside its guarantee. SQLite C
writes are not complete Python filesystem events; rejecting source DB opens and
checking final hashes provide complementary evidence. SQL counts exclude direct
DBAPI statements not seen by SQLAlchemy's cursor event. Hashes describe file
bytes/existence, not every metadata change or transient write.

The source-absent phase is a controlled rename on this Mac, not a real volume
unmount, eviction or remote sync. Scene-strip decoding is switched off, screen
text explicitly off, and no paid jobs are launched. The background watcher runs;
media is synthetic bytes, not a decoded video. The HTML shell is a tiny test
index with the correct SPA root, not a rebuilt or visually tested frontend.
ASGI TestClient exercises actual lifespan/HTTP routing without binding a socket;
no signed native app or sandbox grant behaviour is proved. All data is synthetic
and temporary; these runs do not touch the retained provider-test folders.

There is no implemented user/API read-only mode, cross-process authority fence,
automatic re-entry or safe live-source publication here. The existing 13 review
findings remain open. **This narrows the bootstrap uncertainty:** these completed
fixtures can be imported and browsed from an independent local copy while the
original changes, and existing curation can survive. It does not certify arbitrary
legacy studies or tell us how to capture coherent files from a running producer.

Next: define private-snapshot identity and admission separately from ordinary
copying, then prove coherent capture against a concurrent producer and the actual
writer fence. Keep the earlier stale-authority/failure/deadlock counterexamples as
negative controls. Do not begin UI implementation on the strength of 200 responses.

Reproduction and raw traces: `out/pinned-startup/report.json`, per-scenario JSONs
and worker stderr (gitignored). The trace records actual importer completion and
watcher start/polls/stop; integration tests check meaningful content and curation,
not just HTTP status. One initial harness run failed because its synthetic
QuoteEdit incorrectly supplied `project_id`; corrected to the real quote-keyed
model before collecting the results. No product change was needed for that.

Self-review correction: the expanded combined run initially reported 19 passed,
1 failed because the test expected raw quote text in tapestry for the warm DB.
Tapestry correctly applies the retained researcher edit. The assertion now checks
that edited A text in the warm cases and raw A in the cold case; this was a test
expectation error, not a product change. The same baseline-versus-B/absent
response-equality assertion remains in place.

Final verification: all six pinned-startup integration checks pass after the tapestry assertion correction (15.97 s); the earlier 14 POC/adversarial checks also passed in their last standalone combined run. Expanded combined run before that correction: 19 passed, one test-expectation failure. New script/tests Ruff clean; self-reviewed, no independent reviewer or production/native suite.

## Research follow-up

See RESEARCH.md (27 Oct) for primary-source review of snapshot/manifest publication,
Git-style parent links, Apple's native file coordination and provider status, and
SQLite/cloud-drive hazards. Proposed direction: immutable published revisions plus
a private active DB, rather than checking and continuing to edit a live synced DB.
This is an unimplemented proposal, not an approved expansion of v1 or closure of
review findings. It supersedes any implication that hashes plus a quiet interval
alone make unlocking a live synced DB safe.

## One-person handover iteration — 27 Oct

Owner explicitly narrowed v1 to one human moving between Macs, with no fresh
work on the previous Mac after handover. HANDOVER.md records the new bounded
experiment and native provider observations. 24 home→office delivery orders
preserve existing home curation and office edits; 24 office→home orders preserve
returned office curation. Pending newer completion cannot be cleared by an older
record. A completely unseen newer version after local edits still requires a
protected pause, not silent replacement/merge. A control editing the synced DB
loses its saved edit after a deliberately injected delayed replacement, even
without new home activity. This is not a reproduced provider overwrite claim.

Foundation coordinated reads/status queries succeeded on all three actual
provider folders. Fresh local files reported current before uploaded; observed
upload transitions differ, not a benchmark. Native metadata is not yet integrated
into the handover policy. No multi-user/cloud-service/history-store implementation
or production behaviour change. All-writer quiescence, durable restart/identity,
unseen-newer UX and signed/two-device tests remain open.

Final verification for this iteration: all four POC test modules together passed
**28 checks in 23.11 seconds**; the new handover module contributes eight. New
Python script/tests explicit Ruff clean; git diff whitespace check clean. Native
Foundation probes compiled and ran on this Mac; no native app/UI suite or
independent reviewer was run. Both forward and return reports regenerated from
the final harness. No production code changed; no commit/push/release.

## Package-1 foundation implementation — 27 Oct 2026

Real, opt-in source modules now live in this spike:
`bristlenose/study_checkpoint.py`, `bristlenose/study_checkpoint_state.py` and
`tests/test_study_checkpoint.py`. They are not wired into any lifecycle, importer,
API or UI. See main's docs/design-study-read-only-writers.md for the located writer
matrix and the actual producer-boundary stop gate. No cloud-status integration.

Implemented: strict UUID/schema/path/size/hash records; SQLite backup including
committed WAL and saved curation; new payload directory per checkpoint; local
atomic record replacement with predecessor checks; bounded file reads reusing
existing materialisation budgets; validation of copied bytes, DB structure,
foreign keys and study identity; safe staging and no workspace overwrite;
transactional private announcement memory across restart/independent callers.

A valid announcement is remembered before its payload needs to be present. Later
old records cannot erase it. A newer announcement learned during a copy also
refuses stale completion. These are copied-version integrity facts, not edit
permissions or global freshness. A record's path inventory remains a caller
contract, not an automatically proven whole-study inventory. Source SQLite backup
may create/manage SHM: use it only at the producer's owned capture boundary,
never to open a foreign/protected original.

Checks: **112 passed, no warnings, 35.96 s**: 48 new checkpoint cases, 36 existing
read-policy/WAL cases, 28 earlier POC cases. New actual receiver tested all 24 file
arrival orders, plus real HTTP edit capture, independent-process state, invalid
DBs/metadata, path/symlink refusal, stale announcements, changing heads, capture/
rename/uncertain-ack faults, existing-workspace preservation and timeouts. Configured
mypy passes for both new source modules; Ruff passes for all four touched Python
files. Full project/native UI suites and independent review were not run.

Self-review fixed a Python-3.11-only SQLite serialize call (now backup via owned
private scratch, compatible with the 3.10 API) and explicitly closed SQLite
connections. One connection-closure test initially failed because thread-affinity
checking masked closure; fixed the instrumentation. The first expanded run passed
112 with a delayed warning from an existing cloud-materialisation test double:
its 30-second fake open lacked read(). The double now uses a released event and
ends cleanly; production fs.py is unchanged. Final expanded run has no warning.

Capture failure before final publication removes only that capture's UUID tree.
If final replacement may have succeeded before its acknowledgement failed, retain
that payload so a possibly committed record is never left dangling. Old generations
are not garbage-collected here; real retention is a separate required integration
policy. File fsync + local atomic rename is not a multi-file/cloud transaction or
a tested power-loss guarantee. The predecessor check is not CAS between producers.

**Package 1 is not complete:** inventory found startup/import, GET codebook
seeding, DB→YAML write-through, registry saves and background jobs outside the run
completion lock. Hooking publication to run_completed would certify an unproved
boundary. Next: implement/prove the smallest shared producer boundary, required
file semantic inventory and predecessor carry across --clean, before enabling
publication. Actual legacy bootstrap, active-workspace/epoch restart, original
identity, every writer and new UI remain gated. None of the prior 13 findings is
closed. Private working storage is still a pilot, not an approved migration.

Verification summary and source hashes: ignored `out/package-1/verification.json`.
Writer navigation aid: ignored `writer-candidates.json` (262 calls, 42/116 files;
not a complete writer/syscall census). No paid model calls, real studies or new
provider probes. Changes are uncommitted, not pushed/released. Codex self-review.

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


## Quiet live fence: preserve saved local curation — 27 October

The initial immutable fallback can predate saved local edits. `capture_fenced_report`
now creates one additional private read generation after the actual live owner
has fenced admission and proved there are no active jobs. The proof is committed
under the producer transaction and retained only in that live actor's memory.
A busy, failed, retired, uncertain or unfinished producer cannot acquire this
permission; a job finishing later cannot upgrade an unproven fence. This grants
browsing only, never editing, adoption, remote publication or merge authority.

Capture reuses the complete publication inventory, finished-run checks, SQLite
backup and hash validation. It never changes the source head, confirmed cursor,
staged base, working edits or initial fallback. The immutable reader can explicitly
select this local generation and reports its actual checkpoint in the response
header. An incomplete capture is preserved and refuses automatic retry/repair.
This remains an explicit internal operation: no automatic reader switch or UI.

Verification:205 focused workspace/producer/checkpoint/history tests passed in
40.69s. Final strengthened fault tests:2 passed in1.80s. These inject included-file
mutation during capture and failure after payload rename before the final marker;
source, initial fallback and real saved quote edits survive, and retry refuses.
SQLite backup may create normal empty WAL/SHM sidecars; tests compare logical
backup bytes and saved SQL data as well as other files. Ruff and five-module mypy
pass. Usual-suspects code/failure/security/fresh-eyes and test/performance lenses
found no new production defect. Review requested the two fault proofs; both are
now covered. Feature-wide findings1–13 remain open. No new full-suite run here;
the earlier retained-reader full-suite result and its limits remain recorded.

Storage: one local read generation adds at most512MiB of retained payload under
the existing bound. Working+initial+local payloads can total about1.5GiB, excluding
control, publication history and transient capture/validation buffers. Copying,
validation and slow-storage placement remain activation concerns. No new cloud
provider APIs, paid runs, native UI or two-Mac validation were used.

Next: dirty/draft-safe incoming adoption, all-lens/media/current-policy capability
work, runtime handover, frontend/native status and enforced controls, and re-entry.
This slice does not clear those gates or activate the feature by default.


## Saved-work comparison before handover — 28 October

The no-edit real factory/lifespan probe (`/tmp/bn-handover-baseline-probe.log`)
proved that binary DB comparison is insufficient: startup changes projects'
input/output paths and imported_at, quotes' last_imported_at and screen_clusters'
last_imported_at. It changed no researcher input in that fixture, yet SQLite
backup bytes differed. The permanent restart tests reproduce that behaviour;
the temporary diagnostic dump is synthetic and is not a production log format.

`study_workspace_changes.compare_local_report` now compares two validated immutable
private generations against the original durable staged baseline. It compares all
required non-DB file paths/kinds/sizes/hashes, SQLite schema objects, application_id
and user_version, and all rows/columns in every table. Only relocated project
input/output paths and the explicit projects/quotes/screen_clusters/theme_groups
import timestamps are omitted. Created timestamps, privacy, identities and unknown
future tables/columns remain included. SQL rows are streamed in deterministic
binary column order; SQLite may still sort the full projected table. Validation,
errors and engine cleanup remain fail-closed; an error never means unchanged.

This is SAVED-WORK EVIDENCE, not adoption or editing permission. It cannot know
about unsent drafts, stop an old browser, prove a new source current, or switch a
runtime. It never resets the baseline on restart and never modifies source or
working files. Already-published local edits remain conservatively changed against
the original base pending a separately proved acknowledged-baseline policy. No
client, default launcher or native app calls it yet.

Verification:211 workspace/producer/checkpoint/history regressions pass in41.86s
before the final five test additions; final11 comparator cases pass in4.68s.
Cases include actual startup+clean restart, saved quote edits across restart,
privacy, created_at, transcript changes, changed schema, and same-schema unfamiliar
BLOB row update/delete/insert plus required-file insertion/deletion. Private/source
byte preservation is asserted. Ruff and one-module mypy pass. Usual-suspects
code/failure/security/fresh-eyes/test/performance reviews find no new production
bug; requested test strengthening is now covered. Prior feature-wide findings1–13
remain open. Full suite is not rerun for this unactivated module. Comparing full
snapshots and sorting tables has no realistic slow-storage measurement yet; that
remains an activation concern, with no default activation or editing grant.

Next handover work still requires draft retention/client generation identity,
validated incoming source/lineage, safe runtime switch and old-request invalidation.
All-lens/media/current-policy/native status and enforced controls remain open.


## Fixed report-document generation — 28 October

Explicit workspace writer apps now inject their actor generation into the report
HTML. The shared frontend API module captures it once for that document; delayed
callbacks cannot acquire a replacement server's generation from mutable global
state. Normal API requests carry a header; browser-managed report/CSV/XLSX/FigJam
download links carry the same fixed value as `bn_generation`. Settings' direct
Pipeline fetch and standalone experimental chat/codebook pages also carry it.

The inner producer middleware requires exactly one current value in each supplied
header/query channel, rejects missing/stale/duplicate/conflicting values before
producer admission, and retains existing outer Host/auth handling. Only exact
GET/HEAD /api/health is exempt, preserving unauthenticated discovery/embedded
readiness. No blanket GET exemption: lazy writers/download generators still need
context. Ordinary source apps and retained reader apps do not enable this pilot
guard; exports without workspace context retain their existing URL contract.

Tests cover actual owned clean restart with the same localhost credential:
previous-document PATCH/GET refuse, saved edits survive, current edits work, and
actual CSV download accepts current URL context and refuses stale, duplicated or
conflicting context. The real dynamic-socket runner now obtains context from its
served HTML rather than knowing a private actor out of band. Frontend tests keep
an old callback/module after a replacement module loads and verify old request
headers AND old navigation URLs retain old identity. This protects request
admission, not late response application, drafts, asset versioning or adoption.

Verification:168 workspace/producer/chat tests pass in45.60s;153 ordinary serving,
auth/Host/export/FigJam tests pass in17.22s. Full frontend:206files,3705passed,
2expectedfail in21.45s. Served+export production builds pass; existing export
large-chunk warning remains. Bundle gate unchanged:207,921bytes of222,000,
14,079bytes headroom. Four-module mypy and Ruff pass; frontend lint passes with
52warnings/0errors (existing allowed ceiling69). Initial frontend invocation had
no installed worktree dependencies; reused main's installed packages temporarily,
without package/lockfile change. Initial Python regression used a nonexistent
filename and ran no tests; corrected command produced the results above.

Usual-suspects code/failure/security/fresh-eyes and testing review found one new
compatibility defect (Finding37): unadapted fresh download/direct-fetch callers.
Caller inventory and generation-bound navigation fixed it; both lanes rechecked.
No new bypass found. Prior feature-wide findings1–13 remain open. Native direct
HTTP clients, unsupported workspace dev/reload surfaces, response/asset generation,
unsent draft recovery, all-lens policy, runtime switch and re-entry remain gates.
There is no automatic adoption, unlock, native/default activation or release here.


## Private draft recovery journal — 28 October

Tracing the real editor found that active EditableText typing lives only in the
DOM, while QuotesContext can roll back a failed save after the editor closes.
`study_workspace_drafts.py` now supplies the bounded private storage prerequisite;
**no HTTP/frontend editor calls it yet**, so typing-through-lock, draft focus,
UI recovery and safe handover are explicitly NOT delivered by this slice.

RecoveryDraft binds opaque document ID, actor generation, field, original text,
new text and revision. A put requires the exact prior revision; exact retries of
an active revision are idempotent. A save/discard acknowledgement removes only
that exact revision. Metadata-only cleared receipts prevent late initial requests
from resurrecting acknowledged/discarded text. A subsequent edit must advance
from that receipt; future clients must retain its predecessor or use a fresh
document ID on reload. read() returns active drafts only, never replay commands.
Nothing here proves a report save or grants editing/adoption authority.

Storage is intentionally beside the registered private workspace's saved working
copy, outside source/report/publication inventory, not in global browser storage.
It shares that workspace's retention lifecycle; no automatic expiry, cloud copy,
logging of participant text or report replay. Explicit limits:128active drafts,
4096document/field keys including cleared receipts,1MiB total encoded journal,
65536characters per original/new text. The byte limit also bounds Unicode payloads.
Full/invalid/ambiguous storage refuses rather than evicts unsaved work. Receipts
retain IDs/revisions only, not original/text. Validation diagnostics hide inputs.

A stable local nonblocking file lock serializes cooperating instances. Atomic
private replacement preserves existing recovery data on failure. Initialization
writes an empty valid journal, then an atomic started marker, then first payload:
failures at any first-write step can retry buffered text; an initialized missing
journal refuses instead of appearing empty. Corrupt/duplicate-key/wrong-generation,
symlink/shared-file state refuses. No PID, age or remote timing clears this state.
This proves process restart handling, not sudden power-loss durability or an
unbuilt UI recovery/cleanup policy. The API has no default/native activation.

Verification:211workspace/producer/checkpoint regressions pass in45.71s before
final initialization refinements;13 final journal cases pass in3.79s. Tests cover
separate-interpreter read, exact uncertain-replace retry, new typing vs old ack,
cleared-draft resurrection, metadata-only clear, all3first-initialization failure
windows, byte/count caps, busy lock, corrupt/missing data and symlink/hardlink
refusal, plus unchanged report/source bytes. Final Ruff and one-module mypy pass.
No full suite/native/UI/two-Mac test is implied. Usual-suspects code/failure/
security/testing and fresh-eyes found38(stale resurrection) and39(first-write
retry failure); both fixes are tested. Existing feature findings1–13 remain open.

Next: wire active edits and actual save acknowledgements to this journal without
false Saved announcements; preserve failed drafts and focus; expose a truthful
pending-draft gate before refresh. Then complete response/runtime generation
handover, all-lens/policy coverage, native status/cartouche and safe re-entry.


## Recovery API through a report fence — 28 October

The explicit workspace writer app now mounts GET/PUT/DELETE /api/workspace/drafts,
backed solely by its registered private journal. Existing outer auth/Host checks
and fixed document-generation admission apply. Only this exact path and those
methods bypass report-producer admission, allowing recovery storage after a source
fence without changing the report. POST/unknown paths still refuse. This is not
an editing grant and no endpoint replays or applies text to a report.

Bodies are streamed with a1MiB cap, strict fields/canonical UUIDs, duplicate-key
refusal and input-hidden validation. PUT body actor must match the app's actor.
GET returns authenticated pending recovery drafts; DELETE is an exact-revision
acknowledgement/discard operation, not proof that a report save succeeded. Corrupt
state and CAS mismatches return stable refusal; storage errors return503 without
participant text/validation details. No normal-source app or retained-reader app
mounts this pilot route yet.

Actual journal work runs in a worker under workspace_control, checking retirement
inside the worker, not only before body read/scheduling. Normal clean close waits
for that controller; a late body or retained old app cannot change evidence after
retirement. Exceptional shutdown continues to retain active/unclean evidence;
complete cancellation/thread recovery there is not proved or claimed.

Verification:232workspace/producer/auth/Host regressions pass in50.49s before
final UUID/lifecycle changes;4final API cases pass in2.92s against final code.
They exercise actual source fencing while recovery PUT/GET/old-revision DELETE
work, report mutation refusal, wrong Host/auth/header/body generation, oversized/
duplicate/malformed IDs, corrupt journal preservation, retained old app and a
request body delayed across actual normal owner retirement. Protected source and
report data remain byte-identical. Existing private HTTP operational log appends
are explicitly excluded from report-data equality (initial test caught that log
change); no source-log write was excluded. Ruff and3modulemypy pass.

Review found40(malformed UUID escapes as500) and41(retired actor journal access);
canonical request validators and worker-side lifecycle serialization fix them.
Fresh-eyes independently observed retired app409. No default/native activation,
UI draft capture, response generation handling, reader handover or unlock is
claimed. Existing feature-wide findings1–13 remain open. Next wire real DOM edits,
serialized persistence/retry and exact confirmed-save acknowledgements, then
truthful recovery and pending-draft refresh gate in the agreed status framework.


## Keyed editor recovery capture and exact save intent — 28 October

The workspace frontend now captures keyed contenteditable quote text and section/
theme titles/descriptions into the authenticated private journal. Active bracket
crop changes and computed crop commits have explicit recovery callbacks. Actual
Escape/no-op cancellation calls exact revision disposal from the real editor,
including quote handlers that stop event propagation. Non-keyed name/codebook/
other editors are NOT yet covered; their existing Saved feedback is preserved.

`reportContext.ts` holds the fixed document generation without coupling recovery
back through its API caller. One scheduled worker per field keeps the in-flight/
uncertain attempt plus latest unsent text, coalescing intermediate keystrokes.
Requests abort after10s; uncertain PUTs retry the exact revision before advancing.
A1000input delayed-response test emits2PUTs, not1001. A browser beforeunload guard
warns while recovery work remains pending; this is not native-close, abrupt-kill
or unacknowledged-last-keystroke durability. Text acknowledged by the server is
covered by the existing process-restart journal tests.

A report save first freezes/persists recovery, then issues its actual PATCH.
Strict workspace edit receipts require status=ok and a valid unresolved list;
unreadable/malformed200 answers retain drafts instead of certifying success.
Programmatic undo/revert or older request text never overwrites newer live typing.
Separate immutable `field:save:UUID` journal records protect unconfirmed report-save
intents: cancelling later B cannot delete earlier pending A if A then fails.
Only confirmed report saves acknowledge their intent and exact matching input
revision. Failed recovery cleanup retains pending evidence without falsely
rolling back a confirmed report save. There is no automatic replay/merge.

Pending-save capacity128 and field-key length are checked before scheduling save
promises; refusal never evicts existing work or issues an unprotected report write.
Acknowledged RAM buffers discard their original/text. Server128active/4096key/1MiB
limits still apply, including intent receipts; receipt/failed-intent cleanup and
long-session capacity/retention remain activation gates, not hidden auto-deletion.
One text gesture adds private-journal round trips; slow-store/real-browser latency
is not established by unit tests. No global browser participant-data cache added.

For supported keyed inline text, Saved waits for the exact commit token propagated
through store/API and confirmed receipt. A delayed first A in A→B→A cannot announce
the later A. Untracked codebook-style editors keep their existing path. English
existing announcements are reused; no new project chrome/cartouche is enabled.

Verification:full frontend208files,3727passed+2expectedfail in21.74s before final
capacity-preflight ordering change; final38focused recovery/widget/crop proofs
pass in1.17s. Final served/export builds and bundle gate pass209,398/222,000bytes
(12,602headroom), gate unchanged. Full lint52warnings/0errors passes; final changed-file lint8warnings/0errors
passes after the last preflight reorder. Real React
cases cover no-op blur, quote Escape propagation, exact Saved tokens and unkeyed
feedback; active crop callback, uncertain timeout retry, refused/malformed save,
cleanup failure and A-pending/B-cancel/A-fails are explicit regressions. Build
caught test Array.at target mismatch; replaced with indexed access. No broad
Python rerun for this frontend-only slice; prior draft API/store receipts remain
scoped. No real-browser/native/all-lens handover run is claimed.

Usual-suspects code/failure/security/testing/UX-accessibility lenses, independent
fresh-eyes, composed interaction review and William completed. Composition found
the pending-A cancellation loss and capacity-path rejected promises; fixed and
rechecked. William found the mechanisms proportionate to demonstrated loss cases.
Feature-wide1–13 remain open. This delivers capture/storage for the named editors,
NOT recovery UI, reload discovery, retained-reader integration, native/default
activation, all operation controls, coherent runtime switch or safe re-entry.


## Access facts and stable no-edit import — 28 October

The owned workspace app now exposes GET /api/workspace/access behind existing
Host/auth/fixed-generation checks. Facts serialize with controller operations:
actual write admission is writable, checking (temporary producer pause), or fenced.
A healthy publication seal stays checking and can use its existing explicit
reopen API; a status read does not turn it into a permanent lock. Failed base/
origin/lifetime provenance and recorded source/publication uncertainty establish
actual sticky refusal before a lock is reported. This decision uses structured
flags, never the display reason string. The producer-unavailable reason collision
is covered by an actual-app regression. Journal corruption alone is recovery
unknown, never empty. No status response grants adoption or re-entry.

The working base, last acknowledged source checkpoint and merely announced
checkpoint/device name are separate fields. Working edits mean the base cannot
be called the currently displayed immutable report: immutable_displayed_checkpoint
remains null for this writer app. report_requests_admitted is admission only, not
proof all lenses/media are available; after a source fence this writer refuses
report HTTP requests. A retained-reader/controller switch is still unbuilt.
recovery_pending=yes means retained recovery records exist, not proof every
record is unsaved (confirmed saves can leave cleanup evidence). No draft text
appears in this metadata response. No polling/native/popover consumer is wired.

A broad regression exposed real startup churn, not test flakiness: preserved DBs
showed cluster_quotes.assigned_at changing across00:54:50→51 on no-edit reopen.
The importer deleted/recreated pipeline memberships, so dirty comparison correctly
saw a changed value. Fix3544d3b0c preserves unchanged cluster/theme join IDs and
timestamps while deleting obsolete pipeline links, respecting researcher placement
and stranded pins. ORM deletion avoids a giant SQL NOT IN parameter list. The
forced2001timestamp/ID regression covers both join kinds without clock luck;
existing curation movement/exclusivity tests remain in the full run. No additional
columns were ignored and no dirty-comparison gate weakened.

Verification:initial access-focused238passed/1dirty-nonefailure in48.45s remains
recorded red; first fix-focused218passed39.29s. Final full FREE Python suite:
9141passed,8skipped,133deselected,9xfailed,474warnings in735.20s. Full suite used
final functional source; only stale importer comment wording changed afterward.
Ruff and scoped3API-module mypy pass. Four-module local mypy reports a missing
PyYAML stub at an existing importer import; alternate main-interpreter invocation
reports68errors across23files, not a clean receipt. No dependencies/type policy
were changed to hide these. Configured project ratchet passes with43mypyerrors
against CI149ceiling. Source/host/auth, source-fence, origin corruption, unknown
recovery, reason collision and temporary seal semantics are covered. No paid
calls, cloud-provider experiments, native/app-store build or all-lens UI claim.

Code/failure/security/testing and independent fresh-eyes reviewed the status and
importer changes; composition and William rechecked.50reason collision,51origin/
base classification,52no-op membership churn are fixed; prior1–13 remain open.
Next reachable recovery UI/reload discovery and pending-draft refresh gate,
non-keyed editors/retention, response/runtime/all-lens/current-policy/native
integration and safe re-entry. Default activation remains OFF.


## Explicit fenced-reader runtime — 28 October implementation evidence

`server/fenced_reads.py:enable_fenced_reads` now installs an explicit, server-only
owned-reader transition. No CLI/default/native launcher calls it. Outer Host/auth
and the same fixed document-generation gate apply before snapshot preparation;
unsupported paths/mutations refuse without preparing a reader. Existing health
GET/HEAD discovery, access facts and private recovery controls remain on the parent.
The child retains the original credential, discovery nonce and HTML document context,
independent of later environment changes; it registers no second handshake cleanup.

One shared owned task prepares the selected immutable view and enters/exits the
child lifespan in the same task (including ContextVar cleanup). Quiet-live capture
preserves saved curation; busy or failed capture selects a validated initial view.
Corrupt fallback returns503. A failed reader is terminal for that actor. Request
cancellation cannot cancel shared preparation. A separate owned shutdown drain
waits through outer cancellation and marks aborted teardown conservatively; it
never grants a writable successor. Abrupt process/loop death remains unproved.

Access facts distinguish selected reader checkpoint/status from a checkpoint
actually displayed by a browser (still unknown). Epoch0/1 labels describe dispatch;
a regression deliberately lets an old epoch0 response finish after the epoch1
reader is ready. Browser rejection of that late response remains mandatory.
No source adoption, re-entry, automatic observation, recovery UI, all-lens/media
policy or native activation is implied.

Final targeted runtime proofs:11passed/123deselected in4.16s
(`/tmp/bn-fenced-runtime-final-owned-proof.log`). Five changed server modules pass
focused mypy; Ruff passes those modules plus the workspace tests. Code and fresh
review rechecked the shutdown cancellation correction. One implementation finding
(53), so compose/William are omitted under the usual-suspects small-change rule.
Full Python run is separately recorded below when complete; it began before the
last failed-child reuse guard and its additional targeted test.


Runtime broad verification receipt — 28 October: full FREE Python suite
9,151 passed, 8 skipped, 133 deselected, 9 xfailed, 474 warnings in 717.79s
(`/tmp/bn-fenced-runtime-full.log`, session49882). It started before the final
failed-child reuse guard and its additional during-lifetime test. Final targeted
runtime source: 11 passed, 123 deselected in 4.16s. Five-module focused mypy and
Ruff for changed server modules/workspace tests pass; git diff --check passes.
No paid calls, provider-folder experiment, native build or browser activation.


### Local latency probe and health identity correction — 28 October

The first timing attempt uncovered an actual regression in `ed512920c`: health
still returned200, but its lazy project-key decoration opened a ProducerSession
without admission, logged `producer_unadmitted` and returned a null key. Do not
count status200 as discovery-contract proof. Explicit workspace startup now primes
the existing canonical key under its admitted identity binding. Health uses that
per-app cache after a fence; failed startup decoration stays explicitly unknown,
with no later unadmitted database retry. Ordinary health's lazy behavior is unchanged.
Regression tests trap and COUNT database calls, including the unavailable-key case
(the helper catches exceptions, so a raising trap alone was not sufficient proof).
Discovery nonce stays stable; health never prepares a retained view.

`experiments/study-access-poc/runtime_latency.py` is a disposable, local-only timing
harness, bounded to10,000 synthetic quotes. It measures the first fenced core GET,
concurrent health/access requests, then a warm GET. It deliberately has no provider
folder activity or LLM invocation. It does NOT instrument source-write absence:
that proof belongs to the separate actual-runtime regression with byte comparisons.
Original experiment failed its response-shape assertion after revealing the health
log; that red log is `/tmp/bn-runtime-measure.log`, not a successful timing receipt.

One fixed-source run (single sample per size, warm filesystem, this machine):

| Synthetic quotes | DB bytes | First fenced GET | Concurrent health | Concurrent access | Warm GET |
| --- | ---: | ---: | ---: | ---: | ---: |
|100|352,256|178.64ms|41.90ms|163.36ms|7.58ms|
|10,000|6,979,584|754.90ms|42.73ms|310.61ms|407.46ms|

The large response was8,285,902bytes. This is a stress case, not a real-study
benchmark or cloud guarantee. Access facts serialize behind preparation's short
coordination ownership; health avoids that database/lock path. Real large caches,
cold/network-backed filesystem behavior, report size limits and native rendering
remain unmeasured. Don't infer a latency budget from these samples. Final harness
also smoke-runs100quotes after retention/format cleanup; exact receipts in `/tmp`.

Reproduce from repository root with the worktree environment:
`.venv/bin/python experiments/study-access-poc/runtime_latency.py --quotes 100 10000 --out /tmp/bn-runtime-latency.json`.

Health follow-up validation: shared server/auth/Host/MCP/Swift-contract tests
231passed in20.90s (before final negative-cache guard); final workspace runtime
13proofs cover that guard and zero-database-attempt assertions. Scoped Ruff and
two-module mypy pass. The earlier9,151full suite predates this health correction;
do not describe it as a full rerun of the final source.

The browser plan review also adds three mandatory requirements: guard at DATA
APPLICATION time (not only resolved helper delivery), explicitly choose a coherent
whole-document reload or report-root reset, and block any reload/reset while the
latest recovery text cannot be durably retained. Pending save receipts remain
separate from UI delivery. No auto-reload or transition UI is implemented here.


## Captured-buffer persistence barrier — 28 October

`reportDrafts.flushReportDrafts()` now waits for known recovery buffers and
independent pending-save intents, resampling changes that arrive during the wait.
It reuses serialized CAS/exact uncertain-revision retry; it does not replay report
writes, clear drafts, load other documents or reset the page. All selected attempts
settle before a failure is returned. Failure preserves RAM/journal evidence.
Returned immutable evidence contains document/field/revision identities, not
original/edited participant text. `isReportDraftFlushCurrent` rechecks at use time;
later typing or added/removed buffers invalidates it.

Independent review found a lost-DELETE-acknowledgement hole: a successful PUT is
not evidence that a revision remains in the journal after a later uncertain clear.
Track the clear target BEFORE sending DELETE. Pending/lost/malformed or ambiguous
current-revision clears invalidate existing evidence and refuse a new flush. Do
not resurrect the cleared revision. Conservative refusal remains until an actual
new capture/confirmed state supplies evidence; there is no reconciliation UI here.
The marker is revision-specific: an old exact clear cannot erase a newer revision.

A first attempted correction incorrectly reset the CAS predecessor to null and
changed the mock to drop revision history. Review caught the mismatch with the
real server: `WorkspaceDrafts.put` accepts a previous ACTIVE record OR a CLEARED
stamp as predecessor. Keep that revision after confirmed cleanup. The mock now
retains cleared versions and refuses resurrection, and a regression types B while
DeleteA is waiting, then requires B to name predecessorA. Existing Python journal
regression around test_study_workspace.py:1772 is the matching server contract.

Scope remains deliberately explicit: this does not scan the DOM for final input,
stop composition/untracked editors, inspect other documents/corrupt storage, provide
reload discovery/recovery UI, invalidate report-store data or grant reset/editing.
It proves acknowledged durability of KNOWN buffers at an instant, not whole-page
safety. Caller must capture/stop editors, handle unknown recovery and recheck at
application/reset time; no production reset path calls it yet. Beforeunload stays
conservative for pending work, including already durable recovery text.

Verification on final protocol-corrected source:27 focused recovery tests (919ms),
then3,737 frontend passes plus2 expected failures (208files,22.52s). Served/exported
TypeScript/Vite builds pass; changed-file eslint has no findings. Initial-download
budget209,425/222,000bytes passes. First root npm build invocation was invalid
(no root package), and an intermediate build caught unsupported Array.at in a test;
corrected invocation/array indexing passes. Intermediate green mock tests did not
prove the tombstone contract; only final corrected receipts support that claim.

Code/parsimony and independent fresh review applied. Findings55 (uncertain-clear
false evidence) and56 (introduced predecessor mismatch) are corrected/rechecked;
compose/William formal adjudication skipped for fewer than3 code-change findings.
Prior whole-feature1–13 remain open. No browser/native/default activation, cloud
provider work, paid model calls or safe re-entry claim.

The final composed regression also covers saveA waiting, type/cancelB, DeleteB
committing but losing its reply, then A succeeding and old DeleteA returningfalse.
An older ACK must neither overwrite nor clear B uncertainty. Set uncertainty only
for the current target; clear it only on a matching confirmed removal. The existing
capture API also refuses its same uncertain-cleared revision instead of returning
a stale PUT receipt. A genuinely new revision can advance from the retained stamp.
Final logs: `/tmp/bn-draft-flush-releaseproof-{full,build,lint,budget}.log`;
`/tmp/bn-draft-flush-final-recapture.log`. No test called this permission to reset.


28 October next-boundary static audit: implementation plan now records inspected
React text surfaces, unkeyed speaker/codebook/person/tag fields and transcript
selection-host exception.53syntacticmatches is not coverage proof; boolean/spread
props and legacy/native/standalone paths need separate audit. Next generic exact-
field recovery adapter precedes enrollment; no fake quote-key reuse/global disable
or auto-reload. This is planning evidence, not delivered UI/read-only coverage.


## Exact-field recovery write adapter — 28 October

`preserveFieldDraft<T>(field,text,write,saveToken)` now protects an exact enrolled
non-quote field and returns the real write callback's result. It shares the
existing private intent/CAS/acknowledgement worker with `preserveEditDrafts`;
quote/heading key mapping remains solely in the established quote wrapper.
Workspace calls without active captured original text refuse before the callback.
Ordinary documents keep the existing no-recovery path. Missing capture is never
replaced by guessing an original value from the proposed new text.

Tests cover exact speaker field identity (no invented `:text` suffix), typed result
and exact saved-event token, missing capture refusal, API validation failure with
retained live text/intent, later typing during a delayed save, and ordinary mode.
The worker still creates a separate pending-save intent before a real report write
and clears only exact confirmed revisions. This is an adapter, not UI enrollment:
a future callback MUST validate the actual API acknowledgement, not a resolved
optimistic dispatch/fire-and-forget operation. No caller currently uses it.

Further inspected enrollment boundary: SessionsTable.renameSlot draws an
optimistic name then calls `nameSpeaker`. That utility owns one serialized undo/
redo queue, rollback and PartlyWritten handling. Participant naming may write
`/people` THEN its session confirmation; moderator/observer uses a single slot
write. Merely wrapping a component callback would miss rollback when recovery
preflight refuses and could falsely clear recovery after a partial write. Put
recovery enrollment at the owned forward-write boundary, carry exact field/token
through the inline name commit, validate both actual acknowledgements and keep
undo/redo semantics. Picker new-person/role changes remain a separate operation
inventory; do not enroll them by inference from a text suffix or pretend this
adapter captures their local input.

Code/parsimony and fresh reviews rechecked the extraction and new adapter with
no findings. Formal compose/William skipped (zero new findings). This does not
satisfy editor capture/reset or any browser/native/default activation gate.
Verification receipt follows below; prior feature findings1–13 remain OPEN.

Exact-field adapter verification:32 focused recovery tests922ms, fullfrontend
3,742passed+2expectedfailures across208files22.37s. Final TypeScript served/export
builds pass, changed-file eslint clean, initial-download209,430/222,000bytes passes.
Logs `/tmp/bn-exactfield-{focused,full,build,lint,tsc,budget}.log`.
No Python source changed in this slice, no new Python/full-native/cloud/model test
claim. Temporary shared frontend dependency link removed before commit.


## Inline Sessions name recovery enrollment — 28 October

The inline Sessions name EditableText now has a session+slot exact field identity
and carries its commit token through renameSlot/nameSpeaker. Only this inline
text path enrolls; picker/native/new-person/role-choice entry without that token
keeps its prior path and is NOT covered by this work. No default lock activation.

Recovery protection lives at the owned forward-write boundary. Reserve a speaker
queue position synchronously, but invoke preserveFieldDraft immediately so its
immutable save intent exists BEFORE waiting for an unrelated speaker write.
A local prepared signal releases that reserved position after protection; refusing
preflight rejects/releases it, follows existing optimistic rollback/dropUndo and
reports failure. Observe prepared rejection immediately, even while a prior job
prevents its worker awaiting it. No detached rejection or reordered undo.

For enrolled forward writes `sendPutAcknowledged` requires explicit JSON
`status:"ok"` in addition to HTTP success. A10second AbortController covers request
and body parsing. Participant rename first reads people with the existing apiGet
10second timeout, then validates BOTH the people-map write and session-confirmation
write. Moderator/observer uses its existing single slot write. Partial participant
failure retains recovery and the established PartlyWritten undo semantics. Missing/
invalid/lost acknowledgement never emits Saved or clears recovery. Ordinary paths
keep prior behavior. This is not automatic retry/replay or a whole-operation10s
budget: each enrolled network step is bounded, and non-enrolled legacy paths still
need separate audit. Final active editor/composition reset handling remains unbuilt.

Independent review found/fixed:

-57 HIGH: protection inside speaker queue allowed prior-write wait, commitA,
  type/cancelB to erase A before its intent existed. Immediate intent reservation
  plus synchronous queue reservation protect text AND preserve undo order.
-58 MEDIUM: consuming an unbounded ACK body stalled the queue. Bound fetch/body;
  timeout preserves uncertain recovery and allows later explicit work.
-59 MEDIUM: prepared could reject before its queued await began. Immediate observer
  plus retained queued rejection handles blocked-prior/preflight-failure correctly.

Code/fresh recheck, independent compose check and formal William adjudication
complete. William:3real,0edge,0speculative, all fixes proportionate. Compose also
noted the inherited people-map prerequisite read; enrolled path now uses its
existing timeout, with a dedicated stalled-read regression and recheck.

Proofs include actual inline capture/token/Saved and Escape cancel, recovery
failure before API/rollback, invalid200ACK retention, both participant requests,
partial second-write failure, prior-job wait plus commitA/type/cancelB, immediate
undo during preflight, stalled ACK body then next name, failed preflight while
prior job blocks, and stalled people read then next name. These are jsdom/mocked
HTTP integration proofs, not native/WebKit or real-server transport verification.
Existing Python name routes return the validated status contract (routes/data.py).

Initial6integration cases passed; review-expanded run180pass/1canceltestfailure
was red because the mock reset its journal while reusing this document's s1
cleared predecessor. Isolate UI session IDs consistently, preserving mock tombstone
semantics. Initial TypeScript caught numeric projectId in test; corrected to the
existing string prop. Neither red receipt is final coverage.

Final focused183tests across5files4.47s; full/build/budget receipt follows below.
Prior whole-feature1–13 OPEN. Codebook/person-picker text, final DOM/composition
snapshot, recovery discovery/UI/retention, coherent browser reset, all-lens/media/
current-policy/native activation, automatic observation and coherent re-entry
remain gates. This does not complete the read-only feature.

Inline Sessions enrollment final receipt:3,754frontendpassed+2expectedfailures,
209files22.60s (`/tmp/bn-speaker-final-full.log`).183focusedpassed4.47s
(`/tmp/bn-speaker-final3-focused.log`). Final TypeScript served/exported builds
pass453/418ms Vite stages; changed-file eslint clean. Initial-download209,541/
222,000bytes passes. Logs `/tmp/bn-speaker-final-{build,lint2}.log` and
`/tmp/bn-speaker-budget.log`. No Python/native/provider/paid-model test claim.
Temporary dependency link removed before commit; no push/merge/release.


## Codebook inline text recovery — 28 October

The shared CodebookAuthoring components now enroll existing tag-name, group-name
and group-subtitle editors with exact field identities and commit tokens. Fields
are defined once in utils/codebookRecovery.ts and used by rendering and the owned
useCodebookAuthoring mutation handler. There is no codebook undo/write queue to
reuse; protection reserves its immutable intent immediately around the actual API
call. New-code TagInput text, merge/move/create/delete controls and picker/native
text are not enrolled by this change. No new UI surface or lock activation.

Group/tag update APIs can explicitly require bounded JSON statusok acknowledgements.
They reuse sendWrite's existing10s request/body deadline; strict status parsing
returns before the quote-curation unresolved-list parser, avoiding a second body
read. Named options separate acknowledgement validation from failure presentation.
Codebook errors stay owned by its existing hook: a real tag API409 retains the
name-clash dialog, while recovery storage/capacity/CAS409 is a save failure rather
than a duplicate name. Speaker acknowledgement behavior and legacy call paths stay
covered by regression tests. Group client-side name clashes retain existing UX.

A review found the rejected-empty tag branch had become a recovery no-op gap:
empty/whitespace commit closed the editor without API write or draft discard.
It now explicitly discards that exact field, matching the existing rejected-edit
semantics. Four real UI tests cover empty/whitespace crossed with Enter/blur;
valid failed edits continue retaining text and immutable intent. Empty subtitle
capture stores an empty original, never the translated placeholder.

Real component+hook+HTTP tests cover all3editors, explicit success receipts,
invalid200body retention, genuine tag409 versus recovery409, empty subtitle/cancel,
rejected-empty tag and stalled PATCH body. Invalid-ACK evidence waits for the
actual failure callback rather than merely observing a started request. These
are jsdom/mocked HTTP proofs, not native/WebKit or real-server browser behavior.
Code/fresh/parsimony reviews clean after finding60 fix; formal compose/William
skipped (fewer than3findings). Prior whole-feature1–13 remain OPEN.

Intermediate TypeScript rejected an overly broad vi.fn return type in the new
fixture; use Mock<()=>void>. Static lint caught a new missing callback dependency,
which is fixed. Changed-source lint now has only the existing render-time ref
warning in CodebookAuthoring; full warning ratchet is recorded with final receipt.
No compiler/lint assertion was disabled. No Python/native/paid/provider test claim.

### Transcript revisit test: observable state replaces timing guess

First broad codebook run:3,765passed,1failed,2expectedfailures across210files24.54s.
The failure was the unchanged TranscriptPage revisit assertion (1scroll vs2).
Its API module is entirely mocked, and its20ms sleep only followed read invocation,
not completion/render of session2. Original exact test passed in isolation114ms;
that does not erase the broad red result. The test now supplies actual session2
identity/number and waits for the visible Session2 label before navigating back.
It retains the exact two-scroll assertion. No production navigation code changed.
This strengthens the scenario's precondition instead of extending a sleep/timeout
or accepting one scroll. Focused7files191tests pass after this correction.

This is test hardening discovered during verification, not evidence that codebook
changes caused a production navigation bug. Keep its separate commit/provenance.
Final full/build/budget receipt follows; field capture, recovery discovery and
whole-page reset/re-entry gates remain open.

Codebook final receipt:3,766frontendpassed+2expectedfailures across210files24.46s
(`/tmp/bn-codebook-final-full.log`). Final focused191passed3.56s across7files.
Served/exported TypeScript/Vite builds pass600/523ms; configured lint passes with
52warnings/0errors, unchanged warning count. Initial-download209,646/222,000bytes
passes. Logs/tmp/bn-codebook-final-{full,build,full-lint,budget}.log. The original
broad red remains recorded; its timing cause is an inference, not a proven root
cause. The test's observable precondition is stronger without changing production
navigation. Source and test hardening use separate commits. No default activation,
provider experiment, paid call, Python/native/full-browser test or release claim.


## Browser person-picker recovery — 28 October

The Sessions picker and shared dashboard/transcript picker now enroll typed rename
and new-person names. Each opening receives a unique private field base carrying
session/slot context plus an openingUUID; rename and new-role inputs have distinct
fields. `ReportFieldCommit`/`captureFieldCommit` freeze accepted text synchronously
and forward its exact field/token through both real parents to the existing
protected speaker write queue. New-person text starts with an empty original;
rename records the displayed opening name. No action is replayed from recovery.

Unique opening identity prevents cancelling a new opening from clearing an earlier
failed submission for that same speaker. Explicit close/Escape/outside/badge/pencil
cancels only current-opening buffers, excluding submitted text awaiting actual ACK.
Role browsing and abandoning rename by Tab cancel the corresponding buffer. A real
Session→Paragraph scope change cancels name input; component/lens unmount alone is
NOT cancellation and retains known text. No effect cleanup silently deletes it.
Standalone/native pickers without an enrolled base keep existing behavior. Native
Swift picker typing is still uncovered and is an activation gate.

Reviewfinding62 HIGH: scope header invokes onScope even when its already-selected
Session option is clicked. Unconditional discard deleted the recovery record while
text stayed visible, so later unmount could lose it. Guard cancellation with an
actual scope change (`paragraph !== scope.paragraph`). The exact real-parent
regression types, clicks current Session, checks visible text+record, then unmounts
and checks retention. Fixed test passes; removing ONLY the guard makes it fail at
record-presence assertion. Source was restored after mutation, verified before
further tests. Logs/tmp/bn-picker-scope-{fixed,mutant}.log record the0/1exit results.

Coverage includes both actual parents, existing-name commit and new moderator
creation, correct originals, two-request participant ACKs, Escape/badge/outside/Tab,
role separation, actual scope change, scope no-op, unmount retention and failed-
submission/reopen cancellation. Initial19integration tests +193existing tests pass;
final focused205tests across6files4.53s. These are jsdom/mocked HTTP proofs, not
native/WebKit/real-server proof or a final DOM/composition-stop mechanism.

The openingUUID increases bounded journal-key use: existing128active/4096key and
byte/text limits still refuse rather than evict. Retention/reload discovery remains
required before activation; this slice adds no cleanup policy, reset authority or
native close/drain promise. TagInput/new-code/quote-tag text and final composition
capture, recovery UI, coherent browser/store reset, media/current policy and safe
re-entry remain gates. No global input disable, new UX words or default activation.

Code/parsimony and independent fresh review clean after62; formal compose/William
skipped (<3findings). Prior feature1–13 OPEN. Full/build/lint/budget receipt follows.

Browser picker final receipt:3,778frontendpassed+2expectedfailures across210files
22.74s (`/tmp/bn-picker-final-full.log`). Final focused205passed across6files
(`/tmp/bn-picker-final3-focused.log`); final served/exported TypeScript/Vite builds
pass536/435ms. Full configured lint52warnings/0errors passes; no new warning count.
Initial-download210,177/222,000bytes (34initial chunks) passes. First build caught
an unsupported test-only getByRole exact option; use an anchored name regex and
rerun final proofs/build instead of ignoring compiler. Logs/tmp/bn-picker-final-
{full,build}.log, picker-full-lint.log and picker-budget.log. No native/WebKit/
real-server/provider/paid-model verification claim. Dependency link removed before
commit. Default runtime/native activation, whole-page reset and re-entry stay OFF.


## 28 October — browser new-code and quote-tag recovery

TagInput now has an exact per-mount private recovery field in enrolled report
contexts. Raw typing and accepted suggestions are captured; submission freezes
accepted text and a separate save intent before actual API dispatch. Codebook
creation validates a bounded POST entity acknowledgement. Quote tags require a
valid status/unresolved receipt; partial or unreadable receipts retain recovery.
Both QuoteGroup and shared Screens/Discussion quote hosts forward ownership.
Explicit cancellation discards only its own field; unmount retains it.

Curation queues reserve ordering synchronously before recovery preflight and
also serialize acknowledged cleanup, so refused preflight or delayed cleanup
cannot release subsequent writes/undo early. No report-write replay. A selected
same-tag assignment still unanswered causes the new enrolled gesture to refuse
before changing any target, using existing save-refused copy and retaining text.
Confirmed duplicate no-ops can clear their own field.

Review found and fixed rapid Tab entry's existing ref-only key (state now
remounts immediately), stale delayed blur overwriting refocused typing (cancel
on focus/cleanup), and mixed-selection optimistic duplicate clearance (refuse
whole new gesture). The blur regression fails with focus cancellation removed.
New-code stalled-body test covers the 10-second POST timeout and retained text.
Fresh-eyes and independent composition review found no further concrete defect.
Final verification and commit identity are in the private pickup/review ledger.

This extends browser editor coverage only. Final DOM/composition capture,
recovery discovery/UI/retention, browser application-time response barrier and
coherent store reset, native integration, incoming adoption and safe re-entry
remain activation gates. Default runtime stays off; no native/provider/merge or
full-feature completion claim. No new source filesystem destination.


## 28 October — old-document report transport stop

`reportTransport.stopReportRequests()` is a sticky per-workspace-document latch.
Every utils/api fetch now checks it at actual dispatch. Work queued before stop
refuses afterward; no transient status can unlock the document. Private recovery
uses its separate bounded transport and may still persist/clear acknowledged
work. Health/control discovery outside utils/api is not globally intercepted.
There is deliberately no production caller or activation in this commit.

Review disproved a method-only stop: GET/signals/codebooks?elaborate=true starts
LLM/cache work and GET/codebook may create/migrate/link rows on a working server.
Hold ALL old-document helper requests rather than enumerate allegedly harmless
GETs. Retained-view browsing must belong to a fresh coherent document; this is a
transition prerequisite, not the steady-state read-only browser implementation.
The server remains the actual all-writer authority; external feedback/native/
other direct transports are not certified by a helper wrapper.

A refusal carries409 + stable report_transition_stopped reason. Plain409 meant
"duplicate code name" to existing handlers; actual hook tests now prove stopped
rename/create preserve raw+submitted intent without opening that dialog. Its
existing failure path requests refresh (onChanged); transition integration must
keep the known report visible rather than let refused refresh replace content.

Already dispatched requests are not aborted: an actual save ACK may still clear
only its protected private recovery. Conversely, an old GET result can resolve
after stop (explicit regression). Application-time response/store fencing is
still required. This does not stop DOM typing, composition, blur/layout cleanup,
native writes, or establish replacement/retention/re-entry permission. Next:
synchronous editor stop plus final DOM capture, unresolved composition refusal,
unknown-editor refusal, recovery discovery and coherent whole-document reset.

Verification:3,806 frontend passes+2expected failures/213files25.07s; served/export
builds, lint0errors51warnings,210,611/222,000byte initial34chunks. Then added an
explicit late-read limitation regression:14targeted pass (no source changes).
Fresh/code review, independent compose and William all checked final boundaries;
findings66–68 resolved by the transport design and reason. Earlier1–13 remain
OPEN; default activation OFF. Logs /tmp/bn-stop-{reviewed-*,final-targeted}.log.
Initial hook test incorrectly expected no onChanged on numeric refusal; source
already requests authoritative refresh, corrected test expects2. Not a product
regression or saved-success proof. No real browser/native/provider test claim.


## 28 October — final DOM editor stop and private persistence

`stopAndFlushReportEditors(root)` now composes the sticky report transport stop
with a terminal editor snapshot and existing private-journal flush. It captures
actual input/textarea/contenteditable values even without an input event. Scope
is document-wide to include portaled pickers; the report root must stay connected
and unchanged as an anchor. Known originals come from captured entries, focus/
beforeinput baselines, or explicit data-edit-original on enrolled TagInput/
PersonPicker inputs (including unfocused new-person fields). No original/key is
invented. Duplicate identities, unknown controls or missing baselines refuse.

Edit event interception and readOnly/contenteditable=false preserve native
selection/copy paths rather than making the report inert. Raw capture/discard
and new save preflight are sealed before DOM editability changes; stale timers
and cleanup cannot overwrite/erase final text. EditableText, TagInput and crop
helpers also refuse late commit/cancel/entry. Actual pre-stop API acknowledgements
can still clear only their own intent/revision. An ACK for A cannot erase final
DOM B; it invalidates earlier revision evidence, requiring a fresh flush.

Composition is tracked independently of DOM membership. Known provisional text
is persisted but active/just-ended or detached unfinished composition refuses
final proof. A zero-delay task after compositionend only settles that event's
input sequence; it is not an active-composition timeout or proof of browser IME
behavior. Live Safari/WebKit ordering remains an activation gate. Detached
unfinished composition may conservatively remain refused; no force-finish,
assumed cancellation or automatic unlock. Such text remains accessible/recoverable.

Evidence is current only while exact nodes/keys/values/editability/root/body and
private revisions remain current, with no new writable editor or composition.
Changed/detached/unknown DOM never grants replacement. A failed storage attempt
may retry its exact journal revision against the same frozen DOM; cached rejected
promises are not treated as permanent failure. Unknown DOM-only text also keeps
beforeunload guarded even with no journal entries (not a native-close proof).
Beforeunload cancellation itself is not proof that a browser displays a dialog.

Verification: final3,829frontend passes+2expectedfail/215files25.41s; builds pass;
lint0errors51warnings; initial211,768/222,000bytes34chunks.22new direct+actual
component proofs include DOM-only last text, input/textarea/contenteditable,
unknown/duplicate/missing original, active/end/orphan composition, known+unknown
portals, storage503retry, mutated/replaced DOM, copy/select events, old saveACK
versus newer final text, and real quote/heading/new-code/portaled-person editors.
The actual quote blur is scheduled BEFORE stop,170ms allowed to pass, then real
layout unmount must not commit. Removing final-discard guard or crop commit-stop
guard separately makes the corresponding regression fail (both restored).
Logs/tmp/bn-editor-{final-*,discard-mutant,cleanup-mutant}.log.

Fresh-eyes, repository-context code/silent-failure/UX/a11y/performance/Bach,
independent compose and proportion review rechecked final source. Orphan IME and
unknown-journal unload holes fixed (69–70). A reviewer briefly observed the
intentional temporary missing-guard mutant; recheck retracted it, not a separate
source defect. Baseline ref-to-state change avoids a new React render-ref warning.

No production caller/default activation, recovery discovery/UI/retention,
application-time old-response barrier, coherent replacement, all-lens/current-
policy/native integration or re-entry grant. Unknown search/feedback/other text
controls deliberately refuse until ownership/exemptions are audited. Copy event
proof is synthetic, not live clipboard or native accessibility certification.
Prior whole-feature1–13 remain OPEN. Existing stale-status and all-lens report
behavior must not be replaced by a main-content error surface on integration.


## 28 October — read-only recovery discovery across document restart

`reportRecovery.readReportRecovery()` reads exact private GET/workspace/drafts
with fixed document actor headers, no-store and redirect refusal. It remains
available after old report transport stops. It validates the complete200JSON
response before exposing any record:1MiB decompressed streaming UTF8 bound,
10-second fetch/body abort, canonical IDs,128records, exact fields, unique
(document_id,field), Python-compatible codepoint bounds and well-formed Unicode.
Outputs are frozen. Older document/generation records and separate same-text
buffer/save-intent records remain intact. No filtering, adoption, replay, delete,
report writes or automatic UI mounting. Empty is valid only after successful
complete validation; all failed/unavailable/malformed reads reject as unknown.

Fresh review found native JSON.parse discards duplicate members and could turn
{"drafts":[record],"drafts":[]} into apparent empty recovery. After native syntax
validation, a bounded nonrecursive lexical pass compares decoded object keys,
skips complete escaped strings and rejects duplicates/discarded invalid nested
objects. The contract only contains envelope + draft objects. The actual Python
JSONResponse cannot emit this fault; this is defensive client contract enforcement,
not a demonstrated backend serializer defect. Four raw duplicate regressions fail
when the guard call is removed; restored guard and quoted-key-like text test pass.
Errors do not include participant content. GET responses now carry no-store too.

`recoveryCoversReportFlush` proves exact document/generation/field/revision record
coverage only. It does NOT prove currentness, discovery UI visibility, lifecycle
ownership/retention, new report coherence or reload/re-entry permission. An old
read may immediately become stale; caller must separately recheck final editor
and private revision evidence at use. Cross-workspace/base adoption discovery is
not provided by this endpoint: it reads the current registered private workspace.

A shared tests/fixtures/workspace-recovery-contract.json pins real Python GET and
TypeScript parsing. The actual API reads its older-generation records through two
successive server actors, byte-identical journal and unchanged source. TS module/
document restart discovers retained text without importing it into active draft
state, and no replay/clear requests. This proves same-workspace restart discovery,
not real browser visibility, source-change adoption or native recovery UI.

Verification:44focused discovery tests;19Python draft/API/restart regressions;
Ruff clean; mypy workspace_drafts1file clean. Fullfrontend3,873pass+2expectedfail/
216files24.91s, both builds/lint0errors51warnings,211,768/222,000bytes34chunks.
Then a stricter two-toast-copy assertion passes its focused test; source unchanged.
First full run had all assertions pass but one unhandled React window teardown
error and is NOT a green receipt (/tmp/bn-recovery-final-full.log). Existing
codebook transition test used a detached real toast root;02e857cfe mocks only
that rendering boundary, keeps real refusal/copy selection, waits both handlers
inside act and asserts both messages. This avoids outstanding test UI work;
timing-specific root causation remains an inference, not an isolated repro.
Final green log /tmp/bn-recovery-reviewed-full.log; duplicate guard mutant log
/tmp/bn-recovery-duplicate-mutant.log. No paid/provider/native/browser runs.

Fresh/context security/silent-failure/perf/Bach/proportion and independent compose
reviews clean after fixes.71duplicate-wire validation and72test-lifecycle follow-up
resolved. Earlier whole-feature1–13 remain OPEN. Defaults OFF, no production
caller or new approved popover/copy. Recovery disclosure proposal remains visually
unverified; no alternate browser/mock rendering workaround was attempted.


## 28 October — fixed view binding and shared lens application boundary

Owned runtime SPA HTML now declares its actual app view: working epoch0/null,
or retained epoch1/checkpointUUID. Declaration happens at response time because
the explicit runtime attaches after HTML construction; a delayed parent answer
still declares0, never guesses its later child's state. Production and main HMR
SPA paths include context. Unowned standalone reader/prototype contexts remain
outside this browser contract. ReadSurface labels1/checkpoint; the outer runtime
replaces epoch labels rather than duplicating them. Real responses have one label
of each kind. Auth/fixed actor admission remains separate and authoritative.

`reportContext` copies/validates explicit metadata once. Absence is the legacy
opt-out; malformed presence is refusal, never an opt-out. Successful report GETs
must match the document's exact epoch/checkpoint before body parsing. An unread
mismatch is cancelled and stops old-document dispatch. Epoch1 non-GET report
requests refuse locally without stopping pinned browsing; this matches the core
server pilot contract, not proof that every GET is passive or every native write
is covered. Already-dispatched mutation ACKs retain their earned cleanup path.
Private control/recovery stays separate. No automatic reload or transition caller.

JSON/text/moderator bodies recheck after await. Moderator404 is semantic data
(null), so it explicitly validates view labels too; skipping all non-OK responses
would silently accept another view's "no question" (73). Stream callbacks check
at each actual item, including two frames in one chunk. `useLensRead` checks before
read and at application/error/retry boundaries; an already-resolved value cannot
reach its drawn lens after stop. Malformed initial context reaches the existing
first-read error path instead of silent loading (74, red→green regression).
Direct callbacks/stores outside this owner, prototypes, native messages and media
remain an explicit inventory/activation gate. This is not all-client certification.

Actual browser experiment: Chromium and WebKit render A in working documents.
An authenticated private edit saves B without changing the full original source
tree. After a synthetic source announcement/fence, both OLD documents still show
A. Manual reload creates retained documents; both render saved private B and
exactly match the same immutable checkpoint/epoch1. Original source tree remains
unchanged by retained browsing. No page exceptions/external browser requests;
reader prepared/closed/teardown receipts true. This tests real SPA/server paths,
not a mockup, and proves neither automatic handover nor disabled edit affordances,
native WebView/IME, playback, every lens or re-entry. Desktop rendering profile is
used; no font-network dependency. No provider folders or LLM operation requested.

Reproduce with existing Node24, Python dev and E2E/browser dependencies:

```sh
.venv/bin/python experiments/study-access-poc/browser_view.py --out /tmp/bn-browser-view-new
```

Output directory must be new. `--e2e-root /path/to/another/checkout/e2e` reuses
installed dependencies; no installation/default launcher activation. Lab always
seeds a disposable synthetic study, binds an ephemeral loopback port, guards
server identity, owns/closes both headless browsers and server, and removes its
synthetic working data after retaining receipts. It never accepts a real study.
Browser ownership is registered before context/page startup; all close attempts
run, and exceptional Python termination has bounded terminate→kill fallback (75).
Positive closure is not a guarantee for every OS/process failure or editing re-entry.

Verification:3,900frontend pass+2expectedfail/219files27.67s;56focused;177selected
Python runtime/SPA/auth regressions; Ruff clean; mypy app/fenced_reads/read_surface
3files clean; both builds/lint0errors51warnings. Initial212,307/222,000bytes34chunks.
Three separate mutants (epoch, semantic404, application check) fail expected tests;
restored56focused pass. Full suite/build completed BEFORE mutations and source
was restored byte-for-byte. Final generic browser lab exit0 in
/tmp/bn-view-owned-close-final/{result,closed}.json; both engines oldA→retainedB,
source unchanged, zero external browser requests. Source/full logs
/tmp/bn-view-final-*.log; targeted /tmp/bn-view-restored-targeted.log; Python
/tmp/bn-view-server-regressions.log. Earlier single-browser timeout used an unused
_DESKTOP env spelling; correct BRISTLENOSE_PLATFORM=desktop removes the CDN font.
Exact first-timeout cause was not captured, so font causality is inferred. First
repro wrapper failed only writing a shadowed output variable after browser checks;
corrected rerun and final cleanup rerun pass. Failed logs retained, not green proofs.
No recovery mock was rendered or its blocked visual workflow bypassed.

Fresh/context/proportion and independent compose reviews clean after73–75 fixes.
Original whole-feature1–13 remain OPEN. Default activation OFF; no released lock,
push, merge or new UI approval. A coherent whole-document replacement still needs
recovery visibility/retention/ownership, full controls/policy/media/native support
and safe incoming adoption/re-entry. Direct-store audit starts with supplementary
Sessions tapestry/quality/people callbacks, CodebookV2Sidebar, TagSidebar and
LensSubtitleSync. Sessions PRIMARY read already uses useLensRead; do not refactor
it based on an obsolete assumption that its machinery is wholly separate.

## Background report pollers — 28 October

ConditionStore and LastRunStore now use the fixed-view report transport and
recheck after JSON parsing before applying data, refreshing lenses, announcing
completion or posting lens availability to the native host. A sticky stop also
prevents project resets, visibility resume and further timer scheduling. Already
queued native messages are not revoked by this browser-side guard.

Four focused regressions exercise delayed body parsing and mismatched view labels
for both pollers. Existing polling lifecycle tests remain green:27 focused tests.
Full frontend:3,904 passed plus2 expected failures/220files24.37s. Served/export
builds pass; lint0errors/51warnings;212,335/222,000bytes. Fresh independent review clean. No new read-only route capability,
automatic transition, launcher or default activation is provided. The retained
reader still refuses condition/last-run routes; their supported snapshot/control
policy remains part of the unfinished capability work. Next audit: Sessions
supplemental reads, sidebars, subtitle bridge and remaining direct stores.
Logs:/tmp/bn-polling-{focused,full,build,lint,budget}.log.

## Sidebar hydration and subtitle stop — 28 October

SidebarStore rejects post-stop server group/framework hydration, including the
failed-read retry state, without freezing local widths/open state or altering
mutation ACK bookkeeping. LensSubtitleSync guards codebook dispatch, late read
adoption and route/store-triggered title/native subtitle/filter posts. Previously
queued native bridge messages still require the separate native generation gate.

Independent fresh review clean.114focused tests pass; final test explicitly checks
positive native subtitle posting then absence of subtitle/filter posts after stop
and route change. Full frontend3,906pass+2expectedfail/220files23.90s (before the
final bridge-assertion addition; final114focused rerun passes). Served/export
builds pass; lint0errors/51warnings;212,378/222,000bytes. No activation, editing
re-entry, read-only affordance or every-client certification. Next direct reads:
Sessions supplemental data, CodebookV2Sidebar, TagSidebar and remaining stores.
Logs:/tmp/bn-sidebar-stop-{full,final-focused,build,lint,final-types}.log.

## Supplemental Sessions and navigator reads — 28 October

Sessions supplemental tapestry/quality/people reads check document application
permission, strip polling checks before dispatch, and post-speaker-write view
refresh checks after the acknowledged-write queue settles. The queue itself is
unchanged. CodebookV2Sidebar guards dispatch, Promise.all success and error-view
application. TagSidebar guards mount/event codebook reads and project-name
application, sharing one cancelled mount/event lifetime. No write ACK or local
browsing preference was globally frozen.

Fresh review clean;122focused tests pass. Three independently removed application
guards (people, tag book, navigator book) each caused the matching DOM assertion
to fail; sources restored byte-for-byte and122focused rerun green. Fullfrontend:
3,909passed+2expectedfail/220files25.22s. Served/export builds pass; lint0errors/
51warnings;212,400/222,000bytes. Logs:/tmp/bn-supplemental-*.log. Tests prove
bounded callback behavior, not queued React/native commit cancellation or full
read-only UX. Default activation OFF; no automatic replacement/re-entry provided.
Next audit: direct global data adoption (SignalStore, screensCount, QuotesContext)
and remaining view callbacks before transition-controller integration.

## Incoming quote and Signals adoption — 28 October

QuotesContext guards initFromQuotes (including floor and quotesLoadCount) and
initHeadingEdits before applying incoming report data. Search/local selection
and earned mutation ACK bookkeeping remain separate. SignalsPage checks before
fetch/stream dispatch and at late sentiment/codebook success/error, each streamed
finding and stream-finally application. SignalStore and screensCount deliberately
remain usable: they project local browsing into the sidebar/subtitle and are not
the network adoption boundary. Freezing them would break normal locked browsing.

121focused tests pass: stopped quote/floor/heading/load-counter adoption, retained
search use, late Signals success/failure, stream findings/completion and project
refetch. Fullfrontend3,913passed+2expectedfail/220files25.35s; served/export builds
pass; lint0errors/51warnings;212,409/222,000bytes. Logs:/tmp/bn-global-adoption-*.log.
Independent bounded review clean in fallback lane after fresh-lane capacity failure.
This is not automatic transition or full all-client protection. Next: transcript
reads, Screens data/arrangement imports, search/native callbacks and controller
composition. Default activation remains OFF.
