/**
 * Which board layout the Screens lens uses. A researcher always gets DEFAULT_LAYOUT ("spill"); a
 * debug build (utils/debugBuild.ts) may pick another from the lens's Layout menu, to compare them
 * on real studies (the owner, 5 Dec 2026). The pick is kept in this browser's localStorage, which
 * the Mac app's web view clears at quit: a debug choice, not a preference.
 */
import { useSyncExternalStore } from "react";
import { isDebugBuild } from "../../utils/debugBuild";
import { type BoardLayout, DEFAULT_LAYOUT, isBoardLayout } from "./layout";

const KEY = "bristlenose-screens-debug-layout";
const listeners = new Set<() => void>();
let picked: BoardLayout | null = null;

function read(): BoardLayout {
  if (picked) return picked;
  try {
    const v = localStorage.getItem(KEY);
    picked = isBoardLayout(v) ? v : DEFAULT_LAYOUT;
  } catch {
    picked = DEFAULT_LAYOUT;
  }
  return picked;
}

/** The layout in force: the debug pick in a debug build, else always the default. */
export function boardLayout(): BoardLayout {
  return isDebugBuild() ? read() : DEFAULT_LAYOUT;
}

export function setBoardLayout(v: BoardLayout): void {
  picked = v;
  try {
    localStorage.setItem(KEY, v);
  } catch {
    // A debug choice: losing it costs nothing.
  }
  listeners.forEach((l) => l());
}

function subscribe(l: () => void): () => void {
  listeners.add(l);
  return () => listeners.delete(l);
}

export function useBoardLayout(): BoardLayout {
  return useSyncExternalStore(subscribe, boardLayout);
}

/** Tests: forget the pick. */
export function resetBoardLayout(): void {
  picked = null;
}
