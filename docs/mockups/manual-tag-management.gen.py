#!/usr/bin/env python3
"""Generate docs/mockups/manual-tag-management.html.

The Codebook lens's Manual tags page, playable: select several tags (click, Shift-click for a
range in reading order, Command-click to add or remove one, within a group and across groups),
drag the selection onto another group, onto New group, or onto a tag to merge, delete it, and
take any of those back with Edit ▸ Undo (⌘Z). Plan: docs/design-manual-tag-management.md
(4 Dec 2026).

Shipped CSS is read from the tree, each block headed with its path and line range. The markup is
the shipped markup of `CodebookGroupColumn`, `TagRow`, `Badge` (deletable), `MicroBar`,
`NewGroupPlaceholder`, `Dialog` and `ConfirmDialog`, written out by hand from
frontend/src/components/CodebookAuthoring.tsx as of 4 Dec 2026 (the floor page has no capture).
Every new rule sits under one "NEW" heading and uses tokens only. Shipped words come from the en
locale by key; words that are not shipped yet are listed in the page's string plan and named in
the frame's chrome bar.

    .venv/bin/python docs/mockups/manual-tag-management.gen.py
"""

from __future__ import annotations

import html
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "docs/mockups/manual-tag-management.html"
THEME = ROOT / "bristlenose/theme"
CSS_FILES = [
    "tokens.css",
    "tokens-typography.css",
    "tokens-desktop.css",
    "colors/palette-default.css",
    "colors/palette-edo.css",
    "atoms/badge.css",
    "atoms/icon.css",
    "atoms/button.css",
    "atoms/bar.css",
    "atoms/interactive.css",
    "atoms/modal.css",
    "atoms/section-heading.css",
    "organisms/codebook-panel.css",
    "organisms/codebook-v2.css",
]
COMMON = json.loads((ROOT / "bristlenose/locales/en/common.json").read_text(encoding="utf-8"))
DESKTOP = json.loads((ROOT / "bristlenose/locales/en/desktop.json").read_text(encoding="utf-8"))
E = html.escape


def look(tree: object, path: str) -> str:
    node = tree
    for part in path.split("."):
        node = node[part]  # type: ignore[index]
    return str(node)


def css_block(rel: str) -> str:
    text = (THEME / rel).read_text(encoding="utf-8")
    n = text.count("\n") + 1
    return f"/* ════ bristlenose/theme/{rel} — lines 1–{n} ════ */\n{text}\n"


# Shipped words, by key. The page script reads these; nothing in a frame is typed here.
SHIPPED_COMMON = [
    "codebook.yourTags",
    "codebook.addTag",
    "codebook.addSubtitle",
    "codebook.total",
    "codebook.newGroup",
    "codebook.uncategorised",
    "codebook.uncategorisedSubtitle",
    "codebook.deleteTagTitle",
    "codebook.tagOnQuotes_one",
    "codebook.tagOnQuotes_other",
    "codebook.tagProposalsDiscarded_one",
    "codebook.tagProposalsDiscarded_other",
    "codebook.deleteGroupTitle",
    "codebook.tagsWillMove_one",
    "codebook.tagsWillMove_other",
    "codebook.deleteGroup",
    "codebook.deleteGroupAriaLabel",
    "codebook.mergeTitle",
    "codebook.mergeBody",
    "codebook.merge",
    "buttons.delete",
    "buttons.cancel",
]
SHIPPED_DESKTOP = [
    "menu.edit.undo",
    "menu.edit.redo",
    "menu.codes.createCodeGroup",
    "menu.codes.createCode",
    "menu.codes.renameCodeGroup",
    "menu.codes.deleteCodeGroup",
    "menu.codes.renameCode",
    "menu.codes.deleteCode",
    "menu.quotes.clearSelection",
]
SHIPPED = {k: look(COMMON, k) for k in SHIPPED_COMMON}
SHIPPED.update({k: look(DESKTOP, k) for k in SHIPPED_DESKTOP})

# Words that are not shipped. Each is drawn where it would sit and listed in the string plan.
# Proposed key → (English, where it sits).
NEW_STRINGS = {
    "undo.undo.deleteCode": ("Undo Delete Code", "Edit menu, after deleting one tag"),
    "undo.undo.deleteCodes": ("Undo Delete Codes", "Edit menu, after deleting several"),
    "undo.undo.deleteCodeGroup": ("Undo Delete Code Group", "Edit menu, after deleting a group"),
    "undo.undo.moveCode": ("Undo Move Code", "Edit menu, after a drag of one tag"),
    "undo.undo.moveCodes": ("Undo Move Codes", "Edit menu, after a drag of several"),
    "undo.undo.mergeCodes": ("Undo Merge Codes", "Edit menu, after a merge"),
    "undo.redo.*": ("Redo Delete Code, …", "the six above, as Redo"),
    "menu.codes.deleteCodes": ("Delete Codes", "Codes menu, when more than one is selected"),
    "menu.codes.mergeCodes": ("Merge Codes…", "Codes menu, live with two or more selected"),
    "menu.edit.selectAll": ("Select All", "Edit menu (Apple's own item; the report wires it)"),
    "codebook.deleteTagsTitle": ("Delete {{count}} tags?", "only if delete confirmations stay"),
    "codebook.mergeManyTitle": ("Merge {{count}} tags into one?", "the merge dialog, 3+ tags"),
    "codebook.mergeKeep": ("Keep", "the merge dialog, above the radio list"),
    "codebook.mergeBodyUndoable": (
        "All quotes tagged <strong>{{source}}</strong> will be retagged "
        "<strong>{{target}}</strong>.",
        "mergeBody without its last sentence, once merge is undoable",
    ),
}

STRING_ROWS = "\n".join(
    f"<tr><td><code>{E(k)}</code></td><td>{E(v[0])}</td><td>{E(v[1])}</td></tr>"
    for k, v in NEW_STRINGS.items()
)

CSS = "".join(css_block(rel) for rel in CSS_FILES)

NEW_CSS = """
/* ════ NEW — proposed for this plan; tokens only ════ */

/* The multi-drag ghost: the shipped single-badge ghost plus a count, Finder's idiom. */
.drag-ghost-stack { position: fixed; top: -200px; left: -200px; pointer-events: none; }
.drag-ghost-stack .drag-ghost { position: relative; display: inline-block; }
.drag-ghost-stack .drag-ghost + .drag-ghost {
  position: absolute; left: 4px; top: 4px; z-index: -1; opacity: .55;
}
.drag-ghost-count {
  position: absolute; right: -10px; top: -9px; min-width: 18px; height: 18px;
  padding: 0 5px; border-radius: var(--bn-radius-pill); box-sizing: border-box;
  background: var(--bn-colour-accent); color: #fff; font: var(--bn-weight-emphasis)
  var(--bn-text-micro)/18px var(--bn-font-body); text-align: center;
}

/* The merge-target picker: a radio list in the shipped merge dialog. */
.merge-keep { text-align: left; margin: 0 0 var(--bn-space-md); }
.merge-keep-label { font-size: var(--bn-text-caption); color: var(--bn-colour-muted);
  margin: 0 0 var(--bn-space-xs); }
.merge-keep label { display: flex; align-items: center; gap: var(--bn-space-sm);
  padding: 2px 0; cursor: default; }
.merge-keep .badge { font-size: var(--bn-text-label); }
"""

PAGE_CSS = """
/* ════ Mockup chrome — not product ════ */
html { color-scheme: light dark; }
html.scheme-light { color-scheme: light; }
html.scheme-dark { color-scheme: dark; }
body { margin: 0; font-family: var(--bn-font-body); background: var(--bn-colour-bg);
  color: var(--bn-colour-text); font-size: var(--bn-text-body); }
.mk-wrap { max-width: 1180px; margin: 0 auto; padding: 0 24px 80px; }
.mk-bar { position: sticky; top: 0; z-index: 500; display: flex; gap: 18px; flex-wrap: wrap;
  align-items: center; padding: 8px 24px; font: 12px/1.4 var(--bn-font-mono);
  background: light-dark(#f2f2f0, #202020); border-bottom: 1px solid var(--bn-colour-border); }
.mk-bar label { display: inline-flex; gap: 4px; align-items: center; }
.mk-bar select, .mk-bar button { font: inherit; }
.mk-h1 { font-size: 22px; margin: 26px 0 4px; }
.mk-sub { color: var(--bn-colour-muted); margin: 0 0 18px; max-width: 72ch; }
.mk-key { display: flex; gap: 22px; font: 12px var(--bn-font-mono); margin: 0 0 18px; }
.mk-key span::before { content: ""; display: inline-block; width: 14px; height: 10px;
  margin-right: 6px; vertical-align: -1px; border: 1px solid var(--bn-colour-border); }
.mk-key .k-art::before { background: var(--bn-colour-bg); }
.mk-key .k-com::before { background: repeating-linear-gradient(135deg,
  light-dark(#d9d4c7,#4a463d) 0 3px, transparent 3px 6px); }

/* The artefact frame: a window, chrome bar names what is drawn. */
.mk-frame { border: 1px solid var(--bn-colour-border); border-radius: 10px; overflow: hidden;
  box-shadow: 0 6px 24px light-dark(rgba(0,0,0,.08), rgba(0,0,0,.5)); }
.mk-chrome { display: flex; gap: 10px; align-items: center; padding: 6px 12px;
  font: 11px/1.4 var(--bn-font-mono); color: var(--bn-colour-muted);
  background: light-dark(#ececec, #2a2a2a); border-bottom: 1px solid var(--bn-colour-border); }
.mk-chrome .dots { letter-spacing: 2px; color: light-dark(#bbb,#555); }
.mk-chrome .flag { margin-left: auto; color: light-dark(#8a5a00, #e0b35a); }

/* The native menu bar, drawn approximately (it is AppKit, not the web view). */
.mk-menubar { display: flex; gap: 2px; padding: 2px 10px; position: relative;
  font: 13px/22px -apple-system, system-ui, sans-serif;
  background: light-dark(rgba(246,246,246,.95), rgba(40,40,40,.95));
  border-bottom: 1px solid var(--bn-colour-border); }
.mk-menu { position: relative; }
.mk-menu > button { all: unset; padding: 0 9px; border-radius: 4px; cursor: default; }
.mk-menu.open > button { background: light-dark(rgba(0,0,0,.1), rgba(255,255,255,.16)); }
.mk-menu ul { display: none; position: absolute; top: 24px; left: 0; z-index: 400;
  min-width: 250px; margin: 0; padding: 5px; list-style: none; border-radius: 8px;
  background: light-dark(rgba(246,246,246,.98), rgba(44,44,46,.98));
  box-shadow: 0 8px 28px rgba(0,0,0,.25); border: 1px solid var(--bn-colour-border); }
.mk-menu.open ul { display: block; }
.mk-menu li { display: flex; justify-content: space-between; gap: 24px; padding: 0 10px;
  border-radius: 5px; white-space: nowrap; }
.mk-menu li:not(.off):not(.sep):hover { background: #0a64d8; color: #fff; }
.mk-menu li.off { color: light-dark(#aaa, #666); }
.mk-menu li.sep { height: 1px; margin: 4px 8px; padding: 0;
  background: var(--bn-colour-border); }
.mk-menu li kbd { font: inherit; opacity: .6; }
.mk-menu li.new::after { content: "new"; font: 10px var(--bn-font-mono);
  color: light-dark(#8a5a00, #e0b35a); }

.mk-view { padding: 20px 24px 28px; background: var(--bn-colour-bg); position: relative; }
.mk-view .pg-title { font-size: var(--bn-text-title); font-weight: var(--bn-weight-strong);
  margin: 0 0 var(--bn-space-md); }
/* The shipped overlay is fixed to the viewport; inside a frame it covers the frame. */
.mk-view .bn-overlay { position: absolute; }

/* Commentary: hatched edge band, never behind text. */
.mk-com { margin: 18px 0 34px; padding: 14px 18px; font-size: 14px; line-height: 1.5;
  border: 7px solid transparent; border-left: 3px solid light-dark(#b9ad8f, #7a6f55);
  background: linear-gradient(var(--bn-colour-bg), var(--bn-colour-bg)) padding-box,
    repeating-linear-gradient(135deg, light-dark(#e3ddcd,#3d3a32) 0 5px,
    transparent 5px 10px) border-box; }
.mk-com h3 { font: 600 12px var(--bn-font-mono); text-transform: uppercase;
  letter-spacing: .06em; color: var(--bn-colour-muted); margin: 0 0 8px; }
.mk-com p, .mk-com li { max-width: 80ch; }
.mk-com table { border-collapse: collapse; font-size: 13px; margin: 6px 0; }
.mk-com td, .mk-com th { text-align: left; padding: 3px 10px 3px 0; vertical-align: top;
  border-bottom: 1px solid var(--bn-colour-border); }
.mk-log { font: 12px/1.6 var(--bn-font-mono); max-height: 220px; overflow: auto;
  margin: 6px 0 0; padding: 8px 10px; background: light-dark(#f6f5f1, #1d1d1b);
  border-radius: 6px; }
.mk-log div:first-child { font-weight: 600; }
.mk-steps button { font: 12px var(--bn-font-mono); margin: 2px 4px 2px 0; }
kbd.k { font: 12px var(--bn-font-mono); padding: 0 4px; border: 1px solid
  var(--bn-colour-border); border-radius: 4px; }
"""

SVG_X = (
    '<svg xmlns="http://www.w3.org/2000/svg" width="1em" height="1em" viewBox="0 0 24 24" '
    'fill="none" stroke="currentColor" stroke-width="1.25" stroke-linecap="round" '
    'stroke-linejoin="round" class="lucide lucide-x bn-icon bn-icon-close" aria-hidden="true">'
    '<path vector-effect="non-scaling-stroke" d="M18 6 6 18"></path>'
    '<path vector-effect="non-scaling-stroke" d="m6 6 12 12"></path></svg>'
)
SVG_PLUS = (
    '<svg xmlns="http://www.w3.org/2000/svg" width="1em" height="1em" viewBox="0 0 24 24" '
    'fill="none" stroke="currentColor" stroke-width="1.25" stroke-linecap="round" '
    'stroke-linejoin="round" class="lucide lucide-plus bn-icon" aria-hidden="true">'
    '<path vector-effect="non-scaling-stroke" d="M5 12h14"></path>'
    '<path vector-effect="non-scaling-stroke" d="M12 5v14"></path></svg>'
)

JS = r"""
const S = __SHIPPED__;
const N = __NEW__;
const ICON_X = __SVG_X__;
const ICON_PLUS = __SVG_PLUS__;

/* Demo study. Tag names and subtitles are researcher data, not product words. */
const SEED = [
  {id: 1, name: "Navigation", sub: "Finding things on the site", set: "ux", tags: [
    {id: 11, name: "search", n: 14, p: 0}, {id: 12, name: "filters", n: 9, p: 0},
    {id: 13, name: "menu labels", n: 6, p: 2}, {id: 14, name: "breadcrumbs", n: 2, p: 0}]},
  {id: 2, name: "Checkout", sub: "Basket to confirmation", set: "task", tags: [
    {id: 21, name: "basket", n: 11, p: 0}, {id: 22, name: "delivery cost", n: 8, p: 0},
    {id: 23, name: "payment", n: 5, p: 0}]},
  {id: 3, name: "Feelings", sub: "", set: "emo", tags: [
    {id: 31, name: "frustration", n: 12, p: 0}, {id: 32, name: "confidence", n: 4, p: 0},
    {id: 33, name: "delight", n: 3, p: 0}]},
  {id: 0, name: S["codebook.uncategorised"], sub: S["codebook.uncategorisedSubtitle"],
   set: "none", floor: true, tags: [
    {id: 41, name: "wishlist", n: 3, p: 0}, {id: 42, name: "price match", n: 1, p: 0},
    {id: 43, name: "returns", n: 4, p: 0}, {id: 44, name: "store finder", n: 0, p: 0},
    {id: 45, name: "filter", n: 2, p: 0}]},
];
const SETS = {ux: 5, emo: 6, task: 5, trust: 5, opp: 5};
const NEW_SETS = ["trust", "opp", "ux", "emo", "task"];

let groups, sel, anchor, focusGroup, undoStack, redoStack, nextId, dialog;
const opts = {confirmDeletes: false};

function reset() {
  groups = JSON.parse(JSON.stringify(SEED));
  sel = new Set(); anchor = null; focusGroup = null;
  undoStack = []; redoStack = []; nextId = 100; dialog = null;
  document.getElementById("log").textContent = "";
  log("reset", "fresh page: the undo stack is page-scoped and starts empty");
  render();
}

const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;"}[c]));
const fmt = (s, v) => s.replace(/{{(\w+)}}/g, (_, k) => v[k]);
const plural = (base, n) => fmt(S[base + (n === 1 ? "_one" : "_other")], {count: n});
const groupBg = (g) => g.set === "none" ? "var(--bn-group-none)" : `var(--bn-group-${g.set})`;
const tagBg = (g, i) => g.set === "none" ? "var(--bn-custom-bg)" : `var(--bn-${g.set}-${(i % SETS[g.set]) + 1}-bg)`;
const barColour = (g) => g.set === "none" ? "var(--bn-bar-none)" : `var(--bn-bar-${g.set})`;
const allTags = () => groups.flatMap((g) => g.tags.map((t) => ({g, t})));
const findTag = (id) => allTags().find((x) => x.t.id === id);
const order = () => allTags().map((x) => x.t.id);   // reading order: group by group

/* ── render: the shipped markup of CodebookGroupColumn / TagRow ───────────── */
function render() {
  const max = Math.max(1, ...allTags().map((x) => x.t.n + x.t.p));
  const digits = String(Math.max(...allTags().map((x) => x.t.n), 0)).length;
  const html = groups.map((g) => {
    const rows = g.tags.map((t, i) => {
      const bar = t.p > 0
        ? `<span class="tag-micro-bar-stack" style="width:${Math.round((t.n + t.p) / max * 100)}%"><span class="tag-micro-bar-tentative" style="width:${Math.round(t.p / (t.n + t.p) * 100)}%;background-color:${barColour(g)}"></span>${t.n ? `<span class="tag-micro-bar-accepted" style="width:${100 - Math.round(t.p / (t.n + t.p) * 100)}%;background-color:${barColour(g)}"></span>` : ""}</span>`
        : t.n > 0 ? `<span class="tag-micro-bar" style="width:${Math.round(t.n / max * 100)}%;background-color:${barColour(g)}"></span>` : "";
      return `<div class="tag-row${sel.has(t.id) ? " bn-selected" : ""}" draggable="true" data-t="${t.id}">
        <div class="tag-name-area"><span class="badge badge-user" style="background-color:${tagBg(g, i)}">${esc(t.name)}<button class="badge-delete" data-del="${t.id}" aria-label="${esc(S["buttons.delete"])} ${esc(t.name)}">${ICON_X}</button></span></div>
        <span class="tag-bar-area${t.n ? " tag-bar-area--link" : ""}"><span class="tag-bar-track">${bar}</span><span class="tag-count">${t.n}</span></span></div>`;
    }).join("");
    const total = g.tags.reduce((a, t) => a + t.n, 0);
    return `<div class="codebook-group${focusGroup === g.id ? " bn-selected" : ""}" style="background-color:${groupBg(g)}" data-g="${g.id}">
      <div class="group-header"><div class="group-title-area"><div class="group-title"><span class="group-title-text${g.floor ? "" : " group-title-text--editable"}">${esc(g.name)}</span></div>${g.sub ? `<p class="group-subtitle">${esc(g.sub)}</p>` : g.floor ? "" : `<p class="group-subtitle placeholder">${esc(S["codebook.addSubtitle"])}</p>`}</div>
      ${g.floor ? "" : `<button class="group-close" data-delg="${g.id}" aria-label="${esc(fmt(S["codebook.deleteGroupAriaLabel"], {name: g.name}))}">${ICON_X}</button>`}</div>
      <div class="tag-list">${rows}</div>
      ${total > 0 ? `<div class="group-total-row"><span class="group-total-label">${esc(S["codebook.total"])}</span><span class="group-total-count">${total}</span></div>` : ""}
      <div class="tag-add-row" role="button" tabindex="0"><span class="tag-add-badge">${esc(S["codebook.addTag"])}</span></div>
      ${dialog && dialog.kind === "inline" && dialog.g === g.id ? dialog.html : ""}
    </div>`;
  }).join("") + `<div class="codebook-group new-group-placeholder" role="button" tabindex="0" data-newg="1"><span class="new-group-icon">${ICON_PLUS}</span><span class="new-group-label">${esc(S["codebook.newGroup"])}</span></div>`;
  const grid = document.getElementById("grid");
  grid.style.setProperty("--bn-count-digits", digits);
  grid.innerHTML = html;
  const ov = document.getElementById("overlay");
  if (dialog && dialog.kind === "modal") { ov.innerHTML = dialog.html; ov.classList.add("visible"); }
  else { ov.innerHTML = ""; ov.classList.remove("visible"); }
  renderMenus();
}

/* ── the native menus, reading the same state the bridge would ────────────── */
function undoLabel(stack, verb) {
  if (!stack.length) return S[verb === "undo" ? "menu.edit.undo" : "menu.edit.redo"];
  const key = `undo.${verb}.${stack[stack.length - 1].action}`;
  return verb === "undo" ? N["undo.undo." + stack[stack.length - 1].action] : N["undo.undo." + stack[stack.length - 1].action].replace(/^Undo/, "Redo");
}
function item(label, kbd, enabled, act, isNew) {
  return `<li class="${enabled ? "" : "off"}${isNew ? " new" : ""}" ${enabled && act ? `data-act="${act}"` : ""}><span>${esc(label)}</span>${kbd ? `<kbd>${kbd}</kbd>` : ""}</li>`;
}
function renderMenus() {
  const n = sel.size;
  const one = n === 1;
  const fg = groups.find((g) => g.id === focusGroup);
  document.getElementById("menu-edit").innerHTML =
    item(undoLabel(undoStack, "undo"), "⌘Z", undoStack.length > 0, "undo", undoStack.length > 0) +
    item(undoLabel(redoStack, "redo"), "⇧⌘Z", redoStack.length > 0, "redo", redoStack.length > 0) +
    `<li class="sep"></li>` + item(N["menu.edit.selectAll"], "⌘A", true, "selectAll", true) +
    item(S["menu.quotes.clearSelection"], "⎋", n > 0, "clear", false);
  document.getElementById("menu-codes").innerHTML =
    item(S["menu.codes.createCodeGroup"], "", true, "newGroup", false) +
    item(S["menu.codes.createCode"], "", !!fg, null, false) + `<li class="sep"></li>` +
    item(S["menu.codes.renameCodeGroup"], "", !!fg && !fg.floor, null, false) +
    item(S["menu.codes.deleteCodeGroup"], "", !!fg && !fg.floor, "delGroup", false) + `<li class="sep"></li>` +
    item(S["menu.codes.renameCode"], "", one, null, false) +
    item(n > 1 ? N["menu.codes.deleteCodes"] : S["menu.codes.deleteCode"], "⌘⌫", n > 0, "delete", n > 1) +
    item(N["menu.codes.mergeCodes"], "", n > 1, "merge", true);
}

/* ── selection: Finder's rules ────────────────────────────────────────────── */
function clickTag(id, e) {
  const g = findTag(id).g;
  if (e.metaKey || e.ctrlKey) {
    sel.has(id) ? sel.delete(id) : sel.add(id);
    anchor = id;
  } else if (e.shiftKey && anchor !== null) {
    const o = order(); const a = o.indexOf(anchor), b = o.indexOf(id);
    sel = new Set(o.slice(Math.min(a, b), Math.max(a, b) + 1));
  } else {
    sel = new Set([id]); anchor = id;
  }
  focusGroup = null;
  render();
}

/* ── the undo stack: one entry per gesture, as UndoStore ─────────────────── */
function push(action, undo, redo) {
  undoStack.push({action, undo, redo}); redoStack = [];
}
function doUndo() {
  const e = undoStack.pop(); if (!e) return;
  e.undo(); redoStack.push(e);
  log("POST /codebook/trash/{id}/restore", `${N["undo.undo." + e.action]}: one request, the rows come back with their ids`);
  render();
}
function doRedo() {
  const e = redoStack.pop(); if (!e) return;
  e.redo(); undoStack.push(e);
  log("(the gesture's own request again)", N["undo.undo." + e.action].replace(/^Undo/, "Redo"));
  render();
}
const snap = () => JSON.stringify(groups);
function restorer(before, after) {
  return [() => { groups = JSON.parse(before); }, () => { groups = JSON.parse(after); }];
}

/* ── gestures ─────────────────────────────────────────────────────────────── */
function moveTo(ids, gid) {
  const before = snap();
  const target = groups.find((g) => g.id === gid);
  const moving = allTags().filter((x) => ids.includes(x.t.id) && x.g.id !== gid);
  if (!moving.length) return;
  moving.forEach((x) => { x.g.tags = x.g.tags.filter((t) => t !== x.t); target.tags.push(x.t); });
  const [u, r] = restorer(before, snap());
  push(moving.length > 1 ? "moveCodes" : "moveCode", u, r);
  log(`PATCH /codebook/tags  {ids:[${moving.map((x) => x.t.id)}], group_id:${gid}}`, `one request for ${moving.length} tag(s); today: one PATCH per tag`);
  render();
}
function toNewGroup(ids) {
  const before = snap();
  const used = new Set(groups.map((g) => g.set));
  const set = NEW_SETS.find((s) => !used.has(s)) || "ux";
  let name = S["codebook.newGroup"]; let k = 2;
  while (groups.some((g) => g.name === name)) name = `${S["codebook.newGroup"]} ${k++}`;
  const g = {id: nextId++, name, sub: "", set, tags: []};
  groups.splice(groups.length - 1, 0, g);
  allTags().filter((x) => ids.includes(x.t.id)).forEach((x) => { x.g.tags = x.g.tags.filter((t) => t !== x.t); g.tags.push(x.t); });
  const [u, r] = restorer(before, snap());
  push(ids.length > 1 ? "moveCodes" : "moveCode", u, r);
  log(`POST /codebook/groups + PATCH /codebook/tags {ids:[${ids}]}`, "today the same drop takes a group POST then one PATCH per tag");
  render();
}
function deleteNow(ids) {
  const before = snap();
  const gone = allTags().filter((x) => ids.includes(x.t.id));
  gone.forEach((x) => { x.g.tags = x.g.tags.filter((t) => t !== x.t); });
  ids.forEach((id) => sel.delete(id));
  const [u, r] = restorer(before, snap());
  push(gone.length > 1 ? "deleteCodes" : "deleteCode", u, r);
  const q = gone.reduce((a, x) => a + x.t.n, 0);
  log(`DELETE /codebook/tags {ids:[${ids}]} → {trash_id}`, `${gone.length} tag(s), ${q} quote tag(s) kept in the trash for Undo`);
  dialog = null; render();
}
function requestDelete(ids) {
  const gone = allTags().filter((x) => ids.includes(x.t.id));
  const lose = gone.some((x) => x.t.n + x.t.p > 0);
  if (!opts.confirmDeletes || !lose) { deleteNow(ids); return; }
  const g = gone[0].g;
  const title = gone.length === 1 ? fmt(S["codebook.deleteTagTitle"], {name: gone[0].t.name})
    : fmt(N["codebook.deleteTagsTitle"], {count: gone.length});
  const q = gone.reduce((a, x) => a + x.t.n, 0), p = gone.reduce((a, x) => a + x.t.p, 0);
  const body = [q ? plural("codebook.tagOnQuotes", q) : "", p ? plural("codebook.tagProposalsDiscarded", p) : ""].filter(Boolean).join(" ");
  dialog = {kind: "inline", g: g.id, html: `<div class="confirm-dialog"><p class="confirm-dialog-title">${esc(title)}</p><div class="confirm-dialog-body">${esc(body)}</div><div class="confirm-dialog-actions"><button class="confirm-dialog-btn confirm-dialog-btn--cancel" data-dlg="cancel">${esc(S["buttons.cancel"])}</button><button class="confirm-dialog-btn confirm-dialog-btn--danger" data-dlg="delete" data-ids="${ids}">${esc(S["buttons.delete"])}</button></div></div>`};
  render();
}
function deleteGroup(gid) {
  const g = groups.find((x) => x.id === gid);
  const before = snap();
  const floor = groups.find((x) => x.floor);
  floor.tags.push(...g.tags); groups = groups.filter((x) => x !== g);
  if (focusGroup === gid) focusGroup = null;
  const [u, r] = restorer(before, snap());
  push("deleteCodeGroup", u, r);
  log(`DELETE /codebook/groups/${gid} → {trash_id}`, `its ${g.tags.length} tag(s) move to ${S["codebook.uncategorised"]}, as today`);
  dialog = null; render();
}
function requestDeleteGroup(gid) {
  const g = groups.find((x) => x.id === gid);
  if (!opts.confirmDeletes || !g.tags.length) { deleteGroup(gid); return; }
  dialog = {kind: "inline", g: gid, html: `<div class="confirm-dialog"><p class="confirm-dialog-title">${esc(fmt(S["codebook.deleteGroupTitle"], {name: g.name}))}</p><div class="confirm-dialog-body">${esc(plural("codebook.tagsWillMove", g.tags.length))}</div><div class="confirm-dialog-actions"><button class="confirm-dialog-btn confirm-dialog-btn--cancel" data-dlg="cancel">${esc(S["buttons.cancel"])}</button><button class="confirm-dialog-btn confirm-dialog-btn--danger" data-dlg="delgroup" data-g="${gid}">${esc(S["codebook.deleteGroup"])}</button></div></div>`};
  render();
}
function askMerge(ids, targetId) {
  const tags = ids.map((id) => findTag(id)).filter(Boolean);
  let inner;
  if (tags.length === 2 && targetId) {
    const src = tags.find((x) => x.t.id !== targetId), tgt = findTag(targetId);
    inner = `<p class="confirm-dialog-title">${esc(fmt(S["codebook.mergeTitle"], {source: src.t.name, target: tgt.t.name}))}</p><div class="confirm-dialog-body">${fmt(N["codebook.mergeBodyUndoable"], {source: esc(src.t.name), target: esc(tgt.t.name)})}</div>`;
  } else {
    // The most-used tag is offered as the one to keep; the researcher can pick another.
    const keep = targetId || tags.reduce((a, x) => (x.t.n > a.t.n ? x : a)).t.id;
    inner = `<p class="confirm-dialog-title">${esc(fmt(N["codebook.mergeManyTitle"], {count: tags.length}))}</p><div class="merge-keep"><p class="merge-keep-label">${esc(N["codebook.mergeKeep"])}</p>${tags.map((x) => `<label><input type="radio" name="keep" value="${x.t.id}" ${x.t.id === keep ? "checked" : ""}><span class="badge" style="background-color:${tagBg(x.g, x.g.tags.indexOf(x.t))}">${esc(x.t.name)}</span><span class="tag-count">${x.t.n}</span></label>`).join("")}</div>`;
  }
  dialog = {kind: "modal", html: `<div class="bn-modal confirm-dialog-modal" role="dialog" aria-modal="true"><div class="confirm-dialog">${inner}<div class="confirm-dialog-actions"><button class="confirm-dialog-btn confirm-dialog-btn--cancel" data-dlg="cancel">${esc(S["buttons.cancel"])}</button><button class="confirm-dialog-btn confirm-dialog-btn--primary" data-dlg="merge" data-ids="${ids}" data-target="${targetId || ""}">${esc(S["codebook.merge"])}</button></div></div></div>`};
  render();
}
function merge(ids, targetId) {
  const before = snap();
  const tgt = findTag(targetId);
  const src = allTags().filter((x) => ids.includes(x.t.id) && x.t.id !== targetId);
  // Counts add up only roughly: a quote carrying two of them keeps one tag (the server dedups).
  src.forEach((x) => { tgt.t.n += x.t.n; tgt.t.p += x.t.p; x.g.tags = x.g.tags.filter((t) => t !== x.t); });
  sel = new Set([targetId]); anchor = targetId;
  const [u, r] = restorer(before, snap());
  push("mergeCodes", u, r);
  log(`POST /codebook/merge-tags {source_ids:[${src.map((x) => x.t.id)}], target_id:${targetId}} → {trash_id}`, `one request; today merge takes one source`);
  dialog = null; render();
}

/* ── wiring ───────────────────────────────────────────────────────────────── */
let drag = null;
function wire() {
  const grid = document.getElementById("grid");
  grid.addEventListener("click", (e) => {
    const del = e.target.closest("[data-del]");
    if (del) { e.stopPropagation(); const id = +del.dataset.del; requestDelete(sel.has(id) ? [...sel] : [id]); return; }
    const delg = e.target.closest("[data-delg]");
    if (delg) { requestDeleteGroup(+delg.dataset.delg); return; }
    const dlg = e.target.closest("[data-dlg]"); if (dlg) { onDialog(dlg); return; }
    if (e.target.closest("[data-newg]")) { toNewGroup([]); return; }
    const row = e.target.closest(".tag-row");
    if (row) { clickTag(+row.dataset.t, e); return; }
    const card = e.target.closest(".codebook-group");
    if (card && card.dataset.g) {
      if (!e.metaKey && !e.shiftKey) sel = new Set();
      focusGroup = +card.dataset.g; render();
    }
  });
  document.getElementById("overlay").addEventListener("click", (e) => {
    const dlg = e.target.closest("[data-dlg]"); if (dlg) onDialog(dlg);
  });
  grid.addEventListener("dragstart", (e) => {
    const row = e.target.closest(".tag-row"); if (!row) return;
    const id = +row.dataset.t;
    if (!sel.has(id)) { sel = new Set([id]); anchor = id; }
    drag = [...sel];
    const ghost = document.getElementById("ghost");
    const items = drag.slice(0, 3).map((i) => findTag(i));
    const lead = findTag(id);
    ghost.innerHTML = [lead, ...items.filter((x) => x !== lead)].slice(0, 2).map((x) => `<span class="badge drag-ghost" style="background-color:${tagBg(x.g, x.g.tags.indexOf(x.t))}">${esc(x.t.name)}</span>`).join("") + (drag.length > 1 ? `<span class="drag-ghost-count">${drag.length}</span>` : "");
    e.dataTransfer.setData("text/plain", drag.join(","));
    e.dataTransfer.setDragImage(ghost, 20, 12);
    requestAnimationFrame(() => document.querySelectorAll(".tag-row.bn-selected").forEach((r) => r.classList.add("dragging")));
  });
  grid.addEventListener("dragend", () => { drag = null; clearDrop(); render(); });
  grid.addEventListener("dragover", (e) => {
    if (!drag) return;
    const row = e.target.closest(".tag-row"); const card = e.target.closest(".codebook-group");
    clearDrop();
    if (row && !drag.includes(+row.dataset.t)) { row.classList.add("merge-target"); e.preventDefault(); return; }
    if (card) { if (!card.dataset.newg) card.classList.add("drag-over"); e.preventDefault(); }
  });
  grid.addEventListener("drop", (e) => {
    e.preventDefault(); if (!drag) return;
    const ids = drag; drag = null; clearDrop();
    const row = e.target.closest(".tag-row"); const card = e.target.closest(".codebook-group");
    if (row && !ids.includes(+row.dataset.t)) { askMerge([...ids, +row.dataset.t], +row.dataset.t); return; }
    if (card && card.dataset.newg) { toNewGroup(ids); return; }
    if (card) moveTo(ids, +card.dataset.g);
  });
  document.querySelectorAll(".mk-menu > button").forEach((b) => b.addEventListener("click", (e) => {
    e.stopPropagation(); const m = b.parentElement; const was = m.classList.contains("open");
    document.querySelectorAll(".mk-menu").forEach((x) => x.classList.remove("open"));
    if (!was) m.classList.add("open");
  }));
  document.querySelectorAll(".mk-menu ul").forEach((u) => u.addEventListener("click", (e) => {
    const li = e.target.closest("[data-act]"); if (!li) return;
    document.querySelectorAll(".mk-menu").forEach((x) => x.classList.remove("open"));
    act(li.dataset.act);
  }));
  document.addEventListener("click", () => document.querySelectorAll(".mk-menu").forEach((x) => x.classList.remove("open")));
  document.addEventListener("keydown", (e) => {
    const k = e.key.toLowerCase();
    if ((e.metaKey || e.ctrlKey) && k === "z") { e.preventDefault(); e.shiftKey ? doRedo() : doUndo(); }
    else if ((e.metaKey || e.ctrlKey) && k === "a") { e.preventDefault(); act("selectAll"); }
    else if (k === "escape") { if (dialog) { dialog = null; render(); } else act("clear"); }
    else if ((k === "backspace" || k === "delete") && sel.size && !dialog) { e.preventDefault(); act("delete"); }
    else if (k === "enter" && dialog) { const b = document.querySelector(".confirm-dialog-btn--primary, .confirm-dialog-btn--danger"); if (b) b.click(); }
  });
}
function clearDrop() {
  document.querySelectorAll(".merge-target, .drag-over").forEach((x) => x.classList.remove("merge-target", "drag-over"));
}
function onDialog(b) {
  const a = b.dataset.dlg;
  if (a === "cancel") { dialog = null; render(); }
  else if (a === "delete") deleteNow(b.dataset.ids.split(",").map(Number));
  else if (a === "delgroup") deleteGroup(+b.dataset.g);
  else if (a === "merge") {
    const ids = b.dataset.ids.split(",").map(Number);
    const picked = document.querySelector('input[name="keep"]:checked');
    merge(ids, picked ? +picked.value : +b.dataset.target);
  }
}
function act(a) {
  if (a === "undo") doUndo();
  else if (a === "redo") doRedo();
  else if (a === "selectAll") { sel = new Set(order()); render(); }
  else if (a === "clear") { sel = new Set(); render(); }
  else if (a === "delete" && sel.size) requestDelete([...sel]);
  else if (a === "merge" && sel.size > 1) askMerge([...sel], null);
  else if (a === "newGroup") toNewGroup([]);
  else if (a === "delGroup" && focusGroup !== null) requestDeleteGroup(focusGroup);
}
function log(req, note) {
  const el = document.getElementById("log");
  const d = document.createElement("div");
  d.textContent = `${req}  — ${note}`;
  el.prepend(d);
}

/* ── scripted steps for the reviewer ──────────────────────────────────────── */
const STEPS = {
  across: () => { reset(); sel = new Set([12, 45]); anchor = 45; render(); },
  range: () => { reset(); anchor = 13; clickTag(22, {shiftKey: true}); },
  merge: () => { reset(); sel = new Set([12, 45]); render(); askMerge([12, 45], 12); },
  merge3: () => { reset(); sel = new Set([31, 41, 44]); render(); act("merge"); },
  del: () => { reset(); sel = new Set([42, 44, 32]); render(); act("delete"); },
};

document.getElementById("ctl-palette").addEventListener("change", (e) => document.documentElement.setAttribute("data-color-theme", e.target.value));
document.getElementById("ctl-scheme").addEventListener("change", (e) => { document.documentElement.className = e.target.value === "auto" ? "" : "scheme-" + e.target.value; });
document.getElementById("ctl-confirm").addEventListener("change", (e) => { opts.confirmDeletes = e.target.value === "kept"; });
document.getElementById("ctl-reset").addEventListener("click", reset);
document.querySelectorAll("[data-step]").forEach((b) => b.addEventListener("click", () => STEPS[b.dataset.step]()));
wire(); reset();
"""

JS = (
    JS.replace("__SHIPPED__", json.dumps(SHIPPED, ensure_ascii=False))
    .replace("__NEW__", json.dumps({k: v[0] for k, v in NEW_STRINGS.items()}, ensure_ascii=False))
    .replace("__SVG_X__", json.dumps(SVG_X))
    .replace("__SVG_PLUS__", json.dumps(SVG_PLUS))
)

NEW_IN_FRAME = ", ".join(
    ["Merge Codes…", "Delete Codes", "Select All", "Undo/Redo Delete, Move, Merge", "Keep",
     "Merge N tags into one?", "the drag count"]
)

PAGE = f"""<!DOCTYPE html>
<html lang="en" data-color-theme="default">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Manual tag management: multi-select, drag across groups, merge, undo a delete</title>
<!-- Generated by docs/mockups/manual-tag-management.gen.py; edit that, not this. -->
<style>
{CSS}
{NEW_CSS}
{PAGE_CSS}
</style>
</head>
<body>
<div class="mk-bar">
  <label>palette <select id="ctl-palette"><option value="default">default</option>
    <option value="edo">edo</option></select></label>
  <label>scheme <select id="ctl-scheme"><option>auto</option><option>light</option>
    <option>dark</option></select></label>
  <label>delete confirmations <select id="ctl-confirm">
    <option value="dropped">dropped (undo instead)</option>
    <option value="kept">kept (as today)</option></select></label>
  <button id="ctl-reset">reset the study</button>
</div>
<div class="mk-wrap">
<h1 class="mk-h1">Manual tag management: select several, drag, merge, undo</h1>
<p class="mk-sub">Plan: <code>docs/design-manual-tag-management.md</code>. One playable frame of the
Codebook lens's Manual tags page in the Mac app, with the native Edit and Codes menus above it.
Nothing here is built.</p>
<div class="mk-key"><span class="k-art">artefact: the product's own pixels and words</span>
<span class="k-com">commentary: not the product</span></div>

<div class="mk-frame">
  <div class="mk-chrome"><span class="dots">● ● ●</span>
    <span>Codebook ▸ {E(SHIPPED["codebook.yourTags"])} · Mac web view · menus drawn
    approximately (AppKit)</span>
    <span class="flag">not shipped: {E(NEW_IN_FRAME)}</span></div>
  <div class="mk-menubar">
    <div class="mk-menu"><button>Edit</button><ul id="menu-edit"></ul></div>
    <div class="mk-menu"><button>Codes</button><ul id="menu-codes"></ul></div>
  </div>
  <div class="mk-view">
    <div class="pg-title">{E(SHIPPED["codebook.yourTags"])}</div>
    <div class="v2-groups" id="grid"></div>
    <div class="bn-overlay" id="overlay"></div>
  </div>
</div>
<div id="ghost" class="drag-ghost-stack" aria-hidden="true"></div>

<section class="mk-com">
<h3>Commentary · try it</h3>
<ul>
<li><b>Click</b> a tag selects it alone (the shipped outline on the chip, now on several).
<b><kbd class="k">⌘</kbd>-click</b> adds or removes one, in any group.
<b><kbd class="k">⇧</kbd>-click</b> selects the range from the last click, in reading order
(group by group, top to bottom), so a range can span groups.
<kbd class="k">⌘A</kbd> selects every tag on the page, <kbd class="k">⎋</kbd> clears.</li>
<li><b>Drag</b> any selected tag and the whole selection comes: drop on a group's card to move
them there, on <i>{E(SHIPPED["codebook.newGroup"])}</i> to make a group of them, on another tag
to merge them into it. The ghost carries a count when there is more than one.</li>
<li><b>Delete</b> with the chip's ✕, <kbd class="k">⌫</kbd>, or Codes ▸ Delete Codes. Then
<kbd class="k">⌘Z</kbd> or Edit ▸ Undo puts every tag back, with its quotes.
The control bar switches the delete confirmations between dropped (the proposal) and kept.</li>
<li><b>Merge</b> from the Codes menu with two or more selected: the dialog asks which to keep.</li>
</ul>
<p class="mk-steps">Jump to a state:
<button data-step="across">two near-duplicates selected across groups</button>
<button data-step="range">a ⇧-click range across two groups</button>
<button data-step="merge">drop “filter” on “filters”</button>
<button data-step="merge3">Merge Codes… with three selected</button>
<button data-step="del">delete three, then press ⌘Z</button></p>
<h3>Commentary · what each gesture would send</h3>
<p>Every gesture is one request and one undo step, whatever the selection's size (frontend rule:
a bulk gesture is one write, not n). The server keeps what a delete or merge removed in a
short-lived trash, and Undo restores it by id.</p>
<div class="mk-log" id="log"></div>
</section>

<section class="mk-com">
<h3>Commentary · words not yet shipped (string plan)</h3>
<table><tr><th>proposed key</th><th>English</th><th>where</th></tr>
{STRING_ROWS}
</table>
<p>Everything else in the frame is a shipped key: group and tag chrome from
<code>common.json</code> (<code>codebook.*</code>, <code>buttons.*</code>), menu items from
<code>desktop.json</code> (<code>menu.codes.*</code>, <code>menu.edit.undo</code>,
<code>menu.quotes.clearSelection</code>). Tag names and group subtitles are demo data.</p>
<h3>Commentary · new elements</h3>
<p>Two, both small. The multi-drag ghost adds a count bubble to the shipped badge ghost
(Finder's idiom). The merge dialog gains a radio list of the selected tags to pick the one that
stays: the shipped dialog, a list inside it. Selection itself is the shipped chip outline
(<code>.tag-row.bn-selected .badge</code>) on more than one chip; no new style.</p>
</section>
</div>
<script>
{JS}
</script>
</body>
</html>
"""

OUT.write_text(PAGE, encoding="utf-8")
print(f"wrote {OUT.relative_to(ROOT)} ({len(PAGE):,} bytes)")
