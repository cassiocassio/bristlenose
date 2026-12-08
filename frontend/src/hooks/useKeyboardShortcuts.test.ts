/**
 * Tests for useKeyboardShortcuts — key dispatch, guards, bulk actions.
 *
 * These tests exercise the hook through the full provider tree
 * (PlayerProvider + FocusProvider + Router) and verify keydown
 * events dispatch correct actions.
 */

import { renderHook, act } from "@testing-library/react";
import { createElement, useState, useCallback, Fragment, type ReactNode } from "react";
import { createMemoryRouter, RouterProvider } from "react-router-dom";
import { FocusProvider, useFocus } from "../contexts/FocusContext";
import { PlayerProvider } from "../contexts/PlayerContext";
import {
  resetStore,
  useQuotesStore,
  addTag,
  getLastUsedTag,
  addSearchToken,
  getQuotesSnapshot,
  setSearchQuery,
  initFromQuotes,
} from "../contexts/QuotesContext";
import { tagToken } from "../utils/searchTokens";
import { resetSidebarStore } from "../contexts/SidebarStore";
import { resetInspectorStore } from "../contexts/InspectorStore";
import { isFocusMode, _resetFocusMode } from "../contexts/FocusModeStore";
import { useKeyboardShortcuts } from "./useKeyboardShortcuts";
import { patchTags } from "../utils/api";

// The notebook's toggle loads on use; here it records what it was asked.
const nbToggle = vi.hoisted(() => ({ toggleInNotebook: vi.fn(async () => {}) }));
vi.mock("../islands/notebook/NotebookToggle", () => nbToggle);

// Mock API calls (addTag calls patchTags internally).
vi.mock("../utils/api", () => ({
  toastSaveFailed: vi.fn(),
  apiGet: vi.fn().mockResolvedValue({ video_map: {} }),
  patchHidden: vi.fn(() => Promise.resolve()),
  patchStarred: vi.fn(() => Promise.resolve()),
  patchEdits: vi.fn(() => Promise.resolve()),
  patchTags: vi.fn(() => Promise.resolve()),
  patchDeletedBadges: vi.fn(() => Promise.resolve()),
  acceptProposal: vi.fn().mockResolvedValue(undefined),
  denyProposal: vi.fn().mockResolvedValue(undefined),
}));

// Mock embedded detection — default false (browser); flip per-test. The house
// pattern (SidebarLayout.test.tsx): mock the module, never toggle the global —
// isEmbedded() memoises on first call.
let mockEmbedded = false;
vi.mock("../utils/embedded", () => ({
  isEmbedded: () => mockEmbedded,
}));

/**
 * Consumer component that exposes focus context + installs keyboard shortcuts.
 */
function TestConsumer({
  onHelpToggle,
  captureCtx,
}: {
  onHelpToggle?: () => void;
  captureCtx: (ctx: ReturnType<typeof useFocus>) => void;
}) {
  const ctx = useFocus();
  captureCtx(ctx);

  const [helpOpen, setHelpOpen] = useState(false);
  const toggleHelp = useCallback(() => {
    setHelpOpen((prev) => !prev);
    onHelpToggle?.();
  }, [onHelpToggle]);

  useKeyboardShortcuts({
    helpModalOpen: helpOpen,
    onToggleHelp: toggleHelp,
  });

  return null;
}

function renderWithProviders(
  onHelpToggle?: () => void,
  initialRoute = "/report/quotes/",
) {
  let ctx: ReturnType<typeof useFocus> | null = null;

  function Wrapper() {
    return createElement(
      PlayerProvider,
      null,
      createElement(
        FocusProvider,
        null,
        createElement(TestConsumer, {
          onHelpToggle,
          captureCtx: (c: ReturnType<typeof useFocus>) => {
            ctx = c;
          },
        }),
      ),
    );
  }

  const routePath = initialRoute.replace(/\/$/, "") || "/report/quotes";
  // The catch-all lets a test follow a navigation away from the lens (Reveal in
  // Transcript) and read where it landed from `router.state.location`.
  const routes = [
    { path: routePath, element: createElement(Wrapper) },
    { path: "*", element: null },
  ];
  const router = createMemoryRouter(routes, {
    initialEntries: [initialRoute],
  });

  // ONE render for the whole harness. `RouterProvider` does not render its
  // children, so the router tree and the store hook have to be siblings under
  // a fragment rather than nested. Mounting the router twice (the shape this
  // replaced) installed `useKeyboardShortcuts`' document keydown listener
  // twice, so every bare-key handler ran twice per dispatch and post-keypress
  // state was unobservable — a toggle always flipped back. It also left the
  // first tree mounted after `unmount()`, since only the second render's
  // teardown was returned.
  const result = renderHook(() => useQuotesStore(), {
    wrapper: ({ children }: { children: ReactNode }) =>
      createElement(
        Fragment,
        null,
        createElement(RouterProvider, { router }),
        children,
      ),
  });

  return {
    getCtx: () => ctx!,
    storeResult: result,
    unmount: result.unmount,
    router,
  };
}

/**
 * Give the named quotes real boxes, and return a teardown.
 *
 * jsdom reports every `getBoundingClientRect()` as zero, which `readCardRects`
 * correctly reads as "not laid out" and drops — so a test of the geometric
 * path has to supply geometry or it silently exercises the fallback instead.
 * `scrollIntoView` is stubbed because jsdom doesn't implement it and `setFocus`
 * calls it on the next frame.
 */
function layout(boxes: Record<string, { x: number; y: number }>) {
  const els: HTMLElement[] = [];
  for (const [id, { x, y }] of Object.entries(boxes)) {
    const el = document.createElement("blockquote");
    el.id = id;
    el.getBoundingClientRect = () =>
      ({
        left: x, top: y, width: 200, height: 100,
        right: x + 200, bottom: y + 100, x, y,
        toJSON: () => ({}),
      }) as DOMRect;
    el.scrollIntoView = () => {};
    document.body.appendChild(el);
    els.push(el);
  }
  return () => els.forEach((el) => el.remove());
}

function pressKey(key: string, options: Partial<KeyboardEventInit> = {}) {
  const event = new KeyboardEvent("keydown", {
    key,
    bubbles: true,
    cancelable: true,
    ...options,
  });
  document.dispatchEvent(event);
  // Returned so callers can assert on `defaultPrevented` — the only way to
  // tell "the handler declined this key" from "the handler ran and no state
  // happened to change", which is exactly the off-lens case.
  return event;
}

// ── Tests ────────────────────────────────────────────────────────────────

describe("useKeyboardShortcuts", () => {
  beforeEach(() => {
    resetStore();
    resetSidebarStore();
    resetInspectorStore();
    document.body.innerHTML = "";
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  describe("editing guard", () => {
    it("ignores keys when an input is focused", () => {
      const input = document.createElement("input");
      document.body.appendChild(input);
      input.focus();

      const { getCtx, unmount } = renderWithProviders();
      act(() => {
        getCtx().registerVisibleQuoteIds("test", ["q-1"]);
      });

      pressKey("j");
      expect(getCtx().focusedId).toBeNull();

      unmount();
    });

    it("ignores keys when a textarea is focused", () => {
      const textarea = document.createElement("textarea");
      document.body.appendChild(textarea);
      textarea.focus();

      const { getCtx, unmount } = renderWithProviders();
      act(() => {
        getCtx().registerVisibleQuoteIds("test", ["q-1"]);
      });

      pressKey("j");
      expect(getCtx().focusedId).toBeNull();

      unmount();
    });

    it("ignores keys when contenteditable is focused", () => {
      const div = document.createElement("div");
      div.contentEditable = "true";
      document.body.appendChild(div);
      div.focus();

      const { getCtx, unmount } = renderWithProviders();
      act(() => {
        getCtx().registerVisibleQuoteIds("test", ["q-1"]);
      });

      pressKey("j");
      expect(getCtx().focusedId).toBeNull();

      unmount();
    });
  });

  describe("navigation", () => {
    it("j focuses first quote when no focus", () => {
      const { getCtx, unmount } = renderWithProviders();
      act(() => {
        getCtx().registerVisibleQuoteIds("test", ["q-1", "q-2"]);
      });

      act(() => pressKey("j"));
      expect(getCtx().focusedId).toBe("q-1");

      unmount();
    });

    it("k focuses last quote when no focus", () => {
      const { getCtx, unmount } = renderWithProviders();
      act(() => {
        getCtx().registerVisibleQuoteIds("test", ["q-1", "q-2"]);
      });

      act(() => pressKey("k"));
      expect(getCtx().focusedId).toBe("q-2");

      unmount();
    });

    it("arrows decline the key when nothing is measurable", () => {
      // jsdom's zero rects are the same shape as a grid that hasn't laid out
      // yet. Entering from the *registry* here is what let the arrow hand
      // focus back to an unmeasurable card forever — so the right answer is
      // to move nothing AND leave the page scroll alone.
      const { getCtx, unmount } = renderWithProviders();
      act(() => {
        getCtx().registerVisibleQuoteIds("test", ["q-1", "q-2"]);
      });

      let event!: KeyboardEvent;
      act(() => {
        event = pressKey("ArrowDown");
      });
      expect(getCtx().focusedId).toBeNull();
      expect(event.defaultPrevented).toBe(false);

      unmount();
    });

    it("arrows enter at reading-order start/end once the grid is laid out", () => {
      const { getCtx, unmount } = renderWithProviders();
      const cleanup = layout({ "q-1": { x: 0, y: 0 }, "q-2": { x: 0, y: 200 } });
      act(() => {
        getCtx().registerVisibleQuoteIds("test", ["q-1", "q-2"]);
      });

      act(() => pressKey("ArrowDown"));
      expect(getCtx().focusedId).toBe("q-1");

      act(() => pressKey("Escape"));
      act(() => pressKey("ArrowUp"));
      expect(getCtx().focusedId).toBe("q-2");

      cleanup();
      unmount();
    });
  });

  // The arrows are geometric and j/k are DOM order. In one column they agree,
  // which is why the split went unnoticed for so long — so every test here
  // lays out TWO lanes, where DOM order and geometry genuinely disagree.
  //
  //   lane 0      lane 1
  //   q-1         q-2
  //   q-3
  //
  // DOM order is q-1, q-2, q-3. From q-1: `j` → q-2 (to the right), `↓` → q-3.
  describe("arrows are geometric, j/k are DOM order", () => {
    const TWO_LANES = { "q-1": { x: 0, y: 0 }, "q-2": { x: 300, y: 0 }, "q-3": { x: 0, y: 200 } };

    function start() {
      const h = renderWithProviders();
      const cleanup = layout(TWO_LANES);
      act(() => {
        h.getCtx().registerVisibleQuoteIds("test", ["q-1", "q-2", "q-3"]);
        h.getCtx().setFocus("q-1", { scroll: false });
      });
      return { ...h, done: () => { cleanup(); h.unmount(); } };
    }

    it("ArrowDown moves down the lane, not to the next quote in DOM order", () => {
      const { getCtx, done } = start();
      act(() => pressKey("ArrowDown"));
      expect(getCtx().focusedId).toBe("q-3");
      done();
    });

    it("ArrowRight crosses into the next lane", () => {
      const { getCtx, done } = start();
      act(() => pressKey("ArrowRight"));
      expect(getCtx().focusedId).toBe("q-2");
      done();
    });

    it("ArrowLeft comes back", () => {
      const { getCtx, done } = start();
      act(() => pressKey("ArrowRight"));
      act(() => pressKey("ArrowLeft"));
      expect(getCtx().focusedId).toBe("q-1");
      done();
    });

    it("ArrowRight does nothing at the last lane — no wrap", () => {
      const { getCtx, done } = start();
      act(() => pressKey("ArrowRight"));
      act(() => pressKey("ArrowRight"));
      expect(getCtx().focusedId).toBe("q-2");
      done();
    });

    it("j still follows DOM order across lanes", () => {
      const { getCtx, done } = start();
      act(() => pressKey("j"));
      expect(getCtx().focusedId).toBe("q-2");
      done();
    });

    it("Shift+ArrowDown extends along the geometry, matching the bare arrow", () => {
      const { getCtx, done } = start();
      act(() => pressKey("ArrowDown", { shiftKey: true }));
      expect(getCtx().focusedId).toBe("q-3");
      expect([...getCtx().selectedIds].sort()).toEqual(["q-1", "q-3"]);
      done();
    });

    it("does not claim the key at the edge of the grid — page scroll survives", () => {
      const { getCtx, done } = start();
      // q-1 is top-left; there is nothing above it.
      let event!: KeyboardEvent;
      act(() => {
        event = pressKey("ArrowUp");
      });
      expect(getCtx().focusedId).toBe("q-1");
      expect(event.defaultPrevented).toBe(false);
      done();
    });

    it("declines an arrow another control already claimed", () => {
      // The sidebar resize separator handles ←/→ with preventDefault but no
      // stopPropagation, so before the guard one keypress resized the sidebar
      // *and* moved the quote cursor *and* scrolled the page.
      const { getCtx, done } = start();
      act(() => {
        const event = new KeyboardEvent("keydown", {
          key: "ArrowRight",
          bubbles: true,
          cancelable: true,
        });
        event.preventDefault(); // what useDragResize already did
        document.dispatchEvent(event);
      });
      expect(getCtx().focusedId).toBe("q-1");
      done();
    });

    it("Shift+arrow recovers from an unmeasurable cursor instead of stalling on it", () => {
      // Both callers share the recovery, not just the scorer. When only
      // moveFocusSpatial had it, Shift+arrow on an unmeasurable cursor
      // selected the invisible quote and *stayed put* — every subsequent
      // press repeating it. Now the cursor recovers to a real quote.
      //
      // Known residual, deliberately not asserted away: the stale cursor is
      // still seeded into the selection, because `extendTo` always selects
      // the quote it starts from. `Shift+j`/`Shift+k` do exactly the same on
      // their own stale-index path, so this is shared, pre-existing
      // behaviour rather than something the geometric path introduced.
      const h = renderWithProviders();
      const cleanup = layout({ "q-1": { x: 0, y: 0 }, "q-3": { x: 0, y: 200 } });
      act(() => {
        // q-2 is registered but never laid out.
        h.getCtx().registerVisibleQuoteIds("test", ["q-1", "q-2", "q-3"]);
        h.getCtx().setFocus("q-2", { scroll: false });
      });

      act(() => pressKey("ArrowDown", { shiftKey: true }));
      expect(h.getCtx().focusedId).not.toBe("q-2");
      expect(h.getCtx().focusedId).toBe("q-1");

      cleanup();
      h.unmount();
    });
  });

  // The quote keys are gated on the Quotes lens. Focus is a logical cursor
  // that survives route changes by design, so an ungated handler stays live
  // everywhere else — swallowing the page scroll on Transcripts/Analysis and
  // mutating a quote the user has navigated away from. The registry is
  // deliberately still populated in these tests: a stale id list is precisely
  // the state the guard has to be safe in.
  describe("route guard — quote keys are inert off the quotes lens", () => {
    const OFF_LENS = "/report/sessions/s1";

    it("j does not move focus", () => {
      const { getCtx, unmount } = renderWithProviders(undefined, OFF_LENS);
      act(() => {
        getCtx().registerVisibleQuoteIds("test", ["q-1", "q-2"]);
      });

      act(() => pressKey("j"));
      expect(getCtx().focusedId).toBeNull();

      unmount();
    });

    it("ArrowDown leaves the page scroll intact", () => {
      const { getCtx, unmount } = renderWithProviders(undefined, OFF_LENS);
      act(() => {
        getCtx().registerVisibleQuoteIds("test", ["q-1", "q-2"]);
      });

      let event!: KeyboardEvent;
      act(() => {
        event = pressKey("ArrowDown");
      });
      expect(event.defaultPrevented).toBe(false);

      unmount();
    });

    it("s does not star the quote that was focused before navigating away", () => {
      const { getCtx, storeResult, unmount } = renderWithProviders(
        undefined,
        OFF_LENS,
      );
      act(() => {
        getCtx().registerVisibleQuoteIds("test", ["q-1"]);
        getCtx().setFocus("q-1", { scroll: false });
      });

      act(() => pressKey("s"));
      expect(storeResult.result.current.starred["q-1"]).toBeFalsy();

      unmount();
    });

    it("still claims ArrowDown on the quotes lens when the cursor can move", () => {
      const { getCtx, unmount } = renderWithProviders();
      const cleanup = layout({ "q-1": { x: 0, y: 0 }, "q-2": { x: 0, y: 200 } });
      act(() => {
        getCtx().registerVisibleQuoteIds("test", ["q-1", "q-2"]);
      });

      let event!: KeyboardEvent;
      act(() => {
        event = pressKey("ArrowDown");
      });
      expect(event.defaultPrevented).toBe(true);
      expect(getCtx().focusedId).toBe("q-1");

      cleanup();
      unmount();
    });
  });

  // Discussion draws the shared card since 19 Oct 2026 (quoteCardHost.tsx), so the quote keys work
  // there as on Screens, over the cards it registers.
  describe("on the Discussion lens — the quote keys, Esc and Enter", () => {
    const DISCUSSION = "/report/discussion/";

    it("s stars the focused card the lens renders", () => {
      const { getCtx, storeResult, unmount } = renderWithProviders(undefined, DISCUSSION);
      act(() => {
        getCtx().registerVisibleQuoteIds("discussion", ["q-1"]);
        getCtx().setFocus("q-1", { scroll: false });
      });
      act(() => pressKey("s"));
      expect(storeResult.result.current.starred["q-1"]).toBe(true);
      unmount();
    });

    it("Esc leaves a cursor carried over from Quotes to the lens, and clears one on its own card", () => {
      const { getCtx, unmount } = renderWithProviders(undefined, DISCUSSION);
      act(() => {
        getCtx().registerVisibleQuoteIds("discussion", ["q-2"]);
        getCtx().setFocus("q-1", { scroll: false }); // not a card this lens shows
      });
      let esc!: KeyboardEvent;
      act(() => {
        esc = pressKey("Escape");
      });
      // unclaimed, so the lens's own Esc (its question focus) gets this press
      expect(esc.defaultPrevented).toBe(false);
      act(() => getCtx().setFocus("q-2", { scroll: false }));
      act(() => {
        esc = pressKey("Escape");
      });
      expect(esc.defaultPrevented).toBe(true);
      expect(getCtx().focusedId).toBeNull();
      unmount();
    });

    it("Enter on a focused control presses it, and does not play the card under the cursor", () => {
      const { getCtx, unmount } = renderWithProviders(undefined, DISCUSSION);
      act(() => {
        getCtx().registerVisibleQuoteIds("discussion", ["q-1"]);
        getCtx().setFocus("q-1", { scroll: false });
      });
      const button = document.body.appendChild(document.createElement("button"));
      const enter = new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true });
      act(() => {
        button.dispatchEvent(enter);
      });
      expect(enter.defaultPrevented).toBe(false);
      button.remove();
      // and with no control in the way, Enter still plays the card
      let bare!: KeyboardEvent;
      act(() => {
        bare = pressKey("Enter");
      });
      expect(bare.defaultPrevented).toBe(true);
      unmount();
    });
  });

  describe("on the Screens lens — quote keys act only on cards it renders", () => {
    const SCREENS = "/report/screens/";

    it("s stars the focused card the lens renders", () => {
      const { getCtx, storeResult, unmount } = renderWithProviders(undefined, SCREENS);
      act(() => {
        getCtx().registerVisibleQuoteIds("screens", ["q-1"]);
        getCtx().setFocus("q-1", { scroll: false });
      });
      act(() => pressKey("s"));
      expect(storeResult.result.current.starred["q-1"]).toBe(true);
      unmount();
    });

    it("h hides the focused card the lens renders, though no QuoteGroup registered a handler", () => {
      const { getCtx, storeResult, unmount } = renderWithProviders(undefined, SCREENS);
      act(() => {
        getCtx().registerVisibleQuoteIds("screens", ["q-1", "q-2"]);
        getCtx().setFocus("q-1", { scroll: false });
      });
      act(() => pressKey("h"));
      // Hiding animates: the card is "hiding" first and "hidden" once the collapse ends.
      const st = storeResult.result.current;
      expect(st.hiding.has("q-1") || st.hidden["q-1"] === true).toBe(true);
      unmount();
    });

    it("s does not star a cursor carried over from Quotes that Screens does not render", () => {
      const { getCtx, storeResult, unmount } = renderWithProviders(undefined, SCREENS);
      act(() => {
        getCtx().registerVisibleQuoteIds("screens", ["q-2"]);
        getCtx().setFocus("q-1", { scroll: false });
      });
      act(() => pressKey("s"));
      expect(storeResult.result.current.starred["q-1"]).toBeFalsy();
      unmount();
    });

    it("a selection made elsewhere reaches only the selected cards this lens renders", () => {
      const { getCtx, storeResult, unmount } = renderWithProviders(undefined, SCREENS);
      act(() => {
        getCtx().registerVisibleQuoteIds("screens", ["q-2"]);
        getCtx().toggleSelection("q-1");
        getCtx().toggleSelection("q-2");
      });
      act(() => pressKey("s"));
      expect(storeResult.result.current.starred["q-2"]).toBe(true);
      expect(storeResult.result.current.starred["q-1"]).toBeFalsy();
      unmount();
    });

    it("leaves the arrows to the lens", () => {
      const { getCtx, unmount } = renderWithProviders(undefined, SCREENS);
      act(() => {
        getCtx().registerVisibleQuoteIds("screens", ["q-1", "q-2"]);
      });
      let down!: KeyboardEvent;
      let right!: KeyboardEvent;
      act(() => {
        down = pressKey("ArrowDown");
        right = pressKey("ArrowRight");
      });
      expect(getCtx().focusedId).toBeNull();
      expect(down.defaultPrevented).toBe(false);
      expect(right.defaultPrevented).toBe(false);
      unmount();
    });

    // The owner, 15 Oct 2026: J/K work on Screens exactly as on Quotes, over the board's reading
    // order (which the lens registers), so what is learnt on one lens works on the other.
    it("j moves focus on Screens over the registered order, and k back", () => {
      const { getCtx, unmount } = renderWithProviders(undefined, SCREENS);
      act(() => {
        getCtx().registerVisibleQuoteIds("screens", ["q-2", "q-1"]);
      });
      let j!: KeyboardEvent;
      act(() => {
        j = pressKey("j");
      });
      expect(getCtx().focusedId).toBe("q-2");
      expect(j.defaultPrevented).toBe(true);
      act(() => pressKey("j"));
      expect(getCtx().focusedId).toBe("q-1");
      act(() => pressKey("k"));
      expect(getCtx().focusedId).toBe("q-2");
      unmount();
    });

    it("⇧J never adds a cursor left over from another lens to the selection", () => {
      const { getCtx, unmount } = renderWithProviders(undefined, SCREENS);
      act(() => {
        getCtx().registerVisibleQuoteIds("screens", ["q-2", "q-3"]);
        getCtx().setFocus("q-1", { scroll: false }); // carried over, not on this board
      });
      act(() => pressKey("J", { shiftKey: true }));
      expect(getCtx().selectedIds.has("q-1")).toBe(false);
      unmount();
    });

    it("⇧J extends the selection on Screens, and ⌘A selects the board's cards", () => {
      const { getCtx, unmount } = renderWithProviders(undefined, SCREENS);
      act(() => {
        getCtx().registerVisibleQuoteIds("screens", ["q-1", "q-2"]);
        getCtx().setFocus("q-1", { scroll: false });
      });
      act(() => pressKey("J", { shiftKey: true }));
      expect([...getCtx().selectedIds].sort()).toEqual(["q-1", "q-2"]);
      act(() => getCtx().clearSelection());
      act(() => pressKey("a", { metaKey: true }));
      expect([...getCtx().selectedIds].sort()).toEqual(["q-1", "q-2"]);
      unmount();
    });

    it("the Quotes menu's Star and Next Quote act on the board's cards", () => {
      const { getCtx, storeResult, unmount } = renderWithProviders(undefined, SCREENS);
      act(() => {
        getCtx().registerVisibleQuoteIds("screens", ["q-1", "q-2"]);
        getCtx().setFocus("q-1", { scroll: false });
      });
      act(() => {
        window.dispatchEvent(new CustomEvent("bn:menu-action", { detail: { action: "star" } }));
        window.dispatchEvent(new CustomEvent("bn:menu-action", { detail: { action: "nextQuote" } }));
      });
      expect(storeResult.result.current.starred["q-1"]).toBe(true);
      expect(getCtx().focusedId).toBe("q-2");
      unmount();
    });
  });

  // R68: the handler read a `data-anchor` no card sets, and built the path from the participant
  // code where the route wants the session id, so the menu item did nothing. It now lands where
  // the card's own speaker link does: the quote's session, at its timecode.
  describe("Quotes ▸ Reveal in Transcript", () => {
    const quote = {
      dom_id: "q-p2-61", text: "It was hidden", participant_id: "p2", session_id: "s3",
      speaker_name: "p2", start_timecode: 61.7, end_timecode: 64, tags: [], deleted_badges: [],
      proposed_tags: [],
    } as unknown as Parameters<typeof initFromQuotes>[0][number];
    const reveal = () =>
      window.dispatchEvent(
        new CustomEvent("bn:menu-action", { detail: { action: "revealInTranscript" } }),
      );

    it("opens the focused quote's session at its timecode", () => {
      initFromQuotes([quote]);
      const { getCtx, router, unmount } = renderWithProviders();
      act(() => getCtx().setFocus("q-p2-61", { scroll: false }));
      act(() => reveal());
      expect(router.state.location.pathname).toBe("/report/sessions/s3");
      expect(router.state.location.hash).toBe("#t-61");
      unmount();
    });

    it("does the same from a card the Screens lens renders", () => {
      initFromQuotes([quote]);
      const { getCtx, router, unmount } = renderWithProviders(undefined, "/report/screens/");
      act(() => {
        getCtx().registerVisibleQuoteIds("screens", ["q-p2-61"]);
        getCtx().setFocus("q-p2-61", { scroll: false });
      });
      act(() => reveal());
      expect(router.state.location.pathname).toBe("/report/sessions/s3");
      unmount();
    });

    it("ignores a cursor carried over from Quotes that Screens does not render", () => {
      initFromQuotes([quote]);
      const { getCtx, router, unmount } = renderWithProviders(undefined, "/report/screens/");
      act(() => {
        getCtx().registerVisibleQuoteIds("screens", []);
        getCtx().setFocus("q-p2-61", { scroll: false });
      });
      act(() => reveal());
      expect(router.state.location.pathname).toBe("/report/screens/");
      unmount();
    });

    it("stays put with no focused quote", () => {
      initFromQuotes([quote]);
      const { router, unmount } = renderWithProviders();
      act(() => reveal());
      expect(router.state.location.pathname).toBe("/report/quotes/");
      unmount();
    });
  });

  // docs/design-notebook.md §13: the Quotes menu's notebook items.
  describe("Quotes ▸ Add to Notebook and Show in Notebook", () => {
    const quote = {
      dom_id: "q-p2-61", text: "It was hidden", participant_id: "p2", session_id: "s3",
      speaker_name: "p2", start_timecode: 61.7, end_timecode: 64, tags: [], deleted_badges: [],
      proposed_tags: [], in_notebook: true,
    } as unknown as Parameters<typeof initFromQuotes>[0][number];
    const menu = (action: string) =>
      window.dispatchEvent(new CustomEvent("bn:menu-action", { detail: { action } }));

    it("toggles the focused quote, as n does, by the server's word on it", async () => {
      nbToggle.toggleInNotebook.mockClear();
      initFromQuotes([quote]);
      const { getCtx, unmount } = renderWithProviders();
      act(() => getCtx().setFocus("q-p2-61", { scroll: false }));
      act(() => menu("toggleNotebook"));
      await vi.waitFor(() => expect(nbToggle.toggleInNotebook).toHaveBeenCalledTimes(1));
      const [targets, fromServer] = nbToggle.toggleInNotebook.mock.calls[0] as unknown as [string[], (id: string) => boolean];
      expect(targets).toEqual(["q-p2-61"]);
      expect(fromServer("q-p2-61")).toBe(true);
      unmount();
    });

    it("n does what the menu item does", async () => {
      nbToggle.toggleInNotebook.mockClear();
      initFromQuotes([quote]);
      const { getCtx, unmount } = renderWithProviders();
      act(() => getCtx().setFocus("q-p2-61", { scroll: false }));
      act(() => {
        document.dispatchEvent(new KeyboardEvent("keydown", { key: "n", bubbles: true }));
      });
      await vi.waitFor(() => expect(nbToggle.toggleInNotebook).toHaveBeenCalledTimes(1));
      expect((nbToggle.toggleInNotebook.mock.calls[0] as unknown as [string[]])[0]).toEqual(["q-p2-61"]);
      unmount();
    });

    it("opens the notebook on the focused quote's block", () => {
      initFromQuotes([quote]);
      const { getCtx, router, unmount } = renderWithProviders();
      act(() => getCtx().setFocus("q-p2-61", { scroll: false }));
      act(() => menu("showInNotebook"));
      expect(router.state.location.pathname).toBe("/report/notebook/");
      expect(router.state.location.hash).toBe("#quote=q-p2-61");
      unmount();
    });

    it("does nothing off a lens of quote cards", async () => {
      nbToggle.toggleInNotebook.mockClear();
      initFromQuotes([quote]);
      const { getCtx, router, unmount } = renderWithProviders(undefined, "/report/sessions/");
      act(() => getCtx().setFocus("q-p2-61", { scroll: false }));
      act(() => {
        menu("toggleNotebook");
        menu("showInNotebook");
      });
      await new Promise((r) => setTimeout(r, 20));
      expect(nbToggle.toggleInNotebook).not.toHaveBeenCalled();
      expect(router.state.location.pathname).toBe("/report/sessions/");
      unmount();
    });
  });

  describe("escape cascade", () => {
    it("Escape clears the whole search, tokens included, before anything else", () => {
      const { getCtx, unmount } = renderWithProviders();
      act(() => getCtx().setFocus("q-1"));
      act(() => {
        setSearchQuery("late");
        addSearchToken(tagToken({ name: "Pricing" }));
      });

      act(() => pressKey("Escape"));
      expect(getQuotesSnapshot().searchQuery).toBe("");
      expect(getQuotesSnapshot().searchTokens).toEqual([]);
      expect(getCtx().focusedId).toBe("q-1"); // the search went first

      unmount();
    });

    it("Escape clears tokens left alone in the field", () => {
      const { unmount } = renderWithProviders();
      act(() => addSearchToken(tagToken({ name: "Pricing" })));
      act(() => pressKey("Escape"));
      expect(getQuotesSnapshot().searchTokens).toEqual([]);
      unmount();
    });

    it("Escape is left to an open menu, and clears nothing behind it", () => {
      const { getCtx, unmount } = renderWithProviders();
      act(() => getCtx().setFocus("q-1"));
      const menu = document.createElement("ul");
      menu.setAttribute("role", "menu");
      document.body.appendChild(menu);

      act(() => pressKey("Escape"));
      expect(getCtx().focusedId).toBe("q-1");

      menu.remove();
      act(() => pressKey("Escape"));
      expect(getCtx().focusedId).toBeNull();
      unmount();
    });

    it("Escape clears focus when focused", () => {
      const { getCtx, unmount } = renderWithProviders();
      act(() => getCtx().setFocus("q-1"));

      act(() => pressKey("Escape"));
      expect(getCtx().focusedId).toBeNull();

      unmount();
    });

    it("Escape clears selection before focus", () => {
      const { getCtx, unmount } = renderWithProviders();
      act(() => {
        getCtx().setFocus("q-1");
        getCtx().toggleSelection("q-1");
        getCtx().toggleSelection("q-2");
      });

      act(() => pressKey("Escape"));
      // First Escape clears selection
      expect(getCtx().selectedIds.size).toBe(0);
      // Focus should still be there
      expect(getCtx().focusedId).toBe("q-1");

      // Second Escape clears focus
      act(() => pressKey("Escape"));
      expect(getCtx().focusedId).toBeNull();

      unmount();
    });
  });

  describe("selection", () => {
    it("x toggles selection on focused quote", () => {
      const { getCtx, unmount } = renderWithProviders();
      act(() => {
        getCtx().registerVisibleQuoteIds("test", ["q-1", "q-2"]);
        getCtx().setFocus("q-1");
      });

      act(() => pressKey("x"));
      expect(getCtx().selectedIds.has("q-1")).toBe(true);

      act(() => pressKey("x"));
      expect(getCtx().selectedIds.has("q-1")).toBe(false);

      unmount();
    });

    it("x does nothing without focus", () => {
      const { getCtx, unmount } = renderWithProviders();
      act(() => pressKey("x"));
      expect(getCtx().selectedIds.size).toBe(0);

      unmount();
    });
  });

  describe("search focus", () => {
    it("/ focuses search input", () => {
      const input = document.createElement("input");
      input.className = "search-input";
      const container = document.createElement("div");
      container.className = "search-container";
      container.appendChild(input);
      document.body.appendChild(container);

      const focusSpy = vi.spyOn(input, "focus");

      const { unmount } = renderWithProviders();
      act(() => pressKey("/"));

      expect(focusSpy).toHaveBeenCalled();
      expect(container.classList.contains("expanded")).toBe(true);

      unmount();
    });

    // In the Mac app the search field is native and the web SearchBox is not
    // rendered, so `/` asks the shell to focus it, as ⌘F does. Asserted both
    // ways: a gate that posted everywhere would pass the positive test alone.
    describe("in the Mac app", () => {
      let posted: unknown[];
      beforeEach(() => {
        posted = [];
        mockEmbedded = true;
        (window as unknown as Record<string, unknown>).webkit = {
          messageHandlers: { navigation: { postMessage: (m: unknown) => posted.push(m) } },
        };
      });
      afterEach(() => {
        mockEmbedded = false;
        delete (window as unknown as Record<string, unknown>).webkit;
      });

      it("/ on Quotes asks the shell to focus the toolbar search field", () => {
        const { unmount } = renderWithProviders();
        const event = pressKey("/");
        expect(event.defaultPrevented).toBe(true);
        expect(posted).toEqual([{ type: "project-action", action: "focus-search" }]);
        unmount();
      });

      it("/ off Quotes posts nothing and leaves the key alone", () => {
        const { unmount } = renderWithProviders(undefined, "/report/signals");
        const event = pressKey("/");
        expect(event.defaultPrevented).toBe(false);
        expect(posted).toEqual([]);
        unmount();
      });
    });
  });

  describe("sidebar shortcuts", () => {
    /** Dispatch a keydown and return whether it was handled (defaultPrevented). */
    function dispatchKey(key: string, options: Partial<KeyboardEventInit> = {}): boolean {
      const event = new KeyboardEvent("keydown", {
        key,
        bubbles: true,
        cancelable: true,
        ...options,
      });
      return !document.dispatchEvent(event); // dispatchEvent returns false when preventDefault() was called
    }

    it("[ is handled on quotes page (toggles TOC)", () => {
      const { unmount } = renderWithProviders();
      const handled = dispatchKey("[");
      expect(handled).toBe(true);
      unmount();
    });

    // ── Embedded Sessions gate — asserted BOTH ways ────────────────────
    // Only the Sessions lens lost its left panel to the native switcher
    // popover; every other lens keeps `[` on both platforms, and the browser
    // keeps it everywhere. An inverted gate passes a negative-only test.

    it("[ on the sessions route still toggles in the BROWSER", () => {
      mockEmbedded = false;
      const { unmount } = renderWithProviders(undefined, "/report/sessions/s1");
      expect(dispatchKey("[")).toBe(true);
      unmount();
    });

    it("[ on the EMBEDDED sessions route is inert — the native popover owns switching", () => {
      mockEmbedded = true;
      const { unmount } = renderWithProviders(undefined, "/report/sessions/s1");
      expect(dispatchKey("[")).toBe(false);
      mockEmbedded = false;
      unmount();
    });

    it("[ on the EMBEDDED quotes route still toggles — only Sessions lost its panel", () => {
      mockEmbedded = true;
      const { unmount } = renderWithProviders();
      expect(dispatchKey("[")).toBe(true);
      mockEmbedded = false;
      unmount();
    });

    it("[ on the Discussion lens toggles its own guide, not the shared contents", async () => {
      const guide = await import("../islands/discussion/guidePanel");
      guide.resetDiscussionGuide();
      guide.reportDiscussionGuide(true, 0); // the lens is showing it
      const { unmount } = renderWithProviders(undefined, "/report/discussion/");
      expect(dispatchKey("[")).toBe(true);
      expect(guide.discussionGuideState().wish).toBe(false);
      guide.resetDiscussionGuide();
      unmount();
    });

    it("[ on the Screens lens toggles its own navigator, not the shared contents", async () => {
      const nav = await import("../islands/screens/navPanel");
      nav.resetScreensNav();
      nav.reportScreensNav(true, 0); // the lens is showing it
      const { unmount } = renderWithProviders(undefined, "/report/screens/");
      expect(dispatchKey("[")).toBe(true);
      expect(nav.screensNavState().wish).toBe(false);
      nav.resetScreensNav();
      unmount();
    });

    it("] is handled on quotes page (toggles tags)", () => {
      const { unmount } = renderWithProviders();
      const handled = dispatchKey("]");
      expect(handled).toBe(true);
      unmount();
    });

    it("\\ is handled on quotes page (toggles both)", () => {
      const { unmount } = renderWithProviders();
      const handled = dispatchKey("\\");
      expect(handled).toBe(true);
      unmount();
    });

    it("⌘. is handled on quotes page (toggles both)", () => {
      const { unmount } = renderWithProviders();
      const handled = dispatchKey(".", { metaKey: true });
      expect(handled).toBe(true);
      unmount();
    });
  });

  describe("r — repeat last tag", () => {
    it("r applies last-used tag to focused quote", () => {
      const { getCtx, unmount } = renderWithProviders();
      act(() => {
        getCtx().registerVisibleQuoteIds("test", ["q-1", "q-2"]);
        getCtx().setFocus("q-1");
      });

      // Seed a last-used tag
      addTag("q-1", {
        name: "usability",
        codebook_group: "Garrett",
        colour_set: "garrett",
        colour_index: 0,
        source: "human",
      });
      vi.mocked(patchTags).mockClear();

      // Move focus to q-2
      act(() => getCtx().setFocus("q-2"));

      // Press r — should quick-apply
      act(() => pressKey("r"));

      expect(patchTags).toHaveBeenCalled();
      const calls = vi.mocked(patchTags).mock.calls;
      const lastCall = calls[calls.length - 1];
      expect(lastCall?.[0]).toHaveProperty("q-2");
      expect(lastCall?.[0]["q-2"]).toEqual({ add: ["usability"] });

      unmount();
    });

    it("r does nothing when no last-used tag", () => {
      const { getCtx, unmount } = renderWithProviders();
      act(() => {
        getCtx().registerVisibleQuoteIds("test", ["q-1"]);
        getCtx().setFocus("q-1");
      });

      vi.mocked(patchTags).mockClear();
      act(() => pressKey("r"));
      expect(patchTags).not.toHaveBeenCalled();

      unmount();
    });

    it("r applies to all selected quotes", () => {
      const { getCtx, unmount } = renderWithProviders();
      act(() => {
        getCtx().registerVisibleQuoteIds("test", ["q-1", "q-2", "q-3"]);
        getCtx().setFocus("q-1");
      });

      // Seed a last-used tag
      addTag("q-1", {
        name: "learnability",
        codebook_group: "Nielsen",
        colour_set: "nielsen",
        colour_index: 1,
        source: "human",
      });
      vi.mocked(patchTags).mockClear();

      // Select q-2 and q-3
      act(() => {
        getCtx().setFocus("q-2");
        getCtx().toggleSelection("q-2");
        getCtx().toggleSelection("q-3");
      });

      act(() => pressKey("r"));

      expect(patchTags).toHaveBeenCalled();
      const calls = vi.mocked(patchTags).mock.calls;
      const lastCall = calls[calls.length - 1];
      expect(lastCall?.[0]).toHaveProperty("q-2");
      expect(lastCall?.[0]["q-2"]).toEqual({ add: ["learnability"] });
      expect(lastCall?.[0]).toHaveProperty("q-3");
      expect(lastCall?.[0]["q-3"]).toEqual({ add: ["learnability"] });

      unmount();
    });

    it("r does nothing without focus or selection", () => {
      const { unmount } = renderWithProviders();

      addTag("q-1", {
        name: "usability",
        codebook_group: "Garrett",
        colour_set: "garrett",
        colour_index: 0,
        source: "human",
      });
      vi.mocked(patchTags).mockClear();

      act(() => pressKey("r"));
      expect(patchTags).not.toHaveBeenCalled();

      unmount();
    });

    it("addTag records lastUsedTag as full TagResponse", () => {
      resetStore();
      expect(getLastUsedTag()).toBeNull();

      addTag("q-1", {
        name: "efficiency",
        codebook_group: "Nielsen",
        colour_set: "nielsen",
        colour_index: 2,
        source: "human",
      });

      const last = getLastUsedTag();
      expect(last).not.toBeNull();
      expect(last!.name).toBe("efficiency");
      expect(last!.colour_set).toBe("nielsen");
      expect(last!.colour_index).toBe(2);
    });

    it("resetStore clears lastUsedTag", () => {
      addTag("q-1", {
        name: "efficiency",
        codebook_group: "Nielsen",
        colour_set: "nielsen",
        colour_index: 2,
        source: "human",
      });
      expect(getLastUsedTag()).not.toBeNull();

      resetStore();
      expect(getLastUsedTag()).toBeNull();
    });
  });

  describe("m — toggle heatmap inspector", () => {
    /** Dispatch a keydown and return whether it was handled (defaultPrevented). */
    function dispatchKey(key: string): boolean {
      const event = new KeyboardEvent("keydown", {
        key,
        bubbles: true,
        cancelable: true,
      });
      return !document.dispatchEvent(event);
    }

    it("m is handled on analysis page", () => {
      const { unmount } = renderWithProviders(undefined, "/report/signals/");

      const handled = dispatchKey("m");
      expect(handled).toBe(true);

      unmount();
    });

    it("m is not handled on non-analysis pages", () => {
      const { unmount } = renderWithProviders(undefined, "/report/quotes/");

      const handled = dispatchKey("m");
      expect(handled).toBe(false);

      unmount();
    });
  });

  describe("z — focus mode", () => {
    function dispatchKey(key: string, options: Partial<KeyboardEventInit> = {}): boolean {
      const event = new KeyboardEvent("keydown", {
        key,
        bubbles: true,
        cancelable: true,
        ...options,
      });
      return !document.dispatchEvent(event);
    }

    beforeEach(() => {
      _resetFocusMode();
    });

    // Asserting state on *both* edges is what pins the harness to a single
    // mount. `z` reads module-level FocusModeStore and needs no focused or
    // selected quote, so unlike the quote-scoped keys it has no guard to bail
    // on — a harness that mounted the tree twice ran this handler twice per
    // dispatch and the first assertion below would read `false`.
    it("z toggles focus mode on the quotes page", () => {
      const { unmount } = renderWithProviders(undefined, "/report/quotes/");

      expect(isFocusMode()).toBe(false);

      expect(dispatchKey("z")).toBe(true);
      expect(isFocusMode()).toBe(true);

      expect(dispatchKey("z")).toBe(true);
      expect(isFocusMode()).toBe(false);

      unmount();
    });

    it("z toggles focus mode on the signals lens", () => {
      // The Signals lens has a defined recede transform of its own
      // (docs/design-focus-mode-signals.md), so the key is live there too.
      const { unmount } = renderWithProviders(undefined, "/report/signals/");

      expect(dispatchKey("z")).toBe(true);
      expect(isFocusMode()).toBe(true);

      unmount();
    });

    it("z is not handled on a lens with no recede transform", () => {
      // The native View-menu twin dims off Quotes and Signals. If the key still
      // fired, the menu would claim the feature is unavailable while it was
      // running.
      const { unmount } = renderWithProviders(undefined, "/report/sessions/");

      expect(dispatchKey("z")).toBe(false);
      expect(isFocusMode()).toBe(false);

      unmount();
    });

    it("⌘Z is left alone for Undo", () => {
      // The regression this guards: the report has inline quote/heading/name
      // editing, and Undo is most wanted just *after* an edit commits — when
      // isEditing() is already false and so guards nothing.
      const { unmount } = renderWithProviders(undefined, "/report/quotes/");

      expect(dispatchKey("z", { metaKey: true })).toBe(false);
      expect(isFocusMode()).toBe(false);

      expect(dispatchKey("z", { ctrlKey: true })).toBe(false);
      expect(isFocusMode()).toBe(false);

      unmount();
    });
  });

  describe("⌘A — select all quotes", () => {
    /** Dispatch a keydown and return whether it was handled (defaultPrevented). */
    function dispatchKey(key: string, options: Partial<KeyboardEventInit> = {}): boolean {
      const event = new KeyboardEvent("keydown", {
        key,
        bubbles: true,
        cancelable: true,
        ...options,
      });
      return !document.dispatchEvent(event);
    }

    it("⌘A selects all visible quotes on the quotes page", () => {
      const { getCtx, unmount } = renderWithProviders();
      act(() => {
        getCtx().registerVisibleQuoteIds("test", ["q-1", "q-2", "q-3"]);
      });

      act(() => pressKey("a", { metaKey: true }));
      expect(getCtx().selectedIds.size).toBe(3);
      expect(getCtx().selectedIds.has("q-1")).toBe(true);
      expect(getCtx().selectedIds.has("q-3")).toBe(true);

      unmount();
    });

    it("Ctrl+A also selects all (Windows/Linux browsers)", () => {
      const { getCtx, unmount } = renderWithProviders();
      act(() => {
        getCtx().registerVisibleQuoteIds("test", ["q-1", "q-2"]);
      });

      act(() => pressKey("a", { ctrlKey: true }));
      expect(getCtx().selectedIds.size).toBe(2);

      unmount();
    });

    it("⌘A is preventDefault'd on the quotes page (blocks native text select)", () => {
      const { getCtx, unmount } = renderWithProviders();
      act(() => {
        getCtx().registerVisibleQuoteIds("test", ["q-1"]);
      });

      let handled = false;
      act(() => {
        handled = dispatchKey("a", { metaKey: true });
      });
      expect(handled).toBe(true);

      unmount();
    });

    it("⌘A is left to the browser when there are no visible quotes", () => {
      const { getCtx, unmount } = renderWithProviders();

      let handled = false;
      act(() => {
        handled = dispatchKey("a", { metaKey: true });
      });
      expect(handled).toBe(false);
      expect(getCtx().selectedIds.size).toBe(0);

      unmount();
    });

    it("⌘A is left to the browser on non-quotes pages", () => {
      const { getCtx, unmount } = renderWithProviders(undefined, "/report/signals/");
      act(() => {
        getCtx().registerVisibleQuoteIds("test", ["q-1", "q-2"]);
      });

      let handled = false;
      act(() => {
        handled = dispatchKey("a", { metaKey: true });
      });
      expect(handled).toBe(false);
      expect(getCtx().selectedIds.size).toBe(0);

      unmount();
    });

    it("⌘A is ignored while editing an input", () => {
      const input = document.createElement("input");
      document.body.appendChild(input);
      input.focus();

      const { getCtx, unmount } = renderWithProviders();
      act(() => {
        getCtx().registerVisibleQuoteIds("test", ["q-1", "q-2"]);
      });

      act(() => pressKey("a", { metaKey: true }));
      expect(getCtx().selectedIds.size).toBe(0);

      unmount();
    });
  });

  describe("⌘C — copy selected quotes", () => {
    function dispatchKey(key: string, options: Partial<KeyboardEventInit> = {}): boolean {
      const event = new KeyboardEvent("keydown", {
        key,
        bubbles: true,
        cancelable: true,
        ...options,
      });
      return !document.dispatchEvent(event);
    }

    it("⌘C dispatches copyQuotes(selected) when quotes are selected", () => {
      const menuEvents: CustomEvent[] = [];
      const listener = (e: Event) => menuEvents.push(e as CustomEvent);
      window.addEventListener("bn:menu-action", listener);

      const { getCtx, unmount } = renderWithProviders();
      act(() => {
        getCtx().registerVisibleQuoteIds("test", ["q-1", "q-2"]);
        getCtx().toggleSelection("q-1");
      });

      let handled = false;
      act(() => {
        handled = dispatchKey("c", { metaKey: true });
      });
      expect(handled).toBe(true);
      expect(menuEvents).toHaveLength(1);
      expect(menuEvents[0].detail).toEqual({
        action: "copyQuotes",
        payload: { scope: "selected" },
      });

      window.removeEventListener("bn:menu-action", listener);
      unmount();
    });

    it("⌘C is left to the browser with no selection", () => {
      const menuEvents: CustomEvent[] = [];
      const listener = (e: Event) => menuEvents.push(e as CustomEvent);
      window.addEventListener("bn:menu-action", listener);

      const { getCtx, unmount } = renderWithProviders();
      act(() => {
        getCtx().registerVisibleQuoteIds("test", ["q-1", "q-2"]);
      });

      let handled = false;
      act(() => {
        handled = dispatchKey("c", { metaKey: true });
      });
      expect(handled).toBe(false);
      expect(menuEvents).toHaveLength(0);

      window.removeEventListener("bn:menu-action", listener);
      unmount();
    });

    it("⌘C is left to the browser on non-quotes pages", () => {
      const menuEvents: CustomEvent[] = [];
      const listener = (e: Event) => menuEvents.push(e as CustomEvent);
      window.addEventListener("bn:menu-action", listener);

      const { getCtx, unmount } = renderWithProviders(undefined, "/report/signals/");
      act(() => {
        getCtx().registerVisibleQuoteIds("test", ["q-1"]);
        getCtx().toggleSelection("q-1");
      });

      let handled = false;
      act(() => {
        handled = dispatchKey("c", { metaKey: true });
      });
      expect(handled).toBe(false);
      expect(menuEvents).toHaveLength(0);

      window.removeEventListener("bn:menu-action", listener);
      unmount();
    });
  });

  // ── Bare keys are inert under a ⌘/Ctrl/⌥ chord ──────────────────────
  //
  // Every one of these matched on `key` alone, so the browser's own chord
  // fired *and* the report acted: ⌘S starred the focused quote while Save
  // Page opened, ⌘X toggled selection alongside Cut. Only `z` had the guard.
  //
  // These assert the negative — `handled === false`, i.e. preventDefault was
  // never called — because that is the whole defect: the report must decline
  // the chord so the browser or the OS gets it whole. The positive (the bare
  // key still works) is already covered by the describe blocks above, and
  // asserting it again here is what would catch a guard inverted by mistake.
  describe("bare keys decline modifier chords", () => {
    function dispatchKey(key: string, options: Partial<KeyboardEventInit> = {}): boolean {
      const event = new KeyboardEvent("keydown", {
        key,
        bubbles: true,
        cancelable: true,
        ...options,
      });
      return !document.dispatchEvent(event);
    }

    // Route-scoped keys need the lens that enables them, or they would read as
    // declined for the wrong reason and pass against an unguarded handler.
    const cases: Array<[string, string]> = [
      ["[", "/report/quotes/"],
      ["]", "/report/quotes/"],
      ["\\", "/report/quotes/"],
      ["§", "/report/quotes/"],
      ["m", "/report/signals"],
      ["/", "/report/quotes/"],
      ["j", "/report/quotes/"],
      ["k", "/report/quotes/"],
      ["z", "/report/quotes/"],
      ["z", "/report/signals/"],
    ];

    for (const [key, route] of cases) {
      for (const modifier of ["metaKey", "ctrlKey", "altKey"] as const) {
        it(`${key} is inert with ${modifier}`, () => {
          const { unmount } = renderWithProviders(undefined, route);
          let handled = true;
          act(() => {
            handled = dispatchKey(key, { [modifier]: true });
          });
          expect(handled).toBe(false);
          unmount();
        });
      }
    }

    // t and r joined on 20 Oct 2026: they had no guard at all, so ⌘R on a
    // focused quote quick-applied the last tag and, its keydown prevented, never
    // reached View ▸ Reload Report in the Mac app; ⌘T opened the tag input.
    //
    // x, h and s are NOT in the loop above, and the reason is the whole point
    // of writing this suite against the unfixed source first: all three bail
    // early when no quote is focused, so on a bare harness they read as
    // "declined" whether the guard exists or not. Nine vacuous passes, and
    // ⌘S — the case that started this — among them. They need a focused quote
    // before the assertion means anything.
    for (const key of ["x", "h", "s", "t", "r"]) {
      for (const modifier of ["metaKey", "ctrlKey", "altKey"] as const) {
        it(`${key} is inert with ${modifier} even with a focused quote`, () => {
          const { getCtx, unmount } = renderWithProviders(undefined, "/report/quotes/");
          act(() => {
            getCtx().registerVisibleQuoteIds("test", ["q-1", "q-2"]);
            getCtx().setFocus("q-1");
          });

          let handled = true;
          act(() => {
            handled = dispatchKey(key, { [modifier]: true });
          });
          expect(handled).toBe(false);
          // Nothing moved, either — declining the chord and then acting anyway
          // would still star the quote behind Save Page.
          expect(getCtx().selectedIds.size).toBe(0);

          unmount();
        });
      }
    }

    // The one chord that must still be handled: ⌘. shares its handler with
    // the bare \\ and § aliases, and guarding the whole condition rather than
    // the bare branches would have killed it.
    it("⌘. still toggles both sidebars", () => {
      const { unmount } = renderWithProviders(undefined, "/report/quotes/");
      expect(dispatchKey(".", { metaKey: true })).toBe(true);
      unmount();
    });

    // Shift is not a chord for this purpose — Shift+j/k is a real binding.
    it("Shift+j is still handled", () => {
      const { unmount } = renderWithProviders(undefined, "/report/quotes/");
      let handled = false;
      act(() => {
        handled = dispatchKey("j", { shiftKey: true });
      });
      expect(handled).toBe(true);
      unmount();
    });
  });
});

describe("the Mac app hears when an edit ends", () => {
  type Posted = { type: string };
  let posted: Posted[];

  beforeEach(() => {
    mockEmbedded = true;
    posted = [];
    (window as unknown as Record<string, unknown>).webkit = {
      messageHandlers: { navigation: { postMessage: (m: Posted) => posted.push(m) } },
    };
  });

  afterEach(() => {
    mockEmbedded = false;
    delete (window as unknown as Record<string, unknown>).webkit;
    document.body.querySelectorAll("[data-test-editor]").forEach((el) => el.remove());
  });

  const types = () => posted.map((m) => m.type).filter((t) => t.startsWith("editing-"));

  it("when the focused editor is removed, which fires no focusout in WebKit", async () => {
    const { unmount } = renderWithProviders();
    const field = document.createElement("textarea");
    field.setAttribute("data-test-editor", "");
    document.body.appendChild(field);
    act(() => field.focus());
    expect(types()).toEqual(["editing-started"]);

    // What Enter on a quote edit does: the contenteditable unmounts while it
    // has focus. Silence focusout so the test matches WebKit, not jsdom.
    const silence = (e: Event) => e.stopImmediatePropagation();
    document.addEventListener("focusout", silence, true);
    await act(async () => {
      field.remove();
      await Promise.resolve();
    });
    document.removeEventListener("focusout", silence, true);

    expect(types()).toEqual(["editing-started", "editing-ended"]);
    unmount();
  });
});

describe("a right-click tells the Mac app what it landed on", () => {
  type Posted = { type: string; seq?: number; card?: { domId: string } | null; place?: unknown };
  let posted: Posted[];

  beforeEach(() => {
    resetStore();
    mockEmbedded = true;
    posted = [];
    (window as unknown as Record<string, unknown>).webkit = {
      messageHandlers: { navigation: { postMessage: (m: Posted) => posted.push(m) } },
    };
  });

  afterEach(() => {
    mockEmbedded = false;
    delete (window as unknown as Record<string, unknown>).webkit;
    document.body.innerHTML = "";
  });

  const targets = () => posted.filter((m) => m.type === "context-target");

  function card(id: string): HTMLElement {
    const el = document.createElement("blockquote");
    el.id = id;
    el.className = "quote-card";
    el.innerHTML = `<span class="quote-text">words</span>`;
    document.body.appendChild(el);
    return el;
  }

  it("posts once per right-click, numbered, and never cancels the menu", () => {
    const { unmount } = renderWithProviders();
    const a = document.createElement("a");
    a.setAttribute("data-bn-place", JSON.stringify({
      click: "navigate", verb: "show", dest: "quotes", path: "/report/quotes/#section-1", media: null,
    }));
    document.body.appendChild(a);
    const e1 = new MouseEvent("contextmenu", { bubbles: true, cancelable: true });
    const e2 = new MouseEvent("contextmenu", { bubbles: true, cancelable: true });
    act(() => { a.dispatchEvent(e1); a.dispatchEvent(e2); });
    expect(targets()).toHaveLength(2);
    expect(targets()[1].seq).toBe((targets()[0].seq ?? 0) + 1);
    expect(targets()[0].place).toMatchObject({ dest: "quotes" });
    expect(e1.defaultPrevented).toBe(false);
    unmount();
  });

  it("focuses the quote card under the pointer, so its Star acts on it", () => {
    const { getCtx, unmount } = renderWithProviders();
    card("q-a");
    const b = card("q-b");
    act(() => getCtx().setFocus("q-a"));
    act(() => { b.querySelector(".quote-text")!.dispatchEvent(new MouseEvent("contextmenu", { bubbles: true })); });
    expect(getCtx().focusedId).toBe("q-b");
    expect(targets()[0].card).toMatchObject({ domId: "q-b" });
    unmount();
  });

  it("says whether the card's notebook item adds or removes, by each card's own button", () => {
    const { getCtx, unmount } = renderWithProviders();
    const withButton = (id: string, inIt: boolean) => {
      const el = card(id);
      el.insertAdjacentHTML("beforeend", `<button class="notebook-btn${inIt ? " in-notebook" : ""}"></button>`);
      return el;
    };
    const a = withButton("q-a", true);
    withButton("q-b", false);
    const bare = card("q-c"); // no notebook button: no notebook items
    act(() => { a.dispatchEvent(new MouseEvent("contextmenu", { bubbles: true })); });
    expect(targets()[0].card).toMatchObject({ notebook: { removes: true, here: true } });
    act(() => { getCtx().toggleSelection("q-a"); getCtx().toggleSelection("q-b"); });
    act(() => { a.dispatchEvent(new MouseEvent("contextmenu", { bubbles: true })); });
    expect(targets()[1].card).toMatchObject({ notebook: { removes: false, here: true } });
    act(() => { bare.dispatchEvent(new MouseEvent("contextmenu", { bubbles: true })); });
    expect((targets()[2].card as { notebook?: unknown }).notebook).toBeUndefined();
    // A selected quote the lens isn't drawing goes by the quotes load, as the action does.
    act(() => {
      initFromQuotes([{
        dom_id: "q-gone", text: "t", participant_id: "p1", session_id: "s1", speaker_name: "p1",
        start_timecode: 1, end_timecode: 2, tags: [], deleted_badges: [], proposed_tags: [], in_notebook: true,
      } as unknown as Parameters<typeof initFromQuotes>[0][number]]);
      getCtx().clearSelection();
      getCtx().toggleSelection("q-a");
      getCtx().toggleSelection("q-gone");
    });
    act(() => { a.dispatchEvent(new MouseEvent("contextmenu", { bubbles: true })); });
    expect(targets()[3].card).toMatchObject({ notebook: { removes: true, here: true } });
    unmount();
  });

  it("carries the notebook's block menu, which the lens leaves on the right-click before this listener runs", () => {
    const { unmount } = renderWithProviders();
    const block = document.createElement("p");
    document.body.appendChild(block);
    const menu = [[{ command: "copy", key: "notebook:blockMenu.copy" }]];
    // The lens listens in the capture phase on window, which runs before the
    // report's capture listener on document (NotebookLens.tsx).
    const lens = (e: MouseEvent) => {
      if (e.target === block) (e as MouseEvent & { bnBlocks?: unknown }).bnBlocks = menu;
    };
    window.addEventListener("contextmenu", lens, true);
    act(() => { block.dispatchEvent(new MouseEvent("contextmenu", { bubbles: true })); });
    act(() => { document.body.dispatchEvent(new MouseEvent("contextmenu", { bubbles: true })); });
    window.removeEventListener("contextmenu", lens, true);
    expect((targets()[0] as { blocks?: unknown }).blocks).toEqual(menu);
    expect((targets()[1] as { blocks?: unknown }).blocks).toBeUndefined();
    block.remove();
    unmount();
  });

  it("marks a card in the notebook's page, whose menu is the notebook's own", () => {
    const { unmount } = renderWithProviders();
    const page = document.createElement("div");
    page.className = "bn-nb-doc";
    document.body.appendChild(page);
    const inPage = card("q-n");
    page.appendChild(inPage);
    const outside = card("q-o");
    act(() => { inPage.dispatchEvent(new MouseEvent("contextmenu", { bubbles: true })); });
    act(() => { outside.dispatchEvent(new MouseEvent("contextmenu", { bubbles: true })); });
    expect(targets()[0].card).toMatchObject({ domId: "q-n", inNotebookLens: true });
    expect((targets()[1].card as { inNotebookLens?: boolean }).inNotebookLens).toBeUndefined();
    // Selected already (the page's selection wraps the block): still its card.
    const range = document.createRange();
    range.selectNode(inPage);
    window.getSelection()!.removeAllRanges();
    window.getSelection()!.addRange(range);
    act(() => { inPage.dispatchEvent(new MouseEvent("contextmenu", { bubbles: true })); });
    expect(targets()[2].card).toMatchObject({ domId: "q-n", inNotebookLens: true });
    window.getSelection()!.removeAllRanges();
    // Its quote's text being edited: a text menu, not the notebook's card menu.
    const words = document.createElement("span");
    words.setAttribute("contenteditable", "true");
    inPage.appendChild(words);
    act(() => { words.dispatchEvent(new MouseEvent("contextmenu", { bubbles: true })); });
    expect((targets()[3].card as { inNotebookLens?: boolean } | null)?.inNotebookLens).toBeUndefined();
    // A window only reading the notebook: no Remove.
    inPage.insertAdjacentHTML("beforeend", `<button class="notebook-btn in-notebook"></button>`);
    page.setAttribute("contenteditable", "false");
    act(() => { inPage.dispatchEvent(new MouseEvent("contextmenu", { bubbles: true })); });
    expect((targets()[4].card as { notebook?: unknown }).notebook).toBeUndefined();
    page.setAttribute("contenteditable", "true");
    act(() => { inPage.dispatchEvent(new MouseEvent("contextmenu", { bubbles: true })); });
    expect((targets()[5].card as { notebook?: unknown }).notebook).toBeDefined();
    page.remove();
    unmount();
  });

  it("keeps a selection the right-click lands inside, and drops one it lands outside", () => {
    const { getCtx, unmount } = renderWithProviders();
    card("q-a");
    const b = card("q-b");
    const c = card("q-c");
    act(() => { getCtx().toggleSelection("q-a"); getCtx().toggleSelection("q-b"); });
    act(() => { b.dispatchEvent(new MouseEvent("contextmenu", { bubbles: true })); });
    expect([...getCtx().selectedIds].sort()).toEqual(["q-a", "q-b"]);
    act(() => { c.dispatchEvent(new MouseEvent("contextmenu", { bubbles: true })); });
    expect(getCtx().selectedIds.size).toBe(0);
    expect(getCtx().focusedId).toBe("q-c");
    unmount();
  });

  it("says what Star will do to the selection the card sits in, and how many", () => {
    const { getCtx, unmount } = renderWithProviders();
    act(() => {
      const q = (dom_id: string, is_starred: boolean) => ({
        dom_id, is_starred, text: "words", participant_id: "p1", session_id: "s1",
        speaker_name: "p1", start_timecode: 1, end_timecode: 2, tags: [], deleted_badges: [],
        proposed_tags: [],
      });
      initFromQuotes([q("q-a", true), q("q-b", false)] as unknown as Parameters<typeof initFromQuotes>[0]);
    });
    const a = card("q-a");
    a.classList.add("starred");
    card("q-b");
    act(() => { getCtx().toggleSelection("q-a"); getCtx().toggleSelection("q-b"); });
    act(() => { a.dispatchEvent(new MouseEvent("contextmenu", { bubbles: true })); });
    // q-a is starred, but Star stars the mixed selection: the menu must say Star, for 2.
    expect(targets()[0].card).toMatchObject({ domId: "q-a", unstar: false, count: 2 });
    unmount();
  });

  it("leaves focus and selection alone for a link inside a card, whose menu is the link's", () => {
    const { getCtx, unmount } = renderWithProviders();
    card("q-a");
    const b = card("q-b");
    const link = document.createElement("a");
    link.setAttribute("data-bn-place", JSON.stringify({
      click: "play", verb: "show", dest: "transcript", path: "/report/sessions/s1#t-3", media: null,
    }));
    b.appendChild(link);
    act(() => { getCtx().toggleSelection("q-a"); getCtx().setFocus("q-a"); });
    act(() => { link.dispatchEvent(new MouseEvent("contextmenu", { bubbles: true })); });
    expect([...getCtx().selectedIds]).toEqual(["q-a"]);
    expect(getCtx().focusedId).toBe("q-a");
    unmount();
  });

  it("is not listening in a browser", () => {
    mockEmbedded = false;
    const { unmount } = renderWithProviders();
    act(() => { card("q-a").dispatchEvent(new MouseEvent("contextmenu", { bubbles: true })); });
    expect(targets()).toHaveLength(0);
    unmount();
  });

  it("goToPlace navigates to the place's path", () => {
    const { router, unmount } = renderWithProviders();
    act(() => {
      window.dispatchEvent(new CustomEvent("bn:menu-action", {
        detail: { action: "goToPlace", payload: { path: "/report/sessions/s3#t-754", play: null } },
      }));
    });
    expect(router.state.location.pathname).toBe("/report/sessions/s3");
    expect(router.state.location.hash).toBe("#t-754");
    unmount();
  });
});
