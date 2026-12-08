/**
 * NotebookTypeStore — how the Notebook's writing is set: Font (Serif, Sans
 * Serif) and Text Size (Small, Medium, Large). docs/design-notebook-type-menu.md.
 *
 * The same shape as DisplayPrefsStore: module state + useSyncExternalStore, each
 * choice saved through `storePref` (so the Mac app keeps it across a quit, R89)
 * and put back before first paint (`main.tsx`). Per viewer, not per study, and
 * never in the document: Export Notebook… keeps the house page.
 *
 * The store owns `data-bn-nb-font` and `data-bn-nb-size` on `<html>`; the CSS
 * (`islands/notebook/notebook-type.css`) reads them only inside `.bn-notebook`,
 * and only for the researcher's writing: cards, chips and the house's own
 * elements keep their type.
 *
 * A stored value that is not one of the allowed ones is ignored.
 *
 * @module NotebookTypeStore
 */

import { useSyncExternalStore } from "react";
import { storePref } from "../utils/nativePrefs";

export const NOTEBOOK_FONTS = ["serif", "sans"] as const;
export const NOTEBOOK_SIZES = ["small", "medium", "large"] as const;

export type NotebookFont = (typeof NOTEBOOK_FONTS)[number];
export type NotebookSize = (typeof NOTEBOOK_SIZES)[number];

export interface NotebookType {
  font: NotebookFont;
  size: NotebookSize;
}

/** Serif by default (owner, 8 Dec 2026); Medium is the tuned 19 px. */
export const DEFAULT_NOTEBOOK_TYPE: Readonly<NotebookType> = Object.freeze({ font: "serif", size: "medium" });

/** localStorage / native-mirror keys; listed in `MIRRORED_PREF_KEYS`. */
export const NOTEBOOK_TYPE_KEYS = {
  font: "bn-notebook-font",
  size: "bn-notebook-size",
} as const;

const ALLOWED = { font: NOTEBOOK_FONTS, size: NOTEBOOK_SIZES } as const;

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

function accept<K extends keyof NotebookType>(name: K, value: unknown): NotebookType[K] | null {
  return (ALLOWED[name] as readonly unknown[]).includes(value) ? (value as NotebookType[K]) : null;
}

function syncDom(): void {
  if (typeof document === "undefined") return;
  const root = document.documentElement;
  root.setAttribute("data-bn-nb-font", type.font);
  root.setAttribute("data-bn-nb-size", type.size);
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
  storePref(NOTEBOOK_TYPE_KEYS[name], next);
  syncDom();
  emit();
}

/**
 * Put the saved values back, before first paint (`main.tsx`), and again when
 * another window of the report changes them. Never writes: restoring is not choosing.
 */
export function applySavedNotebookType(): void {
  type = Object.freeze({
    font: readSaved("font") ?? DEFAULT_NOTEBOOK_TYPE.font,
    size: readSaved("size") ?? DEFAULT_NOTEBOOK_TYPE.size,
  });
  syncDom();
  emit();
}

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
