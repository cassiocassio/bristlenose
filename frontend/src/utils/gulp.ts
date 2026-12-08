/**
 * Gulp: a destination acknowledges what was just put in it, with one small
 * grow-and-settle (or, under reduced motion, a lift of its ink), so the eye
 * sees where the thing went. The look is `theme/atoms/gulp.css`, driven by the
 * `--bn-gulp-*` tokens; the Mac's native views play the same numbers through
 * `.gulp()` (desktop/Bristlenose/Bristlenose/Gulp.swift).
 *
 * Call it once, on success, on the destination: never on a remove or a
 * refusal, and not when the destination is what the researcher is already
 * looking at (an active tab). First user: the Notebook tab
 * (`islands/notebook/notebookGulp.ts`).
 *
 * The marking is the arrival flash's (`arrival.ts`, `markArrived`), kept as
 * its own copy on purpose: the arrival flash is on every page's first paint
 * and the gulp is not, and sharing one module split it into a chunk of its own
 * that first paint paid for (`scripts/check-bundle-budget.py`, 8 Dec 2026).
 * A fix to one is a fix to both.
 *
 * An attribute, not a class, because React owns most elements' `className`
 * and a re-render would wipe a class mid-gulp.
 */

const ATTR = "data-gulp";
/** Both keyframes the mark starts: the gulp, and its reduced-motion form. */
const ANIMATIONS = ["bn-gulp", "bn-gulp-lit"];

/** The clearing listener of each element's current gulp, so a re-mark replaces it. */
const clearers = new WeakMap<Element, (e: Event) => void>();

/** Gulp `el`, from the start if it is gulping already (two adds, two gulps). */
export function markGulp(el: Element): void {
  const previous = clearers.get(el);
  if (previous) {
    el.removeEventListener("animationend", previous);
    el.removeEventListener("animationcancel", previous);
  }
  el.removeAttribute(ATTR);
  // A reflow between removing and setting restarts the animation.
  void (el as HTMLElement).offsetWidth;
  el.setAttribute(ATTR, "");
  // Clear it when its own gulp ends, so a node shown again or moved does not
  // gulp twice (review, 8 Dec 2026). A gulp cut short ends in `animationcancel`.
  // Both bubble from children, so only this element's own gulp counts; and a
  // restart's cancel of the old gulp lands a frame later, while the new one
  // runs, so an event while a gulp is still running is not this one's end
  // (frontend/gotchas.md, "remove-reflow-set").
  const done = (e: Event) => {
    if (e.target !== el || !ANIMATIONS.includes((e as AnimationEvent).animationName)) return;
    const running = (el as HTMLElement).getAnimations?.() ?? [];
    if (running.some((a) => ANIMATIONS.includes((a as CSSAnimation).animationName))) return;
    el.removeEventListener("animationend", done);
    el.removeEventListener("animationcancel", done);
    clearers.delete(el);
    el.removeAttribute(ATTR);
  };
  clearers.set(el, done);
  el.addEventListener("animationend", done);
  el.addEventListener("animationcancel", done);
}
