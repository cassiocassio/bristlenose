import Foundation
import Testing
@testable import Bristlenose

/// A sidebar rename reaches the project's serve, so the report shows it
/// (docs/design-project-name.md §3). The rename posts; a window's sync sends
/// the sidebar name to every running serve, every time, as the agent-scope gate
/// is sent: that is what puts right a rename made while the serve was down.
@MainActor
@Suite("The sidebar's name reaches the serve")
struct ProjectNameSyncTests {
    private static let running = UUID()
    private static let idle = UUID()

    private final class Sent { var calls: [(UUID, String)] = [] }

    private static func rig() -> (ServeFleet, Sent, URL) {
        let dir = FileManager.default.temporaryDirectory
            .appendingPathComponent("BristlenoseTests-\(UUID().uuidString)")
        try? FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        let fleet = ServeFleet(screenReading: ScreenReadingStore(), makeManager: {
            ServeManager(resolvedMode: .success(.external(port: 9_998)))
        })
        fleet.handshakeDirectory = dir
        fleet.applyAgentScope = { _, _ in }
        let sent = Sent()
        fleet.applyProjectName = { [sent] id, _, name in sent.calls.append((id, name)) }
        let m = fleet.manager(for: running)
        m.instance.state = .running(port: 5000)
        m.instance.currentProjectPath = "/studies/opholdsstue"
        _ = fleet.manager(for: idle)  // a manager with no serve running
        fleet.nameByID = { [running] id in id == running ? "Opholdsstue renamed" : "Idle study" }
        return (fleet, sent, dir)
    }

    @Test func aSyncSendsTheSidebarNameToEveryRunningServe() {
        let (fleet, sent, dir) = Self.rig()
        defer { try? FileManager.default.removeItem(at: dir) }

        fleet.syncHandshake(shown: [Self.running])

        #expect(sent.calls.map(\.0) == [Self.running])
        #expect(sent.calls.map(\.1) == ["Opholdsstue renamed"])
    }

    @Test func everySyncSendsItAgain() {
        // An unchanged name costs the serve nothing, and re-sending is what
        // heals a push that failed or an output restored with the old name.
        let (fleet, sent, dir) = Self.rig()
        defer { try? FileManager.default.removeItem(at: dir) }

        fleet.syncHandshake(shown: [Self.running])
        fleet.syncHandshake(shown: [Self.running])

        #expect(sent.calls.count == 2)
    }

    @Test func aRenamePostsOnlyWhenTheNameChanged() {
        let tempDir = FileManager.default.temporaryDirectory
            .appendingPathComponent("BristlenoseTests-\(UUID().uuidString)")
        try? FileManager.default.createDirectory(at: tempDir, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: tempDir) }
        let index = ProjectIndex(fileURL: tempDir.appendingPathComponent("projects.json"))
        let project = index.addProject(name: "Opholdsstue", path: "/tmp/opholdsstue")

        final class Seen { var ids: [UUID] = [] }
        let seen = Seen()
        let token = NotificationCenter.default.addObserver(
            forName: .bristlenoseProjectRenamed, object: nil, queue: nil
        ) { note in
            if let id = note.userInfo?["id"] as? UUID, id == project.id { seen.ids.append(id) }
        }
        defer { NotificationCenter.default.removeObserver(token) }

        index.renameProject(id: project.id, newName: "Opholdsstue renamed")
        index.renameProject(id: project.id, newName: "Opholdsstue renamed")

        #expect(seen.ids == [project.id])
    }
}
