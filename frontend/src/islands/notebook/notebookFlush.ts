/**
 * The open notebook's save, for anything that reads the saved notebook (Export
 * Notebook…, Save Notebook As): what is on screen is saved first, so an export
 * never carries an older draft than the researcher sees.
 *
 * "Nothing open" is not "all saved" while unsent text waits elsewhere: a lens
 * reloading, a load that failed holding carried text, a closed editor's text
 * still retrying, or carried text not yet merged. Each sets a block, and an
 * export then says the latest changes aren't saved (found by review, 3 Dec 2026).
 */

import { postNotebookSaveState } from "./notebookBridge";

let flusher: (() => Promise<boolean>) | null = null;
const blocks = new Set<string>();
/** The open editor has changes not yet on the server. */
let dirty = false;
let told: boolean | null = null;

/** Tell the Mac whether anything is unsent: the open editor's changes or text
 *  waiting elsewhere, the same answer a quit's flush gives (review: the window
 *  close heard only the open editor, and closed over retrying text). */
function tell(): void {
  const unsaved = dirty || blocks.size > 0;
  if (unsaved === told) return;
  told = unsaved;
  postNotebookSaveState(unsaved);
}

/** The open editor's saver: are its changes all on the server? */
export function setNotebookDirty(on: boolean): void {
  dirty = on;
  tell();
}

/** The lens registers its saver's flush while it is open; null when it closes. */
export function setNotebookFlusher(fn: (() => Promise<boolean>) | null): void {
  flusher = fn;
}

/** Unsent text is waiting somewhere for ``reason``: no export reads past it. */
export function setNotebookBlock(reason: string, on: boolean): void {
  if (on) blocks.add(reason);
  else blocks.delete(reason);
  tell();
}

/** Save what the open notebook holds. True when it is all on the server, or no
 *  notebook is open and no unsent text waits anywhere. */
export async function flushOpenNotebook(): Promise<boolean> {
  if (blocks.size) return false;
  return flusher ? flusher() : true;
}

// The Mac app asks this at quit (NotebookQuitFlush.swift): save what is open,
// and say whether everything is on the server. Installed with the notebook's
// code, so a page that never opened a notebook has nothing to answer for.
(window as unknown as { bnFlushNotebook?: () => Promise<boolean> }).bnFlushNotebook = () =>
  flushOpenNotebook().catch(() => false);

export function resetNotebookFlushForTests(): void {
  flusher = null;
  blocks.clear();
  dirty = false;
  told = null;
}
