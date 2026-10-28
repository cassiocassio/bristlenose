import { cleanup, renderHook } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
vi.hoisted(() => {
  const context = window as unknown as Record<string, unknown>;
  context.__BRISTLENOSE_REPORT_GENERATION__ = "e44127a3-604e-41ec-a6c5-22cebb3c67f9";
  context.__BRISTLENOSE_REPORT_VIEW__ = { epoch: "invalid", checkpoint: null };
});
import { useLensRead } from "./useLensRead";
import { apiGet } from "../utils/api";
afterEach(() => { cleanup(); vi.restoreAllMocks(); });

it("reports invalid initial document context through the existing first-read error path", async () => {
  vi.spyOn(console, "error").mockImplementation(() => undefined);
  const read = vi.fn(() => apiGet("/quotes")); const apply = vi.fn(); const onError = vi.fn();
  renderHook(() => useLensRead({ read, apply, onError, refreshKey: 0, key: "study", label: "view" }));
  await vi.waitFor(() => expect(onError).toHaveBeenCalledWith(expect.objectContaining({ status: 409 }), "first"));
  expect(apply).not.toHaveBeenCalled();
});
