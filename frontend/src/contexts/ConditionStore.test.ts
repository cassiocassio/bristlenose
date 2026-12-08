/**
 * ConditionStore — the refresh key and lens readiness during a run
 * (docs/design-progressive-lenses.md §3.2, Phase 0 steps 2–3).
 */

import { describe, it, expect, beforeEach, afterEach, vi } from "vitest";
import { act, renderHook } from "@testing-library/react";
import {
  ALL_LENSES,
  announceNotebookWrite,
  resetConditionStore,
  startConditionPolling,
  useLenses,
} from "./ConditionStore";
import { resetLastRunStore, useLastRun } from "./LastRunStore";
import { toast } from "../utils/toast";

vi.mock("../utils/api", () => ({ authHeaders: () => ({}) }));
vi.mock("../utils/announce", () => ({ announce: vi.fn() }));
vi.mock("../utils/toast", () => ({ toast: vi.fn() }));
vi.mock("../i18n", () => ({ default: { t: (k: string) => k } }));

const posted: unknown[] = [];
vi.mock("../shims/bridge", () => ({
  postLensAvailability: (lenses: unknown) => posted.push(lenses),
}));

function respond(body: unknown, status = 200) {
  return { status, ok: status >= 200 && status < 300, json: async () => body };
}

let fetchMock: ReturnType<typeof vi.fn>;

async function tick(ms = 3000) {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms);
  });
}

beforeEach(() => {
  vi.useFakeTimers();
  resetConditionStore();
  resetLastRunStore();
  posted.length = 0;
  fetchMock = vi.fn();
  globalThis.fetch = fetchMock as unknown as typeof globalThis.fetch;
});

afterEach(() => {
  resetConditionStore();
  vi.useRealTimers();
});

describe("ConditionStore — refresh key", () => {
  it("records the first version without refetching", async () => {
    fetchMock.mockResolvedValue(respond({ data_version: 4, lenses: ALL_LENSES }));
    const { result } = renderHook(() => useLastRun());
    startConditionPolling("1");
    await tick(0);
    expect(result.current.refreshKey).toBe(0);
  });

  it("bumps the refresh key when the version moves, once per move", async () => {
    fetchMock
      .mockResolvedValueOnce(respond({ data_version: 1, lenses: ALL_LENSES }))
      .mockResolvedValueOnce(respond({ data_version: 2, lenses: ALL_LENSES }))
      .mockResolvedValueOnce(respond({ data_version: 2, lenses: ALL_LENSES }));
    const { result } = renderHook(() => useLastRun());
    startConditionPolling("1");
    await tick(0);
    await tick();
    expect(result.current.refreshKey).toBe(1);
    await tick();
    expect(result.current.refreshKey).toBe(1);
  });

  it("is silent on 401 and keeps its state", async () => {
    fetchMock.mockResolvedValue(respond(null, 401));
    const { result } = renderHook(() => useLenses());
    startConditionPolling("1");
    await tick(0);
    expect(result.current).toEqual(ALL_LENSES);
    expect(posted).toEqual([]);
    // A page left open across a serve restart: its next write says to reload, the poll says nothing (R87).
    expect(vi.mocked(toast)).not.toHaveBeenCalled();
  });
});

describe("ConditionStore — lens readiness", () => {
  it("posts the lenses to the host on the first poll and on each change only", async () => {
    const sessionsOnly = { ...ALL_LENSES, project: false, quotes: false, codebook: false, signals: false, discussion: false };
    const withQuotes = { ...sessionsOnly, quotes: true };
    fetchMock
      .mockResolvedValueOnce(respond({ data_version: 0, lenses: sessionsOnly }))
      .mockResolvedValueOnce(respond({ data_version: 0, lenses: sessionsOnly }))
      .mockResolvedValueOnce(respond({ data_version: 1, lenses: withQuotes }));
    const { result } = renderHook(() => useLenses());
    startConditionPolling("1");
    await tick(0);
    expect(result.current.quotes).toBe(false);
    await tick();
    expect(posted).toHaveLength(1);
    await tick();
    expect(result.current.quotes).toBe(true);
    expect(posted).toEqual([sessionsOnly, withQuotes]);
  });

  it("treats a lens the server does not name as available", async () => {
    fetchMock.mockResolvedValue(respond({ data_version: 0, lenses: { quotes: false } }));
    const { result } = renderHook(() => useLenses());
    startConditionPolling("1");
    await tick(0);
    expect(result.current).toEqual({ ...ALL_LENSES, quotes: false });
  });
});

describe("ConditionStore — another page wrote to the notebook", () => {
  // Real timers: the poll's next tick is 3 s away, so a check inside a second
  // can only have come from the message or the focus.
  beforeEach(() => vi.useRealTimers());

  async function started(): Promise<void> {
    fetchMock.mockResolvedValue(respond({ data_version: 1, lenses: ALL_LENSES, notebook_revision: 3 }));
    startConditionPolling("7");
    await vi.waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(1));
  }

  it("checks at once when another page of the project announces a write", async () => {
    await started();
    const other = new BroadcastChannel("bn-condition:7");
    other.postMessage("notebook");
    await vi.waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(2), { timeout: 1000 });
    other.close();
  });

  it("hears only its own project", async () => {
    await started();
    const other = new BroadcastChannel("bn-condition:8");
    other.postMessage("notebook");
    await new Promise((r) => setTimeout(r, 200));
    expect(fetchMock).toHaveBeenCalledTimes(1);
    other.close();
  });

  it("tells the project's other pages when it writes", async () => {
    await started();
    const heard: unknown[] = [];
    const other = new BroadcastChannel("bn-condition:7");
    other.onmessage = (e) => heard.push(e.data);
    announceNotebookWrite();
    await vi.waitFor(() => expect(heard).toEqual(["notebook"]), { timeout: 1000 });
    other.close();
  });

  it("checks once more when a write is announced while a check is in flight", async () => {
    await started();
    let answer!: () => void;
    fetchMock.mockImplementationOnce(
      () => new Promise((r) => (answer = () => r(respond({ data_version: 1, lenses: ALL_LENSES, notebook_revision: 3 })))),
    );
    window.dispatchEvent(new Event("focus")); // a check now, held open
    await vi.waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(2));
    const other = new BroadcastChannel("bn-condition:7");
    other.postMessage("notebook"); // lands while it is in flight
    await new Promise((r) => setTimeout(r, 100));
    expect(fetchMock).toHaveBeenCalledTimes(2);
    answer();
    await vi.waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(3), { timeout: 1000 });
    other.close();
  });

  it("checks at once when its window comes forward", async () => {
    await started();
    window.dispatchEvent(new Event("focus"));
    await vi.waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(2), { timeout: 1000 });
  });
});
