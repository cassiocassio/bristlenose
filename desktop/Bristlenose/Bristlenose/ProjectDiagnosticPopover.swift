import SwiftUI

/// Diagnostic popover for a failure-shaped pipeline state — `.failed`,
/// `.completedPartial`, `.failedWithDiagnostic`. Extracted from the former
/// toolbar pill (`PipelineActivityItem`, since removed) so it can be presented
/// from the sidebar row's failure glyph, anchored to the project it describes.
///
/// Chrome (carried over from the original pill design): status-as-title header + optional
/// "Show Log" + a Copy icon; a scrolling per-stage failure breakdown below. No
/// action row — Retry / Change provider / Re-analyse… live in the project's
/// natural run affordance + Settings. The reduced-fidelity `.failed` path (no
/// `PipelineSummary`) renders `degradedBody`.
///
/// **The view owns its own size** — presenters must not pass a frame. Width is
/// nailed at `Self.width`; height is the content's, capped at `Self.ceiling`.
/// See `docs/design-pipeline-popover-sizing.md`. `showLog()` dismisses via
/// `@Environment(\.dismiss)`.
///
/// The static plaintext/overflow formatters below are the canonical home for the
/// copy-plaintext + overflow-plural logic — unit-tested directly.
struct ProjectDiagnosticPopover: View {
    let project: Project
    let state: PipelineState
    @ObservedObject var liveData: PipelineLiveData
    /// Re-grant folder access. Offered only when `state.needsFolderAccess`,
    /// in `Show Log`'s place — the log lives in the folder that can't be read.
    /// The caller closes the popover (an AppKit-hosted one ignores `dismiss`).
    var onLocate: (() -> Void)? = nil
    /// Closes the popover before Settings opens over it. Supplied by the
    /// presenter for the same reason as `onLocate`: an AppKit-hosted popover
    /// ignores `dismiss`.
    var closePopover: (() -> Void)? = nil
    /// The window's report crash, when the glyph was drawn for one (decision
    /// #2, 21 Oct 2026). Outranks `state` for the headline, the body and Copy
    /// details: the row lit for the crash, so the popover speaks of it. The
    /// header buttons are unchanged — Show Log keeps its shipped meaning,
    /// the project's log, shown only when the file exists. `state` may be the
    /// `.idle` stand-in from `ReportCrash.popoverState`, so no header button
    /// may key on `.idle`.
    var reportCrash: ReportCrash? = nil
    var startupRefusalOverride: StudyStartupRefusal? = nil
    /// An ended AutoCode run, when the glyph was drawn for one (landing plan D38): the AutoCode
    /// variant. Outranks `state` (the `.idle` stand-in) for the headline, the body and Copy, as
    /// `reportCrash` does. No Show Log: the pipeline's log is not where an AutoCode pass writes.
    var autocodeFailure: AutoCodeEndedLine? = nil
    @EnvironmentObject var i18n: I18n
    @Environment(\.dismiss) private var dismiss

    /// Total popover width, the 16pt inset included — the column the copy is
    /// written to. Fixed: only the height moves.
    static let width: CGFloat = 360
    /// A **maximum**, not a height. 320 was the shipped fixed height and is a
    /// good ceiling (it seats roughly seven wrapping rows) and a bad floor —
    /// four refusals left nearly half the box empty.
    static let ceiling: CGFloat = 320
    /// The popover's inset. Inside the envelope, so `width` is the total.
    private static let inset: CGFloat = 16

    /// Height follows content, capped at `ceiling`; the scroller appears only
    /// when the cap is actually reached.
    ///
    /// **Candidate order is load-bearing.** The un-scrolled body comes first so
    /// a short diagnostic sizes the popover to itself. The `ScrollView` is the
    /// FALLBACK and must stay last, because it is greedy along its scroll axis:
    /// put it first and it "fits" every proposal, the ladder never engages, and
    /// you have rebuilt the fixed box (`MCPAgentsSettingsView.swift` records the
    /// same trap one floor up). For the same reason the first candidate must
    /// never gain a `Spacer()`, a `maxHeight: .infinity`, or a `.fixedSize` —
    /// see `WelcomeDegradationLab.swift` and `WelcomeHomeView.swift`.
    ///
    /// The choice is made in-pass, so there is no measured height fed back into
    /// the measured subtree — which is what keeps this clear of the NSPopover
    /// resize-animation livelock the old fixed frame was mitigating (QA, 20 Apr
    /// 2026). That mitigation was for the live activity pill's `ProgressView`;
    /// this popover renders terminal states only and its body is a pure function
    /// of `state` — `liveData` is read solely by the copy action.
    var body: some View {
        ViewThatFits(in: .vertical) {
            shell { diagnosticBody }
            shell { ScrollView { diagnosticBody } }
        }
        .frame(width: Self.width)
        .frame(maxHeight: Self.ceiling)
    }

    /// Header + body at the popover's inset. Both candidates are this shell;
    /// they differ only in whether the body scrolls, so the header never does.
    private func shell(@ViewBuilder _ content: () -> some View) -> some View {
        VStack(alignment: .leading, spacing: 10) {
            header
            content()
        }
        .padding(Self.inset)
    }

    private var startupRefusal: StudyStartupRefusal? {
        if let startupRefusalOverride { return startupRefusalOverride }
        if case .failed(let message, _) = state { return message.startupRefusal }
        return nil
    }

    private var header: some View {
        HStack(spacing: 8) {
            // The buttons keep their labels whole; the headline wraps instead.
            Text(headlineStatus).font(.headline)
            Spacer()
            if autocodeFailure != nil {
                // The AutoCode variant offers Copy alone (below).
                EmptyView()
            } else if let copy = startupRefusal?.copyURL(
                projectFolder: URL(fileURLWithPath: project.path, isDirectory: true)) {
                // A development build's refusal reveals the copy it left (approved 12 Dec 2026).
                Button(i18n.t("desktop.menu.project.showInFinder")) {
                    NSWorkspace.shared.activateFileViewerSelecting([copy])
                }
                .buttonStyle(.bordered)
                .controlSize(.small)
                .fixedSize(horizontal: true, vertical: false)
            } else if startupRefusal == nil, state.needsFolderAccess, let onLocate {
                Button(i18n.t("desktop.chrome.locate")) { onLocate() }
                    .buttonStyle(.bordered)
                    .controlSize(.small)
                    .fixedSize(horizontal: true, vertical: false)
            } else if startupRefusal == nil, state.needsProvider {
                Button(i18n.t("desktop.pipeline.diagnostic.action.setUpProvider")) {
                    closePopover?()
                    SettingsWindow.shared.show(pane: .llm)
                }
                .buttonStyle(.bordered)
                .controlSize(.small)
                .fixedSize(horizontal: true, vertical: false)
            } else if startupRefusal == nil, state.needsTranscription,
                      WhisperDownloadModel.whisperInBuild {
                Button(i18n.t("desktop.pipeline.diagnostic.action.setUpTranscription")) {
                    closePopover?()
                    SettingsWindow.shared.show(pane: .transcription)
                }
                .buttonStyle(.bordered)
                .controlSize(.small)
                .fixedSize(horizontal: true, vertical: false)
            } else if startupRefusal == nil, FileManager.default.fileExists(
                atPath: PipelineRunner.logFileURL(for: project).path
            ) {
                Button(i18n.t("desktop.pipeline.diagnostic.action.showLog")) {
                    showLog()
                }
                .buttonStyle(.bordered)
                .controlSize(.small)
                .fixedSize(horizontal: true, vertical: false)
                .help(i18n.t("desktop.pipeline.diagnostic.action.showLogTooltip"))
            }
            Button {
                copyDiagnosticForCurrentState()
            } label: {
                if startupRefusal != nil {
                    Text(i18n.t("desktop.pipeline.diagnostic.action.copy"))
                } else {
                    Image(systemName: "doc.on.doc")
                }
            }
            .buttonStyle(.bordered)
            .controlSize(.small)
            .fixedSize(horizontal: true, vertical: false)
            .help(i18n.t("desktop.pipeline.diagnostic.action.copy"))
        }
    }

    @ViewBuilder
    private var diagnosticBody: some View {
        #if DEBUG
        if isAllGlyphsSwatchMode {
            allGlyphsSwatch
                .frame(maxWidth: .infinity, alignment: .leading)
        } else if isAllStatesContextMode {
            allStatesContext
                .frame(maxWidth: .infinity, alignment: .leading)
        } else {
            popoverBodyForCurrentState()
        }
        #else
        popoverBodyForCurrentState()
        #endif
    }

    /// **Exhaustive, no `default`.** A state whose sidebar glyph is clickable
    /// must have something to say here, and a `default` arm is how one comes to
    /// open a blank popover instead — the popover doc's own anti-pattern
    /// ("the affordance promises something it doesn't deliver"). `.unreachable`
    /// became clickable on 26 Aug 2026 and this switch is why it isn't empty.
    private var headlineStatus: String {
        if let startupRefusal { return startupRefusal.headline(using: i18n) }
        if let autocodeFailure {
            // The row's words, so the two cannot disagree.
            return SidebarSubtitleText.autocodeEndedText(autocodeFailure, i18n: i18n)
        }
        if reportCrash != nil {
            // The row's key, so the two cannot disagree (as "Run failed").
            return i18n.t("desktop.pipeline.diagnostic.header.reportError")
        }
        switch state {
        case .failed(let message, _):
            return message.startupRefusal?.headline(using: i18n)
                ?? i18n.t("desktop.pipeline.status.headline.failed")
        case .completedPartial(let summary):
            // The row's text, so the two cannot disagree: for a run that only left quotes
            // out it is "3 of 3 sessions analysed", not "Partial completion".
            return SidebarSubtitleText.completedPartialText(
                ProjectSubtitle.completedPartialAnalysed(summary), i18n: i18n)
        case .failedWithDiagnostic:
            return i18n.t("desktop.pipeline.diagnostic.header.failed")
        case .unreachable(let reason):
            return i18n.t(reason.localeKey)
        case .scanning, .idle, .queued, .running, .ready, .partial, .stopped:
            // Never opened for these — no glyph routes here (`glyphAction`).
            return ""
        }
    }

    @ViewBuilder
    private func popoverBodyForCurrentState() -> some View {
        if let startupRefusal {
            refusalBody(startupRefusal)
        } else if let autocodeFailure {
            autocodeBody(autocodeFailure)
        } else if let reportCrash {
            reportCrashBody(reportCrash)
        } else {
            popoverBodyForPipelineState()
        }
    }

    /// The AutoCode variant — `reportCrashBody`'s shape: the web chip's long sentence for the
    /// failure (with the partial run's count first), then the codebook's title as a caption.
    @ViewBuilder
    private func autocodeBody(_ line: AutoCodeEndedLine) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            if let sentence = SidebarSubtitleText.autocodeEndedSentence(line, i18n: i18n) {
                Text(sentence)
                    .font(.callout)
                    .textSelection(.enabled)
                    .frame(maxWidth: .infinity, alignment: .leading)
            }
            Text(line.title)
                .font(.caption)
                .foregroundStyle(.secondary)
                .textSelection(.enabled)
                .lineLimit(2)
                .truncationMode(.tail)
                .frame(maxWidth: .infinity, alignment: .leading)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    /// What Copy puts on the pasteboard for an ended AutoCode run: a forensic payload, English by
    /// decision as the other formats here are (`docs/design-i18n.md` §"Which surfaces are
    /// targets"). Static so it is testable without a view.
    static func formatAutoCodePlaintext(_ line: AutoCodeEndedLine, projectName: String) -> String {
        var lines = ["Bristlenose — \(projectName)", "AutoCode — \(line.title)",
                     "outcome: \(line.outcome.rawValue)"]
        if !line.failureKind.isEmpty { lines.append("failure_kind: \(line.failureKind)") }
        lines.append("quotes: \(line.processed) of \(line.total)")
        return lines.joined(separator: "\n")
    }

    /// The report crash — `unreachableBody`'s shape: one callout sentence
    /// (your analysis is safe, Retry reloads, send us the details if it
    /// recurs), then a caption of selectable detail, the error and the route.
    /// The stack frames are not drawn; they ride Copy details.
    @ViewBuilder
    private func reportCrashBody(_ crash: ReportCrash) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            Text(i18n.t("desktop.pipeline.diagnostic.reportError"))
                .font(.callout)
                .textSelection(.enabled)
                .frame(maxWidth: .infinity, alignment: .leading)
            Text("\(crash.message) · \(crash.route)")
                .font(.caption)
                .foregroundStyle(.secondary)
                .textSelection(.enabled)
                .lineLimit(3)
                .truncationMode(.tail)
                .frame(maxWidth: .infinity, alignment: .leading)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    private func refusalBody(_ refusal: StudyStartupRefusal) -> some View {
        VStack(alignment: .leading, spacing: 12) {
            Text(refusal.detail(using: i18n))
            if let consequence = refusal.consequence(using: i18n) { Text(consequence) }
        }
        .font(.callout)
        .textSelection(.enabled)
    }

    @ViewBuilder
    private func popoverBodyForPipelineState() -> some View {
        switch state {
        case .completedPartial(let summary), .failedWithDiagnostic(let summary):
            bucketsBody(summary: summary)
        case .failed(let message, let category):
            if let refusal = message.startupRefusal {
                refusalBody(refusal)
            } else {
                degradedBody(message: message, category: category)
            }
        case .unreachable(let reason):
            unreachableBody(reason: reason)
        case .scanning, .idle, .queued, .running, .ready, .partial, .stopped:
            EmptyView()
        }
    }

    /// `.unreachable` — one explanatory sentence and the folder it's about.
    ///
    /// The path is the payload. A researcher reading "Not responding" already
    /// knows *what*; the useful thing the row can't fit is *which folder*, and
    /// seeing `/Volumes/Backup Drive/…` is usually the whole diagnosis. Selectable
    /// so it can be pasted into a Finder Go-to-Folder or a support note; middle
    /// truncation because the tail is the informative end of a path.
    @ViewBuilder
    private func unreachableBody(reason: UnreachableReason) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            Text(i18n.t(reason.explanationKey))
                .font(.callout)
                .textSelection(.enabled)
                .frame(maxWidth: .infinity, alignment: .leading)
            if !project.path.isEmpty {
                Text(project.path)
                    .font(.caption)
                    .foregroundStyle(.secondary)
                    .textSelection(.enabled)
                    .lineLimit(2)
                    .truncationMode(.middle)
                    .frame(maxWidth: .infinity, alignment: .leading)
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    @ViewBuilder
    private func degradedBody(
        message: FailureMessage, category: PipelineFailureCategory
    ) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            let resolved = message.resolved(i18n)
            if !resolved.isEmpty {
                Text(resolved)
                    .font(.callout)
                    .textSelection(.enabled)
                    .frame(maxWidth: .infinity, alignment: .leading)
            } else {
                Text(i18n.t("desktop.pipeline.diagnostic.noStructuredCause"))
                    .font(.caption)
                    .foregroundStyle(.secondary)
                    .frame(maxWidth: .infinity, alignment: .leading)
            }
            // A key at its own spend limit is out of credit to the run, but the
            // label says which wall: adding credit would not lift it.
            Text(i18n.t("desktop.pipeline.diagnostic.categoryLine",
                        ["category": i18n.t(message.isKeySpendLimit
                                            ? "desktop.pipeline.diagnostic.header.failedKeySpendLimitGeneric"
                                            : category.labelKey)]))
                .font(.caption)
                .foregroundStyle(.secondary)
                .frame(maxWidth: .infinity, alignment: .leading)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    /// Reveal the per-project CLI log via LaunchServices (Console.app for most),
    /// then dismiss the popover. Apple-brokered handoff — works under App Sandbox.
    private func showLog() {
        NSWorkspace.shared.open(PipelineRunner.logFileURL(for: project))
        dismiss()
    }

    @ViewBuilder
    private func bucketsBody(summary: PipelineSummary) -> some View {
        VStack(alignment: .leading, spacing: 10) {
            let buckets = summary.allBuckets.filter { !$0.outcome.failed.isEmpty }
            ForEach(Array(buckets.enumerated()), id: \.offset) { _, bucket in
                bucketGrid(name: bucket.name, outcome: bucket.outcome)
            }
            if !summary.leftOutBySession.isEmpty {
                leftOutGrid(summary.leftOutBySession)
            }
            if let warnings = summary.warnings, !warnings.isEmpty {
                WarningRows(warnings: warnings, i18n: i18n)
            }
            if let leftAlone = summary.ingest?.leftAlone, leftAlone > 0 {
                leftAloneFooter(count: leftAlone)
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    /// The docs page that lists what Bristlenose reads. The docs root until the
    /// website has a page of its own for it: a link to a page that 404s is worse
    /// than one that lands on the index.
    static let supportedFormatsURL = URL(string: "https://bristlenose.app/docs/supported-files.html")!

    /// "Other files left alone: 28 · Supported formats": the only trace of files in a
    /// format we never offered. Shown inside a popover that is already open for a real
    /// failure; a clean run has no popover and so no footer (owner, 6 Nov 2026).
    @ViewBuilder
    private func leftAloneFooter(count: Int) -> some View {
        VStack(alignment: .leading, spacing: 4) {
            Divider()
            HStack(spacing: 4) {
                Text(i18n.t("desktop.pipeline.diagnostic.leftAlone", ["count": String(count)]))
                    .foregroundStyle(.secondary)
                Text("·").foregroundStyle(.tertiary)
                Link(i18n.t("desktop.pipeline.diagnostic.supportedFormats"),
                     destination: Self.supportedFormatsURL)
            }
            .font(.caption)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    /// The quotes a run left out, one row per session: see `LeftOutRows`.
    @ViewBuilder
    private func leftOutGrid(_ rows: [(sessionID: String, count: Int)]) -> some View {
        LeftOutRows(rows: rows, i18n: i18n)
    }

    /// "1 quote left out" / "3 quotes left out", through the locale's own plural forms.
    static func leftOutText(count: Int, i18n: I18n) -> String {
        i18n.plural("desktop.pipeline.diagnostic.quotesLeftOut", count: count)
    }

    @ViewBuilder
    private func bucketGrid(
        name: PipelineSummary.BucketName, outcome: StageOutcome
    ) -> some View {
        let realFailures = outcome.failed.filter { !$0.isOverflowPlaceholder }
        let overflow = outcome.failed.first(where: { $0.isOverflowPlaceholder })

        VStack(alignment: .leading, spacing: 4) {
            HStack(spacing: 6) {
                Text(name.label)
                    .font(.callout.weight(.semibold))
                Text("(\(outcome.succeeded)/\(outcome.attempted))")
                    .font(.caption)
                    .foregroundStyle(.secondary)
            }
            if realFailures.count > 2 {
                Text(Self.bucketCountLabel(realFailures, i18n: i18n))
                    .font(.caption)
                    .foregroundStyle(.secondary)
            }
            Grid(alignment: .topLeading, horizontalSpacing: 6, verticalSpacing: 4) {
                ForEach(Array(realFailures.enumerated()), id: \.0) { _, failure in
                    GridRow {
                        Image(systemName: Self.kind(for: failure).symbolName)
                            .foregroundStyle(Self.kind(for: failure).tint)
                            .font(.footnote)
                        // The FILE first, then the session. `source_file` was
                        // added Jul 2026 precisely because a failure before a
                        // session exists — an unreadable or declined recording
                        // fails at ingest — never gets a session id, and this
                        // pane was named in its docstring as one of the three
                        // consumers that needed it. It then rendered
                        // `sessionId` alone, so on the first real run three
                        // refusals appeared as blank-labelled rows all saying
                        // "Not a format Bristlenose reads." A count with extra
                        // steps, which is the exact outcome the feature exists
                        // to prevent (19 Aug 2026).
                        Text(failure.sourceFile ?? failure.sessionId ?? "")
                            .font(.system(.footnote, design: .monospaced))
                            .foregroundStyle(.secondary)
                            .lineLimit(1)
                            .truncationMode(.middle)
                        Text(Self.localisedReason(for: failure.cause, i18n: i18n))
                            .font(.footnote)
                            .textSelection(.enabled)
                            .frame(maxWidth: .infinity, alignment: .leading)
                    }
                }
                if let overflow, let overflowMessage = overflow.cause.message,
                   !overflowMessage.isEmpty {
                    GridRow {
                        Image(systemName: MessageKind.warning.symbolName)
                            .foregroundStyle(MessageKind.warning.tint)
                            .font(.footnote)
                        Text("")
                        Text(Self.localisedOverflowText(
                            message: overflowMessage, i18n: i18n
                        ))
                        .font(.footnote.italic())
                        .foregroundStyle(.secondary)
                        .textSelection(.enabled)
                        .frame(maxWidth: .infinity, alignment: .leading)
                    }
                }
            }
        }
    }

    /// Writes the plaintext diagnostic to the pasteboard. Silent copy — the
    /// native Mac pattern (Finder, Safari Copy URL). Dispatches on `state`.
    private func copyDiagnosticForCurrentState() {
        let text: String
        if let autocodeFailure {
            let pb = NSPasteboard.general
            pb.clearContents()
            pb.setString(Self.formatAutoCodePlaintext(autocodeFailure, projectName: project.name),
                         forType: .string)
            return
        }
        if let startupRefusal {
            let pb = NSPasteboard.general
            pb.clearContents()
            pb.setString("Study: \(project.name)\n" + startupRefusal.diagnosticDetails, forType: .string)
            return
        }
        if let reportCrash {
            text = Self.formatReportCrashPlaintext(
                crash: reportCrash, projectName: project.name, projectPath: project.path
            )
            let pb = NSPasteboard.general
            pb.clearContents()
            pb.setString(text, forType: .string)
            return
        }
        switch state {
        case .completedPartial(let summary):
            text = Self.formatDiagnosticPlaintext(
                summary: summary, projectName: project.name,
                projectPath: project.path, abandoned: false
            )
        case .failedWithDiagnostic(let summary):
            text = Self.formatDiagnosticPlaintext(
                summary: summary, projectName: project.name,
                projectPath: project.path, abandoned: true
            )
        case .failed(let message, let category):
            let tail = (liveData.outputLines[project.id] ?? []).suffix(20)
            // `.english`, not the resolved text: the paste is a forensic
            // payload bound for a log or a bug report, which stay English by
            // decision (`docs/design-i18n.md` §"Which surfaces are targets").
            text = Self.formatDiagnosticPlaintextDegraded(
                cause: message.english, category: category, projectName: project.name,
                projectPath: project.path, stdoutTail: Array(tail)
            )
        case .unreachable(let reason):
            // Localised strings resolved by the caller, so the formatter stays
            // pure and testable and the paste reads in the language the user
            // was actually shown.
            text = Self.formatUnreachablePlaintext(
                kind: reason.kind,
                headline: i18n.t(reason.localeKey),
                explanation: i18n.t(reason.explanationKey),
                projectName: project.name, projectPath: project.path
            )
        case .scanning, .idle, .queued, .running, .ready, .partial, .stopped:
            return
        }
        let pb = NSPasteboard.general
        pb.clearContents()
        pb.setString(text, forType: .string)
    }

    /// Plaintext for a report crash — `formatDiagnosticPlaintext`'s shape
    /// (version line, project, outcome), then where it happened, what the
    /// engine said, and the frames the SPA sent, indented as a stack reads.
    /// English-only by design, like its siblings: the paste goes into a bug
    /// report. The project path is redacted the same way; a frame's URL names
    /// the bundle, never the study.
    static func formatReportCrashPlaintext(
        crash: ReportCrash, projectName: String, projectPath: String
    ) -> String {
        var lines: [String] = []
        let appVersion = Bundle.main.infoDictionary?["CFBundleShortVersionString"] as? String ?? "?"
        let build = Bundle.main.infoDictionary?["CFBundleVersion"] as? String ?? "?"
        let os = ProcessInfo.processInfo.operatingSystemVersionString
        lines.append("Bristlenose \(appVersion) (\(build)) on \(os)")
        lines.append("Project: \(projectName)")
        lines.append("Outcome: \(MessageKind.warning.glyph) Report couldn't be shown")
        lines.append("Where: \(crash.route)")
        lines.append("Error: \(crash.message)")
        for frame in crash.frames {
            lines.append("    \(frame)")
        }
        var text = lines.joined(separator: "\n")
        if !projectPath.isEmpty {
            text = text.replacingOccurrences(of: projectPath, with: "<project>")
        }
        return text
    }

    /// Plaintext for an `.unreachable` diagnostic — the Unicode `MessageKind`
    /// glyph, so a pasted diagnostic renders like a CLI line (the house rule for
    /// this family). Pure: every localised string arrives as a parameter.
    static func formatUnreachablePlaintext(
        kind: MessageKind, headline: String, explanation: String,
        projectName: String, projectPath: String
    ) -> String {
        var lines = ["Bristlenose — \(projectName)"]
        if !projectPath.isEmpty { lines.append(projectPath) }
        lines.append("")
        lines.append("\(kind.glyph) \(headline)")
        lines.append(explanation)
        return lines.joined(separator: "\n")
    }

    #if DEBUG
    private var isAllGlyphsSwatchMode: Bool {
        ProcessInfo.processInfo.environment[DiagnosticFixture.envVar] == "showcase_all_glyphs"
    }

    @ViewBuilder
    private var allGlyphsSwatch: some View {
        Grid(alignment: .leading, horizontalSpacing: 12, verticalSpacing: 6) {
            ForEach(MessageKind.allCases, id: \.rawValue) { kind in
                GridRow {
                    Image(systemName: kind.symbolName).foregroundStyle(kind.tint).font(.footnote)
                    Text(kind.rawValue).font(.footnote.weight(.medium))
                    Text(kind.glyph)
                        .font(.system(.footnote, design: .monospaced))
                        .foregroundStyle(.secondary)
                    Text(kind.symbolName)
                        .font(.system(.caption2, design: .monospaced))
                        .foregroundStyle(.tertiary)
                }
            }
        }
    }

    private var isAllStatesContextMode: Bool {
        ProcessInfo.processInfo.environment[DiagnosticFixture.envVar] == "showcase_all_states"
    }

    private struct DemoRow: Identifiable {
        let id: String
        let kind: MessageKind
        let sid: String
        let message: String
    }

    private var demoRows: [DemoRow] {
        [
            DemoRow(id: "1", kind: .success, sid: "s1", message: "OK"),
            DemoRow(id: "2", kind: .info, sid: "s2", message: "Cache hit on transcript hash"),
            DemoRow(id: "3", kind: .skipped, sid: "s3", message: "Already analysed; skipped this run"),
            DemoRow(id: "4", kind: .warning, sid: "s4",
                    message: "Audio quality below recommended threshold (16 kHz mono)"),
            DemoRow(id: "5", kind: .error, sid: "s5",
                    message: "Whisper transcription timed out after 600s"),
            DemoRow(id: "6", kind: .error, sid: "s6",
                    message: "Anthropic API returned 401: 'invalid_request_error: Your authentication credentials are invalid.' — verify your API key in Settings > LLM"),
            DemoRow(id: "7", kind: .warning, sid: "s7",
                    message: "Topic segmentation produced 0 topics — transcript likely too short or no clear topic boundaries detected"),
            DemoRow(id: "8", kind: .info, sid: "s8",
                    message: "Skipped re-transcription because the source file hash matches the cached transcript at .bristlenose/transcripts/s8.json — delete the cache to force re-run, or pass --rerun-stage transcribe"),
            DemoRow(id: "9", kind: .skipped, sid: "s9",
                    message: "No quotes extracted. The transcript was 8 minutes long but contained mostly back-channel cues (mmhm, yeah, right) without substantive content for quote mining."),
            DemoRow(id: "10", kind: .success, sid: "s100", message: "Transcribed in 23s"),
        ]
    }

    @ViewBuilder
    private var allStatesContext: some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack(spacing: 6) {
                Text("Design-review sample").font(.callout.weight(.semibold))
                Text("(\(demoRows.count) states, real fonts)")
                    .font(.caption).foregroundStyle(.secondary)
            }
            Text("Every MessageKind rendered with the production popover's fonts and Grid layout. Production only shows .error and .warning rows; the others appear here for design assessment.")
                .font(.caption).foregroundStyle(.secondary)
            Grid(alignment: .topLeading, horizontalSpacing: 6, verticalSpacing: 4) {
                ForEach(demoRows) { row in
                    GridRow {
                        Image(systemName: row.kind.symbolName)
                            .foregroundStyle(row.kind.tint).font(.footnote)
                        Text(row.sid)
                            .font(.system(.footnote, design: .monospaced))
                            .foregroundStyle(.secondary)
                        Text(row.message)
                            .font(.footnote)
                            .textSelection(.enabled)
                            .frame(maxWidth: .infinity, alignment: .leading)
                    }
                }
            }
        }
    }
    #endif

    // MARK: - Static formatters (canonical home; unit-tested directly)

    /// The weight one row reads at.
    ///
    /// A declined format and a damaged upload are **warnings**, not errors:
    /// the run succeeded, the other files are in the report, and the
    /// consequence — a participant missing from the findings — is the same for
    /// both. Rendering them in error red beside a run that produced 42 sessions
    /// says the run died. Decided in `docs/design-analysis-lifecycle.md` §5.1
    /// (outcome 2, "refused by name, with a reason", is a **pass**) and then
    /// not implemented: every row was hardcoded `.error` until 19 Aug 2026.
    static func kind(for failure: SessionFailure) -> MessageKind {
        failure.cause.category == .unusableInput ? .warning : .error
    }

    /// "7 files not analysed" / "3 failures" — the noun follows the weight.
    ///
    /// A bucket of refusals is not a bucket of failures, and calling it one
    /// contradicts the row glyphs directly above it. Mixed buckets keep the
    /// stronger word, since one real failure outranks any number of refusals.
    static func bucketCountLabel(_ failures: [SessionFailure], i18n: I18n) -> String {
        i18n.plural(bucketCountKey(failures), count: failures.count)
    }

    /// Which of the two nouns this bucket earns — separated from the lookup so
    /// the *decision* is testable without a configured `I18n`.
    ///
    /// Asserting on the rendered string looked fine and tested nothing: an
    /// unconfigured `I18n` returns the raw key, and "does it contain the word
    /// failure" then answers about the key name rather than the translation.
    /// Both of this pane's first two tests passed for that reason.
    static func bucketCountKey(_ failures: [SessionFailure]) -> String {
        let allRefusals = !failures.isEmpty && failures.allSatisfy {
            $0.cause.category == .unusableInput
        }
        return allRefusals
            ? "desktop.chrome.notAnalysedCount"
            : "desktop.chrome.failureCount"
    }

    /// Extract the truncation count from the Python-emitted overflow message and
    /// render it via the active locale's CLDR plural form (Czech needs all of
    /// one/few/many/other). Falls back to the wire string when the regex misses.
    /// The reason column, translated — or the English on the wire if it can't be.
    ///
    /// Reads `cause.reason`, not `cause.message`: the message is English by
    /// design (forensic record, see `Cause.reason`), so rendering it raw is what
    /// put "Not a format Bristlenose reads." in front of every German, Japanese
    /// and Catalan researcher while the header above it read correctly.
    ///
    /// Falls back rather than failing, twice over, because both cases are real:
    /// an event written by a sidecar older than Aug 2026 carries no `reason` at
    /// all, and `I18n.t` returns the key itself when a locale is missing one.
    /// Neither should blank the column — the English sentence is worse than a
    /// translation and far better than nothing.
    ///
    /// **View only.** `formatDiagnosticPlaintext` deliberately keeps the raw
    /// English: a diagnostic pasted into a bug report should read the same
    /// whatever language the reporter's UI happens to be in.
    static func localisedReason(for cause: Cause, i18n: I18n) -> String {
        let english = cause.message ?? cause.category.rawValue
        guard let key = reasonKey(for: cause) else { return english }
        let translated = i18n.t(key)
        return translated == key ? english : translated
    }

    /// Which locale key this cause's reason maps to, or nil if it has none.
    ///
    /// Split out from the lookup for the same reason `bucketCountKey` is split
    /// from `bucketCountLabel`, and that split is written up two suites down: an
    /// unconfigured `I18n` returns the raw key, so asserting on the *rendered*
    /// string quietly becomes a question about the key name. The decision is
    /// testable here without a configured `I18n`; the translation round-trip is
    /// tested separately against the real locale files.
    static func reasonKey(for cause: Cause) -> String? {
        // A recording not downloaded in time is not a refusal and carries no
        // `reason`; its category is the key (`docs/design-cloud-files.md`).
        if cause.category == .cloudFetch { return "desktop.pipeline.diagnostic.reason.cloud_fetch" }
        guard let reason = cause.reason, !reason.isEmpty else { return nil }
        return "desktop.pipeline.diagnostic.reason.\(reason)"
    }

    static func localisedOverflowText(message: String, i18n: I18n) -> String {
        guard let count = parseOverflowCount(from: message) else {
            return message
        }
        return i18n.plural("desktop.pipeline.diagnostic.overflow", count: count)
    }

    /// Parse `N` out of `"... and N more failures truncated"`. Returns nil for
    /// any wire shape that doesn't match — caller falls back to the raw string.
    static func parseOverflowCount(from message: String) -> Int? {
        let pattern = #"and\s+(\d+)\s+more"#
        guard let regex = try? NSRegularExpression(pattern: pattern),
              let match = regex.firstMatch(
                in: message,
                range: NSRange(message.startIndex..., in: message)),
              match.numberOfRanges >= 2,
              let range = Range(match.range(at: 1), in: message),
              let count = Int(message[range])
        else { return nil }
        return count
    }

    /// Xcode "Copy Issue" pattern — plaintext, copy-pasteable. **English-only by
    /// design** (triager-greppable across reports); do NOT route through `i18n.t`.
    static func formatDiagnosticPlaintext(
        summary: PipelineSummary,
        projectName: String,
        projectPath: String,
        abandoned: Bool
    ) -> String {
        var lines: [String] = []
        let appVersion = Bundle.main.infoDictionary?["CFBundleShortVersionString"] as? String ?? "?"
        let build = Bundle.main.infoDictionary?["CFBundleVersion"] as? String ?? "?"
        let os = ProcessInfo.processInfo.operatingSystemVersionString
        lines.append("Bristlenose \(appVersion) (\(build)) on \(os)")
        lines.append("Project: \(projectName)")
        let onlyLeftOut = !abandoned && summary.totalFailureCount == 0
            && (summary.leftOutCount > 0 || summary.warningCount > 0)
        lines.append("Outcome: \(abandoned ? "Run failed" : onlyLeftOut ? "Done with warnings" : "Partial completion")")
        // Raw snake_case enum value is the triager-greppable form; do NOT humanise. A run
        // that only left quotes out failed at nothing, so it names no category.
        if !onlyLeftOut {
            lines.append("Dominant category: \(summary.dominantCategory().rawValue)")
        }
        lines.append("")
        for (name, outcome) in summary.allBuckets where !outcome.failed.isEmpty {
            // `durationMs` is nil when the stage didn't run (all cache hits, or
            // skipped) — say nothing rather than claim "0m 0s", which would read
            // as "ran instantly".
            let timing: String
            if let ms = outcome.durationMs {
                let durationSec = max(0, ms / 1000)
                timing = ", \(durationSec / 60)m \(durationSec % 60)s"
            } else {
                timing = ""
            }
            lines.append(
                "Stage: \(name.rawValue)  "
                + "(\(outcome.succeeded)/\(outcome.attempted) succeeded\(timing))"
            )
            for failure in outcome.failed {
                if failure.isOverflowPlaceholder {
                    lines.append("  \(MessageKind.warning.glyph) \(failure.cause.message ?? "")")
                } else {
                    // Same fix as the on-screen rows: the file first, then the
                    // session. Without it every ingest refusal pasted into a bug
                    // report reads "— unusable_input Not a format Bristlenose
                    // reads", three times, naming nothing.
                    //
                    // `source_file` is a **basename** by construction — its
                    // Python docstring forbids a full path for exactly this
                    // reason, "a diagnostic the user can copy out". A basename
                    // can still name a participant, and it is already on screen
                    // in this pane; copying is the researcher's own act.
                    let who = failure.sourceFile ?? failure.sessionId ?? "—"
                    let category = failure.cause.category.rawValue
                    let message = failure.cause.message ?? ""
                    lines.append("  \(Self.kind(for: failure).glyph) \(who)  \(category)  \(message)")
                }
            }
            lines.append("")
        }
        if let leftAlone = summary.ingest?.leftAlone, leftAlone > 0 {
            // Formats we never read, and Zoom's per-person audio tracks
            // beside a meeting's own recording (16 Nov 2026).
            lines.append("Left alone (files Bristlenose does not use): \(leftAlone)")
            lines.append("")
        }
        if !summary.leftOutBySession.isEmpty {
            // English, like the rest of the paste: ids and counts only.
            lines.append("Quotes left out (not failures; the session is in the report):")
            for row in summary.leftOutBySession {
                lines.append("  \(MessageKind.warning.glyph) \(row.sessionID)  \(row.count)")
            }
            lines.append("")
        }
        if let warnings = summary.warnings, !warnings.isEmpty {
            // English, like the rest of the paste: the wire names, so a triager can grep them.
            lines.append("Warnings (not failures; the report was written):")
            for w in warnings {
                let line = w.line.map { "  line \($0)" } ?? ""
                lines.append("  \(MessageKind.warning.glyph) \(w.kind)  \(w.reason)\(line)")
            }
            lines.append("")
        }
        return lines
            .joined(separator: "\n")
            .replacingOccurrences(of: projectPath, with: "<project>")
    }

    /// Degraded-fidelity variant for the `.failed` case (no `PipelineSummary`).
    /// Appends a stdout tail when populated. Same English-only triager shape.
    static func formatDiagnosticPlaintextDegraded(
        cause: String,
        category: PipelineFailureCategory,
        projectName: String,
        projectPath: String,
        stdoutTail: [String]
    ) -> String {
        var lines: [String] = []
        let appVersion = Bundle.main.infoDictionary?["CFBundleShortVersionString"] as? String ?? "?"
        let build = Bundle.main.infoDictionary?["CFBundleVersion"] as? String ?? "?"
        let os = ProcessInfo.processInfo.operatingSystemVersionString
        lines.append("Bristlenose \(appVersion) (\(build)) on \(os)")
        lines.append("Project: \(projectName)")
        lines.append("Outcome: Run failed (no terminus event)")
        lines.append("Category: \(category.rawValue)")
        if !cause.isEmpty {
            lines.append("Cause: \(cause)")
        }
        if !stdoutTail.isEmpty {
            lines.append("")
            lines.append("Last output:")
            lines.append(stdoutTail.joined(separator: "\n"))
        }
        return lines
            .joined(separator: "\n")
            .replacingOccurrences(of: projectPath, with: "<project>")
    }
}

/// The rows under a done-with-warnings run's popover headline: the shipped warning glyph, the
/// session id as the failure rows show it, and the count. Not a failure bucket (the session is
/// in the report), so no `(n/m)` and no reason column. Its own view so a test can render it.
struct LeftOutRows: View {
    let rows: [(sessionID: String, count: Int)]
    let i18n: I18n

    var body: some View {
        Grid(alignment: .topLeading, horizontalSpacing: 6, verticalSpacing: 4) {
            ForEach(Array(rows.enumerated()), id: \.0) { _, row in
                GridRow {
                    Image(systemName: MessageKind.warning.symbolName)
                        .foregroundStyle(MessageKind.warning.tint)
                        .font(.footnote)
                    Text(row.sessionID)
                        .font(.system(.footnote, design: .monospaced))
                        .foregroundStyle(.secondary)
                    Text(ProjectDiagnosticPopover.leftOutText(count: row.count, i18n: i18n))
                        .font(.footnote)
                        .textSelection(.enabled)
                        .frame(maxWidth: .infinity, alignment: .leading)
                }
            }
        }
    }
}

/// The rows for what a finished run is missing that the researcher would expect: the shipped
/// warning glyph, what is missing (a lens, a file: domain names, not translated, as the stage
/// and file names beside them are) and why, in plain words. Every row says why: a bare "not
/// built" fails the pattern in `docs/design-pipeline-diagnostic-popover.md`. Its own view so a
/// test can render it.
struct WarningRows: View {
    let warnings: [RunWarning]
    let i18n: I18n

    var body: some View {
        Grid(alignment: .topLeading, horizontalSpacing: 6, verticalSpacing: 4) {
            ForEach(Array(warnings.enumerated()), id: \.0) { _, w in
                GridRow {
                    Image(systemName: MessageKind.warning.symbolName)
                        .foregroundStyle(MessageKind.warning.tint)
                        .font(.footnote)
                    Text(Self.name(of: w, i18n: i18n))
                        .font(.system(.footnote, design: .monospaced))
                        .foregroundStyle(.secondary)
                    Text(Self.message(for: w, i18n: i18n))
                        .font(.footnote)
                        .textSelection(.enabled)
                        .frame(maxWidth: .infinity, alignment: .leading)
                }
            }
        }
    }

    /// What is missing, as a name the researcher knows: the Discussion tab as the sidebar names
    /// it (localised; nobody calls it a "lens"), or the file's own name.
    static func name(of w: RunWarning, i18n: I18n) -> String {
        switch w.kind {
        case RunWarning.peopleFile: return "people.yaml"
        default: return i18n.t("common.nav.discussion")
        }
    }

    /// Why, in the researcher's words. A reason this build does not know reads as the shipped
    /// "Detailed cause not captured." rather than a raw wire value.
    static func message(for w: RunWarning, i18n: I18n) -> String {
        let unknown = i18n.t("desktop.pipeline.diagnostic.noStructuredCause")
        switch w.kind {
        case RunWarning.peopleFile:
            guard w.reason == "unreadable" else { return unknown }
            if let line = w.line {
                return i18n.t("desktop.pipeline.diagnostic.warningPeopleUnreadable",
                              ["line": String(line)])
            }
            return i18n.t("desktop.pipeline.diagnostic.warningPeopleUnreadableNoLine")
        default:
            if w.reason == "no_clear_moderator" {
                return i18n.t("desktop.pipeline.diagnostic.warningNoClearModerator")
            }
            // A failure category: the short label the failure rows already use
            // ("Rate limited"), from `desktop.pipeline.category.<camelCase>`.
            let parts = w.reason.split(separator: "_").map(String.init)
            guard let first = parts.first, w.reason != "unknown" else { return unknown }
            let leaf = first + parts.dropFirst().map { $0.prefix(1).uppercased() + $0.dropFirst() }.joined()
            let key = "desktop.pipeline.category.\(leaf)"
            let label = i18n.t(key)
            return label == key ? unknown : label
        }
    }
}
