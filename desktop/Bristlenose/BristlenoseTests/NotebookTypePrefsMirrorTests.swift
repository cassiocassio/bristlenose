import Foundation
import Testing
@testable import Bristlenose

/// The Notebook's Format menu ticks and Aa popover show what the report has.
///
/// The SPA owns Font and Text Size and posts them (`notebook-type-prefs`);
/// native mirrors the last good post, ignores a value the SPA could not have
/// sent, and returns to Serif and Medium for a new web view, which the SPA then
/// re-syncs on mount (docs/design-notebook-type-menu.md).
@MainActor
struct NotebookTypePrefsMirrorTests {

    private func post(font: Any = "sans", size: Any = "large") -> [String: Any] {
        ["type": "notebook-type-prefs", "font": font, "size": size]
    }

    @Test func aNewReportStartsSerifAndMedium() {
        #expect(BridgeHandler().notebookTypePrefs == NotebookTypePrefs(font: "serif", size: "medium"))
    }

    @Test func theMenusFollowWhatTheReportPosts() {
        let bridge = BridgeHandler()
        bridge.handleMessage(post())
        #expect(bridge.notebookTypePrefs == NotebookTypePrefs(font: "sans", size: "large"))
    }

    @Test func aValueTheReportCouldNotHaveSentChangesNothing() {
        let bridge = BridgeHandler()
        bridge.handleMessage(post(font: "comic"))
        bridge.handleMessage(post(size: 21))
        bridge.handleMessage(["type": "notebook-type-prefs", "font": "sans"])
        #expect(bridge.notebookTypePrefs == .standard)
    }

    @Test func aNewWebViewStartsFromTheDefaultsAgain() {
        let bridge = BridgeHandler()
        bridge.handleMessage(post())
        bridge.reset()
        #expect(bridge.notebookTypePrefs == .standard)
    }

    @Test func bothChoicesAreKeptAcrossAQuit() {
        #expect(BridgeHandler.isReportPrefKey("bn-notebook-font"))
        #expect(BridgeHandler.isReportPrefKey("bn-notebook-size"))
    }
}
