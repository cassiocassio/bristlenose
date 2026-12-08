#!/usr/bin/env python3
"""Self-test for check-release-holds.py: drive every refusal red, and the passes green.

Each case builds a register in a scratch git repository (a main line plus a side
commit that is NOT in HEAD) and asserts the exit code AND the line that explains
it, so a case cannot pass on the wrong refusal. Then it pins the callers: the
checker is only a gate while build-all.sh and check-pkg-shippable.sh run it.

Run by tests/test_gate_selftests.py with the rest of the suite.
Exit: 0 every case behaved · 1 at least one did not.
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
CHECKER = HERE / "check-release-holds.py"

results: list[tuple[str, bool, str]] = []


def git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(repo), "-c", "user.email=t@example.invalid", "-c", "user.name=t", *args],
        capture_output=True, text=True, check=True,
    ).stdout.strip()


def make_repo(tmp: Path) -> tuple[Path, str, str]:
    repo = tmp / "repo"
    (repo / "bristlenose").mkdir(parents=True)
    (repo / "tests").mkdir()
    (repo / "bristlenose" / "__init__.py").write_text('__version__ = "9.8.7"\n', encoding="utf-8")
    (repo / "tests" / "test_pin.py").write_text("def test_x():\n    pass\n", encoding="utf-8")
    git(repo, "init", "-q", "-b", "main")
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "fix")
    fix = git(repo, "rev-parse", "HEAD")
    git(repo, "checkout", "-q", "-b", "side")
    (repo / "side.txt").write_text("x\n", encoding="utf-8")
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "side")
    side = git(repo, "rev-parse", "HEAD")
    git(repo, "checkout", "-q", "main")
    return repo, fix, side


def hold(**over: object) -> dict:
    h: dict = {
        "opened": "2026-12-08", "channels": ["app-store"], "why": "w",
        "closes_when": "c", "closed": None, "waived_for": None,
    }
    h.update(over)
    return h


def run(repo: Path, register: object, *extra: str) -> tuple[int, str]:
    reg = repo / "holds.json"
    reg.write_text(register if isinstance(register, str) else json.dumps(register), encoding="utf-8")
    r = subprocess.run(
        [sys.executable, str(CHECKER), "--root", str(repo), "--register", str(reg), *extra],
        capture_output=True, text=True, check=False,
    )
    return r.returncode, r.stdout + r.stderr


def case(name: str, repo: Path, register: object, want_code: int, want_text: str, *extra: str) -> None:
    if not extra:
        extra = ("--channel", "app-store")
    code, out = run(repo, register, *extra)
    ok = code == want_code and want_text in out
    results.append((name, ok, f"exit {code}, wanted {want_code} with {want_text!r}; output:\n{out}"))


def main() -> int:
    with tempfile.TemporaryDirectory() as t:
        repo, fix, side = make_repo(Path(t))
        good = {"commit": fix, "pinned_by": ["tests/test_pin.py"]}

        case("open hold refuses", repo, {"holds": {"h": hold()}}, 1, "HELD    h (open since")
        case("hold on another channel is ignored", repo,
             {"holds": {"h": hold(channels=["dmg"])}}, 0, "no holds on app-store")
        case("closed with fix in HEAD and an existing test passes", repo,
             {"holds": {"h": hold(closed=good)}}, 0, f"closed  h (fixed in {fix})")
        case("closing commit not in HEAD refuses", repo,
             {"holds": {"h": hold(closed={**good, "commit": side})}}, 1, "is not in HEAD")
        case("closing commit that does not exist refuses", repo,
             {"holds": {"h": hold(closed={**good, "commit": "deadbeef1"})}}, 1, "does not exist in this")
        case("closing commit that is not a sha refuses", repo,
             {"holds": {"h": hold(closed={**good, "commit": "HEAD"})}}, 1, "must be a commit sha")
        case("missing pinning test refuses", repo,
             {"holds": {"h": hold(closed={**good, "pinned_by": ["tests/nope.py"]})}}, 1,
             "pinning test tests/nope.py does not exist")
        case("empty pinned_by refuses", repo,
             {"holds": {"h": hold(closed={**good, "pinned_by": []})}}, 1, "must list at least one")
        case("closed as a bare flag refuses", repo,
             {"holds": {"h": hold(closed=True)}}, 1, "must be an object")
        case("waiver for this version passes", repo,
             {"holds": {"h": hold(waived_for={"version": "9.8.7", "why": "resubmit"})}}, 0,
             "waived  h for 9.8.7 only")
        case("waiver read against --version passes", repo,
             {"holds": {"h": hold(waived_for={"version": "1.2.3", "why": "resubmit"})}}, 0,
             "waived  h for 1.2.3 only", "--channel", "app-store", "--version", "1.2.3")
        case("waiver for another version refuses", repo,
             {"holds": {"h": hold(waived_for={"version": "9.8.6", "why": "old"})}}, 1, "HELD    h")
        case("waiver without a reason refuses", repo,
             {"holds": {"h": hold(waived_for={"version": "9.8.7"})}}, 1, "HELD    h")
        case("unreadable register fails closed", repo, "{not json", 2, "cannot read")
        case("hold without channels fails closed", repo,
             {"holds": {"h": {"why": "w"}}}, 2, "malformed")
        case("unknown channel is a usage error", repo, {"holds": {}}, 2, "unknown channel",
             "--channel", "app-stor")

    # The live register must parse: exit 0 (nothing holds) or 1 (held), never 2.
    r = subprocess.run([sys.executable, str(CHECKER), "--channel", "app-store"],
                       capture_output=True, text=True, check=False)
    results.append(("the live register parses", r.returncode in (0, 1), r.stdout + r.stderr))

    # Callers. A source-reading pin of the known-good shape: each caller runs the checker for
    # the app-store channel, and the uploader still runs the pkg gate as its precondition.
    call = 'scripts/check-release-holds.py" --channel app-store'
    for caller in ("desktop/scripts/build-all.sh", "desktop/scripts/check-pkg-shippable.sh"):
        src = (ROOT / caller).read_text(encoding="utf-8")
        results.append((f"{caller} runs the checker", call in src, f"no {call!r} in {caller}"))
    up = (ROOT / "desktop/scripts/upload-testflight.sh").read_text(encoding="utf-8")
    results.append(("upload-testflight.sh runs the pkg gate",
                    'GATE="$SCRIPT_DIR/check-pkg-shippable.sh"' in up and '"$GATE"' in up,
                    "upload-testflight.sh no longer runs check-pkg-shippable.sh"))

    failed = [r for r in results if not r[1]]
    for name, ok, detail in results:
        print(f"  {'✓' if ok else '✗'} {name}")
        if not ok:
            print("      " + detail.replace("\n", "\n      "))
    print(f"\n{len(results) - len(failed)} passed, {len(failed)} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
