/**
 * What a copy from the notebook puts on the clipboard (docs/design-notebook.md
 * §9.4): the export's rich HTML, with the references a paste into a notebook
 * reads back, and plain text with each quote as Copy Quotes writes it.
 *
 * Both are ProseMirror's own clipboard hooks (`clipboardSerializer`,
 * `clipboardTextSerializer`), so every way out of the page writes the same
 * thing: ⌘C and Edit ▸ Copy (the browser's copy event, which the Mac's menu
 * sends too), Cut, a drag to another app, and the block menu's Copy and Cut
 * (`blocksForClipboard`, which asks ProseMirror for the same serialisation).
 * They run inside the copy event, from what the page holds: no request, so
 * nothing waits and no gesture is lost.
 */

import type { DOMSerializer, Fragment, Slice } from "@tiptap/pm/model";
import type { NotebookDocNode } from "./notebookApi";
import { blocksOf, toMarkdown, toPlainText, toRichHtml, type WriterContext } from "./notebookWriters";

/** `serializeForClipboard`'s unwrapping: a copy from inside one list item
 *  loses the list around it, so the text says what the HTML does. */
function unwrapped(slice: Slice): Fragment {
  let { content, openStart, openEnd } = slice;
  while (openStart > 1 && openEnd > 1 && content.childCount === 1 && content.firstChild!.childCount === 1) {
    openStart--;
    openEnd--;
    content = content.firstChild!.content;
  }
  return content;
}

const nodesOf = (fragment: Fragment) => (fragment.toJSON() ?? []) as NotebookDocNode[];

/** The rich HTML a copy of `fragment` writes, references included. */
export function clipboardHtml(fragment: Fragment, ctx: WriterContext): string {
  return toRichHtml(blocksOf(nodesOf(fragment), ctx), { refs: true });
}

/** The plain text a copy of `slice` writes. */
export function clipboardText(slice: Slice, ctx: WriterContext): string {
  return toPlainText(blocksOf(nodesOf(unwrapped(slice)), ctx), { anonymise: ctx.anonymise });
}

/** Copy as Markdown: what Save Notebook As ▸ Markdown… writes, for `slice`
 *  (owner, 8 Dec 2026: the plain text stays as built, Markdown is its own
 *  command). Names as the page shows them, no clip links. */
export function clipboardMarkdown(slice: Slice, ctx: WriterContext): string {
  return toMarkdown(blocksOf(nodesOf(unwrapped(slice)), ctx));
}

/**
 * ProseMirror's `clipboardSerializer`, writing through the notebook's writers.
 * ProseMirror calls only `serializeFragment` (with the unwrapped content), then
 * marks the first element with the slice's depths, so a paste into a notebook
 * opens it as it was copied: the writers give each node one element for that.
 */
export function notebookClipboardSerializer(ctx: () => WriterContext): DOMSerializer {
  return {
    serializeFragment(fragment: Fragment, options: { document?: Document } = {}, target?: HTMLElement | DocumentFragment) {
      const doc = options.document ?? document;
      const holder = doc.createElement("template");
      holder.innerHTML = clipboardHtml(fragment, ctx());
      const out = target ?? doc.createDocumentFragment();
      out.appendChild(holder.content);
      return out;
    },
  } as unknown as DOMSerializer;
}
