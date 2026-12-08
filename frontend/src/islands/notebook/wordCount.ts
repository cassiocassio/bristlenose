/**
 * The notebook's word count and reading time (owner, 8 Dec 2026): the subtitle
 * under the title says "1,240 words · 5 min read", and while something is
 * selected "120 of 1,240 words".
 *
 * What counts is what Export Notebook writes as Markdown (the owner's "good
 * enough for v1"): the title, headings, paragraphs and lists, the @ and # chips
 * as their words, and for each piece of evidence the words its block puts out
 * (`bristlenose/server/notebook_render.py`, `_md_blocks` and `_signal_block`):
 * a quote's block title, its words, who said it and the note; a signal card's
 * block title, label, place, finding, narrative (less the pieces the block
 * removed) and the note. Timecodes and clip paths are references, not words,
 * and are left out. A change to what that writer puts out changes this too.
 *
 * Words are counted by the platform's word breaker (`Intl.Segmenter`), which
 * counts Japanese and Chinese, written without spaces, by their words too.
 */

import { Extension } from "@tiptap/core";
import type { Node as PMNode } from "@tiptap/pm/model";
import { Plugin, PluginKey, type EditorState } from "@tiptap/pm/state";
import { Decoration, DecorationSet } from "@tiptap/pm/view";
import { textOf, isHidden } from "./cardVersion";
import { chipNames } from "./chips";
import type { NotebookBlock } from "./notebookApi";

/** Silent reading of English non-fiction (Brysbaert 2019, 238 words a minute). */
export const WORDS_PER_MINUTE = 238;

/** The word breaker's shape: the project's TypeScript library is ES2020, and
 *  `Intl.Segmenter` (ES2022) is in every browser the app supports (Safari 14.1,
 *  Chrome 87, Firefox 125). Without it, words are split on spaces. */
interface WordSegmenter {
  segment(text: string): Iterable<{ isWordLike?: boolean }>;
}
type SegmenterClass = new (locale: string | undefined, options: { granularity: "word" }) => WordSegmenter;

const segmenters = new Map<string, WordSegmenter | null>();
function segmenter(locale?: string): WordSegmenter | null {
  const key = locale ?? "";
  if (!segmenters.has(key)) {
    const Seg = (Intl as unknown as { Segmenter?: SegmenterClass }).Segmenter;
    segmenters.set(key, Seg ? new Seg(locale, { granularity: "word" }) : null);
  }
  return segmenters.get(key) ?? null;
}

/** How many words `text` holds. */
export function countWords(text: string, locale?: string): number {
  const seg = segmenter(locale);
  if (!seg) return text.split(/\s+/).filter((w) => /[\p{L}\p{N}]/u.test(w)).length;
  let n = 0;
  for (const s of seg.segment(text)) if (s.isWordLike) n += 1;
  return n;
}

/** Whole minutes to read `words`, at least one. */
export function readingMinutes(words: number): number {
  return Math.max(1, Math.round(words / WORDS_PER_MINUTE));
}

/** The words a piece of evidence puts out in the Markdown, as one text. */
export function evidenceWords(block: NotebookBlock | undefined, nameOf: (code: string) => string | undefined): string {
  if (!block || block.status !== "ok") return "";
  const out: string[] = [block.title];
  if (block.signal) {
    const sig = block.signal;
    const card = block.card ?? null;
    const [lead = "", rest = ""] = (sig.elaboration ?? "").split("||");
    const claimOnly = Boolean(sig.evidence_assertions?.length || sig.had_evidence_assertions);
    if (!isHidden(card, "chip")) out.push(sig.label || sig.group_name || "");
    if (!isHidden(card, "headline")) out.push(sig.location ?? "", textOf(card, "finding", sig.signal_name ?? ""));
    if (!isHidden(card, "claim")) out.push(textOf(card, "claim", lead.trim()));
    if (!claimOnly && !isHidden(card, "rest")) out.push(textOf(card, "rest", rest.trim()));
  } else if (block.quote) {
    const code = block.quote.participant;
    out.push(block.quote.text, code, nameOf(code) ?? "");
  }
  out.push(block.note);
  return out.filter(Boolean).join("\n");
}

/** The text of a leaf node as the Markdown writes it: a chip's words (its
 *  node's own plain text, `chips.ts`), a card's, a line break; nothing for a
 *  divider or a removed card. */
function leafText(blocks: Map<string, NotebookBlock>, nameOf: (code: string) => string | undefined) {
  return (node: PMNode): string => {
    if (node.type.name === "evidence") return `\n${evidenceWords(blocks.get(String(node.attrs.blockId)), nameOf)}\n`;
    const text = node.type.spec.leafText?.(node) ?? "";
    return text || (node.isInline ? " " : "\n");
  };
}

/** The words of the whole page. */
export function docWords(
  doc: PMNode,
  blocks: Map<string, NotebookBlock>,
  nameOf: (code: string) => string | undefined,
  locale?: string,
): number {
  return countWords(doc.textBetween(0, doc.content.size, "\n", leafText(blocks, nameOf)), locale);
}

/** The words selected, or null when nothing is: each range's text, and a card
 *  picked whole counts its words. */
export function selectedWords(
  state: EditorState,
  blocks: Map<string, NotebookBlock>,
  nameOf: (code: string) => string | undefined,
  locale?: string,
): number | null {
  const { selection, doc } = state;
  if (selection.empty) return null;
  const leaf = leafText(blocks, nameOf);
  const text = selection.ranges.map((r) => doc.textBetween(r.$from.pos, r.$to.pos, "\n", leaf)).join("\n");
  return countWords(text, locale);
}

/** The page's count, and the selection's (null when nothing is selected). */
export interface WordState {
  words: number;
  selected: number | null;
}

/** A transaction with this meta counts again: the cards' words arrived, or the
 *  language changed. */
export const wordCountKey = new PluginKey<WordState>("bnWords");

export interface WordCountOptions {
  /** The page's cards, by block id. */
  blocks: () => Map<string, NotebookBlock>;
  /** The language words are broken in. */
  locale: () => string | undefined;
  /** The subtitle for a count, or null for none. */
  label: (state: WordState) => string | null;
}

/** Counts as the page changes, and draws the subtitle under the title: as a
 *  `data-bn-words` attribute that notebook.css shows after it, so it is no
 *  node of the page (not written, saved, copied or exported, and no block for
 *  the + or the grips to count). */
export const WordCountExt = Extension.create<WordCountOptions>({
  name: "wordCount",
  addOptions: () => ({ blocks: () => new Map(), locale: () => undefined, label: () => null }),
  addProseMirrorPlugins() {
    const opts = this.options;
    const nameOf = (code: string) => chipNames().people.get(code);
    const selection = (state: EditorState) => selectedWords(state, opts.blocks(), nameOf, opts.locale());
    const measure = (state: EditorState): WordState => ({
      words: docWords(state.doc, opts.blocks(), nameOf, opts.locale()),
      selected: selection(state),
    });
    return [
      new Plugin<WordState>({
        key: wordCountKey,
        state: {
          init: (_, state) => measure(state),
          apply: (tr, was, _old, state) => {
            if (tr.docChanged || tr.getMeta(wordCountKey)) return measure(state);
            if (tr.selectionSet) return { words: was.words, selected: selection(state) };
            return was;
          },
        },
        props: {
          decorations: (state) => {
            const count = wordCountKey.getState(state);
            const title = state.doc.firstChild;
            const text = count && title?.type.name === "title" ? opts.label(count) : null;
            if (!text || !title) return null;
            return DecorationSet.create(state.doc, [Decoration.node(0, title.nodeSize, { "data-bn-words": text })]);
          },
        },
      }),
    ];
  },
});
