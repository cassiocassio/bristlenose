/**
 * One codebook card as the Signals lens draws it (`UnifiedSignal`), from the
 * server's shape. Shared by the lens and the notebook's signal blocks
 * (docs/design-notebook.md §5.2), so a card reads the same in both.
 */

import type { CodebookSignals, TagSignal, TagSignalQuote, UnifiedSignal } from "./types";

export type CodebookOfSignal = Pick<CodebookSignals, "codebook_name" | "colour_set"> & {
  tag_colour_indices?: Record<string, number>;
};

export function adaptCodebookSignal(cb: CodebookOfSignal, s: TagSignal): UnifiedSignal {
  return {
    key: `${s.source_type}|${s.location}|${s.group_name}`,
    location: s.location,
    sourceType: s.source_type,
    anchor: s.anchor,
    columnLabel: s.group_name,
    label: s.label,
    labelKind: s.label_kind,
    flag: s.flag,
    colourSet: s.colour_set || cb.colour_set,
    codebookName: cb.codebook_name,
    participants: s.participants,
    nEff: s.n_eff,
    meanIntensity: s.mean_intensity,
    concentration: s.concentration,
    compositeSignal: s.composite_signal,
    quotes: s.quotes.map((q: TagSignalQuote) => ({
      text: q.text,
      pid: q.participant_id,
      sessionId: q.session_id,
      startSeconds: q.start_seconds,
      intensity: q.intensity,
      tagNames: q.tag_names || [],
      colourSet: s.colour_set || cb.colour_set,
      tagColourIndices: cb.tag_colour_indices || {},
      quoteId: q.quote_id,
    })),
    signalName: s.signal_name ?? null,
    pattern: s.pattern ?? null,
    elaboration: s.elaboration ?? null,
    evidenceAssertions: s.evidence_assertions ?? [],
    hadEvidenceAssertions: s.had_evidence_assertions ?? false,
  };
}
