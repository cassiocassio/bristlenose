// Reproducer for the Feedback in README.md: NSMenu.palette on macOS 27 draws its
// state marks off the swatch. Build and run:
//   swiftc main.swift -o palette && ./palette
// Right-click the window. Red, yellow and green are ticked; hover any colour to
// see the "+" (unticked) or "x" (ticked). Compare with macOS 15 or 26.
import AppKit

final class View: NSView {
    override func menu(for event: NSEvent) -> NSMenu? {
        let menu = NSMenu()
        menu.addItem(withTitle: "Rename…", action: nil, keyEquivalent: "")
        menu.addItem(.separator())
        let palette = NSMenu.palette(
            colors: [.systemRed, .systemOrange, .systemYellow, .systemGreen, .systemBlue, .systemPurple, .systemGray],
            titles: ["Red", "Orange", "Yellow", "Green", "Blue", "Purple", "Grey"]) { _ in }
        for i in [0, 2, 3] { palette.items[i].state = .on }
        let host = NSMenuItem(title: "", action: nil, keyEquivalent: "")
        host.submenu = palette
        menu.addItem(host)
        menu.addItem(.separator())
        menu.addItem(withTitle: "Remove", action: nil, keyEquivalent: "")
        return menu
    }
}

let app = NSApplication.shared
app.setActivationPolicy(.regular)
let window = NSWindow(contentRect: NSRect(x: 200, y: 300, width: 420, height: 260),
                      styleMask: [.titled, .closable], backing: .buffered, defer: false)
window.title = "Right-click here"
window.contentView = View()
window.makeKeyAndOrderFront(nil)
app.activate(ignoringOtherApps: true)
app.run()
