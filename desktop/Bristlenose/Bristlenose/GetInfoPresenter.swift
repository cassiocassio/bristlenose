import AppKit
import Combine
import SwiftUI

/// Resizes between tabs a little slower than AppKit's default, which read
/// as almost too fast for a change this size (owner, 5 Dec 2026).
final class GetInfoWindow: NSWindow {
    override func animationResizeTime(_ newFrame: NSRect) -> TimeInterval {
        super.animationResizeTime(newFrame) * 1.5
    }
}

/// Presents Get Info: a popover beside the study's row that the researcher can
/// drag off into its own window, as Calendar's event popovers detach
/// (`NSPopoverDelegate.popoverShouldDetach` / `detachableWindow(for:)`).
///
/// - The popover opens from the row's trailing edge (`.maxX`), so it lies over
///   the main window and never covers the other studies. It keeps one height
///   across its tabs (`GetInfoModel.popoverPaneHeight`): a `.maxX` popover
///   re-centres on its arrow when its height changes (measured 4 Dec 2026).
/// - The detached window is an ordinary window, one per study, titled
///   "{name} Info". It stays on its study, not the selection. Only its Project
///   tab resizes, and only in height (the Files list takes it); Usage and
///   Performance are their natural size.
/// - Popover and window draw one `GetInfoModel`, so detaching keeps the tab.
///
/// Spec: `docs/mockups/project-get-info.html`; plan: `docs/design-project-get-info.md`.
@MainActor
final class GetInfoPresenter: NSObject, NSPopoverDelegate, NSWindowDelegate {
    static let shared = GetInfoPresenter()

    private(set) var popover: NSPopover?   // read by the tear-off test
    /// Transient in the app. The tear-off test, whose host is never the
    /// active app, sets `.applicationDefined` so the popover waits for it.
    var popoverBehavior: NSPopover.Behavior = .transient
    private var popoverModel: GetInfoModel?
    private var i18n: I18n?
    private final class Entry {
        let window: NSWindow
        let model: GetInfoModel
        let host: NSHostingController<AnyView>
        var watch: AnyCancellable?
        /// The Project tab's content height as the researcher left it, restored
        /// when they come back to Project (Usage and Performance are fixed).
        var projectHeight: CGFloat?
        /// Ties the content's foot to the window's, on Project only, where
        /// the Files list takes the window's height. Elsewhere the content is
        /// its own height, top-aligned, and the window moves to it.
        let foot: NSLayoutConstraint
        init(window: NSWindow, model: GetInfoModel, host: NSHostingController<AnyView>, foot: NSLayoutConstraint) {
            self.window = window; self.model = model; self.host = host; self.foot = foot
        }
    }
    private var windows: [UUID: Entry] = [:]

    /// Show Get Info for `project`, anchored to `rect` in `view`. Asked again
    /// for a study whose popover or window is open, it closes it: Get Info
    /// toggles, as Finder's does (owner, 5 Dec 2026). With no visible row to
    /// anchor to (collapsed sidebar, scrolled away) it opens as a window.
    func show(project: Project, anchor rect: NSRect, of view: NSView, i18n: I18n,
              configure: (GetInfoModel) -> Void) {
        if windows[project.id] != nil || (popoverModel?.project.id == project.id && popover?.isShown == true) {
            close(projectID: project.id)
            return
        }
        // The old popover's `popoverDidClose` arrives after its fade, when
        // `popover` is the new one, and is ignored: stop its model here.
        popoverModel?.stop()
        popoverModel = nil
        popover?.close()
        let model = GetInfoModel(project: project)
        configure(model)
        model.onGone = { [weak self] in self?.close(projectID: project.id) }
        self.i18n = i18n
        guard !rect.isEmpty, view.window != nil, view.visibleRect.intersects(rect) else {
            openWindow(model: model, i18n: i18n, contentSize: nil)
            return
        }
        let host = NSHostingController(rootView: GetInfoView(model: model).environmentObject(i18n))
        host.sizingOptions = .preferredContentSize
        let p = NSPopover()
        p.behavior = popoverBehavior
        p.animates = !NSWorkspace.shared.accessibilityDisplayShouldReduceMotion
        p.delegate = self
        p.contentViewController = host
        popover = p
        popoverModel = model
        model.start()
        p.show(relativeTo: rect, of: view, preferredEdge: .maxX)
    }

    /// Close any window and popover for a study that has left the sidebar.
    func close(projectID: UUID) {
        if popoverModel?.project.id == projectID { popover?.close() }
        windows[projectID]?.window.close()
    }

    // MARK: NSPopoverDelegate

    func popoverShouldDetach(_ popover: NSPopover) -> Bool { true }

    /// Our own window rather than AppKit's, for the title, the buttons and the
    /// resize rules. AppKit does not move the popover's content controller, so
    /// the window gets a new one drawing the same model.
    func detachableWindow(for popover: NSPopover) -> NSWindow? {
        guard popover === self.popover, let model = popoverModel, let i18n else { return nil }
        popoverModel = nil   // the window owns it now; popoverDidClose must not stop it
        return makeWindow(model: model, i18n: i18n, contentSize: popover.contentSize)
    }

    func popoverDidClose(_ notification: Notification) {
        // A popover closed by a newer `show` reports late (after its fade):
        // it must not stop the newer one.
        guard (notification.object as? NSPopover) === popover else { return }
        popoverModel?.stop()
        popoverModel = nil
        popover = nil
    }

    // MARK: The window

    private func openWindow(model: GetInfoModel, i18n: I18n, contentSize: NSSize?) {
        let w = makeWindow(model: model, i18n: i18n, contentSize: contentSize)
        w.center()
        w.makeKeyAndOrderFront(nil)
    }

    private func makeWindow(model: GetInfoModel, i18n: I18n, contentSize: NSSize?) -> NSWindow {
        model.start()
        let fromPopover = contentSize != nil
        let host = NSHostingController(rootView: AnyView(GetInfoWindowRoot(model: model).environmentObject(i18n)))
        // The hosting view sits in a container, never as the window's content
        // view: as the content view, SwiftUI sizes the window to each new tab
        // itself, in one step, before `fit` can animate (the jump growing to
        // Project, measured 5 Dec 2026). In a container it is only its own
        // size, and the window's size is ours.
        host.sizingOptions = [.intrinsicContentSize]
        let view = host.view
        view.translatesAutoresizingMaskIntoConstraints = false
        view.setContentHuggingPriority(.defaultLow, for: .vertical)
        view.setContentCompressionResistancePriority(.defaultLow, for: .vertical)
        // The popover's glass, under a window-background fill that a tear-off
        // fades in over `GetInfoView.tearOffFade`, so the change of kind (a
        // glance becomes a window kept open) is seen, not jumped. Both cover
        // the title bar too (full-size content), and the fill shows under the
        // content while the frame moves between tabs. Once the fill is opaque
        // the glass goes and the window turns opaque: left in place, the blur
        // went on sampling the desktop under a window that showed none of it
        // (review, 5 Dec 2026). A window opened straight from the menu has no
        // popover to fade from, so it never gets the glass.
        let size = contentSize ?? view.fittingSize
        let container = NSView(frame: NSRect(origin: .zero, size: size))
        let glass: NSVisualEffectView? = fromPopover ? NSVisualEffectView(frame: container.bounds) : nil
        if let glass {
            glass.material = .popover
            glass.blendingMode = .behindWindow
            glass.state = .active
            glass.autoresizingMask = [.width, .height]
            container.addSubview(glass)
        }
        let fill = NSBox(frame: container.bounds)
        fill.boxType = .custom
        fill.borderWidth = 0
        fill.fillColor = .windowBackgroundColor
        fill.autoresizingMask = [.width, .height]
        fill.alphaValue = fromPopover ? 0 : 1
        container.addSubview(fill)
        container.addSubview(view)
        let root = NSViewController()
        root.view = container
        root.addChild(host)
        let w = GetInfoWindow(contentRect: NSRect(origin: .zero, size: size),
                         styleMask: [.titled, .closable, .miniaturizable, .resizable, .fullSizeContentView],
                         backing: .buffered, defer: false)
        w.titlebarAppearsTransparent = true
        w.contentViewController = root
        let top = (w.contentLayoutGuide as? NSLayoutGuide)?.topAnchor ?? container.topAnchor
        let foot = view.bottomAnchor.constraint(equalTo: container.bottomAnchor)
        NSLayoutConstraint.activate([
            view.topAnchor.constraint(equalTo: top),
            view.leadingAnchor.constraint(equalTo: container.leadingAnchor),
            view.trailingAnchor.constraint(equalTo: container.trailingAnchor),
        ])
        foot.isActive = model.tab == .project
        // The popover's content plus the title bar the window adds above it.
        w.setFrame(Self.frame(for: size, in: w), display: false)
        if let glass {
            w.isOpaque = false
            w.backgroundColor = .clear
            let settle = { [weak w] in
                fill.alphaValue = 1
                glass.removeFromSuperview()
                w?.backgroundColor = .windowBackgroundColor
                w?.isOpaque = true
            }
            DispatchQueue.main.async {
                if NSWorkspace.shared.accessibilityDisplayShouldReduceMotion { settle(); return }
                NSAnimationContext.runAnimationGroup({ ctx in
                    ctx.duration = GetInfoView.tearOffFade
                    ctx.timingFunction = CAMediaTimingFunction(name: .easeOut)
                    fill.animator().alphaValue = 1
                }, completionHandler: settle)
                // A backstop: under a full test suite's load the completion handler
                // was seen not to run at all (red twice, 20 Dec 2026, green alone),
                // which leaves the blur sampling the desktop for good. `settle` is
                // idempotent, so whichever comes second does nothing new.
                DispatchQueue.main.asyncAfter(deadline: .now() + GetInfoView.tearOffFade + 0.3, execute: settle)
            }
        }
        w.title = i18n.t("desktop.getInfo.windowTitle", ["name": model.project.name])
        w.isReleasedWhenClosed = false
        w.delegate = self
        w.tabbingMode = .disallowed
        // An info window, not a workspace: no full screen (Finder's Get Info
        // has none). Resizable and unbounded, AppKit would offer it.
        w.collectionBehavior.insert(.fullScreenNone)
        // Not reopened at relaunch: it is a glance kept open, not a document.
        w.isRestorable = false
        let entry = Entry(window: w, model: model, host: host, foot: foot)
        // Each tab change fits the window to the tab, keeping its top edge.
        // The other tabs are as tall as Project's pane (`windowPaneHeight`),
        // so in practice the window stays put, as the popover does; only a
        // tab taller than Project moves it. Project returns to the height it
        // was left at. Zoom means "fit the content" on the Mac, so
        // it is offered only where the content has a height to fit (Project).
        // Skips the value it is subscribed with: the window starts at the
        // popover's size (or its own fitting size), and AppKit is still
        // animating the popover into it when a detach makes it.
        Self.setResizable(entry.window, model.tab == .project)
        let tabs = model.$tab.dropFirst().sink { [weak self, weak entry] tab in
            // Leaving Project, free the content's foot at once (this runs as
            // the tab is set, before SwiftUI draws the new tab): the shorter
            // tab then sits at the top while the window moves up to it.
            if tab != .project { entry?.foot.isActive = false }
            DispatchQueue.main.async {
                guard let self, let entry else { return }
                Self.setResizable(entry.window, tab == .project)
                self.fit(entry, tab: tab, height: tab == .project ? entry.projectHeight : nil)
            }
        }
        let title = model.$project.map(\.name).removeDuplicates().sink { [weak w, weak i18n] name in
            guard let i18n else { return }
            w?.title = i18n.t("desktop.getInfo.windowTitle", ["name": name])
        }
        // The width follows the content too when no tab changes: a language
        // switched live, or new figures, can widen the Usage table, which sets
        // every tab's width (German, 5 Dec 2026: 422 pt in a 412 pt pane).
        let widen = Publishers.Merge(i18n.$locale.dropFirst().map { _ in () }, model.$data.dropFirst().map { _ in () })
            .sink { [weak self, weak entry] in
                DispatchQueue.main.async {
                    guard let self, let entry else { return }
                    self.fitWidth(entry)
                }
            }
        entry.watch = AnyCancellable { tabs.cancel(); title.cancel(); widen.cancel() }
        windows[model.project.id] = entry
        // A tear-off starts at the popover's size, which is its tallest tab's
        // (a popover keeps one height): fit the tab in front once the window
        // is up, or a shorter tab sits in a well (5 Dec 2026). Not a pin to
        // the top: a flexible root has no natural height, and the content
        // then slid under the title bar while the window moved.
        DispatchQueue.main.async { [weak self, weak entry] in
            guard let self, let entry else { return }
            self.fit(entry, tab: model.tab, height: model.tab == .project ? entry.projectHeight : nil)
        }
        return w
    }

    /// Only Project's height has anything to give (the Files list), so only
    /// Project is resizable: elsewhere the edges would offer a drag that does
    /// nothing. Zoom goes with it.
    private static func setResizable(_ w: NSWindow, _ on: Bool) {
        if on { w.styleMask.insert(.resizable) } else { w.styleMask.remove(.resizable) }
        w.standardWindowButton(.zoomButton)?.isEnabled = on
    }

    /// Size the window's content to the tab, keeping the top edge where it is.
    private func fit(_ entry: Entry, tab: GetInfoModel.Tab, height: CGFloat?, attempt: Int = 0) {
        // A retry from an earlier switch must not size the window for a tab
        // the researcher has since left.
        guard entry.model.tab == tab else { return }
        // Lay the new tab out first: read before, the size is the old tab's
        // or half-built, and the window animates to it and then gets shoved
        // to the new tab's minimum (the jerk on every switch, 5 Dec 2026).
        entry.host.view.layoutSubtreeIfNeeded()
        let ideal = entry.host.view.fittingSize
        // While the tab view swaps panes the fitting size can read zero
        // (measured: the window went to 0 x 32, the collapse in the owner's
        // recording). Never size to that: measure again next turn.
        guard ideal.width >= 100, ideal.height >= 100 else {
            if attempt < 10 {
                DispatchQueue.main.async { [weak self, weak entry] in
                    guard let self, let entry else { return }
                    self.fit(entry, tab: tab, height: height, attempt: attempt + 1)
                }
            }
            return
        }
        // Not capped by `deepest`: that is the current frame, the old tab's,
        // and would stop the window growing to a taller one. The drag's cap
        // is `windowWillResize`.
        var frame = Self.frame(for: NSSize(width: ideal.width, height: height ?? ideal.height), in: entry.window)
        frame.origin = NSPoint(x: entry.window.frame.minX, y: entry.window.frame.maxY - frame.height)
        // An animated `setFrame` returns when the animation has finished.
        entry.window.setFrame(frame, display: true,
                              animate: entry.window.isVisible && !NSWorkspace.shared.accessibilityDisplayShouldReduceMotion)
        // On Project, once the window has reached it, the Files list takes
        // the window's height (the drag, zoom, a returning height).
        entry.foot.isActive = tab == .project
    }

    /// Match the window's width to the content's, keeping its height and
    /// top edge.
    private func fitWidth(_ entry: Entry) {
        entry.host.view.layoutSubtreeIfNeeded()
        let width = entry.host.view.fittingSize.width
        guard width >= 100, abs(width - entry.window.frame.width) > 0.5 else { return }
        var frame = entry.window.frame
        frame.size.width = width
        entry.window.setFrame(frame, display: true)
    }

    /// The window frame for SwiftUI content of `size`. The content runs under
    /// the title bar (`.fullSizeContentView`), so `frameRect(forContentRect:)`
    /// no longer adds it, while SwiftUI's size leaves the title bar's safe
    /// area out: add the title bar's height as the window has it.
    static func frame(for size: NSSize, in window: NSWindow) -> NSRect {
        let titleBar = window.frame.height - window.contentLayoutRect.height
        return NSRect(x: 0, y: 0, width: size.width, height: size.height + titleBar)
    }

    private func entry(for window: NSWindow?) -> Entry? {
        windows.values.first { $0.window === window }
    }

    func windowDidEndLiveResize(_ notification: Notification) {
        guard let e = entry(for: notification.object as? NSWindow), e.model.tab == .project else { return }
        e.projectHeight = e.window.contentLayoutRect.height
    }

    /// The window's largest frame on the current tab: its natural size, and
    /// on Project as deep as every recording showing (what zoom fits to).
    /// Measured from the window itself: the current frame, and on Project
    /// plus whatever of the Files list is scrolled out of sight.
    private func deepest(_ e: Entry) -> NSSize? {
        let f = e.window.frame.size
        return NSSize(width: f.width, height: f.height + (e.model.tab == .project ? e.model.filesHidden : 0))
    }

    /// The drag: height only, from the Files list at three rows to every
    /// recording showing. Measured at the drag, from the window and the list.
    func windowWillResize(_ sender: NSWindow, to frameSize: NSSize) -> NSSize {
        guard let e = entry(for: sender), let deepest = deepest(e) else { return frameSize }
        let least = sender.frame.height - (e.model.tab == .project ? e.model.filesSpare : 0)
        return NSSize(width: deepest.width, height: min(max(frameSize.height, least), deepest.height))
    }


    /// A zoom, in or back out, is kept as Project's height, as a drag is:
    /// AppKit asks here in both directions (owner, 5 Dec 2026).
    func windowShouldZoom(_ window: NSWindow, toFrame newFrame: NSRect) -> Bool {
        if let e = entry(for: window), e.model.tab == .project {
            e.projectHeight = newFrame.height - (window.frame.height - window.contentLayoutRect.height)
        }
        return true
    }

    /// Zoom on the Project tab: tall enough for every recording, or the
    /// screen's height if that comes first (AppKit clips to `defaultFrame`).
    func windowWillUseStandardFrame(_ window: NSWindow, defaultFrame newFrame: NSRect) -> NSRect {
        guard let e = entry(for: window), e.model.tab == .project, let deepest = deepest(e) else { return window.frame }
        var frame = NSRect(origin: .zero, size: deepest)
        frame.size.height = min(frame.height, newFrame.height)
        frame.origin = NSPoint(x: window.frame.minX, y: max(newFrame.minY, window.frame.maxY - frame.height))
        return frame
    }

    func windowWillClose(_ notification: Notification) {
        guard let e = entry(for: notification.object as? NSWindow) else { return }
        e.model.stop()
        e.watch?.cancel()
        windows[e.model.project.id] = nil
    }
}
