/**
 * The notebook's undo clock (docs/design-notebook.md §13, `undoTimeline.ts`):
 * one counter stamps every act in either history, so the newer of two acts is
 * the one with the higher stamp. A counter, not a time: no two acts tie, and
 * no clock is read.
 */

let seq = 0;

/** The next stamp: higher is newer. */
export function tick(): number {
  seq += 1;
  return seq;
}
