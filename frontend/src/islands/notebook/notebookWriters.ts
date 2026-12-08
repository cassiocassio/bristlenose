/**
 * The notebook's writers in the page: what a copy puts on the clipboard
 * (docs/design-notebook.md §9.4), written by the export's rules.
 *
 * `bristlenose/server/notebook_render.py` builds one intermediate form from the
 * saved notebook (`build`) and writes Markdown (`_md_blocks`) and rich HTML
 * (`_html_blocks`) from it. A copy can't wait for the server: ⌘C fills the
 * clipboard inside its own event, the selection is the editor's live state
 * (half a paragraph, typing not yet saved), and the Mac's Edit ▸ Copy reaches
 * the page the same way. So the page builds the same form from the selection
 * and writes it with these functions, which follow the server's line for line.
 * `tests/fixtures/notebook-writers-contract.json` holds the two to one output:
 * pytest runs each case through the server's `build` and writers, vitest
 * through these. A rule changed on one side fails the other's suite.
 *
 * What the page adds, and the server never writes:
 * - **References** (`refs`), for a paste back into a notebook: each card in a
 *   `div[data-bn-evidence]` with its block id, each chip in a span with its code
 *   or tag id, the title's class. They are only wrappers and attributes, so a
 *   reader that ignores them (Word, Pages, Mail) sees the export's HTML. A card
 *   the export leaves out (hidden, gone) keeps an empty wrapper: no words leave,
 *   and a Cut and Paste inside the notebook still carries it.
 * - **Plain text**, which has no server writer: the writing as text, and a
 *   quote as Copy Quotes' line (`leanQuoteRow`).
 */

import type { NotebookBlock, NotebookDocNode, QuoteDisplay } from "./notebookApi";
import { isHidden, textOf } from "./cardVersion";
import { escapeMarkdownSpeech } from "../../utils/transcriptCopy";
import { formatTimecode } from "../../utils/format";
import { isSafeUrl } from "../../utils/safeUrl";
import { leanQuoteRow } from "../../utils/exportActions";

const LQUOTE = "“";
const RQUOTE = "”";
const EM_DASH = "—";

// ---------------------------------------------------------------------------
// The intermediate form (`to_ir`'s shape, NotebookPage.tsx's IrBlock, plus
// what only a copy needs)
// ---------------------------------------------------------------------------

export interface WriterInline {
  kind: "text" | "break" | "mention" | "tag";
  text?: string;
  bold?: boolean;
  italic?: boolean;
  highlight?: boolean;
  href?: string;
  /** A chip's reference: a person's code, a tag's id. */
  ref?: string;
}

export interface WriterBlock {
  /** `absent`: a card the output leaves out, or a withdrawal marker. Only its
   *  reference is written, and only with `refs`. */
  kind: "title" | "heading" | "paragraph" | "list" | "rule" | "evidence" | "signal" | "absent";
  inlines?: WriterInline[];
  ordered?: boolean;
  start?: number;
  items?: WriterBlock[][];
  /** A list item on its own: the clipboard's `<li>`, which ProseMirror wraps. */
  bare?: boolean;
  title?: string;
  note?: string;
  quote?: string;
  /** `code, name` or `code` (`attribution`). */
  who?: string;
  code?: string;
  name?: string;
  timecode?: string;
  label?: string;
  place?: string;
  finding?: string;
  narrative?: string;
  /** A card's block id; `removed` for a withdrawal marker. */
  ref?: string;
  removed?: boolean;
}

export interface WriterContext {
  /** The notebook's block rows, by block id (GET /notebook's `blocks`). */
  rows: ReadonlyMap<string, NotebookBlock>;
  /** The speaker's name as shown, "" when unknown. */
  speaker: (quote: QuoteDisplay) => string;
  /** A tag's name, undefined when it is no longer known. */
  tagName: (id: number) => string | undefined;
  /** The quote's words as shown (the Quotes lens's edits). Defaults to the row's. */
  quoteText?: (quote: QuoteDisplay) => string;
  /** Participants' names left out (anonymise.py's rule). */
  anonymise?: boolean;
}

/** A stored link as the server's writers carry it (`safe_url_or_none`): checked
 *  again, and stripped of what a browser strips, but never rewritten. The page's
 *  `safeUrlOrNull` answers with the parser's form ("https://example.com/", with
 *  a slash the researcher never typed), which a copy must not differ by. */
function storedHref(raw: string): string | null {
  if (!isSafeUrl(raw)) return null;
  const stripped = (c: string) => c <= " " || c === "\u007f"; // C0 controls, space, DEL
  let a = 0;
  let b = raw.length;
  while (a < b && stripped(raw[a])) a++;
  while (b > a && stripped(raw[b - 1])) b--;
  return raw.slice(a, b).replace(/[\t\n\r]/g, "");
}

/** anonymise.py's `shown_name`: a participant's name is blank when anonymised;
 *  moderators' and observers' stay. */
export function shownName(code: string, name: string, anonymise: boolean): string {
  return anonymise && code.startsWith("p") ? "" : name;
}

function inlinesOf(node: NotebookDocNode, ctx: WriterContext): WriterInline[] {
  const out: WriterInline[] = [];
  for (const child of node.content ?? []) {
    if (child.type === "text") {
      const marks = new Map((child.marks ?? []).map((m) => [m.type, m]));
      const link = marks.get("link");
      const href = link ? storedHref(String(link.attrs?.href ?? "")) : null;
      const i: WriterInline = { kind: "text", text: String(child.text ?? "") };
      if (marks.has("bold")) i.bold = true;
      if (marks.has("italic")) i.italic = true;
      if (marks.has("highlight")) i.highlight = true;
      if (href) i.href = href;
      out.push(i);
    } else if (child.type === "hardBreak") {
      out.push({ kind: "break" });
    } else if (child.type === "mention") {
      const code = String(child.attrs?.code ?? "");
      out.push({ kind: "mention", text: code, ref: code });
    } else if (child.type === "tag") {
      const id = child.attrs?.tagId;
      const name = typeof id === "number" ? ctx.tagName(id) : undefined;
      // A tag no longer known writes nothing, but a paste keeps its chip.
      out.push({ kind: "tag", text: name ?? "", ref: String(id ?? "") });
    }
  }
  return out;
}

/** `_signal_block`: a signal card as the block shows it. */
function signalBlock(row: NotebookBlock): WriterBlock {
  const sig = row.signal!;
  const card = row.card ?? null;
  let label = sig.label || sig.group_name || "";
  let place = sig.location || "";
  let finding = textOf(card, "finding", sig.signal_name || "");
  const [lead = "", ...restParts] = (sig.elaboration || "").split("||");
  const rest = restParts.join("||");
  const claimOnly = Boolean(sig.evidence_assertions?.length || sig.had_evidence_assertions);
  const claim = isHidden(card, "claim") ? "" : textOf(card, "claim", lead.trim());
  const tail = claimOnly || isHidden(card, "rest") ? "" : textOf(card, "rest", rest.trim());
  const narrative = [claim, tail].filter(Boolean).join(" ");
  if (isHidden(card, "chip")) label = "";
  if (isHidden(card, "headline")) place = finding = "";
  return { kind: "signal", ref: row.blockId, title: row.title, note: row.note, label, place, finding, narrative };
}

/** `build`'s `blocks_of`: doc nodes as the intermediate form. Clips are never
 *  carried: a copy has no files beside it. */
export function blocksOf(nodes: readonly NotebookDocNode[], ctx: WriterContext): WriterBlock[] {
  const out: WriterBlock[] = [];
  for (const child of nodes) {
    const kind = child.type;
    if (kind === "title" || kind === "heading" || kind === "paragraph") {
      out.push({ kind, inlines: inlinesOf(child, ctx) });
    } else if (kind === "bulletList" || kind === "orderedList") {
      const start = Math.trunc(Number(child.attrs?.start ?? 1)) || 1;
      const items = (child.content ?? []).map((item) => blocksOf(item.content ?? [], ctx));
      out.push({ kind: "list", ordered: kind === "orderedList", start, items });
    } else if (kind === "listItem") {
      // A copy from inside one list item (ProseMirror strips the list around it).
      out.push({ kind: "list", ordered: false, start: 1, items: [blocksOf(child.content ?? [], ctx)], bare: true });
    } else if (kind === "horizontalRule") {
      out.push({ kind: "rule" });
    } else if (kind === "removedEvidence") {
      out.push({ kind: "absent", removed: true });
    } else if (kind === "evidence") {
      const id = String(child.attrs?.blockId ?? "");
      const row = ctx.rows.get(id);
      if (row?.status === "ok" && row.signal) {
        out.push(signalBlock(row));
        continue;
      }
      if (row?.status !== "ok" || !row.quote) {
        out.push({ kind: "absent", ref: id });
        continue;
      }
      const q = row.quote;
      const code = String(q.participant);
      const name = shownName(code, ctx.speaker(q), ctx.anonymise ?? false);
      out.push({
        kind: "evidence",
        ref: id,
        title: row.title,
        note: row.note,
        quote: ctx.quoteText ? ctx.quoteText(q) : String(q.text),
        code,
        name,
        who: name ? `${code}, ${name}` : code,
        timecode: formatTimecode(Number(q.start || 0)),
      });
    }
  }
  return out;
}

// ---------------------------------------------------------------------------
// Markdown (`_md_inlines`, `_md_blocks`, `to_markdown`)
// ---------------------------------------------------------------------------

const oneLine = (text: string) => text.split("\n").join(" ");

/** Python's `str.strip()` and friends: whitespace as Python means it. */
const PY_WS = "\\s\\u001c-\\u001f\\u0085";
const lstrip = (s: string) => s.replace(new RegExp(`^[${PY_WS}]+`, "u"), "");
const rstrip = (s: string) => s.replace(new RegExp(`[${PY_WS}]+$`, "u"), "");
const strip = (s: string) => lstrip(rstrip(s));

function mdEscapeLineStart(line: string): string {
  const stripped = lstrip(line);
  if (!stripped) return line;
  const lead = line.slice(0, line.length - stripped.length);
  if ("#>-+=|".includes(stripped[0])) return `${lead}\\${stripped}`;
  const digits = stripped.length - stripped.replace(/^[0-9]+/, "").length;
  if (digits && (stripped[digits] === "." || stripped[digits] === ")")) {
    return lead + stripped.slice(0, digits) + "\\" + stripped.slice(digits);
  }
  return line;
}

const mdSafeLines = (text: string) => text.split("\n").map(mdEscapeLineStart).join("\n");

function mdInlines(items: readonly WriterInline[]): string {
  const parts: string[] = [];
  for (const i of items) {
    if (i.kind === "break") {
      parts.push("  \n");
      continue;
    }
    if (i.kind === "mention") {
      parts.push(i.text ?? "");
      continue;
    }
    if (i.kind === "tag") {
      if (i.text) parts.push(`\`${i.text.replace(/`/g, "")}\``);
      continue;
    }
    let text = escapeMarkdownSpeech(i.text ?? "");
    if (!strip(text)) {
      parts.push(text);
      continue;
    }
    if (i.bold) text = `**${text}**`;
    if (i.italic) text = `*${text}*`;
    if (i.href) text = `[${text}](<${i.href.replace(/>/g, "%3E")}>)`;
    parts.push(text);
  }
  return mdSafeLines(parts.join(""));
}

function mdBlocks(blocks: readonly WriterBlock[], indent = ""): string[] {
  const out: string[] = [];
  for (const b of blocks) {
    if (b.kind === "title") {
      out.push(rstrip(`# ${mdInlines(b.inlines ?? [])}`));
    } else if (b.kind === "heading") {
      out.push(rstrip(`${indent}## ${mdInlines(b.inlines ?? [])}`));
    } else if (b.kind === "paragraph") {
      out.push(indent + mdInlines(b.inlines ?? []).split("\n").join("\n" + indent));
    } else if (b.kind === "rule") {
      out.push(`${indent}---`);
    } else if (b.kind === "list") {
      const lines: string[] = [];
      (b.items ?? []).forEach((item, n) => {
        const marker = b.ordered ? `${(b.start ?? 1) + n}. ` : "- ";
        const sub = mdBlocks(item, indent + " ".repeat(marker.length));
        const first = sub.length ? sub[0].slice(indent.length + marker.length) : "";
        lines.push(`${indent}${marker}${first}`);
        lines.push(...sub.slice(1));
      });
      out.push(lines.join("\n"));
    } else if (b.kind === "evidence") {
      const lines: string[] = [];
      if (b.title) {
        lines.push(`${indent}**${escapeMarkdownSpeech(oneLine(b.title))}**`);
        lines.push("");
      }
      const quote = escapeMarkdownSpeech(oneLine(b.quote ?? ""));
      const who = escapeMarkdownSpeech(b.who ?? "");
      lines.push(`${indent}> [${b.timecode}] ${LQUOTE}${quote}${RQUOTE} ${EM_DASH} ${who}`);
      if (b.note) {
        lines.push("");
        const note = mdSafeLines(escapeMarkdownSpeech(b.note));
        lines.push(indent + note.split("\n").join("\n" + indent));
      }
      out.push(lines.join("\n"));
    } else if (b.kind === "signal") {
      const lines: string[] = [];
      if (b.title) {
        lines.push(`${indent}**${escapeMarkdownSpeech(oneLine(b.title))}**`);
        lines.push("");
      }
      const head = escapeMarkdownSpeech(oneLine(b.label ?? ""));
      const place = escapeMarkdownSpeech(oneLine(b.place ?? ""));
      const quoted = [[head ? `**${head}**` : "", place].filter(Boolean).join(" · ")];
      for (const t of [b.finding, b.narrative]) if (t) quoted.push(escapeMarkdownSpeech(oneLine(t)));
      quoted
        .filter(Boolean)
        .forEach((line, i) => {
          if (i) lines.push(`${indent}>`);
          lines.push(`${indent}> ${line}`);
        });
      if (b.note) {
        lines.push("");
        const note = mdSafeLines(escapeMarkdownSpeech(b.note));
        lines.push(indent + note.split("\n").join("\n" + indent));
      }
      while (lines.length && !lines[lines.length - 1]) lines.pop();
      if (lines.length) out.push(lines.join("\n"));
    }
  }
  return out;
}

/** `to_markdown`. */
export function toMarkdown(blocks: readonly WriterBlock[]): string {
  return strip(mdBlocks(blocks).join("\n\n")) + "\n";
}

// ---------------------------------------------------------------------------
// Rich text (`_html_inlines`, `_html_blocks`, `to_rich_html`)
// ---------------------------------------------------------------------------

/** Python's `html.escape(text, quote=True)`. */
export function h(text: string): string {
  return text
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#x27;");
}

function htmlInlines(items: readonly WriterInline[], refs: boolean): string {
  const parts: string[] = [];
  for (const i of items) {
    if (i.kind === "break") {
      parts.push("<br>");
      continue;
    }
    if (i.kind === "mention") {
      const text = h(i.text ?? "");
      parts.push(refs ? `<span data-bn-mention="${h(i.ref ?? "")}">${text}</span>` : text);
      continue;
    }
    if (i.kind === "tag") {
      const text = i.text ? `<code>${h(i.text)}</code>` : "";
      parts.push(refs ? `<span data-bn-tag="${h(i.ref ?? "")}">${text}</span>` : text);
      continue;
    }
    let text = h(i.text ?? "");
    if (i.highlight) text = `<mark>${text}</mark>`;
    if (i.italic) text = `<em>${text}</em>`;
    if (i.bold) text = `<strong>${text}</strong>`;
    if (i.href) text = `<a href="${h(i.href)}">${text}</a>`;
    parts.push(text);
  }
  return parts.join("");
}

function htmlBlock(b: WriterBlock, refs: boolean): string {
  const card = (inner: string) => (refs ? `<div data-bn-evidence="${h(b.ref ?? "")}">${inner}</div>` : inner);
  switch (b.kind) {
    case "title":
      return `<h1${refs ? ' class="bn-nb-title"' : ""}>${htmlInlines(b.inlines ?? [], refs)}</h1>`;
    case "heading":
      return `<h2>${htmlInlines(b.inlines ?? [], refs)}</h2>`;
    case "paragraph":
      return `<p>${htmlInlines(b.inlines ?? [], refs)}</p>`;
    case "rule":
      return "<hr>";
    case "list": {
      const items = (b.items ?? []).map((item) => `<li>${item.map((x) => htmlBlock(x, refs)).join("")}</li>`).join("");
      if (b.bare && refs) return items;
      const tag = b.ordered ? "ol" : "ul";
      const start = b.ordered && b.start !== 1 ? ` start="${b.start}"` : "";
      return `<${tag}${start}>${items}</${tag}>`;
    }
    case "evidence": {
      const parts: string[] = [];
      if (b.title) parts.push(`<p><strong>${h(b.title)}</strong></p>`);
      const cite = `${EM_DASH} ${h(b.who ?? "")}, ${h(b.timecode ?? "")}`;
      parts.push(`<blockquote><p>${LQUOTE}${h(b.quote ?? "")}${RQUOTE}</p><p>${cite}</p></blockquote>`);
      if (b.note) parts.push(`<p>${h(b.note)}</p>`);
      return card(parts.join(""));
    }
    case "signal": {
      const parts: string[] = [];
      if (b.title) parts.push(`<p><strong>${h(b.title)}</strong></p>`);
      const head = [b.label ? `<strong>${h(b.label)}</strong>` : "", h(b.place ?? "")].filter(Boolean).join(" · ");
      const body = [b.finding, b.narrative]
        .filter((t): t is string => !!t)
        .map((t) => `<p>${h(t)}</p>`)
        .join("");
      if (head || body) parts.push(`<blockquote>${head ? `<p>${head}</p>` : ""}${body}</blockquote>`);
      if (b.note) parts.push(`<p>${h(b.note)}</p>`);
      return card(parts.join(""));
    }
    case "absent":
      if (!refs) return "";
      return b.removed ? '<div data-bn-removed-evidence=""></div>' : `<div data-bn-evidence="${h(b.ref ?? "")}"></div>`;
  }
}

/** `to_rich_html`; with `refs`, what a paste into a notebook reads back too. */
export function toRichHtml(blocks: readonly WriterBlock[], opts: { refs?: boolean } = {}): string {
  return blocks.map((b) => htmlBlock(b, opts.refs ?? false)).join("");
}

// ---------------------------------------------------------------------------
// Plain text (the page's own: the server has no plain writer)
// ---------------------------------------------------------------------------

function plainInlines(items: readonly WriterInline[]): string {
  return items.map((i) => (i.kind === "break" ? "\n" : (i.text ?? ""))).join("");
}

function plainBlocks(blocks: readonly WriterBlock[], indent: string, anonymise: boolean): string[] {
  const out: string[] = [];
  const pad = (text: string) => indent + text.split("\n").join("\n" + indent);
  for (const b of blocks) {
    if (b.kind === "title" || b.kind === "heading" || b.kind === "paragraph") {
      out.push(pad(plainInlines(b.inlines ?? [])));
    } else if (b.kind === "rule") {
      out.push(`${indent}---`);
    } else if (b.kind === "list") {
      const lines: string[] = [];
      (b.items ?? []).forEach((item, n) => {
        const marker = b.ordered ? `${(b.start ?? 1) + n}. ` : "- ";
        const sub = plainBlocks(item, indent + " ".repeat(marker.length), anonymise);
        lines.push(`${indent}${marker}${sub.length ? sub[0].slice(indent.length + marker.length) : ""}`);
        lines.push(...sub.slice(1));
      });
      out.push(lines.join("\n"));
    } else if (b.kind === "evidence") {
      const lines = [b.title, leanQuoteRow(b.quote ?? "", b.code ?? "", b.name ?? "", b.timecode ?? "", anonymise), b.note];
      out.push(lines.filter(Boolean).map((l) => pad(l!)).join("\n"));
    } else if (b.kind === "signal") {
      const head = [b.label, b.place].filter(Boolean).join(" · ");
      const lines = [b.title, head, b.finding, b.narrative, b.note].filter(Boolean);
      if (lines.length) out.push(lines.map((l) => pad(l!)).join("\n"));
    }
  }
  return out;
}

/** The selection as plain text: the writing as typed (chips by their code or
 *  name, as the Markdown has them), and each quote as Copy Quotes' line. */
export function toPlainText(blocks: readonly WriterBlock[], opts: { anonymise?: boolean } = {}): string {
  return plainBlocks(blocks, "", opts.anonymise ?? false).join("\n\n");
}
