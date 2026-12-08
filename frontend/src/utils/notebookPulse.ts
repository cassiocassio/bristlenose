/**
 * The Notebook lens's row takes something in: one small gulp on the
 * destination, so the researcher sees where the quote went (owner, 8 Dec 2026;
 * "Gulp" in docs/mockups/notebook-pulse-lab.html). The curve is
 * `bn-eaten` in organisms/global-nav.css, its numbers the `--bn-eaten-*` tokens.
 *
 * `pulseNotebook()` is called from the one place an add from another lens
 * succeeds (`setInNotebook`, NotebookToggle.tsx), so every trigger (the card's
 * button, `n`, the menus, any later one) gets it. The tab bar listens; the Mac
 * app is told over the bridge by the caller, from the notebook's lazy chunk.
 *
 * Here and not in the notebook's chunk: the tab bar is on every page's first
 * paint, and this is a few lines.
 */

const listeners = new Set<() => void>();

/** Something was added to the notebook. */
export function pulseNotebook(): void {
  listeners.forEach((l) => l());
}

/** Hear every add; returns the unsubscribe. */
export function onNotebookPulse(l: () => void): () => void {
  listeners.add(l);
  return () => {
    listeners.delete(l);
  };
}

/** Play the gulp on `el` from the start, even if the last one is still playing
 *  (two adds in a row are two gulps). Reduced motion is the stylesheet's.
 *
 *  A data attribute, not a class: the tab's className is React's, and a
 *  re-render would take a class away mid-gulp. The mark stays after the gulp
 *  (a finished animation draws nothing) and is never cleared on `animationend`:
 *  a restart's cancel of the old gulp lands a frame later and would clear the
 *  new one (frontend/gotchas.md, "remove-reflow-set"). */
export function playEaten(el: HTMLElement): void {
  el.removeAttribute("data-eaten");
  void el.offsetWidth; // restart: the mark must be seen to leave
  el.setAttribute("data-eaten", "");
}
