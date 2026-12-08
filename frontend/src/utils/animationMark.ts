/**
 * Mark an element so a theme animation plays on it once, from the start: the
 * mechanism the one-shot motion atoms share. Arrival (`arrival.ts`,
 * `atoms/arrival.css`) and gulp (`gulp.ts`, `atoms/gulp.css`) are its users.
 *
 * An attribute, not a class, because React owns most elements' `className`
 * and a re-render that changes it would wipe a class mid-animation
 * (frontend/CLAUDE.md, "Mark transcript words and segments with `data-*`
 * attributes").
 */

/** Each element's clearing listener per attribute, so a re-mark replaces it. */
const clearers = new WeakMap<Element, Map<string, (e: Event) => void>>();

/**
 * Set `attr` on `el`, restarting the animation if it is playing already, and
 * clear it when one of `animations` (the `@keyframes` names the attribute
 * starts) ends on `el` itself.
 */
export function markForAnimation(el: Element, attr: string, animations: readonly string[]): void {
  let byAttr = clearers.get(el);
  if (!byAttr) {
    byAttr = new Map();
    clearers.set(el, byAttr);
  }
  const previous = byAttr.get(attr);
  if (previous) {
    el.removeEventListener("animationend", previous);
    el.removeEventListener("animationcancel", previous);
  }
  el.removeAttribute(attr);
  // A reflow between removing and setting restarts the animation.
  void (el as HTMLElement).offsetWidth;
  el.setAttribute(attr, "");
  // Clear it when its own animation ends, so moving the node (a keyed reorder) or showing it again
  // after a collapse cannot replay it. One cut short (the element lost its box: a collapse, a
  // hidden pane) ends in `animationcancel`, not `animationend`. Both bubble from children (a
  // badge's fade-in), so only this element's own animation counts.
  //
  // A restart cancels the old animation, and that `animationcancel` is delivered a frame later,
  // to this listener: so an event while one of the animations is still running on the element is
  // the old one's, not this one's end (WebKit and Chromium, probed 17 Oct 2026).
  const done = (e: Event) => {
    if (e.target !== el || !animations.includes((e as AnimationEvent).animationName)) return;
    const running = (el as HTMLElement).getAnimations?.() ?? [];
    if (running.some((a) => animations.includes((a as CSSAnimation).animationName))) return;
    el.removeEventListener("animationend", done);
    el.removeEventListener("animationcancel", done);
    byAttr.delete(attr);
    el.removeAttribute(attr);
  };
  byAttr.set(attr, done);
  el.addEventListener("animationend", done);
  el.addEventListener("animationcancel", done);
}
