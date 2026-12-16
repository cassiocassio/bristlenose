import AppKit
import Foundation
import Testing
@testable import Bristlenose

/// Setting colours (`docs/design-finder-tags.md`, step 3): a project folder's
/// Finder tags through the writer, a sidebar folder's colours in
/// `projects.json`, and the palette menu both share.
@MainActor
@Suite("Finder tag setting")
struct FinderTagSettingTests {

    @MainActor private final class Rig {
        let index: ProjectIndex
        let root: URL
        let file: URL

        init(cap: Int = ProjectIndex.maxConcurrentWatchers, enabled: Bool = true) throws {
            root = FileManager.default.temporaryDirectory
                .appendingPathComponent("bn-tag-set-\(UUID().uuidString)")
            try FileManager.default.createDirectory(at: root, withIntermediateDirectories: true)
            file = root.appendingPathComponent("projects.json")
            index = ProjectIndex(fileURL: file)
            index.watcherCap = cap
            index.finderTagsEnabled = { enabled }
        }

        deinit { try? FileManager.default.removeItem(at: root) }

        func folder(_ name: String, tags: [String] = []) throws -> URL {
            let dir = root.appendingPathComponent(name)
            try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
            if !tags.isEmpty {
                let data = try PropertyListSerialization.data(fromPropertyList: tags,
                                                              format: .binary, options: 0)
                _ = data.withUnsafeBytes {
                    setxattr(dir.path, FinderTagReader.attributeName, $0.baseAddress, data.count, 0, 0)
                }
            }
            return dir
        }

        /// Every write, then every read they asked for.
        func settle() async {
            for write in index.finderTagWritesInFlight { await write.value }
            var last: Task<Void, Never>?
            while let read = index.finderTagRead, read != last {
                last = read
                await read.value
            }
        }
    }

    private func stored(_ url: URL) -> [String] {
        guard case .success(let entries) = FinderTagWriter.rawEntries(atPath: url.path) else { return [] }
        return entries.compactMap { $0 as? String }
    }

    // MARK: Projects

    @Test func aColourSetOnAProjectIsWrittenAndReadBack() async throws {
        let rig = try Rig()
        let dir = try rig.folder("study", tags: ["Client: Acme\n0"])
        let project = rig.index.addProject(name: "study", path: dir.path)
        await rig.settle()

        rig.index.setFinderTagColour(6, on: true, projectID: project.id)
        await rig.settle()
        #expect(stored(dir) == ["Client: Acme\n0", "\(FinderTagColour.labelName(6))\n6"])
        #expect(rig.index.finderTags[project.id]?.map(\.colour) == [0, 6])

        rig.index.setFinderTagColour(6, on: false, projectID: project.id)
        await rig.settle()
        #expect(stored(dir) == ["Client: Acme\n0"], "taking red off must leave the custom tag")
        #expect(rig.index.finderTags[project.id] == [FinderTag(name: "Client: Acme", colour: 0)])
    }

    /// Several ticks on one project land in the order asked, even when the
    /// first is slow: its writes are chained, though the queue is concurrent.
    @Test func writesLandInTheOrderAsked() async throws {
        let rig = try Rig()
        let dir = try rig.folder("study")
        let project = rig.index.addProject(name: "study", path: dir.path)
        await rig.settle()
        let real = rig.index.writeFinderTagColourAt
        rig.index.writeFinderTagColourAt = { request in
            if request.colour == 6 { usleep(150_000) }
            return real(request)
        }
        for colour in [6, 4, 2] { rig.index.setFinderTagColour(colour, on: true, projectID: project.id) }
        rig.index.setFinderTagColour(4, on: false, projectID: project.id)
        await rig.settle()
        #expect(stored(dir).map { $0.split(separator: "\n").last.map(String.init) } == ["6", "2"])
    }

    /// A share that has stopped answering holds up its own project's ticks
    /// only; another project's land meanwhile.
    @Test func aHungWriteHoldsUpNoOtherProject() async throws {
        let rig = try Rig()
        let stuckDir = try rig.folder("stuck")
        let stuck = rig.index.addProject(name: "stuck", path: stuckDir.path)
        let fineDir = try rig.folder("fine")
        let fine = rig.index.addProject(name: "fine", path: fineDir.path)
        await rig.settle()
        let release = DispatchSemaphore(value: 0)
        let real = rig.index.writeFinderTagColourAt
        rig.index.writeFinderTagColourAt = { request in
            if request.path == stuckDir.path { release.wait() }
            return real(request)
        }
        rig.index.setFinderTagColour(6, on: true, projectID: stuck.id)
        rig.index.setFinderTagColour(4, on: true, projectID: fine.id)
        // A deadline, not an await on the write: if the healthy write were
        // stuck behind the hung one, awaiting it would hang the suite. Long,
        // because each write starts on the main actor, and a full run on a
        // 3-CPU macOS 15 guest kept it from starting for more than 5 s (16 Dec 2026).
        let deadline = Date().addingTimeInterval(90)
        while stored(fineDir).isEmpty, Date() < deadline { try await Task.sleep(nanoseconds: 20_000_000) }
        #expect(stored(fineDir) == ["\(FinderTagColour.labelName(4))\n4"])
        #expect(stored(stuckDir) == [])
        release.signal()
        await rig.settle()
        #expect(stored(stuckDir) == ["\(FinderTagColour.labelName(6))\n6"])
    }

    /// A tick queued behind a slow write is asked again when its turn comes:
    /// a project removed meanwhile is not written.
    @Test func aQueuedWriteForARemovedProjectDoesNotRun() async throws {
        let rig = try Rig()
        let dir = try rig.folder("study")
        let project = rig.index.addProject(name: "study", path: dir.path)
        await rig.settle()
        let release = DispatchSemaphore(value: 0)
        let calls = Calls()
        let real = rig.index.writeFinderTagColourAt
        rig.index.writeFinderTagColourAt = { request in
            calls.add(request.colour)
            if request.colour == 6 { release.wait() }
            return real(request)
        }
        rig.index.setFinderTagColour(6, on: true, projectID: project.id)
        rig.index.setFinderTagColour(4, on: true, projectID: project.id)
        while calls.colours.isEmpty { await Task.yield() }
        rig.index.removeProject(id: project.id)
        release.signal()
        await rig.settle()
        #expect(calls.colours == [6], "the queued write ran for a project that was gone")
    }

    /// No lease, no write: past the watcher cap a project's folder is not
    /// touched, as it is not read.
    @Test func aProjectWithoutALeaseIsNotWritten() async throws {
        let rig = try Rig(cap: 1)
        let a = rig.index.addProject(name: "a", path: try rig.folder("a").path)
        let bDir = try rig.folder("b")
        let b = rig.index.addProject(name: "b", path: bDir.path)
        await rig.settle()
        let unleased = [a, b].first { !rig.index.holdsLease(projectID: $0.id) }
        let target = try #require(unleased, "the cap should leave one project without a lease")
        rig.index.setFinderTagColour(6, on: true, projectID: target.id)
        await rig.settle()
        #expect(stored(URL(fileURLWithPath: target.path)) == [])
    }

    @Test func withTheFlagOffNothingIsWritten() async throws {
        let rig = try Rig(enabled: false)
        let dir = try rig.folder("study")
        let project = rig.index.addProject(name: "study", path: dir.path)
        rig.index.setFinderTagColour(6, on: true, projectID: project.id)
        await rig.settle()
        #expect(rig.index.finderTagWritesInFlight.isEmpty)
        #expect(stored(dir) == [])
    }

    // MARK: Sidebar folders

    @Test func aFoldersColoursAreKeptInOrderAndSaved() throws {
        let rig = try Rig()
        let folder = rig.index.addFolder(name: "Clients")
        rig.index.setFolderColour(4, on: true, folderID: folder.id)
        rig.index.setFolderColour(6, on: true, folderID: folder.id)
        rig.index.setFolderColour(6, on: true, folderID: folder.id)   // already on
        rig.index.setFolderColour(9, on: true, folderID: folder.id)   // not a colour
        #expect(rig.index.folders.first?.colours == [4, 6])
        rig.index.setFolderColour(4, on: false, folderID: folder.id)
        #expect(rig.index.folders.first?.colours == [6])

        let reopened = ProjectIndex(fileURL: rig.file)
        #expect(reopened.folders.first { $0.id == folder.id }?.colours == [6])
    }

    /// A folder with no colours writes exactly what it wrote before the
    /// feature, and a file from before it reads back with none.
    @Test func aFolderWithNoColoursIsStoredAsBefore() throws {
        let plain = Folder(id: UUID(), name: "Plain")
        let object = try JSONSerialization.jsonObject(with: JSONEncoder().encode(plain)) as? [String: Any]
        #expect(Set(object?.keys ?? [:].keys) == ["id", "name", "collapsed", "position", "created_at"])
        let old = #"{"id":"\#(UUID().uuidString)","name":"Old"}"#
        #expect(try JSONDecoder().decode(Folder.self, from: Data(old.utf8)).colours == [])
        var coloured = plain
        coloured.colours = [7, 3]
        let back = try JSONDecoder().decode(Folder.self, from: JSONEncoder().encode(coloured))
        #expect(back.colours == [7, 3])
    }

    /// Deleting a coloured folder and undoing it brings the colours back:
    /// they travel with the folder (`restoreFolder`).
    @Test func undoingADeleteKeepsTheColours() throws {
        let rig = try Rig()
        let folder = rig.index.addFolder(name: "Clients")
        rig.index.setFolderColour(5, on: true, folderID: folder.id)
        let removed = try #require(rig.index.removeFolder(id: folder.id))
        rig.index.restoreFolder(removed)
        #expect(rig.index.folders.first { $0.id == folder.id }?.colours == [5])
    }

    @Test func aFoldersColoursWidenTheColumn() {
        var folder = Folder(id: UUID(), name: "Clients")
        folder.colours = [6, 4, 2, 1]
        let columns = FinderTagColumns.compute(tags: [:], projects: [], folders: [folder])
        #expect(columns.dotsWidth == FinderTagColumns.width(dots: 3))
    }

    // MARK: The palette

    @Test func thePaletteShowsWhatIsAppliedInFindersOrder() throws {
        let item = FinderTagPalette.menuItem(applied: [4, 6], i18n: I18n()) { _, _ in }
        let row = try #require(item.view as? FinderTagPaletteRowView)
        #expect(item.submenu == nil)
        #expect(row.swatches.map(\.number) == FinderTagPalette.order)
        #expect(row.swatches.map(\.name) == FinderTagPalette.order.map(FinderTagColour.labelName))
        #expect(FinderTagPalette.selection(in: item) == [4, 6])
    }

    /// A press on a swatch reaches `onChange` as the colour it flipped;
    /// building the row with colours applied fires nothing.
    @Test func aPressInThePaletteIsReported() throws {
        let seen = Calls()
        let item = FinderTagPalette.menuItem(applied: [6], i18n: I18n()) { colour, on in seen.add(on ? colour : -colour) }
        let row = try #require(item.view as? FinderTagPaletteRowView)
        #expect(seen.colours == [])
        row.press(4)
        row.press(6)
        #expect(seen.colours == [4, -6])
        #expect(FinderTagPalette.selection(in: item) == [4])
    }

    // MARK: The palette row's state

    /// Finder's marks: a tick on an applied colour; under the pointer, "+"
    /// on one that isn't and "×" on one that is.
    @Test func eachSwatchCarriesFindersMark() {
        var state = FinderTagPaletteState(order: FinderTagPalette.order, applied: [6, 2])
        #expect(state.mark(for: 6) == .tick)
        #expect(state.mark(for: 4) == .none)
        state.hovered = 4
        #expect(state.mark(for: 4) == .add)
        #expect(state.mark(for: 6) == .tick)
        state.hovered = 6
        #expect(state.mark(for: 6) == .remove)
        #expect(state.mark(for: 4) == .none)
    }

    @Test func aPressFlipsOneColour() {
        var state = FinderTagPaletteState(order: FinderTagPalette.order, applied: [6])
        let on = state.press(4)
        #expect(on?.colour == 4 && on?.on == true)
        let off = state.press(6)
        #expect(off?.colour == 6 && off?.on == false)
        #expect(state.applied == [4])
        #expect(state.press(9) == nil)
        #expect(state.applied == [4])
    }

    @Test func aColourTheRowDoesNotShowIsNotApplied() {
        let state = FinderTagPaletteState(order: [6, 7], applied: [6, 0, 9])
        #expect(state.applied == [6])
    }

    /// The release of the click that opened the menu, over the row before
    /// the pointer has moved or pressed in it, chooses nothing.
    @Test func aReleaseCountsOnlyOnceThePointerHasActedInTheRow() {
        var state = FinderTagPaletteState(order: FinderTagPalette.order, applied: [])
        #expect(state.release(over: 4) == nil)
        #expect(state.applied.isEmpty)
        state.arm()
        #expect(state.release(over: nil) == nil)
        let change = state.release(over: 4)
        #expect(change?.colour == 4 && change?.on == true)
        #expect(state.applied == [4])
    }

    // MARK: The palette row's geometry

    /// A swatch grows about its own centre, and every mark sits on that
    /// centre whatever its size: the placement macOS 27's palette gets wrong.
    @Test func marksAreCentredOnTheSwatchAtEverySize() {
        let layout = FinderTagPaletteLayout(count: 7)
        for i in 0..<7 {
            let centre = layout.centre(of: i)
            for grown in [false, true] {
                let swatch = layout.swatch(i, grown: grown)
                #expect(swatch.midX == centre.x && swatch.midY == centre.y)
                for size in [CGSize(width: 6, height: 5), CGSize(width: 11, height: 12)] {
                    let mark = FinderTagPaletteRowView.markRect(size, on: swatch)
                    #expect(mark.midX == centre.x && mark.midY == centre.y)
                    #expect(mark.size == size)
                }
            }
            #expect(layout.swatch(i, grown: false).width == FinderTagPaletteLayout.diameter)
            #expect(layout.swatch(i, grown: true).width == FinderTagPaletteLayout.hoverDiameter)
        }
    }

    @Test func everyMarkHasASymbol() {
        #expect(FinderTagPaletteRowView.symbol(for: .none) == nil)
        for mark: FinderTagPaletteState.Mark in [.tick, .add, .remove] {
            #expect(FinderTagPaletteRowView.symbol(for: mark) != nil)
        }
    }

    /// The pointer is always over one swatch or none: each owns a cell one
    /// pitch wide, so there is no dead gap and no overlap.
    @Test func thePointerFindsTheSwatchWhoseCellItIsIn() {
        let layout = FinderTagPaletteLayout(count: 7)
        let half = FinderTagPaletteLayout.pitch / 2
        for i in 0..<7 {
            let c = layout.centre(of: i)
            #expect(layout.index(at: c) == i)
            #expect(layout.index(at: CGPoint(x: c.x - half + 0.5, y: c.y)) == i)
            #expect(layout.index(at: CGPoint(x: c.x + half - 0.5, y: c.y)) == i)
        }
        #expect(layout.index(at: CGPoint(x: 1, y: 10)) == nil)
        #expect(layout.index(at: CGPoint(x: layout.centre(of: 6).x + half + 1, y: 10)) == nil)
        #expect(layout.index(at: CGPoint(x: layout.centre(of: 0).x, y: -1)) == nil)
        #expect(layout.index(at: CGPoint(x: layout.centre(of: 0).x,
                                         y: FinderTagPaletteLayout.height + 1)) == nil)
    }

    // MARK: The palette row's caption

    private func english() throws -> I18n {
        let i18n = I18n()
        i18n.configure(localesDirectory: try #require(I18n.findLocalesDirectory()))
        i18n.setLocale("en")
        return i18n
    }

    /// Under the pointer the caption names the colour and what a click does,
    /// in Finder's words; with the pointer on no swatch it is blank.
    @Test func theCaptionSaysWhatAClickWouldDo() throws {
        let item = FinderTagPalette.menuItem(applied: [6], i18n: try english()) { _, _ in }
        let row = try #require(item.view as? FinderTagPaletteRowView)
        #expect(row.captionText == nil)
        row.setHovered(4)
        #expect(row.captionText == "Add “\(FinderTagColour.labelName(4))”")
        row.setHovered(6)
        #expect(row.captionText == "Remove “\(FinderTagColour.labelName(6))”")
        row.setHovered(nil)
        #expect(row.captionText == nil)
    }

    /// The caption follows a press: the colour just added now offers removal.
    @Test func theCaptionFollowsAPress() throws {
        var state = FinderTagPaletteState(order: FinderTagPalette.order, applied: [])
        state.hovered = 2
        #expect(state.caption?.colour == 2 && state.caption?.removes == false)
        _ = state.press(2)
        #expect(state.caption?.removes == true)
        // And the label shown says so.
        let row = try #require(FinderTagPalette.menuItem(applied: [], i18n: try english()) { _, _ in }.view
            as? FinderTagPaletteRowView)
        row.setHovered(2)
        row.press(2)
        #expect(row.captionText == "Remove “\(FinderTagColour.labelName(2))”")
    }

    /// Finder's word order, not ours: the name goes where each language puts it.
    @Test func theCaptionKeepsEachLanguagesWordOrder() {
        let german = FinderTagPaletteRowView.CaptionFormats(add: "„%@“ hinzufügen", remove: "„%@“ entfernen")
        #expect(german.text(removes: false, name: "Rot") == "„Rot“ hinzufügen")
        #expect(german.text(removes: true, name: "Lila") == "„Lila“ entfernen")
    }

    /// The row is as wide as its widest caption from the start, so hovering
    /// never widens the menu and no caption is cut short.
    @Test func theRowIsWideEnoughForEveryCaption() throws {
        let long = FinderTagPaletteRowView.CaptionFormats(add: "Добавить тег «%@»", remove: "Удалить тег «%@»")
        let swatches = FinderTagPalette.order.map {
            FinderTagPaletteRowView.Swatch(number: $0, colour: .systemRed, name: $0 == 7 ? "Оранжевый" : "Серый")
        }
        let row = FinderTagPaletteRowView(swatches: swatches, applied: [], captionFormats: long) { _, _ in }
        let widest = FinderTagPaletteRowView.widestCaption(swatches, long)
        let layout = FinderTagPaletteLayout(count: 7)
        // Russian's longest caption is wider than the swatches' column: the
        // case where the caption, not the swatches, sets the row's width.
        #expect(layout.width(widestCaption: widest) > layout.width)
        #expect(row.frame.width == layout.width(widestCaption: widest))
        #expect(layout.captionRect(width: row.frame.width).width >= widest)
        for number in FinderTagPalette.order {
            row.setHovered(number)
            let text = try #require(row.captionText)
            let size = (text as NSString).size(withAttributes: FinderTagPaletteRowView.captionAttributes)
            #expect(size.width <= layout.captionRect(width: row.frame.width).width)
            // The label as laid out holds its whole text, under the swatches.
            row.layoutSubtreeIfNeeded()
            let label = row.captionLabel
            #expect(label.cell!.cellSize.width <= label.frame.width)
            #expect(label.frame.minY >= FinderTagPaletteLayout.height)
            #expect(label.frame.maxX <= row.bounds.maxX)
        }
        // A short caption never narrows the row below its swatches.
        let short = FinderTagPaletteRowView.CaptionFormats(add: "%@", remove: "%@")
        #expect(layout.width(widestCaption: FinderTagPaletteRowView.widestCaption(swatches, short)) >= layout.width)
        #expect(row.frame.height == FinderTagPaletteLayout.height + FinderTagPaletteLayout.captionHeight)
    }

    /// The caption is a stock label in a disabled item's grey, which AppKit
    /// draws in a menu as it draws its own dimmed titles, and VoiceOver
    /// skips it: each swatch already says its name and state.
    @Test func theCaptionIsALabelInTheDimmedGrey() throws {
        let row = try #require(FinderTagPalette.menuItem(applied: [], i18n: try english()) { _, _ in }.view
            as? FinderTagPaletteRowView)
        #expect(row.captionLabel.superview === row)
        #expect(row.captionLabel.textColor == .disabledControlTextColor)
        #expect(!row.captionLabel.isAccessibilityElement())
        #expect(row.captionLabel.isHidden)
        row.setHovered(4)
        #expect(!row.captionLabel.isHidden)
    }

    /// The caption line sits under the swatches, and the pointer on it is on
    /// no swatch: the caption blanks rather than the row changing size.
    @Test func theCaptionLineIsBelowTheSwatches() {
        let layout = FinderTagPaletteLayout(count: 7)
        let caption = layout.captionRect(width: 300)
        #expect(caption.minY >= FinderTagPaletteLayout.height)
        #expect(caption.minX == FinderTagPaletteLayout.leading)
        #expect(layout.index(at: CGPoint(x: layout.centre(of: 0).x, y: caption.midY)) == nil)
    }

    // MARK: The palette row for VoiceOver

    @Test func eachSwatchIsACheckboxNamedForItsColour() throws {
        let seen = Calls()
        let item = FinderTagPalette.menuItem(applied: [6], i18n: I18n()) { colour, on in seen.add(on ? colour : -colour) }
        let row = try #require(item.view as? FinderTagPaletteRowView)
        let children = try #require(row.accessibilityChildren() as? [NSAccessibilityElement])
        #expect(children.count == 7)
        #expect(children.map { $0.accessibilityRole() } == Array(repeating: .checkBox, count: 7))
        #expect(children.map { $0.accessibilityLabel() } == FinderTagPalette.order.map(FinderTagColour.labelName))
        let red = try #require(FinderTagPalette.order.firstIndex(of: 6))
        let blue = try #require(FinderTagPalette.order.firstIndex(of: 4))
        #expect(children[red].accessibilityValue() as? NSNumber == 1)
        #expect(children[blue].accessibilityValue() as? NSNumber == 0)
        #expect(children[blue].accessibilityPerformPress())
        #expect(children[blue].accessibilityValue() as? NSNumber == 1)
        #expect(seen.colours == [4])
    }

    /// A custom tag that is red doesn't tick red, because unticking it would
    /// not take the custom tag off; iCloud's rewrite to 1 still ticks red.
    @Test func theAppliedColoursAreTheStandardNames() {
        let standard = FinderTagColour.standardNames(fileLabels: [])
        let applied = FinderTagColour.applied([FinderTag(name: "Urgent", colour: 6),
                                               FinderTag(name: "red", colour: 1),
                                               FinderTag(name: "Blue", colour: 4)],
                                              standard: standard)
        #expect(applied == [6, 4])
    }
}

private final class Calls: @unchecked Sendable {
    private let lock = NSLock()
    private var stored: [Int] = []
    func add(_ colour: Int) { lock.withLock { stored.append(colour) } }
    var colours: [Int] { lock.withLock { stored } }
}
