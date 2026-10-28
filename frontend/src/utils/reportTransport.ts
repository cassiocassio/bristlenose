/** Per-document transition stop. Server producer admission remains authoritative. */
import { reportGeneration } from "./reportContext";

let stopped = false;

/** Sticky until document replacement; a transient status can never unlock it. */
export function stopReportRequests(): void {
  if (reportGeneration) stopped = true;
}

export function reportRequestsStopped(): boolean {
  return stopped;
}

/**
 * Check at actual dispatch, including work queued before the stop. GET is not
 * proof of a passive operation: some report reads heal rows or start LLM work.
 * Hold the old document's report transport entirely during transition; a fresh
 * coherent document must own browsing the retained view. Do not abort requests
 * already dispatched: a valid save ACK may still retire its recovery intents.
 * Private recovery/status use separate transport and remain available.
 */
export function reportFetch(url: string, init?: RequestInit): Promise<Response> {
  if (stopped) {
    return Promise.reject(Object.assign(new Error("Report requests have stopped in this document"), { status: 409, reason: "report_transition_stopped" }));
  }
  return fetch(url, init);
}
