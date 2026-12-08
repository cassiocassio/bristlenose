/**
 * How blocks look while the grip carries them (owner, 6 Dec 2026, the grip
 * lab's "Sortable: page makes room"; its values set 8 Dec: card opacity 0.86;
 * docs/mockups/notebook-grip-lab.html, docs/design-notebook-margin-states.md §4).
 *
 * The drag stays the browser's own (HTML drag and drop), so a block can still
 * leave the page; this module only draws it:
 *
 * - **What follows the pointer** is the drag's picture, made once as the drag
 *   starts: a lifted card (the selection's block frame, lifted) trimmed to what
 *   it carries and no taller than 8rem, hanging from the pointer; or, for blocks
 *   picked apart or a run taller than 40% of the window, a stack of their first
 *   lines, at most 10 rows, fading down. More than one block carries a count.
 * - **Where it was** closes up: the carried blocks are drawn as nothing (a
 *   decoration, so the page's text never changes), and the page keeps its
 *   height, so the drop zone does not shrink under the pointer.
 * - **Where it goes**: the page makes room at the gap under the pointer, all
 *   the room the blocks need when the next block's first two lines still show
 *   in the window, otherwise as much as leaves them in view (never less than
 *   the stack). The gaps are measured once, when the blocks have closed up, so
 *   the room that opens never moves a target under the pointer.
 * - **On drop** the blocks glide from where the picture was into place, and the
 *   page around them glides to where it now stands; a drag let go anywhere else
 *   puts everything back, gliding.
 *
 * The room and the glides are Web Animations on the blocks' elements, never
 * styles or classes the editor would read as a change to the page. Reduced
 * motion: everything is where it goes at once.
 *
 * Not drawn, because the browser's drag picture is one still image: the lab's
 * blocks flying from their places into the stack as the drag starts.
 */

import type { Node as PMNode } from "@tiptap/pm/model";
import { Plugin, PluginKey, type Transaction } from "@tiptap/pm/state";
import { Decoration, DecorationSet, type EditorView } from "@tiptap/pm/view";

/** The lab's settings as the owner left them (8 Dec 2026). */
export const LOOK = {
  /** The lifted card's opacity. */
  cardOpacity: 0.86,
  /** A run taller than this share of the window is carried as a stack. */
  fit: 0.4,
  /** The stack's rows, at most. */
  rows: 10,
  /** How far down a lifted card the pointer holds it, at most (it hangs). */
  hang: 18,
  /** Where the pointer holds the stack: this far in, at its top. */
  stackIn: 18,
  /** The stack's width, at most. */
  stackWidth: 384,
  /** The lifted card's height, at most, before it fades out. */
  cardMax: "8rem",
  /** The room opening and closing; a landing; a cancel going back. */
  slideMs: 150,
  landMs: 150,
  backMs: 200,
} as const;

/** Room round the picture, so the lift's shadow is part of it. */
const SHADOW_ROOM = 24;

interface Other {
  /** The block's index when the blocks closed up. */
  index: number;
  el: HTMLElement;
  /** Its box, from the page's top, with the carried blocks closed up. */
  top: number;
  bottom: number;
  /** Its head: its first two lines, which the room leaves in view. */
  head: number;
}

interface Look {
  view: EditorView;
  /** The document the blocks were lifted from. */
  doc: PMNode;
  blocks: number[];
  /** The blocks still on the page, measured once they closed up; null until then. */
  others: Other[] | null;
  /** What it carries, stacked as it will land; and the stack's own height. */
  height: number;
  spacing: number;
  stackHeight: number | null;
  /** The gap (among `others`) the room is open at, or null. */
  gap: number | null;
  /** Where the pointer holds the landed blocks' first one, from its top left. */
  hold: { x: number; y: number };
  slides: Map<HTMLElement, Animation>;
  /** The carried blocks' spans, and whether they are drawn closed up now (not
   *  while a copy is carried: the blocks stay where they are). */
  spans: { from: number; to: number }[] | null;
  closed: boolean;
}

let look: Look | null = null;

/** Decorations for the carried blocks while they are closed up: their spans,
 *  mapped through any change made while the drag runs. */
const lookKey = new PluginKey<{ from: number; to: number }[] | null>("bnCarryLook");

const reduced = () => typeof matchMedia === "function" && matchMedia("(prefers-reduced-motion: reduce)").matches;
const ms = (n: number) => (reduced() ? 0 : n);

const blockStart = (doc: PMNode, index: number) => {
  let pos = 0;
  for (let i = 0; i < index; i++) pos += doc.child(i).nodeSize;
  return pos;
};

function blockEl(view: EditorView, doc: PMNode, index: number): HTMLElement | null {
  const dom = view.nodeDOM(blockStart(doc, index));
  return dom instanceof HTMLElement ? dom : null;
}

/** The plugin that draws the carried blocks as closed up. */
export function carryLookPlugin(): Plugin {
  return new Plugin<{ from: number; to: number }[] | null>({
    key: lookKey,
    state: {
      init: () => null,
      apply: (tr, spans) => {
        const meta = tr.getMeta(lookKey) as { from: number; to: number }[] | null | undefined;
        if (meta !== undefined) return meta;
        if (!spans || !tr.docChanged) return spans;
        return spans.map((s) => ({ from: tr.mapping.map(s.from, 1), to: tr.mapping.map(s.to, -1) }));
      },
    },
    props: {
      decorations: (state) => {
        const spans = lookKey.getState(state);
        if (!spans?.length) return null;
        const decos = spans
          .filter((s) => s.to > s.from && state.doc.nodeAt(s.from)?.nodeSize === s.to - s.from)
          .map((s) => Decoration.node(s.from, s.to, { class: "bn-nb-carried" }));
        return decos.length ? DecorationSet.create(state.doc, decos) : null;
      },
    },
  });
}

// ── The picture ─────────────────────────────────────────────────────────────

/** The first line a stack shows for a block: a quote's words and who said them,
 *  else the block's own words. */
function rowOf(el: HTMLElement): HTMLElement {
  const row = document.createElement("div");
  row.className = "bn-nb-ghost-row";
  if (/^H[1-6]$/.test(el.tagName)) row.dataset.kind = "heading";
  const text = document.createElement("span");
  text.className = "bn-nb-ghost-row-text";
  const quote = el.querySelector(".quote-text");
  text.textContent = quote
    ? `“${(quote.textContent ?? "").trim()}”`
    : (el.textContent ?? "").replace(/\s+/g, " ").trim();
  row.appendChild(text);
  const who = quote ? el.querySelector(".bn-speaker-badge-name") : null;
  if (who?.textContent) {
    const w = document.createElement("span");
    w.className = "bn-nb-ghost-row-who";
    w.textContent = who.textContent;
    row.appendChild(w);
  }
  return row;
}

/** A copy of a block for the picture: no selection or carry marks, no empty
 *  title or note slot, nothing focusable. */
function copyOf(el: HTMLElement): HTMLElement {
  const c = el.cloneNode(true) as HTMLElement;
  c.classList.remove("bn-nb-in-selection", "ProseMirror-selectednode", "bn-nb-carried");
  c.removeAttribute("id");
  c.querySelectorAll("[id]").forEach((n) => n.removeAttribute("id"));
  // An open clip's player would fetch its media for a picture of one tick.
  c.querySelectorAll("video, audio, iframe").forEach((n) => n.remove());
  // A field's words are its value, which a copy does not carry.
  const fields = el.querySelectorAll<HTMLInputElement>("input, textarea");
  c.querySelectorAll<HTMLInputElement>("input, textarea").forEach((field, k) => {
    const value = fields[k]?.value ?? "";
    if (value) field.value = value;
    else field.remove();
  });
  return c;
}

/**
 * Make the drag's picture for ``els`` and give it to the drag. Returns where
 * the pointer holds the first block, from its top left, for the landing.
 */
function picture(
  view: EditorView,
  els: HTMLElement[],
  rects: DOMRect[],
  stack: boolean,
  e: DragEvent,
): { hold: { x: number; y: number }; stackHeight: number | null } {
  const first = rects[0];
  const host = document.createElement("div");
  // The notebook's own class, so the copies are drawn as on the page (its type
  // and the cards' styles); the ghost's own rule takes it off the screen.
  host.className = "bn-notebook bn-nb-ghost";
  host.setAttribute("aria-hidden", "true");
  host.style.padding = `${SHADOW_ROOM}px`;
  const fontSize = getComputedStyle(view.dom).fontSize;
  if (fontSize) host.style.fontSize = fontSize;
  let hold: { x: number; y: number };
  let body: HTMLElement;
  if (stack) {
    body = document.createElement("div");
    body.className = "bn-nb-ghost-stack";
    body.style.inlineSize = `${Math.min(first.width, LOOK.stackWidth)}px`;
    els.slice(0, LOOK.rows).forEach((el, i) => {
      const row = rowOf(el);
      row.style.opacity = String(1 - i / LOOK.rows);
      body.appendChild(row);
    });
    hold = { x: LOOK.stackIn, y: 0 };
  } else {
    body = document.createElement("div");
    body.className = "bn-nb-ghost-card";
    body.style.opacity = String(LOOK.cardOpacity);
    const doc = document.createElement("div");
    doc.className = "bn-nb-doc";
    doc.style.inlineSize = `${first.width}px`;
    els.forEach((el) => doc.appendChild(copyOf(el)));
    body.appendChild(doc);
    // A lifted card hangs from the pointer, its top under it, wherever down a
    // tall block's grip it was taken.
    hold = { x: e.clientX - first.left, y: Math.min(Math.max(0, e.clientY - first.top), LOOK.hang) };
  }
  host.appendChild(body);
  if (els.length > 1) {
    const count = document.createElement("span");
    count.className = "bn-nb-ghost-count";
    count.textContent = new Intl.NumberFormat(document.documentElement.lang || undefined).format(els.length);
    body.appendChild(count);
  }
  document.body.appendChild(host);
  const inner = body.querySelector(".bn-nb-doc");
  if (inner && inner.scrollHeight <= inner.clientHeight + 1) inner.classList.add("bn-nb-ghost-fits");
  // Where the first block's top left is in the picture.
  const at = (stack ? body : (inner as HTMLElement | null) ?? body).getBoundingClientRect();
  const origin = host.getBoundingClientRect();
  const stackHeight = stack ? body.getBoundingClientRect().height : null;
  const dt = e.dataTransfer;
  if (dt && typeof dt.setDragImage === "function") {
    dt.setDragImage(host, Math.round(at.left - origin.left + hold.x), Math.round(at.top - origin.top + hold.y));
  }
  // The browser has taken its picture once the event is over.
  setTimeout(() => host.remove(), 0);
  return { hold, stackHeight };
}

// ── Lifting, the room, landing ──────────────────────────────────────────────

/**
 * Start the look of a drag that carries ``blocks`` (page order, gaps allowed):
 * the picture now, and once the browser has the drag, the blocks close up and
 * the page is measured.
 */
export function liftLook(view: EditorView, blocks: number[], e: DragEvent): void {
  endLook(false);
  // The look is only how the drag is drawn: a fault in it never stops the drag,
  // which then looks as the browser draws it.
  try {
    lift(view, blocks, e);
  } catch (err) {
    console.warn("notebook: the drag's look failed; the drag goes on without it", err);
    endLook(false);
  }
}

function lift(view: EditorView, blocks: number[], e: DragEvent): void {
  const { doc } = view.state;
  const els = blocks.map((i) => blockEl(view, doc, i));
  if (!els.length || els.some((el) => !el) || !e.dataTransfer) return;
  const carried = els as HTMLElement[];
  const rects = carried.map((el) => el.getBoundingClientRect());
  const run = blocks.every((b, k) => k === 0 || b === blocks[k - 1] + 1);
  // The space between blocks, measured where the first one is.
  const next = blockEl(view, doc, blocks[0] + 1) ?? null;
  const prev = blocks[0] > 0 ? blockEl(view, doc, blocks[0] - 1) : null;
  const measured = next
    ? next.getBoundingClientRect().top - rects[0].bottom
    : prev
      ? rects[0].top - prev.getBoundingClientRect().bottom
      : 16;
  const spacing = Math.max(0, Number.isFinite(measured) ? measured : 16);
  const height = rects.reduce((h, r) => h + r.height, 0) + spacing * (rects.length - 1);
  const stack = !run || height > window.innerHeight * LOOK.fit;
  const { hold, stackHeight } = picture(view, carried, rects, stack, e);
  look = { view, doc, blocks, others: null, height, spacing, stackHeight, gap: null, hold, slides: new Map(), spans: null, closed: false };
  // The page keeps its height while blocks are carried: one that closes up
  // must not shorten the drop zone under the pointer (measured in the lab: it
  // cancelled drops near the old bottom).
  view.dom.style.minBlockSize = `${view.dom.getBoundingClientRect().height}px`;
  const mine = look;
  // Not while the event runs: a drag source hidden in its own dragstart ends
  // the drag in Chromium.
  setTimeout(() => {
    if (look !== mine || view.isDestroyed) return;
    if (view.state.doc !== mine.doc) return; // the page changed first: the line's way, measured live
    const spans = blocks.map((i) => ({ from: blockStart(doc, i), to: blockStart(doc, i) + doc.child(i).nodeSize }));
    mine.spans = spans;
    mine.closed = true;
    view.dispatch(view.state.tr.setMeta(lookKey, spans));
    mine.others = measure(view, doc, blocks);
  }, 0);
}

/** The blocks still on the page, from the page's top, as they stand now. */
function measure(view: EditorView, doc: PMNode, blocks: number[]): Other[] {
  const top = view.dom.getBoundingClientRect().top;
  const out: Other[] = [];
  for (let i = 0; i < doc.childCount; i++) {
    if (blocks.includes(i)) continue;
    const el = blockEl(view, doc, i);
    if (!el) continue;
    const r = el.getBoundingClientRect();
    const words = (el.querySelector(".quote-text") as HTMLElement | null) ?? el;
    const cs = getComputedStyle(words);
    const line = parseFloat(cs.lineHeight) || (parseFloat(cs.fontSize) || 16) * 1.2;
    const head = Math.min(r.height, words.getBoundingClientRect().top - r.top + 2 * line);
    out.push({ index: i, el, top: r.top - top, bottom: r.bottom - top, head });
  }
  return out;
}

/** The gap among the blocks left (0…n) under ``clientY``, never above the title. */
function gapAmong(others: Other[], y: number): number {
  let k = others.length;
  for (let j = 0; j < others.length; j++) {
    if (y < (others[j].top + others[j].bottom) / 2) {
      k = j;
      break;
    }
  }
  return Math.max(1, k);
}

/** How much room gap ``k`` opens (owner, 6 Dec 2026). */
function roomAt(l: Look, k: number): number {
  const others = l.others!;
  const full = l.height;
  const least = Math.min(full, l.stackHeight ?? full);
  if (k >= others.length) return full; // nothing follows
  const nextTop = l.view.dom.getBoundingClientRect().top + others[k].top;
  const avail = window.innerHeight - nextTop - l.spacing - others[k].head;
  return Math.max(least, Math.min(full, avail));
}

/** The block's translation now, animations included. */
function shiftOf(el: HTMLElement): { x: number; y: number } {
  const t = getComputedStyle(el).transform;
  if (!t || t === "none" || typeof DOMMatrixReadOnly !== "function") return { x: 0, y: 0 };
  const m = new DOMMatrixReadOnly(t);
  return { x: m.m41, y: m.m42 };
}

function slide(l: Look, el: HTMLElement, y: number): void {
  if (typeof el.animate !== "function") return;
  const from = shiftOf(el).y;
  const had = l.slides.get(el);
  had?.cancel();
  l.slides.delete(el);
  if (!had && Math.abs(from) < 0.5 && Math.abs(y) < 0.5) return; // still, and staying so
  const anim = el.animate([{ transform: `translateY(${from}px)` }, { transform: `translateY(${y}px)` }], {
    duration: ms(LOOK.slideMs),
    easing: "ease-out",
    fill: "forwards",
  });
  l.slides.set(el, anim);
}

/**
 * The drag is over the page (or its gutter) at ``clientY``, or has left it
 * (null): open the room at the gap under the pointer. Returns false when the
 * look cannot answer yet (the page not yet measured), and the caller draws the
 * line instead.
 */
export function lookOver(view: EditorView, clientY: number | null): boolean {
  const l = look;
  if (!l?.others || !l.closed) return false;
  // Another page's drag, or this page changed under it (the server's word):
  // the measurements no longer say where blocks are. The room closes and the
  // line, measured live, takes over for the rest of the drag (review, 8 Dec 2026).
  if (l.view !== view || view.state.doc !== l.doc) {
    l.others.forEach((o) => slide(l, o.el, 0));
    l.others = null;
    l.gap = null;
    return false;
  }
  const k = clientY === null ? null : gapAmong(l.others, clientY - view.dom.getBoundingClientRect().top);
  if (k === l.gap) return true;
  l.gap = k;
  const shift = k === null ? 0 : roomAt(l, k) + l.spacing;
  l.others.forEach((o, j) => slide(l, o.el, k !== null && j >= k ? shift : 0));
  return true;
}

/**
 * A copy is carried (Option, or Ctrl off the Mac, on writing): the blocks stay
 * where they are, so they are drawn there, with no room, and the line shows
 * where the copy goes. Back to a move, they close up again (review, 8 Dec 2026).
 */
export function lookCopying(view: EditorView, copying: boolean): void {
  const l = look;
  if (!l?.spans || l.view !== view || view.state.doc !== l.doc || copying !== l.closed) return;
  if (copying) {
    l.others?.forEach((o) => slide(l, o.el, 0));
    l.gap = null;
    l.closed = false;
    view.dispatch(view.state.tr.setMeta(lookKey, null));
  } else {
    l.closed = true;
    view.dispatch(view.state.tr.setMeta(lookKey, l.spans));
  }
}

/** The gap in the page a drop at ``clientY`` lands in, by the measured page;
 *  null when the look cannot say (the caller measures the page as it is). */
export function lookGap(view: EditorView, clientY: number): number | null {
  const l = look;
  if (!l?.others || !l.closed || l.view !== view || view.state.doc !== l.doc) return null;
  const k = gapAmong(l.others, clientY - view.dom.getBoundingClientRect().top);
  return k < l.others.length ? l.others[k].index : l.doc.childCount;
}

/** Each element's place on screen now, for the glide after the page changes. */
function tops(els: HTMLElement[]): Map<HTMLElement, number> {
  return new Map(els.map((el) => [el, el.getBoundingClientRect().top]));
}

/** From where they were drawn to where they now stand. */
function glide(was: Map<HTMLElement, number>, duration: number): void {
  if (!duration) return;
  for (const [el, top] of was) {
    if (!el.isConnected || typeof el.animate !== "function") continue;
    const dy = top - el.getBoundingClientRect().top;
    if (Math.abs(dy) > 0.5) el.animate([{ transform: `translateY(${dy}px)` }, { transform: "none" }], { duration, easing: "ease-out" });
  }
}

/** Take the room and the closing-up away (in ``tr``, or a transaction of its own). */
function open(l: Look, tr?: Transaction): Transaction {
  l.slides.forEach((a) => a.cancel());
  l.slides.clear();
  l.view.dom.style.minBlockSize = "";
  return (tr ?? l.view.state.tr).setMeta(lookKey, null);
}

/**
 * A drop on the page: dispatch ``tr`` (the move; null when the blocks land
 * where they were), with the blocks gliding from the picture into place and
 * the page round them gliding to where it now stands.
 */
export function landLook(view: EditorView, tr: Transaction | null, clientX: number, clientY: number): void {
  const l = look;
  if (!l || l.view !== view) {
    if (tr) view.dispatch(tr);
    return;
  }
  look = null;
  const was = tops((l.others ?? []).map((o) => o.el));
  // Nothing moved and the page did not change: the blocks land where they were.
  const where = !tr && view.state.doc === l.doc ? l.blocks : null;
  view.dispatch(open(l, tr ?? undefined));
  const duration = ms(LOOK.landMs);
  glide(was, duration);
  if (!duration) return;
  // The landed blocks, from where the picture was: where they were when
  // nothing moved, else what the move left selected (movePicked).
  let indices = where ?? [];
  if (tr) {
    const sel = view.state.selection;
    const from = blockIndex(view.state.doc, sel.from);
    const to = blockIndex(view.state.doc, Math.max(sel.from, sel.to - 1));
    indices = from < 0 ? [] : Array.from({ length: to - from + 1 }, (_, k) => from + k);
  }
  const landed = indices
    .map((i) => blockEl(view, view.state.doc, i))
    .filter((el): el is HTMLElement => !!el && !(l.others ?? []).some((o) => o.el === el));
  if (!landed.length || typeof landed[0].animate !== "function") return;
  const r = landed[0].getBoundingClientRect();
  const dx = clientX - l.hold.x - r.left;
  const dy = clientY - l.hold.y - r.top;
  landed.forEach((el) =>
    el.animate([{ transform: `translate(${dx}px, ${dy}px)` }, { transform: "none" }], { duration, easing: "ease-out" }),
  );
}

function blockIndex(doc: PMNode, pos: number): number {
  if (pos < 0 || pos > doc.content.size) return -1;
  return doc.resolve(Math.min(pos, doc.content.size)).index(0);
}

/**
 * The drag ended anywhere but on the page (or was given up): everything goes
 * back, gliding (``glideBack``), or at once.
 */
export function endLook(glideBack = true): void {
  const l = look;
  if (!l) return;
  look = null;
  if (l.view.isDestroyed) return;
  const was = tops((l.others ?? []).map((o) => o.el));
  l.view.dispatch(open(l));
  if (glideBack) glide(was, ms(LOOK.backMs));
}
