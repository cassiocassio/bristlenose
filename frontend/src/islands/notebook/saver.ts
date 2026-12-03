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

export class NotebookSaver {
  private revision: number;
  private lineage: string | null;
  private dirty = false;
  private inFlight: Promise<void> | null = null;
  private timer: ReturnType<typeof setTimeout> | null = null;
  private stopped = false;
  private lastSent = "";
  private failures = 0;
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

  /** Something changed: save after the quiet period. */
  changed(): void {
    if (this.stopped) return;
    this.dirty = true;
    this.opts.onState({ kind: "pending" });
    if (this.timer) clearTimeout(this.timer);
    this.timer = setTimeout(() => void this.flush(), this.delay);
  }

  /** Save now. Resolves `true` when everything typed is on the server. */
  async flush(): Promise<boolean> {
    if (this.timer) {
      clearTimeout(this.timer);
      this.timer = null;
    }
    if (this.inFlight) await this.inFlight;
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
        this.failures = 0;
        this.opts.onSaved?.(body);
        if (answer.dropped.length) this.opts.onDropped(answer.dropped);
        ok = true;
        if (!this.dirty) this.opts.onState({ kind: "saved" });
      } catch (err) {
        this.dirty = true; // never cleared by a refusal
        this.handleRefusal(err);
      } finally {
        this.inFlight = null;
      }
    })();
    await this.inFlight;
    if (ok && this.dirty && !this.stopped) this.changed();
    return ok && !this.dirty;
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
        this.retryLater(5000);
        return;
      case "invalid":
        this.stopped = true;
        this.opts.onState({ kind: "invalid", path: String(body.path ?? "$") });
        return;
      default:
        // Unknown reasons never merge and never clear the dirty flag.
        this.retryLater();
    }
  }

  private retryLater(base = 2000): void {
    this.failures += 1;
    const wait = Math.min(base * this.failures, 30_000);
    this.opts.onState({ kind: "failed", retryInMs: wait });
    if (this.timer) clearTimeout(this.timer);
    this.timer = setTimeout(() => void this.flush(), wait);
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
