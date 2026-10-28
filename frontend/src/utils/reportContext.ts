// Capture once when this document loads. A delayed save from an older document
// must never acquire a replacement report's generation from a mutable accessor.
export const reportGeneration = (window as unknown as Record<string, unknown>)
  .__BRISTLENOSE_REPORT_GENERATION__ as string | undefined;

export type ReportViewBinding = Readonly<{ epoch: 0; checkpoint: null } | { epoch: 1; checkpoint: string }>;
function captureView(): ReportViewBinding | null | undefined {
  const context = window as unknown as Record<string, unknown>;
  if (!Object.prototype.hasOwnProperty.call(context, "__BRISTLENOSE_REPORT_VIEW__")) return undefined;
  const value = context.__BRISTLENOSE_REPORT_VIEW__;
  const uuid = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;
  if (!reportGeneration || !uuid.test(reportGeneration) || !value || typeof value !== "object" || Array.isArray(value)) return null;
  const view = value as Record<string, unknown>;
  if (Object.keys(view).length !== 2 || !Object.prototype.hasOwnProperty.call(view, "epoch")
      || !Object.prototype.hasOwnProperty.call(view, "checkpoint")) return null;
  if (view.epoch === 0 && view.checkpoint === null) return Object.freeze({ epoch: 0, checkpoint: null });
  if (view.epoch === 1 && typeof view.checkpoint === "string" && uuid.test(view.checkpoint)) {
    return Object.freeze({ epoch: 1, checkpoint: view.checkpoint });
  }
  return null; // A malformed explicit contract never becomes a legacy opt-out.
}
/** Copied once; a loaded document never adopts a mutable window's later view. */
export const reportViewBinding = captureView();

/** Build headers with auth token and the document's fixed report generation. */
export function authHeaders(extra?: Record<string, string>): Record<string, string> {
  const token = (window as unknown as Record<string, unknown>)
    .__BRISTLENOSE_AUTH_TOKEN__ as string | undefined;
  const headers: Record<string, string> = { ...extra };
  if (token) headers["Authorization"] = `Bearer ${token}`;
  if (reportGeneration) headers["X-Bristlenose-Report-Generation"] = reportGeneration;
  return headers;
}

/** Bind browser-handled API downloads to this document too (no custom headers). */
export function reportGenerationUrl(url: string): string {
  if (!reportGeneration) return url;
  return `${url}${url.includes("?") ? "&" : "?"}bn_generation=${encodeURIComponent(reportGeneration)}`;
}

