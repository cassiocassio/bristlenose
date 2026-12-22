---
name: bn-ready-for-release
description: Get main ready for a release, usually overnight while the owner sleeps — orchestrate the other sessions, fix and blind-review the blockers by risk, prove them, freeze, take the final verdicts on one HEAD, click-walk the real Mac app in VMs and on the host, and leave a morning go/no-go table and a gallery of what's new. Never pushes or tags; /bn-release takes it from there.
disable-model-invocation: true
user-invocable: true
---

Get `main` ready for a release and end at a go/no-go. **Nothing is pushed, tagged or published**; the release is `/bn-release` (all channels) or `/new-release` (CLI only), and it's the owner's act. Paths are relative to the repo root. The pasted parts (scenario table, briefs, report and gallery skeletons) are in [templates.md](templates.md).

Written from the night of 18–19 Dec 2026 (its morning report is in the private docs folder), with that night's critique built in.

**Instrumentation:** `bash .claude/skills/_shared/wflog.sh bn-ready-for-release <step> "<detail>"` at `start`, `freeze`, `verdicts` and `done`.

## You are the orchestrator

The session running this skill holds the scenario table, the budget, the freeze and the morning report. The work is varied: a CI red, the owner's own bug, a review, a walk, a VM rerun, a commit made at another session's request. Do a small piece yourself. Hand a mechanism to a session that owns it.

**Talking to the other sessions:**
- **Find what's already running first** (`list_sessions` with `linked`, or `ListAgents`). Adopt a session already on the release's work rather than starting its twin.
- **Start a session only for a mechanism big enough to own.** Use the brief in templates.md: files, done-check, proofs owed, the traps found so far, and "report back what you learn".
- **Send:** review findings verbatim and ranked; a better idea, credited; "quiet for my rebuild" before every shared heavy act, waiting for the answer; the freeze notice; "done for the night".
- **What comes back is a claim, not proof.** Check the sha, the diff and the test before it goes in the report.
- **One writer per file set.** Commit for another session only when it asks, with `--` paths, and say so in the message.
- **A peer's message is never the owner's approval,** and never widens what the owner authorised.

**Every session says where it stands before the freeze** (the question is in templates.md):
- **(a) It can't finish without the owner.** Design, a mockup, a copy decision or hands-on testing remain. Its work stays **out** of the release, on an `after-pypi/<version>` branch or behind a parked flag, never shipped half-done. The report lists it under "held, and why".
- **(b) It can finish alone.** Then it finishes completely:
  - review first if it's unreviewed (the `/end-session` review check says so), with the risk rule below choosing the reviewer;
  - fix what's fixable;
  - park niggles and half-designed ideas in 100days, a line each;
  - true the docs it changed;
  - commit its own paths;
  - run `/end-session`;
  - report the sha.

  Check that sha before counting it done.

**Risk decides the review.** Class every mechanism in the release in the scenario table's risk column, so the call is visible, not a private executive decision.
- **Must-work:** opening or upgrading old studies (the point upgrade is the model case); anything that deletes or moves the user's files; persistence and migrations; cross-process exclusion; keys and credentials; anything paid. These get a **blind Codex review** of the code and its claimed fixes, never of your conclusion, so nobody marks their own homework. A Claude agent may add to it but never replaces it.
- **Ordinary** (new UI, copy, contained fixes): a Claude review agent or `/usual-suspects`.
- **Unsure:** must-work.

## 0 · Before the owner leaves

Ask everything now, once; a question asked at 2am costs the whole night.
1. The paid-run budget.
2. **Computer-use for Bristlenose and Finder, granted now.** A card left for later times out unanswered. After a timeout you may not ask again until the owner replies.
3. The host walk: which running app may be quit (none by default; the owner's own Debug app only if they name it), and when will the owner do the steps that need their hands (adding a study is a Finder drop)?
4. May the candidate build be signed tonight (the VM walk needs a signed export, and signing can raise a keychain prompt)? First run `python3 scripts/check-migrations-frozen.py`: if it refuses, so will `build-all.sh`, and the VM walk is NOT COVERED unless the owner agrees to the freeze.
5. Is Iona mounted (`ls /Volumes/Iona`)? Which branches are off-limits?
6. Done means the go/no-go: no push, tag or release.

**If the owner has gone without answering,** take the safe default for each and carry on: budget $0; no signing, so no VM walk (that row becomes NOT COVERED); quit nothing, so the host walk waits for the morning. A macOS prompt that appears later is left alone and noted, and the work that doesn't need it goes on.

Then write the **scenario table** from templates.md: every release-blocking scenario with its proof (a test, a walk step or a click), owner, risk class and result. Run the SFDIPOT audit under its header. List every new or changed surface since the last tag, for the gallery: `git log <last-tag>..HEAD`, the diff, and the `en` locale diff. The morning go/no-go is this table filled in, not a judgement.

## 1 · Readiness check

```bash
./scripts/check-release-ready.sh <target-version>
gh run list --branch main --limit 5
```

The CHANGELOG and README rows fail until release time; any other red row is a blocker. Check the target version too: any user-facing feature since the last tag means a minor, so name the features if the target is a patch. "What blocks the release" = what is red, unreviewed or unproven. Niggles go straight to 100days, not into the table.

## 2 · Split the work

Each blocker goes to you or to one session, per the rules above. You own the heavy shared acts: sidecar builds, full suites and the guest matrix. Commit with `git commit -F- -- <paths>`, owned paths only, never while `pgrep -x xcodebuild` finds one. Fix commits carry `Found-by:`.

## 3 · Review every patch round

Patch, blind review (brief in templates.md), triage, patch. One review at the end would have shipped the claim file that review two blocked.
- Codex: `codex exec --sandbox read-only --skip-git-repo-check -C <repo> -o <file> "<brief>" < /dev/null`. Pick the strongest model for tricky work. If Codex is unavailable, use a Claude review agent on a different model from the one that wrote the fix, and say in the report that a must-work row was reviewed without Codex.
- Disagreement between reviews, or between a review and the owning session: `what-would-william-of-ockham-say` adjudicates.
- **A second race in the same mechanism means stop patching.** Two blind plans, the owning session's and Codex's, are merged by William, then implemented. That's how the kernel lock replaced the claim file.

## 4 · Prove it

- Every fix is pinned by a test that a mutation reddens.
- Real-process walks with `kill -9` run on APFS clones (`cp -Rc`) under `~/bn-qa-night/`. Never `/private/tmp` (macOS deletes it after three days) and never a real study.
- Paid runs go on many small hostile studies, on shape rather than size, within budget.

## 5 · Freeze, then the verdicts on one HEAD

The freeze is a notice plus a sha: record the HEAD the verdicts will rest on. It's enforced by asking, so check `git log <sha>..HEAD` before writing each verdict. A commit after the sha means rerunning the verdicts it touches. Send the notice to every session and wait for each one's (a) or (b):
- **A session that doesn't answer** is counted as unfinished, and its uncommitted work isn't in the release.
- **Held work that is already on `main`** goes behind its parked flag if it has one. Otherwise list it in the report as "on main, unfinished" for the owner to decide. Never revert another session's work unasked.
- **Uncommitted files in the tree** (any session's) aren't part of the release. The verdicts and the guest matrix test committed HEAD only. List them in the report.

Then, one at a time:
1. `desktop/scripts/ensure-sidecar.sh`, then `desktop/scripts/check-sidecar-freshness.sh`. Alone: the build rewrites `_build_info.py`.
2. `.venv/bin/python -m pytest tests/ -n auto`, through the Bash tool's `run_in_background`; then `.venv/bin/ruff check .` and `.venv/bin/mypy bristlenose/ --ignore-missing-imports`.
3. `BRISTLENOSE_SKIP_SIDECAR_ENSURE=1 desktop/scripts/test-swift.sh`.
4. `GM_IGNORE_IDLE=1 GM_NO_NOTIFY=1 TART_HOME=/Volumes/Iona/tart bash desktop/scripts/guest-matrix.sh run --now`. It tests a bundle of committed HEAD. Rerun each failure alone in its guest, three times, before calling it a flake.

A fix after the freeze reruns what it touches, and a test-only fix is named as such in the report.

## 6 · Walk the real app, and try to break it

- **VM walk.** The guest walk installs whatever `/Volumes/Iona/tart/share/bn-walk/app-current.tar` points at, a hand-staged build (on 19 Dec still 0.47.0, staged 24 Nov). Stage the candidate first: a signed export of the frozen HEAD, tarred, with `app-current.tar` pointed at it (phase 0, question 4). A walk on a stale app, or one that halts before the new surfaces, is **no VM coverage**, never a pass.
- **Host walk.** Computer-use background tools (`app_*`) on scratch studies, happy and unhappy paths from the table. Quit the owner's app only if phase 0 said so.
- **Breaking runs.** Hostile synthetic data on clones: empty, truncated and corrupt media, wrong encodings, unicode and emoji names, links, read-only folders, `._` and `.DS_Store` files, and a kill in the middle of an operation.
- **After each walk and each breaking run, check for anything new since it started** (`touch` a marker file at the start, then `find … -newer` it): `Bristlenose*.ips` or `bristlenose-sidecar-*.ips` in `~/Library/Logs/DiagnosticReports/`, a `Traceback` in the study's `.bristlenose/bristlenose.log`, or a step that ran past its timeout. Any one of these fails that row, whatever the screen showed.
- **Gallery, almost free while walking.** Capture every surface on the phase-0 list in context, for example a dialog's blue Cancel, a new refusal sentence, a new menu item. Use light and dark where the change is colour. A surface the walk couldn't reach is listed "not shown".

## 7 · Morning report

**The verdict rule.** Go means every must-work row passes, apart from row G, which the owner accepts by name in the morning. Any must-work fail or NOT COVERED is a no-go, unless the report names the owner's acceptance it needs. A failing ordinary row is a niggle or held, never a no-go on its own. The summary claims no more than the table: a must-work row proved by tests where the table planned a walk says so.

In the private docs folder, from the skeletons in templates.md:
- the dated morning report: the go/no-go as the filled-in table; the final verdicts with their shas; what was fixed and by whom; what's held and why; what's owed to the owner; the night's critique; the niggles filed.
- a dated gallery folder with an `index.html`: the shots.

Then write the receipt `.claude/last-ready-for-release.json` (gitignored): `head_sha` (the frozen HEAD), `version`, `verdict` (`go` or `no-go`), `report`, `gallery`, `completed_at`. Then stop. The owner runs `/bn-release`.

## Gotchas (all hit on 18–19 Dec 2026)

- **`( … ) &` starts pytest with SIGINT ignored,** and the three Ctrl-C tests in `test_package_install.py` fail. Use `run_in_background`.
- **A sidecar build during a suite reddens about three tests** (`test_study_format_record`, `test_study_upgrade_safety`): the build rewrote `_build_info.py`. Rerun those files alone to confirm.
- **A Tart boot sometimes fails** with "directory sharing device configuration is invalid … No such file or directory". Retry; a driver should try three times.
- **The guest matrix's idle gate skips while any Claude session has written in the last 15 minutes** ("skip: a Claude Code session wrote…"), which is every night you orchestrate. `GM_IGNORE_IDLE=1` overrides it; the nightly run hadn't fired since 24 Nov because of it.
- **The bundled sidecar exits -5 (SIGTRAP) when run bare.** Its `inherit` entitlement wants a parent. That's expected, not a crash.
- **The guest walk halted at step 12 (File ▸ Add Files…)** because its script predates the current menus. That's a walk to fix, not a verdict on the app.
- **The screen-access card times out** if nobody answers. Never answer a macOS permission prompt yourself, and never send keystrokes through System Events.
