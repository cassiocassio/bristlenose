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
    checkConditionNow: () => {},
  };
});
vi.mock("../../contexts/QuotesContext", () => ({ toggleStar: vi.fn() }));
let nextClient = 0;
/** Set to reuse a window's id: the same page mounting its lens again. */
const samePage: { id: string | null } = { id: null };
vi.mock("./notebookApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("./notebookApi")>()),
  newClientId: () => samePage.id ?? `window-${++nextClient}`,
}));

import { NotebookLens, setLiveQuietMsForTests } from "./NotebookLens";

// ProseMirror's mousedown asks where the pointer is; jsdom lays nothing out.
if (!document.elementFromPoint) document.elementFromPoint = () => null;
// Nor rectangles for a range of text, which scrolling the caret into view asks
// for. Nothing in this file measures layout.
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

describe("the pen moves to the window you work in (§4.5.1)", () => {
  afterEach(async () => {
    landPuts = true;
    for (const answer of held.splice(0)) answer(respond({ revision: 2, lineage: "L", dropped: [] }));
    await new Promise((r) => setTimeout(r, 50));
    cleanup();
    vi.unstubAllGlobals();
    landPuts = false;
  });

  /** Two windows; the server as it is: opening writes nothing, a renewal takes
   *  a free lease or keeps the caller's, Edit Here's take always takes. */
  function server(put: (body: string) => Response | Promise<Response> = () => respond({ revision: 2, lineage: "L", dropped: [] })) {
    let holder: string | null = null;
    /** As the server does: a save on a stale base is refused. */
    let revision = 1;
    const puts: { client: string; body: string }[] = [];
    const takes: string[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit): Promise<Response> => {
        if (init?.method === "PUT") {
          const body = String(init.body);
          const client = (JSON.parse(body) as { client: string }).client;
          puts.push({ client, body });
          if (holder !== client) return respond({ reason: "lease_held", detail: "lease_held" }, 409);
          const base = (JSON.parse(body) as { base_revision: number }).base_revision;
          if (base !== revision) return respond({ reason: "revision_conflict", detail: "revision_conflict" }, 409);
          const answer = await put(body);
          if (answer.ok) {
            revision += 1;
            return respond({ revision, lineage: "L", dropped: [] });
          }
          return answer;
        }
        const m = /\/notebook\?client=([^&]+)/.exec(url);
        if (m) {
          const id = decodeURIComponent(m[1]);
          return respond({ ...notebook(""), revision, lease: { heldByOther: holder !== null && holder !== id } });
        }
        if (url.endsWith("/notebook/lease")) {
          const { client, take } = JSON.parse(String(init?.body)) as { client: string; take?: boolean };
          if (take === false) {
            holder ??= client;
            return respond({ held: holder === client });
          }
          holder = client;
          takes.push(client);
          return respond({ revision, lineage: "L" });
        }
        return respond({});
      }),
    );
    return { puts, takes, holder: () => holder };
  }

  async function open(): Promise<Ed> {
    const c = document.createElement("div");
    document.body.append(c);
    return openIn(c);
  }
  const editable = (d: Ed) => d.getAttribute("contenteditable") === "true";
  const mounted = new Map<HTMLElement, () => void>();
  async function openIn(c: HTMLElement): Promise<Ed> {
    const r = render(<NotebookLens />, { container: c });
    mounted.set(c, r.unmount);
    return waitFor(() => {
      const d = c.querySelector(".bn-nb-doc");
      if (!d) throw new Error("no editor yet");
      return d as Ed;
    }, { timeout: 12000 });
  }
  function cleanupOne(c: HTMLElement): void {
    act(() => mounted.get(c)?.());
  }

  it("a click in the other window moves the pen there, and typing carries on with no banner", async () => {
    const srv = server();
    const first = await open();
    await waitFor(() => expect(srv.holder()).not.toBeNull());
    const firstId = srv.holder()!;
    const second = await open();
    await waitFor(() => expect(editable(second)).toBe(false));
    type(first, "FROM THE FIRST");
    await waitFor(() => expect(second.editor.getText()).toContain("FROM THE FIRST"), { timeout: 3000 });

    act(() => {
      fireEvent.mouseDown(second);
    });
    await waitFor(() => expect(editable(second)).toBe(true), { timeout: 3000 });
    expect(editable(first)).toBe(false);
    expect(document.body.textContent).not.toContain("Being edited in another window.");
    // The first window's words were saved before it let go; the second edits on.
    expect(srv.puts.some((p) => p.client === firstId && p.body.includes("FROM THE FIRST"))).toBe(true);
    await waitFor(() => expect(srv.holder()).not.toBe(firstId));
    const secondId = srv.holder()!;
    type(second, " AND THE SECOND");
    await waitFor(() => expect(first.editor.getText()).toContain("AND THE SECOND"), { timeout: 3000 });
    await waitFor(
      () => expect(srv.puts.some((p) => p.client === secondId && p.body.includes("AND THE SECOND"))).toBe(true),
      { timeout: 5000 },
    );
    // And back.
    act(() => {
      fireEvent.mouseDown(first);
    });
    await waitFor(() => expect(editable(first)).toBe(true), { timeout: 3000 });
    expect(editable(second)).toBe(false);
  }, 40000);

  it("a window that cannot save keeps the pen, and the other keeps following", async () => {
    let refuse = false;
    server(() => (refuse ? respond({ reason: "busy" }, 503) : respond({ revision: 2, lineage: "L", dropped: [] })));
    const first = await open();
    const second = await open();
    await waitFor(() => expect(editable(second)).toBe(false));
    refuse = true;
    type(first, "CANNOT LAND");
    act(() => {
      fireEvent.mouseDown(second);
    });
    await new Promise((r) => setTimeout(r, 1000));
    expect(editable(first)).toBe(true);
    expect(editable(second)).toBe(false);
    expect(second.editor.getText()).toContain("CANNOT LAND");
  }, 40000);

  it("with no window on the channel to answer, a click takes the notebook from the server", async () => {
    // The editing window is in another browser: nobody answers "pen?".
    const srv = server();
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        if (init?.method === "PUT") return respond({ revision: 2, lineage: "L", dropped: [] });
        if (/\/notebook\?client=/.test(url)) return respond({ ...notebook(""), lease: { heldByOther: srv.takes.length === 0 } });
        if (url.endsWith("/notebook/lease")) {
          const { client, take } = JSON.parse(String(init?.body)) as { client: string; take?: boolean };
          if (take !== false) srv.takes.push(client);
          return respond({ held: true, revision: 2, lineage: "L" });
        }
        return respond({});
      }),
    );
    const only = await open();
    await waitFor(() => expect(editable(only)).toBe(false));
    act(() => {
      fireEvent.mouseDown(only);
    });
    await waitFor(() => expect(srv.takes.length).toBe(1), { timeout: 3000 });
    await waitFor(() => {
      const d = document.querySelector(".bn-nb-doc");
      expect(d?.getAttribute("contenteditable")).toBe("true");
    }, { timeout: 12000 });
  }, 40000);

  it("the pen's epoch survives the editing window remounting (a lens switch or reload)", async () => {
    const srv = server();
    const first = await open();
    const host = document.createElement("div");
    document.body.append(host);
    const second = await openIn(host);
    await waitFor(() => expect(editable(second)).toBe(false));
    act(() => {
      fireEvent.mouseDown(second);
    });
    await waitFor(() => expect(editable(second)).toBe(true), { timeout: 3000 });
    await waitFor(() => expect(srv.holder()).not.toBeNull());
    // The second window's lens goes and comes back: a new editor, the same page.
    cleanupOne(host);
    samePage.id = srv.holder();
    const host2 = document.createElement("div");
    document.body.append(host2);
    const again = await openIn(host2);
    samePage.id = null;
    await waitFor(() => expect(editable(again)).toBe(true), { timeout: 5000 });
    type(again, "AFTER THE REMOUNT");
    await waitFor(() => expect(first.editor.getText()).toContain("AFTER THE REMOUNT"), { timeout: 3000 });
  }, 40000);

  it("a right-click asks for nothing: it is for the menu", async () => {
    server();
    await open();
    const second = await open();
    await waitFor(() => expect(editable(second)).toBe(false));
    act(() => {
      fireEvent.mouseDown(second, { button: 2 });
    });
    await new Promise((r) => setTimeout(r, 600));
    expect(editable(second)).toBe(false);
  }, 40000);

  it("the editing window saves when its window loses focus", async () => {
    const srv = server();
    const only = await open();
    await waitFor(() => expect(editable(only)).toBe(true));
    type(only, "BEFORE LEAVING");
    const before = srv.puts.length;
    act(() => {
      window.dispatchEvent(new Event("blur"));
    });
    await waitFor(() => expect(srv.puts.length).toBeGreaterThan(before), { timeout: 500 });
    expect(srv.puts[srv.puts.length - 1].body).toContain("BEFORE LEAVING");
  }, 40000);

  it("a pen that comes when the window is no longer asking goes back to the giver", async () => {
    let slow: (() => void) | null = null;
    server(() => new Promise<Response>((r) => (slow = () => r(respond({ revision: 2, lineage: "L", dropped: [] })))));
    const first = await open();
    const second = await open();
    await waitFor(() => expect(editable(second)).toBe(false));
    type(first, "STILL SAVING");
    act(() => {
      fireEvent.mouseDown(second);
    });
    // The researcher goes back before the first window's save lands.
    act(() => {
      window.dispatchEvent(new Event("blur"));
    });
    await waitFor(() => expect(slow).not.toBeNull());
    act(() => slow!());
    await new Promise((r) => setTimeout(r, 300));
    expect(editable(first)).toBe(true);
    expect(editable(second)).toBe(false);
  }, 40000);

  it("when the editing window leaves the notebook, nothing takes the pen until a click, which takes it at once", async () => {
    const srv = server();
    const a = document.createElement("div");
    document.body.append(a);
    await openIn(a);
    await waitFor(() => expect(srv.holder()).not.toBeNull());
    const giver = srv.holder();
    const reader = await open();
    await waitFor(() => expect(editable(reader)).toBe(false));
    vi.spyOn(document, "hasFocus").mockReturnValue(true);
    try {
      const before = srv.takes.length;
      cleanupOne(a); // the editing window switches to another lens
      // Being in front takes nothing (owner, 8 Dec 2026).
      await new Promise((r) => setTimeout(r, 600));
      expect(srv.takes.length).toBe(before);
      expect(srv.holder()).toBe(giver);
      expect(editable(reader)).toBe(false);
      const asked = Date.now();
      act(() => {
        fireEvent.mouseDown(reader);
      });
      // Nobody is left to ask: the take goes to the server without the silence.
      await waitFor(() => expect(srv.takes.length).toBe(before + 1), { timeout: 3000 });
      expect(Date.now() - asked).toBeLessThan(250);
      await waitFor(() => {
        const docs = [...document.querySelectorAll(".bn-nb-doc")];
        expect(docs.some((d) => d.getAttribute("contenteditable") === "true")).toBe(true);
      }, { timeout: 12000 });
    } finally {
      vi.mocked(document.hasFocus).mockRestore();
    }
  }, 40000);

  it("bringing a window forward takes nothing: the first click in it does", async () => {
    const srv = server();
    const first = await open();
    await waitFor(() => expect(srv.holder()).not.toBeNull());
    const second = await open();
    await waitFor(() => expect(editable(second)).toBe(false));
    act(() => {
      window.dispatchEvent(new Event("focus"));
    });
    await new Promise((r) => setTimeout(r, 600));
    expect(editable(first)).toBe(true);
    expect(editable(second)).toBe(false);
    act(() => {
      fireEvent.mouseDown(second);
    });
    await waitFor(() => expect(editable(second)).toBe(true), { timeout: 5000 });
    await waitFor(() => expect(editable(first)).toBe(false));
  }, 40000);

  it("an editing window that hears a newer pen stands down", async () => {
    server();
    const only = await open();
    await waitFor(() => expect(editable(only)).toBe(true));
    const other = new BroadcastChannel("bn-notebook:/api/projects/1");
    // Epochs rise with time (nextEpoch): one a minute ahead is newer than any here.
    other.postMessage({ kind: "taken", from: "window-elsewhere", epoch: Date.now() + 60_000 });
    await waitFor(() => expect(editable(only)).toBe(false), { timeout: 3000 });
    other.close();
  }, 40000);
});
