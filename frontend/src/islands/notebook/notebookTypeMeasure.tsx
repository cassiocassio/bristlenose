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
import { subscribeNotebookType } from "../../contexts/NotebookTypeStore";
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

function measure(doc: HTMLElement): TypeMeasure | null {
  const cs = getComputedStyle(doc);
  const sizePx = parseFloat(cs.fontSize);
  const probe = document.createElement("span");
  probe.setAttribute("aria-hidden", "true");
  probe.style.cssText = "position:absolute;visibility:hidden;white-space:nowrap;line-height:1;inset-block-start:0;inset-inline-start:-10000px";
  probe.style.fontFamily = cs.fontFamily;
  probe.style.fontSize = cs.fontSize;
  probe.textContent = SAMPLE;
  document.body.appendChild(probe);
  const advancePx = probe.getBoundingClientRect().width / SAMPLE.length;
  probe.textContent = "";
  probe.style.display = "block";
  probe.style.blockSize = "1ex";
  probe.style.inlineSize = "1px";
  const xHeightPx = probe.getBoundingClientRect().height;
  probe.remove();
  return typeMeasure(doc.clientWidth, advancePx, xHeightPx, sizePx);
}

/** Mounted inside the lens's `.bn-notebook`; draws nothing. */
export function NotebookTypeMeasure() {
  const ref = useRef<HTMLSpanElement>(null);
  useEffect(() => {
    const section = ref.current?.closest<HTMLElement>(".bn-notebook");
    if (!section || typeof ResizeObserver === "undefined") return;
    const root = document.documentElement;
    let frame = 0;
    const run = () => {
      frame = 0;
      const doc = section.querySelector<HTMLElement>(".bn-nb-doc");
      const m = doc ? measure(doc) : null;
      if (!m) return;
      root.style.setProperty("--bn-nb-cpl", String(m.cpl));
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
    void document.fonts?.ready.then(schedule);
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
