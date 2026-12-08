"""Generate notebook-type-menu.html: a PROPOSAL for the Display ("Aa") menu on the
Notebook lens (8 Dec 2026; design doc: docs/design-notebook-type-menu.md).

The Quotes lens's Display menu holds Layout, Density, Break long paragraphs and
Focus Mode. On the Notebook the same button would hold what a writing surface
needs: Font (Serif, Sans Serif), Text Size, Page Width, and the one shared row,
Break long paragraphs. Nothing here is built.

What is real: the shipped theme (inlined from bristlenose/theme/), the
notebook's CSS as it stands in this worktree on 8 Dec (the writing room's four
type values, uncommitted when this was generated; read from the working tree,
never edited), the quote card captured from the running lens
(notebook-grip-lab.evidence.html), the web menu's classes (global-nav.css's
export-dropdown family, as DisplayMenu.tsx draws them) and the Lucide icons
from frontend/node_modules. Every menu word is read from
bristlenose/locales/en/ by its key, except those in NEW, which have no key yet;
each frame's title bar names them. The Mac toolbar, popover and menu are HTML
approximations of AppKit (the app's are SwiftUI and AppKit's own).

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


# No key yet. Proposed home: notebook.json, under "type" (the Mac already loads
# the notebook namespace for the Export popover's rows).
NEW = {
    "font": "Font",
    "serif": "Serif",
    "sansSerif": "Sans Serif",
    "textSize": "Text Size",
    "sizeSmall": "Small",
    "sizeMedium": "Medium",
    "sizeLarge": "Large",
    "pageWidth": "Page Width",
    "widthNarrow": "Narrow",
    "widthMedium": "Medium",
    "widthWide": "Wide",
    "sizePoints": "{{count}} points",
}

DISPLAY = s("common:toolbar.display")
BREAKS = s("common:toolbar.displayBreakParagraphs")
EXPORT = s("desktop:toolbar.export")
NAV = [s("common:nav.project"), s("common:nav.sessions"), s("common:nav.quotes"),
       s("common:nav.codebook"), s("common:nav.signals"), s("common:nav.notebook")]
REFRESH, SETTINGS, HELP = "refresh", s("common:nav.settings"), s("common:nav.help")
VIEW = "View"  # AppKit's own menu title, drawn as the Mac draws it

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


PAGE_FULL = (
    '<h1 class="bn-nb-title">Where people stop</h1>'
    "<p>Across the first four sessions, asking for bank details is where momentum goes. Nobody objected "
    "to the bank itself; what was missing was a reason, given before the ask. The two who carried on had "
    "been told why by a friend, which is not a plan.</p>"
    + EVIDENCE
    + "<h2>What a reason looks like</h2>"
    "<p>Sam put it plainly: say what the details are for, on the screen that asks for them. "
    "That is one sentence of copy, and it is the cheapest fix in this study.</p>"
    + quote("If it had said it was for the refund, I’d have typed it straight in.", "Sam", "p2", 252)
)
PAGE_SHORT = (
    '<h1 class="bn-nb-title">Where people stop</h1>'
    "<p>Across the first four sessions, asking for bank details is where momentum goes. Nobody objected "
    "to the bank itself; what was missing was a reason, given before the ask. The two who carried on had "
    "been told why by a friend, which is not a plan.</p>"
    + quote("If it had said it was for the refund, I’d have typed it straight in.", "Sam", "p2", 252)
)


def page(markup: str, font: str = "serif", size: int = 19, width: str = "medium") -> str:
    return (
        f'<div class="mk-type" data-bn-nb-font="{font}" data-bn-nb-size="{size}" data-bn-nb-width="{width}">'
        f'<section class="bn-notebook"><div class="bn-nb-doc">{markup}</div></section></div>'
    )


# ── The Mac popover (approximation of the SwiftUI popover) ──────────────────

SIZES = [15, 17, 19, 21, 23]
NAMED_SIZES = {17: NEW["sizeSmall"], 19: NEW["sizeMedium"], 21: NEW["sizeLarge"]}


def mac_slider(stops: int, at: int, ends: tuple[str, str], words: list[str] | None) -> str:
    pct = 100 * at / (stops - 1)
    ticks = "".join(f'<i style="inset-inline-start:{100 * i / (stops - 1)}%"></i>' for i in range(stops))
    under = ""
    if words:
        under = (
            '<div class="mk-words"><span>' + html.escape(words[0]) + "</span><span>"
            + html.escape(words[1]) + "</span><span>" + html.escape(words[2]) + "</span></div>"
        )
    return (
        '<div class="mk-slider-row">'
        f'<span class="mk-end">{ends[0]}</span>'
        f'<span class="mk-track"><span class="mk-fill" style="inline-size:{pct}%"></span>{ticks}'
        f'<span class="mk-thumb" style="inset-inline-start:{pct}%"></span></span>'
        f'<span class="mk-end">{ends[1]}</span></div>{under}'
    )


SMALL_A = '<span class="mk-a" style="font-size:10px">A</span>'
BIG_A = '<span class="mk-a" style="font-size:15px">A</span>'
NARROW_G = lucide("fold-horizontal", 13)
WIDE_G = lucide("unfold-horizontal", 13)


def mac_popover(font: str, size: int, width: str) -> str:
    def disc(value: str, label: str, face: str) -> str:
        on = font == value
        return (
            f'<div class="mk-disc-row{" on" if on else ""}"><span class="mk-disc" style="font-family:{face}">Aa</span>'
            f"{html.escape(label)}</div>"
        )

    widths = ["narrow", "medium", "wide"]
    return (
        '<div class="mk-pop" role="presentation">'
        f'<div class="mk-sec">{NEW["font"]}</div>'
        + disc("serif", NEW["serif"], "var(--bn-font-editorial)")
        + disc("sans", NEW["sansSerif"], "-apple-system, system-ui, sans-serif")
        + '<hr><div class="mk-sec">' + NEW["textSize"] + "</div>"
        + mac_slider(5, SIZES.index(size), (SMALL_A, BIG_A), None)
        + '<hr><div class="mk-sec">' + NEW["pageWidth"] + "</div>"
        + mac_slider(3, widths.index(width), (NARROW_G, WIDE_G),
                     [NEW["widthNarrow"], NEW["widthMedium"], NEW["widthWide"]])
        + f'<hr><div class="mk-tick-row"><span class="mk-tick">✓</span>{html.escape(BREAKS)}</div>'
        + "</div>"
    )


def mac_window(content: str, popover: str, title: str) -> str:
    return (
        '<div class="mk-win" data-platform="desktop">'
        '<div class="mk-tb"><span class="mk-lights"><i></i><i></i><i></i></span>'
        f'<span class="mk-wtitle">{html.escape(title)}</span>'
        '<span class="mk-glass">'
        f'<span class="mk-tbb" title="{html.escape(EXPORT)}">{lucide("share", 15)}</span>'
        f'<span class="mk-tbb pressed" title="{html.escape(DISPLAY)}">{lucide("a-large-small", 16)}</span>'
        "</span></div>"
        f'<div class="mk-detail">{content}{popover}</div></div>'
    )


# ── The browser menu: DisplayMenu.tsx's markup and classes ──────────────────


def web_menu(font: str, size: int, width: str) -> str:
    check = lucide("check", 12)

    def row(label: str, on: bool, icon: str, face: str | None = None) -> str:
        style = f' style="font-family:{face}"' if face else ""
        return (
            f'<li role="menuitemradio" aria-checked="{"true" if on else "false"}" '
            f'class="export-dropdown-item export-dropdown-scope">'
            f'<span class="export-dropdown-check" aria-hidden="true">{check if on else ""}</span>'
            f"{icon}<span{style}>{html.escape(label)}</span></li>"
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
        f'<ul role="menu" aria-label="{html.escape(DISPLAY)}" class="export-dropdown-menu display-menu mk-open">'
        + group(NEW["font"], row(NEW["serif"], font == "serif", ser) + row(NEW["sansSerif"], font == "sans", san))
        + sep
        + group(NEW["textSize"],
                row(NEW["sizeSmall"], size == 17, lucide("a-arrow-down"))
                + row(NEW["sizeMedium"], size == 19, lucide("a-large-small"))
                + row(NEW["sizeLarge"], size == 21, lucide("a-arrow-up")))
        + sep
        + group(NEW["pageWidth"],
                row(NEW["widthNarrow"], width == "narrow", lucide("fold-horizontal"))
                + row(NEW["widthMedium"], width == "medium", lucide("move-horizontal"))
                + row(NEW["widthWide"], width == "wide", lucide("unfold-horizontal")))
        + sep
        + '<li role="menuitemcheckbox" aria-checked="true" class="export-dropdown-item export-dropdown-scope">'
        f'<span class="export-dropdown-check" aria-hidden="true">{check}</span>{html.escape(BREAKS)}</li>'
        "</ul>"
    )


def browser(content: str, menu: str) -> str:
    tabs = "".join(
        f'<a class="bn-tab{" active" if t == NAV[-1] else ""}">{html.escape(t)}</a>' for t in NAV
    )
    tools = (
        '<div class="bn-tab-tools">'
        f'<span class="bn-tab bn-tab-icon" aria-label="{REFRESH}">{lucide("rotate-cw", 16)}</span>'
        f'<span class="bn-tab bn-tab-icon">{lucide("download", 16)}</span>'
        f'<div class="export-dropdown-wrapper"><span class="bn-tab bn-tab-icon mk-pressed" '
        f'aria-label="{html.escape(DISPLAY)}" aria-expanded="true">{lucide("a-large-small", 16)}</span>{menu}</div>'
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


# ── The Mac View menu ▸ Display submenu, on the Notebook ─────────────────────


def view_menu() -> str:
    def item(label: str, on: bool = False, sub: bool = False, hl: bool = False) -> str:
        return (
            f'<div class="{"hl" if hl else ""}"><span class="mk-tick">{"✓" if on else ""}</span>'
            f'{html.escape(label)}{"<span class=mk-sub>›</span>" if sub else ""}</div>'
        )

    def head(label: str) -> str:
        return f'<div class="mk-head-item">{html.escape(label)}</div>'

    parent = (
        '<div class="mk-mac mk-parent">'
        + item(s("desktop:menu.view.zoomIn"))
        + item(s("desktop:menu.view.zoomOut"))
        + "<hr>"
        + item(DISPLAY, sub=True, hl=True)
        + "</div>"
    )
    child = (
        '<div class="mk-mac mk-child">'
        + head(NEW["font"]) + item(NEW["serif"], True) + item(NEW["sansSerif"])
        + "<hr>" + head(NEW["textSize"]) + item(NEW["sizeSmall"]) + item(NEW["sizeMedium"], True)
        + item(NEW["sizeLarge"])
        + "<hr>" + head(NEW["pageWidth"]) + item(NEW["widthNarrow"]) + item(NEW["widthMedium"], True)
        + item(NEW["widthWide"])
        + "<hr>" + item(BREAKS, True)
        + "</div>"
    )
    bar = f'<div class="mk-menubar"><b></b><span>Bristlenose</span><span>File</span><span>Edit</span>' \
          f'<span>Format</span><span class="on">{VIEW}</span><span>Window</span><span>Help</span></div>'
    return f'<div class="mk-menu-stage">{bar}{parent}{child}</div>'


# ── Frames ───────────────────────────────────────────────────────────────────

ALL_NEW = [NEW[k] for k in ("font", "serif", "sansSerif", "textSize", "pageWidth", "widthNarrow",
                             "widthMedium", "widthWide")]
WEB_NEW = ALL_NEW + [NEW["sizeSmall"], NEW["sizeMedium"], NEW["sizeLarge"]]


def frame(fid: str, title: str, where: str, new_words: list[str], body: str) -> str:
    nw = ", ".join(dict.fromkeys(new_words)) if new_words else "none"
    return (
        f'<section class="mk-case" id="{fid}"><div class="mk-frame">'
        f'<div class="mk-title"><b>{html.escape(title)}</b> · {html.escape(where)}'
        f'<span class="mk-new">New words: {html.escape(nw)}</span></div>'
        f'<div class="mk-stage">{body}</div></div></section>'
    )


def note(text: str) -> str:
    return f'<aside class="commentary mk-note"><span class="label">Commentary</span>{text}</aside>'


FRAMES = [
    frame("mac", "Mac app · Notebook lens · Display open",
          "the native toolbar's Display button, beside Export; the defaults",
          ALL_NEW + [NEW["sizePoints"] + " (VoiceOver)"],
          mac_window(page(PAGE_FULL), mac_popover("serif", 19, "medium"), "Bank sign-up study")),
    note(
        "<p>The same button and popover as on Quotes, with the Notebook's own contents: the Export popover "
        "already changes its rows on this lens, so the precedent is the house's. Font is a one-of-two pair, "
        "drawn as Layout's icon rows (the disc shows the face); Text Size and Page Width are sliders in "
        "Density's grammar, with five and three detents. The page under it is the writing room as tuned on "
        "6 Dec: Georgia 19 px on 1.5, a 36 em measure, a 96 px margin floor. The popover stays open while "
        "the reader tries settings, as Display does on Quotes. No word count is drawn here: the subtitle is "
        "another session's work.</p>"
    ),
    frame("web", "Browser · Notebook lens · Display open",
          "a Display icon tab beside Export, in the tab bar's tools; the defaults",
          WEB_NEW, browser(page(PAGE_FULL), web_menu("serif", 19, "medium"))),
    note(
        "<p>DisplayMenu.tsx's own markup and classes (the Export menu's family: a muted group label over "
        "indented rows with a tick). Text Size offers the slider's three middle detents by name, as the web "
        "menu offers Density's three stops; a size set on the Mac between or beyond them (15, 23) ticks no "
        "row, exactly as Density does today. The Font rows' icon slot holds “Aa” in the face itself, "
        "the one new thing drawn here. The notebook has no lens toolbar in the browser (Toolbar.tsx is Quotes "
        "only), so the button goes in the tab bar's icon tools, shown on the Notebook lens only.</p>"
    ),
    frame("view", "Mac app · View ▸ Display, on the Notebook lens",
          "the same choices as named stops, under section headers; the View menu abridged to Zoom",
          WEB_NEW, view_menu()),
    note(
        "<p>On Quotes this submenu is Columns, Single column, the three density stops and Break long "
        "paragraphs (6 Nov ruling). On the Notebook it would list this lens's stops. Two items read "
        "“Medium”, so the groups carry section headers (macOS 14 and later; the app's floor is "
        "15). Zoom In and Zoom Out stay where they are and keep ⌘+ and ⌘−: text size is a "
        "different act from zoom and gets no shortcut in this proposal.</p>"
    ),
    frame("sans", "Mac app · Sans Serif, Medium, Medium",
          "the page only; the popover closed", [],
          '<div class="mk-win mk-short" data-platform="desktop"><div class="mk-detail">' + page(PAGE_SHORT, "sans", 19, "medium")
          + "</div></div>"),
    frame("narrow", "Mac app · Serif, Large (21 px), Narrow (30 em)",
          "the page only; leading 1.45, from the width", [],
          '<div class="mk-win mk-short" data-platform="desktop"><div class="mk-detail">' + page(PAGE_SHORT, "serif", 21, "narrow")
          + "</div></div>"),
    frame("wide", "Mac app · Serif, Small (17 px), Wide (42 em)",
          "the page only; leading 1.6, from the width", [],
          '<div class="mk-win mk-short" data-platform="desktop"><div class="mk-detail">' + page(PAGE_SHORT, "serif", 17, "wide")
          + "</div></div>"),
    note(
        "<p>The writing changes; the cards do not. A quote card is the record and is drawn as in Quotes, at "
        "its own size and in the body face, whatever the writing is set to. With Sans Serif chosen, serif "
        "and sans no longer tell writing from evidence; the card's own ground and the speaker line still do "
        "(look at the first of the three). The measure is in em, so a bigger size makes a wider column with "
        "the same characters to a line; the 96 px floor still holds, and the column gives way before the "
        "margins do.</p>"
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
.mk-key { display: flex; gap: 18px; margin: 0 0 10px; font-size: 12px; color: var(--bn-colour-muted); }
.mk-key span::before { content: ""; display: inline-block; inline-size: 12px; block-size: 12px; margin-inline-end: 6px; vertical-align: -2px; border: 1px solid var(--bn-colour-border); }
.mk-key .hatch::before { background: repeating-linear-gradient(135deg, var(--bn-colour-border) 0 3px, transparent 3px 6px); }
.mk-bar { position: sticky; top: 0; z-index: 300; display: flex; flex-wrap: wrap; gap: 6px 18px; align-items: center;
  padding: 8px 32px; background: var(--bn-colour-bg); border-block: 1px solid var(--bn-colour-border); font-size: 12px; }
.mk-bar a { color: var(--bn-colour-accent); text-decoration: none; }
.mk-bar select { font: inherit; font-size: 12px; }
.mk-frame { margin: 18px 32px 0; border: 1px solid var(--bn-colour-border); border-radius: 8px; overflow: hidden; inline-size: 1104px; max-inline-size: calc(100vw - 64px); }
.mk-frame > .mk-title { display: flex; gap: 6px; flex-wrap: wrap; font: 11px var(--bn-font-mono); padding: 5px 10px; background: var(--bn-colour-hover); color: var(--bn-colour-muted); border-block-end: 1px solid var(--bn-colour-border); }
.mk-frame > .mk-title b { color: var(--bn-colour-text); font-weight: var(--bn-weight-mono-emphasis); }
.mk-new { margin-inline-start: auto; color: var(--bn-colour-text); }
.mk-stage { position: relative; padding: 24px 32px 28px; overflow-x: auto; }

/* ── PROPOSED (not in the tree): the Notebook's Display choices. The store would set
   these attributes on <html>, as DisplayPrefsStore sets data-bn-layout; here they sit on
   each frame's page so several settings can be seen at once. They only move the four
   custom properties notebook.css already declares on .bn-notebook. */
.mk-type[data-bn-nb-font="sans"] .bn-nb-doc { font-family: var(--bn-font-body); }
.mk-type[data-bn-nb-size="15"] .bn-notebook { --bn-nb-size: 0.9375rem; }
.mk-type[data-bn-nb-size="17"] .bn-notebook { --bn-nb-size: 1.0625rem; }
.mk-type[data-bn-nb-size="21"] .bn-notebook { --bn-nb-size: 1.3125rem; }
.mk-type[data-bn-nb-size="23"] .bn-notebook { --bn-nb-size: 1.4375rem; }
.mk-type[data-bn-nb-width="narrow"] .bn-notebook { --bn-nb-measure: 30em; --bn-nb-leading: 1.45; }
.mk-type[data-bn-nb-width="wide"] .bn-notebook { --bn-nb-measure: 42em; --bn-nb-leading: 1.6; }
/* The lens sits in .center, a column flexbox, in the product. */
.mk-detail { display: flex; flex-direction: column; position: relative; padding-block-start: 28px; }
.mk-type { display: flex; flex-direction: column; }
.bn-nb-embed-title { display: none; }

/* ── Mac window, toolbar, popover: HTML approximations of AppKit and SwiftUI ── */
.mk-win { inline-size: 1040px; border-radius: 12px; overflow: hidden; background: var(--bn-colour-bg);
  box-shadow: 0 0 0 .5px light-dark(rgba(0,0,0,.25), rgba(255,255,255,.2)), 0 12px 40px rgba(0,0,0,.18);
  font-family: var(--bn-font-body); }
.mk-win.mk-short .mk-detail { padding-block-start: 32px; }
.mk-tb { display: flex; align-items: center; gap: 14px; block-size: 52px; padding-inline: 18px 14px;
  background: var(--bn-colour-bg); border-block-end: 1px solid light-dark(rgba(0,0,0,.06), rgba(255,255,255,.08));
  font: 13px -apple-system, system-ui, sans-serif; }
.mk-lights { display: inline-flex; gap: 8px; }
.mk-lights i { inline-size: 12px; block-size: 12px; border-radius: 50%; background: #ff5f57; }
.mk-lights i + i { background: #febc2e; } .mk-lights i + i + i { background: #28c840; }
.mk-wtitle { font-weight: 600; }
.mk-glass { margin-inline-start: auto; display: inline-flex; gap: 2px; padding: 3px; border-radius: 999px;
  background: light-dark(rgba(255,255,255,.7), rgba(60,60,62,.7));
  box-shadow: 0 0 0 .5px light-dark(rgba(0,0,0,.12), rgba(255,255,255,.14)), 0 1px 4px rgba(0,0,0,.08); }
.mk-tbb { display: inline-flex; align-items: center; justify-content: center; inline-size: 34px; block-size: 28px;
  border-radius: 999px; color: light-dark(#3a3a3c, #e5e5e7); }
.mk-tbb.pressed { background: light-dark(rgba(0,0,0,.09), rgba(255,255,255,.14)); }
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
.mk-tick { inline-size: 14px; font-size: 12px; font-weight: 600; text-align: center; }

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

/* ── The Mac menu bar and View menu: approximations of AppKit's ── */
.mk-menu-stage { position: relative; block-size: 440px; inline-size: 1040px; border-radius: 10px; overflow: hidden;
  background: linear-gradient(160deg, light-dark(#cfd8e6, #27303d), light-dark(#e9e1d6, #3a3029)); }
.mk-menubar { display: flex; gap: 18px; align-items: center; block-size: 26px; padding-inline: 14px;
  font: 13px -apple-system, system-ui, sans-serif; color: light-dark(#1d1d1f, #f2f2f2); background: light-dark(rgba(255,255,255,.55), rgba(30,30,30,.55)); }
.mk-menubar b { inline-size: 14px; block-size: 14px; border-radius: 3px; background: currentColor; opacity: .8; }
.mk-menubar span:first-of-type { font-weight: 700; }
.mk-menubar .on { padding: 1px 8px; margin-inline: -8px; border-radius: 4px; background: light-dark(rgba(0,0,0,.12), rgba(255,255,255,.2)); }
.mk-mac { position: absolute; z-index: 5; min-inline-size: 190px; padding: 5px; border-radius: 10px;
  font: 13px/1 -apple-system, "SF Pro Text", system-ui, sans-serif;
  background: light-dark(rgba(246,246,246,.97), rgba(40,40,42,.97));
  box-shadow: 0 0 0 .5px light-dark(rgba(0,0,0,.18), rgba(255,255,255,.18)), 0 10px 30px rgba(0,0,0,.22);
  color: light-dark(#1d1d1f, #f2f2f2); }
.mk-mac div { block-size: 22px; display: flex; align-items: center; padding-inline-end: 14px; border-radius: 5px; white-space: nowrap; }
.mk-mac div.hl { background: var(--bn-colour-accent); color: #fff; }
.mk-mac .mk-sub { margin-inline-start: auto; padding-inline-start: 24px; }
.mk-mac .mk-tick { inline-size: 22px; text-align: center; font-size: 12px; }
.mk-mac .mk-head-item { padding-inline-start: 10px; font-size: 11px; font-weight: 600; color: light-dark(rgba(0,0,0,.45), rgba(255,255,255,.5)); }
.mk-mac hr { border: 0; block-size: 1px; margin: 5px 10px; background: light-dark(rgba(0,0,0,.12), rgba(255,255,255,.14)); }
.mk-parent { inset-block-start: 28px; inset-inline-start: 248px; }
.mk-child { inset-block-start: 76px; inset-inline-start: 442px; }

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

SOURCES = [
    ("Font: two named faces", "iA Writer (View ▸ Mono, Duo, Quattro), Apple Books (Font list), Bear and "
     "Ulysses (a font picker in Settings)", "Two, not a picker: the theme has one serif and one sans token."),
    ("Text Size: smaller ↔ bigger", "Apple Books (Smaller, Bigger), iA Writer (Make Text Bigger, Smaller), "
     "Bear (Font Size), Pages (Default Font size)", "A slider in Density's grammar; no shortcut, since ⌘+ is "
     "the report's zoom."),
    ("Page Width", "iA Writer (Line length limit), Bear and Ulysses (Line Width), Apple Books (Margins)",
     "Three stops around the tuned 36 em."),
    ("Line spacing: derived, not a control", "Apple Books (Line spacing), Bear and Ulysses (Line Height)",
     "Follows the width (1.45, 1.5, 1.6): a longer line wants more lead. A control is “later”."),
    ("Light and dark: not here", "Apple Books (Themes), iA Writer (Dark Mode), Notes (dark background)",
     "Bristlenose already has Settings ▸ Appearance; a second switch would shadow it."),
]


def sources_table() -> str:
    body = "".join(
        f"<tr><td>{html.escape(a)}</td><td>{html.escape(b)}</td><td>{html.escape(c)}</td></tr>"
        for a, b, c in SOURCES
    )
    return f"<table><tr><th>Choice</th><th>Where it comes from</th><th>Here</th></tr>{body}</table>"


STRING_ROWS = [
    ("type.font", NEW["font"], "section header, Mac popover, web menu, View submenu", "Apple Books and Pages: Font"),
    ("type.serif", NEW["serif"], "a face", "glossary row first; a typographic term"),
    ("type.sansSerif", NEW["sansSerif"], "a face", "glossary row first; HIG title case"),
    ("type.textSize", NEW["textSize"], "section header", "Apple Books: Text Size"),
    ("type.sizeSmall / sizeMedium / sizeLarge", "Small · Medium · Large",
     "web rows, View submenu, VoiceOver's nearest stop", "own keys: adjectives agree with their noun"),
    ("type.pageWidth", NEW["pageWidth"], "section header", ""),
    ("type.widthNarrow / widthMedium / widthWide", "Narrow · Medium · Wide",
     "web rows, words under the Mac slider, View submenu", "not shared with size or Density (fr: Normale agrees with densité)"),
    ("type.sizePoints", "{{count}} points", "VoiceOver value of the size slider", "CLDR plural, _one/_other"),
    ("common:toolbar.display (reused)", DISPLAY, "the button", "shipped, 21 locales"),
    ("common:toolbar.displayBreakParagraphs (reused)", BREAKS, "the shared row", "shipped, 21 locales"),
]


def string_plan() -> str:
    body = "".join(
        f"<tr><td><code>{html.escape(a)}</code></td><td>{html.escape(b)}</td><td>{html.escape(c)}</td>"
        f"<td>{html.escape(d)}</td></tr>"
        for a, b, c, d in STRING_ROWS
    )
    return (
        "<table><tr><th>Key (notebook.json unless named)</th><th>English</th><th>Where</th><th>Note</th></tr>"
        f"{body}</table>"
        "<p>Twelve new English values in 21 full locales (zh-Hant-HK takes overrides only), each key read by "
        "the web and by Swift through the notebook namespace the Mac already loads.</p>"
    )


DECISIONS = """
<ol>
<li><b>The four choices</b>: Font, Text Size, Page Width, and Break long paragraphs shared. Or fewer.</li>
<li><b>Serif and Sans Serif as words</b>, or the faces' names as Apple Books lists them (the sans is San
Francisco in the app and Inter or Segoe in a browser, so a name would differ by platform).</li>
<li><b>Text Size: five detents on the Mac (15 to 23 px), three named on the web</b>, as Density does; or
three everywhere.</li>
<li><b>Line spacing follows the width</b> (no control), or its own control now.</li>
<li><b>Sans Serif and the evidence</b>: with both in sans, is the card's ground enough to tell writing from
evidence?</li>
<li><b>Global, not per study, and not in the document</b>: Export Notebook… keeps the house page (Serif,
19, 36 em) whatever the reader chose. Or the export follows the reader.</li>
<li><b>Where the browser's button sits</b>: an icon tab in the tab bar's tools, Notebook only.</li>
<li><b>View ▸ Display on the Notebook</b> with section headers, as drawn; or the popover only.</li>
</ol>
"""


def build() -> str:
    toc = ('<a href="#mac">Mac</a> · <a href="#web">Browser</a> · <a href="#view">View menu</a> · '
           '<a href="#sans">Sans Serif</a> · <a href="#narrow">Large, Narrow</a> · <a href="#wide">Small, Wide</a> · '
           '<a href="#rules">Sources, strings, decisions</a>')
    return f"""<!DOCTYPE html>
<html lang="en" data-color-theme="default">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Notebook: the Display (Aa) menu</title>
<!-- Generated by docs/mockups/notebook-type-menu.gen.py; edit that, not this. -->
<style>
{SHIPPED}
/* ════ The mockup's own chrome (not the product), and the PROPOSED rules marked as such ════ */
{CHROME}
</style>
</head>
<body>
<div class="mk-head">
<h1 class="mk">Notebook: the Display (Aa) menu</h1>
<p class="mk-sub">A proposal, for approval before anything is built. The Quotes lens's Display button, with the
Notebook's own contents: Font, Text Size, Page Width, and Break long paragraphs shared with Quotes. Every word is
shipped except those each frame's bar names as new. Design doc: docs/design-notebook-type-menu.md.</p>
<div class="mk-key"><span>What ships (the product's pixels)</span><span class="hatch">Commentary</span></div>
</div>
<div class="mk-bar">
<label>Palette <select id="mk-palette"><option value="default">Default</option><option value="edo">Edo</option></select></label>
<label>Scheme <select id="mk-scheme"><option value="auto">Auto</option><option value="light">Light</option><option value="dark">Dark</option></select></label>
<span>{toc}</span>
</div>
{"".join(FRAMES)}
<aside class="commentary" id="rules"><span class="label">Commentary</span>
<h2>Where each choice comes from</h2>
<p>Read from the apps' own bundles on this Mac, 8 Dec 2026 (their English UI strings and nibs), not from
memory. Notes has no type control beyond View ▸ Zoom and a dark-background switch.</p>
{sources_table()}
<h2>The words</h2>
{string_plan()}
<h2>Decisions for you</h2>
{DECISIONS}
</aside>
<script>
document.getElementById('mk-palette').addEventListener('change', (e) => {{
  document.documentElement.setAttribute('data-color-theme', e.target.value);
}});
document.getElementById('mk-scheme').addEventListener('change', (e) => {{
  document.documentElement.setAttribute('data-scheme', e.target.value);
}});
</script>
</body>
</html>
"""


if __name__ == "__main__":
    OUT.write_text(build(), encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)}")
