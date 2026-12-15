/**
 * The time a quote shows and where its recording opens: when its first word is said.
 *
 * `start_timecode` is the quote's paragraph time. It is the quote's key (its DOM id, its
 * transcript link `#t-<second>`, its sort order) and is never the label. The server works
 * `speech_start` out on read and sends it on every quote row, equal to the stored start when the
 * word cannot be found. This is the one place the page reads it: a quote built by hand without
 * the field (a test, a style-guide specimen) shows its stored start.
 * Design: docs/design-quote-play-from.md §5.2.
 */
/** Where a quote's glow stops: when its last word finishes, else its stored end. */
export function speechEnd(q: { end_timecode: number; speech_end?: number | null }): number {
  return q.speech_end ?? q.end_timecode;
}

export function speechStart(q: { start_timecode: number; speech_start?: number | null }): number {
  return q.speech_start ?? q.start_timecode;
}
