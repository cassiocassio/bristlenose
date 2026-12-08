"""The notebook's gutter + is at least 24 px, and the code and the stylesheet agree.

WCAG 2.5.8 (Target Size, Minimum): a control smaller than 24 px may rely on
spacing instead, but the + sits too near the block's grip for that, so it must
be 24 px itself (accessibility review, 6 Dec 2026). `GutterPlus.tsx` places the
+ by `PLUS_SIZE` (pixels); `notebook.css` draws it (`.bn-nb-plus`, in rem). A
change to one without the other would place the + off its own drawing.

Read from source because the frontend's test setup stubs CSS imported from
`src/`, so a vitest cannot see the stylesheet.
"""

from __future__ import annotations

import re
from pathlib import Path

NOTEBOOK = Path(__file__).resolve().parent.parent / "frontend" / "src" / "islands" / "notebook"


def _plus_size_px() -> int:
    source = (NOTEBOOK / "GutterPlus.tsx").read_text(encoding="utf-8")
    match = re.search(r"^(?:export )?const PLUS_SIZE = (\d+);", source, re.M)
    assert match, "GutterPlus.tsx no longer declares PLUS_SIZE"
    return int(match.group(1))


def _plus_rule() -> str:
    css = (NOTEBOOK / "notebook.css").read_text(encoding="utf-8")
    match = re.search(r"^\.bn-nb-plus \{([^}]*)\}", css, re.M)
    assert match, "notebook.css no longer has a .bn-nb-plus rule"
    return match.group(1)


def _rem_px(rule: str, prop: str) -> float:
    match = re.search(rf"^\s*{prop}: ([\d.]+)rem;", rule, re.M)
    assert match, f".bn-nb-plus does not set {prop} in rem"
    return float(match.group(1)) * 16


def test_the_plus_is_at_least_24px() -> None:
    assert _plus_size_px() >= 24


def test_the_code_places_the_plus_by_the_size_the_stylesheet_draws() -> None:
    rule = _plus_rule()
    assert _rem_px(rule, "inline-size") == _plus_size_px()
    assert _rem_px(rule, "block-size") == _plus_size_px()


def _const(name: str) -> int:
    source = (NOTEBOOK / "GutterPlus.tsx").read_text(encoding="utf-8")
    match = re.search(rf"^(?:export )?const {name} = (\d+);", source, re.M)
    assert match, f"GutterPlus.tsx no longer declares {name}"
    return int(match.group(1))


def _grip_rule() -> str:
    css = (NOTEBOOK / "notebook.css").read_text(encoding="utf-8")
    match = re.search(r"^\.bn-nb-grip \{([^}]*)\}", css, re.M)
    assert match, "notebook.css no longer has a .bn-nb-grip rule"
    return match.group(1)


def test_a_text_blocks_grip_is_placed_where_a_cards_is_drawn() -> None:
    """A card's grip is placed by notebook.css; a text block's by GutterPlus.tsx
    (8 Dec 2026, the grip lab's "As built": 24 px wide, 8 px off the page)."""
    rule = _grip_rule()
    width = _rem_px(rule, "inline-size")
    assert width == _const("GRIP_WIDTH")
    match = re.search(r"^\s*inset-inline-start: calc\(-1 \* \(([\d.]+)rem \+ ([\d.]+)rem\)\);", rule, re.M)
    assert match, ".bn-nb-grip no longer stands off the card by width + edge, in rem"
    assert float(match.group(1)) * 16 == width
    assert float(match.group(2)) * 16 == _const("GRIP_EDGE")
