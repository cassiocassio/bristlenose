/** TypeScript interfaces mirroring API response models. */

// ---------------------------------------------------------------------------
// Dashboard API
// ---------------------------------------------------------------------------

export interface StatsResponse {
  session_count: number;
  total_duration_seconds: number;
  total_duration_human: string;
  total_words: number;
  quotes_count: number;
  sections_count: number;
  themes_count: number;
  ai_tags_count: number;
  user_tags_count: number;
}

export interface DashboardSpeakerResponse {
  speaker_code: string;
  name: string;
  role: string;
}

export interface DashboardSessionResponse {
  session_id: string;
  session_number: number;
  session_date: string | null;
  duration_seconds: number;
  duration_human: string;
  speakers: DashboardSpeakerResponse[];
  source_filename: string;
  has_media: boolean;
  sentiment_counts: Record<string, number>;
}

export interface FeaturedQuoteResponse {
  dom_id: string;
  text: string;
  participant_id: string;
  session_id: string;
  speaker_name: string;
  start_timecode: number;
  /** When the first word is said: the label and the seek (utils/quoteTime.ts). */
  speech_start?: number;
  /** When the last word finishes: where the glow stops (utils/quoteTime.ts). */
  speech_end?: number;
  end_timecode: number;
  sentiment: string | null;
  intensity: number;
  researcher_context: string | null;
  rank: number;
  has_media: boolean;
  is_starred: boolean;
  is_hidden: boolean;
}

export interface NavItem {
  label: string;
  anchor: string;
}

export interface OmittedSegmentResponse {
  speaker_code: string;
  start_time: number;
  text: string;
  session_id: string;
}

export interface SessionOmittedResponse {
  session_number: number;
  session_id: string;
  full_segments: OmittedSegmentResponse[];
  fragments_html: string;
}

export interface CoverageResponse {
  pct_in_report: number;
  pct_moderator: number;
  pct_omitted: number;
  omitted_by_session: SessionOmittedResponse[];
}

export interface DashboardResponse {
  stats: StatsResponse;
  sessions: DashboardSessionResponse[];
  featured_quotes: FeaturedQuoteResponse[];
  sections: NavItem[];
  themes: NavItem[];
  moderator_header: string;
  observer_header: string;
  coverage: CoverageResponse | null;
}

// ---------------------------------------------------------------------------
// Quotes API
// ---------------------------------------------------------------------------

export interface TagResponse {
  /** The tag's row. A name is not an identity: two tags in a project can share one (N146).
   *  Absent on a tag the page has just typed, until the next read. */
  id?: number;
  name: string;
  codebook_group: string;
  colour_set: string;
  colour_index: number;
  source?: string; // "human" | "autocode"
}

export interface ProposedTagBrief {
  id: number;
  /** The tag the proposal would apply, as its row (the same tag as a badge on the card). */
  tag_definition_id?: number | null;
  tag_name: string;
  group_name: string;
  colour_set: string;
  colour_index: number;
  confidence: number;
  rationale: string;
}

export interface QuoteResponse {
  dom_id: string;
  text: string;
  verbatim_excerpt: string;
  participant_id: string;
  session_id: string;
  speaker_name: string;
  start_timecode: number;
  /** When the first word is said: the label and the seek (utils/quoteTime.ts). */
  speech_start?: number;
  /** When the last word finishes: where the glow stops (utils/quoteTime.ts). */
  speech_end?: number;
  end_timecode: number;
  sentiment: string | null;
  intensity: number;
  researcher_context: string | null;
  quote_type: string;
  topic_label: string;
  is_starred: boolean;
  is_hidden: boolean;
  edited_text: string | null;
  /** The researcher's own paragraph breaks, as word positions in the resolved
   *  wording (a break falls after word i); absent or null = placed automatically. */
  researcher_breaks?: number[] | null;
  tags: TagResponse[];
  deleted_badges: string[];
  proposed_tags: ProposedTagBrief[];
  segment_index: number;
}

export interface ModeratorQuestionResponse {
  text: string;
  speaker_code: string;
  start_time: number;
  end_time: number;
  segment_index: number;
}

export interface SectionResponse {
  cluster_id: number;
  screen_label: string;
  description: string;
  display_order: number;
  /** Researcher rename resolved by durable cluster id; null = not renamed.
   *  Display edited_label ?? screen_label (mirrors quote edited_text). */
  edited_label: string | null;
  edited_description: string | null;
  /** Majority of quotes come from a just-added interview (Phase 3 "New" gate). */
  is_new: boolean;
  quotes: QuoteResponse[];
}

export interface ThemeResponse {
  theme_id: number;
  theme_label: string;
  description: string;
  edited_label: string | null;
  edited_description: string | null;
  is_new: boolean;
  quotes: QuoteResponse[];
}

export interface QuotesListResponse {
  sections: SectionResponse[];
  themes: ThemeResponse[];
  /** Pinned quotes (starred/edited/tagged) the current analysis left in no
   *  section or theme — surfaced read-only so a re-run can't silently lose
   *  curated work. Usually empty. Optional so pre-existing response fixtures
   *  compile; the live API always sends it. */
  uncategorised?: QuoteResponse[];
  total_quotes: number;
  total_hidden: number;
  total_starred: number;
  /** Top-level count of the uncategorised floor (mirrors total_starred). */
  total_uncategorised?: number;
  /** Quotes in no section or theme and not on the floor: a first analysis's quotes
   *  before sections exist (docs/design-progressive-lenses.md, Phase 2). A finished
   *  report has none. */
  unjoined?: QuoteResponse[];
  has_moderator: boolean;
  /** ISO token of the latest import that added an interview; keys "New"-badge
   *  dismissal so a genuinely-fresh import re-shows a dismissed badge. */
  new_since?: string | null;
}

// ---------------------------------------------------------------------------
// Codebook API
// ---------------------------------------------------------------------------

export interface CodebookTagResponse {
  id: number;
  name: string;
  count: number;
  tentative_count?: number;
  colour_index: number;
}

export interface CodebookGroupResponse {
  id: number;
  name: string;
  subtitle: string;
  colour_set: string;
  order: number;
  tags: CodebookTagResponse[];
  total_quotes: number;
  is_default: boolean;
  framework_id: string | null;
}

export interface CodebookResponse {
  groups: CodebookGroupResponse[];
  ungrouped: CodebookTagResponse[];
  all_tag_names: string[];
  /** framework_id -> DISTINCT quotes carrying any of its tags. Register B6:
   *  summing per-group totals double-counts a quote tagged in two groups. */
  framework_quote_totals?: Record<string, number>;
  /** framework_id -> where its AutoCode stands (`routes/codebook.py` `autocode_state`).
   *  Absent: never started. The server always sends the map; optional so fixtures may omit it. */
  framework_autocode?: Record<string, AutoCodeRunState>;
  /** framework_id -> its title and author, from the codebook's YAML. Absent for an id
   *  no bundled YAML has. The server always sends the map; optional so fixtures may omit it
   *  (an HTML export inlines its own bundle, so new code never reads an old export's JSON). */
  frameworks?: Record<string, { title: string; author: string }>;
  /** The quotes AutoCode would code (the ones that count), for the page's explainer. */
  quote_count?: number;
}

/** `running`: a pass is coding. `applied`: it completed cleanly. `unfinished`: stopped,
 *  failed or partly failed, so the codebook pages offer AutoCode again, to resume. */
export type AutoCodeRunState = "running" | "applied" | "unfinished";

export interface TemplateTagOut {
  name: string;
  colour_set: string;
  colour_index: number;
}

export interface TemplateGroupOut {
  name: string;
  subtitle: string;
  colour_set: string;
  tags: TemplateTagOut[];
}

export interface TemplateOut {
  id: string;
  title: string;
  author: string;
  description: string;
  author_bio: string;
  author_links: { label: string; url: string }[];
  groups: TemplateGroupOut[];
  enabled: boolean;
  imported: boolean;
}

export interface TemplateListResponse {
  templates: TemplateOut[];
}

export interface RemoveFrameworkInfo {
  tag_count: number;
  quote_count: number;
  has_autocode: boolean;
}

// ---------------------------------------------------------------------------
// Transcript page API
// ---------------------------------------------------------------------------

export interface TranscriptSpeakerResponse {
  code: string;
  name: string;
  role: string;
}

export interface WordTiming {
  text: string;
  start: number;
  end: number;
}

export interface TranscriptSegmentResponse {
  speaker_code: string;
  start_time: number;
  end_time: number;
  text: string;
  html_text: string | null;
  is_moderator: boolean;
  is_quoted: boolean;
  quote_ids: string[];
  segment_index: number;
  words: WordTiming[] | null;
  /** Someone spoke here and nothing usable was heard: `text` is empty, and the
   *  page draws a gap of this span, never words. Absent from older servers. */
  inaudible?: boolean;
}

export interface QuoteAnnotationResponse {
  label: string;
  label_type: string;
  sentiment: string;
  participant_id: string;
  start_timecode: number;
  end_timecode: number;
  verbatim_excerpt: string;
  tags: TagResponse[];
  deleted_badges: string[];
  /** The Quotes lens's anchor for the quote's section or theme (`section-<id>`,
   *  `theme-<id>`), "" when it is in neither. Absent from older servers and exports. */
  anchor?: string;
  /** The researcher hid the quote: the transcript draws it in grey. */
  is_hidden?: boolean;
}

export interface TranscriptPageResponse {
  session_id: string;
  session_number: number;
  duration_seconds: number;
  has_media: boolean;
  project_name: string;
  speakers: TranscriptSpeakerResponse[];
  segments: TranscriptSegmentResponse[];
  annotations: Record<string, QuoteAnnotationResponse>;
  journey_labels: string[];
  /** The session's spoken language (ISO 639-1), when known: the paragraph
   *  text's `lang`, so casing follows the language. */
  language?: string | null;
}

// ---------------------------------------------------------------------------
// AutoCode API
// ---------------------------------------------------------------------------

/** `GET /autocode/jobs`: the project's runs still pending or running, so a reloaded report can put
 *  their chips back (R14). `completed_at` is set on a catch-up re-coding new sessions. */
export interface AutoCodeJobsResponse {
  jobs: { framework_id: string; title: string; status: "pending" | "running"; completed_at: string | null }[];
}

/** One 0.05 band of a codebook's proposals, split by where each one sits now. */
export interface ZoneBin {
  accepted: number;
  tentative: number;
  excluded: number;
}

/** `GET /tag-overview`: the tag sidebar's AutoCode overview (landing plan Phase 6, D12, D17).
 *  The remembered state, and per reviewable codebook (a run; never Sentiment) its proposals in
 *  20 bands, the lines it was last cut at (null before a cut) and whether its first apply still
 *  codes (Review inactive). Server-only: never in an export. */
export interface TagOverviewResponse {
  open: boolean;
  split: boolean;
  auto_opened: boolean;
  codebooks: {
    framework_id: string;
    coding: boolean;
    lower: number | null;
    upper: number | null;
    /** A first apply's live accept line (D47, D50): the upper tick before the cut stores the
     *  lines. Null before its first batch is saved. */
    live_accept_line: number | null;
    bins: (ZoneBin & { lower: number })[];
  }[];
}

export interface AutoCodeJobStatus {
  id: number;
  framework_id: string;
  status: "pending" | "running" | "completed" | "failed" | "cancelled";
  total_quotes: number;
  processed_quotes: number;
  proposed_count: number;
  /**
   * The last on-enable catch-up's own counts: the quotes it sent and the ones
   * whose batch answered. The catch-up chip reads these; the cumulative pair
   * above keeps an earlier apply's shortfall for good (migration 020). Absent
   * reads as zero, a catch-up with nothing to code.
   */
  catch_up_total?: number;
  catch_up_processed?: number;
  error_message: string;
  /**
   * `LLMFailureKind` value naming *why* the job died, or "" when it did not
   * fail / the classifier declined to name it. Display via
   * `autocodeFailure()` — never render `error_message`, which is raw
   * exception text written for a log.
   */
  failure_kind: string;
  llm_provider: string;
  llm_model: string;
  /**
   * The cutoffs the researcher applied, or null before any apply. The review
   * modal seeds its sliders from these so a reopened report shows the
   * thresholds that were used, not the defaults.
   */
  applied_lower_threshold: number | null;
  /**
   * The run's runner has not finished: it is coding, or a Stop has landed and the batches
   * already out, and the run's cut, have not (landing plan D27). Absent reads as false.
   */
  ending?: boolean;
  applied_upper_threshold: number | null;
  input_tokens: number;
  output_tokens: number;
  started_at: string;
  completed_at: string | null;
}

export interface ClipJobStartResponse {
  status: string;
  total: number;
  pii_warning: boolean;
  /** Burn-in was asked for but the server's ffmpeg can't (no libass). */
  burn_unavailable?: boolean;
  /** This export's own id, which every status read repeats (RE#38). */
  job_id?: string | null;
  /** The Anonymise the server applied to this export (a serve older than the field omits it). */
  anonymised?: boolean | null;
}

export interface ClipJobStatus {
  status: "idle" | "running" | "completed" | "failed" | "cancelled";
  progress: number;
  total: number;
  completed_count: number;
  skipped_count: number;
  current_clip: string;
  output_dir: string | null;
  /** Subtitled copies made, and attempted (burn-in asked for and possible). */
  burned_count?: number;
  burn_attempted?: number;
  /** The export the server holds, null when it holds none (RE#38). */
  job_id?: string | null;
}

/** POST /export/screens: every still the Screens lens shows, written to a folder. */
export interface ScreensExportStart {
  status: "started" | "no_screens";
  total: number;
  /** This export's own id, which every status read repeats (RE#38). */
  job_id?: string | null;
}

export interface ScreensExportStatus {
  status: "idle" | "running" | "completed" | "failed" | "cancelled";
  progress: number;
  total: number;
  completed_count: number;
  skipped_count: number;
  current: string;
  output_dir: string | null;
  /** The files written, in export order (the Mac app's clipboard copy). */
  files: string[];
  /** The export the server holds, null when it holds none (RE#38). */
  job_id?: string | null;
}

/** POST /export/screens/miro: the screens as a Miro board, a frame per screengrab. */
export interface ScreensMiroRequest {
  board_name?: string | null;
  colour_by?: string;
  locale?: string;
  split_long_quotes?: boolean;
  sticky_shape?: "rectangle" | "square";
}

/**
 * How far a Miro board build has got — both boards (`routes/miro.py` `BoardBuild`).
 *
 * `phase` names what `count_done`/`count_total` count: `preparing` (screenshots, before any Miro
 * call), `opening` (the board and its first frames; no fraction or estimate is claimed), then
 * `quotes`, `groups` or `screens`. `fraction` is the share of the board's Miro calls made, null
 * while there is nothing honest to show; `eta_seconds` is null until every kind of call still to
 * come has an earned rate (measured in this build, or kept from earlier builds on this machine).
 */
export interface MiroBoardBuild {
  phase: "preparing" | "opening" | "quotes" | "groups" | "screens" | string;
  done: number;
  total: number;
  count_done: number;
  count_total: number;
  waiting: boolean;
  fraction: number | null;
  eta_seconds: number | null;
}

/** GET /miro/board/status: the quotes board, built as a job. */
export interface MiroBoardStatus {
  status: "idle" | "running" | "completed" | "failed" | "cancelled";
  board_url: string | null;
  stickies: number;
  /** Why it failed: `board_incomplete` (its address in `vars.url`), `no_quotes_selected`, … */
  reason: string | null;
  vars: Record<string, string>;
  build: MiroBoardBuild | null;
}

export interface ScreensMiroStatus {
  status: "idle" | "running" | "completed" | "failed" | "cancelled";
  progress: number;
  total: number;
  completed_count: number;
  skipped_count: number;
  current: string;
  board_url: string | null;
  /** Why it failed: the same reasons as the quotes board (`board_incomplete`, …). */
  reason: string | null;
  build?: MiroBoardBuild | null;
}

export interface ProposedTagResponse {
  id: number;
  quote_id: number;
  dom_id: string;
  session_id: string;
  speaker_code: string;
  start_timecode: number;
  /** When the first word is said: the label and the seek (utils/quoteTime.ts). */
  speech_start?: number;
  quote_text: string;
  tag_definition_id: number;
  tag_name: string;
  group_name: string;
  colour_set: string;
  colour_index: number;
  confidence: number;
  rationale: string;
  status: "pending" | "accepted" | "denied";
  /**
   * How `status` was decided: by a line ("threshold"), by hand ("researcher"), or
   * before this was recorded ("unknown"). Null while pending. A researcher's and an
   * unknown decision are pinned against a re-cut (docs/design-autocode-landing-plan.md D2).
   */
  decided_by?: "threshold" | "researcher" | "unknown" | null;
}

export interface ProposalsListResponse {
  proposals: ProposedTagResponse[];
  total: number;
}

/** Where one proposal of a run stands now, as the live read lists it: what the page
 *  reconciles the rows it holds by (docs/design-autocode-landing-plan.md Phase 4). With the
 *  id, the quote and the tag are the row's identity, because SQLite reuses a deleted row's id. */
export interface LiveProposalState {
  id: number;
  quote_id: number;
  tag_definition_id: number;
  status: "pending" | "accepted" | "denied";
  decided_by?: "threshold" | "researcher" | "unknown" | null;
}

/** The run as the live read saw it. `settled`: nothing more will land from it, so the page's
 *  last read of a run is the first with it. `cursor`: the next read's `since_id`. */
export interface LiveRunState {
  status: AutoCodeJobStatus["status"];
  ending: boolean;
  settled: boolean;
  cursor: number | null;
}

/** `GET …/proposals?min_confidence=0&live=true[&since_id=N]`: the new rows in full, every row's
 *  state, and the run. */
export interface LiveProposalsResponse extends ProposalsListResponse {
  states: LiveProposalState[];
  run: LiveRunState;
}

// ---------------------------------------------------------------------------
// Tag-based analysis API
// ---------------------------------------------------------------------------

export interface TagSignalQuote {
  text: string;
  participant_id: string;
  session_id: string;
  start_seconds: number;
  /** When the first word is said: the label and the seek (utils/quoteTime.ts). */
  speech_start?: number | null;
  intensity: number;
  tag_names: string[];
  segment_index: number;
  /** Stable evidence pointer inside a completed signal snapshot. */
  quote_id?: string;
}

export interface SignalEvidenceFragment {
  start: number;
  end: number;
  text: string;
  rationale: "negative_actionable_cause" | "positive_enabling_cause";
}

export interface SignalEvidenceAssertion {
  id: string;
  ordinal: number;
  text: string;
  source_quote_id: string;
  participant_id: string;
  source_excerpt: string;
  intervention_fragment?: SignalEvidenceFragment | null;
}

export interface TagSignal {
  location: string;
  source_type: "section" | "theme";
  /** The Quotes lens anchor for `location`, keyed on the group's id. */
  anchor: string;
  group_name: string;
  /** What the chip says — resolved server-side. For a sentiment card this is a
   *  feeling, a direction, or "Mixed sentiments"; never the group's own name.
   *  Optional because a cached response may predate it. */
  label?: string;
  label_kind?: "value" | "valence" | "mixed" | "group";
  /** Win / Problem / Niggle / Success / Surprising, or null. Computed over the
   *  subset `label` names, so it is populated only when label_kind is "value". */
  flag?: string | null;
  colour_set: string;
  count: number;
  participants: string[];
  n_eff: number;
  mean_intensity: number;
  concentration: number;
  composite_signal: number;
  confidence: "strong" | "moderate" | "emerging";
  quotes: TagSignalQuote[];
  signal_name?: string | null;
  pattern?: string | null;
  elaboration?: string | null;
  evidence_assertions?: SignalEvidenceAssertion[];
  /** True when every assertion was filtered out because the quotes they cite stopped
   * counting (a hide): the card then shows the claim alone, not the summary paragraph
   * that was written over every quote. */
  had_evidence_assertions?: boolean;
}

export interface SignalMatrixCell {
  count: number;
  weighted_count: number;
  participants: Record<string, number>;
  intensities: number[];
}

export interface SignalMatrix {
  cells: Record<string, SignalMatrixCell>;
  row_totals: Record<string, number>;
  col_totals: Record<string, number>;
  grand_total: number;
  row_labels: string[];
}

export interface SourceBreakdown {
  accepted: number;
  pending: number;
  total: number;
}

export interface TagSignalsResponse {
  signals: TagSignal[];
  section_matrix: SignalMatrix;
  theme_matrix: SignalMatrix;
  total_participants: number;
  columns: string[];
  participant_ids: string[];
  source_breakdown: SourceBreakdown;
  trade_off_note: string;
}

// ---------------------------------------------------------------------------
// Per-codebook analysis API
// ---------------------------------------------------------------------------

export interface CodebookSignals {
  codebook_id: string;
  codebook_name: string;
  colour_set: string;
  signals: TagSignal[];
  section_matrix: SignalMatrix;
  theme_matrix: SignalMatrix;
  columns: string[];
  participant_ids: string[];
  source_breakdown: SourceBreakdown;
  tag_colour_indices: Record<string, number>;
}

export interface CodebookSignalsListResponse {
  codebooks: CodebookSignals[];
  total_participants: number;
  trade_off_note: string;
}

// ---------------------------------------------------------------------------
// Sentiment analysis (baked into HTML as BRISTLENOSE_ANALYSIS global)
// ---------------------------------------------------------------------------

export interface SentimentSignalQuote {
  text: string;
  pid: string;
  sessionId: string;
  startSeconds: number;
  /** When the first word is said: the label and the seek (utils/quoteTime.ts). */
  speechStart?: number | null;
  intensity: number;
  segmentIndex: number;
}

export interface SentimentSignal {
  location: string;
  sourceType: "section" | "theme";
  /** The Quotes lens anchor for `location`, keyed on the group's id. */
  anchor: string;
  sentiment: string;
  count: number;
  participants: string[];
  nEff: number;
  meanIntensity: number;
  concentration: number;
  compositeSignal: number;
  confidence: "strong" | "moderate" | "emerging";
  quotes: SentimentSignalQuote[];
}

export interface SentimentMatrixCell {
  count: number;
}

export interface SentimentMatrix {
  cells: Record<string, SentimentMatrixCell>;
  rowTotals: Record<string, number>;
  colTotals: Record<string, number>;
  grandTotal: number;
  rowLabels: string[];
}

export interface SentimentSignalsData {
  signals: SentimentSignal[];
  sectionMatrix: SentimentMatrix;
  themeMatrix: SentimentMatrix;
  totalParticipants: number;
  sentiments: string[];
  participantIds: string[];
}

// ---------------------------------------------------------------------------
// Sessions API (full response — used by SessionsTable and SessionsSidebar)
// ---------------------------------------------------------------------------

export interface SpeakerResponse {
  /** The identity's code (`m2` for the study's second moderator), or `m?` when
   *  nothing has identified this speaker — what a badge shows (route C). */
  speaker_code: string;
  name: string;
  role: string;
  /** False while the name is the pipeline's proposal; a person's pick or typed
   *  name confirms it (`session_speakers.state`, migration 013). */
  name_confirmed?: boolean;
  /** The transcript's own token for this speaker in this session (`m1`) — how
   *  a write addresses the slot. A pick can renumber identities, so the
   *  display code is never an address. Absent from a pre-route-C server. */
  slot_code?: string;
  /** The two stored names behind `name` — what an undo puts back. */
  full_name?: string;
  short_name?: string;
  /** The person a moderator or observer slot points at (their uuid): what a
   *  pick and its undo name. Empty on `m?` and on participants. */
  person?: string;
  /** How many of the session's paragraphs are credited to this speaker. The
   *  Paragraph scope leaves out New moderator on an unknown moderator's only
   *  paragraph, where it would change nothing (design-people.md §L4 P4).
   *  Absent from an older server: read as unknown, and the row is offered. */
  paragraphs?: number;
}

export interface SourceFileResponse {
  path: string;
  file_type: string;
  filename: string;
}

export interface JourneyStepResponse {
  label: string;
  /** Anchor for a transcript deep-link (`#t-<seconds>`) into this screen. */
  start_seconds: number;
}

export interface SessionResponse {
  session_id: string;
  session_number: number;
  session_date: string | null;
  duration_seconds: number;
  has_media: boolean;
  has_video: boolean;
  thumbnail_url: string | null;
  /** The speakers drawn. A moderator or observer no paragraph is credited to
   *  is not (design-people.md §L4 P1): see `empty_speakers`. */
  speakers: SpeakerResponse[];
  /** The moderators and observers with no paragraph: kept, not drawn. Read
   *  only where they are still somebody — the people a picker offers
   *  (`knownPeopleOf`) and, if named, the Paragraph scope's move targets. Never
   *  draw them. Empty in an export; absent from an older server. */
  empty_speakers?: SpeakerResponse[];
  journey_labels: string[];
  journey: JourneyStepResponse[];
  sentiment_counts: Record<string, number>;
  source_files: SourceFileResponse[];
  /** A speaker here moved into or out of participant, and the run that
   *  extracts the right quotes has not happened (§J7 R3). */
  needs_reanalysis?: boolean;
  /** During a first analysis (docs/design-progressive-lenses.md §2): open it,
   *  being worked on now, or known and waiting. Absent from older servers,
   *  where every row is readable. */
  state?: SessionState;
  /** `state: "failed"` only: why the session produced no transcript, an
   *  `UnusableReason` value, or null when the run did not say. */
  failure_reason?: string | null;
}

/** "failed": ingest numbered the session and no transcript came out of it (BR-15). */
export type SessionState = "readable" | "processing" | "waiting" | "failed";

export interface SessionsListResponse {
  sessions: SessionResponse[];
  moderator_names: string[];
  observer_names: string[];
  source_folder_uri: string;
}

// ---------------------------------------------------------------------------
// Session tapestry — GET /api/projects/{id}/tapestry (server/routes/tapestry.py)
// ---------------------------------------------------------------------------

export interface TapestryTurn {
  t0: number;
  t1: number;
  /** The transcript's slot code for the speaker (`m1`, `p2`). */
  speaker: string;
  /** True for anyone who is not a participant, from the slot's role (a recode can make a `p` tag a
   *  moderator). The server's answer; absent from older servers, where the displayed code decides. */
  team?: boolean;
  /** Scene colour (`#rrggbb`): what was on screen during the turn. Null without video. */
  colour: string | null;
}

export interface TapestrySection {
  t0: number;
  label: string;
}

export interface TapestryQuote {
  t0: number;
  t1: number;
  text: string;
  sentiment: string | null;
  intensity: number;
  section: string | null;
  theme: string | null;
}

/** What was on screen, moment by moment: a 1×n RGB PNG, one column per sample at `fps`, drawn
 *  inside the speaker clips; `edges` are the seconds at which the scene changed (notches). */
export interface TapestryStrip {
  fps: number;
  n: number;
  /** Seconds of the first column: the recording's stream start, not always zero. */
  t0: number;
  /** A data URL. */
  png: string;
  edges: number[];
}

export interface TapestrySession {
  session_id: string;
  duration_seconds: number;
  turns: TapestryTurn[];
  sections: TapestrySection[];
  quotes: TapestryQuote[];
  /** Null until serve's background job has computed it, or without video. Absent from older servers. */
  strip?: TapestryStrip | null;
  /** Names the hover thumbnail's frames when they are ready and current; null otherwise. A new
   *  key means new frames (the turns moved). Fetch them from `/sessions/{id}/turn-frames`. */
  frames_key?: string | null;
  /** While serve's background job still owes this session its strip or frames: "working" for the
   *  session the job is on, "queued" for those behind it. Null/absent otherwise. */
  strip_state?: "working" | "queued" | null;
}

/** One frame of the participant's screen, for the tapestry's hover thumbnail
 *  (GET /api/projects/{id}/sessions/{sid}/turn-frames; utils/turn_frames.py). */
export interface TurnFrame {
  t: number;
  /** The stretch of the participant turn the frame stands for. */
  a: number;
  b: number;
  /** The stretch begins at a colour change: a click lands 1 s before it. */
  change: boolean;
  /** A data URL. */
  src: string;
}

export interface TurnFramesResponse {
  key: string;
  frames: TurnFrame[];
}

export interface TapestryResponse {
  sessions: TapestrySession[];
  /** True while serve is still computing scene strips; the grid refetches until it is false. */
  strips_pending?: boolean;
}

// ---------------------------------------------------------------------------
// Analysis — unified signal types (shared by SignalsPage + SignalsSidebar)
// ---------------------------------------------------------------------------

/** Unified signal shape for rendering — adapts both sentiment and tag signals. */
export interface UnifiedSignal {
  key: string;
  location: string;
  sourceType: "section" | "theme";
  anchor: string;
  columnLabel: string; // sentiment name or group name
  colourSet: string; // codebook group colour_set (empty for sentiment)
  codebookName: string; // display name of the codebook
  participants: string[];
  nEff: number;
  meanIntensity: number;
  concentration: number;
  compositeSignal: number;
  quotes: UnifiedQuote[];
  signalName?: string | null;
  pattern?: string | null;
  elaboration?: string | null;
  evidenceAssertions?: SignalEvidenceAssertion[];
  hadEvidenceAssertions?: boolean;
  /** The chip's words, resolved server-side. Falls back to `columnLabel`. */
  label?: string;
  labelKind?: "value" | "valence" | "mixed" | "group";
  /** Win / Problem / Niggle / Success / Surprising, for the chip's prefix. */
  flag?: string | null;
  /** Cards folded into this one — the same evidence read through another
   *  codebook's vocabulary. Nothing is deleted; the losing reading rides
   *  along rather than disappearing. */
  alternates?: {
    label: string;
    codebookName: string;
    signalName: string | null;
    elaboration: string | null;
  }[];
}

export interface UnifiedQuote {
  text: string;
  pid: string;
  sessionId: string;
  startSeconds: number;
  /** When the first word is said: the label and the seek (utils/quoteTime.ts). */
  speechSeconds?: number;
  intensity: number;
  tagNames: string[];
  colourSet: string;
  tagColourIndices: Record<string, number>;
  quoteId?: string;
}

// ---------------------------------------------------------------------------
// Miro Export API (experimental — see docs/design-miro-bridge.md)
// ---------------------------------------------------------------------------

export interface MiroStatusResponse {
  connected: boolean;
  user_name?: string | null;
  team_name?: string | null; // workspace new boards are created in
  org_name?: string | null; // company/organization (Enterprise only)
  /** POST /connect only: did the token round-trip the store? Absent elsewhere. */
  persisted?: boolean | null;
  /** POST /connect only: which kind of store was asked to hold the token. */
  store?: MiroStoreKind | null;
}

/** The store the server wrote a Miro token to (`credentials.credential_store_kind`). */
export type MiroStoreKind = "keychain" | "secret_service" | "file";

export interface MiroExportRequest {
  board_name?: string | null;
  quote_ids?: string[] | null;
  colour_by?: string;
  clips_base?: string;
  /** Break a long quote into up to three grouped stickies (default on). */
  split_long_quotes?: boolean;
  /** Rectangle by default on Miro; the dialog offers square. */
  sticky_shape?: "rectangle" | "square";
  /** The board's chrome language. A Miro board is a deliverable, so it follows
   *  the researcher's UI language; the server defaults to English if omitted. */
  locale?: string;
}

export interface MiroPreviewResponse {
  html: string;
}

export interface MiroAuthUrlResponse {
  url: string;
}
