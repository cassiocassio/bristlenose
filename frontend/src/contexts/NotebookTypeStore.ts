/**
 * NotebookTypeStore — how the Notebook's writing is set: Font (Serif, Sans
 * Serif) and Text Size. docs/design-notebook-type-menu.md.
 *
 * Text Size is continuous, as Density is on Quotes (owner, 8 Dec 2026: "if we
 * can make it smooth like we did in the quotes we should"): 0 (Small, 17 px) to
 * 1 (Large, 21 px), two decimal places, Medium (the tuned 19 px) at 0.5. The
 * menus name the three stops; the Mac popover's slider moves freely between.
 *
 * The same shape as DisplayPrefsStore: module state + useSyncExternalStore, each
 * choice saved through `storePref` (so the Mac app keeps it across a quit, R89).
 * Per viewer, not per study, and never in the document: Export Notebook… keeps
 * the house page.
 *
 * Loaded with the Notebook only (the lens and the browser's Aa menu), never at
 * first paint: the first-paint bundle has no bytes to spare, and nothing else
 * reads these. It puts the saved values back as it loads, before the lens draws.
 * It owns `data-bn-nb-font` and `--bn-nb-size-s` on `<html>`; the CSS
 * (`islands/notebook/notebook-type.css`) reads them only for the writing.
 *
 * A stored value that is not one of the allowed ones is ignored.
 *
 * @module NotebookTypeStore
 */

import { useSyncExternalStore } from "react";
import { storePref } from "../utils/nativePrefs";

export const NOTEBOOK_FONTS = ["serif", "sans"] as const;
export type NotebookFont = (typeof NOTEBOOK_FONTS)[number];

/** The three named sizes on the continuous scale. */
export const SIZE_STOPS = { small: 0, medium: 0.5, large: 1 } as const;
export type NotebookSizeStop = keyof typeof SIZE_STOPS;

export interface NotebookType {
  font: NotebookFont;
  /** 0 to 1, two decimals; 0.5 is Medium. */
  size: number;
}

/** Serif by default (owner, 8 Dec 2026); Medium is the tuned 19 px. */
export const DEFAULT_NOTEBOOK_TYPE: Readonly<NotebookType> = Object.freeze({ font: "serif", size: SIZE_STOPS.medium });

/** localStorage / native-mirror keys; listed in `MIRRORED_PREF_KEYS`. */
export const NOTEBOOK_TYPE_KEYS = {
  font: "bn-notebook-font",
  size: "bn-notebook-size",
} as const;

/** A size clamped to 0..1 and rounded to two places, or null if it is not one.
 *  The first build's words (small, medium, large) still load. */
export function normaliseSize(value: unknown): number | null {
  if (typeof value === "string" && Object.prototype.hasOwnProperty.call(SIZE_STOPS, value)) {
    return SIZE_STOPS[value as NotebookSizeStop];
  }
  const n = typeof value === "number" ? value : typeof value === "string" && value.trim() !== "" ? Number(value) : NaN;
  if (!Number.isFinite(n)) return null;
  return Math.round(Math.max(0, Math.min(1, n)) * 100) / 100;
}

function accept<K extends keyof NotebookType>(name: K, value: unknown): NotebookType[K] | null {
  if (name === "size") return normaliseSize(value) as NotebookType[K] | null;
  return (NOTEBOOK_FONTS as readonly unknown[]).includes(value) ? (value as NotebookType[K]) : null;
}

let type: Readonly<NotebookType> = DEFAULT_NOTEBOOK_TYPE;
const listeners = new Set<() => void>();

function emit(): void {
  for (const listener of listeners) listener();
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

function getSnapshot(): Readonly<NotebookType> {
  return type;
}

function syncDom(): void {
  if (typeof document === "undefined") return;
  const root = document.documentElement;
  root.setAttribute("data-bn-nb-font", type.font);
  root.style.setProperty("--bn-nb-size-s", String(type.size));
}

function readSaved<K extends keyof NotebookType>(name: K): NotebookType[K] | null {
  try {
    return accept(name, localStorage.getItem(NOTEBOOK_TYPE_KEYS[name]));
  } catch {
    return null;
  }
}

/** Subscribe to the Notebook's type choices. */
export function useNotebookType(): Readonly<NotebookType> {
  return useSyncExternalStore(subscribe, getSnapshot, () => DEFAULT_NOTEBOOK_TYPE);
}

/** For code outside React (the Mac bridge post, the leading measure). */
export const subscribeNotebookType = subscribe;

export function getNotebookType(): Readonly<NotebookType> {
  return type;
}

/** Set one choice: validates, saves (and mirrors to the Mac), applies. */
export function setNotebookType<K extends keyof NotebookType>(name: K, value: unknown): void {
  const next = accept(name, value);
  if (next === null || type[name] === next) return;
  type = Object.freeze({ ...type, [name]: next });
  storePref(NOTEBOOK_TYPE_KEYS[name], String(next));
  syncDom();
  emit();
}

/**
 * Put the saved values back: as this module loads, and again when another
 * window of the report changes them. Never writes: restoring is not choosing.
 */
export function applySavedNotebookType(): void {
  type = Object.freeze({
    font: readSaved("font") ?? DEFAULT_NOTEBOOK_TYPE.font,
    size: readSaved("size") ?? DEFAULT_NOTEBOOK_TYPE.size,
  });
  syncDom();
  emit();
}

applySavedNotebookType();

// Windows of the report share this storage; see DisplayPrefsStore for why.
if (typeof window !== "undefined") {
  window.addEventListener("storage", (e) => {
    if (e.key === null || Object.values(NOTEBOOK_TYPE_KEYS).includes(e.key as never)) {
      applySavedNotebookType();
    }
  });
}

/** Test seam — reset to the defaults, without touching storage. */
export function _resetNotebookType(): void {
  type = DEFAULT_NOTEBOOK_TYPE;
  syncDom();
  emit();
}
