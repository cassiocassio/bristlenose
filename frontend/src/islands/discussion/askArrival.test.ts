import { describe, expect, it } from "vitest";
import type { NavEntry } from "./model";
import { resolveAskDiscussionArrival as resolve } from "./askArrival";

const entries: NavEntry[] = [
  { type: "head", id: "a", title: "First" },
  { type: "row", id: "asked", text: "Asked", title: "Asked", mark: "dot", sessions: ["s1"] },
  { type: "row", id: "unasked", text: "Unasked", title: "Unasked", mark: "hollow", sessions: [] },
  { type: "head", id: "b", title: "Second" },
  { type: "row", id: "other", text: "Other", title: "Other", mark: "hollow", sessions: [] },
];

describe("Ask Discussion arrival resolution", () => {
  it("lands asked rows and their sections in multi-session content", () => {
    expect(resolve(entries, "discussion_item", "asked", true)).toBe("content");
    expect(resolve(entries, "discussion_section", "a", true)).toBe("content");
  });
  it("uses the navigator for an unasked row, an empty section, or a single session", () => {
    expect(resolve(entries, "discussion_item", "unasked", true)).toBe("navigator");
    expect(resolve(entries, "discussion_section", "b", true)).toBe("navigator");
    expect(resolve(entries, "discussion_item", "asked", false)).toBe("navigator");
  });
  it("rejects missing, wrong-kind and duplicate identifiers", () => {
    expect(resolve(entries, "discussion_item", "", true)).toBeNull();
    expect(resolve(entries, "discussion_item", "missing", true)).toBeNull();
    expect(resolve(entries, "discussion_item", "a", true)).toBeNull();
    expect(resolve([...entries, entries[1]], "discussion_item", "asked", true)).toBeNull();
    expect(resolve([...entries, entries[0]], "discussion_section", "a", true)).toBeNull();
  });
});
