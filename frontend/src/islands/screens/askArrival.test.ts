import { describe, expect, it } from "vitest";
import { resolveAskScreenArrival } from "./askArrival";
import { screenRef, type ScreenLike, type ScreenTabLike } from "./screenModel";

const tab = (session_id: string): ScreenTabLike => ({ session_id, t: 0, crop: [0, 0, 1, 1], heading: "", visits: [] });
const screen = (key: string, ...sessions: string[]): ScreenLike => ({ key, name: "", tabs: sessions.map(tab) });

describe("Ask screen version resolution", () => {
  it("finds the exact screen and session in the current response", () => {
    const rows = [screen("url:/private/one", "s1"), screen("url:/private/two", "s1", "s2")];
    const result = resolveAskScreenArrival(rows, screenRef(rows[1].key), "s2");
    expect(result).toEqual({ screenIndex: 1, tabIndex: 1 });
    expect(JSON.stringify(result)).not.toContain("private");
    expect(resolveAskScreenArrival([...rows].reverse(), screenRef(rows[1].key), "s2"))
      .toEqual({ screenIndex: 0, tabIndex: 1 });
  });

  it("rejects missing or ambiguous sessions and stale or empty tokens", () => {
    const rows = [screen("one", "s1", "s1")];
    expect(resolveAskScreenArrival(rows, screenRef("one"), "s1")).toBeNull();
    expect(resolveAskScreenArrival(rows, screenRef("one"), "s2")).toBeNull();
    expect(resolveAskScreenArrival(rows, screenRef("other"), "s1")).toBeNull();
    expect(resolveAskScreenArrival(rows, "", "s1")).toBeNull();
    expect(resolveAskScreenArrival(rows, screenRef("one"), "")).toBeNull();
  });

  it("refuses a collision even when only one screen has the requested session", () => {
    const first = "screen-1pewd68-64313";
    const second = "screen-1jczepu-66093";
    expect(first).not.toBe(second);
    expect(screenRef(first)).toBe(screenRef(second));
    const rows = [screen(first, "s1"), screen(second, "s2")];
    expect(resolveAskScreenArrival(rows, screenRef(first), "s1")).toBeNull();
    expect(resolveAskScreenArrival(rows, screenRef(first), "s2")).toBeNull();
  });
});
