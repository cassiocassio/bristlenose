import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { getQuotesSnapshot, resetStore, setSearchQuery } from "../contexts/QuotesContext";
import { resetSignalStore, setSignals } from "../contexts/SignalStore";
import { publishQuoteGrouping, resetQuoteGroupingSlot } from "../contexts/QuoteGroupingSlot";
import type { UnifiedSignal } from "./types";
import { signalDomId } from "./signalDedup";
import { agentCancelReveal, agentClearReveal, agentCloseOverlay, agentReveal, agentRevealWithStatus, agentSetQuoteView, agentSnapshot, agentUpdateCoveredRect, askUncoveredDelta, clearAskScrollSpace } from "./agentBridge";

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

  it("distinguishes a cancelled lookup from a missing target", async () => {
    const pending = agentRevealWithStatus({ kind: "section", label: "Checkout" });
    window.dispatchEvent(new Event("wheel"));
    await vi.advanceTimersByTimeAsync(100);
    expect(await pending).toEqual({ id: null, cancelled: true });
    expect(await agentRevealWithStatus({ kind: "quote", id: "missing" })).toEqual({ id: null, cancelled: false });
  });

  it("uses the newest card rectangle while a heading is mounting", async () => {
    const base = { x: 0, y: 400, width: 300, height: 90, viewWidth: window.innerWidth, viewHeight: window.innerHeight };
    const pending = agentReveal({ kind: "section", label: "Checkout", covered: base });
    agentUpdateCoveredRect({ ...base, y: 250, height: 240 });
    const heading = document.createElement("h3");
    heading.id = "section-1";
    heading.textContent = "Checkout";
    Object.defineProperty(heading, "offsetParent", { value: document.body });
    heading.scrollIntoView = vi.fn();
    heading.getBoundingClientRect = () => new DOMRect(100, 100, 100, 30);
    document.body.append(heading);
    await vi.advanceTimersByTimeAsync(100);
    expect(await pending).toBe("section-1");
    await vi.advanceTimersByTimeAsync(200);
    expect(agentSnapshot().lastAskReveal?.covered.top).toBe(250);
  });

  it("waits for a screen version and reveals its unique title", async () => {
    let attempts = 0;
    const arrive = (event: Event) => {
      const detail = (event as CustomEvent<{ screen: string; session: string; status: string }>).detail;
      expect(detail.screen).toBe("opaque");
      expect(detail.session).toBe("s2");
      if (++attempts === 1) { detail.status = "pending"; return; }
      const heading = document.createElement("h1");
      heading.id = "screens-ask-heading";
      heading.scrollIntoView = vi.fn();
      document.body.append(heading);
      detail.status = "ready";
    };
    window.addEventListener("bn:screen-arrive", arrive);
    try {
      const pending = agentRevealWithStatus({ kind: "screen", screen: "opaque", session: "s2" });
      await vi.advanceTimersByTimeAsync(100);
      expect(await pending).toEqual({ id: "screens-ask-heading", cancelled: false });
      expect(document.getElementById("screens-ask-heading")?.scrollIntoView).toHaveBeenCalledOnce();
    } finally { window.removeEventListener("bn:screen-arrive", arrive); }
  });

  it("rejects duplicate screen headings even if the lens reports ready", async () => {
    document.body.innerHTML = '<h1 id="screens-ask-heading"></h1><h1 id="screens-ask-heading"></h1>';
    document.querySelectorAll<HTMLElement>("#screens-ask-heading").forEach((node) => { node.scrollIntoView = vi.fn(); });
    const arrive = (event: Event) => { (event as CustomEvent<{ status: string }>).detail.status = "ready"; };
    window.addEventListener("bn:screen-arrive", arrive);
    try {
      expect(await agentReveal({ kind: "screen", screen: "opaque", session: "s2" })).toBeNull();
    } finally { window.removeEventListener("bn:screen-arrive", arrive); }
  });

  it("does not reveal a screen after user cancellation", async () => {
    const arrive = (event: Event) => { (event as CustomEvent<{ status: string }>).detail.status = "pending"; };
    window.addEventListener("bn:screen-arrive", arrive);
    try {
      const pending = agentRevealWithStatus({ kind: "screen", screen: "opaque", session: "s2" });
      window.dispatchEvent(new Event("wheel"));
      await vi.advanceTimersByTimeAsync(100);
      expect(await pending).toEqual({ id: null, cancelled: true });
    } finally { window.removeEventListener("bn:screen-arrive", arrive); }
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

  it("lets a native card gesture cancel a pending reveal", async () => {
    const pending = agentReveal({ kind: "section", label: "Checkout" });
    agentCancelReveal();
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

describe("Ask reveal at page ends", () => {
  let center: HTMLElement;
  let scroll = 0;
  const originalHeight = Object.getOwnPropertyDescriptor(window, "innerHeight");
  const originalWidth = Object.getOwnPropertyDescriptor(window, "innerWidth");
  const originalScrollY = Object.getOwnPropertyDescriptor(window, "scrollY");
  const originalScrollHeight = Object.getOwnPropertyDescriptor(document.documentElement, "scrollHeight");

  beforeEach(() => {
    vi.useFakeTimers();
    document.body.innerHTML = '<div class="layout"><div class="center" style="padding-top: 5px; padding-bottom: 20px !important"><div id="q-p1-10"></div></div></div>';
    center = document.querySelector<HTMLElement>(".center")!;
    scroll = 0;
    Object.defineProperty(window, "innerHeight", { configurable: true, value: 500 });
    Object.defineProperty(window, "innerWidth", { configurable: true, value: 1000 });
    Object.defineProperty(window, "scrollY", { configurable: true, get: () => scroll });
    Object.defineProperty(document.documentElement, "scrollHeight", { configurable: true, get: () =>
      1000 + (parseFloat(center.style.paddingTop) - 5) + (parseFloat(center.style.paddingBottom) - 20) });
    vi.spyOn(window, "scrollBy").mockImplementation((options) => {
      const value = options as unknown as ScrollToOptions | number;
      const delta = typeof value === "object" ? value.top ?? 0 : 0;
      scroll = Math.max(0, Math.min(document.documentElement.scrollHeight - window.innerHeight, scroll + delta));
    });
  });

  afterEach(() => {
    agentClearReveal();
    clearAskScrollSpace();
    document.body.replaceChildren();
    if (originalHeight) Object.defineProperty(window, "innerHeight", originalHeight);
    if (originalWidth) Object.defineProperty(window, "innerWidth", originalWidth);
    if (originalScrollY) Object.defineProperty(window, "scrollY", originalScrollY);
    if (originalScrollHeight) Object.defineProperty(document.documentElement, "scrollHeight", originalScrollHeight);
    else delete (document.documentElement as unknown as Record<string, unknown>).scrollHeight;
    vi.useRealTimers();
    vi.restoreAllMocks();
  });

  function targetAt(documentY: number): HTMLElement {
    const target = document.getElementById("q-p1-10")!;
    target.scrollIntoView = vi.fn();
    target.getBoundingClientRect = () => new DOMRect(100, documentY + parseFloat(center.style.paddingTop) - 5 - scroll, 100, 30);
    return target;
  }

  it("keeps a screen heading clear of the floating card", async () => {
    scroll = 300;
    const target = targetAt(600);
    target.id = "screens-ask-heading";
    const arrive = (event: Event) => { (event as CustomEvent<{ status: string }>).detail.status = "ready"; };
    window.addEventListener("bn:screen-arrive", arrive);
    try {
      const covered = { x: 0, y: 250, width: 300, height: 240, viewWidth: 1000, viewHeight: 500 };
      expect(await agentReveal({ kind: "screen", screen: "opaque", session: "s1", covered }))
        .toBe("screens-ask-heading");
      await vi.advanceTimersByTimeAsync(600);
      expect(target.getBoundingClientRect().bottom).toBeLessThanOrEqual(234);
    } finally { window.removeEventListener("bn:screen-arrive", arrive); }
  });

  it("adds only missing bottom space and restores prior inline padding", async () => {
    scroll = 500;
    const target = targetAt(950);
    const covered = { x: 0, y: 300, width: 300, height: 190, viewWidth: 1000, viewHeight: 500 };
    await agentReveal({ kind: "quote", id: target.id, covered });
    await vi.advanceTimersByTimeAsync(600);
    expect(target.getBoundingClientRect().bottom).toBeLessThanOrEqual(284);
    expect(parseFloat(center.style.paddingBottom)).toBeGreaterThan(20);
    clearAskScrollSpace();
    expect(center.style.paddingBottom).toBe("20px");
    expect(center.style.getPropertyPriority("padding-bottom")).toBe("important");
  });

  it("uses the grown rectangle before the first correction", async () => {
    scroll = 300;
    const target = targetAt(600);
    const covered = { x: 0, y: 400, width: 300, height: 90, viewWidth: 1000, viewHeight: 500 };
    await agentReveal({ kind: "quote", id: target.id, covered });
    agentUpdateCoveredRect({ ...covered, y: 250, height: 240 });
    await vi.advanceTimersByTimeAsync(600);
    expect(target.getBoundingClientRect().bottom).toBeLessThanOrEqual(234);
    expect(agentSnapshot().lastAskReveal?.covered.top).toBe(250);
  });

  it("uses ordered native rectangles across reveal and update races", async () => {
    scroll = 300;
    const target = targetAt(600);
    const small = { x: 0, y: 400, width: 300, height: 90, viewWidth: 1000, viewHeight: 500 };
    const grown = { ...small, y: 250, height: 240 };

    // A newer update wins even when an older async message arrives afterwards.
    await agentReveal({ kind: "quote", id: target.id, covered: small, coveredRevision: 10000 });
    await vi.advanceTimersByTimeAsync(200);
    agentUpdateCoveredRect(grown, 10002);
    agentUpdateCoveredRect(small, 10001);
    agentUpdateCoveredRect(small, Number.NaN);
    await vi.advanceTimersByTimeAsync(600);
    expect(agentSnapshot().lastAskReveal?.covered.top).toBe(250);
    expect(target.getBoundingClientRect().bottom).toBeLessThanOrEqual(234);

    // A geometry update can arrive before a reveal carrying an older snapshot.
    agentClearReveal();
    scroll = 300;
    agentUpdateCoveredRect(grown, 10004);
    await agentReveal({ kind: "quote", id: target.id, covered: small, coveredRevision: 10003 });
    await vi.advanceTimersByTimeAsync(600);
    expect(agentSnapshot().lastAskReveal?.covered.top).toBe(250);
    expect(target.getBoundingClientRect().bottom).toBeLessThanOrEqual(234);

    // A newer snapshot also blocks a delayed older geometry message.
    agentClearReveal();
    scroll = 300;
    vi.mocked(window.scrollBy).mockClear();
    await agentReveal({ kind: "quote", id: target.id, covered: small, coveredRevision: 10006 });
    agentUpdateCoveredRect(grown, 10005);
    await vi.advanceTimersByTimeAsync(200);
    expect(window.scrollBy).not.toHaveBeenCalled();
    expect(agentSnapshot().lastAskReveal?.covered.top).toBe(400);
    agentUpdateCoveredRect(grown, 10007);
    await vi.advanceTimersByTimeAsync(600);
    expect(target.getBoundingClientRect().bottom).toBeLessThanOrEqual(234);
  });

  it("does not apply a remembered card rectangle to a reveal without a card", async () => {
    scroll = 300;
    const target = targetAt(600);
    const covered = { x: 0, y: 250, width: 300, height: 240, viewWidth: 1000, viewHeight: 500 };
    agentUpdateCoveredRect(covered, 10008);
    await agentReveal({ kind: "quote", id: target.id });
    await vi.advanceTimersByTimeAsync(600);
    expect(window.scrollBy).not.toHaveBeenCalled();
    expect(agentSnapshot().lastAskReveal).toBeNull();
  });

  it("rejects delayed close and reveal messages across a card reopening", async () => {
    scroll = 300;
    const target = targetAt(600);
    const small = { x: 0, y: 400, width: 300, height: 90, viewWidth: 1000, viewHeight: 500 };
    const grown = { ...small, y: 250, height: 240 };
    await agentReveal({ kind: "quote", id: target.id, covered: small, coveredRevision: 20000 });
    await vi.advanceTimersByTimeAsync(200);
    agentUpdateCoveredRect(grown, 20002);
    expect(agentCloseOverlay(20001)).toBe(false); // stale cleanup cannot cancel the new card
    expect(agentCloseOverlay(Number.NaN)).toBe(false);
    await vi.advanceTimersByTimeAsync(600);
    expect(target.getBoundingClientRect().bottom).toBeLessThanOrEqual(234);

    expect(agentCloseOverlay(20003)).toBe(true);
    expect(agentSnapshot().lastAskReveal).toBeNull();
    expect(await agentRevealWithStatus({ kind: "quote", id: target.id, covered: grown, coveredRevision: 20002 }))
      .toEqual({ id: null, cancelled: true });
    agentUpdateCoveredRect(grown, 20002);
    scroll = 300;
    await agentReveal({ kind: "quote", id: target.id, covered: small, coveredRevision: 20004 });
    await vi.advanceTimersByTimeAsync(200);
    expect(await agentRevealWithStatus({ kind: "quote", id: target.id, covered: grown, coveredRevision: 20002 }))
      .toEqual({ id: null, cancelled: true }); // must not replace the reopened card's active reveal
    expect(agentCloseOverlay(20003)).toBe(false);
    agentUpdateCoveredRect(grown, 20005);
    await vi.advanceTimersByTimeAsync(600);
    expect(target.getBoundingClientRect().bottom).toBeLessThanOrEqual(234);
    expect(agentSnapshot().lastAskReveal?.covered.top).toBe(250);
  });

  it("orders detached reveals against delayed closes and older jumps", async () => {
    const pending = agentRevealWithStatus({ kind: "section", label: "Checkout", coveredRevision: 30002 });
    expect(agentCloseOverlay(30001)).toBe(false);
    expect(await agentRevealWithStatus({ kind: "quote", id: "stale", coveredRevision: 30000 }))
      .toEqual({ id: null, cancelled: true });
    const heading = document.createElement("h3");
    heading.id = "section-detached";
    heading.textContent = "Checkout";
    Object.defineProperty(heading, "offsetParent", { value: document.body });
    heading.scrollIntoView = vi.fn();
    document.body.append(heading);
    await vi.advanceTimersByTimeAsync(100);
    expect(await pending).toEqual({ id: heading.id, cancelled: false });
    expect(heading.scrollIntoView).toHaveBeenCalledOnce();

    // An older covered reveal must not replace a newer pending reveal.
    const grown = { x: 0, y: 250, width: 300, height: 240, viewWidth: 1000, viewHeight: 500 };
    const next = agentRevealWithStatus({ kind: "section", label: "Billing", covered: grown, coveredRevision: 30004 });
    expect(await agentRevealWithStatus({ kind: "quote", id: "stale", covered: grown, coveredRevision: 30003 }))
      .toEqual({ id: null, cancelled: true });
    const billing = document.createElement("h3");
    billing.id = "section-billing";
    billing.textContent = "Billing";
    Object.defineProperty(billing, "offsetParent", { value: document.body });
    billing.scrollIntoView = vi.fn();
    billing.getBoundingClientRect = () => new DOMRect(100, 100, 100, 30);
    document.body.append(billing);
    await vi.advanceTimersByTimeAsync(100);
    expect(await next).toEqual({ id: billing.id, cancelled: false });

    // An old detached call must not replace a reopened card's newer state.
    agentUpdateCoveredRect(grown, 30007);
    expect(await agentRevealWithStatus({ kind: "quote", id: "stale", coveredRevision: 30006 }))
      .toEqual({ id: null, cancelled: true });
  });

  it("re-clears a settled target when the card grows", async () => {
    scroll = 300;
    const target = targetAt(600);
    const covered = { x: 0, y: 400, width: 300, height: 90, viewWidth: 1000, viewHeight: 500 };
    await agentReveal({ kind: "quote", id: target.id, covered });
    await vi.advanceTimersByTimeAsync(200);
    expect(window.scrollBy).not.toHaveBeenCalled();
    agentUpdateCoveredRect({ ...covered, y: 250, height: 240 });
    await vi.advanceTimersByTimeAsync(600);
    expect(target.getBoundingClientRect().bottom).toBeLessThanOrEqual(234);
    expect(agentSnapshot().lastAskReveal?.covered.top).toBe(250);
  });

  it.each(["wheel", "touchmove", "keydown", "pointerdown"])("does not re-clear after researcher %s", async (type) => {
    scroll = 300;
    const target = targetAt(600);
    const covered = { x: 0, y: 400, width: 300, height: 90, viewWidth: 1000, viewHeight: 500 };
    await agentReveal({ kind: "quote", id: target.id, covered });
    await vi.advanceTimersByTimeAsync(200);
    window.dispatchEvent(new Event(type));
    agentUpdateCoveredRect({ ...covered, y: 250, height: 240 });
    await vi.advanceTimersByTimeAsync(600);
    expect(window.scrollBy).not.toHaveBeenCalled();
    expect(agentSnapshot().lastAskReveal).toBeNull();
  });

  it("updates only the newest target and ignores invalid rectangles", async () => {
    scroll = 300;
    const first = targetAt(600);
    const second = document.createElement("div");
    second.id = "q-p2-20";
    second.scrollIntoView = vi.fn();
    second.getBoundingClientRect = () => new DOMRect(100, 600 + parseFloat(center.style.paddingTop) - 5 - scroll, 100, 30);
    center.append(second);
    const covered = { x: 0, y: 400, width: 300, height: 90, viewWidth: 1000, viewHeight: 500 };
    await agentReveal({ kind: "quote", id: first.id, covered });
    await vi.advanceTimersByTimeAsync(200);
    await agentReveal({ kind: "quote", id: second.id, covered });
    await vi.advanceTimersByTimeAsync(200);
    const firstRect = vi.spyOn(first, "getBoundingClientRect");
    agentUpdateCoveredRect({ ...covered, y: Number.NaN });
    await vi.advanceTimersByTimeAsync(200);
    expect(window.scrollBy).not.toHaveBeenCalled();
    agentUpdateCoveredRect({ ...covered, y: 250, height: 240 });
    await vi.advanceTimersByTimeAsync(600);
    expect(firstRect).not.toHaveBeenCalled();
    expect(second.getBoundingClientRect().bottom).toBeLessThanOrEqual(234);
    expect(agentSnapshot().lastAskReveal?.id).toBe(second.id);
  });

  it("does not resume a removed target when a rectangle changes", async () => {
    scroll = 300;
    const target = targetAt(600);
    const covered = { x: 0, y: 400, width: 300, height: 90, viewWidth: 1000, viewHeight: 500 };
    await agentReveal({ kind: "quote", id: target.id, covered });
    await vi.advanceTimersByTimeAsync(200);
    target.remove();
    agentUpdateCoveredRect({ ...covered, y: 250, height: 240 });
    center.append(target);
    agentUpdateCoveredRect({ ...covered, y: 200, height: 290 });
    await vi.advanceTimersByTimeAsync(600);
    expect(window.scrollBy).not.toHaveBeenCalled();
  });

  it("does not re-clear after a native card gesture or closing Ask", async () => {
    scroll = 300;
    const target = targetAt(600);
    const covered = { x: 0, y: 400, width: 300, height: 90, viewWidth: 1000, viewHeight: 500 };
    for (const cancel of [agentCancelReveal, agentClearReveal]) {
      await agentReveal({ kind: "quote", id: target.id, covered });
      await vi.advanceTimersByTimeAsync(200);
      cancel();
      agentUpdateCoveredRect({ ...covered, y: 250, height: 240 });
      await vi.advanceTimersByTimeAsync(600);
      expect(window.scrollBy).not.toHaveBeenCalled();
    }
  });

  it("stops a scheduled correction when the native card is moved", async () => {
    scroll = 500;
    const target = targetAt(950);
    const covered = { x: 0, y: 300, width: 300, height: 190, viewWidth: 1000, viewHeight: 500 };
    await agentReveal({ kind: "quote", id: target.id, covered });
    agentCancelReveal();
    await vi.advanceTimersByTimeAsync(600);
    expect(window.scrollBy).not.toHaveBeenCalled();
    expect(center.style.paddingBottom).toBe("20px");
  });

  it("adds top space when a top card covers a target at the start", async () => {
    const target = targetAt(90);
    const covered = { x: 0, y: 0, width: 300, height: 250, viewWidth: 1000, viewHeight: 500 };
    await agentReveal({ kind: "quote", id: target.id, covered });
    await vi.advanceTimersByTimeAsync(600);
    expect(target.getBoundingClientRect().top).toBeGreaterThanOrEqual(266);
    expect(parseFloat(center.style.paddingTop)).toBeGreaterThan(5);
    clearAskScrollSpace();
    expect(center.style.paddingTop).toBe("5px");
  });

  it("does not add padding when the page already has enough scroll range", async () => {
    scroll = 300;
    const target = targetAt(600);
    const covered = { x: 0, y: 200, width: 300, height: 200, viewWidth: 1000, viewHeight: 500 };
    await agentReveal({ kind: "quote", id: target.id, covered });
    await vi.advanceTimersByTimeAsync(600);
    expect(target.getBoundingClientRect().bottom).toBeLessThanOrEqual(184);
    expect(center.style.paddingTop).toBe("5px");
    expect(center.style.paddingBottom).toBe("20px");
  });

  it("does not overwrite a later external padding change on cleanup", async () => {
    scroll = 500;
    const target = targetAt(950);
    const covered = { x: 0, y: 300, width: 300, height: 190, viewWidth: 1000, viewHeight: 500 };
    await agentReveal({ kind: "quote", id: target.id, covered });
    await vi.advanceTimersByTimeAsync(600);
    center.style.paddingBottom = "333px";
    clearAskScrollSpace();
    expect(center.style.paddingBottom).toBe("333px");
  });

  it("clears temporary space when a later reveal has no card", async () => {
    scroll = 500;
    const target = targetAt(950);
    const covered = { x: 0, y: 300, width: 300, height: 190, viewWidth: 1000, viewHeight: 500 };
    await agentReveal({ kind: "quote", id: target.id, covered });
    await vi.advanceTimersByTimeAsync(600);
    expect(parseFloat(center.style.paddingBottom)).toBeGreaterThan(20);
    await agentReveal({ kind: "quote", id: target.id });
    expect(center.style.paddingBottom).toBe("20px");
  });

  it("does not add space when the card leaves no readable vertical band", async () => {
    const target = targetAt(90);
    const covered = { x: 0, y: 0, width: 300, height: 500, viewWidth: 1000, viewHeight: 500 };
    await agentReveal({ kind: "quote", id: target.id, covered });
    await vi.advanceTimersByTimeAsync(600);
    expect(center.style.paddingTop).toBe("5px");
    expect(center.style.paddingBottom).toBe("20px");
    expect(window.scrollBy).not.toHaveBeenCalled();
  });
});

describe("Ask Discussion reference reveal", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => { agentClearReveal(); document.body.replaceChildren(); vi.useRealTimers(); vi.restoreAllMocks(); });

  it("waits for the lens then scrolls the uniquely identified item heading", async () => {
    const node = document.createElement("div");
    node.className = "dl-content";
    node.innerHTML = '<div class="dl-item" data-item="a"><h3 id="item-a">Question</h3></div>';
    document.body.append(node);
    const heading = node.querySelector("h3")!;
    heading.scrollIntoView = vi.fn();
    let ready = false;
    const arrive = (event: Event) => {
      const detail = (event as CustomEvent).detail;
      detail.status = ready ? "ready" : "pending";
      detail.location = "content";
    };
    window.addEventListener("bn:discussion-arrive", arrive);
    try {
      const result = agentReveal({ kind: "discussion_item", id: "a" });
      expect(heading.scrollIntoView).not.toHaveBeenCalled();
      ready = true;
      await vi.advanceTimersByTimeAsync(100);
      expect(await result).toBe("item-a");
      expect(heading.scrollIntoView).toHaveBeenCalledOnce();
    } finally { window.removeEventListener("bn:discussion-arrive", arrive); }
  });

  it("refuses duplicate rendered destinations even if the lens reports ready", async () => {
    const container = document.createElement("div");
    container.className = "dl-nav";
    container.innerHTML = '<div class="dl-row" data-id="a" id="one"></div><div class="dl-row" data-id="a" id="two"></div>';
    document.body.append(container);
    container.querySelectorAll<HTMLElement>(".dl-row").forEach((node) => { node.scrollIntoView = vi.fn(); });
    const arrive = (event: Event) => { Object.assign((event as CustomEvent).detail, { status: "ready", location: "navigator" }); };
    window.addEventListener("bn:discussion-arrive", arrive);
    try { expect(await agentReveal({ kind: "discussion_item", id: "a" })).toBeNull(); }
    finally { window.removeEventListener("bn:discussion-arrive", arrive); }
  });

  it("does not scroll after the researcher interrupts a pending arrival", async () => {
    const arrive = (event: Event) => { (event as CustomEvent).detail.status = "pending"; };
    window.addEventListener("bn:discussion-arrive", arrive);
    try {
      const result = agentReveal({ kind: "discussion_section", id: "a" });
      window.dispatchEvent(new Event("pointerdown"));
      await vi.advanceTimersByTimeAsync(100);
      expect(await result).toBeNull();
    } finally { window.removeEventListener("bn:discussion-arrive", arrive); }
  });
});
