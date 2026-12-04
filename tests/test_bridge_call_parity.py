"""Every call the Mac makes into the report names a method the report installs.

The Mac reaches the report through `window.__bristlenose.<method>(…)`
(`frontend/src/shims/bridge.ts`, `installBridge`), always as
`window.__bristlenose?.<method>?.(…)`. The optional chaining is deliberate (an
older report simply ignores a newer call), and it is also why a misspelt name
fails silently: the call does nothing and nothing says so. A renamed project
whose report kept its old name would look exactly like that
(docs/design-project-name.md §3).

Reads both sources; no build needed.
"""

from __future__ import annotations

import re
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
_SWIFT = _ROOT / "desktop" / "Bristlenose" / "Bristlenose"
_BRIDGE_TS = _ROOT / "frontend" / "src" / "shims" / "bridge.ts"


def _swift_calls() -> set[str]:
    calls: set[str] = set()
    for path in _SWIFT.rglob("*.swift"):
        text = path.read_text(encoding="utf-8")
        calls.update(re.findall(r"__bristlenose\??\.([A-Za-z]+)", text))
    return calls


def _installed() -> set[str]:
    text = _BRIDGE_TS.read_text(encoding="utf-8")
    body = text[text.index("export function installBridge"):text.index("__bristlenose = ns")]
    # The namespace's methods sit at four spaces: `    name(args): T {`.
    return set(re.findall(r"^    ([A-Za-z]+)\(", body, flags=re.MULTILINE))


def test_the_sweep_finds_calls_and_methods() -> None:
    # A regex that stops matching would pass the test below by finding nothing.
    assert "setLocale" in _swift_calls()
    assert "setLocale" in _installed()


def test_every_swift_call_names_an_installed_method() -> None:
    missing = _swift_calls() - _installed()
    assert not missing, f"the Mac calls bridge methods the report does not install: {sorted(missing)}"


def test_the_mac_tells_the_report_about_a_rename() -> None:
    assert "projectRenamed" in _swift_calls()
