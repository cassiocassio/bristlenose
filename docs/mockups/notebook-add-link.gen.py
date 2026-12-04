"""Generate notebook-add-link.html: a PROPOSAL for the notebook's Add Link…
(docs/design-notebook.md §9.6 and §13), for the owner to approve before anything
is built. The shipped stylesheets are inlined from the tree, each block headed
by its path; only the rules marked NEW in the mockup's own block are proposed.

Run: .venv/bin/python docs/mockups/notebook-add-link.gen.py
"""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(__file__).with_suffix("").with_suffix(".html")

INLINED = [
    "bristlenose/theme/tokens.css",
    "bristlenose/theme/tokens-typography.css",
    "bristlenose/theme/tokens-desktop.css",
    "bristlenose/theme/colors/palette-default.css",
    "frontend/src/islands/notebook/notebook.css",
]


def inline(path: str) -> str:
    text = (ROOT / path).read_text(encoding="utf-8")
    lines = text.count("\n") + 1
    return f"/* ════ {path} — lines 1–{lines} ════ */\n{text}\n"


SHIPPED = "".join(inline(p) for p in INLINED)

# The proposal's own rules. Everything here is NEW unless a comment names the
# shipped rule it repeats.
NEW = """
/* ════ NEW (proposal): the link field ════
   The insert menu's surface, its values repeated from .bn-nb-insert (radius,
   border, ground, shadow; `fixed` there, `absolute` here only to sit in the
   mockup's frames), holding one text field in the inline-edit field tokens
   (tokens.css, the tag input's field), and at most one button. A popover may
   have a size (design-control-labels.md); the row wraps rather than squeeze
   the address when a long locale's Remove Link takes the room. */
.bn-nb-linkfield {
  position: absolute;
  z-index: 110;
  min-inline-size: 18rem;
  max-inline-size: 24rem;
  padding: var(--bn-space-sm);
  border: 1px solid var(--bn-colour-border);
  border-radius: var(--bn-radius-lg, 8px);
  background: var(--bn-colour-bg);
  box-shadow: 0 10px 30px rgba(0, 0, 0, 0.2);
  font-family: var(--bn-font-body);
  font-size: var(--bn-text-label);
}
.bn-nb-linkfield-row { display: flex; flex-wrap: wrap; gap: var(--bn-space-sm); align-items: center; }
.bn-nb-linkfield input {
  flex: 1 1 12rem;
  min-inline-size: 12rem;
  font: inherit;
  color: var(--bn-colour-text);
  padding: var(--bn-space-xs) var(--bn-space-sm);
  border: 1px solid var(--bn-field-edit-edge);
  border-radius: var(--bn-field-edit-radius);
  background: var(--bn-field-edit-fill-on-page);
  outline: none;
}
.bn-nb-linkfield input::placeholder { color: var(--bn-colour-muted); }
.bn-nb-linkfield-note { margin: var(--bn-space-sm) var(--bn-space-xs) 0; color: var(--bn-colour-muted); font-size: var(--bn-text-caption); }
.bn-nb-linkfield-note.bad { color: var(--bn-colour-error-text); }
.bn-nb-linkfield button {
  font: inherit;
  white-space: nowrap;
  padding: var(--bn-space-xs) var(--bn-space-sm);
  border: 1px solid var(--bn-colour-border);
  border-radius: var(--bn-radius-sm);
  background: none;
  color: var(--bn-colour-text);
}
/* NEW: the selected words stay drawn while the field has the keyboard (the
   page's own highlight goes when it loses focus): a decoration, as the block
   selection draws its blocks. */
.bn-nb-doc .sel-kept { background: color-mix(in srgb, var(--bn-colour-accent) 22%, transparent); }
/* NEW: a link in the page (none is styled yet): the accent, underlined. */
.bn-nb-doc a { color: var(--bn-colour-accent); text-decoration: underline; text-underline-offset: 2px; }
"""

# Mockup chrome: frames, the key, the commentary band. Not the product.
CHROME = """
html { color-scheme: light dark; }
body { margin: 0; padding: 24px 32px 64px; background: var(--bn-colour-bg); color: var(--bn-colour-text);
       font-family: var(--bn-font-body); font-size: var(--bn-text-body); }
h1.mk { font-size: 20px; font-weight: var(--bn-weight-emphasis); margin: 0 0 4px; }
p.mk-sub { margin: 0 0 18px; color: var(--bn-colour-muted); max-inline-size: 60rem; }
.mk-key { display: flex; gap: 18px; margin: 0 0 22px; font-size: 12px; color: var(--bn-colour-muted); }
.mk-key span::before { content: ""; display: inline-block; inline-size: 12px; block-size: 12px; margin-inline-end: 6px;
  vertical-align: -2px; border: 1px solid var(--bn-colour-border); }
.mk-key .hatch::before { background: repeating-linear-gradient(135deg, var(--bn-colour-border) 0 3px, transparent 3px 6px); }
.mk-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(30rem, 1fr)); gap: 22px; }
.mk-frame { border: 1px solid var(--bn-colour-border); border-radius: 8px; overflow: hidden; color: var(--bn-colour-text); }
.mk-frame.dark { color-scheme: dark; background: var(--bn-colour-bg); }
.mk-bar { font: 11px var(--bn-font-mono); padding: 5px 10px; background: var(--bn-colour-hover); color: var(--bn-colour-muted);
  border-block-end: 1px solid var(--bn-colour-border); }
.mk-stage { position: relative; block-size: 230px; padding: 34px 28px 0; }
.mk-stage .bn-nb-doc p { margin: 0 0 10px; }
.sel { background: color-mix(in srgb, var(--bn-colour-accent) 28%, transparent); }
.mk-fmt { position: absolute; transform: none; }
.mk-menu { font: 13px -apple-system, var(--bn-font-body); inline-size: 15rem; padding: 5px; border-radius: 7px;
  border: 1px solid var(--bn-colour-border); background: var(--bn-colour-bg); box-shadow: 0 8px 24px rgba(0,0,0,.2); }
.mk-menu div { display: flex; justify-content: space-between; padding: 3px 10px; border-radius: 4px; }
.mk-menu div.on { background: var(--bn-colour-accent); color: #fff; }
.mk-menu hr { border: none; border-block-start: 1px solid var(--bn-colour-border); margin: 4px 6px; }
.mk-menu kbd { font: inherit; opacity: .7; }
.commentary { margin-block-start: 34px; padding: 18px 22px; border: 7px solid transparent; border-inline-start: 3px solid var(--bn-colour-border);
  background: linear-gradient(var(--bn-colour-bg), var(--bn-colour-bg)) padding-box,
    repeating-linear-gradient(135deg, var(--bn-colour-border) 0 5px, transparent 5px 10px) border-box;
  max-inline-size: 64rem; }
.commentary .label { font: 11px var(--bn-font-mono); text-transform: uppercase; letter-spacing: .06em; color: var(--bn-colour-muted); }
.commentary h2 { font-size: 15px; margin: 18px 0 6px; }
.commentary li { margin-block-end: 5px; }
.commentary table { border-collapse: collapse; font-size: 13px; }
.commentary td, .commentary th { border: 1px solid var(--bn-colour-border); padding: 4px 8px; text-align: start; vertical-align: top; }
"""

LINK_SVG = (
    '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" '
    'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 '
    '0 0-7.07-7.07l-1.72 1.71"/><path d="M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71"/></svg>'
)


def fmt_bar(left: int, top: int, link_pressed: bool = False) -> str:
    pressed = ' aria-pressed="true"' if link_pressed else ""
    return (
        f'<div class="bn-nb-fmt mk-fmt" style="left:{left}px;top:{top}px">'
        "<button><b>B</b></button><button><i>I</i></button><button>H</button>"
        '<button><span class="bn-nb-fmt-mark">A</span></button>'
        f"<button{pressed}>{LINK_SVG}</button></div>"
    )


def frame(title: str, body: str, dark: bool = False) -> str:
    cls = "mk-frame dark" if dark else "mk-frame"
    return f'<div class="{cls}"><div class="mk-bar">{title}</div><div class="mk-stage">{body}</div></div>'


PARA = (
    '<div class="bn-nb-doc"><p>Several participants said the bank step felt like a '
    '{sel} and stopped there.</p><p>Maya: “I just stopped.”</p></div>'
)

field_empty = (
    '<div class="bn-nb-linkfield" role="dialog" aria-label="Add Link" style="left:180px;top:64px">'
    '<div class="bn-nb-linkfield-row"><input aria-label="Link address" placeholder="https://" value=""></div></div>'
)
field_bad = (
    '<div class="bn-nb-linkfield" role="dialog" aria-label="Add Link" style="left:180px;top:64px">'
    '<div class="bn-nb-linkfield-row"><input aria-label="Link address" value="file:///Users/maya/notes.txt" '
    'aria-invalid="true" aria-describedby="n1"></div>'
    '<p class="bn-nb-linkfield-note bad" id="n1">A link starts with https://, http:// or mailto</p></div>'
)
field_edit = (
    '<div class="bn-nb-linkfield" role="dialog" aria-label="Edit Link" style="left:180px;top:64px">'
    '<div class="bn-nb-linkfield-row"><input aria-label="Link address" value="https://www.nngroup.com/articles/'
    'trust/"><button>Remove Link</button></div></div>'
)
# German, the long case for the row: Remove Link takes the room, and the row wraps.
field_edit_de = (
    '<div class="bn-nb-linkfield" role="dialog" aria-label="Link bearbeiten" style="left:180px;top:64px">'
    '<div class="bn-nb-linkfield-row"><input aria-label="Linkadresse" value="https://www.nngroup.com/articles/'
    'trust/"><button>Link entfernen</button></div></div>'
)


def mac_menu(link: str, dim_link: bool = False, remove: bool = False) -> str:
    dim = ' style="opacity:.4"' if dim_link else ""
    rm = "<div><span>Remove Link</span><kbd></kbd></div>" if remove else ""
    return (
        '<div class="mk-menu" style="position:absolute;left:28px;top:14px">'
        "<div><span>Bold</span><kbd>⌘B</kbd></div><div><span>Italic</span><kbd>⌘I</kbd></div>"
        "<div><span>Highlight</span><kbd>⇧⌘H</kbd></div>"
        f'<div{dim}><span>{link}</span><kbd>⌘K</kbd></div>{rm}'
        "<div><span>Heading</span><kbd>⌥⌘2</kbd></div><hr>"
        "<div><span>Insert…</span><kbd>⇧⌘I</kbd></div><hr>"
        "<div><span>Move Block Up</span><kbd>⌥⌘↑</kbd></div><div><span>Move Block Down</span><kbd>⌥⌘↓</kbd></div></div>"
    )


KEPT = '<span class="sel-kept">dead end</span>'
LINKED = '<a href="#">dead end</a>'
KEPT_LINK = '<span class="sel-kept"><a href="#">dead end</a></span>'
FRAMES = [
    frame("1 · words selected: the format bar gains a link button (NEW, last)",
          PARA.format(sel='<span class="sel">dead end</span>') + fmt_bar(300, 0)),
    frame("2 · the link button, or Format ▸ Add Link… (⌘K): the field takes the keyboard; the words stay drawn",
          PARA.format(sel=KEPT) + field_empty),
    frame("3 · Return on a link the page can't keep: said under the field, and announced",
          PARA.format(sel=KEPT) + field_bad),
    frame("4 · Return: the words are a link, the caret after them", PARA.format(sel=LINKED)),
    frame("5 · words in a link selected: the bar's link button reads pressed",
          PARA.format(sel='<span class="sel"><a href="#">dead end</a></span>') + fmt_bar(300, 0, link_pressed=True)),
    frame("6 · ⌘K in a link, or the pressed button: Edit Link, with Remove Link", PARA.format(sel=KEPT_LINK) + field_edit),
    frame("7 · the same in German: the row wraps, nothing is cut", PARA.format(sel=KEPT_LINK) + field_edit_de),
    frame("8 · Format menu, words selected", mac_menu("Add Link…")),
    frame("9 · Format menu, nothing selected: Add Link… dims", mac_menu("Add Link…", dim_link=True)),
    frame("10 · Format menu, caret in a link", mac_menu("Edit Link…", remove=True)),
    frame("2, dark", PARA.format(sel=KEPT) + field_empty, dark=True),
    frame("6, dark", PARA.format(sel=KEPT_LINK) + field_edit, dark=True),
]

COMMENTARY = """
<div class="commentary">
<div class="label">Commentary · not the product</div>
<h2>What this proposes</h2>
<ul>
<li><b>One way in for the pointer, one for the keyboard, one field.</b> The format bar gains a sixth button, a link, last (it stays pointer only, as the bar is). Format ▸ Add Link… (⌘K) opens the same field. ⌘K is what Notes, Pages and Mail use; a search of the app finds no ⌘K (only bare J and K, for moving between quotes), but WebKit's own keys were not checked.</li>
<li><b>The field sits in the insert menu's surface</b> (its radius, border, ground and shadow) under the selection, holding one text field in the tag input's inline-edit tokens. The bar goes while the field is open.</li>
<li><b>Only links the page can keep:</b> http, https and mailto, as the editor and the server already allow (<code>schema.ts</code>, <code>safe_url</code>). Anything else, a bare <code>nngroup.com</code> included, is said under the field and Return does nothing, so a save is never refused for it.</li>
<li><b>Editing.</b> With words of a link selected, the bar's link button reads pressed. ⌘K or that button opens the field with the address in it and Remove Link beside it, and the menu reads Edit Link… with Remove Link under it.</li>
<li><b>A link in the page is the accent, underlined.</b> Nothing styles one today. A click while writing does not open it (<code>openOnClick: false</code>).</li>
</ul>
<h2>The focus contract</h2>
<table>
<tr><th>When</th><th>What happens</th></tr>
<tr><td>The field opens</td><td>It takes the keyboard, the address selected (empty for a new link). The words stay drawn (a decoration, NEW: the page's own highlight goes with its focus). VoiceOver hears the dialog's name, "Add Link" or "Edit Link", then the field, "Link address".</td></tr>
<tr><td>Return</td><td>A link the page can keep: added, the field goes, the page has the keyboard with the caret after the linked words. Otherwise: the note under the field, said once through the app's one live region (as the insert menu's count is), and nothing else.</td></tr>
<tr><td>Escape</td><td>Cancels: nothing changes, the page has the keyboard with the words still selected.</td></tr>
<tr><td>A click away</td><td>Cancels, as Notes does: an address half typed is not a link anyone chose.</td></tr>
<tr><td>Tab, ⇧Tab</td><td>Between the field and Remove Link, and no further while the field is open.</td></tr>
<tr><td>Nothing selected and not in a link</td><td>Add Link… dims; the bar is not there to offer one.</td></tr>
</table>
<h2>New things (each needs your yes)</h2>
<table>
<tr><th>Piece</th><th>Shipped or new</th></tr>
<tr><td>Format bar and its other buttons; the field's surface values; the field's edge and fill</td><td>Shipped (inlined above from <code>notebook.css</code>, <code>tokens.css</code>)</td></tr>
<tr><td>The bar's link button, its glyph and its pressed state in a link</td><td>New: the shipped icon set has no link glyph (Lucide's <code>Link</code>, the set the app uses)</td></tr>
<tr><td>The link field popover and its focus contract</td><td>New</td></tr>
<tr><td>The selected words drawn while the field has the keyboard</td><td>New decoration</td></tr>
<tr><td>The invalid-address announcement</td><td>New use of the shipped live region</td></tr>
<tr><td>The page's link style</td><td>New: none today</td></tr>
<tr><td>Format ▸ Add Link… / Edit Link…, Remove Link</td><td>New menu items; Add Link… is already in §13's list</td></tr>
</table>
<h2>Strings (owner-written copy, then 21 locales)</h2>
<table>
<tr><th>Key (proposed)</th><th>English</th></tr>
<tr><td><code>notebook.format.addLink</code></td><td>Add Link… (also the field's dialog name, without the ellipsis)</td></tr>
<tr><td><code>notebook.format.editLink</code></td><td>Edit Link… (likewise)</td></tr>
<tr><td><code>notebook.format.removeLink</code></td><td>Remove Link</td></tr>
<tr><td><code>notebook.link.address</code></td><td>Link address (the field's name for VoiceOver)</td></tr>
<tr><td><code>notebook.link.invalid</code></td><td>A link starts with https://, http:// or mailto</td></tr>
</table>
<p>Frame 7's German is a stand-in to test the row, not a translation.</p>
<h2>Questions for you</h2>
<ol>
<li>Is the field the right shape, or should Add Link… be a sheet, as Pages' is?</li>
<li>Should ⌘-click open a link while writing (Notes does), and a plain click when the page is only being read?</li>
<li>Pasting an address over selected words: make them a link, as Notion does, or paste the text?</li>
<li>A bare address (<code>nngroup.com</code>): refuse it as drawn, or put <code>https://</code> in front?</li>
</ol>
</div>
"""

HTML = f"""<!DOCTYPE html>
<html lang="en" data-color-theme="default" data-platform="desktop">
<head>
<meta charset="utf-8">
<title>Notebook · Add Link… (proposal)</title>
<style>
{SHIPPED}
{NEW}
{CHROME}
</style>
</head>
<body>
<h1 class="mk">Notebook · Add Link… (proposal, not built)</h1>
<p class="mk-sub">Drawn as the Mac app draws it (<code>data-platform="desktop"</code>). The format bar's link button and Format ▸ Add Link… open one field under the selected words. Drawn with the shipped stylesheets inlined from the tree; the proposed rules are in the block marked NEW.</p>
<div class="mk-key"><span>Artefact: what would ship</span><span class="hatch">Commentary: why, and what is new</span></div>
<div class="mk-grid">
{''.join(FRAMES)}
</div>
{COMMENTARY}
</body>
</html>
"""

OUT.write_text(HTML, encoding="utf-8")
print(f"wrote {OUT.relative_to(ROOT)}")
