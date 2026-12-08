/**
 * SignalsPage — React island for the Analysis tab.
 *
 * Shows signal concentration cards and heatmaps for both:
 * - **Sentiment signals** (baked into HTML as `window.BRISTLENOSE_ANALYSIS`)
 * - **Tag signals** (fetched per-codebook from `/api/projects/{id}/signals/codebooks`)
 *
 * Both views render simultaneously — sentiment cards first (typically stronger
 * signals), then tag cards, then heatmaps for each.
 *
 * Reuses existing CSS from analysis.css — emits the same class names as
 * the vanilla JS analysis.js so all styling carries over.
 */

import { useLenses } from "../contexts/ConditionStore";
import { toggleSignalWorking, useSignalWorkingOpen } from "../contexts/SignalWorkingStore";
import { Fragment, createContext, type ReactNode, useContext, useCallback, useEffect, useEffectEvent, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { Badge, Metric, MetricLabel, PersonBadge, SectionHeading, TimecodeLink } from "../components";
import { IntensityDots } from "../components/IntensityDots";
import { InspectorPanel, DimensionToggle, type InspectorSource } from "../components/InspectorPanel";
import {
  useInspectorStore,
  setInspectorSourceAndDimension,
  type InspectorDimension,
} from "../contexts/InspectorStore";
import {
  useSignalStore,
  setSignals,
  setFocusedSignalKey,
} from "../contexts/SignalStore";
import { useIsDarkAppearance } from "../hooks/useIsDarkAppearance";
import { apiGet } from "../utils/api";
import { speakerNameKey, useSessionSpeakerNames } from "../hooks/useSessionSpeakerNames";
import {
  dedupeSignals,
  groupSignalsByLocation,
  isFromSentimentLens,
  signalDomId,
} from "../utils/signalDedup";
import { adaptCodebookSignal } from "../utils/signalAdapt";
import { reportHref } from "../utils/reportHref";
import { markArrived } from "../utils/arrival";
import { featureFlags } from "../utils/featureFlags";
import { chipWords, signalAccent } from "../utils/signalChip";
import { followInApp, quotesHref, quotesPath } from "../utils/quotesLink";
import { getBarColour, getGroupBg, getTagBg } from "../utils/colours";
import { useDisplayBreaks } from "../contexts/DisplayPrefsStore";
import { breakIntoBlocks } from "../utils/breakParagraphs";
import { detectSequences, type SequenceMeta } from "../utils/sequences";
import { selectQuotes } from "../utils/quoteSelection";
import { renderLead, splitLead } from "../utils/leadSentence";
import { Icon } from "../components/Icon";
import { momentPlace, placeProps, quotesPlace } from "../utils/contextPlace";
import type {
  SignalMatrix,
  CodebookSignalsListResponse,
  SentimentSignalsData,
  SentimentSignal,
  SourceBreakdown,
  SignalEvidenceAssertion,
  UnifiedSignal,
  UnifiedQuote,
} from "../utils/types";

// ── Vanilla JS interop ─────────────────────────────────────────────────

declare global {
  interface Window {
    BRISTLENOSE_ANALYSIS?: SentimentSignalsData;
    switchToTab?: (tab: string, pushHash?: boolean) => void;
    scrollToAnchor?: (anchorId: string, opts?: { block?: string; highlight?: boolean }) => void;
  }
}

// ── Constants ─────────────────────────────────────────────────────────

/** Maximum signal cards shown per type (sentiment / tags). */
/**
 * A safety valve, not a display rule.
 *
 * This used to be 6, sliced off each of two lists — twelve cards a project, and
 * the sidebar and the cards drew from that same slice, which was the only
 * reason they could not disagree. De-duplication does the capping now: the
 * busiest project in the trial corpus lands at 20 cards over 19 locations
 * against the 12 this allowed, and cards scale with LOCATIONS rather than study
 * length, because quotes per session is near-constant. The number below exists
 * so a pathological project cannot render thousands of cards; nothing real
 * reaches it. Applied before grouping, so it can never leave a location heading
 * with half its cards.
 */
const SAFETY_CAP = 60;

/** Quotes a card shows at rest. The rest are one click away and never dropped. */
const VISIBLE_QUOTES = 4;

/** A sidecar may be quietly writing a first durable Signal snapshot for a
 * legacy study. Poll only for that absent artefact: ordinary completed
 * snapshots remain a single cheap read and offline readers never spin. */
const INITIAL_SNAPSHOT_POLL_MS = 2_000;

// ── Types ──────────────────────────────────────────────────────────────
// UnifiedSignal and UnifiedQuote are imported from utils/types.ts

/** The completed Signals artifact.  Reading it must never trigger calculation
 * or an LLM request: it is deliberately allowed to be older than later manual
 * curation while the researcher is working offline. */
interface StoredSignalSnapshot {
  snapshot: CodebookSignalsListResponse | null;
  source: string | null;
  computed_at: string | null;
  pending?: boolean;
}

/**
 * The card's hero: the group or sentiment, the score, and the control that
 * opens the working.
 *
 * One chip, because most readers need one number. Measured across a trial
 * project's 24 signals, Agreement takes 3 distinct values and Intensity 4, both
 * clustered at the bottom of their scales, while Signal is close to collinear
 * with Concentration — two of the four metrics are captions, not columns. The
 * rest is for whoever wants to audit it, so it is behind this.
 *
 * A real <button>: keyboard reachable, `aria-expanded` carrying the disclosure
 * semantics, and a focus ring matching the nav rows and the location link. The
 * caret is always drawn, just quiet — a control has to read as a control BEFORE
 * the pointer arrives, and the chip is otherwise indistinguishable from the
 * tinted chips on the same card that are not clickable.
 *
 * No new i18n key: the button's own text ("Feedback 0.60") is its accessible
 * name and `aria-expanded` says what pressing it does, which is the standard
 * disclosure pattern. i18n is parked, and a tooltip is not worth 21 locales.
 */
function SignalHero({
  signal,
  isSentiment,
  expanded,
  onToggle,
}: {
  signal: UnifiedSignal;
  isSentiment: boolean;
  expanded: boolean;
  onToggle: () => void;
}) {
  const { t } = useTranslation("enums");
  const { t: tc } = useTranslation();

  // The label is resolved server-side and arrives on the wire (a feeling, a direction, or
  // "Mixed sentiments"), and the navigation resolves it the same way (`chipWords`).
  const { raw, label, isValue } = chipWords(signal, isSentiment, t, tc);

  const classes = [
    "badge",
    "signal-card-hero",
    isValue ? `badge-${raw}` : null,
  ]
    .filter(Boolean)
    .join(" ");
  // A card that names one feeling takes that feeling's own pale fill (.badge-<value>), not the
  // sentiment codebook's one teal under words in the feeling's colour.
  const style =
    !isSentiment && !isValue && signal.colourSet
      ? { backgroundColor: getGroupBg(signal.colourSet) }
      : undefined;

  return (
    <button
      type="button"
      className={classes}
      style={style}
      aria-expanded={expanded}
      data-testid="bn-signal-hero"
      onClick={(e) => {
        // Keep the disclosure self-contained: the card is a document region,
        // not a synthetic button around this real control.
        e.stopPropagation();
        onToggle();
      }}
    >
      {/* One chip, one background. A second chip was rejected: "too complex
          visually, adds confusion — the eye will jump to a single patch of
          colour". A null flag renders nothing at all, no gap, no placeholder. */}
      {signal.flag && (
        <span className="signal-card-hero-flag">{signal.flag}:</span>
      )}
      <span className="signal-card-hero-label">{label}</span>
      <span className="signal-card-hero-score">
        {signal.compositeSignal.toFixed(2)}
      </span>
      <span className="signal-card-hero-caret" aria-hidden="true">
        <Icon name="caret" decorative />
      </span>
    </button>
  );
}

function adaptSentimentSignals(data: SentimentSignalsData): UnifiedSignal[] {
  return data.signals.map((s: SentimentSignal) => ({
    key: `${s.sourceType}|${s.location}|${s.sentiment}`,
    location: s.location,
    sourceType: s.sourceType,
    anchor: s.anchor,
    columnLabel: s.sentiment,
    colourSet: "",
    codebookName: "",
    participants: s.participants,
    nEff: s.nEff,
    meanIntensity: s.meanIntensity,
    concentration: s.concentration,
    compositeSignal: s.compositeSignal,
    quotes: s.quotes.map((q) => ({
      text: q.text,
      pid: q.pid,
      sessionId: q.sessionId,
      startSeconds: q.startSeconds,
      intensity: q.intensity,
      tagNames: [],
      colourSet: "",
      tagColourIndices: {},
    })),
  }));
}

function adaptCodebookSignals(data: CodebookSignalsListResponse): UnifiedSignal[] {
  const all: UnifiedSignal[] = [];
  for (const cb of data.codebooks) {
    for (const s of cb.signals) all.push(adaptCodebookSignal(cb, s));
  }
  return all.sort((a, b) => b.compositeSignal - a.compositeSignal);
}

// ── Heatmap maths ──────────────────────────────────────────────────────

function adjustedResidual(
  observed: number,
  rowTotal: number,
  colTotal: number,
  grandTotal: number,
): number {
  if (grandTotal === 0 || rowTotal === 0 || colTotal === 0) return 0;
  const expected = (rowTotal * colTotal) / grandTotal;
  if (expected === 0) return 0;
  const denom = Math.sqrt(
    expected * (1 - rowTotal / grandTotal) * (1 - colTotal / grandTotal),
  );
  return denom === 0 ? 0 : (observed - expected) / denom;
}

function heatCellStyle(
  count: number,
  rowTotal: number,
  colTotal: number,
  grandTotal: number,
  isDark: boolean,
): React.CSSProperties {
  if (count === 0) return {};
  const r = adjustedResidual(count, rowTotal, colTotal, grandTotal);
  const absR = Math.abs(r);
  const maxR = 4;
  let heat = Math.min(1, absR / maxR);
  if (heat < 0.05) return {};

  // Fade single-occurrence cells to ~30% heat — background noise, not clickable
  if (count === 1) heat *= 0.3;

  const hue = r > 0 ? 150 : 20;
  const chroma = 0.12 * heat;
  const lMin = isDark ? 0.25 : 0.55;
  const lMax = isDark ? 0.55 : 0.95;
  const lightness = lMax - (lMax - lMin) * heat;

  return { background: `oklch(${lightness} ${chroma} ${hue})` };
}

// ── Cell tooltip (context-only micro variant 5b) ──────────────────────

/** Tooltip position relative to the hovered cell. */
interface TooltipPos {
  top: number;
  left: number;
}

function CellTooltip({
  signal,
  allPids,
  pos,
}: {
  signal: UnifiedSignal;
  allPids: string[];
  pos: TooltipPos;
}) {
  const { t } = useTranslation();
  const accentVar = signal.colourSet
    ? getGroupBg(signal.colourSet)
    : `var(--bn-sentiment-${signal.columnLabel})`;
  const presentSet = new Set(signal.participants);
  const quotes = signal.quotes.slice(0, 2);
  const remaining = signal.quotes.length - quotes.length;

  return (
    <div
      className="cell-tooltip"
      style={{
        "--tip-accent": accentVar,
        top: pos.top,
        left: pos.left,
      } as React.CSSProperties}
      data-testid="bn-cell-tooltip"
    >
      <div className="cell-tooltip-body">
        <div className="cell-tooltip-metrics">
          <span>
            <span className="cell-tooltip-val">{signal.concentration.toFixed(1)}&times;</span> {t("signals.conc")}
          </span>
          <span>
            <span className="cell-tooltip-val">{signal.participants.length}</span>
            {" "}{t("signals.voice", { count: signal.participants.length })}
          </span>
          <span className="cell-tooltip-pips">
            {allPids.map((pid) => (
              <span
                key={pid}
                className={`cell-tooltip-pip${presentSet.has(pid) ? "" : " absent"}`}
              />
            ))}
          </span>
        </div>
        <div className="cell-tooltip-quotes">
          {quotes.map((q, i) => (
            <div key={i} className="cell-tooltip-quote">
              <span className="cell-tooltip-quote-text">{q.text}</span>
              <span className="cell-tooltip-speaker">{q.pid}</span>
            </div>
          ))}
        </div>
        {remaining > 0 && (
          <div className="cell-tooltip-footer">{t("signals.more", { count: remaining })}</div>
        )}
      </div>
    </div>
  );
}

// ── Sub-components ─────────────────────────────────────────────────────

function SourceBanner({ breakdown }: { breakdown: SourceBreakdown }) {
  const { t } = useTranslation();
  if (breakdown.total === 0) return null;
  const parts: string[] = [];
  if (breakdown.accepted > 0) parts.push(t("signals.accepted", { count: breakdown.accepted }));
  if (breakdown.pending > 0) parts.push(t("signals.pending", { count: breakdown.pending }));
  return (
    <p
      className="description"
      style={{ fontSize: "var(--bn-text-label)", marginBottom: "var(--bn-space-md)" }}
      data-testid="bn-source-banner"
    >
      {t("signals.basedOnTags", { parts: parts.join(" + "), count: breakdown.total })}
    </p>
  );
}

function EvidenceContributionArray({
  allPids,
  quotes,
  accentVar,
}: {
  allPids: string[];
  quotes: UnifiedQuote[];
  accentVar?: string;
}) {
  const { t } = useTranslation();
  const strengths = useMemo(() => {
    const totals = new Map<string, number>();
    for (const quote of quotes) {
      totals.set(quote.pid, (totals.get(quote.pid) ?? 0) + (quote.intensity || 1));
    }
    const distinct = [...new Set(totals.values())].sort((a, b) => a - b);
    return new Map(
      [...totals.entries()].map(([pid, value]) => {
        const rank = distinct.indexOf(value);
        const level = distinct.length === 1 ? 3 : Math.max(1, Math.ceil(((rank + 1) / distinct.length) * 3));
        return [pid, level];
      }),
    );
  }, [quotes]);

  return (
    <span className="evidence-contribution-array" role="group" aria-label={t("signals.evidenceContribution")}>
      {allPids.map((pid) => (
        <span
          key={pid}
          className={`evidence-contribution-cell${strengths.has(pid) ? ` strength-${strengths.get(pid)}` : " is-absent"}`}
          style={accentVar ? ({ "--card-accent": accentVar } as React.CSSProperties) : undefined}
          role="img"
          aria-label={strengths.has(pid)
            ? t("signals.evidenceContributionLevel", { participant: pid, level: strengths.get(pid) })
            : t("signals.noEvidenceContribution", { participant: pid })}
        >
          {pid}
        </span>
      ))}
    </span>
  );
}

/** Mini bar chart showing this card's signal strength relative to siblings. */
function SparkBars({
  values,
  currentIndex,
  accentVar,
}: {
  values: number[];
  currentIndex: number;
  accentVar: string;
}) {
  const maxVal = Math.max(...values);
  if (maxVal === 0) return null;
  const n = values.length;
  const maxH = 28; // matches CSS .signal-sparkbars height
  const barW = Math.floor((96 - (n - 1) * 2) / n);
  return (
    <div className="signal-sparkbars">
      {values.map((v, i) => {
        const h = Math.max(2, (v / maxVal) * maxH);
        const opacity = i === currentIndex ? 1 : Math.max(0.09, (v / maxVal) * 0.45);
        return (
          <div
            key={i}
            className="signal-sparkbar"
            style={{
              height: `${h}px`,
              width: `${barW}px`,
              background: i === currentIndex ? accentVar : "var(--bn-colour-text)",
              opacity,
            }}
          />
        );
      })}
    </div>
  );
}

/** Exported for the style guide, which draws it on fixture signals
 *  (islands/styleGuide/organisms/SignalCard.stories.tsx). */
/** How the notebook draws a signal card as the researcher's own (CardPieces.tsx). */
export interface SignalCardPieces {
  /** The place the card is about, joined to the finding. */
  place?: string;
  /** Wrap a removable piece. */
  piece: (id: string, node: ReactNode, as?: "li") => ReactNode;
  /** Words the researcher may change: the generated plain text, and how it draws at rest. */
  text: (id: string, generated: string, rich?: ReactNode) => ReactNode;
}

export function SignalCard({
  signal,
  allPids,
  isSentiment,
  isFocused,
  onSelect,
  cardRef,
  siblingSignals,
  signalIndex,
  elaborationsIn,
  pieces,
}: {
  signal: UnifiedSignal;
  /** The notebook's treatment (docs/design-notebook-editing-generated.md §0):
   *  each piece wrapped so it can be removed, the words editable, and the place
   *  joined to the finding. Absent, the card draws as the lens always has. */
  pieces?: SignalCardPieces;
  allPids: string[];
  isSentiment: boolean;
  /** Has the elaborated fetch come back? Distinguishes "no finding yet" from
   *  "no finding at all", which want different treatments. */
  elaborationsIn?: boolean;
  isFocused?: boolean;
  /** A click on the card's own surface (not a link, a control or a text selection). */
  onSelect?: () => void;
  cardRef?: (el: HTMLDivElement | null) => void;
  siblingSignals?: number[];
  signalIndex?: number;
}) {
  const { t } = useTranslation();
  const [expanded, setExpanded] = useState(false);
  const expansionRef = useRef<HTMLDivElement>(null);
  /** The quote an evidence bullet just pointed at, to flash. `n` makes a repeat click flash again. */
  const [flashRequest, setFlashRequest] = useState<{ id: string; n: number } | null>(null);
  const rootRef = useRef<HTMLDivElement | null>(null);

  const accentVar = isSentiment
    ? `var(--bn-sentiment-${signal.columnLabel})`
    : signal.colourSet
      ? getGroupBg(signal.colourSet)
      : "var(--bn-colour-accent)";
  const selectionAccent = signalAccent(signal, isSentiment);

  const concPct = Math.min(100, Math.max(0, (signal.concentration / 5) * 100));
  const agreePct = signal.nEff > 0 && allPids.length > 0
    ? Math.min(100, (signal.nEff / allPids.length) * 100)
    : 0;



  // Four open, not one. Measured over the corpus: the median card carries 4
  // quotes and the longest 56, so the cap is the tail's problem and the
  // "show all" control is the exception — 24% of merged cards exceed it.
  //
  // WHICH four is editorial, not chronological: the strongest that carry the
  // finding, plus one slot held for the voice that argues with it. Selection
  // and ordering are separable — the chosen quotes come back in
  // `(participant, time)` order, so the sequence treatment is untouched.
  const { shown: visibleQuotes, dissenting } = useMemo(
    () => selectQuotes(signal, VISIBLE_QUOTES),
    [signal],
  );
  const shownIds = new Set(visibleQuotes);
  const collapsedQuotes = signal.quotes.filter((q) => !shownIds.has(q));

  // Sequences are a property of what is DRAWN, not of the whole set: two
  // quotes 10s apart are only a run if both are on screen. Computed over the
  // visible list and the hidden list separately for that reason.
  const sequenceMetas = useMemo(() => detectSequences(visibleQuotes), [visibleQuotes]);
  const hiddenMetas = useMemo(() => detectSequences(collapsedQuotes), [collapsedQuotes]);

  // Fix: useEffect ensures expanded class is applied before maxHeight is set,
  // so both opacity and maxHeight transitions work together.
  // The measure is repeated when Break long paragraphs changes: the quotes get taller by a
  // half-line gap per break, and a pixel max-height taken before that would clip the last one.
  const breaksOn = useDisplayBreaks();
  useEffect(() => {
    if (!expansionRef.current) return;
    if (expanded) {
      expansionRef.current.style.maxHeight = `${expansionRef.current.scrollHeight}px`;
    } else {
      expansionRef.current.style.maxHeight = "0";
    }
  }, [expanded, breaksOn]);

  const toggleExpand = useCallback(() => setExpanded((prev) => !prev), []);
  /** The metrics block, minimised by default and shared by every card: opening it on
   *  one opens it on all (SignalWorkingStore). Independent of `expanded`, which owns
   *  the collapsed QUOTES, per card: two disclosures, two states. */
  const workingOpen = useSignalWorkingOpen();
  const toggleWorking = toggleSignalWorking;
  const revealEvidenceQuote = useCallback((quoteId: string) => {
    // A citation should never appear inert merely because its source is folded
    // into the overflow. Open the overflow, then flash the quote: the same fading
    // cue every link in the app gives the thing it landed on (utils/arrival.ts).
    if (!visibleQuotes.some((quote) => quote.quoteId === quoteId)) {
      setExpanded(true);
    }
    setFlashRequest((current) => ({ id: quoteId, n: (current?.n ?? 0) + 1 }));
  }, [visibleQuotes]);
  useEffect(() => {
    if (!flashRequest) return;
    const target = [...(rootRef.current?.querySelectorAll("[data-quote-id]") ?? [])]
      .find((el) => el.getAttribute("data-quote-id") === flashRequest.id);
    if (!target) return;
    markArrived(target);
    (target as HTMLElement).scrollIntoView?.({ block: "nearest", behavior: scrollBehaviour() });
  }, [flashRequest]);
  const assertions = signal.evidenceAssertions ?? [];
  const narrative = signal.elaboration ? splitLead(signal.elaboration) : null;
  const wrap = (id: string, node: ReactNode, as?: "li") => (pieces ? pieces.piece(id, node, as) : node);

  return (
    // The pointer's shortcut for what the list's row already does by keyboard; the
    // card is not itself a control, so no key handler and no role.
    // eslint-disable-next-line jsx-a11y/click-events-have-key-events, jsx-a11y/no-static-element-interactions
    <div
      // Where a reopened study comes back to (decision #182; `useAnchorReporter`).
      id={signalDomId(signal)}
      className={`signal-card${expanded ? " expanded" : ""}${isFocused ? " bn-selected" : ""}`}
      aria-current={isFocused ? "true" : undefined}
      style={{
        "--bn-signal-accent": selectionAccent,
        "--bn-signal-accent-wash": `color-mix(in srgb, ${selectionAccent} 10%, var(--bn-colour-bg))`,
        // The keyline round the selected card is the signal ink (derived in signals.css), the
        // same colour as the chip's words and the highlighted reason.
        "--bn-signal-accent-keyline": "var(--bn-signal-accent-ink)",
        "--bn-signal-accent-highlight": `color-mix(in srgb, ${selectionAccent} 18%, var(--bn-colour-bg))`,
        "--card-accent": selectionAccent,
        "--signal-card-selected-bg": "var(--bn-signal-accent-wash)",
        "--signal-card-selected-border": "var(--bn-signal-accent-keyline)",
      } as React.CSSProperties}
      data-testid="bn-signal-card"
      onClick={onSelect ? (e) => {
        // The card's own surface only: a link, a control, a highlighted reason or
        // the reader selecting words each already mean something else.
        if ((e.target as HTMLElement).closest("a, button, input, textarea, select, mark, [role='button']")) return;
        if (window.getSelection()?.toString()) return;
        onSelect();
      } : undefined}
      ref={(el: HTMLDivElement | null) => {
        rootRef.current = el;
        cardRef?.(el);
      }}
      // The pending headline block is decorative and correctly aria-hidden,
      // which left a screen-reader user with NO signal that a finding was
      // still coming — a sighted reader at least had a grey bar. Marked on the
      // card rather than announced per bar: role="status" on forty skeletons
      // would read forty announcements, which is not an improvement.
      aria-busy={!signal.signalName && !elaborationsIn ? true : undefined}
    >
      {/* The hero is emitted FIRST so the float catches the headline and the
          elaboration both — a float only affects content that follows it. The
          visual order is unchanged (it sits top-right); only the source order
          moved.

          The cost is real and not fixed: a screen reader now announces the
          chip before the finding's name. `order` would NOT fix it — it moves
          the visual rendering only, which is the classic accessibility trap.
          See design-signal-card.md §7. */}
      <div className="signal-card-top">
        <div className="signal-card-right">
          {wrap("chip", <>
          <SignalHero
            signal={signal}
            isSentiment={isSentiment}
            expanded={workingOpen}
            onToggle={toggleWorking}
          />
          {workingOpen && (
            <div className="signal-card-metrics" data-testid="bn-signal-working">
              <MetricLabel label={t("signals.metricSignal")} shortLabel={t("signals.signalLabel")} title={t("signals.signalTitle")} />
              <span className="metric-value">{signal.compositeSignal.toFixed(2)}</span>
              <span className="metric-viz">
                {siblingSignals && siblingSignals.length > 1 && signalIndex != null ? (
                  <SparkBars
                    values={siblingSignals}
                    currentIndex={signalIndex}
                    accentVar={signal.colourSet ? getBarColour(signal.colourSet) : accentVar}
                  />
                ) : null}
              </span>
              <Metric
                label={t("signals.metricConc")}
                shortLabel={t("signals.concLabel")}
                title={t("signals.concTitle")}
                displayValue={`${signal.concentration.toFixed(1)}×`}
                viz={{ type: "bar", percentage: concPct }}
              />
              <Metric
                label={t("signals.metricAgree")}
                shortLabel={t("signals.agreeLabel")}
                title={t("signals.agreeTitle")}
                displayValue={signal.nEff.toFixed(1)}
                viz={{ type: "bar", percentage: agreePct }}
              />
              <Metric
                label={t("signals.metricIntensity")}
                shortLabel={t("signals.intensityLabel")}
                title={t("signals.intensityTitle")}
                displayValue={signal.meanIntensity.toFixed(1)}
                viz={{ type: "dots", value: signal.meanIntensity }}
              />
            </div>
          )}
          </>)}
        </div>
        {/* No eyebrow on either branch. The location is the heading above this
            run of cards and is stated once there — printing it again on every
            card said the same thing three times in one viewport. The bare
            branch used to print the literal word "Section", which reads as a
            type label but only ever meant "no name was generated". */}
        <div className="signal-card-identity">
          {/* THE HEADLINE IS A FINDING, OR IT IS NOT THERE.
              It fell back to the location, which is the one string that is
              definitionally not a finding — and the location is the heading
              directly above, so every card repeated it. Worse, the lens
              fetches twice (once without elaboration, then with), so on first
              paint NO card had a name and every one of them said its location
              for three to five seconds.

              Pending: a skeleton, which says nothing false and does not make
              the card grow a headline under the reader a moment later.
              Returned and still absent: nothing. A card that cannot carry a
              finding should not pretend to. */}
          {pieces ? (
            // The place, which the lens says once above its run of cards, is
            // joined to the finding: alone in a notebook, the card must say it
            // (owner, 8 Dec 2026). A line break after the colon.
            (signal.signalName || pieces.place) && wrap("headline",
              <div className="signal-card-location">
                {pieces.place ? <span className="bn-nb-signal-place">{`${pieces.place}:`}</span> : null}
                {signal.signalName ? pieces.text("finding", signal.signalName) : null}
              </div>,
            )
          ) : signal.signalName ? (
            <div className="signal-card-location">{signal.signalName}</div>
          ) : !elaborationsIn ? (
            <div className="signal-card-location signal-card-location-pending" aria-hidden="true" />
          ) : null}
          {signal.elaboration && narrative && pieces ? (
            // The claim, and the rest when the lens shows it, as words of
            // their own (notebook_render._signal_block reads the same ids).
            <div className="signal-elaboration bn-lead-para" data-testid="signal-elaboration">
              {wrap("claim",
                <p className="bn-lead-claim"><strong>{pieces.text("claim", narrative.lead)}</strong></p>)}
              {!(assertions.length > 0 || signal.hadEvidenceAssertions) && narrative.rest
                ? wrap("rest", <p className="bn-lead-rest">{pieces.text("rest", narrative.rest)}</p>)
                : null}
            </div>
          ) : signal.elaboration && (
            <div
              className="signal-elaboration bn-lead-para"
              data-testid="signal-elaboration"
            >
              {(assertions.length > 0 || signal.hadEvidenceAssertions) && narrative ? (
                <p className="bn-lead-claim"><strong>{narrative.lead}</strong></p>
              ) : renderLead(signal.elaboration)}
            </div>
          )}
          {assertions.length > 0 && (
            <EvidenceAssertions
              assertions={assertions}
              quotes={signal.quotes}
              onRevealQuote={revealEvidenceQuote}
              pieces={pieces}
            />
          )}
          {/* Readings folded into this card. They cite essentially the same
              quotes, usually the same finding in another codebook's language —
              so spending a whole card's chrome on each spends the reader's
              attention twice for one answer. They are NOT deleted: the
              vocabulary survives here, and a researcher can see this place was
              also read that way. */}
          {featureFlags.signalAlternateReadings && signal.alternates?.length ? (
            <div className="signal-card-alternates" data-testid="bn-signal-alternates">
              {t("signals.alsoReadAs")}{" "}
              {signal.alternates.map((alt, i) => (
                <Fragment key={alt.label}>
                  {i > 0 ? ", " : ""}
                  {/* The folded reading's own claim sits in the title. It is
                      the thing that made that card worth keeping, and storing
                      it while never showing it would make it exactly the kind
                      of carried-but-unread field this change removed three of.
                      A title rather than prose: the card's own finding is what
                      is being read, and this is available, not shouting. */}
                  <span
                    className="signal-card-alternate"
                    title={alt.elaboration?.replace("||", "\u2014").trim() || undefined}
                  >
                    {alt.signalName || alt.label}
                  </span>
                </Fragment>
              ))}
            </div>
          ) : null}
        </div>
      </div>

      <div className="signal-card-quotes">
        {visibleQuotes.map((q, i) => {
          const block = (
            <QuoteBlock
              key={i}
              quote={q}
              isSentiment={isSentiment}
              sequenceMeta={sequenceMetas[i]}
              isDissenting={q === dissenting}
            />
          );
          return pieces ? <Fragment key={q.quoteId}>{wrap(`q:${q.quoteId}`, block)}</Fragment> : block;
        })}
        <div
          className="signal-card-expansion"
          ref={expansionRef}
          style={{ maxHeight: expanded ? undefined : 0 }}
        >
          {collapsedQuotes.map((q, i) => (
            <QuoteBlock
              key={i + 1}
              quote={q}
              isSentiment={isSentiment}
              sequenceMeta={hiddenMetas[i]}
            />
          ))}
        </div>
      </div>

      {wrap("footer", <div className="signal-card-footer">
        {collapsedQuotes.length > 0 ? (
          <button
            type="button"
            className="signal-card-link signal-card-toggle"
            onClick={toggleExpand}
            data-testid="bn-signal-toggle"
          >
            {expanded ? t("signals.showFewer") : t("signals.showAllQuotes", { count: signal.quotes.length })}
          </button>
        ) : (
          <span className="signal-card-link" style={{ visibility: "hidden" }}>
            {t("signals.oneQuote")}
          </span>
        )}
        <EvidenceContributionArray
          allPids={allPids}
          quotes={signal.quotes}
          accentVar={selectionAccent}
        />
      </div>)}
    </div>
  );
}

/** Smooth scrolling unless the researcher has asked their system for less motion. */
function scrollBehaviour(): ScrollBehavior {
  return typeof window !== "undefined"
    && window.matchMedia?.("(prefers-reduced-motion: reduce)").matches
    ? "auto"
    : "smooth";
}

/** Where a quote sits in the transcript: the badge and the timecode both lead here. */
function transcriptHrefFor(quote: Pick<UnifiedQuote, "sessionId" | "startSeconds">): string {
  return reportHref(`/report/sessions/${quote.sessionId}#t-${Math.floor(quote.startSeconds)}`);
}

function EvidenceAssertions({
  assertions,
  quotes,
  onRevealQuote,
  pieces,
}: {
  assertions: SignalEvidenceAssertion[];
  quotes: UnifiedQuote[];
  /** The notebook's treatment: each bullet removable and its words editable;
   *  the participant's badge stays as it is. */
  pieces?: SignalCardPieces;
  /** Flash the quote this bullet came from (opening the overflow if it is folded). */
  onRevealQuote: (quoteId: string) => void;
}) {
  const { t } = useTranslation();
  return (
    <ul className="signal-evidence-assertions" data-testid="signal-evidence-assertions">
      {assertions.map((assertion) => {
        const fragment = assertion.intervention_fragment;
        const hasValidFragment = fragment
          && fragment.start >= 0
          && fragment.end > fragment.start
          && assertion.text.slice(fragment.start, fragment.end) === fragment.text;
        const before = hasValidFragment ? assertion.text.slice(0, fragment.start) : assertion.text;
        const after = hasValidFragment ? assertion.text.slice(fragment.end) : "";
        const source = quotes.find((quote) => quote.quoteId === assertion.source_quote_id);
        const reveal = () => onRevealQuote(assertion.source_quote_id);

        const words = (
          <>
            {before}
            {hasValidFragment && (
              // The words that picked the quote out: hover shows they can be pressed, and
              // pressing flashes the quote they came from. NOT a <button>: a browser lays a
              // button out as one unbreakable box even at display:inline, so a phrase that
              // runs past the line jumped whole to the next one and stranded the words before
              // it. A span with role="button" wraps like the text around it, and takes focus
              // and Enter / Space through the handlers below.
              <span
                role="button"
                tabIndex={0}
                className="signal-evidence-highlight-button"
                title={t("signals.showEvidenceSource", { participant: assertion.participant_id })}
                onClick={(event) => {
                  event.stopPropagation();
                  reveal();
                }}
                onKeyDown={(event) => {
                  if (event.key === "Enter" || event.key === " ") {
                    event.preventDefault();
                    event.stopPropagation();
                    reveal();
                  }
                }}
              >
                <mark className="signal-evidence-highlight">{fragment.text}</mark>
              </span>
            )}
            {after}
          </>
        );
        const badge = (
            <PersonBadge
              code={assertion.participant_id}
              role="participant"
              compact
              href={source ? transcriptHrefFor(source) : undefined}
              place={source
                ? momentPlace("navigate", source.sessionId, source.startSeconds, source.sessionId)
                : undefined}
            />
        );
        if (pieces) {
          const id = `b:${assertion.id}`;
          return (
            <Fragment key={assertion.id}>
              {pieces.piece(id, <>{pieces.text(id, assertion.text, words)}{" "}{badge}</>, "li")}
            </Fragment>
          );
        }
        return (
          <li key={assertion.id}>
            {words}
            {" "}
            {/* The same badge as on the quote, doing the same thing: the transcript at that moment. */}
            {badge}
          </li>
        );
      })}
    </ul>
  );
}

/** Names by session and code, for the quote rows: the Signals payload has codes only. */
const SpeakerNames = createContext<ReadonlyMap<string, string>>(new Map());

/** Mounted only where cards show, so the empty and loading states stay one read. */
function SpeakerNamesProvider({ children }: { children: ReactNode }) {
  const names = useSessionSpeakerNames();
  return <SpeakerNames.Provider value={names}>{children}</SpeakerNames.Provider>;
}

function QuoteBlock({
  quote,
  isSentiment,
  sequenceMeta,
  isDissenting,
}: {
  quote: UnifiedQuote;
  isSentiment: boolean;
  sequenceMeta?: SequenceMeta;
  /** Took the slot reserved for a voice that argues with the finding. Marked
   *  so a reader can see the card is not only agreeing with itself. */
  isDissenting?: boolean;
}) {
  const { t } = useTranslation();
  const speakerNames = useContext(SpeakerNames);
  const transcriptHref = transcriptHrefFor(quote);
  // Break long paragraphs (the Display setting): the words as blocks, computed from the
  // text each time. Blocks are drawn only when it splits; display-prefs.css styles them.
  const breaksOn = useDisplayBreaks() === "on";
  const blocks = useMemo(() => (breaksOn ? breakIntoBlocks(quote.text) : [quote.text]), [breaksOn, quote.text]);

  const seqPos = sequenceMeta?.position ?? "solo";
  const isContinuation = seqPos === "middle" || seqPos === "last";
  const seqClass = seqPos !== "solo" ? ` seq-${seqPos}` : "";
  const cls = [
    seqClass.trim(),
    isDissenting ? "bn-dissenting" : "",
  ]
    .filter(Boolean)
    .join(" ");

  return (
    <blockquote
      className={cls || undefined}
      data-dissenting={isDissenting || undefined}
      data-quote-id={quote.quoteId || undefined}
    >
      <div className="quote-row">
        {/* The timecode plays the video, as everywhere else; the speaker badge goes to the
            transcript at that moment. */}
        <TimecodeLink
          seconds={quote.startSeconds}
          participantId={quote.pid}
          sessionId={quote.sessionId}
        />
        <span className="quote-body">
          {/* First in the body, floated right (signals.css): the intensity sits in the top
              right corner of the quote and the words flow around it. */}
          <span className="intensity-dots" title={t("signals.intensityTooltip", { value: quote.intensity })}>
            <IntensityDots value={quote.intensity} size="s" colour="var(--dot-colour, var(--bn-colour-muted))" />
          </span>
          <span className="quote-text">
            {blocks.length > 1
              ? blocks.map((block, i) => <span key={i} className="bn-block">{block}</span>)
              : quote.text}
          </span>
          {!isContinuation && (
            <>{" "}
              <span className="speaker">
                <PersonBadge
                  code={quote.pid}
                  name={speakerNames.get(speakerNameKey(quote.sessionId, quote.pid))}
                  role="participant"
                  href={transcriptHref}
                  place={momentPlace("navigate", quote.sessionId, quote.startSeconds, quote.sessionId)}
                />
              </span>
            </>
          )}
          {!isSentiment && quote.tagNames.length > 0 && quote.tagNames.map((tag) => (
            <Badge
              key={tag}
              text={tag}
              variant="readonly"
              colour={
                quote.colourSet
                  ? getTagBg(quote.colourSet, quote.tagColourIndices[tag] ?? 0)
                  : undefined
              }
              className="signal-quote-tag"
            />
          ))}
        </span>
      </div>
    </blockquote>
  );
}

function Heatmap({
  matrix,
  columnLabels,
  rowHeader,
  dimension,
  isSentiment,
  signalKeys,
  signalMap,
  allPids,
  onCellClick,
  isDark,
  topLeftContent,
}: {
  matrix: SignalMatrix | SentimentMatrixAdapter;
  columnLabels: string[];
  rowHeader: string;
  /** Logical dimension — "section" or "theme" — used for signal key lookup (not displayed). */
  dimension: "section" | "theme";
  isSentiment: boolean;
  signalKeys: Set<string>;
  signalMap: Map<string, UnifiedSignal>;
  allPids: string[];
  onCellClick: (key: string) => void;
  isDark: boolean;
  topLeftContent?: React.ReactNode;
}) {
  const { t } = useTranslation();
  const grandTotal = matrix.grand_total;

  // Tooltip hover state
  const [hoveredKey, setHoveredKey] = useState<string | null>(null);
  const [tooltipPos, setTooltipPos] = useState<TooltipPos>({ top: 0, left: 0 });
  const enterTimer = useRef<ReturnType<typeof setTimeout>>(null);
  const leaveTimer = useRef<ReturnType<typeof setTimeout>>(null);
  const wrapperRef = useRef<HTMLDivElement>(null);

  // Track which row/col is highlighted for header tinting
  const [highlightRow, setHighlightRow] = useState<string | null>(null);
  const [highlightCol, setHighlightCol] = useState<string | null>(null);

  const handleCellEnter = useCallback(
    (e: React.MouseEvent<HTMLTableCellElement>, signalKey: string, row: string, col: string) => {
      if (leaveTimer.current) clearTimeout(leaveTimer.current);
      // Capture rects before the timeout — React nulls e.currentTarget after the handler returns
      const cellRect = e.currentTarget.getBoundingClientRect();
      enterTimer.current = setTimeout(() => {
        if (!wrapperRef.current) return;
        const wrapperRect = wrapperRef.current.getBoundingClientRect();
        // Position below the cell, centred horizontally
        const tipHeight = 120; // approximate tooltip height
        const spaceBelow = window.innerHeight - cellRect.bottom;
        const placeAbove = spaceBelow < tipHeight + 12;
        const top = placeAbove
          ? cellRect.top - wrapperRect.top - tipHeight - 6
          : cellRect.bottom - wrapperRect.top + 6;
        let left = cellRect.left - wrapperRect.left + cellRect.width / 2;
        // Clamp so tooltip doesn't overflow wrapper right edge
        const wrapperWidth = wrapperRect.width;
        const tipWidth = 270; // approximate max-width of micro tooltip
        if (left + tipWidth / 2 > wrapperWidth) left = wrapperWidth - tipWidth / 2 - 8;
        if (left - tipWidth / 2 < 0) left = tipWidth / 2 + 8;
        setTooltipPos({ top, left });
        setHoveredKey(signalKey);
        setHighlightRow(row);
        setHighlightCol(col);
      }, 300);
    },
    [],
  );

  const handleCellLeave = useCallback(() => {
    if (enterTimer.current) clearTimeout(enterTimer.current);
    leaveTimer.current = setTimeout(() => {
      setHoveredKey(null);
      setHighlightRow(null);
      setHighlightCol(null);
    }, 100);
  }, []);

  const hoveredSignal = hoveredKey ? signalMap.get(hoveredKey) ?? null : null;

  if (grandTotal === 0 || matrix.row_labels.length === 0) return null;

  return (
    <div ref={wrapperRef} style={{ position: "relative" }}>
    <table className="analysis-heatmap" data-testid="bn-heatmap">
      <thead>
        <tr>
          <th>{topLeftContent ?? rowHeader}</th>
          {columnLabels.map((col) => {
            const isHl = col === highlightCol;
            const baseClass = isSentiment ? undefined : "heatmap-col-header";
            const hlClass = isHl ? (baseClass ? `${baseClass} heatmap-header-hl` : "heatmap-header-hl") : baseClass;
            return (
              <th key={col} className={hlClass || undefined}>
                {isSentiment ? (
                  <Badge text={col} variant="ai" sentiment={col} />
                ) : (
                  <span className="heatmap-col-label">{col}</span>
                )}
              </th>
            );
          })}
          <th className={isSentiment ? undefined : "heatmap-col-header"}>
            {isSentiment ? t("signals.total") : <span className="heatmap-col-label">{t("signals.total")}</span>}
          </th>
        </tr>
      </thead>
      <tbody>
        {matrix.row_labels.map((row) => {
          const rowTotal = matrix.row_totals[row] || 0;
          const isRowHl = row === highlightRow;
          return (
            <tr key={row}>
              <td className={isRowHl ? "heatmap-row-hl" : undefined}>{row}</td>
              {columnLabels.map((col) => {
                const cellKey = `${row}|${col}`;
                const cell = matrix.cells[cellKey];
                const count = cell?.count ?? 0;
                const colTotal = matrix.col_totals[col] || 0;
                const sourceType = dimension;
                const signalKey = `${sourceType}|${row}|${col}`;
                const hasCard = signalKeys.has(signalKey);
                const style = heatCellStyle(count, rowTotal, colTotal, grandTotal, isDark);
                const classes = [
                  "heatmap-cell",
                  hasCard ? "has-card" : "",
                ].filter(Boolean).join(" ");

                const ar = adjustedResidual(count, rowTotal, colTotal, grandTotal);
                const heatClasses = [
                  classes,
                  ar > 0 ? "heat-positive" : ar < 0 ? "heat-negative" : "",
                  ar > 0 && Math.abs(ar) / 4 > 0.7 ? "heat-strong" : "",
                ].filter(Boolean).join(" ");

                return (
                  <td
                    key={col}
                    className={heatClasses}
                    data-count={count}
                    data-row={row}
                    data-sentiment={col}
                    style={style}
                    onClick={hasCard ? () => onCellClick(signalKey) : undefined}
                    onMouseEnter={hasCard ? (e) => handleCellEnter(e, signalKey, row, col) : undefined}
                    onMouseLeave={hasCard ? handleCellLeave : undefined}
                  >
                    {count}
                  </td>
                );
              })}
              <td className="heatmap-total">{rowTotal}</td>
            </tr>
          );
        })}
        <tr>
          <td className="heatmap-total">{t("signals.total")}</td>
          {columnLabels.map((col) => (
            <td key={col} className="heatmap-total">
              {matrix.col_totals[col] || 0}
            </td>
          ))}
          <td className="heatmap-total">{grandTotal}</td>
        </tr>
      </tbody>
    </table>
    {hoveredSignal && (
      <CellTooltip signal={hoveredSignal} allPids={allPids} pos={tooltipPos} />
    )}
    </div>
  );
}

/** Adapter to normalise sentiment matrix (camelCase) to snake_case shape. */
interface SentimentMatrixAdapter {
  cells: Record<string, { count: number }>;
  row_totals: Record<string, number>;
  col_totals: Record<string, number>;
  grand_total: number;
  row_labels: string[];
}

function adaptSentimentMatrix(m: {
  cells: Record<string, { count: number }>;
  rowTotals: Record<string, number>;
  colTotals: Record<string, number>;
  grandTotal: number;
  rowLabels: string[];
}): SentimentMatrixAdapter {
  return {
    cells: m.cells,
    row_totals: m.rowTotals,
    col_totals: m.colTotals,
    grand_total: m.grandTotal,
    row_labels: m.rowLabels,
  };
}

// ── Main Component ─────────────────────────────────────────────────────

/**
 * The page's title is its section or theme, and that title is the lens's only link to the
 * Quotes lens. (Each page is one section or theme, so "Signals" says less than the place does.)
 *
 * The link used to sit on every card under this heading, which meant the same
 * destination repeated once per card and the location printed three times in a
 * viewport. One heading, one link.
 *
 * The anchor comes from the server (`section-<id>`, `theme-<id>`), keyed on
 * the group's durable id, so a section the researcher renamed is still found:
 * a slug of its name would point at whichever name the link was built from.
 */
function LocationTitleLink({ location, anchor }: { location: string; anchor: string }) {
  return (
    // The Quotes lens's own address for the group: it shows Sections & themes for the
    // visit whatever grouping was remembered (docs/design-transcript-gutter.md, "Arrival").
    <a
      href={quotesHref(anchor)}
      className="signal-card-location-link"
      onClick={(e) => followInApp(e, quotesPath(anchor))}
      {...placeProps(quotesPlace(quotesPath(anchor)))}
    >
      {location}
    </a>
  );
}

interface SignalsPageProps {
  projectId: string;
}

export function SignalsPage({ projectId }: SignalsPageProps) {
  const { t } = useTranslation();
  const [cbData, setCbData] = useState<CodebookSignalsListResponse | null>(null);
  const [tagError, setTagError] = useState<string | null>(null);
  const [tagLoaded, setTagLoaded] = useState(false);

  // Theme detection for heatmap colouring. Reads the forced `data-theme` when
  // the web picker set one, else `prefers-color-scheme` — the desktop app
  // never writes the attribute (appearance is native).
  const isDark = useIsDarkAppearance();

  // Fetch sentiment data from API (or fall back to window global for legacy mode)
  const [sentimentData, setSentimentData] = useState<SentimentSignalsData | null>(
    () => window.BRISTLENOSE_ANALYSIS ?? null,
  );
  useEffect(() => {
    // Already have baked data from window global — skip API fetch
    if (window.BRISTLENOSE_ANALYSIS) return;
    apiGet<SentimentSignalsData>("/signals/sentiment")
      .then((data) => {
        if (data.signals.length > 0) setSentimentData(data);
      })
      .catch(() => {});
  }, [projectId]);

  // The server withholds Signals while its first report is being built.
  const signalsWithheld = !useLenses().signals;
  // After the lens lights, the page stays empty until one read taken since has
  // landed: its last read may be from before the report existed, and showing
  // the no-data sentence or the live cards for a moment first would be
  // something true followed by something else.
  const [settling, setSettling] = useState(false);
  const wasWithheld = useRef(false);
  const readProject = useRef<string | null>(null);

  // Read the last completed Signals artifact.  Signal writing is owned by the
  // successful cloud-codebook/new-interview lifecycle; opening this lens is
  // always cheap, deterministic and safe while offline.
  useEffect(() => {
    let disposed = false;
    let retry: number | undefined;
    if (readProject.current !== projectId) {
      readProject.current = projectId;
      setTagLoaded(false);
      setTagError(null);
      setCbData(null);
    }
    if (wasWithheld.current && !signalsWithheld) setSettling(true);
    wasWithheld.current = signalsWithheld;

    const readSnapshot = () => {
      apiGet<StoredSignalSnapshot>("/signals/snapshot")
        .then((data) => {
          if (disposed) return;
          setCbData(data.snapshot);
          setTagLoaded(true);
          setSettling(false);
          // The missing-first-snapshot lifecycle is background work the
          // researcher did not ask to manage.  Once it lands, this open lens
          // quietly receives it; a completed or offline/error response never
          // becomes a polling loop.  While the lens is withheld the read goes
          // on whatever the answer, so a page that was open when a build began
          // has the report by the time the lens lights.
          if (data.pending || signalsWithheld) {
            retry = window.setTimeout(readSnapshot, INITIAL_SNAPSHOT_POLL_MS);
          }
        })
        .catch((err: Error) => {
          if (disposed) return;
          setTagError(err.message);
          setTagLoaded(true);
          setSettling(false);
        });
    };

    readSnapshot();
    return () => {
      disposed = true;
      if (retry !== undefined) window.clearTimeout(retry);
    };
  }, [projectId, signalsWithheld]);

  const hasSentiment = sentimentData !== null && sentimentData.signals.length > 0;
  const hasTags = cbData !== null && cbData.codebooks.some((cb) => cb.signals.length > 0);

  // Build full signal arrays (uncapped — used by tooltip lookups)
  const allSentimentSignals = useMemo<UnifiedSignal[]>(() => {
    if (!sentimentData) return [];
    return adaptSentimentSignals(sentimentData);
  }, [sentimentData]);

  const allTagSignals = useMemo<UnifiedSignal[]>(() => {
    if (!cbData) return [];
    return adaptCodebookSignals(cbData);
  }, [cbData]);

  /**
   * One list, de-duplicated, ranked.
   *
   * A card is a (location × tag group), and sentiment is a group like any
   * other — so the Sentiment card comes from the CODEBOOK path, which carries
   * the sentiment framework as a one-group codebook. The /signals/sentiment
   * lens draws one card per (location × sentiment VALUE) instead, which is the
   * shape that decision retired: confusion and frustration are tags inside the
   * Sentiment card, not cards of their own.
   *
   * Measured across the trial corpus: every project yields Sentiment-group
   * cards from the codebook path, so the sentiment lens's own signals are kept
   * only as a fallback for a project whose codebook path has none. Its
   * MATRICES are untouched either way — they feed the heatmaps.
   */
  const signals = useMemo(() => {
    const hasSentimentGroup = allTagSignals.some((s) => s.columnLabel === "Sentiment");
    const merged = hasSentimentGroup
      ? allTagSignals
      : [...allTagSignals, ...allSentimentSignals];
    return dedupeSignals(
      [...merged].sort((a, b) => b.compositeSignal - a.compositeSignal),
    ).slice(0, SAFETY_CAP);
  }, [allTagSignals, allSentimentSignals]);

  /** Every card's score, for the SparkBars comparison inside a card. It
   *  compares against the whole project rather than against the location,
   *  which is the more informative reading and is what shipped. */
  const siblingComposites = useMemo(
    () => signals.map((s) => s.compositeSignal),
    [signals],
  );

  /** Each card's position in that comparison, without an indexOf per card. */
  const siblingIndex = useMemo(
    () => new Map(signals.map((s, i) => [s.key, i])),
    [signals],
  );

  /**
   * Locations, ordered by their strongest signal; cards ordered within.
   *
   * Grouped through the SAME helper the sidebar uses, deliberately — that is
   * what makes the navigation one-to-one with the main content by
   * construction. Re-implementing the grouping here would make the two agree
   * only for as long as nobody edited one of them.
   */
  const places = useMemo(() => groupSignalsByLocation(signals), [signals]);
  const [activeLocation, setActiveLocation] = useState<string | null>(null);
  const [pendingFocusKey, setPendingFocusKey] = useState<string | null>(null);
  const activePlace = places.find((place) => place.location === activeLocation) ?? places[0] ?? null;

  // Sentiment data (flat, single matrix)
  const sentimentColumns = useMemo<string[]>(
    () => (sentimentData ? sentimentData.sentiments : []),
    [sentimentData],
  );
  const sentimentPids = useMemo<string[]>(
    () => (sentimentData ? sentimentData.participantIds : []),
    [sentimentData],
  );
  const sentimentSectionMatrix = useMemo(
    () => (sentimentData ? adaptSentimentMatrix(sentimentData.sectionMatrix) : null),
    [sentimentData],
  );
  const sentimentThemeMatrix = useMemo(
    () => (sentimentData ? adaptSentimentMatrix(sentimentData.themeMatrix) : null),
    [sentimentData],
  );

  // Tag data: collect all participant IDs across codebooks
  const tagAllPids = useMemo<string[]>(() => {
    if (!cbData) return [];
    const pids = new Set<string>();
    for (const cb of cbData.codebooks) {
      for (const pid of cb.participant_ids) pids.add(pid);
    }
    return Array.from(pids).sort(
      (a, b) => {
        const na = parseInt(a.slice(1), 10) || 0;
        const nb = parseInt(b.slice(1), 10) || 0;
        return na - nb;
      },
    );
  }, [cbData]);

  // Aggregate source breakdown across codebooks
  const sourceBreakdown = useMemo<SourceBreakdown | null>(() => {
    if (!cbData) return null;
    const total = { accepted: 0, pending: 0, total: 0 };
    for (const cb of cbData.codebooks) {
      total.accepted += cb.source_breakdown.accepted;
      total.pending += cb.source_breakdown.pending;
      total.total += cb.source_breakdown.total;
    }
    return total.total > 0 ? total : null;
  }, [cbData]);

  /**
   * Which heatmap cells are hot.
   *
   * Built from the RENDERED list, not from every signal the analysis computed.
   * A cell whose card is not on the page has nothing to scroll to:
   * `scrollToCard` looks up a ref that is not in `cardRefs` and silently does
   * nothing. That was already true for every cell outside the old six-card cap;
   * de-duplication would have added a second class of it.
   */
  const signalKeys = useMemo(() => new Set(signals.map((s) => s.key)), [signals]);

  // Signal lookup map for tooltip (key → signal)
  const signalMap = useMemo(() => {
    const m = new Map<string, UnifiedSignal>();
    for (const s of allSentimentSignals) m.set(s.key, s);
    for (const s of allTagSignals) m.set(s.key, s);
    return m;
  }, [allSentimentSignals, allTagSignals]);

  // Card refs for scroll-to from heatmap cells
  const cardRefs = useRef<Map<string, HTMLDivElement>>(new Map());

  // ── Inspector store (for card focus → panel sync) ────────────────────
  // Must be called before early returns to satisfy Rules of Hooks.
  const { activeDimension } = useInspectorStore();

  // Shimmer trigger — increments when a card is focused while panel is collapsed
  const [shimmerTrigger, setShimmerTrigger] = useState(0);

  // Focused signal key — shared via SignalStore (sidebar reads it)
  const { focusedKey: focusedSignalKey } = useSignalStore();

  // Populate the store so the sidebar can render signal entries — the same
  // de-duplicated list the cards below are drawn from, which is what makes the
  // navigation one-to-one with the main content.
  // Nothing while the body is empty: the list and the subtitle would name cards
  // that are not on the page.
  const showingNothing = signalsWithheld || settling;
  useEffect(() => {
    setSignals(showingNothing ? [] : signals);
  }, [signals, showingNothing]);

  // Where a card lands when the navigation or a heatmap cell asks for it. The
  // first card on a page (the only card, or the top signal) scrolls to the top of
  // the page, so its title is read with it. Any later card comes up so that its
  // top edge, keyline included, is just inside the viewport (`scroll-margin-top`
  // on `.signal-card`). Centring put the title above the fold and the card's own
  // top above that.
  const scrollToCard = useCallback((key: string) => {
    const el = cardRefs.current.get(key);
    if (!el) return;
    const first = el.closest(".signal-compound-page")?.querySelector(".signal-card");
    const target = first === el ? (el.closest(".signals-center") ?? el) : el;
    target.scrollIntoView({ behavior: scrollBehaviour(), block: "start" });
  }, []);

  const activateSignal = useCallback((key: string) => {
    const signal = signals.find((candidate) => candidate.key === key);
    if (signal) setActiveLocation(signal.location);
    setFocusedSignalKey(key);
    setPendingFocusKey(key);
  }, [signals]);

  const handleCellClick = useCallback((key: string) => {
    activateSignal(key);
  }, [activateSignal]);

  useEffect(() => {
    if (!pendingFocusKey) return;
    const frame = requestAnimationFrame(() => {
      scrollToCard(pendingFocusKey);
      setPendingFocusKey(null);
    });
    return () => cancelAnimationFrame(frame);
  }, [activeLocation, pendingFocusKey, scrollToCard]);

  // Keep the inspector in step with a focus that came from outside the heatmap.
  const syncInspectorFor = useCallback((key: string) => {
    const signal = signals.find((s) => s.key === key);
    if (!signal) return;
    let sourceKey: string;
    if (signal.codebookName === "" || signal.codebookName === "Sentiment") {
      sourceKey = "sentiment";
    } else {
      const cb = cbData?.codebooks.find((c) => c.codebook_name === signal.codebookName);
      sourceKey = cb ? `cb-${cb.codebook_id}` : "sentiment";
    }
    const dim: InspectorDimension = signal.sourceType === "theme" ? "theme" : "section";
    setInspectorSourceAndDimension(sourceKey, dim);
    setShimmerTrigger((n) => n + 1);
  }, [signals, cbData]);

  // A click on the card itself selects it, as a click on its row in the list
  // does, without scrolling: the card is already where the reader is looking.
  const selectCard = useCallback((key: string) => {
    setFocusedSignalKey(key);
    syncInspectorFor(key);
  }, [syncInspectorFor]);

  // Listen for sidebar signal-focus events. An event, not a dependency: a listener re-subscribed
  // from an effect is swapped when passive effects flush, a beat after the commit that made the
  // new signals, and a focus dispatched in that beat reached the previous render's closure, which
  // knew no signals and changed no location (CI, 6 Nov 2026). The event always reads the current
  // render's `activateSignal` and `syncInspectorFor`.
  const onSignalFocus = useEffectEvent((e: Event) => {
    const key = (e as CustomEvent<{ key: string }>).detail.key;
    activateSignal(key);
    syncInspectorFor(key);
  });
  useEffect(() => {
    const handler = (e: Event) => onSignalFocus(e);
    window.addEventListener("bn:signal-focus", handler);
    return () => window.removeEventListener("bn:signal-focus", handler);
  }, []);

  // A reopened study coming back to a card (decision #182): `scrollToAnchor` found the card and
  // offers it to the page, whether or not its place is showing. Show its place and land it the way
  // the list does (`scrollToCard`, so the first card brings its place title with it), and nothing
  // else: no selection, no inspector, no working. Only an id of a card this page draws is claimed;
  // `preventDefault` tells the shim the page has landed it, so it does not scroll a second time.
  const onRevealAnchor = useEffectEvent((e: Event) => {
    const id = (e as CustomEvent<{ id: string }>).detail?.id;
    const signal = id ? signals.find((s) => signalDomId(s) === id) : undefined;
    if (!signal) return;
    e.preventDefault();
    setActiveLocation(signal.location);
    setPendingFocusKey(signal.key);
  });
  useEffect(() => {
    const handler = (e: Event) => onRevealAnchor(e);
    window.addEventListener("bn:reveal-anchor", handler);
    return () => window.removeEventListener("bn:reveal-anchor", handler);
  }, []);

  void activeDimension; // used indirectly by DimensionToggle components in sources

  // ── Build heatmap sources for InspectorPanel ─────────────────────────

  const heatmapSources = useMemo<InspectorSource[]>(() => {
    const sources: InspectorSource[] = [];

    // Sentiment source
    if (hasSentiment && sentimentSectionMatrix) {
      const sentHasBoth = !!sentimentThemeMatrix;
      sources.push({
        key: "sentiment",
        label: "Sentiment",
        sectionContent: (
          <Heatmap
            matrix={sentimentSectionMatrix}
            columnLabels={sentimentColumns}
            rowHeader={t("signals.section")}
            dimension="section"
            isSentiment={true}
            signalKeys={signalKeys}
            signalMap={signalMap}
            allPids={sentimentPids}
            onCellClick={handleCellClick}
            isDark={isDark}
            topLeftContent={<DimensionToggle hasBoth={sentHasBoth} />}
          />
        ),
        themeContent: sentimentThemeMatrix ? (
          <Heatmap
            matrix={sentimentThemeMatrix}
            columnLabels={sentimentColumns}
            rowHeader={t("signals.theme")}
            dimension="theme"
            isSentiment={true}
            signalKeys={signalKeys}
            signalMap={signalMap}
            allPids={sentimentPids}
            onCellClick={handleCellClick}
            isDark={isDark}
            topLeftContent={<DimensionToggle hasBoth={sentHasBoth} />}
          />
        ) : undefined,
      });
    }

    // Per-codebook sources
    if (hasTags && cbData) {
      for (const cb of cbData.codebooks) {
        const hasSection = cb.section_matrix.grand_total > 0;
        const hasTheme = cb.theme_matrix.grand_total > 0;
        if (!hasSection && !hasTheme) continue;

        const cbHasBoth = hasSection && hasTheme;
        sources.push({
          key: `cb-${cb.codebook_id}`,
          label: cb.codebook_name,
          sectionContent: hasSection ? (
            <Heatmap
              matrix={cb.section_matrix}
              columnLabels={cb.columns}
              rowHeader={t("signals.section")}
            dimension="section"
              isSentiment={false}
              signalKeys={signalKeys}
              signalMap={signalMap}
              allPids={tagAllPids}
              onCellClick={handleCellClick}
              isDark={isDark}
              topLeftContent={<DimensionToggle hasBoth={cbHasBoth} />}
            />
          ) : undefined,
          themeContent: hasTheme ? (
            <Heatmap
              matrix={cb.theme_matrix}
              columnLabels={cb.columns}
              rowHeader={t("signals.theme")}
            dimension="theme"
              isSentiment={false}
              signalKeys={signalKeys}
              signalMap={signalMap}
              allPids={tagAllPids}
              onCellClick={handleCellClick}
              isDark={isDark}
              topLeftContent={<DimensionToggle hasBoth={cbHasBoth} />}
            />
          ) : undefined,
        });
      }
    }

    return sources;
  }, [
    hasSentiment, sentimentSectionMatrix, sentimentThemeMatrix, sentimentColumns,
    sentimentPids, hasTags, cbData, tagAllPids, signalKeys, signalMap,
    handleCellClick, isDark, t,
  ]);

  // The first report is being built: the lens is withheld (the nav is dim and
  // the Mac's sidebar says so under the project name), so there is nothing true
  // to show yet. No cards, no live sentiment fallback, no spinner and no
  // sentence, not even the no-data one: the page fills in by itself when the
  // report lands (the snapshot poll above keeps asking while it is pending).
  if (signalsWithheld || settling) {
    return <div data-testid="signals-withheld" aria-busy="true" />;
  }

  // Still loading. In the lens's own pane, so the heading sits on the datum
  // (`.signals-center > .section-heading:first-of-type`): a bare <div> here put
  // the lens 40px low in exactly the state a study with no report yet shows.
  if (!hasSentiment && !hasTags && !tagLoaded) {
    return (
      <div className="signals-layout">
        <div className="signals-center">
          <SectionHeading>{t("signals.heading")}</SectionHeading>
          <p className="description" style={{ opacity: 0.5 }}>
            {t("signals.loadingData")}
          </p>
        </div>
      </div>
    );
  }

  if (!hasSentiment && !hasTags) {
    return (
      <div className="signals-layout">
        <div className="signals-center">
          <SectionHeading>{t("signals.heading")}</SectionHeading>
          <p className="description">
            {t("signals.noData")}
          </p>
          {tagError && (
            <p style={{ color: "var(--bn-colour-danger, #c00)", fontSize: "var(--bn-text-label)" }}>
              {t("signals.tagError", { error: tagError })}
            </p>
          )}
        </div>
      </div>
    );
  }

  return (
    <SpeakerNamesProvider>
    <div className="signals-layout" data-testid="bn-signals-page">
      {/* ── Center pane: signal cards ───────────────────────── */}
      <div className="signals-center">
        {/* ── Signal cards, in the navigation's order ────────────
             One run of locations, ranked by their strongest signal, cards
             ranked within. It used to be two flat grids split by KIND, so a
             place appeared in both halves and nowhere as itself. Each page is now
             ONE place: the page's title is the section or theme (and links to its
             quotes), so no heading repeats it above the cards. The heatmaps do not live in
             this column at all: they are InspectorPanel's, rendered below. */}
        {/* The lens's zone title, and its FLUSH-TO-DATUM enrolment.
            `.signals-center > .section-heading:first-of-type { margin-top: 0 }`
            in templates/report.css is how every lens starts at the same height;
            a lens that renders no .section-heading as the first child of its
            pane falls silently out of the system and opens 40px low. The old
            first heading was "Sentiment signals" — a SECTION title standing in
            for a LENS title, which is why removing it took the datum with it.
            e2e/tests/lens-datum.spec.ts is the gate, and no unit test can see a
            CSS selector failing to match. */}
        <SectionHeading>
          {activePlace ? (
            <LocationTitleLink location={activePlace.location} anchor={activePlace.cards[0].anchor} />
          ) : (
            t("signals.heading")
          )}
        </SectionHeading>
        {sourceBreakdown && <SourceBanner breakdown={sourceBreakdown} />}
        {places.map(({ location, cards }) => (
          <section
            key={location}
            className="signal-compound-page"
            hidden={location !== activePlace?.location}
            aria-label={location}
          >
            <div className="signal-cards">
              {cards.map((s) => (
                <SignalCard
                  key={s.key}
                  signal={s}
                  allPids={isFromSentimentLens(s) ? sentimentPids : tagAllPids}
                  isSentiment={isFromSentimentLens(s)}
                  isFocused={focusedSignalKey === s.key}
                  onSelect={() => selectCard(s.key)}
                  elaborationsIn
                  siblingSignals={siblingComposites}
                  signalIndex={siblingIndex.get(s.key)}
                  cardRef={(el: HTMLDivElement | null) => {
                    if (el) cardRefs.current.set(s.key, el);
                    else cardRefs.current.delete(s.key);
                  }}
                />
              ))}
            </div>
          </section>
        ))}
      </div>

      {/* ── Inspector panel: heatmaps ──────────────────────── */}
      <InspectorPanel sources={heatmapSources} shimmerTrigger={shimmerTrigger} />
    </div>
    </SpeakerNamesProvider>
  );
}
