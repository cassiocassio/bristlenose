import AppKit
import Testing

@testable import Bristlenose

/// Where the Welcome window opens (`WelcomeWindowPlacement`). The placement is
/// decided before the window is shown; when it was decided after, Welcome drew at
/// SwiftUI's default spot and then jumped on every launch (2 Dec 2026).
@Suite("Welcome window placement")
struct WelcomeWindowPlacementTests {
    private typealias P = WelcomeWindowPlacement
    private let screen = NSRect(x: 0, y: 0, width: 1728, height: 1083)
    private let natural = CGSize(width: 800, height: 558)

    @Test("AppKit's saved-frame string gives the window frame, not the screen's")
    func parsesSavedFrame() {
        #expect(P.parseSavedFrame("767 329 774 579 0 0 1728 1083 ")
                == NSRect(x: 767, y: 329, width: 774, height: 579))
        #expect(P.parseSavedFrame("") == nil)
        #expect(P.parseSavedFrame("1 2 0 5 0 0 10 10") == nil)
        #expect(P.parseSavedFrame("{{1, 2}, {3, 4}}") == nil)
    }

    @Test("a saved frame on a connected screen is where Welcome opens")
    func savedFrameWins() {
        let saved = NSRect(x: 767, y: 329, width: 774, height: 579)
        let anchor = NSRect(x: 109, y: 227, width: 1189, height: 825)
        #expect(P.targetFrame(saved: saved, anchor: anchor, visibleFrames: [screen],
                              naturalSize: natural) == saved)
    }

    @Test("a saved frame left on a disconnected screen falls back to centring")
    func savedFrameOffScreenCentres() {
        let saved = NSRect(x: 2719, y: 1040, width: 800, height: 558)
        let anchor = NSRect(x: 100, y: 100, width: 1000, height: 800)
        let f = P.targetFrame(saved: saved, anchor: anchor, visibleFrames: [screen], naturalSize: natural)
        #expect(f.size == natural)
        #expect(f.midX == anchor.midX && f.midY == anchor.midY)
    }

    @Test("with nothing saved, centred over the main window and kept whole on its screen")
    func centresAndClamps() {
        let nearEdge = NSRect(x: 1500, y: 900, width: 400, height: 300)
        let f = P.targetFrame(saved: nil, anchor: nearEdge, visibleFrames: [screen], naturalSize: natural)
        #expect(f.size == natural)
        #expect(screen.contains(f))
        let noAnchor = P.targetFrame(saved: nil, anchor: nil, visibleFrames: [screen], naturalSize: natural)
        #expect(noAnchor.midX == screen.midX && noAnchor.midY == screen.midY)
    }

    @Test("the placement is the top-left corner measured down from the primary screen's top")
    func convertsToTopLeft() {
        let (topLeft, size) = P.placement(for: NSRect(x: 767, y: 329, width: 774, height: 579),
                                          primaryScreen: NSRect(x: 0, y: 0, width: 1728, height: 1117))
        #expect(topLeft == CGPoint(x: 767, y: 1117 - (329 + 579)))
        #expect(size == CGSize(width: 774, height: 579))
    }
}
