import { afterEach, beforeEach, expect, it, vi } from "vitest";

const reportWindow = window as unknown as Record<string, unknown>;
type Draft = { field: string; original: string; text: string; revision: string };
let active: Map<string, Draft>;
let versions: Map<string, string>;
let dispose: (() => void) | undefined;
let failing: boolean;
let holdPut: (() => Promise<void>) | undefined;
function answer(body: unknown, status = 200) { return new Response(JSON.stringify(body), { status }); }
beforeEach(() => {
  vi.resetModules();
  reportWindow.__BRISTLENOSE_REPORT_GENERATION__ = "e44127a3-604e-41ec-a6c5-22cebb3c67f9";
  active = new Map(); versions = new Map(); failing = false; holdPut = undefined;
  vi.stubGlobal("fetch", vi.fn(async (url: unknown, init?: RequestInit) => {
    expect(url).toBe("/api/workspace/drafts");
    if (failing) return answer({}, 503);
    const body = JSON.parse(init!.body as string);
    if (init?.method === "PUT") {
      await holdPut?.();
      const draft = body.draft as Draft;
      if (active.get(draft.field)?.revision === draft.revision) return answer({ revision: draft.revision });
      if ((versions.get(draft.field) ?? null) !== body.expected_revision) return answer({}, 409);
      active.set(draft.field, draft); versions.set(draft.field, draft.revision);
      return answer({ revision: draft.revision });
    }
    const removed = active.get(body.field)?.revision === body.revision;
    if (removed) active.delete(body.field);
    return answer({ removed });
  }));
});
afterEach(() => {
  dispose?.(); dispose = undefined; document.body.replaceChildren();
  delete reportWindow.__BRISTLENOSE_REPORT_GENERATION__; vi.unstubAllGlobals(); vi.useRealTimers();
});
async function setup() {
  const drafts = await import("./reportDrafts");
  dispose = drafts.installReportDraftCapture(vi.fn());
  return drafts;
}
function editor(kind: "input" | "textarea" | "contenteditable" = "contenteditable", field = "quote:text") {
  const root = document.createElement("div"); document.body.append(root);
  const element = kind === "contenteditable" ? document.createElement("span") : document.createElement(kind);
  element.dataset.editKey = field;
  if (kind === "contenteditable") { element.setAttribute("contenteditable", "true"); element.tabIndex = 0; }
  setValue(element, "Before"); root.append(element);
  element.dispatchEvent(new FocusEvent("focusin", { bubbles: true }));
  return { root, element };
}
function setValue(element: HTMLElement, text: string) {
  if (element instanceof HTMLInputElement || element instanceof HTMLTextAreaElement) element.value = text;
  else element.textContent = text;
}

it.each(["input", "textarea", "contenteditable"] as const)("captures final %s DOM text without an input event", async (kind) => {
  const drafts = await setup(); const { root, element } = editor(kind);
  setValue(element, "Last visible keystroke");
  const result = drafts.stopAndFlushReportEditors(root);
  expect((await import("./reportTransport")).reportRequestsStopped()).toBe(true);
  const receipt = await result;
  expect(active.get("quote:text")).toMatchObject({ original: "Before", text: "Last visible keystroke" });
  expect(drafts.isReportEditorFlushCurrent(receipt)).toBe(true);
  expect(element instanceof HTMLInputElement || element instanceof HTMLTextAreaElement ? element.readOnly
    : element.getAttribute("contenteditable") === "false").toBe(true);
});

it("refuses unknown editors and baselines while preserving their visible text", async () => {
  const drafts = await setup(); const { root, element } = editor("input");
  setValue(element, "Known buffer");
  const unknown = document.createElement("textarea"); unknown.value = "Unregistered text"; root.append(unknown);
  await expect(drafts.stopAndFlushReportEditors(root)).rejects.toMatchObject({ reason: "report_editor_unsettled" });
  expect(active.get("quote:text")?.text).toBe("Known buffer");
  expect(unknown.value).toBe("Unregistered text"); expect(unknown.readOnly).toBe(true);
});

it("refuses a keyed field with neither focus baseline nor captured original", async () => {
  const drafts = await setup();
  const root = document.createElement("div"); document.body.append(root);
  const input = document.createElement("input"); input.dataset.editKey = "unproven"; input.value = "Unknown original"; root.append(input);
  await expect(drafts.stopAndFlushReportEditors(root)).rejects.toThrow("incomplete");
  expect(active.size).toBe(0); expect(input.value).toBe("Unknown original");
});

it("refuses ambiguous duplicate field identities without overwriting either with the other", async () => {
  const drafts = await setup(); const { root, element } = editor("input");
  setValue(element, "First buffer");
  const second = element.cloneNode() as HTMLInputElement; second.value = "Other buffer"; root.append(second);
  second.dispatchEvent(new FocusEvent("focusin", { bubbles: true }));
  await expect(drafts.stopAndFlushReportEditors(root)).rejects.toThrow("incomplete");
  expect(active.size).toBe(0); expect((element as HTMLInputElement).value).toBe("First buffer");
  expect(second.value).toBe("Other buffer");
});

it("persists provisional composition but refuses final proof until end events settle", async () => {
  const drafts = await setup(); const { root, element } = editor("input");
  element.dispatchEvent(new CompositionEvent("compositionstart", { bubbles: true }));
  setValue(element, "Provisional IME");
  await expect(drafts.stopAndFlushReportEditors(root)).rejects.toThrow("incomplete");
  expect((element as HTMLInputElement).readOnly).toBe(false);
  expect(active.get("quote:text")?.text).toBe("Provisional IME");
  element.dispatchEvent(new CompositionEvent("compositionend", { bubbles: true }));
  setValue(element, "Final IME");
  await expect(drafts.stopAndFlushReportEditors(root)).rejects.toThrow("incomplete");
  await new Promise((resolve) => setTimeout(resolve, 0));
  const receipt = await drafts.stopAndFlushReportEditors(root);
  expect(active.get("quote:text")?.text).toBe("Final IME");
  expect(drafts.isReportEditorFlushCurrent(receipt)).toBe(true);
});

it("blocks edit/blur handlers but leaves copy and selection events alone", async () => {
  const drafts = await setup(); const { root, element } = editor("input"); setValue(element, "Keep me");
  const commit = vi.fn(); element.addEventListener("blur", commit); element.addEventListener("keydown", commit);
  await drafts.stopAndFlushReportEditors(root);
  element.dispatchEvent(new FocusEvent("blur", { bubbles: false }));
  element.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true }));
  expect(commit).not.toHaveBeenCalled();
  const inserting = new InputEvent("beforeinput", { bubbles: true, cancelable: true }); element.dispatchEvent(inserting);
  expect(inserting.defaultPrevented).toBe(true);
  const copied = new Event("copy", { bubbles: true, cancelable: true }); element.dispatchEvent(copied);
  expect(copied.defaultPrevented).toBe(false);
  const selecting = new Event("select", { bubbles: true, cancelable: true }); element.dispatchEvent(selecting);
  expect(selecting.defaultPrevented).toBe(false);
});

it("late cancel, stale capture and cleanup cannot erase final text or dispatch a save", async () => {
  const drafts = await setup(); const { root, element } = editor("input"); setValue(element, "Final buffer");
  const receipt = await drafts.stopAndFlushReportEditors(root);
  drafts.discardReportDraft("quote:text");
  await drafts.captureReportDraft("quote:text", "Before", "Old timer text");
  expect(drafts.captureFieldCommit("quote:text", "Before", "Old timer text")).toBeUndefined();
  const write = vi.fn(async () => undefined);
  await expect(drafts.preserveFieldDraft("quote:text", "Old timer text", write)).rejects.toMatchObject({ reason: "report_editor_unsettled" });
  expect(write).not.toHaveBeenCalled();
  expect(active.get("quote:text")?.text).toBe("Final buffer");
  expect(drafts.isReportEditorFlushCurrent(receipt)).toBe(true);
});

it.each(["value", "new-editor", "replaced-root"])("rejects final proof when %s changes during persistence", async (change) => {
  const drafts = await setup(); const { root, element } = editor("input"); setValue(element, "Captured");
  let release!: () => void; const blocked = new Promise<void>((resolve) => { release = resolve; });
  let began!: () => void; const started = new Promise<void>((resolve) => { began = resolve; });
  holdPut = () => { began(); return blocked; };
  const result = drafts.stopAndFlushReportEditors(root); const refused = expect(result).rejects.toThrow("changed");
  await started;
  if (change === "value") setValue(element, "Changed without event");
  else if (change === "new-editor") root.append(document.createElement("input"));
  else root.replaceWith(document.createElement("div"));
  release(); await refused;
});

it("invalidates successful evidence if the DOM changes before its point of use", async () => {
  const drafts = await setup(); const { root, element } = editor("input"); setValue(element, "Captured");
  const receipt = await drafts.stopAndFlushReportEditors(root);
  setValue(element, "Later DOM");
  expect(drafts.isReportEditorFlushCurrent(receipt)).toBe(false);
});

it("retries failed private persistence without unlocking or changing final text", async () => {
  const drafts = await setup(); const { root, element } = editor("input"); setValue(element, "Retained RAM");
  failing = true;
  await expect(drafts.stopAndFlushReportEditors(root)).rejects.toMatchObject({ status: 503 });
  expect((element as HTMLInputElement).readOnly).toBe(true);
  failing = false;
  const receipt = await drafts.stopAndFlushReportEditors(root);
  expect(active.get("quote:text")?.text).toBe("Retained RAM");
  expect(drafts.isReportEditorFlushCurrent(receipt)).toBe(true);
});

it("does not freeze ordinary documents", async () => {
  delete reportWindow.__BRISTLENOSE_REPORT_GENERATION__;
  const drafts = await setup(); const { root, element } = editor("input");
  await expect(drafts.stopAndFlushReportEditors(root)).resolves.toBeUndefined();
  expect((element as HTMLInputElement).readOnly).toBe(false); expect(fetch).not.toHaveBeenCalled();
});


it("includes known portaled editors outside the report root", async () => {
  const drafts = await setup(); const { root, element } = editor("input"); setValue(element, "Report text");
  const portal = editor("textarea", "person:rename"); setValue(portal.element, "Portal name");
  const receipt = await drafts.stopAndFlushReportEditors(root);
  expect(active.get("quote:text")?.text).toBe("Report text");
  expect(active.get("person:rename")?.text).toBe("Portal name");
  expect((portal.element as HTMLTextAreaElement).readOnly).toBe(true);
  expect(drafts.isReportEditorFlushCurrent(receipt)).toBe(true);
});
it("refuses an unknown portal rather than trusting a smaller report root", async () => {
  const drafts = await setup(); const { root } = editor("input");
  const portal = document.createElement("input"); portal.value = "Untracked portal"; document.body.append(portal);
  await expect(drafts.stopAndFlushReportEditors(root)).rejects.toThrow("incomplete");
  expect(portal.readOnly).toBe(true); expect(portal.value).toBe("Untracked portal");
});


it("accepts an explicitly declared original for an enrolled unfocused input", async () => {
  const drafts = await setup();
  const root = document.createElement("div"); document.body.append(root);
  const input = document.createElement("input"); input.dataset.editKey = "new-person";
  input.dataset.editOriginal = ""; input.value = "Visible unfinished name"; root.append(input);
  const receipt = await drafts.stopAndFlushReportEditors(root);
  expect(active.get("new-person")).toMatchObject({ original: "", text: "Visible unfinished name" });
  expect(drafts.isReportEditorFlushCurrent(receipt)).toBe(true);
});

it("lets a real pre-stop save ACK clear its intent without clearing newer final DOM text", async () => {
  const drafts = await setup(); const { root, element } = editor("input");
  setValue(element, "Saved A"); await drafts.captureReportDraft("quote:text", "Before", "Saved A");
  const journal = vi.mocked(fetch).getMockImplementation()!;
  let release!: () => void;
  const ack = new Promise<Response>((resolve) => { release = () => resolve(answer({ status: "ok", unresolved: [] })); });
  let began!: () => void; const started = new Promise<void>((resolve) => { began = resolve; });
  vi.mocked(fetch).mockImplementation(async (url, init) => {
    if (String(url).endsWith("/edits")) { began(); return ack; }
    return journal(url, init);
  });
  const { patchEdits } = await import("./api");
  const saving = patchEdits({ quote: "Saved A" }); await started;
  setValue(element, "Newer final B");
  const oldEvidence = await drafts.stopAndFlushReportEditors(root);
  release(); await saving;
  expect(active.get("quote:text")?.text).toBe("Newer final B");
  expect([...active.keys()].some((field) => field.includes(":save:"))).toBe(false);
  expect(drafts.isReportEditorFlushCurrent(oldEvidence)).toBe(false);
  const refreshed = await drafts.stopAndFlushReportEditors(root);
  expect(drafts.isReportEditorFlushCurrent(refreshed)).toBe(true);
});


it("does not mistake a detached composing editor for a finished composition", async () => {
  const drafts = await setup(); const { root, element } = editor("input");
  element.dispatchEvent(new CompositionEvent("compositionstart", { bubbles: true }));
  setValue(element, "Orphaned provisional text"); element.remove();
  await expect(drafts.stopAndFlushReportEditors(root)).rejects.toThrow("incomplete");
  expect(active.get("quote:text")?.text).toBe("Orphaned provisional text");
  expect(root.isConnected).toBe(true);
});


it("an unknown DOM-only buffer keeps beforeunload guarded even with an empty journal", async () => {
  const drafts = await setup();
  const root = document.createElement("div"); document.body.append(root);
  const unknown = document.createElement("input"); unknown.value = "Only exists in the DOM"; root.append(unknown);
  await expect(drafts.stopAndFlushReportEditors(root)).rejects.toThrow("incomplete");
  expect(active.size).toBe(0); expect(drafts.hasPendingReportDrafts()).toBe(true);
  const leaving = new Event("beforeunload", { cancelable: true }); window.dispatchEvent(leaving);
  expect(leaving.defaultPrevented).toBe(true);
});
