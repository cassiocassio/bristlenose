import Foundation
import Testing
@testable import Bristlenose

/// The rail's Notebook row gulps when something from another lens goes into
/// the notebook (owner, 8 Dec 2026). The page posts `notebook-added` once per
/// add (`notebookBridge.ts`, `postNotebookAdded`); the row plays on each change
/// of `notebookAddedCount` (`LensRail.swift`).
@MainActor
struct NotebookAddedTests {

    /// Each add is one change, so two adds in a row are two gulps.
    @Test func eachAddIsOneChange() {
        let bridge = BridgeHandler()
        let before = bridge.notebookAddedCount
        bridge.handleMessage(["type": "notebook-added"])
        #expect(bridge.notebookAddedCount == before + 1)
        bridge.handleMessage(["type": "notebook-added"])
        #expect(bridge.notebookAddedCount == before + 2)
    }

    /// The notebook's other messages (the menu's state, a save) are not adds.
    @Test func otherNotebookMessagesAreNotAdds() {
        let bridge = BridgeHandler()
        let before = bridge.notebookAddedCount
        bridge.handleMessage(["type": "notebook-action-state", "removes": true, "focusedIn": true])
        bridge.handleMessage(["type": "notebook-save-state", "unsaved": false])
        #expect(bridge.notebookAddedCount == before)
    }

    /// Another project opening clears the window's state but must not gulp:
    /// the count is left alone, since a change of it is the signal.
    @Test func resetIsNotAnAdd() {
        let bridge = BridgeHandler()
        bridge.handleMessage(["type": "notebook-added"])
        let before = bridge.notebookAddedCount
        bridge.reset()
        #expect(bridge.notebookAddedCount == before)
    }
}
