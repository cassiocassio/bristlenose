/**
 * Video in place (docs/design-notebook.md §10): what a researcher would notice
 * if these broke. Twenty open clips each holding a decoder; a clip that runs on
 * into the next speaker (in WebKit, the Mac app's engine, too); a scrub that
 * wanders off the quote; a sound-only session offering a clip it can't show.
 */

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { ClipPlayer, resetSessionMediaForTests, sessionMedia, stopAt } from "./ClipPlayer";
import { ensureNotebookStrings } from "./notebookStrings";

const respond = (body: unknown) =>
  new Response(typeof body === "string" ? body : JSON.stringify(body), {
    status: 200,
    headers: { "Content-Type": "application/json", "Content-Language": "es" },
  });

function stubServer() {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string) => {
      if (url.endsWith("/video-map"))
        return respond({
          video_map: { s1: "/media/s1.mp4", s2: "/media/s2.mp3", s3: "/media/s3.caf", p1: "/media/s1.mp4" },
          audio_only: ["s2", "s3"],
        });
      if (url.endsWith("/sessions")) return respond({ sessions: [{ session_id: "s1", thumbnail_url: "/t.jpg" }] });
      if (url.endsWith("/subtitles.vtt")) return respond("WEBVTT\n");
      return respond({});
    }),
  );
}

type Listeners = Record<string, () => void>;

function fakeVideo(over: Record<string, unknown> = {}) {
  const listeners: Listeners = {};
  const video = {
    paused: false,
    currentTime: 0,
    playbackRate: 1,
    pause: vi.fn(function (this: { paused: boolean }) {
      this.paused = true;
    }),
    addEventListener: (k: string, f: () => void) => (listeners[k] = f),
    removeEventListener: vi.fn(),
    ...over,
  };
  return { video: video as unknown as HTMLVideoElement & { currentTime: number; paused: boolean }, listeners };
}

async function players(n: number): Promise<HTMLVideoElement[]> {
  return waitFor(() => {
    const v = [...document.querySelectorAll("video")];
    if (v.length < n) throw new Error("not yet");
    return v;
  });
}

describe("ClipPlayer", () => {
  beforeEach(async () => {
    resetSessionMediaForTests();
    await ensureNotebookStrings();
  });
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
    vi.useRealTimers();
    cleanup();
  });

  it("offers clips for sessions with video only, by the server's word, not the extension", async () => {
    stubServer();
    const media = await sessionMedia();
    expect([...media.keys()]).toEqual(["s1"]); // not s3, a .caf the client never listed
    expect(media.get("s1")?.poster).toBe("/t.jpg");
  });

  it("loads nothing until Play, plays inside the click, and one player at a time", async () => {
    stubServer();
    vi.spyOn(HTMLMediaElement.prototype, "load").mockImplementation(() => {});
    vi.spyOn(HTMLMediaElement.prototype, "pause").mockImplementation(() => {});
    const play = vi.spyOn(HTMLMediaElement.prototype, "play").mockImplementation(async () => {});
    render(
      <>
        <ClipPlayer session="s1" start={10} end={14} language="en" />
        <ClipPlayer session="s1" start={40} end={44} language="en" />
      </>,
    );
    const [a, b] = await players(2);
    expect(a.getAttribute("src")).toBeNull();
    expect(a.getAttribute("preload")).toBe("none");
    const [playA, playB] = screen.getAllByRole("button", { name: "Play Clip" });
    await act(async () => {
      fireEvent.click(playA);
    });
    await waitFor(() => expect(a.getAttribute("src")).toBe("/media/s1.mp4"));
    // preload="none" sends no metadata until play() starts the load (a browser
    // found this, 3 Dec 2026): play is called in the click, not after.
    expect(play).toHaveBeenCalledTimes(1);
    a.dispatchEvent(new Event("loadedmetadata"));
    expect(a.currentTime).toBe(7); // 3 s of lead-in, as the clip export
    expect(document.activeElement).toBe(a); // focus follows the gone Play button
    await act(async () => {
      fireEvent.click(playB);
    });
    await waitFor(() => expect(b.getAttribute("src")).toBe("/media/s1.mp4"));
    expect(a.getAttribute("src")).toBeNull(); // released: one decoder at a time
  });

  it("releases its recording when the clip is closed", async () => {
    stubServer();
    const load = vi.spyOn(HTMLMediaElement.prototype, "load").mockImplementation(() => {});
    vi.spyOn(HTMLMediaElement.prototype, "pause").mockImplementation(() => {});
    vi.spyOn(HTMLMediaElement.prototype, "play").mockImplementation(async () => {});
    const view = render(<ClipPlayer session="s1" start={10} end={14} language="en" />);
    const [v] = await players(1);
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Play Clip" }));
    });
    view.unmount();
    expect(v.getAttribute("src")).toBeNull();
    expect(load).toHaveBeenCalled();
  });

  it("does not call a clip released before it started unplayable", async () => {
    stubServer();
    vi.spyOn(HTMLMediaElement.prototype, "load").mockImplementation(() => {});
    vi.spyOn(HTMLMediaElement.prototype, "pause").mockImplementation(() => {});
    vi.spyOn(HTMLMediaElement.prototype, "play").mockImplementation(() =>
      Promise.reject(new DOMException("interrupted", "AbortError")),
    );
    render(<ClipPlayer session="s1" start={10} end={14} language="en" />);
    await players(1);
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Play Clip" }));
    });
    expect(screen.queryByText("This clip can’t be played.")).toBeNull();
  });

  it("stops at the end by timer even where the frame callback never comes (WebKit)", () => {
    vi.useFakeTimers();
    const { video } = fakeVideo({ currentTime: 15, requestVideoFrameCallback: () => 1 });
    stopAt(video, 16, 10);
    video.currentTime = 15.8;
    vi.advanceTimersByTime(250);
    expect(video.pause).not.toHaveBeenCalled();
    video.currentTime = 16.01;
    vi.advanceTimersByTime(250);
    expect(video.pause).toHaveBeenCalled();
  });

  it("stops by frame callback where it comes, and again after playing on", () => {
    const frames: Array<(now: number, meta: { mediaTime: number }) => void> = [];
    const { video, listeners } = fakeVideo({
      paused: true, // the timer has nothing to do: the frames must stop it
      requestVideoFrameCallback: (cb: (now: number, meta: { mediaTime: number }) => void) => {
        frames.push(cb);
        return frames.length;
      },
      cancelVideoFrameCallback: vi.fn(),
    });
    stopAt(video, 16, 10);
    frames[0](0, { mediaTime: 15.9 });
    expect(video.pause).not.toHaveBeenCalled();
    frames[1](0, { mediaTime: 16.02 });
    expect(video.pause).toHaveBeenCalledTimes(1);
    listeners.play();
    frames[2](0, { mediaTime: 16.03 });
    expect(video.pause).toHaveBeenCalledTimes(2);
  });

  it("brings a scrub outside the window back to it", () => {
    const { video, listeners } = fakeVideo({ paused: true });
    stopAt(video, 16, 10);
    video.currentTime = 2;
    listeners.seeking();
    expect(video.currentTime).toBe(10);
    video.currentTime = 50;
    listeners.seeking();
    expect(video.currentTime).toBe(16);
  });

  it("gives a quote with no recorded end a window from its start", async () => {
    stubServer();
    vi.spyOn(HTMLMediaElement.prototype, "load").mockImplementation(() => {});
    vi.spyOn(HTMLMediaElement.prototype, "pause").mockImplementation(() => {}); // jsdom has no media
    vi.spyOn(HTMLMediaElement.prototype, "play").mockImplementation(async () => {});
    render(<ClipPlayer session="s1" start={20} end={0} language="en" />);
    const [v] = await players(1);
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Play Clip" }));
    });
    v.dispatchEvent(new Event("loadedmetadata"));
    expect(v.currentTime).toBe(17);
    // A window that ended before it began (0 + 2 s) would clamp the playhead to 2 s.
    v.dispatchEvent(new Event("seeking"));
    expect(v.currentTime).toBe(17);
    // (No assertion on pause: jsdom's video is always paused, so one could not fail.)
  });
});
