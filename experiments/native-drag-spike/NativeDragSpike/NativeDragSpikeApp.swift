// Throwaway spike: can an HTML5 drag that starts in a WKWebView page leave the
// web view and land on native SwiftUI sidebar rows? Which page-side types does
// Swift receive? See ../README.md for the findings.

import AppKit
import SwiftUI
import UniformTypeIdentifiers

// MARK: - Log (shown in the window, mirrored to stdout)

@MainActor
final class SpikeLog: ObservableObject {
    static let shared = SpikeLog()
    @Published var lines: [String] = []

    func add(_ text: String) {
        let stamp = String(format: "%.3f", Date().timeIntervalSince1970.truncatingRemainder(dividingBy: 1000))
        let line = "\(stamp) \(text)"
        print(line)
        fflush(stdout)
        // Also appended to ~/Library/Logs/NativeDragSpike.log, so a run started from Xcode can be read afterwards.
        if let data = (line + "\n").data(using: .utf8) {
            let url = FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent("Library/Logs/NativeDragSpike.log")
            if let h = try? FileHandle(forWritingTo: url) { h.seekToEndOfFile(); h.write(data); try? h.close() }
            else { try? data.write(to: url) }
        }
        lines.append(line)
        if lines.count > 400 { lines.removeFirst(lines.count - 400) }
    }
}

@MainActor func spikeLog(_ text: String) { SpikeLog.shared.add(text) }

/// Everything on the system drag pasteboard, item by item and type by type.
/// This is what an AppKit destination (the NSOutlineView sidebar) would read.
@MainActor func dumpDragPasteboard(_ who: String) {
    let pb = NSPasteboard(name: .drag)
    let items = pb.pasteboardItems ?? []
    spikeLog("\(who): drag pasteboard has \(items.count) item(s)")
    for (i, item) in items.enumerated() {
        for type in item.types {
            if let s = item.string(forType: type) {
                let flat = s.replacingOccurrences(of: "\n", with: "⏎").replacingOccurrences(of: "\r", with: "")
                spikeLog("   [\(i)] \(type.rawValue) = \"\(flat.prefix(200))\"")
            } else if let d = item.data(forType: type) {
                let printable = String(decoding: d.prefix(160), as: UTF8.self)
                    .unicodeScalars.map { $0.value >= 32 && $0.value < 127 ? String($0) : "·" }.joined()
                spikeLog("   [\(i)] \(type.rawValue) = <\(d.count) bytes> \(printable)")
            } else {
                spikeLog("   [\(i)] \(type.rawValue) = (unreadable)")
            }
        }
    }
}

// MARK: - Custom Transferable for the page's custom MIME type

extension UTType {
    /// The dynamic UTI macOS mints for the page's custom MIME type.
    static let pageCustomMIME = UTType(
        tag: "application/x-bristlenose-quote", tagClass: .mimeType, conformingTo: .data
    ) ?? .data
    /// WebKit's own pasteboard type for custom (non-standard) dataTransfer types.
    static let webKitCustomData = UTType(importedAs: "com.apple.WebKit.custom-pasteboard-data")
}

struct QuoteRef: Transferable {
    let source: String
    let bytes: Data

    static var transferRepresentation: some TransferRepresentation {
        DataRepresentation(importedContentType: .pageCustomMIME) { data in
            QuoteRef(source: "MIME application/x-bristlenose-quote (\(UTType.pageCustomMIME.identifier))", bytes: data)
        }
        DataRepresentation(importedContentType: .webKitCustomData) { data in
            QuoteRef(source: "com.apple.WebKit.custom-pasteboard-data", bytes: data)
        }
    }
}

/// WebKit writes the page's `text/uri-list` under the legacy "Apple URL pasteboard type"
/// (NSURLPboardType), not `public.url`, so `URL.self` never matches. This reads that type.
extension UTType {
    static let legacyAppleURL = UTType(tag: "Apple URL pasteboard type",
                                       tagClass: UTTagClass(rawValue: "com.apple.nspboard-type"),
                                       conformingTo: .data) ?? .data
}

struct LegacyURLRef: Transferable {
    let text: String
    static var transferRepresentation: some TransferRepresentation {
        DataRepresentation(importedContentType: .legacyAppleURL) { data in
            LegacyURLRef(text: String(decoding: data, as: UTF8.self))
        }
    }
}

// MARK: - Sidebar

enum RowID: String, Hashable {
    case quotes, notebook, sessions, signals, codebook, projectA, projectB, projectC, projectD
}

struct SidebarRow: View {
    let title: String
    let detail: String
    let symbol: String
    let targeted: Bool

    var body: some View {
        HStack(spacing: 8) {
            Image(systemName: symbol).frame(width: 18)
            VStack(alignment: .leading, spacing: 1) {
                Text(title)
                Text(detail).font(.caption2).foregroundStyle(.secondary)
            }
            Spacer(minLength: 0)
        }
        .padding(.vertical, 3)
        .padding(.horizontal, 4)
        .background(
            RoundedRectangle(cornerRadius: 5)
                .strokeBorder(Color.accentColor, lineWidth: targeted ? 2 : 0)
                .background(RoundedRectangle(cornerRadius: 5).fill(Color.accentColor.opacity(targeted ? 0.18 : 0)))
        )
        .contentShape(Rectangle())
    }
}

struct Sidebar: View {
    @Binding var selection: RowID?
    @State private var targeted: Set<RowID> = []

    private func target(_ row: RowID) -> (Bool) -> Void {
        { isOn in
            if isOn { targeted.insert(row) } else { targeted.remove(row) }
            spikeLog("isTargeted \(row.rawValue) → \(isOn)")
        }
    }

    private func springButton(_ row: RowID, _ label: some View) -> some View {
        Button {
            selection = row
            spikeLog("BUTTON ACTION \(row.rawValue) (click or spring-load)")
        } label: { label }
            .buttonStyle(.plain)
            .springLoadingBehavior(.enabled)
    }

    var body: some View {
        List(selection: $selection) {
            Section("Lenses") {
                SidebarRow(title: "Quotes", detail: "dropDestination(for: URL.self)",
                           symbol: "quote.bubble", targeted: targeted.contains(.quotes))
                    .tag(RowID.quotes)
                    .dropDestination(for: URL.self, action: { urls, _ in
                        spikeLog("DROP quotes (URL.self): \(urls.map(\.absoluteString))")
                        dumpDragPasteboard("quotes")
                        return true
                    }, isTargeted: target(.quotes))

                SidebarRow(title: "Notebook", detail: "dropDestination(for: String.self)",
                           symbol: "book", targeted: targeted.contains(.notebook))
                    .tag(RowID.notebook)
                    .dropDestination(for: String.self, action: { strings, _ in
                        spikeLog("DROP notebook (String.self): \(strings.map { $0.replacingOccurrences(of: "\n", with: "⏎") })")
                        dumpDragPasteboard("notebook")
                        return true
                    }, isTargeted: target(.notebook))

                SidebarRow(title: "Sessions", detail: "dropDestination(for: QuoteRef.self)",
                           symbol: "person.2", targeted: targeted.contains(.sessions))
                    .tag(RowID.sessions)
                    .dropDestination(for: QuoteRef.self, action: { refs, _ in
                        spikeLog("DROP sessions (QuoteRef): \(refs.count) value(s) decoded")
                        for r in refs {
                            spikeLog("DROP sessions (QuoteRef): via \(r.source), \(r.bytes.count) bytes: \(String(decoding: r.bytes.prefix(200), as: UTF8.self))")
                        }
                        dumpDragPasteboard("sessions")
                        return true
                    }, isTargeted: target(.sessions))

                SidebarRow(title: "Signals", detail: "dropDestination(for: LegacyURLRef.self)",
                           symbol: "waveform.path.ecg", targeted: targeted.contains(.signals))
                    .tag(RowID.signals)
                    .dropDestination(for: LegacyURLRef.self, action: { refs, _ in
                        spikeLog("DROP signals (LegacyURLRef \(UTType.legacyAppleURL.identifier)): \(refs.count) value(s): \(refs.map(\.text))")
                        return true
                    }, isTargeted: target(.signals))

                SidebarRow(title: "Codebook", detail: "onDrop(of: [.item]) — diagnostics",
                           symbol: "tag", targeted: targeted.contains(.codebook))
                    .tag(RowID.codebook)
                    .onDrop(of: [.item], isTargeted: Binding(
                        get: { targeted.contains(.codebook) },
                        set: { target(.codebook)($0) }
                    )) { providers in
                        spikeLog("DROP codebook (onDrop .item): \(providers.count) provider(s)")
                        for (i, p) in providers.enumerated() {
                            spikeLog("   provider[\(i)] types: \(p.registeredTypeIdentifiers)")
                            for t in p.registeredTypeIdentifiers {
                                _ = p.loadDataRepresentation(forTypeIdentifier: t) { data, error in
                                    let msg = data.map { "\($0.count) bytes: \(String(decoding: $0.prefix(120), as: UTF8.self))" } ?? "error \(String(describing: error))"
                                    DispatchQueue.main.async { spikeLog("   provider[\(i)] load \(t): \(msg)") }
                                }
                            }
                        }
                        dumpDragPasteboard("codebook")
                        return true
                    }
            }
            Section("Projects") {
                springButton(.projectA,
                    SidebarRow(title: "Project A", detail: "URL.self + springLoading",
                               symbol: "folder", targeted: targeted.contains(.projectA)))
                    .tag(RowID.projectA)
                    .dropDestination(for: URL.self, action: { urls, _ in
                        spikeLog("DROP projectA (URL.self): \(urls.map(\.absoluteString))")
                        return true
                    }, isTargeted: target(.projectA))

                springButton(.projectB,
                    SidebarRow(title: "Project B", detail: "String.self + springLoading",
                               symbol: "folder", targeted: targeted.contains(.projectB)))
                    .tag(RowID.projectB)
                    .dropDestination(for: String.self, action: { strings, _ in
                        spikeLog("DROP projectB (String.self): \(strings.count) string(s)")
                        return true
                    }, isTargeted: target(.projectB))

                springButton(.projectC,
                    SidebarRow(title: "Project C", detail: "springLoading only, no drop",
                               symbol: "folder", targeted: false))
                    .tag(RowID.projectC)

                SidebarRow(title: "Project D", detail: "String.self + hand-rolled 0.7 s spring",
                           symbol: "folder", targeted: targeted.contains(.projectD))
                    .tag(RowID.projectD)
                    .dropDestination(for: String.self, action: { strings, _ in
                        spikeLog("DROP projectD (String.self): \(strings.count) string(s)")
                        return true
                    }, isTargeted: { isOn in
                        target(.projectD)(isOn)
                        guard isOn else { return }
                        DispatchQueue.main.asyncAfter(deadline: .now() + 0.7) {
                            if targeted.contains(.projectD) {
                                selection = .projectD
                                spikeLog("hand-rolled spring-load fired on projectD")
                            }
                        }
                    })
            }
        }
        .listStyle(.sidebar)
        .onChange(of: selection) { _, new in spikeLog("selection → \(new?.rawValue ?? "nil")") }
    }
}

// MARK: - Window

struct ContentView: View {
    @EnvironmentObject var log: SpikeLog
    @State private var selection: RowID? = .notebook

    var body: some View {
        NavigationSplitView {
            Sidebar(selection: $selection)
                .navigationSplitViewColumnWidth(min: 220, ideal: 250)
        } detail: {
            VSplitView {
                PageView().frame(minHeight: 380)
                ScrollViewReader { proxy in
                    ScrollView {
                        LazyVStack(alignment: .leading, spacing: 0) {
                            ForEach(Array(log.lines.enumerated()), id: \.offset) { i, line in
                                Text(line).font(.system(size: 10, design: .monospaced))
                                    .textSelection(.enabled).id(i)
                            }
                        }.padding(6)
                    }
                    .onChange(of: log.lines.count) { _, n in proxy.scrollTo(n - 1, anchor: .bottom) }
                }
                .frame(minHeight: 120, idealHeight: 200)
            }
        }
    }
}

@main
struct NativeDragSpikeApp: App {
    var body: some Scene {
        WindowGroup("Native drag spike") {
            ContentView()
                .environmentObject(SpikeLog.shared)
                .frame(minWidth: 1000, minHeight: 700)
                .onAppear {
                    let v = ProcessInfo.processInfo.operatingSystemVersionString
                    spikeLog("launched on macOS \(v)")
                }
        }
    }
}
