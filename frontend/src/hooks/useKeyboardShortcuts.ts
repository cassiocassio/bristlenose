/**
 * useKeyboardShortcuts — single keydown listener for all keyboard shortcuts.
 *
 * Replaces handleKeydown() in focus.js for serve mode.  Installs one
 * document-level keydown handler that dispatches to the appropriate
 * action based on the current focus/selection state.
 *
 * Guards:
 * - No-op when isEditing() (input/textarea/contenteditable/tag-suggest active)
 * - No-op when a modal is open (except Escape to close it)
 *
 * @module useKeyboardShortcuts
 */

import { useCallback, useEffect, useRef } from "react";
import { useNavigate, useLocation } from "react-router-dom";
import { useFocus } from "../contexts/FocusContext";
import { isExportMode } from "../utils/exportData";
import { featureFlags } from "../utils/featureFlags";
import { hasRecording, usePlayer, whenVideoMapLoaded } from "../contexts/PlayerContext";
import {
  useQuotesStore,
  clearSearch as clearStoreSearch,
  setTagFilter,
  addTagToQuotes,
  getLastUsedTag,
  hideQuotes,
  setStarred,
  starActionIsUnstar,
} from "../contexts/QuotesContext";
import {
  useSidebarSelector,
  shallowEqual,
  closeToc,
  exitSoloMode,
  type SidebarState,
} from "../contexts/SidebarStore";

const selectTocModeAndSolo = (s: SidebarState) => ({ tocMode: s.tocMode, soloTag: s.soloTag });
import { sidebarAnimations } from "../components/SidebarLayout";
import { toggleInspector } from "../contexts/InspectorStore";
import { toggleFocusMode } from "../contexts/FocusModeStore";
import { toggleSubtitlePref } from "../utils/subtitlePrefs";
import { isEditing } from "../utils/editing";
import { isEmbedded } from "../utils/embedded";
import {
  postContextTarget,
  postOpenInNewWindow,
  postEditingStarted,
  postEditingEnded,
  postProjectAction,
} from "../shims/bridge";
import { momentPlace, readContextTarget, type BlockMenuEvent } from "../utils/contextPlace";
import { scrollToLand } from "../utils/scrollToLand";
import { type Direction } from "../utils/spatialNav";
import { toggleDiscussionGuide } from "../islands/discussion/guidePanel";
import { toggleScreensNav } from "../islands/screens/navPanel";

// ── Helpers ──────────────────────────────────────────────────────────────

/** Check if the current pathname matches a given route (ignoring trailing slash). */
function pathMatches(pathname: string, route: string): boolean {
  return pathname === route || pathname === route + "/";
}

/**
 * The lenses whose quote cards the per-quote keys and the native Quotes menu act on: every one
 * renders the shared QuoteCard under FocusContext (Screens since 15 Oct 2026; Discussion since
 * 19 Oct, when its read-only cards became the shared card — quoteCardHost.tsx). Each registers
 * the cards it shows, in reading order, as its visible quotes.
 */
function onQuoteLens(pathname: string): boolean {
  return pathMatches(pathname, "/report/quotes") || pathMatches(pathname, "/report/screens")
    || pathMatches(pathname, "/report/discussion");
}

/** Arrow keys, mapped to the geometric direction they draw. */
const ARROW_DIRECTIONS: Record<string, Direction | undefined> = {
  ArrowDown: "down",
  ArrowUp: "up",
  ArrowLeft: "left",
  ArrowRight: "right",
};

/**
 * Native-menu actions that act on quotes, and so must respect the same lens
 * gate the keydown path does.
 *
 * Player transport and window actions are deliberately absent — those are
 * valid from any lens. Without this, off-lens safety for the menu path rests
 * entirely on the Swift side remembering `.disabled(!onQuotesTab)` on every
 * item it ever adds; one omission and a quote the user can no longer see gets
 * starred, hidden, or silently dropped from the selection.
 */
/** `n` and Quotes ▸ Add to / Remove from Notebook (docs/design-notebook.md
 *  §13): in if any target is out, else out. The notebook's code loads on use. */
function toggleNotebookFor(targets: string[], quotes: { dom_id: string; in_notebook?: boolean }[]): void {
  if (!targets.length) return;
  void import("../islands/notebook/NotebookToggle").then(({ toggleInNotebook }) =>
    toggleInNotebook(targets, (id) => !!quotes.find((q) => q.dom_id === id)?.in_notebook),
  );
}

const QUOTE_SCOPED_MENU_ACTIONS = new Set([
  "star",
  "toggleNotebook",
  "showInNotebook",
  "hide",
  "addTag",
  "applyLastTag",
  "nextQuote",
  "previousQuote",
  "extendSelectionDown",
  "extendSelectionUp",
  "toggleSelection",
  "selectAllQuotes",
  "clearSelection",
  "revealInTranscript",
  "openTranscriptInNewWindow",
]);

/** Numbers each right-click, so the Mac app never builds a menu from an earlier one's target. */
let contextSeq = 0;

// ── Hook ─────────────────────────────────────────────────────────────────

interface UseKeyboardShortcutsOptions {
  /** Whether the help modal is currently open. */
  helpModalOpen: boolean;
  /** Toggle the help modal. */
  onToggleHelp: () => void;
  /** Whether the settings modal is currently open. */
  settingsModalOpen?: boolean;
  /** Toggle the settings modal. */
  onToggleSettings?: () => void;
}

export function useKeyboardShortcuts({
  helpModalOpen,
  onToggleHelp,
  settingsModalOpen,
  onToggleSettings,
}: UseKeyboardShortcutsOptions): void {
  const {
    focusedId,
    selectedIds,
    setFocus,
    toggleSelection,
    selectAll,
    clearSelection,
    moveFocus,
    moveFocusSpatial,
    getSpatialTarget,
    setAnchor,
    anchorId,
    openTagInput,
    getVisibleQuoteIds,
    hideQuote,
    flashTag,
  } = useFocus();
  const { seekTo, sendCommand } = usePlayer();
  const navigate = useNavigate();
  const location = useLocation();
  const store = useQuotesStore();
  const { tocMode, soloTag } = useSidebarSelector(selectTocModeAndSolo, shallowEqual);

  // Use refs for values that change frequently to avoid re-attaching the listener.
  const focusedIdRef = useRef(focusedId);
  focusedIdRef.current = focusedId;
  const selectedIdsRef = useRef(selectedIds);
  selectedIdsRef.current = selectedIds;
  const anchorIdRef = useRef(anchorId);
  anchorIdRef.current = anchorId;
  const storeRef = useRef(store);
  storeRef.current = store;
  const helpModalOpenRef = useRef(helpModalOpen);
  helpModalOpenRef.current = helpModalOpen;
  const settingsModalOpenRef = useRef(settingsModalOpen);
  settingsModalOpenRef.current = settingsModalOpen;
  const tocModeRef = useRef(tocMode);
  tocModeRef.current = tocMode;
  const soloTagRef = useRef(soloTag);
  soloTagRef.current = soloTag;
  const locationRef = useRef(location);
  locationRef.current = location;

  // Off the Quotes lens, a quote key or menu item acts only on a quote this lens renders. Focus
  // and selection are logical and survive a route change, so without this a selection made on
  // Quotes would be starred, hidden or tagged from Screens, where nobody can see it. On Quotes
  // itself nothing changes.
  const scopedFocus = useCallback((): string | null => {
    const f = focusedIdRef.current;
    if (!f || pathMatches(locationRef.current.pathname, "/report/quotes")) return f;
    return getVisibleQuoteIds().includes(f) ? f : null;
  }, [getVisibleQuoteIds]);
  const scopedSelection = useCallback((): Set<string> => {
    const sel = selectedIdsRef.current;
    if (pathMatches(locationRef.current.pathname, "/report/quotes")) return sel;
    const shown = new Set(getVisibleQuoteIds());
    return new Set([...sel].filter((d) => shown.has(d)));
  }, [getVisibleQuoteIds]);

  // ── Star action ─────────────────────────────────────────────────────

  const handleStar = useCallback(() => {
    // Read-only in an exported report — no server to persist mutations.
    if (isExportMode()) return;
    const focused = scopedFocus();
    const selected = scopedSelection();
    const s = storeRef.current;

    // One rule for every surface, and the one the native menu's Star/Unstar
    // label already reads. This used to follow the focused quote's state when
    // the focus sat inside the selection, which disagreed with both the label
    // and the click path on a mixed selection.
    const targets = selected.size > 0 ? Array.from(selected) : focused ? [focused] : [];
    if (targets.length === 0) return;
    setStarred(targets, !starActionIsUnstar(selected, focused, s.starred));
  }, [scopedFocus, scopedSelection]);

  // ── Hide action ─────────────────────────────────────────────────────

  const handleHide = useCallback(() => {
    // Read-only in an exported report — no server to persist mutations.
    if (isExportMode()) return;
    const focused = scopedFocus();
    const selected = scopedSelection();

    if (selected.size > 0) {
      // Straight to the store, once, for the whole selection.
      //
      // This used to loop `hideQuote(id)`, which reaches the hide handler the
      // owning QuoteGroup registered — and that handler expands the selection
      // again when the id it is given is selected. The two loops multiplied:
      // measured at 9 persisted writes for 3 selected quotes and 25 for 5,
      // each one a full-map PUT racing the others. ⌘A selects every visible
      // quote, so a few hundred were reachable by an ordinary triage gesture.
      //
      // Bulk hide has no ghost animation, so nothing here needs the group's
      // DOM and there is no reason to go through the registry at all.
      hideQuotes(Array.from(selected));
      clearSelection();
    } else if (focused) {
      // Single quote keeps the registry, because the ghost that flies to the
      // hidden badge is measured off the owning group's layout.
      // Only the Quotes lens's QuoteGroups register hide handlers; Screens and Discussion draw
      // QuoteCard directly, so there the store is the only route (no ghost flies, and that is fine).
      if (pathMatches(locationRef.current.pathname, "/report/quotes")) hideQuote(focused);
      else hideQuotes([focused]);
      moveFocus(1);
    }
  }, [clearSelection, moveFocus, hideQuote, scopedFocus, scopedSelection]);

  // ── Tag actions ─────────────────────────────────────────────────────

  const handleTagOpen = useCallback(() => {
    // Read-only in an exported report — no server to persist mutations.
    if (isExportMode()) return;
    const focused = scopedFocus();
    if (focused) {
      openTagInput(focused);
    }
  }, [openTagInput, scopedFocus]);

  /** Quick-apply last-used tag to focused/selected quotes (double-t). */
  const handleQuickApply = useCallback(() => {
    if (isExportMode()) return true;
    const tag = getLastUsedTag();
    if (!tag) return false; // No last tag — caller should fall back to open TagInput

    const focused = scopedFocus();
    const selected = scopedSelection();
    const targets = selected.size > 0 ? Array.from(selected) : focused ? [focused] : [];
    if (targets.length === 0) return false;

    // One write and one undo entry for the whole selection.
    addTagToQuotes(targets, { ...tag, source: "human" });
    for (const domId of targets) flashTag(domId, tag.name);
    return true;
  }, [flashTag, scopedFocus, scopedSelection]);

  // ── Play action ─────────────────────────────────────────────────────

  const handlePlay = useCallback(() => {
    const focused = scopedFocus();
    if (!focused) return;
    // Find the timecode link data from the DOM (quotes embed data-seconds).
    const bq = document.getElementById(focused);
    if (!bq) return;
    const tc = bq.querySelector<HTMLElement>(".timecode[data-seconds]");
    const pid = bq.getAttribute("data-participant");
    if (tc && pid) {
      const seconds = parseFloat(tc.getAttribute("data-seconds") ?? "0");
      seekTo(pid, seconds);
    }
  }, [seekTo, scopedFocus]);

  // ── Focus search ────────────────────────────────────────────────────

  const focusSearchInput = useCallback(() => {
    // Find and focus the search input in the toolbar
    const input = document.querySelector<HTMLInputElement>(".search-input");
    if (input) {
      // Expand the search container if collapsed
      const container = input.closest(".search-container");
      if (container && !container.classList.contains("expanded")) {
        container.classList.add("expanded");
      }
      input.focus();
      input.select();
    }
  }, []);

  // ── Clear search ────────────────────────────────────────────────────

  const clearSearch = useCallback((): boolean => {
    const s = storeRef.current;
    if (s.searchQuery || s.searchTokens.length > 0) {
      clearStoreSearch(); // the text and the tokens, as ⓧ does
      return true;
    }
    return false;
  }, []);

  // ── Extend selection (Shift+move) ───────────────────────────────────

  /**
   * Select the focused quote, move focus to `targetId`, and select that too.
   *
   * This is an *accumulate* model, not a true range: each step adds the quote
   * it passes over. That's what makes it generalise to the arrow keys — a 2-D
   * range has no unambiguous meaning over a masonry grid, whereas accumulating
   * along the path the cursor actually travelled always does.
   */
  const extendTo = useCallback(
    (targetId: string | null) => {
      // Only a quote this lens shows: a cursor left over from another lens or screen must not
      // join the selection (code review, 15 Oct 2026).
      const focused = scopedFocus();

      // Select the current quote if not already selected
      if (focused) {
        if (!selectedIdsRef.current.has(focused)) {
          toggleSelection(focused);
        }
        if (!anchorIdRef.current) setAnchor(focused);
      }

      // Move focus and select the new target in one synchronous batch
      if (targetId) {
        setFocus(targetId);
        if (!selectedIdsRef.current.has(targetId)) {
          toggleSelection(targetId);
        }
      }
    },
    [toggleSelection, setAnchor, setFocus, scopedFocus],
  );

  /** Shift+j/k — extend along DOM order. */
  const handleShiftMove = useCallback(
    (direction: 1 | -1) => {
      const focused = focusedIdRef.current;

      // Compute the target ID synchronously from the visible list
      // (can't rely on moveFocus because it updates React state async).
      const ids = getVisibleQuoteIds();
      let targetId: string | null = null;

      if (!focused) {
        targetId = direction > 0 ? ids[0] ?? null : ids[ids.length - 1] ?? null;
      } else {
        const currentIdx = ids.indexOf(focused);
        if (currentIdx === -1) {
          targetId = direction > 0 ? ids[0] ?? null : ids[ids.length - 1] ?? null;
        } else {
          const newIdx = Math.max(0, Math.min(ids.length - 1, currentIdx + direction));
          if (newIdx !== currentIdx) {
            targetId = ids[newIdx];
          }
        }
      }

      extendTo(targetId);
    },
    [extendTo, getVisibleQuoteIds],
  );

  /**
   * Shift+arrow — extend along the geometry, so it tracks exactly where a bare
   * arrow would have gone. Sharing `getSpatialTarget` with `moveFocusSpatial`
   * is what stops the two from disagreeing about which quote is "down".
   */
  const handleShiftMoveSpatial = useCallback(
    (direction: Direction) => {
      extendTo(getSpatialTarget(focusedIdRef.current, direction));
    },
    [extendTo, getSpatialTarget],
  );

  // ── Keydown handler ─────────────────────────────────────────────────

  useEffect(() => {
    const handleKeydown = (e: KeyboardEvent) => {
      const key = e.key;

      // A bare-key shortcut must not fire as part of a ⌘/Ctrl/⌥ chord. Each
      // handler below matched on `key` alone, so ⌘S starred the focused quote
      // *and* opened Save Page, ⌘X toggled selection alongside Cut, and any
      // future chord landing on one of these letters would have doubled up
      // silently. The isEditing() guard doesn't help: the chords that collide
      // are most wanted just after an edit commits, when isEditing() is false.
      //
      // ⌥ is belt-and-braces on a Mac — ⌥s arrives as "ß", so it never matches
      // — but it costs nothing and keeps the rule one clause rather than two.
      // Shift is deliberately absent: Shift+j/k is a real binding.
      const bare = !e.metaKey && !e.ctrlKey && !e.altKey;

      // Ctrl+Shift+P — toggle responsive playground (dev-only). The store is
      // imported on use so the dev playground stays off first paint.
      if (key === "P" && e.ctrlKey && e.shiftKey) {
        e.preventDefault();
        void import("../contexts/PlaygroundStore").then((m) => m.togglePlayground());
        return;
      }

      // Ctrl+Shift+U — toggle playground HUD (dev-only)
      if (key === "U" && e.ctrlKey && e.shiftKey) {
        e.preventDefault();
        void import("../contexts/PlaygroundStore").then((m) => m.toggleHUD());
        return;
      }

      // ⌘, / Ctrl+, — toggle settings modal
      if (key === "," && (e.metaKey || e.ctrlKey) && !isEditing()) {
        e.preventDefault();
        onToggleSettings?.();
        return;
      }

      // Escape — cascade: close modal → close overlay → clear search → clear selection → clear focus
      if (key === "Escape") {
        // An open toolbar menu (Export, Display) closes itself on this key
        // (useDropdown); the same press must not also clear the search, the
        // selection or the cursor behind it.
        if (document.querySelector('[role="menu"]')) return;
        if (settingsModalOpenRef.current) {
          e.preventDefault();
          onToggleSettings?.();
          return;
        }
        if (helpModalOpenRef.current) {
          e.preventDefault();
          onToggleHelp();
          return;
        }
        if (tocModeRef.current === "overlay") {
          e.preventDefault();
          closeToc();
          return;
        }
        if (soloTagRef.current !== null) {
          e.preventDefault();
          exitSoloMode(setTagFilter);
          return;
        }
        if (clearSearch()) {
          e.preventDefault();
          return;
        }
        // On a lens that hosts the cards (Screens, Discussion), only a cursor or selection on a
        // card it shows claims the key: one left behind on Quotes cannot be seen there, and
        // clearing it would spend the press while the lens's own Esc (Discussion's question
        // focus) waits for a second one (review, 19 Oct 2026).
        const path = locationRef.current.pathname;
        const hosted = onQuoteLens(path) && !pathMatches(path, "/report/quotes");
        if ((hosted ? scopedSelection() : selectedIdsRef.current).size > 0) {
          e.preventDefault();
          clearSelection();
          return;
        }
        if (hosted ? scopedFocus() : focusedIdRef.current) {
          e.preventDefault();
          setFocus(null);
          return;
        }
        return;
      }

      // ? — toggle help modal (when not editing)
      if (key === "?" && !isEditing()) {
        e.preventDefault();
        onToggleHelp();
        return;
      }

      // Don't intercept other keys while editing or modal is open
      if (isEditing()) return;
      if (helpModalOpenRef.current) return;
      if (settingsModalOpenRef.current) return;

      // ⌘A / Ctrl+A — select all visible quotes (the lenses of quote cards: Quotes, Screens, Discussion).
      // Preempts the browser's native "select all text" so ⌘A acts on
      // quotes as objects (ready to star/hide/tag), not on page text. On
      // other tabs (e.g. transcripts) native text select-all is left intact.
      // In the desktop app this path is unreached — BristlenoseWebView
      // intercepts ⌘A in performKeyEquivalent and routes it via the menu
      // bridge instead (the main menu's Select All would otherwise win).
      if (key === "a" && (e.metaKey || e.ctrlKey) && !e.shiftKey && !e.altKey) {
        // Every lens of quote cards: Quotes, and Screens over the cards its board shows.
        if (onQuoteLens(locationRef.current.pathname) && getVisibleQuoteIds().length > 0) {
          e.preventDefault();
          selectAll();
          return;
        }
      }

      // ⌘C / Ctrl+C — copy the selected quotes' text, matching "Copy Quotes ▸
      // Selected" from the export menu. Object selection isn't a text
      // selection, so native copy would grab nothing after ⌘A — this makes ⌘C
      // the natural next step. Only hijacks when quotes are object-selected on
      // the Quotes tab; with no selection, native copy is left intact so
      // ordinary text drag-copy still works. Routes through the same
      // bn:menu-action path AppLayout uses for the native menu, so browser and
      // desktop copy identically. In the desktop app this keydown is unreached
      // — BristlenoseWebView claims ⌘C in performKeyEquivalent and dispatches
      // the same menu action (the main menu's Copy would otherwise win).
      if (key === "c" && (e.metaKey || e.ctrlKey) && !e.shiftKey && !e.altKey) {
        if (
          pathMatches(locationRef.current.pathname, "/report/quotes") &&
          selectedIdsRef.current.size > 0
        ) {
          e.preventDefault();
          window.dispatchEvent(
            new CustomEvent("bn:menu-action", {
              detail: { action: "copyQuotes", payload: { scope: "selected" } },
            }),
          );
          return;
        }
      }

      // [ — toggle TOC sidebar (quotes, codebook, analysis; sessions in the
      // browser only — embedded removed the Sessions left panel in favour of
      // the native switcher popover, and toggling a panel that isn't there
      // would flip the store flag with no pixels to show for it)
      if (key === "[" && bare) {
        const loc = locationRef.current.pathname;
        // The Discussion lens's guide keeps its own setting (guidePanel.ts).
        if (pathMatches(loc, "/report/discussion")) {
          e.preventDefault();
          toggleDiscussionGuide();
          return;
        }
        // So does the Screens lens's navigator (navPanel.ts).
        if (pathMatches(loc, "/report/screens")) {
          e.preventDefault();
          toggleScreensNav();
          return;
        }
        const onSessions = loc.startsWith("/report/sessions");
        if (
          pathMatches(loc, "/report/quotes") ||
          pathMatches(loc, "/report/codebook") ||
          // `pathMatches` is exact-or-trailing-slash, so codebook-v2 needs its
          // own arm — the v2 lens has the same left panel and the same key.
          pathMatches(loc, "/report/codebook-v2") ||
          pathMatches(loc, "/report/signals") ||
          (onSessions && !isEmbedded())
        ) {
          e.preventDefault();
          sidebarAnimations.toggleToc();
          return;
        }
      }

      // ] — toggle tag sidebar (quotes tab only)
      if (key === "]" && bare) {
        if (pathMatches(locationRef.current.pathname, "/report/quotes")) {
          e.preventDefault();
          sidebarAnimations.toggleTags();
          return;
        }
      }

      // \ or ⌘. / Ctrl+. — toggle both sidebars (quotes tab only).
      // `§` is an ISO-layout alias: it's the unmodified top-left key on Apple
      // British and the closest thing a Mac has to Photoshop's Tab. It stays a
      // web-layer alias rather than the advertised binding because US ANSI has
      // no § key at all (⌥6) — the menu advertises ⌘⌥\, which everyone has.
      if (
        ((key === "\\" || key === "§") && bare) ||
        (key === "." && (e.metaKey || e.ctrlKey))
      ) {
        if (pathMatches(locationRef.current.pathname, "/report/quotes")) {
          e.preventDefault();
          sidebarAnimations.toggleBoth();
          return;
        }
      }

      // m — toggle heatmap inspector panel (analysis tab only)
      if (key === "m" && bare) {
        if (pathMatches(locationRef.current.pathname, "/report/signals")) {
          e.preventDefault();
          toggleInspector();
          return;
        }
      }

      // z — focus mode (Quotes and Signals lenses)
      //
      // Sits ABOVE the Quotes-lens gate below because it is live on Signals
      // too. Needs no focused or selected quote (it's a view state, not a
      // quote mutation), but does need a route guard the sibling bare keys
      // don't:
      //
      // 1. Modifiers, via the shared `bare` predicate — ⌘Z is Undo, and the
      //    report has inline quote/heading/name editing. This was the first
      //    handler to need the guard, and for a while the only one with it.
      // 2. Route. The recede transform is defined for the Quotes and Signals
      //    lenses (templates/focus-mode.css); the native View-menu twin dims
      //    elsewhere, and the two must agree or the menu says "unavailable"
      //    while the key still works.
      if (key === "z" && bare) {
        if (
          pathMatches(locationRef.current.pathname, "/report/quotes") ||
          pathMatches(locationRef.current.pathname, "/report/signals")
        ) {
          e.preventDefault();
          toggleFocusMode();
          return;
        }
      }

      // / — focus search (the GitHub / Gmail key). In the Mac app the field is
      // the native toolbar capsule and the web SearchBox is not rendered, so
      // `.search-input` is absent and focusSearchInput() would do nothing: ask
      // the shell instead, which focuses it as ⌘F does. The capsule is live on
      // Quotes only (MenuCommands' `canSearch`), so elsewhere the key is left alone.
      if (key === "/" && bare) {
        if (isEmbedded()) {
          if (!pathMatches(locationRef.current.pathname, "/report/quotes")) return;
          e.preventDefault();
          postProjectAction("focus-search");
          return;
        }
        e.preventDefault();
        focusSearchInput();
        return;
      }

      // Everything below acts on quotes — movement, selection, and the
      // per-quote actions. Gate the lot on the Quotes lens.
      //
      // Focus is a *logical* cursor that deliberately survives scrolling and
      // route changes, so without this guard the quote keys stay live on every
      // other lens: `j`/arrows preventDefault the page scroll on Transcripts
      // and Analysis, and `s`/`h` mutate whichever quote was focused before
      // the user navigated away — one they can no longer see. The keys that
      // legitimately work off-lens (`/`, `?`, Escape, `[`, `]`, `\`, `m`, and
      // the ⌘A/⌘C traps) all sit above this line and carry their own routing.
      if (!onQuoteLens(locationRef.current.pathname)) return;
      // The Screens lens owns its arrow keys — ↑/↓ another screen, ←/→ another version
      // (ScreensLens.tsx). Everything below, j/k and ⇧J/K included, works there as it does here,
      // over the board's reading order, which the lens registers as its visible quotes.
      if (pathMatches(locationRef.current.pathname, "/report/screens") && ARROW_DIRECTIONS[key]) {
        return;
      }

      // Arrows — geometric movement, measured off the laid-out grid.
      //
      // Split from j/k because the quote grid is multi-column `auto-fill` that
      // upgrades to masonry (`grid-lanes`), so the next quote in DOM order
      // renders to the *right*. An arrow bound to DOM order therefore pointed
      // somewhere it didn't draw, and ←/→ did nothing at all.
      const arrowDirection = ARROW_DIRECTIONS[key];
      if (arrowDirection) {
        // A focused control that already claimed this key owns it. The live
        // case is the sidebar resize separator (role="separator", ←/→ in
        // useDragResize), which calls preventDefault but not stopPropagation
        // — so before this guard, one ArrowLeft resized the sidebar *and*
        // moved the quote cursor *and* scrolled the page. Scoped to the arrow
        // block rather than the top of the handler: hoisting it would quietly
        // rewrite the Escape cascade and the ⌘A/⌘C traps too.
        if (e.defaultPrevented) return;

        if (e.shiftKey) {
          // Extending at an edge is still a claim — the selection changed
          // even when focus didn't.
          e.preventDefault();
          handleShiftMoveSpatial(arrowDirection);
          return;
        }
        // Only claim the key if the cursor actually moved. At the edge of the
        // grid, on an empty search result, or before the islands have
        // registered, an unconditional preventDefault left the arrows dead —
        // page scroll lost with nothing gained.
        if (moveFocusSpatial(arrowDirection)) e.preventDefault();
        return;
      }

      // Shift+j/k — extend selection along DOM order. A real keyboard reports
      // Shift+j as "J", so match the letter in either case: matching only "j"
      // meant ⇧J/K never fired from a keyboard (only from synthetic events).
      if ((key === "j" || key === "k" || key === "J" || key === "K") && e.shiftKey && bare) {
        e.preventDefault();
        handleShiftMove(key.toLowerCase() === "j" ? 1 : -1);
        return;
      }

      // j/k — the DOM-order list cursor (Gmail / GitHub / Linear lineage).
      // Deliberately *not* geometric: these mean "next item in reading order"
      // whatever the layout, and they're what the native Quotes menu's
      // Next/Previous Quote drive. Two coherent models, not one compromised
      // one — in a single column they coincide.
      if ((key === "j" || key === "k") && bare) {
        e.preventDefault();
        moveFocus(key === "j" ? 1 : -1);
        return;
      }

      // x — toggle selection on focused quote
      if (key === "x" && bare && scopedFocus()) {
        const f = scopedFocus()!;
        e.preventDefault();
        toggleSelection(f);
        if (!anchorIdRef.current) setAnchor(f);
        return;
      }

      // h — hide
      if (key === "h" && bare) {
        if (scopedSelection().size > 0 || scopedFocus()) {
          e.preventDefault();
          handleHide();
          return;
        }
      }

      // s — star
      if (key === "s" && bare) {
        if (scopedSelection().size > 0 || scopedFocus()) {
          e.preventDefault();
          handleStar();
          return;
        }
      }

      // n — in or out of the notebook, like s (docs/design-notebook.md §1 ruling 6).
      if (key === "n" && bare && featureFlags.notebook && !isExportMode()) {
        const focused = scopedFocus();
        const selected = scopedSelection();
        const targets = selected.size > 0 ? Array.from(selected) : focused ? [focused] : [];
        if (targets.length > 0) {
          e.preventDefault();
          toggleNotebookFor(targets, storeRef.current.quotes);
          return;
        }
      }

      // t — add tag
      if (key === "t" && bare && scopedFocus()) {
        e.preventDefault();
        handleTagOpen();
        return;
      }

      // r — repeat last tag (quick-apply to focused/selected quotes)
      if (key === "r" && bare && (scopedFocus() || scopedSelection().size > 0)) {
        e.preventDefault();
        handleQuickApply();
        return;
      }

      // Enter — play video. Not when a control has the keyboard: Enter is that control's own
      // press (a guide row, a question, a session's lead-in on Discussion; a card's own star), and
      // claiming it here cancelled the press and played a card instead (review, 19 Oct 2026).
      if (key === "Enter" && scopedFocus()) {
        const t = e.target;
        if (t instanceof Element && t.closest('button, a[href], [role="button"], [role="radio"], [role="link"]')) return;
        e.preventDefault();
        handlePlay();
        return;
      }
    };

    // ── Background click → clear focus/selection ─────────────────────
    const handleBackgroundClick = (e: MouseEvent) => {
      const target = e.target as HTMLElement;
      const inQuote = target.closest("blockquote.quote-card");
      const inToolbar = target.closest(".toolbar, header, nav, .toc, .help-overlay");
      // If click was on a quote card, QuoteCard's onClick handles it.
      // Note: closest() walks *up* — descendant selectors don't work.
      if (inQuote) return;
      // If click was on toolbar/header/nav/modal, ignore
      if (inToolbar) return;
      // Clear focus and selection (like Finder)
      clearSelection();
      setFocus(null);
    };

    // ── Menu action handler (native menu bar → bridge) ────────────────
    const handleMenuAction = (e: Event) => {
      const { action } = (e as CustomEvent).detail;
      // Mirror the keydown path's lens gate — see QUOTE_SCOPED_MENU_ACTIONS.
      if (QUOTE_SCOPED_MENU_ACTIONS.has(action) && !onQuoteLens(locationRef.current.pathname)) {
        return;
      }
      switch (action) {
        case "star":
          handleStar();
          break;
        case "toggleNotebook": {
          // Quotes ▸ Add to / Remove from Notebook: what `n` does (§13).
          if (!featureFlags.notebook || isExportMode()) break;
          const focused = scopedFocus();
          const selected = scopedSelection();
          toggleNotebookFor(selected.size > 0 ? Array.from(selected) : focused ? [focused] : [], storeRef.current.quotes);
          break;
        }
        case "showInNotebook": {
          // Quotes ▸ Show in Notebook: the lens, with the focused quote's block selected.
          const fid = scopedFocus();
          if (fid && featureFlags.notebook) navigate(`/report/notebook/#quote=${encodeURIComponent(fid)}`);
          break;
        }
        case "hide":
          handleHide();
          break;
        case "addTag":
          handleTagOpen();
          break;
        case "applyLastTag":
          handleQuickApply();
          break;
        case "playPause":
          sendCommand("playPause");
          break;
        case "skipForward5":
          sendCommand("skipRelative", { seconds: 5 });
          break;
        case "skipBack5":
          sendCommand("skipRelative", { seconds: -5 });
          break;
        case "skipForward30":
          sendCommand("skipRelative", { seconds: 30 });
          break;
        case "skipBack30":
          sendCommand("skipRelative", { seconds: -30 });
          break;
        case "speedUp":
          sendCommand("speedStep", { delta: 0.25 });
          break;
        case "slowDown":
          sendCommand("speedStep", { delta: -0.25 });
          break;
        case "normalSpeed":
          sendCommand("setSpeed", { rate: 1 });
          break;
        case "volumeUp":
          sendCommand("volumeStep", { delta: 0.1 });
          break;
        case "volumeDown":
          sendCommand("volumeStep", { delta: -0.1 });
          break;
        case "mute":
          sendCommand("toggleMute");
          break;
        case "pictureInPicture":
          sendCommand("togglePip");
          break;
        case "fullscreen":
          sendCommand("toggleFullscreen");
          break;
        case "toggleSubtitles":
          toggleSubtitlePref("playerSubtitles");
          break;
        case "toggleBurnSubtitles":
          toggleSubtitlePref("burnSubtitles");
          break;
        case "nextQuote":
          moveFocus(1);
          break;
        case "previousQuote":
          moveFocus(-1);
          break;
        case "extendSelectionDown":
          handleShiftMove(1);
          break;
        case "extendSelectionUp":
          handleShiftMove(-1);
          break;
        case "toggleSelection": {
          const f = scopedFocus();
          if (f) {
            toggleSelection(f);
            if (!anchorIdRef.current) setAnchor(f);
          }
          break;
        }
        case "selectAllQuotes":
          selectAll();
          break;
        case "clearSelection":
          clearSelection();
          break;
        // A context-menu item, or a new window arriving at its place (utils/contextPlace): go to
        // the path, or scroll to the heading already showing, then play there when asked.
        case "goToPlace": {
          const p = (e as CustomEvent).detail.payload as
            | { path?: string; anchor?: string; play?: { key: string; seconds: number } | null }
            | undefined;
          const here = p?.anchor ? document.getElementById(p.anchor) : null;
          if (here) scrollToLand(here, "start");
          else if (p?.path) navigate(p.path);
          const play = p?.play;
          if (play) {
            void whenVideoMapLoaded().then(() => {
              if (!hasRecording(play.key)) console.warn("[goToPlace] no recording to play for", play.key);
              else seekTo(play.key, play.seconds);
            });
          }
          break;
        }
        case "revealInTranscript": {
          // Where the card's own speaker link lands (QuoteCard `transcriptHref`): the quote's
          // session, at its timecode. Read from the store, which every quote lens fills — not the
          // card's DOM, which carries the participant code and no anchor (R68).
          const fid = scopedFocus();
          const q = fid ? storeRef.current.quotes.find((x) => x.dom_id === fid) : undefined;
          if (q) navigate(`/report/sessions/${q.session_id}#t-${Math.floor(q.start_timecode)}`);
          break;
        }
        case "openTranscriptInNewWindow": {
          // The same place, in a new window of this study, as the card's right-click offers.
          const fid = scopedFocus();
          const q = fid ? storeRef.current.quotes.find((x) => x.dom_id === fid) : undefined;
          const place = q ? momentPlace("navigate", q.session_id, q.start_timecode, null) : null;
          if (place) postOpenInNewWindow(place, false);
          break;
        }
      }
    };

    // ── Right-click → tell the Mac app what is under the pointer ──────
    // Capture phase, and never cancelled: WebKit builds the menu, the app edits it. A quote card
    // body under the pointer becomes the one its Star, Hide and Add Tag… act on, keeping a
    // selection it lands inside. A link in the card (its timecode, its badge) gets the link's
    // menu, which acts on no card, so focus and selection stay as they were.
    const handleContextMenu = (e: MouseEvent) => {
      const target = e.target instanceof Element ? e.target : null;
      const read = readContextTarget(
        target, ++contextSeq, locationRef.current.pathname, hasRecording,
      );
      if (read.card && !read.place) {
        const domId = read.card.domId;
        const inSelection = selectedIdsRef.current.has(domId);
        if (!inSelection && selectedIdsRef.current.size > 0) clearSelection();
        setFocus(domId, { scroll: false });
        // The selection as Star will see it: the refs still hold the old one until React
        // re-renders, so it is settled here rather than read back.
        const selection = inSelection ? scopedSelection() : new Set<string>();
        read.card.unstar = starActionIsUnstar(selection, domId, storeRef.current.starred);
        read.card.count = selection.size;
        // The notebook, as each card's own button shows it (its answer stands for a
        // change made here before the quotes load hears of it).
        // A selected quote the lens isn't drawing (filtered out meanwhile) goes by the
        // quotes load, as the action itself does (found by review).
        const inNotebook = (id: string) => {
          const btn = document.getElementById(id)?.querySelector(".notebook-btn");
          return btn ? btn.classList.contains("in-notebook") : !!storeRef.current.quotes.find((q) => q.dom_id === id)?.in_notebook;
        };
        if (target instanceof Element && target.closest("blockquote.quote-card")?.querySelector(".notebook-btn")) {
          const targets = selection.size > 0 ? Array.from(selection) : [domId];
          read.card.notebook = { removes: targets.every(inNotebook), here: inNotebook(domId) };
        }
        // A window only reading the notebook offers no Remove (found by review).
        if (read.card.inNotebookLens && target instanceof Element
            && target.closest(".bn-nb-doc")?.getAttribute("contenteditable") === "false") {
          delete read.card.notebook;
        }
      }
      // The notebook's blocks: the page builds their whole menu (the app draws it).
      const blocks = (e as BlockMenuEvent).bnBlocks;
      if (blocks) read.blocks = blocks;
      postContextTarget(read);
    };
    const contextMenuListens = isEmbedded();

    document.addEventListener("keydown", handleKeydown);
    document.addEventListener("click", handleBackgroundClick);
    window.addEventListener("bn:menu-action", handleMenuAction);
    if (contextMenuListens) document.addEventListener("contextmenu", handleContextMenu, true);

    // Track editing state transitions for the native bridge.
    // focusin/focusout bubble (unlike focus/blur), so a single document
    // listener catches all input focus transitions.
    let wasEditing = false;
    const embedded = isEmbedded();

    const handleFocusChange = () => {
      const nowEditing = isEditing();
      if (nowEditing && !wasEditing) {
        postEditingStarted(document.activeElement?.tagName ?? "unknown");
        wasEditing = true;
      } else if (!nowEditing && wasEditing) {
        postEditingEnded();
        wasEditing = false;
      }
    };

    // Focus events alone miss the commonest way an edit ends. Enter on a
    // quote edit unmounts the focused contenteditable, and a heading editor
    // drops `contenteditable` from the element that keeps focus — WebKit
    // fires no focusout for either. Native then believed the researcher was
    // still typing, hid Edit ▸ Undo and left ⌘Z to WebKit's text undo, so a
    // committed quote edit could not be undone from the menu or the key.
    // Re-check on those two DOM changes; the check is two property reads.
    const editingObserver = embedded ? new MutationObserver(handleFocusChange) : null;

    if (embedded) {
      document.addEventListener("focusin", handleFocusChange);
      document.addEventListener("focusout", handleFocusChange);
      editingObserver?.observe(document.body, {
        childList: true,
        subtree: true,
        attributes: true,
        attributeFilter: ["contenteditable"],
      });
    }

    return () => {
      document.removeEventListener("keydown", handleKeydown);
      document.removeEventListener("click", handleBackgroundClick);
      window.removeEventListener("bn:menu-action", handleMenuAction);
      if (contextMenuListens) document.removeEventListener("contextmenu", handleContextMenu, true);
      editingObserver?.disconnect();
      if (embedded) {
        document.removeEventListener("focusin", handleFocusChange);
        document.removeEventListener("focusout", handleFocusChange);
      }
    };
  }, [
    scopedFocus,
    scopedSelection,
    onToggleHelp,
    onToggleSettings,
    clearSearch,
    clearSelection,
    setFocus,
    navigate,
    focusSearchInput,
    handleShiftMove,
    handleShiftMoveSpatial,
    moveFocus,
    moveFocusSpatial,
    toggleSelection,
    selectAll,
    getVisibleQuoteIds,
    setAnchor,
    handleHide,
    handleStar,
    handleTagOpen,
    handleQuickApply,
    handlePlay,
    sendCommand,
    seekTo,
  ]);
}
