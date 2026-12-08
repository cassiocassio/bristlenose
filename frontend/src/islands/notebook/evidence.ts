/**
 * Evidence in the document, and the guard that keeps it from being typed over
 * (docs/design-notebook.md §7.2).
 *
 * An `evidence` node carries only its block id; what it shows comes from the
 * notebook's block rows. The guard refuses any transaction that removes an
 * evidence node unless the transaction says the removal was meant: Delete or
 * Backspace on a selection, `n`, Cut, a drop that moves it, an undo, or a change
 * from the server. An
 * input method, dictation or a spelling replacement arrives as text input, and
 * a range typed over would otherwise take every evidence block in it with it,
 * and unpin its quote at the next import.
 */

import { Extension, Node } from "@tiptap/core";
import { ReactNodeViewRenderer } from "@tiptap/react";
import { NodeSelection, Plugin, PluginKey, type Transaction } from "@tiptap/pm/state";
import { Fragment, Slice, type Node as PMNode } from "@tiptap/pm/model";
import type { ComponentType } from "react";
import type { ReactNodeViewProps } from "@tiptap/react";
import { isCarrying } from "./blockSelection";

/** Transaction meta that marks an evidence removal as deliberate. */
export const REMOVE_EVIDENCE = "bnRemoveEvidence";
/** Transaction meta for changes that came from the server, never undone locally. */
export const FROM_SERVER = "bnFromServer";

/** Did the last press in a card land on its grip? (One pointer, so one flag.) */
let pressedGrip = false;

export function evidenceNode(view: ComponentType<ReactNodeViewProps>) {
  return Node.create({
    name: "evidence",
    group: "block",
    atom: true,
    selectable: true,
    draggable: true,
    addAttributes: () => ({ blockId: { default: null } }),
    parseHTML: () => [
      {
        tag: "div[data-bn-evidence]",
        getAttrs: (el) => ({ blockId: (el as HTMLElement).getAttribute("data-bn-evidence") }),
      },
    ],
    renderHTML: ({ node }) => ["div", { "data-bn-evidence": node.attrs.blockId }],
    addNodeView() {
      return ReactNodeViewRenderer(view, {
        // Events inside the card (its own edit surface, its buttons, the title and
        // note fields) are the card's, not the document's; only the drag handle
        // starts a document drag.
        stopEvent: ({ event }) => {
          // While blocks are being moved, the drag over a card is the document's,
          // so they can be dropped there too (blockSelection.ts).
          // A drag that starts inside a card (its text, a link) stays the card's.
          if (isCarrying() && event.type !== "dragstart" && (event.type.startsWith("drag") || event.type === "drop")) return false;
          const target = event.target as HTMLElement | null;
          const onGrip = !!target?.closest?.("[data-drag-handle]");
          if (event.type === "mousedown") pressedGrip = onGrip;
          // A press on the grip makes the whole card draggable, so the drag starts
          // on the card, not the grip: it is still the grip's drag (measured in
          // Chromium, 4 Dec 2026: every grip drag was being swallowed here).
          if (event.type === "dragstart") {
            const fromGrip =
              pressedGrip && (onGrip || !!target?.matches?.(".node-evidence, [data-node-view-wrapper]"));
            pressedGrip = false; // one press, one drag
            return !fromGrip;
          }
          return !onGrip;
        },
        // The card redraws its own DOM; ProseMirror must never read that back
        // as an edit, or it re-parses the node and steals the card's caret.
        ignoreMutation: () => true,
      });
    },
  });
}

function evidenceIdsOf(doc: PMNode): Map<string, number> {
  const ids = new Map<string, number>();
  doc.forEach((child) => {
    if (child.type.name === "evidence") {
      const id = String(child.attrs.blockId);
      ids.set(id, (ids.get(id) ?? 0) + 1);
    }
  });
  return ids;
}

/** Did this transaction take an evidence block out of the document? */
export function removesEvidence(tr: Transaction): boolean {
  if (!tr.docChanged) return false;
  const before = evidenceIdsOf(tr.before);
  const after = evidenceIdsOf(tr.doc);
  for (const [id, n] of before) if ((after.get(id) ?? 0) < n) return true;
  return false;
}

function deliberate(tr: Transaction): boolean {
  if (tr.getMeta(REMOVE_EVIDENCE) || tr.getMeta(FROM_SERVER)) return true;
  const ui = tr.getMeta("uiEvent");
  if (ui === "cut" || ui === "drop") return true;
  // prosemirror-history's undo and redo carry its plugin's meta.
  return tr.getMeta("history$") !== undefined;
}

/** Every range of the selection: picked blocks with gaps are one range per run
 *  (blockSelection.ts), and `from`–`to` is only the first. */
function selectionHoldsEvidence(state: {
  doc: PMNode;
  selection: { ranges: readonly { $from: { pos: number }; $to: { pos: number } }[] };
}): boolean {
  let found = false;
  for (const r of state.selection.ranges) {
    state.doc.nodesBetween(r.$from.pos, r.$to.pos, (n) => {
      if (n.type.name === "evidence") found = true;
      return !found;
    });
  }
  return found;
}

export interface GuardOptions {
  /** Said in the status region when a change was refused. */
  onRefused: () => void;
  /** `n` on a selected block: take it out of the notebook. */
  onRemoveSelected?: (blockId: string) => void;
  /** Another key on a selected block that the card handles (s). */
  onCardKey?: (blockId: string, key: string) => boolean;
}

/** A paste never puts a second copy of evidence the document already holds: the
 *  server keeps one block per id, and its answer would take every copy out. */
export function withoutHeldEvidence(slice: Slice, doc: PMNode): Slice {
  const held = evidenceIdsOf(doc);
  const kept: PMNode[] = [];
  let removedEdge = false;
  slice.content.forEach((child, _offset, index) => {
    if (child.type.name === "evidence" && held.has(String(child.attrs.blockId))) {
      if (index === 0 || index === slice.content.childCount - 1) removedEdge = true;
      return;
    }
    kept.push(child);
  });
  if (kept.length === slice.content.childCount) return slice;
  if (!kept.length) return Slice.empty;
  return removedEdge
    ? new Slice(Fragment.fromArray(kept), 0, 0)
    : new Slice(Fragment.fromArray(kept), slice.openStart, slice.openEnd);
}

export const EvidenceGuard = Extension.create<GuardOptions>({
  name: "evidenceGuard",
  // Before the editor's own keymap, which would otherwise take Backspace next to
  // a block as a join, be refused, and leave the key dead.
  priority: 1000,
  addOptions: () => ({ onRefused: () => {} }),
  addProseMirrorPlugins() {
    const options = this.options;
    const removeSelection = (view: import("@tiptap/pm/view").EditorView) => {
      const tr = view.state.tr.deleteSelection().setMeta(REMOVE_EVIDENCE, true);
      view.dispatch(tr.scrollIntoView());
      return true;
    };
    return [
      new Plugin({
        key: new PluginKey("bnEvidenceGuard"),
        filterTransaction: (tr) => {
          if (!removesEvidence(tr) || deliberate(tr)) return true;
          options.onRefused();
          return false;
        },
        props: {
          // A drag under way that moves evidence takes it out where it was: it is
          // not a second copy. A paste, or a drag from elsewhere, is stripped.
          transformPasted: (slice, view) =>
            isCarrying() && view.dragging?.move ? slice : withoutHeldEvidence(slice, view.state.doc),
          handleKeyDown: (view, event) => {
            const { selection } = view.state;
            // Backspace at the start of the line after a block, or Delete at the end of
            // the line before one: select the block, as a first press does elsewhere.
            if ((event.key === "Backspace" || event.key === "Delete") && selection.empty && !event.altKey) {
              const $c = selection.$from;
              const back = event.key === "Backspace";
              const atEdge = back ? $c.parentOffset === 0 : $c.parentOffset === $c.parent.content.size;
              if (atEdge && $c.depth >= 1) {
                const edge = back ? $c.before($c.depth) : $c.after($c.depth);
                const $e = view.state.doc.resolve(edge);
                const next = back ? $e.nodeBefore : $e.nodeAfter;
                if (next?.type.name === "evidence") {
                  const at = back ? edge - next.nodeSize : edge;
                  view.dispatch(view.state.tr.setSelection(NodeSelection.create(view.state.doc, at)));
                  return true;
                }
              }
            }
            const onEvidence = selection instanceof NodeSelection && selection.node.type.name === "evidence";
            if ((event.key === "Backspace" || event.key === "Delete") && (onEvidence || selectionHoldsEvidence(view.state))) {
              return removeSelection(view);
            }
            if (!onEvidence || event.metaKey || event.ctrlKey || event.altKey) return false;
            const blockId = String((selection as NodeSelection).node.attrs.blockId);
            if (event.key === "n") {
              options.onRemoveSelected?.(blockId);
              return removeSelection(view);
            }
            if (event.key === "Enter") {
              // Into the block: its first control (§7.3). Escape there comes back.
              const dom = view.nodeDOM((selection as NodeSelection).from) as HTMLElement | null;
              const first = dom?.querySelector<HTMLElement>("input, textarea, button, [tabindex='0']");
              if (first) {
                first.focus();
                return true;
              }
            }
            if (options.onCardKey?.(blockId, event.key)) return true;
            // Every other printable key would replace the block: swallow it.
            return event.key.length === 1;
          },
          handleTextInput: (view) => {
            const { selection } = view.state;
            return selection instanceof NodeSelection && selection.node.type.name === "evidence";
          },
          handleDOMEvents: {
            compositionstart: (view, event) => {
              const { selection } = view.state;
              if (selection instanceof NodeSelection && selection.node.type.name === "evidence") {
                event.preventDefault();
                return true;
              }
              return false;
            },
          },
        },
      }),
    ];
  },
});
