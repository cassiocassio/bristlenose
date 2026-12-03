/**
 * newMaterial — the "New" marker's shared state: which new groups the
 * researcher has dismissed, and the event that tells the Contents sidebar when
 * it happens: the reading half, all the Contents sidebar needs. Kept tiny on
 * purpose, because the sidebar is in the first-paint bundle. The badge's half
 * (dismissing, and painting the highlighter from the scroll), which only the
 * lazily loaded Quotes lens needs, is `newMaterialBadge.ts`.
 *
 * Dismissal is the badge click (NewBadge, `dismissNew`), and nothing else: scrolling draws
 * and wipes the highlighter but never spends it. A dismissal is kept in
 * localStorage under the durable heading id (`section-cluster-{id}` /
 * `theme-group-{id}`) with the server's `new_since` token as its value, so a
 * genuinely fresh import (a new token) re-arms every badge and dot.
 *
 * The event follows the `bn:tags-changed` precedent: a document-level
 * CustomEvent, so the badge (in a lens island) and the Contents dot (in the
 * sidebar) need no shared React tree.
 *
 * Design and the owner's choices (1 Dec 2026):
 * docs/mockups/new-badge-led-decay.html.
 *
 * @module newMaterial
 */

export const STORAGE_PREFIX = "bn-new-dismissed:";

/** Fired on `document` when a "New" badge is dismissed. */
export const NEW_DISMISSED_EVENT = "bn:new-dismissed";

export interface NewDismissedDetail {
  /** Durable heading id, e.g. `section-cluster-5`. */
  key: string;
  /** The `new_since` token the dismissal was made under. */
  newSince: string;
}

/** Has the researcher dismissed this group's "New" marker for this import? */
export function isNewDismissed(key: string, newSince: string | null | undefined): boolean {
  if (!newSince) return false;
  try {
    return localStorage.getItem(STORAGE_PREFIX + key) === newSince;
  } catch {
    return false;
  }
}

