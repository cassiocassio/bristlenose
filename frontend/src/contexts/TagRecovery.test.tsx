import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
vi.hoisted(() => {
  (window as unknown as Record<string, unknown>).__BRISTLENOSE_REPORT_GENERATION__ = "e44127a3-604e-41ec-a6c5-22cebb3c67f9";
});
import { QuoteGroup } from "../islands/QuoteGroup";
import { useQuoteCards } from "../islands/quoteCardHost";
import { captureFieldCommit, installReportDraftCapture } from "../utils/reportDrafts";
import type { QuoteResponse, TagResponse } from "../utils/types";
import { FocusProvider } from "./FocusContext";
import { getUndoState, resetUndoStore, undo } from "./UndoStore";
import { addTagToQuotes, getQuotesSnapshot, initFromQuotes, resetStore, useQuotesStore } from "./QuotesContext";

type Draft = { field: string; revision: string; text: string };
type Delta = { add?: string[]; remove?: string[] };
let active: Map<string, Draft>;
let versions: Map<string, string>;
let models: Record<string, Delta>[];
let serverTags: Map<string, Set<string>>;
let quotes: QuoteResponse[];
let mode: "ok" | "partial" | "invalid" | "undo-failed";
let journalFailed: boolean;
let stop: () => void;
let serial = 500;
let beforeModel: ((body: Record<string, Delta>) => Promise<void>) | undefined;
let beforeDelete: (() => Promise<void>) | undefined;
let failedIntent: (() => void) | undefined;
const response = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
const tag: TagResponse = { name: "Research code", codebook_group: "Uncategorised", colour_set: "", colour_index: 0, source: "human" };
const makeQuote = (): QuoteResponse => ({ dom_id: `q-p1-${++serial}`, text: `Synthetic quote ${serial}`,
  verbatim_excerpt: "Synthetic", participant_id: "p1", session_id: "s1", speaker_name: "Synthetic person",
  start_timecode: serial, end_timecode: serial + 2, sentiment: null, intensity: 1, researcher_context: null,
  quote_type: "section", topic_label: "Synthetic", is_starred: false, is_hidden: false, edited_text: null,
  tags: [], deleted_badges: [], proposed_tags: [], segment_index: 0 });

beforeEach(() => {
  active = new Map(); versions = new Map(); models = []; serverTags = new Map(); mode = "ok";
  journalFailed = false; beforeModel = undefined; beforeDelete = undefined; failedIntent = undefined;
  quotes = [makeQuote(), makeQuote()]; resetStore(); resetUndoStore(); initFromQuotes(quotes);
  stop = installReportDraftCapture(vi.fn());
  vi.stubGlobal("fetch", vi.fn(async (url: unknown, init: RequestInit = {}) => {
    if (String(url) === "/api/workspace/drafts") {
      const body = JSON.parse(init.body as string);
      if (init.method === "PUT") {
        if (journalFailed) { failedIntent?.(); return response({}, 503); }
        const draft = body.draft as Draft; const prior = active.get(draft.field);
        if (prior?.revision === draft.revision) return response({ revision: draft.revision });
        if (!prior && versions.get(draft.field) === draft.revision) return response({}, 409);
        if ((versions.get(draft.field) ?? null) !== body.expected_revision) return response({}, 409);
        active.set(draft.field, draft); versions.set(draft.field, draft.revision);
        return response({ revision: draft.revision });
      }
      const removed = active.get(body.field)?.revision === body.revision;
      if (removed) active.delete(body.field);
      await beforeDelete?.();
      return response({ removed });
    }
    if (init.method === "PATCH" && String(url).endsWith("/tags")) {
      const body = JSON.parse(init.body as string) as Record<string, Delta>; models.push(body);
      await beforeModel?.(body);
      if (mode === "undo-failed" && Object.values(body).some((delta) => delta.remove)) return response({}, 503);
      const unresolved = mode === "partial" ? [quotes[1].dom_id] : [];
      for (const [id, delta] of Object.entries(body)) {
        if (unresolved.includes(id)) continue;
        const names = serverTags.get(id) ?? new Set<string>();
        delta.add?.forEach((name) => names.add(name)); delta.remove?.forEach((name) => names.delete(name));
        serverTags.set(id, names);
      }
      return response(mode === "invalid" ? {} : { status: "ok", unresolved });
    }
    return response({}, 404);
  }));
});
afterEach(() => { cleanup(); stop(); resetStore(); resetUndoStore(); vi.unstubAllGlobals(); });

function SharedCards() {
  const store = useQuotesStore();
  const { renderCard } = useQuoteCards({ store, byId: new Map(quotes.map((q) => [q.dom_id, q])), failed: false,
    loaded: true, hasModerator: false, vocabulary: [], groupedVocabulary: [], tagInfo: {} }, quotes.map((q) => q.dom_id));
  return <>{quotes.map((quote) => <div key={quote.dom_id}>{renderCard(quote)}</div>)}</>;
}
function Cards({ shared = false }: { shared?: boolean }) {
  return <MemoryRouter><FocusProvider>{shared ? <SharedCards />
    : <QuoteGroup anchor="test" editKeyBase="section-cluster-1" label="Synthetic group" description=""
      itemType="section" quotes={quotes} tagVocabulary={[]} hasMedia={false} hasModerator={false} />}</FocusProvider></MemoryRouter>;
}
async function typeTag(text: string): Promise<HTMLInputElement> {
  fireEvent.click(screen.getByTestId(`bn-quote-${quotes[0].dom_id}-add-tag`));
  const input = document.querySelector<HTMLInputElement>(".tag-input")!;
  fireEvent.change(input, { target: { value: text } });
  await waitFor(() => expect(active.get(input.dataset.editKey!)?.text).toBe(text));
  return input;
}
function committed(name = tag.name) {
  const result = captureFieldCommit(`quote:${quotes[0].dom_id}:tag-input:${crypto.randomUUID()}`, "", name);
  if (!result) throw new Error("Workspace commit missing");
  return result;
}

it.each([false, true])("protects actual quote tag input through parent shared=%s", async (shared) => {
  render(<Cards shared={shared} />);
  const input = await typeTag(tag.name);
  fireEvent.keyDown(input, { key: "Enter" });
  await waitFor(() => expect(models).toHaveLength(1));
  await waitFor(() => expect(active.size).toBe(0));
  expect(models[0]).toEqual({ [quotes[0].dom_id]: { add: [tag.name] } });
  expect(getQuotesSnapshot().tags[quotes[0].dom_id]?.[0]?.name).toBe(tag.name);
});

it("freezes selected targets before recovery waits and retains partial placement text", async () => {
  mode = "partial";
  const selected = quotes.map((quote) => quote.dom_id);
  const recovery = committed();
  act(() => addTagToQuotes(selected, tag, true, recovery));
  selected.splice(0, selected.length, "different-selection");
  await waitFor(() => expect(models).toHaveLength(1));
  await waitFor(() => expect(getQuotesSnapshot().tags[quotes[1].dom_id] ?? []).toHaveLength(0));
  expect(Object.keys(models[0])).toEqual(quotes.map((quote) => quote.dom_id));
  expect(getQuotesSnapshot().tags[quotes[0].dom_id]?.[0]?.name).toBe(tag.name);
  expect(active.get(recovery.field)?.text).toBe(tag.name);
  expect([...active.keys()].some((field) => field.startsWith(`${recovery.field}:save:`))).toBe(true);
});

it("keeps text and rolls back optimistic tag after an invalid200 receipt", async () => {
  mode = "invalid";
  const recovery = committed(); act(() => addTagToQuotes([quotes[0].dom_id], tag, true, recovery));
  await waitFor(() => expect(models).toHaveLength(1));
  await waitFor(() => expect(getQuotesSnapshot().tags[quotes[0].dom_id] ?? []).toHaveLength(0));
  expect(serverTags.get(quotes[0].dom_id)?.has(tag.name)).toBe(true); // It may have committed.
  expect(active.size).toBe(2); // Unknown ACK is not permission to clear or replay.
});

it("keeps failed undo behind forward recovery cleanup and restores confirmed tag", async () => {
  mode = "undo-failed";
  let release!: () => void; const gate = new Promise<void>((resolve) => { release = resolve; });
  let started!: () => void; const began = new Promise<void>((resolve) => { started = resolve; });
  let blocked = false;
  beforeDelete = async () => { if (!blocked) { blocked = true; started(); await gate; } };
  act(() => addTagToQuotes([quotes[0].dom_id], tag, true, committed()));
  await began;
  const undone = undo(); const rejected = expect(undone).resolves.toBe(false);
  await new Promise((resolve) => setTimeout(resolve, 0));
  expect(models).toHaveLength(1);
  release(); await rejected;
  await waitFor(() => expect(getQuotesSnapshot().tags[quotes[0].dom_id]?.[0]?.name).toBe(tag.name));
  expect(serverTags.get(quotes[0].dom_id)?.has(tag.name)).toBe(true);
  expect(getUndoState().canUndo).toBe(true);
});

it("does not let preflight refusal release later writes ahead of an earlier blocked write", async () => {
  let release!: () => void; const gate = new Promise<void>((resolve) => { release = resolve; });
  let started!: () => void; const began = new Promise<void>((resolve) => { started = resolve; });
  let blocked = false;
  beforeModel = async () => { if (!blocked) { blocked = true; started(); await gate; } };
  act(() => addTagToQuotes([quotes[0].dom_id], { ...tag, name: "A" })); await began;
  const recovery = committed("B");
  await waitFor(() => expect(active.get(recovery.field)?.text).toBe("B"));
  journalFailed = true;
  let refused!: () => void; const refusedPreflight = new Promise<void>((resolve) => { refused = resolve; });
  failedIntent = refused;
  act(() => addTagToQuotes([quotes[0].dom_id], { ...tag, name: "B" }, true, recovery));
  await refusedPreflight;
  act(() => addTagToQuotes([quotes[0].dom_id], { ...tag, name: "C" }));
  await new Promise((resolve) => setTimeout(resolve, 0));
  expect(models).toHaveLength(1);
  journalFailed = false; release();
  await waitFor(() => expect(models).toHaveLength(2));
  await waitFor(() => expect(getQuotesSnapshot().tags[quotes[0].dom_id]?.map((value) => value.name)).toEqual(["A", "C"]));
  expect(models.map((body) => Object.values(body)[0].add)).toEqual([["A"], ["C"]]);
  expect(active.get(recovery.field)?.text).toBe("B");
});

it("clears a confirmed duplicate no-op without another assignment", async () => {
  quotes[0].tags = [tag]; initFromQuotes(quotes);
  const recovery = committed(); act(() => addTagToQuotes([quotes[0].dom_id], tag, true, recovery));
  await waitFor(() => expect(vi.mocked(fetch).mock.calls.some(([url, init]) => String(url) === "/api/workspace/drafts"
    && init?.method === "DELETE" && JSON.parse(init.body as string).field === recovery.field)).toBe(true));
  expect(active.size).toBe(0); expect(models).toEqual([]);
});


it("retains a typed duplicate whose optimistic original assignment is still unanswered", async () => {
  mode = "invalid";
  let release!: () => void; const gate = new Promise<void>((resolve) => { release = resolve; });
  let started!: () => void; const began = new Promise<void>((resolve) => { started = resolve; });
  beforeModel = async () => { started(); await gate; };
  act(() => addTagToQuotes([quotes[0].dom_id], tag)); await began;
  const recovery = committed(); act(() => addTagToQuotes([quotes[0].dom_id], tag, true, recovery));
  await waitFor(() => expect(active.get(recovery.field)?.text).toBe(tag.name));
  release();
  await waitFor(() => expect(getQuotesSnapshot().tags[quotes[0].dom_id] ?? []).toHaveLength(0));
  expect(active.get(recovery.field)?.text).toBe(tag.name);
  expect(models).toHaveLength(1); // No recovery replay or optimistic no-op clearance.
});


it("refocusing before blur commits keeps the newer text and recovery", async () => {
  render(<Cards />);
  const input = await typeTag("Earlier code");
  const field = input.dataset.editKey!;
  vi.useFakeTimers();
  fireEvent.blur(input);
  fireEvent.focus(input);
  fireEvent.change(input, { target: { value: "Newer code" } });
  await act(async () => { await vi.advanceTimersByTimeAsync(200); });
  expect(input.value).toBe("Newer code");
  expect(input.isConnected).toBe(true);
  expect(models).toEqual([]);
  expect(active.get(field)?.text).toBe("Newer code");
  vi.useRealTimers();
});


it("refuses a mixed new gesture while one selected target has an unanswered duplicate", async () => {
  mode = "invalid";
  let release!: () => void; const gate = new Promise<void>((resolve) => { release = resolve; });
  let started!: () => void; const began = new Promise<void>((resolve) => { started = resolve; });
  beforeModel = async () => { started(); await gate; };
  act(() => addTagToQuotes([quotes[0].dom_id], tag)); await began;
  const recovery = committed();
  act(() => addTagToQuotes(quotes.map((q) => q.dom_id), tag, true, recovery));
  await waitFor(() => expect(active.get(recovery.field)?.text).toBe(tag.name));
  expect(getQuotesSnapshot().tags[quotes[1].dom_id] ?? []).toHaveLength(0);
  release();
  await waitFor(() => expect(getQuotesSnapshot().tags[quotes[0].dom_id] ?? []).toHaveLength(0));
  expect(models).toHaveLength(1);
  expect(active.get(recovery.field)?.text).toBe(tag.name);
});
