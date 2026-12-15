/**
 * The player window's own script (bristlenose/theme/templates/player.html),
 * run against a stand-in <video>. It pins one rule: the latest request wins.
 * Until 15 Dec 2026 a second quote clicked while the first was still loading
 * played the first, because each load's listener kept its own time.
 *
 * Imported as text, not read through node:fs: `npm run build` type-checks test
 * files with no @types/node in scope (see sharedFormatContract.test.ts).
 */
import { afterEach, describe, expect, it, vi } from "vitest";
import template from "../../../bristlenose/theme/templates/player.html?raw";

const script = /<script>([\s\S]*?)<\/script>/.exec(template)?.[1] ?? "";
const body = /<body[^>]*>([\s\S]*?)<script>/.exec(template)?.[1] ?? "";

interface Page {
  video: HTMLVideoElement & { currentTime: number };
  played: () => number;
  message: (data: unknown) => void;
  seek: (src: string, t: number) => void;
}

const cleanups: Array<() => void> = [];

/** Run the page's script once, in a fresh body, as if opened at `hash`. */
function openPlayer(hash: string): Page {
  document.body.innerHTML = body;
  const video = document.querySelector("video") as Page["video"];
  let time = 0;
  Object.defineProperty(video, "currentTime", {
    configurable: true,
    get: () => time,
    set: (v: number) => {
      time = v;
    },
  });
  const play = vi.fn(() => Promise.resolve());
  video.play = play;
  video.load = vi.fn();
  // jsdom's text track list is not an event target; the page listens on it.
  Object.defineProperty(video, "textTracks", {
    configurable: true,
    value: Object.assign([], { addEventListener: vi.fn() }),
  });
  window.location.hash = hash;

  // Every run adds listeners to the shared window; keep them to this test.
  const added: Array<Parameters<typeof window.addEventListener>> = [];
  const realAdd = window.addEventListener.bind(window);
  window.addEventListener = ((...args: Parameters<typeof window.addEventListener>) => {
    added.push(args);
    realAdd(...args);
  }) as typeof window.addEventListener;
  // No opener in jsdom, so the page would open a real BroadcastChannel.
  vi.stubGlobal("BroadcastChannel", undefined);
  new Function(script)();
  window.addEventListener = realAdd;
  cleanups.push(() => added.forEach((args) => window.removeEventListener(...args)));

  const message = (data: unknown) =>
    window.dispatchEvent(new MessageEvent("message", { data, origin: window.location.origin }));
  return {
    video,
    played: () => play.mock.calls.length,
    message,
    seek: (src, t) => message({ type: "bristlenose-seek", pid: "p1", src, t }),
  };
}

afterEach(() => {
  cleanups.splice(0).forEach((fn) => fn());
  vi.unstubAllGlobals();
  window.location.hash = "";
  document.body.innerHTML = "";
});

const A = "/media/one.mp4";
const B = "/media/two.mp4";
const hashFor = (src: string, t: number) => `#src=${encodeURIComponent(src)}&t=${t}&pid=p1`;

describe("player page: the latest request wins", () => {
  it("is the page serve sends: the template has no Jinja in it", () => {
    // Serve renders this file through Jinja with no arguments. While it holds
    // no Jinja syntax, the raw file under test is the page a browser gets.
    expect(template).not.toMatch(/\{\{|\{%/);
    expect(script).toContain("loadAndSeek");
  });

  it("plays the second quote when it arrives before the recording has loaded", () => {
    const p = openPlayer(hashFor(A, 100));
    p.seek(A, 250);
    expect(p.played()).toBe(0); // still loading: nothing has started

    p.video.dispatchEvent(new Event("loadeddata"));
    expect(p.video.currentTime).toBe(250);
    expect(p.played()).toBe(1);
  });

  it("plays the only quote at its own time", () => {
    const p = openPlayer(hashFor(A, 100));
    p.video.dispatchEvent(new Event("loadeddata"));
    expect(p.video.currentTime).toBe(100);
    expect(p.played()).toBe(1);
  });

  it("ends on the new recording's time when the recording changes mid-load", () => {
    const p = openPlayer(hashFor(A, 100));
    p.seek(B, 40);
    p.video.dispatchEvent(new Event("loadeddata"));
    expect(p.video.getAttribute("src")).toBe(B);
    expect(p.video.currentTime).toBe(40);
    expect(p.played()).toBe(1);
  });

  it("seeks at once in a recording that has already loaded", () => {
    const p = openPlayer(hashFor(A, 100));
    p.video.dispatchEvent(new Event("loadeddata"));
    p.seek(A, 300);
    expect(p.video.currentTime).toBe(300);
    expect(p.played()).toBe(2);
  });

  it("does not jump when the recording reports loaded again", () => {
    const p = openPlayer(hashFor(A, 100));
    p.video.dispatchEvent(new Event("loadeddata"));
    p.seek(A, 300);
    p.video.dispatchEvent(new Event("loadeddata"));
    expect(p.video.currentTime).toBe(300);
    expect(p.played()).toBe(2);
  });

  it("a failed load leaves nothing waiting", () => {
    const p = openPlayer(hashFor(A, 100));
    p.video.dispatchEvent(new Event("error"));
    p.video.dispatchEvent(new Event("loadeddata"));
    expect(p.video.currentTime).toBe(0);
    expect(p.played()).toBe(0);
  });
});
