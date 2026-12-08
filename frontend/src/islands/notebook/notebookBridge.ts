/**
 * The notebook's messages to the Mac app (docs/design-notebook.md §13, §4.5),
 * kept here, in the notebook's own lazy chunk, and not in `shims/bridge.ts`,
 * which every page loads before it draws (the first-paint budget, 228 kB, was
 * reached by these three; `scripts/check-bundle-budget.py`). The message
 * shapes stay in `BridgeMessage`, so Swift's reader and this writer agree.
 */

import type { BridgeMessage } from "../../shims/bridge";

/** As `shims/bridge.ts` posts: a no-op outside WKWebView. */
function post(msg: BridgeMessage): void {
  try {
    (window as unknown as { webkit?: { messageHandlers?: { navigation?: { postMessage: (m: BridgeMessage) => void } } } })
      .webkit?.messageHandlers?.navigation?.postMessage(msg);
  } catch {
    // Not in WKWebView, or the handler went during a race.
  }
}

/**
 * Push what the Quotes menu's notebook items need (docs/design-notebook.md §13):
 * whether Add to Notebook would take its targets out instead (they are all in,
 * so it reads Remove from Notebook), and whether the focused quote is in the
 * notebook (Show in Notebook). No-ops outside WKWebView.
 */
export function postNotebookActionState(removes: boolean, focusedIn: boolean): void {
  post({ type: "notebook-action-state", removes, focusedIn });
}

/** Whether the notebook has writing not yet on the server: the Mac's window
 *  close waits for its save then (docs/design-notebook.md §4.5). */
export function postNotebookSaveState(unsaved: boolean): void {
  post({ type: "notebook-save-state", unsaved });
}

/**
 * Whether the notebook's own undo and redo can act (docs/design-notebook.md
 * §13): Edit ▸ Undo stays in the menu while the researcher writes there, and
 * runs the editor's undo. False while a card's title or note has the keyboard,
 * whose undo is the field's own. No-ops outside WKWebView.
 */
export function postNotebookUndoState(
  canUndo: boolean,
  canRedo: boolean,
  undoLabel: string | null = null,
  redoLabel: string | null = null,
): void {
  post({ type: "notebook-undo-state", canUndo, canRedo, undoLabel, redoLabel });
}

/**
 * Whether Format ▸ Move Block Up and Down would move anything: greyed at the
 * page's ends, while a card's field has the keyboard, or on a page only being
 * read, as Mac menus grey what would do nothing (accessibility review, 6 Dec).
 * No-ops outside WKWebView.
 */
export function postNotebookMoveState(canMoveUp: boolean, canMoveDown: boolean): void {
  post({ type: "notebook-move-state", canMoveUp, canMoveDown });
}

/** Whether Edit ▸ Copy as Markdown has anything to copy: greyed with nothing
 *  selected, as Copy is. A page only being read can copy too. */
export function postNotebookCopyState(canCopy: boolean): void {
  post({ type: "notebook-copy-state", canCopy });
}

/**
 * Something from another lens went into the notebook: the Mac's lens rail
 * gives its Notebook row the same gulp the web tab bar gives its tab
 * (`notebookGulp.ts`; `LensRail.swift`). Once per add, never on a
 * remove or a refusal. No-ops outside WKWebView.
 */
export function postNotebookAdded(): void {
  post({ type: "notebook-added" });
}
