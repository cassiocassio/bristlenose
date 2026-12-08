import Testing
@testable import Bristlenose

/// The gulp's rule (`Gulp.swift`), which every native destination follows: a
/// destination already in view does nothing; otherwise one gulp, or under
/// Reduce Motion one lift, and never both (review, 8 Dec 2026: the lens row's
/// rule was untested).
struct GulpTests {

    @Test func anActiveDestinationPlaysNothing() {
        #expect(Gulp.play(isActive: true, reduceMotion: false) == nil)
        #expect(Gulp.play(isActive: true, reduceMotion: true) == nil)
    }

    @Test func reduceMotionLiftsInsteadOfMoving() {
        #expect(Gulp.play(isActive: false, reduceMotion: false) == .gulp)
        #expect(Gulp.play(isActive: false, reduceMotion: true) == .lit)
    }

    /// Each play bumps only its own trigger, so the other modifier stays still,
    /// and nothing bumps neither.
    @Test func eachPlayFiresOnlyItsOwnTrigger() {
        var triggers = GulpTriggers()
        triggers.fire(.gulp)
        #expect(triggers.gulps == 1 && triggers.lits == 0)
        triggers.fire(.lit)
        #expect(triggers.gulps == 1 && triggers.lits == 1)
        triggers.fire(nil)
        #expect(triggers.gulps == 1 && triggers.lits == 1)
    }
}
