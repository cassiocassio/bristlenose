/**
 * The insert menu (docs/design-notebook.md §9.2, §9.3; the mockup's `/`, `@`
 * and `#` popover): typed at the start of a word in the page's text.
 *
 * - `/` offers Heading, People ›, Tag ›, Divider and Signals ›. People and
 *   Tag turn the menu into the `@` and `#` ones, as typing them would;
 *   Signals lists the study's cards and places the chosen one.
 * - `@` lists the study's people, participants then moderators then
 *   observers, and puts a person chip in.
 * - `#` lists the codebook's tags and puts a tag chip in. A lone `#` at the
 *   start of a line waits for the next character: "# " makes a heading.
 *
 * Typing after the trigger filters; ↑/↓ choose, Return or Tab takes it,
 * Escape closes it for that word. The editor keeps the keyboard throughout
 * (`aria-activedescendant` names the row). Not in the title. Screens › waits
 * for screens (§17 question 3).
 */

import { useEffect, useMemo, useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { NOTEBOOK_STRINGS } from "./notebookStrings";
import { Extension, textblockTypeInputRule, type Editor } from "@tiptap/core";
import { Plugin, PluginKey, TextSelection, type EditorState, type Transaction } from "@tiptap/pm/state";
import { Decoration, DecorationSet } from "@tiptap/pm/view";
import "./insert-menu.css";
import { PersonBadge } from "../../components/PersonBadge";
import type { SignalDisplay } from "./notebookApi";
import { announce } from "../../utils/announce";
import { FROM_SERVER } from "./evidence";

export type TriggerKind = "/" | "@" | "#";

export interface Trigger {
  kind: TriggerKind;
  query: string;
  /** Where the trigger character is, and the caret. */
  from: number;
  to: number;
  /** In a list item: no Heading or Divider (they don't fit inside a list). */
  inList: boolean;
  /** A full-width mark straight after another character: shown only while
   *  something matches, as it is often plain punctuation ("男性／女性"). */
  loose?: boolean;
  /** Opened by the gutter's + on an empty line, with nothing typed. */
  opened?: boolean;
  /** Typed as a full-width mark (／＠＃): a row that types a mark again keeps
   *  the width, or after a Chinese or Japanese character it opens nothing. */
  wide?: boolean;
}

/** Full-width forms, as a Japanese or Chinese keyboard types them. */
const WIDE: Record<string, TriggerKind> = { "\uff0f": "/", "\uff20": "@", "\uff03": "#" };

/** Did this transaction change the document where the caret is, as typing
 *  does (the change ends at the caret, or a wrapper it made holds it)? A change
 *  elsewhere on the page, the server's say, does not. */
function changedAtCaret(tr: Transaction): boolean {
  const head = tr.selection.head;
  let hit = false;
  tr.mapping.maps.forEach((map, i) => {
    const later = tr.mapping.slice(i + 1);
    map.forEach((_oldStart, _oldEnd, newStart, newEnd) => {
      if (later.map(newStart, -1) <= head && head <= later.map(newEnd)) hit = true;
    });
  });
  return hit;
}

/** The trigger the caret is in, if any. */
export function triggerAt(state: EditorState): Trigger | null {
  const sel = state.selection;
  if (!(sel instanceof TextSelection) || !sel.empty) return null;
  const $c = sel.$from;
  if (!$c.parent.isTextblock || $c.parent.type.name === "title") return null;
  // A soft line break starts a word as a space does; a chip doesn't.
  const before = $c.parent.textBetween(0, $c.parentOffset, undefined, (leaf) =>
    leaf.type.name === "hardBreak" ? "\n" : "\ufffc",
  );
  // A half-width mark starts a word; a full-width one opens the menu after
  // any character, as Chinese and Japanese are written without spaces.
  const m = /(?:(?:^|[\s\u00a0])([/@#])|([\uff0f\uff20\uff03]))([^\s\u00a0\ufffc/@#\uff0f\uff20\uff03]*)$/.exec(before);
  if (!m) return null;
  const mark = m[1] ?? m[2];
  const kind = WIDE[mark] ?? (mark as TriggerKind);
  // "# " at the start of a line makes a heading: wait for the next character.
  if (kind === "#" && m[3] === "" && before.trim() === mark) return null;
  const length = 1 + m[3].length;
  // Mid-sentence, a full-width mark opens the menu only once a word follows
  // it: "男性／" then Return is a new line, not a heading (review).
  const prev = before[before.length - length - 1];
  const loose = m[2] !== undefined && prev !== undefined && !/[\s\u00a0]/.test(prev);
  if (loose && m[3] === "") return null;
  // The word runs on past the caret when it was moved back into it (to fix a
  // typo, say): a row then replaces all of it, not only what is before the
  // caret (review, 6 Dec: "see #trux", ←, Return left "[trust] x").
  const after = $c.parent.textBetween($c.parentOffset, $c.parent.content.size, undefined, "\ufffc");
  const rest = /^[^\s\u00a0\ufffc/@#\uff0f\uff20\uff03]*/.exec(after)?.[0].length ?? 0;
  return {
    kind, query: m[3], from: $c.pos - length, to: $c.pos + rest, inList: $c.depth > 1,
    ...(loose ? { loose } : {}),
    ...(m[2] !== undefined ? { wide: true } : {}),
  };
}

interface MenuState {
  trigger: Trigger | null;
  /** The trigger closed with Escape: shut until the caret leaves that word. */
  dismissedAt: number | null;
  /** The empty line the gutter's + started (its position): the menu is open on
   *  it with no "/" typed, and a grey "/" hints at it (owner, 6 Dec: a "/" put
   *  in the text stayed there when the researcher just typed). Ends at the
   *  first character, when the line is no longer empty or loses the caret. */
  opened: number | null;
}

/** Transaction meta: the gutter's + opened the menu on the empty line at `open`. */
export const OPEN_MENU = "bnOpenInsertMenu";

export const insertKey = new PluginKey<MenuState>("bnInsertMenu");

/** What the open menu does with the keys the editor hears (set by the menu). */
interface Controller {
  move: (by: number) => void;
  choose: () => boolean;
}
let controller: Controller | null = null;

export const InsertMenuExt = Extension.create({
  name: "bnInsertMenu",
  // "# " starting a line makes a heading, as the menu's # glyph teaches (the
  // schema's only heading is level 2, whose own rule wants "## ").
  addInputRules() {
    const heading = this.editor.schema.nodes.heading;
    return heading ? [textblockTypeInputRule({ find: /^[#\uff03]\s$/, type: heading, getAttributes: { level: 2 } })] : [];
  },
  priority: 1002, // its keys before the block selection's and the editor's
  addProseMirrorPlugins() {
    return [
      new Plugin<MenuState>({
        key: insertKey,
        state: {
          init: () => ({ trigger: null, dismissedAt: null, opened: null }),
          apply: (tr, prev, _old, next) => {
            const dismiss = tr.getMeta(insertKey) as { dismiss: number } | undefined;
            const found = triggerAt(next);
            const mappedDismissal = prev.dismissedAt === null ? null : tr.mapping.map(prev.dismissedAt);
            const dismissedAt = dismiss ? dismiss.dismiss : found && mappedDismissal === found.from ? mappedDismissal : null;
            // Opened by the +: holds while its line is empty and has the caret.
            const asked = tr.getMeta(OPEN_MENU) as number | undefined;
            let opened = asked ?? (prev.opened === null ? null : tr.mapping.map(prev.opened));
            const $c = next.selection.$from;
            // Only on an empty plain line: a row that turns it into a heading
            // ends it (review: the menu stayed open on the heading).
            if (
              opened !== null &&
              (dismiss || !next.selection.empty || $c.depth < 1 || $c.before($c.depth) !== opened ||
                $c.parent.type.name !== "paragraph" || $c.parent.content.size > 0)
            ) {
              opened = null;
            }
            if (!found && opened !== null) {
              const at = $c.pos;
              return {
                trigger: { kind: "/", query: "", from: at, to: at, inList: $c.depth > 1, opened: true },
                dismissedAt,
                opened,
              };
            }
            if (!found || found.from === dismissedAt) return { trigger: null, dismissedAt, opened: null };
            // It opens on typing only: not when the caret lands after an old "@p"
            // or an undo brings one back (review: Return then took a row); nor
            // on a paste or drop that ends in "#trust", the server's change, or a
            // block moved elsewhere, all of which left Return taking a row
            // (review, 6 Dec). Typing is a change that ends at the caret.
            const ui = tr.getMeta("uiEvent");
            const typed =
              tr.docChanged &&
              tr.getMeta("history$") === undefined &&
              ui !== "paste" &&
              ui !== "drop" &&
              !tr.getMeta(FROM_SERVER) &&
              changedAtCaret(tr);
            const stillOpen = prev.trigger !== null && tr.mapping.map(prev.trigger.from) === found.from;
            return { trigger: typed || stillOpen ? found : null, dismissedAt, opened: null };
          },
        },
        props: {
          // A grey "/" on the line the + started: a hint that a command can be
          // typed, never text (owner, 6 Dec). A class, so it never contends
          // with the Placeholder's own attribute (insert-menu.css draws it).
          decorations: (state) => {
            const at = insertKey.getState(state)?.opened;
            const line = at == null ? null : state.doc.nodeAt(at);
            if (at == null || !line) return null;
            return DecorationSet.create(state.doc, [Decoration.node(at, at + line.nodeSize, { class: "bn-nb-slash-hint" })]);
          },
          handleKeyDown: (view, event) => {
            const menu = insertKey.getState(view.state);
            if (!menu?.trigger || !controller || event.metaKey || event.ctrlKey || event.altKey) return false;
            if ((event.key === "ArrowDown" || event.key === "ArrowUp") && !event.shiftKey) {
              controller.move(event.key === "ArrowDown" ? 1 : -1);
              return true;
            }
            if ((event.key === "Enter" || event.key === "Tab") && !event.shiftKey) return controller.choose();
            if (event.key === "Escape") {
              // The menu's alone: not also the report's Escape (search, selection…).
              event.stopPropagation();
              view.dispatch(view.state.tr.setMeta(insertKey, { dismiss: menu.trigger.from }));
              return true;
            }
            return false;
          },
        },
      }),
    ];
  },
});

export interface Person {
  code: string;
  name: string;
  role: "participant" | "moderator" | "observer";
}

export interface TagItem {
  id: number;
  name: string;
  /** Its group's tint (getTagBg), for the shipped badge. */
  bg?: string;
}

interface Row {
  key: string;
  face: ReactNode;
  label: string;
  /** A heading row above this one: the people's role groups. */
  group?: string;
  /** What VoiceOver reads, where the face carries meaning (a speaker's code). */
  spoken?: string;
  /** Drawn in place of face and label: a person badge, a tag pill. */
  drawn?: ReactNode;
  run: () => void;
}

const ROLE_ORDER: Person["role"][] = ["participant", "moderator", "observer"];

/** Long enough that typing a word says one count, not one per letter. */
export const MENU_ANNOUNCE_DELAY_MS = 500;

/** The menu, drawn under the trigger while the caret is in one. */
export function InsertMenu({
  editor,
  people,
  tags,
  signals = [],
  onSignal,
  editable,
}: {
  editor: Editor;
  people: Person[];
  tags: TagItem[];
  /** The study's signal cards, for Signals › (§9.2). */
  signals?: SignalDisplay[];
  /** Put a card where the trigger is (the lens makes its block and places it). */
  onSignal?: (card: SignalDisplay, range: { from: number; to: number }) => void;
  editable: boolean;
}) {
  const { t } = useTranslation("notebook", NOTEBOOK_STRINGS);
  const [menu, setMenu] = useState<Trigger | null>(null);
  // A row's list (Signals ›, and from the +'s line People and Tag): the trigger
  // it was chosen on shows that list; any other trigger closes it.
  // `opened` is whether it was chosen in the +'s menu: a "/" typed there
  // afterwards is a new menu, whose own rows show (review, 6 Dec).
  const [sub, setSub] = useState<{ from: number; list: "signals" | "@" | "#"; opened: boolean } | null>(null);
  // The row it would take, for this menu and query: a new query starts at the top.
  const [choice, setChoice] = useState<{ of: string; index: number }>({ of: "", index: 0 });

  useEffect(() => {
    const read = () => {
      const trigger = editor.isEditable ? (insertKey.getState(editor.state)?.trigger ?? null) : null;
      setMenu(trigger);
      if (!trigger) setSub(null);
    };
    // Fixed under its trigger: drawn again as the page scrolls or the window resizes.
    const redraw = () => setMenu((m) => (m ? { ...m } : m));
    editor.on("transaction", read);
    window.addEventListener("scroll", redraw, true);
    window.addEventListener("resize", redraw);
    return () => {
      editor.off("transaction", read);
      window.removeEventListener("scroll", redraw, true);
      window.removeEventListener("resize", redraw);
    };
  }, [editor]);

  const subList =
    menu !== null && menu.kind === "/" && sub?.from === menu.from && sub.opened === Boolean(menu.opened) ? sub.list : null;
  const inSignals = subList === "signals";
  // Which list the rows are: a sub-list chosen on this trigger, or its own.
  const list = subList ?? menu?.kind ?? "/";
  const of = menu ? `${menu.kind}${subList ?? ""}${menu.query}` : "";
  // The +'s untouched line has no row chosen until an arrow is pressed: its
  // Return is a new line, as on any empty line (the researcher may just write).
  const none = menu?.opened === true && subList === null ? -1 : 0;
  const active = choice.of === of ? choice.index : none;
  const setActive = (next: number | ((a: number) => number)) =>
    setChoice((c) => ({ of, index: typeof next === "function" ? next(c.of === of ? c.index : none) : next }));

  const rows = useMemo<Row[]>(() => {
    if (!menu) return [];
    const q = menu.query.toLowerCase();
    const has = (s: string) => s.toLowerCase().includes(q);
    const replace = () => editor.chain().focus(null, { scrollIntoView: false }).deleteRange({ from: menu.from, to: menu.to });
    // A mark typed again keeps the trigger's width (review, 6 Dec: a half-width
    // "#" after "调研" opens nothing).
    const mark = (k: TriggerKind) => (menu.wide ? { "/": "\uff0f", "@": "\uff20", "#": "\uff03" }[k] : k);
    const retype = (to: TriggerKind) => () =>
      editor.chain().focus(null, { scrollIntoView: false }).insertContentAt({ from: menu.from, to: menu.to }, mark(to)).run();
    // From the +'s line, a row opens its list in place: nothing is typed, so
    // nothing is left behind if the list is closed (review).
    const open = (to: "signals" | "@" | "#") => () => setSub({ from: menu.from, list: to, opened: Boolean(menu.opened) });
    // A lone "#" at a line's start waits for "# " (a heading) and opens no menu,
    // so Tag there opens its list in place on the "/", as Signals does (review).
    const atLineStart = editor.state.doc.resolve(menu.from).parentOffset === 0;
    const tagRow = menu.opened
      ? open("#")
      : atLineStart
        ? () => {
            setSub({ from: menu.from, list: "#", opened: false });
            retype("/")();
          }
        : retype("#");
    if (inSignals) {
      // A card by its place, as the Signals lens heads it, then its label.
      return signals
        .filter((s) => has(`${s.location} ${s.label || s.group_name}`))
        // Two places can share a label within a codebook, and so a key: the
        // row's key also carries its position (the reference still names one).
        .map((s, k) => ({
          key: `s-${k}-${s.codebook_id}-${s.key}`,
          face: "",
          label: `${s.location} · ${s.label || s.group_name}`,
          run: () => onSignal?.(s, { from: menu.from, to: menu.to }),
        }));
    }
    if (list === "/") {
      const out: Row[] = [
        { key: "heading", face: "#", label: t("format.heading"), run: () => replace().setNode("heading", { level: 2 }).run() },
        { key: "people", face: "@", label: t("common:search.suggest.people"), run: menu.opened ? open("@") : retype("@") },
        { key: "tag", face: "#", label: t("insert.tag"), run: tagRow },
        { key: "divider", face: "—", label: t("insert.divider"), run: () => replace().setHorizontalRule().run() },
        ...(signals.length && onSignal
          ? [
              {
                key: "signals",
                face: "›",
                label: t("common:nav.signals"),
                run: () => {
                  if (menu.opened) return open("signals")();
                  setSub({ from: menu.from, list: "signals", opened: false });
                  retype("/")();
                },
              },
            ]
          : []),
      ].filter((r) => !menu.inList || (r.key !== "heading" && r.key !== "divider" && r.key !== "signals")); // a list holds none of them (review)
      // Four fixed rows: a word starting with what was typed ("di" is Divider,
      // not heaDIng).
      return out.filter((r) => r.label.toLowerCase().split(/\s+/).some((w) => w.startsWith(q)));
    }
    if (list === "@") {
      const groups: Record<Person["role"], string> = {
        participant: t("common:dashboard.colParticipants"),
        moderator: t("common:transcript.moderators"),
        observer: t("common:transcript.observers"),
      };
      const out: Row[] = [];
      for (const role of ROLE_ORDER) {
        const mine = people.filter((p) => p.role === role && has(`${p.code} ${p.name}`));
        mine.forEach((p, k) =>
          out.push({
            key: `p-${p.code}`,
            face: <span className="bn-nb-insert-code">{p.code}</span>,
            label: p.name, // the code is beside it already (a nameless moderator reads "m1")
            spoken: `${p.code} ${p.name}`.trim(),
            // The shipped person badge, as the mockup's @ list draws it.
            drawn: <PersonBadge code={p.code} role={p.role} name={p.name || undefined} />,
            group: k === 0 ? groups[role] : undefined,
            run: () =>
              replace()
                .insertContent([{ type: "mention", attrs: { code: p.code } }, { type: "text", text: " " }])
                .run(),
          }),
        );
      }
      return out;
    }
    return tags
      .filter((tag) => has(tag.name))
      .map((tag) => ({
        key: `t-${tag.id}`,
        face: "#",
        label: tag.name,
        // The shipped tag badge in its group's tint, as the mockup's # list draws it.
        drawn: (
          <span className="badge badge-user" style={tag.bg ? { background: tag.bg } : undefined}>
            {tag.name}
          </span>
        ),
        run: () =>
          replace()
            .insertContent([{ type: "tag", attrs: { tagId: tag.id } }, { type: "text", text: " " }])
            .run(),
      }));
  }, [menu, inSignals, list, people, tags, signals, onSignal, editor, t]);

  const at = rows.length ? Math.min(active, rows.length - 1) : 0;
  const chosen = at >= 0 ? at : null;

  // The editor keeps the keyboard; the menu takes ↑ ↓ Return Tab while open.
  useEffect(() => {
    if (!rows.length) {
      controller = null;
      return;
    }
    controller = {
      move: (by) =>
        setChoice((c) => {
          const cur = Math.min(c.of === of ? c.index : none, rows.length - 1);
          // From no row: down is the first, up the last.
          const index = cur < 0 ? (by > 0 ? 0 : rows.length - 1) : (cur + by + rows.length) % rows.length;
          return { of, index };
        }),
      // No row chosen (the +'s untouched line): Return and Tab are the editor's.
      choose: () => {
        if (chosen === null) return false;
        if (editor.isEditable) rows[chosen]?.run();
        return true;
      },
    };
    return () => {
      controller = null;
    };
  }, [rows, chosen, of, none, editor]);

  // How many rows the word left, said once typing settles (§7.3): what a
  // VoiceOver user cannot see. Quotes' search says it the same way, in the
  // same words (`toolbar.matching`, useSearchAnnouncement.ts).
  // A loose trigger with nothing left is plain punctuation: say nothing, as
  // nothing is shown (review: "0 matching" at every pause through a paragraph).
  const open = menu !== null && editable && !(menu.loose && rows.length === 0);
  useEffect(() => {
    if (!open) return;
    const timer = setTimeout(
      () => announce(t("toolbar.matching", { ns: "common", count: rows.length })),
      MENU_ANNOUNCE_DELAY_MS,
    );
    return () => clearTimeout(timer);
  }, [open, of, rows.length, t]);

  // The row it would take stays in view in a long list (40 tags).
  useEffect(() => {
    document.getElementById(`bn-nb-insert-${at}`)?.scrollIntoView?.({ block: "nearest" });
  }, [at, rows.length]);

  // The page names the row it would take, for VoiceOver (§7.3).
  useEffect(() => {
    const dom = editor.view.dom;
    if (rows.length) {
      dom.setAttribute("aria-controls", "bn-nb-insert");
      if (chosen === null) dom.removeAttribute("aria-activedescendant");
      else dom.setAttribute("aria-activedescendant", `bn-nb-insert-${chosen}`);
      dom.setAttribute("aria-expanded", "true");
    } else {
      dom.removeAttribute("aria-controls");
      dom.removeAttribute("aria-activedescendant");
      dom.removeAttribute("aria-expanded");
    }
  }, [editor, rows.length, chosen]);

  if (!menu || !rows.length || !editable) return null;
  let place: { top: number; left: number } | null = null;
  try {
    const c = editor.view.coordsAtPos(menu.from);
    // Below the trigger, or above it when the line is near the window's foot
    // (the last line, where writing happens); never past the right edge.
    // Its height, generously: a drawn row (a badge) is taller than a plain
    // one, and a role group adds its heading. Capped as the stylesheet caps it.
    const tall = Math.min(rows.reduce((h, r) => h + (r.drawn ? 30 : 26) + (r.group ? 24 : 0), 16), 352);
    const top = c.bottom + 4 + tall > window.innerHeight && c.top - 4 - tall > 0 ? c.top - 4 - tall : c.bottom + 4;
    place = { top, left: Math.max(4, Math.min(c.left, window.innerWidth - 240)) };
  } catch {
    place = null;
  }
  if (!place) return null;
  // Rows into sections: the people's role groups, or one unnamed section.
  const sections: { name?: string; first: number; rows: { row: Row; k: number }[] }[] = [];
  rows.forEach((row, k) => {
    if (row.group || !sections.length) sections.push({ name: row.group, first: k, rows: [] });
    sections[sections.length - 1].rows.push({ row, k });
  });
  const option = (r: Row, k: number) => (
    <li key={r.key} role="presentation">
      <div
        id={`bn-nb-insert-${k}`}
        role="option"
        aria-selected={k === at}
        className={`bn-nb-insert-row${r.drawn ? " bn-nb-insert-drawn" : ""}`}
        tabIndex={-1}
        aria-label={r.spoken}
        onMouseDown={(e) => {
          e.preventDefault();
          // Never under an input method's composition (§4.5): the row would be
          // put in, and the method would then write its mark back after it
          // (review, 6 Dec). The keys already wait for it.
          if (editor.view.composing) return;
          r.run();
        }}
        // A move, not an arrival: a menu opening under a resting pointer keeps its first row.
        onMouseMove={() => k !== at && setActive(k)}
      >
        {r.drawn ?? (
          <>
            <span className="bn-nb-insert-face" aria-hidden="true">
              {r.face}
            </span>
            {r.label}
          </>
        )}
      </div>
    </li>
  );
  return (
    <ul className="bn-nb-insert" id="bn-nb-insert" role="listbox" aria-label={t("insert.label")} style={place}>
      {sections.map((section) =>
        section.name ? (
          // The people's roles, named for VoiceOver as groups of the list (review).
          <li key={section.name} role="group" aria-labelledby={`bn-nb-insert-g-${section.first}`}>
            <div className="bn-nb-insert-group" id={`bn-nb-insert-g-${section.first}`}>
              {section.name}
            </div>
            <ul role="none" className="bn-nb-insert-sub">
              {section.rows.map(({ row, k }) => option(row, k))}
            </ul>
          </li>
        ) : (
          section.rows.map(({ row, k }) => option(row, k))
        ),
      )}
    </ul>
  );
}
