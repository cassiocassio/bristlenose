// The notebook's P0 drag probe (docs/design-notebook.md §13): which pasteboard
// types reach a native drop target when an element is dragged out of a
// WKWebView. Standalone: its own name and bundle id, nothing shared with the app.
import AppKit
import WebKit

let logURL = URL(fileURLWithPath: CommandLine.arguments.count > 1 ? CommandLine.arguments[1] : "/tmp/dragprobe.log")
func log(_ s: String) {
    let line = s + "\n"
    if let h = try? FileHandle(forWritingTo: logURL) { h.seekToEndOfFile(); h.write(line.data(using: .utf8)!); h.closeFile() }
    else { try? line.write(to: logURL, atomically: true, encoding: .utf8) }
}

final class DropView: NSView {
    var label = NSTextField(labelWithString: "DROP HERE")
    override init(frame: NSRect) {
        super.init(frame: frame)
        wantsLayer = true
        layer?.backgroundColor = NSColor.systemYellow.withAlphaComponent(0.3).cgColor
        label.frame = NSRect(x: 20, y: frame.height / 2 - 10, width: frame.width - 40, height: 20)
        addSubview(label)
        // Every type a WebKit drag might carry, so draggingEntered fires for any of them.
        registerForDraggedTypes([
            .string, .URL, .fileURL, .html, .rtf, .tiff, .png,
            NSPasteboard.PasteboardType("public.url"),
            NSPasteboard.PasteboardType("public.utf8-plain-text"),
            NSPasteboard.PasteboardType("public.url-name"),
            NSPasteboard.PasteboardType("com.apple.WebKit.custom-pasteboard-data"),
            NSPasteboard.PasteboardType("application/x-bristlenose-ref"),
            NSPasteboard.PasteboardType("org.chromium.web-custom-data"),
            NSPasteboard.PasteboardType("com.apple.flat-rtfd"),
            NSPasteboard.PasteboardType("Apple URL pasteboard type"),
            NSPasteboard.PasteboardType("NSStringPboardType"),
        ])
    }
    required init?(coder: NSCoder) { fatalError() }
    func dump(_ tag: String, _ info: NSDraggingInfo) {
        let pb = info.draggingPasteboard
        log("== \(tag) seq=\(info.draggingSequenceNumber) mask=\(info.draggingSourceOperationMask.rawValue)")
        for item in pb.pasteboardItems ?? [] {
            for t in item.types {
                let v = item.string(forType: t) ?? item.data(forType: t).map { "<\($0.count) bytes>" } ?? "nil"
                log("  item type=\(t.rawValue) value=\(v.prefix(200).replacingOccurrences(of: "\n", with: "\\n"))")
            }
        }
        log("  pasteboard.types=\((pb.types ?? []).map(\.rawValue))")
    }
    override func draggingEntered(_ sender: NSDraggingInfo) -> NSDragOperation {
        dump("entered", sender); label.stringValue = "ENTERED"; return .copy
    }
    override func performDragOperation(_ sender: NSDraggingInfo) -> Bool {
        dump("drop", sender); label.stringValue = "DROPPED"; return true
    }
}

let html = """
<html><body style="font:14px -apple-system;margin:20px">
<div id="card" draggable="true" style="padding:16px;border:1px solid #888;border-radius:6px;background:#f4f4f4;width:260px;cursor:grab">
“No sé todavía.” — p1 María (drag me)</div>
<p id="out"></p>
<script>
const card = document.getElementById('card');
card.addEventListener('dragstart', (e) => {
  e.dataTransfer.effectAllowed = 'copyMove';
  e.dataTransfer.setData('text/uri-list', 'bristlenose://project/PROJ-123/quote/q-p1-1');
  e.dataTransfer.setData('text/plain', '“No sé todavía.” — María');
  e.dataTransfer.setData('application/x-bristlenose-ref', JSON.stringify({ project: 'PROJ-123', quote: 'q-p1-1' }));
  document.getElementById('out').textContent = 'dragstart: ' + [...e.dataTransfer.types].join(', ');
});
card.addEventListener('dragend', (e) => {
  document.getElementById('out').textContent += ' | dragend dropEffect=' + e.dataTransfer.dropEffect;
  window.webkit.messageHandlers.probe.postMessage('dragend ' + e.dataTransfer.dropEffect);
});
</script></body></html>
"""

final class Msg: NSObject, WKScriptMessageHandler {
    func userContentController(_ c: WKUserContentController, didReceive m: WKScriptMessage) { log("web: \(m.body)") }
}

let app = NSApplication.shared
app.setActivationPolicy(.regular)
let win = NSWindow(contentRect: NSRect(x: 200, y: 300, width: 760, height: 320), styleMask: [.titled, .closable], backing: .buffered, defer: false)
win.title = "DragProbe"
let cfg = WKWebViewConfiguration()
let msg = Msg()
cfg.userContentController.add(msg, name: "probe")
let web = WKWebView(frame: NSRect(x: 0, y: 0, width: 420, height: 320), configuration: cfg)
web.loadHTMLString(html, baseURL: URL(string: "http://127.0.0.1/"))
let drop = DropView(frame: NSRect(x: 440, y: 20, width: 300, height: 280))
win.contentView?.addSubview(web)
win.contentView?.addSubview(drop)
win.makeKeyAndOrderFront(nil)
app.activate(ignoringOtherApps: true)
log("probe up: macOS \(ProcessInfo.processInfo.operatingSystemVersionString)")
app.run()
