import AppKit
import Foundation
import Network
import Testing
import WebKit
@testable import Bristlenose

/// The report view's download path, driven through real WebKit downloads
/// against a loopback server standing in for serve (20 Oct 2026).
///
/// - R75: an export the server answered with an error was offered to the save
///   panel and written to disk as though it were the report.
/// - R74: ticking Anonymise in the save panel cancelled the save and put up a
///   second save panel for the anonymised copy. The panel's switch and its
///   refetch were removed on 18 Dec 2026 (Anonymise is one preference, set in
///   the export popover and Settings); the panel now carries only the line
///   saying which way it is.
/// - R76: Export Report pressed again before the panel came up put up a
///   second save panel.
/// A loopback HTTP server standing in for serve. A download cannot go through
/// a `WKURLSchemeHandler` (WebKit fails it with -1002), so this is real HTTP.
private final class FakeServe: @unchecked Sendable {
    private let listener: NWListener
    /// Status for each request; the body names whether it was anonymised.
    /// Read and written on the main queue only, where the listener runs.
    var status: (URL) -> Int = { _ in 200 }
    /// How long the answer takes, as building a real export does.
    var delay: (URL) -> TimeInterval = { _ in 0 }
    /// Answers held until `release()`: an export still building for as long
    /// as the test needs, not for a fixed delay a held main actor can outlast.
    var hold: (URL) -> Bool = { _ in false }
    /// Answers whose head goes at once and whose body is held until
    /// `release()`: a download that has reached its save panel and is still
    /// arriving, so an export stays pending after the panel.
    var holdBody: (URL) -> Bool = { _ in false }
    /// Whether a 200 carries `X-Bristlenose-Anonymised`, as the real serve does.
    var saysWhatItApplied = true
    private var held: [() -> Void] = []
    private var released = false
    private(set) var requested: [URL] = []
    /// What became of each connection, in order: its request's query once
    /// read, and every state after `.ready`. For a red on a runner this
    /// machine cannot imitate: macos-26 failed `aPressDroppedAfterThePanel…`
    /// with the anonymised copy lost to NSURLErrorDomain -1005 (mac-build on
    /// 0e4c54e6d, 2 Nov 2026), and nothing recorded which connection went,
    /// or whether the dropped press's request ever reached this server.
    private(set) var connectionEvents: [String] = []
    private var connections = 0
    /// Fires once the listener is ready, or has failed (which leaves `port` at 0).
    let listening = MainSignal()

    init() throws {
        let params = NWParameters.tcp
        params.requiredLocalEndpoint = NWEndpoint.hostPort(host: "127.0.0.1", port: 0)
        listener = try NWListener(using: params)
        let listening = self.listening
        // The listener runs on `.main` (`start(queue:)` below), which is what
        // makes `assumeIsolated` hold; another queue would trap here.
        listener.stateUpdateHandler = { state in
            switch state {
            case .ready, .failed, .cancelled: MainActor.assumeIsolated { listening.fire() }
            default: break
            }
        }
        listener.newConnectionHandler = { [weak self] connection in
            guard let self else { connection.cancel(); return }
            connections += 1
            let n = connections
            var label = "#\(n)"
            // Main queue, like the listener: the array is read there too.
            connection.stateUpdateHandler = { [weak self] state in
                switch state {
                case .ready: break
                default: self?.connectionEvents.append("\(label) \(state)")
                }
            }
            connection.start(queue: .main)
            // Read to the end of the request head before answering: a head
            // split across two reads parsed as `/` and was answered at once,
            // named, whatever the test meant to hold.
            var pending = Data()
            func readMore() {
                connection.receive(minimumIncompleteLength: 1, maximumLength: 65_536) { [weak self] data, _, complete, error in
                    guard let self else { connection.cancel(); return }
                    if let data { pending.append(data) }
                    let request = String(decoding: pending, as: UTF8.self)
                    if !request.contains("\r\n\r\n"), !complete, error == nil, pending.count < 65_536 {
                        readMore(); return
                    }
                    let url = self.answer(request, on: connection)
                    label += " \(url.query ?? "(no request read)")"
                }
            }
            readMore()
        }
        listener.start(queue: .main)
    }

    /// Answer one request: at once, after `delay`, or held until `release()`.
    @discardableResult
    private func answer(_ request: String, on connection: NWConnection) -> URL {
        let target = request.components(separatedBy: " ").dropFirst().first ?? "/"
        let url = URL(string: "http://127.0.0.1\(target)")!
        requested.append(url)
        let code = status(url)
        let anonymised = url.query?.contains("anonymise=true") == true
        let body = code == 200
            ? (anonymised ? "<html>ANONYMISED</html>" : "<html>NAMED</html>")
            : #"{"detail":"Export build missing"}"#
        var head = "HTTP/1.1 \(code) \(code == 200 ? "OK" : "Error")\r\n"
        head += "Content-Type: \(code == 200 ? "text/html" : "application/json")\r\n"
        if code == 200 { head += "Content-Disposition: attachment; filename=\"report.html\"\r\n" }
        // As the serve does: the file says which way Anonymise went for it.
        if code == 200, saysWhatItApplied {
            head += "X-Bristlenose-Anonymised: \(anonymised ? "true" : "false")\r\n"
        }
        head += "Content-Length: \(body.utf8.count)\r\nConnection: close\r\n\r\n"
        let answer = {
            connection.send(content: Data((head + body).utf8),
                            completion: .contentProcessed { _ in connection.cancel() })
        }
        if hold(url), !released {
            held.append(answer)
        } else if holdBody(url), !released {
            // The head and the body's first bytes go at once: macOS 15's WebKit
            // asks for a destination only once some of the body has arrived
            // (aPressDroppedAfterThePanelLetsGoAtOnce, failing 3 of 3 in a 15.7.3
            // guest, 19 Dec 2026), so a head alone never reaches the save panel.
            let bytes = Array(body.utf8), split = bytes.count / 2
            connection.send(content: Data(head.utf8) + Data(bytes[..<split]),
                            completion: .contentProcessed { _ in })
            held.append {
                connection.send(content: Data(bytes[split...]),
                                completion: .contentProcessed { _ in connection.cancel() })
            }
        } else {
            DispatchQueue.main.asyncAfter(deadline: .now() + delay(url), execute: answer)
        }
        return url
    }

    var port: UInt16 { listener.port?.rawValue ?? 0 }

    /// Send every held answer, and hold none from now on. Main queue only.
    func release() {
        released = true
        let answers = held
        held = []
        answers.forEach { $0() }
    }

    /// A signal, not a poll: the listener runs on the main queue, which a
    /// full suite keeps busy, and a 30 s clock ran out there first (24 Oct 2026).
    @MainActor func ready() async { await listening.wait() }

    func stop() { listener.cancel() }
}

/// A click on a download link, as WebKit hands it to the navigation policy.
private final class LinkPress: WKNavigationAction {
    private let url: URL
    init(_ url: URL) { self.url = url; super.init() }
    override var request: URLRequest { URLRequest(url: url) }
    override var shouldPerformDownload: Bool { true }
}

@MainActor
private final class ExportRig {
    let serve: FakeServe
    let webView: WKWebView
    let coordinator = WebView.Coordinator(bridgeHandler: BridgeHandler(), i18n: I18n())
    let dir: URL
    var panels = 0
    var alerts: [NSAlert] = []
    /// What the researcher does at the panel: by default, Save as offered.
    var atPanel: (NSSavePanel) -> Void = { _ in }
    /// The panels offered, so a test can read what they said.
    var offered: [NSSavePanel] = []

    init() throws {
        serve = try FakeServe()
        webView = WKWebView(frame: .zero)
        coordinator.webView = webView
        dir = FileManager.default.temporaryDirectory
            .appendingPathComponent("BristlenoseTests-export-\(UUID().uuidString)")
        try? FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        // Weak, not unowned: a test that gave up leaves its download in
        // WebKit's hands, and the panel it reaches late must not take the
        // test host down with it (an unowned rig did, 24 Oct 2026).
        coordinator.chooseSaveDestination = { [weak self] panel in
            guard let self else { return nil }
            self.panels += 1
            self.offered.append(panel)
            self.atPanel(panel)
            return self.destination
        }
        coordinator.showAlert = { [weak self] in self?.alerts.append($0) }
    }

    var destination: URL { dir.appendingPathComponent("report.html") }

    /// Start the export download as the SPA's link does, minus the click.
    func export(query: String = "locale=en") async throws {
        await serve.ready()
        // A listener that failed, or a wait the limit cancelled, leaves port 0,
        // and a download to it fails as an alert some tests would take for
        // the one they expect.
        try #require(serve.port != 0, "precondition: the loopback server is listening")
        // As the app's report view is wired: the coordinator decides its
        // navigations, and the serve it loaded is this one.
        webView.navigationDelegate = coordinator
        coordinator.lastLoadedURL = URL(string: "http://127.0.0.1:\(serve.port)/report/")
        let url = URL(string: "http://127.0.0.1:\(serve.port)/api/projects/1/export?\(query)")!
        webView.startDownload(using: URLRequest(url: url)) { [coordinator] download in
            // As `navigationAction(_:didBecome:)` hands the SPA's link over.
            coordinator.adoptDownload(download, requestURL: url)
        }
    }

    /// Put up a report page with the SPA's Export Report link on it, served
    /// from this server's origin, so `pressExportLink` can click it.
    func loadReportPage() async throws {
        await serve.ready()
        try #require(serve.port != 0, "precondition: the loopback server is listening")
        webView.navigationDelegate = coordinator
        let base = URL(string: "http://127.0.0.1:\(serve.port)/report/")!
        coordinator.lastLoadedURL = base
        webView.loadHTMLString(#"<a id="export" download>Export Report</a>"#, baseURL: base)
        await until { !webView.isLoading }
        try #require(!webView.isLoading, "precondition: the report page loaded")
    }

    /// Press Export Report as the app does: the SPA clicks its `<a download>`
    /// link, and the coordinator's navigation policy sees the press before
    /// WebKit makes any request. `export()` starts the download itself, so
    /// it reaches only `adoptDownload`.
    func pressExportLink(query: String = "locale=en") async throws {
        _ = try await webView.callAsyncJavaScript(
            """
            const a = document.getElementById("export");
            a.href = "/api/projects/1/export?" + query;
            a.click();
            """,
            arguments: ["query": query], in: nil, contentWorld: .page)
    }

    /// How many looks a wait for something that must happen may take, 20 ms
    /// apart: 30 s of looking on an idle Mac. Looks, not seconds: the full
    /// suite runs hundreds of main-actor tests beside these, and every step of
    /// an export is a main-actor hop. An 8 s ceiling failed in the full suite
    /// on 20 Oct 2026 and beside a 15 s main-thread hold; on the macos-26
    /// runner `aGoodExportIsSavedWhereChosen` took 29.6 s of a 30 s clock
    /// (mac-build 41376061190, 2 Nov 2026), a 20 ms sleep returning seconds
    /// late with the export's own next hop queued behind it. A look is spent
    /// only when the test gets to look, so a starved main actor costs time,
    /// never the verdict. A green wait returns at the first look that finds
    /// its condition.
    nonisolated static let patienceLooks = 1_500

    func until(_ condition: () -> Bool, looks: Int = patienceLooks) async {
        var left = looks
        while !condition(), left > 0 {
            left -= 1
            try? await Task.sleep(for: .milliseconds(20))
        }
    }

    /// Wait for what only WebKit's download brings about, with no clock of
    /// its own: the bound is the suite's `.timeLimit`. Each step of an export
    /// is a main-actor hop in the app (the server's answer, the destination,
    /// the refetch) or WebKit's own write of the file out of process, and no
    /// signal the test can hold reports the file landing, so this polls. A
    /// busy main actor delays those hops past any fixed clock: the 30 s one
    /// ran out with the panel not yet reached (24 Oct 2026, reproduced with
    /// twelve tests holding the main actor in 1 s stretches for 45 s). The
    /// limit is two minutes, not the one the Miro tests take: an export
    /// crosses about ten main-actor hops, and under that repro the test
    /// ended at 57 s, when the main actor came free.
    func untilTimeLimit(_ condition: () -> Bool) async {
        while !condition(), !Task.isCancelled {
            try? await Task.sleep(for: .milliseconds(20))
        }
    }

    var saved: String? { try? String(contentsOf: destination, encoding: .utf8) }

    /// What each alert said, for a red: `rig.alerts` alone printed as
    /// `[<NSAlert: 0x…>]`, which named no download and no error (mac-build
    /// 41376061190, 2 Nov 2026).
    var alertsSaid: [String] { alerts.map { "\($0.messageText): \($0.informativeText)" } }

    func cleanup() {
        serve.stop()
        try? FileManager.default.removeItem(at: dir)
    }
}

@MainActor
// The limit bounds every wait on a signal or `untilTimeLimit`, so it is on the
// suite: a listener that never settled would otherwise hang the run.
@Suite("Export save flow", .serialized, .timeLimit(.minutes(2)))
struct ExportSaveFlowTests {

    /// The control: a 200 is offered to the panel and written where chosen.
    @Test func aGoodExportIsSavedWhereChosen() async throws {
        let rig = try ExportRig(); defer { rig.cleanup() }
        try await rig.export()
        await rig.until { rig.saved == "<html>NAMED</html>" }

        #expect(rig.panels == 1)
        #expect(rig.saved == "<html>NAMED</html>")
        #expect(rig.alerts.isEmpty)
    }

    // MARK: - R75

    @Test func aServerErrorIsNeverSavedAsTheReport() async throws {
        let rig = try ExportRig(); defer { rig.cleanup() }
        rig.serve.status = { _ in 500 }
        try await rig.export()
        await rig.until { !rig.alerts.isEmpty || rig.saved != nil || rig.panels > 0 }
        // Give a wrongly-offered save time to land, so a pass is not a race.
        try? await Task.sleep(for: .milliseconds(300))

        #expect(rig.serve.requested.count == 1, "the server was never asked")
        #expect(rig.panels == 0, "the save panel was offered an error response")
        #expect(rig.saved == nil, "the error body was saved as the report")
        #expect(rig.alerts.count == 1, "the failure was not said")
        #expect(rig.alerts.first?.informativeText == HTTPURLResponse.localizedString(forStatusCode: 500),
                "the alert came from somewhere other than the status check")
    }

    // MARK: - R74, after the save panel's switch was removed

    /// The save panel says which way Anonymise went for the file it saves, read
    /// from the serve's answer, and offers no switch; one Save is one request
    /// (no refetch). The artefact is checked too: an On line over a named file
    /// is the failure (Codex review, 19 Dec 2026, of a fake that answered NAMED
    /// whatever was asked).
    @Test func thePanelSaysWhichWayAnonymiseWentAndSavesOnce() async throws {
        for on in [false, true] {
            let rig = try ExportRig(); defer { rig.cleanup() }
            try await rig.export(query: "locale=en&anonymise=\(on)")
            // The file exists before its bytes land: wait for the whole of what
            // the serve sent for this value.
            let expected = on ? "<html>ANONYMISED</html>" : "<html>NAMED</html>"
            await rig.until { rig.saved == expected }

            #expect(rig.panels == 1)
            #expect(rig.offered.first?.message
                    == (on ? "common.export.namesRemoved" : "common.export.namesIncluded"),
                    "the panel's line did not follow what the file got (on=\(on))")
            #expect(rig.saved == (on ? "<html>ANONYMISED</html>" : "<html>NAMED</html>"),
                    "the file saved is not the one the line describes (on=\(on))")
            #expect(rig.offered.first?.accessoryView == nil, "the save panel grew a control again")
            #expect(rig.serve.requested.count == 1, "one Save asked the server twice")
            #expect(rig.alerts.isEmpty)
        }
    }

    /// A download that doesn't say which way it went gets no line: the app's own
    /// setting may have moved since the request left, so it vouches for nothing.
    @Test func aFileThatDoesNotSayGetsNoLine() async throws {
        let rig = try ExportRig(); defer { rig.cleanup() }
        rig.serve.saysWhatItApplied = false
        try await rig.export(query: "locale=en&anonymise=true")
        await rig.until { rig.saved == "<html>ANONYMISED</html>" }
        #expect(rig.saved == "<html>ANONYMISED</html>", "the download never finished")
        #expect(rig.panels == 1)
        #expect(rig.offered.first?.message.isEmpty ?? false,
                "the panel vouched for a file that didn't say")
    }

    // MARK: - R76

    @Test func exportReportPressedTwiceAsksOnce() async throws {
        let rig = try ExportRig(); defer { rig.cleanup() }
        // The export is still building when the second press lands: its
        // answer is held until both presses are in.
        rig.serve.hold = { _ in true }
        try await rig.export()
        try await rig.export()
        rig.serve.release()
        await rig.until { rig.saved == "<html>NAMED</html>" }
        await rig.until { !rig.coordinator.hasPendingReportExport }
        // Give a second panel time to come up, so a pass is not a race.
        try? await Task.sleep(for: .milliseconds(500))

        #expect(rig.panels == 1, "the second press put up a second save panel")
        #expect(rig.saved == "<html>NAMED</html>")
        #expect(rig.alerts.isEmpty, "a dropped second press is not a failure")
    }

    /// The export after a finished one, a cancelled one, or an error is not
    /// taken for a second press.
    @Test func eachExportAfterTheLastHasEndedAsksAgain() async throws {
        let rig = try ExportRig(); defer { rig.cleanup() }
        try await rig.export()
        await rig.until { rig.saved != nil && !rig.coordinator.hasPendingReportExport }

        var cancelled = false
        rig.coordinator.chooseSaveDestination = { _ in rig.panels += 1; cancelled = true; return nil }
        try await rig.export()
        await rig.until { cancelled }

        rig.serve.status = { _ in 500 }
        try await rig.export()
        await rig.until { !rig.alerts.isEmpty }

        rig.serve.status = { _ in 200 }
        try await rig.export()
        await rig.until { rig.panels == 3 }

        #expect(rig.panels == 3, "an export after one had ended was dropped")
        #expect(rig.alerts.count == 1)
    }

    // MARK: - #24: the row says "Exporting…" until the panel

    /// From the press, through the seconds the server spends building the
    /// file, to the save panel — and not a moment past it (decision #24).
    @Test func exportingIsSaidFromThePressUntilThePanel() async throws {
        let rig = try ExportRig(); defer { rig.cleanup() }
        let bridge = rig.coordinator.bridgeHandler
        var atPanel: Bool?
        rig.atPanel = { _ in atPanel = bridge.isExportingReport }
        rig.serve.hold = { _ in true }

        bridge.reportExportPressed()          // as `menuAction("exportReport")` does
        #expect(bridge.isExportingReport, "the press was not answered")
        try await rig.export()
        await rig.until { rig.serve.requested.count == 1 }
        // The server is still building it.
        try? await Task.sleep(for: .milliseconds(200))
        #expect(bridge.isExportingReport, "the line went before the panel came up")

        rig.serve.release()
        await rig.until { rig.saved != nil }
        #expect(atPanel == false, "the save panel came up over \"Exporting…\"")
        #expect(!bridge.isExportingReport)
    }

    /// A refused export ends it too: the alert, not "Exporting…", is next.
    @Test func aServerErrorEndsExporting() async throws {
        let rig = try ExportRig(); defer { rig.cleanup() }
        let bridge = rig.coordinator.bridgeHandler
        // Out of reach, so only the server's answer can end the line.
        bridge.reportExportStartPatience = .seconds(60)
        rig.serve.status = { _ in 500 }
        bridge.reportExportPressed()
        try await rig.export()
        // The server must be asked and refuse: a download that never reached
        // it fails with an alert too, which passed for this until 24 Oct 2026.
        await rig.untilTimeLimit { !rig.alerts.isEmpty || rig.panels > 0 }
        // Give a second alert or a late panel time to land.
        try? await Task.sleep(for: .milliseconds(300))
        #expect(rig.serve.requested.count == 1, "the server was never asked")
        #expect(rig.alerts.count == 1, "the refusal was not said")
        #expect(rig.alerts.first?.informativeText == HTTPURLResponse.localizedString(forStatusCode: 500),
                "the alert came from somewhere other than the server's refusal")
        #expect(rig.panels == 0, "the save panel was offered the refusal")
        #expect(!bridge.isExportingReport, "a refused export still said Exporting…")
    }

    /// A press the page never turns into a download — a partial report it
    /// refuses, or a script that never ran — lets go on its own.
    @Test func aPressThatStartsNoDownloadLetsGo() async throws {
        let bridge = BridgeHandler()
        bridge.reportExportStartPatience = .milliseconds(100)
        bridge.reportExportPressed()
        #expect(bridge.isExportingReport)
        var looks = ExportRig.patienceLooks
        while bridge.isExportingReport, looks > 0 {
            looks -= 1
            try? await Task.sleep(for: .milliseconds(20))
        }
        #expect(!bridge.isExportingReport, "Exporting… stayed up with no export behind it")
    }

    /// Once the download has begun, its own ends clear the line: the
    /// fallback must not cut a slow export's "Exporting…" short.
    @Test func aBegunDownloadOutlastsTheFallback() async throws {
        let rig = try ExportRig(); defer { rig.cleanup() }
        let bridge = rig.coordinator.bridgeHandler
        bridge.reportExportStartPatience = .milliseconds(100)
        rig.serve.hold = { _ in true }
        bridge.reportExportPressed()
        try await rig.export()
        await rig.until { rig.serve.requested.count == 1 }
        try? await Task.sleep(for: .milliseconds(400))
        #expect(bridge.isExportingReport, "the fallback cleared a download still building")
        rig.serve.release()
        await rig.until { rig.saved != nil }
        #expect(!bridge.isExportingReport)
    }

    /// A second press after the panel, while the saved copy is still
    /// arriving, is dropped — and so is its "Exporting…", at once, not after
    /// the fallback (review of ce125ffc). Pressed through the link, as the
    /// app does: refused before its request, it cannot take the export in
    /// flight down with it, which a started-and-cancelled download did on
    /// macOS 26 (-1005, mac-build on 0e4c54e6d and 72f1b2458).
    @Test func aPressDroppedAfterThePanelLetsGoAtOnce() async throws {
        let rig = try ExportRig(); defer { rig.cleanup() }
        let bridge = rig.coordinator.bridgeHandler
        bridge.reportExportStartPatience = .seconds(60)
        // The body is held, so the export is still arriving after its panel.
        rig.serve.holdBody = { _ in true }
        try await rig.loadReportPage()
        bridge.reportExportPressed()
        try await rig.export()
        await rig.until { rig.panels == 1 }
        #expect(!bridge.isExportingReport, "precondition: the panel has been and gone")

        #expect(bridge.reportExportPressed())
        #expect(bridge.isExportingReport, "the second press said nothing, so its going proves nothing")
        try await rig.pressExportLink()
        await rig.until({ !bridge.isExportingReport }, looks: 250)
        #expect(!bridge.isExportingReport, "a dropped press kept Exporting… up")
        // The dropped press's own outcome, judged before the first export is
        // let go: its download is cancelled by the app, so give that cancel
        // time to land, then nothing may have asked or alerted, and the first
        // export must still be in flight. Judged apart from the landing below
        // because the macos-26 runner lost the first export to NSURLErrorDomain
        // -1005 (connection lost) after a dropped press (mac-build on
        // 0e4c54e6d, 2 Nov 2026), and one red covering both could not say
        // whether the dropped press's own download had failed, or the first
        // export's connection went when the dropped one was cancelled.
        try? await Task.sleep(for: .milliseconds(300))
        let served = "server saw \(rig.serve.requested.map { $0.query ?? "?" }), connections \(rig.serve.connectionEvents)"
        #expect(rig.serve.requested.count == 1, "the dropped press reached the server: \(served)")
        #expect(rig.panels == 1, "the dropped press put up a save panel")
        #expect(rig.alerts.isEmpty, "the dropped press's own download failed: \(rig.alertsSaid); \(served)")
        #expect(rig.coordinator.hasPendingReportExport,
                "precondition: the first export is still in flight (alerts: \(rig.alertsSaid); \(served))")
        // The dropped press leaves the first export alone: it lands where the
        // one panel chose, and nothing asks again or alerts.
        rig.serve.release()
        // Wait for the export in flight to end AND for one of the outcomes
        // asserted below — the file, a second panel or an alert — then judge.
        // Neither alone is the end state, and the macos-26 runner has shown
        // both halves (2 Nov 2026): waiting on the export ending, the file was
        // not readable 300 ms later, with no panel and no alert (mac-build
        // bea8f48e, 3bfbe1f28); waiting on the outcomes, an alert came first
        // and the file was judged 300 ms later (41376061190, where the alert
        // was the red's second message, unread by the fix before this one).
        // An export that never reaches both runs to the suite's limit, which
        // is the red it deserves, and the red below says what the alert said
        // and what the server saw of each connection.
        await rig.untilTimeLimit {
            !rig.coordinator.hasPendingReportExport
                && (rig.saved == "<html>NAMED</html>" || rig.panels > 1 || !rig.alerts.isEmpty)
        }
        // Give a late panel or alert time to land, so a pass is not a race.
        try? await Task.sleep(for: .milliseconds(300))
        let servedAfter = "server saw \(rig.serve.requested.map { $0.query ?? "?" }), connections \(rig.serve.connectionEvents)"
        #expect(rig.saved == "<html>NAMED</html>",
                "the export in flight never landed (alerts: \(rig.alertsSaid), panels: \(rig.panels); \(servedAfter))")
        #expect(rig.panels == 1, "the dropped press put up a save panel")
        #expect(rig.alerts.isEmpty, "a dropped press is not a failure: \(rig.alertsSaid); \(servedAfter)")
    }

    /// The press itself, as the navigation policy sees it: a download link
    /// to the HTML report while an export is pending is refused, so WebKit
    /// makes no request; anything else still becomes a download. Without
    /// this, the press became a download that was cancelled at once, which
    /// on macOS 26 could take the pending export's connection with it.
    @Test func aSecondExportLinkIsRefusedBeforeItsRequest() async throws {
        let rig = try ExportRig(); defer { rig.cleanup() }
        let base = "http://127.0.0.1:\(rig.serve.port)/api/projects/1/export"
        func policy(_ url: String) -> WKNavigationActionPolicy? {
            var answer: WKNavigationActionPolicy?
            rig.coordinator.webView(rig.webView, decidePolicyFor: LinkPress(URL(string: url)!)) { answer = $0 }
            return answer
        }
        #expect(policy(base + "?locale=en") == .download, "an export with none pending was refused")

        rig.serve.hold = { _ in true }
        try await rig.export()
        await rig.until { rig.serve.requested.count == 1 }
        try #require(rig.coordinator.hasPendingReportExport, "precondition: an export is pending")

        #expect(policy(base + "?locale=en") == .cancel, "a second Export Report became a download")
        #expect(policy(base + "?locale=fr&anonymise=true") == .cancel, "a second Export Report became a download")
        #expect(policy(base + "/quotes.csv") == .download, "a quotes download was refused for a pending report")
        #expect(rig.coordinator.hasPendingReportExport, "the refused press touched the pending export")
        rig.serve.release()
        await rig.until { rig.saved != nil }
    }

    /// A second press before the panel is dropped too, but the first export
    /// is still building: its "Exporting…" stays.
    @Test func aPressDroppedBeforeThePanelKeepsTheFirstExporting() async throws {
        let rig = try ExportRig(); defer { rig.cleanup() }
        let bridge = rig.coordinator.bridgeHandler
        bridge.reportExportStartPatience = .seconds(60)
        rig.serve.hold = { _ in true }
        bridge.reportExportPressed()
        try await rig.export()
        // Until the suite's limit, not 30 s: the second export must land while the first is
        // pending at the server, and on a busy runner its request took longer than that
        // (macOS 26 runner, 8 and 15 Dec 2026).
        await rig.untilTimeLimit { rig.serve.requested.count == 1 }
        #expect(!bridge.reportExportPressed(), "a press while pending changes nothing")
        try await rig.export()
        try? await Task.sleep(for: .milliseconds(300))
        // What ended the first export, for a red on the macOS 26 runner that this Mac and
        // the macOS 15 guest never show (8 and 15 Dec 2026): its connection, or an alert.
        let evidence = "pending \(rig.coordinator.hasPendingReportExport), server saw \(rig.serve.requested.map { $0.query ?? "?" }), connections \(rig.serve.connectionEvents), alerts \(rig.alertsSaid)"
        // On macOS 26, cancelling a download that has made no request yet can take the pending
        // export's connection with it: the first export then fails on its own with -1005, its
        // alert says so, and its line goes with it. That is the platform, not the dropped press,
        // and why a real press is refused before its request (`dropsExportPress`); this test
        // drives the backstop in `adoptDownload` directly. Measured in a 3-CPU macOS 26.6.2
        // guest, 15 Dec 2026: 8 of 180 failed with a second download dropped (same URL or not),
        // 0 of 180 with none. Only that outcome is tolerated; a line cleared while the first
        // export is still alive fails as before.
        let firstLostItsConnection = rig.alertsSaid.contains { $0.contains("NSURLErrorDomain error -1005") }
        withKnownIssue("macOS 26 dropped the pending export's connection with the cancelled download", isIntermittent: true) {
            #expect(bridge.isExportingReport, "the dropped press cleared the first export's line: \(evidence)")
        } when: { firstLostItsConnection }
        if firstLostItsConnection { return }
        rig.serve.release()
        await rig.until { rig.saved != nil }
        #expect(!bridge.isExportingReport)
    }

    /// The press is answered from `menuAction`, the one door File ▸ Export
    /// Report… and the toolbar both use — and a script that never ran lets go.
    @Test func menuActionExportReportSaysExporting() async throws {
        let bridge = BridgeHandler()
        bridge.reportExportStartPatience = .seconds(60)
        let webView = WKWebView()       // no report loaded: the script call fails
        bridge.webView = webView
        bridge.menuAction("exportReport")
        #expect(bridge.isExportingReport, "the press through menuAction said nothing")
        var looks = ExportRig.patienceLooks
        while bridge.isExportingReport, looks > 0 {
            looks -= 1
            try? await Task.sleep(for: .milliseconds(20))
        }
        #expect(!bridge.isExportingReport, "a press whose script failed kept Exporting… up")
        withExtendedLifetime(webView) {}
    }
}
