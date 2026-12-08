/**
 * The Notebook's Aa menu in the browser (docs/design-notebook-type-menu.md §3.2):
 * Font (Serif, Sans Serif), Text Size (its stops Small, Medium, Large) and the shared
 * Break Long Quoted Paragraphs. An icon tab in the tab bar's tools, beside
 * Export, on the Notebook lens only (NavTools); the Notebook has no lens toolbar.
 *
 * DisplayMenu's sibling: the Export menu's family (`useDropdown` +
 * `useMenuKeyboard`, the `export-dropdown-*` classes), a group label standing
 * for each of the Mac's submenus, as the Export menu does for Save Notebook As.
 * Like Display, the choices persist and the menu stays open on a choice so the
 * reader can try them; Escape and a click outside close it.
 *
 * Lazy (NavTools), so the tab bar's first paint does not carry it.
 */

import { useRef } from "react";
import { useTranslation } from "react-i18next";
import { useDropdown } from "../../hooks/useDropdown";
import { useMenuKeyboard } from "../../hooks/useMenuKeyboard";
import { Icon, type IconName } from "../../components/Icon";
import { setDisplayPref, useDisplayBreaks } from "../../contexts/DisplayPrefsStore";
import {
  setNotebookType,
  SIZE_STOPS,
  useNotebookType,
  type NotebookFont,
  type NotebookSizeStop,
} from "../../contexts/NotebookTypeStore";
import { ensureNotebookStrings, NOTEBOOK_STRINGS } from "./notebookStrings";
import "./notebook-type.css";

void ensureNotebookStrings();

/** The face each Font row is set in, so the row shows what it chooses. */
const FACE: Record<NotebookFont, string> = {
  serif: "var(--bn-font-editorial)",
  sans: "var(--bn-font-body)",
};

export function NotebookTypeMenu() {
  const { t } = useTranslation("notebook", NOTEBOOK_STRINGS);
  const { t: tc } = useTranslation();
  const type = useNotebookType();
  const breaks = useDisplayBreaks();
  const triggerRef = useRef<HTMLButtonElement | null>(null);
  const { open, setOpen, toggle, containerRef } = useDropdown();
  const { menuRef } = useMenuKeyboard({ open, onClose: () => setOpen(false), triggerRef });

  // useMenuKeyboard turns Enter/Space on the focused row into a click.
  const suppressKeyScroll = (e: React.KeyboardEvent) => {
    if (e.key === "Enter" || e.key === " ") e.preventDefault();
  };

  const check = (on: boolean) => (
    <span className="export-dropdown-check" aria-hidden="true">
      {on && <Icon name="check" size="menu" decorative />}
    </span>
  );

  const radio = (testId: string, glyph: React.ReactNode, label: string, checked: boolean, onChoose: () => void) => (
    <li
      role="menuitemradio"
      aria-checked={checked}
      tabIndex={-1}
      className="export-dropdown-item export-dropdown-scope"
      data-testid={testId}
      onClick={onChoose}
      onKeyDown={suppressKeyScroll}
    >
      {check(checked)}
      {glyph}
      {label}
    </li>
  );

  const fontRow = (value: NotebookFont, label: string) =>
    radio(
      `bn-nb-type-font-${value}`,
      // The face itself is the icon: "Aa" set in it, as the Mac popover's disc.
      <span className="bn-nb-type-aa" style={{ fontFamily: FACE[value] }} aria-hidden="true">
        Aa
      </span>,
      label,
      type.font === value,
      () => setNotebookType("font", value),
    );

  // Text Size is continuous (the Mac popover has a slider); the menu offers its
  // three named stops, ticked only on exactly a stop, as Display's Density rows.
  const sizeRow = (stop: NotebookSizeStop, icon: IconName, label: string) =>
    radio(`bn-nb-type-size-${stop}`, <Icon name={icon} size="menu" decorative />, label, type.size === SIZE_STOPS[stop], () =>
      setNotebookType("size", SIZE_STOPS[stop]),
    );

  const group = (id: string, label: string, rows: React.ReactNode) => (
    <li role="none">
      <ul role="group" aria-labelledby={id} className="display-group">
        <li id={id} role="presentation" className="export-dropdown-group-label">
          {label}
        </li>
        {rows}
      </ul>
    </li>
  );

  return (
    <div ref={containerRef} className="export-dropdown-wrapper">
      <button
        ref={triggerRef}
        type="button"
        className="bn-tab bn-tab-icon"
        aria-label={t("type.button")}
        aria-haspopup="menu"
        aria-expanded={open}
        title={t("type.button")}
        onClick={toggle}
        data-testid="bn-nb-type-trigger"
      >
        <Icon name="display" px={16} decorative />
      </button>

      {open && (
        <ul
          ref={menuRef}
          role="menu"
          aria-label={t("type.button")}
          className="export-dropdown-menu display-menu"
          data-testid="bn-nb-type-menu"
        >
          {group("bn-nb-type-font-label", t("type.font"), <>
            {fontRow("serif", t("type.serif"))}
            {fontRow("sans", t("type.sansSerif"))}
          </>)}
          <li role="separator" className="export-dropdown-separator" />
          {group("bn-nb-type-size-label", t("type.textSize"), <>
            {sizeRow("small", "textSizeSmall", t("type.small"))}
            {sizeRow("medium", "textSizeMedium", t("type.medium"))}
            {sizeRow("large", "textSizeLarge", t("type.large"))}
          </>)}
          <li role="separator" className="export-dropdown-separator" />
          <li
            role="menuitemcheckbox"
            aria-checked={breaks === "on"}
            tabIndex={-1}
            className="export-dropdown-item export-dropdown-scope"
            data-testid="bn-nb-type-breaks"
            onClick={() => setDisplayPref("breaks", breaks === "on" ? "off" : "on")}
            onKeyDown={suppressKeyScroll}
          >
            {check(breaks === "on")}
            {tc("toolbar.displayBreakParagraphs")}
          </li>
        </ul>
      )}
    </div>
  );
}

export default NotebookTypeMenu;
