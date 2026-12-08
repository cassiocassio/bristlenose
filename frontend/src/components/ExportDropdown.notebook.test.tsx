/**
 * The Export menu on the Notebook lens (docs/design-notebook.md §12.3; owner,
 * 3 Dec 2026): the notebook's own outputs, and no Export Report… there (it
 * stays in File). Behind featureFlags.notebook.
 */

import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";

vi.mock("react-i18next", () => ({
  useTranslation: () => ({ t: (k: string) => k }),
}));
vi.mock("../hooks/useProjectId", () => ({ useProjectId: () => "1" }));
vi.mock("../contexts/FocusContext", () => ({ useFocus: () => ({ selectedIds: new Set() }) }));
vi.mock("../contexts/QuotesContext", () => ({
  useQuotesStore: () => ({ hidden: {}, starred: {}, tags: {}, quotes: [] }),
  filterStateOf: () => ({}),
}));
vi.mock("../utils/filter", () => ({ filterQuotes: (qs: unknown[]) => qs }));
vi.mock("../utils/exportActions", () => ({
  copyQuotesToClipboard: vi.fn(),
  saveQuotesSpreadsheet: vi.fn(),
  extractVideoClips: vi.fn(),
  exportScreens: vi.fn(),
}));

import { ExportDropdown } from "./ExportDropdown";
import { featureFlags, resetFeatureFlags } from "../utils/featureFlags";

function openAt(path: string) {
  render(
    <MemoryRouter initialEntries={[path]}>
      <ExportDropdown onExportReport={vi.fn()} onSendToMiro={vi.fn()} />
    </MemoryRouter>,
  );
  fireEvent.click(screen.getByRole("button", { name: "buttons.export" }));
}

describe("ExportDropdown on the Notebook lens", () => {
  afterEach(() => resetFeatureFlags());

  it("offers the notebook's outputs and not the report's", async () => {
    featureFlags.notebook = true;
    openAt("/report/notebook");
    expect(await screen.findByTestId("export-notebook")).toBeTruthy();
    expect(screen.getByTestId("export-notebook-md")).toBeTruthy();
    expect(screen.getByTestId("export-notebook-docx")).toBeTruthy();
    expect(screen.queryByText("export.exportReport")).toBeNull();
    // Whole translated sentences, never two strings glued (i18n review, 6 Dec).
    expect(screen.getByTestId("export-notebook-md").getAttribute("aria-label")).toBe("dialog.markdownHeading");
    expect(screen.getByTestId("export-notebook-docx").getAttribute("aria-label")).toBe("dialog.wordHeading");
  });

  it("is the report's export everywhere else, and while the notebook is off", async () => {
    featureFlags.notebook = true;
    openAt("/report/quotes/");
    expect(screen.getByText("export.exportReport")).toBeTruthy();
    expect(screen.queryByTestId("export-notebook")).toBeNull();
  });

  it("offers nothing of the notebook while its flag is off", () => {
    featureFlags.notebook = false;
    openAt("/report/notebook");
    expect(screen.getByText("export.exportReport")).toBeTruthy();
    expect(screen.queryByTestId("export-notebook")).toBeNull();
  });

  it("keeps its dialog open under a real mouse press (the menu closes on presses outside it)", async () => {
    featureFlags.notebook = true;
    openAt("/report/notebook");
    fireEvent.click(await screen.findByTestId("export-notebook"));
    const modal = await screen.findByTestId("bn-notebook-export-modal");
    expect(screen.queryByTestId("export-notebook")).toBeNull(); // choosing closed the menu
    const cancel = modal.querySelector(".bn-btn-secondary") as HTMLButtonElement;
    fireEvent.mouseDown(cancel);
    expect(screen.getByTestId("bn-notebook-export-modal")).toBeTruthy();
  });

  it("asks about names first, in the menu, and only there (owner, 3 Dec 2026)", async () => {
    featureFlags.notebook = true;
    openAt("/report/notebook");
    const names = await screen.findByTestId("export-notebook-anonymise");
    const rows = [...document.querySelectorAll(".export-dropdown-menu [role^=menuitem]")];
    expect(rows[0]).toBe(names); // the first row
    expect(names.getAttribute("aria-checked")).toBe("false");
    fireEvent.click(names);
    expect(screen.getByTestId("export-notebook-anonymise").getAttribute("aria-checked")).toBe("true");
    fireEvent.click(screen.getByTestId("export-notebook-docx"));
    const modal = await screen.findByTestId("bn-notebook-export-modal");
    expect(modal.querySelector("input[type=checkbox]")).toBeNull(); // not asked twice
    expect(screen.queryByTestId("bn-notebook-export-names")).toBeNull(); // nor explained: no small print (owner, 8 Dec 2026)
  });
});
