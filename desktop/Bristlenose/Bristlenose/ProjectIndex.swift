import AppKit
import Foundation
import OSLog

private let log = Logger(subsystem: "app.bristlenose", category: "project-index")

// MARK: - Location model

/// Where a project lives on disk — auto-detected from the path on creation.
/// Persisted to `projects.json` for availability detection when volumes unmount.
struct Location: Codable, Hashable {
    enum LocationType: String, Codable {
        case local, volume, network, cloud
    }

    var type: LocationType
    var volumeName: String?
    var volumeRelativePath: String?
    var displayHint: String

    enum CodingKeys: String, CodingKey {
        case type
        case volumeName = "volume_name"
        case volumeRelativePath = "volume_relative_path"
        case displayHint = "display_hint"
    }
}

// MARK: - Project model

/// A project entry in the sidebar — a logical container referencing files on disk.
///
/// `path` is the project's home directory (pipeline output goes here), and the
/// pipeline scans all of it: a study is always a folder study. A legacy record
/// from the retired loose-file study may still list its files; the decoder
/// ignores that key, so it reads as a folder study of `path` and the next save
/// drops it (22 Oct 2026).
///
/// This follows the Logic Pro / Final Cut precedent: the project is a logical
/// thing, the files are references. See `docs/design-project-sidebar.md`.
struct Project: Identifiable, Hashable, Codable {
    /// Per-project schema version. `0` means a pre-v1 record (missing on decode);
    /// migration on load upgrades to `1`. Bump in lockstep with breaking schema
    /// changes; always decode-with-default so older readers don't crash on
    /// newer files.
    static let currentSchemaVersion: Int = 1

    var id: UUID
    var name: String
    var path: String
    /// The path last observed to resolve successfully. Display fallback when
    /// the live path has drifted but the bookmark still resolves to a different
    /// URL — keeps the sidebar truthful while the bookmark re-anchors.
    var lastSeenPath: String
    /// Stable filesystem identity captured from `URLResourceKey.fileResourceIdentifierKey`,
    /// base64-encoded. Used by drag-onto-existing dedupe (#11) and lazy-captured
    /// on first availability resolution if not present.
    var resourceIdentifier: String?
    var schemaVersion: Int
    var location: Location?
    var bookmarkData: Data?
    var icon: String?
    var folderId: UUID?
    var position: Int
    var createdAt: Date
    var lastOpened: Date?
    /// Timestamp of the last successful `bristlenose run` against this project.
    /// Sourced from the manifest's final-stage completion time; mirrored here
    /// so sidebar rows can show "Analysed 2 hours ago" without re-reading the
    /// manifest on every render. Reactive pipeline state lives in
    /// `PipelineRunner.state[project.id]`, not on this model.
    var lastPipelineRunAt: Date?
    /// Whether agents may read this project (Turn On Agent Access). Host-side
    /// — in `projects.json`, NOT the per-project DB: the DB is only readable
    /// while *that* project's serve runs, so a DB flag makes "on, but not
    /// open" unrenderable, and that is a badge state the design needs
    /// (`docs/design-mcp-extension.md` §3.6a). A permission, not a
    /// connection — turning it on with no agent installed succeeds.
    /// `ServeManager.syncHandshake()` reads it via `agentAccessResolver`.
    var agentAccess: Bool
    /// The lens this project was last left on (`Tab.rawValue`), restored when a
    /// window opens on it. Host-side, in `projects.json`, deliberately **not**
    /// inside the researcher's project folder: this is window management, not
    /// study data, and it has no business travelling with the study to a
    /// client's Drive. See `docs/design-workspace.md` §"What a window opens
    /// onto" for why a wrong restore costs a click and a wrong reset can cost a
    /// search.
    var lastLens: String?
    /// Where in that lens — the element the reader was on (a quote card, a code
    /// row, a Signals card), a place on Sessions (`s1#t-66`, or a bare `s1`), nil
    /// elsewhere (decision #182, 9 Nov 2026). Meaningless without `lastLens`,
    /// which is why `LensAnchor` interprets the pair rather than this alone.
    /// Cleared when a run finishes (`recordPipelineRun`).
    var lastAnchor: String?
    /// The study id the project folder's marker carries
    /// (`bristlenose-output/.bristlenose/study.json`, `StudyMarker`). How the
    /// sidebar recognises a study after a move or a copy without comparing
    /// paths (`docs/design-project-identity.md` §9). Nil until the folder has
    /// been analysed or served once, and for a project whose folder is out of
    /// reach.
    var studyID: String?
    /// The study this one was copied from, when the folder's marker says so
    /// (`StudyMarker.copiedFrom`). Shown on the row's hover as where the copy
    /// came from (`CopyProvenance`). Nil for an original.
    var copiedFrom: String?
    /// A copy Work on a Copy made, still waiting for its first open: the researcher's answer
    /// ("work on a copy", so update the copy) is kept here until then, so a quit before the
    /// copy opened doesn't ask again about the copy (owner, 14 Dec 2026). Taken, and cleared,
    /// by the first start or run of the copy, so a later upgrade still asks.
    var updatesOnFirstOpen: Bool = false

    enum CodingKeys: String, CodingKey {
        case id, name, path, icon, position
        case schemaVersion = "schema_version"
        case lastSeenPath = "last_seen_path"
        case resourceIdentifier = "resource_identifier"
        case location
        case bookmarkData = "bookmark_data"
        case folderId = "folder_id"
        case createdAt = "created_at"
        case lastOpened = "last_opened"
        case lastPipelineRunAt = "last_pipeline_run_at"
        case agentAccess = "agent_access"
        case lastLens = "last_lens"
        case lastAnchor = "last_anchor"
        case studyID = "study_id"
        case copiedFrom = "copied_from"
        case updatesOnFirstOpen = "updates_on_first_open"
    }

    // Custom coding for bookmarkData (Base64 string in JSON instead of byte array).

    init(from decoder: Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        id = try container.decode(UUID.self, forKey: .id)
        name = try container.decode(String.self, forKey: .name)
        path = try container.decode(String.self, forKey: .path)
        // Pre-v1 records have no schemaVersion; decode-with-default flags them
        // for migration on load. `lastSeenPath` defaults to `path` for the same
        // reason — the load-time migration block fills it in for real.
        schemaVersion = try container.decodeIfPresent(Int.self, forKey: .schemaVersion) ?? 0
        lastSeenPath = try container.decodeIfPresent(String.self, forKey: .lastSeenPath) ?? path
        resourceIdentifier = try container.decodeIfPresent(String.self, forKey: .resourceIdentifier)
        icon = try container.decodeIfPresent(String.self, forKey: .icon)
        location = try container.decodeIfPresent(Location.self, forKey: .location)
        if let b64 = try container.decodeIfPresent(String.self, forKey: .bookmarkData) {
            bookmarkData = Data(base64Encoded: b64)
        } else {
            bookmarkData = nil
        }
        folderId = try container.decodeIfPresent(UUID.self, forKey: .folderId)
        position = try container.decodeIfPresent(Int.self, forKey: .position) ?? 0
        createdAt = try container.decode(Date.self, forKey: .createdAt)
        lastOpened = try container.decodeIfPresent(Date.self, forKey: .lastOpened)
        lastPipelineRunAt = try container.decodeIfPresent(Date.self, forKey: .lastPipelineRunAt)
        // Decode-with-default like `position`/`collapsed` — older projects.json
        // files have no agent_access key and must keep parsing. Default OFF:
        // exposure is an explicit act (Option B, design §3.3).
        agentAccess = try container.decodeIfPresent(Bool.self, forKey: .agentAccess) ?? false
        // Absent for every project that predates lens memory, and for one never
        // opened. Both mean the same thing and want the same answer: land on
        // the Project dashboard, which is exactly the never-opened case the
        // design says the dashboard is right for.
        lastLens = try container.decodeIfPresent(String.self, forKey: .lastLens)
        lastAnchor = try container.decodeIfPresent(String.self, forKey: .lastAnchor)
        studyID = try container.decodeIfPresent(String.self, forKey: .studyID)
        copiedFrom = try container.decodeIfPresent(String.self, forKey: .copiedFrom)
        updatesOnFirstOpen = try container.decodeIfPresent(Bool.self, forKey: .updatesOnFirstOpen) ?? false
    }

    func encode(to encoder: Encoder) throws {
        var container = encoder.container(keyedBy: CodingKeys.self)
        try container.encode(id, forKey: .id)
        try container.encode(name, forKey: .name)
        try container.encode(path, forKey: .path)
        try container.encode(schemaVersion, forKey: .schemaVersion)
        try container.encode(lastSeenPath, forKey: .lastSeenPath)
        try container.encodeIfPresent(resourceIdentifier, forKey: .resourceIdentifier)
        try container.encodeIfPresent(icon, forKey: .icon)
        try container.encodeIfPresent(location, forKey: .location)
        try container.encodeIfPresent(bookmarkData?.base64EncodedString(), forKey: .bookmarkData)
        try container.encodeIfPresent(folderId, forKey: .folderId)
        try container.encode(position, forKey: .position)
        try container.encode(createdAt, forKey: .createdAt)
        try container.encodeIfPresent(lastOpened, forKey: .lastOpened)
        try container.encodeIfPresent(lastPipelineRunAt, forKey: .lastPipelineRunAt)
        try container.encode(agentAccess, forKey: .agentAccess)
        try container.encodeIfPresent(lastLens, forKey: .lastLens)
        try container.encodeIfPresent(lastAnchor, forKey: .lastAnchor)
        try container.encodeIfPresent(studyID, forKey: .studyID)
        try container.encodeIfPresent(copiedFrom, forKey: .copiedFrom)
        if updatesOnFirstOpen { try container.encode(true, forKey: .updatesOnFirstOpen) }
    }

    init(id: UUID, name: String, path: String,
         icon: String? = nil, location: Location? = nil, bookmarkData: Data? = nil,
         folderId: UUID? = nil, position: Int = 0, createdAt: Date = Date(),
         lastOpened: Date? = nil, lastPipelineRunAt: Date? = nil,
         lastSeenPath: String? = nil, resourceIdentifier: String? = nil,
         schemaVersion: Int = Project.currentSchemaVersion,
         agentAccess: Bool = false, lastLens: String? = nil,
         lastAnchor: String? = nil, studyID: String? = nil) {
        self.id = id
        self.name = name
        self.path = path
        self.lastSeenPath = lastSeenPath ?? path
        self.resourceIdentifier = resourceIdentifier
        self.schemaVersion = schemaVersion
        self.icon = icon
        self.location = location
        self.bookmarkData = bookmarkData
        self.folderId = folderId
        self.position = position
        self.createdAt = createdAt
        self.lastOpened = lastOpened
        self.lastPipelineRunAt = lastPipelineRunAt
        self.agentAccess = agentAccess
        self.lastLens = lastLens
        self.lastAnchor = lastAnchor
        self.studyID = studyID
    }

    /// Whether the project directory is currently accessible on disk.
    /// Thin convenience wrapper around `availability` (defined in
    /// `ProjectAvailability.swift`). Prefer `availability` for new code that
    /// needs to discriminate cases.
    var isAvailable: Bool { availability.isReady }
}

// MARK: - Folder model

/// A one-level-deep folder for grouping projects in the sidebar.
/// Folder names are display-only — never construct filesystem paths from them.
struct Folder: Identifiable, Hashable, Codable {
    var id: UUID
    var name: String
    var collapsed: Bool
    var position: Int
    var createdAt: Date
    /// Finder-tag colour numbers (1–7), in the order applied: colours only, no
    /// names, since a name on a Bristlenose-only grouping can be searched
    /// nowhere (`docs/design-finder-tags.md`). Left out of `projects.json`
    /// while empty, so a file written with `BristlenoseFinderTags` off is
    /// unchanged.
    var colours: [Int] = []

    enum CodingKeys: String, CodingKey {
        case id, name, collapsed, position, colours
        case createdAt = "created_at"
    }

    /// Custom decoder for backward compatibility — old `projects.json` files
    /// have FolderStub shapes with only `id` and `name`.
    init(from decoder: Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        id = try container.decode(UUID.self, forKey: .id)
        name = try container.decode(String.self, forKey: .name)
        collapsed = try container.decodeIfPresent(Bool.self, forKey: .collapsed) ?? false
        position = try container.decodeIfPresent(Int.self, forKey: .position) ?? 0
        createdAt = try container.decodeIfPresent(Date.self, forKey: .createdAt) ?? Date()
        colours = try container.decodeIfPresent([Int].self, forKey: .colours) ?? []
    }

    func encode(to encoder: Encoder) throws {
        var container = encoder.container(keyedBy: CodingKeys.self)
        try container.encode(id, forKey: .id)
        try container.encode(name, forKey: .name)
        try container.encode(collapsed, forKey: .collapsed)
        try container.encode(position, forKey: .position)
        try container.encode(createdAt, forKey: .createdAt)
        if !colours.isEmpty { try container.encode(colours, forKey: .colours) }
    }

    init(id: UUID, name: String, collapsed: Bool = false, position: Int = 0, createdAt: Date = Date()) {
        self.id = id
        self.name = name
        self.collapsed = collapsed
        self.position = position
        self.createdAt = createdAt
    }
}

// MARK: - Sidebar item (ordering)

/// Unified type for sorting folders and root-level projects together.
enum SidebarItem: Identifiable {
    case folder(Folder)
    case project(Project)

    var id: UUID {
        switch self {
        case .folder(let f): f.id
        case .project(let p): p.id
        }
    }

    var position: Int {
        switch self {
        case .folder(let f): f.position
        case .project(let p): p.position
        }
    }

    var createdAt: Date {
        switch self {
        case .folder(let f): f.createdAt
        case .project(let p): p.createdAt
        }
    }
}

// MARK: - Sidebar selection

/// What is selected in the sidebar — a project or a folder.
/// Used as the `List(selection:)` tag type.
enum SidebarSelection: Hashable {
    case project(UUID)
    case folder(UUID)
}

// MARK: - Notification names

extension Notification.Name {
    /// Posted by File ▸ Import ▸ <platform>… — opens the cloud-import window
    /// against that platform's live APIs, pre-selecting the current project as
    /// the destination. `object` carries the `CloudPlatform`.
    static let openCloudImport = Notification.Name("bristlenoseOpenCloudImport")

    /// Posted by Diagnostics ▸ Google Meet Import — opens the same window
    /// against fixtures. `object` carries the `CloudImportScenario`.
    ///
    /// A separate notification rather than a parameter on the one above, so
    /// that no code path can reach the fixture source by passing a wrong or
    /// defaulted argument: the only way in is a menu item that says so.
    static let openCloudImportFixture = Notification.Name("bristlenoseOpenCloudImportFixture")

    // NOTE: `toggleProjectsSidebar` was removed 28 Jul 2026, and the whole
    // menu-bar family followed on 16 Aug 2026 — New Project, New Folder, Add
    // Files, Welcome, Show Transcripts, Rename ×2, Delete Folder, Move To,
    // Locate, Stop, Remove from Sidebar, AI & Privacy, Send to Miro, Switch
    // Session. Each was a broadcast every open window answered, so ⌘N created a
    // project per window and Rename opened an editor in all of them. They are
    // now `WindowCommand` cases routed to the key window — see
    // `WindowCommandFocus.swift`, gated by `desktop/scripts/check-menu-routing.sh`.
    //
    // The two above survive because they open a dedicated `Window` scene rather
    // than reaching into a project window, so there is exactly one receiver by
    // construction.
}

// MARK: - Project index (persistence)

/// Manages the list of projects persisted to `projects.json` in Application Support.
///
/// Storage location: `~/Library/Application Support/Bristlenose/projects.json`
/// Schema follows `docs/design-multi-project.md` §1 — Phase 1 uses a subset
/// (no folders, no location, no archived/position fields).
@MainActor
final class ProjectIndex: ObservableObject {

    @Published var projects: [Project] = []
    @Published var folders: [Folder] = []
    /// `projects.json` would not decode at launch and was set aside, so the
    /// sidebar starts empty. One window says so, once, with a sheet alert
    /// (decision #19, 22 Oct 2026); until then the researcher met an empty
    /// Welcome screen and nothing else. Read through
    /// `claimListSetAsideNotice()`, so two windows restored at launch don't
    /// both show it (the per-window-handler-on-an-app-wide-flag trap).
    private(set) var listWasSetAside = false
    private var listSetAsideNoticeClaimed = false

    /// True for exactly one caller, and only after a set-aside.
    func claimListSetAsideNotice() -> Bool {
        guard listWasSetAside, !listSetAsideNoticeClaimed else { return false }
        listSetAsideNoticeClaimed = true
        return true
    }
    /// Per-project data state — unanalysed files, missing files, and
    /// session count — published by `ProjectFolderWatcher`. Absent entry =
    /// no watcher running (project not ready, or watcher not yet started).
    /// `.empty` value = watcher running, nothing to show.
    ///
    /// **F14 policy:** for projects that have never been analysed
    /// (`lastPipelineRunAt == nil`), `newFiles` is zeroed before publishing —
    /// "unanalysed" only makes sense once an analysis baseline exists.
    /// `sessionCount` and `missingFiles` are unaffected.
    @Published var unanalysed: [UUID: UnanalysedState] = [:]

    /// Transient (not persisted) one-shot signal: the id of a just-created
    /// project that was auto-assigned a random icon and should play the reveal
    /// animation once. The sidebar row consumes it via `consumeIconReveal`.
    @Published var pendingIconReveal: UUID?

    /// Transient (not persisted) one-shot signal: the id of a project OR folder
    /// that should begin inline rename the next time the sidebar renders. Set by
    /// New Folder (rename-on-create), the menu-bar "Rename …" items, and the
    /// row context menu. The AppKit outline consumes it via `consumeRename` and
    /// opens the row's editable name field. Mirrors `pendingIconReveal`.
    @Published var pendingRename: UUID?

    /// Transient (not persisted) one-shot signal: what the next project window
    /// to appear should select. Written only by `NewItemFallback` — the
    /// app-level half of New Project / New Folder, which runs when no project
    /// window is frontmost and so has nowhere to put the selection yet.
    /// `ContentView` consumes it via `consumePendingSelection`. Sibling of
    /// `pendingRename`, and set alongside it: the pair is "select this, then
    /// open its name for editing".
    @Published var pendingSelection: SidebarSelection?

    /// Bookmark leases held while a project is `.ready`. Released on
    /// transition to `.cantFind` or when the project is removed.
    /// Co-terminous with the watcher in `watchers`.
    private var leases: [UUID: ProjectBookmarkLease] = [:]
    /// Folder watchers, one per `.ready` project. Caps at ~50 to stay
    /// well under filecoordinationd's practical ceiling.
    private var watchers: [UUID: ProjectFolderWatcher] = [:]
    static let maxConcurrentWatchers: Int = 50
    /// The cap in force. A test lowers it to exercise the 51st project without
    /// making fifty folders.
    var watcherCap: Int = ProjectIndex.maxConcurrentWatchers

    /// What mints a security-scoped bookmark. A test swaps it for one that
    /// refuses, which no folder in the test host's container ever does (R50).
    var makeBookmark: (URL) throws -> Data = { try $0.bookmarkData(options: .withSecurityScope) }

    /// Projects whose folder was not at its path when `syncWatchers` last
    /// looked.
    private var unreachable: Set<UUID> = []

    /// Told of a project whose folder has come back since `syncWatchers` last
    /// looked (a drive remounted, a cloud folder restored, a Locate…), after
    /// its lease is taken, so whatever was read while it was away is read
    /// again. Set once, by `PipelineRunner.setProjectIndex`.
    var onFolderReturned: ((Project) -> Void)?

    /// Each project's macOS Finder tags, in the order Finder stored them
    /// (`docs/design-finder-tags.md`). Read only under a lease already open, so
    /// a project is absent when it has no tags, holds no lease (past the
    /// watcher cap, unmounted, before its access opens), or has not been read
    /// yet. Published only when it changes: every window's outline reloads on
    /// a publish. Not read while `BristlenoseFinderTags` is off (it keeps
    /// whatever was read last, which nothing draws).
    @Published private(set) var finderTags: [UUID: [FinderTag]] = [:]
    /// Whether to read tags at all. A test sets it, so no test writes the
    /// real container's defaults.
    var finderTagsEnabled: () -> Bool = { BristlenoseFlags.finderTags }
    /// What reads one folder's tags. A test swaps it to hold a read open.
    var readFinderTagsAt: @Sendable (String) -> Result<[FinderTag], FinderTagReader.ReadError> = {
        FinderTagReader.tags(atPath: $0)
    }
    /// How long a read waits for the slowest folder (`FinderTagReadPool`).
    var finderTagReadTimeout: TimeInterval = 2
    /// The read last scheduled, for a test to await.
    private(set) var finderTagRead: Task<Void, Never>?
    private var finderTagReadQueued = false
    /// One read at a time. A read asked for while one runs sets
    /// `finderTagRereadWanted`, and one more read follows it.
    private var finderTagReading = false
    private var finderTagRereadWanted = false

    private let fileURL: URL

    /// Create a project index backed by `projects.json` in Application Support.
    /// Pass a custom `fileURL` for testing (temp directory) to avoid touching
    /// the user's real project list.
    init(fileURL: URL? = nil, watcherCap: Int = ProjectIndex.maxConcurrentWatchers) {
        self.watcherCap = watcherCap
        if let fileURL {
            self.fileURL = fileURL
        } else {
            // A branch's Debug build keeps its own sidebar (SidebarScope), so it never
            // sees, opens or upgrades the studies main and the releases read.
            let appSupport = SidebarScope.current.supportDirectory()

            // Create the directory if it doesn't exist.
            try? FileManager.default.createDirectory(
                at: appSupport, withIntermediateDirectories: true
            )

            self.fileURL = appSupport.appendingPathComponent("projects.json")
        }
        load()
        // The app's own index, before any window or watcher: a Work on a Copy copy a quit
        // or crash interrupted leaves no folder and no row (COPY × quit, CXL × quit). Not
        // for an index a test made.
        if fileURL == nil, let journal = ProjectCopyJournal.read() {
            // Under the sandbox a folder the save panel chose, or one beside the original,
            // is out of reach after a relaunch; the row's bookmark is the way back in
            // (walk, 14 Dec: without it the half-made copy stayed and the journal went).
            let scoped = projects.first(where: { $0.id == journal.rowID })?.bookmarkData
                .flatMap { data -> URL? in
                    var stale = false
                    return try? URL(resolvingBookmarkData: data, options: .withSecurityScope,
                                    relativeTo: nil, bookmarkDataIsStale: &stale)
                }
            let accessing = scoped?.startAccessingSecurityScopedResource() ?? false
            if let row = ProjectCopyJournal.recover() {
                if projects.contains(where: { $0.id == row }) {
                    projects.removeAll { $0.id == row }
                    save()
                }
            } else if projects.first(where: { $0.id == journal.rowID })?.bookmarkData == nil {
                // No row to come back through: nothing a later launch could reach either.
                // (A bookmark that didn't resolve is kept: its disk may be away.)
                ProjectCopyJournal.clear()
            } else {
                // Kept for the next launch; until then nothing may start on the half-made copy.
                ProjectCopy.markBeingMade([URL(fileURLWithPath: journal.staging, isDirectory: true)], true)
            }
            if accessing { scoped?.stopAccessingSecurityScopedResource() }
        }
        syncWatchers()
        observeActivation()
    }

    /// Rescan every live watcher when the app comes forward.
    ///
    /// `ProjectFolderWatcher` is an `NSFilePresenter`, which is push-only: it
    /// hears about changes made *through* `NSFileCoordinator`. A move from
    /// Terminal, an rsync, a sync client writing in place, or anything at all
    /// that happens while Bristlenose is not running leaves no callback behind,
    /// and the only other rescan we had fired on a run reaching its terminus —
    /// so a folder that drifted while the app was closed stayed misreported
    /// until the next analysis, which is the one thing the drift was supposed to
    /// prompt.
    ///
    /// Activation is the cheap, correct moment: a researcher who adds files in
    /// Finder switches back to Bristlenose to act on them, so the poll lands
    /// exactly when the answer is about to be read and never while they are
    /// still copying. A scan is a `contentsOfDirectory` plus one SQLite read,
    /// debounced and off the main queue, and `shouldPublish` drops it when
    /// nothing moved — so the common case (nothing changed) costs nothing
    /// downstream.
    private func observeActivation() {
        activationObserver = NotificationCenter.default.addObserver(
            forName: NSApplication.didBecomeActiveNotification,
            object: nil, queue: .main
        ) { [weak self] _ in
            Task { @MainActor in
                self?.didBecomeActive()
            }
        }
    }

    /// What activation does; its own method so a test can drive it without
    /// posting the app-wide notification to every other suite's observers.
    func didBecomeActive() {
        // Deliberately NOT `refreshAvailability()`. It ran here for one
        // commit (4ecf1437, 12 Oct 2026): per project it resolves a
        // security-scoped bookmark on the main actor with mounting and
        // UI allowed (a beachball or an auth dialog on a sleeping NAS
        // per ⌘-Tab), leaks one sandbox extension per project per call
        // (`resolveBookmark` starts a scope it never stops), and
        // republishes the whole sidebar. A Finder rename while the app
        // runs is followed by the watcher's `presentedItemDidMove`;
        // launch and volume mount still heal the rest.
        for watcher in watchers.values { watcher.refresh() }
        syncIfAFolderReturned()
        // Tags set in Finder while we were away: Finder posts nothing
        // we can hear, and coming back is when they are looked at.
        scheduleFinderTagRead()
    }

    /// Activation's look at the folders that were away: one existence check
    /// each, off the main actor, and `syncWatchers` only if one is back. A
    /// folder can come back with no event of ours: a cloud folder restored, a
    /// Finder Put Back. Not `refreshAvailability()` (above), and not a bare
    /// `syncWatchers()`, which would check every project on the main actor at
    /// every ⌘-Tab.
    func syncIfAFolderReturned() {
        let paths = projects.filter { unreachable.contains($0.id) }.map(\.path)
        guard !paths.isEmpty else { return }
        Task { [weak self] in
            let back = await Task.detached {
                paths.contains { FileManager.default.fileExists(atPath: $0) }
            }.value
            if back { self?.syncWatchers() }
        }
    }

    /// Token for the activation observer, released in `deinit`.
    ///
    /// Block-based `addObserver(forName:…)` registrations are **not** dropped
    /// when the observer deallocates — the centre keeps the block alive until
    /// the token is removed. The app-lifetime index would never notice, but the
    /// tests build a fresh `ProjectIndex(fileURL:)` per case, so a discarded
    /// token would accumulate a dead block per test.
    private var activationObserver: (any NSObjectProtocol)?

    deinit {
        if let activationObserver {
            NotificationCenter.default.removeObserver(activationObserver)
        }
    }

    // MARK: - CRUD

    /// Create a new project with the given name and path.
    /// The name is de-duplicated if it already exists (appends " 2", " 3", etc.).
    /// Returns the new project so the caller can select it.
    @discardableResult
    func addProject(name: String, path: String,
                    intoFolder folderID: UUID? = nil) -> Project {
        let finalName = uniqueName(name, excluding: nil)
        // The path and the bookmark name one spelling from the start (R50), so
        // a later `refreshAvailability` has nothing to respell under a live serve.
        let minted = mint(path)
        let path = minted?.path ?? path
        let location = path.isEmpty ? nil : Self.detectLocation(for: path)
        let bookmark = minted?.data
        let resourceID = Self.captureResourceIdentifier(for: path)
        // New items land at position 0 within their scope (root or folder);
        // push existing same-scope items down by 1. Folder positions are a
        // root-scope concept, so bump them only when inserting at root —
        // intoFolder insertions don't shift them.
        if let folderID {
            for i in projects.indices where projects[i].folderId == folderID {
                projects[i].position += 1
            }
        } else {
            for i in projects.indices where projects[i].folderId == nil {
                projects[i].position += 1
            }
            for i in folders.indices {
                folders[i].position += 1
            }
        }
        // Auto-assign a distinctive identity icon (seeded off the name,
        // collision-avoided against icons already in use). Nil when the
        // Appearance toggle is off — the project then keeps the default ring.
        let assignedIcon = RandomProjectIcon.iconForNewProject(
            name: finalName,
            existing: Set(projects.compactMap(\.icon))
        )
        let project = Project(
            id: UUID(),
            name: finalName,
            path: path,
            icon: assignedIcon,
            location: location,
            bookmarkData: bookmark,
            folderId: folderID,
            position: 0,
            createdAt: Date(),
            lastOpened: nil,
            lastSeenPath: path,
            resourceIdentifier: resourceID,
            schemaVersion: Project.currentSchemaVersion
        )
        projects.insert(project, at: 0)
        save()
        syncWatchers()
        // Flag the just-assigned icon for its one-shot reveal. Only when an icon
        // was actually assigned — an opted-out project (nil) plays nothing.
        if assignedIcon != nil { pendingIconReveal = project.id }
        return project
    }

    /// Add the row for a Work on a Copy copy: right below the original, in the same folder
    /// group (owner, 13 Dec 2026), named as Finder names a duplicate. `path` is the hidden
    /// staging folder while the copy is made; `relocateProject` moves the row to the
    /// finished folder.
    @discardableResult
    func addCopy(of original: Project, id: UUID = UUID(), name: String, path: String) -> Project {
        let minted = mint(path)
        let path = minted?.path ?? path
        let below = original.position + 1
        for i in projects.indices where projects[i].folderId == original.folderId
            && projects[i].position >= below {
            projects[i].position += 1
        }
        if original.folderId == nil {
            for i in folders.indices where folders[i].position >= below { folders[i].position += 1 }
        }
        var project = Project(
            id: id,
            name: uniqueName(name, excluding: nil),
            path: path,
            icon: RandomProjectIcon.iconForNewProject(name: name, existing: Set(projects.compactMap(\.icon))),
            location: path.isEmpty ? nil : Self.detectLocation(for: path),
            bookmarkData: minted?.data,
            folderId: original.folderId,
            position: below,
            createdAt: Date(),
            lastOpened: nil,
            lastSeenPath: path,
            resourceIdentifier: Self.captureResourceIdentifier(for: path),
            schemaVersion: Project.currentSchemaVersion
        )
        project.updatesOnFirstOpen = true
        let at = (projects.firstIndex { $0.id == original.id }).map { $0 + 1 } ?? projects.endIndex
        projects.insert(project, at: at)
        save()
        syncWatchers()
        return project
    }

    /// Clear the one-shot icon-reveal trigger after the row has played it.
    func consumeIconReveal(_ id: UUID) {
        if pendingIconReveal == id { pendingIconReveal = nil }
    }

    /// Clear the one-shot rename trigger after the row has entered inline edit.
    func consumeRename(_ id: UUID) {
        if pendingRename == id { pendingRename = nil }
    }

    /// Take the staged selection, if there is one, clearing it. Returning the
    /// value rather than exposing "read then clear" at the call site keeps this
    /// one-shot even if a second window appears in the same run loop.
    func consumePendingSelection() -> SidebarSelection? {
        defer { pendingSelection = nil }
        return pendingSelection
    }

    /// Remove a project by ID.
    func removeProject(id: UUID) {
        releaseLeaseAndWatcher(for: id)
        projects.removeAll { $0.id == id }
        save()
    }

    /// Re-insert a previously-removed project, preserving its prior folder
    /// membership and position. Other items in the same scope shift to make
    /// room. Used by `UndoableRemovalStore` for Undo of "Remove from Sidebar".
    /// No-op if a project with the same ID already exists (idempotent against
    /// double-undo / race with manifest scans), and no-op if another row now
    /// holds the same folder: the researcher dropped it back before pressing
    /// ⌘Z, and one folder is one row (N161), since each row starts its own
    /// report server on the one database.
    ///
    /// A folder that was deleted in the meantime is not restored into: the row
    /// goes to the root at the end, where a folder's own delete sends its
    /// members. It was put back with a `folderId` nothing drew, so it was in
    /// `projects.json` and on no row of the sidebar for good (N142).
    func restoreProject(_ project: Project, folderId: UUID?, position: Int) {
        guard !projects.contains(where: { $0.id == project.id }) else { return }
        // A study on a network share is matched by its path alone: reading the
        // identity of a folder on a sleeping share blocks the main actor until
        // it wakes (`findSameFolder` leaves other rows on a share out for that
        // reason, and so does this for the removed one).
        if !project.path.isEmpty,
           findByPath(project.path) != nil
            || (project.location?.type != .network
                && findSameFolder(URL(fileURLWithPath: project.path)) != nil) {
            return
        }
        var restored = project
        var folderId = folderId
        var position = position
        if let missing = folderId, !folders.contains(where: { $0.id == missing }) {
            folderId = nil
            let rootPositions = projects.filter { $0.folderId == nil }.map(\.position)
                + folders.map(\.position)
            position = (rootPositions.max() ?? -1) + 1
        }
        restored.folderId = folderId
        restored.position = position
        // Shift items in the same scope at or after `position` down by 1.
        if folderId == nil {
            for i in projects.indices where projects[i].folderId == nil
                && projects[i].position >= position {
                projects[i].position += 1
            }
            for i in folders.indices where folders[i].position >= position {
                folders[i].position += 1
            }
        } else {
            for i in projects.indices where projects[i].folderId == folderId
                && projects[i].position >= position {
                projects[i].position += 1
            }
        }
        projects.append(restored)
        save()
        syncWatchers()
    }

    /// Rename a project by ID.
    /// The name is de-duplicated if it clashes with another project.
    /// Posts `.bristlenoseProjectRenamed` when the name changed, so the fleet
    /// tells the project's serve and the report follows
    /// (docs/design-project-name.md §3). The de-duplicated name ("Pilot 2") is
    /// the one that travels: the report says what the sidebar says.
    func renameProject(id: UUID, newName: String) {
        guard let index = projects.firstIndex(where: { $0.id == id }) else { return }
        let before = projects[index].name
        projects[index].name = uniqueName(newName, excluding: id)
        save()
        if projects[index].name != before {
            NotificationCenter.default.post(
                name: .bristlenoseProjectRenamed, object: nil, userInfo: ["id": id])
        }
    }

    /// Set the SF Symbol icon for a project.
    /// Pass nil to reset to the default icon.
    func setIcon(id: UUID, icon: String?) {
        guard let index = projects.firstIndex(where: { $0.id == id }) else { return }
        projects[index].icon = icon
        save()
    }

    /// Turn Agent Access on or off for a project (the §3.6a verb-swap menu
    /// item's model half). A permission, not a connection — succeeds with no
    /// agent installed. Posts `.bristlenoseAgentAccessChanged` so
    /// `ServeManager` can write or delete the MCP handshake for the fronted
    /// project without this store knowing about serve lifecycles.
    /// Returns whether the change was applied **and reached the disk**. `false`
    /// means the project is gone, the value was already there, or the write did
    /// not land. In that last case the flag is put back to what the file says
    /// (a study that was shared stays shown as shared, and the handshake is not
    /// told it went off), and `.bristlenoseAgentAccessNotSaved` is posted. The
    /// app shows no alert for it (the sidebar already reads the restored flag, and
    /// the cause is in the log); the post is the seam a quieter signal would hook.
    /// The caller never has to guess what is on disk.
    @discardableResult
    func setAgentAccess(id: UUID, enabled: Bool) -> Bool {
        guard let index = projects.firstIndex(where: { $0.id == id }),
              projects[index].agentAccess != enabled else { return false }
        // `AgentAccessPolicy.canShare` is deliberately NOT consulted here.
        // Its inputs include `unanalysed[id]?.sessionCount`, which is nil
        // until the folder watcher's async scan lands — so a guard in this
        // mutator would make the same call succeed or fail on scan timing,
        // and would refuse a legitimate grant on a project analysed by the
        // CLI (no `lastPipelineRunAt`) in the seconds after launch. Refusing
        // a real grant is worse than the drift it would prevent.
        //
        // The rule stays where the sidebar already applies it: on the
        // CONTROL. The context menu and its menu-bar twin hide/dim the
        // command; the Settings register disables the checkbox and says why
        // in its tooltip. One rule, consulted before offering, three times.
        projects[index].agentAccess = enabled
        // Read back. `save()` cannot report failure to us — see its own note —
        // and a revoke that did not persist re-exposes the study on the next
        // launch while the researcher holds a receipt saying otherwise. The
        // house rule from `CredentialStore.set()`: returning cleanly is not
        // evidence anything was stored.
        guard agentAccessReachedDisk(id: id, enabled: enabled) else {
            // Memory goes back to what it was (the guard above makes that the
            // value the disk still holds), so the sidebar, the Settings list
            // and the file say one thing. Not retried: a full
            // disk or a refused write does not mend in the next millisecond,
            // and the same click works once it does.
            projects[index].agentAccess = !enabled
            log.error("agent access write did not persist for \(id, privacy: .public)")
            NotificationCenter.default.post(
                name: .bristlenoseAgentAccessNotSaved, object: nil,
                userInfo: ["id": id, "enabled": enabled])
            return false
        }
        // Carries WHICH project and which way: `ServeFleet` designates the
        // exposed study from this, and exposure follows the deliberate act of
        // turning access on — never an incidental one like fronting a window.
        NotificationCenter.default.post(
            name: .bristlenoseAgentAccessChanged, object: nil,
            userInfo: ["id": id, "enabled": enabled])
        return true
    }

    /// `save()`, then a read-back of the one field that matters most.
    ///
    /// Deliberately narrow: this is not a general integrity check, it is the
    /// answer to "did the permission I just changed actually reach the disk".
    /// It decodes with the app's own date strategy (the file's dates are
    /// ISO-8601 strings, which a plain `JSONDecoder` cannot read, so until
    /// 25 Oct 2026 this threw on every call) and compares the flag itself, not
    /// how many projects there are: a failed atomic write leaves the old file,
    /// which has the same count.
    private func agentAccessReachedDisk(id: UUID, enabled: Bool) -> Bool {
        guard save(),
              let data = try? Data(contentsOf: fileURL),
              let decoded = try? JSONDecoder.iso8601Fractional.decode(ProjectsFile.self, from: data),
              let onDisk = decoded.projects.first(where: { $0.id == id })
        else { return false }
        return onDisk.agentAccess == enabled
    }

    /// Whether the project at `path` has agent access on. Path-standardised
    /// (same rule as `MCPTokenStore.accountKey` / `AgentActivity.samePath`)
    /// because `ServeManager.currentProjectPath` holds the spawn-time spelling
    /// while bookmark healing can respell `project.path`.
    /// The answer a copy made by Work on a Copy keeps until its first open: true once, then
    /// cleared, so the copy's first start or run updates it and nothing later inherits it.
    func takeUpdatesOnFirstOpen(forPath path: String) -> Bool {
        let key = ProjectCopy.pathKey(path)
        guard let i = projects.firstIndex(where: {
            $0.updatesOnFirstOpen && ProjectCopy.pathKey($0.path) == key
        }) else { return false }
        projects[i].updatesOnFirstOpen = false
        save()
        return true
    }

    func agentAccess(forPath path: String) -> Bool {
        projects.first { AgentActivity.samePath($0.path, path) }?.agentAccess ?? false
    }

    /// Stamp the current date as last-opened.
    /// Remember the lens a project was left on, for the next window that opens
    /// it. Writes only on a real change — the lens is reported on every route
    /// change, and `projects.json` is not worth rewriting to store what it
    /// already says.
    func setLastLens(id: UUID, lens: String) {
        guard let index = projects.firstIndex(where: { $0.id == id }),
              projects[index].lastLens != lens else { return }
        projects[index].lastLens = lens
        save()
    }

    /// Remember where in the lens. Same write-only-on-change rule as
    /// `setLastLens`: the anchor is reported on every scroll-settle, and
    /// `projects.json` is not worth rewriting to store what it already says.
    func setLastAnchor(id: UUID, anchor: String?) {
        guard let index = projects.firstIndex(where: { $0.id == id }),
              projects[index].lastAnchor != anchor else { return }
        projects[index].lastAnchor = anchor
        save()
    }

    func updateLastOpened(id: UUID) {
        guard let index = projects.firstIndex(where: { $0.id == id }) else { return }
        projects[index].lastOpened = Date()
        save()
        // Opening a project is the use that earns it a lease. Past the cap,
        // the least recently opened project's watcher gives way.
        ensureLease(for: id)
    }

    /// Stamp the moment a pipeline run finished, whatever its outcome, and
    /// forget where in the lens the project was left (`lastAnchor`; the lens
    /// itself is kept).
    ///
    /// The anchor goes because a run can renumber sessions, re-cluster quotes
    /// and rewrite cards, so the element it names is yesterday's — and a
    /// renumbered `s3` would restore *successfully* to someone else's
    /// transcript (decision #182, 9 Nov 2026; the in-memory copy is cleared by
    /// `BridgeHandler.clearSessionsRouteMemory`). Here because this is called for
    /// every project whose run finished, selected or not, with any outcome: a
    /// failed run can still have re-ingested sessions. The restore cannot undo
    /// it — `lensRestoredFor` gates the restore to the first ready per project,
    /// and a completion reload replays only the lens.
    ///
    /// **The timestamp is write-only AND no longer read by anything (21 Aug 2026).**
    /// It used to gate the F14 drift suppression in `handleWatcherUpdate`, which
    /// is why an earlier version of this comment said "do not delete it as
    /// unused". That gate now measures the baseline directly from the analysis
    /// DB's `sessionCount` instead — this timestamp was a proxy for it with a
    /// single write site (below), so any project analysed outside the app read
    /// as never-analysed and lost its drift delta. See the gate for the full
    /// failure it caused.
    ///
    /// Retained, not resurrected by accident: the deferred Appearance
    /// preference that restores the always-on status line needs a last-run date
    /// to render, and re-deriving one later is harder than keeping the stamp. If
    /// that preference is abandoned, this and its write site go together.
    /// It is *not* rendered anywhere today: the sidebar's bare-date subtitle was
    /// retired on 29 Jul 2026 (Schema E — a clean row shows no status line at
    /// all; see `docs/design-desktop-project-status.md` §"Schema E").
    ///
    /// Two future homes are noted and neither is built: an Appearance pref
    /// restoring the always-on status line, and a metadata block on the project
    /// dashboard lens.
    func recordPipelineRun(id: UUID, at date: Date = Date()) {
        guard let index = projects.firstIndex(where: { $0.id == id }) else { return }
        projects[index].lastPipelineRunAt = date
        projects[index].lastAnchor = nil
        save()
    }

    // MARK: - Lookup

    /// Find an existing project by its filesystem path.
    /// Used to prevent duplicates when the same folder is dropped again.
    func findByPath(_ path: String) -> Project? {
        projects.first { $0.path == path }
    }

    /// The project already holding this folder under another spelling: a
    /// symlink, `/Volumes/Macintosh HD/…`, a case change. The same folder is a
    /// re-drop, not a copy, and must never be re-minted (second review).
    func findSameFolder(_ folder: URL) -> Project? {
        guard let mine = Self.fileIdentity(folder) else { return nil }
        return projects.first { project in
            // This runs on the main actor for every drop, and a metadata read
            // on a sleeping network share blocks until it wakes. Such a row is
            // only ever matched by its path string (Fable review, 15 Oct 2026).
            guard project.location?.type != .network else { return false }
            return Self.fileIdentity(URL(fileURLWithPath: project.path))?.isEqual(mine) == true
        }
    }

    /// The file system's identity for a folder (`fileResourceIdentifier`): equal
    /// for every spelling of one folder, different for a copy.
    /// Links are resolved first: a symlink's own identity is the link's, not
    /// its folder's (measured, 15 Oct 2026).
    private static func fileIdentity(_ url: URL) -> NSObject? {
        (try? url.resolvingSymlinksInPath().resourceValues(forKeys: [.fileResourceIdentifierKey]))?
            .fileResourceIdentifier as? NSObject
    }

    /// One folder, however spelled: a path, or a symlink to it, or another
    /// mount point's spelling (Fable review, 15 Oct 2026). Two rows on one
    /// folder are not a copy of each other.
    enum FolderSameness: Equatable { case same, different, unknown }

    /// `.unknown` when either folder's identity cannot be read (no grant, a
    /// dead bookmark): a re-mint must never act on that, or one folder can be
    /// re-minted as a copy of itself (Fable review, 15 Oct 2026).
    static func folderSameness(
        _ a: URL, _ b: URL, identity: (URL) -> NSObject?
    ) -> FolderSameness {
        if a.standardizedFileURL.path == b.standardizedFileURL.path { return .same }
        guard let ia = identity(a), let ib = identity(b) else { return .unknown }
        return ia.isEqual(ib) ? .same : .different
    }

    /// Every project as the drop decision sees it (`StudyDropMatch`).
    func studyCandidates() -> [StudyDropMatch.Candidate] {
        projects.map {
            .init(id: $0.id, studyID: $0.studyID, path: $0.path,
                  onNetwork: $0.location?.type == .network)
        }
    }

    /// Another sidebar row already holding this folder, however spelled.
    /// Locate must not point a row at it: the row would serve that study's
    /// database, and an agent with access to the row would read it (Fable
    /// review, 15 Oct 2026). Matters most for a row from before the marker,
    /// which has no id to disagree with.
    func otherProject(holding folder: URL, excluding id: UUID) -> Project? {
        let mine = projects.first { $0.id == id }?.studyID
        let holder: Project?
        if let byPath = findByPath(folder.path), byPath.id != id {
            holder = byPath
        } else if let same = findSameFolder(folder), same.id != id {
            holder = same
        } else {
            holder = nil
        }
        // A duplicate row of this same study is not another study.
        if let holder, let mine, holder.studyID == mine { return nil }
        return holder
    }

    /// Read the study id the project's folder carries and remember it. When
    /// another project's live folder carries the same id, one of them is a
    /// copy made before the sidebar could tell, and the copy is the row that
    /// joined the sidebar LATER — whichever of the two is touched first. It
    /// gets its own id now (§9). Returns the id this project ends with, or nil
    /// when its folder carries none or cannot be read.
    ///
    /// "Later" and not "touched second": after an upgrade the original's row
    /// may never have read its marker, so a copy dropped since is captured
    /// first; re-minting the second one touched would swap their identities,
    /// and an agent configured against the original would follow the copy.
    @discardableResult
    func captureStudyID(id: UUID, folder: URL) -> String? {
        // A copy still being made has the original's marker until it is finished; a
        // re-mint now would write into it mid-copy (review, 14 Dec).
        guard !ProjectCopy.isBeingMade(folder.path) else { return nil }
        guard let index = projects.firstIndex(where: { $0.id == id }),
              var studyID = StudyMarker.read(folder: folder) else { return nil }
        if let other = projects.firstIndex(where: {
            $0.id != id && $0.studyID == studyID
                && FileManager.default.fileExists(atPath: $0.path)
                && Self.folderSameness(URL(fileURLWithPath: $0.path), folder,
                                       identity: Self.fileIdentity) == .different
        }) {
            // Ties (projects.json keeps whole seconds) break on id, so the
            // choice is the same whichever row is touched first.
            let otherIsLater = (projects[other].createdAt, projects[other].id.uuidString)
                > (projects[index].createdAt, projects[index].id.uuidString)
            if otherIsLater {
                let copyFolder = leaseURL(projectID: projects[other].id)
                    ?? URL(fileURLWithPath: projects[other].path)
                if let fresh = try? StudyMarker.remint(folder: copyFolder, copiedFrom: studyID) {
                    projects[other].studyID = fresh
                    projects[other].copiedFrom = studyID
                }
            } else if let fresh = try? StudyMarker.remint(folder: folder, copiedFrom: studyID) {
                studyID = fresh
            }
        }
        projects[index].studyID = studyID
        projects[index].copiedFrom = StudyMarker.copiedFrom(folder: folder)
        save()
        return studyID
    }

    // MARK: - Folder CRUD

    /// Create a new folder. Name is de-duplicated against other folder names.
    @discardableResult
    func addFolder(name: String) -> Folder {
        let finalName = uniqueFolderName(name, excluding: nil)
        // New folders get position 0; push existing root items down.
        for i in projects.indices where projects[i].folderId == nil {
            projects[i].position += 1
        }
        for i in folders.indices {
            folders[i].position += 1
        }
        let folder = Folder(id: UUID(), name: finalName, position: 0, createdAt: Date())
        folders.insert(folder, at: 0)
        save()
        return folder
    }

    /// What `removeFolder` took out, enough for `restoreFolder` to put it back: the
    /// folder itself, its studies in their in-folder order, and where it stood among
    /// the root rows.
    struct RemovedFolder: Equatable {
        let folder: Folder
        let memberIds: [UUID]
        let rootIndex: Int
    }

    /// Remove a folder. Projects inside move to root level (folderId = nil), at the
    /// folder's own place and in their in-folder order, and the root is renumbered
    /// contiguously, as `apply(_:)` does for a drop (R54). They used to keep their
    /// in-folder positions, which collided with the root's, so they scattered among
    /// the root rows (the root sort has no tiebreak).
    ///
    /// Returns what it removed, for `UndoableRemovalStore`'s undo; nil when there is
    /// no such folder.
    @discardableResult
    func removeFolder(id: UUID) -> RemovedFolder? {
        guard let folder = folders.first(where: { $0.id == id }) else { return nil }
        // Snapshot before re-parenting: once `folderId` is nil the members already
        // sit at root with colliding positions.
        let rootBefore = sidebarItems.map(\.id)
        let members = projectsInFolder(id).map(\.id)
        let rootAfter = rootBefore.contains(id)
            ? rootBefore.flatMap { $0 == id ? members : [$0] }
            : rootBefore + members
        for i in projects.indices where projects[i].folderId == id {
            projects[i].folderId = nil
        }
        folders.removeAll { $0.id == id }
        renumber(rootAfter)
        save()
        return RemovedFolder(folder: folder, memberIds: members,
                             rootIndex: rootBefore.firstIndex(of: id) ?? rootBefore.count)
    }

    /// Put a removed folder back where it stood, with the studies it held, in their
    /// old order (undo of Delete Folder). A study that is gone, or that the researcher
    /// has since put into another folder, stays where it is; only studies now at the
    /// root come back in. The folder's name is made unique again if a new folder took
    /// it meanwhile. No-op if a folder with this id already exists (a second undo).
    func restoreFolder(_ removed: RemovedFolder) {
        guard !folders.contains(where: { $0.id == removed.folder.id }) else { return }
        let returning = removed.memberIds.filter { id in
            projects.contains { $0.id == id && $0.folderId == nil }
        }
        var order = sidebarItems.map(\.id).filter { !returning.contains($0) }
        order.insert(removed.folder.id, at: min(removed.rootIndex, order.count))
        var folder = removed.folder
        folder.name = uniqueFolderName(folder.name, excluding: nil)
        folders.append(folder)
        for (position, id) in returning.enumerated() {
            if let i = projects.firstIndex(where: { $0.id == id }) {
                projects[i].folderId = folder.id
                projects[i].position = position
            }
        }
        renumber(order)
        save()
    }

    /// Rename a folder. De-duplicated against other folder names.
    func renameFolder(id: UUID, newName: String) {
        guard let index = folders.firstIndex(where: { $0.id == id }) else { return }
        folders[index].name = uniqueFolderName(newName, excluding: id)
        save()
    }

    /// Apply or take off one Finder-tag colour on a sidebar folder (step 3). A
    /// colour applied goes last, as Finder adds a tag; applying one already
    /// there, or taking off one that isn't, changes nothing and saves nothing.
    /// `recording: false` is undo and redo themselves, which the history
    /// moves between its own lists.
    func setFolderColour(_ colour: Int, on: Bool, folderID id: UUID, recording: Bool = true) {
        guard (1...7).contains(colour), let index = folders.firstIndex(where: { $0.id == id }) else { return }
        var colours = folders[index].colours
        guard colours.contains(colour) != on else { return }
        if on { colours.append(colour) } else { colours.removeAll { $0 == colour } }
        folders[index].colours = colours
        save()
        if recording { onFolderColourChange?(id, colour, on) }
    }

    /// Set folder collapsed state (persisted to projects.json).
    func setFolderCollapsed(id: UUID, collapsed: Bool) {
        guard let index = folders.firstIndex(where: { $0.id == id }) else { return }
        folders[index].collapsed = collapsed
        save()
    }

    /// Move a project into a folder (or to root if folderId is nil) — the **Move To**
    /// context menu, which names a destination but no slot, so the project appends to
    /// the end of it.
    ///
    /// Routed through `apply(_:)` so the menu path renumbers `position` exactly like a
    /// drag does. It used to set `folderId` alone, which left the project carrying its
    /// old scope's index into its new one — an arbitrary collision, and the reason rows
    /// could swap places between renders.
    func moveProject(projectId: UUID, toFolder folderId: UUID?) {
        guard projects.contains(where: { $0.id == projectId }) else { return }
        apply(DropPlan(items: [.project(projectId)], toFolder: folderId,
                       atIndex: DropRouting.append))
    }

    // MARK: - Sidebar ordering

    /// Root-level items (projects without a folder + folders), sorted by position.
    var sidebarItems: [SidebarItem] {
        let rootProjects = projects.filter { $0.folderId == nil }.map { SidebarItem.project($0) }
        let allFolders = folders.map { SidebarItem.folder($0) }
        return (rootProjects + allFolders).sorted { $0.position < $1.position }
    }

    /// Projects belonging to a specific folder, sorted by position.
    func projectsInFolder(_ folderId: UUID) -> [Project] {
        projects.filter { $0.folderId == folderId }.sorted { $0.position < $1.position }
    }

    /// Apply a sidebar drag-and-drop — the single entry point for the AppKit outline's
    /// unified insertion model (`DropRouting`). Moves `plan.items` into
    /// `plan.toFolder` (`nil` = root) at `plan.atIndex`.
    ///
    /// **Root ordering is interleaved**: a folder is just another row in the root
    /// sequence, so folders and root projects share one `position` space (what
    /// `sidebarItems` already sorts). Folders themselves are root-only — one level.
    ///
    /// Every affected scope is renumbered contiguously from 0, both the destination and
    /// any scope the items left. That's load-bearing, not tidiness: `moveProject` set
    /// `folderId` and left `position` untouched, so a project dragged out of a folder
    /// carried its in-folder index into the root scope, where it collided with an
    /// unrelated row — and `sidebarItems`' sort has no tiebreak, so tied rows could
    /// swap places between renders.
    func apply(_ plan: DropPlan) {
        guard !plan.items.isEmpty else { return }
        let movedIDs = plan.items.map(\.id)
        let movedSet = Set(movedIDs)

        // Snapshot scopes BEFORE re-parenting — `plan.atIndex` is expressed in the
        // destination's pre-move coordinates (the insertion line the user saw).
        let destinationBefore: [UUID] = plan.toFolder
            .map { projectsInFolder($0).map(\.id) } ?? sidebarItems.map(\.id)
        let rootBefore: [UUID] = sidebarItems.map(\.id)

        // Scopes losing an item, which therefore need renumbering too. Only projects
        // can change scope (a folder always lives at root).
        var sourceFolders = Set<UUID>()
        var sourceIncludesRoot = false
        for item in plan.items {
            switch item {
            case .folder:
                sourceIncludesRoot = true
            case .project(let id):
                guard let project = projects.first(where: { $0.id == id }) else { continue }
                if let parent = project.folderId {
                    sourceFolders.insert(parent)
                } else {
                    sourceIncludesRoot = true
                }
            }
        }
        var sourcesBefore: [UUID: [UUID]] = [:]
        for folder in sourceFolders { sourcesBefore[folder] = projectsInFolder(folder).map(\.id) }

        let destinationAfter = DropRouting.reordered(
            scope: destinationBefore, inserting: movedIDs, at: plan.atIndex)

        // Re-parent the moved projects (folders are root-only, so nothing to do).
        for item in plan.items {
            guard case .project(let id) = item,
                  let idx = projects.firstIndex(where: { $0.id == id }) else { continue }
            projects[idx].folderId = plan.toFolder
        }

        renumber(destinationAfter)
        for (folder, before) in sourcesBefore where folder != plan.toFolder {
            renumber(before.filter { !movedSet.contains($0) })
        }
        // Root only needs a separate pass when it's a source but not the destination —
        // otherwise `destinationAfter` already covered it.
        if sourceIncludesRoot, plan.toFolder != nil {
            renumber(rootBefore.filter { !movedSet.contains($0) })
        }
        save()
    }

    /// Assign `position = 0..<n` across one scope's ordered ids. Projects and folders
    /// share the root scope's numbering (the interleaved order), so this looks in both.
    private func renumber(_ order: [UUID]) {
        for (position, id) in order.enumerated() {
            if let idx = projects.firstIndex(where: { $0.id == id }) {
                projects[idx].position = position
            } else if let idx = folders.firstIndex(where: { $0.id == id }) {
                folders[idx].position = position
            }
        }
    }

    /// Reorder root-level sidebar items. Called from `.onMove` in the sidebar List.
    func moveSidebarItems(from source: IndexSet, to destination: Int) {
        var items = sidebarItems
        items.move(fromOffsets: source, toOffset: destination)
        // Reassign positions based on new order.
        for (newPosition, item) in items.enumerated() {
            switch item {
            case .project(let p):
                if let idx = projects.firstIndex(where: { $0.id == p.id }) {
                    projects[idx].position = newPosition
                }
            case .folder(let f):
                if let idx = folders.firstIndex(where: { $0.id == f.id }) {
                    folders[idx].position = newPosition
                }
            }
        }
        save()
    }

    /// Reorder projects within a folder. Called from `.onMove` on folder contents.
    func moveProjectsInFolder(_ folderId: UUID, from source: IndexSet, to destination: Int) {
        var items = projectsInFolder(folderId)
        items.move(fromOffsets: source, toOffset: destination)
        for (newPosition, project) in items.enumerated() {
            if let idx = projects.firstIndex(where: { $0.id == project.id }) {
                projects[idx].position = newPosition
            }
        }
        save()
    }

    // MARK: - Name uniqueness

    /// Return a unique project name by appending " 2", " 3", etc. if needed.
    /// `excluding` is the ID of the project being renamed (so it doesn't clash
    /// with its own current name).
    private func uniqueName(_ name: String, excluding: UUID?) -> String {
        let existing = Set(
            projects
                .filter { $0.id != excluding }
                .map { $0.name }
        )
        if !existing.contains(name) { return name }

        var counter = 2
        while existing.contains("\(name) \(counter)") {
            counter += 1
        }
        return "\(name) \(counter)"
    }

    /// Return a unique folder name (separate namespace from project names).
    private func uniqueFolderName(_ name: String, excluding: UUID?) -> String {
        let existing = Set(
            folders
                .filter { $0.id != excluding }
                .map { $0.name }
        )
        if !existing.contains(name) { return name }

        var counter = 2
        while existing.contains("\(name) \(counter)") {
            counter += 1
        }
        return "\(name) \(counter)"
    }

    // MARK: - Location detection

    /// Detect the storage location type from a filesystem path.
    static func detectLocation(for path: String) -> Location {
        let homeDir = UserHome.path

        // Cloud detection — check before local, since cloud paths live under /Users/
        if let label = cloudProviderLabel(for: path) {
            return Location(type: .cloud, displayHint: label)
        }

        // Volume — under /Volumes/
        if path.hasPrefix("/Volumes/") {
            let afterVolumes = path.dropFirst("/Volumes/".count)
            let components = afterVolumes.split(separator: "/", maxSplits: 1)
            let volumeName = String(components.first ?? "")
            let relativePath = components.count > 1 ? String(components[1]) : ""

            let isNetwork = isNetworkFilesystem(path: path)
            if isNetwork {
                return Location(
                    type: .network, volumeName: volumeName,
                    volumeRelativePath: relativePath,
                    displayHint: "Network drive — \(volumeName)"
                )
            }

            return Location(
                type: .volume, volumeName: volumeName,
                volumeRelativePath: relativePath,
                displayHint: "External drive — \(volumeName)"
            )
        }

        // Local — under /Users/ or home dir
        if path.hasPrefix(homeDir) || path.hasPrefix("/Users/") {
            return Location(type: .local, displayHint: "On this Mac")
        }

        return Location(type: .local, displayHint: "On this Mac")
    }

    /// The sync provider's name for a path, or nil if it is not synced.
    ///
    /// **Structural, not an allowlist.** This used to be three hardcoded
    /// prefixes (`/Library/CloudStorage/OneDrive`, `…/Dropbox`,
    /// `/Library/Mobile Documents`), which missed Google Drive and Box — and,
    /// worse, missed **`~/Documents` under Desktop & Documents sync**, so
    /// Bristlenose's own default project location was reported as "On this Mac"
    /// on any Mac with iCloud Drive turned on. The most likely sync root of all
    /// was the one the allowlist could not see.
    ///
    /// `isUbiquitousItemKey` is the OS's own File Provider flag, so it answers
    /// for every provider without naming any of them, and it reads no vendor's
    /// state — we know the protocol, never the client. The path shape is then
    /// consulted *only* to label what the flag already established.
    ///
    /// Naming the provider is the point: when a run stalls for three minutes
    /// materialising a dataless file, the researcher needs to already know this
    /// folder is Dropbox's, or the stall reads as Bristlenose being slow. It is
    /// attribution, never a warning — a project inside the client's tree is the
    /// intended configuration (`docs/design-project-storage.md` §3).
    static func cloudProviderLabel(for path: String) -> String? {
        guard !path.isEmpty else { return nil }

        // Shape first, and the order is load-bearing: it is free, it names the
        // vendor, and — critically — it still works for a path that no longer
        // exists. Projects on an unmounted or deleted cloud folder are exactly
        // the case the sidebar most needs labelled, and a filesystem probe
        // cannot answer for a path that isn't there. (Getting this order wrong
        // made a deleted Dropbox project read "On this Mac"; caught by
        // `ProjectIndexTests.detectLocation_dropboxPath` and friends, which pass
        // synthetic paths for precisely this reason.)
        //
        // `~/Library/CloudStorage/<Provider>-<account>` — the account suffix is
        // the user's, not ours to display. Unknown providers keep their own name
        // rather than being flattened to a generic "Cloud": structural, so Box
        // and Google Drive work without being enumerated.
        if let range = path.range(of: "/Library/CloudStorage/") {
            let container = String(path[range.upperBound...].split(separator: "/").first ?? "")
            let vendor = String(container.split(separator: "-").first ?? "")
            if !vendor.isEmpty { return providerNames[vendor] ?? vendor }
        }
        if path.contains("/Library/Mobile Documents") { return "iCloud Drive" }

        // Then the File Provider flag — the only way to catch a *home* folder
        // that Desktop & Documents sync has taken over. `~/Documents` has no
        // distinguishing shape at all, which is why the old three-prefix
        // allowlist reported Bristlenose's own default project location as "On
        // this Mac" on any Mac with iCloud Drive turned on.
        return isUbiquitous(path: path) ? "iCloud Drive" : nil
    }

    /// Product names, per the house rule that user-facing text uses the product
    /// the researcher recognises. Keys are the on-disk container names.
    private static let providerNames: [String: String] = [
        "GoogleDrive": "Google Drive",
        "ProtonDrive": "Proton Drive",
        "pCloudDrive": "pCloud",
    ]

    /// Whether the path is inside a File Provider (synced) domain.
    ///
    /// Walks up to the nearest folder that actually exists: `detectLocation` is
    /// called for unavailable projects too, and `resourceValues` on a missing
    /// path tells you nothing. A deleted project inside Dropbox is still a
    /// Dropbox project.
    private static func isUbiquitous(path: String) -> Bool {
        var url = URL(fileURLWithPath: path)
        let fileManager = FileManager.default
        while url.path != "/" && !url.path.isEmpty {
            if fileManager.fileExists(atPath: url.path) {
                let values = try? url.resourceValues(forKeys: [.isUbiquitousItemKey])
                return values?.isUbiquitousItem ?? false
            }
            let parent = url.deletingLastPathComponent()
            guard parent.path != url.path else { return false }
            url = parent
        }
        return false
    }

    /// Check if a path is on a network filesystem (SMB, AFP, NFS, WebDAV).
    private static func isNetworkFilesystem(path: String) -> Bool {
        var stat = statfs()
        guard statfs(path, &stat) == 0 else { return false }
        let fstype = withUnsafePointer(to: stat.f_fstypename) { ptr in
            ptr.withMemoryRebound(to: CChar.self, capacity: Int(MFSTYPENAMELEN)) {
                String(cString: $0)
            }
        }
        return ["smbfs", "afpfs", "nfs", "webdav"].contains(fstype)
    }

    // MARK: - Bookmark data

    /// A bookmark and the spelling of the path it was minted at.
    struct MintedBookmark: Equatable {
        let data: Data
        let path: String
    }

    /// Create a security-scoped bookmark for a path.
    /// Returns nil for empty paths or if bookmark creation fails.
    private func createBookmark(for path: String) -> Data? { mint(path)?.data }

    private func mint(_ path: String) -> MintedBookmark? {
        Self.mintBookmark(for: path, make: makeBookmark)
    }

    /// The decision under `createBookmark`, with the maker injected (R50).
    ///
    /// Every caller stores the nil, and a nil bookmark on a folder that exists
    /// reads as `.ready` and then fails every read — "Can't be read" with no
    /// lease to reopen it. The add holds the grant (a drop or a panel), so the
    /// row works for the rest of that session and fails from the next launch.
    ///
    /// A path whose last component is a symlink is the reachable case: it mints
    /// nothing, and the folder it names mints under the same grant (measured in
    /// the sandboxed test host, `BookmarkMintTests`). So a failed mint is tried
    /// once more at the resolved spelling of the path, and the caller stores
    /// the spelling that minted, so the row's path and its bookmark agree.
    nonisolated static func mintBookmark(
        for path: String, make: (URL) throws -> Data
    ) -> MintedBookmark? {
        guard !path.isEmpty else { return nil }
        let url = URL(fileURLWithPath: path)
        let failure: Error
        do { return MintedBookmark(data: try make(url), path: path) } catch { failure = error }
        // Resolves every link in the path, not only the last component, and
        // drops a `/private` prefix the system adds back.
        let resolved = url.resolvingSymlinksInPath().path
        if resolved != path {
            do {
                let data = try make(URL(fileURLWithPath: resolved))
                log.notice("security-scoped bookmark minted at the resolved spelling of the path, after: \(failure.localizedDescription, privacy: .public)")
                return MintedBookmark(data: data, path: resolved)
            } catch {
                log.error("security-scoped bookmark not created for \(path, privacy: .private) or the resolved spelling of the path: \(failure.localizedDescription, privacy: .public); \(error.localizedDescription, privacy: .public)")
                return nil
            }
        }
        // The usual cause is a URL the process holds no sandbox grant for
        // (28 Sep 2026: every site stored this nil in silence until then).
        log.error("security-scoped bookmark not created for \(path, privacy: .private): \(failure.localizedDescription, privacy: .public)")
        return nil
    }

    /// Capture the stable filesystem identity for a path, base64-encoded.
    /// Returns nil if the path doesn't exist or the identifier isn't available
    /// (e.g. on filesystems that don't support `fileResourceIdentifierKey`).
    /// Used by #11 drag-onto-existing dedupe and as a defence-in-depth check
    /// against bookmark/path drift.
    static func captureResourceIdentifier(for path: String) -> String? {
        guard !path.isEmpty,
              FileManager.default.fileExists(atPath: path) else { return nil }
        let url = URL(fileURLWithPath: path)
        guard let values = try? url.resourceValues(forKeys: [.fileResourceIdentifierKey]),
              let identifier = values.fileResourceIdentifier else { return nil }
        // `fileResourceIdentifier` is documented as `(NSCopying & NSSecureCoding & NSObjectProtocol)` —
        // typically NSData on local volumes. Serialise via NSKeyedArchiver so any
        // conforming value type round-trips losslessly.
        guard let data = try? NSKeyedArchiver.archivedData(
            withRootObject: identifier as Any, requiringSecureCoding: true
        ) else { return nil }
        return data.base64EncodedString()
    }

    /// Try to resolve a path from bookmark data.
    /// Returns the resolved path if the target exists, nil otherwise.
    private static func resolveBookmark(_ data: Data) -> String? {
        var isStale = false
        guard let url = try? URL(
            resolvingBookmarkData: data,
            options: .withSecurityScope,
            relativeTo: nil,
            bookmarkDataIsStale: &isStale
        ) else { return nil }

        _ = url.startAccessingSecurityScopedResource()
        let resolvedPath = url.path
        return FileManager.default.fileExists(atPath: resolvedPath) ? resolvedPath : nil
    }

    // MARK: - Availability

    /// Re-check availability for all projects. Called on launch and volume mount/unmount.
    /// Tries bookmark resolution first, then volume-relative path fallback.
    func refreshAvailability() {
        var changed = false
        // Announced only after the index, the save and the watchers are all
        // consistent: `NotificationCenter` delivers synchronously, and the
        // window's handler rescans the project at `projects[i].path` under the
        // project's lease — posting mid-loop made it scan the old path and
        // flip a healthy row to Can't find (review finding 3).
        var moved: [(UUID, String)] = []
        var deferredStudyCaptures: [(UUID, String)] = []
        for i in projects.indices {
            let project = projects[i]
            guard !project.path.isEmpty else { continue }

            // Try bookmark resolution first
            if let bookmark = project.bookmarkData,
               let resolvedPath = Self.resolveBookmark(bookmark) {
                if resolvedPath != project.path {
                    // A bookmark follows its folder into the Trash. That is a
                    // deletion, not a move: leave the path, so the row reads
                    // Can't find with Locate…, rather than serving from the bin.
                    if Self.isInTrash(URL(fileURLWithPath: resolvedPath)) { continue }
                    projects[i].path = resolvedPath
                    projects[i].lastSeenPath = resolvedPath
                    projects[i].location = Self.detectLocation(for: resolvedPath)
                    // The bookmark that just resolved still names this folder:
                    // a failed re-mint must not swap it for nil (R50).
                    projects[i].bookmarkData = createBookmark(for: resolvedPath) ?? bookmark
                    changed = true
                    moved.append((project.id, resolvedPath))
                }
                // Lazy-capture resourceIdentifier on first successful resolution.
                if projects[i].resourceIdentifier == nil,
                   let id = Self.captureResourceIdentifier(for: resolvedPath) {
                    projects[i].resourceIdentifier = id
                    changed = true
                }
                // Unknown, or shared with another row: a copy whose re-mint
                // could not be written is retried here, not left sharing.
                let known = projects[i].studyID
                if known == nil || projects.contains(where: {
                    $0.id != projects[i].id && $0.studyID == known
                }) {
                    deferredStudyCaptures.append((projects[i].id, resolvedPath))
                }
                continue
            }

            // Volume-relative path fallback for external/network drives
            if let location = project.location,
               (location.type == .volume || location.type == .network),
               let relativePath = location.volumeRelativePath, !relativePath.isEmpty {
                if let resolvedPath = Self.resolveVolumeRelativePath(relativePath) {
                    if resolvedPath != project.path {
                        moved.append((project.id, resolvedPath))
                    }
                    projects[i].path = resolvedPath
                    projects[i].lastSeenPath = resolvedPath
                    projects[i].location = Self.detectLocation(for: resolvedPath)
                    projects[i].bookmarkData = createBookmark(for: resolvedPath)
                    if projects[i].resourceIdentifier == nil,
                       let id = Self.captureResourceIdentifier(for: resolvedPath) {
                        projects[i].resourceIdentifier = id
                    }
                    changed = true
                }
            }
        }
        if changed { save() }
        // After the loop: a capture can re-mint a copy's id and save, and the
        // copy test reads every row's id, so all paths must be settled first.
        for (id, path) in deferredStudyCaptures {
            captureStudyID(id: id, folder: URL(fileURLWithPath: path))
        }
        syncWatchers()
        objectWillChange.send()
        for (id, path) in moved { Self.postPathChanged(id: id, path: path) }
    }

    // MARK: - Watcher lifecycle

    /// Paths of the projects whose security-scoped lease is open now. The standby sidecar is
    /// spawned while these are held, so it inherits their sandbox extensions and can read them
    /// (docs/design-standby-sidecar.md).
    func leasedPaths() -> [String] {
        projects.filter { leases[$0.id] != nil }.map(\.path)
    }

    /// Bring `leases` and `watchers` into sync with current `availability`
    /// across all projects. Acquires lease + starts watcher on each `.ready`
    /// project that doesn't have one; releases lease + removes watcher on
    /// each non-`.ready` project that does. Idempotent. Safe to call from
    /// `refreshAvailability()`, project switch, or any state change.
    func syncWatchers() {
        let liveIDs = Set(projects.map(\.id))
        for stale in leases.keys where !liveIDs.contains(stale) {
            releaseLeaseAndWatcher(for: stale)
        }
        unreachable.formIntersection(liveIDs)
        var returned: [Project] = []
        // Most recently opened first, so the cap leaves out the projects the
        // researcher has not touched for longest, not whichever sit lowest in
        // the list (register row 34).
        for project in Self.watcherOrder(projects) {
            switch project.availability {
            case .ready:
                if unreachable.remove(project.id) != nil { returned.append(project) }
                if watchers[project.id] != nil { continue }
                if watchers.count >= watcherCap {
                    log.notice("watcher cap reached; skipping new presenter")
                    continue
                }
                startLeaseAndWatcher(for: project)
            case .cantFind:
                unreachable.insert(project.id)
                releaseLeaseAndWatcher(for: project.id)
            }
        }
        // After the loop, so each is read under the lease just taken.
        for project in returned { onFolderReturned?(project) }
    }

    /// Projects in the order the watcher cap should favour them: most recently
    /// opened first, never-opened ones by creation, newest first. Stable for
    /// ties, so the order does not shuffle between calls.
    static func watcherOrder(_ projects: [Project]) -> [Project] {
        projects.enumerated().sorted { a, b in
            let ka = a.element.lastOpened ?? a.element.createdAt
            let kb = b.element.lastOpened ?? b.element.createdAt
            return ka != kb ? ka > kb : a.offset < b.offset
        }.map(\.element)
    }

    /// Give a `.ready` project a lease and watcher now, whatever the cap.
    /// Past the cap, the least recently opened other project gives up its
    /// watcher. The 51st project used to get none at all, so anything that
    /// borrowed its folder got a bare path with no sandbox extension.
    func ensureLease(for id: UUID) {
        guard watchers[id] == nil,
              let project = projects.first(where: { $0.id == id }),
              project.availability.isReady, project.bookmarkData != nil else { return }
        if watchers.count >= watcherCap,
           let evict = Self.watcherOrder(projects).last(where: { $0.id != id && watchers[$0.id] != nil }) {
            log.notice("watcher cap reached; releasing the least recently opened project's watcher")
            releaseLeaseAndWatcher(for: evict.id)
        }
        startLeaseAndWatcher(for: project)
    }

    private func startLeaseAndWatcher(for project: Project) {
        guard let bookmark = project.bookmarkData else { return }
        do {
            let lease = try ProjectBookmarkLease(bookmarkData: bookmark)
            leases[project.id] = lease
            let id = project.id
            let watcher = ProjectFolderWatcher(
                projectID: id,
                lease: lease,
                initialKnownBasenames: [],
                onMove: { [weak self] url in
                    Task { @MainActor [weak self] in
                        self?.projectFolderDidMove(id: id, to: url)
                    }
                }
            ) { [weak self] state in
                Task { @MainActor [weak self] in
                    self?.handleWatcherUpdate(projectID: id, state: state)
                }
            }
            watchers[project.id] = watcher
            // Every lease opens here (launch, add, mount, relocate, a folder
            // that returns), so this is the one place to ask for its tags.
            scheduleFinderTagRead()
        } catch {
            log.notice("could not acquire lease for project")
        }
    }

    // MARK: - Finder tags

    /// Ask for a fresh read of every leased project's tags. Calls in the same
    /// main-actor turn collapse into one: launch opens up to fifty leases in a
    /// loop, and fifty reads of a growing list would be wasted work.
    func scheduleFinderTagRead() {
        guard finderTagsEnabled() else { return }
        if finderTagReading { finderTagRereadWanted = true; return }
        guard !finderTagReadQueued else { return }
        finderTagReadQueued = true
        finderTagRead = Task { [weak self] in
            guard let self else { return }
            self.finderTagReadQueued = false
            await self.readFinderTags()
        }
    }

    /// Read the tags of every project that holds a lease now, off the main
    /// actor, and publish if anything changed. Never resolves a bookmark or
    /// starts a scope: a project without a lease is not read and shows no tags
    /// (`docs/design-finder-tags.md`, Reading). A folder that can't be read
    /// keeps the tags last read, so a slow volume's hiccup doesn't flicker; so
    /// does one that doesn't answer within `finderTagReadTimeout`. A project
    /// whose lease has closed is dropped here, not when it closes, so a
    /// relocate (close, then reopen) doesn't blink.
    func readFinderTags() async {
        if finderTagReading { finderTagRereadWanted = true; return }
        finderTagReading = true
        let targets = projects.filter { leases[$0.id] != nil }.map { ($0.id, $0.path) }
        let results = await FinderTagReadPool.read(targets, timeout: finderTagReadTimeout,
                                                   using: readFinderTagsAt)
        var next: [UUID: [FinderTag]] = [:]
        // Filtered again: a lease may have closed while the read ran.
        for (id, _) in targets where leases[id] != nil {
            switch results[id] {
            case .success(let tags)?:
                if !tags.isEmpty { next[id] = tags }
            case .failure?, nil:
                if let kept = finderTags[id] { next[id] = kept }
            }
        }
        if next != finderTags { finderTags = next }
        finderTagReading = false
        if finderTagRereadWanted {
            finderTagRereadWanted = false
            scheduleFinderTagRead()
        }
    }

    /// Whether a project holds a lease now, without opening one: a tag write,
    /// like a tag read, never starts a scope (`docs/design-finder-tags.md`).
    func holdsLease(projectID: UUID) -> Bool { leases[projectID] != nil }

    /// One colour change for the writer: plain values, taken on the main
    /// actor, so nothing AppKit is touched off it.
    struct FinderTagWriteRequest: Sendable {
        let colour: Int
        let on: Bool
        let path: String
        let standard: [String: Int]
        let labelNames: [String]
    }

    /// What does one write. A test swaps it to hold a write open.
    var writeFinderTagColourAt: @Sendable (FinderTagWriteRequest)
        -> Result<FinderTagWriter.Change?, FinderTagWriter.WriteError> = { request in
        FinderTagWriter.setColour(
            request.colour, on: request.on, atPath: request.path, standard: request.standard,
            labelName: request.labelNames.indices.contains(request.colour)
                ? request.labelNames[request.colour] : "",
            labelNames: request.labelNames)
    }

    /// Each project's last write, so its writes land in the order asked while
    /// another project's run alongside: one share that stops answering holds
    /// up only its own project's ticks. Undo and redo join the same chain.
    private var finderTagWrites: [UUID: Task<Void, Never>] = [:]
    /// The writes still chained, for a test to await.
    var finderTagWritesInFlight: [Task<Void, Never>] { Array(finderTagWrites.values) }
    func finderTagWriteTask(projectID: UUID) -> Task<Void, Never>? { finderTagWrites[projectID] }

    /// The sidebar's undo history (`UndoableRemovalStore`) listens here: a
    /// colour change is recorded when ticked, so the history keeps the order
    /// the researcher acted in, and dropped again if its write came to nothing.
    var onFinderTagChange: ((FinderTagChange) -> Void)?
    var onFinderTagChangeCameToNothing: ((FinderTagChange) -> Void)?
    /// A sidebar folder's colour was ticked (folder, colour, on).
    var onFolderColourChange: ((UUID, Int, Bool) -> Void)?

    /// Apply or take off one colour in a project folder's Finder tags (step 3),
    /// under the lease already open, off the main thread (`FinderTagWriter`).
    /// Then read back: the row shows what is on disk, so a write a volume
    /// refused is never shown as done.
    @discardableResult
    func setFinderTagColour(_ colour: Int, on: Bool, projectID id: UUID) -> FinderTagChange? {
        guard finderTagsEnabled(), (1...7).contains(colour), leases[id] != nil,
              projects.contains(where: { $0.id == id && !$0.path.isEmpty }) else { return nil }
        let standard = FinderTagColour.current
        let labelNames = FinderTagColour.labelNames
        let change = FinderTagChange(projectID: id, colour: colour, on: on,
                                     labelName: FinderTagColour.labelName(colour))
        onFinderTagChange?(change)
        let previous = finderTagWrites[id]
        finderTagWrites[id] = Task { [weak self] in
            await previous?.value
            guard let self else { return }
            // Asked again now, not when ticked: while an earlier write ran the
            // project may have been relocated or removed, or lost its lease.
            guard self.leases[id] != nil,
                  let path = self.projects.first(where: { $0.id == id })?.path, !path.isEmpty else {
                self.onFinderTagChangeCameToNothing?(change)
                return
            }
            let request = FinderTagWriteRequest(colour: colour, on: on, path: path,
                                                standard: standard, labelNames: labelNames)
            let write = self.writeFinderTagColourAt
            switch await FinderTagWriter.perform({ write(request) }) {
            case .success(let written?):
                change.written = written
            case .success(nil):
                self.onFinderTagChangeCameToNothing?(change)
            case .failure(let error):
                log.notice("finder tag write failed: \(String(describing: error), privacy: .public)")
                self.onFinderTagChangeCameToNothing?(change)
            }
            self.scheduleFinderTagRead()
        }
        return change
    }

    /// Undo (or redo) one colour change, behind any write still running on
    /// that project. Puts the folder's tags back exactly, unless something
    /// changed them since, in which case only that colour is flipped back.
    func revertFinderTagChange(_ change: FinderTagChange, undo: Bool) {
        let id = change.projectID
        let colour = change.colour
        let on = undo ? !change.on : change.on
        let standard = FinderTagColour.current
        let labelNames = FinderTagColour.labelNames
        let labelName = change.labelName
        let previous = finderTagWrites[id]
        finderTagWrites[id] = Task { [weak self] in
            await previous?.value
            guard let self, let written = change.written, self.leases[id] != nil,
                  let path = self.projects.first(where: { $0.id == id })?.path, !path.isEmpty else { return }
            let target = undo ? written.before : written.after
            let expected = undo ? written.after : written.before
            let error = await FinderTagWriter.perform {
                FinderTagWriter.restore(target, expecting: expected, orSet: colour, on: on, atPath: path,
                                        standard: standard, labelName: labelName, labelNames: labelNames)
            }
            if let error { log.notice("finder tag undo failed: \(String(describing: error), privacy: .public)") }
            self.scheduleFinderTagRead()
        }
    }

    /// Borrow the lease URL for a project. Returned URL has security scope
    /// open for the lifetime of the lease (i.e. while the project is
    /// `.ready`). Callers must not call `start/stopAccessingSecurityScopedResource`.
    /// Nil if the project is not currently `.ready` or has no bookmark.
    func leaseURL(projectID: UUID) -> URL? {
        if leases[projectID] == nil { ensureLease(for: projectID) }
        return leases[projectID]?.url
    }

    /// Whether a project holds a watcher now. For tests.
    func hasWatcher(projectID: UUID) -> Bool { watchers[projectID] != nil }

    /// Extend a project's known-basenames after a drag-onto copy completes,
    /// so the count pill stays hidden for the just-copied files.
    func seedKnownBasenames(projectID: UUID, basenames: Set<String>) {
        watchers[projectID]?.seedKnown(basenames: basenames)
    }

    /// Force a fresh watcher scan — re-reads the analysis DB (session count +
    /// file deltas) for a project whose DB changed without a source-file event,
    /// e.g. a run just finished. The DB lives under `bristlenose-output/`, which
    /// the watcher's NSFilePresenter scope excludes, so completion can't be
    /// picked up passively. No-op if the project has no live watcher.
    func rescan(projectID: UUID) {
        watchers[projectID]?.refresh()
    }

    private func releaseLeaseAndWatcher(for id: UUID) {
        if let watcher = watchers.removeValue(forKey: id) {
            // NSFileCoordinator retains registered presenters, so dropping our
            // reference alone never reaches deinit — unregister explicitly.
            watcher.stop()
        }
        leases.removeValue(forKey: id)
        unanalysed.removeValue(forKey: id)
        // No lease, no tags: the next read drops them. Not removed here, so a
        // relocate (close, then reopen in the same turn) doesn't blink the
        // dots or reload the outline twice.
        if finderTags[id] != nil { scheduleFinderTagRead() }
    }

    private func handleWatcherUpdate(projectID: UUID, state: UnanalysedState) {
        // The `watchers[id] != nil` guard is load-bearing: between the scan
        // running and this hop to main, the project may have been removed
        // or transitioned out of `.ready` (lease + watcher released, scan
        // result still in-flight). Without this guard we'd republish state
        // for a project the user has dismissed.
        guard watchers[projectID] != nil else { return }
        unanalysed[projectID] = Self.driftGated(state)
    }

    /// Apply the F14 drift gate — pure, so the one policy that can *delete*
    /// evidence before any predicate reads it is testable on its own.
    ///
    /// It was a private `if` inside `handleWatcherUpdate` when it was wrong, and
    /// nothing in the suite could reach it: `AnalyseAffordanceTests` fed
    /// `UnanalysedState` values straight to `hasWorkToDo`, so every test saw the
    /// state the watcher *produced*, never the state the app actually stored.
    /// The gap between the two was the bug.
    ///
    /// F14 policy: suppress newFiles for projects that have never been
        // analysed. The +N delta means "new since the last analysis run" —
        // before there's been a run, every file in the folder is "to be
        // analysed" by default and surfacing it as an exception would be
        // surprising. Session count + missingFiles are unaffected (neither
        // can be non-empty pre-analysis anyway).
        //
        // **The baseline is measured, not inferred.** This gate asked
        // `lastPipelineRunAt == nil`, which is a host-side timestamp with a
        // single write site — `recordPipelineRun`, reached only when a run
        // finishes *in the app*. A project analysed by the CLI, imported, or
        // analysed by a build predating that write site therefore read as
        // "never analysed" and had its drift erased — while `hasWorkToDo`,
        // three lines downstream, read the same project as "already analysed"
        // from `sessionCount`. The two compose into a dead end: no delta on the
        // row, and Analyse hidden because the evidence for it had been deleted
        // before the predicate ran. `sessionCount` is the analysis DB's own
        // answer to "is there a baseline", so both halves now ask one question.
        // Nil (DB unreadable) stays gated — unknown is not a licence to shout.
        nonisolated static func driftGated(_ state: UnanalysedState) -> UnanalysedState {
            guard (state.sessionCount ?? 0) == 0 else { return state }
            return UnanalysedState(
                newFiles: [],
                missingFiles: state.missingFiles,
                sessionCount: state.sessionCount,
                totalDurationSeconds: state.totalDurationSeconds,
                // NOT gated — this answers "how much is here", not "what
                // drifted", and it is what `canAnalyse` reads to decide whether
                // to offer Analyse on a never-analysed project, and what the
                // detail pane counts in "6 files to analyse".
                ingestableFileCount: state.ingestableFileCount,
                discussionWanted: state.discussionWanted,
                databaseForked: state.databaseForked,
                changedSinceLastRun: state.changedSinceLastRun
            )
        }

    /// Scan all mounted volumes for a relative path.
    /// Handles "Samsung T7" → "Samsung T7 1" renames.
    private static func resolveVolumeRelativePath(_ relativePath: String) -> String? {
        guard let contents = try? FileManager.default.contentsOfDirectory(atPath: "/Volumes") else {
            return nil
        }
        for volumeName in contents {
            let candidatePath = "/Volumes/\(volumeName)/\(relativePath)"
            if FileManager.default.fileExists(atPath: candidatePath) {
                return candidatePath
            }
        }
        return nil
    }

    /// The folder watcher saw its folder renamed or moved (Finder, another
    /// app). Same healing as a Locate, minus the panel: the bookmark already
    /// follows the folder; what did not was `Project.path`, the lease URL, and
    /// the serve — which went on polling the old path for a `run_completed`
    /// that was being written at the new one.
    func projectFolderDidMove(id: UUID, to url: URL) {
        guard let project = projects.first(where: { $0.id == id }),
              !AgentActivity.samePath(project.path, url.path) else { return }
        // Move to Trash is a coordinated move too. Following it would serve
        // the study from the bin, and an Analyse would write there until Empty
        // Trash destroyed it. The researcher deleted the folder: the honest
        // state is Can't find, with Locate… and Remove in right-click.
        guard !Self.isInTrash(url) else {
            log.notice("project folder moved to the Trash; not following it")
            return
        }
        log.notice("project folder moved; following it")
        relocateProject(id: id, newPath: url.path, keepingBookmarkOnFailure: true)
    }

    /// Whether `url` sits in the user's Trash or a volume's `.Trashes`.
    /// Component-based so it needs no filesystem access and works for a path
    /// that no longer exists.
    nonisolated static func isInTrash(_ url: URL) -> Bool {
        let parts = url.standardizedFileURL.pathComponents
        return parts.contains(".Trash") || parts.contains(".Trashes")
    }

    /// Every path change the index makes is announced here, so the serve for
    /// that project can be restarted at the new path by whichever window shows
    /// it (`ContentView` listens). `userInfo`: `"id"` (UUID), `"path"` (String).
    nonisolated static func postPathChanged(id: UUID, path: String) {
        NotificationCenter.default.post(
            name: .bristlenoseProjectPathChanged, object: nil,
            userInfo: ["id": id, "path": path])
    }

    /// Relocate a project to a new path (after user selects via NSOpenPanel,
    /// or the folder watcher reports a move).
    ///
    /// `keepingBookmarkOnFailure` is for a move the folder made itself: the old
    /// bookmark follows it, so a failed re-mint keeps it. A Locate onto another
    /// folder must not, since the old one names a different folder, and nil is
    /// the honest answer there.
    func relocateProject(id: UUID, newPath: String, keepingBookmarkOnFailure: Bool = false) {
        guard let index = projects.firstIndex(where: { $0.id == id }) else { return }
        let minted = mint(newPath)
        let newPath = minted?.path ?? newPath
        let pathChanged = projects[index].path != newPath
        projects[index].path = newPath
        projects[index].lastSeenPath = newPath
        projects[index].location = Self.detectLocation(for: newPath)
        projects[index].bookmarkData = minted?.data
            ?? (keepingBookmarkOnFailure ? projects[index].bookmarkData : nil)
        projects[index].resourceIdentifier = Self.captureResourceIdentifier(for: newPath)
        save()
        // Drop any old lease/watcher and re-establish against the new path.
        releaseLeaseAndWatcher(for: id)
        syncWatchers()
        // Last, once the index, the file and the new lease all agree — the
        // window's handler rescans under that lease (review finding 3).
        if pathChanged { Self.postPathChanged(id: id, path: newPath) }
    }

    // MARK: - Persistence

    private func load() {
        guard FileManager.default.fileExists(atPath: fileURL.path) else {
            // First launch — create empty index.
            save()
            return
        }

        do {
            let data = try Data(contentsOf: fileURL)
            let wrapper = try JSONDecoder.iso8601Fractional.decode(ProjectsFile.self, from: data)
            projects = wrapper.projects
            folders = wrapper.folders

            // Backfill location and bookmark for projects migrated from Phase 1–3.
            var needsSave = false
            for i in projects.indices {
                if !projects[i].path.isEmpty && projects[i].location == nil {
                    projects[i].location = Self.detectLocation(for: projects[i].path)
                    projects[i].bookmarkData = createBookmark(for: projects[i].path)
                    needsSave = true
                }

                // Phase 0 schema lock: upgrade pre-v1 records.
                if projects[i].schemaVersion < Project.currentSchemaVersion {
                    if projects[i].lastSeenPath.isEmpty {
                        projects[i].lastSeenPath = projects[i].path
                    }
                    // resourceIdentifier stays nil — lazy-captured on next
                    // successful availability resolution.
                    projects[i].schemaVersion = Project.currentSchemaVersion
                    needsSave = true
                }
            }

            // Backfill positions for projects migrated from pre-position era.
            // All positions default to 0 — assign based on createdAt (newest first).
            let allZeroProjects = projects.allSatisfy { $0.position == 0 } && projects.count > 1
            let allZeroFolders = folders.allSatisfy { $0.position == 0 } && folders.count > 1
            if allZeroProjects || allZeroFolders {
                // Build combined root items sorted newest-first (preserving old behaviour).
                let rootProjects = projects.enumerated()
                    .filter { $0.element.folderId == nil }
                let rootFolders = folders.enumerated()

                var rootItems: [(kind: String, arrayIndex: Int, createdAt: Date)] = []
                for (idx, p) in rootProjects {
                    rootItems.append(("project", idx, p.createdAt))
                }
                for (idx, f) in rootFolders {
                    rootItems.append(("folder", idx, f.createdAt))
                }
                rootItems.sort { $0.createdAt > $1.createdAt }

                for (pos, item) in rootItems.enumerated() {
                    if item.kind == "project" {
                        projects[item.arrayIndex].position = pos
                    } else {
                        folders[item.arrayIndex].position = pos
                    }
                }

                // Also backfill positions within each folder.
                for folder in folders {
                    let inFolder = projects.enumerated()
                        .filter { $0.element.folderId == folder.id }
                        .sorted { $0.element.createdAt > $1.element.createdAt }
                    for (pos, (idx, _)) in inFolder.enumerated() {
                        projects[idx].position = pos
                    }
                }

                needsSave = true
            }

            if needsSave { save() }
        } catch {
            // A file that will not decode is the researcher's whole sidebar.
            // Until 12 Oct 2026 this left `projects = []` and the next `save()`
            // — any add, rename or reorder — wrote the empty list over it. Set
            // the damaged file aside under a name nothing overwrites, so the
            // bytes survive for a repair; only if that fails is saving refused.
            log.error("Failed to load projects.json: \(error.localizedDescription, privacy: .public)")
            let stamp = ISO8601DateFormatter().string(from: Date()).replacingOccurrences(of: ":", with: "-")
            let aside = fileURL.appendingPathExtension("damaged-\(stamp)")
            do {
                try FileManager.default.moveItem(at: fileURL, to: aside)
                log.error("damaged projects.json set aside as \(aside.lastPathComponent, privacy: .public)")
            } catch {
                saveRefused = true
                log.error("could not set the damaged file aside (\(error.localizedDescription, privacy: .public)); saves are refused so it is not overwritten")
            }
            // Either way the sidebar is empty for a reason the researcher
            // cannot see, so it is said (the refused case was accepted: a
            // project added back lasts until the next launch, which tries the
            // set-aside again).
            listWasSetAside = true
        }
    }

    /// True when `projects.json` failed to decode and could not be set aside:
    /// `save()` must not write over the one copy that exists.
    private var saveRefused = false

    /// How the encoded list reaches the disk. A test replaces it to make a write
    /// fail, or to return cleanly having stored nothing.
    var fileWriter: (Data, URL) throws -> Void = { data, url in
        try data.write(to: url, options: .atomic)
    }

    /// Whether the list was written. Most callers have nothing to do about a
    /// failure and ignore it; `setAgentAccess` is the first whose failure is a
    /// privacy failure rather than a lost preference.
    @discardableResult
    private func save() -> Bool {
        guard !saveRefused else {
            log.error("save refused: projects.json failed to decode and is still in place")
            return false
        }
        let wrapper = ProjectsFile(version: "1.0", folders: folders, projects: projects)
        do {
            let data = try JSONEncoder.iso8601Fractional.encode(wrapper)
            try fileWriter(data, fileURL)
            return true
        } catch {
            // `Logger`, not `print` — desktop/CLAUDE.md is explicit that print
            // is for scripts only, and an unguarded one here shipped the
            // container path to stdout where no support bundle can reach it.
            log.error("Failed to save projects.json: \(error.localizedDescription, privacy: .public)")
            return false
        }
    }
}

// MARK: - File envelope

/// Top-level structure of `projects.json`.
private struct ProjectsFile: Codable {
    let version: String
    let folders: [Folder]
    let projects: [Project]
}

// MARK: - ISO 8601 date coding

private extension JSONDecoder {
    /// Decoder that handles ISO 8601 dates with optional fractional seconds.
    static let iso8601Fractional: JSONDecoder = {
        let decoder = JSONDecoder()
        decoder.dateDecodingStrategy = .custom { decoder in
            let container = try decoder.singleValueContainer()
            let string = try container.decode(String.self)

            let formatter = ISO8601DateFormatter()
            formatter.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
            if let date = formatter.date(from: string) { return date }

            formatter.formatOptions = [.withInternetDateTime]
            if let date = formatter.date(from: string) { return date }

            throw DecodingError.dataCorruptedError(
                in: container, debugDescription: "Invalid date: \(string)"
            )
        }
        return decoder
    }()
}

private extension JSONEncoder {
    /// Encoder that writes ISO 8601 dates.
    static let iso8601Fractional: JSONEncoder = {
        let encoder = JSONEncoder()
        encoder.dateEncodingStrategy = .iso8601
        encoder.outputFormatting = [.prettyPrinted, .sortedKeys]
        return encoder
    }()
}

extension Notification.Name {
    /// Turning a study's Agent Access on or off did not reach the disk, so the
    /// flag was left as it was. Carries `id` and the `enabled` value asked for.
    static let bristlenoseAgentAccessNotSaved = Notification.Name("bristlenoseAgentAccessNotSaved")
}

extension Notification.Name {
    /// A project's Agent Access flag flipped. `ServeManager` listens and
    /// re-syncs the MCP handshake file for the fronted project — turning
    /// access off deletes it (revocation is a file write, design §3.1).
    static let bristlenoseAgentAccessChanged = Notification.Name("bristlenoseAgentAccessChanged")
}

extension Notification.Name {
    /// A project's sidebar name changed (`ProjectIndex.renameProject`).
    /// `userInfo["id"]: UUID`. The fleet re-syncs: the MCP handshake carries the
    /// new name and the project's serve is sent it (docs/design-project-name.md §3).
    static let bristlenoseProjectRenamed = Notification.Name("bristlenoseProjectRenamed")
    /// A serve stored a new name for its project (the rename PATCH answered
    /// `changed: true`). `userInfo["id"]: UUID`, `["name"]: String`. A window
    /// showing that project tells its report.
    static let bristlenoseProjectNameStored = Notification.Name("bristlenoseProjectNameStored")
}

extension Notification.Name {
    /// A project's folder path changed — Locate…, a Finder rename seen by the
    /// folder watcher, or bookmark healing in `refreshAvailability`. Posted by
    /// `ProjectIndex.postPathChanged`; `userInfo["id"]: UUID`, `["path"]: String`.
    static let bristlenoseProjectPathChanged = Notification.Name("bristlenoseProjectPathChanged")
}

/// One colour change on a project folder, for the sidebar's undo history:
/// recorded when ticked, filled in when its write lands.
@MainActor
final class FinderTagChange {
    let projectID: UUID
    let colour: Int
    let on: Bool
    /// The colour's name as the system shows it, for the Edit menu.
    let labelName: String
    /// The folder's tags before and after; nil until the write lands, and for
    /// good if it changed nothing.
    var written: FinderTagWriter.Change?

    init(projectID: UUID, colour: Int, on: Bool, labelName: String) {
        self.projectID = projectID
        self.colour = colour
        self.on = on
        self.labelName = labelName
    }
}
