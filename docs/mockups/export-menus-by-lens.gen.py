"""Generate export-menus-by-lens.html: the toolbar Export popover on every lens, and the
File menu as the aggregate of them all (discussion, owner 9 Dec 2026).

Reads the page chrome and the native popover and menu styles from
notebook-save-panel.html, so the export mockups stay one family. Run from the repo root:

    python3 docs/mockups/export-menus-by-lens.gen.py
"""

from __future__ import annotations

import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "export-menus-by-lens.html"
TITLE = "Export, zoomed out: the popover on every lens, and the File menu (discussion)"

CSS = """<style>
.popov .dv { height:1px; }
.lensgrid { width:100%; display:grid; grid-template-columns:repeat(auto-fill, minmax(330px, 1fr)); gap:26px 22px; align-items:start; }
.lensgrid .mac { display:flex; flex-direction:column; align-items:center; gap:8px; }
.lenstag { font-family:var(--bn-font-mono); font-size:var(--bn-text-badge); color:var(--bn-colour-muted); text-transform:uppercase; letter-spacing:.06em; }
.popov .row.dimrow { opacity:.38; }
.popov .row.gone { text-decoration:line-through; opacity:.45; }
.popov .row.new .tx > div:first-child::after { content:" ●"; color:var(--sys-orange); font-size:9px; vertical-align:2px; }
.popov .chev2 { margin-left:auto; color:light-dark(rgba(0,0,0,.35),rgba(255,255,255,.35)); align-self:center; }
.menu.wide { width:300px; }
.menu .it.dim { color:light-dark(rgba(0,0,0,.3),rgba(255,255,255,.3)); }
.menu .it .k2 { color:light-dark(rgba(0,0,0,.35),rgba(255,255,255,.35)); }
.menu .hdr { font-size:11px; font-weight:600; color:light-dark(rgba(0,0,0,.45),rgba(255,255,255,.5)); padding:5px 10px 1px; }
.menus2 { display:flex; gap:0; align-items:flex-start; }
.menus2 .menu + .menu { margin-left:-6px; margin-top:30px; }
.keyrow { display:flex; gap:1.2rem; flex-wrap:wrap; font-size:var(--bn-text-label); color:var(--bn-colour-muted); margin:.4rem 0 1rem; }
.keyrow .dot { color:var(--sys-orange); }
</style>
"""

# Rows: (icon, title, subtitle, flags). Flags: "chev" (has a submenu), "new", "gone", "dim".
REPORT = ("⇪", "Export Report…", "Self contained HTML", "")
QUOTES = [
    ("⧉", "Copy Quotes", "Lean — quote, code, name, timecode", "chev"),
    ("▤", "Save as Spreadsheet…", "Rich — 11 columns for sorting and analysis", "chev"),
    ("▶", "Extract Video Clips…", "Trimmed clip per quote", ""),
]
MIRO_QUOTES = ("▦", "Send to Miro…", "Quotes as stickies on a new board", "")
FIGJAM = ("⤓", "Send to FigJam…", "A board file for the FigJam plugin", "")
MIRO_SCREENS = ("▦", "Send to Miro…", "Screenshots and their quotes on a new board", "")
SCREENS = [
    ("⧉", "Copy Screens", "Paste into Miro or FigJam", ""),
    ("▣", "Export Screens", "Every screenshot, full size, in a folder", ""),
]
SESSIONS = [("▭", "Reveal Transcripts in Finder", "The transcript files on disk", "")]
NOTEBOOK_NOW = [
    ("⇪", "Export Notebook…", "Self-contained HTML", ""),
    ("▤", "Save Notebook As", "", "chev"),
]
NOTEBOOK_NEW = [("⇪", "Save Notebook As…", "Web page, Markdown or Word", "new")]

LENSES = ["Project", "Sessions", "Quotes", "Codebooks", "Signals", "Discussion", "Screens", "Notebook"]


def row(r: tuple[str, str, str, str]) -> str:
    icon, title, sub, flags = r
    cls = "row" + "".join(f" {f}" for f in ("new", "gone", "dim") if f in flags.split())
    if "dim" in flags.split():
        cls = cls.replace(" dim", " dimrow")
    sub_html = f'<div class="cap2">{sub}</div>' if sub else ""
    chev = '<span class="chev2">⌄</span>' if "chev" in flags.split() else ""
    return f'<div class="{cls}"><span class="ic3">{icon}</span><div class="tx"><div>{title}</div>{sub_html}</div>{chev}</div>'


def popover(groups: list[list[tuple[str, str, str, str]]], anonymise_on: bool = False) -> str:
    sw = "sw2 on" if anonymise_on else "sw2"
    parts = [
        '<div class="popov"><div class="tog"><div><div>Anonymise</div>'
        f'<div class="cap2">Remove participant names</div></div><span class="{sw}"></span></div>'
    ]
    for g in groups:
        if not g:
            continue
        parts.append('<div class="dv"></div>')
        parts.extend(row(r) for r in g)
    parts.append("</div>")
    return "".join(parts)


def today(lens: str) -> list[list[tuple[str, str, str, str]]]:
    boards = [MIRO_QUOTES, FIGJAM]
    if lens == "Quotes":
        return [[REPORT, *QUOTES], boards]
    if lens == "Screens":
        return [[REPORT, *SCREENS], [MIRO_SCREENS]]
    if lens == "Sessions":
        return [[REPORT, *SESSIONS], boards]
    if lens == "Notebook":
        return [NOTEBOOK_NOW, boards]
    return [[REPORT], boards]


def proposed(lens: str) -> list[list[tuple[str, str, str, str]]]:
    own: dict[str, list[tuple[str, str, str, str]]] = {
        "Quotes": [*QUOTES, MIRO_QUOTES, FIGJAM],
        "Screens": [*SCREENS, MIRO_SCREENS],
        "Sessions": SESSIONS,
        "Notebook": NOTEBOOK_NEW,
    }
    return [[REPORT], own.get(lens, [])]


def grid(make, anonymise_on: bool = False) -> str:
    cells = []
    for lens in LENSES:
        cells.append(f'<div class="mac lt"><span class="lenstag">{lens}</span>{popover(make(lens), anonymise_on)}</div>')
    return f'<div class="lensgrid">{"".join(cells)}</div>'


def menu_item(text: str, key: str = "", dim: bool = False, chev: bool = False) -> str:
    cls = "it dim" if dim else "it"
    right = f'<span class="k2">{key}</span>' if key else ('<span class="k2">›</span>' if chev else "")
    return f'<div class="{cls}"><span>{text}</span>{right}</div>'


SEP = '<div class="sep"></div>'


def file_menu_a() -> str:
    """Everything in File, grouped by lens, each group dimmed off its lens (on Quotes here)."""
    items = [
        menu_item("New Project", "⌘N"), menu_item("Add Files…", "⇧⌘A"), menu_item("Import", chev=True), SEP,
        menu_item("Export Report…", "⇧⌘E"), SEP,
        menu_item("Copy Quotes", chev=True), menu_item("Save Quotes as Spreadsheet", chev=True),
        menu_item("Extract Video Clips…"), menu_item("Send Quotes to Miro…"), menu_item("Send Quotes to FigJam…"), SEP,
        menu_item("Copy Screens", dim=True), menu_item("Export Screens", dim=True),
        menu_item("Send Screens to Miro…", dim=True), SEP,
        menu_item("Save Notebook As…", dim=True), SEP,
        menu_item("Show Transcripts in Finder"), SEP,
        menu_item("Print…", "⌘P"),
    ]
    return f'<div class="menu wide">{"".join(items)}</div>'


def file_menu_b() -> str:
    """File keeps Export Report… on top; every lens's exports are one Export submenu."""
    file_items = [
        menu_item("New Project", "⌘N"), menu_item("Add Files…", "⇧⌘A"), menu_item("Import", chev=True), SEP,
        menu_item("Export Report…", "⇧⌘E"), '<div class="it hi"><span>Export</span><span class="k">›</span></div>', SEP,
        menu_item("Show Transcripts in Finder"), SEP, menu_item("Print…", "⌘P"),
    ]
    sub = [
        '<div class="hdr">Quotes</div>', menu_item("Copy Quotes", chev=True), menu_item("Save as Spreadsheet", chev=True),
        menu_item("Extract Video Clips…"), menu_item("Send to Miro…"), menu_item("Send to FigJam…"), SEP,
        '<div class="hdr">Screens</div>', menu_item("Copy Screens", dim=True), menu_item("Export Screens", dim=True),
        menu_item("Send to Miro…", dim=True), SEP,
        '<div class="hdr">Notebook</div>', menu_item("Save Notebook As…", dim=True),
    ]
    return (
        '<div class="menus2"><div class="menu wide">' + "".join(file_items) + "</div>"
        '<div class="menu wide">' + "".join(sub) + "</div></div>"
    )


def head() -> str:
    src = (HERE / "notebook-save-panel.html").read_text(encoding="utf-8")
    top = src[: src.index("</head>")]
    return re.sub(r"<title>.*?</title>", f"<title>{TITLE}</title>", top, count=1)


def sec(h: str, sub: str) -> str:
    return f'<div class="sec-head"><h2>{h}</h2><p class="sub">{sub}</p></div>'


def frame(cap: str, body: str) -> str:
    return (
        '<div class="frame"><div class="frame-bar"><span class="tl"></span><span class="tl"></span>'
        f'<span class="tl"></span><span class="cap">{cap}</span></div><div class="frame-body">{body}</div></div>'
    )


def comm(html: str) -> str:
    return f'<div class="comm"><span class="tag">Commentary</span>{html}</div>'


MASTHEAD = """<div class="masthead">
  <div class="eyebrow">Discussion · desktop and web · Export · 9 Dec 2026</div>
  <h1>Export, zoomed out: the popover on every lens, and the File menu</h1>
  <p>Owner, 9 Dec 2026: “I actually think you shouldn’t be offering the toolbar export for Miro and FigJam from the Notebook, it feels like the feature belongs to the Quotes lens because it very exactly offers that. Perhaps we should have a rule that Export the Web Report is on every lens as the first choice, then a separator, and then lens-specific options … how the File menu plays out, which would be a complete aggregation of all the options.”</p>
  <p>Below: what ships today, read from the code; the rule applied to every lens; the File menu two ways; and the questions. Nothing is built.</p>
</div>
<div class="controls"><span class="lbl">Page palette</span><button class="pbtn on" onclick="setPal('default', this)">Default</button><button class="pbtn" onclick="setPal('edo', this)">Edo</button></div>
<div class="key">
  <span><span class="sw-a"></span><b>Artefact</b>: native macOS popovers and menus, drawn by eye. The words are shipped strings, except where marked new.</span>
  <span><span class="sw-c"></span><b>Commentary</b>: hatched.</span>
</div>
"""

TODAY_NOTE = """<p>Read from <code>ContentView.swift</code> (<code>ExportPopoverContent</code>), the shipped app on <code>main</code> plus the Notebook branch:</p>
<ul>
<li><b>Miro and FigJam are on every lens</b> but Screens, below a separator. On Screens, Miro sends screenshots instead (its own subtitle), and FigJam is absent.</li>
<li><b>The Notebook is the only lens without Export Report…</b>. It was dropped on 3 Dec because, beside Export Notebook…, “it confused”.</li>
<li><b>The rule had been written before.</b> <code>docs/mockups/export-popover-lenses.html</code>, the one that shipped, says: “keeps a fixed frame — Anonymise + Export Report are on every tab — and morphs only the middle block to fit the lens you’re on.” Miro and FigJam came later and broke it.</li>
<li><b>One action, two names:</b> “Reveal Transcripts in Finder” in the popover, and “Show Transcripts in Finder” in the Project menu.</li>
</ul>"""

RULE_NOTE = """<h3>The rule</h3>
<ol>
<li><b>Anonymise</b>, the frame’s header. It governs every row below it, so it stays first and the same everywhere.</li>
<li><b>Export Report…</b>, on every lens, always the first row.</li>
<li>A separator, then <b>what this lens alone offers</b>, if anything. A lens with nothing of its own shows only Export Report…, with no separator after it.</li>
</ol>
<h3>What moves</h3>
<ul>
<li><b>Miro and FigJam go back to Quotes</b>, the lens whose content they send. Miro stays on Screens because there it sends screenshots, which belong to that lens.</li>
<li><b>The Notebook gets Export Report… back</b>, first. Beside “Save Notebook As…” it no longer reads as the notebook’s own export, which was the 3 Dec worry.</li>
<li><b>Project, Codebooks, Signals and Discussion</b> show only Export Report…: the report is their export. Future rows (Export Codebook, signals as a spreadsheet) would go under the separator.</li>
<li><b>Slack and Teams</b>, when they come, are the Notebook’s rows: they send the notebook.</li>
</ul>
<p>The browser’s Export menu follows the same rule.</p>"""

FILE_NOTE = """<h3>Two ways to aggregate</h3>
<p><b>A. Flat in File.</b> Every export in one section of the File menu, grouped by lens with separators, each group dimmed off its lens. This is “menus dim, toolbars morph”, and how File treats the Screens and Notebook rows today. Off its lens an item needs its noun (“Save Quotes as Spreadsheet”, “Send Quotes to Miro…”, “Send Screens to Miro…”), so a few strings get longer. It makes a long File menu: about eleven export items.</p>
<p><b>B. One Export submenu</b> (<b>recommended</b>). Export Report… stays at the top of File, with ⇧⌘E. Beside it, <b>Export ›</b> holds every lens’s exports under section headers (Quotes, Screens, Notebook), the system’s own menu section headings, so the items keep their short names. This is how Photos (File ▸ Export ›) and Pages (File ▸ Export To ›) group theirs. The File menu stays short and everything is one level down.</p>
<p><b>Either way, the Quotes menu.</b> Today it also carries Copy Quotes, Save as Spreadsheet, Extract Video Clips, Send to Miro and Send to FigJam. If File aggregates them, the Quotes menu can keep them as its own, the way Photos’ Image menu repeats some File items, or drop them (question 4).</p>"""

QUESTIONS = """<p><b>1. The rule:</b> Anonymise, Export Report…, a separator, then the lens’s own (<b>recommended</b>), on the Mac and in the browser.</p>
<p><b>2. Miro and FigJam</b> on Quotes only, and Miro on Screens for screenshots (<b>recommended</b>).</p>
<p><b>3. The File menu:</b> B, one Export › submenu with section headers (<b>recommended</b>), or A, flat with dimmed groups.</p>
<p><b>4. The Quotes menu</b> keeps its export items as well (<b>recommended</b>: it is the lens’s own menu), or they live in File only.</p>
<p><b>5. One name for the transcripts:</b> “Show Transcripts in Finder” everywhere, macOS’s current word (<b>recommended</b>; the popover’s “Reveal…” changes in 21 languages).</p>
<p><b>6. The Notebook:</b> Export Report… comes back first (<b>recommended</b>), reversing the 3 Dec drop now that its own row is Save Notebook As….</p>"""

SCRIPT = """<script>
function setPal(p, btn) {
  document.documentElement.setAttribute('data-color-theme', p);
  document.querySelectorAll('.controls .pbtn').forEach(b => b.classList.toggle('on', b === btn));
}
</script>"""


def body() -> str:
    parts = [
        MASTHEAD,
        sec("1. Today: the Export popover on each lens", "As built: main plus the Notebook branch."),
        frame("toolbar ▸ Export · today", grid(today)),
        comm(TODAY_NOTE),
        sec(
            "2. Proposed: Export Report first on every lens, a separator, then the lens’s own",
            "Anonymise stays the header. The orange dot marks a row new to that lens.",
        ),
        frame("toolbar ▸ Export · proposed · new words: the Notebook row and its subtitle (from Save Notebook As, round 3)", grid(proposed)),
        comm(RULE_NOTE),
        sec("3. The File menu: the aggregate of every lens", "Drawn with the Quotes lens in front, so the other lenses’ items are dimmed."),
        frame(
            "A · flat in File · new words: “Save Quotes as Spreadsheet”, “Send Quotes to Miro…”, “Send Quotes to FigJam…”, “Send Screens to Miro…”",
            f'<div class="mac lt">{file_menu_a()}</div>',
        ),
        frame("B · Export › submenu with section headers · new words: “Export”, the three headers", f'<div class="mac lt">{file_menu_b()}</div>'),
        comm(FILE_NOTE),
        sec("Yours to decide", "Each with a recommendation."),
        comm(QUESTIONS),
    ]
    return '<body>\n<div class="wrap">\n' + "\n".join(parts) + "\n</div>\n" + SCRIPT + "\n</body>\n</html>\n"


def main() -> None:
    OUT.write_text(head() + CSS + "</head>\n" + body(), encoding="utf-8")


if __name__ == "__main__":
    main()
