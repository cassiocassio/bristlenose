/**
 * The notebook's outputs, one list for every surface (docs/design-notebook.md
 * §12, §9.4): Export Notebook… and Save Notebook As ▸ in the web Export menu
 * and the export dialog, the Mac's File menu and Export popover (Swift's
 * `NotebookFormat`), the save panel's Format pop-up, and what a copy writes.
 *
 * `tests/fixtures/notebook-formats-contract.json` is this list as data: vitest
 * holds this module to it, Swift its `NotebookFormat`, pytest the routes. A
 * format added here and nowhere else fails the other two.
 *
 * Lazy-only: first paint must not import it (the bundle budget has no room).
 * The Mac's `exportNotebook` message reaches the dialog as a raw string, and
 * `notebookFormat` reads it there.
 */

export interface NotebookFormatInfo {
  /** The `format` the Mac's menus send and the dialogs take. */
  id: "html" | "md" | "docx";
  /** Export Notebook… (the page) or Save Notebook As ▸ (a file). */
  door: "export" | "saveAs";
  /** GET /api/projects/{id}/notebook/<route>. */
  route: string;
  extension: string;
  mime: string;
  /** Its UTType: a save panel's type, a pasteboard type. */
  uti: string;
  /** The menu row's words and the dialog's heading, keys in the `notebook` namespace. */
  label: string;
  heading: string;
  /** The format's own noun, for the Mac's save panel Format pop-up ("Web Page"). */
  name: string;
}

export const NOTEBOOK_FORMATS: readonly NotebookFormatInfo[] = [
  {
    id: "html",
    door: "export",
    route: "export.html",
    extension: "html",
    mime: "text/html",
    uti: "public.html",
    label: "exportNotebook",
    heading: "dialog.exportHeading",
    name: "formats.html",
  },
  {
    id: "md",
    door: "saveAs",
    route: "export.md",
    extension: "md",
    mime: "text/markdown",
    uti: "net.daringfireball.markdown",
    label: "saveAsMarkdown",
    heading: "dialog.markdownHeading",
    name: "formats.md",
  },
  {
    id: "docx",
    door: "saveAs",
    route: "export.docx",
    extension: "docx",
    mime: "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    uti: "org.openxmlformats.wordprocessingml.document",
    label: "saveAsWord",
    heading: "dialog.wordHeading",
    name: "formats.docx",
  },
];

export type NotebookFormat = NotebookFormatInfo["id"];

/** What a copy from the notebook writes, in order (notebookClipboard.ts). */
export const CLIPBOARD_FLAVOURS = [
  { mime: "text/html", uti: "public.html" },
  { mime: "text/plain", uti: "public.utf8-plain-text" },
] as const;

/** The format named `id`. */
export function formatInfo(id: NotebookFormat): NotebookFormatInfo {
  return NOTEBOOK_FORMATS.find((f) => f.id === id)!;
}

/** A format from a message (the Mac's `exportNotebook` payload): one it
 *  doesn't name is Export Notebook…, the page. */
export function notebookFormat(raw: unknown): NotebookFormat {
  return NOTEBOOK_FORMATS.find((f) => f.id === raw)?.id ?? "html";
}
