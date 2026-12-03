/**
 * One lease per window (docs/design-notebook.md §4.4): a reload keeps its id, so
 * the researcher is not locked out of their own notebook for a minute; a
 * duplicated tab, which copies sessionStorage, takes an id of its own, so two
 * tabs never both believe they hold the lease.
 */

import { afterEach, describe, expect, it, vi } from "vitest";

async function freshId(): Promise<string> {
  vi.resetModules();
  const api = await import("./notebookApi");
  return api.newClientId();
}

describe("the notebook's client id", () => {
  afterEach(() => {
    sessionStorage.clear();
    delete (window as unknown as { __bnNbLive?: string | null }).__bnNbLive;
  });

  it("is the same after a reload", async () => {
    const first = await freshId();
    window.dispatchEvent(new Event("pagehide")); // the reload unloads the page
    expect(await freshId()).toBe(first);
  });

  it("is new in a duplicated tab", async () => {
    const first = await freshId();
    // A duplicate starts with the original's sessionStorage, the original still open.
    expect(await freshId()).not.toBe(first);
  });

  it("is new in a tab duplicated before the notebook was first used", async () => {
    const first = await freshId();
    window.dispatchEvent(new Event("pagehide")); // a reload...
    // ...whose page marks itself live at load (main.tsx), then is duplicated
    // before anyone opens the notebook: the copy starts with "live".
    (window as unknown as { __bnNbLive?: string | null }).__bnNbLive = "1";
    expect(await freshId()).not.toBe(first);
  });
});
