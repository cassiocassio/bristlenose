import Foundation

/// The Notebook's Font and Text Size (docs/design-notebook-type-menu.md),
/// mirrored from the SPA's `notebook-type-prefs` post.
///
/// The SPA owns and saves them (`NotebookTypeStore.ts`, `storePref`, mirrored
/// into UserDefaults by the `report-pref` allowlist). Native only mirrors the
/// live value, as `DisplayPrefs` does, so the Format menu's ticks and the
/// toolbar popover show what the report has. A choice goes back through
/// `menuAction` (`setNotebookFont`, `setNotebookSize`) and the SPA validates it.
///
/// Text Size is continuous, as Density is (owner, 8 Dec 2026): 0 (Small, 17 px)
/// to 1 (Large, 21 px), with Medium, the tuned 19 px, at 0.5. The menu names the
/// three stops; the popover's slider moves freely between them.
struct NotebookTypePrefs: Equatable {
    static let fonts = ["serif", "sans"]

    /// The named sizes on the scale, in menu order, with their string keys.
    static let sizeStops: [(value: Double, key: String)] = [
        (0, "notebook.type.small"), (0.5, "notebook.type.medium"), (1, "notebook.type.large"),
    ]
    static let sizeMedium = 0.5

    /// Serif and Medium until the report says otherwise (owner, 8 Dec 2026);
    /// the SPA's `DEFAULT_NOTEBOOK_TYPE` is the other half of this.
    static let standard = NotebookTypePrefs(font: "serif", size: sizeMedium)

    var font: String
    var size: Double

    init(font: String, size: Double) {
        self.font = font
        self.size = size
    }

    /// Parse the SPA's post. Nil unless both values are ones the SPA could
    /// have sent, so a malformed message changes nothing.
    init?(message body: [String: Any]) {
        guard let font = body["font"] as? String, Self.fonts.contains(font),
              let number = body["size"] as? NSNumber,
              // JavaScript's true and false arrive as NSNumbers too; they are not sizes.
              CFGetTypeID(number) != CFBooleanGetTypeID(),
              case let size = number.doubleValue,
              size.isFinite, (0...1).contains(size)
        else { return nil }
        self.init(font: font, size: size)
    }

    /// The saved preferences (the `report-pref` mirror in UserDefaults), so the
    /// menu's ticks are right before the Notebook has loaded and posted: the SPA
    /// keeps these in the Notebook's own chunk, not at first paint. Anything
    /// unreadable falls back to the defaults, as the SPA's store does; the
    /// first build's words (small, medium, large) still read.
    init(saved: [String: String]) {
        let font = saved["bn-notebook-font"].flatMap { Self.fonts.contains($0) ? $0 : nil } ?? Self.standard.font
        let raw = saved["bn-notebook-size"]
        let words = ["small": 0.0, "medium": 0.5, "large": 1.0]
        let size = raw.flatMap { words[$0] ?? Double($0) }.flatMap { $0.isFinite ? min(max($0, 0), 1) : nil }
        self.init(font: font, size: size ?? Self.standard.size)
    }
}
