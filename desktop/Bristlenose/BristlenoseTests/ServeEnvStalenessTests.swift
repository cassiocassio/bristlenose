import Foundation
import Testing
@testable import Bristlenose

/// The prefs/consent fan-out — the fork Stage 3b actually turns on.
@Suite("ServeEnvStaleness")
struct ServeEnvStalenessTests {

    private static let onScreen = UUID()
    private static let exposed = UUID()
    private static let background = UUID()

    @Test func aStoppedInstanceNeedsNothing() {
        #expect(ServeEnvStaleness.action(
            project: Self.background, isRunning: false, isFronted: false,
            isExposed: false) == .nothing)
    }

    @Test func theInstanceOnScreenRestartsNow() {
        #expect(ServeEnvStaleness.action(
            project: Self.onScreen, isRunning: true, isFronted: true,
            isExposed: false) == .restartNow)
    }

    /// The exception that makes lazy safe. A background sidecar is harmless
    /// while nobody can read it. Since 20 Aug 2026 scope is PLURAL, so this
    /// is asked per project rather than against one designated winner — and
    /// every exposed project earns the eager restart, because any of them can
    /// go on answering agents on the old environment, unattended, until
    /// someone fronts its window. (Written for Anonymise, which since 18 Dec
    /// 2026 is pushed live and never makes a serve stale; see below.)
    @Test func theExposedInstanceRestartsNowEvenWithNoOneLookingAtIt() {
        #expect(ServeEnvStaleness.action(
            project: Self.exposed, isRunning: true, isFronted: false,
            isExposed: true) == .restartNow)
    }

    /// The reason lazy was chosen over restart-all: no gratuitous cold SPA
    /// remounts in windows the researcher is not looking at.
    @Test func anUnexposedBackgroundInstanceWaitsUntilSomeoneLooksAtIt() {
        #expect(ServeEnvStaleness.action(
            project: Self.background, isRunning: true, isFronted: false,
            isExposed: false) == .restartOnNextFront)
    }

    /// The arm that was rejected: fronted-only would have left this one stale
    /// and silent. It must not be `.nothing`.
    @Test func aBackgroundInstanceIsNeverLeftAlone() {
        let action = ServeEnvStaleness.action(
            project: Self.background, isRunning: true, isFronted: false,
            isExposed: false)
        #expect(action != .nothing)
        #expect(action == .restartOnNextFront)
    }

    /// Read shared screens off withdraws screen reading. A background serve still
    /// reading shared screens restarts now: the harm (a job OCR'ing
    /// participants' screens) runs whether or not anyone is looking, which is
    /// the same reason the exposed instance goes now.
    @Test func aBackgroundInstanceReadingWithdrawnScreensRestartsNow() {
        #expect(ServeEnvStaleness.action(
            project: Self.background, isRunning: true, isFronted: false,
            isExposed: false, readsWithdrawnScreens: true) == .restartNow)
    }

    /// …and only that. Not running is still nothing to do.
    @Test func aStoppedInstanceThatReadScreensNeedsNothing() {
        #expect(ServeEnvStaleness.action(
            project: Self.background, isRunning: false, isFronted: false,
            isExposed: false, readsWithdrawnScreens: true) == .nothing)
    }

    /// A booting serve was spawned seconds ago with the old env, and nothing
    /// re-checks it when it reaches `.running`, so any change restarts it now
    /// (R35: a key or provider change made while a study opened never
    /// reached it). This test used to pin `.nothing` for the second case.
    @Test func aStartingInstanceRestartsNowForAnyChange() {
        #expect(ServeEnvStaleness.action(
            project: Self.background, isRunning: false, isFronted: false,
            isExposed: false, readsWithdrawnScreens: true, isStarting: true) == .restartNow)
        #expect(ServeEnvStaleness.action(
            project: Self.background, isRunning: false, isFronted: true,
            isExposed: false, readsWithdrawnScreens: false, isStarting: true) == .restartNow)
        #expect(ServeEnvStaleness.action(
            project: Self.background, isRunning: false, isFronted: false,
            isExposed: false, readsWithdrawnScreens: false, isStarting: true) == .restartNow)
    }

    /// …unless it was spawned with the env it would get now — first-run
    /// consent posts and then starts the serve, and restarting that one would
    /// throw its cold boot away.
    @Test func aStartingInstanceAlreadyOnTheCurrentEnvIsLeftAlone() {
        #expect(ServeEnvStaleness.action(
            project: Self.background, isRunning: false, isFronted: true,
            isExposed: false, isStarting: true, spawnedOnCurrentEnv: true) == .nothing)
    }

    @Test func theFingerprintIgnoresPerSpawnPlumbingButNotAKey() {
        let base = ["BRISTLENOSE_LLM_PROVIDER": "anthropic",
                    "BRISTLENOSE_ANTHROPIC_API_KEY": "sk-one",
                    "_BRISTLENOSE_MCP_TOKEN": "t1"]
        var newToken = base; newToken["_BRISTLENOSE_MCP_TOKEN"] = "t2"
        var newKey = base; newKey["BRISTLENOSE_ANTHROPIC_API_KEY"] = "sk-two"

        #expect(ServeEnvStaleness.fingerprint(base) == ServeEnvStaleness.fingerprint(newToken))
        #expect(ServeEnvStaleness.fingerprint(base) != ServeEnvStaleness.fingerprint(newKey))
        #expect(!ServeEnvStaleness.fingerprint(base).contains("sk-one"))
    }

    /// Anonymise is pushed to a running serve (`PUT /api/preferences`), never
    /// restarted for: a booting serve spawned before the switch moved is on
    /// the env it would get now as far as staleness is concerned, so toggling
    /// it cannot throw a cold boot away or interrupt paid work. Every other
    /// setting still counts.
    @Test func theFingerprintIgnoresAnonymise() {
        let off = ["BRISTLENOSE_LLM_PROVIDER": "anthropic", "BRISTLENOSE_MCP_ANONYMISE": "0"]
        var on = off; on["BRISTLENOSE_MCP_ANONYMISE"] = "1"
        var unset = off; unset["BRISTLENOSE_MCP_ANONYMISE"] = nil
        var otherProvider = off; otherProvider["BRISTLENOSE_LLM_PROVIDER"] = "openai"

        #expect(ServeEnvStaleness.fingerprint(off) == ServeEnvStaleness.fingerprint(on))
        #expect(ServeEnvStaleness.fingerprint(off) == ServeEnvStaleness.fingerprint(unset))
        #expect(ServeEnvStaleness.fingerprint(off) != ServeEnvStaleness.fingerprint(otherProvider))
    }

    @Test func frontedAndExposedIsStillJustOneRestart() {
        #expect(ServeEnvStaleness.action(
            project: Self.exposed, isRunning: true, isFronted: true,
            isExposed: true) == .restartNow)
    }
}
