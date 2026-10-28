import { act, cleanup, renderHook } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
vi.hoisted(() => {
  (window as unknown as Record<string, unknown>).__BRISTLENOSE_REPORT_GENERATION__ = "e44127a3-604e-41ec-a6c5-22cebb3c67f9";
});
import { useCodebookAuthoring } from "./useCodebookAuthoring";
import { stopReportRequests } from "../utils/reportTransport";
import { captureFieldCommit, captureReportDraft } from "../utils/reportDrafts";
import { tagNameDraftField } from "../utils/codebookRecovery";
import type { CodebookGroupResponse } from "../utils/types";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.restoreAllMocks(); });

it("does not call stopped code creation/rename a duplicate-name conflict", async () => {
  const stored = new Map<string, string>();
  vi.stubGlobal("fetch", vi.fn(async (url: unknown, init?: RequestInit) => {
    expect(url).toBe("/api/workspace/drafts");
    const body = JSON.parse(init!.body as string);
    stored.set(body.draft.field, body.draft.text);
    return new Response(JSON.stringify({ revision: body.draft.revision }));
  }));
  const error = vi.spyOn(console, "error").mockImplementation(() => undefined);
  const group: CodebookGroupResponse = { id: 10, name: "Group", subtitle: "", colour_set: "ux", order: 0,
    tags: [{ id: 20, name: "Before", count: 0, colour_index: 0 }], total_quotes: 0,
    is_default: false, framework_id: null };
  const changed = vi.fn();
  const { result } = renderHook(() => useCodebookAuthoring({ groups: [group], onChanged: changed }));
  const field = tagNameDraftField(20);
  await captureReportDraft(field, "Before", "Renamed");
  const creation = captureFieldCommit("new-code", "", "Created")!;
  stopReportRequests();
  await act(async () => {
    result.current.groupProps.onRenameTag(group.tags[0], "Renamed", "rename-token");
    result.current.groupProps.onCreateTag("Created", group.id, creation);
  });
  await vi.waitFor(() => expect(error).toHaveBeenCalledTimes(2));
  expect(result.current.nameClash).toBeNull();
  expect(changed).toHaveBeenCalledTimes(2); // Existing failure path requests an authoritative refresh.
  expect(stored.get(field)).toBe("Renamed");
  expect(stored.get("new-code")).toBe("Created");
  expect(stored.size).toBe(4); // Each raw buffer and immutable submitted intent remain.
});
