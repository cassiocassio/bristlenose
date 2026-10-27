# Established patterns for a single-person cloud-drive handover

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


27 Oct 2026. Research follow-up; proposal, not implemented architecture or owner approval.

## Finding

The owner's completion record + hashes describes established snapshot/manifest
publication. Add immutable versions and parent-version references, and it resembles
Git's object/commit model. This does not require adopting Git, building consensus,
or implementing concurrent editing. Single-person sequential work is the target.
Git documents content-addressed blobs/trees and commits pointing to trees and parents:
https://git-scm.com/book/en/v2/Git-Internals-Git-Objects

**Engineering inference:** publish a complete immutable generation, identify all
required bytes in its manifest, announce its commit, and admit it only after the
receiver has verified its required contents. Publishing a marker last locally must
not be assumed to make its remote delivery last. Hashes verify a particular
published version, not the nonexistence of an unseen newer one. Parent links expose
known regressions/divergence without relying on wall-clock ordering. They cannot
reveal an entirely unseen descendant. Unknown/incomplete/conflicting state should
preserve the known readable report and prevent destructive replacement of local work.

## External reference facts (historical research, not the product policy)

Apple's current file-system guidance requires file coordination for reading/writing
someone's iCloud storage. NSFileCoordinator/NSFilePresenter integrate cooperating
local processes with changes to presented files. They are not a distributed lock
or a lease granting ownership of a study across Macs:
https://developer.apple.com/documentation/technologyoverviews/files-and-directories
https://developer.apple.com/documentation/foundation/nsfilecoordinator
https://developer.apple.com/library/archive/documentation/FileManagement/Conceptual/FileSystemProgrammingGuide/FileCoordinators/FileCoordinators.html

iCloud exposes per-item download/upload status and unresolved conflicts. Its
`current` download state explicitly means most up to date **known to the device**.
This is useful evidence and a better first investigation than an arbitrary quiet
timeout; it is not a globally fresh multi-file transaction guarantee. Applicability
and behaviour for user-selected Drive folders and third-party FileProvider domains
must be measured; iCloud-specific metadata must not be assumed portable:
https://developer.apple.com/documentation/foundation/urlubiquitousitemdownloadingstatus
https://developer.apple.com/documentation/foundation/urlresourcevalues/ubiquitousitemdownloadingstatus

A file package is presented as one document, but Apple transfers changed elements
individually. Wrapping the folder in a package is not sufficient evidence of an
atomic multi-file cloud commit:
https://developer.apple.com/documentation/technologyoverviews/shared-data
https://developer.apple.com/library/archive/documentation/General/Conceptual/iCloudDesignGuide/Chapters/DesigningForDocumentsIniCloud.html

Dropbox documents conflicts caused even by a file left open on another computer
with autosave. OneDrive documents conflicts during concurrent/offline edits and
suggests unique new names to reduce collisions. A single human does not eliminate
writes from a forgotten old instance:
https://help.dropbox.com/organize/conflicted-copy
https://support.microsoft.com/en-us/onedrive/restrictions-and-limitations-in-onedrive-and-sharepoint

SQLite documents consistent snapshot production via backup/VACUUM INTO. Separating
an active DB from WAL can lose committed data; replacing/renaming open database
files can cause undefined behaviour/corruption. These facts support private live
working DBs and published closed snapshots. Cloud drives are asynchronous replicas
of local files, **not NFS/network mounts**; do not misapply SQLite's network-filesystem
warning as if it described the provider architecture exactly:
https://www.sqlite.org/backup.html
https://www.sqlite.org/howtocorrupt.html
https://www.sqlite.org/wal.html

## Historical architectural proposal — not the default v1 plan

- Keep the active writable SQLite DB in private per-Mac storage outside cloud sync.
- Publish verified, immutable study revisions into the synced study, covering both
  completed analysis and researcher edits. Avoid overwriting one shared live DB.
- Record revision ID, parent, machine identity/display name, explanatory timestamp,
  schema version and file hashes. Required content must be validated semantically
  too; the POC exposed hash-valid invalid DBs.
- **Retracted:** integrate native coordination and cloud-status observations as a
  solution. The settled product policy instead requires the existing bounded
  read path and provider-neutral Bristlenose evidence; see the correction above.
- Stage incoming revisions separately. Never let a newly arrived file replace the
  live working DB. Reconcile the handover state at an explicit safe boundary.
- Unexpected sibling revisions remain separate and retained; do not silently choose
  a winner by timestamp or auto-merge. Existing warning/popover/cartouche framework
  remains the intended UX; duplication is still a separate deferred capability.
- Large immutable recordings can be referenced/reused rather than republished in
  full each save. Their version/hydration and playback requirements still need a
  concrete policy; do not promise full media copying or zero startup verification cost.

This is more work than adding a completion JSON. It shifts late cloud delivery from
“replace the active database” to “a separate revision arrived”, which is the useful
safety property. The narrow immediate recovery guard remains independently valuable.
No claim is made that this architecture fits the current importer/sidecar/native
integration without further work.

## Corrected next bounded investigation

Continue testing the provider-neutral completion record under reordered delivery,
missing/unreadable files, malformed/stale records and later file replacement.
Reuse the existing bounded read policy (`utils/fs.py`) for real read integration;
no new cloud-state dependency, upload-complete gate or sync-control mechanism.
Single-person handover experiments are recorded in HANDOVER.md. Workspace/identity,
actual producer quiescence and all-writer enforcement remain open; the stronger
workspace/revision proposal is not approved by the owner as a v1 migration.

No production behaviour changed by this research. Prior POC proof limits and the
13 review findings remain in force.
