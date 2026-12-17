---
name: sync-board
description: Bidirectional sync between 100days.md and GitHub Projects board — strikethrough Done items, create new cards, backfill Sprint tags
model: haiku
disable-model-invocation: false
user-invocable: true
allowed-tools: Bash, Read, Edit
---

Sync the 100-day launch inventory (`docs/private/100days.md`) with the GitHub Projects board (Bristlenose Roadmap).

Two modes, selected by argument `$0`:

- **`/sync-board`** (no argument) — bidirectional sync: board→doc strikethrough + doc→board new cards + doc→board sprint backfill
- **`/sync-board mark-done BL-1412 "Item 2" ...`** — move specific items to Done on the board and strike through in the doc. Use when you've verified items are complete by reading the code. Prefer row IDs: an ID is exact, and a title fragment that matches more than one card is refused

## Which script

Run the **home-serve copy** of the script, from the main repo root, with the repo's venv (bare `python3` here is a broken stub that exits 0 silently):

```bash
cd /Users/cassio/Code/bristlenose
/Users/cassio/Code/bristlenose/.venv/bin/python /Users/cassio/Code/bn-home-serve/scripts/sync_100days.py
```

That copy writes `100days.md` through `wave_io`, under the same lock the wave dashboard holds, and it is the only one that knows row IDs (`{BL-1412}`, `scripts/backlog_ids.py`). The copy at `scripts/sync_100days.py` on `main` writes without a lock and knows no IDs: don't use it until the `home-serve` branch lands on `main`. Its `FILE` is relative, so the working folder must be the main repo root.

## Row IDs come first

Every row carries its own ID at the end of its first line, `{BL-1412}`. Rows that a session added by hand don't have one yet. Give them one before anything else (offline, it never asks the board):

```bash
/Users/cassio/Code/bristlenose/.venv/bin/python /Users/cassio/Code/bn-home-serve/scripts/sync_100days.py ids            # dry run: which rows would get one
/Users/cassio/Code/bristlenose/.venv/bin/python /Users/cassio/Code/bn-home-serve/scripts/sync_100days.py ids --apply    # write them: locked, backed up, re-read first
```

The dry run of the default sync also says how many rows still lack an ID, and names any ID that two rows share. `ids --apply` gives the later of the two a fresh ID.

## Mode: default (bidirectional)

Run the unified sync script:

```bash
cd /Users/cassio/Code/bristlenose
/Users/cassio/Code/bristlenose/.venv/bin/python /Users/cassio/Code/bn-home-serve/scripts/sync_100days.py
```

Review the dry-run output with the user. If changes look correct, apply:

```bash
/Users/cassio/Code/bristlenose/.venv/bin/python /Users/cassio/Code/bn-home-serve/scripts/sync_100days.py --apply
```

Report what changed in each direction:
- Board → doc: items struck through or un-struck
- Doc → board: new cards created (with Kind, Priority, Sprint fields)
- Doc → board: Sprint field backfilled on existing cards

## Mode: mark-done (code-verified → board + doc)

The remaining arguments after `mark-done` are row IDs (`BL-1412`; the `BL-` is required, because a bare number like a year is a title) or title fragments. Run:

```bash
cd /Users/cassio/Code/bristlenose
/Users/cassio/Code/bristlenose/.venv/bin/python /Users/cassio/Code/bn-home-serve/scripts/sync_100days.py mark-done BL-1412 "Item title 2"
```

Review the dry-run output. If correct, apply:

```bash
/Users/cassio/Code/bristlenose/.venv/bin/python /Users/cassio/Code/bn-home-serve/scripts/sync_100days.py mark-done --apply BL-1412 "Item title 2"
```

- **An ID** strikes exactly that row, and moves the one card whose title is that row's title.
- **A title fragment** must match exactly one card.
- **Anything unclear stops the whole call:** nothing is written and no card moves, the output says why and what to do, and the exit status is 1. Ask the owner rather than working around it. It stops on:
  - a fragment that matches several cards;
  - a title that several rows share (the board joins by title, so the next sync would strike them all);
  - a row with no card (the next sync would undo the strike; strike it by hand as `- ~~**T**~~`, which the sync leaves alone);
  - a demoted `~~[S3]~~` row, or one with no bold title;
  - a row carrying two IDs, or an ID on two rows.

Report what was moved to Done and what was struck through. Items already Done on the board are skipped (but still struck through in the doc if not already).

## Notes

- The board is at: https://github.com/users/cassiocassio/projects/1
- Project ID: `PVT_kwHOAEYXlM4BORbY`
- Status field ID: `PVTSSF_lAHOAEYXlM4BORbYzg9Becg`
- 100days.md is in `docs/private/` (gitignored — contains names and value judgements)
- Sprint tags in 100days.md use the format `[S1]`–`[S6]` before the bold title
- The board sync still joins rows to cards by normalised title (lowercase, no punctuation). Row IDs live in the file only and never on the board (owner, 17 Dec 2026: the board is a sync target, not something to invest in). Plan: `docs/private/plan-100days-row-ids.md`
- **The default sync trusts the board, so it unstrikes a doc strike whose card isn't Done.** Striking a row by hand in the doc (a verified fix, an umbrella closed as superseded) doesn't move its card; the next `--apply` then removes the strike. Run `mark-done "<title>"` for every hand strike before a default apply, and read the dry run's `UNSTRIKE:` lines first. It also reads a *partial* strike in a title (`**~~A~~ + B**`) as struck. The Keychain row (`~~Keychain ACL prompt at launch~~ + Settings open`) is a deliberate half-strike over an open card: keep it out of applies, or put the line back afterwards (19 Oct 2026, when an apply would have unstruck four rows)
- There is no `done` argument. Anything other than `mark-done` as the first argument runs the default sync
- The script is the home-serve copy of `scripts/sync_100days.py` (tests in that worktree: `tests/test_sync_100days.py`, `tests/test_sync_100days_wave.py`, `tests/test_backlog_ids.py`)
- Old single-direction scripts (`sync-100days-status.py`, `sync-100days-new.py`, `sync-100days-mark-done.py`) are deprecated — do not use
