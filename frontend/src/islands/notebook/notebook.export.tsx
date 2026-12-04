import { Navigate } from "react-router-dom";

/**
 * Export-build stand-in for the notebook (docs/design-notebook.md §12.1, §12.6).
 *
 * The report export never carries the notebook, and the single-file export
 * build inlines every lazy import: without this, the editor (TipTap and
 * ProseMirror, about 130 kB compressed) and every language's notebook strings
 * rode inside each exported report (found 3 Dec 2026). `vite.export.config.ts`
 * aliases the lens and the Quotes button to this file;
 * `src/exportBundle.guard.test.ts` fails if any notebook module or the string
 * "prosemirror" reaches the export bundle.
 */
export function NotebookLens() {
  return <Navigate to="/report/" replace />;
}

export function NotebookToggle(_props: { domId: string; inNotebook: boolean }) {
  return null;
}

export function isInNotebook(_domId: string, fromServer: boolean): boolean {
  return fromServer;
}

export async function setInNotebook(): Promise<void> {}

export async function toggleInNotebook(): Promise<void> {}

export function NotebookMenuState(_props: { focusedId: string | null; selectedIds: Set<string> }) {
  return null;
}

export function noteMembership(): void {}

export function NotebookExportMenu(_props: {
  onChoose: (format: "html" | "md" | "docx") => void;
  anonymise: boolean;
  onToggleAnonymise: () => void;
}) {
  return null;
}

export function NotebookExportDialog(_props: { format: unknown; anonymise: boolean; onClose: () => void }) {
  return null;
}

export default NotebookExportMenu;
