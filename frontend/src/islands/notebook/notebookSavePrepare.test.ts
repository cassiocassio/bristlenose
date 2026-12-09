/**
 * The page's answer to the Mac's Save Notebook As… (§12.3). What a researcher
 * would notice: a file of an older draft than the one on screen; a panel that
 * saves one file when their open clips needed a folder beside it; a save that
 * hangs because the page never answered.
 */

import { afterEach, describe, expect, it, vi } from "vitest";
import { prepareNotebookSave } from "./notebookSavePrepare";
import { resetNotebookFlushForTests, setNotebookBlock, setNotebookFlusher } from "./notebookFlush";

const respond = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

afterEach(() => {
  vi.unstubAllGlobals();
  resetNotebookFlushForTests();
});

describe("prepareNotebookSave", () => {
  it("saves what is on screen first, then counts the open clips the server will send", async () => {
    const order: string[] = [];
    setNotebookFlusher(async () => {
      order.push("flush");
      return true;
    });
    const fetched = vi.fn(async (url: string) => {
      order.push("render");
      expect(url).toMatch(/\/notebook\/render\?format=markdown&clips=true/);
      return respond({ manifest: [{}, {}] });
    });
    vi.stubGlobal("fetch", fetched);
    expect(await prepareNotebookSave(() => "Checkout findings")).toEqual({
      saved: true,
      title: "Checkout findings",
      clips: 2,
    });
    expect(order).toEqual(["flush", "render"]);
  });

  it("answers not saved, and reads nothing, when the writing is not all on the server", async () => {
    setNotebookBlock("retrying", true);
    const fetched = vi.fn(async () => respond({ manifest: [] }));
    vi.stubGlobal("fetch", fetched);
    expect(await prepareNotebookSave(() => "T")).toEqual({ saved: false, title: "T", clips: 0 });
    expect(fetched).not.toHaveBeenCalled();
  });

  it("answers not saved when the save itself throws, rather than leaving the app to time out", async () => {
    setNotebookFlusher(async () => {
      throw new Error("disk full");
    });
    vi.stubGlobal("fetch", vi.fn(async () => respond({ manifest: [] })));
    expect(await prepareNotebookSave(() => "T")).toEqual({ saved: false, title: "T", clips: 0 });
  });

  it("answers even when the clips can't be counted, so the app is never left waiting", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => respond({ detail: "no" }, 500)));
    expect(await prepareNotebookSave(() => "")).toEqual({ saved: true, title: "", clips: 0, failed: true });
  });
});
