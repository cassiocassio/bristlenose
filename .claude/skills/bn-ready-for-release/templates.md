# Templates for /bn-ready-for-release

Paste and fill. Angle-bracket fields are yours to replace.

## Scenario table

Before the owner leaves, read the table against SFDIPOT: Structure, Function, Data, Interfaces, Platform, Operations, Time. A letter that changed since the last tag and has no row gets a row, or a NOT COVERED line.

| # | Scenario | Risk | Proof | Owner | Result | Crash/hang |
|---|---|---|---|---|---|---|
| 1 | <an old study from the corpus opens and upgrades, with every curation count identical> | must-work | <test name, walk step, or click> | <session or orchestrator> | <pass / fail / NOT COVERED, with sha> | <none, or the `.ips` path, the traceback, or the step that timed out> |
| … | | | | | | |
| G | Developer ID `.dmg`: first launch from a quarantined download, on a Mac that has never run Bristlenose | must-work | none: the guest walk untars without quarantine, and `spctl` runs on the build host | — | NOT COVERED | — |

Row G stands until the Gatekeeper first-launch walk exists (100days).

## Brief for a sibling session

```
You own <mechanism> for the <version> release. Files: <paths>; nobody else edits them.
Done means: <the behaviour>, each fix pinned by a test that a mutation reddens, <the walk or proof>.
Risk class: <must-work / ordinary>. Must-work means a blind Codex review of every patch round.
Traps so far tonight: <list>.
I run sidecar builds, full suites and the guest matrix. When I ask for quiet, stop committing until I say done.
Commit your own paths with `git commit -F- -- <paths>`, with Found-by: on fixes. Never push or tag.
Report back each sha and anything you learn about the environment.
```

## Where do you stand? (sent at the freeze)

```
Freezing for the <version> verdicts. Which are you?
(a) You can't finish without the owner (design, a mockup, copy, hands-on testing). Then say what is
    left, and your work stays out of the release: on after-pypi/<version> or behind a parked flag.
(b) You can finish alone. Then: review if /end-session says you're unreviewed (blind Codex for
    must-work), fix what's fixable, park niggles and half-designed ideas in 100days, true your docs,
    commit your paths, run /end-session, and send me the sha.
```

## Blind review brief (Codex)

Give the mechanism and the claimed fixes, never your own conclusion.

```
Blind correctness review of <range> on main in <repo>. `git show` each commit; read <files>.
Context: <what the mechanism does, in plain terms>. These commits claim to fix: <each finding, one line>.
Check each fix is complete and correct, and hunt for what these commits newly break: <the specific
risks: deadlock, a refusal that never clears, an alias, a platform skip hiding a real test>.
Remove each fix in your head and say whether a test reddens.
Also: did any change in this round weaken a check instead of fixing the code? For example, a deleted
or skipped test, a loosened assertion, a widened allowlist, a raised timeout, or an added xfail or
continue-on-error. List each with its file:line. Any one you find is a blocker until the owning
session explains it.
Rank blocker / should-fix / niggle, with file:line, a concrete failing scenario and your confidence.
No style. Don't modify files.
```

## Blind plan brief (after a second race in one mechanism)

Send the same brief to the owning session and to Codex; neither sees the other's plan.

```
<Mechanism> has had two races found in it: <each, one line, with sha>. Stop patching it. Propose the
design that makes this class of race impossible, not the next patch. Read <files> and any existing
primitive in the repo that solves a similar problem (<e.g. output_backup's flock>). Say who holds
what, for how long, what happens when a holder dies, and what the user sees on contention.
Name what you would defer. Don't modify files.
```

## William adjudication

```
Two <plans / reviews> of <mechanism> disagree: <A path> and <B path>. Pick the parsimonious design,
or merge the best of each. Say which parts of each you keep and why, what you defer, and the
smallest set of tests that would prove it. Rule on each disagreement explicitly.
```

## Morning report skeleton

```markdown
# Morning report, <date>: release readiness for <version>

## Go / no-go
**<Go / No-go>**, <one sentence>. Verdicts rest on `<frozen sha>`; <n> commits ahead of origin/main, none pushed, no tag.

<the scenario table, filled in>

### Final verdicts on `<sha>`
- Python: <n> passed, <n> failed. Ruff and mypy: <clean>.
- Swift, host: <n> passed, <n> failed.
- Sidecar: <hash>, fresh.
- Guest matrix: macOS <v> <result>; macOS <v> <result>.
- VM walk: <app build walked, how far it got> (or: no VM coverage, and why).

## Fixed tonight, and by whom
## Held out of the release, and why
## Owed to the owner
## Critique of the night
## Niggles filed in 100days
```

## Gallery skeleton

An `index.html` in a dated gallery folder, with the PNGs beside it. One figure per new surface. Light and dark side by side when the change is colour.

```html
<!doctype html><meta charset="utf-8"><title>What's new in <version></title>
<style>body{font:15px system-ui;margin:2rem;max-width:1100px}figure{margin:0 0 2.5rem}
img{max-width:100%;border:1px solid #ccc}figcaption{margin-top:.4rem}code{font-size:13px}</style>
<h1>What's new in <version>: things to see</h1>
<figure><img src="<file>.png" alt="<surface>">
<figcaption><b><surface></b>: <what's new, one line>. <code><sha></code> · keys <code><locale keys></code></figcaption></figure>
<h2>Not shown</h2><ul><li><surface>: <why the walk couldn't reach it></li></ul>
```
