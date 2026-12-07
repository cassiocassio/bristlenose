/**
 * The in-app research agent's hands in the report (ask-spike branch only).
 *
 * The agent drives only what the researcher could do by hand
 * (docs/design-agent-app-changes.md): every function here is a composition
 * of the store calls the search field, the quote card's Hide and the lens
 * links already make. Nothing here is a private filter.
 *
 * Installed as `window.__bristlenoseAgent` in the embedded Mac app only, and
 * called by native with `callAsyncJavaScript`, so each function returns what
 * landed for the tool result and for the harness snapshot.
 *
 * The one new thing is the transient mark (app-changes B4, "needs design"):
 * an outline on the quotes the agent pointed at, kept across re-renders and
 * cleared when the agent marks again or the researcher clears.
 */

import {
  addSearchToken,
  clearSearch,
  getQuotesSnapshot,
  hideQuotesLanded,
  setSearchQuery,
  setSearchTokenMode,
  setViewMode,
} from "../contexts/QuotesContext";
import { getUndoState } from "../contexts/UndoStore";
import { getSignalSnapshot } from "../contexts/SignalStore";
import { getQuoteGroupingView } from "../contexts/QuoteGroupingSlot";
import { choiceContext } from "../components/NativeSearchSync";
import { choiceForId } from "./searchBridge";
import { foldKey } from "./searchMatch";
import { markArrived } from "./arrival";
import { signalDomId } from "./signalDedup";
import type { PersonMode, SearchToken, TagMode } from "./searchTokens";

/** One chip as the agent asks for it. */
export interface AgentChip {
  kind: "person" | "tag";
  /** A speaker code (p3) or a tag name, as the project spells it. */
  value: string;
  /** person: said | mentions | not. tag: tagged | contains | not. */
  mode: string;
}

const PERSON_MODES = new Set(["said", "mentions", "not"]);
const TAG_MODES = new Set(["tagged", "contains", "not"]);

/** What the agent may read back: the search as the field shows it. */
function searchState() {
  const s = getQuotesSnapshot();
  return {
    tokens: s.searchTokens.map((t) =>
      t.kind === "person"
        ? { kind: "person", value: t.code, mode: t.mode }
        : { kind: "tag", value: t.name, mode: t.mode },
    ),
    query: s.searchQuery,
    viewMode: s.viewMode,
  };
}

/** The participants the report knows, by code, lower-cased. */
function knownCodes(): Set<string> {
  const codes = new Set<string>();
  for (const q of getQuotesSnapshot().quotes) codes.add(q.participant_id.toLowerCase());
  return codes;
}

/**
 * Replace the whole search with these chips and this text, as a researcher
 * would by clearing the field and choosing each chip from its menu. A chip
 * naming a person or tag the report doesn't have is refused and reported,
 * never guessed at.
 */
export function agentSetFilter(chips: AgentChip[], query: string) {
  // Validate every chip first: a refused chip leaves the researcher's search
  // exactly as it was (review finding 8), and nothing half-applies.
  const rejected: string[] = [];
  const codes = knownCodes();
  const ctx = choiceContext(getQuotesSnapshot());
  const plan: { token: SearchToken; mode: string }[] = [];
  for (const chip of chips ?? []) {
    const value = String(chip?.value ?? "").trim();
    if (!value) {
      rejected.push("a chip needs a value");
      continue;
    }
    let id: string;
    if (chip.kind === "person") {
      if (!codes.has(value.toLowerCase())) {
        rejected.push(`no participant ${value}`);
        continue;
      }
      if (!PERSON_MODES.has(chip.mode)) {
        rejected.push(`a person chip can't be "${chip.mode}"`);
        continue;
      }
      id = `person:${value.toLowerCase()}`;
    } else if (chip.kind === "tag") {
      if (!TAG_MODES.has(chip.mode)) {
        rejected.push(`a tag chip can't be "${chip.mode}"`);
        continue;
      }
      id = `tag:${foldKey(value)}`;
    } else {
      rejected.push(`unknown chip kind ${String(chip?.kind)}`);
      continue;
    }
    const choice = choiceForId(id, ctx);
    if (!choice || choice.kind !== "add-token") {
      rejected.push(`no ${chip.kind} ${value} in this report`);
      continue;
    }
    plan.push({ token: choice.token, mode: chip.mode });
  }
  if (rejected.length > 0) return { ...searchState(), rejected, applied: false };
  clearSearch();
  for (const { token, mode } of plan) {
    addSearchToken(token);
    if (token.mode !== mode) setSearchTokenMode(token, mode as PersonMode | TagMode);
  }
  setSearchQuery(String(query ?? ""));
  return { ...searchState(), rejected, applied: true };
}

/** Open the complete All or Starred view, clearing any narrower search. */
export function agentSetQuoteView(mode: string) {
  if (mode !== "all" && mode !== "starred") return { error: "unknown quote view" };
  clearSearch();
  setViewMode(mode);
  return searchState();
}

// ── The transient mark ────────────────────────────────────────────────────
//
// The shipped arrival flash (theme/atoms/arrival.css, utils/arrival.ts), as the
// mockup draws it: the cue every in-app link already leaves on what it landed
// on. `marked` is the agent's set for the harness to read; a card that mounts
// later (a lens switch, a filter change) is flashed when it first appears.

let marked: string[] = [];
const flashed = new Set<string>();
let observer: MutationObserver | null = null;

function flashMounted(): void {
  for (const id of marked) {
    if (flashed.has(id)) continue;
    const el = document.getElementById(id);
    if (el) {
      flashed.add(id);
      markArrived(el);
    }
  }
}

/** Mark these quotes (replacing the last mark). Returns the ids on screen. */
export function agentMark(ids: string[]) {
  marked = [...new Set((ids ?? []).map(String))];
  flashed.clear();
  flashMounted();
  if (!observer) {
    observer = new MutationObserver(() => flashMounted());
    observer.observe(document.body, { childList: true, subtree: true });
  }
  return { marked, onScreen: marked.filter((id) => document.getElementById(id) !== null) };
}

/**
 * Scroll to a thing and flash it: a quote by id, a section or theme heading by
 * its text, a signal card by its place and column. Returns the element's id,
 * or null when it isn't in the view on screen.
 */
interface AskCoveredRect {
  x: number; y: number; width: number; height: number; viewWidth: number; viewHeight: number;
}

/** Vertical scroll needed to put a target in the larger unobstructed band. */
export function askUncoveredDelta(target: DOMRect, covered: DOMRect, viewportHeight: number): number {
  const margin = 16;
  const top = 80; // leave room for the report's sticky controls
  const overlapsX = target.right > covered.left && target.left < covered.right;
  const anchorHeight = Math.min(target.height, 40);
  const anchorBottom = target.top + anchorHeight;
  const anchorCovered = overlapsX && anchorBottom > covered.top && target.top < covered.bottom;
  const anchorVisible = target.top >= top && anchorBottom <= viewportHeight - margin;
  const fullyVisible = target.top >= top && target.bottom <= viewportHeight - margin;
  const fullyClear = !overlapsX || target.bottom <= covered.top || target.top >= covered.bottom;
  const above = Math.max(0, covered.top - top - margin);
  const below = Math.max(0, viewportHeight - covered.bottom - margin);
  if (fullyVisible && fullyClear) return 0;
  if (target.height > Math.max(above, below) && anchorVisible && !anchorCovered) return 0;
  if (!overlapsX) {
    if (target.top < top) return target.top - top;
    const bottom = target.height <= viewportHeight - top - margin ? target.bottom : anchorBottom;
    return bottom - (viewportHeight - margin);
  }
  // Prefer the whole target when it fits. For a tall quote, land its first
  // line where it can be read; there may be no room for the whole quote.
  const height = target.height <= Math.max(above, below) ? target.height : anchorHeight;
  const useAbove = above >= height || (below < height && above >= below);
  const desiredTop = useAbove ? Math.max(top, covered.top - margin - height) : covered.bottom + margin;
  return target.top - desiredTop;
}

let cancelAskReveal: (() => void) | undefined;
let updateAskCover: ((covered: AskCoveredRect) => void) | undefined;
let lastNativeCoverRevision = 0;
let lastClosedCoverRevision = 0;
let lastNativeRevealRevision = 0;
let latestNativeCover: { revision: number; covered: AskCoveredRect } | undefined;

/** A native Ask gesture takes precedence over a pending report jump. */
export function agentCancelReveal(): void {
  cancelAskReveal?.();
}

function validCoveredRect(covered: AskCoveredRect | undefined): covered is AskCoveredRect {
  return !!covered && typeof covered === "object" &&
    [covered.x, covered.y, covered.width, covered.height, covered.viewWidth, covered.viewHeight].every(Number.isFinite) &&
    covered.width > 0 && covered.height > 0 && covered.viewWidth > 0 && covered.viewHeight > 0;
}

/** Update only a still-owned reveal; a researcher action permanently cancels it. */
export function agentUpdateCoveredRect(covered: AskCoveredRect, revision?: number): void {
  if (!validCoveredRect(covered)) return;
  if (revision !== undefined) {
    if (!Number.isSafeInteger(revision) || revision <= lastNativeCoverRevision) return;
    lastNativeCoverRevision = revision;
    latestNativeCover = { revision, covered };
  }
  updateAskCover?.(covered);
}
type AskScrollSpace = {
  center: HTMLElement; baseTop: number; baseBottom: number; top: number; bottom: number;
  oldTop: string; oldTopPriority: string; oldBottom: string; oldBottomPriority: string;
};
let askScrollSpace: AskScrollSpace | null = null;

/** Remove only the temporary padding we installed, preserving prior styles. */
export function clearAskScrollSpace(): void {
  const space = askScrollSpace;
  askScrollSpace = null;
  if (!space) return;
  const style = space.center.style;
  const restore = (name: string, expected: number, old: string, priority: string) => {
    if (style.getPropertyValue(name) !== `${expected}px` || style.getPropertyPriority(name)) return;
    if (old) style.setProperty(name, old, priority);
    else style.removeProperty(name);
  };
  if (space.top) restore("padding-top", space.baseTop + space.top, space.oldTop, space.oldTopPriority);
  if (space.bottom) restore("padding-bottom", space.baseBottom + space.bottom, space.oldBottom, space.oldBottomPriority);
}

/** Add only the missing page scroll range, inside the existing layout row. */
function extendAskScrollSpace(target: HTMLElement, delta: number): boolean {
  const center = target.closest<HTMLElement>(".layout > .center");
  if (!center) return false;
  const root = document.scrollingElement ?? document.documentElement;
  const scrollY = Math.max(0, window.scrollY);
  const maxScroll = Math.max(0, root.scrollHeight - window.innerHeight);
  const missing = delta < 0 ? -delta - scrollY : delta - Math.max(0, maxScroll - scrollY);
  if (missing <= 1) return false;
  if (askScrollSpace?.center !== center) {
    clearAskScrollSpace();
    const style = center.style, computed = getComputedStyle(center);
    askScrollSpace = { center, baseTop: parseFloat(computed.paddingTop) || 0,
      baseBottom: parseFloat(computed.paddingBottom) || 0, top: 0, bottom: 0,
      oldTop: style.getPropertyValue("padding-top"), oldTopPriority: style.getPropertyPriority("padding-top"),
      oldBottom: style.getPropertyValue("padding-bottom"), oldBottomPriority: style.getPropertyPriority("padding-bottom") };
  }
  const space = askScrollSpace!;
  const extra = Math.ceil(missing + 16);
  if (delta < 0) {
    space.top += extra;
    center.style.setProperty("padding-top", `${space.baseTop + space.top}px`);
  } else {
    space.bottom += extra;
    center.style.setProperty("padding-bottom", `${space.baseBottom + space.bottom}px`);
  }
  return true;
}

let lastAskReveal: { id: string; target: { left: number; top: number; right: number; bottom: number };
  covered: { left: number; top: number; right: number; bottom: number }; overlap: boolean;
  anchorVisible: boolean; viewportHeight: number } | null = null;

export function agentClearReveal(): void {
  revealGeneration++;
  cancelAskReveal?.();
  latestNativeCover = undefined;
  lastAskReveal = null;
}

/** Atomically close one card generation; late cleanup cannot affect a newer one. */
export function agentCloseOverlay(revision: number): boolean {
  if (!Number.isSafeInteger(revision) || revision <= lastNativeCoverRevision) return false;
  lastNativeCoverRevision = revision;
  lastClosedCoverRevision = revision;
  agentClearReveal();
  clearAskScrollSpace();
  return true;
}

type AskRevealTarget = { kind: string; id?: string; label?: string; column?: string; sourceType?: string;
  screen?: string; session?: string; covered?: AskCoveredRect; coveredRevision?: number };
type AskRevealOutcome = { id: string | null; cancelled: boolean };

/** Compatibility path for callers that only need the target ID. */
export async function agentReveal(target: AskRevealTarget): Promise<string | null> {
  return (await agentRevealWithStatus(target)).id;
}

let revealGeneration = 0;
export async function agentRevealWithStatus(target: AskRevealTarget): Promise<AskRevealOutcome> {
  const revision = target.coveredRevision;
  const ordered = revision !== undefined && Number.isSafeInteger(revision) && revision > 0;
  // Older reveals cannot displace a newer one, including a detached-window
  // reveal without card geometry. Newer card geometry also supersedes an old
  // detached reveal, which otherwise might jump beneath the reopened card.
  if (ordered && (revision <= lastClosedCoverRevision || revision <= lastNativeRevealRevision ||
      (!target.covered && revision < lastNativeCoverRevision)))
    return { id: null, cancelled: true };
  if (ordered) {
    lastNativeRevealRevision = revision;
    if (!target.covered) {
      lastNativeCoverRevision = revision;
      latestNativeCover = undefined;
    }
  }
  cancelAskReveal?.();
  const generation = ++revealGeneration;
  lastAskReveal = null;
  const userInput = ["wheel", "touchmove", "keydown", "pointerdown"] as const;
  let latestCover = target.covered;
  if (validCoveredRect(target.covered) && revision !== undefined && Number.isSafeInteger(revision) && revision > 0) {
    if (latestNativeCover && latestNativeCover.revision > revision) {
      latestCover = latestNativeCover.covered;
    } else if (revision >= lastNativeCoverRevision) {
      lastNativeCoverRevision = revision;
      latestNativeCover = { revision, covered: target.covered };
    }
  }
  const updatePendingCover = (covered: AskCoveredRect) => { latestCover = covered; };
  updateAskCover = updatePendingCover;
  const cleanupPending = () => {
    for (const type of userInput) window.removeEventListener(type, cancelPending);
    if (cancelAskReveal === cancelPending) cancelAskReveal = undefined;
  };
  const cancelPending = () => {
    if (generation === revealGeneration) revealGeneration++;
    if (updateAskCover === updatePendingCover) updateAskCover = undefined;
    cleanupPending();
  };
  for (const type of userInput) window.addEventListener(type, cancelPending, { passive: true });
  cancelAskReveal = cancelPending;
  let el: HTMLElement | null = null;
  try {
    if (target.kind === "quote" && target.id) {
      el = document.getElementById(target.id);
    } else if ((target.kind === "section" || target.kind === "theme") && target.label) {
      const want = target.label.trim().toLowerCase();
      for (let attempt = 0; attempt < 30 && generation === revealGeneration; attempt++) {
        const grouping = getQuoteGroupingView();
        if (grouping?.controlVisible && grouping.shown !== "sections") grouping.arriveSections();
        el = [...document.querySelectorAll<HTMLElement>(`h3[id^='${target.kind}-']`)].find(
          (h) => h.offsetParent !== null &&
            (h.querySelector(".editable-text")?.textContent ?? h.textContent ?? "").trim().toLowerCase() === want,
        ) ?? null;
        if (el) break;
        await new Promise((resolve) => setTimeout(resolve, 100));
      }
    } else if ((target.kind === "discussion_item" || target.kind === "discussion_section") && target.id) {
      // The lens validates the ID against its current record, chooses the
      // correct view and reports readiness after React has drawn that view.
      for (let attempt = 0; attempt < 30 && generation === revealGeneration; attempt++) {
        const detail: { kind: string; id: string; status: string; location?: "content" | "navigator" } =
          { kind: target.kind, id: target.id, status: "unhandled" };
        window.dispatchEvent(new CustomEvent("bn:discussion-arrive", { detail }));
        if (detail.status === "rejected") break;
        if (detail.status === "ready" && detail.location) {
          const selector = target.kind === "discussion_item"
            ? detail.location === "content" ? ".dl-content .dl-item[data-item]" : ".dl-nav .dl-row[data-id]"
            : detail.location === "content" ? ".dl-content [data-discussion-section]" : ".dl-nav [data-discussion-nav-section]";
          const matches = [...document.querySelectorAll<HTMLElement>(selector)].filter((node) =>
            (target.kind === "discussion_item" ? detail.location === "content" ? node.dataset.item : node.dataset.id
              : detail.location === "content" ? node.dataset.discussionSection : node.dataset.discussionNavSection) === target.id);
          if (matches.length > 1) break;
          if (matches.length === 1) {
            el = target.kind === "discussion_item" && detail.location === "content"
              ? matches[0].querySelector<HTMLElement>("h3") : matches[0];
            if (el?.id) break;
            el = null;
          }
        }
        await new Promise((resolve) => setTimeout(resolve, 100));
      }
    } else if (target.kind === "screen" && target.screen && target.session) {
      // The lens resolves the opaque token and exact session against its
      // current data, then reports ready only after that board is rendered.
      for (let attempt = 0; attempt < 30 && generation === revealGeneration; attempt++) {
        const detail: { screen: string; session: string; status: string } =
          { screen: target.screen, session: target.session, status: "unhandled" };
        window.dispatchEvent(new CustomEvent("bn:screen-arrive", { detail }));
        if (detail.status === "rejected") break;
        if (detail.status === "ready") {
          const matches = document.querySelectorAll<HTMLElement>("#screens-ask-heading");
          if (matches.length > 1) break;
          if (matches.length === 1) { el = matches[0]; break; }
        }
        await new Promise((resolve) => setTimeout(resolve, 100));
      }
    } else if (target.kind === "signal" && target.label) {
      const place = target.label.trim().toLowerCase();
      const column = (target.column ?? "").trim().toLowerCase();
      // The list knows signals in other locations, whose cards are not mounted.
      // Activate the same key the sidebar uses, then wait for React to draw it.
      for (let attempt = 0; attempt < 30 && generation === revealGeneration; attempt++) {
        const matches = getSignalSnapshot().signals.filter((s) =>
          s.location.trim().toLowerCase() === place && s.columnLabel.trim().toLowerCase() === column &&
          (!target.sourceType || s.sourceType === target.sourceType));
        if (matches.length === 1) {
          const signal = matches[0];
          window.dispatchEvent(new CustomEvent("bn:signal-focus", { detail: { key: signal.key } }));
          for (let mount = 0; mount < 30 && generation === revealGeneration; mount++) {
            el = document.getElementById(signalDomId(signal));
            if (el) break;
            await new Promise((resolve) => setTimeout(resolve, 100));
          }
          break;
        }
        if (matches.length > 1) break; // An ambiguous reference must not open the wrong signal.
        await new Promise((resolve) => setTimeout(resolve, 100));
      }
    }
  } catch (error) {
    if (updateAskCover === updatePendingCover) updateAskCover = undefined;
    throw error;
  } finally {
    cleanupPending();
  }
  if (!el || generation !== revealGeneration) {
    if (updateAskCover === updatePendingCover) updateAskCover = undefined;
    return { id: null, cancelled: generation !== revealGeneration };
  }
  const cover = latestCover;
  if (!cover || cover.viewWidth <= 0 || cover.viewHeight <= 0) {
    if (updateAskCover === updatePendingCover) updateAskCover = undefined;
    clearAskScrollSpace();
    el.scrollIntoView({ block: "center", behavior: "smooth" });
  } else {
    // Resolve lazy layout first, then correct after the scroll has settled.
    // Stop as soon as the researcher takes control or a newer jump starts.
    const rectFor = (next: AskCoveredRect) => {
      const sx = window.innerWidth / next.viewWidth, sy = window.innerHeight / next.viewHeight;
      return new DOMRect(next.x * sx, next.y * sy, next.width * sx, next.height * sy);
    };
    let card = rectFor(cover);
    let timer: ReturnType<typeof setTimeout> | undefined;
    let passes = 0;
    const record = () => {
      if (!el?.isConnected) return;
      const rect = el.getBoundingClientRect();
      lastAskReveal = { id: el.id, target: { left: rect.left, top: rect.top, right: rect.right, bottom: rect.bottom },
        covered: { left: card.left, top: card.top, right: card.right, bottom: card.bottom },
        overlap: rect.left < card.right && rect.right > card.left && rect.top < card.bottom && rect.bottom > card.top,
        anchorVisible: rect.top >= 80 && rect.top + Math.min(rect.height, 40) <= window.innerHeight - 16 &&
          !(rect.left < card.right && rect.right > card.left && rect.top < card.bottom && rect.top + Math.min(rect.height, 40) > card.top),
        viewportHeight: window.innerHeight };
    };
    // A settled correction keeps only a small watcher: it can react to an
    // automatic card growth, but any researcher input cancels it permanently.
    const finish = () => {
      clearTimeout(timer);
      document.removeEventListener("scroll", onScroll, true);
      record();
    };
    const cancel = () => {
      if (generation === revealGeneration) revealGeneration++;
      finish();
      lastAskReveal = null;
      for (const type of userInput) window.removeEventListener(type, cancel);
      if (cancelAskReveal === cancel) cancelAskReveal = undefined;
      if (updateAskCover === updateCover) updateAskCover = undefined;
    };
    const correct = () => {
      if (!el?.isConnected) { cancel(); return; }
      if (passes++ >= 4) return finish();
      const rect = el.getBoundingClientRect();
      const overlapsX = rect.right > card.left && rect.left < card.right;
      const room = Math.max(card.top - 96, window.innerHeight - card.bottom - 16);
      if (overlapsX && room < Math.min(rect.height, 40)) return finish();
      const delta = askUncoveredDelta(rect, card, window.innerHeight);
      if (Math.abs(delta) < 2) return finish();
      let scroller: HTMLElement | null = el.parentElement;
      while (scroller && scroller !== document.body) {
        const overflow = getComputedStyle(scroller).overflowY;
        if ((overflow === "auto" || overflow === "scroll") && scroller.scrollHeight > scroller.clientHeight) break;
        scroller = scroller.parentElement;
      }
      if (scroller && scroller !== document.body) scroller.scrollBy({ top: delta, behavior: "auto" });
      else if (extendAskScrollSpace(el, delta)) {
        timer = setTimeout(correct, 150);
        return;
      } else window.scrollBy({ top: delta, behavior: "auto" });
      timer = setTimeout(correct, 150);
    };
    const onScroll = () => {
      clearTimeout(timer);
      timer = setTimeout(correct, 150);
    };
    const updateCover = (next: AskCoveredRect) => {
      if (generation !== revealGeneration || !el?.isConnected) { cancel(); return; }
      const nextCard = rectFor(next);
      if (["x", "y", "width", "height"].every((key) =>
        Math.abs(nextCard[key as "x" | "y" | "width" | "height"] - card[key as "x" | "y" | "width" | "height"]) < 0.5)) return;
      card = nextCard;
      lastAskReveal = null;
      passes = 0;
      document.addEventListener("scroll", onScroll, { capture: true, passive: true });
      clearTimeout(timer);
      timer = setTimeout(correct, 150);
    };
    document.addEventListener("scroll", onScroll, { capture: true, passive: true });
    for (const type of userInput) window.addEventListener(type, cancel, { passive: true });
    cancelAskReveal = cancel;
    updateAskCover = updateCover;
    el.scrollIntoView({ block: "center", behavior: "smooth" });
    timer = setTimeout(correct, 150);
  }
  markArrived(el);
  return { id: el.id || null, cancelled: false };
}

// ── The one write: hide, through the shipped store (one "Undo Hide") ─────

/**
 * Hide exactly these quotes, as the quote card's Hide does for a selection,
 * and resolve with what actually landed: the store rolls a failed write back,
 * so "hidden" is read from the store after the write settles, never assumed.
 */
export async function agentHide(ids: string[]) {
  const before = getUndoState().pushes;
  const known = new Set(getQuotesSnapshot().quotes.map((q) => q.dom_id));
  const target = [...new Set((ids ?? []).map(String))].filter((id) => known.has(id));
  const already = target.filter((id) => getQuotesSnapshot().hidden[id]);
  const fresh = target.filter((id) => !already.includes(id));
  const landed = fresh.length > 0 ? await hideQuotesLanded(fresh) : "none";
  const hidden = getQuotesSnapshot().hidden;
  return {
    requested: (ids ?? []).length,
    hidden: fresh.filter((id) => hidden[id]).length,
    alreadyHidden: already.length,
    landed,
    pushesBefore: before,
    pushesAfter: getUndoState().pushes,
  };
}

/** The quotes the researcher has hidden, for the agent's history purge. */
export function agentHiddenIds(): string[] {
  return Object.entries(getQuotesSnapshot().hidden)
    .filter(([, h]) => h)
    .map(([id]) => id);
}

// ── The harness's eyes ────────────────────────────────────────────────────

/** Quote cards the researcher can see in the current view (laid out). */
function visibleQuoteIds(): string[] {
  return [...document.querySelectorAll<HTMLElement>("blockquote.quote-card")]
    .filter((el) => el.offsetParent !== null && el.id)
    .map((el) => el.id);
}

/** The report's state as the scenario checks read it. */
export function agentSnapshot() {
  const undo = getUndoState();
  return {
    path: window.location.pathname,
    ...searchState(),
    marked,
    visible: visibleQuoteIds(),
    totalQuotes: getQuotesSnapshot().quotes.filter((q) => !getQuotesSnapshot().hidden[q.dom_id]).length,
    focus: (() => {
      const el = document.activeElement as HTMLElement | null;
      if (!el || el === document.body) return null;
      return `${el.tagName.toLowerCase()}${el.className ? "." + String(el.className).split(" ")[0] : ""}${el.isContentEditable ? "[editable]" : ""}`;
    })(),
    hiddenIds: agentHiddenIds(),
    lastAskReveal,
    undo: { canUndo: undo.canUndo, action: undo.undoAction, pushes: undo.pushes },
  };
}

export function installAgentBridge(): void {
  (window as unknown as Record<string, unknown>).__bristlenoseAgent = {
    setFilter: agentSetFilter,
    setQuoteView: agentSetQuoteView,
    mark: agentMark,
    reveal: agentReveal,
    revealWithStatus: agentRevealWithStatus,
    cancelReveal: agentCancelReveal,
    updateCoveredRect: agentUpdateCoveredRect,
    clearReveal: agentClearReveal,
    closeOverlay: agentCloseOverlay,
    clearAskScrollSpace,
    hide: agentHide,
    hiddenIds: agentHiddenIds,
    snapshot: agentSnapshot,
  };
}
