import Foundation
import Testing
import WebKit
@testable import Bristlenose

/// The one Anonymise preference on the Mac (docs/design-user-preferences.md
/// slices 3 and 4): the line a surface that sends names out shows, the push that
/// tells every running serve, and the bridge door the report's own switch uses.
@MainActor
@Suite("Anonymise preference")
struct AnonymisePreferenceTests {

    // MARK: - The line

    /// A bare `I18n()` answers with the key, so this asserts which key.
    @Test func theLineSaysWhichWayItIs() {
        let i18n = I18n()
        #expect(AnonymiseStatus.line(i18n, on: true) == "common.export.namesRemoved")
        #expect(AnonymiseStatus.line(i18n, on: false) == "common.export.namesIncluded")
    }

    /// The report and the two quote spreadsheets carry the line; a page-built
    /// blob and anything else do not.
    @Test func theLineGoesOnTheServesNameBearingDownloadsOnly() {
        let base = "http://127.0.0.1:5000/api/projects/1/export"
        #expect(AnonymiseStatus.applies(to: URL(string: base + "?locale=en")))
        #expect(AnonymiseStatus.applies(to: URL(string: base + "/quotes.csv?scope=all")))
        #expect(AnonymiseStatus.applies(to: URL(string: base + "/quotes.xlsx")))
        #expect(!AnonymiseStatus.applies(to: URL(string: base + "/clips.zip")))
        #expect(!AnonymiseStatus.applies(to: URL(string: "blob:http://127.0.0.1:5000/abc")))
        #expect(!AnonymiseStatus.applies(to: nil))
    }

    // MARK: - The push

    @Test func thePushIsABearerPutOfTheValue() throws {
        let url = try #require(URL(string: "http://127.0.0.1:5000/api/preferences"))
        let request = ServeManager.anonymiseRequest(url: url, token: "tok", on: true, revision: 7)
        #expect(request.url == url)
        #expect(request.httpMethod == "PUT")
        #expect(request.value(forHTTPHeaderField: "Authorization") == "Bearer tok")
        #expect(request.value(forHTTPHeaderField: "Content-Type") == "application/json")
        let body = try #require(request.httpBody)
        let json = try #require(try JSONSerialization.jsonObject(with: body) as? [String: Any])
        #expect(json.count == 2)
        #expect(json["anonymise"] as? Bool == true)
        #expect(json["revision"] as? Int == 7)
    }

    /// The echo is read back: only a 200 that resolves to the value sent, for the
    /// push sent, from a serve that names itself, is a confirmation (rule G).
    @Test func onlyAMatchingEchoForThisPushCountsAsTaken() {
        let on = Data(#"{"anonymise": true, "hosted": true, "revision": 7, "instance": "a1"}"#.utf8)
        #expect(ServeManager.anonymiseAck(status: 200, data: on, wanted: true, revision: 7)
                == AnonymiseAck(instance: "a1", revision: 7))
        #expect(ServeManager.anonymiseAck(status: 200, data: on, wanted: false, revision: 7) == nil)
        #expect(ServeManager.anonymiseAck(status: 200, data: on, wanted: true, revision: 8) == nil,
                "an echo of another push was taken as this one")
        #expect(ServeManager.anonymiseAck(status: 409, data: on, wanted: true, revision: 7) == nil)
        #expect(ServeManager.anonymiseAck(status: 200, data: nil, wanted: true, revision: 7) == nil)
        let nameless = Data(#"{"anonymise": true, "hosted": true, "revision": 7}"#.utf8)
        #expect(ServeManager.anonymiseAck(status: 200, data: nameless, wanted: true, revision: 7) == nil)
    }

    /// An external server is a developer's own CLI serve: a PUT there would
    /// write the CLI's preferences file, and the two stores do not sync.
    @Test func anExternalServerIsNeverPushedTo() {
        let manager = ServeManager(resolvedMode: .success(.external(port: 5000)))
        manager.instance.state = .running(port: 5000)
        #expect(manager.agentScopeURL != nil, "precondition: the serve is up")
        #expect(manager.preferencesURL == nil)
    }

    private final class Pushed {
        var calls: [(UUID, Bool)] = []
        var revisions: [Int] = []
        var answers: [@Sendable (AnonymiseAck?) -> Void] = []
    }

    private static let running = UUID()
    private static let idle = UUID()

    private static func fleet(on: Bool) -> (ServeFleet, Pushed, URL) {
        let dir = FileManager.default.temporaryDirectory
            .appendingPathComponent("BristlenoseTests-\(UUID().uuidString)")
        try? FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        let fleet = ServeFleet(screenReading: ScreenReadingStore(), makeManager: {
            ServeManager(resolvedMode: .success(.external(port: 9_997)))
        })
        fleet.handshakeDirectory = dir
        fleet.applyAgentScope = { _, _ in }
        fleet.applyProjectName = { _, _, _ in }
        let pushed = Pushed()
        fleet.anonymiseValue = { on }
        fleet.applyAnonymise = { [weak fleet, pushed] manager, value, revision, done in
            guard let id = fleet?.managers.first(where: { $0.value === manager })?.key else { return }
            pushed.calls.append((id, value))
            pushed.revisions.append(revision)
            pushed.answers.append(done)
        }
        let m = fleet.manager(for: running)
        m.instance.state = .running(port: 5000)
        m.instance.mcpInstanceID = "serve-a"
        m.instance.currentProjectPath = "/studies/running"
        _ = fleet.manager(for: idle)  // no serve running
        return (fleet, pushed, dir)
    }

    /// Every sync re-pushes, as the agent-scope gate is sent: it is what
    /// reaches a serve that was booting when the switch moved (its first health
    /// read syncs) and what heals a failed push.
    @Test func everySyncPushesTheValueToEveryRunningServe() {
        for on in [true, false] {
            let (fleet, pushed, dir) = Self.fleet(on: on)
            defer { try? FileManager.default.removeItem(at: dir) }
            fleet.syncHandshake(shown: [Self.running])
            fleet.syncHandshake(shown: [Self.running])
            #expect(pushed.calls.map(\.0) == [Self.running, Self.running])
            #expect(pushed.calls.map(\.1) == [on, on])
        }
    }

    /// Two pushes can arrive out of order, so a change carries a higher number and
    /// the serve refuses an older one; a sync re-sends the number the app holds,
    /// which the serve takes again (Codex review, 19 Dec 2026; rule G).
    @Test func aChangeCarriesAHigherRevisionAndASyncTheSameOne() {
        var on = true
        let (fleet, pushed, dir) = Self.fleet(on: true)
        defer { try? FileManager.default.removeItem(at: dir) }
        fleet.anonymiseValue = { on }
        fleet.syncHandshake(shown: [Self.running])
        fleet.syncHandshake(shown: [Self.running])
        on = false
        fleet.syncHandshake(shown: [Self.running])
        on = true
        fleet.syncHandshake(shown: [Self.running])
        let r = pushed.revisions
        #expect(r.count == 4)
        #expect(r[0] == r[1], "a sync with no change sent a new number: \(r)")
        #expect(r[1] < r[2] && r[2] < r[3], "a change did not send a higher number: \(r)")
    }

    // MARK: - A report hears the app's value when it says ready (C2)

    /// The page never reads Anonymise from its serve; the app tells it on `ready`,
    /// through the same `preferencesChanged` action a change sends.
    @Test(arguments: [true, false])
    func aReportIsToldTheAppsValueWhenItSaysReady(on: Bool) async throws {
        let suite = "AnonymiseReady.\(UUID().uuidString)"
        let defaults = try #require(UserDefaults(suiteName: suite))
        defer { defaults.removePersistentDomain(forName: suite) }
        defaults.set(on, forKey: AnonymisePreference.key)
        let bridge = BridgeHandler()
        let webView = WKWebView()
        bridge.webView = webView
        webView.loadHTMLString("""
            <script>window.__got = [];
            window.__bristlenose = { menuAction(a, p) { window.__got.push([a, p]); } };</script>
            """, baseURL: URL(string: "http://127.0.0.1:1/report/"))
        for _ in 0..<500 where webView.isLoading { try? await Task.sleep(for: .milliseconds(10)) }
        bridge.handleMessage(["type": "ready"], defaults: defaults)
        var sent: Bool?
        for _ in 0..<500 {
            let got = try await webView.callAsyncJavaScript(
                "const hit = window.__got.find(([a]) => a === 'preferencesChanged');"
                + " return hit ? hit[1].anonymise : null;",
                arguments: [:], in: nil, contentWorld: .page) as? Bool
            if let got { sent = got; break }
            try? await Task.sleep(for: .milliseconds(10))
        }
        #expect(sent == on, "ready did not tell the report the app's Anonymise")
    }

    /// Off, the report says `ready` (and hears Off), then On, all in one turn: the
    /// app must still tell the report On (Codex review of b92ac3d40).
    @Test func twoChangesInOneTurnEachReachTheReports() async throws {
        let suite = "AnonymiseTwoChanges.\(UUID().uuidString)"
        let defaults = try #require(UserDefaults(suiteName: suite))
        defer { defaults.removePersistentDomain(forName: suite) }
        defaults.set(true, forKey: AnonymisePreference.key)
        final class Heard { var values: [Bool] = [] }
        let heard = Heard()
        let observation = AnonymisePreference.observe(defaults) { heard.values.append($0) }
        defer { observation.invalidate() }
        defaults.set(false, forKey: AnonymisePreference.key)
        let toldOnReady = AnonymisePreference.isOn(defaults)   // what `ready` sends
        defaults.set(true, forKey: AnonymisePreference.key)
        await Self.settle()
        #expect(toldOnReady == false)
        #expect(heard.values.last == true, "the report was left at Off: \(heard.values)")
    }

    /// A write of the value already stored (a report writing back what it was
    /// told) fires nothing, so the bridge cannot loop.
    @Test func writingTheSameValueFiresNothing() async throws {
        let suite = "AnonymiseSame.\(UUID().uuidString)"
        let defaults = try #require(UserDefaults(suiteName: suite))
        defer { defaults.removePersistentDomain(forName: suite) }
        defaults.set(true, forKey: AnonymisePreference.key)
        final class Heard { var values: [Bool] = [] }
        let heard = Heard()
        let observation = AnonymisePreference.observe(defaults) { heard.values.append($0) }
        defer { observation.invalidate() }
        defaults.set(true, forKey: AnonymisePreference.key)
        await Self.settle()
        #expect(heard.values.isEmpty, "a same-value write fired: \(heard.values)")
    }

    // MARK: - While On, no pushed-to serve is open to agents (M1)

    private final class Gate { var calls: [Bool] = [] }

    /// A shared, shown study whose serve is pushed to (as every bundled serve is),
    /// driven by the app's own observer on its own defaults suite.
    private struct GateRig {
        let fleet: ServeFleet
        let pushed: Pushed
        let gate: Gate
        let defaults: UserDefaults
        let suite: String
        let observation: NSKeyValueObservation
        let dir: URL
        func set(_ on: Bool) { defaults.set(on, forKey: AnonymisePreference.key) }
        func cleanup() {
            observation.invalidate()
            defaults.removePersistentDomain(forName: suite)
            try? FileManager.default.removeItem(at: dir)
        }
    }

    private static func gateRig(on: Bool) throws -> GateRig {
        let suite = "AnonymiseGate.\(UUID().uuidString)"
        let defaults = try #require(UserDefaults(suiteName: suite))
        defaults.set(on, forKey: AnonymisePreference.key)
        let (fleet, pushed, dir) = Self.fleet(on: on)
        fleet.anonymiseValue = { AnonymisePreference.isOn(defaults) }
        fleet.awaitsAnonymiseAck = { _ in true }
        fleet.agentAccessByID = { $0 == Self.running }
        fleet.shownProjectsForSync = { [Self.running] }
        let gate = Gate()
        fleet.applyAgentScope = { [weak fleet] manager, readable in
            if fleet?.managers[Self.running] === manager { gate.calls.append(readable) }
        }
        // As BristlenoseApp wires it: the observer's whole body is `anonymiseChanged`.
        let observation = AnonymisePreference.observe(defaults) { [weak fleet] in
            fleet?.anonymiseChanged($0)
        }
        return GateRig(fleet: fleet, pushed: pushed, gate: gate, defaults: defaults,
                       suite: suite, observation: observation, dir: dir)
    }

    /// Let the observer's main-actor hop run.
    private static func settle() async {
        for _ in 0..<20 { await Task.yield() }
        try? await Task.sleep(for: .milliseconds(20))
    }

    /// Switching On shuts an open gate at once, before any serve has answered
    /// (Codex review of 6e3f88e74, finding 3: the observer only pushed).
    @Test func switchingOnShutsAnOpenGateBeforeAnyAnswer() async throws {
        let rig = try Self.gateRig(on: false); defer { rig.cleanup() }
        rig.fleet.syncHandshake()
        #expect(rig.gate.calls.last == true, "precondition: open under Off")
        let answersBefore = rig.pushed.answers.count
        rig.set(true)
        await Self.settle()
        #expect(rig.gate.calls.last == false, "the gate stayed open after switching On")
        #expect(rig.pushed.calls.last?.1 == true, "the change did not push On")
        #expect(rig.pushed.answers.count > answersBefore)
        #expect(!rig.fleet.readableProjects.contains(Self.running),
                "the register still says the study is open to agents")
    }

    /// The confirmation the gate opens on: this serve, the current push.
    private static func ack(_ rig: GateRig, instance: String = "serve-a") -> AnonymiseAck {
        AnonymiseAck(instance: instance, revision: rig.fleet.anonymiseRevision)
    }

    /// The serve's own word for the current push reopens the gate, and a sync
    /// follows at once (rule G).
    @Test func theServesWordForTheCurrentPushOpensTheGate() async throws {
        let rig = try Self.gateRig(on: false); defer { rig.cleanup() }
        rig.fleet.syncHandshake()
        rig.set(true)
        await Self.settle()
        #expect(rig.gate.calls.last == false)
        rig.pushed.answers.last?(Self.ack(rig))
        await Self.settle()
        #expect(rig.gate.calls.last == true, "the serve took On and the gate stayed shut")
        #expect(rig.fleet.readableProjects.contains(Self.running))
    }

    /// Nothing but that reopens it while On: a failure, a refusal, an answer to an
    /// older push, an answer from another serve (findings 3–5).
    @Test func nothingElseReopensTheGateWhileOn() async throws {
        let rig = try Self.gateRig(on: false); defer { rig.cleanup() }
        rig.fleet.syncHandshake()
        let offAnswer = rig.pushed.answers.last
        let offRevision = rig.fleet.anonymiseRevision
        rig.set(true)
        await Self.settle()
        rig.pushed.answers.last?(nil)                       // failed or refused
        await Self.settle()
        rig.fleet.syncHandshake()
        #expect(rig.gate.calls.last == false, "a failed push reopened the gate")
        offAnswer?(AnonymiseAck(instance: "serve-a", revision: offRevision))
        await Self.settle()
        rig.fleet.syncHandshake()
        #expect(rig.gate.calls.last == false, "an answer to an older push reopened the gate")
        rig.pushed.answers.last?(Self.ack(rig, instance: "serve-b"))
        await Self.settle()
        rig.fleet.syncHandshake()
        #expect(rig.gate.calls.last == false, "another serve's answer reopened the gate")
    }

    /// On, Off, On again, and the first On's answer arrives last: it is for an
    /// older push, so the gate stays shut until the current one is confirmed
    /// (finding 4).
    @Test func aLateAnswerToAnEarlierOnIsNotThisOne() async throws {
        let rig = try Self.gateRig(on: false); defer { rig.cleanup() }
        rig.fleet.syncHandshake()
        rig.set(true)
        await Self.settle()
        let firstOn = rig.pushed.answers.last
        let firstRevision = rig.fleet.anonymiseRevision
        rig.set(false)
        await Self.settle()
        rig.set(true)
        await Self.settle()
        firstOn?(AnonymiseAck(instance: "serve-a", revision: firstRevision))
        await Self.settle()
        rig.fleet.syncHandshake()
        #expect(rig.gate.calls.last == false, "a late answer to the first On reopened the gate")
        rig.pushed.answers.last?(Self.ack(rig))
        await Self.settle()
        #expect(rig.gate.calls.last == true)
    }

    /// A late failure after a good confirmation does not erase it (finding 4).
    @Test func aLateFailureLeavesAGoodConfirmationStanding() async throws {
        let rig = try Self.gateRig(on: true); defer { rig.cleanup() }
        rig.fleet.syncHandshake()
        let early = rig.pushed.answers.last
        rig.fleet.syncHandshake()
        rig.pushed.answers.last?(Self.ack(rig))
        await Self.settle()
        #expect(rig.gate.calls.last == true, "precondition: confirmed")
        early?(nil)
        await Self.settle()
        rig.fleet.syncHandshake()
        #expect(rig.gate.calls.last == true, "a late failure erased a good confirmation")
    }

    /// A serve restarted on the same port is a new serve: the old one's
    /// confirmation is not its own (finding 5); a project discarded and recreated
    /// starts with none.
    @Test func aRestartedOrRecreatedServeIsNotConfirmed() async throws {
        let rig = try Self.gateRig(on: true); defer { rig.cleanup() }
        rig.fleet.syncHandshake()
        rig.pushed.answers.last?(Self.ack(rig))
        await Self.settle()
        #expect(rig.gate.calls.last == true, "precondition: confirmed")
        rig.fleet.managers[Self.running]!.instance.mcpInstanceID = "serve-b"
        rig.fleet.syncHandshake()
        #expect(rig.gate.calls.last == false, "a restarted serve inherited the old confirmation")
        rig.pushed.answers.last?(Self.ack(rig, instance: "serve-b"))
        await Self.settle()
        #expect(rig.gate.calls.last == true)

        rig.fleet.discard(Self.running)
        let m = rig.fleet.manager(for: Self.running)
        m.instance.state = .running(port: 5000)
        m.instance.mcpInstanceID = "serve-b"
        m.instance.currentProjectPath = "/studies/running"
        rig.fleet.syncHandshake()
        #expect(rig.gate.calls.last == false, "a recreated serve kept the discarded one's confirmation")
    }

    /// Off opens it again, without waiting for any answer: a serve still on On
    /// only withholds names.
    @Test func switchingOffOpensTheGateAgain() async throws {
        let rig = try Self.gateRig(on: true); defer { rig.cleanup() }
        rig.fleet.syncHandshake()
        #expect(rig.gate.calls.last == false, "precondition: shut under On")
        rig.set(false)
        await Self.settle()
        #expect(rig.gate.calls.last == true, "switching Off did not reopen the gate")
    }

    /// An External Server is never pushed to, so Anonymise never shuts its gate.
    @Test func anExternalServerIsNotHeldByAnonymise() async throws {
        let rig = try Self.gateRig(on: true); defer { rig.cleanup() }
        rig.fleet.awaitsAnonymiseAck = { _ in false }
        rig.fleet.syncHandshake()
        #expect(rig.gate.calls.last == true)
    }

    /// The change itself, without waiting for a sync.
    @Test func aChangePushesToEveryRunningServe() {
        let (fleet, pushed, dir) = Self.fleet(on: true)
        defer { try? FileManager.default.removeItem(at: dir) }
        fleet.pushAnonymise()
        #expect(pushed.calls.map(\.0) == [Self.running])
        #expect(pushed.calls.map(\.1) == [true])
    }

    // MARK: - The bridge

    private static func handle(_ body: [String: Any]) throws -> Any? {
        let suite = "AnonymisePreferenceTests.\(UUID().uuidString)"
        let defaults = try #require(UserDefaults(suiteName: suite))
        defer { defaults.removePersistentDomain(forName: suite) }
        BridgeHandler().handleMessage(body, defaults: defaults)
        return defaults.object(forKey: AnonymisePreference.key)
    }

    @Test func theReportsSwitchWritesThePreference() throws {
        let on = try Self.handle(["type": "set-preference", "key": "anonymise", "value": true])
        #expect(on as? Bool == true)
        let off = try Self.handle(["type": "set-preference", "key": "anonymise", "value": false])
        #expect(off as? Bool == false)
    }

    /// Only `anonymise`, only a Bool. A number or a string is not a choice, and
    /// no other key may be written through this door.
    @Test func anythingElseThroughTheDoorChangesNothing() throws {
        #expect(try Self.handle(["type": "set-preference", "key": "anonymise", "value": 1]) == nil)
        #expect(try Self.handle(["type": "set-preference", "key": "anonymise", "value": "true"]) == nil)
        #expect(try Self.handle(["type": "set-preference", "key": "anonymise"]) == nil)
        #expect(try Self.handle(["type": "set-preference", "key": "mcpAnonymise", "value": true]) == nil)
        #expect(try Self.handle(["type": "set-preference", "key": "palette", "value": true]) == nil)
    }
}
