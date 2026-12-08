/**
 * Something was added to the notebook: the Notebook lens's row gulps
 * (`utils/gulp.ts`, `atoms/gulp.css`), so the researcher sees where the quote
 * went (owner, 8 Dec 2026). This module is only the event; the gulp is the
 * design system's.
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
