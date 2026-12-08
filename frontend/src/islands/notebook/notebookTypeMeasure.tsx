/**
 * The measuring the Notebook's leading rule needs (docs/design-notebook-type-menu.md §4).
 *
 * `notebook-type.css` turns three numbers into a line height: the column's
 * characters a line, the face's x-height and the size. This measures them from
 * the page as drawn, on resize and whenever Font or Text Size changes, and sets
 * them on `<html>` (one notebook per page, and the drag picture, a copy of the
 * page made off screen, reads the same values). Nothing measured, nothing set:
 * the CSS defaults are the tuned page.
 *
 * The probes go on `document.body`, never inside the editor, whose DOM is
 * ProseMirror's to own.
 */

import { useEffect, useRef } from "react";
import { getNotebookType, setNotebookType, subscribeNotebookType } from "../../contexts/NotebookTypeStore";
import { postNotebookTypePrefs } from "../../shims/bridge";
import { isEmbedded } from "../../utils/embedded";
import "./notebook-type.css";

/** Research prose, for the face's average advance: the face, not the page's own
 *  words, is what is measured, so a page of one line measures the same. */
const SAMPLE =
  "Across the first four sessions, asking for bank details is where momentum goes. Nobody objected " +
  "to the bank itself; what was missing was a reason, given before the ask. Two of the six said they " +
  "would have rung the helpline rather than type the numbers into a form, and one did.";

/** What word breaks leave at a line's end: 77 characters set where 82 fit,
 *  measured on research prose in Georgia at 19 px (8 Dec 2026). */
const WRAP_FILL = 0.94;

const PROPS = ["--bn-nb-cpl", "--bn-nb-xh", "--bn-nb-size-px"] as const;

/** Characters a line must move by before the leading follows. A classic
 *  scrollbar (Windows, Linux) is about 15 px, under 2 characters at 19 px: a
 *  leading that grows the page enough to bring one in, narrowing the column,
 *  must not take the leading back and the scrollbar with it, every frame. */
const CPL_HYSTERESIS = 3;

/** Whether a new count is news: past the hysteresis, or the first one. */
export function cplMoved(previous: number | null, next: number): boolean {
  return previous === null || Math.abs(next - previous) >= CPL_HYSTERESIS;
}

export interface TypeMeasure {
  /** Characters a line, letters and spaces, as Bringhurst counts. */
  cpl: number;
  /** The face's x-height in em. */
  xh: number;
  /** The text size in px. */
  sizePx: number;
}

/** The three numbers from raw lengths, or null when any is not a real length
 *  (a page not laid out yet, or a test DOM). */
export function typeMeasure(columnPx: number, advancePx: number, xHeightPx: number, sizePx: number): TypeMeasure | null {
  if (!(columnPx > 0 && advancePx > 0 && xHeightPx > 0 && sizePx > 0)) return null;
  return {
    cpl: Math.round((WRAP_FILL * columnPx) / advancePx),
    xh: Math.round((xHeightPx / sizePx) * 1000) / 1000,
    sizePx: Math.round(sizePx * 100) / 100,
  };
}

function measure(doc: HTMLElement, cs: CSSStyleDeclaration): TypeMeasure | null {
  // The size as chosen, not as zoomed: View ▸ Zoom scales the root font size
  // (utils/zoom.ts), which changes the px but not the characters a line.
  const rootPx = parseFloat(getComputedStyle(document.documentElement).fontSize) || 16;
  const sizePx = (parseFloat(cs.fontSize) * 16) / rootPx;
  const probe = document.createElement("span");
  probe.setAttribute("aria-hidden", "true");
  probe.style.cssText = "position:absolute;visibility:hidden;white-space:nowrap;line-height:1;inset-block-start:0;inset-inline-start:-10000px";
  probe.style.fontFamily = cs.fontFamily;
  probe.style.fontSize = cs.fontSize;
  const renderedPx = parseFloat(cs.fontSize);
  probe.textContent = SAMPLE;
  document.body.appendChild(probe);
  const advancePx = probe.getBoundingClientRect().width / SAMPLE.length;
  probe.textContent = "";
  probe.style.display = "block";
  probe.style.blockSize = "1ex";
  probe.style.inlineSize = "1px";
  const xHeightPx = probe.getBoundingClientRect().height;
  probe.remove();
  const m = typeMeasure(doc.clientWidth, advancePx, xHeightPx, renderedPx);
  return m && { ...m, sizePx: Math.round(sizePx * 100) / 100 };
}

/** Mounted inside the lens's `.bn-notebook`; draws nothing. Also the Mac's way
 *  in: the Format menu and the toolbar popover send `setNotebookFont` /
 *  `setNotebookSize`, and the values are mirrored back to them. Here, with the
 *  lens, rather than in AppLayout, so none of it is first-paint code; off the
 *  Notebook those items are dimmed, and the Mac seeds their ticks from the
 *  saved preferences. */
export function NotebookTypeMeasure() {
  const ref = useRef<HTMLSpanElement>(null);
  useEffect(() => {
    const onMenu = (e: Event) => {
      const detail = (e as CustomEvent<{ action?: string; payload?: { value?: unknown } }>).detail;
      // The store ignores a value it does not know.
      if (detail?.action === "setNotebookFont") setNotebookType("font", detail.payload?.value);
      else if (detail?.action === "setNotebookSize") setNotebookType("size", detail.payload?.value);
    };
    window.addEventListener("bn:menu-action", onMenu);
    let unsubscribe = () => {};
    if (isEmbedded()) {
      const post = () => postNotebookTypePrefs(getNotebookType());
      post();
      unsubscribe = subscribeNotebookType(post);
    }
    return () => {
      window.removeEventListener("bn:menu-action", onMenu);
      unsubscribe();
    };
  }, []);
  useEffect(() => {
    const section = ref.current?.closest<HTMLElement>(".bn-notebook");
    if (!section || typeof ResizeObserver === "undefined") return;
    const root = document.documentElement;
    let frame = 0;
    // What the last measure saw. The observer fires on every height change too
    // (each line typed, each card loaded); only a new width, face or size is
    // worth the probes and their two forced layouts.
    let seen = "";
    let cpl: number | null = null;
    const run = () => {
      frame = 0;
      const doc = section.querySelector<HTMLElement>(".bn-nb-doc");
      if (!doc) return;
      const cs = getComputedStyle(doc);
      const key = `${doc.clientWidth}|${cs.fontFamily}|${cs.fontSize}|${root.style.fontSize}`;
      if (key === seen) return;
      const m = measure(doc, cs);
      if (!m) return;
      const faceOrSize = seen.split("|").slice(1).join("|") !== key.split("|").slice(1).join("|");
      seen = key;
      if (faceOrSize || cplMoved(cpl, m.cpl)) {
        cpl = m.cpl;
        root.style.setProperty("--bn-nb-cpl", String(m.cpl));
      }
      root.style.setProperty("--bn-nb-xh", String(m.xh));
      root.style.setProperty("--bn-nb-size-px", String(m.sizePx));
    };
    const schedule = () => {
      if (!frame) frame = requestAnimationFrame(run);
    };
    // The section's content box narrows with the window and with the size (the
    // measure is in em); the face changes neither, so the store says when.
    const ro = new ResizeObserver(schedule);
    ro.observe(section);
    const unsubscribe = subscribeNotebookType(schedule);
    // A web font arriving changes the face's metrics, not the computed family.
    void document.fonts?.ready.then(() => {
      seen = "";
      schedule();
    });
    schedule();
    return () => {
      ro.disconnect();
      unsubscribe();
      if (frame) cancelAnimationFrame(frame);
      for (const p of PROPS) root.style.removeProperty(p);
    };
  }, []);
  return <span ref={ref} hidden aria-hidden="true" />;
}
