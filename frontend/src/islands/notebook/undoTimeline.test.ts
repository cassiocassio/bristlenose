/**
 * ⌘Z in the notebook undoes the newest act, whichever history holds it
 * (docs/design-notebook.md §13): the page's own (typing, a removed block) or
 * the report's (a star or tag made on a card in the page).
 */

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { Editor } from "@tiptap/core";
import { UndoRedo } from "@tiptap/extensions";
import { TextSelection } from "@tiptap/pm/state";
import { closeHistory } from "@tiptap/pm/history";
import { baseExtensions } from "./schema";
import { UndoNamesExt } from "./undoNames";
import { NewestUndoKeys, newest, newestLabels, runNewest, watchUndoStore } from "./undoTimeline";
import { getUndoState, pushUndo, resetUndoStore } from "../../contexts/UndoStore";

let editor: Editor;
let unwatch: () => void;

function makeEditor(): Editor {
  return new Editor({
    extensions: [...baseExtensions(), UndoRedo, UndoNamesExt, NewestUndoKeys],
    content: {
      type: "doc",
      content: [
        { type: "title", content: [{ type: "text", text: "Study" }] },
        { type: "paragraph", content: [{ type: "text", text: "Lead" }] },
        { type: "paragraph", content: [{ type: "text", text: "Kept" }] },
      ],
    },
  });
}

/** Type at the end of the first paragraph, as a new history event. */
function type(text: string) {
  const end = editor.state.doc.child(0).nodeSize + editor.state.doc.child(1).nodeSize - 1;
  const tr = editor.state.tr.setSelection(TextSelection.create(editor.state.doc, end)).insertText(text);
  editor.view.dispatch(tr);
}

/** A star made on a card, as QuotesContext records it. */
function star() {
  const entry = { action: "star", undo: vi.fn(), redo: vi.fn() };
  pushUndo(entry);
  return entry;
}

const text = () => editor.getText();
const flush = () => new Promise((r) => setTimeout(r, 0));

beforeEach(() => {
  resetUndoStore();
  editor = makeEditor();
  unwatch = watchUndoStore(editor);
});
afterEach(() => {
  unwatch();
  editor.destroy();
});

describe("the newest act wins", () => {
  it("a star made after typing is undone first, then the typing; redo goes back in turn", async () => {
    type(" more");
    // The history groups keystrokes within half a second: close the event.
    editor.view.dispatch(closeHistory(editor.state.tr));
    const s = star();
    expect(newestLabels(editor)).toMatchObject({ canUndo: true, undo: "star" });
    runNewest(editor, "undo");
    await flush();
    expect(s.undo).toHaveBeenCalledTimes(1);
    expect(text()).toContain("Lead more"); // the page untouched
    runNewest(editor, "undo");
    expect(text()).not.toContain("more");
    // Redo: the typing was undone last, so it comes back first.
    expect(newestLabels(editor)).toMatchObject({ canRedo: true, redo: "typing" });
    runNewest(editor, "redo");
    expect(text()).toContain("Lead more");
    expect(s.redo).not.toHaveBeenCalled();
    runNewest(editor, "redo");
    await flush();
    expect(s.redo).toHaveBeenCalledTimes(1);
  });

  it("a block removed after a star comes back first, and the star stays (the case routing by selection got wrong)", async () => {
    const s = star();
    // Delete the "Kept" paragraph: the selection then sits on a neighbour.
    const at = editor.state.doc.child(0).nodeSize + editor.state.doc.child(1).nodeSize;
    editor.view.dispatch(editor.state.tr.delete(at, at + editor.state.doc.child(2).nodeSize));
    expect(text()).not.toContain("Kept");
    runNewest(editor, "undo");
    await flush();
    expect(text()).toContain("Kept");
    expect(s.undo).not.toHaveBeenCalled();
    runNewest(editor, "undo");
    await flush();
    expect(s.undo).toHaveBeenCalledTimes(1);
  });

  it("a star made before the typing: undone second, so redone first; a redone act is newest again", async () => {
    const s = star();
    type(" A");
    runNewest(editor, "undo"); // the typing
    expect(text()).not.toContain(" A");
    runNewest(editor, "undo"); // the star, undone last
    await flush();
    expect(s.undo).toHaveBeenCalledTimes(1);
    expect(newest(editor, "redo")).toBe("store");
    runNewest(editor, "redo"); // the star comes back first
    await flush();
    expect(s.redo).toHaveBeenCalledTimes(1);
    runNewest(editor, "redo"); // then the typing
    expect(text()).toContain(" A");
    // The typing was redone after the star: Undo takes it first.
    expect(newest(editor, "undo")).toBe("editor");
  });

  it("a star redone after typing that came later is newer than that typing", async () => {
    const s = star();
    runNewest(editor, "undo");
    await flush();
    type(" B"); // the page's history ends nothing in the report's redo
    runNewest(editor, "redo"); // the star: the only thing to redo
    await flush();
    expect(s.redo).toHaveBeenCalledTimes(1);
    expect(newest(editor, "undo")).toBe("store");
  });

  it("typing on either side of a star is two acts: after it, the star, before it", async () => {
    type(" a");
    const s = star();
    await flush(); // the star closes the page's history event
    type("b"); // within half a second: without that, merged into " a"
    runNewest(editor, "undo");
    expect(text()).toContain(" a");
    expect(text()).not.toContain(" ab");
    runNewest(editor, "undo");
    await flush();
    expect(s.undo).toHaveBeenCalledTimes(1);
    runNewest(editor, "undo");
    expect(text()).not.toContain(" a");
  });

  it("a card act redone from here also starts a new event of the page's typing", async () => {
    const s = star();
    runNewest(editor, "undo");
    await flush();
    type(" a");
    runNewest(editor, "redo"); // the star, undone after nothing newer on the page
    await flush();
    expect(s.redo).toHaveBeenCalledTimes(1);
    type("b"); // within half a second of " a"
    runNewest(editor, "undo");
    expect(text()).toContain(" a"); // only "b" went
    expect(text()).not.toContain(" ab");
  });

  it("an act from before the page opened is not on its timeline", async () => {
    unwatch();
    resetUndoStore();
    const s = star(); // on the Quotes lens, before the notebook opened
    unwatch = watchUndoStore(editor);
    expect(newest(editor, "undo")).toBeNull(); // nothing would be seen to change
    type(" x");
    runNewest(editor, "undo");
    expect(runNewest(editor, "undo")).toBe(false);
    await flush();
    expect(s.undo).not.toHaveBeenCalled();
  });

  it("a card's undo whose write fails goes back where it was, not to the front", async () => {
    type(" a");
    editor.view.dispatch(closeHistory(editor.state.tr));
    let fail: (e: Error) => void = () => {};
    const entry = { action: "star", undo: vi.fn(() => new Promise<void>((_, reject) => (fail = reject))), redo: vi.fn() };
    pushUndo(entry);
    await flush();
    runNewest(editor, "undo"); // the star's undo, its write in flight
    type(" NEW");
    const quiet = vi.spyOn(console, "error").mockImplementation(() => {});
    fail(new Error("offline"));
    await flush();
    await flush();
    quiet.mockRestore();
    expect(getUndoState().undoAction).toBe("star"); // the store put it back
    expect(newest(editor, "undo")).toBe("editor"); // " NEW" is still the newest act
  });

  it("a page only being read keeps its text: Undo takes only the report's acts", async () => {
    type(" x");
    editor.setEditable(false, false);
    expect(newest(editor, "undo")).toBeNull();
    const s = star();
    runNewest(editor, "undo");
    await flush();
    expect(s.undo).toHaveBeenCalledTimes(1);
    expect(text()).toContain(" x");
  });

  it("the page's own ⌘Z goes by the timeline", async () => {
    type(" x");
    editor.view.dispatch(closeHistory(editor.state.tr));
    const s = star();
    const mac = /Mac|iP(hone|[oa]d)/.test(navigator.platform);
    const press = new KeyboardEvent("keydown", { key: "z", metaKey: mac, ctrlKey: !mac, bubbles: true, cancelable: true });
    editor.view.dom.dispatchEvent(press);
    await flush();
    expect(press.defaultPrevented).toBe(true);
    expect(s.undo).toHaveBeenCalledTimes(1);
    expect(text()).toContain(" x");
    expect(getUndoState().canRedo).toBe(true);
  });
});
