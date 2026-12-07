"""Generate notebook-block-menus.html: a PROPOSAL for the right-click menu on the
notebook's blocks (owner, 7 Dec 2026: "propose right click context menus for
blocks and multi-selects of blocks, homogeneous and mixed, contiguous and
separate", then "build the mockup").

The page is the notebook as committed: the shipped theme, the committed
notebook.css (read from git HEAD), the quote block captured from the running
lens (notebook-grip-lab.evidence.html) and the signal card captured on 4 Dec
(notebook-signal-add.card.html), with invented words. The selection frames are
placed by the product's own code (frontend/src/utils/blockFrames.ts, compiled
here), so they are the frames the notebook draws.

Every menu word is read from bristlenose/locales/en/ by its key, except those in
NEW, which have no key yet; each frame's title bar names the new ones. The Mac
menu is drawn as an approximation of the macOS 26 menu (the app's is AppKit's
own); the browser frame uses the shipped insert menu's panel.

Run: .venv/bin/python docs/mockups/notebook-block-menus.gen.py
"""

from __future__ import annotations

import html
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
OUT = Path(__file__).with_suffix("").with_suffix(".html")
EVIDENCE = (HERE / "notebook-grip-lab.evidence.html").read_text(encoding="utf-8")
SIGNAL_CARD = (HERE / "notebook-signal-add.card.html").read_text(encoding="utf-8")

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
    "bristlenose/theme/organisms/signals.css",
    "bristlenose/theme/atoms/button.css",
    "bristlenose/theme/molecules/quote-actions.css",
    "bristlenose/theme/molecules/editable-text.css",
    "bristlenose/theme/molecules/block-frame.css",
    "frontend/src/islands/notebook/notebook-toggle.css",
]
COMMITTED = "frontend/src/islands/notebook/notebook.css"


def inline(path: str) -> str:
    text = (ROOT / path).read_text(encoding="utf-8")
    return f"/* ════ {path} — lines 1–{text.count(chr(10)) + 1} ════ */\n{text}\n"


def committed(path: str) -> str:
    text = subprocess.run(
        ["git", "-C", str(ROOT), "show", f"HEAD:{path}"], capture_output=True, text=True, check=True
    ).stdout
    return f"/* ════ {path} — as committed at HEAD ════ */\n{text}\n"


SHIPPED = "".join(inline(p) for p in THEME) + committed(COMMITTED)

FRAMES_TS = "frontend/src/utils/blockFrames.ts"
FRAMES_JS = subprocess.run(
    [
        "node", "-e",
        "const ts=require('typescript');const fs=require('fs');"
        "process.stdout.write(ts.transpileModule(fs.readFileSync(process.argv[1],'utf8'),"
        "{compilerOptions:{target:ts.ScriptTarget.ES2020,module:ts.ModuleKind.ESNext}}).outputText)",
        str(ROOT / FRAMES_TS),
    ],
    cwd=ROOT / "frontend", capture_output=True, text=True, check=True,
).stdout.replace("export function", "function").replace("export {};", "")

# ── Strings ──────────────────────────────────────────────────────────────────

_LOCALES: dict[str, dict] = {}


def s(ref: str, count: int | None = None) -> str:
    """A shipped English string by '<file>:<dotted.key>'; plural keys by count."""
    file, key = ref.split(":")
    if file not in _LOCALES:
        _LOCALES[file] = json.loads((ROOT / f"bristlenose/locales/en/{file}.json").read_text(encoding="utf-8"))
    node = _LOCALES[file]
    parts = key.split(".")
    for p in parts[:-1]:
        node = node[p]
    last = parts[-1]
    if count is not None:
        value = node[last + ("_one" if count == 1 else "_other")]
        return value.replace("{{count}}", str(count))
    return node[last]


# No key yet: the words the menus need that Bristlenose does not ship. Cut, Copy,
# Paste and Delete are AppKit's own words, which it translates in every
# language; the notebook's menu still needs its keys to draw them in the browser.
NEW = {
    "cut": "Cut",
    "copy": "Copy",
    "paste": "Paste",
    "delete": "Delete",
    "moveBlocksUp": "Move Blocks Up",
    "moveBlocksDown": "Move Blocks Down",
    "showInSignals": "Show in Signals",
    "removeCountFromNotebook": "Remove {n} Quotes from Notebook",
    "gather": "Gather Under New Heading",
}


def new(key: str, n: int | None = None) -> str:
    text = NEW[key]
    return text.replace("{n}", str(n)) if n is not None else text


CUT, COPY, PASTE = new("cut"), new("copy"), new("paste")
DELETE = new("delete")
COPY_2 = s("common:export.copyQuotesCount", 2)  # the web's Copy menu word; the Mac table has none
COPY_QUOTE = s("desktop:menu.context.copyQuote")
MOVE_UP, MOVE_DOWN = s("notebook:format.moveBlockUp"), s("notebook:format.moveBlockDown")
STAR = s("desktop:menu.quotes.star")
SHOW_CLIP = s("notebook:showClip")
SHOW_IN_TRANSCRIPT = s("desktop:menu.quotes.revealInTranscript")
OPEN_TRANSCRIPT_NEW = s("desktop:menu.context.openTranscriptInNewWindow")
SHOW_IN_QUOTES = s("desktop:menu.context.showInQuotes")
HEADING = s("notebook:format.heading")
INSERT = s("notebook:insert.menuItem")
REMOVE = s("notebook:removeFromNotebook")

# ── Page content ─────────────────────────────────────────────────────────────


def quote(text: str, name: str, code: str, secs: int) -> str:
    """The captured card with other (invented) words, speaker and time."""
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


def signal() -> str:
    """A signal block as NotebookLens.tsx draws one: title slot, the place, the card, note slot."""
    return (
        '<div class="bn-nb-evidence" data-status="ok" role="group">'
        f'<input class="bn-nb-embed-title" placeholder="{s("notebook:blockTitlePlaceholder")}" value="">'
        '<div class="signal-cards bn-nb-signal">'
        '<div class="signal-card-location bn-nb-signal-place">Sign-up: bank details</div>'
        f"{SIGNAL_CARD}</div>"
        f'<textarea class="bn-nb-note" rows="1" placeholder="{s("notebook:notePlaceholder")}"></textarea>'
        "</div>"
    )


H1 = "<h2>Where people stop</h2>"
P1 = (
    "<p>Across the first four sessions, asking for bank details is where momentum goes. "
    "Nobody objected to the bank itself; what was missing was a reason, given before the ask.</p>"
)
Q1 = EVIDENCE
Q2 = quote("If it had said it was for the refund, I’d have typed it straight in.", "Sam", "p2", 252)
Q3 = quote("My sister did it last year, so I knew it was fine.", "Ade", "p3", 95)
P2 = "<p>The two who carried on had been told why by a friend.</p>"
SIG = signal()
P3 = "<p>Check: did anyone mention the email?</p>"


def page(blocks: list[tuple[str, bool]], at: int) -> str:
    """The notebook's page: (markup, picked) per block; `at` is the block under the pointer."""
    out = []
    for i, (markup, picked) in enumerate(blocks):
        attrs = (' data-picked=""' if picked else "") + (' data-ptr=""' if i == at else "")
        # The block element itself carries the marks, as ProseMirror's top-level node does.
        tag_end = markup.index(">")
        if markup[tag_end - 1] == "/":
            tag_end -= 1
        out.append(markup[:tag_end] + attrs + markup[tag_end:])
    return '<div class="bn-nb-doc mk-page">' + "".join(out) + "</div>"


# ── Menus ────────────────────────────────────────────────────────────────────

def mac_menu(groups: list[list[str]], checked: tuple[str, ...] = ()) -> str:
    rows: list[str] = []
    for g in groups:
        if rows:
            rows.append("<hr>")
        for item in g:
            tick = '<span class="mk-tick">✓</span>' if item in checked else '<span class="mk-tick"></span>'
            rows.append(f"<div>{tick}{html.escape(item)}</div>")
    return '<div class="mk-mac" role="presentation">' + "".join(rows) + "</div>"


def web_menu(groups: list[list[str]]) -> str:
    rows: list[str] = []
    for g in groups:
        if rows:
            rows.append('<li class="mk-web-sep" role="separator"></li>')
        for item in g:
            rows.append(f'<li class="bn-nb-insert-row bn-nb-insert-drawn" role="menuitem">{html.escape(item)}</li>')
    return '<ul class="bn-nb-insert mk-web" role="menu">' + "".join(rows) + "</ul>"


CASES = [
    {
        "id": "text",
        "title": "One text block",
        "where": "a paragraph, picked by its grip",
        "page": page([(H1, False), (P1, True), (Q1, False)], 1),
        "menu": [[CUT, COPY, PASTE], [MOVE_UP, MOVE_DOWN], [HEADING, INSERT], [DELETE]],
        "new": [CUT, COPY, PASTE, DELETE],
        "note": (
            "A paragraph is reached by its grip, or by right-clicking inside a selection that holds it. "
            "Right-clicking its words with nothing picked keeps WebKit's text menu (Look Up, spelling, "
            "Services), as N18 has it today. On a heading, Heading wears its tick and turns it back into "
            "a paragraph, as the Format menu's does."
        ),
    },
    {
        "id": "quote",
        "title": "One quote card",
        "where": "anywhere on the card but its title and note",
        "page": page([(P1, False), (Q1, True), (P2, False)], 1),
        "menu": [
            [CUT, COPY, COPY_QUOTE, PASTE],
            [MOVE_UP, MOVE_DOWN],
            [STAR, SHOW_CLIP],
            [SHOW_IN_TRANSCRIPT, OPEN_TRANSCRIPT_NEW, SHOW_IN_QUOTES],
            [INSERT],
            [REMOVE],
        ],
        "new": [CUT, COPY, PASTE],
        "note": (
            "Today's notebook card menu (Star, Copy Quote, Remove from Notebook, the transcript pair) "
            "keeps its items and gains the block's. Copy carries the block (paste it back into a notebook, "
            "or as rich text elsewhere); Copy Quote is the house plain line for Slack or email. Show Clip "
            "says Hide Clip when the clip is open, and is absent for a session with no recording. "
            "Show in Quotes is a shipped word in a new place."
        ),
    },
    {
        "id": "signal",
        "title": "One signal card",
        "where": "anywhere on the card but its title and note",
        "page": page([(P2, False), (SIG, True), (P3, False)], 1),
        "menu": [[CUT, COPY, PASTE], [MOVE_UP, MOVE_DOWN], [new("showInSignals")], [INSERT], [REMOVE]],
        "new": [CUT, COPY, PASTE, new("showInSignals")],
        "note": (
            "No Star and no Copy Quote: a signal is not one quote. Its quotes keep their own menus "
            "(right-click one inside the card for Star and Show in Transcript), as on the Signals lens. "
            "Show in Signals is new: it opens the Signals lens at this card."
        ),
    },
    {
        "id": "quotes",
        "title": "Several quotes, together",
        "where": "inside a run of three picked quotes",
        "page": page([(P1, False), (Q1, True), (Q2, True), (Q3, True), (P2, False)], 2),
        "menu": [
            [CUT, COPY, s("desktop:menu.quotes.copyQuotes"), PASTE],
            [new("moveBlocksUp"), new("moveBlocksDown")],
            [s("desktop:menu.quotes.starCount", 3)],
            [new("removeCountFromNotebook", 3)],
        ],
        "new": [CUT, COPY, PASTE, new("moveBlocksUp"), new("moveBlocksDown"), new("removeCountFromNotebook", 3)],
        "note": (
            "Everything that needs one place goes: the transcript pair, Show Clip, Insert. Star counts "
            "what it stars, as the Quotes menu does (Unstar 3 Quotes when all three are starred). Remove "
            "counts too, because it is the only item that takes several things away at once."
        ),
    },
    {
        "id": "mixed",
        "title": "Mixed, together",
        "where": "inside a run of heading, paragraph and two quotes",
        "page": page([(H1, True), (P1, True), (Q1, True), (Q2, True), (P2, False)], 1),
        "menu": [
            [CUT, COPY, COPY_2, PASTE],
            [new("moveBlocksUp"), new("moveBlocksDown")],
            [s("desktop:menu.quotes.starCount", 2)],
            [DELETE],
        ],
        "new": [CUT, COPY, PASTE, new("moveBlocksUp"), new("moveBlocksDown"), DELETE],
        "note": (
            "An item shows when it acts on at least one picked block, and says how many: Star 2 Quotes "
            "and Copy 2 Quotes count only the quotes. Once writing is in the selection the last item is "
            "Delete, the Mac's word: the quotes leave the notebook and stay in Quotes, the writing goes, "
            "and Undo brings back both."
        ),
    },
    {
        "id": "scattered-a",
        "title": "Mixed, with gaps: §9 #5 (a) or (b)",
        "where": "inside a selection of two quotes and a paragraph, apart",
        "page": page([(Q1, True), (P2, False), (Q2, True), (P3, True), (Q3, False)], 2),
        "menu": [
            [CUT, COPY, COPY_2, PASTE],
            [new("moveBlocksUp"), new("moveBlocksDown")],
            [s("desktop:menu.quotes.starCount", 2)],
            [DELETE],
        ],
        "new": [CUT, COPY, PASTE, new("moveBlocksUp"), new("moveBlocksDown"), DELETE],
        "note": (
            "The same menu as together. What Move does is §9 #5: (a) gathers the picked blocks at the "
            "first one and steps them as one; (b) steps each past its neighbour, gaps kept. Cut then "
            "Paste gathers them in page order either way (your ruling)."
        ),
    },
    {
        "id": "scattered-c",
        "title": "Mixed, with gaps: §9 #5 (c)",
        "where": "the same selection",
        "page": page([(Q1, True), (P2, False), (Q2, True), (P3, True), (Q3, False)], 2),
        "menu": [
            [CUT, COPY, COPY_2, PASTE],
            [s("desktop:menu.quotes.starCount", 2)],
            [DELETE],
        ],
        "new": [CUT, COPY, PASTE, DELETE],
        "note": (
            "(c) Move is not offered with gaps. The Format menu greys it today; a context menu leaves it "
            "out rather than show a dead row (rule 2). Cut and Paste is the way to gather."
        ),
    },
    {
        "id": "gather",
        "title": "Your call: Gather Under New Heading",
        "where": "the same selection",
        "page": page([(Q1, True), (P2, False), (Q2, True), (P3, True), (Q3, False)], 2),
        "menu": [
            [CUT, COPY, COPY_2, PASTE],
            [new("moveBlocksUp"), new("moveBlocksDown"), new("gather")],
            [s("desktop:menu.quotes.starCount", 2)],
            [DELETE],
        ],
        "new": [CUT, COPY, PASTE, new("moveBlocksUp"), new("moveBlocksDown"), new("gather"), DELETE],
        "note": (
            "A new feature, not in the proposal's table: the picked blocks move, in page order, under a "
            "new empty heading put where the first one was, with the caret in the heading. It is the "
            "storytelling step (pick scattered quotes, gather them, name the group) in one choice."
        ),
    },
]

# The browser draws the same list as the grip's menu (§9 #3).
WEB_CASE = CASES[4]

POINTER = (
    '<svg class="mk-ptr" viewBox="0 0 12 18" width="12" height="18" aria-hidden="true">'
    '<path d="M1 1v14l3.6-3.4 2.4 5.4 2.2-1-2.4-5.3H12z" fill="#000" stroke="#fff" stroke-width="1"/></svg>'
)


def frame(case: dict, web: bool = False) -> str:
    menu = web_menu(case["menu"]) if web else mac_menu(case["menu"])
    new_words = ", ".join(dict.fromkeys(case["new"]))
    where = "Browser: the grip's menu" if web else "Mac app: right-click"
    bar = (
        f'<div class="mk-title"><b>{html.escape(case["title"])}</b> · {where}, {html.escape(case["where"])}'
        f'<span class="mk-new">New words: {html.escape(new_words)}</span></div>'
    )
    stage = f'<div class="mk-stage">{case["page"]}{POINTER}{menu}</div>'
    note = (
        '<aside class="commentary mk-note"><span class="label">Commentary</span>'
        f"<p>{html.escape(case['note'])}</p></aside>"
    )
    return f'<section class="mk-case" id="{case["id"]}{"-web" if web else ""}"><div class="mk-frame">{bar}{stage}</div>{note}</section>'


CHROME = """
html { color-scheme: light dark; }
html[data-scheme=light] { color-scheme: light; }
html[data-scheme=dark] { color-scheme: dark; }
*, ::before, ::after { box-sizing: border-box; }
body { margin: 0; background: var(--bn-colour-bg); color: var(--bn-colour-text); font-family: var(--bn-font-body); font-size: var(--bn-text-body); }
/* Cards below the fold would not paint in a screenshot. */
.quote-group .quote-card { content-visibility: visible; }
.mk-head { padding: 22px 32px 0; }
h1.mk { font-size: 20px; font-weight: var(--bn-weight-emphasis); margin: 0 0 4px; }
p.mk-sub { margin: 0 0 14px; color: var(--bn-colour-muted); max-inline-size: 60rem; }
.mk-key { display: flex; gap: 18px; margin: 0 0 10px; font-size: 12px; color: var(--bn-colour-muted); }
.mk-key span::before { content: ""; display: inline-block; inline-size: 12px; block-size: 12px; margin-inline-end: 6px; vertical-align: -2px; border: 1px solid var(--bn-colour-border); }
.mk-key .hatch::before { background: repeating-linear-gradient(135deg, var(--bn-colour-border) 0 3px, transparent 3px 6px); }
.mk-bar { position: sticky; top: 0; z-index: 50; display: flex; flex-wrap: wrap; gap: 6px 18px; align-items: center;
  padding: 8px 32px; background: var(--bn-colour-bg); border-block: 1px solid var(--bn-colour-border); font-size: 12px; }
.mk-bar a { color: var(--bn-colour-accent); text-decoration: none; }
.mk-bar select { font: inherit; font-size: 12px; }
.mk-frame { margin: 18px 32px 0; border: 1px solid var(--bn-colour-border); border-radius: 8px; overflow: hidden; }
.mk-frame > .mk-title { display: flex; gap: 6px; flex-wrap: wrap; font: 11px var(--bn-font-mono); padding: 5px 10px; background: var(--bn-colour-hover); color: var(--bn-colour-muted); border-block-end: 1px solid var(--bn-colour-border); }
.mk-frame > .mk-title b { color: var(--bn-colour-text); font-weight: var(--bn-weight-mono-emphasis); }
.mk-new { margin-inline-start: auto; color: var(--bn-colour-text); }
.mk-stage { position: relative; padding: 28px 40px 36px 60px; min-block-size: 200px; }
.mk-page { max-inline-size: 36rem; }
.mk-ptr { position: absolute; z-index: 6; pointer-events: none; }

/* An approximation of the macOS 26 menu: the app's is AppKit's own, not CSS. */
.mk-mac { position: absolute; z-index: 5; min-inline-size: 200px; padding: 5px; border-radius: 10px;
  font: 13px/1 -apple-system, "SF Pro Text", system-ui, sans-serif;
  background: light-dark(rgba(246,246,246,.97), rgba(40,40,42,.97)); backdrop-filter: blur(24px) saturate(1.6);
  box-shadow: 0 0 0 .5px light-dark(rgba(0,0,0,.18), rgba(255,255,255,.18)), 0 10px 30px rgba(0,0,0,.22);
  color: light-dark(#1d1d1f, #f2f2f2); }
.mk-mac div { block-size: 22px; display: flex; align-items: center; padding-inline-end: 14px; border-radius: 5px; white-space: nowrap; }
.mk-mac .mk-tick { inline-size: 22px; text-align: center; font-size: 12px; }
.mk-mac hr { border: 0; block-size: 1px; margin: 5px 10px; background: light-dark(rgba(0,0,0,.12), rgba(255,255,255,.14)); }

/* The browser's menu: the shipped insert-menu panel, placed in the frame. */
.mk-web.bn-nb-insert { position: absolute; max-block-size: none; overflow: visible; }
/* NEW: a separator row; the insert menu has none. */
.mk-web-sep { block-size: 1px; margin: 5px 10px; background: var(--bn-colour-border); }

.commentary { margin: 10px 32px 34px; padding: 12px 18px; border: 7px solid transparent; border-inline-start: 3px solid var(--bn-colour-border);
  background: linear-gradient(var(--bn-colour-bg), var(--bn-colour-bg)) padding-box,
    repeating-linear-gradient(135deg, var(--bn-colour-border) 0 5px, transparent 5px 10px) border-box; max-inline-size: 60rem; }
.commentary .label { font: 11px var(--bn-font-mono); text-transform: uppercase; letter-spacing: .06em; color: var(--bn-colour-muted); }
.commentary p { margin: 6px 0 0; }
.commentary h2 { font-size: 15px; margin: 18px 0 6px; }
.commentary li { margin-block-end: 5px; }
.commentary table { border-collapse: collapse; font-size: 13px; }
.commentary td, .commentary th { border: 1px solid var(--bn-colour-border); padding: 4px 8px; text-align: start; vertical-align: top; }
"""

JS = """
function layout() {
  for (const stage of document.querySelectorAll('.mk-stage')) {
    const doc = stage.querySelector('.bn-nb-doc');
    if (!doc.classList.contains('bn-block-frame-host')) doc.classList.add('bn-block-frame-host');
    const blocks = [...doc.children].filter((el) => !el.classList.contains('bn-block-frame-layer'));
    const runs = [];
    let run = null;
    for (const b of blocks) {
      if (b.hasAttribute('data-picked')) { if (!run) { run = []; runs.push(run); } run.push(b); }
      else run = null;
    }
    drawBlockFrames(doc, runs);
    const s = stage.getBoundingClientRect();
    const at = doc.querySelector('[data-ptr]').getBoundingClientRect();
    const x = at.left - s.left + Math.min(at.width * 0.62, 380);
    const y = at.top - s.top + Math.min(at.height / 2, 40);
    const ptr = stage.querySelector('.mk-ptr');
    ptr.style.left = x + 'px'; ptr.style.top = y + 'px';
    const menu = stage.querySelector('.mk-mac, .mk-web');
    menu.style.left = (x + 4) + 'px'; menu.style.top = (y + 6) + 'px';
    stage.style.minBlockSize = '0px';
    const need = y + 6 + menu.offsetHeight + 24;
    stage.style.minBlockSize = Math.max(need, 0) + 'px';
  }
}
document.getElementById('mk-palette').addEventListener('change', (e) => {
  document.documentElement.setAttribute('data-color-theme', e.target.value); layout();
});
document.getElementById('mk-scheme').addEventListener('change', (e) => {
  document.documentElement.setAttribute('data-scheme', e.target.value); layout();
});
addEventListener('resize', () => requestAnimationFrame(layout));
document.fonts.ready.then(layout);
layout();
"""


def string_plan() -> str:
    rows = [
        (", ".join([CUT, COPY, PASTE, DELETE]), "every menu",
         "AppKit's own words, translated by AppKit in every language; the browser's menu needs keys for them."),
        (new("moveBlocksUp") + ", " + new("moveBlocksDown"), "several blocks",
         "Plural of the shipped Move Block Up / Down, as the Format menu would say for a selection."),
        (new("showInSignals"), "a signal card", "Sibling of the shipped Show in Quotes."),
        ("Remove {count} Quotes from Notebook", "several quotes only",
         "Plural of the shipped Remove from Notebook, _one and _other."),
        (new("gather"), "several blocks (your call)", "Only if you rule it in."),
        ("Copy {count} Quotes", "mixed selections",
         "Shipped in common.json (the web's Copy menu); the Mac table has no counted Copy yet, so it is a "
         "move, not a new word."),
    ]
    body = "".join(
        f"<tr><td>{html.escape(a)}</td><td>{html.escape(b)}</td><td>{html.escape(c)}</td></tr>" for a, b, c in rows
    )
    return f"<table><tr><th>Words</th><th>Where</th><th>Note</th></tr>{body}</table>"


RULES = """
<h2>The rules every frame follows</h2>
<ol>
<li><b>What a right-click acts on, as in the Finder.</b> On a picked block: the whole selection. On a block
that isn't picked: that block becomes the selection first, and its frame shows. On words with nothing
picked, and in a card's title or note: WebKit's text menu, unchanged (N18).</li>
<li><b>One order of groups</b>: clipboard, arrange, the quote, where it came from, writing, remove. A group
that doesn't apply is left out, not greyed.</li>
<li><b>Mixed selections</b>: an item shows when it acts on at least one picked block, and counts what it acts
on ("Star 2 Quotes"), as the Quotes menu does.</li>
<li><b>With gaps</b>: the same menu as together, but for Move (§9 #5). Cut then Paste gathers, in page order.</li>
<li><b>One list, two renderings.</b> The page builds the list; the Mac draws it with AppKit, the browser draws
it as the grip's menu (§9 #3), so the two cannot drift.</li>
</ol>
<h2>Open choices</h2>
<ul>
<li><b>§9 #5</b>, Move with gaps: frames "(a) or (b)" and "(c)".</li>
<li><b>Count Delete?</b> "Delete 4 Blocks" says how much goes; the Finder's Move to Trash doesn't count, and
Undo is there. Drawn uncounted.</li>
<li><b>Gather Under New Heading</b>: in or out (its own frame).</li>
<li><b>Where Paste lands</b>: drawn as "below the block you clicked", never replacing the selection, because a
right-click has no caret. With Cut, that is how a scattered pick is gathered somewhere new.</li>
</ul>
<h2>Fixed since the chat table</h2>
<ul>
<li>Mixed selections now offer <b>Copy 2 Quotes</b>: rule 3 calls for it, and the chat table had left it out.</li>
</ul>
<h2>The words</h2>
"""


def build() -> str:
    frames = "".join(frame(c) for c in CASES) + frame(WEB_CASE, web=True)
    toc = " · ".join(f'<a href="#{c["id"]}">{html.escape(c["title"])}</a>' for c in CASES)
    toc += ' · <a href="#mixed-web">Browser</a> · <a href="#rules">Rules</a>'
    return f"""<!DOCTYPE html>
<html lang="en" data-color-theme="default">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Notebook: right-click menus for blocks</title>
<!-- Generated by docs/mockups/notebook-block-menus.gen.py; edit that, not this. -->
<style>
{SHIPPED}
/* ════ The mockup's own chrome (not the product) ════ */
{CHROME}
</style>
</head>
<body>
<div class="mk-head">
<h1 class="mk">Notebook: the right-click menu on blocks</h1>
<p class="mk-sub">One block, several, mixed, and with gaps. A proposal: every word is shipped except those each
frame's bar names as new.</p>
<div class="mk-key"><span>What ships (the notebook and its menu)</span><span class="hatch">Commentary</span></div>
</div>
<div class="mk-bar">
<label>Palette <select id="mk-palette"><option value="default">Default</option><option value="edo">Edo</option></select></label>
<label>Scheme <select id="mk-scheme"><option value="auto">Auto</option><option value="light">Light</option><option value="dark">Dark</option></select></label>
<span>{toc}</span>
</div>
{frames}
<aside class="commentary" id="rules"><span class="label">Commentary</span>
{RULES}
{string_plan()}
</aside>
<script>
{FRAMES_JS}
{JS}
</script>
</body>
</html>
"""


if __name__ == "__main__":
    OUT.write_text(build(), encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)}")
