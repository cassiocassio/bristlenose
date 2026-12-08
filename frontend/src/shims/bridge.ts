/**
 * Native bridge — communication between React SPA and macOS WKWebView shell.
 *
 * Installs `window.__bristlenose` namespace (called by native via
 * `callAsyncJavaScript`).  Posts messages to native via
 * `window.webkit.messageHandlers.navigation.postMessage()`.
 *
 * No-ops gracefully when not in WKWebView — all postMessage calls
 * silently bail if `window.webkit` doesn't exist.
 */

import { setLiveResize } from "../utils/liveResize";
import { setHostColumnFolded } from "../contexts/SidebarStore";
import { isEmbedded } from "../utils/embedded";
import { setLocale as setStoreLocale } from "../i18n/LocaleStore";
import { isPalette } from "../utils/bootPalette";
import { isSupportedLocale } from "../i18n/index";
import type { WireSuggestionRow, WireSuggestions, WireToken } from "../utils/searchBridge";
import type { BadgeStyles } from "../utils/badgeStyle";
import { getUndoState } from "../contexts/UndoStore";
import type { WirePersonPicker } from "../utils/personPickerBridge";
import type { ContextPlace, ContextTarget } from "../utils/contextPlace";

// ---------------------------------------------------------------------------
// Types
// ---------------------------------------------------------------------------

/** State snapshot returned by getState() — queried by native before showing menus. */
export interface BridgeState {
  activeTab: string;
  focusedQuoteId: string | null;
  selectedIds: string[];
  isEditing: boolean;
  canUndo: boolean;
  canRedo: boolean;
  hasPlayer: boolean;
  playerPlaying: boolean;
}

/** Messages posted to the native side via WKScriptMessageHandler. */
export type BridgeMessage =
  | { type: "route-change"; url: string }
  | { type: "anchor-change"; lens: string; anchor: string | null }
  | { type: "ready" }
  | { type: "editing-started"; element: string }
  | { type: "editing-ended" }
  | { type: "project-action"; action: string; data?: object }
  | { type: "find-pasteboard-write"; text: string }
  | { type: "screens-pasteboard-write"; dir: string; files: string[] }
  | { type: "player-state"; hasPlayer: boolean; playing: boolean }
  | { type: "export-counts"; total: number; selected: number; starred: number }
  | { type: "focus-change"; quoteId: string | null }
  | { type: "quote-action-state"; starIsUnstar: boolean; lastTagName: string | null }
  | { type: "notebook-action-state"; removes: boolean; focusedIn: boolean }
  | { type: "notebook-save-state"; unsaved: boolean }
  | { type: "notebook-undo-state"; canUndo: boolean; canRedo: boolean; undoLabel: string | null; redoLabel: string | null }
  | { type: "notebook-move-state"; canMoveUp: boolean; canMoveDown: boolean }
  | { type: "notebook-copy-state"; canCopy: boolean }
  | { type: "notebook-added" }
  | { type: "lens-subtitle"; tab: string; subtitle: string }
  | { type: "quotes-filter"; searchQuery: string; viewMode: string; tokens: WireToken[] }
  | { type: "search-suggestions"; query: string; rows: WireSuggestionRow[] }
  | ({ type: "search-badge-styles" } & BadgeStyles)
  | { type: "focus-mode"; active: boolean }
  | { type: "display-prefs"; layout: string; density: number; breaks: string }
  | { type: "notebook-type-prefs"; font: string; size: number }
  | { type: "screens-arrangement"; custom: boolean }
  | {
      type: "undo-state";
      canUndo: boolean;
      canRedo: boolean;
      undoLabel: string | null;
      redoLabel: string | null;
      pushes: number;
    }
  | ({ type: "person-picker" } & WirePersonPicker)
  | { type: "subtitle-prefs"; player: boolean; burn: boolean }
  /** Posted by `utils/nativePrefs.ts` `storePref`, which cannot import this module (cycle). */
  | { type: "report-pref"; key: string; value: string | null }
  | {
      type: "panel-state";
      leftOpen: boolean;
      rightOpen: boolean;
      inspectorOpen: boolean;
      /** Width the wished arrangement needs — see SidebarStore `wantedWidth`. */
      minWidth: number;
    }
  | {
      type: "codebook-focus";
      groupId: number | null;
      tagId: number | null;
      groupEditable: boolean;
      groupAcceptsTags: boolean;
    }
  | {
      type: "codebook-page";
      open: boolean;
      installable: boolean;
      installed: boolean;
      canCreateGroups: boolean;
    }
  | { type: "store-miro-token"; token: string }
  | { type: "lens-availability"; lenses: Record<string, boolean> }
  | { type: "timeline-state"; available: boolean; on: boolean; lanes: number; most: number }
  | { type: "quote-edits-state"; available: boolean; on: boolean }
  | ({ type: "timeline-menu" } & WireTimelineMenu)
  | { type: "llm-failure"; kind: string; provider: string }
  | { type: "report-error"; route: string; message: string; frames: string[] }
  | ({ type: "context-target" } & ContextTarget)
  | { type: "open-in-new-window"; place: ContextPlace; play: boolean };

// ---------------------------------------------------------------------------
// Native message posting
// ---------------------------------------------------------------------------

/** Post a message to the native shell. No-ops when not in WKWebView. */
function postNativeMessage(msg: BridgeMessage): void {
  try {
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    (window as any).webkit?.messageHandlers?.navigation?.postMessage(msg);
  } catch {
    // Not in WKWebView, or handler deregistered during a race.
  }
}

export function postRouteChange(url: string): void {
  postNativeMessage({ type: "route-change", url });
}

/**
 * Where the reader is within a lens — an element id (a place, `s1#t-66`, on
 * Sessions), or null for the top of the page. The shell persists it per
 * project so reopening lands there.
 *
 * Carries the lens it belongs to, because this message and `route-change` are
 * independent: without it, "scrolled to the top of Quotes" and "left Quotes"
 * both arrive as a bare null, and the shell would clear a perfectly good
 * remembered position on every lens switch. Same guard as
 * `lens-subtitle`/`lensSubtitleTab`.
 *
 * See `useAnchorReporter`, which decides what counts as a position.
 */
export function postAnchorChange(lens: string, anchor: string | null): void {
  postNativeMessage({ type: "anchor-change", lens, anchor });
}

export function postReady(): void {
  postNativeMessage({ type: "ready" });
}

export function postEditingStarted(element: string): void {
  postNativeMessage({ type: "editing-started", element });
}

export function postEditingEnded(): void {
  postNativeMessage({ type: "editing-ended" });
}

export function postProjectAction(action: string, data?: object): void {
  postNativeMessage({ type: "project-action", action, data });
}

/**
 * Put the exported stills on the clipboard as files, in export order — what Finder's ⌘C writes,
 * and what FigJam and Miro paste as one image each (measured 17 Oct 2026). The shell checks every
 * path lies inside the open project before writing it.
 */
export function postScreensPasteboardWrite(dir: string, files: string[]): void {
  postNativeMessage({ type: "screens-pasteboard-write", dir, files });
}

/** Write text to the macOS shared find pasteboard (Cmd+E cross-app support). */
export function postFindPasteboardWrite(text: string): void {
  postNativeMessage({ type: "find-pasteboard-write", text });
}

/**
 * Tell the shell an LLM call died, and how.
 *
 * The app already has an out-of-credit pill and an app-global model behind it
 * (`OutOfCreditModel`), but it was fed from one place only —
 * `PipelineRunner.deriveFailureState`, the *pipeline* path. An AutoCode job
 * runs inside the sidecar and terminates in the SPA, so a researcher whose
 * account emptied mid-autotagging saw a chip say so and the app itself show
 * nothing: the pill stayed dark, and Settings went on reporting the provider
 * green until it next revalidated.
 *
 * `kind` is an `LLMFailureKind` value straight off the wire — the shell
 * decides which kinds it cares about, so a new one needs no change here.
 * `provider` is the *job's* provider rather than the current one, for the
 * reason `recordActiveProviderOutOfCredit` documents: the researcher may have
 * switched providers while the job ran, and the verdict belongs to the account
 * that actually refused.
 */
export function postLLMFailure(kind: string, provider: string): void {
  postNativeMessage({ type: "llm-failure", kind, provider });
}

/**
 * The most of a crash the shell is sent: enough for Copy details, no more.
 * One bound on both sides — `ReportCrash.messageLimit` / `frameLimit` /
 * `frameLength` in `desktop/Bristlenose/Bristlenose/ReportCrash.swift` hold
 * the same three numbers, so what the SPA sends is what the shell keeps.
 */
export const REPORT_ERROR_MESSAGE_LIMIT = 500;
/** The longest problem-report prefill the shell accepts; it cuts, never refuses.
 * The same number as `FeedbackSheetMode.problemMessageLimit` in Swift. */
export const PROBLEM_REPORT_MESSAGE_LIMIT = 1200;

/**
 * Ask the Mac app for this window's feedback sheet as a problem report, with
 * `message` already in it (`docs/design-feedback-native.md` § Feedback and
 * problem reports). The whole-report crash pane's door once its Retry has
 * crashed too: the report's own feedback form lives inside the layout that
 * crashed. Posts to the message handler directly, so it works even when the
 * crash came before the bridge namespace was installed. The status page's
 * footer link posts `open-feedback` with no data, which stays feedback.
 */
export function postOpenProblemReport(message: string): void {
  postProjectAction("open-feedback", {
    kind: "problem",
    message: message.slice(0, PROBLEM_REPORT_MESSAGE_LIMIT),
  });
}
export const REPORT_ERROR_FRAME_LIMIT = 8;
export const REPORT_ERROR_FRAME_LENGTH = 300;

/**
 * Tell the shell the whole report crashed (decision #2, 21 Oct 2026; spec
 * `docs/mockups/report-crash-fallback.html`). `llm-failure`'s shape: one
 * post, the shell decides what to do with it — it lights the project's
 * sidebar row ("Report couldn't be shown", a warning glyph) and gives the
 * popover's Copy details the route, the error and the first stack frames.
 *
 * Posted by `RouteError` for the **whole-report** scope only. A lens crash
 * stays web-only: the fallback is scoped, the other lenses still work, and
 * raising the row for it would be news about a state the researcher can
 * already see and leave.
 *
 * The payload is bounded here as well as in Swift: a message can carry an
 * embedded object dump, and a stack of a hundred frames says nothing the
 * first eight don't. The WKWebView console is invisible in a release build,
 * so this is the only road the stack has to the researcher. No-ops outside
 * WKWebView.
 */
export function postReportError(route: string, message: string, frames: string[]): void {
  postNativeMessage({
    type: "report-error",
    route: route.slice(0, REPORT_ERROR_MESSAGE_LIMIT),
    message: message.slice(0, REPORT_ERROR_MESSAGE_LIMIT),
    frames: frames
      .slice(0, REPORT_ERROR_FRAME_LIMIT)
      .map((f) => f.slice(0, REPORT_ERROR_FRAME_LENGTH)),
  });
}

/** Notify native shell of player open/close and play/pause state changes. */
export function postPlayerState(hasPlayer: boolean, playing: boolean): void {
  postNativeMessage({ type: "player-state", hasPlayer, playing });
}

/**
  * Push live export scope counts to the native shell so the macOS export
 * popover can label its "Copy Quotes" scope choices (All / Selected / Starred)
 * with current totals. No-ops outside WKWebView.
 */
export function postExportCounts(total: number, selected: number, starred: number): void {
  postNativeMessage({ type: "export-counts", total, selected, starred });
}

/**
 * Push the focused-quote id to the native shell so the Quotes menu can enable
 * its focus-gated items (Add Tag, Reveal in Transcript) exactly when a quote is
 * focused in the report — matching the `t` / reveal keyboard bindings. Without
 * this the native `focusedQuoteId` stays nil and those items are always dimmed.
 * Selection *count* rides `export-counts`; this carries focus only, so the two
 * signals can't drift. No-ops outside WKWebView.
 */
export function postFocusChange(quoteId: string | null): void {
  postNativeMessage({ type: "focus-change", quoteId });
}

/**
 * Push the codebook cursor so the native Codes menu can dim honestly.
 *
 * Focus is a different axis from selection — see `CodebookFocusStore` and
 * `design-codebook-focus.md`. The two capability flags are NOT one predicate:
 * a group can accept new codes while refusing to be renamed (`Uncategorised`
 * is exactly that), so the menu needs both or it dims New Code over a card
 * that offers it. No-ops outside WKWebView.
 */
export function postCodebookFocus(
  groupId: number | null,
  tagId: number | null,
  groupEditable: boolean,
  groupAcceptsTags: boolean,
): void {
  postNativeMessage({
    type: "codebook-focus",
    groupId,
    tagId,
    groupEditable,
    groupAcceptsTags,
  });
}

/**
 * Push which codebook page is showing, so Install ⇄ Uninstall Codebook can
 * mirror the page's own button — same verb swap as Turn On/Off Agent Access.
 *
 * `installable` is the page's own `canInstall` (not the floor, not Sentiment —
 * D20), so the menu restates the page's predicate rather than deriving a
 * second one. No-ops outside WKWebView.
 */
export function postCodebookPage(
  open: boolean,
  installable: boolean,
  installed: boolean,
  canCreateGroups: boolean,
): void {
  postNativeMessage({
    type: "codebook-page",
    open,
    installable,
    installed,
    canCreateGroups,
  });
}

/**
 * Push the derived state the native Quotes menu needs to label its
 * quote-action items honestly: whether the Star command would *unstar* (the
 * target set is all-starred, mirroring the click/`s`-key intent) and the name
 * of the last-applied tag (for "Apply <name>" + its disabled state). The SPA
 * owns this logic; native chrome only renders the resulting label. No-ops
 * outside WKWebView.
 */



export function postQuoteActionState(
  starIsUnstar: boolean,
  lastTagName: string | null,
): void {
  postNativeMessage({ type: "quote-action-state", starIsUnstar, lastTagName });
}

/**
 * Push the active lens's subtitle to the native window subtitle — e.g.
 * "163 Quotes", "3 Codebooks · 47 Tags". The SPA owns the count + formatting
 * (live as quotes hide and tags/signals change); native chrome just renders
 * the string. `tab` lets the receiver ignore a subtitle for a lens it has
 * already navigated away from.
 */
export function postLensSubtitle(tab: string, subtitle: string): void {
  postNativeMessage({ type: "lens-subtitle", tab, subtitle });
}

/**
 * Push the Quotes-lens filter state to the native shell so the macOS toolbar's
 * native search field + starred toggle (and the View-menu checkmarks) reflect
 * the live store. The native field is the sole text input in embedded mode, so
 * this is a one-way mirror for the few store changes the native side didn't
 * originate (Cmd+E selection, All Quotes reset). Native echo-guards on value
 * equality. No-ops outside WKWebView.
 */
export function postQuotesFilter(
  searchQuery: string,
  viewMode: string,
  tokens: WireToken[] = [],
): void {
  postNativeMessage({ type: "quotes-filter", searchQuery, viewMode, tokens });
}

/**
 * Tell the Mac app what a right-click landed on, so its context menu can offer
 * exactly what the place allows (utils/contextPlace). One per right-click,
 * posted before WebKit asks for the menu. No-ops outside WKWebView.
 */
export function postContextTarget(target: ContextTarget): void {
  postNativeMessage({ type: "context-target", ...target });
}

/**
 * Ask the Mac app for a new window on this study, at `place`, playing there
 * when `play`. No-ops outside WKWebView.
 */
export function postOpenInNewWindow(place: ContextPlace, play: boolean): void {
  postNativeMessage({ type: "open-in-new-window", place, play });
}

/**
 * Send the search menu's rows to the native field, which draws them as its own
 * menu (docs/design-search.md §7). Labels are already localised; an empty
 * `rows` closes the menu. No-ops outside WKWebView.
 */
export function postSearchSuggestions(suggestions: WireSuggestions): void {
  postNativeMessage({ type: "search-suggestions", ...suggestions });
}

/**
 * Send the resolved look of every badge the native menu and chips draw, keyed
 * as their `styleKey` (docs/design-search.md §7a): the native side paints
 * exactly these values and holds no palette of its own. Re-sent when the
 * palette, the appearance or a tag's colour changes. No-ops outside WKWebView.
 */
export function postSearchBadgeStyles(styles: BadgeStyles): void {
  postNativeMessage({ type: "search-badge-styles", ...styles });
}

/**
 * Ask the Mac app to open its native person picker for a speaker in the
 * Sessions grid (docs/design-people.md § UX iteration 3). The choice comes back
 * as the `personPickerChoose` menu action. No-ops outside WKWebView.
 */
export function postPersonPicker(message: WirePersonPicker): void {
  postNativeMessage({ type: "person-picker", ...message });
}

/**
 * Tell the native Edit menu what the report's undo stack holds: whether Undo
 * and Redo are available, and their full labels ("Undo Rename Moderator").
 * Posted by UndoSync on every change. `pushes` counts new acts since the page
 * loaded, so native can tell a new act from an undo or redo. No-ops outside
 * WKWebView.
 */
export function postUndoState(
  canUndo: boolean,
  canRedo: boolean,
  undoLabel: string | null,
  redoLabel: string | null,
  pushes: number,
): void {
  postNativeMessage({ type: "undo-state", canUndo, canRedo, undoLabel, redoLabel, pushes });
}

/**
 * Mirror the report's Focus Mode state to the native View menu's checkmark.
 *
 * The SPA is the source of truth — the menu item dispatches `focusMode` and
 * reads the result back here, rather than tracking its own flag. That matters
 * because two paths reload the web view without the menu knowing: a project
 * switch (the WebView re-mounts on `.id("<project>-<port>")`) and the
 * post-run `reloadWebView()`. Both reset Focus to off, and a native-side
 * `@State` would keep claiming it was on. The posting effect in AppLayout is
 * keyed on the state and so also fires on mount, which is what re-syncs the
 * checkmark after either reload. No-ops outside the desktop WKWebView.
 */
export function postFocusMode(active: boolean): void {
  postNativeMessage({ type: "focus-mode", active });
}

/**
 * Mirror the Display preferences (layout, density, break long paragraphs) to
 * the native Display popover. Same shape as Focus Mode: the SPA owns them and
 * saves them (`storePref`); native only mirrors, so the popover shows the value
 * the report actually has. Keyed on the values in AppLayout, so it fires on
 * mount, which re-syncs a new web view.
 */
export function postDisplayPrefs(prefs: { layout: string; density: number; breaks: string }): void {
  postNativeMessage({ type: "display-prefs", ...prefs });
}

/**
 * Mirror the Notebook's Font and Text Size to the native Format menu's ticks and
 * the toolbar popover (docs/design-notebook-type-menu.md). The Display shape: the
 * SPA owns and saves them; native only mirrors. Posted by the Notebook lens on
 * mount and on every change (notebookTypeMeasure.tsx), not at first paint.
 */
export function postNotebookTypePrefs(prefs: { font: string; size: number }): void {
  postNativeMessage({ type: "notebook-type-prefs", ...prefs });
}

/**
 * Whether the Screens board's arrangement is custom (any card placed by hand), so View ▸ Tidy
 * enables only when there is something to tidy. The lens owns the state and posts on mount and on
 * every change; native mirrors it. No-ops outside the desktop WKWebView.
 */
export function postScreensArrangement(custom: boolean): void {
  postNativeMessage({ type: "screens-arrangement", custom });
}

/**
 * Mirror the two subtitle preferences to the native menus' checkmarks —
 * Video ▸ Subtitles (the popout player) and Quotes ▸ Burn Subtitles into
 * Clips. The web layer owns both (localStorage); the menus only reflect them
 * and dispatch a toggle back, the same shape as Focus Mode.
 */
export function postSubtitlePrefs(player: boolean, burn: boolean): void {
  postNativeMessage({ type: "subtitle-prefs", player, burn });
}

/**
 * Push which of the report's own panels are open, so the native View menu can
 * pick each row's verb honestly — "Hide Tags" while the tag sidebar is showing,
 * "Show Tags" while it isn't. Without this mirror the panel rows read
 * one-directional and are wrong exactly half the time.
 *
 * `leftOpen` covers whichever list the active lens puts in the left slot
 * (Contents / Sessions / Codes / Signals) — they share one `tocMode`.
 * `inspectorOpen` is the analysis heatmap, which lives in `InspectorStore`
 * rather than `SidebarStore` but is the same kind of fact to the menu.
 * Native equality-guards the assigns.
 *
 * The same mirror feeds **Hide All Sidebars**, which needs to know whether
 * anything is showing before it picks its verb. Native owns the projects
 * column and reads it directly; it cannot see inside the WKWebView, so
 * without this it would have to guess. That item stays one-way — the SPA owns
 * the state, native renders the label and sends explicit `hideAllSidebars` /
 * `showAllSidebars` rather than a toggle, so there is no direction for the two
 * sides to disagree about. Posted from an effect keyed on the state, so it
 * also fires on mount — re-syncing the menu after a project switch or the
 * post-run reload remounts the web view. No-ops outside the desktop WKWebView.
 */
export function postPanelState(
  leftOpen: boolean,
  rightOpen: boolean,
  inspectorOpen: boolean,
  minWidth: number,
): void {
  postNativeMessage({ type: "panel-state", leftOpen, rightOpen, inspectorOpen, minWidth });
}

/**
 * Push the transcript's sticky-slot state, so the native View menu can offer Show / Hide Session
 * Timeline honestly and tick the current Timeline Detail. `available` is true only while a
 * transcript with a timeline is on screen (TranscriptTimelineStore); native greys the rows
 * otherwise. `lanes` is the detail drawn; `most` the most this session can draw, so native greys
 * the details above it. Posted from an effect keyed on the state, so it also fires on mount, like
 * `panel-state`. No-ops outside the desktop WKWebView.
 */
export function postTimelineState(available: boolean, on: boolean, lanes: number, most = 5): void {
  postNativeMessage({ type: "timeline-state", available, on, lanes, most });
}

/**
 * Push whether a transcript is on screen and whether it is showing how each quote was made, so the
 * native View menu can offer Show / Hide Quote Edits honestly (QuoteEditsStore, off at every launch).
 * Posted from an effect keyed on the state, so it also fires on mount. No-ops outside the desktop
 * WKWebView.
 */
export function postQuoteEditsState(available: boolean, on: boolean): void {
  postNativeMessage({ type: "quote-edits-state", available, on });
}

/** The transcript split control's pulldown, drawn by the Mac as an NSMenu
 *  (docs/mockups/transcript-timeline-native-menu.html). Every string already
 *  localised; native holds no locale key and no rule about what a pick means. */
export interface WireTimelineMenu {
  on: boolean;
  lanes: number;
  /** The split control, in CSS pixels from the web view's top-left. */
  anchor: { x: number; y: number; width: number; height: number };
  labels: {
    journey: string;
    timeline: string;
    detail: string;
    lanes: { lanes: number; title: string; hint: string }[];
  };
}

/**
 * Ask the Mac app to open the timeline pulldown as a native menu under the split control
 * (TimelineSplit.tsx). Picks come back as the View menu's own actions
 * (`toggleSessionTimeline`, `setSessionTimelineLanes`), and the close as
 * `timelineMenuClosed`. No-ops outside the desktop WKWebView.
 */
export function postTimelineMenu(menu: WireTimelineMenu): void {
  postNativeMessage({ type: "timeline-menu", ...menu });
}

/**
 * Hand a validated Miro access token to the native host so it persists in the
 * macOS Keychain — the sandboxed Python sidecar can't write the Keychain itself,
 * so without this the token is lost on app restart. The host injects it to the
 * next sidecar launch as `BRISTLENOSE_MIRO_ACCESS_TOKEN`. No-ops outside the
 * desktop WKWebView (browser/serve mode persists via the Python keychain path).
 */
export function postStoreMiroToken(token: string): void {
  postNativeMessage({ type: "store-miro-token", token });
}

/**
 * Which lenses can be selected now, from the server's one derivation
 * (`server/lens_readiness.py`, via ConditionStore). The Mac's lens rail and its
 * ⌘-number menu cannot see inside the web view, so they read this. Posted on
 * the first poll of each project and on every change. No-ops outside the
 * desktop WKWebView. docs/design-progressive-lenses.md, Phase 0 step 3.
 */
export function postLensAvailability(lenses: Record<string, boolean>): void {
  postNativeMessage({ type: "lens-availability", lenses });
}

// ---------------------------------------------------------------------------
// Bridge namespace installation
// ---------------------------------------------------------------------------

/** Dependencies injected by AppShell so getState() reads live React state. */
export interface BridgeDeps {
  getActiveTab: () => string;
  getFocusedQuoteId: () => string | null;
  getSelectedIds: () => string[];
  getIsEditing: () => boolean;
  getHasPlayer: () => boolean;
  getPlayerPlaying: () => boolean;
}

/**
 * Install `window.__bristlenose` namespace for native → web calls.
 *
 * Called once from AppShell. Only installs when `isEmbedded()` is true.
 * The namespace provides:
 * - `menuAction(action, payload?)` — dispatches a CustomEvent for React hooks
 * - `getState()` — returns a live BridgeState snapshot
 */
export function installBridge(deps: BridgeDeps): void {
  if (!isEmbedded()) return;

  const ns = {
    /** Returns what a handler put on the event's `detail.result`, for an app
     *  that waits on the page's answer: the notebook's block menu (Paste, whether
     *  it has a place; Cut and Copy, the blocks for the pasteboard). */
    menuAction(action: string, payload?: object): unknown {
      const detail: { action: string; payload?: object; result?: unknown } = { action, payload };
      window.dispatchEvent(new CustomEvent("bn:menu-action", { detail }));
      return detail.result;
    },

    getState(): BridgeState {
      return {
        activeTab: deps.getActiveTab(),
        focusedQuoteId: deps.getFocusedQuoteId(),
        selectedIds: deps.getSelectedIds(),
        isEditing: deps.getIsEditing(),
        canUndo: getUndoState().canUndo,
        canRedo: getUndoState().canRedo,
        hasPlayer: deps.getHasPlayer(),
        playerPlaying: deps.getPlayerPlaying(),
      };
    },

    /** Called by native shell to push locale changes. */
    setLocale(locale: string): void {
      if (isSupportedLocale(locale)) {
        void setStoreLocale(locale);
      }
    },

    /**
     * Called by native shell to push the unified titlebar+toolbar height (CSS
     * px) so the SPA can top-pad content out from under the translucent frost.
     * The WKWebView paints transparent and extends behind the toolbar
     * (ContentView: .ignoresSafeArea(.container, edges: .top)), so without a
     * pad the first row of content is clipped by the frost band. Rendered as
     * `--bn-toolbar-inset` on <html>; report.css consumes it in the embedded
     * body's padding-top calc. Fired once on `ready`; static-at-ready is fine
     * for alpha per the spike brief.
     */
    setToolbarInset(px: unknown): void {
      const n = typeof px === "number" && Number.isFinite(px) && px >= 0 ? px : 0;
      document.documentElement.style.setProperty("--bn-toolbar-inset", `${n}px`);
    },

    /**
     * Called by native when a live window resize starts and ends
     * (`NSWindow.willStartLiveResize` / `didEndLiveResize`), so the Screens
     * board can hold its cards still and lay them out once, when it stops.
     * Exact where the browser can only debounce (utils/liveResize.ts).
     */
    setLiveResize(on: unknown): void {
      setLiveResize(on === true);
    },

    /**
     * Called by native when the window fit folds or restores the projects
     * column (`SidebarAutoCollapse`, DetailFloor.swift), and on `ready`. The
     * fold is a step of the fit cascade after the minimap, so the minimap
     * stays hidden while it holds (SidebarStore "Fit to width").
     */
    setProjectsColumnFolded(folded: unknown): void {
      setHostColumnFolded(folded === true);
    },

    /**
     * Called by native shell to push the "Show animation while analysing"
     * toggle (Appearance settings). The web "thinking shimmer" (activity chip
     * label — atoms/shimmer.css) gates on `data-analysis-animation`: absent or
     * anything but "off" animates; "off" freezes to static text. This is the
     * native twin of the CSS `prefers-reduced-motion` gate — both must pass.
     * Fired on `ready` (and on the toggle changing). No persistence: the native
     * AppStorage value is the source of truth, re-pushed every load.
     */
    setAnalysisAnimation(on: unknown): void {
      const root = document.documentElement;
      if (on === false) {
        root.setAttribute("data-analysis-animation", "off");
      } else {
        root.removeAttribute("data-analysis-animation");
      }
    },

    /**
     * Called by native shell to push colour-palette changes — live, no reload.
     * The report is a runtime `data-color-theme` CSS swap, so (unlike typography)
     * the native picker applies it here instead of restarting the serve sidecar.
     * Persisted so it agrees with the web store and survives a later reload.
     */
    setColorPalette(palette: string): void {
      if (!isPalette(palette)) return;
      const root = document.documentElement;
      root.setAttribute("data-color-theme", palette);
      // WKWebView doesn't reliably repaint a style change pushed from Swift's
      // callAsyncJavaScript (no user gesture / render tick): the tokens update
      // correctly but the pixels stay stale. Diagnosed 3 Jul 2026 — the computed
      // accent was already the new palette's value, only paint lagged; a WebKit
      // repro with the real 281 KB CSS confirmed the cascade itself is fine. An
      // imperceptible opacity nudge across one frame forces a compositor repaint
      // without touching layout or scroll position. Browser Settings goes through
      // handlePalette (real user gesture) and never hits this; harmless there.
      root.style.opacity = "0.999";
      requestAnimationFrame(() => {
        root.style.opacity = "";
      });
      try {
        localStorage.setItem("bristlenose-palette", JSON.stringify(palette));
      } catch {
        // Applied for the session; persistence is best-effort (private mode/quota).
      }
    },
  };

  (window as unknown as Record<string, unknown>).__bristlenose = ns;
}
