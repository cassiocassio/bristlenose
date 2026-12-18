/**
 * Delete Session's two requests (bristlenose/server/routes/session_deletion.py).
 *
 * Its own module rather than two more exports from `utils/api.ts`: that file is
 * mocked whole by many test files, and a new export there breaks every one of
 * them (frontend/CLAUDE.md, Testing). Only the Sessions grid's trash reaches this.
 */
import { apiGet, authHeaders } from "./api";

/** `api.ts`'s own base, read the same way: that function is not exported. */
function apiBase(): string {
  return ((window as unknown as Record<string, unknown>).BRISTLENOSE_API_BASE as string) || "/api/projects/1";
}

export interface DeletionLoss {
  edited_quotes: number;
  tags: number;
  starred_quotes: number;
  renamed_speakers: number;
  hidden_quotes: number;
  transcript_edits: number;
  speaker_picks: number;
  removed_badges: number;
}

export interface DeletionPreview {
  session_id: string;
  session_number: number;
  project_name: string;
  quotes: number;
  /** Null when the study's database could not be counted. */
  loss: DeletionLoss | null;
  files: { path: string; added_later: boolean }[];
  last_session: boolean;
  /** Null when the delete can go ahead; otherwise a refusal code. */
  refusal: string | null;
  digest: string;
}

export interface DeleteOutcome {
  trashed: string[];
  binned: string[];
  bin_folder: string;
}

export function getDeletionPreview(sessionId: string): Promise<DeletionPreview> {
  return apiGet<DeletionPreview>(`/sessions/${encodeURIComponent(sessionId)}/deletion`);
}

export async function deleteSession(sessionId: string, digest: string): Promise<DeleteOutcome> {
  const path = `/sessions/${encodeURIComponent(sessionId)}/delete`;
  const resp = await fetch(`${apiBase()}${path}`, {
    method: "POST",
    headers: authHeaders({ "Content-Type": "application/json" }),
    body: JSON.stringify({ digest }),
  });
  if (!resp.ok) {
    // 409 carries a refusal code, 500 `files_not_moved`; anything else names nothing.
    let code: string | null = null;
    try {
      const detail = ((await resp.json()) as { detail?: unknown }).detail;
      if (typeof detail === "string") code = detail;
    } catch {
      // Not JSON: no reason to give.
    }
    throw new DeletionFailed(`POST ${path} ${resp.status}`, code);
  }
  return (await resp.json()) as DeleteOutcome;
}

/** A delete the serve answered with a reason (`session_deletion.REFUSE_*`, `files_not_moved`). */
export class DeletionFailed extends Error {
  constructor(message: string, readonly code: string | null) {
    super(message);
  }
}

/** What a refused or failed delete says: a title (no full stop, as `ToastOptions` asks), and the reason when the code has one.
 *  A code with no sentence (or none at all) falls back to the one-line failure. The codes are
 *  Python's; `tests/test_session_deletion_wording.py` checks each has its sentence. */
export function deletionFailureWords(
  t: (key: string, opts?: Record<string, unknown>) => string,
  sessionNumber: number,
  code: string | null,
): { title: string | null; message: string } {
  const why = code ? t(`sessions.deleteSessionWhy.${code}`, { defaultValue: "" }) : "";
  if (!why) return { title: null, message: t("sessions.deleteSessionFailed", { number: sessionNumber }) };
  return { title: t("sessions.deleteSessionNotDeleted", { number: sessionNumber }), message: why };
}

/** The loss lines' keys, in the Re-analyse sheet's order (zero counts are left out). */
export const LOSS_KEYS: [keyof DeletionLoss, string][] = [
  ["edited_quotes", "editedQuotes"],
  ["tags", "tags"],
  ["starred_quotes", "starred"],
  ["renamed_speakers", "renamedSpeakers"],
  ["hidden_quotes", "hiddenQuotes"],
  ["transcript_edits", "transcriptEdits"],
  ["speaker_picks", "speakerPicks"],
  ["removed_badges", "removedBadges"],
];
