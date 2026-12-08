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

# ── The signal card, in the notebook (owner's notes, 8 Dec 2026) ─────────────
#
# Built from the captured card's own pieces: its opening tag, the chip, the two
# quotes and the footer. The place moves inside the card, joined to the short
# finding ("Payment details: Bank details too early"). Every piece is a part:
# under the pointer it is outlined and shows its own ×, one at a time.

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
CARET = '<span class="mk-caret" aria-hidden="true"></span>'


def _between(html: str, start: str, end: str, *, include_end: bool = False) -> str:
    s = html.index(start)
    e = html.index(end, s) + (len(end) if include_end else 0)
    return html[s:e]


CARD_OPEN = CARD[: CARD.index('<div class="signal-card-top">')]
HERO = _between(CARD, '<button type="button" class="badge signal-card-hero', "</button>", include_end=True)
QUOTES = [
    "<blockquote" + b[: b.index("</blockquote>") + len("</blockquote>")]
    for b in _between(CARD, '<div class="signal-card-quotes">', '<div class="signal-card-footer">').split(
        "<blockquote"
    )[1:]
]
FOOTER = CARD[CARD.index('<div class="signal-card-footer">') : CARD.rindex("</div>")]
assert len(QUOTES) == 2 and CARD_OPEN.startswith("<div") and FOOTER.endswith("</div>")


def _part(name: str, inner: str, st: dict, *, tag: str = "div") -> str:
    if name in st.get("hidden", ()):
        return ""
    cls = "bn-nb-part"
    if st.get("hover") == name:
        cls += " mk-part-hover"
    if st.get("xhover") == name:
        cls += " mk-part-hover mk-x-hover"
    return f'<{tag} class="{cls}" data-part="{name}">{REMOVE}{inner}</{tag}>'


def _field(text: str, st: dict, name: str) -> str:
    caret = CARET if st.get("editing") == name else ""
    return f'<span class="bn-nb-field" data-field="{name}">{text}{caret}</span>'


def signal_card(**st: object) -> str:
    """The card in the notebook. st: hidden (set of parts), texts (dict of
    edited fields), hover / xhover (a part drawn under the pointer, or under the
    pointer on its ×), editing (a field with the caret in it), changed (the
    card differs from the generated one, so Revert is there)."""
    texts: dict = st.get("texts", {})  # type: ignore[assignment]
    name = texts.get("name", NAME)
    claim = texts.get("claim", CLAIM)
    headline = (
        f'<div class="signal-card-location"><span class="bn-nb-signal-place">{PLACE}:</span>'
        f"{_field(name, st, 'name')}</div>"
    )
    claim_html = (
        '<div class="signal-elaboration bn-lead-para" data-testid="signal-elaboration">'
        f'<p class="bn-lead-claim"><strong>{_field(claim, st, "claim")}</strong></p></div>'
    )
    bullets = "".join(
        _part(
            f"b{i}",
            _field(f'{a}<span role="button" tabindex="0" class="signal-evidence-highlight-button">{b}</span>{c}',
                   st, f"b{i}"),
            st,
            tag="li",
        )
        for i, (a, b, c) in enumerate(BULLETS)
    )
    bullets_html = (
        f'<ul class="signal-evidence-assertions" data-testid="signal-evidence-assertions">{bullets}</ul>'
        if bullets else ""
    )
    top = (
        '<div class="signal-card-top"><div class="signal-card-right">'
        + _part("chip", HERO, st)
        + '</div><div class="signal-card-identity">'
        + _part("headline", headline, st)
        + _part("claim", claim_html, st)
        + bullets_html
        + "</div></div>"
    )
    quotes = "".join(_part(f"q{i}", q, st) for i, q in enumerate(QUOTES))
    quotes_html = (
        f'<div class="signal-card-quotes">{quotes}<div class="signal-card-expansion" style="max-height: 0px;">'
        "</div></div>"
        if quotes else ""
    )
    opening = CARD_OPEN
    if st.get("changed"):
        opening = opening.replace('class="signal-card"', 'class="signal-card bn-nb-changed"', 1)
    return opening + REVERT + top + quotes_html + _part("footer", FOOTER, st) + "</div>"


def signal_block(card: str, title: str = "") -> str:
    """The notebook's evidence block round a signal card (NotebookLens.tsx),
    with the place no longer drawn above the card."""
    return (
        '<div class="bn-nb-evidence" data-status="ok" role="group">'
        '<span class="bn-nb-grip" aria-hidden="true"></span>'
        f'<input class="bn-nb-embed-title" placeholder="Add a title" aria-label="Title" value="{title}">'
        f'<div class="signal-cards bn-nb-signal">{card}</div>'
        '<textarea class="bn-nb-note" rows="1" placeholder="Add a note" aria-label="Note"></textarea></div>'
    )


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


def frame(title: str, body: str, *, hover: bool = False, dark: bool = False, live: bool = False) -> str:
    cls = "mk-frame" + (" dark" if dark else "") + (" mk-live-frame" if live else "")
    stage = "mk-stage" + (" mk-hover" if hover else "") + (" mk-live" if live else "")
    return f'<div class="{cls}"><div class="mk-bar">{title}</div><div class="{stage}">{body}</div></div>'


READY = {
    "hidden": {"chip", "headline", "b0", "b1", "q1", "footer"},
    "texts": {"claim": CLAIM_EDITED},
    "changed": True,
}

SIGNAL_FRAMES = [
    frame(
        "LIVE · try it: point at any piece, × removes it; click any words to edit (Return keeps, "
        "Escape cancels); ⌘Z undoes one step; the arrow top right takes the card back",
        signal_block(signal_card()),
        live=True,
    ),
    frame("1 · as it comes: the place joined to the short finding, inside the card", signal_block(signal_card())),
    frame("2 · pointer on the claim: that piece outlined, and only its ×", signal_block(signal_card(hover="claim"))),
    frame("3 · pointer on the claim's ×: the piece shows what will go", signal_block(signal_card(xhover="claim"))),
    frame("4 · pointer on a quote", signal_block(signal_card(hover="q1"))),
    frame(
        "5 · a click in the finding: it is editable where it stands, no field drawn round it",
        signal_block(signal_card(editing="name", texts={"name": NAME_EDITED}, changed=True)),
    ),
    frame(
        "6 · changed, pointer over the card: one Revert, top right, for the whole card",
        signal_block(signal_card(texts={"name": NAME_EDITED, "claim": CLAIM_EDITED},
                                 hidden={"b1", "footer"}, changed=True)),
        hover=True,
    ),
    frame("7 · ready to share, at rest", signal_block(signal_card(**READY), "Why people abandon at payment")),
    frame("7 · dark", signal_block(signal_card(**READY), "Why people abandon at payment"), dark=True),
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
/* The place joined to the short finding, in the card's own headline line. */
/* The place on its own line, the finding under it (owner, 8 Dec). */
.bn-nb-signal .signal-card-location .bn-nb-signal-place { font: inherit; display: block; }

/* A piece of a signal card in the notebook. Under the pointer it is outlined,
   and shows its own × (the badge's: .badge-delete's glyph, size, red, corner).
   One piece at a time: never every × at once. */
.bn-nb-part { position: relative; border-radius: var(--bn-radius-sm); }
.bn-nb-part:hover, .mk-part-hover {
  outline: 1px solid var(--bn-colour-border-hover);
  outline-offset: 3px;
}
.bn-nb-part-remove {
  position: absolute;
  top: -0.5rem;
  right: -0.5rem;
  z-index: 2;
  inline-size: calc(0.875rem + 0.5px);
  block-size: calc(0.875rem + 0.5px);
  display: inline-flex; align-items: center; justify-content: center;
  padding: 0; border: none; border-radius: 50%;
  background: var(--bn-colour-bg);
  color: var(--bn-colour-negative);
  font-size: var(--bn-text-micro);
  --bn-icon-stem: var(--bn-icon-stem-strong);
  cursor: pointer;
  opacity: 0;
  pointer-events: none;
  transition: opacity var(--bn-transition-fast);
}
/* Hit area 24 x 24 (design-notebook.md §7.3) without a bigger glyph. */
.bn-nb-part-remove::after { content: ""; position: absolute; inset: -5px; }
.bn-nb-part:hover > .bn-nb-part-remove,
.bn-nb-part:focus-within > .bn-nb-part-remove,
.mk-part-hover > .bn-nb-part-remove { opacity: 1; pointer-events: auto; }
/* Pointing at the × shows what will go. */
.bn-nb-part:has(> .bn-nb-part-remove:hover), .mk-x-hover {
  outline-color: color-mix(in srgb, var(--bn-colour-negative) 50%, transparent);
  background: color-mix(in srgb, var(--bn-colour-negative) 6%, transparent);
}
/* Quotes: the part takes the quote's side margins, so its outline hugs it. */
.signal-card-quotes > .bn-nb-part { margin: 0 var(--bn-signal-card-quote-inset); }
.signal-card-quotes > .bn-nb-part > blockquote { margin: 0; }
.signal-card-quotes > .bn-nb-part + .bn-nb-part { margin-top: var(--bn-signal-card-evidence-gap); }

/* Words: a click and they are the researcher's to change, where they stand.
   No field is drawn round them (owner, 8 Dec): the caret is the cue. */
.bn-nb-field { cursor: text; }
.bn-nb-field[contenteditable="true"] { outline: none; }

/* The going (after Safari's Hide Distracting Items): the piece turns to dust
   drifting off, then the card closes over the gap. Reduced motion: a fade and
   the close, no dust. */
.bn-nb-dissolving { transition: opacity 0.26s ease, filter 0.26s ease; opacity: 0; filter: blur(2px); }
.bn-nb-closing { transition: height 0.22s ease, margin 0.22s ease, padding 0.22s ease;
  margin-block: 0 !important; padding-block: 0 !important; outline: none !important; }
.bn-nb-arriving { animation: bn-nb-arrive 0.18s ease both; }
@keyframes bn-nb-arrive { from { opacity: 0; } to { opacity: 1; } }
@media (prefers-reduced-motion: reduce) {
  .bn-nb-dissolving { transition: opacity 0.12s linear; filter: none; }
  .bn-nb-closing { transition: none; }
  .bn-nb-arriving { animation: none; }
}

/* One Revert for the whole card: the quote card's button, top right, shown
   with the card under the pointer once anything in it differs. */
.signal-card > .undo-btn { top: var(--bn-space-sm); right: var(--bn-space-sm); z-index: 2; display: none; }
.signal-card.bn-nb-changed > .undo-btn { display: inline-flex; }
.signal-card.bn-nb-changed:hover > .undo-btn { opacity: 1; }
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
.mk-live-frame { grid-column: 1 / -1; max-inline-size: 44rem; }
.mk-live-frame .mk-bar { background: color-mix(in srgb, var(--bn-colour-accent) 14%, var(--bn-colour-bg)); color: var(--bn-colour-text); }
.mk-frame { border: 1px solid var(--bn-colour-border); border-radius: 8px; overflow: hidden; color: var(--bn-colour-text);
  background: var(--bn-colour-bg); }
.mk-frame.dark { color-scheme: dark; }
.mk-bar { font: 11px var(--bn-font-mono); padding: 5px 10px; background: var(--bn-colour-hover); color: var(--bn-colour-muted);
  border-block-end: 1px solid var(--bn-colour-border); }
.mk-stage { padding: 18px 40px 18px 36px; }
.mk-stage .bn-nb-evidence { white-space: normal; }
/* Mockup only: a frame that shows the hover state holds it. */
.mk-hover .undo-btn.visible, .mk-hover .bn-nb-grip { opacity: 1; }
.mk-hover .bn-nb-embed-title::placeholder, .mk-hover .bn-nb-note::placeholder { color: var(--bn-colour-muted); }
.mk-caret { display: inline-block; inline-size: 1px; block-size: 1.05em; margin-inline-start: 1px;
  vertical-align: -0.15em; background: var(--bn-colour-text); animation: mk-blink 1s steps(1) infinite; }
@keyframes mk-blink { 50% { opacity: 0; } }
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

# The live frame's behaviour: what the build would do, written plainly so it
# can be read as the spec. One undo step per act: a removal, one field's edit,
# a Revert. While a field has the caret, ⌘Z is the field's own.
SCRIPT = r"""
(() => {
  const reduce = matchMedia('(prefers-reduced-motion: reduce)').matches;
  for (const live of document.querySelectorAll('.mk-live')) {
    const card = live.querySelector('.signal-card');
    const parts = [...live.querySelectorAll('.bn-nb-part')];
    const fields = [...live.querySelectorAll('.bn-nb-field')];
    fields.forEach((f) => { f.dataset.og = f.innerHTML; });
    const stack = [];
    const shown = () => parts.filter((p) => !p.hidden);
    const changed = () => card.classList.toggle('bn-nb-changed',
      parts.some((p) => p.hidden) || fields.some((f) => f.innerHTML !== f.dataset.og));

    const dust = (el) => {
      const r = el.getBoundingClientRect(), pad = 48, dpr = devicePixelRatio || 1;
      const w = r.width + pad * 2, h = r.height + pad * 2;
      const cv = document.createElement('canvas');
      cv.width = w * dpr; cv.height = h * dpr;
      Object.assign(cv.style, { position: 'fixed', left: (r.left - pad) + 'px', top: (r.top - pad) + 'px',
        width: w + 'px', height: h + 'px', pointerEvents: 'none', zIndex: 20 });
      document.body.appendChild(cv);
      const ctx = cv.getContext('2d'); ctx.scale(dpr, dpr);
      const ink = getComputedStyle(el).color;
      const n = Math.max(50, Math.min(480, Math.round(r.width * r.height / 80)));
      const ps = Array.from({ length: n }, () => {
        const x = pad + Math.random() * r.width, y = pad + Math.random() * r.height;
        return { x, y, vx: 0.5 + Math.random() * 1.8, vy: -0.4 - Math.random() * 1.3,
          delay: ((x - pad) / Math.max(1, r.width)) * 160, size: 0.8 + Math.random() * 1.7 };
      });
      const t0 = performance.now();
      const step = (t) => {
        const e = t - t0; let alive = false;
        ctx.clearRect(0, 0, w, h); ctx.fillStyle = ink;
        for (const q of ps) {
          const k = e - q.delay;
          if (k < 0) { alive = true; continue; }
          const life = Math.min(1, k / 460);
          if (life < 1) alive = true;
          ctx.globalAlpha = (1 - life) * 0.8;
          ctx.fillRect(q.x + q.vx * k / 16, q.y + q.vy * k / 16, q.size, q.size);
        }
        if (alive && e < 1400) requestAnimationFrame(step); else cv.remove();
      };
      requestAnimationFrame(step);
    };

    const remove = (p) => {
      if (!reduce) dust(p);
      p.classList.add('bn-nb-dissolving');
      setTimeout(() => {
        p.style.height = p.offsetHeight + 'px'; p.style.overflow = 'hidden';
        requestAnimationFrame(() => { p.classList.add('bn-nb-closing'); p.style.height = '0px'; });
        setTimeout(() => {
          p.hidden = true; p.classList.remove('bn-nb-dissolving', 'bn-nb-closing');
          p.style.height = ''; p.style.overflow = ''; changed();
        }, reduce ? 0 : 230);
      }, reduce ? 120 : 260);
    };
    const restore = (p) => {
      p.hidden = false; p.classList.remove('bn-nb-arriving'); void p.offsetWidth; p.classList.add('bn-nb-arriving');
    };

    live.addEventListener('click', (e) => {
      const x = e.target.closest('.bn-nb-part-remove');
      if (x) {
        e.preventDefault(); e.stopPropagation();
        const p = x.parentElement;
        if (shown().length <= 1) return;  // the last piece: remove the block instead
        stack.push({ t: 'remove', p }); remove(p); return;
      }
      const f = e.target.closest('.bn-nb-field');
      if (f && f.contentEditable !== 'true') {
        f.dataset.before = f.innerHTML; f.contentEditable = 'true'; f.focus();
      }
      const r = e.target.closest('.undo-btn');
      if (r) {
        const snap = { hidden: parts.filter((p) => p.hidden), texts: fields.map((g) => g.innerHTML) };
        parts.filter((p) => p.hidden).forEach(restore);
        fields.forEach((g) => { g.innerHTML = g.dataset.og; });
        stack.push({ t: 'revert', snap }); changed();
      }
    });
    // One edit of one field is one undo step, kept on Return or on leaving it.
    const commit = (f) => {
      if (f.contentEditable !== 'true') return;
      f.contentEditable = 'false';
      if (f.innerHTML !== f.dataset.before) stack.push({ t: 'text', f, before: f.dataset.before });
      changed();
    };
    live.addEventListener('focusout', (e) => {
      const f = e.target.closest && e.target.closest('.bn-nb-field');
      if (f) commit(f);
    });
    live.addEventListener('keydown', (e) => {
      const f = e.target.closest && e.target.closest('.bn-nb-field');
      if (!f) return;
      if (e.key === 'Enter') { e.preventDefault(); commit(f); f.blur(); }
      if (e.key === 'Escape') { f.innerHTML = f.dataset.before; commit(f); f.blur(); }
    });
    document.addEventListener('keydown', (e) => {
      if (!(e.metaKey || e.ctrlKey) || e.shiftKey || e.key.toLowerCase() !== 'z') return;
      if (document.activeElement && document.activeElement.isContentEditable) return;  // the field's own undo
      const a = stack.pop(); if (!a) return;
      e.preventDefault();
      if (a.t === 'remove') restore(a.p);
      if (a.t === 'text') a.f.innerHTML = a.before;
      if (a.t === 'revert') { a.snap.hidden.forEach((p) => { p.hidden = true; });
        fields.forEach((g, i) => { g.innerHTML = a.snap.texts[i]; }); }
      changed();
    });
  }
})();
"""

COMMENTARY = """
<div class="commentary">
<div class="label">Commentary · not the product</div>
<h2>Revised to the owner's notes, 8 Dec 2026</h2>
<ul>
<li><b>This notebook's version.</b> What the researcher changes on a signal card is theirs, in this notebook, for the people they share it with. Nothing is written back: the Signals lens, Export Report and Ask keep the generated card. Stored on the block's own row, with its title, note and open clip, and saved with the page.</li>
<li><b>The place joins the short finding, inside the card:</b> "Payment details: Bank details too early". The line above the card is gone.</li>
<li><b>Removing:</b> a piece under the pointer is outlined and shows its own ×, one at a time. Pointing at the × tints what will go. A click turns it to dust drifting off, then the card closes over the gap (a version of Safari's Hide Distracting Items). Pieces: the chip, the headline line, the claim, each bullet, each quote, the footer. The last piece left has no effect: the block itself goes with Delete or <code>n</code>. With reduced motion: a fade and the close.</li>
<li><b>Editing:</b> a click in any words and they are editable where they stand, with no field drawn round them. Return keeps, Escape puts them back. The place in the headline stays the study's (only the finding after the colon is the researcher's to change).</li>
<li><b>Undo, step by step:</b> each removal and each field's edit is one step of Edit ▸ Undo, on the notebook's own timeline; while the caret is in a field, ⌘Z undoes typing there.</li>
<li><b>One Revert, top right:</b> the quote card's own arrow and string ("Revert to original"), shown with the card under the pointer once anything in it differs. It takes the whole card back to the generated one, as it is now. Revert is itself one undo step.</li>
<li><b>After a codebook re-run</b> (owner, D7): the notebook keeps the researcher's words, and Revert shows the new generated card.</li>
<li><b>Quote cards are unchanged in v1</b> (owner: "do the simplest thing"): their edit, trim and Revert are shipped, and a quote edit is the quote's everywhere (ruled 3 Dec). The trim's ellipsis is lost after a reload and in every output (Q3, read from <code>useCropEdit.ts</code>); fix it first (Q4).</li>
</ul>
<h2>Shipped or new</h2>
<table>
<tr><th>Piece</th><th>Shipped or new</th></tr>
<tr><td>The card, chip, quotes, footer; the block's title and note</td><td>Shipped (markup captured from the app, CSS inlined above)</td></tr>
<tr><td>The ×</td><td>The badge's glyph, size and corner, on a new kind of thing</td></tr>
<tr><td>The outline under the pointer, the red tint on the ×, the dust</td><td>New (block marked NEW)</td></tr>
<tr><td>Revert</td><td>Shipped button and string, in the card's top right</td></tr>
<tr><td>Editing with no field drawn</td><td>New for a card; as the notebook's own prose already is</td></tr>
<tr><td>Storage</td><td>New fields on <code>notebook_blocks</code> beside <code>clip_open</code>: the block's own words for the finding, claim and bullets, and the pieces it hides</td></tr>
<tr><td>Strings</td><td>"Remove from This Card"; "{{place}}: {{finding}}"; two VoiceOver names. "Revert to original" reused</td></tr>
</table>
<h2>Questions left</h2>
<ol>
<li>The place in the headline: fixed (drawn), or editable with the finding?</li>
<li>Fix the lost ellipsis first, as its own change?</li>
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
<h1 class="mk">Notebook · a signal card made the researcher's own (proposal, revised 8 Dec, not built)</h1>
<p class="mk-sub">A signal card and a quote card as they sit in a notebook. The first frame is live: try it in a browser. The cards are the shipped markup captured from the running app, quotes and names invented; the shipped stylesheets are inlined from the tree, and the proposed rules are in the block marked NEW. Drawn as the Mac app draws it.</p>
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
<script>{SCRIPT}</script>
</body>
</html>
"""

OUT.write_text(HTML, encoding="utf-8")
print(f"wrote {OUT.relative_to(ROOT)}")
