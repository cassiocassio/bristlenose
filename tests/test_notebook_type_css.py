"""The Notebook's type stylesheet (docs/design-notebook-type-menu.md §4, §5).

Two things would go wrong silently: the leading rule drifting from the values
the design table promises, and a rule reaching past the researcher's writing
into Bristlenose's own elements (the cards above all). The formula is read from
the stylesheet and evaluated here, so a change to a coefficient moves these
numbers; a web test cannot read the CSS (the runner stubs CSS imports).
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

CSS = (
    Path(__file__).resolve().parent.parent / "frontend" / "src" / "islands" / "notebook" / "notebook-type.css"
).read_text(encoding="utf-8")
BODY = re.sub(r"/\*.*?\*/", "", CSS, flags=re.S)


def _leading(cpl: float, xh: float, size: float) -> float:
    rule = re.search(r"--bn-nb-leading:\s*clamp\(\s*([\d.]+),\s*calc\((.*?)\),\s*([\d.]+)\s*\);", BODY, re.S)
    assert rule, "no leading rule in notebook-type.css"
    lo, expr, hi = float(rule.group(1)), rule.group(2), float(rule.group(3))
    expr = (
        expr.replace("var(--bn-nb-cpl)", repr(cpl))
        .replace("var(--bn-nb-xh)", repr(xh))
        .replace("var(--bn-nb-size-px)", repr(size))
    )
    assert re.fullmatch(r"[\d\s.+\-*/()]+", expr), f"unexpected term in the leading rule: {expr}"
    return min(hi, max(lo, eval(" ".join(expr.split()))))  # noqa: S307 - digits and operators only, checked above


@pytest.mark.parametrize(
    ("cpl", "xh", "size", "expected"),
    [
        (77, 0.481, 19, 1.50),  # the tuned page: Georgia, 19 px, a full 36 em column
        (60, 0.481, 19, 1.415),  # a 720 px pane
        (46, 0.481, 19, 1.35),  # a narrow window: the floor
        (58, 0.481, 21, 1.395),  # Large in a middling window
        (76, 0.508, 19, 1.522),  # Sans Serif, San Francisco
    ],
)
def test_the_leading_rule_gives_the_design_table(cpl: float, xh: float, size: float, expected: float) -> None:
    assert _leading(cpl, xh, size) == pytest.approx(expected, abs=0.002)


def test_the_defaults_are_the_tuned_page() -> None:
    defaults = dict(re.findall(r"(--bn-nb-(?:cpl|xh|size-px)):\s*([\d.]+);", BODY))
    assert defaults == {"--bn-nb-cpl": "77", "--bn-nb-xh": "0.481", "--bn-nb-size-px": "19"}
    assert _leading(77, 0.481, 19) == pytest.approx(1.5)


def test_every_rule_reaches_only_the_writing() -> None:
    selectors = [s.strip() for block in re.findall(r"([^{}]+)\{", BODY) for s in block.split(",")]
    allowed = re.compile(
        r'^(html|html \.bn-notebook|html\[data-bn-nb-font="[a-z]+"\] \.bn-nb-doc|\.bn-nb-type-aa)$'
    )
    assert selectors, "no rules found"
    assert [s for s in selectors if not allowed.match(s)] == []
    assert "bn-nb-evidence" not in BODY  # the cards keep their own type


def _size_px(s: float) -> float:
    rule = re.search(r"--bn-nb-size:\s*calc\(\s*([\d.]+)rem\s*\+\s*var\(--bn-nb-size-s,\s*([\d.]+)\)\s*\*\s*([\d.]+)rem\s*\);", BODY)
    assert rule, "no continuous size rule in notebook-type.css"
    base, default, span = (float(g) for g in rule.groups())
    assert default == 0.5  # before the store loads: Medium
    return (base + s * span) * 16


def test_text_size_is_continuous_with_the_stops_at_17_19_21() -> None:
    assert _size_px(0) == pytest.approx(17)  # Small
    assert _size_px(0.5) == pytest.approx(19)  # Medium, notebook.css's tuned 1.1875rem
    assert _size_px(1) == pytest.approx(21)  # Large
    assert _size_px(0.25) == pytest.approx(18)  # anywhere between, not only the stops

