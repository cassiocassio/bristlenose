import { describe, expect, it } from "vitest";

import type { CodebookGroupResponse } from "../../utils/types";
import { groupLargest, perQuote, scaleMaxes } from "./scale";

function group(id: number, bars: Array<[number, number]>): CodebookGroupResponse {
  return {
    id,
    name: `g${id}`,
    subtitle: "",
    colour_set: "ux",
    order: id,
    tags: bars.map(([count, tentative], i) => ({ id: id * 10 + i, name: `t${id}-${i}`, count, tentative_count: tentative, colour_index: i })),
    total_quotes: 0,
    is_default: false,
    framework_id: null,
  };
}

const FRAMEWORKS = [
  { id: "sentiment", groups: [group(1, [[32, 0], [3, 0]])] },
  { id: "uxr", groups: [group(2, [[10, 3], [1, 0]]), group(3, [[1, 0]]), group(4, [[2, 10]])] },
];

describe("tag sidebar lab scale", () => {
  it("counts a bar as accepted plus pending, as the shipped rule does", () => {
    expect(groupLargest(group(9, [[2, 10], [4, 1]]))).toBe(12);
  });

  it("leaves each group to the component's own rule", () => {
    expect([...scaleMaxes(FRAMEWORKS, "group").values()]).toEqual([undefined, undefined, undefined, undefined]);
  });

  it("gives every group in a codebook that codebook's largest bar", () => {
    const m = scaleMaxes(FRAMEWORKS, "codebook");
    expect([m.get(1), m.get(2), m.get(3), m.get(4)]).toEqual([32, 13, 13, 13]);
  });

  it("gives every group the largest bar anywhere, sentiment included", () => {
    expect([...scaleMaxes(FRAMEWORKS, "sidebar").values()]).toEqual([32, 32, 32, 32]);
  });

  it("reads one quote's width off the track", () => {
    expect(perQuote(32, [13, 13])).toBe("1 quote = 2.46 px");
    expect(perQuote(32, [32, 1])).toBe("1 quote = 1 to 32 px, by group");
    expect(perQuote(32, [0])).toBe("no bars");
  });
});
