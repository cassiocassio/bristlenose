/**
 * The block menu's clipboard in a browser. What a researcher would notice: a
 * Cut that takes the cards away when the clipboard only got their words, or
 * nothing at all.
 */

import { afterEach, describe, expect, it, vi } from "vitest";
import { Editor, Node } from "@tiptap/core";
import { baseExtensions } from "./schema";
import { BlockSelection, BlockSelectionExt } from "./blockSelection";
import { blocksForClipboard, copyBlocks } from "./pasteFromClipboard";

const Card = Node.create({
  name: "evidence",
  group: "block",
  atom: true,
  selectable: true,
  addAttributes: () => ({ blockId: { default: null } }),
  parseHTML: () => [{ tag: "div[data-bn-evidence]" }],
  renderHTML: ({ node }) => ["div", { "data-bn-evidence": node.attrs.blockId }],
});

let editors: Editor[] = [];
afterEach(() => {
  editors.forEach((e) => e.destroy());
  editors = [];
  vi.unstubAllGlobals();
});

/** Title, "Lead", card a, "End"; "Lead" and card a picked, apart from nothing. */
function picked() {
  const editor = new Editor({
    extensions: [...baseExtensions(), Card, BlockSelectionExt],
    content: {
      type: "doc",
      content: [
        { type: "title", content: [{ type: "text", text: "Findings" }] },
        { type: "paragraph", content: [{ type: "text", text: "Lead" }] },
        { type: "evidence", attrs: { blockId: "a" } },
        { type: "paragraph", content: [{ type: "text", text: "End" }] },
      ],
    },
  });
  editors.push(editor);
  editor.view.dispatch(editor.state.tr.setSelection(new BlockSelection(editor.state.doc, 1, 2)));
  return editor;
}

class FakeItem {
  constructor(readonly parts: Record<string, Blob>) {}
}

describe("the block menu's clipboard", () => {
  it("writes the picked blocks as the editor's copy does: HTML that rebuilds them, and the words", () => {
    const words = blocksForClipboard(picked().view)!;
    expect(words.html).toContain("data-bn-evidence");
    expect(words.text).toContain("Lead");
  });

  it("says 'blocks' when the HTML went, 'words' when only the text could, nothing when neither", async () => {
    const view = picked().view;
    const write = vi.fn(async () => {});
    const writeText = vi.fn(async () => {});
    vi.stubGlobal("ClipboardItem", FakeItem);
    vi.stubGlobal("navigator", { clipboard: { write, writeText } });
    expect(await copyBlocks(view)).toBe("blocks");
    expect(Object.keys((write.mock.calls[0] as unknown as FakeItem[][])[0][0].parts)).toEqual(["text/html", "text/plain"]);

    write.mockRejectedValueOnce(new Error("NotAllowed"));
    expect(await copyBlocks(view)).toBe("words");

    write.mockRejectedValueOnce(new Error("NotAllowed"));
    writeText.mockRejectedValueOnce(new Error("NotAllowed"));
    expect(await copyBlocks(view)).toBeNull();
  });
});
