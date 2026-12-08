/**
 * AppLayout — top-level layout for the report SPA.
 *
 * Renders Header, NavBar, Outlet, and Footer.  Installs backward-compat
 * navigation shims on window for vanilla JS modules.  Provides
 * FocusProvider (keyboard focus/selection) and installs global keyboard
 * shortcuts via useKeyboardShortcuts.
 */

import { useCallback, useEffect, useMemo, useRef, useState, lazy, Suspense } from "react";
import { Outlet, useNavigate, useMatch, useLocation } from "react-router-dom";
import { Header } from "../components/Header";
import { NavBar } from "../components/NavBar";
import { Footer } from "../components/Footer";
import { PanelErrorBoundary } from "../components/PanelErrorBoundary";
import { formatTimecode } from "../utils/format";
import { FeedbackModal } from "../components/FeedbackModal";
import { ListIcon, SidebarLayout, sidebarAnimations } from "../components/SidebarLayout";
import { Tooltip } from "../components/Tooltip";
import { DeferredSessionsSidebar } from "../components/DeferredSessionsSidebar";
// By path, not through the `components` barrel — the barrel rides in the
// always-loaded chunk, and this is only reachable from one route.
import { CodebookV2Sidebar } from "../components/CodebookV2Sidebar";
import { SignalsSidebar } from "../components/SignalsSidebar";
import { featureFlags } from "../utils/featureFlags";
import { ActivityChipStack, normaliseAutoCode } from "../components/ActivityChipStack";
import type { ActivityJob } from "../components/ActivityChipStack";
import { AnnounceRegion } from "../components/AnnounceRegion";
import { LensSubtitleSync } from "../components/LensSubtitleSync";
import { UndoSync } from "../components/UndoSync";
import { applyNativeSearchAction, NativeSearchSync } from "../components/NativeSearchSync";
import { PlayerProvider } from "../contexts/PlayerContext";
import { FocusProvider, useFocus } from "../contexts/FocusContext";
import { useActivityJobs, recheckRunsInFlight, removeJob, rehydrateActivityJobs, sameExport, settleJob, watchForCatchUp } from "../contexts/ActivityStore";
import { useKeyboardShortcuts } from "../hooks/useKeyboardShortcuts";
import { useAnchorReporter } from "../hooks/useAnchorReporter";
import { useScrollToAnchor } from "../hooks/useScrollToAnchor";
import { installNavigationShims } from "../shims/navigation";
import { useProjectId } from "../hooks/useProjectId";
import {
  installBridge,
  postRouteChange,
  postReady,
  postProjectAction,
  postFindPasteboardWrite,
  postScreensPasteboardWrite,
  postExportCounts,
  postFocusChange,
  postQuoteActionState,
  postFocusMode,
  postDisplayPrefs,
  postNotebookTypePrefs,
  postSubtitlePrefs,
  postPanelState,
  postTimelineState,
  postQuoteEditsState,
} from "../shims/bridge";
import { toggleFocusMode, useFocusMode } from "../contexts/FocusModeStore";
import { setQuoteEdits, toggleQuoteEdits, useQuoteEdits } from "../contexts/QuoteEditsStore";
import { getDisplayPrefs, setDisplayPref, subscribeDisplayPrefs, normaliseDensity, type Layout } from "../contexts/DisplayPrefsStore";
import { getNotebookType, setNotebookType, subscribeNotebookType } from "../contexts/NotebookTypeStore";
import { useSubtitlePrefs } from "../utils/subtitlePrefs";
import { getPlayerOpen, getPlayerPlaying } from "../contexts/PlayerContext";
import type { CatchUpArmed } from "../utils/api";
import {
  cancelAutoCode,
  cancelClipExtraction,
  cancelScreensExport,
  getAutoCodeStatus,
  getClipExtractionStatus,
  getScreensExportStatus,
} from "../utils/api";
import { revealExportOrSay } from "../utils/revealExport";
import { waitForStoppedRunToSettle } from "../utils/autocodeSettle";
import { beginHandover, followRun, holdForPlayback, serverFinished, whenPlayedOut } from "../contexts/AutoCodePlaybackView";
import { PlaybackScrollKeeper } from "../components/PlaybackScrollKeeper";
import {
  copyQuotesToClipboard,
  saveQuotesSpreadsheet,
  extractVideoClips,
  exportScreens,
} from "../utils/exportActions";
import type { NormalisedJobStatus } from "../components/ActivityChipStack";
import { toggleInspector, useInspectorStore } from "../contexts/InspectorStore";
import { applyTimelineMenuAction, shownLanes, useTranscriptTimeline } from "../contexts/TranscriptTimelineStore";
import { panelFit, shallowEqual, useSidebarSelector, wantedWidth, type SidebarState } from "../contexts/SidebarStore";

// What this layout reads of the sidebar store: the panel fit (which flips at a few widths, not per
// pixel) and the width the wish needs. Selecting these rather than the whole store keeps a window
// drag from re-rendering the report once per step (CDP profile, 4 Nov 2026).
const selectLayoutFit = (s: SidebarState) => {
  const f = panelFit(s);
  return { tocMode: s.tocMode, tocOpen: f.tocOpen, tagsOpen: f.tagsOpen, wanted: wantedWidth(s) };
};
import { useQuoteGroupingView } from "../contexts/QuoteGroupingSlot";
import { QuoteGroupingToggle } from "../islands/QuoteGroupingToggle";
import {
  setDiscussionGuideOpen,
  setPendingGuide,
  toggleDiscussionGuide,
  useDiscussionGuide,
} from "../islands/discussion/guidePanel";
import { setScreensNavOpen, toggleScreensNav, useScreensNav } from "../islands/screens/navPanel";
import { activeTabForPath, navigationLabel } from "../utils/lensPath";
import {
  setSearchQuery,
  clearSearchTokens,
  setViewMode,
  setTagFilter,
  getQuotesSnapshot,
  getVisibleQuotes,
  useQuoteCounts,
  useStarredMap,
  useLastTagName,
  starActionIsUnstar,
} from "../contexts/QuotesContext";
import { EMPTY_TAG_FILTER } from "../utils/filter";
import { toast } from "../utils/toast";
import { announce } from "../utils/announce";
import i18n from "../i18n";
import { resolveBrowserLang } from "../i18n/LocaleStore";
import { isEditing } from "../utils/editing";
import { hostShowsAutoCode, isEmbedded } from "../utils/embedded";
import { isReportPartial, startConditionPolling } from "../contexts/ConditionStore";
import { useLastRun } from "../contexts/LastRunStore";
import { getExportData } from "../utils/exportData";
import { DEFAULT_HEALTH_RESPONSE, type HealthResponse } from "../utils/health";
import { asPhrase } from "../utils/searchMatch";
import { ZOOM_STEP, applyZoom, getZoom } from "../utils/zoom";
import { clearReportRetry } from "../utils/reportRetry";

// ── CSV helpers (shared with Toolbar — duplicated to avoid coupling) ─────

function csvEsc(v: string): string {
  if (v.includes(",") || v.includes('"') || v.includes("\n")) {
    return `"${v.replace(/"/g, '""')}"`;
  }
  return v;
}

function buildCsvString(
  quoteIds: string[] | null,
  store: ReturnType<typeof getQuotesSnapshot>,
): string {
  const header = [
    i18n.t("toolbar.csvTimecode"),
    i18n.t("toolbar.csvQuote"),
    i18n.t("toolbar.csvParticipant"),
    i18n.t("toolbar.csvTopic"),
    i18n.t("toolbar.csvSentiment"),
    i18n.t("toolbar.csvTags"),
  ];
  const quotes = quoteIds
    ? store.quotes.filter((q) => quoteIds.includes(q.dom_id))
    : store.quotes;
  const rows = quotes.map((q) => {
    const text = store.edits[q.dom_id] ?? q.text;
    const tags = (store.tags[q.dom_id] ?? q.tags).map((t) => t.name).join("; ");
    return [
      csvEsc(formatTimecode(q.start_timecode)),
      csvEsc(text),
      csvEsc(q.speaker_name),
      csvEsc(q.topic_label),
      csvEsc(q.sentiment ?? ""),
      csvEsc(tags),
    ].join(",");
  });
  return [header.join(","), ...rows].join("\n");
}

// Behind featureFlags.figjamExport, so it is fetched only when the flag is on —
// and then after first paint, not with it.
const FigJamExportPanel = lazy(() =>
  import("../components/FigJamExportPanel").then((m) => ({ default: m.FigJamExportPanel })),
);
// Opened from a menu, never shown on arrival, so they load after first paint
// rather than with it: together ~8 kB gzip of the first-paint budget (24 Oct 2026).
// Lazy like Miro, FigJam and Settings: it mounts closed with the layout and
// loads just after first paint, which keeps it out of the first-paint budget.
// Export Notebook… / Save Notebook As, from the Mac's native Export popover
// (design-notebook.md §12.3, §13): the same dialog the web menu opens.
const NotebookMenuState = lazy(() =>
  import("../islands/notebook/NotebookToggle").then((m) => ({ default: m.NotebookMenuState })),
);
const NotebookExportDialog = lazy(() =>
  import("../islands/notebook/NotebookExportDialog").then((m) => ({ default: m.NotebookExportDialog })),
);
const ExportDialog = lazy(() =>
  import("../components/ExportDialog").then((m) => ({ default: m.ExportDialog })),
);
const MiroExportPanel = lazy(() =>
  import("../components/MiroExportPanel").then((m) => ({ default: m.MiroExportPanel })),
);
const SettingsModal = lazy(() =>
  import("../components/SettingsModal").then((m) => ({ default: m.SettingsModal })),
);
/** Dev-only playground — lazy-loaded so it's tree-shaken in production. */
const ResponsivePlayground = lazy(
  () =>
    import("../components/ResponsivePlayground").then((m) => ({
      default: m.ResponsivePlayground,
    })),
);
const PlaygroundHUD = lazy(
  () =>
    import("../components/PlaygroundHUD").then((m) => ({
      default: m.PlaygroundHUD,
    })),
);

/** Check if we're in dev mode (set by _build_dev_html in app.py). */
const IS_DEV =
  (window as unknown as Record<string, unknown>).__BRISTLENOSE_DEV__ === true ||
  location.port === "5173";

// Help is browser-based docs now — the in-app Help modal is retired. Open in a
// NAMED tab so repeated ? presses reuse one tab instead of spawning a pile.
const DOCS_URL = "https://bristlenose.app/docs/";
const SHORTCUTS_DOCS_URL = "https://bristlenose.app/docs/keyboard-shortcuts.html";
function openDocs(url: string): void {
  window.open(url, "bristlenose-docs");
}

/**
 * Inner component that uses hooks requiring PlayerProvider + FocusProvider.
 */
function AppShell() {
  const [feedbackOpen, setFeedbackOpen] = useState(false);
  const [exportOpen, setExportOpen] = useState(false);
  const [exportAnonymise, setExportAnonymise] = useState(false);
  const [notebookExport, setNotebookExport] = useState<{
    format: "html" | "md" | "docx";
    anonymise: boolean;
  } | null>(null);
  const [miroOpen, setMiroOpen] = useState(false);
  const [figjamOpen, setFigjamOpen] = useState(false);
  const projectId = useProjectId();
  const isEmbeddedDesktop = useCallback(
    () => Boolean((window as unknown as { __BRISTLENOSE_EMBEDDED__?: boolean }).__BRISTLENOSE_EMBEDDED__),
    [],
  );
  const triggerReportDownload = useCallback(
    (anonymise: boolean) => {
      // Bake the researcher's current UI language into the export so the
      // offline report reads in the language they wrote it in — not the
      // recipient's browser language (there's no server on file:// to inject it).
      // Normalise via resolveBrowserLang: i18n.language can be a raw region tag
      // (en-US / en-GB) that isSupportedLocale rejects, which would silently drop
      // the bake and fall back to the recipient's browser — the exact bug this fixes.
      const params = new URLSearchParams();
      if (anonymise) params.set("anonymise", "true");
      params.set("locale", resolveBrowserLang(i18n.language) ?? "en");
      const a = document.createElement("a");
      a.href = `/api/projects/${projectId}/export?${params.toString()}`;
      a.download = "";
      document.body.appendChild(a);
      a.click();
      document.body.removeChild(a);
    },
    [projectId],
  );
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [health, setHealth] = useState<HealthResponse>(DEFAULT_HEALTH_RESPONSE);
  const openFeedback = useCallback(() => setFeedbackOpen(true), []);
  const closeFeedback = useCallback(() => setFeedbackOpen(false), []);
  const toggleSettings = useCallback(() => {
    if (isEmbedded()) {
      postProjectAction("open-settings");
      return;
    }
    setSettingsOpen((prev) => !prev);
  }, []);
  const _isQuotes = useMatch("/report/quotes");
  const _isQuotesSlash = useMatch("/report/quotes/");
  const _isSessions = useMatch("/report/sessions");
  const _isSessionsSlash = useMatch("/report/sessions/");
  const isTranscript = useMatch("/report/sessions/:sessionId");
  const _isCodebook = useMatch("/report/codebook");
  const _isCodebookSlash = useMatch("/report/codebook/");
  // `useMatch` is exact, so these do NOT also match `/report/codebook` — the
  // prefix trap that bit `Tab.from(path:)` on the Swift side does not arise.
  const _isSignals = useMatch("/report/signals");
  const _isSignalsSlash = useMatch("/report/signals/");
  const isQuotes = _isQuotes || _isQuotesSlash;
  const isSessions = _isSessions || _isSessionsSlash;
  const isCodebook = _isCodebook || _isCodebookSlash;
  const isSignals = _isSignals || _isSignalsSlash;
  const _isDiscussion = useMatch("/report/discussion");
  const _isDiscussionSlash = useMatch("/report/discussion/");
  // The Discussion lens's guide is its own left panel with its own remembered
  // setting (islands/discussion/guidePanel.ts); the toggle, Hide/Show All and
  // the Mac's panel state reach it here instead of the shared store.
  const isDiscussion = !!(_isDiscussion || _isDiscussionSlash);
  const discussionGuide = useDiscussionGuide();
  // The Screens lens's navigator is wired the same way (islands/screens/navPanel.ts).
  const _isScreens = useMatch("/report/screens");
  const _isScreensSlash = useMatch("/report/screens/");
  const isScreens = !!(_isScreens || _isScreensSlash);
  const screensNav = useScreensNav();
  const quoteGrouping = useQuoteGroupingView();
  const isSessionsRoute = !!(isSessions || isTranscript);
  // Embedded (macOS) removes the Sessions lens's left panel — the native
  // session-switcher popover replaces it (design-sessions-popover-navigation.md).
  // ONLY Sessions: the Quotes TOC, codebook and signals panels keep their
  // panels on both platforms. Gate `showSidebar` (→ SidebarLayout `active`),
  // NOT just the leftPanel prop — `{leftPanel ?? <TocSidebar/>}` means a bare
  // undefined would render the *Quotes* contents panel on the Sessions lens.
  const embeddedSessionsPanelRemoved = isEmbedded() && isSessionsRoute;
  const showSidebar = !!(
    (isQuotes || isSessionsRoute || isCodebook || isSignals) &&
    !embeddedSessionsPanelRemoved
  );
  const toggleExport = useCallback(() => setExportOpen((prev) => !prev), []);
  const toggleMiro = useCallback(() => setMiroOpen((prev) => !prev), []);
  const toggleFigJam = useCallback(() => setFigjamOpen((prev) => !prev), []);
  const navigate = useNavigate();
  const activityJobs = useActivityJobs();

  // ── Embedded mode: hooks must be called before effects that use them ──
  const embedded = isEmbedded();
  const location = useLocation();
  const { focusedId, selectedIds } = useFocus();

  // Refs for bridge getState() — reads must be live, not stale closures.
  const focusedIdBridgeRef = useRef(focusedId);
  focusedIdBridgeRef.current = focusedId;
  const selectedIdsBridgeRef = useRef(selectedIds);
  selectedIdsBridgeRef.current = selectedIds;
  const locationBridgeRef = useRef(location);
  locationBridgeRef.current = location;

  // Live export scope counts → native popover (All / Selected / Starred).
  // useQuoteCounts() returns a stable {total,starred} ref unless those change,
  // so the shell doesn't re-render on unrelated store mutations (tag/edit/search).
  const { total: totalQuoteCount, starred: starredQuoteCount } = useQuoteCounts();
  const selectedQuoteCount = selectedIds.size;
  useEffect(() => {
    if (!embedded) return;
    postExportCounts(totalQuoteCount, selectedQuoteCount, starredQuoteCount);
  }, [embedded, totalQuoteCount, selectedQuoteCount, starredQuoteCount]);

  // The project's condition: the refresh key while a run imports data, and which
  // lenses can be selected (nav here, the lens rail on the Mac). One poller for
  // every lens, so it lives in the shell, not in each tab.
  useEffect(() => {
    startConditionPolling(projectId);
  }, [projectId]);

  // The chips of jobs still running on the server, which a reload dropped (R14).
  useEffect(() => {
    void rehydrateActivityJobs(projectId);
  }, [projectId]);

  // And a run that starts after the page loaded, which this page did not start (the house default
  // after a pipeline run, another window): the runs in flight are read again every 12 s, and when
  // the report's data moves.
  const { refreshKey } = useLastRun();
  useEffect(() => {
    if (refreshKey) recheckRunsInFlight();
    const t = setInterval(recheckRunsInFlight, 12_000);
    return () => clearInterval(t);
  }, [refreshKey]);

  // Every AutoCode run (and catch-up) with a chip still running lands its tags live on this page
  // (contexts/AutoCodePlayback.ts, loaded only then; docs/design-autocode-landing-plan.md Phase 4). A page opened or
  // reloaded mid-run starts from what is saved, unflashed. Nothing in an exported report.
  useEffect(() => {
    for (const [id, j] of activityJobs) {
      if ((j.type === "autocode" || j.type === "catchup") && !j.outcome && j.frameworkId) {
        followRun(j.frameworkId, j.type === "catchup" ? "catchup" : "first", id);
      }
    }
  }, [activityJobs]);

  // An unhide that hands a quote to a codebook starts a pass the server runs by itself a few seconds
  // on; the chip for it is found, not given, so its tags appear without a reload.
  useEffect(() => {
    const onArmed = (e: Event) => watchForCatchUp((e as CustomEvent<CatchUpArmed[]>).detail ?? []);
    window.addEventListener("bn:catch-up-armed", onArmed);
    return () => window.removeEventListener("bn:catch-up-armed", onArmed);
  }, []);

  // Push the focused quote to native so the Quotes menu's focus-gated items
  // (Add Tag, Reveal in Transcript) enable exactly when a quote is focused —
  // the native `focusedQuoteId` has no other writer, so without this it stays
  // nil and those items are permanently dimmed. Fires only when focus changes.
  useEffect(() => {
    if (!embedded) return;
    postFocusChange(focusedId);
  }, [embedded, focusedId]);

  // Mirror Focus Mode to the native View menu's checkmark. Keyed on the state,
  // so it also fires on mount — which is the re-sync after a project switch or
  // the post-run reload, both of which reset Focus to off without telling the
  // menu. See postFocusMode's doc comment.
  const focusModeActive = useFocusMode();
  useEffect(() => {
    if (!embedded) return;
    postFocusMode(focusModeActive);
  }, [embedded, focusModeActive]);

  // Mirror the Display preferences to the native Display popover: once on mount
  // (the re-sync after a project switch) and on every change.
  // Subscribed outside React so a change posts without re-rendering the whole lens.
  useEffect(() => {
    if (!embedded) return;
    const post = () => postDisplayPrefs(getDisplayPrefs());
    post();
    return subscribeDisplayPrefs(post);
  }, [embedded]);

  // The Notebook's Font and Text Size, mirrored the same way to the Format
  // menu's ticks and the toolbar popover (design-notebook-type-menu.md).
  useEffect(() => {
    if (!embedded) return;
    const post = () => postNotebookTypePrefs(getNotebookType());
    post();
    return subscribeNotebookType(post);
  }, [embedded]);

  // Mirror the subtitle preferences to the native menus' checkmarks. Keyed on
  // the values, so it also fires on mount — the re-sync after a project switch.
  const subtitlePrefs = useSubtitlePrefs();
  useEffect(() => {
    if (!embedded) return;
    postSubtitlePrefs(subtitlePrefs.playerSubtitles, subtitlePrefs.burnSubtitles);
  }, [embedded, subtitlePrefs.playerSubtitles, subtitlePrefs.burnSubtitles]);

  // Derived state for the native Quotes menu's adaptive labels. The Star
  // command targets the selection (or the focused quote); it *unstars* when
  // that target set is already all-starred — the same intent the click/`s`-key
  // path uses. Swift can't derive this (it has no per-quote starred map), so
  // the SPA computes it and pushes it. Keyed on the derived value, not counts:
  // swapping a starred selection for an unstarred one keeps the count but flips
  // the intent, which the export-counts channel would miss.
  const starredMap = useStarredMap();
  const lastTagName = useLastTagName();
  const starIsUnstar = useMemo(
    () => starActionIsUnstar(selectedIds, focusedId, starredMap),
    [selectedIds, focusedId, starredMap],
  );
  useEffect(() => {
    if (!embedded) return;
    postQuoteActionState(starIsUnstar, lastTagName);
  }, [embedded, starIsUnstar, lastTagName]);

  // Mirror the report's own panels to native so the View menu's three panel
  // rows can swap Hide↔Show. Swift owns no part of this state and can't derive
  // it, so without the mirror those rows read one-directional ("Show Tags"
  // while the tag sidebar is open). Keyed on the three booleans, not the store
  // objects: a width drag, a tag-eye toggle, or a solo-tag entry mutates
  // SidebarStore without changing what the menu says.
  const { tocMode, tocOpen, tagsOpen, wanted } = useSidebarSelector(selectLayoutFit, shallowEqual);
  // The mirror carries what is SHOWING (the wish fitted to the width — a
  // panel the cascade has auto-closed must read "Show …", or the row is a dead
  // click), plus the width the WISH needs, which native declares on the
  // detail column so the projects sidebar collapses before the panels do.
  const minWidth = isDiscussion ? discussionGuide.wanted : isScreens ? screensNav.wanted : wanted;
  const { open: inspectorOpen } = useInspectorStore();
  // "overlay" is the transient hover-peek, and it can't occur embedded (the
  // rails that trigger it are hidden) — but it is open when it does, so treat
  // any non-closed mode as open rather than testing for "push".
  // On the embedded Sessions lens there IS no left panel (native popover
  // instead), so the store flag must not reach `panel-state` — otherwise the
  // View menu confidently offers "Hide Sessions" for a panel not on screen.
  const leftPanelOpen = isDiscussion
    ? discussionGuide.shown
    : isScreens
    ? screensNav.shown
    : (tocMode === "overlay" || tocOpen) && !embeddedSessionsPanelRemoved;
  useEffect(() => {
    if (!embedded) return;
    postPanelState(leftPanelOpen, tagsOpen, inspectorOpen, minWidth);
  }, [embedded, leftPanelOpen, tagsOpen, inspectorOpen, minWidth]);

  // The transcript's sticky slot, for View ▸ Show / Hide Session Timeline and Timeline Detail ▸.
  const transcriptTimeline = useTranscriptTimeline();
  useEffect(() => {
    if (!embedded) return;
    // The detail drawn (the reader's choice, down to what this session has) and the most it can draw.
    postTimelineState(transcriptTimeline.available, transcriptTimeline.on, shownLanes(transcriptTimeline),
      transcriptTimeline.most);
  }, [embedded, transcriptTimeline.available, transcriptTimeline.on, transcriptTimeline.lanes, transcriptTimeline.most]);

  // View ▸ Show / Hide Quote Edits (QuoteEditsStore). Live only on a transcript, and cleared on
  // leaving it, so the root class and the menu's tick never outlive the page they describe.
  // Posted from an effect keyed on the state, so it also fires on mount (the re-sync after a
  // reload or a project switch).
  const quoteEditsOn = useQuoteEdits();
  const onTranscript = !!isTranscript;
  const onTranscriptRef = useRef(onTranscript);
  onTranscriptRef.current = onTranscript;
  useEffect(() => {
    if (!onTranscript) setQuoteEdits(false);
  }, [onTranscript]);
  useEffect(() => {
    if (!embedded) return;
    // `on` is only ever reported with `available`: on leaving the transcript the clear above lands a
    // render later, and the Mac must not see "unavailable, on" in between.
    postQuoteEditsState(onTranscript, onTranscript && quoteEditsOn);
  }, [embedded, onTranscript, quoteEditsOn]);

  // The report mounted, so a crash pane's Retry worked: the next crash is a
  // first crash again and offers Retry (`utils/reportRetry.ts`). A turn later,
  // and cancelled on unmount, so a layout that throws in render or in any of
  // its effects keeps the mark.
  useEffect(() => {
    const id = setTimeout(clearReportRetry, 0);
    return () => clearTimeout(id);
  }, []);

  useEffect(() => {
    const exportData = getExportData();
    if (exportData) {
      setHealth(exportData.health);
      if (embedded) postReady();
      return;
    }
    fetch("/api/health")
      .then((r) => (r.ok ? r.json() : null))
      .then((data) => {
        if (!data?.version) return;
        setHealth(data as HealthResponse);
        if (embedded) postReady();
      })
      .catch(() => {});
  }, [embedded]);

  // ? opens the keyboard-shortcuts docs page (in the shared named tab).
  const openShortcutsDocs = useCallback(() => openDocs(SHORTCUTS_DOCS_URL), []);

  useKeyboardShortcuts({
    helpModalOpen: false,
    onToggleHelp: openShortcutsDocs,
    settingsModalOpen: settingsOpen,
    onToggleSettings: toggleSettings,
  });

  // Install bridge namespace (once).
  useEffect(() => {
    if (!embedded) return;
    installBridge({
      getActiveTab: () => activeTabForPath(locationBridgeRef.current.pathname),
      getFocusedQuoteId: () => focusedIdBridgeRef.current,
      getSelectedIds: () => Array.from(selectedIdsBridgeRef.current),
      getIsEditing: () => isEditing(),
      getHasPlayer: getPlayerOpen,
      getPlayerPlaying: getPlayerPlaying,
    });
  }, [embedded]);

  // Post route changes to native for tab highlight sync.
  useEffect(() => {
    if (!embedded) return;
    postRouteChange(location.pathname);
  }, [embedded, location.pathname]);

  // Report where the reader is within the lens, so reopening the project lands
  // there rather than at the top. Lives here, not in the TOC sidebar, because
  // the TOC is only mounted when its panel is open — and a position is worth
  // remembering whether or not the reader has that panel showing.
  useAnchorReporter(location.pathname, embedded);

  // Announce tab navigation to screen readers.
  const isFirstRender = useRef(true);
  useEffect(() => {
    // Skip the initial mount — only announce user-initiated navigations.
    if (isFirstRender.current) {
      isFirstRender.current = false;
      return;
    }
    const label = navigationLabel(location.pathname);
    announce(i18n.t("announce.navigatedTo", { label }));
  }, [location.pathname]);

  // Handle menu actions from native toolbar/menu (embedded mode).
  useEffect(() => {
    if (!embedded) return;
    const focusSearchInput = () => {
      const input = document.querySelector<HTMLInputElement>(".search-input");
      if (input) {
        const container = input.closest(".search-container");
        if (container && !container.classList.contains("expanded")) {
          container.classList.add("expanded");
        }
        input.focus();
        input.select();
      }
    };

    const onDiscussion = () => locationBridgeRef.current.pathname.startsWith("/report/discussion");
    const onScreens = () => locationBridgeRef.current.pathname.startsWith("/report/screens");
    const handler = (e: Event) => {
      const { action, payload } = (e as CustomEvent).detail;
      // The native search field's menu and tokens (docs/design-search.md §7).
      if (applyNativeSearchAction(action, payload)) return;
      switch (action) {
        case "toggleLeftPanel":
          if (onDiscussion()) toggleDiscussionGuide();
          else if (onScreens()) toggleScreensNav();
          else sidebarAnimations.toggleToc();
          break;
        case "toggleRightPanel":
          sidebarAnimations.toggleTags();
          break;
        // Explicit, not a toggle: native decides the direction because it also
        // owns the projects column. A toggle here would disagree with it
        // whenever the column and the web panels were in different states.
        case "hideAllSidebars":
          if (onDiscussion()) setDiscussionGuideOpen(false);
          else if (onScreens()) setScreensNavOpen(false);
          else sidebarAnimations.hideAll();
          break;
        case "showAllSidebars":
          if (onDiscussion()) setDiscussionGuideOpen(true);
          else if (onScreens()) setScreensNavOpen(true);
          else sidebarAnimations.showAll();
          break;
        case "discussionGuidePending":
          setPendingGuide(typeof payload?.file === "string" ? payload.file : null);
          break;
        case "toggleInspectorPanel":
          toggleInspector();
          break;
        case "toggleSessionTimeline":
        case "setSessionTimelineLanes":
          applyTimelineMenuAction(action, payload);
          break;
        case "setSearchQuery": {
          // Native macOS search field → store (live as the user types). In
          // embedded mode the native field is the sole search input; the web
          // SearchBox isn't rendered, so this drives filtering directly.
          const text = (payload as { text?: string } | undefined)?.text ?? "";
          setSearchQuery(text);
          break;
        }
        case "useSelectionForFind": {
          const sel = window.getSelection()?.toString().trim() ?? "";
          if (sel) {
            // Quoted, so the selection is found as exact text even when it
            // starts mid-word; a bare query would need every word to start one.
            setSearchQuery(asPhrase(sel));
            postFindPasteboardWrite(sel);
          }
          focusSearchInput();
          break;
        }
        case "findNext":
        case "findPrevious": {
          // The system find pasteboard holds raw text, as ⌘E wrote it.
          const text = (payload as { text?: string } | undefined)?.text ?? "";
          if (text) setSearchQuery(asPhrase(text));
          focusSearchInput();
          break;
        }
        case "jumpToSelection":
          // Native WKWebView handles scroll-to-selection; no-op on web side.
          break;

        // ── Tier 2: export, filter, help, zoom, dark mode ──────────────
        case "exportReport": {
          // The native menu reaches here too: no partial report while a first
          // analysis is still delivering (the server refuses it as well).
          if (isReportPartial()) break;
          // Global Anonymise toggle (macOS menu) rides the payload; the web
          // dropdown sends no payload and surfaces anonymise via the modal.
          const anon = (payload as { anonymise?: boolean } | undefined)?.anonymise ?? false;
          if (isEmbeddedDesktop()) {
            triggerReportDownload(anon);
          } else {
            setExportAnonymise(anon);
            setExportOpen(true);
          }
          break;
        }
        case "exportNotebook": {
          // The Mac's native Export popover on the Notebook lens: names were chosen
          // there, first (owner, 3 Dec 2026), and ride the payload with the format.
          const p = (payload ?? {}) as { anonymise?: boolean; format?: string };
          const format = p.format === "md" || p.format === "docx" ? p.format : "html";
          setNotebookExport({ format, anonymise: p.anonymise ?? false });
          break;
        }
        case "sendToMiro":
          // Modal action, like exportReport — opens the Miro export panel.
          // Dispatched by the macOS native menu for parity with the web dropdown.
          setMiroOpen(true);
          break;
        case "copyAsCSV": {
          const snap2 = getQuotesSnapshot();
          const focused = focusedIdBridgeRef.current;
          const selected = selectedIdsBridgeRef.current;
          const ids = selected.size > 0 ? Array.from(selected) : focused ? [focused] : null;
          if (!ids || ids.length === 0) {
            toast(i18n.t("toolbar.noQuotesSelected"), undefined, "info");
            break;
          }
          const csv2 = buildCsvString(ids, snap2);
          navigator.clipboard
            .writeText(csv2)
            .then(() => toast(i18n.t("toolbar.csvCopied", { count: ids.length })))
            .catch(() => toast(i18n.t("toolbar.csvFailed"), undefined, "error"));
          break;
        }
        // ── Canonical quote-export actions (shared with the SPA dropdown via
        //    utils/exportActions, so the macOS native menu and web behave
        //    identically). Selection → focused → all quotes. ──────────────
        case "copyQuotes": {
          const snap = getQuotesSnapshot();
          const p = payload as
            | { anonymise?: boolean; scope?: "all" | "selected" | "starred" }
            | undefined;
          const anon = p?.anonymise ?? false;
          // Scopes operate within the *visible* set ("all" = quotes on screen,
          // excluding hidden/filtered). "selected" uses the live selection;
          // "starred" = visible & starred. Default (no scope) = all visible.
          const visible = getVisibleQuotes(snap);
          let ids: string[];
          if (p?.scope === "selected") ids = Array.from(selectedIdsBridgeRef.current);
          else if (p?.scope === "starred")
            ids = visible.filter((q) => snap.starred[q.dom_id]).map((q) => q.dom_id);
          else ids = visible.map((q) => q.dom_id);
          void copyQuotesToClipboard(snap, ids, i18n.t, anon);
          break;
        }
        // The card menu's Copy Quote: the right-clicked card, or the selection it sits in.
        case "copyQuote": {
          const domId = (payload as { domId?: string } | undefined)?.domId;
          if (!domId) break;
          const sel = selectedIdsBridgeRef.current;
          const ids = sel.has(domId) ? Array.from(sel) : [domId];
          void copyQuotesToClipboard(getQuotesSnapshot(), ids, i18n.t, false);
          break;
        }
        case "saveSpreadsheet": {
          // Spreadsheet exports everything on screen (all visible quotes), not
          // the current selection — the rich sheet is the full-dataset export.
          const snap = getQuotesSnapshot();
          const p = payload as { anonymise?: boolean; format?: "csv" | "xlsx" } | undefined;
          const anon = p?.anonymise ?? false;
          const format = p?.format === "csv" ? "csv" : "xlsx";
          const ids = getVisibleQuotes(snap).map((q) => q.dom_id);
          saveQuotesSpreadsheet(projectId, ids, i18n.t, anon, format);
          break;
        }
        case "extractClips": {
          // Native menu has no clip scope submenu yet — pass null for the
          // legacy union. When the native submenu lands it will carry a scope
          // like copyQuotes above and hand over an explicit id set here.
          const anon = (payload as { anonymise?: boolean } | undefined)?.anonymise ?? false;
          void extractVideoClips(null, i18n.t, anon);
          break;
        }
        case "exportScreens":
          void exportScreens(i18n.t);
          break;
        case "copyScreens":
          // The folder first, then its files on the clipboard when the chip finishes.
          void exportScreens(i18n.t, true);
          break;
        case "screensCopied": {
          // The shell's word that the files are on the clipboard: only now is it said.
          const n = (payload as { count?: number } | undefined)?.count ?? 0;
          toast(i18n.t("export.screens.copiedBody", { count: n }), 6000, undefined, {
            title: i18n.t("export.screens.copiedTitle", { count: n }),
          });
          break;
        }
        case "screensCopyFailed":
          toast(i18n.t("export.screens.copyFailed"), undefined, "error");
          break;
        case "allQuotes":
          // Explicit "All Quotes" command — full reset (search + tokens + tags + mode).
          setSearchQuery("");
          clearSearchTokens();
          setTagFilter(EMPTY_TAG_FILTER);
          setViewMode("all");
          break;
        case "showAllQuotes":
          // Star toggle off — view mode only, preserves a typed search query
          // (star and search are orthogonal filters that compose).
          setViewMode("all");
          break;
        case "starredQuotesOnly":
          setViewMode("starred");
          break;
        // showHelp / showKeyboardShortcuts / showAcknowledgements / showReleaseNotes
        // / openBlog / find are handled natively now — the Help menu opens external
        // docs directly, and ⌘F focuses the native search capsule. No SPA case
        // needed. The browser SPA reaches docs via the ? key / footer Help, and has
        // its own SearchBox (which is why `find` could never work here: `Toolbar`
        // returns null in embedded mode, so `.search-input` is not in the document).
        case "sendFeedback":
          setFeedbackOpen(true);
          break;
        case "focusMode":
          // Report-wide view state — no FocusContext/QuotesContext closure
          // needed, so AppLayout is the right listener per the menu-action
          // cookbook in desktop/CLAUDE.md. Native mirrors the result back via
          // the `focus-mode` bridge post below.
          toggleFocusMode();
          break;
        case "quoteEdits":
          // A stray dispatch off the transcript must not set the root class: the menu
          // dims the row there, but the ref is the web side's own check.
          if (onTranscriptRef.current) toggleQuoteEdits();
          break;
        // The native Display popover: it sends a choice, the store validates it
        // (an unknown value is ignored), saves it and mirrors it back above.
        case "setDisplayLayout":
          setDisplayPref("layout", (payload as { value?: string } | undefined)?.value as Layout);
          break;
        case "setDisplayDensity": {
          // 0 to 1 (a number, or a numeric string); anything else is ignored.
          const d = normaliseDensity((payload as { value?: unknown } | undefined)?.value);
          if (d !== null) setDisplayPref("density", d);
          break;
        }
        case "setDisplayBreaks": {
          const v = (payload as { value?: string } | undefined)?.value;
          if (v === "on" || v === "off") setDisplayPref("breaks", v);
          break;
        }
        // The Notebook's Format ▸ Font / Text Size and its toolbar popover; the
        // store ignores a value it does not know.
        case "setNotebookFont":
          setNotebookType("font", (payload as { value?: unknown } | undefined)?.value);
          break;
        case "setNotebookSize":
          setNotebookType("size", (payload as { value?: unknown } | undefined)?.value);
          break;
        case "zoomIn":
          applyZoom(getZoom() + ZOOM_STEP);
          break;
        case "zoomOut":
          applyZoom(getZoom() - ZOOM_STEP);
          break;
        case "actualSize":
          applyZoom(1);
          break;

        // ── Codebook operations ─────────────────────────────────────────
        // DELETED 12 Sep 2026. Five cases lived here dispatching
        // `bn:codebook-browse` / `-create-group` / `-create-code` / `-remove`.
        // Every one of those CustomEvents lost its listener when `baa1aa0e`
        // deleted `CodebookPanel`, so they resolved cleanly into nothing —
        // which is invisible, because a CustomEvent with no listener is not an
        // error. `importFramework` and `removeFramework` additionally lost
        // their PRODUCER when the Codes menu was rebuilt.
        //
        // The live handlers are in `islands/CodebookV2.tsx`, which owns the
        // `authoring` closures they need. Leaving these here made
        // `browseCodebooks`, `createCodeGroup` and `createCode` double-handled
        // — harmless only because the second path was dead, and a loaded gun
        // for whoever wires `bn:codebook-create-group` next and gets two
        // groups per menu pick.
        case "openSpecimen":
          // Debug lens (Diagnostics menu, DEBUG harness) — the specimen page
          // has no native sidebar row, so the menu navigates the SPA directly.
          navigate("/report/specimen");
          break;
        case "openStyleGuide":
          // Diagnostics ▸ Style Guide — the design system drawn by the shipped
          // components (islands/StyleGuide.tsx); no sidebar row, like the above.
          navigate("/report/style-guide");
          break;
      }
    };
    window.addEventListener("bn:menu-action", handler);
    return () => window.removeEventListener("bn:menu-action", handler);
  }, [embedded, navigate]);

  const mac = hostShowsAutoCode();
  const chipJobs: ActivityJob[] = useMemo(
    () =>
      Array.from(activityJobs.entries()).map(([id, j]) => {
        if (j.type === "clips") {
          return {
            id,
            label: i18n.t("export.clips.progress", { progress: 0, total: j.total ?? 0 }),
            completedLabel: i18n.t("export.clips.done", { count: j.total ?? 0 }),
            frameworkId: "",
            onComplete: () => {
              // no-op — reveal is the action
            },
            onAction: () => {
              // In the app through the native bridge; the sandboxed sidecar cannot (R72).
              void revealExportOrSay("clips");
            },
            actionLabel: i18n.t("export.clips.reveal"),
            onCancel: () => {
              // Only this chip's export (RE#38): the server refuses a cancel naming another,
              // which means a newer export replaced this one, so its chip goes.
              cancelClipExtraction(j.jobId).catch((err: { status?: number }) => {
                if (err?.status === 409) removeJob(id);
                else console.error("Cancel clip extraction failed:", err);
              });
            },
            outcome: j.outcome,
            pollFn: async (): Promise<NormalisedJobStatus> => {
              const s = await getClipExtractionStatus();
              // The server holds one clip export; a newer one than this chip's has replaced it,
              // and its chip is in the window that started it (RE#38).
              if (!sameExport(j.jobId, s.job_id)) {
                console.info(`Activity: clip export ${j.jobId} was replaced by ${s.job_id}; its chip goes`);
                removeJob(id);
                throw new Error("replaced by a newer clip export");
              }
              // The server holds the job before the export's start returns, so "idle" means it
              // has forgotten it (it restarted): the export ended, it is not still running (R13).
              const status = s.status === "idle" ? "failed" : s.status;
              return {
                status: status as "running" | "completed" | "failed" | "cancelled",
                progressLabel: status === "running" ? `${s.progress}/${s.total}` : null,
                durationLabel: null,
                errorMessage: status === "failed" ? i18n.t("export.clips.failed") : null,
                // A clip is produced or it is not; but a subtitled copy can
                // fail beside a clip that worked, and "Done" would hide it.
                partialMessage:
                  status === "completed" && (s.burn_attempted ?? 0) > (s.burned_count ?? 0)
                    ? i18n.t("export.clips.burnPartial", {
                        burned: s.burned_count ?? 0,
                        attempted: s.burn_attempted ?? 0,
                      })
                    : null,
              };
            },
          };
        }
        if (j.type === "screens") {
          const copy = !!j.copyWhenDone;
          return {
            id,
            label: i18n.t(copy ? "export.screens.copying" : "export.screens.progress", {
              progress: 0,
              total: j.total ?? 0,
            }),
            // "Copied" is said by the shell once the clipboard really holds the files
            // (`screensCopied`), never here, where the copy has not happened yet.
            completedLabel: i18n.t("export.screens.done", { count: j.total ?? 0 }),
            frameworkId: "",
            onComplete: (outcome) => {
              // Only a finished export is copied: not a cancelled or failed one, and not one whose
              // status could not be read (the lost state), whose real ending comes later.
              if (!copy || outcome.status !== "completed") return;
              return getScreensExportStatus()
                .then((s) => {
                  // Only the export this window asked to copy, never a newer one (RE#38).
                  if (!sameExport(j.jobId, s.job_id)) {
                    toast(i18n.t("export.screens.copyFailed"), undefined, "error");
                    return;
                  }
                  if (s.status === "completed" && s.output_dir && s.files.length > 0) {
                    postScreensPasteboardWrite(s.output_dir, s.files);
                  } else if (s.status === "completed") {
                    toast(i18n.t("export.screens.copyFailed"), undefined, "error");
                  }
                })
                .catch((err) => {
                  console.error("Copy screens failed:", err);
                  toast(i18n.t("export.screens.copyFailed"), undefined, "error");
                });
            },
            onAction: () => {
              void revealExportOrSay("screens");
            },
            actionLabel: i18n.t("export.screens.reveal"),
            onCancel: () => {
              // As for clips: only this chip's export, and a refusal means it was replaced.
              cancelScreensExport(j.jobId).catch((err: { status?: number }) => {
                if (err?.status === 409) removeJob(id);
                else console.error("Cancel screens export failed:", err);
              });
            },
            outcome: j.outcome,
            pollFn: async (): Promise<NormalisedJobStatus> => {
              const s = await getScreensExportStatus();
              // As for clips: a newer export has replaced this chip's (RE#38).
              if (!sameExport(j.jobId, s.job_id)) {
                console.info(`Activity: screens export ${j.jobId} was replaced by ${s.job_id}; its chip goes`);
                removeJob(id);
                throw new Error("replaced by a newer screens export");
              }
              // As for clips: the server holds the job before the export's start returns, so "idle",
              // even on the first read, means it has forgotten it (it restarted) (R13).
              const status = s.status === "idle" ? "failed" : s.status;
              return {
                status,
                progressLabel: status === "running" ? `${s.progress}/${s.total}` : null,
                durationLabel: null,
                errorMessage: status === "failed" ? i18n.t("export.screens.failed") : null,
                partialMessage:
                  status === "completed" && s.skipped_count > 0
                    ? i18n.t("export.screens.partial", { written: s.completed_count, total: s.total })
                    : null,
              };
            },
          };
        }
        if (j.type === "catchup") {
          // On-enable catch-up delta. Numberless by design: the AutoCodeJob's
          // counts are cumulative, not the delta being coded, so showing them would
          // mislead (§4a). Spinner → ✓, then refresh so the new tags appear.
          return {
            id,
            // "Remaining", not "new": the catch-up also codes the sessions whose
            // batches failed the first time (#53).
            label: i18n.t("autocode.chip.recoding"),
            completedLabel: i18n.t("autocode.chip.recoded"),
            frameworkId: j.frameworkId,
            outcome: j.outcome,
            // On a Mac whose sidebar shows AutoCode, drawn only when the pass ends badly: the
            // sidebar has no ended line for a catch-up, and a failed run is never silent.
            hidden: mac ? (s) => s?.status !== "failed" && s?.status !== "partial" : undefined,
            onComplete: async () => {
              // After the pass's last tag has landed (D20), the one reload of the run.
              await whenPlayedOut(j.frameworkId, id);
              beginHandover(j.frameworkId, id);
              window.dispatchEvent(new Event("codebook-changed"));
              document.dispatchEvent(new CustomEvent("bn:tags-changed"));
            },
            pollFn: async (): Promise<NormalisedJobStatus> => {
              // The shared normaliser, not a third local copy: this one still
              // interpolated raw `error_message` (the leak e2cb193d fixed in the
              // other two call sites) and would have needed its own partial
              // branch to avoid reintroducing the shortfall bug one file over.
              // Without its running count, though: the counts are the
              // codebook's cumulative totals, so "40/40" would be drawn over a
              // re-code that has only begun (R12). And judged on the catch-up's
              // own counts: the cumulative pair keeps an earlier apply's
              // shortfall for good, so every catch-up after one said "some
              // batches failed" (R12 wave 6).
              const s = await getAutoCodeStatus(j.frameworkId);
              const norm = normaliseAutoCode({
                ...s,
                total_quotes: s.catch_up_total ?? 0,
                processed_quotes: s.catch_up_processed ?? 0,
              });
              return { ...holdForPlayback(j.frameworkId, id, norm), progressLabel: null };
            },
          };
        }
        // Default: autocode job. On a Mac whose sidebar shows AutoCode, never drawn (D38, D51):
        // its line and popover say every ending. The job still polls and ends here, so the
        // handover, the lens refresh and the shell's failure signal run as before.
        return {
          hidden: mac ? () => true : undefined,
          id,
          label: i18n.t("autocode.chip.coding", { title: j.frameworkTitle }),
          completedLabel: i18n.t("autocode.chip.coded", { title: j.frameworkTitle }),
          frameworkId: j.frameworkId,
          outcome: j.outcome,
          // The server's status, held at "running" while this page lands the run's last tags, so
          // the chip says done after the last one has landed on screen (D11), within a bound.
          pollFn: async (): Promise<NormalisedJobStatus> => {
            const s = await getAutoCodeStatus(j.frameworkId);
            return holdForPlayback(j.frameworkId, id, normaliseAutoCode(s), s);
          },
          onComplete: async (outcome) => {
            // A Stop's cut lands after the batches still out have answered (D27): refresh
            // once it has, not at the Stop, or its tags are not drawn.
            if (outcome.status === "cancelled") await waitForStoppedRunToSettle(j.frameworkId);
            // A Stop or a failure ends the chip at once; the settle's tags still land first
            // (D48), within the same bound. Then the run's one reload, handed over from the
            // playback with nothing on screen moving.
            await whenPlayedOut(j.frameworkId, id);
            beginHandover(j.frameworkId, id);
            window.dispatchEvent(new Event("codebook-changed"));
            // The proposals live on the quotes, and the lenses that draw them reload on
            // `bn:tags-changed`, not `codebook-changed`. Without it the chip said "Coded"
            // over a Quotes lens, and a tag sidebar, that showed nothing new until a reload.
            document.dispatchEvent(new CustomEvent("bn:tags-changed"));
          },
          onAction: () => {
            const detail = { frameworkId: j.frameworkId, frameworkTitle: j.frameworkTitle };
            // On the Codebook lens, dispatch in place: it listens for
            // `bn:autocode-report`. From elsewhere, go to the lens the job came
            // from with the request in the navigation's state, which the lens
            // reads when it mounts. An event sent after a fixed wait was lost
            // whenever the lens's chunk took longer to load (R15).
            if (isCodebook) {
              window.dispatchEvent(new CustomEvent("bn:autocode-report", { detail }));
            } else {
              navigate(j.originRoute ?? "/report/codebook", { state: { autocodeReport: detail } });
            }
          },
          actionLabel: i18n.t("codebook.viewReport"),
          actionHref: j.originRoute ?? "/report/codebook",
          onCancel: () => {
            // Never a Stop to a run the server has finished (its chip only lands the last tags).
            if (serverFinished(j.frameworkId, id)) return;
            cancelAutoCode(j.frameworkId).catch((err) =>
              console.error("Cancel AutoCode failed:", err),
            );
          },
        };
      }),
    [activityJobs, isCodebook, navigate, mac],
  );

  return (
    <SidebarLayout
      active={showSidebar}
      leftPanel={
        // The embedded gate repeats here (belt to showSidebar's braces) so
        // SessionsSidebar never MOUNTS on the embedded Sessions lens — its
        // useEffect fetch would otherwise still fire behind an inactive layout.
        isSessionsRoute && !embeddedSessionsPanelRemoved ? <DeferredSessionsSidebar visible={tocMode !== "closed"} /> : isCodebook ? <CodebookV2Sidebar /> : isSignals ? <SignalsSidebar /> : undefined
      }
      leftPanelTitle={
        // Codebooks dropped its title 14 Aug 2026, alongside Quotes' "Contents"
        // (SidebarLayout renders the header only when a title is passed). To
        // restore, put the branch back: isCodebook ? i18n.t("codebook.heading") :
        isSessionsRoute && !embeddedSessionsPanelRemoved ? i18n.t("nav.sessions") : isSignals ? i18n.t("signals.title") : undefined
      }
      leftPanelHeader={
        // The Quotes lens's grouping control, at the top of its contents while
        // the sidebar is showing; QuotesTab puts it in the heading otherwise.
        isQuotes && quoteGrouping?.controlVisible ? (
          <QuoteGroupingToggle grouping={quoteGrouping.shown} onChange={quoteGrouping.choose} />
        ) : undefined
      }
      showRightSidebar={!!isQuotes}
      inertRail={
        // The Discussion guide's rail button, in the browser only (the Mac uses
        // the toolbar). The shared rail hides while its panel is open; this
        // column stays, so the button is a toggle that shows its state.
        isDiscussion && !embedded ? (
          <Tooltip content={i18n.t("discussion.navigator")} shortcut={{ key: "[" }}>
            <button className="rail-btn" onClick={toggleDiscussionGuide}
              aria-label={i18n.t("discussion.toggleGuide")} aria-pressed={discussionGuide.shown}>
              <ListIcon />
            </button>
          </Tooltip>
        ) : isScreens && !embedded ? (
          // The Screens navigator's, the same way.
          <Tooltip content={i18n.t("screens.title")} shortcut={{ key: "[" }}>
            <button className="rail-btn" onClick={toggleScreensNav}
              aria-label={i18n.t("screens.toggleNavigator")} aria-pressed={screensNav.shown}>
              <ListIcon />
            </button>
          </Tooltip>
        ) : undefined
      }
    >
      {/* The chrome beside the lens, each in its own boundary (R85, decision #9):
          a crash in one leaves the report standing, and the bars and modals
          show the broken mark where the part was. The modals hold theirs
          inside their own box, so they can still be closed. */}
      {!embedded && (
        <PanelErrorBoundary part>
          <Header onExportReport={toggleExport} onSendToMiro={toggleMiro} onSendToFigJam={toggleFigJam} onSettings={toggleSettings} onHelp={() => openDocs(DOCS_URL)} />
        </PanelErrorBoundary>
      )}
      {!embedded && (
        <PanelErrorBoundary part>
          <NavBar onExportReport={toggleExport} onSendToMiro={toggleMiro} onSendToFigJam={toggleFigJam} onSettings={toggleSettings} onHelp={() => openDocs(DOCS_URL)} />
        </PanelErrorBoundary>
      )}
      <main className="bn-main">
        <Suspense fallback={null}>
          <Outlet />
        </Suspense>
      </main>
      {!embedded && (
        <PanelErrorBoundary quiet>
          <Footer
            health={health}
            onOpenFeedback={openFeedback}
            onToggleHelp={() => openDocs(DOCS_URL)}
          />
        </PanelErrorBoundary>
      )}
      <FeedbackModal open={feedbackOpen} onClose={closeFeedback} health={health} />
      <Suspense fallback={null}>
        <ExportDialog open={exportOpen} onClose={toggleExport} initialAnonymise={exportAnonymise} />
      </Suspense>
      {/* The Mac's Quotes menu reads Add or Remove from this (§13). */}
      {embedded && featureFlags.notebook ? (
        <Suspense fallback={null}>
          <NotebookMenuState focusedId={focusedId} selectedIds={selectedIds} />
        </Suspense>
      ) : null}
      {notebookExport ? (
        <Suspense fallback={null}>
          <NotebookExportDialog
            format={notebookExport.format}
            anonymise={notebookExport.anonymise}
            onClose={() => setNotebookExport(null)}
          />
        </Suspense>
      ) : null}
      {featureFlags.figjamExport && (
        <Suspense fallback={null}>
          <FigJamExportPanel open={figjamOpen} onClose={toggleFigJam} />
        </Suspense>
      )}
      <Suspense fallback={null}>
        <MiroExportPanel
          open={miroOpen}
          onClose={toggleMiro}
          screens={location.pathname.startsWith("/report/screens")}
        />
      </Suspense>
      <Suspense fallback={null}>
        <SettingsModal open={settingsOpen} onClose={toggleSettings} />
      </Suspense>
      <PanelErrorBoundary quiet>
        <ActivityChipStack jobs={chipJobs} onDismiss={removeJob} onSettled={settleJob} />
      </PanelErrorBoundary>
      <PanelErrorBoundary quiet>
        <PlaybackScrollKeeper />
      </PanelErrorBoundary>
      {/* Invisible, so a crash in one draws nothing and leaves the report standing. */}
      <PanelErrorBoundary quiet>
        <AnnounceRegion />
      </PanelErrorBoundary>
      <PanelErrorBoundary quiet>
        <LensSubtitleSync />
      </PanelErrorBoundary>
      <PanelErrorBoundary quiet>
        <UndoSync />
      </PanelErrorBoundary>
      <PanelErrorBoundary quiet>
        <NativeSearchSync />
      </PanelErrorBoundary>
      {IS_DEV && (
        <Suspense fallback={null}>
          <PlaygroundHUD />
          <ResponsivePlayground />
        </Suspense>
      )}
    </SidebarLayout>
  );
}


export function AppLayout() {
  const navigate = useNavigate();
  const scrollToAnchor = useScrollToAnchor();

  useEffect(() => {
    installNavigationShims(navigate, scrollToAnchor);
  }, [navigate, scrollToAnchor]);

  // Dim selection when window is inactive (macOS convention).
  useEffect(() => {
    const cl = document.documentElement.classList;
    const onBlur = () => cl.add("bn-window-inactive");
    const onFocus = () => cl.remove("bn-window-inactive");
    window.addEventListener("blur", onBlur);
    window.addEventListener("focus", onFocus);
    return () => {
      window.removeEventListener("blur", onBlur);
      window.removeEventListener("focus", onFocus);
      cl.remove("bn-window-inactive");
    };
  }, []);

  return (
    <PlayerProvider>
      <FocusProvider>
        <AppShell />
      </FocusProvider>
    </PlayerProvider>
  );
}
