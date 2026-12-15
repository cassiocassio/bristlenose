import AppKit
import os
import SwiftUI

// MARK: - Welcome window (Model 2, design-welcome-screen.md, 3 Oct 2026)
//
// Welcome is its own ordinary, resizable macOS window — one for the whole app,
// not one per main window. It opens at launch when the researcher has left
// "Show Welcome when Bristlenose opens" ticked, and from Help ▸ Welcome to
// Bristlenose at any time. Nothing else summons it: a cleared selection in a
// main window shows that window's drop card, not Welcome.
//
// It is help, so it lives in Help and nowhere else — the scene is
// `.commandsRemoved()` so SwiftUI does not add its own Window-menu opener. It
// still appears in the Window menu's list of open windows, because it is a real
// window.

enum WelcomeWindow {
    /// The `Window` scene id `openWindow(id:)` targets.
    static let id = "welcome"

    /// The one setting behind the footer checkbox and its Settings ▸ Appearance
    /// mirror. Absent means ticked: a fresh install shows Welcome.
    static let showOnLaunchKey = "showWelcomeOnLaunch"

    /// The window's frame name. AppKit writes the frame here on every move and
    /// resize, and reads it back on the next open — so after the first open the
    /// window comes back exactly where the researcher left it. Versioned with the
    /// natural size: if `WelcomeSpiralLayout.naturalWidth` moves, bump it, or a
    /// saved frame from the old size fights the new limits.
    static let frameAutosaveName = "BristlenoseWelcomeWindow.v1"

    /// Content width at the spiral's natural size: the spiral plus 20 pt margins.
    static let naturalContentWidth = WelcomeSpiralLayout.naturalWidth + 40
    /// Narrowest content width: the Scientific background cell plus margins.
    static let minimumContentWidth = WelcomeSpiralLayout.minimumWidth + 40
    /// Below this content width the spiral stacks (Study tools on top); at or above
    /// it, the spiral narrows with the window. Set by eye on a real window, 3 Oct
    /// 2026: at ~600 pt the spiral is still legible, and stacking any earlier gave
    /// a window barely narrower than natural a Study tools cell as tall as it was
    /// wide, mostly empty.
    static let stackBelowContentWidth: CGFloat = 600

    /// Whether a window of this content width shows the stacked arrangement.
    static func stacks(atContentWidth width: CGFloat) -> Bool {
        width < stackBelowContentWidth
    }
    /// Opening height: margins, the spiral, and the footer checkbox — with a few
    /// points of slack over the footer's nominal 8 + checkbox + 16, so a taller
    /// control style or text size does not make the natural size scroll.
    static let naturalContentHeight = WelcomeSpiralLayout.naturalHeight + 40 + 48
    /// Tallest useful height: the stacked arrangement at the minimum width, with
    /// the same margins and footer. Caps the green button's zoom, which would
    /// otherwise stretch a narrow window into a tall empty one.
    static let maximumContentHeight = WelcomeSpiralLayout.stackedHeight(
        width: WelcomeSpiralLayout.minimumWidth,
        studyHeight: WelcomeSpiralLayout.naturalHeight * 1.5,
        scienceHeight: WelcomeSpiralLayout.naturalHeight * 1.5) + 40 + 48

    /// Whether this launch should open the window. Read once per launch.
    static var showsOnLaunch: Bool {
        UserDefaults.standard.object(forKey: showOnLaunchKey) as? Bool ?? true
    }
}

/// The Welcome window's content: the spiral, sized to its window, with the
/// frame-restoring accessor underneath.
struct WelcomeWindowContent: View {
    @EnvironmentObject private var news: NewsFetcher
    /// This window's news, taken once when it is first built and kept for its
    /// life: a fetch, a click or a passing `until` never changes slides under
    /// a reader. The next window asks again.
    @State private var snapshot: [NewsItem]?

    var body: some View {
        // Asked fresh while this window has no snapshot, so the time window,
        // the file's expiry and earlier clicks are judged now, not when the
        // cache was last loaded (which may have been days ago).
        let newsItems = snapshot ?? news.currentItems()
        WelcomeHomeView(newsItems: newsItems,
                        onNewsLink: { news.recordClick(on: $0) })
            .frame(minWidth: WelcomeWindow.minimumContentWidth,
                   idealWidth: WelcomeWindow.naturalContentWidth,
                   maxWidth: WelcomeWindow.naturalContentWidth,
                   minHeight: 320,
                   idealHeight: WelcomeWindow.naturalContentHeight,
                   maxHeight: WelcomeWindow.maximumContentHeight)
            .background(WelcomeWindowFrameAccessor())
            // Once per Welcome window shown (the scene rebuilds this view on
            // every open). Counted only while news is on and counts are a yes.
            .onAppear {
                if snapshot == nil { snapshot = newsItems }
                news.recordWelcomeShown()
            }
    }
}

/// Where Welcome opens. The very first open has nothing saved, so it is centred
/// over the main window at the spiral's natural size; every later open restores
/// what the researcher left, because it is their screen.
///
/// The decision is made BEFORE the window is shown, by the scene's
/// `defaultWindowPlacement` (`BristlenoseApp`). Until 2 Dec 2026 it was made one
/// runloop turn after the window appeared, so every launch drew Welcome at
/// SwiftUI's default spot and size and then jumped it to the remembered frame.
/// AppKit still owns the remembering: it writes the frame under
/// `WelcomeWindow.frameAutosaveName` on every move and resize, and this reads it.
enum WelcomeWindowPlacement {
    /// The defaults key AppKit writes for `WelcomeWindow.frameAutosaveName`.
    static let savedFrameKey = "NSWindow Frame " + WelcomeWindow.frameAutosaveName

    /// The window frame in AppKit's saved-frame string ("x y w h sx sy sw sh ":
    /// the window, then the screen it was saved on), or nil if it is not one.
    static func parseSavedFrame(_ string: String) -> NSRect? {
        let n = string.split(whereSeparator: \.isWhitespace).prefix(4).compactMap { Double($0) }
        guard n.count == 4, n[2] > 0, n[3] > 0 else { return nil }
        return NSRect(x: n[0], y: n[1], width: n[2], height: n[3])
    }

    /// The frame Welcome should open with, in AppKit screen coordinates (y up).
    /// A saved frame wins while enough of it is on a connected screen to grab the
    /// window by; otherwise the natural size, centred over `anchor` (the main
    /// window) and kept whole on that window's screen.
    static func targetFrame(saved: NSRect?, anchor: NSRect?,
                            visibleFrames: [NSRect], naturalSize: CGSize) -> NSRect {
        if let saved, visibleFrames.contains(where: {
            let shown = $0.intersection(saved)
            return shown.width >= 80 && shown.height >= 40
        }) {
            return saved
        }
        var frame = NSRect(origin: .zero, size: naturalSize)
        let centre = anchor.map { NSPoint(x: $0.midX, y: $0.midY) }
        let screen = centre.flatMap { c in visibleFrames.first { $0.contains(c) } } ?? visibleFrames.first
        guard let screen else { return frame }
        let c = centre ?? NSPoint(x: screen.midX, y: screen.midY)
        frame.origin = NSPoint(x: c.x - frame.width / 2, y: c.y - frame.height / 2)
        frame.origin.x = min(max(frame.minX, screen.minX), screen.maxX - frame.width)
        frame.origin.y = min(max(frame.minY, screen.minY), screen.maxY - frame.height)
        return frame
    }

    /// An AppKit frame as SwiftUI's `WindowPlacement` wants it: the top-left
    /// corner measured down from the top of the primary screen, and the size.
    static func placement(for frame: NSRect, primaryScreen: NSRect) -> (CGPoint, CGSize) {
        (CGPoint(x: frame.minX, y: primaryScreen.maxY - frame.maxY), frame.size)
    }

    /// The target for this open, from the saved frame, the screens and the main
    /// window as they are now. `excluding` is the Welcome window itself, once it
    /// exists, so it is never its own anchor.
    @MainActor static func currentTarget(excluding welcome: NSWindow? = nil) -> NSRect {
        let saved = UserDefaults.standard.string(forKey: savedFrameKey).flatMap(parseSavedFrame)
        let others = NSApp.orderedWindows.filter {
            $0 !== welcome && $0.isVisible && $0.styleMask.contains(.titled)
        }
        // The main scene's windows carry its id as their identifier prefix; if
        // that ever changes, the frontmost other titled window is the next best.
        let anchor = others.first { $0.identifier?.rawValue.hasPrefix("main") == true } ?? others.first
        return targetFrame(saved: saved, anchor: anchor?.frame,
                           visibleFrames: NSScreen.screens.map(\.visibleFrame),
                           naturalSize: CGSize(width: WelcomeWindow.naturalContentWidth,
                                               height: WelcomeWindow.naturalContentHeight))
    }

    /// What the scene's `defaultWindowPlacement` returns. Nil off the main
    /// thread (never seen; SwiftUI asks from the main thread), and then SwiftUI's
    /// own default stands and the accessor below puts the window right.
    static func currentPlacement() -> (CGPoint, CGSize)? {
        guard Thread.isMainThread else { return nil }
        return MainActor.assumeIsolated {
            guard let primary = NSScreen.screens.first else { return nil }
            return placement(for: currentTarget(), primaryScreen: primary.frame)
        }
    }
}

/// Keeps Welcome out of tab groups, takes over remembering its frame, and is
/// the safety net for its placement: if the window did not open where
/// `WelcomeWindowPlacement` meant it to, it is moved there (and logged, since
/// that is the jump this placement exists to prevent).
private struct WelcomeWindowFrameAccessor: NSViewRepresentable {
    func makeNSView(context: Context) -> NSView { FrameView() }
    func updateNSView(_ nsView: NSView, context: Context) {}

    private final class FrameView: NSView {
        private static let log = Logger(subsystem: "app.bristlenose", category: "welcome")

        override func viewDidMoveToWindow() {
            super.viewDidMoveToWindow()
            guard let window else { return }
            // One runloop turn later, once SwiftUI has finished placing and sizing
            // the window, so the check below sees where it really is.
            Task { @MainActor in Self.adopt(window) }
        }

        @MainActor private static func adopt(_ window: NSWindow) {
            // Welcome is not a document; it never joins a main window's tab group,
            // whatever "Prefer tabs" says.
            window.tabbingMode = .disallowed
            guard window.frameAutosaveName != WelcomeWindow.frameAutosaveName else { return }
            // Read the target BEFORE taking the autosave name: taking it may write
            // this window's current frame over the saved one.
            let target = WelcomeWindowPlacement.currentTarget(excluding: window)
            let off = max(abs(window.frame.minX - target.minX), abs(window.frame.maxY - target.maxY),
                          abs(window.frame.width - target.width), abs(window.frame.height - target.height))
            if off > 1 {
                log.notice("welcome placement missed: opened at \(NSStringFromRect(window.frame), privacy: .public), wanted \(NSStringFromRect(target), privacy: .public)")
                window.setFrame(target, display: true)
            }
            // False when another window still holds the name — then this one is
            // simply not remembered, which is harmless.
            _ = window.setFrameAutosaveName(WelcomeWindow.frameAutosaveName)
        }
    }
}
