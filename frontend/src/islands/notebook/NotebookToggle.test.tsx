/**
 * Add to Notebook on a card (docs/design-notebook.md §13): the click puts the
 * quote in with the analysis id, the button says so at once, and a refusal puts
 * it back as it was.
 */

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { NotebookToggle } from "./NotebookToggle";

function respond(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

describe("NotebookToggle", () => {
  let calls: { url: string; init?: RequestInit }[] = [];
  beforeEach(() => {
    calls = [];
  });
  afterEach(() => vi.unstubAllGlobals());

  it("adds the quote with the analysis id and shows it as in at once", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        calls.push({ url, init });
        if (url.includes("/notebook?client=")) return respond({ analysisGen: "g1", blocks: [], doc: {} });
        return respond({ blockId: "b", revision: 1, attached: true });
      }),
    );
    render(<NotebookToggle domId="q-p1-10" inNotebook={false} />);
    const btn = screen.getByTestId("bn-quote-q-p1-10-notebook");
    expect(btn.getAttribute("aria-pressed")).toBe("false");
    await act(async () => {
      fireEvent.click(btn);
    });
    await waitFor(() => expect(calls.some((c) => c.url.endsWith("/notebook/blocks"))).toBe(true));
    const add = calls.find((c) => c.url.endsWith("/notebook/blocks"));
    expect(JSON.parse(String(add?.init?.body))).toEqual({
      ref: { kind: "quote", id: "q-p1-10", gen: "g1" },
      place: "end",
    });
    await waitFor(() => expect(btn.getAttribute("aria-pressed")).toBe("true"));
  });

  it("puts the button back when the server refuses", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) => {
        if (url.includes("/notebook?client=")) return respond({ analysisGen: "g1", blocks: [], doc: {} });
        return respond({ reason: "hidden", detail: "a hidden quote cannot be added" }, 422);
      }),
    );
    render(<NotebookToggle domId="q-p1-20" inNotebook={false} />);
    const btn = screen.getByTestId("bn-quote-q-p1-20-notebook");
    await act(async () => {
      fireEvent.click(btn);
    });
    await waitFor(() => expect(btn.hasAttribute("disabled")).toBe(false));
    expect(btn.getAttribute("aria-pressed")).toBe("false");
  });

  it("takes a quote out with one click when it is in", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        calls.push({ url, init });
        return respond({ blockId: "b", revision: 2 });
      }),
    );
    render(<NotebookToggle domId="q-p1-30" inNotebook={true} />);
    const btn = screen.getByTestId("bn-quote-q-p1-30-notebook");
    expect(btn.getAttribute("aria-pressed")).toBe("true");
    await act(async () => {
      fireEvent.click(btn);
    });
    await waitFor(() => expect(calls.some((c) => c.url.endsWith("/notebook/blocks/remove"))).toBe(true));
    await waitFor(() => expect(btn.getAttribute("aria-pressed")).toBe("false"));
  });
});
