import AppKit
import Foundation
import Testing
import UniformTypeIdentifiers
@testable import Bristlenose

/// The AppKit sidebar's answers to a drop, and what it does with a row the
/// model selects or reveals, driven through the real `SidebarOutlineController`
/// (20 Oct 2026).
///
/// - R48: a Finder drag of files the pipeline can't ingest got a "+" pointer,
///   was accepted, and then vanished without a word.
/// - R53: a study the model selected (a new one, or a re-dropped known folder)
///   could land scrolled out of sight.
/// - R58: ⌘N's new study lost its icon while its name was typed: the reveal's
///   end skips the reload that rebuilds the cell while a rename is open.
/// - R53 (flash): the drop's 0.4 s acknowledgement never reached this sidebar.
/// - Add Files offered a `.md`: the panel's types match by conformance.
@MainActor
private final class OutlineRig {
    let tempDir: URL
    let index: ProjectIndex
    let controller = SidebarOutlineController()

    init() {
        tempDir = FileManager.default.temporaryDirectory
            .appendingPathComponent("BristlenoseTests-outline-\(UUID().uuidString)")
        try? FileManager.default.createDirectory(at: tempDir, withIntermediateDirectories: true)
        index = ProjectIndex(fileURL: tempDir.appendingPathComponent("projects.json"))
        controller.projectIndex = index
        _ = controller.view
        controller.view.frame = NSRect(x: 0, y: 0, width: 240, height: 600)
    }

    var outlineView: NSOutlineView { controller.outlineView }

    func publish(selection: Set<SidebarSelection> = []) {
        controller.update(
            roots: OutlineTree.build(lenses: LensItem.all,
                                     projects: index.projects,
                                     folders: index.folders),
            selection: selection,
            activeTab: nil,
            lensesEnabled: true
        )
        controller.view.layoutSubtreeIfNeeded()
    }

    func row(of id: UUID) -> Int? {
        for r in 0..<outlineView.numberOfRows {
            if case .project(let pid)? = (outlineView.item(atRow: r) as? OutlineNode)?.kind, pid == id {
                return r
            }
        }
        return nil
    }

    func isVisible(_ id: UUID) -> Bool {
        guard let r = row(of: id) else { return false }
        return outlineView.visibleRect.contains(outlineView.rect(ofRow: r))
    }

    func cleanup() { try? FileManager.default.removeItem(at: tempDir) }
}

/// A Finder drag carrying `urls`, as `validateDrop` sees one.
private final class FakeDrag: NSObject, NSDraggingInfo {
    let pasteboard: NSPasteboard

    init(_ urls: [URL]) {
        pasteboard = NSPasteboard(name: NSPasteboard.Name("bn-test-drag-\(UUID().uuidString)"))
        pasteboard.clearContents()
        pasteboard.writeObjects(urls.map { $0 as NSURL })
    }

    var draggingPasteboard: NSPasteboard { pasteboard }
    var draggingDestinationWindow: NSWindow? { nil }
    var draggingSourceOperationMask: NSDragOperation { .copy }
    var draggingLocation: NSPoint { .zero }
    var draggedImageLocation: NSPoint { .zero }
    var draggedImage: NSImage? { nil }
    var draggingSource: Any? { nil }
    var draggingSequenceNumber: Int { 1 }
    func slideDraggedImage(to screenPoint: NSPoint) {}
    var draggingFormation: NSDraggingFormation = .default
    var animatesToDestination: Bool = false
    var numberOfValidItemsForDrop: Int = 0
    func enumerateDraggingItems(
        options enumOpts: NSDraggingItemEnumerationOptions = [],
        for view: NSView?,
        classes classArray: [AnyClass],
        searchOptions: [NSPasteboard.ReadingOptionKey: Any] = [:],
        using block: (NSDraggingItem, Int, UnsafeMutablePointer<ObjCBool>) -> Void
    ) {}
    var springLoadingHighlight: NSSpringLoadingHighlight { .none }
    func resetSpringLoading() {}

    func release() { pasteboard.releaseGlobally() }
}

@MainActor
@Suite("Sidebar drops and reveals")
struct SidebarOutlineDropAndRevealTests {

    // MARK: - R48: a drop of nothing ingestible is refused during the drag

    private func validate(_ rig: OutlineRig, _ urls: [URL], onto item: Any?) -> NSDragOperation {
        let drag = FakeDrag(urls)
        defer { drag.release() }
        return rig.controller.outlineView(
            rig.outlineView, validateDrop: drag,
            proposedItem: item, proposedChildIndex: NSOutlineViewDropOnItemIndex
        )
    }

    @Test func filesNothingCanIngestAreRefusedOnTheSidebar() {
        let rig = OutlineRig(); defer { rig.cleanup() }
        rig.publish()
        let pdf = rig.tempDir.appendingPathComponent("brief.pdf")
        let zip = rig.tempDir.appendingPathComponent("notes.zip")

        #expect(validate(rig, [pdf, zip], onto: nil) == [],
                "a drag the drop would discard showed the '+' pointer")
    }

    @Test func filesNothingCanIngestAreRefusedOnAStudy() {
        let rig = OutlineRig(); defer { rig.cleanup() }
        let study = rig.index.addProject(name: "Study", path: rig.tempDir.path)
        rig.publish()
        let row = try! #require(rig.row(of: study.id))
        let item = rig.outlineView.item(atRow: row)
        let pdf = rig.tempDir.appendingPathComponent("brief.pdf")

        #expect(validate(rig, [pdf], onto: item) == [])
    }

    /// AppKit gives the stronger half of the structural refusal: no row
    /// highlight and the native prohibited cursor before release. Limit this
    /// to direct projects by design — any directory inspection belongs
    /// to `SidebarFinderDrop.resolve` after a drop, not to validateDrop.
    @Test func aStudyRefusesADirectBNProjectDuringTheDragButAcceptsAWrapper() throws {
        let rig = OutlineRig(); defer { rig.cleanup() }
        let study = rig.index.addProject(name: "Target", path: rig.tempDir.path)
        let imported = rig.tempDir.appendingPathComponent("Imported", isDirectory: true)
        let marker = imported
            .appendingPathComponent("bristlenose-output/.bristlenose", isDirectory: true)
        try FileManager.default.createDirectory(at: marker, withIntermediateDirectories: true)
        try Data("{}".utf8).write(to: marker.appendingPathComponent("pipeline-manifest.json"))
        try #require(LocateFlow.folderLooksAnalysed(url: imported))
        rig.publish()
        let item = rig.outlineView.item(atRow: try #require(rig.row(of: study.id)))

        #expect(validate(rig, [imported], onto: item) == [])
        let wrapper = URL(fileURLWithPath: rig.tempDir.path, isDirectory: true)
        #expect(validate(rig, [wrapper], onto: item) == .copy)
        let placeholder = rig.index.addProject(name: "New Project", path: "")
        rig.publish()
        let emptyItem = rig.outlineView.item(atRow: try #require(rig.row(of: placeholder.id)))
        #expect(validate(rig, [imported], onto: emptyItem) == .copy)
    }

    @Test func aRecordingOrAFolderIsStillTaken() {
        let rig = OutlineRig(); defer { rig.cleanup() }
        rig.publish()
        let video = rig.tempDir.appendingPathComponent("Session 1.MOV")
        let folder = URL(fileURLWithPath: rig.tempDir.appendingPathComponent("Study").path,
                         isDirectory: true)
        let pdf = rig.tempDir.appendingPathComponent("brief.pdf")

        #expect(validate(rig, [video], onto: nil) == .copy)
        #expect(validate(rig, [folder], onto: nil) == .copy)
        // One ingestible file is enough; the drop handlers filter the rest.
        #expect(validate(rig, [pdf, video], onto: nil) == .copy)
    }

    @Test func theAddFilesPanelOffersWhatTheDropAccepts() {
        let types = ContentView.addFilesContentTypes
        #expect(!types.isEmpty)
        for ext in ["mov", "mp4", "m4a", "wav", "vtt", "srt", "docx", "txt"] {
            let t = try! #require(UTType(filenameExtension: ext))
            #expect(types.contains { t.conforms(to: $0) }, "Add Files greys out .\(ext)")
        }
        for ext in ["pdf", "zip", "key", "png"] {
            let t = try! #require(UTType(filenameExtension: ext))
            #expect(!types.contains { t.conforms(to: $0) }, "Add Files offers .\(ext), which is then dropped")
        }
    }

    @Test func theAddFilesPanelGreysOutWhatOnlyConformsToAnAcceptedType() throws {
        let rig = OutlineRig(); defer { rig.cleanup() }
        let delegate = ContentView.AddFilesPanelFilter.shared
        let panel = NSOpenPanel()
        func enabled(_ name: String) -> Bool {
            delegate.panel(panel, shouldEnable: rig.tempDir.appendingPathComponent(name))
        }
        let md = UTType(filenameExtension: "md")
        try #require(ContentView.addFilesContentTypes.contains { md?.conforms(to: $0) == true },
                     "the types alone no longer let a .md through; this test is moot")

        #expect(!enabled("notes.md"), "Add Files offers a .md, which is then dropped")
        #expect(!enabled("notes.markdown"))
        for name in ["interview.txt", "interview.vtt", "call.mov", "call.m4a", "brief.docx"] {
            #expect(enabled(name), "Add Files greys out \(name)")
        }
        let folder = rig.tempDir.appendingPathComponent("Round 2", isDirectory: false)
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        #expect(enabled("Round 2"), "a folder can't be opened to pick from")
    }

    // MARK: - R53: the drop's acknowledgement flash

    /// The row as the table shows it: made now if a reload has not laid it out.
    private func targetMarked(_ rig: OutlineRig, _ id: UUID) -> Bool {
        guard let r = rig.row(of: id),
              let rowView = rig.outlineView.rowView(atRow: r, makeIfNecessary: true) else { return false }
        return rowView.isTargetForDropOperation
    }

    @Test func aDropOnAKnownStudyFlashesItsRowThroughAReload() throws {
        let rig = OutlineRig(); defer { rig.cleanup() }
        let a = rig.index.addProject(name: "A", path: ""), b = rig.index.addProject(name: "B", path: "")
        rig.publish()

        rig.controller.setFlash(projectID: a.id)
        #expect(targetMarked(rig, a.id), "the dropped-on study did not flash")
        #expect(!targetMarked(rig, b.id))

        rig.publish(selection: [.project(a.id)])   // a progress tick reloads mid-flash
        #expect(targetMarked(rig, a.id), "a reload during the flash ended it")

        rig.controller.setFlash(projectID: nil)
        #expect(!targetMarked(rig, a.id), "the flash did not end")
    }

    @Test func aFlashedStudyScrolledIntoViewArrivesMarked() throws {
        let rig = scrolledRig(studies: 40); defer { rig.cleanup() }
        let top = try #require(rig.index.projects.first(where: { $0.name == "Study 39" }))
        try #require(!rig.isVisible(top.id))
        rig.controller.setFlash(projectID: top.id)

        rig.publish(selection: [.project(top.id)])   // the reveal scrolls it in

        #expect(rig.isVisible(top.id))
        #expect(targetMarked(rig, top.id))
    }

    // MARK: - R53: a study the model selects is brought into view

    private func scrolledRig(studies n: Int) -> OutlineRig {
        let rig = OutlineRig()
        for i in 0..<n { rig.index.addProject(name: "Study \(i)", path: "") }
        rig.publish()
        rig.outlineView.scrollRowToVisible(rig.outlineView.numberOfRows - 1)
        return rig
    }

    @Test func aNewStudyTheModelSelectsIsScrolledIntoView() throws {
        let rig = scrolledRig(studies: 40); defer { rig.cleanup() }
        // A drop inserts at the top of its scope, as `addProject` does.
        let new = rig.index.addProject(name: "Dropped", path: "")
        rig.index.consumeIconReveal(new.id)
        rig.publish()
        try #require(!rig.isVisible(new.id), "the fixture should start with it out of sight")

        rig.publish(selection: [.project(new.id)])

        #expect(rig.isVisible(new.id), "the new study was selected out of sight")
    }

    @Test func aKnownStudyReselectedByTheModelIsScrolledIntoView() throws {
        let rig = scrolledRig(studies: 40); defer { rig.cleanup() }
        let first = try #require(rig.index.projects.first(where: { $0.name == "Study 39" }))
        try #require(!rig.isVisible(first.id), "the fixture should start with it out of sight")

        rig.publish(selection: [.project(first.id)])

        #expect(rig.isVisible(first.id))
    }

    /// A republish whose selection hasn't changed (a progress tick) must not
    /// pull the list back to the selected row after the researcher scrolled away.
    @Test func anUnchangedSelectionDoesNotMoveTheList() throws {
        let rig = scrolledRig(studies: 40); defer { rig.cleanup() }
        let top = try #require(rig.index.projects.first(where: { $0.name == "Study 39" }))
        rig.publish(selection: [.project(top.id)])
        rig.outlineView.scrollRowToVisible(rig.outlineView.numberOfRows - 1)
        let before = rig.outlineView.visibleRect

        rig.publish(selection: [.project(top.id)])

        #expect(rig.outlineView.visibleRect == before)
    }

    /// The researcher's own click comes back as a republish of the same
    /// selection; it is theirs, so the list stays where they left it.
    @Test func theResearchersOwnSelectionDoesNotMoveTheList() throws {
        let rig = scrolledRig(studies: 40); defer { rig.cleanup() }
        let last = rig.outlineView.numberOfRows - 1
        var echoed: Set<SidebarSelection> = []
        rig.controller.onSelectionChange = { echoed = $0 }
        rig.outlineView.selectRowIndexes(IndexSet(integer: last), byExtendingSelection: false)
        try #require(!echoed.isEmpty)
        rig.outlineView.scrollRowToVisible(0)
        let before = rig.outlineView.visibleRect

        rig.publish(selection: echoed)

        #expect(rig.outlineView.visibleRect == before)
    }

    // MARK: - R58: ⌘N's icon stays visible while the name is typed

    // A disabled trait, not a `#require`: a failed precondition records a
    // failure, and the GitHub macOS runners have Reduce Motion on, so the
    // suite went red there on a test with nothing to test.
    @Test(.disabled(if: NSWorkspace.shared.accessibilityDisplayShouldReduceMotion,
                    "Reduce Motion skips the reveal, so there is nothing to test"))
    func theNewStudysIconIsVisibleWhileItsNameIsTyped() async throws {
        let rig = OutlineRig(); defer { rig.cleanup() }
        // The rename needs a window to hold its field editor.
        let window = NSWindow(contentRect: NSRect(x: -20_000, y: -20_000, width: 240, height: 600),
                              styleMask: [.titled], backing: .buffered, defer: false)
        window.isReleasedWhenClosed = false
        window.contentView = rig.controller.view
        defer { window.close() }

        let new = rig.index.addProject(name: "Untitled", path: "")
        try #require(rig.index.pendingIconReveal == new.id, "random icons are off in this host")
        rig.index.pendingRename = new.id          // as ⌘N does
        rig.publish(selection: [.project(new.id)])
        let row = try #require(rig.row(of: new.id))
        let cell = try #require(rig.outlineView.view(atColumn: 0, row: row, makeIfNecessary: false)
                                as? NSTableCellView)
        try #require(cell.textField?.currentEditor() != nil, "the rename did not open")
        try #require(cell.imageView?.alphaValue == 0, "the reveal took its static fallback")

        // The flip runs about two seconds; the trigger is consumed when it ends.
        // Each of its steps is a main-actor sleep, so in the full suite on a
        // 4-core guest it took longer than a 6 s ceiling (20 Oct 2026). The
        // loop returns as soon as the flip ends. Bounded in looks, not seconds: a
        // 30 s clock ran out on a queued main actor before the flip had its turns
        // (macOS 15 guest, 24 Nov and 15 Dec 2026).
        var looks = 1_200
        while rig.index.pendingIconReveal != nil, looks > 0 {
            looks -= 1
            try await Task.sleep(for: .milliseconds(50))
        }
        try #require(rig.index.pendingIconReveal == nil, "the reveal never finished")
        try #require(cell.textField?.currentEditor() != nil, "the rename closed under the test")

        let shown = try #require(rig.outlineView.view(atColumn: 0, row: row, makeIfNecessary: false)
                                 as? NSTableCellView)
        #expect(shown.imageView?.alphaValue == 1, "the icon slot is empty while the name is typed")
    }

    // MARK: - R47: a study that can't take files refuses the drag here too

    /// The AppKit half of the rule `StudyFinderDropTests` pins for the SwiftUI
    /// row: no highlight, the not-allowed pointer, the files spring back.
    @Test func aBusyStudyRefusesTheDrag() throws {
        let rig = OutlineRig(); defer { rig.cleanup() }
        let runner = PipelineRunner()            // the controller holds it weakly
        rig.controller.pipelineRunner = runner
        let study = rig.index.addProject(name: "Study", path: rig.tempDir.path)
        rig.publish()
        let item = rig.outlineView.item(atRow: try #require(rig.row(of: study.id)))
        let video = rig.tempDir.appendingPathComponent("Session 1.MOV")
        try #require(validate(rig, [video], onto: item) == .copy)

        for state in StudyFinderDropTests.busy {
            runner._debugSetState(state, for: study.id)
            #expect(validate(rig, [video], onto: item) == [], "\(state) took the drag")
        }
    }

    /// Decision #100 (22 Oct 2026): a study being analysed takes the drag,
    /// which 5598bd39 had refused here.
    @Test func aStudyBeingAnalysedTakesTheDrag() throws {
        let rig = OutlineRig(); defer { rig.cleanup() }
        let runner = PipelineRunner()            // the controller holds it weakly
        rig.controller.pipelineRunner = runner
        let study = rig.index.addProject(name: "Study", path: rig.tempDir.path)
        rig.publish()
        let item = rig.outlineView.item(atRow: try #require(rig.row(of: study.id)))
        let video = rig.tempDir.appendingPathComponent("Session 1.MOV")

        for state in StudyFinderDropTests.analysing {
            runner._debugSetState(state, for: study.id)
            #expect(validate(rig, [video], onto: item) == .copy, "\(state) refused the drag")
        }
    }

    /// RE#20 #110 follow-up: a study whose folder `run` refuses by name (the
    /// home folder) refuses the drag, as a failed one does.
    @Test func aStudyInTheHomeFolderRefusesTheDrag() throws {
        let rig = OutlineRig(); defer { rig.cleanup() }
        let runner = PipelineRunner()
        rig.controller.pipelineRunner = runner
        let study = rig.index.addProject(name: "Home", path: UserHome.path)
        rig.publish()
        let item = rig.outlineView.item(atRow: try #require(rig.row(of: study.id)))
        let video = rig.tempDir.appendingPathComponent("Session 1.MOV")

        runner._debugSetState(.idle, for: study.id)
        #expect(validate(rig, [video], onto: item) == [], "the home folder took the drag")
    }

    // MARK: - R56: the other rows keep updating while a name is typed

    private func cell(_ rig: OutlineRig, _ id: UUID) -> NSTableCellView? {
        guard let r = rig.row(of: id) else { return nil }
        return rig.outlineView.view(atColumn: 0, row: r, makeIfNecessary: false) as? NSTableCellView
    }

    /// A rig with study A's name field open and half typed, and study B beside it.
    private func renaming() throws -> (OutlineRig, NSWindow, a: UUID, b: UUID) {
        let rig = OutlineRig()
        let window = NSWindow(contentRect: NSRect(x: -20_000, y: -20_000, width: 240, height: 600),
                              styleMask: [.titled], backing: .buffered, defer: false)
        window.isReleasedWhenClosed = false
        window.contentView = rig.controller.view
        let a = rig.index.addProject(name: "A", path: ""), b = rig.index.addProject(name: "B", path: "")
        rig.index.consumeIconReveal(a.id)
        rig.index.consumeIconReveal(b.id)
        rig.index.pendingRename = a.id
        rig.publish(selection: [.project(a.id)])
        let editor = try #require(cell(rig, a.id)?.textField?.currentEditor(), "the rename did not open")
        editor.string = "Half-typ"
        return (rig, window, a.id, b.id)
    }

    @Test func anotherStudyKeepsUpdatingWhileANameIsTyped() throws {
        let (rig, window, a, b) = try renaming()
        defer { window.close(); rig.cleanup() }
        let field = try #require(cell(rig, a))

        rig.index.renameProject(id: b, newName: "B, changed elsewhere")
        rig.publish(selection: [.project(a)])

        #expect(cell(rig, b)?.textField?.stringValue == "B, changed elsewhere",
                "the other study's row froze while a name was typed")
        #expect(cell(rig, a) === field, "the row being named was rebuilt")
        #expect(field.textField?.currentEditor()?.string == "Half-typ", "the typing was lost")
    }

    /// The symptom itself: a study starts its run while another's name is
    /// being typed. Its row gains the run's subtitle and grows to two lines,
    /// and the typing survives.
    @Test func aRunStartingWhileANameIsTypedShowsOnItsRow() throws {
        let rig = OutlineRig(); defer { rig.cleanup() }
        let window = NSWindow(contentRect: NSRect(x: -20_000, y: -20_000, width: 240, height: 600),
                              styleMask: [.titled], backing: .buffered, defer: false)
        window.isReleasedWhenClosed = false
        window.contentView = rig.controller.view
        defer { window.close() }
        let runner = PipelineRunner(), live = PipelineLiveData(), i18n = I18n()
        rig.controller.pipelineRunner = runner   // all three are held weakly
        rig.controller.liveData = live
        rig.controller.i18n = i18n
        let a = rig.index.addProject(name: "A", path: "")
        let b = rig.index.addProject(name: "B", path: rig.tempDir.path)
        rig.index.consumeIconReveal(a.id)
        rig.index.consumeIconReveal(b.id)
        rig.index.pendingRename = a.id
        rig.publish(selection: [.project(a.id)])
        let field = try #require(cell(rig, a.id))
        let editor = try #require(field.textField?.currentEditor(), "the rename did not open")
        editor.string = "Half-typ"
        let bRow = try #require(rig.row(of: b.id))
        let before = rig.outlineView.rect(ofRow: bRow).height

        runner._debugSetState(.running, for: b.id)
        defer { runner._debugSetState(.idle, for: b.id) }   // let the sleep assertion go
        rig.publish(selection: [.project(a.id)])

        #expect(rig.outlineView.rect(ofRow: bRow).height > before,
                "the running study's row did not gain its subtitle while a name was typed")
        #expect(cell(rig, a.id) === field, "the row being named was rebuilt")
        #expect(field.textField?.currentEditor()?.string == "Half-typ", "the typing was lost")
    }

    // MARK: - Opening and leaving a name (5 Dec 2026)

    /// The name jumped as its field opened: a bezeled field insets its text 4pt
    /// and grows 16pt → 24pt, moving the name and pushing the status line down.
    /// Measured on the drawn pixels, not on frames: an editable field has no
    /// intrinsic width and different alignment insets, so its frame differs from
    /// the label's by 2pt even when the text it draws does not move.
    @Test func theNameStaysPutWhenItsFieldOpens() throws {
        let rig = OutlineRig(); defer { rig.cleanup() }
        let window = NSWindow(contentRect: NSRect(x: -20_000, y: -20_000, width: 240, height: 600),
                              styleMask: [.titled], backing: .buffered, defer: false)
        window.isReleasedWhenClosed = false
        window.appearance = NSAppearance(named: .aqua)   // dark ink on a light ground
        window.contentView = rig.controller.view
        defer { window.close() }
        let a = rig.index.addProject(name: "A study with a name", path: "")
        rig.index.consumeIconReveal(a.id)
        rig.publish(selection: [.project(a.id)])
        let label = try #require(cell(rig, a.id)?.textField)
        let labelHeight = label.frame.height
        let before = try #require(nameInk(rig, a.id), "no name drawn before the rename")

        rig.index.pendingRename = a.id
        rig.publish(selection: [.project(a.id)])
        let field = try #require(cell(rig, a.id)?.textField)
        try #require(field.currentEditor() != nil, "the rename did not open")
        rig.controller.view.layoutSubtreeIfNeeded()
        let during = try #require(nameInk(rig, a.id), "no name drawn during the rename")

        #expect(field.frame.height == labelHeight, "the name field grew as it opened")
        #expect(abs(during.x - before.x) < 1 && abs(during.y - before.y) < 1,
                "the name moved as its field opened: ink began at \(before), now at \(during)")
    }

    /// The open name reads as an edit box: a text-background fill across the
    /// field, past the end of the name, as Finder's and Mail's do. Seen on 5 Dec
    /// 2026: a fill set on the field editor drew here but showed on screen as the
    /// row's grey, because a field that draws no background is rendered with the
    /// sidebar's vibrancy, fill and all. Off screen there is no vibrancy to see, so
    /// the test asks AppKit whether the field would be drawn with it.
    @Test func theOpenNameHasAnEditBoxFill() throws {
        let rig = OutlineRig(); defer { rig.cleanup() }
        let window = NSWindow(contentRect: NSRect(x: -20_000, y: -20_000, width: 240, height: 600),
                              styleMask: [.titled], backing: .buffered, defer: false)
        window.isReleasedWhenClosed = false
        window.appearance = NSAppearance(named: .aqua)
        window.contentView = rig.controller.view
        defer { window.close() }
        let a = rig.index.addProject(name: "A", path: "")
        rig.index.consumeIconReveal(a.id)
        rig.index.pendingRename = a.id
        rig.publish(selection: [.project(a.id)])
        let c = try #require(cell(rig, a.id))
        let field = try #require(c.textField)
        try #require(field.currentEditor() != nil, "the rename did not open")
        c.layoutSubtreeIfNeeded()
        #expect(!field.allowsVibrancy, "the open name is drawn with the sidebar's vibrancy, so its fill reads as the row's grey")

        // A point inside the field, well right of the one-letter name.
        let f = field.frame
        let point = NSPoint(x: f.maxX - 10, y: f.midY)
        let rep = try #require(c.bitmapImageRepForCachingDisplay(in: c.bounds))
        c.cacheDisplay(in: c.bounds, to: rep)
        let scale = CGFloat(rep.pixelsWide) / c.bounds.width
        let py = c.isFlipped ? point.y : c.bounds.height - point.y
        let colour = try #require(rep.colorAt(x: Int(point.x * scale), y: Int(py * scale))?
            .usingColorSpace(.sRGB))
        // Resolved in the field's own (light) appearance: resolved bare it follows the
        // app's, which on a Mac in Dark Mode is near-black against a white pixel.
        var resolved: NSColor?
        field.effectiveAppearance.performAsCurrentDrawingAppearance {
            resolved = NSColor.textBackgroundColor.usingColorSpace(.sRGB)
        }
        let expected = try #require(resolved)
        #expect(colour.alphaComponent > 0.9
                && abs(colour.redComponent - expected.redComponent) < 0.05
                && abs(colour.greenComponent - expected.greenComponent) < 0.05
                && abs(colour.blueComponent - expected.blueComponent) < 0.05,
                "no edit-box fill past the name: \(colour) at \(point) in field \(f)")
    }

    /// Where the name's ink begins in its cell (leftmost and topmost dark pixel,
    /// in points from the cell's top-left), right of the icon.
    private func nameInk(_ rig: OutlineRig, _ id: UUID) -> NSPoint? {
        guard let cell = cell(rig, id), let icon = cell.imageView,
              let rep = cell.bitmapImageRepForCachingDisplay(in: cell.bounds) else { return nil }
        // Drawn in the normal style: where the app is frontmost (the CI runner,
        // 11 Dec 2026) the selected row is emphasized and its name is white,
        // which this dark-ink search cannot see. Only the position is measured.
        let style = cell.backgroundStyle
        cell.backgroundStyle = .normal
        defer { cell.backgroundStyle = style }
        // And in plain black: the macOS 26 runner tints the selected name accent blue
        // even in the normal style (its bitmap, 15 Dec 2026), which the grey-ink rule
        // below leaves out on purpose so a focus ring is not taken for the name.
        let ink = cell.textField?.textColor
        cell.textField?.textColor = .black
        defer { cell.textField?.textColor = ink }
        cell.cacheDisplay(in: cell.bounds, to: rep)
        let scale = CGFloat(rep.pixelsWide) / cell.bounds.width
        let startX = Int((icon.frame.maxX + 1) * scale)
        var left = Int.max, top = Int.max
        for py in 0..<rep.pixelsHigh {
            for px in startX..<rep.pixelsWide {
                // Ink, read as it shows over white: not white, and grey or black. macOS 15
                // draws this name light grey (luminance 0.74, guest 15 Dec 2026), and in a
                // key window it is dark ink at part opacity on a clear ground, so the pixel
                // is composited before it is judged. Not white leaves out the edit box's
                // fill; grey leaves out anything coloured, such as a focus ring.
                guard let c = rep.colorAt(x: px, y: py)?.usingColorSpace(.sRGB) else { continue }
                let a = c.alphaComponent
                let r = c.redComponent * a + 1 - a
                let g = c.greenComponent * a + 1 - a
                let b = c.blueComponent * a + 1 - a
                guard 0.3 * r + 0.59 * g + 0.11 * b < 0.85, max(r, g, b) - min(r, g, b) < 0.15
                else { continue }
                left = min(left, px)
                top = min(top, py)
            }
        }
        guard left != .max else {
            // What the search saw, for a red on a runner this Mac cannot imitate: the
            // macOS 26 runner found no name even drawn in the normal style (15 Dec 2026).
            if let png = rep.representation(using: .png, properties: [:]) {
                Attachment.record(png, named: "name-ink-not-found-\(rep.pixelsWide)x\(rep.pixelsHigh)-style\(style.rawValue).png")
            }
            return nil
        }
        return NSPoint(x: CGFloat(left) / scale, y: CGFloat(top) / scale)
    }

    /// A window with the sidebar on the left and, beside it, a button standing in
    /// for the toolbar and the report: things that never take first responder.
    private func renamingBesideAButton() throws -> (OutlineRig, NSWindow, NSButton, a: UUID) {
        let rig = OutlineRig()
        let window = NSWindow(contentRect: NSRect(x: -20_000, y: -20_000, width: 480, height: 600),
                              styleMask: [.titled], backing: .buffered, defer: false)
        window.isReleasedWhenClosed = false
        let content = NSView(frame: NSRect(x: 0, y: 0, width: 480, height: 600))
        rig.controller.view.frame = NSRect(x: 0, y: 0, width: 240, height: 600)
        content.addSubview(rig.controller.view)
        let button = NSButton(title: "Export", target: nil, action: nil)
        button.refusesFirstResponder = true
        button.frame = NSRect(x: 300, y: 280, width: 100, height: 30)
        content.addSubview(button)
        window.contentView = content
        let a = rig.index.addProject(name: "A", path: "")
        rig.index.consumeIconReveal(a.id)
        rig.index.pendingRename = a.id
        rig.publish(selection: [.project(a.id)])
        let editor = try #require(cell(rig, a.id)?.textField?.currentEditor(), "the rename did not open")
        editor.string = "Renamed"
        return (rig, window, button, a.id)
    }

    private func click(at windowPoint: NSPoint, in window: NSWindow) throws -> NSEvent {
        try #require(NSEvent.mouseEvent(
            with: .leftMouseDown, location: windowPoint, modifierFlags: [], timestamp: 0,
            windowNumber: window.windowNumber, context: nil, eventNumber: 0,
            clickCount: 1, pressure: 1))
    }

    @Test func aClickOutsideTheSidebarKeepsTheTypedName() throws {
        let (rig, window, button, a) = try renamingBesideAButton()
        defer { window.close(); rig.cleanup() }
        let onButton = button.convert(NSPoint(x: button.bounds.midX, y: button.bounds.midY), to: nil)

        rig.controller.endRenameIfClickedAway(try click(at: onButton, in: window))

        #expect(cell(rig, a)?.textField?.currentEditor() == nil, "the name stayed open")
        #expect(rig.index.projects.first { $0.id == a }?.name == "Renamed", "the typed name was lost")
    }

    /// The watch is a real event monitor: a click sent through the app, as a user's
    /// is, ends the name, and the monitor goes with the edit. (The tests around this
    /// one hand the click to the handler directly, so they would pass with no
    /// monitor installed at all.)
    @Test func aRealClickOffTheSidebarEndsTheNameAndTheWatch() throws {
        let (rig, window, _, a) = try renamingBesideAButton()
        defer { window.close(); rig.cleanup() }
        #expect(rig.controller.clickAwayWatch != nil, "no click-away watch while the name is open")

        // Empty window background beside the sidebar: a plain view, so the click
        // starts no control's tracking loop.
        NSApp.sendEvent(try click(at: NSPoint(x: 420, y: 80), in: window))

        #expect(cell(rig, a)?.textField?.currentEditor() == nil, "the name stayed open")
        #expect(rig.index.projects.first { $0.id == a }?.name == "Renamed", "the typed name was lost")
        #expect(rig.controller.clickAwayWatch == nil, "the click-away watch outlived the edit")
    }

    /// The list runs up under the toolbar, so once it is scrolled a toolbar button
    /// sits over a row. A click on the button is a click off the sidebar, though the
    /// content view alone would answer "a row" (review of 5 Dec 2026).
    @Test func aToolbarButtonOverTheListEndsTheName() throws {
        let rig = OutlineRig()
        let window = NSWindow(contentRect: NSRect(x: -20_000, y: -20_000, width: 240, height: 600),
                              styleMask: [.titled, .fullSizeContentView], backing: .buffered, defer: false)
        window.isReleasedWhenClosed = false
        window.contentView = rig.controller.view
        defer { window.close(); rig.cleanup() }
        // Rows from the very top, under the title bar, as a scrolled list's are.
        let scroll = try #require(rig.outlineView.enclosingScrollView)
        scroll.automaticallyAdjustsContentInsets = false
        scroll.contentInsets = NSEdgeInsetsZero
        let button = NSButton(title: "Toggle", target: nil, action: nil)
        button.frame = NSRect(x: 0, y: 0, width: 100, height: 24)
        let accessory = NSTitlebarAccessoryViewController()
        accessory.view = button
        accessory.layoutAttribute = .bottom
        window.addTitlebarAccessoryViewController(accessory)
        let ids = (0..<12).map { rig.index.addProject(name: "Study \($0)", path: "").id }
        ids.forEach { rig.index.consumeIconReveal($0) }
        let renamed = try #require(ids.last)
        rig.index.pendingRename = renamed
        rig.publish(selection: [.project(renamed)])
        window.contentView?.superview?.layoutSubtreeIfNeeded()
        let editor = try #require(cell(rig, renamed)?.textField?.currentEditor(), "the rename did not open")
        editor.string = "Renamed"

        let onButton = button.convert(NSPoint(x: button.bounds.midX, y: button.bounds.midY), to: nil)
        // The situation, checked: under the button, the content view finds a row.
        let content = try #require(window.contentView)
        let under = try #require(content.hitTest(content.superview?.convert(onButton, from: nil) ?? onButton))
        try #require(under.isDescendant(of: rig.outlineView), "no row under the button: \(under)")

        rig.controller.endRenameIfClickedAway(try click(at: onButton, in: window))

        #expect(cell(rig, renamed)?.textField?.currentEditor() == nil, "a toolbar click left the name open")
        #expect(rig.index.projects.first { $0.id == renamed }?.name == "Renamed", "the typed name was lost")
    }

    /// A click on the sidebar is the table's to handle (it ends the edit itself
    /// when it should); the click-away watch leaves it alone.
    @Test func aClickOnTheSidebarIsLeftToTheTable() throws {
        let (rig, window, _, a) = try renamingBesideAButton()
        defer { window.close(); rig.cleanup() }
        let row = try #require(rig.row(of: a))
        let r = rig.outlineView.rect(ofRow: row)
        let onRow = rig.outlineView.convert(NSPoint(x: r.midX, y: r.midY), to: nil)

        rig.controller.endRenameIfClickedAway(try click(at: onRow, in: window))

        #expect(cell(rig, a)?.textField?.currentEditor()?.string == "Renamed",
                "a click on the sidebar closed the name from outside the table")
    }

    /// Rows that come or go would move under the field, so the list waits for
    /// the name, as it did before.
    @Test func aStudyAddedWhileANameIsTypedWaitsForTheName() throws {
        let (rig, window, a, _) = try renaming()
        defer { window.close(); rig.cleanup() }
        let field = try #require(cell(rig, a))
        let rows = rig.outlineView.numberOfRows

        let c = rig.index.addProject(name: "C", path: "")
        rig.index.consumeIconReveal(c.id)
        rig.publish(selection: [.project(a)])

        #expect(rig.outlineView.numberOfRows == rows)
        #expect(cell(rig, a) === field)
        #expect(field.textField?.currentEditor()?.string == "Half-typ", "the typing was lost")
    }
}
