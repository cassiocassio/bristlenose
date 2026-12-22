import XCTest
@testable import Bristlenose

#if DEBUG
final class ScreenshotSceneTests: XCTestCase {
    private func write(_ json: String) -> URL {
        let url = FileManager.default.temporaryDirectory
            .appendingPathComponent("scene-\(UUID().uuidString).json")
        try? json.write(to: url, atomically: true, encoding: .utf8)
        return url
    }
    private let good = """
    {"projectsIndex":"/tmp/p.json","project":"Opholdsstue","lens":"quotes",
     "window":{"width":1440,"height":900},"appearance":"dark"}
    """

    func testValidSceneLoads() throws {
        let s = try ScreenshotScene.load(from: write(good))
        XCTAssertEqual(s.lens, "quotes")
        XCTAssertEqual(s.appearance, .dark)
        XCTAssertTrue(s.hideDebugChrome)
    }
    private func withOpen(_ open: String) -> String {
        good.replacingOccurrences(of: "\"appearance\":\"dark\"", with: "\"appearance\":\"dark\",\"open\":\"\(open)\"")
    }
    func testOpenSettingsPaneParses() throws {
        let s = try ScreenshotScene.load(from: write(withOpen("settings:llm")))
        XCTAssertEqual(try s.parseOpen(), .settings(pane: "llm"))
    }
    func testOpenImportParses() throws {
        let s = try ScreenshotScene.load(from: write(withOpen("import:teams:storeScreenshot")))
        XCTAssertEqual(try s.parseOpen(), .cloudImport(platform: .teams, scenario: .storeScreenshot))
    }
    func testOpenPlayerParses() throws {
        XCTAssertEqual(try ScreenshotScene.load(from: write(withOpen("player"))).parseOpen(), .player)
    }
    private func withPlayer(_ open: String?, timecode: String) -> String {
        let o = open.map { ",\"open\":\"\($0)\"" } ?? ""
        return good.replacingOccurrences(of: "\"appearance\":\"dark\"", with: "\"appearance\":\"dark\"\(o),\"playerTimecode\":\(timecode)")
    }
    func testPlayerTimecodeDecodes() throws {
        let s = try ScreenshotScene.load(from: write(withPlayer("player", timecode: "272.5")))
        XCTAssertEqual(s.playerTimecode, 272.5)
        XCTAssertEqual(try s.parseOpen(), .player)
    }
    func testPlayerTimecodeAbsentIsNil() throws {
        XCTAssertNil(try ScreenshotScene.load(from: write(withOpen("player"))).playerTimecode)
    }
    func testPlayerTimecodeRejectsNegativeOrWithoutPlayer() {
        XCTAssertThrowsError(try ScreenshotScene.load(from: write(withPlayer("player", timecode: "-1"))))
        XCTAssertThrowsError(try ScreenshotScene.load(from: write(withPlayer(nil, timecode: "10"))))
        XCTAssertThrowsError(try ScreenshotScene.load(from: write(withPlayer("settings:llm", timecode: "10"))))
    }
    func testParkScriptPausesAndSeeksTheRealPlayerElement() {
        // The script is the contract with player.html: its element id and the pause call.
        XCTAssertTrue(ScreenshotScene.parkPlayerScript.contains("bristlenose-video"))
        XCTAssertTrue(ScreenshotScene.parkPlayerScript.contains("v.pause()"))
        XCTAssertTrue(ScreenshotScene.parkPlayerScript.contains("seeked"))
    }
    @MainActor
    func testReadyFileCarriesThePlayerReport() throws {
        let dir = FileManager.default.temporaryDirectory.appendingPathComponent("scene-\(UUID().uuidString)")
        try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        let sceneFile = dir.appendingPathComponent("scene.json")
        try good.write(to: sceneFile, atomically: true, encoding: .utf8)
        let scene = try ScreenshotScene.load(from: sceneFile)
        ScreenshotScene.playerReport = ["outcome": "paused", "paused": true, "currentTime": 452.0, "wanted": NSNull()]
        defer { ScreenshotScene.playerReport = nil }
        scene.writeReady(frame: nil, environment: [ScreenshotScene.environmentKey: sceneFile.path])
        let data = try Data(contentsOf: dir.appendingPathComponent("scene-ready.json"))
        let json = try XCTUnwrap(JSONSerialization.jsonObject(with: data) as? [String: Any])
        let player = try XCTUnwrap(json["player"] as? [String: Any])
        XCTAssertEqual(player["outcome"] as? String, "paused")
        XCTAssertEqual(player["currentTime"] as? Double, 452.0)
    }
    func testParkScriptHidesControlsOnlyWhenAsked() {
        let s = ScreenshotScene.parkPlayerScript
        XCTAssertTrue(s.contains("if (hideControls)"))
        XCTAssertTrue(s.contains("v.controls = false"))
        XCTAssertTrue(s.contains("-webkit-media-controls"))
        XCTAssertTrue(s.contains("out.controlsHidden"))
    }
    func testParkScriptDisablesCaptions() {
        let s = ScreenshotScene.parkPlayerScript
        XCTAssertTrue(s.contains("t.mode = 'disabled'"))
        XCTAssertTrue(s.contains("'addtrack'"))
        XCTAssertTrue(s.contains("out.captionsHidden"))
    }
    @MainActor
    func testPlayerReportNowAddsIsKey() {
        ScreenshotScene.playerReport = ["outcome": "paused"]
        defer { ScreenshotScene.playerReport = nil }
        let now = ScreenshotScene.playerReportNow()
        XCTAssertEqual(now?["outcome"] as? String, "paused")
        XCTAssertEqual(now?["isKey"] as? Bool, false)  // no popout in a test host
        ScreenshotScene.playerReport = nil
        XCTAssertNil(ScreenshotScene.playerReportNow())
    }
    func testParkScriptWaitsForTheLoadedPageAndChecksStability() {
        // The first real capture ran the script on about:blank and got "no-video": it must wait
        // for the element, wait for real playback before pausing, and report whether it holds.
        let s = ScreenshotScene.parkPlayerScript
        XCTAssertTrue(s.contains("until(() => document.getElementById('bristlenose-video')"))
        XCTAssertTrue(s.contains("!v.paused"))
        XCTAssertTrue(s.contains("'moving'"))
    }
    func testOpenSizeDecodes() throws {
        let j = good.replacingOccurrences(of: "\"appearance\":\"dark\"", with: "\"appearance\":\"dark\",\"openSize\":{\"width\":949,\"height\":560}")
        XCTAssertEqual(try ScreenshotScene.load(from: write(j)).openSize, ScreenshotScene.Size(width: 949, height: 560))
    }
    func testOpenAbsentIsNil() throws {
        XCTAssertNil(try ScreenshotScene.load(from: write(good)).parseOpen())
    }
    func testUnknownOpenIsRejected() {
        XCTAssertThrowsError(try ScreenshotScene.load(from: write(withOpen("settings:nope"))))
        XCTAssertThrowsError(try ScreenshotScene.load(from: write(withOpen("import:teams:nope"))))
        XCTAssertThrowsError(try ScreenshotScene.load(from: write(withOpen("dance"))))
    }
    func testLLMStatusesValidate() throws {
        let ok = good.replacingOccurrences(of: "\"appearance\":\"dark\"", with: "\"appearance\":\"dark\",\"llmStatuses\":{\"anthropic\":\"online\",\"google\":\"notSetUp\"}")
        XCTAssertEqual(try ScreenshotScene.load(from: write(ok)).llmStatuses?["anthropic"], "online")
        let bad = good.replacingOccurrences(of: "\"appearance\":\"dark\"", with: "\"appearance\":\"dark\",\"llmStatuses\":{\"nope\":\"online\"}")
        XCTAssertThrowsError(try ScreenshotScene.load(from: write(bad)))
    }
    func testBadJSONIsMalformed() {
        XCTAssertThrowsError(try ScreenshotScene.load(from: write("{nope")))
    }
    func testUnknownLensIsRejected() {
        let json = good.replacingOccurrences(of: "quotes", with: "nonsense")
        XCTAssertThrowsError(try ScreenshotScene.load(from: write(json)))
    }
    func testMissingFileIsUnreadable() {
        XCTAssertThrowsError(try ScreenshotScene.load(from: URL(fileURLWithPath: "/no/such.json")))
    }
    func testEnvironmentWithBadSceneIsNilAndLogs() {
        var logged = ""
        let s = ScreenshotScene.fromEnvironment(
            [ScreenshotScene.environmentKey: "/no/such.json"], log: { logged = $0 })
        XCTAssertNil(s)
        XCTAssertTrue(logged.contains("ignored"))
    }
    func testNoEnvironmentIsNil() {
        XCTAssertNil(ScreenshotScene.fromEnvironment([:]))
    }

    func testOpenPopoverAndToolbarParse() throws {
        XCTAssertEqual(try ScreenshotScene.load(from: write(withOpen("popover:export"))).parseOpen(),
                       .toolbar(target: "export", expectsPopover: true))
        XCTAssertEqual(try ScreenshotScene.load(from: write(withOpen("toolbar:Tags"))).parseOpen(),
                       .toolbar(target: "Tags", expectsPopover: false))
        // A label may itself contain a colon.
        XCTAssertEqual(try ScreenshotScene.load(from: write(withOpen("toolbar:Heatmap: on"))).parseOpen(),
                       .toolbar(target: "Heatmap: on", expectsPopover: false))
    }
    func testOpenSheetParses() throws {
        XCTAssertEqual(try ScreenshotScene.load(from: write(withOpen("sheet:miro"))).parseOpen(), .sheet("miro"))
        XCTAssertThrowsError(try ScreenshotScene.load(from: write(withOpen("sheet:nope"))))
        XCTAssertThrowsError(try ScreenshotScene.load(from: write(withOpen("sheet"))))
        XCTAssertThrowsError(try ScreenshotScene.load(from: write(withOpen("sheet:miro:x"))))
    }
    func testRowMatching() {
        XCTAssertTrue(ScreenshotScene.rowMatches(needle: "Miro", label: "Send to Miro…, Upload quotes", title: nil))
        XCTAssertTrue(ScreenshotScene.rowMatches(needle: "miro", label: nil, title: "Send to MIRO…"))
        XCTAssertFalse(ScreenshotScene.rowMatches(needle: "Miro", label: "Export quotes", title: nil))
    }
    func testEmptyToolbarTargetIsRejected() {
        XCTAssertThrowsError(try ScreenshotScene.load(from: write(withOpen("popover:"))))
        XCTAssertThrowsError(try ScreenshotScene.load(from: write(withOpen("toolbar"))))
    }
    func testControlMatching() {
        let m = ScreenshotScene.controlMatches
        XCTAssertTrue(m("export", "Export", nil, "Export (\u{21E7}\u{2318}E)"))
        XCTAssertTrue(m("export", "Exportieren", nil, "Exportieren (\u{21E7}\u{2318}E)"))
        XCTAssertFalse(m("export", "Export Report\u{2026}", nil, nil))
        XCTAssertTrue(m("Tags", "Tags", nil, "Show Tags (\u{2325}\u{2318}T)"))
        XCTAssertTrue(m("tags", nil, nil, "Tags (\u{2325}\u{2318}T)"))
        XCTAssertFalse(m("Tags", "Show Tags", nil, nil))
    }

    func testWebStepsParseAndValidate() throws {
        let ok = #"{"projectsIndex":"/tmp/p.json","project":"A","lens":"quotes","window":{"width":1440,"height":900},"appearance":"light","open":"web","webSteps":[{"click":".star-btn","nth":2},{"hover":"a.timecode","nth":1},{"type":"ex"},{"wait":300},{"scrollTop":true}]}"#
        let scene = try ScreenshotScene.load(from: write(ok))
        XCTAssertEqual(try scene.parseOpen(), .web)
        XCTAssertEqual(scene.webSteps?.count, 5)
        XCTAssertEqual(scene.webSteps?.first, ScreenshotScene.WebStep(click: ".star-btn", nth: 2))
    }
    func testWebStepsNeedOpenWebAndOneActionEach() {
        let base = { (open: String, steps: String) in
            #"{"projectsIndex":"/tmp/p.json","project":"A","lens":"quotes","window":{"width":1440,"height":900},"appearance":"light","open":"\#(open)","webSteps":\#(steps)}"# }
        XCTAssertThrowsError(try ScreenshotScene.load(from: write(base("player", #"[{"wait":1}]"#))))
        XCTAssertThrowsError(try ScreenshotScene.load(from: write(base("web", #"[{"click":"a","hover":"b"}]"#))))
        XCTAssertThrowsError(try ScreenshotScene.load(from: write(base("web", "[{}]"))))
        XCTAssertThrowsError(try ScreenshotScene.load(from: write(base("web", #"[{"click":"a","nth":-1}]"#))))
    }
    /// The finder reaches a real accessibility button and presses it, as the scene does.
    @MainActor
    func testFindControlPressesAnAccessibleButton() {
        let win = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 300, height: 120),
                           styleMask: [.titled], backing: .buffered, defer: true)
        win.isReleasedWhenClosed = false
        var pressed = 0
        let target = PressTarget { pressed += 1 }
        let button = NSButton(title: "Export", target: target, action: #selector(PressTarget.fire))
        button.frame = NSRect(x: 20, y: 40, width: 120, height: 30)
        button.toolTip = "Export (\u{21E7}\u{2318}E)"
        win.contentView?.addSubview(button)
        let hit = ScreenshotScene.findControl(in: win, target: "export")
        XCTAssertNotNil(hit)
        XCTAssertNil(ScreenshotScene.findControl(in: win, target: "nothing like it"))
        _ = (hit as? NSAccessibilityProtocol)?.accessibilityPerformPress()
        XCTAssertEqual(pressed, 1)
    }
}

final class PressTarget: NSObject {
    let body: () -> Void
    init(_ body: @escaping () -> Void) { self.body = body }
    @objc func fire() { body() }
}
#endif
