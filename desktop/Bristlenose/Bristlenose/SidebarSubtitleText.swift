import Foundation

/// Substrate-free reproduction of `ProjectRow`'s subtitle **text** composition
/// (the i18n + date + CLDR-plural string production) for the native AppKit cell.
///
/// **Copied verbatim from `ProjectRow`, not shared by refactor.** Refactoring the
/// shipping flag-OFF SwiftUI row to share this would risk a regression in the
/// sidebar users run today, to serve the flag-ON WIP — a bad trade. `ProjectRow`'s
/// inline copy is deleted at cutover, leaving this as the single source; the
/// gallery diff + snapshot tests guard against transcription drift until then.
/// Every method cites the `ProjectRow.swift` lines it mirrors.
///
/// TEXT ONLY — the prefix/failure glyphs and trailing ring/affordances are the
/// cell's job (Phases 2–4). Returns `nil` for `.placeholder` (→ single-line row).
///
/// `@MainActor` because `I18n` is main-actor-isolated (the project defaults to
/// nonisolated); the cell builds on the main thread, same as `ProjectRow`.
@MainActor
enum SidebarSubtitleText {

    /// The visible subtitle string for a resolved variant, or `nil` when the row
    /// shows no subtitle line (`.placeholder`). Mirrors `ProjectRow.subtitleContent`
    /// (`ProjectRow.swift:228-277`) — text production only.
    static func text(for variant: SubtitleVariant,
                     availability: ProjectAvailability,
                     progress: PipelineProgress?,
                     i18n: I18n) -> String? {
        switch variant {
        case .cantFind:
            // Text + glyph both derive from `availability` (`:234`).
            return availability.subtitle(using: i18n)
        case .failed(let message, let category):
            if let refusal = message.startupRefusal { return refusal.rowLabel(using: i18n) }
            // **Not the summary.** `.failed` used to pass Python's raw sentence
            // straight through — "All topic segmentation calls failed." is 36
            // chars against a ~22-char row budget, so it truncated mid-phrase in
            // English, before any locale swell. Its sibling `.failedDiagnostic`
            // had already solved this: a short localised header on the row, the
            // detail in the popover. Which of the two a researcher saw depended
            // only on whether Python happened to write a `summary` field, so the
            // row said different things about the same event. Now both say
            // "Run failed"; the summary is rendered by `degradedBody` in
            // `ProjectDiagnosticPopover`, which is sized for it. (26 Aug 2026.)
            // A cause the researcher can fix gets its own short label instead
            // (14 Nov 2026): see `failedText`.
            return failedText(category: category, provider: message.vars["provider"],
                              messageKey: message.key, i18n: i18n)
        case .failedDiagnostic(let category):
            return failedText(category: category, provider: nil, i18n: i18n)
        case .completedPartial(let analysed):
            return Self.completedPartialRowText(analysed, i18n: i18n)
        case .reportError:
            // One key for the row and the popover headline, as "Run failed"
            // is. 24 characters in English against the ~22 budget: it fits the
            // 240pt sidebar; German is the long one (the row truncates, the
            // popover says it whole).
            return i18n.t("desktop.pipeline.diagnostic.header.reportError")
        case .needsUpdating:
            // Beside "Needs a newer Bristlenose" (`newerRow`), the other half of the pair.
            return i18n.t("desktop.studyStartup.needsUpdatingRow")
        case .stopping, .running, .queued, .stopped, .partial, .unreachable,
             .addingInterviews, .exportingReport, .preparingSignals, .copying, .importingBatch,
             .readingScreens, .codingQuotes, .copyCancelling, .waitingForWhisper:
            return activityText(variant, progress: progress, separator: " · ", i18n: i18n)  // :255-259
        case .runUsage(let line):
            return line.text(i18n: i18n)
        case .autocodeEnded(let line):
            return autocodeEndedText(line, i18n: i18n)
        case .ready(let date, let delta):
            return readyText(date: date, delta: delta, i18n: i18n)           // :260-267
        case .deltaOnly(let delta):
            return deltaText(for: delta, i18n: i18n)                         // :268-272
        case .placeholder:
            return nil                                                       // :273-275 → collapse
        }
    }

    /// The row text for a failed run: what failed, in the category's short
    /// label, so the researcher can tell what to fix.
    ///
    /// The red error glyph already says it failed, so "Run failed" adds nothing
    /// to act on (owner, 14 Nov 2026). Keyed on the **category**, which every
    /// failed state carries, not on the sentence: Python usually writes its own
    /// sentence, which reaches the app as a passthrough with no key.
    ///
    /// - A cause fixed at the provider (key, credit, reachability, outage)
    ///   names the provider the run used when we know it: "Gemini key
    ///   rejected", "Gemini out of credit", "Couldn’t reach Gemini". Without
    ///   one: "API key rejected", the category label, "No connection".
    /// - A run that never ended ("Interrupted"), never launched ("Couldn’t
    ///   start"), or a report server that never started ("Couldn’t open") is
    ///   told apart by its message, since all three are category `unknown`.
    /// - A stop filed as a failure reads "Stopped", as the researcher's own stop does.
    /// - Unknown cause: "Run failed", the one honest thing to say.
    /// - Everything else: a row label where the category's own is vague
    ///   ("Disk full", "FFmpeg missing"), else `desktop.pipeline.category.*`,
    ///   the label the popover shows beside "Category:".
    ///
    /// A missing translation falls back to "Run failed", never the raw key.
    /// Owner-approved from the mockup `docs/mockups/sidebar-failure-labels.html`
    /// (15 Nov 2026); audit: `docs/private/reviews/sidebar-status-audit.md`.
    static func failedText(category: PipelineFailureCategory?, provider: String?,
                           messageKey: String? = nil, i18n: I18n) -> String {
        // Keys spelled whole, not built from a prefix: the orphan gate
        // (`tests/test_locale_key_readers.py`) reads literals.
        let fallback = "desktop.pipeline.diagnostic.header.failed"
        let key: String
        var vars: [String: String] = [:]
        /// The provider-named label when the run's provider is known, else `generic`.
        func named(_ withProvider: String, else generic: String) -> String {
            guard let provider else { return generic }
            vars = ["provider": provider]
            return withProvider
        }
        if messageKey == FailureMessage.keySpendLimitKey {
            // The key reached its own spend limit: the row names the key, since
            // "out of credit" would send the researcher to add credit, which does
            // not lift it. Without a provider, the label alone.
            key = named("desktop.pipeline.diagnostic.header.failedKeySpendLimit",
                        else: "desktop.pipeline.diagnostic.header.failedKeySpendLimitGeneric")
            let value = i18n.t(key, vars)
            return value == key ? i18n.t(fallback) : value
        }
        switch messageKey {
        case EventLogReader.stranded.key:
            return i18n.t("desktop.pipeline.diagnostic.header.interrupted")
        case FailureMessage.launchFailedKey:
            return i18n.t("desktop.pipeline.diagnostic.header.failedLaunch")
        case ProjectSubtitle.serveFailed.key:
            return i18n.t("desktop.pipeline.diagnostic.header.serveFailed")
        default:
            break
        }
        switch category {
        case nil, .unknown:
            return i18n.t(fallback)
        case .auth:
            key = named("desktop.pipeline.diagnostic.header.failedAuth",
                        else: "desktop.pipeline.diagnostic.header.failedAuthGeneric")
        case .outOfCredit:
            key = named("desktop.pipeline.diagnostic.header.failedOutOfCredit",
                        else: PipelineFailureCategory.outOfCredit.labelKey)
        case .network:
            key = named("desktop.pipeline.diagnostic.header.failedNetwork",
                        else: "desktop.pipeline.diagnostic.header.failedNetworkGeneric")
        case .apiServer:
            key = named("desktop.pipeline.diagnostic.header.failedApiServer",
                        else: PipelineFailureCategory.apiServer.labelKey)
        case .apiRequest: key = "desktop.pipeline.diagnostic.header.failedApiRequest"
        case .providerNotSetUp: key = "desktop.pipeline.diagnostic.header.failedNoProvider"
        case .disk: key = "desktop.pipeline.diagnostic.header.failedDisk"
        case .missingInput: key = "desktop.pipeline.diagnostic.header.failedNoInput"
        case .missingBinary: key = "desktop.pipeline.diagnostic.header.failedNoFFmpeg"
        case .unusableInput: key = "desktop.pipeline.diagnostic.header.failedUnusableInput"
        case .userSignal: key = "desktop.chrome.pipeline.stopped"
        case let category?:
            key = category.labelKey
        }
        let value = vars.isEmpty ? i18n.t(key) : i18n.t(key, vars)
        return value == key ? i18n.t(fallback) : value
    }

    /// Localised text for the verb-led activity variants. Verbatim
    /// `ProjectRow.pipelineActivityText` (`:284-313`); `.running` composes the
    /// live ladder via the already-pure `RunProgressSubtitle`.
    static func activityText(_ variant: SubtitleVariant,
                             progress: PipelineProgress?,
                             separator: String,
                             i18n: I18n) -> String? {
        switch variant {
        case .importingBatch(let done, let total):
            // **The whole sentence, and it has no verb.**
            // `docs/mockups/cloud-import-sidebar-progress.html` §3: "the
            // download phase needs no verb at all — '3 of 4' is the whole
            // sentence." A count rather than a percentage or an ETA, because a
            // count is the question a closed window leaves: not how fast, not
            // which file, but how many are still to wait for.
            return i18n.t("desktop.chrome.pipeline.importBatch",
                          ["done": String(done), "total": String(total)])
        case .readingScreens(let done, let total):
            // A count, like the cloud batch, behind the one word that says
            // what is being counted — "3 of 10" alone would read as the
            // batch's sentence. No ETA here: it goes in the tooltip, and only
            // once the server has measured a rate (`screensTooltip`).
            return i18n.t("desktop.chrome.pipeline.screens",
                          ["done": String(done), "total": String(total)])
        case .codingQuotes(let done, let total):
            // The screens line's shape with the product name for the noun, so the two read as
            // siblings in every language (each locale's value is its screens phrase with
            // "AutoCode" for the first word). No ETA anywhere: nothing measures a rate for it.
            return i18n.t("desktop.chrome.pipeline.autocode",
                          ["done": String(done), "total": String(total)])
        case .stopping:
            return i18n.t("desktop.chrome.pipeline.stopping")
        case .running:
            return RunProgressSubtitle.compose(
                stage: progress?.stage,
                sessionsComplete: progress?.sessionsComplete,
                sessionsTotal: progress?.sessionsTotal,
                etaRemainingSeconds: progress?.etaRemainingSeconds,
                resuming: progress?.readsAsResuming ?? false,
                sessionsReadable: progress?.sessionsReadable,
                separator: separator,
                localize: { i18n.t($0, $1) },
                pluralize: { i18n.plural($0, count: $1) }
            )
        case .queued(let position):
            return i18n.t("desktop.chrome.pipeline.queuedPosition", ["position": String(position)])
        case .stopped(let interrupted):
            // The app quit or the Mac lost power mid-run: not the researcher's
            // stop, so it says so, beside a warning glyph (audit row 42).
            return i18n.t(interrupted
                ? "desktop.pipeline.diagnostic.header.interrupted"
                : "desktop.chrome.pipeline.stopped")
        case .partial(let transcribeOnly):
            return i18n.t(transcribeOnly
                ? "desktop.chrome.pipeline.transcribed"
                : "desktop.chrome.pipeline.partialRun")
        case .unreachable(let reason):
            return i18n.t(rowKey(for: reason))
        case .addingInterviews(let count):
            return i18n.plural("desktop.chrome.addingInterviews", count: count)
        case .exportingReport:
            return i18n.t("common.export.exporting")
        case .preparingSignals:
            return i18n.t("desktop.chrome.pipeline.pickingUpSignals")
        case .copying(let fraction):
            let percent = min(100, max(0, Int((fraction * 100).rounded())))
            return i18n.t("desktop.chrome.pipeline.copying", ["percent": String(percent)])
        case .copyCancelling:
            return i18n.t("desktop.chrome.copyCancelling")
        case .waitingForWhisper:
            return i18n.t("desktop.chrome.pipeline.waitingForWhisper")
        case .cantFind, .failed, .failedDiagnostic, .completedPartial, .reportError,
             .needsUpdating, .runUsage, .autocodeEnded, .ready, .deltaOnly, .placeholder:
            return nil
        }
    }

    /// An ended AutoCode run's row text, in the pipeline run's words (landing plan D13, D23),
    /// none of it new copy: a Stop reads "Stopped" as the run's does; a partial run "Partial
    /// run"; a failure its category's label ("Out of credit", "Provider key issue", "Rate
    /// limited", …), or "Run failed" when the failure has none. The popover headline reads this
    /// too, so the two cannot disagree.
    static func autocodeEndedText(_ line: AutoCodeEndedLine, i18n: I18n) -> String {
        switch line.outcome {
        case .stopped:
            return i18n.t("desktop.chrome.pipeline.stopped")
        case .partial:
            return i18n.t("desktop.chrome.pipeline.partialRun")
        case .failed:
            let fallback = "desktop.pipeline.diagnostic.header.failed"
            // The key's own spend limit says so, not "Out of credit": topping up
            // the account would not lift it.
            let labelKey = line.failureKind == "key_spend_limit"
                ? "desktop.pipeline.diagnostic.header.failedKeySpendLimitGeneric"
                : line.pipelineCategory?.labelKey
            guard let labelKey else { return i18n.t(fallback) }
            let value = i18n.t(labelKey)
            return value == labelKey ? i18n.t(fallback) : value
        }
    }

    /// The AutoCode popover's sentence: the web chip's long one for the failure
    /// (`codebook.autocodeFailure.*`), and for a partial run the web toast's count first
    /// ("Tagged 87 of 112 quotes. Some batches failed."). Nil for a Stop, which has no popover.
    static func autocodeEndedSentence(_ line: AutoCodeEndedLine, i18n: I18n) -> String? {
        switch line.outcome {
        case .stopped:
            return nil
        case .failed:
            return i18n.t(line.failureSentenceKey)
        case .partial:
            let counted = i18n.t("common.autocode.toast.donePartial",
                                 ["processed": String(line.processed), "total": String(line.total)])
            return line.failureKind.isEmpty ? counted : counted + " " + i18n.t(line.failureSentenceKey)
        }
    }

    /// `.ready` rendering: bare date, then `· <delta>` when a delta rides along
    /// (`ProjectRow.swift:260-267` — the visible string; the delta's *button-ness*
    /// for `.unanalysed` is the cell's job, Phase 4).
    /// A partial completion's row line: "6 of 8 sessions analysed", or the
    /// "Partial completion" header when the count can't be said (decision
    /// #139). One home, so the AppKit cell and the SwiftUI row can't disagree.
    static func completedPartialText(_ analysed: SessionsAnalysed?, i18n: I18n) -> String {
        guard let analysed else {
            return i18n.t("desktop.pipeline.diagnostic.header.completed_partial")
        }
        return i18n.plural("desktop.pipeline.diagnostic.partialSessions", count: analysed.total,
                           ["done": String(analysed.done), "total": String(analysed.total)])
    }

    /// The row's line for a partial completion. With no count, "Some steps
    /// failed" (audit row 29): "Partial completion" doesn't say what's missing.
    /// The popover headline keeps "Partial completion", above the list it heads.
    static func completedPartialRowText(_ analysed: SessionsAnalysed?, i18n: I18n) -> String {
        analysed == nil
            ? i18n.t("desktop.pipeline.diagnostic.header.someStepsFailed")
            : completedPartialText(analysed, i18n: i18n)
    }

    static func readyText(date: Date, delta: SubtitleDelta?, i18n: I18n) -> String {
        let dateText = formatBareDate(date, i18n: i18n)
        guard let delta else { return dateText }
        return "\(dateText) · \(deltaText(for: delta, i18n: i18n))"
    }

    /// The row's words for an unreachable folder. A folder that is there but
    /// can't be read says what Locate… fixes ("No access to folder", audit
    /// row 24); the popover keeps the reason's own headline.
    static func rowKey(for reason: UnreachableReason) -> String {
        reason == .unreadable ? "desktop.chrome.pipeline.unreachable.noAccess" : reason.localeKey
    }

    /// Delta segment → string. `ProjectRow.deltaSegment` (`:421-444`).
    static func deltaText(for delta: SubtitleDelta, i18n: I18n) -> String {
        switch delta {
        case .unanalysed(let count): return deltaText(prefix: "unanalysedSubtitle", count: count, i18n: i18n)
        case .missing(let count):    return deltaText(prefix: "missingFilesSubtitle", count: count, i18n: i18n)
        case .databaseForked:        return i18n.t("desktop.chrome.databaseForked")
        }
    }

    /// CLDR-plural count phrase. Mirrors `ProjectRow.deltaText` — Czech needs
    /// one/few/many/other; ko/ja carry only `_other`. Selection + `_other`
    /// fallback both live in `I18n.plural`.
    static func deltaText(prefix: String, count: Int, i18n: I18n) -> String {
        i18n.plural("desktop.chrome.\(prefix)", count: count)
    }

    /// The composed hover tooltip — everything the one-line subtitle could not
    /// say. Mirrors `ProjectRow.rowTooltip` (`ProjectRow.swift:617-640`).
    ///
    /// **A v1 stopgap, and deliberately not the design.** `design-desktop-
    /// project-status.md` §5 fixes one condition per line and forbids composing
    /// two, so a running project's drift and a drifted project's session count
    /// are *deliberately* dropped from the visible row. §5 names **the detail
    /// pane** as where the non-winners get room — "that's its reason to exist".
    /// It does not say hover. This tooltip is `ProjectRow`'s own local answer,
    /// ported here only so the AppKit cell isn't strictly worse than the row it
    /// replaces; the intended direction is a cycling departure-board line that
    /// shows each condition in turn, which is a real design and not this.
    ///
    /// So: **do not grow this.** Hover is a rock to look under — it is
    /// undiscoverable, unavailable to touch and keyboard, and every segment
    /// added here is one the row should have found a way to say. If you are
    /// reaching for it to surface something new, that is the signal the row
    /// needs the departure board, not that the tooltip needs another clause.
    ///
    /// PII: **counts only — never interpolate `newFiles` / `missingFiles`
    /// basenames.** Accessibility services have system-wide read access, and the
    /// watcher's filenames-stay-UI-only invariant means rendered text and
    /// nothing else. `RunProgressEvent` is counts/timings, so the progress
    /// ladder is safe to lead with.
    ///
    /// Returns `nil` when there is nothing to add, so the caller can leave
    /// `toolTip` unset rather than showing an empty bubble.
    /// Why a row is "Waiting for Whisper". What we know and no more: Apple's
    /// model was not sure (a confidence gate, which muddy audio in the right
    /// language trips too), so the sentence names no language and claims no
    /// cause.
    static func waitingForWhisperHint(i18n: I18n) -> String {
        i18n.t("desktop.chrome.pipeline.waitingForWhisperHint")
    }

    static func tooltip(for variant: SubtitleVariant,
                        data: UnanalysedState?,
                        progress: PipelineProgress?,
                        screens: ScreenReadingProgress? = nil,
                        copy: CopyProvenance? = nil,
                        i18n: I18n) -> String? {
        var parts: [String] = []
        // Screen reading leads the same way a run's ladder does — it is the
        // row's own line, plus the time left when there is one to give.
        if case .readingScreens = variant,
           let line = screensTooltip(variant, progress: screens, i18n: i18n) {
            parts.append(line)
        }
        // Lead with the FULL progress ladder while a run is in flight: the
        // visible subtitle truncates it on a narrow column, so hover is also
        // where the untruncated form lives. `.stopping` is excluded — it
        // outranks progress and has nothing to expand.
        if case .running = variant,
           let ladder = activityText(variant, progress: progress,
                                     separator: " · ", i18n: i18n) {
            parts.append(ladder)
        }
        // "Picking up Signals…" in full: a long locale truncates on the row
        // (German and Finnish are the long ones), and hover is where the whole
        // sentence lives, as the ladder's is.
        if case .preparingSignals = variant,
           let line = activityText(variant, progress: nil, separator: " · ", i18n: i18n) {
            parts.append(line)
        }
        // "AutoCode · 1012 of 2500" in full: a count over a thousand quotes in a long locale
        // truncates on the row, and hover is where the whole line lives, as for Signals.
        if case .codingQuotes = variant,
           let line = activityText(variant, progress: nil, separator: " · ", i18n: i18n) {
            parts.append(line)
        }
        // A run's usage line in full: the German and Finnish cost lines, and
        // "under US$0.01", are past the row's budget and truncate.
        if case .runUsage(let line) = variant {
            parts.append(line.text(i18n: i18n))
        }
        // "Waiting for download" in full: the row's own line, said whole, as
        // the ladder above is — not a further condition.
        if case .waitingForWhisper = variant {
            parts.append(waitingForWhisperHint(i18n: i18n))
        }
        if let count = data?.sessionCount {
            parts.append(deltaText(prefix: "interviewCount", count: count, i18n: i18n))
        }
        if let data {
            if !data.newFiles.isEmpty {
                parts.append(i18n.t("desktop.chrome.tooltipWaiting",
                                    ["count": String(data.newFiles.count)]))
            }
            if !data.missingFiles.isEmpty {
                parts.append(deltaText(prefix: "missingFilesSubtitle",
                                       count: data.missingFiles.count, i18n: i18n))
            }
        }
        // Last: where a copy came from is standing fact, not news.
        switch copy {
        case .of(let name):
            parts.append(i18n.t("desktop.chrome.tooltipCopiedFrom", ["name": name]))
        case .elsewhere:
            parts.append(i18n.t("desktop.chrome.tooltipCopiedFromElsewhere"))
        case nil:
            break
        }
        return parts.isEmpty ? nil : parts.joined(separator: " · ")
    }

    /// The screen-reading line with its time left: "Screens · 3 of 10 · ~4 min
    /// left". The time appears only once the server has measured a rate —
    /// never from a constant, so the warm-up says "0 of 10" and nothing about
    /// time. Reuses the run's minute-granular ETA wording (`etaText`), not its
    /// estimator. Nil for any other variant.
    static func screensTooltip(_ variant: SubtitleVariant,
                               progress: ScreenReadingProgress?,
                               i18n: I18n) -> String? {
        guard case .readingScreens = variant,
              let line = activityText(variant, progress: nil, separator: " · ", i18n: i18n)
        else { return nil }
        guard let eta = RunProgressSubtitle.etaText(progress?.etaSeconds,
                                                    localize: { i18n.t($0, $1) },
                                                    pluralize: { i18n.plural($0, count: $1) })
        else { return line }
        return line + " · " + eta
    }

    /// Bare progressive-coarsen date. Verbatim `ProjectRow.formatBareDate`
    /// (`:528-557`) — Just now / Today / Yesterday / D MMM / MMM YYYY; future
    /// dates (clock skew) skip the relative branches.
    static func formatBareDate(_ date: Date, i18n: I18n) -> String {
        let appLocale = Locale(identifier: i18n.locale)
        let now = Date()
        let elapsed = now.timeIntervalSince(date)

        if elapsed >= 0 && elapsed < 5 * 60 {
            return i18n.t("desktop.chrome.dateRelativeJustNow")
        }

        let calendar = Calendar(identifier: .gregorian)
        if elapsed >= 0 {
            if calendar.isDateInToday(date) || calendar.isDateInYesterday(date) {
                return relative(date, now: now, locale: appLocale)
            }
        }

        let nowYear = calendar.component(.year, from: now)
        let dateYear = calendar.component(.year, from: date)
        let f = DateFormatter()
        f.locale = appLocale
        if dateYear == nowYear {
            f.setLocalizedDateFormatFromTemplate("d MMM")
        } else {
            f.setLocalizedDateFormatFromTemplate("MMM yyyy")
        }
        return f.string(from: date)
    }

    /// Named relative ("today"/"yesterday"), sentence-cased. Verbatim
    /// `ProjectRow.relative` (`:563-570`).
    static func relative(_ date: Date, now: Date, locale: Locale) -> String {
        let f = RelativeDateTimeFormatter()
        f.locale = locale
        f.dateTimeStyle = .named
        f.unitsStyle = .full
        let s = f.localizedString(for: date, relativeTo: now)
        return s.prefix(1).uppercased() + s.dropFirst()
    }
}

/// Where a copy came from, for its row's hover (`docs/design-project-identity.md`
/// §9). A copy keeps everything its original had, including the name, so two
/// rows can read alike; the hover is where the difference is said.
enum CopyProvenance: Equatable {
    /// The original is in the sidebar, under this name today.
    case of(String)
    /// The original is not in the sidebar (removed, or never added here).
    case elsewhere

    /// Nil for a project that is not a copy. Matches the original by study id,
    /// never by name or path, so a renamed or moved original still resolves.
    static func resolve(copiedFrom: String?, projects: [Project]) -> CopyProvenance? {
        guard let copiedFrom else { return nil }
        if let original = projects.first(where: { $0.studyID == copiedFrom }) {
            return .of(original.name)
        }
        return .elsewhere
    }
}
