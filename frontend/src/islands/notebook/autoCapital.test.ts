/** Capitals at a sentence's start, as you type (owner, 8 Dec 2026). */

import { afterEach, describe, expect, it } from "vitest";
import { Editor } from "@tiptap/core";
import { UndoRedo } from "@tiptap/extensions";
import { TextSelection } from "@tiptap/pm/state";
import { baseExtensions } from "./schema";
import { AutoCapitalExt, autoCapitalOn, capitalFor, startsSentence } from "./autoCapital";
import { _resetEmbeddedCache } from "../../utils/embedded";

const editors: Editor[] = [];
afterEach(() => {
  editors.splice(0).forEach((e) => e.destroy());
  const w = window as unknown as Record<string, unknown>;
  delete w.__BRISTLENOSE_EMBEDDED__;
  delete w.__BRISTLENOSE_AUTOCAPITALISE__;
  _resetEmbeddedCache();
});

function page(opts: { locale?: string; enabled?: boolean; doc?: Record<string, unknown>[] } = {}) {
  const editor = new Editor({
    extensions: [
      ...baseExtensions(),
      AutoCapitalExt.configure({ locale: () => opts.locale ?? "en", enabled: () => opts.enabled ?? true }),
      UndoRedo,
    ],
    content: { type: "doc", content: opts.doc ?? [{ type: "title" }, { type: "paragraph" }] },
  });
  editors.push(editor);
  return editor;
}

/** Put the caret at the end of block `i` (0 = the title). */
function caretIn(editor: Editor, i: number) {
  let pos = 0;
  for (let n = 0; n < i; n++) pos += editor.state.doc.child(n).nodeSize;
  pos += editor.state.doc.child(i).nodeSize - 1;
  editor.view.dispatch(editor.state.tr.setSelection(TextSelection.create(editor.state.doc, pos)));
}

/** Type as the browser does: each character offered as text input first. */
function type(editor: Editor, text: string) {
  const view = editor.view;
  for (const ch of text) {
    const { from, to } = view.state.selection;
    const deflt = () => view.state.tr.insertText(ch, from, to);
    let handled = false;
    view.someProp("handleTextInput", (f) => (handled = !!f(view, from, to, ch, deflt)));
    if (!handled) view.dispatch(deflt());
  }
}

function press(editor: Editor, key: string) {
  const event = new KeyboardEvent("keydown", { key });
  let handled = false;
  editor.view.someProp("handleKeyDown", (f) => (handled = !!f(editor.view, event)));
  return handled;
}

const block = (editor: Editor, i: number) => editor.state.doc.child(i).textContent;

describe("a capital at a sentence's start", () => {
  it("the title and a heading get sentence case, never title case", () => {
    const editor = page();
    caretIn(editor, 0);
    type(editor, "basket findings ");
    expect(block(editor, 0)).toBe("Basket findings ");
  });

  it("after a full stop, an exclamation or a question, and a space", () => {
    const editor = page();
    caretIn(editor, 1);
    type(editor, "it broke. then it worked! why? no idea ");
    expect(block(editor, 1)).toBe("It broke. Then it worked! Why? No idea ");
  });

  it("not in the middle of a sentence, nor after an abbreviation, a lone letter, a number or an ellipsis", () => {
    const editor = page();
    caretIn(editor, 1);
    type(editor, "Use e.g. this, approx. that. Plan A. then step 3. and wait... then ");
    expect(block(editor, 1)).toBe("Use e.g. this, approx. that. Plan A. then step 3. and wait... then ");
  });

  it("not a word with a capital later in it, nor an address", () => {
    const editor = page();
    caretIn(editor, 1);
    type(editor, "iPhone users. example.com is it. ana@example.com wrote ");
    expect(block(editor, 1)).toBe("iPhone users. example.com is it. ana@example.com wrote ");
  });

  it("inside an opening quote or bracket, and the Spanish question mark", () => {
    const editor = page({ locale: "es" });
    caretIn(editor, 1);
    type(editor, "Bien. «claro» dijo. ¿qué pasa? ");
    expect(block(editor, 1)).toBe("Bien. «Claro» dijo. ¿Qué pasa? ");
  });

  it("on Enter too, for a heading of one word", () => {
    const editor = page();
    caretIn(editor, 0);
    type(editor, "findings");
    press(editor, "Enter");
    expect(block(editor, 0)).toBe("Findings");
  });

  it("only as typed: text that arrives any other way is left as it is", () => {
    const editor = page();
    caretIn(editor, 1);
    editor.view.dispatch(editor.state.tr.insertText("pasted text. more ", editor.state.selection.from));
    expect(block(editor, 1)).toBe("pasted text. more ");
  });

  it("not inside a link", () => {
    const editor = page({
      doc: [
        { type: "title", content: [{ type: "text", text: "T" }] },
        { type: "paragraph", content: [{ type: "text", text: "docs", marks: [{ type: "link", attrs: { href: "https://example.com" } }] }] },
      ],
    });
    caretIn(editor, 1);
    type(editor, " ");
    expect(block(editor, 1)).toBe("docs ");
  });

  it("nothing while it is off", () => {
    const editor = page({ enabled: false });
    caretIn(editor, 1);
    type(editor, "hello there. ok ");
    expect(block(editor, 1)).toBe("hello there. ok ");
  });
});

describe("the escape", () => {
  it("⌘Z straight after puts the small letter back and keeps the space", () => {
    const editor = page();
    caretIn(editor, 1);
    type(editor, "hello ");
    expect(block(editor, 1)).toBe("Hello ");
    editor.commands.undo();
    expect(block(editor, 1)).toBe("hello ");
  });

  it("a word of one letter too, whose capital touches the space typed after it", () => {
    // The history joins a step that touches the one before it into the same
    // event: without its own event, ⌘Z would take the "a" and the space too.
    const editor = page();
    caretIn(editor, 1);
    type(editor, "a ");
    expect(block(editor, 1)).toBe("A ");
    editor.commands.undo();
    expect(block(editor, 1)).toBe("a ");
  });

  it("the typing after it is undone first, then the capital", () => {
    const editor = page();
    caretIn(editor, 1);
    type(editor, "hello there");
    editor.commands.undo();
    expect(block(editor, 1)).toBe("Hello ");
    editor.commands.undo();
    expect(block(editor, 1)).toBe("hello ");
  });

  it("Backspace straight after does the same; later it is a Backspace", () => {
    const editor = page();
    caretIn(editor, 1);
    type(editor, "hello ");
    expect(press(editor, "Backspace")).toBe(true);
    expect(block(editor, 1)).toBe("hello ");
    // Nothing to put back now: the key is the editor's again.
    expect(press(editor, "Backspace")).toBe(false);
  });
});

describe("languages", () => {
  it("Turkish dotted i, Dutch ij, and no capital where a script has none", () => {
    expect(capitalFor("istanbul", "tr")).toEqual([0, "i", "İ"]);
    expect(capitalFor("ijsland", "nl")).toEqual([0, "ij", "IJ"]);
    expect(capitalFor("買い物", "ja")).toBeNull();
    expect(capitalFor("straße", "de")).toEqual([0, "s", "S"]);
    expect(capitalFor("ßa", "de")).toBeNull(); // its capital is two letters
  });

  it("the language's own abbreviations", () => {
    expect(startsSentence("Das ist z.B. ", "de")).toBe(false);
    expect(startsSentence("Das ist bzw. ", "de")).toBe(false);
    expect(startsSentence("C'est p. ex. ", "fr")).toBe(false);
    expect(startsSentence("Это т.е. ", "ru")).toBe(false);
    expect(startsSentence("Fertig. ", "de")).toBe(true);
  });
});

describe("on or off", () => {
  it("on in a browser; in the Mac app, as the Mac's own setting says", () => {
    expect(autoCapitalOn()).toBe(true);
    const w = window as unknown as Record<string, unknown>;
    w.__BRISTLENOSE_EMBEDDED__ = true;
    _resetEmbeddedCache();
    expect(autoCapitalOn()).toBe(false);
    w.__BRISTLENOSE_AUTOCAPITALISE__ = true;
    expect(autoCapitalOn()).toBe(true);
  });
});
