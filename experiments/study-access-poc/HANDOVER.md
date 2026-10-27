# Narrow v1 iteration: one person going home → office → home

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


27 Oct 2026. Owner explicitly accepts: no person starts further work on the
previous Mac after handover. This is a design assumption, not a promise we can
enforce remotely. Do not expand this spike to arbitrary concurrent authors,
automatic merging, distributed leases or a cloud project service.

## What was tested

`handover.py` prepares the home data before office activity starts. Subsequent
home-file arrivals are delivery of those pre-existing bytes, not fresh home edits.
Real file-backed Bristlenose PATCH operations make the researcher edits. The
experimental office policy is synchronous and separate from production routing.

The producer supplies a small final handover record: version, predecessor,
completion time, whether relevant writers have stopped, and hashes of a standalone
SQLite snapshot, transcript and synthetic media. It covers saved researcher edits,
not just analysis output. These three files are a deliberately tiny test document,
not the complete inventory of a real Bristlenose study.

The receiver remembers newer announcements, validates copied bytes and SQLite,
and edits a private DB. It does not maintain a revision archive or merge changes.
When the office finishes, it closes that fixture writer and publishes a final
checkpoint for a later home reopen. Existing private workspace directories are
refused rather than overwritten; restart recovery is not implemented.

## Results and user consequences

| Scenario | Observed result | User-facing implication |
| --- | --- | --- |
| B completion record arrives before B data | Waits; old readable A retained | The announced Bristlenose report generation is not yet complete locally; keep the known report readable |
| All 24 orders of four home files | Only complete B admitted; home saved edit preserved | The researcher can continue when the announced version is complete, without depending on file-arrival order |
| Old A record arrives after B was announced | Cannot clear the wait or authorise an old A request | The status must not incorrectly flip back to ready because stale metadata arrived |
| Old A files arrive after office starts editing B | All 24 schedules retain the office edit in the private DB; final state editable on known B | Late incoming old files need not destroy work or force a permanent lock when a safe private baseline is already known |
| Office finished work returns home | All 24 return-delivery orders preserve the office edit in C | Sequential movement in both directions can use checkpoints; it does not inherently need merging |
| Clock says B finished in 1999 | Parent B→A still establishes order | Clock errors need not select the wrong report |
| Completely unseen B arrives after the office has edited A | Office edit retained, editing pauses, B is not silently applied | This remaining exceptional flow needs a product decision. No automatic merge or normal duplicate workflow was invented |
| Producer says report writers have not stopped | Not admitted | Analysis completion alone is not a handover boundary if background writers remain |
| Partial DB, malformed record, hash-valid non-SQLite DB | Refused | Broken/incomplete state leaves known data available and does not unlock editing |
| Old office request after B admission or sender close | Refused; fresh request succeeds | View/control state must carry the admission epoch to the real mutation boundary |
| Reuse existing private workspace directory | Refused, saved edit retained | Restart must explicitly resume saved local work; blindly recreating a cache would lose it |

**Control that still fails under the owner's assumption:** verify complete B,
write an office edit into the synced DB, close it cleanly, then inject a delayed
pre-edit B DB and reopen. The office edit is gone, replaced by B's saved home edit.
No new home work occurred. This is a locally injected replacement fault, **not
proof iCloud/Dropbox/OneDrive will overwrite a dirty file in that exact schedule**;
providers may instead produce conflicts. It establishes that hash admission alone
cannot protect a writable DB if it is subsequently replaced. The control avoids
replacing an open SQLite DB, so its result does not depend on undefined open-file
replacement behaviour.

The private DB comparison is a small safety mechanism in this experiment, not
approval to move the whole product to an immutable revision architecture. No full
history store, multi-user protocol, merge engine or cloud service was built.
Actual people.yaml/export/privacy/media and other writers still need coverage;
relocating only SQLite cannot fence all of those writes. The earlier full-copy
startup POC provides separate evidence for read paths and importer behaviour.

## Historical native provider observations — not an integration plan

`provider_status.swift` uses public Foundation resource values and
NSFileCoordinator against the already owned synthetic folders from the live-volume
experiment. The ordinary mode reads the existing 4 KiB canary. `--fresh` creates
one new 40-byte synthetic text file in each owned folder through a coordinated
write, then samples fresh URL resource values at approximately 0, 1, 2 and 3 seconds.
The files remain for inspection; no provider settings or existing studies change.

- All three cloud providers returned `isUbiquitousItem = 1`, current download status,
  uploaded = 1 and no unresolved conflict for the existing canary. Coordinated
  reads succeeded and hashes matched the earlier live-volume canary. Local /tmp
  coordinated reading also succeeded, but cloud resource keys were absent.
- Fresh iCloud file: local download status current throughout; uploaded stayed 0
  in the four samples, with uploading changing to 1.
- Fresh Dropbox file: current throughout; uploaded values 0, 0, 0, 1.
- Fresh OneDrive file: current throughout; uploaded values 0, 1, 1, 1.
- Local control: cloud statuses absent, not interpreted as a successful upload.

These are short observations, not performance benchmarks, remote acknowledgements
from another Mac, or guaranteed behaviour of every provider installation. The
command-line process is not the sandboxed signed app. No new native cloud
integration is proposed; the existing policy governs all read paths. “Current locally” was empirically distinct from “uploaded”, but these observations do not authorise a cloud-delivery label or gate.
The product reports only its own completion/validation facts. A consumer's current flag cannot reveal a newer producer version
that has not yet uploaded/been announced. Provider signals are not yet integrated
into the experimental admission policy; these two experiments are kept explicit.
The first Swift compile tried an unavailable legacy isDownloaded key; it was
removed in favour of downloadingStatus before collecting successful observations.

## What this changes about the plan

The normal sequential journey can be tested without solving simultaneous use.
The smallest demonstrated ingredients are a final checkpoint, remembering its
announcement, checking received contents, and isolating active edits from incoming
replacement. The native probes remain historical observations; v1 relies on its own completion
record and content checks, using the existing bounded read policy.

Outstanding before a product claim:

1. Make the actual producer's final checkpoint include all relevant final curation,
   and prove that relevant background/server/CLI writers have drained or are stopped.
   `producer_writers_stopped` is currently a fixture assumption, not a real fence.
2. Make observed-version and private-workspace state durable across restart,
   preserving study identity and local edits. Current importer copy-remint issue
   is still open. The previous multi-process and failure witnesses still apply.
3. Define the rare unseen-newer-after-local-edit experience without silent loss.
4. Exercise the provider-neutral done-file contract and existing bounded read
   behaviour on two physical Macs; inject delayed/incomplete file delivery and
   disconnect/reconnect. No provider-specific control or status layer.
5. Route every relevant product write correctly, including files besides SQLite.

No usual-suspects finding is declared resolved by this experiment. No production
code, actual read-only UI, duplication capability or automatic merge was added.

## Reproduce

```sh
.venv/bin/python experiments/study-access-poc/handover.py --out experiments/study-access-poc/out/handover/report.json
.venv/bin/python -m pytest experiments/study-access-poc/test_handover.py -q
```

Raw output also contains the deliberately failing synced-DB control. Passing tests
mean both the safety witnesses and the stated counterexamples reproduced.
Native probes were run in bounded subprocesses (45-second timeout). Standalone
`swift experiments/study-access-poc/provider_status.swift [--fresh]` is available
for deliberate manual repetition; only use the already owned synthetic folders.
JSONs in `out/handover/provider-status*.json` record exact paths and status samples.

Final verification for this iteration: all four POC test modules together passed
**28 checks in 23.11 seconds**; the new handover module contributes eight. New
Python script/tests explicit Ruff clean; git diff whitespace check clean. Native
Foundation probes compiled and ran on this Mac; no native app/UI suite or
independent reviewer was run. Both forward and return reports regenerated from
the final harness. No production code changed; no commit/push/release.
