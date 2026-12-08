import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { act, render, screen } from "@testing-library/react";
import { createMemoryRouter, RouterProvider } from "react-router-dom";
import { routes } from "../router";
import { _resetEmbeddedCache } from "../utils/embedded";
import { ensureNotebookStrings } from "../islands/notebook/notebookStrings";

// The Mac's native Export popover on the Notebook lens (design-notebook.md §13):
// it sends `exportNotebook` with the format and the names choice made first in
// the popover, and the SPA opens the same dialog the web menu does.

vi.mock("../pages/NotebookTab", () => ({
  NotebookTab: () => <div data-testid="notebook-lens" />,
}));

function menuAction(action: string, payload: Record<string, unknown>): void {
  act(() => {
    window.dispatchEvent(new CustomEvent("bn:menu-action", { detail: { action, payload } }));
  });
}

beforeEach(async () => {
  await ensureNotebookStrings();
  (window as unknown as Record<string, unknown>).BRISTLENOSE_API_BASE = "/api/projects/1";
  (window as unknown as Record<string, unknown>).__BRISTLENOSE_EMBEDDED__ = true;
  _resetEmbeddedCache();
  (window as unknown as Record<string, unknown>).webkit = { messageHandlers: { navigation: { postMessage: vi.fn() } } };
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
});

afterEach(() => {
  vi.restoreAllMocks();
  delete (window as unknown as Record<string, unknown>).BRISTLENOSE_API_BASE;
  delete (window as unknown as Record<string, unknown>).__BRISTLENOSE_EMBEDDED__;
  delete (window as unknown as Record<string, unknown>).webkit;
  _resetEmbeddedCache();
  document.getElementById("bn-app-root")?.remove();
});

describe("Export Notebook… from the Mac's native popover", () => {
  it("opens the notebook's dialog with the format and the names choice it was sent", async () => {
    const router = createMemoryRouter(routes, { initialEntries: ["/report/notebook"] });
    render(<RouterProvider router={router} />);
    await screen.findByTestId("notebook-lens");
    menuAction("exportNotebook", { format: "docx", anonymise: true });
    const modal = await screen.findByTestId("bn-notebook-export-modal");
    expect(modal.querySelector("h2")?.textContent).toBe("Save notebook as Word");
    // Names were chosen in the popover: not asked again, and no small print (owner, 8 Dec 2026).
    expect(screen.queryByTestId("bn-notebook-export-names")).toBeNull();
    expect(modal.querySelector("input[type=checkbox]")).toBeNull();
  });
});
