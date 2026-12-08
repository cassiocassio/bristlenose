/**
 * Every window of a project's notebook is live (docs/design-notebook.md §4.5.1,
 * ruled 8 Dec 2026). The window that edits posts its saver's own snapshot, the
 * document and every block's title, note and clip state, on the project's
 * notebook channel; the others apply what changed. Each snapshot is whole, so
 * a missed one heals with the next: no versions to fall out of step.
 *
 * The channel is the notebook's own (opened by this lazy chunk), not the
 * condition store's: a snapshot per keystroke must not make every page of the
 * project check the server.
 */

import { Fragment, type Node as PMNode } from "@tiptap/pm/model";
import type { EditorState, Transaction } from "@tiptap/pm/state";
import type { EditorView } from "@tiptap/pm/view";
import { apiBase } from "../../utils/api";
import type { NotebookDocNode, SaveBody } from "./notebookApi";

/** Every block's title, note and clip state, as the saver sends them. */
export type LiveFields = SaveBody["blocks"];

/** What the editing window shows, as it would save it. */
export interface LiveSnapshot {
  lineage: string | null;
  /** The pen's epoch: a number that only rises with each handover. */
  epoch: number;
  doc: NotebookDocNode;
  blocks: LiveFields;
}

/**
 * The pen (§4.5.1): a window coming forward asks ("pen?"); the editing window
 * says "wait", saves, and hands over ("pen", with its last snapshot, the next
 * epoch and the revision it saved) or refuses ("no"); the taker says "taken".
 */
export type LiveMessage =
  | ({ kind: "snapshot"; from: string } & LiveSnapshot)
  | { kind: "hello"; from: string }
  | { kind: "pen?"; from: string }
  | { kind: "wait"; from: string; to: string }
  | ({ kind: "pen"; from: string; to: string; revision: number } & LiveSnapshot)
  | { kind: "no"; from: string; to: string }
  | { kind: "taken"; from: string; epoch: number }
  /** A pen that came when this window was no longer asking (the researcher
   *  went back): the giver takes it back. */
  | { kind: "back"; from: string; to: string; epoch: number }
  /** The editing window left the notebook (another lens, or closed) once its
   *  last save landed: a window in front may take the pen at once. */
  | { kind: "free"; from: string; epoch: number };

const KINDS = new Set(["snapshot", "hello", "pen?", "wait", "pen", "no", "taken", "back", "free"]);

/** The next epoch: above every one this page has seen, and above any epoch a
 *  window that reloaded could have known (time only rises), so a window that
 *  remounts or takes the notebook from the server never comes in under one
 *  that has stood down (review, 8 Dec). */
export function nextEpoch(known: number): number {
  return Math.max(known + 1, Date.now());
}

export interface LiveChannel {
  post(message: LiveMessage): void;
  close(): void;
}

function isMessage(m: unknown): m is LiveMessage {
  if (!m || typeof m !== "object") return false;
  const kind = (m as { kind?: unknown }).kind;
  const from = (m as { from?: unknown }).from;
  return typeof kind === "string" && KINDS.has(kind) && typeof from === "string";
}

/** The project's notebook channel, or null where the page has none. A page
 *  never hears its own posts. */
export function openLiveChannel(onMessage: (message: LiveMessage) => void): LiveChannel | null {
  if (typeof BroadcastChannel === "undefined") return null;
  const channel = new BroadcastChannel(`bn-notebook:${apiBase()}`);
  channel.onmessage = (e: MessageEvent) => {
    if (isMessage(e.data)) onMessage(e.data);
  };
  return {
    post(message) {
      try {
        channel.postMessage(message);
      } catch {
        // Closed under a post (the lens went): nothing is listening for it here.
      }
    },
    close: () => channel.close(),
  };
}

function offsetOf(doc: PMNode, index: number): number {
  let pos = 0;
  for (let i = 0; i < index; i++) pos += doc.child(i).nodeSize;
  return pos;
}

export interface LiveReplace {
  tr: Transaction;
  /** The first top-level block that differs. */
  start: number;
  /** The end of the changed run, before and after (exclusive). */
  endBefore: number;
  endAfter: number;
}

/** One transaction that turns `state.doc` into `next` by replacing only the run
 *  of top-level blocks that differ, so a caret, a block selection and the
 *  reader's place outside it are kept. Null when the two are the same. */
export function liveReplace(state: EditorState, next: PMNode): LiveReplace | null {
  const a = state.doc;
  const shared = Math.min(a.childCount, next.childCount);
  let start = 0;
  while (start < shared && a.child(start).eq(next.child(start))) start += 1;
  if (start === a.childCount && start === next.childCount) return null;
  let endBefore = a.childCount;
  let endAfter = next.childCount;
  while (endBefore > start && endAfter > start && a.child(endBefore - 1).eq(next.child(endAfter - 1))) {
    endBefore -= 1;
    endAfter -= 1;
  }
  const content: Fragment = next.content.cut(offsetOf(next, start), offsetOf(next, endAfter));
  const tr = state.tr.replaceWith(offsetOf(a, start), offsetOf(a, endBefore), content);
  return { tr, start, endBefore, endAfter };
}

function scrollerOf(el: Element): Element | null {
  for (let p = el.parentElement; p; p = p.parentElement) {
    const y = getComputedStyle(p).overflowY;
    if ((y === "auto" || y === "scroll") && p.scrollHeight > p.clientHeight) return p;
  }
  return document.scrollingElement;
}

/** The first top-level block whose bottom is below the top of the view, and
 *  where its top is now. */
function readingPlace(view: EditorView): { index: number; top: number } | null {
  const blocks = view.dom.children;
  for (let i = 0; i < blocks.length; i++) {
    const r = blocks[i].getBoundingClientRect();
    if (r.bottom > 0) return { index: i, top: r.top };
  }
  return null;
}

/** Dispatch a live replace keeping the reader's place: the block they were
 *  reading stays where it was on screen. When the change covers that block,
 *  the first unchanged block after it holds still instead. WebKit has no
 *  scroll anchoring. */
export function dispatchKeepingPlace(view: EditorView, change: LiveReplace): void {
  const place = readingPlace(view);
  let anchor = place?.index ?? -1;
  if (anchor >= change.start && anchor < change.endBefore) anchor = change.endBefore;
  const before = view.dom.children[anchor]?.getBoundingClientRect().top;
  view.dispatch(change.tr);
  if (before === undefined) return;
  const index = anchor < change.start ? anchor : anchor + (change.endAfter - change.endBefore);
  const el = view.dom.children[index];
  if (!el) return;
  const moved = el.getBoundingClientRect().top - before;
  if (moved) scrollerOf(view.dom)?.scrollBy(0, moved);
}
