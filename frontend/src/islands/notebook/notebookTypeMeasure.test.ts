import { describe, expect, it } from "vitest";
import { cplMoved, typeMeasure } from "./notebookTypeMeasure";

// The leading formula itself is pinned from the stylesheet by
// tests/test_notebook_type_css.py: a web test cannot read the CSS (the runner
// stubs CSS imports, and `tsc -b` has no node:fs).

describe("typeMeasure", () => {
  it("counts characters a line, less what word breaks leave", () => {
    // Georgia at 19 px: 0.4379 em a character, a 684 px column.
    const m = typeMeasure(684, 0.4379 * 19, 0.481 * 19, 19)!;
    expect(m.cpl).toBe(77);
    expect(m.xh).toBeCloseTo(0.481, 3);
    expect(m.sizePx).toBe(19);
  });

  it("gives the design's counts for a narrow window and for Large", () => {
    expect(typeMeasure(528, 0.4379 * 19, 0.481 * 19, 19)!.cpl).toBe(60);
    expect(typeMeasure(408, 0.4379 * 19, 0.481 * 19, 19)!.cpl).toBe(46);
    expect(typeMeasure(568, 0.4379 * 21, 0.481 * 21, 21)!.cpl).toBe(58);
  });

  it("measures nothing from a page not laid out", () => {
    expect(typeMeasure(0, 8, 9, 19)).toBeNull();
    expect(typeMeasure(684, 0, 9, 19)).toBeNull();
    expect(typeMeasure(684, 8, 0, 19)).toBeNull();
    expect(typeMeasure(684, 8, 9, Number.NaN)).toBeNull();
  });
});

describe("cplMoved", () => {
  it("takes the first count, and then only a move of three characters or more", () => {
    expect(cplMoved(null, 77)).toBe(true);
    expect(cplMoved(77, 75)).toBe(false); // a classic scrollbar's worth: no change
    expect(cplMoved(77, 74)).toBe(true);
    expect(cplMoved(60, 63)).toBe(true);
  });
});
