"""Generate notebook-pulse-lab.html: a lab for the Notebook lens row's "eaten"
pulse, before anything is built (owner, 8 Dec 2026): when something is added to
the notebook, its row in the sidebar should "blink and slightly grow and shrink
back to normal in an animation that shows they have 'eaten' this. It should be
very subtle, a tiny effect, fast and smooth and not overdone."

Two frames, the two surfaces the pulse lands on:

1. The Mac app's lens rail (SwiftUI `LensRail.swift`, the shipping sidebar),
   drawn in CSS from that file's numbers. Its glyphs are stand-ins for the SF
   Symbols the app uses (a web page cannot draw SF Symbols); its type is the
   system font, which on a Mac is SF Pro, so the label is real.
2. The report's tab bar in a browser: the shipped theme (tokens, palettes,
   organisms/global-nav.css), inlined from the tree.

The pulse itself is the lab's own: keyframes built from the sliders and played
with the Web Animations API, the mechanism the product will use on the web.

Run: .venv/bin/python docs/mockups/notebook-pulse-lab.gen.py
"""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(__file__).with_suffix("").with_suffix(".html")

THEME = [
    "bristlenose/theme/tokens.css",
    "bristlenose/theme/tokens-typography.css",
    "bristlenose/theme/colors/palette-default.css",
    "bristlenose/theme/colors/palette-edo.css",
    "bristlenose/theme/organisms/global-nav.css",
]


def inline(path: str) -> str:
    text = (ROOT / path).read_text(encoding="utf-8")
    return f"/* ════ {path} — lines 1–{text.count(chr(10)) + 1} ════ */\n{text}\n"


SHIPPED = "".join(inline(p) for p in THEME)

# Every word in the frames is a shipped string: the lens labels, from the
# English locale, as the tab bar (NavBar.tsx) and the rail (Tab.swift,
# common.nav.*) both read them.
NAV = json.loads((ROOT / "bristlenose/locales/en/common.json").read_text(encoding="utf-8"))["nav"]

# The rail's rows, in LensItem.lenses order, with the SF Symbol each draws.
# The SVGs are stand-ins drawn at the symbol's size, not the symbols.
_S = 'fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round"'
GLYPHS = {
    "project": f'<svg viewBox="0 0 16 16" {_S}><circle cx="8" cy="8" r="6"/><circle cx="8" cy="8" r="3"/>'
    '<circle cx="8" cy="8" r="0.6" fill="currentColor"/></svg>',
    "sessions": f'<svg viewBox="0 0 16 16" {_S}><circle cx="6" cy="5.5" r="2.3"/><path d="M1.8 13c.4-2.4 2.1-3.6 4.2-3.6s3.8 1.2 4.2 3.6"/>'
    '<circle cx="11" cy="5" r="1.9"/><path d="M11.2 8.9c1.7.1 2.8 1.2 3.1 3.1"/></svg>',
    "quotes": f'<svg viewBox="0 0 16 16" {_S}><path d="M2 3.5h12M5.5 7h8.5M5.5 10.5h8.5M2 14h12"/>'
    '<path d="M2.2 6.6v4.2" stroke-width="1.6"/></svg>',
    "codebook": f'<svg viewBox="0 0 16 16" {_S}><path d="M2 2.5h5.6l6.4 6.4-5.1 5.1L2.5 7.6z"/>'
    '<circle cx="5.2" cy="5.7" r="1"/></svg>',
    "signals": f'<svg viewBox="0 0 16 16" {_S}><rect x="1.8" y="1.8" width="12.4" height="12.4" rx="1.6"/>'
    '<path d="M6 1.8v12.4M10 1.8v12.4M1.8 6h12.4M1.8 10h12.4"/></svg>',
    "discussion": f'<svg viewBox="0 0 16 16" {_S}><path d="M8 2c3.6 0 6.3 2.3 6.3 5.2S11.6 12.4 8 12.4c-.7 0-1.3-.1-1.9-.2L3 14'
    'l.5-2.8C2.4 10.2 1.7 8.8 1.7 7.2 1.7 4.3 4.4 2 8 2z"/><path d="M6.6 5.8c.1-.8.7-1.3 1.5-1.3s1.4.5 1.4 1.2c0 1.1-1.4 1.2-1.4 2.2"/>'
    '<circle cx="8.1" cy="9.6" r="0.5" fill="currentColor"/></svg>',
    "notebook": f'<svg viewBox="0 0 16 16" {_S}><path d="M3.5 2h8.8a.7.7 0 0 1 .7.7v10.6a.7.7 0 0 1-.7.7H3.5'
    'a1 1 0 0 1-1-1V3a1 1 0 0 1 1-1z"/><path d="M5 2v12M7 5h4M7 7.5h4"/></svg>',
}
LENSES = ["project", "sessions", "quotes", "codebook", "signals", "discussion", "notebook"]
ACTIVE = "quotes"  # an add comes from the Quotes lens


def rail_row(lens: str) -> str:
    cls = "mac-row active" if lens == ACTIVE else "mac-row"
    attr = ' data-pulse-target="mac"' if lens == "notebook" else ""
    return (
        f'<div class="{cls}"{attr}><span class="mac-label">'
        f'<span class="mac-icon">{GLYPHS[lens]}</span><span class="mac-text">{NAV[lens]}</span>'
        "</span></div>"
    )


def tab(lens: str) -> str:
    cls = "bn-tab active" if lens == ACTIVE else "bn-tab"
    attr = ' data-pulse-target="web"' if lens == "notebook" else ""
    return f'<a class="{cls}"{attr} href="#">{NAV[lens]}</a>'


RAIL = "\n".join(rail_row(x) for x in LENSES)
TABS = "\n".join(tab(x) for x in LENSES)

TEMPLATE = r"""<!DOCTYPE html>
<html lang="en" data-color-theme="default">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Notebook pulse lab</title>
<style>
/* ════════════ The shipped theme, inlined by notebook-pulse-lab.gen.py ════════════ */
%%SHIPPED%%

/* ════════════ The lab's own chrome (not the product) ════════════ */
body {
    margin: 0;
    font-family: var(--bn-font-body);
    font-size: var(--bn-text-body);
    color: var(--bn-colour-text);
    background: var(--bn-colour-bg);
}
.lab-bar {
    position: sticky; top: 0; z-index: 10;
    display: flex; flex-wrap: wrap; gap: 0.5rem 1.25rem; align-items: center;
    padding: 0.6rem 1.25rem;
    background: light-dark(#f4f4f6, #1d1d20);
    border-bottom: 1px solid var(--bn-colour-border);
    font-size: var(--bn-text-caption);
}
.lab-bar fieldset { border: 0; margin: 0; padding: 0; display: flex; gap: 0.5rem; align-items: center; }
.lab-bar legend { float: left; margin-right: 0.35rem; color: var(--bn-colour-muted); }
.lab-send {
    font: inherit; font-weight: var(--bn-weight-emphasis);
    padding: 0.3rem 0.9rem; border-radius: var(--bn-radius-md);
    border: 0; color: #fff; background: var(--bn-colour-accent); cursor: pointer;
}
.lab-key { font-family: var(--bn-font-mono); color: var(--bn-colour-muted); }
.lab-rm-note { display: none; color: var(--bn-colour-muted); }
@media (prefers-reduced-motion: reduce) { .lab-rm-note { display: inline; } }
.lab-main { padding: 1.25rem; display: grid; gap: 1.25rem; max-width: 1180px; }
.lab-key-row { font-size: var(--bn-text-caption); color: var(--bn-colour-muted); display: flex; gap: 1.5rem; }
.lab-key-row b { color: var(--bn-colour-text); font-weight: var(--bn-weight-emphasis); }

.lab-tuner { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: 1rem 2rem;
    font-size: var(--bn-text-caption); }
.lab-presets { grid-column: 1 / -1; display: flex; flex-wrap: wrap; gap: 0.4rem; }
.lab-presets button {
    font: inherit; padding: 0.25rem 0.7rem; border-radius: var(--bn-radius-pill);
    border: 1px solid var(--bn-colour-border); background: var(--bn-colour-bg); color: var(--bn-colour-text);
    cursor: pointer;
}
.lab-presets button[aria-pressed="true"] { border-color: var(--bn-colour-accent); color: var(--bn-colour-accent); }
.lab-sliders { display: grid; grid-template-columns: max-content minmax(8rem, 1fr) 4.5rem; gap: 0.35rem 0.75rem;
    align-items: center; }
.lab-sliders output { font-family: var(--bn-font-mono); text-align: right; }
.lab-sliders select { font: inherit; }
.lab-readout { font-family: var(--bn-font-mono); font-size: var(--bn-text-micro); white-space: pre;
    background: light-dark(#f6f7f8, #1a1a1d); border: 1px solid var(--bn-colour-border);
    border-radius: var(--bn-radius-md); padding: 0.6rem 0.8rem; overflow: auto; margin: 0; }

/* The artefact frames: real pixels only, no words that are not the product's. */
.lab-frames { display: grid; grid-template-columns: max-content minmax(0, 1fr); gap: 1.25rem; align-items: start; }
.lab-frame { border: 1px solid var(--bn-colour-border); border-radius: 10px; overflow: hidden; }
.lab-frame-bar { font-size: var(--bn-text-micro); font-family: var(--bn-font-mono); color: var(--bn-colour-muted);
    padding: 0.3rem 0.7rem; border-bottom: 1px solid var(--bn-colour-border);
    background: light-dark(#fafafa, #202023); }

/* ── Frame 1: the Mac lens rail, from LensRail.swift (VStack spacing 1; row
   padding 4 pt × 8 pt; 6 pt continuous corner; accent at 14 % behind the
   active row; active icon tinted, label medium; others secondary). The colours
   are AppKit's system colours in each appearance; the ground is the sidebar's
   material as it reads over a plain desktop. */
.mac-sidebar {
    width: 220px; padding: 6px 8px 14px;
    background: light-dark(#ebeaee, #2a292d);
    font: 13px/16px -apple-system, BlinkMacSystemFont, system-ui, sans-serif;
    --mac-primary: light-dark(rgb(0 0 0 / 0.85), rgb(255 255 255 / 0.85));
    --mac-secondary: light-dark(rgb(0 0 0 / 0.5), rgb(255 255 255 / 0.55));
    --mac-accent: light-dark(#007aff, #0a84ff);
    color: var(--mac-secondary);
    display: flex; flex-direction: column; gap: 1px;
}
.mac-row { padding: 4px 8px; border-radius: 6px; }
.mac-row.active { background: color-mix(in srgb, var(--mac-accent) 14%, transparent); }
.mac-label { display: inline-flex; align-items: center; gap: 6px; transform-origin: 0 50%; }
.mac-icon { width: 18px; height: 16px; display: inline-flex; justify-content: center; color: var(--mac-secondary); }
.mac-icon svg { width: 15px; height: 15px; }
.mac-text { color: var(--mac-secondary); }
.mac-row.active .mac-icon { color: var(--mac-accent); }
.mac-row.active .mac-text { color: var(--mac-primary); font-weight: 500; }

/* ── Frame 2: the report's tab bar, the shipped .bn-tab (organisms/global-nav.css). */
.web-page { padding: 0.75rem 1.25rem 0; background: var(--bn-colour-bg); }
.web-page .bn-global-nav { margin-bottom: 0.75rem; }
.bn-tab { transform-origin: 50% 50%; }

/* ── Commentary: hatched edge, plain text ground (bn-mockup §4). */
.lab-commentary {
    border: 7px solid transparent; border-left: 3px solid var(--bn-colour-muted);
    background: linear-gradient(var(--bn-colour-bg), var(--bn-colour-bg)) padding-box,
                repeating-linear-gradient(135deg, light-dark(#e4e4e7, #34343a) 0 5px, transparent 5px 10px) border-box;
    padding: 0.5rem 1.25rem 1rem;
    font-size: var(--bn-text-caption); line-height: 1.5; max-width: 72rem;
}
.lab-commentary .lab-tag { font-family: var(--bn-font-mono); font-size: var(--bn-text-micro);
    color: var(--bn-colour-muted); letter-spacing: 0.04em; text-transform: uppercase; }
.lab-commentary h2 { font-size: var(--bn-text-label); margin: 1.1rem 0 0.4rem; }
.lab-commentary table { border-collapse: collapse; width: 100%; }
.lab-commentary th, .lab-commentary td { text-align: left; vertical-align: top; padding: 0.3rem 0.6rem 0.3rem 0;
    border-bottom: 1px solid var(--bn-colour-border); }
.lab-commentary th { font-weight: var(--bn-weight-emphasis); }
.lab-commentary code { font-family: var(--bn-font-mono); font-size: 0.95em; }
</style>
</head>
<body>
<div class="lab-bar">
  <button type="button" class="lab-send" id="send">Send to Notebook</button>
  <span class="lab-key">or press n</span>
  <label><input type="checkbox" id="repeat"> repeat every 1.5 s</label>
  <fieldset><legend>Scheme</legend>
    <label><input type="radio" name="scheme" value="auto" checked> auto</label>
    <label><input type="radio" name="scheme" value="light"> light</label>
    <label><input type="radio" name="scheme" value="dark"> dark</label>
  </fieldset>
  <fieldset><legend>Palette</legend>
    <label><input type="radio" name="palette" value="default" checked> default</label>
    <label><input type="radio" name="palette" value="edo"> edo</label>
  </fieldset>
  <label><input type="checkbox" id="reduce"> Reduce Motion</label>
  <span class="lab-rm-note">This Mac has Reduce Motion on, so the page plays the reduced version whatever the box says.</span>
</div>

<main class="lab-main">
  <div class="lab-key-row"><span><b>Framed</b>: the product's pixels, nothing else</span>
    <span><b>Hatched</b>: commentary, not the product</span></div>

  <div class="lab-frames">
    <div class="lab-frame">
      <div class="lab-frame-bar">Mac · lens rail (LensRail.swift) · glyphs are stand-ins</div>
      <div class="mac-sidebar">
%%RAIL%%
      </div>
    </div>
    <div class="lab-frame">
      <div class="lab-frame-bar">Browser · report tab bar (global-nav.css)</div>
      <div class="web-page"><nav class="bn-global-nav">
%%TABS%%
      </nav></div>
    </div>
  </div>

  <div class="lab-tuner">
    <div class="lab-presets" id="presets"></div>
    <div class="lab-sliders">
      <label for="scale">Grow to</label><input id="scale" type="range" min="1" max="1.2" step="0.01"><output for="scale"></output>
      <label for="dur">Duration</label><input id="dur" type="range" min="80" max="600" step="10"><output for="dur"></output>
      <label for="peak">Peak at</label><input id="peak" type="range" min="0.1" max="0.6" step="0.05"><output for="peak"></output>
      <label for="settle">Settle</label>
      <select id="settle"><option value="ease-out">ease-out (house enter)</option>
        <option value="ease-in-out">ease-in-out</option><option value="spring">spring (dips below rest)</option></select><span></span>
      <label for="under">Dip below rest</label><input id="under" type="range" min="0" max="0.05" step="0.005"><output for="under"></output>
      <label for="bright">Brighten</label><input id="bright" type="range" min="0" max="1" step="0.05"><output for="bright"></output>
      <label for="moves">What grows (Mac)</label>
      <select id="moves"><option value="both">icon and label</option><option value="icon">icon only</option></select><span></span>
      <label for="rm">Reduce Motion shows</label>
      <select id="rm"><option value="highlight">the brighten only, no movement</option>
        <option value="nothing">nothing</option></select><span></span>
    </div>
    <pre class="lab-readout" id="readout"></pre>
  </div>

  <section class="lab-commentary">
    <div class="lab-tag">Commentary</div>
    <h2>What the pulse is for</h2>
    <p>The researcher adds a quote from the Quotes lens; the quote stays where it is (its button turns to
    the in-notebook state) and nothing else says where it went. The Notebook row answers that: one small
    gulp on the destination, once per add, never on a remove or a refusal. It is an <em>acknowledge</em>
    in <code>docs/design-motion.md</code> §4.2 terms, on the destination rather than the source.</p>

    <h2>Prior art (Apple and Mac apps)</h2>
    <table>
      <tr><th>Where</th><th>What it does</th><th>Numbers</th></tr>
      <tr><td>SF Symbols <b>Bounce</b> (<code>symbolEffect(.bounce)</code>, macOS 14+)</td>
        <td>The system's own word for "this just happened" on an icon. Discrete: one bounce per value change,
        nothing to clear afterwards. Icon only: the label does not move.</td>
        <td>Apple publishes no duration or scale. Not measured here. The "SF-like" preset is an
        approximation; on the Mac the real effect can be compared in the app.</td></tr>
      <tr><td>Dock, Downloads stack</td>
        <td>Jumps once when Safari or Mail finishes a download: the canonical "it went there", on the
        destination. The app only reports completion; the system draws the jump.</td>
        <td>Not measured. Large and slow next to a sidebar row: the register to borrow, not the size.</td></tr>
      <tr><td>Safari, Downloads button</td>
        <td>The download is drawn travelling to the toolbar button, so the eye is led to the destination.</td>
        <td>Not measured. A flight across the window is more than this needs: the quote does not leave.</td></tr>
      <tr><td>Mail, moving to a mailbox; Finder, a drop on a sidebar item</td>
        <td>Nothing on the destination after the move; the mailbox only lights while a drag is over it.</td>
        <td>From memory, not rechecked on 8 Dec 2026. Silence is also native: the pulse must be small enough
        not to feel un-Mac.</td></tr>
      <tr><td>Music, Add to Library</td>
        <td>The cue is at the source: the + becomes a tick. Bristlenose already does this (the card's
        button changes state).</td><td>—</td></tr>
    </table>

    <h2>House motion it must agree with</h2>
    <table>
      <tr><th>Source</th><th>Rule or value</th></tr>
      <tr><td><code>design-motion.md</code> §4.2 Acknowledge</td>
        <td>Momentary displacement and return; fast ease-out peak, natural decay; 120–400 ms.</td></tr>
      <tr><td>K2 badge accept (shipped, <code>atoms/badge.css</code>)</td>
        <td>brightness 1.35 → 1 over 400 ms ease-out: the one shipped "brighten" acknowledgement.</td></tr>
      <tr><td>K1 star, M8 counter (proposed, not built)</td>
        <td>scale 1 → 1.15 → 1 in 200 ms; 1 → 1.05 → 1 in 150 ms. The two brackets for "a small thing
        grows".</td></tr>
      <tr><td>Named easing</td><td>Standard enter <code>cubic-bezier(0, 0, 0.2, 1)</code>; the settle uses the
        same, or ease-in-out.</td></tr>
      <tr><td>Reduced motion (§2 principle 5; the arrival flash)</td>
        <td>No movement at all. A colour change is what reduced motion replaces movement with (the arrival
        flash keeps its fade for that reason), so "brighten only" is the house fallback; "nothing" is the
        quieter one.</td></tr>
    </table>

    <h2>Chosen: Gulp (owner, 8 Dec 2026), and how it is built</h2>
    <p>One seam: <code>setInNotebook</code> (<code>NotebookToggle.tsx</code>) is where every add from outside
    the notebook succeeds: the card's button, <code>n</code>, the Quotes menu and the context menu all reach it,
    so any later trigger gets the pulse for free. It fires once per add (a selection of five is one gulp, when
    the first lands), and not on a remove, a refusal, or "already in the notebook". On the web the Notebook
    tab is marked with <code>markGulp</code> and plays the design system's gulp (<code>atoms/gulp.css</code>, the <code>--bn-gulp-*</code> tokens); in the Mac app the page tells the app with one
    bridge message and the rail's row plays the same curve with <code>.gulp()</code> (<code>Gulp.swift</code>), under the
    system's Reduce Motion. Under Reduce Motion both show the brighten only (60 %, 300 ms), the lab's default fallback.</p>
  </section>
</main>

<script>
"use strict";
const PRESETS = {
  "Whisper":          { scale: 1.04, dur: 180, peak: 0.35, settle: "ease-out",    under: 0,     bright: 0.4, moves: "both" },
  "Gulp":             { scale: 1.06, dur: 220, peak: 0.3,  settle: "ease-out",    under: 0,     bright: 0,   moves: "both" },
  "Gulp + brighten":  { scale: 1.06, dur: 260, peak: 0.3,  settle: "ease-out",    under: 0,     bright: 0.6, moves: "both" },
  "Swallow (spring)": { scale: 1.07, dur: 340, peak: 0.3,  settle: "spring",      under: 0.015, bright: 0.4, moves: "both" },
  "Star bracket":     { scale: 1.15, dur: 200, peak: 0.4,  settle: "ease-in-out", under: 0,     bright: 0,   moves: "both" },
  "Brighten only":    { scale: 1,    dur: 400, peak: 0.1,  settle: "ease-out",    under: 0,     bright: 1,   moves: "both" },
  "SF-like bounce":   { scale: 1.1,  dur: 420, peak: 0.35, settle: "spring",      under: 0.03,  bright: 0,   moves: "icon" },
};
const ENTER = "cubic-bezier(0, 0, 0.2, 1)";
const $ = (id) => document.getElementById(id);
const fields = ["scale", "dur", "peak", "settle", "under", "bright", "moves", "rm"];
const fmt = { scale: (v) => "×" + (+v).toFixed(2), dur: (v) => v + " ms", peak: (v) => Math.round(v * 100) + " %",
  under: (v) => (+v).toFixed(3), bright: (v) => Math.round(v * 100) + " %" };

function params() {
  const p = {};
  for (const f of fields) { const el = $(f); p[f] = el.type === "range" ? +el.value : el.value; }
  return p;
}

function rgb(cssColour, ctx) {
  const probe = document.createElement("span");
  probe.style.color = cssColour;
  ctx.appendChild(probe);
  const m = getComputedStyle(probe).color.match(/[\d.]+/g).map(Number);
  probe.remove();
  return { r: m[0], g: m[1], b: m[2], a: m.length > 3 ? m[3] : 1 };
}
const mix = (a, b, t) => `rgb(${a.r + (b.r - a.r) * t} ${a.g + (b.g - a.g) * t} ${a.b + (b.b - a.b) * t} / ${a.a + (b.a - a.a) * t})`;

/* Offsets and scales of the curve: rest → peak → (dip) → rest. */
function curve(p) {
  const pts = [{ offset: 0, s: 1, lit: 0, easing: ENTER }];
  const settleEase = p.settle === "ease-in-out" ? "ease-in-out" : ENTER;
  if (p.settle === "spring" && p.under > 0) {
    pts.push({ offset: p.peak, s: p.scale, lit: 1, easing: "ease-in-out" });
    pts.push({ offset: p.peak + (1 - p.peak) * 0.55, s: 1 - p.under, lit: 0.35, easing: "ease-in-out" });
  } else {
    pts.push({ offset: p.peak, s: p.scale, lit: 1, easing: settleEase });
  }
  pts.push({ offset: 1, s: 1, lit: 0 });
  return pts;
}

function play(el, p, rest, lit, colourProp, moving) {
  const frames = curve(p).map((k) => {
    const f = { offset: k.offset };
    if (k.easing) f.easing = k.easing;
    if (moving) f.transform = `scale(${k.s})`;
    if (rest) f[colourProp] = mix(rest, lit, k.lit * p.bright);
    return f;
  });
  el.animate(frames, { duration: p.dur });
}

function reduced() {
  return $("reduce").checked || matchMedia("(prefers-reduced-motion: reduce)").matches;
}

function fire() {
  const p = params();
  const rm = reduced();
  document.querySelectorAll("[data-pulse-target], [data-pulse-target] *").forEach((el) => el.getAnimations().forEach((a) => a.cancel()));
  if (rm && p.rm === "nothing") return;
  const moving = !rm && p.scale !== 1;
  // Under Reduce Motion: no movement, only the brighten (at least a full one, at least 300 ms).
  const lit = rm ? { ...p, bright: Math.max(p.bright, 0.6), dur: Math.max(p.dur, 300) } : p;

  // Mac: the row grows (icon and label, or the icon), and lifts toward the
  // active row's colours: icon toward the accent, label toward primary.
  const row = document.querySelector('[data-pulse-target="mac"]');
  const side = row.closest(".mac-sidebar");
  const icon = row.querySelector(".mac-icon"), text = row.querySelector(".mac-text");
  if (moving) play(p.moves === "icon" ? icon : row.querySelector(".mac-label"), p, null, null, "", true);
  if (lit.bright > 0) {
    const secondary = rgb("var(--mac-secondary)", side);
    play(icon, lit, secondary, rgb("var(--mac-accent)", side), "color", false);
    play(text, lit, secondary, rgb("var(--mac-primary)", side), "color", false);
  }

  // Web: the tab grows and lifts from muted toward the accent.
  const tab = document.querySelector('[data-pulse-target="web"]');
  if (moving) play(tab, p, null, null, "", true);
  if (lit.bright > 0) play(tab, lit, rgb("var(--bn-colour-muted)", tab.parentElement), rgb("var(--bn-colour-accent)", tab.parentElement), "color", false);
}

function readout() {
  const p = params();
  const pts = curve(p);
  const css = "@keyframes bn-gulp {\n" + pts.map((k) =>
    `  ${Math.round(k.offset * 100)}% { transform: scale(${+k.s.toFixed(3)});` +
    (p.bright > 0 ? ` /* lit ${Math.round(k.lit * p.bright * 100)} % */` : "") +
    (k.easing ? ` animation-timing-function: ${k.easing};` : "") + " }").join("\n") + "\n}";
  $("readout").textContent = JSON.stringify(p) + "\n\nduration " + p.dur + "ms\n" + css;
  for (const f of fields) { const o = document.querySelector(`output[for="${f}"]`); if (o) o.textContent = fmt[f] ? fmt[f]($(f).value) : $(f).value; }
  $("under").disabled = p.settle !== "spring";
}

function apply(name) {
  const p = PRESETS[name];
  for (const [k, v] of Object.entries(p)) $(k).value = v;
  document.querySelectorAll("#presets button").forEach((b) => b.setAttribute("aria-pressed", String(b.textContent === name)));
  readout();
  fire();
}

const presetsEl = $("presets");
for (const name of Object.keys(PRESETS)) {
  const b = document.createElement("button");
  b.type = "button"; b.textContent = name; b.setAttribute("aria-pressed", "false");
  b.addEventListener("click", () => apply(name));
  presetsEl.appendChild(b);
}
for (const f of fields) $(f).addEventListener("input", () => {
  document.querySelectorAll("#presets button").forEach((b) => b.setAttribute("aria-pressed", "false"));
  readout();
});
for (const f of ["scale", "dur", "peak", "settle", "under", "bright", "moves"]) $(f).addEventListener("change", fire);
$("send").addEventListener("click", fire);
document.addEventListener("keydown", (e) => {
  if (e.key === "n" && !e.metaKey && !e.ctrlKey && !e.altKey && !(e.target instanceof HTMLInputElement && e.target.type !== "range" && e.target.type !== "checkbox" && e.target.type !== "radio")) fire();
});
document.querySelectorAll('a[href="#"]').forEach((a) => a.addEventListener("click", (e) => e.preventDefault()));
let timer = null;
$("repeat").addEventListener("change", (e) => {
  clearInterval(timer);
  timer = e.target.checked ? setInterval(fire, 1500) : null;
});
document.querySelectorAll('input[name="scheme"]').forEach((r) => r.addEventListener("change", () => {
  if (r.value === "auto") document.documentElement.removeAttribute("data-theme");
  else document.documentElement.setAttribute("data-theme", r.value);
  document.querySelector(".mac-sidebar").style.colorScheme = r.value === "auto" ? "" : r.value;
}));
document.querySelectorAll('input[name="palette"]').forEach((r) => r.addEventListener("change", () => {
  document.documentElement.setAttribute("data-color-theme", r.value);
}));
apply("Gulp");
</script>
</body>
</html>
"""


def main() -> None:
    html = TEMPLATE.replace("%%SHIPPED%%", SHIPPED).replace("%%RAIL%%", RAIL).replace("%%TABS%%", TABS)
    OUT.write_text(html, encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
