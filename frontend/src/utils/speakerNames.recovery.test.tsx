import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
vi.hoisted(() => {
  (window as unknown as Record<string, unknown>).__BRISTLENOSE_REPORT_GENERATION__ = "e44127a3-604e-41ec-a6c5-22cebb3c67f9";
});
import { SpeakerPickerTrigger } from "../components/SpeakerPickerTrigger";
import { SessionsTable } from "../islands/SessionsTable";
import { getUndoState, resetUndoStore, undo } from "../contexts/UndoStore";
import { captureReportDraft, installReportDraftCapture } from "./reportDrafts";
import { resetParagraphScope } from "./paragraphScope";
import { nameSpeaker, resetSpeakerNameQueue, speakerNameDraftField, type SpeakerNameState } from "./speakerNames";

type Draft = { field: string; revision: string; text: string };
let active: Map<string, Draft>;
let versions: Map<string, string>;
let reportWrites: string[];
let mode: "ok" | "invalid" | "recovery-failed" | "partial";
let stop: () => void;
let checkProtectedWrites: boolean;
let count = 0;
const before: SpeakerNameState = { full_name: "Before", short_name: "Before", confirmed: true, person: "person-before" };
const after = { ...before, short_name: "After" };
const people = { p1: { full_name: "Alice Full", short_name: "Alice", role: "" } };
const sessions = { sessions: [{ session_id: "s1", session_number: 1, duration_seconds: 60,
  session_date: "2026-10-28", has_media: false, has_video: false, thumbnail_url: null,
  speakers: [{ speaker_code: "p1", name: "Alice", short_name: "Alice", full_name: "Alice Full", role: "participant" }],
  journey_labels: [], journey: [], sentiment_counts: {}, source_files: [] }],
  moderator_names: [], observer_names: [], source_folder_uri: "" };
const response = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });

beforeEach(() => {
  active = new Map(); versions = new Map(); reportWrites = []; mode = "ok"; checkProtectedWrites = true;
  sessions.sessions[0].session_id = `ui${++count}`;
  stop = installReportDraftCapture(vi.fn());
  vi.stubGlobal("fetch", vi.fn(async (url: unknown, init: RequestInit = {}) => {
    const path = String(url);
    if (path === "/api/workspace/drafts") {
      if (mode === "recovery-failed") return response({}, 503);
      const body = JSON.parse(init.body as string);
      if (init.method === "PUT") {
        const draft = body.draft as Draft;
        const prior = active.get(draft.field);
        if (prior?.revision === draft.revision) return response({ revision: draft.revision });
        if ((versions.get(draft.field) ?? null) !== body.expected_revision) return response({}, 409);
        active.set(draft.field, draft); versions.set(draft.field, draft.revision);
        return response({ revision: draft.revision });
      }
      const removed = active.get(body.field)?.revision === body.revision;
      if (removed) active.delete(body.field);
      return response({ removed });
    }
    if (init.method === "PUT") {
      // Every enrolled report mutation is protected before touching the API.
      if (checkProtectedWrites) expect(active.size).toBeGreaterThanOrEqual(2);
      expect(new Headers(init.headers).get("X-Bristlenose-Report-Generation")).toBeTruthy();
      reportWrites.push(path);
      if (mode === "invalid") return response({ status: "not-an-acknowledgement" });
      if (mode === "partial" && path.includes("/speakers/")) return response({}, 503);
      return response({ status: "ok" });
    }
    if (path.endsWith("/people")) return response(people);
    if (path.endsWith("/sessions")) return response(sessions);
    return response({}, 404);
  }));
});
afterEach(() => { cleanup(); stop(); resetUndoStore(); resetSpeakerNameQueue(); resetParagraphScope(); vi.unstubAllGlobals(); });

async function captured(code = "m1") {
  const sessionId = `test${++count}`;
  const field = speakerNameDraftField(sessionId, code);
  await captureReportDraft(field, "Before", "After");
  return { sessionId, code, field, recovery: { field, text: "After", saveToken: `commit${count}` } };
}

it("acknowledges an enrolled moderator only after protected API success", async () => {
  const args = await captured();
  const saved = vi.fn(); document.addEventListener("bn:report-edit-saved", saved);
  try {
    await nameSpeaker({ ...args, before, after });
    expect(reportWrites).toEqual([`/api/projects/1/sessions/${args.sessionId}/speakers/m1`]);
    expect(active.size).toBe(0);
    expect(getUndoState().canUndo).toBe(true);
    expect((saved.mock.calls[0][0] as CustomEvent).detail).toEqual({ field: args.field, text: "After", saveToken: args.recovery.saveToken });
  } finally { document.removeEventListener("bn:report-edit-saved", saved); }
});

it("retains recovery and refuses Saved when a 200 name acknowledgement is invalid", async () => {
  const args = await captured(); mode = "invalid";
  const saved = vi.fn(); document.addEventListener("bn:report-edit-saved", saved);
  try {
    await expect(nameSpeaker({ ...args, before, after })).rejects.toThrow("acknowledgement invalid");
    expect(active.size).toBe(2);
    expect(saved).not.toHaveBeenCalled();
    expect(getUndoState().canUndo).toBe(false);
  } finally { document.removeEventListener("bn:report-edit-saved", saved); }
});

it("rolls optimistic name state back without an API write if recovery refuses", async () => {
  const args = await captured(); mode = "recovery-failed";
  // Force the current buffer to require another acknowledged revision.
  await expect(captureReportDraft(args.field, "Before", "After latest")).rejects.toThrow();
  const seen: CustomEvent[] = [];
  const changed = (event: Event) => seen.push(event as CustomEvent);
  window.addEventListener("bn:people-changed", changed);
  try {
    await expect(nameSpeaker({ ...args, recovery: { ...args.recovery, text: "After latest" }, before, after })).rejects.toThrow();
    expect(reportWrites).toEqual([]);
    expect(getUndoState().canUndo).toBe(false);
    // Observe the shared rollback event rather than trusting optimistic state.
    expect(seen.some((event) => event.detail.state.short_name === "Before")).toBe(true);
  } finally { window.removeEventListener("bn:people-changed", changed); }
});

it("retains recovery and partial-write undo if participant confirmation refuses", async () => {
  const args = await captured("p1"); mode = "partial";
  const old: SpeakerNameState = { full_name: "Alice Full", short_name: "Alice", confirmed: true };
  await expect(nameSpeaker({ ...args, before: old, after: { ...old, short_name: "After" } })).rejects.toThrow("flag was not");
  expect(reportWrites).toEqual(["/api/projects/1/people", `/api/projects/1/sessions/${args.sessionId}/speakers/p1`]);
  expect(active.size).toBe(2);
  expect(getUndoState().canUndo).toBe(true);
});

it("protects both participant requests before clearing recovery", async () => {
  const args = await captured("p1");
  const old: SpeakerNameState = { full_name: "Alice Full", short_name: "Alice", confirmed: true };
  await nameSpeaker({ ...args, before: old, after: { ...old, short_name: "After" } });
  expect(reportWrites).toHaveLength(2);
  expect(active.size).toBe(0);
});

it("captures and saves a real inline Sessions name with its exact commit token", async () => {
  render(<MemoryRouter><SessionsTable projectId="1" /></MemoryRouter>);
  await screen.findByTestId("bn-name-pencil-p1");
  fireEvent.click(screen.getByTestId("bn-name-pencil-p1"));
  const editor = screen.getByTestId("bn-name-p1");
  expect(editor.dataset.editKey).toBe(speakerNameDraftField(sessions.sessions[0].session_id, "p1"));
  editor.textContent = "Alicia"; fireEvent.input(editor);
  await waitFor(() => expect(active.get(speakerNameDraftField(sessions.sessions[0].session_id, "p1"))?.text).toBe("Alicia"));
  fireEvent.keyDown(editor, { key: "Enter" });
  await waitFor(() => expect(reportWrites).toHaveLength(2));
  await waitFor(() => expect(active.size).toBe(0));
  expect(screen.getByTestId("bn-name-p1").textContent).toBe("Alicia");
  expect([...document.querySelectorAll('[aria-live="assertive"]')].some((node) => node.textContent === "Saved")).toBe(true);
});


it("reserves A recovery before queue wait so cancelling B cannot erase A", async () => {
  const prior = await captured();
  const originalFetch = globalThis.fetch;
  let release!: () => void;
  const gate = new Promise<void>((resolve) => { release = resolve; });
  let started!: () => void;
  const began = new Promise<void>((resolve) => { started = resolve; });
  vi.stubGlobal("fetch", vi.fn(async (url: unknown, init: RequestInit = {}) => {
    if (init.method === "PUT" && String(url).includes(`/sessions/${prior.sessionId}/speakers/`)) {
      started(); await gate;
    }
    return originalFetch(url as RequestInfo, init);
  }));
  const first = nameSpeaker({ ...prior, before, after });
  await began;
  const next = await captured();
  const committedA = nameSpeaker({ ...next, before, after });
  await captureReportDraft(next.field, "Before", "B");
  const drafts = await import("./reportDrafts");
  drafts.discardReportDraft(next.field);
  await waitFor(() => expect(active.has(next.field)).toBe(false));
  expect([...active.values()].some((draft) => draft.field.startsWith(`${next.field}:save:`) && draft.text === "After")).toBe(true);
  release();
  await Promise.all([first, committedA]);
  expect(reportWrites.some((path) => path.includes(`/sessions/${next.sessionId}/speakers/`))).toBe(true);
});

it("times out a stalled acknowledgement body and releases the next speaker write", async () => {
  vi.useFakeTimers();
  try {
    const first = await captured();
    const originalFetch = globalThis.fetch;
    let started!: () => void;
    const began = new Promise<void>((resolve) => { started = resolve; });
    vi.stubGlobal("fetch", vi.fn(async (url: unknown, init: RequestInit = {}) => {
      if (init.method === "PUT" && String(url).includes(`/sessions/${first.sessionId}/speakers/`)) {
        return { ok: true, json: () => { started(); return new Promise((_resolve, reject) => {
          init.signal?.addEventListener("abort", () => reject(new DOMException("Timed out", "AbortError")), { once: true });
        }); } } as Response;
      }
      return originalFetch(url as RequestInfo, init);
    }));
    const blocked = nameSpeaker({ ...first, before, after });
    const rejected = expect(blocked).rejects.toMatchObject({ name: "AbortError" });
    await began;
    const next = await captured();
    const queued = nameSpeaker({ ...next, before, after });
    await vi.advanceTimersByTimeAsync(10000);
    await rejected;
    await queued;
    expect(active.get(first.field)?.text).toBe("After");
    expect([...active.values()].some((draft) => draft.field.startsWith(`${first.field}:save:`))).toBe(true);
    expect(reportWrites.some((path) => path.includes(`/sessions/${next.sessionId}/speakers/`))).toBe(true);
  } finally { vi.useRealTimers(); }
});


it("keeps immediate undo behind its forward write while recovery preflight waits", async () => {
  const args = await captured();
  checkProtectedWrites = false; // Undo has no new typed buffer to protect.
  const originalFetch = globalThis.fetch;
  let release!: () => void;
  const gate = new Promise<void>((resolve) => { release = resolve; });
  let started!: () => void;
  const began = new Promise<void>((resolve) => { started = resolve; });
  const bodies: unknown[] = [];
  vi.stubGlobal("fetch", vi.fn(async (url: unknown, init: RequestInit = {}) => {
    if (init.method === "PUT") {
      const body = JSON.parse(init.body as string);
      if (String(url) === "/api/workspace/drafts" && body.draft.field.startsWith(`${args.field}:save:`)) {
        started(); await gate;
      } else if (String(url).includes("/speakers/")) {
        if (bodies.length === 0) expect(active.size).toBeGreaterThanOrEqual(2);
        bodies.push(body);
      }
    }
    return originalFetch(url as RequestInfo, init);
  }));
  const forward = nameSpeaker({ ...args, before, after });
  await began;
  const undone = undo();
  expect(reportWrites).toEqual([]);
  release();
  await Promise.all([forward, undone]);
  expect(bodies).toEqual([after, before]);
});

it("cancels a real inline Sessions name without sending a report write", async () => {
  render(<MemoryRouter><SessionsTable projectId="1" /></MemoryRouter>);
  await screen.findByTestId("bn-name-pencil-p1");
  fireEvent.click(screen.getByTestId("bn-name-pencil-p1"));
  const editor = screen.getByTestId("bn-name-p1");
  editor.textContent = "Cancelled name"; fireEvent.input(editor);
  await waitFor(() => expect(active.size).toBe(1));
  fireEvent.keyDown(editor, { key: "Escape" });
  await waitFor(() => expect(active.size).toBe(0));
  expect(reportWrites).toEqual([]);
  expect(screen.getByTestId("bn-name-p1").textContent).toBe("Alice");
});


it("observes preflight refusal immediately while a prior name still owns the queue", async () => {
  const prior = await captured();
  const originalFetch = globalThis.fetch;
  let release!: () => void;
  const gate = new Promise<void>((resolve) => { release = resolve; });
  let started!: () => void;
  const began = new Promise<void>((resolve) => { started = resolve; });
  vi.stubGlobal("fetch", vi.fn(async (url: unknown, init: RequestInit = {}) => {
    if (init.method === "PUT" && String(url).includes(`/sessions/${prior.sessionId}/speakers/`)) {
      started(); await gate;
    }
    return originalFetch(url as RequestInfo, init);
  }));
  const first = nameSpeaker({ ...prior, before, after });
  await began;
  const next = await captured();
  mode = "recovery-failed";
  await expect(nameSpeaker({ ...next, before, after })).rejects.toThrow("Recovery draft request refused");
  // Let unhandled-rejection delivery run while the reserved job cannot start.
  await new Promise((resolve) => setTimeout(resolve, 0));
  expect(reportWrites).toEqual([]);
  mode = "ok"; release();
  await first;
  const last = await captured();
  await nameSpeaker({ ...last, before, after });
  expect(reportWrites.some((path) => path.includes(`/sessions/${next.sessionId}/speakers/`))).toBe(false);
  expect(reportWrites.some((path) => path.includes(`/sessions/${last.sessionId}/speakers/`))).toBe(true);
});


it("bounds the enrolled participant prerequisite read and releases later name work", async () => {
  vi.useFakeTimers();
  try {
    const first = await captured("p1");
    const originalFetch = globalThis.fetch;
    let started!: () => void;
    const began = new Promise<void>((resolve) => { started = resolve; });
    vi.stubGlobal("fetch", vi.fn(async (url: unknown, init: RequestInit = {}) => {
      if (!init.method && String(url).endsWith("/people")) {
        started();
        return new Promise<Response>((_resolve, reject) => {
          init.signal?.addEventListener("abort", () => reject(new DOMException("Timed out", "AbortError")), { once: true });
        });
      }
      return originalFetch(url as RequestInfo, init);
    }));
    const old: SpeakerNameState = { full_name: "Alice Full", short_name: "Alice", confirmed: true };
    const blocked = nameSpeaker({ ...first, before: old, after: { ...old, short_name: "After" } });
    const rejected = expect(blocked).rejects.toMatchObject({ name: "AbortError" });
    await began;
    const next = await captured();
    const queued = nameSpeaker({ ...next, before, after });
    await vi.advanceTimersByTimeAsync(10000);
    await rejected; await queued;
    expect(active.get(first.field)?.text).toBe("After");
    expect(reportWrites.some((path) => path.includes(`/sessions/${first.sessionId}/speakers/`))).toBe(false);
    expect(reportWrites.some((path) => path.includes(`/sessions/${next.sessionId}/speakers/`))).toBe(true);
  } finally { vi.useRealTimers(); }
});


async function openSessionPicker(code = "p1", kind = "rename"): Promise<HTMLInputElement> {
  fireEvent.click(await screen.findByTestId(`bn-picker-trigger-${code}`));
  await waitFor(() => expect(document.querySelector(`.bn-person-picker input[data-edit-key$=":${kind}"]`)).not.toBeNull());
  return document.querySelector<HTMLInputElement>(`.bn-person-picker input[data-edit-key$=":${kind}"]`)!;
}
async function typePicker(input: HTMLInputElement, text: string): Promise<string> {
  const field = input.dataset.editKey!;
  fireEvent.change(input, { target: { value: text } });
  await waitFor(() => expect(active.get(field)?.text).toBe(text));
  return field;
}

it("protects a real Sessions picker rename and validates both participant writes", async () => {
  render(<MemoryRouter><SessionsTable projectId="1" /></MemoryRouter>);
  const input = await openSessionPicker();
  const field = await typePicker(input, "Picker name");
  const captured = vi.mocked(fetch).mock.calls.find(([url, init]) => String(url) === "/api/workspace/drafts" && init?.method === "PUT"
    && JSON.parse(init.body as string).draft.field === field);
  expect(JSON.parse(captured?.[1]?.body as string).draft.original).toBe("Alice");
  fireEvent.keyDown(input, { key: "Enter" });
  await waitFor(() => expect(reportWrites).toHaveLength(2));
  await waitFor(() => expect(active.size).toBe(0));
  expect(screen.getByTestId("bn-name-p1").textContent).toBe("Picker name");
  expect(field).toMatch(/^person-picker:.*:rename$/);
});

it.each(["Escape", "badge"])("cancels picker text on explicit %s without report writes", async (finish) => {
  render(<MemoryRouter><SessionsTable projectId="1" /></MemoryRouter>);
  const input = await openSessionPicker();
  await typePicker(input, "Cancelled picker name");
  if (finish === "badge") fireEvent.click(screen.getByTestId("bn-picker-trigger-p1"));
  else fireEvent.keyDown(input, { key: "Escape" });
  await waitFor(() => expect(active.size).toBe(0));
  expect(reportWrites).toEqual([]);
});

it("retains picker text on unmount rather than interpreting transition as cancel", async () => {
  const view = render(<MemoryRouter><SessionsTable projectId="1" /></MemoryRouter>);
  const input = await openSessionPicker();
  const field = await typePicker(input, "Keep across transition");
  view.unmount();
  expect(active.get(field)?.text).toBe("Keep across transition");
  expect(reportWrites).toEqual([]);
});

it("does not clear a previous failed picker submission when a fresh opening is cancelled", async () => {
  render(<MemoryRouter><SessionsTable projectId="1" /></MemoryRouter>);
  const input = await openSessionPicker();
  const oldField = await typePicker(input, "Failed picker name");
  mode = "invalid"; fireEvent.keyDown(input, { key: "Enter" });
  await waitFor(() => expect(reportWrites).toHaveLength(1));
  await waitFor(() => expect(screen.getByTestId("bn-name-p1").textContent).toBe("Alice"));
  expect(active.size).toBe(2);
  mode = "ok";
  const reopened = await openSessionPicker();
  expect(reopened.dataset.editKey).not.toBe(oldField);
  fireEvent.keyDown(reopened, { key: "Escape" });
  await waitFor(() => expect(document.querySelector(".bn-person-picker")).toBeNull());
  expect(active.get(oldField)?.text).toBe("Failed picker name");
  expect(active.size).toBe(2);
});

it("protects a newly typed moderator name and original empty field", async () => {
  sessions.sessions[0].speakers.push({ speaker_code: "m1", name: "", short_name: "", full_name: "", role: "researcher" });
  try {
    render(<MemoryRouter><SessionsTable projectId="1" /></MemoryRouter>);
    const input = await openSessionPicker("m1", "moderator");
    const field = await typePicker(input, "New moderator");
    const captured = vi.mocked(fetch).mock.calls.find(([url, init]) => String(url) === "/api/workspace/drafts" && init?.method === "PUT"
      && JSON.parse(init.body as string).draft.field === field);
    expect(JSON.parse(captured?.[1]?.body as string).draft.original).toBe("");
    fireEvent.keyDown(input, { key: "Enter" });
    await waitFor(() => expect(reportWrites).toHaveLength(1));
    await waitFor(() => expect(active.size).toBe(0));
    const call = vi.mocked(fetch).mock.calls.find(([url, init]) => init?.method === "PUT" && String(url).endsWith("/speakers/m1"));
    expect(JSON.parse(call?.[1]?.body as string)).toMatchObject({ create: true, full_name: "New moderator", short_name: "New moderator" });
  } finally { sessions.sessions[0].speakers.pop(); }
});

it("protects the shared dashboard/transcript picker through its actual speaker context", async () => {
  render(<SpeakerPickerTrigger sessionId={sessions.sessions[0].session_id} code="p1" role="participant" name="Alice" />);
  fireEvent.click(document.querySelector<HTMLButtonElement>(".bn-person-picker-trigger")!);
  await waitFor(() => expect(document.querySelector('.bn-person-picker input[data-edit-key$=":rename"]')).not.toBeNull());
  const input = document.querySelector<HTMLInputElement>('.bn-person-picker input[data-edit-key$=":rename"]')!;
  await typePicker(input, "From transcript picker");
  fireEvent.keyDown(input, { key: "Enter" });
  await waitFor(() => expect(reportWrites).toHaveLength(2));
  await waitFor(() => expect(active.size).toBe(0));
});


it("clears only the explicit picker opening on outside dismissal", async () => {
  render(<MemoryRouter><SessionsTable projectId="1" /></MemoryRouter>);
  const input = await openSessionPicker();
  await typePicker(input, "Dismissed outside");
  fireEvent.mouseDown(document.body);
  await waitFor(() => expect(active.size).toBe(0));
  expect(reportWrites).toEqual([]);
});

it("cancels rename text on Tab without submitting a speaker write", async () => {
  render(<MemoryRouter><SessionsTable projectId="1" /></MemoryRouter>);
  const input = await openSessionPicker();
  await typePicker(input, "Abandoned rename");
  fireEvent.keyDown(input, { key: "Tab" });
  await waitFor(() => expect(active.size).toBe(0));
  expect(reportWrites).toEqual([]);
});

it("keeps roles separate and clears abandoned text when browsing another role", async () => {
  render(<MemoryRouter><SessionsTable projectId="1" /></MemoryRouter>);
  const input = await openSessionPicker();
  const field = await typePicker(input, "Abandoned participant rename");
  fireEvent.click(screen.getByRole("radio", { name: "Moderator" }));
  await waitFor(() => expect(active.has(field)).toBe(false));
  const next = document.querySelector<HTMLInputElement>('.bn-person-picker input[data-edit-key$=":moderator"]')!;
  expect(next).not.toBeNull();
  const moderatorField = await typePicker(next, "New role draft");
  expect(moderatorField).not.toBe(field);
  fireEvent.keyDown(next, { key: "Escape" });
  await waitFor(() => expect(active.size).toBe(0));
  expect(reportWrites).toEqual([]);
});

it("cancels session-name typing when explicitly switching to paragraph scope", async () => {
  render(<SpeakerPickerTrigger sessionId={sessions.sessions[0].session_id} code="p1" role="participant" name="Alice"
    paragraph={{ position: 0, verify: "first words" }} />);
  fireEvent.click(document.querySelector<HTMLButtonElement>(".bn-person-picker-trigger")!);
  await waitFor(() => expect(document.querySelector('.bn-person-picker input[data-edit-key$=":rename"]')).not.toBeNull());
  const input = document.querySelector<HTMLInputElement>('.bn-person-picker input[data-edit-key$=":rename"]')!;
  await typePicker(input, "Abandoned session name");
  fireEvent.click(screen.getByRole("radio", { name: "Paragraph" }));
  await waitFor(() => expect(active.size).toBe(0));
  expect(reportWrites).toEqual([]);
  expect(document.querySelector('.bn-person-picker input[data-edit-key]')).toBeNull();
});


it("retains visible picker text when the already-selected Session scope is clicked", async () => {
  const view = render(<SpeakerPickerTrigger sessionId={sessions.sessions[0].session_id} code="p1" role="participant" name="Alice"
    paragraph={{ position: 0, verify: "first words" }} />);
  fireEvent.click(document.querySelector<HTMLButtonElement>(".bn-person-picker-trigger")!);
  await waitFor(() => expect(document.querySelector('.bn-person-picker input[data-edit-key$=":rename"]')).not.toBeNull());
  const input = document.querySelector<HTMLInputElement>('.bn-person-picker input[data-edit-key$=":rename"]')!;
  const field = await typePicker(input, "Keep after scope no-op");
  await act(async () => { fireEvent.click(screen.getByRole("radio", { name: /^Session$/ })); });
  expect(input.value).toBe("Keep after scope no-op");
  expect(active.get(field)?.text).toBe("Keep after scope no-op");
  view.unmount();
  expect(active.get(field)?.text).toBe("Keep after scope no-op");
  expect(reportWrites).toEqual([]);
});
