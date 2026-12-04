import { describe, it, expect, vi, afterEach } from "vitest";
import { _resetEmbeddedCache } from "../utils/embedded";
import { getProjectName, resetProjectNameStore } from "../contexts/ProjectNameStore";
import {
  postTimelineState,
  postQuoteEditsState,
  installBridge,
  postRouteChange,
  postReady,
  postEditingStarted,
  postEditingEnded,
  postProjectAction,
  postPlayerState,
  postStoreMiroToken,
  postFocusChange,
  postDisplayPrefs,
  postReportError,
  postOpenProblemReport,
  PROBLEM_REPORT_MESSAGE_LIMIT,
  REPORT_ERROR_MESSAGE_LIMIT,
  REPORT_ERROR_FRAME_LIMIT,
  REPORT_ERROR_FRAME_LENGTH,
} from "./bridge";

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

function setEmbedded(v: boolean): void {
  (window as unknown as Record<string, unknown>).__BRISTLENOSE_EMBEDDED__ = v;
  _resetEmbeddedCache();
}

function clearEmbedded(): void {
  delete (window as unknown as Record<string, unknown>).__BRISTLENOSE_EMBEDDED__;
  _resetEmbeddedCache();
}

function installMockWebkit() {
  const postMessage = vi.fn();
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  (window as any).webkit = {
    messageHandlers: { navigation: { postMessage } },
  };
  return postMessage;
}

function clearWebkit(): void {
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  delete (window as any).webkit;
}

function clearBridge(): void {
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  delete (window as any).__bristlenose;
}

const STUB_DEPS = {
  getActiveTab: () => "project" as string,
  getFocusedQuoteId: () => null as string | null,
  getSelectedIds: () => [] as string[],
  getIsEditing: () => false,
  getHasPlayer: () => false,
  getPlayerPlaying: () => false,
};

afterEach(() => {
  clearEmbedded();
  clearWebkit();
  clearBridge();
});

// ---------------------------------------------------------------------------
// postNativeMessage variants
// ---------------------------------------------------------------------------

describe("postRouteChange", () => {
  it("posts route-change message to webkit handler", () => {
    const post = installMockWebkit();
    postRouteChange("/report/quotes/");
    expect(post).toHaveBeenCalledWith({ type: "route-change", url: "/report/quotes/" });
  });

  it("no-ops gracefully when webkit is absent", () => {
    expect(() => postRouteChange("/report/")).not.toThrow();
  });
});

describe("postOpenProblemReport", () => {
  it("asks for this window's feedback sheet as a problem report, cut at the shell's limit", () => {
    // The same number as FeedbackSheetMode.problemMessageLimit in Swift.
    expect(PROBLEM_REPORT_MESSAGE_LIMIT).toBe(1200);
    const post = installMockWebkit();
    postOpenProblemReport("x".repeat(5_000));
    const [msg] = post.mock.calls[0] as [
      { type: string; action: string; data: { kind: string; message: string } },
    ];
    expect(msg.type).toBe("project-action");
    expect(msg.action).toBe("open-feedback");
    expect(msg.data.kind).toBe("problem");
    expect(msg.data.message).toHaveLength(PROBLEM_REPORT_MESSAGE_LIMIT);
  });
});

describe("postReportError", () => {
  it("posts report-error with the route, the message and the frames", () => {
    const post = installMockWebkit();
    postReportError("/report/quotes/", "TypeError: x", ["at a (b.js:1:2)"]);
    expect(post).toHaveBeenCalledWith({
      type: "report-error",
      route: "/report/quotes/",
      message: "TypeError: x",
      frames: ["at a (b.js:1:2)"],
    });
  });

  it("bounds the payload to the limits the shell keeps", () => {
    // The same three numbers as ReportCrash.swift — see the constants' doc.
    expect(REPORT_ERROR_MESSAGE_LIMIT).toBe(500);
    expect(REPORT_ERROR_FRAME_LIMIT).toBe(8);
    expect(REPORT_ERROR_FRAME_LENGTH).toBe(300);
    const post = installMockWebkit();
    const long = "x".repeat(5_000);
    postReportError(long, long, Array.from({ length: 50 }, () => long));
    const [msg] = post.mock.calls[0] as [{ route: string; message: string; frames: string[] }];
    expect(msg.route).toHaveLength(REPORT_ERROR_MESSAGE_LIMIT);
    expect(msg.message).toHaveLength(REPORT_ERROR_MESSAGE_LIMIT);
    expect(msg.frames).toHaveLength(REPORT_ERROR_FRAME_LIMIT);
    for (const f of msg.frames) expect(f).toHaveLength(REPORT_ERROR_FRAME_LENGTH);
  });

  it("no-ops gracefully when webkit is absent", () => {
    expect(() => postReportError("/report/", "Error: x", [])).not.toThrow();
  });
});

describe("postReady", () => {
  it("posts ready message", () => {
    const post = installMockWebkit();
    postReady();
    expect(post).toHaveBeenCalledWith({ type: "ready" });
  });
});

describe("postEditingStarted / postEditingEnded", () => {
  it("posts editing-started with element name", () => {
    const post = installMockWebkit();
    postEditingStarted("INPUT");
    expect(post).toHaveBeenCalledWith({ type: "editing-started", element: "INPUT" });
  });

  it("posts editing-ended", () => {
    const post = installMockWebkit();
    postEditingEnded();
    expect(post).toHaveBeenCalledWith({ type: "editing-ended" });
  });
});

describe("postProjectAction", () => {
  it("posts project-action with action and optional data", () => {
    const post = installMockWebkit();
    postProjectAction("open-settings", { key: "value" });
    expect(post).toHaveBeenCalledWith({
      type: "project-action",
      action: "open-settings",
      data: { key: "value" },
    });
  });

  it("posts project-action without data", () => {
    const post = installMockWebkit();
    postProjectAction("re-analyse");
    expect(post).toHaveBeenCalledWith({
      type: "project-action",
      action: "re-analyse",
      data: undefined,
    });
  });
});

// ---------------------------------------------------------------------------
// installBridge
// ---------------------------------------------------------------------------

describe("installBridge", () => {
  it("does nothing when not embedded", () => {
    installBridge(STUB_DEPS);
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    expect((window as any).__bristlenose).toBeUndefined();
  });

  it("installs namespace when embedded", () => {
    setEmbedded(true);
    installBridge(STUB_DEPS);
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    const ns = (window as any).__bristlenose;
    expect(ns).toBeDefined();
    expect(typeof ns.menuAction).toBe("function");
    expect(typeof ns.getState).toBe("function");
  });

  it("setColorPalette applies + persists a valid palette and ignores a bogus one", () => {
    setEmbedded(true);
    document.documentElement.removeAttribute("data-color-theme");
    localStorage.clear();
    installBridge(STUB_DEPS);
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    const ns = (window as any).__bristlenose;
    ns.setColorPalette("edo");
    expect(document.documentElement.getAttribute("data-color-theme")).toBe("edo");
    expect(localStorage.getItem("bristlenose-palette")).toBe('"edo"');
    // A bogus palette is a no-op — the last valid attribute stands.
    ns.setColorPalette("neon");
    expect(document.documentElement.getAttribute("data-color-theme")).toBe("edo");
  });

  it("projectRenamed sets the name the report shows, and ignores a non-name", () => {
    setEmbedded(true);
    resetProjectNameStore();
    installBridge(STUB_DEPS);
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    const ns = (window as any).__bristlenose;
    ns.projectRenamed("Opholdsstue renamed");
    expect(getProjectName()).toBe("Opholdsstue renamed");
    ns.projectRenamed("   ");
    ns.projectRenamed(42);
    expect(getProjectName()).toBe("Opholdsstue renamed");
  });

  it("getState returns live values from deps", () => {
    setEmbedded(true);
    let tab = "project";
    installBridge({
      ...STUB_DEPS,
      getActiveTab: () => tab,
    });
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    const ns = (window as any).__bristlenose;
    expect(ns.getState().activeTab).toBe("project");
    tab = "quotes";
    expect(ns.getState().activeTab).toBe("quotes");
  });

  it("getState includes stubbed fields", () => {
    setEmbedded(true);
    installBridge(STUB_DEPS);
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    const state = (window as any).__bristlenose.getState();
    expect(state.canUndo).toBe(false);
    expect(state.canRedo).toBe(false);
    expect(state.hasPlayer).toBe(false);
    expect(state.playerPlaying).toBe(false);
  });

  it("getState reads live player state from deps", () => {
    setEmbedded(true);
    let hasPlayer = false;
    let playing = false;
    installBridge({
      ...STUB_DEPS,
      getHasPlayer: () => hasPlayer,
      getPlayerPlaying: () => playing,
    });
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    const ns = (window as any).__bristlenose;
    expect(ns.getState().hasPlayer).toBe(false);
    expect(ns.getState().playerPlaying).toBe(false);
    hasPlayer = true;
    playing = true;
    expect(ns.getState().hasPlayer).toBe(true);
    expect(ns.getState().playerPlaying).toBe(true);
  });

  it("menuAction dispatches CustomEvent on window", () => {
    setEmbedded(true);
    installBridge(STUB_DEPS);
    const handler = vi.fn();
    window.addEventListener("bn:menu-action", handler);
    try {
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      (window as any).__bristlenose.menuAction("star", { quoteId: "q-1" });
      expect(handler).toHaveBeenCalledTimes(1);
      const detail = (handler.mock.calls[0][0] as CustomEvent).detail;
      expect(detail.action).toBe("star");
      expect(detail.payload).toEqual({ quoteId: "q-1" });
    } finally {
      window.removeEventListener("bn:menu-action", handler);
    }
  });

  it("menuAction works without payload", () => {
    setEmbedded(true);
    installBridge(STUB_DEPS);
    const handler = vi.fn();
    window.addEventListener("bn:menu-action", handler);
    try {
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      (window as any).__bristlenose.menuAction("toggle-help");
      expect(handler).toHaveBeenCalledTimes(1);
      const detail = (handler.mock.calls[0][0] as CustomEvent).detail;
      expect(detail.action).toBe("toggle-help");
      expect(detail.payload).toBeUndefined();
    } finally {
      window.removeEventListener("bn:menu-action", handler);
    }
  });
});

// ---------------------------------------------------------------------------
// postPlayerState
// ---------------------------------------------------------------------------

describe("postTimelineState", () => {
  it("posts the transcript's sticky-slot state for the View menu", () => {
    const post = installMockWebkit();
    postTimelineState(true, false, 3, 5);
    expect(post).toHaveBeenCalledWith({ type: "timeline-state", available: true, on: false, lanes: 3, most: 5 });
  });
});

describe("postQuoteEditsState", () => {
  it("posts whether a transcript is on screen and whether quote edits are shown", () => {
    const post = installMockWebkit();
    postQuoteEditsState(true, false);
    expect(post).toHaveBeenCalledWith({ type: "quote-edits-state", available: true, on: false });
  });
});

describe("postDisplayPrefs", () => {
  it("posts the three Display preferences for the native popover to mirror", () => {
    const post = installMockWebkit();
    postDisplayPrefs({ layout: "single", density: 0.25, breaks: "on" });
    expect(post).toHaveBeenCalledWith({
      type: "display-prefs",
      layout: "single",
      density: 0.25,
      breaks: "on",
    });
  });
});

describe("postPlayerState", () => {
  it("posts player-state message with hasPlayer and playing", () => {
    const post = installMockWebkit();
    postPlayerState(true, false);
    expect(post).toHaveBeenCalledWith({
      type: "player-state",
      hasPlayer: true,
      playing: false,
    });
  });

  it("posts playing=true when player is playing", () => {
    const post = installMockWebkit();
    postPlayerState(true, true);
    expect(post).toHaveBeenCalledWith({
      type: "player-state",
      hasPlayer: true,
      playing: true,
    });
  });

  it("no-ops gracefully when webkit is absent", () => {
    expect(() => postPlayerState(false, false)).not.toThrow();
  });
});

describe("postFocusChange", () => {
  it("posts focus-change with the focused quote id", () => {
    const post = installMockWebkit();
    postFocusChange("q-7");
    expect(post).toHaveBeenCalledWith({ type: "focus-change", quoteId: "q-7" });
  });

  it("posts null when focus is cleared (so native re-dims focus-gated items)", () => {
    const post = installMockWebkit();
    postFocusChange(null);
    expect(post).toHaveBeenCalledWith({ type: "focus-change", quoteId: null });
  });

  it("no-ops gracefully when webkit is absent (browser/serve mode)", () => {
    expect(() => postFocusChange("q-1")).not.toThrow();
  });
});

describe("postStoreMiroToken", () => {
  it("posts store-miro-token message with the token", () => {
    const post = installMockWebkit();
    postStoreMiroToken("miro-tok-abc");
    expect(post).toHaveBeenCalledWith({
      type: "store-miro-token",
      token: "miro-tok-abc",
    });
  });

  it("no-ops gracefully when webkit is absent (browser/serve mode)", () => {
    expect(() => postStoreMiroToken("miro-tok-abc")).not.toThrow();
  });
});
