import AppKit
import Foundation
import Testing
@testable import Bristlenose

/// A discussion guide chosen while its study was being analysed (16 Dec 2026).
/// Starting a live study does nothing, so the guide landed in the folder, no
/// run read it, and nothing said so. The study now runs once more when its run
/// ends, unless that run was stopped or failed. Reviewed the same day: Stop is
/// read from the click, not the end state, and the deferred run is automatic.
@MainActor
struct PipelineRunnerOwedRunTests {
    private typealias Rig = PipelineRunnerQueueTests.Rig

    private func until(_ condition: () -> Bool) async {
        await PipelineRunnerQueueTests.until(condition)
    }

    /// "Nothing more started": a launch would come a main-actor turn after the
    /// state change, so a full second of real time, waited in the same looks
    /// the positive cases use; it ends early only on a failure.
    private func nothingLaunchesPast(_ count: Int, _ rig: Rig) async {
        await PipelineRunnerQueueTests.until({ rig.launches.count > count }, looks: 100)
    }

    @Test func aGuideChosenMidRunRunsTheStudyAgainWhenTheRunEnds() async {
        let rig = Rig(); defer { rig.cleanUp() }
        let a = rig.project("A")
        rig.runner.start(project: a)
        #expect(rig.runner.analyseForNewGuide(a), "the guide tab was told nothing reads it")
        #expect(rig.launches.count == 1, "the owed run spawned over the live one")

        rig.writeFinishedRun(in: a, tokens: nil)
        rig.launches[0].exit()
        await until { rig.launches.count == 2 }

        #expect(rig.launches.count == 2, "the guide chosen mid-run was never read")
        #expect(rig.launches.last?.project.id == a.id)
        #expect(rig.runner.owedRunAfterLive.isEmpty, "owed once, not a loop")

        // Owed once: the run it started ends, and nothing follows it.
        rig.launches[1].exit()
        await nothingLaunchesPast(2, rig)
        #expect(rig.launches.count == 2, "the owed run started itself again")
    }

    /// A Stop that loses the race to a clean exit ends "finished"
    /// (`handleTermination` keeps it); the click still drops the owed run.
    @Test func aStopThatEndsFinishedStillDropsTheOwedRun() async {
        let rig = Rig(); defer { rig.cleanUp() }
        let a = rig.project("A")
        rig.onSignal = { launch, sig in
            guard sig == SIGINT else { return }
            PipelineRunnerQueueTests.writeFinishedRun(at: launch.project.path, runId: "run-1", tokens: nil)
            launch.exit()
        }
        rig.runner.start(project: a)
        rig.runner.analyseForNewGuide(a)

        rig.runner.cancel(project: a)
        await until {
            if case .ready = rig.runner.state[a.id] { return true }
            return false
        }
        await nothingLaunchesPast(1, rig)

        #expect(rig.launches.count == 1, "Stop started the study again")
    }

    /// The owed run fires at the run's end, which the researcher did not
    /// choose: a subscription that lapsed mid-run holds it without a paywall.
    @Test func anOwedRunTheSubscriptionHoldsRaisesNoPaywall() async {
        let rig = Rig(); defer { rig.cleanUp() }
        let a = rig.project("A")
        rig.runner.start(project: a)
        rig.runner.analyseForNewGuide(a)

        let store = SubscriptionStore(reads: .init(
            product: { nil }, eligible: { _ in false }, entitlements: { [] }, history: { [] }
        ))
        await store.refresh()
        let gate = SubscriptionGate(channel: .appStoreOrTestFlight, store: store)
        rig.runner.subscriptionGate = gate
        rig.writeFinishedRun(in: a, tokens: nil)
        rig.launches[0].exit()
        await until { rig.runner.owedRunAfterLive.isEmpty }
        await nothingLaunchesPast(1, rig)

        #expect(gate.pending == nil, "a run the researcher did not start raised the paywall")
        #expect(rig.launches.count == 1)
    }

    @Test func aStoppedRunDropsTheOwedRun() async {
        let rig = Rig(); defer { rig.cleanUp() }
        let a = rig.project("A")
        rig.onSignal = { launch, sig in
            guard sig == SIGINT else { return }
            Self.writeCancelledRun(at: launch.project.path)
            launch.exit(.exited(code: 130))
        }
        rig.runner.start(project: a)
        rig.runner.analyseForNewGuide(a)

        rig.runner.cancel(project: a)
        await until {
            if case .stopped = rig.runner.state[a.id] { return true }
            return false
        }
        await nothingLaunchesPast(1, rig)

        #expect(rig.launches.count == 1, "Stop started the study again")
        #expect(rig.runner.owedRunAfterLive.isEmpty)
    }

    @Test(arguments: [
        (PipelineState.running, PipelineRunner.OwedRun.wait),
        (.queued(position: 1), .wait),
        (.scanning, .wait),
        (.ready(Date()), .start),
        (.completedPartial(summary: PipelineSummary()), .start),
        // An attached orphan ends .idle whether it finished, failed or was stopped.
        (.idle, .drop),
        (.stopped(stagesComplete: []), .drop),
        (.failed(.passthrough("boom"), category: .unknown), .drop),
        (.failedWithDiagnostic(summary: PipelineSummary()), .drop),
        (.unreachable(reason: .timedOut), .drop),
    ])
    func whatAnOwedRunDoes(_ state: PipelineState, _ expected: PipelineRunner.OwedRun) {
        #expect(PipelineRunner.owedRun(for: state) == expected)
    }

    private static func writeCancelledRun(at path: String) {
        let dir = URL(fileURLWithPath: path)
            .appendingPathComponent("bristlenose-output/.bristlenose")
        try? FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        let manifest = #"{"stages":{"transcribe":{"status":"complete","completed_at":"2026-10-20T10:00:00+00:00"},"render":{"status":"pending"}}}"#
        try? Data(manifest.utf8).write(to: dir.appendingPathComponent("pipeline-manifest.json"))
        let lines = [
            #"{"schema_version":5,"ts":"2026-10-20T09:00:00Z","event":"run_started","run_id":"run-1","kind":"run","started_at":"2026-10-20T09:00:00Z"}"#,
            #"{"schema_version":5,"ts":"2026-10-20T10:00:00Z","event":"run_cancelled","run_id":"run-1","kind":"run","started_at":"2026-10-20T09:00:00Z","ended_at":"2026-10-20T10:00:00Z","outcome":"cancelled","cause":null}"#,
        ]
        try? Data((lines.joined(separator: "\n") + "\n").utf8)
            .write(to: dir.appendingPathComponent(EventLogReader.filename))
    }
}
