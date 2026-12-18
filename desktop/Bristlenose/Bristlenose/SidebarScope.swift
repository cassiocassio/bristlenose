import CryptoKit
import Foundation

/// Which sidebar this build keeps, and with it every other app-level record of projects.
///
/// Every build of the app has the same bundle id, so every build shares one container,
/// and until 18 Dec 2026 one sidebar. A Debug build from a branch that added a migration
/// therefore saw, opened and upgraded the researcher's real studies, which main and every
/// release then refused for good (four studies, 3–8 Dec 2026:
/// `docs/design-branch-studies.md`). A Debug build from any branch but `main` now keeps a
/// sidebar of its own, empty on its first launch, in `Bristlenose/branches/<slug>/`.
///
/// What follows the scope is what names a project row: the sidebar (`projects.json`),
/// the Work on a Copy journal, the run queue and its lock, and the selected project.
/// Shared on purpose: API keys (Keychain), preferences, consent, and the pid files (each
/// named by a row's UUID, so two scopes never collide).
///
/// Release builds are always `.shared`: the scope is a development tool, not a feature.
enum SidebarScope: Equatable {
    /// The one sidebar every store, `.dmg` and `main` Debug build uses.
    case shared
    /// A branch's own sidebar, by folder-safe name.
    case branch(String)

    /// The scope this process uses, decided once at launch.
    static let current: SidebarScope = {
        #if DEBUG
        let scope = resolve(branch: GeneratedBuildInfo.gitBranch,
                            override: ProcessInfo.processInfo.environment[debugOverrideKey])
        return scope
        #else
        return .shared
        #endif
    }()

    #if DEBUG
    /// A debug seed (`docs/design-feature-flags.md`): pretend to be this branch's build,
    /// so a `main` build can be checked in a branch scope. `main` or `shared` means the
    /// shared sidebar. Read only in Debug, so the name is absent from a Release binary
    /// (`desktop/scripts/check-release-binary.sh`).
    static let debugOverrideKey = "BRISTLENOSE_DEBUG_SIDEBAR"
    #endif

    /// The scope for a build made on `branch`, with an optional override name.
    ///
    /// Only `main` keeps the shared sidebar. A detached HEAD is `detached`, and a build
    /// that doesn't know its branch (`unknown`, empty: built outside git) is `unknown`:
    /// code of unknown provenance doesn't reach real studies. Release builds never ask.
    static func resolve(branch: String, override: String? = nil) -> SidebarScope {
        if let name = override?.trimmingCharacters(in: .whitespacesAndNewlines), !name.isEmpty {
            return ["main", "shared"].contains(name) ? .shared : .branch(slug(for: name))
        }
        switch branch.trimmingCharacters(in: .whitespacesAndNewlines) {
        case "main": return .shared
        case "HEAD": return .branch("detached")
        case "unknown", "": return .branch("unknown")
        case let name: return .branch(slug(for: name))
        }
    }

    /// A folder name for a branch: lowercase letters, digits and hyphens, then six hex
    /// digits of the full name's hash, so `claude/foo` and `claude-foo` stay apart.
    static func slug(for name: String) -> String {
        var out = ""
        var lastWasHyphen = true
        for scalar in name.lowercased().unicodeScalars {
            let isSafe = ("a"..."z").contains(scalar) || ("0"..."9").contains(scalar)
            if isSafe {
                out.unicodeScalars.append(scalar)
                lastWasHyphen = false
            } else if !lastWasHyphen {
                out.append("-")
                lastWasHyphen = true
            }
        }
        while out.hasSuffix("-") { out.removeLast() }
        let stem = String(out.prefix(40)).trimmingCharacters(in: CharacterSet(charactersIn: "-"))
        let hash = SHA256.hash(data: Data(name.utf8)).prefix(3).map { String(format: "%02x", $0) }.joined()
        return stem.isEmpty ? "branch-\(hash)" : "\(stem)-\(hash)"
    }

    /// The app's own Application Support folder, `…/Application Support/Bristlenose`.
    static var appSupportRoot: URL {
        FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)
            .first!.appendingPathComponent("Bristlenose")
    }

    /// Where this scope keeps its files, under `root` (the app's Application Support
    /// folder unless a test says otherwise). Not created here.
    func supportDirectory(under root: URL = SidebarScope.appSupportRoot) -> URL {
        switch self {
        case .shared: return root
        case .branch(let slug):
            return root.appendingPathComponent("branches", isDirectory: true)
                .appendingPathComponent(slug, isDirectory: true)
        }
    }

    /// A `UserDefaults` key for this scope: the key itself when shared, else suffixed.
    func defaultsKey(_ key: String) -> String {
        switch self {
        case .shared: return key
        case .branch(let slug): return "\(key).branch.\(slug)"
        }
    }

    /// One line for the log and the diagnostics dump.
    var summary: String {
        switch self {
        case .shared: return "shared"
        case .branch(let slug): return "branches/\(slug)"
        }
    }
}
