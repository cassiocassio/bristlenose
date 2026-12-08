import { describe, expect, it } from "vitest";
import { typeMeasure } from "./notebookTypeMeasure";

/** The leading rule in notebook-type.css, as arithmetic, to check the measure
 *  against the design's table (docs/design-notebook-type-menu.md §4). */
function leading(cpl: number, xh: number, size: number): number {
  const raw = 1.5 + 0.005 * (cpl - 77) + (xh - 0.481) + 2 * (1 / size - 1 / 19);
  return Math.min(1.7, Math.max(1.35, raw));
}

describe("typeMeasure", () => {
  it("counts characters a line, less what word breaks leave", () => {
    // Georgia at 19 px: 0.4379 em a character, a 684 px column.
    const m = typeMeasure(684, 0.4379 * 19, 0.481 * 19, 19)!;
    expect(m.cpl).toBe(77);
    expect(m.xh).toBeCloseTo(0.481, 3);
    expect(leading(m.cpl, m.xh, m.sizePx)).toBeCloseTo(1.5, 2); // the tuned page
  });

  it("gives the design's values for a narrow window and for Large", () => {
    const narrow = typeMeasure(528, 0.4379 * 19, 0.481 * 19, 19)!;
    expect(narrow.cpl).toBe(60);
    expect(leading(narrow.cpl, narrow.xh, 19)).toBeCloseTo(1.415, 3);
    const tiny = typeMeasure(408, 0.4379 * 19, 0.481 * 19, 19)!;
    expect(leading(tiny.cpl, tiny.xh, 19)).toBe(1.35); // the floor
    const large = typeMeasure(568, 0.4379 * 21, 0.481 * 21, 21)!;
    expect(large.cpl).toBe(58);
    expect(leading(large.cpl, large.xh, 21)).toBeCloseTo(1.39, 2);
  });

  it("measures nothing from a page not laid out", () => {
    expect(typeMeasure(0, 8, 9, 19)).toBeNull();
    expect(typeMeasure(684, 0, 9, 19)).toBeNull();
    expect(typeMeasure(684, 8, 0, 19)).toBeNull();
    expect(typeMeasure(684, 8, 9, Number.NaN)).toBeNull();
  });
});
