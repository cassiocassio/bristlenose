import { afterEach, beforeEach, expect, it, vi } from "vitest";
import contract from "../../../tests/fixtures/workspace-recovery-contract.json";
const reportWindow = window as unknown as Record<string, unknown>;
const generation = "e44127a3-604e-41ec-a6c5-22cebb3c67f9";
const response = (value: unknown, status = 200) => new Response(JSON.stringify(value), {
  status, headers: { "Content-Type": "application/json; charset=utf-8" },
});
const fixture = () => JSON.parse(JSON.stringify(contract)) as typeof contract;
beforeEach(() => {
  vi.resetModules(); reportWindow.__BRISTLENOSE_REPORT_GENERATION__ = generation;
  reportWindow.__BRISTLENOSE_AUTH_TOKEN__ = "synthetic-recovery-token";
  vi.stubGlobal("fetch", vi.fn(async () => response(contract)));
});
afterEach(() => {
  delete reportWindow.__BRISTLENOSE_REPORT_GENERATION__; delete reportWindow.__BRISTLENOSE_AUTH_TOKEN__;
  vi.unstubAllGlobals(); vi.useRealTimers();
});

it("reads the actual server restart contract without adopting, filtering or collapsing older records", async () => {
  const { readReportRecovery } = await import("./reportRecovery");
  const recovery = await readReportRecovery();
  expect(recovery).toEqual({ requestGeneration: generation, drafts: contract.drafts });
  expect(recovery?.drafts[0].text).toBe(recovery?.drafts[1].text); // Raw buffer and intent remain distinct.
  expect(Object.isFrozen(recovery)).toBe(true); expect(Object.isFrozen(recovery?.drafts)).toBe(true);
  expect(recovery?.drafts.every(Object.isFrozen)).toBe(true);
  expect(fetch).toHaveBeenCalledWith("/api/workspace/drafts", expect.objectContaining({
    method: "GET", cache: "no-store", redirect: "error",
    headers: { Authorization: "Bearer synthetic-recovery-token", "X-Bristlenose-Report-Generation": generation },
  }));
  expect((await import("./reportDrafts")).hasPendingReportDrafts()).toBe(false);
});

it("makes no recovery request in an ordinary/export document", async () => {
  delete reportWindow.__BRISTLENOSE_REPORT_GENERATION__;
  const { readReportRecovery } = await import("./reportRecovery");
  await expect(readReportRecovery()).resolves.toBeUndefined(); expect(fetch).not.toHaveBeenCalled();
});
it("distinguishes a validated empty journal from a failed read", async () => {
  vi.mocked(fetch).mockResolvedValueOnce(response({ drafts: [] })).mockResolvedValueOnce(response({}, 503));
  const { readReportRecovery } = await import("./reportRecovery");
  await expect(readReportRecovery()).resolves.toMatchObject({ drafts: [] });
  await expect(readReportRecovery()).rejects.toMatchObject({ status: 503, reason: "workspace_recovery_unavailable" });
});
it.each([206, 401, 409, 503])("does not call HTTP%s an empty journal or expose its body", async (status) => {
  vi.mocked(fetch).mockResolvedValueOnce(response({ detail: "PARTICIPANT-PRIVATE-TEXT", drafts: [] }, status));
  const { readReportRecovery } = await import("./reportRecovery");
  await expect(readReportRecovery()).rejects.toMatchObject({ status, message: "Recovery storage could not be checked" });
});
it.each([null, [], {}, { drafts: null }, { drafts: [], extra: true }, { drafts: [null] }])(
  "refuses malformed envelope %j", async (value) => {
    vi.mocked(fetch).mockResolvedValueOnce(response(value));
    await expect((await import("./reportRecovery")).readReportRecovery()).rejects.toMatchObject({ reason: "workspace_recovery_invalid" });
  },
);
it.each(["document_id", "generation", "revision", "field", "original", "text"] as const)("validates required field %s", async (field) => {
  const data = fixture(); delete (data.drafts[0] as unknown as Record<string, unknown>)[field];
  vi.mocked(fetch).mockResolvedValueOnce(response(data));
  await expect((await import("./reportRecovery")).readReportRecovery()).rejects.toThrow("Recovery response invalid");
});
it.each(["UPPERCASE", "non-uuid", "12345678123412341234123456789012"])("refuses noncanonical UUID %s", async (id) => {
  const data = fixture(); data.drafts[0].revision = id;
  vi.mocked(fetch).mockResolvedValueOnce(response(data));
  await expect((await import("./reportRecovery")).readReportRecovery()).rejects.toThrow("invalid");
});
it.each(["duplicate", "extra-key", "too-many", "empty-field", "long-field", "long-text", "surrogate"])("refuses %s records", async (fault) => {
  const data = fixture();
  if (fault === "duplicate") data.drafts.push({ ...data.drafts[0], revision: data.drafts[1].revision });
  if (fault === "extra-key") Object.assign(data.drafts[0], { participant: "PARTICIPANT-PRIVATE-TEXT" });
  if (fault === "too-many") data.drafts = Array.from({ length: 129 }, (_, i) => ({ ...data.drafts[0], field: `field${i}` }));
  if (fault === "empty-field") data.drafts[0].field = "";
  if (fault === "long-field") data.drafts[0].field = "😀".repeat(257);
  if (fault === "long-text") data.drafts[0].text = "a".repeat(65537);
  if (fault === "surrogate") data.drafts[0].text = "\ud800";
  vi.mocked(fetch).mockResolvedValueOnce(response(data));
  const failure = await (await import("./reportRecovery")).readReportRecovery().catch((error: unknown) => error);
  expect(failure).toMatchObject({ message: "Recovery response invalid" });
  expect(String(failure)).not.toContain("PARTICIPANT-PRIVATE-TEXT");
});
it("uses Python codepoint bounds for complete non-BMP text", async () => {
  const data = fixture(); data.drafts[0].field = "😀".repeat(256); data.drafts[0].text = "😀".repeat(65536);
  vi.mocked(fetch).mockResolvedValueOnce(response(data));
  await expect((await import("./reportRecovery")).readReportRecovery()).resolves.toMatchObject({ drafts: data.drafts });
});
it("decodes UTF8 correctly when multibyte characters cross stream chunks", async () => {
  const bytes = new TextEncoder().encode(JSON.stringify(contract));
  vi.mocked(fetch).mockResolvedValueOnce(new Response(new ReadableStream({ start(controller) {
    for (let i = 0; i < bytes.length; i += 7) controller.enqueue(bytes.slice(i, i + 7));
    controller.close();
  } }), { headers: { "Content-Type": "application/json" } }));
  await expect((await import("./reportRecovery")).readReportRecovery()).resolves.toMatchObject({ drafts: contract.drafts });
});
it.each(["bad-json", "bad-utf8", "wrong-type"])("refuses %s without returning partial records", async (fault) => {
  const body = fault === "bad-json" ? '{"drafts":[' : fault === "bad-utf8" ? new Uint8Array([0xff, 0xfe]) : JSON.stringify(contract);
  vi.mocked(fetch).mockResolvedValueOnce(new Response(body, { headers: { "Content-Type": fault === "wrong-type" ? "text/html" : "application/json" } }));
  await expect((await import("./reportRecovery")).readReportRecovery()).rejects.toThrow("invalid");
});
it("bounds decompressed bytes and cancels unread oversized response", async () => {
  const cancelled = vi.fn();
  vi.mocked(fetch).mockResolvedValueOnce(new Response(new ReadableStream({
    start(controller) { controller.enqueue(new Uint8Array(1048577)); }, cancel: cancelled,
  }), { headers: { "Content-Type": "application/json" } }));
  await expect((await import("./reportRecovery")).readReportRecovery()).rejects.toThrow("invalid");
  expect(cancelled).toHaveBeenCalledOnce();
});
it("accepts an exactly bounded complete response", async () => {
  const json = JSON.stringify({ drafts: [] });
  vi.mocked(fetch).mockResolvedValueOnce(new Response(json + " ".repeat(1048576 - json.length), { headers: { "Content-Type": "application/json" } }));
  await expect((await import("./reportRecovery")).readReportRecovery()).resolves.toMatchObject({ drafts: [] });
});
it("bounds a stalled response body with the request abort signal", async () => {
  vi.useFakeTimers();
  vi.mocked(fetch).mockImplementationOnce(async (_url, init) => new Response(new ReadableStream({ start(controller) {
    init!.signal!.addEventListener("abort", () => controller.error(new DOMException("Aborted", "AbortError")), { once: true });
  } }), { headers: { "Content-Type": "application/json" } }));
  const { readReportRecovery } = await import("./reportRecovery");
  const pending = readReportRecovery(); const refused = expect(pending).rejects.toThrow("invalid");
  await vi.advanceTimersByTimeAsync(10000); await refused;
});

it("discovers earlier document text after a module/document restart without adopting it", async () => {
  const stored = new Map<string, typeof contract.drafts[number]>();
  vi.mocked(fetch).mockImplementation(async (_url, init) => {
    if (init?.method === "GET") return response({ drafts: [...stored.values()] });
    const body = JSON.parse(init!.body as string);
    stored.set(body.draft.field, body.draft);
    return response({ revision: body.draft.revision });
  });
  const oldDocument = await import("./reportDrafts");
  await oldDocument.captureReportDraft("q-p1-0:text", "Before", "Retained after reload");
  const old = [...stored.values()][0];
  vi.resetModules();
  const nextGeneration = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa";
  reportWindow.__BRISTLENOSE_REPORT_GENERATION__ = nextGeneration;
  vi.mocked(fetch).mockClear();
  const nextDocument = await import("./reportDrafts");
  const next = await (await import("./reportRecovery")).readReportRecovery();
  expect(next?.requestGeneration).toBe(nextGeneration);
  expect(next?.drafts).toEqual([old]);
  expect(nextDocument.hasPendingReportDrafts()).toBe(false); // Inspection is not replay/adoption.
  expect((await nextDocument.flushReportDrafts())?.documentId).not.toBe(old.document_id);
  expect(vi.mocked(fetch).mock.calls.every(([, init]) => init?.method === "GET")).toBe(true);
  expect(new Headers(vi.mocked(fetch).mock.calls[0][1]?.headers).get("X-Bristlenose-Report-Generation")).toBe(nextGeneration);
});

it("continues discovery after report transport stops and tests exact current flush coverage", async () => {
  const stored = new Map<string, typeof contract.drafts[number]>();
  vi.mocked(fetch).mockImplementation(async (_url, init) => {
    if (init?.method === "GET") return response({ drafts: [...stored.values()] });
    const body = JSON.parse(init!.body as string);
    stored.set(body.draft.field, body.draft);
    return response({ revision: body.draft.revision });
  });
  const drafts = await import("./reportDrafts");
  await drafts.captureReportDraft("q-p1-0:text", "Before", "Current buffer");
  const receipt = await drafts.flushReportDrafts();
  (await import("./reportTransport")).stopReportRequests();
  const { readReportRecovery, recoveryCoversReportFlush } = await import("./reportRecovery");
  const found = await readReportRecovery();
  expect(recoveryCoversReportFlush(found, receipt)).toBe(true);
  expect(recoveryCoversReportFlush(undefined, receipt)).toBe(false);
  expect(recoveryCoversReportFlush(found, undefined)).toBe(false);
  for (const field of ["document_id", "generation", "field", "revision"] as const) {
    const wrong = { ...found!, drafts: found!.drafts.map((draft) => ({ ...draft, [field]: "mismatch" })) };
    expect(recoveryCoversReportFlush(wrong, receipt)).toBe(false);
  }
  await drafts.captureReportDraft("q-p1-0:text", "Before", "Later typing");
  expect(recoveryCoversReportFlush(found, await drafts.flushReportDrafts())).toBe(false);
  expect(drafts.isReportDraftFlushCurrent(receipt)).toBe(false);
});


it.each(["envelope", "record", "escaped-key", "discarded-nested"])("rejects raw duplicate %s members instead of losing earlier text", async (fault) => {
  const record = JSON.stringify(contract.drafts[0]);
  let raw = `{"drafts":[${record}],"drafts":[]}`;
  if (fault === "record") raw = `{"drafts":[${record.slice(0, -1)},"text":"replacement"}]}`;
  if (fault === "escaped-key") raw = `{"drafts":[${record}],"\\u0064rafts":[]}`;
  if (fault === "discarded-nested") raw = `{"drafts":[${record.slice(0, -1)},"text":{"nested":{"private":"lost"}},"text":"replacement"}]}`;
  vi.mocked(fetch).mockResolvedValueOnce(new Response(raw, { headers: { "Content-Type": "application/json" } }));
  await expect((await import("./reportRecovery")).readReportRecovery()).rejects.toThrow("invalid");
});
it("does not confuse quotes, braces and key-like text inside a recovered string with members", async () => {
  const data = fixture();
  data.drafts[0].text = 'Literal {"drafts":[],"drafts":[]} and slash \\ and quote "';
  vi.mocked(fetch).mockResolvedValueOnce(response(data));
  await expect((await import("./reportRecovery")).readReportRecovery()).resolves.toMatchObject({ drafts: data.drafts });
});
