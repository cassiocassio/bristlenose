/**
 * ProjectNameStore: the project's name, as every part of the report shows it.
 *
 * Five components fetched `/info` for the name on their own, once, on mount,
 * so a rename in the Mac sidebar never reached the report: the header, the Tag
 * sidebar's "Project ‘X’ tags", the Codebooks nav, the Codebooks page and the
 * browser tab all kept the folder's name from the first analysis
 * (docs/design-project-name.md). Now there is one read and one answer.
 *
 * - **The read:** `/info`, once per page, and again when a run ends (a first
 *   analysis can turn "Untitled" into the real name). In an export it reads the
 *   embedded `/info` like everything else.
 * - **A rename:** the Mac renames through `PATCH /api/projects/{id}` and then
 *   calls `window.__bristlenose.projectRenamed(name)` (`shims/bridge.ts`),
 *   which sets the name here directly. A read already in flight when the rename
 *   lands is dropped, so it cannot put the old name back.
 *
 * The Miro and FigJam panels keep their own read: they re-read on opening and
 * guard a name the researcher has typed, so a live name would change a field
 * under the cursor.
 *
 * @module ProjectNameStore
 */

import { useEffect, useSyncExternalStore } from "react";

import { apiGet } from "../utils/api";
import { useLastRun } from "./LastRunStore";

/** `null` until the first read answers (or when it failed): callers show their fallback. */
let name: string | null = null;
/** The run (LastRunStore's `refreshKey`) the newest read was started for. */
let readFor: number | null = null;
/** Bumped by every read started and every rename, so only the newest answer lands. */
let generation = 0;
const listeners = new Set<() => void>();

function set(next: string | null): void {
  if (next === name) return;
  name = next;
  listeners.forEach((l) => l());
}

/** Read `/info` for this run, unless a read for it has already started. */
export function loadProjectName(refreshKey = 0): void {
  if (readFor === refreshKey) return;
  readFor = refreshKey;
  const mine = ++generation;
  apiGet<{ project_name: string }>("/info")
    .then((info) => {
      if (mine === generation) set(info.project_name || null);
    })
    .catch(() => {
      // Keep what is shown, and let the next mount or run try again.
      if (mine === generation) readFor = null;
    });
}

/** The project was renamed (the Mac, through the bridge). */
export function setProjectName(next: string): void {
  generation++; // a read in flight answers with the old name
  set(next.trim() || null);
}

export function getProjectName(): string | null {
  return name;
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

/** The project's name, or `null` until it is known. */
export function useProjectName(): string | null {
  const { refreshKey } = useLastRun();
  useEffect(() => {
    loadProjectName(refreshKey);
  }, [refreshKey]);
  return useSyncExternalStore(subscribe, getProjectName, getProjectName);
}

/** Tests only. */
export function resetProjectNameStore(): void {
  name = null;
  readFor = null;
  generation++;
  listeners.forEach((l) => l());
}
