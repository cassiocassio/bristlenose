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
import { choiceContext } from "../components/NativeSearchSync";
import { choiceForId } from "./searchBridge";
import { foldKey } from "./searchMatch";
import { markArrived } from "./arrival";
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
export function agentReveal(target: { kind: string; id?: string; label?: string; column?: string }) {
  let el: HTMLElement | null = null;
  if (target.kind === "quote" && target.id) {
    el = document.getElementById(target.id);
  } else if ((target.kind === "section" || target.kind === "theme") && target.label) {
    const want = target.label.trim().toLowerCase();
    el = [...document.querySelectorAll<HTMLElement>("h1, h2, h3")].find(
      (h) => h.offsetParent !== null && (h.textContent ?? "").trim().toLowerCase() === want,
    ) ?? null;
  } else if (target.kind === "signal" && target.label) {
    const place = target.label.trim().toLowerCase();
    const column = (target.column ?? "").trim().toLowerCase();
    el = [...document.querySelectorAll<HTMLElement>("[id^='signal-']")].find((card) => {
      const text = (card.textContent ?? "").toLowerCase();
      return text.includes(place) && (!column || card.id.toLowerCase().endsWith(`-${column}`) || text.includes(column));
    }) ?? null;
  }
  if (!el) return null;
  el.scrollIntoView({ block: "center", behavior: "smooth" });
  markArrived(el);
  return el.id || null;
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
    undo: { canUndo: undo.canUndo, action: undo.undoAction, pushes: undo.pushes },
  };
}

export function installAgentBridge(): void {
  (window as unknown as Record<string, unknown>).__bristlenoseAgent = {
    setFilter: agentSetFilter,
    setQuoteView: agentSetQuoteView,
    mark: agentMark,
    reveal: agentReveal,
    hide: agentHide,
    hiddenIds: agentHiddenIds,
    snapshot: agentSnapshot,
  };
}
