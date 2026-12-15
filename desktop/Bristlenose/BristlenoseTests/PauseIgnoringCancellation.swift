import Foundation

/// A pause that a cancelled task cannot cut short, and that holds no thread while it waits.
///
/// A fake standing in for a call that never notices cancellation (a hung read, a held remove, a
/// system request that ignores cancel) must not loop on `try? await Task.sleep`: once its task is
/// cancelled every sleep throws at once, and the loop spins a thread of the cooperative pool until
/// the test lets it go. A CI runner has three such threads. On 15 Dec 2026, in a 3-CPU guest, two
/// spinning fakes and one blocked wait took all three for 70 s, and about 25 unrelated tests ran
/// out of time together (`desktop/gotchas.md`, the cooperative-pool entry).
func pauseIgnoringCancellation(milliseconds: Int) async {
    await withCheckedContinuation { (resume: CheckedContinuation<Void, Never>) in
        DispatchQueue.global().asyncAfter(deadline: .now() + .milliseconds(milliseconds)) {
            resume.resume()
        }
    }
}

/// Waits for a semaphore off the cooperative pool, so a test waiting on a gate does not take one of
/// the pool's few threads while the work that will signal it may need that thread to start.
func waitOffThePool(_ semaphore: DispatchSemaphore) async {
    await withCheckedContinuation { (resume: CheckedContinuation<Void, Never>) in
        DispatchQueue.global().async { semaphore.wait(); resume.resume() }
    }
}
