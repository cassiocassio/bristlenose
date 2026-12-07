import { beforeEach, describe, expect, it } from "vitest";
import { getQuotesSnapshot, resetStore, setSearchQuery } from "../contexts/QuotesContext";
import { agentSetQuoteView, askUncoveredDelta } from "./agentBridge";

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
