import Foundation
import Testing
@testable import Bristlenose

/// A file refused as unusable input is offered for **Analyse** again once it has
/// changed, and only then (22 Dec 2026, found by own use).
///
/// A vox-pop clip analysed while it was still syncing from a phone was refused
/// as incomplete. Once the sync finished the file was whole, but the study read
/// "partly analysed" for ever: the `.completedPartial` arm assumed every run
/// refuses a refusal again, so Analyse (and the scripting `analyse` command,
/// error 1004) offered nothing, and the only route was Re-analyse…, which
/// starts from scratch and discards the researcher's work. The unchanged case
/// keeps decision 1b (23 Oct 2026): a refusal of the same file is not offered.
@Suite struct ChangedRefusalTests {

    private func refused(_ file: String, _ reason: String = "incomplete") -> PipelineSummary {
        var s = PipelineSummary()
        s.ingest = StageOutcome(
            attempted: 1, succeeded: 0, durationMs: 10,
            failed: [SessionFailure(sessionId: "s1", sourceFile: file, cause: Cause(
                category: .unusableInput, code: nil,
                message: "The file is incomplete — the transfer stopped early.",
                reason: reason, provider: nil, stage: "s02_extract_audio",
                sessionId: "s1", exitCode: nil, signal: nil, signalName: nil))])
        return s
    }

    /// The study after the run: its one session in the database, nothing new.
    private func analysed(changed: Set<String> = []) -> UnanalysedState {
        UnanalysedState(newFiles: [], missingFiles: [], sessionCount: 1,
                        totalDurationSeconds: nil, ingestableFileCount: 1,
                        changedSinceLastRun: changed)
    }

    private func offered(_ state: PipelineState, _ data: UnanalysedState) -> Bool {
        SidebarOutlineController.analyseIsOffered(
            hasPath: true, isAvailable: true, state: state, data: data)
    }

    // MARK: - The gate

    @Test func aRefusedFileThatChangedIsOfferedForAnalyse() {
        #expect(offered(.completedPartial(summary: refused("vox 3.mov")),
                        analysed(changed: ["vox 3.mov"])))
    }

    @Test func aRefusedFileThatDidNotChangeIsStillNotOffered() {
        #expect(!offered(.completedPartial(summary: refused("vox 3.mov")), analysed()))
        // Another file changing is no reason to retry this one.
        #expect(!offered(.completedPartial(summary: refused("vox 3.mov")),
                         analysed(changed: ["vox 1.mov"])))
    }

    /// The other gates still hold for a changed refusal.
    @Test func aChangedRefusalStillNeedsAFreePipelineAndItsFolder() {
        let summary = refused("vox 3.mov")
        let data = analysed(changed: ["vox 3.mov"])
        #expect(!SidebarOutlineController.analyseIsOffered(
            hasPath: true, isAvailable: false, state: .completedPartial(summary: summary), data: data))
        #expect(!offered(.running, data))
    }

    /// Only a refusal is retried for changing: a file analysed cleanly keeps the
    /// files it was analysed from (decision #129), so `.ready` is unchanged.
    @Test func aChangedFileInAFinishedAnalysisIsUnchanged() {
        #expect(!offered(.ready(Date()), analysed(changed: ["vox 3.mov"])))
    }

    // MARK: - What the watcher counts as changed

    private func folder() throws -> URL {
        let root = FileManager.default.temporaryDirectory
            .appendingPathComponent("bn-changed-refusal-\(UUID().uuidString)", isDirectory: true)
        try FileManager.default.createDirectory(at: root, withIntermediateDirectories: true)
        return root
    }

    /// A moment strictly after every change made so far, and before any made next.
    private func now() async throws -> Date {
        try await Task.sleep(for: .milliseconds(20))
        let date = Date()
        try await Task.sleep(for: .milliseconds(20))
        return date
    }

    @Test func aClipCompletedInPlaceAfterTheRunStartedIsChanged() async throws {
        let root = try folder()
        defer { try? FileManager.default.removeItem(at: root) }
        let clip = root.appendingPathComponent("vox 3.mov")
        let whole = Data((0..<3000).map { UInt8($0 % 251) })
        try whole.prefix(1000).write(to: clip)       // the first third, mid-sync
        let untouched = root.appendingPathComponent("vox 1.mov")
        try whole.write(to: untouched)

        let runStarted = try await now()
        #expect(ProjectFolderWatcher.changed([clip, untouched], since: runStarted).isEmpty,
                "nothing has changed since the run started")

        // The whole clip copied over it, keeping the source's old modification
        // date, as a Finder copy and a Photos export do.
        let old = Date(timeIntervalSinceNow: -86_400)
        try whole.write(to: clip)
        try FileManager.default.setAttributes([.modificationDate: old], ofItemAtPath: clip.path)

        #expect(ProjectFolderWatcher.changed([clip, untouched], since: runStarted) == ["vox 3.mov"])
    }

    /// The comparison is with the newest run in the events log, so a retry that
    /// refuses the file again settles it: the next start is after the change.
    @Test func theComparisonIsWithTheNewestRunsStart() async throws {
        let root = try folder()
        defer { try? FileManager.default.removeItem(at: root) }
        let clip = root.appendingPathComponent("vox 3.mov")
        let dot = GetInfoFiles.bristlenoseDir(projectRoot: root)
        try FileManager.default.createDirectory(at: dot, withIntermediateDirectories: true)
        let events = dot.appendingPathComponent(EventLogReader.filename)

        #expect(ProjectFolderWatcher.changedSinceLastRun([clip], projectRoot: root).isEmpty,
                "no events log: no run to compare with")

        let first = try await now()
        try Data("whole".utf8).write(to: clip)
        let retry = try await now()

        func completed(startedAt: Date, run: String) -> String {
            let iso = ISO8601DateFormatter()
            iso.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
            return #"{"event":"run_completed","kind":"run","run_id":"\#(run)","#
                + #""started_at":"\#(iso.string(from: startedAt))","outcome":"completed"}"#
        }
        try (completed(startedAt: first, run: "r1") + "\n").write(to: events, atomically: true, encoding: .utf8)
        #expect(ProjectFolderWatcher.changedSinceLastRun([clip], projectRoot: root) == ["vox 3.mov"])

        let log = completed(startedAt: first, run: "r1") + "\n" + completed(startedAt: retry, run: "r2") + "\n"
        try log.write(to: events, atomically: true, encoding: .utf8)
        #expect(ProjectFolderWatcher.changedSinceLastRun([clip], projectRoot: root).isEmpty,
                "the retry started after the change")
    }
}
