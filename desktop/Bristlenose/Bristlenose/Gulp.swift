import SwiftUI

/// Gulp: a destination acknowledges what was just put in it, with one small
/// grow-and-settle, so the eye sees where the thing went. The native twin of
/// the web's `atoms/gulp.css` (`--bn-gulp-*` tokens in
/// `bristlenose/theme/tokens.css`); the numbers are one set, pinned by
/// `tests/test_gulp.py`. "Gulp", chosen by the owner on 8 Dec 2026 in
/// `docs/mockups/notebook-pulse-lab.html`. First user: the Notebook row on the
/// lens rail (`LensRail.swift`) when something is added to the notebook.
///
/// To use it on any view:
/// 1. Keep a `GulpTriggers` in `@State`, and on each success call
///    `triggers.fire(Gulp.play(isActive:reduceMotion:))`.
/// 2. Put `.gulp(trigger: triggers.gulps)` on the view that grows.
/// 3. For Reduce Motion, lay a copy of the view in its lit style over it
///    (`.overlay`) with `.gulpLit(trigger: triggers.lits)`: the lift is a
///    crossfade of the system's own (vibrant) inks, not a colour computed here.
enum Gulp {
    static let scale: CGFloat = 1.06
    static let duration: Double = 0.220
    /// Where the scale peaks, as a share of the duration.
    static let peak: Double = 0.30
    static let litDuration: Double = 0.300
    /// How far the lit copy fades in at its peak.
    static let litMix: Double = 0.60
    /// `cubic-bezier(0, 0, 0.2, 1)`, the house standard enter (`design-motion.md` §6),
    /// on the way up and on the way down.
    static let curve = UnitCurve.bezier(startControlPoint: UnitPoint(x: 0, y: 0),
                                        endControlPoint: UnitPoint(x: 0.2, y: 1))

    /// What a destination plays for one acknowledgement.
    enum Play: Equatable {
        /// The grow-and-settle.
        case gulp
        /// Reduce Motion: nothing moves, the ink lifts and falls.
        case lit
    }

    /// The rule every destination follows: nothing while it is the one the
    /// researcher is looking at already (an active lens); otherwise the gulp,
    /// or under Reduce Motion the lift.
    static func play(isActive: Bool, reduceMotion: Bool) -> Play? {
        if isActive { return nil }
        return reduceMotion ? .lit : .gulp
    }
}

/// A destination's two triggers: one per kind, so switching Reduce Motion
/// changes neither and plays nothing by itself.
struct GulpTriggers: Equatable {
    private(set) var gulps = 0
    private(set) var lits = 0

    mutating func fire(_ play: Gulp.Play?) {
        switch play {
        case .gulp: gulps &+= 1
        case .lit: lits &+= 1
        case nil: break
        }
    }
}

extension View {
    /// Grow to `Gulp.scale` and settle, once each time `trigger` changes.
    /// `anchor` is the point it grows from: a row grows from its leading edge.
    func gulp(trigger: Int, anchor: UnitPoint = .center) -> some View {
        keyframeAnimator(initialValue: CGFloat(1), trigger: trigger) { view, scale in
            view.scaleEffect(scale, anchor: anchor)
        } keyframes: { _ in
            KeyframeTrack {
                LinearKeyframe(Gulp.scale, duration: Gulp.duration * Gulp.peak, timingCurve: Gulp.curve)
                LinearKeyframe(1, duration: Gulp.duration * (1 - Gulp.peak), timingCurve: Gulp.curve)
            }
        }
    }

    /// For a lit copy laid over a view: invisible at rest, fading in to
    /// `Gulp.litMix` and out once each time `trigger` changes. Hidden from
    /// VoiceOver (the view under it is read once) and from clicks.
    func gulpLit(trigger: Int) -> some View {
        keyframeAnimator(initialValue: 0.0, trigger: trigger) { view, lit in
            view.opacity(lit)
        } keyframes: { _ in
            KeyframeTrack {
                LinearKeyframe(Gulp.litMix, duration: Gulp.litDuration * Gulp.peak, timingCurve: Gulp.curve)
                LinearKeyframe(0, duration: Gulp.litDuration * (1 - Gulp.peak), timingCurve: Gulp.curve)
            }
        }
        .accessibilityHidden(true)
        .allowsHitTesting(false)
    }
}
