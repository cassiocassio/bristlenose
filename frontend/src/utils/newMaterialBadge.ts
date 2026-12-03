/**
 * newMaterialBadge — the "New" badge's half of the marker: dismissing it, and
 * its highlighter stroke, painted from the badge's place on screen (see
 * `inkStroke`) by one painter every badge on the page shares. Split from
 * `newMaterial.ts` so the Contents sidebar, which is in the first-paint
 * bundle, carries only the reading half.
 *
 * Design and the owner's choices (1–3 Dec 2026):
 * docs/mockups/new-badge-led-decay.html, docs/design-curation-persistence-plan.md §3c.
 *
 * @module newMaterialBadge
 */

import { NEW_DISMISSED_EVENT, STORAGE_PREFIX, type NewDismissedDetail } from "./newMaterial";

/** Record a dismissal and tell the rest of the page. */
export function dismissNew(key: string, newSince: string): void {
  try {
    localStorage.setItem(STORAGE_PREFIX + key, newSince);
  } catch {
    // localStorage unavailable: dismissed for this view only.
  }
  document.dispatchEvent(
    new CustomEvent<NewDismissedDetail>(NEW_DISMISSED_EVENT, { detail: { key, newSince } }),
  );
}


// ── The highlighter's stroke, from scroll position ─────────────────────────

/** Where the stroke draws: the badge's centre rising from 95% to 65% of the
 *  viewport's height draws the ink left to right. */
const DRAW_FROM = 0.95;
const DRAW_TO = 0.65;

const clamp01 = (v: number) => Math.max(0, Math.min(1, v));

export interface InkStroke {
  /** Left end of the ink, 0..1 across the word. Rises as the ink wipes off. */
  from: number;
  /** Right end of the ink, 0..1 across the word. Rises as the ink draws. */
  to: number;
}

export interface InkPlace {
  /** The badge's centre as a fraction of the viewport's height (0 top, 1 bottom). */
  y: number;
  /** How far the heading has risen past its landing spot (the place a Contents
   *  click puts it, just under the toolbar), in heading heights: 0 at the spot,
   *  1 a whole heading above it. Negative while it is still below. */
  pastLanding: number;
  /** The page cannot scroll any further down. */
  atBottom: boolean;
}

/**
 * The stroke for a badge at a place on screen. A pure function of position, no
 * clock: scroll slowly and it draws slowly, stop and it stops, scroll back and
 * it redraws exactly.
 *
 * It draws as the heading rises through the lower third, and stays whole until
 * the heading passes its landing spot, then wipes off onward (the tail chasing
 * the head) over one heading's height as it goes under the toolbar. So a
 * heading reached by a Contents click, or the first heading at the top of the
 * page, shows its ink whole; and on a page that cannot scroll further, a
 * heading in view is drawn whole even if it never rose to the middle.
 */
export function inkStroke({ y, pastLanding, atBottom }: InkPlace): InkStroke {
  const to = atBottom && y < 1 ? 1 : clamp01((DRAW_FROM - y) / (DRAW_FROM - DRAW_TO));
  return { from: clamp01(pastLanding), to };
}

// One painter for every badge on the page: one scroll and resize listener and
// one ResizeObserver (a filter or a sidebar that moves the layout without a
// scroll), all rects read before any style is written, unchanged values skipped.
const inked = new Map<HTMLElement, string>();
let raf = 0;
let resizeObserver: ResizeObserver | null = null;
let motionQuery: MediaQueryList | null = null;

function reducedMotion(): boolean {
  return motionQuery?.matches ?? false;
}

function paintAll(): void {
  raf = 0;
  const h = window.innerHeight;
  if (!h) return;
  const reduce = reducedMotion();
  const root = document.documentElement;
  const atBottom = window.scrollY + h >= root.scrollHeight - 2;
  const strokes: Array<[HTMLElement, InkStroke]> = [];
  for (const el of inked.keys()) {
    if (reduce) {
      strokes.push([el, { from: 0, to: 1 }]);
      continue;
    }
    const r = el.getBoundingClientRect();
    const heading = (el.closest("h1, h2, h3") as HTMLElement | null) ?? el;
    const hr = heading.getBoundingClientRect();
    const landing = parseFloat(getComputedStyle(heading).scrollMarginTop) || 0;
    strokes.push([el, inkStroke({
      y: (r.top + r.height / 2) / h,
      pastLanding: (landing - hr.top) / Math.max(1, hr.height),
      atBottom,
    })]);
  }
  for (const [el, { from, to }] of strokes) {
    const value = `${from.toFixed(4)} ${to.toFixed(4)}`;
    if (inked.get(el) === value) continue;
    inked.set(el, value);
    el.style.setProperty("--bn-new-from", from.toFixed(4));
    el.style.setProperty("--bn-new-to", to.toFixed(4));
  }
}

function schedule(): void {
  if (!raf) raf = window.requestAnimationFrame(paintAll);
}

/**
 * Keep a badge's highlighter in step with the page. Writes the stroke's two
 * ends as inline custom properties (`--bn-new-from`, `--bn-new-to`), never
 * React state, so scrolling re-renders nothing. Returns the unregister.
 */
export function registerInk(el: HTMLElement): () => void {
  if (inked.size === 0) {
    window.addEventListener("scroll", schedule, { passive: true });
    window.addEventListener("resize", schedule, { passive: true });
    if (typeof ResizeObserver === "function") {
      resizeObserver = new ResizeObserver(schedule);
      resizeObserver.observe(document.body);
    }
    if (typeof window.matchMedia === "function") {
      motionQuery = window.matchMedia("(prefers-reduced-motion: reduce)");
      motionQuery.addEventListener?.("change", schedule);
    }
  }
  inked.set(el, "");
  paintAll();
  return () => {
    inked.delete(el);
    if (inked.size > 0) return;
    window.removeEventListener("scroll", schedule);
    window.removeEventListener("resize", schedule);
    resizeObserver?.disconnect();
    resizeObserver = null;
    motionQuery?.removeEventListener?.("change", schedule);
    motionQuery = null;
    if (raf) window.cancelAnimationFrame(raf);
    raf = 0;
  };
}
