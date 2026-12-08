"""The Notebook row's gulp is one curve on two surfaces (owner, 8 Dec 2026).

When something is added to the notebook, the web report's Notebook tab and the
Mac app's Notebook rail row both gulp: grow, peak at 30 %, settle, and under
Reduce Motion lift their ink instead ("Gulp" in
``docs/mockups/notebook-pulse-lab.html``). The web reads the ``--bn-eaten-*``
tokens (``bristlenose/theme/tokens.css``, keyframes in
``organisms/global-nav.css``); the Mac reads ``EatenPulse`` in
``desktop/Bristlenose/Bristlenose/LensRail.swift``. Retuning one without the
other is how the two would part, so this reads both sources, as
``tests/test_autocode_threshold_parity.py`` does for its two copies.
"""

from __future__ import annotations

import re
from pathlib import Path

_ROOT = Path(__file__).parent.parent
_TOKENS = _ROOT / "bristlenose" / "theme" / "tokens.css"
_NAV = _ROOT / "bristlenose" / "theme" / "organisms" / "global-nav.css"
_SWIFT = _ROOT / "desktop" / "Bristlenose" / "Bristlenose" / "LensRail.swift"


def _token(name: str) -> str:
    match = re.search(rf"^[ \t]*--{name}:[ \t]*([^;]+);", _TOKENS.read_text(encoding="utf-8"), re.MULTILINE)
    assert match, f"--{name} not found in tokens.css: follow the rename, do not guess"
    return match.group(1).strip()


def _swift(name: str) -> float:
    match = re.search(
        rf"^[ \t]*static let {name}(?:[ \t]*:[ \t]*\w+)?[ \t]*=[ \t]*([0-9]+(?:\.[0-9]+)?)[ \t]*$",
        _SWIFT.read_text(encoding="utf-8"), re.MULTILINE)
    assert match, f"static let {name} = <number> not found in LensRail.swift: follow the rename"
    return float(match.group(1))


def _ms(value: str) -> float:
    match = re.fullmatch(r"([0-9]+(?:\.[0-9]+)?)ms", value)
    assert match, f"{value!r} is not a duration in ms"
    return float(match.group(1)) / 1000


def test_the_scale_is_one_number() -> None:
    assert float(_token("bn-eaten-scale")) == _swift("scale")


def test_the_durations_are_one_number() -> None:
    assert _ms(_token("bn-eaten-duration")) == _swift("duration")
    assert _ms(_token("bn-eaten-highlight-duration")) == _swift("highlightDuration")


def test_the_highlight_strength_is_one_number() -> None:
    mix = re.fullmatch(r"([0-9]+(?:\.[0-9]+)?)%", _token("bn-eaten-highlight-mix"))
    assert mix, "--bn-eaten-highlight-mix is a percentage"
    assert float(mix.group(1)) / 100 == _swift("highlightMix")


def test_the_peak_is_where_both_keyframes_turn() -> None:
    # A keyframe offset cannot be a custom property, so the web's peak is
    # written in the keyframes: each of the two must turn at the Mac's peak.
    nav = _NAV.read_text(encoding="utf-8")
    peak = f"{round(_swift('peak') * 100)}%"
    for name in ("bn-eaten", "bn-eaten-highlight"):
        block = re.search(rf"@keyframes {name} \{{(.*?)\n\}}", nav, re.DOTALL)
        assert block, f"@keyframes {name} not found in global-nav.css"
        offsets = re.findall(r"^[ \t]*([0-9]+%)[ \t]*\{", block.group(1), re.MULTILINE)
        assert offsets[:2] == ["0%", peak], f"{name} turns at {offsets[1:2]}, not {peak}"


def test_the_curve_is_the_house_enter() -> None:
    assert _token("bn-eaten-ease") == "cubic-bezier(0, 0, 0.2, 1)"
    swift = _SWIFT.read_text(encoding="utf-8")
    assert "startControlPoint: UnitPoint(x: 0, y: 0)" in swift
    assert "endControlPoint: UnitPoint(x: 0.2, y: 1)" in swift
