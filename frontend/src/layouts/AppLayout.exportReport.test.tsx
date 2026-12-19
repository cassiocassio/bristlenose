import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { act, render } from "@testing-library/react";
import { createMemoryRouter, RouterProvider } from "react-router-dom";
import { routes } from "../router";
import { _resetEmbeddedCache } from "../utils/embedded";
import { resetStore } from "../contexts/QuotesContext";
import { _resetAnonymiseForTests, applyHostAnonymise } from "../contexts/AnonymiseStore";

// File ▸ Export Report in the Mac app: the download carries Anonymise as the page
// shows it, so a switch still being saved can't be overtaken by it (Codex review,
// 19 Dec 2026). The Quotes page is a stand-in; the layout and the route table are real.

vi.mock("../pages/QuotesTab", () => ({
  QuotesTab: () => <div data-testid="quotes-lens" />,
}));

function menuAction(action: string, payload?: unknown): void {
  act(() => {
    window.dispatchEvent(new CustomEvent("bn:menu-action", { detail: { action, payload } }));
  });
}

beforeEach(() => {
  _resetAnonymiseForTests();
  resetStore();
  (window as unknown as Record<string, unknown>).BRISTLENOSE_API_BASE = "/api/projects/1";
  (window as unknown as Record<string, unknown>).__BRISTLENOSE_EMBEDDED__ = true;
  _resetEmbeddedCache();
  (window as unknown as Record<string, unknown>).webkit = {
    messageHandlers: { navigation: { postMessage: vi.fn() } },
  };
  const root = document.createElement("div");
  root.id = "bn-app-root";
  root.setAttribute("data-project-id", "1");
  document.body.appendChild(root);
  Object.defineProperty(window, "matchMedia", {
    writable: true,
    value: vi.fn().mockImplementation((query: string) => ({
      matches: false,
      media: query,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      dispatchEvent: vi.fn(),
    })),
  });
  vi.spyOn(globalThis, "fetch").mockImplementation(
    async () =>
      new Response(JSON.stringify({ quotes: [], sessions: [], tags: [] }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
  );
  render(<RouterProvider router={createMemoryRouter(routes, { initialEntries: ["/report/quotes/"] })} />);
});

afterEach(() => {
  vi.restoreAllMocks();
  delete (window as unknown as Record<string, unknown>).BRISTLENOSE_API_BASE;
  delete (window as unknown as Record<string, unknown>).__BRISTLENOSE_EMBEDDED__;
  delete (window as unknown as Record<string, unknown>).webkit;
  _resetEmbeddedCache();
  resetStore();
  document.getElementById("bn-app-root")?.remove();
});

describe("File ▸ Export Report in the Mac app", () => {
  it.each([true, false])("sends Anonymise as the page shows it (%s)", (on) => {
    applyHostAnonymise(on);
    const hrefs: string[] = [];
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) {
      hrefs.push(this.getAttribute("href") ?? "");
    });
    menuAction("exportReport");
    expect(hrefs).toHaveLength(1);
    expect(new URL(hrefs[0], "http://x").searchParams.get("anonymise")).toBe(String(on));
  });

  // The app's word reaches the store through the layout's own handler, as the
  // Mac sends it on `ready` and on a change (Codex review of b92ac3d40).
  it("takes the app's preferencesChanged into the download, both ways", () => {
    const hrefs: string[] = [];
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) {
      hrefs.push(this.getAttribute("href") ?? "");
    });
    menuAction("preferencesChanged", { anonymise: false });
    menuAction("exportReport");
    menuAction("preferencesChanged", { anonymise: true });
    menuAction("exportReport");
    expect(hrefs.map((h) => new URL(h, "http://x").searchParams.get("anonymise"))).toEqual([
      "false", "true",
    ]);
  });
});
