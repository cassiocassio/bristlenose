/**
 * What Edit ▸ Undo and Redo would undo in the notebook, by name
 * (docs/design-notebook.md §13): "Undo Typing", "Undo Move Block", "Undo
 * Paste", "Undo Cut", "Undo Formatting", "Undo Remove from Notebook".
 *
 * ProseMirror's history keeps steps, not what they were, so this keeps one
 * name per history event beside it: pushed when a new event starts (also
 * when the history, at its depth limit, cuts its oldest events in the same
 * move), moved across when an undo or redo really moves an event, and fitted
 * to the history's depths. Where it can't be sure (an event it never saw),
 * the item reads plain Undo rather than a name that may be false. It comes
 * after the history plugin (lower priority) and reads its depths from the
 * new state. The first transaction of an event names it: typing then a paste
 * within half a second is one event, "Undo Typing", which undoes both.
 */

import { Extension } from "@tiptap/core";
import { Plugin, PluginKey, type EditorState, type Transaction } from "@tiptap/pm/state";
import { AddMarkStep, AttrStep, RemoveMarkStep, ReplaceAroundStep } from "@tiptap/pm/transform";
import { redoDepth, undoDepth } from "@tiptap/pm/history";
import { REMOVE_EVIDENCE } from "./evidence";
import { tick } from "./undoClock";

/** Transaction meta naming the act, where the steps alone can't say (a block moved). */
export const UNDO_NAME = "bnUndoName";

export type UndoName = "typing" | "moveBlock" | "paste" | "cut" | "format" | "removeFromNotebook";

/** An event's name ("unknown": one this never saw, which reads plain Undo)
 *  and when it last changed, on the notebook's one undo clock (`undoClock.ts`):
 *  made, typed into, undone or redone. `at` 0 is older than any act. */
interface Slot {
  name: UndoName | "unknown";
  at: number;
}
const UNKNOWN: Slot = { name: "unknown", at: 0 };

interface Names {
  undo: Slot[];
  redo: Slot[];
}

export const undoNamesKey = new PluginKey<Names>("bnUndoNames");

/** What a transaction that starts a new history event did. */
export function nameOf(tr: Transaction): UndoName {
  const named = tr.getMeta(UNDO_NAME) as UndoName | undefined;
  if (named) return named;
  if (tr.getMeta(REMOVE_EVIDENCE)) return "removeFromNotebook";
  const ui = tr.getMeta("uiEvent");
  if (ui === "paste") return "paste";
  if (ui === "cut") return "cut";
  // Marks, attributes and wraps only: bold, a highlight, a heading, a list.
  // Enter, a join or a deletion is typing (review: equal text called Enter
  // "Formatting").
  const formatting = (s: unknown) =>
    s instanceof AddMarkStep || s instanceof RemoveMarkStep || s instanceof AttrStep || s instanceof ReplaceAroundStep;
  if (tr.steps.length && tr.steps.every(formatting)) return "format";
  return "typing";
}

/** Fit a stack to the history's depth: newest names kept, missing ones unknown. */
function fit(names: Slot[], depth: number): Slot[] {
  if (names.length === depth) return names;
  if (names.length > depth) return names.slice(names.length - depth);
  return [...Array<Slot>(depth - names.length).fill(UNKNOWN), ...names];
}

function step(prev: Names, tr: Transaction, before: EditorState, after: EditorState): Names {
  const u0 = undoDepth(before);
  const u1 = undoDepth(after);
  const r0 = redoDepth(before);
  const r1 = redoDepth(after);
  let undo = prev.undo;
  let redo = prev.redo;
  if (tr.getMeta("history$") !== undefined) {
    if (u1 < u0) {
      // An undo. Its name goes across only if an event really went to redo: an
      // event whose steps no longer apply (after a server swap) just goes.
      if (r1 > r0) redo = [...redo, { name: (undo[undo.length - 1] ?? UNKNOWN).name, at: tick() }];
      undo = undo.slice(0, -1);
    } else if (r1 < r0) {
      if (u1 > u0) undo = [...undo, { name: (redo[redo.length - 1] ?? UNKNOWN).name, at: tick() }];
      redo = redo.slice(0, -1);
    }
  } else if (u1 !== u0) {
    // A new event. At the depth limit the history adds the event and cuts its
    // oldest ones in the same move, so the depth can even fall: the name
    // still goes on top.
    undo = [...undo, { name: nameOf(tr), at: tick() }];
  }
  return { undo: fit(undo, u1), redo: fit(redo, r1) };
}

/** The names of what Undo and Redo would do now, or null where nothing would. */
export function undoNames(state: EditorState): { undo: UndoName | null; redo: UndoName | null } {
  const names = undoNamesKey.getState(state);
  const known = (s: Slot | undefined) => (s && s.name !== "unknown" ? s.name : null);
  return { undo: known(names?.undo[names.undo.length - 1]), redo: known(names?.redo[names.redo.length - 1]) };
}

/** When the events Undo and Redo would take last changed (`undoClock.ts`), or null. */
export function undoTimes(state: EditorState): { undo: number | null; redo: number | null } {
  const names = undoNamesKey.getState(state);
  return { undo: names?.undo[names.undo.length - 1]?.at ?? null, redo: names?.redo[names.redo.length - 1]?.at ?? null };
}

export const UndoNamesExt = Extension.create({
  name: "bnUndoNames",
  // After the history plugin, whose depths it reads.
  priority: 50,
  addProseMirrorPlugins() {
    return [
      new Plugin<Names>({
        key: undoNamesKey,
        state: {
          init: () => ({ undo: [], redo: [] }),
          apply: (tr, prev, before, after) => step(prev, tr, before, after),
        },
      }),
    ];
  },
});
