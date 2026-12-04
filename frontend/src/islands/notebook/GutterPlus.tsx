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

import { useEffect, useState } from "react";
import type { Editor } from "@tiptap/react";
import { TextSelection } from "@tiptap/pm/state";
import { Icon } from "../../components/Icon";
import { blockStart } from "./blockSelection";

interface Spot {
  index: number;
  top: number;
  left: number;
}

/** How far into the gutter the + is drawn, and how far the pointer may stray. */
const PLUS_OFFSET = 50;
const GUTTER = 60;
const PLUS_SIZE = 22;

/** The top-level block at height `y` (blocks are in page order), or -1. */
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
  return -1;
}

/** Start an empty line below block `index` with the insert menu open on it. */
export function addBelow(editor: Editor, index: number): void {
  const { state } = editor;
  const at = blockStart(state.doc, index) + state.doc.child(index).nodeSize;
  const line = state.schema.nodes.paragraph.create(null, state.schema.text("/"));
  const tr = state.tr.insert(at, line);
  // The caret after the "/": the menu opens as it does when "/" is typed.
  tr.setSelection(TextSelection.create(tr.doc, at + 2)).scrollIntoView();
  editor.view.dispatch(tr);
  editor.view.focus();
}

export function GutterPlus({ editor, editable }: { editor: Editor; editable: boolean }) {
  const [spot, setSpot] = useState<Spot | null>(null);

  useEffect(() => {
    if (!editable) return; // nothing tracked; the render draws nothing either
    const dom = editor.view.dom;
    let last = -1;
    const show = (next: Spot | null) => {
      const index = next?.index ?? -1;
      if (index === last) return; // the same block: nothing to redraw
      last = index;
      setSpot(next);
    };
    const move = (e: MouseEvent) => {
      // A held button is a selection or a drag, not a reach for the +.
      if (e.buttons) return show(null);
      const page = dom.getBoundingClientRect();
      const rtl = getComputedStyle(dom).direction === "rtl";
      const inX = rtl
        ? e.clientX >= page.left && e.clientX <= page.right + GUTTER
        : e.clientX >= page.left - GUTTER && e.clientX <= page.right;
      if (!inX || e.clientY < page.top || e.clientY >= page.bottom) return show(null);
      const index = blockAtHeight(editor, e.clientY);
      // The title has no line above it to start: the page's own first line is below it.
      if (index < 0 || editor.state.doc.child(index).type.name === "title") return show(null);
      if (index === last) return;
      const r = dom.children[index].getBoundingClientRect();
      const top = Math.max(4, Math.min(r.top + 2, window.innerHeight - PLUS_SIZE - 4));
      const left = rtl ? page.right + PLUS_OFFSET - PLUS_SIZE : page.left - PLUS_OFFSET;
      show({ index, top, left });
    };
    const gone = () => show(null);
    window.addEventListener("mousemove", move, { passive: true });
    document.addEventListener("mouseleave", gone);
    window.addEventListener("scroll", gone, true);
    editor.on("transaction", gone);
    return () => {
      window.removeEventListener("mousemove", move);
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
        setSpot(null);
      }}
    >
      <Icon name="add" decorative />
    </button>
  );
}
