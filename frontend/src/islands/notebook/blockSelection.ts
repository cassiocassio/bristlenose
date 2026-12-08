/**
 * Whole blocks selected together, and moved together (docs/design-notebook.md
 * §9.4; owner, 4 Dec 2026).
 *
 * - **Shift-↑ and Shift-↓** grow and shrink a selection of blocks from its
 *   anchor, a block at a time, as in Finder and Notion; blocks picked apart
 *   from that run stay picked (owner, 8 Dec 2026). From a selected block they
 *   start one. From text they are the browser's until the text can go no
 *   further (the next block is a quote, a screen or a rule, which text can't
 *   enter); there, the selection becomes this block and the next.
 * - **Shift-click on a grip** extends the selection to that block the same way.
 * - **↑ and ↓ alone, with blocks picked,** move them, as ⌥⌘↑/↓ does (owner,
 *   8 Dec 2026, to try: if it feels wrong, the arrows go back to moving the
 *   selection, as in the Quotes lens, and a drag or Cut and Paste moves
 *   blocks). "Picked" is a selection of blocks, or a card picked by its grip or
 *   ⌘-click; a card the caret merely arrived on is not, so arrowing through
 *   the page never moves a card.
 * - **One grip, several blocks:** dragging the grip of a block in the selection
 *   moves the whole selection, in its order, to the gap nearest the pointer, and
 *   it stays selected there. A grip outside the selection moves its own block.
 *   They close up where they were and the page makes room where they will
 *   land (carryLook.ts); a copy, or a page changed mid-drag, shows a line.
 *
 * - **⌘-click on a card** (Ctrl-click off the Mac) picks it or lets it go,
 *   so a selection of blocks may have gaps (owner, 6 Dec 2026: scattered
 *   selections are wanted). Everything that acts on a selection acts on the
 *   blocks picked, in page order: Move gathers them above the block before
 *   the first, or below the block after the last (§9 #5 (a), ruled 7 Dec), a
 *   drag or a cut and paste gathers them, Delete removes them.
 *
 * The title is never in a selection of blocks: it is the document's first line
 * by rule, and nothing lands above it.
 */

import { Extension, getTextBetween, getTextSerializersFromSchema } from "@tiptap/core";
import {
  NodeSelection,
  Plugin,
  PluginKey,
  Selection,
  SelectionRange,
  TextSelection,
  type EditorState,
  type SelectionBookmark,
} from "@tiptap/pm/state";
import { Decoration, DecorationSet, type EditorView } from "@tiptap/pm/view";
import { Fragment, Slice, type Node as PMNode, type Schema } from "@tiptap/pm/model";
import type { Mappable } from "@tiptap/pm/transform";
import { drawBlockFrames } from "../../utils/blockFrames";
import { isMac } from "../../utils/platform";
import { carryLookPlugin, endLook, landLook, liftLook, lookCopying, lookGap, lookOver } from "./carryLook";

/** Where top-level block ``index`` starts. */
export function blockStart(doc: PMNode, index: number): number {
  let pos = 0;
  for (let i = 0; i < index; i++) pos += doc.child(i).nodeSize;
  return pos;
}

/** Where top-level block ``index`` ends. */
const blockEnd = (doc: PMNode, index: number) => blockStart(doc, index) + doc.child(index).nodeSize;

/** Picked block indices as runs of neighbours, each ``[first, last]``. */
export function runsOf(blocks: readonly number[]): [number, number][] {
  const runs: [number, number][] = [];
  for (const i of blocks) {
    const last = runs[runs.length - 1];
    if (last && i === last[1] + 1) last[1] = i;
    else runs.push([i, i]);
  }
  return runs;
}

/**
 * Top-level blocks selected whole (child indices): the run from
 * ``anchorBlock`` to ``headBlock``, or, given ``blocks``, any set of them, with
 * gaps (⌘-click). Each run of neighbours is one of ProseMirror's selection
 * ranges, so a delete, a cut and a paste act on every picked block, and a paste
 * lands where the first one was.
 */
export class BlockSelection extends Selection {
  readonly anchorBlock: number;
  readonly headBlock: number;
  /** The picked blocks, first to last. */
  readonly blocks: readonly number[];

  constructor(doc: PMNode, anchorBlock: number, headBlock: number, blocks?: readonly number[]) {
    const lo = Math.min(anchorBlock, headBlock);
    const hi = Math.max(anchorBlock, headBlock);
    const picked = blocks ?? Array.from({ length: hi - lo + 1 }, (_, k) => lo + k);
    const ranges = runsOf(picked).map(
      ([a, b]) => new SelectionRange(doc.resolve(blockStart(doc, a)), doc.resolve(blockEnd(doc, b))),
    );
    const $from = ranges[0].$from;
    const $to = ranges[ranges.length - 1].$to;
    const forward = headBlock >= anchorBlock;
    super(forward ? $from : $to, forward ? $to : $from, ranges);
    this.anchorBlock = anchorBlock;
    this.headBlock = headBlock;
    this.blocks = picked;
  }

  /** The first and last picked blocks. */
  get range(): [number, number] {
    return [this.blocks[0], this.blocks[this.blocks.length - 1]];
  }

  /** One run, no gaps. */
  get contiguous(): boolean {
    return this.range[1] - this.range[0] + 1 === this.blocks.length;
  }

  map(doc: PMNode, mapping: Mappable): Selection {
    if (!this.contiguous) {
      // Each picked block where it is now; a block that went leaves the set.
      const old = this.$anchor.doc;
      const now = this.blocks
        .map((i) => wholeBlock(doc, mapping.map(blockStart(old, i), 1), mapping.map(blockEnd(old, i), -1)))
        .map((j, k) => ({ j, was: this.blocks[k] }))
        .filter((x): x is { j: number; was: number } => x.j !== null);
      if (!now.length) return Selection.near(doc.resolve(Math.min(mapping.map(this.from), doc.content.size)));
      const anchor = now.find((x) => x.was === this.anchorBlock)?.j ?? now[0].j;
      return picked(doc, now.map((x) => x.j), anchor);
    }
    const from = mapping.map(this.from, 1);
    const to = mapping.map(this.to, -1);
    const sel = fromBoundaries(doc, this.head >= this.anchor ? from : to, this.head >= this.anchor ? to : from);
    return sel ?? Selection.near(doc.resolve(Math.min(from, doc.content.size)));
  }

  /** The picked blocks, in page order (a cut's or copy's content). */
  content(): Slice {
    const doc = this.$anchor.doc;
    return new Slice(Fragment.fromArray(this.blocks.map((i) => doc.child(i))), 0, 0);
  }

  eq(other: Selection): boolean {
    return (
      other instanceof BlockSelection &&
      other.anchor === this.anchor &&
      other.head === this.head &&
      other.anchorBlock === this.anchorBlock &&
      other.headBlock === this.headBlock &&
      other.blocks.length === this.blocks.length &&
      other.blocks.every((b, k) => b === this.blocks[k])
    );
  }

  toJSON() {
    const lo = Math.min(this.anchorBlock, this.headBlock);
    const hi = Math.max(this.anchorBlock, this.headBlock);
    return this.contiguous && this.range[0] === lo && this.range[1] === hi
      ? { type: "bnBlocks", anchor: this.anchorBlock, head: this.headBlock }
      : { type: "bnBlocks", anchor: this.anchorBlock, head: this.headBlock, blocks: [...this.blocks] };
  }

  static fromJSON(doc: PMNode, json: { anchor: number; head: number; blocks?: number[] }): Selection {
    if (json.blocks) {
      const last = doc.childCount - 1;
      const ok = json.blocks.filter((i) => Number.isInteger(i) && i >= 1 && i <= last);
      if (ok.length) return picked(doc, ok, ok.includes(json.anchor) ? json.anchor : ok[0]);
    }
    return within(doc, json.anchor, json.head) ?? Selection.atStart(doc);
  }

  getBookmark(): SelectionBookmark {
    if (!this.contiguous) {
      const doc = this.$anchor.doc;
      const spans = this.blocks.map((i) => [blockStart(doc, i), blockEnd(doc, i)] as [number, number]);
      return new PickedBookmark(spans, this.blocks.indexOf(this.anchorBlock));
    }
    return new BlockBookmark(this.anchor, this.head);
  }
}

/** The top-level block exactly from ``from`` to ``to`` in ``doc``, or null. */
function wholeBlock(doc: PMNode, from: number, to: number): number | null {
  if (from >= to || to > doc.content.size) return null;
  const $from = doc.resolve(from);
  if ($from.depth !== 0) return null;
  const j = $from.index(0);
  return j >= 1 && j < doc.childCount && from + doc.child(j).nodeSize === to ? j : null;
}

/** A selection of the blocks in ``set`` (any order, any gaps), anchored at
 *  ``anchor``: one block alone is selected as `single` selects it. */
export function picked(doc: PMNode, set: readonly number[], anchor: number): Selection {
  const blocks = [...new Set(set)].sort((a, b) => a - b);
  if (blocks.length === 1) return single(doc, blocks[0]);
  const lo = blocks[0];
  const hi = blocks[blocks.length - 1];
  if (hi - lo + 1 === blocks.length) {
    // A run again: anchored at the end away from the block just picked, so
    // Shift-↑/↓ goes on from it.
    return anchor === lo ? new BlockSelection(doc, hi, lo) : new BlockSelection(doc, lo, hi);
  }
  return new BlockSelection(doc, anchor, anchor, blocks);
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

class PickedBookmark implements SelectionBookmark {
  constructor(
    readonly spans: [number, number][],
    readonly anchorAt: number,
  ) {}
  map(mapping: Mappable): SelectionBookmark {
    return new PickedBookmark(
      this.spans.map(([a, b]) => [mapping.map(a, 1), mapping.map(b, -1)]),
      this.anchorAt,
    );
  }
  resolve(doc: PMNode): Selection {
    const now = this.spans.map(([a, b]) => wholeBlock(doc, a, b));
    const kept = now.filter((j): j is number => j !== null);
    if (!kept.length) return Selection.near(doc.resolve(Math.min(this.spans[0][0], doc.content.size)));
    return picked(doc, kept, now[this.anchorAt] ?? kept[0]);
  }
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
  return extendPick(view.state, next) ?? "stay";
}

/**
 * The selection extended to block ``to`` (Shift-↑/↓, Shift-click on a grip;
 * owner, 8 Dec 2026): the run from the anchor to ``to``, with any blocks picked
 * apart from that run still picked, as the Finder keeps them. Null when
 * nothing is picked to extend from, or ``to`` is not a block after the title.
 */
export function extendPick(state: EditorState, to: number): Selection | null {
  const { doc, selection } = state;
  if (to < 1 || to > doc.childCount - 1) return null;
  let anchor: number;
  let others: number[] = [];
  if (selection instanceof BlockSelection) {
    anchor = selection.anchorBlock;
    const lo = Math.min(anchor, selection.headBlock);
    const hi = Math.max(anchor, selection.headBlock);
    others = selection.blocks.filter((i) => i < lo || i > hi);
  } else if (selection instanceof NodeSelection && selection.$from.depth === 0 && selection.$from.index(0) >= 1) {
    anchor = selection.$from.index(0);
  } else {
    return null;
  }
  if (to === anchor && !others.length) return single(doc, anchor);
  const lo = Math.min(anchor, to);
  const run = Array.from({ length: Math.abs(to - anchor) + 1 }, (_, k) => lo + k);
  const set = [...new Set([...others, ...run])].sort((a, b) => a - b);
  return new BlockSelection(doc, anchor, to, set);
}

// ── Moving blocks by their grip ──────────────────────────────────────────

/** The drag under way inside the document (one pointer, so one at a time): the
 *  blocks it carries, taken when it starts (in page order, gaps and all), and
 *  the document it started in. `spans` are where those blocks are now: each
 *  mapped through every change made while the drag runs (the server's targeted
 *  changes included; a whole-document replace leaves them nowhere, and that
 *  drop is refused), so a drop moves what was picked up, wherever it has got to
 *  (docs/design-notebook-margin-states.md, F2). `kinds` is what was picked up,
 *  to check the blocks at `spans` are still those. */
interface Carry {
  blocks: number[] | null;
  evidence: boolean;
  doc: PMNode;
  spans: { from: number; to: number }[];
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
 *  them is gone (or is no longer the block picked up) since it was lifted. */
function carriedNow(was: Carry, doc: PMNode): number[] | null {
  if (!was.blocks) return null;
  if (was.doc === doc) return was.blocks;
  const now: number[] = [];
  for (let k = 0; k < was.spans.length; k++) {
    const j = wholeBlock(doc, was.spans[k].from, was.spans[k].to);
    if (j === null) return null;
    const node = doc.child(j);
    const kind = was.kinds[k];
    if (node.type.name !== kind.type || (kind.id !== null && String(node.attrs.blockId) !== kind.id)) return null;
    now.push(j);
  }
  return now;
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

/** The blocks a drag from ``target`` carries: the picked blocks when the
 *  grip is on one of them (gaps and all), else the grip's own block when it is a
 *  quote or other card. Null for any other drag (text), which is ProseMirror's own. */
export function carriedFrom(view: EditorView, target: Node | null): number[] | null {
  const i = blockOf(view, target);
  if (i < 1) return null;
  const sel = view.state.selection;
  if (sel instanceof BlockSelection && sel.blocks.includes(i)) return [...sel.blocks];
  const node = view.state.doc.child(i);
  return node.isAtom && target instanceof Element && target.closest("[data-node-view-wrapper], [draggable]") ? [i] : null;
}

const holdsEvidence = (doc: PMNode, blocks: readonly number[]) =>
  blocks.some((i) => doc.child(i).type.name === "evidence");

/** The words of ``slice``, as the editor's own copy writes them (chips by their
 *  text). TipTap's clipboard text reads the selection, not the slice, so a drag
 *  from the grip of a block not picked would get the selection's words
 *  (review, 8 Dec): this reads the slice. */
export function sliceText(schema: Schema, slice: Slice): string {
  const holder = schema.topNodeType.create(null, slice.content);
  return getTextBetween(holder, { from: 0, to: holder.content.size }, {
    blockSeparator: "\n\n",
    textSerializers: getTextSerializersFromSchema(schema),
  });
}

/** A click on block ``index``'s grip: that block picked alone, or with the
 *  pick key, joining or leaving the blocks picked (the lab's grip table, §5). */
export function gripPick(state: EditorState, index: number, toggle: boolean): Selection {
  return toggle ? togglePicked(state, index) : picked(state.doc, [index], index);
}

/**
 * Lift ``blocks`` (page order, gaps allowed) for a drag ProseMirror does not
 * start itself: from a text block's grip in the gutter, outside the page, or
 * of picked blocks with gaps, whose own dragstart would carry only the first
 * run. The drag says every block (a drop outside the page, a copy-drag), and
 * the drop on the page moves them (`handleDrop`). It offers copy or move, as
 * ProseMirror's own drag does: inside the page a quote still only moves
 * (`dragCopies`), and another app may take a copy of the words (review, 8 Dec).
 */
export function startCarry(view: EditorView, blocks: number[], dt: DataTransfer | null): void {
  const { doc } = view.state;
  const evidence = holdsEvidence(doc, blocks);
  carry = {
    blocks,
    evidence,
    doc,
    spans: blocks.map((i) => ({ from: blockStart(doc, i), to: blockEnd(doc, i) })),
    kinds: blocks.map((i) => {
      const node = doc.child(i);
      return { type: node.type.name, id: node.type.name === "evidence" ? String(node.attrs.blockId) : null };
    }),
  };
  if (blocks.length > 1) setTimeout(() => carry && view.dom.classList.add("bn-nb-carrying"), 0);
  const slice = new Slice(Fragment.fromArray(blocks.map((i) => doc.child(i))), 0, 0);
  if (dt) {
    const { dom } = view.serializeForClipboard(slice);
    dt.clearData();
    dt.setData("text/html", dom.innerHTML);
    dt.setData("text/plain", sliceText(view.state.schema, slice));
    dt.effectAllowed = "copyMove";
  }
  (view as unknown as { dragging: { slice: Slice; move: boolean } | null }).dragging = { slice, move: true };
}

/** Move blocks ``lo``–``hi`` to ``gap``; null when that is where they are. */
export function moveBlocks(state: EditorState, lo: number, hi: number, gap: number) {
  return movePicked(state, Array.from({ length: hi - lo + 1 }, (_, k) => lo + k), gap);
}

/**
 * Move the picked ``blocks`` (page order, gaps allowed) to ``gap``: they land
 * there together in their order, and the blocks left behind close up in theirs
 * (A, C, E among A–F dropped after F give B D F A C E). They stay selected.
 * Null when they are one run already at that gap.
 */
export function movePicked(state: EditorState, blocks: readonly number[], gap: number) {
  const n = blocks.length;
  const lo = blocks[0];
  const hi = blocks[n - 1];
  if (hi - lo + 1 === n && gap >= lo && gap <= hi + 1) return null;
  const { doc } = state;
  const content = Fragment.fromArray(blocks.map((i) => doc.child(i)));
  const tr = state.tr;
  // Last first, so the positions of those before stay as they were.
  for (let k = n - 1; k >= 0; k--) tr.delete(blockStart(doc, blocks[k]), blockEnd(doc, blocks[k]));
  tr.insert(tr.mapping.map(blockStart(doc, gap)), content);
  const first = gap - blocks.filter((i) => i < gap).length;
  tr.setSelection(n === 1 ? single(tr.doc, first) : new BlockSelection(tr.doc, first, first + n - 1));
  // Named for Edit ▸ Undo (undoNames.ts's UNDO_NAME; a literal, as that module
  // reaches back here through evidence.ts).
  return asPicked(tr).setMeta("uiEvent", "drop").setMeta("bnUndoName", "moveBlock").scrollIntoView();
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
 *
 * Picked blocks with gaps are gathered as they move, as a drop gathers them
 * (§9 #5 (a), ruled 7 Dec): Up lands them, in page order, above the block
 * before the first of them, Down below the block after the last. At the
 * page's end they gather there; only a run already at the end stays put.
 */
export function moveBlockBy(state: EditorState, up: boolean) {
  const { doc, selection } = state;
  if (selection instanceof BlockSelection) {
    const [first, last] = selection.range;
    const gathered = selection.contiguous;
    let gap: number | null;
    if (up) gap = first - 1 >= 1 ? first - 1 : gathered ? null : 1;
    else gap = last + 1 <= doc.childCount - 1 ? last + 2 : gathered ? null : doc.childCount;
    if (gap === null) return null;
    return movePicked(state, selection.blocks, gap)?.setMeta("uiEvent", null) ?? null;
  }
  let lo: number;
  if (selection instanceof NodeSelection && selection.$from.depth === 0) lo = selection.$from.index(0);
  else if (selection.$head.depth >= 1) lo = selection.$head.index(0);
  else return null;
  if (lo < 1) return null;
  const hi = lo + sectionSpan(doc, lo) - 1;
  const section = isHeading(doc.child(lo));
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
    tr.setSelection(TextSelection.create(tr.doc, anchor, head)).setMeta(pickedKey, false);
  }
  return tr.setMeta("uiEvent", null);
}

/** The picked blocks, first to last: a block selection's, a card's alone, or none. */
export function pickedBlocks(selection: Selection): readonly number[] {
  if (selection instanceof BlockSelection) return selection.blocks;
  if (selection instanceof NodeSelection && selection.$from.depth === 0 && selection.$from.index(0) >= 1)
    return [selection.$from.index(0)];
  return [];
}

/**
 * What a right-click at ``target`` acts on, as in the Finder (the block menu's
 * rule 1): on a picked block, the selection as it is; on a card not picked,
 * that card alone, picked first. Null for words not picked and for a card's own
 * fields: theirs is the browser's text menu (N18). ``clicked`` is the block
 * under the pointer; ``pasteGap`` where the menu's Paste lands, after the run
 * of picked blocks the click is in (owner, 7 Dec: as in Notes, never over the
 * selection).
 */
export function menuTarget(
  view: EditorView,
  target: Element,
): { selection: Selection; clicked: number; pasteGap: number } | null {
  const i = blockOf(view, target);
  if (i < 1) return null;
  const { doc, selection } = view.state;
  const after = (blocks: readonly number[]) => runsOf(blocks).find(([a, b]) => i >= a && i <= b)![1] + 1;
  const picked = pickedBlocks(selection);
  if (picked.includes(i)) {
    const card = view.nodeDOM(blockStart(doc, i));
    if (card instanceof Element && doc.child(i).isAtom && cardControl(target, card)) return null;
    return { selection, clicked: i, pasteGap: after(picked) };
  }
  if (!doc.child(i).isAtom) return null;
  const card = view.nodeDOM(blockStart(doc, i));
  if (!(card instanceof Element) || cardControl(target, card)) return null;
  return { selection: single(doc, i), clicked: i, pasteGap: i + 1 };
}

/** Where the block menu acts, taken at the right-click: the gap its Paste
 *  lands in and the end of the block it was opened on (Insert… goes below it).
 *  Followed through every change made while the menu is open, as a drag's
 *  blocks are, so a word from the server in between moves them rather than
 *  voiding the choice (review, 8 Dec). */
let menuAt: { paste: number | null; clickedEnd: number | null } | null = null;

export function holdMenuPlaces(state: EditorState, clicked: number, pasteGap: number): void {
  menuAt = { paste: blockStart(state.doc, pasteGap), clickedEnd: blockEnd(state.doc, clicked) };
}

/** The block the menu was opened on, where it is now; null if it has gone. */
export function menuClickedBlock(state: EditorState): number | null {
  if (menuAt?.clickedEnd == null || menuAt.clickedEnd > state.doc.content.size) return null;
  const $end = state.doc.resolve(menuAt.clickedEnd);
  return $end.depth === 0 && $end.index(0) >= 2 ? $end.index(0) - 1 : null;
}

/** Where the menu's Paste lands: taken from `menuAt` when Paste is chosen
 *  (`holdPaste`), so another right-click while a browser asks about the
 *  clipboard does not move it, and followed through changes as `menuAt` is.
 *  Armed (`armPaste`) just before the paste it starts (the Mac app's `paste:`,
 *  or the page's own once it has the clipboard), and then only briefly: any
 *  other paste replaces the selection, as ⌘V does. */
let pasteAt: { pos: number; until: number | null } | null = null;

/** Take the menu's gap for its Paste: true when it has one (where it is now,
 *  between two blocks, never above the title), false when not, and then
 *  nothing is to be pasted: a plain paste would replace the picked blocks. */
export function holdPaste(state: EditorState): boolean {
  pasteAt = null;
  const pos = menuAt?.paste;
  if (pos == null || pos > state.doc.content.size) return false;
  const $pos = state.doc.resolve(pos);
  if ($pos.depth !== 0 || $pos.index(0) < 1) return false;
  pasteAt = { pos, until: null };
  return true;
}

/** Arm the held Paste for the paste about to come; false when none is held
 *  (or its place went meanwhile). */
export function armPaste(): boolean {
  if (!pasteAt) return false;
  pasteAt = { ...pasteAt, until: Date.now() + 1500 };
  return true;
}

/** Hold and arm at once: the Mac's Paste, whose `paste:` follows the answer. */
export function pasteAfterBlocks(state: EditorState): boolean {
  return holdPaste(state) && armPaste();
}

const key = new PluginKey<number | null>("bnBlockSelection");

/** Whether the selection was picked by hand (a grip, ⌘-click, Shift-↑/↓) or
 *  moved as picked: a card the caret only arrived on is selected, not picked,
 *  and the arrows go on past it. Set by a transaction's meta; any other change
 *  of selection clears it. */
const pickedKey = new PluginKey<boolean>("bnPicked");

/** ``tr`` with its selection marked as picked by hand. */
export const asPicked = <T extends { setMeta(k: PluginKey, v: unknown): T }>(tr: T): T => tr.setMeta(pickedKey, true);

/** Blocks picked: what ↑ and ↓ alone move. */
function handPicked(state: EditorState): boolean {
  const sel = state.selection;
  if (sel instanceof BlockSelection) return true;
  return sel instanceof NodeSelection && sel.$from.depth === 0 && !!pickedKey.getState(state);
}

/** The selected blocks' DOM, a list per run of neighbours: every picked block
 *  of a block selection, or the one top-level block a node selection holds (a
 *  card picked by its grip). */
function selectedBlocks(view: EditorView): HTMLElement[][] {
  const sel = view.state.selection;
  const { doc } = view.state;
  const runs: [number, number][] =
    sel instanceof BlockSelection
      ? runsOf(sel.blocks)
      : sel instanceof NodeSelection && sel.$from.depth === 0
        ? [[sel.$from.index(0), sel.$from.index(0)]]
        : [];
  return runs
    .map(([a, b]) => {
      const run: HTMLElement[] = [];
      for (let i = a; i <= b; i++) {
        const dom = view.nodeDOM(blockStart(doc, i));
        if (dom instanceof HTMLElement) run.push(dom);
      }
      return run;
    })
    .filter((run) => run.length);
}

/** ⌘-click on a card or a grip picks it or lets it go (Ctrl-click off the Mac,
 *  where the Mac's Control-click is the context menu's). */
export const pickKey = (e: { metaKey: boolean; ctrlKey: boolean; shiftKey: boolean; altKey: boolean }) =>
  (isMac() ? e.metaKey && !e.ctrlKey : e.ctrlKey && !e.metaKey) && !e.shiftKey && !e.altKey;

/** A press inside ``card`` that belongs to its own controls: its fields, its
 *  buttons and links, words being edited. (The page itself is editable, so the
 *  search stops at the card.) */
function cardControl(target: Element, card: Element): boolean {
  const control = target.closest("input, textarea, select, button, a[href], [contenteditable='true']");
  return !!control && control !== card && card.contains(control);
}

/**
 * The selection after ⌘-clicking block ``index``: it joins the picked blocks,
 * or leaves them. A caret or a text selection picks nothing, so the first
 * ⌘-click picks the card alone; letting the last block go leaves a caret
 * beside it.
 */
export function togglePicked(state: EditorState, index: number): Selection {
  const { doc, selection } = state;
  let set: number[] = [];
  if (selection instanceof BlockSelection) set = [...selection.blocks];
  else if (selection instanceof NodeSelection && selection.$from.depth === 0 && selection.$from.index(0) >= 1)
    set = [selection.$from.index(0)];
  if (set.includes(index)) {
    set = set.filter((i) => i !== index);
    if (!set.length) {
      const $at = doc.resolve(blockStart(doc, index));
      return Selection.findFrom($at, -1, true) ?? Selection.findFrom($at, 1, true) ?? Selection.atStart(doc);
    }
    const anchor = selection instanceof BlockSelection && set.includes(selection.anchorBlock) ? selection.anchorBlock : set[0];
    return picked(doc, set, anchor);
  }
  return picked(doc, [...set, index], index);
}

function setGap(view: EditorView, gap: number | null) {
  if (key.getState(view.state) !== gap) view.dispatch(view.state.tr.setMeta(key, gap));
}

function endCarry(view: EditorView) {
  carry = null;
  view.dom.classList.remove("bn-nb-carrying");
  setGap(view, null);
}

/** Drop what is carried at ``clientY``: the blocks, where they are now, land
 *  at the gap nearest; if one of them left the page, nothing moves, and the
 *  caller says so (F2). For a drop on the page and one in its gutter. */
function dropCarry(
  view: EditorView,
  was: Carry,
  at: { clientX: number; clientY: number },
  refused: () => void,
): void {
  if (was.dead) {
    endLook();
    return refused();
  }
  const blocks = carriedNow(was, view.state.doc);
  if (!blocks) {
    endLook();
    return refused();
  }
  // The gap by the page as measured when the blocks closed up (carryLook.ts):
  // the room that opened under the pointer is not a place to land.
  const tr = movePicked(view.state, blocks, lookGap(view, at.clientY) ?? gapAt(view, at.clientY));
  landLook(view, tr, at.clientX, at.clientY);
  view.focus();
}

/** Whether a drag at (x, y), off the page itself, is in its gutter: beside the
 *  blocks, within the reach of the grips and the +. There it is a drop on the
 *  page, so a grip dragged straight down never has to veer onto the text. */
function inGutter(view: EditorView, x: number, y: number): boolean {
  const r = view.dom.getBoundingClientRect();
  if (y < r.top || y > r.bottom) return false;
  // The strip GutterPlus draws the grips and the + in: beside the blocks on
  // their start side, inside the report's centre column, never over the page
  // itself (a toolbar drawn over it is not gutter) nor a sidebar (review, 8 Dec).
  const column = (view.dom.closest(".center") ?? document.documentElement).getBoundingClientRect();
  return getComputedStyle(view.dom).direction === "rtl"
    ? x > r.right && x <= Math.min(r.right + GUTTER * remScale(), column.right)
    : x < r.left && x >= Math.max(r.left - GUTTER * remScale(), column.left);
}

/** How far into the gutter the grips and the + reach (GutterPlus.tsx), at a
 *  root size of 16 px: the + stands 64 px out, its target 4 px further, and 4
 *  px of slack so a drop at the strip's edge is not lost (8 Dec 2026). Scaled
 *  by `remScale`, as the stylesheet's rem are by the page's zoom. */
export const GUTTER = 72;

/** The root size over 16 px: what the page's zoom (utils/zoom.ts) does to every rem. */
export function remScale(): number {
  const root = parseFloat(getComputedStyle(document.documentElement).fontSize);
  return Number.isFinite(root) && root > 0 ? root / 16 : 1;
}

/** The platform's copy key on a drag: Option on the Mac, Ctrl elsewhere. */
const copyKey = (e: DragEvent) => (isMac() ? e.altKey : e.ctrlKey);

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
            endLook();
          };
          const types = ["mousedown", "keydown", "dragend"] as const;
          types.forEach((t) => window.addEventListener(t, backstop, true));
          // ⌘-click on a card, its grip or its body, picks it or lets it go. Taken
          // before the card's own handlers (the card keeps its events from the
          // editor), but never from its fields, buttons or words being edited.
          const onPick = (e: MouseEvent) => {
            const target = e.target as Element | null;
            if (e.button !== 0 || !pickKey(e) || !target) return;
            const i = blockOf(editorView, target);
            if (i < 1 || !editorView.state.doc.child(i).isAtom) return;
            const card = editorView.nodeDOM(blockStart(editorView.state.doc, i));
            if (!(card instanceof Element) || cardControl(target, card)) return;
            e.preventDefault();
            e.stopPropagation();
            editorView.dispatch(asPicked(editorView.state.tr.setSelection(togglePicked(editorView.state, i))));
            editorView.focus();
          };
          editorView.dom.addEventListener("mousedown", onPick, true);
          // A click on a card's grip picks the card (the editor's own click has
          // selected it already; this marks it picked), and Shift-click extends
          // the selection to it (owner, 8 Dec 2026). A drag fires no click.
          const onGripClick = (e: MouseEvent) => {
            const target = e.target as Element | null;
            if (e.button !== 0 || !target?.closest(".bn-nb-grip") || e.metaKey || e.ctrlKey || e.altKey) return;
            const i = blockOf(editorView, target);
            if (i < 1) return;
            const { state } = editorView;
            const sel = e.shiftKey ? extendPick(state, i) : null;
            editorView.dispatch(asPicked(state.tr.setSelection(sel ?? single(state.doc, i))));
            editorView.focus();
          };
          editorView.dom.addEventListener("click", onGripClick, true);
          // The gutter takes a drop as the page does (review, 8 Dec): a grip
          // dragged straight down stays beside the blocks, off the page itself.
          // The gutter follows the page's own rules (its dragover and
          // handleDrop): a page only reading takes no drop and marks the carry
          // dead (F1), a copy-drag of writing is the page's alone (the gutter
          // only moves), and the line goes when the pointer leaves.
          const gutterOver = (e: DragEvent) => {
            if (!carry?.blocks || carry.dead) return;
            if (e.target instanceof Node && editorView.dom.contains(e.target)) return; // the page's own
            lookCopying(editorView, copyKey(e) && !carry.evidence);
            if (!inGutter(editorView, e.clientX, e.clientY) || (copyKey(e) && !carry.evidence)) {
              lookOver(editorView, null); // off the page and its gutter: the room closes
              setGap(editorView, null);
              return;
            }
            if (!editorView.editable) {
              carry.dead = true;
              editorView.dom.classList.remove("bn-nb-carrying");
              setGap(editorView, null);
              endLook();
              return;
            }
            e.preventDefault();
            if (e.dataTransfer) e.dataTransfer.dropEffect = "move";
            setGap(editorView, lookOver(editorView, e.clientY) ? null : gapAt(editorView, e.clientY));
          };
          const gutterDrop = (e: DragEvent) => {
            const was = carry;
            if (!was?.blocks || !editorView.editable) return;
            if (e.target instanceof Node && editorView.dom.contains(e.target)) return;
            // Files from the Finder are never ours, whatever a stale carry says.
            if (e.dataTransfer?.types && Array.from(e.dataTransfer.types).includes("Files")) return;
            if (!inGutter(editorView, e.clientX, e.clientY) || (copyKey(e) && !was.evidence)) return;
            e.preventDefault();
            endCarry(editorView);
            dropCarry(editorView, was, e, options.onMoveRefused);
          };
          window.addEventListener("dragover", gutterOver);
          window.addEventListener("drop", gutterDrop);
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
              editorView.dom.removeEventListener("mousedown", onPick, true);
              editorView.dom.removeEventListener("click", onGripClick, true);
              window.removeEventListener("dragover", gutterOver);
              window.removeEventListener("drop", gutterDrop);
              focus.forEach((t) => editorView.dom.removeEventListener(t, settle));
              reflow?.disconnect();
              if (host) drawBlockFrames(host, []);
            },
          };
        },
        state: {
          init: () => null,
          apply: (tr, gap) => {
            if (tr.docChanged) {
              // The block menu's places follow every change while it is open. A place whose block went (the block before it, or everything
              // round it, as when another window's writing is read back) is gone.
              const follow = (pos: number | null) => {
                if (pos === null) return null;
                const r = tr.mapping.mapResult(pos, -1);
                return r.deletedBefore || r.deletedAcross ? null : r.pos;
              };
              if (menuAt) menuAt = { paste: follow(menuAt.paste), clickedEnd: follow(menuAt.clickedEnd) };
              if (pasteAt) {
                const pos = follow(pasteAt.pos);
                pasteAt = pos === null ? null : { ...pasteAt, pos };
              }
            }
            // What a drag carries follows every change while it runs: its start
            // stays after a block put just before it, its end before one put
            // just after it.
            if (carry?.spans.length && tr.docChanged) {
              carry.spans = carry.spans.map((s) => ({ from: tr.mapping.map(s.from, 1), to: tr.mapping.map(s.to, -1) }));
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
              for (const i of sel.blocks) {
                const pos = blockStart(state.doc, i);
                decos.push(Decoration.node(pos, pos + state.doc.child(i).nodeSize, { class: "bn-nb-in-selection" }));
              }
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
          // Dictation or an input method arrives as text input, not a key: it
          // never replaces a selection of blocks either. A spelling fix chosen
          // from the block menu (it keeps WebKit's guesses; owner, 8 Dec 2026)
          // replaces one word inside a block, never the blocks: it goes through
          // (review, 8 Dec 2026: it was swallowed).
          handleTextInput: (view, from, to) => {
            if (!(view.state.selection instanceof BlockSelection)) return false;
            const { doc } = view.state;
            const $from = doc.resolve(from);
            // Words inside one block, not all of them: a block's whole text
            // replaced is the blocks typed over.
            const word = $from.parent.isTextblock && $from.sameParent(doc.resolve(to)) && to > from;
            return !(word && (from > $from.start() || to < $from.end()));
          },
          handleKeyDown: (view, event) => {
            const sel = view.state.selection;
            if ((event.key === "ArrowUp" || event.key === "ArrowDown") && event.altKey && (event.metaKey || event.ctrlKey) && !event.shiftKey) {
              if (!view.editable) return false;
              const tr = moveBlockBy(view.state, event.key === "ArrowUp");
              if (tr) view.dispatch(tr);
              return true; // at an end too: the key is the page's, not the browser's
            }
            const plain = !event.shiftKey && !event.metaKey && !event.ctrlKey && !event.altKey;
            if ((event.key === "ArrowUp" || event.key === "ArrowDown") && plain && !event.isComposing && view.editable && handPicked(view.state)) {
              // Picked blocks: the arrows move them (owner, 8 Dec 2026, to try).
              const tr = moveBlockBy(view.state, event.key === "ArrowUp");
              if (tr) view.dispatch(tr);
              return true; // at an end too: they stay picked, the page stays put
            }
            if ((event.key === "ArrowUp" || event.key === "ArrowDown") && event.shiftKey && !event.metaKey && !event.ctrlKey && !event.altKey) {
              const next = extendedSelection(view, event.key === "ArrowDown");
              if (next === null) return false;
              if (next !== "stay") view.dispatch(asPicked(view.state.tr.setSelection(next)).scrollIntoView());
              return true;
            }
            // Typing never replaces a selection of blocks; Delete and Backspace do.
            return sel instanceof BlockSelection && event.key.length === 1 && !event.metaKey && !event.ctrlKey;
          },
          // The block menu's Paste lands after the blocks (pasteAfterBlocks); the
          // caret ends after what was pasted, as a paste leaves it.
          handlePaste: (view, _event, slice) => {
            const at = pasteAt;
            pasteAt = null;
            if (!at || at.until === null || Date.now() > at.until || !view.editable) return false;
            const tr = view.state.tr.replaceRange(at.pos, at.pos, slice);
            const end = tr.mapping.map(at.pos, 1);
            tr.setSelection(Selection.near(tr.doc.resolve(Math.min(end, tr.doc.content.size)), -1));
            view.dispatch(tr.setMeta("uiEvent", "paste").scrollIntoView());
            return true;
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
              const blocks = carriedFrom(view, event.target as Node | null);
              const sel = view.state.selection;
              let evidence = blocks ? holdsEvidence(view.state.doc, blocks) : false;
              if (!blocks && !sel.empty) {
                view.state.doc.nodesBetween(sel.from, sel.to, (n) => {
                  if (n.type.name === "evidence") evidence = true;
                  return !evidence;
                });
              }
              const { doc } = view.state;
              carry = {
                blocks,
                evidence,
                doc,
                spans: (blocks ?? []).map((i) => ({ from: blockStart(doc, i), to: blockEnd(doc, i) })),
                kinds: (blocks ?? []).map((i) => {
                  const node = doc.child(i);
                  return { type: node.type.name, id: node.type.name === "evidence" ? String(node.attrs.blockId) : null };
                }),
              };
              // Fade what it carries, once the browser has taken its picture of the drag.
              if (blocks && blocks.length > 1) setTimeout(() => carry && view.dom.classList.add("bn-nb-carrying"), 0);
              // Picked blocks with gaps: ProseMirror's own dragstart would carry
              // only the first run (its `from`–`to`). Say all of them, so a drop
              // outside the page or a copy-drag (Option) gets every one (review, 8 Dec).
              if (blocks && sel instanceof BlockSelection && !sel.contiguous && blocks.length === sel.blocks.length) {
                startCarry(view, blocks, event.dataTransfer);
                liftLook(view, blocks, event);
                return true;
              }
              if (blocks) liftLook(view, blocks, event);
              return false;
            },
            dragover: (view, event) => {
              if (!carry?.blocks || carry.dead) return false;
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
                endLook();
                return false;
              }
              // The page makes room (carryLook.ts); until it is measured, and for
              // a copy (which ProseMirror places), the line.
              const copying = !!event.dataTransfer && copyKey(event) && !carry.evidence;
              lookCopying(view, copying);
              setGap(view, !copying && lookOver(view, event.clientY) ? null : gapAt(view, event.clientY));
              // Quotes only move, Option or not: say so, not a copy it refuses.
              if (carry.evidence && event.dataTransfer) event.dataTransfer.dropEffect = "move";
              return false;
            },
            dragleave: (view, event) => {
              const to = event.relatedTarget as Node | null;
              if (carry && !(to && view.dom.contains(to))) setGap(view, null);
              return false;
            },
            dragend: (view) => {
              endCarry(view);
              endLook(); // not dropped on the page: everything goes back
              return false;
            },
          },
          handleDrop: (view, event, _slice, moved) => {
            const was = carry;
            const dragging = view.dragging;
            endCarry(view);
            if (was?.dead) {
              endLook();
              if (moved) options.onMoveRefused();
              return true;
            }
            // A move of cards with no carry left to place them (ended early by a
            // key, a press or a paste): ProseMirror's own move would take the
            // cards out where they were, and the guard has already stripped them
            // from what it would put in. Move nothing (review, 6 Dec).
            if (!was && moved && dragging && sliceHoldsEvidence(dragging.slice)) {
              options.onMoveRefused();
              return true;
            }
            if (!was?.blocks || !moved) return false;
            // The page may have changed under the drag (the server's word
            // arrived): move the blocks where they are now. If one of them left
            // the page, move nothing, and say so (F2).
            dropCarry(view, was, event, options.onMoveRefused);
            return true;
          },
        },
      }),
      carryLookPlugin(),
      new Plugin<boolean>({
        key: pickedKey,
        state: {
          init: () => false,
          apply: (tr, was) => {
            const meta = tr.getMeta(pickedKey) as boolean | undefined;
            if (meta !== undefined) return meta;
            return tr.selectionSet ? false : was;
          },
        },
      }),
    ];
  },
});
