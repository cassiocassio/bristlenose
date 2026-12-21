import AppKit
import Combine
import SwiftUI
import Testing
@testable import Bristlenose

/// The detached Get Info window resizes to each tab. It must go straight from
/// one tab's size to the next: on 5 Dec 2026 it collapsed to a sliver and grew
/// back on every switch (owner's screen recording), because the fit read the
/// hosting view's size before SwiftUI had laid the new tab out.
/// Needs `trial-runs/talismanic-fresh`, which is gitignored: off in CI and on
/// any checkout without it.
private let talismanicRoot = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent()
    .deletingLastPathComponent().deletingLastPathComponent().appendingPathComponent("trial-runs/talismanic-fresh")

@MainActor
@Suite(.serialized, .enabled(if: FileManager.default.fileExists(atPath: talismanicRoot.path)))
struct GetInfoWindowTabResizeTests {
    private func fixture(_ tag: String) throws -> (Project, I18n) {
        let root = talismanicRoot
        let i18n = I18n()
        i18n.configure(localesDirectory: try #require(I18n.findLocalesDirectory()))
        i18n.setLocale("en")
        let project = Project(id: UUID(), name: "\(tag)-\(UUID().uuidString.prefix(6))", path: root.path,
                              icon: "drop.fill", createdAt: Date(timeIntervalSince1970: 1_794_787_200), lastOpened: Date())
        return (project, i18n)
    }

    /// Switch tabs and sample the frame each display frame: never below the
    /// smaller of the two tabs' sizes, and never settled tiny.
    private func assertTabSwitches(_ model: GetInfoModel, _ window: NSWindow) async throws {
        var log: [String] = []
        var settled: [GetInfoModel.Tab: Set<Int>] = [:]
        for (from, to) in [(GetInfoModel.Tab.project, GetInfoModel.Tab.usage), (.usage, .performance),
                           (.performance, .project), (.project, .performance), (.performance, .usage)] {
            model.tab = from
            try await Task.sleep(nanoseconds: 700_000_000)
            let before = window.frame.size
            model.tab = to
            var minW = CGFloat.infinity, minH = CGFloat.infinity
            // An animated setFrame holds the main thread until it ends, so a
            // sleeping loop never sees a frame in between: AppKit's resize
            // notifications, posted each step, do.
            var heights: [CGFloat] = []
            let watch = NotificationCenter.default.addObserver(forName: NSWindow.didResizeNotification, object: window,
                                                               queue: nil) { _ in
                MainActor.assumeIsolated { heights.append(window.frame.height) }
            }
            for _ in 0..<45 {   // ~750 ms at 60 Hz
                try await Task.sleep(nanoseconds: 16_000_000)
                minW = min(minW, window.frame.width); minH = min(minH, window.frame.height)
            }
            NotificationCenter.default.removeObserver(watch)
            minW = min(minW, heights.isEmpty ? minW : window.frame.width)
            minH = min(minH, heights.min() ?? minH)
            let after = window.frame.size
            // A switch leaves the window where it is, as the popover does: the
            // other tabs take Project's height (owner, 5 Dec 2026: the window
            // resizing on every switch was too much movement).
            #expect(abs(after.height - before.height) <= 1 && heights.allSatisfy { abs($0 - before.height) <= 1 },
                    "moved on \(from)→\(to): \(before.height)→\(after.height) steps \(heights)")
            settled[to, default: []].insert(Int(after.height.rounded()))
            // The content starts under the title bar and ends inside the
            // window: on 5 Dec 2026 it sat under the title bar with an empty
            // well below it.
            let content = try #require(window.contentViewController?.children.first?.view)
            let frame = content.convert(content.bounds, to: nil)
            let top = window.contentLayoutRect.maxY
            #expect(abs(frame.maxY - top) <= 1 && frame.minY >= -1,
                    "content misplaced on \(to): \(frame) in \(window.frame.size), title bar foot \(top)")
            // No well inside it either: off Project the content is exactly
            // its own height (5 Dec 2026: gaps above the header and the table).
            if to != .project {
                let ideal = content.fittingSize.height
                #expect(abs(frame.height - ideal) <= 1, "content \(frame.height) tall for \(ideal) on \(to)")
            }
            log.append("\(from)→\(to): before \(before) after \(after) min \(minW)×\(minH)")
            #expect(minW >= min(before.width, after.width) - 1 && minH >= min(before.height, after.height) - 1,
                    "collapsed: \(log.last!)")
            #expect(after.height > 150 && after.width > 300, "settled too small: \(log.last!)")
        }
        #expect(Set(settled.values.flatMap { $0 }).count == 1, "tabs settled at different heights: \(log)")
    }

    /// German phase names are long: the window must widen to the Usage
    /// table's natural width so none is cut (owner, 5 Dec 2026, "Wird
    /// transkrib…").
    @Test func germanUsageTableIsNeverSqueezed() async throws {
        let (project, i18n) = try fixture("German")
        var shown: GetInfoModel?
        GetInfoPresenter.shared.show(project: project, anchor: .zero, of: NSView(), i18n: i18n) { m in
            m.projectProvider = { project }
            shown = m
        }
        let model = try #require(shown)
        defer { GetInfoPresenter.shared.close(projectID: project.id) }
        for _ in 0..<40 where model.data == nil { try await Task.sleep(nanoseconds: 50_000_000) }
        model.tab = .usage
        try await Task.sleep(nanoseconds: 900_000_000)
        // Switched live, as the Settings language picker does.
        i18n.setLocale("de")
        try await Task.sleep(nanoseconds: 900_000_000)
        let window = try #require(NSApp.windows.first { $0.title.hasPrefix(project.name) })
        let table = NSHostingView(rootView: GetInfoUsageTable(data: try #require(model.data)).fixedSize().environmentObject(i18n))
        let natural = table.fittingSize.width
        // The pane's insets either side: 16 pt of window margin, 10 of pane padding.
        #expect(window.frame.width >= natural + 2 * (16 + 10) - 1,
                "window \(window.frame.width) for a table \(natural) wide")
    }

    @Test func germanUsageTableIsNeverSqueezedInThePopover() async throws {
        let (project, i18n) = try fixture("GermanPop")
        i18n.setLocale("de")
        let host = NSWindow(contentRect: NSRect(x: 200, y: 200, width: 700, height: 700), styleMask: [.titled],
                            backing: .buffered, defer: false)
        host.isReleasedWhenClosed = false
        let anchor = NSView(frame: NSRect(x: 20, y: 400, width: 240, height: 28))
        host.contentView!.addSubview(anchor)
        host.orderFrontRegardless()
        defer { host.close() }
        var shown: GetInfoModel?
        GetInfoPresenter.shared.popoverBehavior = .applicationDefined
        defer { GetInfoPresenter.shared.popoverBehavior = .transient }
        GetInfoPresenter.shared.show(project: project, anchor: anchor.bounds, of: anchor, i18n: i18n) { m in
            m.projectProvider = { project }
            shown = m
        }
        let model = try #require(shown)
        defer { GetInfoPresenter.shared.close(projectID: project.id) }
        let popover = try #require(GetInfoPresenter.shared.popover)
        for _ in 0..<40 where model.data == nil { try await Task.sleep(nanoseconds: 50_000_000) }
        model.tab = .usage
        try await Task.sleep(nanoseconds: 900_000_000)
        let table = NSHostingView(rootView: GetInfoUsageTable(data: try #require(model.data)).fixedSize().environmentObject(i18n))
        let natural = table.fittingSize.width
        let width = popover.contentViewController?.view.frame.width ?? 0
        #expect(width >= natural + 2 * (16 + 10) - 1, "popover \(width) (contentSize \(popover.contentSize)) for a table \(natural) wide")
    }

    @Test func openedAsAWindowTabSwitchesNeverCollapse() async throws {
        let (project, i18n) = try fixture("Direct")
        var shown: GetInfoModel?
        // No anchor in a window: Get Info opens as a window directly.
        GetInfoPresenter.shared.show(project: project, anchor: .zero, of: NSView(), i18n: i18n) { m in
            m.projectProvider = { project }
            shown = m
        }
        let model = try #require(shown)
        defer { GetInfoPresenter.shared.close(projectID: project.id) }
        for _ in 0..<40 where model.data == nil { try await Task.sleep(nanoseconds: 50_000_000) }
        try await Task.sleep(nanoseconds: 500_000_000)
        let window = try #require(NSApp.windows.first { $0.title.hasPrefix(project.name) })
        try await assertTabSwitches(model, window)
    }

    /// The owner's path: a popover torn off into a window. AppKit asks the
    /// delegate for the window and shows it where the popover was; the test
    /// makes the same call and does the same.
    @Test func tornOffTabSwitchesNeverCollapse() async throws {
        let (project, i18n) = try fixture("TornOff")
        let host = NSWindow(contentRect: NSRect(x: 200, y: 200, width: 700, height: 700), styleMask: [.titled],
                            backing: .buffered, defer: false)
        host.isReleasedWhenClosed = false
        let anchor = NSView(frame: NSRect(x: 20, y: 400, width: 240, height: 28))
        host.contentView!.addSubview(anchor)
        host.orderFrontRegardless()
        defer { host.close() }
        var shown: GetInfoModel?
        GetInfoPresenter.shared.popoverBehavior = .applicationDefined
        defer { GetInfoPresenter.shared.popoverBehavior = .transient }
        GetInfoPresenter.shared.show(project: project, anchor: anchor.bounds, of: anchor, i18n: i18n) { m in
            m.projectProvider = { project }
            shown = m
        }
        let model = try #require(shown)
        defer { GetInfoPresenter.shared.close(projectID: project.id) }
        // Torn off at once, as a drag can: nothing in the test host gets a
        // turn to close the popover first.
        let popover = try #require(GetInfoPresenter.shared.popover)
        let popFrame = popover.contentViewController?.view.window?.frame ?? NSRect(x: 300, y: 300, width: 560, height: 560)
        let window = try #require(GetInfoPresenter.shared.detachableWindow(for: popover))
        window.setFrameOrigin(NSPoint(x: popFrame.minX, y: popFrame.maxY - window.frame.height))
        window.makeKeyAndOrderFront(nil)
        popover.close()
        for _ in 0..<40 where model.data == nil { try await Task.sleep(nanoseconds: 50_000_000) }
        try await Task.sleep(nanoseconds: 700_000_000)
        print("TORNOFF popover \(popFrame.size) window \(window.frame.size)")
        // Torn off on Usage, the window fits Usage, not the popover's height
        // (which is its tallest tab's).
        model.tab = .usage
        try await Task.sleep(nanoseconds: 900_000_000)
        let content = try #require(window.contentViewController?.children.first?.view)
        let titleBar = window.frame.height - window.contentLayoutRect.height
        #expect(abs(window.frame.height - (content.fittingSize.height + titleBar)) <= 1,
                "window \(window.frame.height) for Usage \(content.fittingSize.height) + \(titleBar)")
        try await assertTabSwitches(model, window)
        // Project's deepest is every file showing, never an empty well.
        model.tab = .project
        try await Task.sleep(nanoseconds: 800_000_000)
        // A drag goes through the delegate's `windowWillResize` (a frame set
        // in code does not), so ask it what a drag to 3000 pt would get.
        let ideal = window.frame.height
        let rows = CGFloat(model.data?.db.recordings.count ?? 0)
        let dragged = try #require(window.delegate?.windowWillResize?(window, to: NSSize(width: 2000, height: 3000)))
        let fit = window.contentViewController?.view.fittingSize ?? .zero
        #expect(dragged.height <= ideal + 20 * max(0, rows - 8.5) + 1,
                "deepest \(dragged) for \(ideal) at \(rows) rows; fitting \(fit); tab \(model.tab); delegate \(String(describing: window.delegate))")
        #expect(dragged.height >= ideal - 1)
        #expect(dragged.width <= window.frame.width + 1, "wider than its content: \(dragged)")
        // One width for every tab: a switch changes the height only.
        var widths: Set<Int> = []
        for t in [GetInfoModel.Tab.project, .usage, .performance] {
            model.tab = t
            try await Task.sleep(nanoseconds: 800_000_000)
            widths.insert(Int(window.frame.width.rounded()))
        }
        #expect(widths.count == 1, "tab widths differ: \(widths)")
    }
}

/// Get Info toggles, as Finder's does: asked again for a study whose window
/// is open, it closes the window (owner, 5 Dec 2026).
@MainActor
@Suite(.serialized) struct GetInfoToggleTests {
    @Test func askingAgainClosesTheWindow() throws {
        let i18n = I18n()
        i18n.configure(localesDirectory: try #require(I18n.findLocalesDirectory()))
        i18n.setLocale("en")
        let root = FileManager.default.temporaryDirectory.appendingPathComponent("bn-getinfo-toggle-\(UUID().uuidString)")
        let project = Project(id: UUID(), name: "Toggle-\(UUID().uuidString.prefix(6))", path: root.path,
                              icon: "drop.fill", createdAt: Date(), lastOpened: Date())
        let open = { NSApp.windows.contains { $0.isVisible && $0.title.hasPrefix(project.name) } }
        defer { GetInfoPresenter.shared.close(projectID: project.id) }
        GetInfoPresenter.shared.show(project: project, anchor: .zero, of: NSView(), i18n: i18n) { _ in }
        #expect(open(), "the first ask opens a window")
        GetInfoPresenter.shared.show(project: project, anchor: .zero, of: NSView(), i18n: i18n) { _ in }
        #expect(!open(), "the second ask closes it")
    }
}

@MainActor
@Suite struct GetInfoTabMemoryTests {
    @Test func getInfoReopensOnTheTabLeftForThatStudy() {
        let p = Project(id: UUID(), name: "A", path: "/a", icon: nil, createdAt: Date(), lastOpened: Date())
        let q = Project(id: UUID(), name: "B", path: "/b", icon: nil, createdAt: Date(), lastOpened: Date())
        GetInfoModel(project: p).tab = .performance
        #expect(GetInfoModel(project: p).tab == .performance)
        #expect(GetInfoModel(project: q).tab == .project, "another study opens on Project")
    }
}

/// The polish that ships in the DMG (orchestrator, 16 Dec 2026): the glass
/// goes once a torn-off window is opaque, the platter follows the system's
/// box edge, and no tab title is cut short in any language.
@MainActor
@Suite(.serialized) struct GetInfoPolishTests {
    private func project(_ tag: String) -> Project {
        let root = FileManager.default.temporaryDirectory.appendingPathComponent("bn-getinfo-\(tag)-\(UUID().uuidString)")
        return Project(id: UUID(), name: "\(tag)-\(UUID().uuidString.prefix(6))", path: root.path,
                       icon: "drop.fill", createdAt: Date(), lastOpened: Date())
    }

    private func i18n(_ locale: String, localesDirectory: URL? = nil) throws -> I18n {
        let i18n = I18n()
        i18n.configure(localesDirectory: try localesDirectory ?? #require(I18n.findLocalesDirectory()))
        i18n.setLocale(locale)
        return i18n
    }

    /// The window's own glass: a direct child of the container. SwiftUI's
    /// controls draw materials of their own further down; those are not it.
    private static func effectViews(in view: NSView?) -> Int {
        view?.subviews.filter { $0 is NSVisualEffectView }.count ?? 0
    }

    @Test func aTornOffWindowDropsTheGlassOnceItIsOpaque() async throws {
        let p = project("Glass")
        let i18n = try i18n("en")
        let host = NSWindow(contentRect: NSRect(x: 200, y: 200, width: 600, height: 600), styleMask: [.titled],
                            backing: .buffered, defer: false)
        host.isReleasedWhenClosed = false
        let anchor = NSView(frame: NSRect(x: 20, y: 400, width: 240, height: 28))
        host.contentView!.addSubview(anchor)
        host.orderFrontRegardless()
        defer { host.close() }
        GetInfoPresenter.shared.popoverBehavior = .applicationDefined
        defer { GetInfoPresenter.shared.popoverBehavior = .transient }
        GetInfoPresenter.shared.show(project: p, anchor: anchor.bounds, of: anchor, i18n: i18n) { m in m.projectProvider = { p } }
        defer { GetInfoPresenter.shared.close(projectID: p.id) }
        let popover = try #require(GetInfoPresenter.shared.popover)
        let window = try #require(GetInfoPresenter.shared.detachableWindow(for: popover))
        window.makeKeyAndOrderFront(nil)
        popover.close()
        #expect(Self.effectViews(in: window.contentView) == 1, "the glass is there to fade from")
        #expect(!window.isOpaque)
        // The glass goes in the fade's completion handler, which a full suite's busy main
        // thread runs late (it failed twice there with a fixed fade + 0.6 s, passing alone):
        // wait for it, up to a deadline that still fails if it never goes. Ten seconds
        // was not enough: a full run queues the main actor for tens of seconds (tests
        // there take 35-80 s), so one 0.1 s sleep came back past the deadline and the
        // loop checked once, before the queued completion ran (red 4 of 4 in the full
        // suite on 20 Dec 2026, green alone). Sixty is inside the suites' 3-minute limit.
        let deadline = Date().addingTimeInterval(GetInfoView.tearOffFade + 60)
        while Self.effectViews(in: window.contentView) != 0, Date() < deadline {
            try await Task.sleep(nanoseconds: 100_000_000)
        }
        #expect(Self.effectViews(in: window.contentView) == 0, "glass still drawn after the fade")
        #expect(window.isOpaque)
    }

    @Test func aWindowOpenedFromTheMenuNeverHasTheGlass() throws {
        let p = project("NoGlass")
        GetInfoPresenter.shared.show(project: p, anchor: .zero, of: NSView(), i18n: try i18n("en")) { _ in }
        defer { GetInfoPresenter.shared.close(projectID: p.id) }
        let window = try #require(NSApp.windows.first { $0.title.hasPrefix(p.name) })
        #expect(Self.effectViews(in: window.contentView) == 0)
        #expect(window.isOpaque)
    }

    /// Read from the running system, so it is a box edge somewhere in the
    /// top of the tab control, not a fallback.
    @Test func theBoxEdgeIsReadFromTheSystem() {
        let top = GroupedTabBoxProbe.boxTop()
        #expect(top != nil)
        #expect((6...16).contains(top ?? 0), "box edge at \(String(describing: top))")
    }

    private func segmentedWidth(_ i18n: I18n) -> CGFloat {
        let titles = ["tabProject", "tabUsage", "tabPerformance"].map { i18n.t("desktop.getInfo.\($0)") }
        return NSSegmentedControl(labels: titles, trackingMode: .selectOne, target: nil, action: nil).fittingSize.width
    }

    private func windowWidth(_ i18n: I18n, _ tag: String) async throws -> CGFloat {
        let p = project(tag)
        // The model must find its study, as in the app: with no provider its
        // first refresh decides the study has left the sidebar and closes the
        // window. On a developer Mac the closed window stayed in NSApp.windows
        // long enough to be measured; on GitHub's runners it did not, and these
        // two tests read "no window" in 6 of 10 runs (16-20 Dec 2026).
        GetInfoPresenter.shared.show(project: p, anchor: .zero, of: NSView(), i18n: i18n) { m in
            m.projectProvider = { p }
        }
        defer { GetInfoPresenter.shared.close(projectID: p.id) }
        try await Task.sleep(nanoseconds: 400_000_000)
        let window = try #require(NSApp.windows.first { $0.title.contains(p.name) && $0.isVisible },
                                  "\(tag): no window")
        return window.frame.width
    }

    @Test func everyLanguagesTabTitlesFit() async throws {
        for locale in I18n.supportedLocales.sorted() where locale != "zh-Hant-HK" {
            let i18n = try i18n(locale)
            let width = try await windowWidth(i18n, "Tabs-\(locale)")
            // The pane's insets either side: 16 pt of window margin, 10 of pane padding.
            #expect(width >= segmentedWidth(i18n) + 2 * (16 + 10) - 1, "\(locale): window \(width)")
        }
    }

    /// No shipped language is long enough to need the floor today, so prove
    /// it with one that is.
    @Test func aLongTabTitleWidensThePane() async throws {
        let real = try #require(I18n.findLocalesDirectory())
        let dir = FileManager.default.temporaryDirectory.appendingPathComponent("bn-getinfo-locales-\(UUID().uuidString)")
        try FileManager.default.copyItem(at: real, to: dir)
        defer { try? FileManager.default.removeItem(at: dir) }
        let file = dir.appendingPathComponent("en/desktop.json")
        let long = String(repeating: "Performance ", count: 8).trimmingCharacters(in: .whitespaces)
        var text = try String(contentsOf: file, encoding: .utf8)
        let before = text
        text = text.replacingOccurrences(of: "\"tabPerformance\": \"Performance\"", with: "\"tabPerformance\": \"\(long)\"")
        try #require(text != before, "the en tab title moved")
        try text.write(to: file, atomically: true, encoding: .utf8)
        let i18n = try i18n("en", localesDirectory: dir)
        let natural = segmentedWidth(i18n)
        try #require(natural > GetInfoView.paneWidth + 60, "not long enough to need the floor: \(natural)")
        let width = try await windowWidth(i18n, "LongTab")
        #expect(width >= natural + 2 * (16 + 10) - 1, "window \(width) for tabs \(natural) wide")
    }
}
