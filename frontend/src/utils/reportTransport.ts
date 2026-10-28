/** Per-document transition stop. Server producer admission remains authoritative. */
import { reportGeneration, reportViewBinding } from "./reportContext";

let stopped = false;

/** Sticky until document replacement; a transient status can never unlock it. */
export function stopReportRequests(): void {
  if (reportGeneration) stopped = true;
}

export function reportRequestsStopped(): boolean {
  return stopped;
}

export function reportReadApplicationAllowed(): boolean {
  return !stopped && reportViewBinding !== null;
}

/** Check again after body parsing and at the actual store-application point. */
export function requireReportReadApplication(): void {
  if (!reportReadApplicationAllowed()) throw refusal("Report read no longer belongs to this document", "report_transition_stopped");
}
function refusal(message: string, reason: string): Error {
  return Object.assign(new Error(message), { status: 409, reason });
}
export function requireReportReadResponse(response: Response): void {
  try {
    requireReportReadApplication();
    if (reportViewBinding === undefined) return;
    if (reportViewBinding === null
        || response.headers.get("X-Bristlenose-View-Epoch") !== String(reportViewBinding.epoch)
        || response.headers.get("X-Bristlenose-Read-Checkpoint") !== reportViewBinding.checkpoint) {
      stopReportRequests();
      throw refusal("Report response belongs to a different or unknown view", "report_view_changed");
    }
  } catch (error) {
    void response.body?.cancel().catch(() => undefined);
    throw error;
  }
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
  if (!reportReadApplicationAllowed()) {
    return Promise.reject(refusal("Report requests have stopped in this document", "report_transition_stopped"));
  }
  const method = (init?.method ?? "GET").toUpperCase();
  if (reportViewBinding?.epoch === 1 && method !== "GET" && method !== "HEAD") {
    return Promise.reject(refusal("This document shows an immutable report", "report_read_only"));
  }
  return fetch(url, init).then((response) => {
    if (method === "GET" || method === "HEAD") {
      // Semantic-success errors (moderator404) validate explicitly in api.ts.
      if (response.ok || !reportReadApplicationAllowed()) requireReportReadResponse(response);
    }
    // A valid pre-stop mutation ACK is still eligible to clear its own intent.
    return response;
  });
}
