/**
 * ExportDropdown — tab-contextual export action menu in the NavBar.
 *
 * On Quotes tab: Copy Quotes | Save as Spreadsheet | Export Report...
 * On other tabs: Export Report... only.
 *
 * Uses useDropdown for open/close and useMenuKeyboard for arrow-key
 * navigation per WAI-ARIA menu button pattern.
 */

import { Suspense, lazy, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useLocation } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { useDropdown } from "../hooks/useDropdown";
import { useMenuKeyboard } from "../hooks/useMenuKeyboard";
import { useProjectId } from "../hooks/useProjectId";
import { useFocus } from "../contexts/FocusContext";
import { filterStateOf, useQuotesStore } from "../contexts/QuotesContext";
import { filterQuotes } from "../utils/filter";
import {
  copyQuotesToClipboard,
  saveQuotesSpreadsheet,
  extractVideoClips,
  exportScreens,
} from "../utils/exportActions";
import { isExportMode } from "../utils/exportData";
import { isReportPartial, useLenses } from "../contexts/ConditionStore";
import { Icon } from "./Icon";
import { toggleSubtitlePref, useSubtitlePrefs } from "../utils/subtitlePrefs";
import { featureFlags } from "../utils/featureFlags";

// ── Icon ──────────────────────────────────────────────────────────────────

function DownloadIcon() {
  return (
    <Icon name="export" px={16} decorative />
  );
}

// ── Helpers ────────────────────────────────────────────────────────────────

function isQuotesTab(pathname: string): boolean {
  return pathname === "/report/quotes" || pathname === "/report/quotes/";
}

function isNotebookTab(pathname: string): boolean {
  return pathname === "/report/notebook" || pathname.startsWith("/report/notebook/");
}

// The Notebook lens's rows and their dialog (design-notebook.md §12.3): lazy, so
// the toolbar's first paint pays only for these stubs.
const loadNotebookMenu = () => import("../islands/notebook/NotebookExportMenu");
const NotebookExportMenu = lazy(loadNotebookMenu);
const NotebookExportDialog = lazy(() =>
  import("../islands/notebook/NotebookExportDialog").then((m) => ({ default: m.NotebookExportDialog })),
);

function isScreensTab(pathname: string): boolean {
  return pathname === "/report/screens" || pathname.startsWith("/report/screens/");
}

// ── Props ─────────────────────────────────────────────────────────────────

interface ExportDropdownProps {
  onExportReport: () => void;
  onSendToMiro: () => void;
  /** Absent, or `featureFlags.figjamExport` off, and the row is not shown. */
  onSendToFigJam?: () => void;
}

// ── Component ─────────────────────────────────────────────────────────────

export function ExportDropdown({ onExportReport, onSendToMiro, onSendToFigJam }: ExportDropdownProps) {
  const { t } = useTranslation();
  // A first analysis still delivering sessions: the report is not whole yet.
  const reportPartial = isReportPartial(useLenses());
  const location = useLocation();
  const projectId = useProjectId();
  const triggerRef = useRef<HTMLButtonElement | null>(null);

  const { open, setOpen, toggle, containerRef } = useDropdown();
  const { menuRef } = useMenuKeyboard({
    open,
    onClose: () => setOpen(false),
    triggerRef,
  });

  const onQuotes = isQuotesTab(location.pathname);
  // The toolbar morphs with the lens: Screens gets its own export (docs/design-screens-export.md §7).
  const onScreens = isScreensTab(location.pathname);
  const onNotebook = featureFlags.notebook && isNotebookTab(location.pathname);
  // The chosen notebook output's dialog, drawn outside the menu (the menu closes
  // on any press outside it, and a portalled dialog counts as outside).
  const [notebookFormat, setNotebookFormat] = useState<"html" | "md" | "docx" | null>(null);
  // Remove participant names: chosen first, in the menu, for whichever format follows.
  const [notebookAnonymise, setNotebookAnonymise] = useState(false);
  // Loaded before the menu first opens, so keyboard focus lands on its first row.
  useEffect(() => {
    if (onNotebook) void loadNotebookMenu();
  }, [onNotebook]);
  const { burnSubtitles } = useSubtitlePrefs();

  // ── Quote count (only compute on Quotes tab) ─────────────────────────

  const store = useQuotesStore();
  const { selectedIds } = useFocus();

  const filterState = filterStateOf(store);

  const visibleQuotes = useMemo(
    () => (onQuotes ? filterQuotes(store.quotes, filterState) : []),
    [onQuotes, store.quotes, filterState],
  );

  // Three export scopes, mirroring the native Quotes menu. "All" = every quote
  // currently on screen (respects the toolbar filter, excludes hidden);
  // "Selected" = the live multi-selection; "Starred" = visible & starred. Each
  // export action (Copy · Spreadsheet · Clips) offers all three; a scope is
  // disabled when its set is empty.
  const allIds = useMemo(
    () => (onQuotes ? visibleQuotes.map((q) => q.dom_id) : []),
    [onQuotes, visibleQuotes],
  );
  const selectedScopeIds = useMemo(
    () => (onQuotes ? Array.from(selectedIds) : []),
    [onQuotes, selectedIds],
  );
  const starredScopeIds = useMemo(
    () =>
      onQuotes
        ? visibleQuotes.filter((q) => store.starred[q.dom_id]).map((q) => q.dom_id)
        : [],
    [onQuotes, visibleQuotes, store.starred],
  );

  // ── Handlers ──────────────────────────────────────────────────────────
  // Behaviour lives in utils/exportActions so the macOS native menu (via
  // AppLayout's bridge handlers) invokes the identical logic. Anonymise is
  // false here — on the web it rides the Export Report modal checkbox.

  const runScoped = useCallback(
    (action: "copy" | "spreadsheet" | "clips", ids: string[]) => {
      if (ids.length === 0) return;
      setOpen(false);
      if (action === "copy") void copyQuotesToClipboard(store, ids, t);
      else if (action === "spreadsheet") saveQuotesSpreadsheet(projectId, ids, t);
      else void extractVideoClips(ids, t);
    },
    [setOpen, store, projectId, t],
  );

  const handleExportReport = useCallback(() => {
    setOpen(false);
    onExportReport();
  }, [setOpen, onExportReport]);

  // Miro export — opens the multi-step modal (connect → configure → push),
  // mirroring Export Report. The panel lives in AppLayout; the macOS native
  // menu reaches it via the bridge's `sendToMiro` case.
  const handleExportScreens = useCallback(() => {
    setOpen(false);
    void exportScreens(t);
  }, [setOpen, t]);

  const handleSendToMiro = useCallback(() => {
    setOpen(false);
    onSendToMiro();
  }, [setOpen, onSendToMiro]);

  // FigJam — a board file for the plugin (FigJamExportPanel, in AppLayout).
  const handleSendToFigJam = useCallback(() => {
    setOpen(false);
    onSendToFigJam?.();
  }, [setOpen, onSendToFigJam]);
  const showFigJam = featureFlags.figjamExport && !!onSendToFigJam;

  // Every row's key handler only stops the page scrolling: useMenuKeyboard
  // already turns Enter/Space on the focused row into a click, so running the
  // action here as well would run it twice (two clip jobs, two downloads).
  const suppressKeyScroll = (e: React.KeyboardEvent) => {
    if (e.key === "Enter" || e.key === " ") e.preventDefault();
  };

  // Render one export action as a labelled group of three scope rows
  // (All / Selected / Starred), each disabled when its id set is empty.
  // `option` is a setting row shown between the heading and the scopes, so it
  // is reached before the rows that start the export.
  const renderScopeGroup = (
    action: "copy" | "spreadsheet" | "clips",
    heading: string,
    hint?: string,
    option?: React.ReactNode,
  ) => {
    // `{{n}}`, not `{{count}}`, is deliberate: i18next reads a `count` option as a
    // plural selector, so these non-plural labels would resolve through `_one`/
    // `_other` stems that don't exist and fall back to the raw key. The native
    // twin (`desktop.menu.quotes.copyScope*`) does use `{{count}}` — Swift's I18n
    // only pluralises via an explicit `plural()` call, so there's no such trap.
    const scopes = [
      { key: "all", label: t("export.scope.all", { n: allIds.length }), ids: allIds },
      {
        key: "selected",
        label: t("export.scope.selected", { n: selectedScopeIds.length }),
        ids: selectedScopeIds,
      },
      {
        key: "starred",
        label: t("export.scope.starred", { n: starredScopeIds.length }),
        ids: starredScopeIds,
      },
    ];
    return (
      <>
        <li role="presentation" className="export-dropdown-group-label">
          {heading}
        </li>
        {option}
        {scopes.map((s) => {
          const disabled = s.ids.length === 0;
          return (
            <li
              key={`${action}-${s.key}`}
              role="menuitem"
              tabIndex={-1}
              aria-disabled={disabled || undefined}
              className={`export-dropdown-item export-dropdown-scope${disabled ? " is-disabled" : ""}`}
              data-testid={`export-${action}-${s.key}`}
              onClick={disabled ? undefined : () => runScoped(action, s.ids)}
              onKeyDown={suppressKeyScroll}
            >
              {s.label}
            </li>
          );
        })}
        {hint ? (
          <li role="none" className="export-dropdown-hint">
            {hint}
          </li>
        ) : null}
      </>
    );
  };

  // ── Render ────────────────────────────────────────────────────────────

  if (isExportMode()) return null;

  return (
    <div ref={containerRef} className="export-dropdown-wrapper" style={{ position: "relative" }}>
      <button
        ref={triggerRef}
        className="bn-tab bn-tab-icon"
        aria-label={t("buttons.export")}
        aria-haspopup="menu"
        aria-expanded={open}
        title={t("buttons.export")}
        onClick={toggle}
      >
        <DownloadIcon />
      </button>

      {open && (
        <ul
          ref={menuRef}
          role="menu"
          className="export-dropdown-menu"
          data-testid="export-dropdown-menu"
        >
          {onQuotes && (
            <>
              {renderScopeGroup("copy", t("export.copyQuotes"), t("export.pasteHint"))}
              <li role="separator" className="export-dropdown-separator" />
              {renderScopeGroup("spreadsheet", t("export.saveAsSpreadsheet"))}
              <li role="separator" className="export-dropdown-separator" />
              {renderScopeGroup(
                "clips",
                t("export.extractClips"),
                undefined,
                // A setting, not an action: toggling leaves the menu open so
                // the researcher can go on to pick a scope.
                <li
                  role="menuitemcheckbox"
                  aria-checked={burnSubtitles}
                  tabIndex={-1}
                  className="export-dropdown-item export-dropdown-scope"
                  data-testid="export-clips-burn"
                  onClick={() => toggleSubtitlePref("burnSubtitles")}
                  onKeyDown={suppressKeyScroll}
                >
                  <span className="export-dropdown-check" aria-hidden="true">
                    {burnSubtitles && <Icon name="check" size="menu" decorative />}
                  </span>
                  {t("export.clips.burnSubtitles")}
                </li>
              )}
              <li role="separator" className="export-dropdown-separator" />
            </>
          )}
          {onScreens && (
            <>
              <li
                role="menuitem"
                tabIndex={-1}
                className="export-dropdown-item"
                data-testid="export-screens"
                onClick={handleExportScreens}
                onKeyDown={suppressKeyScroll}
              >
                {t("export.screens.exportScreens")}
              </li>
              <li role="none" className="export-dropdown-hint">
                {t("export.screens.exportHint")}
              </li>
              <li role="separator" className="export-dropdown-separator" />
            </>
          )}
          {onNotebook ? (
            // The notebook's own outputs; Export Report… stays in File (owner, 3 Dec 2026).
            <Suspense fallback={null}>
              <NotebookExportMenu
                anonymise={notebookAnonymise}
                onToggleAnonymise={() => setNotebookAnonymise((on) => !on)}
                onChoose={(format) => {
                  setOpen(false);
                  setNotebookFormat(format);
                }}
              />
            </Suspense>
          ) : (
            <li
              role="menuitem"
              tabIndex={-1}
              className={`export-dropdown-item${reportPartial ? " is-disabled" : ""}`}
              aria-disabled={reportPartial || undefined}
              onClick={reportPartial ? undefined : handleExportReport}
              onKeyDown={suppressKeyScroll}
            >
              {t("export.exportReport")}
            </li>
          )}
          <li role="separator" className="export-dropdown-separator" />
          <li
            role="menuitem"
            tabIndex={-1}
            className="export-dropdown-item"
            onClick={handleSendToMiro}
            onKeyDown={suppressKeyScroll}
          >
            {t("miro.menuLabel")}
          </li>
          {showFigJam && (
            <li
              role="menuitem"
              tabIndex={-1}
              className="export-dropdown-item"
              onClick={handleSendToFigJam}
              onKeyDown={suppressKeyScroll}
              data-testid="bn-export-figjam"
            >
              {t("figjam.menuLabel")}
            </li>
          )}
        </ul>
      )}
      {notebookFormat ? (
        <Suspense fallback={null}>
          <NotebookExportDialog
            format={notebookFormat}
            anonymise={notebookAnonymise}
            onClose={() => setNotebookFormat(null)}
          />
        </Suspense>
      ) : null}
    </div>
  );
}
