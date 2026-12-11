import AppKit
import Foundation
import Testing
@testable import Bristlenose

/// Which colour a tag draws. Measured against Finder on macOS 27, 8 Dec 2026
/// (`docs/design-finder-tags.md`, Drawing): a standard name wins whatever
/// number is stored, any other name draws its number.
struct FinderTagColourTests {
    private let english = FinderTagColour.standardNames(fileLabels: [])

    private func number(_ name: String, _ colour: Int) -> Int {
        FinderTagColour.number(for: FinderTag(name: name, colour: colour), standard: english)
    }

    /// iCloud Drive rewrites every stored number to 1 after upload; Finder
    /// still draws "Red" red, and so must we.
    @Test func aStandardNameWinsOverTheStoredNumber() {
        #expect(number("Red", 1) == 6)
        #expect(number("Red", 4) == 6)
        #expect(number("Red", 0) == 6)
        #expect(number("red", 4) == 6)
        #expect(number("Purple", 1) == 3)
        #expect(number("Grey", 4) == 1)
        #expect(number("Gray", 4) == 1)
    }

    @Test func anyOtherNameDrawsItsStoredNumber() {
        #expect(number("Client: Acme", 3) == 3)
        #expect(number("Client: Acme", 1) == 1)
        #expect(number("Draft", 0) == 0)
        #expect(number("Odd", 9) == 0)
    }

    /// The user's own language's names count too (from the system's labels),
    /// and a name in another language does not.
    @Test func theSystemsLocalisedNamesAreStandard() {
        let german = FinderTagColour.standardNames(
            fileLabels: ["Ohne", "Grau", "Grün", "Lila", "Blau", "Gelb", "Rot", "Orange"])
        #expect(FinderTagColour.number(for: FinderTag(name: "Grün", colour: 1), standard: german) == 2)
        #expect(FinderTagColour.number(for: FinderTag(name: "Red", colour: 1), standard: german) == 6)
        #expect(number("Rot", 4) == 4)
    }

    /// The column is as wide as the most-tagged project, at most three dots,
    /// counting only tags that draw one.
    @Test func theColumnFitsTheMostTaggedProject() {
        func project(_ access: Bool = false) -> Project {
            Project(id: UUID(), name: "p", path: "/tmp/\(UUID().uuidString)", agentAccess: access)
        }
        let a = project(), b = project()
        let none = FinderTagColumns.compute(tags: [:], projects: [a, b], standard: english)
        #expect(none == FinderTagColumns(dotsWidth: 0, antennaSlot: false))

        let tags: [UUID: [FinderTag]] = [
            a.id: [FinderTag(name: "Draft", colour: 0), FinderTag(name: "Red", colour: 1)],
            b.id: [FinderTag(name: "Blue", colour: 4), FinderTag(name: "Green", colour: 2)],
        ]
        #expect(FinderTagColumns.compute(tags: tags, projects: [a, b], standard: english).dotsWidth == 15)

        let four = (1...4).map { FinderTag(name: "c\($0)", colour: $0) }
        #expect(FinderTagColumns.compute(tags: [a.id: four], projects: [a], standard: english)
                .dotsWidth == 20)
        // A project that left the index doesn't hold the column open.
        #expect(FinderTagColumns.compute(tags: [a.id: four], projects: [b], standard: english)
                .dotsWidth == 0)

        #expect(FinderTagColumns.compute(tags: [:], projects: [a, project(true)], standard: english)
                .antennaSlot)
    }
}

/// The rows with `BristlenoseFinderTags` on (step 2b): real controller, real
/// cells, tags read from real folders. With the flag off the rows are pinned
/// by `SidebarRowLayoutPinTests`.
@MainActor
@Suite("Finder tag cells")
struct FinderTagCellTests {
    private static let width: CGFloat = 220

    @MainActor private final class Rig {
        let index: ProjectIndex
        let root: URL
        let i18n = I18n()
        let controller = SidebarOutlineController()
        var window: NSWindow?
        /// Set in `show()`, after the tag read: the folder watcher's first
        /// scan lands while the read is awaited and would overwrite them.
        var counts: [UUID: Int] = [:]

        init() throws {
            root = FileManager.default.temporaryDirectory
                .appendingPathComponent("bn-tag-cells-\(UUID().uuidString)")
            try FileManager.default.createDirectory(at: root, withIntermediateDirectories: true)
            index = ProjectIndex(fileURL: root.appendingPathComponent("projects.json"))
            index.finderTagsEnabled = { true }
            i18n.configure(localesDirectory: try #require(I18n.findLocalesDirectory()))
            i18n.setLocale("en")
        }

        deinit { try? FileManager.default.removeItem(at: root) }

        @discardableResult
        func project(_ name: String, tags: [String] = [], count: Int? = nil,
                     access: Bool = false) throws -> Project {
            let dir = root.appendingPathComponent(UUID().uuidString)
            try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
            if !tags.isEmpty {
                let data = try PropertyListSerialization.data(fromPropertyList: tags,
                                                              format: .binary, options: 0)
                let result = data.withUnsafeBytes {
                    setxattr(dir.path, FinderTagReader.attributeName, $0.baseAddress, data.count, 0, 0)
                }
                #expect(result == 0)
            }
            let project = index.addProject(name: name, path: dir.path)
            if let count { counts[project.id] = count }
            if access { _ = index.setAgentAccess(id: project.id, enabled: true) }
            return project
        }

        func show(flag: Bool = true, twoLine: UUID? = nil,
                  appearance: NSAppearance.Name = .aqua) async {
            await index.finderTagRead?.value
            for (id, count) in counts {
                index.unanalysed[id] = UnanalysedState(
                    newFiles: [], missingFiles: [], sessionCount: count,
                    totalDurationSeconds: nil, ingestableFileCount: count)
            }
            controller.projectIndex = index
            controller.i18n = i18n
            controller.finderTagsEnabled = flag
            controller.shimmerEnvironment = { (animationOn: false, reduceMotion: true) }
            let window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: FinderTagCellTests.width,
                                                      height: 500),
                                  styleMask: [.borderless], backing: .buffered, defer: false)
            window.isReleasedWhenClosed = false
            window.appearance = NSAppearance(named: appearance)
            window.contentViewController = controller
            window.setContentSize(NSSize(width: FinderTagCellTests.width, height: 500))
            self.window = window
            controller.preparingSignalsProjectID = twoLine
            controller.update(
                roots: OutlineTree.build(lenses: LensItem.all, projects: index.projects,
                                         folders: index.folders),
                selection: [], activeTab: nil, lensesEnabled: true)
            controller.outlineView.layoutSubtreeIfNeeded()
        }

        func cell(_ kind: OutlineNode.Kind) throws -> NSTableCellView {
            let outline = controller.outlineView
            let row = try #require((0..<outline.numberOfRows).first {
                (outline.item(atRow: $0) as? OutlineNode)?.kind == kind
            })
            let cell = try #require(outline.view(atColumn: 0, row: row, makeIfNecessary: true)
                                    as? NSTableCellView)
            cell.layoutSubtreeIfNeeded()
            return cell
        }
    }

    /// The rect Auto Layout placed: a text field's frame carries insets, and
    /// the dots view overhangs its column by the outline's pad.
    private func placed(_ view: NSView?) -> NSRect {
        guard let view else { return .zero }
        if view is FinderTagDotsView { return view.frame.insetBy(dx: FinderTagDotsView.ringPad, dy: 0) }
        return view.alignmentRect(forFrame: view.frame)
    }

    private func dots(_ cell: NSView) -> FinderTagDotsView? {
        cell.subviews.compactMap { $0 as? FinderTagDotsView }.first
    }

    /// The session count: the plain label that isn't the name.
    private func count(_ cell: NSTableCellView) -> NSTextField? {
        cell.subviews.compactMap { $0 as? NSTextField }
            .first { $0 !== cell.textField && !($0 is SidebarNameField) && $0.font?.pointSize ?? 99 < 12 }
    }

    private func antenna(_ cell: NSTableCellView) -> NSImageView? {
        cell.subviews.compactMap { $0 as? NSImageView }.first { $0 !== cell.imageView }
    }

    @Test func theDotsSitBetweenTheNameAndTheCount() async throws {
        let rig = try Rig()
        let p = try rig.project("Checkout usability", tags: ["Red\n6", "Blue\n4"], count: 12)
        await rig.show()
        let cell = try rig.cell(.project(p.id))
        let d = try #require(dots(cell))
        let c = try #require(count(cell))
        let name = try #require(cell.textField)
        #expect(placed(d).width == 15)
        #expect(d.drawnNumbers == [6, 4])
        #expect(abs(placed(c).minX - placed(d).maxX - 6) < 0.5)
        #expect(placed(name).maxX <= placed(d).minX - 6 + 0.5)
        #expect(abs(placed(c).maxX - (cell.frame.width - ProjectCellSpec.trailingInset)) < 0.5)
    }

    /// The point of the feature's layout: every row's dots, counts and names
    /// end on the same lines, whatever each row holds. A long name truncates
    /// exactly at the column, on a project with no tags and on a folder.
    @Test func theColumnsLineUpDownTheSidebar() async throws {
        let rig = try Rig()
        let a = try rig.project("Kiosk pilot", tags: ["Orange\n7", "Blue\n4", "Red\n6"], count: 6)
        let b = try rig.project("Panel study", tags: ["Purple\n3"], count: 12)
        let long = "A study whose name is far too long for any sidebar to show"
        let c = try rig.project(long, count: 3)
        let folder = rig.index.addFolder(name: long)
        await rig.show()

        let ca = try rig.cell(.project(a.id)), cb = try rig.cell(.project(b.id))
        let cc = try rig.cell(.project(c.id)), cf = try rig.cell(.folder(folder.id))
        let da = try #require(dots(ca)), db = try #require(dots(cb))
        #expect(placed(da) == placed(db), "the dots column moved between rows")
        #expect(placed(da).width == 20)
        #expect(placed(count(ca)).maxX == placed(count(cb)).maxX)
        #expect(placed(count(ca)).minX == placed(count(cb)).minX, "one- and two-digit counts differ")
        #expect(dots(cc) == nil)
        let columnStart = placed(da).minX - ProjectCellSpec.titleInternal
        #expect(abs(placed(cc.textField).maxX - columnStart) < 0.5)
        #expect(abs(placed(cf.textField).maxX - columnStart) < 0.5,
                "a folder row doesn't reserve the columns")
    }

    /// Variant B: while any project has agent access every row keeps an
    /// antenna slot, so counts and dots don't jump between rows with and
    /// without one. With none, no row pays for it.
    @Test func theAntennaSlotIsOnEveryRowOrNone() async throws {
        let rig = try Rig()
        let shared = try rig.project("Shared", tags: ["Red\n6"], count: 12, access: true)
        let plain = try rig.project("Plain", tags: ["Blue\n4"], count: 12)
        await rig.show()
        let cs = try rig.cell(.project(shared.id)), cp = try rig.cell(.project(plain.id))
        #expect(antenna(cs) != nil)
        #expect(antenna(cp) == nil)
        #expect(placed(count(cs)).maxX == placed(count(cp)).maxX)
        #expect(placed(dots(cs)) == placed(dots(cp)))
        let slot = try #require(antenna(cs)).frame
        #expect(abs(placed(count(cs)).maxX - (slot.minX - ProjectCellSpec.subtitleInternal)) < 1)

        let alone = try Rig()
        let solo = try alone.project("Solo", tags: ["Red\n6"], count: 12)
        await alone.show()
        let cell = try alone.cell(.project(solo.id))
        #expect(abs(placed(count(cell)).maxX - (cell.frame.width - ProjectCellSpec.trailingInset)) < 0.5)
    }

    /// Under B the antenna is on the title line of a two-line row too, so it
    /// is one column down the sidebar.
    @Test func aTwoLineRowCarriesTheAntennaOnItsTitleLine() async throws {
        let rig = try Rig()
        let p = try rig.project("Checkout usability", tags: ["Red\n6"], count: 12, access: true)
        await rig.show(twoLine: p.id)
        let cell = try rig.cell(.project(p.id))
        #expect(cell.frame.height == 46, "the test needs a two-line row")
        let name = try #require(cell.textField)
        let a = try #require(antenna(cell))
        #expect(abs(a.frame.midY - name.frame.midY) < 1, "the antenna is not on the title line")
        #expect(dots(cell) != nil)
    }

    /// A 100+ study widens its own count and nobody else's.
    @Test func aThreeDigitCountWidensOnlyItsOwnRow() async throws {
        let rig = try Rig()
        let big = try rig.project("Panel study", tags: ["Red\n6"], count: 104)
        let small = try rig.project("Pilot", tags: ["Blue\n4"], count: 8)
        await rig.show()
        let cb = try rig.cell(.project(big.id)), cs = try rig.cell(.project(small.id))
        #expect(placed(count(cb)).maxX == placed(count(cs)).maxX)
        #expect(placed(count(cb)).width > placed(count(cs)).width)
        #expect(placed(dots(cb)).minX < placed(dots(cs)).minX)
    }

    /// The dots answer a hover and VoiceOver with every tag's name, the
    /// colourless ones too, and follow the row's selection to draw an outline.
    @Test func theDotsCarryEveryNameAndFollowSelection() async throws {
        let rig = try Rig()
        let p = try rig.project("Study", tags: ["Red\n1", "Client: Acme\n0"], count: 3)
        await rig.show()
        let cell = try rig.cell(.project(p.id))
        let d = try #require(dots(cell))
        let names = ListFormatter.localizedString(byJoining: ["Red", "Client: Acme"])
        #expect(d.toolTip == names)
        #expect(d.accessibilityLabel() == names)
        #expect(d.drawnNumbers == [6], "iCloud's Red\\n1 must still draw red, and a colourless tag nothing")
        cell.backgroundStyle = .emphasized
        #expect(d.backgroundStyle == .emphasized)
    }

    /// A selected row's white outline stands 1 pt outside the outer dots; the
    /// view has room for it, so it isn't cut flat at either end.
    @Test func theSelectedOutlineIsNotClipped() throws {
        let d = FinderTagDotsView(tags: [FinderTag(name: "Red", colour: 6),
                                         FinderTag(name: "Blue", colour: 4)])
        d.frame = NSRect(x: 0, y: 0, width: FinderTagColumns.width(dots: 2) + 2 * FinderTagDotsView.ringPad,
                         height: FinderTagColumns.diameter + 2)
        d.backgroundStyle = .emphasized
        let rep = try #require(d.bitmapImageRepForCachingDisplay(in: d.bounds))
        d.cacheDisplay(in: d.bounds, to: rep)
        let mid = rep.pixelsHigh / 2
        for x in [0, rep.pixelsWide - 1] {
            let c = try #require(rep.colorAt(x: x, y: mid)?.usingColorSpace(.sRGB))
            #expect(c.alphaComponent > 0.5 && c.redComponent > 0.8 && c.greenComponent > 0.8
                    && c.blueComponent > 0.8, "pixel \(x) is \(c), not the white outline")
        }
    }

    /// A sidebar folder draws its colours in the projects' column, named as
    /// the system names the colours.
    @Test func aColouredFolderDrawsInTheSameColumn() async throws {
        let rig = try Rig()
        let p = try rig.project("Study", tags: ["Red\n6", "Blue\n4"], count: 3)
        let folder = rig.index.addFolder(name: "Clients")
        rig.index.setFolderColour(7, on: true, folderID: folder.id)
        rig.index.setFolderColour(3, on: true, folderID: folder.id)
        await rig.show()
        let df = try #require(dots(try rig.cell(.folder(folder.id))))
        let dp = try #require(dots(try rig.cell(.project(p.id))))
        #expect(df.drawnNumbers == [7, 3])
        #expect(placed(df).maxX == placed(dp).maxX)
        #expect(df.toolTip == ListFormatter.localizedString(
            byJoining: [FinderTagColour.labelName(7), FinderTagColour.labelName(3)]))
    }

    /// Only colourless tags: the column is held, nothing is drawn.
    @Test func aRowWithOnlyColourlessTagsDrawsNoDots() async throws {
        let rig = try Rig()
        let tagged = try rig.project("Tagged", tags: ["Red\n6"], count: 3)
        let draft = try rig.project("Draft", tags: ["Draft\n0"], count: 3)
        await rig.show()
        #expect(dots(try rig.cell(.project(tagged.id))) != nil)
        #expect(dots(try rig.cell(.project(draft.id))) == nil)
    }

    @Test func withTheFlagOffNoRowHasDots() async throws {
        let rig = try Rig()
        let p = try rig.project("Study", tags: ["Red\n6"], count: 3)
        await rig.show(flag: false)
        #expect(rig.controller.finderTagColumns == nil)
        #expect(dots(try rig.cell(.project(p.id))) == nil)
    }

    /// Not a check: a picture of the rows for a person to look at, light and
    /// dark, attached to the result bundle (`xcresulttool export attachments`).
    @Test func renderTheRowsForAPerson() async throws {
        for appearance in [NSAppearance.Name.aqua, .darkAqua] {
            let rig = try Rig()
            let folder = rig.index.addFolder(name: "Client A")
            let a = try rig.project("Checkout usability", tags: ["Orange\n7", "Blue\n4", "Red\n6"],
                                    count: 12, access: true)
            try rig.project("Onboarding diary study, round two", tags: ["Purple\n1"], count: 8)
            try rig.project("Pricing page", count: 15, access: true)
            let k = try rig.project("Kiosk pilot", tags: ["Green\n2"], count: 6)
            try rig.project("Panel study", tags: ["Orange\n7", "Blue\n4"], count: 104)
            try rig.project("Field notes", tags: ["Draft\n0"], count: 3)
            _ = folder
            await rig.show(twoLine: k.id, appearance: appearance)
            let outline = rig.controller.outlineView
            _ = (outline, a)
            let view = try #require(rig.window?.contentView)
            view.layoutSubtreeIfNeeded()
            let rep = try #require(view.bitmapImageRepForCachingDisplay(in: view.bounds))
            view.cacheDisplay(in: view.bounds, to: rep)
            let png = try #require(rep.representation(using: .png, properties: [:]))
            Attachment.record(png, named: "finder-tags-\(appearance == .aqua ? "light" : "dark").png")
        }
    }
}
