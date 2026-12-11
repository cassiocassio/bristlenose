import Combine
import Foundation
import Testing
@testable import Bristlenose

/// `ProjectIndex.finderTags`: each leased project's Finder tags, kept up to
/// date in the background (`docs/design-finder-tags.md`, step 2a). Nothing on
/// screen reads it yet.
///
/// Every index here sets `finderTagsEnabled` itself, so no test depends on, or
/// writes, the real container's `BristlenoseFinderTags`.
@MainActor
@Suite("Finder tag map")
struct FinderTagMapTests {

    private struct Rig {
        let index: ProjectIndex
        let root: URL
    }

    /// The cap is set before any project is added: `addProject` takes the
    /// leases, and a cap lowered afterwards evicts nothing.
    private func makeRig(cap: Int = ProjectIndex.maxConcurrentWatchers,
                         enabled: Bool = true) throws -> Rig {
        let root = FileManager.default.temporaryDirectory
            .appendingPathComponent("bn-tag-map-\(UUID().uuidString)")
        try FileManager.default.createDirectory(at: root, withIntermediateDirectories: true)
        let index = ProjectIndex(fileURL: root.appendingPathComponent("projects.json"))
        index.watcherCap = cap
        index.finderTagsEnabled = { enabled }
        return Rig(index: index, root: root)
    }

    private func folder(_ name: String, in rig: Rig, tags: [String] = []) throws -> URL {
        let dir = rig.root.appendingPathComponent(name)
        try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        if !tags.isEmpty { try write(tags, to: dir) }
        return dir
    }

    private func write(_ entries: [String], to url: URL) throws {
        let data = try PropertyListSerialization.data(fromPropertyList: entries,
                                                      format: .binary, options: 0)
        let result = data.withUnsafeBytes { bytes in
            setxattr(url.path, FinderTagReader.attributeName, bytes.baseAddress, data.count, 0, 0)
        }
        #expect(result == 0, "setxattr failed: errno \(errno)")
    }

    /// Wait for the scheduled read, and any read it scheduled after itself.
    private func settle(_ index: ProjectIndex) async {
        var last: Task<Void, Never>?
        while let read = index.finderTagRead, read != last {
            last = read
            await read.value
        }
    }

    /// Opening a project's lease is enough: adding it reads its tags with no
    /// other prompt.
    @Test func aProjectsTagsAreReadWhenItsLeaseOpens() async throws {
        let rig = try makeRig()
        defer { try? FileManager.default.removeItem(at: rig.root) }
        let dir = try folder("tagged", in: rig, tags: ["Red\n6", "Client: Acme\n3"])
        let project = rig.index.addProject(name: "tagged", path: dir.path)
        #expect(rig.index.hasWatcher(projectID: project.id), "the test needs a lease")
        await settle(rig.index)
        #expect(rig.index.finderTags[project.id] == [FinderTag(name: "Red", colour: 6),
                                                      FinderTag(name: "Client: Acme", colour: 3)])
    }

    @Test func withTheFlagOffNothingIsRead() async throws {
        let rig = try makeRig(enabled: false)
        defer { try? FileManager.default.removeItem(at: rig.root) }
        let dir = try folder("tagged", in: rig, tags: ["Red\n6"])
        rig.index.addProject(name: "tagged", path: dir.path)
        rig.index.didBecomeActive()
        #expect(rig.index.finderTagRead == nil)
        #expect(rig.index.finderTags.isEmpty)
    }

    /// The owner's call: a project past the watcher cap holds no lease, and a
    /// tag read never opens one, so it shows no tags.
    @Test func aProjectWithoutALeaseIsNotRead() async throws {
        let rig = try makeRig(cap: 1)
        defer { try? FileManager.default.removeItem(at: rig.root) }
        let a = rig.index.addProject(name: "a", path: try folder("a", in: rig, tags: ["Red\n6"]).path)
        let b = rig.index.addProject(name: "b", path: try folder("b", in: rig, tags: ["Blue\n4"]).path)
        await settle(rig.index)
        let leased = [a, b].filter { rig.index.hasWatcher(projectID: $0.id) }
        #expect(leased.count == 1, "the cap should leave one project without a lease")
        #expect(Set(rig.index.finderTags.keys) == Set(leased.map(\.id)))

        // Not read at all, not merely left out: an unleased folder may sit on
        // an unmounted volume, where even a getxattr can hang.
        let seen = PathLog()
        rig.index.readFinderTagsAt = { path in
            seen.add(path)
            return FinderTagReader.tags(atPath: path)
        }
        await rig.index.readFinderTags()
        #expect(seen.paths == leased.map(\.path))
    }

    /// Tags set in Finder while Bristlenose was in the background are picked
    /// up when it comes forward. An untagged folder has no entry.
    @Test func activationReadsTagsSetWhileAway() async throws {
        let rig = try makeRig()
        defer { try? FileManager.default.removeItem(at: rig.root) }
        let dir = try folder("plain", in: rig)
        let project = rig.index.addProject(name: "plain", path: dir.path)
        await settle(rig.index)
        #expect(rig.index.finderTags[project.id] == nil)

        try write(["Green\n2"], to: dir)
        rig.index.didBecomeActive()
        await settle(rig.index)
        #expect(rig.index.finderTags[project.id] == [FinderTag(name: "Green", colour: 2)])
    }

    @Test func removingAProjectDropsItsTags() async throws {
        let rig = try makeRig()
        defer { try? FileManager.default.removeItem(at: rig.root) }
        let dir = try folder("tagged", in: rig, tags: ["Red\n6"])
        let project = rig.index.addProject(name: "tagged", path: dir.path)
        await settle(rig.index)
        #expect(rig.index.finderTags[project.id] != nil)

        rig.index.removeProject(id: project.id)
        await settle(rig.index)
        #expect(rig.index.finderTags[project.id] == nil)
    }

    /// A folder on a share that has stopped answering must not hold up the
    /// others, and while its read is stuck it is not read again: one parked
    /// thread per dead share, not one per activation.
    @Test func aFolderThatDoesntAnswerHoldsUpNothing() async throws {
        let rig = try makeRig()
        defer { try? FileManager.default.removeItem(at: rig.root) }
        let stuckDir = try folder("stuck", in: rig, tags: ["Red\n6"])
        let stuck = rig.index.addProject(name: "stuck", path: stuckDir.path)
        let fine = rig.index.addProject(name: "fine", path: try folder("fine", in: rig).path)
        await settle(rig.index)

        let gate = Gate()
        let seen = PathLog()
        rig.index.finderTagReadTimeout = 0.2
        rig.index.readFinderTagsAt = { path in
            seen.add(path)
            if path == stuckDir.path { gate.release.wait() }
            return .success([FinderTag(name: "Blue", colour: 4)])
        }
        await rig.index.readFinderTags()
        #expect(rig.index.finderTags[fine.id] == [FinderTag(name: "Blue", colour: 4)])
        #expect(rig.index.finderTags[stuck.id] == [FinderTag(name: "Red", colour: 6)],
                "a folder that didn't answer keeps its last tags")

        await rig.index.readFinderTags()
        #expect(seen.paths.filter { $0 == stuckDir.path }.count == 1,
                "a stuck folder was read again while its first read was parked")
        gate.release.signal()
        while FinderTagReadPool.pathsInFlight.contains(stuckDir.path) { await Task.yield() }
    }

    /// One read at a time: asking while one runs leaves one more to follow it,
    /// which sees what changed meanwhile.
    @Test func aReadAskedForDuringAReadFollowsIt() async throws {
        let rig = try makeRig()
        defer { try? FileManager.default.removeItem(at: rig.root) }
        let dir = try folder("p", in: rig)
        let project = rig.index.addProject(name: "p", path: dir.path)
        await settle(rig.index)

        let gate = Gate()
        let seen = PathLog()
        rig.index.readFinderTagsAt = { path in
            seen.add(path)
            if seen.paths.count == 1 { gate.entered.signal(); gate.release.wait() }
            return FinderTagReader.tags(atPath: path)
        }
        rig.index.scheduleFinderTagRead()
        await Task.detached { gate.entered.wait() }.value
        try write(["Green\n2"], to: dir)
        rig.index.scheduleFinderTagRead()
        rig.index.scheduleFinderTagRead()
        gate.release.signal()
        await settle(rig.index)
        #expect(seen.paths.count == 2, "expected the running read and exactly one more")
        #expect(rig.index.finderTags[project.id] == [FinderTag(name: "Green", colour: 2)])
    }

    /// A relocate closes the lease and opens it again in one turn; the dots
    /// must not blink, nor the outline reload, when nothing changed.
    @Test func aRelocateKeepsTheTagsWithoutAPublish() async throws {
        let rig = try makeRig()
        defer { try? FileManager.default.removeItem(at: rig.root) }
        let dir = try folder("before", in: rig, tags: ["Red\n6"])
        let project = rig.index.addProject(name: "p", path: dir.path)
        await settle(rig.index)

        let moved = rig.root.appendingPathComponent("after")
        try FileManager.default.moveItem(at: dir, to: moved)
        let count = Counter()
        let sub = rig.index.$finderTags.dropFirst().sink { _ in count.n += 1 }
        defer { sub.cancel() }
        rig.index.relocateProject(id: project.id, newPath: moved.path)
        await settle(rig.index)
        #expect(rig.index.hasWatcher(projectID: project.id), "the test needs the lease back")
        #expect(rig.index.finderTags[project.id] == [FinderTag(name: "Red", colour: 6)])
        #expect(count.n == 0)
    }

    /// Every publish reloads every window's outline, so an activation that
    /// finds nothing new must publish nothing.
    @Test func anUnchangedReadPublishesNothing() async throws {
        let rig = try makeRig()
        defer { try? FileManager.default.removeItem(at: rig.root) }
        rig.index.addProject(name: "p", path: try folder("p", in: rig, tags: ["Red\n6"]).path)
        await settle(rig.index)

        let count = Counter()
        let sub = rig.index.$finderTags.dropFirst().sink { _ in count.n += 1 }
        defer { sub.cancel() }
        await rig.index.readFinderTags()
        await rig.index.readFinderTags()
        #expect(count.n == 0)
    }

    /// A folder that can't be read this time keeps the tags last read, so a
    /// volume's hiccup doesn't make the dots blink.
    @Test func anUnreadableFolderKeepsItsLastTags() async throws {
        let rig = try makeRig()
        defer { try? FileManager.default.removeItem(at: rig.root) }
        let project = rig.index.addProject(
            name: "p", path: try folder("p", in: rig, tags: ["Red\n6"]).path)
        await settle(rig.index)

        rig.index.readFinderTagsAt = { _ in .failure(.unreadable(errno: EIO)) }
        await rig.index.readFinderTags()
        #expect(rig.index.finderTags[project.id] == [FinderTag(name: "Red", colour: 6)])
    }
}

private final class Gate: @unchecked Sendable {
    let entered = DispatchSemaphore(value: 0)
    let release = DispatchSemaphore(value: 0)
}

private final class PathLog: @unchecked Sendable {
    private let lock = NSLock()
    private var stored: [String] = []
    func add(_ path: String) { lock.withLock { stored.append(path) } }
    var paths: [String] { lock.withLock { stored } }
}

private final class Counter {
    var n = 0
}
