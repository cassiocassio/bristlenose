"""Generate notebook-signal-add.html: a PROPOSAL for Add to Notebook on the
Signals lens's cards (docs/design-notebook.md §3: "Quotes / Signals ─ Add to
Notebook (button, n, menus, drag)"), for the owner to approve before anything
is built.

The card is the shipped SignalCard's own markup, captured from the running lens
on 4 Dec 2026 (notebook-signal-add.card.html), its quotes and names swapped for
the notebook mockup's invented ones. The button is the shipped quote card's
notebook button (NotebookToggle), its markup captured the same day. The
stylesheets are the shipped ones, inlined from the tree; only the rules in the
block marked NEW are proposed.

Run: .venv/bin/python docs/mockups/notebook-signal-add.gen.py
"""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
OUT = Path(__file__).with_suffix("").with_suffix(".html")
CARD = (HERE / "notebook-signal-add.card.html").read_text(encoding="utf-8")
# The same card's chip row with its working open (captured the same day).
RIGHT_OPEN = (HERE / "notebook-signal-add.right-open.html").read_text(encoding="utf-8")

INLINED = [
    "bristlenose/theme/tokens.css",
    "bristlenose/theme/tokens-typography.css",
    "bristlenose/theme/tokens-desktop.css",
    "bristlenose/theme/colors/palette-default.css",
    "bristlenose/theme/atoms/icon.css",
    "bristlenose/theme/atoms/badge.css",
    "bristlenose/theme/atoms/timecode.css",
    "bristlenose/theme/molecules/person-badge.css",
    "bristlenose/theme/organisms/blockquote.css",
    "bristlenose/theme/organisms/signals.css",
    "frontend/src/islands/notebook/notebook-toggle.css",
]


def inline(path: str) -> str:
    text = (ROOT / path).read_text(encoding="utf-8")
    lines = text.count("\n") + 1
    return f"/* ════ {path} — lines 1–{lines} ════ */\n{text}\n"


SHIPPED = "".join(inline(p) for p in INLINED)

_BOOK = (
    '<path vector-effect="non-scaling-stroke" d="M4 19.5v-15A2.5 2.5 0 0 1 6.5 2H19a1 1 0 0 1 1 1v18a1 1 0 0 1-1 '
    '1H6.5a1 1 0 0 1 0-5H20"></path>'
)
_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" width="15" height="15" viewBox="0 0 24 24" fill="none" '
    'stroke="currentColor" stroke-width="1.25" stroke-linecap="round" stroke-linejoin="round" '
    'class="lucide bn-icon bn-icon--px" focusable="false" aria-hidden="true">{paths}</svg>'
)
ADD = (
    '<button type="button" class="action-btn notebook-btn" aria-label="Add to Notebook" title="Add to Notebook">'
    + _SVG.format(
        paths='<path vector-effect="non-scaling-stroke" d="M12 7v6"></path>' + _BOOK
        + '<path vector-effect="non-scaling-stroke" d="M9 10h6"></path>'
    )
    + "</button>"
)
IN = (
    '<button type="button" class="action-btn notebook-btn in-notebook" aria-label="Remove from Notebook" '
    'title="Remove from Notebook">'
    + _SVG.format(paths=_BOOK + '<path vector-effect="non-scaling-stroke" d="m9 9.5 2 2 4-4"></path>')
    + "</button>"
)

NEW = """
/* ════ NEW (proposal) ════
   The quote card's notebook button in a signal card. A quote card keeps a right
   margin for its buttons; a signal card has none.
   A: the chip and the button share an inner row inside the chip's column, so the
   card's working (its metrics) still opens beneath the chip. The button stands in
   the gutter the float already keeps beside the chip (margin-inline-start
   var(--bn-space-lg), 24px, the button's own size), so it takes no room: not at
   rest, not on hover, and no headline re-wraps (review). */
.signal-card-hero-row { position: relative; display: flex; align-items: center; }
.signal-card-hero-row > .notebook-btn {
  position: absolute;
  /* Physical, as the float and its gutter are today (signals.css): in right to
     left the chip still floats right, and a logical inset put the button in the
     card's padding. Logical again when the float is. */
  right: 100%;
  top: 50%;
  translate: 0 -50%;
}
/* A narrow card puts the chip on a full-width row of its own, flush with the
   headline: the button follows it there instead (review: before it, it indented
   the chip). */
@container (max-width: 27.5rem) {
  .signal-card-hero-row > .notebook-btn { position: static; translate: none; margin-inline-start: var(--bn-space-xs); }
}
/* Shown with the card under the pointer, with focus in it, or selected from the
   sidebar or heatmap (.bn-selected); kept once the card is in. Full-opacity
   muted ink while shown, for 3:1 (§7.3; the quote card's idle grey is 1.6:1,
   a separate fix). */
.signal-card:hover .notebook-btn,
.signal-card:focus-within .notebook-btn,
.signal-card.bn-selected .notebook-btn { opacity: 1; }
.signal-card .notebook-btn:not(.in-notebook) { color: var(--bn-colour-muted); }
/* B (the alternative): the footer, before the participant cells. */
.signal-card-footer > .notebook-btn { position: static; margin-inline-start: auto; }
.signal-card-footer > .notebook-btn + .evidence-contribution-array { margin-inline-start: var(--bn-space-sm); }
"""

CHROME = """
html { color-scheme: light dark; }
/* The app's base (templates/report.css): the card's padding is inside its width. */
*, ::before, ::after { box-sizing: border-box; }
body { margin: 0; padding: 24px 32px 64px; background: var(--bn-colour-bg); color: var(--bn-colour-text);
       font-family: var(--bn-font-body); font-size: var(--bn-text-body); }
h1.mk { font-size: 20px; font-weight: var(--bn-weight-emphasis); margin: 0 0 4px; }
p.mk-sub { margin: 0 0 18px; color: var(--bn-colour-muted); max-inline-size: 62rem; }
.mk-key { display: flex; gap: 18px; margin: 0 0 22px; font-size: 12px; color: var(--bn-colour-muted); }
.mk-key span::before { content: ""; display: inline-block; inline-size: 12px; block-size: 12px; margin-inline-end: 6px;
  vertical-align: -2px; border: 1px solid var(--bn-colour-border); }
.mk-key .hatch::before { background: repeating-linear-gradient(135deg, var(--bn-colour-border) 0 3px, transparent 3px 6px); }
/* Two frames a row, each at a card width the lens draws (a card is its own
   container and turns to its narrow layout under 27.5rem of content). */
.mk-grid { display: grid; grid-template-columns: repeat(2, 40rem); gap: 22px; }
.mk-frame { border: 1px solid var(--bn-colour-border); border-radius: 8px; overflow: hidden; color: var(--bn-colour-text); }
.mk-frame.dark { color-scheme: dark; background: var(--bn-colour-bg); }
.mk-bar { font: 11px var(--bn-font-mono); padding: 5px 10px; background: var(--bn-colour-hover); color: var(--bn-colour-muted);
  border-block-end: 1px solid var(--bn-colour-border); }
.mk-stage { padding: 18px 20px; }
/* Mockup only: a frame that shows the hover state holds it. */
.mk-hover .notebook-btn { opacity: 1; }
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


def _hero_row(card: str, button: str) -> str:
    """Wrap the card's chip in the proposed inner row, with the button."""
    start = card.index('<button type="button" class="badge signal-card-hero')
    end = card.index("</button>", start) + len("</button>")
    return card[:start] + '<div class="signal-card-hero-row">' + card[start:end] + button + "</div>" + card[end:]


def _opened(card: str) -> str:
    """The card with its working open: the captured open chip row in place."""
    start = card.index('<div class="signal-card-right">')
    end = card.index('<div class="signal-card-identity">', start)
    return card[:start] + RIGHT_OPEN + card[end:]


def placed(where: str, button: str, *, opened: bool = False) -> str:
    """The captured card with the button in place A (beside the chip) or B (footer)."""
    card = _opened(CARD) if opened else CARD
    if where == "A":
        return _hero_row(card, button)
    anchor = '<span class="evidence-contribution-array"'
    assert card.count(anchor) == 1
    return card.replace(anchor, button + anchor)


def frame(title: str, card: str, *, hover: bool = False, dark: bool = False,
          narrow: bool = False, rtl: bool = False) -> str:
    cls = "mk-frame dark" if dark else "mk-frame"
    stage = "mk-stage mk-hover" if hover else "mk-stage"
    style = ' style="max-inline-size: 26rem"' if narrow else ""
    lang = ' dir="rtl"' if rtl else ""
    return (f'<div class="{cls}"><div class="mk-bar">{title}</div>'
            f'<div class="{stage}"{lang}><div{style}>{card}</div></div></div>')


FRAMES = [
    frame("Today · the card as it ships", CARD),
    frame("A · under the pointer, focus or selection: Add to Notebook, in the chip's gutter", placed("A", ADD), hover=True),
    frame("A · at rest, not in the notebook: the card exactly as today", placed("A", ADD)),
    frame("A · in the notebook: pressed, and kept at rest so the card says so", placed("A", IN)),
    frame("A · the working open: the metrics stay beneath the chip", placed("A", IN, opened=True)),
    frame("A · a narrow card (26rem): the chip on its own row, the button after it", placed("A", IN), narrow=True),
    frame("A · right to left: the float is physical today, so the button stays in its gutter", placed("A", IN), rtl=True),
    frame("A · in the notebook, dark", placed("A", IN), dark=True),
    frame("B · footer, under the pointer or focus", placed("B", ADD), hover=True),
    frame("B · in the notebook", placed("B", IN)),
]

COMMENTARY = """
<div class="commentary">
<div class="label">Commentary · not the product</div>
<h2>What this proposes</h2>
<ul>
<li><b>The quote card's button on a signal card.</b> The same icons, the same states (shown under the pointer, with focus in the card or when the card is selected; kept at rest in the accent once the card is in the notebook, as quotes do, owner 3 Dec) and the same strings: Add to Notebook, Remove from Notebook.</li>
<li><b>A: beside the chip, in the gutter the chip's float already keeps</b> (24px, the button's size). The chip and the button share an inner row inside the chip's column, so the working still opens beneath the chip, and a hidden button takes no room: no headline re-wraps when it shows. A narrow card puts the chip on its own row, and the button follows it there. Right to left, the chip's float is physical today (it stays right), so the button keeps to its gutter; when the float becomes logical, so does the button.</li>
<li><b>It adds the card at the end of the notebook</b> (<code>POST … "end"</code>; the server side was built today with the insert menu's Signals ›). Removing needs no confirmation: Edit ▸ Undo ("Undo Add to Notebook", the quote card's label) puts it back, and a removed card returns with its title and note.</li>
</ul>
<h2>A or B</h2>
<table>
<tr><th></th><th>A · beside the chip</th><th>B · footer</th></tr>
<tr><td>Where the eye is</td><td>The first thing read</td><td>After the quotes; scrolls away on a long card</td></tr>
<tr><td>Like the quote card</td><td>Yes: top right, with the card's own control</td><td>No</td></tr>
<tr><td>Layout cost</td><td>None: the float's gutter</td><td>A row that is <code>space-between</code> after a hidden link</td></tr>
</table>
<p><b>Recommended: A.</b></p>
<h2>New things (each needs your yes)</h2>
<table>
<tr><th>Piece</th><th>Shipped or new</th></tr>
<tr><td>The card, its chip, working, quotes and participant cells</td><td>Shipped: markup captured from the running lens, CSS inlined above</td></tr>
<tr><td>The button's look: icons, states, strings, undo label</td><td>Shipped (the quote card's)</td></tr>
<tr><td>The button's component</td><td>New in part: <code>NotebookToggle</code> takes a quote id and the quotes load's <code>in_notebook</code>; a signal needs its codebook and key, and its own membership</td></tr>
<tr><td>Membership on the lens</td><td>New: read from the notebook's own blocks. <b>Until it has arrived the button is not drawn</b>, so it never says Add and then flips to the check.</td></tr>
<tr><td>Its place: the inner row and the gutter</td><td>New: the block marked NEW</td></tr>
<tr><td>Its ink while shown</td><td>New here: muted at full opacity, for 3:1 (§7.3). The quote card's idle grey is 1.6:1; fixing it there too is a separate change.</td></tr>
<tr><td>A refused add or remove</td><td>Add reuses <code>signalNotAdded</code> (written today); a refused remove needs <code>signalNotRemoved</code>, one new string</td></tr>
<tr><td>VoiceOver's name</td><td>New: the button is read before the finding, so it is described by the card's finding (<code>aria-describedby</code>, no new words)</td></tr>
<tr><td>A key</td><td>New: Signals has no quote keys (<code>onQuoteLens</code> leaves it out) and a card has no key handler. <code>n</code> on the selected card would be a new handler; proposed, not assumed.</td></tr>
<tr><td>Print and a report export</td><td>Hidden, as the quote card's is (the shipped rules cover <code>.notebook-btn</code>)</td></tr>
</table>
<h2>Questions for you</h2>
<ol>
<li>A or B?</li>
<li>A signal card in the notebook shows the check, while its quotes are not "in the notebook" and show their own marks in Quotes (§17 question 11, proposed no). Does that read right?</li>
<li>Should <code>n</code> add the selected card, and the app's right-click menu on a signal card gain Add to Notebook, as quotes have?</li>
<li>Should the button also show on the card inside the notebook, a second way to remove it? (Open for quote cards too.)</li>
</ol>
</div>
"""

HTML = f"""<!DOCTYPE html>
<html lang="en" data-color-theme="default" data-platform="desktop">
<head>
<meta charset="utf-8">
<title>Signals · Add to Notebook (proposal)</title>
<style>
{SHIPPED}
{NEW}
{CHROME}
</style>
</head>
<body>
<h1 class="mk">Signals · Add to Notebook on a card (proposal, not built)</h1>
<p class="mk-sub">The Signals lens's card as it ships, captured from the running lens (its quotes swapped for invented ones), with the quote card's own notebook button in one of two places. Drawn as the Mac app draws it; the shipped stylesheets are inlined from the tree, and the proposed rules are in the block marked NEW.</p>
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
