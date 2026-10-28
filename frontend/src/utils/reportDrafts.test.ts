import { afterEach, beforeEach, expect, it, vi } from "vitest";

const reportWindow = window as unknown as Record<string, unknown>;
type Draft = { field: string; revision: string; text: string; original: string; document_id: string; generation: string };
let active: Map<string, Draft>;
let versions: Map<string, string>;
let calls: { method: string; body: Record<string, unknown> }[];
let cleanup: (() => void) | undefined;

function answer(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}
function server(_url: unknown, init: RequestInit = {}): Response {
  const body = JSON.parse(init.body as string) as Record<string, unknown>;
  const method = init.method ?? "";
  calls.push({ method, body });
  if (method === "PUT") {
    const draft = body.draft as Draft;
    const prior = active.get(draft.field);
    if (prior?.revision === draft.revision) return answer({ revision: draft.revision });
    if ((versions.get(draft.field) ?? null) !== body.expected_revision) return answer({}, 409);
    versions.set(draft.field, draft.revision);
    active.set(draft.field, draft);
    return answer({ revision: draft.revision });
  }
  const field = body.field as string;
  const removed = active.get(field)?.revision === body.revision;
  if (removed) active.delete(field);
  return answer({ removed });
}

beforeEach(() => {
  vi.resetModules();
  reportWindow.__BRISTLENOSE_REPORT_GENERATION__ = "e44127a3-604e-41ec-a6c5-22cebb3c67f9";
  active = new Map(); versions = new Map(); calls = [];
  vi.stubGlobal("fetch", vi.fn(async (...args: Parameters<typeof server>) => server(...args)));
});
afterEach(() => {
  cleanup?.(); cleanup = undefined;
  document.body.replaceChildren();
  delete reportWindow.__BRISTLENOSE_REPORT_GENERATION__;
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

it("persists typed text before report save and clears only after confirmed success", async () => {
  const drafts = await import("./reportDrafts");
  await drafts.captureReportDraft("q-p1-0:text", "original", "typed");
  const write = vi.fn(async () => { expect(active.get("q-p1-0:text")?.text).toBe("typed"); });
  await drafts.preserveEditDrafts({ "q-p1-0": "typed" }, write);
  expect(write).toHaveBeenCalledOnce();
  expect(active.size).toBe(0);
  expect(drafts.hasPendingReportDrafts()).toBe(false);
});

it("retains recovery text when the real report save refuses", async () => {
  const drafts = await import("./reportDrafts");
  await drafts.captureReportDraft("section-cluster-1:title", "original", "new heading");
  await expect(drafts.preserveEditDrafts({ "section-cluster-1:title": "new heading" },
    async () => { throw new Error("locked"); })).rejects.toThrow("locked");
  expect(active.get("section-cluster-1:title")?.text).toBe("new heading");
  expect(calls.filter((call) => call.method === "DELETE")).toHaveLength(0);
  expect(drafts.hasPendingReportDrafts()).toBe(true);
});

it("does not let an old save acknowledgement clear newer typing", async () => {
  const drafts = await import("./reportDrafts");
  await drafts.captureReportDraft("q-p1-0:text", "original", "first");
  let release!: () => void;
  let started!: () => void;
  const writing = new Promise<void>((resolve) => { started = resolve; });
  const save = drafts.preserveEditDrafts({ "q-p1-0": "first" }, async () => {
    started(); await new Promise<void>((resolve) => { release = resolve; });
  });
  await writing;
  await drafts.captureReportDraft("q-p1-0:text", "original", "newer typing");
  release(); await save;
  expect(active.get("q-p1-0:text")?.text).toBe("newer typing");
  expect(drafts.hasPendingReportDrafts()).toBe(true);
});

it.each(["older programmatic text", null])("keeps typing separate from an unrelated edit or revert: %s", async (text) => {
  const drafts = await import("./reportDrafts");
  await drafts.captureReportDraft("q-p1-0:text", "original", "unsent typing");
  await drafts.preserveEditDrafts({ "q-p1-0": text }, async () => undefined);
  expect(active.get("q-p1-0:text")?.text).toBe("unsent typing");
  expect(calls.filter((call) => call.method === "DELETE" && call.body.field === "q-p1-0:text")).toHaveLength(0);
});

it("retries an uncertain write with its exact revision before advancing", async () => {
  const drafts = await import("./reportDrafts");
  let first = true;
  vi.stubGlobal("fetch", vi.fn(async (...args: Parameters<typeof server>) => {
    const response = server(...args);
    if (first) { first = false; throw new TypeError("response lost after commit"); }
    return response;
  }));
  await expect(drafts.captureReportDraft("quote", "original", "first")).rejects.toThrow("response lost");
  await drafts.captureReportDraft("quote", "original", "latest");
  expect((calls[0].body.draft as Draft).revision).toBe((calls[1].body.draft as Draft).revision);
  expect(active.get("quote")?.text).toBe("latest");
});

it("does not send a report edit while recovery persistence has failed", async () => {
  const drafts = await import("./reportDrafts");
  vi.stubGlobal("fetch", vi.fn(async () => answer({}, 503)));
  await expect(drafts.captureReportDraft("q-p1-0:text", "original", "typed")).rejects.toThrow();
  const write = vi.fn(async () => undefined);
  await expect(drafts.preserveEditDrafts({ "q-p1-0": "typed" }, write)).rejects.toThrow();
  expect(write).not.toHaveBeenCalled();
  expect(drafts.hasPendingReportDrafts()).toBe(true);
});

it("captures a real keyed contenteditable input and warns before leaving pending work", async () => {
  const drafts = await import("./reportDrafts");
  const failure = vi.fn();
  cleanup = drafts.installReportDraftCapture(failure);
  const parent = document.createElement("span"); parent.dataset.editKey = "q-p1-0:text";
  const editor = document.createElement("span"); editor.setAttribute("contenteditable", "true");
  editor.textContent = "original"; parent.append(editor); document.body.append(parent);
  editor.dispatchEvent(new FocusEvent("focusin", { bubbles: true }));
  editor.textContent = "typed into DOM";
  editor.dispatchEvent(new InputEvent("input", { bubbles: true }));
  await vi.waitFor(() => expect(active.get("q-p1-0:text")?.text).toBe("typed into DOM"));
  const leaving = new Event("beforeunload", { cancelable: true }); window.dispatchEvent(leaving);
  expect(leaving.defaultPrevented).toBe(true);
  expect(failure).not.toHaveBeenCalled();
  drafts.discardReportDraft("q-p1-0:text");
  await vi.waitFor(() => expect(active.size).toBe(0));
});

it("does not create recovery storage or listeners in ordinary/export documents", async () => {
  delete reportWindow.__BRISTLENOSE_REPORT_GENERATION__;
  const drafts = await import("./reportDrafts");
  cleanup = drafts.installReportDraftCapture(vi.fn());
  await drafts.captureReportDraft("quote", "original", "typed");
  const write = vi.fn(async () => undefined);
  await drafts.preserveEditDrafts({ quote: "typed" }, write);
  expect(write).toHaveBeenCalledOnce();
  expect(fetch).not.toHaveBeenCalled();
  expect(drafts.hasPendingReportDrafts()).toBe(false);
});


it.each(["unreadable", "missing-unresolved", "invalid-unresolved"])(
  "retains the real API draft when a 200 save receipt is %s", async (kind) => {
    const drafts = await import("./reportDrafts");
    const api = await import("./api");
    vi.stubGlobal("fetch", vi.fn(async (url: unknown, init?: RequestInit) => {
      if (String(url) === "/api/workspace/drafts") return server(url, init);
      if (kind === "unreadable") return new Response("not-json", { status: 200 });
      return answer(kind === "missing-unresolved" ? { status: "ok" } : { status: "ok", unresolved: [17] });
    }));
    await drafts.captureReportDraft("q-p1-0:text", "original", "typed");
    await expect(api.patchEdits({ "q-p1-0": "typed" })).rejects.toThrow("acknowledgement");
    expect(active.get("q-p1-0:text")?.text).toBe("typed");
    expect(calls.filter((call) => call.method === "DELETE")).toHaveLength(0);
  },
);

it("uses the real API receipt before clearing recovery text", async () => {
  const drafts = await import("./reportDrafts");
  const api = await import("./api");
  vi.stubGlobal("fetch", vi.fn(async (url: unknown, init?: RequestInit) => {
    if (String(url) === "/api/workspace/drafts") return server(url, init);
    expect(active.get("q-p1-0:text")?.text).toBe("typed");
    return answer({ status: "ok", unresolved: [] });
  }));
  await drafts.captureReportDraft("q-p1-0:text", "original", "typed");
  await api.patchEdits({ "q-p1-0": "typed" });
  expect(active.size).toBe(0);
});


it("coalesces rapid input behind one delayed request instead of retaining every full snapshot", async () => {
  const drafts = await import("./reportDrafts");
  let release!: () => void;
  let first = true;
  const gate = new Promise<void>((resolve) => { release = resolve; });
  vi.stubGlobal("fetch", vi.fn(async (...args: Parameters<typeof server>) => {
    if (first) { first = false; await gate; }
    return server(...args);
  }));
  const pending = drafts.captureReportDraft("quote", "original", "first");
  await vi.waitFor(() => expect(fetch).toHaveBeenCalledOnce());
  for (let i = 0; i < 1000; i++) void drafts.captureReportDraft("quote", "original", `latest ${i}`);
  expect(fetch).toHaveBeenCalledOnce();
  release(); await pending;
  expect(active.get("quote")?.text).toBe("latest 999");
  expect(calls.filter((call) => call.method === "PUT")).toHaveLength(2);
});

it("bounds a stalled request and retries its uncertain revision before newer text", async () => {
  const drafts = await import("./reportDrafts");
  vi.useFakeTimers();
  vi.stubGlobal("fetch", vi.fn(async (...args: Parameters<typeof server>) => {
    server(...args); // Storage committed, response is still stuck.
    return new Promise<Response>((_resolve, reject) => {
      args[1]?.signal?.addEventListener("abort", () => reject(new DOMException("Aborted", "AbortError")));
    });
  }));
  const pending = drafts.captureReportDraft("quote", "original", "first");
  const failed = expect(pending).rejects.toThrow("Aborted");
  await vi.advanceTimersByTimeAsync(10001); await failed;
  vi.stubGlobal("fetch", vi.fn(async (...args: Parameters<typeof server>) => server(...args)));
  await drafts.captureReportDraft("quote", "original", "new after timeout");
  expect((calls[0].body.draft as Draft).revision).toBe((calls[1].body.draft as Draft).revision);
  expect(active.get("quote")?.text).toBe("new after timeout");
});

it("keeps recovery pending without falsely failing a confirmed report save when cleanup fails", async () => {
  const drafts = await import("./reportDrafts");
  await drafts.captureReportDraft("q-p1-0:text", "original", "typed");
  vi.stubGlobal("fetch", vi.fn(async (url: unknown, init?: RequestInit) => {
    if (init?.method === "DELETE") return answer({}, 503);
    return server(url, init);
  }));
  const write = vi.fn(async () => undefined);
  await expect(drafts.preserveEditDrafts({ "q-p1-0": "typed" }, write)).resolves.toBeUndefined();
  expect(write).toHaveBeenCalledOnce();
  expect(drafts.hasPendingReportDrafts()).toBe(true);
  expect(active.get("q-p1-0:text")?.text).toBe("typed");
});


it("keeps an earlier unconfirmed save recoverable when a later edit is cancelled", async () => {
  const drafts = await import("./reportDrafts");
  await drafts.captureReportDraft("q-p1-0:text", "original", "A pending save");
  let fail!: () => void; let started!: () => void;
  const writing = new Promise<void>((resolve) => { started = resolve; });
  const pending = drafts.preserveEditDrafts({ "q-p1-0": "A pending save" }, async () => {
    started(); await new Promise<void>((_resolve, reject) => { fail = () => reject(new Error("report locked")); });
  });
  const refused = expect(pending).rejects.toThrow("report locked");
  await writing;
  await drafts.captureReportDraft("q-p1-0:text", "original", "B newer typing");
  drafts.discardReportDraft("q-p1-0:text");
  await vi.waitFor(() => expect(active.has("q-p1-0:text")).toBe(false));
  expect([...active.values()].map((draft) => draft.text)).toContain("A pending save");
  fail(); await refused;
  expect([...active.values()].map((draft) => draft.text)).toContain("A pending save");
  expect(drafts.hasPendingReportDrafts()).toBe(true);
});


it("refuses intent capacity before creating unobserved save promises during a storage outage", async () => {
  const drafts = await import("./reportDrafts");
  vi.stubGlobal("fetch", vi.fn(async () => answer({}, 503)));
  const changes: Record<string, string> = {};
  for (let i = 0; i < 129; i++) {
    changes[`q-p1-${i}`] = "typing";
    void drafts.captureReportDraft(`q-p1-${i}:text`, "original", "typing");
  }
  const write = vi.fn(async () => undefined);
  await expect(drafts.preserveEditDrafts(changes, write)).rejects.toThrow("capacity");
  expect(write).not.toHaveBeenCalled();
  await vi.waitFor(() => expect(fetch).toHaveBeenCalledTimes(129));
  expect(drafts.hasPendingReportDrafts()).toBe(true);
});
