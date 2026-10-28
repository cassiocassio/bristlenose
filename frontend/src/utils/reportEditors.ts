/** Old-document editor stop. No commit, blur, replay or replacement operation. */
type TextEditor = HTMLElement | HTMLInputElement | HTMLTextAreaElement;
interface Capture {
  capture: (field: string, original: string, text: string) => Promise<unknown>;
  captureFinal: (field: string, original: string, text: string) => Promise<unknown>;
  original: (field: string) => string | undefined;
  seal: () => void;
}
export interface ReportEditorStop {
  readonly pending: readonly Promise<unknown>[];
  readonly complete: boolean;
  readonly composing: boolean;
  current: () => boolean;
}
const selector = 'input, textarea, [contenteditable]:not([contenteditable="false"])';
const textTypes = new Set(["text", "search", "email", "url", "tel", "password", "number"]);
const fieldOf = (element: HTMLElement) => element.closest<HTMLElement>("[data-edit-key]")?.dataset.editKey;
const valueOf = (element: TextEditor) => element instanceof HTMLInputElement || element instanceof HTMLTextAreaElement
  ? element.value : element.textContent ?? "";
function writable(element: HTMLElement): boolean {
  if (element instanceof HTMLInputElement) return textTypes.has(element.type) && !element.readOnly && !element.disabled;
  if (element instanceof HTMLTextAreaElement) return !element.readOnly && !element.disabled;
  return element.hasAttribute("contenteditable") && element.getAttribute("contenteditable") !== "false";
}
function editors(root: HTMLElement): HTMLElement[] {
  return [...(root.matches(selector) ? [root] : []), ...root.querySelectorAll<HTMLElement>(selector)].filter(writable);
}

export function installReportEditors(capture: Capture) {
  const baselines = new WeakMap<HTMLElement, { field: string; original: string }>();
  const composition = new Map<HTMLElement, ReturnType<typeof setTimeout> | null>();
  let stopped: { root: HTMLElement; result: ReportEditorStop } | undefined;
  let disposed = false;
  const targetEditor = (event: Event): HTMLElement | null => event.target instanceof Element
    ? event.target.closest<HTMLElement>(selector) : null;
  const remember = (event: Event) => {
    const element = targetEditor(event);
    const field = element && fieldOf(element);
    if (element && field && writable(element) && (event.type === "focusin" || !baselines.has(element))) {
      baselines.set(element, { field, original: valueOf(element) });
    }
  };
  const input = (event: Event) => {
    const element = targetEditor(event);
    const baseline = element && baselines.get(element);
    if (element && baseline) void capture.capture(baseline.field, baseline.original, valueOf(element));
  };
  const compositionStart = (event: Event) => {
    const element = targetEditor(event);
    if (!element) return;
    const prior = composition.get(element); if (prior) clearTimeout(prior);
    composition.set(element, null);
  };
  const compositionEnd = (event: Event) => {
    const element = targetEditor(event);
    if (!element) return;
    const prior = composition.get(element); if (prior) clearTimeout(prior);
    // Do not call an end event itself a final DOM value. Let its input events
    // finish this task; browser/WebKit event ordering still needs live proof.
    const timer = setTimeout(() => {
      if (composition.get(element) === timer) composition.delete(element);
    }, 0);
    composition.set(element, timer);
  };
  document.addEventListener("focusin", remember, true);
  document.addEventListener("beforeinput", remember, true);
  document.addEventListener("input", input, true);
  document.addEventListener("compositionstart", compositionStart, true);
  document.addEventListener("compositionend", compositionEnd, true);
  let removeStopListeners: (() => void) | undefined;
  return {
    stop(root: HTMLElement): ReportEditorStop {
      if (disposed || !root.isConnected || root.ownerDocument !== document || !document.body.contains(root)) {
        throw new Error("Report editor root unavailable");
      }
      if (stopped) {
        if (stopped.root !== root) throw new Error("Report editor root changed");
        return { ...stopped.result, pending: [] }; // Retry storage via its exact-revision journal state.
      }
      // Popovers may be portaled outside the report root. The stop is terminal
      // for this document, so no writable text editor can be silently omitted.
      const scope = document.body;
      const candidates = [...editors(scope), ...[...composition.keys()].filter((element) => !scope.contains(element))];
      const snapshots = candidates.map((element) => {
        const field = fieldOf(element);
        const baseline = baselines.get(element);
        const original = field ? capture.original(field) ?? (baseline?.field === field ? baseline.original : undefined)
          ?? element.dataset.editOriginal : undefined;
        return { element, field, original, text: valueOf(element) };
      });
      const fieldCounts = new Map<string, number>();
      snapshots.forEach(({ field }) => { if (field) fieldCounts.set(field, (fieldCounts.get(field) ?? 0) + 1); });
      const composing = composition.size > 0;
      // Persist known provisional buffers, but never stop an active IME by blur.
      // Unknown controls/baselines are kept in DOM and make proof incomplete.
      if (!composing) capture.seal();
      const pending = snapshots.flatMap(({ field, original, text }) => field && fieldCounts.get(field) === 1 && original !== undefined
        && (text !== original || capture.original(field) !== undefined)
        ? [capture.captureFinal(field, original, text)] : []);
      if (composing) return { pending, complete: false, composing: true, current: () => false };

      const known = new Set(snapshots.map(({ element }) => element));
      const inEditor = (event: Event) => event.target instanceof Element
        && (!!event.target.closest("input, textarea, [contenteditable], [data-edit-key]")
          || [...known].some((element) => element.contains(event.target as Node)));
      const preventEdit = (event: Event) => {
        if (!inEditor(event)) return;
        if (["beforeinput", "paste", "cut", "drop"].includes(event.type)
            || event instanceof KeyboardEvent && ["Enter", "Escape"].includes(event.key)) event.preventDefault();
        event.stopImmediatePropagation();
      };
      const events = ["beforeinput", "paste", "cut", "drop", "keydown", "blur", "focusout", "click"];
      events.forEach((name) => scope.addEventListener(name, preventEdit, true));
      removeStopListeners = () => events.forEach((name) => scope.removeEventListener(name, preventEdit, true));
      for (const { element } of snapshots) {
        if (element instanceof HTMLInputElement || element instanceof HTMLTextAreaElement) element.readOnly = true;
        else element.setAttribute("contenteditable", "false");
      }
      const complete = snapshots.every(({ field, original }) => !!field && fieldCounts.get(field) === 1 && original !== undefined);
      const result: ReportEditorStop = {
        pending, complete, composing: false,
        current: () => !disposed && root.isConnected && document.body === scope && scope.contains(root) && complete && editors(scope).length === 0
          && composition.size === 0
          && snapshots.every(({ element, field, text }) => scope.contains(element)
            && fieldOf(element) === field && valueOf(element) === text
            && (element instanceof HTMLInputElement || element instanceof HTMLTextAreaElement
              ? element.readOnly : element.getAttribute("contenteditable") === "false")),
      };
      stopped = { root, result };
      return result;
    },
    dispose() {
      disposed = true;
      document.removeEventListener("focusin", remember, true);
      document.removeEventListener("beforeinput", remember, true);
      document.removeEventListener("input", input, true);
      document.removeEventListener("compositionstart", compositionStart, true);
      document.removeEventListener("compositionend", compositionEnd, true);
      composition.forEach((timer) => { if (timer) clearTimeout(timer); });
      removeStopListeners?.();
    },
  };
}
