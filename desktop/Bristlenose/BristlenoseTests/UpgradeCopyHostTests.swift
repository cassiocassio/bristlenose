import Foundation
import Testing
@testable import Bristlenose

/// The app host's last step: a finished copy must be announced exactly once, so the
/// window showing its row starts the engine that was put off while it was being made.
@MainActor
@Suite struct UpgradeCopyHostTests {
    private final class Heard { var paths: [String] = [] }

    private func rig() throws -> (root: URL, index: ProjectIndex, host: AppUpgradeCopyHost, original: Project) {
        let root = FileManager.default.temporaryDirectory
            .appendingPathComponent("upgrade-copy-host-\(UUID().uuidString)", isDirectory: true)
        let source = root.appendingPathComponent("Interviews", isDirectory: true)
        try FileManager.default.createDirectory(at: source, withIntermediateDirectories: true)
        let index = ProjectIndex(fileURL: root.appendingPathComponent("projects.json"))
        let original = index.addProject(name: "Interviews", path: source.path)
        let host = AppUpgradeCopyHost(i18n: I18n(), projectIndex: index, serveFleet: ServeFleet(),
                                      copyMachinery: CopyMachinery(), pipelineRunner: PipelineRunner(),
                                      select: { _ in })
        return (root, index, host, original)
    }

    private func announcements(for id: UUID, during body: () -> Void) -> [String] {
        let heard = Heard()
        let token = NotificationCenter.default.addObserver(
            forName: .bristlenoseProjectPathChanged, object: nil, queue: nil) { note in
            if note.userInfo?["id"] as? UUID == id, let path = note.userInfo?["path"] as? String {
                heard.paths.append(path)
            }
        }
        defer { NotificationCenter.default.removeObserver(token) }
        body()
        return heard.paths
    }

    /// Walk, 14 Dec 2026: a copy to a chosen location is written in place, its row never
    /// moved, and the copy stayed blank with no engine.
    @Test func aCopyMadeInPlaceIsAnnouncedOnce() throws {
        let (root, index, host, original) = try rig()
        defer { try? FileManager.default.removeItem(at: root) }
        let dest = root.appendingPathComponent("Interviews copy", isDirectory: true)
        try FileManager.default.createDirectory(at: dest, withIntermediateDirectories: true)
        let row = index.addCopy(of: original, name: "Interviews copy", path: dest.path)
        let heard = announcements(for: row.id) { host.copyIsReady(row, at: dest) }
        #expect(heard.count == 1)
    }

    /// Beside the original the copy is made in a staging folder and moved: the move
    /// announces it, and a second announcement would start the engine twice.
    @Test func aCopyMovedFromStagingIsAnnouncedOnce() throws {
        let (root, index, host, original) = try rig()
        defer { try? FileManager.default.removeItem(at: root) }
        let dest = root.appendingPathComponent("Interviews copy", isDirectory: true)
        try FileManager.default.createDirectory(at: dest, withIntermediateDirectories: true)
        let staging = ProjectCopy.stagingURL(for: dest)
        let row = index.addCopy(of: original, name: "Interviews copy", path: staging.path)
        let heard = announcements(for: row.id) { host.copyIsReady(row, at: dest) }
        #expect(heard.count == 1)
    }
}
