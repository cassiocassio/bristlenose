import Foundation
import Testing
@testable import Bristlenose

/// The Notebook's Format menu ticks and Aa popover show what the report has.
///
/// The SPA owns Font and Text Size and posts them (`notebook-type-prefs`) once
/// the Notebook loads; native mirrors the last good post, ignores a value the SPA
/// could not have sent, and before any post reads the saved preferences, so the
/// dimmed ticks off the Notebook are the reader's choice. Text Size is a number,
/// 0 to 1, as Density is (docs/design-notebook-type-menu.md).
@MainActor
struct NotebookTypePrefsMirrorTests {

    private func post(font: Any = "sans", size: Any = NSNumber(value: 0.8)) -> [String: Any] {
        ["type": "notebook-type-prefs", "font": font, "size": size]
    }

    @Test func theMenusFollowWhatTheReportPosts() {
        let bridge = BridgeHandler()
        bridge.handleMessage(post())
        #expect(bridge.notebookTypePrefs == NotebookTypePrefs(font: "sans", size: 0.8))
    }

    @Test func theEndsOfTheScaleParseFromJavaScriptsWholeNumbers() {
        let bridge = BridgeHandler()
        bridge.handleMessage(post(size: NSNumber(value: 0)))
        #expect(bridge.notebookTypePrefs.size == 0)
        bridge.handleMessage(post(size: NSNumber(value: 1)))
        #expect(bridge.notebookTypePrefs.size == 1)
    }

    @Test func aValueTheReportCouldNotHaveSentChangesNothing() {
        let bridge = BridgeHandler()
        bridge.handleMessage(post(font: "serif", size: NSNumber(value: 0.5)))
        let before = bridge.notebookTypePrefs
        bridge.handleMessage(post(font: "comic"))
        bridge.handleMessage(post(size: NSNumber(value: 1.5)))
        bridge.handleMessage(post(size: "large"))
        bridge.handleMessage(post(size: kCFBooleanTrue as Any))
        bridge.handleMessage(["type": "notebook-type-prefs", "font": "sans"])
        #expect(bridge.notebookTypePrefs == before)
    }

    @Test func savedPreferencesSeedTheTicksBeforeTheNotebookPosts() {
        #expect(NotebookTypePrefs(saved: [:]) == .standard)
        #expect(NotebookTypePrefs(saved: ["bn-notebook-font": "sans", "bn-notebook-size": "0.62"])
            == NotebookTypePrefs(font: "sans", size: 0.62))
        // The first build's words still read; nonsense falls back to the defaults.
        #expect(NotebookTypePrefs(saved: ["bn-notebook-size": "large"]).size == 1)
        #expect(NotebookTypePrefs(saved: ["bn-notebook-font": "mono", "bn-notebook-size": "huge"]) == .standard)
        #expect(NotebookTypePrefs(saved: ["bn-notebook-size": "7"]).size == 1)
    }

    @Test func aNewWebViewStartsFromTheSavedPreferences() {
        let defaults = UserDefaults(suiteName: "NotebookTypePrefsMirrorTests.\(UUID().uuidString)")!
        defaults.set(["bn-notebook-font": "sans", "bn-notebook-size": "0.25"], forKey: BridgeHandler.reportPrefsDefaultsKey)
        #expect(BridgeHandler.savedNotebookTypePrefs(defaults: defaults) == NotebookTypePrefs(font: "sans", size: 0.25))
        let bridge = BridgeHandler()
        bridge.handleMessage(post())
        bridge.reset()
        #expect(bridge.notebookTypePrefs == BridgeHandler.savedNotebookTypePrefs())
    }

    @Test func theMenuStopsAreSmallMediumLargeOnTheScale() {
        #expect(NotebookTypePrefs.sizeStops.map(\.value) == [0, 0.5, 1])
        #expect(NotebookTypePrefs.standard == NotebookTypePrefs(font: "serif", size: 0.5))
    }

    @Test func bothChoicesAreKeptAcrossAQuit() {
        #expect(BridgeHandler.isReportPrefKey("bn-notebook-font"))
        #expect(BridgeHandler.isReportPrefKey("bn-notebook-size"))
    }
}
