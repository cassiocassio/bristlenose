import AppKit
import Foundation
import Security
import StoreKit
import StoreKitTest
import Testing

@testable import Bristlenose

// The early-adopter rule against StoreKit's own local test store, with no App
// Store Connect and no real money. `SubscriptionAccessTests` proves the date
// arithmetic on hand-built histories; this suite proves the other half: that
// what `SubscriptionStore.history()` reads from `Transaction.all` after real
// (local) purchases, renewals, lapses and refunds is the history the rule
// expects.
//
// Purchases are backdated with `PurchaseOption.purchaseDate(_:renewalBehavior:)`
// (StoreKitTest, macOS 14), which makes StoreKit generate the renewals up to
// now (`.renewUntilNow`) or stop after one period (`.cancelImmediately`). That
// is how a 30- or 90-day lapse is built in a test that runs in seconds. The
// product in `Bristlenose.storekit` starts with a one-week free trial.

// StoreKit's local test store answers only a team-signed test host: an unsigned one (CI=1,
// `CODE_SIGNING_ALLOWED=NO`, which is GitHub's Mac runner and the guest matrix) gets
// `.notEntitled` from every purchase. So this suite runs in a signed local run and is skipped,
// by name, in an unsigned one. Found red on both guests on 24 Nov 2026, two days after it landed.
enum StoreKitTestHost {
    /// Whether this test process carries a Team ID in its signature.
    static var isTeamSigned: Bool {
        var code: SecCode?
        guard SecCodeCopySelf([], &code) == errSecSuccess, let code else { return false }
        var staticCode: SecStaticCode?
        guard SecCodeCopyStaticCode(code, [], &staticCode) == errSecSuccess, let staticCode else {
            return false
        }
        var info: CFDictionary?
        guard SecCodeCopySigningInformation(staticCode, SecCSFlags(rawValue: kSecCSSigningInformation),
                                            &info) == errSecSuccess,
              let dict = info as? [String: Any] else { return false }
        return (dict[kSecCodeInfoTeamIdentifier as String] as? String)?.isEmpty == false
    }
}

// Out of the general suite since 29 Nov 2026 (owner). Not carry-over between cases, as first
// thought. On a Mac where a copy of app.bristlenose with an App Store receipt (the TestFlight
// install) is registered with LaunchServices, storekitagent resolves the bundle to the Sandbox
// store and drops every update the local test store sends ("No client for app.bristlenose in
// [XcodeTest]. Skipping." in the unified log). The store still takes the purchases, but
// `Transaction.all` reads a cache that never refreshes, so every case reads an empty history.
// Measured 30 Nov 2026: red with the copy registered, green with it unregistered
// (`lsregister -u`), red again re-registered. Each case stops on one line that says so
// (`requireTheStoreSyncs`).
//
// So the suite runs in a lane of its own, `desktop/scripts/test-storekit.sh` (build-all.sh
// step 1d, the App Store path): it unregisters those copies for the run, restarts
// storekitagent, sets BN_STOREKIT_LANE=1 for the switch below, and registers them again on
// exit. The general suite (test-swift.sh) skips it, because the maintainer's Mac keeps the
// TestFlight copy installed. The `.dmg` never reaches StoreKit (`SubscriptionStore.make` is
// nil off the App Store channel); its 30-day expiry is `AlphaBuildTests`. The date rule stays
// pinned by `SubscriptionAccessTests`.
@MainActor
@Suite("Early adopters against the local StoreKit test store", .serialized,
       .enabled(if: ProcessInfo.processInfo.environment["BN_STOREKIT_LANE"] == "1",
                "runs in desktop/scripts/test-storekit.sh, which unregisters the App Store/TestFlight copy that stops the test store syncing"),
       .enabled(if: StoreKitTestHost.isTeamSigned,
                "StoreKit's test store needs a team-signed host; this run is unsigned"))
struct EarlyAdopterStoreKitTests {

    private let id = SubscriptionAccess.monthlyProductID
    private let day: TimeInterval = 24 * 60 * 60
    private let session: SKTestSession

    init() throws {
        let file = URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent().deletingLastPathComponent()
            .appendingPathComponent("Bristlenose.storekit")
        session = try SKTestSession(contentsOf: file)
        session.disableDialogs = true
        session.resetToDefaultState()
        session.clearTransactions()
    }

    private func ago(_ days: Double) -> Date { Date().addingTimeInterval(-days * day) }

    /// Every case starts here: first prove the test store's purchases reach `Transaction.all`
    /// on this Mac, then start from an empty history.
    private func start() async throws {
        try await requireTheStoreSyncs()
        await clean()
    }

    /// StoreKit's test store keeps the transactions, but `Transaction.all` reads
    /// `storekitagent`'s per-app cache, which each test-store purchase refreshes through a
    /// sync push. When the agent drops that push (`No client for app.bristlenose in
    /// [XcodeTest]. Skipping.` in the unified log), the cache never changes and every case
    /// here reads an empty history: on 29 and 30 Nov 2026 that failed five or six cases at
    /// once, each looking like a store bug. So buy once, and stop the case on one line if
    /// the purchase never shows up.
    private func requireTheStoreSyncs() async throws {
        // Read once first. The first read after a case clears the store syncs the whole cache
        // ("initial" in the log), and a purchase made before it shows up even when every
        // update is being dropped: the probe passed in exactly that state until it read first.
        _ = await SubscriptionStore.history()
        let probe = try await session.buyProduct(identifier: id)
        let deadline = Date().addingTimeInterval(Self.syncBudget)
        var listed = false
        repeat {
            for await result in Transaction.all {
                if case .verified(let t) = result, t.id == probe.id { listed = true }
            }
            if listed { break }
            try? await Task.sleep(nanoseconds: 50_000_000)
        } while Date() < deadline
        try #require(listed, """
            StoreKit's test store took a purchase, but Transaction.all did not list it within \
            \(Self.syncBudget) s (it takes under 0.2 s when the store syncs). storekitagent is \
            most likely dropping the test store's updates for app.bristlenose: look for "No \
            client for app.bristlenose in [XcodeTest]" in log show --last 5m --predicate \
            'subsystem == "com.apple.storekit"'. Known cause (30 Nov 2026): a TestFlight or App \
            Store copy of app.bristlenose registered with LaunchServices; with it registered \
            the agent reports the bundle's server as Sandbox and drops the updates. \
            \(Self.receiptedCopies()) Run this suite with desktop/scripts/test-storekit.sh, \
            which unregisters such copies for the run and registers them again afterwards; if \
            it did, something registered one again mid-run (opening the app does that).
            """)
    }

    /// Registered copies of this app that carry an App Store receipt, named for the message.
    private static func receiptedCopies() -> String {
        let copies = NSWorkspace.shared.urlsForApplications(withBundleIdentifier: "app.bristlenose")
            .filter { FileManager.default.fileExists(atPath: $0.appendingPathComponent(
                "Contents/_MASReceipt/receipt").path) }
            .map(\.path)
        return copies.isEmpty ? "No receipted copy was visible from the test host." :
            "Registered copies with a receipt: \(copies.joined(separator: ", "))."
    }

    /// How long a purchase may take to reach `Transaction.all` when the store syncs: 19 to
    /// 161 ms over three healthy runs at a load average of 27 (30 Nov 2026), so 3 s is
    /// about twenty times the worst seen.
    static let syncBudget: TimeInterval = 3

    /// Start from a history that is empty and STAYS empty: clears the probe's purchase, and
    /// anything an earlier case left. On 25 Nov 2026, 4 of 6 solo runs read a previous case's
    /// 300-day run after `clearTransactions()`; that was not reproduced on 30 Nov, when the
    /// agent emptied its cache in the same step as the delete, and its cause is unproven.
    /// Clear, and clear again whenever a stale row shows up, until the history has read empty
    /// for half a second running.
    private func clean() async {
        var quietSince: Date?
        for _ in 0..<100 {
            if await SubscriptionStore.history().isEmpty {
                if let q = quietSince, Date().timeIntervalSince(q) >= 0.5 { return }
                if quietSince == nil { quietSince = Date() }
            } else {
                session.clearTransactions()
                quietSince = nil
            }
            try? await Task.sleep(nanoseconds: 100_000_000)
        }
        // Ten seconds without half a second of quiet: the case would start on
        // another case's transactions, so say so rather than pass on them.
        Issue.record("the test store's history never settled empty; this case may read another's")
    }

    @discardableResult
    private func buy(daysAgo: Double,
                     _ behavior: Product.PurchaseOption.SubscriptionRenewalBehavior) async throws -> Transaction {
        let t = try await session.buyProduct(identifier: id,
                                             options: [.purchaseDate(ago(daysAgo), renewalBehavior: behavior)])
        if behavior == .renewUntilNow { await renewalsReachToday() }
        return t
    }

    /// The store writes a `.renewUntilNow` run in full before the purchase returns, but
    /// `Transaction.all` reads storekitagent's cache, which catches up through one push per
    /// transaction, so a read in between can show part of the run, with a gap that reads as a
    /// lapse (25 Nov 2026: `continuousEarlyAdopter` failed 1 run in 3 on it). Wait until a
    /// period runs past now, which only the last renewal does, and the count has held for half
    /// a second: reaching today alone still failed 1 run in 6 with other suites running
    /// alongside (26 Nov 2026). Healthy, the cache catches up in under 0.2 s (30 Nov).
    private func renewalsReachToday() async {
        var count = -1
        var quietSince: Date?
        for _ in 0..<100 {
            let history = await SubscriptionStore.history()
            if history.contains(where: { ($0.end ?? .distantFuture) > Date() }), history.count == count {
                if let q = quietSince, Date().timeIntervalSince(q) >= 0.5 { return }
                if quietSince == nil { quietSince = Date() }
            } else {
                quietSince = nil
            }
            count = history.count
            try? await Task.sleep(nanoseconds: 100_000_000)
        }
        Issue.record("the test store's renewals never reached today and settled")
    }

    private func since(dealEndedDaysAgo: Double) async -> Date? {
        SubscriptionAccess.earlyAdopterSince(state: .subscribed(expires: nil),
                                             history: await SubscriptionStore.history(),
                                             dealEnds: ago(dealEndedDaysAgo))
    }

    /// Within a day: StoreKit stamps its own times on backdated purchases.
    private func near(_ a: Date?, _ b: Date) -> Bool {
        guard let a else { return false }
        return abs(a.timeIntervalSince(b)) < day
    }

    @Test("the store's history holds every renewal of a long subscription")
    func historyHasTheRenewals() async throws {
        try await start()
        try await buy(daysAgo: 200, .renewUntilNow)
        let history = await SubscriptionStore.history()
        // A one-week trial, then about six monthly periods.
        #expect(history.count >= 6)
        #expect(history.allSatisfy { $0.end != nil })
    }

    @Test("subscribed since before the deal ended: an early adopter, dated from the first purchase")
    func continuousEarlyAdopter() async throws {
        try await start()
        try await buy(daysAgo: 300, .renewUntilNow)
        let history = await SubscriptionStore.history().sorted { $0.start < $1.start }
        let since = SubscriptionAccess.earlyAdopterSince(state: .subscribed(expires: nil),
                                                         history: history, dealEnds: ago(100))
        #expect(near(since, ago(300)),
                "since=\(String(describing: since)) history=\(history.map { "\($0.start)...\(String(describing: $0.end))" })")
    }

    @Test("subscribed only after the deal ended: no star")
    func newcomer() async throws {
        try await start()
        try await buy(daysAgo: 20, .renewUntilNow)
        #expect(await since(dealEndedDaysAgo: 100) == nil)
    }

    @Test("a 30-day lapse keeps the run, so the star stays")
    func shortLapse() async throws {
        try await start()
        // A one-week trial, then cancelled: expires about 193 days ago.
        try await buy(daysAgo: 200, .cancelImmediately)
        try await buy(daysAgo: 163, .renewUntilNow)
        #expect(near(await since(dealEndedDaysAgo: 170), ago(200)))
    }

    @Test("a 90-day lapse breaks the run: they came back after the deal, so no star")
    func longLapse() async throws {
        try await start()
        try await buy(daysAgo: 300, .cancelImmediately)
        try await buy(daysAgo: 200, .renewUntilNow)
        #expect(await since(dealEndedDaysAgo: 250) == nil)
    }

    /// Two periods, one refunded. The store keeps the refunded transaction,
    /// marked revoked, so the history's own `revocationDate` guard is what
    /// leaves it out: without the guard the count is 2. (The earlier version
    /// refunded the only purchase and asserted an empty history, which a store
    /// that simply dropped refunds would also have passed.)
    @Test("a refunded purchase is not part of the history")
    func refundIsLeftOut() async throws {
        try await start()
        try await buy(daysAgo: 100, .cancelImmediately)
        let refunded = try await buy(daysAgo: 3, .cancelImmediately)
        try session.refundTransaction(identifier: UInt(refunded.id))
        #expect(await revoked(refunded.id), "the store should keep the refund, marked revoked")
        #expect(await SubscriptionStore.history().count == 1)
    }

    /// Whether `Transaction.all` lists this transaction as revoked, allowing
    /// storekitagent's cache a moment to catch up with the refund.
    private func revoked(_ id: UInt64) async -> Bool {
        for _ in 0..<20 {
            for await result in Transaction.all {
                if case .verified(let t) = result, t.id == id, t.revocationDate != nil { return true }
            }
            try? await Task.sleep(nanoseconds: 100_000_000)
        }
        return false
    }

    // MARK: - The store the app uses, against the local test store
    //
    // `refresh`, `purchase` and expiry had never been run against a store
    // (review, 25 Nov 2026). These drive `SubscriptionStore` itself, made the
    // way the App Store build makes it.

    private func appStoreStore() async throws -> SubscriptionStore {
        let store = try #require(SubscriptionStore.make(channel: .appStoreOrTestFlight))
        await store.refresh()
        return store
    }

    @Test("a newcomer sees the product, a one-week free trial, and is not subscribed")
    func newcomerSeesTheOffer() async throws {
        try await start()
        let store = try await appStoreStore()
        #expect(store.product != nil)
        #expect(store.state == .notSubscribed)
        // The local test store's answer to eligibility is intermittent: false
        // in 7 of 12 runs on 26 Nov 2026, wherever the case ran in the suite
        // (first included), after `clearTransactions()` and with 5 s of
        // re-reading; true in 2 of 2 run alone. Kept visible, not asserted:
        // the app reads it in one line (`Reads.live.eligible`).
        withKnownIssue("the StoreKit test store's intro eligibility is intermittent", isIntermittent: true) {
            #expect(store.introEligible)
        }
        #expect(store.freeTrial?.unit == .week && store.freeTrial?.value == 1)
    }

    // NEVER call `store.purchase()` or `store.restore()` here. From a test host
    // they reach Apple's real store, not `Bristlenose.storekit`: on 25 Nov 2026
    // a `store.purchase()` case put an Apple Account sign-in window on the
    // developer's screen, waited a minute and failed (SKServiceErrorDomain 2).
    // Both now refuse under a test host (`SubscriptionStore.refusesSignInPrompts`),
    // and the Purchase button is proven by hand in TestFlight. These buy through
    // the test session instead and check what the app's store makes of it.

    /// `purchase()`'s own sequence after a verified transaction: finish it,
    /// then take the entitlement from the transaction (`accept`), then refresh.
    /// Straight after `finish()` the store's record does not list the purchase
    /// (measured 25 Nov 2026), so reading the record alone told a buyer who
    /// had just paid that it failed.
    @Test("a finished purchase reads as subscribed, so a buyer is never told it failed")
    func purchaseIsSeen() async throws {
        try await start()
        let store = try await appStoreStore()
        let t = try await session.buyProduct(identifier: id)
        await t.finish()
        #expect(store.accept(t), "a live purchase of the product is an entitlement")
        guard case .subscribed = store.state else {
            Issue.record("state straight after the purchase: \(store.state)"); return
        }
        await store.refresh()
        guard case .subscribed = store.state else {
            Issue.record("state after the refresh that follows: \(store.state)"); return
        }
    }

    // No expiry case here: `session.expireSubscription` left the entitlement
    // unexpired for 3 s and more (25 Nov 2026), so it proves nothing about the
    // app. Expiry is a date rule, covered in `SubscriptionAccessTests`.
}
