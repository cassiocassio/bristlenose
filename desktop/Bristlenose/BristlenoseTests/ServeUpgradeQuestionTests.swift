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

    /// Cancel takes the question, not the fact: the row reads "Needs updating" through a
    /// Cancel and the next start that asks again, until the study opens (owner, 14 Dec 2026).
    @Test func theRowNeedsUpdatingUntilTheStudyOpens() async throws {
        let id = UUID()
        let fleet = ServeFleet(makeManager: { ServeManager(resolvedMode: .success(.external(port: 9_997))) })
        let m = fleet.manager(for: id)
        #expect(fleet.needsUpdating.isEmpty)
        try await refuse(m, line: #"@study-startup-refused {"reason": "upgrade_needs_consent"}"#)
        #expect(fleet.needsUpdating == [id])
        #expect(m.takeUpgradeQuestion(), "the window asks; the researcher cancels")
        #expect(fleet.needsUpdating == [id], "Cancel leaves the label")
        m.state = .starting
        #expect(fleet.needsUpdating == [id], "selecting it again starts it, still not updated")
        try await refuse(m, line: #"@study-startup-refused {"reason": "upgrade_needs_consent"}"#)
        #expect(fleet.needsUpdating == [id])
        m.state = .running(port: 9_997)
        #expect(fleet.needsUpdating.isEmpty, "opened: updated, so the label goes")
    }

    @Test func anotherRefusalStillFails() async throws {
        let m = manager()
        try await refuse(m, line: #"@study-startup-refused {"reason": "newer_study"}"#)
        #expect(!m.asksBeforeUpgrade)
        #expect(!m.needsUpdating, "a newer study has its own row label")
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

    /// A copy made by Work on a Copy keeps the answer on its row until it first opens
    /// (owner, 14 Dec 2026): a quit before then doesn't ask again about the copy. The kept
    /// answer is taken even when the in-memory one is there too, so it never outlives the
    /// first start, and a later upgrade still asks.
    @Test func aCopyKeepsItsAnswerUntilItsFirstStart() {
        let (index, dir) = ProjectIndexTests.makeTempIndex()
        defer { ProjectIndexTests.cleanup(dir) }
        let original = index.addProject(name: "Interviews", path: "/Users/r/Studies/Interviews")
        let copy = index.addCopy(of: original, name: "Interviews copy",
                                 path: "/Users/r/Studies/Interviews copy")

        // After a relaunch: a fresh list read from the file, a fresh serve, nothing in memory.
        let relaunched = ProjectIndex(fileURL: dir.appendingPathComponent("projects.json"))
        let m = manager()
        m.takeKeptUpgradeAnswer = { relaunched.takeUpdatesOnFirstOpen(forPath: $0) }
        #expect(!m.takeUpgradeAnswer(forProjectPath: original.path), "the original still asks")
        #expect(m.takeUpgradeAnswer(forProjectPath: copy.path), "the copy's first start updates it")
        #expect(!m.takeUpgradeAnswer(forProjectPath: copy.path), "used up: a later start asks")
        let again = ProjectIndex(fileURL: dir.appendingPathComponent("projects.json"))
        #expect(again.projects.allSatisfy { !$0.updatesOnFirstOpen }, "and the clearing was saved")

        // Opened in the same session: the in-memory answer and the kept one go together.
        let second = index.addCopy(of: original, name: "Interviews copy 2",
                                   path: "/Users/r/Studies/Interviews copy 2")
        let n = manager()
        n.takeKeptUpgradeAnswer = { index.takeUpdatesOnFirstOpen(forPath: $0) }
        n.answerNextStart(forProjectPath: second.path)
        #expect(n.takeUpgradeAnswer(forProjectPath: second.path))
        #expect(index.projects.first { $0.id == second.id }?.updatesOnFirstOpen == false,
                "the kept answer went with it")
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
