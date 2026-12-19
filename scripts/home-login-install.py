#!/usr/bin/env python3
"""Install or remove the two login agents that keep the home page on http://localhost:8686/.

    python3 scripts/home-login-install.py            # show what it would write
    python3 scripts/home-login-install.py --install  # write the plists and load them
    python3 scripts/home-login-install.py --remove   # unload and delete them

Two LaunchAgents, both per-user (no admin, no root, nothing system-wide):
  com.cassio.bristlenose-home-serve    runs scripts/home-serve.py at login and keeps it up
  com.cassio.bristlenose-home-refresh  runs scripts/home.py --no-open at login and every hour; the command
                                       itself skips any job whose data is still fresh

Both run with Homebrew's python3 (stdlib only) from the checkout the installer is run in, so run it from the
main checkout. They write their output to ~/bristlenose-home/*.log (launchd creates these with the default
mode; the folder is 0700).
"""

from __future__ import annotations

import os
import plistlib
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
HOME = Path.home()
AGENTS = HOME / "Library" / "LaunchAgents"
LOGS = HOME / "bristlenose-home"
SERVE, REFRESH = "com.cassio.bristlenose-home-serve", "com.cassio.bristlenose-home-refresh"


def python() -> str:
    for cand in (Path("/opt/homebrew/bin/python3"), Path("/usr/bin/python3")):   # stdlib only: no venv, no .pth files
        if cand.exists():
            return str(cand.absolute())
    return sys.executable


def plists() -> dict[str, dict]:
    py = python()
    base_env = {"PATH": "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"}
    return {
        SERVE: {
            "Label": SERVE,
            "ProgramArguments": [py, "-I", str(REPO / "scripts" / "home-serve.py")],
            "RunAtLoad": True,
            "KeepAlive": True,
            "ThrottleInterval": 30,
            "ProcessType": "Background",
            "EnvironmentVariables": base_env,
            "StandardOutPath": str(LOGS / "serve.log"),
            "StandardErrorPath": str(LOGS / "serve.log"),
        },
        REFRESH: {
            "Label": REFRESH,
            "ProgramArguments": [py, str(REPO / "scripts" / "home.py"), "--no-open"],
            "WorkingDirectory": str(REPO),
            "RunAtLoad": True,
            "StartInterval": 3600,
            "ProcessType": "Background",
            "LowPriorityIO": True,
            "EnvironmentVariables": base_env,
            "StandardOutPath": str(LOGS / "refresh.log"),
            "StandardErrorPath": str(LOGS / "refresh.log"),
        },
    }


def launchctl(*args: str) -> int:
    return subprocess.run(["launchctl", *args], capture_output=True, text=True).returncode


def main() -> int:
    args = sys.argv[1:]
    if args not in ([], ["--install"], ["--remove"]):
        print(__doc__)
        return 2
    uid = os.getuid()
    domain = f"gui/{uid}"
    if args == ["--remove"]:
        for label in (SERVE, REFRESH):
            launchctl("bootout", f"{domain}/{label}")
            (AGENTS / f"{label}.plist").unlink(missing_ok=True)
            print(f"removed {label}")
        return 0
    if not args:
        for label, p in plists().items():
            print(f"would write {AGENTS / (label + '.plist')}")
            print("  " + " ".join(p["ProgramArguments"]))
        return 0
    LOGS.mkdir(mode=0o700, parents=True, exist_ok=True)
    AGENTS.mkdir(parents=True, exist_ok=True)
    for label, p in plists().items():
        path = AGENTS / f"{label}.plist"
        fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o644)
        with os.fdopen(fd, "wb") as fh:
            plistlib.dump(p, fh)
        launchctl("bootout", f"{domain}/{label}")          # replace a loaded older copy; not an error if absent
        rc = launchctl("bootstrap", domain, str(path))
        print(f"{'loaded' if rc == 0 else 'FAILED to load'} {label}")
        if rc != 0:
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
