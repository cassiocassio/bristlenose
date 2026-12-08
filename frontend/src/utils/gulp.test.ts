/**
 * markGulp (atoms/gulp.css): marks, restarts, and clears itself when its own
 * gulp ends, so a node shown again or moved does not gulp twice (review,
 * 8 Dec 2026: a mark left in place replayed every time the Notebook tab
 * stopped being the active one). jsdom runs no animations: these pin the
 * marking; the motion is checked in a real engine.
 */

import { describe, expect, it } from "vitest";
import { markArrived } from "./arrival";
import { markGulp } from "./gulp";

function animationEvent(target: Element, animationName: string, type = "animationend"): void {
  const e = new Event(type, { bubbles: true });
  Object.defineProperty(e, "animationName", { value: animationName });
  target.dispatchEvent(e);
}

describe("markGulp", () => {
  it("marks the element", () => {
    const el = document.createElement("a");
    markGulp(el);
    expect(el.hasAttribute("data-gulp")).toBe(true);
  });

  it("clears the mark when the gulp ends, and when its reduced-motion form ends", () => {
    for (const name of ["bn-gulp", "bn-gulp-lit"]) {
      const el = document.createElement("a");
      markGulp(el);
      animationEvent(el, name);
      expect(el.hasAttribute("data-gulp")).toBe(false);
    }
  });

  it("clears the mark when the gulp is cut short", () => {
    const el = document.createElement("a");
    markGulp(el);
    animationEvent(el, "bn-gulp", "animationcancel");
    expect(el.hasAttribute("data-gulp")).toBe(false);
  });

  it("keeps its mark through a child's animation or another animation's end", () => {
    const el = document.createElement("a");
    const child = document.createElement("span");
    el.appendChild(child);
    markGulp(el);
    animationEvent(child, "bn-gulp");
    animationEvent(el, "bn-arrival");
    expect(el.hasAttribute("data-gulp")).toBe(true);
  });

  it("keeps a restarted gulp when the old one's cancel arrives late", () => {
    const el = document.createElement("a");
    markGulp(el);
    markGulp(el);
    let running = [{ animationName: "bn-gulp" }];
    Object.defineProperty(el, "getAnimations", { value: () => running });
    animationEvent(el, "bn-gulp", "animationcancel");
    expect(el.hasAttribute("data-gulp")).toBe(true);
    running = [];
    animationEvent(el, "bn-gulp");
    expect(el.hasAttribute("data-gulp")).toBe(false);
  });

  it("is independent of an arrival flash on the same element", () => {
    const el = document.createElement("div");
    markArrived(el);
    markGulp(el);
    animationEvent(el, "bn-gulp");
    expect(el.hasAttribute("data-gulp")).toBe(false);
    expect(el.hasAttribute("data-arrived")).toBe(true);
    animationEvent(el, "bn-arrival");
    expect(el.hasAttribute("data-arrived")).toBe(false);
  });
});
