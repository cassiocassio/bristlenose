/**
 * QuotesStore — module-level store for cross-island quote state.
 *
 * Uses a plain TypeScript module as the single source of truth for
 * quote mutations (star, hide, edit, tag, badge, proposed tags).
 * React components subscribe via `useQuotesStore()` which uses
 * `useSyncExternalStore` — works across separate React roots
 * without needing a shared context provider.
 *
 * Mutation flow: update store → notify subscribers (re-render) →
 * PATCH the gesture's change to the API (only the quotes it changed, never
 * the whole map; see "Curation writes" in utils/api.ts).
 */

import { useSyncExternalStore } from "react";
import type {
  TagResponse,
  ProposedTagBrief,
  QuoteResponse,
  SectionResponse,
  ThemeResponse,
} from "../utils/types";
import type { TagFilterState, FilterState } from "../utils/filter";
import {
  canMention,
  PERSON_MODES,
  personToken,
  sameSubject,
  TAG_MODES,
  takeCodeTokens,
  type PersonMode,
  type SearchToken,
  type TagMode,
} from "../utils/searchTokens";
import { EMPTY_TAG_FILTER, filterQuotes } from "../utils/filter";
import { EMPTY_LIVE, mergedTagMap } from "../utils/liveTags";
import type { LiveOverlay } from "../utils/liveTags";
import { foldKey } from "../utils/searchMatch";
import type { SearchPerson } from "../utils/searchSuggest";
import {
  patchHidden,
  patchStarred,
  patchEdits,
  patchQuoteBreaks,
  patchTags,
  patchDeletedBadges,
  acceptProposal,
  denyProposal,
  toastSaveFailed,
} from "../utils/api";
import type { ApiError, CurationDelta } from "../utils/api";
import { announce } from "../utils/announce";
import i18n from "../i18n";
import { isExportMode } from "../utils/exportData";
import { transcriptWritten } from "../utils/transcriptWritten";
import { dropUndo, pushUndo } from "./UndoStore";

// ── State shape ──────────────────────────────────────────────────────────

export interface QuotesState {
  hidden: Record<string, boolean>;
  /** Quotes mid hide-animation, shared across every QuoteGroup.
   *
   *  A selection spans groups, so a bulk hide is one gesture crossing
   *  several of them. This lived as per-group `useState` until 22 Sep 2026,
   *  which meant a group only collapsed the ids it was individually told
   *  about — and the thing telling every group was a defect (the keyboard
   *  path called each card's hide handler in turn, and each of those
   *  re-expanded the whole selection, so the animation worked by accident
   *  and cost one full-map PUT for every pair of selected quotes). Removing
   *  the duplication without moving this would have traded the arithmetic
   *  for a missing animation in every group but the clicked one. */
  hiding: Set<string>;
  starred: Record<string, boolean>;
  edits: Record<string, string>;
  /** The researcher's own paragraph breaks per quote (word positions); a quote
   *  that is absent has its paragraphs placed automatically. */
  breaks: Record<string, number[]>;
  tags: Record<string, TagResponse[]>;
  deletedBadges: Record<string, string[]>;
  proposedTags: Record<string, ProposedTagBrief[]>;
  /** The AutoCode tags a run is landing on screen (contexts/AutoCodePlayback.ts), which every
   *  view folds into `tags` and `proposedTags` through utils/liveTags.ts. Empty when no run lands,
   *  and always in an exported report. Never sent anywhere: the server has them already. */
  live: LiveOverlay;
  /** All quotes from the API — populated by initFromQuotes. */
  quotes: QuoteResponse[];
  /** Pinned quotes the analysis left with no section/theme home (the
   *  read-only "Uncategorised floor"). Kept out of `quotes` so counts and
   *  exports are unaffected; the floor renders straight from these. */
  uncategorised: QuoteResponse[];
  /** Current view mode for the quotes tab. */
  viewMode: "all" | "starred";
  /** Current search query, as typed (filters from 2 characters; utils/searchMatch.ts). */
  searchQuery: string;
  /** Person and tag tokens held by the search field (utils/searchTokens.ts). */
  searchTokens: SearchToken[];
  /** Tag filter state — tracks which tags are unchecked. */
  tagFilter: TagFilterState;
}

function emptyState(): QuotesState {
  return {
    hidden: {},
    hiding: new Set(),
    starred: {},
    edits: {},
    breaks: {},
    tags: {},
    deletedBadges: {},
    proposedTags: {},
    live: EMPTY_LIVE,
    quotes: [],
    uncategorised: [],
    viewMode: "all",
    searchQuery: "",
    searchTokens: [],
    tagFilter: EMPTY_TAG_FILTER,
  };
}

// ── Module-level store ───────────────────────────────────────────────────

let state: QuotesState = emptyState();
const listeners = new Set<() => void>();

// ── Last-used tag (for double-t quick-repeat) ─────────────────────────────

/** The most recently applied tag (full response, set by addTag). */
let lastUsedTag: TagResponse | null = null;

/** Get the last-used tag (full TagResponse for re-application with colours). */
export function getLastUsedTag(): TagResponse | null {
  return lastUsedTag;
}

function getSnapshot(): QuotesState {
  return state;
}

/** Non-hook read of current store state — for imperative event handlers. */
export function getQuotesSnapshot(): QuotesState {
  return state;
}

/** The quotes currently visible on the Quotes screen — i.e. after search,
 *  view-mode, tag-filter and hidden are applied. This is the canonical "all"
 *  for exports: hidden and filtered-out quotes are excluded. Shared with the
 *  SPA dropdown (which filters the same way) so both surfaces agree. */
export function getVisibleQuotes(store: QuotesState): QuoteResponse[] {
  return filterQuotes(store.quotes, filterStateOf(store));
}

let lastFilterState: FilterState | null = null;
let lastFilterTags: Record<string, TagResponse[]> | null = null;
let lastFilterLive: LiveOverlay | null = null;

/**
 * The one filter state every surface reads: the Quotes sections and themes,
 * the toolbar count, the lens subtitle, the export scope and the counts.
 * Referentially stable while the fields it reads are unchanged, so it can sit
 * in a dependency list as itself; a new filter (a token, a menu row) is added
 * here once rather than at each site.
 */
export function filterStateOf(store: QuotesState): FilterState {
  const c = lastFilterState;
  if (
    c &&
    c.searchQuery === store.searchQuery &&
    c.searchTokens === store.searchTokens &&
    c.viewMode === store.viewMode &&
    c.tagFilter === store.tagFilter &&
    c.hidden === store.hidden &&
    c.starred === store.starred &&
    lastFilterTags === store.tags &&
    lastFilterLive === store.live &&
    c.edits === store.edits
  ) {
    return c;
  }
  lastFilterTags = store.tags;
  lastFilterLive = store.live;
  lastFilterState = {
    searchQuery: store.searchQuery,
    searchTokens: store.searchTokens,
    viewMode: store.viewMode,
    tagFilter: store.tagFilter,
    hidden: store.hidden,
    starred: store.starred,
    // The tags a run has landed count for the filters too, so a filtered list takes a new
    // match live, in place (D10); the store's own map when nothing is landing.
    tags: mergedTagMap(store.tags, store.live, () => []),
    edits: store.edits,
  };
  return lastFilterState;
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

function setState(updater: (prev: QuotesState) => QuotesState): void {
  state = updater(state);
  listeners.forEach((l) => l());
}

// ── Initialisation ───────────────────────────────────────────────────────

/**
 * Populate the store from an API quotes response.
 *
 * On initial mount both islands (QuoteSections + QuoteThemes) call this
 * independently, each with the *full* quote set (sections + themes). The
 * merge therefore dedups by dom_id — a plain concat would double every
 * quote (and so double every tag count in the sidebar). Last writer wins
 * per dom_id; the two islands fetch identical data, so copies are
 * equivalent. The dom_id-keyed state maps below are already idempotent.
 *
 * Pass `replace: true` on re-fetch (bn:tags-changed) to atomically
 * clear-and-set, avoiding race conditions between the two islands.
 *
 * A replace resets the data and keeps the researcher's view: the search text,
 * its tokens, starred-only and the tag filter. The researcher never asks for a
 * refetch (a run finishing, an AutoCode catch-up finishing in the background,
 * an AutoCode report applied), so it must not take away what they were
 * looking at.
 *
 * `uncategorised` (the read-only floor) is set in the same atomic update so a
 * `replace` never leaves a wipe window; omit it to leave the current floor
 * untouched (e.g. legacy callers / tests).
 */
/** How many times the quotes have been (re)loaded into the store. The store outlives
 *  navigation, so a lens arriving from a link waits for this to move before it trusts what it
 *  holds (pages/QuotesArrival.tsx). */
let quotesLoads = 0;
export function quotesLoadCount(): number {
  return quotesLoads;
}

export function initFromQuotes(
  quotes: QuoteResponse[],
  replace = false,
  uncategorised?: QuoteResponse[],
): void {
  quotesLoads += 1;
  setState((prev) => {
    const base = replace
      ? {
          ...emptyState(),
          viewMode: prev.viewMode,
          searchQuery: prev.searchQuery,
          searchTokens: prev.searchTokens,
          tagFilter: prev.tagFilter,
          // A hide mid-collapse commits only what is still in `hiding`, so
          // dropping it here would abandon the hide unsent.
          hiding: prev.hiding,
          // What a run is landing is the playback's, not this read's: a reload of the
          // ordinary data is exactly when it must stay (the run's end hands over to it).
          live: prev.live,
        }
      : prev;
    const hidden = { ...base.hidden };
    const starred = { ...base.starred };
    const edits = { ...base.edits };
    const breaks = { ...base.breaks };
    const tags = { ...base.tags };
    const deletedBadges = { ...base.deletedBadges };
    const proposedTags = { ...base.proposedTags };

    // The floor's quotes seed the state maps too: the maps are what draws a
    // star, a hide or a tag, and what each gesture reads to decide what it
    // changes (and what its undo puts back).
    //
    // Tags and proposals are taken as the server has them, empty included, for
    // every quote in the response, merge or not: the codebook can delete a tag
    // or uninstall a framework, and AutoCode can review a proposal, behind the
    // screen's back, and a merge that only ever added kept them drawn (R3).
    // Quotes not in the response are left as they are.
    //
    // A refetch can land while a gesture's write is unanswered (an AutoCode run
    // finishing mid-curation), and its response may predate the write: for a
    // star, hide, edit, tag, deleted badge or proposal review still in flight,
    // keep what the screen shows.
    const keep = <T,>(map: Record<string, T>, from: Record<string, T>, id: string) => {
      if (id in from) map[id] = from[id];
      else delete map[id];
    };
    for (const q of [...quotes, ...(uncategorised ?? [])]) {
      if (unsettled.has(`hidden:${q.dom_id}`)) keep(hidden, prev.hidden, q.dom_id);
      else if (q.is_hidden) hidden[q.dom_id] = true;
      if (unsettled.has(`starred:${q.dom_id}`)) keep(starred, prev.starred, q.dom_id);
      else if (q.is_starred) starred[q.dom_id] = true;
      if (unsettled.has(`edits:${q.dom_id}`)) keep(edits, prev.edits, q.dom_id);
      else if (q.edited_text) edits[q.dom_id] = q.edited_text;
      if (unsettled.has(`breaks:${q.dom_id}`)) keep(breaks, prev.breaks, q.dom_id);
      else if (q.researcher_breaks != null) breaks[q.dom_id] = [...q.researcher_breaks];
      else delete breaks[q.dom_id];
      const reviewing = reviewsInFlight.has(q.dom_id);
      if (tagWriteUnanswered(q.dom_id) || reviewing) {
        // The response may predate it: keep what the screen shows.
        if (prev.tags[q.dom_id]) tags[q.dom_id] = prev.tags[q.dom_id];
        else delete tags[q.dom_id];
      } else if (q.tags.length > 0) tags[q.dom_id] = [...q.tags];
      else delete tags[q.dom_id];
      if (writeUnansweredOn("badges", q.dom_id)) keep(deletedBadges, prev.deletedBadges, q.dom_id);
      else if (q.deleted_badges.length > 0) deletedBadges[q.dom_id] = [...q.deleted_badges];
      if (reviewing) keep(proposedTags, prev.proposedTags, q.dom_id);
      else if (q.proposed_tags.length > 0) proposedTags[q.dom_id] = [...q.proposed_tags];
      else delete proposedTags[q.dom_id];
    }

    // Merge quotes by dom_id (idempotent): both islands call this with the
    // full set on mount, so a plain concat would double-count. Last writer
    // wins per dom_id.
    const byId = new Map<string, QuoteResponse>();
    if (!replace) for (const q of base.quotes) byId.set(q.dom_id, q);
    for (const q of quotes) byId.set(q.dom_id, q);
    const mergedQuotes = [...byId.values()];

    return {
      ...base,
      hidden,
      starred,
      edits,
      breaks,
      tags,
      deletedBadges,
      proposedTags,
      quotes: mergedQuotes,
      uncategorised: uncategorised ?? base.uncategorised,
    };
  });
}

/** Publish what an AutoCode run has landed on screen (the playback store's only write here). */
export function setLiveOverlay(live: LiveOverlay): void {
  if (state.live === live) return;
  setState((prev) => ({ ...prev, live }));
}

/**
 * Seed researcher heading renames (Phase 2 — section identity) into the same
 * `edits` map as quote edits, keyed by the durable id
 * (`section-cluster-{id}:title`, `theme-group-{id}:desc`, ...).
 *
 * Display reads the server-resolved `edited_label`/`edited_description`
 * fields; this seeding is what a rename's undo reads to put the previous name
 * back (`setEdit`'s `before`), so without it an undo cleared the heading.
 */
export function initHeadingEdits(
  sections: SectionResponse[],
  themes: ThemeResponse[],
): void {
  setState((prev) => {
    const edits = { ...prev.edits };
    for (const s of sections) {
      if (s.edited_label != null)
        edits[`section-cluster-${s.cluster_id}:title`] = s.edited_label;
      if (s.edited_description != null)
        edits[`section-cluster-${s.cluster_id}:desc`] = s.edited_description;
    }
    for (const t of themes) {
      if (t.edited_label != null)
        edits[`theme-group-${t.theme_id}:title`] = t.edited_label;
      if (t.edited_description != null)
        edits[`theme-group-${t.theme_id}:desc`] = t.edited_description;
    }
    return { ...prev, edits };
  });
}

/** Clear all state. Used for test isolation and before re-fetch. */
export function resetStore(): void {
  state = emptyState();
  unsettled.clear();
  breaksInFlight.clear();
  reviewsInFlight.clear();
  searchPeople = undefined;
  lastUsedTag = null;
  listeners.forEach((l) => l());
}

// ── Writes ───────────────────────────────────────────────────────────────

type Updater = (s: QuotesState) => QuotesState;

/** One value a gesture changes, keyed (`starred:q1`, `tags:q1:trust`), with the
 *  store as it was before the gesture and as the gesture leaves it. */
interface Change {
  key: string;
  /** The quote (or edits key) it is about, as the server names it back. */
  id: string;
  before: Updater;
  after: Updater;
}

/** A key with writes not yet answered: how many, the value the server is
 *  known to hold, and whether any write since that value failed. */
interface Unsettled {
  count: number;
  server: Updater;
  failed: boolean;
}

const unsettled = new Map<string, Unsettled>();

/**
 * Send a gesture's change. A write that fails has already said why ("Couldn't
 * save"); once every write on a key is answered, a key whose last answer was
 * a failure is put back to the value the server is known to hold, so the
 * star, hide, tag or edit does not stay drawn as if it had saved.
 *
 * That value is the one before the first unanswered write, moved on by each
 * write that lands, so a later gesture that saved keeps its value (a star made
 * again after a failed one stays), and two failures in a row go back to before
 * both. Resolves with how much of this write landed, and never rejects: the
 * write has already said why it failed.
 */
function send(write: Promise<void>, changes: Change[]): Promise<Landed> {
  for (const c of changes) {
    const u = unsettled.get(c.key);
    if (u) u.count += 1;
    else unsettled.set(c.key, { count: 1, server: c.before, failed: false });
  }
  const answered = (landedFor: (c: Change) => boolean) => {
    for (const c of changes) {
      const u = unsettled.get(c.key);
      if (!u) continue; // the store was reset meanwhile
      u.count -= 1;
      if (landedFor(c)) {
        u.server = c.after;
        u.failed = false;
      } else {
        u.failed = true;
      }
      if (u.count > 0) continue;
      unsettled.delete(c.key);
      if (u.failed) setState(u.server);
    }
  };
  return write.then(
    () => {
      answered(() => true);
      return "all";
    },
    (err: unknown) => {
      // A write the server could only partly place names the quotes it could
      // not (a re-run removed them); the rest landed.
      const unresolved = (err as ApiError | null)?.unresolved;
      const landed = unresolved ? (c: Change) => !unresolved.includes(c.id) : () => false;
      answered(landed);
      // The quote is gone from the server: re-read, so it leaves the screen
      // rather than invite the same gesture again (RE#20, decision #21).
      if (unresolved?.length) document.dispatchEvent(new CustomEvent("bn:tags-changed"));
      return changes.some(landed) ? "some" : "none";
    },
  );
}

/** How much of a write landed. A gesture that writes nothing lands "all":
 *  nothing it meant to change is left unsaved. */
type Landed = "all" | "some" | "none";

const LANDED: Promise<Landed> = Promise.resolve("all");

/** An undo or redo none of whose write landed fails, so the stack keeps it
 *  where it was and Edit still offers it (R9). One that partly landed has
 *  moved: the quotes it could not place are gone (a re-run removed them), and
 *  offering it again would fail the same way for ever. */
function mustLand(written: Promise<Landed>): Promise<void> {
  return written.then((landed) => {
    if (landed === "none") throw new Error("not saved");
  });
}

/**
 * Put a gesture on the undo stack. Its undo and redo are the gesture's
 * internal `write*` twin with recording off. A gesture none of whose write
 * landed never happened, so its entry is withdrawn and Edit ▸ Undo names the
 * act before it (decision #15); one that partly landed keeps it, and so does
 * one an undo has already run on (`dropUndo`).
 */
function recordGesture(
  action: string,
  written: Promise<Landed>,
  undo: () => Promise<Landed>,
  redo: () => Promise<Landed>,
): void {
  // An undo or redo can run on the transcript page, which draws its own copy
  // of the tags, deleted badges and hidden quotes: once a step lands, it reads
  // again, as after a paragraph edit. The gesture itself is made on a quote
  // lens, with no transcript open to tell.
  const entry = {
    action,
    undo: () => mustLand(undo()).then(transcriptWritten),
    redo: () => mustLand(redo()).then(transcriptWritten),
  };
  pushUndo(entry);
  void written.then((landed) => {
    if (landed === "none") dropUndo(entry);
  });
}

/** Whether a write of this kind (`tags`, `badges`) on this quote is still
 *  unanswered. The prefix ends at a colon, so `q-1` never matches `q-10`. */
function writeUnansweredOn(kind: "tags" | "badges", domId: string): boolean {
  const prefix = `${kind}:${domId}:`;
  for (const k of unsettled.keys()) if (k.startsWith(prefix)) return true;
  return false;
}

/** Whether a tag write on this quote is still unanswered. */
function tagWriteUnanswered(domId: string): boolean {
  return writeUnansweredOn("tags", domId);
}

/** Proposal accepts and denies not yet answered, per quote. They go straight
 *  to the server rather than through `send`, so they are counted here. */
const reviewsInFlight = new Map<string, number>();

function trackReview(domId: string, review: Promise<unknown>): void {
  reviewsInFlight.set(domId, (reviewsInFlight.get(domId) ?? 0) + 1);
  const done = () => {
    const n = (reviewsInFlight.get(domId) ?? 1) - 1;
    if (n > 0) reviewsInFlight.set(domId, n);
    else reviewsInFlight.delete(domId);
  };
  review.then(done, done);
}

function withFlag(key: "starred" | "hidden", id: string, on: boolean): Updater {
  return (s) => {
    if (!!s[key][id] === on) return s;
    const map = { ...s[key] };
    if (on) map[id] = true;
    else delete map[id];
    return { ...s, [key]: map };
  };
}

function withEdit(key: string, text: string | undefined): Updater {
  return (s) => {
    if (s.edits[key] === text) return s;
    const edits = { ...s.edits };
    if (text === undefined) delete edits[key];
    else edits[key] = text;
    return { ...s, edits };
  };
}

/** The tag's row when it has one the server knows: a tag made up on the page has none yet. */
const rowOf = (tag: TagResponse): number | undefined =>
  tag.id != null && tag.id > 0 ? tag.id : undefined;

/** Whether two tags on a quote are the same tag: by row when both carry one (two tags can share
 *  a name, N146), else by name, which is the best a just-typed tag allows. */
function sameTag(a: TagResponse, b: TagResponse): boolean {
  const ra = rowOf(a);
  const rb = rowOf(b);
  if (ra != null && rb != null) return ra === rb;
  // A tag with no row yet is a typed one, and a typed name never means the machine's sentiment
  // tag (source "pipeline", the only tags the pipeline applies): it makes the researcher's own.
  const machine = (ra != null && a.source === "pipeline") || (rb != null && b.source === "pipeline");
  return !machine && a.name.toLowerCase() === b.name.toLowerCase();
}

/** The delta that adds this tag: by row when it has one, else by name. */
const addDelta = (tag: TagResponse): CurationDelta =>
  rowOf(tag) != null ? { add_ids: [rowOf(tag)!] } : { add: [tag.name] };

/** The delta that removes this tag, and only it when it has a row. */
const removeDelta = (tag: TagResponse): CurationDelta =>
  rowOf(tag) != null ? { remove_ids: [rowOf(tag)!] } : { remove: [tag.name] };

function withTag(id: string, tag: TagResponse, index: number, on: boolean): Updater {
  return (s) => {
    const list = s.tags[id] || [];
    const has = list.some((t) => sameTag(t, tag));
    if (has === on) return s;
    const tags = { ...s.tags };
    if (on) {
      const next = [...list];
      next.splice(Math.min(index, next.length), 0, tag);
      tags[id] = next;
    } else {
      const kept = list.filter((t) => !sameTag(t, tag));
      if (kept.length > 0) tags[id] = kept;
      else delete tags[id];
    }
    return { ...s, tags };
  };
}

function withBadge(id: string, sentiment: string, deleted: boolean): Updater {
  return (s) => {
    const list = s.deletedBadges[id] || [];
    if (list.includes(sentiment) === deleted) return s;
    const deletedBadges = { ...s.deletedBadges };
    const next = deleted ? [...list, sentiment] : list.filter((b) => b !== sentiment);
    if (next.length > 0) deletedBadges[id] = next;
    else delete deletedBadges[id];
    return { ...s, deletedBadges };
  };
}

/** Put a reviewed suggestion back where it was, unless it is there already. */
function withProposal(id: string, proposal: ProposedTagBrief, index: number): Updater {
  return (s) => {
    const list = s.proposedTags[id] || [];
    if (list.some((p) => p.id === proposal.id)) return s;
    const next = [...list];
    next.splice(Math.min(index, next.length), 0, proposal);
    return { ...s, proposedTags: { ...s.proposedTags, [id]: next } };
  };
}

/** The server has no pending suggestion to review: decided already, or gone
 *  (a re-run or an uninstall removed it, 404). Putting it back would only
 *  fail the same way again. */
export function reviewedElsewhere(err: ApiError | null | undefined): boolean {
  return !!err?.reason?.startsWith("proposal_") || err?.status === 404;
}

/** The tag an accepted suggestion becomes, as the quote card builds it. */
function tagOf(proposal: ProposedTagBrief): TagResponse {
  return {
    id: proposal.tag_definition_id ?? undefined,
    name: proposal.tag_name,
    codebook_group: proposal.group_name,
    colour_set: proposal.colour_set,
    colour_index: proposal.colour_index,
    source: "autocode",
  };
}

const flagChange = (key: "starred" | "hidden", id: string, on: boolean): Change => ({
  key: `${key}:${id}`, id, before: withFlag(key, id, !on), after: withFlag(key, id, on),
});

const tagChange = (id: string, tag: TagResponse, index: number, on: boolean): Change => ({
  key: `tags:${id}:${rowOf(tag) ?? tag.name.toLowerCase()}`,
  id,
  before: withTag(id, tag, index, !on),
  after: withTag(id, tag, index, on),
});

const badgeChange = (id: string, sentiment: string, deleted: boolean): Change => ({
  key: `badges:${id}:${sentiment}`,
  id,
  before: withBadge(id, sentiment, !deleted),
  after: withBadge(id, sentiment, deleted),
});

/** Send a star or hide change for these quotes. */
function sendFlag(key: "starred" | "hidden", ids: string[], on: boolean): Promise<Landed> {
  if (ids.length === 0) return LANDED;
  const write = key === "starred" ? patchStarred(each(ids, on)) : patchHidden(each(ids, on));
  return send(write, ids.map((id) => flagChange(key, id, on)));
}

/** `{ id: value }` for each id. */
function each<T>(ids: string[], value: T): Record<string, T> {
  return Object.fromEntries(ids.map((id) => [id, value]));
}

// ── Action functions ─────────────────────────────────────────────────────

// ── Undo (docs/design-people.md §B10, contexts/UndoStore.ts) ──────────────
//
// Each gesture below records ONE entry whose undo and redo are its internal
// `write*` twin with `record` off, so an undo does not record itself (and a spy
// on the exported function never sees an undo). The inverse is
// a delta over the quotes the gesture actually changed — never a snapshot of
// the whole map, which would also revert whatever was changed since by a path
// that is not on the stack (an AutoCode accept, a refetch).

export function toggleStar(domId: string, newState: boolean): void {
  setStarred([domId], newState);
}

/**
 * Star or unstar one or more quotes as a single gesture.
 *
 * One state write and one PATCH however many quotes are passed. `toggleStar`
 * per quote once cost a full-map write each, fire-and-forget, so a bulk star
 * of n quotes sent n racing replacements of the same map.
 *
 * Direction is the caller's, but every caller should take it from
 * `starActionIsUnstar` — see the note there.
 */
export function setStarred(domIds: string[], newState: boolean, record = true): void {
  void writeStarred(domIds, newState, record);
}

/** `setStarred`, resolving with what landed (the undo stack reads it). */
function writeStarred(domIds: string[], newState: boolean, record = true): Promise<Landed> {
  // Read-only in an exported report — mutations have no server to persist to,
  // and a control that responds then silently discards on reload is a lie.
  if (isExportMode()) return LANDED;

  const targets = domIds.filter((id) => !!state.starred[id] !== newState);
  if (targets.length === 0) return LANDED;

  setState((prev) => {
    const starred = { ...prev.starred };
    for (const id of targets) {
      if (newState) starred[id] = true;
      else delete starred[id];
    }
    return { ...prev, starred };
  });
  const written = sendFlag("starred", targets, newState);
  announce(i18n.t(newState ? "announce.starred" : "announce.unstarred"));
  if (record) {
    recordGesture(
      newState ? "star" : "unstar",
      written,
      () => writeStarred(targets, !newState, false),
      () => writeStarred(targets, newState, false),
    );
  }
  return written;
}

/**
 * Restore one or more hidden quotes as a single gesture.
 *
 * One state write and one PATCH however many are passed. "Restore all" used
 * to loop a per-quote toggle, sending one full-map replacement of `/hidden`
 * per hidden quote, fire-and-forget and racing the others.
 *
 * Unhide has no collapse window — the card comes back immediately and the
 * fly-down cascade is applied by the group to the elements once they render.
 */
export function unhideQuotes(domIds: string[], record = true): void {
  void writeUnhide(domIds, record);
}

/** `unhideQuotes`, resolving with what landed. */
function writeUnhide(domIds: string[], record = true): Promise<Landed> {
  // Read-only in an exported report — mutations have no server to persist to,
  // and a control that responds then silently discards on reload is a lie.
  if (isExportMode()) return LANDED;

  const targets = domIds.filter((id) => state.hidden[id] || state.hiding.has(id));
  if (targets.length === 0) return LANDED;
  // A quote still mid-collapse was never sent as hidden: nothing to write.
  const landed = targets.filter((id) => state.hidden[id]);

  setState((prev) => {
    const hidden = { ...prev.hidden };
    const hiding = new Set(prev.hiding);
    for (const id of targets) {
      delete hidden[id];
      // A quote can be restored mid-collapse; leaving it in `hiding` would
      // render it as an empty card forever.
      hiding.delete(id);
    }
    return { ...prev, hidden, hiding };
  });
  const written = sendFlag("hidden", landed, false);
  announce(i18n.t("announce.restored"));
  if (record) {
    recordGesture(
      "unhide",
      written,
      () => writeHide(targets, false),
      () => writeUnhide(targets, false),
    );
  }
  return written;
}

/**
 * Duration of the hide collapse, in ms. Matches `.bn-hiding` in the theme CSS
 * and the frozen vanilla renderer's `_HIDE_DURATION`; the store defers the
 * commit by it so siblings finish sliding up before the card leaves the list.
 */
export const HIDE_DURATION = 300;

/**
 * Hide one or more quotes as a single gesture.
 *
 * This is the whole gesture: mark the quotes as animating, wait out the
 * collapse, then commit them to `hidden` in ONE state write and ONE PATCH.
 *
 * It replaces a per-quote path that cost O(n^2) writes for an n-quote
 * selection — the keyboard handler looped the selection calling each card's
 * registered hide handler, and each of those handlers looped the selection
 * again. Measured before the fix: 3 selected quotes produced 9 writes, 5
 * produced 25. Because `/hidden` was then a full-map replacement sent fire-
 * and-forget, those writes also raced each other, and the server kept
 * whichever landed last.
 *
 * Callers pass every quote the gesture applies to. Hiding is one-way, so
 * there is no direction argument; `unhideQuotes` restores.
 */
export function hideQuotes(domIds: string[], record = true): void {
  void writeHide(domIds, record);
}

/** `hideQuotes`, awaitable: resolves once the collapse has committed and the
 *  write has landed or rolled back (the Ask spike's card reports the outcome). */
export function hideQuotesLanded(domIds: string[]): Promise<Landed> {
  return writeHide(domIds);
}

/** `hideQuotes`, resolving with what landed once the collapse has committed. */
function writeHide(domIds: string[], record = true): Promise<Landed> {
  // Read-only in an exported report — mutations have no server to persist to,
  // and a control that responds then silently discards on reload is a lie.
  if (isExportMode()) return LANDED;

  // Skip anything already hidden or already animating. Without this a second
  // press during the collapse window schedules a duplicate commit for the
  // same quotes.
  const targets = domIds.filter((id) => !state.hidden[id] && !state.hiding.has(id));
  if (targets.length === 0) return LANDED;

  setState((prev) => {
    const hiding = new Set(prev.hiding);
    for (const id of targets) hiding.add(id);
    return { ...prev, hiding };
  });

  // ONE timer for the gesture, not one per quote. The commit is a single
  // state write and a single PATCH however many quotes are in it.
  let committed: (written: Promise<Landed>) => void = () => undefined;
  const written = new Promise<Landed>((resolve) => (committed = resolve));
  setTimeout(() => {
    // A quote restored during the collapse (⌘Z straight after a hide) has
    // already left `hiding`; committing it would hide it again behind the
    // undo's back.
    const landing = targets.filter((id) => state.hiding.has(id));
    if (landing.length === 0) {
      committed(LANDED);
      return;
    }
    setState((prev) => {
      const hidden = { ...prev.hidden };
      const hiding = new Set(prev.hiding);
      for (const id of landing) {
        hidden[id] = true;
        hiding.delete(id);
      }
      return { ...prev, hidden, hiding };
    });
    committed(sendFlag("hidden", landing, true));
    announce(i18n.t("announce.hidden"));
  }, HIDE_DURATION);

  if (record) {
    recordGesture(
      "hide",
      written,
      () => writeUnhide(targets, false),
      () => writeHide(targets, false),
    );
  }
  return written;
}

/** The undo action naming an edit to this key of the shared edits map. */
function editAction(key: string): string {
  if (key.endsWith(":desc")) return "editDescription";
  if (key.endsWith(":title")) {
    return key.startsWith("theme-group-") ? "renameTheme" : "renameSection";
  }
  return "editQuote";
}

/**
 * Set (or with `undefined`, clear) one entry of the shared edits map. One
 * state write, one PATCH of that key. The undo entry holds the entry's previous
 * value — absent meaning "never edited", which the undo restores by removing
 * the key, so the quote or heading falls back to the pipeline's text.
 */
function setEdit(key: string, text: string | undefined, record: boolean): Promise<Landed> {
  // Read-only in an exported report — mutations have no server to persist to,
  // and a control that responds then silently discards on reload is a lie.
  if (isExportMode()) return LANDED;
  const before = state.edits[key];
  if (before === text) return LANDED;
  setState((prev) => {
    const edits = { ...prev.edits };
    if (text === undefined) delete edits[key];
    else edits[key] = text;
    return { ...prev, edits };
  });
  const written = send(patchEdits({ [key]: text ?? null }), [
    { key: `edits:${key}`, id: key, before: withEdit(key, before), after: withEdit(key, text) },
  ]);
  if (record) {
    recordGesture(
      editAction(key),
      written,
      () => setEdit(key, before, false),
      () => setEdit(key, text, false),
    );
  }
  return written;
}

function withBreaks(id: string, breaks: number[] | undefined): Updater {
  return (s) => {
    if (s.breaks[id] === breaks) return s;
    const map = { ...s.breaks };
    if (breaks === undefined) delete map[id];
    else map[id] = breaks;
    return { ...s, breaks: map };
  };
}

/** Each quote's last breaks write, settled or not, so the next one waits for it. */
const breaksInFlight = new Map<string, Promise<unknown>>();

/** The words the server hashes breaks against (server/quote_breaks.py). */
const wordsOf = (t: string) => t.split(/\s+/).filter(Boolean).join(" ");

/** The pipeline's words for a quote (what it reads as with no edit). */
function pipelineText(domId: string): string {
  const q = state.quotes.find((x) => x.dom_id === domId) ?? state.uncategorised.find((x) => x.dom_id === domId);
  return q?.text ?? "";
}

/**
 * A quote's words and its own paragraph breaks, as ONE gesture: one state
 * write, one undo entry, the edit and the breaks each PATCHed to their own
 * endpoint. The breaks go with the wording they were placed in, so the server
 * stops showing them if the words change later (server/quote_breaks.py).
 * `breaks` undefined clears them (the paragraphs go back to automatic).
 */
function setQuote(
  domId: string,
  text: string | undefined,
  breaks: number[] | undefined,
  writeText: boolean,
  record: boolean,
): Promise<Landed> {
  if (isExportMode()) return LANDED;
  // The pipeline's own words are no edit: a revert hands them back as text,
  // and storing them would pin the quote against re-runs (findings 6, 36).
  if (text !== undefined && text === pipelineText(domId)) text = undefined;
  const beforeText = state.edits[domId];
  const beforeBreaks = state.breaks[domId];
  // Words the quote already reads as are no write: a revert of a quote whose
  // only change is its paragraphs would otherwise store the pipeline's words
  // as an edit, and an edit pins the quote against re-runs (finding 6).
  const readsAs = (t: string | undefined) => t ?? pipelineText(domId);
  const doText = writeText && readsAs(beforeText) !== readsAs(text);
  const wording = (doText ? text : beforeText) ?? pipelineText(domId);
  const after: Updater = (s) => withBreaks(domId, breaks)(doText ? withEdit(domId, text)(s) : s);
  setState(after);
  // The words go first and the breaks only once they have landed, each settled
  // on its own: the breaks name the wording they were placed in, so breaks
  // saved against words that failed would never show, and one request failing
  // must not roll back the other that saved (review 21 Nov, findings 2 and 9).
  // Words that fail take the breaks back with them, unsent.
  const textWrite = doText ? patchEdits({ [domId]: text ?? null }) : null;
  // Once new words land, the server stops showing breaks placed in the old
  // ones, so breaks that then fail go back to automatic, not to the old set
  // (review 25 Nov, finding 31).
  let wordsMoved = false;
  const sameWords = wordsOf(wording) === wordsOf(readsAs(beforeText));
  const textLanded = textWrite
    ? send(
        textWrite.then(() => {
          wordsMoved = !sameWords;
        }),
        [{ key: `edits:${domId}`, id: domId, before: withEdit(domId, beforeText), after: withEdit(domId, text) }],
      )
    : null;
  // One quote's breaks reach the server in gesture order: a later gesture's
  // breaks must not overtake an earlier one's, held back behind its words
  // (finding 32).
  const prior = breaksInFlight.get(domId) ?? Promise.resolve();
  const breaksWrite = Promise.all([prior, textWrite]).then(() =>
    patchQuoteBreaks({ [domId]: breaks === undefined ? null : { breaks, text: wording } }),
  );
  const settled = breaksWrite.catch(() => undefined);
  breaksInFlight.set(domId, settled);
  void settled.then(() => {
    if (breaksInFlight.get(domId) === settled) breaksInFlight.delete(domId);
  });
  const breaksLanded = send(breaksWrite, [
    {
      key: `breaks:${domId}`,
      id: domId,
      before: (s) => withBreaks(domId, wordsMoved ? undefined : beforeBreaks)(s),
      after: withBreaks(domId, breaks),
    },
  ]);
  // A gesture with no words to save is only its breaks (finding 30).
  const written = textLanded
    ? Promise.all([textLanded, breaksLanded]).then(([t, b]): Landed => (t === b ? t : "some"))
    : breaksLanded;
  if (record) {
    recordGesture(
      "editQuote",
      written,
      () => setQuote(domId, beforeText, beforeBreaks, doText, false),
      () => setQuote(domId, text, breaks, doText, false),
    );
  }
  return written;
}

/**
 * Commit a quote: its words (an edit, or the card's revert to the original),
 * its own paragraph breaks, or both, as one gesture. `newText` null leaves the
 * words as they are; `breaks` absent leaves the paragraphs as they are, and
 * `{ value: null }` hands them back to the automatic placing.
 */
export function commitEdit(
  domId: string,
  newText: string | null,
  breaks?: { value: number[] | null },
): void {
  if (breaks === undefined) {
    if (newText !== null) void setEdit(domId, newText, true);
    return;
  }
  void setQuote(domId, newText ?? state.edits[domId], breaks.value ?? undefined, newText !== null, true);
}

/**
 * Commit a section/theme heading rename.  Same path as `commitEdit`: the
 * shared edits map, one PATCH of that key.  `headingKey` is the durable-id key
 * (`section-cluster-{id}:title`, `theme-group-{id}:desc`).
 */
export function commitHeadingEdit(headingKey: string, newText: string): void {
  void setEdit(headingKey, newText, true);
}

export function addTag(domId: string, tag: TagResponse): void {
  addTagToQuotes([domId], tag);
}

/**
 * Add one tag to one or more quotes as a single gesture: one state write, one
 * PATCH, one undo entry. A selection used to loop `addTag`, one full-map
 * `/tags` replacement per quote, fire-and-forget and racing the others — and
 * an undo of that loop would have raced the same way.
 *
 * Case-insensitive duplicates are skipped (the single source of truth for
 * that rule — manual adds, quick-apply and the sidebar all come through here).
 */
export function addTagToQuotes(domIds: string[], tag: TagResponse, record = true): void {
  void writeTagAdd(domIds, tag, record);
}

/** `addTagToQuotes`, resolving with what landed. */
function writeTagAdd(domIds: string[], tag: TagResponse, record = true): Promise<Landed> {
  // Read-only in an exported report — mutations have no server to persist to,
  // and a control that responds then silently discards on reload is a lie.
  if (isExportMode()) return LANDED;
  const targets = [...new Set(domIds)].filter(
    (id) => !(state.tags[id] || []).some((t) => sameTag(t, tag)),
  );
  if (targets.length === 0) return LANDED;
  setState((prev) => {
    const tags = { ...prev.tags };
    for (const id of targets) tags[id] = [...(tags[id] || []), tag];
    return { ...prev, tags };
  });
  const written = send(
    patchTags(each(targets, addDelta(tag))),
    targets.map((id) => tagChange(id, tag, Infinity, true)),
  );
  lastUsedTag = tag;
  announce(i18n.t("announce.tagAdded", { name: tag.name }));
  if (record) {
    recordGesture(
      "addTag",
      written,
      () => removeTagFromQuotes(targets, tag),
      () => writeTagAdd(targets, tag, false),
    );
  }
  return written;
}

/** Remove a tag from several quotes in one write. Undo's inverse of `addTagToQuotes`;
 *  not a gesture of its own, so it records nothing. */
function removeTagFromQuotes(domIds: string[], tag: TagResponse): Promise<Landed> {
  if (isExportMode()) return LANDED;
  const targets = domIds.filter((id) => (state.tags[id] || []).some((t) => sameTag(t, tag)));
  if (targets.length === 0) return LANDED;
  const removed: Record<string, { tag: TagResponse; index: number }> = {};
  for (const id of targets) {
    const list = state.tags[id] || [];
    const index = list.findIndex((t) => sameTag(t, tag));
    removed[id] = { tag: list[index], index };
  }
  setState((prev) => {
    const tags = { ...prev.tags };
    for (const id of targets) {
      tags[id] = (tags[id] || []).filter((t) => !sameTag(t, tag));
      if (tags[id].length === 0) delete tags[id];
    }
    return { ...prev, tags };
  });
  const written = send(
    patchTags(each(targets, removeDelta(tag))),
    targets.map((id) => tagChange(id, removed[id].tag, removed[id].index, false)),
  );
  announce(i18n.t("announce.tagRemoved", { name: tag.name }));
  return written;
}

/** Remove the tag the × points at. `tagId` is its row: with it, only that tag goes, even when
 *  another on the quote has the same name; without it (a tag typed since the last read) the name
 *  is all there is. */
export function removeTag(domId: string, tagName: string, record = true, tagId?: number): void {
  void writeTagRemove(domId, tagName, record, tagId);
}

/** `removeTag`, resolving with what landed. */
function writeTagRemove(
  domId: string,
  tagName: string,
  record = true,
  tagId?: number,
): Promise<Landed> {
  // Read-only in an exported report — mutations have no server to persist to,
  // and a control that responds then silently discards on reload is a lie.
  if (isExportMode()) return LANDED;
  const existing = state.tags[domId] || [];
  // With no id the × is on a tag typed since the last read, and a typed name never means the
  // machine's sentiment tag (the one with a row and source "pipeline"): a typed "frustration"
  // sits beside the pipeline's, and its × must not find the machine's row first.
  const pointedAt = (t: TagResponse) =>
    tagId != null && tagId > 0
      ? t.id === tagId
      : t.name === tagName && !(rowOf(t) != null && t.source === "pipeline");
  const index = existing.findIndex(pointedAt);
  if (index < 0) return LANDED;
  const removed = existing[index];
  setState((prev) => {
    const tags = { ...prev.tags };
    tags[domId] = (tags[domId] || []).filter((t) => !pointedAt(t));
    if (tags[domId].length === 0) delete tags[domId];
    return { ...prev, tags };
  });
  const written = send(
    patchTags({ [domId]: removeDelta(removed) }),
    [tagChange(domId, removed, index, false)],
  );
  announce(i18n.t("announce.tagRemoved", { name: tagName }));
  if (record) {
    recordGesture(
      "removeTag",
      written,
      () => restoreTag(domId, removed, index),
      () => writeTagRemove(domId, tagName, false, tagId),
    );
  }
  return written;
}

/** Put a removed tag back where it was, applied as it was: an accepted
 *  suggestion comes back AutoCode, not as the researcher's own (decision #14). */
function restoreTag(domId: string, tag: TagResponse, index: number): Promise<Landed> {
  if (isExportMode()) return LANDED;
  const existing = state.tags[domId] || [];
  if (existing.some((t) => sameTag(t, tag))) return LANDED;
  setState((prev) => {
    const tags = { ...prev.tags };
    const list = [...(tags[domId] || [])];
    list.splice(Math.min(index, list.length), 0, tag);
    tags[domId] = list;
    return { ...prev, tags };
  });
  const asApplied = tag.source && tag.source !== "human" ? { source: tag.source } : {};
  const written = send(
    patchTags({ [domId]: { ...addDelta(tag), ...asApplied } }),
    [tagChange(domId, tag, index, true)],
  );
  announce(i18n.t("announce.tagAdded", { name: tag.name }));
  return written;
}

/** Delete a sentiment badge from a quote. The card calls these tags (its
 *  Restore tags button undeletes them), so Edit ▸ Undo names it Remove Tag. */
export function deleteBadge(domId: string, sentiment: string, record = true): void {
  void writeBadgeDelete(domId, sentiment, record);
}

/** `deleteBadge`, resolving with what landed. */
function writeBadgeDelete(domId: string, sentiment: string, record = true): Promise<Landed> {
  // Read-only in an exported report — mutations have no server to persist to,
  // and a control that responds then silently discards on reload is a lie.
  if (isExportMode()) return LANDED;
  if ((state.deletedBadges[domId] || []).includes(sentiment)) return LANDED;
  setState(withBadge(domId, sentiment, true));
  const written = send(patchDeletedBadges({ [domId]: { add: [sentiment] } }), [
    badgeChange(domId, sentiment, true),
  ]);
  if (record) {
    recordGesture(
      "removeTag",
      written,
      () => writeBadgeRestore(domId, [sentiment]),
      () => writeBadgeDelete(domId, sentiment, false),
    );
  }
  return written;
}

/** The card's Restore tags: every deleted badge on the quote back. Itself the
 *  reversal of deletes, so not an act on the undo stack. */
export function restoreBadges(domId: string): void {
  void writeBadgeRestore(domId, state.deletedBadges[domId] ?? []);
}

/** Put these deleted badges back, those still deleted. Undo's inverse of
 *  `deleteBadge`, and `restoreBadges`; records nothing. */
function writeBadgeRestore(domId: string, sentiments: string[]): Promise<Landed> {
  // Read-only in an exported report — mutations have no server to persist to,
  // and a control that responds then silently discards on reload is a lie.
  if (isExportMode()) return LANDED;
  const deleted = state.deletedBadges[domId] ?? [];
  const restored = sentiments.filter((b) => deleted.includes(b));
  if (restored.length === 0) return LANDED;
  setState((prev) => restored.reduce((s, b) => withBadge(domId, b, false)(s), prev));
  return send(
    patchDeletedBadges({ [domId]: { remove: restored } }),
    restored.map((b) => badgeChange(domId, b, false)),
  );
}

export function acceptProposedTag(
  domId: string,
  proposalId: number,
  tag: TagResponse,
): void {
  // Read-only in an exported report — mutations have no server to persist to,
  // and a control that responds then silently discards on reload is a lie.
  if (isExportMode()) return;
  const offered = state.proposedTags[domId] || [];
  const index = offered.findIndex((p) => p.id === proposalId);
  const proposal = offered[index];
  // A suggestion can name a tag the quote already has (the server allows it):
  // then the accept adds nothing, and a failure must not take that tag away.
  const had = (state.tags[domId] || []).some((t) => sameTag(t, tag));
  setState((prev) => {
    const proposedTags = { ...prev.proposedTags };
    proposedTags[domId] = (proposedTags[domId] || []).filter((p) => p.id !== proposalId);
    if (proposedTags[domId].length === 0) delete proposedTags[domId];

    const tags = { ...prev.tags };
    if (!had) tags[domId] = [...(tags[domId] || []), tag];
    // No tag write: acceptProposal makes the tag on the server.
    return { ...prev, proposedTags, tags };
  });
  // A failure said nothing and left the tag drawn (R5). Now it says so and the
  // screen follows the server: accepted elsewhere keeps the tag (no message:
  // that is what was asked), denied elsewhere or gone (404) drops it, anything
  // else puts the suggestion back as well.
  const accept = acceptProposal(proposalId);
  trackReview(domId, accept);
  accept.catch((err: ApiError) => {
    console.error("Accept proposal failed:", err);
    if (err?.reason === "proposal_accepted") return;
    toastSaveFailed(err);
    if (!had) setState(withTag(domId, tag, Infinity, false));
    if (!reviewedElsewhere(err) && proposal) setState(withProposal(domId, proposal, index));
  });
}

export function denyProposedTag(domId: string, proposalId: number): void {
  // Read-only in an exported report — same reason as acceptProposedTag above.
  // This guard is load-bearing beyond the click: the proposed badge also binds
  // a document-level `d` shortcut while hovered or focused, which no CSS rule
  // can reach.
  if (isExportMode()) return;
  const offered = state.proposedTags[domId] || [];
  const index = offered.findIndex((p) => p.id === proposalId);
  const proposal = offered[index];
  setState((prev) => {
    const proposedTags = { ...prev.proposedTags };
    proposedTags[domId] = (proposedTags[domId] || []).filter((p) => p.id !== proposalId);
    if (proposedTags[domId].length === 0) delete proposedTags[domId];
    return { ...prev, proposedTags };
  });
  // As accept: say so, and follow the server. Accepted elsewhere shows the tag.
  const deny = denyProposal(proposalId);
  trackReview(domId, deny);
  deny.catch((err: ApiError) => {
    console.error("Deny proposal failed:", err);
    if (err?.reason === "proposal_denied") return;
    toastSaveFailed(err);
    if (!proposal) return;
    if (err?.reason === "proposal_accepted") setState(withTag(domId, tagOf(proposal), Infinity, true));
    else if (!reviewedElsewhere(err)) setState(withProposal(domId, proposal, index));
  });
}

// ── Toolbar actions (Step 4) ─────────────────────────────────────────

// The project's people (GET /people), when something has fetched them: the Mac
// app's search does. A token for a typed code names the person from here, as a
// token chosen from the menu does; without it, from the name on their quotes.
let searchPeople: Record<string, SearchPerson> | undefined;

export function setSearchPeople(map: Record<string, SearchPerson> | undefined): void {
  searchPeople = map;
}

export function getSearchPeople(): Record<string, SearchPerson> | undefined {
  return searchPeople;
}

/**
 * Set the search query. No API call — UI-only state.
 *
 * A speaker code typed as a word and followed by a space ("p3 ", "M1 ")
 * becomes a person token and leaves the text: codes are how researchers name
 * people, and the space is what tells "m1" from the start of "m11". Only codes
 * of people with a quote that is not hidden count, so a token never names
 * someone whose every quote is hidden.
 */
export function setSearchQuery(query: string): void {
  setState((prev) => {
    let byCode: Map<string, { code: string; name?: string }> | null = null;
    const codeOf = (word: string): string | null => {
      if (!byCode) {
        byCode = new Map();
        for (const q of prev.quotes) {
          const code = q.participant_id;
          if (!code || prev.hidden[q.dom_id]) continue;
          const seen = byCode.get(foldKey(code));
          const name = q.speaker_name && q.speaker_name !== code ? q.speaker_name : undefined;
          if (!seen) byCode.set(foldKey(code), { code, name });
          else if (!seen.name && name) seen.name = name;
        }
      }
      return byCode.get(foldKey(word))?.code ?? null;
    };
    const taken = takeCodeTokens(query, codeOf);
    if (taken.codes.length === 0) {
      return prev.searchQuery === query ? prev : { ...prev, searchQuery: query };
    }
    const searchTokens = prev.searchTokens.slice();
    for (const code of taken.codes) {
      const token = personToken(code, searchPeople?.[code], byCode!.get(foldKey(code))?.name);
      if (!searchTokens.some((t) => sameSubject(t, token))) searchTokens.push(token);
    }
    return { ...prev, searchQuery: taken.query, searchTokens };
  });
}

/**
 * Add a person or tag token. A token for a person or tag already present is
 * ignored, so choosing the same suggestion twice changes nothing.
 */
export function addSearchToken(token: SearchToken): void {
  setState((prev) =>
    prev.searchTokens.some((t) => sameSubject(t, token))
      ? prev
      : { ...prev, searchTokens: [...prev.searchTokens, token] },
  );
}

/**
 * Remove the token for this person or tag (the field's ⌫ and a token menu's
 * Remove). Addressed by subject, not position, so a menu opened on one token
 * can't act on another after the list has changed under it.
 */
export function removeSearchToken(token: SearchToken): void {
  setState((prev) => {
    const searchTokens = prev.searchTokens.filter((t) => !sameSubject(t, token));
    return searchTokens.length === prev.searchTokens.length ? prev : { ...prev, searchTokens };
  });
}

/**
 * Change what the token for this person or tag means. A person takes said /
 * mentions / not; a tag takes tagged / contains / not. A mode the token can't
 * take is ignored, as is "mentions" for a person with no name to look for.
 * Addressed by subject, like removeSearchToken.
 */
export function setSearchTokenMode(subject: SearchToken, mode: PersonMode | TagMode): void {
  setState((prev) => {
    const index = prev.searchTokens.findIndex((t) => sameSubject(t, subject));
    const token = prev.searchTokens[index];
    if (!token || token.mode === mode) return prev;
    let next: SearchToken;
    if (token.kind === "person" && (PERSON_MODES as readonly string[]).includes(mode)) {
      if (mode === "mentions" && !canMention(token)) return prev;
      next = { ...token, mode: mode as PersonMode };
    } else if (token.kind === "tag" && (TAG_MODES as readonly string[]).includes(mode)) {
      next = { ...token, mode: mode as TagMode };
    } else {
      return prev;
    }
    const searchTokens = prev.searchTokens.slice();
    searchTokens[index] = next;
    return { ...prev, searchTokens };
  });
}

/** Remove every token. */
export function clearSearchTokens(): void {
  setState((prev) => (prev.searchTokens.length === 0 ? prev : { ...prev, searchTokens: [] }));
}

/**
 * Clear the whole search: the text and every token, as ⓧ and Esc do (Mail's
 * field empties to nothing). Backspacing the text away is not this: a token
 * goes one at a time.
 */
export function clearSearch(): void {
  setState((prev) =>
    prev.searchQuery === "" && prev.searchTokens.length === 0
      ? prev
      : { ...prev, searchQuery: "", searchTokens: [] },
  );
}

/** Set the view mode (all / starred). No API call — UI-only state. */
export function setViewMode(mode: "all" | "starred"): void {
  setState((prev) => ({ ...prev, viewMode: mode }));
}

/** Set the tag filter state. No API call — UI-only state. */
export function setTagFilter(filter: TagFilterState): void {
  setState((prev) => ({ ...prev, tagFilter: filter }));
}

// ── React hook ───────────────────────────────────────────────────────────

/** Subscribe to the full quotes store. Re-renders on any mutation. */
export function useQuotesStore(): QuotesState {
  return useSyncExternalStore(subscribe, getSnapshot);
}

/** Derived export counts. Cached so the snapshot is referentially stable
 *  unless total/starred actually change — `useSyncExternalStore` then bails
 *  out of re-render, so subscribing this in a layout doesn't re-render the
 *  shell on every unrelated store mutation (tag add, edit, search…). */
let cachedCounts: { total: number; starred: number } = { total: 0, starred: 0 };
function getCountsSnapshot(): { total: number; starred: number } {
  // Counts mirror the export scopes: "All" = visible quotes (excludes
  // hidden/filtered), "Starred" = visible quotes that are starred.
  const visible = getVisibleQuotes(state);
  let starred = 0;
  for (const q of visible) if (state.starred[q.dom_id]) starred++;
  const total = visible.length;
  if (total !== cachedCounts.total || starred !== cachedCounts.starred) {
    cachedCounts = { total, starred };
  }
  return cachedCounts;
}

/** Reactive {total, starred} quote counts. Stable across unrelated mutations. */
export function useQuoteCounts(): { total: number; starred: number } {
  return useSyncExternalStore(subscribe, getCountsSnapshot);
}

/**
 * Reactive per-quote starred map. The map reference is replaced only when a
 * star toggles (see toggleStar), so `useSyncExternalStore` bails on unrelated
 * mutations (tags/edits/search) — used by the shell to derive the native
 * Star⇄Unstar menu label without re-rendering on every store change.
 */
export function useStarredMap(): Record<string, boolean> {
  return useSyncExternalStore(subscribe, () => state.starred);
}

/**
 * Reactive name of the last-applied tag (for the native "Apply <name>" menu
 * label + its disabled state). Returns a primitive, so the subscription is
 * stable by value across unrelated mutations.
 */
export function useLastTagName(): string | null {
  return useSyncExternalStore(subscribe, () => lastUsedTag?.name ?? null);
}

/**
 * Whether the Star command would *unstar* rather than star — true when its
 * target set is non-empty and every target is already starred. The target is
 * the selection, or the focused quote when nothing is selected (selection wins,
 * matching the click/`s`-key intent). Pure so the native menu's Star⇄Unstar
 * label derivation is unit-testable independent of the shell.
 */
/**
 * THE direction rule for the star action, for every surface.
 *
 * The action targets the selection, or the focused quote when nothing is
 * selected, and it *unstars* only when that whole target set is already
 * starred. Mixed selection therefore stars, which is the macOS idiom (Mail's
 * Mark as Read on a mixed selection marks all read).
 *
 * It is also what the native Quotes menu reads: AppLayout pushes this value
 * over the bridge and `MenuCommands.swift` labels the item Star or Unstar
 * from it. So any caller deciding direction some other way makes the menu
 * label a lie about what its own command does.
 *
 * Until 22 Sep 2026 two callers did exactly that. The `s` key followed the
 * FOCUSED quote's state when the focus sat inside the selection, and a click
 * followed the CLICKED card's state — so selecting one starred and one
 * unstarred quote with focus on the starred one showed a menu saying "Star"
 * while `s` unstarred both. Three rules, one of them on a label.
 */
export function starActionIsUnstar(
  selectedIds: Set<string>,
  focusedId: string | null,
  starred: Record<string, boolean>,
): boolean {
  const ids =
    selectedIds.size > 0 ? Array.from(selectedIds) : focusedId ? [focusedId] : [];
  return ids.length > 0 && ids.every((id) => starred[id]);
}
