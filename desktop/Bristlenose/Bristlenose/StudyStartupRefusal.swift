import Foundation

/// Facts from a refused startup, not proof that the other computer is still running.
/// Names and times are display-only; Python's admission check owns the decision.
struct StudyStartupRefusal: Equatable, Decodable, Sendable {
    enum Reason: String, Decodable, Sendable {
        case foreign = "foreign_unfinished"
        case unverified = "unverified_unfinished"
        /// A newer Bristlenose changed the study's format (plan step 6): Python names
        /// who, as facts, and the Mac words it (docs/mockups/newer-study-refusal.html).
        case newerStudy = "newer_study"
        /// A `.dmg` beta or Debug build would update the study to a format no release
        /// opens, so it asks first (plan step 6). Not a failure: `ServeManager` turns it
        /// into the "Work on a copy of this project?" question, and the serve goes back
        /// to rest (docs/mockups/beta-copy-flow-logic.html).
        case upgradeNeedsConsent = "upgrade_needs_consent"
    }

    static let exitCode: Int32 = 75
    static let prefix = "@study-startup-refused "
    static let unverified = Self(reason: .unverified, machineName: nil, startedAt: nil)

    let reason: Reason
    let machineName: String?
    let startedAt: String?
    /// `newer_study` only: who last changed the study's format. `release`, `beta`,
    /// `development` or `unknown` (a study from before the record).
    var writerKind: String? = nil
    var writerVersion: String? = nil
    var writerBuild: String? = nil
    var writerOnMac: Bool? = nil
    /// The pre-upgrade copy a development build left, a bare file name in the study's
    /// `.bristlenose` folder; nil when that build left none.
    var copy: String? = nil

    enum CodingKeys: String, CodingKey {
        case reason
        case machineName = "machine_name"
        case startedAt = "started_at"
        case writerKind = "writer_kind"
        case writerVersion = "writer_version"
        case writerBuild = "writer_build"
        case writerOnMac = "writer_on_mac"
        case copy
    }

    /// `newer_study`'s case, as the words choose it.
    enum Writer: Equatable { case release, releaseCLI, beta, development, unknown }

    var writer: Writer? {
        guard reason == .newerStudy else { return nil }
        switch writerKind {
        case "release": return writerOnMac == false ? .releaseCLI : .release
        case "beta": return .beta
        case "development": return .development
        default: return .unknown
        }
    }

    /// `0.52` for a release in another minor than this app's; the whole version when
    /// it shares this app's minor, so the two can be told apart (as the terminal does).
    static func shortVersion(_ version: String, ours: String) -> String {
        let parts = version.split(separator: ".")
        guard parts.count == 3, parts.prefix(2) != ours.split(separator: ".").prefix(2)
        else { return version }
        return parts.prefix(2).joined(separator: ".")
    }

    /// The development build's copy, only when its name is one a pre-upgrade copy has:
    /// the name comes from a file and is joined to a path.
    var copyName: String? {
        guard writer == .development, let copy, copy.hasPrefix("pre-upgrade-from-"),
              copy.hasSuffix(".sqlite"), !copy.contains("/"), copy.count <= 200 else { return nil }
        return copy
    }

    /// Where the copy is, inside the project folder's output.
    func copyURL(projectFolder: URL) -> URL? {
        copyName.map {
            projectFolder.appendingPathComponent(ScanSelection.outputDirName)
                .appendingPathComponent(".bristlenose").appendingPathComponent($0)
        }
    }

    static func fromLine(_ line: String) -> Self? {
        guard line.hasPrefix(prefix), line.utf8.count <= 8192,
              let data = String(line.dropFirst(prefix.count)).data(using: .utf8),
              let result = try? JSONDecoder().decode(Self.self, from: data) else { return nil }
        return result
    }

    var failureMessage: FailureMessage {
        let english: String
        switch reason {
        case .foreign:
            english = "Analysis started on another Mac. This study cannot be viewed or edited here."
        case .unverified:
            english = "An unfinished analysis was found, but the Mac that started it could not be verified. This study cannot be viewed or edited here."
        case .newerStudy:
            english = "A newer Bristlenose last updated this project, and this version can’t open it."
        case .upgradeNeedsConsent:
            // Never shown: the serve and Analyse both turn this refusal into the question
            // (`ServeManager.handleTermination`, `PipelineRunner.asksBeforeUpgrade`). The
            // English is the forensic record's, for a log, and so needs no key.
            english = "Stopped before an upgrade no release opens, to ask first."
        }
        return FailureMessage(english: english, startupRefusal: self)
    }

    /// The sidebar row's words. The popover and the pane title the refusal with
    /// `headline`; for a newer study the row says less ("Needs a newer Bristlenose").
    @MainActor
    func rowLabel(using i18n: I18n) -> String {
        switch writer {
        case .development?: return localized("developmentRow", using: i18n)
        case .some: return localized("newerRow", using: i18n)
        case nil: return headline(using: i18n)
        }
    }

    @MainActor
    func headline(using i18n: I18n) -> String {
        switch writer {
        case .release?: return filled("titleRelease", using: i18n)
        case .releaseCLI?: return filled("titleReleaseCLI", using: i18n)
        case .beta?: return filled("titleBeta", using: i18n)
        case .development?: return localized("titleDevelopment", using: i18n)
        case .unknown?: return localized("titleUnknown", using: i18n)
        case nil: return localized(reason == .foreign ? "foreignTitle" : "unknownTitle", using: i18n)
        }
    }

    /// The second sentence, if the case has one: what to do, or what is left.
    @MainActor
    func consequence(using i18n: I18n) -> String? {
        switch writer {
        case .release?, .releaseCLI?, .unknown?: return localized("updateToOpen", using: i18n)
        case .beta?: return nil
        case .development?: return copyName == nil ? nil : localized("copyKept", using: i18n)
        case nil: return localized("consequence", using: i18n)
        }
    }

    /// A newer study's case key with the writer's version and build put in.
    @MainActor
    private func filled(_ leaf: String, using i18n: I18n) -> String {
        // A development build names its whole version, as the terminal does.
        let ours = Bundle.main.infoDictionary?["CFBundleShortVersionString"] as? String ?? ""
        let version = writer == .development
            ? writerVersion ?? "" : Self.shortVersion(writerVersion ?? "", ours: ours)
        return localized(leaf, using: i18n)
            .replacingOccurrences(of: "{{version}}", with: Self.displaySafe(version) ?? "")
            .replacingOccurrences(of: "{{build}}", with: Self.displaySafe(writerBuild) ?? "")
    }

    /// A value read from the study's file, shown only if short and printable.
    static func displaySafe(_ value: String?) -> String? {
        guard let value, !value.isEmpty, value.count <= 80,
              !value.unicodeScalars.contains(where: { isUnsafeDisplayScalar($0) }) else { return nil }
        return value
    }

    /// Control and invisible format scalars (bidi overrides, zero-width space) are
    /// refused in a name read back from a synced file. The joiners that build family
    /// emoji and spell Persian words stay: a real Mac name should not be blanked.
    static func isUnsafeDisplayScalar(_ scalar: Unicode.Scalar) -> Bool {
        switch scalar.properties.generalCategory {
        case .control: return true
        case .format: return scalar != "\u{200C}" && scalar != "\u{200D}"
        default: return false
        }
    }

    @MainActor
    func detail(using i18n: I18n, now: Date = Date()) -> AttributedString {
        switch writer {
        case .release?: return AttributedString(filled("bodyRelease", using: i18n))
        case .releaseCLI?: return AttributedString(filled("bodyReleaseCLI", using: i18n))
        case .beta?: return AttributedString(filled("bodyBeta", using: i18n))
        case .development?:
            return AttributedString(filled(Self.displaySafe(writerBuild) == nil
                ? "bodyDevelopmentNoBuild" : "bodyDevelopment", using: i18n))
        case .unknown?: return AttributedString(localized("bodyUnknown", using: i18n))
        case nil: break
        }
        guard reason == .foreign else { return AttributedString(localized("unknownBody", using: i18n)) }
        let name = machineName.flatMap { candidate -> String? in
            guard !candidate.isEmpty, candidate.count <= 256,
                  !candidate.unicodeScalars.contains(where: { Self.isUnsafeDisplayScalar($0) })
            else { return nil }
            return candidate
        }
        let time = startedAt.flatMap(EventLogReader.parseISO8601).map { date in
            let formatter = DateFormatter()
            formatter.locale = Locale(identifier: i18n.locale)
            if Calendar.current.isDate(date, inSameDayAs: now) {
                formatter.timeStyle = .short
                return localized("todayAt", using: i18n)
                    .replacingOccurrences(of: "{{time}}", with: formatter.string(from: date))
            }
            formatter.dateStyle = .medium
            formatter.timeStyle = .short
            return formatter.string(from: date)
        }
        let subject = [name ?? localized("anotherMac", using: i18n), time].compactMap { $0 }.joined(separator: " ")
        let sentence = localized("foreignBody", using: i18n).replacingOccurrences(of: "{{detail}}", with: subject)
        var result = AttributedString(sentence)
        // Attributed text, not markdown: a computer name cannot inject formatting.
        if name != nil || time != nil, let range = result.range(of: subject) {
            result[range].inlinePresentationIntent = .stronglyEmphasized
        }
        return result
    }

    var diagnosticDetails: String {
        var lines = ["Reason: \(reason.rawValue)"]
        if reason == .foreign {
            if let machineName { lines.append("Started on: \(machineName)") }
            if let startedAt { lines.append("Started at: \(startedAt)") }
        }
        if reason == .newerStudy {
            lines.append("Last updated by: \(writerKind ?? "unknown")"
                + (writerOnMac == true ? " (Mac)" : writerOnMac == false ? " (command line)" : ""))
            if let version = Self.displaySafe(writerVersion) { lines.append("Version: \(version)") }
            if let build = Self.displaySafe(writerBuild) { lines.append("Build: \(build)") }
            if let copyName { lines.append("Pre-upgrade copy: .bristlenose/\(copyName)") }
        }
        lines.append("Startup refused before study writers started.")
        return lines.joined(separator: "\n")
    }

    @MainActor
    private func localized(_ leaf: String, using i18n: I18n) -> String {
        let key = "desktop.studyStartup." + leaf
        let value = i18n.t(key)
        return value == key ? Self.english[leaf, default: key] : value
    }

    private static let english = [
        "foreignTitle": "Started on another Mac",
        "unknownTitle": "Activity not confirmed",
        "foreignBody": "Analysis started on {{detail}}.",
        "unknownBody": "An unfinished analysis was found, but the Mac that started it could not be verified.",
        "consequence": "This study cannot be viewed or edited here.",
        "anotherMac": "another Mac",
        "todayAt": "today at {{time}}",
        "newerRow": "Needs a newer Bristlenose",
        "developmentRow": "Updated by a development build",
        "titleRelease": "Opened by Bristlenose {{version}}",
        "titleReleaseCLI": "Opened by Bristlenose {{version}} for the command line",
        "titleBeta": "Opened by a beta of Bristlenose {{version}}",
        "titleDevelopment": "Opened by a development build",
        "titleUnknown": "Opened by a newer Bristlenose",
        "bodyRelease": "Bristlenose {{version}} last updated this project, and this version can’t open it.",
        "bodyReleaseCLI": "Bristlenose {{version}} for the command line last updated this project, and this version can’t open it.",
        "bodyBeta": "A beta of Bristlenose {{version}} updated this project, so only that beta or a later version can open it.",
        "bodyDevelopment": "A development build of Bristlenose ({{version}}, build {{build}}) last updated this project, and no released version can open it yet.",
        "bodyDevelopmentNoBuild": "A development build of Bristlenose ({{version}}) last updated this project, and no released version can open it yet.",
        "bodyUnknown": "A newer Bristlenose last updated this project, and this version can’t open it.",
        "updateToOpen": "Update Bristlenose to open it.",
        "copyKept": "A copy from before that update was kept.",
    ]
}
