/**
 * exportActions — single source of truth for the four canonical export
 * actions, shared by the SPA ExportDropdown (web clicks) and the macOS
 * native menu (via AppLayout's `bn:menu-action` bridge handlers).
 *
 * Keeping these here guarantees the web and native surfaces invoke
 * identical behaviour — the drift this module exists to prevent was the
 * native "Copy as CSV" reimplementing the quotes export client-side while
 * the web hit the server endpoint.
 *
 * Canonical list (see docs/mockups/export-menu-comparison.html):
 *   1. Export Report      — handled by the ExportDialog / report endpoint
 *   2. Copy Quotes        — clipboard, lean set (quote · code · name · timecode)
 *   3. Save as Spreadsheet — rich 11-column CSV / XLSX download
 *   4. Extract Video Clips — ffmpeg background job
 *
 * Anonymise (withhold participant *names*, keep codes p1, p2) is one
 * researcher-wide preference (docs/design-user-preferences.md). Every action here
 * reads it from `AnonymiseStore` once and sends that value with its request, so a
 * switch whose write is still on its way can't be overtaken; the server's own
 * default is for callers that say nothing (agents). Every action says which way
 * it went with `anonymiseStatusLine`.
 *
 * @module exportActions
 */

import type { TFunction } from "i18next";
import i18n from "../i18n";
import { startClipExtraction, startScreensExport } from "./api";
import { addJob, getJobs, newJobId, removeJob } from "../contexts/ActivityStore";
import { toast } from "./toast";
import { getSubtitlePrefs } from "./subtitlePrefs";
import { announce } from "./announce";
import { isEmbedded } from "./embedded";
import { anonymiseStatusLine, getAnonymise } from "../contexts/AnonymiseStore";
import { formatTimecode } from "./format";
import { speechStart } from "./quoteTime";
import type { QuotesState } from "../contexts/QuotesContext";

/** The 11 rich export columns, by i18n key, in ExportableQuote field order. */
export const QUOTE_EXPORT_COL_KEYS = [
  "export.colQuote",
  "export.colParticipantCode",
  "export.colParticipantName",
  "export.colSection",
  "export.colTheme",
  "export.colSentiment",
  "export.colTags",
  "export.colStarred",
  "export.colTimecode",
  "export.colSession",
  "export.colSourceFile",
] as const;

/** Comma-joined translated headers for the rich CSV / XLSX endpoints. */
export function buildQuoteColHeaders(t: TFunction): string {
  return QUOTE_EXPORT_COL_KEYS.map((k) => t(k)).join(",");
}

function tsvEsc(v: string): string {
  // Tab-separated for clean paste into Sheets / Excel / Miro / Slides.
  return v.replace(/\t/g, " ").replace(/\r?\n/g, " ").trim();
}

/**
 * Build the LEAN clipboard payload — one tab-separated row per quote:
 * quote · participant code · display name · timecode. Tuned for pasting
 * into Miro / PowerPoint / a slide, distinct from the rich spreadsheet set.
 * When `anonymise`, the display-name cell is left blank (the code is kept), so
 * a paste lands in the same columns either way.
 */
export function buildLeanQuotesText(
  store: QuotesState,
  ids: string[],
  anonymise: boolean,
): string {
  const byId = new Map(store.quotes.map((q) => [q.dom_id, q]));
  const rows: string[] = [];
  for (const id of ids) {
    const q = byId.get(id);
    if (!q) continue;
    const text = store.edits[q.dom_id] ?? q.edited_text ?? q.text;
    const name = anonymise ? "" : q.speaker_name;
    const cells = [text, q.participant_id, name, formatTimecode(speechStart(q))];
    rows.push(cells.map(tsvEsc).join("\t"));
  }
  return rows.join("\n");
}

/**
 * Copy the lean quote set to the clipboard. Builds the payload synchronously
 * from the in-memory store (no fetch) so the clipboard write stays inside the
 * user-gesture stack — Safari-safe without the ClipboardItem dance.
 * Returns the number of quotes copied (0 = nothing matched).
 */
export async function copyQuotesToClipboard(
  store: QuotesState,
  ids: string[],
  t: TFunction,
): Promise<number> {
  if (ids.length === 0) {
    toast(t("export.noQuotesMatch"), undefined, "info");
    return 0;
  }
  // Read once: the text and the line beside it must agree.
  const anonymise = getAnonymise();
  const text = buildLeanQuotesText(store, ids, anonymise);
  try {
    await navigator.clipboard.writeText(text);
    toast(`${t("export.quotesCopied", { count: ids.length })}\n${anonymiseStatusLine(t, anonymise)}`);
    return ids.length;
  } catch (err) {
    console.error("[exportActions] Copy failed:", err);
    toast(t("export.exportFailed"), undefined, "error");
    return 0;
  }
}

/** Spreadsheet download formats. Both endpoints exist server-side. */
export type SpreadsheetFormat = "csv" | "xlsx";

/**
 * Trigger a download of the rich quotes spreadsheet. `format` selects the
 * endpoint (`quotes.csv` / `quotes.xlsx`); defaults to XLSX for back-compat
 * with callers that don't pass one. Direct anchor navigation — the auth cookie
 * carries the bearer; the server's Content-Disposition supplies the filename.
 * The sandboxed WKWebView routes this through an NSSavePanel; browsers use the
 * native download UI.
 */
export function saveQuotesSpreadsheet(
  projectId: number | string,
  ids: string[],
  t: TFunction,
  format: SpreadsheetFormat = "xlsx",
): void {
  if (ids.length === 0) {
    toast(t("export.noQuotesMatch"), undefined, "info");
    return;
  }
  const anonymise = getAnonymise();
  const params = new URLSearchParams({
    quote_ids: ids.join(","),
    col_headers: buildQuoteColHeaders(t),
    // The sentiments are written in the report's language, as the headings are.
    lang: i18n.language,
    // What the page shows now, read once: the request and the line agree, and a
    // switch whose write is still on its way can't be overtaken by this download.
    anonymise: String(anonymise),
  });
  const a = document.createElement("a");
  a.href = `/api/projects/${projectId}/export/quotes.${format}?${params.toString()}`;
  a.download = "";
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  // In the Mac app the save panel carries the line; a browser download has no panel.
  if (!isEmbedded()) toast(anonymiseStatusLine(t, anonymise), undefined, "info");
}


/**
 * Kick off the ffmpeg clip-extraction background job. `ids` is the scope
 * picker's chosen set (Selected/Starred/All); pass `null` for the legacy
 * no-scope union. Registers an activity chip and surfaces ffmpeg-missing /
 * in-progress / failed states via toast.
 */
export async function extractVideoClips(
  ids: string[] | null,
  t: TFunction,
): Promise<void> {
  // Read once: the request carries it, and an answer that doesn't echo what it
  // applied is described by what was asked for, never by a value that moved since.
  const asked = getAnonymise();
  try {
    const result = await startClipExtraction(ids, getSubtitlePrefs().burnSubtitles, asked);
    if (result.total === 0) {
      toast(t("export.clips.noClips"), undefined, "info");
      return;
    }
    // Each export is its own job, as for screens below: under one fixed id the last export's
    // finished chip stood for the next one until its first read (R13).
    for (const [id, job] of getJobs()) if (job.type === "clips") removeJob(id);
    addJob(newJobId("clips"), {
      type: "clips", frameworkId: "", frameworkTitle: "", total: result.total,
      ...(result.job_id ? { jobId: result.job_id } : {}),
    });
    // One toast at a time replaces the last, so both notices share one, a line
    // each and held long enough to read. A toast speaks itself, but the progress
    // line below lands in the same frame and would replace it, so the spoken line
    // carries the notices too, then the progress.
    const notices = [
      // The server's answer for this export, else what this export asked for.
      anonymiseStatusLine(t, typeof result.anonymised === "boolean" ? result.anonymised : asked),
      result.pii_warning ? t("export.clips.piiWarning") : null,
      result.burn_unavailable ? t("export.clips.burnUnavailable") : null,
    ].filter((n): n is string => n !== null);
    const warned = result.pii_warning || result.burn_unavailable;
    toast(notices.join("\n"), warned ? 6000 : undefined, warned ? "warning" : "info");
    const progress = t("export.clips.progress", { progress: 0, total: result.total });
    announce([...notices, progress].join(". "));
  } catch (err: unknown) {
    const msg = err instanceof Error ? err.message : "";
    if (msg.includes("422")) {
      toast(t("export.clips.ffmpegMissingBody"), undefined, "error", {
        title: t("export.clips.ffmpegMissingTitle"),
      });
    } else if (msg.includes("409")) toast(t("export.clips.inProgress"), undefined, "info");
    else toast(t("export.clips.failed"), undefined, "error");
  }
}

/**
 * Write every still the Screens lens shows to bristlenose-output/screens/, one per participant per
 * screen, in time order (docs/design-screens-export.md §4). With `copy`, the job's chip puts the
 * files on the clipboard when it finishes (the Mac app's Copy Screens, §5).
 */
export async function exportScreens(t: TFunction, copy = false): Promise<void> {
  try {
    const result = await startScreensExport();
    if (result.total === 0) {
      toast(t("export.screens.none"), undefined, "info");
      return;
    }
    // Each export is its own job: the chip remembers a finished job by its id, so a fixed id made a
    // second Copy Screens look finished at once and never reach the clipboard. The last one's chip
    // goes, since the server keeps one export per project.
    for (const [id, job] of getJobs()) if (job.type === "screens") removeJob(id);
    addJob(newJobId("screens"), {
      type: "screens", frameworkId: "", frameworkTitle: "", total: result.total, copyWhenDone: copy,
      ...(result.job_id ? { jobId: result.job_id } : {}),
    });
    announce(t("export.screens.progress", { progress: 0, total: result.total }));
  } catch (err: unknown) {
    const msg = err instanceof Error ? err.message : "";
    if (msg.includes("409")) toast(t("export.screens.inProgress"), undefined, "info");
    else toast(t("export.screens.failed"), undefined, "error");
  }
}
