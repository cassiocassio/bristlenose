import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { Icon } from "./Icon";
import { _resetExportCache } from "../utils/exportData";

const host = window as unknown as Record<string, unknown>;
afterEach(() => {
  cleanup();
  delete host.__BRISTLENOSE_REPORT_SYMBOLS__;
  delete host.BRISTLENOSE_EXPORT;
  _resetExportCache();
});

describe("native report symbols", () => {
  it("uses the supplied symbol while retaining the accessible label", () => {
    host.__BRISTLENOSE_REPORT_SYMBOLS__ = { quotes: { "1": "data:image/png;base64,YQ==", "2": "data:image/png;base64,Yg==" } };
    render(<Icon name="quotes" label="Quotes" />);
    expect(screen.getByRole("img", { name: "Quotes" })).toHaveClass("bn-icon-native");
  });
  it("uses Lucide in exports even if the host supplies symbols", () => {
    host.__BRISTLENOSE_REPORT_SYMBOLS__ = { quotes: { "1": "data:image/png;base64,YQ==" } };
    host.BRISTLENOSE_EXPORT = { endpoints: {} };
    render(<Icon name="quotes" label="Quotes" />);
    expect(screen.getByRole("img", { name: "Quotes" }).tagName.toLowerCase()).toBe("svg");
  });
  it("falls back when a symbol is unavailable", () => {
    render(<Icon name="screens" label="Screens" />);
    expect(screen.getByRole("img", { name: "Screens" }).tagName.toLowerCase()).toBe("svg");
  });
});
