/**
 * Every window of a notebook is live (docs/design-notebook.md §4.5.1, ruled
 * 8 Dec 2026): the window that edits posts what it shows on the project's
 * notebook channel, and a window that is following shows it, before any save.
 * Two lenses in one page stand for two windows: each gets its own client id
 * (in a real page each window has its own), and the channel reaches between
 * them as it does between the Mac app's windows (CrossWindowChannelTests).
 */

import { afterEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, waitFor } from "@testing-library/react";

vi.mock("../quoteCardHost", () => ({
  useReportQuotes: () => ({ store: { starred: {} }, byId: new Map(), failed: false, loaded: true }),
  useQuoteCards: () => ({ renderCard: () => null }),
}));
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
    announceNotebookWrite: () => {},
  };
});
vi.mock("../../contexts/QuotesContext", () => ({ toggleStar: vi.fn() }));
let nextClient = 0;
vi.mock("./notebookApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("./notebookApi")>()),
  newClientId: () => `window-${++nextClient}`,
}));

import { NotebookLens, setLiveQuietMsForTests } from "./NotebookLens";

type Ed = HTMLElement & {
  editor: {
    commands: { insertContentAt: (p: number, c: string) => void };
    state: { doc: { content: { size: number } } };
    getText: () => string;
  };
};

const respond = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

const notebook = (text: string) => ({
  doc: {
    type: "doc",
    content: [
      { type: "title", content: [{ type: "text", text: "Study" }] },
      text ? { type: "paragraph", content: [{ type: "text", text }] } : { type: "paragraph" },
    ],
  },
  revision: 1,
  lineage: "L",
  schemaVersion: 1,
  removedNotice: 0,
  lease: { heldByOther: false },
  blocks: [],
  analysisGen: "g",
});

/** Saves held unanswered while a test runs, so what reaches the other window
 *  can only have come over the channel. */
const held: ((r: Response) => void)[] = [];
let landPuts = false;

function type(dom: Ed, text: string): void {
  act(() => dom.editor.commands.insertContentAt(dom.editor.state.doc.content.size - 1, text));
}

describe("every window is live (§4.5.1)", () => {
  afterEach(async () => {
    // Let the held saves land, so no test's unsent text is carried into the next.
    landPuts = true;
    for (const answer of held.splice(0)) answer(respond({ revision: 2, lineage: "L", dropped: [] }));
    await new Promise((r) => setTimeout(r, 50));
    cleanup();
    await new Promise((r) => setTimeout(r, 50));
    vi.unstubAllGlobals();
    mockRevision.set(null);
    landPuts = false;
  });

  /** Two windows on one notebook: the first client to load holds the lease, the
   *  second opens following. Saves never answer, so what reaches the follower
   *  can only have come over the channel. */
  function twoWindows(body: () => Record<string, unknown> = () => notebook("")) {
    const holder: { id: string | null } = { id: null };
    const gets: string[] = [];
    const puts: string[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        if (init?.method === "PUT") {
          puts.push(String(init.body));
          if (landPuts) return respond({ revision: 2, lineage: "L", dropped: [] });
          return new Promise<Response>((answer) => held.push(answer)); // held until the test ends
        }
        const m = /\/notebook\?client=([^&]+)/.exec(url);
        if (m) {
          const id = decodeURIComponent(m[1]);
          gets.push(id);
          holder.id ??= id;
          return respond({ ...body(), lease: { heldByOther: holder.id !== id } });
        }
        return respond({ held: true });
      }),
    );
    return { holder, gets, puts };
  }

  async function mountTwo(): Promise<[Ed, Ed]> {
    const a = document.createElement("div");
    const b = document.createElement("div");
    document.body.append(a, b);
    render(<NotebookLens />, { container: a });
    const first = await waitFor(() => {
      const d = a.querySelector(".bn-nb-doc");
      if (!d) throw new Error("no editor yet");
      return d as Ed;
    }, { timeout: 12000 });
    render(<NotebookLens />, { container: b });
    const second = await waitFor(() => {
      const d = b.querySelector(".bn-nb-doc");
      if (!d) throw new Error("no editor yet");
      return d as Ed;
    }, { timeout: 12000 });
    return [first, second];
  }

  it("shows the editing window's writing in the other as it is typed, before any save lands", async () => {
    const { puts } = twoWindows();
    const [writer, reader] = await mountTwo();
    expect(reader.getAttribute("contenteditable")).toBe("false");
    type(writer, "LIVE WORDS");
    await waitFor(() => expect(reader.editor.getText()).toContain("LIVE WORDS"), { timeout: 3000 });
    // The reader never saves what it was shown.
    await new Promise((r) => setTimeout(r, 1200));
    const clients = new Set(puts.map((p) => (JSON.parse(p) as { client: string }).client));
    expect([...clients]).toEqual(["window-1"]);
  }, 30000);

  it("brings a card's note across too", async () => {
    const block = {
      blockId: "a", kind: "quote", title: "", note: "", clipOpen: false, attached: true, status: "ok", reason: null,
      quote: { id: "q-p1-1", participant: "p1", session: "s1", start: 1, end: 2, text: "t" },
    };
    twoWindows(() => ({
      ...notebook(""),
      doc: {
        type: "doc",
        content: [
          { type: "title", content: [{ type: "text", text: "Study" }] },
          { type: "evidence", attrs: { blockId: "a" } },
        ],
      },
      blocks: [block],
    }));
    const [writer, reader] = await mountTwo();
    const note = await waitFor(() => {
      const n = writer.querySelector<HTMLTextAreaElement>(".bn-nb-note");
      if (!n) throw new Error("no note yet: " + writer.innerHTML.slice(0, 600));
      return n;
    }, { timeout: 12000 });
    fireEvent.change(note, { target: { value: "A NOTE" } });
    await waitFor(
      () => expect(reader.querySelector<HTMLTextAreaElement>(".bn-nb-note")?.value).toBe("A NOTE"),
      { timeout: 3000 },
    );
  }, 30000);

  it("a window that opens while the other is typing is sent what it shows", async () => {
    twoWindows();
    const a = document.createElement("div");
    document.body.append(a);
    render(<NotebookLens />, { container: a });
    const writer = await waitFor(() => {
      const d = a.querySelector(".bn-nb-doc");
      if (!d) throw new Error("no editor yet");
      return d as Ed;
    }, { timeout: 12000 });
    type(writer, "TYPED BEFORE THE OTHER OPENED");
    await new Promise((r) => setTimeout(r, 200));
    const b = document.createElement("div");
    document.body.append(b);
    render(<NotebookLens />, { container: b });
    await waitFor(() => {
      const d = b.querySelector(".bn-nb-doc") as Ed | null;
      expect(d?.editor.getText()).toContain("TYPED BEFORE THE OTHER OPENED");
    }, { timeout: 12000 });
  }, 30000);

  it("follows a notebook that has no lineage yet in one window and has one in the other", async () => {
    // A new notebook: the first window loads it before it exists (no lineage),
    // the second after the first window's claim made it.
    let loads = 0;
    twoWindows(() => ({ ...notebook(""), lineage: loads++ === 0 ? null : "L" }));
    const [writer, reader] = await mountTwo();
    type(writer, "FIRST WORDS");
    await waitFor(() => expect(reader.editor.getText()).toContain("FIRST WORDS"), { timeout: 3000 });
  }, 30000);

  it("checks the server once the channel goes quiet, whether or not the revision moved", async () => {
    // The editing window may have gone without saving its last words.
    setLiveQuietMsForTests(300);
    try {
      const { gets, holder } = twoWindows();
      const [writer, reader] = await mountTwo();
      type(writer, "UNSAVED LAST WORDS");
      await waitFor(() => expect(reader.editor.getText()).toContain("UNSAVED LAST WORDS"), { timeout: 3000 });
      const readerGets = () => gets.filter((id) => id !== holder.id).length;
      const before = readerGets();
      await waitFor(() => expect(readerGets()).toBeGreaterThan(before), { timeout: 3000 });
      // The server never got them: the reader shows what is saved.
      await waitFor(() => expect(reader.editor.getText()).not.toContain("UNSAVED LAST WORDS"), { timeout: 3000 });
    } finally {
      setLiveQuietMsForTests(10_000);
    }
  }, 30000);

  it("a following window leaves the server's older copy alone while the editing window is live", async () => {
    const { gets, holder } = twoWindows();
    const [writer, reader] = await mountTwo();
    type(writer, "NEWER THAN SAVED");
    await waitFor(() => expect(reader.editor.getText()).toContain("NEWER THAN SAVED"), { timeout: 3000 });
    const readerGets = () => gets.filter((id) => id !== holder.id).length;
    const before = readerGets();
    act(() => mockRevision.set(9)); // another save moved the server on
    await new Promise((r) => setTimeout(r, 500));
    expect(readerGets()).toBe(before);
    expect(reader.editor.getText()).toContain("NEWER THAN SAVED");
  }, 30000);
});

describe("two windows opened together", () => {
  afterEach(async () => {
    landPuts = true;
    for (const answer of held.splice(0)) answer(respond({ revision: 2, lineage: "L", dropped: [] }));
    await new Promise((r) => setTimeout(r, 50));
    cleanup();
    vi.unstubAllGlobals();
    landPuts = false;
  });

  it("only one becomes the editor, though the server said nobody held it when each opened", async () => {
    // As the server does: opening reports the lease and writes nothing; the
    // renewal takes it if free and keeps it if it is the caller's.
    let holder: string | null = null;
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        if (init?.method === "PUT") return respond({ revision: 2, lineage: "L", dropped: [] });
        if (/\/notebook\?client=/.test(url)) return respond(notebook(""));
        if (url.endsWith("/notebook/lease")) {
          const { client } = JSON.parse(String(init?.body)) as { client: string };
          holder ??= client;
          return respond({ held: holder === client });
        }
        return respond({});
      }),
    );
    const a = document.createElement("div");
    const b = document.createElement("div");
    document.body.append(a, b);
    render(<NotebookLens />, { container: a });
    render(<NotebookLens />, { container: b });
    const docs = await waitFor(() => {
      const found = [a, b].map((c) => c.querySelector(".bn-nb-doc"));
      if (found.some((d) => !d)) throw new Error("not both open yet");
      return found as HTMLElement[];
    }, { timeout: 12000 });
    await waitFor(
      () => expect(docs.map((d) => d.getAttribute("contenteditable")).sort()).toEqual(["false", "true"]),
      { timeout: 3000 },
    );
  }, 30000);
});
