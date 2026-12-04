import AppKit
import OSLog
import WebKit

/// Closing a window (⌘W, the red button) with notebook writing not yet saved
/// (docs/design-notebook.md §4.5; ⌘Q is `NotebookQuitFlush`).
///
/// **It changes nothing unless the notebook may have unsaved text**: the page
/// says it has (`notebook-save-state`, the same answer ⌘Q's flush gives), or
/// the window is on the Notebook lens, where the last keystroke can beat that
/// message. Every other close goes straight through. Only then is the close held: the page saves
/// (at most `timeout`), and the window closes, or, if the save couldn't be
/// made, an alert asks first ("Close Anyway" / Cancel; no default button, by
/// the house rule: Return must not lose the writing).
///
/// **How it sits in the window.** SwiftUI owns the window's delegate, and
/// `windowShouldClose` is only asked of the delegate, so the guard stands in
/// front of SwiftUI's and hands every other message on to it
/// (`forwardingTarget(for:)`, `responds(to:)`). If SwiftUI sets a delegate of
/// its own later, the guard simply stops being asked: closing is as before.
/// When the window closes it hands the delegate back, so nothing is left
/// pointing at a delegate SwiftUI has let go (review: AppKit then sent a
/// notification the guard could no longer pass on, and crashed).
@MainActor
final class NotebookCloseGuard: NSObject, NSWindowDelegate {
    private static let log = Logger(subsystem: "app.bristlenose", category: "notebook")
    /// Windows keep their delegate weakly: the guards are kept here.
    private static let guards = NSMapTable<NSWindow, NotebookCloseGuard>.weakToStrongObjects()

    /// SwiftUI's delegate, asked everything else and asked last.
    private(set) weak var inner: NSWindowDelegate?
    private var isUnsaved: () -> Bool
    private var flush: () async -> Bool
    private let confirm: () -> Bool
    /// Set for the one close the guard itself makes.
    private var letThrough = false
    /// A close is held for the save: another ⌘W meanwhile adds nothing.
    private(set) var holding = false

    init(inner: NSWindowDelegate?, isUnsaved: @escaping () -> Bool,
         flush: @escaping () async -> Bool, confirm: @escaping () -> Bool) {
        self.inner = inner
        self.isUnsaved = isUnsaved
        self.flush = flush
        self.confirm = confirm
    }

    /// Stand in front of `window`'s delegate for this report page. Once per
    /// window; a second call only points the guard at the newer page.
    static func install(on window: NSWindow, page: WKWebView, isUnsaved: @escaping () -> Bool) {
        let flush: () async -> Bool = { [weak page] in
            guard let page else { return true }
            return await NotebookQuitFlush.flush(page, timeout: .seconds(2))
        }
        if let existing = guards.object(forKey: window), window.delegate === existing {
            existing.isUnsaved = isUnsaved
            existing.flush = flush
            return
        }
        let closeGuard = NotebookCloseGuard(inner: window.delegate, isUnsaved: isUnsaved,
                                            flush: flush, confirm: confirmCloseAnyway)
        guards.setObject(closeGuard, forKey: window)
        window.delegate = closeGuard
    }

    // MARK: Standing in front of SwiftUI's delegate

    override func responds(to selector: Selector!) -> Bool {
        super.responds(to: selector) || (inner?.responds(to: selector) ?? false)
    }

    override func forwardingTarget(for selector: Selector!) -> Any? {
        if let inner, inner.responds(to: selector) { return inner }
        return super.forwardingTarget(for: selector)
    }

    // MARK: The close

    func windowShouldClose(_ sender: NSWindow) -> Bool {
        let theirs = { [inner] in inner?.windowShouldClose?(sender) ?? true }
        if letThrough {
            letThrough = false
            return theirs()
        }
        if holding { return false }
        guard isUnsaved() else { return theirs() }
        holding = true
        Task { @MainActor [weak self, weak sender] in
            guard let self else { return }
            let saved = await self.flush()
            // The window may have gone meanwhile: never keep it alive across the save.
            guard sender != nil else {
                self.holding = false
                return
            }
            if !saved {
                Self.log.notice("notebook not saved at window close; asking")
                guard self.confirm() else {
                    self.holding = false
                    return
                }
            }
            self.holding = false
            self.letThrough = true
            sender?.performClose(nil)
            // performClose asks at once; if it didn't (a sheet up, no close
            // button), the next close must not be waved through.
            self.letThrough = false
        }
        return false
    }

    /// Pass the close on, then hand the delegate back to SwiftUI's own.
    func windowWillClose(_ notification: Notification) {
        inner?.windowWillClose?(notification)
        guard let window = notification.object as? NSWindow, window.delegate === self else { return }
        window.delegate = inner
        Self.guards.removeObject(forKey: window)
    }

    /// Asked when the notebook couldn't be saved: true to close anyway.
    static var i18n: I18n?
    static func confirmCloseAnyway() -> Bool {
        let t = { (key: String) in i18n?.t(key) ?? key }
        let alert = NSAlert()
        alert.messageText = t("notebook.quit.message")
        alert.informativeText = t("notebook.close.detail")
        alert.addButton(withTitle: t("notebook.close.closeAnyway"))
        alert.addButton(withTitle: t("common.buttons.cancel"))
        alert.buttons[0].keyEquivalent = ""
        alert.buttons[1].keyEquivalent = "\u{1b}"
        return alert.runModal() == .alertFirstButtonReturn
    }
}
