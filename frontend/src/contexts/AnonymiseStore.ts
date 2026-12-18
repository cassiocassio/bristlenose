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

function apply(next: boolean): void {
  known = true;
  if (next === anonymise) return;
  anonymise = next;
  emit();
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

/** Read the value the serve resolves now. A failed read keeps what we had. */
export async function loadAnonymise(): Promise<void> {
  const exported = getExportData();
  if (exported) {
    apply(Boolean((exported as { anonymised?: boolean }).anonymised));
    return;
  }
  try {
    const resp = await fetch("/api/preferences", { headers: authHeaders() });
    if (!resp.ok) return;
    const body = (await resp.json()) as { anonymise?: unknown };
    if (typeof body.anonymise === "boolean") apply(body.anonymise);
  } catch {
    // Offline or the serve is restarting: the next read or push corrects it.
  }
}

/** The Mac app's word, carried by its `preferencesChanged` bridge action. */
export function applyHostAnonymise(next: boolean): void {
  apply(next);
}

/**
 * The researcher flips the switch. Shown at once; in the Mac app the app stores
 * it and pushes it back, on the CLI the serve's echo settles it. A refused write
 * (a preferences file the serve will not save over) puts the old value back.
 */
export async function setAnonymise(next: boolean): Promise<boolean> {
  const before = anonymise;
  apply(next);
  if (isEmbedded()) {
    try {
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      (window as any).webkit?.messageHandlers?.navigation?.postMessage({
        type: "set-preference", key: "anonymise", value: next,
      });
    } catch {
      apply(before);
      return false;
    }
    return true;
  }
  try {
    const resp = await fetch("/api/preferences", {
      method: "PUT",
      headers: authHeaders({ "Content-Type": "application/json" }),
      body: JSON.stringify({ anonymise: next }),
    });
    if (!resp.ok) {
      apply(before);
      return false;
    }
    const body = (await resp.json()) as { anonymise?: unknown };
    if (typeof body.anonymise === "boolean") apply(body.anonymise);
    return true;
  } catch {
    apply(before);
    return false;
  }
}

/** Re-read when the page comes back into view: another study's tab may have changed it. */
export function watchAnonymise(): () => void {
  if (typeof document === "undefined" || getExportData()) return () => {};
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
  listeners.clear();
}
