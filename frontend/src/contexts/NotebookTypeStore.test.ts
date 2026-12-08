import { afterEach, beforeEach, describe, expect, it } from "vitest";
import {
  _resetNotebookType,
  applySavedNotebookType,
  DEFAULT_NOTEBOOK_TYPE,
  getNotebookType,
  NOTEBOOK_TYPE_KEYS,
  setNotebookType,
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
    expect(DEFAULT_NOTEBOOK_TYPE).toEqual({ font: "serif", size: "medium" });
    expect(root().getAttribute("data-bn-nb-font")).toBe("serif");
    expect(root().getAttribute("data-bn-nb-size")).toBe("medium");
  });

  it("saves a choice, applies it and tells subscribers once", () => {
    let calls = 0;
    const off = subscribeNotebookType(() => calls++);
    setNotebookType("font", "sans");
    setNotebookType("font", "sans"); // no change, no news
    setNotebookType("size", "large");
    off();
    expect(getNotebookType()).toEqual({ font: "sans", size: "large" });
    expect(localStorage.getItem(NOTEBOOK_TYPE_KEYS.font)).toBe("sans");
    expect(localStorage.getItem(NOTEBOOK_TYPE_KEYS.size)).toBe("large");
    expect(root().getAttribute("data-bn-nb-font")).toBe("sans");
    expect(root().getAttribute("data-bn-nb-size")).toBe("large");
    expect(calls).toBe(2);
  });

  it("ignores a value it does not know, from a caller or from storage", () => {
    setNotebookType("font", "comic");
    setNotebookType("size", 21);
    expect(getNotebookType()).toEqual(DEFAULT_NOTEBOOK_TYPE);
    localStorage.setItem(NOTEBOOK_TYPE_KEYS.font, "mono");
    localStorage.setItem(NOTEBOOK_TYPE_KEYS.size, "small");
    applySavedNotebookType();
    expect(getNotebookType()).toEqual({ font: "serif", size: "small" });
  });

  it("puts the saved values back without writing them", () => {
    localStorage.setItem(NOTEBOOK_TYPE_KEYS.font, "sans");
    applySavedNotebookType();
    expect(getNotebookType().font).toBe("sans");
    expect(localStorage.getItem(NOTEBOOK_TYPE_KEYS.size)).toBeNull();
  });

  it("is one of the preferences the Mac keeps across a quit", () => {
    for (const key of Object.values(NOTEBOOK_TYPE_KEYS)) expect(MIRRORED_PREF_KEYS).toContain(key);
  });
});
