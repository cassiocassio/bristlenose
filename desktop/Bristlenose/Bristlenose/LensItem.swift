import Foundation

/// One row in the sidebar "lens" rail (spec §3.1, §5). The rail relocates the
/// former toolbar tab Picker into the top of the project sidebar; each lens
/// fires the same `switchToTab` bridge call the Picker did.
///
/// `LensItem.all` is the single source of the lens→Tab→icon mapping — the one
/// silent-regression seam this change introduces (spec §6.4). It's a pure value
/// type (no SwiftUI), mirroring `ProjectSubtitle.resolve`, so it's unit-testable
/// in `LensItemTests`. "lens" is a code-internal term; the product says "tabs"
/// (spec §6.5).
struct LensItem: Identifiable {
    let tab: Tab
    /// SF Symbol per spec §5 (settled icon set).
    let systemImage: String

    var id: String { tab.rawValue }

    /// Full sidebar label — the rail has the width, so it shows "Codebook" not
    /// the toolbar Picker's short "Codes". Reuses `Tab.fullLocalizedLabel` so the
    /// i18n fallback chain lives in one place.
    @MainActor func label(_ i18n: I18n) -> String {
        tab.fullLocalizedLabel(i18n)
    }

    /// The lenses, in sidebar order. Icons per spec §5 (settled).
    ///
    /// Codebook v2 was a second row here in DEBUG while it was built; it
    /// became the only Codebook lens on 31 Aug 2026 and took `tag` back from
    /// the temporary `tag.square` that distinguished the two.
    ///
    /// Discussion goes last of the shipping lenses, after Signals, so the five
    /// older lenses keep ⌘1–⌘5 and it takes ⌘6 (`questionmark.bubble`, chosen
    /// 3 Oct 2026). It was a flagged preview row until it shipped for beta the
    /// same day.
    ///
    /// The rail with no project to ask about — the shipping lenses, without
    /// Screens. Whether Screens is drawn follows the Read shared screens
    /// preference (`lenses(screens:)`), so a caller with a window reads that
    /// instead.
    static var all: [LensItem] {
        lenses(screens: false)
    }

    /// The lenses a window can USE, as opposed to the rows it draws: Screens
    /// only while the Read shared screens preference is on AND the window's
    /// project has something to show there (`ScreenReadingProgress.isAvailable`,
    /// mirrored per window onto `BridgeHandler.screensLensAvailable`). Where a
    /// window may land, restore or replay a lens. Pure, so both inputs are
    /// testable without writing anyone's defaults.
    ///
    /// The rows drawn are `lenses(screens: screenText)`: the Screens row stays
    /// on the rail, dimmed by `withheld`, on a project with nothing to show, so
    /// switching between projects with and without screens never moves the
    /// project list under it (owner, 30 Nov 2026).
    static func rail(screenText: Bool, screensAvailable: Bool, notebook: Bool = false) -> [LensItem] {
        lenses(screens: screenText && screensAvailable, notebook: notebook)
    }

    /// The rows drawn but not usable: Screens, while the preference puts it on
    /// the rail and the project has no shared screens to show. Dimmed like a
    /// lens a run withholds (`LensReadiness`), and unioned with that set by the
    /// caller.
    static func withheld(screenText: Bool, screensAvailable: Bool) -> Set<Tab> {
        screenText && !screensAvailable ? [.screens] : []
    }

    /// The rail with or without the Screens row — pure, so both states are
    /// testable. Screens goes after Discussion, so every shipping lens keeps its
    /// number and it takes ⌘7 (`macwindow.on.rectangle`: the windows and pages
    /// a participant shared).
    /// The Notebook row (`BristlenoseFlags.notebookLens`; on, on the notebook-lens branch) goes last,
    /// after Screens, so no shipping lens's ⌘-number moves when it appears.
    static func lenses(screens: Bool, notebook: Bool = false) -> [LensItem] {
        var lenses: [LensItem] = [
            LensItem(tab: .project,    systemImage: "target"),
            LensItem(tab: .sessions,   systemImage: "person.2"),
            LensItem(tab: .quotes,     systemImage: "text.quote"),
            LensItem(tab: .codebook,   systemImage: "tag"),
            LensItem(tab: .signals,    systemImage: "square.grid.3x3"),
            LensItem(tab: .discussion, systemImage: "questionmark.bubble"),
        ]
        if screens {
            lenses.append(LensItem(tab: .screens, systemImage: "macwindow.on.rectangle"))
        }
        if notebook {
            lenses.append(LensItem(tab: .notebook, systemImage: "text.book.closed"))
        }
        return lenses
    }

    /// Icon for `tab`, resolved from `all` so every surface that shows a lens
    /// glyph reads the *same* settled set — the sidebar rail and the View menu's
    /// ⌘-number items can't drift apart. Read with Screens on, so a remembered
    /// Screens lens never draws a placeholder circle with Read shared screens
    /// off. That set covers every `Tab` case (pinned by
    /// `LensItemTests`), so the fallback is unreachable; it exists only to keep
    /// the return non-optional at call sites.
    static func systemImage(for tab: Tab) -> String {
        lenses(screens: true, notebook: true).first { $0.tab == tab }?.systemImage ?? "circle"
    }
}
