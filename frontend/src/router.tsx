/**
 * Router — defines all report routes for serve mode and export mode.
 *
 * Uses `createBrowserRouter` in serve mode (History API) and
 * `createHashRouter` in export mode (file:// has no server).
 * The AppLayout provides the NavBar; each route renders its tab content
 * inside the Outlet.
 */

import { createBrowserRouter, createHashRouter, Navigate } from "react-router-dom";
import { AppLayout } from "./layouts/AppLayout";
import { RouteError } from "./components/RouteError";
import { ProjectTab } from "./pages/ProjectTab";
import { SessionsTab } from "./pages/SessionsTab";
import { TranscriptTab } from "./pages/TranscriptTab";
import { QuotesTab } from "./pages/QuotesTab";
import { CodebookV2Tab } from "./pages/CodebookV2Tab";
import { SignalsTab } from "./pages/SignalsTab";
import { SpecimenTab } from "./pages/SpecimenTab";
import { PickerSpecimenTab } from "./pages/PickerSpecimenTab";
import { TagSpecimenTab } from "./pages/TagSpecimenTab";
import { StyleGuideTab } from "./pages/StyleGuideTab";
import { KeylineLabTab } from "./pages/KeylineLabTab";
import { TagSidebarLabTab } from "./pages/TagSidebarLabTab";
import { DiscussionTab } from "./pages/DiscussionTab";
import { ScreensTab } from "./pages/ScreensTab";
import { NotebookTab } from "./pages/NotebookTab";
import { isExportMode } from "./utils/exportData";

export const routes = [
  // Root redirect — needed for hash router in export mode where the initial
  // URL is #/ (not #/report/).  Browser router never hits this because the
  // server redirects / → /report/.
  { path: "/", element: <Navigate to="/report/" replace /> },
  {
    path: "/report",
    element: <AppLayout />,
    // Layout-level boundary — catches render errors in AppLayout itself (and
    // loader/action rejections), so a crash shows a calm fallback instead of a
    // white screen or dev-facing stack trace. Lens crashes stop one level down.
    errorElement: <RouteError />,
    children: [
      {
        // One boundary per lens (R85): a crash in a lens shows its fallback
        // inside AppLayout's Outlet, so the header, nav, sidebars and the other
        // lenses keep working. A pathless route with no element renders its
        // children through an implicit Outlet; React Router resets the
        // boundary when the location changes, so choosing another lens clears
        // it. The `/report` boundary above still catches a crash in the layout.
        errorElement: <RouteError scope="lens" />,
        children: [
          { index: true, element: <ProjectTab /> },
          { path: "sessions", element: <SessionsTab /> },
          { path: "sessions/:sessionId", element: <TranscriptTab /> },
          { path: "quotes", element: <QuotesTab /> },
          // The codebook lens is what was built as "v2"; it replaced the original
          // on 31 Aug 2026 and took its route, its label and its translations.
          // `/report/codebook-v2` is deliberately NOT kept as an alias: it was
          // dev-gated and never reachable by a researcher, so nothing in the wild
          // holds that URL.
          { path: "codebook", element: <CodebookV2Tab /> },
          { path: "signals", element: <SignalsTab /> },
          // Renamed 20 Sep 2026. Bookmarks and already-exported reports still
          // point at the old path, so it redirects rather than 404s.
          { path: "analysis", element: <Navigate to="/report/signals/" replace /> },
          // Debug lens — test content on a visible grid (dev-gated NavBar link;
          // desktop entry via Diagnostics menu). Route always registered: the
          // page is benign specimen content and lazy-loads only when visited.
          { path: "specimen", element: <SpecimenTab /> },
          // Web half of Diagnostics ▸ Picker Lab (the moderator-identity picker,
          // beside its AppKit twin). Same terms as Specimen: always registered,
          // lazy, reachable only from the Diagnostics menu.
          { path: "picker-specimen", element: <PickerSpecimenTab /> },
          // Every state of a tag in every context, drawn by the shipped components
          // (islands/TagSpecimen.tsx). Same terms as Specimen.
          { path: "tag-specimen", element: <TagSpecimenTab /> },
          // The design system drawn by the shipped components and theme CSS
          // (islands/StyleGuide.tsx; Diagnostics ▸ Style Guide). Same terms as Specimen.
          { path: "style-guide", element: <StyleGuideTab /> },
          // Tune the tentative tag's keyline on the shipped components, retuning the
          // shipped tokens and rules while open (islands/KeylineLab.tsx). Same terms as Specimen.
          { path: "keyline-lab", element: <KeylineLabTab /> },
          // Try tag sidebar designs on the shipped components and fixture counts, the
          // variants' CSS scoped to their columns (islands/TagSidebarLab.tsx). Unlike the
          // specimens, registered only in a Vite dev build (`serve --dev`): a playground for
          // trying things that may be wrong, it never ships, and a production build drops it
          // whole, so its lazy chunk costs the first paint nothing (bundle budget, 30 Nov 2026).
          ...(import.meta.env.DEV ? [{ path: "tag-sidebar-lab", element: <TagSidebarLabTab /> }] : []),
          // Discussion lens — the researcher's guide merged with what was asked
          // (docs/design-discussion-lens-plan.md). Lazy-loaded when visited.
          { path: "discussion", element: <DiscussionTab /> },
          // Screens lens (docs/design-screens.md S5). Always registered, lazy; the nav offers it when
          // the project has screens (islands/screens/availability.ts).
          { path: "screens", element: <ScreensTab /> },
          // The Notebook lens (docs/design-notebook.md). Always registered, lazy; the nav
          // offers it only behind featureFlags.notebook while it is being built.
          { path: "notebook", element: <NotebookTab /> },
          { path: "about", element: <Navigate to="/report/" replace /> },
          // Catch-all: unknown sub-paths redirect to project tab
          { path: "*", element: <Navigate to="/report/" replace /> },
        ],
      },
    ],
  },
];

export const router = isExportMode()
  ? createHashRouter(routes)
  : createBrowserRouter(routes);
