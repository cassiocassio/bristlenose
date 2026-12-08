"""Generate notebook-hash-options.html: what `#` should mean in the Notebook,
where it means both "make a heading" (`# ` at a line's start) and "put a tag
chip in" (`#` then a codebook tag). A comparison for the owner to choose from
(docs/design-notebook.md §9.3); nothing here is built.

The shipped stylesheets are inlined from the last commit (`git show HEAD:`),
not the working tree, so another session's uncommitted edits never land in
this file. Each block is headed by its path. The only rule not shipped is the
caret, a stand-in for the system's, in the mockup's own chrome block.

Run: .venv/bin/python docs/mockups/notebook-hash-options.gen.py
"""

from __future__ import annotations

import html
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(__file__).with_suffix("").with_suffix(".html")

INLINED = [
    "bristlenose/theme/tokens.css",
    "bristlenose/theme/tokens-typography.css",
    "bristlenose/theme/tokens-desktop.css",
    "bristlenose/theme/colors/palette-default.css",
    "bristlenose/theme/atoms/badge.css",
    "frontend/src/islands/notebook/notebook.css",
]


def inline(path: str) -> str:
    text = subprocess.run(
        ["git", "show", "HEAD:" + path], cwd=ROOT, capture_output=True, text=True, check=True
    ).stdout
    lines = text.count("\n") + 1
    return f"/* ════ {path} (HEAD) — lines 1–{lines} ════ */\n{text}\n"


SHIPPED = "".join(inline(p) for p in INLINED)

CHROME = """
/* ════ Mockup chrome: frames, key, commentary. Not the product. ════ */
html { color-scheme: light dark; }
html[data-scheme="light"] { color-scheme: light; }
html[data-scheme="dark"] { color-scheme: dark; }
body { margin: 0; padding: 24px 32px 80px; background: var(--bn-colour-bg); color: var(--bn-colour-text);
       font-family: var(--bn-font-body); font-size: var(--bn-text-body); }
h1.mk { font-size: 20px; font-weight: var(--bn-weight-emphasis); margin: 0 0 4px; }
p.mk-sub { margin: 0 0 14px; color: var(--bn-colour-muted); max-inline-size: 64rem; }
.mk-controls { position: sticky; top: 0; z-index: 200; display: flex; gap: 14px; align-items: center; padding: 6px 0;
  background: var(--bn-colour-bg); font: 12px var(--bn-font-mono); color: var(--bn-colour-muted); }
.mk-controls button { font: inherit; padding: 2px 8px; border: 1px solid var(--bn-colour-border); border-radius: 4px;
  background: none; color: var(--bn-colour-text); }
.mk-controls button[aria-pressed="true"] { background: var(--bn-colour-hover); }
.mk-key { display: flex; gap: 18px; margin: 6px 0 18px; font-size: 12px; color: var(--bn-colour-muted); }
.mk-key span::before { content: ""; display: inline-block; inline-size: 12px; block-size: 12px; margin-inline-end: 6px;
  vertical-align: -2px; border: 1px solid var(--bn-colour-border); }
.mk-key .hatch::before { background: repeating-linear-gradient(135deg, var(--bn-colour-border) 0 3px, transparent 3px 6px); }
.mk-scroll { overflow-x: auto; padding-block-end: 8px; }
.mk-matrix { display: grid; grid-template-columns: 9.5rem repeat(6, 13.5rem); gap: 10px; align-items: stretch; }
.mk-colhead { font: 11px var(--bn-font-mono); color: var(--bn-colour-muted); padding: 2px 4px; align-self: end; }
.mk-colhead b { display: block; font-size: 13px; color: var(--bn-colour-text); font-weight: var(--bn-weight-emphasis); }
.mk-rowhead { font: 12px var(--bn-font-mono); color: var(--bn-colour-muted); padding: 8px 6px; border-inline-start: 3px solid var(--bn-colour-border); }
.mk-rowhead b { display: block; font: var(--bn-weight-emphasis) 14px var(--bn-font-body); color: var(--bn-colour-text); margin-block-end: 3px; }
.mk-rowhead.pick { border-inline-start-color: var(--bn-colour-accent); }
.mk-frame { border: 1px solid var(--bn-colour-border); border-radius: 8px; overflow: hidden; color: var(--bn-colour-text);
  background: var(--bn-colour-bg); display: flex; flex-direction: column; }
.mk-frame.dark { color-scheme: dark; color: var(--bn-colour-text); background: var(--bn-colour-bg); }
.mk-bar { font: 11px var(--bn-font-mono); padding: 4px 8px; background: var(--bn-colour-hover); color: var(--bn-colour-muted);
  border-block-end: 1px solid var(--bn-colour-border); display: flex; justify-content: space-between; gap: 6px; }
.mk-bar .chg { color: var(--bn-colour-accent); }
.mk-bar .warn { color: var(--bn-colour-error-text, #b3261e); }
.mk-stage { position: relative; block-size: 13.5rem; padding: 14px 16px 0; overflow: hidden; }
.mk-stage .bn-nb-doc p { margin: 0 0 8px; }
.mk-stage .bn-nb-doc h2 { margin: 6px 0 6px; min-block-size: 1.3em; }
.mk-stage .bn-nb-insert { position: absolute; }
.mk-caret { display: inline-block; inline-size: 1.5px; block-size: 1.05em; background: var(--bn-colour-text);
  vertical-align: -0.15em; margin-inline: 1px; }
.mk-sel { background: color-mix(in srgb, var(--bn-colour-accent) 28%, transparent); }
.mk-fmt { position: absolute; transform: none; }
.mk-menu { position: absolute; font: 13px -apple-system, var(--bn-font-body); inline-size: 13.5rem; padding: 5px; border-radius: 7px;
  border: 1px solid var(--bn-colour-border); background: var(--bn-colour-bg); box-shadow: 0 8px 24px rgba(0,0,0,.2); }
.mk-menu div { display: flex; justify-content: space-between; padding: 2px 10px; border-radius: 4px; }
.mk-menu div.on { background: var(--bn-colour-accent); color: #fff; }
.mk-menu hr { border: none; border-block-start: 1px solid var(--bn-colour-border); margin: 4px 6px; }
.mk-menu kbd { font: inherit; opacity: .7; }
.mk-menubar { font: 13px -apple-system, var(--bn-font-body); display: flex; gap: 16px; padding: 3px 10px; border-block-end: 1px solid var(--bn-colour-border); }
.mk-menubar span.on { background: var(--bn-colour-accent); color: #fff; border-radius: 4px; padding-inline: 6px; margin-inline: -6px; }
.mk-strip { display: grid; grid-template-columns: repeat(4, 13.5rem); gap: 10px; margin-block-start: 10px; }
.commentary { margin-block-start: 34px; padding: 18px 22px; border: 7px solid transparent; border-inline-start: 3px solid var(--bn-colour-border);
  background: linear-gradient(var(--bn-colour-bg), var(--bn-colour-bg)) padding-box,
    repeating-linear-gradient(135deg, var(--bn-colour-border) 0 5px, transparent 5px 10px) border-box;
  max-inline-size: 72rem; }
.commentary .label { font: 11px var(--bn-font-mono); text-transform: uppercase; letter-spacing: .06em; color: var(--bn-colour-muted); }
.commentary h2 { font-size: 16px; margin: 22px 0 6px; }
.commentary li { margin-block-end: 5px; }
.commentary table { border-collapse: collapse; font-size: 13px; margin-block: 6px 10px; }
.commentary td, .commentary th { border: 1px solid var(--bn-colour-border); padding: 4px 8px; text-align: start; vertical-align: top; }
.commentary th { background: var(--bn-colour-hover); font-weight: var(--bn-weight-emphasis); }
.commentary code { font-family: var(--bn-font-mono); font-size: 0.92em; }
.commentary .pick { background: color-mix(in srgb, var(--bn-colour-accent) 10%, transparent); }
section.mk-sec { margin-block-start: 26px; }
section.mk-sec > h2 { font-size: 15px; margin: 0 0 8px; }
"""

# A study's codebook, coloured as Quotes colours tags (the group tint).
TAGS = [
    ("trust", "--bn-trust-1-bg"),
    ("frustration", "--bn-emo-1-bg"),
    ("workaround", "--bn-task-1-bg"),
    ("pricing", "--bn-opp-1-bg"),
    ("onboarding", "--bn-ux-1-bg"),
]
TINT = dict(TAGS)
CARET = '<i class="mk-caret"></i>'
CONTEXT = "<p>Four of six stopped at the bank step.</p>"


def esc(s: str) -> str:
    return html.escape(s, quote=False)


def chip(name: str) -> str:
    """The tag chip as the editor draws it (chips.ts: bn-nb-tag badge badge-user)."""
    return f'<span class="bn-nb-tag badge badge-user" style="background:var({TINT[name]})">{name}</span>'


def para(text: str, caret: bool = True) -> str:
    return f"<p>{text}{CARET if caret else ''}</p>"


def heading(text: str = "") -> str:
    return f"<h2>{esc(text)}{CARET}</h2>"


def tag_rows(names: list[str], top: int, left: int = 16, lead: str = "") -> str:
    rows = []
    for k, n in enumerate(names):
        sel = ' aria-selected="true"' if k == 0 and not lead else ""
        rows.append(
            f'<li role="option" class="bn-nb-insert-row bn-nb-insert-drawn"{sel}>'
            f'<span class="badge badge-user" style="background:var({TINT[n]})">{n}</span></li>'
        )
    return (
        f'<ul class="bn-nb-insert" role="listbox" style="left:{left}px;top:{top}px">'
        f"{lead}{''.join(rows)}</ul>"
    )


def face_row(face: str, label: str, on: bool = False) -> str:
    sel = ' aria-selected="true"' if on else ""
    return (
        f'<li role="option" class="bn-nb-insert-row"{sel}>'
        f'<span class="bn-nb-insert-face" aria-hidden="true">{face}</span><span>{label}</span></li>'
    )


def slash_menu(rows: list[tuple[str, str]], top: int, on: int = 0) -> str:
    body = "".join(face_row(f, lab, k == on) for k, (f, lab) in enumerate(rows))
    return f'<ul class="bn-nb-insert" role="listbox" style="left:16px;top:{top}px">{body}</ul>'


ALL = [n for n, _ in TAGS]
TR = ["trust", "frustration"]  # the list filters by "contains" (insertMenu.tsx `has`)
SLASH_TODAY = [("#", "Heading"), ("@", "People"), ("#", "Tag"), ("—", "Divider"), ("›", "Signals")]
SLASH_B = [("H", "Heading"), ("@", "People"), ("#", "Tag"), ("—", "Divider"), ("›", "Signals")]

LINE2 = 72  # top of the menu under the typed line, in px


def frame(bar: str, body: str, mark: str = "", dark: bool = False) -> str:
    cls = "mk-frame dark" if dark else "mk-frame"
    tag = ""
    if mark == "chg":
        tag = '<span class="chg">changed</span>'
    elif mark == "warn":
        tag = '<span class="warn">surprise</span>'
    return (
        f'<div class="{cls}"><div class="mk-bar"><span>{bar}</span>{tag}</div>'
        f'<div class="mk-stage"><div class="bn-nb-doc">{CONTEXT}{body}</div></div></div>'
    )


COLS = [
    ("1", "<code>#</code> starting a line"),
    ("2", "<code># Findings</code> starting a line"),
    ("3", "<code>#tr</code> starting a line"),
    ("4", "<code>see #tr</code> mid-sentence"),
    ("5", "<code>#</code> Return, then <code>Next steps</code>"),
    ("6", "a heading another way"),
]

# Each option: (key, name, one line, pick?, six frames).
OPTIONS = [
    (
        "today",
        "Today",
        "probed 8 Dec in Chromium and WebKit",
        False,
        [
            frame("#", para("#")),
            frame("# ␣Findings", heading("Findings")),
            frame("#tr", para("#tr") + tag_rows(TR, LINE2)),
            frame("see #tr", para("See #tr") + tag_rows(TR, LINE2)),
            frame("# ⏎ Next steps", heading("Next steps"), "warn"),
            frame("/", para("/") + slash_menu(SLASH_TODAY, LINE2)),
        ],
    ),
    (
        "A",
        "A · A space decides",
        "today, with Return fixed",
        False,
        [
            frame("#", para("#")),
            frame("# ␣Findings", heading("Findings")),
            frame("#tr", para("#tr") + tag_rows(TR, LINE2)),
            frame("see #tr", para("See #tr") + tag_rows(TR, LINE2)),
            frame("# ⏎ Next steps", "<p>#</p>" + para("Next steps"), "chg"),
            frame("/", para("/") + slash_menu(SLASH_TODAY, LINE2)),
        ],
    ),
    (
        "B",
        "B · # is for tags",
        "headings from Format ▸ Heading, the bar's H and /",
        True,
        [
            frame("#", para("#") + tag_rows(ALL, LINE2), "chg"),
            frame("# ␣Findings", para("#&nbsp;Findings"), "chg"),
            frame("#tr", para("#tr") + tag_rows(TR, LINE2)),
            frame("see #tr", para("See #tr") + tag_rows(TR, LINE2)),
            frame("# ⏎ Next steps", "<p>" + chip("trust") + " Next steps" + CARET + "</p>", "chg"),
            frame("/he", para("/he") + slash_menu([("H", "Heading")], LINE2), "chg"),
        ],
    ),
    (
        "C",
        "C · # is for headings",
        "tags only from / ▸ Tag",
        False,
        [
            frame("#", para("#")),
            frame("# ␣Findings", heading("Findings")),
            frame("#tr", para("#tr"), "chg"),
            frame("see #tr", para("See #tr"), "chg"),
            frame("# ⏎ Next steps", "<p>#</p>" + para("Next steps"), "chg"),
            frame("/ta ⏎", para("") + tag_rows(ALL, 44), "chg"),
        ],
    ),
    (
        "D",
        "D · Where it is decides",
        "line start = heading, mid-sentence = tag",
        False,
        [
            frame("#", para("#")),
            frame("# ␣Findings", heading("Findings")),
            frame("#tr", para("#tr"), "chg"),
            frame("see #tr", para("See #tr") + tag_rows(TR, LINE2)),
            frame("# ⏎ Next steps", "<p>#</p>" + para("Next steps"), "chg"),
            frame("/", para("/") + slash_menu(SLASH_TODAY, LINE2)),
        ],
    ),
    (
        "E",
        "E · The list offers both",
        "a line's # lists Heading, then the tags",
        False,
        [
            frame("#", para("#") + tag_rows(ALL[:4], LINE2, lead=face_row("#", "Heading", True)), "chg"),
            frame("# ␣Findings", heading("Findings")),
            frame("#tr", para("#tr") + tag_rows(TR, LINE2)),
            frame("see #tr", para("See #tr") + tag_rows(TR, LINE2)),
            frame("# ⏎ Next steps", heading("Next steps")),
            frame("/", para("/") + slash_menu(SLASH_TODAY, LINE2)),
        ],
    ),
]


def matrix() -> str:
    cells = ['<div class="mk-colhead"></div>']
    cells += [f'<div class="mk-colhead"><b>{n}</b>{label}</div>' for n, label in COLS]
    for key, name, line, pick, frames in OPTIONS:
        cls = "mk-rowhead pick" if pick else "mk-rowhead"
        star = " (recommended)" if pick else ""
        cells.append(f'<div class="{cls}" id="row-{key}"><b>{esc(name)}{star}</b>{esc(line)}</div>')
        cells += frames
    return '<div class="mk-scroll"><div class="mk-matrix">' + "".join(cells) + "</div></div>"


FMT_BAR = (
    '<div class="bn-nb-fmt mk-fmt" style="left:24px;top:26px">'
    "<button><b>B</b></button><button><i>I</i></button><button>H</button>"
    '<button><span class="bn-nb-fmt-mark">A</span></button></div>'
)
FORMAT_MENU = (
    '<div class="mk-menubar"><span>Edit</span><span class="on">Format</span><span>View</span></div>'
    '<div class="mk-menu" style="left:8px;top:24px;inline-size:12rem">'
    "<div><span>Bold</span><kbd>⌘B</kbd></div><div><span>Italic</span><kbd>⌘I</kbd></div>"
    "<div><span>Highlight</span><kbd>⇧⌘H</kbd></div>"
    '<div class="on"><span>Heading</span><kbd></kbd></div><hr>'
    "<div><span>Insert…</span><kbd></kbd></div><hr>"
    "<div><span>Move Block Up</span><kbd>⌥⌘↑</kbd></div><div><span>Move Block Down</span><kbd>⌥⌘↓</kbd></div></div>"
)


def plain_frame(bar: str, inner: str, mark: str = "", dark: bool = False) -> str:
    cls = "mk-frame dark" if dark else "mk-frame"
    tag = '<span class="chg">changed</span>' if mark == "chg" else ""
    return (
        f'<div class="{cls}"><div class="mk-bar"><span>{bar}</span>{tag}</div>'
        f'<div class="mk-stage" style="padding:0">{inner}</div></div>'
    )


B_STRIP = "".join(
    [
        plain_frame("B · Format ▸ Heading (shipped, no key)", FORMAT_MENU),
        frame(
            "B · the format bar's H on a line (shipped)",
            '<p><span class="mk-sel">Where the bank step lost them</span></p>' + FMT_BAR,
        ),
        frame("B · a Markdown habit: “# Findings”", para("#&nbsp;Findings"), "chg"),
        frame("B · 1, dark", para("#") + tag_rows(ALL, LINE2), "chg", dark=True),
    ]
)
PROBE = [
    ("<code>#</code> starting a line", "Nothing: plain “#”, no list (it waits for a space)", "The tag list, as mid-sentence"),
    ("<code>#</code> Space starting a line", "An empty heading", "A heading (Markdown) <i>or</i> a stray “# ”"),
    ("<code>#</code> then <code>x</code>", "A heading reading “x”", "Same"),
    ("<code>#b</code> starting a line", "Tag list, filtered (“doubt”)", "Same"),
    ("<code>#bas</code>, no tag contains “bas”", "The list vanishes; “#bas” stays plain text", "Some sign it isn't a tag"),
    ("<code>#bas</code> then Space or Return", "Plain text “#bas”, no chip, nothing said", "As above"),
    ("<code>##</code>", "Plain “##”, no list", "Same"),
    ("<code>##</code> Space", "The same heading as “# ”", "A heading (Markdown), maybe a smaller one"),
    ("<code>###</code> Space", "Plain “### ” (one heading level only)", "A heading, to a Markdown hand"),
    ("<code>#1</code> starting a line", "Plain “#1”", "Same"),
    ("<code>see #</code> mid-sentence", "The whole tag list (7 in the fixture)", "Same"),
    ("<code>see #b</code> mid-sentence", "Tag list, filtered", "Same"),
    ("<code>see #</code> Space", "Plain “See # ”", "Same"),
    ("<code>see #trust i</code> (two-word tag)", "The list closes at the space; plain text left", "The list to stay while “trust i…” still matches"),
    ("<code>#</code> Return starting a line", "<b>An empty heading</b>: TipTap runs input rules on Enter, and the rule's <code>\\s</code> matches the new line", "A new line"),
    ("<code>#</code> Space then Backspace", "Back to a paragraph reading “# ” (undoInputRule)", "Same: a good escape"),
    ("<code>＃</code> Space (full width)", "An empty heading", "Same"),
    ("<code>＃b</code> starting a line", "Tag list, filtered", "Same"),
    ("In a list: <code>#</code> Space", "Plain “# ” (a list holds no heading)", "Same"),
    ("In a list: <code>#b</code>", "Tag list, filtered", "Same"),
    ("<code>/</code>", "Heading, People, Tag, Divider: <b>Heading and Tag both drawn as “#”</b>", "Two rows that look alike mean two things"),
]

PRIOR = [
    ("Bear 2", "Yes, H1–H6", "Yes, anywhere; <code>#two words#</code>", "A space after #",
     '<a href="https://bear.app/faq/how-to-use-tags-in-bear">tags</a>, <a href="https://bear.app/faq/how-to-use-markdown-in-bear/">markdown</a>'),
    ("Obsidian", "Yes, H1–H6", "Yes, no spaces; <code>#1984</code> is not a tag", "A space after #; the tag list opens on a heading's # (forum, Aug 2026)",
     '<a href="https://obsidian.md/help/tags">tags</a>, <a href="https://forum.obsidian.md/t/problem-with-inputing-headings/117158">forum</a>'),
    ("iA Writer", "Yes", "Yes: “# directly before a word, with no space”", "A space after #",
     '<a href="https://ia.net/writer/support/library/organize">organize</a>'),
    ("Craft", "Yes, 4 levels", "Yes, opt-in per space; Return commits", "A space after # at a line's start",
     '<a href="https://support.craft.do/en/write-and-edit/formatting/markdown-shortcuts">shortcuts</a>, <a href="https://support.craft.do/en/organize-and-find/tags">tags</a>'),
    ("Notion", "Yes, H1–H3", "No: <code>@</code>, <code>[[</code>, <code>+</code>", "A different character",
     '<a href="https://www.notion.com/help/keyboard-shortcuts">shortcuts</a>'),
    ("Linear", "Yes, H1–H4", "No: <code>@ENG-123</code>", "A different character",
     '<a href="https://linear.app/docs/editor">editor</a>'),
    ("Apple Notes", "No typed shortcut found; Format ▸ Title, Heading, Subheading, Body (read from the app, 8 Dec)", "Yes, one word", "# is only a tag",
     '<a href="https://support.apple.com/guide/notes/apdc88ed7f1d/mac">tags</a>'),
    ("Tana", "Not documented", "# opens the supertag menu anywhere", "# is only a tag",
     '<a href="https://outliner.tana.inc/learn/features/supertags">supertags</a>'),
    ("Slack", "No headings in messages", "<code>#channel</code>", "# is only a channel",
     '<a href="https://slack.com/help/articles/360039953113-Use-markup-to-format-your-messages">markup</a>'),
    ("Logseq, Roam", "Roam: H1–H3 by key or menu", "Yes; <code>#[[two words]]</code>", "Unconfirmed (official docs unreachable)",
     '<a href="https://discuss.logseq.com/t/the-difference-between-page-links-tags-and-properties/8393">Logseq forum</a>'),
    ("Google Docs", "Yes, off by default", "No", "Markdown is a preference",
     '<a href="https://support.google.com/docs/answer/12014036">help</a>'),
    ("Word", "Not by #; Markdown typing reported new on web and Windows, not Mac (Oct 2026, third party)", "No", "n/a",
     '<a href="https://support.microsoft.com/en-us/office/195c72fc-5e3f-43d5-a0c3-bf3606e2e58e">AutoFormat</a>'),
]

KEYS = [
    ("US, ABC, Dutch, Canadian CSA, Brazilian, Portuguese", "⇧3"),
    ("Swedish, Norwegian, Danish, Finnish", "⇧3"),
    ("<b>British</b>, Irish, Swiss German, Spanish, Polish, Turkish Q, Russian", "<b>⌥3</b>"),
    ("German, Austrian", "its own key (also ⇧⌥3)"),
    ("French, Belgian, Italian QZERTY", "⇧ on the @ key"),
    ("Italian (Pro)", "⌥à"),
]

OPTS_TABLE = [
    ("A · A space decides", "Fluent for Markdown hands; Bear, Obsidian, iA Writer do this", "Keeps the double meaning: a line's bare # shows nothing, a mid-sentence one shows the list; the / menu keeps two “#” rows. Obsidian's users report the clash", "The / menu's # Heading row; habit from Bear, Notion", "≈1 h: both heading rules want a space, not <code>\\s</code>", ""),
    ("B · # is for tags", "One meaning per key: # is a tag everywhere, as in Notes, Slack, Tana", "Markdown habit: “# Findings” stays plain text. Undoes principle 7 (“<code># </code> makes a heading”)", "Format ▸ Heading, the bar's H, /he; # as everywhere else on the Mac", "≈2 h, and less code: drop two input rules, the line-start wait and its Tag-row workaround; Heading row's face becomes H", "pick"),
    ("C · # is for headings", "Notion's and Linear's way", "The universal tag mark stops making tags; a chip has no typed way in except /ta; inventing another character is out (house rule)", "/ ▸ Tag only", "≈1.5 h", ""),
    ("D · Where it is decides", "Today minus the line-start list", "A tag can't be typed as a line's first word; an invisible rule", "Nothing teaches it", "≈0.5 h", ""),
    ("E · The list offers both", "Self-teaching: a line's # shows Heading above the tags", "A list flashes up on every “# ” typed fast (Obsidian's complaint); Heading and tags in one list is a mixed menu", "The list itself", "≈3 h: a mixed list, filtering, announcements, tests", ""),
]

QUESTIONS = [
    ("Which meaning does <code>#</code> keep?", "B: tags. Headings come from Format ▸ Heading, the format bar's H and the / menu. It is what Notes does, and on your own British keyboard # is ⌥3 anyway."),
    ("If B: does the / menu's Heading row change its face from “#” to “H”, the format bar's letter?", "Yes. A “#” beside Heading would teach a shortcut that no longer exists. No new words; the letter is the bar's."),
    ("If B: does Heading get a key back (you took ⌥⌘2 off today)?", "Not now. /he then Return, or the menu, is enough until researchers ask; your ruling of 8 Dec stands."),
    ("Separately from the choice: should a two-word tag stay findable past the space (“#trust i” keeps the list while something matches), as the full-width mark already does?", "Yes, as its own small change after this one. Today the list closes at the space and leaves plain text."),
]


def table(head: list[str], rows: list[tuple], pick_col: int | None = None) -> str:
    th = "".join(f"<th>{h}</th>" for h in head)
    body = []
    for r in rows:
        cls = ' class="pick"' if pick_col is not None and r[pick_col] == "pick" else ""
        cells = r[:pick_col] if pick_col is not None else r
        body.append(f"<tr{cls}>" + "".join(f"<td>{c}</td>" for c in cells) + "</tr>")
    return f"<table><tr>{th}</tr>{''.join(body)}</table>"


COMMENTARY = f"""
<div class="commentary">
<div class="label">Commentary · not the product</div>

<h2>Recommendation: B, <code>#</code> is for tags</h2>
<ul>
<li><b>One key, one meaning.</b> Tags are Bristlenose's own currency (the codebook), and <code>#</code> is the tag mark researchers already know from Notes, Slack and every social app. Headings are few in a findings note and already have three ways in: Format ▸ Heading, the format bar's H, and the / menu.</li>
<li><b>It is the Mac's way.</b> Apple Notes uses <code>#</code> only for tags; its Format menu holds Title, Heading, Subheading and Body (read from the app's menu, 8 Dec). The house tiebreak is “make it like a Mac app”.</li>
<li><b>The key is a chord for most of Europe.</b> On a British Mac <code>#</code> is ⌥3, and the same on Irish, Swiss German, Spanish, Polish, Turkish and Russian layouts; on French it is ⇧ on the @ key (table below). “# ” as a heading shortcut saves little there; the menu is the same for everyone.</li>
<li><b>It removes three of today's collisions</b> (Return making a heading, the line-start wait, two “#” rows in the / menu) and deletes code rather than adding it.</li>
<li><b>What it costs:</b> a Markdown hand typing “# Findings” gets plain text, with the tag list flashing up at the # and closing at the space. ⌘Z or Backspace removes it, and Format ▸ Heading is one menu away. It reverses principle 7 of the plan (“<code># </code> makes a heading”), which is why it needs your yes.</li>
<li><b>Runner-up: A</b>, if you want Markdown habits kept. Fix Return and live with the double meaning, as Bear and Obsidian do.</li>
</ul>

<h2>What happens today (probed 8 Dec 2026, Chromium and WebKit agree on every case)</h2>
<p>A Playwright probe typed each case on a fresh line of the smoke fixture's notebook against <code>bristlenose serve</code>, read the block, its text and the insert menu's rows, then removed what it typed (the fixture's block count and title checked equal after). Code: <code>insertMenu.tsx</code> (<code>triggerAt</code>, the “# ” input rule), <code>schema.ts</code> (Heading, level 2, TipTap's own “## ” rule).</p>
{table(["Typed", "What happens", "What a researcher would expect"], PROBE)}
<p><b>Three are real collisions:</b> <code>#</code> then Return makes a heading (the input rule's <code>\\s</code> matches the Return, and so does TipTap's own “## ” rule); a bare <code>#</code> at a line's start shows no list while mid-sentence it shows every tag; and the / menu draws Heading and Tag with the same “#”. <b>Two are gaps any option leaves:</b> an unknown <code>#word</code> stays plain text with no sign, and a two-word tag can't be filtered past its space.</p>

<h2>Prior art (from each app's own pages unless marked)</h2>
{table(["App", "<code># </code> → heading", "<code>#word</code> → tag", "What decides", "Source"], PRIOR)}
<p>Five patterns: <b>a space decides</b> (Bear, Obsidian, iA Writer, Craft); <b># is headings, tags take another character</b> (Notion, Linear); <b># is tags, headings from a menu</b> (Apple Notes, Tana, Slack); <b>tags kept out of the text</b> (Drafts' tag field); <b>Markdown headings off by default</b> (Google Docs). No app documents a different trigger for awkward keyboards or how it treats a full-width <code>＃</code>; only Ulysses lets the markup be changed.</p>

<h2>Where <code>#</code> is on Mac keyboards (read from macOS's own layouts with <code>UCKeyTranslate</code>, 8 Dec)</h2>
{table(["Layouts", "#"], KEYS)}
<p>All work today: the menu and the input rule read the typed character, not the key. Japanese and Chinese input methods type a full-width <code>＃</code>, which the menu already treats as <code>#</code>. <b>Needs hands:</b> <code>＃</code> committed from a Japanese input method's candidate with Return, in the Mac app.</p>

<h2>The options</h2>
{table(["Option", "How it feels", "What it breaks", "How a researcher learns it", "Cost to build"], OPTS_TABLE, pick_col=5)}

<h2>New words</h2>
<p><b>None in any option.</b> Every row label is shipped (<code>notebook.format.heading</code>, <code>notebook.insert.tag</code>, <code>notebook.insert.divider</code>, <code>common:search.suggest.people</code>, <code>common:nav.signals</code>). B changes one glyph: the / menu's Heading row is drawn with “H”, the format bar's letter, instead of “#”.</p>

<h2>Questions for you, each with my pick</h2>
<ol>{''.join(f'<li><b>{q}</b><br>My pick: {a}</li>' for q, a in QUESTIONS)}</ol>

<h2>For the sessions that share this code</h2>
<ul>
<li><b>TipTap runs input rules on Return</b>, with the text “\\n”, so any rule ending in <code>\\s$</code> also fires on Return. Worth knowing for any new rule.</li>
<li>B touches <code>insertMenu.tsx</code> (<code>triggerAt</code>, the rule, the Tag row) and <code>schema.ts</code> (Heading's rules); nothing in <code>chips.ts</code>, copy or the writers. Copy still writes a tag as “#name”, and the Markdown writers already escape a line starting with “#”.</li>
</ul>
</div>
"""

SCRIPT = """
<script>
for (const b of document.querySelectorAll('[data-set-scheme]')) {
  b.addEventListener('click', () => {
    document.documentElement.dataset.scheme = b.dataset.setScheme;
    for (const o of document.querySelectorAll('[data-set-scheme]')) o.setAttribute('aria-pressed', String(o === b));
  });
}
</script>
"""

PAGE = f"""<!DOCTYPE html>
<html lang="en" data-color-theme="default" data-platform="desktop">
<head>
<meta charset="utf-8">
<title>Notebook · what # means (options)</title>
<style>
{SHIPPED}
{CHROME}
</style>
</head>
<body>
<h1 class="mk">Notebook · what <code>#</code> means: five options, one recommended</h1>
<p class="mk-sub">Today <code>#</code> makes a heading (<code>#</code> then a space, at a line's start) and puts in a tag (<code>#</code> then a codebook tag). Each row types the same six things through one option; each frame is the page just after them. Drawn with the shipped stylesheets from the last commit; nothing here is built.</p>
<div class="mk-controls">scheme
<button data-set-scheme="auto" aria-pressed="true">auto</button>
<button data-set-scheme="light" aria-pressed="false">light</button>
<button data-set-scheme="dark" aria-pressed="false">dark</button>
<span>· frame bars name the keys typed (␣ Space, ⏎ Return); “changed” marks a frame that differs from today</span></div>
<div class="mk-key"><span>Artefact: the page as it would draw</span><span class="hatch">Commentary: why, and what is new</span></div>
{matrix()}
<section class="mk-sec">
<h2>B in more detail: where headings come from, a Markdown habit, and dark</h2>
<div class="mk-scroll"><div class="mk-strip">{B_STRIP}</div></div>
</section>
{COMMENTARY}
{SCRIPT}
</body>
</html>
"""

OUT.write_text(PAGE, encoding="utf-8")
print(f"wrote {OUT.relative_to(ROOT)}")
