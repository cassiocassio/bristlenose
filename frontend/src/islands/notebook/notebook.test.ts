/**
 * The notebook's editor-side rules (docs/design-notebook.md §5, §7.2, §4.5).
 *
 * What a researcher would notice: a save refused by the server for an attribute
 * the editor added; evidence deleted by typing or dictation over it; a save shown
 * as done that was not; a stale document sent over a newer one.
 */

import { describe, expect, it, vi, beforeEach, afterEach } from "vitest";
import { Editor, Node } from "@tiptap/core";
import { NodeSelection, TextSelection } from "@tiptap/pm/state";
import { ALLOWED_ATTRS, BLOCK_NODES, baseExtensions, evidenceIds, toServerDoc, wellFormed } from "./schema";
import { EvidenceGuard, REMOVE_EVIDENCE, removesEvidence } from "./evidence";
import { NotebookSaver, type SaveState } from "./saver";
import { NotebookRequestError, type NotebookDocNode, type SaveBody } from "./notebookApi";
import schemaJson from "../../../../bristlenose/data/notebook-schema.json";

const SCHEMA = schemaJson as unknown as {
  block_nodes: string[];
  nodes: Record<string, { attrs?: Record<string, unknown> }>;
  inline_nodes: Record<string, { attrs?: Record<string, unknown> }>;
  marks: Record<string, { attrs?: Record<string, unknown> }>;
};

describe("the editor's schema matches the server's", () => {
  it("names the same block nodes", () => {
    expect([...BLOCK_NODES].sort()).toEqual([...SCHEMA.block_nodes].sort());
  });

  it("allows exactly the attributes the server accepts, for every node and mark", () => {
    const server: Record<string, string[]> = {};
    for (const group of [SCHEMA.nodes, SCHEMA.inline_nodes, SCHEMA.marks]) {
      for (const [name, spec] of Object.entries(group)) server[name] = Object.keys(spec.attrs ?? {}).sort();
    }
    const client = Object.fromEntries(Object.entries(ALLOWED_ATTRS).map(([k, v]) => [k, [...v].sort()]));
    expect(client).toEqual(server);
  });
});

describe("toServerDoc", () => {
  it("drops the attributes TipTap adds that the server would refuse", () => {
    const doc: NotebookDocNode = {
      type: "doc",
      content: [
        { type: "title", content: [{ type: "text", text: "T" }] },
        {
          type: "paragraph",
          content: [
            {
              type: "text",
              text: "link",
              marks: [{ type: "link", attrs: { href: "https://a.example", target: "_blank", rel: "noopener", class: null } }],
            },
          ],
        },
        { type: "orderedList", attrs: { start: 1, type: null }, content: [{ type: "listItem", content: [{ type: "paragraph" }] }] },
        { type: "heading", attrs: { level: 2, id: "x" }, content: [{ type: "text", text: "H" }] },
      ],
    };
    const out = toServerDoc(doc);
    expect(out.content?.[1].content?.[0].marks).toEqual([{ type: "link", attrs: { href: "https://a.example" } }]);
    expect(out.content?.[2].attrs).toBeUndefined();
    expect(out.content?.[3].attrs).toEqual({ level: 2 });
  });

  it("replaces a lone surrogate so a save is never refused for one", () => {
    expect(wellFormed("a\uD800b")).toBe("a�b");
    expect(wellFormed("ok 😀")).toBe("ok 😀");
  });
});

// A plain evidence node (no React view) for the guard: the rule is about the
// document, not the drawing.
const PlainEvidence = Node.create({
  name: "evidence",
  group: "block",
  atom: true,
  selectable: true,
  addAttributes: () => ({ blockId: { default: null } }),
  parseHTML: () => [{ tag: "div[data-bn-evidence]" }],
  renderHTML: ({ node }) => ["div", { "data-bn-evidence": node.attrs.blockId }],
});

function makeEditor(onRefused = vi.fn(), onRemoveSelected = vi.fn()) {
  const editor = new Editor({
    extensions: [...baseExtensions(), PlainEvidence, EvidenceGuard.configure({ onRefused, onRemoveSelected })],
    content: {
      type: "doc",
      content: [
        { type: "title", content: [{ type: "text", text: "Findings" }] },
        { type: "paragraph", content: [{ type: "text", text: "Before" }] },
        { type: "evidence", attrs: { blockId: "b1" } },
        { type: "paragraph", content: [{ type: "text", text: "After" }] },
      ],
    },
  });
  return { editor, onRefused, onRemoveSelected };
}

function evidencePos(editor: Editor): number {
  let pos = -1;
  editor.state.doc.forEach((n, offset) => {
    if (n.type.name === "evidence") pos = offset;
  });
  return pos;
}

describe("evidence is never typed over", () => {
  it("refuses typing over a range that holds evidence, and says so", () => {
    const { editor, onRefused } = makeEditor();
    const end = editor.state.doc.content.size - 1;
    editor.view.dispatch(editor.state.tr.setSelection(TextSelection.create(editor.state.doc, 12, end)));
    editor.view.dispatch(editor.state.tr.insertText("x"));
    expect(evidenceIds(editor.getJSON() as NotebookDocNode)).toEqual(["b1"]);
    expect(onRefused).toHaveBeenCalled();
    editor.destroy();
  });

  it("refuses a replacement of the selected block (an input method, dictation)", () => {
    const { editor } = makeEditor();
    editor.view.dispatch(editor.state.tr.setSelection(NodeSelection.create(editor.state.doc, evidencePos(editor))));
    editor.view.dispatch(editor.state.tr.replaceSelectionWith(editor.schema.text("dictated")));
    expect(evidenceIds(editor.getJSON() as NotebookDocNode)).toEqual(["b1"]);
    editor.destroy();
  });

  it("lets a deliberate removal through", () => {
    const { editor } = makeEditor();
    editor.view.dispatch(editor.state.tr.setSelection(NodeSelection.create(editor.state.doc, evidencePos(editor))));
    editor.view.dispatch(editor.state.tr.deleteSelection().setMeta(REMOVE_EVIDENCE, true));
    expect(evidenceIds(editor.getJSON() as NotebookDocNode)).toEqual([]);
    editor.destroy();
  });

  it("knows a move within the document is not a removal", () => {
    const { editor } = makeEditor();
    const pos = evidencePos(editor);
    const node = editor.state.doc.nodeAt(pos);
    if (!node) throw new Error("no evidence");
    const tr = editor.state.tr.delete(pos, pos + node.nodeSize);
    tr.insert(1 + (editor.state.doc.firstChild?.nodeSize ?? 0), node);
    expect(removesEvidence(tr)).toBe(false);
    editor.destroy();
  });
});

const last = <T,>(xs: T[]): T | undefined => xs[xs.length - 1];

describe("the saver", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  function setup(put: (b: SaveBody) => Promise<{ revision: number; lineage: string; dropped: string[] }>) {
    let text = "one";
    const states: SaveState[] = [];
    const dropped: string[][] = [];
    const saver = new NotebookSaver({
      client: "aaaaaaaa",
      revision: 3,
      lineage: "L",
      source: {
        snapshot: () => ({ doc: { type: "doc", content: [{ type: "title", content: [{ type: "text", text }] }] }, blocks: {} }),
      },
      onState: (s) => states.push(s),
      onDropped: (ids) => dropped.push(ids),
      put,
    });
    return { saver, states, dropped, setText: (t: string) => (text = t) };
  }

  it("waits for a pause, sends the latest document and takes its base from the answer", async () => {
    const put = vi.fn(async (b: SaveBody) => ({ revision: b.base_revision + 1, lineage: "L", dropped: [] }));
    const { saver, setText } = setup(put);
    saver.changed();
    setText("two");
    saver.changed();
    expect(put).not.toHaveBeenCalled();
    await vi.advanceTimersByTimeAsync(800);
    expect(put).toHaveBeenCalledTimes(1);
    expect(put.mock.calls[0][0].base_revision).toBe(3);
    expect(JSON.stringify(put.mock.calls[0][0].doc)).toContain("two");
    setText("three");
    saver.changed();
    await vi.advanceTimersByTimeAsync(800);
    expect(put.mock.calls[1][0].base_revision).toBe(4);
  });

  it("never reports saved after a refusal, and keeps the change to send again", async () => {
    const put = vi.fn(async () => {
      throw new NotebookRequestError({ status: 409, reason: "revision_conflict", body: { revision: 9 } });
    });
    const { saver, states } = setup(put);
    saver.changed();
    await vi.advanceTimersByTimeAsync(800);
    expect(last(states)).toEqual({ kind: "conflict", revision: 9 });
    expect(saver.hasUnsaved).toBe(true);
  });

  it("treats a reason it does not know as unsaved, and retries", async () => {
    let n = 0;
    const put = vi.fn(async (b: SaveBody) => {
      n += 1;
      if (n === 1) throw new NotebookRequestError({ status: 409, reason: "something_new", body: {} });
      return { revision: b.base_revision + 1, lineage: "L", dropped: [] };
    });
    const { saver, states } = setup(put);
    saver.changed();
    await vi.advanceTimersByTimeAsync(800);
    expect(last(states)?.kind).toBe("failed");
    await vi.advanceTimersByTimeAsync(2000);
    expect(put).toHaveBeenCalledTimes(2);
    expect(last(states)).toEqual({ kind: "saved" });
  });

  it("hands dropped block ids to the editor", async () => {
    const put = vi.fn(async () => ({ revision: 4, lineage: "L", dropped: ["gone-id"] }));
    const { saver, dropped } = setup(put);
    saver.changed();
    await vi.advanceTimersByTimeAsync(800);
    expect(dropped).toEqual([["gone-id"]]);
  });

  it("stops after a lease is lost, without retrying behind the researcher's back", async () => {
    const put = vi.fn(async () => {
      throw new NotebookRequestError({ status: 409, reason: "lease_held", body: {} });
    });
    const { saver, states } = setup(put);
    saver.changed();
    await vi.advanceTimersByTimeAsync(800);
    expect(last(states)).toEqual({ kind: "leaseHeld" });
    saver.changed();
    await vi.advanceTimersByTimeAsync(5000);
    expect(put).toHaveBeenCalledTimes(1);
  });
});
