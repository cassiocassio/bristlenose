/**
 * The tab bar's icon tabs — refresh, export, settings, help — as one group.
 *
 * Rendered by NavBar at the end of the tab row, or by Header under the
 * document title when the fit has moved them up to give the tabs the whole
 * row (SidebarStore "Fit to width", `barMode === "iconsUp"`). Moving remounts
 * it, so an open export menu closes as the window crosses that width.
 */

import { lazy, Suspense, useRef } from "react";
import { useInRouterContext, useLocation } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { setNavTools } from "../contexts/SidebarStore";
import { ExportDropdown } from "./ExportDropdown";
import { RefreshButton } from "./RefreshButton";
import { useBarMeasure } from "./navBarMeasure";
import { Icon } from "./Icon";
import { featureFlags } from "../utils/featureFlags";
import { isExportMode } from "../utils/exportData";

/** The Notebook's Aa menu (Font, Text Size), lazy: only the Notebook lens shows it. */
// The export build aliases it to NotebookTypeMenu.export.tsx (vite.export.config.ts): that
// build inlines lazy imports and must never carry the notebook.
const NotebookTypeMenu = lazy(() => import("../islands/notebook/NotebookTypeMenu"));

/** Shows it on the Notebook lens only. Its own component so `useLocation` runs
 *  only inside a router (the tab bar is also drawn without one, in tests). */
function NotebookTypeSlot() {
  const { pathname } = useLocation();
  if (!featureFlags.notebook || isExportMode() || !/^\/report\/notebook(\/|$)/.test(pathname)) return null;
  return (
    <Suspense fallback={null}>
      <NotebookTypeMenu />
    </Suspense>
  );
}

export interface NavToolsProps {
  onExportReport?: () => void;
  onSendToMiro?: () => void;
  onSendToFigJam?: () => void;
  onSettings?: () => void;
  onHelp?: () => void;
}

export function NavTools({ onExportReport, onSendToMiro, onSendToFigJam, onSettings, onHelp }: NavToolsProps) {
  const { t } = useTranslation();
  const root = useRef<HTMLDivElement>(null);
  const probeFull = useRef<HTMLSpanElement>(null);
  const probeCondensed = useRef<HTMLSpanElement>(null);
  const hasExport = !!(onExportReport && onSendToMiro);
  // The Notebook has no lens toolbar, so its Aa menu sits here, beside Export, on that lens only.
  const inRouter = useInRouterContext();
  useBarMeasure(root, ":scope > .bn-tab-icon, :scope > .export-dropdown-wrapper > .bn-tab-icon", probeFull, probeCondensed, setNavTools, String(hasExport), false);
  return (
    <div className="bn-tab-tools" ref={root}>
      <span className="bn-nav-probe" aria-hidden="true">
        <span className="bn-tab bn-tab-icon" ref={probeFull} />
        <span className="bn-global-nav--condensed">
          <span className="bn-tab bn-tab-icon" ref={probeCondensed} />
        </span>
      </span>
      <RefreshButton iconOnly data-testid="bn-navbar-refresh" />
      {hasExport && (
        <ExportDropdown
          onExportReport={onExportReport!}
          onSendToMiro={onSendToMiro!}
          onSendToFigJam={onSendToFigJam}
        />
      )}
      {inRouter && <NotebookTypeSlot />}
      <button
        className="bn-tab bn-tab-icon"
        aria-label={t("nav.settings")}
        aria-haspopup="dialog"
        title={t("nav.settings")}
        onClick={onSettings}
      >
        <Icon name="settings" px={16} decorative />
      </button>
      <button
        className="bn-tab bn-tab-icon"
        aria-label={t("nav.help")}
        aria-haspopup="dialog"
        title={t("nav.help")}
        onClick={onHelp}
      >
        <Icon name="help" px={16} decorative />
      </button>
    </div>
  );
}
