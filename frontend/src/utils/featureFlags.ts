/**
 * featureFlags — parked features, kept whole but switched off.
 *
 * A flag here means: the feature is BUILT, TESTED and DOCUMENTED, but the
 * interaction isn't good enough to ship, so the affordance is withheld while
 * the code, the tests and the design rationale stay in the tree. This is
 * deliberately not a commenting-out and deliberately not a deletion — a
 * revisit should start from working code and a written record of why it was
 * parked, not from a git archaeology dig.
 *
 * Rules for this module:
 *
 * - **Flags are gates on the affordance, not on the code.** Everything behind
 *   a flag still compiles, still type-checks, and still has passing tests
 *   (the tests flip the flag on — see `resetFeatureFlags`). A flag that lets
 *   its feature rot is worse than a deletion.
 * - **Each flag names its design doc.** The doc carries the parked banner and
 *   the open questions that have to be answered before the flag flips.
 * - **Flipping a flag on is a design decision, not a cleanup.** If a revisit
 *   concludes the feature isn't worth finishing, delete the feature and the
 *   flag together in one commit.
 *
 * Mutable by design so tests can exercise the parked behaviour. Production
 * code only ever reads.
 */

export interface FeatureFlags {
  /**
   * Chevrons above/below a quote's timecode that pull in the neighbouring
   * transcript segments, growing the quote card with surrounding context.
   *
   * Parked 5 Aug 2026 — the chevrons read as decoration rather than control
   * (they're revealed on hover, sit in the timecode gutter, and carry no
   * label), and expansion is one-way: there is no gesture to collapse the
   * context back once revealed. Design doc:
   * `docs/design-quote-context-expansion.md`.
   */
  quoteContextExpansion: boolean;

  /**
   * "Question?" pill that appears after hovering the first few words of a
   * quote, revealing the moderator's preceding question above the quote.
   *
   * Parked 5 Aug 2026 — the hover target is an unmarked 14em × 1.6em zone
   * over the start of the quote text, so the affordance is undiscoverable
   * unless you happen to rest the pointer there. Design doc:
   * `docs/design-moderator-question-pill.md`.
   *
   * Note the server endpoint, the API helper and the CSS stay live and
   * tested — only the client affordance is withheld.
   */
  moderatorQuestionPill: boolean;

  /**
   * Hover tooltip on a proposed (AutoCode) tag badge that floats in with the
   * LLM's one-sentence rationale for the proposal — on the quote card, in
   * the proposal-zone list and in the AutoCode report table.
   *
   * Parked 20 Sep 2026 — two problems, one of them not a UI problem. The
   * tooltip animates up from below the badge and lands over the next row
   * (the `+` add-tag control and the neighbouring card) and is clipped by
   * the card's stacking context, so it reads as interruption rather than
   * help; and the rationale text it reveals is the model's raw
   * justification — verbose, and often a restatement of the tag rather
   * than an explanation a researcher would act on. Both have to be fixed
   * before this flips: the presentation (placement, z-index, delay, motion)
   * and the explanation itself (what the prompt asks for). Design doc:
   * `docs/design-autocode.md` § Parked.
   *
   * The `rationale` field stays on the wire, in the store and in the export
   * embed — only the hover reveal is withheld.
   */
  proposalRationaleTooltip: boolean;

  /**
   * The picker's swap row: this session's participant and its moderator were
   * the other way round, exchanged in one act (web and Mac — the Mac picker
   * shows the row only when the request carries a partner).
   *
   * Parked 6 Oct 2026 by the owner — it does two things at once. The need it
   * was built for is narrower: one paragraph credited to m1 was really p1,
   * which is a paragraph question (`docs/design-people.md` §K), not a
   * whole-session exchange; swapping every turn of both speakers is rare. The
   * server's `swap_with` and its undo stay live and tested. Design doc:
   * `docs/design-people.md` §J8 point 23.
   */
  speakerSwap: boolean;

  /**
   * Scene-change notches: a short hairline above the speaker tracks at each
   * moment the screen's colour changed (`edges` on the tapestry strip).
   *
   * Parked 13 Oct 2026 by the owner — once the scene strip runs inside the
   * clips, the change is already visible as a change in the band, and a
   * second mark for the same event may be complexity without value. The
   * server still computes the edges (cheap, a few per session) and they stay
   * on the wire. Design doc: `experiments/session-tapestry/README.md`
   * § Scene stripes.
   */
  sceneNotches: boolean;

  /**
   * "10 quotes from 2 participants" on the Screens lens's info line, after the
   * screen's path.
   *
   * Parked 15 Oct 2026 by the owner — it adds nothing the page does not
   * already say: the participants are the badges at the top right, and the
   * rough number of quotes is plain from the cards on arrival. The path stays.
   * Design doc: `docs/design-screens.md` § S5.
   */
  screensQuoteCount: boolean;

  /**
   * "Send to FigJam…" in the Export menu: the board file the Bristlenose
   * FigJam plugin opens (`FigJamExportPanel`).
   *
   * Parked 17 Oct 2026 until the plugin was published in Figma Community — a
   * menu row whose last step is "run a plugin you can't install" is a dead
   * affordance. On since the plugin was approved; set it false to park the
   * row again. Design doc:
   * `docs/design-board-integrations.md` § Weekend build.
   */
  figjamExport: boolean;

  /**
   * The Notebook lens: one editable page per project, the researcher's prose
   * with live evidence between the paragraphs.
   *
   * **On on the `notebook-lens` branch** (owner, 4 Dec 2026: "if we're in a
   * branch let's just stay there"): the branch is for a beta .dmg or TestFlight
   * with the notebook switched on, rough, never the store or the CLI installs
   * for now. It stays a flag so the branch can be merged with it turned off:
   * **turn it off before any merge to main.** Design doc:
   * `docs/design-notebook.md` (plan, phases and review record).
   */
  notebook: boolean;

  /**
   * "Link quotes to clips" on both board exports (Miro and FigJam, web panel
   * and Mac sheet): a clip folder's address, which puts a link to each quote's
   * clip on its sticky.
   *
   * Parked 19 Oct 2026 by the owner — every link was dead. The board guesses a
   * clip's file name (`s1-p1-10.mp4`, `miro_export._clip_url`), the clip
   * exporter writes another (`p1 00m10 <speaker> <gist>.mp4`), and matching the
   * real one would put the participant's name on a shared board; a folder link
   * from Drive plus a file name never resolves either. The route parameter, the
   * builders and their tests stay live; only the choice is withheld. The Mac's
   * twin is `BristlenoseFlags.boardClipLinks`. Design doc:
   * `docs/design-miro-bridge.md` § Enhancement: clip links in stickies.
   */
  boardClipLinks: boolean;

  /**
   * "Also read as ..." under a Signals card: the cards at the same place that cited
   * nearly the same quotes (60% or more) and were folded into this one, named in a line
   * with their own claim as the tooltip.
   *
   * Parked 30 Oct 2026 by the owner: one more line of voice on an already difficult page.
   * Folding itself is unchanged (the weaker card still folds into the stronger and does
   * not draw twice); only the line that names what was folded is withheld, and `alternates`
   * stays on the signal. Design doc: `docs/design-signal-card.md` item H.
   */
  signalAlternateReadings: boolean;
}

/** The shipped state. Change these to flip a feature back on. */
const DEFAULTS: FeatureFlags = {
  quoteContextExpansion: false,
  moderatorQuestionPill: false,
  proposalRationaleTooltip: false,
  speakerSwap: false,
  sceneNotches: false,
  screensQuoteCount: false,
  figjamExport: true,
  notebook: true,
  boardClipLinks: false,
  signalAlternateReadings: false,
};

export const featureFlags: FeatureFlags = { ...DEFAULTS };

/**
 * Restore the shipped defaults.
 *
 * Test-only. Flags are module-level state, so a suite that flips one must
 * reset it — same discipline as the module-level stores (see
 * `frontend/CLAUDE.md` § Testing).
 */
export function resetFeatureFlags(): void {
  Object.assign(featureFlags, DEFAULTS);
}
