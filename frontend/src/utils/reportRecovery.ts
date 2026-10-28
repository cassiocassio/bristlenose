/** Read-only discovery, never report replay, draft adoption, deletion or unlock. */
import { authHeaders, reportGeneration } from "./reportContext";
import type { ReportDraftFlush } from "./reportDrafts";

export interface RecoveredDraft {
  readonly document_id: string;
  readonly generation: string;
  readonly field: string;
  readonly revision: string;
  readonly original: string;
  readonly text: string;
}
export interface ReportRecovery {
  readonly requestGeneration: string;
  readonly drafts: readonly RecoveredDraft[];
}
const MAX_BYTES = 1048576; // Python MAX_DRAFT_BYTES / MAX_RECORD_BYTES.
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;
const fields = ["document_id", "generation", "field", "revision", "original", "text"];
function invalid(): Error {
  // Never include response/participant text in diagnostic errors.
  return Object.assign(new Error("Recovery response invalid"), { status: 409, reason: "workspace_recovery_invalid" });
}
function object(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}
function text(value: unknown, limit: number): value is string {
  if (typeof value !== "string") return false;
  let count = 0;
  for (const char of value) {
    const point = char.codePointAt(0)!;
    if (++count > limit || point >= 0xd800 && point <= 0xdfff) return false;
  }
  return true; // Python bounds codepoints, not JavaScript UTF-16 units.
}
function parse(value: unknown): readonly RecoveredDraft[] {
  if (!object(value) || Object.keys(value).length !== 1 || !Array.isArray(value.drafts) || value.drafts.length > 128) throw invalid();
  const keys = new Set<string>();
  return Object.freeze(value.drafts.map((draft: unknown) => {
    if (!object(draft) || Object.keys(draft).length !== fields.length || fields.some((field) => !Object.prototype.hasOwnProperty.call(draft, field))
        || ![draft.document_id, draft.generation, draft.revision].every((id) => typeof id === "string" && UUID.test(id))
        || !text(draft.field, 256) || draft.field.length === 0 || !text(draft.original, 65536) || !text(draft.text, 65536)) throw invalid();
    const key = JSON.stringify([draft.document_id, draft.field]);
    if (keys.has(key)) throw invalid();
    keys.add(key);
    return Object.freeze(draft) as unknown as RecoveredDraft;
  }));
}
/** Native parsing checks grammar first; this lexical pass prevents lost members. */
function rejectDuplicateMembers(json: string): void {
  const objects: Set<string>[] = [];
  for (let i = 0; i < json.length; i++) {
    if (json[i] === "{") {
      objects.push(new Set());
      // Only envelope + draft objects belong to this contract. Also bound the
      // scanner's stack on malformed nested data discarded by JSON.parse.
      if (objects.length > 2) throw invalid();
    } else if (json[i] === "}") objects.pop();
    else if (json[i] === '"') {
      const start = i;
      while (++i < json.length) {
        if (json[i] === "\\") i++; // Escaped quotes/backslashes are not token ends.
        else if (json[i] === '"') break;
      }
      let after = i + 1;
      while (" \t\r\n".includes(json[after] ?? "!") && after < json.length) after++;
      // In already-valid JSON, a string followed by ':' is an object key.
      if (json[after] === ":") {
        const key = JSON.parse(json.slice(start, i + 1)) as string;
        const owner = objects[objects.length - 1];
        if (!owner || owner.has(key)) throw invalid();
        owner.add(key);
      }
    }
  }
}

async function readBounded(response: Response): Promise<unknown> {
  if (!response.body || response.headers.get("Content-Type")?.split(";")[0].trim().toLowerCase() !== "application/json") {
    void response.body?.cancel().catch(() => undefined);
    throw invalid();
  }
  const reader = response.body.getReader();
  const decoder = new TextDecoder("utf-8", { fatal: true });
  let bytes = 0; let json = "";
  try {
    while (true) {
      const chunk = await reader.read();
      if (chunk.done) break;
      bytes += chunk.value.byteLength;
      if (bytes > MAX_BYTES) throw invalid();
      json += decoder.decode(chunk.value, { stream: true });
    }
    json += decoder.decode();
    const value = JSON.parse(json) as unknown;
    rejectDuplicateMembers(json);
    return value;
  } catch {
    // Cancel unread bytes without logging their contents or weakening refusal.
    void reader.cancel().catch(() => undefined);
    throw invalid();
  } finally { reader.releaseLock(); }
}

/** A failed/invalid read rejects; it must never be rendered as an empty journal. */
export async function readReportRecovery(): Promise<ReportRecovery | undefined> {
  if (!reportGeneration) return undefined;
  const abort = new AbortController();
  const timer = setTimeout(() => abort.abort(), 10000);
  try {
    const response = await fetch("/api/workspace/drafts", {
      method: "GET", headers: authHeaders(), cache: "no-store", redirect: "error", signal: abort.signal,
    });
    if (response.status !== 200) {
      void response.body?.cancel().catch(() => undefined);
      throw Object.assign(new Error("Recovery storage could not be checked"), {
        status: response.status, reason: "workspace_recovery_unavailable",
      });
    }
    return Object.freeze({ requestGeneration: reportGeneration, drafts: parse(await readBounded(response)) });
  } finally { clearTimeout(timer); }
}

/** Exact record coverage only, NOT freshness, editor-currentness or reload permission. */
export function recoveryCoversReportFlush(recovery: ReportRecovery | undefined, receipt: ReportDraftFlush | undefined): boolean {
  return !!reportGeneration && recovery?.requestGeneration === reportGeneration && !!receipt
    && receipt.revisions.every(({ field, revision }) => recovery.drafts.some((draft) => draft.document_id === receipt.documentId
      && draft.generation === reportGeneration && draft.field === field && draft.revision === revision));
}
