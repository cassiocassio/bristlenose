import { describe, it, expect, beforeEach, afterEach, vi } from "vitest";
import {
  _resetAnonymiseForTests,
  anonymiseStatusLine,
  applyHostAnonymise,
  getAnonymise,
  loadAnonymise,
  watchAnonymise,
  setAnonymise,
  subscribe,
} from "./AnonymiseStore";
import { copyQuotesToClipboard } from "../utils/exportActions";
import { getQuotesSnapshot, initFromQuotes, resetStore } from "./QuotesContext";
import type { QuoteResponse } from "../utils/types";
import { _resetEmbeddedCache } from "../utils/embedded";

const w = window as unknown as Record<string, unknown>;

function quote(): QuoteResponse {
  return {
    dom_id: "q-p1-1", text: "It was hidden", verbatim_excerpt: "", participant_id: "p1",
    session_id: "s1", speaker_name: "Alice", start_timecode: 70, end_timecode: 80,
    sentiment: null, intensity: 1, researcher_context: null, quote_type: "screen_specific",
    topic_label: "Dashboard", is_starred: false, is_hidden: false, edited_text: null, tags: [],
    deleted_badges: [], proposed_tags: [], segment_index: 0,
  } as QuoteResponse;
}

function respond(body: unknown, ok = true) {
  return vi.fn().mockResolvedValue({ ok, json: async () => body });
}

beforeEach(() => {
  _resetAnonymiseForTests();
  _resetEmbeddedCache();
  resetStore();
  delete w.__BRISTLENOSE_EMBEDDED__;
  delete w.BRISTLENOSE_EXPORT;
});
afterEach(() => vi.unstubAllGlobals());

describe("AnonymiseStore", () => {
  it("loads the value the serve resolves", async () => {
    vi.stubGlobal("fetch", respond({ anonymise: true, hosted: false }));
    await loadAnonymise();
    expect(getAnonymise()).toBe(true);
  });

  it("applies a read of Off, which the unknown state never shows", async () => {
    vi.stubGlobal("fetch", respond({ anonymise: false, hosted: false }));
    expect(getAnonymise()).toBe(true);
    await loadAnonymise();
    expect(getAnonymise()).toBe(false);
  });

  it("in a browser, a read during a write cannot put the old value back", async () => {
    vi.stubGlobal("fetch", respond({ anonymise: false, hosted: false }));
    await loadAnonymise();
    let answerPut!: (v: unknown) => void;
    let answerGet!: (v: unknown) => void;
    vi.stubGlobal("fetch", vi.fn((_url: string, init?: RequestInit) =>
      new Promise((r) => {
        if (init?.method === "PUT") answerPut = r;
        else answerGet = r;
      })));
    const write = setAnonymise(true);
    const read = loadAnonymise();                      // a focus, while the PUT is out
    answerGet({ ok: true, json: async () => ({ anonymise: false, hosted: false }) });
    await read;
    expect(getAnonymise()).toBe(true);
    answerPut({ ok: true, json: async () => ({ anonymise: true, hosted: false }) });
    await write;
    expect(getAnonymise()).toBe(true);
  });

  // A fake serve whose answers the test releases one by one, in any order.
  function heldServe() {
    const puts: Array<(v: unknown) => void> = [];
    const gets: Array<(v: unknown) => void> = [];
    vi.stubGlobal("fetch", vi.fn((_url: string, init?: RequestInit) =>
      new Promise((r) => (init?.method === "PUT" ? puts : gets).push(r))));
    const ok = (anonymise: boolean) => ({ ok: true, json: async () => ({ anonymise, hosted: false }) });
    const refused = { ok: false, json: async () => ({}) };
    return { puts, gets, ok, refused };
  }
  const flush = async () => { for (let i = 0; i < 10; i++) await Promise.resolve(); };

  it("in a browser, On then a refused Off shows the stored On", async () => {
    vi.stubGlobal("fetch", respond({ anonymise: false, hosted: false }));
    await loadAnonymise();
    const serve = heldServe();
    const on = setAnonymise(true);
    const off = setAnonymise(false);
    serve.puts[0](serve.ok(true));   // the On is saved
    await on;
    serve.puts[1](serve.refused);    // the Off is refused
    await off;
    expect(getAnonymise()).toBe(true);
    await flush();                   // the settling read agrees
    serve.gets[0]?.(serve.ok(true));
    await flush();
    expect(getAnonymise()).toBe(true);
  });

  it("in a browser, both writes refused: the serve's own value is read back", async () => {
    vi.stubGlobal("fetch", respond({ anonymise: false, hosted: false }));
    await loadAnonymise();
    const serve = heldServe();
    const on = setAnonymise(true);
    const off = setAnonymise(false);
    serve.puts[0](serve.refused);
    await on;
    serve.puts[1](serve.refused);
    await off;
    await flush();
    expect(serve.gets).toHaveLength(1);
    serve.gets[0](serve.ok(false));
    await flush();
    expect(getAnonymise()).toBe(false);
  });

  it("in a browser, a read after the writes settle applies again", async () => {
    vi.stubGlobal("fetch", respond({ anonymise: false, hosted: false }));
    await loadAnonymise();
    const serve = heldServe();
    const on = setAnonymise(true);
    serve.puts[0](serve.ok(true));
    await on;
    const read = loadAnonymise();    // another tab has since turned it Off
    serve.gets[0](serve.ok(false));
    await read;
    expect(getAnonymise()).toBe(false);
  });

  it("in a browser, a read started during a write and answered after it is ignored", async () => {
    vi.stubGlobal("fetch", respond({ anonymise: false, hosted: false }));
    await loadAnonymise();
    let answerPut!: (v: unknown) => void;
    let answerGet!: (v: unknown) => void;
    vi.stubGlobal("fetch", vi.fn((_url: string, init?: RequestInit) =>
      new Promise((r) => {
        if (init?.method === "PUT") answerPut = r;
        else answerGet = r;
      })));
    const write = setAnonymise(true);
    const read = loadAnonymise();
    answerPut({ ok: true, json: async () => ({ anonymise: true, hosted: false }) });
    await write;
    answerGet({ ok: true, json: async () => ({ anonymise: false, hosted: false }) });
    await read;
    expect(getAnonymise()).toBe(true);
  });

  it("in the Mac app, installs no focus or visibility re-read", () => {
    w.__BRISTLENOSE_EMBEDDED__ = true;
    const onWindow = vi.spyOn(window, "addEventListener");
    const onDocument = vi.spyOn(document, "addEventListener");
    const stop = watchAnonymise();
    expect(onWindow.mock.calls.map((c) => c[0])).not.toContain("focus");
    expect(onDocument.mock.calls.map((c) => c[0])).not.toContain("visibilitychange");
    stop();
    onWindow.mockRestore();
    onDocument.mockRestore();
  });

  it("keeps what it had when the read fails", async () => {
    applyHostAnonymise(true);
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new Error("offline")));
    await loadAnonymise();
    expect(getAnonymise()).toBe(true);
  });

  it("on the CLI, stores the switch with the serve and takes its echo", async () => {
    const fetchMock = respond({ anonymise: true, hosted: false });
    vi.stubGlobal("fetch", fetchMock);
    expect(await setAnonymise(true)).toBe(true);
    expect(fetchMock.mock.calls[0][0]).toBe("/api/preferences");
    expect(fetchMock.mock.calls[0][1].method).toBe("PUT");
    expect(JSON.parse(fetchMock.mock.calls[0][1].body)).toEqual({ anonymise: true });
    expect(getAnonymise()).toBe(true);
  });

  it("puts the old value back when the serve refuses", async () => {
    applyHostAnonymise(false);
    vi.stubGlobal("fetch", respond({ detail: "no" }, false));
    expect(await setAnonymise(true)).toBe(false);
    expect(getAnonymise()).toBe(false);
  });

  // Codex review, 19 Dec 2026: the rollback kept the boolean and lost "unknown",
  // so a refused write before the first read turned withheld into named.
  it("a refused write before anything is known leaves names withheld", async () => {
    vi.stubGlobal("fetch", respond({ detail: "no" }, false));
    expect(await setAnonymise(false)).toBe(false);
    expect(getAnonymise()).toBe(true);
  });

  it("tells its subscribers when unknown becomes off", () => {
    const heard = vi.fn();
    subscribe(heard);
    applyHostAnonymise(false);
    expect(getAnonymise()).toBe(false);
    expect(heard).toHaveBeenCalled();
  });

  it("a read that left before a Mac push never undoes it", async () => {
    let finish: (v: unknown) => void = () => {};
    vi.stubGlobal("fetch", vi.fn().mockReturnValue(new Promise((r) => { finish = r; })));
    const reading = loadAnonymise();
    applyHostAnonymise(true);
    finish({ ok: true, json: async () => ({ anonymise: false, hosted: true }) });
    await reading;
    expect(getAnonymise()).toBe(true);
  });

  it("a read that left before the researcher's switch never undoes it", async () => {
    let finish: (v: unknown) => void = () => {};
    const fetchMock = vi.fn()
      .mockReturnValueOnce(new Promise((r) => { finish = r; }))
      .mockResolvedValue({ ok: true, json: async () => ({ anonymise: true, hosted: false }) });
    vi.stubGlobal("fetch", fetchMock);
    const reading = loadAnonymise();
    await setAnonymise(true);
    finish({ ok: true, json: async () => ({ anonymise: false, hosted: false }) });
    await reading;
    expect(getAnonymise()).toBe(true);
  });

  it("a refused switch never undoes a Mac push that came while it was saving", async () => {
    applyHostAnonymise(false);
    let refuse: (v: unknown) => void = () => {};
    vi.stubGlobal("fetch", vi.fn().mockReturnValue(new Promise((r) => { refuse = r; })));
    const writing = setAnonymise(true);
    applyHostAnonymise(true);
    refuse({ ok: false, json: async () => ({ detail: "no" }) });
    await writing;
    expect(getAnonymise()).toBe(true);
  });

  it("in the Mac app, never reads the serve, and withholds names until the app says", async () => {
    w.__BRISTLENOSE_EMBEDDED__ = true;
    const fetchMock = respond({ anonymise: false, hosted: true });
    vi.stubGlobal("fetch", fetchMock);
    const stop = watchAnonymise();
    await loadAnonymise();
    window.dispatchEvent(new Event("focus"));
    document.dispatchEvent(new Event("visibilitychange"));
    await Promise.resolve();
    expect(fetchMock).not.toHaveBeenCalled();
    expect(getAnonymise()).toBe(true);
    applyHostAnonymise(false);
    expect(getAnonymise()).toBe(false);
    stop();
  });

  it("in the Mac app, a focus after the app's On reads nothing that could undo it", async () => {
    w.__BRISTLENOSE_EMBEDDED__ = true;
    const fetchMock = respond({ anonymise: false, hosted: true });
    vi.stubGlobal("fetch", fetchMock);
    const stop = watchAnonymise();
    applyHostAnonymise(true);
    window.dispatchEvent(new Event("focus"));
    await Promise.resolve();
    expect(fetchMock).not.toHaveBeenCalled();
    expect(getAnonymise()).toBe(true);
    stop();
  });

  it("in a browser, two reads answered out of order leave the later one's value", async () => {
    const answers: Array<(v: unknown) => void> = [];
    vi.stubGlobal("fetch", vi.fn(() => new Promise((r) => { answers.push(r); })));
    const older = loadAnonymise();
    const newer = loadAnonymise();
    answers[1]({ ok: true, json: async () => ({ anonymise: true, hosted: false }) });
    await newer;
    answers[0]({ ok: true, json: async () => ({ anonymise: false, hosted: false }) });
    await older;
    expect(getAnonymise()).toBe(true);
  });

  it("in the Mac app, asks the app and never the serve", async () => {
    const post = vi.fn();
    w.__BRISTLENOSE_EMBEDDED__ = true;
    w.webkit = { messageHandlers: { navigation: { postMessage: post } } };
    const fetchMock = vi.fn();
    vi.stubGlobal("fetch", fetchMock);
    await setAnonymise(true);
    expect(post).toHaveBeenCalledWith({ type: "set-preference", key: "anonymise", value: true });
    expect(fetchMock).not.toHaveBeenCalled();
    delete w.webkit;
  });

  it("in an exported file, is the value it was exported with", async () => {
    w.BRISTLENOSE_EXPORT = { anonymised: true, endpoints: {}, health: {} };
    const fetchMock = vi.fn();
    vi.stubGlobal("fetch", fetchMock);
    // getExportData caches its first read, so take fresh modules for this page.
    vi.resetModules();
    const fresh = await import("./AnonymiseStore");
    await fresh.loadAnonymise();
    expect(fresh.getAnonymise()).toBe(true);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("names the status line both ways", () => {
    const t = ((k: string) => k) as never;
    expect(anonymiseStatusLine(t, true)).toBe("export.namesRemoved");
    expect(anonymiseStatusLine(t, false)).toBe("export.namesIncluded");
  });
});

describe("the clipboard follows the preference", () => {
  it("withholds names before the value is known, and says so", async () => {
    const write = vi.fn().mockResolvedValue(undefined);
    vi.stubGlobal("navigator", { clipboard: { writeText: write } });
    initFromQuotes([quote()]);
    await copyQuotesToClipboard(getQuotesSnapshot(), ["q-p1-1"], ((k: string) => k) as never);
    expect(write.mock.calls[0][0]).not.toContain("Alice");
  });

  it("withholds names when it is on, with no argument from the caller", async () => {
    const write = vi.fn().mockResolvedValue(undefined);
    vi.stubGlobal("navigator", { clipboard: { writeText: write } });
    initFromQuotes([quote()]);
    applyHostAnonymise(true);
    await copyQuotesToClipboard(getQuotesSnapshot(), ["q-p1-1"], ((k: string) => k) as never);
    expect(write.mock.calls[0][0]).toBe("It was hidden\tp1\t\t01:10");
  });

  it("names them when it is off", async () => {
    const write = vi.fn().mockResolvedValue(undefined);
    vi.stubGlobal("navigator", { clipboard: { writeText: write } });
    initFromQuotes([quote()]);
    applyHostAnonymise(false);
    await copyQuotesToClipboard(getQuotesSnapshot(), ["q-p1-1"], ((k: string) => k) as never);
    expect(write.mock.calls[0][0]).toContain("Alice");
  });
});
