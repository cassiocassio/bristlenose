import { render, screen, fireEvent, act, cleanup } from "@testing-library/react";
import type { BreaksChange } from "../hooks/useCropEdit";
import { QuoteCard } from "./QuoteCard";
import { ANCHOR_SELECTORS } from "../hooks/useAnchorReporter";
import { featureFlags, resetFeatureFlags } from "../utils/featureFlags";
import type { QuoteResponse, ModeratorQuestionResponse, TranscriptSegmentResponse } from "../utils/types";

const NOOP = () => {};

// The moderator-question pill and quote context expansion are parked behind
// flags (see utils/featureFlags.ts). Their behaviour is still specified here —
// a revisit inherits a passing suite, not a rewrite — so the file runs with
// both flags on and the "parked features" describe at the bottom resets them
// to assert what actually ships today.
beforeEach(() => {
  featureFlags.moderatorQuestionPill = true;
  featureFlags.quoteContextExpansion = true;
});

afterEach(resetFeatureFlags);

function makeQuote(overrides: Partial<QuoteResponse> = {}): QuoteResponse {
  return {
    dom_id: "q-p1-26",
    text: "The navigation was hidden behind a hamburger menu",
    verbatim_excerpt: "The navigation was hidden",
    participant_id: "p1",
    session_id: "s1",
    speaker_name: "Alice",
    start_timecode: 26,
    end_timecode: 35,
    sentiment: null,
    intensity: 1,
    researcher_context: null,
    quote_type: "screen_specific",
    topic_label: "Dashboard",
    is_starred: false,
    is_hidden: false,
    edited_text: null,
    tags: [],
    deleted_badges: [],
    proposed_tags: [],
    segment_index: 3,
    ...overrides,
  };
}

const MOD_QUESTION: ModeratorQuestionResponse = {
  text: "What specifically was confusing about it?",
  speaker_code: "m1",
  start_time: 19,
  end_time: 25,
  segment_index: 2,
};

function renderCard(
  overrides: Partial<QuoteResponse> = {},
  extra: {
    moderatorQuestion?: ModeratorQuestionResponse | null;
    isQuestionOpen?: boolean;
    isPillVisible?: boolean;
    onToggleQuestion?: (domId: string) => void;
    canExpandAbove?: boolean;
    canExpandBelow?: boolean;
    onExpandAbove?: () => void;
    onExpandBelow?: () => void;
    exhaustedAbove?: boolean;
    exhaustedBelow?: boolean;
    contextAbove?: TranscriptSegmentResponse[];
    contextBelow?: TranscriptSegmentResponse[];
    hasMedia?: boolean;
  } = {},
) {
  const quote = makeQuote(overrides);
  return render(
    <QuoteCard
      quote={quote}
      displayText={quote.text}
      isStarred={false}
      isHidden={false}
      userTags={[]}
      allTagNames={[]}
      deletedBadges={[]}
      isEdited={false}
      tagVocabulary={[]}
      sessionId="s1"
      hasMedia={extra.hasMedia ?? false}
      hasModerator={true}
      proposedTags={[]}
      flashingTags={new Set()}
      moderatorQuestion={extra.moderatorQuestion ?? null}
      isQuestionOpen={extra.isQuestionOpen ?? false}
      isPillVisible={extra.isPillVisible ?? false}
      canExpandAbove={extra.canExpandAbove}
      canExpandBelow={extra.canExpandBelow}
      onExpandAbove={extra.onExpandAbove}
      onExpandBelow={extra.onExpandBelow}
      exhaustedAbove={extra.exhaustedAbove}
      exhaustedBelow={extra.exhaustedBelow}
      contextAbove={extra.contextAbove}
      contextBelow={extra.contextBelow}
      onToggleStar={NOOP}
      onToggleHide={NOOP}
      onEditCommit={NOOP}
      onTagAdd={NOOP}
      onTagRemove={NOOP}
      onBadgeDelete={NOOP}
      onBadgeRestore={NOOP}
      onProposedAccept={NOOP}
      onProposedDeny={NOOP}
      onToggleQuestion={extra.onToggleQuestion ?? NOOP}
      onQuoteHoverEnter={NOOP}
      onQuoteHoverLeave={NOOP}
      onPillHoverEnter={NOOP}
      onPillHoverLeave={NOOP}
    />,
  );
}

describe("QuoteCard — moderator question", () => {
  it("renders pill button when segment_index > 0", () => {
    renderCard({ segment_index: 3 }, { isPillVisible: true });
    expect(screen.getByTestId("bn-quote-q-p1-26-mod-q")).toBeInTheDocument();
    expect(screen.getByText("Question?")).toBeInTheDocument();
  });

  it("does not render pill when segment_index <= 0", () => {
    renderCard({ segment_index: -1 });
    expect(screen.queryByTestId("bn-quote-q-p1-26-mod-q")).not.toBeInTheDocument();
  });

  it("does not render pill when segment_index = 0", () => {
    renderCard({ segment_index: 0 });
    expect(screen.queryByTestId("bn-quote-q-p1-26-mod-q")).not.toBeInTheDocument();
  });

  it("pill has .visible class when isPillVisible is true", () => {
    renderCard({ segment_index: 3 }, { isPillVisible: true });
    const pill = screen.getByTestId("bn-quote-q-p1-26-mod-q");
    expect(pill.className).toContain("visible");
  });

  it("pill has no .visible class when isPillVisible is false", () => {
    renderCard({ segment_index: 3 }, { isPillVisible: false });
    const pill = screen.getByTestId("bn-quote-q-p1-26-mod-q");
    expect(pill.className).not.toContain("visible");
  });

  it("pill is hidden when isQuestionOpen is true", () => {
    renderCard(
      { segment_index: 3 },
      { isPillVisible: true, isQuestionOpen: true, moderatorQuestion: MOD_QUESTION },
    );
    expect(screen.queryByTestId("bn-quote-q-p1-26-mod-q")).toBeNull();
  });

  it("clicking pill calls onToggleQuestion", async () => {
    const onToggle = vi.fn();
    renderCard(
      { segment_index: 3 },
      { isPillVisible: true, onToggleQuestion: onToggle },
    );
    fireEvent.click(screen.getByTestId("bn-quote-q-p1-26-mod-q"));
    expect(onToggle).toHaveBeenCalledWith("q-p1-26");
  });

  it("shows moderator question block when open with data", () => {
    renderCard(
      { segment_index: 3 },
      { isQuestionOpen: true, moderatorQuestion: MOD_QUESTION },
    );
    const block = screen.getByTestId("bn-quote-q-p1-26-mod-q-block");
    expect(block).toBeInTheDocument();
    expect(screen.getByText(/confusing about it/)).toBeInTheDocument();
  });

  it("hides moderator question block when not open", () => {
    renderCard(
      { segment_index: 3 },
      { isQuestionOpen: false, moderatorQuestion: MOD_QUESTION },
    );
    expect(screen.queryByTestId("bn-quote-q-p1-26-mod-q-block")).not.toBeInTheDocument();
  });

  it("hides moderator question block when data is null", () => {
    renderCard(
      { segment_index: 3 },
      { isQuestionOpen: true, moderatorQuestion: null },
    );
    expect(screen.queryByTestId("bn-quote-q-p1-26-mod-q-block")).not.toBeInTheDocument();
  });

  it("shows more… button for multi-sentence moderator text", () => {
    const longQuestion: ModeratorQuestionResponse = {
      ...MOD_QUESTION,
      text: "First sentence here. And then a second sentence with more detail.",
    };
    renderCard(
      { segment_index: 3 },
      { isQuestionOpen: true, moderatorQuestion: longQuestion },
    );
    expect(screen.getByText("more\u2026")).toBeInTheDocument();
    expect(screen.getByText(/First sentence here\./)).toBeInTheDocument();
  });

  it("clicking more… shows full text", () => {
    const longQuestion: ModeratorQuestionResponse = {
      ...MOD_QUESTION,
      text: "First sentence here. And then a second sentence with more detail.",
    };
    renderCard(
      { segment_index: 3 },
      { isQuestionOpen: true, moderatorQuestion: longQuestion },
    );
    fireEvent.click(screen.getByText("more\u2026"));
    expect(screen.getByText(/And then a second sentence/)).toBeInTheDocument();
    expect(screen.queryByText("more\u2026")).not.toBeInTheDocument();
  });

  it("single-sentence text shows no more… button", () => {
    renderCard(
      { segment_index: 3 },
      { isQuestionOpen: true, moderatorQuestion: MOD_QUESTION },
    );
    expect(screen.queryByText("more\u2026")).not.toBeInTheDocument();
  });

  it("hover zone has cursor:help class when segment_index > 0", () => {
    renderCard({ segment_index: 3 });
    const zone = document.querySelector(".quote-hover-zone");
    expect(zone).toBeInTheDocument();
  });

  it("no hover zone when segment_index <= 0", () => {
    renderCard({ segment_index: -1 });
    expect(document.querySelector(".quote-hover-zone")).not.toBeInTheDocument();
  });

  it("no hover zone when question is open (dismiss via × instead)", () => {
    renderCard(
      { segment_index: 3 },
      { isQuestionOpen: true, moderatorQuestion: MOD_QUESTION },
    );
    expect(document.querySelector(".quote-hover-zone")).not.toBeInTheDocument();
  });
});

describe("QuoteCard — context expansion", () => {
  it("wraps timecode in ExpandableTimecode when expansion callbacks provided", () => {
    renderCard({ start_timecode: 26 }, {
      canExpandAbove: true,
      canExpandBelow: true,
      onExpandAbove: () => {},
      onExpandBelow: () => {},
    });
    expect(screen.getByTestId("bn-quote-q-p1-26-expand")).toBeInTheDocument();
    expect(screen.getByTestId("bn-quote-q-p1-26-expand")).toHaveClass("timecode-expandable");
  });

  it("does not wrap timecode when no expansion callbacks", () => {
    renderCard({ start_timecode: 26 });
    expect(screen.queryByTestId("bn-quote-q-p1-26-expand")).not.toBeInTheDocument();
  });

  it("renders up and down arrows when both can expand", () => {
    renderCard({ start_timecode: 26 }, {
      canExpandAbove: true,
      canExpandBelow: true,
      onExpandAbove: () => {},
      onExpandBelow: () => {},
    });
    expect(screen.getByTestId("bn-quote-q-p1-26-expand-arrow-up")).toBeInTheDocument();
    expect(screen.getByTestId("bn-quote-q-p1-26-expand-arrow-down")).toBeInTheDocument();
  });

  it("calls onExpandAbove when up arrow clicked", () => {
    const onAbove = vi.fn();
    renderCard({ start_timecode: 26 }, {
      canExpandAbove: true,
      canExpandBelow: true,
      onExpandAbove: onAbove,
      onExpandBelow: () => {},
    });
    fireEvent.click(screen.getByTestId("bn-quote-q-p1-26-expand-arrow-up"));
    expect(onAbove).toHaveBeenCalledTimes(1);
  });

  it("calls onExpandBelow when down arrow clicked", () => {
    const onBelow = vi.fn();
    renderCard({ start_timecode: 26 }, {
      canExpandAbove: true,
      canExpandBelow: true,
      onExpandAbove: () => {},
      onExpandBelow: onBelow,
    });
    fireEvent.click(screen.getByTestId("bn-quote-q-p1-26-expand-arrow-down"));
    expect(onBelow).toHaveBeenCalledTimes(1);
  });

  it("disables up arrow when exhaustedAbove is true", () => {
    renderCard({ start_timecode: 26 }, {
      canExpandAbove: true,
      canExpandBelow: true,
      onExpandAbove: () => {},
      onExpandBelow: () => {},
      exhaustedAbove: true,
    });
    expect(screen.getByTestId("bn-quote-q-p1-26-expand-arrow-up")).toBeDisabled();
  });

  it("hides researcher_context when segment_index > 0", () => {
    renderCard({ segment_index: 3, researcher_context: "When asked about the dashboard" });
    expect(screen.queryByText(/When asked about the dashboard/)).not.toBeInTheDocument();
  });

  it("shows researcher_context when segment_index <= 0", () => {
    renderCard({ segment_index: -1, researcher_context: "When asked about the dashboard" });
    expect(screen.getByText(/When asked about the dashboard/)).toBeInTheDocument();
  });

  it("dismiss button calls onToggleQuestion", () => {
    const onToggle = vi.fn();
    renderCard(
      { segment_index: 3 },
      { isQuestionOpen: true, moderatorQuestion: MOD_QUESTION, onToggleQuestion: onToggle },
    );
    fireEvent.click(screen.getByTestId("bn-quote-q-p1-26-mod-q-dismiss"));
    expect(onToggle).toHaveBeenCalledWith("q-p1-26");
  });

  it("moderator question row is above the quote-row (context sits above the quote)", () => {
    renderCard(
      { segment_index: 3 },
      { isQuestionOpen: true, moderatorQuestion: MOD_QUESTION },
    );
    const row = screen.getByTestId("bn-quote-q-p1-26-mod-q-block");
    // The moderator row's parent should be the blockquote (quote-card).
    expect(row.parentElement?.tagName).toBe("BLOCKQUOTE");
    // It should be a .quote-row for alignment.
    expect(row.className).toContain("quote-row");
  });
});

describe("QuoteCard — context segments inside blockquote", () => {
  const makeSeg = (overrides: Partial<TranscriptSegmentResponse> = {}): TranscriptSegmentResponse => ({
    speaker_code: "p1",
    start_time: 20,
    end_time: 25,
    text: "Some context",
    html_text: null,
    is_moderator: false,
    is_quoted: false,
    quote_ids: [],
    segment_index: 2,
    words: null,
    ...overrides,
  });

  it("renders context segments above and below inside the blockquote", () => {
    renderCard({}, {
      contextAbove: [makeSeg({ text: "Before the quote", segment_index: 2, start_time: 20 })],
      contextBelow: [makeSeg({ text: "After the quote", segment_index: 4, start_time: 40 })],
    });
    const above = screen.getByTestId("bn-quote-q-p1-26-ctx-above-0");
    const below = screen.getByTestId("bn-quote-q-p1-26-ctx-below-0");
    // Both should be inside the blockquote.
    expect(above.closest("blockquote")).toBeTruthy();
    expect(below.closest("blockquote")).toBeTruthy();
    expect(screen.getByText("Before the quote")).toBeInTheDocument();
    expect(screen.getByText("After the quote")).toBeInTheDocument();
  });

  it("hides speaker badge when context segment speaker matches quote participant", () => {
    const { container } = renderCard({}, {
      contextBelow: [makeSeg({ speaker_code: "p1", text: "Same speaker" })],
    });
    const ctxSegment = screen.getByTestId("bn-quote-q-p1-26-ctx-below-0");
    expect(ctxSegment.querySelector(".bn-person-badge")).not.toBeInTheDocument();
    // But the quote's own speaker badge should still be there.
    expect(container.querySelector(".speaker .bn-person-badge")).toBeInTheDocument();
  });

  it("shows speaker badge when context segment is a different speaker", () => {
    renderCard({}, {
      contextBelow: [makeSeg({ speaker_code: "m1", is_moderator: true, text: "Moderator question" })],
    });
    const ctxSegment = screen.getByTestId("bn-quote-q-p1-26-ctx-below-0");
    expect(ctxSegment.querySelector(".bn-person-badge")).toBeInTheDocument();
    expect(ctxSegment.querySelector(".bn-person-badge")?.textContent).toContain("m1");
  });

  it("renders no context segments when arrays are empty", () => {
    renderCard({}, { contextAbove: [], contextBelow: [] });
    expect(screen.queryByTestId("bn-quote-q-p1-26-ctx-above-0")).not.toBeInTheDocument();
    expect(screen.queryByTestId("bn-quote-q-p1-26-ctx-below-0")).not.toBeInTheDocument();
  });
});

// ── Parked features (what ships today) ──────────────────────────────────

/**
 * Every test above runs with both flags forced on. These run with the shipped
 * defaults, and each one is the same scenario as a test above — same props,
 * opposite expectation. They exist so flipping a flag on can't be a silent
 * change: turn one on and the matching test here fails immediately.
 */
describe("QuoteCard — parked features render nothing with shipped flags", () => {
  beforeEach(resetFeatureFlags);

  const EXPANSION_PROPS = {
    canExpandAbove: true,
    canExpandBelow: true,
    onExpandAbove: () => {},
    onExpandBelow: () => {},
  };

  it("renders no moderator pill", () => {
    renderCard({ segment_index: 3 }, { isPillVisible: true });
    expect(screen.queryByTestId("bn-quote-q-p1-26-mod-q")).not.toBeInTheDocument();
    expect(screen.queryByText("Question?")).not.toBeInTheDocument();
  });

  it("renders no hover zone over the start of the quote", () => {
    renderCard({ segment_index: 3 });
    expect(document.querySelector(".quote-hover-zone")).not.toBeInTheDocument();
  });

  it("renders no question row even for a quote remembered as open", () => {
    // A researcher who pinned questions open before the flag landed still has
    // those dom_ids in localStorage — they must not restore unclosable.
    renderCard(
      { segment_index: 3 },
      { isQuestionOpen: true, moderatorQuestion: MOD_QUESTION },
    );
    expect(screen.queryByTestId("bn-quote-q-p1-26-mod-q-block")).not.toBeInTheDocument();
    expect(screen.queryByText(/What specifically was confusing/)).not.toBeInTheDocument();
  });

  it("shows researcher_context again on a quote that has a moderator question", () => {
    // The paraphrase was suppressed *because* the pill offered the verbatim
    // question; with the pill parked it is the context affordance again.
    renderCard({ segment_index: 3, researcher_context: "When asked about the dashboard" });
    expect(screen.getByText(/When asked about the dashboard/)).toBeInTheDocument();
  });

  it("renders a plain timecode, with no expansion chevrons", () => {
    renderCard({ start_timecode: 26 }, EXPANSION_PROPS);
    expect(screen.queryByTestId("bn-quote-q-p1-26-expand")).not.toBeInTheDocument();
    expect(screen.queryByTestId("bn-quote-q-p1-26-expand-arrow-up")).not.toBeInTheDocument();
    expect(screen.queryByTestId("bn-quote-q-p1-26-expand-arrow-down")).not.toBeInTheDocument();
  });

  it("renders no context segments even when they are supplied", () => {
    const seg: TranscriptSegmentResponse = {
      speaker_code: "m1",
      start_time: 20,
      end_time: 25,
      text: "Before the quote",
      html_text: null,
      is_moderator: true,
      is_quoted: false,
      quote_ids: [],
      segment_index: 2,
      words: null,
    };
    renderCard({}, { contextAbove: [seg], contextBelow: [{ ...seg, text: "After the quote" }] });
    expect(screen.queryByTestId("bn-quote-q-p1-26-ctx-above-0")).not.toBeInTheDocument();
    expect(screen.queryByTestId("bn-quote-q-p1-26-ctx-below-0")).not.toBeInTheDocument();
  });
});

// ── Quote editing (trim handles) ────────────────────────────────────────

function renderEditableCard(
  overrides: Partial<QuoteResponse> = {},
  extra: {
    isEdited?: boolean;
    onEditCommit?: (domId: string, newText: string | null, breaks?: BreaksChange) => void;
  } = {},
) {
  const quote = makeQuote(overrides);
  return render(
    <QuoteCard
      quote={quote}
      displayText={quote.text}
      isStarred={false}
      isHidden={false}
      userTags={[]}
      allTagNames={[]}
      deletedBadges={[]}
      isEdited={extra.isEdited ?? false}
      tagVocabulary={[]}
      sessionId="s1"
      hasMedia={false}
      hasModerator={true}
      proposedTags={[]}
      flashingTags={new Set()}
      moderatorQuestion={null}
      isQuestionOpen={false}
      isPillVisible={false}
      onToggleStar={NOOP}
      onToggleHide={NOOP}
      onEditCommit={extra.onEditCommit ?? NOOP}
      onTagAdd={NOOP}
      onTagRemove={NOOP}
      onBadgeDelete={NOOP}
      onBadgeRestore={NOOP}
      onProposedAccept={NOOP}
      onProposedDeny={NOOP}
      onToggleQuestion={NOOP}
      onQuoteHoverEnter={NOOP}
      onQuoteHoverLeave={NOOP}
      onPillHoverEnter={NOOP}
      onPillHoverLeave={NOOP}
    />,
  );
}

describe("QuoteCard — editing (trim handles)", () => {
  it("does not render a pencil edit button", () => {
    renderEditableCard();
    expect(document.querySelector(".edit-pencil")).not.toBeInTheDocument();
  });

  it("renders undo button", () => {
    renderEditableCard();
    expect(screen.getByTestId("bn-quote-q-p1-26-undo")).toBeInTheDocument();
  });

  it("undo button has .visible class when isEdited is true", () => {
    renderEditableCard({}, { isEdited: true });
    const btn = screen.getByTestId("bn-quote-q-p1-26-undo");
    expect(btn.className).toContain("visible");
  });

  it("undo button does not have .visible class when isEdited is false", () => {
    renderEditableCard({}, { isEdited: false });
    const btn = screen.getByTestId("bn-quote-q-p1-26-undo");
    expect(btn.className).not.toContain("visible");
  });

  it("undo button calls onEditCommit with original text", () => {
    const onEditCommit = vi.fn();
    renderEditableCard({}, { isEdited: true, onEditCommit });
    fireEvent.click(screen.getByTestId("bn-quote-q-p1-26-undo"));
    expect(onEditCommit).toHaveBeenCalledWith(
      "q-p1-26",
      "The navigation was hidden behind a hamburger menu",
    );
  });

  it("renders smart quotes as separate spans", () => {
    renderEditableCard();
    const smartQuotes = document.querySelectorAll(".smart-quote");
    expect(smartQuotes.length).toBe(2);
    expect(smartQuotes[0].textContent).toBe("\u201c");
    expect(smartQuotes[1].textContent).toBe("\u201d");
  });

  it("quote text is rendered in .quote-text span", () => {
    renderEditableCard();
    expect(screen.getByTestId("bn-quote-q-p1-26-text")).toBeInTheDocument();
    expect(screen.getByTestId("bn-quote-q-p1-26-text").textContent).toBe(
      "The navigation was hidden behind a hamburger menu",
    );
  });
});

// R88: a lens switch from ⌘1–5 or the native sidebar unmounts the card mid-edit.
// WebKit fires no blur for a removed editor, and a blur that did fire committed
// 150 ms later from an editor that was gone, writing the old text back.
describe("QuoteCard — an edit in progress survives the card going away", () => {
  const TYPED = "The navigation was hidden";
  type Commit = (domId: string, newText: string | null, breaks?: BreaksChange) => void;
  function startEditing(onEditCommit: Commit) {
    const view = renderEditableCard({}, { onEditCommit });
    fireEvent.click(screen.getByTestId("bn-quote-q-p1-26-text"));
    const editor = document.querySelector(".crop-editable") as HTMLElement;
    expect(editor).toBeTruthy();
    editor.textContent = TYPED;
    return { ...view, editor };
  }

  it("commits what was typed when the card unmounts with no blur", () => {
    const onEditCommit = vi.fn<Commit>();
    const { unmount } = startEditing(onEditCommit);
    unmount();
    expect(onEditCommit).toHaveBeenCalledTimes(1);
    expect(onEditCommit).toHaveBeenCalledWith("q-p1-26", TYPED);
  });

  it("commits what was typed, once, when a blur is followed by the unmount", () => {
    vi.useFakeTimers();
    try {
      const onEditCommit = vi.fn<Commit>();
      const { unmount, editor } = startEditing(onEditCommit);
      fireEvent.blur(editor);
      unmount();
      vi.advanceTimersByTime(500);
      expect(onEditCommit).toHaveBeenCalledTimes(1);
      expect(onEditCommit).toHaveBeenCalledWith("q-p1-26", TYPED);
    } finally {
      vi.useRealTimers();
    }
  });

  it("writes nothing when an edit was opened and left unchanged", () => {
    const onEditCommit = vi.fn<Commit>();
    const { unmount } = renderEditableCard({}, { onEditCommit });
    fireEvent.click(screen.getByTestId("bn-quote-q-p1-26-text"));
    expect(document.querySelector(".crop-editable")).toBeTruthy();
    unmount();
    expect(onEditCommit).not.toHaveBeenCalled();
  });

  // Clicking into a quote and out again added a pointless "Undo Edit Quote".
  it("writes nothing when an unchanged edit loses focus", () => {
    vi.useFakeTimers();
    try {
      const onEditCommit = vi.fn<Commit>();
      renderEditableCard({}, { onEditCommit });
      fireEvent.click(screen.getByTestId("bn-quote-q-p1-26-text"));
      const editor = document.querySelector(".crop-editable") as HTMLElement;
      fireEvent.blur(editor);
      act(() => { vi.advanceTimersByTime(500); });
      expect(document.querySelector(".crop-editable")).toBeNull();
      expect(onEditCommit).not.toHaveBeenCalled();
    } finally {
      vi.useRealTimers();
    }
  });

  it("writes nothing when an unchanged edit is left by clicking outside", () => {
    const onEditCommit = vi.fn<Commit>();
    renderEditableCard({}, { onEditCommit });
    fireEvent.click(screen.getByTestId("bn-quote-q-p1-26-text"));
    fireEvent.pointerDown(document.body);
    expect(document.querySelector(".crop-editable")).toBeNull();
    expect(onEditCommit).not.toHaveBeenCalled();
  });

  it("still commits what was typed when it loses focus", () => {
    vi.useFakeTimers();
    try {
      const onEditCommit = vi.fn<Commit>();
      const { editor } = startEditing(onEditCommit);
      fireEvent.blur(editor);
      vi.advanceTimersByTime(500);
      expect(onEditCommit).toHaveBeenCalledWith("q-p1-26", TYPED);
    } finally {
      vi.useRealTimers();
    }
  });

  it("writes nothing on unmount when no edit was open", () => {
    const onEditCommit = vi.fn();
    const { unmount } = renderEditableCard({}, { onEditCommit });
    unmount();
    expect(onEditCommit).not.toHaveBeenCalled();
  });
});

describe("QuoteCard — sentiment badge dedup", () => {
  function renderWithTags(
    overrides: Partial<QuoteResponse>,
    userTags: { name: string; codebook_group: string; colour_set: string; colour_index: number }[],
  ) {
    const quote = makeQuote(overrides);
    return render(
      <QuoteCard
        quote={quote}
        displayText={quote.text}
        isStarred={false}
        isHidden={false}
        userTags={userTags}
        allTagNames={userTags.map((t) => t.name)}
        deletedBadges={[]}
        isEdited={false}
        tagVocabulary={[]}
        sessionId="s1"
        hasMedia={false}
        hasModerator={false}
        proposedTags={[]}
        flashingTags={new Set()}
        moderatorQuestion={null}
        isQuestionOpen={false}
        isPillVisible={false}
        onToggleStar={NOOP}
        onToggleHide={NOOP}
        onEditCommit={NOOP}
        onTagAdd={NOOP}
        onTagRemove={NOOP}
        onBadgeDelete={NOOP}
        onBadgeRestore={NOOP}
        onProposedAccept={NOOP}
        onProposedDeny={NOOP}
        onToggleQuestion={NOOP}
        onQuoteHoverEnter={NOOP}
        onQuoteHoverLeave={NOOP}
        onPillHoverEnter={NOOP}
        onPillHoverLeave={NOOP}
      />,
    );
  }

  it("shows AI sentiment badge when no matching codebook tag exists", () => {
    renderWithTags({ sentiment: "frustration" }, []);
    expect(screen.getByTestId("bn-quote-q-p1-26-badge-ai")).toBeInTheDocument();
    expect(screen.getByTestId("bn-quote-q-p1-26-badge-ai")).toHaveTextContent("Frustration");
  });

  it("hides AI sentiment badge when matching codebook tag exists", () => {
    renderWithTags(
      { sentiment: "frustration" },
      [{ name: "frustration", codebook_group: "Sentiment", colour_set: "sentiment", colour_index: 0 }],
    );
    expect(screen.queryByTestId("bn-quote-q-p1-26-badge-ai")).not.toBeInTheDocument();
  });

  it("shows AI sentiment badge when codebook tag is from a different group", () => {
    renderWithTags(
      { sentiment: "frustration" },
      [{ name: "frustration", codebook_group: "Pain points", colour_set: "emo", colour_index: 1 }],
    );
    expect(screen.getByTestId("bn-quote-q-p1-26-badge-ai")).toBeInTheDocument();
  });

  it("shows codebook sentiment tag as user badge alongside hidden AI badge", () => {
    renderWithTags(
      { sentiment: "confusion" },
      [{ name: "confusion", codebook_group: "Sentiment", colour_set: "sentiment", colour_index: 1 }],
    );
    // AI badge hidden
    expect(screen.queryByTestId("bn-quote-q-p1-26-badge-ai")).not.toBeInTheDocument();
    // Codebook tag visible as user badge
    expect(screen.getByTestId("bn-quote-q-p1-26-badge-confusion")).toBeInTheDocument();
  });
});

describe("QuoteCard — the reopened-study anchor (decision #182)", () => {
  // The Mac app comes back to the quote the reader was on by an id the reporter
  // finds with a selector. A selector dies silently when the DOM it watches
  // changes (Codebook's did, for ten weeks), so pin it against the real card.
  it("renders an element the Quotes anchor selector matches, by the quote's id", () => {
    const { container } = renderCard();
    const card = container.querySelector(ANCHOR_SELECTORS.quotes);
    expect(card?.id).toBe("q-p1-26");
  });
});

// The card shows when the quote is said; its id and its transcript link stay on the paragraph's
// time, which is the quote's key (docs/design-quote-play-from.md §5.2).
describe("QuoteCard: the time shown is when the quote is said", () => {
  const PLACED = { start_timecode: 26, speech_start: 29.4 };

  it("labels a quote with no recording by its speech start", () => {
    const { container } = renderCard(PLACED);
    expect(container.querySelector(".timecode")?.textContent).toContain("00:29");
  });

  it("labels and seeks a quote with a recording by its speech start", () => {
    renderCard(PLACED, { hasMedia: true });
    const link = screen.getByTestId("bn-quote-q-p1-26-timecode");
    expect(link.textContent).toBe("[00:29]");
    expect(link).toHaveAttribute("data-seconds", "29.4");
  });

  it("stops the glow when the last word finishes, or at the stored end when that is unknown", () => {
    renderCard({ ...PLACED, end_timecode: 31, speech_end: 44.2 }, { hasMedia: true });
    expect(screen.getByTestId("bn-quote-q-p1-26-timecode")).toHaveAttribute("data-end-seconds", "44.2");
    cleanup();
    renderCard({ ...PLACED, end_timecode: 31 }, { hasMedia: true });
    expect(screen.getByTestId("bn-quote-q-p1-26-timecode")).toHaveAttribute("data-end-seconds", "31");
  });

  it("keeps the card's id and its transcript link on the stored start", () => {
    const { container } = renderCard(PLACED, { hasMedia: true });
    expect(container.querySelector("#q-p1-26")).not.toBeNull();
    const hrefs = [...container.querySelectorAll("a[href]")].map((a) => a.getAttribute("href"));
    expect(hrefs.some((h) => h?.endsWith("/report/sessions/s1#t-26"))).toBe(true);
    expect(hrefs.some((h) => h?.includes("#t-29"))).toBe(false);
  });

  it("shows the stored start for a row that carries no speech start", () => {
    const { container } = renderCard({ start_timecode: 26 });
    expect(container.querySelector(".timecode")?.textContent).toContain("00:26");
  });
});
