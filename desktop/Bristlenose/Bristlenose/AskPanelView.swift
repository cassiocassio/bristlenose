#if DEBUG
import SwiftUI
import WebKit

// The Ask panel (spike; see AskSession.swift). Word-accurate to
// docs/mockups/agent-panel.html where the spike reaches: step lines, one line
// of meaning with references drawn as links, next steps as cartouches, the
// preview card after the turn, a floating composer with a round up-arrow Send,
// and a plain engine label below it on the trailing side.
//
// Strings are English only: a DEBUG-only spike surface (brief: ask before
// shipping English only; this does not ship).

struct AskWindowRoot: View {
    @ObservedObject private var host = AskHost.shared
    @Environment(\.dismissWindow) private var dismissWindow

    var body: some View {
        VStack(spacing: 0) {
            HStack {
                Spacer()
                Button {
                    host.presentation = .composer
                    dismissWindow(id: "ask")
                } label: { Image(systemName: "arrow.down.left.square") }
                    .buttonStyle(.plain).help("Move Ask to Report Window")
            }.padding(8)
            AskPanelView(session: host.session, draft: $host.draft)
        }
            .frame(minWidth: 300, idealWidth: 340, minHeight: 420)
            .navigationTitle(host.studyName.isEmpty ? "Ask" : "Ask: \(host.studyName)")
            .background(AskWindowPlacementProbe())
            // The menu bar finds the front window's report through this value
            // (ContentView). Without it, Edit ▸ Undo after a hide reached no
            // report while Ask was in front (review finding 5, states Q4).
            .focusedSceneValue(\.bridge, host.session.bridge)
            .onDisappear {
                host.nativeWindow = nil
                if host.presentation == .window { host.presentation = .fish }
            }
    }
}

/// Consume a tear-off location once, after SwiftUI attaches the real window.
private struct AskWindowPlacementProbe: NSViewRepresentable {
    func makeNSView(context: Context) -> PlacementView { PlacementView() }
    func updateNSView(_ view: PlacementView, context: Context) {
        DispatchQueue.main.async { [weak view] in view?.placeIfNeeded() }
    }

    final class PlacementView: NSView {
        override func hitTest(_ point: NSPoint) -> NSView? { nil }
        override func viewDidMoveToWindow() {
            super.viewDidMoveToWindow()
            DispatchQueue.main.async { [weak self] in self?.placeIfNeeded() }
        }

        func placeIfNeeded() {
            let host = AskHost.shared
            guard let window else { return }
            host.nativeWindow = window
            window.title = host.studyName.isEmpty ? "Ask" : "Ask: \(host.studyName)"
            guard host.presentation == .window, let point = host.pendingWindowPoint else { return }
            let screens = NSScreen.screens
            let screen = screens.first { $0.frame.contains(point) } ?? screens.min { a, b in
                func distance(_ frame: CGRect) -> CGFloat {
                    let dx = max(frame.minX - point.x, 0, point.x - frame.maxX)
                    let dy = max(frame.minY - point.y, 0, point.y - frame.maxY)
                    return dx * dx + dy * dy
                }
                return distance(a.frame) < distance(b.frame)
            }
            guard let screen else { return }
            host.pendingWindowPoint = nil
            window.setFrameOrigin(AskOverlayGeometry.windowOrigin(point: point, size: window.frame.size,
                                                                  visible: screen.visibleFrame))
        }
    }
}

/// Measures the native card in the web view's own coordinates without
/// receiving mouse events. The report uses this only for Ask's own reveals.
private struct AskCoverageProbe: NSViewRepresentable {
    let bridge: BridgeHandler

    func makeNSView(context: Context) -> CoverageView {
        let view = CoverageView()
        view.bridge = bridge
        view.owner = AskHost.shared.beginCoverage(for: bridge)
        return view
    }

    func updateNSView(_ view: CoverageView, context: Context) {
        if view.bridge !== bridge {
            view.bridge = bridge
            view.owner = AskHost.shared.beginCoverage(for: bridge)
        }
        DispatchQueue.main.async { [weak view] in view?.measure() }
    }

    static func dismantleNSView(_ view: CoverageView, coordinator: ()) {
        guard let bridge = view.bridge else { return }
        guard AskHost.shared.endCoverage(owner: view.owner, bridge: bridge) else { return }
        guard let web = bridge.webView else { return }
        DispatchQueue.main.async { [weak bridge, weak web] in
            guard let bridge, let web else { return }
            // A rapid reopen owns the same page again; its space must stay.
            guard AskHost.shared.session.bridge !== bridge || AskHost.shared.presentation != .composer else { return }
            AskHost.shared.coveredRectRevision += 1
            let revision = AskHost.shared.coveredRectRevision
            Task { @MainActor [weak web] in
                guard let web else { return }
                _ = try? await web.callAsyncJavaScript("""
                    const agent = window.__bristlenoseAgent;
                    if (agent?.closeOverlay) agent.closeOverlay(revision);
                    else { agent?.clearReveal(); agent?.clearAskScrollSpace(); }
                    """, arguments: ["revision": revision], in: nil, contentWorld: .page)
            }
        }
    }

    final class CoverageView: NSView {
        weak var bridge: BridgeHandler?
        var owner: UUID?
        override func hitTest(_ point: NSPoint) -> NSView? { nil }
        override func layout() { super.layout(); measure() }
        override func viewDidMoveToWindow() { super.viewDidMoveToWindow(); measure() }

        func measure() {
            guard let bridge, AskHost.shared.session.bridge === bridge,
                  AskHost.shared.presentation == .composer,
                  let web = bridge.webView, let window, window === web.window,
                  web.bounds.width > 0, web.bounds.height > 0 else { return }
            let rect = convert(bounds, to: web)
            let top = web.isFlipped ? rect.minY : web.bounds.height - rect.maxY
            let covered = ["x": Double(rect.minX), "y": Double(top),
                           "width": Double(rect.width), "height": Double(rect.height),
                           "viewWidth": Double(web.bounds.width), "viewHeight": Double(web.bounds.height)]
            guard let revision = AskHost.shared.updateCoverage(covered, owner: owner, bridge: bridge) else { return }
            Task { @MainActor [weak web] in
                guard let web else { return }
                _ = try? await web.callAsyncJavaScript("window.__bristlenoseAgent?.updateCoveredRect(a, revision)",
                                                        arguments: ["a": covered, "revision": revision], in: nil, contentWorld: .page)
            }
        }
    }
}

/// Observe report scrolling without consuming or modifying the event.
private struct AskFishScrollProbe: NSViewRepresentable {
    let bridge: BridgeHandler
    let enabled: Bool
    let kick: (CGFloat) -> Void

    func makeCoordinator() -> Coordinator { Coordinator() }
    func makeNSView(context: Context) -> ProbeView { ProbeView() }
    func updateNSView(_ view: ProbeView, context: Context) {
        context.coordinator.bridge = bridge
        context.coordinator.enabled = enabled
        if enabled {
            context.coordinator.kick = kick
            context.coordinator.start()
        } else {
            context.coordinator.stop()
        }
    }
    static func dismantleNSView(_ view: ProbeView, coordinator: Coordinator) { coordinator.stop() }

    final class ProbeView: NSView {
        override func hitTest(_ point: NSPoint) -> NSView? { nil }
    }

    final class Coordinator {
        weak var bridge: BridgeHandler?
        var enabled = false
        var kick: ((CGFloat) -> Void)?
        private var monitor: Any?

        func start() {
            guard monitor == nil else { return }
            monitor = NSEvent.addLocalMonitorForEvents(matching: .scrollWheel) { [weak self] event in
                guard let self, self.enabled, let web = self.bridge?.webView,
                      let reportWindow = web.window, event.window === reportWindow,
                      web.bounds.contains(web.convert(event.locationInWindow, from: nil)) else { return event }
                self.kick?(event.scrollingDeltaY)
                return event
            }
        }

        func stop() {
            if let monitor { NSEvent.removeMonitor(monitor) }
            monitor = nil
            kick = nil
        }
    }
}

/// The four light disk colours in the Ask window experiment mockup.
enum AskFishDiskColor: String, CaseIterable {
    case sand, paper, accent, weed

    static func resolve(_ raw: String) -> Self { Self(rawValue: raw) ?? .sand }
    var title: String {
        switch self {
        case .sand: "Sand"
        case .paper: "Paper"
        case .accent: "Accent tint"
        case .weed: "Weed"
        }
    }
    var rgb: UInt32 {
        switch self {
        case .sand: 0xf5efe2
        case .paper: 0xffffff
        case .accent: 0xdbe7ff
        case .weed: 0xd9efe3
        }
    }
    var color: Color {
        Color(.sRGB, red: Double((rgb >> 16) & 0xff) / 255,
              green: Double((rgb >> 8) & 0xff) / 255, blue: Double(rgb & 0xff) / 255, opacity: 1)
    }
}

/// Geometry for the experimental card. Offsets are from the report's bottom
/// trailing corner; screen points use AppKit's upward-positive y axis.
enum AskOverlayGeometry {
    static let width: CGFloat = 380
    static let minHeight: CGFloat = 150
    static let margin: CGFloat = 24
    static let flingThreshold: CGFloat = 450
    static let flingMinimumTravel: CGFloat = 80

    /// Preserve a chosen height; otherwise grow to content, never shrink it.
    static func contentHeight(current: CGFloat, ideal: CGFloat, reportHeight: CGFloat, manual: Bool) -> CGFloat {
        guard !manual, ideal.isFinite, ideal > 0, reportHeight > 0 else { return current }
        let ceiling = max(minHeight, min(360, reportHeight - margin))
        return max(current, min(ceiling, max(minHeight, ideal)))
    }

    static func manualSize(initialized: Bool, manual: Bool, hadSavedHeight: Bool) -> Bool {
        initialized ? manual : hadSavedHeight
    }

    /// Smoothly limit the visual displacement without moving the resting pin.
    static func fishOffset(_ force: CGSize, limit: CGFloat = 6) -> CGSize {
        let length = hypot(force.width, force.height)
        guard length > 0, limit > 0 else { return .zero }
        let scale = limit * tanh(length / limit) / length
        return CGSize(width: force.width * scale, height: force.height * scale)
    }

    static func hoverForce(location: CGPoint, size: CGFloat = 60) -> CGSize {
        guard size > 0 else { return .zero }
        return CGSize(width: 7 * (location.x - size / 2) / (size / 2),
                      height: 7 * (location.y - size / 2) / (size / 2))
    }

    static func scrollForce(_ delta: CGFloat) -> CGSize {
        CGSize(width: 0, height: 7 * tanh(delta / 35))
    }

    // AppKit screen coordinates do not move when the SwiftUI card moves.
    static func screenTranslation(from start: CGPoint, to current: CGPoint) -> CGSize {
        CGSize(width: current.x - start.x, height: start.y - current.y)
    }

    static func clamp(_ offset: CGSize, size: CGSize, height: CGFloat, width: CGFloat = 380) -> CGSize {
        guard size.width > 0, size.height > 0 else { return offset }
        return CGSize(width: min(0, max(min(0, margin + width - size.width), offset.width)),
                      height: min(0, max(min(0, margin + height - size.height), offset.height)))
    }

    /// Keep the card over the same window-content point as the trailing and
    /// bottom edges move; only clamp when an edge would otherwise cover it.
    static func preservingPosition(_ offset: CGSize, from old: CGSize, to size: CGSize,
                                   height: CGFloat, width: CGFloat = 380) -> CGSize {
        guard size.width > 0, size.height > 0 else { return offset }
        let adjusted = old.width > 0 && old.height > 0
            ? CGSize(width: offset.width - (size.width - old.width),
                     height: offset.height - (size.height - old.height)) : offset
        return clamp(adjusted, size: size, height: height, width: width)
    }

    static func tearOff(window: CGRect, pointer: CGPoint, translation: CGSize, predicted: CGSize) -> Bool {
        if !window.contains(pointer) { return true }
        let dx = predicted.width - translation.width, dy = predicted.height - translation.height
        guard hypot(translation.width, translation.height) >= flingMinimumTravel,
              hypot(dx, dy) >= flingThreshold else { return false }
        return !window.contains(CGPoint(x: pointer.x + dx, y: pointer.y - dy))
    }

    static func tearOffPoint(window: CGRect, pointer: CGPoint, translation: CGSize, predicted: CGSize) -> CGPoint? {
        guard tearOff(window: window, pointer: pointer, translation: translation, predicted: predicted) else { return nil }
        if !window.contains(pointer) { return pointer }
        return CGPoint(x: pointer.x + predicted.width - translation.width,
                       y: pointer.y - (predicted.height - translation.height))
    }

    static func windowOrigin(point: CGPoint, size: CGSize, visible: CGRect) -> CGPoint {
        let maxX = max(visible.minX, visible.maxX - size.width)
        let maxY = max(visible.minY, visible.maxY - size.height)
        return CGPoint(x: min(max(point.x - size.width / 2, visible.minX), maxX),
                       y: min(max(point.y - size.height + 20, visible.minY), maxY))
    }

    static func resized(height: CGFloat, bottom: CGFloat, delta: CGFloat, top: Bool,
                        available: CGFloat) -> (height: CGFloat, bottom: CGFloat) {
        // Limit against the edge being dragged, keeping the opposite edge
        // fixed even when the card is already away from the report edge.
        let maxHeight = max(minHeight, top ? available - margin + bottom : height - bottom)
        let next = min(maxHeight, max(minHeight, height + (top ? -delta : delta)))
        return (next, top ? bottom : bottom + next - height)
    }
}

private struct AskCardMeasurements: Equatable {
    var header: CGFloat = 0
    var conversation: CGFloat = 0
    var composer: CGFloat = 0
}

private struct AskCardMeasurementsKey: PreferenceKey {
    static let defaultValue = AskCardMeasurements()
    static func reduce(value: inout AskCardMeasurements, nextValue: () -> AskCardMeasurements) {
        let next = nextValue()
        value.header = max(value.header, next.header)
        value.conversation = max(value.conversation, next.conversation)
        value.composer = max(value.composer, next.composer)
    }
}

private struct AskCardMeasure: View {
    enum Part { case header, conversation, composer }
    let part: Part
    var body: some View {
        GeometryReader { geometry in
            Color.clear.preference(key: AskCardMeasurementsKey.self, value: value(geometry.size.height))
        }
        .allowsHitTesting(false)
        .accessibilityHidden(true)
    }
    private func value(_ height: CGFloat) -> AskCardMeasurements {
        switch part {
        case .header: AskCardMeasurements(header: height)
        case .conversation: AskCardMeasurements(conversation: height)
        case .composer: AskCardMeasurements(composer: height)
        }
    }
}

/// The experimental native layer belongs to the report, not its web page.
struct AskOverlay: View {
    @ObservedObject private var host = AskHost.shared
    let bridge: BridgeHandler
    let reportSize: CGSize
    let openWindow: () -> Void
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @AppStorage("BristlenoseDebugAskX") private var savedX = 0.0
    @AppStorage("BristlenoseDebugAskY") private var savedY = 0.0
    @AppStorage("BristlenoseDebugAskHeight") private var savedHeight = 210.0
    @AppStorage("BristlenoseDebugAskManualSize") private var manualSize = false
    @AppStorage("BristlenoseDebugAskSizeInitialized") private var sizeInitialized = false
    @AppStorage("BristlenoseDebugAskFishColor") private var fishColor = AskFishDiskColor.sand.rawValue
    @State private var resting = CGSize.zero
    @State private var chosenHeight: CGFloat = 210
    @State private var measuredContentHeight: CGFloat = 0
    @State private var dragStart: CGSize?
    @State private var dragStartPointer: CGPoint?
    @State private var resizeStart: (height: CGFloat, bottom: CGFloat)?
    @State private var resizeStartPointer: CGPoint?
    @State private var restored = false
    @State private var movedFish = false
    @State private var hoverForce = CGSize.zero
    @State private var scrollForce = CGSize.zero
    @State private var kickGeneration = 0
    @Namespace private var askSurface

    @ViewBuilder private var fishBackground: some View {
        if reduceMotion {
            Circle().fill(AskFishDiskColor.resolve(fishColor).color)
        } else {
            Circle().fill(AskFishDiskColor.resolve(fishColor).color).matchedGeometryEffect(id: "ask-surface", in: askSurface)
        }
    }

    @ViewBuilder private func fishImage(size: CGFloat) -> some View {
        let image = Image("ask-fish").resizable().scaledToFit()
            .frame(width: size, height: size).clipShape(Circle())
        if reduceMotion {
            image
        } else {
            image.matchedGeometryEffect(id: "ask-fish-image", in: askSurface)
        }
    }

    @ViewBuilder private var cardBackground: some View {
        if reduceMotion {
            RoundedRectangle(cornerRadius: 16).fill(.regularMaterial)
        } else {
            RoundedRectangle(cornerRadius: 16).fill(.regularMaterial)
                .matchedGeometryEffect(id: "ask-surface", in: askSurface)
        }
    }

    private var cardHeight: CGFloat {
        min(max(AskOverlayGeometry.minHeight, chosenHeight), max(AskOverlayGeometry.minHeight, reportSize.height - 24))
    }

    private func persistPosition() {
        savedX = Double(resting.width)
        savedY = Double(resting.height)
    }

    private func growToContent() {
        guard restored, host.session.bridge === bridge, host.presentation == .composer,
              dragStart == nil, resizeStart == nil else { return }
        let height = AskOverlayGeometry.contentHeight(current: chosenHeight, ideal: measuredContentHeight,
                                                       reportHeight: reportSize.height, manual: manualSize)
        guard height > chosenHeight + 0.5 else { return }
        withAnimation(reduceMotion ? nil : .spring(response: 0.35, dampingFraction: 0.85)) {
            chosenHeight = height
            resting = AskOverlayGeometry.clamp(resting, size: reportSize, height: height)
        }
        savedHeight = Double(height)
        persistPosition()
    }

    private func cancelReportReveal() {
        bridge.webView?.evaluateJavaScript("window.__bristlenoseAgent?.cancelReveal()")
    }

    private func kickFish(_ delta: CGFloat) {
        guard !reduceMotion, dragStart == nil else { return }
        kickGeneration += 1
        let generation = kickGeneration
        withAnimation(.interpolatingSpring(stiffness: 220, damping: 20)) {
            scrollForce = AskOverlayGeometry.scrollForce(delta)
        }
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.12) {
            guard generation == kickGeneration else { return }
            withAnimation(.interpolatingSpring(stiffness: 220, damping: 20)) { scrollForce = .zero }
        }
    }

    private func drag(card: Bool) -> some Gesture {
        DragGesture(minimumDistance: 4, coordinateSpace: .global)
            .onChanged { value in
                if dragStart == nil {
                    cancelReportReveal()
                    dragStart = resting
                    let pointer = NSEvent.mouseLocation
                    dragStartPointer = CGPoint(x: pointer.x - value.translation.width,
                                               y: pointer.y + value.translation.height)
                }
                if !card {
                    movedFish = true
                    hoverForce = .zero
                    scrollForce = .zero
                    kickGeneration += 1
                }
                guard let start = dragStart, let pointer = dragStartPointer else { return }
                let translation = AskOverlayGeometry.screenTranslation(from: pointer, to: NSEvent.mouseLocation)
                // Do not clamp during tracking: that makes the card lag and
                // jump when the pointer moves past a report edge.
                resting = CGSize(width: start.width + translation.width,
                                 height: start.height + translation.height)
            }
            .onEnded { value in
                let translation = dragStartPointer.map {
                    AskOverlayGeometry.screenTranslation(from: $0, to: NSEvent.mouseLocation)
                } ?? value.translation
                let predicted = CGSize(width: translation.width + value.predictedEndTranslation.width - value.translation.width,
                                       height: translation.height + value.predictedEndTranslation.height - value.translation.height)
                dragStart = nil
                dragStartPointer = nil
                if !card { DispatchQueue.main.asyncAfter(deadline: .now() + 0.15) { movedFish = false } }
                if let window = bridge.webView?.window,
                   let point = AskOverlayGeometry.tearOffPoint(window: window.frame, pointer: NSEvent.mouseLocation,
                                                               translation: translation, predicted: predicted) {
                    resting = AskOverlayGeometry.clamp(resting, size: reportSize, height: card ? cardHeight : 60,
                                                       width: card ? AskOverlayGeometry.width : 60)
                    persistPosition()
                    host.attach(bridge)
                    host.pendingWindowPoint = point
                    host.presentation = .window
                    openWindow()
                    return
                }
                resting = AskOverlayGeometry.clamp(resting, size: reportSize, height: card ? cardHeight : 60,
                                                   width: card ? AskOverlayGeometry.width : 60)
                persistPosition()
                growToContent()
            }
    }

    private func resize(top: Bool) -> some Gesture {
        DragGesture(minimumDistance: 1, coordinateSpace: .global)
            .onChanged { value in
                if resizeStart == nil {
                    cancelReportReveal()
                    manualSize = true
                    resizeStart = (cardHeight, resting.height)
                    let pointer = NSEvent.mouseLocation
                    resizeStartPointer = CGPoint(x: pointer.x - value.translation.width,
                                                 y: pointer.y + value.translation.height)
                }
                guard let start = resizeStart, let pointer = resizeStartPointer else { return }
                let translation = AskOverlayGeometry.screenTranslation(from: pointer, to: NSEvent.mouseLocation)
                let next = AskOverlayGeometry.resized(height: start.height, bottom: start.bottom,
                                                      delta: translation.height, top: top,
                                                      available: reportSize.height)
                chosenHeight = next.height
                resting.height = next.bottom
                resting = AskOverlayGeometry.clamp(resting, size: reportSize, height: next.height)
            }
            .onEnded { _ in resizeStart = nil; resizeStartPointer = nil; savedHeight = Double(chosenHeight); persistPosition() }
    }

    private func resizeEdge(top: Bool) -> some View {
        Color.clear.frame(height: 8).contentShape(Rectangle())
            .onHover { inside in if inside { NSCursor.resizeUpDown.set() } else { NSCursor.arrow.set() } }
            .onDisappear { NSCursor.arrow.set() }
            .gesture(resize(top: top))
            .accessibilityHidden(true)
    }

    var body: some View {
        let ownsSession = host.session.bridge === bridge
        let mode = ownsSession ? host.presentation : .fish
        Group {
            if mode == .fish {
                Button {
                    if movedFish { movedFish = false; return }
                    host.attach(bridge)
                    withAnimation(reduceMotion ? .easeInOut(duration: 0.15) : .spring(response: 0.4, dampingFraction: 0.8)) {
                        resting = AskOverlayGeometry.clamp(resting, size: reportSize, height: cardHeight)
                        host.presentation = .composer
                    }
                } label: {
                    ZStack {
                        fishBackground
                        fishImage(size: 50).blendMode(.multiply)
                    }
                        .frame(width: 60, height: 60).compositingGroup()
                        .shadow(radius: 5, y: 2)
                        .offset(AskOverlayGeometry.fishOffset(CGSize(width: hoverForce.width + scrollForce.width,
                                                                    height: hoverForce.height + scrollForce.height)))
                }
                .buttonStyle(.plain).contentShape(Rectangle()).help("Ask").accessibilityLabel("Ask")
                .onContinuousHover { phase in
                    guard !reduceMotion, dragStart == nil else { return }
                    withAnimation(.interpolatingSpring(stiffness: 220, damping: 20)) {
                        switch phase {
                        case .active(let location): hoverForce = AskOverlayGeometry.hoverForce(location: location)
                        case .ended: hoverForce = .zero
                        }
                    }
                }
                .simultaneousGesture(drag(card: false))
                .contextMenu {
                    Menu("Disk Colour") {
                        ForEach(AskFishDiskColor.allCases, id: \.rawValue) { option in
                            Button { fishColor = option.rawValue } label: {
                                if option == AskFishDiskColor.resolve(fishColor) {
                                    Label(option.title, systemImage: "checkmark")
                                } else {
                                    Text(option.title)
                                }
                            }
                        }
                    }
                    Button("Hide Ask") { host.attach(bridge); host.presentation = .hidden }
                }
            } else if mode == .composer {
                VStack(spacing: 0) {
                    HStack {
                        Button { host.presentation = .fish } label: {
                            fishImage(size: 26)
                        }.help("Fold Ask to fish").accessibilityLabel("Fold Ask to fish")
                        Text("Ask in the small window").font(.headline).frame(maxWidth: .infinity, alignment: .leading)
                            .contentShape(Rectangle()).gesture(drag(card: true))
                        Button { host.session.reset(); host.draft = "" } label: { Image(systemName: "square.and.pencil") }
                            .help("New Ask Chat")
                        Button { host.presentation = .window; openWindow() } label: { Image(systemName: "arrow.up.right.square") }
                            .help("Open Ask in New Window")
                    }
                    .buttonStyle(.plain).padding(10)
                    .background(AskCardMeasure(part: .header))
                    AskPanelView(session: host.session, draft: $host.draft)
                        .frame(maxHeight: .infinity)
                }
                .onPreferenceChange(AskCardMeasurementsKey.self) { measured in
                    guard measured.header > 0, measured.conversation > 0, measured.composer > 0 else { return }
                    measuredContentHeight = measured.header + measured.conversation + measured.composer
                    growToContent()
                }
                .frame(width: AskOverlayGeometry.width, height: cardHeight)
                .background(cardBackground)
                .background(AskCoverageProbe(bridge: bridge))
                .clipShape(RoundedRectangle(cornerRadius: 16)).shadow(radius: 10, y: 4)
                .overlay(alignment: .top) { resizeEdge(top: true) }
                .overlay(alignment: .bottom) { resizeEdge(top: false) }
                .onExitCommand { host.presentation = .fish }
            }
        }
        .padding(12)
        .offset(x: resting.width, y: resting.height)
        .background(AskFishScrollProbe(bridge: bridge, enabled: mode == .fish && !reduceMotion && dragStart == nil,
                                       kick: kickFish))
        .animation(reduceMotion ? .easeInOut(duration: 0.15) : .spring(response: 0.4, dampingFraction: 0.8), value: mode)
        .onAppear {
            guard !restored else { return }
            let domain = Bundle.main.bundleIdentifier.flatMap { UserDefaults.standard.persistentDomain(forName: $0) }
            let hadSavedHeight = domain?["BristlenoseDebugAskHeight"] != nil
            manualSize = AskOverlayGeometry.manualSize(initialized: sizeInitialized, manual: manualSize,
                                                       hadSavedHeight: hadSavedHeight)
            sizeInitialized = true
            chosenHeight = CGFloat(savedHeight)
            resting = AskOverlayGeometry.clamp(CGSize(width: savedX, height: savedY),
                                               size: reportSize, height: 60, width: 60)
            restored = true
            growToContent()
        }
        .onChange(of: reportSize) { old, size in
            guard restored, dragStart == nil, resizeStart == nil, size.width > 0, size.height > 0 else { return }
            let card = host.session.bridge === bridge && host.presentation == .composer
            resting = AskOverlayGeometry.preservingPosition(resting, from: old, to: size,
                                                           height: card ? cardHeight : 60,
                                                           width: card ? AskOverlayGeometry.width : 60)
            persistPosition()
            growToContent()
        }
        .onChange(of: reduceMotion) { _, enabled in
            if enabled { hoverForce = .zero; scrollForce = .zero; kickGeneration += 1 }
        }
    }
}

struct AskPanelView: View {
    @ObservedObject var session: AskSession
    @Binding var draft: String
    @FocusState private var composerFocused: Bool
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    var body: some View {
        transcript
            .safeAreaInset(edge: .bottom, spacing: 0) {
                composer
                    .padding(.horizontal, 12)
                    .padding(.top, 8)
                    .padding(.bottom, 10)
                    .background(.bar)
                    .background(AskCardMeasure(part: .composer))
            }
            .defaultFocus($composerFocused, draft.isEmpty)
            .task {
                guard draft.isEmpty else { return }
                await Task.yield()
                guard draft.isEmpty else { return }
                composerFocused = true
            }
    }

    // MARK: Transcript

    private var transcript: some View {
        ScrollViewReader { proxy in
            ScrollView {
                LazyVStack(alignment: .leading, spacing: 10) {
                    ForEach(session.items) { item in
                        AskRow(item: item, session: session, latestLive: isLatestLive(item)).id(item.id)
                    }
                    if let line = reachLine {
                        Text(line)
                            .foregroundStyle(.secondary)
                    }
                    if session.busy {
                        ProgressView()
                            .controlSize(.small)
                            .accessibilityLabel("Working")
                    }
                    Color.clear.frame(height: 1).id("bottom")
                }
                .padding(14)
                .frame(maxWidth: .infinity, alignment: .leading)
                .background(AskCardMeasure(part: .conversation))
            }
            .onChange(of: session.items.count) { _, _ in
                if reduceMotion {
                    proxy.scrollTo("bottom", anchor: .bottom)
                } else {
                    withAnimation { proxy.scrollTo("bottom", anchor: .bottom) }
                }
            }
        }
    }

    /// Only the newest waiting card answers ⌘↩ and Esc.
    private func isLatestLive(_ item: AskItem) -> Bool {
        guard case .preview(let p) = item, p.state == .waiting else { return false }
        for other in session.items.reversed() {
            if case .preview(let q) = other, q.state == .waiting { return q.id == p.id }
        }
        return false
    }

    // MARK: Composer

    private var composer: some View {
        VStack(alignment: .trailing, spacing: 6) {
            HStack(alignment: .bottom, spacing: 8) {
                TextField("Ask about this study", text: $draft,
                          prompt: Text("Ask about this study").foregroundStyle(.quaternary), axis: .vertical)
                    .textFieldStyle(.plain)
                    .lineLimit(1...6)
                    .focused($composerFocused)
                    .onSubmit(send)
                sendOrStop
            }
            .padding(10)
            .background(
                RoundedRectangle(cornerRadius: 12)
                    .fill(Color(nsColor: .textBackgroundColor))
                    .shadow(color: .black.opacity(0.15), radius: 6, y: 3)
            )
            Text(session.route.displayName)
                .foregroundStyle(.secondary)
                .accessibilityLabel("Model: \(session.route.displayName)")
        }
    }

    /// One button whose meaning follows the turn, so focus survives the swap.
    private var sendOrStop: some View {
        Button(action: session.busy ? session.stop : send) {
            Image(systemName: session.busy ? "stop.fill" : "arrow.up")
                .font(.system(size: session.busy ? 11 : 12, weight: .bold))
                .frame(width: 24, height: 24)
                .background(Circle().fill(buttonFill))
                .foregroundStyle(session.busy ? Color(nsColor: .windowBackgroundColor) : .white)
        }
        .buttonStyle(.plain)
        .disabled(!session.busy && !canSend)
        .help(session.busy ? "Stop (⌘.)" : "Send")
        .accessibilityLabel(session.busy ? "Stop" : "Send")
        .keyboardShortcut(session.busy ? KeyboardShortcut(".", modifiers: .command) : nil)
    }

    private var buttonFill: Color {
        if session.busy { return Color.primary.opacity(0.8) }
        return canSend ? Color.accentColor : Color(nsColor: .tertiaryLabelColor)
    }

    private var canSend: Bool {
        !draft.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty && session.reach == .ready
            && !session.isApplying
    }

    /// Why a question can't go yet, said before it is typed, not after.
    private var reachLine: String? {
        switch session.reach {
        case .ready: return nil
        case .noStudy: return "Open a study to ask about it."
        case .loading: return "Waiting for the study's report to load."
        case .notShowing: return "This study's report isn't showing, so there's nothing to ask about yet."
        }
    }

    private func send() {
        guard canSend, !session.busy else { return }
        if session.send(draft) { draft = "" }
    }

}

/// The transcript without the scroll view or composer, for the harness's
/// screenshot (ImageRenderer draws no ScrollView content).
struct AskTranscriptSnapshot: View {
    @ObservedObject var session: AskSession

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            ForEach(session.items) { AskRow(item: $0, session: session, latestLive: false) }
        }
        .padding(14)
        .frame(width: 360, alignment: .leading)
        .background(Color(nsColor: .windowBackgroundColor))
    }
}

/// One row of the transcript.
struct AskRow: View {
    let item: AskItem
    @ObservedObject var session: AskSession
    let latestLive: Bool

    var body: some View {
        switch item {
        case .user(_, let text):
            Text(text)
                .padding(.horizontal, 10).padding(.vertical, 6)
                .background(RoundedRectangle(cornerRadius: 10).fill(Color.secondary.opacity(0.12)))
                .frame(maxWidth: .infinity, alignment: .trailing)
                .textSelection(.enabled)
                .accessibilityLabel("You: \(text)")
        case .step(_, let text):
            Label(text, systemImage: "checkmark")
                .font(.callout)
                .foregroundStyle(.secondary)
        case .answer(_, let segments, let next, let dropped):
            VStack(alignment: .leading, spacing: 8) {
                answerText(segments)
                if dropped > 0 {
                    Text(dropped == 1 ? "1 reference couldn’t be shown." : "\(dropped) references couldn’t be shown.")
                        .font(.caption).foregroundStyle(.secondary)
                }
                if !next.isEmpty {
                    // Stacked, never squeezed: a label is never truncated
                    // (docs/design-control-labels.md).
                    VStack(alignment: .leading, spacing: 6) {
                        ForEach(next, id: \.handle) { ref in
                            Button(ref.label) { session.open(ref) }
                                .buttonStyle(.bordered)
                                .controlSize(.small)
                                .fixedSize(horizontal: true, vertical: false)
                                .accessibilityLabel(ref.spokenLabel)
                        }
                    }
                }
            }
        case .preview(let preview):
            previewCard(preview)
        case .notice(_, let text, let kind):
            switch kind {
            case .stopped, .info:
                Text(text).font(.callout).foregroundStyle(.secondary)
            case .error:
                Label(text, systemImage: "exclamationmark.triangle.fill")
                    .symbolRenderingMode(.multicolor)
                    .font(.callout)
            }
        }
    }

    private func answerText(_ segments: [AskSegment]) -> some View {
        var text = AttributedString()
        for segment in segments {
            switch segment {
            case .text(let s):
                text += AttributedString(s)
            case .ref(let ref):
                var link = AttributedString(ref.label)
                link.link = URL(string: "askref://\(ref.handle)")
                if ref.kind == "quote" { link.font = .body.monospacedDigit() }
                text += link
            }
        }
        var view = AnyView(Text(text)
            .textSelection(.enabled)
            .fixedSize(horizontal: false, vertical: true)
            .environment(\.openURL, OpenURLAction { url in
                guard url.scheme == "askref", let handle = url.host else { return .discarded }
                for case .ref(let r) in segments where r.handle == handle {
                    session.open(r)
                    break
                }
                return .handled
            }))
        // VoiceOver reaches each reference as a named action on the answer.
        for case .ref(let r) in segments {
            view = AnyView(view.accessibilityAction(named: r.spokenLabel) { session.open(r) })
        }
        return view
    }

    // MARK: Preview card (mockup frames 4a–4c)

    @ViewBuilder
    private func previewCard(_ p: AskPreview) -> some View {
        let n = p.ids.count
        let quotes = n == 1 ? "1 quote" : "\(n) quotes"
        VStack(alignment: .leading, spacing: 8) {
            Text(n == 1 ? "Hide 1 quote?" : "Hide \(n) quotes?")
                .font(.headline)
            Text(bodyLine(p, quotes: quotes))
                .font(.callout)
                .foregroundStyle(.secondary)
            VStack(alignment: .leading, spacing: 4) {
                ForEach(p.sample, id: \.handle) { ref in
                    Button(ref.label) { session.open(ref) }
                        .buttonStyle(.link)
                        .accessibilityLabel(ref.spokenLabel)
                }
            }
            Button(n == 1 ? "Show It in Quotes" : "Show All \(n) in Quotes") { session.showAll(p) }
                .buttonStyle(.bordered)
                .controlSize(.small)
                .fixedSize(horizontal: true, vertical: false)
            switch p.state {
            case .waiting, .failed:
                if p.state == .failed {
                    Label("Couldn’t save this change. Nothing changed.", systemImage: "exclamationmark.triangle.fill")
                        .symbolRenderingMode(.multicolor)
                        .font(.callout)
                }
                ViewThatFits(in: .horizontal) {
                    HStack { Spacer(); cardButtons(p) }
                    VStack(alignment: .trailing) { cardButtons(p) }
                }
            case .applying:
                HStack {
                    Spacer()
                    Button("Cancel") {}.disabled(true)
                    Button(n == 1 ? "Hiding…" : "Hiding…") {}.disabled(true)
                }
            case .applied(let hid):
                VStack(alignment: .leading, spacing: 2) {
                    Text(hid == n ? "Hid \(quotes)." : "Hid \(hid) of \(quotes).")
                    Text("Edit ▸ Undo Hide puts them back.")
                        .foregroundStyle(.secondary)
                }
                .font(.callout)
            case .alreadyHidden:
                Text("These quotes were already hidden. Nothing changed.").font(.callout).foregroundStyle(.secondary)
            case .cancelled:
                Text("Cancelled. Nothing changed.").font(.callout).foregroundStyle(.secondary)
            case .expired:
                Text("Not applied. Nothing changed.").font(.callout).foregroundStyle(.secondary)
            }
        }
        .padding(12)
        .background(RoundedRectangle(cornerRadius: 10).strokeBorder(Color.secondary.opacity(0.3)))
    }

    private func bodyLine(_ p: AskPreview, quotes: String) -> String {
        let from = p.sessions == 1 ? "1 session" : "\(p.sessions) sessions"
        if let total = p.studyTotal {
            return "\(quotes) from \(from), of \(total) quotes in the study."
        }
        return "\(quotes) from \(from)."
    }

    @ViewBuilder
    private func cardButtons(_ p: AskPreview) -> some View {
        let n = p.ids.count
        // No default button (states P1): ⌘↩ and Esc on the newest card only.
        Button("Cancel") { session.cancel(p) }
            .keyboardShortcut(latestLive ? KeyboardShortcut.cancelAction : nil)
            .disabled(session.busy)
            .fixedSize(horizontal: true, vertical: false)
        Button(n == 1 ? "Hide 1 Quote" : "Hide \(n) Quotes") { session.confirm(p) }
            .keyboardShortcut(latestLive ? KeyboardShortcut(.return, modifiers: .command) : nil)
            .disabled(session.busy)
            .help("⌘↩")
            .fixedSize(horizontal: true, vertical: false)
    }
}
#endif
