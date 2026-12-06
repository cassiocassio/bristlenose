/**
 * The format bar (docs/design-notebook.md §9.6): it shows over a selection of
 * words in the page, never in the title, an empty selection or a page only
 * being read, waits out a drag-select, and its buttons act on the selection
 * without taking the focus from the page.
 */

import { afterEach, describe, expect, it } from "vitest";
import { act, cleanup, fireEvent, render } from "@testing-library/react";
import { Editor } from "@tiptap/core";
import type { Editor as ReactEditor } from "@tiptap/react";
import { TextSelection } from "@tiptap/pm/state";
import { baseExtensions } from "./schema";
import { FormatBar, formatBarPlace } from "./FormatBar";
import { ensureNotebookStrings } from "./notebookStrings";

let editors: Editor[] = [];
afterEach(() => {
  cleanup();
  editors.forEach((e) => e.destroy());
  editors = [];
});

/** Title "Findings" (1–9), then "Some words here" from 11. jsdom lays nothing
 *  out, so focus and coordinates are the browser's answers, given here. */
function makeEditor(lineTop = 100) {
  const editor = new Editor({
    extensions: baseExtensions(),
    content: {
      type: "doc",
      content: [
        { type: "title", content: [{ type: "text", text: "Findings" }] },
        { type: "paragraph", content: [{ type: "text", text: "Some words here" }] },
      ],
    },
  });
  editor.view.hasFocus = () => true;
  editor.view.coordsAtPos = (pos: number) => ({ top: lineTop, bottom: lineTop + 16, left: pos * 10, right: pos * 10 + 8 });
  editors.push(editor);
  return editor;
}

const select = (editor: Editor, from: number, to: number) =>
  editor.view.dispatch(editor.state.tr.setSelection(TextSelection.create(editor.state.doc, from, to)));
const asReact = (e: Editor) => e as unknown as ReactEditor;

describe("where the format bar shows", () => {
  it("over a selection of the page's words, and nowhere else", () => {
    const editor = makeEditor();
    select(editor, 11, 15);
    expect(formatBarPlace(asReact(editor))).toEqual({ top: 64, left: (110 + 158) / 2 });
    select(editor, 11, 11);
    expect(formatBarPlace(asReact(editor))).toBeNull(); // nothing selected
    select(editor, 2, 5);
    expect(formatBarPlace(asReact(editor))).toBeNull(); // the title
    select(editor, 5, 13);
    expect(formatBarPlace(asReact(editor))).toBeNull(); // from the title into the page
    select(editor, 11, 15);
    editor.setEditable(false, false);
    expect(formatBarPlace(asReact(editor))).toBeNull(); // only being read
    editor.setEditable(true, false);
    editor.view.hasFocus = () => false;
    expect(formatBarPlace(asReact(editor))).toBeNull(); // the page doesn't have the keyboard
  });

  it("below the line when there is no room above it", () => {
    const editor = makeEditor(20);
    select(editor, 11, 15);
    expect(formatBarPlace(asReact(editor))?.top).toBe(20 + 16 + 8);
  });
});

describe("the format bar's buttons", () => {
  it("format the selection, keep it and the focus, and say which is on", async () => {
    await ensureNotebookStrings();
    const editor = makeEditor();
    const { container } = render(<FormatBar editor={asReact(editor)} editable />);
    act(() => select(editor, 11, 15));
    const press = (label: string) => {
      const b = container.querySelector<HTMLButtonElement>(`[data-format="${label}"]`)!;
      let kept = false;
      act(() => {
        kept = !fireEvent.mouseDown(b); // false when the default (taking focus) was prevented
      });
      return kept;
    };
    const bar = container.querySelector(".bn-nb-fmt")!;
    expect(bar.getAttribute("aria-hidden")).toBe("true"); // Format ▸ and the keys are the keyboard path
    expect(container.querySelector("button")!.tabIndex).toBe(-1);
    expect(press("Bold")).toBe(true);
    expect(container.querySelector('[data-format="Bold"]')!.getAttribute("aria-pressed")).toBe("true");
    press("Italic");
    press("Highlight");
    expect(editor.getJSON().content?.[1].content?.[0].marks?.map((m) => m.type)).toEqual(["bold", "italic", "highlight"]);
    expect(editor.state.selection.from).toBe(11);
    press("Heading");
    expect(editor.getJSON().content?.[1].type).toBe("heading");
    act(() => select(editor, 11, 11));
    expect(container.querySelector(".bn-nb-fmt")).toBeNull();
  });

  it("waits out a drag-select, and goes when the page goes read-only", async () => {
    await ensureNotebookStrings();
    const editor = makeEditor();
    const view = render(<FormatBar editor={asReact(editor)} editable />);
    editor.view.posAtCoords = () => null; // jsdom has no layout for ProseMirror's own press
    act(() => {
      editor.view.dom.dispatchEvent(new MouseEvent("mousedown", { bubbles: true }));
      select(editor, 11, 15);
    });
    expect(view.container.querySelector(".bn-nb-fmt")).toBeNull(); // the mouse is still down
    act(() => {
      window.dispatchEvent(new MouseEvent("mouseup"));
    });
    expect(view.container.querySelector(".bn-nb-fmt")).not.toBeNull();
    editor.setEditable(false, false); // silent, as the lens calls it
    view.rerender(<FormatBar editor={asReact(editor)} editable={false} />);
    expect(view.container.querySelector(".bn-nb-fmt")).toBeNull();
  });

  it("comes back after a drag, which ends with dragend rather than a mouseup", async () => {
    // Review, 6 Dec: after a drag the bar stayed away until the next click.
    await ensureNotebookStrings();
    const editor = makeEditor();
    const view = render(<FormatBar editor={asReact(editor)} editable />);
    editor.view.posAtCoords = () => null;
    act(() => {
      editor.view.dom.dispatchEvent(new MouseEvent("mousedown", { bubbles: true }));
    });
    act(() => {
      window.dispatchEvent(new Event("dragend"));
      select(editor, 11, 15);
    });
    expect(view.container.querySelector(".bn-nb-fmt")).not.toBeNull();
  });

  it("offers no Heading in a list, where one would split the list", async () => {
    await ensureNotebookStrings();
    const editor = makeEditor();
    act(() => {
      editor.commands.setContent({
        type: "doc",
        content: [
          { type: "title", content: [{ type: "text", text: "Findings" }] },
          { type: "bulletList", content: [{ type: "listItem", content: [{ type: "paragraph", content: [{ type: "text", text: "an item" }] }] }] },
        ],
      });
    });
    const view = render(<FormatBar editor={asReact(editor)} editable />);
    act(() => select(editor, 13, 16));
    const labels = [...view.container.querySelectorAll(".bn-nb-fmt button")].map((b) => b.textContent);
    expect(labels).toEqual(["B", "I", "A"]);
  });
});
