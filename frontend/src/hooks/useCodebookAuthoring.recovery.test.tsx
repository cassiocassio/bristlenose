import { act, cleanup, fireEvent, render, renderHook, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi, type Mock } from "vitest";
vi.hoisted(() => {
  (window as unknown as Record<string, unknown>).__BRISTLENOSE_REPORT_GENERATION__ = "e44127a3-604e-41ec-a6c5-22cebb3c67f9";
});
import { CodebookGroupColumn } from "../components/CodebookAuthoring";
import { resetCodebookFocus, sendCodebookCommand } from "../contexts/CodebookFocusStore";
import { groupDraftField, tagNameDraftField } from "../utils/codebookRecovery";
import { captureFieldCommit, captureReportDraft, installReportDraftCapture } from "../utils/reportDrafts";
import type { CodebookGroupResponse } from "../utils/types";
import { useCodebookAuthoring } from "./useCodebookAuthoring";

type Draft = { field: string; revision: string; text: string; original: string };
let group: CodebookGroupResponse;
let active: Map<string, Draft>;
let versions: Map<string, string>;
let writes: { path: string; body: unknown }[];
let mode: "ok" | "invalid" | "journal409" | "name409" | "stalled";
let stop: () => void;
let serial = 300;
let changed: Mock<() => void>;
let beganBody: (() => void) | undefined;
const response = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });

beforeEach(() => {
  group = { id: ++serial, name: "Research", subtitle: "Before subtitle", colour_set: "ux", order: 0,
    tags: [{ id: ++serial, name: "Before tag", count: 0, colour_index: 0 }], total_quotes: 0,
    is_default: false, framework_id: null };
  active = new Map(); versions = new Map(); writes = []; mode = "ok"; changed = vi.fn<() => void>(); beganBody = undefined;
  stop = installReportDraftCapture(vi.fn());
  vi.stubGlobal("fetch", vi.fn(async (url: unknown, init: RequestInit = {}) => {
    if (String(url) === "/api/workspace/drafts") {
      if (mode === "journal409") return response({}, 409);
      const body = JSON.parse(init.body as string);
      if (init.method === "PUT") {
        const draft = body.draft as Draft;
        const prior = active.get(draft.field);
        if (prior?.revision === draft.revision) return response({ revision: draft.revision });
        if (!prior && versions.get(draft.field) === draft.revision) return response({}, 409);
        if ((versions.get(draft.field) ?? null) !== body.expected_revision) return response({}, 409);
        active.set(draft.field, draft); versions.set(draft.field, draft.revision);
        return response({ revision: draft.revision });
      }
      const removed = active.get(body.field)?.revision === body.revision;
      if (removed) active.delete(body.field);
      return response({ removed });
    }
    if (init.method === "POST" && String(url).endsWith("/codebook/tags")) {
      expect(active.size).toBeGreaterThanOrEqual(2);
      const body = JSON.parse(init.body as string);
      writes.push({ path: String(url), body });
      if (mode === "invalid") return response({ status: "ok" });
      if (mode === "name409") return response({ detail: "Tag name already exists" }, 409);
      if (mode === "stalled") return { ok: true, json: () => {
        beganBody?.(); return new Promise((_resolve, reject) => {
          init.signal?.addEventListener("abort", () => reject(new DOMException("Timed out", "AbortError")), { once: true });
        });
      } } as Response;
      return response({ id: ++serial, name: body.name.trim(), count: 0, colour_index: 0 });
    }
    if (init.method === "PATCH") {
      expect(active.size).toBeGreaterThanOrEqual(2);
      expect(new Headers(init.headers).get("X-Bristlenose-Report-Generation")).toBeTruthy();
      writes.push({ path: String(url), body: JSON.parse(init.body as string) });
      if (mode === "invalid") return response({});
      if (mode === "name409") return response({ detail: "Tag name already exists" }, 409);
      if (mode === "stalled") return { ok: true, json: () => {
        beganBody?.(); return new Promise((_resolve, reject) => {
          init.signal?.addEventListener("abort", () => reject(new DOMException("Timed out", "AbortError")), { once: true });
        });
      } } as Response;
      return response({ status: "ok" });
    }
    return response({}, 404);
  }));
});
afterEach(() => { cleanup(); stop(); resetCodebookFocus(); vi.unstubAllGlobals(); vi.restoreAllMocks(); vi.useRealTimers(); });

function Harness() {
  const authoring = useCodebookAuthoring({ groups: [group], onChanged: changed });
  return <><CodebookGroupColumn group={group} allTagNames={group.tags.map((tag) => tag.name)} {...authoring.groupProps} />
    <output data-testid="clash">{authoring.nameClash ?? ""}</output></>;
}
function editorFor(field: string): HTMLElement {
  const editor = document.querySelector<HTMLElement>(`[data-edit-key="${field}"][contenteditable="true"]`);
  if (!editor) throw new Error(`No active editor for ${field}`);
  return editor;
}
async function type(field: string, text: string) {
  const editor = editorFor(field); editor.textContent = text; fireEvent.input(editor);
  await waitFor(() => expect(active.get(field)?.text).toBe(text));
  return editor;
}

it.each(["name", "subtitle", "tag"] as const)("protects actual codebook %s input through acknowledgement", async (kind) => {
  render(<Harness />);
  const tag = group.tags[0];
  const field = kind === "tag" ? tagNameDraftField(tag.id) : groupDraftField(group.id, kind);
  if (kind === "subtitle") fireEvent.click(screen.getByText("Before subtitle"));
  else act(() => sendCodebookCommand(kind === "tag" ? { kind: "renameTag", tagId: tag.id } : { kind: "renameGroup", groupId: group.id }));
  const editor = await type(field, "New value");
  fireEvent.keyDown(editor, { key: "Enter" });
  await waitFor(() => expect(changed).toHaveBeenCalledOnce());
  expect(writes).toEqual([{ path: `/api/projects/1/codebook/${kind === "tag" ? `tags/${tag.id}` : `groups/${group.id}`}`,
    body: kind === "subtitle" ? { subtitle: "New value" } : { name: "New value" } }]);
  await waitFor(() => expect(active.size).toBe(0));
});

it("captures empty subtitle rather than its translated placeholder", async () => {
  group.subtitle = ""; render(<Harness />);
  const field = groupDraftField(group.id, "subtitle");
  const placeholder = document.querySelector<HTMLElement>(".group-subtitle.placeholder");
  expect(placeholder).not.toBeNull(); fireEvent.click(placeholder!);
  const editor = await type(field, "New subtitle");
  expect(active.get(field)?.original).toBe("");
  fireEvent.keyDown(editor, { key: "Escape" });
  await waitFor(() => expect(active.size).toBe(0));
  expect(writes).toEqual([]);
});

it("retains text after invalid200 acknowledgement and does not announce a change", async () => {
  const logged = vi.spyOn(console, "error").mockImplementation(() => undefined);
  render(<Harness />);
  act(() => sendCodebookCommand({ kind: "renameTag", tagId: group.tags[0].id }));
  const editor = await type(tagNameDraftField(group.tags[0].id), "New tag"); mode = "invalid";
  fireEvent.keyDown(editor, { key: "Enter" });
  await waitFor(() => expect(logged).toHaveBeenCalledWith("Codebook edit failed:", expect.any(Error)));
  expect(writes).toHaveLength(1);
  expect(active.size).toBe(2);
  expect(changed).not.toHaveBeenCalled();
  expect(screen.getByTestId("clash").textContent).toBe("");
});

it("does not mistake recovery409 for a duplicate code name", async () => {
  render(<Harness />);
  act(() => sendCodebookCommand({ kind: "renameTag", tagId: group.tags[0].id }));
  const editor = await type(tagNameDraftField(group.tags[0].id), "New tag"); mode = "journal409";
  fireEvent.keyDown(editor, { key: "Enter" });
  await waitFor(() => expect(changed).toHaveBeenCalledOnce());
  expect(writes).toEqual([]);
  expect(screen.getByTestId("clash").textContent).toBe("");
  expect(active.size).toBe(1);
});

it("keeps the existing duplicate-name treatment for an actual API409", async () => {
  render(<Harness />);
  act(() => sendCodebookCommand({ kind: "renameTag", tagId: group.tags[0].id }));
  const editor = await type(tagNameDraftField(group.tags[0].id), "Taken tag"); mode = "name409";
  fireEvent.keyDown(editor, { key: "Enter" });
  await waitFor(() => expect(screen.getByTestId("clash").textContent).toBe("Taken tag"));
  expect(active.size).toBe(2);
  expect(changed).toHaveBeenCalledOnce();
});

it("bounds a stalled enrolled PATCH body while retaining its recovery", async () => {
  vi.useFakeTimers();
  const field = tagNameDraftField(group.tags[0].id);
  await captureReportDraft(field, "Before tag", "New tag");
  const { result } = renderHook(() => useCodebookAuthoring({ groups: [group], onChanged: changed }));
  const began = new Promise<void>((resolve) => { beganBody = resolve; });
  mode = "stalled";
  act(() => result.current.groupProps.onRenameTag(group.tags[0], "New tag", "commit"));
  await began;
  await act(async () => { await vi.advanceTimersByTimeAsync(10000); });
  expect(active.size).toBe(2);
  expect(writes).toHaveLength(1);
  expect(changed).not.toHaveBeenCalled();
});


it.each([["", "Enter"], ["   ", "Enter"], ["", "blur"], ["   ", "blur"]] as const)(
  "discards rejected empty tag text %j on %s without a report mutation", async (text, finish) => {
    render(<Harness />);
    const field = tagNameDraftField(group.tags[0].id);
    act(() => sendCodebookCommand({ kind: "renameTag", tagId: group.tags[0].id }));
    const editor = await type(field, text);
    if (finish === "blur") fireEvent.blur(editor);
    else fireEvent.keyDown(editor, { key: "Enter" });
    await waitFor(() => expect(active.has(field)).toBe(false));
    expect(writes).toEqual([]);
    expect(changed).not.toHaveBeenCalled();
    expect(screen.getByText("Before tag")).toBeTruthy();
  },
);


it("protects a real new-code input until the returned code identity is validated", async () => {
  render(<Harness />);
  fireEvent.click(document.querySelector<HTMLElement>('.tag-add-row[role="button"]')!);
  const input = document.querySelector<HTMLInputElement>(".tag-input")!;
  const field = input.dataset.editKey!;
  fireEvent.change(input, { target: { value: "New research code" } });
  await waitFor(() => expect(active.get(field)?.text).toBe("New research code"));
  expect(active.get(field)?.original).toBe("");
  fireEvent.keyDown(input, { key: "Enter" });
  await waitFor(() => expect(changed).toHaveBeenCalledOnce());
  await waitFor(() => expect(active.size).toBe(0));
  expect(writes).toEqual([{ path: "/api/projects/1/codebook/tags", body: { name: "New research code", group_id: group.id } }]);
});

it("retains new-code text when200 body does not identify the created code", async () => {
  const logged = vi.spyOn(console, "error").mockImplementation(() => undefined);
  render(<Harness />);
  fireEvent.click(document.querySelector<HTMLElement>('.tag-add-row[role="button"]')!);
  const input = document.querySelector<HTMLInputElement>(".tag-input")!;
  const field = input.dataset.editKey!;
  fireEvent.change(input, { target: { value: "Unconfirmed code" } });
  await waitFor(() => expect(active.get(field)?.text).toBe("Unconfirmed code"));
  mode = "invalid"; fireEvent.keyDown(input, { key: "Enter" });
  await waitFor(() => expect(logged).toHaveBeenCalledWith("Codebook edit failed:", expect.any(Error)));
  expect(active.size).toBe(2);
  expect(changed).not.toHaveBeenCalled();
});

it("keeps rapid new-code A distinct from cancelling the reopened empty input", async () => {
  render(<Harness />);
  fireEvent.click(document.querySelector<HTMLElement>('.tag-add-row[role="button"]')!);
  const input = document.querySelector<HTMLInputElement>(".tag-input")!;
  const field = input.dataset.editKey!;
  fireEvent.change(input, { target: { value: "Rapid code" } });
  await waitFor(() => expect(active.get(field)?.text).toBe("Rapid code"));
  mode = "invalid"; fireEvent.keyDown(input, { key: "Tab" });
  await waitFor(() => expect(writes).toHaveLength(1));
  const next = document.querySelector<HTMLInputElement>(".tag-input")!;
  expect(next.dataset.editKey).not.toBe(field);
  fireEvent.keyDown(next, { key: "Escape" });
  await waitFor(() => expect(document.querySelector(".tag-input")).toBeNull());
  expect(active.get(field)?.text).toBe("Rapid code");
});


it("bounds a stalled new-code POST body without losing submitted text", async () => {
  vi.useFakeTimers();
  const field = `codebook:group:${group.id}:tag-input:timeout`;
  const commit = captureFieldCommit(field, "", "Waiting code")!;
  const { result } = renderHook(() => useCodebookAuthoring({ groups: [group], onChanged: changed }));
  const began = new Promise<void>((resolve) => { beganBody = resolve; });
  mode = "stalled";
  act(() => result.current.groupProps.onCreateTag("Waiting code", group.id, commit));
  await began;
  await act(async () => { await vi.advanceTimersByTimeAsync(10000); });
  expect(writes[0].body).toEqual({ name: "Waiting code", group_id: group.id });
  expect(active.get(field)?.text).toBe("Waiting code");
  expect(active.size).toBe(2);
  expect(writes).toHaveLength(1);
  expect(changed).not.toHaveBeenCalled();
});
