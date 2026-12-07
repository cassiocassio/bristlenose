import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { getQuotesSnapshot, resetStore, setSearchQuery } from "../contexts/QuotesContext";
import { resetSignalStore, setSignals } from "../contexts/SignalStore";
import { publishQuoteGrouping, resetQuoteGroupingSlot } from "../contexts/QuoteGroupingSlot";
import type { UnifiedSignal } from "./types";
import { signalDomId } from "./signalDedup";
import { agentClearReveal, agentReveal, agentSetQuoteView, askUncoveredDelta } from "./agentBridge";

describe("Ask quote views", () => {
  beforeEach(() => resetStore());

  it("opens Starred and clears a narrower search", () => {
    setSearchQuery("delivery");
    expect(agentSetQuoteView("starred")).toMatchObject({ viewMode: "starred", query: "", tokens: [] });
    expect(getQuotesSnapshot().viewMode).toBe("starred");
  });

  it("refuses unknown modes without changing the view or search", () => {
    setSearchQuery("delivery");
    expect(agentSetQuoteView("hidden")).toEqual({ error: "unknown quote view" });
    expect(getQuotesSnapshot()).toMatchObject({ viewMode: "all", searchQuery: "delivery" });
  });
});

describe("Ask pending reveal", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => { agentClearReveal(); document.body.replaceChildren(); resetSignalStore(); vi.useRealTimers(); vi.restoreAllMocks(); });

  it.each(["wheel", "touchmove", "keydown", "pointerdown"])("stops a pending heading reveal on %s", async (eventType) => {
    const pending = agentReveal({ kind: "section", label: "Checkout" });
    window.dispatchEvent(new Event(eventType));
    const heading = document.createElement("h3");
    heading.id = "section-1";
    heading.textContent = "Checkout";
    Object.defineProperty(heading, "offsetParent", { value: document.body });
    heading.scrollIntoView = vi.fn();
    document.body.append(heading);
    await vi.advanceTimersByTimeAsync(100);
    expect(await pending).toBeNull();
    expect(heading.scrollIntoView).not.toHaveBeenCalled();
  });

  it("lets a new reveal replace a still-pending one", async () => {
    const pending = agentReveal({ kind: "section", label: "Checkout" });
    const quote = document.createElement("div");
    quote.id = "q-p1-10";
    quote.scrollIntoView = vi.fn();
    document.body.append(quote);
    expect(await agentReveal({ kind: "quote", id: quote.id })).toBe(quote.id);
    await vi.advanceTimersByTimeAsync(100);
    expect(await pending).toBeNull();
    expect(quote.scrollIntoView).toHaveBeenCalledOnce();
  });

  it("does not scroll a signal card that mounts after the researcher takes over", async () => {
    const signal: UnifiedSignal = { key: "section|Checkout|confusion", location: "Checkout", sourceType: "section",
      anchor: "section-1", columnLabel: "confusion", colourSet: "", codebookName: "", participants: [],
      nEff: 1, meanIntensity: 1, concentration: 1, compositeSignal: 1, quotes: [] };
    setSignals([signal]);
    const pending = agentReveal({ kind: "signal", label: "Checkout", column: "confusion" });
    window.dispatchEvent(new Event("pointerdown"));
    const card = document.createElement("div");
    card.id = signalDomId(signal);
    card.scrollIntoView = vi.fn();
    document.body.append(card);
    await vi.advanceTimersByTimeAsync(100);
    expect(await pending).toBeNull();
    expect(card.scrollIntoView).not.toHaveBeenCalled();
  });
});

describe("Ask signal references", () => {
  afterEach(() => { document.body.replaceChildren(); resetSignalStore(); resetQuoteGroupingSlot(); vi.restoreAllMocks(); });

  it("opens the requested location before scrolling its signal card", async () => {
    const signal: UnifiedSignal = { key: "section|Checkout|confusion", location: "Checkout", sourceType: "section",
      anchor: "section-1", columnLabel: "confusion", colourSet: "", codebookName: "", participants: [],
      nEff: 1, meanIntensity: 1, concentration: 1, compositeSignal: 1, quotes: [] };
    setSignals([signal]);
    const scroll = vi.fn();
    const focus = (event: Event) => {
      expect((event as CustomEvent).detail.key).toBe(signal.key);
      const card = document.createElement("div");
      card.id = signalDomId(signal);
      card.scrollIntoView = scroll;
      document.body.append(card);
    };
    window.addEventListener("bn:signal-focus", focus, { once: true });
    expect(await agentReveal({ kind: "signal", label: "Checkout", column: "confusion", sourceType: "section" })).toBe(signalDomId(signal));
    expect(scroll).toHaveBeenCalledOnce();
  });

  it("does not guess when a signal reference is ambiguous", async () => {
    const signal: UnifiedSignal = { key: "one", location: "Checkout", sourceType: "section",
      anchor: "section-1", columnLabel: "confusion", colourSet: "", codebookName: "", participants: [],
      nEff: 1, meanIntensity: 1, concentration: 1, compositeSignal: 1, quotes: [] };
    setSignals([signal, { ...signal, key: "two" }]);
    const focus = vi.fn();
    window.addEventListener("bn:signal-focus", focus, { once: true });
    expect(await agentReveal({ kind: "signal", label: "Checkout", column: "confusion" })).toBeNull();
    expect(focus).not.toHaveBeenCalled();
    window.removeEventListener("bn:signal-focus", focus);
  });

  it("opens the temporary sections grouping for a section reference", async () => {
    const scroll = vi.fn();
    const arriveSections = vi.fn(() => {
      const heading = document.createElement("h3");
      heading.id = "section-1";
      heading.innerHTML = '<span class="editable-text">Checkout</span><span> New</span>';
      Object.defineProperty(heading, "offsetParent", { value: document.body });
      heading.scrollIntoView = scroll;
      document.body.append(heading);
    });
    publishQuoteGrouping({ shown: "session", controlVisible: true, choose: vi.fn(), arriveSections });
    expect(await agentReveal({ kind: "section", label: "Checkout" })).toBe("section-1");
    expect(arriveSections).toHaveBeenCalledOnce();
    expect(scroll).toHaveBeenCalledOnce();
  });
});

describe("Ask reveal clearance", () => {
  it("does not move a target outside the card", () => {
    expect(askUncoveredDelta(new DOMRect(20, 300, 100, 50), new DOMRect(400, 250, 300, 250), 800)).toBe(0);
  });

  it("places overlapping targets above a bottom card", () => {
    const cover = new DOMRect(400, 500, 300, 250);
    const target = new DOMRect(450, 550, 100, 80);
    const delta = askUncoveredDelta(target, cover, 800);
    expect(target.bottom - delta).toBeLessThanOrEqual(cover.top - 16);
  });

  it("moves a partly covered quote even when its first line is visible", () => {
    const cover = new DOMRect(400, 500, 300, 250);
    const target = new DOMRect(450, 460, 100, 80);
    const delta = askUncoveredDelta(target, cover, 800);
    expect(target.bottom - delta).toBeLessThanOrEqual(cover.top - 16);
  });

  it("places overlapping targets below a top card", () => {
    const cover = new DOMRect(400, 0, 300, 250);
    const target = new DOMRect(450, 100, 100, 80);
    const delta = askUncoveredDelta(target, cover, 800);
    expect(target.top - delta).toBeGreaterThanOrEqual(cover.bottom + 16);
  });

  it("brings the first line of a tall offscreen quote above the card", () => {
    const cover = new DOMRect(0, 224, 350, 190);
    const target = new DOMRect(50, -35, 300, 172);
    const delta = askUncoveredDelta(target, cover, 414);
    expect(target.top - delta).toBeGreaterThanOrEqual(80);
    expect(target.top - delta + 40).toBeLessThanOrEqual(cover.top - 16);
  });
});
