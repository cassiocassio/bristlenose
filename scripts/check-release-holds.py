#!/usr/bin/env python3
"""Release holds: refuse a release channel while a named defect is unfixed.

WHY THIS EXISTS

On 8 Dec 2026 the owner ruled that no further build goes to Apple (TestFlight or the
Mac App Store) until a study from every earlier version opens and upgrades in the new
one, silently and with all its work. A ruling held in memory is the one forgotten on
the night of a release, so it lives in docs/testing/release-holds.json and this script
refuses the channel while the hold is open.

WHAT CLOSES A HOLD

Not a flag. A hold closes by naming, under "closed":
  commit     the fixing commit; it must exist and be an ancestor of HEAD, so the
             build being made actually contains the fix
  pinned_by  one or more test files that pin the fix; each must exist on disk
If either is missing or wrong, the hold still holds and the reason is printed.

"waived_for" lets exactly one version through an open hold (an App Review
resubmission of an unrelated fix, say): {"version": "X.Y.Z", "why": "..."}. It
matches the shipping version exactly, so it stops applying at the next bump.

CALLERS (a gate nothing calls is a comment):
  desktop/scripts/build-all.sh          pre-flight, signed builds only
  desktop/scripts/check-pkg-shippable.sh  row 3b, the precondition inside
                                        upload-testflight.sh
Not covered: an archive made and distributed from Xcode's Organizer, which runs
neither script.

Usage:
  check-release-holds.py --channel app-store [--version X.Y.Z]
                         [--register PATH] [--root PATH]
  --version defaults to __version__ in bristlenose/__init__.py.

Exit: 0 nothing holds this channel · 1 held · 2 usage or unreadable register
(the callers treat any non-zero as a refusal, so a broken register fails closed).
Standard library only, Python 3.9+ (Xcode's python3).
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

CHANNELS = ("app-store",)
_ROOT = Path(__file__).resolve().parent.parent


def _tree_version(root: Path) -> str:
    text = (root / "bristlenose" / "__init__.py").read_text(encoding="utf-8")
    m = re.search(r'^__version__\s*=\s*"([^"]+)"', text, re.MULTILINE)
    if not m:
        raise ValueError("no __version__ in bristlenose/__init__.py")
    return m.group(1)


def _git(root: Path, *args: str) -> bool:
    try:
        r = subprocess.run(
            ["git", "-C", str(root), *args],
            capture_output=True, text=True, check=False, timeout=30,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return r.returncode == 0


def _closure_problems(root: Path, closed: object) -> list[str]:
    """Why a hold's "closed" record does not close it; empty means it does."""
    if not isinstance(closed, dict):
        return ["'closed' must be an object with 'commit' and 'pinned_by'"]
    problems: list[str] = []
    commit = closed.get("commit")
    if not isinstance(commit, str) or not re.fullmatch(r"[0-9a-f]{7,40}", commit):
        problems.append("'closed.commit' must be a commit sha")
    elif not _git(root, "cat-file", "-e", f"{commit}^{{commit}}"):
        problems.append(f"commit {commit} does not exist in this repository")
    elif not _git(root, "merge-base", "--is-ancestor", commit, "HEAD"):
        problems.append(f"commit {commit} is not in HEAD, so this build lacks the fix")
    pinned = closed.get("pinned_by")
    if not isinstance(pinned, list) or not pinned or not all(isinstance(p, str) for p in pinned):
        problems.append("'closed.pinned_by' must list at least one test file")
    else:
        for p in pinned:
            if not (root / p).is_file():
                problems.append(f"pinning test {p} does not exist")
    return problems


def check(register: Path, root: Path, channel: str, version: str) -> tuple[int, list[str]]:
    try:
        data = json.loads(register.read_text(encoding="utf-8"))
        holds = data["holds"]
        if not isinstance(holds, dict):
            raise TypeError("'holds' is not an object")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return 2, [f"cannot read {register}: {exc}"]

    lines: list[str] = []
    held = False
    for hold_id, hold in holds.items():
        if not isinstance(hold, dict) or not isinstance(hold.get("channels"), list):
            return 2, [f"hold {hold_id!r} is malformed (needs a 'channels' list)"]
        if channel not in hold["channels"]:
            continue
        closed = hold.get("closed")
        if closed is not None:
            problems = _closure_problems(root, closed)
            if not problems:
                lines.append(f"closed  {hold_id} (fixed in {closed['commit']})")
                continue
            lines.append(f"HELD    {hold_id}: its 'closed' record does not close it:")
            lines.extend(f"          - {p}" for p in problems)
            held = True
            continue
        waiver = hold.get("waived_for")
        if isinstance(waiver, dict) and waiver.get("version") == version and waiver.get("why"):
            lines.append(f"waived  {hold_id} for {version} only: {waiver['why']}")
            continue
        lines.append(f"HELD    {hold_id} (open since {hold.get('opened', '?')})")
        lines.append(f"          why: {hold.get('why', '?')}")
        lines.append(f"          closes when: {hold.get('closes_when', '?')}")
        lines.append(f"          record the fix under 'closed' in {register.name}")
        held = True
    return (1 if held else 0), lines


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--channel", required=True)
    ap.add_argument("--version")
    ap.add_argument("--root", type=Path, default=_ROOT)
    ap.add_argument("--register", type=Path)
    args = ap.parse_args(argv)
    if args.channel not in CHANNELS:
        print(f"unknown channel {args.channel!r}; known: {', '.join(CHANNELS)}", file=sys.stderr)
        return 2
    register = args.register or args.root / "docs" / "testing" / "release-holds.json"
    try:
        version = args.version or _tree_version(args.root)
    except (OSError, ValueError) as exc:
        print(f"cannot read the version: {exc}", file=sys.stderr)
        return 2
    code, lines = check(register, args.root, args.channel, version)
    stream = sys.stdout if code == 0 else sys.stderr
    for line in lines:
        print(line, file=stream)
    if code == 0 and not lines:
        print(f"no holds on {args.channel}", file=stream)
    return code


if __name__ == "__main__":
    sys.exit(main())
