/** Recovery only: fixed document, serialized CAS writes, no automatic replay. */
import { authHeaders, reportGeneration } from "./reportContext";
import { stopReportRequests } from "./reportTransport";
import { installReportEditors, type ReportEditorStop } from "./reportEditors";

interface Draft {
  document_id: string;
  generation: string;
  field: string;
  revision: string;
  original: string;
  text: string;
}
export interface ReportFieldCommit {
  field: string;
  text: string;
  saveToken: string;
}

/** Freeze the accepted text synchronously; storage/intent proof precedes writes. */
export function captureFieldCommit(field: string | undefined, original: string, text: string): ReportFieldCommit | undefined {
  if (!reportGeneration || !field || editorsFrozen) return undefined;
  void captureReportDraft(field, original, text);
  return { field, text, saveToken: crypto.randomUUID() };
}

interface Entry {
  current: Draft;
  persisted?: string;
  attempt?: { draft: Draft; expected_revision: string | null };
  cleared: boolean;
  uncertainClear?: string;
  scheduled?: Promise<Receipt>;
}
interface Receipt { field: string; revision: string }

const documentId = reportGeneration ? crypto.randomUUID() : undefined;
const entries = new Map<string, Entry>();
// An unconfirmed report save survives cancellation of a later editing buffer.
const pendingSaves = new Map<string, Entry>();
let queue: Promise<unknown> = Promise.resolve();
let installed = false;
let editorsFrozen = false;
let editorStopAttempted = false;
let lastEditorStop: ReportEditorStop | undefined;
let editorCapture: ReturnType<typeof installReportEditors> | undefined;
const editorFlushes = new WeakMap<ReportDraftFlush, ReportEditorStop>();
let notify: (error: unknown) => void = () => undefined;

function enqueue<T>(operation: () => Promise<T>): Promise<T> {
  const result = queue.then(operation, operation);
  queue = result.catch(() => undefined);
  return result;
}

async function request(method: "PUT" | "DELETE", body: unknown): Promise<Record<string, unknown>> {
  const abort = new AbortController();
  const timer = setTimeout(() => abort.abort(), 10000);
  try {
    const response = await fetch("/api/workspace/drafts", {
      method, headers: authHeaders({ "Content-Type": "application/json" }), body: JSON.stringify(body), signal: abort.signal,
    });
    if (!response.ok) {
      throw Object.assign(new Error("Recovery draft request refused"), { status: response.status });
    }
    return await response.json() as Record<string, unknown>;
  } finally { clearTimeout(timer); }
}

async function persist(entry: Entry, draft: Draft): Promise<Receipt> {
  if (entry.uncertainClear === draft.revision) throw new Error("Recovery clear acknowledgement uncertain");
  // An uncertain PUT must retry the exact same revision before advancing.
  // Retrying with a fresh revision could overwrite newer text or fail its CAS.
  if (entry.attempt) {
    const answer = await request("PUT", entry.attempt);
    if (answer.revision !== entry.attempt.draft.revision) throw new Error("Recovery revision mismatch");
    entry.persisted = entry.attempt.draft.revision;
    entry.attempt = undefined;
  }
  if (entry.persisted !== draft.revision) {
    entry.attempt = { draft, expected_revision: entry.persisted ?? null };
    const answer = await request("PUT", entry.attempt);
    if (answer.revision !== draft.revision) throw new Error("Recovery revision mismatch");
    entry.persisted = draft.revision;
    entry.attempt = undefined;
  }
  return { field: draft.field, revision: draft.revision };
}

function schedule(entry: Entry): Promise<Receipt> {
  if (entry.scheduled) return entry.scheduled;
  const result = enqueue(async () => {
    let receipt: Receipt;
    do {
      receipt = await persist(entry, entry.current);
    } while (!entry.cleared && entry.persisted !== entry.current.revision);
    return receipt;
  });
  entry.scheduled = result;
  void result.then(() => { entry.scheduled = undefined; }, (error: unknown) => {
    entry.scheduled = undefined;
    notify(error);
  });
  return result;
}

export function captureReportDraft(field: string, original: string, text: string): Promise<Receipt | undefined> {
  if (editorsFrozen) return Promise.resolve(undefined);
  return captureDraft(field, original, text);
}

function captureDraft(field: string, original: string, text: string): Promise<Receipt | undefined> {
  if (!reportGeneration || !documentId) return Promise.resolve(undefined);
  let entry = entries.get(field);
  if (!entry || entry.cleared || entry.current.text !== text) {
    const draft: Draft = {
      document_id: documentId, generation: reportGeneration, field, revision: crypto.randomUUID(),
      original: entry && !entry.cleared ? entry.current.original : original, text,
    };
    if (entry) {
      entry.current = draft;
      entry.cleared = false;
    } else {
      entry = { current: draft, cleared: false };
      entries.set(field, entry);
    }
  }
  return schedule(entry);
}

async function acknowledge(receipt: Receipt): Promise<void> {
  await enqueue(async () => {
    const entry = entries.get(receipt.field) ?? pendingSaves.get(receipt.field);
    if (!entry) return;
    // A DELETE can commit and lose its acknowledgement. Keep its target
    // uncertain until confirmed; persisted PUT evidence alone is then stale.
    if (entry.current.revision === receipt.revision) entry.uncertainClear = receipt.revision;
    const answer = await request("DELETE", {
      document_id: documentId, field: receipt.field, revision: receipt.revision,
    });
    // Keep persisted as the CAS predecessor: the journal retains a cleared
    // stamp even after deleting the text. It is not active durability evidence.
    if (answer.removed === true && entry.uncertainClear === receipt.revision) entry.uncertainClear = undefined;
    // False includes an old save racing newer typing. Never clear the newer
    // local buffer or silently infer that absent server state means saved.
    if (answer.removed === true && entry.current.revision === receipt.revision) {
      entry.cleared = true;
      entry.current = { ...entry.current, original: "", text: "" };
      pendingSaves.delete(receipt.field);
    }
  });
}

interface FieldWrite { field: string; text: string | null }

async function preserveDraftFields<T>(
  fields: readonly FieldWrite[], write: () => Promise<T>, saveToken?: string,
): Promise<T> {
  if (editorsFrozen) throw editorRefusal("Report editors have stopped");
  // Freeze all captured buffers synchronously. A programmatic undo/revert or
  // an older queued request must never replace newer unsent DOM typing.
  // A separate immutable intent record protects each report write. The live
  // field can then be edited/cancelled independently while that write waits.
  const candidates = fields.flatMap(({ field, text }) => {
    const entry = entries.get(field);
    return entry && text !== null ? [{ field, entry, text }] : [];
  });
  if (pendingSaves.size + candidates.length > 128 || candidates.some(({ field }) => field.length + 42 > 256)) {
    const error = Object.assign(new Error("Recovery intent capacity exceeded"), { status: 409 });
    notify(error);
    throw error; // Existing typing remains recoverable; never evict to save.
  }
  const snapshots = fields.map(({ field, text }) => {
    const entry = entries.get(field);
    if (!entry || entry.cleared) return Promise.resolve(undefined);
    const target = entry.current;
    const matches = text !== null && target.text.trim() === text.trim();
    return schedule(entry).then((receipt) => matches && receipt.revision === target.revision ? receipt : undefined);
  });
  const intents = candidates.map(({ field, entry, text }) => {
    const intentField = `${field}:save:${crypto.randomUUID()}`;
    const intent: Entry = { current: {
      ...entry.current, field: intentField, text, revision: crypto.randomUUID(),
    }, cleared: false };
    pendingSaves.set(intentField, intent);
    return intent;
  });
  const protectedIntents = intents.map((intent) => schedule(intent));
  const receipts = (await Promise.all(snapshots)).filter((value): value is Receipt => value !== undefined);
  const intentReceipts = await Promise.all(protectedIntents);
  const result = await write(); // Refusal retains every recovery revision.
  for (const { field, text } of fields) {
    document.dispatchEvent(new CustomEvent("bn:report-edit-saved", { detail: { field, text, saveToken } }));
  }
  // Saving the report succeeded even if recovery cleanup fails. Retain its
  // evidence and warning rather than falsely rolling the saved report back.
  for (const receipt of [...intentReceipts, ...receipts]) {
    try { await acknowledge(receipt); }
    catch { /* keep the recoverable entry; no report replay or silent clear */ }
  }
  return result;
}

/** Existing quote/heading API keys keep their established field mapping. */
export function preserveEditDrafts(
  data: Record<string, string | null>, write: () => Promise<void>, saveToken?: string,
): Promise<void> {
  return preserveDraftFields(Object.entries(data).map(([key, text]) => ({
    field: key.endsWith(":title") || key.endsWith(":desc") ? key : `${key}:text`, text,
  })), write, saveToken);
}

/**
 * Exact-field adapter for enrolled non-quote editors. The caller's write must
 * resolve only after validating its actual API acknowledgement, not optimistic
 * state or a fire-and-forget dispatch. Missing capture refuses workspace writes.
 */
export function preserveFieldDraft<T>(
  field: string, text: string, write: () => Promise<T>, saveToken?: string,
): Promise<T> {
  const entry = entries.get(field);
  if (reportGeneration && (!entry || entry.cleared)) {
    return Promise.reject(new Error("Recovery field not captured"));
  }
  return preserveDraftFields([{ field, text }], write, saveToken);
}

export function discardReportDraft(field: string | undefined): void {
  if (editorsFrozen) return; // Late cancel/cleanup cannot erase final DOM text.
  const entry = field && entries.get(field);
  if (!entry || entry.cleared) return;
  const revision = entry.current.revision;
  void schedule(entry).then((receipt) => {
    if (receipt.revision === revision) return acknowledge(receipt);
  }).catch(notify);
}

export function hasPendingReportDrafts(): boolean {
  return editorStopAttempted && (!lastEditorStop?.complete || !lastEditorStop.current())
    || [...entries.values(), ...pendingSaves.values()].some((entry) => !entry.cleared);
}

/** Evidence for captured buffers only, never permission to reload or edit. */
export interface ReportDraftFlush {
  readonly documentId: string;
  readonly revisions: readonly Readonly<Receipt>[];
}

function activeDraftEntries(): Entry[] {
  return [...entries.values(), ...pendingSaves.values()].filter((entry) => !entry.cleared);
}

/**
 * Persist known buffers and pending-save intents without replaying report writes.
 * The caller must separately capture/stop editors and handle unknown journals and
 * reload discovery. New typing invalidates the returned evidence immediately.
 */
export async function flushReportDrafts(): Promise<ReportDraftFlush | undefined> {
  if (!reportGeneration || !documentId) return undefined;
  while (true) {
    if (activeDraftEntries().some((entry) => entry.uncertainClear === entry.current.revision)) {
      throw new Error("Recovery clear acknowledgement uncertain");
    }
    const dirty = activeDraftEntries().filter((entry) => entry.attempt || entry.persisted !== entry.current.revision);
    // Wait for every selected attempt, including failures. A rejected flush must
    // not leave its own queued writes running unobserved behind an early reject.
    const results = await Promise.allSettled(dirty.map((entry) => schedule(entry)));
    const failure = results.find((result) => result.status === "rejected");
    if (failure?.status === "rejected") throw failure.reason;
    const active = activeDraftEntries();
    if (active.some((entry) => entry.uncertainClear === entry.current.revision)) {
      throw new Error("Recovery clear acknowledgement uncertain");
    }
    if (active.some((entry) => entry.attempt || entry.persisted !== entry.current.revision)) continue;
    return Object.freeze({ documentId, revisions: Object.freeze(active.map((entry) => Object.freeze({
      field: entry.current.field, revision: entry.current.revision,
    }))) });
  }
}

/** Check again at the point of use; a resolved Promise is not a lasting barrier. */
export function isReportDraftFlushCurrent(receipt: ReportDraftFlush | undefined): boolean {
  if (!receipt || !documentId || receipt.documentId !== documentId) return false;
  const active = activeDraftEntries();
  if (active.length !== receipt.revisions.length) return false;
  const revisions = new Map(receipt.revisions.map((value) => [value.field, value.revision]));
  return active.every((entry) => !entry.attempt && entry.uncertainClear !== entry.current.revision
    && entry.persisted === entry.current.revision
    && revisions.get(entry.current.field) === entry.current.revision);
}

/** Covers the existing keyed quote editor and inline title/description fields. */
export function installReportDraftCapture(onFailure: (error: unknown) => void): () => void {
  if (installed || !reportGeneration) return () => undefined;
  installed = true;
  notify = onFailure;
  editorCapture = installReportEditors({
    capture: captureReportDraft,
    captureFinal: captureDraft,
    original: (field) => {
      const entry = entries.get(field);
      return entry && !entry.cleared ? entry.current.original : undefined;
    },
    seal: () => { editorsFrozen = true; },
  });
  const beforeunload = (event: BeforeUnloadEvent) => {
    if (!hasPendingReportDrafts()) return;
    event.preventDefault();
    event.returnValue = "";
  };
  window.addEventListener("beforeunload", beforeunload);
  return () => {
    editorCapture?.dispose();
    editorCapture = undefined;
    window.removeEventListener("beforeunload", beforeunload);
    installed = false;
  };
}


function editorRefusal(message: string): Error {
  return Object.assign(new Error(message), { status: 409, reason: "report_editor_unsettled" });
}

/**
 * Terminal old-document edit stop plus acknowledged final known DOM buffers.
 * No blur/commit/reload. Unknown editors or composition refuse replacement.
 * Caller must separately prove recovery discovery and coherent new-document
 * adoption, then recheck this evidence at its actual replacement point.
 */
export async function stopAndFlushReportEditors(root: HTMLElement): Promise<ReportDraftFlush | undefined> {
  if (!reportGeneration) return undefined;
  stopReportRequests();
  editorStopAttempted = true;
  lastEditorStop = undefined;
  if (!editorCapture) throw editorRefusal("Report editor capture unavailable");
  const stopped = editorCapture.stop(root);
  lastEditorStop = stopped;
  const attempts = await Promise.allSettled(stopped.pending);
  const failure = attempts.find((attempt) => attempt.status === "rejected");
  if (failure?.status === "rejected") throw failure.reason;
  if (!stopped.complete || stopped.composing) throw editorRefusal("Report editor snapshot incomplete");
  const receipt = await flushReportDrafts();
  if (!receipt || !stopped.current() || !isReportDraftFlushCurrent(receipt)) {
    throw editorRefusal("Report editor snapshot changed");
  }
  editorFlushes.set(receipt, stopped);
  return receipt;
}

/** A resolved Promise is not permission to replace a later, changed DOM. */
export function isReportEditorFlushCurrent(receipt: ReportDraftFlush | undefined): boolean {
  return !!receipt && editorFlushes.get(receipt)?.current() === true && isReportDraftFlushCurrent(receipt);
}
