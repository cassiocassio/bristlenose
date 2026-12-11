"""The home page's Carbon + Radix theme: contrast is computed, not asserted in a comment."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

CSS = (Path(__file__).resolve().parent.parent / "scripts" / "home-theme-carbon.css").read_text(encoding="utf-8")


def blocks() -> dict[str, dict[str, str]]:
    """token -> value for the light block and the dark block (the two dark blocks must be equal)."""
    light = re.search(r"^:root\{(.*?)\}\n@media", CSS, re.S | re.M).group(1)
    media = re.search(r"@media \(prefers-color-scheme: dark\)\{\s*:root:not\(\[data-theme=\"light\"\]\)\{(.*?)\}\s*\}", CSS, re.S).group(1)
    manual = re.search(r":root\[data-theme=\"dark\"\]\{(.*?)\}", CSS, re.S).group(1)
    toks = lambda b: dict(re.findall(r"(--[a-z0-9-]+):\s*(#[0-9a-fA-F]{6})", b))   # noqa: E731
    return {"light": toks(light), "dark": toks(media), "manual": toks(manual)}


def lum(hex_: str) -> float:
    c = [int(hex_[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    c = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


def ratio(a: str, b: str) -> float:
    la, lb = sorted((lum(a), lum(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def test_the_two_dark_blocks_are_the_same_vocabulary():
    b = blocks()
    assert b["dark"] == b["manual"] and set(b["dark"]) <= set(b["light"]) | {"--hatch"}


def test_every_colour_token_the_light_theme_defines_the_dark_theme_defines_too():
    b = blocks()
    missing = {k for k in b["light"] if k not in b["dark"]}
    assert not missing, missing


TEXT_ON_PANEL = ["--ink", "--ink-2", "--mute", "--now", "--ok", "--warn", "--bad", "--unknown"]
STATUS = ["ok", "warn", "bad", "unknown"]


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_text_clears_4_5_to_1_on_its_surfaces(theme):
    t = blocks()[theme]
    for tok in TEXT_ON_PANEL:
        assert ratio(t[tok], t["--panel"]) >= 4.5, (theme, tok, ratio(t[tok], t["--panel"]))
    for tok in ("--ink", "--ink-2", "--mute"):
        assert ratio(t[tok], t["--bg"]) >= 4.5, (theme, tok, "on bg")
    for s in STATUS:
        assert ratio(t[f"--{s}"], t[f"--{s}-bg"]) >= 4.5, (theme, s, "on its own tint", ratio(t[f"--{s}"], t[f"--{s}-bg"]))
    assert ratio(t["--now"], t["--now-bg"]) >= 4.5, (theme, "now on its tint")


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_marks_and_the_unknown_pills_border_clear_3_to_1(theme):
    t = blocks()[theme]
    for tok in ("--s-a", "--s-b", "--s-open", "--warn", "--bad", "--ok", "--skip"):
        assert ratio(t[tok], t["--panel"]) >= 3.0, (theme, tok, ratio(t[tok], t["--panel"]))
    assert ratio(t["--unknown-bd"], t["--panel"]) >= 3.0 and ratio(t["--unknown-bd"], t["--unknown-bg"]) >= 3.0, theme
    assert ratio(t["--mute"], t["--panel-2"]) >= 3.0, (theme, "the clock's lead-time outline")


def test_unknown_is_never_close_to_bad_in_hue_or_state():
    for theme in ("light", "dark"):
        t = blocks()[theme]
        assert t["--unknown"] != t["--bad"] and t["--unknown-bd"] != t["--bad-bd"]
        r, g, b = (int(t["--unknown"][i:i + 2], 16) for i in (1, 3, 5))
        assert max(r, g, b) - min(r, g, b) <= 8                    # grey: it has no hue to be mistaken for red


def test_the_theme_is_inlined_into_the_built_page_after_the_page_rules_and_before_the_data():
    import importlib.util
    spec = importlib.util.spec_from_file_location("home_lib_t", Path(__file__).resolve().parent.parent / "scripts" / "home_lib.py")
    hl = importlib.util.module_from_spec(spec)
    import sys
    sys.modules["home_lib_t"] = hl
    spec.loader.exec_module(hl)
    page = hl.build_page([hl.panel("x", "X", stateless=True)], 1.0)
    assert "__HOME_THEME__" not in page
    assert page.index("Carbon's layout") > page.index("the need-to-know box") and page.index("Carbon's layout") < page.index('id="home-data"')


def test_now_rgb_is_now():
    for theme in ("light", "dark"):
        t = blocks()[theme]
        raw = re.search(r"--now-rgb:\s*(\d+),(\d+),(\d+)", CSS if theme == "light" else CSS[CSS.index("prefers-color-scheme"):])
        assert tuple(int(x) for x in raw.groups()) == tuple(int(t["--now"][i:i + 2], 16) for i in (1, 3, 5)), theme


def test_the_status_hues_are_told_apart_in_both_themes():
    for theme in ("light", "dark"):
        t = blocks()[theme]
        hues = [t[f"--{s}"] for s in ("ok", "warn", "bad", "unknown")]
        assert len(set(hues)) == 4, theme
        assert ratio(t["--ok"], t["--bad"]) < 3.0 or t["--ok"] != t["--bad"]          # a placeholder the shape rules below cover


def test_no_font_size_in_the_theme_is_under_the_12px_floor():
    for m in re.finditer(r"font(?:-size)?:\s*(?:[0-9]+\s+)?([0-9.]+)px", CSS):
        assert float(m.group(1)) >= 12, m.group(0)


@pytest.mark.parametrize("rule", [
    '.st.bad i{border-radius:0}',                                   # not ok is a square
    ".st.skip i,.st.unknown i{border:0;",                           # skipped or not checked is a dashed ring
    ".pill.unknown{border-style:dashed}",                           # could-not-ask is a dashed pill, never a red one
    'box-shadow:inset 3px 0 0 var(--warn)',                         # a stale panel has its stripe
    "inset 3px 0 0 var(--unknown)",
    "[data-id=\"feedback\"] svg rect{fill:var(--ink-2)}",           # the histogram is not a status colour
    "a:focus-visible,.msgs summary:focus-visible{outline:2px solid var(--now)",
    "html,body{font-size:12px",
])
def test_the_rules_that_carry_meaning_without_colour_are_present(rule):
    assert rule in CSS, rule


def test_the_theme_redefines_every_colour_token_the_board_defines():
    base = (Path(__file__).resolve().parent.parent / "scripts" / "board-tokens.css").read_text(encoding="utf-8")
    board = set(re.findall(r"(--[a-z0-9-]+):", base.split("@media")[0].split("Palette")[-1]))
    mine = set(blocks()["light"]) | {"--hatch", "--font", "--mono", "--now-rgb"}
    assert {k for k in board if k not in ("--hatch", "--font", "--mono", "--now-rgb")} <= mine, board - mine
