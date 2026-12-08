/**
 * Something from another lens went into the notebook: the Notebook lens's row
 * gulps (`utils/gulp.ts`, `atoms/gulp.css`), so the researcher sees where the
 * quote went (owner, 8 Dec 2026). The web tab bar's Notebook tab here, and the
 * Mac's rail row over the bridge (`LensRail.swift`).
 *
 * Called from the one place an add from another lens succeeds
 * (`setInNotebook`, NotebookToggle.tsx), so every trigger (the card's button,
 * `n`, the menus, any later one) gets it.
 *
 * Here, in the notebook's lazy chunk, and not as a listener in the tab bar:
 * the tab bar is on every page's first paint, which has no bytes to spare
 * (`scripts/check-bundle-budget.py`, 8 Dec 2026), and only this chunk adds.
 * The tab is found by its link to the Notebook lens (NavBar's `TAB_ROUTES`),
 * so the tab bar carries nothing for it. A lens withheld during a run is a
 * span with no link, and has nothing to gulp.
 */

import { markGulp } from "../../utils/gulp";
import { postNotebookAdded } from "./notebookBridge";

export function gulpNotebook(): void {
  const tab = document.querySelector<HTMLElement>('.bn-global-nav > a.bn-tab[href$="/report/notebook/"]');
  // Not while it is the active tab: the researcher is already looking at the notebook.
  if (tab && !tab.classList.contains("active")) markGulp(tab);
  postNotebookAdded();
}
