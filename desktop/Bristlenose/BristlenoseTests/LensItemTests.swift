import Foundation
import Testing
@testable import Bristlenose

/// Pins `LensItem.all` — the lens→Tab→icon mapping that the sidebar lens rail
/// introduces (spec §6.4, "the single silent-regression seam this change
/// introduces"). The lens→Tab *identity* is already covered by `TabTests`; this
/// suite tests what's genuinely new: the array's completeness, its sidebar order,
/// and the §5 icon assignments. A dropped row or a typo'd icon is a silent visual
/// regression these assertions catch.
@Suite struct LensItemTests {
    /// The shipping rail, in order. Discussion is last, so the five older
    /// lenses keep ⌘1–⌘5 and it takes ⌘6.
    ///
    /// Read through `lenses(screens:)`, so the assertion is about the list and
    /// not about any machine's preference or any project's screens.
    @Test func shippingRail_hasOneRowPerLens_inSidebarOrder() {
        #expect(LensItem.lenses(screens: false).map(\.tab) == [
            .project, .sessions, .quotes, .codebook, .signals, .discussion,
        ])
    }

    /// Screens adds exactly one row, last — so every shipping lens keeps its
    /// number and Screens takes ⌘7.
    @Test func screens_appendsScreensLast() {
        #expect(LensItem.lenses(screens: true).map(\.tab) == [
            .project, .sessions, .quotes, .codebook, .signals, .discussion, .screens,
        ])
        #expect(LensItem.lenses(screens: true).firstIndex { $0.tab == .screens } == 6)
    }

    /// A window can USE Screens only while the preference is on AND its
    /// project has shared screens to show — either missing, and it is no
    /// landing, restore or replay target.
    @Test func rail_followsThePreferenceAndTheProjectsScreens() {
        func hasScreens(_ on: Bool, _ available: Bool) -> Bool {
            LensItem.rail(screenText: on, screensAvailable: available).contains { $0.tab == .screens }
        }
        #expect(hasScreens(true, true))
        #expect(!hasScreens(true, false), "a project with no shared screens offered the lens")
        #expect(!hasScreens(false, true), "the lens outlived Read shared screens off")
        #expect(!hasScreens(false, false))
        #expect(LensItem.rail(screenText: true, screensAvailable: true).firstIndex { $0.tab == .screens } == 6)
    }

    /// The rows drawn depend on the preference alone, so switching between a
    /// project with shared screens and one without never changes the row count
    /// (the project list under the rail used to jump by a row). The project's
    /// screens decide only whether the Screens row is dimmed.
    @Test func withheld_dimsScreensWithoutMovingTheRows() {
        #expect(LensItem.withheld(screenText: true, screensAvailable: false) == [.screens],
                "a project with no shared screens left the Screens row lit")
        #expect(LensItem.withheld(screenText: true, screensAvailable: true).isEmpty)
        // With reading off there is no row to dim.
        #expect(LensItem.withheld(screenText: false, screensAvailable: false).isEmpty)
        #expect(LensItem.withheld(screenText: false, screensAvailable: true).isEmpty)
        // Every row drawn is either usable or dimmed, never both, never neither.
        for on in [true, false] {
            for available in [true, false] {
                let drawn = Set(LensItem.lenses(screens: on).map(\.tab))
                let usable = Set(LensItem.rail(screenText: on, screensAvailable: available).map(\.tab))
                let dimmed = LensItem.withheld(screenText: on, screensAvailable: available)
                #expect(usable.isDisjoint(with: dimmed))
                #expect(usable.union(dimmed) == drawn, "on=\(on) available=\(available)")
            }
        }
    }

    /// With no project to ask about, the rail has no Screens row — whatever
    /// any preference says.
    @Test func all_isTheShippingRail() {
        #expect(LensItem.all.map(\.tab) == LensItem.lenses(screens: false).map(\.tab))
    }

    /// Every shipping tab has exactly one row; with Screens and the Notebook on,
    /// every tab.
    @Test func rails_coverEveryTabExactlyOnce() {
        let shipping = LensItem.lenses(screens: false).map(\.tab)
        for tab in Tab.allCases where tab != .screens && tab != .notebook {
            #expect(shipping.filter { $0 == tab }.count == 1)
        }
        #expect(!shipping.contains(.screens))
        #expect(!shipping.contains(.notebook))
        let every = LensItem.lenses(screens: true, notebook: true).map(\.tab)
        for tab in Tab.allCases {
            #expect(every.filter { $0 == tab }.count == 1)
        }
    }

    /// The Notebook lens (in progress) is on by default on its branch and can be
    /// switched off; when on it goes last, so no shipping lens's ⌘-number moves.
    @Test func notebook_isOnByDefaultOnItsBranch_switchableOff_andLast() {
        let defaults = UserDefaults(suiteName: "notebook-flag-\(UUID().uuidString)")!
        #expect(BristlenoseFlags.notebookLens(defaults) == true)
        defaults.set(false, forKey: BristlenoseFlags.notebookLensKey)
        #expect(BristlenoseFlags.notebookLens(defaults) == false)
        #expect(!LensItem.all.map(\.tab).contains(.notebook))
        let off = LensItem.lenses(screens: true).map(\.tab)
        let on = LensItem.lenses(screens: true, notebook: true).map(\.tab)
        #expect(on.last == .notebook)
        #expect(Array(on.dropLast()) == off)
        #expect(LensItem.rail(screenText: false, screensAvailable: false, notebook: true).last?.tab == .notebook)
        #expect(LensItem.systemImage(for: .notebook) == "text.book.closed")
    }

    /// The icon resolves whatever the rail says — a remembered Screens lens
    /// must not draw a placeholder circle on a project without it.
    @Test func screensIcon_resolvesOffTheRail() {
        #expect(LensItem.systemImage(for: .screens) == "macwindow.on.rectangle")
    }

    /// The codebook route resolves, and a retired sibling does not resurrect.
    ///
    /// This guarded a prefix hazard: `/report/codebook-v2` has
    /// `/report/codebook` as a prefix, so the shorter test had to come second
    /// or it swallowed every v2 route silently. Both the route and the hazard
    /// retired with the v2 lens on 31 Aug 2026; the rule they taught is
    /// recorded in `Tab.from(path:)` for the next sibling that shares a prefix.
    @Test func from_resolvesTheCodebookRoute() {
        #expect(Tab.from(path: "/report/codebook/") == .codebook)
        #expect(Tab.from(path: "/report/codebook") == .codebook)
    }

    @Test func icons_matchSpecSection5() {
        let icons = Dictionary(uniqueKeysWithValues: LensItem.lenses(screens: true).map { ($0.tab, $0.systemImage) })
        #expect(icons[.project] == "target")
        #expect(icons[.sessions] == "person.2")
        #expect(icons[.quotes] == "text.quote")
        #expect(icons[.codebook] == "tag")
        #expect(icons[.signals] == "square.grid.3x3")
        #expect(icons[.discussion] == "questionmark.bubble")
        #expect(LensItem.systemImage(for: .discussion) == "questionmark.bubble")
        #expect(icons[.screens] == "macwindow.on.rectangle")
    }

    @Test func ids_areUnique() {
        let ids = LensItem.lenses(screens: true).map(\.id)
        #expect(Set(ids).count == ids.count)
    }
}
