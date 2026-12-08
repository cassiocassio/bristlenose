/**
 * The gutter's + (docs/design-notebook.md §9.2, the mockup's `.nb-plus`): beside
 * the block under the pointer, a + that starts an empty line below it and opens
 * the insert menu there. Pointer only, as the format bar is: `/` is the
 * keyboard's way, and on the Mac Format ▸ Insert… (⇧⌘I) too, which below a
 * selected card or blocks does what the + does (the browser has no such key:
 * Ctrl+Shift+I opens the developer tools on Windows). So it is out of the tab
 * order and hidden from assistive technology. Not while the page is only being
 * read.
 *
 * It follows the pointer across the page **and its gutter**, found by height,
 * not by what is under the pointer: the + sits in the gutter, outside the
 * page, so a pointer on its way there crosses empty space, and a + that went
 * when the pointer left the page could never be reached (review). It stands
 * outside the evidence grip, which keeps the gutter nearer the page.
 *
 * Beside a text block (a paragraph, a heading, a list, a divider) a grip comes
 * with it, where a card's own grip sits (8 Dec; the lab's grip table,
 * docs/design-notebook-margin-states.md §5): a click picks the block, ⌘-click
 * (Ctrl-click off the Mac) adds it to the picked blocks or takes it out, and a
 * drag moves it, or every picked block when it is one of them. Pointer only,
 * as the + is: Shift-↑/↓ and ⌥⌘↑/↓ are the keyboard's way.
 */

import { useEffect, useRef, useState } from "react";
import type { Editor } from "@tiptap/react";
import { TextSelection, type Transaction } from "@tiptap/pm/state";
import { Icon } from "../../components/Icon";
import { GUTTER, asPicked, blockStart, extendPick, gripPick, pickKey, pickedBlocks, startCarry } from "./blockSelection";
import "./gutter-grip.css";
import { OPEN_MENU } from "./insertMenu";
import { FROM_SERVER } from "./evidence";

interface Spot {
  index: number;
  top: number;
  left: number;
  /** Where a text block's grip goes (a card has its own), or null. */
  grip: number | null;
  /** Its top: a card's grip sits 0.25rem below the card's top. */
  gripTop: number;
}

/** How far into the gutter the + is drawn, and how far the pointer may stray. */
const PLUS_OFFSET = 50;
const PLUS_SIZE = 24; // notebook.css .bn-nb-plus, 1.5rem (WCAG 2.5.8; tests/test_notebook_plus_size.py)
const GRIP_WIDTH = 16; // notebook.css .bn-nb-grip, 1rem

/** A theme length (`1.5rem`, `24px`) in pixels; null when it is not one. The
 *  theme writes its spaces in rem, which are the root's font size each. */
export function lengthPx(value: string): number | null {
  const m = /^\s*(-?[\d.]+)(rem|px)\s*$/.exec(value);
  if (!m) return null;
  const n = parseFloat(m[1]);
  return m[2] === "px" ? n : n * (parseFloat(getComputedStyle(document.documentElement).fontSize) || 16);
}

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
  /** A press on the + is held: moves with the button down keep it (it acts on
   *  release, inside it; docs/design-notebook-margin-states.md, F4). */
  const pressing = useRef(false);
  /** A drag from a text block's grip is under way: the grip stays drawn, where
   *  it was, until it ends. Taken away mid-drag (a scroll, the page turning
   *  read-only), its dragend never fires, and the drag's state would outlive
   *  it (review, 8 Dec). */
  const dragging = useRef(false);

  useEffect(() => {
    if (!editable) return; // nothing tracked; nothing is drawn either, but a grip mid-drag
    const dom = editor.view.dom;
    const show = (next: Spot | null) => {
      if (dragging.current) return;
      const key = next ? `${next.index}:${next.top}:${next.left}:${next.grip}` : "";
      if (key === drawn.current) return;
      drawn.current = key;
      setSpot(next);
    };
    /** Where the pointer last was: the + is placed again from it when the page
     *  changes under a still pointer. */
    let last: { clientX: number; clientY: number } | null = null;
    const move = (e: { clientX: number; clientY: number; buttons: number }) => {
      last = { clientX: e.clientX, clientY: e.clientY };
      // A held button is a selection or a drag, not a reach for the +; unless
      // it is a press on the + itself.
      if (e.buttons) return pressing.current ? undefined : show(null);
      pressing.current = false; // released outside the window, where no mouseup reaches us
      // No mousemove reaches the page during a drag: one with no button down
      // means it is over, whether or not its dragend arrived (review, 8 Dec).
      dragging.current = false;
      place(e);
    };
    /** The + beside the block under the pointer, or none. Leaves the state of a
     *  press alone: a change under a held press re-places the + without ending
     *  the press (review, 6 Dec: it read the press as over, and the + went). */
    const place = (e: { clientX: number; clientY: number }) => {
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
      // A text block's grip, where a card's sits: the theme's large space
      // outside the block's edge (notebook.css .bn-nb-grip).
      const node = editor.state.doc.child(index);
      const space = lengthPx(getComputedStyle(dom).getPropertyValue("--bn-space-lg")) ?? 24;
      const grip = node.isAtom ? null : Math.round(rtl ? r.right + space - GRIP_WIDTH : r.left - space);
      const gripTop = Math.round(r.top + (lengthPx("0.25rem") ?? 4));
      // Beside the block's first line, and only where that line can be seen:
      // not scrolled away, not under the sticky toolbar.
      if (top < 0 || top + PLUS_SIZE > window.innerHeight || !shows(dom, r.left + r.width / 2, top + PLUS_SIZE / 2)) {
        return show(null);
      }
      show({ index, top, left: Math.round(left), grip, gripTop });
    };
    const gone = () => show(null);
    // The pointer left the window: nothing is under it here any more, so no
    // later change may draw the + at where it last was (review, 6 Dec).
    const left = () => {
      last = null;
      show(null);
    };
    // Typing puts the + away. The next change that is not typing (the server's,
    // a caret move, the drop line), or a pointer move, places it again from
    // where the pointer rests, so it never blinks out under a still pointer (F3).
    const changed = ({ transaction }: { transaction: Transaction }) => {
      if (transaction.docChanged && !transaction.getMeta(FROM_SERVER)) return gone();
      if (last) place(last);
    };
    const released = () => {
      pressing.current = false;
    };
    window.addEventListener("mousemove", move, { passive: true });
    window.addEventListener("mouseup", released, true);
    document.addEventListener("mouseleave", left);
    window.addEventListener("scroll", gone, true);
    window.addEventListener("resize", gone);
    editor.on("transaction", changed);
    return () => {
      // Read-only, or a new editor: no + left over from before, at an index
      // the page may no longer have (review).
      show(null);
      window.removeEventListener("mousemove", move);
      window.removeEventListener("mouseup", released, true);
      window.removeEventListener("resize", gone);
      document.removeEventListener("mouseleave", left);
      window.removeEventListener("scroll", gone, true);
      editor.off("transaction", changed);
    };
  }, [editor, editable]);

  if (!spot || (!editable && !dragging.current)) return null;
  const view = editor.view;
  const plus = (
    <button
      type="button"
      className="bn-nb-plus"
      tabIndex={-1}
      aria-hidden="true"
      style={{ top: spot.top, left: spot.left }}
      // The press keeps the editor's focus; the release inside the + acts, so a
      // press moved off it is cancelled, as a Mac button is (F4).
      onMouseDown={(e) => {
        e.preventDefault();
        pressing.current = true;
      }}
      onClick={() => {
        pressing.current = false;
        if (editor.isEditable) addBelow(editor, spot.index);
        drawn.current = "";
        setSpot(null);
      }}
    >
      <Icon name="add" decorative />
    </button>
  );
  if (spot.grip === null) return plus;
  const index = spot.index;
  return (
    <>
      {plus}
      <span
        className="bn-nb-grip bn-nb-text-grip"
        aria-hidden="true"
        draggable
        style={{ top: spot.gripTop, left: spot.grip }}
        // Held, the grip stays drawn while the press turns into a drag.
        onMouseDown={() => {
          pressing.current = true;
        }}
        onClick={(e) => {
          pressing.current = false;
          if (index >= view.state.doc.childCount) return; // the page changed under it
          // Shift-click extends the selection to this block (owner, 8 Dec 2026).
          const extended = e.shiftKey && !e.metaKey && !e.ctrlKey && !e.altKey ? extendPick(view.state, index) : null;
          view.dispatch(asPicked(view.state.tr.setSelection(extended ?? gripPick(view.state, index, pickKey(e)))));
          view.focus();
        }}
        onDragStart={(e) => {
          if (index >= view.state.doc.childCount) return e.preventDefault();
          dragging.current = true;
          const picked = pickedBlocks(view.state.selection);
          startCarry(view, picked.includes(index) ? [...picked] : [index], e.dataTransfer);
          const block = view.nodeDOM(blockStart(view.state.doc, index));
          if (block instanceof Element) e.dataTransfer.setDragImage(block, 0, 0);
        }}
        onDragEnd={() => {
          pressing.current = false;
          dragging.current = false;
          // A drop on the page ends the drag there; one anywhere else ends here.
          (view as unknown as { dragging: unknown }).dragging = null;
          // The press took the keyboard from the page; it goes back.
          if (!view.isDestroyed) view.focus();
          drawn.current = "";
          setSpot(null);
        }}
      />
    </>
  );
}
