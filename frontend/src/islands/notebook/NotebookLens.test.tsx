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
// The condition poll's notebook revision, as a store the lens subscribes to.
const mockRevision = vi.hoisted(() => {
  let value: number | null = null;
  const subs = new Set<() => void>();
  return {
    get: () => value,
    set(v: number | null) {
      value = v;
      subs.forEach((f) => f());
    },
    sub(f: () => void) {
      subs.add(f);
      return () => void subs.delete(f);
    },
  };
});
vi.mock("../../contexts/ConditionStore", async () => {
  const React = await import("react");
  return {
    useNotebookRevision: () => React.useSyncExternalStore(mockRevision.sub, mockRevision.get),
    checkConditionNow: () => {},
  };
});
const quotesCtx = vi.hoisted(() => ({ toggleStar: vi.fn() }));
vi.mock("../../contexts/QuotesContext", () => quotesCtx);

import type { Editor } from "@tiptap/core";
import { NodeSelection, TextSelection } from "@tiptap/pm/state";
import { NotebookLens } from "./NotebookLens";
import { isInNotebook } from "./NotebookToggle";
import { addBelow } from "./GutterPlus";
import { pushUndo, resetUndoStore } from "../../contexts/UndoStore";
import i18n from "../../i18n";
import { _resetEmbeddedCache } from "../../utils/embedded";
import { notebookSubtitle } from "../../utils/notebookSubtitle";
import type { BlockMenuEvent, ContextBlockItem } from "../../utils/contextPlace";

/** The block menu the lens leaves on a right-click at `el`, as the report's own
 *  listener reads it, or null where the right-click is not on its blocks. */
function blockMenuAt(el: Element): ContextBlockItem[][] | null {
  const e = new MouseEvent("contextmenu", { bubbles: true, cancelable: true });
  el.dispatchEvent(e);
  return (e as BlockMenuEvent).bnBlocks ?? null;
}
import { installNavigationShims } from "../../shims/navigation";
import { flushOpenNotebook } from "./notebookFlush";
import type { NavigateFunction } from "react-router-dom";

// A click in the page asks ProseMirror where the pointer is; jsdom lays nothing out.
if (!document.elementFromPoint) document.elementFromPoint = () => null;
// Taking the notebook back puts the keyboard in the page, which scrolls the caret
// into view and asks a range of text for its rectangles.
const rangeProto = Range.prototype as unknown as { getClientRects?: () => DOMRect[]; getBoundingClientRect?: () => DOMRect };
if (!rangeProto.getClientRects) {
  rangeProto.getClientRects = () => [];
  rangeProto.getBoundingClientRect = () => new DOMRect();
}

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

  it("names a card without a title without a dangling colon", async () => {
    // i18n review, 6 Dec: VoiceOver read "Quote by p1:" for every untitled card.
    const block = (blockId: string, participant: string, title: string) => ({
      blockId, kind: "quote", title, note: "", clipOpen: false, attached: true, status: "ok", reason: null,
      quote: { id: `q-${participant}-1`, participant, session: "s1", start: 1, end: 2, text: "t" },
    });
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) => {
        if (url.includes("/notebook?client=")) {
          return respond({
            ...notebook(""),
            doc: {
              type: "doc",
              content: [
                { type: "title", content: [{ type: "text", text: "Study" }] },
                { type: "evidence", attrs: { blockId: "a" } },
                { type: "evidence", attrs: { blockId: "b" } },
              ],
            },
            blocks: [block("a", "p1", ""), block("b", "p2", "Why they stall")],
          });
        }
        return respond({ held: true });
      }),
    );
    render(<NotebookLens />);
    const dom = await editorDom();
    const cards = await waitFor(() => {
      const found = [...dom.querySelectorAll(".bn-nb-evidence")];
      if (found.length < 2) throw new Error("cards not drawn yet");
      return found;
    });
    expect(cards.map((c) => c.getAttribute("aria-label"))).toEqual(["Quote by p1", "Quote by p2: Why they stall"]);
  });

  it("keeps unsent text when the lens is left again while it is still loading", async () => {
    // Review, 6 Dec: the drained text sat in the loading lens's own ref, so
    // leaving during "Loading…" dropped it, and the quit check said "not
    // saved" for ever after.
    let down = false;
    let release: (() => void) | null = null;
    let gets = 0;
    const puts: string[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        if (init?.method === "PUT") {
          if (down) throw new TypeError("Failed to fetch");
          puts.push(String(init.body));
          return respond({ revision: 2, lineage: "L", dropped: [] });
        }
        if (url.includes("/notebook?client=")) {
          gets += 1;
          // The second open's load is slow: it answers only after that lens has gone.
          if (gets === 2) return new Promise<Response>((r) => (release = () => r(respond(notebook("")))));
          return respond(notebook(""));
        }
        return respond({ held: true });
      }),
    );
    const first = render(<NotebookLens />);
    const dom = await editorDom();
    down = true;
    type(dom, "LEFT WHILE LOADING");
    first.unmount();
    const second = render(<NotebookLens />);
    await waitFor(() => expect(gets).toBe(2), { timeout: 12000 }); // drained; its load is out
    second.unmount(); // left again during "Loading…"
    down = false;
    await act(async () => {
      release?.();
      await new Promise((r) => setTimeout(r, 20));
    });
    render(<NotebookLens />);
    const dom3 = await editorDom();
    expect(dom3.editor.getText()).toContain("LEFT WHILE LOADING");
    await waitFor(() => expect(puts.some((p) => p.includes("LEFT WHILE LOADING"))).toBe(true), { timeout: 12000 });
  }, 40000);

  it("asks before the page closes while a closed editor's text is still being sent", async () => {
    // Review, 6 Dec: opening the lens again took the guard off before the
    // left-behind save had answered, so the page could close with it unsent.
    let hangPut = false;
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        if (init?.method === "PUT") {
          if (hangPut) return new Promise<Response>(() => {});
          return respond({ revision: 2, lineage: "L", dropped: [] });
        }
        if (url.includes("/notebook?client=")) return respond(notebook(""));
        return respond({ held: true });
      }),
    );
    const first = render(<NotebookLens />);
    const dom = await editorDom();
    hangPut = true;
    type(dom, "STILL SENDING");
    await new Promise((r) => setTimeout(r, 1200)); // its save is out, unanswered
    first.unmount();
    render(<NotebookLens />); // the drain waits on that save
    await new Promise((r) => setTimeout(r, 50));
    const e = new Event("beforeunload", { cancelable: true });
    window.dispatchEvent(e);
    expect(e.defaultPrevented).toBe(true);
    await editorDom(); // the drain gives up after 8 s; the text is carried in
  }, 40000);

  it("taking the notebook back (a click in the page), holds its text rather than send it over another window's newer writing", async () => {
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
          // Edit Here takes it; the open editor's renewal (take: false) only keeps it.
          if ((JSON.parse(String(init?.body)) as { take?: boolean }).take !== false) leaseTaken = true;
          return respond({ held: true });
        }
        return respond({ held: true });
      }),
    );
    render(<NotebookLens />);
    const dom = await editorDom();
    type(dom, "MY OLD WORD");
    // The save is refused: another window took the notebook and wrote an hour's
    // work. No banner says so (§4.5.1): the page stops taking input.
    await waitFor(() => expect(dom.getAttribute("contenteditable")).toBe("false"), { timeout: 5000 });
    expect(screen.queryByText("Being edited in another window.")).toBeNull();
    server = notebook("THEIR HOUR OF WORK", 40);
    const sentBefore = puts.length;
    // A click in the page asks for the notebook back: with unsent text of its
    // own, by the server (no window on the channel to hand it over).
    await act(async () => {
      fireEvent.mouseDown(dom);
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

  it("taking the notebook back (a click in the page), saves its text when nothing else was written meanwhile", async () => {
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
          // Edit Here takes it; the open editor's renewal (take: false) only keeps it.
          if ((JSON.parse(String(init?.body)) as { take?: boolean }).take !== false) leaseTaken = true;
          return respond({ held: true });
        }
        return respond({ held: true });
      }),
    );
    render(<NotebookLens />);
    const dom = await editorDom();
    type(dom, "STILL MINE");
    await waitFor(() => expect(dom.getAttribute("contenteditable")).toBe("false"), { timeout: 5000 });
    await act(async () => {
      fireEvent.mouseDown(dom);
    });
    await waitFor(
      () => expect(puts.filter((p) => p.includes("STILL MINE")).length).toBeGreaterThan(1),
      { timeout: 5000 },
    );
    expect(screen.queryByRole("button", { name: "Discard Mine" })).toBeNull();
  }, 40000);
});

describe("a quote's grip moves it, and every block selected with it", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
    cleanup();
  });

  const block = (blockId: string) => ({
    blockId,
    kind: "quote",
    title: "",
    note: "",
    clipOpen: false,
    attached: true,
    status: "ok",
    reason: null,
  });

  it("drags from the grip (not swallowed by the card), and two selected quotes land together", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        if (init?.method === "PUT") return respond({ revision: 2, lineage: "L", dropped: [] });
        if (url.includes("/notebook?client=")) {
          return respond({
            ...notebook(""),
            doc: {
              type: "doc",
              content: [
                { type: "title", content: [{ type: "text", text: "Study" }] },
                { type: "paragraph", content: [{ type: "text", text: "Lead" }] },
                { type: "evidence", attrs: { blockId: "a" } },
                { type: "evidence", attrs: { blockId: "b" } },
                { type: "paragraph", content: [{ type: "text", text: "End" }] },
                { type: "evidence", attrs: { blockId: "c" } },
              ],
            },
            blocks: [block("a"), block("b"), block("c")],
          });
        }
        return respond({ held: true });
      }),
    );
    render(<NotebookLens />);
    const dom = await editorDom();
    const { BlockSelection, blockStart } = await import("./blockSelection");
    type View = {
      state: { doc: { forEach: (f: (n: { type: { name: string }; attrs: { blockId: string }; textContent: string }) => void) => void }; tr: { setSelection: (s: unknown) => unknown } };
      dispatch: (tr: unknown) => void;
      dragging: unknown;
      posAtCoords: () => { pos: number; inside: number };
    };
    const view = (dom.editor as unknown as { view: View }).view;
    const order = () => {
      const out: string[] = [];
      view.state.doc.forEach((n) => out.push(n.type.name === "evidence" ? `[${n.attrs.blockId}]` : n.textContent));
      return out.join(" ");
    };
    await waitFor(() => expect(dom.querySelectorAll(".bn-nb-grip").length).toBe(3));
    // Quotes a and b selected together (Shift-↓ from a, as a researcher would).
    act(() => view.dispatch(view.state.tr.setSelection(new BlockSelection(view.state.doc as never, 2, 3))));

    // jsdom lays nothing out: give each top-level block a 100 px row.
    const rows = [...dom.children];
    vi.spyOn(Element.prototype, "getBoundingClientRect").mockImplementation(function (this: Element) {
      const i = rows.indexOf(this);
      return { top: i * 100, height: 100, bottom: i * 100 + 100, left: 0, right: 600, width: 600, x: 0, y: i * 100, toJSON: () => ({}) } as DOMRect;
    });
    // The pointer is over quote b, as a browser reports for its grip.
    const atB = blockStart(view.state.doc as never, 3);
    view.posAtCoords = () => ({ pos: atB, inside: atB });

    const transfer = { setData: vi.fn(), getData: () => "", clearData: vi.fn(), types: [], files: [], effectAllowed: "", dropEffect: "" };
    const dragEvent = (type: string, y: number) => {
      const e = new MouseEvent(type, { bubbles: true, cancelable: true, clientX: 50, clientY: y });
      Object.defineProperty(e, "dataTransfer", { value: transfer });
      return e;
    };
    // The press is on b's grip; the browser then starts the drag on the card,
    // which ProseMirror made draggable for that press.
    const grip = dom.querySelectorAll(".bn-nb-grip")[1];
    const cardDom = grip.closest(".react-renderer") ?? grip.parentElement!.parentElement!;
    fireEvent.mouseDown(grip, { button: 0 });
    act(() => {
      cardDom.dispatchEvent(dragEvent("dragstart", 350));
    });
    expect(view.dragging).toBeTruthy(); // the document took the drag
    // A drag begun in a card's own text (here quote c's title) is the card's,
    // even while blocks are on the move: it never takes over this one.
    act(() => {
      dom.querySelectorAll(".bn-nb-embed-title")[2].dispatchEvent(dragEvent("dragstart", 520));
    });
    // Over quote c, in its top half: they land above it. The drag over a card
    // is the document's while blocks are moved, or there would be no drop there.
    const overC = dom.querySelectorAll(".bn-nb-evidence")[2];
    act(() => {
      overC.dispatchEvent(dragEvent("dragover", 520));
    });
    expect(dom.querySelector(".bn-nb-drop-line")).not.toBeNull();
    act(() => {
      overC.dispatchEvent(dragEvent("drop", 520));
      cardDom.dispatchEvent(dragEvent("dragend", 520));
    });
    expect(order()).toBe("Study Lead End [a] [b] [c]");
    expect(dom.querySelectorAll(".bn-nb-in-selection").length).toBe(2);
    expect(dom.querySelector(".bn-nb-drop-line")).toBeNull();
    await new Promise((r) => setTimeout(r, 80)); // ProseMirror lets its drag record go after 50 ms
    // After it: a press on a card's title, or a grip press whose drag starts in
    // the title's text, is the card's own drag, never a move of blocks.
    const titles = dom.querySelectorAll(".bn-nb-embed-title");
    const bNow = blockStart(view.state.doc as never, 4); // b, where it landed
    view.posAtCoords = () => ({ pos: bNow, inside: bNow });
    fireEvent.mouseDown(titles[1], { button: 0 });
    act(() => {
      titles[1].closest(".react-renderer")!.dispatchEvent(dragEvent("dragstart", 350));
    });
    expect(view.dragging).toBeNull();
    fireEvent.mouseDown(dom.querySelectorAll(".bn-nb-grip")[1], { button: 0 });
    act(() => {
      titles[1].dispatchEvent(dragEvent("dragstart", 350));
    });
    expect(view.dragging).toBeNull();
  }, 40000);
});

describe("another window's change", () => {
  afterEach(() => {
    mockRevision.set(null);
    vi.unstubAllGlobals();
    cleanup();
  });

  it("takes out a quote the other window removed, and never sends it back", async () => {
    const withCard = {
      type: "doc",
      content: [
        { type: "title", content: [{ type: "text", text: "Study" }] },
        { type: "paragraph", content: [{ type: "text", text: "Opening" }] },
        { type: "evidence", attrs: { blockId: "a" } },
        { type: "paragraph" },
      ],
    };
    const without = {
      type: "doc",
      content: [
        { type: "title", content: [{ type: "text", text: "Study" }] },
        { type: "paragraph", content: [{ type: "text", text: "Opening, rewritten elsewhere" }] },
        { type: "paragraph" },
      ],
    };
    const blockA = { blockId: "a", kind: "quote", title: "", note: "", clipOpen: false, attached: true, status: "ok", reason: null };
    let server: object = { ...notebook(""), doc: withCard, blocks: [blockA] };
    const puts: string[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        if (init?.method === "PUT") {
          puts.push(String(init.body));
          return respond({ revision: 3, lineage: "L", dropped: [] });
        }
        if (url.includes("/notebook?client=")) return respond(server);
        return respond({ held: true });
      }),
    );
    render(<NotebookLens />);
    const dom = await editorDom();
    await waitFor(() => expect(dom.querySelector("[data-node-view-wrapper]")).not.toBeNull());
    server = { ...notebook(""), doc: without, revision: 2, blocks: [] };
    act(() => mockRevision.set(2));
    await waitFor(() => expect(dom.editor.getText()).toContain("rewritten elsewhere"));
    expect(dom.querySelector("[data-node-view-wrapper]")).toBeNull();
    expect(screen.queryByText("Evidence can’t be typed over.")).toBeNull();
    await new Promise((r) => setTimeout(r, 50));
    // (An earlier test's lens may still save into this stub: only this page counts.)
    expect(puts.filter((p) => p.includes("Opening"))).toEqual([]);
  }, 40000);
});

describe("a save the server kept but whose reply was lost", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    cleanup();
  });

  it("is taken as this window's own, not another's: what was typed since is saved on top", async () => {
    // Silent-failure review, 6 Dec: the next save's clash showed the server
    // holding this window's own words, read as another window's; the banner
    // offered only Discard Mine, which would have lost what was typed since.
    let server = notebook("", 1) as { doc: object; revision: number };
    let loseNext = true;
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        if (init?.method === "PUT") {
          const body = JSON.parse(String(init.body));
          if (body.base_revision !== server.revision) {
            return respond({ reason: "revision_conflict", revision: server.revision, lineage: "L" }, 409);
          }
          server = { ...notebook(""), doc: body.doc, revision: server.revision + 1 }; // committed
          if (loseNext) {
            loseNext = false;
            throw new TypeError("Load failed"); // the reply is lost
          }
          return respond({ revision: server.revision, lineage: "L", dropped: [] });
        }
        if (url.includes("/notebook?client=")) return respond(server);
        return respond({ held: true });
      }),
    );
    render(<NotebookLens />);
    const dom = await editorDom();
    type(dom, "FIRST");
    await waitFor(() => expect(loseNext).toBe(false), { timeout: 8000 }); // sent, kept, reply lost
    type(dom, " SECOND");
    await waitFor(() => expect(JSON.stringify(server.doc)).toContain("FIRST SECOND"), { timeout: 12000 });
    expect(document.querySelector(".bn-nb-banner")).toBeNull();
    await waitFor(() => expect(document.querySelector(".bn-nb-save")?.textContent).toBe("Saved"), { timeout: 8000 });
  }, 40000);

  it("still holds this window's text when another window wrote after the lost reply", async () => {
    let server = notebook("", 1) as { doc: object; revision: number };
    let loseNext = true;
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        if (init?.method === "PUT") {
          const body = JSON.parse(String(init.body));
          if (body.base_revision !== server.revision) {
            return respond({ reason: "revision_conflict", revision: server.revision, lineage: "L" }, 409);
          }
          server = { ...notebook(""), doc: body.doc, revision: server.revision + 1 };
          if (loseNext) {
            loseNext = false;
            server = notebook("THEIRS", 9); // and another window wrote over it at once
            throw new TypeError("Load failed");
          }
          return respond({ revision: server.revision, lineage: "L", dropped: [] });
        }
        if (url.includes("/notebook?client=")) return respond(server);
        return respond({ held: true });
      }),
    );
    render(<NotebookLens />);
    const dom = await editorDom();
    type(dom, "FIRST");
    await waitFor(() => expect(loseNext).toBe(false), { timeout: 8000 });
    type(dom, " SECOND");
    await waitFor(() => expect(document.querySelector(".bn-nb-banner")).not.toBeNull(), { timeout: 12000 });
    expect(dom.editor.getText()).toContain("FIRST SECOND");
    act(() => screen.getByRole("button", { name: "Discard Mine" }).click()); // nothing carried into the next test
    await waitFor(() => expect(document.querySelector(".bn-nb-banner")).toBeNull(), { timeout: 8000 });
  }, 40000);
});

describe("text carried from a closed editor, when another window wrote meanwhile", () => {
  // Silent-failure review, 6 Dec: the merge saw nothing unsent (the saver was
  // told only after it), took the other window's text over the carried text,
  // and said "Saved", with no banner. The carried text is unsent: it is held,
  // and the banner offers it to copy.
  afterEach(() => {
    vi.unstubAllGlobals();
    cleanup();
  });

  function serve(get: () => object, down: () => boolean) {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        const server = get() as { revision: number };
        if (init?.method === "PUT") {
          if (down()) return respond({ reason: "busy", detail: "busy" }, 503);
          const body = JSON.parse(String(init.body));
          if (body.base_revision !== server.revision) {
            return respond({ reason: "revision_conflict", revision: server.revision, lineage: "L" }, 409);
          }
          return respond({ revision: server.revision + 1, lineage: "L", dropped: [] });
        }
        if (url.includes("/notebook?client=")) return respond(get());
        return respond({ held: true });
      }),
    );
  }

  // The researcher's own way out, so no held text is carried into the next test.
  async function discard() {
    act(() => screen.getByRole("button", { name: "Discard Mine" }).click());
    await waitFor(() => expect(document.querySelector(".bn-nb-banner")).toBeNull(), { timeout: 8000 });
  }

  it("keeps writing that never reached the server, and does not call it saved", async () => {
    let server = notebook("", 1);
    let down = false;
    serve(() => server, () => down);
    const first = render(<NotebookLens />);
    const dom = await editorDom();
    down = true;
    type(dom, "MY UNSENT PARAGRAPH");
    await new Promise((r) => setTimeout(r, 1200)); // its save fails
    first.unmount(); // the lens closes; the text is carried
    server = notebook("THEIRS", 5); // another window wrote meanwhile
    down = false;
    render(<NotebookLens />);
    const dom2 = await editorDom();
    await waitFor(() => expect(document.querySelector(".bn-nb-banner")).not.toBeNull(), { timeout: 8000 });
    expect(dom2.editor.getText()).toContain("MY UNSENT PARAGRAPH");
    expect(document.querySelector(".bn-nb-save")?.textContent).not.toBe("Saved");
    await discard();
  }, 40000);

  it("counts carried writing unsent until merged, and keeps it if the lens closes first", async () => {
    // Silent-failure review, 6 Dec: while the merge's read was out, the Mac was
    // told nothing was unsaved (its window could close), and a lens closed in
    // that moment dropped the carried text: the saver had never counted it.
    let down = false;
    let hang = false;
    let gets = 0;
    const puts: string[] = [];
    const posted: { type: string; unsaved?: boolean }[] = [];
    (window as unknown as Record<string, unknown>).webkit = {
      messageHandlers: { navigation: { postMessage: (m: { type: string }) => posted.push(m) } },
    };
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        if (init?.method === "PUT") {
          puts.push(String(init.body));
          if (down) return respond({ reason: "busy", detail: "busy" }, 503);
          return respond({ revision: 2, lineage: "L", dropped: [] });
        }
        if (url.includes("/notebook?client=")) {
          gets += 1;
          // The second open: its load answers, its merge's read hangs.
          if (hang && gets === 3) return new Promise<Response>(() => {});
          return respond(notebook("", 1));
        }
        return respond({ held: true });
      }),
    );
    const first = render(<NotebookLens />);
    const dom = await editorDom();
    down = true;
    type(dom, "MY CARRIED WORDS");
    await new Promise((r) => setTimeout(r, 1200)); // its save fails
    first.unmount();
    hang = true;
    const second = render(<NotebookLens />);
    const dom2 = await editorDom();
    await waitFor(() => expect(gets).toBe(3)); // the merge's read is out
    expect(dom2.editor.getText()).toContain("MY CARRIED WORDS");
    const saveStates = posted.filter((m) => m.type === "notebook-save-state");
    expect(saveStates[saveStates.length - 1]?.unsaved).toBe(true); // the window's close waits
    second.unmount(); // closed before the merge was done
    hang = false;
    down = false;
    render(<NotebookLens />);
    const dom3 = await editorDom();
    expect(dom3.editor.getText()).toContain("MY CARRIED WORDS");
    await waitFor(() => expect(puts.some((p) => p.includes("MY CARRIED WORDS") && !down)).toBe(true), { timeout: 8000 });
    await waitFor(() => expect(document.querySelector(".bn-nb-save")?.textContent).toBe("Saved"), { timeout: 8000 });
    delete (window as unknown as Record<string, unknown>).webkit;
  }, 40000);

  it("keeps writing held to copy when the lens is left and opened again", async () => {
    let server = notebook("", 1);
    serve(() => server, () => false);
    const first = render(<NotebookLens />);
    const dom = await editorDom();
    server = notebook("THEIRS", 5);
    type(dom, "MY HELD WORDS");
    await screen.findByRole("button", { name: "Discard Mine" }, { timeout: 6000 });
    first.unmount();
    render(<NotebookLens />);
    const dom2 = await editorDom();
    await waitFor(() => expect(document.querySelector(".bn-nb-banner")).not.toBeNull(), { timeout: 8000 });
    expect(dom2.editor.getText()).toContain("MY HELD WORDS");
    await discard();
  }, 40000);
});

describe("the quote cards elsewhere follow the page", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    cleanup();
  });

  it("says a quote is back in once a card cut out is pasted in again and saved", async () => {
    // Review, 6 Dec: a save told the cards only what left the page, so a card cut,
    // saved, pasted back and saved left its quote offering "Add to Notebook".
    const quoteId = "q-p9-91";
    const row = {
      blockId: "a", kind: "quote", title: "", note: "", clipOpen: false, attached: true, status: "ok", reason: null,
      quote: { id: quoteId, participant: "p9", session: "s1", start: 1, end: 2, text: "t" },
    };
    const puts: string[] = [];
    let revision = 1;
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        if (init?.method === "PUT") {
          puts.push(String(init.body));
          revision += 1;
          return respond({ revision, lineage: "L", dropped: [] });
        }
        if (url.includes("/notebook?client=")) {
          return respond({
            ...notebook(""),
            doc: {
              type: "doc",
              content: [
                { type: "title", content: [{ type: "text", text: "Study" }] },
                { type: "evidence", attrs: { blockId: "a" } },
                { type: "paragraph", content: [{ type: "text", text: "End" }] },
              ],
            },
            blocks: [row],
          });
        }
        return respond({ held: true });
      }),
    );
    render(<NotebookLens />);
    const dom = await editorDom();
    await waitFor(() => expect(dom.querySelector("[data-node-view-wrapper]")).not.toBeNull());
    const editor = dom.editor as unknown as Editor;
    const cardAt = () => {
      let at = -1;
      editor.state.doc.forEach((n, pos) => {
        if (n.type.name === "evidence") at = pos;
      });
      return at;
    };
    const holdsCard = (body: string) => body.includes('"blockId":"a"');
    // Cut: the card leaves the page, and once that is saved the quote is out.
    const at = cardAt();
    const card = editor.state.doc.nodeAt(at)!;
    act(() => editor.view.dispatch(editor.state.tr.delete(at, at + card.nodeSize).setMeta("uiEvent", "cut")));
    await waitFor(() => expect(puts.some((p) => !holdsCard(p))).toBe(true), { timeout: 12000 });
    await waitFor(() => expect(isInNotebook(quoteId, true)).toBe(false));
    // Paste: the card comes back, and once that is saved the quote is in again.
    act(() => editor.view.dispatch(editor.state.tr.insert(editor.state.doc.content.size, card).setMeta("uiEvent", "paste")));
    await waitFor(() => expect(holdsCard(puts[puts.length - 1])).toBe(true), { timeout: 12000 });
    await waitFor(() => expect(isInNotebook(quoteId, false)).toBe(true));
  }, 40000);
});

describe("what assistive technology hears, and the keyboard's way below a card", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    cleanup();
  });

  const row = (blockId: string, quoteId: string) => ({
    blockId, kind: "quote", title: "", note: "", clipOpen: false, attached: true, status: "ok", reason: null,
    quote: { id: quoteId, participant: "p9", session: "s1", start: 1, end: 2, text: "t" },
  });
  function serve() {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        if (init?.method === "PUT") return respond({ revision: 2, lineage: "L", dropped: [] });
        if (url.includes("/notebook?client=")) {
          return respond({
            ...notebook(""),
            doc: {
              type: "doc",
              content: [
                { type: "title", content: [{ type: "text", text: "Study" }] },
                { type: "paragraph", content: [{ type: "text", text: "Lead" }] },
                { type: "evidence", attrs: { blockId: "a" } },
                { type: "evidence", attrs: { blockId: "b" } },
              ],
            },
            blocks: [row("a", "q-p9-1"), row("b", "q-p9-2")],
          });
        }
        return respond({ held: true });
      }),
    );
  }
  const cardPos = (editor: Editor, id: string) => {
    let at = -1;
    editor.state.doc.forEach((n, pos) => {
      if (n.type.name === "evidence" && n.attrs.blockId === id) at = pos;
    });
    return at;
  };

  it("says the same message again as a new announcement, and not every routine save", async () => {
    // Review, 6 Dec: a second identical refusal changed nothing in the live
    // region, so it was not announced; and "Saving… Saved" after every pause
    // talked over the messages that matter.
    serve();
    render(<NotebookLens />);
    const dom = await editorDom();
    await waitFor(() => expect(dom.querySelector("[data-node-view-wrapper]")).not.toBeNull());
    const editor = dom.editor as unknown as Editor;
    const live = document.querySelector('.bn-sr-only[role="status"]') as HTMLElement;
    expect(live).not.toBeNull();
    expect(document.querySelector('.bn-nb-save[role="status"]')).toBeNull(); // the shown line is not live
    // The routine "Saved" is shown, and not announced.
    expect(document.querySelector(".bn-nb-save")?.textContent).toBe("Saved");
    expect(live.textContent).toBe("");
    const typeOver = () => {
      const at = cardPos(editor, "a");
      act(() => editor.view.dispatch(editor.state.tr.insertText("x", at, at + editor.state.doc.nodeAt(at)!.nodeSize)));
    };
    typeOver();
    const first = live.querySelector("span");
    expect(first?.textContent).toMatch(/^Evidence can’t be typed over\./);
    typeOver();
    const second = live.querySelector("span");
    expect(second?.textContent).toBe(first?.textContent); // the same message
    expect(second).not.toBe(first); // a new node: said again
  }, 40000);

  it("starts a line below a selected card from Format ▸ Insert…, as the + does", async () => {
    // Review, 6 Dec: with a card selected there was no text caret, so a page
    // ending in a card, or two cards together, had no keyboard way in between.
    serve();
    render(<NotebookLens />);
    const dom = await editorDom();
    await waitFor(() => expect(dom.querySelectorAll("[data-node-view-wrapper]").length).toBe(2));
    const editor = dom.editor as unknown as Editor;
    expect(dom.getAttribute("aria-multiline")).toBe("true");
    act(() => editor.view.dispatch(editor.state.tr.setSelection(NodeSelection.create(editor.state.doc, cardPos(editor, "a")))));
    act(() => {
      window.dispatchEvent(new CustomEvent("bn:menu-action", { detail: { action: "formatInsert" } }));
    });
    const kinds: string[] = [];
    editor.state.doc.forEach((n) => kinds.push(n.type.name === "evidence" ? `[${n.attrs.blockId}]` : n.textContent || "_"));
    expect(kinds).toEqual(["Study", "Lead", "[a]", "_", "[b]"]);
    expect(editor.state.selection.$from.parent.type.name).toBe("paragraph"); // the caret is on the new line
  }, 40000);

  it("answers the Mac's Save Notebook As… with its title, once what is on screen is saved", async () => {
    // §12.3, 9 Dec 2026: the app asks before its save panel, and names the file by the title.
    serve();
    render(<NotebookLens />);
    const dom = await editorDom();
    await waitFor(() => expect(dom.querySelectorAll("[data-node-view-wrapper]").length).toBe(2));
    const detail: { action: string; result?: unknown } = { action: "prepareNotebookSave" };
    act(() => {
      window.dispatchEvent(new CustomEvent("bn:menu-action", { detail }));
    });
    const answer = (await detail.result) as { saved: boolean; title: string; clips: number };
    expect(answer.saved).toBe(true);
    expect(answer.title).toBe("Study");
    expect(typeof answer.clips).toBe("number");
  }, 40000);
});

describe("the subtitle counts the words (owner, 8 Dec 2026)", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    cleanup();
  });

  it("counts the page with its cards, then what is selected, and follows the writing", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        if (init?.method === "PUT") return respond({ revision: 2, lineage: "L", dropped: [] });
        if (url.includes("/notebook?client=")) {
          return respond({
            ...notebook(""),
            doc: {
              type: "doc",
              content: [
                { type: "title", content: [{ type: "text", text: "Study" }] },
                { type: "paragraph", content: [{ type: "text", text: "Lead words" }] },
                { type: "evidence", attrs: { blockId: "a" } },
              ],
            },
            blocks: [
              {
                blockId: "a", kind: "quote", title: "", note: "", clipOpen: false, attached: true, status: "ok", reason: null,
                quote: { id: "q-p9-1", participant: "p9", session: "s1", start: 1, end: 2, text: "it was hard" },
              },
            ],
          });
        }
        return respond({ held: true });
      }),
    );
    render(<NotebookLens />);
    const dom = await editorDom();
    const editor = dom.editor as unknown as Editor;
    const title = () => dom.querySelector(".bn-nb-title")?.getAttribute("data-bn-words");
    // "Study", "Lead words", and the quote as Markdown writes it: its three
    // words and who said them (p9), not the timecode.
    await waitFor(() => expect(title()).toBe("7 words · 1 min read"));
    const lead = editor.state.doc.child(0).nodeSize + 1;
    act(() => editor.view.dispatch(editor.state.tr.setSelection(TextSelection.create(editor.state.doc, lead, lead + 4))));
    expect(title()).toBe("1 of 7 words");
    let card = -1;
    editor.state.doc.forEach((n, pos) => {
      if (n.type.name === "evidence") card = pos;
    });
    act(() => editor.view.dispatch(editor.state.tr.setSelection(NodeSelection.create(editor.state.doc, card))));
    expect(title()).toBe("4 of 7 words");
    act(() => {
      const tr = editor.state.tr.insertText(" more", lead + "Lead words".length);
      editor.view.dispatch(tr.setSelection(TextSelection.create(tr.doc, lead)));
    });
    expect(title()).toBe("8 words · 1 min read");
    // The count is no part of what is written.
    expect(editor.getText()).not.toContain("words ·");
  }, 40000);

  it("in the Mac app, is the window's subtitle and not the page's (owner, 8 Dec 2026)", async () => {
    (window as unknown as Record<string, unknown>).__BRISTLENOSE_EMBEDDED__ = true;
    _resetEmbeddedCache();
    try {
      vi.stubGlobal(
        "fetch",
        vi.fn(async (url: string, init?: RequestInit) => {
          if (init?.method === "PUT") return respond({ revision: 2, lineage: "L", dropped: [] });
          if (url.includes("/notebook?client=")) return respond(notebook("Lead words"));
          return respond({ held: true });
        }),
      );
      const view = render(<NotebookLens />);
      const dom = await editorDom();
      await waitFor(() => expect(notebookSubtitle()).toBe("3 words \u00b7 1 min read"));
      expect(dom.querySelector(".bn-nb-title")?.hasAttribute("data-bn-words")).toBe(false);
      // Gone with the lens: the window falls back to no count.
      view.unmount();
      expect(notebookSubtitle()).toBe("");
    } finally {
      delete (window as unknown as Record<string, unknown>).__BRISTLENOSE_EMBEDDED__;
      _resetEmbeddedCache();
    }
  }, 40000);
});

describe("Show in Notebook", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    window.history.replaceState(null, "", "/");
    cleanup();
  });

  it("opens with the quote's block selected, then lets the address go", async () => {
    const row = (blockId: string, quoteId: string) => ({
      blockId, kind: "quote", title: "", note: "", clipOpen: false, attached: true, status: "ok", reason: null,
      quote: { id: quoteId, participant: "p1", session: "s1", start: 1, end: 2, text: "t" },
    });
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        if (init?.method === "PUT") return respond({ revision: 2, lineage: "L", dropped: [] });
        if (url.includes("/notebook?client=")) {
          return respond({
            ...notebook(""),
            doc: {
              type: "doc",
              content: [
                { type: "title", content: [{ type: "text", text: "Study" }] },
                { type: "evidence", attrs: { blockId: "a" } },
                { type: "paragraph", content: [{ type: "text", text: "Between" }] },
                { type: "evidence", attrs: { blockId: "b" } },
              ],
            },
            blocks: [row("a", "q-p1-1"), row("b", "q-p1-2")],
          });
        }
        return respond({ held: true });
      }),
    );
    window.history.replaceState(null, "", "/report/notebook/#quote=q-p1-2");
    render(<NotebookLens />);
    const dom = await editorDom();
    type State = {
      selection: { toJSON: () => { type: string; anchor: number } };
      doc: { nodeAt: (p: number) => { attrs: { blockId: string } } | null };
    };
    const state = () => (dom.editor as unknown as { state: State }).state;
    await waitFor(() => expect(window.location.hash).toBe(""));
    const sel = state().selection.toJSON();
    expect(sel.type).toBe("node");
    expect(state().doc.nodeAt(sel.anchor)?.attrs.blockId).toBe("b");
    expect(window.location.pathname).toBe("/report/notebook/");
  }, 40000);
});

describe("the Mac's Format menu", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    cleanup();
  });

  it("formats the page's text and moves its blocks, but not while a field elsewhere has the keyboard", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        if (init?.method === "PUT") return respond({ revision: 2, lineage: "L", dropped: [] });
        if (url.includes("/notebook?client=")) {
          return respond({
            ...notebook(""),
            doc: {
              type: "doc",
              content: [
                { type: "title", content: [{ type: "text", text: "Study" }] },
                { type: "paragraph", content: [{ type: "text", text: "One" }] },
                { type: "paragraph", content: [{ type: "text", text: "Two" }] },
                { type: "evidence", attrs: { blockId: "a" } },
              ],
            },
            blocks: [{ blockId: "a", kind: "quote", title: "", note: "", clipOpen: false, attached: true, status: "ok", reason: null }],
          });
        }
        return respond({ held: true });
      }),
    );
    render(<NotebookLens />);
    const dom = await editorDom();
    const ed = dom.editor as unknown as {
      commands: { setTextSelection: (r: { from: number; to: number }) => void };
      getJSON: () => { content: { content?: { text: string; marks?: { type: string }[] }[] }[] };
      getText: () => string;
    };
    const menu = (action: string) =>
      act(() => {
        window.dispatchEvent(new CustomEvent("bn:menu-action", { detail: { action } }));
      });
    // "Two" (title 0–7, "One" 7–12, "Two" from 13).
    act(() => ed.commands.setTextSelection({ from: 13, to: 16 }));
    menu("formatBold");
    expect(ed.getJSON().content[2].content?.[0].marks?.map((m) => m.type)).toEqual(["bold"]);
    menu("moveBlockUp");
    expect(ed.getText().replace(/\n+/g, " ").trim()).toBe("Study Two One");
    // A quote card's own title has the keyboard: the menu's key is that field's.
    act(() => ed.commands.setTextSelection({ from: 9, to: 9 })); // in "Two", which could move
    const title = await waitFor(() => dom.querySelector<HTMLInputElement>(".bn-nb-embed-title")!);
    title.focus();
    menu("moveBlockDown");
    expect(ed.getText().replace(/\n+/g, " ").trim()).toBe("Study Two One");
    // A field outside the page has the keyboard: the menu's key is that field's.
    const field = document.createElement("input");
    document.body.appendChild(field);
    field.focus();
    menu("moveBlockDown");
    expect(ed.getText().replace(/\n+/g, " ").trim()).toBe("Study Two One");
    field.remove();
  }, 40000);
});

describe("a right-click on a quote in the notebook (N18)", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    delete (window as unknown as Record<string, unknown>).webkit;
    window.history.replaceState(null, "", "/");
    cleanup();
  });

  it("selects its block for the app's menu, whose Star and Remove act on it", async () => {
    const posted: { type: string }[] = [];
    (window as unknown as Record<string, unknown>).webkit = {
      messageHandlers: { navigation: { postMessage: (m: { type: string }) => posted.push(m) } },
    };
    window.history.replaceState(null, "", "/report/notebook/");
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        if (init?.method === "PUT") return respond({ revision: 2, lineage: "L", dropped: [] });
        if (url.includes("/notebook?client=")) {
          return respond({
            ...notebook(""),
            doc: {
              type: "doc",
              content: [
                { type: "title", content: [{ type: "text", text: "Study" }] },
                { type: "paragraph", content: [{ type: "text", text: "Lead" }] },
                { type: "evidence", attrs: { blockId: "a" } },
              ],
            },
            blocks: [{
              blockId: "a", kind: "quote", title: "", note: "", clipOpen: false, attached: true, status: "ok", reason: null,
              quote: { id: "q-p1-1", participant: "p1", session: "s1", start: 1, end: 2, text: "t" },
            }],
          });
        }
        return respond({ held: true });
      }),
    );
    render(<NotebookLens />);
    const dom = await editorDom();
    const ed = dom.editor as unknown as {
      state: { selection: { toJSON: () => { type: string } } };
      commands: { setTextSelection: (p: number) => void };
      getText: () => string;
    };
    const card = await waitFor(() => dom.querySelector(".bn-nb-evidence")!);
    act(() => {
      card.dispatchEvent(new MouseEvent("contextmenu", { bubbles: true, cancelable: true }));
    });
    expect(ed.state.selection.toJSON().type).toBe("node");
    // The page keeps the keyboard: the app is not told editing ended (⌘Z stays the page's).
    expect(posted.map((m) => m.type)).not.toContain("editing-ended");
    // In the card's title, WebKit's own text menu: no selection change.
    act(() => ed.commands.setTextSelection(3));
    posted.length = 0;
    act(() => {
      card.querySelector(".bn-nb-embed-title")!.dispatchEvent(new MouseEvent("contextmenu", { bubbles: true, cancelable: true }));
    });
    expect(ed.state.selection.toJSON().type).toBe("text");

    const menu = (action: string) =>
      act(() => {
        window.dispatchEvent(new CustomEvent("bn:menu-action", { detail: { action } }));
      });
    act(() => {
      card.dispatchEvent(new MouseEvent("contextmenu", { bubbles: true, cancelable: true }));
    });
    // Off the lens's route the Quotes keys own Star: the lens leaves it alone.
    window.history.replaceState(null, "", "/report/quotes/");
    quotesCtx.toggleStar.mockClear();
    menu("star");
    expect(quotesCtx.toggleStar).not.toHaveBeenCalled();
    window.history.replaceState(null, "", "/report/notebook/");
    menu("star");
    expect(quotesCtx.toggleStar).toHaveBeenCalledWith("q-p1-1", true);
    // The removal scrolls the caret into view, which asks a range of text for its
    // rectangles; jsdom lays nothing out.
    const proto = Range.prototype as unknown as { getClientRects?: () => DOMRect[]; getBoundingClientRect?: () => DOMRect };
    const had = "getClientRects" in proto;
    if (!had) {
      proto.getClientRects = () => [];
      proto.getBoundingClientRect = () => new DOMRect();
    }
    try {
      menu("toggleNotebook");
    } finally {
      if (!had) {
        delete proto.getClientRects;
        delete proto.getBoundingClientRect;
      }
    }
    expect(dom.querySelector(".bn-nb-evidence")).toBeNull();
    expect(ed.getText()).toContain("Lead");
  }, 40000);
});

describe("the block menu (mockup notebook-block-menus.html, ruled 7 Dec)", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    delete (window as unknown as Record<string, unknown>).__BRISTLENOSE_EMBEDDED__;
    _resetEmbeddedCache();
    window.history.replaceState(null, "", "/");
    cleanup();
  });

  const quote = (blockId: string, id: string) => ({
    blockId, kind: "quote", title: "", note: "", clipOpen: false, attached: true, status: "ok", reason: null,
    quote: { id, participant: "p1", session: "s1", start: 1, end: 2, text: "t" },
  });
  function renderPage() {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        if (init?.method === "PUT") return respond({ revision: 2, lineage: "L", dropped: [] });
        if (url.includes("/notebook?client=")) {
          return respond({
            ...notebook(""),
            doc: {
              type: "doc",
              content: [
                { type: "title", content: [{ type: "text", text: "Study" }] },
                { type: "paragraph", content: [{ type: "text", text: "Lead" }] },
                { type: "evidence", attrs: { blockId: "a" } },
                { type: "evidence", attrs: { blockId: "b" } },
                { type: "paragraph", content: [{ type: "text", text: "End" }] },
              ],
            },
            blocks: [quote("a", "q-p1-1"), quote("b", "q-p1-2")],
          });
        }
        return respond({ held: true });
      }),
    );
    window.history.replaceState(null, "", "/report/notebook/");
    render(<NotebookLens />);
  }
  /** The page's blocks, cards by their block id. */
  const order = (dom: Ed) => {
    const json = (dom.editor as unknown as { getJSON: () => { content: { type: string; attrs?: { blockId?: string }; content?: { text: string }[] }[] } }).getJSON();
    return json.content.map((n) => (n.type === "evidence" ? `[${n.attrs?.blockId}]` : (n.content ?? []).map((c) => c.text).join(""))).join(" ");
  };
  const cardOf = (dom: Ed, i: number) => dom.querySelectorAll(".bn-nb-evidence")[i] as HTMLElement;
  /** Run `fn` where ProseMirror may scroll the caret into view: it asks a range
   *  of text for its rectangles, and jsdom lays nothing out. */
  const layoutless = (fn: () => void) => {
    const proto = Range.prototype as unknown as { getClientRects?: () => DOMRect[]; getBoundingClientRect?: () => DOMRect };
    const had = "getClientRects" in proto;
    if (!had) {
      proto.getClientRects = () => [];
      proto.getBoundingClientRect = () => new DOMRect();
    }
    try {
      fn();
    } finally {
      if (!had) {
        delete proto.getClientRects;
        delete proto.getBoundingClientRect;
      }
    }
  };
  /** The same, for an act that finishes after an await (a Cut lands once the
   *  clipboard has answered). */
  const layoutlessAsync = async (fn: () => Promise<void>) => {
    const proto = Range.prototype as unknown as { getClientRects?: () => DOMRect[]; getBoundingClientRect?: () => DOMRect };
    const had = "getClientRects" in proto;
    if (!had) {
      proto.getClientRects = () => [];
      proto.getBoundingClientRect = () => new DOMRect();
    }
    try {
      await fn();
    } finally {
      if (!had) {
        delete proto.getClientRects;
        delete proto.getBoundingClientRect;
      }
    }
  };
  const rightClick = (el: Element) =>
    act(() => {
      el.dispatchEvent(new MouseEvent("contextmenu", { bubbles: true, cancelable: true, clientX: 10, clientY: 10 }));
    });
  const rows = () => [...document.querySelectorAll(".bn-nb-block-menu [role^='menuitem']")].map((r) => r.textContent?.trim());

  it("in a browser: the page draws the list at a right-click on a card, and its items act", async () => {
    renderPage();
    const dom = await editorDom();
    await waitFor(() => expect(dom.querySelectorAll(".bn-nb-evidence")).toHaveLength(2));
    rightClick(cardOf(dom, 1));
    expect(rows()).toEqual([
      "Cut", "Copy", "Copy as Markdown", "Copy Quote", "Paste", "Move Block Up", "Move Block Down", "Star",
      "Show in Transcript", "Open Transcript in New Window", "Show in Quotes", "Insert…", "Remove from Notebook",
    ]);
    fireEvent.click(screen.getByText("Move Block Up"));
    expect(document.querySelector(".bn-nb-block-menu")).toBeNull();
    expect(order(dom)).toBe("Study Lead [b] [a] End");
    // The moved card's view is drawn again a moment later.
    await waitFor(() => expect(dom.querySelectorAll(".bn-nb-evidence")).toHaveLength(2));
    // Escape closes it, choosing nothing.
    rightClick(cardOf(dom, 0));
    fireEvent.keyDown(document.querySelector(".bn-nb-block-menu")!, { key: "Escape" });
    expect(document.querySelector(".bn-nb-block-menu")).toBeNull();
    expect(order(dom)).toBe("Study Lead [b] [a] End");
    rightClick(cardOf(dom, 1));
    layoutless(() => fireEvent.click(screen.getByText("Remove from Notebook")));
    expect(order(dom)).toBe("Study Lead [b] End");
    // Cut, when the browser refuses the clipboard: nothing leaves the page.
    vi.stubGlobal("navigator", {
      ...navigator,
      clipboard: { write: async () => Promise.reject(new Error("NotAllowed")), writeText: async () => Promise.reject(new Error("NotAllowed")) },
    });
    vi.stubGlobal("ClipboardItem", class {});
    rightClick(cardOf(dom, 0));
    await act(async () => {
      fireEvent.click(screen.getByText("Cut"));
      await Promise.resolve();
    });
    expect(order(dom)).toBe("Study Lead [b] End");
    // Only the words could go: the cards stay, or a paste could not rebuild them.
    vi.stubGlobal("navigator", {
      ...navigator,
      clipboard: { write: async () => Promise.reject(new Error("NotAllowed")), writeText: async () => {} },
    });
    rightClick(cardOf(dom, 0));
    await act(async () => {
      fireEvent.click(screen.getByText("Cut"));
      await Promise.resolve();
    });
    expect(order(dom)).toBe("Study Lead [b] End");
    // Written whole: the card goes.
    vi.stubGlobal("navigator", { ...navigator, clipboard: { write: async () => {}, writeText: async () => {} } });
    rightClick(cardOf(dom, 0));
    await layoutlessAsync(() =>
      act(async () => {
        fireEvent.click(screen.getByText("Cut"));
        await Promise.resolve();
        await Promise.resolve();
      }),
    );
    expect(order(dom)).toBe("Study Lead End");
    // On words not picked: the browser's own menu, never ours.
    const lead = dom.querySelector("p")!;
    const e = new MouseEvent("contextmenu", { bubbles: true, cancelable: true });
    act(() => {
      lead.dispatchEvent(e);
    });
    expect(e.defaultPrevented).toBe(false);
    expect(document.querySelector(".bn-nb-block-menu")).toBeNull();
    // Saved before the page closes, so nothing is carried into the next test.
    await act(async () => {
      expect(await flushOpenNotebook()).toBe(true);
    });
  }, 40000);

  it("on the Mac: the right-click message carries the list, and the app's choice comes back to the page", async () => {
    (window as unknown as Record<string, unknown>).__BRISTLENOSE_EMBEDDED__ = true;
    _resetEmbeddedCache();
    renderPage();
    const dom = await editorDom();
    await waitFor(() => expect(dom.querySelectorAll(".bn-nb-evidence")).toHaveLength(2));
    const wire = blockMenuAt(cardOf(dom, 0))!;
    expect(wire[0].map((i) => i.key)).toEqual([
      "notebook.blockMenu.cut", "notebook.blockMenu.copy", "notebook.blockMenu.copyAsMarkdown", "notebook.blockMenu.copyQuote", "notebook.blockMenu.paste",
    ]);
    // The page draws nothing itself in the app.
    expect(document.querySelector(".bn-nb-block-menu")).toBeNull();
    act(() => {
      window.dispatchEvent(new CustomEvent("bn:menu-action", { detail: { action: "notebookBlock", payload: { command: "moveDown" } } }));
    });
    expect(order(dom)).toBe("Study Lead [b] [a] End");
    act(() => {
      window.dispatchEvent(new CustomEvent("bn:menu-action", { detail: { action: "notebookBlock", payload: { command: "star" } } }));
    });
    expect(quotesCtx.toggleStar).toHaveBeenLastCalledWith("q-p1-1", true);
    // Paste: the page answers whether it has a place for it; the app sends
    // `paste:` only on yes (a paste with none would replace the picked blocks).
    // A new right-click, as each menu runs one choice (the move above took the
    // block the last one was opened on, and with it that menu's place).
    await waitFor(() => expect(dom.querySelectorAll(".bn-nb-evidence")).toHaveLength(2));
    expect(blockMenuAt(cardOf(dom, 1))).not.toBeNull();
    const paste: { action: string; payload: object; result?: unknown } = { action: "notebookBlock", payload: { command: "paste" } };
    act(() => {
      window.dispatchEvent(new CustomEvent("bn:menu-action", { detail: paste }));
    });
    expect(paste.result).toBe(true);
    // The app's `paste:` that follows lands after the block, never over it.
    vi.stubGlobal("ClipboardEvent", class extends Event {
      clipboardData = null;
    }); // jsdom has none; ProseMirror's paste makes one
    act(() => layoutless(() => void (dom.editor as unknown as { view: { pasteText: (t: string) => boolean } }).view.pasteText("Pasted")));
    expect(order(dom)).toBe("Study Lead [b] [a] Pasted End");
    // Cut: the answer is the blocks for the pasteboard; they leave the page
    // only once the app says the pasteboard holds them.
    expect(blockMenuAt(cardOf(dom, 0))).not.toBeNull();
    const cut: { action: string; payload: object; result?: { html?: string; text?: string } } = {
      action: "notebookBlock",
      payload: { command: "cut" },
    };
    act(() => {
      window.dispatchEvent(new CustomEvent("bn:menu-action", { detail: cut }));
    });
    expect(cut.result?.html).toContain("data-bn-evidence");
    expect(order(dom)).toBe("Study Lead [b] [a] Pasted End");
    act(() =>
      layoutless(() =>
        void window.dispatchEvent(new CustomEvent("bn:menu-action", { detail: { action: "notebookBlock", payload: { command: "cutWritten" } } })),
      ),
    );
    expect(order(dom)).toBe("Study Lead [a] Pasted End");
    await act(async () => {
      expect(await flushOpenNotebook()).toBe(true);
    });
  }, 40000);
});

describe("the block menu's Show in Signals", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    delete (window as unknown as Record<string, unknown>).__BRISTLENOSE_EMBEDDED__;
    _resetEmbeddedCache();
    window.history.replaceState(null, "", "/");
    cleanup();
  });

  it("opens Signals and asks it to land on this card, by the id Signals gives it", async () => {
    (window as unknown as Record<string, unknown>).__BRISTLENOSE_EMBEDDED__ = true;
    _resetEmbeddedCache();
    const card = {
      key: "k", codebook_id: "cb1", codebook_name: "Trust", codebook_colour_set: "trust",
      participant_ids: ["p1"], tag_colour_indices: {},
      location: "Sign-up: bank details", source_type: "section", anchor: "section-3", group_name: "Doubt",
      participants: ["p1"], n_eff: 1, mean_intensity: 1, concentration: 1, composite_signal: 1, quotes: [],
    };
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        if (init?.method === "PUT") return respond({ revision: 2, lineage: "L", dropped: [] });
        if (url.includes("/notebook?client=")) {
          return respond({
            ...notebook(""),
            doc: {
              type: "doc",
              content: [
                { type: "title", content: [{ type: "text", text: "Study" }] },
                { type: "evidence", attrs: { blockId: "s" } },
              ],
            },
            blocks: [{ blockId: "s", kind: "signal", title: "", note: "", clipOpen: false, attached: true, status: "ok", reason: null, signal: card }],
          });
        }
        return respond({ held: true });
      }),
    );
    const went: string[] = [];
    const landed: string[] = [];
    installNavigationShims(((path: string) => went.push(path)) as unknown as NavigateFunction, (id) => landed.push(id));
    window.history.replaceState(null, "", "/report/notebook/");
    render(<NotebookLens />);
    const dom = await editorDom();
    const block = await waitFor(() => dom.querySelector(".bn-nb-evidence")!);
    // Once the page is loaded and editable, the card is known to be a signal.
    await waitFor(() => expect(blockMenuAt(block)!.flat().map((i) => i.command)).toContain("showInSignals"));
    act(() => {
      window.dispatchEvent(new CustomEvent("bn:menu-action", { detail: { action: "notebookBlock", payload: { command: "showInSignals" } } }));
    });
    expect(went).toEqual(["/report/signals/"]);
    expect(landed).toEqual(["signal-section-section-3-Trust-Doubt"]);
  }, 40000);
});

describe("Edit ▸ Undo while writing in the notebook", () => {
  /** A page with one paragraph and one quote card; `held()` true makes a save
   *  find the page taken by another window (it turns read-only). */
  function renderPage(held: () => boolean = () => false) {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        if (init?.method === "PUT") {
          if (held()) return respond({ reason: "lease_held", detail: "lease_held" }, 409);
          return respond({ revision: 2, lineage: "L", dropped: [] });
        }
        if (url.includes("/notebook?client=")) {
          return respond({
            ...notebook("Lead"),
            doc: {
              type: "doc",
              content: [
                { type: "title", content: [{ type: "text", text: "Study" }] },
                { type: "paragraph", content: [{ type: "text", text: "Lead" }] },
                { type: "evidence", attrs: { blockId: "a" } },
              ],
            },
            blocks: [{ blockId: "a", kind: "quote", title: "", note: "", clipOpen: false, attached: true, status: "ok", reason: null }],
          });
        }
        return respond({ held: true });
      }),
    );
    render(<NotebookLens />);
  }

  afterEach(() => {
    vi.unstubAllGlobals();
    delete (window as unknown as Record<string, unknown>).webkit;
    cleanup();
  });

  it("tells the app when Format ▸ Move Block Up and Down would move anything", async () => {
    // Accessibility review, 6 Dec: they stayed lit at the page's ends, where the
    // key is taken and nothing moves, so the menu said nothing either way.
    const posted: { type: string; canMoveUp?: boolean; canMoveDown?: boolean }[] = [];
    (window as unknown as Record<string, unknown>).webkit = {
      messageHandlers: { navigation: { postMessage: (m: { type: string }) => posted.push(m) } },
    };
    renderPage();
    const dom = await editorDom();
    const editor = dom.editor as unknown as Editor;
    const moveState = () => {
      const states = posted.filter((m) => m.type === "notebook-move-state");
      return states[states.length - 1];
    };
    await waitFor(() => expect(moveState()).toBeDefined());
    // The caret in "Lead", the first block under the title: only down.
    act(() => editor.view.dispatch(editor.state.tr.setSelection(TextSelection.create(editor.state.doc, editor.state.doc.child(0).nodeSize + 2))));
    expect(moveState()).toMatchObject({ canMoveUp: false, canMoveDown: true });
    // The card, the last block: only up.
    const card = editor.state.doc.content.size - editor.state.doc.lastChild!.nodeSize;
    act(() => editor.view.dispatch(editor.state.tr.setSelection(NodeSelection.create(editor.state.doc, card))));
    expect(moveState()).toMatchObject({ canMoveUp: true, canMoveDown: false });
    // Leaving the page greys both.
    cleanup();
    expect(moveState()).toMatchObject({ canMoveUp: false, canMoveDown: false });
  }, 40000);

  it("renames the Mac's Undo item when the language's strings change", async () => {
    // i18n review, 6 Dec: the label was posted only when the undo state
    // changed, so after a language switch Edit ▸ Undo kept the old language
    // until the next edit.
    const posted: { type: string; undoLabel?: string | null }[] = [];
    (window as unknown as Record<string, unknown>).webkit = {
      messageHandlers: { navigation: { postMessage: (m: { type: string }) => posted.push(m) } },
    };
    renderPage();
    const dom = await editorDom();
    const undoLabel = () => {
      const states = posted.filter((m) => m.type === "notebook-undo-state");
      return states[states.length - 1]?.undoLabel;
    };
    type(dom, "MORE");
    expect(undoLabel()).toBe("Undo Typing");
    try {
      act(() => {
        i18n.addResourceBundle("en", "common", { undo: { undo: { typing: "Undo NEW WORDS" } } }, true, true);
      });
      expect(undoLabel()).toBe("Undo NEW WORDS");
    } finally {
      i18n.addResourceBundle("en", "common", { undo: { undo: { typing: "Undo Typing" } } }, true, true);
      delete (window as unknown as Record<string, unknown>).webkit;
    }
  }, 40000);

  it("tells the app what can be undone, and undoes through the menu", async () => {
    const posted: { type: string; canUndo?: boolean; canRedo?: boolean; undoLabel?: string | null; redoLabel?: string | null }[] = [];
    (window as unknown as Record<string, unknown>).webkit = {
      messageHandlers: { navigation: { postMessage: (m: { type: string }) => posted.push(m) } },
    };
    renderPage();
    const dom = await editorDom();
    const undoState = () => {
      const states = posted.filter((m) => m.type === "notebook-undo-state");
      return states[states.length - 1];
    };
    await waitFor(() => expect(undoState()).toMatchObject({ canUndo: false, canRedo: false }));
    type(dom, "MORE");
    expect(undoState()).toMatchObject({ canUndo: true, canRedo: false, undoLabel: "Undo Typing", redoLabel: null });
    const menu = (action: string) =>
      act(() => {
        window.dispatchEvent(new CustomEvent("bn:menu-action", { detail: { action } }));
      });
    menu("notebookUndo");
    expect(dom.editor.getText()).not.toContain("MORE");
    expect(undoState()).toMatchObject({ canRedo: true, redoLabel: "Redo Typing" });
    menu("notebookRedo");
    expect(dom.editor.getText()).toContain("MORE");
    expect(undoState()).toMatchObject({ canUndo: true });
    // A card's title has the keyboard: its own undo, so the menu's dims, and a
    // menu Undo leaves the page alone.
    const title = await waitFor(() => dom.querySelector<HTMLInputElement>(".bn-nb-embed-title")!);
    act(() => title.focus());
    expect(undoState()).toMatchObject({ canUndo: false, canRedo: false });
    menu("notebookUndo");
    expect(dom.editor.getText()).toContain("MORE");
  }, 40000);

  it("undoes the newest act, the page's or a card's, from the menu or a key, whatever has the focus", async () => {
    resetUndoStore();
    const posted: { type: string; canUndo?: boolean; undoLabel?: string | null }[] = [];
    (window as unknown as Record<string, unknown>).webkit = {
      messageHandlers: { navigation: { postMessage: (m: { type: string }) => posted.push(m) } },
    };
    renderPage();
    const dom = await editorDom();
    const undoState = () => {
      const states = posted.filter((m) => m.type === "notebook-undo-state");
      return states[states.length - 1];
    };
    type(dom, "MORE");
    // A star on a card in the page, after the typing.
    const starred = { action: "star", undo: vi.fn(), redo: vi.fn() };
    act(() => pushUndo(starred));
    expect(undoState()).toMatchObject({ canUndo: true, undoLabel: "Undo Star" });
    act(() => {
      window.dispatchEvent(new CustomEvent("bn:menu-action", { detail: { action: "notebookUndo" } }));
    });
    await waitFor(() => expect(starred.undo).toHaveBeenCalledTimes(1));
    expect(dom.editor.getText()).toContain("MORE");
    expect(undoState()).toMatchObject({ canUndo: true, undoLabel: "Undo Typing" });
    // In a browser, with a card's button (not the page) focused: the typing is
    // the newest act left, so ⌘Z takes it rather than the report's stack.
    // The page's undo scrolls to what it restores; jsdom draws no line boxes.
    (dom.editor as unknown as Editor).view.coordsAtPos = () => ({ top: 0, bottom: 0, left: 0, right: 0 });
    const button = document.createElement("button");
    document.body.append(button);
    act(() => button.focus());
    const mac = /Mac|iP(hone|[oa]d)/.test(navigator.platform);
    const press = new KeyboardEvent("keydown", { key: "z", metaKey: mac, ctrlKey: !mac, bubbles: true, cancelable: true });
    act(() => {
      button.dispatchEvent(press);
    });
    expect(press.defaultPrevented).toBe(true);
    expect(dom.editor.getText()).not.toContain("MORE");
    expect(starred.undo).toHaveBeenCalledTimes(1);
    button.remove();
  }, 40000);

  it("dims while a card's quote words are being edited, and names the right act once the page turns read-only", async () => {
    resetUndoStore();
    let held = false;
    const posted: { type: string; canUndo?: boolean; undoLabel?: string | null }[] = [];
    (window as unknown as Record<string, unknown>).webkit = {
      messageHandlers: { navigation: { postMessage: (m: { type: string }) => posted.push(m) } },
    };
    renderPage(() => held);
    const dom = await editorDom();
    const undoState = () => {
      const states = posted.filter((m) => m.type === "notebook-undo-state");
      return states[states.length - 1];
    };
    const starred = { action: "star", undo: vi.fn(), redo: vi.fn() };
    act(() => pushUndo(starred));
    type(dom, "MORE");
    expect(undoState()).toMatchObject({ canUndo: true, undoLabel: "Undo Typing" });
    // The quote's words are edited in place (EditableText): their own undo.
    const words = document.createElement("span");
    words.setAttribute("contenteditable", "true");
    words.tabIndex = 0;
    document.body.append(words);
    act(() => words.focus());
    expect(undoState()).toMatchObject({ canUndo: false });
    act(() => words.blur());
    words.remove();
    act(() => {
      document.body.dispatchEvent(new FocusEvent("focusin", { bubbles: true }));
    });
    expect(undoState()).toMatchObject({ canUndo: true, undoLabel: "Undo Typing" });
    // The page itself is contenteditable too, and is not such a field.
    const page = (dom.editor as unknown as Editor).view.dom;
    page.tabIndex = 0;
    act(() => page.focus());
    expect(document.activeElement).toBe(page);
    expect(undoState()).toMatchObject({ canUndo: true, undoLabel: "Undo Typing" });
    // Another window takes the page: its typing is no longer ours to undo, the star still is.
    held = true;
    type(dom, "!");
    await waitFor(() => expect(undoState()).toMatchObject({ canUndo: true, undoLabel: "Undo Star" }), { timeout: 5000 });
  }, 40000);
});

describe("the Mac's window close", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    delete (window as unknown as Record<string, unknown>).webkit;
    cleanup();
  });

  it("hears when the notebook has writing not yet saved, and when it is saved", async () => {
    const posted: { type: string; unsaved?: boolean }[] = [];
    (window as unknown as Record<string, unknown>).webkit = {
      messageHandlers: { navigation: { postMessage: (m: { type: string }) => posted.push(m) } },
    };
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        if (init?.method === "PUT") return respond({ revision: 2, lineage: "L", dropped: [] });
        if (url.includes("/notebook?client=")) return respond(notebook("Lead"));
        return respond({ held: true });
      }),
    );
    const view = render(<NotebookLens />);
    const dom = await editorDom();
    const unsaved = () => {
      const states = posted.filter((m) => m.type === "notebook-save-state");
      return states[states.length - 1]?.unsaved;
    };
    await waitFor(() => expect(unsaved()).toBe(false));
    type(dom, "NEW WORDS");
    expect(unsaved()).toBe(true);
    await waitFor(() => expect(unsaved()).toBe(false), { timeout: 5000 });
    view.unmount();
    expect(unsaved()).toBe(false); // a lens that has gone holds no close
  }, 40000);
});

describe("a signal card from the insert menu", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    cleanup();
  });

  const CARD = {
    location: "Costs",
    source_type: "theme",
    anchor: "",
    group_name: "Sentiment",
    colour_set: "",
    count: 1,
    participants: ["p1"],
    n_eff: 1,
    mean_intensity: 2,
    concentration: 1,
    composite_signal: 0.5,
    confidence: "moderate",
    flag: "Problem",
    label: "frustration",
    label_kind: "value",
    quotes: [{ text: "It costs too much", participant_id: "p1", session_id: "s1", start_seconds: 12, intensity: 2, tag_names: [], quote_id: "r1" }],
    evidence_assertions: [],
  };

  function stub(
    post: () => Response | Promise<Response>,
    extra: unknown[] = [],
    above = false,
    held: { get?: Promise<void> } = {},
  ) {
    const posts: unknown[] = [];
    let reads = 0;
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        if (init?.method === "PUT") return respond({ revision: 2, lineage: "L", dropped: [] });
        if (url.includes("/notebook/blocks")) {
          posts.push(JSON.parse(String(init?.body)));
          return post();
        }
        if (url.includes("/signals/snapshot")) {
          return respond({
            snapshot: { codebooks: [{ codebook_id: "sentiment", codebook_name: "Emotional", colour_set: "", participant_ids: ["p1"], tag_colour_indices: {}, signals: [CARD] }] },
          });
        }
        if (url.includes("/notebook?client=")) {
          // The first read opens the page; a held one answers only when told.
          reads += 1;
          if (reads > 1 && held.get) await held.get;
          return respond({
            ...notebook("Lead"),
            doc: {
              type: "doc",
              content: [
                { type: "title", content: [{ type: "text", text: "Study" }] },
                ...(above ? extra : []),
                { type: "paragraph", content: [{ type: "text", text: "Lead" }] },
                { type: "paragraph", content: [{ type: "text", text: "Tail" }] },
                ...(above ? [] : extra),
              ],
            },
            blocks: extra.length
              ? [{ blockId: "S1", kind: "signal", title: "Kept", note: "", clipOpen: false, attached: true, status: "ok", reason: null, signal: { ...CARD, key: "theme|Costs|Sentiment", codebook_id: "sentiment", codebook_name: "Emotional", codebook_colour_set: "", participant_ids: ["p1"], tag_colour_indices: {} } }]
              : [],
          });
        }
        return respond({ held: true });
      }),
    );
    return posts;
  }

  async function chooseCard(dom: Ed) {
    const ed = dom.editor as unknown as Editor;
    ed.view.coordsAtPos = () => ({ top: 100, bottom: 116, left: 50, right: 58 });
    // An empty line after "Lead", then / and the Signals row, then the card.
    let end = 0;
    ed.state.doc.forEach((n, pos) => {
      if (n.textContent === "Lead") end = pos + n.nodeSize - 1;
    });
    act(() => {
      ed.view.dispatch(ed.state.tr.setSelection(TextSelection.create(ed.state.doc, end)));
      ed.commands.splitBlock();
      ed.view.dispatch(ed.state.tr.insertText("/sig"));
    });
    const signalsRow = await waitFor(() => {
      const row = [...document.querySelectorAll('[role="option"]')].find((o) => o.textContent === "›Signals");
      if (!row) throw new Error("no Signals row yet");
      return row;
    });
    act(() => {
      fireEvent.mouseDown(signalsRow);
    });
    const cardRow = [...document.querySelectorAll('[role="option"]')].find((o) => o.textContent === "Costs · frustration")!;
    act(() => {
      fireEvent.mouseDown(cardRow);
    });
  }

  const kinds = (ed: Editor) => {
    const out: string[] = [];
    ed.state.doc.forEach((n) => out.push(n.type.name === "evidence" ? `evidence:${n.attrs.blockId}` : n.textContent));
    return out;
  };

  it("puts the card in place of the empty line the trigger was on, and draws the lens's card", async () => {
    const posts = stub(() => respond({ blockId: "S9", revision: 2, attached: false }));
    render(<NotebookLens />);
    const dom = await editorDom();
    await chooseCard(dom);
    const ed = dom.editor as unknown as Editor;
    await waitFor(() => expect(kinds(ed)).toEqual(["Study", "Lead", "evidence:S9", "Tail"]));
    // Selected, as Show in Notebook leaves a block: the next key acts on it.
    const sel = ed.state.selection as unknown as { node?: { attrs: { blockId: string } } };
    expect(sel.node?.attrs.blockId).toBe("S9");
    expect(posts).toEqual([{ ref: { kind: "signal", codebook: "sentiment", key: "theme|Costs|Sentiment", gen: "g" }, place: "detached" }]);
    await waitFor(() => expect(dom.querySelector(".bn-nb-signal .signal-card")).not.toBeNull(), { timeout: 12000 });
    expect(dom.querySelector(".bn-nb-signal")!.textContent).toContain("It costs too much");
  }, 40000);

  it("brings a card removed before back with its title and note, which the next save keeps", async () => {
    stub(() => respond({ blockId: "S9", revision: 2, attached: false, title: "Why it stalls", note: "Ask design" }));
    render(<NotebookLens />);
    const dom = await editorDom();
    await chooseCard(dom);
    const title = await waitFor(() => {
      const el = dom.querySelector<HTMLInputElement>(".bn-nb-embed-title");
      if (!el) throw new Error("no block yet");
      return el;
    });
    expect(title.value).toBe("Why it stalls");
    expect(dom.querySelector<HTMLTextAreaElement>(".bn-nb-note")!.value).toBe("Ask design");
  }, 40000);

  it("reads the analysis id again once when the study was re-analysed since the page opened", async () => {
    let calls = 0;
    const posts = stub(() => {
      calls += 1;
      return calls === 1
        ? respond({ reason: "stale_reference" }, 422)
        : respond({ blockId: "S9", revision: 2, attached: false, title: "", note: "" });
    });
    render(<NotebookLens />);
    const dom = await editorDom();
    await chooseCard(dom);
    const ed = dom.editor as unknown as Editor;
    await waitFor(() => expect(kinds(ed)).toEqual(["Study", "Lead", "evidence:S9", "Tail"]));
    expect(posts).toHaveLength(2);
  }, 40000);

  it("says so when the page turns read-only before the card can go in", async () => {
    let answer: (r: Response) => void = () => {};
    stub(() => new Promise<Response>((res) => (answer = res)));
    render(<NotebookLens />);
    const dom = await editorDom();
    await chooseCard(dom);
    const ed = dom.editor as unknown as Editor;
    act(() => ed.setEditable(false, false)); // another window took the page meanwhile
    await act(async () => {
      answer(respond({ blockId: "S9", revision: 2, attached: false, title: "", note: "" }));
      await new Promise((r) => setTimeout(r, 0));
    });
    await waitFor(() => expect(dom.closest(".bn-notebook")!.textContent).toContain("The signal couldn’t be added to the notebook."));
    expect(kinds(ed)).not.toContain("evidence:S9");
  }, 40000);

  it("keeps a card placed while a sync's read was in flight, which did not know it yet", async () => {
    let release: () => void = () => {};
    const get = new Promise<void>((r) => (release = r));
    stub(() => respond({ blockId: "S9", revision: 2, attached: false, title: "", note: "" }), [], false, { get });
    render(<NotebookLens />);
    const dom = await editorDom();
    act(() => mockRevision.set(7)); // a sync starts; its read is held
    await chooseCard(dom);
    const ed = dom.editor as unknown as Editor;
    await waitFor(() => expect(kinds(ed)).toContain("evidence:S9"));
    await act(async () => {
      release(); // the read answers without S9
      await new Promise((r) => setTimeout(r, 20));
    });
    await waitFor(() => expect(dom.querySelector(".bn-nb-signal .signal-card")).not.toBeNull(), { timeout: 12000 });
    act(() => mockRevision.set(null));
  }, 40000);

  it("moves a card already in the page to where it was asked for", async () => {
    stub(
      () => respond({ reason: "already_in_notebook", blockId: "S1" }, 409),
      [{ type: "evidence", attrs: { blockId: "S1" } }],
    );
    render(<NotebookLens />);
    const dom = await editorDom();
    const ed = dom.editor as unknown as Editor;
    await waitFor(() => expect(kinds(ed)).toEqual(["Study", "Lead", "Tail", "evidence:S1"]));
    await chooseCard(dom);
    await waitFor(() => expect(kinds(ed)).toEqual(["Study", "Lead", "evidence:S1", "Tail"]));
    const sel = ed.state.selection as unknown as { node?: { attrs: { blockId: string } } };
    expect(sel.node?.attrs.blockId).toBe("S1");
  }, 40000);

  it("shows a grey / on the line the gutter's + starts, and nowhere else", async () => {
    stub(() => respond({ blockId: "S9", revision: 2, attached: false }));
    render(<NotebookLens />);
    const dom = await editorDom();
    const ed = dom.editor as unknown as Editor;
    ed.view.coordsAtPos = () => ({ top: 100, bottom: 116, left: 50, right: 58 });
    act(() => addBelow(ed as never, 1)); // below "Lead"
    await waitFor(() => {
      const line = dom.children[2] as HTMLElement;
      expect(line.classList.contains("bn-nb-slash-hint")).toBe(true);
      expect(line.classList.contains("is-empty")).toBe(true); // drawn by the ::before rule
      expect(line.textContent).toBe(""); // a hint, not text
    });
    // Another empty line (added without moving the caret) carries no hint.
    act(() => {
      ed.view.dispatch(ed.state.tr.insert(ed.state.doc.content.size, ed.schema.nodes.paragraph.create()));
    });
    expect(dom.querySelectorAll(".bn-nb-slash-hint")).toHaveLength(1);
  }, 40000);

  it("moves a card from above the line down to it, every position after it shifted", async () => {
    stub(
      () => respond({ reason: "already_in_notebook", blockId: "S1" }, 409),
      [{ type: "evidence", attrs: { blockId: "S1" } }],
      true,
    );
    render(<NotebookLens />);
    const dom = await editorDom();
    const ed = dom.editor as unknown as Editor;
    await waitFor(() => expect(kinds(ed)).toEqual(["Study", "evidence:S1", "Lead", "Tail"]));
    await chooseCard(dom);
    await waitFor(() => expect(kinds(ed)).toEqual(["Study", "Lead", "evidence:S1", "Tail"]));
  }, 40000);
});
