/**
 * The insert menu and the chips it puts in (docs/design-notebook.md §9.2, §9.3,
 * §5.2). What a researcher would notice: a menu flashing at every "# " heading,
 * a chip that keeps an old name after a rename, a menu that takes Return from
 * the sentence being written, or one that opens in the title.
 */

import { afterEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render } from "@testing-library/react";
import { Editor } from "@tiptap/core";
import { TextSelection } from "@tiptap/pm/state";
import { closeHistory } from "@tiptap/pm/history";
import { UndoRedo } from "@tiptap/extensions";
import { baseExtensions, toServerDoc } from "./schema";
import type { NotebookDocNode } from "./notebookApi";
import { LiveMention, LiveTag, setChipNames } from "./chips";
import { InsertMenu, InsertMenuExt, MENU_ANNOUNCE_DELAY_MS, triggerAt, type Person, type TagItem } from "./insertMenu";
import type { SignalDisplay } from "./notebookApi";
import { ensureNotebookStrings } from "./notebookStrings";
import { FROM_SERVER } from "./evidence";

const said = vi.hoisted(() => [] as string[]);
vi.mock("../../utils/announce", () => ({ announce: (m: string) => said.push(m) }));

let editors: Editor[] = [];
afterEach(() => {
  cleanup();
  editors.forEach((e) => e.destroy());
  editors = [];
  setChipNames({ people: new Map(), tags: new Map() });
});

const PEOPLE: Person[] = [
  { code: "m1", name: "Rosa", role: "moderator" },
  { code: "p1", name: "María", role: "participant" },
  { code: "p2", name: "Jorge", role: "participant" },
];
const TAGS: TagItem[] = [
  { id: 7, name: "pricing" },
  { id: 9, name: "trust" },
];

function makeEditor(text = "") {
  const editor = new Editor({
    extensions: [
      ...baseExtensions().filter((e) => e.name !== "mention" && e.name !== "tag"),
      LiveMention,
      LiveTag,
      InsertMenuExt,
      UndoRedo,
    ],
    content: {
      type: "doc",
      content: [
        { type: "title", content: [{ type: "text", text: "Findings" }] },
        text ? { type: "paragraph", content: [{ type: "text", text }] } : { type: "paragraph" },
      ],
    },
  });
  editor.view.coordsAtPos = () => ({ top: 100, bottom: 116, left: 50, right: 58 });
  editors.push(editor);
  return editor;
}

/** Type at the end of the page's paragraph (11 is its start). */
function typeIn(editor: Editor, text: string) {
  const end = editor.state.doc.content.size - 1;
  act(() => {
    editor.view.dispatch(editor.state.tr.setSelection(TextSelection.create(editor.state.doc, end)).insertText(text));
  });
}

function key(editor: Editor, k: string) {
  const e = new KeyboardEvent("keydown", { key: k, bubbles: true, cancelable: true });
  act(() => {
    editor.view.dom.dispatchEvent(e);
  });
  return e.defaultPrevented;
}

describe("where the menu opens", () => {
  it("at /, @ and # starting a word in the page, never in the title or for a heading", () => {
    const editor = makeEditor("word");
    const at = (text: string) => {
      editor.commands.setContent({
        type: "doc",
        content: [
          { type: "title", content: [{ type: "text", text: "Findings" }] },
          { type: "paragraph", content: [{ type: "text", text }] },
        ],
      });
      editor.view.dispatch(editor.state.tr.setSelection(TextSelection.create(editor.state.doc, editor.state.doc.content.size - 1)));
      return triggerAt(editor.state);
    };
    expect(at("/")).toMatchObject({ kind: "/", query: "" });
    expect(at("see @ma")).toMatchObject({ kind: "@", query: "ma" });
    expect(at("about #pri")).toMatchObject({ kind: "#", query: "pri" });
    expect(at("#")).toBeNull(); // "# " makes a heading: wait
    expect(at("a/b")).toBeNull(); // not starting a word: a path, a date
    expect(at("me@x")).toBeNull(); // an email address
    expect(at("ＭＡ ＠ma")).toMatchObject({ kind: "@", query: "ma" }); // a Japanese keyboard's full-width @
    expect(at("／")).toMatchObject({ kind: "/" });
    // Chinese and Japanese have no spaces: a full-width mark opens it after any character.
    expect(at("调研＠ma")).toMatchObject({ kind: "@", query: "ma" });
    expect(at("信頼の＃信")).toMatchObject({ kind: "#", query: "信" });
    // ...but only once a word follows it: mid-sentence it is often punctuation.
    expect(at("男性／")).toBeNull();
    expect(at("男性 ／")).toMatchObject({ kind: "/", query: "" }); // after a space, at once
    editor.view.dispatch(editor.state.tr.setSelection(TextSelection.create(editor.state.doc, 3)).insertText(" /"));
    expect(triggerAt(editor.state)).toBeNull(); // the title
  });
});

describe("the menu", () => {
  it("/ offers the four rows; Heading makes the line a heading", async () => {
    await ensureNotebookStrings();
    const editor = makeEditor();
    const view = render(<InsertMenu editor={editor as never} people={PEOPLE} tags={TAGS} editable />);
    typeIn(editor, "/");
    const rows = () => [...view.container.querySelectorAll('[role="option"]')].map((r) => r.textContent);
    expect(rows()).toEqual(["#Heading", "@People", "#Tag", "—Divider"]);
    typeIn(editor, "di");
    expect(rows()).toEqual(["—Divider"]);
    expect(key(editor, "Enter")).toBe(true);
    expect(editor.getJSON().content?.map((n) => n.type)).toContain("horizontalRule");
    expect(editor.getText()).not.toContain("/di");
  });

  it("@ lists people by role, and puts the chosen one in as a chip that follows renames", async () => {
    await ensureNotebookStrings();
    const editor = makeEditor("Said ");
    setChipNames({ people: new Map([["p2", "Jorge"]]), tags: new Map() });
    const view = render(<InsertMenu editor={editor as never} people={PEOPLE} tags={TAGS} editable />);
    typeIn(editor, "@");
    const text = view.container.querySelector('[role="listbox"]')!.textContent;
    expect(text).toMatch(/Participants.*p1María.*p2Jorge.*Moderators.*m1Rosa/);
    key(editor, "ArrowDown");
    expect(editor.view.dom.getAttribute("aria-activedescendant")).toBe("bn-nb-insert-1");
    expect(key(editor, "Enter")).toBe(true);
    const para = editor.getJSON().content?.[1];
    expect(para?.content?.[1]).toEqual({ type: "mention", attrs: { code: "p2" } });
    const chip = editor.view.dom.querySelector(".bn-nb-mention")!;
    expect(chip.textContent).toBe("@Jorge");
    act(() => setChipNames({ people: new Map([["p2", "Jorge M."]]), tags: new Map() }));
    expect(chip.textContent).toBe("@Jorge M.");
    expect(view.container.querySelector('[role="listbox"]')).toBeNull();
  });

  it("# lists tags; a click takes one; Escape shuts it for that word and Return types on", async () => {
    await ensureNotebookStrings();
    const editor = makeEditor();
    setChipNames({ people: new Map(), tags: new Map([[9, "trust"]]) });
    const view = render(<InsertMenu editor={editor as never} people={PEOPLE} tags={TAGS} editable />);
    typeIn(editor, "about #t");
    const options = view.container.querySelectorAll('[role="option"]');
    expect([...options].map((o) => o.textContent)).toEqual(["trust"]); // the tag's own pill
    expect(options[0].querySelector(".badge.badge-user")).not.toBeNull(); // the shipped researcher-tag pill
    act(() => {
      fireEvent.mouseDown(options[0]);
    });
    expect(editor.view.dom.querySelector(".bn-nb-tag")!.textContent).toBe("trust"); // a pill, as in Quotes
    typeIn(editor, "/");
    expect(view.container.querySelector('[role="listbox"]')).not.toBeNull();
    expect(key(editor, "Escape")).toBe(true);
    expect(view.container.querySelector('[role="listbox"]')).toBeNull();
    expect(editor.view.dom.getAttribute("aria-activedescendant")).toBeNull();
    // Still that word: "/d" would offer Divider, but it was shut.
    typeIn(editor, "d");
    expect(view.container.querySelector('[role="listbox"]')).toBeNull();
    const lines = editor.state.doc.childCount;
    key(editor, "Enter"); // the editor's own: a new line
    expect(editor.state.doc.childCount).toBe(lines + 1);
  });

  it("People and Tag in the / menu turn it into the @ and # menus", async () => {
    await ensureNotebookStrings();
    const editor = makeEditor();
    const view = render(<InsertMenu editor={editor as never} people={PEOPLE} tags={TAGS} editable />);
    typeIn(editor, "/peo");
    key(editor, "Enter");
    expect(editor.getText()).toMatch(/@$/);
    expect(view.container.querySelector('[role="listbox"]')!.textContent).toContain("María");
    typeIn(editor, " /ta");
    key(editor, "Tab");
    expect(view.container.querySelector('[role="listbox"]')!.textContent).toContain("pricing");
  });

  it("opens on typing only: not when the caret lands after an old trigger, nor on an undo", async () => {
    await ensureNotebookStrings();
    const editor = makeEditor("ask @p");
    const view = render(<InsertMenu editor={editor as never} people={PEOPLE} tags={TAGS} editable />);
    act(() => {
      editor.view.dispatch(editor.state.tr.setSelection(TextSelection.create(editor.state.doc, editor.state.doc.content.size - 1)));
    });
    expect(view.container.querySelector('[role="listbox"]')).toBeNull();
    const lines = editor.state.doc.childCount;
    key(editor, "Enter"); // the researcher's new line, not a chip
    expect(editor.state.doc.childCount).toBe(lines + 1);

    // Choose a row, then undo it: "/di" comes back, the menu doesn't.
    typeIn(editor, "/di");
    act(() => editor.view.dispatch(closeHistory(editor.state.tr)));
    key(editor, "Enter");
    expect(editor.getText()).not.toContain("/di");
    act(() => {
      editor.commands.undo();
    });
    expect(editor.getText()).toContain("/di");
    expect(view.container.querySelector('[role="listbox"]')).toBeNull();
  });

  it("opens the tag list from / Tag at a line's start, where a lone # waits for a heading", async () => {
    // Review, 6 Dec: it typed a bare "#" and opened nothing; a space then made a heading.
    await ensureNotebookStrings();
    const editor = makeEditor();
    const view = render(<InsertMenu editor={editor as never} people={PEOPLE} tags={TAGS} editable />);
    typeIn(editor, "/ta");
    key(editor, "Enter");
    expect(view.container.querySelector('[role="listbox"]')!.textContent).toContain("pricing");
    key(editor, "ArrowDown");
    key(editor, "Enter");
    const chips: string[] = [];
    editor.state.doc.descendants((n) => {
      if (n.type.name === "tag") chips.push(String(n.attrs.tagId));
    });
    expect(chips.length).toBe(1);
    expect(editor.getText()).not.toContain("/");
  });

  it("keeps a full-width mark full-width when a row types it again, so the menu opens mid-sentence", async () => {
    // Review, 6 Dec: "调研／ta" then Tag typed a half-width "#" after "研", which opens nothing.
    await ensureNotebookStrings();
    const editor = makeEditor("调研");
    const view = render(<InsertMenu editor={editor as never} people={PEOPLE} tags={TAGS} editable />);
    typeIn(editor, "／ta");
    key(editor, "Enter");
    expect(editor.getText()).toMatch(/＃$/);
    typeIn(editor, "t");
    expect(view.container.querySelector('[role="listbox"]')!.textContent).toContain("trust");
  });

  it("does not open for a paste or the server's change: Return is a new line", async () => {
    // Review, 6 Dec: a paste ending "#trust", or a server change while the caret
    // sat after "#tr", opened the menu, and Return put in a tag.
    await ensureNotebookStrings();
    const editor = makeEditor("we discussed");
    const view = render(<InsertMenu editor={editor as never} people={PEOPLE} tags={TAGS} editable />);
    const end = () => editor.state.doc.content.size - 1;
    act(() => {
      editor.view.dispatch(
        editor.state.tr.setSelection(TextSelection.create(editor.state.doc, end())).insertText(" #trust").setMeta("uiEvent", "paste"),
      );
    });
    expect(view.container.querySelector('[role="listbox"]')).toBeNull();
    // A change elsewhere on the page (the server's) while the caret rests after it.
    act(() => {
      editor.view.dispatch(editor.state.tr.insertText("X", 11).setMeta(FROM_SERVER, true));
    });
    expect(view.container.querySelector('[role="listbox"]')).toBeNull();
    const lines = editor.state.doc.childCount;
    key(editor, "Enter");
    expect(editor.state.doc.childCount).toBe(lines + 1);
  });

  it("does not open for a change elsewhere on the page while the caret rests after a trigger word", async () => {
    // A card put at the end of the page (no paste, no server mark) reopened it too.
    await ensureNotebookStrings();
    const editor = makeEditor("ask #tr");
    const view = render(<InsertMenu editor={editor as never} people={PEOPLE} tags={TAGS} editable />);
    act(() => {
      editor.view.dispatch(editor.state.tr.setSelection(TextSelection.create(editor.state.doc, editor.state.doc.content.size - 1)));
    });
    expect(view.container.querySelector('[role="listbox"]')).toBeNull();
    act(() => {
      const at = editor.state.doc.content.size;
      editor.view.dispatch(editor.state.tr.insert(at, editor.schema.nodes.paragraph.create(null, editor.schema.text("later"))));
    });
    expect(view.container.querySelector('[role="listbox"]')).toBeNull();
  });

  it("replaces the whole word when the caret was moved back into it", async () => {
    // Review, 6 Dec: "see #trux", ←, Return left "[trust] x".
    await ensureNotebookStrings();
    const editor = makeEditor("see");
    const view = render(<InsertMenu editor={editor as never} people={PEOPLE} tags={TAGS} editable />);
    typeIn(editor, " #trux");
    act(() => {
      const at = editor.state.selection.head - 1;
      editor.view.dispatch(editor.state.tr.setSelection(TextSelection.create(editor.state.doc, at)));
    });
    expect(view.container.querySelector('[role="listbox"]')!.textContent).toContain("trust");
    key(editor, "Enter");
    expect(editor.getText()).not.toContain("x");
    expect(editor.getText()).not.toContain("#tru");
  });

  it("puts nothing in from a click while an input method is composing", async () => {
    await ensureNotebookStrings();
    const editor = makeEditor();
    const view = render(<InsertMenu editor={editor as never} people={PEOPLE} tags={TAGS} editable />);
    typeIn(editor, " @");
    const before = editor.getText();
    Object.defineProperty(editor.view, "composing", { configurable: true, get: () => true });
    act(() => {
      fireEvent.mouseDown(view.container.querySelector('[role="option"]')!);
    });
    expect(editor.getText()).toBe(before);
  });

  it("keeps Escape to itself", async () => {
    await ensureNotebookStrings();
    const editor = makeEditor();
    const host = document.body.appendChild(document.createElement("div"));
    host.appendChild(editor.view.dom); // in the page, as the lens's is, so a key can bubble
    render(<InsertMenu editor={editor as never} people={PEOPLE} tags={TAGS} editable />);
    typeIn(editor, "/");
    let reached = false;
    const app = () => (reached = true);
    document.addEventListener("keydown", app);
    key(editor, "Escape");
    document.removeEventListener("keydown", app);
    expect(reached).toBe(false); // the report's Escape (search, selection) never hears it
    host.remove();
  });

  it("opens above the line at the window's foot, where writing happens", async () => {
    await ensureNotebookStrings();
    const editor = makeEditor();
    const foot = window.innerHeight - 20;
    editor.view.coordsAtPos = () => ({ top: foot, bottom: foot + 16, left: 50, right: 58 });
    const view = render(<InsertMenu editor={editor as never} people={PEOPLE} tags={TAGS} editable />);
    typeIn(editor, "/");
    const menu = view.container.querySelector<HTMLElement>(".bn-nb-insert")!;
    expect(parseFloat(menu.style.top)).toBeLessThan(foot);
  });

  it("takes no row on a page that is only being read", async () => {
    await ensureNotebookStrings();
    const editor = makeEditor();
    const view = render(<InsertMenu editor={editor as never} people={PEOPLE} tags={TAGS} editable />);
    typeIn(editor, "/");
    // Read-only as the lens makes it: the editor and the prop together.
    act(() => editor.setEditable(false, false));
    view.rerender(<InsertMenu editor={editor as never} people={PEOPLE} tags={TAGS} editable={false} />);
    expect(view.container.querySelector('[role="listbox"]')).toBeNull();
    key(editor, "ArrowDown");
    key(editor, "Enter");
    expect(editor.getText()).toMatch(/\/$/); // no row taken, no heading made
    expect(editor.state.doc.child(1).type.name).toBe("paragraph");
  });
});

describe("chips in the page", () => {
  it("survive a cut and paste with their code and id, so the save still goes", () => {
    const editor = makeEditor("Said ");
    act(() => {
      editor.commands.insertContentAt(editor.state.doc.content.size - 1, [
        { type: "mention", attrs: { code: "p2" } },
        { type: "text", text: " " },
        { type: "tag", attrs: { tagId: 9 } },
      ]);
    });
    const html = editor.getHTML();
    const again = makeEditor();
    act(() => {
      again.commands.setContent(html);
    });
    const para = (toServerDoc(again.getJSON() as unknown as NotebookDocNode).content ?? [])[1];
    expect(para.content?.filter((n) => n.type !== "text")).toEqual([
      { type: "mention", attrs: { code: "p2" } },
      { type: "tag", attrs: { tagId: 9 } },
    ]);
  });

  it("read as their names in plain text, never as nothing", () => {
    setChipNames({ people: new Map([["p2", "Jorge"]]), tags: new Map([[9, "trust"]]) });
    const editor = makeEditor("Said ");
    act(() => {
      editor.commands.insertContentAt(editor.state.doc.content.size - 1, [
        { type: "mention", attrs: { code: "p2" } },
        { type: "text", text: " " },
        { type: "tag", attrs: { tagId: 9 } },
      ]);
    });
    expect(editor.getText()).toContain("Said @Jorge #trust");
  });

  it('"# " starting a line makes a heading, as the menu\'s # teaches', () => {
    const editor = makeEditor();
    const at = editor.state.doc.content.size - 1;
    act(() => {
      editor.view.dispatch(editor.state.tr.setSelection(TextSelection.create(editor.state.doc, at)).insertText("#"));
      editor.view.someProp("handleTextInput", (f) => f(editor.view, at + 1, at + 1, " ", () => editor.state.tr));
    });
    expect(editor.getJSON().content?.[1].type).toBe("heading");
  });

  it('"＃ " from a Japanese keyboard makes a heading too', () => {
    const editor = makeEditor();
    const at = editor.state.doc.content.size - 1;
    act(() => {
      editor.view.dispatch(editor.state.tr.setSelection(TextSelection.create(editor.state.doc, at)).insertText("＃"));
      editor.view.someProp("handleTextInput", (f) => f(editor.view, at + 1, at + 1, " ", () => editor.state.tr));
    });
    expect(editor.getJSON().content?.[1].type).toBe("heading");
  });

  it("a tag the codebook no longer has still reads as a tag, never as nothing", () => {
    setChipNames({ people: new Map(), tags: new Map() });
    const editor = makeEditor("Said ");
    act(() => {
      editor.commands.insertContentAt(editor.state.doc.content.size - 1, [{ type: "tag", attrs: { tagId: 404 } }]);
    });
    const chip = editor.view.dom.querySelector(".bn-nb-tag")!;
    expect(chip.textContent).toBe("#");
    // The shipped badge alone: no second chip style competing with it.
    expect(chip.className).toBe("bn-nb-tag badge badge-user");
  });
});

describe("what VoiceOver hears", () => {
  afterEach(() => {
    vi.useRealTimers();
    said.length = 0;
  });

  it("the count of rows the word leaves, once typing settles, as Quotes' search says it", async () => {
    await ensureNotebookStrings();
    const editor = makeEditor("Said ");
    vi.useFakeTimers();
    render(<InsertMenu editor={editor as never} people={PEOPLE} tags={TAGS} editable />);
    typeIn(editor, "@");
    act(() => vi.advanceTimersByTime(MENU_ANNOUNCE_DELAY_MS / 2));
    typeIn(editor, "J"); // still typing: nothing said yet
    act(() => vi.advanceTimersByTime(MENU_ANNOUNCE_DELAY_MS / 2));
    expect(said).toEqual([]);
    act(() => vi.advanceTimersByTime(MENU_ANNOUNCE_DELAY_MS));
    expect(said).toEqual(["1 matching"]); // Jorge
    typeIn(editor, "zz");
    act(() => vi.advanceTimersByTime(MENU_ANNOUNCE_DELAY_MS));
    expect(said).toEqual(["1 matching", "0 matching"]); // nothing left is worth saying too
    typeIn(editor, " "); // the word ended: the menu shut, nothing more is said
    act(() => vi.advanceTimersByTime(MENU_ANNOUNCE_DELAY_MS * 2));
    expect(said).toHaveLength(2);
  });

  it("nothing for a full-width mark that is only punctuation, and Return stays a new line", async () => {
    await ensureNotebookStrings();
    const editor = makeEditor("男性");
    vi.useFakeTimers();
    const view = render(<InsertMenu editor={editor as never} people={PEOPLE} tags={TAGS} editable />);
    typeIn(editor, "／");
    act(() => vi.advanceTimersByTime(MENU_ANNOUNCE_DELAY_MS * 2));
    typeIn(editor, "女性の意見");
    act(() => vi.advanceTimersByTime(MENU_ANNOUNCE_DELAY_MS * 2));
    expect(said).toEqual([]);
    expect(view.container.querySelector('[role="listbox"]')).toBeNull();
    // Return after the mark: a new line, the text kept, no heading made.
    typeIn(editor, "／");
    key(editor, "Enter");
    const blocks = editor.getJSON().content ?? [];
    expect(blocks.map((b) => b.type)).toEqual(["title", "paragraph", "paragraph"]);
    expect(editor.getText()).toContain("男性／女性の意見／");
  });
});

describe("Signals ›", () => {
  const card = (location: string, label: string): SignalDisplay =>
    ({
      key: `theme|${location}|Sentiment`,
      location,
      label,
      group_name: "Sentiment",
      source_type: "theme",
      codebook_id: "sentiment",
      codebook_name: "Emotional signals",
      codebook_colour_set: "",
      participant_ids: [],
      tag_colour_indices: {},
    }) as unknown as SignalDisplay;
  const CARDS = [card("Costs", "frustration"), card("Careers", "hope")];

  it("lists the study's cards by place and label, and hands the chosen one over with the trigger", async () => {
    await ensureNotebookStrings();
    const editor = makeEditor("Before ");
    const chosen: { card: SignalDisplay; range: { from: number; to: number } }[] = [];
    const view = render(
      <InsertMenu
        editor={editor as never}
        people={PEOPLE}
        tags={TAGS}
        signals={CARDS}
        onSignal={(c, range) => chosen.push({ card: c, range })}
        editable
      />,
    );
    typeIn(editor, "/sig");
    const rows = () => [...view.container.querySelectorAll('[role="option"]')].map((o) => o.textContent);
    expect(rows()).toEqual(["›Signals"]);
    act(() => {
      fireEvent.mouseDown(view.container.querySelector('[role="option"]')!);
    });
    expect(rows()).toEqual(["Costs · frustration", "Careers · hope"]);
    typeIn(editor, "car"); // the list narrows by what is typed after the /
    expect(rows()).toEqual(["Careers · hope"]);
    expect(key(editor, "Enter")).toBe(true);
    expect(chosen).toHaveLength(1);
    expect(chosen[0].card.location).toBe("Careers");
    const { from, to } = chosen[0].range;
    expect(editor.state.doc.textBetween(from, to)).toBe("/car");
  });

  it("is not offered without cards", async () => {
    await ensureNotebookStrings();
    const editor = makeEditor("Before ");
    const view = render(<InsertMenu editor={editor as never} people={PEOPLE} tags={TAGS} signals={[]} onSignal={() => {}} editable />);
    typeIn(editor, "/");
    expect([...view.container.querySelectorAll('[role="option"]')].map((o) => o.textContent)).not.toContain("›Signals");
    view.rerender(<InsertMenu editor={editor as never} people={PEOPLE} tags={TAGS} signals={CARDS} onSignal={() => {}} editable />);
    act(() => {
      editor.view.dispatch(editor.state.tr.setMeta("refresh", true));
    });
    expect([...view.container.querySelectorAll('[role="option"]')].map((o) => o.textContent)).toContain("›Signals");
  });

  it("a / dismissed and typed again in the same place starts at the top level", async () => {
    await ensureNotebookStrings();
    const editor = makeEditor("Before ");
    document.body.append(editor.view.dom);
    const view = render(
      <InsertMenu editor={editor as never} people={PEOPLE} tags={TAGS} signals={CARDS} onSignal={() => {}} editable />,
    );
    typeIn(editor, "/sig");
    act(() => {
      fireEvent.mouseDown(view.container.querySelector('[role="option"]')!);
    });
    expect(view.container.querySelector('[role="option"]')!.textContent).toBe("Costs · frustration");
    key(editor, "Escape");
    // Back over the / and type it again: the same place, a new menu.
    act(() => {
      const end = editor.state.doc.content.size - 1;
      editor.view.dispatch(editor.state.tr.delete(end - 1, end));
    });
    typeIn(editor, "/");
    expect([...view.container.querySelectorAll('[role="option"]')].map((o) => o.textContent)).toContain("#Heading");
    editor.view.dom.remove();
  });

  it("a new trigger typed from inside the card list starts at the top level", async () => {
    await ensureNotebookStrings();
    const editor = makeEditor("Before ");
    const view = render(
      <InsertMenu editor={editor as never} people={PEOPLE} tags={TAGS} signals={CARDS} onSignal={() => {}} editable />,
    );
    typeIn(editor, "/sig");
    act(() => {
      fireEvent.mouseDown(view.container.querySelector('[role="option"]')!);
    });
    // A full-width ／ and a word open a new menu with no gap: the old one never closed.
    typeIn(editor, "\uff0fh");
    const rows = [...view.container.querySelectorAll('[role="option"]')].map((o) => o.textContent);
    expect(rows).toContain("#Heading");
    expect(rows).not.toContain("Careers · hope");
  });

  it("closes the card list with the menu: a later / starts at the top level", async () => {
    await ensureNotebookStrings();
    const editor = makeEditor("Before ");
    const view = render(
      <InsertMenu editor={editor as never} people={PEOPLE} tags={TAGS} signals={CARDS} onSignal={() => {}} editable />,
    );
    typeIn(editor, "/sig");
    act(() => {
      fireEvent.mouseDown(view.container.querySelector('[role="option"]')!);
    });
    typeIn(editor, " "); // the word ends: the menu shuts
    typeIn(editor, "/");
    expect([...view.container.querySelectorAll('[role="option"]')].map((o) => o.textContent)).toContain("#Heading");
  });
});

describe("the menu in its places", () => {
  it("opens after a soft line break, as after a space", () => {
    const editor = makeEditor();
    act(() => {
      editor.commands.setContent({
        type: "doc",
        content: [
          { type: "title", content: [{ type: "text", text: "Findings" }] },
          { type: "paragraph", content: [{ type: "text", text: "line" }, { type: "hardBreak" }, { type: "text", text: "@p" }] },
        ],
      });
      editor.view.dispatch(editor.state.tr.setSelection(TextSelection.create(editor.state.doc, editor.state.doc.content.size - 1)));
    });
    expect(triggerAt(editor.state)).toMatchObject({ kind: "@", query: "p" });
  });

  it("offers no Heading or Divider inside a list, where neither fits", async () => {
    await ensureNotebookStrings();
    const editor = makeEditor();
    act(() => {
      editor.commands.setContent({
        type: "doc",
        content: [
          { type: "title", content: [{ type: "text", text: "Findings" }] },
          { type: "bulletList", content: [{ type: "listItem", content: [{ type: "paragraph" }] }] },
        ],
      });
    });
    const signals = [{ key: "k", location: "Costs", label: "x", codebook_id: "c" }] as unknown as SignalDisplay[];
    const view = render(
      <InsertMenu editor={editor as never} people={PEOPLE} tags={TAGS} signals={signals} onSignal={() => {}} editable />,
    );
    typeIn(editor, "/");
    // A signal card is a block of its own, as a divider is: not inside a list.
    expect([...view.container.querySelectorAll('[role="option"]')].map((r) => r.textContent)).toEqual(["@People", "#Tag"]);
  });

  it("names each role's people as a group of the list, for VoiceOver", async () => {
    await ensureNotebookStrings();
    const editor = makeEditor();
    const view = render(<InsertMenu editor={editor as never} people={PEOPLE} tags={TAGS} editable />);
    typeIn(editor, "@");
    const groups = [...view.container.querySelectorAll('[role="group"]')];
    const name = (g: Element) => document.getElementById(g.getAttribute("aria-labelledby")!)?.textContent;
    expect(groups.map(name)).toEqual(["Participants", "Moderators"]);
    expect(groups[0].querySelectorAll('[role="option"]')).toHaveLength(2);
    expect(view.container.querySelector('[role="option"]')!.getAttribute("aria-label")).toBe("p1 María");
    // The shipped person badge, in a row of its own layout (in the glyph column it was clipped).
    const first = view.container.querySelector('[role="option"]')!;
    expect(first.querySelector(".bn-person-badge")).not.toBeNull();
    expect(first.classList.contains("bn-nb-insert-drawn")).toBe(true);
  });
});
