import AppKit
import Foundation
import Testing
@testable import Bristlenose

/// A discussion guide chosen while its study was being analysed (16 Dec 2026).
/// Starting a live study does nothing, so the guide landed in the folder, no
/// run read it, and nothing said so. The study now runs once more when its run
/// ends, unless that run was stopped or failed.
@MainActor
struct PipelineRunnerOwedRunTests {
    private typealias Rig = PipelineRunnerQueueTests.Rig

    private func until(_ condition: () -> Bool) async {
        await PipelineRunnerQueueTests.until(condition)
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
        // A start would be a turn later; give it the turns it would take.
        for _ in 0..<50 { await Task.yield() }

        #expect(rig.launches.count == 1, "Stop started the study again")
        #expect(rig.runner.owedRunAfterLive.isEmpty)
    }

    @Test(arguments: [
        (PipelineState.running, PipelineRunner.OwedRun.wait),
        (.queued(position: 1), .wait),
        (.scanning, .wait),
        (.ready(Date()), .start),
        (.stopped(stagesComplete: []), .drop),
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
