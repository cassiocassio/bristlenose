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
