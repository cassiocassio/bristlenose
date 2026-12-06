/**
 * Whole blocks selected together, and moved together (docs/design-notebook.md
 * §9.4; owner, 4 Dec 2026).
 *
 * - **Shift-↑ and Shift-↓** grow and shrink a selection of blocks from its
 *   anchor, a block at a time, as in Finder and Notion. From a selected block
 *   they start one. From text they are the browser's until the text can go no
 *   further (the next block is a quote, a screen or a rule, which text can't
 *   enter); there, the selection becomes this block and the next.
 * - **One grip, several blocks:** dragging the grip of a block in the selection
 *   moves the whole selection, in its order, to the gap nearest the pointer, and
 *   it stays selected there. A grip outside the selection moves its own block.
 *   A line shows where it will land.
 *
 * The title is never in a selection of blocks: it is the document's first line
 * by rule, and nothing lands above it.
 */

import { Extension } from "@tiptap/core";
import {
  NodeSelection,
  Plugin,
  PluginKey,
  Selection,
  TextSelection,
  type EditorState,
  type SelectionBookmark,
} from "@tiptap/pm/state";
import { Decoration, DecorationSet, type EditorView } from "@tiptap/pm/view";
import type { Node as PMNode, Slice } from "@tiptap/pm/model";
import type { Mappable } from "@tiptap/pm/transform";
import { drawBlockFrames } from "../../utils/blockFrames";

/** Where top-level block ``index`` starts. */
export function blockStart(doc: PMNode, index: number): number {
  let pos = 0;
  for (let i = 0; i < index; i++) pos += doc.child(i).nodeSize;
  return pos;
}

/** The top-level blocks from ``anchorBlock`` to ``headBlock`` (child indices). */
export class BlockSelection extends Selection {
  readonly anchorBlock: number;
  readonly headBlock: number;

  constructor(doc: PMNode, anchorBlock: number, headBlock: number) {
    const lo = Math.min(anchorBlock, headBlock);
    const hi = Math.max(anchorBlock, headBlock);
    const $from = doc.resolve(blockStart(doc, lo));
    const $to = doc.resolve(blockStart(doc, hi) + doc.child(hi).nodeSize);
    const forward = headBlock >= anchorBlock;
    super(forward ? $from : $to, forward ? $to : $from);
    this.anchorBlock = anchorBlock;
    this.headBlock = headBlock;
  }

  /** The block indices, first to last. */
  get range(): [number, number] {
    return [Math.min(this.anchorBlock, this.headBlock), Math.max(this.anchorBlock, this.headBlock)];
  }

  map(doc: PMNode, mapping: Mappable): Selection {
    const from = mapping.map(this.from, 1);
    const to = mapping.map(this.to, -1);
    const sel = fromBoundaries(doc, this.head >= this.anchor ? from : to, this.head >= this.anchor ? to : from);
    return sel ?? Selection.near(doc.resolve(Math.min(from, doc.content.size)));
  }

  eq(other: Selection): boolean {
    return other instanceof BlockSelection && other.anchor === this.anchor && other.head === this.head;
  }

  toJSON() {
    return { type: "bnBlocks", anchor: this.anchorBlock, head: this.headBlock };
  }

  static fromJSON(doc: PMNode, json: { anchor: number; head: number }): Selection {
    return within(doc, json.anchor, json.head) ?? Selection.atStart(doc);
  }

  getBookmark(): SelectionBookmark {
    return new BlockBookmark(this.anchor, this.head);
  }
}
// Like a node selection: the blocks are drawn selected, and no text is.
BlockSelection.prototype.visible = false;
Selection.jsonID("bnBlocks", BlockSelection);

/** A selection of blocks ``a``–``b`` if both are blocks after the title. */
function within(doc: PMNode, a: number, b: number): BlockSelection | null {
  const last = doc.childCount - 1;
  if (a < 1 || b < 1 || a > last || b > last) return null;
  return new BlockSelection(doc, a, b);
}

/** The blocks between two top-level boundaries, or null if they aren't whole blocks. */
function fromBoundaries(doc: PMNode, anchor: number, head: number): BlockSelection | null {
  if (anchor === head || anchor < 0 || head < 0 || anchor > doc.content.size || head > doc.content.size) return null;
  const $a = doc.resolve(anchor);
  const $h = doc.resolve(head);
  if ($a.depth !== 0 || $h.depth !== 0) return null;
  return head > anchor ? within(doc, $a.index(0), $h.index(0) - 1) : within(doc, $a.index(0) - 1, $h.index(0));
}

class BlockBookmark implements SelectionBookmark {
  constructor(
    readonly anchor: number,
    readonly head: number,
  ) {}
  map(mapping: Mappable): SelectionBookmark {
    return new BlockBookmark(mapping.map(this.anchor), mapping.map(this.head));
  }
  resolve(doc: PMNode): Selection {
    return fromBoundaries(doc, this.anchor, this.head) ?? Selection.near(doc.resolve(Math.min(this.head, doc.content.size)));
  }
}

/** One block selected: a quote, screen or rule as the node selection it is
 *  elsewhere (its keys and drawing are that selection's), text as a block. */
function single(doc: PMNode, index: number): Selection {
  const node = doc.child(index);
  return node.isAtom && NodeSelection.isSelectable(node)
    ? NodeSelection.create(doc, blockStart(doc, index))
    : new BlockSelection(doc, index, index);
}

/** Text the caret can't enter: a quote, a screen, a rule. */
const closed = (node: PMNode) => node.isAtom || node.isLeaf;

/**
 * Shift-↑/↓: the selection one block further, ``"stay"`` at the document's
 * edge, or null to leave the key to the browser.
 */
export function extendedSelection(view: EditorView, down: boolean): Selection | "stay" | null {
  const { doc, selection } = view.state;
  const last = doc.childCount - 1;
  const step = down ? 1 : -1;
  let anchor: number;
  let head: number;
  if (selection instanceof BlockSelection) {
    anchor = selection.anchorBlock;
    head = selection.headBlock;
  } else if (selection instanceof NodeSelection && selection.$from.depth === 0) {
    anchor = head = selection.$from.index(0);
    if (anchor < 1) return null;
  } else if (selection instanceof TextSelection) {
    const $head = selection.$head;
    if ($head.depth === 0) return null;
    const here = $head.index(0);
    const there = here + step;
    if (here < 1 || there < 1 || there > last || !closed(doc.child(there))) return null;
    // Only at the edge of this block's last (or first) line of text.
    if (!view.endOfTextblock(down ? "down" : "up")) return null;
    const beyond = Selection.findFrom(doc.resolve(down ? $head.after($head.depth) : $head.before($head.depth)), step, true);
    const edge = down ? blockStart(doc, here) + doc.child(here).nodeSize : blockStart(doc, here);
    if (beyond && (down ? beyond.from < edge : beyond.from > edge)) return null;
    const from = selection.$anchor.depth === 0 ? here : Math.max(1, selection.$anchor.index(0));
    return new BlockSelection(doc, from, there);
  } else {
    return null;
  }
  const next = head + step;
  if (next < 1 || next > last) return "stay";
  return next === anchor ? single(doc, anchor) : new BlockSelection(doc, anchor, next);
}

// ── Moving blocks by their grip ──────────────────────────────────────────

/** The drag under way inside the document (one pointer, so one at a time): the
 *  blocks it carries, taken when it starts, and the document it started in.
 *  `span` is where those blocks are now: mapped through every change made while
 *  the drag runs (the server's targeted changes included; a whole-document
 *  replace leaves it nowhere, and that drop is refused), so a drop moves what was
 *  picked up, wherever it has got to (docs/design-notebook-margin-states.md, F2).
 *  `kinds` is what was picked up, to check the blocks at `span` are still those. */
interface Carry {
  range: [number, number] | null;
  evidence: boolean;
  doc: PMNode;
  span: { from: number; to: number } | null;
  kinds: { type: string; id: string | null }[];
  /** The page stopped being editable mid-drag (F1): no line is drawn, and the
   *  drop moves nothing, even if the page is editable again by then. */
  dead?: boolean;
}
let carry: Carry | null = null;

const sliceHoldsEvidence = (slice: Slice) => {
  let found = false;
  slice.content.descendants((n) => {
    if (n.type.name === "evidence") found = true;
    return !found;
  });
  return found;
};

/** The blocks a drag carries, where they are in `doc` now, or null if any of
 *  them is gone (or something came between them) since it was picked up. */
function carriedNow(was: Carry, doc: PMNode): [number, number] | null {
  if (!was.range || !was.span) return null;
  if (was.doc === doc) return was.range;
  const { from, to } = was.span;
  if (from >= to || to > doc.content.size) return null;
  const $from = doc.resolve(from);
  const $to = doc.resolve(to);
  if ($from.depth !== 0 || $to.depth !== 0) return null;
  const lo = $from.index(0);
  const hi = $to.index(0) - 1;
  if (lo < 1 || hi - lo !== was.kinds.length - 1) return null;
  for (let i = 0; i < was.kinds.length; i++) {
    const node = doc.child(lo + i);
    const kind = was.kinds[i];
    if (node.type.name !== kind.type || (kind.id !== null && String(node.attrs.blockId) !== kind.id)) return null;
  }
  return [lo, hi];
}

/** For a block's node view: let the drag through to the document while blocks
 *  are being moved, so they can be dropped over a card as well as text. */
export function isCarrying(): boolean {
  return carry !== null;
}

/** The gap (0…childCount) a drop at ``clientY`` lands in: before the first
 *  block whose middle is below the pointer. Never above the title. */
export function gapAt(view: EditorView, clientY: number): number {
  const { doc } = view.state;
  let pos = 0;
  for (let i = 0; i < doc.childCount; i++) {
    const dom = view.nodeDOM(pos) as HTMLElement | null;
    const r = dom?.getBoundingClientRect?.();
    if (r && clientY < r.top + r.height / 2) return Math.max(1, i);
    pos += doc.child(i).nodeSize;
  }
  return doc.childCount;
}

/** The top-level block whose DOM holds ``target``, or -1. */
function blockOf(view: EditorView, target: Node | null): number {
  const { doc } = view.state;
  let pos = 0;
  for (let i = 0; i < doc.childCount; i++) {
    const dom = view.nodeDOM(pos);
    if (target && dom && dom.contains(target)) return i;
    pos += doc.child(i).nodeSize;
  }
  return -1;
}

/** The blocks a drag from ``target`` carries: the selection of blocks when the
 *  grip is in it, else the grip's own block when it is a quote or other card.
 *  Null for any other drag (text), which is ProseMirror's own. */
export function carriedFrom(view: EditorView, target: Node | null): [number, number] | null {
  const i = blockOf(view, target);
  if (i < 1) return null;
  const sel = view.state.selection;
  if (sel instanceof BlockSelection && i >= sel.range[0] && i <= sel.range[1]) return sel.range;
  const node = view.state.doc.child(i);
  return node.isAtom && target instanceof Element && target.closest("[data-node-view-wrapper], [draggable]") ? [i, i] : null;
}

const holdsEvidence = (doc: PMNode, lo: number, hi: number) => {
  for (let i = lo; i <= hi; i++) if (doc.child(i).type.name === "evidence") return true;
  return false;
};

/** Move blocks ``lo``–``hi`` to ``gap``; null when that is where they are. */
export function moveBlocks(state: EditorState, lo: number, hi: number, gap: number) {
  if (gap >= lo && gap <= hi + 1) return null;
  const { doc } = state;
  const from = blockStart(doc, lo);
  const to = blockStart(doc, hi) + doc.child(hi).nodeSize;
  const content = doc.slice(from, to).content;
  const tr = state.tr.delete(from, to);
  tr.insert(tr.mapping.map(blockStart(doc, gap)), content);
  const n = hi - lo + 1;
  const first = gap < lo ? gap : gap - n;
  tr.setSelection(n === 1 ? single(tr.doc, first) : new BlockSelection(tr.doc, first, first + n - 1));
  // Named for Edit ▸ Undo (undoNames.ts's UNDO_NAME; a literal, as that module
  // reaches back here through evidence.ts).
  return tr.setMeta("uiEvent", "drop").setMeta("bnUndoName", "moveBlock").scrollIntoView();
}

const isHeading = (node: PMNode) => node.type.name === "heading";

/** A heading moves with its section: the blocks under it, up to the next heading. */
export function sectionSpan(doc: PMNode, index: number): number {
  if (!isHeading(doc.child(index))) return 1;
  let j = index + 1;
  while (j < doc.childCount && !isHeading(doc.child(j))) j++;
  return j - index;
}

/**
 * ⌥⌘↑ and ⌥⌘↓ (Format ▸ Move Block Up / Down; §7.3's alternative to a drag):
 * the selected blocks one place up or down, or the block the caret is in, a
 * heading with its section, past the neighbouring section when it is one. The
 * caret stays where it was in the text. Null at the page's ends.
 */
export function moveBlockBy(state: EditorState, up: boolean) {
  const { doc, selection } = state;
  const many = selection instanceof BlockSelection;
  let lo: number;
  let hi: number;
  if (selection instanceof BlockSelection) {
    [lo, hi] = selection.range;
  } else {
    if (selection instanceof NodeSelection && selection.$from.depth === 0) lo = selection.$from.index(0);
    else if (selection.$head.depth >= 1) lo = selection.$head.index(0);
    else return null;
    if (lo < 1) return null;
    hi = lo + sectionSpan(doc, lo) - 1;
  }
  const section = !many && isHeading(doc.child(lo));
  let gap: number;
  if (up) {
    let j = lo - 1;
    if (j < 1) return null;
    if (section) while (j > 1 && !isHeading(doc.child(j))) j--;
    gap = j;
  } else {
    const j = hi + 1;
    if (j > doc.childCount - 1) return null;
    gap = section && isHeading(doc.child(j)) ? j + sectionSpan(doc, j) : j + 1;
  }
  const tr = moveBlocks(state, lo, hi, gap);
  if (!tr) return null;
  if (selection instanceof TextSelection) {
    // The caret stays where it was in the moved words. A selection reaching into
    // another block keeps only its moving end (found by review: its other end
    // is not in the moved block, and mapped as if it were it could fall outside
    // the page).
    const from = blockStart(doc, lo);
    const span = blockStart(doc, hi) + doc.child(hi).nodeSize - from; // the moved blocks' size
    const to = blockStart(tr.doc, gap < lo ? gap : gap - (hi - lo + 1));
    const inside = (p: number) => p > from && p < from + span;
    const head = to + (selection.head - from);
    const anchor = inside(selection.anchor) ? to + (selection.anchor - from) : head;
    tr.setSelection(TextSelection.create(tr.doc, anchor, head));
  }
  return tr.setMeta("uiEvent", null);
}

const key = new PluginKey<number | null>("bnBlockSelection");

/** The selected blocks' DOM, as one run (a selection of blocks is contiguous):
 *  every block of a block selection, or the one top-level block a node
 *  selection holds (a card picked by its grip). */
function selectedBlocks(view: EditorView): HTMLElement[][] {
  const sel = view.state.selection;
  const run: HTMLElement[] = [];
  if (sel instanceof BlockSelection) {
    view.state.doc.nodesBetween(sel.from, sel.to, (_node, pos) => {
      const dom = view.nodeDOM(pos);
      if (dom instanceof HTMLElement) run.push(dom);
      return false;
    });
  } else if (sel instanceof NodeSelection && sel.$from.depth === 0) {
    const dom = view.nodeDOM(sel.from);
    if (dom instanceof HTMLElement) run.push(dom);
  }
  return run.length ? [run] : [];
}

function setGap(view: EditorView, gap: number | null) {
  if (key.getState(view.state) !== gap) view.dispatch(view.state.tr.setMeta(key, gap));
}

function endCarry(view: EditorView) {
  carry = null;
  view.dom.classList.remove("bn-nb-carrying");
  setGap(view, null);
}

export interface BlockSelectionOptions {
  /** Said in the status region when a drop moved nothing because a block it
   *  carried left the page while it was being dragged. */
  onMoveRefused: () => void;
}

export const BlockSelectionExt = Extension.create<BlockSelectionOptions>({
  name: "bnBlockSelection",
  addOptions: () => ({ onMoveRefused: () => {} }),
  // Before the editor's keymaps and the evidence guard: Shift-arrows are ours first.
  priority: 1001,
  addProseMirrorPlugins() {
    const options = this.options;
    return [
      new Plugin<number | null>({
        key,
        // A drag whose card left the page mid-way (the server took it out) ends
        // with no dragend here. The next press or key, or a dragend anywhere,
        // ends it, so the guard on pasted quotes never stays switched off.
        view: (editorView) => {
          const backstop = () => {
            if (carry) endCarry(editorView);
          };
          const types = ["mousedown", "keydown", "dragend"] as const;
          types.forEach((t) => window.addEventListener(t, backstop, true));
          // The selection's look: the design system's block frame, drawn behind
          // each selected block (utils/blockFrames.ts), again on every change
          // and whenever the page reflows (a resize, a card's text arriving).
          const host = editorView.dom.parentElement;
          const draw = () => {
            if (host) drawBlockFrames(host, selectedBlocks(editorView));
          };
          const reflow = typeof ResizeObserver === "function" ? new ResizeObserver(draw) : null;
          reflow?.observe(editorView.dom);
          // A card's empty title or note slot joins its frame while it is typed
          // in, and leaves it after (blockFrames.contentBox): focus is no change
          // of the editor's state, so it is listened for.
          // After the event, once focus has settled on its new element.
          const focus = ["focusin", "focusout"] as const;
          const settle = () => queueMicrotask(draw);
          focus.forEach((t) => editorView.dom.addEventListener(t, settle));
          draw();
          return {
            update: draw,
            destroy: () => {
              types.forEach((t) => window.removeEventListener(t, backstop, true));
              focus.forEach((t) => editorView.dom.removeEventListener(t, settle));
              reflow?.disconnect();
              if (host) drawBlockFrames(host, []);
            },
          };
        },
        state: {
          init: () => null,
          apply: (tr, gap) => {
            // What a drag carries follows every change while it runs: its start
            // stays after a block put just before it, its end before one put
            // just after it.
            if (carry?.span && tr.docChanged) {
              carry.span = { from: tr.mapping.map(carry.span.from, 1), to: tr.mapping.map(carry.span.to, -1) };
            }
            const meta = tr.getMeta(key) as number | null | undefined;
            if (meta !== undefined) return meta;
            return gap === null || !tr.docChanged ? gap : null;
          },
        },
        props: {
          decorations: (state) => {
            const decos: Decoration[] = [];
            const sel = state.selection;
            if (sel instanceof BlockSelection) {
              state.doc.nodesBetween(sel.from, sel.to, (node, pos) => {
                decos.push(Decoration.node(pos, pos + node.nodeSize, { class: "bn-nb-in-selection" }));
                return false;
              });
            }
            const gap = key.getState(state);
            if (gap !== null && gap !== undefined) {
              decos.push(
                Decoration.widget(blockStart(state.doc, gap), () => {
                  const line = document.createElement("div");
                  line.className = "bn-nb-drop-line";
                  line.setAttribute("aria-hidden", "true");
                  return line;
                }, { key: "bn-drop", side: -1 }),
              );
            }
            return decos.length ? DecorationSet.create(state.doc, decos) : null;
          },
          // Dictation, an input method or a spelling fix arrives as text input, not
          // a key: it never replaces a selection of blocks either.
          handleTextInput: (view) => view.state.selection instanceof BlockSelection,
          handleKeyDown: (view, event) => {
            const sel = view.state.selection;
            if ((event.key === "ArrowUp" || event.key === "ArrowDown") && event.altKey && (event.metaKey || event.ctrlKey) && !event.shiftKey) {
              if (!view.editable) return false;
              const tr = moveBlockBy(view.state, event.key === "ArrowUp");
              if (tr) view.dispatch(tr);
              return true; // at an end too: the key is the page's, not the browser's
            }
            if ((event.key === "ArrowUp" || event.key === "ArrowDown") && event.shiftKey && !event.metaKey && !event.ctrlKey && !event.altKey) {
              const next = extendedSelection(view, event.key === "ArrowDown");
              if (next === null) return false;
              if (next !== "stay") view.dispatch(view.state.tr.setSelection(next).scrollIntoView());
              return true;
            }
            // Typing never replaces a selection of blocks; Delete and Backspace do.
            return sel instanceof BlockSelection && event.key.length === 1 && !event.metaKey && !event.ctrlKey;
          },
          // A drag of evidence always moves it: a copy would be a second card for
          // one block, which the server keeps only once.
          dragCopies: () => (carry?.evidence ? false : (undefined as unknown as boolean)),
          handleDOMEvents: {
            compositionstart: (view, event) => {
              if (!(view.state.selection instanceof BlockSelection)) return false;
              event.preventDefault();
              return true;
            },
            // A paste is never a drop: whatever a lost drag left behind ends here.
            paste: (view) => {
              if (carry) endCarry(view);
              return false;
            },
            dragstart: (view, event) => {
              // A window that is only reading moves nothing: no fade, no line.
              if (!view.editable) return false;
              const range = carriedFrom(view, event.target as Node | null);
              const sel = view.state.selection;
              let evidence = range ? holdsEvidence(view.state.doc, range[0], range[1]) : false;
              if (!range && !sel.empty) {
                view.state.doc.nodesBetween(sel.from, sel.to, (n) => {
                  if (n.type.name === "evidence") evidence = true;
                  return !evidence;
                });
              }
              const { doc } = view.state;
              carry = {
                range,
                evidence,
                doc,
                span: range ? { from: blockStart(doc, range[0]), to: blockStart(doc, range[1]) + doc.child(range[1]).nodeSize } : null,
                kinds: range
                  ? Array.from({ length: range[1] - range[0] + 1 }, (_, k) => {
                      const node = doc.child(range[0] + k);
                      return { type: node.type.name, id: node.type.name === "evidence" ? String(node.attrs.blockId) : null };
                    })
                  : [],
              };
              // Fade what it carries, once the browser has taken its picture of the drag.
              if (range && range[1] > range[0]) setTimeout(() => carry && view.dom.classList.add("bn-nb-carrying"), 0);
              return false;
            },
            dragover: (view, event) => {
              if (!carry?.range || carry.dead) return false;
              // The window lost the lease mid-drag: ProseMirror runs this handler
              // on a page that is only reading, and then refuses the drop. Put
              // the line and the fade away, so nothing promises a drop (F1). The
              // carry stays, marked dead, so a page editable again by the drop
              // still moves nothing: ending it here let ProseMirror's own move
              // run, which takes a card out where it was and puts nothing back
              // (review, 6 Dec).
              if (!view.editable) {
                carry.dead = true;
                view.dom.classList.remove("bn-nb-carrying");
                setGap(view, null);
                return false;
              }
              setGap(view, gapAt(view, event.clientY));
              return false;
            },
            dragleave: (view, event) => {
              const to = event.relatedTarget as Node | null;
              if (carry && !(to && view.dom.contains(to))) setGap(view, null);
              return false;
            },
            dragend: (view) => {
              endCarry(view);
              return false;
            },
          },
          handleDrop: (view, event, _slice, moved) => {
            const was = carry;
            endCarry(view);
            if (was?.dead) {
              if (moved) options.onMoveRefused();
              return true;
            }
            // A move of cards with no carry left to place them (ended early by a
            // key, a press or a paste): ProseMirror's own move would take the
            // cards out where they were, and the guard has already stripped them
            // from what it would put in. Move nothing (review, 6 Dec).
            if (!was && moved && view.dragging && sliceHoldsEvidence(view.dragging.slice)) {
              options.onMoveRefused();
              return true;
            }
            if (!was?.range || !moved) return false;
            // The page may have changed under the drag (the server's word
            // arrived): move the blocks where they are now. If one of them left
            // the page, move nothing, and say so (F2).
            const range = carriedNow(was, view.state.doc);
            if (!range) {
              options.onMoveRefused();
              return true;
            }
            const tr = moveBlocks(view.state, range[0], range[1], gapAt(view, event.clientY));
            if (tr) view.dispatch(tr);
            view.focus();
            return true;
          },
        },
      }),
    ];
  },
});
