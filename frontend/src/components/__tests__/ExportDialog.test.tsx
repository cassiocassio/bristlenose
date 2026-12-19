/**
 * Export report: the language row is a colon label beside its pop-up (v2 form
 * layout, 27 Nov 2026), and the pop-up still decides the locale the export bakes.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen } from "@testing-library/react";
import { ExportDialog } from "../ExportDialog";
import i18n from "../../i18n";
import { _resetAnonymiseForTests, applyHostAnonymise } from "../../contexts/AnonymiseStore";

vi.mock("../../utils/exportData", () => ({ isExportMode: vi.fn(() => false) }));

describe("ExportDialog", () => {
  let hrefs: string[] = [];

  beforeEach(async () => {
    await i18n.changeLanguage("en");
    hrefs = [];
    _resetAnonymiseForTests();
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) {
      hrefs.push(this.getAttribute("href") ?? "");
    });
  });

  it("names the language pop-up with its colon label, and exports in the language picked", () => {
    const onClose = vi.fn();
    render(<ExportDialog open onClose={onClose} />);
    const select = screen.getByLabelText(i18n.t("export.languageLabel")) as HTMLSelectElement;
    expect(select).toBe(screen.getByTestId("bn-export-locale-select"));
    expect(select.value).toBe("en");

    fireEvent.change(select, { target: { value: "de" } });
    fireEvent.click(screen.getByRole("button", { name: i18n.t("buttons.export") }));
    expect(hrefs).toHaveLength(1);
    expect(hrefs[0]).toContain("locale=de");
    expect(onClose).toHaveBeenCalled();
  });

  it("exports on Return, through the dialog's primary button", () => {
    render(<ExportDialog open onClose={vi.fn()} />);
    fireEvent.keyDown(screen.getByRole("dialog"), { key: "Enter" });
    expect(hrefs).toHaveLength(1);
  });

  it("states which way names go in place of a checkbox, and sends what it states", () => {
    applyHostAnonymise(true);
    render(<ExportDialog open onClose={vi.fn()} />);
    expect(screen.getByTestId("bn-export-anonymise-line").textContent).toBe(
      i18n.t("export.namesRemoved"),
    );
    expect(screen.queryByRole("checkbox")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: i18n.t("buttons.export") }));
    expect(new URL(hrefs[0], "http://x").searchParams.get("anonymise")).toBe("true");
  });

  it("says names are included when the preference is off, and sends that", () => {
    applyHostAnonymise(false);
    render(<ExportDialog open onClose={vi.fn()} />);
    expect(screen.getByTestId("bn-export-anonymise-line").textContent).toBe(
      i18n.t("export.namesIncluded"),
    );
    fireEvent.click(screen.getByRole("button", { name: i18n.t("buttons.export") }));
    expect(new URL(hrefs[0], "http://x").searchParams.get("anonymise")).toBe("false");
  });

  // A switch moved while the dialog was open (another window, Settings): the
  // footnote follows it, and so must the request (Codex review of 6e3f88e74, finding 1).
  it("sends the new value when the switch moves while the dialog is open", () => {
    applyHostAnonymise(false);
    render(<ExportDialog open onClose={vi.fn()} />);
    act(() => applyHostAnonymise(true));
    expect(screen.getByTestId("bn-export-anonymise-line").textContent).toBe(
      i18n.t("export.namesRemoved"),
    );
    fireEvent.click(screen.getByRole("button", { name: i18n.t("buttons.export") }));
    expect(new URL(hrefs[0], "http://x").searchParams.get("anonymise")).toBe("true");
  });
});
