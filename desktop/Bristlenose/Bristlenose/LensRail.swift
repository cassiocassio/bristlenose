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
    /// Bumped once per gulp (`EatenPulse`): the scale's, or under Reduce
    /// Motion the highlight's. Two counters, so switching Reduce Motion plays
    /// nothing by itself.
    @State private var gulps = 0
    @State private var highlights = 0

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
                                .modifier(EatenHighlight(trigger: highlights))
                        }
                    }
            } icon: {
                Image(systemName: item.systemImage)
                    .foregroundStyle(isActive ? AnyShapeStyle(.tint) : AnyShapeStyle(.secondary))
                    .overlay {
                        if isNotebook {
                            Image(systemName: item.systemImage)
                                .foregroundStyle(.tint)
                                .modifier(EatenHighlight(trigger: highlights))
                        }
                    }
            }
            .keyframeAnimator(initialValue: CGFloat(1), trigger: gulps) { label, scale in
                label.scaleEffect(scale, anchor: .leading)
            } keyframes: { _ in
                KeyframeTrack {
                    LinearKeyframe(EatenPulse.scale, duration: EatenPulse.duration * EatenPulse.peak,
                                   timingCurve: EatenPulse.curve)
                    LinearKeyframe(1, duration: EatenPulse.duration * (1 - EatenPulse.peak),
                                   timingCurve: EatenPulse.curve)
                }
            }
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
            guard isNotebook, !isActive else { return }
            if reduceMotion { highlights &+= 1 } else { gulps &+= 1 }
        }
    }
}

/// The Notebook row's gulp when something is added to the notebook: grow to
/// the scale by 30 % of the time and settle, both on the house standard enter
/// curve. Under Reduce Motion nothing moves: the icon and label lift toward
/// the active row's colours and back. "Gulp", chosen by the owner on 8 Dec 2026
/// in `docs/mockups/notebook-pulse-lab.html`; the web tab plays the same
/// numbers (`--bn-eaten-*` in `bristlenose/theme/tokens.css`), and
/// `tests/test_notebook_pulse_parity.py` holds the two together.
enum EatenPulse {
    static let scale: CGFloat = 1.06
    static let duration: Double = 0.220
    static let peak: Double = 0.30
    static let highlightDuration: Double = 0.300
    static let highlightMix: Double = 0.60
    /// `cubic-bezier(0, 0, 0.2, 1)`, the house standard enter (`design-motion.md` §6).
    static let curve = UnitCurve.bezier(startControlPoint: UnitPoint(x: 0, y: 0),
                                        endControlPoint: UnitPoint(x: 0.2, y: 1))
}

/// The Reduce Motion highlight: a copy of the row's icon or label in its lit
/// colours, faded in to `highlightMix` and out again over the row. A copy, so
/// the lift is a crossfade of the system's own (vibrant) inks, not a colour
/// computed here. Hidden from VoiceOver, which reads the row once.
private struct EatenHighlight: ViewModifier {
    let trigger: Int

    func body(content: Content) -> some View {
        content
            .keyframeAnimator(initialValue: 0.0, trigger: trigger) { copy, lit in
                copy.opacity(lit)
            } keyframes: { _ in
                KeyframeTrack {
                    LinearKeyframe(EatenPulse.highlightMix,
                                   duration: EatenPulse.highlightDuration * EatenPulse.peak,
                                   timingCurve: EatenPulse.curve)
                    LinearKeyframe(0, duration: EatenPulse.highlightDuration * (1 - EatenPulse.peak),
                                   timingCurve: EatenPulse.curve)
                }
            }
            .accessibilityHidden(true)
            .allowsHitTesting(false)
    }
}
