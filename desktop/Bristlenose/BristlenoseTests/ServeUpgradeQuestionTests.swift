import Foundation
import Testing
@testable import Bristlenose

/// The engine's "asks before it updates" refusal on the Mac (plan step 6): a question for
/// the window, never a failure on the row, and an answer that reaches one start of one study.
@Suite("Serve asks before an upgrade", .serialized)
@MainActor
struct ServeUpgradeQuestionTests {

    private func manager() -> ServeManager {
        ServeManager(resolvedMode: .success(.external(port: 9_997)))
    }

    /// A child that exits with the refusal's status, adopted as the fronted serve.
    private func refuse(_ m: ServeManager, line: String) async throws {
        m.instance.pendingStartupRefusal = StudyStartupRefusal.fromLine(line)
        let p = Process()
        p.executableURL = URL(fileURLWithPath: "/bin/sh")
        p.arguments = ["-c", "exit \(StudyStartupRefusal.exitCode)"]
        m.instance.process = p
        m.state = .starting
        try p.run()
        p.waitUntilExit()
        m.handleTermination(processID: ObjectIdentifier(p), status: p.terminationStatus)
    }

    @Test func theConsentRefusalIsAQuestionNotAFailure() async throws {
        let m = manager()
        try await refuse(m, line: #"@study-startup-refused {"reason": "upgrade_needs_consent"}"#)
        #expect(m.asksBeforeUpgrade)
        #expect(m.state == .idle, "the row stays as it was (Q2)")
        #expect(m.instance.confirmedStartupRefusal == nil)
        #expect(m.takeUpgradeQuestion(), "the first window takes it")
        #expect(!m.takeUpgradeQuestion(), "a second window on the study does not ask again")
        #expect(!m.asksBeforeUpgrade)
    }

    @Test func anotherRefusalStillFails() async throws {
        let m = manager()
        try await refuse(m, line: #"@study-startup-refused {"reason": "newer_study"}"#)
        #expect(!m.asksBeforeUpgrade)
        if case .failed = m.state {} else { Issue.record("expected a failure, got \(m.state)") }
    }

    @Test func theAnswerReachesOneStartOfThatStudyOnly() {
        let m = manager()
        m.answerNextStart(forProjectPath: "/Users/r/Studies/Interviews copy/")
        #expect(!m.takeUpgradeAnswer(forProjectPath: "/Users/r/Studies/Interviews"))
        #expect(m.takeUpgradeAnswer(forProjectPath: "/Users/r/Studies/Interviews copy"))
        #expect(!m.takeUpgradeAnswer(forProjectPath: "/Users/r/Studies/Interviews copy"),
                "used up: a restart asks again")
    }

    /// Analyse asks the same question: the run's refusal is recognised by its own line, and
    /// only with the refusal's exit status.
    @Test func analyseRecognisesTheQuestion() {
        let line = #"@study-startup-refused {"reason": "upgrade_needs_consent"}"#
        let code = StudyStartupRefusal.exitCode
        #expect(PipelineRunner.asksBeforeUpgrade(outcome: .exited(code: code), lines: ["…", line]))
        #expect(!PipelineRunner.asksBeforeUpgrade(outcome: .exited(code: 1), lines: [line]))
        #expect(!PipelineRunner.asksBeforeUpgrade(
            outcome: .exited(code: code), lines: [#"@study-startup-refused {"reason": "newer_study"}"#]))
    }

    /// The Python side compares this value with the database's grandparent
    /// (`db._answered_for`); a value naming the project folder would be no answer.
    @Test func theAnswerNamesTheOutputFolder() {
        #expect(ServeManager.upgradeConsentValue(forProjectPath: "/Users/r/Interviews")
                == "/Users/r/Interviews/bristlenose-output")
        #expect(ServeManager.upgradeConsentVariable == "_BRISTLENOSE_UPGRADE_CONSENT")
    }
}
