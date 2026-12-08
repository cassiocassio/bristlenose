/**
 * The right-click menu on the notebook's blocks: one list, built here from what
 * is picked, and drawn twice (docs/mockups/notebook-block-menus.html, ruled
 * 7 Dec 2026). The Mac app draws it with AppKit from the page's context
 * target; the browser draws it in the page (BlockMenuPanel.tsx). Neither decides
 * what is in it, so the two cannot drift.
 *
 * The rules every menu follows:
 * 1. One order of groups: the clipboard, arranging, the quote, where it came
 *    from, writing, removing. A group that doesn't apply is left out, never
 *    greyed; so is an item that would do nothing (Move Up at the top).
 * 2. With several blocks picked, an item shows when it acts on at least one of
 *    them, and counts what it acts on ("Star 2 Quotes"), as the Quotes menu
 *    does. Anything that needs one place (the transcript, Insert…) goes.
 * 3. Gaps change nothing but Move, which gathers (§9 #5 (a)).
 * 4. A page only being read offers nothing that changes it.
 */

/** One picked block, as far as its menu cares. */
export interface BlockFacts {
  /** `quote` and `signal` are cards; `text` a paragraph, `heading` a heading;
   *  `other` takes the text menu without Heading (a list, a divider, a quote
   *  card that is loading, hidden or gone). */
  kind: "text" | "heading" | "quote" | "signal" | "other";
  /** A quote: starred now. */
  starred?: boolean;
  /** A quote with a recording: whether its clip is open. Absent with none. */
  clip?: "open" | "closed";
  /** A quote: it has a transcript to show it in. */
  transcript?: boolean;
}

/** What each item does. The words are each renderer's, by key (`blockMenuKey`). */
export type BlockCommand =
  | "cut"
  | "copy"
  | "copyAsMarkdown"
  | "copyQuotes"
  | "paste"
  | "moveUp"
  | "moveDown"
  | "star"
  | "toggleClip"
  | "showInTranscript"
  | "openTranscriptInNewWindow"
  | "showInQuotes"
  | "showInSignals"
  | "heading"
  | "insert"
  | "remove"
  | "delete";

export interface BlockMenuItem {
  command: BlockCommand;
  /** How many it acts on, where the words count ("Star 3 Quotes"). */
  count?: number;
  /** The other state's words: Unstar, Hide Clip; Heading wears its tick. */
  on?: boolean;
}

export type BlockMenu = BlockMenuItem[][];

export interface BlockMenuCan {
  /** The page can be changed (not a window only reading it). */
  edit: boolean;
  /** Move Up and Move Down would move something (moveBlockBy is not null). */
  moveUp: boolean;
  moveDown: boolean;
}

export function blockMenu(blocks: readonly BlockFacts[], can: BlockMenuCan): BlockMenu {
  if (!blocks.length) return [];
  const one = blocks.length === 1 ? blocks[0] : null;
  const quotes = blocks.filter((b) => b.kind === "quote");
  const edit = can.edit;
  const groups: BlockMenu = [];
  const push = (...items: (BlockMenuItem | false | undefined)[]) => {
    const group = items.filter((i): i is BlockMenuItem => !!i);
    if (group.length) groups.push(group);
  };

  // The clipboard. Copy carries the blocks; Copy as Markdown the export's
  // Markdown of them (owner, 8 Dec 2026); Copy Quote(s) is the house plain
  // line for Slack or email, for the quotes among them.
  push(
    edit && { command: "cut" },
    { command: "copy" },
    { command: "copyAsMarkdown" },
    quotes.length > 0 && { command: "copyQuotes", count: quotes.length },
    edit && { command: "paste" },
  );

  // Arranging.
  push(
    edit && can.moveUp && { command: "moveUp", count: blocks.length },
    edit && can.moveDown && { command: "moveDown", count: blocks.length },
  );

  // The quote. Star says Unstar when every quote it acts on is starred, by the
  // one rule every surface uses (starActionIsUnstar).
  if (quotes.length) {
    const unstar = quotes.every((q) => q.starred);
    push(
      { command: "star", count: one ? undefined : quotes.length, on: unstar },
      one?.clip && { command: "toggleClip", on: one.clip === "open" },
    );
  }

  // Where it came from: one block only.
  if (one?.kind === "quote") {
    push(
      one.transcript && { command: "showInTranscript" },
      one.transcript && { command: "openTranscriptInNewWindow" },
      { command: "showInQuotes" },
    );
  }
  if (one?.kind === "signal") push({ command: "showInSignals" });

  // Writing: one block only. Heading for a paragraph or heading (ticked there).
  if (one && edit) {
    const words = one.kind === "text" || one.kind === "heading";
    push(words && { command: "heading", on: one.kind === "heading" }, { command: "insert" });
  }

  // Removing. A card leaves the notebook and stays in Quotes or Signals, so
  // its verb is Remove; once writing is picked it is the Mac's Delete.
  if (edit) {
    const cards = blocks.every((b) => b.kind === "quote" || b.kind === "signal");
    if (one && cards) push({ command: "remove" });
    else if (!one && blocks.every((b) => b.kind === "quote")) push({ command: "remove", count: blocks.length });
    else push({ command: "delete" });
  }
  return groups;
}

/** Where each item's words are, as `[key, count]` for the locale files (the
 *  namespaced keys both I18n.swift and i18next read). A count means a plural
 *  key: `_one` / `_other`. Only `notebook` and `common`: a browser never loads
 *  the Mac's `desktop` strings, so the card menu's words the block menu reuses
 *  (Star, Copy Quote, the transcript pair, Show in Quotes) have copies under
 *  `notebook.blockMenu`, each language's own words for them. */
export function blockMenuKey(item: BlockMenuItem): [string, number | undefined] {
  const n = item.count;
  switch (item.command) {
    case "cut":
      return ["notebook.blockMenu.cut", undefined];
    case "copy":
      return ["notebook.blockMenu.copy", undefined];
    case "copyAsMarkdown":
      return ["notebook.blockMenu.copyAsMarkdown", undefined];
    case "paste":
      return ["notebook.blockMenu.paste", undefined];
    case "delete":
      return ["notebook.blockMenu.delete", undefined];
    case "copyQuotes":
      return n && n > 1 ? ["common.export.copyQuotesCount", n] : ["notebook.blockMenu.copyQuote", undefined];
    case "moveUp":
      return n && n > 1 ? ["notebook.blockMenu.moveBlocksUp", undefined] : ["notebook.format.moveBlockUp", undefined];
    case "moveDown":
      return n && n > 1
        ? ["notebook.blockMenu.moveBlocksDown", undefined]
        : ["notebook.format.moveBlockDown", undefined];
    case "star": {
      const verb = item.on ? "unstar" : "star";
      return n ? [`notebook.blockMenu.${verb}Count`, n] : [`notebook.blockMenu.${verb}`, undefined];
    }
    case "toggleClip":
      return [item.on ? "notebook.hideClip" : "notebook.showClip", undefined];
    case "showInTranscript":
      return ["notebook.blockMenu.showInTranscript", undefined];
    case "openTranscriptInNewWindow":
      return ["notebook.blockMenu.openTranscriptInNewWindow", undefined];
    case "showInQuotes":
      return ["notebook.blockMenu.showInQuotes", undefined];
    case "showInSignals":
      return ["notebook.blockMenu.showInSignals", undefined];
    case "heading":
      return ["notebook.format.heading", undefined];
    case "insert":
      return ["notebook.insert.menuItem", undefined];
    case "remove":
      return n ? ["notebook.blockMenu.removeQuotesFromNotebook", n] : ["notebook.removeFromNotebook", undefined];
  }
}

/** Whether an item wears a tick: only Heading, on a heading. `on` says Unstar
 *  and Hide Clip too, but those say it in their words (`blockMenuKey`). */
export const blockMenuChecked = (item: BlockMenuItem) => item.command === "heading" && Boolean(item.on);

/** The menu as the right-click message carries it to the Mac app: each item
 *  with its words' key and its tick, so the app draws exactly what the browser does. */
export function blockMenuWire(menu: BlockMenu): { command: BlockCommand; key: string; count?: number; checked?: boolean }[][] {
  return menu.map((g) =>
    g.map((item) => {
      const [key, count] = blockMenuKey(item);
      return {
        command: item.command,
        key,
        ...(count !== undefined ? { count } : {}),
        ...(blockMenuChecked(item) ? { checked: true } : {}),
      };
    }),
  );
}
