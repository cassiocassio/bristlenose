/**
 * The editor's schema: the same document `bristlenose/data/notebook-schema.json`
 * describes, which the server validates every save against (docs/design-notebook.md §5.2).
 *
 * TipTap's own extensions carry attributes the server does not accept (a link's
 * `target`, a list's `type`), so the document is sent through `toServerDoc`,
 * which keeps only what the schema names. `notebook.test.ts`
 * holds this file to the JSON, so the two cannot drift.
 */

import { Node, mergeAttributes } from "@tiptap/core";
import Paragraph from "@tiptap/extension-paragraph";
import Text from "@tiptap/extension-text";
import Heading from "@tiptap/extension-heading";
import Bold from "@tiptap/extension-bold";
import Italic from "@tiptap/extension-italic";
import Highlight from "@tiptap/extension-highlight";
import Link from "@tiptap/extension-link";
import HardBreak from "@tiptap/extension-hard-break";
import { BulletList, OrderedList, ListItem } from "@tiptap/extension-list";
import HorizontalRule from "@tiptap/extension-horizontal-rule";
import type { NotebookDocNode } from "./notebookApi";

/** notebook-schema.json's range for an ordered list's first number. */
export const LIST_START_MIN = 1;
export const LIST_START_MAX = 100000;

/** The block-level node types a document may hold after its title. */
export const BLOCK_NODES = [
  "heading",
  "paragraph",
  "bulletList",
  "orderedList",
  "horizontalRule",
  "evidence",
  "removedEvidence",
] as const;

/** Which attributes the server accepts, per node and mark type. */
export const ALLOWED_ATTRS: Record<string, readonly string[]> = {
  doc: [],
  title: [],
  heading: ["level"],
  paragraph: [],
  bulletList: [],
  orderedList: ["start"],
  listItem: [],
  horizontalRule: [],
  evidence: ["blockId"],
  removedEvidence: [],
  text: [],
  hardBreak: [],
  mention: ["code"],
  tag: ["tagId"],
  bold: [],
  italic: [],
  highlight: [],
  link: ["href"],
};

/** The document: always a title first, then blocks (owner: the first line is the title). */
export const NotebookDocument = Node.create({
  name: "doc",
  topNode: true,
  content: "title block*",
});

/** The first line. Twice the body size, never bold (§9.1). */
export const Title = Node.create({
  name: "title",
  content: "inline*",
  defining: true,
  parseHTML: () => [{ tag: "h1.bn-nb-title" }],
  renderHTML: ({ HTMLAttributes }) => ["h1", mergeAttributes(HTMLAttributes, { class: "bn-nb-title" }), 0],
});

/** Where withdrawn evidence was, until the notice is dismissed (§6.2). Carries nothing. */
export const RemovedEvidence = Node.create({
  name: "removedEvidence",
  group: "block",
  atom: true,
  selectable: true,
  parseHTML: () => [{ tag: "div[data-bn-removed-evidence]" }],
  renderHTML: () => ["div", { "data-bn-removed-evidence": "", class: "bn-nb-removed", "aria-hidden": "true" }],
});

/** A speaker by code; the name is drawn live, never stored (§5.2). */
export const Mention = Node.create({
  name: "mention",
  group: "inline",
  inline: true,
  atom: true,
  selectable: false,
  // Read back from the drawn chip, or a cut and paste loses the code (and the
  // server refuses the save; found by review, 4 Dec 2026).
  addAttributes: () => ({
    code: { default: null, parseHTML: (el) => el.getAttribute("data-bn-mention") },
  }),
  parseHTML: () => [{ tag: "span[data-bn-mention]" }],
  // As plain text (a copy into Mail or Slack): the code, never nothing.
  renderText: ({ node }) => `@${String(node.attrs.code ?? "")}`,
  renderHTML: ({ node }) => [
    "span",
    { "data-bn-mention": node.attrs.code, class: "bn-nb-chip bn-nb-mention" },
    String(node.attrs.code ?? ""),
  ],
});

/** A tag by id; its name and colour are drawn live. */
export const TagChip = Node.create({
  name: "tag",
  group: "inline",
  inline: true,
  atom: true,
  selectable: false,
  addAttributes: () => ({
    tagId: {
      default: null,
      parseHTML: (el) => {
        const id = Number(el.getAttribute("data-bn-tag"));
        return Number.isInteger(id) && id > 0 ? id : null;
      },
    },
  }),
  parseHTML: () => [{ tag: "span[data-bn-tag]" }],
  renderHTML: ({ node }) => ["span", { "data-bn-tag": String(node.attrs.tagId), class: "bn-nb-chip bn-nb-tag" }, ""],
});

/** The shared extensions; the evidence node and the guard are added by the lens. */
export function baseExtensions() {
  return [
    NotebookDocument,
    Title,
    Paragraph,
    Text,
    // No key for Heading for now (owner, 8 Dec 2026): TipTap's own ⌥⌘1–6 are
    // switched off; Format ▸ Heading, the format bar and typing "## " remain.
    Heading.extend({ addKeyboardShortcuts: () => ({}) }).configure({ levels: [2] }),
    Bold,
    Italic,
    Highlight,
    Link.configure({
      openOnClick: false,
      autolink: false,
      protocols: [],
      // The server accepts http, https and mailto only (safe_url); the editor
      // refuses the rest as it is typed, so a save is never refused for it.
      isAllowedUri: (url) => /^(https?:|mailto:)/i.test(url.trim()),
    }),
    HardBreak,
    BulletList,
    OrderedList,
    // A list item holds paragraphs and lists only, as the server's schema does.
    ListItem.extend({ content: "paragraph (paragraph | bulletList | orderedList)*" }),
    HorizontalRule,
    RemovedEvidence,
    Mention,
    TagChip,
  ];
}

/**
 * The editor's JSON as the server accepts it: only the attributes the schema
 * names, no null attributes, no empty `attrs`, and a lone surrogate (which a
 * paste can carry) replaced, so a save is never refused for it.
 */
export function toServerDoc(node: NotebookDocNode): NotebookDocNode {
  const out: NotebookDocNode = { type: node.type };
  const allowed = ALLOWED_ATTRS[node.type] ?? [];
  if (node.attrs) {
    const kept: Record<string, unknown> = {};
    for (const key of allowed) {
      const v = node.attrs[key];
      if (v === null || v === undefined) continue;
      if (node.type === "orderedList" && key === "start") {
        // "0. " or "100001. " makes a list the server would refuse, and a refused
        // document stops saving: clamp into its range (notebook-schema.json).
        const start = Math.min(Math.max(Math.trunc(Number(v)) || 1, LIST_START_MIN), LIST_START_MAX);
        if (start !== 1) kept[key] = start;
        continue;
      }
      kept[key] = v;
    }
    if (Object.keys(kept).length) out.attrs = kept;
  }
  if (typeof node.text === "string") out.text = wellFormed(node.text);
  // Only text carries formatting: ProseMirror marks every inline node in a
  // bolded range, chips and soft breaks too, and the server refuses a marked
  // chip, which stopped every later save (review, 6 Dec 2026).
  if (node.marks?.length && node.type === "text") {
    out.marks = node.marks.map((m) => {
      const mark: { type: string; attrs?: Record<string, unknown> } = { type: m.type };
      const keys = ALLOWED_ATTRS[m.type] ?? [];
      const attrs = Object.fromEntries(
        keys.filter((k) => m.attrs?.[k] !== null && m.attrs?.[k] !== undefined).map((k) => [k, m.attrs?.[k]]),
      );
      if (Object.keys(attrs).length) mark.attrs = attrs;
      return mark;
    });
  }
  if (node.content) {
    const kids = node.content.map(toServerDoc).filter((c) => !(c.type === "text" && !c.text));
    if (kids.length || node.type === "doc") out.content = kids;
  }
  return out;
}

/** `text` with any lone UTF-16 surrogate replaced (String.prototype.toWellFormed,
 *  which the ES2020 lib this project builds against does not name). */
export function wellFormed(text: string): string {
  return text.replace(/[\uD800-\uDBFF](?![\uDC00-\uDFFF])|(?<![\uD800-\uDBFF])[\uDC00-\uDFFF]/g, "\uFFFD");
}

/** The block ids a document holds, in order. */
export function evidenceIds(doc: NotebookDocNode): string[] {
  return (doc.content ?? [])
    .filter((n) => n.type === "evidence")
    .map((n) => String(n.attrs?.blockId ?? ""))
    .filter(Boolean);
}
