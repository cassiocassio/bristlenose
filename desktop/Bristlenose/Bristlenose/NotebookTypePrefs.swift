import Foundation

/// The Notebook's Font and Text Size (docs/design-notebook-type-menu.md),
/// mirrored from the SPA's `notebook-type-prefs` post.
///
/// The SPA owns and saves them (`NotebookTypeStore.ts`, `storePref`, mirrored
/// into UserDefaults by the `report-pref` allowlist). Native only mirrors the
/// live value, as `DisplayPrefs` does, so the Format menu's ticks and the
/// toolbar popover always show what the report has. A choice goes back through
/// `menuAction` (`setNotebookFont`, `setNotebookSize`) and the SPA validates it.
struct NotebookTypePrefs: Equatable {
    static let fonts = ["serif", "sans"]
    static let sizes = ["small", "medium", "large"]

    /// Serif and Medium until the report says otherwise (owner, 8 Dec 2026);
    /// the SPA's `DEFAULT_NOTEBOOK_TYPE` is the other half of this.
    static let standard = NotebookTypePrefs(font: "serif", size: "medium")

    var font: String
    var size: String

    init(font: String, size: String) {
        self.font = font
        self.size = size
    }

    /// Parse the SPA's post. Nil unless both values are ones the SPA could
    /// have sent, so a malformed message changes nothing.
    init?(message body: [String: Any]) {
        guard let font = body["font"] as? String, Self.fonts.contains(font),
              let size = body["size"] as? String, Self.sizes.contains(size)
        else { return nil }
        self.init(font: font, size: size)
    }
}
