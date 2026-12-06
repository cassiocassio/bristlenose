"""Generate notebook-grip-lab.html: a lab for the notebook's margin controls,
the block's + (add below) and its grip (drag to move), before anything is built
(owner, 6 Dec 2026): "different controls and need their own mouseover states and
a bit more space between each other as targets - and the length of the drag
handle needs to be as deep as the component it offers to drag, and the dots need
to be a bit closer and finer".

The page is the notebook as committed: the shipped theme and the committed
notebook.css (read from git HEAD, not the working copy, where another session's
page-geometry change is in progress), with a real quote block captured from the
running lens (notebook-grip-lab.evidence.html; its words swapped for invented
ones). The controls in the margin are the lab's own, drawn from CSS variables the
sliders and presets set.

Run: .venv/bin/python docs/mockups/notebook-grip-lab.gen.py
"""

from __future__ import annotations

import json
import subprocess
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
    "bristlenose/theme/atoms/icon.css",
    "bristlenose/theme/atoms/badge.css",
    "bristlenose/theme/atoms/timecode.css",
    "bristlenose/theme/molecules/person-badge.css",
    "bristlenose/theme/organisms/blockquote.css",
    "bristlenose/theme/atoms/button.css",
    "bristlenose/theme/atoms/toggle.css",
    "bristlenose/theme/molecules/quote-actions.css",
    "bristlenose/theme/molecules/editable-text.css",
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

PLUS_SVG = (
    '<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="1.5" '
    'stroke-linecap="round" aria-hidden="true"><path d="M12 5v14M5 12h14"/></svg>'
)
LINES_SVG = (
    '<svg viewBox="0 0 12 12" width="12" height="12" fill="none" stroke="currentColor" stroke-width="1.1" '
    'stroke-linecap="round" aria-hidden="true"><path d="M2 3.5h8M2 6h8M2 8.5h8"/></svg>'
)

LAB = """
/* ════ The lab's own controls (NEW; not the product) ════ */
/* --dot registered, so the grip's dots can grow by transition. */
@property --dot { syntax: "<length>"; inherits: true; initial-value: 0.75px; }
.lab-root {
  --dot: 0.75px;        /* dot diameter at rest */
  --dot-hover: 1.25px;  /* dot diameter under the pointer (owner, 6 Dec) */
  --pitch: 4px;         /* dot to dot */
  --cols: 2;            /* dot columns */
  --strip: calc(var(--cols) * var(--pitch));   /* drawn width of the dots */
  --grip-hit: 16px;     /* the grip's target width */
  --plus: 24px;         /* the +'s target, square */
  --gap: 8px;           /* between the + and the grip */
  --edge: 6px;          /* between the grip and the page */
  --rest: 0;            /* opacity at rest (0: on hover only) */
}
.lab-block { position: relative; }
/* The margin column: the + then the grip. Its box is the REVEAL zone: it runs
   to the page's edge (the --edge strip included) and half-way into the gaps
   above and below, so neighbouring zones touch and moving down the margin or
   out from the text to the grip never crosses dead space (flicker, measured).
   Padding brings its children back to the block's own depth. */
.lab-ctl {
  position: absolute; inset-inline-end: 100%;
  inset-block: calc(-1 * var(--above, 0px) / 2) calc(-1 * var(--below, 0px) / 2);
  padding-block: calc(var(--above, 0px) / 2) calc(var(--below, 0px) / 2);
  padding-inline-end: var(--edge);
  display: flex; gap: var(--gap); align-items: stretch;
  opacity: var(--rest);
  /* House motion (docs/design-motion.md): leaving, a 100ms grace then an
     ease-in fade; arriving, at once, ease-out. */
  transition: opacity 100ms ease-in 100ms;
}
.lab-block:hover > .lab-ctl, .lab-root.lab-show .lab-ctl, .lab-block:focus-within > .lab-ctl {
  opacity: 1; transition: opacity 100ms ease-out 0s;
}
/* The +: first line, its own hover. */
.lab-plus {
  align-self: flex-start; margin-block-start: var(--first, 2px);
  inline-size: var(--plus); block-size: var(--plus); flex: none;
  display: grid; place-items: center; padding: 0; border: none; border-radius: var(--bn-radius-sm);
  background: none; color: var(--bn-colour-muted); cursor: pointer;
}
/* Placed on the seam or past it, the + overlaps the next block's box: it stays
   above it, or the next block takes the pointer. Its TARGET is a point: the
   glyph's 24px and 4px around (32px), half the gap to the grip left clear. */
.lab-plus { position: relative; z-index: 2; transition: background-color var(--bn-transition-fast), color var(--bn-transition-fast); }
.lab-plus::after { content: ""; position: absolute; inset: -4px; }
.lab-plus:hover { background: var(--bn-colour-hover); color: var(--bn-colour-text); }
.lab-plus:active { background: var(--bn-colour-border); }
.lab-root.lab-plus-round .lab-plus { border-radius: 50%; }
.lab-root.lab-plus-ring .lab-plus:hover { background: none; box-shadow: inset 0 0 0 1px var(--bn-colour-border-hover, var(--bn-colour-border)); }
/* The grip: a target the depth of the block (or of its first line, as built). */
.lab-grip {
  position: relative; flex: none; inline-size: var(--grip-hit); cursor: grab;
  border-radius: var(--bn-radius-sm); color: var(--bn-colour-muted);
}
.lab-grip::before { content: ""; position: absolute; inset-block: 3px; inset-inline-start: 50%; translate: -50% 0; }
/* The grip's TARGET is a strip: the block's full depth, widened toward the page
   across the --edge strip (not toward the +). The cursor says grab at once;
   the dots grow after an 80ms hover intent (docs/design-motion.md, drag
   handles), so a pointer only passing does not set them off. */
.lab-grip::after { content: ""; position: absolute; inset-block: 0; inset-inline: 0 calc(-1 * var(--edge)); }
.lab-grip { transition: --dot 100ms ease-in 0s, color 100ms ease-in 0s; }
.lab-grip:hover { transition: --dot 150ms ease-out 80ms, color 150ms ease-out 80ms; }
/* dots: closer and finer, the full depth */
.lab-root[data-grip="dots"] .lab-grip::before {
  inline-size: var(--strip);
  background: radial-gradient(circle, currentColor calc(var(--dot) / 2), transparent calc(var(--dot) / 2 + 0.35px))
    0 0 / var(--pitch) var(--pitch) repeat;
}
/* a dot cap on the first line, a hairline rail below it */
.lab-root[data-grip="cap"] .lab-grip::before {
  inline-size: var(--strip);
  background:
    radial-gradient(circle, currentColor calc(var(--dot) / 2), transparent calc(var(--dot) / 2 + 0.35px))
      0 0 / var(--pitch) var(--pitch) repeat-x,
    radial-gradient(circle, currentColor calc(var(--dot) / 2), transparent calc(var(--dot) / 2 + 0.35px))
      0 var(--pitch) / var(--pitch) var(--pitch) repeat-x,
    radial-gradient(circle, currentColor calc(var(--dot) / 2), transparent calc(var(--dot) / 2 + 0.35px))
      0 calc(var(--pitch) * 2) / var(--pitch) var(--pitch) repeat-x,
    linear-gradient(currentColor, currentColor) 50% calc(var(--pitch) * 3 + 4px) / 1px calc(100% - var(--pitch) * 3 - 4px) no-repeat;
  opacity: .9;
}
/* a rail: one rounded bar the depth of the block */
.lab-root[data-grip="rail"] .lab-grip::before { inline-size: 3px; border-radius: 2px; background: currentColor; opacity: .55; }
.lab-root[data-grip="rail"] .lab-grip:hover::before { inline-size: 5px; opacity: 1; }
/* grabber lines on the first line, the target still the full depth */
.lab-grip .lab-lines { display: none; }
.lab-root[data-grip="lines"] .lab-grip .lab-lines { display: grid; place-items: center; block-size: var(--plus); margin-block-start: var(--first, 2px); }
/* as built: a 1rem x 1.5rem patch of 1.5px dots on an 8px pitch, first line only */
.lab-root[data-grip="built"] .lab-grip { inline-size: 1rem; align-self: flex-start; block-size: 1.5rem; margin-block-start: 0.25rem; }
.lab-root[data-grip="built"] .lab-grip::before {
  inset: 0; translate: none; inline-size: auto;
  background: radial-gradient(circle, currentColor 1.5px, transparent 1.6px) 0 0 / 0.5rem 0.5rem;
}
/* The grip's own hover, kept subtle (owner, 6 Dec): the dots grow, from 0.75px
   to 1.25px, and darken; nothing is drawn behind them. Framing the block it
   would carry is an option, off by default. */
.lab-grip:hover { --dot: var(--dot-hover); color: var(--bn-colour-text); }
.lab-root.lab-frame .lab-block:has(.lab-grip:hover) > .lab-body { box-shadow: 0 0 0 1px var(--bn-colour-border); border-radius: var(--bn-radius-md); }
.lab-grip:active, .lab-root.lab-press .lab-block.lab-pressed .lab-grip { --dot: var(--dot-hover); cursor: grabbing; color: var(--bn-colour-accent); }
.lab-root.lab-press .lab-block.lab-pressed > .lab-ctl { opacity: 1; }
.lab-root.lab-press .lab-block.lab-pressed > .lab-body { opacity: .45; }
/* Where the + sits (owner, 6 Dec: it adds a block below, between this one and
   the next, so it may belong there rather than on the block's first line).
   --below is the measured gap to the next block (set by the lab's script). */
.lab-root[data-plus-at="seam"] .lab-plus {
  align-self: flex-end; margin-block-start: 0;
  margin-block-end: calc(-1 * (var(--below, 12px) / 2) - var(--plus) / 2);
}
/* centred on the baseline the new line would sit on: past the gap, about a
   line's ascent into the new line */
.lab-root[data-plus-at="line"] .lab-plus {
  align-self: flex-end; margin-block-start: 0;
  margin-block-end: calc(-1 * var(--below, 12px) - 0.78em - var(--plus) / 2);
}
/* Where it adds, shown while the + is under the pointer: the drop line the
   editor already draws for a block being moved (.bn-nb-drop-line), on the seam. */
.lab-root.lab-cue .lab-block:has(.lab-plus:hover)::after {
  content: ""; position: absolute; inset-inline: 0; block-size: 2px; border-radius: 1px;
  inset-block-start: calc(100% + var(--below, 12px) / 2 - 1px);
  background: var(--bn-colour-accent); pointer-events: none;
}

/* The 6 Dec ruling retires the evidence indent (voice B): the lab draws the
   quote on the page's edge, so its grip stands beside it. */
.lab-ev .bn-nb-evidence { margin-inline-start: 0; margin-block: 0; }
.lab-block + .lab-block { margin-block-start: 0.6em; }
/* Show the three zones: reveal (dotted grey), the +'s target (blue), the
   grip's target (amber). */
.lab-root.lab-targets .lab-ctl { opacity: 1; outline: 1px dotted var(--bn-colour-muted); outline-offset: -1px; }
.lab-root.lab-targets .lab-plus::after { background: color-mix(in srgb, #2b7de9 18%, transparent); outline: 1px dashed #2b7de9; }
.lab-root.lab-targets .lab-grip::after { background: color-mix(in srgb, #d98a00 16%, transparent); outline: 1px dashed #d98a00; }
/* Reduced motion: no fades or growth, but the grace and intent delays stay
   (they stop flicker; they are not motion). */
@media (prefers-reduced-motion: reduce) {
  .lab-ctl, .lab-plus, .lab-grip { transition-duration: 0s !important; }
}

/* First-line offsets, per kind (the + and lines centre on the first line). */
.lab-h2 { --first: 6px; }
.lab-p { --first: 4px; }
.lab-ev { --first: 0px; }
"""

CHROME = """
html { color-scheme: light dark; }
*, ::before, ::after { box-sizing: border-box; }
body { margin: 0; background: var(--bn-colour-bg); color: var(--bn-colour-text); font-family: var(--bn-font-body); font-size: var(--bn-text-body); }
.mk-head { padding: 22px 32px 0; }
h1.mk { font-size: 20px; font-weight: var(--bn-weight-emphasis); margin: 0 0 4px; }
p.mk-sub { margin: 0 0 14px; color: var(--bn-colour-muted); max-inline-size: 70rem; }
.mk-key { display: flex; gap: 18px; margin: 0 0 10px; font-size: 12px; color: var(--bn-colour-muted); }
.mk-key span::before { content: ""; display: inline-block; inline-size: 12px; block-size: 12px; margin-inline-end: 6px; vertical-align: -2px; border: 1px solid var(--bn-colour-border); }
.mk-key .hatch::before { background: repeating-linear-gradient(135deg, var(--bn-colour-border) 0 3px, transparent 3px 6px); }
.mk-bar { position: sticky; top: 0; z-index: 50; display: flex; flex-wrap: wrap; gap: 6px 18px; align-items: center;
  padding: 8px 32px; background: var(--bn-colour-bg); border-block: 1px solid var(--bn-colour-border); font-size: 12px; }
.mk-bar label { display: inline-flex; gap: 6px; align-items: center; white-space: nowrap; }
.mk-bar input[type=range] { inline-size: 90px; }
.mk-bar output { font: 11px var(--bn-font-mono); min-inline-size: 3.2em; color: var(--bn-colour-muted); }
.mk-presets { display: flex; flex-wrap: wrap; gap: 4px; }
.mk-presets button { font: inherit; font-size: 12px; padding: 2px 8px; border: 1px solid var(--bn-colour-border); border-radius: 999px; background: none; color: var(--bn-colour-text); cursor: pointer; }
.mk-presets button[aria-pressed=true] { background: var(--bn-colour-accent); border-color: var(--bn-colour-accent); color: #fff; }
.mk-frame { margin: 18px 32px; border: 1px solid var(--bn-colour-border); border-radius: 8px; overflow: hidden; }
.mk-frame.dark { color-scheme: dark; background: var(--bn-colour-bg); color: var(--bn-colour-text); }
.mk-frame > .mk-title { font: 11px var(--bn-font-mono); padding: 5px 10px; background: var(--bn-colour-hover); color: var(--bn-colour-muted); border-block-end: 1px solid var(--bn-colour-border); }
.mk-stage { padding: 30px 40px 40px 120px; }
.mk-page { max-inline-size: 46rem; }
.mk-read { font: 11px var(--bn-font-mono); color: var(--bn-colour-muted); padding: 0 32px; }
.commentary { margin: 30px 32px 60px; padding: 18px 22px; border: 7px solid transparent; border-inline-start: 3px solid var(--bn-colour-border);
  background: linear-gradient(var(--bn-colour-bg), var(--bn-colour-bg)) padding-box,
    repeating-linear-gradient(135deg, var(--bn-colour-border) 0 5px, transparent 5px 10px) border-box; max-inline-size: 70rem; }
.commentary .label { font: 11px var(--bn-font-mono); text-transform: uppercase; letter-spacing: .06em; color: var(--bn-colour-muted); }
.commentary h2 { font-size: 15px; margin: 18px 0 6px; }
.commentary li { margin-block-end: 5px; }
.commentary table { border-collapse: collapse; font-size: 13px; }
.commentary td, .commentary th { border: 1px solid var(--bn-colour-border); padding: 4px 8px; text-align: start; vertical-align: top; }
.insp { display: grid; grid-template-columns: repeat(auto-fill, minmax(15rem, 1fr)); gap: 12px; margin: 10px 0; }
.insp figure { margin: 0; border: 1px solid var(--bn-colour-border); border-radius: 6px; padding: 10px; }
.insp figcaption { font-size: 12px; color: var(--bn-colour-muted); margin-top: 6px; }
.insp svg { display: block; inline-size: 100%; block-size: auto; color: var(--bn-colour-muted); }
"""


def block(kind: str, body: str) -> str:
    ctl = (
        '<div class="lab-ctl">'
        f'<button type="button" class="lab-plus" aria-label="Add below" title="Click to add below">{PLUS_SVG}</button>'
        f'<span class="lab-grip" aria-label="Drag to move" title="Drag to move, click to select" draggable="true">'
        f'<span class="lab-lines">{LINES_SVG}</span></span>'
        "</div>"
    )
    return f'<div class="lab-block lab-{kind}">{ctl}<div class="lab-body">{body}</div></div>'


PAGE = (
    '<div class="bn-nb-doc mk-page">'
    + block("h2", "<h2>Where people stop</h2>")
    + block(
        "p",
        "<p>Across the first four sessions, asking for bank details is where momentum goes. "
        "Nobody objected to the bank itself; what was missing was a reason, given before the ask.</p>",
    )
    + block("ev", EVIDENCE)
    + block("p", "<p>The two who carried on had been told why by a friend.</p>")
    + "</div>"
)

PRESETS = {
    "built": {"grip": "built", "dot": 1.5, "hover": 1.5, "pitch": 8, "cols": 2, "hit": 16, "gap": 2, "edge": 8, "plus": 22},
    "A": {"grip": "dots", "dot": 0.75, "hover": 1.25, "pitch": 4, "cols": 2, "hit": 16, "gap": 8, "edge": 6, "plus": 24},
    "B": {"grip": "dots", "dot": 0.75, "hover": 1.25, "pitch": 4, "cols": 1, "hit": 12, "gap": 8, "edge": 6, "plus": 24},
    "C": {"grip": "rail", "dot": 0.75, "hover": 1.25, "pitch": 4, "cols": 1, "hit": 12, "gap": 8, "edge": 6, "plus": 24},
    "D": {"grip": "cap", "dot": 0.75, "hover": 1.25, "pitch": 4, "cols": 2, "hit": 16, "gap": 8, "edge": 6, "plus": 24},
    "E": {"grip": "lines", "dot": 0.75, "hover": 1.25, "pitch": 4, "cols": 2, "hit": 16, "gap": 8, "edge": 6, "plus": 24},
}
PRESET_NAMES = {
    "built": "As built",
    "A": "A · fine dots, full depth",
    "B": "B · one dot column",
    "C": "C · rail",
    "D": "D · dot cap and rail",
    "E": "E · grabber lines, full-depth target",
}

JS = """
const P = %PRESETS%;
const root = (sel) => document.querySelectorAll(sel);
const roots = () => root('.lab-root');
const sliders = { dot: ['--dot', 'px'], hover: ['--dot-hover', 'px'], pitch: ['--pitch', 'px'], cols: ['--cols', ''], hit: ['--grip-hit', 'px'], gap: ['--gap', 'px'], edge: ['--edge', 'px'], plus: ['--plus', 'px'] };
function set(name, v) {
  const [prop, unit] = sliders[name];
  roots().forEach((r) => r.style.setProperty(prop, v + unit));
  const i = document.getElementById('in-' + name); if (i) i.value = v;
  const o = document.getElementById('out-' + name); if (o) o.textContent = v + unit;
  readout();
}
function preset(k) {
  const p = P[k];
  roots().forEach((r) => (r.dataset.grip = p.grip));
  for (const n of Object.keys(sliders)) set(n, p[n]);
  root('.mk-presets button').forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.p === k)));
}
function readout() {
  const r = document.querySelector('.lab-root');
  const plus = r.querySelector('.lab-plus').getBoundingClientRect();
  const blocks = [...r.querySelectorAll('.lab-block')];
  const grips = blocks.map((b) => { const g = b.querySelector('.lab-grip').getBoundingClientRect(); const h = b.getBoundingClientRect().height; return `${Math.round(g.width)}×${Math.round(g.height)} of ${Math.round(h)}`; });
  const g0 = blocks[0].querySelector('.lab-grip').getBoundingClientRect();
  const gap = Math.round(g0.left - plus.right);
  const ph = r.querySelector('.lab-plus'); const pa = getComputedStyle(ph, '::after');
  const plusHit = Math.round(plus.width - 2 * parseFloat(pa.insetInlineStart || pa.left || 0));
  document.getElementById('readout').textContent =
    `+ glyph ${Math.round(plus.width)}×${Math.round(plus.height)}, target ${plusHit}×${plusHit} px · gap + to grip ${gap} px · grip targets (w×h of block h): ${grips.join(' · ')} · margin used ${Math.round(blocks[0].getBoundingClientRect().left - plus.left)} px`;
}
for (const n of Object.keys(sliders)) document.getElementById('in-' + n).addEventListener('input', (e) => set(n, e.target.value));
root('.mk-presets button').forEach((b) => b.addEventListener('click', () => preset(b.dataset.p)));
const flag = (id, cls) => document.getElementById(id).addEventListener('change', (e) => roots().forEach((r) => r.classList.toggle(cls, e.target.checked)));
flag('show', 'lab-show'); flag('round', 'lab-plus-round'); flag('ring', 'lab-plus-ring'); flag('frame', 'lab-frame');
document.getElementById('press').addEventListener('change', (e) => roots().forEach((r) => { r.classList.toggle('lab-press', e.target.checked); r.querySelectorAll('.lab-ev').forEach((b) => b.classList.toggle('lab-pressed', e.target.checked)); }));
function measure() {
  roots().forEach((r) => {
    const blocks = [...r.querySelectorAll('.lab-block')];
    blocks.forEach((b, i) => {
      const next = blocks[i + 1], prev = blocks[i - 1];
      const below = next ? next.getBoundingClientRect().top - b.getBoundingClientRect().bottom : 14;
      const above = prev ? b.getBoundingClientRect().top - prev.getBoundingClientRect().bottom : 14;
      b.style.setProperty('--below', Math.max(0, Math.round(below)) + 'px');
      b.style.setProperty('--above', Math.max(0, Math.round(above)) + 'px');
    });
  });
}
root('input[name=plusat]').forEach((i) => i.addEventListener('change', () => roots().forEach((r) => (r.dataset.plusAt = i.value))));
flag('cue', 'lab-cue');
flag('targets', 'lab-targets');
roots().forEach((r) => { r.dataset.plusAt = 'seam'; r.classList.add('lab-cue'); });
measure();
preset('A');
addEventListener('resize', () => { measure(); readout(); });
"""

INSPIRATIONS = """
<div class="insp">
<figure><svg viewBox="0 0 200 70"><rect x="56" y="8" width="136" height="54" rx="4" fill="none" stroke="currentColor" stroke-opacity=".35"/>
<text x="10" y="22" font-size="14" fill="currentColor">+</text><g fill="currentColor"><circle cx="34" cy="13" r="1.5"/><circle cx="40" cy="13" r="1.5"/><circle cx="34" cy="19" r="1.5"/><circle cx="40" cy="19" r="1.5"/><circle cx="34" cy="25" r="1.5"/><circle cx="40" cy="25" r="1.5"/></g></svg>
<figcaption><b>Block editors.</b> A + and a six-dot handle side by side on hover, both on the first line; the handle drags, a click opens a block menu. Compact, but the handle is short of a tall block.</figcaption></figure>
<figure><svg viewBox="0 0 200 70"><rect x="10" y="8" width="160" height="54" rx="4" fill="none" stroke="currentColor" stroke-opacity=".35"/>
<path d="M178 30h12M178 35h12M178 40h12" stroke="currentColor" stroke-width="1.5"/></svg>
<figcaption><b>Native list reordering.</b> A three-line grabber at the row's trailing edge, the row itself the target while it shows. Familiar on the Mac, but trailing, where our page's text runs.</figcaption></figure>
<figure><svg viewBox="0 0 200 70"><rect x="30" y="8" width="160" height="54" rx="4" fill="none" stroke="currentColor" stroke-opacity=".35"/>
<rect x="16" y="10" width="3" height="50" rx="1.5" fill="currentColor" fill-opacity=".55"/></svg>
<figcaption><b>Outliners and card stacks.</b> A rail the depth of the item: you see exactly what moves. Quiet at rest; it needs a clear hover so it is not read as a quote bar.</figcaption></figure>
<figure><svg viewBox="0 0 200 70"><rect x="30" y="8" width="160" height="54" rx="4" fill="none" stroke="currentColor" stroke-opacity=".35"/>
<g fill="currentColor"><circle cx="14" cy="12" r="1"/><circle cx="18" cy="12" r="1"/><circle cx="14" cy="16" r="1"/><circle cx="18" cy="16" r="1"/><circle cx="14" cy="20" r="1"/><circle cx="18" cy="20" r="1"/><circle cx="14" cy="24" r="1"/><circle cx="18" cy="24" r="1"/><circle cx="14" cy="28" r="1"/><circle cx="18" cy="28" r="1"/><circle cx="14" cy="32" r="1"/><circle cx="18" cy="32" r="1"/><circle cx="14" cy="36" r="1"/><circle cx="18" cy="36" r="1"/><circle cx="14" cy="40" r="1"/><circle cx="18" cy="40" r="1"/><circle cx="14" cy="44" r="1"/><circle cx="18" cy="44" r="1"/><circle cx="14" cy="48" r="1"/><circle cx="18" cy="48" r="1"/><circle cx="14" cy="52" r="1"/><circle cx="18" cy="52" r="1"/><circle cx="14" cy="56" r="1"/><circle cx="18" cy="56" r="1"/></g></svg>
<figcaption><b>Design tools' panels.</b> A fine dot strip down a panel's edge: a texture that says "grab here" over any length, without a glyph to read. Closest to what you asked for.</figcaption></figure>
</div>
"""

COMMENTARY = """
<div class="commentary">
<div class="label">Commentary · not the product</div>
<h2>What the lab varies</h2>
<ul>
<li><b>Two controls, two hovers.</b> The + takes a filled square (or a round, or a ring: the toggles) and the text colour. The grip stays subtle (owner, 6 Dec): its dots grow from 0.75px to 1.25px and darken, with the grab cursor and nothing drawn behind; framing the block it would carry is a toggle, off. Pressing shows the grabbing state and the block fading where it was, as a carried block does today.</li>
<li><b>Where the + sits</b> (owner, 6 Dec): it adds a block below, between this one and the next, so it can sit where the new block goes rather than on the block's own first line. Three options: on the first line (as built), on the seam below (centred in the gap to the next block, the default here), or on the new line's baseline. While it is under the pointer, the drop line the editor already draws for a moved block marks where the new block will go (a toggle; new use of a shipped mark).</li>
<li><b>Space between them.</b> Each target is at least 24 px tall (the + 24×24; the grip as deep as its block), with a gap you set (8 px by default), so a reach for one cannot take the other (WCAG 2.5.8 counts spacing as well as size). The readout gives each target's size and the margin the pair uses.</li>
<li><b>A grip as deep as the block.</b> Presets A to E run the full depth of the heading, the paragraph and the tall quote (with its clip open). "As built" is today's 24 px patch of 1.5 px dots on an 8 px pitch, for comparison.</li>
<li><b>Closer, finer dots.</b> The sliders go from the built 1.5 px on 8 px down to a hairline texture; A rests at 0.75 px on 4 px, two columns, and grows to 1.25 px under the pointer.</li>
</ul>
<h2>Inspirations (patterns, drawn generically)</h2>
""" + INSPIRATIONS + """
<h2>Things to decide after playing</h2>
<ol>
<li>Which grip: A (fine dots), B (one column), C (rail), D (cap and rail) or E (grabber lines over a full-depth target)?</li>
<li>Dot size, pitch and the gap: the readout shows the margin the pair takes; the page-geometry change in progress gives the margin a 96 px floor, room for a 24 px +, an 8 px gap and a 16 px grip with space to spare.</li>
<li>Should text blocks (headings, paragraphs) get a grip too? The approved mockup gives every block one; the build gives one to evidence only. The lab draws all four.</li>
<li>The +'s hover: a filled square, a round, or a ring?</li>
<li>Where the + sits: the first line, the seam, or the new line's baseline? And should its hover mark where the block will go?</li>
<li>Should the grip frame the block it would carry on hover (off here; the toggle turns it on)?</li>
</ol>
<p>Contrast: the controls draw in the muted grey at full opacity while shown (§7.3, 3:1), not the idle-icon grey (1.6:1). The colours follow the palette, light and dark.</p>
</div>
"""


def slider(name: str, label: str, lo: float, hi: float, step: float) -> str:
    return (
        f'<label>{label} <input id="in-{name}" type="range" min="{lo}" max="{hi}" step="{step}">'
        f'<output id="out-{name}"></output></label>'
    )


BAR = (
    '<div class="mk-bar"><div class="mk-presets">'
    + "".join(f'<button type="button" data-p="{k}">{v}</button>' for k, v in PRESET_NAMES.items())
    + "</div>"
    + slider("dot", "dot at rest", 0.5, 2.5, 0.25)
    + slider("hover", "dot on hover", 0.5, 2.5, 0.25)
    + slider("pitch", "pitch", 2.5, 9, 0.5)
    + slider("cols", "columns", 1, 3, 1)
    + slider("hit", "grip width", 8, 24, 1)
    + slider("gap", "gap", 0, 16, 1)
    + slider("edge", "to page", 0, 16, 1)
    + slider("plus", "+ size", 18, 28, 1)
    + '<span>+ sits: '
    + '<label><input type="radio" name="plusat" value="first"> on the first line</label> '
    + '<label><input type="radio" name="plusat" value="seam" checked> on the seam below</label> '
    + '<label><input type="radio" name="plusat" value="line"> on the new line\'s baseline</label></span>'
    + '<label><input id="cue" type="checkbox" checked> show where it adds</label>'
    + '<label><input id="targets" type="checkbox"> show targets</label>'
    + '<label><input id="show" type="checkbox"> show at rest</label>'
    + '<label><input id="press" type="checkbox"> pressing the quote\'s grip</label>'
    + '<label><input id="round" type="checkbox"> round +</label>'
    + '<label><input id="ring" type="checkbox"> ring +</label>'
    + '<label><input id="frame" type="checkbox"> frame the block on grip hover</label>'
    + "</div>"
)

HTML = f"""<!DOCTYPE html>
<html lang="en" data-color-theme="default" data-platform="desktop">
<head>
<meta charset="utf-8">
<title>Notebook · grip strip lab</title>
<style>
{SHIPPED}
{LAB}
{CHROME}
</style>
</head>
<body>
<div class="mk-head">
<h1 class="mk">Notebook · the margin's + and grip (lab, not built)</h1>
<p class="mk-sub">Hover a block to bring up its controls; hover each one for its own state. Presets and sliders change the grip, the gap and the + live, in light and dark. The page is the committed notebook: the shipped theme and notebook.css, with a real quote block captured from the lens (its words invented).</p>
<div class="mk-key"><span>Artefact: what would ship</span><span class="hatch">Commentary: why, and what to decide</span></div>
</div>
{BAR}
<p class="mk-read" id="readout"></p>
<div class="mk-frame"><div class="mk-title">Light</div><div class="mk-stage lab-root">{PAGE}</div></div>
<div class="mk-frame dark"><div class="mk-title">Dark</div><div class="mk-stage lab-root">{PAGE}</div></div>
{COMMENTARY}
<script>
{JS.replace("%PRESETS%", json.dumps(PRESETS))}
</script>
</body>
</html>
"""

OUT.write_text(HTML, encoding="utf-8")
print(f"wrote {OUT.relative_to(ROOT)}")
