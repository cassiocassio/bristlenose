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
 * It sits on the seam below the block (owner, 8 Dec 2026, the grip lab): it
 * adds there, so it is drawn there, centred in the gap to the next block, with
 * the drop line on the seam while it is under the pointer. Beside it, toward
 * the page, the grip, as deep as its block.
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
 * drag moves it, or every picked block when it is one of them. A heading's
 * grip carries its section, as ⌥⌘↑/↓ moves it; picked first, the heading moves
 * alone (a selection beats the section; owner, 8 Dec 2026), and its tooltip
 * says so. Pointer only, as the + is: Shift-↑/↓ and ⌥⌘↑/↓ are the keyboard's way.
 */

import { useEffect, useRef, useState } from "react";
import type { Editor } from "@tiptap/react";
import { TextSelection, type Transaction } from "@tiptap/pm/state";
import { Icon } from "../../components/Icon";
import { useTranslation } from "react-i18next";
import { GUTTER, asPicked, blockStart, extendPick, gripPick, pickKey, pickedBlocks, remScale, sectionSpan, startCarry } from "./blockSelection";
import { liftLook } from "./carryLook";
import "./gutter-grip.css";
import { OPEN_MENU } from "./insertMenu";
import { FROM_SERVER } from "./evidence";

interface Spot {
  index: number;
  /** Whether the + is drawn: its seam can be seen. The grip may be drawn without it. */
  plus: boolean;
  /** A heading picked: its grip moves it alone (its tooltip says so). */
  alone: boolean;
  top: number;
  left: number;
  /** Where a text block's grip goes (a card has its own), or null. */
  grip: number | null;
  /** Its top and height: the block's own, as a card's grip is the card's. */
  gripTop: number;
  gripHeight: number;
  /** The seam the + adds at: where the drop line is drawn, and how wide. */
  seam: number;
  lineLeft: number;
  lineWidth: number;
}

/** The margin, from the page outward (owner, 8 Dec 2026, the grip lab's "As
 *  built"): 8 px, the grip's 24 px target, 8 px, the + (tests/test_notebook_plus_size.py
 *  holds these and notebook.css equal). At a root size of 16 px: the stylesheet
 *  draws them in rem, so the page's zoom scales them (`remScale`). */
const PLUS_SIZE = 24; // notebook.css .bn-nb-plus, 1.5rem (WCAG 2.5.8)
export const GRIP_WIDTH = 24; // notebook.css .bn-nb-grip, 1.5rem
export const GRIP_EDGE = 8; // between the grip and the page, 0.5rem
export const PLUS_GAP = 8; // between the + and the grip
/** How far into the gutter the + is drawn. */
const PLUS_OFFSET = GRIP_EDGE + GRIP_WIDTH + PLUS_GAP + PLUS_SIZE;
/** The gap below the page's last block, where the + sits with none to measure. */
const LAST_GAP = 12;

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
  const { t } = useTranslation("notebook");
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
      const key = next
        ? `${next.index}:${next.plus}:${next.alone}:${next.top}:${next.left}:${next.grip}:${next.gripTop}:${next.gripHeight}`
        : "";
      if (key === drawn.current) return;
      drawn.current = key;
      setSpot(next);
    };
    /** Where the pointer last was: the + is placed again from it when the page
     *  changes under a still pointer. */
    let last: { clientX: number; clientY: number } | null = null;
    const move = (e: { clientX: number; clientY: number; buttons: number; target?: EventTarget | null }) => {
      last = { clientX: e.clientX, clientY: e.clientY };
      // A held button is a selection or a drag, not a reach for the +; unless
      // it is a press on the + itself.
      if (e.buttons) return pressing.current ? undefined : show(null);
      pressing.current = false; // released outside the window, where no mouseup reaches us
      // No mousemove reaches the page during a drag: one with no button down
      // means it is over, whether or not its dragend arrived (review, 8 Dec).
      dragging.current = false;
      // On the + or the grip, they stay: the + on the seam reaches into the
      // next block's height, which would otherwise move it away from under
      // the pointer.
      if (e.target instanceof Element && e.target.closest(".bn-nb-plus, .bn-nb-text-grip")) return;
      place(e);
    };
    /** The + beside the block under the pointer, or none. Leaves the state of a
     *  press alone: a change under a held press re-places the + without ending
     *  the press (review, 6 Dec: it read the press as over, and the + went). */
    const place = (e: { clientX: number; clientY: number }) => {
      const page = dom.getBoundingClientRect();
      // The stylesheet's sizes in pixels at the page's zoom (review, 8 Dec 2026).
      const k = remScale();
      const plusSize = PLUS_SIZE * k;
      const plusOffset = PLUS_OFFSET * k;
      const rtl = getComputedStyle(dom).direction === "rtl";
      // The report's centre column bounds the gutter: never over a sidebar.
      const column = (dom.closest(".center") ?? document.documentElement).getBoundingClientRect();
      const left = rtl ? page.right + plusOffset - plusSize : page.left - plusOffset;
      if (left < column.left || left + plusSize > column.right) return show(null); // no room: / and Insert… remain
      const reach = GUTTER * k;
      const inX = rtl
        ? e.clientX >= page.left && e.clientX <= Math.min(page.right + reach, column.right)
        : e.clientX >= Math.max(page.left - reach, column.left) && e.clientX <= page.right;
      if (!inX || e.clientY < page.top || e.clientY >= page.bottom) return show(null);
      const index = blockAtHeight(editor, e.clientY);
      // The title has no line above it to start: the page's own first line is below it.
      if (index < 0 || editor.state.doc.child(index).type.name === "title") return show(null);
      const r = dom.children[index].getBoundingClientRect();
      // The seam: half way across the gap to the next block.
      const next = dom.children[index + 1];
      const below = next ? Math.max(0, next.getBoundingClientRect().top - r.bottom) : LAST_GAP * k;
      const seam = r.bottom + below / 2;
      const top = Math.round(seam - plusSize / 2);
      const midX = r.left + r.width / 2;
      // The + only where its seam can be seen: not scrolled away, not under the
      // sticky toolbar. Probed just inside the block: below the last block the
      // seam is outside the page (review, 8 Dec 2026).
      const plus =
        top >= 0 && top + plusSize <= window.innerHeight && shows(dom, midX, Math.min(seam, r.bottom - 1));
      // A text block's grip, where a card's sits: beside the block's edge, as
      // deep as the block (notebook.css .bn-nb-grip), wherever any of the block
      // can be seen, so a block cut by the window can still be picked up.
      const node = editor.state.doc.child(index);
      const seen = r.bottom > 0 && r.top < window.innerHeight
        && shows(dom, midX, (Math.max(r.top, 0) + Math.min(r.bottom, window.innerHeight)) / 2);
      const grip = node.isAtom || !seen
        ? null
        : Math.round(rtl ? r.right + GRIP_EDGE * k : r.left - (GRIP_EDGE + GRIP_WIDTH) * k);
      if (!plus && grip === null) return show(null);
      show({
        index,
        plus,
        alone: node.type.name === "heading" && pickedBlocks(editor.state.selection).includes(index),
        top,
        left: Math.round(left),
        grip,
        gripTop: Math.round(r.top),
        gripHeight: Math.round(r.height),
        seam: Math.round(seam - 1),
        lineLeft: Math.round(r.left),
        lineWidth: Math.round(r.width),
      });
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
      if (!last) return;
      // Resting on the + or the grip, they stay, as for a move (review, 8 Dec 2026):
      // a server change would otherwise move the + to the next seam under the pointer.
      const under = typeof document.elementFromPoint === "function" ? document.elementFromPoint(last.clientX, last.clientY) : null;
      if (under?.closest(".bn-nb-plus, .bn-nb-text-grip")) return;
      place(last);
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
  const plus = !spot.plus ? null : (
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
  // Where it adds, drawn while the + is under the pointer (notebook.css).
  const cue = !spot.plus ? null : (
    <span
      className="bn-nb-plus-cue"
      aria-hidden="true"
      style={{ top: spot.seam, left: spot.lineLeft, width: spot.lineWidth }}
    />
  );
  if (spot.grip === null) {
    return (
      <>
        {plus}
        {cue}
      </>
    );
  }
  const index = spot.index;
  // A heading's grip carries its section, unless the heading is picked (owner, 8 Dec 2026).
  const section = index < view.state.doc.childCount && view.state.doc.child(index).type.name === "heading" && !spot.alone;
  return (
    <>
      {plus}
      {cue}
      <span
        className="bn-nb-grip bn-nb-text-grip"
        aria-hidden="true"
        draggable
        title={t(section ? "grip.moveSection" : "grip.move")}
        style={{ top: spot.gripTop, left: spot.grip, height: spot.gripHeight }}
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
          // Picked: what is picked. Not: the block, and a heading's section.
          const span = sectionSpan(view.state.doc, index);
          const blocks = picked.includes(index) ? [...picked] : Array.from({ length: span }, (_, k) => index + k);
          startCarry(view, blocks, e.dataTransfer);
          liftLook(view, blocks, e.nativeEvent);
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
