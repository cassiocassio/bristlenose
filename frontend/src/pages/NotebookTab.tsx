import { lazy } from "react";
import { Navigate } from "react-router-dom";
import { isExportMode } from "../utils/exportData";

// The Notebook lens (docs/design-notebook.md). Lazy-loaded so the editor (TipTap and
// ProseMirror) and its strings code-split into their own chunk and cost the first paint
// nothing. The nav offers it only behind featureFlags.notebook.
const NotebookLens = lazy(() =>
  import("../islands/notebook/NotebookLens").then((m) => ({ default: m.NotebookLens })),
);

export function NotebookTab() {
  // The report export never carries the notebook: it has its own door (§12.6).
  if (isExportMode()) return <Navigate to="/report/" replace />;
  return <NotebookLens />;
}
