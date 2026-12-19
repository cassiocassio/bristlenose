import Foundation
import Testing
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

    /// The echo is read back: a 200 that resolves to the other value is not
    /// success (a serve left on "names included" is the failure).
    @Test func onlyAMatchingEchoCountsAsHonoured() {
        let on = Data(#"{"anonymise": true, "hosted": true}"#.utf8)
        #expect(ServeManager.anonymiseHonoured(status: 200, data: on, wanted: true))
        #expect(!ServeManager.anonymiseHonoured(status: 200, data: on, wanted: false))
        #expect(!ServeManager.anonymiseHonoured(status: 409, data: on, wanted: true))
        #expect(!ServeManager.anonymiseHonoured(status: 200, data: nil, wanted: true))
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
        var answers: [@Sendable (Bool) -> Void] = []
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

    /// Two pushes can arrive out of order, so each carries a higher number and
    /// the serve refuses an older one (Codex review, 19 Dec 2026).
    @Test func eachPushCarriesAHigherRevision() {
        let (fleet, pushed, dir) = Self.fleet(on: true)
        defer { try? FileManager.default.removeItem(at: dir) }
        fleet.pushAnonymise()
        fleet.pushAnonymise()
        fleet.syncHandshake(shown: [Self.running])
        #expect(pushed.revisions.count == 3)
        #expect(pushed.revisions == pushed.revisions.sorted() && Set(pushed.revisions).count == 3,
                "revisions did not rise: \(pushed.revisions)")
    }

    // MARK: - The agent gate waits for the serve to take the value

    private final class Gate { var calls: [Bool] = [] }

    /// A shared study whose serve is pushed to (as every bundled serve is).
    private static func gatedFleet(on: Box) -> (ServeFleet, Pushed, Gate, URL) {
        let (fleet, pushed, dir) = Self.fleet(on: true)
        fleet.anonymiseValue = { on.value }
        fleet.awaitsAnonymiseAck = { _ in true }
        fleet.agentAccessByID = { $0 == Self.running }
        let gate = Gate()
        fleet.applyAgentScope = { [weak fleet] manager, readable in
            if fleet?.managers[Self.running] === manager { gate.calls.append(readable) }
        }
        return (fleet, pushed, gate, dir)
    }

    private final class Box { var value: Bool; init(_ v: Bool) { value = v } }

    /// Let the main-actor hop in `pushAnonymise`'s answer run.
    private static func settle() async {
        for _ in 0..<20 { await Task.yield() }
        try? await Task.sleep(for: .milliseconds(20))
    }

    /// A serve opens to agents only once it has said it holds the value the app
    /// holds; until then an agent could be answered with the old one.
    @Test func theGateOpensOnlyAfterTheServeTakesTheValue() async {
        let on = Box(true)
        let (fleet, pushed, gate, dir) = Self.gatedFleet(on: on)
        defer { try? FileManager.default.removeItem(at: dir) }
        fleet.syncHandshake(shown: [Self.running])
        #expect(gate.calls.last == false, "the gate opened before the serve took the value")
        let pushes = pushed.calls.count
        pushed.answers.last?(true)
        await Self.settle()
        // The answer syncs at once (it pushes again as every sync does), rather
        // than waiting for the next poll. That sync reads the real window roster,
        // so the gate is read from one with this window shown.
        #expect(pushed.calls.count > pushes, "the serve's answer did not start a sync")
        fleet.syncHandshake(shown: [Self.running])
        #expect(gate.calls.last == true, "the serve's answer did not open the gate")
    }

    /// A refused or failed push leaves the gate shut.
    @Test func aRefusedPushKeepsTheGateShut() async {
        let on = Box(true)
        let (fleet, pushed, gate, dir) = Self.gatedFleet(on: on)
        defer { try? FileManager.default.removeItem(at: dir) }
        fleet.syncHandshake(shown: [Self.running])
        pushed.answers.last?(false)
        await Self.settle()
        fleet.syncHandshake(shown: [Self.running])
        #expect(!gate.calls.contains(true))
    }

    /// The switch moved: the gate shuts until the serve takes the new value, and
    /// a late answer to the old push opens nothing.
    @Test func aChangeShutsTheGateUntilTheNewValueIsTaken() async {
        let on = Box(true)
        let (fleet, pushed, gate, dir) = Self.gatedFleet(on: on)
        defer { try? FileManager.default.removeItem(at: dir) }
        fleet.syncHandshake(shown: [Self.running])
        pushed.answers.last?(true)
        await Self.settle()
        fleet.syncHandshake(shown: [Self.running])
        #expect(gate.calls.last == true, "precondition: the gate is open")

        on.value = false
        let before = pushed.answers.count
        fleet.syncHandshake(shown: [Self.running])
        #expect(gate.calls.last == false, "the gate stayed open on the old value")
        // The answer to the On push, arriving late, must not count.
        pushed.answers[before - 1](true)
        await Self.settle()
        fleet.syncHandshake(shown: [Self.running])
        #expect(gate.calls.last == false, "a late answer for the old value opened the gate")
        pushed.answers.last?(true)
        await Self.settle()
        fleet.syncHandshake(shown: [Self.running])
        #expect(gate.calls.last == true)
    }

    /// The new value's answer comes first and the old one's after it: the late
    /// answer must not take the place of the current one and shut the gate.
    @Test func aLateAnswerForTheOldValueKeepsTheNewOne() async {
        let on = Box(true)
        let (fleet, pushed, gate, dir) = Self.gatedFleet(on: on)
        defer { try? FileManager.default.removeItem(at: dir) }
        fleet.syncHandshake(shown: [Self.running])
        let old = pushed.answers.last
        on.value = false
        fleet.syncHandshake(shown: [Self.running])
        pushed.answers.last?(true)
        await Self.settle()
        old?(true)
        await Self.settle()
        fleet.syncHandshake(shown: [Self.running])
        #expect(gate.calls.last == true, "a late answer for the old value shut the gate")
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
