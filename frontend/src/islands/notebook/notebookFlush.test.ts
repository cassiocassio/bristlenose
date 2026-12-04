/**
 * What the Mac app hears when it asks, at quit, whether the notebook is saved
 * (docs/design-notebook.md §4.5, NotebookQuitFlush.swift). "Yes" when it isn't
 * would lose the researcher's last words without a question.
 */

import { afterEach, describe, expect, it } from "vitest";
import { resetNotebookFlushForTests, setNotebookBlock, setNotebookFlusher } from "./notebookFlush";

const ask = () => (window as unknown as { bnFlushNotebook: () => Promise<boolean> }).bnFlushNotebook();

describe("the page's answer at quit", () => {
  afterEach(() => resetNotebookFlushForTests());

  it("is the open notebook's save, and yes when none is open", async () => {
    expect(await ask()).toBe(true);
    setNotebookFlusher(async () => false);
    expect(await ask()).toBe(false);
    setNotebookFlusher(async () => true);
    expect(await ask()).toBe(true);
  });

  it("is no while unsent text waits elsewhere, or when the save throws", async () => {
    setNotebookBlock("loading", true);
    expect(await ask()).toBe(false);
    setNotebookBlock("loading", false);
    setNotebookFlusher(() => Promise.reject(new Error("offline")));
    expect(await ask()).toBe(false);
  });
});
