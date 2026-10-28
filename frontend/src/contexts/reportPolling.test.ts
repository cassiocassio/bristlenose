import { renderHook } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

const globals = window as unknown as Record<string, unknown>;
const actor = "e44127a3-604e-41ec-a6c5-22cebb3c67f9";
vi.mock("../utils/api", () => ({ authHeaders: () => ({}) }));
vi.mock("../utils/announce", () => ({ announce: vi.fn() }));
vi.mock("../i18n", () => ({ default: { t: (key: string) => key } }));
const posted = vi.hoisted(() => vi.fn());
vi.mock("../shims/bridge", () => ({ postLensAvailability: posted }));

beforeEach(() => {
  vi.resetModules();
  vi.useFakeTimers();
  posted.mockClear();
  globals.__BRISTLENOSE_REPORT_GENERATION__ = actor;
  globals.__BRISTLENOSE_REPORT_VIEW__ = { epoch: 0, checkpoint: null };
  Object.defineProperty(document, "visibilityState", { configurable: true, get: () => "visible" });
  vi.stubGlobal("fetch", vi.fn());
});
afterEach(async () => {
  (await import("./ConditionStore")).stopConditionPolling();
  (await import("./LastRunStore")).stopLastRunPolling();
  delete globals.__BRISTLENOSE_REPORT_GENERATION__;
  delete globals.__BRISTLENOSE_REPORT_VIEW__;
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

it.each(["condition", "last-run"])("does not adopt a %s body parsed after stopping or resume its timer", async (route) => {
  const condition = await import("./ConditionStore");
  const runs = await import("./LastRunStore");
  const { stopReportRequests } = await import("../utils/reportTransport");
  let release!: (value: unknown) => void;
  const json = vi.fn(() => new Promise((resolve) => { release = resolve; }));
  vi.mocked(fetch).mockResolvedValue({ ok: true, status: 200,
    headers: new Headers({ "X-Bristlenose-View-Epoch": "0" }), json,
  } as unknown as Response);
  if (route === "condition") condition.startConditionPolling("1");
  else runs.startLastRunPolling("1");
  await vi.advanceTimersByTimeAsync(0);
  expect(json).toHaveBeenCalledOnce();
  stopReportRequests();
  release(route === "condition"
    ? { data_version: 99, lenses: { project: false } }
    : { run_id: "late", outcome: "completed", completed_at: "now" });
  await vi.advanceTimersByTimeAsync(0);
  expect(posted).not.toHaveBeenCalled();
  expect(renderHook(() => condition.useLenses()).result.current).toEqual(condition.ALL_LENSES);
  expect(renderHook(() => runs.useLastRun()).result.current).toEqual({ lastRun: null, refreshKey: 0 });
  // Neither polling nor visibility/project changes may dispatch after stop.
  document.dispatchEvent(new Event("visibilitychange"));
  condition.startConditionPolling("2"); runs.startLastRunPolling("2");
  await vi.advanceTimersByTimeAsync(9000);
  expect(fetch).toHaveBeenCalledOnce();
  expect(vi.getTimerCount()).toBe(0);
});

it.each(["condition", "last-run"])("rejects a %s response labelled as another view", async (route) => {
  const condition = await import("./ConditionStore");
  const runs = await import("./LastRunStore");
  const transport = await import("../utils/reportTransport");
  const json = vi.fn();
  vi.mocked(fetch).mockResolvedValue({ ok: true, status: 200,
    headers: new Headers({ "X-Bristlenose-View-Epoch": "1" }), json,
  } as unknown as Response);
  if (route === "condition") condition.startConditionPolling("1");
  else runs.startLastRunPolling("1");
  await vi.advanceTimersByTimeAsync(9000);
  expect(transport.reportRequestsStopped()).toBe(true);
  expect(json).not.toHaveBeenCalled();
  expect(fetch).toHaveBeenCalledOnce();
  expect(vi.getTimerCount()).toBe(0);
});
