import AppKit
import Foundation
import Testing
@testable import Bristlenose

/// Edit ▸ Copy as Markdown and the block menu's row (owner, 8 Dec 2026;
/// docs/design-notebook.md §9.4). The page answers `copyAsMarkdown` with its
/// Markdown and says whether anything is selected (`notebook-copy-state`); the
/// app writes the pasteboard.
@Suite("Notebook Copy as Markdown")
@MainActor
struct NotebookCopyAsMarkdownTests {

    @Test func thePagesWordLightsTheItem() {
        let bridge = BridgeHandler()
        #expect(bridge.notebookCanCopy == false)
        bridge.handleMessage(["type": "notebook-copy-state", "canCopy": true])
        #expect(bridge.notebookCanCopy == true)
        bridge.handleMessage(["type": "notebook-copy-state", "canCopy": false])
        #expect(bridge.notebookCanCopy == false)
    }

    /// A message missing its field greys the item; another project opening greys it.
    @Test func aMissingFieldOrAResetGreys() {
        let bridge = BridgeHandler()
        bridge.handleMessage(["type": "notebook-copy-state", "canCopy": true])
        bridge.handleMessage(["type": "notebook-copy-state"])
        #expect(bridge.notebookCanCopy == false)
        bridge.handleMessage(["type": "notebook-copy-state", "canCopy": true])
        bridge.reset()
        #expect(bridge.notebookCanCopy == false)
    }

    @Test func theAnswerIsTheMarkdownOrNothing() {
        #expect(NotebookFormat.markdown(fromAnswer: ["markdown": "# Findings\n"]) == "# Findings\n")
        #expect(NotebookFormat.markdown(fromAnswer: ["markdown": ""]) == nil)
        #expect(NotebookFormat.markdown(fromAnswer: false) == nil)
        #expect(NotebookFormat.markdown(fromAnswer: ["html": "<p>x</p>", "text": "x"]) == nil)
    }

    /// Plain text, so it pastes as typed anywhere, and Markdown's own type.
    @Test func itWritesPlainTextAndTheMarkdownType() {
        let board = NSPasteboard(name: NSPasteboard.Name("bn-test-\(UUID().uuidString)"))
        defer { board.releaseGlobally() }
        board.setString("before", forType: .html)
        NotebookFormat.writeMarkdown("> [00:12] “Found it” — p1\n", to: board)
        #expect(board.string(forType: .string) == "> [00:12] “Found it” — p1\n")
        #expect(board.string(forType: NSPasteboard.PasteboardType("net.daringfireball.markdown"))
                == "> [00:12] “Found it” — p1\n")
        #expect(board.string(forType: .html) == nil) // what was there is gone
    }
}
