/**
 * The notebook's word count and reading time (owner, 8 Dec 2026): the subtitle
 * under the title says "1,240 words · 5 min read", and while something is
 * selected "120 of 1,240 words".
 *
 * What counts is what Export Notebook writes as Markdown (the owner's "good
 * enough for v1"): the title, headings, paragraphs and lists (an ordered list's
 * numbers too), a person chip as its code and a tag chip as its name (as
 * `_md_inlines` writes them), and for each piece of evidence the words its block puts out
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

/** The text of a leaf node as the Markdown writes it: a person chip as its
 *  code, a tag chip as its name (nothing for a tag no longer known), a card's
 *  words, a line break; nothing for a divider or a removed card. TipTap keeps a
 *  node's `renderText` as `toText`, not `leafText`, so the chips are named here
 *  (review, 8 Dec 2026: they counted nothing). */
function leafText(blocks: Map<string, NotebookBlock>, nameOf: (code: string) => string | undefined) {
  return (node: PMNode): string => {
    const kind = node.type.name;
    if (kind === "evidence") return `\n${evidenceWords(blocks.get(String(node.attrs.blockId)), nameOf)}\n`;
    if (kind === "mention") return ` ${String(node.attrs.code ?? "")} `;
    if (kind === "tag") return ` ${chipNames().tags.get(Number(node.attrs.tagId)) ?? ""} `;
    return node.isInline ? " " : "\n";
  };
}

/** Counts kept between changes: a top-level block that is the same node counts
 *  the same, and a card the same block data (both are replaced, never changed,
 *  when they change). New caches whenever names or the language change. */
export interface WordCache {
  nodes: WeakMap<PMNode, number>;
  cards: WeakMap<NotebookBlock, number>;
}
export const newWordCache = (): WordCache => ({ nodes: new WeakMap(), cards: new WeakMap() });

/** One top-level block's words: its text, and an ordered list's numbers. */
function blockWords(
  node: PMNode,
  blocks: Map<string, NotebookBlock>,
  nameOf: (code: string) => string | undefined,
  locale: string | undefined,
  cache: WordCache,
): number {
  if (node.type.name === "evidence") {
    const block = blocks.get(String(node.attrs.blockId));
    if (!block) return 0;
    const known = cache.cards.get(block);
    if (known !== undefined) return known;
    const n = countWords(evidenceWords(block, nameOf), locale);
    cache.cards.set(block, n);
    return n;
  }
  const known = cache.nodes.get(node);
  if (known !== undefined) return known;
  const leaf = leafText(blocks, nameOf);
  let n = node.isLeaf ? countWords(leaf(node), locale) : countWords(node.textBetween(0, node.content.size, "\n", leaf), locale);
  node.descendants((d) => {
    if (d.type.name === "orderedList") n += d.childCount; // "1." and on
    return true;
  });
  if (node.type.name === "orderedList") n += node.childCount;
  cache.nodes.set(node, n);
  return n;
}

/** The words of the whole page. */
export function docWords(
  doc: PMNode,
  blocks: Map<string, NotebookBlock>,
  nameOf: (code: string) => string | undefined,
  locale?: string,
  cache: WordCache = newWordCache(),
): number {
  let n = 0;
  doc.forEach((node) => {
    n += blockWords(node, blocks, nameOf, locale, cache);
  });
  return n;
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
  /** The subtitle drawn under the title, or null for none. */
  label: (state: WordState) => string | null;
  /** Told each new count (the Mac app's window subtitle carries it there, not
   *  the page; owner, 8 Dec 2026). */
  publish: (state: WordState | null) => void;
}

/** Counts as the page changes, tells `publish` (the Mac app's window subtitle),
 *  and draws the subtitle under the title where `label` gives one (a browser):
 *  as a `data-bn-words` attribute that notebook.css shows after it, so it is no
 *  node of the page (not written, saved, copied or exported, and no block for
 *  the + or the grips to count). */
export const WordCountExt = Extension.create<WordCountOptions>({
  name: "wordCount",
  addOptions: () => ({ blocks: () => new Map(), locale: () => undefined, label: () => null, publish: () => {} }),
  addProseMirrorPlugins() {
    const opts = this.options;
    const nameOf = (code: string) => chipNames().people.get(code);
    let cache = newWordCache();
    const selection = (state: EditorState) => selectedWords(state, opts.blocks(), nameOf, opts.locale());
    const measure = (state: EditorState): WordState => ({
      words: docWords(state.doc, opts.blocks(), nameOf, opts.locale(), cache),
      selected: selection(state),
    });
    return [
      new Plugin<WordState>({
        key: wordCountKey,
        state: {
          init: (_, state) => measure(state),
          apply: (tr, was, _old, state) => {
            if (tr.getMeta(wordCountKey)) cache = newWordCache(); // names or the language changed
            if (tr.docChanged || tr.getMeta(wordCountKey)) return measure(state);
            if (tr.selectionSet) return { words: was.words, selected: selection(state) };
            return was;
          },
        },
        view: (view) => {
          opts.publish(wordCountKey.getState(view.state) ?? null);
          return {
            update: (next, prev) => {
              const now = wordCountKey.getState(next.state);
              if (now !== wordCountKey.getState(prev)) opts.publish(now ?? null);
            },
            // Not on destroy: TipTap destroys an editor a moment after its lens
            // goes, by when a new lens may have said its own count. The lens
            // clears the count itself as it goes (NotebookLens).
          };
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
