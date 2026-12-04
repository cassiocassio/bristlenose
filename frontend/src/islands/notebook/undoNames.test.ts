/**
 * Edit ▸ Undo names what it would undo in the notebook (docs/design-notebook.md
 * §13). What a researcher would notice: "Undo Typing" over a move it then
 * reverses, or a name left over from an act already undone.
 */

import { afterEach, describe, expect, it } from "vitest";
import { Editor, Node } from "@tiptap/core";
import { UndoRedo } from "@tiptap/extensions";
import { NodeSelection, TextSelection } from "@tiptap/pm/state";
import { closeHistory } from "@tiptap/pm/history";
import { baseExtensions } from "./schema";
import { EvidenceGuard, REMOVE_EVIDENCE } from "./evidence";
import { BlockSelectionExt, blockStart, moveBlocks } from "./blockSelection";
import { UndoNamesExt, undoNames } from "./undoNames";

const PlainEvidence = Node.create({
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
});

function makeEditor(depth = 100) {
  const editor = new Editor({
    extensions: [
      ...baseExtensions(),
      PlainEvidence,
      EvidenceGuard.configure({ onRefused: () => {} }),
      BlockSelectionExt,
      UndoRedo.configure({ depth }),
      UndoNamesExt,
    ],
    content: {
      type: "doc",
      content: [
        { type: "title", content: [{ type: "text", text: "Findings" }] },
        { type: "paragraph", content: [{ type: "text", text: "One" }] },
        { type: "evidence", attrs: { blockId: "a" } },
        { type: "paragraph", content: [{ type: "text", text: "Two" }] },
      ],
    },
  });
  editors.push(editor);
  return editor;
}

/** One act, its own history event. */
function act(editor: Editor, run: () => void) {
  editor.view.dispatch(closeHistory(editor.state.tr));
  run();
}

describe("Edit ▸ Undo's name for the notebook", () => {
  it("names typing, formatting, a move, a paste and a removal", () => {
    const editor = makeEditor();
    const names = () => undoNames(editor.state);
    expect(names()).toEqual({ undo: null, redo: null });

    act(editor, () => editor.view.dispatch(editor.state.tr.insertText("!", 14)));
    expect(names().undo).toBe("typing");

    act(editor, () => {
      editor.view.dispatch(editor.state.tr.setSelection(TextSelection.create(editor.state.doc, 11, 14)));
      editor.commands.toggleBold();
    });
    expect(names().undo).toBe("format");

    act(editor, () => editor.view.dispatch(moveBlocks(editor.state, 2, 2, 4)!));
    expect(names().undo).toBe("moveBlock");

    act(editor, () => editor.view.dispatch(editor.state.tr.insertText("pasted", 11).setMeta("uiEvent", "paste")));
    expect(names().undo).toBe("paste");

    act(editor, () => {
      let at = -1;
      editor.state.doc.forEach((n, pos) => {
        if (n.type.name === "evidence") at = pos;
      });
      editor.view.dispatch(editor.state.tr.setSelection(NodeSelection.create(editor.state.doc, at)));
      editor.view.dispatch(editor.state.tr.deleteSelection().setMeta(REMOVE_EVIDENCE, true));
    });
    expect(names().undo).toBe("removeFromNotebook");
  });

  it("moves a name across on undo and back on redo, and a new act clears redo", () => {
    const editor = makeEditor();
    act(editor, () => editor.view.dispatch(editor.state.tr.insertText("!", 14)));
    act(editor, () => editor.view.dispatch(moveBlocks(editor.state, 2, 2, 4)!));
    editor.commands.undo();
    expect(undoNames(editor.state)).toEqual({ undo: "typing", redo: "moveBlock" });
    editor.commands.undo();
    expect(undoNames(editor.state)).toEqual({ undo: null, redo: "typing" });
    editor.commands.redo();
    expect(undoNames(editor.state)).toEqual({ undo: "typing", redo: "moveBlock" });
    act(editor, () => editor.view.dispatch(editor.state.tr.insertText("?", blockStart(editor.state.doc, 1) + 1)));
    expect(undoNames(editor.state)).toEqual({ undo: "typing", redo: null });
  });
});

describe("names that stay true", () => {
  it("calls Enter, a join and a deletion typing, never formatting", () => {
    const editor = makeEditor();
    act(editor, () => {
      editor.view.dispatch(editor.state.tr.setSelection(TextSelection.create(editor.state.doc, 13)));
      editor.commands.splitBlock();
    });
    expect(undoNames(editor.state).undo).toBe("typing");
    act(editor, () => editor.commands.joinBackward());
    expect(undoNames(editor.state).undo).toBe("typing");
    act(editor, () => editor.view.dispatch(editor.state.tr.delete(11, 12)));
    expect(undoNames(editor.state).undo).toBe("typing");
  });

  it("keeps naming the newest act right past the history's depth limit", () => {
    const editor = makeEditor(3); // the history cuts back from 23 events to 3
    // 23 events fill it to its overflow (depth + 20); the move, the 24th, is the one it cuts on.
    for (let k = 0; k < 23; k++) act(editor, () => editor.view.dispatch(editor.state.tr.insertText("x", 12)));
    act(editor, () => editor.view.dispatch(moveBlocks(editor.state, 2, 2, 4)!));
    expect(undoNames(editor.state).undo).toBe("moveBlock");
    editor.commands.undo();
    expect(undoNames(editor.state)).toEqual({ undo: "typing", redo: "moveBlock" });
  });

  it("leaves no name behind for an undo that undid nothing, and says nothing it doesn't know", () => {
    const editor = makeEditor();
    act(editor, () => editor.view.dispatch(editor.state.tr.insertText("!", 14)));
    act(editor, () => editor.view.dispatch(moveBlocks(editor.state, 2, 2, 4)!));
    editor.commands.undo(); // the move goes to redo
    // The server's page replaces this one, outside the history (as takeServerDoc does).
    const doc = editor.state.doc;
    editor.view.dispatch(
      editor.state.tr.replaceWith(0, doc.content.size, doc.content).setMeta("addToHistory", false),
    );
    editor.commands.undo(); // the typing's steps no longer apply
    expect(undoNames(editor.state).redo).not.toBe("typing");
  });
});
