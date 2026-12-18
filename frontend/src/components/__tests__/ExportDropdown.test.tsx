import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { createMemoryRouter, RouterProvider } from "react-router-dom";
import { ExportDropdown } from "../ExportDropdown";
import { initFromQuotes, resetStore } from "../../contexts/QuotesContext";
import { FocusProvider } from "../../contexts/FocusContext";
import type { QuoteResponse } from "../../utils/types";
import { featureFlags, resetFeatureFlags } from "../../utils/featureFlags";
import { _resetAnonymiseForTests, applyHostAnonymise } from "../../contexts/AnonymiseStore";

// Mock API
vi.mock("../../utils/api", () => ({
  toastSaveFailed: vi.fn(),
  authHeaders: vi.fn(() => ({ Authorization: "Bearer test-token" })),
  patchHidden: vi.fn(() => Promise.resolve()),
  patchStarred: vi.fn(() => Promise.resolve()),
  patchEdits: vi.fn(() => Promise.resolve()),
  patchTags: vi.fn(() => Promise.resolve()),
  patchDeletedBadges: vi.fn(() => Promise.resolve()),
  acceptProposal: vi.fn().mockResolvedValue(undefined),
  denyProposal: vi.fn().mockResolvedValue(undefined),
  getCodebook: vi.fn().mockResolvedValue({ groups: [], ungrouped: [], all_tag_names: [] }),
  startClipExtraction: vi.fn().mockResolvedValue({ status: "started", total: 1, pii_warning: false }),
  cancelClipExtraction: vi.fn().mockResolvedValue({ cancelled: true }),
}));

// Mock toast
vi.mock("../../utils/toast", () => ({
  toast: vi.fn(),
}));

// Mock announce
vi.mock("../../utils/announce", () => ({
  announce: vi.fn(),
}));

// Mock exportData
vi.mock("../../utils/exportData", () => ({
  isExportMode: vi.fn(() => false),
  getExportData: vi.fn(() => null),
}));

function makeQuote(overrides: Partial<QuoteResponse> = {}): QuoteResponse {
  return {
    dom_id: "q-p1-1",
    text: "Test quote",
    verbatim_excerpt: "test",
    participant_id: "p1",
    session_id: "s1",
    speaker_name: "Alice",
    start_timecode: 10,
    end_timecode: 20,
    sentiment: "frustration",
    intensity: 2,
    researcher_context: null,
    quote_type: "experience",
    topic_label: "Dashboard",
    is_starred: false,
    is_hidden: false,
    edited_text: null,
    tags: [],
    deleted_badges: [],
    proposed_tags: [],
    segment_index: 0,
    ...overrides,
  };
}

function renderDropdown(initialEntry = "/report/quotes/", figjam = false) {
  const onExportReport = vi.fn();
  const onSendToMiro = vi.fn();
  const onSendToFigJam = vi.fn();
  const router = createMemoryRouter(
    [
      {
        path: "/report/*",
        element: (
          <FocusProvider>
            <ExportDropdown
              onExportReport={onExportReport}
              onSendToMiro={onSendToMiro}
              onSendToFigJam={figjam ? onSendToFigJam : undefined}
            />
          </FocusProvider>
        ),
      },
    ],
    { initialEntries: [initialEntry] },
  );
  const result = render(<RouterProvider router={router} />);
  return { ...result, onExportReport, onSendToMiro, onSendToFigJam };
}

beforeEach(() => {
  _resetAnonymiseForTests();
  applyHostAnonymise(false);
  resetStore();
  vi.clearAllMocks();
});

describe("ExportDropdown", () => {
  it("renders trigger button", () => {
    renderDropdown();
    expect(screen.getByRole("button", { name: "Export" })).toBeInTheDocument();
  });

  it("opens dropdown on click", () => {
    renderDropdown();
    fireEvent.click(screen.getByRole("button", { name: "Export" }));
    expect(screen.getByTestId("export-dropdown-menu")).toBeInTheDocument();
  });

  it("shows 3 scoped export groups + 2 project actions on Quotes tab", () => {
    initFromQuotes([makeQuote()]);
    renderDropdown("/report/quotes/");
    fireEvent.click(screen.getByRole("button", { name: "Export" }));

    // Copy / Spreadsheet / Clips each expose All / Selected / Starred = 9 scope
    // rows, plus Export Report + Send to Miro = 11 menuitems.
    const items = screen.getAllByRole("menuitem");
    expect(items).toHaveLength(11);

    // Every action × scope combination is present.
    for (const action of ["copy", "spreadsheet", "clips"]) {
      for (const scope of ["all", "selected", "starred"]) {
        expect(screen.getByTestId(`export-${action}-${scope}`)).toBeInTheDocument();
      }
    }
  });

  it("shows Export Report and Send to Miro on non-Quotes tabs", () => {
    renderDropdown("/report/sessions/");
    fireEvent.click(screen.getByRole("button", { name: "Export" }));

    // Both are whole-project export actions, shown on every tab (unlike the
    // quote-context actions Copy / Spreadsheet / Clips).
    const items = screen.getAllByRole("menuitem");
    expect(items).toHaveLength(2);
    expect(items[0].textContent).toContain("Export Report");
  });

  it("shows the visible-quote count on each All scope row", () => {
    initFromQuotes([
      makeQuote({ dom_id: "q-p1-1" }),
      makeQuote({ dom_id: "q-p1-2" }),
    ]);
    renderDropdown("/report/quotes/");
    fireEvent.click(screen.getByRole("button", { name: "Export" }));

    expect(screen.getByTestId("export-copy-all").textContent).toContain("2");
    expect(screen.getByTestId("export-clips-all").textContent).toContain("2");
  });

  it("disables the Selected scope when nothing is selected", () => {
    initFromQuotes([makeQuote()]);
    renderDropdown("/report/quotes/");
    fireEvent.click(screen.getByRole("button", { name: "Export" }));

    const selected = screen.getByTestId("export-copy-selected");
    expect(selected).toHaveAttribute("aria-disabled", "true");
    expect(selected.className).toContain("is-disabled");
    expect(selected.textContent).toContain("0");
  });

  it("reflects the starred count on the Starred scope row", () => {
    initFromQuotes([
      makeQuote({ dom_id: "q-p1-1", is_starred: true }),
      makeQuote({ dom_id: "q-p1-2", is_starred: false }),
    ]);
    renderDropdown("/report/quotes/");
    fireEvent.click(screen.getByRole("button", { name: "Export" }));

    expect(screen.getByTestId("export-clips-starred").textContent).toContain("1");
  });

  it("shows paste hint on Quotes tab", () => {
    initFromQuotes([makeQuote()]);
    renderDropdown("/report/quotes/");
    fireEvent.click(screen.getByRole("button", { name: "Export" }));

    expect(screen.getByText(/Miro, Excel/)).toBeInTheDocument();
  });

  it("Export Report calls onExportReport callback", () => {
    const { onExportReport } = renderDropdown("/report/sessions/");
    fireEvent.click(screen.getByRole("button", { name: "Export" }));
    fireEvent.click(screen.getAllByRole("menuitem")[0]); // Export Report
    expect(onExportReport).toHaveBeenCalledOnce();
  });

  it("Send to Miro calls onSendToMiro callback", () => {
    const { onSendToMiro } = renderDropdown("/report/sessions/");
    fireEvent.click(screen.getByRole("button", { name: "Export" }));
    // By accessible name, not position — survives a menu reorder ("Miro" is a
    // product name, stable across locales).
    fireEvent.click(screen.getByRole("menuitem", { name: /miro/i }));
    expect(onSendToMiro).toHaveBeenCalledOnce();
  });

  it("parks Send to FigJam behind its flag", () => {
    featureFlags.figjamExport = false;
    try {
      renderDropdown("/report/sessions/", true);
      fireEvent.click(screen.getByRole("button", { name: "Export" }));
      expect(screen.queryByTestId("bn-export-figjam")).toBeNull();
    } finally {
      resetFeatureFlags();
    }
  });

  it("Send to FigJam calls onSendToFigJam with the flag on (its shipped state)", () => {
    try {
      const { onSendToFigJam } = renderDropdown("/report/sessions/", true);
      fireEvent.click(screen.getByRole("button", { name: "Export" }));
      fireEvent.click(screen.getByTestId("bn-export-figjam"));
      expect(onSendToFigJam).toHaveBeenCalledOnce();
    } finally {
      resetFeatureFlags();
    }
  });

  it("closes dropdown after action", () => {
    renderDropdown("/report/sessions/");
    fireEvent.click(screen.getByRole("button", { name: "Export" }));
    expect(screen.getByTestId("export-dropdown-menu")).toBeInTheDocument();

    fireEvent.click(screen.getAllByRole("menuitem")[0]);
    expect(screen.queryByTestId("export-dropdown-menu")).toBeNull();
  });

  it("has aria-haspopup and aria-expanded", () => {
    renderDropdown();
    const btn = screen.getByRole("button", { name: "Export" });
    expect(btn.getAttribute("aria-haspopup")).toBe("menu");
    expect(btn.getAttribute("aria-expanded")).toBe("false");

    fireEvent.click(btn);
    expect(btn.getAttribute("aria-expanded")).toBe("true");
  });

  it("has separators between quote actions and report export", () => {
    initFromQuotes([makeQuote()]);
    renderDropdown("/report/quotes/");
    fireEvent.click(screen.getByRole("button", { name: "Export" }));

    const menu = screen.getByTestId("export-dropdown-menu");
    const separators = menu.querySelectorAll('[role="separator"]');
    expect(separators.length).toBeGreaterThanOrEqual(2);
  });

  it("Escape closes dropdown", () => {
    renderDropdown();
    fireEvent.click(screen.getByRole("button", { name: "Export" }));
    expect(screen.getByTestId("export-dropdown-menu")).toBeInTheDocument();

    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.queryByTestId("export-dropdown-menu")).toBeNull();
  });

  it("Copy Quotes writes the lean set (quote · code · name · timecode) to the clipboard", async () => {
    // Lean copy builds the payload client-side from the store — no fetch,
    // so the clipboard write stays in the gesture stack (Safari-safe).
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.assign(navigator, { clipboard: { writeText } });

    initFromQuotes([makeQuote()]); // text "Test quote", p1, "Alice", 10s
    renderDropdown("/report/quotes/");
    fireEvent.click(screen.getByRole("button", { name: "Export" }));

    fireEvent.click(screen.getByTestId("export-copy-all"));

    await waitFor(() => {
      expect(writeText).toHaveBeenCalledOnce();
      const written = writeText.mock.calls[0][0] as string;
      // Tab-separated: quote, participant code, display name, timecode
      // Padded minutes, matching the quote card the researcher copied from. These
      // pinned "0:10" until 22 Aug 2026, i.e. they asserted the card/export
      // disagreement rather than catching it. See docs/design-shared-formats.md.
      expect(written).toBe("Test quote\tp1\tAlice\t00:10");
    });
  });

  it("Extract Clips (All) starts extraction with the visible quote ids", async () => {
    const { startClipExtraction } = await import("../../utils/api");
    initFromQuotes([
      makeQuote({ dom_id: "q-p1-1", participant_id: "p1", start_timecode: 1 }),
      makeQuote({ dom_id: "q-p1-2", participant_id: "p1", start_timecode: 2 }),
    ]);
    renderDropdown("/report/quotes/");
    fireEvent.click(screen.getByRole("button", { name: "Export" }));

    fireEvent.click(screen.getByTestId("export-clips-all"));

    await waitFor(() => {
      expect(startClipExtraction).toHaveBeenCalledOnce();
      // The explicit All id set (not the legacy union); no anonymise, which is the server's.
      const [ids] = (startClipExtraction as unknown as { mock: { calls: unknown[][] } })
        .mock.calls[0];
      expect(ids).toEqual(["q-p1-1", "q-p1-2"]);
    });
  });
});
