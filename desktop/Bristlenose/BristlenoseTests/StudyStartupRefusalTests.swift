import Combine
import Foundation
import Testing
@testable import Bristlenose

@MainActor
@Suite("Study startup refusal facts")
struct StudyStartupRefusalTests {
    @Test("Missing or malformed structured output cannot supply display facts")
    func malformedOutput() {
        #expect(StudyStartupRefusal.fromLine("ordinary engine output") == nil)
        #expect(StudyStartupRefusal.fromLine(StudyStartupRefusal.prefix + "{") == nil)
        #expect(StudyStartupRefusal.fromLine(StudyStartupRefusal.prefix + #"{"reason":"unknown-new-reason"}"#) == nil)
        #expect(StudyStartupRefusal.unverified.reason == .unverified)
    }

    @Test("A valid refusal carries optional friendly name and source time")
    func metadata() throws {
        let line = StudyStartupRefusal.prefix
            + #"{"reason":"foreign_unfinished","machine_name":"Cassio’s Mac Studio","started_at":"2026-10-28T10:20:00Z"}"#
        let value = try #require(StudyStartupRefusal.fromLine(line))
        #expect(value.machineName == "Cassio’s Mac Studio")
        #expect(value.startedAt == "2026-10-28T10:20:00Z")
        #expect(value.failureMessage.startupRefusal == value)
        #expect(value.headline(using: I18n()) == "Started on another Mac")
        #expect(value.consequence(using: I18n()) == "This study cannot be viewed or edited here.")
    }

    @Test("Computer names are literal text with one emphasis range, not markdown")
    func literalName() {
        let value = StudyStartupRefusal(reason: .foreign, machineName: "Studio **Name**", startedAt: nil)
        let body = value.detail(using: I18n())
        #expect(String(body.characters) == "Analysis started on Studio **Name**.")
        #expect(body.runs.contains { $0.inlinePresentationIntent == .stronglyEmphasized })
    }

    @Test("Missing facts use honest fallback copy")
    func omittedFacts() {
        let value = StudyStartupRefusal(reason: .foreign, machineName: nil, startedAt: "invalid-time")
        #expect(String(value.detail(using: I18n()).characters) == "Analysis started on another Mac.")
        #expect(String(StudyStartupRefusal.unverified.detail(using: I18n()).characters)
            == "An unfinished analysis was found, but the Mac that started it could not be verified.")
    }
}

@MainActor
@Suite("Study startup refusal termination")
struct StudyStartupRefusalTerminationTests {
    @Test("Retained display facts do not confirm a new attempt before its refusal exit")
    func retryStillRequiresExit() {
        let manager = ServeManager(resolvedMode: .success(.external(port: 9998)))
        let old = StudyStartupRefusal(reason: .foreign, machineName: "Home Mac", startedAt: nil)
        manager.state = .failed(error: old.failureMessage)
        manager.stop()
        let process = Process()
        manager.instance.process = process
        manager.state = .starting
        manager.handleLine(StudyStartupRefusal.prefix
            + #"{"reason":"unverified_unfinished","machine_name":null,"started_at":null}"#,
            fromProcessID: ObjectIdentifier(process))
        #expect(manager.state == .starting)
        #expect(manager.startupRefusal == old)
        manager.handleTermination(processID: ObjectIdentifier(process), status: StudyStartupRefusal.exitCode)
        #expect(manager.startupRefusal == .unverified)
    }

    @Test("Switching studies keeps the original row's confirmed refusal until a new result")
    func refusalSurvivesSwitch() {
        let fleet = ServeFleet(makeManager: { ServeManager(resolvedMode: .success(.external(port: 9998))) })
        let first = UUID(), second = UUID()
        let manager = fleet.manager(for: first)
        let facts = StudyStartupRefusal(reason: .foreign, machineName: "Home Mac", startedAt: nil)
        manager.state = .failed(error: facts.failureMessage)
        manager.stop() // ContentView's outgoing-project cleanup.
        fleet.front(second)
        #expect(manager.state == .idle)
        #expect(fleet.startupRefusals[first] == facts)
        // The actual sidebar path must keep the fact that made the pane say
        // "Started on another Mac", rather than falling back to the generic
        // failed-run label merely because this study is no longer selected.
        let row = ProjectSubtitle.resolve(
            availability: .ready,
            pipelineState: .failed(.passthrough("sidecar stopped"), category: .unknown),
            isStopping: false,
            addingCount: nil,
            copy: nil,
            importBatch: nil,
            startupRefusal: fleet.startupRefusals[first],
            lastRunAt: nil,
            missingCount: 0,
            unanalysedCount: 0
        )
        #expect(row.glyphKind == .warning)
        #expect(row.glyphAction == .diagnostics)
        #expect(SidebarSubtitleText.text(for: row, availability: .ready,
                                         progress: nil, i18n: I18n())
            == "Started on another Mac")
        manager.state = .starting
        #expect(fleet.startupRefusals[first] == facts)
        manager.state = .running(port: 9998)
        #expect(fleet.startupRefusals[first] == nil)
    }

    @Test("An unrelated sidecar failure does not erase the most specific project cause")
    func unrelatedFailurePreservesRefusal() {
        let manager = ServeManager(resolvedMode: .success(.external(port: 9998)))
        let refusal = StudyStartupRefusal.unverified
        manager.state = .failed(error: refusal.failureMessage)
        manager.stop()
        manager.state = .failed(error: FailureMessage(english: "New startup failure"))
        #expect(manager.startupRefusal == refusal)
    }

    @Test("Retry admission callback runs once, only after the server is ready")
    func retryAdmission() {
        // External mode isolates callback wiring; Python admission itself is
        // covered by the real CLI/factory tests, not this no-subprocess seam.
        let manager = ServeManager(resolvedMode: .success(.external(port: 9998)))
        manager.state = .failed(error: StudyStartupRefusal.unverified.failureMessage)
        var admissions = 0
        manager.recheckStudyStartup(projectPath: "/tmp/bn-startup-retry", onAdmitted: { admissions += 1 })
        #expect(admissions == 1)
        manager.state = .running(port: 9998)
        #expect(admissions == 1)
    }

    @Test("A pending startup cannot be retried or treated as admitted")
    func pendingRetry() {
        let manager = ServeManager(resolvedMode: .success(.external(port: 9998)))
        manager.state = .starting
        var admissions = 0
        manager.recheckStudyStartup(projectPath: "/tmp/bn-startup-retry", onAdmitted: { admissions += 1 })
        #expect(manager.state == .starting)
        manager.state = .running(port: 9998)
        #expect(admissions == 0)
    }

    @Test("Refusal exit without a drained pipe still produces the unverified cause")
    func missingOutput() {
        let manager = ServeManager(resolvedMode: .success(.external(port: 9998)))
        let process = Process()
        manager.instance.process = process
        manager.instance.state = .starting
        manager.handleTermination(processID: ObjectIdentifier(process), status: StudyStartupRefusal.exitCode)
        #expect(manager.startupRefusal == .unverified)
    }

    @Test("Received facts enrich the refusal; a stale process cannot replace it")
    func factsAndIdentity() {
        let manager = ServeManager(resolvedMode: .success(.external(port: 9998)))
        let process = Process()
        let stale = Process()
        let facts = StudyStartupRefusal(reason: .foreign, machineName: "Studio", startedAt: nil)
        manager.instance.process = process
        manager.instance.state = .starting
        manager.instance.pendingStartupRefusal = facts
        manager.handleTermination(processID: ObjectIdentifier(stale), status: StudyStartupRefusal.exitCode)
        #expect(manager.state == .starting)
        manager.handleTermination(processID: ObjectIdentifier(process), status: StudyStartupRefusal.exitCode)
        #expect(manager.startupRefusal == facts)
    }

    @Test("Pipeline refusal covers an already-drawn document with its actual cause")
    func refusalCover() {
        let message = StudyStartupRefusal.unverified.failureMessage
        let cover = DetailPaneKind.runCover(pipelineState: .failed(message, category: .unknown), documentState: .spa)
        guard case .failed(let sentence, _, _, _) = cover else {
            Issue.record("Startup refusal was not shown over the old document")
            return
        }
        #expect(sentence.startupRefusal == .unverified)
    }
}

@Suite("Startup refusal process output framing")
struct StartupRefusalOutputTests {
    @Test("Every byte split preserves a Unicode computer name and complete record")
    func everySplit() throws {
        let line = StudyStartupRefusal.prefix
            + #"{"reason":"foreign_unfinished","machine_name":"Cassio’s Mac 工作室","started_at":null}"#
        let bytes = Data((line + "\n").utf8)
        for split in 0...bytes.count {
            var framer = ProcessOutputLines()
            let first = framer.append(Data(bytes.prefix(split)))
            let second = framer.append(Data(bytes.dropFirst(split)))
            #expect(first + second == [line])
            let value = try #require(StudyStartupRefusal.fromLine((first + second)[0]))
            #expect(value.machineName == "Cassio’s Mac 工作室")
            #expect(framer.finish() == nil)
        }
    }

    @Test("EOF flushes only the current process's remaining line")
    func endOfFile() {
        var first = ProcessOutputLines()
        var second = ProcessOutputLines()
        #expect(first.append(Data("one\ntw".utf8)) == ["one"])
        #expect(second.append(Data("other\n".utf8)) == ["other"])
        #expect(first.append(Data("o".utf8)).isEmpty)
        #expect(first.finish() == "two")
        #expect(first.finish() == nil)
        #expect(second.finish() == nil)
    }
}

@MainActor
@Suite("Non-writing startup Retry probe", .serialized)
struct StudyStartupProbeTests {
    @Test("Shared-server Retry never publishes a boot state or replaces the live process",
          arguments: [false, true])
    func preservesSharedServer(superseded: Bool) async {
        // Use the system's no-op executable rather than synthesising a script.
        // This test is about ServeManager's generation/identity boundary; the
        // probe's script/process result mapping is covered independently below.
        let executable = URL(fileURLWithPath: "/usr/bin/true")
        let manager = ServeManager(resolvedMode: .success(.devSidecar(path: executable)))
        let liveProcess = Process()
        manager.instance.process = liveProcess
        manager.instance.currentProjectPath = "/tmp/bn-shared-startup"
        manager.instance.state = .running(port: 9998)
        let generation = manager.instance.generation
        var transitions = 0
        let observation = manager.instance.$state.dropFirst().sink { _ in transitions += 1 }
        defer { observation.cancel() }
        var admitted = false
        manager.recheckStudyStartup(projectPath: "/tmp/bn-shared-startup") { admitted = true }
        // The probe must really have started, or the superseded case would pass
        // vacuously (admitted == false either way). This test is @MainActor and
        // has not suspended, so the flag is reliably set here.
        #expect(manager.startupProbeIsRunning)
        if superseded { manager.instance.generation += 1 }
        // The full suite runs many process-heavy tests in parallel. This is
        // scheduler allowance, not the product's probe deadline (30 seconds):
        // on a saturated runner an immediate `exit 0` has taken 6.6 seconds to
        // deliver its termination handler back to the main actor.
        let deadline = Date().addingTimeInterval(15)
        while Date() < deadline && manager.startupProbeIsRunning {
            try? await Task.sleep(for: .milliseconds(10))
        }
        #expect(!manager.startupProbeIsRunning)
        #expect(admitted == !superseded)
        #expect(transitions == 0) // Both windows retain the same .running branch/WebViews.
        #expect(manager.instance.process === liveProcess)
        #expect(manager.instance.generation == generation + (superseded ? 1 : 0))
    }

    @Test("Probe admission, refusal and unsupported modes do not touch a live server",
          arguments: [0, 75, 2])
    func probeExit(code: Int) async {
        let probe = StudyStartupProbe()
        let result = await withCheckedContinuation { continuation in
            probe.start(executable: URL(fileURLWithPath: "/bin/sh"),
                        arguments: ["-c", "exit \(code)"], environment: [:]) {
                continuation.resume(returning: $0)
            }
        }
        switch code {
        case 0: #expect(result == .admitted)
        case 75: #expect(result == .refused(.unverified))
        default: #expect(result == .unavailable)
        }
    }

    @Test("A stuck probe is killed and never treated as admission")
    func timeout() async {
        let probe = StudyStartupProbe()
        let result = await withCheckedContinuation { continuation in
            probe.start(executable: URL(fileURLWithPath: "/bin/sh"),
                        arguments: ["-c", "trap '' TERM; while :; do :; done"], environment: [:],
                        timeout: .milliseconds(50)) { continuation.resume(returning: $0) }
        }
        #expect(result == .unavailable)
    }
}

@MainActor
@Suite("Refused analysis preserves the study", .serialized)
struct StudyStartupRefusalPipelineTests {
    @Test("Refusal outranks old report and Stop; no study failure log is written",
          arguments: [false, true])
    func refusedAttempt(stopFirst: Bool) async throws {
        let rig = PipelineRunnerQueueTests.Rig()
        defer { rig.cleanUp() }
        let project = rig.project("Protected")
        rig.writeFinishedRun(in: project, tokens: nil)
        let before = try files(at: project.path)
        rig.runner.start(project: project)
        let launch = try #require(rig.launches.last)
        launch.lines.yield(StudyStartupRefusal.prefix
            + #"{"reason":"foreign_unfinished","machine_name":"Studio","started_at":null}"#)
        if stopFirst { rig.runner.cancel(project: project) }
        launch.exit(.exited(code: StudyStartupRefusal.exitCode))
        await PipelineRunnerQueueTests.until {
            if case .failed(let message, _) = rig.runner.state[project.id] { return message.startupRefusal != nil }
            return false
        }
        guard case .failed(let message, _) = rig.runner.state[project.id] else {
            Issue.record("Refusal was replaced by old ready/stopped state")
            return
        }
        #expect(message.startupRefusal?.machineName == "Studio")
        #expect(try files(at: project.path) == before)
    }

    private func files(at path: String) throws -> [String: Data] {
        let root = URL(fileURLWithPath: path)
        guard let entries = FileManager.default.enumerator(at: root, includingPropertiesForKeys: [.isRegularFileKey])
        else { return [:] }
        var result: [String: Data] = [:]
        for case let file as URL in entries {
            if try file.resourceValues(forKeys: [.isRegularFileKey]).isRegularFile == true {
                result[String(file.path.dropFirst(root.path.count))] = try Data(contentsOf: file)
            }
        }
        return result
    }
}

@Suite struct StudyStartupDisplayNameTests {
    @Test func bidiOverridesAndZeroWidthSpaceAreRefused() {
        for scalar: Unicode.Scalar in ["\u{202E}", "\u{200B}", "\u{2066}", "\u{07}", "\u{7F}"] {
            #expect(StudyStartupRefusal.isUnsafeDisplayScalar(scalar), "U+\(String(scalar.value, radix: 16)) should be refused")
        }
    }

    @Test func joinersAndOrdinaryCharactersAreKept() {
        for scalar: Unicode.Scalar in ["\u{200D}", "\u{200C}", "a", "é", "’", "👨"] {
            #expect(!StudyStartupRefusal.isUnsafeDisplayScalar(scalar))
        }
    }
}


/// A study a newer Bristlenose updated (plan step 6): Python sends the facts, the Mac
/// words them as approved in docs/mockups/newer-study-refusal.html (12 Dec 2026).
@MainActor
@Suite("Newer-study refusal words")
struct NewerStudyRefusalTests {
    private func parse(_ json: String) throws -> StudyStartupRefusal {
        try #require(StudyStartupRefusal.fromLine(StudyStartupRefusal.prefix + json))
    }

    @Test("A release on the Mac: the row says less than the popover, and says to update")
    func release() throws {
        let value = try parse(#"{"reason":"newer_study","writer_kind":"release","writer_version":"0.99.0","writer_build":"abc","writer_on_mac":true,"copy":null}"#)
        #expect(value.writer == .release)
        #expect(value.rowLabel(using: I18n()) == "Needs a newer Bristlenose")
        #expect(value.headline(using: I18n()) == "Opened by Bristlenose 0.99")
        #expect(String(value.detail(using: I18n()).characters)
            == "Bristlenose 0.99 last updated this project, and this version can’t open it.")
        #expect(value.consequence(using: I18n()) == "Update Bristlenose to open it.")
        #expect(value.copyName == nil)
    }

    @Test("The command line names its side; a beta says only that beta or later opens it")
    func otherSides() throws {
        let cli = try parse(#"{"reason":"newer_study","writer_kind":"release","writer_version":"0.99.0","writer_on_mac":false}"#)
        #expect(cli.headline(using: I18n()) == "Opened by Bristlenose 0.99 for the command line")
        let beta = try parse(#"{"reason":"newer_study","writer_kind":"beta","writer_version":"0.99.0","writer_on_mac":true}"#)
        #expect(beta.headline(using: I18n()) == "Opened by a beta of Bristlenose 0.99")
        #expect(beta.consequence(using: I18n()) == nil)
        let unknown = try parse(#"{"reason":"newer_study","writer_kind":"unknown"}"#)
        #expect(unknown.headline(using: I18n()) == "Opened by a newer Bristlenose")
        #expect(unknown.consequence(using: I18n()) == "Update Bristlenose to open it.")
    }

    @Test("A development build names its build and points at its copy, only a copy's name")
    func development() throws {
        let value = try parse(#"{"reason":"newer_study","writer_kind":"development","writer_version":"0.50.0","writer_build":"3f9c2a1","writer_on_mac":true,"copy":"pre-upgrade-from-029.sqlite"}"#)
        #expect(value.rowLabel(using: I18n()) == "Updated by a development build")
        #expect(value.headline(using: I18n()) == "Opened by a development build")
        #expect(String(value.detail(using: I18n()).characters).contains("(0.50.0, build 3f9c2a1)"))
        #expect(value.consequence(using: I18n()) == "A copy from before that update was kept.")
        let folder = URL(fileURLWithPath: "/Studies/Checkout", isDirectory: true)
        #expect(value.copyURL(projectFolder: folder)?.path
            == "/Studies/Checkout/bristlenose-output/.bristlenose/pre-upgrade-from-029.sqlite")
        for hostile in ["../../etc/passwd", "pre-upgrade-from-029.sqlite/../x.sqlite", "bristlenose.db"] {
            let bad = StudyStartupRefusal(reason: .newerStudy, machineName: nil, startedAt: nil,
                                          writerKind: "development", writerVersion: "0.50.0",
                                          writerBuild: "3f9c2a1", writerOnMac: true, copy: hostile)
            #expect(bad.copyName == nil, "\(hostile)")
            #expect(bad.consequence(using: I18n()) == nil)
        }
    }

    @Test("A release in this app's own minor keeps its patch, so the two can be told apart")
    func shortVersion() {
        #expect(StudyStartupRefusal.shortVersion("0.52.0", ours: "0.50.2") == "0.52")
        #expect(StudyStartupRefusal.shortVersion("0.50.3", ours: "0.50.2") == "0.50.3")
        #expect(StudyStartupRefusal.shortVersion("garbage", ours: "0.50.2") == "garbage")
    }

    @Test("The existing refusals keep their words")
    func existingUnchanged() {
        let foreign = StudyStartupRefusal(reason: .foreign, machineName: "Home Mac", startedAt: nil)
        #expect(foreign.writer == nil)
        #expect(foreign.rowLabel(using: I18n()) == "Started on another Mac")
        #expect(foreign.consequence(using: I18n()) == "This study cannot be viewed or edited here.")
    }
}
