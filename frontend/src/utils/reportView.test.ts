import { afterEach, beforeEach, expect, it, vi } from "vitest";
const context = window as unknown as Record<string, unknown>;
const actor = "e44127a3-604e-41ec-a6c5-22cebb3c67f9";
const checkpoint = "11111111-1111-4111-8111-111111111111";
const headers = (epoch: string, pinned?: string) => ({ "X-Bristlenose-View-Epoch": epoch,
  ...(pinned === undefined ? {} : { "X-Bristlenose-Read-Checkpoint": pinned }) });
const answer = (extra: Record<string, string> = {}) => new Response(JSON.stringify({ value: "Data" }), { headers: extra });
beforeEach(() => {
  vi.resetModules(); context.__BRISTLENOSE_REPORT_GENERATION__ = actor;
  context.__BRISTLENOSE_REPORT_VIEW__ = { epoch: 0, checkpoint: null };
  vi.stubGlobal("fetch", vi.fn(async () => answer(headers("0"))));
});
afterEach(() => {
  delete context.__BRISTLENOSE_REPORT_GENERATION__; delete context.__BRISTLENOSE_REPORT_VIEW__;
  vi.unstubAllGlobals();
});
it.each([0, 1] as const)("accepts only the exact loaded epoch%s view", async (epoch) => {
  context.__BRISTLENOSE_REPORT_VIEW__ = { epoch, checkpoint: epoch ? checkpoint : null };
  vi.mocked(fetch).mockResolvedValueOnce(answer(headers(String(epoch), epoch ? checkpoint : undefined)));
  await expect((await import("./api")).apiGet("/quotes")).resolves.toEqual({ value: "Data" });
});
it.each(["missing-epoch", "changed-epoch", "missing-checkpoint", "changed-checkpoint", "duplicate-epoch"])("refuses %s before parsing data and holds subsequent dispatch", async (fault) => {
  context.__BRISTLENOSE_REPORT_VIEW__ = { epoch: 1, checkpoint };
  const incoming = headers("1", checkpoint);
  if (fault === "missing-epoch") delete (incoming as Record<string, string>)["X-Bristlenose-View-Epoch"];
  if (fault === "changed-epoch") incoming["X-Bristlenose-View-Epoch"] = "0";
  if (fault === "missing-checkpoint") delete (incoming as Record<string, string>)["X-Bristlenose-Read-Checkpoint"];
  if (fault === "changed-checkpoint") Object.assign(incoming, { "X-Bristlenose-Read-Checkpoint": actor });
  if (fault === "duplicate-epoch") incoming["X-Bristlenose-View-Epoch"] = "1, 1";
  const received = answer(incoming); const parse = vi.spyOn(received, "json");
  vi.mocked(fetch).mockResolvedValueOnce(received);
  const api = await import("./api");
  await expect(api.apiGet("/quotes")).rejects.toMatchObject({ reason: "report_view_changed" });
  expect(parse).not.toHaveBeenCalled();
  await expect(api.apiGet("/sessions")).rejects.toMatchObject({ reason: "report_transition_stopped" });
  expect(fetch).toHaveBeenCalledOnce();
});
it.each([null, {}, [], { epoch: "0", checkpoint: null }, { epoch: 1, checkpoint: "not-a-uuid" },
  { epoch: 0, checkpoint }, { epoch: 0, checkpoint: null, extra: true }])("refuses invalid explicit document metadata %j", async (value) => {
  context.__BRISTLENOSE_REPORT_VIEW__ = value;
  const { reportViewBinding } = await import("./reportContext");
  expect(reportViewBinding).toBeNull();
  await expect((await import("./api")).apiGet("/quotes")).rejects.toMatchObject({ status: 409 });
  expect(fetch).not.toHaveBeenCalled();
});
it("copies fixed metadata instead of following later window changes", async () => {
  const initial = context.__BRISTLENOSE_REPORT_VIEW__ as { epoch: number; checkpoint: string | null };
  const { apiGet } = await import("./api");
  initial.epoch = 1; initial.checkpoint = checkpoint;
  context.__BRISTLENOSE_REPORT_VIEW__ = { epoch: 1, checkpoint };
  await expect(apiGet("/quotes")).resolves.toEqual({ value: "Data" }); // Still expects original0.
});
it("holds a JSON body which finishes after stop even if headers already matched", async () => {
  let release!: () => void;
  const body = new Promise<unknown>((resolve) => { release = () => resolve({ value: "Late" }); });
  const received = answer(headers("0"));
  let began!: () => void; const started = new Promise<void>((resolve) => { began = resolve; });
  vi.spyOn(received, "json").mockImplementation(() => { began(); return body; });
  vi.mocked(fetch).mockResolvedValueOnce(received);
  const reading = (await import("./api")).apiGet("/quotes");
  const refused = expect(reading).rejects.toMatchObject({ reason: "report_transition_stopped" });
  await started;
  (await import("./reportTransport")).stopReportRequests(); release(); await refused;
});
it("retains legacy/default documents without the explicit view contract", async () => {
  delete context.__BRISTLENOSE_REPORT_VIEW__;
  vi.mocked(fetch).mockResolvedValueOnce(answer());
  await expect((await import("./api")).apiGet("/quotes")).resolves.toEqual({ value: "Data" });
});


it("refuses immutable-view report writes without stopping pinned browsing", async () => {
  context.__BRISTLENOSE_REPORT_VIEW__ = { epoch: 1, checkpoint };
  vi.mocked(fetch).mockResolvedValueOnce(answer(headers("1", checkpoint)));
  const { apiGet, sendPut, createCodebookTag, deleteCodebookTag } = await import("./api");
  const { reportRequestsStopped } = await import("./reportTransport");
  await expect(sendPut("/people", {})).rejects.toMatchObject({ reason: "report_read_only" });
  await expect(createCodebookTag("Code", 1)).rejects.toMatchObject({ reason: "report_read_only" });
  await expect(deleteCodebookTag(1)).rejects.toMatchObject({ reason: "report_read_only" });
  expect(fetch).not.toHaveBeenCalled(); expect(reportRequestsStopped()).toBe(false);
  await expect(apiGet("/quotes")).resolves.toEqual({ value: "Data" });
});

it.each(["text", "moderator"])("rejects a %s body completed after stop", async (kind) => {
  let release!: () => void;
  const body = new Promise<unknown>((resolve) => { release = () => resolve(kind === "text" ? "Late text" : { text: "Late question" }); });
  let began!: () => void; const started = new Promise<void>((resolve) => { began = resolve; });
  const received = answer(headers("0"));
  if (kind === "text") vi.spyOn(received, "text").mockImplementation(() => { began(); return body as Promise<string>; });
  else vi.spyOn(received, "json").mockImplementation(() => { began(); return body; });
  vi.mocked(fetch).mockResolvedValueOnce(received);
  const api = await import("./api");
  const reading = kind === "text" ? api.apiGetText("/subtitles") : api.getModeratorQuestion("q-p1-0");
  const refused = expect(reading).rejects.toMatchObject({ reason: "report_transition_stopped" });
  await started; (await import("./reportTransport")).stopReportRequests(); release(); await refused;
});

it("stops streamed item application even within a chunk after a callback stops the document", async () => {
  const cancelled = vi.fn();
  const chunk = new TextEncoder().encode('event: elaboration\ndata: {"key":"first"}\n\nevent: elaboration\ndata: {"key":"second"}\n\n');
  vi.mocked(fetch).mockResolvedValueOnce(new Response(new ReadableStream({
    start(controller) { controller.enqueue(chunk); }, cancel: cancelled,
  }), { headers: headers("0") }));
  const { stopReportRequests } = await import("./reportTransport");
  const applied: string[] = [];
  await (await import("./api")).streamElaborations((item) => { applied.push(item.key); stopReportRequests(); });
  expect(applied).toEqual(["first"]); expect(cancelled).toHaveBeenCalledOnce();
});


it.each(["matching", "different", "missing"])("treats moderator-question404 as data requiring %s view evidence", async (kind) => {
  const received = new Response(null, { status: 404, headers: kind === "matching" ? headers("0")
    : kind === "different" ? headers("1", checkpoint) : {} });
  vi.mocked(fetch).mockResolvedValueOnce(received);
  const { getModeratorQuestion } = await import("./api");
  if (kind === "matching") await expect(getModeratorQuestion("q-p1-0")).resolves.toBeNull();
  else {
    await expect(getModeratorQuestion("q-p1-0")).rejects.toMatchObject({ reason: "report_view_changed" });
    expect((await import("./reportTransport")).reportRequestsStopped()).toBe(true);
  }
});


it("cancels an unread mismatched response instead of leaving its stream open", async () => {
  const cancelled = vi.fn();
  vi.mocked(fetch).mockResolvedValueOnce(new Response(new ReadableStream({ cancel: cancelled }), { headers: headers("1", checkpoint) }));
  await expect((await import("./api")).apiGet("/quotes")).rejects.toMatchObject({ reason: "report_view_changed" });
  expect(cancelled).toHaveBeenCalledOnce();
});
