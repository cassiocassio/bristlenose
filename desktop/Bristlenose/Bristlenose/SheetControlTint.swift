import SwiftUI

extension View {
    /// Draws a sheet's buttons in the system's colours, not the palette's.
    ///
    /// Every scene carries `.tint(paletteAccent)` (`BristlenoseApp.swift`) for
    /// the palette, and a sheet inherits it. On macOS 26 an explicit tint also
    /// colours a plain push button's label, so Cancel drew blue in every
    /// confirmation, where TextEdit and Calendar draw it grey (owner, 18 Dec
    /// 2026; BL-1949). `.tint(nil)` gives the sheet the system default back:
    /// rendered with the window active, Cancel's label is then the same grey as
    /// an untinted view, in light and dark. A button that asks for its own
    /// colour (`DeleteSessionSheet`'s red Delete) still gets it, because its
    /// `.tint` is nearer than this one.
    ///
    /// Put it on the content of every `.sheet`; a native `.alert` is AppKit
    /// and never took the tint.
    func systemSheetControls() -> some View {
        tint(nil)
    }
}
