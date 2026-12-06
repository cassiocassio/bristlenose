import { beforeEach, describe, expect, it } from "vitest";
import { getQuotesSnapshot, resetStore, setSearchQuery } from "../contexts/QuotesContext";
import { agentSetQuoteView } from "./agentBridge";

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
