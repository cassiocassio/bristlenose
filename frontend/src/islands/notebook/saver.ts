/**
 * The notebook's saver (docs/design-notebook.md §4.5).
 *
 * One save in flight; it always sends the latest document and takes its base
 * revision from the last answer. A change starts an 800 ms wait; a flush sends
 * at once. "Pending" comes from the saver's own failures, never from the
 * condition poll, which swallows errors and stops while the page is hidden.
 *
 * A refused save never merges blindly and never clears the dirty flag: the
 * reason decides what the editor is told.
 */

import {
  NotebookRequestError,
  putNotebook,
  type NotebookDocNode,
  type SaveAnswer,
  type SaveBody,
} from "./notebookApi";

export type SaveState =
  | { kind: "saved" }
  | { kind: "pending" }
  | { kind: "saving" }
  | { kind: "failed"; retryInMs: number }
  /** Another write landed first: the editor must fetch and apply it. */
  | { kind: "conflict"; revision: number }
  /** Another window took over editing. */
  | { kind: "leaseHeld" }
  /** A Re-analyse discarded this notebook. */
  | { kind: "replaced" }
  /** An analysis owns the study for now: typing stops. */
  | { kind: "paused" }
  /** The server refused the document itself (a bug, never a user's fault). */
  | { kind: "invalid"; path: string };

export interface SaverSource {
  /** The document and block fields as they are now, already in the server's form. */
  snapshot(): { doc: NotebookDocNode; blocks: SaveBody["blocks"] };
}

export interface SaverOptions {
  client: string;
  revision: number;
  lineage: string | null;
  source: SaverSource;
  onState: (s: SaveState) => void;
  /** Block ids the server dropped: the editor removes their nodes. */
  onDropped: (ids: string[]) => void;
  /** A save landed: what the server now holds is what was sent. */
  onSaved?: (sent: SaveBody) => void;
  delayMs?: number;
  put?: (body: SaveBody) => Promise<SaveAnswer>;
}

/** Steady typing never pauses for 800 ms; it still saves this often. */
export const MAX_WAIT_MS = 5000;

export class NotebookSaver {
  private revision: number;
  private lineage: string | null;
  private dirty = false;
  private inFlight: Promise<void> | null = null;
  private timer: ReturnType<typeof setTimeout> | null = null;
  private stopped = false;
  private lastSent = "";
  private failures = 0;
  /** Stopped because the server refused the document itself: the next edit may fix it. */
  private refusedDoc = false;
  /** When the oldest unsent change was made: steady typing still saves (MAX_WAIT_MS). */
  private pendingSince: number | null = null;
  private readonly delay: number;
  private readonly put: (body: SaveBody) => Promise<SaveAnswer>;

  constructor(private readonly opts: SaverOptions) {
    this.revision = opts.revision;
    this.lineage = opts.lineage;
    this.delay = opts.delayMs ?? 800;
    this.put = opts.put ?? putNotebook;
  }

  get currentRevision(): number {
    return this.revision;
  }

  get currentLineage(): string | null {
    return this.lineage;
  }

  /** What the editor shows now, as it would be saved: posted to the project's
   *  other windows (§4.5.1). */
  snapshotForLive(): ReturnType<SaverSource["snapshot"]> {
    return this.opts.source.snapshot();
  }

  get hasUnsaved(): boolean {
    return this.dirty || this.inFlight !== null;
  }

  /** What the editor shows now is what the server holds: a load is not a change. */
  baseline(): void {
    const snap = this.opts.source.snapshot();
    this.lastSent = JSON.stringify({
      doc: snap.doc,
      base_revision: this.revision,
      lineage: this.lineage,
      client: this.opts.client,
      blocks: snap.blocks,
    });
  }

  /** The server moved on (a change from another lens, applied): base from here. */
  rebase(revision: number, lineage: string | null): void {
    this.revision = revision;
    this.lineage = lineage;
  }

  /** The document and fields as the editor holds them now. */
  snapshot(): { doc: NotebookDocNode; blocks: SaveBody["blocks"] } {
    return this.opts.source.snapshot();
  }

  /** Something changed: save after the quiet period, and at least every MAX_WAIT_MS. */
  changed(): void {
    if (this.stopped && this.refusedDoc) {
      // The researcher is editing what the server refused: that edit may be the fix.
      this.stopped = false;
      this.refusedDoc = false;
    }
    if (this.stopped) return;
    this.dirty = true;
    this.opts.onState({ kind: "pending" });
    const now = Date.now();
    this.pendingSince ??= now;
    if (this.timer && now - this.pendingSince >= MAX_WAIT_MS) return; // let it fire
    if (this.timer) clearTimeout(this.timer);
    this.timer = setTimeout(() => void this.flush(), this.delay);
  }

  /** Save now. Resolves `true` when everything typed is on the server. */
  async flush(): Promise<boolean> {
    if (this.timer) {
      clearTimeout(this.timer);
      this.timer = null;
    }
    this.pendingSince = null;
    // Another flush may start a save while this one waits: wait until none is in
    // flight, or this would answer "all saved" over a save that may yet fail.
    while (this.inFlight) await this.inFlight;
    if (this.stopped || !this.dirty) return !this.dirty;
    const snap = this.opts.source.snapshot();
    const body: SaveBody = {
      doc: snap.doc,
      base_revision: this.revision,
      lineage: this.lineage,
      client: this.opts.client,
      blocks: snap.blocks,
    };
    const serialised = JSON.stringify(body);
    if (serialised === this.lastSent) {
      // A selection-only change: nothing new to send.
      this.dirty = false;
      this.opts.onState({ kind: "saved" });
      return true;
    }
    this.dirty = false;
    this.opts.onState({ kind: "saving" });
    let ok = false;
    this.inFlight = (async () => {
      try {
        const answer = await this.put(body);
        this.revision = answer.revision;
        this.lineage = answer.lineage;
        this.lastSent = JSON.stringify({ ...body, base_revision: answer.revision });
        this.unanswered = null;
        this.failures = 0;
        this.opts.onSaved?.(body);
        if (answer.dropped.length) this.opts.onDropped(answer.dropped);
        ok = true;
        if (!this.dirty) this.opts.onState({ kind: "saved" });
      } catch (err) {
        this.dirty = true; // never cleared by a refusal
        // No answer at all (the connection dropped): the server may have kept it.
        if (!(err instanceof NotebookRequestError)) this.unanswered = body.doc;
        this.handleRefusal(err);
      } finally {
        this.inFlight = null;
      }
    })();
    await this.inFlight;
    if (ok && this.dirty && !this.stopped) this.changed();
    return ok && !this.dirty && this.inFlight === null;
  }

  private handleRefusal(err: unknown): void {
    if (!(err instanceof NotebookRequestError)) {
      this.retryLater();
      return;
    }
    const { reason, body } = err.refusal;
    switch (reason) {
      case "revision_conflict":
        this.opts.onState({ kind: "conflict", revision: Number(body.revision ?? this.revision) });
        return;
      case "lease_held":
        this.stopped = true;
        this.opts.onState({ kind: "leaseHeld" });
        return;
      case "notebook_replaced":
        this.stopped = true;
        this.opts.onState({ kind: "replaced" });
        return;
      case "run_in_progress":
        this.opts.onState({ kind: "paused" });
        this.retryLater(5000, true); // quiet: the banner says why, not "failed"
        return;
      case "invalid":
        this.stopped = true;
        this.refusedDoc = true;
        this.opts.onState({ kind: "invalid", path: String(body.path ?? "$") });
        return;
      default: {
        // A refusal that will not change by retrying (too large, unauthorised, gone,
        // a malformed save) stops, and says the text is not saved. Only a busy server
        // (503), a timeout and a rate limit are worth retrying. Unknown reasons never
        // merge and never clear the dirty flag.
        const status = err.refusal.status;
        if (status >= 400 && status < 500 && status !== 408 && status !== 409 && status !== 429) {
          this.stopped = true;
          this.refusedDoc = true; // too large, say: shortening it is the way out
          this.opts.onState({ kind: "invalid", path: reason });
          return;
        }
        this.retryLater();
      }
    }
  }

  private retryLater(base = 2000, quiet = false): void {
    this.failures += 1;
    const wait = Math.min(base * this.failures, 30_000);
    if (!quiet) this.opts.onState({ kind: "failed", retryInMs: wait });
    if (this.timer) clearTimeout(this.timer);
    this.timer = setTimeout(() => void this.flush(), wait);
  }

  /** The document of the last save whose reply never came (the connection
   *  dropped, not a refusal), until a save is answered. The server may have kept
   *  it: a clash that follows, with the server holding exactly this, is this
   *  window's own save, not another's (silent-failure review, 6 Dec). */
  private unanswered: SaveBody["doc"] | null = null;
  get unansweredDoc(): SaveBody["doc"] | null {
    return this.unanswered;
  }
  /** The lens agreed with the server on that document: forget it. */
  settleUnanswered(): void {
    this.unanswered = null;
  }

  /** Is the saver stopped while holding text it could not send? */
  get stranded(): boolean {
    return this.stopped && this.hasUnsaved;
  }

  /** Keep saving after the editor that owned this saver has gone: the text it
   *  last showed is frozen here, and retried until it lands (leaving the lens
   *  must never discard a refused save). */
  detach(final: { doc: NotebookDocNode; blocks: SaveBody["blocks"] }): void {
    (this.opts as { source: SaverSource }).source = { snapshot: () => final };
    (this.opts as { onState: (s: SaveState) => void }).onState = () => {};
    (this.opts as { onDropped: (ids: string[]) => void }).onDropped = () => {};
    this.opts.onSaved = undefined;
  }

  /** Stop sending, keeping the text: it is the researcher's to copy (§4.5). */
  hold(): void {
    this.stopped = true;
    this.refusedDoc = false;
    if (this.timer) clearTimeout(this.timer);
  }

  /** Count what the editor shows as not yet on the server, without sending it:
   *  text carried from a closed editor that the merge holds for the researcher
   *  (another window wrote meanwhile). `changed()` cannot, as it does nothing on
   *  a held saver, and then the line, exports and the window's close all took
   *  the held text as saved (silent-failure review, 6 Dec). */
  markUnsaved(): void {
    this.dirty = true;
  }

  /** The researcher chose to discard this window's unsaved text. */
  discard(): void {
    this.dirty = false;
    this.hold();
  }

  /** Resume after the editor took the lease back or applied a conflict. */
  resume(): void {
    this.stopped = false;
    if (this.dirty) this.changed();
  }

  dispose(): void {
    this.stopped = true;
    if (this.timer) clearTimeout(this.timer);
  }
}
