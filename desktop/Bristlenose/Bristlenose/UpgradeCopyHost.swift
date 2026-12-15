import Foundation
import SwiftUI

/// The app side of `UpgradeCopyFlow`: the sidebar, the engines and the disk
/// (docs/mockups/beta-copy-flow-logic.html, "What the build would add").
@MainActor
final class AppUpgradeCopyHost: UpgradeCopyHost {
    private let i18n: I18n
    private let projectIndex: ProjectIndex
    private let serveFleet: ServeFleet
    private let copyMachinery: CopyMachinery
    private let pipelineRunner: PipelineRunner
    /// Selects a sidebar row in the window that asked.
    private let select: (UUID) -> Void

    init(i18n: I18n, projectIndex: ProjectIndex, serveFleet: ServeFleet,
         copyMachinery: CopyMachinery, pipelineRunner: PipelineRunner,
         select: @escaping (UUID) -> Void) {
        self.pipelineRunner = pipelineRunner
        self.i18n = i18n
        self.projectIndex = projectIndex
        self.serveFleet = serveFleet
        self.copyMachinery = copyMachinery
        self.select = select
    }

    private func t(_ leaf: String, _ vars: [String: String] = [:]) -> String {
        UpgradeCopyText.t(leaf, i18n, vars)
    }

    func questionMessage(for original: Project) -> String {
        UpgradeCopyText.question(name: original.name, i18n: i18n)
    }

    var noRoomMessage: String { t("copyNoRoomBeside") }
    var noRoomOnDiskMessage: String { t("copyNoRoomOnDisk") }

    func cannotWriteMessage(_ systemSentence: String) -> String {
        systemSentence + " " + t("copyChooseLocation")
    }

    func causeSentence(_ failure: ProjectCopy.Failure) -> String {
        switch failure {
        case .recordingNotOnThisMac: return t("copyCauseNotOnThisMac")
        case .beingAnalysed: return t("copyCauseBeingAnalysed")
        case .system(let sentence): return sentence
        // Reached only through Try Again's re-check, which routes these elsewhere.
        case .noRoom, .cancelled: return ""
        }
    }

    var alreadyCopyingSentence: String { i18n.t("desktop.chrome.copyAlreadyInFlight") }

    func freeFolderName(for name: String, in parent: URL) -> String {
        // The kept grant first: without it every name looks free under the sandbox, and
        // a second copy is sent to the save panel instead of being "copy 2" (review, 14 Dec).
        CopyFolderGrants.use(parent)
        return ProjectCopy.copyName(of: name, one: t("copyName"), numbered: t("copyNameNumbered")) { candidate in
            FileManager.default.fileExists(atPath: parent.appendingPathComponent(candidate).path)
                || FileManager.default.fileExists(
                    atPath: ProjectCopy.stagingURL(for: parent.appendingPathComponent(candidate)).path)
        }
    }

    func probeWrite(in folder: URL) -> WriteProbe {
        CopyFolderGrants.use(folder)
        return CopyWriteProbe.probe(folder)
    }

    func keepGrant(for folder: URL) { CopyFolderGrants.keep(folder) }

    func isBeingAnalysed(_ source: URL) -> Bool { ProjectCopy.isBeingAnalysed(source) }

    func plan(source: URL) async throws -> [ProjectCopy.Entry] {
        try await Task.detached { try ProjectCopy.plan(source: source) }.value
    }

    func checkRoom(_ entries: [ProjectCopy.Entry], source: URL, destinationParent: URL) throws {
        try ProjectCopy.checkRoom(entries, source: source, destinationParent: destinationParent)
    }

    var isCopying: Bool { copyMachinery.inFlight != nil }

    func addCopyRow(of original: Project, id: UUID, stagingPath: String) -> Project {
        let names = Set(projectIndex.projects.map(\.name))
        let name = ProjectCopy.copyName(of: original.name, one: t("copyName"),
                                        numbered: t("copyNameNumbered")) {
            names.contains($0)
        }
        let row = projectIndex.addCopy(of: original, id: id, name: name, path: stagingPath)
        select(row.id)
        return row
    }

    func removeCopyRow(_ id: UUID) {
        _ = pipelineRunner.takeWaitingForCopy(id)
        projectIndex.removeProject(id: id)
    }

    func runCopy(_ entries: [ProjectCopy.Entry], from source: URL, into staging: URL,
                 row: Project) async throws {
        try await copyMachinery.copyProject(entries, from: source, into: staging,
                                            projectID: row.id, projectName: row.name)
    }

    func writeJournal(_ journal: ProjectCopyJournal) throws { try ProjectCopyJournal.write(journal) }

    func clearJournal() { ProjectCopyJournal.clear() }

    func copyIsReady(_ row: Project, at destination: URL) {
        // The answer first: moving the row starts the copy's engine in the window showing it.
        serveFleet.manager(for: row.id).answerNextStart(forProjectPath: destination.path)
        let before = projectIndex.projects.first(where: { $0.id == row.id })?.path
        projectIndex.relocateProject(id: row.id, newPath: destination.path)
        // A copy made where the save panel put it was written in place, so the row never
        // moves and the move's announcement never comes: announce it, or the copy stays
        // blank behind a start that was put off while it was being made (walk, 14 Dec).
        if let after = projectIndex.projects.first(where: { $0.id == row.id })?.path, after == before {
            ProjectIndex.postPathChanged(id: row.id, path: after)
        }
        // An Analyse asked for while it was copying runs now, on the copy (COPY × e14).
        if pipelineRunner.takeWaitingForCopy(row.id),
           let copy = projectIndex.projects.first(where: { $0.id == row.id }) {
            pipelineRunner.answerNextRun(forProjectPath: copy.path)
            pipelineRunner.start(project: copy)
        }
    }

    func updateOriginal(_ original: Project) {
        let manager = serveFleet.manager(for: original.id)
        manager.answerNextStart(forProjectPath: original.path)
        manager.start(projectPath: original.path)
    }
}

/// The window's two triggers for the flow, kept out of `ContentView.body` (whose
/// modifier chain is at the type checker's limit).
struct UpgradeQuestionHooks: ViewModifier {
    let serveAsks: UUID?
    let analyseAsks: UUID?
    let onServeAsks: (UUID) -> Void
    let onAnalyseAsks: (UUID) -> Void

    func body(content: Content) -> some View {
        content
            .onChange(of: serveAsks) { _, id in if let id { onServeAsks(id) } }
            .onChange(of: analyseAsks) { _, id in if let id { onAnalyseAsks(id) } }
    }
}
