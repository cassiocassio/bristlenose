/**
 * The Export menu's rows on the Notebook lens (docs/design-notebook.md §12.3;
 * owner, 3 Dec 2026: the notebook's outputs live in the one Export menu, and on
 * this lens it drops Export Report…). Export Notebook… (one self-contained
 * page) first, then Save Notebook As ▸ Markdown, Word.
 *
 * **Names first, and once** (owner, 3 Dec 2026): "Remove participant names from
 * labels" is the menu's first row, a switch the researcher sees before choosing
 * a format; the dialogs that follow ask only about the format.
 *
 * Choosing hands the format to the dropdown, which closes the menu and opens
 * the dialog outside it: a dialog drawn inside the menu was closed by the
 * menu's own outside-press handling at the first mouse press in it.
 *
 * Lazy, so the toolbar's first paint pays for the import stub only.
 */

import { useTranslation, type UseTranslationOptions } from "react-i18next";
import { Icon } from "../../components/Icon";
import { NOTEBOOK_FORMATS, type NotebookFormat } from "./NotebookExportDialog";
import { ensureNotebookStrings } from "./notebookStrings";

void ensureNotebookStrings();

/** Re-render when the notebook's strings arrive (they load after the menu can open). */
const STRINGS_OPTS = { bindI18nStore: "added" } as UseTranslationOptions<undefined>;

export function NotebookExportMenu({
  onChoose,
  anonymise,
  onToggleAnonymise,
}: {
  onChoose: (format: NotebookFormat) => void;
  anonymise: boolean;
  onToggleAnonymise: () => void;
}) {
  const { t } = useTranslation("notebook", STRINGS_OPTS);
  const { t: tc } = useTranslation();
  const row = (f: NotebookFormat, label: string, testId: string, ariaLabel?: string) => (
    <li
      key={f}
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
      {/* A setting, not an action: it leaves the menu open (as the clips' subtitle row). */}
      <li
        role="menuitemcheckbox"
        aria-checked={anonymise}
        tabIndex={-1}
        className="export-dropdown-item export-dropdown-scope"
        data-testid="export-notebook-anonymise"
        onClick={onToggleAnonymise}
        onKeyDown={(e) => {
          if (e.key === "Enter" || e.key === " ") e.preventDefault();
        }}
      >
        <span className="export-dropdown-check" aria-hidden="true">
          {anonymise && <Icon name="check" size="menu" decorative />}
        </span>
        {tc("export.anonymise")}
      </li>
      <li role="separator" className="export-dropdown-separator" />
      {NOTEBOOK_FORMATS.filter((f) => f.door === "export").map((f) => row(f.id, t(f.label), "export-notebook"))}
      <li role="none" className="export-dropdown-hint">
        {t("exportNotebookHint")}
      </li>
      <li role="separator" className="export-dropdown-separator" />
      <li role="presentation" className="export-dropdown-group-label">
        {saveAs}
      </li>
      {/* Whole sentences, never "Save As" glued to "Markdown…": the order and
          the ellipsis were wrong in Japanese and Turkish (i18n review, 6 Dec). */}
      {NOTEBOOK_FORMATS.filter((f) => f.door === "saveAs").map((f) =>
        row(f.id, t(f.label), `export-notebook-${f.id}`, t(f.heading)),
      )}
    </>
  );
}

export default NotebookExportMenu;
