/**
 * The page's half of the Mac's Save Notebook As… (docs/design-notebook.md
 * §12.3, built 9 Dec 2026). The app asks (`prepareNotebookSave` over the menu
 * bridge) before it shows its save panel; the page saves what is on screen and
 * answers with the notebook's title, for the file's name, and how many clips
 * are open, which decides whether the panel saves one file or a folder of the
 * page and its clips. The app does the rest: the panel, the fetch, the write.
 */

import { apiGet } from "../../utils/api";
import { flushOpenNotebook } from "./notebookFlush";

export interface NotebookSavePrepared {
  /** Everything on screen is on the server; false and nothing is written. */
  saved: boolean;
  /** The notebook's first line, or "" when it has none. */
  title: string;
  /** The open clips that travel with it (the server's manifest), 0 for none. */
  clips: number;
  /** The clips could not be counted: the app says the save failed. */
  failed?: true;
}

export async function prepareNotebookSave(title: () => string): Promise<NotebookSavePrepared> {
  // A save that throws is a save that didn't happen, and still an answer.
  const saved = await flushOpenNotebook().catch(() => false);
  if (!saved) return { saved, title: title(), clips: 0 };
  try {
    const out = await apiGet<{ manifest?: unknown[] }>("/notebook/render?format=markdown&clips=true");
    return { saved, title: title(), clips: out.manifest?.length ?? 0 };
  } catch {
    // An answer either way: the app waits on it, and a thrown promise reaches it as nothing.
    return { saved, title: title(), clips: 0, failed: true };
  }
}
