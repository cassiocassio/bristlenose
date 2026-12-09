import Foundation

/// The one-of subtitle states a sidebar row can be in, *after* the precedence
/// chain has collapsed every concurrent condition into a single winner.
///
/// Cases carry **raw** data (a `Date`, counts, enum reasons) — never a baked,
/// localised, or date-formatted string. Rendering (i18n + `DateFormatter`)
/// happens in the view, so this enum and `ProjectSubtitle.resolve` stay pure
/// and unit-testable — same split as `RunProgressSubtitle` (the leaf that
/// composes the in-flight ladder) vs the view that shows it.
enum SubtitleVariant: Equatable {
    /// `.cantFind` availability — the folder can't be reached. The view derives
    /// the reason-aware glyph + factual subtitle from `project.availability`, so
    /// the `reason` payload here is load-bearing only for test assertions today
    /// (and the future detail pane, design doc §7 — which would render the
    /// reason differently); the row render re-reads `availability` directly.
    case cantFind(reason: CantFindReason)
    /// `run_failed` with a one-line summary (the older summary-bearing path).
    /// The view shows it behind a clickable error glyph, resolving the message
    /// in the language showing now rather than the one in force when the run
    /// exited — see `FailureMessage`.
    /// `category` picks the row's short label (`SidebarSubtitleText.failedText`);
    /// nil where there is none (a startup refusal).
    case failed(message: FailureMessage, category: PipelineFailureCategory? = nil)
    /// `run_failed` with a structured diagnostic but no inline summary — the
    /// view shows the localised "Run failed" header behind the error glyph; the
    /// detail lives in the popover.
    /// `category` is the summary's dominant one, nil when it has no
    /// `PipelineFailureCategory` (`cloud_fetch`, `deferred`).
    case failedDiagnostic(category: PipelineFailureCategory? = nil)
    /// `run_completed` at reduced fidelity (≥1 session failed), behind the
    /// warning glyph. Reads "6 of 8 sessions analysed" when the run analysed
    /// fewer sessions than it tried (decision #139); `analysed` is nil when
    /// that can't be said (only files were refused, or only themes failed), and
    /// the row keeps the "Partial completion" header.
    case completedPartial(analysed: SessionsAnalysed?)
    /// The user clicked Stop and the kill is still propagating — outranks the
    /// live progress so the click is acknowledged immediately.
    case stopping
    /// A run is in flight. The view composes the verb ladder (stage · N of M ·
    /// ETA) from `liveData` via `RunProgressSubtitle` — this case carries no
    /// payload because the precedence decision doesn't depend on the ladder
    /// contents, only on "a run is running and we're not stopping it".
    case running
    /// Waiting behind another project's run in the single-slot queue.
    case queued(position: Int)
    /// A prior run was cancelled and left resumable stages on disk.
    /// `interrupted`: the app quit or the Mac lost power, not the researcher's
    /// Stop — "Interrupted" behind a warning glyph, since Resume fixes it.
    case stopped(interrupted: Bool = false)
    /// A `transcribe-only` (or otherwise partial) run completed cleanly.
    /// `transcribeOnly` picks "Transcribed" vs "Partial run".
    case partial(transcribeOnly: Bool)
    /// Pipeline reported the project unreachable mid-scan.
    ///
    /// `reason` was a **`String`** until 26 Aug 2026, and the doc-comment here
    /// described it as "a Python-supplied string … rendered verbatim". Both
    /// halves were wrong: all five strings were written in Swift, in
    /// `PipelineRunner`, and rendering them verbatim is what put an
    /// unlocalised, glyph-less, un-clickable sentence on the row — the one case
    /// in this enum breaking the "raw data, never a baked string" rule stated at
    /// the top of the file. It is now `UnreachableReason`, which carries a
    /// `MessageKind` and a locale key, so the view localises it like everything
    /// else and the glyph follows from the kind.
    case unreachable(reason: UnreachableReason)
    /// The whole report failed to render in the window showing THIS project
    /// (the `/report` error boundary's `report-error` bridge message,
    /// decision #2, 21 Oct 2026). The analysis is intact and Retry usually
    /// works, so by the 18 Jun rule this is `warning`, the class of an
    /// ejected drive, not a failed run. Carries the crash so the popover and
    /// Copy details read the same record the row lit for; cleared by the
    /// window on its next successful render.
    case reportError(ReportCrash)
    /// A drop / Add-Files gesture is landing N interviews in THIS project — the
    /// pre-copy "Adding N interviews…" acknowledgement, held for a ~2 s floor so
    /// it can't flash-and-vanish on a near-instant clonefile copy, then it yields
    /// to the copy/scan states and finally the stage ladder. Phase 2.
    case addingInterviews(count: Int)
    /// File ▸ Export Report… (or the toolbar's) was pressed in the window
    /// showing THIS project, and the save panel has not come up yet: the
    /// server builds the whole report first, which takes seconds. Renders
    /// "Exporting…" — the gesture's acknowledgement, like "Adding N
    /// interviews…", and like it an idle-tier activity (decision #24, 22 Oct
    /// 2026). No ring: there is nothing to cancel before the panel.
    case exportingReport
    /// Save Notebook As… is making the open clips for THIS project's notebook
    /// (docs/design-notebook.md §12.3; mockup `notebook-save-progress.html`,
    /// owner 9 Dec 2026). Renders "Making the clips (n of m)…" with the copy's
    /// ring, whose × (and the row's Cancel Save) stops it. Local file work gets
    /// the ring, so the window stays usable; `total` 0 is "not counted yet", a
    /// spinner. Its cancel reads `.copyCancelling`, the copy's "Cancelling…".
    case savingNotebook(done: Int, total: Int)
    /// The Signals lens is withheld because its first report is being built
    /// (`docs/design-signals-lens-readiness.md` §3.3, 30 Oct 2026). Renders
    /// "Picking up Signals…", an idle-tier activity: a background job the
    /// researcher did not start by a gesture, seconds to a minute long. **No
    /// ring** (it cannot be stopped, and a ring promises a stop that does not
    /// exist), no glyph, no hint. Shimmers, behind the same preference as a
    /// run's line, because the build is the AI thinking.
    case preparingSignals
    /// What a successful run used, for the few seconds after it ends
    /// (`RunUsageLine`, Settings ▸ Appearance ▸ Show analysis usage): "Used
    /// 412K tokens" or "Estimated cost $1.24", then the silence a success has
    /// always ended in. Calm news, not a problem: no glyph, no door, no ring.
    /// docs/design-llm-usage.md.
    case runUsage(RunUsageLine)
    /// A drag-import copy is landing files in THIS project. Carries the 0…1
    /// byte fraction; the view renders "Copying · N%" + a determinate ring
    /// (with hover-cancel) in the trailing slot — the row's *only* copy surface
    /// (the toolbar copy pill was removed: copy is a per-project op, so it lives
    /// on the row; the title-bar pill is reserved for app-global ops — §4
    /// placement axis). Mac direct manipulation: feedback appears on the row you
    /// dropped onto.
    case copying(fraction: Double)
    /// A cloud-import batch is landing recordings in THIS project. Renders
    /// **"3 of 4" and nothing else** — the download phase needs no verb at all
    /// (`docs/mockups/cloud-import-sidebar-progress.html` §3). A count, because
    /// a count is the question a closed window leaves: not how fast, not which
    /// file, but how many are still to wait for.
    ///
    /// `done` counts rows that have *settled*, whatever the outcome. A ring
    /// stalled at 3 because the fourth failed is a ring saying nothing.
    case importingBatch(done: Int, total: Int)
    /// The serve is reading the shared screens in THIS project's recordings
    /// (the diagnostics Screens lens, `docs/design-screens.md`). Renders
    /// "Screens · N of M", **no ring** — it cannot be stopped, and a ring with
    /// no hover-× would promise an act that does not exist. No ETA on the row:
    /// the time left, once the server has measured a rate, goes in the tooltip.
    ///
    /// `done` counts recordings read; the warm-up reads "0 of M".
    case readingScreens(done: Int, total: Int)
    /// The serve is applying a codebook to THIS project's quotes: a first apply (the house
    /// default after a run that shows screens, or an Apply the researcher pressed) or a running
    /// catch-up over the quotes it owes (landing plan D40; its own pass's count, not the
    /// codebook's cumulative one). Renders "AutoCode · N of M" — the screens line's shape, the
    /// product name for the noun — shimmering, no glyph, and the ring whose hover × stops it
    /// (D38; the row menu's Stop Analysis is the keyboard route). `done` counts quotes answered,
    /// written per batch.
    case codingQuotes(done: Int, total: Int)
    /// A first AutoCode apply ended without finishing cleanly, in the pipeline run's words
    /// (landing plan D13, D23): "Stopped" (no glyph), a failure's own label ("Out of credit",
    /// "Provider key issue", … with its glyph), or "Partial run" (warning glyph). The glyph opens
    /// the AutoCode popover with the long sentence. Outlives the study's server; clears when the
    /// researcher opens the study or starts the codebook again (`AutoCodeLineMemory`).
    case autocodeEnded(AutoCodeEndedLine)
    /// A copy into THIS project is being cancelled (rollback in flight). Renders
    /// "Cancelling…" + an indeterminate spinner — the immediate ack for the
    /// row's hover-cancel, mirroring what the removed toolbar pill showed.
    case copyCancelling
    /// The last run finished with every failed session deferred to Whisper:
    /// Apple's first-run speech model assumed the UI language and the recording
    /// did not sound like it (`docs/design-apple-first-transcription.md` §2).
    /// "Waiting for download", the `.queued` row's sibling: **info, no glyph,
    /// no ring, no door** — nothing went wrong and nothing is the researcher's
    /// to do; the app runs it again when Whisper lands. The one sentence of why
    /// is the row's tooltip, as a running row's full ladder is.
    case waitingForWhisper
    /// The bare last-run date with an optional delta segment — **Schema A, not
    /// emitted since 29 Jul 2026.** `resolveIdle` now returns `.deltaOnly` or
    /// `.placeholder` instead (Schema E: a clean row shows no status line).
    ///
    /// Retained deliberately, not dead by accident: it is the exact output shape
    /// the deferred Appearance preference would restore, so the pref becomes a
    /// choice between two already-modelled variants rather than new render code.
    /// The view still handles it. Don't delete without reading
    /// `docs/design-desktop-project-status.md` §"Schema E".
    case ready(date: Date, delta: SubtitleDelta?)
    /// A delta with no date anchor (CLI-analysed / imported / pre-this-build
    /// project that never recorded `lastPipelineRunAt`). The delta is the whole
    /// subtitle.
    case deltaOnly(SubtitleDelta)
    /// Nothing to say — the view renders a hidden placeholder to reserve height.
    case placeholder
}

/// Where a subtitle glyph leads, when it leads anywhere.
///
/// **A glyph buys attention, not action** (settled 27 Aug 2026). An earlier
/// version of this file asserted the opposite — "a signifier that names an
/// action must perform one" — and used it to make two glyphs clickable that had
/// deliberately not been. That rule was invented here, and the house rule is
/// nearly its inverse: `design-pipeline-diagnostic-popover.md` says *"inline
/// glyphs are typographic markers, not buttons"*, and the sidebar's job is
/// "attention, not affordance".
///
/// So glyph-ness and door-ness are **two decisions, not one**:
///
/// - `subtitlePrefixGlyph` answers *is there something the researcher would want
///   to **know** and might not?* — not *is there something they could do?* That
///   distinction is what separates `+3 unanalysed` (news: the app noticed files
///   that arrived outside it) from `Stopped` (not news: they stopped it).
/// - This answers *and is there detail with no other home?* A context menu shows
///   verbs and cannot show a list, so a list earns a popover. One fact already
///   printed in the subtitle does not.
///
/// Hence `.cantFind` has a glyph and no door: the volume name is already on the
/// row, and Locate is a general project verb, so right-click owns it.
enum SubtitleGlyphAction: Equatable {
    /// Opens `ProjectDiagnosticPopover` — the per-stage failure breakdown, or
    /// the unreachable reason plus the folder path.
    case diagnostics
    /// Opens `ProjectFilesPopover` — which files are new, which have vanished.
    case files
    /// Opens the AutoCode variant of `ProjectDiagnosticPopover`: the failure's long sentence,
    /// not the pipeline's per-stage breakdown (landing plan D38).
    case autocodeFailure
    /// No door. Includes states that carry a glyph purely as a marker.
    case none
}

extension SubtitleVariant {
    /// The glyph's destination. **Exhaustive, no `default`** so a new variant
    /// forces an explicit decision here rather than silently rendering an inert
    /// glyph (same convention as `ProjectRowActivityIndicator.Kind.from` and
    /// `pipelineIsFree`). Table-tested in `ProjectSubtitleTests`.
    ///
    /// The verb-led progress states (`running`, `copying`, `queued`, …) are
    /// `.none` on purpose and are NOT a gap: they are `MessageKind.info` —
    /// *"it's just happening"* — and the 18 Jun rulings give info no glyph. Their
    /// affordance is the trailing ring's hover-cancel, which is the act a
    /// researcher actually wants mid-run.
    var glyphAction: SubtitleGlyphAction {
        switch self {
        case .failed(let message, _) where message == ProjectSubtitle.serveFailed:
            // The report server never started: the pane says why and offers
            // Retry, and the popover has no pipeline state to show.
            return .none
        case .failed, .failedDiagnostic, .completedPartial, .unreachable:
            return .diagnostics
        case .reportError:
            // The route, the error and the stack have no other home: the row
            // can't fit them and the context menu can't show them.
            return .diagnostics
        case .cantFind:
            // Glyph, no door. The one fact — the volume or host name — is
            // already in the subtitle, so there is nothing to disclose, and
            // Locate is a general project verb that belongs in right-click.
            // Briefly made clickable on 26 Aug on the strength of a comment
            // describing it as "a Locate affordance"; that was a description of
            // the situation it marks, not a promise it was failing to keep.
            return .none
        case .deltaOnly:
            // Both deltas open the same popover, because they are two readings
            // of one condition: `UnanalysedState` describes a single
            // folder-vs-analysis disagreement, and the popover renders both its
            // `newFiles` and its `missingFiles` as labelled sections.
            //
            // A list is the canonical thing that earns a popover — it is exactly
            // what the context menu cannot express.
            return .files
        case .ready(_, let delta):
            // Not emitted under Schema E, but kept honest: a `.ready` carrying a
            // delta is the same disagreement with a date in front of it.
            return delta == nil ? .none : .files
        case .autocodeEnded(let line):
            // The sentence saying which failure has no other home on the Mac once the web
            // pop-up is designed out (D38). A Stop has no glyph and so no door.
            return line.glyphKind == nil ? .none : .autocodeFailure
        case .stopping, .running, .queued, .stopped, .partial,
             .addingInterviews, .exportingReport, .savingNotebook, .preparingSignals, .runUsage, .copying,
             .importingBatch, .readingScreens, .codingQuotes, .copyCancelling, .waitingForWhisper,
             .placeholder:
            return .none
        }
    }

    /// **Does this state earn the researcher's glance?** The `MessageKind` whose
    /// glyph the row shows, or `nil` for "say nothing".
    ///
    /// The question is *is there something they would want to **know** and might
    /// not* — **not** *is there something they could do*. That distinction is the
    /// whole rule, and it is what separates `+3 unanalysed` (news: the app
    /// noticed files that arrived outside it) from `Stopped` (not news: they
    /// stopped it) — even though both have an available act.
    ///
    /// The other half of the pair is `glyphAction`, which asks whether there is
    /// detail worth a door. The two are independent: `.cantFind` has a glyph and
    /// no door.
    ///
    /// `.cantFind` returns the kind for its *colour*; the view still picks the
    /// reason-specific **symbol** from `ProjectAvailability` (an unmounted volume
    /// and an unreachable host deserve different pictures).
    ///
    /// **Exhaustive, no `default`** — the arm that started all this was a
    /// `default: return nil` in the view, which silently gave two states no
    /// glyph for two months.
    var glyphKind: MessageKind? {
        switch self {
        case .failed(let message, let category):
            if message.startupRefusal != nil { return .warning }
            // Stranded: the app quit or the Mac lost power, and Resume fixes it.
            if message == EventLogReader.stranded { return .warning }
            return Self.failureGlyph(category)
        case .failedDiagnostic(let category):
            return Self.failureGlyph(category)
        case .stopped(let interrupted):
            // Not the researcher's stop, so news; Resume fixes it.
            return interrupted ? .warning : nil
        case .completedPartial:
            return .warning
        case .unreachable(let reason):
            return reason.kind
        case .cantFind:
            // "This project isn't usable" — warning by the 18 Jun rule, whose
            // discriminator is usability, not cause.
            return .warning
        case .reportError:
            // The report isn't usable right now, and nothing failed on disk:
            // the analysis is intact and a reload usually brings it back.
            // Warning, as `.cantFind` is — not error, which is a run that
            // can't proceed.
            return .warning
        case .deltaOnly(.databaseForked), .ready(_, .some(.databaseForked)):
            // The report is reading a different project row from the one the
            // run wrote into. Nothing self-resolves; the database has to be
            // rebuilt. `error` by the 18 Jun rule (usability + self-resolving).
            return .error
        case .deltaOnly(.missing), .ready(_, .some(.missing)):
            // "Analysed files missing from disk → warning — beyond neutral,
            // files gone." The report cites recordings that aren't there.
            return .warning
        case .autocodeEnded(let line):
            // D23: a Stop says nothing more (they stopped it); a failure and a partial run are
            // news, by the web chip's own kinds (`AutoCodeEndedLine.glyphKind`).
            return line.glyphKind
        case .deltaOnly(.unanalysed), .ready(_, .some(.unanalysed)):
            // Blue ⓘ. Nothing went wrong — there is simply more material than
            // the report has read, and the researcher put it there. See
            // `ProjectSidebarOutline.subtitlePrefixGlyph` for why ⓘ is the right
            // picture and how it amends the `info` ruling.
            return .info
        case .stopping, .running, .queued, .partial,
             .addingInterviews, .exportingReport, .savingNotebook, .preparingSignals, .runUsage, .copying,
             .importingBatch, .readingScreens, .codingQuotes, .copyCancelling, .waitingForWhisper,
             .ready, .placeholder:
            // Progress, and states the researcher caused. `.stopped` and
            // `.partial` have an available act — resume, analyse — and still get
            // nothing, because the act is not the test. They already know.
            return nil
        }
    }

    /// A failed run's glyph by category (audit, owner-approved 15 Nov 2026):
    /// "Already analysed" is not a failure (info), and a stop filed as a
    /// failure is the researcher's own act (no glyph, as `.stopped`).
    private static func failureGlyph(_ category: PipelineFailureCategory?) -> MessageKind? {
        switch category {
        case .outputExists: return .info
        case .userSignal: return nil
        default: return .error
        }
    }

    /// Whether the project can't be reached right now, so the row dims. The
    /// availability twin of `.cantFind`, which dims via `availability.isReady`.
    var isUnreachable: Bool {
        if case .unreachable = self { return true }
        return false
    }

    /// The ended AutoCode line this variant carries, if it is one.
    var autocodeLine: AutoCodeEndedLine? {
        if case .autocodeEnded(let line) = self { return line }
        return nil
    }

    /// Whether the glyph opens the diagnostic popover. Derived from
    /// `glyphAction` so the two can't disagree.
    var isDiagnostic: Bool { glyphAction == .diagnostics }
}

/// The single data-drift segment a row may surface (it shows at most one;
/// `ProjectSubtitle.pickDelta` arbitrates "forked wins over missing wins over
/// unanalysed").
enum SubtitleDelta: Equatable {
    case unanalysed(count: Int)
    case missing(count: Int)
    /// The analysis database holds more than one project row, so the report
    /// shows a different project from the one the last run wrote. A defect
    /// signal, not drift the researcher caused — see
    /// `UnanalysedState.databaseForked`.
    case databaseForked
}

/// Display state of an in-flight drag-import copy into a project, fed to
/// `resolve`. Decoupled from `CopyMachinery.InFlight` (the actor type) so the
/// resolver stays pure and testable. `.copying` carries the 0…1 byte fraction;
/// `.cancelling` is the rollback window after the user hits cancel.
enum CopyDisplay: Equatable {
    case copying(fraction: Double)
    case cancelling
}

/// Display state of a Save Notebook As… making clips for a project, fed to
/// `resolve` (`NotebookSaveProgress`). `total` 0 is "not counted yet".
enum NotebookSaveDisplay: Equatable {
    case making(done: Int, total: Int)
    case cancelling
}

/// Pure resolver for the sidebar row's subtitle — the cross-source precedence
/// chain lifted out of `ProjectRow`'s view body so it's testable in isolation
/// (the house rule: "a decision a view makes belongs in a testable helper, not
/// the view"; `desktop/CLAUDE.md`). It's also the substrate a future detail
/// pane would share — same arbitrated state rendered at two fidelities
/// (`docs/design-desktop-project-status.md` §6/§7).
///
/// No `i18n`, no `DateFormatter`, no SwiftUI — inputs are plain values, the
/// output is a `SubtitleVariant` carrying raw data the view then renders.
enum ProjectSubtitle {

    /// The report server for this project couldn't start (audit row 27): the
    /// row reads "Couldn’t open" behind the error glyph. A sentinel message, as
    /// `EventLogReader.stranded` is, so the variant needs no case of its own.
    static let serveFailed = FailureMessage(
        key: "desktop.pipeline.diagnostic.header.serveFailed", vars: [:], english: "Couldn’t open")

    /// Apply the precedence chain to the concurrent conditions and return the
    /// single winning variant.
    ///
    /// **Order (settled 18 Jun 2026 — `docs/design-desktop-project-status.md`
    /// §Precedence, §5):**
    /// `cantFind (availability) › failed › running › unreachable ›
    /// completedPartial › reportError › queued / stopped / partial ›
    /// (idle: adding › exporting › batch › copying › forked › reportError ›
    /// AutoCode failed or partial › run usage › AutoCode count › preparing Signals ›
    /// AutoCode stopped › screens › missing › unanalysed › silence)`, where the AutoCode
    /// count, its Stop and screens yield to a delta with a glyph (landing plan Phase 5). The report crash (21 Oct 2026)
    /// yields to the verb-led and cause-shaped states and to the idle
    /// activities and the error-kind delta, and takes the line from the rest
    /// — `ReportCrash.outranks` plus the placement in `resolveIdle`. Preparing
    /// Signals (30 Oct 2026) sits just above screen reading (owner's call: it is
    /// short-lived and Screens is long), so the missing-files warning waits
    /// behind it: seconds after a run, and as long as a codebook apply takes on
    /// a study with no report yet (the server withholds the lens for the whole
    /// job). Screen reading
    /// (14 Oct 2026) joins the idle tier after copying and the distress
    /// deltas (forked, missing), above the quiet `unanalysed` one.
    ///
    /// The idle tier's terminus is **silence, not a date** — Schema E, 29 Jul
    /// 2026. See `resolveIdle`.
    ///
    /// `cantFind` outranks *all* activity: you can't open the report if the
    /// folder's gone, and a run against a vanished folder is already doomed, so
    /// "can't reach the folder" is the only honest line. Copying sits *below* the verb-led pipeline
    /// states (you can't run and copy at once in practice) but *above* the
    /// resting date/delta — an active import outranks "last analysed N days ago".
    /// The count a done-with-warnings row says, or nil for "Partial completion". Only a run
    /// that lost sessions says how many; a run with no failure that only left quotes out has
    /// every session in the report, so it says "3 of 3 sessions analysed" beside the warning
    /// glyph rather than calling a complete run partial. The row and the popover headline
    /// both read this, so they cannot disagree.
    static func completedPartialAnalysed(_ summary: PipelineSummary) -> SessionsAnalysed? {
        guard let analysed = summary.sessionsAnalysed else { return nil }
        if summary.totalFailureCount == 0, summary.leftOutCount > 0 || summary.warningCount > 0 {
            return analysed
        }
        return analysed.done < analysed.total ? analysed : nil
    }

    static func resolve(
        availability: ProjectAvailability,
        pipelineState: PipelineState?,
        isStopping: Bool,
        addingCount: Int?,
        exportingReport: Bool = false,
        notebookSave: NotebookSaveDisplay? = nil,
        preparingSignals: Bool = false,
        runUsage: RunUsageLine? = nil,
        copy: CopyDisplay?,
        importBatch: (done: Int, total: Int)?,
        screens: (done: Int, total: Int)? = nil,
        autocode: (done: Int, total: Int)? = nil,
        autocodeEnded: AutoCodeEndedLine? = nil,
        autocodeStopping: Bool = false,
        reportCrash: ReportCrash? = nil,
        startupRefusal: StudyStartupRefusal? = nil,
        serveFailedToStart: Bool = false,
        lastRunAt: Date?,
        missingCount: Int,
        unanalysedCount: Int,
        databaseForked: Bool = false
    ) -> SubtitleVariant {
        // Tier 1 — availability beats everything when the project can't be
        // reached. `.ready` falls through.
        if case .cantFind(let reason) = availability {
            return .cantFind(reason: reason)
        }

        if let startupRefusal {
            return .failed(message: startupRefusal.failureMessage)
        }

        // The report server couldn't start, so the report can't open. A run in
        // flight, and a failed run (which says more), keep the line.
        if serveFailedToStart {
            switch pipelineState {
            case .running, .queued, .failed, .failedWithDiagnostic, .unreachable:
                break
            case .completedPartial, .stopped, .partial, .ready, .none, .scanning, .idle:
                return .failed(message: Self.serveFailed)
            }
        }

        // Tier 2–4 — verb-led pipeline activity. Exhaustive with no `default`:
        // an unmapped future `PipelineState` should be a compile error here,
        // not a silent fall-through to "ready".
        switch pipelineState {
        case .failed(let message, let category):
            return .failed(message: message, category: category)
        case .failedWithDiagnostic(let summary):
            return .failedDiagnostic(category: PipelineFailureCategory(
                rawValue: summary.dominantCategory().rawValue))
        case .completedPartial(let summary):
            // Every failure a deferral is a session waiting for Whisper, not a
            // run that went wrong. A real failure beside one keeps the warning.
            let failures = summary.allFailures
            if !failures.isEmpty, failures.allSatisfy({ $0.cause.category == .deferred }) {
                return .waitingForWhisper
            }
            return .completedPartial(analysed: completedPartialAnalysed(summary))
        case .running:
            // Stopping outranks progress — acknowledge the Stop click.
            return isStopping ? .stopping : .running
        case .queued(let position):
            // The window's report crashed (decision #2): a queued run may not
            // start for hours, and the stack has no other door meanwhile.
            // `ReportCrash.outranks` is the arbitration, exhaustive over
            // `PipelineState`; the arms above it never reach here.
            if let reportCrash, ReportCrash.outranks(pipelineState) { return .reportError(reportCrash) }
            return .queued(position: position)
        case .stopped(_, let interrupted):
            if let reportCrash, ReportCrash.outranks(pipelineState) { return .reportError(reportCrash) }
            return .stopped(interrupted: interrupted)
        case .partial(let kind, _):
            if let reportCrash, ReportCrash.outranks(pipelineState) { return .reportError(reportCrash) }
            return .partial(transcribeOnly: kind == "transcribe-only")
        case .unreachable(let reason):
            return .unreachable(reason: reason)
        case .ready, .none, .scanning, .idle:
            // No verb-led activity — fall to the idle chain. `.scanning`'s
            // spinner lives in the title-line right slot, not the subtitle, so
            // it resolves the same as idle here.
            return resolveIdle(
                addingCount: addingCount,
                exportingReport: exportingReport,
                notebookSave: notebookSave,
                preparingSignals: preparingSignals,
                runUsage: runUsage,
                copy: copy,
                importBatch: importBatch,
                screens: screens,
                autocode: autocode,
                autocodeEnded: autocodeEnded,
                autocodeStopping: autocodeStopping,
                reportCrash: ReportCrash.outranks(pipelineState) ? reportCrash : nil,
                lastRunAt: lastRunAt,
                missingCount: missingCount,
                unanalysedCount: unanalysedCount,
                databaseForked: databaseForked
            )
        }
    }

    /// The idle / ready tier: the activities (adding › cloud batch › copy),
    /// then the error-kind delta (forked), then the window's report crash,
    /// then screen reading over the warning delta (missing), then the quiet
    /// `unanalysed` delta, then **nothing at all**.
    ///
    /// `lastRunAt` is accepted but **not read** (Schema E — the bare date it
    /// used to produce is retired). It stays in the signature because the
    /// deferred Appearance pref would restore the `.ready(date:delta:)` branch
    /// verbatim, and because callers already thread it. The *baseline* job that
    /// `lastPipelineRunAt` still does happens upstream, in
    /// `ProjectIndex.handleWatcherUpdate` — it gates whether `unanalysedCount`
    /// is non-zero at all.
    private static func resolveIdle(
        addingCount: Int?,
        exportingReport: Bool,
        notebookSave: NotebookSaveDisplay?,
        preparingSignals: Bool,
        runUsage: RunUsageLine?,
        copy: CopyDisplay?,
        importBatch: (done: Int, total: Int)?,
        screens: (done: Int, total: Int)?,
        autocode: (done: Int, total: Int)?,
        autocodeEnded: AutoCodeEndedLine?,
        autocodeStopping: Bool,
        reportCrash: ReportCrash?,
        lastRunAt: Date?,
        missingCount: Int,
        unanalysedCount: Int,
        databaseForked: Bool
    ) -> SubtitleVariant {
        // The pre-copy "Adding N interviews…" gesture ack outranks the copy and
        // the resting date/delta (the ~2 s floor keeps it up briefly). It yields
        // to `.running` automatically — that's returned by the main switch before
        // we ever reach the idle tier.
        if let addingCount { return .addingInterviews(count: addingCount) }
        // The Export Report press, until its save panel shows (#24). After
        // "Adding", which has its own short floor; above the longer-running
        // batch and copy, because it answers a press the researcher just made.
        if exportingReport { return .exportingReport }
        // Save Notebook As… making its clips: the same tier as the report's export,
        // just below it (a press seconds old outranks a job minutes long), above
        // the batch and copy, since the researcher started it and is waiting.
        if let notebookSave {
            switch notebookSave {
            case .making(let done, let total): return .savingNotebook(done: done, total: total)
            case .cancelling: return .copyCancelling
            }
        }
        // A cloud batch outranks a local copy, and both outrank the resting
        // date/delta. The order matters in exactly one situation and it is a
        // real one: a researcher can drop files on a project while a cloud
        // batch is landing in it. The batch is the longer-running and less
        // visible of the two — a local clonefile is near-instant and the
        // researcher just watched themselves start it — so the batch keeps the
        // line. Nothing is lost: the copy's own ~2s "Adding N interviews…" ack
        // has already been shown above.
        if let importBatch {
            return .importingBatch(done: importBatch.done, total: importBatch.total)
        }
        // An active local copy (or its cancellation) outranks the resting date/delta.
        if let copy {
            switch copy {
            case .copying(let fraction): return .copying(fraction: fraction)
            case .cancelling: return .copyCancelling
            }
        }
        let delta = pickDelta(missingCount: missingCount, unanalysedCount: unanalysedCount,
                              databaseForked: databaseForked)
        // The window's report crashed (decision #2, 21 Oct 2026). Every act
        // the researcher started (an add, a batch, a copy) has kept the line
        // above, and so does an error-kind delta: a forked database is a
        // plausible cause of the crash and the graver fact, and a warning
        // must not hide an error. The crash then outranks screen reading and
        // the warning/info deltas — the report can't be read at all right
        // now, and the stack has no other door. Read off the delta's own
        // kind, as the screens arm below does, so the two can't disagree.
        if let delta, SubtitleVariant.deltaOnly(delta).glyphKind == .error {
            return .deltaOnly(delta)
        }
        if let reportCrash {
            return .reportError(reportCrash)
        }
        // An AutoCode run that failed or finished partly (D23). **Lead to confirm** (landing
        // plan Phase 5): it ranks only in this idle tier, so every pipeline state above it (a run
        // in flight, queued, stopped, failed, partial) keeps the line, and the line comes back
        // when that clears. Here it takes the line from everything news-free and from the
        // warning and info deltas: an error is graver than missing files, and a partial run
        // is news the researcher has not seen (it clears when they open the study, and the delta
        // returns). It yields to the acts they started, an error-kind delta and the report
        // crash, as the AutoCode count does. Above the count too: a failure of one codebook
        // outranks another's progress.
        if let autocodeEnded, autocodeEnded.glyphKind != nil {
            return .autocodeEnded(autocodeEnded)
        }
        // What a successful run used, for its few seconds (owner, 18 Nov
        // 2026). It takes only a moment that carries no news of its own: any
        // delta (a warning, an info, an error) keeps its line, as a failure or
        // a partial run does upstream ("failure, warning, info: unchanged").
        // Above Signals and screen reading, which start as a run ends and can
        // last minutes to hours, so the line is not lost behind them; they
        // come back when it clears.
        if let runUsage, delta == nil { return .runUsage(runUsage) }
        // Read off the delta's own glyph classification, so the two cannot
        // disagree about which deltas are distress.
        let deltaKind = delta.flatMap { SubtitleVariant.deltaOnly($0).glyphKind }
        let deltaNeedsAttention = deltaKind == .warning || deltaKind == .error
        // A codebook being applied for the first time is work on the quotes the run just made,
        // and it ranks over the Signals line and the screen read. Over Signals because the apply
        // holds the Signals build open for its whole length (`start_autocode` brackets the job
        // with `begin_signals_preparing`), so with no report yet the window's bridge says "lens
        // withheld" for minutes and "Picking up Signals…" would hide the count the entire time;
        // the line hands over to Signals when the count reaches its total (`AutoCodeProgress.parse`
        // returns nil then), which is when the build really begins. Over the screen read it
        // usually follows because that has finished by the time the house default starts, and a
        // manual Apply can overlap one. It yields to the same deltas screen reading does.
        if let autocode, !deltaNeedsAttention {
            // A Stop the researcher just asked for reads "Stopping…" at once, the run's own
            // acknowledgement, until the count goes (Phase 5a review).
            if autocodeStopping { return .stopping }
            return .codingQuotes(done: autocode.done, total: autocode.total)
        }
        // The first Signals report is being built (the window's bridge says the
        // lens is withheld and no run is in flight, or the native prior for the
        // moment a first run ends). Above screen reading by the owner's call:
        // it lasts seconds and the screen read can last hours, so the other
        // order would hide it entirely. It yields to everything above (the
        // acts the researcher started, an error-kind delta, the crash) and,
        // being short, it outranks the warning and info deltas for its few
        // seconds, which come back when it ends.
        if preparingSignals { return .preparingSignals }
        // A Stop the researcher made (D23: "Stopped", no glyph). Not news, so it ranks as the
        // quiet activities do: under the AutoCode count and Signals, over the screen read, and
        // yielding to any delta with a glyph. **Lead to confirm.**
        if let autocodeEnded, autocodeEnded.glyphKind == nil, !deltaNeedsAttention {
            return .autocodeEnded(autocodeEnded)
        }
        // Screen reading is the quietest activity: a background job the
        // researcher did not start by a gesture and cannot stop, so every act
        // they did start (an add, a batch, a copy) keeps the line over it, and
        // so does any delta that carries a glyph (a forked database, missing
        // files). A read can run for hours; hiding "the database has to be
        // rebuilt" behind a progress count for that long would be the row
        // lying by omission. It does outrank the quiet `+N unanalysed` delta —
        // something is happening in this project now. And it yields to a run
        // without asking: the main switch returns `.running` before the idle
        // tier is reached.
        if let screens, !deltaNeedsAttention {
            return .readingScreens(done: screens.done, total: screens.total)
        }
        // **Schema E (settled 29 Jul 2026) — a clean row is silent.** A delta is
        // an exception and earns a line; a project that is simply analysed and
        // fine says nothing, and `ProjectCellSpec` collapses `.placeholder` to a
        // single-line row. The bare last-run date that used to render here is
        // retired: a timestamp earns chrome when it records *someone else's*
        // action (why Mail has dates), and on one researcher's own machine they
        // already know what they did. Full rationale + the supersession note
        // (this overrides the June "defer until async" decision on its merits;
        // that trigger has NOT fired) in
        // `docs/design-desktop-project-status.md` §"Schema E".
        if let delta {
            return .deltaOnly(delta)
        }
        return .placeholder
    }

    /// Pick the single delta to surface: a forked database (the report is
    /// wrong) wins over missing (data drift) wins over unanalysed (a feature
    /// gap). Returns nil when none applies.
    static func pickDelta(missingCount: Int, unanalysedCount: Int,
                          databaseForked: Bool = false) -> SubtitleDelta? {
        if databaseForked {
            return .databaseForked
        }
        if missingCount > 0 {
            return .missing(count: missingCount)
        }
        if unanalysedCount > 0 {
            return .unanalysed(count: unanalysedCount)
        }
        return nil
    }
}
