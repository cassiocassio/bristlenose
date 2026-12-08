/**
 * The live follow's replace (docs/design-notebook.md §4.5.1): only the blocks
 * that differ change, so a reader's caret and place outside them are kept.
 */

import { describe, expect, it } from "vitest";
import { Schema } from "@tiptap/pm/model";
import { EditorState, TextSelection } from "@tiptap/pm/state";
import { liveReplace } from "./liveChannel";

const schema = new Schema({
  nodes: {
    doc: { content: "block+" },
    paragraph: { group: "block", content: "text*", toDOM: () => ["p", 0] },
    text: {},
  },
});
const docOf = (...lines: string[]) =>
  schema.node("doc", null, lines.map((l) => schema.node("paragraph", null, l ? [schema.text(l)] : [])));
const linesOf = (state: EditorState) => {
  const out: string[] = [];
  state.doc.forEach((p) => out.push(p.textContent));
  return out;
};

describe("liveReplace", () => {
  it("changes nothing when the documents are the same", () => {
    const state = EditorState.create({ doc: docOf("One", "Two") });
    expect(liveReplace(state, docOf("One", "Two"))).toBeNull();
  });

  it("replaces only the block that changed, and keeps a caret in a later block", () => {
    const doc = docOf("One", "Two", "Three");
    // Caret inside "Three", after "Th".
    const at = doc.child(0).nodeSize + doc.child(1).nodeSize + 3;
    const state = EditorState.create({ doc, selection: TextSelection.create(doc, at) });
    const change = liveReplace(state, docOf("One", "Two and more", "Three"))!;
    expect([change.start, change.endBefore, change.endAfter]).toEqual([1, 2, 2]);
    const next = state.apply(change.tr);
    expect(linesOf(next)).toEqual(["One", "Two and more", "Three"]);
    const $head = next.selection.$head;
    expect($head.parent.textContent).toBe("Three");
    expect($head.parentOffset).toBe(2);
  });

  it("inserts and deletes whole blocks", () => {
    const state = EditorState.create({ doc: docOf("One", "Two", "Three") });
    const added = state.apply(liveReplace(state, docOf("One", "New", "Two", "Three"))!.tr);
    expect(linesOf(added)).toEqual(["One", "New", "Two", "Three"]);
    const gone = liveReplace(state, docOf("One", "Three"))!;
    expect([gone.start, gone.endBefore, gone.endAfter]).toEqual([1, 2, 1]);
    expect(linesOf(state.apply(gone.tr))).toEqual(["One", "Three"]);
  });

  it("follows a change at the very start and the very end", () => {
    const state = EditorState.create({ doc: docOf("One", "Two") });
    expect(linesOf(state.apply(liveReplace(state, docOf("Zero", "Two"))!.tr))).toEqual(["Zero", "Two"]);
    expect(linesOf(state.apply(liveReplace(state, docOf("One", "Two", "Three"))!.tr))).toEqual(["One", "Two", "Three"]);
  });
});
