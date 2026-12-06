/**
 * The gutter's + (docs/design-notebook.md §9.2, the mockup's `.nb-plus`): beside
 * the block under the pointer, a + that starts an empty line below it and opens
 * the insert menu there. Pointer only, as the format bar is: `/` and Format ▸
 * Insert… (⇧⌘I) are the keyboard's way, so it is out of the tab order and
 * hidden from assistive technology. Not while the page is only being read.
 *
 * It follows the pointer across the page **and its gutter**, found by height,
 * not by what is under the pointer: the + sits in the gutter, outside the
 * page, so a pointer on its way there crosses empty space, and a + that went
 * when the pointer left the page could never be reached (review). It stands
 * outside the evidence grip, which keeps the gutter nearer the page.
 */

import { useEffect, useRef, useState } from "react";
import type { Editor } from "@tiptap/react";
import { TextSelection } from "@tiptap/pm/state";
import { Icon } from "../../components/Icon";
import { blockStart } from "./blockSelection";
import { OPEN_MENU } from "./insertMenu";

interface Spot {
  index: number;
  top: number;
  left: number;
}

/** How far into the gutter the + is drawn, and how far the pointer may stray. */
const PLUS_OFFSET = 50;
const GUTTER = 60;
const PLUS_SIZE = 22;

/** The top-level block at height `y` (blocks are in page order), or -1 above
 *  the first. The margin below a block counts as that block's, so the + does
 *  not blink off between blocks as the pointer travels down the gutter. */
export function blockAtHeight(editor: Editor, y: number): number {
  const kids = editor.view.dom.children;
  let lo = 0;
  let hi = kids.length - 1;
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    const r = kids[mid].getBoundingClientRect();
    if (y < r.top) hi = mid - 1;
    else if (y >= r.bottom) lo = mid + 1;
    else return mid;
  }
  return hi; // in the gap below block `hi`
}

/** Whether the point shows `inside` or something within it, not chrome drawn
 *  over it (the sticky toolbar, a sheet). Without layout (jsdom), yes. */
function shows(inside: Element, x: number, y: number): boolean {
  if (typeof document.elementFromPoint !== "function") return true;
  const top = document.elementFromPoint(x, y);
  return !!top && inside.contains(top);
}

/** Start an empty line below block `index` with the insert menu open on it.
 *  The line holds no "/": a grey one hints at the menu, and typing writes
 *  ordinary text (owner, 6 Dec: the "/" the + used to type stayed in the note). */
export function addBelow(editor: Editor, index: number): void {
  const { state } = editor;
  if (index < 0 || index >= state.doc.childCount) return; // the page changed under it
  const at = blockStart(state.doc, index) + state.doc.child(index).nodeSize;
  const tr = state.tr.insert(at, state.schema.nodes.paragraph.create());
  tr.setSelection(TextSelection.create(tr.doc, at + 1)).setMeta(OPEN_MENU, at).scrollIntoView();
  editor.view.dispatch(tr);
  editor.view.focus();
}

export function GutterPlus({ editor, editable }: { editor: Editor; editable: boolean }) {
  const [spot, setSpot] = useState<Spot | null>(null);
  /** What is drawn, as a key: a move that changes nothing redraws nothing. */
  const drawn = useRef("");

  useEffect(() => {
    if (!editable) return; // nothing tracked; the render draws nothing either
    const dom = editor.view.dom;
    const show = (next: Spot | null) => {
      const key = next ? `${next.index}:${next.top}:${next.left}` : "";
      if (key === drawn.current) return;
      drawn.current = key;
      setSpot(next);
    };
    const move = (e: MouseEvent) => {
      // A held button is a selection or a drag, not a reach for the +.
      if (e.buttons) return show(null);
      const page = dom.getBoundingClientRect();
      const rtl = getComputedStyle(dom).direction === "rtl";
      // The report's centre column bounds the gutter: never over a sidebar.
      const column = (dom.closest(".center") ?? document.documentElement).getBoundingClientRect();
      const left = rtl ? page.right + PLUS_OFFSET - PLUS_SIZE : page.left - PLUS_OFFSET;
      if (left < column.left || left + PLUS_SIZE > column.right) return show(null); // no room: / and Insert… remain
      const inX = rtl
        ? e.clientX >= page.left && e.clientX <= Math.min(page.right + GUTTER, column.right)
        : e.clientX >= Math.max(page.left - GUTTER, column.left) && e.clientX <= page.right;
      if (!inX || e.clientY < page.top || e.clientY >= page.bottom) return show(null);
      const index = blockAtHeight(editor, e.clientY);
      // The title has no line above it to start: the page's own first line is below it.
      if (index < 0 || editor.state.doc.child(index).type.name === "title") return show(null);
      const r = dom.children[index].getBoundingClientRect();
      const top = Math.round(r.top + 2);
      // Beside the block's first line, and only where that line can be seen:
      // not scrolled away, not under the sticky toolbar.
      if (top < 0 || top + PLUS_SIZE > window.innerHeight || !shows(dom, r.left + r.width / 2, top + PLUS_SIZE / 2)) {
        return show(null);
      }
      show({ index, top, left: Math.round(left) });
    };
    const gone = () => show(null);
    window.addEventListener("mousemove", move, { passive: true });
    document.addEventListener("mouseleave", gone);
    window.addEventListener("scroll", gone, true);
    window.addEventListener("resize", gone);
    editor.on("transaction", gone);
    return () => {
      // Read-only, or a new editor: no + left over from before, at an index
      // the page may no longer have (review).
      show(null);
      window.removeEventListener("mousemove", move);
      window.removeEventListener("resize", gone);
      document.removeEventListener("mouseleave", gone);
      window.removeEventListener("scroll", gone, true);
      editor.off("transaction", gone);
    };
  }, [editor, editable]);

  if (!spot || !editable) return null;
  return (
    <button
      type="button"
      className="bn-nb-plus"
      tabIndex={-1}
      aria-hidden="true"
      style={{ top: spot.top, left: spot.left }}
      onMouseDown={(e) => {
        e.preventDefault();
        if (editor.isEditable) addBelow(editor, spot.index);
        drawn.current = "";
        setSpot(null);
      }}
    >
      <Icon name="add" decorative />
    </button>
  );
}
