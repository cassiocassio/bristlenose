/**
 * QuoteGroup — a group of quote cards with editable heading,
 * optional description, and hidden-quotes counter.
 *
 * Quote mutation state (star, hide, edit, tags, badges, proposals)
 * lives in the shared QuotesStore (see contexts/QuotesContext.tsx).
 * This component owns only presentation-level state: animations,
 * heading edits, moderator questions, and counter dropdown.
 */

import { useState, useCallback, useRef, useMemo, useReducer, useLayoutEffect, useEffect } from "react";
import { useTranslation } from "react-i18next";
import { Counter, EditableText } from "../components";
import type { TagVocabularyGroup, TagPick } from "../components";
import type { CounterItem } from "../components/Counter";
import type {
  ModeratorQuestionResponse,
  QuoteResponse,
  TranscriptSegmentResponse,
} from "../utils/types";
import { getModeratorQuestion } from "../utils/api";
import { isExportMode } from "../utils/exportData";
import { useMomentOnPaint } from "../utils/perfMoment";
import { featureFlags } from "../utils/featureFlags";
import { formatTimecode, stripSmartQuotes } from "../utils/format";
import { speechEnd, speechStart } from "../utils/quoteTime";
import { deriveTagVisibility, isBadgeHidden } from "../utils/tagVisibility";
import { NewBadge } from "../components/NewBadge";
import { QuoteCard } from "./QuoteCard";
import type { BreaksChange } from "../hooks/useCropEdit";
import { useFocus } from "../contexts/FocusContext";
import {
  useQuotesStore,
  toggleStar,
  unhideQuotes,
  commitEdit,
  commitHeadingEdit,
  addTagToQuotes,
  removeTag,
  deleteBadge,
  restoreBadges,
  acceptProposedTag,
  denyProposedTag,
  hideQuotes,
  HIDE_DURATION,
  setStarred,
  starActionIsUnstar,
} from "../contexts/QuotesContext";
import { useSidebarSelector, shallowEqual, toggleTagGroupHidden, type SidebarState } from "../contexts/SidebarStore";
import { acceptLanding, denyLanding, removeLanding, usePlayback } from "../contexts/AutoCodePlaybackView";
import {
  liveAcceptedFor,
  liveTentative,
  mergedProposals,
  mergedTags,
  storeCarries,
} from "../utils/liveTags";

const selectHiddenAndFrameworks = (s: SidebarState) => ({ hiddenTagGroups: s.hiddenTagGroups, disabledFrameworks: s.disabledFrameworks });
import type { SearchTerm } from "../utils/searchMatch";
import { Icon } from "../components/Icon";

// ── Icons ───────────────────────────────────────────────────────────────

/**
 * Pencil — the inline edit affordance.
 *
 * Lucide's pencil rather than U+270E. The glyph renders at 0.75em of an 18px
 * heading — ~13.5px — where it is a hairline that is mostly antialiasing:
 * sampled from the shipped report, its MEDIAN ink was 1.24:1 (light) and
 * 1.44:1 (dark) against the page, well under its own token value, because
 * few of its pixels ever reach full colour. It is also drawn by whichever
 * font the OS resolves it to, so it differs across platforms. A stroked icon
 * at the text's stem lands on the token colour and renders the same everywhere.
 * Decorative because the wrapping button already carries the label.
 */
function PencilIcon() {
  return (
    <Icon name="edit" px={14} decorative />
  );
}

// ── Tag group lookup (codebook → group info) ────────────────────────────

/** Codebook group info for a tag, keyed by lowercased tag name. */
export interface TagGroupInfo {
  group: string;
  colour_set: string;
  colour_index: number;
  /** Framework id this group belongs to, or null for researcher-created groups.
   *  Used to hide a group's badges report-wide when its framework is disabled. */
  frameworkId?: string | null;
}

// ── Context expansion types ─────────────────────────────────────────────

/** Unique key for expansion state: `${sessionId}:${domId}` */
function quoteKey(sessionId: string, domId: string): string {
  return `${sessionId}:${domId}`;
}

interface QuoteExpansion {
  aboveCount: number;
  belowCount: number;
  exhaustedAbove: boolean;
  exhaustedBelow: boolean;
}

type ExpansionAction =
  | { type: "expand_above"; key: string }
  | { type: "expand_below"; key: string }
  | { type: "mark_exhausted_above"; key: string }
  | { type: "mark_exhausted_below"; key: string };

function expansionReducer(
  state: Record<string, QuoteExpansion>,
  action: ExpansionAction,
): Record<string, QuoteExpansion> {
  const prev = state[action.key] ?? { aboveCount: 0, belowCount: 0, exhaustedAbove: false, exhaustedBelow: false };
  switch (action.type) {
    case "expand_above":
      return { ...state, [action.key]: { ...prev, aboveCount: prev.aboveCount + 1 } };
    case "expand_below":
      return { ...state, [action.key]: { ...prev, belowCount: prev.belowCount + 1 } };
    case "mark_exhausted_above":
      return { ...state, [action.key]: { ...prev, exhaustedAbove: true } };
    case "mark_exhausted_below":
      return { ...state, [action.key]: { ...prev, exhaustedBelow: true } };
    default:
      return state;
  }
}

/** TranscriptCache interface matching useTranscriptCache return type. */
interface TranscriptCache {
  getSegment: (sessionId: string, segmentIndex: number) => Promise<TranscriptSegmentResponse | null>;
  getSegmentRange: (sessionId: string, fromIndex: number, toIndex: number) => Promise<TranscriptSegmentResponse[]>;
  getContextByTimecode: (sessionId: string, startSeconds: number, above: number, below: number) => Promise<{ above: TranscriptSegmentResponse[]; below: TranscriptSegmentResponse[] }>;
}

// ── Props ───────────────────────────────────────────────────────────────

interface QuoteGroupProps {
  /** Anchor ID for deep-linking / scroll, keyed on the group's id
   *  ("section-12", `groupAnchor`), so a rename never moves it. */
  anchor: string;
  /** Durable-id key base for heading edits: "section-cluster-{id}" /
   *  "theme-group-{id}", so a rename survives label drift (Phase 2 —
   *  section identity). */
  editKeyBase: string;
  /** The pipeline's label (raw) — the reset-to-original baseline. */
  label: string;
  /** The pipeline's description (raw). */
  description: string;
  /** Researcher's rename resolved from HeadingEdit; null = not renamed.
   *  Displayed in preference to `label`. */
  editedLabel?: string | null;
  editedDescription?: string | null;
  /** Phase 3 "New" flag: this group is predominantly new material. */
  isNew?: boolean;
  /** Server token of the latest new-material import (for badge dismissal). */
  newSince?: string | null;
  /** Heading edit key prefix. Narrow: the aria-label keys are looked up per case.
   *  `session` is the By session grouping (progressive lenses, Phase 2): its
   *  heading names the session and is not the researcher's to rename. */
  itemType: "section" | "theme" | "session";
  /** Visible (filtered) quotes in this group. */
  quotes: QuoteResponse[];
  /** All quotes in this group (including hidden) — for the hidden counter. */
  allQuotes?: QuoteResponse[];
  /** Full tag vocabulary for auto-suggest across all groups. */
  tagVocabulary: string[];
  /** Grouped vocabulary with codebook metadata (for structured autocomplete). */
  groupedVocabulary?: TagVocabularyGroup[];
  /** Codebook tag→group lookup for correct group assignment on manual add. */
  tagGroupMap?: Record<string, TagGroupInfo>;
  /** Whether video/audio is available (for timecode links). */
  hasMedia: boolean;
  /** Transcript cache for context expansion (optional — no expansion without it). */
  transcriptCache?: TranscriptCache;
  /** Whether any session in this project has a moderator speaker. */
  hasModerator: boolean;
  /** What QuoteCard marks in quote text (`highlightTermsOf`, utils/filter.ts). */
  highlight?: SearchTerm[];
}

export function QuoteGroup({
  anchor,
  editKeyBase,
  label,
  description,
  editedLabel = null,
  editedDescription = null,
  isNew = false,
  newSince = null,
  itemType,
  quotes,
  allQuotes,
  tagVocabulary,
  groupedVocabulary,
  tagGroupMap = {},
  hasMedia,
  transcriptCache,
  hasModerator,
  highlight,
}: QuoteGroupProps) {
  useMomentOnPaint("first-card-painted", quotes.length > 0, null, true);
  const { t } = useTranslation();
  // ── Shared quote state ─────────────────────────────────────────────────

  const store = useQuotesStore();
  const { hiddenTagGroups, disabledFrameworks } = useSidebarSelector(selectHiddenAndFrameworks, shallowEqual);

  // The hide/disable split (design-codebook-state-model.md §5), computed once:
  //  • isBadgeHidden      → quote-card badge filter (eye-hidden group ∪ disabled tag)
  //  • decoratedTagNames  → autocomplete closed-eye hint (eye-hidden, still suggests)
  //  • suppressedTagNames → dropped from autocomplete (disabled — off means off)
  const tagVisibility = useMemo(
    () => deriveTagVisibility(tagGroupMap, hiddenTagGroups, disabledFrameworks),
    [tagGroupMap, hiddenTagGroups, disabledFrameworks],
  );
  const anyBadgeHidden =
    tagVisibility.hiddenGroups.size > 0 || tagVisibility.disabledBadges.size > 0;
  const {
    selectedIds, clearSelection,
    registerHideHandler, unregisterHideHandler, registerFlashTag, unregisterFlashTag,
  } = useFocus();

  // ── Local presentation state ───────────────────────────────────────────

  // Heading/description text, read from the store's edits map (seeded from
  // the API by initHeadingEdits), so an undo or redo of a rename redraws it.
  // The props are the fallback for a render before the seed; `label` and
  // `description` stay the raw reset-to-original baseline.
  const headingText = store.edits[`${editKeyBase}:title`] ?? editedLabel ?? label;
  const headingEdited = headingText !== label;
  const [isEditingHeading, setIsEditingHeading] = useState(false);
  const descText = store.edits[`${editKeyBase}:desc`] ?? editedDescription ?? description;
  const descEdited = descText !== description;
  const [isEditingDesc, setIsEditingDesc] = useState(false);

  // Counter dropdown state.
  const [isCounterOpen, setIsCounterOpen] = useState(false);

  // Track quotes in hide animation (shown with .bn-hiding class).
  // Quotes mid-collapse come from the store — the gesture spans groups.
  const hidingIds = store.hiding;

  // Track recently-accepted tags for the accept flash animation.
  // Key: `${domId}:${tagName}`, auto-clears after 500ms.
  const [flashingTags, setFlashingTags] = useState<Set<string>>(new Set());

  // DOM refs for fly-up/fly-down animation.
  const headerRef = useRef<HTMLDivElement>(null);
  const groupRef = useRef<HTMLDivElement>(null);

  // Unhide fly-down animation: ref holds domIds awaiting animation,
  // version counter triggers the useLayoutEffect.
  const pendingUnhides = useRef<Set<string>>(new Set());
  const [unhideVersion, setUnhideVersion] = useState(0);

  // ── Context expansion state ──────────────────────────────────────────

  const [expansion, dispatchExpansion] = useReducer(expansionReducer, {});
  const [contextSegments, setContextSegments] = useState<
    Record<string, { above: TranscriptSegmentResponse[]; below: TranscriptSegmentResponse[] }>
  >({});

  // ── Moderator question state ───────────────────────────────────────────

  const LS_KEY = "bristlenose-mod-questions";

  // Which quotes have the moderator question pinned open.
  const [openQuestions, setOpenQuestions] = useState<Set<string>>(() => {
    try {
      const raw = localStorage.getItem(LS_KEY);
      return raw ? new Set(JSON.parse(raw) as string[]) : new Set();
    } catch {
      return new Set();
    }
  });

  // Cache of fetched moderator question data per quote dom_id.
  // undefined = not yet fetched, null = fetched but none found.
  const [modQuestionCache, setModQuestionCache] = useState<
    Record<string, ModeratorQuestionResponse | null>
  >({});

  // Which quote is currently showing the hover pill (only one at a time).
  const [pillVisibleFor, setPillVisibleFor] = useState<string | null>(null);

  // Timer for the 300ms hover delay.
  const hoverTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  // Ref mirrors openQuestions so hover-leave handler can read latest state.
  const openQuestionsRef = useRef(openQuestions);
  openQuestionsRef.current = openQuestions;

  // On mount, batch-fetch moderator questions for previously-open quotes.
  //
  // Every other path into this feature is a user gesture on an affordance the
  // flag withholds, so this is the one that still fires when the pill is
  // parked — a stale `bristlenose-mod-questions` entry would otherwise send a
  // request per remembered quote to render nothing.
  useEffect(() => {
    if (!featureFlags.moderatorQuestionPill) return;
    const domIds = quotes
      .filter((q) => openQuestions.has(q.dom_id) && q.segment_index > 0)
      .map((q) => q.dom_id);
    for (const domId of domIds) {
      if (modQuestionCache[domId] !== undefined) continue;
      getModeratorQuestion(domId)
        .then((data) => {
          setModQuestionCache((prev) => ({ ...prev, [domId]: data }));
        })
        .catch(() => {
          setModQuestionCache((prev) => ({ ...prev, [domId]: null }));
        });
    }
    // Only run on mount.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // ── Derived ───────────────────────────────────────────────────────────

  // Use allQuotes (includes hidden) for the counter; fall back to quotes.
  const counterSource = allQuotes ?? quotes;
  const hiddenQuotes = useMemo(
    () => counterSource.filter((q) => !!store.hidden[q.dom_id]),
    [counterSource, store.hidden],
  );

  const counterItems: CounterItem[] = useMemo(
    () =>
      hiddenQuotes.map((q) => ({
        domId: q.dom_id,
        timecode: formatTimecode(speechStart(q)),
        seconds: speechStart(q),
        endSeconds: speechEnd(q),
        participantId: q.participant_id,
        previewText: stripSmartQuotes(
          store.edits[q.dom_id] || q.text,
        ),
        hasMedia,
      })),
    [hiddenQuotes, store.edits, hasMedia],
  );

  // Tag name → colour lookup from existing quote data (for manual tag add).
  const tagColourMap = useMemo(() => {
    const map: Record<string, { colour_set: string; colour_index: number }> = {};
    for (const q of counterSource) {
      for (const t of q.tags) {
        if (t.colour_set && !map[t.name]) {
          map[t.name] = { colour_set: t.colour_set, colour_index: t.colour_index };
        }
      }
      for (const pt of q.proposed_tags) {
        if (pt.colour_set && !map[pt.tag_name]) {
          map[pt.tag_name] = { colour_set: pt.colour_set, colour_index: pt.colour_index };
        }
      }
    }
    return map;
  }, [quotes]);

  // Eye-hidden tags: still suggested, shown with a closed-eye hint, auto-unhide on
  // accept. Disabled-codebook tags are NOT here — they're suppressed below.
  const hiddenTagNames = tagVisibility.decoratedTagNames;
  // Disabled-codebook tags: dropped from autocomplete entirely (merged into the
  // TagInput exclude set on each card), so an "invisible add" can't happen.
  const disabledTagNames = tagVisibility.suppressedTagNames;

  // ── Mutation handlers ──────────────────────────────────────────────────

  const handleToggleStar = useCallback(
    (domId: string, newState: boolean) => {
      if (selectedIds.size > 0 && selectedIds.has(domId)) {
        // Bulk star — one store call, and the direction comes from the shared
        // rule rather than from `newState`. Which card you clicked used to
        // decide it, so clicking a starred card in a mixed selection unstarred
        // everything while the native menu's label said "Star".
        //
        // `starActionIsUnstar` ignores the focused id whenever the selection
        // is non-empty, which it is inside this branch, so null is correct
        // here rather than merely convenient.
        const willStar = !starActionIsUnstar(selectedIds, null, store.starred);
        setStarred(Array.from(selectedIds), willStar);
      } else {
        toggleStar(domId, newState);
      }
    },
    [selectedIds, store.starred],
  );

  const handleToggleHide = useCallback(
    (domId: string, newState: boolean) => {
      if (newState && selectedIds.size > 0 && selectedIds.has(domId)) {
        // ── Bulk hide: CSS collapse, no ghost ────────────────────────────
        // One store call for the whole selection. `hideQuotes` owns the
        // animation window and commits every quote in a single write, so
        // this costs one PUT regardless of how many are selected — and
        // because the hiding set is shared, groups other than this one
        // collapse their own cards too. Both were broken before 22 Sep 2026.
        hideQuotes(Array.from(selectedIds));
        clearSelection();
        return;
      }
      if (newState) {
        // ── Hide: fly-up ghost + CSS collapse ───────────────────────────
        // Capture rects before any state changes.
        const quoteEl = groupRef.current?.querySelector(`#${CSS.escape(domId)}`);
        const quoteRect = quoteEl?.getBoundingClientRect() ?? null;
        const badgeEl = headerRef.current?.querySelector(".bn-hidden-badge");
        let badgeRect = badgeEl?.getBoundingClientRect() ?? null;
        // First hide in group: badge doesn't exist yet (Counter returns null).
        // Use the header's top-right corner as the fly target — that's where
        // the badge will materialise once the hide completes.
        if (!badgeRect && headerRef.current) {
          const hr = headerRef.current.getBoundingClientRect();
          badgeRect = { left: hr.right - 60, top: hr.top, width: 60, height: hr.height } as DOMRect;
        }

        // Start CSS collapse (existing .bn-hiding for sibling slide-up) and
        // commit through the store, which owns the timing. The ghost below is
        // a detached clone, so it animates independently of this.
        hideQuotes([domId]);

        // Clone the quote card as a ghost overlay (before React re-renders).
        if (quoteRect && quoteEl) {
          const ghost = quoteEl.cloneNode(true) as HTMLElement;
          ghost.className = "bn-hide-ghost";
          ghost.removeAttribute("id");
          ghost.style.cssText = [
            "position: fixed",
            `left: ${quoteRect.left}px`,
            `top: ${quoteRect.top}px`,
            `width: ${quoteRect.width}px`,
            `height: ${quoteRect.height}px`,
            "margin: 0",
            "z-index: 500",
            "pointer-events: none",
            "opacity: 1",
            "overflow: hidden",
          ].join("; ");
          document.body.appendChild(ghost);

          requestAnimationFrame(() => {
            if (badgeRect) {
              ghost.style.transition = `all ${HIDE_DURATION}ms ease`;
              ghost.style.left = `${badgeRect.left}px`;
              ghost.style.top = `${badgeRect.top}px`;
              ghost.style.width = `${badgeRect.width}px`;
              ghost.style.height = "0px";
              ghost.style.opacity = "0";
            } else {
              // No badge yet (first hide) — simple fade.
              ghost.style.transition = `opacity ${HIDE_DURATION}ms ease`;
              ghost.style.opacity = "0";
            }
          });

          setTimeout(() => ghost.remove(), HIDE_DURATION + 50);
        }
      } else {
        // ── Unhide: fly-down from badge ─────────────────────────────────
        pendingUnhides.current.add(domId);
        unhideQuotes([domId]);
        setUnhideVersion((v) => v + 1);
      }
    },
    [selectedIds, clearSelection],
  );

  // Register hide handlers for keyboard shortcut (h) — so the animated
  // hide path in handleToggleHide runs instead of the raw store toggle.
  const handleToggleHideRef = useRef(handleToggleHide);
  handleToggleHideRef.current = handleToggleHide;
  useEffect(() => {
    const ids = quotes.map((q) => q.dom_id);
    for (const id of ids) {
      registerHideHandler(id, () => handleToggleHideRef.current(id, true));
    }
    return () => {
      for (const id of ids) {
        unregisterHideHandler(id);
      }
    };
  }, [quotes, registerHideHandler, unregisterHideHandler]);

  // Register flash-tag handlers for double-t quick-repeat visual feedback.
  useEffect(() => {
    const ids = quotes.map((q) => q.dom_id);
    for (const id of ids) {
      registerFlashTag(id, (tagName: string) => {
        const flashKey = `${id}:${tagName}`;
        setFlashingTags((prev) => new Set(prev).add(flashKey));
        setTimeout(() => {
          setFlashingTags((prev) => {
            const next = new Set(prev);
            next.delete(flashKey);
            return next;
          });
        }, 500);
      });
    }
    return () => {
      for (const id of ids) {
        unregisterFlashTag(id);
      }
    };
  }, [quotes, registerFlashTag, unregisterFlashTag]);

  // Fly-down animation: runs after unhidden quotes enter the DOM.
  // useLayoutEffect fires before paint, so the user never sees a flash.
  useLayoutEffect(() => {
    if (pendingUnhides.current.size === 0) return;
    const ids = new Set(pendingUnhides.current);
    pendingUnhides.current.clear();

    const badgeEl = headerRef.current?.querySelector(".bn-hidden-badge");
    let badgeRect = badgeEl?.getBoundingClientRect() ?? null;
    // Unhide-all: badge vanishes (count → 0) before this effect runs.
    // Fall back to the header's right edge — same pattern as hide path.
    if (!badgeRect && headerRef.current) {
      const hr = headerRef.current.getBoundingClientRect();
      badgeRect = { left: hr.right - 60, top: hr.top, width: 60, height: hr.height } as DOMRect;
    }

    // Stagger: 150ms between each quote for unhide-all cascade.
    // Single unhide: stagger = 0, no delay.
    let index = 0;
    ids.forEach((domId) => {
      const quoteEl = groupRef.current?.querySelector(
        `#${CSS.escape(domId)}`,
      ) as HTMLElement | null;
      if (!quoteEl) return;

      const quoteRect = quoteEl.getBoundingClientRect();

      if (badgeRect) {
        const dy = badgeRect.top - quoteRect.top;
        const stagger = index * 150;

        quoteEl.style.transform = `translateY(${dy}px) scaleY(0.01)`;
        quoteEl.style.transformOrigin = "top right";
        quoteEl.style.opacity = "0";
        quoteEl.style.transition = "none";

        setTimeout(() => {
          requestAnimationFrame(() => {
            quoteEl.style.transition = `all ${HIDE_DURATION}ms ease`;
            quoteEl.style.transform = "";
            quoteEl.style.opacity = "1";
          });
        }, stagger);

        setTimeout(() => {
          quoteEl.style.transition = "";
          quoteEl.style.transform = "";
          quoteEl.style.transformOrigin = "";
          quoteEl.style.opacity = "";
        }, stagger + HIDE_DURATION + 50);
      }
      index++;
    });
  }, [unhideVersion]);

  // Cleanup: remove orphaned ghost divs on unmount.
  useEffect(() => {
    return () => {
      document.querySelectorAll(".bn-hide-ghost").forEach((el) => el.remove());
    };
  }, []);

  const handleEditCommit = useCallback(
    (domId: string, newText: string | null, breaks?: BreaksChange) => {
      commitEdit(domId, newText, breaks);
    },
    [],
  );

  const handleTagAdd = useCallback(
    (domId: string, tagName: string, pick?: TagPick) => {
      // A typed name is never the machine's sentiment tag (the server makes the researcher's own,
      // in Uncategorised), so the sentiment group's colours and eye are not borrowed for it.
      const known = tagGroupMap[tagName.toLowerCase()];
      const typedSentiment = !pick && known?.frameworkId === "sentiment";
      const ci = typedSentiment ? undefined : tagColourMap[tagName];
      const gi = typedSentiment ? undefined : known;
      // A tag chosen from the list is that row, with its own group and colour; a typed name is
      // looked up by name, as before, and the server decides which tag of that name it means.
      const groupName = pick?.groupName ?? gi?.group ?? "Uncategorised";
      const tagPayload = {
        id: pick?.id,
        name: tagName,
        codebook_group: groupName,
        colour_set: pick?.colourSet ?? ci?.colour_set ?? gi?.colour_set ?? "",
        colour_index: pick?.colourIndex ?? ci?.colour_index ?? gi?.colour_index ?? 0,
        source: "human" as const,
      };

      // Bulk tag: apply to all selected quotes when the target is in the selection.
      const targets = selectedIds.size > 0 && selectedIds.has(domId)
        ? Array.from(selectedIds)
        : [domId];

      // One write and one undo entry for the whole selection.
      addTagToQuotes(targets, tagPayload);
      for (const id of targets) {
        // Flash animation — visual confirmation on all tag adds (Decision 7).
        const flashKey = `${id}:${tagName}`;
        setFlashingTags((prev) => new Set(prev).add(flashKey));
        setTimeout(() => {
          setFlashingTags((prev) => {
            const next = new Set(prev);
            next.delete(flashKey);
            return next;
          });
        }, 500);
      }

      // If the tag's group is hidden via eye-toggle, auto-unhide it so the
      // badge is immediately visible — the user was warned by the eye icon
      // in the autocomplete dropdown and chose the tag anyway.
      if (hiddenTagGroups.has(groupName)) {
        toggleTagGroupHidden(groupName);
      }
    },
    [tagColourMap, tagGroupMap, hiddenTagGroups, selectedIds],
  );

  const handleTagRemove = useCallback(
    (domId: string, tagName: string, tagId?: number) => {
      // An accepted tag a running AutoCode has landed: the playback decides how it goes (its
      // exclusion pinned, D2), with the card's own removal when the quote already carries it.
      const landed = liveAcceptedFor(domId, tagName, tagId, store.live);
      if (landed) {
        const own = store.tags[domId] ?? [];
        removeLanding(domId, landed, storeCarries(domId, own, landed, store.live), () =>
          removeTag(domId, tagName, true, tagId),
        );
        return;
      }
      removeTag(domId, tagName, true, tagId);
    },
    [store.tags, store.live],
  );

  const handleBadgeDelete = useCallback(
    (domId: string, sentiment: string) => {
      deleteBadge(domId, sentiment);
    },
    [],
  );

  const handleBadgeRestore = useCallback(
    (domId: string) => {
      restoreBadges(domId);
    },
    [],
  );

  // ── Proposed tag handlers ─────────────────────────────────────────────

  const handleProposedAccept = useCallback(
    (domId: string, proposalId: number, tagName: string) => {
      const landing = liveTentative(domId, proposalId, store.live);
      if (landing) {
        // A tag a running AutoCode is landing: accepted at once, never behind the playback.
        acceptLanding(domId, landing);
      } else {
        // Find the proposal to carry its colour into the accepted tag.
        const pt = (store.proposedTags[domId] || []).find((p) => p.id === proposalId);
        acceptProposedTag(domId, proposalId, {
          id: pt?.tag_definition_id ?? undefined,
          name: tagName,
          codebook_group: pt?.group_name ?? "Uncategorised",
          colour_set: pt?.colour_set ?? "",
          colour_index: pt?.colour_index ?? 0,
          source: "autocode",
        });
      }
      // Trigger accept flash animation on the new badge.
      const flashKey = `${domId}:${tagName}`;
      setFlashingTags((prev) => new Set(prev).add(flashKey));
      setTimeout(() => {
        setFlashingTags((prev) => {
          const next = new Set(prev);
          next.delete(flashKey);
          return next;
        });
      }, 500);
    },
    [store.proposedTags, store.live],
  );

  const handleProposedDeny = useCallback(
    (domId: string, proposalId: number) => {
      const landing = liveTentative(domId, proposalId, store.live);
      if (landing) denyLanding(domId, landing);
      else denyProposedTag(domId, proposalId);
    },
    [store.live],
  );

  // The cards' flashes: the researcher's own (above) and the tags a run lands accepted, from
  // the playback's own snapshot, so a flash ending never changes the quotes store.
  const playback = usePlayback();
  const cardFlashingTags = useMemo(() => {
    const landing = playback.flashingCardKeys;
    if (landing.size === 0) return flashingTags;
    return new Set([...flashingTags, ...landing]);
  }, [flashingTags, playback]);

  // ── Moderator question handlers ──────────────────────────────────────

  const handleQuoteHoverEnter = useCallback((domId: string) => {
    if (hoverTimerRef.current) clearTimeout(hoverTimerRef.current);
    hoverTimerRef.current = setTimeout(() => {
      setPillVisibleFor(domId);
      hoverTimerRef.current = null;
    }, 300);
  }, []);

  const handleQuoteHoverLeave = useCallback((domId: string) => {
    if (hoverTimerRef.current) {
      clearTimeout(hoverTimerRef.current);
      hoverTimerRef.current = null;
    }
    // Don't hide pill if the question is pinned open.
    if (!openQuestionsRef.current.has(domId)) {
      setPillVisibleFor((prev) => (prev === domId ? null : prev));
    }
  }, []);

  const handlePillHoverEnter = useCallback((domId: string) => {
    // Pill is already visible — keep it alive immediately (no 300ms delay).
    if (hoverTimerRef.current) clearTimeout(hoverTimerRef.current);
    setPillVisibleFor(domId);
  }, []);

  const handlePillHoverLeave = useCallback((domId: string) => {
    if (!openQuestionsRef.current.has(domId)) {
      setPillVisibleFor((prev) => (prev === domId ? null : prev));
    }
  }, []);

  const handleToggleQuestion = useCallback((domId: string) => {
    setOpenQuestions((prev) => {
      const next = new Set(prev);
      if (next.has(domId)) {
        next.delete(domId);
      } else {
        next.add(domId);
        // Fetch if not cached.
        if (modQuestionCache[domId] === undefined) {
          getModeratorQuestion(domId)
            .then((data) => {
              setModQuestionCache((c) => ({ ...c, [domId]: data }));
            })
            .catch(() => {
              setModQuestionCache((c) => ({ ...c, [domId]: null }));
            });
        }
      }
      // Persist to localStorage.
      try {
        localStorage.setItem(LS_KEY, JSON.stringify([...next]));
      } catch { /* quota exceeded — ignore */ }
      return next;
    });
  }, [modQuestionCache]);

  // ── Counter handlers ──────────────────────────────────────────────────

  const handleCounterToggle = useCallback(() => {
    setIsCounterOpen((prev) => !prev);
  }, []);

  const handleUnhide = useCallback(
    (domId: string) => {
      handleToggleHide(domId, false);
      setIsCounterOpen(false);
    },
    [handleToggleHide],
  );

  const handleUnhideAll = useCallback(() => {
    // One store call for the whole restore, not one per hidden quote.
    //
    // The fly-down cascade is unaffected: it reads `pendingUnhides` in an
    // effect keyed on `unhideVersion`, so it already expected a batch and
    // staggers whatever it finds. Only the writes were per-quote — this
    // looped `handleToggleHide`, and each pass sent a full-map replacement
    // of `/hidden`, fire-and-forget and racing the others.
    const ids = hiddenQuotes.map((q) => q.dom_id);
    if (ids.length > 0) {
      for (const id of ids) pendingUnhides.current.add(id);
      unhideQuotes(ids);
      setUnhideVersion((v) => v + 1);
    }
    setIsCounterOpen(false);
  }, [hiddenQuotes]);

  // ── Heading/description handlers ──────────────────────────────────────

  const handleHeadingCommit = useCallback(
    (newText: string) => {
      setIsEditingHeading(false);
      // Keyed on the durable id (not the label) so the rename survives label
      // drift; committed through the store so the full edits map is sent.
      commitHeadingEdit(`${editKeyBase}:title`, newText);
    },
    [editKeyBase],
  );

  const handleDescCommit = useCallback(
    (newText: string) => {
      setIsEditingDesc(false);
      commitHeadingEdit(`${editKeyBase}:desc`, newText);
    },
    [editKeyBase],
  );

  // ── Context expansion handlers ───────────────────────────────────────

  /** Fetch context segments when expansion state changes. */
  useEffect(() => {
    if (!transcriptCache) return;

    for (const q of quotes) {
      const key = quoteKey(q.session_id, q.dom_id);
      const exp = expansion[key];
      if (!exp) continue;

      const { aboveCount, belowCount, exhaustedAbove, exhaustedBelow } = exp;
      if (aboveCount === 0 && belowCount === 0) continue;

      const cached = contextSegments[key];
      const haveAbove = cached?.above.length ?? 0;
      const haveBelow = cached?.below.length ?? 0;

      // Only fetch if we need more segments than we have (and not exhausted).
      const aboveSatisfied = haveAbove >= aboveCount || exhaustedAbove;
      const belowSatisfied = haveBelow >= belowCount || exhaustedBelow;
      if (aboveSatisfied && belowSatisfied) continue;

      if (q.segment_index >= 0) {
        // Index-based fetch.
        const aboveFrom = q.segment_index - aboveCount;
        const aboveTo = q.segment_index - 1;
        const belowFrom = q.segment_index + 1;
        const belowTo = q.segment_index + belowCount;

        Promise.all([
          aboveCount > 0 ? transcriptCache.getSegmentRange(q.session_id, aboveFrom, aboveTo) : Promise.resolve([]),
          belowCount > 0 ? transcriptCache.getSegmentRange(q.session_id, belowFrom, belowTo) : Promise.resolve([]),
        ]).then(([aboveSegs, belowSegs]) => {
          setContextSegments((prev) => ({
            ...prev,
            [key]: { above: aboveSegs, below: belowSegs },
          }));
          if (aboveCount > 0 && aboveSegs.length < aboveCount) {
            dispatchExpansion({ type: "mark_exhausted_above", key });
          }
          if (belowCount > 0 && belowSegs.length < belowCount) {
            dispatchExpansion({ type: "mark_exhausted_below", key });
          }
        }).catch(() => { /* silently fail — no context shown */ });
      } else if (q.start_timecode > 0) {
        // Timecode-based fallback.
        transcriptCache.getContextByTimecode(q.session_id, q.start_timecode, aboveCount, belowCount)
          .then(({ above: aboveSegs, below: belowSegs }) => {
            setContextSegments((prev) => ({
              ...prev,
              [key]: { above: aboveSegs, below: belowSegs },
            }));
            if (aboveCount > 0 && aboveSegs.length < aboveCount) {
              dispatchExpansion({ type: "mark_exhausted_above", key });
            }
            if (belowCount > 0 && belowSegs.length < belowCount) {
              dispatchExpansion({ type: "mark_exhausted_below", key });
            }
          }).catch(() => { /* silently fail */ });
      }
    }
    // Intentional: only re-run when expansion state changes.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [expansion, transcriptCache]);

  // ── Render ────────────────────────────────────────────────────────────

  return (
    <>
      <div className="bn-group-header" ref={headerRef}>
        <h3 id={anchor}>
          {itemType === "session" ? label : (<>
          <EditableText
            value={headingText}
            originalValue={label}
            isEditing={isEditingHeading}
            committed={headingEdited}
            onCommit={handleHeadingCommit}
            onCancel={() => setIsEditingHeading(false)}
            trigger="external"
            spacingIsNoEdit
            className="editable-text"
            data-testid={`bn-group-${anchor}-title`}
            data-edit-key={`${editKeyBase}:title`}
          />
          {" "}
          {/* Removed, not disabled, in an exported report — see the note on
              the speaker-name pencil in SessionsTable. */}
          {!isExportMode() && (
            <button
              className="edit-pencil edit-pencil-inline"
              aria-label={
                itemType === "section"
                  ? t("quotes.editSectionTitle")
                  : t("quotes.editThemeTitle")
              }
              onClick={() => setIsEditingHeading(!isEditingHeading)}
            >
              <PencilIcon />
            </button>
          )}
          <NewBadge isNew={isNew} dismissKey={editKeyBase} newSince={newSince} />
          </>)}
        </h3>
        <Counter
          count={hiddenQuotes.length}
          items={counterItems}
          isOpen={isCounterOpen}
          onToggle={handleCounterToggle}
          onUnhide={handleUnhide}
          onUnhideAll={handleUnhideAll}
          data-testid={`bn-counter-${anchor}`}
        />
      </div>
      {itemType !== "session" && (description || editedDescription) && (
        <p className="description">
          <EditableText
            value={descText}
            originalValue={description}
            isEditing={isEditingDesc}
            committed={descEdited}
            onCommit={handleDescCommit}
            onCancel={() => setIsEditingDesc(false)}
            trigger="external"
            spacingIsNoEdit
            className="editable-text"
            data-testid={`bn-group-${anchor}-desc`}
            data-edit-key={`${editKeyBase}:desc`}
          />
          {" "}
          {!isExportMode() && (
            <button
              className="edit-pencil edit-pencil-inline"
              aria-label={
                itemType === "section"
                  ? t("quotes.editSectionDescription")
                  : t("quotes.editThemeDescription")
              }
              onClick={() => setIsEditingDesc(!isEditingDesc)}
            >
              <PencilIcon />
            </button>
          )}
        </p>
      )}
      <div className="quote-group" ref={groupRef}>
        {quotes.map((q) => {
          const isHidden = !!store.hidden[q.dom_id];
          const isStarred = !!store.starred[q.dom_id];
          const editedText = store.edits[q.dom_id] ?? null;
          // With what a running AutoCode has landed folded in (utils/liveTags.ts).
          const allUserTags = mergedTags(q.dom_id, store.tags[q.dom_id] ?? [], store.live);
          const allTagNames = allUserTags.map((t) => t.name);
          const userTags = anyBadgeHidden
            ? allUserTags.filter((t) => !isBadgeHidden(tagVisibility, t.name, t.codebook_group))
            : allUserTags;
          const deletedBadgesList = store.deletedBadges[q.dom_id] ?? [];
          const allProposedTags = mergedProposals(
            q.dom_id, store.proposedTags[q.dom_id] ?? [], allUserTags, store.live,
          );
          const proposedTagsList = anyBadgeHidden
            ? allProposedTags.filter((pt) => !isBadgeHidden(tagVisibility, pt.tag_name, pt.group_name))
            : allProposedTags;

          // Quote in hide animation — render with .bn-hiding class.
          if (hidingIds.has(q.dom_id)) {
            return (
              <blockquote
                key={q.dom_id}
                id={q.dom_id}
                className="quote-card bn-hiding"
              />
            );
          }

          // ── Context expansion props ──────────────────────────────────
          const key = quoteKey(q.session_id, q.dom_id);
          const canExpand = !!transcriptCache && (q.start_timecode > 0 || q.segment_index >= 0);
          const exp = expansion[key];
          const ctx = contextSegments[key];

          return (
            <QuoteCard
              key={q.dom_id}
              quote={q}
              displayText={editedText || q.text}
              isStarred={isStarred}
              isHidden={isHidden}
              userTags={userTags}
              allTagNames={allTagNames}
              hiddenTagNames={hiddenTagNames}
              disabledTagNames={disabledTagNames}
              deletedBadges={deletedBadgesList}
              isEdited={(editedText != null && editedText !== q.text) || store.breaks[q.dom_id] != null}
              researcherBreaks={store.breaks[q.dom_id] ?? null}
              tagVocabulary={tagVocabulary}
              groupedVocabulary={groupedVocabulary}
              sessionId={q.session_id}
              hasMedia={hasMedia}
              hasModerator={hasModerator}
              proposedTags={proposedTagsList}
              flashingTags={cardFlashingTags}
              moderatorQuestion={modQuestionCache[q.dom_id] ?? null}
              isQuestionOpen={openQuestions.has(q.dom_id)}
              isPillVisible={pillVisibleFor === q.dom_id}
              canExpandAbove={canExpand}
              canExpandBelow={canExpand}
              onExpandAbove={canExpand ? () => dispatchExpansion({ type: "expand_above", key }) : undefined}
              onExpandBelow={canExpand ? () => dispatchExpansion({ type: "expand_below", key }) : undefined}
              exhaustedAbove={exp?.exhaustedAbove}
              exhaustedBelow={exp?.exhaustedBelow}
              contextAbove={ctx?.above}
              contextBelow={ctx?.below}
              onToggleStar={handleToggleStar}
              onToggleHide={handleToggleHide}
              onEditCommit={handleEditCommit}
              onTagAdd={handleTagAdd}
              onTagRemove={handleTagRemove}
              onBadgeDelete={handleBadgeDelete}
              onBadgeRestore={handleBadgeRestore}
              onProposedAccept={(proposalId, tagName) =>
                handleProposedAccept(q.dom_id, proposalId, tagName)
              }
              onProposedDeny={(proposalId) =>
                handleProposedDeny(q.dom_id, proposalId)
              }
              onToggleQuestion={handleToggleQuestion}
              onQuoteHoverEnter={handleQuoteHoverEnter}
              onQuoteHoverLeave={handleQuoteHoverLeave}
              onPillHoverEnter={handlePillHoverEnter}
              onPillHoverLeave={handlePillHoverLeave}
              highlight={highlight}
            />
          );
        })}
      </div>
    </>
  );
}
