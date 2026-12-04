import AppKit
import Testing
import WebKit
@testable import Bristlenose

/// Closing a window with notebook writing not yet saved (docs/design-notebook.md
/// §4.5). The guard must change nothing for an ordinary close, hold one that
/// would lose writing until it is saved or the researcher says so, and leave
/// SwiftUI's own delegate hearing everything else.
@MainActor
struct NotebookCloseGuardTests {
    /// SwiftUI's delegate, as far as these tests need it.
    final class Theirs: NSObject, NSWindowDelegate {
        var askedToClose = 0
        var resized = 0
        func windowShouldClose(_ sender: NSWindow) -> Bool {
            askedToClose += 1
            return true
        }
        func windowDidResize(_ notification: Notification) { resized += 1 }
    }

    private func window() -> NSWindow {
        let w = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 200, height: 100),
                         styleMask: [.titled, .closable], backing: .buffered, defer: true)
        w.isReleasedWhenClosed = false
        return w
    }

    private func settle() async {
        for _ in 0..<20 { await Task.yield() }
        try? await Task.sleep(for: .milliseconds(50))
    }

    @Test func anOrdinaryCloseGoesStraightThrough() {
        let theirs = Theirs()
        let w = window()
        let closeGuard = NotebookCloseGuard(inner: theirs, isUnsaved: { false },
                                            flush: { Issue.record("flushed"); return true },
                                            confirm: { Issue.record("asked"); return true })
        w.delegate = closeGuard
        #expect(closeGuard.windowShouldClose(w) == true)
        #expect(theirs.askedToClose == 1)
    }

    @Test func unsavedWritingIsSavedBeforeTheWindowCloses() async {
        let theirs = Theirs()
        let w = window()
        w.orderFront(nil)
        var flushed = false
        let closeGuard = NotebookCloseGuard(inner: theirs, isUnsaved: { true },
                                            flush: { flushed = true; return true },
                                            confirm: { Issue.record("asked"); return true })
        w.delegate = closeGuard
        #expect(closeGuard.windowShouldClose(w) == false) // held for the save
        await settle()
        #expect(flushed)
        #expect(!w.isVisible) // then closed, SwiftUI asked once, on the way out
        #expect(theirs.askedToClose == 1)
    }

    @Test func aSaveThatFailsAsksAndCancelKeepsTheWindow() async {
        let theirs = Theirs()
        let w = window()
        w.orderFront(nil)
        var asked = false
        let closeGuard = NotebookCloseGuard(inner: theirs, isUnsaved: { true },
                                            flush: { false }, confirm: { asked = true; return false })
        w.delegate = closeGuard
        #expect(closeGuard.windowShouldClose(w) == false)
        await settle()
        #expect(asked)
        #expect(w.isVisible)
        #expect(theirs.askedToClose == 0)
        w.close()
    }

    @Test func swiftUIsDelegateStillHearsEverythingElse() {
        let theirs = Theirs()
        let w = window()
        let closeGuard = NotebookCloseGuard(inner: theirs, isUnsaved: { false }, flush: { true }, confirm: { true })
        w.delegate = closeGuard
        #expect(closeGuard.responds(to: #selector(NSWindowDelegate.windowDidResize(_:))))
        w.delegate?.windowDidResize?(Notification(name: NSWindow.didResizeNotification, object: w))
        #expect(theirs.resized == 1)
        #expect(!closeGuard.responds(to: #selector(NSWindowDelegate.windowDidMiniaturize(_:))))
    }

    @Test func installStandsInFrontOfSwiftUIsDelegateAndHandsItBackOnClose() {
        let theirs = Theirs()
        let w = window()
        w.delegate = theirs
        let page = WKWebView(frame: .zero)
        NotebookCloseGuard.install(on: w, page: page, isUnsaved: { false })
        let first = w.delegate
        #expect(first is NotebookCloseGuard)
        NotebookCloseGuard.install(on: w, page: page, isUnsaved: { false })
        #expect(w.delegate === first) // once per window
        w.orderFront(nil)
        w.performClose(nil)
        #expect(!w.isVisible)
        #expect(theirs.askedToClose == 1)
        #expect(w.delegate === theirs) // handed back: nothing left pointing at a gone guard
    }

    @Test func oneHeldCloseAtATime() async {
        let w = window()
        w.orderFront(nil)
        var flushes = 0
        let closeGuard = NotebookCloseGuard(inner: Theirs(), isUnsaved: { true },
                                            flush: { flushes += 1; return false }, confirm: { false })
        w.delegate = closeGuard
        #expect(closeGuard.windowShouldClose(w) == false)
        #expect(closeGuard.windowShouldClose(w) == false) // a second ⌘W while held
        await settle()
        #expect(flushes == 1)
        #expect(!closeGuard.holding)
        w.close()
    }

    @Test func aCloseThatNeverReachesTheGuardDoesNotWaveTheNextThrough() async {
        // No close button: performClose beeps and never asks the delegate.
        let w = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 200, height: 100),
                         styleMask: [.titled], backing: .buffered, defer: true)
        w.isReleasedWhenClosed = false
        w.orderFront(nil)
        var flushes = 0
        let closeGuard = NotebookCloseGuard(inner: Theirs(), isUnsaved: { true },
                                            flush: { flushes += 1; return true }, confirm: { true })
        w.delegate = closeGuard
        _ = closeGuard.windowShouldClose(w)
        await settle()
        #expect(closeGuard.windowShouldClose(w) == false) // held again, not let through
        await settle()
        #expect(flushes == 2)
        w.close()
    }
}
