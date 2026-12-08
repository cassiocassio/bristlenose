/**
 * Blocks selected and moved together (docs/design-notebook.md §9.4; owner,
 * 4 Dec 2026). What a researcher would notice: Shift-↓ that does nothing on a
 * quote, a selection that swallows the title, two selected quotes of which a
 * drag moves only one, a move that loses a quote, or an undo that can't put
 * the page back.
 */

import { afterEach, describe, expect, it, vi } from "vitest";
import { Editor, Node } from "@tiptap/core";
import { UndoRedo } from "@tiptap/extensions";
import { NodeSelection, Selection, TextSelection } from "@tiptap/pm/state";
import { Fragment, Slice } from "@tiptap/pm/model";
import { baseExtensions } from "./schema";
import { EvidenceGuard, FROM_SERVER } from "./evidence";
import {
  BlockSelection,
  BlockSelectionExt,
  blockStart,
  carriedFrom,
  isCarrying,
  moveBlockBy,
  moveBlocks,
  armPaste,
  holdMenuPlaces,
  holdPaste,
  menuClickedBlock,
  menuTarget,
  movePicked,
  pasteAfterBlocks,
} from "./blockSelection";
import { _resetPlatformCache } from "../../utils/platform";

const PlainEvidence = Node.create({
  name: "evidence",
  group: "block",
  atom: true,
  selectable: true,
  draggable: true,
  addAttributes: () => ({ blockId: { default: null } }),
  parseHTML: () => [{ tag: "div[data-bn-evidence]" }],
  renderHTML: ({ node }) => ["div", { "data-bn-evidence": node.attrs.blockId }],
});

const para = (text: string) => ({ type: "paragraph", content: [{ type: "text", text }] });
const card = (id: string) => ({ type: "evidence", attrs: { blockId: id } });

let editors: Editor[] = [];
afterEach(() => {
  editors.forEach((e) => e.destroy());
  editors = [];
});

/** Title, "Lead", card a, card b, "Middle", card c, "End": blocks 0–6. */
const PAGE = [para("Lead"), card("a"), card("b"), para("Middle"), card("c"), para("End")];

function makeEditor(blocks: object[] = PAGE) {
  const onRefused = vi.fn();
  const onMoveRefused = vi.fn();
  const editor = new Editor({
    extensions: [
      ...baseExtensions(),
      PlainEvidence,
      EvidenceGuard.configure({ onRefused }),
      BlockSelectionExt.configure({ onMoveRefused }),
      UndoRedo,
    ],
    content: {
      type: "doc",
      content: [{ type: "title", content: [{ type: "text", text: "Findings" }] }, ...blocks],
    },
  });
  editors.push(editor);
  return { editor, onRefused, onMoveRefused };
}

/** The page in block order: text by its words, cards by their id. */
function order(editor: Editor): string {
  const out: string[] = [];
  editor.state.doc.forEach((n) => out.push(n.type.name === "evidence" ? `[${n.attrs.blockId}]` : n.textContent));
  return out.join(" ");
}

/** What is selected, as block indices: "2-3", or "node 2", or "text". */
function selected(editor: Editor): string {
  const s = editor.state.selection;
  if (s instanceof BlockSelection) return `${s.anchorBlock}-${s.headBlock}`;
  if (s instanceof NodeSelection) return `node ${s.$from.index(0)}`;
  return "text";
}

function press(editor: Editor, key: string, opts: KeyboardEventInit = {}) {
  editor.view.dom.dispatchEvent(new KeyboardEvent("keydown", { key, bubbles: true, cancelable: true, ...opts }));
}
const shiftDown = (e: Editor) => press(e, "ArrowDown", { shiftKey: true });
const shiftUp = (e: Editor) => press(e, "ArrowUp", { shiftKey: true });

function selectCard(editor: Editor, index: number) {
  editor.view.dispatch(editor.state.tr.setSelection(NodeSelection.create(editor.state.doc, blockStart(editor.state.doc, index))));
}

describe("a selection wears the block frame (theme/molecules/block-frame.css)", () => {
  const frames = (editor: Editor) => {
    const layer = editor.view.dom.parentElement?.querySelector(":scope > .bn-block-frame-layer");
    return [...(layer?.children ?? [])].map((f) =>
      `${f.hasAttribute("data-joined-start") ? "=" : "("}${f.hasAttribute("data-joined-end") ? "=" : ")"}`,
    );
  };

  it("draws one frame per selected block, joined between neighbours, and none once it ends", () => {
    const { editor } = makeEditor();
    expect(editor.view.dom.parentElement).not.toBeNull();
    selectCard(editor, 2);
    expect(frames(editor)).toEqual(["()"]); // a card picked alone
    shiftDown(editor);
    shiftDown(editor);
    // A run of three: the middle one meets both neighbours (four square corners).
    expect(frames(editor)).toEqual(["(=", "==", "=)"]);
    editor.commands.setTextSelection(2);
    expect(frames(editor)).toEqual([]);
  });

  it("takes its frames away with the editor", () => {
    const { editor } = makeEditor();
    const host = editor.view.dom.parentElement!;
    selectCard(editor, 2);
    editor.destroy();
    editors = editors.filter((e) => e !== editor);
    expect(host.querySelector(".bn-block-frame")).toBeNull();
  });
});

describe("Shift-↑ and Shift-↓ extend a selection of blocks", () => {
  it("start from a selected card, grow a block at a time, and shrink back to the card", () => {
    const { editor } = makeEditor();
    selectCard(editor, 2);
    shiftDown(editor);
    expect(selected(editor)).toBe("2-3");
    shiftDown(editor);
    expect(selected(editor)).toBe("2-4");
    shiftUp(editor);
    shiftUp(editor);
    // Back at the anchor: the card alone, selected as a card is anywhere else.
    expect(selected(editor)).toBe("node 2");
    shiftUp(editor);
    expect(selected(editor)).toBe("2-1"); // past the anchor, the other way
  });

  it("never take in the title, and hold at the page's ends", () => {
    const { editor } = makeEditor();
    selectCard(editor, 2);
    shiftUp(editor);
    shiftUp(editor);
    expect(selected(editor)).toBe("2-1");
    shiftDown(editor);
    shiftDown(editor);
    shiftDown(editor);
    shiftDown(editor);
    shiftDown(editor);
    shiftDown(editor);
    expect(selected(editor)).toBe("2-6");
  });

  it("from text, are the browser's until the next block is a card; there the selection becomes blocks", () => {
    const { editor } = makeEditor();
    // jsdom draws no lines: say the caret is on the paragraph's edge line.
    editor.view.endOfTextblock = () => true;
    const endOf = (index: number) => blockStart(editor.state.doc, index) + editor.state.doc.child(index).nodeSize - 1;
    editor.view.dispatch(editor.state.tr.setSelection(TextSelection.create(editor.state.doc, endOf(1))));
    shiftDown(editor);
    expect(selected(editor)).toBe("1-2"); // "Lead" and the card under it
    // The start of "Middle", going up into card b.
    editor.view.dispatch(editor.state.tr.setSelection(TextSelection.create(editor.state.doc, endOf(4) - 6)));
    shiftUp(editor);
    expect(selected(editor)).toBe("4-3");
    editor.view.dispatch(editor.state.tr.setSelection(TextSelection.create(editor.state.doc, 2)));
    shiftDown(editor); // in the title: never a block selection
    expect(selected(editor)).toBe("text");
  });

  it("leave text to text: before a paragraph, the browser extends the text selection", () => {
    const { editor } = makeEditor([para("One"), para("Two"), card("a")]);
    editor.view.endOfTextblock = () => true;
    const end = 1 + "Findings".length + 2 + "One".length; // the end of "One"
    editor.view.dispatch(editor.state.tr.setSelection(TextSelection.create(editor.state.doc, end)));
    const key = new KeyboardEvent("keydown", { key: "ArrowDown", shiftKey: true, bubbles: true, cancelable: true });
    editor.view.dom.dispatchEvent(key);
    expect(key.defaultPrevented).toBe(false);
    expect(selected(editor)).toBe("text");
  });

  it("is never typed over; Delete removes the blocks, quotes and all", () => {
    const { editor, onRefused } = makeEditor();
    selectCard(editor, 2);
    shiftDown(editor);
    shiftDown(editor);
    // Dictation and input methods arrive as text input: refused too.
    let typed = false;
    editor.view.someProp("handleTextInput", (f) => (typed = !!f(editor.view, 0, 0, "x", () => editor.state.tr)));
    expect(typed).toBe(true);
    // A spelling fix replaces one word inside a picked block: it goes through
    // (review, 8 Dec 2026), but a block's whole text replaced is refused.
    const lead = 1 + "Findings".length + 2; // inside "Lead"
    let refused = true;
    editor.view.someProp("handleTextInput", (f) => (refused = !!f(editor.view, lead + 1, lead + 3, "ea", () => editor.state.tr)));
    expect(refused).toBe(false);
    editor.view.someProp("handleTextInput", (f) => (refused = !!f(editor.view, lead, lead + 4, "x", () => editor.state.tr)));
    expect(refused).toBe(true);
    // A letter is taken before the browser can type it over the blocks.
    const x = new KeyboardEvent("keydown", { key: "x", bubbles: true, cancelable: true });
    editor.view.dom.dispatchEvent(x);
    expect(x.defaultPrevented).toBe(true);
    expect(order(editor)).toBe("Findings Lead [a] [b] Middle [c] End");
    press(editor, "Delete");
    expect(order(editor)).toBe("Findings Lead [c] End");
    expect(onRefused).not.toHaveBeenCalled();
  });
});

describe("a drag of text that spans a quote", () => {
  it("moves the quote with the text, never leaving it behind or dropping it", () => {
    const { editor } = makeEditor([para("Lead"), card("a"), para("Tail"), para("Far")]);
    const view = editor.view;
    const doc = editor.state.doc;
    // From inside "Lead" to inside "Tail", across quote a.
    const from = blockStart(doc, 1) + 3;
    const to = blockStart(doc, 3) + 3;
    view.dispatch(editor.state.tr.setSelection(TextSelection.create(doc, from, to)));
    const transfer = { setData: vi.fn(), getData: () => "", clearData: vi.fn(), types: [], files: [], effectAllowed: "", dropEffect: "" };
    const ev = (type: string) => {
      const e = new MouseEvent(type, { bubbles: true, cancelable: true, clientX: 5, clientY: 5 });
      Object.defineProperty(e, "dataTransfer", { value: transfer });
      return e;
    };
    view.posAtCoords = () => ({ pos: from + 1, inside: -1, affinity: 0 as const }); // the press is in the selection
    view.dom.dispatchEvent(ev("dragstart"));
    expect(view.dragging).toBeTruthy();
    const target = blockStart(editor.state.doc, 4) + 2; // inside "Far"
    view.posAtCoords = () => ({ pos: target, inside: -1, affinity: 0 as const });
    view.dom.dispatchEvent(ev("drop"));
    expect(order(editor).match(/\[a\]/g)).toEqual(["[a]"]);
    // "ad", quote a and "Ta" land inside "Far"; what was around them joins up.
    expect(order(editor)).toBe("Findings Leil Fad [a] Taar");
  });
});

describe("a selection of blocks moves together", () => {
  it("lands in its order at the gap, stays selected, and moving it onto itself is nothing", () => {
    const { editor } = makeEditor();
    expect(moveBlocks(editor.state, 2, 3, 3)).toBeNull();
    expect(moveBlocks(editor.state, 2, 3, 4)).toBeNull();
    editor.view.dispatch(moveBlocks(editor.state, 2, 3, 6)!);
    expect(order(editor)).toBe("Findings Lead Middle [c] [a] [b] End");
    expect(selected(editor)).toBe("4-5");
    editor.view.dispatch(moveBlocks(editor.state, 4, 5, 1)!);
    expect(order(editor)).toBe("Findings [a] [b] Lead Middle [c] End");
    expect(selected(editor)).toBe("1-2");
  });

  it("is put back, selection and all, by one undo", () => {
    const { editor } = makeEditor();
    editor.view.dispatch(editor.state.tr.setSelection(new BlockSelection(editor.state.doc, 2, 3)));
    editor.view.dispatch(moveBlocks(editor.state, 2, 3, 7)!);
    expect(order(editor)).toBe("Findings Lead Middle [c] End [a] [b]");
    editor.commands.undo();
    expect(order(editor)).toBe("Findings Lead [a] [b] Middle [c] End");
    expect(selected(editor)).toBe("2-3");
  });

  it("keeps the same blocks selected through an edit before them, and through JSON", () => {
    const { editor } = makeEditor();
    editor.view.dispatch(editor.state.tr.setSelection(new BlockSelection(editor.state.doc, 3, 2)));
    editor.view.dispatch(editor.state.tr.insertText(" more", 1 + "Findings".length));
    expect(selected(editor)).toBe("3-2");
    const json = editor.state.selection.toJSON();
    expect(selected({ state: { selection: Selection.fromJSON(editor.state.doc, json) } } as Editor)).toBe("3-2");
  });
});

describe("a drag of blocks", () => {
  const transfer = () => ({ setData: vi.fn(), getData: () => "", clearData: vi.fn(), types: [], files: [], effectAllowed: "", dropEffect: "" });
  const ev = (type: string, dt: object, y = 5) => {
    const e = new MouseEvent(type, { bubbles: true, cancelable: true, clientX: 5, clientY: y });
    Object.defineProperty(e, "dataTransfer", { value: dt });
    return e;
  };
  const cardDom = (editor: Editor, index: number) => {
    // jsdom lays nothing out: the pointer is over this card, as a browser says.
    const at = blockStart(editor.state.doc, index);
    editor.view.posAtCoords = () => ({ pos: at, inside: at, affinity: 0 as const });
    return editor.view.nodeDOM(at) as HTMLElement;
  };

  it("carries the selection from a grip in it, and only its own card from a grip outside", () => {
    const { editor } = makeEditor();
    editor.view.dispatch(editor.state.tr.setSelection(new BlockSelection(editor.state.doc, 2, 3)));
    const c = cardDom(editor, 5);
    c.setAttribute("draggable", "true"); // as ProseMirror sets it for the press
    expect(carriedFrom(editor.view, cardDom(editor, 3))).toEqual([2, 3]);
    expect(carriedFrom(editor.view, c)).toEqual([5]);
  });

  it("ends when a drag is lost (its card taken away mid-drag): the next key, press or paste", () => {
    const { editor } = makeEditor();
    editor.view.dispatch(editor.state.tr.setSelection(new BlockSelection(editor.state.doc, 2, 3)));
    cardDom(editor, 2).dispatchEvent(ev("dragstart", transfer()));
    expect(isCarrying()).toBe(true);
    window.dispatchEvent(new KeyboardEvent("keydown", { key: "v", metaKey: true }));
    expect(isCarrying()).toBe(false);
    // ProseMirror's own record of the drag can outlive it; a paste of a quote the
    // page holds is still taken out, never a second card.
    expect(editor.view.dragging).toBeTruthy();
    const held = new Slice(Fragment.from(editor.state.doc.child(2)), 0, 0);
    let pasted = held;
    editor.view.someProp("transformPasted", (f) => {
      pasted = f(pasted, editor.view, false);
    });
    expect(pasted.content.childCount).toBe(0);
    cardDom(editor, 2).dispatchEvent(ev("dragstart", transfer()));
    window.dispatchEvent(new MouseEvent("mousedown"));
    expect(isCarrying()).toBe(false);
  });

  // The page changing under a drag (docs/design-notebook-margin-states.md, F2):
  // it used to move nothing, silently, whatever the change was.
  const dropAtEnd = (editor: Editor, dt: object) => {
    editor.view.posAtCoords = () => ({ pos: 1, inside: -1, affinity: 0 as const });
    editor.view.dom.dispatchEvent(ev("drop", dt, 99999));
  };

  it("moves what it carries when the page changed elsewhere under it", () => {
    const { editor, onMoveRefused } = makeEditor();
    editor.view.dispatch(editor.state.tr.setSelection(new BlockSelection(editor.state.doc, 2, 3)));
    const dt = transfer();
    cardDom(editor, 2).dispatchEvent(ev("dragstart", dt));
    editor.view.dispatch(editor.state.tr.insertText("!", blockStart(editor.state.doc, 6) + 1));
    dropAtEnd(editor, dt);
    expect(order(editor)).toBe("Findings Lead Middle [c] !End [a] [b]");
    expect(selected(editor)).toBe("5-6");
    expect(onMoveRefused).not.toHaveBeenCalled();
    expect(isCarrying()).toBe(false);
  });

  it("moves what it carries from where it has got to, after the server put a block before it", () => {
    const { editor } = makeEditor();
    editor.view.dispatch(editor.state.tr.setSelection(new BlockSelection(editor.state.doc, 2, 3)));
    const dt = transfer();
    cardDom(editor, 2).dispatchEvent(ev("dragstart", dt));
    const added = editor.schema.nodes.paragraph.create(null, editor.schema.text("New"));
    editor.view.dispatch(editor.state.tr.insert(blockStart(editor.state.doc, 1), added).setMeta(FROM_SERVER, true));
    dropAtEnd(editor, dt);
    expect(order(editor)).toBe("Findings New Lead Middle [c] End [a] [b]");
  });

  it("with gaps: carries every picked block, says them all to the drag, and gathers them where they are now", () => {
    const { editor } = makeEditor();
    editor.view.dispatch(editor.state.tr.setSelection(new BlockSelection(editor.state.doc, 2, 2, [2, 5])));
    const dt = transfer();
    cardDom(editor, 5).dispatchEvent(ev("dragstart", dt));
    // The drag says both cards, not only the first run (ProseMirror's own would).
    expect(dt.clearData).toHaveBeenCalled();
    const html = dt.setData.mock.calls.find((c: string[]) => c[0] === "text/html")?.[1] as string;
    expect(html.match(/data-bn-evidence/g)).toHaveLength(2);
    expect(dt.effectAllowed).toBe("copyMove"); // as ProseMirror's own; in the page a quote still moves
    const added = editor.schema.nodes.paragraph.create(null, editor.schema.text("New"));
    editor.view.dispatch(editor.state.tr.insert(blockStart(editor.state.doc, 1), added).setMeta(FROM_SERVER, true));
    dropAtEnd(editor, dt);
    expect(order(editor)).toBe("Findings New Lead [b] Middle End [a] [c]");
  });

  it("moves nothing, and says so, when a block it carried left the page", () => {
    const { editor, onMoveRefused } = makeEditor();
    editor.view.dispatch(editor.state.tr.setSelection(new BlockSelection(editor.state.doc, 2, 3)));
    const dt = transfer();
    cardDom(editor, 2).dispatchEvent(ev("dragstart", dt));
    const at = blockStart(editor.state.doc, 3);
    editor.view.dispatch(editor.state.tr.delete(at, at + editor.state.doc.child(3).nodeSize).setMeta(FROM_SERVER, true));
    dropAtEnd(editor, dt);
    expect(order(editor)).toBe("Findings Lead [a] Middle [c] End");
    expect(onMoveRefused).toHaveBeenCalledTimes(1);
    expect(isCarrying()).toBe(false);
  });

  it("ends when the window loses the lease mid-drag: no line promises a drop that cannot happen", () => {
    const { editor } = makeEditor();
    editor.view.dispatch(editor.state.tr.setSelection(new BlockSelection(editor.state.doc, 2, 3)));
    const dt = transfer();
    cardDom(editor, 2).dispatchEvent(ev("dragstart", dt));
    editor.view.dom.dispatchEvent(ev("dragover", dt, 99999));
    expect(editor.view.dom.querySelector(".bn-nb-drop-line")).not.toBeNull();
    editor.setEditable(false);
    editor.view.dom.dispatchEvent(ev("dragover", dt, 99999));
    expect(editor.view.dom.querySelector(".bn-nb-drop-line")).toBeNull();
    expect(editor.view.dom.classList.contains("bn-nb-carrying")).toBe(false);
    // Nor does a later drag-over draw one.
    editor.view.dom.dispatchEvent(ev("dragover", dt, 99999));
    expect(editor.view.dom.querySelector(".bn-nb-drop-line")).toBeNull();
    // The drag ends with its dragend, as any drag does.
    window.dispatchEvent(new Event("dragend")); // jsdom has no DragEvent
    expect(isCarrying()).toBe(false);
  });

  it("moves nothing, and loses nothing, when the page was read-only for a moment mid-drag", () => {
    // Review, 6 Dec: ending the carry on a read-only drag-over let ProseMirror's
    // own move run once the page was editable again (a paused save resuming):
    // it took the card out where it was and put nothing back.
    const { editor, onMoveRefused } = makeEditor();
    editor.view.dispatch(editor.state.tr.setSelection(new BlockSelection(editor.state.doc, 1, 2)));
    const dt = transfer();
    cardDom(editor, 2).dispatchEvent(ev("dragstart", dt));
    editor.view.dom.dispatchEvent(ev("dragover", dt, 99999));
    editor.setEditable(false);
    editor.view.dom.dispatchEvent(ev("dragover", dt, 99999));
    editor.setEditable(true);
    editor.view.dom.dispatchEvent(ev("dragover", dt, 99999));
    expect(editor.view.dom.querySelector(".bn-nb-drop-line")).toBeNull();
    dropAtEnd(editor, dt);
    expect(order(editor)).toBe("Findings Lead [a] [b] Middle [c] End");
    expect(onMoveRefused).toHaveBeenCalledTimes(1);
    expect(isCarrying()).toBe(false);
  });

  it("moves no text either, when the page was read-only for a moment mid-drag", () => {
    // Paragraphs only: nothing to lose, but nothing may move where no line showed.
    const { editor, onMoveRefused } = makeEditor([para("One"), para("Two"), card("a"), para("End")]);
    editor.view.dispatch(editor.state.tr.setSelection(new BlockSelection(editor.state.doc, 1, 2)));
    const dt = transfer();
    cardDom(editor, 1).dispatchEvent(ev("dragstart", dt));
    editor.setEditable(false);
    editor.view.dom.dispatchEvent(ev("dragover", dt, 99999));
    editor.setEditable(true);
    dropAtEnd(editor, dt);
    expect(order(editor)).toBe("Findings One Two [a] End");
    expect(onMoveRefused).toHaveBeenCalledTimes(1);
  });

  it("moves nothing, and loses nothing, when a key ended the carry before the drop", () => {
    // A key mid-drag ends the carry (the lost-drag backstop). The drop that
    // follows must not fall through to ProseMirror's own move of the cards.
    const { editor, onMoveRefused } = makeEditor();
    editor.view.dispatch(editor.state.tr.setSelection(new BlockSelection(editor.state.doc, 2, 3)));
    const dt = transfer();
    cardDom(editor, 2).dispatchEvent(ev("dragstart", dt));
    window.dispatchEvent(new KeyboardEvent("keydown", { key: "Shift" }));
    expect(isCarrying()).toBe(false);
    dropAtEnd(editor, dt);
    expect(order(editor)).toBe("Findings Lead [a] [b] Middle [c] End");
    expect(onMoveRefused).toHaveBeenCalledTimes(1);
  });

  it("moves nothing when a card it carried was withdrawn and left its marker in the same place", () => {
    // The span still holds two blocks, so only the check of each block's kind
    // and id tells the marker from the card (review, 6 Dec).
    const { editor, onMoveRefused } = makeEditor();
    editor.view.dispatch(editor.state.tr.setSelection(new BlockSelection(editor.state.doc, 2, 3)));
    const dt = transfer();
    cardDom(editor, 2).dispatchEvent(ev("dragstart", dt));
    const at = blockStart(editor.state.doc, 3);
    const marker = editor.schema.nodes.removedEvidence.create();
    editor.view.dispatch(editor.state.tr.replaceWith(at, at + editor.state.doc.child(3).nodeSize, marker).setMeta(FROM_SERVER, true));
    dropAtEnd(editor, dt);
    expect(order(editor)).toBe("Findings Lead [a]  Middle [c] End");
    expect(onMoveRefused).toHaveBeenCalledTimes(1);
  });

  it("leaves out blocks the server put exactly at either edge of what it carries", () => {
    const { editor, onMoveRefused } = makeEditor();
    editor.view.dispatch(editor.state.tr.setSelection(new BlockSelection(editor.state.doc, 2, 3)));
    const dt = transfer();
    cardDom(editor, 2).dispatchEvent(ev("dragstart", dt));
    const p = (text: string) => editor.schema.nodes.paragraph.create(null, editor.schema.text(text));
    editor.view.dispatch(editor.state.tr.insert(blockStart(editor.state.doc, 2), p("X")).setMeta(FROM_SERVER, true));
    editor.view.dispatch(editor.state.tr.insert(blockStart(editor.state.doc, 5), p("Y")).setMeta(FROM_SERVER, true));
    dropAtEnd(editor, dt);
    expect(order(editor)).toBe("Findings Lead X Y Middle [c] End [a] [b]");
    expect(onMoveRefused).not.toHaveBeenCalled();
  });

  it("is never started in a window that is only reading", () => {
    const { editor } = makeEditor();
    editor.setEditable(false);
    editor.view.dispatch(editor.state.tr.setSelection(new BlockSelection(editor.state.doc, 2, 3)));
    cardDom(editor, 2).dispatchEvent(ev("dragstart", transfer()));
    expect(isCarrying()).toBe(false);
  });
});

describe("⌥⌘↑ and ⌥⌘↓ move a block (Format ▸ Move Block Up / Down)", () => {
  const heading = (text: string) => ({ type: "heading", attrs: { level: 2 }, content: [{ type: "text", text }] });
  const altCmd = (e: Editor, key: string) => {
    const k = new KeyboardEvent("keydown", { key, altKey: true, metaKey: true, bubbles: true, cancelable: true });
    e.view.dom.dispatchEvent(k);
    return k.defaultPrevented;
  };

  it("moves the caret's block, and the caret stays where it was in its words", () => {
    const { editor } = makeEditor();
    const at = blockStart(editor.state.doc, 4) + 1 + 3; // "Mid|dle"
    editor.view.dispatch(editor.state.tr.setSelection(TextSelection.create(editor.state.doc, at)));
    expect(altCmd(editor, "ArrowUp")).toBe(true);
    expect(order(editor)).toBe("Findings Lead [a] Middle [b] [c] End");
    const $c = editor.state.selection.$head;
    expect($c.parent.textContent).toBe("Middle");
    expect($c.parentOffset).toBe(3);
  });

  it("keeps only the moving end of a selection that reaches into another block", () => {
    const { editor } = makeEditor([para("A long first paragraph"), para("Short")]);
    const doc = editor.state.doc;
    const anchor = blockStart(doc, 1) + 1 + 10; // in the long one
    const head = blockStart(doc, 2) + 1 + 2; // "Sh|ort"
    editor.view.dispatch(editor.state.tr.setSelection(TextSelection.create(doc, anchor, head)));
    expect(() => editor.view.dispatch(moveBlockBy(editor.state, true)!)).not.toThrow();
    expect(order(editor)).toBe("Findings Short A long first paragraph");
    const sel = editor.state.selection;
    expect(sel.empty).toBe(true);
    expect(sel.$head.parent.textContent).toBe("Short");
    expect(sel.$head.parentOffset).toBe(2);
  });

  it("moves a selection of blocks as one, and stops under the title and at the end", () => {
    const { editor } = makeEditor();
    editor.view.dispatch(editor.state.tr.setSelection(new BlockSelection(editor.state.doc, 2, 3)));
    expect(altCmd(editor, "ArrowDown")).toBe(true);
    expect(order(editor)).toBe("Findings Lead Middle [a] [b] [c] End");
    expect(selected(editor)).toBe("3-4");
    editor.view.dispatch(editor.state.tr.setSelection(new BlockSelection(editor.state.doc, 1, 1)));
    expect(moveBlockBy(editor.state, true)).toBeNull(); // the title stays first
    editor.view.dispatch(editor.state.tr.setSelection(new BlockSelection(editor.state.doc, 6, 6)));
    expect(moveBlockBy(editor.state, false)).toBeNull();
  });

  it("moves a heading with its section, past the neighbouring section", () => {
    const { editor } = makeEditor([heading("One"), para("a1"), heading("Two"), para("b1"), para("b2"), heading("Three")]);
    const inTwo = blockStart(editor.state.doc, 3) + 2;
    editor.view.dispatch(editor.state.tr.setSelection(TextSelection.create(editor.state.doc, inTwo)));
    editor.view.dispatch(moveBlockBy(editor.state, true)!);
    expect(order(editor)).toBe("Findings Two b1 b2 One a1 Three");
    editor.view.dispatch(moveBlockBy(editor.state, false)!);
    expect(order(editor)).toBe("Findings One a1 Two b1 b2 Three");
  });
});

describe("picked blocks with gaps (⌘-click; owner, 6 Dec: scattered selections are wanted)", () => {
  /** What is picked, as block indices: "2 5". */
  const picks = (editor: Editor) => {
    const s = editor.state.selection;
    if (s instanceof BlockSelection) return s.blocks.join(" ");
    if (s instanceof NodeSelection) return `${s.$from.index(0)}`;
    return "";
  };
  const pick = (editor: Editor, ...blocks: number[]) =>
    editor.view.dispatch(editor.state.tr.setSelection(new BlockSelection(editor.state.doc, blocks[0], blocks[0], blocks)));
  /** A Ctrl-click (off the Mac; jsdom is not a Mac) on block ``index``'s card, or on ``on`` inside it. */
  const pickClick = (editor: Editor, index: number, on?: Element, opts: MouseEventInit = { ctrlKey: true }) => {
    const target = on ?? (editor.view.nodeDOM(blockStart(editor.state.doc, index)) as HTMLElement);
    // A press that is not a pick is ProseMirror's, which asks where it landed (jsdom lays nothing out).
    editor.view.posAtCoords = () => null;
    const e = new MouseEvent("mousedown", { bubbles: true, cancelable: true, button: 0, ...opts });
    target.dispatchEvent(e);
    return e.defaultPrevented;
  };
  const frames = (editor: Editor) => {
    const layer = editor.view.dom.parentElement?.querySelector(":scope > .bn-block-frame-layer");
    return [...(layer?.children ?? [])].map((f) =>
      `${f.hasAttribute("data-joined-start") ? "=" : "("}${f.hasAttribute("data-joined-end") ? "=" : ")"}`,
    );
  };

  afterEach(() => {
    vi.restoreAllMocks();
    _resetPlatformCache();
  });

  it("a click with the pick key adds a card, and again lets it go; the last one leaves a caret", () => {
    const { editor } = makeEditor();
    expect(pickClick(editor, 2)).toBe(true);
    expect(picks(editor)).toBe("2");
    pickClick(editor, 5);
    expect(picks(editor)).toBe("2 5");
    // Each run of neighbours wears its own frame: two apart.
    expect(frames(editor)).toEqual(["()", "()"]);
    pickClick(editor, 3);
    expect(picks(editor)).toBe("2 3 5");
    expect(frames(editor)).toEqual(["(=", "=)", "()"]);
    pickClick(editor, 3);
    pickClick(editor, 2);
    expect(picks(editor)).toBe("5");
    pickClick(editor, 5);
    expect(picks(editor)).toBe("");
    expect(editor.state.selection).toBeInstanceOf(TextSelection);
  });

  it("joins a run picked by Shift-↓, and leaves a card's own fields alone", () => {
    const { editor } = makeEditor();
    selectCard(editor, 2);
    shiftDown(editor);
    pickClick(editor, 5);
    expect(picks(editor)).toBe("2 3 5");
    const field = document.createElement("input");
    (editor.view.nodeDOM(blockStart(editor.state.doc, 5)) as HTMLElement).append(field);
    expect(pickClick(editor, 5, field)).toBe(false);
    expect(picks(editor)).toBe("2 3 5");
  });

  it("is ⌘ on the Mac, where Control-click is the context menu's", () => {
    vi.spyOn(navigator, "platform", "get").mockReturnValue("MacIntel");
    _resetPlatformCache();
    const { editor } = makeEditor();
    expect(pickClick(editor, 2, undefined, { ctrlKey: true })).toBe(false);
    expect(pickClick(editor, 2, undefined, { metaKey: true })).toBe(true);
    pickClick(editor, 5, undefined, { metaKey: true });
    expect(picks(editor)).toBe("2 5");
  });

  it("Shift-↓ grows a run from the last block picked, and the blocks picked apart stay (owner, 8 Dec 2026)", () => {
    const { editor } = makeEditor();
    pickClick(editor, 2);
    pickClick(editor, 5);
    shiftDown(editor);
    expect(picks(editor)).toBe("2 5 6");
    shiftUp(editor);
    expect(picks(editor)).toBe("2 5");
    shiftUp(editor);
    expect(picks(editor)).toBe("2 4 5");
  });

  it("Shift-click on a card's grip extends the selection to that card, keeping the blocks picked apart", () => {
    const { editor } = makeEditor();
    pickClick(editor, 2);
    pickClick(editor, 5);
    const card = editor.view.nodeDOM(blockStart(editor.state.doc, 3)) as HTMLElement;
    const g = document.createElement("span");
    g.className = "bn-nb-grip";
    card.append(g);
    g.dispatchEvent(new MouseEvent("click", { bubbles: true, cancelable: true, button: 0, shiftKey: true }));
    expect(picks(editor)).toBe("2 3 4 5");
  });

  it("Move Up gathers them above the block before the first, in page order, as one run", () => {
    const { editor } = makeEditor();
    pick(editor, 2, 5);
    editor.view.dispatch(moveBlockBy(editor.state, true)!);
    expect(order(editor)).toBe("Findings [a] [c] Lead [b] Middle End");
    expect(picks(editor)).toBe("1 2");
    expect(moveBlockBy(editor.state, true)).toBeNull(); // a run at the top stays
  });

  it("Move Down gathers them below the block after the last", () => {
    const { editor } = makeEditor();
    pick(editor, 1, 3);
    editor.view.dispatch(moveBlockBy(editor.state, false)!);
    expect(order(editor)).toBe("Findings [a] Middle Lead [b] [c] End");
    expect(picks(editor)).toBe("3 4");
  });

  it("at the page's end, Move gathers them there; only a run already there stays put", () => {
    const { editor } = makeEditor();
    pick(editor, 1, 5);
    editor.view.dispatch(moveBlockBy(editor.state, true)!);
    expect(order(editor)).toBe("Findings Lead [c] [a] [b] Middle End");
    pick(editor, 2, 6); // [c] and End, the last block
    editor.view.dispatch(moveBlockBy(editor.state, false)!);
    expect(order(editor)).toBe("Findings Lead [a] [b] Middle [c] End");
    expect(picks(editor)).toBe("5 6");
    expect(moveBlockBy(editor.state, false)).toBeNull();
  });

  it("one undo puts the page back, and the same blocks picked, gaps and all", () => {
    const { editor } = makeEditor();
    pick(editor, 2, 5);
    editor.view.dispatch(moveBlockBy(editor.state, false)!);
    expect(order(editor)).toBe("Findings Lead [b] Middle End [a] [c]");
    editor.commands.undo();
    expect(order(editor)).toBe("Findings Lead [a] [b] Middle [c] End");
    expect(picks(editor)).toBe("2 5");
  });

  it("Delete removes the picked blocks only, quotes and all, and one undo brings them back", () => {
    const { editor, onRefused } = makeEditor();
    pick(editor, 1, 5);
    press(editor, "Backspace");
    expect(order(editor)).toBe("Findings [a] [b] Middle End");
    expect(onRefused).not.toHaveBeenCalled();
    editor.commands.undo();
    expect(order(editor)).toBe("Findings Lead [a] [b] Middle [c] End");
  });

  it("copies the picked blocks in page order, without the ones between", () => {
    const { editor } = makeEditor();
    pick(editor, 1, 5);
    const slice = editor.state.selection.content();
    const out: string[] = [];
    slice.content.forEach((n) => out.push(n.type.name === "evidence" ? `[${n.attrs.blockId}]` : n.textContent));
    expect(out.join(" ")).toBe("Lead [c]");
    expect(slice.openStart + slice.openEnd).toBe(0);
  });

  it("a drag from one of them carries them all, and the drop gathers them at the gap", () => {
    const { editor } = makeEditor();
    pick(editor, 2, 5);
    const at = blockStart(editor.state.doc, 5);
    editor.view.posAtCoords = () => ({ pos: at, inside: at, affinity: 0 as const });
    expect(carriedFrom(editor.view, editor.view.nodeDOM(at) as HTMLElement)).toEqual([2, 5]);
    editor.view.dispatch(movePicked(editor.state, [2, 5], 7)!);
    expect(order(editor)).toBe("Findings Lead [b] Middle End [a] [c]");
    expect(picks(editor)).toBe("5 6");
  });

  it("keeps the same blocks picked through an edit elsewhere, lets go of one that left, and survives JSON", () => {
    const { editor } = makeEditor();
    pick(editor, 2, 5);
    editor.view.dispatch(editor.state.tr.insertText(" more", 1 + "Findings".length));
    expect(picks(editor)).toBe("2 5");
    const json = editor.state.selection.toJSON();
    expect((Selection.fromJSON(editor.state.doc, json) as BlockSelection).blocks).toEqual([2, 5]);
    // The server takes card c out (a withdrawal): a still unpicked block stays so.
    const c = blockStart(editor.state.doc, 5);
    editor.view.dispatch(editor.state.tr.delete(c, c + 1).setMeta(FROM_SERVER, true));
    expect(picks(editor)).toBe("2");
  });
});

describe("what the block menu acts on (the Finder's rule) and where its Paste lands (as in Notes)", () => {
  const dom = (editor: Editor, index: number) => editor.view.nodeDOM(blockStart(editor.state.doc, index)) as HTMLElement;
  const pick = (editor: Editor, ...blocks: number[]) =>
    editor.view.dispatch(editor.state.tr.setSelection(new BlockSelection(editor.state.doc, blocks[0], blocks[0], blocks)));

  it("on a picked block: the selection as it is, and Paste after the run clicked in", () => {
    const { editor } = makeEditor();
    pick(editor, 1, 2, 5);
    const at = menuTarget(editor.view, dom(editor, 2))!;
    expect((at.selection as BlockSelection).blocks).toEqual([1, 2, 5]);
    expect(at.pasteGap).toBe(3); // after Lead and [a], before [b]
    expect(menuTarget(editor.view, dom(editor, 5))!.pasteGap).toBe(6);
  });

  it("on a card not picked: that card alone; on words not picked, or a card's field: the text menu", () => {
    const { editor } = makeEditor();
    pick(editor, 1, 2);
    const at = menuTarget(editor.view, dom(editor, 5))!;
    expect(at.selection).toBeInstanceOf(NodeSelection);
    expect(at.pasteGap).toBe(6);
    expect(menuTarget(editor.view, dom(editor, 4))).toBeNull(); // "Middle", not picked
    const field = document.createElement("textarea");
    dom(editor, 2).append(field);
    expect(menuTarget(editor.view, field)).toBeNull();
  });

  const words = (editor: Editor) =>
    new Slice(Fragment.from(editor.schema.nodes.paragraph.create(null, editor.schema.text("Pasted"))), 0, 0);
  const paste = (editor: Editor) =>
    editor.view.someProp("handlePaste", (f) => f(editor.view, new Event("paste") as ClipboardEvent, words(editor)));

  it("Paste lands after the blocks, never over them, once; the next paste is ⌘V's", () => {
    const { editor } = makeEditor();
    pick(editor, 2, 3);
    holdMenuPlaces(editor.state, 2, 4);
    expect(pasteAfterBlocks(editor.state)).toBe(true);
    expect(paste(editor)).toBe(true);
    expect(order(editor)).toBe("Findings Lead [a] [b] Pasted Middle [c] End");
    // Spent: a second paste is the editor's own.
    expect(paste(editor)).toBeFalsy();
  });

  it("follows the page when it changed between the right-click and the choice", () => {
    const { editor } = makeEditor();
    pick(editor, 2, 3);
    holdMenuPlaces(editor.state, 3, 4);
    // The server puts a block at the top while the menu is open.
    editor.view.dispatch(
      editor.state.tr.insert(blockStart(editor.state.doc, 1), editor.schema.nodes.paragraph.create(null, editor.schema.text("New"))),
    );
    expect(menuClickedBlock(editor.state)).toBe(4); // [b], one further down
    expect(pasteAfterBlocks(editor.state)).toBe(true);
    expect(paste(editor)).toBe(true);
    expect(order(editor)).toBe("Findings New Lead [a] [b] Pasted Middle [c] End");
  });

  it("keeps Paste's place from its own menu while a browser asks about the clipboard", () => {
    const { editor } = makeEditor();
    holdMenuPlaces(editor.state, 2, 3); // after [a]
    expect(holdPaste(editor.state)).toBe(true);
    // Not armed yet: a paste now (⌘V) is the editor's own.
    expect(paste(editor)).toBeFalsy();
    holdMenuPlaces(editor.state, 2, 3);
    expect(holdPaste(editor.state)).toBe(true);
    holdMenuPlaces(editor.state, 5, 6); // another right-click, on card c, meanwhile
    expect(armPaste()).toBe(true);
    expect(paste(editor)).toBe(true);
    expect(order(editor)).toBe("Findings Lead [a] Pasted [b] Middle [c] End");
  });

  it("an armed Paste waits only briefly: a later paste is the editor's own", () => {
    const { editor } = makeEditor();
    holdMenuPlaces(editor.state, 2, 3);
    expect(holdPaste(editor.state)).toBe(true);
    expect(armPaste()).toBe(true);
    const now = Date.now();
    const clock = vi.spyOn(Date, "now").mockReturnValue(now + 2000);
    expect(paste(editor)).toBeFalsy();
    clock.mockRestore();
  });

  it("has no place, and pastes nothing, once the block it was opened on has gone", () => {
    const { editor } = makeEditor();
    holdMenuPlaces(editor.state, 3, 4);
    const doc = editor.state.doc;
    // The server takes card b out (a withdrawal) while the menu is open.
    editor.view.dispatch(editor.state.tr.delete(blockStart(doc, 3), blockStart(doc, 4)).setMeta(FROM_SERVER, true));
    expect(menuClickedBlock(editor.state)).toBeNull();
    expect(pasteAfterBlocks(editor.state)).toBe(false);
    // Another window's writing read back over everything: nothing lands above the title.
    holdMenuPlaces(editor.state, 2, 3);
    const all = editor.state.doc;
    editor.view.dispatch(
      editor.state.tr
        .replaceWith(blockStart(all, 1), all.content.size, editor.schema.nodes.paragraph.create(null, editor.schema.text("Theirs")))
        .setMeta(FROM_SERVER, true),
    );
    expect(order(editor)).toBe("Findings Theirs");
    expect(menuClickedBlock(editor.state)).toBeNull();
    expect(pasteAfterBlocks(editor.state)).toBe(false);
  });
});

describe("↑ and ↓ alone move picked blocks (owner, 8 Dec 2026, to try)", () => {
  /** A Ctrl-click on block ``index``'s card: the pick key off the Mac (jsdom is not a Mac). */
  const pickCard = (editor: Editor, index: number) => {
    editor.view.posAtCoords = () => null;
    const card = editor.view.nodeDOM(blockStart(editor.state.doc, index)) as HTMLElement;
    card.dispatchEvent(new MouseEvent("mousedown", { bubbles: true, cancelable: true, button: 0, ctrlKey: true }));
  };
  const down = (e: Editor) => press(e, "ArrowDown");
  const up = (e: Editor) => press(e, "ArrowUp");

  it("a card picked by hand moves a place at a time, and stays picked", () => {
    const { editor } = makeEditor();
    pickCard(editor, 2); // [a]
    down(editor);
    expect(order(editor)).toBe("Findings Lead [b] [a] Middle [c] End");
    expect(selected(editor)).toBe("node 3");
    down(editor);
    expect(order(editor)).toBe("Findings Lead [b] Middle [a] [c] End");
  });

  it("a card the caret only arrived on is not moved: the arrows go on past it", () => {
    const { editor } = makeEditor();
    selectCard(editor, 2); // as an arrow from the text above would select it
    down(editor);
    expect(order(editor)).toBe("Findings Lead [a] [b] Middle [c] End");
  });

  it("a run picked with Shift-↓ moves together", () => {
    const { editor } = makeEditor();
    selectCard(editor, 2);
    shiftDown(editor); // [a] [b]
    up(editor);
    expect(order(editor)).toBe("Findings [a] [b] Lead Middle [c] End");
    expect(selected(editor)).toBe("1-2");
    up(editor); // at the top: they stay
    expect(order(editor)).toBe("Findings [a] [b] Lead Middle [c] End");
  });

  it("blocks picked apart gather as they move, as Move does", () => {
    const { editor } = makeEditor();
    pickCard(editor, 2);
    pickCard(editor, 5);
    up(editor);
    expect(order(editor)).toBe("Findings [a] [c] Lead [b] Middle End");
  });

  it("a page only being read moves nothing", () => {
    const { editor } = makeEditor();
    pickCard(editor, 2);
    editor.setEditable(false);
    down(editor);
    expect(order(editor)).toBe("Findings Lead [a] [b] Middle [c] End");
  });

  it("one undo puts a move back", () => {
    const { editor } = makeEditor();
    pickCard(editor, 2);
    down(editor);
    editor.commands.undo();
    expect(order(editor)).toBe("Findings Lead [a] [b] Middle [c] End");
  });
});
