# Agent instructions for Bristlenose (cross-harness)

This is the entry point for any coding agent that isn't Claude Code (Codex and
others); Claude Code starts at `CLAUDE.md`. The two files share one set of
rules and must not disagree: `CLAUDE.md` holds the repository conventions and
the shared handoff rules (§ Session-end housekeeping), this file holds the
workflow for harnesses without Claude's slash commands. If they conflict,
`CLAUDE.md` wins; fix the other one in the same commit.

Read `CLAUDE.md` for repository conventions and the relevant directory's
`CLAUDE.md` before working there. The workflows in `.claude/skills/` apply to
Codex too: read their `SKILL.md` files and follow them using the available tools.
They contain BN-specific setup and close-out knowledge; do not replace them
with a generic branch/worktree routine.

**Before changing anything Bristlenose persists** (a migration under
`bristlenose/server/alembic/versions/`, `bristlenose/server/models.py`, a JSON or
YAML file a later build reads, or anything that reads a study's database), read
`docs/design-schema-evolution.md`: the promise, the rules and the test apparatus.
Claude Code gets this as a hook when it first edits such a file; you get it here.
Start a migration with `scripts/new-migration.py`, never edit a released one, and
treat a red `tests/test_study_upgrade_corpus.py` as a wrong change, never a wrong
fixture.

## Shared checkout is the default

Ordinary work belongs in the established main checkout (the maintainer's is
`/Users/cassio/Code/bristlenose`; in a cloud session it is the clone you were
given), normally on `main`, using its working environment.
This is a solo-owner project with parallel agent sessions. Working concurrently
on mostly different files is intentional. A dirty tree or another active session
is not by itself a reason to create a branch or worktree.

- Inspect the current directory, branch, status, and relevant diffs first.
- Coordinate ownership of files or individual hunks when work overlaps. Preserve
  other sessions' changes and stage only the work you own.
- Never switch the shared checkout's branch, stash/reset its changes, or move
  other sessions' work merely to make your task easier. If it is currently on a
  non-main branch, establish the existing task context before any Git mutation;
  do not automatically switch it back to main.
- Coordinate builds and app launches as well as source edits. Concurrent Xcode
  builds and multiple app instances can interfere even when source files differ.
- Use frequent, scoped green checkpoints when committing is authorized. Do not
  sweep unrelated changes into a checkpoint or push without authorization.

## Read the matching lifecycle skill before acting

| Situation | Canonical workflow |
| --- | --- |
| Start ordinary work in the shared checkout | `.claude/skills/new-feature/SKILL.md` |
| Finish that work on trunk | `.claude/skills/close-feature/SKILL.md` |
| Create or prepare an isolated branch/worktree | `.claude/skills/new-branch/SKILL.md` |
| Archive an integrated worktree branch | `.claude/skills/close-branch/SKILL.md` |
| Wrap a session, including verification and durable handoff | `.claude/skills/end-session/SKILL.md` |

The index is `.claude/skills/WORKFLOW.md`. Read the selected skill completely,
including its prerequisites, verification gates, and recovery steps. Claude
slash-command syntax need not be available in Codex: execute the documented
workflow with Codex tools, respecting user authorization and tool constraints.
Reading a skill does not itself authorize a merge, push, deletion, or branch
switch. Resolve routes from current Git/worktree state, not stale task metadata.

## Isolation is an exception with a complete lifecycle

Use an isolated environment when the user requests it, two environments must
remain live independently, overlapping work would otherwise clobber the shared
checkout, a multi-day task requires a separately shippable main, or an experiment
needs isolation. Explain the concrete reason. Parallel agents working on separate
files do not automatically meet that threshold.

Before creating a worktree, read both `new-branch` and `close-branch`. Follow the
setup skill rather than handing the user a bare checkout: pinned Python and
verified extras, frontend dependencies/build, shared trial-data links, desktop
resource links, bundle-aware sidecar copy with `ditto`, build-info generation
before first Xcode open, smoke checks, setup sentinel, and branch tracking.
Consult the skill's current details instead of duplicating its commands here.

At completion, verify/document the branch and integrate into the intended base
under the authorized workflow. Then follow `close-branch`: its actual steps
require merge verification before archival, check uncommitted work and the
`end-session` sign-off, preserve the local directory with an archive marker,
and update `docs/BRANCHES.md`. Do not assume its shorthand description performs
the merge. Resolve actual worktree paths from Git and the branch registry;
Codex-managed paths need not match the skill's example directory names.

For Swift changes, use `desktop/scripts/test-swift.sh` for the authoritative
local suite verdict. A compiler warning mentioning "exit code 0" is not a build
or test verdict. Follow each lifecycle skill's remaining checks for the scope.

**Iona** is the external drive (`/Volumes/Iona`, 1.8 TB APFS) that holds the Tart macOS VMs (`TART_HOME=/Volumes/Iona/tart`: `walk27-base`, `sequoia`, `tahoe`, plus walk baselines and evidence). When the owner says "Iona", that is the drive, never a machine: the nightly Swift matrix and the guest walk (`desktop/scripts/guest-matrix.sh`, `desktop/scripts/guest-walk/`, `docs/design-guest-walk.md`) need it mounted, and their config is `/Volumes/Iona/tart/guest-matrix.conf`. Check `ls /Volumes/Iona`; if it is absent, say so rather than running Tart against the default home.
