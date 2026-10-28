import { afterEach, beforeEach, expect, it, vi } from "vitest";

const reportWindow = window as unknown as Record<string, unknown>;
const answer = (body: unknown) => new Response(JSON.stringify(body));
beforeEach(() => {
  vi.resetModules();
  reportWindow.__BRISTLENOSE_REPORT_GENERATION__ = "e44127a3-604e-41ec-a6c5-22cebb3c67f9";
  vi.stubGlobal("fetch", vi.fn(async () => answer({ status: "ok", unresolved: [] })));
});
afterEach(() => { delete reportWindow.__BRISTLENOSE_REPORT_GENERATION__; vi.unstubAllGlobals(); });

it.each(["POST", "PUT", "PATCH", "DELETE", "post"])("refuses %s at dispatch after the sticky stop", async (method) => {
  const transport = await import("./reportTransport");
  transport.stopReportRequests(); transport.stopReportRequests();
  expect(transport.reportRequestsStopped()).toBe(true);
  // A mutable window generation cannot unlock this document.
  delete reportWindow.__BRISTLENOSE_REPORT_GENERATION__;
  await expect(transport.reportFetch("/api/projects/1/tags", { method })).rejects.toMatchObject({ status: 409, reason: "report_transition_stopped" });
  expect(fetch).not.toHaveBeenCalled();
});

it("holds old report reads too, including lazy writes hidden behind GET", async () => {
  const { reportFetch, stopReportRequests } = await import("./reportTransport");
  await reportFetch("/api/projects/1/quotes");
  stopReportRequests();
  await expect(reportFetch("/api/projects/1/quotes")).rejects.toMatchObject({ status: 409 });
  await expect(reportFetch("/api/projects/1/codebook", { method: "HEAD" })).rejects.toMatchObject({ status: 409 });
  await expect(reportFetch("/api/projects/1/signals/elaborations?new=true")).rejects.toMatchObject({ status: 409 });
  expect(fetch).toHaveBeenCalledOnce();
});

it("ordinary documents cannot acquire this workspace stop", async () => {
  delete reportWindow.__BRISTLENOSE_REPORT_GENERATION__;
  const transport = await import("./reportTransport");
  transport.stopReportRequests();
  expect(transport.reportRequestsStopped()).toBe(false);
  await transport.reportFetch("/api/projects/1/tags", { method: "PATCH" });
  expect(fetch).toHaveBeenCalledOnce();
});

it("enforces the stop through actual public API write families", async () => {
  const api = await import("./api");
  const { stopReportRequests } = await import("./reportTransport");
  stopReportRequests();
  const results = await Promise.allSettled([
    api.postParagraphSplit("s1", 0, 1, "verify"),
    api.updateCodebookGroup(1, { name: "Changed" }),
    api.deleteCodebookGroup(1),
    api.removeCodebookFramework("framework"),
    api.sendPutAcknowledged("/people", {}),
    api.patchHidden({ quote: true }),
    api.streamElaborations(vi.fn()),
  ]);
  expect(results.every((result) => result.status === "rejected")).toBe(true);
  expect(fetch).not.toHaveBeenCalled();
});

it("refuses a queued write but allows an already dispatched save to acknowledge", async () => {
  let release!: () => void;
  const waiting = new Promise<Response>((resolve) => { release = () => resolve(answer({ status: "ok", unresolved: [] })); });
  vi.mocked(fetch).mockImplementationOnce(() => waiting);
  const api = await import("./api");
  const first = api.patchHidden({ first: true });
  await vi.waitFor(() => expect(fetch).toHaveBeenCalledOnce());
  const queued = api.patchHidden({ second: true });
  const refused = expect(queued).rejects.toMatchObject({ status: 409 });
  (await import("./reportTransport")).stopReportRequests();
  release();
  await expect(first).resolves.toBeUndefined();
  await refused;
  expect(fetch).toHaveBeenCalledOnce();
});

it("keeps private recovery persistence reachable after report dispatch stops", async () => {
  vi.stubGlobal("fetch", vi.fn(async (url: unknown, init?: RequestInit) => {
    expect(url).toBe("/api/workspace/drafts");
    const body = JSON.parse(init!.body as string);
    return answer({ revision: body.draft.revision });
  }));
  (await import("./reportTransport")).stopReportRequests();
  const drafts = await import("./reportDrafts");
  await drafts.captureReportDraft("quote:text", "Before", "Unfinished text");
  expect(drafts.isReportDraftFlushCurrent(await drafts.flushReportDrafts())).toBe(true);
  expect(fetch).toHaveBeenCalledOnce();
});

it("accepts a pre-stop report ACK and clears only its private recovery afterward", async () => {
  const stored = new Map<string, string>();
  let dispatched!: () => void;
  const began = new Promise<void>((resolve) => { dispatched = resolve; });
  let release!: () => void;
  const ack = new Promise<Response>((resolve) => { release = () => resolve(answer({ status: "ok", unresolved: [] })); });
  vi.stubGlobal("fetch", vi.fn(async (url: unknown, init?: RequestInit) => {
    if (String(url) === "/api/workspace/drafts") {
      const body = JSON.parse(init!.body as string);
      if (init?.method === "PUT") {
        stored.set(body.draft.field, body.draft.revision);
        return answer({ revision: body.draft.revision });
      }
      const removed = stored.get(body.field) === body.revision;
      if (removed) stored.delete(body.field);
      return answer({ removed });
    }
    dispatched(); return ack;
  }));
  const drafts = await import("./reportDrafts");
  await drafts.captureReportDraft("quote:text", "Before", "Saved text");
  const { patchEdits } = await import("./api");
  const saving = patchEdits({ quote: "Saved text" });
  await began;
  expect(stored.size).toBe(2);
  (await import("./reportTransport")).stopReportRequests();
  release(); await saving;
  expect(stored.size).toBe(0);
  expect(drafts.hasPendingReportDrafts()).toBe(false);
  expect(vi.mocked(fetch).mock.calls.filter(([url]) => String(url) !== "/api/workspace/drafts")).toHaveLength(1);
});


it("refuses the actual codebook elaboration public API and normalized redirect paths", async () => {
  const api = await import("./api");
  const { stopReportRequests, reportFetch } = await import("./reportTransport");
  stopReportRequests();
  await expect(api.getCodebook()).rejects.toMatchObject({ status: 409 });
  await expect(api.getCodebookSignals(true)).rejects.toMatchObject({ status: 409 });
  await expect(reportFetch("/api/projects/1/signals/elaborations/")).rejects.toMatchObject({ status: 409 });
  await expect(reportFetch("/api/projects/1/signals%2fcodebooks/?elaborate=yes")).rejects.toMatchObject({ status: 409 });
  expect(fetch).not.toHaveBeenCalled();
});

it("refuses a read whose response arrives after the document stop", async () => {
  let release!: () => void;
  const body = new Promise<Response>((resolve) => { release = () => resolve(answer({ generation: "old" })); });
  vi.mocked(fetch).mockImplementationOnce(() => body);
  const { apiGet } = await import("./api");
  const reading = apiGet("/quotes");
  expect(fetch).toHaveBeenCalledOnce();
  (await import("./reportTransport")).stopReportRequests();
  release();
  await expect(reading).rejects.toMatchObject({ reason: "report_transition_stopped" });
  await expect(apiGet("/quotes")).rejects.toMatchObject({ reason: "report_transition_stopped" });
  // Already-resolved values still need an owner-side application check.
});
