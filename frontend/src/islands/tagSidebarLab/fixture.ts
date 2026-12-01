/**
 * The tag sidebar lab's data: one real project's tag counts, and nothing else.
 *
 * Counts only, as `GET /codebook` would send them: tag names are the bundled UXR codebook's
 * and the sentiment set, so no participant's words and no project name are in here. Taken
 * on 30 Nov 2026 from a 109-quote study, so the
 * lab shows a real distribution rather than a tidy invented one: one codebook with a long
 * tail of ones, a sentiment set three times its size, and one tag (goal) that is mostly
 * pending proposals.
 *
 * To refresh from another project, per tag: `count` = rows in `quote_tags` on visible
 * quotes, `tentative_count` = `proposed_tags` with `status = 'pending'`; per group,
 * `total_quotes` = distinct quotes across its tags.
 */

import type { CodebookGroupResponse, CodebookResponse } from "../../utils/types";

type Row = [name: string, count: number, tentative: number];

function group(
  id: number,
  name: string,
  subtitle: string,
  colourSet: string,
  order: number,
  frameworkId: string | null,
  totalQuotes: number,
  rows: Row[],
  isDefault = false,
): CodebookGroupResponse {
  return {
    id,
    name,
    subtitle,
    colour_set: colourSet,
    order,
    tags: rows.map(([tagName, count, tentative], i) => ({
      id: id * 100 + i,
      name: tagName,
      count,
      tentative_count: tentative,
      colour_index: i,
    })),
    total_quotes: totalQuotes,
    is_default: isDefault,
    framework_id: frameworkId,
  };
}

const GROUPS: CodebookGroupResponse[] = [
  group(2, "Sentiment", "AI-detected emotional responses", "sentiment", 0, "sentiment", 68, [
    ["frustration", 32, 0],
    ["confusion", 12, 0],
    ["doubt", 3, 0],
    ["surprise", 4, 0],
    ["satisfaction", 8, 0],
    ["delight", 3, 0],
    ["confidence", 6, 0],
  ]),
  group(3, "Behaviour", "What people actually do", "ux", 2, "uxr", 8, [
    ["workaround", 3, 1],
    ["habit", 0, 2],
    ["avoidance", 3, 1],
    ["say-do gap", 0, 0],
    ["error recovery", 0, 0],
    ["exploration", 2, 2],
  ]),
  group(4, "Pain points", "Where things break down", "emo", 3, "uxr", 12, [
    ["friction", 10, 3],
    ["dead end", 1, 2],
    ["abandonment", 0, 0],
    ["lost my place", 1, 0],
  ]),
  group(5, "Needs and desires", "What people want", "emo", 4, "uxr", 19, [
    ["unmet need", 5, 3],
    ["feature request", 4, 0],
    ["desire path", 0, 0],
    ["expectation mismatch", 10, 1],
  ]),
  group(6, "Mental models", "How people think it works", "task", 5, "uxr", 8, [
    ["mental model", 2, 3],
    ["assumption", 2, 2],
    ["prior experience", 4, 3],
    ["misconception", 0, 0],
  ]),
  group(7, "Motivation", "Why people bother", "task", 6, "uxr", 8, [
    ["goal", 2, 10],
    ["trigger", 1, 0],
    ["barrier", 4, 1],
    ["job-to-be-done", 1, 3],
  ]),
  group(8, "Emotion and trust", "How people feel", "trust", 7, "uxr", 2, [
    ["anxiety", 0, 1],
    ["trust", 1, 1],
    ["distrust", 1, 1],
  ]),
  group(9, "Context", "The world around the task", "trust", 8, "uxr", 1, [
    ["interruption", 0, 0],
    ["time pressure", 0, 0],
    ["social influence", 1, 0],
    ["device/channel", 0, 0],
  ]),
  group(10, "Learning", "How people figure things out", "opp", 9, "uxr", 1, [
    ["aha moment", 0, 1],
    ["learning curve", 0, 0],
    ["self-taught", 0, 0],
    ["expertise", 1, 3],
    ["first-time use", 0, 0],
  ]),
  // The server sends the floor's default group last (routes/codebook.py, order 9999).
  group(1, "Uncategorised", "Tags not yet assigned to any group", "", 9999, null, 1, [["information-scent", 1, 0]], true),
];

export const LAB_CODEBOOK: CodebookResponse = {
  groups: GROUPS,
  ungrouped: [],
  all_tag_names: GROUPS.flatMap((g) => g.tags.map((t) => t.name)),
  framework_quote_totals: { sentiment: 68, uxr: 59 },
  frameworks: {
    sentiment: { title: "Emotional & Cognitive Signals", author: "" },
    uxr: { title: "Bristlenose UXR Codebook", author: "" },
  },
};
