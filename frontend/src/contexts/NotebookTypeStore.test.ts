import { afterEach, beforeEach, describe, expect, it } from "vitest";
import {
  _resetNotebookType,
  applySavedNotebookType,
  DEFAULT_NOTEBOOK_TYPE,
  getNotebookType,
  normaliseSize,
  NOTEBOOK_TYPE_KEYS,
  setNotebookType,
  SIZE_STOPS,
  subscribeNotebookType,
} from "./NotebookTypeStore";
import { MIRRORED_PREF_KEYS } from "../utils/nativePrefs";

const root = () => document.documentElement;

beforeEach(() => {
  localStorage.clear();
  _resetNotebookType();
});
afterEach(() => _resetNotebookType());

describe("NotebookTypeStore", () => {
  it("starts Serif and Medium, and says so on <html>", () => {
    expect(DEFAULT_NOTEBOOK_TYPE).toEqual({ font: "serif", size: 0.5 });
    expect(SIZE_STOPS).toEqual({ small: 0, medium: 0.5, large: 1 });
    expect(root().getAttribute("data-bn-nb-font")).toBe("serif");
    expect(root().style.getPropertyValue("--bn-nb-size-s")).toBe("0.5");
  });

  it("saves a choice, applies it and tells subscribers once", () => {
    let calls = 0;
    const off = subscribeNotebookType(() => calls++);
    setNotebookType("font", "sans");
    setNotebookType("font", "sans"); // no change, no news
    setNotebookType("size", 0.731);
    off();
    expect(getNotebookType()).toEqual({ font: "sans", size: 0.73 });
    expect(localStorage.getItem(NOTEBOOK_TYPE_KEYS.font)).toBe("sans");
    expect(localStorage.getItem(NOTEBOOK_TYPE_KEYS.size)).toBe("0.73");
    expect(root().getAttribute("data-bn-nb-font")).toBe("sans");
    expect(root().style.getPropertyValue("--bn-nb-size-s")).toBe("0.73");
    expect(calls).toBe(2);
  });

  it("takes any size between the stops, held to 0..1 at two places", () => {
    expect(normaliseSize(0.333)).toBe(0.33);
    expect(normaliseSize("0.8")).toBe(0.8);
    expect(normaliseSize(-2)).toBe(0);
    expect(normaliseSize(7)).toBe(1);
    expect(normaliseSize("")).toBeNull();
    expect(normaliseSize("big")).toBeNull();
    expect(normaliseSize(Number.NaN)).toBeNull();
    // The first build's words still load.
    expect(normaliseSize("small")).toBe(0);
    expect(normaliseSize("medium")).toBe(0.5);
    expect(normaliseSize("large")).toBe(1);
  });

  it("ignores a value it does not know, from a caller or from storage", () => {
    setNotebookType("font", "comic");
    setNotebookType("size", "huge");
    expect(getNotebookType()).toEqual(DEFAULT_NOTEBOOK_TYPE);
    localStorage.setItem(NOTEBOOK_TYPE_KEYS.font, "mono");
    localStorage.setItem(NOTEBOOK_TYPE_KEYS.size, "large");
    applySavedNotebookType();
    expect(getNotebookType()).toEqual({ font: "serif", size: 1 });
  });

  it("puts the saved values back without writing them", () => {
    localStorage.setItem(NOTEBOOK_TYPE_KEYS.font, "sans");
    applySavedNotebookType();
    expect(getNotebookType().font).toBe("sans");
    expect(localStorage.getItem(NOTEBOOK_TYPE_KEYS.size)).toBeNull();
  });

  it("is one of the preferences the Mac keeps across a quit, within its value limit", () => {
    for (const key of Object.values(NOTEBOOK_TYPE_KEYS)) expect(MIRRORED_PREF_KEYS).toContain(key);
    setNotebookType("size", 0.123456789);
    expect(String(getNotebookType().size).length).toBeLessThanOrEqual(32);
  });
});
