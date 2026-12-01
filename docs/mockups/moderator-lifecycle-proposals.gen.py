#!/usr/bin/env python3
"""Refresh the generated block in docs/mockups/moderator-lifecycle-proposals.html.

The page is hand-written; one block inside it is generated from the tree so it
cannot drift from what ships:

  theme-css   The shipped stylesheets the speaker picker, the transcript and the
              Sessions grid's speaker cell are drawn with, verbatim, in
              index.css order, each headed by its path and line count.

Markers in the HTML:  /* ⟦gen:NAME⟧ */ … /* ⟦/gen:NAME⟧ */

Usage (from the repo root):
    python3 docs/mockups/moderator-lifecycle-proposals.gen.py
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PAGE = Path(__file__).with_name("moderator-lifecycle-proposals.html")
THEME = ROOT / "bristlenose" / "theme"

#: index.css order. Whole files: a reader can diff any block against the tree.
FILES = [
    "tokens.css",
    "tokens-typography.css",
    "tokens-desktop.css",
    "colors/palette-default.css",
    "colors/palette-edo.css",
    "atoms/badge.css",
    "atoms/icon.css",
    "atoms/timecode.css",
    "molecules/person-badge.css",
    "molecules/editable-text.css",
    "organisms/global-nav.css",
    "organisms/inspector.css",
    "organisms/sessions-grid.css",
    "organisms/person-picker.css",
    "templates/report.css",
    "templates/transcript.css",
]


def render_theme_css() -> str:
    out = []
    for rel in FILES:
        path = THEME / rel
        text = path.read_text(encoding="utf-8")
        lines = text.count("\n") + 1
        out.append(f"/* ════ bristlenose/theme/{rel} — whole file, lines 1–{lines} ════ */\n")
        out.append(text.rstrip() + "\n\n")
    return "".join(out)


def replace_block(text: str, name: str, body: str) -> str:
    start, end = f"/* ⟦gen:{name}⟧ */", f"/* ⟦/gen:{name}⟧ */"
    i, j = text.find(start), text.find(end)
    if i < 0 or j < 0 or j < i:
        sys.exit(f"marker for block '{name}' not found in {PAGE.name}")
    return text[: i + len(start)] + "\n" + body + text[j:]


def main() -> None:
    text = PAGE.read_text(encoding="utf-8")
    text = replace_block(text, "theme-css", render_theme_css())
    PAGE.write_text(text, encoding="utf-8")
    print(f"wrote {PAGE.relative_to(ROOT)} ({len(text) // 1024} KB)")


if __name__ == "__main__":
    main()
