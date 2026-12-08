/**
 * The notebook's copy (docs/design-notebook.md §9.4). What a researcher would
 * notice: a paste into Word or Mail that reads differently from the export, a
 * hidden quote's words leaving on the clipboard, or a paste back into the
 * notebook that brings the cards and chips back as dead text.
 *
 * The contract cases are the server's output for the same documents
 * (`tests/test_notebook_writers_contract.py` holds the server to them), so a
 * rule changed on one side fails the other's suite. Imported rather than read
 * through node:fs, as safeUrl.test.ts says why.
 */

import { afterEach, describe, expect, it } from "vitest";
import { Editor } from "@tiptap/core";
import { Slice } from "@tiptap/pm/model";
import contract from "../../../../tests/fixtures/notebook-writers-contract.json";
import { baseExtensions } from "./schema";
import { BlockSelection, BlockSelectionExt } from "./blockSelection";
import { blocksForClipboard } from "./pasteFromClipboard";
import { evidenceNode } from "./evidence";
import { clipboardMarkdown, clipboardText, notebookClipboardSerializer } from "./notebookClipboard";
import { blocksOf, toMarkdown, toPlainText, toRichHtml, type WriterContext } from "./notebookWriters";
import type { NotebookBlock, NotebookDocNode } from "./notebookApi";

interface Case {
  name: string;
  doc: NotebookDocNode;
  rows: NotebookBlock[];
  anonymise: boolean;
  markdown: string;
  html: string;
}

const cases = contract.cases as unknown as Case[];
const names = new Map((contract.names as string[][]).map(([s, c, n]) => [`${s}|${c}`, n]));
const tags = new Map(Object.entries(contract.tags as Record<string, string>).map(([k, v]) => [Number(k), v]));

function contextFor(rows: readonly NotebookBlock[], anonymise = false): WriterContext {
  return {
    rows: new Map(rows.map((r) => [r.blockId, r])),
    speaker: (q) => names.get(`${q.session}|${q.participant}`) ?? "",
    tagName: (id) => tags.get(id),
    anonymise,
  };
}

const blocksFor = (c: Case) => blocksOf(c.doc.content ?? [], contextFor(c.rows, c.anonymise));
const caseNamed = (name: string) => cases.find((c) => c.name === name)!;

/** The refs a copy adds, taken away: wrappers unwrapped, data attributes and the title's class gone. */
function withoutRefs(html: string): string {
  const box = document.createElement("div");
  box.innerHTML = html;
  for (const el of Array.from(box.querySelectorAll("[data-bn-evidence], [data-bn-mention], [data-bn-tag], [data-bn-removed-evidence]"))) {
    el.replaceWith(...Array.from(el.childNodes));
  }
  box.querySelector("h1.bn-nb-title")?.removeAttribute("class");
  return box.innerHTML;
}

describe("the notebook writers against the server's (the contract)", () => {
  it("has cases", () => expect(cases.length).toBeGreaterThan(4));

  for (const c of cases) {
    it(`${c.name}: Markdown as the export writes it`, () => {
      expect(toMarkdown(blocksFor(c))).toBe(c.markdown);
    });
    it(`${c.name}: rich HTML as the export writes it`, () => {
      expect(toRichHtml(blocksFor(c))).toBe(c.html);
    });
    it(`${c.name}: the copy's references add wrappers and attributes, never words`, () => {
      expect(withoutRefs(toRichHtml(blocksFor(c), { refs: true }))).toBe(withoutRefs(c.html));
    });
  }
});

describe("what the copy adds", () => {
  it("keeps a left-out card's reference with none of its words, so a Cut and Paste in the notebook keeps it", () => {
    const c = caseNamed("quotes, and what is left out");
    const html = toRichHtml(blocksFor(c), { refs: true });
    expect(html).toContain('<div data-bn-evidence="b2"></div>'); // hidden
    expect(html).toContain('<div data-bn-evidence="b3"></div>'); // gone
    expect(html).toContain('<div data-bn-removed-evidence=""></div>');
    expect(html).not.toContain("Hidden words");
    expect(toPlainText(blocksFor(c))).not.toContain("Hidden words");
  });

  it("carries each chip's code or id, a tag no longer known included", () => {
    const html = toRichHtml(blocksFor(caseNamed("prose marks, chips and links")), { refs: true });
    expect(html).toContain('<span data-bn-mention="p1">p1</span>');
    expect(html).toContain('<span data-bn-tag="7"><code>Trust</code></span>');
    expect(html).toContain('<span data-bn-tag="99"></span>');
    expect(html).toContain('<h1 class="bn-nb-title">');
  });
});

describe("plain text", () => {
  it("writes a quote as Copy Quotes' line, between its title and note", () => {
    const text = toPlainText(blocksFor(caseNamed("named with escapes")));
    expect(text).toBe('T\nSecond\tp2\tBo <Li> & "Kim"\t00:12\nN');
  });

  it("drops the name column when names are removed, as Copy Quotes does", () => {
    const c = caseNamed("anonymised names");
    expect(toPlainText(blocksFor(c), { anonymise: true }).split("\n\n")).toEqual([
      "Participant words\tp1\t00:12",
      "Moderator words\tm1\t00:12",
      "Second\tp2\t00:12",
    ]);
  });

  it("writes the writing as typed, lists with their markers, and a signal card's lines", () => {
    expect(toPlainText(blocksFor(caseNamed("lists and rules")))).toBe(
      "- one\n  3. three\n  4. four\n- two\n  more of two\n\n---\n\n1. first",
    );
    const signals = toPlainText(blocksFor(caseNamed("signal cards"))).split("\n\n");
    expect(signals[0]).toBe("Pinned\nNavigation · Checkout\nPeople get lost\nMost got lost on the second step\nMine");
    expect(signals).toHaveLength(4); // the card with every piece removed writes nothing
  });
});

// ---------------------------------------------------------------------------
// Through the editor: what ⌘C, Cut, a drag and the block menu all write
// ---------------------------------------------------------------------------

// jsdom has no ClipboardEvent; ProseMirror's pasteHTML makes one to stand for the paste.
if (typeof globalThis.ClipboardEvent === "undefined") {
  (globalThis as unknown as { ClipboardEvent: unknown }).ClipboardEvent = class extends Event {
    clipboardData = null;
  };
}

let editors: Editor[] = [];
afterEach(() => {
  editors.forEach((e) => e.destroy());
  editors = [];
});

const Card = evidenceNode(() => null);

function editorWith(doc: NotebookDocNode, ctx: WriterContext) {
  const editor = new Editor({
    extensions: [...baseExtensions(), Card, BlockSelectionExt],
    content: doc as unknown as Record<string, unknown>,
    editorProps: {
      clipboardSerializer: notebookClipboardSerializer(() => ctx),
      clipboardTextSerializer: (slice: Slice) => clipboardText(slice, ctx),
    },
  });
  editors.push(editor);
  return editor;
}

describe("copying from the editor", () => {
  const c = caseNamed("quotes, and what is left out");
  const doc = { type: "doc", content: [{ type: "title", content: [{ type: "text", text: "Findings" }] }, ...(c.doc.content ?? [])] };

  it("writes the picked blocks as the export does, and a paste into a notebook brings the cards back", () => {
    const from = editorWith(doc, contextFor(c.rows));
    const last = from.state.doc.childCount - 1;
    from.view.dispatch(from.state.tr.setSelection(new BlockSelection(from.state.doc, 1, last)));
    const words = blocksForClipboard(from.view)!;
    expect(words.html).toContain("<blockquote><p>“I *never* found");
    expect(words.html).toContain("— p1, Ana Pérez, 00:12");
    expect(words.text).toContain("Moderator says\tm1\tSam Rivers\t1:02:05");
    expect(words.text).not.toContain("Hidden words");

    const into = editorWith({ type: "doc", content: [{ type: "title" }, { type: "paragraph" }] }, contextFor([]));
    into.commands.setTextSelection(into.state.doc.content.size - 1);
    into.view.pasteHTML(words.html);
    const ids: string[] = [];
    let removed = 0;
    into.state.doc.descendants((n) => {
      if (n.type.name === "evidence") ids.push(String(n.attrs.blockId));
      if (n.type.name === "removedEvidence") removed += 1;
    });
    expect(ids).toEqual(["b1", "b2", "b3", "b4", "b5"]);
    expect(removed).toBe(1);
    // The card's words are the card's, drawn live: none came in as prose.
    expect(into.state.doc.textContent).not.toContain("never");
  });

  it("Copy as Markdown writes what Save Notebook As ▸ Markdown… writes for the same blocks", () => {
    const from = editorWith(doc, contextFor(c.rows));
    const last = from.state.doc.childCount - 1;
    from.view.dispatch(from.state.tr.setSelection(new BlockSelection(from.state.doc, 1, last)));
    expect(clipboardMarkdown(from.state.selection.content(), contextFor(c.rows))).toBe(c.markdown);
  });

  it("brings chips back as chips, and half a paragraph into the line it lands in", () => {
    const prose = caseNamed("prose marks, chips and links");
    const from = editorWith(prose.doc, contextFor([]));
    // The third paragraph's words, from inside it.
    let at = 0;
    from.state.doc.forEach((n, pos) => {
      if (!at && n.textContent.startsWith("Plain")) at = pos;
    });
    const para = from.state.doc.nodeAt(at)!;
    from.commands.setTextSelection({ from: at + 3, to: at + para.nodeSize - 1 });
    const words = blocksForClipboard(from.view)!;
    expect(words.html).toContain('data-pm-slice="1 1 []"');

    const into = editorWith({ type: "doc", content: [{ type: "title" }, { type: "paragraph", content: [{ type: "text", text: "Lead: " }] }] }, contextFor([]));
    into.commands.setTextSelection(into.state.doc.content.size - 1);
    into.view.pasteHTML(words.html);
    const line = into.state.doc.child(1);
    expect(line.textContent.startsWith("Lead: ain")).toBe(true);
    const kinds: string[] = [];
    line.descendants((n) => {
      if (n.type.name === "mention") kinds.push(`@${n.attrs.code}`);
      if (n.type.name === "tag") kinds.push(`#${n.attrs.tagId}`);
    });
    expect(kinds).toEqual(["@p1", "#7", "#8", "#99"]);
    expect(into.state.doc.childCount).toBe(2);
  });

  it("writes the text from inside one list item without the list around it, as the HTML does", () => {
    const lists = caseNamed("lists and rules");
    const from = editorWith(lists.doc, contextFor([]));
    let at = -1;
    from.state.doc.descendants((n, pos) => {
      if (at < 0 && n.type.name === "paragraph" && n.textContent === "three") at = pos;
    });
    from.commands.setTextSelection({ from: at + 1, to: at + 4 });
    const words = blocksForClipboard(from.view)!;
    expect(words.text).toBe("thr");
    expect(words.html).toMatch(/^<p data-pm-slice="1 1 \[[^"]*\]">thr<\/p>$/);
  });
});
