import Foundation
import SwiftUI

/// The sidebar's undo history: removing studies, deleting folders, and the
/// colours set from the sidebar's context menus (Finder tags on a study's
/// folder, colours on a sidebar folder).
///
/// **Many steps, with Redo, as of 11 Dec 2026.** The owner checked Finder:
/// colour, colour, ⌘Z, ⌘Z steps back one at a time, and Redo steps forward
/// again, each named in the Edit menu. Until then this store held one pending
/// removal, which the next removal committed. Now every sidebar act goes on
/// one list; Undo takes the newest off and puts it on the redo list, Redo puts
/// it back, and a new sidebar act clears the redo list, as `NSUndoManager`
/// does. The on-disk study folder is never touched by a removal; only the
/// sidebar rows go.
///
/// **There is no clock, as of 19 Aug 2026.** The undo used to expire after 8
/// seconds, and because ⌘Z routes here, *the keyboard shortcut expired too*.
/// A Mac user's one assumption about undo is that it waits for them. Floating
/// notifications are not the feedback surface here
/// (`docs/design-analysis-lifecycle.md` §4.2); Edit ▸ Undo names the action.
///
/// **Order against the report.** The report keeps its own history (the
/// `undo-state` bridge message). A new act on the report clears this one
/// (`settle()`), so whatever is here is always newer than anything there, and
/// ⌘Z takes from here first. The cost: an edit in the report drops the
/// sidebar's history. Undoing *into* the report drops the sidebar's redo list
/// (`reportUndone()`), so Redo never replays a sidebar act ahead of a report
/// one undone after it; and a new sidebar act holds back the report's older
/// redo steps (`reportRedoAllowance`), so Redo never replays those either.
///
/// **Batch semantics.** One removal step may carry many studies (⌘⌫ with N
/// rows selected), or many folders, never both: undo restores them all.
///
/// **⌘Z routing.** Wired via the Edit menu's `keyboardShortcut("z")` in
/// `MenuCommands.UndoRedoMenuContent`. Deliberately **not** the responder
/// chain's `NSUndoManager`: that would braid this history with whatever holds
/// focus, and the report's WKWebView owns text-editing undo.
@MainActor
final class UndoableRemovalStore: ObservableObject {

    /// One entry inside a pending removal batch. Captures everything restore
    /// needs: the full `Project` snapshot (including `bookmarkData` for
    /// cantFind projects), folder membership, and position.
    struct Entry: Equatable {
        let project: Project
        let folderId: UUID?
        let position: Int

        static func == (lhs: Entry, rhs: Entry) -> Bool {
            lhs.project.id == rhs.project.id
        }
    }

    /// One removal step: studies removed, or folders deleted, together.
    struct Pending: Identifiable, Equatable {
        let id = UUID()
        let entries: [Entry]
        /// Folders deleted in the same transaction (R54). A batch holds studies or
        /// folders, never both: Delete Folder keeps its studies, so there is
        /// nothing of theirs to undo.
        var folders: [ProjectIndex.RemovedFolder] = []
        /// Sidebar selection at the moment of removal, so undo can restore it
        /// (acceptance criterion 1: "exact same row + folder + selection state").
        let priorSelection: Set<SidebarSelection>
        let removedAt: Date

        var count: Int { entries.count }

        /// Display name for the toast / Edit menu label when count == 1.
        /// Returns nil for batches > 1 (callers use `count` instead).
        var soleName: String? { count == 1 ? entries.first?.project.name : nil }

        /// The folder's name for the Edit menu when exactly one folder was deleted.
        var soleFolderName: String? {
            entries.isEmpty && folders.count == 1 ? folders.first?.folder.name : nil
        }

        static func == (lhs: Pending, rhs: Pending) -> Bool { lhs.id == rhs.id }
    }

    /// One act in the history.
    enum Step {
        case removal(Pending)
        case finderTag(FinderTagChange)
        case folderColour(folderID: UUID, colour: Int, on: Bool, name: String)
    }

    @Published private(set) var undoSteps: [Step] = []
    @Published private(set) var redoSteps: [Step] = []

    /// How many of the report's own redo steps Redo may still take. In one
    /// history a new act clears every redo; a new sidebar act cannot clear the
    /// report's, so it holds them here instead: 0 after a sidebar act, one more
    /// for each step ⌘Z then takes from the report (those are newer than the
    /// sidebar act), one less for each one Redo puts back. nil means no sidebar
    /// act since the report's last new act, so the report's redo is all
    /// current (audit gap 2, `docs/design-undo.md`).
    @Published private(set) var reportRedoAllowance: Int?

    /// Whether Redo may go to the report's history now.
    var reportRedoAllowed: Bool { reportRedoAllowance.map { $0 > 0 } ?? true }

    private weak var projectIndex: ProjectIndex?

    /// Closure the store invokes when an undo restores a batch. The caller
    /// (ContentView) applies the prior selection set. Optional — wired via
    /// `setOnUndo` so the store doesn't reach into SwiftUI state directly.
    private var onUndo: ((Set<SidebarSelection>) -> Void)?

    /// What Redo of a removal asks the app before removing a study again: a
    /// study running or queued since is left alone, as Remove would leave it
    /// (`ContentView.partitionRemovable`).
    private var canRemoveAgain: (UUID) -> Bool = { _ in true }
    /// What Redo of a removal does first for each study, as Remove does:
    /// stop its warm sidecar.
    private var willRemoveAgain: (UUID) -> Void = { _ in }

    func setProjectIndex(_ index: ProjectIndex) {
        self.projectIndex = index
        index.onFinderTagChange = { [weak self] change in self?.record(.finderTag(change)) }
        index.onFinderTagChangeCameToNothing = { [weak self] change in self?.forget(change) }
        index.onFolderColourChange = { [weak self] id, colour, on in
            self?.record(.folderColour(folderID: id, colour: colour, on: on,
                                       name: FinderTagColour.labelName(colour)))
        }
    }

    /// Register the selection-restore callback. ContentView calls this once
    /// in `.onAppear` so undo can re-apply the captured `priorSelection`.
    func setOnUndo(_ handler: @escaping (Set<SidebarSelection>) -> Void) {
        self.onUndo = handler
    }

    /// What Redo of a removal checks and does, from ContentView, which owns
    /// the pipeline and the sidecars.
    func setRemovalHooks(canRemove: @escaping (UUID) -> Bool, willRemove: @escaping (UUID) -> Void) {
        canRemoveAgain = canRemove
        willRemoveAgain = willRemove
    }

    /// True while there is something to undo.
    var hasPending: Bool { !undoSteps.isEmpty }
    var canRedo: Bool { !redoSteps.isEmpty }

    /// The newest step, when it is a removal.
    var pending: Pending? {
        if case .removal(let batch) = undoSteps.last { return batch }
        return nil
    }

    /// Display name for the pending project when batch size is 1.
    var pendingName: String? { pending?.soleName }

    /// Number of studies in the newest step (0 unless it is a removal).
    var pendingCount: Int { pending?.count ?? 0 }

    /// The deleted folder's name when the newest step is one folder's delete.
    var pendingFolderName: String? { pending?.soleFolderName }

    /// How many folders the newest step brings back (0 unless a folder delete).
    var pendingFolderCount: Int { pending?.folders.count ?? 0 }

    /// Edit ▸ Undo's title for the newest step; nil when there is none.
    func undoLabel(_ i18n: I18n) -> String? { undoSteps.last.map { Self.label(for: $0, undo: true, i18n) } }

    /// Edit ▸ Redo's title for the step Redo would take; nil when there is none.
    func redoLabel(_ i18n: I18n) -> String? { redoSteps.last.map { Self.label(for: $0, undo: false, i18n) } }

    static func label(for step: Step, undo: Bool, _ i18n: I18n) -> String {
        let verb = undo ? "undo" : "redo"
        func named(_ key: String, _ name: String) -> String {
            String(format: i18n.t("desktop.menu.edit.\(verb)\(key)"), name)
        }
        switch step {
        case .removal(let batch):
            if let name = batch.soleName { return named("Remove", name) }
            if let name = batch.soleFolderName { return named("DeleteFolder", name) }
            if batch.folders.count > 1 { return i18n.t("desktop.menu.edit.\(verb)DeleteFolders") }
            return i18n.t("desktop.menu.edit.\(verb)")
        case .finderTag(let change):
            return named(change.on ? "AddFinderTag" : "RemoveFinderTag", change.labelName)
        case .folderColour(_, _, let on, let name):
            return named(on ? "AddFinderTag" : "RemoveFinderTag", name)
        }
    }

    /// Snapshot one or more projects, remove them from the index, and record
    /// the removal. The whole batch is a single step.
    ///
    /// `priorSelection` is the sidebar selection at the moment of removal —
    /// restored on undo. Pass `[]` if the caller doesn't track it.
    func removeFromSidebar(_ projects: [Project], priorSelection: Set<SidebarSelection> = []) {
        guard let index = projectIndex, !projects.isEmpty else { return }
        let entries = projects.map { project in
            Entry(project: project, folderId: project.folderId, position: project.position)
        }
        record(.removal(Pending(entries: entries, priorSelection: priorSelection, removedAt: Date())))
        for project in projects {
            index.removeProject(id: project.id)
        }
    }

    /// Convenience overload for the single-project case (context-menu single
    /// row, ProjectRow trailing affordance).
    func removeFromSidebar(_ project: Project, priorSelection: Set<SidebarSelection> = []) {
        removeFromSidebar([project], priorSelection: priorSelection)
    }

    /// Delete folders, keeping their studies at the sidebar root, and record
    /// the delete (R54). One step, like a study batch: Edit ▸ Undo brings every
    /// folder back with its studies, in place. Folder ids that no longer exist
    /// are skipped; nothing is recorded if none was removed.
    func deleteFolders(_ ids: [UUID], priorSelection: Set<SidebarSelection> = []) {
        guard let index = projectIndex, !ids.isEmpty else { return }
        let removed = ids.compactMap { index.removeFolder(id: $0) }
        guard !removed.isEmpty else { return }
        record(.removal(Pending(entries: [], folders: removed,
                                priorSelection: priorSelection, removedAt: Date())))
    }

    /// Undo the newest step and keep it for Redo. No-op when there is none.
    func undo() {
        guard let step = undoSteps.popLast() else { return }
        switch step {
        case .removal(let batch):
            restore(batch)
        case .finderTag(let change):
            projectIndex?.revertFinderTagChange(change, undo: true)
        case .folderColour(let id, let colour, let on, _):
            projectIndex?.setFolderColour(colour, on: !on, folderID: id, recording: false)
        }
        redoSteps.append(step)
    }

    /// Do again the step Undo last took back. No-op when there is none.
    func redo() {
        guard let step = redoSteps.popLast() else { return }
        switch step {
        case .removal(let batch):
            // A removal done again is a fresh snapshot: rows may have moved
            // since, and a study running now stays.
            if let again = removeAgain(batch) { undoSteps.append(.removal(again)) }
        case .finderTag(let change):
            projectIndex?.revertFinderTagChange(change, undo: false)
            undoSteps.append(step)
        case .folderColour(let id, let colour, let on, _):
            projectIndex?.setFolderColour(colour, on: on, folderID: id, recording: false)
            undoSteps.append(step)
        }
    }

    /// Clear the history, because the researcher has moved on to the report
    /// (`BridgeHandler`'s `undo-state`, 4 Oct 2026): a new act there.
    ///
    /// No timer calls this. Without it, a removal made an hour ago answered
    /// ⌘Z ahead of every report edit since, in every window; settling the
    /// sidebar when the researcher moves on is how Mail behaves.
    func settle() {
        if !undoSteps.isEmpty { undoSteps = [] }
        if !redoSteps.isEmpty { redoSteps = [] }
        // The report's new act cleared its own redo: what is left is current.
        if reportRedoAllowance != nil { reportRedoAllowance = nil }
    }

    /// ⌘Z went past this history into the report's: a sidebar redo would now
    /// replay out of order, so it goes, and the step just undone there may be
    /// redone.
    func reportUndone() {
        if !redoSteps.isEmpty { redoSteps = [] }
        if let allowance = reportRedoAllowance { reportRedoAllowance = allowance + 1 }
    }

    /// Redo put back one of the report's steps.
    func reportRedone() {
        if let allowance = reportRedoAllowance, allowance > 0 { reportRedoAllowance = allowance - 1 }
    }

    // MARK: - Private

    private func record(_ step: Step) {
        undoSteps.append(step)
        redoSteps = []
        // A new act: every redo older than it is dead, the report's included.
        reportRedoAllowance = 0
    }

    /// A colour change whose write changed nothing, or failed, is not a step.
    private func forget(_ change: FinderTagChange) {
        func isIt(_ step: Step) -> Bool {
            if case .finderTag(let other) = step { return other === change }
            return false
        }
        undoSteps.removeAll(where: isIt)
        redoSteps.removeAll(where: isIt)
    }

    private func restore(_ batch: Pending) {
        guard let index = projectIndex else { return }
        for entry in batch.entries {
            index.restoreProject(entry.project,
                                 folderId: entry.folderId,
                                 position: entry.position)
        }
        // Last deleted, first back: each folder remembers where it stood in the
        // root as it was when it went, which is the root the later ones left.
        for removed in batch.folders.reversed() {
            index.restoreFolder(removed)
        }
        // Only rows that exist. A restore that stood down because the folder was
        // dropped back as a new row selects that row, so the press shows where
        // the study is; a folder deleted meanwhile is not selected again.
        var live: Set<SidebarSelection> = []
        for selection in batch.priorSelection {
            switch selection {
            case .project(let id):
                if index.projects.contains(where: { $0.id == id }) {
                    live.insert(.project(id))
                } else if let path = batch.entries.first(where: { $0.project.id == id })?.project.path,
                          !path.isEmpty, let holder = index.findByPath(path) {
                    live.insert(.project(holder.id))
                }
            case .folder(let id):
                if index.folders.contains(where: { $0.id == id }) { live.insert(.folder(id)) }
            }
        }
        if !live.isEmpty {
            onUndo?(live)
        }
    }

    /// Redo a removal: the same studies or folders, as they stand now.
    private func removeAgain(_ batch: Pending) -> Pending? {
        guard let index = projectIndex else { return nil }
        let projects = batch.entries.compactMap { entry in
            index.projects.first(where: { $0.id == entry.project.id })
        }.filter { canRemoveAgain($0.id) }
        if !projects.isEmpty {
            let ids = projects.map(\.id)
            NotificationCenter.default.post(name: .bristlenoseWillRemoveProjects, object: nil,
                                            userInfo: ["ids": ids])
            for id in ids { willRemoveAgain(id) }
            NotificationCenter.default.post(name: .sidebarRowsRemovedAgain, object: nil,
                                            userInfo: ["selection": Set(ids.map { SidebarSelection.project($0) })])
            for project in projects { index.removeProject(id: project.id) }
        }
        let folders = batch.folders.compactMap { index.removeFolder(id: $0.folder.id) }
        if !folders.isEmpty {
            NotificationCenter.default.post(name: .sidebarRowsRemovedAgain, object: nil,
                                            userInfo: ["selection": Set(folders.map { SidebarSelection.folder($0.folder.id) })])
        }
        guard !projects.isEmpty || !folders.isEmpty else { return nil }
        return Pending(entries: projects.map { Entry(project: $0, folderId: $0.folderId, position: $0.position) },
                       folders: folders, priorSelection: batch.priorSelection, removedAt: Date())
    }
}

// MARK: - Notification names

extension Notification.Name {
    /// Posted by `UndoableRemovalStore.undoLastRemoval()` so ContentView can
    /// re-apply the captured selection set. `userInfo["selection"]` is a
    /// `Set<SidebarSelection>`.
    /// Posted synchronously **before** projects leave the model, so the sidebar
    /// can puff their rows while the rects still exist.
    /// `userInfo["ids"]` is a `[UUID]`.
    static let bristlenoseWillRemoveProjects =
        Notification.Name("bristlenoseWillRemoveProjects")

    /// Posted by Redo of a removal: each window drops these rows from its
    /// selection. `userInfo["selection"]` is a `Set<SidebarSelection>`.
    static let sidebarRowsRemovedAgain = Notification.Name("bristlenoseSidebarRowsRemovedAgain")

    static let undoableRemovalRestoredSelection =
        Notification.Name("bristlenoseUndoableRemovalRestoredSelection")
}

/// Which history Edit ▸ Undo and ⌘Z take from. Three share the key: a native
/// text field the researcher is typing in, the sidebar's history, and the
/// report's own (`undo-state`). The field goes first, always: ⌘Z while typing
/// edits the text and never reaches either of the others (N140, see
/// `TextEditingFocus`). The sidebar's history is always newer than the
/// report's, because a new act on the report clears it
/// (`UndoableRemovalStore.settle`), so it goes before the report.
enum EditUndoRoute: Equatable {
    case textField, sidebar, report, none

    static func resolve(
        textEditing: Bool = false, sidebarCanUndo: Bool, reportCanUndo: Bool
    ) -> EditUndoRoute {
        if textEditing { return .textField }
        if sidebarCanUndo { return .sidebar }
        return reportCanUndo ? .report : .none
    }
}

/// Which history Edit ▸ Redo and ⇧⌘Z take from: the same order as Undo. The
/// sidebar's redo list only holds steps undone after anything the report could
/// redo, because undoing into the report drops it
/// (`UndoableRemovalStore.reportUndone`). The report's redo counts only when
/// `UndoableRemovalStore.reportRedoAllowed`: a new sidebar act holds back the
/// report's redo steps older than it.
enum EditRedoRoute: Equatable {
    case textField, sidebar, report, none

    static func resolve(
        textEditing: Bool = false, sidebarCanRedo: Bool, reportCanRedo: Bool
    ) -> EditRedoRoute {
        if textEditing { return .textField }
        if sidebarCanRedo { return .sidebar }
        return reportCanRedo ? .report : .none
    }
}
