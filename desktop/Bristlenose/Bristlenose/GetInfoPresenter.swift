import AppKit
import Combine
import SwiftUI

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

    private var popover: NSPopover?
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
        init(window: NSWindow, model: GetInfoModel, host: NSHostingController<AnyView>) {
            self.window = window; self.model = model; self.host = host
        }
    }
    private var windows: [UUID: Entry] = [:]

    /// Show Get Info for `project`, anchored to `rect` in `view`. A study whose
    /// window is open brings that window forward instead, as Finder does. With
    /// no visible row to anchor to (collapsed sidebar, scrolled away) it opens
    /// as a window directly.
    func show(project: Project, anchor rect: NSRect, of view: NSView, i18n: I18n,
              configure: (GetInfoModel) -> Void) {
        if let open = windows[project.id] {
            // Rebind: the sidebar that opened it may have gone with its window.
            configure(open.model)
            open.model.onGone = { [weak self] in self?.close(projectID: project.id) }
            open.window.makeKeyAndOrderFront(nil)
            return
        }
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
        p.behavior = .transient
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
        model.isWindow = true
        model.start()
        let host = NSHostingController(rootView: AnyView(GetInfoView(model: model).environmentObject(i18n)))
        // Min and max from SwiftUI: the Project tab's Files list may take any
        // height down to three rows; Usage and Performance are fixed, so their
        // minimum and maximum meet and the edge gives no resize cursor.
        host.sizingOptions = [.minSize, .maxSize]
        let w = NSWindow(contentRect: NSRect(origin: .zero, size: contentSize ?? host.view.fittingSize),
                         styleMask: [.titled, .closable, .miniaturizable, .resizable],
                         backing: .buffered, defer: false)
        w.contentViewController = host
        if let contentSize { w.setContentSize(contentSize) }
        w.title = i18n.t("desktop.getInfo.windowTitle", ["name": model.project.name])
        w.isReleasedWhenClosed = false
        w.delegate = self
        w.tabbingMode = .disallowed
        // Not reopened at relaunch: it is a glance kept open, not a document.
        w.isRestorable = false
        let entry = Entry(window: w, model: model, host: host)
        // Each tab change sizes the window to the tab, keeping its top edge, as
        // a Settings window does between its panes; Project returns to the
        // height it was left at. Zoom means "fit the content" on the Mac, so
        // it is offered only where the content has a height to fit (Project).
        let tabs = model.$tab.sink { [weak self, weak entry] tab in
            DispatchQueue.main.async {
                guard let self, let entry else { return }
                entry.window.standardWindowButton(.zoomButton)?.isEnabled = tab == .project
                self.fit(entry, height: tab == .project ? entry.projectHeight : nil)
            }
        }
        let title = model.$project.map(\.name).removeDuplicates().sink { [weak w, weak i18n] name in
            guard let i18n else { return }
            w?.title = i18n.t("desktop.getInfo.windowTitle", ["name": name])
        }
        entry.watch = AnyCancellable { tabs.cancel(); title.cancel() }
        windows[model.project.id] = entry
        return w
    }

    /// Size the window's content to the tab, keeping the top edge where it is.
    private func fit(_ entry: Entry, height: CGFloat?) {
        let ideal = entry.host.view.fittingSize
        let size = NSSize(width: ideal.width, height: height ?? ideal.height)
        var frame = entry.window.frameRect(forContentRect: NSRect(origin: .zero, size: size))
        frame.origin = NSPoint(x: entry.window.frame.minX, y: entry.window.frame.maxY - frame.height)
        entry.window.setFrame(frame, display: true,
                              animate: entry.window.isVisible && !NSWorkspace.shared.accessibilityDisplayShouldReduceMotion)
    }

    private func entry(for window: NSWindow?) -> Entry? {
        windows.values.first { $0.window === window }
    }

    func windowDidEndLiveResize(_ notification: Notification) {
        guard let e = entry(for: notification.object as? NSWindow), e.model.tab == .project else { return }
        e.projectHeight = e.window.contentLayoutRect.height
    }

    /// Zoom on the Project tab: tall enough for every recording, or the
    /// screen's height if that comes first (AppKit clips to `defaultFrame`).
    func windowWillUseStandardFrame(_ window: NSWindow, defaultFrame newFrame: NSRect) -> NSRect {
        guard let e = entry(for: window), e.model.tab == .project else { return window.frame }
        let n = Double(e.model.data?.db.recordings.count ?? 0)
        let rowH = 20.0
        let ideal = e.host.view.fittingSize
        let full = ideal.height - rowH * min(n, 8.5) + rowH * n
        var frame = window.frameRect(forContentRect: NSRect(origin: .zero, size: NSSize(width: ideal.width, height: full)))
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
