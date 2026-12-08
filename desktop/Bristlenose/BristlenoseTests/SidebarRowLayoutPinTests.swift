import AppKit
import Foundation
import Testing
@testable import Bristlenose

/// Today's project rows, frame by frame, so the Finder-tags work
/// (`docs/design-finder-tags.md`, step 2b) can prove that with
/// `BristlenoseFinderTags` off the sidebar is unchanged. Written on 8 Dec 2026
/// against cells nobody had touched for the feature yet: a pin written after
/// the change would only pin whatever the change produced.
///
/// Real controller, real cells, at the ideal sidebar width. Frames depend on the
/// system font, so the goldens are per macOS major version, and only the dev OS
/// has them: on any other version the test is skipped, not passed. To record a
/// version, run it there with an empty golden; the failure prints the frames.
@MainActor @Suite struct SidebarRowLayoutPinTests {
    private static let width: CGFloat = 220

    enum Shape: String, CaseIterable {
        case singleLine, singleLineAntenna, twoLine, twoLineAntenna
        var antenna: Bool { self == .singleLineAntenna || self == .twoLineAntenna }
        var twoLine: Bool { self == .twoLine || self == .twoLineAntenna }
    }

    static let osMajor = ProcessInfo.processInfo.operatingSystemVersion.majorVersion

    /// `type x,y wxh` for each of the cell's direct subviews, sorted.
    static let goldens: [Int: [String: [String]]] = [
        // Recorded 8 Dec 2026, macOS 27, before any Finder-tags cell change.
        27: [
            "singleLine": [
                "cell 188.0x32.0",
                "NSImageView 0.0,5.0 20.0x23.0",
                "NSTextField 171.0,9.5 15.0x13.0",
                "SidebarNameField 24.0,8.0 116.0x16.0",
            ],
            "singleLineAntenna": [
                "cell 188.0x32.0",
                "NSImageView 0.0,5.0 20.0x23.0",
                "NSImageView 171.5,10.5 13.0x12.0",
                "NSTextField 154.5,9.5 15.0x13.0",
                "SidebarNameField 24.0,8.0 116.0x16.0",
            ],
            "twoLine": [
                "cell 188.0x46.0",
                "NSImageView 0.0,19.5 20.0x23.0",
                "NSTextField 171.0,22.5 15.0x13.0",
                "NSTextField 24.0,8.5 162.0x13.0",
                "SidebarNameField 24.0,22.5 116.0x16.0",
            ],
            "twoLineAntenna": [
                "cell 188.0x46.0",
                "NSImageView 0.0,19.5 20.0x23.0",
                "NSImageView 171.5,9.5 13.0x12.0",
                "NSTextField 171.0,22.5 15.0x13.0",
                "NSTextField 24.0,8.5 100.5x13.0",
                "SidebarNameField 24.0,22.5 116.0x16.0",
            ],
        ],
    ]

    private func frames(_ shape: Shape) throws -> [String] {
        let dir = FileManager.default.temporaryDirectory
            .appendingPathComponent("BristlenoseTests-\(UUID().uuidString)")
        let studyDir = dir.appendingPathComponent("Study")
        try FileManager.default.createDirectory(at: studyDir, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: dir) }
        let index = ProjectIndex(fileURL: dir.appendingPathComponent("projects.json"))
        index.addProject(name: "Checkout usability", path: studyDir.path)
        let project = try #require(index.projects.first)
        // A two-digit count: the slot step 2b changes when the flag is on.
        index.unanalysed[project.id] = UnanalysedState(
            newFiles: [], missingFiles: [], sessionCount: 12,
            totalDurationSeconds: nil, ingestableFileCount: 12)
        if shape.antenna { index.setAgentAccess(id: project.id, enabled: true) }

        let i18n = I18n()
        i18n.configure(localesDirectory: try #require(I18n.findLocalesDirectory()))
        i18n.setLocale("en")

        let controller = SidebarOutlineController()
        controller.projectIndex = index
        controller.i18n = i18n
        controller.shimmerEnvironment = { (animationOn: false, reduceMotion: true) }
        let window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: Self.width, height: 400),
                              styleMask: [.borderless], backing: .buffered, defer: false)
        window.isReleasedWhenClosed = false
        window.appearance = NSAppearance(named: .aqua)
        window.contentViewController = controller
        window.setContentSize(NSSize(width: Self.width, height: 400))
        defer { window.close() }
        // A status line ("Preparing signals…") is the cheapest way to a two-line
        // row; it carries no ring, so the antenna still shows beside it.
        if shape.twoLine { controller.preparingSignalsProjectID = project.id }
        controller.update(
            roots: OutlineTree.build(lenses: LensItem.all, projects: index.projects, folders: index.folders),
            selection: [],
            activeTab: nil,
            lensesEnabled: true
        )
        let outline = controller.outlineView
        outline.layoutSubtreeIfNeeded()
        let row = try #require((0..<outline.numberOfRows).first { r in
            (outline.item(atRow: r) as? OutlineNode)?.kind == .project(project.id)
        })
        let cell = try #require(outline.view(atColumn: 0, row: row, makeIfNecessary: true) as? NSTableCellView)
        cell.layoutSubtreeIfNeeded()
        withExtendedLifetime(i18n) {}

        func r(_ v: CGFloat) -> String { String(format: "%.1f", (v * 2).rounded() / 2) }
        let cellLine = "cell \(r(cell.frame.width))x\(r(cell.frame.height))"
        let views = cell.subviews.map { v in
            let name = String(describing: type(of: v)).replacingOccurrences(of: "<.*", with: "",
                                                                            options: .regularExpression)
            let f = v.frame
            return "\(name)\(v.isHidden ? " hidden" : "") \(r(f.minX)),\(r(f.minY)) \(r(f.width))x\(r(f.height))"
        }
        return [cellLine] + views.sorted()
    }

    @Test(.enabled(if: SidebarRowLayoutPinTests.goldens[SidebarRowLayoutPinTests.osMajor] != nil,
                   "row frames are recorded for the dev OS only (see the suite's note)"),
          arguments: Shape.allCases)
    func aProjectRowKeepsTodaysFrames(_ shape: Shape) throws {
        let measured = try frames(shape)
        // The shape we asked for is the shape we got, so a golden can't be
        // recorded from the wrong row.
        // ProjectCellSpec: a two-line row is 46 pt, a single-line one 32.
        let twoLine = measured.first?.hasSuffix("x46.0") == true
        #expect(twoLine == shape.twoLine, "\(shape): \(measured)")
        let golden = Self.goldens[Self.osMajor]?[shape.rawValue]
        #expect(golden == measured,
                "macOS \(Self.osMajor) \(shape.rawValue) measured:\n\(measured.joined(separator: "\n"))")
    }
}
