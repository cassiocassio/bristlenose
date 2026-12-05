"""Generate sidebar-finder-tags.html: Finder-tag colour dots in the Mac sidebar.

The question this page answers is layout: can a right-aligned column of Finder-tag
dots line up across every sidebar row, given the trailing session count and the
agent-access antenna that appears on some rows only?

Metrics are the shipped ones (desktop/Bristlenose/Bristlenose/ProjectCellSpec.swift,
ProjectSidebarOutline.swift iconCell / projectTwoLineCell, DetailFloor.swift column
widths). Dot geometry was measured from a 2x Finder list-view screenshot on 5 Dec 2026
(10 pt circle, 5 pt step, right-aligned, last-stored tag in front, ~1 pt knockout in the
row colour). Glyphs are real SF Symbols rendered by sidebar-finder-tags.syms.swift.
The only words in the frames are user data (project and folder names, counts) and
shipped keys: desktop.chrome.unanalysedSubtitle_other and the context-menu items, in the
order buildProjectMenu / buildFolderMenu add them. The menu's colour row adds no words.

Run:  .venv/bin/python docs/mockups/sidebar-finder-tags.gen.py
"""

from __future__ import annotations

import html
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
OUT = HERE / "sidebar-finder-tags.html"
SYMS = json.loads((HERE / "sidebar-finder-tags.syms.json").read_text(encoding="utf-8"))
EN = json.loads((ROOT / "bristlenose/locales/en/desktop.json").read_text(encoding="utf-8"))
UNANALYSED = EN["chrome"]["unanalysedSubtitle_other"].replace("{{count}}", "2")


def t(key: str) -> str:
    """A shipped desktop string by its full key (desktop.a.b.c)."""
    cur = EN
    for part in key.split(".")[1:]:
        cur = cur[part]
    return cur


def esc(text: str) -> str:
    return html.escape(text, quote=True)


# ---- glyphs: each SF Symbol as a mask, tinted by currentColor ----------------
glyph_css = []
for name, (w, h, b64) in SYMS.items():
    url = "url(data:image/png;base64," + b64 + ")"
    glyph_css.append(
        ".s-" + name.replace(".", "-") + "{-webkit-mask-image:" + url + ";mask-image:" + url
        + ";width:" + format(w / 64, ".4f") + "em;height:" + format(h / 64, ".4f") + "em;}"
    )
GLYPH_CSS = "\n".join(glyph_css)


def glyph(symbol: str, pt: int, cls: str = "") -> str:
    return (
        '<span class="g s-' + symbol.replace(".", "-") + " " + cls
        + '" style="font-size:' + str(pt) + 'px" aria-hidden="true"></span>'
    )


# Finder label numbers (the xattr's "\nN" suffix): 1 grey 2 green 3 purple 4 blue
# 5 yellow 6 red 7 orange.
LABEL = {"Grey": 1, "Green": 2, "Purple": 3, "Blue": 4, "Yellow": 5, "Red": 6, "Orange": 7}


def dots(tags: list[str]) -> str:
    """Finder's stack: stored order runs right to left, the last-stored tag in front."""
    coloured = [LABEL[t] for t in tags if t in LABEL]
    spans = []
    # Flex row-reverse: first child sits at the right edge (back), later ones step left
    # and draw in front (z-index rises with stored position).
    for i, n in enumerate(coloured[:3]):
        spans.append('<i class="dot c' + str(n) + '" style="z-index:' + str(i + 1) + '"></i>')
    return "".join(spans)


# ---- the cast: the same sidebar in every frame --------------------------------
# kind, level, name, icon, count, tags, exposed, subtitle, selected
CAST = [
    ("folder", 0, "Client A", "folder", None, ["Orange"], False, None, False),
    ("project", 1, "Checkout usability", "star.fill", "12", ["Orange", "Blue", "Red"], True,
     None, True),
    ("project", 1, "Onboarding diary study, round two", "circle", "8", ["Purple"], False,
     None, False),
    ("project", 1, "Pricing page", "leaf.fill", "15", [], True, None, False),
    ("folder", 0, "Archive", "folder", None, [], False, None, False),
    ("project", 1, "Kiosk pilot", "circle", "6", ["Green"], True, UNANALYSED, False),
    ("project", 0, "Panel study", "flame.fill", "104", ["Orange", "Blue"], False, None, False),
    ("project", 0, "Field notes", "circle", "3", ["Draft"], False, None, False),
    ("folder", 0, "Personal", "folder", None, ["Grey", "Purple"], False, None, False),
]


RUNNING: set[str] = set()
RING = ('<span class="ring" aria-hidden="true"><svg viewBox="0 0 16 16" width="16" height="16">'
        '<circle cx="8" cy="8" r="6.5" class="rtrack"/>'
        '<circle cx="8" cy="8" r="6.5" class="rfill" pathLength="100" '
        'stroke-dasharray="40 100" transform="rotate(-90 8 8)"/></svg></span>')


def max_dots(cast: list[tuple]) -> int:
    return max(min(3, len([t for t in r[5] if t in LABEL])) for r in cast)


def row(r: tuple, mode: str, any_exposed: bool, ndots: int) -> str:
    kind, level, name, icon, count, tags, exposed, subtitle, selected = r
    two = subtitle is not None
    cls = "r" + (" two" if two else "") + (" sel" if selected else "")
    indent = 'style="--lvl:' + str(level) + '"'
    badge = ""
    if mode == "badge" and exposed:
        badge = '<span class="icobadge">' + glyph("antenna.radiowaves.left.and.right", 7) + "</span>"
    ico = '<div class="ico">' + glyph(icon, 16, "k-ico") + badge + "</div>"
    ant = glyph("antenna.radiowaves.left.and.right", 10, "k-ant")

    if mode == "today":
        # iconCell: name … count | antenna at the edge. Two-line: count at the title
        # line's edge, antenna on the subtitle line's edge.
        trail = ""
        if count is not None:
            trail += '<span class="cnt prop">' + esc(count) + "</span>"
        if exposed and not two:
            trail += '<span class="ant">' + ant + "</span>"
        title = '<div class="tl"><span class="nm">' + esc(name) + "</span>" + trail + "</div>"
        sub = ""
        if two:
            # cellRightSlot precedence: run ring > antenna > empty (the ring wins).
            if name in RUNNING:
                sub_ant = RING
            else:
                sub_ant = '<span class="ant">' + ant + "</span>" if exposed else ""
            sub = '<div class="st"><span class="stx">' + esc(subtitle) + "</span>" + sub_ant + "</div>"
        return '<div class="' + cls + '" ' + indent + ">" + ico + '<div class="stack">' + title + sub + "</div></div>"

    # The proposals: name … [dots column] [count slot] [antenna slot], all on the title line.
    dcol = ""
    if ndots:
        dcol = ('<span class="dots" style="width:' + str(10 + 5 * (ndots - 1)) + 'px">'
                + dots(tags) + "</span>")
    cslot = '<span class="cnt slot">' + (esc(count) if count is not None else "") + "</span>"
    aslot = ""
    if mode == "always" or (mode == "whenany" and any_exposed):
        aslot = '<span class="ant slot">' + (ant if exposed else "") + "</span>"
    title = '<div class="tl"><span class="nm">' + esc(name) + "</span>" + dcol + cslot + aslot + "</div>"
    sub = ""
    if two:
        ring = RING if name in RUNNING else ""
        sub = '<div class="st"><span class="stx">' + esc(subtitle) + "</span>" + ring + "</div>"
    return '<div class="' + cls + '" ' + indent + ">" + ico + '<div class="stack">' + title + sub + "</div></div>"


# Finder's colour row runs red to grey; numbers as LABEL.
MENU_ROW = [6, 7, 5, 2, 4, 3, 1]


def colour_row() -> str:
    return ('<div class="mi mrow">'
            + "".join('<i class="mdot c' + str(n) + '"></i>' for n in MENU_ROW) + "</div>")


def menu(items: list) -> str:
    out = []
    for it in items:
        if it == "-":
            out.append('<div class="msep"></div>')
        elif it == "ROW":
            out.append(colour_row())
        elif isinstance(it, tuple) and it[0] == "HOT":
            out.append('<div class="mi hot">' + esc(it[1]) + '<span class="chev">›</span></div>')
        elif isinstance(it, tuple) and it[0] == "CHK":
            mark = "✓" if it[2] else ""
            out.append('<div class="mi"><span class="chk">' + mark + '</span><i class="mdot c'
                       + str(it[1]) + '"></i>' + esc(it[3]) + "</div>")
        elif isinstance(it, tuple):
            out.append('<div class="mi">' + esc(t(it[0])) + '<span class="chev">›</span></div>')
        else:
            out.append('<div class="mi">' + esc(t(it)) + "</div>")
    return '<div class="menu">' + "".join(out) + "</div>"


# buildProjectMenu, an analysed study with agent access on and folders to move to.
PROJECT_MENU = [
    "desktop.menu.file.openInNewWindow", "-",
    "desktop.getInfo.menuItem", "desktop.menu.project.showInFinder",
    "desktop.menu.project.rename", "desktop.menu.project.chooseIcon",
    ("desktop.menu.project.moveTo",), "-",
    "ROW", "-",
    "desktop.menu.project.turnOffAgentAccess", "-",
    "desktop.menu.project.removeFromSidebar",
]
# buildFolderMenu, a folder holding studies.
FOLDER_MENU = [
    "desktop.menu.file.openAllInNewWindows", "-",
    "desktop.menu.folder.rename", "-",
    "ROW", "-",
    "desktop.menu.folder.delete",
]


# The menu-bar-twin alternative: a standard submenu of seven checkable colours.
# "Finder Tags" is NEW COPY (no key yet). The colour names are the system's own
# localised label names (NSWorkspace.fileLabels), not ours: drawn here in English.
SUB_PARENT = [
    "desktop.getInfo.menuItem", "desktop.menu.project.showInFinder",
    "desktop.menu.project.rename", "desktop.menu.project.chooseIcon",
    ("desktop.menu.project.moveTo",), ("HOT", "Finder Tags"),
]
SUB_COLOURS = [("CHK", 6, True, "Red"), ("CHK", 7, True, "Orange"), ("CHK", 5, False, "Yellow"),
               ("CHK", 2, False, "Green"), ("CHK", 4, True, "Blue"), ("CHK", 3, False, "Purple"),
               ("CHK", 1, False, "Grey")]


def submenu_pair() -> str:
    return ('<div class="mpair">' + menu(SUB_PARENT)
            + '<div class="msub">' + menu(SUB_COLOURS) + "</div></div>")


def sidebar(mode: str, cast: list[tuple]) -> str:
    any_exposed = any(r[6] for r in cast)
    nd = 0 if mode == "today" else max_dots(cast)
    return '<div class="sb">' + "".join(row(r, mode, any_exposed, nd) for r in cast) + "</div>"


def frame(label: str, body: str) -> str:
    return ('<figure class="frame"><figcaption>' + esc(label) + "</figcaption>" + body + "</figure>")


def commentary(paragraphs: list[str]) -> str:
    return ('<aside class="com"><b class="comlabel">Commentary</b>'
            + "".join("<p>" + p + "</p>" for p in paragraphs) + "</aside>")


NONE_EXPOSED = [r[:6] + (False,) + r[7:] for r in CAST]

# A run in progress: Checkout usability is analysing (two-line, the stage word under it).
STAGE = t("desktop.chrome.pipeline.stage.quotes")
RUN_CAST = [
    ("folder", 0, "Client A", "folder", None, ["Orange"], False, None, False),
    ("project", 1, "Checkout usability", "star.fill", "12", ["Orange", "Blue", "Red"], True,
     STAGE, True),
    ("project", 1, "Pricing page", "leaf.fill", "15", [], True, None, False),
    ("project", 1, "Kiosk pilot", "circle", "6", ["Green"], True, UNANALYSED, False),
]
RUNNING.add("Checkout usability")

SECTIONS = [
    ("1 · Today, and with the flag off",
     [frame("today · shipped layout · flag off", sidebar("today", CAST))],
     ["Everything on this page sits behind one parked flag, <code>BristlenoseFinderTags</code> "
      "(a <code>BristlenoseFlags</code> key, default off in every build). With it off the "
      "sidebar is exactly this frame: no dots, no reserved slots, no width change.",
      "Turn on <b>guides</b>. The count is not a column today. On a one-line row with agent "
      "access the antenna takes the edge and pushes the count in (Checkout usability, Pricing "
      "page). On a two-line row the antenna drops to the subtitle line and the count keeps "
      "the edge (Kiosk pilot). Counts are proportional digits, so 12 and 15 differ in width.",
      "So anything placed inboard of the count inherits up to three different x positions. "
      "That is the antenna problem: it is not the dots that break the column, it is what "
      "sits outboard of them."]),
    ("2 · Chosen: antenna slot only when a visible project has agent access (5 Dec 2026)",
     [frame("B1 · flag on · nobody has agent access", sidebar("whenany", NONE_EXPOSED)),
      frame("B2 · flag on · one project has agent access", sidebar("whenany", CAST))],
     ["From the right edge: antenna slot, count slot (two tabular digits, a minimum not a "
      "fixed width), dots column (as wide as the most-tagged row), then the name. "
      "The antenna moves up to the title line on two-line rows, so it is one column.",
      "Like a Finder column that appears only when it has something to show: the slot "
      "exists on every row, or on none. B1 pays nothing for the antenna.",
      "The catch: turning agent access on for one study shifts the dots and counts of every "
      "row by one glyph. It happens once, on a deliberate act, and the column stays aligned "
      "before and after. Worth a hands-on check that it doesn't read as a jump.",
      "Both rules read the whole index, never what is scrolled into view or inside an "
      "expanded folder, so scrolling or opening a folder never moves a column.",
      "Widths are not changing (owner, 5 Dec 2026): 200 / 220 / 300 stay, and names "
      "truncate. Try <b>200 min</b>: the narrowest nested name loses about 29 px."]),
    ("3 · Context menus, flag on",
     [frame("project row · " + t("desktop.menu.project.turnOffAgentAccess").lower(), menu(PROJECT_MENU)),
      frame("sidebar folder", menu(FOLDER_MENU))],
     ["Finder's seven-colour row, in its own group, in both menus. Same row for a project "
      "(writes the folder's real Finder tags) and a sidebar folder (writes "
      "<code>Folder.colours</code> in the index). No <b>Finder Tags…</b> item in the first "
      "cut: Finder already edits tag names, and the item would be new copy.",
      "Drawn at rest only. <b>Not measured:</b> Finder's dot size and spacing in a menu, how it "
      "marks a colour already applied, its hover mark and the tag-name line under the row, "
      "and what it does with a multiple selection. Those come from watching Finder on "
      "scratch folders, then go in the states × events table before the row is built.",
      "The row is a custom <code>NSMenuItem</code> view, so keyboard and VoiceOver are ours "
      "to build: each dot needs an accessibility label and a way to reach it by arrow key."]),
    ("4 · A run in progress",
     [frame("today · the ring wins the slot", sidebar("today", RUN_CAST)),
      frame("B · flag on · ring and antenna both show", sidebar("whenany", RUN_CAST))],
     ["Today a running study's ring takes the subtitle-line slot and hides the antenna "
      "(<code>cellRightSlot</code>: ring, then copy, then antenna). That is a documented, "
      "accepted hole.",
      "B moves the antenna to the title line, so the ring keeps the subtitle slot and both "
      "show. The dots and the count do not move when a run starts or ends: the ring lives "
      "on the line below them. A run does not widen anything."]),
    ("5 · The menu-bar twin: a submenu of seven colours",
     [frame("project row · NEW COPY: Finder Tags", submenu_pair())],
     ["The Mac review's blocker: a custom colour-row view gets no arrow keys, no VoiceOver "
      "and no menu-bar twin unless we build all three, and Finder's own row has the same "
      "keyboard gap. A standard submenu of seven checkable items gets them free, shows "
      "which colours are applied (the check), and can sit in the Project menu too.",
      "The colour names would come from the system's localised label names, so no new "
      "locale keys for them. <b>Finder Tags</b> itself is new copy, in all locales.",
      "Proposal: the submenu is the first cut, in both menus and the menu bar; the colour "
      "row in section 3 becomes a later mouse shortcut, if it earns its place."]),
    ("6 · Considered: antenna slot on every row",
     [frame("A · slot always reserved", sidebar("always", CAST))],
     ["Everything aligns, as in B2. The cost: an empty antenna-wide gap on every row of "
      "every user, including the many who never turn on agent access. That gap comes out "
      "of the name. B pays it only while someone has agent access.",
      "Panel study's 104 is three digits: it widens its own slot and pushes only its own "
      "dots in. Studies run 10 to 20 interviews, so this is the rare case, and it degrades "
      "on one row rather than clipping."]),
    ("7 · Considered: antenna as a badge on the project icon",
     [frame("C · antenna leaves the trailing edge", sidebar("badge", CAST))],
     ["The antenna becomes a small badge on the identity icon, so the trailing edge holds "
      "only count and dots and aligns with no reserved slot.",
      "Not chosen: it is a new element, and at sidebar size a corner badge may read as an "
      "unread or error marker. It is the only variant with no width cost and no shift."]),
]


CSS = """
:root{--sf:-apple-system,BlinkMacSystemFont,"SF Pro Text","Helvetica Neue",sans-serif;
  --mono:ui-monospace,Menlo,monospace;color-scheme:light dark;}
*{box-sizing:border-box;}
html,body{margin:0;}
body{font-family:var(--sf);-webkit-font-smoothing:antialiased;padding:24px 24px 80px;
  background:#f3f2f5;color:#1d1d1f;}
body.dark{background:#141416;color:#f2f2f4;}
h1{font-size:19px;font-weight:600;margin:0 0 4px;}
h2{font-size:15px;font-weight:600;margin:36px 0 10px;}
.sub{font-size:12.5px;line-height:1.55;max-width:84ch;margin:0 0 10px;opacity:.8;}
.chrome{position:sticky;top:0;z-index:20;display:flex;gap:6px;flex-wrap:wrap;align-items:center;
  padding:8px 0;margin:6px 0 10px;background:inherit;}
.chrome span{font:600 10px var(--mono);letter-spacing:.06em;text-transform:uppercase;opacity:.6;margin:0 2px 0 10px;}
.chrome button{font:12px/1 var(--sf);padding:6px 10px;border-radius:7px;border:0.5px solid rgba(127,127,127,.5);
  background:transparent;color:inherit;cursor:pointer;}
.chrome button.on{background:#1d1d1f;color:#fff;}
body.dark .chrome button.on{background:#f2f2f4;color:#1d1d1f;}
.key{display:flex;gap:18px;font-size:12px;opacity:.85;margin:0 0 6px;}
.key i{display:inline-block;width:22px;height:13px;border-radius:3px;vertical-align:-2px;margin-right:6px;}
.key i.art{background:var(--sb-bg);border:0.5px solid rgba(127,127,127,.5);}
.key i.com{border:3px solid transparent;border-left:3px solid #8a8a99;
  background:linear-gradient(#f3f2f5,#f3f2f5) padding-box,
  repeating-linear-gradient(135deg,rgba(127,127,127,.5) 0 3px,transparent 3px 6px) border-box;}
.sect{display:flex;gap:28px;align-items:flex-start;flex-wrap:wrap;}
.frames{display:flex;gap:22px;flex-wrap:wrap;}
.frame{margin:0;}
.frame figcaption{font:600 10px var(--mono);letter-spacing:.05em;text-transform:uppercase;opacity:.6;margin:0 0 6px;}
.com{max-width:46ch;font-size:12.5px;line-height:1.55;padding:10px 14px;
  border:7px solid transparent;border-left:3px solid #8a8a99;
  background:linear-gradient(var(--page),var(--page)) padding-box,
  repeating-linear-gradient(135deg,rgba(127,127,127,.35) 0 5px,transparent 5px 10px) border-box;}
.com p{margin:0 0 8px;} .com p:last-child{margin:0;}
.comlabel{display:block;font:600 10px var(--mono);letter-spacing:.07em;text-transform:uppercase;opacity:.6;margin-bottom:6px;}
body{--page:#f3f2f5;} body.dark{--page:#141416;}

/* ---- the sidebar (light defaults; .dark overrides) ---- */
body{--sb-bg:#e8e7eb;--sb-1:rgba(0,0,0,.85);--sb-2:rgba(0,0,0,.50);--sb-3:rgba(0,0,0,.26);
  --sb-sel:rgba(0,0,0,.08);--sb-sel-solid:#d6d5d9;--accent:#0088ff;
  --c1:#8e8e93;--c2:#34c759;--c3:#cb30e0;--c4:#0088ff;--c5:#ffcc00;--c6:#ff383c;--c7:#ff8d28;}
body.dark{--sb-bg:#2a292e;--sb-1:rgba(255,255,255,.88);--sb-2:rgba(255,255,255,.55);--sb-3:rgba(255,255,255,.25);
  --sb-sel:rgba(255,255,255,.10);--sb-sel-solid:#3f3e43;--accent:#0091ff;
  --c1:#98989d;--c2:#30d158;--c3:#db34f2;--c4:#0091ff;--c5:#ffd600;--c6:#ff4245;--c7:#ff9230;}
.sb{width:var(--sbw,220px);background:var(--sb-bg);border-radius:10px;padding:6px 0;
  box-shadow:0 2px 10px rgba(0,0,0,.12);--rowbg:var(--sb-bg);}
.r{display:grid;grid-template-columns:20px 1fr;column-gap:6px;align-items:center;
  height:32px;margin:0 8px;padding:0 4px 0 calc(4px + var(--lvl) * 14px);border-radius:6px;--rowbg:var(--sb-bg);}
.r.two{height:46px;align-items:start;}
.r.two .ico{margin-top:8px;}
.r.two .stack{padding-top:8px;}
.r.sel{background:var(--sb-sel);--rowbg:var(--sb-sel-solid);}
.ico{position:relative;width:20px;height:18px;display:flex;align-items:center;justify-content:center;}
.g{display:inline-block;-webkit-mask-size:contain;mask-size:contain;-webkit-mask-repeat:no-repeat;
  mask-repeat:no-repeat;-webkit-mask-position:center;mask-position:center;background-color:currentColor;flex:none;}
.k-ico{color:var(--accent);} .k-ant{color:var(--sb-2);}
.icobadge{position:absolute;right:-4px;bottom:-3px;width:11px;height:11px;border-radius:50%;
  background:var(--rowbg);display:flex;align-items:center;justify-content:center;color:var(--sb-2);}
.stack{min-width:0;}
.tl{display:flex;align-items:center;min-width:0;height:16px;}
.nm{flex:1 1 auto;min-width:0;font-size:13px;line-height:16px;color:var(--sb-1);
  white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}
.cnt{flex:none;font-size:10px;line-height:16px;color:var(--sb-3);margin-left:6px;text-align:right;}
.cnt.slot{font-variant-numeric:tabular-nums;min-width:2ch;}
.ant{flex:none;display:flex;align-items:center;justify-content:center;margin-left:4px;height:16px;}
.ant.slot{width:13px;}
.st{display:flex;align-items:center;gap:4px;margin-top:1px;height:13px;min-width:0;}
.stx{flex:1 1 auto;font-size:10px;line-height:13px;color:var(--sb-2);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;min-width:0;}
.st .ant{margin-left:auto;}
/* Finder's stack: 10pt dots, 5pt step, right-aligned, later tags in front, a 1pt
   knockout ring in the row's colour. Fill = system colour + 20% white; edge = system colour. */
.dots{flex:none;display:flex;flex-direction:row-reverse;justify-content:flex-start;margin-left:6px;height:10px;}
.dot{position:relative;flex:none;width:10px;height:10px;border-radius:50%;margin-left:-5px;
  background:color-mix(in srgb,var(--dc) 80%,white);
  box-shadow:inset 0 0 0 .5px var(--dc),0 0 0 1px var(--rowbg);}
.dot:last-child{margin-left:0;}
.c1{--dc:var(--c1);} .c2{--dc:var(--c2);} .c3{--dc:var(--c3);} .c4{--dc:var(--c4);}
.c5{--dc:var(--c5);} .c6{--dc:var(--c6);} .c7{--dc:var(--c7);}
/* context menu: macOS 26 shape, approximate (material faked as a flat fill) */
.menu{width:214px;padding:5px;border-radius:11px;font-size:13px;line-height:16px;
  background:rgba(246,246,248,.96);color:rgba(0,0,0,.85);
  box-shadow:0 0 0 .5px rgba(0,0,0,.18),0 10px 30px rgba(0,0,0,.22);}
body.dark .menu{background:rgba(44,43,48,.96);color:rgba(255,255,255,.88);
  box-shadow:0 0 0 .5px rgba(255,255,255,.18),0 10px 30px rgba(0,0,0,.5);}
.mi{display:flex;align-items:center;height:24px;padding:0 10px;border-radius:6px;}
.chev{margin-left:auto;opacity:.55;font-size:15px;}
.msep{height:1px;margin:5px 10px;background:rgba(127,127,127,.28);}
.mrow{gap:7px;--rowbg:transparent;}
.mdot{width:13px;height:13px;border-radius:50%;flex:none;
  background:color-mix(in srgb,var(--dc) 80%,white);box-shadow:inset 0 0 0 .5px var(--dc);}
.mi.hot{background:var(--accent);color:#fff;}
.chk{width:12px;flex:none;font-size:12px;margin-right:4px;}
.mi .mdot{margin-right:7px;}
.mpair{display:flex;align-items:flex-start;}
.msub{margin:118px 0 0 -6px;}
.ring{flex:none;display:flex;margin-left:auto;margin-top:-2px;}
.rtrack{fill:none;stroke:var(--sb-3);stroke-width:2;}
.rfill{fill:none;stroke:var(--accent);stroke-width:2;}
/* guides: outline every trailing slot, so alignment (or its absence) shows */
body.guides .cnt{outline:1px dashed #e0368c;outline-offset:0;}
body.guides .ant{outline:1px dashed #1f9e8f;}
body.guides .dots{outline:1px dashed #7a5cff;outline-offset:1px;}
table.ev{border-collapse:collapse;font-size:12px;margin-top:8px;}
table.ev td,table.ev th{border-top:0.5px solid rgba(127,127,127,.4);padding:5px 12px 5px 0;text-align:left;vertical-align:top;}
table.ev th{font:600 10px var(--mono);letter-spacing:.05em;text-transform:uppercase;opacity:.6;}
code{font-family:var(--mono);font-size:11.5px;}
"""

JS = """
const b=document.body;
function pick(group,val){document.querySelectorAll('[data-g="'+group+'"]').forEach(x=>x.classList.toggle('on',x.dataset.v===val));}
document.querySelectorAll('.chrome button').forEach(btn=>btn.addEventListener('click',()=>{
  const g=btn.dataset.g,v=btn.dataset.v;pick(g,v);
  if(g==='scheme'){b.classList.toggle('dark',v==='dark');b.style.colorScheme=v;}
  if(g==='width'){b.style.setProperty('--sbw',v+'px');}
  if(g==='guides'){b.classList.toggle('guides',v==='on');}
}));
"""

EVIDENCE = [
    ("Row height 32 pt; two-line 46 pt", "<code>ProjectCellSpec.singleLineHeight</code>, <code>rowHeight(twoLine:)</code>"),
    ("Icon column 20 pt, symbol 16 pt; icon→text 6 pt", "<code>ProjectCellSpec.iconWidth</code>, <code>iconSymbolConfig</code>, <code>iconToText</code>"),
    ("Name 13 pt body; count 10 pt footnote, tertiary", "<code>titleFont</code>, <code>countFont</code>, <code>countField</code>"),
    ("Name→count 6 pt; count→antenna 4 pt; trailing inset 4 pt", "<code>titleInternal</code>, <code>subtitleInternal</code>, <code>trailingInset</code>"),
    ("Antenna outermost on one-line rows; on the subtitle line on two-line rows", "<code>iconCell</code> and <code>projectTwoLineCell</code> in ProjectSidebarOutline.swift"),
    ("Indent 14 pt per level", "<code>outlineView.indentationPerLevel = 14</code>"),
    ("Column 200 min / 220 ideal / 300 max (unchanged, owner 5 Dec 2026)", "<code>SidebarAutoCollapse</code> in DetailFloor.swift"),
    ("Menu items and their order; agent-access group; folder menu", "<code>buildProjectMenu</code>, <code>buildFolderMenu</code> in ProjectSidebarOutline.swift; strings from <code>locales/en/desktop.json</code>"),
    ("Menu colour row: red, orange, yellow, green, blue, purple, grey", "Finder's order. <b>Dot size, gap, applied and hover marks not measured</b>"),
    ("Run ring 16 pt, 2 pt stroke, tertiary track, accent fill; ring beats antenna in the subtitle slot", "<code>SidebarActivityRing.side</code>, <code>lineWidth</code>; <code>cellRightSlot</code>"),
    ("Submenu colour names", "The system's localised label names (<code>NSWorkspace.fileLabels</code>); <b>Finder Tags</b> is new copy"),
    ("Menu shape and material", "<b>Approximate</b>: macOS 26 radius and item height by eye"),
    ("Dot 10 pt, step 5 pt, right-aligned, last-stored tag in front", "Measured from a 2x Finder list-view screenshot, 5 Dec 2026; order read from <code>kMDItemUserTags</code>"),
    ("Dot fill ≈ system colour + 20% white; edge ≈ system colour", "Fitted to dark-mode pixels; <b>light mode not measured</b>"),
    ("Sidebar background, selection grey", "<b>Approximate</b>: the real sidebar is a vibrant material"),
]


def build() -> str:
    parts = [
        "<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'>",
        "<title>Sidebar · Finder-tag dots and the antenna slot</title>",
        "<style>", CSS, GLYPH_CSS, "</style></head><body>",
        "<h1>Sidebar · Finder-tag dots in an aligned column</h1>",
        "<p class='sub'>Parked behind <code>BristlenoseFinderTags</code>, default off. "
        "Project rows show their folder's macOS Finder tags; sidebar folders show "
        "Bristlenose-only colours. Both draw the same dots, in a right-aligned column like Finder's "
        "list view. This page is about the one thing that decides whether the column aligns: what "
        "sits outboard of it, the session count and the agent-access antenna. Generated by "
        "<code>sidebar-finder-tags.gen.py</code>.</p>",
        "<div class='chrome'><span>Scheme</span>",
        "<button data-g='scheme' data-v='light' class='on'>Light</button>",
        "<button data-g='scheme' data-v='dark'>Dark</button>",
        "<span>Width</span>",
        "<button data-g='width' data-v='220' class='on'>220 ideal</button>",
        "<button data-g='width' data-v='200'>200 min</button>",
        "<button data-g='width' data-v='300'>300 max</button>",
        "<span>Guides</span>",
        "<button data-g='guides' data-v='off' class='on'>Off</button>",
        "<button data-g='guides' data-v='on'>On</button></div>",
        "<div class='key'><span><i class='art'></i>Artefact: what would ship</span>"
        "<span><i class='com'></i>Commentary: why</span></div>",
    ]
    for title, frames, notes in SECTIONS:
        parts.append("<h2>" + esc(title) + "</h2><div class='sect'><div class='frames'>")
        parts.extend(frames)
        parts.append("</div>" + commentary(notes) + "</div>")
    parts.append("<h2>Where the numbers come from</h2><table class='ev'><tr><th>Value</th><th>Source</th></tr>")
    for value, source in EVIDENCE:
        parts.append("<tr><td>" + esc(value) + "</td><td>" + source + "</td></tr>")
    parts.append("</table><script>" + JS + "</script></body></html>")
    return "\n".join(parts)


if __name__ == "__main__":
    OUT.write_text(build(), encoding="utf-8")
    print("wrote", OUT.relative_to(ROOT))
