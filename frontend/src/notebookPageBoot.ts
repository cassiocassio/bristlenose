import type { ReactNode } from "react";

/**
 * Export Notebook…'s page boots here, in the export build only
 * (`vite.export.config.ts` aliases this module to `notebookPageBoot.export.tsx`).
 * In serve mode there is no such page: this answers null, and the router mounts.
 */
export function notebookPage(): ReactNode | null {
  return null;
}
