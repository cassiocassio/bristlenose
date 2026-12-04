/**
 * The gutter's + (docs/design-notebook.md §9.2): beside the block under the
 * pointer, it starts an empty line below that block with the insert menu open,
 * stays while the pointer crosses the gutter to reach it, and stays away from
 * a page that is only being read.
 */

import { afterEach, describe, expect, it } from "vitest";
import { act, cleanup, fireEvent, render } from "@testing-library/react";
import { Editor } from "@tiptap/core";
import type { Editor as ReactEditor } from "@tiptap/react";
import { baseExtensions } from "./schema";
import { InsertMenuExt, insertKey } from "./insertMenu";
import { GutterPlus } from "./GutterPlus";

let editors: Editor[] = [];
afterEach(() => {
  cleanup();
  editors.forEach((e) => e.destroy());
  editors = [];
});

const rect = (left: number, top: number, right: number, bottom: number) =>
  ({ left, top, right, bottom, width: right - left, height: bottom - top, x: left, y: top }) as DOMRect;

/** A page at x 200–600, its blocks 40 px tall from the top (jsdom has no layout). */
function makeEditor() {
  const editor = new Editor({
    extensions: [...baseExtensions(), InsertMenuExt],
    content: {
      type: "doc",
      content: [
        { type: "title", content: [{ type: "text", text: "Findings" }] },
        { type: "paragraph", content: [{ type: "text", text: "One" }] },
        { type: "paragraph", content: [{ type: "text", text: "Two" }] },
      ],
    },
  });
  editors.push(editor);
  const page = editor.view.dom;
  page.getBoundingClientRect = () => rect(200, 0, 600, 40 * page.children.length);
  Array.from(page.children).forEach((kid, i) => {
    (kid as HTMLElement).getBoundingClientRect = () => rect(200, 40 * i, 600, 40 * i + 40);
  });
  return editor;
}

const point = (x: number, y: number) =>
  act(() => {
    fireEvent.mouseMove(window, { clientX: x, clientY: y });
  });

describe("the gutter's +", () => {
  it("starts a line below the block under the pointer, with the insert menu open", () => {
    const editor = makeEditor();
    const view = render(<GutterPlus editor={editor as unknown as ReactEditor} editable />);
    expect(view.container.querySelector(".bn-nb-plus")).toBeNull();
    point(300, 50); // over "One"
    const plus = view.container.querySelector(".bn-nb-plus") as HTMLElement;
    expect(plus.getAttribute("aria-hidden")).toBe("true"); // / and Insert… are the keyboard's way
    // In the gutter, beside the block.
    expect(parseFloat(plus.style.left)).toBeLessThan(200);
    expect(parseFloat(plus.style.top)).toBe(42);
    act(() => {
      fireEvent.mouseDown(plus);
    });
    const texts: string[] = [];
    editor.state.doc.forEach((n) => texts.push(n.textContent));
    expect(texts).toEqual(["Findings", "One", "/", "Two"]);
    expect(insertKey.getState(editor.state)?.trigger).toMatchObject({ kind: "/" });
  });

  it("stays while the pointer crosses the gutter to it, and goes beyond the gutter", () => {
    const editor = makeEditor();
    const view = render(<GutterPlus editor={editor as unknown as ReactEditor} editable />);
    point(300, 90); // over "Two"
    // Out of the page, through the empty gutter, onto the + itself (review: it
    // went as the pointer left the page, and could never be reached).
    point(190, 90);
    point(160, 90);
    expect(view.container.querySelector(".bn-nb-plus")).not.toBeNull();
    point(100, 90); // well past the gutter
    expect(view.container.querySelector(".bn-nb-plus")).toBeNull();
  });

  it("is not offered beside the title, or while a button is held", () => {
    const editor = makeEditor();
    const view = render(<GutterPlus editor={editor as unknown as ReactEditor} editable />);
    point(300, 10);
    expect(view.container.querySelector(".bn-nb-plus")).toBeNull();
    act(() => {
      fireEvent.mouseMove(window, { clientX: 300, clientY: 50, buttons: 1 });
    });
    expect(view.container.querySelector(".bn-nb-plus")).toBeNull();
  });

  it("stays away from a page that is only being read", () => {
    const editor = makeEditor();
    const view = render(<GutterPlus editor={editor as unknown as ReactEditor} editable={false} />);
    point(300, 50);
    expect(view.container.querySelector(".bn-nb-plus")).toBeNull();
  });

  it("does nothing if the page became read-only under the pointer", () => {
    const editor = makeEditor();
    const view = render(<GutterPlus editor={editor as unknown as ReactEditor} editable />);
    point(300, 50);
    const plus = view.container.querySelector(".bn-nb-plus") as HTMLElement;
    editor.setEditable(false, false);
    act(() => {
      fireEvent.mouseDown(plus);
    });
    expect(editor.state.doc.childCount).toBe(3);
  });
});
