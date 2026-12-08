import Foundation
import Testing

@testable import Bristlenose

/// The lens subtitle, native side, against the shared contract fixture
/// (`tests/fixtures/lens-subtitle-contract.json`). The page's
/// `LensSubtitleSync.test.tsx` asserts it tags each route and counts the same
/// lenses; this suite asserts each tag is the app's own name for that lens, the
/// app honours a count for exactly those lenses, and the message decodes as it
/// arrives. A lens given a count on one side only fails one of the two suites:
/// before this, a wrong tag showed no count and nothing said so.
@Suite("Lens subtitle contract")
@MainActor
struct LensSubtitleContractTests {

    nonisolated private static let fixtureURL = URL(fileURLWithPath: #filePath)
        .deletingLastPathComponent()   // BristlenoseTests
        .deletingLastPathComponent()   // Bristlenose
        .deletingLastPathComponent()   // desktop
        .deletingLastPathComponent()   // repo root
        .appendingPathComponent("tests/fixtures/lens-subtitle-contract.json")

    private func contract() throws -> [String: Any] {
        let data = try Data(contentsOf: Self.fixtureURL)
        return try #require(try JSONSerialization.jsonObject(with: data) as? [String: Any])
    }

    @Test func eachTagIsTheAppsLensForThatRoute() throws {
        let routes = try #require(try contract()["routes"] as? [[String: String]])
        #expect(!routes.isEmpty)
        for route in routes {
            let tab = try #require(Tab(rawValue: route["tab"] ?? ""), "no Tab named \(route["tab"] ?? "")")
            #expect(tab.route == route["path"], "\(tab) routes to \(tab.route), the contract says \(route["path"] ?? "")")
        }
    }

    @Test func theAppHonoursACountForExactlyTheCountedLenses() throws {
        let counted = try #require(try contract()["counted"] as? [String])
        #expect(Set(WindowSubtitle.bridgedLenses.map(\.rawValue)) == Set(counted))
        #expect(counted.count == WindowSubtitle.bridgedLenses.count)
    }

    @Test func theMessageDecodesAsThePageSendsIt() throws {
        let message = try #require(try contract()["message"] as? [String: Any])
        let bridge = BridgeHandler()
        bridge.handleMessage(message)
        #expect(bridge.lensSubtitleTab == message["tab"] as? String)
        #expect(bridge.lensSubtitle == message["subtitle"] as? String)
    }
}
