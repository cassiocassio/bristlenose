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
import { EvidenceGuard, REMOVE_EVIDENCE, evidenceNode, removesEvidence, withoutHeldEvidence } from "./evidence";
import * as pmView from "@tiptap/pm/view";
import type { EditorView } from "@tiptap/pm/view";
import type { ResolvedPos } from "@tiptap/pm/model";

// ProseMirror's own clipboard parser: exported for tests, not in its types.
const { __parseFromClipboard } = pmView as unknown as {
  __parseFromClipboard: (view: EditorView, text: string, html: string | null, plain: boolean, $at: ResolvedPos) => Slice | null;
};
import { MAX_WAIT_MS, NotebookSaver, type SaveState } from "./saver";
import { DOMSerializer, Slice, Fragment } from "@tiptap/pm/model";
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

  it("sends formatting on text only: a chip or line break in a bolded run carries none", () => {
    // Review, 6 Dec: ⌘B over "ask @p1 ⏎ and #tag" put the mark on the chips and
    // the soft break too; the server refuses marks on them ("carries no text or
    // marks"), so every later save was refused.
    const editor = new Editor({
      extensions: baseExtensions(),
      content: {
        type: "doc",
        content: [
          { type: "title", content: [{ type: "text", text: "T" }] },
          {
            type: "paragraph",
            content: [
              { type: "text", text: "ask " },
              { type: "mention", attrs: { code: "p1" } },
              { type: "hardBreak" },
              { type: "text", text: "and " },
              { type: "tag", attrs: { tagId: 9 } },
              { type: "text", text: " end" },
            ],
          },
        ],
      },
    });
    const para = editor.state.doc.child(1);
    const start = editor.state.doc.child(0).nodeSize + 1;
    editor.chain().setTextSelection({ from: start, to: start + para.content.size }).toggleBold().toggleHighlight().run();
    const out = toServerDoc(editor.getJSON() as NotebookDocNode);
    const inline = out.content?.[1].content ?? [];
    for (const node of inline) {
      if (node.type === "text") expect(node.marks?.map((m) => m.type).sort()).toEqual(["bold", "highlight"]);
      else expect(node.marks, node.type).toBeUndefined();
    }
    expect(inline.map((n) => n.type)).toEqual(["text", "mention", "hardBreak", "text", "tag", "text"]);
    editor.destroy();
  });

  it("keeps a list's first number in the range the server accepts", () => {
    const list = (start: number): NotebookDocNode => ({
      type: "doc",
      content: [
        { type: "title" },
        { type: "orderedList", attrs: { start }, content: [{ type: "listItem", content: [{ type: "paragraph" }] }] },
      ],
    });
    // "0. " typed at a line start: the server's floor is 1, which needs no attribute.
    expect(toServerDoc(list(0)).content?.[1].attrs).toBeUndefined();
    expect(toServerDoc(list(100001)).content?.[1].attrs).toEqual({ start: 100000 });
    expect(toServerDoc(list(7)).content?.[1].attrs).toEqual({ start: 7 });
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

describe("evidence next to the caret, and in a paste", () => {
  function press(editor: Editor, key: string): boolean {
    const event = new KeyboardEvent("keydown", { key });
    return Boolean(editor.view.someProp("handleKeyDown", (f) => f(editor.view, event)));
  }

  it("selects the block on Backspace at the start of the line after it", () => {
    const { editor, onRefused } = makeEditor();
    const after = evidencePos(editor) + 1 + 1; // into the paragraph after the block
    editor.view.dispatch(editor.state.tr.setSelection(TextSelection.create(editor.state.doc, after)));
    expect(press(editor, "Backspace")).toBe(true);
    expect(editor.state.selection instanceof NodeSelection).toBe(true);
    expect(evidenceIds(editor.getJSON() as NotebookDocNode)).toEqual(["b1"]);
    expect(onRefused).not.toHaveBeenCalled();
    editor.destroy();
  });

  it("selects the block on Delete at the end of the line before it", () => {
    const { editor } = makeEditor();
    const endOfBefore = evidencePos(editor) - 1;
    editor.view.dispatch(editor.state.tr.setSelection(TextSelection.create(editor.state.doc, endOfBefore)));
    expect(press(editor, "Delete")).toBe(true);
    expect((editor.state.selection as NodeSelection).node?.type.name).toBe("evidence");
    editor.destroy();
  });

  it("keeps a cut card's link through the clipboard: it lands elsewhere with its id, so its title and note come back", () => {
    // The product's own clipboard rules, both ways, on the stand-in node (no React
    // view here): what it writes to the clipboard and how it reads it back.
    const real = evidenceNode(() => null).config;
    const editor = new Editor({
      extensions: [
        ...baseExtensions(),
        PlainEvidence.extend({ parseHTML: real.parseHTML, renderHTML: real.renderHTML }),
        EvidenceGuard.configure({ onRefused: vi.fn() }),
      ],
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
    const { view } = editor;
    view.dispatch(editor.state.tr.setSelection(NodeSelection.create(editor.state.doc, evidencePos(editor))));
    // ⌘X: what the clipboard holds is the schema's HTML of the selection.
    const box = document.createElement("div");
    box.appendChild(DOMSerializer.fromSchema(editor.schema).serializeFragment(editor.state.selection.content().content));
    view.dispatch(editor.state.tr.deleteSelection().setMeta("uiEvent", "cut"));
    expect(evidenceIds(editor.getJSON() as NotebookDocNode)).toEqual([]);
    // ⌘V at the end of "After".
    const end = editor.state.doc.content.size - 1;
    view.dispatch(editor.state.tr.setSelection(TextSelection.create(editor.state.doc, end)));
    const slice = __parseFromClipboard(view, "", box.innerHTML, false, editor.state.selection.$from);
    if (!slice) throw new Error("nothing parsed");
    let pasted = slice;
    view.someProp("transformPasted", (f) => {
      pasted = f(pasted, view, false);
    });
    view.dispatch(editor.state.tr.replaceSelection(pasted).setMeta("uiEvent", "paste"));
    const doc = editor.getJSON() as NotebookDocNode;
    expect(evidenceIds(doc)).toEqual(["b1"]);
    expect((doc.content ?? []).map((n) => n.type)).toEqual(["title", "paragraph", "paragraph", "evidence"]);
    editor.destroy();
  });

  it("leaves out of a paste any evidence the document already holds", () => {
    const { editor } = makeEditor();
    const ev = editor.schema.nodes.evidence;
    const para = editor.schema.nodes.paragraph.create(null, editor.schema.text("copied"));
    const slice = new Slice(Fragment.fromArray([para, ev.create({ blockId: "b1" }), ev.create({ blockId: "b9" })]), 0, 0);
    const out = withoutHeldEvidence(slice, editor.state.doc);
    const ids: string[] = [];
    out.content.forEach((n) => {
      if (n.type.name === "evidence") ids.push(String(n.attrs.blockId));
    });
    expect(ids).toEqual(["b9"]);
    expect(out.content.childCount).toBe(2);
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

  it("saves during steady typing, at least every few seconds", async () => {
    const put = vi.fn(async (b: SaveBody) => ({ revision: b.base_revision + 1, lineage: "L", dropped: [] }));
    const { saver, setText } = setup(put);
    for (let i = 0; i < 40; i += 1) {
      setText(`t${i}`);
      saver.changed();
      await vi.advanceTimersByTimeAsync(300); // never an 800 ms pause
    }
    expect(put.mock.calls.length).toBeGreaterThanOrEqual(Math.floor((40 * 300) / MAX_WAIT_MS) - 1);
  });

  it("stops on a refused document, and the next edit tries again", async () => {
    let refuse = true;
    const put = vi.fn(async (b: SaveBody) => {
      if (refuse) throw new NotebookRequestError({ status: 422, reason: "invalid", body: { path: "$.x" } });
      return { revision: b.base_revision + 1, lineage: "L", dropped: [] };
    });
    const { saver, states, setText } = setup(put);
    saver.changed();
    await vi.advanceTimersByTimeAsync(800);
    expect(last(states)).toEqual({ kind: "invalid", path: "$.x" });
    await vi.advanceTimersByTimeAsync(10_000);
    expect(put).toHaveBeenCalledTimes(1); // no retry of what will be refused again
    refuse = false;
    setText("fixed");
    saver.changed();
    await vi.advanceTimersByTimeAsync(800);
    expect(last(states)).toEqual({ kind: "saved" });
  });

  it("stops on a refusal that retrying won't change (too large), without saying saved", async () => {
    const put = vi.fn(async () => {
      throw new NotebookRequestError({ status: 413, reason: "too_large", body: {} });
    });
    const { saver, states } = setup(put);
    saver.changed();
    await vi.advanceTimersByTimeAsync(800);
    await vi.advanceTimersByTimeAsync(10_000);
    expect(put).toHaveBeenCalledTimes(1);
    expect(last(states)?.kind).toBe("invalid");
    expect(saver.stranded).toBe(true);
  });

  it("pauses during an analysis and retries quietly, never saying failed", async () => {
    let n = 0;
    const put = vi.fn(async (b: SaveBody) => {
      n += 1;
      if (n === 1) throw new NotebookRequestError({ status: 409, reason: "run_in_progress", body: {} });
      return { revision: b.base_revision + 1, lineage: "L", dropped: [] };
    });
    const { saver, states } = setup(put);
    saver.changed();
    await vi.advanceTimersByTimeAsync(800);
    expect(last(states)).toEqual({ kind: "paused" });
    await vi.advanceTimersByTimeAsync(5000);
    expect(states.some((s) => s.kind === "failed")).toBe(false);
    expect(last(states)).toEqual({ kind: "saved" });
  });

  it("keeps retrying the frozen text after its editor has gone", async () => {
    let n = 0;
    const put = vi.fn(async (b: SaveBody) => {
      n += 1;
      if (n === 1) throw new NotebookRequestError({ status: 503, reason: "busy", body: {} });
      return { revision: b.base_revision + 1, lineage: "L", dropped: [] };
    });
    const { saver, setText } = setup(put);
    setText("closing words");
    saver.changed();
    saver.detach(saver.snapshot());
    setText("the editor is gone; this is never read");
    await vi.advanceTimersByTimeAsync(800);
    await vi.advanceTimersByTimeAsync(2000);
    expect(put).toHaveBeenCalledTimes(2);
    expect(JSON.stringify(last(put.mock.calls)?.[0].doc)).toContain("closing words");
    expect(saver.hasUnsaved).toBe(false);
  });

  it("never answers all-saved while a save started by another flush is still out", async () => {
    let n = 0;
    const answers: Array<(v: { revision: number; lineage: string; dropped: string[] }) => void> = [];
    const fails: Array<(e: unknown) => void> = [];
    const put = vi.fn(
      () =>
        new Promise<{ revision: number; lineage: string; dropped: string[] }>((res, rej) => {
          n += 1;
          answers.push(res);
          fails.push(rej);
        }),
    );
    const { saver, setText } = setup(put);
    saver.changed();
    const a = saver.flush(); // save 1 out
    setText("more");
    saver.changed();
    const b = saver.flush(); // waits for save 1
    const c = saver.flush(); // waits too
    fails[0](new NotebookRequestError({ status: 503, reason: "busy", body: {} }));
    await vi.advanceTimersByTimeAsync(0);
    expect(n).toBe(2); // b sent save 2
    let cDone: boolean | undefined;
    void c.then((v) => (cDone = v));
    await vi.advanceTimersByTimeAsync(0);
    expect(cDone).toBeUndefined(); // c waits for save 2, not "all saved"
    answers[1]({ revision: 9, lineage: "L", dropped: [] });
    await vi.advanceTimersByTimeAsync(0);
    expect(await c).toBe(true);
    await a;
    await b;
  });
});

