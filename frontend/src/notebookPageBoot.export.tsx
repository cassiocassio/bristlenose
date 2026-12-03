import type { ReactNode } from "react";
import { NotebookPage, type NotebookIr } from "./islands/notebookPage/NotebookPage";
import { getExportData } from "./utils/exportData";

/** The export build's page boot: a file made by Export Notebook… carries the
 *  notebook's data (`notebook`) in place of the report's, and draws as the page. */
export function notebookPage(): ReactNode | null {
  const ir = getExportData()?.notebook as NotebookIr | undefined;
  return ir ? <NotebookPage ir={ir} /> : null;
}
