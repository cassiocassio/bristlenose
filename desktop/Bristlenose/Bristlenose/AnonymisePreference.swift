import Foundation
import os

/// The one Anonymise preference: global, sticky, off by default, governing every
/// export and what MCP agents see (owner rulings, 18 Dec 2026;
/// `docs/design-user-preferences.md` slices 3 and 4).
///
/// **UserDefaults is the truth on the Mac**, under the key `mcpAnonymise` it has
/// held since 1 Aug 2026 (kept: no rename, no migration). It is set in two places
/// only, the toolbar export popover and Settings (General and MCP Agents bind the
/// same key), plus the report's own switch, which asks through the bridge
/// (`set-preference`). Every running serve is told by a push
/// (`ServeFleet.pushAnonymise`, `PUT /api/preferences`), never by a restart:
/// toggling it must not interrupt paid work. `BRISTLENOSE_MCP_ANONYMISE` still
/// carries the value a serve starts with.
enum AnonymisePreference {
    static let key = "mcpAnonymise"

    static func isOn(_ defaults: UserDefaults = .standard) -> Bool {
        defaults.bool(forKey: key)
    }

    /// The one app-level observer (`beginObserving`). Held for the process.
    @MainActor private static var observation: NSKeyValueObservation?

    /// Call `onChange` on the main actor each time the stored value CHANGES, from
    /// any writer (the popover, Settings, the bridge). Writes of the same value
    /// are ignored, which is what stops the bridge's echo looping: the app tells
    /// each report the new value, a report that writes it back writes the same
    /// value, and nothing fires. Once per process; a second call is a no-op.
    @MainActor
    static func beginObserving(_ defaults: UserDefaults = .standard,
                               onChange: @escaping @MainActor (Bool) -> Void) {
        guard observation == nil else { return }
        observation = observe(defaults, onChange: onChange)
    }

    /// The observer `beginObserving` holds, made fresh: a test drives the app's own
    /// change handling against its own defaults suite, which the process-wide one
    /// (already holding `.standard` in the test host) cannot.
    @MainActor
    static func observe(_ defaults: UserDefaults,
                        onChange: @escaping @MainActor (Bool) -> Void) -> NSKeyValueObservation {
        final class Seen: @unchecked Sendable { var value: Bool; init(_ v: Bool) { value = v } }
        let seen = Seen(isOn(defaults))
        return defaults.observe(\.mcpAnonymise, options: [.new]) { _, _ in
            Task { @MainActor in
                let now = isOn(defaults)
                guard now != seen.value else { return }
                seen.value = now
                onChange(now)
            }
        }
    }
}

/// A serve's word that it took a push: which serve (the instance nonce its
/// `/api/health` reports, new on every start) and which push (the revision).
struct AnonymiseAck: Equatable, Sendable {
    let instance: String
    let revision: Int
}

/// KVO on UserDefaults needs an `@objc dynamic` keypath named exactly as the
/// defaults key (see `UserDefaults.appearance`), so this stays `mcpAnonymise`.
extension UserDefaults {
    @objc dynamic var mcpAnonymise: Bool { bool(forKey: AnonymisePreference.key) }
}

/// The read-only line every surface that sends participant data out shows: which
/// way Anonymise is. No control, no hint: the preference is set elsewhere.
enum AnonymiseStatus {
    @MainActor
    static func line(_ i18n: I18n, on: Bool) -> String {
        i18n.t(on ? "common.export.namesRemoved" : "common.export.namesIncluded")
    }

    /// Whether a download's save panel carries the line: the HTML report
    /// (`…/projects/{id}/export`) and the quotes spreadsheets
    /// (`…/export/quotes.csv`, `…/export/quotes.xlsx`), which the serve builds
    /// with the resolved preference. Anything else, a `blob:` the page built
    /// among them, gets no line it cannot vouch for.
    static func applies(to url: URL?) -> Bool {
        guard let path = url?.path, url?.scheme == "http" || url?.scheme == "https" else {
            return false
        }
        return path.hasSuffix("/export")
            || path.hasSuffix("/export/quotes.csv")
            || path.hasSuffix("/export/quotes.xlsx")
    }

    /// Which way the serve says it went for this download (its
    /// `X-Bristlenose-Anonymised`), or nil when the response doesn't say.
    static func applied(by response: URLResponse) -> Bool? {
        switch (response as? HTTPURLResponse)?
            .value(forHTTPHeaderField: "X-Bristlenose-Anonymised")?.lowercased() {
        case "true": return true
        case "false": return false
        default: return nil
        }
    }
}

extension Notification.Name {
    /// The Anonymise preference changed. `userInfo["anonymise"]` is the new
    /// `Bool`. Posted once per change by the app-level observer; each window's
    /// `ContentView` turns it into the `preferencesChanged` menu action for its
    /// own report (BridgeHandler is per-window).
    static let bristlenoseAnonymiseChanged = Notification.Name("bristlenoseAnonymiseChanged")
}

private let anonymiseLog = Logger(subsystem: "app.bristlenose", category: "preferences")

extension AnonymisePreference {
    /// The report's own switch, through the `navigation` bridge:
    /// `{type: "set-preference", key: "anonymise", value: Bool}`. Accepts exactly
    /// that key with a Bool value and writes the preference; anything else is
    /// refused (logged at debug) and changes nothing. Returns whether it wrote.
    @discardableResult
    static func acceptBridgeMessage(_ body: [String: Any],
                                    defaults: UserDefaults = .standard) -> Bool {
        guard body["key"] as? String == "anonymise",
              let number = body["value"] as? NSNumber,
              CFGetTypeID(number) == CFBooleanGetTypeID() else {
            anonymiseLog.debug("set-preference refused: \(String(describing: body["key"]), privacy: .private)")
            return false
        }
        defaults.set(number.boolValue, forKey: key)
        return true
    }
}
