import type { NavEntry } from "./model";

/** Resolve against the same merged rows the Discussion lens renders.
 * A stale or ambiguous reference must never land on an unrelated question. */
export function resolveAskDiscussionArrival(
  entries: NavEntry[], kind: "discussion_item" | "discussion_section", id: string, multi: boolean,
): "content" | "navigator" | null {
  if (!id) return null;
  const type = kind === "discussion_item" ? "row" : "head";
  const matches = entries.flatMap((entry, index) => entry.type === type && entry.id === id ? [index] : []);
  if (matches.length !== 1) return null;
  const index = matches[0];
  const entry = entries[index];
  // The all-session content has headings only in a multi-session study.
  if (!multi) return "navigator";
  if (entry.type === "row") return entry.sessions.length ? "content" : "navigator";
  for (let i = index + 1; i < entries.length && entries[i].type !== "head"; i++) {
    const row = entries[i];
    if (row.type === "row" && row.sessions.length) return "content";
  }
  return "navigator";
}
