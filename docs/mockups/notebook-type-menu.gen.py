"""Generate notebook-type-menu.html: the Notebook's type choices (Font, Text Size)
and the leading rule, as a PROPOSAL for the owner (design doc:
docs/design-notebook-type-menu.md).

Round 2, 8 Dec 2026, after the owner's rulings (revised the same day: the
toolbar keeps round 1's popover): Serif and Sans Serif, Serif by default; no Page Width (the page fits the window); the choices live in the
Notebook's Format menu as submenus, not under View ▸ Display, and in the
toolbar's own popover; the shared row
reads "Break Long Quoted Paragraphs"; the leading follows the column's real
length and the text size, and touches the researcher's writing, not
Bristlenose's own elements. Nothing here is built.

What is real: the shipped theme (inlined from bristlenose/theme/), the
notebook's CSS as it stands in this worktree (read, never edited; it held
another session's uncommitted edits on 8 Dec), the quote card captured from the
running lens (notebook-grip-lab.evidence.html), the web menu's classes
(global-nav.css's export-dropdown family) and the Lucide icons from
frontend/node_modules. Every menu word is read from bristlenose/locales/en/ by
its key, except those in NEW, which have no key yet, and BREAKS, reworded on
main. The Mac menus and toolbar are HTML approximations of AppKit.

The leading frames run the proposed rule for real: a script measures each
column's length in characters and the face's x-height, as the product would on
resize, and the PROPOSED CSS turns them into a line height.

Run: .venv/bin/python docs/mockups/notebook-type-menu.gen.py
"""

from __future__ import annotations

import html
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
OUT = Path(__file__).with_suffix("").with_suffix(".html")
EVIDENCE = (HERE / "notebook-grip-lab.evidence.html").read_text(encoding="utf-8")

THEME = [
    "bristlenose/theme/tokens.css",
    "bristlenose/theme/tokens-typography.css",
    "bristlenose/theme/tokens-desktop.css",
    "bristlenose/theme/colors/palette-default.css",
    "bristlenose/theme/colors/palette-edo.css",
    "bristlenose/theme/atoms/icon.css",
    "bristlenose/theme/atoms/badge.css",
    "bristlenose/theme/atoms/timecode.css",
    "bristlenose/theme/molecules/person-badge.css",
    "bristlenose/theme/organisms/blockquote.css",
    "bristlenose/theme/atoms/button.css",
    "bristlenose/theme/molecules/quote-actions.css",
    "bristlenose/theme/molecules/editable-text.css",
    "bristlenose/theme/organisms/global-nav.css",
    "bristlenose/theme/organisms/display-prefs.css",
    "frontend/src/islands/notebook/notebook.css",
]


def inline(path: str) -> str:
    text = (ROOT / path).read_text(encoding="utf-8")
    return f"/* ════ {path} — lines 1–{text.count(chr(10)) + 1} (working tree, 8 Dec 2026) ════ */\n{text}\n"


SHIPPED = "".join(inline(p) for p in THEME)

# ── Strings ──────────────────────────────────────────────────────────────────

_LOCALES: dict[str, dict] = {}


def s(ref: str) -> str:
    """A shipped English string by '<file>:<dotted.key>'."""
    file, key = ref.split(":")
    if file not in _LOCALES:
        _LOCALES[file] = json.loads((ROOT / f"bristlenose/locales/en/{file}.json").read_text(encoding="utf-8"))
    node = _LOCALES[file]
    for p in key.split("."):
        node = node[p]
    return node


# No key yet. Proposed home: notebook.json, under "type" (the Mac loads the
# notebook namespace already).
NEW = {
    "format": "Format",
    "notebookFont": "Notebook Font",
    "notebookTextSize": "Notebook Text Size",
    "font": "Font",
    "serif": "Serif",
    "sansSerif": "Sans Serif",
    "textSize": "Text Size",
    "small": "Small",
    "medium": "Medium",
    "large": "Large",
}
# common.toolbar.displayBreakParagraphs, reworded on main on 8 Dec 2026 (owner:
# "could be any para"); this branch still holds the old value until it merges.
BREAKS = "Break Long Quoted Paragraphs"

DISPLAY = s("common:toolbar.display")
EXPORT = s("desktop:toolbar.export")
NAV = [s("common:nav.project"), s("common:nav.sessions"), s("common:nav.quotes"),
       s("common:nav.codebook"), s("common:nav.signals"), s("common:nav.notebook")]
SETTINGS, HELP = s("common:nav.settings"), s("common:nav.help")
FORMAT_ITEMS = [
    (s("notebook:format.bold"), "⌘B"),
    (s("notebook:format.italic"), "⌘I"),
    (s("notebook:format.highlight"), "⇧⌘H"),
    (s("notebook:format.heading"), "⌥⌘2"),
    (s("notebook:insert.menuItem"), "⇧⌘I"),
    None,
    (s("notebook:format.moveBlockUp"), "⌥⌘↑"),
    (s("notebook:format.moveBlockDown"), "⌥⌘↓"),
]

# ── Icons: Lucide's own nodes, read from the installed package ───────────────


def lucide(name: str, px: int = 14) -> str:
    icons = ROOT / "frontend/node_modules/lucide-react/dist/esm/icons"
    src = (icons / f"{name}.mjs").read_text(encoding="utf-8")
    alias = re.search(r"export \{ default \} from '\./([\w-]+)\.mjs'", src)
    if alias:  # a renamed icon, e.g. circle-help is circle-question-mark
        src = (icons / f"{alias.group(1)}.mjs").read_text(encoding="utf-8")
    parts = []
    for tag, attrs in re.findall(r'\[\s*"(\w+)",\s*\{([^}]*)\}\s*\]', src):
        kv = dict(re.findall(r'(\w+): "([^"]*)"', attrs))
        kv.pop("key", None)
        attr = " ".join(f'{k}="{v}"' for k, v in kv.items())
        parts.append(f"<{tag} {attr}/>")
    return (
        f'<svg class="bn-icon bn-icon--px" width="{px}" height="{px}" viewBox="0 0 24 24" fill="none" '
        'stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" '
        f'aria-hidden="true">{"".join(parts)}</svg>'
    )


# ── Page content (invented words, the shipped card) ─────────────────────────


def quote(text: str, name: str, code: str, secs: int) -> str:
    mmss = f"{secs // 60:02d}:{secs % 60:02d}"
    out = EVIDENCE
    for old, new_ in (
        ("I got to the bit where it wants my bank details and I just stopped. "
         "I didn’t know why it needed them yet, and nobody had said.", text),
        (">Maya<", f">{name}<"),
        ("02:50", mmss),
        ("t=170", f"t={secs}"),
        ('data-seconds="170"', f'data-seconds="{secs}"'),
        ('data-end-seconds="190"', f'data-end-seconds="{secs + 20}"'),
        ("p1", code),
    ):
        assert old in out, old
        out = out.replace(old, new_)
    return out


P1 = (
    "<p>Across the first four sessions, asking for bank details is where momentum goes. Nobody objected "
    "to the bank itself; what was missing was a reason, given before the ask. The two who carried on had "
    "been told why by a friend, which is not a plan, and three of the others said they would have rung "
    "the helpline rather than type the numbers into a form.</p>"
)
PAGE_FULL = (
    '<h1 class="bn-nb-title">Where people stop</h1>' + P1 + EVIDENCE
    + "<h2>What a reason looks like</h2>"
    "<p>Sam put it plainly: say what the details are for, on the screen that asks for them. "
    "That is one sentence of copy, and it is the cheapest fix in this study.</p>"
    + quote("If it had said it was for the refund, I’d have typed it straight in.", "Sam", "p2", 252)
)
PAGE_SHORT = (
    '<h1 class="bn-nb-title">Where people stop</h1>' + P1
    + quote("If it had said it was for the refund, I’d have typed it straight in.", "Sam", "p2", 252)
)


def page(markup: str, font: str = "serif", size: str = "medium") -> str:
    return (
        f'<div class="mk-type" data-bn-nb-font="{font}" data-bn-nb-size="{size}">'
        f'<section class="bn-notebook"><div class="bn-nb-doc">{markup}</div></section></div>'
    )


# ── Mac pieces (approximations of AppKit) ────────────────────────────────────


def mac_item(label: str, key: str = "", on: bool = False, sub: bool = False, hl: bool = False,
             dim: bool = False) -> str:
    right = '<span class="mk-sub">›</span>' if sub else f'<span class="mk-key">{key}</span>'
    cls = " ".join(c for c, yes in (("hl", hl), ("dim", dim)) if yes)
    return (
        f'<div class="{cls}"><span class="mk-tick">{"✓" if on else ""}</span>'
        f"<span>{html.escape(label)}</span>{right}</div>"
    )


def mac_menu(rows: list[str | None], cls: str, style: str) -> str:
    body = "".join("<hr>" if r is None else r for r in rows)
    return f'<div class="mk-mac {cls}" style="{style}">{body}</div>'


def format_menu_frame(on_notebook: bool) -> str:
    """The menu bar's Format menu: its shipped items, a separator, then the two type submenus,
    named for the Notebook. Off the Notebook every item dims (HIG: disable, don't hide), and a
    submenu still opens to show the current choice, dimmed."""
    dim = not on_notebook
    rows: list[str | None] = [None if i is None else mac_item(i[0], i[1], dim=dim) for i in FORMAT_ITEMS]
    rows += [None, mac_item(NEW["notebookFont"], sub=True, hl=True),
             mac_item(NEW["notebookTextSize"], sub=True, dim=dim)]
    sub = [mac_item(NEW["serif"], on=True, dim=dim), mac_item(NEW["sansSerif"], dim=dim)]
    bar = (
        '<div class="mk-menubar"><b></b><span>Bristlenose</span><span>File</span><span>Edit</span>'
        '<span class="on">Format</span><span>View</span><span>Window</span><span>Help</span></div>'
    )
    return (
        '<div class="mk-menu-stage">' + bar
        + mac_menu(rows, "", "inset-block-start:28px;inset-inline-start:170px")
        + mac_menu(sub, "", "inset-block-start:206px;inset-inline-start:382px;min-inline-size:150px")
        + "</div>"
    )


def mac_window(content: str, title: str, overlay: str = "", width: int = 1040, resizable: bool = False) -> str:
    r = " mk-resizable" if resizable else ""
    return (
        f'<div class="mk-win{r}" data-platform="desktop" style="inline-size:{width}px">'
        '<div class="mk-tb"><span class="mk-lights"><i></i><i></i><i></i></span>'
        f'<span class="mk-wtitle">{html.escape(title)}</span>'
        '<span class="mk-glass">'
        f'<span class="mk-tbb" title="{html.escape(EXPORT)}">{lucide("share", 15)}</span>'
        f'<span class="mk-tbb{" pressed" if overlay else ""}" title="{html.escape(NEW["format"])}">'
        f'{lucide("a-large-small", 16)}</span>'
        "</span></div>"
        f'<div class="mk-detail">{content}{overlay}</div></div>'
    )


SMALL_A = '<span class="mk-a" style="font-size:10px">A</span>'
BIG_A = '<span class="mk-a" style="font-size:15px">A</span>'


def toolbar_popover() -> str:
    """The toolbar's own design (round 1's popover, owner 8 Dec: "the right structure"), with the
    rulings applied: Font as two disc rows, Text Size as a slider with three detents and the
    three names under it, then the shared tick row. No Page Width. The menu bar's Format menu
    is a separate design and lists the same values its own way."""
    sizes = [NEW["small"], NEW["medium"], NEW["large"]]
    at = 1  # Medium
    pct = 100 * at / (len(sizes) - 1)
    ticks = "".join(f'<i style="inset-inline-start:{100 * i / (len(sizes) - 1)}%"></i>' for i in range(len(sizes)))

    def disc(label: str, face: str, on: bool) -> str:
        return (
            f'<div class="mk-disc-row{" on" if on else ""}"><span class="mk-disc" style="font-family:{face}">Aa</span>'
            f"{html.escape(label)}</div>"
        )

    return (
        '<div class="mk-pop" role="presentation">'
        f'<div class="mk-sec">{html.escape(NEW["font"])}</div>'
        + disc(NEW["serif"], "var(--bn-font-editorial)", True)
        + disc(NEW["sansSerif"], "-apple-system, system-ui, sans-serif", False)
        + f'<hr><div class="mk-sec">{html.escape(NEW["textSize"])}</div>'
        '<div class="mk-slider-row">'
        f'<span class="mk-end">{SMALL_A}</span>'
        f'<span class="mk-track"><span class="mk-fill" style="inline-size:{pct}%"></span>{ticks}'
        f'<span class="mk-thumb" style="inset-inline-start:{pct}%"></span></span>'
        f'<span class="mk-end">{BIG_A}</span></div>'
        '<div class="mk-words">' + "".join(f"<span>{html.escape(w)}</span>" for w in sizes) + "</div>"
        f'<hr><div class="mk-tick-row"><span class="mk-tick">✓</span>{html.escape(BREAKS)}</div>'
        "</div>"
    )


# ── The browser menu: the Export menu's family, group labels for submenus ───


def web_menu() -> str:
    check = lucide("check", 12)

    def row(label: str, on: bool, icon: str) -> str:
        return (
            f'<li role="menuitemradio" aria-checked="{"true" if on else "false"}" '
            'class="export-dropdown-item export-dropdown-scope">'
            f'<span class="export-dropdown-check" aria-hidden="true">{check if on else ""}</span>'
            f"{icon}<span>{html.escape(label)}</span></li>"
        )

    def group(label: str, rows: str) -> str:
        return (
            '<li role="none"><ul role="group" class="display-group">'
            f'<li role="presentation" class="export-dropdown-group-label">{html.escape(label)}</li>{rows}</ul></li>'
        )

    sep = '<li role="separator" class="export-dropdown-separator"></li>'
    ser = '<span class="mk-aa" style="font-family:var(--bn-font-editorial)">Aa</span>'
    san = '<span class="mk-aa" style="font-family:var(--bn-font-body)">Aa</span>'
    return (
        f'<ul role="menu" aria-label="{html.escape(NEW["format"])}" class="export-dropdown-menu display-menu mk-open">'
        + group(NEW["font"], row(NEW["serif"], True, ser) + row(NEW["sansSerif"], False, san))
        + sep
        + group(NEW["textSize"],
                row(NEW["small"], False, lucide("a-arrow-down"))
                + row(NEW["medium"], True, lucide("a-large-small"))
                + row(NEW["large"], False, lucide("a-arrow-up")))
        + sep
        + '<li role="menuitemcheckbox" aria-checked="true" class="export-dropdown-item export-dropdown-scope">'
        f'<span class="export-dropdown-check" aria-hidden="true">{check}</span>{html.escape(BREAKS)}</li>'
        "</ul>"
    )


def browser(content: str) -> str:
    tabs = "".join(f'<a class="bn-tab{" active" if t == NAV[-1] else ""}">{html.escape(t)}</a>' for t in NAV)
    tools = (
        '<div class="bn-tab-tools">'
        f'<span class="bn-tab bn-tab-icon">{lucide("rotate-cw", 16)}</span>'
        f'<span class="bn-tab bn-tab-icon">{lucide("download", 16)}</span>'
        f'<div class="export-dropdown-wrapper"><span class="bn-tab bn-tab-icon mk-pressed" '
        f'aria-label="{html.escape(NEW["format"])}" aria-expanded="true">{lucide("a-large-small", 16)}</span>'
        f"{web_menu()}</div>"
        f'<span class="bn-tab bn-tab-icon" aria-label="{html.escape(SETTINGS)}">{lucide("settings", 16)}</span>'
        f'<span class="bn-tab bn-tab-icon" aria-label="{html.escape(HELP)}">{lucide("circle-help", 16)}</span>'
        "</div>"
    )
    return (
        '<div class="mk-browser"><div class="mk-url"><span class="mk-lights"><i></i><i></i><i></i></span>'
        '<span class="mk-addr">localhost:8484/report/notebook</span></div>'
        f'<nav class="bn-global-nav mk-nav">{tabs}{tools}</nav>'
        f'<div class="mk-detail">{content}</div></div>'
    )


# ── Frames ───────────────────────────────────────────────────────────────────

MENU_NEW = [NEW["font"], NEW["serif"], NEW["sansSerif"], NEW["textSize"], NEW["small"], NEW["medium"],
            NEW["large"], BREAKS + " (reworded)"]
BAR_NEW = [NEW["notebookFont"], NEW["notebookTextSize"], NEW["serif"], NEW["sansSerif"], NEW["small"],
           NEW["medium"], NEW["large"]]


def frame(fid: str, title: str, where: str, new_words: list[str], body: str, live: bool = False) -> str:
    nw = ", ".join(dict.fromkeys(new_words)) if new_words else "none"
    readout = '<span class="mk-readout"></span>' if live else ""
    return (
        f'<section class="mk-case" id="{fid}"><div class="mk-frame">'
        f'<div class="mk-title"><b>{html.escape(title)}</b> · {html.escape(where)}{readout}'
        f'<span class="mk-new">New words: {html.escape(nw)}</span></div>'
        f'<div class="mk-stage">{body}</div></div></section>'
    )


def note(text: str) -> str:
    return f'<aside class="commentary mk-note"><span class="label">Commentary</span>{text}</aside>'


FRAMES = [
    frame("format", "Mac app · Format ▸ Notebook Font, on the Notebook lens",
          "the Format menu's shipped items, then the type submenus named for the Notebook", BAR_NEW,
          format_menu_frame(True)),
    frame("format-quotes", "Mac app · Format ▸ Notebook Font, on the Quotes lens",
          "every item dimmed; the submenu still opens and shows the choice, dimmed", BAR_NEW,
          format_menu_frame(False)),
    note(
        "<p>Dimmed, not hidden, on every other lens: the HIG asks for it (\u201cdisable the action instead "
        "of hiding it\u201d; a submenu stays available when its items are not), and the menu's other items "
        "already dim off the Notebook. The names carry the scope: \u201cNotebook Font\u201d cannot be read as "
        "the Font of the selected text (what Format \u25b8 Font means in Pages and TextEdit, two rows below "
        "Bold), nor as a setting for Quotes. Break Long Quoted Paragraphs is not here: a minor preference, "
        "kept to the toolbar popover.</p>"),
    frame("toolbar", "Mac app · the toolbar's Aa, open",
          "its own popover, beside Export; the defaults", MENU_NEW + [NEW["format"] + " (the button's name)"],
          mac_window(page(PAGE_FULL), "Bank sign-up study", toolbar_popover()), live=True),
    note(
        "<p>Two designs, kept apart. The menu bar holds the two type submenus above; "
        "the toolbar's Aa is its own popover, round 1's structure: Font as two rows whose disc shows the "
        "face, Text Size as a slider with three detents named under it, and the shared Break row. Both "
        "set the same values and show the same state. Neither is called Display; there is no Page Width. "
        "The popover stays open while you try settings, as Display does on Quotes. The title bar shows "
        "what the leading rule worked out for the page under it.</p>"),
    frame("web", "Browser · the Aa menu, on the Notebook lens",
          "an icon tab beside Export; group labels stand for the Mac's submenus", MENU_NEW,
          browser(page(PAGE_FULL)), live=True),
    note(
        "<p>The web's menus have no submenus: the Export menu shows Save Notebook As as a group label over "
        "its rows, and this does the same for Font and Text Size. The Font rows' icon slot holds "
        "“Aa” in the face itself; Text Size reuses the three glyphs Density's rows use on Quotes.</p>"
    ),
    frame("lead-wide", "Leading · Serif, Medium, a wide window",
          "drag the window's right edge: the leading follows the column", [],
          mac_window(page(PAGE_SHORT), "Bank sign-up study", width=1040, resizable=True), live=True),
    frame("lead-narrow", "Leading · Serif, Medium, a narrow window", "the column gives way to the 96 px margins", [],
          mac_window(page(PAGE_SHORT), "Bank sign-up study", width=600), live=True),
    frame("lead-large", "Leading · Serif, Large, a middling window", "bigger type, fewer characters a line", [],
          mac_window(page(PAGE_SHORT, size="large"), "Bank sign-up study", width=760), live=True),
    frame("lead-sans", "Leading · Sans Serif, Medium, a wide window", "a taller x-height, a little more lead", [],
          mac_window(page(PAGE_SHORT, font="sans"), "Bank sign-up study", width=1040), live=True),
    note(
        "<p>Each title bar reads the frame as drawn: the column, its characters a line, and the leading the "
        "rule chose. Only the writing changes: the quote card keeps its own face, size and leading, and the "
        "title and headings keep their own tight leading (display sizes want less lead, not more).</p>"
    ),
]

CHROME = """
html { color-scheme: light dark; }
html[data-scheme=light] { color-scheme: light; }
html[data-scheme=dark] { color-scheme: dark; }
*, ::before, ::after { box-sizing: border-box; }
body { margin: 0; background: var(--bn-colour-bg); color: var(--bn-colour-text); font-family: var(--bn-font-body); font-size: var(--bn-text-body); }
.quote-group .quote-card { content-visibility: visible; }
.mk-head { padding: 22px 32px 0; }
h1.mk { font-size: 20px; font-weight: var(--bn-weight-emphasis); margin: 0 0 4px; }
p.mk-sub { margin: 0 0 14px; color: var(--bn-colour-muted); max-inline-size: 60rem; }
.mk-key-row { display: flex; gap: 18px; margin: 0 0 10px; font-size: 12px; color: var(--bn-colour-muted); }
.mk-key-row span::before { content: ""; display: inline-block; inline-size: 12px; block-size: 12px; margin-inline-end: 6px; vertical-align: -2px; border: 1px solid var(--bn-colour-border); }
.mk-key-row .hatch::before { background: repeating-linear-gradient(135deg, var(--bn-colour-border) 0 3px, transparent 3px 6px); }
.mk-bar { position: sticky; top: 0; z-index: 300; display: flex; flex-wrap: wrap; gap: 6px 18px; align-items: center;
  padding: 8px 32px; background: var(--bn-colour-bg); border-block: 1px solid var(--bn-colour-border); font-size: 12px; }
.mk-bar a { color: var(--bn-colour-accent); text-decoration: none; }
.mk-bar select { font: inherit; font-size: 12px; }
.mk-frame { margin: 18px 32px 0; border: 1px solid var(--bn-colour-border); border-radius: 8px; overflow: hidden; inline-size: 1104px; max-inline-size: calc(100vw - 64px); }
.mk-frame > .mk-title { display: flex; gap: 6px; flex-wrap: wrap; font: 11px var(--bn-font-mono); padding: 5px 10px; background: var(--bn-colour-hover); color: var(--bn-colour-muted); border-block-end: 1px solid var(--bn-colour-border); }
.mk-frame > .mk-title b { color: var(--bn-colour-text); font-weight: var(--bn-weight-mono-emphasis); }
.mk-readout { color: var(--bn-colour-text); }
.mk-readout:not(:empty)::before { content: "· "; color: var(--bn-colour-muted); }
.mk-new { margin-inline-start: auto; color: var(--bn-colour-text); }
.mk-stage { position: relative; padding: 24px 32px 28px; overflow-x: auto; }

/* ── PROPOSED (not in the tree). Font and Text Size: the store would set these
   attributes on <html>; here they sit on each frame's page so several settings
   show at once. They move the custom properties notebook.css already declares. */
.mk-type[data-bn-nb-font="sans"] .bn-nb-doc { font-family: var(--bn-font-body); }
.mk-type .bn-notebook { --bn-nb-size-px: 19; }
.mk-type[data-bn-nb-size="small"] .bn-notebook { --bn-nb-size: 1.0625rem; --bn-nb-size-px: 17; }
.mk-type[data-bn-nb-size="large"] .bn-notebook { --bn-nb-size: 1.3125rem; --bn-nb-size-px: 21; }
/* PROPOSED: the leading rule. --bn-nb-cpl (characters a line) and --bn-nb-xh (the
   face's x-height in em) are measured on resize; at the tuned page (Georgia, 19 px,
   a full 36 em column, about 77 characters) it gives 1.5, the owner's value.
   Longer lines take more lead, a taller x-height more, a bigger size slightly less;
   never under 1.35 or over 1.7. Only the writing reads it: cards, titles and
   headings set their own. */
.mk-type .bn-notebook {
  --bn-nb-cpl: 77;
  --bn-nb-xh: 0.481;
  --bn-nb-leading: clamp(1.35,
    calc(1.5 + 0.005 * (var(--bn-nb-cpl) - 77) + (var(--bn-nb-xh) - 0.481)
      + 2 * (1 / var(--bn-nb-size-px) - 1 / 19)),
    1.7);
}
/* The lens sits in .center, a column flexbox, in the product. */
.mk-detail { display: flex; flex-direction: column; position: relative; padding-block-start: 28px; }
.mk-type { display: flex; flex-direction: column; }
.bn-nb-embed-title { display: none; }

/* ── Mac window and toolbar: HTML approximations of AppKit ── */
.mk-win { border-radius: 12px; overflow: hidden; background: var(--bn-colour-bg); color: var(--bn-colour-text);
  box-shadow: 0 0 0 .5px light-dark(rgba(0,0,0,.25), rgba(255,255,255,.2)), 0 12px 40px rgba(0,0,0,.18);
  font-family: var(--bn-font-body); max-inline-size: 1040px; }
.mk-win.mk-resizable { resize: horizontal; min-inline-size: 420px; }
.mk-tb { display: flex; align-items: center; gap: 14px; block-size: 52px; padding-inline: 18px 14px;
  border-block-end: 1px solid light-dark(rgba(0,0,0,.06), rgba(255,255,255,.08));
  font: 13px -apple-system, system-ui, sans-serif; }
.mk-lights { display: inline-flex; gap: 8px; }
.mk-lights i { inline-size: 12px; block-size: 12px; border-radius: 50%; background: #ff5f57; }
.mk-lights i + i { background: #febc2e; } .mk-lights i + i + i { background: #28c840; }
.mk-wtitle { font-weight: 600; white-space: nowrap; }
.mk-glass { margin-inline-start: auto; display: inline-flex; gap: 2px; padding: 3px; border-radius: 999px;
  background: light-dark(rgba(255,255,255,.7), rgba(60,60,62,.7));
  box-shadow: 0 0 0 .5px light-dark(rgba(0,0,0,.12), rgba(255,255,255,.14)), 0 1px 4px rgba(0,0,0,.08); }
.mk-tbb { display: inline-flex; align-items: center; justify-content: center; inline-size: 34px; block-size: 28px;
  border-radius: 999px; color: light-dark(#3a3a3c, #e5e5e7); }
.mk-tbb.pressed { background: light-dark(rgba(0,0,0,.09), rgba(255,255,255,.14)); }

/* ── Mac menus ── */
.mk-mac { position: absolute; z-index: 20; min-inline-size: 190px; padding: 5px; border-radius: 10px;
  font: 13px/1 -apple-system, "SF Pro Text", system-ui, sans-serif;
  background: light-dark(rgba(246,246,246,.97), rgba(40,40,42,.97));
  box-shadow: 0 0 0 .5px light-dark(rgba(0,0,0,.18), rgba(255,255,255,.18)), 0 10px 30px rgba(0,0,0,.22);
  color: light-dark(#1d1d1f, #f2f2f2); }
.mk-mac div { block-size: 22px; display: flex; align-items: center; padding-inline-end: 12px; border-radius: 5px; white-space: nowrap; }
.mk-mac div.hl { background: var(--bn-colour-accent); color: #fff; }
.mk-mac div.dim { color: light-dark(rgba(0,0,0,.28), rgba(255,255,255,.3)); }
.mk-mac .mk-sub, .mk-mac .mk-key { margin-inline-start: auto; padding-inline-start: 28px; }
.mk-mac .mk-key { color: light-dark(rgba(0,0,0,.45), rgba(255,255,255,.5)); }
.mk-mac .hl .mk-key { color: #fff; }
.mk-mac .mk-tick { inline-size: 22px; flex: none; text-align: center; font-size: 12px; }
.mk-pop { position: absolute; z-index: 20; inset-block-start: 8px; inset-inline-end: 4px; inline-size: 270px; padding-block: 2px 6px;
  border-radius: 12px; font: 13px/1.25 -apple-system, "SF Pro Text", system-ui, sans-serif;
  color: light-dark(#1d1d1f, #f2f2f2); background: light-dark(rgba(246,246,246,.98), rgba(44,44,46,.98));
  box-shadow: 0 0 0 .5px light-dark(rgba(0,0,0,.18), rgba(255,255,255,.18)), 0 12px 32px rgba(0,0,0,.24); }
.mk-pop::before { content: ""; position: absolute; inset-block-start: -7px; inset-inline-end: 26px; inline-size: 14px; block-size: 14px;
  transform: rotate(45deg); background: inherit; box-shadow: -.5px -.5px 0 light-dark(rgba(0,0,0,.12), rgba(255,255,255,.14)); }
.mk-sec { padding: 8px 14px 4px; font-size: 11px; font-weight: 600; color: light-dark(rgba(0,0,0,.5), rgba(255,255,255,.55)); }
.mk-disc-row { display: flex; align-items: center; gap: 10px; padding: 3px 14px; }
.mk-disc { display: inline-flex; align-items: center; justify-content: center; inline-size: 28px; block-size: 28px; border-radius: 50%;
  font-size: 13px; background: light-dark(rgba(0,0,0,.08), rgba(255,255,255,.14)); }
.mk-disc-row.on .mk-disc { background: var(--bn-colour-accent); color: #fff; }
.mk-pop hr { border: 0; block-size: 1px; margin: 6px 0; background: light-dark(rgba(0,0,0,.1), rgba(255,255,255,.12)); }
.mk-slider-row { display: flex; align-items: center; gap: 10px; padding: 6px 14px 2px; color: light-dark(rgba(0,0,0,.5), rgba(255,255,255,.55)); }
.mk-end { display: inline-flex; inline-size: 16px; justify-content: center; }
.mk-a { font-family: -apple-system, system-ui, sans-serif; line-height: 1; }
.mk-track { position: relative; flex: 1; block-size: 4px; border-radius: 2px; background: light-dark(rgba(0,0,0,.12), rgba(255,255,255,.2)); }
.mk-fill { position: absolute; inset-block: 0; inset-inline-start: 0; border-radius: 2px; background: var(--bn-colour-accent); }
.mk-track i { position: absolute; inset-block-start: 9px; inline-size: 1px; block-size: 5px; margin-inline-start: -.5px; background: light-dark(rgba(0,0,0,.3), rgba(255,255,255,.35)); }
.mk-thumb { position: absolute; inset-block-start: 50%; inline-size: 20px; block-size: 20px; margin: -10px 0 0 -10px; border-radius: 50%;
  background: #fff; box-shadow: 0 0 0 .5px rgba(0,0,0,.2), 0 1px 3px rgba(0,0,0,.25); }
.mk-words { display: flex; justify-content: space-between; padding: 6px 40px 2px; font-size: 10px; color: light-dark(rgba(0,0,0,.5), rgba(255,255,255,.55)); }
.mk-tick-row { display: flex; align-items: center; gap: 8px; padding: 5px 14px; }
.mk-pop .mk-tick { inline-size: 14px; font-size: 12px; font-weight: 600; text-align: center; }
.mk-mac hr { border: 0; block-size: 1px; margin: 5px 10px; background: light-dark(rgba(0,0,0,.12), rgba(255,255,255,.14)); }
.mk-menu-stage { position: relative; block-size: 380px; inline-size: 1040px; border-radius: 10px; overflow: hidden;
  background: linear-gradient(160deg, light-dark(#cfd8e6, #27303d), light-dark(#e9e1d6, #3a3029)); }
.mk-menubar { display: flex; gap: 18px; align-items: center; block-size: 26px; padding-inline: 14px;
  font: 13px -apple-system, system-ui, sans-serif; color: light-dark(#1d1d1f, #f2f2f2); background: light-dark(rgba(255,255,255,.55), rgba(30,30,30,.55)); }
.mk-menubar b { inline-size: 14px; block-size: 14px; border-radius: 3px; background: currentColor; opacity: .8; }
.mk-menubar span:first-of-type { font-weight: 700; }
.mk-menubar .on { padding: 1px 8px; margin-inline: -8px; border-radius: 4px; background: light-dark(rgba(0,0,0,.12), rgba(255,255,255,.2)); }

/* ── The browser ── */
.mk-browser { inline-size: 1040px; border-radius: 10px; overflow: hidden; background: var(--bn-colour-bg);
  box-shadow: 0 0 0 .5px light-dark(rgba(0,0,0,.25), rgba(255,255,255,.2)), 0 12px 40px rgba(0,0,0,.16); }
.mk-url { display: flex; align-items: center; gap: 16px; block-size: 38px; padding-inline: 14px;
  background: light-dark(#ececee, #2a2a2c); font: 12px system-ui, sans-serif; color: var(--bn-colour-muted); }
.mk-addr { flex: 1; max-inline-size: 420px; margin-inline: auto; padding: 3px 12px; border-radius: 6px; text-align: center; background: light-dark(#fff, #1c1c1e); }
.mk-nav { margin: 0; padding-inline: 16px; }
.bn-tab-icon.mk-pressed { color: var(--bn-colour-text); background: var(--bn-colour-hover); }
.export-dropdown-menu.mk-open { z-index: 20; }
.mk-aa { display: inline-block; inline-size: 14px; font-size: 12px; line-height: 1; text-align: center; }

/* ── Commentary ── */
.commentary { margin: 10px 32px 30px; padding: 12px 18px; border: 7px solid transparent; border-inline-start: 3px solid var(--bn-colour-border);
  background: linear-gradient(var(--bn-colour-bg), var(--bn-colour-bg)) padding-box,
    repeating-linear-gradient(135deg, var(--bn-colour-border) 0 5px, transparent 5px 10px) border-box; max-inline-size: 70rem; }
.commentary .label { font: 11px var(--bn-font-mono); text-transform: uppercase; letter-spacing: .06em; color: var(--bn-colour-muted); }
.commentary p { margin: 6px 0 0; max-inline-size: 60rem; }
.commentary h2 { font-size: 15px; margin: 18px 0 6px; }
.commentary li { margin-block-end: 5px; }
.commentary table { border-collapse: collapse; font-size: 13px; margin-block-start: 6px; }
.commentary td, .commentary th { border: 1px solid var(--bn-colour-border); padding: 4px 8px; text-align: start; vertical-align: top; }
.commentary code { font-family: var(--bn-font-mono); font-size: 12px; }
"""

# The measuring the product would do on resize (a ResizeObserver on the page):
# characters a line from the column and the face's average advance, x-height
# from the ex unit. The 0.94 takes off what word breaks leave at a line's end
# (measured on this prose: 77 characters set where 82 would fit).
JS = """
const SAMPLE = document.querySelector('.mk-type p').textContent.trim();
function measure() {
  for (const nb of document.querySelectorAll('.mk-type .bn-notebook')) {
    const p = nb.querySelector('.bn-nb-doc > p');
    const cs = getComputedStyle(p);
    const probe = document.createElement('span');
    probe.style.cssText = 'position:absolute;visibility:hidden;white-space:nowrap;line-height:1';
    probe.style.fontFamily = cs.fontFamily; probe.style.fontSize = cs.fontSize;
    probe.textContent = SAMPLE; nb.appendChild(probe);
    const adv = probe.getBoundingClientRect().width / SAMPLE.length;
    probe.textContent = ''; probe.style.cssText += ';display:block;height:1ex;width:1px';
    const xh = probe.getBoundingClientRect().height / parseFloat(cs.fontSize);
    probe.remove();
    const cpl = Math.round(0.94 * p.clientWidth / adv);
    nb.style.setProperty('--bn-nb-cpl', cpl);
    nb.style.setProperty('--bn-nb-xh', xh.toFixed(3));
    const out = nb.closest('.mk-case')?.querySelector('.mk-readout');
    if (out) {
      const lh = parseFloat(getComputedStyle(p).lineHeight) / parseFloat(cs.fontSize);
      out.textContent = `column ${p.clientWidth} px, ${parseFloat(cs.fontSize)} px type, about ${cpl} characters a line, x-height ${xh.toFixed(2)}, leading ${lh.toFixed(2)}`;
    }
  }
}
document.getElementById('mk-palette').addEventListener('change', (e) => {
  document.documentElement.setAttribute('data-color-theme', e.target.value);
});
document.getElementById('mk-scheme').addEventListener('change', (e) => {
  document.documentElement.setAttribute('data-scheme', e.target.value);
});
const ro = new ResizeObserver(() => requestAnimationFrame(measure));
document.querySelectorAll('.mk-type .bn-nb-doc').forEach((d) => ro.observe(d));
document.fonts.ready.then(measure);
"""

LEAD_TABLE = [
    ("Longer lines need more lead", "Bringhurst §2.2.1", "+0.005 a character away from 77"),
    ("A taller x-height needs more lead", "Bringhurst §2.2.1", "+ the x-height's difference from Georgia's (in em)"),
    ("Bigger type wants relatively less lead", "typesetting practice: display type is set nearly solid", "a little less as the size grows; "
     "titles and headings keep their own tight leading"),
    ("45 to 75 characters is comfortable; 66 is ideal", "Bringhurst §2.1.2", "the column fits the window, "
     "at most 36 em (about 77 characters of Georgia)"),
    ("Never too tight or too loose on screen", "house", "held between 1.35 and 1.7"),
]


def lead_table() -> str:
    body = "".join(
        f"<tr><td>{html.escape(a)}</td><td>{html.escape(b)}</td><td>{html.escape(c)}</td></tr>"
        for a, b, c in LEAD_TABLE
    )
    return f"<table><tr><th>Principle</th><th>Source</th><th>In the rule</th></tr>{body}</table>"


SCOPE = [
    ("The researcher's writing: paragraphs, lists, links, highlights", "yes", "yes", "yes"),
    ("The title and headings", "yes", "yes, in proportion", "no: their own tight leading"),
    ("Quote and signal cards, their titles and notes", "no", "no", "no"),
    ("Person and tag chips in the text", "no: their own face", "no: their own size", "follow the line"),
    ("The word count under the title, the gutter's + and grip, menus, banners", "no", "no", "no"),
    ("The margins (96 px floor)", "no", "no", "no"),
]


def scope_table() -> str:
    body = "".join(
        f"<tr><td>{html.escape(a)}</td><td>{html.escape(b)}</td><td>{html.escape(c)}</td><td>{html.escape(d)}</td></tr>"
        for a, b, c, d in SCOPE
    )
    return f"<table><tr><th>On the page</th><th>Font</th><th>Text Size</th><th>Leading rule</th></tr>{body}</table>"


STRING_ROWS = [
    ("type.notebookFont", NEW["notebookFont"], "the menu bar's Format submenu: the scope in the name"),
    ("type.notebookTextSize", NEW["notebookTextSize"], "the menu bar's Format submenu: the scope in the name"),
    ("type.font", NEW["font"], "toolbar popover header, web group label (both shown on the Notebook only)"),
    ("type.serif", NEW["serif"], "glossary row first (design-notebook §14)"),
    ("type.sansSerif", NEW["sansSerif"], "glossary row first; HIG title case"),
    ("type.textSize", NEW["textSize"], "toolbar popover header, web group label"),
    ("type.small / type.medium / type.large", "Small · Medium · Large", "own keys: adjectives agree with their noun"),
    ("type.button", NEW["format"], "the toolbar Aa's name and the web tab's label; Apple's own word for its "
     "Format menu in each language"),
    ("common:toolbar.displayBreakParagraphs", BREAKS, "reworded on main in all 21 locales, the house word for "
     "a quote in each (fr verbatim, ja 発言); the Quotes menu reads it too"),
]


def string_plan() -> str:
    body = "".join(
        f"<tr><td><code>{html.escape(a)}</code></td><td>{html.escape(b)}</td><td>{html.escape(c)}</td></tr>"
        for a, b, c in STRING_ROWS
    )
    return f"<table><tr><th>Key (notebook.json unless named)</th><th>English</th><th>Note</th></tr>{body}</table>"


DECISIONS = """
<ol>
<li><b>Text Size: Small (17), Medium (19), Large (21)</b>, or more steps.</li>
<li><b>The toolbar's Aa is named Format</b> (its label and tooltip).</li>
<li><b>The menu bar's names: Notebook Font and Notebook Text Size</b> (scope in the name; two more keys), or
plain Font and Text Size (the dimming alone says Notebook).</li>
<li><s>Break Long Quoted Paragraphs in Quotes' View ▸ Display</s> <b>Decided 8 Dec: removed there too</b>; it
stays in the Quotes popover and the web Display menu.</li>
<li><b>The widest column, 36 em, is about 77 characters of Georgia</b>: just past Bringhurst's 75. Keep it (you
tuned it on 6 Dec), or narrow it to about 33 em (about 71).</li>
<li><b>Paragraph space: keep 1em</b>, or tie it to the leading (Bringhurst §2.2.2).</li>
<li><b>Export Notebook… keeps the house page</b> (Serif, Medium), whatever the reader chose; or follows the reader.</li>
</ol>
"""


def build() -> str:
    toc = ('<a href="#format">Format menu</a> · <a href="#toolbar">Toolbar</a> · <a href="#web">Browser</a> · '
           '<a href="#lead-wide">Leading</a> · <a href="#rules">Rule, scope, strings, decisions</a>')
    return f"""<!DOCTYPE html>
<html lang="en" data-color-theme="default">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Notebook: Font, Text Size and the leading</title>
<!-- Generated by docs/mockups/notebook-type-menu.gen.py; edit that, not this. -->
<style>
{SHIPPED}
/* ════ The mockup's own chrome (not the product), and the PROPOSED rules marked as such ════ */
{CHROME}
</style>
</head>
<body>
<div class="mk-head">
<h1 class="mk">Notebook: Font, Text Size and the leading</h1>
<p class="mk-sub">Round 2, after your rulings of 8 Dec: Serif and Sans Serif, Serif by default; no Page Width,
the page fits the window; the choices in the Format menu as submenus, and in the toolbar's own popover; the leading set by the column and the size,
for the writing only. Every word is shipped except those each frame's bar names as new.
Design doc: docs/design-notebook-type-menu.md.</p>
<div class="mk-key-row"><span>What ships (the product's pixels)</span><span class="hatch">Commentary</span></div>
</div>
<div class="mk-bar">
<label>Palette <select id="mk-palette"><option value="default">Default</option><option value="edo">Edo</option></select></label>
<label>Scheme <select id="mk-scheme"><option value="auto">Auto</option><option value="light">Light</option><option value="dark">Dark</option></select></label>
<span>{toc}</span>
</div>
{"".join(FRAMES)}
<aside class="commentary" id="rules"><span class="label">Commentary</span>
<h2>The leading rule</h2>
<p><code>leading = 1.5 + 0.005 × (characters a line − 77) + (x-height − 0.481) + 2 × (1/size − 1/19)</code>,
held between 1.35 and 1.7. The anchor is your tuned page; Bringhurst gives the directions, the numbers are
mine and tunable. Measured, Georgia at 19 px: about 77 characters a line in the full column (1.50), 60 at a
720 px pane (1.41), 42 at 560 (1.35). Sans Serif sits 0.03 (San Francisco) to 0.06 (Inter) higher for its
taller x-height.</p>
{lead_table()}
<h2>What the choices touch</h2>
{scope_table()}
<h2>The words</h2>
{string_plan()}
<h2>Decisions for you</h2>
{DECISIONS}
</aside>
<script>
{JS}
</script>
</body>
</html>
"""


if __name__ == "__main__":
    OUT.write_text(build(), encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)}")
