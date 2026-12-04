/**
 * The Export menu's rows on the Notebook lens (docs/design-notebook.md §12.3;
 * owner, 3 Dec 2026: the notebook's outputs live in the one Export menu, and on
 * this lens it drops Export Report…). Export Notebook… (one self-contained
 * page) first, then Save Notebook As ▸ Markdown, Word.
 *
 * Choosing hands the format to the dropdown, which closes the menu and opens
 * the dialog outside it: a dialog drawn inside the menu was closed by the
 * menu's own outside-press handling at the first mouse press in it.
 *
 * Lazy, so the toolbar's first paint pays for the import stub only.
 */

import { useTranslation, type UseTranslationOptions } from "react-i18next";
import type { NotebookFormat } from "./NotebookExportDialog";
import { ensureNotebookStrings } from "./notebookStrings";

void ensureNotebookStrings();

/** Re-render when the notebook's strings arrive (they load after the menu can open). */
const STRINGS_OPTS = { bindI18nStore: "added" } as UseTranslationOptions<undefined>;

export function NotebookExportMenu({ onChoose }: { onChoose: (format: NotebookFormat) => void }) {
  const { t } = useTranslation("notebook", STRINGS_OPTS);
  const row = (f: NotebookFormat, label: string, testId: string, ariaLabel?: string) => (
    <li
      role="menuitem"
      tabIndex={-1}
      className="export-dropdown-item"
      data-testid={testId}
      aria-label={ariaLabel}
      onClick={() => onChoose(f)}
      // The menu turns Enter and Space into a click (useMenuKeyboard): this only
      // stops the page scrolling, as the menu's other rows do.
      onKeyDown={(e) => {
        if (e.key === "Enter" || e.key === " ") e.preventDefault();
      }}
    >
      {label}
    </li>
  );
  const saveAs = t("saveNotebookAs");
  return (
    <>
      {row("html", t("exportNotebook"), "export-notebook")}
      <li role="none" className="export-dropdown-hint">
        {t("exportNotebookHint")}
      </li>
      <li role="separator" className="export-dropdown-separator" />
      <li role="presentation" className="export-dropdown-group-label">
        {saveAs}
      </li>
      {row("md", t("saveAsMarkdown"), "export-notebook-md", `${saveAs} ${t("saveAsMarkdown")}`)}
      {row("docx", t("saveAsWord"), "export-notebook-docx", `${saveAs} ${t("saveAsWord")}`)}
    </>
  );
}

export default NotebookExportMenu;
