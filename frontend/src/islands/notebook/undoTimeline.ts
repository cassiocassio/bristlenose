/**
 * One timeline for ⌘Z in the notebook (docs/design-notebook.md §13, "newest
 * act wins"). Two histories meet on this page: the editor's own (typing,
 * moves, a removed quote) and the report's `UndoStore` (star, hide, tag and
 * edit done on a quote card in the page). ⌘Z undoes whichever act is newest,
 * whatever has the focus or the selection; ⇧⌘Z redoes whichever was undone
 * last. Routing by focus or selection would let a deletion leave the next
 * block selected, so that ⌘Z unstarred an old quote and the block stayed gone.
 *
 * **How acts are ordered.** One counter (`undoClock.ts`) stamps every act as it
 * happens: the editor's events through `undoNames.ts` (a new event, an undo,
 * a redo), the store's entries here, from
 * pushes and from ⌘Z here (an undo, a redo). The higher stamp is the newer
 * act. A store act made before the notebook opened has no stamp and is not on
 * this page's timeline.
 */

import { Extension, type Editor } from "@tiptap/core";
import {
  getUndoState,
  redo as storeRedo,
  subscribe,
  undo as storeUndo,
  undoTops,
  type UndoEntry,
} from "../../contexts/UndoStore";
import { closeHistory } from "@tiptap/pm/history";
import { tick } from "./undoClock";
import { undoTimes, undoNames } from "./undoNames";

/** When each of the store's acts was last done (made or redone) and last
 *  undone, while the notebook was open. Kept apart, and set only where ⌘Z
 *  runs them: a write that fails puts its act back where it was, which looks
 *  like a redo from outside, and must not make it new (review). */
const doneAt = new WeakMap<UndoEntry, number>();
const undoneAt = new WeakMap<UndoEntry, number>();

/** Stamp the store's new acts while the notebook is open. A card act (and its
 *  undo or redo from here) also closes the page's current history event, so
 *  typing never runs on into one event across it: ⌘Z takes the typing after a
 *  star, then the star, then the typing before (review). That is also why a
 *  page event's stamp is the time it was made, never a later keystroke. */
export function watchUndoStore(editor?: Editor): () => void {
  let pushes = getUndoState().pushes;
  return subscribe(() => {
    const next = getUndoState().pushes;
    const [top] = undoTops();
    if (next !== pushes && top) {
      doneAt.set(top, tick());
      // After the act's own work: never a dispatch inside another one's.
      queueMicrotask(() => {
        if (editor && !editor.isDestroyed) editor.view.dispatch(closeHistory(editor.state.tr));
      });
    }
    pushes = next;
  });
}

export type Side = "editor" | "store";
type Kind = "undo" | "redo";

/** Which history the next undo (or redo) belongs to, or null when neither has one. */
export function newest(editor: Editor, kind: Kind): Side | null {
  const state = getUndoState();
  const [top, redoTop] = undoTops();
  const entry = kind === "undo" ? (state.canUndo ? top : undefined) : state.canRedo ? redoTop : undefined;
  const editorCan = editor.isEditable && (kind === "undo" ? editor.can().undo() : editor.can().redo());
  const e = editorCan ? (undoTimes(editor.state)[kind] ?? 0) : -1;
  // Only acts made on this page are on its timeline (§13: on its cards). One
  // from before it opened (a rename, a hide on Quotes) has no stamp and is
  // not undone from here, where nothing would be seen to change (review).
  const s = entry ? ((kind === "undo" ? doneAt : undoneAt).get(entry) ?? -1) : -1;
  if (e < 0 && s < 0) return null;
  return e > s ? "editor" : "store";
}

/** Undo (or redo) the newest act. True when there was one. */
export function runNewest(editor: Editor, kind: Kind): boolean {
  const side = newest(editor, kind);
  if (side === "editor") return kind === "undo" ? editor.commands.undo() : editor.commands.redo();
  if (side === "store") {
    const [top, redoTop] = undoTops();
    const entry = kind === "undo" ? top : redoTop;
    // The store moves the act across at once, before its write: stamp it now,
    // and close the page's history event, as a new card act does.
    void (kind === "undo" ? storeUndo() : storeRedo());
    if (entry) (kind === "undo" ? undoneAt : doneAt).set(entry, tick());
    editor.view.dispatch(closeHistory(editor.state.tr));
    return true;
  }
  return false;
}

/** What Edit ▸ Undo and Redo would do, as locale keys (`common:undo.undo.*`),
 *  or null for plain Undo where the act has no name. */
export function newestLabels(editor: Editor): {
  canUndo: boolean;
  canRedo: boolean;
  undo: string | null;
  redo: string | null;
} {
  const state = getUndoState();
  const names = undoNames(editor.state);
  const label = (kind: Kind, side: Side | null) => {
    if (side === "store") return kind === "undo" ? state.undoAction : state.redoAction;
    if (side === "editor") return names[kind];
    return null;
  };
  const u = newest(editor, "undo");
  const r = newest(editor, "redo");
  return { canUndo: u !== null, canRedo: r !== null, undo: label("undo", u), redo: label("redo", r) };
}

/** The page's own ⌘Z and ⇧⌘Z (and the history extension's other keys), by the
 *  timeline: ahead of the history's keys, which would undo the page's text
 *  even when a star on a card was the newer act. */
export const NewestUndoKeys = Extension.create({
  name: "bnNewestUndo",
  priority: 1000,
  addKeyboardShortcuts() {
    const run = (kind: Kind) => () => runNewest(this.editor, kind);
    return {
      "Mod-z": run("undo"),
      "Shift-Mod-z": run("redo"),
      "Mod-y": run("redo"),
      "Mod-я": run("undo"),
      "Shift-Mod-я": run("redo"),
    };
  },
});
