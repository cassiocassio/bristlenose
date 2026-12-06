import Foundation
import Testing
@testable import Bristlenose

/// Format ▸ Move Block Up and Down grey where they would move nothing
/// (accessibility review, 6 Dec 2026). The notebook page posts
/// `notebook-move-state` (`notebookBridge.ts`, `postNotebookMoveState`); the
/// menu reads `notebookCanMoveUp` and `notebookCanMoveDown`.
@MainActor
struct NotebookMoveStateTests {

    /// The page's word sets each item: at the top only Down acts, at the bottom only Up.
    @Test func theMessageSetsEachItem() {
        let bridge = BridgeHandler()
        bridge.handleMessage(["type": "notebook-move-state", "canMoveUp": false, "canMoveDown": true])
        #expect(bridge.notebookCanMoveUp == false)
        #expect(bridge.notebookCanMoveDown == true)
        bridge.handleMessage(["type": "notebook-move-state", "canMoveUp": true, "canMoveDown": false])
        #expect(bridge.notebookCanMoveUp == true)
        #expect(bridge.notebookCanMoveDown == false)
    }

    /// A message missing a field greys that item rather than leaving it lit.
    @Test func aMissingFieldGreys() {
        let bridge = BridgeHandler()
        bridge.handleMessage(["type": "notebook-move-state", "canMoveUp": true, "canMoveDown": true])
        bridge.handleMessage(["type": "notebook-move-state"])
        #expect(bridge.notebookCanMoveUp == false)
        #expect(bridge.notebookCanMoveDown == false)
    }

    /// Another project opening greys both, as it does Undo, until its page speaks.
    @Test func resetGreysBoth() {
        let bridge = BridgeHandler()
        bridge.handleMessage(["type": "notebook-move-state", "canMoveUp": true, "canMoveDown": true])
        bridge.reset()
        #expect(bridge.notebookCanMoveUp == false)
        #expect(bridge.notebookCanMoveDown == false)
    }
}
