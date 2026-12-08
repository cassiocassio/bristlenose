import SwiftUI

/// The "lens" rail — the mode rows above the project List that relocate the
/// former toolbar tab Picker into the sidebar (spec §2, §3.1, §5).
///
/// IMPORTANT — this is deliberately a `VStack` of `Button`s, NOT a `List`/`Form`.
/// `SidebarDeselectMonitor` (empty-click deselect) locates the project list by
/// "the first NSTableView in the window". A `List`/`Form` here would inject a
/// *second* `NSTableView` above the project one and silently break it. Keep this
/// Button/VStack-based. (A second helper, `ContentView.focusProjectsList`, shared
/// this constraint until it was removed on 28 Jul 2026 with the Move Focus to
/// Projects menu item — the constraint still stands on the monitor alone.)
struct LensRail: View {
    @ObservedObject var bridgeHandler: BridgeHandler
    @ObservedObject var i18n: I18n
    /// Dimmed until a project is selected + ready — mirrors the former Picker's
    /// `.disabled(selectedProject == nil || !bridgeHandler.isReady)`. The dimming
    /// *is* the "pick a project first" teaching (spec §3.1).
    let isEnabled: Bool
    /// The rows to draw — `ContentView`'s, so Screens stays on the rail while
    /// Read shared screens is on, whatever the project.
    let lenses: [LensItem]
    /// Rows drawn but not usable: what a run withholds, and Screens on a
    /// project with no shared screens to show.
    let dimmed: Set<Tab>

    var body: some View {
        VStack(spacing: 1) {
            ForEach(lenses) { item in
                LensRow(bridgeHandler: bridgeHandler, i18n: i18n, item: item,
                        isDimmed: dimmed.contains(item.tab))
            }
        }
        .disabled(!isEnabled)
    }
}

/// One lens row. Active iff `bridgeHandler.activeTab == item.tab` (nil→`.project`,
/// matching the former toolbar Picker's tab binding). Renders deliberately
/// lighter than a project row — accent-tinted symbol + medium-weight label + a subtle
/// selection capsule ("toolbar-toggle language", spec §3.1).
///
/// Active-state is *derived* from `bridgeHandler.activeTab`, not held in a
/// separate `@State`: an in-report link-nav updates the route (→ `activeTab`)
/// but would not touch a separate `@State`, so deriving keeps the lit lens
/// truthful. `@ObservedObject` is required so the row re-tints on route change.
private struct LensRow: View {
    @ObservedObject var bridgeHandler: BridgeHandler
    @ObservedObject var i18n: I18n
    let item: LensItem
    let isDimmed: Bool

    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    /// The Notebook row's gulp (`Gulp.swift`), when something is added.
    @State private var gulp = GulpTriggers()

    private var isActive: Bool {
        (bridgeHandler.activeTab ?? .project) == item.tab
    }

    private var isNotebook: Bool { item.tab == .notebook }

    var body: some View {
        Button {
            bridgeHandler.activateLens(item.tab)
        } label: {
            Label {
                Text(item.label(i18n))
                    .fontWeight(isActive ? .medium : .regular)
                    .overlay(alignment: .leading) {
                        if isNotebook {
                            Text(item.label(i18n))
                                .fontWeight(isActive ? .medium : .regular)
                                .foregroundStyle(.primary)
                                .gulpLit(trigger: gulp.lits)
                        }
                    }
            } icon: {
                Image(systemName: item.systemImage)
                    .foregroundStyle(isActive ? AnyShapeStyle(.tint) : AnyShapeStyle(.secondary))
                    .overlay {
                        if isNotebook {
                            Image(systemName: item.systemImage)
                                .foregroundStyle(.tint)
                                .gulpLit(trigger: gulp.lits)
                        }
                    }
            }
            .gulp(trigger: gulp.gulps, anchor: .leading)
            .frame(maxWidth: .infinity, alignment: .leading)
            .foregroundStyle(isActive ? AnyShapeStyle(.primary) : AnyShapeStyle(.secondary))
            .padding(.vertical, 4)
            .padding(.horizontal, 8)
            .background {
                RoundedRectangle(cornerRadius: 6, style: .continuous)
                    .fill(Color.accentColor.opacity(isActive ? 0.14 : 0))
            }
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        // A lens with nothing to show: yet, during a run (LensReadiness), or at
        // all, Screens on a project with no shared screens.
        .disabled(isDimmed)
        .accessibilityAddTraits(isActive ? [.isSelected] : [])
        // Something from another lens went into the notebook (`notebook-added`):
        // one gulp, so the researcher sees where it went. Not while the row is
        // active: they are already looking at the notebook.
        .onChange(of: bridgeHandler.notebookAddedCount) { _, _ in
            guard isNotebook else { return }
            gulp.fire(Gulp.play(isActive: isActive, reduceMotion: reduceMotion))
        }
    }
}
