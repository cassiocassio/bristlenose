/**
 * The highlighter's stroke is a function of where the badge is on screen,
 * never of time; and only a dismissal (not scrolling) spends the marker.
 */
import { describe, expect, it } from "vitest";
import { isNewDismissed, NEW_DISMISSED_EVENT } from "./newMaterial";
import { dismissNew, inkStroke } from "./newMaterialBadge";

describe("inkStroke", () => {
  // Rising up the page, well below its landing spot under the toolbar.
  const at = (y: number, pastLanding = -5, atBottom = false) => inkStroke({ y, pastLanding, atBottom });

  it("has no ink while the heading is still low on the page", () => {
    expect(at(1)).toEqual({ from: 0, to: 0 });
    expect(at(0.95).to).toBe(0);
  });

  it("draws left to right as the heading rises through the lower third", () => {
    const a = at(0.9).to, b = at(0.8).to, c = at(0.7).to;
    expect(0 < a && a < b && b < c && c < 1).toBe(true);
    expect(at(0.8).from).toBe(0);
  });

  it("is whole through the reading area, and where a Contents click lands the heading", () => {
    for (const y of [0.65, 0.5, 0.3, 0.1]) expect(at(y)).toEqual({ from: 0, to: 1 });
    expect(at(0.06, 0)).toEqual({ from: 0, to: 1 });
  });

  it("wipes off onward as the heading goes under the toolbar, tail chasing the head", () => {
    const a = at(0.04, 0.3), b = at(0.02, 0.7);
    expect(a.to).toBe(1);
    expect(0 < a.from && a.from < b.from && b.from < 1).toBe(true);
    expect(at(0, 1.2)).toEqual({ from: 1, to: 1 });
  });

  it("finishes the stroke on a page that cannot scroll any further", () => {
    expect(at(0.85, -5, true)).toEqual({ from: 0, to: 1 });
    // ...but not for a heading still below the fold.
    expect(at(1.2, -5, true).to).toBe(0);
  });
});

describe("dismissal", () => {
  it("is scoped to the import's token", () => {
    localStorage.clear();
    expect(isNewDismissed("theme-group-3", "t1")).toBe(false);
    dismissNew("theme-group-3", "t1");
    expect(isNewDismissed("theme-group-3", "t1")).toBe(true);
    expect(isNewDismissed("theme-group-3", "t2")).toBe(false);
    expect(isNewDismissed("theme-group-3", null)).toBe(false);
  });

  it("tells the page", () => {
    const heard: unknown[] = [];
    const listen = (e: Event) => heard.push((e as CustomEvent).detail);
    document.addEventListener(NEW_DISMISSED_EVENT, listen);
    dismissNew("section-cluster-9", "t4");
    document.removeEventListener(NEW_DISMISSED_EVENT, listen);
    expect(heard).toEqual([{ key: "section-cluster-9", newSince: "t4" }]);
  });
});
