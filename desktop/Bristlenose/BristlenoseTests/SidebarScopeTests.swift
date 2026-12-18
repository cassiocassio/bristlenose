import Foundation
import Testing
@testable import Bristlenose

/// A branch's Debug build keeps its own sidebar (docs/design-branch-studies.md): these
/// pin which builds share, how a branch becomes a folder, and what follows the scope.
@Suite struct SidebarScopeTests {

    @Test func onlyMainShares() {
        #expect(SidebarScope.resolve(branch: "main") == .shared)
        #expect(SidebarScope.resolve(branch: " main\n") == .shared)
        // Unknown provenance doesn't reach real studies.
        #expect(SidebarScope.resolve(branch: "unknown") == .branch("unknown"))
        #expect(SidebarScope.resolve(branch: "") == .branch("unknown"))
    }

    @Test func anyOtherBranchAndADetachedHeadGetTheirOwn() {
        #expect(SidebarScope.resolve(branch: "HEAD") == .branch("detached"))
        guard case .branch(let slug) = SidebarScope.resolve(branch: "notebook-lens") else {
            Issue.record("a branch shared the sidebar"); return
        }
        #expect(slug.hasPrefix("notebook-lens-"))
        // "main" inside a longer name is still a branch.
        #expect(SidebarScope.resolve(branch: "main-hotfix") != .shared)
        #expect(SidebarScope.resolve(branch: "after-pypi/0.50.0") != .shared)
    }

    @Test func theOverrideWinsAndCanAskForTheSharedSidebar() {
        #expect(SidebarScope.resolve(branch: "notebook-lens", override: "main") == .shared)
        #expect(SidebarScope.resolve(branch: "notebook-lens", override: "shared") == .shared)
        #expect(SidebarScope.resolve(branch: "main", override: "qa-walk")
                == .branch(SidebarScope.slug(for: "qa-walk")))
        #expect(SidebarScope.resolve(branch: "main", override: "  ") == .shared, "blank is no override")
    }

    @Test func aSlugIsFolderSafeAndKeepsLookAlikesApart() {
        let slash = SidebarScope.slug(for: "claude/foo")
        let hyphen = SidebarScope.slug(for: "claude-foo")
        #expect(slash != hyphen, "two branches would share one sidebar")
        for slug in [slash, hyphen, SidebarScope.slug(for: "Ünïcode/ブランチ ../x"),
                     SidebarScope.slug(for: String(repeating: "a", count: 300)),
                     SidebarScope.slug(for: "///")] {
            #expect(!slug.isEmpty)
            #expect(slug.count <= 47, "\(slug)")
            #expect(slug.allSatisfy { $0.isASCII && ($0.isLowercase || $0.isNumber || $0 == "-") }, "\(slug)")
            #expect(!slug.hasPrefix("-") && !slug.contains("--"), "\(slug)")
        }
        #expect(SidebarScope.slug(for: "claude/foo") == slash, "the same branch must find its sidebar again")
    }

    @Test func eachScopeKeepsItsFilesAndKeysApart() {
        let root = URL(fileURLWithPath: "/tmp/bn-scope-root", isDirectory: true)
        #expect(SidebarScope.shared.supportDirectory(under: root) == root)
        let branch = SidebarScope.branch("nb-abc123")
        #expect(branch.supportDirectory(under: root).path == "/tmp/bn-scope-root/branches/nb-abc123")
        #expect(SidebarScope.shared.defaultsKey("runQueue.v1") == "runQueue.v1")
        #expect(branch.defaultsKey("runQueue.v1") == "runQueue.v1.branch.nb-abc123")
    }

    /// The queue a branch build saves is invisible to a main build in the same defaults.
    @Test func aBranchQueueAndTheSharedQueueDontMeet() throws {
        let suite = "scope-queue-\(UUID().uuidString)"
        let defaults = try #require(UserDefaults(suiteName: suite))
        defer { defaults.removePersistentDomain(forName: suite) }
        let shared = DefaultsRunQueueStore(defaults: defaults, lock: nil, scope: .shared)
        let branch = DefaultsRunQueueStore(defaults: defaults, lock: nil, scope: .branch("nb-abc123"))
        let queue = PersistedRunQueue(entries: [
            .init(projectID: UUID(), clean: false, enqueuedAt: Date(timeIntervalSince1970: 1),
                  studyID: "s", inFlight: false),
        ])
        branch.save(queue)
        #expect(branch.load() == queue)
        #expect(shared.load() == nil, "main would restore a branch's run")
    }

    /// Test hosts are Debug builds of this checkout: the process scope is whatever this
    /// checkout's branch says, and the journal and sidebar files sit in that scope.
    @Test func theJournalFollowsTheProcessScope() {
        #expect(ProjectCopyJournal.defaultURL.deletingLastPathComponent()
                == SidebarScope.current.supportDirectory())
        #expect(SidebarScope.current == SidebarScope.resolve(
            branch: GeneratedBuildInfo.gitBranch,
            override: ProcessInfo.processInfo.environment[SidebarScope.debugOverrideKey]))
    }
}
