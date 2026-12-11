import Foundation
import Testing
@testable import Bristlenose

/// The sidebar's undo history (`UndoableRemovalStore`, 11 Dec 2026): many
/// steps with Redo, as Finder's is, holding colour changes beside removals.
/// The owner's check in Finder was colour, colour, ⌘Z (the first colour only),
/// ⌘Z (no colour); these tests hold the app to the same.
@MainActor
@Suite("Sidebar undo history")
struct SidebarUndoHistoryTests {

    @MainActor private final class Rig {
        let index: ProjectIndex
        let store = UndoableRemovalStore()
        let root: URL

        init() throws {
            root = FileManager.default.temporaryDirectory
                .appendingPathComponent("bn-sidebar-undo-\(UUID().uuidString)")
            try FileManager.default.createDirectory(at: root, withIntermediateDirectories: true)
            index = ProjectIndex(fileURL: root.appendingPathComponent("projects.json"))
            index.finderTagsEnabled = { true }
            store.setProjectIndex(index)
        }

        deinit { try? FileManager.default.removeItem(at: root) }

        func project(_ name: String) async throws -> (Project, URL) {
            let dir = root.appendingPathComponent(name)
            try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
            let project = index.addProject(name: name, path: dir.path)
            await settle()
            return (project, dir)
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

    private func tag(_ colour: Int) -> String { "\(FinderTagColour.labelName(colour))\n\(colour)" }

    private func english() throws -> I18n {
        let i18n = I18n()
        i18n.configure(localesDirectory: try #require(I18n.findLocalesDirectory()))
        i18n.setLocale("en")
        return i18n
    }

    // MARK: Colours on a study's folder

    @Test func colourHistoryStepsBackOneAtATimeLikeFinder() async throws {
        let rig = try Rig()
        let (project, dir) = try await rig.project("study")

        rig.index.setFinderTagColour(6, on: true, projectID: project.id)
        rig.index.setFinderTagColour(4, on: true, projectID: project.id)
        await rig.settle()
        #expect(stored(dir) == [tag(6), tag(4)])

        rig.store.undo()
        await rig.settle()
        #expect(stored(dir) == [tag(6)], "the first colour only")
        rig.store.undo()
        await rig.settle()
        #expect(stored(dir) == [], "no colour")
        #expect(!rig.store.hasPending)

        rig.store.redo()
        await rig.settle()
        #expect(stored(dir) == [tag(6)])
        rig.store.redo()
        await rig.settle()
        #expect(stored(dir) == [tag(6), tag(4)])
        #expect(!rig.store.canRedo)
    }

    @Test func theEditMenuNamesTheColourAsFinderDoes() async throws {
        let rig = try Rig()
        let i18n = try english()
        let (project, _) = try await rig.project("study")
        let blue = FinderTagColour.labelName(4)

        rig.index.setFinderTagColour(4, on: true, projectID: project.id)
        await rig.settle()
        #expect(rig.store.undoLabel(i18n) == "Undo Add \u{201C}\(blue)\u{201D} Tag")
        rig.index.setFinderTagColour(4, on: false, projectID: project.id)
        await rig.settle()
        #expect(rig.store.undoLabel(i18n) == "Undo Remove \u{201C}\(blue)\u{201D} Tag")
        rig.store.undo()
        await rig.settle()
        #expect(rig.store.redoLabel(i18n) == "Redo Remove \u{201C}\(blue)\u{201D} Tag")
    }

    /// Undo puts the earlier tags back exactly only if nothing touched the
    /// folder since; a tag added in Finder meanwhile stays.
    @Test func aChangeMadeInFinderMeanwhileIsKept() async throws {
        let rig = try Rig()
        let (project, dir) = try await rig.project("study")

        rig.index.setFinderTagColour(6, on: true, projectID: project.id)
        await rig.settle()
        // Finder adds a custom tag after ours.
        #expect(FinderTagWriter.write([tag(6), "Work\n0"], atPath: dir.path) == nil)

        rig.store.undo()
        await rig.settle()
        #expect(stored(dir) == ["Work\n0"])
    }

    /// Untick then re-tick is not the identity (it moves a tag to the end), so
    /// undo writes back what was there, not the opposite tick.
    @Test func undoPutsBackTheOrderAsWell() async throws {
        let rig = try Rig()
        let (project, dir) = try await rig.project("study")
        #expect(FinderTagWriter.write([tag(6), tag(4)], atPath: dir.path) == nil)

        rig.index.setFinderTagColour(6, on: false, projectID: project.id)
        await rig.settle()
        #expect(stored(dir) == [tag(4)])
        rig.store.undo()
        await rig.settle()
        #expect(stored(dir) == [tag(6), tag(4)])
    }

    @Test func aTickThatChangedNothingIsNotAStep() async throws {
        let rig = try Rig()
        let (project, _) = try await rig.project("study")

        rig.index.setFinderTagColour(6, on: true, projectID: project.id)
        await rig.settle()
        rig.index.setFinderTagColour(6, on: true, projectID: project.id)
        await rig.settle()
        #expect(rig.store.undoSteps.count == 1)
    }

    /// ⌘Z pressed while the tick is still being written waits for it, then
    /// undoes it: the history is in the order the researcher acted.
    @Test func anUndoPressedDuringItsWriteWaitsForIt() async throws {
        let rig = try Rig()
        let (project, dir) = try await rig.project("study")
        let release = DispatchSemaphore(value: 0)
        let real = rig.index.writeFinderTagColourAt
        rig.index.writeFinderTagColourAt = { request in
            // A deadline, so a second write (an undo that re-ticks rather
            // than restores) fails the test instead of hanging it.
            _ = release.wait(timeout: .now() + 3)
            return real(request)
        }

        rig.index.setFinderTagColour(6, on: true, projectID: project.id)
        #expect(rig.store.hasPending, "recorded when ticked, not when written")
        rig.store.undo()
        release.signal()
        await rig.settle()
        #expect(stored(dir) == [])
    }

    // MARK: Colours on a sidebar folder

    @Test func aFoldersColoursUndoAndRedo() throws {
        let rig = try Rig()
        let i18n = try english()
        let folder = rig.index.addFolder(name: "Client A")

        rig.index.setFolderColour(5, on: true, folderID: folder.id)
        rig.index.setFolderColour(2, on: true, folderID: folder.id)
        #expect(rig.store.undoLabel(i18n) == "Undo Add \u{201C}\(FinderTagColour.labelName(2))\u{201D} Tag")
        rig.store.undo()
        #expect(rig.index.folders.first?.colours == [5])
        rig.store.undo()
        #expect(rig.index.folders.first?.colours == [])
        rig.store.redo()
        #expect(rig.index.folders.first?.colours == [5])
        #expect(rig.store.undoSteps.count == 1, "undo and redo don't record themselves")
    }

    // MARK: Removals

    @Test func redoRemovesAgainAndUndoBringsBackAgain() throws {
        let rig = try Rig()
        let index = rig.index

        let a = index.addProject(name: "Alpha", path: "/tmp/a")
        let store = rig.store
        var discarded: [UUID] = []
        store.setRemovalHooks(canRemove: { _ in true }, willRemove: { discarded.append($0) })

        store.removeFromSidebar(a)
        store.undo()
        #expect(store.canRedo)
        store.redo()
        #expect(!index.projects.contains { $0.id == a.id }, "redo removes it again")
        #expect(discarded == [a.id], "and stops its sidecar, as Remove does")
        #expect(store.pendingName == "Alpha")
        store.undo()
        #expect(index.projects.contains { $0.id == a.id })
    }

    @Test func redoLeavesAStudyThatIsRunningNow() throws {
        let rig = try Rig()
        let index = rig.index

        let a = index.addProject(name: "Alpha", path: "/tmp/a")
        let store = rig.store
        store.setRemovalHooks(canRemove: { $0 != a.id }, willRemove: { _ in })

        store.removeFromSidebar(a)
        store.undo()
        store.redo()
        #expect(index.projects.contains { $0.id == a.id })
        #expect(!store.hasPending, "nothing was removed, so nothing to undo")
    }

    @Test func aNewActClearsRedo() throws {
        let rig = try Rig()
        let index = rig.index

        let a = index.addProject(name: "Alpha", path: "/tmp/a")
        let b = index.addProject(name: "Beta", path: "/tmp/b")
        let store = rig.store

        store.removeFromSidebar(a)
        store.undo()
        store.removeFromSidebar(b)
        #expect(!store.canRedo)
    }

    // MARK: Against the report

    @Test func aNewReportActClearsTheSidebarsHistory() throws {
        let rig = try Rig()
        let folder = rig.index.addFolder(name: "Client A")
        let bridge = BridgeHandler()
        bridge.removalStore = rig.store
        bridge.handleMessage(["type": "undo-state", "canUndo": false, "canRedo": false,
                              "undoLabel": NSNull(), "redoLabel": NSNull(), "pushes": 0])

        rig.index.setFolderColour(5, on: true, folderID: folder.id)
        rig.index.setFolderColour(2, on: true, folderID: folder.id)
        rig.store.undo()
        bridge.handleMessage(["type": "undo-state", "canUndo": true, "canRedo": false,
                              "undoLabel": "Undo Star", "redoLabel": NSNull(), "pushes": 1])
        #expect(!rig.store.hasPending)
        #expect(!rig.store.canRedo)
    }

    @Test func redoTakesFromTheSidebarFirstAndAFieldBeforeEither() {
        #expect(EditRedoRoute.resolve(sidebarCanRedo: true, reportCanRedo: true) == .sidebar)
        #expect(EditRedoRoute.resolve(sidebarCanRedo: false, reportCanRedo: true) == .report)
        #expect(EditRedoRoute.resolve(sidebarCanRedo: false, reportCanRedo: false) == .none)
        #expect(EditRedoRoute.resolve(textEditing: true, sidebarCanRedo: true,
                                      reportCanRedo: true) == .textField)
    }

    /// Undoing past the sidebar into the report drops the sidebar's redo, so
    /// Redo never replays a sidebar act ahead of a report one undone after it.
    @Test func undoingIntoTheReportDropsTheSidebarsRedo() throws {
        let rig = try Rig()
        let folder = rig.index.addFolder(name: "Client A")
        rig.index.setFolderColour(5, on: true, folderID: folder.id)
        rig.store.undo()
        #expect(rig.store.canRedo)
        rig.store.reportUndone()
        #expect(!rig.store.canRedo)
    }

    // MARK: Redo across the two histories (audit gap 2, `docs/design-undo.md`)

    private func undoState(canUndo: Bool, canRedo: Bool, pushes: Int) -> [String: Any] {
        ["type": "undo-state", "canUndo": canUndo, "canRedo": canRedo,
         "undoLabel": canUndo ? "Undo Star" : NSNull(), "redoLabel": canRedo ? "Redo Star" : NSNull(),
         "pushes": pushes]
    }

    /// Where Redo goes, decided as the Edit menu decides it.
    private func redoRoute(_ rig: Rig, _ bridge: BridgeHandler) -> EditRedoRoute {
        EditRedoRoute.resolve(sidebarCanRedo: rig.store.canRedo,
                              reportCanRedo: bridge.canRedo && rig.store.reportRedoAllowed)
    }

    /// Star, ⌘Z, remove a study, ⇧⌘Z: in one history the removal cleared the
    /// star's redo, so Redo has nothing to do. It used to bring the star back,
    /// out of order.
    @Test func aSidebarActHoldsBackTheReportsOlderRedo() throws {
        let rig = try Rig()
        let bridge = BridgeHandler()
        bridge.removalStore = rig.store
        let study = rig.index.addProject(name: "Alpha", path: "/tmp/a")

        bridge.handleMessage(undoState(canUndo: true, canRedo: false, pushes: 1))   // star
        rig.store.reportUndone()                                                  // ⌘Z
        bridge.handleMessage(undoState(canUndo: false, canRedo: true, pushes: 1))
        #expect(redoRoute(rig, bridge) == .report)

        rig.store.removeFromSidebar(study)
        #expect(redoRoute(rig, bridge) == .none, "the star's redo is older than the removal")
    }

    /// What ⌘Z takes from the report after a sidebar act is newer than it, so
    /// Redo may put back exactly those steps, and no further.
    @Test func reportStepsUndoneAfterASidebarActCanBeRedone() throws {
        let rig = try Rig()
        let bridge = BridgeHandler()
        bridge.removalStore = rig.store
        let study = rig.index.addProject(name: "Alpha", path: "/tmp/a")
        bridge.handleMessage(undoState(canUndo: true, canRedo: true, pushes: 2))

        rig.store.removeFromSidebar(study)
        rig.store.undo()                       // the removal, back
        rig.store.reportUndone()               // ⌘Z on into the report
        #expect(redoRoute(rig, bridge) == .report)
        rig.store.reportRedone()               // ⇧⌘Z puts that one back
        #expect(redoRoute(rig, bridge) == .none, "the report's next redo predates the removal")
    }

    /// A new act on the report clears its own redo, so the hold has done its job.
    @Test func aNewReportActLiftsTheHold() throws {
        let rig = try Rig()
        let bridge = BridgeHandler()
        bridge.removalStore = rig.store
        let study = rig.index.addProject(name: "Alpha", path: "/tmp/a")
        bridge.handleMessage(undoState(canUndo: true, canRedo: false, pushes: 1))

        rig.store.removeFromSidebar(study)
        #expect(!rig.store.reportRedoAllowed)
        bridge.handleMessage(undoState(canUndo: true, canRedo: false, pushes: 2))
        #expect(rig.store.reportRedoAllowed)
    }
}
