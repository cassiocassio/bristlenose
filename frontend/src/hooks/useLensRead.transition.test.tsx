import { act, cleanup, renderHook } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
vi.hoisted(() => {
  const context = window as unknown as Record<string, unknown>;
  context.__BRISTLENOSE_REPORT_GENERATION__ = "e44127a3-604e-41ec-a6c5-22cebb3c67f9";
  context.__BRISTLENOSE_REPORT_VIEW__ = { epoch: 0, checkpoint: null };
});
import { useLensRead } from "./useLensRead";
import { stopReportRequests } from "../utils/reportTransport";
afterEach(cleanup);

it("keeps the drawn lens when already-resolved data or failure would apply after stop", async () => {
  const read = vi.fn<() => Promise<string>>().mockResolvedValueOnce("Known view")
    .mockResolvedValueOnce("Resolved before stop")
    .mockRejectedValueOnce(new Error("Failure queued before stop"));
  const apply = vi.fn(); const onError = vi.fn();
  const { result } = renderHook(() => useLensRead({ read, apply, onError, refreshKey: 0, key: "study", label: "test" }));
  await vi.waitFor(() => expect(apply).toHaveBeenCalledWith("Known view", "first"));
  act(() => {
    result.current.reload(); // Promise already fulfilled, callback queued.
    result.current.reload(); // Rejection handler also queued.
    stopReportRequests();
  });
  await act(async () => undefined);
  expect(apply.mock.calls).toEqual([["Known view", "first"]]);
  expect(onError).not.toHaveBeenCalled();
  act(() => result.current.reload());
  expect(read).toHaveBeenCalledTimes(3); // No retry/new dispatch after stop.
});
