/**
 * The Notebook lens's count for the window subtitle (owner, 8 Dec 2026: "the
 * wordcount and the min read belong in the mac app title bar subtitle and not in
 * the body of the notebook"): "336 words · 1 min read", or "120 of 336 words"
 * while something is selected. The lens publishes it (`wordCount.ts`);
 * `LensSubtitleSync` posts it to the app as the other lenses' counts are. Kept
 * out of the lens's own module so the report's shell reads it without loading
 * the editor.
 */

import { useSyncExternalStore } from "react";

let value = "";
const subscribers = new Set<() => void>();

/** Set by the Notebook lens; "" when it has nothing to say or is gone. */
export function setNotebookSubtitle(text: string): void {
  if (text === value) return;
  value = text;
  subscribers.forEach((f) => f());
}

export function notebookSubtitle(): string {
  return value;
}

function subscribe(f: () => void): () => void {
  subscribers.add(f);
  return () => {
    subscribers.delete(f);
  };
}

export function useNotebookSubtitle(): string {
  return useSyncExternalStore(subscribe, notebookSubtitle);
}
