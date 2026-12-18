import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { act, render } from "@testing-library/react";
import { createMemoryRouter, RouterProvider } from "react-router-dom";
import { routes } from "../router";
import { _resetEmbeddedCache } from "../utils/embedded";
import { EMPTY_TAG_FILTER } from "../utils/filter";
import {
  addSearchToken,
  getQuotesSnapshot,
  resetStore,
  setSearchQuery,
  setTagFilter,
  setViewMode,
} from "../contexts/QuotesContext";

// View ▸ All Quotes and View ▸ Clear All Filters, as AppLayout wires them (owner, 16 Dec 2026):
// All Quotes only leaves Starred, as the toolbar star does, and keeps the search and the tag
// filter; Clear All Filters puts everything back. The Quotes page is a stand-in; the layout,
// the route table and the store are real.

vi.mock("../pages/QuotesTab", () => ({
  QuotesTab: () => <div data-testid="quotes-lens" />,
}));

function menuAction(action: string): void {
  act(() => {
    window.dispatchEvent(new CustomEvent("bn:menu-action", { detail: { action } }));
  });
}

function filterEverything(): void {
  act(() => {
    setSearchQuery("checkout");
    addSearchToken({ kind: "person", code: "p3", names: [], mode: "said" });
    setTagFilter({ ...EMPTY_TAG_FILTER, unchecked: ["Delight"] });
    setViewMode("starred");
  });
}

beforeEach(() => {
  resetStore();
  (window as unknown as Record<string, unknown>).BRISTLENOSE_API_BASE = "/api/projects/1";
  (window as unknown as Record<string, unknown>).__BRISTLENOSE_EMBEDDED__ = true;
  _resetEmbeddedCache();
  (window as unknown as Record<string, unknown>).webkit = {
    messageHandlers: { navigation: { postMessage: vi.fn() } },
  };
  const root = document.createElement("div");
  root.id = "bn-app-root";
  root.setAttribute("data-project-id", "1");
  document.body.appendChild(root);
  Object.defineProperty(window, "matchMedia", {
    writable: true,
    value: vi.fn().mockImplementation((query: string) => ({
      matches: false,
      media: query,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      dispatchEvent: vi.fn(),
    })),
  });
  vi.spyOn(globalThis, "fetch").mockImplementation(
    async () =>
      new Response(JSON.stringify({ quotes: [], sessions: [], tags: [] }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
  );
  render(<RouterProvider router={createMemoryRouter(routes, { initialEntries: ["/report/quotes/"] })} />);
});

afterEach(() => {
  vi.restoreAllMocks();
  delete (window as unknown as Record<string, unknown>).BRISTLENOSE_API_BASE;
  delete (window as unknown as Record<string, unknown>).__BRISTLENOSE_EMBEDDED__;
  delete (window as unknown as Record<string, unknown>).webkit;
  _resetEmbeddedCache();
  resetStore();
  document.getElementById("bn-app-root")?.remove();
});

describe("View ▸ All Quotes and View ▸ Clear All Filters", () => {
  it("All Quotes leaves Starred and keeps the search, its tokens and the tag filter", () => {
    filterEverything();
    menuAction("showAllQuotes");
    const s = getQuotesSnapshot();
    expect(s.viewMode).toBe("all");
    expect(s.searchQuery).toBe("checkout");
    expect(s.searchTokens).toHaveLength(1);
    expect(s.tagFilter.unchecked).toEqual(["Delight"]);
  });

  it("Clear All Filters empties the search, its tokens and the tag filter, and leaves Starred", () => {
    filterEverything();
    menuAction("clearAllFilters");
    const s = getQuotesSnapshot();
    expect(s.viewMode).toBe("all");
    expect(s.searchQuery).toBe("");
    expect(s.searchTokens).toEqual([]);
    expect(s.tagFilter).toEqual(EMPTY_TAG_FILTER);
  });
});
