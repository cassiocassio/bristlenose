# scripts

Repo-level scripts: **release**, **gates**, **the suites that prove the gates**,
and a tail of performance, fixture and board tooling. The macOS build half lives
in [`desktop/scripts/`](../desktop/scripts/) and has its own
[README](../desktop/scripts/README.md).

The *rules* — how these scripts are shaped, why probes are tri-state, what each
exit code means, where constants live — are Part 2 of
[`desktop/scripts/REPORT-STYLE.md`](../desktop/scripts/REPORT-STYLE.md). This
file is the index: what to type, and when.

**Thinking of lifting this into another project?** `docs/design-release-machine.md`
§20 is the honest account: what is actually reusable (the shape and two
doctrines, not the scripts), how far the identity extraction got, what is
measured to work on Linux and what is macOS-only, and what was knowingly left
undone. Read it before assuming any of this is general.

Every script resolves its own paths (via `$0`), so invoke it from anywhere.

---

## Ship a release

```bash
./scripts/release.sh plan     # what would happen — bare = the next minor, narrated
./scripts/release.sh ready    # EVENING: may I release tonight? preflight + a strict
                              # CI verdict on published main. No act is performed.
                              # Four of seven past releases died on something this
                              # asks about — a dirty tree, or genuinely red tests.
./scripts/release.sh run      # do it — bare = the next minor; typing the version is the consent
./scripts/release.sh verify   # is it actually live on every channel? bare = the tree's version.
                              # Then the holds: after-<channel>/<version>[-x] branches,
                              # here and in WEBSITE_REPO, each marked for its own channel:
                              # land (≥ the version, so a skipped one lands) · wait ·
                              # ? (could not tell) · ?name · landed (on main: delete it)
./scripts/release.sh status   # fold the event log for the current run
```

The version and the bump kind are one fact spelled two ways, so either alone
suffices — `run 0.29.0` infers the minor, `run --bump patch` infers the version,
both from the **last tag**, never the tree (which is mid-bump exactly when it
matters). Given both, they cross-check: one clean step of the wrong kind is
refused as a typo. A resume needs neither — the run dir's first ledger line
remembers its own bump, and a contradicting flag is refused. Every inference is
narrated, and for a **fully inferred** version the confirmation prompt is
mandatory: `--yes` cannot skip typing a version that was never given (headless,
the read hits EOF and dies having done nothing). `retry <step>`, `abandon` and
`recover` likewise find the sole run under `.release/` when no version is
given.

| | |
|---|---|
| [`release.sh`](release.sh) | The conductor's page, executable. `plan · ready · run · verify · status · board · abandon · retry · recover · stats` — **ten** verbs (the dispatch `case` at the end of the script is the list; this line said nine for a fortnight after `stats` landed), all with inferred defaults (above); `board [<v>] [--stop\|--restart]` manages the live board server. **The tag is the release** — `run` puts it last among the *irreversible* steps, after the soft uploads (`snap` and `snap-stable` still execute after it, being re-runnable), takes its strict verdict from a `workflow_dispatch` of CI on `main`, and refuses to tag any HEAD the recorded verdict does not name. |
| [`check-release-ready.sh`](check-release-ready.sh) | Preflight. The mechanical half of the release skill: a precondition inside a script is structurally unskippable, one in a skill is an instruction a model can misread. `run` calls it as step 1; run it alone any time. |
| [`verify-channels.sh`](verify-channels.sh) | Is a version live on every channel in `CHANNELS`? No version = the tree's, and a version must be exactly X.Y.Z (`is_xyz`). Iterates `CHANNELS` from `project.conf`, one tri-state probe each — including TestFlight, asked directly via `upload-testflight.sh --probe` when the ASC key is present. Then `CHANNELS_FOLLOW` (winget): reported as ok / pending / overdue / superseded / bad / unreachable under *following*, never in the exit code. Every `gh` call is bounded (`BN_GH_TIMEOUT_S`, 20 s), so a hung one reads `unreachable`. |
| [`check-release-closeout.sh`](check-release-closeout.sh) | Is the release COMPLETE, not just published? Release-log entry, the two CLAUDE.md status lines, every `run` option in the website's `cli.md`, website main pushed, live changelog names the version, the study and file corpora name the tag (`--check`, the label a test must never check). Read-only; exit 1 until all true. Run by `release.sh verify` after the channel table (its exit code includes it) and by Phase 8 of the `bn-release` skill. |
| [`check-docs-terms.py`](check-docs-terms.py) | Flags forbidden spellings of platform and vendor names ("ARM" for "Arm", "Apple Silicon" for "Apple silicon", …) in docs prose, never in code, links or URLs. Rules: `docs/platform-terms.json`, human table in `docs/glossary.md`. Run by the website's `deploy.sh` pre-flight over `docs-src/` and `content/`; pinned by `tests/test_check_docs_terms.py`. A line that must quote an old name carries `terms:ignore`. Exit 0 clean, 1 found, 2 usage. |
| [`project.conf`](project.conf) | Every project-specific literal — name, repo, tap, site, version file, derived URLs, workflow names, the channel set, and the self-hosted PII model pack's URL + SHA-256 pin (both empty until it is hosted; the preflight row stays silent while they are). Sourced by the three above, and read on the Python side through `release-stats.py`'s `conf_raw` (the board's `read_conf` calls it). Change identity here, never in a script. |
| [`release-board.py`](release-board.py) | **Watching it.** Draws `.release/<v>/board.html` — the Tube map of a release: the line of stations from the run's own `steps.tbl`, the ledger folded with `release.sh`'s rules, the sink's build steps / checks / gates / preflight rows / channel verdicts / clocks / CI, liveness from the lock's pid. No network, no time axis, no data is a third state, and a **confounded-expectations log** counts everything the feed said that the board has no rule for. `--serve` runs it live on loopback behind a per-run token (in the 0600 handshake) — the page patches pane by pane as the run dir changes, running stations pulse only while the heartbeat is fresh, and the server exits itself after four idle hours. `release.sh run --board` starts one detached if none is serving and prints the link; without the flag it prints the link only if it finds one (it never needs the board). `--replay` writes a scrubber over the real generator at every ledger line. [`rehearse-board.sh`](rehearse-board.sh) runs a whole synthetic release against the live board with the real writers — the thing to run before a release to see every pane fill, and `--check` is a case in the driver suite. `--with-logs` writes a separately named file that carries raw log tails and says not to attach it; the live view carries them too, and never leaves the machine. Design: `docs/design-release-board.md` §8. |
| [`bump-version.py`](bump-version.py) | Writes and **stages** the version files. Deliberately does not commit and does not tag — the tag belongs on a commit that does not exist yet. |

## Gates

Each answers one question, deterministically, and is wired into the preflight or
CI (`check-whisper-sizes.py` is the exception: no workflow runs it; its own row says to run it at the quarterly dependency review). Each has a suite below that proves it fires, though the table below is not the complete set: `test-check-locales.py`, `test-check-tracked-vs-gitignore.sh`, `test-check-doctor-install.sh`, `test-bundle-budget.py` and `test-providers-live.py` also exist, and the fenced glob runs them. Gates wired since this table was last trued and not rowed here: `check-doctor-install.sh`, `check-mockup-register.py`, `check-store-listing.py`, `check-python-band.py`, `snap-store-status.py`, `gen-test-inventory.py` (17 Nov 2026 audit).

| | |
|---|---|
| [`check-doc-surfaces.sh`](check-doc-surfaces.sh) | Every CLI flag reaches all three doc surfaces (README, man page, website CLI page). Unescapes roff before comparing — the naive grep reports present flags as missing. |
| [`check-dep-drift.py`](check-dep-drift.py) | Names the packages whose resolved version drifted from the inventory; a major is a hard stop. Names them, rather than answering yes/no, because "is the inventory stale?" is not the answer that helps at 10pm. |
| [`check-providers-live.py`](check-providers-live.py) | One real call per **shipped** (provider, model) — derived from the registry and the macOS picker, so it cannot drift from what ships. Three questions per model: is the key alive, does the model still exist, does our request shape validate. Preflight's own one-token call runs first, with the model under test, so a preflight-only break (the 4 Sep 2026 ChatGPT `max_tokens` 400) is red here too. The mocked suite cannot ask any of them, and the app's "Online" light validates only the key. Needs keys; pence per run; a release gate via `check-release-ready.sh`. |
| [`check-whisper-sizes.py`](check-whisper-sizes.py) | The Whisper download sizes the first-run banner quotes (`_DOWNLOAD_MB` in `preflight/whisper.py`), against the Hub API's file list. The table is hardcoded so the banner never waits on the network, which means a re-uploaded model makes it quietly wrong; this is what notices. Needs the network, no keys; run at the quarterly dependency review. The comparison is pinned offline by `tests/test_check_whisper_sizes.py`. |
| [`check-tracked-vs-gitignore.sh`](check-tracked-vs-gitignore.sh) | Fails if a **tracked** file matches a `.gitignore` rule — committed before its rule existed, therefore silently public while looking ignored. |
| [`check-release-freeze.sh`](check-release-freeze.sh) | Refuses a commit while a `release.sh run` holds its lock (pre-commit hook `release-freeze`), from any session or worktree: a commit then moves HEAD under the release. The release's own commits pass; a fix it needs goes in with `BN_RELEASE_FREEZE_OK=1`. A dead driver's lock is ignored. |
| [`lib-release-state.sh`](lib-release-state.sh) | Sourced, not run: is a release running (a live `release.sh run` lock), stopped mid-way (a ledger whose last `run` event is not `completed`), or bumped but not tagged? The one copy of the answer, shared by the freeze hook above and the overnight macOS-guest runner (`desktop/scripts/guest-matrix.sh`). |
| [`git-hooks/pre-push`](git-hooks/pre-push) | Refuses to push any ref whose **tree** carries a path the current `.gitignore` marks private — the pre-scrub branch or tag that `check-tracked-vs-gitignore.sh` cannot see, because that one reads the index. A native git hook reading **every** ref, deliberately not a pre-commit stage (whose handler returns on the first). Install: one symlink, see its header. |
| [`check-locales.py`](check-locales.py) | Locale completeness and placeholder parity, honouring the runtime fallback chain and CLDR plural suffixes. Warnings by default; `--strict` to gate. |

### The gates that govern the gates

Three cells of `ci.yml`'s `gates` matrix police the *other* gates rather than
the code. They were absent from this index until 20 Sep 2026 — which is the
whole argument for listing them, since **they are the ones that had been red
since 13 Sep** and nothing pointed a reader at them.

| | |
|---|---|
| [`check-gate-policy.py`](check-gate-policy.py) | Every `continue-on-error` in a workflow must carry a declared disposition in [`../docs/testing/soft-gates.json`](../docs/testing/soft-gates.json) — `ratchet` (a number that may not rise), `expires` (a date by which someone decides again), or `conditional` (soft here, hard where it matters). Exists because `design-ci.md` once wrote *"informational initially — promote to blocking once stable"*, the promotion never came, and the Swift suite went unrun for three months. `ci.yml:63`. |
| [`check-release-holds.py`](check-release-holds.py) | Refuses a release channel while `docs/testing/release-holds.json` has an open hold on it. Today one channel, `app-store`, run by `desktop/scripts/build-all.sh` (signed builds, pre-flight) and `desktop/scripts/check-pkg-shippable.sh` (row 3b, inside `upload-testflight.sh`). A hold closes only by naming the fixing commit (an ancestor of HEAD) and a test file that pins it; `waived_for` lets one exact version through. Opened 8 Dec 2026 for study upgrade compatibility. Not covered: an archive distributed from Xcode's Organizer. Self-test: `test-check-release-holds.py`. |
| [`check-migrations-frozen.py`](check-migrations-frozen.py) | Refuses a build that carries a database migration not frozen in `tests/fixtures/released-migrations.json`: unregistered, edited since a build shipped it, missing, a second head, or a head with no archived study (`docs/design-schema-evolution.md` R14: a beta is a release). Stdlib, Python 3.9, so Xcode's `/usr/bin/python3` runs it. With no argument it checks the working tree; given an `.app` or folder, a wheel or an sdist, it checks the migrations the artefact carries. Run by `build-all.sh` and `build-dmg.sh` (pre-flight), `check-pkg-shippable.sh` (row 3c) and `check-dmg-shippable.sh` on the artefact, the Release configuration's Copy Sidecar Resources phase (an Organizer upload runs neither script), `release.yml` on the wheel and sdist, and `snap.yml` in a run that can publish. It walks the whole chain (one first migration, every parent present, every migration reached), and `release.sh` runs it again before `git tag`. Given an app or sidecar folder, it also reads the `.file-formats.json` stamp `build-sidecar.sh` writes and refuses one missing or naming a `sessions.json`, `study.json` or `people.yaml` format `tests/fixtures/file-corpus/` doesn't archive; on the tree that check is [`build-file-corpus.py`](build-file-corpus.py) `--check-tree`, which needs the venv, run beside it by `build-all.sh` and `build-dmg.sh`; the tag step runs `--check-ref HEAD`, on the commit being tagged. In a git checkout it also refuses a register or corpus not yet committed. The fix it prints: `build-study-corpus.py --ref HEAD` (which freezes the file formats too), then commit. A migration is frozen when a build leaves, not when it lands, so test fixtures take the registered copies from [`copy-frozen-migrations.py`](copy-frozen-migrations.py), never the tree's. Self-test: `test-check-migrations-frozen.py`, which also fails if any of those callers stops calling it (by text, on a line that is not a comment). |
| [`check-gate-proofs.py`](check-gate-proofs.py) | Sorts every `check-*` into proven / declared / unproven and feeds the `gates_without_proof` ratchet. **Read its own limit before trusting a green:** the automated bucket is derived from a *filename convention* — `paired_test()` matches `test-<stem>` existing on disk and never asks whether anything runs it. `scripts/test-bundle-budget.py` is counted proven and is invoked by no workflow; `ci.yml:552` names it in a **comment** (the budget gate itself runs through `npm run size`, `ci.yml:553-555`). `ci.yml:65`, with `--stale 180`. |
| [`check-ratchet.py`](check-ratchet.py) | The numbers that may not rise — `mypy_errors`, `gates_without_proof`, `pytest_skip_sites`, `pytest_slow_marked`, `e2e_allowlist_entries`, `swift_english_localizederror` — with their ceilings and the reason for every raise in [`../docs/testing/ratchet.json`](../docs/testing/ratchet.json). Read the ceilings there, not here: this line carried them as numbers until 29 Sep 2026, and two had drifted (skip sites 25 → 29, slow-marked 9 → 12). `--tighten` only ever *lowers* a ceiling; raising one is a deliberate edit in a commit that says why. `mypy_errors` is authored by CI, not by a dev box — `gh workflow run ratchet-tighten.yml`, because a fresh install resolves a different mypy. `ci.yml:67`. |

## Prove the gates

> A gate that reports 0 problems on a clean tree is either correct or blind, and
> the two look identical from outside.

Every suite injects the defect its gate exists to catch, asserts the red, and
restores. They need no network, no keys and no release.

```bash
for t in scripts/test-*.sh; do
  [ "$t" = scripts/test-lib.sh ] && continue      # the harness, not a suite
  bash "$t" || break
done
for t in scripts/test-*.py; do .venv/bin/python "$t" || break; done
node scripts/test-release-board-dom.js
```

> _Corrected 20 Sep 2026._ This block named three Python suites by hand —
> `test-dep-drift`, `test-tap-provenance`, `test-release-board` — and so ran
> **three of six**, silently skipping `test-bundle-budget.py`,
> `test-check-ratchet.py` and `test-providers-live.py`, plus the node suite
> entirely. All six are offline and keyless: each proves its *gate* can go red
> using synthetic input, so `test-providers-live.py` needs no vendor keys even
> though the gate it exercises does. **A fenced block in this repo is a Run
> button**, and one that runs half the suites while reading as the complete set
> is the same defect the section above it is about. The glob cannot drift.

> **The inventory scripts read `.venv-sidecar`, not the interpreter that runs
> them.** Since 5 Sep 2026 `check-dep-drift.py` and
> `generate-third-party-binaries.py` take `--python` (default
> `.venv-sidecar/bin/python`, the venv the bundle is built from), so the
> launching interpreter no longer decides the answer. The trap moved rather
> than vanished: a `--python` that is a symlink to the venv's python from
> *outside* its `bin/` lands on the base interpreter, and a half-built sidecar
> venv is a real interpreter with a wrong site-packages — both answer
> confidently about the wrong environment. The tool itself (`pip-licenses`)
> still comes from `.venv`'s `[release]` extra.

| | |
|---|---|
| [`test-lib.sh`](test-lib.sh) | The shared harness — `ok/bad/head_/eq/finish`, `meta_check` (proves `eq` can fail), `guard_tracked` (restores tracked files on **any** exit path, signals included). |
| [`test-release-sh.sh`](test-release-sh.sh) | The driver's decisions and the step table's shape, driven with synthetic input via `RELEASE_LIB=1`. |
| [`test-release-e2e.sh`](test-release-e2e.sh) | The **real** `run` loop end to end against a fake step table (`RELEASE_STEPS_FILE`). Found two bugs no pure-function test could reach. |
| [`test-verify-channels.sh`](test-verify-channels.sh) | Every probe verdict and rollup, including the ones that must not read as pass; `verdict_follower`, `is_xyz` and `version_ge`. |
| [`test-channel-scenarios.sh`](test-channel-scenarios.sh) | The fault-injection corpus [`channel-scenarios.txt`](channel-scenarios.txt): each block builds a world (winget-pkgs states, open PRs, reads that hang or change between two reads, hold branches in two repos) and states the right answer; the real `release.sh verify` runs against fake `gh`/`curl` under a watchdog. `known=<id>` marks a wrong answer the code gives today and turns red once fixed, until the tag is removed. Add a block when the world turns out weirder than expected. `docs/design-channel-version-lag.md` §7. |
| [`test-preflight-substance.sh`](test-preflight-substance.sh) · [`test-preflight-gates.sh`](test-preflight-gates.sh) | The preflight's substance verdicts; and a replay of the 0.27.0 build failure where a rename made a gate's assertion unsatisfiable. |
| [`test-doc-surfaces.sh`](test-doc-surfaces.sh) · [`test-dep-drift.py`](test-dep-drift.py) · [`test-tap-provenance.py`](test-tap-provenance.py) | Their namesake gates, same pattern. |
| [`test-check-ratchet.py`](test-check-ratchet.py) | The ratchet's **write** path — `--tighten`, which `ratchet-tighten.yml` runs unattended, and `--adopt`, which installs a CI measurement here. Points `CEILINGS`/`METRICS` at temp objects rather than mutating a tracked file, so it needs no restore and never runs mypy. Proven red against the pre-fix script. |
| [`test-sink.sh`](test-sink.sh) | The event sink (`desktop/scripts/sink.sh` + the tee in `report.sh`): the round-trips `printf %q` used to break (newline + apostrophe, tab, non-ASCII under `LC_ALL=C`), the no-ops (no sink, unwritable, relative), ownership in renderer and plain mode with a nested child, the partial-line rule, and a grep for bash-4 constructs, since a `/bin/bash` 3.2 build phase sources it. |
| [`test-release-board.py`](test-release-board.py) | The board's fold against dead and live pids, the no-data table pane by pane, partial verifies, the dmg clock's parity with `AlphaBuild.swift`, merge order, the CI matrix, a confounded fixture with one of each section, the escaping and canary rules, and the real 0.28.0 ledger as a committed fixture. |
| [`test-release-history.py`](test-release-history.py) | The board's History tab model (`release-stats.py --history`): where each invocation entered and how it exited, resumes, `completed` over an unfinished table, skipped irreversible acts, renamed dirs, channels reached on any verify pass, channels and followers read from `project.conf` (followers never a stop), no sink as no record. `docs/design-release-board.md` §9. |
| [`test-dmg-lane.sh`](test-dmg-lane.sh) | The Swift suite's green receipt end to end: the real `test-swift.sh` in a throwaway repo with a fake `xcodebuild` that passes, fails, or edits the tree mid-suite. Every way a receipt must NOT match (another run, an edited or untracked file anywhere in the tree, a new commit, a red run, a tree that moved while the suite ran), and build-dmg.sh's real step-1b block against a stub. Four mutants of `test-swift.sh` each turn their cases red. |
| [`test-guest-matrix.sh`](test-guest-matrix.sh) | The overnight macOS-guest runner's morning line: every skip reason (battery, a live or stopped release, an unshipped bump, a Claude Code session, a test run, load, Iona, a guest already running), a whole night against fake `tart`/`pmset`/`ps`/`sysctl`, a guest that never reports or never boots leaving the commit untested, and the no-report morning; the review's eight fixes (a trial filed apart from the night, a stale lock taken over, the guest stopped when the runner is killed, an error line after the gates, a carried red, guest warnings, locale edits counted, a line on interruption). Twelve mutants of the runner each turn their cases red. |
| [`test-pre-push.sh`](test-pre-push.sh) | The pre-push guard, driven with fabricated ref lines against a leaky commit built from plumbing — no index or working-tree mutation. The case that matters is the offender **second** in a multi-ref push, the one pre-commit's stage cannot fail. |

## Performance

| | |
|---|---|
| [`perf-stress.sh`](perf-stress.sh) | Generate a synthetic fixture, nuke the cache, serve it, measure. Refuses to run against an occupied port — the stale-server trap that once produced 353 quotes instead of 4. |
| [`perf-history.sh`](perf-history.sh) | Table of results from `e2e/.perf-history.jsonl`. |
| [`perf-breakdown.py`](perf-breakdown.py) | Per-stage wall-time and LLM-time for one completed run. |
| [`compare-runs.py`](compare-runs.py) · [`compare-render.sh`](compare-render.sh) | Diff two pipeline runs; diff a render against its baseline. |
| [`ci-timing.py`](ci-timing.py) | How long CI makes a change wait: per run and as medians, push → blocking verdict, push → first verdict that contains it, macOS runner wait, push → green. Classifies blocking vs informational jobs by name (the API hides `continue-on-error`) and counts green, red and cancelled runs separately. A **measurement, not a gate**: nothing calls it, and no doc may say a number is enforced by it. `--event workflow_dispatch` for the release gate's runs. Since 25 Nov 2026 push runs have no macOS cells, so the macOS wait shows only under `--event workflow_dispatch`; the nightly `schedule` runs are not selectable yet. |

## Fixtures, corpora and generated assets

[`generate-stress-fixture.py`](generate-stress-fixture.py) ·
[`stress-tag-fixture.py`](stress-tag-fixture.py) ·
[`download-fossda.sh`](download-fossda.sh) ·
[`scrape-apple-corpus.py`](scrape-apple-corpus.py) ·
[`seed-zh-hant-hk.py`](seed-zh-hant-hk.py) ·
[`generate-third-party-binaries.py`](generate-third-party-binaries.py)

The app icon is no longer generated here. Its source is the Icon Composer file
`desktop/Bristlenose/Bristlenose/AppIcon.icon`, and the PNGs in
`AppIcon.appiconset` are exports of it (the ChatGPT plugin build copies its logo
from them).

## Acceptance

[`acceptance/`](acceptance/) — `run_matrix.py` drives the acceptance matrix,
`invariants.py` holds the assertions that no unit test can make (notably
`assert_sessions_accounted`, the one place where per-bucket conservation is not
a tautology). Hub: [`docs/testing/README.md`](../docs/testing/README.md).

## Delivery board

`sync-*.py` and [`populate-gh-project.py`](populate-gh-project.py) sync the
maintainer's planning notes — kept outside the public tree — to the GitHub
project board. Parser gotchas are in the root [`CLAUDE.md`](../CLAUDE.md).
