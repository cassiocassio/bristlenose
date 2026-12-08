"""Generate notebook-grip-lab.html: a lab for the notebook's margin controls,
the block's + (add below) and its grip (drag to move), made before they were
built (owner, 6 Dec 2026): "different controls and need their own mouseover states and
a bit more space between each other as targets - and the length of the drag
handle needs to be as deep as the component it offers to drag, and the dots need
to be a bit closer and finer".

The page is the notebook as committed: the shipped theme and the committed
notebook.css (read from git HEAD, not the working copy, where another session's
page-geometry change is in progress), with a real quote block captured from the
running lens (notebook-grip-lab.evidence.html; its words swapped for invented
ones). The controls in the margin are the lab's own, drawn from CSS variables the
sliders and presets set.

Kept as a working lab (owner, 8 Dec 2026: "maintain the grip lab, we will want
to keep tweaking"). The owner's settings that day are built and are the lab's
"As built" preset, its default: grip A's fine dots at 24 px wide and 8 px off
the page, the + round on the seam below, and the Sortable drag. "Before 8 Dec"
keeps the patch the product drew until then. When a value changes in the
product, change it in "As built" here in the same commit, so the lab always
starts from what ships.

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

# The frames a selection wears are placed by the product's own code: compiled
# from frontend/src/utils/blockFrames.ts with the project's TypeScript, so the
# lab cannot draw them differently from the notebook.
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

/* ════ Dragging a block (lab model; the product's own drag is native) ════ */
.lab-root { position: relative; }
.lab-root.lab-dragging, .lab-root.lab-dragging * { cursor: grabbing !important; user-select: none; -webkit-user-select: none; }
/* While a block is carried, no margin controls: the pointer is busy. */
.lab-root.lab-dragging .lab-ctl { opacity: 0 !important; transition: none; }
.lab-root.lab-dragging .lab-block::after { display: none; }
/* Where it was. */
.lab-block.lab-carried { transition: opacity 100ms ease-out; }
.lab-root[data-was="fade"] .lab-block.lab-carried { opacity: var(--src-op, 0.4); }
.lab-root[data-was="outline"] .lab-block.lab-carried > .lab-body { visibility: hidden; }
.lab-root[data-was="outline"] .lab-block.lab-carried { outline: 1.5px dashed var(--bn-colour-border); outline-offset: 4px; border-radius: var(--bn-radius-md); }
.lab-root[data-was="collapse"] .lab-block.lab-carried { display: none; }
.lab-root[data-was="collapse"] .lab-block.lab-carried + .lab-block { margin-block-start: 0; }
/* The page making room (gap and slot modes): blocks below the gap slide down. */
.lab-block.lab-shifts { transition: transform 150ms ease-out; }
/* What follows the pointer. */
.lab-ghost { position: absolute; inset: 0 auto auto 0; z-index: 20; pointer-events: none; will-change: transform; }
.lab-ghost .lab-ctl { display: none; }
.lab-ghost[data-kind="snapshot"] { opacity: 0.6; }
/* Lifted: the block frame the selection wore (theme/molecules/block-frame.css), lifted. */
.lab-ghost[data-kind="lifted"] { opacity: var(--ghost-op, 1); padding: var(--bn-block-frame-bleed); background: var(--bn-block-frame-fill);
  border: 1px solid var(--bn-block-frame-keyline); border-radius: var(--bn-block-frame-radius); box-shadow: var(--bn-block-frame-lift); }
/* A lifted card is what it carries, not the room around it: no empty title or
   note slots, and no taller than 8rem (it fades out), so it never covers the
   page the pointer is reading. */
.lab-ghost[data-kind="lifted"] > .bn-nb-doc { max-block-size: 8rem; overflow: hidden;
  -webkit-mask-image: linear-gradient(to bottom, #000 calc(100% - 2rem), transparent); mask-image: linear-gradient(to bottom, #000 calc(100% - 2rem), transparent); }
.lab-ghost[data-kind="lifted"] > .bn-nb-doc.lab-fits { -webkit-mask-image: none; mask-image: none; }
.lab-ghost .bn-nb-embed-title:placeholder-shown, .lab-ghost .bn-nb-note:placeholder-shown,
.lab-flyer .bn-nb-embed-title:placeholder-shown, .lab-flyer .bn-nb-note:placeholder-shown { display: none; }
.lab-ghost[data-kind="label"] {
  display: inline-flex; align-items: center; gap: 6px; max-inline-size: 22rem; padding: 3px 10px 3px 8px;
  background: var(--bn-colour-bg); color: var(--bn-colour-text); border: 1px solid var(--bn-colour-border);
  border-radius: var(--bn-radius-pill); box-shadow: var(--bn-control-raised-shadow);
  font-size: var(--bn-text-caption); white-space: nowrap; opacity: var(--ghost-op, 0.92);
}
.lab-ghost[data-kind="label"] .lab-chip-text { overflow: hidden; text-overflow: ellipsis; }
.lab-ghost[data-kind="label"] .lab-chip-grip { flex: none; inline-size: 7px; block-size: 12px; color: var(--bn-colour-muted);
  background: radial-gradient(circle, currentColor 0.75px, transparent 1px) 0 0 / 3.5px 4px; }
/* Several blocks: a count, as the Finder badges a drag of several files. */
.lab-count { position: absolute; inset-block-start: -8px; inset-inline-end: -8px; min-inline-size: 18px; block-size: 18px; padding: 0 5px;
  border-radius: var(--bn-radius-pill); background: var(--bn-colour-accent); color: #fff; font: 600 11px/18px var(--bn-font-body); text-align: center; }
.lab-ghost[data-kind="label"] .lab-count { position: static; flex: none; }
/* A stack: what a long run or a scattered selection carries (owner, 6 Dec,
   after the Finder). One row per block, its first line; at most --rows rows,
   fading out down the stack however many blocks there are; the count badge. */
.lab-ghost[data-kind="stack"] { display: grid; gap: 3px; }
.lab-row { display: flex; align-items: baseline; gap: 6px; min-inline-size: 0; padding: 4px 10px;
  background: var(--bn-colour-bg); border: 1px solid var(--bn-colour-border); border-radius: var(--bn-radius-md);
  box-shadow: var(--bn-control-raised-shadow); font-size: var(--bn-text-caption); line-height: 1.45; white-space: nowrap; }
.lab-row-text { overflow: hidden; text-overflow: ellipsis; min-inline-size: 0; }
.lab-row[data-k="h2"] .lab-row-text { font-weight: var(--bn-weight-emphasis); }
.lab-row-who { flex: none; color: var(--bn-colour-muted); }
.lab-row.lab-row-block { display: block; white-space: normal; padding: 6px; max-block-size: 8rem; overflow: hidden; }
.lab-row.lab-row-block .lab-ctl { display: none; }
/* The count beside the pointer, as the Finder draws it, not at the far end of a wide stack. */
.lab-ghost[data-kind="stack"] .lab-count { inset-block-start: -10px; inset-inline-start: 26px; inset-inline-end: auto; }
/* The grip's menu (a lab switch): the shipped insert menu's look
   (.bn-nb-insert in notebook.css); a row that would do nothing is dimmed. */
.lab-menu.bn-nb-insert { position: absolute; z-index: 40; }
.lab-menu .bn-nb-insert-row[aria-disabled="true"] { opacity: 0.4; }
/* A block's first line on its way from its place to its row in the stack. */
.lab-flyer { position: absolute; inset: 0 auto auto 0; z-index: 21; pointer-events: none; will-change: transform; }
.lab-flyer > .lab-row { overflow: hidden; }
/* Where it goes: the editor's drop line, or a slot the size of what it carries. */
.lab-drop-line { position: absolute; z-index: 25; block-size: 2px; border-radius: 1px; background: var(--bn-colour-accent); pointer-events: none; }
.lab-slot { position: absolute; z-index: 1; border: 1.5px dashed var(--bn-colour-accent); border-radius: var(--bn-radius-md);
  background: color-mix(in srgb, var(--bn-colour-accent) 6%, transparent); pointer-events: none; }
/* "Show targets" while dragging: each gap's catchment as a band, the live one stronger, and the drop zone's edge. */
.lab-band { position: absolute; inset-inline: 0; pointer-events: none; z-index: 0; border-block-start: 1px dashed #d98a00; background: color-mix(in srgb, #d98a00 5%, transparent); }
.lab-band:nth-child(even of .lab-band) { background: color-mix(in srgb, #2b7de9 5%, transparent); }
.lab-band.lab-band-live { background: color-mix(in srgb, #d98a00 16%, transparent); }
.lab-root.lab-targets.lab-dragging { outline: 1px dashed #d98a00; outline-offset: -3px; }
@media (prefers-reduced-motion: reduce) {
  .lab-block.lab-shifts, .lab-block.lab-carried { transition: none !important; }
}

/* Every card drawn and measured: the shipped card's content-visibility: auto
   gives a card not yet drawn a placeholder height (WebKit read 352 px for a
   148 px card), which would size the room wrongly. */
.quote-group .quote-card { content-visibility: visible; }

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
.mk-break { flex-basis: 100%; block-size: 0; }
.mk-bar select { font: inherit; font-size: 12px; }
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
        f'<span class="lab-grip" aria-label="Drag to move" title="Drag to move, click to select">'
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
    + block("h2", "<h2>What would help</h2>")
    + block(
        "p",
        "<p>Say why before asking. One line on the screen before the form would have done it for "
        "three of the four.</p>",
    )
    + "</div>"
)


def quote(text: str, name: str, code: str, secs: int) -> str:
    """The captured card with other (invented) words, speaker and time."""
    mmss = f"{secs // 60:02d}:{secs % 60:02d}"
    out = EVIDENCE
    for old, new in (
        ("I got to the bit where it wants my bank details and I just stopped. "
         "I didn\u2019t know why it needed them yet, and nobody had said.", text),
        (">Maya<", f">{name}<"),
        ("02:50", mmss),
        ("t=170", f"t={secs}"),
        ('data-seconds="170"', f'data-seconds="{secs}"'),
        ('data-end-seconds="190"', f'data-end-seconds="{secs + 20}"'),
        ("p1", code),
    ):
        assert old in out, old
        out = out.replace(old, new)
    return out


# Raw material (owner, 6 Dec): candidates sent in without much thought, to be
# picked through, cut, and gathered under headings. Words invented.
PILE = (
    '<div class="bn-nb-doc mk-page">'
    + block("h2", "<h2>Why people stop</h2>")
    + block("p", "<p>The start of a chapter.</p>")
    + block("h2", "<h2>Unsorted</h2>")
    + block("ev", EVIDENCE)
    + block("ev", quote("If it had said it was for the refund, I\u2019d have typed it straight in.", "Sam", "p2", 252))
    + block("ev", quote("My sister did it last year, so I knew it was fine.", "Ade", "p3", 95))
    + block("p", "<p>Check: did anyone mention the email?</p>")
    + block("ev", quote("I closed it and thought I\u2019d do it later. I didn\u2019t.", "Jo", "p4", 380))
    + block("ev", quote("The colours are nice, I suppose.", "Sam", "p2", 482))
    + block("ev", quote("Why does a form want my bank before it says what it\u2019s for?", "Priya", "p5", 224))
    + "</div>"
)

PRESETS = {
    # The product (owner, 8 Dec 2026): notebook.css .bn-nb-grip / .bn-nb-plus,
    # GutterPlus.tsx GRIP_WIDTH, GRIP_EDGE, PLUS_GAP, PLUS_SIZE.
    "built": {"grip": "dots", "dot": 0.75, "hover": 1.25, "pitch": 4, "cols": 2, "hit": 24, "gap": 8, "edge": 8, "plus": 24},
    "before": {"grip": "built", "dot": 1.5, "hover": 1.5, "pitch": 8, "cols": 2, "hit": 16, "gap": 2, "edge": 8, "plus": 22},
    "A": {"grip": "dots", "dot": 0.75, "hover": 1.25, "pitch": 4, "cols": 2, "hit": 16, "gap": 8, "edge": 6, "plus": 24},
    "B": {"grip": "dots", "dot": 0.75, "hover": 1.25, "pitch": 4, "cols": 1, "hit": 12, "gap": 8, "edge": 6, "plus": 24},
    "C": {"grip": "rail", "dot": 0.75, "hover": 1.25, "pitch": 4, "cols": 1, "hit": 12, "gap": 8, "edge": 6, "plus": 24},
    "D": {"grip": "cap", "dot": 0.75, "hover": 1.25, "pitch": 4, "cols": 2, "hit": 16, "gap": 8, "edge": 6, "plus": 24},
    "E": {"grip": "lines", "dot": 0.75, "hover": 1.25, "pitch": 4, "cols": 2, "hit": 16, "gap": 8, "edge": 6, "plus": 24},
}
DRAG_PRESETS = {
    # The product (owner, 8 Dec 2026; frontend/src/islands/notebook/carryLook.ts):
    # the Sortable preset at card opacity 0.86. The fly into the stack is the
    # lab's alone: the browser's drag picture is one still image.
    "built": {"ghost": "lifted", "was": "collapse", "go": "gap", "drop": "settle", "ghostOp": 0.86, "srcOp": 0.4, "section": True, "live": False},
    "before": {"ghost": "snapshot", "was": "stay", "go": "line", "drop": "instant", "ghostOp": 0.92, "srcOp": 0.4, "section": False, "live": False},
    "lifted": {"ghost": "lifted", "was": "fade", "go": "line", "drop": "settle", "ghostOp": 1, "srcOp": 0.35, "section": True, "live": False},
    # The owner's settings, 8 Dec 2026 (card opacity 0.86).
    "sortable": {"ghost": "lifted", "was": "collapse", "go": "gap", "drop": "settle", "ghostOp": 0.86, "srcOp": 0.4, "section": True, "live": False},
    "slot": {"ghost": "lifted", "was": "outline", "go": "slot", "drop": "settle", "ghostOp": 1, "srcOp": 0.4, "section": True, "live": False},
    "chip": {"ghost": "label", "was": "fade", "go": "line", "drop": "instant", "ghostOp": 0.96, "srcOp": 0.4, "section": True, "live": False},
    "finder": {"ghost": "lifted", "was": "stay", "go": "line", "drop": "instant", "ghostOp": 1, "srcOp": 0.4, "section": True, "live": False},
}
DRAG_NAMES = {
    "built": "As built",
    "before": "Before 8 Dec",
    "lifted": "Lifted card, line",
    "sortable": "Sortable: page makes room",
    "slot": "Slot",
    "chip": "Label chip",
    "finder": "Finder: stays, marked",
}
PRESET_NAMES = {
    "built": "As built",
    "before": "Before 8 Dec",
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
  root('.mk-gpresets button').forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.p === k)));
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
root('.mk-gpresets button').forEach((b) => b.addEventListener('click', () => preset(b.dataset.p)));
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
roots().forEach((r) => { r.dataset.plusAt = 'seam'; r.classList.add('lab-cue', 'lab-plus-round'); });
measure();
preset('built');
%DRAG_JS%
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
<li><b>A grip as deep as the block.</b> Presets A to E run the full depth of the heading, the paragraph and the tall quote (with its clip open). "Before 8 Dec" is the 24 px patch of 1.5 px dots on an 8 px pitch the product drew until the owner's settings were built. <b>Owner, 8 Dec:</b> A, at 24 px wide and 8 px off the page, the + round on the seam below; built, and now "As built".</li>
<li><b>Closer, finer dots.</b> The sliders go from the built 1.5 px on 8 px down to a hairline texture; A rests at 0.75 px on 4 px, two columns, and grows to 1.25 px under the pointer.</li>
</ul>
<h2>Hover: three zones, the house motion</h2>
<ul>
<li><b>Reveal zone</b> (dotted, with "show targets"): the margin column, run to the page's edge and half-way into the gaps above and below, so neighbouring blocks' zones touch. Leaving it, the controls wait 100 ms and fade out (ease-in); arriving, they come at once (ease-out). Both from <code>docs/design-motion.md</code>.</li>
<li><b>The + is a point</b> (blue): the 24 px glyph and 4 px round it, 32 px square, with half the gap to the grip left clear.</li>
<li><b>The grip is a strip</b> (amber): the block's full depth, widened across the strip to the page, never toward the +. The grab cursor is instant; the dots grow after the house's 80 ms hover intent for drag handles, so a pointer passing on its way does not set them off.</li>
<li><b>Flicker, measured</b> with a pointer swept at 60 frames a second, Chromium and WebKit: before, the controls dropped out 3 times down the margin (at each gap between blocks) and for 1 or 2 frames moving out from the text to the grip; after, 0 in both.</li>
<li>Reduced motion: no fades and no growth; the 100 ms grace and the 80 ms intent stay, as they stop flicker rather than move anything.</li>
</ul>
<h2>Dragging a block</h2>
<p>Take any grip and drag (the lab gives every block one; see question 3). A click on a grip selects that block; Shift-click another extends the selection, and dragging any grip in it carries them all, with a count. Escape puts everything back. The presets are starting points; the four choices mix freely.</p>
<table>
<tr><th>Choice</th><th>Options</th><th>As built</th></tr>
<tr><td>What follows the pointer</td><td>the browser's picture; a lifted card (trimmed to what it carries, no taller than 8rem, hanging from the pointer); a label (the quote's words and who said them, or the text's first words); nothing</td><td>the browser's picture</td></tr>
<tr><td>Where it was</td><td>stays; fades (slider); an outline; closes up</td><td>stays for one block; several fade to 0.4</td></tr>
<tr><td>Where it goes</td><td>the editor's drop line; the page makes room; room with a slot</td><td>the line</td></tr>
<tr><td>On drop</td><td>at once; glides into place (150 ms, ease-out, the others too)</td><td>at once</td></tr>
</table>
<p><b>What the product's drag can draw.</b> The product uses the browser's own drag, and must: only a native drag can leave the page, for the sidebar row and other apps (§13). So:</p>
<ul>
<li><b>Possible natively:</b> a lifted card or a label, as a picture the page prepares once when the drag starts (<code>setDragImage</code>); every "where it was" and "where it goes" option, which are the page's own drawing while the drag passes over it.</li>
<li><b>Not possible natively:</b> "glides into place", since the browser drops its picture at the drop; a picture that changes mid-drag; the opacity of the picture, which is the browser's. On a cancelled drag macOS usually slides the picture home itself (to confirm in the drag probe).</li>
</ul>
<p><b>Targets are frozen when the block lifts.</b> Each gap's catchment runs from the middle of the block above to the middle of the block below, read once from the page as it stood. With "show targets" on, the bands show while dragging, the live one stronger. Reading them from the moving page instead (the last toggle) makes the gap lag the pointer: measured in both engines, the second gap changed 45–57 px later, and over the same sweep only 3 of 5 gaps were ever offered. It did not oscillate, but the line arrives late. <b>Owner, 6 Dec:</b> no difference to be felt here, so the frozen targets stand: the simpler rule, and the tighter one measured.</p>
<p><b>Measured</b> (Chromium and WebKit, every preset): the dragged block lands where aimed; Escape leaves the order as it was; two selected blocks move together with a "2"; nothing is left drawn after a drop or a cancel; the picture follows the pointer exactly in Chromium and within 0.82 px in WebKit; no script errors. One fault found and fixed: a block that closes up made the page shorter under the pointer and cancelled drops near the old bottom, so the page now keeps its height while a block is carried.</p>
<p>New strings: none. The count is a number, and the label is the researcher's own words.</p>
<p><b>States and events.</b> Every control here is specified as a state machine, with its data and a table of what each event does in each state, in <code>docs/design-notebook-margin-states.md</code>. Building those tables found three more faults in the lab, each now fixed and pinned by a test that fails without the fix: a drag that lost its pointer stayed stuck, a press during the glide copied a hidden block, and a resize left stale targets.</p>
<h2>Several blocks, picked from anywhere</h2>
<p><b>Why (owner, 6 Dec).</b> Researchers treat quotes, headings and notes as raw material to put in order for a story. They send in a batch of candidates without much thought, then pick scattered ones to delete or to drag under a new heading. Choose <i>a pile of candidates</i> under <b>Several</b> to try it (the words are invented).</p>
<ul>
<li><b>Picking, as the Finder does</b> (review, 6 Dec). Click a grip: that block, picked on the press, so a drag of a block not picked never shows the old selection lit as well. Cmd-click a grip, or a card's body (a card holds no page text): add or take away one. Shift-click: add the run from the last block clicked; Shift held as a drag starts carries that run. A press inside the selection waits for the release, so the whole selection can be dragged. A Cmd- or Shift-click in text leaves the picked blocks; a plain one clears them. On the Mac, Cmd is the toggle and a Control-click (the context click) picks nothing. Cmd-A with blocks picked picks them all. Escape: none. Delete or Backspace removes what is picked; Cmd-Z puts it back, with what was picked, and undoes a move too.</li>
<li><b>Dropping.</b> What is picked lands together at the gap, in its old order; what was between closes up, in its own order. A scattered selection has no gap of its own, so dropped anywhere, it gathers. A selection beats "a heading carries its section": only what is picked moves.</li>
<li><b>What follows the pointer</b> (after the Finder's list drag). One block, or one run no taller than the share of the window set by the slider, drags as itself. Anything else becomes a stack: each block's first line, at most ten rows, fading out down the stack however many there are, with the count on a badge beside the pointer. On lift each block's line flies from its place to its row while the holes close, so the closing reads as the blocks leaving. Reduce Motion: no flight.</li>
<li><b>The room it opens (owner, 6 Dec).</b> The join that matters for the story is between the last block carried and the head of what follows the gap. So the room is full size when the next block's first two lines still show in the window, and letting go then changes nothing you can see. When they would not, it grows only as far as leaves them in view, and never less than the stack; the rest opens on landing, and what follows slides on, off screen if it must. The other two settings, full size and the stack's size, are there to compare. Measured: full size (641 px) high in the window; about 452 px low in it, with the heading below still showing; full size pushed it off screen. The stack starts at the pointer, so the line before the gap stays readable too.</li>
<li><b>A menu on the grip (a switch, off; for the owner to try).</b> A click (not a drag) on a grip opens Move Block Up, Move Block Down and Remove from Notebook (Delete, for text): shipped strings, in the insert menu's shipped look, with arrows, Return and Escape. It is the way to move a block without dragging that a browser needs (WCAG 2.5.7; the Mac has Format ▸ Move Block). Inside a selection of several, the click opens it for all of them, as a block handle's menu does. A move at an end is greyed, and so are both moves for a selection with gaps, until the owner rules what one step means for it.</li>
<li><b>Near the window's edge the page scrolls</b> (just below the control bar at the top), faster the closer the pointer, so a quote can be carried to a heading far away. The drop targets are fixed to the page, so they hold while it scrolls. Measured: a drag held at the top edge scrolled about 735 px and landed the bottom quote first.</li>
<li><b>Measure cards drawn.</b> The shipped quote card has <code>content-visibility: auto</code>, so a card not yet drawn reports a placeholder height: WebKit read 352 px for a 148 px card. The lab draws every card; the product must size the room from real heights too.</li>
<li><b>The fallback, "Finder: stays, marked".</b> The originals stay where they are, solid, in the selection colour; only a line shows where they will land, and nothing moves until the drop. It is what the product's native drag can draw for certain, since nothing on the page moves during the drag.</li>
<li><b>The product's drag is the browser's own,</b> and its picture is fixed when the drag starts: the flight would be drawn by the page and land where the browser's picture of the stack already is. That works inside the page; native drag stays for dropping on the sidebar's Notebook row and into other windows.</li>
</ul>
<h2>Inspirations (patterns, drawn generically)</h2>
""" + INSPIRATIONS + """
<h2>Things to decide after playing</h2>
<ol>
<li>Which grip: A (fine dots), B (one column), C (rail), D (cap and rail) or E (grabber lines over a full-depth target)? <b>Owner, 8 Dec:</b> A, 24 px wide, 8 px from the + and 8 px off the page; the + round, on the seam below, showing where it adds. Built; the lab stays for tuning.</li>
<li>Dot size, pitch and the gap: the readout shows the margin the pair takes; the page-geometry change in progress gives the margin a 96 px floor, room for a 24 px +, an 8 px gap and a 16 px grip with space to spare.</li>
<li>Should text blocks (headings, paragraphs) get a grip too? The approved mockup gives every block one; the build gives one to evidence only. The lab draws all four.</li>
<li>The +'s hover: a filled square, a round, or a ring?</li>
<li>Where the + sits: the first line, the seam, or the new line's baseline? And should its hover mark where the block will go?</li>
<li>Should the grip frame the block it would carry on hover (off here; the toggle turns it on)?</li>
<li>Dragging: what follows the pointer (the browser's picture, a lifted card, a label), what's left where it was, and whether the page makes room or shows the line? <b>Owner, 6 Dec:</b> a lifted card, and the page makes room: the Sortable preset. <b>8 Dec:</b> at card opacity 0.86, with several carried as a stack of up to 10 first lines, a true picture up to 40% of the window; built on the browser's own drag (<code>carryLook.ts</code>) and now "As built". The one part the product cannot draw is "they fly to the pointer": the browser's drag picture is one still image.</li>
<li>Should a heading carry its section when dragged? ⌥⌘↑/↓ on a heading already moves its section (<code>blockSelection.ts</code>); the lab's toggle tries it for the grip. <b>Owner, 6 Dec:</b> yes, on by default (every preset but As built, which mirrors the product's grips on cards only).</li>
<li>Several blocks: how tall a true picture may be before it becomes a stack (40% of the window here), how many rows the stack shows (ten, as the Finder), first lines or whole blocks, the flight on or off, and the room it opens (full while the next block's head stays in view, as the owner proposed).</li>
</ol>
<p>Contrast: the controls draw in the muted grey at full opacity while shown (§7.3, 3:1), not the idle-icon grey (1.6:1). The colours follow the palette, light and dark.</p>
</div>
"""


def slider(name: str, label: str, lo: float, hi: float, step: float) -> str:
    return (
        f'<label>{label} <input id="in-{name}" type="range" min="{lo}" max="{hi}" step="{step}">'
        f'<output id="out-{name}"></output></label>'
    )


def choice(name: str, label: str, opts: list[tuple[str, str]]) -> str:
    inner = "".join(f'<option value="{v}">{t}</option>' for v, t in opts)
    return f'<label>{label} <select id="dg-{name}">{inner}</select></label>'


BAR = (
    '<div class="mk-bar"><div class="mk-presets mk-gpresets">'
    + "".join(f'<button type="button" data-p="{k}">{v}</button>' for k, v in PRESET_NAMES.items())
    + "</div>"
    + slider("dot", "dot at rest", 0.5, 2.5, 0.25)
    + slider("hover", "dot on hover", 0.5, 2.5, 0.25)
    + slider("pitch", "pitch", 2.5, 9, 0.5)
    + slider("cols", "columns", 1, 3, 1)
    + slider("hit", "grip width", 8, 32, 1)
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
    + '<label><input id="round" type="checkbox" checked> round +</label>'
    + '<label><input id="ring" type="checkbox"> ring +</label>'
    + '<label><input id="frame" type="checkbox"> frame the block on grip hover</label>'
    + '<span class="mk-break"></span><b>Drag</b><div class="mk-presets mk-dpresets">'
    + "".join(f'<button type="button" data-p="{k}">{v}</button>' for k, v in DRAG_NAMES.items())
    + "</div>"
    + choice("ghost", "follows the pointer", [("snapshot", "the browser's picture"), ("lifted", "a lifted card"), ("label", "a label"), ("none", "nothing")])
    + choice("was", "where it was", [("stay", "stays"), ("fade", "fades"), ("outline", "an outline"), ("collapse", "closes up")])
    + choice("go", "where it goes", [("line", "a line"), ("gap", "the page makes room"), ("slot", "room, with a slot")])
    + choice("drop", "on drop", [("instant", "at once"), ("settle", "glides into place")])
    + '<label>card opacity <input id="dg-ghostOp" type="range" min="0.4" max="1" step="0.02"><output id="dgo-ghostOp"></output></label>'
    + '<label>faded to <input id="dg-srcOp" type="range" min="0.1" max="0.8" step="0.05"><output id="dgo-srcOp"></output></label>'
    + '<label><input id="dg-section" type="checkbox"> a heading carries its section</label>'
    + '<label><input id="dg-live" type="checkbox"> targets from the moving page</label>'
    + '<span class="mk-break"></span><b>Several</b>'
    + choice("page", "page", [("written", "a written page"), ("pile", "a pile of candidates")])
    + choice("room", "room it opens", [("head", "full, keeping the next block's head in view"), ("full", "full size"), ("stack", "the stack's size")])
    + '<label>a true picture up to <input id="dg-fit" type="range" min="10" max="100" step="5"><output id="dgo-fit"></output>% of the window</label>'
    + '<label>stack rows <input id="dg-rows" type="range" min="3" max="10" step="1"><output id="dgo-rows"></output></label>'
    + '<label><input id="dg-first" type="checkbox"> first lines only</label>'
    + '<label><input id="dg-fly" type="checkbox"> they fly to the pointer</label>'
    + '<label><input id="dg-menu" type="checkbox"> a click on the grip opens a menu</label>'
    + "</div>"
)

DRAG_JS = r"""
// ── Dragging a block by its grip ─────────────────────────────────────────
// Pointer-driven, so every option can be tried; the product's drag is the
// browser's own (HTML drag and drop), and the commentary says which options
// that can draw.
const DP = %DRAG_PRESETS%;
const D = {};
const reduced = () => matchMedia('(prefers-reduced-motion: reduce)').matches;
const dur = (n) => (reduced() ? 0 : n);
const blocksOf = (r) => [...r.querySelector('.bn-nb-doc').children].filter((b) => b.classList.contains('lab-block'));
const isHeading = (b) => b.classList.contains('lab-h2');
function dragSet(k, v) {
  D[k] = v;
  const el = document.getElementById('dg-' + k);
  if (el) { if (el.type === 'checkbox') el.checked = !!v; else el.value = v; }
  const o = document.getElementById('dgo-' + k); if (o) o.textContent = v;
  roots().forEach((r) => {
    r.dataset.was = D.was || '';
    r.style.setProperty('--ghost-op', D.ghostOp); r.style.setProperty('--src-op', D.srcOp);
  });
}
function dragPreset(k) {
  for (const [n, v] of Object.entries(DP[k])) dragSet(n, v);
  root('.mk-dpresets button').forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.p === k)));
}
// Picking blocks (owner, 6 Dec: a selection may have holes). A click selects
// one; Cmd-click adds or takes one away; Shift-click adds the run from the
// last block clicked.
// ⌘ on the Mac, Ctrl elsewhere: on the Mac, Control-click is the secondary
// (context) click, never a selection toggle (review, 6 Dec).
const MAC = /Mac/.test(navigator.platform || navigator.userAgent);
const isMeta = (e) => (MAC ? e.metaKey : e.ctrlKey);
const selectedOf = (r) => blocksOf(r).filter((x) => x.classList.contains('bn-nb-in-selection'));
/* Picks wear the block frame, placed by the product's code (drawBlockFrames,
   compiled in above): a run of adjacent picks is one run of joined frames. */
function frameRuns(r) {
  const runs = []; let run = [];
  blocksOf(r).forEach((b) => {
    // The block itself (the lab's heading, paragraph or card), as the notebook
    // measures its own block: not the lab's wrapper, whose box holds margins.
    if (b.classList.contains('bn-nb-in-selection')) run.push(b.querySelector('.lab-body')?.firstElementChild || b);
    else if (run.length) { runs.push(run); run = []; }
  });
  if (run.length) runs.push(run);
  return runs;
}
function drawFrames(r) {
  const doc = r.querySelector('.bn-nb-doc');
  if (!doc) return;
  // Only when missing: re-adding a class is a mutation, and the observer below would loop.
  if (!doc.parentElement.classList.contains('bn-block-frame-host')) doc.parentElement.classList.add('bn-block-frame-host');
  drawBlockFrames(doc.parentElement, frameRuns(r));
}
function select(r, b, mod) {
  const all = blocksOf(r);
  if (mod === 'toggle') { b.classList.toggle('bn-nb-in-selection'); r._anchor = all.indexOf(b); return; }
  if (mod === 'extend' && r._anchor != null) {
    const a = r._anchor, h = all.indexOf(b), lo = Math.min(a, h), hi = Math.max(a, h);
    all.forEach((x, i) => { if (i >= lo && i <= hi) x.classList.add('bn-nb-in-selection'); });
    return;
  }
  all.forEach((x) => x.classList.toggle('bn-nb-in-selection', x === b)); r._anchor = all.indexOf(b);
}
function carriedFor(r, b, mod) {
  const all = blocksOf(r);
  const sel = selectedOf(r);
  // A press selects its block at once (as the Finder does), so a heading
  // selected alone still carries its section when that is on.
  const lone = sel.length === 1 && sel[0] === b;
  if (b.classList.contains('bn-nb-in-selection') && !(lone && D.section && isHeading(b))) return sel;
  // Cmd held as the drag starts: this block joins what is selected.
  if (mod === 'toggle' && selectedOf(r).length) { b.classList.add('bn-nb-in-selection'); return selectedOf(r); }
  if (D.section && isHeading(b)) {
    const out = [b];
    for (let j = all.indexOf(b) + 1; j < all.length && !isHeading(all[j]); j++) out.push(all[j]);
    return out;
  }
  return [b];
}
const rel = (r, el) => { const a = r.getBoundingClientRect(), q = el.getBoundingClientRect(); return { top: q.top - a.top, bottom: q.bottom - a.top, left: q.left - a.left, width: q.width, height: q.height }; };
function labelOf(b) {
  const q = b.querySelector('.quote-text');
  if (q) { const who = b.querySelector('.bn-speaker-badge-name'); return '“' + q.textContent.trim() + '”' + (who ? ' · ' + who.textContent : ''); }
  return b.querySelector('.lab-body').textContent.replace(/\s+/g, ' ').trim();
}
// One row of the stack: the block's first line (or the block itself).
function rowFor(b) {
  const row = document.createElement('div'); row.className = 'lab-row';
  row.dataset.k = b.className.match(/lab-(h2|p|ev)/)[1];
  if (!D.first) { row.classList.add('lab-row-block'); row.appendChild(b.querySelector('.lab-body').cloneNode(true)); return row; }
  const t = document.createElement('span'); t.className = 'lab-row-text';
  const q = b.querySelector('.quote-text');
  t.textContent = q ? '\u201c' + q.textContent.trim() + '\u201d' : b.querySelector('.lab-body').textContent.replace(/\s+/g, ' ').trim();
  row.appendChild(t);
  const who = b.querySelector('.bn-speaker-badge-name');
  if (who) { const w = document.createElement('span'); w.className = 'lab-row-who'; w.textContent = who.textContent; row.appendChild(w); }
  return row;
}
// Each carried block's first line flies from its place to its row, following
// the stack as the pointer moves (the Finder's list formation).
function fly(d, rects) {
  if (!d.stack || !D.fly || !dur(1)) return;
  const rows = [...d.ghost.querySelectorAll(':scope > .lab-row')];
  const a = d.r.getBoundingClientRect();
  d.ghost.style.visibility = 'hidden';
  d.flyers = rows.map((row, i) => {
    const f = document.createElement('div'); f.className = 'lab-flyer'; f.setAttribute('aria-hidden', 'true');
    const c = row.cloneNode(true); c.style.opacity = ''; f.appendChild(c);
    const q = rects[i];
    f._from = { x: q.left - a.left, y: q.top - a.top, w: q.width, op: parseFloat(row.style.opacity || '1') };
    f.style.inlineSize = q.width + 'px'; f.style.transform = `translate(${f._from.x}px, ${f._from.y}px)`;
    d.r.appendChild(f);
    return f;
  });
  const t0 = performance.now(), T = dur(240);
  const step = (now) => {
    if (drag !== d || !d.flyers) return;
    const t = Math.min(1, (now - t0) / T), ease = 1 - Math.pow(1 - t, 3);
    const a2 = d.r.getBoundingClientRect();
    d.flyers.forEach((f, i) => {
      const to = rows[i].getBoundingClientRect(), fr = f._from;
      const x = fr.x + (to.left - a2.left - fr.x) * ease, y = fr.y + (to.top - a2.top - fr.y) * ease;
      f.style.transform = `translate(${x}px, ${y}px)`;
      f.style.inlineSize = fr.w + (to.width - fr.w) * ease + 'px';
      f.style.opacity = String(1 + (fr.op - 1) * ease);
    });
    if (t < 1) d.raf = requestAnimationFrame(step); else endFlight(d);
  };
  d.raf = requestAnimationFrame(step);
}
function endFlight(d) {
  if (!d.flyers) return;
  cancelAnimationFrame(d.raf); d.flyers.forEach((f) => f.remove()); d.flyers = null;
  if (d.ghost) d.ghost.style.visibility = '';
}
function pushUndo(r) { (r._undo ||= []).push({ order: blocksOf(r), picked: selectedOf(r) }); }
let drag = null;
// A glide still running: finished at once (and synchronously) by any new press,
// so a second drag never copies a block hidden for the first one's glide
// (docs/design-notebook-margin-states.md, L2).
let landing = null;
function land() { if (landing) { const l = landing; landing = null; l(); } }
function startDrag(e) {
  const d = drag, r = d.r;
  d.started = true;
  d.carried = carriedFor(r, d.block, d.mod);
  const all = blocksOf(r);
  const idx = d.carried.map((b) => all.indexOf(b));
  d.run = idx.every((v, i) => i === 0 || v === idx[i - 1] + 1);
  d.origin = idx[0];
  const rects = d.carried.map((b) => b.getBoundingClientRect());
  const first = rects[0];
  const a = r.getBoundingClientRect();
  const s = parseFloat(getComputedStyle(all[1]).marginBlockStart) || 10;
  // What it carries, stacked as it will land: the blocks' own heights, not the
  // span they happen to cover.
  d.spacing = s; d.height = rects.reduce((h, q) => h + q.height, 0) + s * (rects.length - 1);
  // A true picture when it is one run that fits the window's share; otherwise a stack.
  d.stack = D.ghost === 'lifted' && !(d.run && d.height <= (innerHeight * D.fit) / 100);
  const before = new Map(all.map((b) => [b, b.getBoundingClientRect()]));
  // The page keeps its height while a block is carried: a block that closes up
  // must not shorten the drop zone under the pointer (measured: it cancelled
  // drops near the old bottom).
  r.style.minBlockSize = a.height + 'px';
  // The ghost is taken before the page changes (as the browser takes its picture).
  if (D.ghost !== 'none') {
    const g = document.createElement('div');
    g.className = 'lab-ghost'; g.dataset.kind = D.ghost; g.setAttribute('aria-hidden', 'true');
    if (d.stack) {
      g.dataset.kind = 'stack';
      g.style.inlineSize = Math.min(first.width, 384) + 'px';
      d.carried.slice(0, D.rows).forEach((b, i) => { const row = rowFor(b); row.style.opacity = String(1 - i / D.rows); g.appendChild(row); });
      // Its top at the pointer, below the gap: the line before the gap stays
      // readable, as the join into the first block carried.
      d.off = { x: 18, y: 0 };
    } else if (D.ghost === 'label') {
      g.innerHTML = '<span class="lab-chip-grip"></span><span class="lab-chip-text"></span>';
      g.querySelector('.lab-chip-text').textContent = labelOf(d.carried[0]);
      d.off = { x: -14, y: -18 };
    } else {
      const doc = document.createElement('div');
      doc.className = 'bn-nb-doc'; doc.style.inlineSize = first.width + 'px';
      d.carried.forEach((b) => { const c = b.cloneNode(true); c.classList.remove('bn-nb-in-selection'); doc.appendChild(c); });
      g.appendChild(doc);
      const pad = D.ghost === 'lifted' ? 6 : 0;
      d.off = { x: e.clientX - first.left + pad, y: e.clientY - first.top + pad };
      // A lifted card hangs from the pointer (its top under it), wherever down a
      // tall block's grip it was taken.
      if (D.ghost === 'lifted') d.off.y = Math.min(d.off.y, 18 + pad);
    }
    if (d.carried.length > 1) { const n = document.createElement('span'); n.className = 'lab-count'; n.textContent = d.carried.length; g.appendChild(n); }
    r.appendChild(g); d.ghost = g;
    const gd = g.querySelector('.bn-nb-doc'); if (gd && gd.scrollHeight <= gd.clientHeight + 1) gd.classList.add('lab-fits');
    // The stack's own height: the least room a gap opens for it (roomFor).
    if (d.stack) d.stackH = g.getBoundingClientRect().height;
  }
  r.classList.add('lab-dragging');
  // What is carried is what is selected, while it is carried (the Finder keeps
  // its selection colour where the files were).
  // What was picked before, so a cancel can put it back as it was: a heading
  // picked alone carries its section, which is marked only while it moves.
  d.pickedBefore = selectedOf(r);
  if (d.carried.length > 1 || D.was === 'stay') d.carried.forEach((b) => b.classList.add('bn-nb-in-selection'));
  d.carried.forEach((b) => b.classList.add('lab-carried'));
  d.others = all.filter((b) => !d.carried.includes(b));
  // Its own gap: a run dropped where it was moves nothing. A scattered
  // selection has none: dropped anywhere, it gathers.
  d.at = d.run ? d.others.filter((b) => all.indexOf(b) < d.origin).length : -1;
  d.others.forEach((b) => b.classList.add('lab-shifts'));
  // Targets are read from the page as it stands once the block is lifted, and
  // frozen: a gap that opens must not move the targets under the pointer.
  d.geom = d.others.map((b) => rel(r, b));
  // Each block's head: its first two lines of words (a card's after its title slot).
  d.heads = d.others.map((b) => {
    const words = b.querySelector('.quote-text') || b.querySelector('.lab-body > *') || b;
    const cs = getComputedStyle(words), lh = parseFloat(cs.lineHeight) || parseFloat(cs.fontSize) * 1.2;
    return Math.min(b.getBoundingClientRect().height, words.getBoundingClientRect().top - b.getBoundingClientRect().top + 2 * lh);
  });
  // The holes close (it closes up), gliding rather than jumping; added to
  // whatever room the page is making.
  d.flips = [];
  if (D.was === 'collapse' && dur(1)) d.others.forEach((b) => {
    const dy = before.get(b).top - b.getBoundingClientRect().top;
    if (Math.abs(dy) > 0.5) d.flips.push(b.animate([{ transform: `translateY(${dy}px)` }, { transform: 'translateY(0)' }], { duration: dur(150), easing: 'ease-out', composite: 'add' }));
  });
  fly(d, rects);
  d.line = document.createElement('div'); d.line.className = 'lab-drop-line'; d.line.hidden = true; r.appendChild(d.line);
  d.slot = document.createElement('div'); d.slot.className = 'lab-slot'; d.slot.hidden = true; r.appendChild(d.slot);
  d.gap = undefined; d.log = []; r._gapAt = [];
  if (r.classList.contains('lab-targets')) drawBands(d);
}
const mid = (q) => (q.top + q.bottom) / 2;
function targetAt(d, y) {
  const geom = D.live ? d.others.map((b) => rel(d.r, b)) : d.geom;
  for (let k = 0; k < geom.length; k++) if (y < mid(geom[k])) return k;
  return geom.length;
}
function seam(d, k) {
  const g = d.geom, s = d.spacing;
  if (!g.length) return 0;
  if (k === 0) return g[0].top - s / 2;
  if (k === g.length) return g[g.length - 1].bottom + s / 2;
  return (g[k - 1].bottom + g[k].top) / 2;
}
function drawBands(d) {
  const g = d.geom, h = d.r.getBoundingClientRect().height;
  d.bands = [];
  for (let k = 0; k <= g.length; k++) {
    const top = k === 0 ? 0 : mid(g[k - 1]), bottom = k === g.length ? h : mid(g[k]);
    const band = document.createElement('div'); band.className = 'lab-band';
    band.style.top = top + 'px'; band.style.height = bottom - top + 'px';
    d.r.insertBefore(band, d.r.firstChild); d.bands.push(band);
  }
}
// How much room gap k opens (owner, 6 Dec). All of it when the first two lines
// of what follows still show in the window, so the join between the last block
// carried and the next one can be read before letting go; otherwise as much as
// leaves those two lines in view, and never less than the stack. The rest opens
// on landing, and what follows slides on, off screen if it must.
function roomFor(d, k) {
  const full = d.height, least = d.stackH || full;
  if (D.room === 'full') return full;
  if (D.room === 'stack') return least;
  if (k == null || k >= d.geom.length) return full; // nothing follows
  // The next block is pushed down from its own top by the room and one spacing.
  const nextTop = d.r.getBoundingClientRect().top + d.geom[k].top;
  const avail = innerHeight - nextTop - d.spacing - d.heads[k];
  return Math.max(least, Math.min(full, avail));
}
function render(d) {
  const k = d.gap, g = d.geom, room = D.go !== 'line' && k != null;
  const own = k === d.at;
  const opens = roomFor(d, k);
  const shift = opens + d.spacing;
  d.r._room = { k, opens: Math.round(opens), full: Math.round(d.height), stack: Math.round(d.stackH || 0) };
  d.others.forEach((b, i) => { b.style.transform = room && i >= k && !(own && D.was !== 'collapse') ? `translateY(${shift}px)` : ''; });
  d.line.hidden = !(D.go === 'line' && k != null && !own);
  if (!d.line.hidden) {
    d.line.style.top = seam(d, k) - 1 + 'px'; d.line.style.left = g[0].left + 'px'; d.line.style.width = g[0].width + 'px';
  }
  d.slot.hidden = !(D.go === 'slot' && k != null && !(own && D.was !== 'collapse'));
  if (!d.slot.hidden) {
    const top = k < g.length ? g[k].top : g[g.length - 1].bottom + d.spacing;
    d.slot.style.top = top - 4 + 'px'; d.slot.style.left = g[0].left - 4 + 'px';
    d.slot.style.width = g[0].width + 8 + 'px'; d.slot.style.height = opens + 8 + 'px';
  }
  if (d.bands) d.bands.forEach((b, i) => b.classList.toggle('lab-band-live', i === k));
}
function moveDrag(e) {
  const d = drag, a = d.r.getBoundingClientRect();
  const x = e.clientX - a.left, y = e.clientY - a.top;
  if (d.ghost) d.ghost.style.transform = `translate(${x - d.off.x}px, ${y - d.off.y}px)`;
  const inside = e.clientX >= a.left && e.clientX <= a.right && e.clientY >= a.top && e.clientY <= a.bottom;
  const k = inside ? targetAt(d, y) : null;
  if (k !== d.gap) { d.gap = k; d.log.push(k); d.r._gapLog = d.log; d.r._gapAt.push([k, Math.round(y)]); render(d); }
}
function finishDrag(drop) {
  const d = drag; drag = null;
  endFlight(d); (d.flips || []).forEach((x) => x.cancel());
  const r = d.r, k = drop ? d.gap : null, all = blocksOf(r);
  const first = new Map(all.map((b) => [b, b.getBoundingClientRect()]));
  // Undo the drag's own drawing, then put the blocks where they go.
  d.others.forEach((b) => { b.classList.remove('lab-shifts'); b.style.transform = ''; });
  d.carried.forEach((b) => b.classList.remove('lab-carried'));
  r.classList.remove('lab-dragging');
  r.style.minBlockSize = '';
  d.line.remove(); d.slot.remove(); (d.bands || []).forEach((b) => b.remove());
  const moved = k != null && k !== d.at;
  if (moved) {
    pushUndo(r);
    const doc = r.querySelector('.bn-nb-doc'), ref = d.others[k] || null;
    d.carried.forEach((b) => doc.insertBefore(b, ref));
  }
  if (k != null) { all.forEach((b) => b.classList.toggle('bn-nb-in-selection', d.carried.includes(b))); r._anchor = blocksOf(r).indexOf(d.carried[0]); }
  else all.forEach((b) => b.classList.toggle('bn-nb-in-selection', d.pickedBefore.includes(b))); // a cancel: as it was
  measure(); readout();
  r._lastDrop = { moved, order: blocksOf(r).map((b) => b.querySelector('.lab-body').textContent.trim().slice(0, 18)) };
  const settle = D.drop === 'settle' && dur(150) > 0;
  const anims = [];
  // The others glide from where they were drawn to where they are (FLIP).
  if (settle) d.others.forEach((b) => {
    const was = first.get(b), now = b.getBoundingClientRect(), dy = was.top - now.top;
    if (Math.abs(dy) > 0.5) anims.push(b.animate([{ transform: `translateY(${dy}px)` }, { transform: 'none' }], { duration: dur(150), easing: 'ease-out' }));
  });
  if (!d.ghost || !settle) {
    if (d.ghost) d.ghost.remove();
    if (anims.length) landing = () => anims.forEach((x) => x.finish());
    return;
  }
  // The ghost lands on its block (a drop) or goes home (a cancel), then goes.
  const a = r.getBoundingClientRect(), to = d.carried[0].getBoundingClientRect();
  const pad = D.ghost === 'lifted' ? 6 : 0;
  const tx = to.left - a.left - pad, ty = to.top - a.top - pad;
  d.carried.forEach((b) => (b.style.visibility = 'hidden'));
  const arrive = D.ghost === 'label' ? { opacity: 0 } : { boxShadow: 'none' };
  const anim = d.ghost.animate([{ transform: d.ghost.style.transform }, { transform: `translate(${tx}px, ${ty}px)`, ...arrive }],
    { duration: dur(k == null ? 200 : 150), easing: 'ease-out', fill: 'forwards' });
  let done = false;
  landing = () => {
    if (done) return; done = true;
    anims.forEach((x) => x.finish()); anim.cancel();
    d.carried.forEach((b) => (b.style.visibility = '')); d.ghost.remove();
  };
  anim.finished.then(() => land(), () => {}); // a cancel is ours: land() did it
}
// ── The grip's menu (a lab switch, off by default) ────────────────────────
// A click (not a drag) on a grip opens Move Block Up, Move Block Down and
// Remove from Notebook (or Delete, for text): the single-pointer way to move a
// block that WCAG 2.5.7 asks for in a browser, where there is no menu bar
// (accessibility review, 6 Dec). Shipped strings and the shipped insert menu's
// look. A selection with gaps cannot be moved one step (the owner has not ruled
// what that means), so the two moves are greyed for it.
const MENU_WORDS = { up: 'Move Block Up', down: 'Move Block Down', remove: 'Remove from Notebook', del: 'Delete' };
let menu = null;
function closeMenu(refocus) {
  if (!menu) return;
  const m = menu; menu = null; m.el.remove();
  if (refocus) m.grip.focus?.();
}
function runOf(r) {
  const all = blocksOf(r), sel = selectedOf(r), idx = sel.map((b) => all.indexOf(b));
  const run = idx.length > 0 && idx.every((v, i) => i === 0 || v === idx[i - 1] + 1);
  return { all, sel, lo: idx[0], hi: idx[idx.length - 1], run };
}
function stepRun(r, up) {
  const { all, lo, hi, run } = runOf(r);
  if (!run || (up ? lo === 0 : hi === all.length - 1)) return;
  pushUndo(r);
  const doc = r.querySelector('.bn-nb-doc');
  // One step: the block beyond the run's end goes to its other side.
  if (up) doc.insertBefore(all[lo - 1], all[hi].nextSibling);
  else doc.insertBefore(all[hi + 1], all[lo]);
  measure(); readout();
}
function openMenu(r, grip) {
  closeMenu(false);
  const { all, sel, lo, hi, run } = runOf(r);
  if (!sel.length) return;
  const cards = sel.every((b) => b.classList.contains('lab-ev'));
  const rows = [
    { key: 'up', face: '\u2191', label: MENU_WORDS.up, off: !run || lo === 0, act: () => stepRun(r, true) },
    { key: 'down', face: '\u2193', label: MENU_WORDS.down, off: !run || hi === all.length - 1, act: () => stepRun(r, false) },
    { key: 'remove', face: '\u2212', label: cards ? MENU_WORDS.remove : MENU_WORDS.del, off: false,
      act: () => { pushUndo(r); selectedOf(r).forEach((b) => b.remove()); r._anchor = null; measure(); readout(); } },
  ];
  const el = document.createElement('ul');
  el.className = 'bn-nb-insert lab-menu'; el.setAttribute('role', 'menu'); el.tabIndex = -1;
  rows.forEach((row, k) => {
    const li = document.createElement('li'); li.setAttribute('role', 'presentation');
    const item = document.createElement('div');
    item.className = 'bn-nb-insert-row'; item.setAttribute('role', 'menuitem'); item.dataset.key = row.key;
    if (row.off) item.setAttribute('aria-disabled', 'true');
    item.innerHTML = '<span class="bn-nb-insert-face" aria-hidden="true"></span>';
    item.firstChild.textContent = row.face; item.append(row.label);
    item.addEventListener('mousemove', () => setActive(k));
    item.addEventListener('mousedown', (e) => { e.preventDefault(); choose(k); });
    li.appendChild(item); el.appendChild(li);
  });
  const a = r.getBoundingClientRect(), g = grip.getBoundingClientRect();
  el.style.left = g.right - a.left + 6 + 'px'; el.style.top = g.top - a.top + 'px';
  r.appendChild(el);
  menu = { el, rows, grip, at: -1, r };
  function setActive(k) {
    menu.at = k;
    el.querySelectorAll('[role="menuitem"]').forEach((x, i) => x.setAttribute('aria-selected', String(i === k)));
  }
  function choose(k) {
    const row = rows[k]; if (!row || row.off) return;
    closeMenu(true); row.act();
  }
  menu.setActive = setActive; menu.choose = choose;
  el.focus();
}
document.addEventListener('keydown', (e) => {
  if (!menu) return;
  const enabled = menu.rows.map((row, i) => (row.off ? -1 : i)).filter((i) => i >= 0);
  if (e.key === 'Escape') { e.preventDefault(); e.stopImmediatePropagation(); closeMenu(true); return; }
  if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
    e.preventDefault(); e.stopImmediatePropagation();
    const at = enabled.indexOf(menu.at), n = enabled.length;
    const next = e.key === 'ArrowDown' ? enabled[(at + 1 + n) % n] : enabled[at < 0 ? n - 1 : (at - 1 + n) % n];
    menu.setActive(next); return;
  }
  if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); e.stopImmediatePropagation(); menu.choose(menu.at); }
}, true);
document.addEventListener('pointerdown', (e) => { if (menu && !menu.el.contains(e.target)) closeMenu(false); }, true);
document.addEventListener('pointerdown', (e) => {
  const r = e.target.closest('.lab-root'); if (!r || e.button !== 0) return;
  if (e.target.closest('.lab-menu')) return; // the menu's own rows act on the selection
  // On the Mac a Control-click is the context click: it picks nothing.
  if (MAC && e.ctrlKey) return;
  const grip = e.target.closest('.lab-grip');
  land(); lastRoot = r;
  const mod = isMeta(e) ? 'toggle' : e.shiftKey ? 'extend' : null;
  if (!grip) {
    // A card holds no page text: Cmd- or Shift-click on its body picks it.
    const card = e.target.closest('.lab-ev > .lab-body');
    if (card && mod && !e.target.closest('input, textarea, button, a')) { e.preventDefault(); select(r, card.parentElement, mod); return; }
    // A plain click in the page's text clears the blocks; a modified one does
    // not, as in the Finder (review, 6 Dec).
    if (!e.target.closest('.lab-ctl') && !mod) { blocksOf(r).forEach((x) => x.classList.remove('bn-nb-in-selection')); r._anchor = null; }
    return;
  }
  e.preventDefault();
  grip.setPointerCapture(e.pointerId);
  const block = grip.closest('.lab-block');
  // As the Finder does, on the press: a plain press on a block not picked picks
  // it alone (the old selection goes at once, so a drag of it never looks like
  // a drag of them all); Shift extends from the anchor, so a Shift-drag carries
  // the run. A press inside the selection waits for the release, so the whole
  // selection can still be dragged (review, 6 Dec).
  if (mod === 'extend' || (!mod && !block.classList.contains('bn-nb-in-selection'))) select(r, block, mod);
  drag = { r, block, x0: e.clientX, y0: e.clientY, id: e.pointerId, mod, started: false };
});
// Near the window's edge (the sticky bar's bottom at the top), a drag scrolls
// the page, faster the closer it is, so a quote can be carried to a heading
// far above or below (HIG; review, 6 Dec). The targets are frozen relative to
// the page, so they hold while it scrolls.
const EDGE = 56;
function edgeSpeed(y) {
  const top = document.querySelector('.mk-bar').getBoundingClientRect().bottom;
  if (y < top + EDGE) return -Math.ceil((top + EDGE - y) / 4);
  if (y > innerHeight - EDGE) return Math.ceil((y - (innerHeight - EDGE)) / 4);
  return 0;
}
function autoscroll() {
  const d = drag;
  if (!d?.started || !d.lastE) { if (d) d.scrolling = false; return; }
  const v = edgeSpeed(d.lastE.clientY);
  if (!v) { d.scrolling = false; return; }
  scrollBy(0, v);
  moveDrag(d.lastE);
  requestAnimationFrame(autoscroll);
}
document.addEventListener('pointermove', (e) => {
  if (!drag || e.pointerId !== drag.id) return;
  drag.lastE = { clientX: e.clientX, clientY: e.clientY };
  // The deferred-class rule (docs/design-motion.md): nothing lifts on the
  // press; the drag starts on the first move past 4px.
  if (!drag.started) { if (Math.hypot(e.clientX - drag.x0, e.clientY - drag.y0) < 4) return; startDrag(e); }
  moveDrag(e);
  if (!drag.scrolling && edgeSpeed(e.clientY)) { drag.scrolling = true; requestAnimationFrame(autoscroll); }
});
document.addEventListener('pointerup', (e) => {
  if (!drag || e.pointerId !== drag.id) return;
  if (!drag.started) {
    const d = drag; drag = null;
    // With the menu on, a click inside a selection of several opens the menu
    // for all of them, as a block handle's menu (or a right-click on a Finder
    // selection) acts on the whole selection; otherwise a click narrows.
    const many = d.block.classList.contains('bn-nb-in-selection') && selectedOf(d.r).length > 1;
    if (!(D.menu && !d.mod && many)) select(d.r, d.block, d.mod);
    if (D.menu && !d.mod) openMenu(d.r, d.block.querySelector('.lab-grip'));
    return;
  }
  finishDrag(true);
});
// A drag that loses its pointer (capture lost, the window loses focus) goes
// home; a resize makes its frozen targets stale, so it does too (L1, L3).
const abandon = () => { if (drag?.started) finishDrag(false); else drag = null; };
document.addEventListener('pointercancel', abandon);
document.addEventListener('lostpointercapture', (e) => { if (drag && e.pointerId === drag.id) abandon(); });
addEventListener('blur', abandon);
addEventListener('resize', abandon);
/* Frames follow every pick, reorder and page swap, and a resize. */
roots().forEach((r) => {
  let queued = false;
  const redraw = () => { if (queued) return; queued = true; requestAnimationFrame(() => { queued = false; drawFrames(r); }); };
  new MutationObserver(redraw).observe(r, { subtree: true, childList: true, attributes: true, attributeFilter: ['class'] });
  addEventListener('resize', redraw);
  drawFrames(r);
});
let lastRoot = null;
document.addEventListener('keydown', (e) => {
  if (e.key === 'Escape' && drag?.started) { e.preventDefault(); finishDrag(false); return; }
  if (drag || e.target.closest?.('input, textarea, select, [contenteditable="true"]')) return;
  const r = lastRoot; if (!r) return;
  if (e.key === 'Escape') { blocksOf(r).forEach((x) => x.classList.remove('bn-nb-in-selection')); r._anchor = null; return; }
  if ((e.key === 'Delete' || e.key === 'Backspace') && selectedOf(r).length) {
    e.preventDefault(); land(); pushUndo(r); selectedOf(r).forEach((b) => b.remove()); r._anchor = null; measure(); readout(); return;
  }
  if (isMeta(e) && e.key.toLowerCase() === 'a' && selectedOf(r).length) {
    e.preventDefault();
    blocksOf(r).forEach((b) => b.classList.add('bn-nb-in-selection'));
    return;
  }
  if (isMeta(e) && !e.shiftKey && e.key.toLowerCase() === 'z' && r._undo?.length) {
    e.preventDefault(); land();
    const doc = r.querySelector('.bn-nb-doc');
    const { order, picked } = r._undo.pop();
    order.forEach((b) => doc.appendChild(b));
    // What was picked before the act is picked again, as the product's undo does.
    blocksOf(r).forEach((b) => b.classList.toggle('bn-nb-in-selection', picked.includes(b)));
    measure(); readout();
  }
});
// The page: the written one, or a pile of candidate quotes to sort (owner, 6 Dec).
const PAGES = { written: document.querySelector('.lab-root').innerHTML, pile: %PILE% };
document.getElementById('dg-page').addEventListener('change', (e) => {
  abandon(); land(); closeMenu(false);
  roots().forEach((r) => { r.innerHTML = PAGES[e.target.value]; r._undo = []; r._anchor = null; });
  measure(); readout();
});
for (const k of ['fit', 'rows']) document.getElementById('dg-' + k).addEventListener('input', (e) => dragSet(k, Number(e.target.value)));
for (const k of ['first', 'fly', 'menu']) document.getElementById('dg-' + k).addEventListener('change', (e) => dragSet(k, e.target.checked));
for (const k of ['ghost', 'was', 'go', 'drop', 'room']) document.getElementById('dg-' + k).addEventListener('change', (e) => { dragSet(k, e.target.value); root('.mk-dpresets button').forEach((b) => b.setAttribute('aria-pressed', 'false')); });
for (const k of ['ghostOp', 'srcOp']) document.getElementById('dg-' + k).addEventListener('input', (e) => dragSet(k, e.target.value));
for (const k of ['section', 'live']) document.getElementById('dg-' + k).addEventListener('change', (e) => dragSet(k, e.target.checked));
root('.mk-dpresets button').forEach((b) => b.addEventListener('click', () => dragPreset(b.dataset.p)));
dragSet('menu', false); dragSet('room', 'head'); dragSet('fit', 40); dragSet('rows', 10); dragSet('first', true); dragSet('fly', true);
dragPreset('built');
"""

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
<h1 class="mk">Notebook · the margin's + and grip (lab)</h1>
<p class="mk-sub">Hover a block to bring up its controls; hover each one for its own state. Presets and sliders change the grip, the gap and the + live, in light and dark. The page is the committed notebook: the shipped theme and notebook.css, with a real quote block captured from the lens (its words invented).</p>
<div class="mk-key"><span>Artefact: what would ship</span><span class="hatch">Commentary: why, and what to decide</span></div>
</div>
{BAR}
<p class="mk-read" id="readout"></p>
<div class="mk-frame"><div class="mk-title">Light</div><div class="mk-stage lab-root">{PAGE}</div></div>
<div class="mk-frame dark"><div class="mk-title">Dark</div><div class="mk-stage lab-root">{PAGE}</div></div>
{COMMENTARY}
<script>
{FRAMES_JS}
{JS.replace("%PRESETS%", json.dumps(PRESETS)).replace("%DRAG_JS%", DRAG_JS.replace("%DRAG_PRESETS%", json.dumps(DRAG_PRESETS)).replace("%PILE%", json.dumps(PILE)))}
</script>
</body>
</html>
"""

OUT.write_text(HTML, encoding="utf-8")
print(f"wrote {OUT.relative_to(ROOT)}")
