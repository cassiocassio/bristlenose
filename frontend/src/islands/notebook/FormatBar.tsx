/**
 * The format bar (docs/design-notebook.md §9.6, drawn in the mockup's
 * `#mkFmt`): a selection of words in the page shows Bold, Italic, Heading and
 * the highlighter just above it (below it, when the line is at the top of the
 * window). Not in the title, which is one plain line, and not while the page is
 * only being read. The link button the spec lists waits for a link field,
 * which neither the spec nor the mockup draws yet.
 *
 * **Pointer only.** Format ▸ (§13) and the editor's own keys (⌘B, ⌘I, ⇧⌘H;
 * Heading has no key for now, owner 8 Dec 2026) are the keyboard and VoiceOver path, so the bar is out of the tab order
 * and hidden from assistive technology: a focusable bar would take the focus
 * from the page and vanish with it (found by review). Its buttons act on
 * mouse-down, so the selection they act on stays, and it waits for the mouse to
 * come up after a drag-select, so it never sits where the pointer is heading.
 */

import { useEffect, useState, type MouseEvent, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { NOTEBOOK_STRINGS } from "./notebookStrings";
import type { Editor } from "@tiptap/react";
import { TextSelection } from "@tiptap/pm/state";

interface Place {
  top: number;
  left: number;
}

/** Above the selection by this much; below it when there is no room above. */
const ABOVE = 36;
const BELOW = 8;
const MARGIN = 8;

/** Where the bar sits for the editor's selection now, or null when it shouldn't show. */
export function formatBarPlace(editor: Editor): Place | null {
  const { state, view } = editor;
  const sel = state.selection;
  if (!editor.isEditable || !view.hasFocus() || !(sel instanceof TextSelection) || sel.empty) return null;
  if (sel.$from.parent.type.name === "title" || sel.$to.parent.type.name === "title") return null;
  try {
    const a = view.coordsAtPos(sel.from);
    const b = view.coordsAtPos(sel.to);
    const above = Math.min(a.top, b.top) - ABOVE;
    const top = above >= MARGIN ? above : Math.max(a.bottom, b.bottom) + BELOW;
    const width = typeof window === "undefined" ? Infinity : window.innerWidth;
    const left = Math.min(Math.max((a.left + b.right) / 2, 70), width - 70);
    return { top, left };
  } catch {
    return null;
  }
}

export function FormatBar({ editor, editable }: { editor: Editor; editable: boolean }) {
  const { t } = useTranslation("notebook", NOTEBOOK_STRINGS);
  const [place, setPlace] = useState<Place | null>(null);

  useEffect(() => {
    // A mouse held down in the page is a selection still being made.
    let pressing = false;
    const update = () => setPlace(pressing ? null : formatBarPlace(editor));
    const down = () => {
      pressing = true;
      setPlace(null);
    };
    const up = () => {
      if (!pressing) return;
      pressing = false;
      update();
    };
    const events = ["selectionUpdate", "transaction", "focus", "blur"] as const;
    events.forEach((e) => editor.on(e, update));
    const dom = editor.view.dom;
    dom.addEventListener("mousedown", down);
    window.addEventListener("mouseup", up);
    // A drag ends with dragend or a drop, and a press can end outside the
    // window: all end the press, or the bar stayed away (review, 6 Dec).
    const ends = ["dragend", "drop", "blur"] as const;
    ends.forEach((e) => window.addEventListener(e, up, true));
    window.addEventListener("scroll", update, true);
    window.addEventListener("resize", update);
    // Text moves without a transaction when a card above loads or a clip opens.
    const watch = typeof ResizeObserver === "function" ? new ResizeObserver(update) : null;
    watch?.observe(dom);
    return () => {
      events.forEach((e) => editor.off(e, update));
      dom.removeEventListener("mousedown", down);
      window.removeEventListener("mouseup", up);
      ends.forEach((e) => window.removeEventListener(e, up, true));
      window.removeEventListener("scroll", update, true);
      window.removeEventListener("resize", update);
      watch?.disconnect();
    };
  }, [editor]);

  // Read-only arrives with no editor event (setEditable is silent): look again.
  useEffect(() => setPlace(formatBarPlace(editor)), [editor, editable]);

  if (!place || !editable) return null;
  const button = (label: string, active: boolean, run: () => void, face: ReactNode) => (
    <button
      type="button"
      tabIndex={-1}
      title={label}
      data-format={label}
      aria-pressed={active}
      onMouseDown={(e: MouseEvent) => {
        e.preventDefault();
        if (editor.isEditable) run();
      }}
    >
      {face}
    </button>
  );
  const chain = () => editor.chain().focus(null, { scrollIntoView: false });
  // A heading cannot sit in a list: made there, it split the list in two. The
  // insert menu leaves it out in a list too (review, 6 Dec).
  const { $from, $to } = editor.state.selection;
  const inList = $from.depth > 1 || $to.depth > 1;
  return (
    <div className="bn-nb-fmt" aria-hidden="true" style={{ top: place.top, left: place.left }}>
      {button(t("format.bold"), editor.isActive("bold"), () => chain().toggleBold().run(), <b>B</b>)}
      {button(t("format.italic"), editor.isActive("italic"), () => chain().toggleItalic().run(), <i>I</i>)}
      {inList ? null : button(t("format.heading"), editor.isActive("heading"), () => chain().toggleHeading({ level: 2 }).run(), "H")}
      {button(
        t("format.highlight"),
        editor.isActive("highlight"),
        () => chain().toggleHighlight().run(),
        <span className="bn-nb-fmt-mark">A</span>,
      )}
    </div>
  );
}
