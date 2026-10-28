// Capture once when this document loads. A delayed save from an older document
// must never acquire a replacement report's generation from a mutable accessor.
export const reportGeneration = (window as unknown as Record<string, unknown>)
  .__BRISTLENOSE_REPORT_GENERATION__ as string | undefined;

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

