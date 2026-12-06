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
import { InsertMenu, InsertMenuExt, insertKey } from "./insertMenu";
import { GutterPlus, addBelow } from "./GutterPlus";
import { TextSelection } from "@tiptap/pm/state";
import type { SignalDisplay } from "./notebookApi";
import { FROM_SERVER } from "./evidence";
import { ensureNotebookStrings } from "./notebookStrings";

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
  // The report's centre column, 0–1000 (the + stays inside it).
  const column = document.createElement("div");
  column.className = "center";
  column.getBoundingClientRect = () => rect(0, 0, 1000, 900);
  column.append(editor.view.dom.parentElement ?? editor.view.dom);
  const page = editor.view.dom;
  page.getBoundingClientRect = () => rect(200, 0, 600, 40 * page.children.length);
  Array.from(page.children).forEach((kid, i) => {
    (kid as HTMLElement).getBoundingClientRect = () => rect(200, 40 * i, 600, 40 * i + 40);
  });
  return editor;
}

/** A press and a release on the +: a click, as the browser sends it. */
const clickPlus = (plus: HTMLElement) =>
  act(() => {
    fireEvent.mouseDown(plus);
    fireEvent.mouseUp(plus);
    fireEvent.click(plus);
  });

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
    clickPlus(plus);
    const texts: string[] = [];
    editor.state.doc.forEach((n) => texts.push(n.textContent));
    // An empty line: no "/" in the text (owner, 6 Dec), the menu open on it.
    expect(texts).toEqual(["Findings", "One", "", "Two"]);
    expect(insertKey.getState(editor.state)?.trigger).toMatchObject({ kind: "/", query: "" });
  });

  it("writes ordinary text when the researcher just types, with no / left behind", () => {
    const editor = makeEditor();
    addBelow(editor as unknown as ReactEditor, 1);
    const at = editor.state.selection.from;
    editor.view.dispatch(editor.state.tr.insertText("Hello", at));
    expect(editor.state.doc.child(2).textContent).toBe("Hello");
    expect(insertKey.getState(editor.state)?.trigger).toBeNull(); // the menu went with the first letter
  });

  it("closes on Escape, and a / typed there afterwards opens the menu as usual", () => {
    const editor = makeEditor();
    document.body.append(editor.view.dom);
    editor.view.coordsAtPos = () => ({ top: 100, bottom: 116, left: 50, right: 58 });
    render(<InsertMenu editor={editor as unknown as ReactEditor} people={[]} tags={[]} editable />);
    act(() => addBelow(editor as unknown as ReactEditor, 1));
    const esc = new KeyboardEvent("keydown", { key: "Escape", bubbles: true, cancelable: true });
    act(() => {
      editor.view.dom.dispatchEvent(esc);
    });
    expect(insertKey.getState(editor.state)?.trigger).toBeNull();
    act(() => editor.view.dispatch(editor.state.tr.insertText("/")));
    expect(insertKey.getState(editor.state)?.trigger).toMatchObject({ kind: "/", query: "" });
    editor.view.dom.remove();
  });

  it("closes when the caret leaves the line, even for another empty one", () => {
    const editor = makeEditor();
    // An empty line at the end, then the + below "One".
    editor.view.dispatch(editor.state.tr.insert(editor.state.doc.content.size, editor.schema.nodes.paragraph.create()));
    addBelow(editor as unknown as ReactEditor, 1);
    const last = editor.state.doc.content.size - 1;
    editor.view.dispatch(editor.state.tr.setSelection(TextSelection.create(editor.state.doc, last)));
    expect(insertKey.getState(editor.state)?.opened).toBeNull();
    expect(insertKey.getState(editor.state)?.trigger).toBeNull();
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

  it("stays through the margin between two blocks, beside the one above", () => {
    const editor = makeEditor();
    const view = render(<GutterPlus editor={editor as unknown as ReactEditor} editable />);
    const one = editor.view.dom.children[1] as HTMLElement;
    one.getBoundingClientRect = () => rect(200, 40, 600, 70); // a 10 px margin below it
    point(300, 75);
    expect(parseFloat((view.container.querySelector(".bn-nb-plus") as HTMLElement).style.top)).toBe(42);
  });

  it("follows its block when the page moves under a still pointer, and keeps inside the column", () => {
    const editor = makeEditor();
    const view = render(<GutterPlus editor={editor as unknown as ReactEditor} editable />);
    point(300, 50);
    const one = editor.view.dom.children[1] as HTMLElement;
    one.getBoundingClientRect = () => rect(200, 44, 600, 84); // a clip opened above: no transaction
    point(301, 50);
    expect(parseFloat((view.container.querySelector(".bn-nb-plus") as HTMLElement).style.top)).toBe(46);
    // A column too narrow for the gutter: none rather than over the sidebar.
    (editor.view.dom.closest(".center") as HTMLElement).getBoundingClientRect = () => rect(180, 0, 1000, 900);
    point(302, 50);
    expect(view.container.querySelector(".bn-nb-plus")).toBeNull();
  });

  it("leaves no + behind when the page turns read-only and back", () => {
    const editor = makeEditor();
    const view = render(<GutterPlus editor={editor as unknown as ReactEditor} editable />);
    point(300, 50);
    view.rerender(<GutterPlus editor={editor as unknown as ReactEditor} editable={false} />);
    view.rerender(<GutterPlus editor={editor as unknown as ReactEditor} editable />);
    expect(view.container.querySelector(".bn-nb-plus")).toBeNull();
    point(300, 50); // and it comes back for the same block
    expect(view.container.querySelector(".bn-nb-plus")).not.toBeNull();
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

  // docs/design-notebook-margin-states.md, F4: it acted on the press, so a press
  // could not be taken back by moving off it.
  it("acts on release inside it: a press moved off and let go adds nothing", () => {
    const editor = makeEditor();
    const view = render(<GutterPlus editor={editor as unknown as ReactEditor} editable />);
    point(300, 50);
    const plus = () => view.container.querySelector(".bn-nb-plus") as HTMLElement | null;
    act(() => {
      fireEvent.mouseDown(plus()!);
    });
    expect(editor.state.doc.childCount).toBe(3); // nothing yet
    act(() => {
      fireEvent.mouseMove(window, { clientX: 120, clientY: 50, buttons: 1 }); // off it, still held
    });
    expect(plus()).not.toBeNull(); // the + stays while its press is held
    act(() => {
      fireEvent.mouseUp(window); // let go elsewhere: no click
    });
    expect(editor.state.doc.childCount).toBe(3);
    point(300, 50);
    clickPlus(plus()!);
    expect(editor.state.doc.childCount).toBe(4);
  });

  // F3: it went with every transaction, the server's included, and came back
  // only when the pointer moved.
  it("stays under a still pointer through the server's changes, and goes while the researcher types", () => {
    const editor = makeEditor();
    const view = render(<GutterPlus editor={editor as unknown as ReactEditor} editable />);
    const plus = () => view.container.querySelector(".bn-nb-plus") as HTMLElement | null;
    point(300, 50);
    const two = 1 + editor.state.doc.child(0).nodeSize + editor.state.doc.child(1).nodeSize + 1;
    act(() => editor.view.dispatch(editor.state.tr.insertText("!", two).setMeta(FROM_SERVER, true)));
    expect(plus()).not.toBeNull();
    // The server's change moved its block: the + follows it, from the pointer at rest.
    const one = editor.view.dom.children[1] as HTMLElement;
    one.getBoundingClientRect = () => rect(200, 44, 600, 84);
    act(() => editor.view.dispatch(editor.state.tr.insertText("?", two).setMeta(FROM_SERVER, true)));
    expect(parseFloat(plus()!.style.top)).toBe(46);
    // A selection that moves is not typing.
    act(() => editor.view.dispatch(editor.state.tr.setSelection(TextSelection.create(editor.state.doc, two))));
    expect(plus()).not.toBeNull();
    act(() => editor.view.dispatch(editor.state.tr.insertText("x", two)));
    expect(plus()).toBeNull();
    point(300, 50);
    expect(plus()).not.toBeNull();
  });

  it("forgets the pointer once it leaves the window: a later change draws no +", () => {
    // Review, 6 Dec: a server change or a caret move drew it again at the old
    // spot, with the pointer outside the window.
    const editor = makeEditor();
    const view = render(<GutterPlus editor={editor as unknown as ReactEditor} editable />);
    const plus = () => view.container.querySelector(".bn-nb-plus") as HTMLElement | null;
    point(300, 50);
    expect(plus()).not.toBeNull();
    act(() => {
      fireEvent.mouseLeave(document);
    });
    expect(plus()).toBeNull();
    act(() => editor.view.dispatch(editor.state.tr.insertText("!", 3).setMeta(FROM_SERVER, true)));
    act(() => editor.view.dispatch(editor.state.tr.setSelection(TextSelection.create(editor.state.doc, 2))));
    expect(plus()).toBeNull();
    point(300, 50); // back in: it returns
    expect(plus()).not.toBeNull();
  });

  it("keeps a press held through the server's change, and the release still adds the line", () => {
    // Review, 6 Dec: a server change under a held press read the press as over,
    // and the next held move took the + away with the click.
    const editor = makeEditor();
    const view = render(<GutterPlus editor={editor as unknown as ReactEditor} editable />);
    const plus = () => view.container.querySelector(".bn-nb-plus") as HTMLElement | null;
    point(300, 50);
    act(() => {
      fireEvent.mouseDown(plus()!);
    });
    act(() => editor.view.dispatch(editor.state.tr.insertText("!", 3).setMeta(FROM_SERVER, true)));
    act(() => {
      fireEvent.mouseMove(window, { clientX: 301, clientY: 50, buttons: 1 }); // a 1 px tremor, still held
    });
    expect(plus()).not.toBeNull();
    act(() => {
      fireEvent.mouseUp(plus()!);
      fireEvent.click(plus()!);
    });
    expect(editor.state.doc.childCount).toBe(4);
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
    clickPlus(plus);
    expect(editor.state.doc.childCount).toBe(3);
    // The + went with the click; back on the page, it is offered again for that block.
    expect(view.container.querySelector(".bn-nb-plus")).toBeNull();
    editor.setEditable(true, false);
    point(300, 50);
    expect(view.container.querySelector(".bn-nb-plus")).not.toBeNull();
  });
});

describe("the menu on the +'s line", () => {
  const PEOPLE = [{ code: "p1", name: "Maya", role: "participant" as const }];
  const TAGS = [{ id: 9, name: "trust" }];
  const CARDS = [
    { key: "theme|Costs|Sentiment", location: "Costs", label: "frustration", group_name: "Sentiment", codebook_id: "c" },
  ] as unknown as SignalDisplay[];

  function setUp() {
    const editor = makeEditor();
    document.body.append(editor.view.dom);
    editor.view.coordsAtPos = () => ({ top: 100, bottom: 116, left: 50, right: 58 });
    const chosen: string[] = [];
    const view = render(
      <InsertMenu
        editor={editor as unknown as ReactEditor}
        people={PEOPLE}
        tags={TAGS}
        signals={CARDS}
        onSignal={(c) => chosen.push(c.location)}
        editable
      />,
    );
    act(() => addBelow(editor as unknown as ReactEditor, 1));
    const press = (key: string) => {
      const e = new KeyboardEvent("keydown", { key, bubbles: true, cancelable: true });
      act(() => {
        editor.view.dom.dispatchEvent(e);
      });
      return e.defaultPrevented;
    };
    const rows = () => [...view.container.querySelectorAll('[role="option"]')].map((o) => o.textContent);
    const click = (text: string) =>
      act(() => {
        fireEvent.mouseDown([...view.container.querySelectorAll('[role="option"]')].find((o) => o.textContent === text)!);
      });
    const blocks = () => {
      const out: string[] = [];
      editor.state.doc.forEach((n) => out.push(`${n.type.name}:${n.textContent}`));
      return out;
    };
    return { editor, view, press, rows, click, blocks, chosen };
  }

  it("names no row until an arrow is pressed, so Return is a new line, not a heading", async () => {
    await ensureNotebookStrings();
    const { editor, press, blocks } = setUp();
    expect(editor.view.dom.getAttribute("aria-activedescendant")).toBeNull();
    expect(press("Enter")).toBe(true); // the editor's own Return
    expect(blocks()).toEqual(["title:Findings", "paragraph:One", "paragraph:", "paragraph:", "paragraph:Two"]);
    editor.view.dom.remove();
  });

  it("goes from no row to the last with Up, as a menu does", async () => {
    await ensureNotebookStrings();
    const { editor, press, rows } = setUp();
    press("ArrowUp");
    expect(editor.view.dom.getAttribute("aria-activedescendant")).toBe(`bn-nb-insert-${rows().length - 1}`);
    editor.view.dom.remove();
  });

  it("takes a row after an arrow; a heading made so closes the menu", async () => {
    await ensureNotebookStrings();
    const { editor, press, blocks, rows } = setUp();
    press("ArrowDown");
    expect(editor.view.dom.getAttribute("aria-activedescendant")).toBe("bn-nb-insert-0");
    press("Enter");
    expect(blocks()[2]).toBe("heading:");
    expect(insertKey.getState(editor.state)?.trigger).toBeNull();
    expect(rows()).toEqual([]);
    editor.view.dom.remove();
  });

  it("opens People, Tag and Signals as lists with nothing typed, and leaves nothing when closed", async () => {
    await ensureNotebookStrings();
    for (const [row, first] of [["@People", "p1Maya"], ["#Tag", "trust"], ["›Signals", "Costs · frustration"]]) {
      const { editor, press, rows, click, blocks } = setUp();
      click(row);
      expect(rows()[0]).toBe(first);
      expect(blocks()[2]).toBe("paragraph:"); // no "@", "#" or "/" in the text
      press("Escape");
      expect(blocks()[2]).toBe("paragraph:");
      expect(rows()).toEqual([]);
      editor.view.dom.remove();
      cleanup();
    }
  });

  it("shows the commands again when a / is typed after a list was opened from the +", async () => {
    // Review, 6 Dec: Tag › then a typed "/" kept the tags up, and Return put a tag in.
    await ensureNotebookStrings();
    const { editor, rows, click } = setUp();
    click("#Tag");
    expect(rows()[0]).toBe("trust");
    act(() => editor.view.dispatch(editor.state.tr.insertText("/")));
    expect(rows()[0]).toContain("Heading");
    editor.view.dom.remove();
  });

  it("puts a tag chosen from there into the line", async () => {
    await ensureNotebookStrings();
    const { editor, click, blocks } = setUp();
    click("#Tag");
    click("trust");
    expect(editor.state.doc.child(2).firstChild?.type.name).toBe("tag");
    expect(blocks()).toHaveLength(4);
    editor.view.dom.remove();
  });
});
