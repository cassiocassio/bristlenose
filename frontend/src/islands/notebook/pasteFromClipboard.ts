/**
 * The block menu's Paste in a browser: the page reads the clipboard itself
 * (a browser gives a page no `paste:` to send), then hands it to the editor's
 * own paste, so it is cleaned and checked as ⌘V's is (the evidence guard drops
 * a quote the page already holds) and lands where `pasteAfterBlocks` said.
 * The browser may ask the researcher first; refused, nothing is pasted.
 */

import type { EditorView } from "@tiptap/pm/view";

export async function pasteFromClipboard(view: EditorView): Promise<boolean> {
  const clip = navigator.clipboard;
  if (!clip) return false;
  try {
    if (typeof clip.read === "function") {
      for (const item of await clip.read()) {
        if (item.types.includes("text/html")) {
          const html = await (await item.getType("text/html")).text();
          return view.pasteHTML(html);
        }
        if (item.types.includes("text/plain")) {
          return view.pasteText(await (await item.getType("text/plain")).text());
        }
      }
      return false;
    }
    const text = await clip.readText();
    return text ? view.pasteText(text) : false;
  } catch {
    return false; // refused, or nothing readable
  }
}
