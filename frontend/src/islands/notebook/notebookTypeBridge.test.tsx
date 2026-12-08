import { render } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const posted: unknown[] = [];
vi.mock("../../utils/embedded", () => ({ isEmbedded: () => true }));
vi.mock("../../shims/bridge", () => ({ postNotebookTypePrefs: (p: unknown) => posted.push(p) }));

import { NotebookTypeMeasure } from "./notebookTypeMeasure";
import { _resetNotebookType, getNotebookType } from "../../contexts/NotebookTypeStore";

const menu = (action: string, value: unknown) =>
  window.dispatchEvent(new CustomEvent("bn:menu-action", { detail: { action, payload: { value } } }));

beforeEach(() => {
  posted.length = 0;
  localStorage.clear();
  _resetNotebookType();
});
afterEach(() => _resetNotebookType());

describe("the Notebook lens, for the Mac's Format menu and Aa popover", () => {
  function mount() {
    return render(
      <section className="bn-notebook">
        <NotebookTypeMeasure />
      </section>,
    );
  }

  it("mirrors the values on mount and on every change", () => {
    mount();
    expect(posted).toEqual([{ font: "serif", size: 0.5 }]);
    menu("setNotebookSize", 0.8);
    expect(posted[posted.length - 1]).toEqual({ font: "serif", size: 0.8 });
  });

  it("takes the menu actions, a size anywhere on the scale, and ignores what it does not know", () => {
    mount();
    menu("setNotebookFont", "sans");
    menu("setNotebookSize", 0.37);
    menu("setNotebookFont", "comic");
    menu("setNotebookSize", "big");
    expect(getNotebookType()).toEqual({ font: "sans", size: 0.37 });
  });

  it("stops listening when the lens goes", () => {
    const view = mount();
    view.unmount();
    menu("setNotebookFont", "sans");
    expect(getNotebookType().font).toBe("serif");
  });
});
