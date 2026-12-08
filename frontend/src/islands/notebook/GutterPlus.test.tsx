/**
 * The gutter's + (docs/design-notebook.md §9.2): beside the block under the
 * pointer, it starts an empty line below that block with the insert menu open,
 * stays while the pointer crosses the gutter to reach it, and stays away from
 * a page that is only being read.
 */

import { afterEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render } from "@testing-library/react";
import { Editor, Node } from "@tiptap/core";
import type { Editor as ReactEditor } from "@tiptap/react";
import { baseExtensions } from "./schema";
import { InsertMenu, InsertMenuExt, insertKey } from "./insertMenu";
import { GutterPlus, addBelow, lengthPx } from "./GutterPlus";
import { NodeSelection, TextSelection } from "@tiptap/pm/state";
import { BlockSelection, BlockSelectionExt } from "./blockSelection";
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
    // In the gutter, 64 px out (8, the grip's 24, 8, the +'s 24), on the seam
    // below the block: "One" ends at 80 where "Two" starts, so centred on 80.
    expect(parseFloat(plus.style.left)).toBe(200 - 64);
    expect(parseFloat(plus.style.top)).toBe(80 - 12);
    // Where it adds: a line on the seam, the block's width (shown on hover).
    const cue = view.container.querySelector(".bn-nb-plus-cue") as HTMLElement;
    expect([cue.style.top, cue.style.left, cue.style.width]).toEqual(["79px", "200px", "400px"]);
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
    // On the seam: half way across the 10 px gap, at 75.
    expect(parseFloat((view.container.querySelector(".bn-nb-plus") as HTMLElement).style.top)).toBe(75 - 12);
  });

  it("stays while the pointer is on it, though the seam reaches into the next block", () => {
    const editor = makeEditor();
    const view = render(<GutterPlus editor={editor as unknown as ReactEditor} editable />);
    point(300, 50); // "One": its + on the seam at 80, reaching to 92, into "Two"
    const plus = view.container.querySelector(".bn-nb-plus") as HTMLElement;
    act(() => {
      fireEvent.mouseMove(plus, { clientX: 148, clientY: 88 });
    });
    expect(parseFloat((view.container.querySelector(".bn-nb-plus") as HTMLElement).style.top)).toBe(80 - 12);
    point(300, 88); // the same height over the page is "Two"'s: its own +
    expect(parseFloat((view.container.querySelector(".bn-nb-plus") as HTMLElement).style.top)).not.toBe(80 - 12);
  });

  it("stays under a resting pointer through a server change, which would place it at the next seam", () => {
    // Review, 8 Dec 2026: only a move kept it; a change re-placed it from the pointer.
    const editor = makeEditor();
    const view = render(<GutterPlus editor={editor as unknown as ReactEditor} editable />);
    point(300, 50); // "One": its + on the seam at 80, reaching into "Two"
    const plus = view.container.querySelector(".bn-nb-plus") as HTMLElement;
    act(() => {
      fireEvent.mouseMove(plus, { clientX: 148, clientY: 88 });
    });
    const was = document.elementFromPoint;
    document.elementFromPoint = () => plus;
    try {
      act(() => editor.view.dispatch(editor.state.tr.insertText("!", 3).setMeta(FROM_SERVER, true)));
      expect(parseFloat((view.container.querySelector(".bn-nb-plus") as HTMLElement).style.top)).toBe(80 - 12);
    } finally {
      document.elementFromPoint = was;
    }
  });

  it("is drawn below the page's last block, whose seam is off the page itself", () => {
    // Review, 8 Dec 2026: the probe at the seam found no page there.
    const editor = makeEditor();
    const view = render(<GutterPlus editor={editor as unknown as ReactEditor} editable />);
    const dom = editor.view.dom;
    const was = document.elementFromPoint;
    document.elementFromPoint = (_x: number, y: number) => (y < 120 ? dom.children[Math.floor(y / 40)] : document.body);
    try {
      point(300, 100); // "Two", the last block (80–120)
      expect(view.container.querySelector(".bn-nb-plus")).not.toBeNull();
    } finally {
      document.elementFromPoint = was;
    }
  });

  it("follows the page's zoom: the stylesheet's rem, not fixed pixels", () => {
    // Review, 8 Dec 2026: utils/zoom.ts sets the root size; at 125% the + and
    // grip are 30 px and stand 80 px and 10 px out.
    const root = document.documentElement;
    const was = root.style.fontSize;
    root.style.fontSize = "20px";
    try {
      const editor = new Editor({
        extensions: [...baseExtensions(), InsertMenuExt],
        content: { type: "doc", content: [{ type: "title" }, { type: "paragraph", content: [{ type: "text", text: "One" }] }] },
      });
      editors.push(editor);
      const column = document.createElement("div");
      column.className = "center";
      column.getBoundingClientRect = () => rect(0, 0, 1000, 900);
      column.append(editor.view.dom.parentElement ?? editor.view.dom);
      editor.view.dom.getBoundingClientRect = () => rect(200, 0, 600, 80);
      Array.from(editor.view.dom.children).forEach((kid, i) => {
        (kid as HTMLElement).getBoundingClientRect = () => rect(200, 40 * i, 600, 40 * i + 40);
      });
      const view = render(<GutterPlus editor={editor as unknown as ReactEditor} editable />);
      point(300, 50);
      expect(parseFloat((view.container.querySelector(".bn-nb-plus") as HTMLElement).style.left)).toBe(200 - 80);
      expect(parseFloat((view.container.querySelector(".bn-nb-text-grip") as HTMLElement).style.left)).toBe(200 - 40);
    } finally {
      root.style.fontSize = was;
    }
  });

  it("keeps a block's grip when its seam is below the window, and draws no + there", () => {
    // Review, 8 Dec 2026: a block cut by the window could not be picked up.
    const editor = makeEditor();
    const view = render(<GutterPlus editor={editor as unknown as ReactEditor} editable />);
    const was = window.innerHeight;
    Object.defineProperty(window, "innerHeight", { value: 70, configurable: true });
    try {
      point(300, 50); // "One", 40–80: cut by a 70 px window
      expect(view.container.querySelector(".bn-nb-plus")).toBeNull();
      expect(view.container.querySelector(".bn-nb-text-grip")).not.toBeNull();
    } finally {
      Object.defineProperty(window, "innerHeight", { value: was, configurable: true });
    }
  });

  it("follows its block when the page moves under a still pointer, and keeps inside the column", () => {
    const editor = makeEditor();
    const view = render(<GutterPlus editor={editor as unknown as ReactEditor} editable />);
    point(300, 50);
    const one = editor.view.dom.children[1] as HTMLElement;
    one.getBoundingClientRect = () => rect(200, 44, 600, 84); // a clip opened above: no transaction
    point(301, 50);
    // It now overlaps "Two" (80): no gap, so the seam is its own bottom, 84.
    expect(parseFloat((view.container.querySelector(".bn-nb-plus") as HTMLElement).style.top)).toBe(84 - 12);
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
    expect(parseFloat(plus()!.style.top)).toBe(84 - 12);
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

describe("a text block's grip (the lab's grip table, §5; 8 Dec)", () => {
  const Card = Node.create({
    name: "evidence",
    group: "block",
    atom: true,
    selectable: true,
    draggable: true,
    addAttributes: () => ({ blockId: { default: null } }),
    parseHTML: () => [{ tag: "div[data-bn-evidence]" }],
    renderHTML: ({ node }) => ["div", { "data-bn-evidence": node.attrs.blockId }],
  });
  /** Title, "One", card a, "Two", "Three": blocks 0–4, 40 px each from the top. */
  function page() {
    const editor = new Editor({
      extensions: [...baseExtensions(), Card, BlockSelectionExt, InsertMenuExt],
      content: {
        type: "doc",
        content: [
          { type: "title", content: [{ type: "text", text: "Findings" }] },
          { type: "paragraph", content: [{ type: "text", text: "One" }] },
          { type: "evidence", attrs: { blockId: "a" } },
          { type: "paragraph", content: [{ type: "text", text: "Two" }] },
          { type: "paragraph", content: [{ type: "text", text: "Three" }] },
        ],
      },
    });
    editors.push(editor);
    const column = document.createElement("div");
    column.className = "center";
    column.getBoundingClientRect = () => rect(0, 0, 1000, 900);
    column.append(editor.view.dom.parentElement ?? editor.view.dom);
    const dom = editor.view.dom;
    dom.getBoundingClientRect = () => rect(200, 0, 600, 40 * dom.children.length);
    const lay = () =>
      Array.from(dom.children).forEach((kid, i) => {
        (kid as HTMLElement).getBoundingClientRect = () => rect(200, 40 * i, 600, 40 * i + 40);
      });
    lay();
    return { editor, lay };
  }
  const order = (editor: Editor) => {
    const out: string[] = [];
    editor.state.doc.forEach((n) => out.push(n.type.name === "evidence" ? `[${n.attrs.blockId}]` : n.textContent));
    return out.join(" ");
  };
  const grip = (c: HTMLElement) => c.querySelector(".bn-nb-text-grip") as HTMLElement | null;

  it("reads the theme's space in pixels, rem and all", () => {
    const root = parseFloat(getComputedStyle(document.documentElement).fontSize) || 16;
    expect(lengthPx("1.5rem")).toBe(1.5 * root);
    expect(lengthPx(" 24px")).toBe(24);
    expect(lengthPx("")).toBeNull();
  });

  it("sits beside a text block, where a card's grip sits, and never beside a card", () => {
    const { editor } = page();
    const view = render(<GutterPlus editor={editor as unknown as ReactEditor} editable />);
    point(300, 50); // "One"
    const g = grip(view.container)!;
    expect(g).not.toBeNull();
    expect(g.getAttribute("aria-hidden")).toBe("true");
    // 8 px off the page, 24 px wide, as deep as the block (owner, 8 Dec 2026).
    expect(parseFloat(g.style.left)).toBe(200 - 8 - 24);
    expect([parseFloat(g.style.top), parseFloat(g.style.height)]).toEqual([40, 40]);
    point(300, 90); // card a: its own grip, none from the gutter
    expect(grip(view.container)).toBeNull();
    expect(view.container.querySelector(".bn-nb-plus")).not.toBeNull();
  });

  it("a click picks the block; with the pick key it joins the picked blocks, gaps and all", () => {
    const { editor } = page();
    const view = render(<GutterPlus editor={editor as unknown as ReactEditor} editable />);
    point(300, 50);
    act(() => fireEvent.click(grip(view.container)!));
    expect(editor.state.selection).toBeInstanceOf(BlockSelection);
    expect((editor.state.selection as BlockSelection).blocks).toEqual([1]);
    point(300, 170); // "Three"
    act(() => fireEvent.click(grip(view.container)!, { ctrlKey: true })); // jsdom is not a Mac
    expect((editor.state.selection as BlockSelection).blocks).toEqual([1, 4]);
    // A plain click picks it alone again.
    act(() => fireEvent.click(grip(view.container)!));
    expect((editor.state.selection as BlockSelection).blocks).toEqual([4]);
  });

  it("Shift-click extends the selection to the block, as Shift-↓ would (owner, 8 Dec 2026)", () => {
    const { editor } = page();
    const view = render(<GutterPlus editor={editor as unknown as ReactEditor} editable />);
    point(300, 50); // "One"
    act(() => fireEvent.click(grip(view.container)!));
    point(300, 170); // "Three"
    act(() => fireEvent.click(grip(view.container)!, { shiftKey: true }));
    expect((editor.state.selection as BlockSelection).blocks).toEqual([1, 2, 3, 4]);
  });

  it("a drag carries the picked blocks it is one of, and the drop on the page gathers them there", () => {
    const { editor } = page();
    const view = render(<GutterPlus editor={editor as unknown as ReactEditor} editable />);
    editor.view.dispatch(editor.state.tr.setSelection(new BlockSelection(editor.state.doc, 1, 1, [1, 4])));
    point(300, 170); // "Three", picked
    const data: Record<string, string> = {};
    const dt = {
      setData: (k: string, v: string) => (data[k] = v),
      getData: (k: string) => data[k] ?? "",
      clearData: vi.fn(),
      setDragImage: vi.fn(),
      types: [],
      files: [],
      effectAllowed: "",
      dropEffect: "",
    };
    act(() => fireEvent.dragStart(grip(view.container)!, { dataTransfer: dt }));
    // The words of what is carried, not of whatever lies between (TipTap's
    // own clipboard text reads the selection's whole span).
    expect(data["text/plain"]).toBe("One\n\nThree");
    expect(dt.effectAllowed).toBe("copyMove");
    // Dropped at the page's end: both go, so the pick moved, not the grip's block alone.
    editor.view.posAtCoords = () => ({ pos: 1, inside: -1, affinity: 0 as const });
    const drop = new MouseEvent("drop", { bubbles: true, cancelable: true, clientX: 300, clientY: 999 });
    Object.defineProperty(drop, "dataTransfer", { value: dt });
    act(() => {
      editor.view.dom.dispatchEvent(drop);
    });
    expect(order(editor)).toBe("Findings [a] Two One Three");
    expect(editor.state.selection).not.toBeInstanceOf(NodeSelection);
  });

  it("is dropped in the gutter as on the page, so a straight drag down never has to veer", () => {
    const { editor } = page();
    const view = render(<GutterPlus editor={editor as unknown as ReactEditor} editable />);
    point(300, 50); // "One"
    const dt = { setData: vi.fn(), getData: () => "", clearData: vi.fn(), setDragImage: vi.fn(), types: [], files: [], effectAllowed: "", dropEffect: "" };
    act(() => fireEvent.dragStart(grip(view.container)!, { dataTransfer: dt }));
    // In the gutter, beside "Three", off the page itself.
    const over = new MouseEvent("dragover", { bubbles: true, cancelable: true, clientX: 180, clientY: 165 });
    Object.defineProperty(over, "dataTransfer", { value: dt });
    act(() => {
      document.body.dispatchEvent(over);
    });
    expect(over.defaultPrevented).toBe(true); // a drop is taken here
    const drop = new MouseEvent("drop", { bubbles: true, cancelable: true, clientX: 180, clientY: 165 });
    Object.defineProperty(drop, "dataTransfer", { value: dt });
    act(() => {
      document.body.dispatchEvent(drop);
    });
    // The top half of "Three": it lands just above it.
    expect(order(editor)).toBe("Findings [a] Two One Three");
  });

  it("takes a drop only in the strip the grips are drawn in, by the page's rules", () => {
    const { editor } = page();
    const view = render(<GutterPlus editor={editor as unknown as ReactEditor} editable />);
    point(300, 50); // "One"
    const dt = { setData: vi.fn(), getData: () => "", clearData: vi.fn(), setDragImage: vi.fn(), types: [] as string[], files: [], effectAllowed: "", dropEffect: "" };
    act(() => fireEvent.dragStart(grip(view.container)!, { dataTransfer: dt }));
    const over = (x: number, init: MouseEventInit = {}) => {
      const e = new MouseEvent("dragover", { bubbles: true, cancelable: true, clientX: x, clientY: 165, ...init });
      Object.defineProperty(e, "dataTransfer", { value: dt });
      act(() => {
        document.body.dispatchEvent(e);
      });
      return e.defaultPrevented;
    };
    const line = () => editor.view.dom.querySelector(".bn-nb-drop-line");
    expect(over(180)).toBe(true);
    expect(line()).not.toBeNull();
    // Out past the gutter: no drop, and the line goes (it would promise one).
    expect(over(20)).toBe(false);
    expect(line()).toBeNull();
    // Beside the page on the other side is not where the grips are.
    expect(over(640)).toBe(false);
    // A copy-drag of writing is the page's alone (jsdom is not a Mac: Ctrl).
    expect(over(180, { ctrlKey: true })).toBe(false);
    // Files from the Finder are never this drag's.
    dt.types = ["Files"];
    const drop = new MouseEvent("drop", { bubbles: true, cancelable: true, clientX: 180, clientY: 165 });
    Object.defineProperty(drop, "dataTransfer", { value: dt });
    act(() => {
      document.body.dispatchEvent(drop);
    });
    expect(drop.defaultPrevented).toBe(false);
    expect(order(editor)).toBe("Findings One [a] Two Three");
  });

  it("in the gutter as on the page, a page only reading takes no drop, even once editable again", () => {
    const { editor } = page();
    const view = render(<GutterPlus editor={editor as unknown as ReactEditor} editable />);
    point(300, 50);
    const dt = { setData: vi.fn(), getData: () => "", clearData: vi.fn(), setDragImage: vi.fn(), types: [], files: [], effectAllowed: "", dropEffect: "" };
    act(() => fireEvent.dragStart(grip(view.container)!, { dataTransfer: dt }));
    act(() => editor.setEditable(false));
    const over = new MouseEvent("dragover", { bubbles: true, cancelable: true, clientX: 180, clientY: 165 });
    Object.defineProperty(over, "dataTransfer", { value: dt });
    act(() => {
      document.body.dispatchEvent(over);
    });
    expect(over.defaultPrevented).toBe(false);
    act(() => editor.setEditable(true));
    const drop = new MouseEvent("drop", { bubbles: true, cancelable: true, clientX: 180, clientY: 165 });
    Object.defineProperty(drop, "dataTransfer", { value: dt });
    act(() => {
      document.body.dispatchEvent(drop);
    });
    expect(order(editor)).toBe("Findings One [a] Two Three");
  });
});

describe("the drag's look: the grip lab's Sortable, as the owner set it (8 Dec 2026)", () => {
  /** Title, heading "Part", "One", "Two", heading "Next", "Three": 40 px rows. */
  function page() {
    const editor = new Editor({
      extensions: [...baseExtensions(), BlockSelectionExt, InsertMenuExt],
      content: {
        type: "doc",
        content: [
          { type: "title", content: [{ type: "text", text: "Findings" }] },
          { type: "heading", attrs: { level: 2 }, content: [{ type: "text", text: "Part" }] },
          { type: "paragraph", content: [{ type: "text", text: "One" }] },
          { type: "paragraph", content: [{ type: "text", text: "Two" }] },
          { type: "heading", attrs: { level: 2 }, content: [{ type: "text", text: "Next" }] },
          { type: "paragraph", content: [{ type: "text", text: "Three" }] },
        ],
      },
    });
    editors.push(editor);
    const column = document.createElement("div");
    column.className = "center";
    column.getBoundingClientRect = () => rect(0, 0, 1000, 900);
    column.append(editor.view.dom.parentElement ?? editor.view.dom);
    const dom = editor.view.dom;
    dom.getBoundingClientRect = () => rect(200, 0, 600, 40 * dom.children.length);
    /** Lay the rows out, `shift` px further down from row `from` on. */
    const lay = (from = 99, shift = 0) =>
      Array.from(dom.children).forEach((kid, i) => {
        const dy = i >= from ? shift : 0;
        (kid as HTMLElement).getBoundingClientRect = () => rect(200, 40 * i + dy, 600, 40 * i + 40 + dy);
      });
    lay();
    return { editor, lay };
  }
  const order = (editor: Editor) => {
    const out: string[] = [];
    editor.state.doc.forEach((n) => out.push(n.textContent));
    return out.join(" ");
  };
  const grip = (c: HTMLElement) => c.querySelector(".bn-nb-text-grip") as HTMLElement;
  const transfer = () => ({
    setData: vi.fn(),
    getData: () => "",
    clearData: vi.fn(),
    setDragImage: vi.fn(),
    types: [] as string[],
    files: [],
    effectAllowed: "",
    dropEffect: "",
  });
  const at = (type: string, target: EventTarget, dt: ReturnType<typeof transfer>, y: number, x = 300) => {
    const e = new MouseEvent(type, { bubbles: true, cancelable: true, clientX: x, clientY: y });
    Object.defineProperty(e, "dataTransfer", { value: dt });
    act(() => {
      target.dispatchEvent(e);
    });
    return e;
  };
  /** The browser has the drag: the look's deferred step runs. */
  const settle = () => act(async () => new Promise((r) => setTimeout(r, 0)));
  /** Web Animations, which jsdom lacks: what each block was sent to. */
  function animations() {
    const sent = new Map<Element, string>();
    const animate = vi.fn(function (this: Element, frames: Keyframe[]) {
      sent.set(this, String(frames[frames.length - 1].transform));
      return { cancel: vi.fn(), finish: vi.fn() } as unknown as Animation;
    });
    Object.defineProperty(Element.prototype, "animate", { value: animate, configurable: true });
    return { sent, restore: () => delete (Element.prototype as { animate?: unknown }).animate };
  }

  it("a heading's grip carries its section and says so; picked first, the heading moves alone", async () => {
    await ensureNotebookStrings();
    const { editor, lay } = page();
    const view = render(<GutterPlus editor={editor as unknown as ReactEditor} editable />);
    point(300, 50); // "Part"
    expect(grip(view.container).title).toBe(
      "Drag to move with its section. Click to select, then drag to move the heading alone.",
    );
    let dt = transfer();
    act(() => fireEvent.dragStart(grip(view.container), { dataTransfer: dt }));
    editor.view.posAtCoords = () => ({ pos: 1, inside: -1, affinity: 0 as const });
    at("drop", editor.view.dom, dt, 999);
    act(() => fireEvent.dragEnd(grip(view.container)));
    expect(order(editor)).toBe("Findings Next Three Part One Two");
    lay();
    // Picked first (a click on its grip), the heading moves alone.
    point(300, 130); // "Part", now the fourth block
    act(() => fireEvent.click(grip(view.container)));
    // Picked, its tooltip says it moves alone (review, 8 Dec 2026).
    expect(grip(view.container).title).toBe("Drag to move. Click to select.");
    dt = transfer();
    act(() => fireEvent.dragStart(grip(view.container), { dataTransfer: dt }));
    at("drop", editor.view.dom, dt, 50); // the top half of "Next" (40–80)
    act(() => fireEvent.dragEnd(grip(view.container)));
    expect(order(editor)).toBe("Findings Part Next Three One Two");
    lay();
    point(300, 210); // "One": no section, and the plain tooltip
    expect(grip(view.container).title).toBe("Drag to move. Click to select.");
  });

  it("the picture is a lifted card for one block, and a stack with a count for blocks picked apart", () => {
    const { editor } = page();
    const view = render(<GutterPlus editor={editor as unknown as ReactEditor} editable />);
    point(300, 90); // "One"
    let dt = transfer();
    act(() => fireEvent.dragStart(grip(view.container), { dataTransfer: dt }));
    let picture = dt.setDragImage.mock.calls[0][0] as HTMLElement;
    const card = picture.querySelector(".bn-nb-ghost-card") as HTMLElement;
    expect(card.style.opacity).toBe("0.86");
    expect(card.textContent).toBe("One");
    expect(picture.querySelector(".bn-nb-ghost-count")).toBeNull();
    act(() => window.dispatchEvent(new Event("dragend")));
    // "One" and "Three", picked apart: a stack of their first lines, counted.
    editor.view.dispatch(editor.state.tr.setSelection(new BlockSelection(editor.state.doc, 2, 2, [2, 5])));
    point(300, 90);
    dt = transfer();
    act(() => fireEvent.dragStart(grip(view.container), { dataTransfer: dt }));
    picture = dt.setDragImage.mock.calls[0][0] as HTMLElement;
    const rows = [...picture.querySelectorAll(".bn-nb-ghost-row-text")].map((r) => r.textContent);
    expect(rows).toEqual(["One", "Three"]);
    expect(picture.querySelector(".bn-nb-ghost-count")?.textContent).toBe("2");
  });

  it("closes up where it was, makes room under the pointer, and lands by the page as measured", async () => {
    const { sent, restore } = animations();
    try {
      const { editor, lay } = page();
      const view = render(<GutterPlus editor={editor as unknown as ReactEditor} editable />);
      point(300, 90); // "One"
      const dt = transfer();
      act(() => fireEvent.dragStart(grip(view.container), { dataTransfer: dt }));
      await settle();
      const kids = () => Array.from(editor.view.dom.children);
      expect(kids()[2].classList.contains("bn-nb-carried")).toBe(true);
      // Below the middle of "Next" (180): the gap before "Three", whose head
      // shows, so all the room opens: One's 40 px.
      at("dragover", editor.view.dom, dt, 185);
      expect(sent.get(kids()[5])).toBe("translateY(40px)");
      expect(sent.get(kids()[4])).toBeUndefined();
      expect(editor.view.dom.querySelector(".bn-nb-drop-line")).toBeNull(); // the room, not the line
      // The room moved "Three" down under the pointer; the targets stay where
      // they were measured, so 225 is past Three's middle (220): the page's end.
      lay(5, 40);
      editor.view.posAtCoords = () => ({ pos: 1, inside: -1, affinity: 0 as const });
      at("drop", editor.view.dom, dt, 225);
      expect(order(editor)).toBe("Findings Part Two Next Three One");
      expect(editor.view.dom.querySelector(".bn-nb-carried")).toBeNull();
      expect(editor.view.dom.style.minBlockSize).toBe("");
    } finally {
      restore();
    }
  });

  it("a page changed mid-drag closes the room, and the line, measured live, takes over", async () => {
    // Review, 8 Dec 2026: the room went on from measurements of a page that was no more.
    const { sent, restore } = animations();
    try {
      const { editor } = page();
      const view = render(<GutterPlus editor={editor as unknown as ReactEditor} editable />);
      point(300, 90); // "One"
      const dt = transfer();
      act(() => fireEvent.dragStart(grip(view.container), { dataTransfer: dt }));
      await settle();
      at("dragover", editor.view.dom, dt, 185);
      const three = Array.from(editor.view.dom.children)[5];
      expect(sent.get(three)).toBe("translateY(40px)");
      // The server's word arrives in "Two".
      act(() => editor.view.dispatch(editor.state.tr.insertText("!", 16).setMeta(FROM_SERVER, true)));
      at("dragover", editor.view.dom, dt, 185);
      expect(sent.get(three)).toBe("translateY(0px)");
      expect(editor.view.dom.querySelector(".bn-nb-drop-line")).not.toBeNull();
    } finally {
      restore();
    }
  });

  it("a copy (Ctrl off the Mac) leaves the blocks where they are, with the line; back to a move, they close up", async () => {
    // Review, 8 Dec 2026: a copy-drag closed up its source, as if it moved.
    const { editor } = page();
    const view = render(<GutterPlus editor={editor as unknown as ReactEditor} editable />);
    point(300, 90); // "One"
    const dt = transfer();
    act(() => fireEvent.dragStart(grip(view.container), { dataTransfer: dt }));
    await settle();
    const copyOver = new MouseEvent("dragover", { bubbles: true, cancelable: true, clientX: 300, clientY: 185, ctrlKey: true });
    Object.defineProperty(copyOver, "dataTransfer", { value: dt });
    act(() => {
      editor.view.dom.dispatchEvent(copyOver);
    });
    expect(editor.view.dom.querySelector(".bn-nb-carried")).toBeNull();
    expect(editor.view.dom.querySelector(".bn-nb-drop-line")).not.toBeNull();
    at("dragover", editor.view.dom, dt, 185);
    expect(editor.view.dom.querySelector(".bn-nb-carried")).not.toBeNull();
    act(() => window.dispatchEvent(new Event("dragend")));
  });

  it("let go anywhere else, everything is put back", async () => {
    const { editor } = page();
    const view = render(<GutterPlus editor={editor as unknown as ReactEditor} editable />);
    point(300, 90);
    const dt = transfer();
    act(() => fireEvent.dragStart(grip(view.container), { dataTransfer: dt }));
    await settle();
    expect(editor.view.dom.querySelector(".bn-nb-carried")).not.toBeNull();
    expect(editor.view.dom.style.minBlockSize).not.toBe("");
    act(() => window.dispatchEvent(new Event("dragend")));
    expect(editor.view.dom.querySelector(".bn-nb-carried")).toBeNull();
    expect(editor.view.dom.style.minBlockSize).toBe("");
    expect(order(editor)).toBe("Findings Part One Two Next Three");
  });
});
