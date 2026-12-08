/**
 * The flash on the thing a link landed on (docs/design-arrival-flash.md).
 *
 * Every destination calls `markArrived` on the element it scrolled to: the transcript paragraph,
 * the quote card or group heading, the screen's title in Screens, the asking in Discussion.
 * The look lives in one place, `theme/atoms/arrival.css`, driven by the `--bn-arrival-*` tokens.
 * The marking (an attribute, restart, clear on its own end) is `animationMark.ts`, shared with
 * the gulp.
 */

import { markForAnimation } from "./animationMark";

const ANIMATIONS = ["bn-arrival"] as const;

/** Flash `el`, from the start if it is flashing already. */
export function markArrived(el: Element): void {
  markForAnimation(el, "data-arrived", ANIMATIONS);
}
