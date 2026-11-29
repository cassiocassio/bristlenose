import Testing
@testable import Bristlenose

/// Pure-function coverage for the on-device model catalogue. These encode
/// behavioural contracts a user would notice — the RAM→model recommendation,
/// which rows are selectable, and when the low-disk advisory fires — and pin
/// the owner's tiers of 28 Nov 2026: 8 GB no local model, 16 GB `gemma4:e4b`,
/// 32 GB and up `gemma4:26b`.
///
/// All functions under test are env-free pure cores, so they're deterministic
/// regardless of the run scheme's `BRISTLENOSE_DEBUG_OLLAMA_TAG` override.
@Suite("Ollama catalog")
struct OllamaCatalogTests {

    /// `physicalMemory` in decimal GB for a Mac sold as `gb` (the RAM is GiB).
    private func mac(_ gb: Double) -> Double { gb * 1.073741824 }

    // MARK: - recommendedTag waterfall (tagForRAM core)

    @Test func tagForRAM_32GBAndUp_is26b() {
        #expect(OllamaCatalog.tagForRAM(32) == "gemma4:26b")
        #expect(OllamaCatalog.tagForRAM(mac(32)) == "gemma4:26b")
        #expect(OllamaCatalog.tagForRAM(mac(36)) == "gemma4:26b")
        #expect(OllamaCatalog.tagForRAM(mac(48)) == "gemma4:26b")
        #expect(OllamaCatalog.tagForRAM(mac(64)) == "gemma4:26b")
        #expect(OllamaCatalog.tagForRAM(mac(128)) == "gemma4:26b")
    }

    @Test func tagForRAM_justBelow32_isE4b() {
        #expect(OllamaCatalog.tagForRAM(31.9) == "gemma4:e4b")
        #expect(OllamaCatalog.tagForRAM(mac(24)) == "gemma4:e4b")
        #expect(OllamaCatalog.tagForRAM(mac(16)) == "gemma4:e4b")
    }

    /// The pick is always a row that fits, wherever any row fits: the
    /// threshold is 26B's own floor, so "Recommended" never lands on a dimmed
    /// row on a 16–31 GB Mac and never misses the bigger model at 32.
    @Test func tagForRAM_picksTheLargestRowThatFits() {
        for ram in [16.0, mac(16), 20, mac(24), 31.9, 32, mac(32), mac(64), mac(128)] {
            #expect(OllamaCatalog.tagForRAM(ram) == OllamaCatalog.largestSelectable(forRAMGB: ram)?.tag,
                    "at \(ram) GB")
        }
    }

    /// 8 GB: no local recommendation (owner, 28 Nov 2026). `tagForRAM` still
    /// names E4B as the row the picker opens on, and that row is dimmed, so
    /// the picker shows "needs 16 GB" in place of "Recommended".
    @Test func tagForRAM_under16_namesARowThatIsDimmed() {
        for ram in [0.0, 4, 8, mac(8), 15.9] {
            let tag = OllamaCatalog.tagForRAM(ram)
            #expect(tag == "gemma4:e4b")
            #expect(!OllamaCatalog.fits(OllamaCatalog.model(for: tag)!, ramGB: ram), "at \(ram) GB")
            #expect(OllamaCatalog.largestSelectable(forRAMGB: ram) == nil, "at \(ram) GB")
        }
    }

    /// Llama 3.2 3B and Gemma 4 31B left the picker on 28 Nov 2026.
    @Test func curated_isE4bThen26b() {
        #expect(OllamaCatalog.curated.map(\.tag) == ["gemma4:e4b", "gemma4:26b"])
        #expect(OllamaCatalog.model(for: "llama3.2:3b") == nil)
        #expect(OllamaCatalog.model(for: "gemma4:31b") == nil)
    }

    // MARK: - fits (selectable rows)

    @Test func fits_atExactFloor_isTrue() {
        for m in OllamaCatalog.curated {
            #expect(OllamaCatalog.fits(m, ramGB: m.minRAMGB),
                    "\(m.tag) should fit at exactly its minRAMGB")
        }
    }

    @Test func fits_justBelowFloor_isFalse() {
        for m in OllamaCatalog.curated {
            #expect(!OllamaCatalog.fits(m, ramGB: m.minRAMGB - 0.1),
                    "\(m.tag) should NOT fit just below its minRAMGB")
        }
    }

    // MARK: - largestSelectable (drives the low-disk advisory target)

    @Test func largestSelectable_picksBiggestWeightsThatFits() {
        #expect(OllamaCatalog.largestSelectable(forRAMGB: 16)?.tag == "gemma4:e4b")
        #expect(OllamaCatalog.largestSelectable(forRAMGB: mac(24))?.tag == "gemma4:e4b")
        #expect(OllamaCatalog.largestSelectable(forRAMGB: 32)?.tag == "gemma4:26b")
        #expect(OllamaCatalog.largestSelectable(forRAMGB: mac(64))?.tag == "gemma4:26b")
    }

    @Test func largestSelectable_noModelFits_isNil() {
        #expect(OllamaCatalog.largestSelectable(forRAMGB: mac(8)) == nil)
    }

    // MARK: - isLowDisk (advisory only)

    @Test func isLowDisk_freeBelowLargest_warns() {
        // 32 GB Mac → largest selectable is 26b (19 GB download). 18 GB free → warn.
        #expect(OllamaCatalog.isLowDisk(freeBytes: 18_000_000_000, ramGB: mac(32)))
    }

    @Test func isLowDisk_freeAboveLargest_doesNotWarn() {
        // 20 GB free clears the 19 GB threshold.
        #expect(!OllamaCatalog.isLowDisk(freeBytes: 20_000_000_000, ramGB: mac(32)))
    }

    @Test func isLowDisk_smallerMacUsesSmallerThreshold() {
        // 16 GB Mac → largest selectable is e4b (9.5 GB download). 9 GB free →
        // warn, 10 GB free → fine. Confirms the threshold tracks the
        // *selectable* model, not a fixed figure.
        #expect(OllamaCatalog.isLowDisk(freeBytes: 9_000_000_000, ramGB: mac(16)))
        #expect(!OllamaCatalog.isLowDisk(freeBytes: 10_000_000_000, ramGB: mac(16)))
    }

    @Test func isLowDisk_unknownFreeSpace_doesNotCryWolf() {
        #expect(!OllamaCatalog.isLowDisk(freeBytes: nil, ramGB: mac(32)))
    }

    @Test func isLowDisk_noSelectableModel_doesNotWarn() {
        // An 8 GB Mac can select nothing, so there is no download to warn about.
        #expect(!OllamaCatalog.isLowDisk(freeBytes: 0, ramGB: mac(8)))
    }
}
