import AppKit
import Foundation
import Testing
@testable import Bristlenose

@Suite @MainActor struct ReportSymbolImagesTests {
    @Test func allSidebarSymbolsProduceNonemptyTransparentImages() throws {
        let script = try #require(ReportSymbolImages.script())
        let prefix = "window.__BRISTLENOSE_REPORT_SYMBOLS__ = "
        #expect(script.hasPrefix(prefix))
        let json = String(script.dropFirst(prefix.count).dropLast())
        let images = try #require(JSONSerialization.jsonObject(with: Data(json.utf8)) as? [String: [String: String]])
        #expect(Set(images.keys) == Set(["quotes", "screens", "discussion", "delete"]))
        for variants in images.values {
          #expect(Set(variants.keys) == Set(["1", "2", "3"]))
          var previousWidth = 0
          for scale in 1...3 {
            let value = try #require(variants[String(scale)])
            let data = try #require(Data(base64Encoded: String(value.dropFirst("data:image/png;base64,".count))))
            let bitmap = try #require(NSBitmapImageRep(data: data))
            #expect(bitmap.pixelsWide > previousWidth)
            previousWidth = bitmap.pixelsWide
            var transparent = false
            var opaque = false
            for y in 0..<bitmap.pixelsHigh {
                for x in 0..<bitmap.pixelsWide {
                    let alpha = bitmap.colorAt(x: x, y: y)?.alphaComponent ?? 0
                    transparent = transparent || alpha < 0.05
                    opaque = opaque || alpha > 0.5
                }
            }
            #expect(transparent && opaque)
          }
        }
    }
}
