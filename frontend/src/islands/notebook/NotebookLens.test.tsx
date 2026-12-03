/**
 * The lens's promises about the researcher's text (docs/design-notebook.md §4.5):
 * leaving the lens never discards unsent writing, and a window never sends its
 * old writing over newer writing from another window.
 */

import { afterEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";

vi.mock("../quoteCardHost", () => ({
  useReportQuotes: () => ({ store: { starred: {} }, byId: new Map(), failed: false, loaded: true }),
  useQuoteCards: () => ({ renderCard: () => null }),
}));
vi.mock("../../contexts/ConditionStore", () => ({ useNotebookRevision: () => null }));
vi.mock("../../contexts/QuotesContext", () => ({ toggleStar: () => {} }));

import { NotebookLens } from "./NotebookLens";

type Ed = HTMLElement & {
  editor: {
    commands: { insertContentAt: (p: number, c: string) => void };
    state: { doc: { content: { size: number } } };
    getText: () => string;
  };
};

const respond = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

const doc = (text: string) => ({
  type: "doc",
  content: [
    { type: "title", content: [{ type: "text", text: "Study" }] },
    text ? { type: "paragraph", content: [{ type: "text", text }] } : { type: "paragraph" },
  ],
});

const notebook = (text: string, revision = 1, heldByOther = false) => ({
  doc: doc(text),
  revision,
  lineage: "L",
  schemaVersion: 1,
  removedNotice: 0,
  lease: { heldByOther },
  blocks: [],
  analysisGen: "g",
});

async function editorDom(): Promise<Ed> {
  return waitFor(
    () => {
      const d = document.querySelector(".bn-nb-doc");
      if (!d) throw new Error("no editor yet");
      return d as Ed;
    },
    { timeout: 12000 },
  );
}

function type(dom: Ed, text: string): void {
  act(() => dom.editor.commands.insertContentAt(dom.editor.state.doc.content.size - 1, text));
}

describe("the notebook lens keeps the researcher's text", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    cleanup();
  });

  it("carries unsent text through a load that fails, and saves it once the server is back", async () => {
    let down = false;
    const puts: string[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        if (down) throw new TypeError("Failed to fetch");
        if (init?.method === "PUT") {
          puts.push(String(init.body));
          return respond({ revision: 2, lineage: "L", dropped: [] });
        }
        if (url.includes("/notebook?client=")) return respond(notebook(""));
        return respond({ held: true });
      }),
    );
    const first = render(<NotebookLens />);
    const dom = await editorDom();
    down = true;
    type(dom, "PRECIOUS UNSENT TEXT");
    first.unmount(); // leave the lens while the server is away
    await new Promise((r) => setTimeout(r, 50));
    render(<NotebookLens />); // come back while it is still away: the load fails
    const tryAgain = await waitFor(() => screen.getByRole("button"), { timeout: 12000 });
    down = false;
    await act(async () => {
      fireEvent.click(tryAgain);
    });
    const dom2 = await editorDom();
    expect(dom2.editor.getText()).toContain("PRECIOUS");
    await waitFor(() => expect(puts.some((p) => p.includes("PRECIOUS"))).toBe(true), { timeout: 12000 });
  }, 40000);

  it("on Edit Here, holds its text rather than send it over another window's newer writing", async () => {
    let server = notebook("", 1);
    let leaseTaken = false;
    const puts: string[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        if (init?.method === "PUT") {
          puts.push(String(init.body));
          if (!leaseTaken) return respond({ reason: "lease_held", detail: "lease_held" }, 409);
          return respond({ revision: server.revision + 1, lineage: "L", dropped: [] });
        }
        if (url.includes("/notebook?client=")) return respond(server);
        if (url.endsWith("/notebook/lease")) {
          leaseTaken = true;
          return respond({ held: true });
        }
        return respond({ held: true });
      }),
    );
    render(<NotebookLens />);
    const dom = await editorDom();
    type(dom, "MY OLD WORD");
    // The save is refused: another window took the notebook and wrote an hour's work.
    await screen.findByText("Being edited in another window.", undefined, { timeout: 5000 });
    server = notebook("THEIR HOUR OF WORK", 40);
    const sentBefore = puts.length;
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Edit Here" }));
    });
    await screen.findByRole("button", { name: "Discard Mine" }, { timeout: 5000 });
    await new Promise((r) => setTimeout(r, 1500));
    expect(puts.slice(sentBefore).some((p) => p.includes("MY OLD WORD"))).toBe(false);
    expect(dom.editor.getText()).toContain("MY OLD WORD"); // still there to copy
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Discard Mine" }));
    });
    const dom2 = await editorDom();
    await waitFor(() => expect(dom2.editor.getText()).toContain("THEIR HOUR OF WORK"));
  }, 40000);

  it("on Edit Here, saves its text when nothing else was written meanwhile", async () => {
    const server = notebook("", 1);
    let leaseTaken = false;
    const puts: string[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        if (init?.method === "PUT") {
          puts.push(String(init.body));
          if (!leaseTaken) return respond({ reason: "lease_held", detail: "lease_held" }, 409);
          return respond({ revision: 2, lineage: "L", dropped: [] });
        }
        if (url.includes("/notebook?client=")) return respond(server);
        if (url.endsWith("/notebook/lease")) {
          leaseTaken = true;
          return respond({ held: true });
        }
        return respond({ held: true });
      }),
    );
    render(<NotebookLens />);
    const dom = await editorDom();
    type(dom, "STILL MINE");
    await screen.findByText("Being edited in another window.", undefined, { timeout: 5000 });
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Edit Here" }));
    });
    await waitFor(
      () => expect(puts.filter((p) => p.includes("STILL MINE")).length).toBeGreaterThan(1),
      { timeout: 5000 },
    );
    expect(screen.queryByRole("button", { name: "Discard Mine" })).toBeNull();
  }, 40000);
});
