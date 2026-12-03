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
  hideQuotes,
  setSearchQuery,
  setSearchTokenMode,
} from "../contexts/QuotesContext";
import { getUndoState } from "../contexts/UndoStore";
import { choiceContext } from "../components/NativeSearchSync";
import { choiceForId } from "./searchBridge";
import { foldKey } from "./searchMatch";
import type { PersonMode, TagMode } from "./searchTokens";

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
  const rejected: string[] = [];
  clearSearch();
  const codes = knownCodes();
  for (const chip of chips ?? []) {
    const value = String(chip?.value ?? "").trim();
    if (!value) continue;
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
    // Rebuild the context each time: the tags offered are those on quotes.
    const choice = choiceForId(id, choiceContext(getQuotesSnapshot()));
    if (!choice || choice.kind !== "add-token") {
      rejected.push(`no ${chip.kind} ${value} in this report`);
      continue;
    }
    addSearchToken(choice.token);
    if (choice.token.mode !== chip.mode) {
      setSearchTokenMode(choice.token, chip.mode as PersonMode | TagMode);
    }
  }
  setSearchQuery(String(query ?? ""));
  return { ...searchState(), rejected };
}

// ── The transient mark ────────────────────────────────────────────────────

const MARK_ATTR = "data-bn-agent-mark";
let marked: string[] = [];
let observer: MutationObserver | null = null;

function installMarkStyle(): void {
  if (document.getElementById("bn-agent-mark-style")) return;
  const style = document.createElement("style");
  style.id = "bn-agent-mark-style";
  style.textContent = `[${MARK_ATTR}] { outline: 2px solid var(--bn-colour-accent); outline-offset: 2px; }`;
  document.head.appendChild(style);
}

function applyMarks(): void {
  const want = new Set(marked);
  for (const el of document.querySelectorAll(`[${MARK_ATTR}]`)) {
    if (!want.has(el.id)) el.removeAttribute(MARK_ATTR);
  }
  for (const id of marked) {
    const el = document.getElementById(id);
    if (el && !el.hasAttribute(MARK_ATTR)) el.setAttribute(MARK_ATTR, "");
  }
}

/** Mark these quotes (replacing the last mark). Returns the ids on screen. */
export function agentMark(ids: string[]) {
  installMarkStyle();
  marked = [...new Set((ids ?? []).map(String))];
  applyMarks();
  if (!observer) {
    // Cards remount when the filter or lens changes: put the mark back.
    observer = new MutationObserver(() => applyMarks());
    observer.observe(document.body, { childList: true, subtree: true });
  }
  return { marked, onScreen: marked.filter((id) => document.getElementById(id) !== null) };
}

// ── The one write: hide, through the shipped store (one "Undo Hide") ─────

/** Hide exactly these quotes, as the quote card's Hide does for a selection. */
export function agentHide(ids: string[]) {
  const before = getUndoState().pushes;
  const known = new Set(getQuotesSnapshot().quotes.map((q) => q.dom_id));
  const target = (ids ?? []).map(String).filter((id) => known.has(id));
  if (target.length > 0) hideQuotes(target);
  return { requested: (ids ?? []).length, hidden: target.length, pushesBefore: before };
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
    hiddenIds: Object.entries(getQuotesSnapshot().hidden)
      .filter(([, h]) => h)
      .map(([id]) => id),
    undo: { canUndo: undo.canUndo, action: undo.undoAction, pushes: undo.pushes },
  };
}

export function installAgentBridge(): void {
  (window as unknown as Record<string, unknown>).__bristlenoseAgent = {
    setFilter: agentSetFilter,
    mark: agentMark,
    hide: agentHide,
    snapshot: agentSnapshot,
  };
}
