/**
 * The notebook's server calls (docs/design-notebook.md §4.3).
 *
 * Raw `fetch` rather than `apiGet`/`queuedPatch`: a save needs the whole 409
 * body (which reason, the current revision), and a notebook save is a whole
 * document with a base revision, not a delta (§4.5).
 */

import type { CodebookSignalsListResponse, TagSignal } from "../../utils/types";
import { apiBase, authHeaders } from "../../utils/api";
import { checkConditionNow } from "../../contexts/ConditionStore";

/** The project's pages tell each other when they write to the notebook, so a
 *  second window (or a browser tab on `serve`) checks the condition at once
 *  instead of on its next tick (docs/design-notebook.md §4.5.1). Here, in the
 *  notebook's own chunk, not in the first-paint condition store: only a page
 *  that has loaded notebook code cares. Same origin and, in the Mac app, the
 *  same data store (SharedConfigStore). A page never hears its own message. */
let writes: BroadcastChannel | null = null;
function writesChannel(): BroadcastChannel | null {
  if (!writes && typeof BroadcastChannel !== "undefined") {
    writes = new BroadcastChannel(`bn-condition:${apiBase()}`);
    writes.onmessage = () => checkConditionNow();
  }
  return writes;
}

/** Tell the project's other pages this one wrote to the notebook. Best effort:
 *  the 3 s poll still catches what this misses. */
export function announceNotebookWrite(): void {
  try {
    writesChannel()?.postMessage("notebook");
  } catch {
    // A closed channel: the poll covers it.
  }
}
import type { CardVersion } from "./cardVersion";

export type BlockStatus = "ok" | "hidden" | "set_aside" | "gone" | "unavailable";

export interface QuoteDisplay {
  id: string;
  participant: string;
  session: string;
  start: number;
  end: number;
  text: string;
}

export interface NotebookBlock {
  blockId: string;
  kind: string;
  title: string;
  note: string;
  clipOpen: boolean;
  /** This notebook's own version of a generated card (a signal card): the
   *  researcher's words and the pieces they removed; null as generated
   *  (docs/design-notebook-editing-generated.md §0). */
  card?: CardVersion | null;
  attached: boolean;
  status: BlockStatus;
  reason: string | null;
  quote?: QuoteDisplay;
  /** A signal card as the Signals lens has it now (docs/design-notebook.md §6.1). */
  signal?: SignalDisplay;
}

/** The server's card (`TagSignal`), with the codebook it belongs to. */
export type SignalDisplay = TagSignal & {
  key: string;
  codebook_id: string;
  codebook_name: string;
  codebook_colour_set: string;
  participant_ids: string[];
  tag_colour_indices: Record<string, number>;
};

export interface NotebookDocNode {
  type: string;
  attrs?: Record<string, unknown>;
  content?: NotebookDocNode[];
  text?: string;
  marks?: { type: string; attrs?: Record<string, unknown> }[];
}

export interface NotebookResponse {
  doc: NotebookDocNode;
  revision: number;
  lineage: string | null;
  schemaVersion: number;
  removedNotice: number;
  lease: { heldByOther: boolean };
  blocks: NotebookBlock[];
  /** The analysis this study holds; every reference the client sends carries it. */
  analysisGen: string | null;
}

/** A refused write: `reason` decides what the editor does. */
export interface NotebookRefusal {
  status: number;
  reason: string;
  body: Record<string, unknown>;
}

export class NotebookRequestError extends Error {
  constructor(readonly refusal: NotebookRefusal) {
    super(`notebook ${refusal.status} ${refusal.reason}`);
  }
}

/** `quiet`: a write that changes nothing another page would show (the lease
 *  timer's renewal), so it is not announced. */
async function send<T>(method: string, path: string, body?: unknown, quiet = false): Promise<T> {
  // Listening from the first notebook request: every page that shows notebook
  // things makes one as it loads (opening it at import named the project
  // before the page had said which, and broke modules that mock the API).
  writesChannel();
  const resp = await fetch(`${apiBase()}${path}`, {
    method,
    headers: authHeaders(body === undefined ? {} : { "Content-Type": "application/json" }),
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!resp.ok) {
    let parsed: Record<string, unknown> = {};
    try {
      parsed = (await resp.json()) as Record<string, unknown>;
    } catch {
      /* not JSON: the status alone */
    }
    const reason = typeof parsed.reason === "string" ? parsed.reason : `http_${resp.status}`;
    throw new NotebookRequestError({ status: resp.status, reason, body: parsed });
  }
  const answer = (await resp.json()) as T;
  // The project's other pages catch up now, not on their next poll.
  if (method !== "GET" && !quiet) announceNotebookWrite();
  return answer;
}

export function getNotebook(client: string): Promise<NotebookResponse> {
  return send("GET", `/notebook?client=${encodeURIComponent(client)}`);
}

export interface SaveBody {
  doc: NotebookDocNode;
  base_revision: number;
  lineage: string | null;
  client: string;
  blocks: Record<string, { title?: string; note?: string; clipOpen?: boolean; card?: CardVersion | null }>;
}

export interface SaveAnswer {
  revision: number;
  lineage: string;
  dropped: string[];
}

export function putNotebook(body: SaveBody): Promise<SaveAnswer> {
  return send("PUT", "/notebook", body);
}

export interface BlockAnswer {
  blockId: string;
  revision: number;
  attached: boolean;
  /** A removed block comes back with the researcher's title and note. */
  title?: string;
  note?: string;
  card?: CardVersion | null;
}

/** Make evidence for a quote. `end` appends it (from another lens); `detached`
 *  returns a block id for the editor to place itself. */
export function postQuoteBlock(
  quoteId: string,
  place: "end" | "detached",
  gen: string | null,
): Promise<BlockAnswer> {
  return send("POST", "/notebook/blocks", { ref: { kind: "quote", id: quoteId, gen }, place });
}

/** Make evidence for a signal card, by its codebook and card key (§5.2). The
 *  insert menu sends `detached` and places the block itself. */
export function postSignalBlock(
  codebook: string,
  key: string,
  place: "end" | "detached",
  gen: string | null,
): Promise<BlockAnswer> {
  return send("POST", "/notebook/blocks", { ref: { kind: "signal", codebook, key, gen }, place });
}

/** The study's signal cards, as the Signals lens has them now: its stored
 *  report (never calculated here). Empty when there is none yet. */
export async function getSignalCards(): Promise<SignalDisplay[]> {
  const res = await fetch(`${apiBase()}/signals/snapshot`, { headers: authHeaders() });
  if (!res.ok) throw new Error(`signals ${res.status}`);
  const body = (await res.json()) as { snapshot: CodebookSignalsListResponse | null };
  const out: SignalDisplay[] = [];
  for (const cb of body.snapshot?.codebooks ?? []) {
    for (const s of cb.signals) {
      out.push({
        ...s,
        key: `${s.source_type}|${s.location}|${s.group_name}`,
        codebook_id: cb.codebook_id,
        codebook_name: cb.codebook_name,
        codebook_colour_set: cb.colour_set,
        participant_ids: cb.participant_ids ?? [],
        tag_colour_indices: cb.tag_colour_indices ?? {},
      });
    }
  }
  return out;
}

export function removeQuoteBlock(quoteId: string): Promise<{ blockId: string; revision: number }> {
  return send("POST", "/notebook/blocks/remove", { quoteId });
}

export function takeLease(client: string): Promise<{ revision: number; lineage: string }> {
  return send("POST", "/notebook/lease", { client });
}

/** The open editor's timer: keep the lease if it is ours or nobody's. */
export function renewLease(client: string): Promise<{ held: boolean }> {
  return send("POST", "/notebook/lease", { client, take: false }, true);
}

export function dismissNotice(): Promise<unknown> {
  return send("POST", "/notebook/notice/dismiss", {});
}

const CLIENT_KEY = "bn-notebook-client";

/** This tab's editor id. Kept in sessionStorage, so a reload is the same editor
 *  and keeps its lease; a second window is a second editor. */
/** Set while a page holding the id is open; cleared as it goes (a reload). A
 *  duplicated tab copies sessionStorage with this still set, and so knows it is
 *  a second window and takes an id of its own: two tabs never share a lease.
 *  The app entry (main.tsx) reads and sets it at load, into `__bnNbLive`. */
const LIVE_KEY = "bn-notebook-client-live";
let pageClient: string | null = null;

export function newClientId(): string {
  if (pageClient) return pageClient;
  const w = window as unknown as { __bnNbLive?: string | null };
  let wasLive: string | null = null;
  if ("__bnNbLive" in w) {
    wasLive = w.__bnNbLive ?? null;
  } else {
    // Not marked at load (tests, or the flag turned on in a live page): mark now.
    try {
      wasLive = sessionStorage.getItem(LIVE_KEY);
      sessionStorage.setItem(LIVE_KEY, "1");
      window.addEventListener("pagehide", () => sessionStorage.setItem(LIVE_KEY, "0"));
      window.addEventListener("pageshow", () => sessionStorage.setItem(LIVE_KEY, "1"));
    } catch {
      /* no sessionStorage */
    }
  }
  pageClient = pickClientId(wasLive === "1");
  return pageClient;
}

function pickClientId(live: boolean): string {
  try {
    const kept = sessionStorage.getItem(CLIENT_KEY);
    if (kept && !live && /^[a-f0-9]{24}$/.test(kept)) return kept;
  } catch {
    /* no sessionStorage: one id per page load */
  }
  const bytes = new Uint8Array(12);
  crypto.getRandomValues(bytes);
  const id = Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
  try {
    sessionStorage.setItem(CLIENT_KEY, id);
  } catch {
    /* fine */
  }
  return id;
}

/** The page is going away: give the lease up (keepalive, so it outlives the page). */
export function releaseLease(client: string): void {
  void fetch(`${apiBase()}/notebook/lease/release`, {
    method: "POST",
    keepalive: true,
    headers: authHeaders({ "Content-Type": "application/json" }),
    body: JSON.stringify({ client }),
  }).catch(() => {});
}
