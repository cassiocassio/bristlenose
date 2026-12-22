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
}
#endif
