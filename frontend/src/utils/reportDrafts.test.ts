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
    if (!prior && versions.get(draft.field) === draft.revision) return answer({}, 409);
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


it("flushes failed typing with its exact uncertain revision without replaying a report save", async () => {
  const drafts = await import("./reportDrafts");
  let first = true;
  vi.stubGlobal("fetch", vi.fn(async (...args: Parameters<typeof server>) => {
    const response = server(...args);
    if (first) { first = false; throw new TypeError("lost receipt"); }
    return response;
  }));
  await expect(drafts.captureReportDraft("quote:text", "original", "typed")).rejects.toThrow("lost receipt");
  const receipt = await drafts.flushReportDrafts();
  expect(calls).toHaveLength(2);
  expect((calls[0].body.draft as Draft).revision).toBe((calls[1].body.draft as Draft).revision);
  expect(active.get("quote:text")?.text).toBe("typed");
  expect(receipt?.revisions).toEqual([{ field: "quote:text", revision: active.get("quote:text")?.revision }]);
  expect(drafts.isReportDraftFlushCurrent(receipt)).toBe(true);
  expect(drafts.hasPendingReportDrafts()).toBe(true); // Durable recovery is not a report save.
  expect(JSON.stringify(receipt)).not.toContain("typed");
});

it("includes typing arriving while flush waits and invalidates evidence after later typing", async () => {
  const drafts = await import("./reportDrafts");
  let release!: () => void;
  const gate = new Promise<void>((resolve) => { release = resolve; });
  let started!: () => void;
  const began = new Promise<void>((resolve) => { started = resolve; });
  let block = true;
  vi.stubGlobal("fetch", vi.fn(async (...args: Parameters<typeof server>) => {
    if (block) { block = false; started(); await gate; }
    return server(...args);
  }));
  const capture = drafts.captureReportDraft("quote:text", "original", "first");
  await began;
  const flushing = drafts.flushReportDrafts();
  const newer = drafts.captureReportDraft("quote:text", "original", "latest during flush");
  const another = drafts.captureReportDraft("heading:title", "heading", "new heading");
  release();
  await Promise.all([capture, newer, another]);
  const receipt = await flushing;
  expect(active.get("quote:text")?.text).toBe("latest during flush");
  expect(receipt?.revisions).toHaveLength(2);
  expect(drafts.isReportDraftFlushCurrent(receipt)).toBe(true);
  const next = drafts.captureReportDraft("quote:text", "original", "typed after flush");
  expect(drafts.isReportDraftFlushCurrent(receipt)).toBe(false);
  await next;
  expect(drafts.isReportDraftFlushCurrent(receipt)).toBe(false);
});

it("retains independent pending save intent while flushing later typing without replay", async () => {
  const drafts = await import("./reportDrafts");
  await drafts.captureReportDraft("q-p1-0:text", "original", "save A");
  const write = vi.fn(async () => { throw new TypeError("report receipt lost"); });
  await expect(drafts.preserveEditDrafts({ "q-p1-0": "save A" }, write)).rejects.toThrow("report receipt lost");
  await drafts.captureReportDraft("q-p1-0:text", "original", "new unsent B");
  const receipt = await drafts.flushReportDrafts();
  expect(write).toHaveBeenCalledOnce();
  expect(receipt?.revisions).toHaveLength(2);
  expect([...active.values()].map((draft) => draft.text).sort()).toEqual(["new unsent B", "save A"]);
  expect(drafts.isReportDraftFlushCurrent(receipt)).toBe(true);
});

it("waits for the whole selected flush before rejecting and retains every draft", async () => {
  const drafts = await import("./reportDrafts");
  vi.stubGlobal("fetch", vi.fn(async () => answer({}, 503)));
  await expect(drafts.captureReportDraft("first", "before", "one")).rejects.toThrow();
  await expect(drafts.captureReportDraft("second", "before", "two")).rejects.toThrow();
  let release!: () => void;
  const gate = new Promise<void>((resolve) => { release = resolve; });
  let secondStarted!: () => void;
  const began = new Promise<void>((resolve) => { secondStarted = resolve; });
  vi.stubGlobal("fetch", vi.fn(async (...args: Parameters<typeof server>) => {
    const body = JSON.parse(args[1]?.body as string) as { draft: Draft };
    if (body.draft.field === "first") return answer({}, 503);
    secondStarted(); await gate;
    return server(...args);
  }));
  let settled = false;
  const flush = drafts.flushReportDrafts();
  void flush.then(() => { settled = true; }, () => { settled = true; });
  await began;
  expect(settled).toBe(false);
  release();
  await expect(flush).rejects.toThrow("refused");
  expect(drafts.hasPendingReportDrafts()).toBe(true);
  expect(active.get("second")?.text).toBe("two");
  vi.stubGlobal("fetch", vi.fn(async (...args: Parameters<typeof server>) => server(...args)));
  const receipt = await drafts.flushReportDrafts();
  expect(active.get("first")?.text).toBe("one");
  expect(drafts.isReportDraftFlushCurrent(receipt)).toBe(true);
});

it("leaves ordinary documents inert and never claims they have a recovery barrier", async () => {
  delete reportWindow.__BRISTLENOSE_REPORT_GENERATION__;
  const drafts = await import("./reportDrafts");
  expect(await drafts.flushReportDrafts()).toBeUndefined();
  expect(drafts.isReportDraftFlushCurrent(undefined)).toBe(false);
  expect(fetch).not.toHaveBeenCalled();
});


it("never calls a lost DELETE acknowledgement durable or recreates its cleared revision", async () => {
  const drafts = await import("./reportDrafts");
  await drafts.captureReportDraft("q-p1-0:text", "original", "A");
  const receipt = await drafts.flushReportDrafts();
  vi.stubGlobal("fetch", vi.fn(async (...args: Parameters<typeof server>) => {
    const result = server(...args);
    if (args[1]?.method === "DELETE") throw new TypeError("lost after committed delete");
    return result;
  }));
  const write = vi.fn(async () => undefined);
  await drafts.preserveEditDrafts({ "q-p1-0": "A" }, write);
  expect(write).toHaveBeenCalledOnce();
  expect(active.size).toBe(0);
  expect(drafts.hasPendingReportDrafts()).toBe(true);
  expect(drafts.isReportDraftFlushCurrent(receipt)).toBe(false);
  const puts = calls.filter((call) => call.method === "PUT").length;
  await expect(drafts.captureReportDraft("q-p1-0:text", "original", "A")).rejects.toThrow("clear acknowledgement uncertain");
  await expect(drafts.flushReportDrafts()).rejects.toThrow("clear acknowledgement uncertain");
  expect(calls.filter((call) => call.method === "PUT")).toHaveLength(puts);
});

it("invalidates a flush while its current revision is being cleared", async () => {
  const drafts = await import("./reportDrafts");
  await drafts.captureReportDraft("quote:text", "original", "A");
  const receipt = await drafts.flushReportDrafts();
  let release!: () => void;
  const gate = new Promise<void>((resolve) => { release = resolve; });
  let started!: () => void;
  const began = new Promise<void>((resolve) => { started = resolve; });
  vi.stubGlobal("fetch", vi.fn(async (...args: Parameters<typeof server>) => {
    const result = server(...args);
    if (args[1]?.method === "DELETE") { started(); await gate; }
    return result;
  }));
  drafts.discardReportDraft("quote:text");
  await began;
  expect(drafts.isReportDraftFlushCurrent(receipt)).toBe(false);
  await expect(drafts.flushReportDrafts()).rejects.toThrow("clear acknowledgement uncertain");
  release();
  await vi.waitFor(() => expect(drafts.hasPendingReportDrafts()).toBe(false));
});


it("persists newer typing against the cleared predecessor after confirmed older cleanup", async () => {
  const drafts = await import("./reportDrafts");
  await drafts.captureReportDraft("quote:text", "original", "A");
  let release!: () => void;
  const gate = new Promise<void>((resolve) => { release = resolve; });
  let started!: () => void;
  const began = new Promise<void>((resolve) => { started = resolve; });
  let paused = false;
  vi.stubGlobal("fetch", vi.fn(async (...args: Parameters<typeof server>) => {
    const result = server(...args);
    if (args[1]?.method === "DELETE" && !paused) { paused = true; started(); await gate; }
    return result;
  }));
  drafts.discardReportDraft("quote:text");
  await began;
  const typing = drafts.captureReportDraft("quote:text", "original", "B during cleanup");
  release();
  await typing;
  const receipt = await drafts.flushReportDrafts();
  expect(active.get("quote:text")?.text).toBe("B during cleanup");
  expect(calls[calls.length - 1].body.expected_revision).toBe((calls[0].body.draft as Draft).revision);
  expect(drafts.isReportDraftFlushCurrent(receipt)).toBe(true);
});


it("keeps B clear uncertainty when delayed A cleanup later answers false", async () => {
  const drafts = await import("./reportDrafts");
  await drafts.captureReportDraft("q-p1-0:text", "original", "A");
  let release!: () => void;
  const gate = new Promise<void>((resolve) => { release = resolve; });
  let started!: () => void;
  const began = new Promise<void>((resolve) => { started = resolve; });
  const save = drafts.preserveEditDrafts({ "q-p1-0": "A" }, async () => { started(); await gate; });
  await began;
  await drafts.captureReportDraft("q-p1-0:text", "original", "B");
  const revisionB = active.get("q-p1-0:text")?.revision;
  vi.stubGlobal("fetch", vi.fn(async (...args: Parameters<typeof server>) => {
    const response = server(...args);
    const body = JSON.parse(args[1]?.body as string) as { revision?: string };
    if (args[1]?.method === "DELETE" && body.revision === revisionB) throw new TypeError("B clear response lost");
    return response;
  }));
  drafts.discardReportDraft("q-p1-0:text");
  await vi.waitFor(() => expect(active.has("q-p1-0:text")).toBe(false));
  await expect(drafts.flushReportDrafts()).rejects.toThrow("clear acknowledgement uncertain");
  release(); await save;
  expect(active.size).toBe(0);
  await expect(drafts.flushReportDrafts()).rejects.toThrow("clear acknowledgement uncertain");
});


it("protects an exact speaker-name field and returns the validated write result", async () => {
  const drafts = await import("./reportDrafts");
  const field = "session:s1:speaker:m1:full_name";
  await drafts.captureReportDraft(field, "Old name", "New name");
  const saved = vi.fn();
  document.addEventListener("bn:report-edit-saved", saved);
  try {
    const result = await drafts.preserveFieldDraft(field, "New name", async () => {
      expect(active.get(field)?.text).toBe("New name");
      expect([...active.keys()].some((key) => key.startsWith(`${field}:save:`))).toBe(true);
      return { speaker: "m1", confirmed: true };
    }, "exact-commit-token");
    expect(result).toEqual({ speaker: "m1", confirmed: true });
    expect(saved).toHaveBeenCalledOnce();
    expect((saved.mock.calls[0][0] as CustomEvent).detail).toEqual({ field, text: "New name", saveToken: "exact-commit-token" });
    expect(calls.some((call) => (call.body.draft as Draft | undefined)?.field === `${field}:text`)).toBe(false);
    expect(active.size).toBe(0);
  } finally { document.removeEventListener("bn:report-edit-saved", saved); }
});

it("refuses an enrolled exact-field write without a captured original buffer", async () => {
  const drafts = await import("./reportDrafts");
  const write = vi.fn(async () => undefined);
  await expect(drafts.preserveFieldDraft("code:7:name", "name", write)).rejects.toThrow("not captured");
  expect(write).not.toHaveBeenCalled();
  expect(fetch).not.toHaveBeenCalled();
});

it("keeps generic field text and intent after API acknowledgement validation refuses", async () => {
  const drafts = await import("./reportDrafts");
  const field = "code-group:3:name";
  await drafts.captureReportDraft(field, "Before", "After");
  await expect(drafts.preserveFieldDraft(field, "After", async () => {
    throw new Error("identity mismatch in acknowledgement");
  })).rejects.toThrow("identity mismatch");
  expect([...active.values()].map((value) => value.text)).toEqual(["After", "After"]);
  expect(calls.filter((call) => call.method === "DELETE")).toHaveLength(0);
});

it("lets a delayed exact-field write finish without clearing subsequent typing", async () => {
  const drafts = await import("./reportDrafts");
  const field = "session:s1:speaker:m1:full_name";
  await drafts.captureReportDraft(field, "Before", "A");
  let release!: () => void;
  const gate = new Promise<void>((resolve) => { release = resolve; });
  let started!: () => void;
  const began = new Promise<void>((resolve) => { started = resolve; });
  const save = drafts.preserveFieldDraft(field, "A", async () => { started(); await gate; return "acknowledged-A"; });
  await began;
  await drafts.captureReportDraft(field, "Before", "B");
  release();
  expect(await save).toBe("acknowledged-A");
  expect(active.get(field)?.text).toBe("B");
  expect(drafts.isReportDraftFlushCurrent(await drafts.flushReportDrafts())).toBe(true);
});

it("keeps exact-field callbacks ordinary outside the workspace pilot", async () => {
  delete reportWindow.__BRISTLENOSE_REPORT_GENERATION__;
  const drafts = await import("./reportDrafts");
  const result = await drafts.preserveFieldDraft("speaker:name", "name", async () => 42);
  expect(result).toBe(42);
  expect(fetch).not.toHaveBeenCalled();
});


it("keeps an immediate null undo behind the text edit whose recovery intent is waiting", async () => {
  const drafts = await import("./reportDrafts");
  const api = await import("./api");
  await drafts.captureReportDraft("q-p1-0:text", "Before", "A");
  let release!: () => void;
  const gate = new Promise<void>((resolve) => { release = resolve; });
  let started!: () => void;
  const began = new Promise<void>((resolve) => { started = resolve; });
  const bodies: unknown[] = [];
  let paused = false;
  vi.stubGlobal("fetch", vi.fn(async (url: unknown, init: RequestInit = {}) => {
    if (String(url) === "/api/workspace/drafts") {
      const body = JSON.parse(init.body as string);
      if (init.method === "PUT" && body.draft.field.includes(":save:") && !paused) {
        paused = true; started(); await gate;
      }
      return server(url, init);
    }
    bodies.push(JSON.parse(init.body as string));
    return answer({ status: "ok", unresolved: [] });
  }));
  const forward = api.patchEdits({ "q-p1-0": "A" });
  await began;
  const undo = api.patchEdits({ "q-p1-0": null });
  // The user can issue undo while the first protection request is in flight.
  await new Promise((resolve) => setTimeout(resolve, 0));
  release(); await Promise.all([forward, undo]);
  expect(bodies).toEqual([{ "q-p1-0": "A" }, { "q-p1-0": null }]);
});
