import { describe, it, expect, beforeEach } from "vitest";
import { buildCsvString } from "./AppLayout";
import { getQuotesSnapshot, initFromQuotes, resetStore } from "../contexts/QuotesContext";
import type { QuoteResponse } from "../utils/types";

// The Mac menu's Copy as CSV builds its rows here, apart from the server's CSV route. Its
// time column is when the quote is said, as on the card (docs/design-quote-play-from.md).

function makeQuote(overrides: Partial<QuoteResponse>): QuoteResponse {
  return {
    dom_id: "q-p1-26", text: "The navigation was hidden", verbatim_excerpt: "",
    participant_id: "p1", session_id: "s1", speaker_name: "Alice",
    start_timecode: 26, end_timecode: 35, sentiment: null, intensity: 1,
    researcher_context: null, quote_type: "screen_specific", topic_label: "Dashboard",
    is_starred: false, is_hidden: false, edited_text: null, tags: [], deleted_badges: [],
    proposed_tags: [], segment_index: 3,
    ...overrides,
  };
}

describe("Copy as CSV from the Mac menu", () => {
  beforeEach(() => resetStore());

  it("gives a quote's time as when it is said, and the stored start when that is unknown", () => {
    initFromQuotes([
      makeQuote({ speech_start: 29.4 }),
      makeQuote({ dom_id: "q-p1-70", start_timecode: 70, text: "Second" }),
    ], true);
    const rows = buildCsvString(null, getQuotesSnapshot()).split("\n").slice(1);
    expect(rows[0].split(",")[0]).toBe("00:29");
    expect(rows[1].split(",")[0]).toBe("01:10");
  });
});
