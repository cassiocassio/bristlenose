import AppKit
import SwiftUI

/// The About window: only what you can't get elsewhere in the app.
///
/// Icon, name, one version line, and the copyright with the licence. Help,
/// Release Notes, Acknowledgements and Send Feedback live in the Help menu,
/// where Mac users look for them, so none of them is repeated here. The build
/// sits behind a click on the version line, as About This Mac's version line
/// and the login window's clock do: each click moves it on, version → build →
/// commit and date → version, round and round. An Option-click on the icon
/// shows the photographic bristlenose from the icon research, and a click
/// brings the icon back.
///
/// The system primitive is AppKit's standard About panel
/// (`orderFrontStandardAboutPanel`); we depart because its layout is fixed:
/// it cannot swap the version line on a click, show the egg, keep a link grey
/// until hovered, or hold a 3:2 shape. So this is the same kind of window, made
/// by hand: presented as an `NSPanel`, as the standard one is: it stays
/// out of the Window menu, and close is its only live title-bar button.
/// 3:2, 360 × 240 points, chosen on 5 Dec 2026.
/// Spec: `docs/mockups/about-window-directions.html` (direction D);
/// design: `docs/design-about-panel.md`.
@MainActor
final class AboutWindowPresenter: NSObject, NSWindowDelegate {
    static let shared = AboutWindowPresenter()

    static let contentSize = NSSize(width: 360, height: 240)

    private(set) var panel: NSPanel?   // read by the tests

    /// Brings the About window forward, making it the first time.
    func show(i18n: I18n) {
        if let panel {
            panel.makeKeyAndOrderFront(nil)
            return
        }
        let panel = NSPanel(
            contentRect: NSRect(origin: .zero, size: Self.contentSize),
            styleMask: [.titled, .closable, .fullSizeContentView],
            backing: .buffered,
            defer: false
        )
        panel.title = i18n.t("desktop.menu.app.about")
        panel.titleVisibility = .hidden
        panel.titlebarAppearsTransparent = true
        panel.isMovableByWindowBackground = true
        panel.hidesOnDeactivate = false
        panel.isReleasedWhenClosed = false
        panel.delegate = self
        panel.contentViewController = NSHostingController(
            rootView: AboutView(facts: .current, i18n: i18n)
        )
        panel.setContentSize(Self.contentSize)
        panel.center()
        self.panel = panel
        panel.makeKeyAndOrderFront(nil)
    }

    /// A closed About window is let go, so the next one opens fresh:
    /// version line back at the version, icon back to the icon.
    func windowWillClose(_ notification: Notification) {
        panel?.delegate = nil
        panel = nil
    }
}

// MARK: - What the window says

/// Which fact the version line shows. Each click moves it on, round and
/// round, as About This Mac's version line does.
enum AboutVersionLine: Equatable, CaseIterable {
    case version, build, commit

    var next: AboutVersionLine {
        switch self {
        case .version: return .build
        case .build: return .commit
        case .commit: return .version
        }
    }
}

/// The facts the About window shows, read once from the bundle and the build.
struct AboutFacts: Equatable {
    var version: String
    var build: String
    var channel: DistributionChannel
    /// The Xcode configuration, shown in place of a channel on a debug build.
    var configuration: String
    /// Short SHA, `-dirty` when the tree had uncommitted changes.
    var commit: String
    /// ISO 8601, as `generate-build-info.sh` writes it.
    var buildDate: String
    var copyright: String

    static var current: AboutFacts {
        let info = BuildInfo.current
        return AboutFacts(
            version: info.appVersion,
            build: info.buildNumber,
            channel: .current,
            configuration: info.configuration,
            commit: info.gitSHA,
            buildDate: info.buildDate,
            copyright: Bundle.main.infoDictionary?["NSHumanReadableCopyright"] as? String ?? ""
        )
    }

    /// How this copy was installed. "App Store" and "TestFlight" are Apple's
    /// names and stay as they are in every language; a TestFlight build reads
    /// "App Store" (they are one channel to the app, and the build number tells
    /// them apart). A debug build shows its configuration, for developers only.
    @MainActor func channelLabel(_ i18n: I18n) -> String {
        switch channel {
        case .appStoreOrTestFlight: return "App Store"
        case .developerID: return i18n.t("desktop.about.directDownload")
        case .debug: return configuration
        }
    }

    @MainActor func line(_ state: AboutVersionLine, i18n: I18n) -> String {
        switch state {
        case .version:
            return i18n.t("desktop.about.version", ["version": version])
        case .build:
            return i18n.t("desktop.about.build", ["build": build]) + " · " + channelLabel(i18n)
        case .commit:
            guard let date = Self.formattedDate(buildDate, locale: i18n.locale) else { return commit }
            return commit + " · " + date
        }
    }

    /// VoiceOver hears every fact at once, so nothing is hidden behind a click.
    @MainActor func accessibilitySummary(_ i18n: I18n) -> String {
        [line(.version, i18n: i18n), line(.build, i18n: i18n), line(.commit, i18n: i18n)]
            .joined(separator: ", ")
    }

    static func formattedDate(_ iso: String, locale: String) -> String? {
        guard let date = ISO8601DateFormatter().date(from: iso) else { return nil }
        let f = DateFormatter()
        f.locale = GetInfoFormat.formatLocale(locale)
        f.dateStyle = .medium
        f.timeStyle = .none
        return f.string(from: date)
    }

    /// Where the licence link goes: the repository, which holds the licence
    /// and the code. People who want the source follow it from here.
    static let licenceURL = URL(string: "https://github.com/cassiocassio/bristlenose")!
}

// MARK: - The view

struct AboutView: View {
    let facts: AboutFacts
    @ObservedObject var i18n: I18n

    @State private var line: AboutVersionLine = .version
    @State private var showsEgg = false
    @State private var hoversLicence = false
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    /// The icon is drawn on a 100-point canvas; its tile is 80.5% of that
    /// (412 of 512 px in the macOS render, measured 5 Dec 2026).
    private static let iconSize: CGFloat = 100
    private static let tileInset: CGFloat = iconSize * 50 / 512

    var body: some View {
        VStack(spacing: 0) {
            icon
                .padding(.bottom, 8)
            Text(verbatim: "Bristlenose")
                .font(.title3.weight(.bold))
            versionLine
                .padding(.top, 2)
            footer
                .padding(.top, 14)
        }
        // Optical centre: a little above the geometric one. The block is
        // centred in the window and lifted by half this padding (owner,
        // 5 Dec 2026: pushed down by a top inset, it read too low).
        .padding(.bottom, 12)
        .frame(width: AboutWindowPresenter.contentSize.width,
               height: AboutWindowPresenter.contentSize.height)
    }

    private var icon: some View {
        let tile = Self.iconSize - 2 * Self.tileInset
        return Image(nsImage: NSApp.applicationIconImage)
            .resizable()
            .frame(width: Self.iconSize, height: Self.iconSize)
            .overlay {
                Image("AboutEgg")
                    .resizable()
                    .aspectRatio(contentMode: .fill)
                    .frame(width: tile, height: tile)
                    .clipShape(RoundedRectangle(cornerRadius: tile * 0.225, style: .continuous))
                    .opacity(showsEgg ? 1 : 0)
            }
            .contentShape(Rectangle())
            .onTapGesture {
                // Option-click shows the fish; any click while it shows puts
                // the icon back. A plain click on the icon does nothing.
                let option = NSEvent.modifierFlags.contains(.option)
                guard option || showsEgg else { return }
                withAnimation(reduceMotion ? nil : .easeInOut(duration: 0.35)) {
                    showsEgg.toggle()
                }
            }
            .accessibilityHidden(true)
    }

    private var versionLine: some View {
        Text(verbatim: facts.line(line, i18n: i18n))
            .font(.callout)
            .monospacedDigit()
            .foregroundStyle(.secondary)
            .contentShape(Rectangle())
            .onTapGesture {
                line = line.next
            }
            .accessibilityElement(children: .ignore)
            .accessibilityLabel(facts.accessibilitySummary(i18n))
    }

    private var footer: some View {
        HStack(spacing: 4) {
            Text(verbatim: facts.copyright)
            Text(verbatim: "·")
            Button {
                NSWorkspace.shared.open(AboutFacts.licenceURL)
            } label: {
                // A licence name, never translated.
                Text(verbatim: "AGPL-3.0")
                    .foregroundStyle(hoversLicence ? AnyShapeStyle(.link) : AnyShapeStyle(.secondary))
            }
            .buttonStyle(.plain)
            .onHover { inside in
                hoversLicence = inside
                if inside { NSCursor.pointingHand.push() } else { NSCursor.pop() }
            }
            .accessibilityAddTraits(.isLink)
            .help(AboutFacts.licenceURL.absoluteString)
        }
        // Same size as the version line (owner, 5 Dec 2026).
        .font(.callout)
        .foregroundStyle(.secondary)
        .lineLimit(1)
        .fixedSize()
    }
}
