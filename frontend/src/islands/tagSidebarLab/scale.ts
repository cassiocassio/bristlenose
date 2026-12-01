/**
 * What a full bar stands for, per group, under each scale the lab can draw.
 *
 * - `group`: each group to its own largest count, the shipped rule (TagGroupCard and
 *   CodebookGroupColumn work it out themselves, so the lab passes nothing).
 * - `codebook`: every group in a codebook to that codebook's largest count, so one quote is
 *   the same width in every group of the codebook.
 * - `sidebar`: every group in the sidebar to the largest count anywhere in it, sentiment
 *   included.
 *
 * A bar is a tag's accepted and pending proposals together, as the shipped rule counts it.
 * Eye-hidden groups count: hiding a group must not rescale the others.
 */

import type { CodebookGroupResponse } from "../../utils/types";

export type Scope = "group" | "codebook" | "sidebar";

export const SCOPES: Array<[Scope, string]> = [
  ["group", "Each group to its own largest (shipped)"],
  ["codebook", "One scale per codebook"],
  ["sidebar", "One scale for the whole sidebar"],
];

export function isScope(v: string | null): v is Scope {
  return v === "group" || v === "codebook" || v === "sidebar";
}

interface Framework {
  id: string;
  groups: CodebookGroupResponse[];
}

/** The largest bar in a group, in quotes. */
export function groupLargest(g: CodebookGroupResponse): number {
  return Math.max(0, ...g.tags.map((t) => t.count + (t.tentative_count ?? 0)));
}

/** Group id → the count a full bar stands for; `undefined` leaves the component's own rule. */
export function scaleMaxes(frameworks: Framework[], scope: Scope): Map<number, number | undefined> {
  const out = new Map<number, number | undefined>();
  const largestOf = (groups: CodebookGroupResponse[]) => Math.max(0, ...groups.map(groupLargest));
  const everywhere = largestOf(frameworks.flatMap((fw) => fw.groups));
  for (const fw of frameworks) {
    const inCodebook = largestOf(fw.groups);
    for (const g of fw.groups) {
      out.set(g.id, scope === "group" ? undefined : scope === "codebook" ? inCodebook : everywhere);
    }
  }
  return out;
}

/** What one quote is worth in pixels, on a track `trackPx` wide, as a short reading. */
export function perQuote(trackPx: number, maxes: number[]): string {
  const live = maxes.filter((m) => m > 0);
  if (live.length === 0 || trackPx <= 0) return "no bars";
  const px = live.map((m) => trackPx / m);
  const lo = Math.min(...px);
  const hi = Math.max(...px);
  const fmt = (n: number) => (Math.round(n * 100) / 100).toString();
  return lo === hi ? `1 quote = ${fmt(lo)} px` : `1 quote = ${fmt(lo)} to ${fmt(hi)} px, by group`;
}
