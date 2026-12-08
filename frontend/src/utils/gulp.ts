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
 * (`NavBar.tsx`, on `notebookPulse.ts`).
 */

import { markForAnimation } from "./animationMark";

/** Both keyframes the mark starts: the gulp, and its reduced-motion form. */
const ANIMATIONS = ["bn-gulp", "bn-gulp-lit"] as const;

/** Gulp `el`, from the start if it is gulping already (two adds, two gulps). */
export function markGulp(el: Element): void {
  markForAnimation(el, "data-gulp", ANIMATIONS);
}
