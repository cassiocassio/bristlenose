/**
 * The block menu's clipboard in a browser, which gives a page no `cut:`,
 * `copy:` or `paste:` to send. Copy writes what the editor's own copy writes
 * (its HTML and plain text, `serializeForClipboard`), so a paste back into a
 * notebook rebuilds the blocks. Paste reads the clipboard; the browser may ask
 * the researcher first, for as long as they take, and refused there is nothing.
 */

import type { EditorView } from "@tiptap/pm/view";

/** Put the picked blocks on the clipboard; false when there is nothing to copy. */
export function copyBlocks(view: EditorView): boolean {
  const { selection } = view.state;
  if (selection.empty) return false;
  const { dom, text } = view.serializeForClipboard(selection.content());
  const clip = navigator.clipboard;
  if (!clip) return false;
  const html = dom.innerHTML;
  if (typeof ClipboardItem === "function" && typeof clip.write === "function") {
    void clip
      .write([
        new ClipboardItem({
          "text/html": new Blob([html], { type: "text/html" }),
          "text/plain": new Blob([text], { type: "text/plain" }),
        }),
      ])
      .catch(() => clip.writeText(text).catch(() => {}));
  } else {
    void clip.writeText(text).catch(() => {});
  }
  return true;
}

export interface ClipboardWords {
  html?: string;
  text?: string;
}

export async function readClipboard(): Promise<ClipboardWords | null> {
  const clip = navigator.clipboard;
  if (!clip) return null;
  try {
    if (typeof clip.read === "function") {
      for (const item of await clip.read()) {
        if (item.types.includes("text/html")) return { html: await (await item.getType("text/html")).text() };
        if (item.types.includes("text/plain")) return { text: await (await item.getType("text/plain")).text() };
      }
      return null;
    }
    const text = await clip.readText();
    return text ? { text } : null;
  } catch {
    return null; // refused, or nothing readable
  }
}
