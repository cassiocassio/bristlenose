/**
 * AnonymiseStore — the researcher-wide Anonymise, as this page knows it
 * (docs/design-user-preferences.md).
 *
 * The server resolves it for every export and agent call, so a download never
 * needs this value. The page needs it for two things only: the clipboard, which
 * builds its text synchronously inside the user gesture (a fetch in a copy would
 * leave the gesture stack and break Safari), and the status line beside an export.
 *
 * Where the value comes from:
 * - serve, in a browser: `GET /api/preferences` at boot, again when the tab comes
 *   back into view (another study's tab may have changed it), and the echo of our
 *   own `PUT`;
 * - the Mac app: the same boot read, then the app's `preferencesChanged` bridge
 *   action, which carries the value, so a toggle in the popover reaches the page
 *   before the copy the researcher picks next. A switch here asks the app, never
 *   the serve: the app's setting is the truth there;
 * - an exported HTML file: the value it was exported with, a snapshot.
 *
 * Module-level state + `useSyncExternalStore`, matching FocusModeStore.
 *
 * @module AnonymiseStore
 */

import { useSyncExternalStore } from "react";
import type { TFunction } from "i18next";
import { authHeaders } from "../utils/api";
import { getExportData } from "../utils/exportData";
import { isEmbedded } from "../utils/embedded";

let anonymise = false;
/**
 * Whether any source has told us yet. Until one has, the clipboard withholds
 * names: a copy in the first moments after load, before the boot read returns,
 * must not name participants when the researcher has Anonymise on. Fails safe:
 * a copy that should have named someone says "Participant names removed".
 */
let known = false;
/**
 * Bumped by every word that is newer than a read in flight: a Mac push, the
 * researcher's own switch, its rollback. A read applies only if nothing newer
 * arrived while it was out, so a slow GET cannot undo a push that overtook it.
 */
let epoch = 0;
/**
 * Numbers every read of the serve. Only the latest read started may apply, so two
 * reads answered out of order can't leave the older one's value standing.
 */
let reads = 0;
/**
 * Writes to the serve still on their way. A read that comes back while one is out
 * may carry the value from before it, so it applies nothing (Codex review of
 * b92ac3d40: a focus read during an On write restored Off).
 */
let writing = 0;
/**
 * Which write is the newest, for the browser's PUTs: only it may put a value back
 * or apply the serve's echo. Its own count, apart from `epoch`, which every
 * settling write bumps (Codex review of 1204c6d96: On then Off, the On settled,
 * its bump took the refused Off's right to roll back, and the page showed Off
 * over a stored On).
 */
let writeSeq = 0;
/** A write in the current burst was refused or failed: read the truth once all settle. */
let burstRefused = false;
/** Counts the Mac app's pushes: a refused write never undoes one that came after it. */
let hostSeq = 0;

const listeners = new Set<() => void>();

function emit(): void {
  for (const listener of listeners) listener();
}

export function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

// What the page shows agrees with what the clipboard does: withheld until known.
function getSnapshot(): boolean {
  return getAnonymise();
}

// Subscribers hear every change of the value the page shows and the clipboard
// applies (`getAnonymise`), unknown→off included, not only of the stored boolean.
function apply(next: boolean, nextKnown = true): void {
  const shown = getAnonymise();
  anonymise = next;
  known = nextKnown;
  if (getAnonymise() !== shown) emit();
}

function applyNewer(next: boolean, nextKnown = true): void {
  epoch += 1;
  apply(next, nextKnown);
}


/** Whether participant names are withheld, as this page last heard. */
export function useAnonymise(): boolean {
  return useSyncExternalStore(subscribe, getSnapshot, () => false);
}

/**
 * For the clipboard, outside React: what to apply now. Withholds names until the
 * value is known (see `known`).
 */
export function getAnonymise(): boolean {
  return known ? anonymise : true;
}

/**
 * The one status line beside an export: "Participant names removed" /
 * "Participant names included". Every surface calls this and never writes its own
 * sentence. Names only, never redaction (design-redact-pii.md).
 */
export function anonymiseStatusLine(t: TFunction, on: boolean = getAnonymise()): string {
  return on ? t("export.namesRemoved") : t("export.namesIncluded");
}

/**
 * Read the value the serve resolves now. A failed read keeps what we had.
 *
 * In the Mac app the app is the only authority, and the serve can lag it by one
 * push: a read could hand back the Off the serve still held while the app had
 * moved to On (Codex review of 6e3f88e74, finding 2). So an embedded page never
 * reads the serve; it hears the app's value when it says `ready`, and withholds
 * names until then.
 */
export async function loadAnonymise(): Promise<void> {
  const exported = getExportData();
  if (exported) {
    apply(Boolean((exported as { anonymised?: boolean }).anonymised));
    return;
  }
  if (isEmbedded()) return;
  const asked = epoch;
  const mine = ++reads;
  try {
    const resp = await fetch("/api/preferences", { headers: authHeaders() });
    if (!resp.ok) return;
    const body = (await resp.json()) as { anonymise?: unknown };
    if (
      typeof body.anonymise === "boolean" && epoch === asked && mine === reads && writing === 0
    ) {
      apply(body.anonymise);
    }
  } catch {
    // Offline or the serve is restarting: the next read or push corrects it.
  }
}

/** The Mac app's word, carried by its `preferencesChanged` bridge action. */
export function applyHostAnonymise(next: boolean): void {
  hostSeq += 1;
  applyNewer(next);
}

/**
 * The researcher flips the switch. Shown at once; in the Mac app the app stores
 * it and pushes it back, on the CLI the serve's echo settles it. A refused write
 * (a preferences file the serve will not save over) puts the old value back.
 */
export async function setAnonymise(next: boolean): Promise<boolean> {
  // The value and whether it was known go back together: a refusal before the
  // first read leaves names withheld, never named.
  const before = { anonymise, known };
  applyNewer(next);
  const mine = epoch;
  const rollback = () => {
    if (epoch === mine) applyNewer(before.anonymise, before.known);
  };
  if (isEmbedded()) {
    try {
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      (window as any).webkit?.messageHandlers?.navigation?.postMessage({
        type: "set-preference", key: "anonymise", value: next,
      });
    } catch {
      rollback();
      return false;
    }
    return true;
  }
  const myWrite = ++writeSeq;
  const pushesSeen = hostSeq;
  const refused = () => {
    burstRefused = true;
    if (myWrite === writeSeq && hostSeq === pushesSeen) {
      applyNewer(before.anonymise, before.known);
    }
  };
  writing += 1;
  try {
    const resp = await fetch("/api/preferences", {
      method: "PUT",
      headers: authHeaders({ "Content-Type": "application/json" }),
      body: JSON.stringify({ anonymise: next }),
    });
    if (!resp.ok) {
      refused();
      return false;
    }
    const body = (await resp.json()) as { anonymise?: unknown };
    if (typeof body.anonymise === "boolean" && myWrite === writeSeq) apply(body.anonymise);
    return true;
  } catch {
    refused();
    return false;
  } finally {
    writing -= 1;
    // A read that started while this write was out must not land after it.
    epoch += 1;
    // Putting back the value from before the newest write is a guess when an
    // earlier write was also out; once they have all settled, ask the serve.
    if (writing === 0 && burstRefused) {
      burstRefused = false;
      void loadAnonymise();
    }
  }
}

/** Re-read when the page comes back into view: another study's tab may have changed it. */
export function watchAnonymise(): () => void {
  // Embedded, the app tells the page; there is nothing to re-read (see `loadAnonymise`).
  if (typeof document === "undefined" || getExportData() || isEmbedded()) return () => {};
  const onVisible = () => {
    if (document.visibilityState === "visible") void loadAnonymise();
  };
  document.addEventListener("visibilitychange", onVisible);
  window.addEventListener("focus", onVisible);
  return () => {
    document.removeEventListener("visibilitychange", onVisible);
    window.removeEventListener("focus", onVisible);
  };
}

/** Test hook: back to the boot state. */
export function _resetAnonymiseForTests(): void {
  anonymise = false;
  known = false;
  epoch = 0;
  reads = 0;
  writing = 0;
  writeSeq = 0;
  burstRefused = false;
  hostSeq = 0;
  listeners.clear();
}
