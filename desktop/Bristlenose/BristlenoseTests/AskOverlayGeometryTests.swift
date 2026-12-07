#if DEBUG
import CoreGraphics
import Foundation
import Testing
@testable import Bristlenose

@MainActor
struct AskOverlayGeometryTests {
    @Test func fishDiskChoicesMatchTheMockupAndInvalidPreferencesFallBack() {
        #expect(AskFishDiskColor.allCases.count == 4)
        #expect(AskFishDiskColor.resolve("sand").rgb == 0xf5efe2)
        #expect(AskFishDiskColor.resolve("paper").rgb == 0xffffff)
        #expect(AskFishDiskColor.resolve("accent").rgb == 0xdbe7ff)
        #expect(AskFishDiskColor.resolve("weed").rgb == 0xd9efe3)
        #expect(AskFishDiskColor.resolve("invalid") == .sand)
    }

    @Test func coverageBelongsToTheNewestCardAndReport() throws {
        let host = AskHost()
        let firstReport = BridgeHandler()
        let secondReport = BridgeHandler()
        host.attach(firstReport)
        let older = try #require(host.beginCoverage(for: firstReport))
        let rect: [String: Double] = ["x": 20, "y": 30, "width": 380, "height": 210]
        let firstRevision = try #require(host.updateCoverage(rect, owner: older, bridge: firstReport))
        #expect(host.updateCoverage(rect, owner: older, bridge: firstReport) == nil)

        let newer = try #require(host.beginCoverage(for: firstReport))
        #expect(host.coveredRect == nil) // do not claim the old card's rectangle
        #expect(host.updateCoverage(rect, owner: older, bridge: firstReport) == nil)
        #expect(!host.endCoverage(owner: older, bridge: firstReport))
        let newRevision = try #require(host.updateCoverage(rect, owner: newer, bridge: firstReport))
        #expect(newRevision > firstRevision)
        #expect(!host.endCoverage(owner: older, bridge: firstReport))
        #expect(host.coveredRect == rect)

        host.attach(secondReport)
        #expect(host.coveredRect == nil)
        #expect(host.endCoverage(owner: newer, bridge: firstReport)) // clean the old report
        let secondOwner = try #require(host.beginCoverage(for: secondReport))
        _ = try #require(host.updateCoverage(rect, owner: secondOwner, bridge: secondReport))
        #expect(host.endCoverage(owner: secondOwner, bridge: secondReport))
        #expect(host.coveredRect == nil)
    }

    @Test func conversationGrowthRespectsManualAndExistingSizes() {
        #expect(AskOverlayGeometry.contentHeight(current: 210, ideal: 300, reportHeight: 700, manual: false) == 300)
        #expect(AskOverlayGeometry.contentHeight(current: 210, ideal: 900, reportHeight: 700, manual: false) == 360)
        #expect(AskOverlayGeometry.contentHeight(current: 210, ideal: 900, reportHeight: 300, manual: false) == 276)
        #expect(AskOverlayGeometry.contentHeight(current: 300, ideal: 180, reportHeight: 700, manual: false) == 300)
        #expect(AskOverlayGeometry.contentHeight(current: 210, ideal: 350, reportHeight: 700, manual: true) == 210)
        #expect(AskOverlayGeometry.manualSize(initialized: false, manual: false, hadSavedHeight: true))
        #expect(!AskOverlayGeometry.manualSize(initialized: false, manual: false, hadSavedHeight: false))
        #expect(!AskOverlayGeometry.manualSize(initialized: true, manual: false, hadSavedHeight: true))
        #expect(AskOverlayGeometry.manualSize(initialized: true, manual: true, hadSavedHeight: false))
    }

    @Test func screenTranslationUsesStableCoordinatesAcrossDisplays() {
        #expect(AskOverlayGeometry.screenTranslation(from: CGPoint(x: -600, y: 300),
                                                     to: CGPoint(x: -450, y: 240))
                == CGSize(width: 150, height: 60))
    }

    @Test func tearOffRequiresLeavingWindowOrFastFlingTowardEdge() {
        let window = CGRect(x: 0, y: 0, width: 1000, height: 700)
        let zero = CGSize.zero
        #expect(!AskOverlayGeometry.tearOff(window: window, pointer: CGPoint(x: 960, y: 300),
                                           translation: zero, predicted: CGSize(width: 30, height: 0)))
        #expect(AskOverlayGeometry.tearOff(window: window, pointer: CGPoint(x: 1001, y: 300),
                                          translation: zero, predicted: zero))
        #expect(!AskOverlayGeometry.tearOff(window: window, pointer: CGPoint(x: 960, y: 300),
                                           translation: CGSize(width: 20, height: 0), predicted: CGSize(width: 700, height: 0)))
        #expect(AskOverlayGeometry.tearOff(window: window, pointer: CGPoint(x: 960, y: 300),
                                          translation: CGSize(width: 100, height: 0), predicted: CGSize(width: 650, height: 0)))
        #expect(!AskOverlayGeometry.tearOff(window: window, pointer: CGPoint(x: 960, y: 300),
                                           translation: CGSize(width: -100, height: 0), predicted: CGSize(width: -650, height: 0)))
    }

    @Test func topAndBottomResizeKeepTheOppositeEdgeFixed() {
        let top = AskOverlayGeometry.resized(height: 210, bottom: -50, delta: -50, top: true, available: 700)
        #expect(top.height == 260 && top.bottom == -50)
        let bottom = AskOverlayGeometry.resized(height: 210, bottom: -50, delta: -50, top: false, available: 700)
        #expect(bottom.height == 160 && bottom.bottom == -100)
        let minimum = AskOverlayGeometry.resized(height: 210, bottom: -50, delta: -200, top: false, available: 700)
        #expect(minimum.height == 150 && minimum.bottom == -110)
        let topLimit = AskOverlayGeometry.resized(height: 210, bottom: -50, delta: -1000, top: true, available: 700)
        #expect(topLimit.height == 626 && topLimit.bottom == -50)
        let bottomLimit = AskOverlayGeometry.resized(height: 210, bottom: -50, delta: 1000, top: false, available: 700)
        #expect(bottomLimit.height == 260 && bottomLimit.bottom == 0)
    }

    @Test func tearOffUsesReleaseOrProjectedPointAndKeepsWindowOnScreen() {
        let report = CGRect(x: 0, y: 0, width: 1000, height: 700)
        #expect(AskOverlayGeometry.tearOffPoint(window: report, pointer: CGPoint(x: 1100, y: 300),
                                               translation: .zero, predicted: .zero) == CGPoint(x: 1100, y: 300))
        #expect(AskOverlayGeometry.tearOffPoint(window: report, pointer: CGPoint(x: 960, y: 300),
                                               translation: CGSize(width: 100, height: 0),
                                               predicted: CGSize(width: 650, height: 0)) == CGPoint(x: 1510, y: 300))
        let screen = CGRect(x: -1440, y: 0, width: 1440, height: 900)
        let size = CGSize(width: 360, height: 640)
        #expect(AskOverlayGeometry.windowOrigin(point: CGPoint(x: -50, y: 400), size: size, visible: screen)
                == CGPoint(x: -360, y: 0))
        #expect(AskOverlayGeometry.windowOrigin(point: CGPoint(x: -800, y: 800), size: size, visible: screen)
                == CGPoint(x: -980, y: 180))
    }

    @Test func windowResizeKeepsTheSameContentPointUntilAnEdgePushes() {
        let old = CGSize(width: 1000, height: 700)
        let start = CGSize(width: -250, height: -160)
        let larger = AskOverlayGeometry.preservingPosition(start, from: old, to: CGSize(width: 1100, height: 800), height: 210)
        #expect(larger == CGSize(width: -350, height: -260))
        let smaller = AskOverlayGeometry.preservingPosition(start, from: old, to: CGSize(width: 900, height: 600), height: 210)
        #expect(smaller == CGSize(width: -150, height: -60))
        let pushed = AskOverlayGeometry.preservingPosition(start, from: old, to: CGSize(width: 700, height: 450), height: 210)
        #expect(pushed == .zero)
        let fresh = AskOverlayGeometry.preservingPosition(start, from: .zero, to: old, height: 210)
        #expect(fresh == start)
        let fish = AskOverlayGeometry.preservingPosition(start, from: old, to: CGSize(width: 1100, height: 800), height: 60, width: 60)
        #expect(fish == CGSize(width: -350, height: -260))
    }

    @Test func clampKeepsFixedWidthCardInsideReport() {
        #expect(AskOverlayGeometry.clamp(CGSize(width: -900, height: -900),
                                         size: CGSize(width: 800, height: 700), height: 210)
                == CGSize(width: -396, height: -466))
    }

    @Test func fishMotionIsBoundedAndCentredOnItsPin() {
        #expect(AskOverlayGeometry.hoverForce(location: CGPoint(x: 30, y: 30)) == .zero)
        #expect(AskOverlayGeometry.fishOffset(.zero) == .zero)
        let force = AskOverlayGeometry.hoverForce(location: CGPoint(x: 60, y: 30))
        let hover = AskOverlayGeometry.fishOffset(force)
        #expect(hover.width > 0 && hover.width < 6 && hover.height == 0)
        let large = AskOverlayGeometry.fishOffset(CGSize(width: 1000, height: 1000))
        #expect(hypot(large.width, large.height) <= 6)
        #expect(AskOverlayGeometry.scrollForce(40).height > 0)
        #expect(AskOverlayGeometry.scrollForce(-40).height < 0)
    }
}
#endif
