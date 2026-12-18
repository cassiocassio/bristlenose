import Foundation
import OSLog
import SQLite3

private let log = Logger(subsystem: "app.bristlenose", category: "project-copy")

/// Copies a whole project folder before a beta or Debug build changes its format, so the
/// original stays openable by released versions ("Work on a Copy", schema-evolution plan
/// step 6). The logic, state by state: `docs/mockups/beta-copy-flow-logic.html`; the screens:
/// `beta-copy-before-upgrade.html` and `beta-copy-after-the-choice.html` (approved 12 and
/// 13 Dec 2026).
///
/// The promise this keeps: the original is never written, and nothing half-made ever looks
/// like a project. The copy is built under a hidden staging name beside its destination and
/// renamed into place only when whole; a journal in the app's support folder names the
/// staging folder while it exists, so a quit or crash mid-copy is cleaned up on the next
/// launch (`ProjectCopyJournal`).
///
/// Pure enough to test without a window: every step takes its folders as arguments, and the
/// one blocking read (a file that isn't on this Mac) is bounded (`withinLimit`).
enum ProjectCopy {

    /// Why a copy didn't happen. Each case maps to one approved cause on the "Couldn't copy"
    /// alert or to the no-room alert; `system` carries the error's own sentence, which macOS
    /// has already localised.
    enum Failure: Error, Equatable {
        /// A file that isn't on this Mac didn't arrive within the time limit, or has gone
        /// (pattern B of `docs/design-cloud-files.md`: no provider, no advice, no name).
        case recordingNotOnThisMac
        /// An analysis holds the project right now (its `run.pid` names a live process).
        case beingAnalysed
        case noRoom(needed: Int64, available: Int64)
        case cancelled
        case system(String)
    }

    /// One thing in the project folder, by its path from the folder.
    struct Entry: Equatable {
        enum Kind: Equatable { case directory, file, symlink, database }
        let relative: String
        let kind: Kind
        let size: Int64
        /// Its bytes aren't on this Mac (a cloud placeholder). Read with the bound.
        let notHere: Bool
    }

    /// How long one file that isn't on this Mac is waited for: Python's
    /// `fs.MATERIALISE_TIMEOUT_SECONDS`, so the app and the engine wait alike.
    static let readLimit: TimeInterval = 30 * 60

    static let outputFolder = "bristlenose-output"
    static let databaseRelative = "\(outputFolder)/.bristlenose/bristlenose.db"
    /// Left out of a copy: a live analysis's process record would make the copy look like
    /// one is running in it, and SQLite's side files are folded in by the backup.
    static let leftOut: Set<String> = [
        "\(outputFolder)/.bristlenose/run.pid",
        "\(databaseRelative)-wal",
        "\(databaseRelative)-shm",
        "\(databaseRelative)-journal",
    ]

    // MARK: - In progress

    /// Folders being made into a copy right now (the staging folder, and the destination
    /// it becomes). Nothing may start an engine or a run on them.
    @MainActor private static var inProgress: Set<String> = []

    @MainActor static func isBeingMade(_ path: String) -> Bool {
        inProgress.contains(pathKey(path))
    }

    @MainActor static func markBeingMade(_ urls: [URL], _ on: Bool) {
        for url in urls {
            let key = pathKey(url.path)
            if on { inProgress.insert(key) } else { inProgress.remove(key) }
        }
    }

    /// One spelling for a folder that may not exist yet: its parent's real path (symlinks
    /// and `/private` resolved, as the sidebar's own paths and Python's `resolve()` are),
    /// then its name. Keys the in-progress set and the one-shot answers.
    nonisolated static func pathKey(_ path: String) -> String {
        let url = URL(fileURLWithPath: path).standardizedFileURL
        let parent = ScanSelection.realPath(url.deletingLastPathComponent().path)
        return (parent as NSString).appendingPathComponent(url.lastPathComponent)
    }

    /// Written first into a folder a copy is being made in, removed last. Recovery removes
    /// a folder only if it holds this, or has the staging name, so a damaged journal can
    /// never point it at the researcher's work.
    static let unfinishedMarker = ".bristlenose-copy-unfinished"

    /// The researcher's answer to "Work on a copy of this project?", kept with the copy it
    /// was given for (`db.UPGRADE_COPY_MARKER`): a one-line file in the copy's output
    /// folder naming that folder as it will be once the copy is in place. The engine
    /// upgrades a study carrying it without asking and deletes it after, so no start of
    /// the copy asks again, however the starts race (owner's walk, 18 Dec 2026).
    static let upgradeCopyMarker = ".bristlenose-upgrade-copy"

    /// Writes `upgradeCopyMarker` into the copy being made at `target`, naming the output
    /// folder at `destination`. A copy of a study never analysed has no output folder and
    /// nothing to upgrade, so gets none (nil). A write that fails (false) leaves the copy
    /// asking once, as before; it never stops the copy.
    @discardableResult
    static func markAnsweredForUpgrade(copyAt target: URL, finalPlace destination: URL) -> Bool? {
        let output = target.appendingPathComponent(outputFolder, isDirectory: true)
        var isDirectory: ObjCBool = false
        guard FileManager.default.fileExists(atPath: output.path, isDirectory: &isDirectory),
              isDirectory.boolValue else { return nil }
        // Never through a link: the mark would land in whatever folder it points at.
        if (try? output.resourceValues(forKeys: [.isSymbolicLinkKey]))?.isSymbolicLink == true {
            return false
        }
        let named = destination.appendingPathComponent(outputFolder, isDirectory: true).path
        do {
            try Data((named + "\n").utf8).write(
                to: output.appendingPathComponent(upgradeCopyMarker), options: .atomic)
            return true
        } catch {
            return false
        }
    }

    // MARK: - Names

    /// The name a copy takes, as the Mac names a duplicate: "Interviews copy", then
    /// "Interviews copy 2", "Interviews copy 3". The two patterns are AppKit's own, per
    /// language (`Document.loctable`, "%@ copy" and "%1$@ copy %2$@"), as locale keys with
    /// `{{name}}` and `{{n}}`: French puts the word after a dash, Russian before the name.
    nonisolated static func copyName(
        of name: String, one: String, numbered: String, taken: (String) -> Bool
    ) -> String {
        let first = one.replacingOccurrences(of: "{{name}}", with: name)
        if !taken(first) { return first }
        var n = 2
        func nth() -> String {
            numbered.replacingOccurrences(of: "{{name}}", with: name)
                .replacingOccurrences(of: "{{n}}", with: String(n))
        }
        while taken(nth()) { n += 1 }
        return nth()
    }

    /// Where a copy is built before it is whole: beside its destination, hidden, with the
    /// drag-in copier's suffix (`CopyMachinery.stagingURL`), which no reader takes for a
    /// project or a recording.
    nonisolated static func stagingURL(for destination: URL) -> URL {
        CopyMachinery.stagingURL(for: destination)
    }

    // MARK: - Planning

    /// Every entry to copy, parents before children. A folder whose listing isn't on this
    /// Mac is listed within the time limit.
    nonisolated static func plan(
        source: URL,
        isDataless: (URL) -> Bool = CopyMachinery.isDataless,
        limit: TimeInterval = readLimit
    ) throws -> [Entry] {
        var out: [Entry] = []
        try walk(source, relative: "", into: &out, isDataless: isDataless, limit: limit)
        return out
    }

    nonisolated private static func walk(
        _ dir: URL, relative: String, into out: inout [Entry],
        isDataless: (URL) -> Bool, limit: TimeInterval
    ) throws {
        let names: [String]
        if isDataless(dir) {
            guard let listed = withinLimit(limit, {
                try? FileManager.default.contentsOfDirectory(atPath: dir.path)
            }) else { throw Failure.recordingNotOnThisMac }
            guard let listed else { throw Failure.system(unreadable(dir)) }
            names = listed
        } else {
            do { names = try FileManager.default.contentsOfDirectory(atPath: dir.path) }
            catch { throw Failure.system(error.localizedDescription) }
        }
        for name in names.sorted() {
            if ScanSelection.isOSMetadata(name) || name.hasSuffix(".bristlenose-copy") { continue }
            let rel = relative.isEmpty ? name : "\(relative)/\(name)"
            if leftOut.contains(rel) { continue }
            let url = dir.appendingPathComponent(name)
            var values = try? url.resourceValues(forKeys: [.isDirectoryKey, .isSymbolicLinkKey, .fileSizeKey])
            // A link on the way to the database (the output folder, `.bristlenose`, the file)
            // is copied through, never as a link: a copy holding the link would share the
            // original's database, and updating "the copy" would update the original
            // (review, 18 Dec 2026). Any other link, a recording's, stays a link.
            if values?.isSymbolicLink == true, Self.isOnTheWayToTheDatabase(rel) {
                values = try? url.resolvingSymlinksInPath()
                    .resourceValues(forKeys: [.isDirectoryKey, .isSymbolicLinkKey, .fileSizeKey])
                guard values != nil else { throw Failure.system(unreadable(url)) }
            }
            if values?.isSymbolicLink == true {
                out.append(Entry(relative: rel, kind: .symlink, size: 0, notHere: false))
            } else if values?.isDirectory == true {
                out.append(Entry(relative: rel, kind: .directory, size: 0, notHere: false))
                try walk(url, relative: rel, into: &out, isDataless: isDataless, limit: limit)
            } else {
                out.append(Entry(
                    relative: rel, kind: rel == databaseRelative ? .database : .file,
                    size: Int64(values?.fileSize ?? 0), notHere: isDataless(url)
                ))
            }
        }
    }

    /// Whether `relative` is the database or a folder holding it.
    nonisolated static func isOnTheWayToTheDatabase(_ relative: String) -> Bool {
        relative == databaseRelative || databaseRelative.hasPrefix(relative + "/")
    }

    /// Bytes the copy will take on its destination volume. When the copy `clones` (beside
    /// the original on one APFS volume) a file on this Mac costs nothing; a file that isn't
    /// on this Mac counts at full size, since its arrival can't be predicted. The database
    /// is written fresh by the backup, and once more by the update's own pre-upgrade copy.
    nonisolated static func bytesNeeded(_ entries: [Entry], clones: Bool) -> Int64 {
        entries.reduce(Int64(0)) { sum, e in
            switch e.kind {
            case .directory, .symlink: return sum
            case .database: return sum + 2 * e.size
            case .file: return sum + (clones && !e.notHere ? 0 : e.size)
            }
        }
    }

    /// The space check, before anything is written. One volume is not enough for a copy to
    /// cost nothing: the volume must also clone (HFS+, exFAT and network shares don't).
    nonisolated static func checkRoom(
        _ entries: [Entry], source: URL, destinationParent: URL,
        available: (URL) -> Int64? = CopyMachinery.availableBytes,
        volumeClones: (URL) -> Bool = CopyMachinery.volumeSupportsCloning
    ) throws {
        let clones = CopyMachinery.sourcesShareVolume(with: destinationParent, sources: [source])
            && volumeClones(destinationParent)
        let needed = bytesNeeded(entries, clones: clones)
        guard let free = available(destinationParent) else { return }
        if free < needed { throw Failure.noRoom(needed: needed, available: free) }
    }

    /// Whether an analysis holds the project now.
    nonisolated static func isBeingAnalysed(_ source: URL) -> Bool {
        let pid = source.appendingPathComponent(outputFolder)
            .appendingPathComponent(".bristlenose").appendingPathComponent(EventLogReader.pidFilename)
        return EventLogReader.pythonOwnedRunIsAlive(at: pid)
    }

    // MARK: - Copying

    /// Copy `entries` from `source` into `staging`, which must not exist. Throws
    /// `Failure.cancelled` at the next file once `isCancelled` says so. On any throw the
    /// staging folder is removed: nothing half-made is left.
    nonisolated static func copy(
        _ entries: [Entry], from source: URL, into staging: URL,
        limit: TimeInterval = readLimit,
        isDataless: (URL) -> Bool = CopyMachinery.isDataless,
        isCancelled: () -> Bool = { false },
        progress: (Double) -> Void = { _ in },
        available: (URL) -> Int64? = CopyMachinery.availableBytes,
        copyItem: (URL, URL) throws -> Void = { try FileManager.default.copyItem(at: $0, to: $1) }
    ) throws {
        let fm = FileManager.default
        let total = max(Double(entries.reduce(Int64(0)) { $0 + $1.size }), 1)
        var done: Int64 = 0
        do {
            // The flow makes the staging folder first, so the copy's row has a folder to
            // stand on (one a crash left is removed before that).
            do { try fm.createDirectory(at: staging, withIntermediateDirectories: true) }
            catch { throw writeFailure(error) }
            for e in entries {
                if isCancelled() { throw Failure.cancelled }
                let from = source.appendingPathComponent(e.relative)
                let to = staging.appendingPathComponent(e.relative)
                switch e.kind {
                case .directory:
                    do { try fm.createDirectory(at: to, withIntermediateDirectories: true) }
                    catch { throw writeFailure(error) }
                case .symlink:
                    do { try copyItem(from, to) }
                    catch { throw writeFailure(error) }
                case .database:
                    try fetchIfNeeded(from, isDataless: isDataless, limit: limit)
                    try backUpDatabase(from: from, to: to, isCancelled: isCancelled)
                case .file:
                    try fetchIfNeeded(from, isDataless: isDataless, limit: limit)
                    if isCancelled() { throw Failure.cancelled }
                    do { try copyItem(from, to) }   // a clone on one APFS volume
                    catch {
                        if !fm.fileExists(atPath: from.path) { throw Failure.recordingNotOnThisMac }
                        throw writeFailure(error)
                    }
                }
                done += e.size
                progress(Double(done) / total)
            }
            // Cancel pressed during the last file still cancels (review, 14 Dec).
            if isCancelled() { throw Failure.cancelled }
        } catch {
            try? fm.removeItem(at: staging)
            // The disk filled while copying (the check can't see what else is writing, and
            // a volume can report room it doesn't have): the no-room case, measured now the
            // half-made copy has gone, so the researcher is offered another place, not a retry.
            if error is OutOfSpace {
                throw Failure.noRoom(needed: bytesNeeded(entries, clones: false),
                                     available: available(staging.deletingLastPathComponent()) ?? 0)
            }
            throw error
        }
    }

    /// A write that failed because the disk is full, before it becomes `Failure.noRoom`.
    private struct OutOfSpace: Error {}

    /// The failure a write error becomes: out of space, or the system's own sentence.
    nonisolated private static func writeFailure(_ error: Error) -> Error {
        isOutOfSpace(error) ? OutOfSpace() : Failure.system(error.localizedDescription)
    }

    /// Cocoa's out-of-space error, or `ENOSPC` itself or beneath it.
    nonisolated static func isOutOfSpace(_ error: Error) -> Bool {
        let ns = error as NSError
        if ns.domain == NSCocoaErrorDomain, ns.code == CocoaError.fileWriteOutOfSpace.rawValue { return true }
        if ns.domain == NSPOSIXErrorDomain, ns.code == Int(ENOSPC) { return true }
        if let under = ns.userInfo[NSUnderlyingErrorKey] as? NSError { return isOutOfSpace(under) }
        return false
    }

    /// Put the finished copy in place and give it its own study id. The rename is the moment
    /// the copy becomes a project; before it there is only the hidden staging folder.
    nonisolated static func finish(staging: URL, destination: URL, originalStudyID: String?) throws -> String? {
        let fm = FileManager.default
        do { try fm.moveItem(at: staging, to: destination) }
        catch {
            try? fm.removeItem(at: staging)
            throw Failure.system(error.localizedDescription)
        }
        try? fm.removeItem(at: destination.appendingPathComponent(unfinishedMarker))
        // The copy carries the original's marker; it gets its own now, before anything opens
        // it, so the sidebar never holds one study twice and an agent configured against the
        // original never follows the copy (docs/design-project-identity.md §9).
        guard let originalStudyID else { return nil }
        return try? StudyMarker.remint(folder: destination, copiedFrom: originalStudyID)
    }

    /// A copy made in the place the save panel granted: no rename, so it becomes a project
    /// when its unfinished marker goes. Then it gets its own study id, as `finish` gives one.
    nonisolated static func finishInPlace(destination: URL, originalStudyID: String?) throws {
        do { try FileManager.default.removeItem(at: destination.appendingPathComponent(unfinishedMarker)) }
        catch { throw Failure.system(error.localizedDescription) }
        guard let originalStudyID else { return }
        _ = try? StudyMarker.remint(folder: destination, copiedFrom: originalStudyID)
    }

    /// The database, through SQLite's own backup: one consistent moment, with any committed
    /// work still in the write-ahead log folded in. Never raw bytes, which a writer elsewhere
    /// could tear.
    nonisolated static func backUpDatabase(
        from: URL, to: URL, isCancelled: () -> Bool = { false }
    ) throws {
        var src: OpaquePointer?
        var dst: OpaquePointer?
        defer { sqlite3_close(src); sqlite3_close(dst) }
        guard sqlite3_open_v2(from.path, &src, SQLITE_OPEN_READONLY | SQLITE_OPEN_NOMUTEX, nil) == SQLITE_OK else {
            throw Failure.system(String(cString: sqlite3_errmsg(src)))
        }
        guard sqlite3_open_v2(to.path, &dst, SQLITE_OPEN_READWRITE | SQLITE_OPEN_CREATE | SQLITE_OPEN_NOMUTEX, nil) == SQLITE_OK else {
            throw Failure.system(String(cString: sqlite3_errmsg(dst)))
        }
        guard let backup = sqlite3_backup_init(dst, "main", src, "main") else {
            throw Failure.system(String(cString: sqlite3_errmsg(dst)))
        }
        var rc: Int32
        repeat {
            if isCancelled() { sqlite3_backup_finish(backup); throw Failure.cancelled }
            rc = sqlite3_backup_step(backup, 256)
            if rc == SQLITE_BUSY || rc == SQLITE_LOCKED { sqlite3_sleep(20) }
        } while rc == SQLITE_OK || rc == SQLITE_BUSY || rc == SQLITE_LOCKED
        sqlite3_backup_finish(backup)
        if rc == SQLITE_FULL { throw OutOfSpace() }
        guard rc == SQLITE_DONE else { throw Failure.system(String(cString: sqlite3_errstr(rc))) }
        // The backup carries the original's write-ahead-log mode in its header; leave the
        // copy one self-contained file, with no side files to travel with it. The engine
        // turns the log back on when it opens the copy.
        guard sqlite3_exec(dst, "pragma journal_mode=delete", nil, nil, nil) == SQLITE_OK else {
            throw Failure.system(String(cString: sqlite3_errmsg(dst)))
        }
    }

    /// Pattern A: a file that isn't on this Mac is read within the limit, silently. Reading
    /// a byte is what makes the provider fetch it; the provider swaps the file in whole.
    nonisolated static func fetchIfNeeded(_ url: URL, isDataless: (URL) -> Bool, limit: TimeInterval) throws {
        guard isDataless(url) else { return }
        guard let read = withinLimit(limit, { () -> Bool in
            guard let handle = try? FileHandle(forReadingFrom: url) else { return false }
            defer { try? handle.close() }
            return (try? handle.read(upToCount: 1)) != nil
        }) else {
            log.notice("copy: a file that isn't on this Mac didn't arrive within the limit")
            throw Failure.recordingNotOnThisMac
        }
        if !read { throw Failure.recordingNotOnThisMac }
    }

    /// Run blocking `work` on its own thread and wait at most `seconds`. Nil when the time
    /// ran out; the thread is then left to finish on its own (a blocked read can't be
    /// interrupted), and its result is dropped.
    nonisolated static func withinLimit<T>(_ seconds: TimeInterval, _ work: @escaping () -> T) -> T? {
        let box = LimitBox<T>()
        let done = DispatchSemaphore(value: 0)
        let thread = Thread {
            let v = work()
            box.lock.lock(); box.value = v; box.lock.unlock()
            done.signal()
        }
        thread.start()
        guard done.wait(timeout: .now() + seconds) == .success else { return nil }
        box.lock.lock(); defer { box.lock.unlock() }
        return box.value
    }

    nonisolated private static func unreadable(_ url: URL) -> String {
        CocoaError(.fileReadUnknown, userInfo: [NSFilePathErrorKey: url.path]).localizedDescription
    }
}

/// What a bounded read hands back across threads.
private final class LimitBox<T>: @unchecked Sendable {
    let lock = NSLock()
    var value: T?
}

/// The record of a copy in progress, so a quit or crash mid-copy leaves nothing behind: on
/// launch a journal left over names the staging folder and the copy's sidebar row, and both
/// are removed (`docs/mockups/beta-copy-flow-logic.html`, COPY on quit). One copy runs at a
/// time, so one file holds it.
struct ProjectCopyJournal: Codable, Equatable {
    var staging: String
    var rowID: UUID

    static let filename = "project-copy.json"

    /// Beside this scope's sidebar: a copy a branch build left half-made names a row only
    /// that branch's sidebar holds, so a `main` launch must not read it and clear it.
    static var defaultURL: URL {
        SidebarScope.current.supportDirectory().appendingPathComponent(filename)
    }

    static func write(_ journal: ProjectCopyJournal, to url: URL = defaultURL) throws {
        try FileManager.default.createDirectory(
            at: url.deletingLastPathComponent(), withIntermediateDirectories: true
        )
        try JSONEncoder().encode(journal).write(to: url, options: .atomic)
    }

    static func read(at url: URL = defaultURL) -> ProjectCopyJournal? {
        guard let data = try? Data(contentsOf: url) else { return nil }
        return try? JSONDecoder().decode(ProjectCopyJournal.self, from: data)
    }

    static func clear(at url: URL = defaultURL) {
        try? FileManager.default.removeItem(at: url)
    }

    /// At launch: remove what an interrupted copy left, and return the sidebar row to drop.
    /// Nil, with the journal kept, when it is there but couldn't be removed, or its disk is
    /// out of reach: the row's bookmark is the next launch's way back in.
    /// Only a folder with the staging suffix, or holding the unfinished marker, is ever
    /// removed, so a damaged journal cannot point this at the researcher's work.
    @discardableResult
    static func recover(at url: URL = defaultURL) -> UUID? {
        guard let journal = read(at: url) else { clear(at: url); return nil }
        let staging = URL(fileURLWithPath: journal.staging, isDirectory: true)
        let named = staging.lastPathComponent.hasPrefix(".")
            && staging.lastPathComponent.hasSuffix(".bristlenose-copy")
        let marked = FileManager.default.fileExists(
            atPath: staging.appendingPathComponent(ProjectCopy.unfinishedMarker).path)
        if named || marked {
            do {
                try FileManager.default.removeItem(at: staging)
                log.notice("copy: removed what an interrupted copy left")
            } catch {
                // Kept, with its row, for the next launch: dropped, the half-made copy
                // would stay on the disk with nothing pointing at it (review, 14 Dec).
                log.error("copy: could not remove what an interrupted copy left: \(error.localizedDescription, privacy: .public)")
                return nil
            }
        } else if !FileManager.default.fileExists(atPath: staging.deletingLastPathComponent().path) {
            // A disk that isn't there now: the copy may be on it, so try again next launch.
            log.notice("copy: what an interrupted copy left is out of reach; trying again next launch")
            return nil
        } else {
            log.notice("copy: an interrupted copy left nothing this app can see to remove")
        }
        clear(at: url)
        return journal.rowID
    }
}
