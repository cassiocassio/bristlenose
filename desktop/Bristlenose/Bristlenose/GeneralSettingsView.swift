import AppKit
import SwiftUI

/// Settings tab for app-level behaviour: where new projects go, notifications,
/// Anonymise, and news.
///
/// **Why a pane of its own.** The others are chrome (Appearance), the engines
/// (LLM Provider, Transcription), the services you have signed into (Accounts),
/// and who can read your work (MCP Agents). A storage location is none of
/// those, and putting it in Appearance
/// because Appearance is the roomiest is how Appearance stops meaning anything.
/// It is called General, and it is first, because that is the pane a Mac user
/// checks for "where do new things go" — and because it will absorb the next
/// two or three app-level preferences without needing a rename. Deliberately
/// not "Storage": `docs/design-project-storage.md` spent nine rejected models
/// establishing that Bristlenose manages none, and a pane called Storage
/// re-opens every one of those questions.
///
/// **The default state is the whole design.** With nothing configured the popup
/// reads *"Last location used"* — not "None", which would imply the app has no
/// behaviour, which is false and worse than the setting. Documents-then-remember
/// is what Xcode and Final Cut both do (neither offers a preference at all), so
/// this row is an override on a behaviour that is already sufficient for most
/// researchers, and it should say so rather than pretend it is the normal path.
///
/// **A missing folder is not a decision.** An unplugged drive does not mean the
/// researcher changed their mind about where studies live, so the row keeps
/// naming the folder it was pointed at and says why it can't be used, while
/// `ProjectFolderDefaults.suggestedDirectory()` quietly falls to the next rung.
/// Silently clearing the preference — or silently swapping the row to Documents
/// — would be the app second-guessing an absent T7.
struct GeneralSettingsView: View {

    @EnvironmentObject var i18n: I18n

    /// Derived from a bookmark plus a filesystem probe, so it can't be
    /// `@AppStorage`. Only this view writes the preference, so refreshing on
    /// appear and after each action is sufficient.
    @State private var configured: ProjectFolderDefaults.Configured = .notSet

    /// What the system says about notifications, nil until it has answered.
    /// Read when the pane appears and whenever the app becomes active again,
    /// because the researcher changes it in System Settings, not here. The row
    /// reports it (`RunBannerSettingsRow`); there is no preference of our own.
    @State private var notificationAuthorization: RunBannerAuthorization?
    /// True while macOS's own request is on screen after "Turn On…", so a second
    /// click cannot ask twice.
    @State private var askingForNotifications = false
    /// "Turn On…" was answered and macOS still says "not asked" (the request
    /// failed: a Debug build run from Xcode's build folder does this). Offer
    /// System Settings rather than leave a button that does nothing.
    @State private var askDidNotResolve = false
    /// A request from this launch is on screen, from this pane or the first
    /// analysis. While it is, macOS reports "denied", so the row shows it is
    /// asking instead.
    @State private var requestOutstanding = false

    /// The two news switches (`NewsPreferences`). `@AppStorage` only so the
    /// rows re-render when the keys change; what a row SHOWS comes from
    /// `NewsPreferences.newsRow` / `countsRow`, which know about a managed
    /// value. Swift-only: neither posts `.bristlenosePrefsChanged` (the serve
    /// never reads them, and that notification restarts it).
    /// Anonymise: the one researcher-wide preference for every export and for
    /// what agents see (`AnonymisePreference`), the same key the export popover
    /// and Settings ▸ MCP Agents bind. Posts nothing: the app-level observer
    /// pushes a change to every running serve, never restarting one.
    @AppStorage(AnonymisePreference.key) private var anonymise = false

    @AppStorage(NewsPreferences.enabledKey) private var newsStored = true
    @AppStorage(NewsPreferences.countsKey) private var countsStored = false

    var body: some View {
        Form {
            Section {
                // In-cell subtitle (title + secondary Text inside the control's
                // label) — the System Settings idiom the other panes use, which
                // drops the row keyline a separate Text row would draw.
                LabeledContent {
                    folderMenu
                } label: {
                    // "Default location for new projects" — names what the
                    // setting does rather than the folder it holds, because the
                    // panel still lets the researcher go anywhere; a terser
                    // "New project folder" read as a constraint. No section
                    // header above it: with one row the header only repeated
                    // the label.
                    Text(i18n.t("settings.general.projectFolderLegend"))
                    // No second line when nothing is configured: the popup
                    // already reads "Last location used", and a sentence
                    // explaining that the app remembers only restates the
                    // control sitting next to it.
                    if let explanation {
                        Text(explanation)
                            .foregroundStyle(.secondary)
                    }
                }

                // Show notifications when an analysis finishes. A report, not a
                // switch: macOS owns the permission and only the researcher can
                // change it, in System Settings (owner, 2 Dec 2026; mockup
                // docs/mockups/notify-status-row.html). Never asked: "Turn On…" on
                // the right shows macOS's own request. Asked: "On" or "Off" as the
                // row's value, and "Open System Settings" on the line below.
                LabeledContent {
                    notificationValue
                } label: {
                    Text(i18n.t("settings.general.notifyLabel"))
                }
                if notificationRow.offersSystemSettings || askDidNotResolve {
                    // No ellipsis: nothing more happens in this app, and Apple's
                    // own "Open System Settings" has none (the MCP Agents pane's
                    // rule too).
                    Button(i18n.t("settings.general.notifyOpenSystemSettings")) {
                        Self.openNotificationSettings()
                    }
                }
            }

            // Anonymise, the stock switch row with a secondary line as the news
            // switches below are built, in the export popover's words.
            Section {
                Toggle(isOn: $anonymise) {
                    Text(i18n.t("desktop.menu.quotes.anonymise"))
                    Text(i18n.t("desktop.menu.quotes.anonymiseHint"))
                        .foregroundStyle(.secondary)
                }
            }

            // News and the anonymous counts: two switches, each the stock
            // switch row with a secondary line, the way the notification row
            // above is built. A profile can lock either; the row then says so.
            // Shown only once this build can receive news (NewsKeys.isLive).
            if NewsKeys.isLive {
                Section {
                    newsSwitch(
                        label: i18n.t("desktop.news.settings.checkLabel"),
                        explanation: i18n.t("desktop.news.settings.checkExplain"),
                        link: i18n.t("desktop.news.privacy"),
                        destination: NewsPreferences.privacyURL,
                        row: NewsPreferences.newsRow(in: .standard, isForced: NewsPreferences.isManaged),
                        set: { on in
                            newsStored = on
                            SettingsWindow.shared.newsFetcher?.newsSwitchChanged()
                        })
                    newsSwitch(
                        label: i18n.t("desktop.news.settings.countsLabel"),
                        explanation: i18n.t("desktop.news.settings.countsExplain"),
                        link: i18n.t("desktop.news.whatsSent"),
                        destination: NewsPreferences.analyticsURL,
                        // Dimmed while news is off: counts ride on the news check,
                        // so with news off nothing is sent either way.
                        row: NewsPreferences.countsRow(
                            in: .standard, isForced: NewsPreferences.isManaged,
                            newsOn: newsStored && NewsPreferences.newsRow(
                                in: .standard, isForced: NewsPreferences.isManaged).isOn),
                        set: { on in
                            NewsPreferences.recordCountsAnswer(on, in: .standard,
                                                               isForced: NewsPreferences.isManaged)
                            countsStored = on
                            SettingsWindow.shared.newsFetcher?.countsSwitchChanged()
                        })
                }
            }
        }
        .formStyle(.grouped)
        .frame(width: 660)
        .task {
            refresh()
            await refreshNotificationAuthorization()
        }
        .onReceive(
            NotificationCenter.default.publisher(for: NSApplication.didBecomeActiveNotification)
        ) { _ in
            Task { await refreshNotificationAuthorization() }
        }
        .onReceive(
            NotificationCenter.default.publisher(for: .runBannerPermissionAsked)
        ) { _ in
            Task { await refreshNotificationAuthorization() }
        }
        .onReceive(
            NotificationCenter.default.publisher(for: .runBannerPermissionAnswered)
        ) { _ in
            Task { await refreshNotificationAuthorization() }
        }
        // The row changes height when macOS answers (a button becomes a value
        // with a button below it), after the pane was sized, and a
        // pane refits only on tab activation unless it asks (the Transcription
        // pane's sibling pattern).
        .onChange(of: notificationAuthorization) { _, _ in
            DispatchQueue.main.async { SettingsWindow.shared.refitToContent() }
        }
    }

    // MARK: - News

    /// A switch row whose secondary line ends in a link: "Privacy" for news,
    /// "What's sent?" for the analytics. Locked by a profile, it shows the value
    /// in force, dimmed, with "Managed by your organisation" in place of
    /// nothing to do.
    private func newsSwitch(label: String, explanation: String,
                            link: String, destination: URL,
                            row: NewsPreferences.Row,
                            set: @escaping (Bool) -> Void) -> some View {
        Toggle(isOn: Binding(get: { row.isOn }, set: set)) {
            Text(label)
            Text(Self.explanation(explanation, link: link, destination: destination))
                .foregroundStyle(.secondary)
            if row.isLocked {
                Text(i18n.t("desktop.news.settings.managed"))
                    .foregroundStyle(.secondary)
            }
        }
        .disabled(row.isLocked || row.waitsForNews)
    }

    /// The explanation, a space, and the link text as a real link. Built as an
    /// `AttributedString` with a `.link` run rather than through Markdown, so
    /// nothing a translator writes can become a link.
    static func explanation(_ text: String, link: String, destination: URL) -> AttributedString {
        var out = AttributedString(text + " ")
        var run = AttributedString(link)
        run.link = destination
        out.append(run)
        return out
    }

    // MARK: - Notifications

    private var notificationRow: RunBannerSettingsRow {
        RunBannerSettingsRow(notificationAuthorization,
                             isRequesting: requestOutstanding || askingForNotifications)
    }

    @ViewBuilder
    private var notificationValue: some View {
        switch notificationRow {
        case .unknown:
            EmptyView()
        case .turnOn, .asking:
            Button(i18n.t("settings.general.notifyTurnOn")) {
                Task { await askForNotifications() }
            }
            .disabled(notificationRow == .asking)
        case .answered(let isOn):
            Text(i18n.t(isOn ? "settings.general.notifyOn" : "settings.general.notifyOff"))
                .foregroundStyle(.secondary)
        }
    }

    private func refreshNotificationAuthorization() async {
        let system = SystemRunBannerSystem()
        notificationAuthorization = await system.authorization()
        requestOutstanding = system.isRequesting
    }

    /// The one thing the app may do: ask, while macOS has never been asked. No
    /// pre-alert here (that screen exists for the first analysis, where the
    /// request would otherwise arrive unexplained); the researcher has just asked
    /// for it. macOS prompts once; whatever the answer, the row then reports it.
    private func askForNotifications() async {
        guard !askingForNotifications else { return }
        askingForNotifications = true
        defer { askingForNotifications = false }
        _ = await SystemRunBannerSystem().requestAuthorization()
        await refreshNotificationAuthorization()
        askDidNotResolve = notificationAuthorization == .notDetermined
    }

    /// Opens Notifications settings for this app. The anchor is not documented
    /// by Apple; if it stops resolving, fall back to System Settings itself
    /// rather than to a button that does nothing (the same fallback
    /// `MCPAgentsSettingsView.openFilesAndFolders` uses).
    static func openNotificationSettings() {
        let id = Bundle.main.bundleIdentifier ?? "app.bristlenose"
        let pane = URL(string: "x-apple.systempreferences:com.apple.Notifications-Settings.extension?id=\(id)")!
        if !NSWorkspace.shared.open(pane) {
            NSWorkspace.shared.open(URL(string: "x-apple.systempreferences:")!)
        }
    }

    // MARK: - The control

    /// A pop-up button rather than a bare "Choose…" — it shows the current
    /// folder with its real Finder icon, and it gives the reset a home without
    /// a second button competing for the row.
    private var folderMenu: some View {
        Menu {
            Button(i18n.t("settings.general.chooseOther")) { chooseFolder() }
            Divider()
            Button(i18n.t("settings.general.useLastLocation")) {
                ProjectFolderDefaults.clearConfigured()
                refresh()
            }
            .disabled(configured == .notSet)
        } label: {
            menuLabel
        }
        // A floor and a ceiling, not a width. Our own words fit whole: "Last
        // location used" is 37 characters in Russian, and was cut at the old
        // fixed 240 pt. A folder name is the researcher's data, so past 360 pt
        // it middle-truncates (menuLabel) rather than stretching the row.
        .frame(minWidth: 240, maxWidth: 360, alignment: .trailing)
    }

    @ViewBuilder
    private var menuLabel: some View {
        switch configured {
        case .notSet:
            Text(i18n.t("settings.general.lastLocationUsed"))
        case .resolved(let url):
            HStack(spacing: 5) {
                // The real Finder icon, not an SF Symbol: this is one specific
                // folder, not the concept of a folder — and a custom folder icon
                // is how the researcher recognises it at a glance.
                Image(nsImage: folderIcon(for: url))
                Text(url.lastPathComponent)
                    .lineLimit(1)
                    .truncationMode(.middle)
            }
        case .unavailable(let name, _):
            HStack(spacing: 5) {
                Image(systemName: "exclamationmark.triangle")
                Text(name)
                    .lineLimit(1)
                    .truncationMode(.middle)
            }
            .foregroundStyle(.secondary)
        }
    }

    private func folderIcon(for url: URL) -> NSImage {
        let icon = NSWorkspace.shared.icon(forFile: url.path)
        icon.size = NSSize(width: 16, height: 16)
        return icon
    }

    // MARK: - The second line

    /// Whichever fact matters in the current state — where the folder is, or
    /// why it can't be reached. `nil` while nothing is configured: the popup
    /// says "Last location used", and the row needs no gloss on that.
    private var explanation: String? {
        switch configured {
        case .notSet:
            return nil

        case .resolved(let url):
            // Finder's own abbreviation. `UserHome`, not `NSHomeDirectory()`,
            // which under App Sandbox is the container and never matches.
            let path = UserHome.abbreviate(url.path)
            // Attribution, never a warning: a project folder inside the client's
            // Dropbox or SharePoint tree is the intended setup. Naming the
            // provider is settled (owner, 22 Oct 2026): it is context the
            // researcher uses, and nothing goes past the name
            // (`docs/design-cloud-files.md` § The rule).
            guard let provider = ProjectIndex.cloudProviderLabel(for: url.path) else {
                return path
            }
            return "\(path) — \(i18n.t("settings.general.inProvider", ["provider": provider]))"

        case .unavailable(_, let reason):
            let cause: String
            switch reason {
            case .volumeOffline(let volume):
                // Name the volume. "On Iona, which isn't connected" is
                // actionable; "unavailable" sends the researcher hunting.
                cause = i18n.t("settings.general.volumeOffline", ["volume": volume])
            case .missing:
                cause = i18n.t("settings.general.folderDeleted")
            }
            return "\(cause) \(i18n.t("settings.general.fallbackNote"))"
        }
    }

    // MARK: - Actions

    /// The pick is what mints the security-scoped bookmark, which is why this is
    /// an `NSOpenPanel` and not a text field: a typed path grants nothing under
    /// App Sandbox, and a folder we hold no grant for can only ever be
    /// pre-navigated to, never acted on.
    private func chooseFolder() {
        let panel = NSOpenPanel()
        panel.canChooseDirectories = true
        panel.canChooseFiles = false
        panel.allowsMultipleSelection = false
        panel.canCreateDirectories = true
        panel.prompt = i18n.t("settings.general.choosePrompt")
        panel.message = i18n.t("settings.general.chooseMessage")
        // Never `/` or `/Volumes` (R44). The panel holds its delegate weakly, so the handler below
        // keeps it alive for as long as the panel is open.
        let delegate = SaneFolderPanelDelegate()
        panel.delegate = delegate
        if case .resolved(let current) = configured {
            panel.directoryURL = current
        } else {
            panel.directoryURL = ProjectFolderDefaults.suggestedDirectory()
        }

        // Under App Sandbox the panel is hosted out-of-process by the powerbox —
        // the one place appearance inheritance crosses a process boundary — so
        // it is stated rather than trusted. `PanelHost.window` is the canonical
        // host resolution; bare `NSApp.keyWindow` can be nil here.
        let host = PanelHost.window
        panel.adoptHostAppearance(host)

        let handler: (NSApplication.ModalResponse) -> Void = { response in
            withExtendedLifetime(delegate) {}
            guard response == .OK, let url = panel.url else { return }
            ProjectFolderDefaults.setConfigured(url)
            refresh()
        }
        if let host {
            panel.beginSheetModal(for: host, completionHandler: handler)
        } else {
            panel.begin(completionHandler: handler)
        }
    }

    private func refresh() {
        configured = ProjectFolderDefaults.configured()
    }
}
