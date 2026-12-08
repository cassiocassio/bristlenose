/**
 * gulpNotebook: the web tab gulps unless it is the one in view, and the Mac is
 * told every time, tab bar or none (the app hides the web tab bar).
 */

import { afterEach, describe, expect, it, vi } from "vitest";
import { gulpNotebook } from "./notebookGulp";
import { postNotebookAdded } from "./notebookBridge";

vi.mock("./notebookBridge", () => ({ postNotebookAdded: vi.fn() }));

function tabBar(active: boolean): HTMLElement {
  document.body.innerHTML = `<nav class="bn-global-nav"><a class="bn-tab" href="/report/quotes/">Quotes</a><a class="bn-tab${active ? " active" : ""}" href="/report/notebook/">Notebook</a></nav>`;
  return document.querySelector('[href="/report/notebook/"]') as HTMLElement;
}

describe("gulpNotebook", () => {
  afterEach(() => {
    document.body.innerHTML = "";
    vi.mocked(postNotebookAdded).mockClear();
  });

  it("gulps the Notebook tab and no other, and tells the Mac", () => {
    const tab = tabBar(false);
    gulpNotebook();
    expect(tab).toHaveAttribute("data-gulp");
    expect(document.querySelectorAll("[data-gulp]")).toHaveLength(1);
    expect(postNotebookAdded).toHaveBeenCalledTimes(1);
  });

  it("leaves the tab still while it is the active one", () => {
    const tab = tabBar(true);
    gulpNotebook();
    expect(tab).not.toHaveAttribute("data-gulp");
  });

  it("tells the Mac even with no tab bar on the page", () => {
    gulpNotebook();
    expect(postNotebookAdded).toHaveBeenCalledTimes(1);
  });
});
