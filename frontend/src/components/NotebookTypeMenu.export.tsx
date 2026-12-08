/**
 * Export-build stand-in for the Notebook's Aa menu (NavTools.tsx;
 * docs/design-notebook-type-menu.md). The report export never carries the
 * notebook (design-notebook.md §12.6) and the single-file build inlines lazy
 * imports, so vite.export.config.ts aliases the menu here;
 * src/exportBundle.guard.test.ts fails if a notebook module reaches the export.
 * A default export, as NavTools' lazy import reads: it sits in the first-paint
 * bundle, which has no bytes to spare.
 */
export default function NotebookTypeMenu() {
  return null;
}
