import { createRoot } from "react-dom/client";
import { RouterProvider } from "react-router-dom";
import { router } from "./router";
import { isExportMode } from "./utils/exportData";
import { redirectHashToPathname } from "./utils/hashRedirect";
import { applySavedZoom } from "./utils/zoom";
import { applySavedDisplayPrefs } from "./contexts/DisplayPrefsStore";
import { applySavedFocusMode } from "./contexts/FocusModeStore";
import { applySavedNotebookType } from "./contexts/NotebookTypeStore";
import { featureFlags } from "./utils/featureFlags";
import { notebookPage } from "./notebookPageBoot";

// Initialise i18next — must be imported before any component that uses useTranslation.
import { desktopEnReady } from "./i18n";

// Translucent chrome (spike): mirror __BRISTLENOSE_EMBEDDED__ into an HTML
// attribute the CSS cascade can gate on. The native WKUserScript sets
// __BRISTLENOSE_EMBEDDED__ at .atDocumentStart before the page loads; running
// this at module top-level (before createRoot below) lands the attribute
// before first paint, so body { background: transparent } takes effect on
// the first frame and there's no white flash for the toolbar frost to sample.
if (
  (window as unknown as Record<string, unknown>).__BRISTLENOSE_EMBEDDED__ === true
) {
  document.documentElement.setAttribute("data-embedded", "true");
}

// The notebook's one-lease-per-window check (islands/notebook/notebookApi.ts):
// mark this page live at load, so a tab duplicated before the notebook was
// first used still knows it is a second window. Read what was there first.
if (featureFlags.notebook) {
  try {
    const live = "bn-notebook-client-live";
    (window as unknown as { __bnNbLive?: string | null }).__bnNbLive = sessionStorage.getItem(live);
    sessionStorage.setItem(live, "1");
    addEventListener("pagehide", () => sessionStorage.setItem(live, "0"));
    addEventListener("pageshow", () => sessionStorage.setItem(live, "1"));
  } catch {
    /* no sessionStorage: one id per page load */
  }
}

// The saved zoom, before first paint (R89). On the Mac the native seed has put
// it into this web view's storage already, at document start.
applySavedZoom();
// The saved Display choices (layout, density, breaks), before first paint.
applySavedDisplayPrefs();
// Focus Mode persists (owner, 4 Nov 2026): put the saved choice back too.
applySavedFocusMode();
// The Notebook's Font and Text Size, before first paint (design-notebook-type-menu.md).
applySavedNotebookType();

// ── SPA mode (serve) / Export mode ──────────────────────────────────────
// When #bn-app-root exists, mount the full React Router app.
// In serve mode: browser router (pathname routes).
// In export mode: hash router (file:// has no server for History API).

const appRoot = document.getElementById("bn-app-root");
if (appRoot) {
  // Hash redirect only in serve mode — export uses hash router
  if (!isExportMode()) redirectHashToPathname();
  // Export Notebook…'s page draws instead of the report (export build only).
  const mount = () => createRoot(appRoot).render(notebookPage() ?? <RouterProvider router={router} />);
  // On the Mac, mount once the English desktop strings are in (desktopEnReady).
  if (desktopEnReady) void desktopEnReady.then(mount);
  else mount();
}

// ── Legacy island mode ──────────────────────────────────────────────────
// Fallback for transcript HTML files served as standalone pages (during
// transition) and for the static render path (bristlenose render).
// Each island checks for its own mount point and renders independently.

if (!appRoot) {
  // Lazy-import islands only when needed (not bundled into SPA path)
  void Promise.all([
    import("./islands/HelloIsland"),
    import("./islands/SessionsTable"),
  ]).then(([{ HelloIsland }, { SessionsTable }]) => {
    const helloRoot = document.getElementById("bn-react-root");
    if (helloRoot) {
      createRoot(helloRoot).render(<HelloIsland />);
    }

    const sessionsRoot = document.getElementById("bn-sessions-table-root");
    if (sessionsRoot) {
      const projectId = sessionsRoot.getAttribute("data-project-id") || "1";
      createRoot(sessionsRoot).render(<SessionsTable projectId={projectId} />);
    }
  });
}
