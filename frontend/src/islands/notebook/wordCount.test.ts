/** The notebook's word count (owner, 8 Dec 2026): the words Export Notebook
 *  writes as Markdown, a reading time from them, and the words selected. */

import { afterEach, describe, expect, it } from "vitest";
import { Editor, Node } from "@tiptap/core";
import { TextSelection } from "@tiptap/pm/state";
import { baseExtensions } from "./schema";
import type { NotebookBlock } from "./notebookApi";
import { countWords, docWords, evidenceWords, readingMinutes, selectedWords } from "./wordCount";
import { chipNames, setChipNames } from "./chips";

const editors: Editor[] = [];
afterEach(() => editors.splice(0).forEach((e) => e.destroy()));

const Card = Node.create({
  name: "evidence",
  group: "block",
  atom: true,
  addAttributes: () => ({ blockId: { default: null } }),
  parseHTML: () => [{ tag: "div[data-bn-evidence]" }],
  renderHTML: ({ node }) => ["div", { "data-bn-evidence": node.attrs.blockId }],
});

const people = new Map([["p3", "Ana Pérez"]]);
const nameOf = (code: string) => people.get(code);

function quoteBlock(over: Partial<NotebookBlock> = {}): NotebookBlock {
  return {
    blockId: "a",
    kind: "quote",
    title: "Checkout",
    note: "She gave up here.",
    clipOpen: false,
    attached: true,
    status: "ok",
    reason: null,
    quote: { id: "q1", participant: "p3", session: "s1", start: 754, end: 760, text: "I couldn’t find the basket total" },
    ...over,
  };
}

function page() {
  const editor = new Editor({
    extensions: [...baseExtensions(), Card],
    content: {
      type: "doc",
      content: [
        { type: "title", content: [{ type: "text", text: "Basket findings" }] },
        { type: "paragraph", content: [{ type: "text", text: "People " }, { type: "text", text: "missed", marks: [{ type: "bold" }] }, { type: "text", text: " the total." }] },
        { type: "evidence", attrs: { blockId: "a" } },
        { type: "paragraph", content: [{ type: "text", text: "Next steps" }] },
      ],
    },
  });
  editors.push(editor);
  return editor;
}

describe("counting words", () => {
  it("counts words, not spaces or punctuation", () => {
    expect(countWords("  one, two — three.  ")).toBe(3);
    expect(countWords("")).toBe(0);
    expect(countWords("@Ana and #basket")).toBe(3);
  });

  it("counts words in a script written without spaces", () => {
    // Without a word breaker this would be one "word".
    expect(countWords("買い物かごの合計が見つからない", "ja")).toBeGreaterThan(1);
  });

  it("reads at 238 words a minute, never under a minute", () => {
    expect(readingMinutes(0)).toBe(1);
    expect(readingMinutes(1240)).toBe(5);
    expect(readingMinutes(238 * 7)).toBe(7);
  });
});

describe("a piece of evidence counts what its Markdown writes", () => {
  it("a quote: its block title, words, who said it and the note; not the timecode", () => {
    expect(countWords(evidenceWords(quoteBlock(), nameOf))).toBe(
      countWords("Checkout I couldn’t find the basket total p3 Ana Pérez She gave up here."),
    );
  });

  it("nothing for a card that is gone or hidden, as the export leaves it out", () => {
    expect(evidenceWords(quoteBlock({ status: "gone" }), nameOf)).toBe("");
    expect(evidenceWords(undefined, nameOf)).toBe("");
  });

  it("a signal card: what the block shows, less the pieces it removed", () => {
    const signal = {
      label: "Frustration",
      group_name: "Checkout",
      location: "Basket",
      signal_name: "Totals are hard to find",
      elaboration: "Four of six looked twice||and two gave up",
      evidence_assertions: [],
    } as unknown as NotebookBlock["signal"];
    const block = quoteBlock({ quote: undefined, signal, title: "", note: "" });
    expect(countWords(evidenceWords(block, nameOf))).toBe(
      countWords("Frustration Basket Totals are hard to find Four of six looked twice and two gave up"),
    );
    const trimmed = { ...block, card: { hidden: ["chip", "rest"], text: { finding: "Totals hide" } } };
    expect(countWords(evidenceWords(trimmed, nameOf))).toBe(countWords("Basket Totals hide Four of six looked twice"));
  });
});

describe("the page and the selection", () => {
  it("counts the whole page with its cards, a bold word once", () => {
    const editor = page();
    const blocks = new Map([["a", quoteBlock()]]);
    const card = countWords(evidenceWords(quoteBlock(), nameOf));
    expect(docWords(editor.state.doc, blocks, nameOf)).toBe(2 + 4 + card + 2);
  });

  it("counts a person chip as its code and a tag as its name, as the export writes them, and a list's numbers", () => {
    // Review, 8 Dec 2026: the chips counted nothing (TipTap keeps renderText as
    // toText, never leafText). _md_inlines writes "p3" and "basket total".
    const before = chipNames();
    setChipNames({ ...before, tags: new Map([[7, "basket total"]]) });
    try {
      const editor = new Editor({
        extensions: [...baseExtensions(), Card],
        content: {
          type: "doc",
          content: [
            { type: "title", content: [{ type: "text", text: "T" }] },
            {
              type: "paragraph",
              content: [
                { type: "text", text: "Ask " },
                { type: "mention", attrs: { code: "p3" } },
                { type: "text", text: " about " },
                { type: "tag", attrs: { tagId: 7 } },
              ],
            },
            {
              type: "orderedList",
              content: ["a", "b"].map((w) => ({ type: "listItem", content: [{ type: "paragraph", content: [{ type: "text", text: w }] }] })),
            },
          ],
        },
      });
      editors.push(editor);
      // T; Ask p3 about basket total; "1. a", "2. b".
      expect(docWords(editor.state.doc, new Map(), nameOf)).toBe(1 + 5 + 4);
    } finally {
      setChipNames(before);
    }
  });

  it("counts nothing selected as no count, and the words of a selection", () => {
    const editor = page();
    const blocks = new Map([["a", quoteBlock()]]);
    expect(selectedWords(editor.state, blocks, nameOf)).toBeNull();
    // "Basket findings" and "People missed": the selection runs across blocks.
    const end = editor.state.doc.child(0).nodeSize + 1 + "People missed".length;
    editor.view.dispatch(editor.state.tr.setSelection(TextSelection.create(editor.state.doc, 1, end)));
    expect(selectedWords(editor.state, blocks, nameOf)).toBe(4);
  });
});
