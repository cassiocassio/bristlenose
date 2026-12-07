/**
 * Tests for Minimap — VS Code-style abstract overview of quote page.
 */

import { describe, it, expect, beforeEach, vi, type Mock } from "vitest";
import { render, fireEvent, act } from "@testing-library/react";
import { Minimap } from "./Minimap";
import type { QuotesListResponse, QuoteResponse } from "../utils/types";

// ── Mocks ────────────────────────────────────────────────────────────────

vi.mock("../hooks/useProjectId", () => ({
  useProjectId: () => "test-project",
}));

function makeQuote(id: number): QuoteResponse {
  return {
    dom_id: `q${id}`,
    text: `Quote ${id}`,
    verbatim_excerpt: `Quote ${id}`,
    participant_id: "p1",
    session_id: "s1",
    speaker_name: "Alice",
    start_timecode: 0,
    end_timecode: 10,
    sentiment: "neutral",
    intensity: 1,
    researcher_context: null,
    quote_type: "verbatim",
    topic_label: "Topic",
    is_starred: false,
    is_hidden: false,
    edited_text: null,
    tags: [],
    deleted_badges: [],
    proposed_tags: [],
    segment_index: 0,
  };
}

const MOCK_RESPONSE: QuotesListResponse = {
  sections: [
    {
      cluster_id: 1,
      screen_label: "Homepage",
      description: "Main page",
      display_order: 1,
      edited_label: null,
      edited_description: null,
      is_new: false,
      quotes: [makeQuote(1), makeQuote(2), makeQuote(3)],
    },
    {
      cluster_id: 2,
      screen_label: "Checkout",
      description: "Payment",
      display_order: 2,
      edited_label: null,
      edited_description: null,
      is_new: false,
      quotes: [makeQuote(4)],
    },
  ],
  themes: [
    {
      theme_id: 1,
      theme_label: "Navigation",
      description: "Getting around",
      edited_label: null,
      edited_description: null,
      is_new: false,
      quotes: [makeQuote(5), makeQuote(6)],
    },
  ],
  total_quotes: 6,
  total_hidden: 0,
  total_starred: 0,
  has_moderator: false,
};

// ── Setup ────────────────────────────────────────────────────────────────

beforeEach(() => {
  vi.clearAllMocks();
  (globalThis.fetch as Mock) = vi.fn().mockResolvedValue({
    ok: true,
    json: () => Promise.resolve(MOCK_RESPONSE),
  });
});

// ── Tests ────────────────────────────────────────────────────────────────

describe("Minimap", () => {
  it("renders empty minimap-slot while loading", () => {
    (globalThis.fetch as Mock) = vi.fn().mockReturnValue(new Promise(() => {}));
    const { container } = render(<Minimap />);
    const slot = container.querySelector(".minimap-slot");
    expect(slot).toBeTruthy();
    expect(container.querySelector(".bn-minimap-content")).toBeNull();
    expect(container.querySelector(".bn-minimap-viewport")).toBeNull();
  });

  it("renders correct number of quote lines", async () => {
    const { container } = render(<Minimap />);
    await act(async () => {
      await new Promise((r) => setTimeout(r, 0));
    });
    // 3 + 1 + 2 = 6 quotes
    const quoteLines = container.querySelectorAll(".bn-minimap-quote");
    expect(quoteLines.length).toBe(6);
  });

  it("renders correct number of heading lines", async () => {
    const { container } = render(<Minimap />);
    await act(async () => {
      await new Promise((r) => setTimeout(r, 0));
    });
    // 2 section headings + 1 theme heading = 3
    const headingLines = container.querySelectorAll(".bn-minimap-heading");
    expect(headingLines.length).toBe(3);
  });

  it("renders two group headings (Sections + Themes)", async () => {
    const { container } = render(<Minimap />);
    await act(async () => {
      await new Promise((r) => setTimeout(r, 0));
    });
    const groupHeadings = container.querySelectorAll(".bn-minimap-group-heading");
    expect(groupHeadings.length).toBe(2);
  });

  it("renders one division between sections and themes", async () => {
    const { container } = render(<Minimap />);
    await act(async () => {
      await new Promise((r) => setTimeout(r, 0));
    });
    const divisions = container.querySelectorAll(".bn-minimap-division");
    expect(divisions.length).toBe(1);
  });

  it("renders viewport indicator", async () => {
    const { container } = render(<Minimap />);
    await act(async () => {
      await new Promise((r) => setTimeout(r, 0));
    });
    expect(container.querySelector(".bn-minimap-viewport")).toBeTruthy();
  });

  it("click on minimap triggers window.scrollTo", async () => {
    const scrollToMock = vi.fn();
    window.scrollTo = scrollToMock as unknown as typeof window.scrollTo;

    const { container } = render(<Minimap />);
    await act(async () => {
      await new Promise((r) => setTimeout(r, 0));
    });

    const slot = container.querySelector(".minimap-slot") as HTMLElement;
    fireEvent.click(slot, { clientY: 100 });
    expect(scrollToMock).toHaveBeenCalled();
  });

  it("re-fetches on bn:tags-changed event", async () => {
    render(<Minimap />);
    await act(async () => {
      await new Promise((r) => setTimeout(r, 0));
    });

    expect(globalThis.fetch).toHaveBeenCalledTimes(1);

    await act(async () => {
      document.dispatchEvent(new Event("bn:tags-changed"));
      await new Promise((r) => setTimeout(r, 0));
    });

    expect(globalThis.fetch).toHaveBeenCalledTimes(2);
  });

  it("does not render division when only sections exist", async () => {
    const sectionsOnly: QuotesListResponse = {
      ...MOCK_RESPONSE,
      themes: [],
    };
    (globalThis.fetch as Mock) = vi.fn().mockResolvedValue({
      ok: true,
      json: () => Promise.resolve(sectionsOnly),
    });

    const { container } = render(<Minimap />);
    await act(async () => {
      await new Promise((r) => setTimeout(r, 0));
    });

    expect(container.querySelectorAll(".bn-minimap-division").length).toBe(0);
    expect(container.querySelectorAll(".bn-minimap-group-heading").length).toBe(1);
  });

  it("does not render division when only themes exist", async () => {
    const themesOnly: QuotesListResponse = {
      ...MOCK_RESPONSE,
      sections: [],
    };
    (globalThis.fetch as Mock) = vi.fn().mockResolvedValue({
      ok: true,
      json: () => Promise.resolve(themesOnly),
    });

    const { container } = render(<Minimap />);
    await act(async () => {
      await new Promise((r) => setTimeout(r, 0));
    });

    expect(container.querySelectorAll(".bn-minimap-division").length).toBe(0);
    expect(container.querySelectorAll(".bn-minimap-group-heading").length).toBe(1);
  });

  it("renders 2000 quote lines without error (stress test)", async () => {
    const largeResponse: QuotesListResponse = {
      sections: [
        {
          cluster_id: 1,
          screen_label: "All Quotes",
          description: "Stress test section",
          display_order: 1,
          edited_label: null,
          edited_description: null,
          is_new: false,
          quotes: Array.from({ length: 2000 }, (_, i) => makeQuote(i)),
        },
      ],
      themes: [],
      total_quotes: 2000,
      total_hidden: 0,
      total_starred: 0,
      has_moderator: false,
    };
    (globalThis.fetch as Mock) = vi.fn().mockResolvedValue({
      ok: true,
      json: () => Promise.resolve(largeResponse),
    });

    const { container } = render(<Minimap />);
    await act(async () => {
      await new Promise((r) => setTimeout(r, 0));
    });

    const quoteLines = container.querySelectorAll(".bn-minimap-quote");
    expect(quoteLines.length).toBe(2000);
  });

  it("stays single-column (no `multi` class) when no quote grid is present", async () => {
    const { container } = render(<Minimap />);
    await act(async () => {
      await new Promise((r) => setTimeout(r, 0));
    });
    const content = container.querySelector(".bn-minimap-content") as HTMLElement;
    expect(content.classList.contains("multi")).toBe(false);
    expect(content.style.getPropertyValue("--bn-minimap-cols")).toBe("");
    // Sections are still wrapped (2 sections + 1 theme) — the wrapper is inert at N=1.
    expect(container.querySelectorAll(".bn-minimap-section").length).toBe(3);
  });

  it("re-sizes the viewport indicator when the page height changes without scrolling", async () => {
    // Starred → All grows the page with no scroll or resize event. The
    // indicator measured on the short page covers the whole strip; it must
    // shrink once the page grows.
    const roCallbacks: ResizeObserverCallback[] = [];
    const origRO = globalThis.ResizeObserver;
    globalThis.ResizeObserver = class {
      constructor(cb: ResizeObserverCallback) {
        roCallbacks.push(cb);
      }
      observe() {}
      unobserve() {}
      disconnect() {}
    } as unknown as typeof ResizeObserver;

    let pageHeight = 800; // short, filtered page: one screen tall
    const docEl = document.documentElement;
    const scrollHeightSpy = vi
      .spyOn(docEl, "scrollHeight", "get")
      .mockImplementation(() => pageHeight);
    const innerHeight = window.innerHeight;
    Object.defineProperty(window, "innerHeight", { configurable: true, value: 800 });
    const contentHeightSpy = vi
      .spyOn(HTMLElement.prototype, "scrollHeight", "get")
      .mockImplementation(function (this: HTMLElement) {
        return this === docEl ? pageHeight : 400;
      });

    const settle = () =>
      act(async () => {
        await new Promise((r) => setTimeout(r, 50));
      });

    try {
      const { container } = render(<Minimap />);
      await settle(); // data arrives; the effect schedules its first frame
      await settle(); // that frame measures
      const viewport = container.querySelector(".bn-minimap-viewport") as HTMLElement;
      expect(viewport.style.height).toBe("400px"); // whole strip

      pageHeight = 8000; // filter cleared: ten screens tall
      await act(async () => {
        roCallbacks.forEach((cb) => cb([], {} as ResizeObserver));
      });
      await settle();
      expect(viewport.style.height).toBe("40px"); // 800 / 8000 of 400
    } finally {
      scrollHeightSpy.mockRestore();
      contentHeightSpy.mockRestore();
      Object.defineProperty(window, "innerHeight", { configurable: true, value: innerHeight });
      globalThis.ResizeObserver = origRO;
    }
  });

  it("mirrors the live quote grid's column count (multi-column)", async () => {
    // Fake a 3-column quote grid in the DOM for the minimap to read.
    const grid = document.createElement("div");
    grid.className = "quote-group";
    document.body.appendChild(grid);

    const origRO = globalThis.ResizeObserver;
    globalThis.ResizeObserver = class {
      observe() {}
      unobserve() {}
      disconnect() {}
    } as unknown as typeof ResizeObserver;

    const orig = window.getComputedStyle.bind(window);
    const gcs = vi
      .spyOn(window, "getComputedStyle")
      .mockImplementation(((el: Element, pseudo?: string | null) =>
        el === grid
          ? ({ gridTemplateColumns: "120px 120px 120px" } as CSSStyleDeclaration)
          : orig(el, pseudo)) as typeof window.getComputedStyle);

    try {
      const { container } = render(<Minimap />);
      await act(async () => {
        await new Promise((r) => setTimeout(r, 0));
      });

      const content = container.querySelector(".bn-minimap-content") as HTMLElement;
      expect(content.classList.contains("multi")).toBe(true);
      expect(content.style.getPropertyValue("--bn-minimap-cols")).toBe("3");
      expect(container.querySelectorAll(".bn-minimap-section").length).toBe(3);
    } finally {
      gcs.mockRestore();
      globalThis.ResizeObserver = origRO;
      grid.remove();
    }
  });
});
