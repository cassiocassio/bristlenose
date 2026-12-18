import AppKit
import Foundation
import OSLog

private let log = Logger(subsystem: "app.bristlenose", category: "upgrade-copy")

/// "Work on a copy of this project?" and everything after the answer (schema-evolution plan
/// step 6). A `.dmg` beta or Debug build asks before it updates a study to a format no
/// release opens; the engine refuses, `ServeManager` raises the question, and this runs it.
///
/// The states and their transitions are the approved table in
/// `docs/mockups/beta-copy-flow-logic.html` (13 Dec 2026): each `Step` is a row there, and
/// each arm below names the cell it implements. The screens are
/// `beta-copy-before-upgrade.html` and `beta-copy-after-the-choice.html` (12 Dec 2026).
/// Screens and side effects are behind `UpgradeCopyScreens` and `UpgradeCopyHost`, so
/// `UpgradeCopyFlowTests` walks the table without a window.
@MainActor
struct UpgradeCopyFlow {
    let screens: UpgradeCopyScreens
    let host: UpgradeCopyHost

    /// How the flow ended, for the caller and the tests.
    enum Outcome: Equatable {
        /// Nothing changed; the original rests as it was (REST).
        case closed
        /// The original is being opened and updated (UPD).
        case updated
        /// The copy is in place and opening, updated, under its own row (OPEN).
        case copied(row: UUID, destination: URL)
    }

    /// Where the copy goes and what it is called.
    struct Destination: Equatable {
        var parent: URL
        var folderName: String
        /// Chosen in the save panel. Under the App Sandbox the panel grants that one place,
        /// not the folder around it, so the copy is made in it, marked unfinished, rather
        /// than beside it and renamed into place (review finding, 13 Dec 2026).
        var inPlace = false
        var url: URL { parent.appendingPathComponent(folderName, isDirectory: true) }
    }

    private enum Step {
        case asking
        case probing(Destination)
        case permission(Destination)
        case checkingSpace(Destination)
        case noRoom(needed: Int64, available: Int64, Destination)
        case choosingLocation(message: String, Destination, back: Back)
        case copying([ProjectCopy.Entry], Destination)
        case failed(ProjectCopy.Failure, Destination)
    }

    /// Where Cancel in the save panel goes back to.
    private enum Back { case noRoom(Int64, Int64), asking }

    /// Why a copy stopped before it was in place.
    private enum Stop: Error {
        case failed(ProjectCopy.Failure)
        case noRoom(needed: Int64, available: Int64)
        /// Something already has the chosen name: the system's sentence for it.
        case exists(String)
    }

    func run(original: Project) async -> Outcome {
        let source = URL(fileURLWithPath: original.path, isDirectory: true)
        var askedPermission = false
        var step = Step.asking
        var back = Back.asking
        while true {
            switch step {

            case .asking:
                switch await screens.ask(message: host.questionMessage(for: original)) {
                case .cancel: return .closed                                   // ASK × Cancel
                case .update:                                                   // ASK × Update
                    host.updateOriginal(original)
                    return .updated
                case .copy:                                                     // ASK × Work on a Copy
                    let parent = source.deletingLastPathComponent()
                    step = .probing(Destination(
                        parent: parent,
                        folderName: host.freeFolderName(for: source.lastPathComponent, in: parent)))
                }

            case .probing(let dest) where dest.inPlace:
                // The save panel's grant is the place itself: making it is the probe.
                step = .checkingSpace(dest)

            case .probing(let dest):
                switch host.probeWrite(in: dest.parent) {
                case .ok:
                    step = .checkingSpace(dest)
                case .noPermission where !askedPermission:
                    step = .permission(dest)                                    // ASK × copy → PERM
                case .noPermission(let sentence), .refused(let sentence):
                    // A folder this Mac can read but not write (Q4): the save panel, its
                    // message the system's sentence and the approved line.
                    back = .asking
                    step = .choosingLocation(message: host.cannotWriteMessage(sentence),
                                             dest, back: .asking)               // SPACE × can't write
                }

            case .permission(let dest):
                guard let granted = await screens.askPermission(for: dest.parent) else {
                    step = .asking                                              // PERM × Cancel
                    continue
                }
                guard ProjectCopy.pathKey(granted.path) == ProjectCopy.pathKey(dest.parent.path) else {
                    step = .permission(dest)                                    // another folder: ask again
                    continue
                }
                host.keepGrant(for: granted)
                askedPermission = true
                step = .probing(dest)                                           // PERM × Allow

            case .checkingSpace(let dest):
                if host.isBeingAnalysed(source) {
                    step = .failed(.beingAnalysed, dest)
                    continue
                }
                do {
                    let entries = try await host.plan(source: source)
                    try host.checkRoom(entries, source: source, destinationParent: dest.parent)
                    step = .copying(entries, dest)                              // SPACE × room enough
                } catch let ProjectCopy.Failure.noRoom(needed, available) {
                    step = .noRoom(needed: needed, available: available, dest)  // SPACE × room short
                } catch let failure as ProjectCopy.Failure {
                    step = .failed(failure, dest)
                } catch {
                    step = .failed(.system(error.localizedDescription), dest)
                }

            case .noRoom(let needed, let available, let dest):
                switch await screens.noRoom(needed: needed, available: available) {
                case .elsewhere:                                                // ROOM × Choose Another Location…
                    back = .noRoom(needed, available)
                    // Beside the original, or on the disk chosen in the panel (owner, 15 Dec).
                    let message = dest.inPlace ? host.noRoomOnDiskMessage : host.noRoomMessage
                    step = .choosingLocation(message: message, dest, back: back)
                case .update:                                                   // ROOM × Update
                    host.updateOriginal(original)
                    return .updated
                case .cancel:
                    return .closed                                              // ROOM × Cancel
                }

            case .choosingLocation(let message, let dest, let from):
                guard let chosen = await screens.chooseLocation(
                    message: message, name: dest.folderName, near: dest.parent,
                    refusingInside: source
                ) else {
                    switch from {                                               // WHERE × Cancel
                    case .noRoom(let n, let a): step = .noRoom(needed: n, available: a, dest)
                    case .asking: step = .asking
                    }
                    continue
                }
                // Never inside the original: its next analysis would take in the copy's
                // recordings too. The panel refuses it with a reason and stays open; this is
                // the backstop, and the panel comes back, as for a name that exists.
                if CopyPlace.isInside(chosen, original: source) {
                    step = .choosingLocation(message: message, dest, back: from)
                    continue
                }
                step = .probing(Destination(
                    parent: chosen.deletingLastPathComponent(),
                    folderName: chosen.lastPathComponent, inPlace: true))

            case .copying(let entries, let dest):
                do {
                    return try await copy(entries, from: source, to: dest, original: original)
                } catch Stop.failed(.cancelled) {
                    return .closed                                              // CXL × finishes
                } catch Stop.noRoom(let needed, let available) {
                    step = .noRoom(needed: needed, available: available, dest)  // WHERE × room short
                } catch Stop.exists(let sentence) {
                    // Replace in the save panel never replaces the researcher's folder.
                    step = .choosingLocation(message: host.cannotWriteMessage(sentence),
                                             dest, back: back)
                } catch Stop.failed(let failure) {
                    step = .failed(failure, dest)                               // COPY × fails
                } catch {
                    step = .failed(.system(error.localizedDescription), dest)
                }

            case .failed(let failure, let dest):
                if await screens.couldNotCopy(name: original.name, cause: host.causeSentence(failure)) {
                    step = .checkingSpace(dest)                                 // FAIL × Try Again
                } else {
                    return .closed                                              // FAIL × Cancel
                }
            }
        }
    }

    /// COPY: the journal first, then the folder; the row appears at once under the
    /// original; nothing may start on the folder until the copy is in place.
    private func copy(
        _ entries: [ProjectCopy.Entry], from source: URL, to dest: Destination, original: Project
    ) async throws -> Outcome {
        let fm = FileManager.default
        // One copy at a time (COPY × e1): checked before anything is written, so a second
        // window's copy can never touch the first one's journal or folder.
        guard !host.isCopying else { throw Stop.failed(.system(host.alreadyCopyingSentence)) }
        let target = dest.inPlace ? dest.url : ProjectCopy.stagingURL(for: dest.url)
        if fm.fileExists(atPath: dest.url.path) {
            throw Stop.exists(CocoaError(.fileWriteFileExists, userInfo: [
                NSFilePathErrorKey: dest.url.path]).localizedDescription)
        }
        let rowID = UUID()
        do {
            try host.writeJournal(ProjectCopyJournal(staging: target.path, rowID: rowID))
        } catch {
            throw Stop.failed(.system(error.localizedDescription))
        }
        ProjectCopy.markBeingMade([target, dest.url], true)
        defer { ProjectCopy.markBeingMade([target, dest.url], false) }
        func undo() {
            if dest.inPlace {
                // Only the folder this copy made, never one the researcher had.
                if fm.fileExists(atPath: target.appendingPathComponent(ProjectCopy.unfinishedMarker).path) {
                    try? fm.removeItem(at: target)
                }
            } else {
                try? fm.removeItem(at: target)
            }
            host.clearJournal()
        }
        var made = false
        do {
            if !dest.inPlace { try? fm.removeItem(at: target) }   // one a crash left
            try fm.createDirectory(at: target, withIntermediateDirectories: false)
            made = true
            try Data().write(to: target.appendingPathComponent(ProjectCopy.unfinishedMarker))
        } catch {
            if made { try? fm.removeItem(at: target) }   // the folder this step made, empty
            host.clearJournal()
            if dest.inPlace, (error as NSError).code == CocoaError.fileWriteFileExists.rawValue {
                throw Stop.exists(error.localizedDescription)
            }
            throw Stop.failed(.system(error.localizedDescription))
        }
        if dest.inPlace {
            do {
                try host.checkRoom(entries, source: source, destinationParent: target)
            } catch let ProjectCopy.Failure.noRoom(needed, available) {
                undo()
                throw Stop.noRoom(needed: needed, available: available)
            }
        }
        let row = host.addCopyRow(of: original, id: rowID, stagingPath: target.path)
        do {
            try await host.runCopy(entries, from: source, into: target, row: row)
            // The answer travels with the copy, so no start of it can lose it.
            if ProjectCopy.markAnsweredForUpgrade(copyAt: target, finalPlace: dest.url) == false {
                log.notice("copy: no upgrade answer written into the copy; it may ask once")
            }
            let originalID = StudyMarker.read(folder: source)
            if dest.inPlace {
                try ProjectCopy.finishInPlace(destination: target, originalStudyID: originalID)
            } else {
                _ = try ProjectCopy.finish(staging: target, destination: dest.url,
                                           originalStudyID: originalID)
            }
            host.clearJournal()
            ProjectCopy.markBeingMade([target, dest.url], false)
            host.copyIsReady(row, at: dest.url)
            log.notice("copy: made, opening it")
            return .copied(row: row.id, destination: dest.url)
        } catch {
            undo()
            host.removeCopyRow(row.id)
            // Out of space mid-copy offers another place, as the check before it would:
            // Try Again would only fill the same disk again.
            if case let .noRoom(needed, available)? = error as? ProjectCopy.Failure {
                throw Stop.noRoom(needed: needed, available: available)
            }
            if let failure = error as? ProjectCopy.Failure { throw Stop.failed(failure) }
            if error is CancellationError { throw Stop.failed(.cancelled) }
            if case CopyMachinery.CopyError.alreadyInFlight = error {
                throw Stop.failed(.system(host.alreadyCopyingSentence))
            }
            throw Stop.failed(.system(error.localizedDescription))
        }
    }
}

// MARK: - The screens

enum UpgradeQuestionAnswer: Equatable { case copy, update, cancel }
enum NoRoomAnswer: Equatable { case elsewhere, update, cancel }

/// The questions the flow asks, each answered by the researcher.
@MainActor
protocol UpgradeCopyScreens {
    func ask(message: String) async -> UpgradeQuestionAnswer
    /// The open panel, opened on `folder`, with Allow. Nil for Cancel.
    func askPermission(for folder: URL) async -> URL?
    func noRoom(needed: Int64, available: Int64) async -> NoRoomAnswer
    /// The save panel, which refuses a place inside `original` with a reason and stays open.
    /// Nil for Cancel.
    func chooseLocation(message: String, name: String, near folder: URL,
                        refusingInside original: URL) async -> URL?
    /// "Couldn't copy …"; true for Try Again.
    func couldNotCopy(name: String, cause: String) async -> Bool
}

/// Whether the copy can be made in a folder.
enum WriteProbe: Equatable {
    case ok
    /// The sandbox (or the folder's owner) refuses: the open panel may grant it.
    case noPermission(String)
    /// The volume is read-only, or the folder refuses for another reason.
    case refused(String)
}

/// What the flow does to the app and the disk around it.
@MainActor
protocol UpgradeCopyHost {
    func questionMessage(for original: Project) -> String
    var noRoomMessage: String { get }
    /// The panel again, after the place chosen in it had no room either.
    var noRoomOnDiskMessage: String { get }
    func cannotWriteMessage(_ systemSentence: String) -> String
    func causeSentence(_ failure: ProjectCopy.Failure) -> String
    var alreadyCopyingSentence: String { get }

    func freeFolderName(for name: String, in parent: URL) -> String
    func probeWrite(in folder: URL) -> WriteProbe
    func keepGrant(for folder: URL)
    func isBeingAnalysed(_ source: URL) -> Bool
    func plan(source: URL) async throws -> [ProjectCopy.Entry]
    func checkRoom(_ entries: [ProjectCopy.Entry], source: URL, destinationParent: URL) throws

    /// Whether a copy is running anywhere in the app (one at a time).
    var isCopying: Bool { get }
    func addCopyRow(of original: Project, id: UUID, stagingPath: String) -> Project
    func removeCopyRow(_ id: UUID)
    func runCopy(_ entries: [ProjectCopy.Entry], from source: URL, into staging: URL, row: Project) async throws
    func writeJournal(_ journal: ProjectCopyJournal) throws
    func clearJournal()
    /// The copy is in place: move its row to it, and open it with the answer.
    func copyIsReady(_ row: Project, at destination: URL)
    /// Update This Project: open the original with the answer.
    func updateOriginal(_ original: Project)
}

// MARK: - Words

/// The flow's words (approved 12 and 13 Dec 2026), with the English an unconfigured
/// `I18n` falls back to.
@MainActor
enum UpgradeCopyText {
    static func t(_ leaf: String, _ i18n: I18n, _ vars: [String: String] = [:]) -> String {
        let key = "desktop.studyStartup." + leaf
        var value = i18n.t(key)
        if value == key { value = english[leaf, default: key] }
        for (k, v) in vars { value = value.replacingOccurrences(of: "{{\(k)}}", with: v) }
        return value
    }

    /// "This 0.52 beta will update …" or, from a Debug build, its whole version and build.
    static func question(name: String, i18n: I18n,
                         channel: DistributionChannel = .current,
                         version: String = Bundle.main.infoDictionary?["CFBundleShortVersionString"] as? String ?? "",
                         build: String = GeneratedBuildInfo.gitSHA) -> String {
        if channel == .debug {
            return t("copyQuestionDevelopment", i18n, ["version": version, "build": build, "name": name])
        }
        let short = version.split(separator: ".").prefix(2).joined(separator: ".")
        return t("copyQuestionBeta", i18n, ["version": short, "name": name])
    }

    static let english: [String: String] = [
        "copyQuestionTitle": "Work on a copy of this project?",
        "copyQuestionBeta": "This {{version}} beta will update “{{name}}”, and earlier versions of Bristlenose won’t open it after that. A copy leaves the original as it is.",
        "copyQuestionDevelopment": "This development build ({{version}}, build {{build}}) will update “{{name}}”, and no released version of Bristlenose will open it after that. A copy leaves the original as it is.",
        "workOnACopy": "Work on a Copy",
        "updateThisProject": "Update This Project",
        "copyPermissionMessage": "To put the copy beside “{{folder}}”, Bristlenose needs your permission to use this folder.",
        "copyAllow": "Allow",
        "chooseAnotherLocation": "Choose Another Location…",
        "copyNoRoomBeside": "There isn’t room beside the original. Choose another location for the copy.",
        "copyNoRoomOnDisk": "There isn’t enough room on this disk. Choose another location for the copy.",
        "copyInsideOriginal": "You can’t put a project inside another project’s folder.",
        "copyChooseLocation": "Choose another location for the copy.",
        "copySaveButton": "Copy",
        "copyFailedTitle": "Couldn’t copy “{{name}}”",
        "copyCauseNotOnThisMac": "One of its recordings wasn’t found on this Mac.",
        "copyCauseBeingAnalysed": "It’s being analysed right now.",
        "copyOriginalUnchanged": "The original hasn’t changed.",
        "copyTryAgain": "Try Again",
        "copyName": "{{name}} copy",
        "copyNameNumbered": "{{name}} copy {{n}}",
    ]
}

// MARK: - The app's screens (AppKit)

/// Each question as the stock AppKit primitive: an alert sheet, the open panel that grants
/// a folder, the save panel that chooses one.
@MainActor
struct AppKitUpgradeCopyScreens: UpgradeCopyScreens {
    let i18n: I18n

    private func alert(_ title: String, _ message: String, _ buttons: [String]) async -> Int {
        let alert = NSAlert()
        alert.messageText = title
        alert.informativeText = message
        for (i, b) in buttons.enumerated() {
            let button = alert.addButton(withTitle: b)
            // The last is Cancel: Escape answers it. The first is the default (Return).
            if i == buttons.count - 1, buttons.count > 1 { button.keyEquivalent = "\u{1b}" }
        }
        let response: NSApplication.ModalResponse
        if let host = PanelHost.window {
            response = await withCheckedContinuation { done in
                alert.beginSheetModal(for: host) { done.resume(returning: $0) }
            }
        } else {
            response = alert.runModal()
        }
        return response.rawValue - NSApplication.ModalResponse.alertFirstButtonReturn.rawValue
    }

    private func t(_ leaf: String, _ vars: [String: String] = [:]) -> String {
        UpgradeCopyText.t(leaf, i18n, vars)
    }

    func ask(message: String) async -> UpgradeQuestionAnswer {
        switch await alert(t("copyQuestionTitle"), message,
                           [t("workOnACopy"), t("updateThisProject"), i18n.t("common.buttons.cancel")]) {
        case 0: return .copy
        case 1: return .update
        default: return .cancel
        }
    }

    func askPermission(for folder: URL) async -> URL? {
        let panel = NSOpenPanel()
        panel.adoptHostAppearance()
        panel.canChooseDirectories = true
        panel.canChooseFiles = false
        panel.allowsMultipleSelection = false
        panel.canCreateDirectories = true
        panel.directoryURL = folder
        panel.prompt = t("copyAllow")
        panel.message = t("copyPermissionMessage", ["folder": folder.lastPathComponent])
        return await present(panel)
    }

    func noRoom(needed: Int64, available: Int64) async -> NoRoomAnswer {
        let f = ByteCountFormatter()
        f.countStyle = .file
        let message = String(format: i18n.t("desktop.chrome.copyDiskSpaceMessage"),
                             f.string(fromByteCount: needed), f.string(fromByteCount: available))
        switch await alert(i18n.t("desktop.chrome.copyDiskSpaceTitle"), message,
                           [t("chooseAnotherLocation"), t("updateThisProject"), i18n.t("common.buttons.cancel")]) {
        case 0: return .elsewhere
        case 1: return .update
        default: return .cancel
        }
    }

    func chooseLocation(message: String, name: String, near folder: URL,
                        refusingInside original: URL) async -> URL? {
        let panel = NSSavePanel()
        panel.canCreateDirectories = true
        panel.nameFieldStringValue = name
        panel.directoryURL = folder
        panel.prompt = t("copySaveButton")
        panel.message = message
        // The panel's delegate is weak: held here until the panel has closed.
        let refusal = InsideOriginalRefusal(original: original, reason: t("copyInsideOriginal"))
        panel.delegate = refusal
        defer { withExtendedLifetime(refusal) {} }
        return await present(panel)
    }

    func couldNotCopy(name: String, cause: String) async -> Bool {
        await alert(t("copyFailedTitle", ["name": name]),
                    cause + " " + t("copyOriginalUnchanged"),
                    [t("copyTryAgain"), i18n.t("common.buttons.cancel")]) == 0
    }

    private func present(_ panel: NSSavePanel) async -> URL? {
        panel.adoptHostAppearance()
        let response: NSApplication.ModalResponse
        if let host = PanelHost.window {
            response = await withCheckedContinuation { done in
                panel.beginSheetModal(for: host) { done.resume(returning: $0) }
            }
        } else {
            response = panel.runModal()
        }
        return response == .OK ? panel.url : nil
    }
}

/// Where a copy may go: never the original's folder or anything inside it, since the
/// original's next analysis would take in the copy's recordings too.
enum CopyPlace {
    /// Compared with symlinks resolved on both sides: the panel hands back a real path
    /// (`~/Library/CloudStorage/Dropbox/…`) while the sidebar may hold the original through
    /// a link (`~/Dropbox/…`), and a plain comparison let the copy in (review, 15 Dec 2026).
    /// The chosen place need not exist yet, so its parent is resolved and its name kept.
    nonisolated static func isInside(_ chosen: URL, original: URL) -> Bool {
        let at = chosen.standardizedFileURL.path
        let atKeys = [at, ProjectCopy.pathKey(at)]
        let src = original.standardizedFileURL.path
        let srcKeys = [src, ScanSelection.realPath(src), ProjectCopy.pathKey(src)]
        return atKeys.contains { at in srcKeys.contains { at == $0 || at.hasPrefix($0 + "/") } }
    }
}

/// The save panel asks its delegate to approve a place before it closes. Refusing with an
/// error is macOS's own way to say no with a reason: the panel shows it in an alert, OK
/// returns to the panel, and it stays where the researcher was (owner, 15 Dec 2026:
/// "You can't put a project inside another project's folder.").
@MainActor
final class InsideOriginalRefusal: NSObject, NSOpenSavePanelDelegate {
    let original: URL
    let reason: String

    init(original: URL, reason: String) {
        self.original = original
        self.reason = reason
    }

    func panel(_ sender: Any, validate url: URL) throws {
        guard CopyPlace.isInside(url, original: original) else { return }
        throw NSError(domain: "app.bristlenose.copy-place", code: 1,
                      userInfo: [NSLocalizedDescriptionKey: reason])
    }
}

// MARK: - Folder grants

/// The folders the researcher allowed a copy into, kept as security-scoped bookmarks so the
/// open panel is asked once per folder, never per copy (approved note on screen 2).
@MainActor
enum CopyFolderGrants {
    static let defaultsKey = "BristlenoseCopyFolderGrants"

    static func keep(_ folder: URL, defaults: UserDefaults = .standard) {
        guard let data = try? folder.bookmarkData(
            options: .withSecurityScope, includingResourceValuesForKeys: nil, relativeTo: nil
        ) else { return }
        var all = defaults.dictionary(forKey: defaultsKey) as? [String: Data] ?? [:]
        all[folder.standardizedFileURL.path] = data
        defaults.set(all, forKey: defaultsKey)
    }

    /// Start using a kept grant for `folder`, if there is one. Access lasts the session.
    @discardableResult
    static func use(_ folder: URL, defaults: UserDefaults = .standard) -> Bool {
        let all = defaults.dictionary(forKey: defaultsKey) as? [String: Data] ?? [:]
        guard let data = all[folder.standardizedFileURL.path] else { return false }
        var stale = false
        guard let url = try? URL(resolvingBookmarkData: data, options: .withSecurityScope,
                                 relativeTo: nil, bookmarkDataIsStale: &stale) else { return false }
        return url.startAccessingSecurityScopedResource()
    }
}

/// Whether a folder takes a new folder: a hidden probe, made and removed at once.
enum CopyWriteProbe {
    nonisolated static func probe(_ folder: URL) -> WriteProbe {
        let probe = folder.appendingPathComponent(".bristlenose-write-probe-\(UUID().uuidString)")
        do {
            try FileManager.default.createDirectory(at: probe, withIntermediateDirectories: false)
            try? FileManager.default.removeItem(at: probe)
            return .ok
        } catch {
            let ns = error as NSError
            let posix = (ns.userInfo[NSUnderlyingErrorKey] as? NSError).flatMap {
                $0.domain == NSPOSIXErrorDomain ? $0.code : nil
            }
            if ns.domain == NSCocoaErrorDomain, ns.code == CocoaError.fileWriteVolumeReadOnly.rawValue
                || posix == Int(EROFS) {
                return .refused(error.localizedDescription)
            }
            if ns.domain == NSCocoaErrorDomain, ns.code == CocoaError.fileWriteNoPermission.rawValue
                || posix == Int(EPERM) || posix == Int(EACCES) {
                return .noPermission(error.localizedDescription)
            }
            return .refused(error.localizedDescription)
        }
    }
}

/// Where the window goes after Cancel at "Work on a copy of this project?": back where it was
/// before the study that asked was selected (owner, 14 Dec 2026,
/// `docs/mockups/beta-copy-needs-updating.html`). Never the study that asked, which would only
/// ask again, nor another study waiting to be updated, which would ask at once and could pass
/// the question back and forth; nothing that has gone from the sidebar meanwhile; with nothing
/// left, no selection (the empty window's "Drop a folder…" pane).
enum UpgradeCancelReturn {
    static func selection(before: Set<SidebarSelection>, asked: UUID, projects: Set<UUID>,
                          folders: Set<UUID>, needsUpdating: Set<UUID>) -> Set<SidebarSelection> {
        before.filter { item in
            switch item {
            case .project(let id):
                return id != asked && projects.contains(id) && !needsUpdating.contains(id)
            case .folder(let id): return folders.contains(id)
            }
        }
    }

    /// Whether the window is still with the study that asked: selecting it, a row that has
    /// gone (the copy's, after a copy failed or was cancelled), or nothing. Someone who chose
    /// another row while a copy ran has moved on, and Cancel leaves them there.
    static func stillWith(asked: UUID, selection: Set<SidebarSelection>,
                          projects: Set<UUID>) -> Bool {
        selection.allSatisfy { item in
            if case .project(let id) = item { return id == asked || !projects.contains(id) }
            return false
        }
    }

    /// One selection change. The question's handler can run before or after the selection's
    /// own in the same update; either way the selection before the current one is
    /// recoverable: `from` if this change is already recorded, else the recorded `to`.
    struct Change {
        var from: Set<SidebarSelection> = []
        var to: Set<SidebarSelection> = []

        func before(current: Set<SidebarSelection>) -> Set<SidebarSelection> {
            to == current ? from : to
        }
    }
}
