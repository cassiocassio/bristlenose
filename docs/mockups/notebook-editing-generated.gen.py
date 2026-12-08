"""Generate notebook-editing-generated.html: a PROPOSAL for editing, trimming
and removing the generated pieces of a notebook's cards, with a way back
(docs/design-notebook-editing-generated.md), for the owner to rule on before
anything is built.

bn-accurate. The signal card is the shipped SignalCard's markup, captured from
the running lens on 4 Dec 2026 (notebook-signal-add.card.html), with its
identity block (surtitle, claim, evidence bullets) written out from
SignalsPage.tsx's JSX, which the capture had empty. The quote card is the
notebook's evidence block captured on 6 Dec (notebook-grip-lab.evidence.html).
The stylesheets are the shipped ones, inlined from the tree (notebook.css from
HEAD, since another session has edits to it in flight); only the rules in the
block marked NEW are proposed. Quotes and names are invented.

Run: .venv/bin/python docs/mockups/notebook-editing-generated.gen.py
"""

from __future__ import annotations

import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
OUT = Path(__file__).with_suffix("").with_suffix(".html")
CARD = (HERE / "notebook-signal-add.card.html").read_text(encoding="utf-8")
EVIDENCE = (HERE / "notebook-grip-lab.evidence.html").read_text(encoding="utf-8")

INLINED = [
    "bristlenose/theme/tokens.css",
    "bristlenose/theme/tokens-typography.css",
    "bristlenose/theme/tokens-desktop.css",
    "bristlenose/theme/colors/palette-default.css",
    "bristlenose/theme/atoms/icon.css",
    "bristlenose/theme/atoms/badge.css",
    "bristlenose/theme/atoms/timecode.css",
    "bristlenose/theme/atoms/lead-paragraph.css",
    "bristlenose/theme/molecules/person-badge.css",
    "bristlenose/theme/molecules/editable-text.css",
    "bristlenose/theme/atoms/button.css",
    "bristlenose/theme/atoms/toggle.css",
    "bristlenose/theme/molecules/quote-actions.css",
    "bristlenose/theme/molecules/block-frame.css",
    "frontend/src/islands/notebook/notebook-toggle.css",
    "bristlenose/theme/organisms/blockquote.css",
    "bristlenose/theme/organisms/signals.css",
]
FROM_HEAD = ["frontend/src/islands/notebook/notebook.css"]


def inline(path: str) -> str:
    text = (ROOT / path).read_text(encoding="utf-8")
    lines = text.count("\n") + 1
    return f"/* ════ {path} — lines 1–{lines} ════ */\n{text}\n"


def inline_head(path: str) -> str:
    text = subprocess.run(
        ["git", "show", f"HEAD:{path}"], cwd=ROOT, capture_output=True, text=True, check=True
    ).stdout
    lines = text.count("\n") + 1
    return f"/* ════ {path} (HEAD) — lines 1–{lines} ════ */\n{text}\n"


SHIPPED = "".join(inline(p) for p in INLINED) + "".join(inline_head(p) for p in FROM_HEAD)

# ── Shipped controls, as the app draws them ─────────────────────────────────

_X_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" width="1em" height="1em" viewBox="0 0 24 24" fill="none" '
    'stroke="currentColor" stroke-width="1.25" stroke-linecap="round" stroke-linejoin="round" '
    'class="lucide lucide-x bn-icon bn-icon-close" focusable="false" aria-hidden="true">'
    '<path vector-effect="non-scaling-stroke" d="M18 6 6 18"></path>'
    '<path vector-effect="non-scaling-stroke" d="m6 6 12 12"></path></svg>'
)
_REVERT_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" width="1em" height="1em" viewBox="0 0 24 24" fill="none" '
    'stroke="currentColor" stroke-width="1.25" stroke-linecap="round" stroke-linejoin="round" '
    'class="lucide lucide-undo-2 bn-icon bn-icon-revert" focusable="false" aria-hidden="true">'
    '<path vector-effect="non-scaling-stroke" d="M9 14 4 9l5-5"></path>'
    '<path vector-effect="non-scaling-stroke" d="M4 9h10.5a5.5 5.5 0 0 1 5.5 5.5a5.5 5.5 0 0 1-5.5 5.5H11">'
    "</path></svg>"
)
# The quote card's Revert, verbatim (QuoteCard.tsx); "visible" once edited.
REVERT = (
    '<button class="action-btn undo-btn visible" aria-label="Revert to original" '
    f'title="Revert to original">{_REVERT_SVG}</button>'
)
# NEW: the badge's × (badge.css .badge-delete glyph), on a piece of a card.
REMOVE = (
    '<button type="button" class="bn-nb-part-remove" aria-label="Remove from This Card" '
    f'title="Remove from This Card">{_X_SVG}</button>'
)

# ── The signal card ─────────────────────────────────────────────────────────

PLACE = "Payment details"
NAME = "Bank details too early"
NAME_EDITED = "Bank details, before a price"
CLAIM = (
    "Participants stopped when the form asked for bank details before it had shown "
    "them what they would get or why the details were needed."
)
CLAIM_EDITED = "Asked for bank details before seeing a price, two of five people gave up."
BULLETS = [
    ("Maya stopped at the bank step because ", "nothing had explained why it was needed", "."),
    ("Priya ", "closed the form meaning to come back", ", and did not."),
]


def _bullets() -> str:
    items = "".join(
        f'<li>{a}<span role="button" tabindex="0" class="signal-evidence-highlight-button">{b}</span>{c}</li>'
        for a, b, c in BULLETS
    )
    return f'<ul class="signal-evidence-assertions" data-testid="signal-evidence-assertions">{items}</ul>'


def _cut(html: str, start_marker: str, end_marker: str) -> tuple[str, str, str]:
    """(before, the piece from start_marker up to end_marker, the rest)."""
    s = html.index(start_marker)
    e = html.index(end_marker, s)
    return html[:s], html[s:e], html[e:]


def _part(inner: str, removable: bool, cls: str = "") -> str:
    """A removable piece: the NEW wrapper that holds its ×."""
    if not removable:
        return inner
    return f'<div class="bn-nb-part{(" " + cls) if cls else ""}">{REMOVE}{inner}</div>'


def signal_card(
    *,
    name: str | None = NAME,
    claim: str | None = CLAIM,
    bullets: bool = True,
    chip: bool = True,
    quotes: tuple[int, ...] = (0, 1),
    footer: bool = True,
    editing: str = "",
    revert: bool = False,
    parts: bool = False,
) -> str:
    """The captured card, its pieces present or removed.

    editing: "claim" draws the claim as an open field (editable-text idiom 3).
    revert: the card has been changed, so its Revert shows.
    parts: draw the NEW removable-piece wrappers (and their ×s).
    """
    head, top, rest = _cut(CARD, '<div class="signal-card-top">', '<div class="signal-card-quotes">')
    right_start = top.index('<div class="signal-card-right">')
    right_end = top.index('<div class="signal-card-identity">')
    right = top[right_start:right_end]
    if chip:
        # The chip's row, with Revert in the gutter its float keeps (as notebook-signal-add A).
        hero_s = right.index('<button type="button" class="badge signal-card-hero')
        hero_e = right.index("</button>", hero_s) + len("</button>")
        hero = right[hero_s:hero_e]
        row = '<div class="signal-card-hero-row">' + hero + (REVERT if revert else "") + "</div>"
        right = right[:hero_s] + _part(row, parts, "bn-nb-part-chip") + right[hero_e:]
    else:
        right = ""

    ident = ""
    if name:
        ident += _part(f'<div class="signal-card-location editable-text">{name}</div>', parts)
    if claim:
        field = ' contenteditable="true"' if editing == "claim" else ""
        ident += _part(
            '<div class="signal-elaboration bn-lead-para" data-testid="signal-elaboration">'
            f'<p class="bn-lead-claim"><strong class="editable-text"{field}>{claim}</strong></p></div>',
            parts,
        )
    if bullets:
        ident += _part(_bullets(), parts)
    identity = f'<div class="signal-card-identity">{ident}</div>'
    top_html = '<div class="signal-card-top">' + right + identity + "</div>"

    q_head, q_body, q_rest = _cut(rest, '<div class="signal-card-quotes">', '<div class="signal-card-footer">')
    blocks = q_body.split("<blockquote")
    lead, quote_blocks = blocks[0], ["<blockquote" + b for b in blocks[1:]]
    # The last blockquote carries the expansion div and the quotes' closing tag after it.
    tail_at = quote_blocks[-1].index("</blockquote>") + len("</blockquote>")
    tail = quote_blocks[-1][tail_at:]
    quote_blocks[-1] = quote_blocks[-1][:tail_at]
    kept = "".join(_part(quote_blocks[i], parts, "bn-nb-part-quote") for i in quotes)
    quotes_html = lead + kept + tail

    # q_rest is the footer div, then the card's closing tag.
    f_end = q_rest.rindex("</div>")
    if not footer:
        foot = q_rest[f_end:]
    else:
        foot = _part(q_rest[:f_end], parts) + q_rest[f_end:]

    card = head + top_html + q_head + quotes_html + foot
    if revert and not chip:
        # NEW: with the chip removed, Revert takes the card's top corner.
        card = card.replace(">", ">" + REVERT, 1)
    return card


def signal_block(card: str, title: str = "") -> str:
    """The notebook's evidence block round a signal card (NotebookLens.tsx)."""
    return (
        '<div class="bn-nb-evidence" data-status="ok" role="group">'
        '<span class="bn-nb-grip" aria-hidden="true"></span>'
        f'<input class="bn-nb-embed-title" placeholder="Add a title" aria-label="Title" value="{title}">'
        f'<div class="signal-cards bn-nb-signal">{card}</div>'
        '<textarea class="bn-nb-note" rows="1" placeholder="Add a note" aria-label="Note"></textarea></div>'
    )


def signal_block_with_place(card: str, *, place: bool = True, parts: bool = False, title: str = "") -> str:
    place_html = _part(f'<div class="signal-card-location bn-nb-signal-place">{PLACE}</div>', parts, "bn-nb-part-place")
    block = signal_block(card, title)
    return block.replace('<div class="signal-cards bn-nb-signal">', '<div class="signal-cards bn-nb-signal">' + (place_html if place else ""), 1)


# ── The quote card ──────────────────────────────────────────────────────────

FULL = (
    "I got to the bit where it wants my bank details and I just stopped. I didn’t know why it "
    "needed them yet, and nobody had said."
)
TRIMMED = "I got to the bit where it wants my bank details and I just stopped"
ELL = '<span class="crop-ellipsis">…</span>'


def quote_block(text: str, *, left: bool = False, right: bool = False, edited: bool = False) -> str:
    html = EVIDENCE.replace(FULL, (ELL if left else "") + text + (ELL if right else ""))
    if edited:
        html = html.replace('class="action-btn undo-btn"', 'class="action-btn undo-btn visible"')
    return html


# ── Frames ──────────────────────────────────────────────────────────────────


def frame(title: str, body: str, *, hover: bool = False, dark: bool = False, wide: bool = False) -> str:
    cls = "mk-frame" + (" dark" if dark else "") + (" wide" if wide else "")
    stage = "mk-stage" + (" mk-hover" if hover else "")
    return f'<div class="{cls}"><div class="mk-bar">{title}</div><div class="{stage}">{body}</div></div>'


SIGNAL_FRAMES = [
    frame(
        "1 · as it comes: nothing changed",
        signal_block_with_place(signal_card()),
    ),
    frame(
        "2 · under the pointer: each piece has its ×; the words take a click",
        signal_block_with_place(signal_card(parts=True), parts=True),
        hover=True,
    ),
    frame(
        "3 · editing the claim: a click in the words opens them, Return commits, Escape cancels",
        signal_block_with_place(signal_card(editing="claim")),
    ),
    frame(
        "4 · surtitle and claim edited: Revert beside the chip, under the pointer",
        signal_block_with_place(signal_card(name=NAME_EDITED, claim=CLAIM_EDITED, revert=True)),
        hover=True,
    ),
    frame(
        "5 · place, chip, bullets and footer removed; one quote taken off; under the pointer",
        signal_block_with_place(
            signal_card(name=NAME_EDITED, claim=CLAIM_EDITED, bullets=False, chip=False,
                        quotes=(0,), footer=False, revert=True, parts=True),
            place=False, parts=True,
        ),
        hover=True,
    ),
    frame(
        "6 · ready for stakeholders, at rest: the surtitle removed too, a title of the researcher's",
        signal_block_with_place(
            signal_card(name=None, claim=CLAIM_EDITED, bullets=False, chip=False, quotes=(0,), footer=False),
            place=False, title="Why people abandon at payment",
        ),
    ),
    frame(
        "6 · dark",
        signal_block_with_place(
            signal_card(name=None, claim=CLAIM_EDITED, bullets=False, chip=False, quotes=(0,), footer=False),
            place=False, title="Why people abandon at payment",
        ),
        dark=True,
    ),
    frame(
        "7 · Revert pressed: the card as it came (words everywhere, pieces in this block)",
        signal_block_with_place(signal_card()),
    ),
]

QUOTE_FRAMES = [
    frame("Q1 · a quote as it comes (shipped)", quote_block(FULL)),
    frame(
        "Q2 · trimmed in the notebook, under the pointer: the ellipsis and Revert (shipped)",
        quote_block(TRIMMED, right=True, edited=True),
        hover=True,
    ),
    frame(
        "Q3 · the same quote after a reload, today: no ellipsis (the stored edit has none)",
        quote_block(TRIMMED),
    ),
    frame(
        "Q4 · proposed: the ellipsis derived from the stored edit, everywhere it is drawn",
        quote_block(TRIMMED, right=True),
    ),
]

NEW = """
/* ════ NEW (proposal) ════ */
/* A removable piece of a card in the notebook: its × is the badge's
   (.badge-delete's glyph, size and red), shown with the block under the
   pointer or focus in it, just outside the card's edge beside the piece, so it
   covers no words and reflows nothing. Never printed, never in an output.
   Positioned against the card (top left auto: it stays level with its piece),
   so the quotes box's overflow: hidden does not clip it. */
.bn-nb-part-remove {
  position: absolute;
  right: calc(-1 * (0.875rem + 0.5px) - var(--bn-space-sm));
  inline-size: calc(0.875rem + 0.5px);
  block-size: calc(0.875rem + 0.5px);
  margin-block-start: 0.2rem;
  display: inline-flex; align-items: center; justify-content: center;
  padding: 0; border: none; border-radius: 50%;
  background: var(--bn-colour-bg);
  color: var(--bn-colour-negative);
  font-size: var(--bn-text-micro);
  --bn-icon-stem: var(--bn-icon-stem-strong);
  cursor: pointer;
  opacity: 0;
  transition: opacity var(--bn-transition-fast);
}
/* Hit area 24 x 24 (design-notebook.md §7.3) without a bigger glyph. */
.bn-nb-part-remove::after { content: ""; position: absolute; inset: -5px; }
.bn-nb-evidence:hover .bn-nb-part-remove,
.bn-nb-evidence:focus-within .bn-nb-part-remove { opacity: 1; }
/* The place line sits above the card: against itself. */
.bn-nb-part-place { position: relative; }
/* The chip is a badge: its × on its corner, where .badge-delete puts one. */
.bn-nb-part-chip { position: relative; }
.bn-nb-part-chip > .bn-nb-part-remove { right: calc(-0.3rem - 1px); top: calc(-0.3rem - 1px); margin: 0; z-index: 1; }

/* Revert on a signal card: the quote card's own button, in the gutter the chip's
   float already keeps (notebook-signal-add.html, place A), so it takes no room. */
.signal-card-hero-row { position: relative; display: flex; align-items: center; }
.signal-card-hero-row > .undo-btn { position: absolute; right: 100%; top: 50%; translate: 0 -50%; }
/* With the chip removed, the card's top corner. */
.signal-card > .undo-btn { top: var(--bn-space-sm); right: var(--bn-space-sm); }
.signal-card:hover .undo-btn.visible { opacity: 1; }
/* The signal card's generated words are edited with the description idiom
   (editable-text.css, idiom 3): the shipped rule, on these elements. */
"""

CHROME = """
html { color-scheme: light dark; }
*, ::before, ::after { box-sizing: border-box; }
body { margin: 0; padding: 24px 32px 64px; background: var(--bn-colour-bg); color: var(--bn-colour-text);
       font-family: var(--bn-font-body); font-size: var(--bn-text-body); }
h1.mk { font-size: 20px; font-weight: var(--bn-weight-emphasis); margin: 0 0 4px; }
h2.mk { font-size: 15px; font-weight: var(--bn-weight-emphasis); margin: 30px 0 10px; }
p.mk-sub { margin: 0 0 18px; color: var(--bn-colour-muted); max-inline-size: 62rem; }
.mk-key { display: flex; gap: 18px; margin: 0 0 22px; font-size: 12px; color: var(--bn-colour-muted); }
.mk-key span::before { content: ""; display: inline-block; inline-size: 12px; block-size: 12px; margin-inline-end: 6px;
  vertical-align: -2px; border: 1px solid var(--bn-colour-border); }
.mk-key .hatch::before { background: repeating-linear-gradient(135deg, var(--bn-colour-border) 0 3px, transparent 3px 6px); }
.mk-grid { display: grid; grid-template-columns: repeat(2, 44rem); gap: 22px; align-items: start; }
.mk-frame { border: 1px solid var(--bn-colour-border); border-radius: 8px; overflow: hidden; color: var(--bn-colour-text);
  background: var(--bn-colour-bg); }
.mk-frame.dark { color-scheme: dark; }
.mk-bar { font: 11px var(--bn-font-mono); padding: 5px 10px; background: var(--bn-colour-hover); color: var(--bn-colour-muted);
  border-block-end: 1px solid var(--bn-colour-border); }
/* The notebook's writing column, with its margin on the right for the ×s. */
.mk-stage { padding: 18px 44px 18px 36px; }
.mk-stage .bn-nb-evidence { white-space: normal; }
/* Mockup only: a frame that shows the hover state holds it. */
.mk-hover .bn-nb-part-remove, .mk-hover .undo-btn.visible, .mk-hover .bn-nb-grip { opacity: 1; }
.mk-hover .bn-nb-embed-title::placeholder, .mk-hover .bn-nb-note::placeholder { color: var(--bn-colour-muted); }
.quote-group .quote-card { content-visibility: visible; }
.commentary { margin-block-start: 34px; padding: 18px 22px; border: 7px solid transparent; border-inline-start: 3px solid var(--bn-colour-border);
  background: linear-gradient(var(--bn-colour-bg), var(--bn-colour-bg)) padding-box,
    repeating-linear-gradient(135deg, var(--bn-colour-border) 0 5px, transparent 5px 10px) border-box;
  max-inline-size: 70rem; }
.commentary .label { font: 11px var(--bn-font-mono); text-transform: uppercase; letter-spacing: .06em; color: var(--bn-colour-muted); }
.commentary h2 { font-size: 15px; margin: 18px 0 6px; }
.commentary li { margin-block-end: 5px; }
.commentary table { border-collapse: collapse; font-size: 13px; }
.commentary td, .commentary th { border: 1px solid var(--bn-colour-border); padding: 4px 8px; text-align: start; vertical-align: top; }
"""

COMMENTARY = """
<div class="commentary">
<div class="label">Commentary · not the product</div>
<h2>What this proposes (design-notebook-editing-generated.md)</h2>
<ul>
<li><b>Quote cards: nothing new.</b> Edit, trim and Revert already work in the notebook, through the Quotes lens's own card, and an edit is the quote's everywhere (owner, 3 Dec). Frames Q1 and Q2 are shipped.</li>
<li><b>Signal cards: the surtitle, the claim and each evidence bullet become editable</b>, by a click in the words, as a quote's are; Return commits, Escape cancels, one ⌘Z. The field draws with the shipped description idiom (frame 3). Stored where a theme's renamed heading is (<code>PATCH /edits</code>, <code>HeadingEdit</code>), so <b>an edit is the signal's everywhere</b>: the Signals lens, Export Report, the notebook's outputs and Ask read it.</li>
<li><b>Any piece of a signal card can be removed from this block</b> with the badge's × (frames 2 and 5): place, chip, surtitle, claim, bullets, each quote, footer. Removed is hidden, per block, beside the open clip on the block's row; the Signals lens keeps every piece. The last piece showing has no ×: the block itself is removed with Delete or <code>n</code>.</li>
<li><b>One Revert per card, all-or-nothing</b>, the quote card's own button and string ("Revert to original"), in the gutter the chip's float keeps, or the card's top corner when the chip is gone (frames 4, 5, 7). It clears the words' edits and brings back every removed piece.</li>
<li><b>A trim must read as a trim.</b> Today the ellipsis is only remembered by the card that made the trim: after a reload, in another window, in Export Report and in every notebook output, a trimmed quote reads as whole (Q3; read from <code>useCropEdit.ts</code>, not yet seen in the app). Proposed, as its own change first: derive it from the stored edit (Q4).</li>
</ul>
<h2>Fixed: what no one edits</h2>
<table>
<tr><th>Piece</th><th>Why</th><th>Removable?</th></tr>
<tr><td>Participant code, name, timecode on a quote</td><td>Evidential: who and when; the timecode is the quote's identity</td><td>No</td></tr>
<tr><td>A quote's words inside a signal card</td><td>The participant's, and a quote: edit them in a quote card</td><td>Yes, the whole quote</td></tr>
<tr><td>The chip: codebook words and score</td><td>The codebook's terms and arithmetic, not the model's prose</td><td>Yes</td></tr>
<tr><td>The place line</td><td>Where in the study; rename the section or theme in Quotes</td><td>Yes</td></tr>
<tr><td>Contribution cells, Show all</td><td>Computed</td><td>Yes, with the footer</td></tr>
</table>
<h2>Shipped or new</h2>
<table>
<tr><th>Piece</th><th>Shipped or new</th></tr>
<tr><td>The cards, the block's title and note, the quote card's Revert, its trim and ellipsis</td><td>Shipped (markup captured from the app, CSS inlined above)</td></tr>
<tr><td>The editing look of the signal's words</td><td>Shipped rule (<code>editable-text.css</code>, idiom 3), on new elements</td></tr>
<tr><td>The × on a piece</td><td>New placement of a shipped glyph (the badge's), in the block marked NEW</td></tr>
<tr><td>Revert on a signal card</td><td>The shipped button in a new place, in the gutter proposed for Add to Notebook (notebook-signal-add.html A)</td></tr>
<tr><td>Storage</td><td>Words: none new (<code>HeadingEdit</code> through <code>/edits</code>). Pieces: one column on <code>notebook_blocks</code>, beside <code>clip_open</code></td></tr>
<tr><td>Strings</td><td>One visible: "Remove from This Card". Two VoiceOver names. "Revert to original" reused</td></tr>
</table>
<h2>Questions for you</h2>
<ol>
<li><b>D1.</b> An edit to a signal's words changes it everywhere (recommended), or only in this notebook?</li>
<li><b>D2 / open call B.</b> One Revert for words and removed pieces (recommended), or the badge row's way, a second "Restore" for pieces?</li>
<li><b>D3.</b> Removing a piece is for this block only (recommended), or for the signal everywhere?</li>
<li><b>Open call A.</b> The signal's words open with a click, like a quote's (recommended), or with a pencil and a dashed underline once edited, like a theme's heading?</li>
<li><b>D5.</b> Fix the lost ellipsis first, as its own change (recommended)?</li>
<li><b>D6.</b> Quotes inside a signal card show the researcher's edit (recommended; settles the follow-hide doc's D2)?</li>
<li><b>D7.</b> After a codebook re-run, an edited claim stays the researcher's, and Revert shows the new generated text (recommended)?</li>
<li>Where the × sits: in the margin beside each piece (drawn), or on the piece itself, as the badge's does?</li>
</ol>
</div>
"""

HTML = f"""<!DOCTYPE html>
<html lang="en" data-color-theme="default" data-platform="desktop">
<head>
<meta charset="utf-8">
<title>Notebook · editing what the researcher did not write (proposal)</title>
<style>
{SHIPPED}
{NEW}
{CHROME}
</style>
</head>
<body>
<h1 class="mk">Notebook · editing, trimming and removing generated pieces (proposal, not built)</h1>
<p class="mk-sub">A signal card and a quote card as they sit in a notebook, in each state. The cards are the shipped markup captured from the running app, quotes and names invented; the shipped stylesheets are inlined from the tree, and the proposed rules are in the block marked NEW. Drawn as the Mac app draws it.</p>
<div class="mk-key"><span>Artefact: what would ship</span><span class="hatch">Commentary: why, and what is new</span></div>
<h2 class="mk">Signal card</h2>
<div class="mk-grid">
{''.join(SIGNAL_FRAMES)}
</div>
<h2 class="mk">Quote card</h2>
<div class="mk-grid">
{''.join(QUOTE_FRAMES)}
</div>
{COMMENTARY}
</body>
</html>
"""

OUT.write_text(HTML, encoding="utf-8")
print(f"wrote {OUT.relative_to(ROOT)}")
