import AppKit
import Foundation

/// Ephemeral masks for the Mac report; the portable report never receives them.
@MainActor
enum ReportSymbolImages {
    static func script() -> String? {
        // The lenses' own symbols, then the Sessions row's trash (Delete Session).
        let names: [(String, String)] = [
            ("quotes", LensItem.systemImage(for: .quotes)),
            ("screens", LensItem.systemImage(for: .screens)),
            ("discussion", LensItem.systemImage(for: .discussion)),
            ("delete", "trash"),
        ]
        var symbols: [String: [String: String]] = [:]
        for (key, symbolName) in names {
            guard let source = NSImage(systemSymbolName: symbolName, accessibilityDescription: nil),
                  // The transcript gutter and search use 15 px. Ask AppKit for
                  // that optical size, rather than shrinking a display-size glyph.
                  let configured = source.withSymbolConfiguration(.init(pointSize: 15, weight: .regular)) else { continue }
            var variants: [String: String] = [:]
            for scale in 1...3 {
                guard let bitmap = raster(configured, scale: CGFloat(scale)),
                      let png = bitmap.representation(using: .png, properties: [:]) else { continue }
                variants[String(scale)] = "data:image/png;base64," + png.base64EncodedString()
            }
            if !variants.isEmpty { symbols[key] = variants }
        }
        guard !symbols.isEmpty,
              let data = try? JSONSerialization.data(withJSONObject: symbols, options: [.sortedKeys]),
              let json = String(data: data, encoding: .utf8) else { return nil }
        return "window.__BRISTLENOSE_REPORT_SYMBOLS__ = \(json);"
    }

    /// Draw at the destination display resolution, as in the Ask comparison
    /// specimen. A default TIFF representation may contain only a 1x image.
    private static func raster(_ image: NSImage, scale: CGFloat) -> NSBitmapImageRep? {
        let width = Int(ceil(image.size.width * scale))
        let height = Int(ceil(image.size.height * scale))
        guard width > 0, height > 0,
              let bitmap = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: width,
                  pixelsHigh: height, bitsPerSample: 8, samplesPerPixel: 4, hasAlpha: true,
                  isPlanar: false, colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0)
        else { return nil }
        bitmap.size = image.size
        NSGraphicsContext.saveGraphicsState()
        NSGraphicsContext.current = NSGraphicsContext(bitmapImageRep: bitmap)
        image.draw(in: NSRect(origin: .zero, size: image.size))
        NSGraphicsContext.restoreGraphicsState()
        return bitmap
    }
}
