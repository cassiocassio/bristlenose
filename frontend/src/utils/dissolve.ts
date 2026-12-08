/**
 * Blow a piece of a card away: it turns to dust drifting off, then the card
 * closes over the gap. A version of Safari's Hide Distracting Items (owner,
 * 8 Dec 2026; docs/design-notebook-editing-generated.md §0). The classes are
 * the design system's (`theme/molecules/editable-piece.css`); this module only
 * draws the dust, which CSS cannot, and sequences the two beats.
 *
 * Any element can go this way: nothing here knows what a card is. With reduced
 * motion there is no dust, only a short fade and the close.
 */

/** The design system's durations (`editable-piece.css`, on `.bn-pieces`), read
 *  from the element, so CSS and this script have one source. The fallbacks are
 *  the same values, for an element outside a card. */
function ms(el: HTMLElement, name: string, fallback: number): number {
  const raw = getComputedStyle(el).getPropertyValue(name).trim();
  const n = parseFloat(raw);
  if (!Number.isFinite(n)) return fallback;
  return raw.endsWith("ms") ? n : raw.endsWith("s") ? n * 1000 : n;
}

const DUST_LIFE_MS = 460;
/** The sweep: the left edge goes first, the right edge this much later. */
const SWEEP_MS = 160;

function reducedMotion(): boolean {
  return typeof window !== "undefined" && window.matchMedia?.("(prefers-reduced-motion: reduce)").matches === true;
}

/** Specks of the element's own ink drifting up and away, over a canvas laid on
 *  top of it. Draws nothing where there is no canvas (jsdom, old engines). */
function dust(el: HTMLElement): void {
  const r = el.getBoundingClientRect();
  if (r.width < 1 || r.height < 1) return;
  const canvas = document.createElement("canvas");
  const ctx = canvas.getContext?.("2d");
  if (!ctx) return;
  const pad = 48;
  const dpr = window.devicePixelRatio || 1;
  const w = r.width + pad * 2;
  const h = r.height + pad * 2;
  canvas.width = Math.round(w * dpr);
  canvas.height = Math.round(h * dpr);
  canvas.setAttribute("aria-hidden", "true");
  Object.assign(canvas.style, {
    position: "fixed",
    left: `${r.left - pad}px`,
    top: `${r.top - pad}px`,
    width: `${w}px`,
    height: `${h}px`,
    pointerEvents: "none",
    zIndex: "20",
  });
  document.body.appendChild(canvas);
  ctx.scale(dpr, dpr);
  const ink = getComputedStyle(el).color;
  const count = Math.max(50, Math.min(480, Math.round((r.width * r.height) / 80)));
  const specks = Array.from({ length: count }, () => {
    const x = pad + Math.random() * r.width;
    return {
      x,
      y: pad + Math.random() * r.height,
      vx: 0.5 + Math.random() * 1.8,
      vy: -0.4 - Math.random() * 1.3,
      delay: ((x - pad) / r.width) * SWEEP_MS,
      size: 0.8 + Math.random() * 1.7,
    };
  });
  const start = performance.now();
  const frame = (now: number) => {
    const t = now - start;
    let alive = false;
    ctx.clearRect(0, 0, w, h);
    ctx.fillStyle = ink;
    for (const s of specks) {
      const k = t - s.delay;
      if (k < 0) {
        alive = true;
        continue;
      }
      const life = Math.min(1, k / DUST_LIFE_MS);
      if (life < 1) alive = true;
      ctx.globalAlpha = (1 - life) * 0.8;
      ctx.fillRect(s.x + (s.vx * k) / 16, s.y + (s.vy * k) / 16, s.size, s.size);
    }
    if (alive && t < DUST_LIFE_MS + SWEEP_MS + 200) requestAnimationFrame(frame);
    else canvas.remove();
  };
  requestAnimationFrame(frame);
}

/** Dissolve `el`, then close the space it took. Resolves once it takes no room,
 *  when the caller removes it for good (from its state, so React agrees). */
export function dissolve(el: HTMLElement): Promise<void> {
  const reduce = reducedMotion();
  const going = reduce ? ms(el, "--bn-piece-reduced-duration", 120) : ms(el, "--bn-piece-going-duration", 260);
  const closing = reduce ? 0 : ms(el, "--bn-piece-closing-duration", 230);
  if (!reduce) dust(el);
  el.classList.add("bn-piece-going");
  return new Promise((resolve) => {
    window.setTimeout(
      () => {
        el.style.height = `${el.offsetHeight}px`;
        requestAnimationFrame(() => {
          el.classList.add("bn-piece-closing");
          el.style.height = "0px";
        });
        window.setTimeout(resolve, closing);
      },
      going,
    );
  });
}

/** Undo the look of `dissolve` on an element that stays (a write that failed). */
export function undissolve(el: HTMLElement): void {
  el.classList.remove("bn-piece-going", "bn-piece-closing");
  el.style.height = "";
}
