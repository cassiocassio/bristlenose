/**
 * The block menu's list (docs/mockups/notebook-block-menus.html, ruled 7 Dec
 * 2026): each frame of the mockup, as the list the page builds. What a
 * researcher would notice: an item that does nothing, a count that counts the
 * wrong blocks, Remove where writing would be deleted, or a menu that changes
 * a page they are only reading.
 */

import { describe, expect, it } from "vitest";
import { blockMenu, blockMenuKey, type BlockFacts, type BlockMenu } from "./blockMenu";

const can = { edit: true, moveUp: true, moveDown: true };
const text: BlockFacts = { kind: "text" };
const heading: BlockFacts = { kind: "heading" };
const quote: BlockFacts = { kind: "quote", starred: false, clip: "closed", transcript: true };
const starredQuote: BlockFacts = { ...quote, starred: true };
const signal: BlockFacts = { kind: "signal" };

/** The menu as the mockup writes it: groups split by " | ", counts and states in brackets. */
const words = (menu: BlockMenu) =>
  menu
    .map((g) =>
      g
        .map((i) => i.command + (i.count ? `(${i.count})` : "") + (i.on ? "*" : ""))
        .join(" "),
    )
    .join(" | ");

describe("the block menu's list", () => {
  it("one text block: the clipboard, Move, Heading and Insert…, Delete", () => {
    expect(words(blockMenu([text], can))).toBe(
      "cut copy copyAsMarkdown paste | moveUp(1) moveDown(1) | heading insert | delete",
    );
    // On a heading, Heading wears its tick (and turns it back into a paragraph).
    expect(words(blockMenu([heading], can))).toContain("heading* insert");
  });

  it("one quote: today's card items, its clip, its places, and Remove from Notebook", () => {
    expect(words(blockMenu([quote], can))).toBe(
      "cut copy copyAsMarkdown copyQuotes(1) paste | moveUp(1) moveDown(1) | star toggleClip | " +
        "showInTranscript openTranscriptInNewWindow showInQuotes | insert | remove",
    );
    // Starred, clip open: Unstar and Hide Clip. No recording: no clip item.
    expect(words(blockMenu([{ ...starredQuote, clip: "open" }], can))).toContain("star* toggleClip*");
    expect(words(blockMenu([{ ...quote, clip: undefined }], can))).toContain("| star |");
  });

  it("one signal: no Star and no Copy Quote, Show in Signals, Remove from Notebook", () => {
    expect(words(blockMenu([signal], can))).toBe(
      "cut copy copyAsMarkdown paste | moveUp(1) moveDown(1) | showInSignals | insert | remove",
    );
  });

  it("several quotes: counted, and nothing that needs one place", () => {
    expect(words(blockMenu([quote, quote, starredQuote], can))).toBe(
      "cut copy copyAsMarkdown copyQuotes(3) paste | moveUp(3) moveDown(3) | star(3) | remove(3)",
    );
    // Unstar only when every one is starred.
    expect(words(blockMenu([starredQuote, starredQuote], can))).toContain("star(2)*");
  });

  it("mixed: items count only the quotes they act on, and the last item is Delete", () => {
    expect(words(blockMenu([heading, text, quote, quote], can))).toBe(
      "cut copy copyAsMarkdown copyQuotes(2) paste | moveUp(4) moveDown(4) | star(2) | delete",
    );
    // Cards that are not all quotes are not "Quotes": Delete.
    expect(words(blockMenu([quote, signal], can))).toMatch(/\| delete$/);
  });

  it("leaves out a Move that would do nothing, never greys it", () => {
    expect(words(blockMenu([text], { ...can, moveUp: false }))).toContain("| moveDown(1) |");
    expect(words(blockMenu([text], { ...can, moveUp: false, moveDown: false }))).toBe(
      "cut copy copyAsMarkdown paste | heading insert | delete",
    );
  });

  it("on a page only being read: nothing that changes it", () => {
    expect(words(blockMenu([quote], { ...can, edit: false }))).toBe(
      // Show Clip stays: the card offers it to a reader too.
      "copy copyAsMarkdown copyQuotes(1) | star toggleClip | showInTranscript openTranscriptInNewWindow showInQuotes",
    );
    expect(words(blockMenu([text, text], { ...can, edit: false }))).toBe("copy copyAsMarkdown");
  });
});

describe("the block menu's words", () => {
  it("reuse the shipped keys, and count with plural keys where the item counts", () => {
    expect(blockMenuKey({ command: "copyQuotes", count: 1 })).toEqual(["notebook.blockMenu.copyQuote", undefined]);
    expect(blockMenuKey({ command: "copyQuotes", count: 2 })).toEqual(["common.export.copyQuotesCount", 2]);
    expect(blockMenuKey({ command: "moveUp", count: 1 })).toEqual(["notebook.format.moveBlockUp", undefined]);
    expect(blockMenuKey({ command: "moveUp", count: 3 })).toEqual(["notebook.blockMenu.moveBlocksUp", undefined]);
    expect(blockMenuKey({ command: "star", on: true })).toEqual(["notebook.blockMenu.unstar", undefined]);
    expect(blockMenuKey({ command: "star", count: 2 })).toEqual(["notebook.blockMenu.starCount", 2]);
    expect(blockMenuKey({ command: "remove" })).toEqual(["notebook.removeFromNotebook", undefined]);
    expect(blockMenuKey({ command: "remove", count: 3 })).toEqual(["notebook.blockMenu.removeQuotesFromNotebook", 3]);
  });
});

describe("every key the menu names is in the English locale files", () => {
  it("resolves each item's words, singular or plural", async () => {
    const files = import.meta.glob<{ default: Record<string, unknown> }>("../../../../bristlenose/locales/en/{notebook,common}.json", { eager: true });
    const ns = (name: string) => Object.entries(files).find(([path]) => path.endsWith(`/${name}.json`))![1].default;
    const look = (key: string) => {
      const [space, ...rest] = key.split(".");
      return rest.reduce<unknown>((d, k) => (d as Record<string, unknown> | undefined)?.[k], ns(space));
    };
    const all = blockMenu([{ kind: "heading" }], can).flat()
      .concat(blockMenu([quote], can).flat(), blockMenu([quote, quote], can).flat(), blockMenu([starredQuote, starredQuote], can).flat())
      .concat(blockMenu([text, quote], can).flat(), blockMenu([{ ...quote, clip: "open" }], can).flat());
    for (const item of all) {
      const [key, count] = blockMenuKey(item);
      if (count === undefined) expect(look(key), key).toEqual(expect.any(String));
      else expect([look(`${key}_one`), look(`${key}_other`)], key).toEqual([expect.any(String), expect.any(String)]);
    }
  });
});
