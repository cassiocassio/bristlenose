"""The gulp is one design-system pattern on two surfaces (owner, 8 Dec 2026).

A destination acknowledges what was just put in it with one small
grow-and-settle ("Gulp" in ``docs/mockups/notebook-pulse-lab.html``). The web
draws it with ``atoms/gulp.css`` and the ``--bn-gulp-*`` tokens; the Mac's
native views with ``.gulp()`` in ``desktop/Bristlenose/Bristlenose/Gulp.swift``.
Pinned here:

- the two copies of the numbers agree (scale, durations, peak, lit strength,
  curve), read from both sources as ``tests/test_autocode_threshold_parity.py``
  does;
- the curve is applied through the ``animation`` shorthand and never inside
  the keyframes, where a ``var()`` timing function is dropped by Chromium and
  WebKit and the motion falls back to ``ease`` (measured in review,
  8 Dec 2026; the first version shipped that way);
- reduced motion swaps the movement for the lift, and the atom is registered.
"""

from __future__ import annotations

import re
from pathlib import Path

from bristlenose.stages.s12_render.theme_assets import _THEME_FILES

_ROOT = Path(__file__).parent.parent
_TOKENS = _ROOT / "bristlenose" / "theme" / "tokens.css"
_ATOM = _ROOT / "bristlenose" / "theme" / "atoms" / "gulp.css"
_SWIFT = _ROOT / "desktop" / "Bristlenose" / "Bristlenose" / "Gulp.swift"


def _css(path: Path) -> str:
    return re.sub(r"/\*.*?\*/", "", path.read_text(encoding="utf-8"), flags=re.DOTALL)


def _token(name: str) -> str:
    match = re.search(rf"^[ \t]*--{name}:[ \t]*([^;]+);", _css(_TOKENS), re.MULTILINE)
    assert match, f"--{name} not found in tokens.css: follow the rename, do not guess"
    return match.group(1).strip()


def _swift(name: str) -> float:
    match = re.search(
        rf"^[ \t]*static let {name}(?:[ \t]*:[ \t]*\w+)?[ \t]*=[ \t]*([0-9]+(?:\.[0-9]+)?)[ \t]*$",
        _SWIFT.read_text(encoding="utf-8"), re.MULTILINE)
    assert match, f"static let {name} = <number> not found in Gulp.swift: follow the rename"
    return float(match.group(1))


def _ms(value: str) -> float:
    match = re.fullmatch(r"([0-9]+(?:\.[0-9]+)?)ms", value)
    assert match, f"{value!r} is not a duration in ms"
    return float(match.group(1)) / 1000


def _keyframes(name: str) -> str:
    block = re.search(rf"@keyframes {name} \{{(.*?)\n\}}", _css(_ATOM), re.DOTALL)
    assert block, f"@keyframes {name} not found in atoms/gulp.css"
    return block.group(1)


def test_the_scale_is_one_number() -> None:
    assert float(_token("bn-gulp-scale")) == _swift("scale")


def test_the_durations_are_one_number() -> None:
    assert _ms(_token("bn-gulp-duration")) == _swift("duration")
    assert _ms(_token("bn-gulp-lit-duration")) == _swift("litDuration")


def test_the_lit_strength_is_one_number() -> None:
    mix = re.fullmatch(r"([0-9]+(?:\.[0-9]+)?)%", _token("bn-gulp-lit-mix"))
    assert mix, "--bn-gulp-lit-mix is a percentage"
    assert float(mix.group(1)) / 100 == _swift("litMix")


def test_both_keyframes_peak_where_the_mac_does() -> None:
    # A keyframe offset cannot be a custom property, so the web's peak is
    # written in the keyframes.
    peak = f"{round(_swift('peak') * 100)}%"
    assert re.findall(r"([0-9]+%)[ \t]*\{", _keyframes("bn-gulp")) == ["0%", peak, "100%"]
    assert re.findall(r"([0-9]+%)[ \t]*\{", _keyframes("bn-gulp-lit")) == [peak]


def test_the_curve_is_the_house_enter_on_both_surfaces() -> None:
    assert _token("bn-gulp-ease") == "cubic-bezier(0, 0, 0.2, 1)"
    swift = _SWIFT.read_text(encoding="utf-8")
    assert "UnitCurve.bezier(startControlPoint: UnitPoint(x: 0, y: 0)" in swift
    assert "endControlPoint: UnitPoint(x: 0.2, y: 1))" in swift


def test_the_curve_rides_the_shorthand_never_the_keyframes() -> None:
    for name in ("bn-gulp", "bn-gulp-lit"):
        assert "animation-timing-function" not in _keyframes(name), name
    shorthands = re.findall(r"animation:[ \t]*([^;]+);", _css(_ATOM))
    assert shorthands == [
        "bn-gulp var(--bn-gulp-duration) var(--bn-gulp-ease)",
        "bn-gulp-lit var(--bn-gulp-lit-duration) var(--bn-gulp-ease)",
    ]


def test_reduced_motion_lifts_and_does_not_move() -> None:
    css = _css(_ATOM)
    reduce = re.search(r"@media \(prefers-reduced-motion: reduce\) \{(.*)\}", css, re.DOTALL)
    assert reduce and "bn-gulp-lit" in reduce.group(1) and "transform" not in reduce.group(1)
    assert "transform" not in _keyframes("bn-gulp-lit")


def test_the_atom_is_in_the_theme() -> None:
    assert "atoms/gulp.css" in _THEME_FILES
