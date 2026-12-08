/**
 * The block menu's clipboard. Cut and Copy write out the picked blocks as the
 * editor's own copy writes them (`serializeForClipboard`, through the notebook's
 * writers: notebookClipboard.ts), so a paste back into a notebook rebuilds them
 * and a paste anywhere else reads as the export: the Mac app puts them on the
 * pasteboard, a browser page writes its clipboard. Paste in a browser reads the
 * clipboard (the Mac's is the web view's own `paste:`); the browser may ask the
 * researcher first, for as long as they take, and refused there is nothing.
 */

import type { EditorView } from "@tiptap/pm/view";
import { CLIPBOARD_FLAVOURS } from "./notebookFormats";

/** The picked blocks as the editor's own copy writes them (HTML that a paste
 *  into a notebook rebuilds, and plain text), or null with nothing picked. */
export function blocksForClipboard(view: EditorView): { html: string; text: string } | null {
  const { selection } = view.state;
  if (selection.empty) return null;
  const { dom, text } = view.serializeForClipboard(selection.content());
  return { html: dom.innerHTML, text };
}

/**
 * Put the picked blocks on the clipboard from a browser, inside the click that
 * chose Copy or Cut (Safari asks for that). Resolves to what was written:
 * "blocks" when the HTML went (a paste rebuilds them), "words" when only the
 * plain text could, null when nothing was. Cut removes the blocks only on
 * "blocks": anything less would lose the cards (review, 8 Dec).
 */
export async function copyBlocks(view: EditorView): Promise<"blocks" | "words" | null> {
  const words = blocksForClipboard(view);
  const clip = navigator.clipboard;
  if (!words || !clip) return null;
  if (typeof ClipboardItem === "function" && typeof clip.write === "function") {
    try {
      const parts: Record<string, string> = { "text/html": words.html, "text/plain": words.text };
      await clip.write([
        new ClipboardItem(
          Object.fromEntries(CLIPBOARD_FLAVOURS.map((f) => [f.mime, new Blob([parts[f.mime]], { type: f.mime })])),
        ),
      ]);
      return "blocks";
    } catch {
      // fall through to the plain text
    }
  }
  try {
    await clip.writeText(words.text);
    return "words";
  } catch {
    return null;
  }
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
