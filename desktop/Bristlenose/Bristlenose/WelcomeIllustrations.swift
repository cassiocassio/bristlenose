import SwiftUI
import WebKit
import Combine

// MARK: - Welcome-screen illustrations
//
// One tiny looping illustration per rotator-cell pool item — five for the
// "Scientific background" cell (design-welcome-screen.md §Cell 2) and five for
// "Study tools" (design-welcome-studytools-illustrations.md).
//
// Science cell (decisions agreed with Martin, TF-play):
//   1 Seven sentiments      → native SwiftUI fan (SentimentFanView)
//   2 Signals               → webview (the real signal card + trainboard flip)
//   3 Dignity               → webview (the strike-and-collapse quote)
//   4 Source books          → native SwiftUI hat-tip shelf, one cell, synced caption (BookShelfView)
//   5 Emergent themes       → webview (the two-theme swoop, EmergentThemesView).
//                             NOT the real ShoalView boids — that's the delight /
//                             analysing screensaver, which wants a big canvas.
// Study tools: AutoCode · Codebooks (manual tags) · Tag · Star & hide ·
//   Connect an AI agent · Send to Miro — webviews (see that brief's build-target
//   section) — and Ingest · Video clips, native SwiftUI (SF Symbols + SF Pro,
//   replacing the last PNG screenshots on 14 Aug 2026).
//
// Native pieces use exact-ish fonts (SF Mono for the chips); the webviews reuse
// the mockup CSS/JS verbatim — slight font-rendering differences accepted.
// All are decorative — accessibilityHidden, inert, reduce-motion aware — except
// BookShelfView, which carries real content and stays accessible.

/// Which illustration a Welcome-screen rotator slot carries (`.none` = plain text slot).
enum WelcomeIllustration: Equatable {
    case none, sentimentFan, books, emergentThemes, quote, signal,
         autocode, manualTags, tag, starHide, agentChat, ingest, clips, miro, timeline
}

/// sRGB colour from a 0xRRGGBB literal (file-private helper).
private func rgb(_ v: UInt) -> Color {
    Color(.sRGB,
          red: Double((v >> 16) & 0xff) / 255,
          green: Double((v >> 8) & 0xff) / 255,
          blue: Double(v & 0xff) / 255)
}

// MARK: - 1 · Seven sentiments (native — 2-row deal)

/// The seven sentiment chips rest as a readable two-row grid (the codebook-badge
/// look) and animate by dealing out from a gathered deck and gathering back,
/// staggered per chip. Words stay upright; widths are measured so the rows centre
/// and fill the slot without crashing into the surrounding text. Chip typography
/// matches the report badge (SF Mono + the sentiment colour tokens).
struct SentimentFanView: View {
    @EnvironmentObject private var i18n: I18n
    @Environment(\.colorScheme) private var scheme
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.welcomeAnimationActive) private var active
    @Environment(\.welcomeTurnDone) private var turnDone
    @State private var sizes: [Int: CGSize] = [:]
    @State private var dealt = false
    @State private var curtain = 0.0   // blank until the first turn decides (WelcomeCurtain.pass)

    /// `sentiment` is the canonical sentiment id — the value stored in the DB and sent
    /// to the LLM — resolved through `enums.sentiment.*` for display, exactly as
    /// the report's own badges do (`Badge.tsx`, `SignalsPage.tsx`). These were
    /// hardcoded English until 21 Sep 2026, so the card *explaining* the seven
    /// sentiments was the one place in a Turkish app that did not speak Turkish.
    private struct Chip { let sentiment: String; let fgL, fgD, bgL, bgD: UInt }
    private let chips: [Chip] = [
        .init(sentiment: "frustration",  fgL: 0xea580c, fgD: 0xfb923c, bgL: 0xfff7ed, bgD: 0x2d1d0e),
        .init(sentiment: "confusion",    fgL: 0xdc2626, fgD: 0xf87171, bgL: 0xfef2f2, bgD: 0x2d1515),
        .init(sentiment: "doubt",        fgL: 0x7c3aed, fgD: 0xa78bfa, bgL: 0xf5f3ff, bgD: 0x1e1533),
        .init(sentiment: "surprise",     fgL: 0xd97706, fgD: 0xfbbf24, bgL: 0xfffbeb, bgD: 0x2d2305),
        .init(sentiment: "satisfaction", fgL: 0x16a34a, fgD: 0x4ade80, bgL: 0xf0fdf4, bgD: 0x0f2918),
        .init(sentiment: "delight",      fgL: 0x059669, fgD: 0x34d399, bgL: 0xecfdf5, bgD: 0x0d261c),
        .init(sentiment: "confidence",   fgL: 0x2563eb, fgD: 0x60a5fa, bgL: 0xeff6ff, bgD: 0x111d2e),
    ]
    // 4 / 3 two-row split in valence order; row bands + gap mirror the mockup.
    private let topRow = [0, 1, 2, 3]
    private let bottomRow = [4, 5, 6]
    private let gap: CGFloat = 8
    private static var tempo: Double { WelcomeTempo.stretch(for: .sentimentFan) }

    var body: some View {
        GeometryReader { geo in
            ZStack {
                ForEach(chips.indices, id: \.self) { i in
                    chipView(i)
                        .background(sizeReader(i))
                        .offset(dealt ? homeOffset(i, in: geo.size) : .zero)   // deck = centre
                        .zIndex(Double(i))
                        .animation(reduceMotion ? nil
                                   : .easeInOut(duration: 1.0 * Self.tempo).delay(Double(i) * 0.12 * Self.tempo),
                                   value: dealt)                                // per-chip deal stagger, on the group tempo
                }
            }
            .frame(width: geo.size.width, height: geo.size.height)
            // Shrink to fit rather than run off the slot. English is the
            // narrowest layout this grid will ever be asked to draw: measured
            // 21 Sep 2026, tr is +24% on the widest row and pl +22%, both past
            // the +20% budget `design-welcome-screen.md` records for this
            // screen. Withholding a translation to protect a pixel budget is
            // the wrong trade — the grid gives way instead.
            .scaleEffect(fitScale(in: geo.size), anchor: .center)
        }
        .onPreferenceChange(SentimentChipSizeKey.self) { sizes = $0 }
        .opacity(curtain)
        .accessibilityHidden(true)
        .task(id: active && !reduceMotion) { await drive() }
    }

    /// One deal per turn, ending on the open fan — the readable grid IS the point, so
    /// it is the frame to hold. The old loop gathered the chips back up afterwards to
    /// be ready for the next lap, and the baton cut that lap at 83% every time.
    private func drive() async {
        let blank = curtain == 0
        guard active && !reduceMotion else {
            await WelcomeCurtain.rest(fromBlank: blank, reduceMotion: reduceMotion,
                                      paint: { dealt = true }, fade: { v, d in withAnimation(.easeInOut(duration: d)) { curtain = v } })
            return
        }
        await WelcomeCurtain.pass(
            .sentimentFan, fromBlank: blank,
            fade: { v, d in withAnimation(.easeInOut(duration: d)) { curtain = v } },
            open: { dealt = false },                       // gathered, as a deck
            play: {
                await MainActor.run { dealt = true }
                // The deal is an implicit `.animation` on each chip's offset, so there is
                // nothing to await but its own length: one chip's duration plus the last
                // chip's stagger.
                try? await Task.sleep(for: .seconds((1.0 + Double(chips.count - 1) * 0.12) * Self.tempo))
            })
        if !Task.isCancelled { turnDone() }
    }

    private func chipView(_ i: Int) -> some View {
        let chip = chips[i]
        return Text(i18n.t("enums.sentiment." + chip.sentiment))
            .font(.system(size: 11, weight: .regular, design: .monospaced))
            .foregroundStyle(scheme == .dark ? rgb(chip.fgD) : rgb(chip.fgL))
            .padding(.horizontal, 6).padding(.vertical, 2)
            .background(RoundedRectangle(cornerRadius: 3)
                .fill(scheme == .dark ? rgb(chip.bgD) : rgb(chip.bgL)))
            .shadow(color: .black.opacity(scheme == .dark ? 0.45 : 0.12), radius: 1, y: 0.5)
            .fixedSize()
    }

    private func sizeReader(_ i: Int) -> some View {
        GeometryReader { p in
            Color.clear.preference(key: SentimentChipSizeKey.self, value: [i: p.size])
        }
    }

    /// Centre-relative offset for the dealt 2-row layout (deck = .zero = ZStack centre).
    /// 1 when the widest measured row fits, otherwise the ratio that makes it.
    /// Returns 1 before the first measurement pass, so the deal animation is
    /// never driven from a half-measured grid.
    private func fitScale(in size: CGSize) -> CGFloat {
        guard size.width > 0, sizes.count == chips.count else { return 1 }
        let widest: CGFloat = max(rowWidth(topRow), rowWidth(bottomRow))
        guard widest > size.width else { return 1 }
        return size.width / widest
    }

    /// Deliberately spelled out. The chained
    /// `[topRow, bottomRow].map { $0.map(…).reduce(…) + gap * CGFloat(…) }.max()`
    /// form is what a Swift `CGFloat` closure chain looks like when the type
    /// checker gives up — it compiled as "unable to type-check this expression
    /// in reasonable time" rather than as a type error, so the message names no
    /// type and points at the whole function.
    private func rowWidth(_ row: [Int]) -> CGFloat {
        var total: CGFloat = 0
        for index in row {
            total += sizes[index]?.width ?? 0
        }
        return total + gap * CGFloat(row.count - 1)
    }

    private func homeOffset(_ i: Int, in size: CGSize) -> CGSize {
        let row = topRow.contains(i) ? topRow : bottomRow
        let widths = row.map { sizes[$0]?.width ?? 0 }
        let total = widths.reduce(0, +) + gap * CGFloat(row.count - 1)
        let pos = row.firstIndex(of: i) ?? 0
        let before = widths.prefix(pos).reduce(0, +) + gap * CGFloat(pos)
        let dx = -total / 2 + before + (widths[pos] / 2)
        let dy = (topRow.contains(i) ? 0.34 : 0.66) * size.height - size.height / 2
        return CGSize(width: dx, height: dy)
    }
}

private struct SentimentChipSizeKey: PreferenceKey {
    static let defaultValue: [Int: CGSize] = [:]
    static func reduce(value: inout [Int: CGSize], nextValue: () -> [Int: CGSize]) {
        value.merge(nextValue(), uniquingKeysWith: { $1 })
    }
}

// MARK: - 4 · Book shelf (native — one synced cell for all the source books)

/// A single "thinking you can leverage" shelf: the source books overlap and
/// slide front-to-back, and the author + one-line contribution + Learn-more link
/// update in sync with whichever cover is on top. Each line states how that work
/// is in the product out of the box — a ready-made codebook, the themes method,
/// the sentiments — so the framework-vs-method distinction stays an
/// implementation detail. Extend by adding a `Book` + its `welcome-book-<slug>`
/// imageset. Real cover when the asset lands; typographic placeholder until then.
///
/// Bending: the caption and link hold fixed semantic sizes and shed WORDS when
/// the slot is short (clause cut, then ellipsis); only the cover fan scales,
/// because only it cannot reflow. Until 20 Aug 2026 a single `scaleEffect`
/// wrapped the lot, so a narrow window shrank the prose along with the covers.
struct BookShelfView: View {
    @EnvironmentObject var i18n: I18n
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @State private var front = 0

    // `line` and `titleKey` are KEYS; the author is a proper name and never
    // changes in any language.
    //
    // **A cover shows the local edition's title only where that edition
    // exists** (`design-welcome-illustrations-i18n.md` §7). Measured 22 Sep 2026
    // and extended after: Norman has ten local editions (de, es, fr, it, ja, ko,
    // pt-BR, ru, uk, zh-Hant), Braun & Clarke one (pl), Nielsen and Lazarus none
    // — each shipped as a `welcome-book-*` cover. So most
    // locales' value for `titleKey` is the English title, and that is correct
    // rather than untranslated. A translated title for a book with no
    // translation is a false claim the reader can act on: they go looking for
    // it and find nothing.
    //
    // German is the case that proves the per-book-per-language shape was right:
    // Vahlen keeps the ENGLISH main title and adds a German subtitle, so `de`
    // shows the same words as `en` and changes only its artwork.
    //
    // Title and artwork move together — the cover is an image of a specific
    // edition with its title drawn into the design, so a translated title over
    // English artwork is incoherent. `cover(_:)` resolves them as a pair.
    private struct Book {
        /// `linkKey` names what the link adds to the author above it, not "Learn more".
        /// Braun & Clarke share the Emergent themes slot's key: same place, same words.
        let author, titleKey, line, href, linkKey: String
        let spine: UInt
        var image: String? = nil
    }

    /// The cover asset for the reader's locale, falling back the way the
    /// strings do: exact locale, then its parent, then the English edition.
    ///
    /// The parent step is load-bearing rather than tidy. `zh-Hant-HK` is a thin
    /// override fork that carries only genuine HK-idiom differences, so it
    /// inherits `bookTitleNorman` from `zh-Hant` — the Traditional Chinese
    /// title. An exact-match-only lookup would then pair that title with the
    /// ENGLISH cover, and §7's rule is that title and artwork move together or
    /// not at all.
    private func cover(_ b: Book) -> NSImage? {
        guard let base = b.image else { return nil }
        var candidates = ["\(base)-\(i18n.locale)"]
        if let cut = i18n.locale.lastIndex(of: "-") {
            candidates.append("\(base)-\(i18n.locale[..<cut])")
        }
        candidates.append(base)
        return candidates.lazy.compactMap { NSImage(named: $0) }.first
    }
    // Hat-tip, not feature pitch — the themes / signals / sentiment cells show the
    // features; this shelf credits the thinking they stand on. Each line names the
    // contribution. (Links point at our docs today; a future affiliate link to the
    // book itself is the clickable-cover idea from the author outreach.)
    private let books: [Book] = [
        .init(author: "Don Norman", titleKey: "desktop.welcome.examples.bookTitleNorman",
              line: "norman",
              href: "https://bristlenose.app/docs/codebook-frameworks.html#design-and-usability-frameworks",
              linkKey: "desktop.welcome.home.bookLinks.codebook", spine: 0x334155, image: "welcome-book-norman"),
        .init(author: "Jakob Nielsen", titleKey: "desktop.welcome.examples.bookTitleNielsen",
              line: "nielsen",
              href: "https://bristlenose.app/docs/codebook-frameworks.html#design-and-usability-frameworks",
              linkKey: "desktop.welcome.home.bookLinks.codebook", spine: 0x0f5c9e, image: "welcome-book-nielsen"),
        .init(author: "Braun & Clarke", titleKey: "desktop.welcome.examples.bookTitleBraunClarke",
              line: "braunClarke",
              href: "https://bristlenose.app/docs/research-foundations.html#the-analysis-method",
              linkKey: "desktop.welcome.home.science.emergentThemes.link", spine: 0x7c3aed, image: "welcome-book-braun-clarke"),
        .init(author: "Richard Lazarus", titleKey: "desktop.welcome.examples.bookTitleLazarus",
              line: "lazarus",
              href: "https://bristlenose.app/docs/research-foundations.html#the-sentiment-taxonomy",
              linkKey: "desktop.welcome.home.bookLinks.sentimentTaxonomy", spine: 0xb45309, image: "welcome-book-lazarus"),
    ]
    private let cardW: CGFloat = 106     // 80×114 grown ~33% to use more of the cell
    private let cardH: CGFloat = 152
    private let off: CGFloat = 34        // horizontal peek between covers — more separation, less overlap
    /// Width the fan wants: one full cover plus a peek per extra cover.
    private var fanWidth: CGFloat { cardW + off * CGFloat(max(0, books.count - 1)) }
    /// Caption reserve: two lines of `.body`, held constant so the fan does not
    /// jump as the front cover changes and the line length with it.
    private let captionReserve: CGFloat = 38
    @Environment(\.welcomeAnimationActive) private var active
    @Environment(\.welcomeTurnDone) private var turnDone
    @State private var curtain = 0.0   // blank until the first turn decides (WelcomeCurtain.pass)

    var body: some View {
        let n = books.count
        let current = books[min(front, n - 1)]
        return VStack(alignment: .leading, spacing: 6) {
            caption(current)
            // The curtain falls on the FAN alone. The caption and the link
            // are content, not animation — a live link resting at 70% is a contrast
            // regression, and the caption already cross-fades on its own `.id`.
            //
            // `.compositingGroup()` is load-bearing: `.opacity` on a container fades
            // each LEAF, so at the 0.7 rest every cover (and its shadow) went 70% on
            // its own and the back covers showed through the front one — a resting
            // shelf that read as a cross-fade stuck halfway. Flatten, then fade.
            coverFan.compositingGroup().opacity(curtain)
            if let url = URL(string: current.href) {
                Link(i18n.t(current.linkKey) + " \u{2192}", destination: url)
                    .font(.callout)
                    .id("lnk-\(front)")
                    .transition(.opacity)
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .task(id: active && !reduceMotion) { await drive() }
    }

    /// One lap of the shelf per turn: every cover comes forward once, and the turn ends
    /// on a different book from the one it started on — so the resting shelf changes
    /// between turns without anything rotating while the cell is at rest.
    private func drive() async {
        let blank = curtain == 0
        guard active && !reduceMotion else {
            await WelcomeCurtain.rest(fromBlank: blank, reduceMotion: reduceMotion,
                                      paint: {}, fade: { v, d in withAnimation(.easeInOut(duration: d)) { curtain = v } })
            return
        }
        let n = books.count
        let dwell = 3.8 * WelcomeTempo.stretch(for: .books)
        await WelcomeCurtain.pass(
            .books, fromBlank: blank,
            fade: { v, d in withAnimation(.easeInOut(duration: d)) { curtain = v } },
            open: {},                                  // resumes from wherever the last turn left it
            play: {
                for _ in 0..<max(0, n - 1) {
                    try? await Task.sleep(for: .seconds(dwell))
                    if Task.isCancelled { return }
                    await MainActor.run {
                        withAnimation(.easeInOut(duration: 0.6)) { front = (front + 1) % n }
                    }
                }
            })
        if !Task.isCancelled { turnDone() }
    }

    // Caption — synced to the front cover, cross-fades on change.
    //
    // Fixed semantic sizes. It used to sit inside the whole-shelf `scaleEffect`
    // below, which meant a short cell shrank the PROSE: at the 700pt minimum
    // window the scale reaches 0.29, rendering `.title3` smaller than the
    // unscaled `.subheadline` cell tag beside it — the type hierarchy inverted.
    // Scaling is for the covers, which cannot reflow; text bends by losing
    // words, never by losing size. (docs/design-welcome-screen.md §2.)
    private func caption(_ b: Book) -> some View {
        let line = i18n.t("desktop.welcome.home.books." + b.line)
        return VStack(alignment: .leading, spacing: 2) {
            Text(b.author).font(.title3).fontWeight(.semibold)
            // Longest candidate that fits, in order. NO `.fixedSize` — that
            // would force each candidate to demand its full height and defeat
            // the fit test. The ellipsis is the last resort, not the first:
            // it is honest (`…` marks omission) but it promises a disclosure
            // this cell cannot offer, so a shorter complete reading wins.
            ViewThatFits(in: .vertical) {
                captionLine(line, limit: nil)
                if let short = WelcomeClauseFit.shortened(line) {
                    captionLine(short, limit: nil)
                }
                captionLine(line, limit: 2)
            }
            .frame(height: captionReserve, alignment: .topLeading)
        }
        .id("cap-\(front)")
        .transition(.opacity)
    }

    private func captionLine(_ s: String, limit: Int?) -> some View {
        Text(s)
            .font(.body).foregroundStyle(.secondary)
            .lineLimit(limit)
            .truncationMode(.tail)
            .frame(maxWidth: .infinity, alignment: .topLeading)
    }

    // The fan of covers — front on top, LEFT-aligned so it opens rightward.
    //
    // The ONLY thing that scales, and on BOTH axes: the fan is 208pt wide at
    // four covers while the science cell is ~165pt at minimum window size, so a
    // height-only scale drops the fourth cover off the edge. (The old
    // whole-shelf scale hid this by shrinking the fan horizontally too.)
    //
    // `aspectRatio` is load-bearing, not tidiness. `scaleEffect` is a DRAWING
    // transform — it never changes the frame the layout reserved. So when width
    // was the binding constraint the fan drew `cardH × widthRatio` tall inside a
    // frame the VStack had sized from leftover *height*, and the two disagreed:
    // the covers spilled downward over the Learn-more link, and the unused
    // reserve read as a gap under the caption. Giving the box the fan's natural
    // ratio makes the reserved frame and the drawn size the same thing, so one
    // `s` satisfies both axes and the VStack packs tight underneath.
    private var coverFan: some View {
        GeometryReader { geo in
            let s = min(1, geo.size.width / fanWidth, geo.size.height / cardH)
            ZStack {
                ForEach(books.indices, id: \.self) { i in
                    let d = ((i - front) % books.count + books.count) % books.count
                    bookCard(books[i])
                        .offset(x: CGFloat(d) * off)
                        .opacity(d > 3 ? 0 : 1 - Double(d) * 0.14)   // show up to 4; fade with depth
                        .zIndex(Double(100 - d))
                }
            }
            // topLeading on both: GeometryReader places content at the top, so a
            // centre anchor would scale about the midline of the unscaled box.
            .frame(width: fanWidth, height: cardH, alignment: .topLeading)
            .scaleEffect(s, anchor: .topLeading)
            .frame(width: geo.size.width, height: geo.size.height, alignment: .topLeading)
        }
        .aspectRatio(fanWidth / cardH, contentMode: .fit)
        .frame(maxWidth: fanWidth, maxHeight: cardH, alignment: .topLeading)   // never upscale
        .frame(maxWidth: .infinity, alignment: .leading)
        .accessibilityHidden(true)   // covers are decorative; the caption conveys the book
    }

    @ViewBuilder private func bookCard(_ b: Book) -> some View {
        Group {
            if let ns = cover(b) {   // the local edition's cover, or the English one
                Image(nsImage: ns)
                    .resizable()
                    .aspectRatio(contentMode: .fill)
                    .frame(width: cardW, height: cardH)
                    .clipShape(RoundedRectangle(cornerRadius: 5))
            } else {
                placeholderCard(b)   // typographic fallback (no asset / copyright not cleared)
            }
        }
        .shadow(color: .black.opacity(0.22), radius: 6, y: 4)
    }

    private func placeholderCard(_ b: Book) -> some View {
        VStack(alignment: .leading, spacing: 5) {
            Text(i18n.t(b.titleKey)).font(.system(size: 12.5, weight: .semibold)).foregroundStyle(.white)
            Spacer(minLength: 0)
            Text(b.author).font(.system(size: 10.5)).foregroundStyle(.white.opacity(0.82))
        }
        .padding(EdgeInsets(top: 12, leading: 14, bottom: 11, trailing: 11))
        .frame(width: cardW, height: cardH, alignment: .leading)
        .background(
            LinearGradient(colors: [rgb(b.spine), rgb(b.spine).opacity(0.72)],
                           startPoint: .topLeading, endPoint: .bottomTrailing),
            in: RoundedRectangle(cornerRadius: 5)
        )
        .overlay(alignment: .leading) {
            Rectangle().fill(.white.opacity(0.22)).frame(width: 1).padding(.leading, 5)
        }
    }
}

// MARK: - 5 · Emergent themes (the mockup's simple two-theme swoop, via webview)

/// The clear, simple murmuration from the mockup: demo quote-fragments swirl as
/// one flock, swoop into two labelled themes, then rejoin — induction, looping.
/// Deliberately NOT the real `ShoalView` (that's the delight / analysing
/// screensaver — it wants a big canvas and is for fun; this cell has to make a
/// point). Reuses the approved mockup verbatim, so the feel is preserved exactly.
struct EmergentThemesView: View {
    @EnvironmentObject private var i18n: I18n
    @Environment(\.colorScheme) private var scheme
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.welcomeAnimationActive) private var active
    @Environment(\.welcomeTurnDone) private var turnDone

    var body: some View {
        // `reduce` is reduce-motion ALONE now. The baton rides the script channel
        // (`active:` below), so losing a turn no longer rebuilds the webview.
        // Resolved here, not in the builder. Still English literals: this change
        // is the *mechanism*, and is deliberately invisible in every language
        // until the content pass gives these keys
        // (`docs/design-i18n.md` §"Examples, mockups and illustrations").
        //
        // Classes, per those rules: the two `name`s are **generated** text —
        // theme titles, whose output language is currently undefined — and the
        // eight words are **theirs**, participant speech.
        // The eight words are participant speech — THEIRS, seeded per locale.
        // The two theme *names* are pipeline output, and the language the
        // pipeline generates in is undefined (`docs/design-i18n.md` §"what
        // language sections and themes should be generated in"). Drawing them
        // translated would depict a fix we do not ship, so they stay English
        // until that question is settled.
        let strings = [
            "a.name": i18n.t("desktop.welcome.examples.themeNameA"),
            "a.w0": i18n.t("desktop.welcome.examples.themeWordA0"), "a.w1": i18n.t("desktop.welcome.examples.themeWordA1"),
            "a.w2": i18n.t("desktop.welcome.examples.themeWordA2"), "a.w3": i18n.t("desktop.welcome.examples.themeWordA3"),
            "b.name": i18n.t("desktop.welcome.examples.themeNameB"),
            "b.w0": i18n.t("desktop.welcome.examples.themeWordB0"), "b.w1": i18n.t("desktop.welcome.examples.themeWordB1"),
            "b.w2": i18n.t("desktop.welcome.examples.themeWordB2"), "b.w3": i18n.t("desktop.welcome.examples.themeWordB3"),
        ]
        return IllustrationWebView(html: WelcomeIllustrationHTML.emergentThemes(
            dark: scheme == .dark, reduce: reduceMotion, strings: strings),
            active: active && !reduceMotion, onDone: { turnDone() })
            .id("themes-\(scheme)-\(reduceMotion)-\(i18n.locale)")
            .allowsHitTesting(false)
            .accessibilityHidden(true)
    }
}

// MARK: - 2 & 3 · Webview-backed illustrations

/// Transparent, inert WKWebView that renders a self-contained HTML illustration.
/// No external resources (loadHTMLString, baseURL nil) — sandbox-clean; fonts are
/// the system stack. Transparency via the documented `drawsBackground` KVC.
///
/// **Two channels, and the split is the point (22 Sep 2026).**
///
/// `.id` carries what the illustration **is** — appearance, palette, language,
/// reduce-motion. The HTML is built from those and handed over once at
/// `makeNSView`, so changing one is still SwiftUI tearing this view down and
/// building a fresh one. Every caller owes its `.id` a key for every such input;
/// miss one and that input stops reaching the illustration in silence — no build
/// error, nothing red. Language was the one missing: none of the nine callers
/// observed `I18n` or keyed on it, so changing the picker left every illustration
/// exactly as it was, until a dark-mode toggle happened to rebuild it by accident
/// (wired up 21 Sep 2026).
///
/// `active` carries what it is **doing**, and goes over a script-message channel
/// instead. It used to be in the `.id` too, which meant every baton handoff
/// destroyed a `WKWebView` and built another — so the opening frame arrived after
/// an async `loadHTMLString` of unknowable length, and there was a blank gap
/// nothing could fade across. (The design doc called that gap "a brief fade";
/// nothing made that true — identity replacement has no transition.) Now the
/// document stays alive and is told `BN.setActive(…)`, so the curtain is a CSS
/// transition on a live page, and the same channel carries `done` back.
private struct IllustrationWebView: NSViewRepresentable {
    let html: String
    let active: Bool
    let onDone: () -> Void

    func makeCoordinator() -> Coordinator { Coordinator(onDone: onDone) }

    func makeNSView(context: Context) -> WKWebView {
        let cfg = WKWebViewConfiguration()
        cfg.userContentController.add(context.coordinator, name: Coordinator.channel)
        let wv = WKWebView(frame: .zero, configuration: cfg)
        wv.setValue(false, forKey: "drawsBackground")   // paint transparent (see WebView.swift)
        wv.navigationDelegate = context.coordinator
        context.coordinator.attach(wv)
        wv.loadHTMLString(html, baseURL: nil)
        context.coordinator.setActive(active)           // queued until the document is up
        return wv
    }

    /// Does NOT reload — the HTML is `.id`'s business. This only forwards the baton.
    func updateNSView(_ nsView: WKWebView, context: Context) {
        context.coordinator.onDone = onDone
        context.coordinator.setActive(active)
    }

    static func dismantleNSView(_ nsView: WKWebView, coordinator: Coordinator) {
        nsView.configuration.userContentController
            .removeScriptMessageHandler(forName: Coordinator.channel)
    }

    @MainActor
    final class Coordinator: NSObject, WKScriptMessageHandler, WKNavigationDelegate {
        static let channel = "bn"

        var onDone: () -> Void
        private weak var webView: WKWebView?
        private var loaded = false
        /// Last value asked for, applied on load if it arrived first. `nil` = never asked.
        private var wanted: Bool?

        init(onDone: @escaping () -> Void) { self.onDone = onDone }

        func attach(_ wv: WKWebView) { webView = wv }

        func setActive(_ on: Bool) {
            guard wanted != on else { return }   // SwiftUI calls updateNSView freely
            wanted = on
            flush()
        }

        private func flush() {
            guard loaded, let wanted, let webView else { return }
            webView.evaluateJavaScript("window.BN && BN.setActive(\(wanted));")
        }

        func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
            loaded = true
            flush()
        }

        func userContentController(_ controller: WKUserContentController,
                                   didReceive message: WKScriptMessage) {
            guard message.body as? String == "done" else { return }
            onDone()
        }
    }
}

/// #3 — the dignity strike-and-collapse quote.
struct QuoteIllustrationView: View {
    @EnvironmentObject private var i18n: I18n
    @Environment(\.colorScheme) private var scheme
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.welcomeAnimationActive) private var active
    @Environment(\.welcomeTurnDone) private var turnDone

    var body: some View {
        // `reduce` is reduce-motion ALONE now. The baton rides the script channel
        // (`active:` below), so losing a turn no longer rebuilds the webview.
        // THEIRS, and the rules' named exception: authored per locale, never
        // translated. A translator handed the English sentence returns clean
        // prose and a dead demonstration — the strike-through only teaches
        // anything when the struck words are that language's own hesitations.
        // Machine-authored pending native review, same standing as every other
        // seeded string; the marked-up form means a reviewer rewrites one line.
        let strings = ["disfluency": i18n.t("desktop.welcome.examples.disfluency")]
        return IllustrationWebView(html: WelcomeIllustrationHTML.quote(
            dark: scheme == .dark, reduce: reduceMotion, strings: strings),
            active: active && !reduceMotion, onDone: { turnDone() })
            .id("quote-\(scheme)-\(reduceMotion)-\(i18n.locale)")   // rebuild on appearance / reduce-motion / language; the baton does NOT rebuild
            .allowsHitTesting(false)
            .accessibilityHidden(true)
    }
}

/// #2 — the real analysis signal card ticking through examples.
struct SignalIllustrationView: View {
    @EnvironmentObject private var i18n: I18n
    @Environment(\.colorScheme) private var scheme
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.welcomeAnimationActive) private var active
    @Environment(\.welcomeTurnDone) private var turnDone
    @AppStorage("palette") private var palette: String = "default"

    var body: some View {
        // `reduce` is reduce-motion ALONE now. The baton rides the script channel
        // (`active:` below), so losing a turn no longer rebuilds the webview.
        // OURS, every one: the same labels and tooltips the Signals lens ships,
        // lifted by key rather than re-translated. The three `*Title` tooltips
        // are byte-identical to the lens's, so those 21 translations came free.
        //
        // The two `*LabelFull` keys are the deliberate exception the rules allow
        // — the lens abbreviates under a column width ("Conc."), the picture
        // teaches and spells out. Not drift: **10 of 21 locales already spell
        // `agreeLabel` out**, and CJK never abbreviates at all, so the
        // abbreviation is a per-language orthographic choice rather than a word.
        let strings = [
            "signalLabel": i18n.t("common.signals.signalLabel"),
            "signalTitle": i18n.t("common.signals.signalTitle"),
            "concLabelFull": i18n.t("common.signals.concLabelFull"),
            "concTitle": i18n.t("common.signals.concTitle"),
            "agreeLabelFull": i18n.t("common.signals.agreeLabelFull"),
            "agreeTitle": i18n.t("common.signals.agreeTitle"),
            "intensityLabel": i18n.t("common.signals.intensityLabel"),
            "intensityTitle": i18n.t("common.signals.intensityTitle"),
            "section": i18n.t("common.signals.section"),
            "theme": i18n.t("common.signals.theme"),
            // GENERATED — pipeline section and theme names. English until
            // 22 Sep 2026 because the pipeline generated in whatever language
            // the model picked; it now generates in the researcher's, so an
            // English example here would depict software we stopped shipping.
            // Authored as OUTPUT, not translated chrome: a Spanish study's
            // checkout section is "Proceso de pago", which is what the steer
            // actually produces (it translates on-screen terms even when told
            // not to — experiments/generated-language/FINDINGS.md §3).
            "loc0": i18n.t("desktop.welcome.examples.sectionOnboarding"),
            "loc1": i18n.t("desktop.welcome.examples.sectionSearchResults"),
            "loc2": i18n.t("desktop.welcome.examples.sectionCheckout"),
            "loc3": i18n.t("desktop.welcome.examples.sectionSettings"),
        ]
        return IllustrationWebView(html: WelcomeIllustrationHTML.signal(
            dark: scheme == .dark, palette: palette, reduce: reduceMotion, strings: strings),
            active: active && !reduceMotion, onDone: { turnDone() })
            .id("signal-\(scheme)-\(palette)-\(reduceMotion)-\(i18n.locale)")
            .allowsHitTesting(false)
            .accessibilityHidden(true)
    }
}

/// Study-tools #1 — AutoCode: a real quote card types in, the AI code arrives
/// proposed, is accepted, goes solid, and rests. Ported from
/// docs/mockups/welcome-studytools-animations.html. Reuses the shipped badge +
/// quote CSS (badge.css, blockquote.css) so it re-syncs when the report styling
/// changes — the reason study-tool illustrations that reproduce report chrome are
/// webviews, not native rebuilds (matches the Signals / Dignity science cells).
struct AutoCodeIllustrationView: View {
    @EnvironmentObject private var i18n: I18n
    @Environment(\.colorScheme) private var scheme
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.welcomeAnimationActive) private var active
    @Environment(\.welcomeTurnDone) private var turnDone
    @AppStorage("palette") private var palette: String = "default"

    var body: some View {
        // `reduce` is reduce-motion ALONE now. The baton rides the script channel
        // (`active:` below), so losing a turn no longer rebuilds the webview.
        // OURS, lifted: the badge the AI applies is a `Sentiment` enum value and
        // the role is a `speakerRole` — both already translated, and both what a
        // Spanish researcher genuinely sees. The quotes and the code badges stay
        // English for now: quotes are THEIRS and await the content pass, and the
        // codes belong to whichever codebook produced them.
        let strings = [
            "sentiment": i18n.t("enums.sentiment.satisfaction"),
            "role": i18n.t("enums.speakerRole.participant"),
            "q1": i18n.t("desktop.welcome.examples.autocodeQuote1"),
            "q2": i18n.t("desktop.welcome.examples.autocodeQuote2"),
        ]
        return IllustrationWebView(html: WelcomeIllustrationHTML.autocode(
            dark: scheme == .dark, palette: palette, reduce: reduceMotion, strings: strings),
            active: active && !reduceMotion, onDone: { turnDone() })
            .id("autocode-\(scheme)-\(palette)-\(reduceMotion)-\(i18n.locale)")   // appearance / palette / reduce-motion / language — not the baton
            .allowsHitTesting(false)
            .accessibilityHidden(true)
    }
}

/// Manual tags (Codebooks) — the researcher hand-builds codebook groups by hand
/// (title + description + codes typed, in real codebook colours). Human counterpart
/// to AutoCode; ported from docs/mockups/welcome-studytools-animations.html.
struct ManualTagsIllustrationView: View {
    @EnvironmentObject private var i18n: I18n
    @Environment(\.colorScheme) private var scheme
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.welcomeAnimationActive) private var active
    @Environment(\.welcomeTurnDone) private var turnDone
    @AppStorage("palette") private var palette: String = "default"

    var body: some View {
        // `reduce` is reduce-motion ALONE now. The baton rides the script channel
        // (`active:` below), so losing a turn no longer rebuilds the webview.
        // Every word here is the researcher's own: two codebook groups they
        // named, the sentence they wrote under each, and the codes they typed.
        // THEIRS throughout, seeded per locale.
        let strings = [
            "g1": i18n.t("desktop.welcome.examples.tagsGroup1"), "g1d": i18n.t("desktop.welcome.examples.tagsGroup1Desc"),
            "g1t0": i18n.t("desktop.welcome.examples.tagsG1Code0"), "g1t1": i18n.t("desktop.welcome.examples.tagsG1Code1"),
            "g1t2": i18n.t("desktop.welcome.examples.tagsG1Code2"), "g1t3": i18n.t("desktop.welcome.examples.tagsG1Code3"),
            "g1t4": i18n.t("desktop.welcome.examples.tagsG1Code4"),
            "g2": i18n.t("desktop.welcome.examples.tagsGroup2"), "g2d": i18n.t("desktop.welcome.examples.tagsGroup2Desc"),
            "g2t0": i18n.t("desktop.welcome.examples.tagsG2Code0"), "g2t1": i18n.t("desktop.welcome.examples.tagsG2Code1"),
            "g2t2": i18n.t("desktop.welcome.examples.tagsG2Code2"), "g2t3": i18n.t("desktop.welcome.examples.tagsG2Code3"),
        ]
        return IllustrationWebView(html: WelcomeIllustrationHTML.manualTags(
            dark: scheme == .dark, palette: palette, reduce: reduceMotion, strings: strings),
            active: active && !reduceMotion, onDone: { turnDone() })
            .id("manualtags-\(scheme)-\(palette)-\(reduceMotion)-\(i18n.locale)")
            .allowsHitTesting(false)
            .accessibilityHidden(true)
    }
}

/// Study-tools #3 — Tag: the pointer arcs onto a quote's chrome (not the words, which
/// would open trim/edit), a plain click focuses + single-selects it, a raised `t` keycap
/// presses under the cursor, and a code types itself in as a real `.badge-user` chip.
/// Ported from docs/mockups/welcome-studytools-animations.html.
struct TagIllustrationView: View {
    @EnvironmentObject private var i18n: I18n
    @Environment(\.colorScheme) private var scheme
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.welcomeAnimationActive) private var active
    @Environment(\.welcomeTurnDone) private var turnDone
    @AppStorage("palette") private var palette: String = "default"

    var body: some View {
        // `reduce` is reduce-motion ALONE now. The baton rides the script channel
        // (`active:` below), so losing a turn no longer rebuilds the webview.
        // The badge and role are OURS and lift from `enums.*`; the quote and
        // the hand-typed code are the researcher's own and are seeded per locale.
        let strings = [
            "sentiment": i18n.t("enums.sentiment.satisfaction"),
            "role": i18n.t("enums.speakerRole.participant"),
            "q": i18n.t("desktop.welcome.examples.tagQuote"),
            "code": i18n.t("desktop.welcome.examples.tagCode"),
        ]
        return IllustrationWebView(html: WelcomeIllustrationHTML.tag(
            dark: scheme == .dark, palette: palette, reduce: reduceMotion, strings: strings),
            active: active && !reduceMotion, onDone: { turnDone() })
            .id("tag-\(scheme)-\(palette)-\(reduceMotion)-\(i18n.locale)")
            .allowsHitTesting(false)
            .accessibilityHidden(true)
    }
}

/// Study-tools #4 — Star & hide: press `s` to keep (star + left rule pick up the starred
/// tint, body weight bumps), press `h` to hide (real `.bn-hiding` collapse) and the hidden
/// count ticks up by one. Ported from docs/mockups/welcome-studytools-animations.html.
struct StarHideIllustrationView: View {
    @EnvironmentObject private var i18n: I18n
    @Environment(\.colorScheme) private var scheme
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.welcomeAnimationActive) private var active
    @Environment(\.welcomeTurnDone) private var turnDone
    @AppStorage("palette") private var palette: String = "default"

    var body: some View {
        // `reduce` is reduce-motion ALONE now. The baton rides the script channel
        // (`active:` below), so losing a turn no longer rebuilds the webview.
        // OURS: the hidden-quotes toggle, lifted from the key the Quotes lens
        // itself reads. Both counts are resolved here because the builder is
        // pure and the plural category is a property of the number.
        let strings = [
            "hidden2": i18n.plural("common.quotes.hiddenCount", count: 2),
            "hidden3": i18n.plural("common.quotes.hiddenCount", count: 3),
            "sentiment": i18n.t("enums.sentiment.satisfaction"),
            "role": i18n.t("enums.speakerRole.participant"),
            "q1": i18n.t("desktop.welcome.examples.starHideQuote1"),
            "q2": i18n.t("desktop.welcome.examples.starHideQuote2"),
        ]
        return IllustrationWebView(html: WelcomeIllustrationHTML.starHide(
            dark: scheme == .dark, palette: palette, reduce: reduceMotion, strings: strings),
            active: active && !reduceMotion, onDone: { turnDone() })
            .id("starhide-\(scheme)-\(palette)-\(reduceMotion)-\(i18n.locale)")
            .allowsHitTesting(false)
            .accessibilityHidden(true)
    }
}

/// Study-tools #5 — Connect an AI agent: a faked-up Claude Code session in a terminal
/// panel. The researcher's question types in, the agent calls the real MCP tool
/// (`search_quotes` — the actual tool name the /mcp/ endpoint exposes), the result
/// line lands, and a cited answer streams back word-by-word. Drawn, not screenshotted:
/// no window chrome, theme- and palette-aware like every other webview illustration.
struct AgentChatIllustrationView: View {
    @EnvironmentObject private var i18n: I18n
    @Environment(\.colorScheme) private var scheme
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.welcomeAnimationActive) private var active
    @Environment(\.welcomeTurnDone) private var turnDone
    @AppStorage("palette") private var palette: String = "default"

    var body: some View {
        // `reduce` is reduce-motion ALONE now. The baton rides the script channel
        // (`active:` below), so losing a turn no longer rebuilds the webview.
        // FOREIGN chrome, THEIRS input. `Thinking…`, the tool line and the
        // result row are Claude Code's own words and stay English in every
        // locale — a translated one depicts software that does not exist. The
        // typed question is not Claude Code's; it is the researcher's, and a
        // Dutch researcher types Dutch into an English CLI.
        let strings = [
            "question": i18n.t("desktop.welcome.examples.agentQuestion"),
            // The model's own prose, in the reader's language.
            "answer": i18n.t("desktop.welcome.examples.agentAnswer"),
            // The search term Claude picked from an Italian question would be
            // Italian too — it is the model's choice, not our identifier.
            "queryArg": i18n.t("desktop.welcome.examples.agentQueryArg"),
        ]
        return IllustrationWebView(html: WelcomeIllustrationHTML.agentChat(
            dark: scheme == .dark, palette: palette, reduce: reduceMotion, strings: strings),
            active: active && !reduceMotion, onDone: { turnDone() })
            .id("agentchat-\(scheme)-\(palette)-\(reduceMotion)-\(i18n.locale)")
            .allowsHitTesting(false)
            .accessibilityHidden(true)
    }
}

/// Study-tools #6 — Ingest: one example of every kind of file or folder Bristlenose
/// imports, as a native list — SF Symbols for the icons, SF Pro for the names, and a
/// small surtitle over each name saying what kind it is and which formats that path
/// ingests (the four decode paths of `classify_file` in `bristlenose/models.py`, plus
/// the folder shapes `discover_files` walks). Each icon blinks in, then the name types
/// out. Reduce Motion — or losing the baton — shows the finished list. Content sits at
/// x = 0: the Swift frame owns the cell inset (no second, illustration-side padding).
struct IngestIllustrationView: View {
    @EnvironmentObject var i18n: I18n
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.welcomeAnimationActive) private var active
    @Environment(\.welcomeTurnDone) private var turnDone

    // `surtitle` is a KEY under `desktop.welcome.home.ingestRows.`.
    //
    // The filenames are the design doc's own worked example of fragment
    // classification (`docs/design-i18n.md` §"Examples, mockups and
    // illustrations"): `Discovery call` is the name the researcher gave the
    // meeting and is THEIRS; ` - `, the digits and the extension are
    // structural; `Transcript` is the word the PLATFORM wrote and is FOREIGN —
    // Teams, Meet and Zoom each localise it per tenant, so it stays English
    // until somebody looks up what each one actually writes. That lookup is
    // real work, and pretending otherwise by translating it here would put a
    // filename on screen that no export has ever produced.
    //
    // The folder prefix is Zoom's local-recording shape, seconds included: without them
    // `_ZOOM_LOCAL_DIR_RE` does not match and the folder is not one session.
    //
    // The array is a `static let` built before any environment exists, so it
    // carries KEYS and the view resolves them — a string resolved here would
    // freeze in whatever language the app first opened in.
    private struct Row { let icon, surtitle, nameKey, prefix, suffix: String }
    private static let rows: [Row] = [
        .init(icon: "film", surtitle: "video",
              nameKey: "desktop.welcome.examples.ingestVideoName", prefix: "", suffix: ".mp4"),
        .init(icon: "waveform", surtitle: "audio",
              nameKey: "desktop.welcome.examples.ingestAudioName", prefix: "", suffix: ".m4a"),
        .init(icon: "captions.bubble", surtitle: "captions",
              nameKey: "desktop.welcome.examples.ingestVideoName", prefix: "", suffix: ".vtt"),
        .init(icon: "doc.text", surtitle: "transcripts",
              nameKey: "desktop.welcome.examples.ingestMeetingName", prefix: "", suffix: " - Transcript.docx"),
        .init(icon: "folder", surtitle: "folders",
              nameKey: "desktop.welcome.examples.ingestFolderName", prefix: "2026-01-15 14.30.12 ", suffix: ""),
    ]

    /// The row's filename, assembled at render time from its three classes.
    private func name(_ r: Row) -> String { r.prefix + i18n.t(r.nameKey) + r.suffix }

    @State private var iconOn = [Bool](repeating: false, count: 5)
    @State private var detailOn = [Bool](repeating: false, count: 5)
    @State private var typed = [Int](repeating: 0, count: 5)
    @State private var curtain = 0.0   // blank until the first turn decides (WelcomeCurtain.pass)

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            ForEach(Self.rows.indices, id: \.self) { i in row(i) }
        }
        .frame(maxWidth: .infinity, alignment: .topLeading)
        .opacity(curtain)
        .accessibilityHidden(true)
        .task(id: active && !reduceMotion) { await drive() }
    }

    private func row(_ i: Int) -> some View {
        let r = Self.rows[i]
        // Opacity (never conditional views) so every row keeps its space — nothing
        // reflows while icons blink and names type.
        return VStack(alignment: .leading, spacing: 1) {
            Text(i18n.t("desktop.welcome.home.ingestRows." + r.surtitle))
                .font(.system(size: 10.5)).foregroundStyle(.secondary)
                .opacity(detailOn[i] ? 1 : 0)
            HStack(spacing: 8) {
                Image(systemName: r.icon)
                    .font(.system(size: 13))
                    .foregroundStyle(.secondary)
                    .frame(width: 18)
                    .opacity(iconOn[i] ? 1 : 0)
                Text(String(name(r).prefix(typed[i])))
                    .font(.system(size: 13))
                Spacer(minLength: 0)
            }
            .frame(height: 18)
        }
    }

    @MainActor private func setComplete() {
        iconOn = [Bool](repeating: true, count: 5)
        detailOn = [Bool](repeating: true, count: 5)
        typed = Self.rows.map { name($0).count }
    }

    private static var tempo: Double { WelcomeTempo.stretch(for: .ingest) }
    /// One beat, scaled by the group tempo (× this illustration's local pace).
    private func nap(_ ms: Double) async {
        try? await Task.sleep(for: .milliseconds(ms * Self.tempo))
    }

    @MainActor private func reset() {
        iconOn = [Bool](repeating: false, count: 5)
        detailOn = [Bool](repeating: false, count: 5)
        typed = [Int](repeating: 0, count: 5)
    }

    /// One pass per turn. The `while` this used to sit inside restarted the list at
    /// ~16s against a 26s turn, so the last thing on screen was always a second pass
    /// cut 58% through — the curtain and the baton between them own the rhythm now.
    private func drive() async {
        let blank = curtain == 0
        guard active && !reduceMotion else {
            await WelcomeCurtain.rest(fromBlank: blank, reduceMotion: reduceMotion,
                                      paint: { setComplete() }, fade: { v, d in withAnimation(.easeInOut(duration: d)) { curtain = v } })
            return
        }
        await WelcomeCurtain.pass(
            .ingest, fromBlank: blank,
            fade: { v, d in withAnimation(.easeInOut(duration: d)) { curtain = v } },
            open: { reset() },
            play: { await playOnce() })
        if !Task.isCancelled { turnDone() }
    }

    private func playOnce() async {
        for i in Self.rows.indices {
            if Task.isCancelled { return }
            // Blink: on — off — on, hard cuts (a fade would read as a fade-in).
            await MainActor.run { iconOn[i] = true }
            await nap(90)
            await MainActor.run { iconOn[i] = false }
            await nap(70)
            await MainActor.run {
                iconOn[i] = true
                withAnimation(.easeOut(duration: 0.25)) { detailOn[i] = true }
            }
            await nap(140)
            for c in 1...name(Self.rows[i]).count {
                if Task.isCancelled { return }
                await MainActor.run { typed[i] = c }
                await nap(26)
            }
            await nap(280)
        }
    }
}

/// Study-tools #7 — Video clips: the real Export-menu item (film icon, "Extract Video
/// Clips…", its "Trimmed clip per quote" subtitle) drawn native, a pointer slides in
/// and clicks it — with the macOS highlight-flash a real menu does — then the clips
/// land one at a time: fake thumbnail first, filename assembling one logical unit at a
/// beat (participant code · timecode · quote snippet · .mp4) so the naming scheme
/// reads. Pause on the finished set, then loop back to the menu choice.
struct ClipsIllustrationView: View {
    @EnvironmentObject var i18n: I18n
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.welcomeAnimationActive) private var active
    @Environment(\.welcomeTurnDone) private var turnDone

    // A clip's name is the participant's own words, which the exporter puts in
    // the filename — THEIRS, so it is a key. Speaker code, timecode and
    // extension are structural and stay as they are. Static, so it carries the
    // key and the view resolves it.
    private struct Clip { let speaker, time, nameKey, ext: String; let a, b: UInt }
    private static let clips: [Clip] = [
        .init(speaker: "p1", time: "00m14", nameKey: "desktop.welcome.examples.clipName1", ext: ".mp4",
              a: 0x8FA1B8, b: 0x39445A),
        .init(speaker: "p1", time: "02m46", nameKey: "desktop.welcome.examples.clipName2", ext: ".mp4",
              a: 0xD9B38A, b: 0x6E5136),
        .init(speaker: "p2", time: "07m11", nameKey: "desktop.welcome.examples.clipName3", ext: ".mp4",
              a: 0x9CBCAA, b: 0x46685A),
    ]

    /// The four units the exporter joins, resolved at render time.
    private func units(_ c: Clip) -> [String] { [c.speaker, c.time, i18n.t(c.nameKey), c.ext] }
    /// First n units joined the way the exporter names files: spaces between units,
    /// the extension glued on.
    private func filename(_ clip: Clip, units n: Int) -> String {
        var s = ""
        for (i, u) in units(clip).prefix(n).enumerated() {
            if i > 0 && !u.hasPrefix(".") { s += " " }
            s += u
        }
        return s
    }

    @State private var menuOn = false
    @State private var highlight = false
    @State private var pressed = false
    @State private var pointerOn = false
    @State private var pointerHome = false
    @State private var thumbOn = [false, false, false]
    @State private var unitsShown = [0, 0, 0]
    @State private var curtain = 0.0   // blank until the first turn decides (WelcomeCurtain.pass)

    var body: some View {
        ZStack(alignment: .topLeading) {
            rows
            menu.opacity(menuOn ? 1 : 0)
            pointer
        }
        .frame(maxWidth: .infinity, alignment: .topLeading)
        // Flatten before fading: the menu and pointer overlap the rows, and a bare
        // `.opacity` would fade each layer on its own and let the rows show through.
        .compositingGroup()
        .opacity(curtain)
        .accessibilityHidden(true)
        .task(id: active && !reduceMotion) { await drive() }
    }

    private var rows: some View {
        VStack(alignment: .leading, spacing: 7) {
            ForEach(Self.clips.indices, id: \.self) { i in
                HStack(spacing: 8) {
                    RoundedRectangle(cornerRadius: 3)
                        .fill(LinearGradient(colors: [rgb(Self.clips[i].a), rgb(Self.clips[i].b)],
                                             startPoint: .topLeading, endPoint: .bottomTrailing))
                        .frame(width: 34, height: 19)
                        .overlay(RoundedRectangle(cornerRadius: 3)
                            .strokeBorder(Color(nsColor: .separatorColor), lineWidth: 0.5))
                        .opacity(thumbOn[i] ? 1 : 0)
                        .scaleEffect(thumbOn[i] ? 1 : 0.7)
                    Text(filename(Self.clips[i], units: unitsShown[i]))
                        .font(.system(size: 13))
                    Spacer(minLength: 0)
                }
                .frame(height: 19)
            }
        }
    }

    // The Export-menu row, verbatim strings from the real menu. Approximated menu
    // surface (windowBackgroundColor + shadow) — a real NSMenu material isn't
    // reachable from a decorative SwiftUI view, and the row is the point.
    private var menu: some View {
        HStack(spacing: 8) {
            Image(systemName: "film")
                .font(.system(size: 15))
                .foregroundStyle(highlight ? AnyShapeStyle(.white) : AnyShapeStyle(Color.accentColor))
            VStack(alignment: .leading, spacing: 1) {
                Text(i18n.t("desktop.menu.quotes.extractClips"))
                    .font(.system(size: 13))
                    .foregroundStyle(highlight ? .white : .primary)
                Text(i18n.t("desktop.welcome.home.clipsIllustration.subtitle"))
                    .font(.system(size: 11))
                    .foregroundStyle(highlight ? AnyShapeStyle(.white.opacity(0.85)) : AnyShapeStyle(.secondary))
            }
            Spacer(minLength: 0)
        }
        .padding(.horizontal, 9).padding(.vertical, 5)
        .frame(width: 218, alignment: .leading)
        .background(RoundedRectangle(cornerRadius: 5)
            .fill(highlight ? Color.accentColor : Color.clear))
        .padding(5)
        .background(RoundedRectangle(cornerRadius: 8)
            .fill(Color(nsColor: .windowBackgroundColor))
            .shadow(color: .black.opacity(0.25), radius: 10, y: 4))
        .overlay(RoundedRectangle(cornerRadius: 8)
            .strokeBorder(Color(nsColor: .separatorColor), lineWidth: 0.5))
    }

    private var pointer: some View {
        Image(systemName: "cursorarrow")
            .font(.system(size: 15, weight: .medium))
            .foregroundStyle(.primary)
            .shadow(color: .black.opacity(0.35), radius: 0.8, y: 0.5)
            .scaleEffect(pressed ? 0.85 : 1, anchor: .topLeading)
            .offset(x: pointerHome ? 130 : 230, y: pointerHome ? 26 : 78)
            .opacity(pointerOn ? 1 : 0)
    }

    @MainActor private func setComplete() {
        menuOn = false; pointerOn = false; highlight = false; pressed = false; pointerHome = false
        thumbOn = [true, true, true]
        unitsShown = Self.clips.map { units($0).count }
    }

    @MainActor private func reset() {
        menuOn = false; pointerOn = false; highlight = false; pressed = false; pointerHome = false
        thumbOn = [false, false, false]
        unitsShown = [0, 0, 0]
    }

    private static var tempo: Double { WelcomeTempo.stretch(for: .clips) }
    /// One beat, scaled by the group tempo (× this illustration's local pace).
    private func nap(_ ms: Double) async {
        try? await Task.sleep(for: .milliseconds(ms * Self.tempo))
    }

    /// One pass per turn — see the note on `IngestIllustrationView.drive`. This one was
    /// cut 39% into its second pass, right as the first clip landed.
    private func drive() async {
        let blank = curtain == 0
        guard active && !reduceMotion else {
            await WelcomeCurtain.rest(fromBlank: blank, reduceMotion: reduceMotion,
                                      paint: { setComplete() }, fade: { v, d in withAnimation(.easeInOut(duration: d)) { curtain = v } })
            return
        }
        await WelcomeCurtain.pass(
            .clips, fromBlank: blank,
            fade: { v, d in withAnimation(.easeInOut(duration: d)) { curtain = v } },
            open: { reset() },
            play: { await playOnce() })
        if !Task.isCancelled { turnDone() }
    }

    private func playOnce() async {
        await MainActor.run { withAnimation(.easeOut(duration: 0.25)) { menuOn = true; pointerOn = true } }
        await nap(250)
        await MainActor.run { withAnimation(.easeInOut(duration: 0.55 * Self.tempo)) { pointerHome = true } }
        await nap(620)
        await MainActor.run { highlight = true }
        await nap(350)
        await MainActor.run { withAnimation(.easeIn(duration: 0.09)) { pressed = true } }
        await nap(100)
        await MainActor.run { withAnimation(.easeOut(duration: 0.12)) { pressed = false } }
        for _ in 0..<2 {   // the real menu's confirmation flash
            await MainActor.run { highlight = false }
            await nap(70)
            await MainActor.run { highlight = true }
            await nap(70)
        }
        await nap(180)
        await MainActor.run { withAnimation(.easeIn(duration: 0.3)) { menuOn = false; pointerOn = false } }
        await nap(380)
        for i in Self.clips.indices {
            if Task.isCancelled { return }
            await MainActor.run { withAnimation(.spring(duration: 0.3, bounce: 0.35)) { thumbOn[i] = true } }
            await nap(330)
            for u in 1...units(Self.clips[i]).count {
                if Task.isCancelled { return }
                await MainActor.run { unitsShown[i] = u }
                await nap(430)
            }
            await nap(240)
        }
    }
}

/// Study-tools #8 — Send to Miro: just the stickies, no board chrome (the toolbar and
/// grid distract; the famous colours ARE the recognition). Webview so the sticky type
/// and hand-set line wrapping stay exact. Appears in order, then holds.
struct MiroIllustrationView: View {
    @EnvironmentObject private var i18n: I18n
    @Environment(\.colorScheme) private var scheme
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.welcomeAnimationActive) private var active
    @Environment(\.welcomeTurnDone) private var turnDone

    var body: some View {
        // `reduce` is reduce-motion ALONE now. The baton rides the script channel
        // (`active:` below), so losing a turn no longer rebuilds the webview.
        // The board we actually produce is localised — `server/miro_export.py`'s
        // `board_strings(locale)` resolves `common.quotes.sections`,
        // `common.quotes.themes` and `common.miro.boardQuoteCount` in the
        // requester's language. So the sticky count lifts the board's own key:
        // an English "2 quotes" here would depict a board Bristlenose stopped
        // producing. The pink sticky's title is a *generated* section name and
        // stays English until the generated-language question is settled.
        let strings = [
            "quoteCount": i18n.plural("common.miro.boardQuoteCount", count: 2),
            "section": i18n.t("desktop.welcome.examples.miroSection"),
            "q1": i18n.t("desktop.welcome.examples.miroQuote1"),
            "q2": i18n.t("desktop.welcome.examples.miroQuote2"),
        ]
        return IllustrationWebView(html: WelcomeIllustrationHTML.miro(
            dark: scheme == .dark, reduce: reduceMotion, strings: strings),
            active: active && !reduceMotion, onDone: { turnDone() })
            .id("miro-\(scheme)-\(reduceMotion)-\(i18n.locale)")
            .allowsHitTesting(false)
            .accessibilityHidden(true)
    }
}

/// Study-tools — Session timeline: the Sessions-lens timeline, in three beats.
/// The row's chevron opens the slice and the lanes fill in; the pointer reads
/// along the speaker lane, stopping in each section while its flag rises; then
/// it opens a quote from a sentiment mark. Drawn with the shipped stylesheet
/// (`WelcomeTimelineCSS`, generated from bristlenose/theme/), so the colours and
/// type are the lens's own. Storyboard and the liberties it takes to fit:
/// docs/mockups/welcome-tapestry-cell.html §D.
struct TimelineIllustrationView: View {
    @EnvironmentObject private var i18n: I18n
    @Environment(\.colorScheme) private var scheme
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.welcomeAnimationActive) private var active
    @Environment(\.welcomeTurnDone) private var turnDone
    @AppStorage("palette") private var palette: String = "default"

    var body: some View {
        // OURS: the lane labels are the lens's own keys, and the sentiment is the
        // enum's. GENERATED: section and theme names are pipeline output, which
        // comes back in the researcher's language, so they are the same keyed
        // examples the Signals card and the emergent-themes picture use. THEIRS:
        // the quote is a participant's words, the Tag picture's example.
        let strings = [
            "laneSections": i18n.t("common.quotes.sections"),
            "laneModerator": i18n.t("common.sessions.speakerPlaceholder.moderator"),
            "laneParticipant": i18n.t("common.sessions.speakerPlaceholder.participant"),
            "laneSentiment": i18n.t("common.sessions.colSentiment"),
            "laneThemes": i18n.t("common.quotes.themes"),
            "delight": i18n.t("enums.sentiment.delight"),
            "sec0": i18n.t("desktop.welcome.examples.sectionOnboarding"),
            "sec1": i18n.t("desktop.welcome.examples.sectionSearchResults"),
            "sec2": i18n.t("desktop.welcome.examples.sectionCheckout"),
            "sec3": i18n.t("desktop.welcome.examples.sectionSettings"),
            "themeA": i18n.t("desktop.welcome.examples.themeNameA"),
            "themeB": i18n.t("desktop.welcome.examples.themeNameB"),
            "quote": i18n.t("desktop.welcome.examples.tagQuote"),
        ]
        return IllustrationWebView(html: WelcomeIllustrationHTML.timeline(
            dark: scheme == .dark, palette: palette, reduce: reduceMotion, strings: strings),
            active: active && !reduceMotion, onDone: { turnDone() })
            .id("timeline-\(scheme)-\(palette)-\(reduceMotion)-\(i18n.locale)")
            .allowsHitTesting(false)
            .accessibilityHidden(true)
    }
}

// MARK: - Embedded HTML (ported verbatim from docs/mockups/welcome-science-animations.html)

enum WelcomeIllustrationHTML {

    // MARK: - The one escape site

    /// Embed an illustration's user-visible strings as a single JSON blob.
    ///
    /// **Why one blob and not interpolation.** A string reaching this HTML has
    /// four different escapes waiting for it, and they disagree: a JS string
    /// literal wants JSON encoding, an HTML text node wants entity encoding
    /// (JSON encoding would inject literal quote marks), an attribute wants both
    /// plus the quote, and anything concatenated into `innerHTML` inside the
    /// script is a fourth that the first three do not cover. Ten templates
    /// times ~57 strings is not a set of decisions worth making individually.
    ///
    /// So the strings cross the boundary exactly once, as JSON, and are read
    /// back through `textContent` — which parses nothing. No fragment is ever
    /// concatenated into markup, so there is no injection surface to audit.
    ///
    /// **`<` `>` `&` are escaped, and that is not belt-and-braces.** A `</script>`
    /// inside any value closes the block and everything after it is markup. The
    /// root `CLAUDE.md` records this exact trap from the HTML export, where the
    /// long-standing belief that `ensure_ascii` handles it turned out to be
    /// false: those three are ASCII and pass through untouched.
    ///
    /// Sorted keys so the HTML is byte-stable for a given input — otherwise the
    /// `.id` changes on nothing and the webview reloads at random.
    static func stringsBlock(_ strings: [String: String], id: String = "bn-strings") -> String {
        let json: String
        if let data = try? JSONSerialization.data(withJSONObject: strings, options: [.sortedKeys]),
           let text = String(data: data, encoding: .utf8) {
            json = text
                .replacingOccurrences(of: "<", with: "\\u003c")
                .replacingOccurrences(of: ">", with: "\\u003e")
                .replacingOccurrences(of: "&", with: "\\u0026")
        } else {
            // Unserialisable input cannot happen for [String: String], but an
            // empty table degrades to an illustration with no words rather than
            // to broken markup.
            json = "{}"
        }
        return """
        <script id="\(id)" type="application/json">\(json)</script>
        <script>var S=JSON.parse(document.getElementById("\(id)").textContent);</script>
        """
    }

    // MARK: - The curtain

    /// The one grammar every illustration plays to, as CSS + a `BN` global. Emit it
    /// after `stringsBlock` and before the illustration's own script, which registers
    /// its two frames and its single pass:
    ///
    ///     BN.register({ still: function(){ … },        // finished frame
    ///                   open:  function(){ … },        // opening frame
    ///                   play:  async function(){ … } });  // exactly one pass
    ///
    /// `still` paints the FINISHED frame with nothing animating — it is what the cell
    /// shows while resting. `open` paints the opening frame and is called *behind the
    /// curtain*, so the establishing beat lands on the scene the pass is about to act on
    /// rather than on a blank box (which is what the old three-second lead-in actually
    /// showed for Tag and Star&hide — both built their card inside the play function).
    /// `play` runs exactly one pass and must not loop: the baton waits for it now
    /// (`WelcomeBaton.finish`), where it used to guess a duration and guillotine
    /// whatever was on screen when the guess ran out.
    ///
    /// **Nothing paints until the cell says which it is (11 Oct 2026).** `still` used
    /// to run at `register`, during the parse. A slide reached with the carousel
    /// chevrons is a fresh webview that is *already* the baton holder, so it painted
    /// its finished frame, then took `setActive(true)` from `didFinish` and dipped
    /// that frame away to reach the opening one — the end of the story on screen for
    /// a third of a second before the beginning. Measured off a 120 fps recording:
    /// finished timeline at +0.20 s, dimmed out by +0.50 s, opening frame from +0.57 s.
    /// Now the body starts blank and the FIRST `setActive` decides. `true` opens
    /// straight from blank with no dip; `false` paints the still and fades up to rest.
    /// A `false` waits `GRACE` before committing, because a carousel claim reaches
    /// the baton on its next 100 ms tick and can land just after the first `false`.
    /// `FALLBACK` paints the still for a host that never calls `setActive` at all.
    ///
    /// **Frames are painted with transitions off.** `still` and `open` jump to a
    /// frame; they do not animate to it. An illustration that reaches a frame by
    /// toggling a class with a CSS transition (Miro's stickies drop `.on`, which has a
    /// 0.32 s fade) was still mid-transition when the curtain lifted, so the stickies
    /// came back as the cell faded up and then faded away — a second flash after the
    /// first. `paint` adds `bn-snap` (every transition off), runs the frame, forces a
    /// style flush, and removes it, so the computed style is already final and nothing
    /// is left to transition.
    ///
    /// Under reduce-motion the whole thing is inert: `still` paints at `register`, the
    /// body stays at full strength, and `setActive` is refused, so nothing moves and no
    /// `done` is ever posted (the baton is stopped in that mode anyway).
    ///
    /// `gen` is what makes losing the baton mid-pass safe. Every `setActive` bumps it,
    /// and each step of a running pass abandons if it is no longer the current one — so
    /// a pass interrupted by a carousel claim stops at its next beat instead of
    /// finishing into a cell that has moved on and posting a `done` that isn't its own.
    static func curtain(_ kind: WelcomeIllustration) -> String {
        """
        <style>
          html.bn-curtain body{ opacity:\(WelcomeTempo.jsRestOpacity);
                                transition:opacity \(WelcomeTempo.jsFadeMs)ms ease; }
          html.bn-curtain.bn-up body{ opacity:1; }
          html.bn-curtain.bn-blank body{ opacity:0; }
          html.bn-snap *, html.bn-snap *::before, html.bn-snap *::after{ transition:none !important; }
        </style>
        <script>
        (function(){
          var H=document.documentElement;
          var R=H.getAttribute("data-reduce")==="1"||matchMedia("(prefers-reduced-motion:reduce)").matches;
          var FADE=\(WelcomeTempo.jsFadeMs), EST=\(WelcomeTempo.jsEstablishMs(for: kind)), HOLD=\(WelcomeTempo.jsHoldEndMs);
          var GRACE=200, FALLBACK=1000;
          var still=null, open=null, play=null, gen=0, on=false, decided=false, graceT=0, fallbackT=0;
          if(!R) H.classList.add("bn-curtain","bn-blank");   // blank until the first setActive decides
          function wait(ms){ return new Promise(function(r){ setTimeout(r, ms); }); }
          function post(){ try{ webkit.messageHandlers.bn.postMessage("done"); }catch(e){} }
          function paint(fn){                                  // jump to a frame, never animate to it
            if(!fn) return;
            H.classList.add("bn-snap"); fn(); void getComputedStyle(document.body).opacity; H.classList.remove("bn-snap");
          }
          function pass(fromBlank){
            var mine=gen;
            (async function(){
              if(!fromBlank){
                H.classList.remove("bn-up"); H.classList.add("bn-blank");   // dip out of the resting frame
                await wait(FADE);                         if(mine!==gen) return;
              }
              paint(open);                                                // opening frame, unseen
              H.classList.remove("bn-blank"); H.classList.add("bn-up");   // curtain up
              await wait(FADE+EST);                       if(mine!==gen) return;
              if(play) await play();                      if(mine!==gen) return;
              await wait(HOLD);                           if(mine!==gen) return;
              H.classList.remove("bn-up");                                // curtain down to rest
              await wait(FADE);                           if(mine!==gen) return;
              post();
            })();
          }
          function decide(v){
            if(decided) return;
            decided=true; clearTimeout(graceT); clearTimeout(fallbackT);
            if(v){ on=true; gen++; pass(true); return; }                 // reached by intent: straight from blank
            paint(still); H.classList.remove("bn-blank");                 // resting: fade up to rest
          }
          window.BN={
            wait:wait,
            register:function(o){
              still=o.still; open=o.open||o.still; play=o.play;
              if(R){ paint(still); return; }
              fallbackT=setTimeout(function(){ decide(false); }, FALLBACK);
            },
            setActive:function(v){
              if(R) return;
              if(!decided){
                if(v) decide(true);
                else if(!graceT) graceT=setTimeout(function(){ decide(false); }, GRACE);
                return;
              }
              if(v===on) return;
              on=v; gen++;
              if(!v){ H.classList.remove("bn-up","bn-blank"); paint(still); return; }  // baton lost
              pass(false);
            }
          };
        })();
        </script>
        """
    }


    static func quote(dark: Bool, reduce: Bool,
                      strings: [String: String]) -> String {
        let kind = WelcomeIllustration.quote
        return """
        <!doctype html><html data-appearance="\(dark ? "dark" : "light")" data-reduce="\(reduce ? "1" : "0")">
        <head><meta charset="utf-8"><style>
          :root{ --ink:#1a1a1a; --faint:#6b7280; --danger:#dc2626; }
          html[data-appearance="dark"]{ --ink:#e5e7eb; --faint:#9ca3af; --danger:#f87171; }
          html,body{ margin:0; height:100%; background:transparent; }
          body{ display:flex; align-items:center; justify-content:center; padding:6px 12px;
                font-family:-apple-system,"SF Pro Text",system-ui,sans-serif; color:var(--ink); }
          .q{ font-size:15px; line-height:1.5; }
          .qm{ color:var(--faint); }
          .tok{ display:inline; }
          .tok.trim{ display:inline-block; white-space:pre; max-width:20ch; opacity:1;
                     transition:max-width .5s cubic-bezier(.6,.02,.2,1), opacity .35s ease, color .3s ease, text-decoration-color .3s ease;
                     text-decoration:line-through; text-decoration-color:transparent; }
          .q.marked .tok.trim{ color:var(--danger); text-decoration-color:var(--danger); }
          .q.tidied .tok.trim{ max-width:0; opacity:0; }
          @media (prefers-reduced-motion:reduce){ *{ transition:none !important; } }
        </style></head>
        <body><div class="q" id="q"></div>
        \(stringsBlock(strings))
        \(curtain(kind))
        <script>
          var R = document.documentElement.getAttribute("data-reduce")==="1" || matchMedia("(prefers-reduced-motion:reduce)").matches;
          var PACE=\(WelcomeTempo.jsStretch(for: kind));
          // The hesitation is AUTHORED per locale, not translated — a translator
          // handed this sentence returns clean prose and a dead demonstration,
          // because Dutch repairs are different words in different positions
          // (eh, nou ja, zeg maar). So each locale writes its own, in one line,
          // with the filler spans wrapped in ~: alternating segments, odd ones
          // struck through. One string a native speaker can rewrite without
          // touching any code.
          var T=[];
          (S["disfluency"]||"").split("~").forEach(function(seg,i){
            if(seg.length) T.push(i%2 ? {t:seg,x:1} : {t:seg,k:1});
          });
          var q=document.getElementById("q");
          q.innerHTML='<span class="qm">“</span>';
          T.forEach(function(o){ var s=document.createElement("span"); s.className="tok "+(o.x?"trim":"kept"); s.textContent=o.t; q.appendChild(s); });
          var c=document.createElement("span"); c.className="qm"; c.textContent="”"; q.appendChild(c);
          // One pass, ending on the point of the demonstration. The old loop ran
          // clean → marked → tidied → marked → clean, and the last two states existed
          // only to get back to the top for the next lap; a one-shot has no lap to
          // return to, so it stops on the tidied quote and holds there.
          var STATES=[["",3800],["marked",3000],["marked tidied",0]];
          function set(n){ q.className="q "+STATES[n][0]; }
          BN.register({
            still: function(){ set(2); },      // the clean quote — what the tool leaves you with
            open:  function(){ set(0); },      // the quote as spoken, fillers and all
            play:  async function(){
              for(var n=0;n<STATES.length-1;n++){ await BN.wait(Math.round(STATES[n][1]*PACE)); set(n+1); }
            }
          });
        </script></body></html>
        """
    }

    /// The signal-card illustration.
    ///
    /// Its chrome is almost entirely **OURS** — the same labels and tooltips the
    /// Signals lens ships — so `strings` is a lift from `common:signals.*`
    /// rather than a second translation of the same words
    /// (`docs/design-i18n.md` §"Examples, mockups and illustrations").
    static func signal(dark: Bool, palette: String, reduce: Bool,
                       strings: [String: String]) -> String {
        let kind = WelcomeIllustration.signal
        let accent = palette == "edo" ? (dark ? "#4d9fe0" : "#0f5c9e") : (dark ? "#0a84ff" : "#007aff")
        return """
        <!doctype html><html data-appearance="\(dark ? "dark" : "light")" data-reduce="\(reduce ? "1" : "0")">
        <head><meta charset="utf-8"><style>
          :root{
            --ink:#1a1a1a; --faint:#6b7280; --line:#e5e7eb; --paper:#fff; --card:#f9f9fa;
            --accent:\(accent);
            --mono:ui-monospace,Menlo,monospace;
            --badge-bg:#f3f4f6; --badge-text:#374151;
            --bn-sentiment-frustration:#ea580c; --bn-sentiment-frustration-bg:#fff7ed;
            --bn-sentiment-confusion:#dc2626;   --bn-sentiment-confusion-bg:#fef2f2;
            --bn-sentiment-doubt:#7c3aed;       --bn-sentiment-doubt-bg:#f5f3ff;
            --bn-sentiment-surprise:#d97706;    --bn-sentiment-surprise-bg:#fffbeb;
            --bn-sentiment-satisfaction:#16a34a;--bn-sentiment-satisfaction-bg:#f0fdf4;
            --bn-sentiment-delight:#059669;     --bn-sentiment-delight-bg:#ecfdf5;
            --bn-sentiment-confidence:#2563eb;  --bn-sentiment-confidence-bg:#eff6ff;
          }
          html[data-appearance="dark"]{
            --ink:#e5e7eb; --faint:#9ca3af; --line:#2d2d2d; --paper:#1c1c1e; --card:#232326;
            --badge-bg:#252525; --badge-text:#d1d5db;
            --bn-sentiment-frustration:#fb923c; --bn-sentiment-frustration-bg:#2d1d0e;
            --bn-sentiment-confusion:#f87171;   --bn-sentiment-confusion-bg:#2d1515;
            --bn-sentiment-doubt:#a78bfa;       --bn-sentiment-doubt-bg:#1e1533;
            --bn-sentiment-surprise:#fbbf24;    --bn-sentiment-surprise-bg:#2d2305;
            --bn-sentiment-satisfaction:#4ade80;--bn-sentiment-satisfaction-bg:#0f2918;
            --bn-sentiment-delight:#34d399;     --bn-sentiment-delight-bg:#0d261c;
            --bn-sentiment-confidence:#60a5fa;  --bn-sentiment-confidence-bg:#111d2e;
          }
          html,body{ margin:0; height:100%; overflow:hidden; background:transparent; }  /* clip → never a scrollbar */
          body{ font-family:-apple-system,"SF Pro Text",system-ui,sans-serif; color:var(--ink); position:relative; }
          .badge{ display:inline-block; font-family:var(--mono); font-size:0.72rem; padding:0.15rem 0.45rem; border-radius:3px; background:var(--badge-bg); color:var(--badge-text); line-height:1.35; white-space:nowrap; }
          .badge-frustration{ background:var(--bn-sentiment-frustration-bg); color:var(--bn-sentiment-frustration); }
          .badge-confusion{ background:var(--bn-sentiment-confusion-bg); color:var(--bn-sentiment-confusion); }
          .badge-doubt{ background:var(--bn-sentiment-doubt-bg); color:var(--bn-sentiment-doubt); }
          .badge-surprise{ background:var(--bn-sentiment-surprise-bg); color:var(--bn-sentiment-surprise); }
          .badge-satisfaction{ background:var(--bn-sentiment-satisfaction-bg); color:var(--bn-sentiment-satisfaction); }
          .badge-delight{ background:var(--bn-sentiment-delight-bg); color:var(--bn-sentiment-delight); }
          .badge-confidence{ background:var(--bn-sentiment-confidence-bg); color:var(--bn-sentiment-confidence); }
          /* Fixed natural size, centred, then uniformly scaled to fit (see fit()).
             Absolute (not a flex item) so width is honoured exactly — a flex item's
             default min-width:auto would inflate it to min-content and reflow. */
          .signal-card{ position:absolute; top:50%; left:50%; transform:translate(-50%,-50%); transform-origin:center;
                        border:1px solid var(--line); border-radius:3px; padding:1rem; background:var(--paper); width:440px; }
          .signal-card-top{ display:flex; justify-content:space-between; align-items:flex-start; gap:1rem; }
          .signal-card-identity{ flex:1; min-width:0; }
          .signal-card-source{ display:block; font-size:0.72rem; font-weight:420; text-transform:uppercase; letter-spacing:0.04em; color:var(--faint); margin-bottom:0.1rem; }
          .signal-card-location{ font-size:18px; line-height:1.3; font-weight:490; margin-bottom:0.35rem; color:var(--ink); }
          .signal-card-tags{ display:flex; gap:0.35rem; align-items:center; flex-wrap:wrap; }
          .signal-card-metrics{ flex-shrink:0; display:grid; grid-template-columns:auto auto auto; gap:0.2rem 0.6rem; align-items:center; font-size:0.8125rem; white-space:nowrap; }
          .metric-label{ color:var(--faint); text-align:right; }
          .metric-value{ font-family:var(--mono); font-size:0.8125rem; color:var(--ink); text-align:right; }
          .metric-viz{ display:flex; align-items:center; }
          .conc-bar-track{ display:block; width:96px; height:6px; background:var(--line); border-radius:3px; overflow:hidden; }
          .conc-bar-fill{ display:block; height:100%; border-radius:3px; background:var(--ink); opacity:0.45; transition:width 0.3s ease; }
          .intensity-dots-svg{ display:flex; align-items:center; gap:2px; width:46px; }
          .signal-sparkbars{ display:inline-flex; align-items:flex-end; gap:2px; height:28px; width:96px; }
          .signal-sparkbar{ width:12px; border-radius:1px 1px 0 0; }
          .flap{ display:inline-block; overflow:hidden; vertical-align:bottom; }
          .flap .roll{ display:block; }
          .flap.flip .roll{ animation:flap-flip .3s ease-in; }
          @keyframes flap-flip{ 0%{ transform:translateY(-105%); opacity:.15; } 100%{ transform:translateY(0); opacity:1; } }
          @media (prefers-reduced-motion:reduce){ .flap.flip .roll{ animation:none !important; } .conc-bar-fill{ transition:none !important; } }
        </style></head>
        <body>
        \(stringsBlock(strings))
        \(curtain(kind))
        <script>
          // Labels and tooltips are the lens's own, lifted rather than
          // re-translated. `loc` values are deliberately NOT in the blob — they
          // are generated section and theme names, whose output language is
          // currently undefined (`docs/design-i18n.md`), so translating them
          // here would draw a product behaviour we do not have.
          document.addEventListener("DOMContentLoaded", function(){
            document.querySelectorAll("[data-x]").forEach(function(el){
              el.textContent = S[el.getAttribute("data-x")] || "";
              var tip = S[el.getAttribute("data-t")];
              if (tip) el.setAttribute("title", tip);
            });
          });
        </script>
          <div class="signal-card">
            <div class="signal-card-top">
              <div class="signal-card-identity">
                <span class="signal-card-source" data-src></span>
                <div class="signal-card-location" data-loc></div>
                <div class="signal-card-tags"><span class="badge" data-tag></span></div>
              </div>
              <div class="signal-card-metrics">
                <span class="metric-label" data-t="signalTitle" data-x="signalLabel"></span>
                <span class="metric-value" data-mv="signal"></span>
                <span class="metric-viz"><span class="signal-sparkbars" data-spark></span></span>
                <span class="metric-label" data-t="concTitle" data-x="concLabelFull"></span>
                <span class="metric-value" data-mv="conc"></span>
                <span class="metric-viz"><span class="conc-bar-track"><span class="conc-bar-fill" data-cbar></span></span></span>
                <span class="metric-label" data-t="agreeTitle" data-x="agreeLabelFull"></span>
                <span class="metric-value" data-mv="agree"></span>
                <span class="metric-viz"><span class="conc-bar-track"><span class="conc-bar-fill" data-abar></span></span></span>
                <span class="metric-label" data-t="intensityTitle" data-x="intensityLabel"></span>
                <span class="metric-value" data-mv="intensity"></span>
                <span class="metric-viz" data-dots></span>
              </div>
            </div>
          </div>
        <script>
          var R = document.documentElement.getAttribute("data-reduce")==="1" || matchMedia("(prefers-reduced-motion:reduce)").matches;
          var PACE=\(WelcomeTempo.jsStretch(for: kind));
          function flapWord(host, word){
            host.innerHTML="";
            String(word).split("").forEach(function(ch,i){
              var f=document.createElement("span"); f.className="flap";
              var r=document.createElement("span"); r.className="roll";
              r.textContent = ch===" " ? " " : ch;
              f.appendChild(r); host.appendChild(f);
              if(!R) setTimeout(function(){ f.classList.add("flip"); setTimeout(function(){ f.classList.remove("flip"); },300); }, Math.round(i*40*PACE));
            });
          }
          var SIGNALS=[
            { src:S["section"], loc:S["loc0"], tag:["badge-confusion","confusion"],     accent:"var(--bn-sentiment-confusion)",   signal:"2.41", conc:"3.2×", concPct:64, agree:"4.1", agreePct:68, intensity:2.5 },
            { src:S["theme"],   loc:S["loc1"], tag:["badge-delight","delight"],         accent:"var(--bn-sentiment-delight)",     signal:"1.98", conc:"2.6×", concPct:52, agree:"5.3", agreePct:88, intensity:2.1 },
            { src:S["theme"],   loc:S["loc2"], tag:["badge-frustration","frustration"], accent:"var(--bn-sentiment-frustration)", signal:"3.12", conc:"4.3×", concPct:86, agree:"3.4", agreePct:57, intensity:2.8 },
            { src:S["section"], loc:S["loc3"], tag:["badge-doubt","doubt"],             accent:"var(--bn-sentiment-doubt)",       signal:"1.74", conc:"1.9×", concPct:38, agree:"2.2", agreePct:37, intensity:1.6 }
          ];
          var VALS=SIGNALS.map(function(s){ return parseFloat(s.signal); });
          function sparkbars(idx, accent){
            var max=Math.max.apply(null,VALS), maxH=28, n=VALS.length, barW=Math.floor((96-(n-1)*2)/n);
            return VALS.map(function(v,i){
              var h=Math.max(2,(v/max)*maxH), op=i===idx?1:Math.max(0.09,(v/max)*0.45), bg=i===idx?accent:"var(--ink)";
              return '<div class="signal-sparkbar" style="height:'+h+'px;width:'+barW+'px;background:'+bg+';opacity:'+op+'"></div>';
            }).join("");
          }
          function dotsSVG(value){
            var r=5,cx0=7,gap=16,w=cx0+gap*2+r+2,h=r*2+2,y=r+1,col="var(--ink)",rd=Math.round(value*2)/2,out="";
            for(var i=0;i<3;i++){ var th=i+1,x=cx0+i*gap;
              if(rd>=th) out+='<circle cx="'+x+'" cy="'+y+'" r="'+r+'" fill="'+col+'" opacity="0.7"/>';
              else if(rd>=th-0.5) out+='<clipPath id="c'+i+'"><rect x="'+(x-r)+'" y="'+(y-r)+'" width="'+r+'" height="'+(r*2)+'"/></clipPath><circle cx="'+x+'" cy="'+y+'" r="'+r+'" fill="'+col+'" opacity="0.7" clip-path="url(#c'+i+')"/><circle cx="'+x+'" cy="'+y+'" r="'+r+'" fill="none" stroke="'+col+'" stroke-width="1.2" opacity="0.35"/>';
              else out+='<circle cx="'+x+'" cy="'+y+'" r="'+r+'" fill="none" stroke="'+col+'" stroke-width="1.2" opacity="0.35"/>';
            }
            return '<svg class="intensity-dots-svg" width="'+w+'" height="'+h+'" viewBox="0 0 '+w+' '+h+'">'+out+'</svg>';
          }
          function q(sel){ return document.querySelector(sel); }
          var idx=0;
          // `flap` is a parameter, not a read of R: a RESTING cell paints statically
          // too, and it is only the pass itself that flips the split-flap.
          function set(flap){
            var s=SIGNALS[idx];
            q("[data-src]").textContent=s.src;
            q("[data-tag]").className="badge "+s.tag[0]; q("[data-tag]").textContent=s.tag[1];
            q("[data-spark]").innerHTML=sparkbars(idx,s.accent);
            q("[data-cbar]").style.width=s.concPct+"%"; q("[data-abar]").style.width=s.agreePct+"%";
            q("[data-dots]").innerHTML=dotsSVG(s.intensity);
            if(R || !flap){
              q("[data-loc]").textContent=s.loc;
              q('[data-mv="signal"]').textContent=s.signal; q('[data-mv="conc"]').textContent=s.conc;
              q('[data-mv="agree"]').textContent=s.agree;  q('[data-mv="intensity"]').textContent=s.intensity.toFixed(1);
              return;
            }
            flapWord(q("[data-loc]"), s.loc);
            flapWord(q('[data-mv="signal"]'), s.signal);
            flapWord(q('[data-mv="conc"]'), s.conc);
            flapWord(q('[data-mv="agree"]'), s.agree);
            flapWord(q('[data-mv="intensity"]'), s.intensity.toFixed(1));
          }
          // Scale the whole card to fit the cell — aspect preserved, max 90% (like the
          // tools-cell images), shrinking further when narrower. Never wraps (internal
          // layout is a fixed 440px), never scrolls (body overflow hidden).
          function fit(){
            var c=document.querySelector('.signal-card');
            // `scrollWidth`, not `offsetWidth`. The card is a hard 440px, so
            // `offsetWidth` returns 440 whatever the labels say — the fit could
            // not see its own content, and a longer locale simply vanished
            // under `overflow:hidden`. See docs/design-i18n.md §Mechanism.
            var cw=Math.max(c.scrollWidth,c.offsetWidth), ch=Math.max(c.scrollHeight,c.offsetHeight);
            var s=Math.min(0.9,(window.innerWidth-8)/cw,(window.innerHeight-8)/ch);
            if(isFinite(s) && s>0) c.style.transform='translate(-50%,-50%) scale('+s+')';
          }
          requestAnimationFrame(fit);
          window.addEventListener('resize', fit);
          // One lap of the four example signals, then hold on the last. The old
          // setInterval never stopped, so the baton always cut it mid-card and it
          // snapped back to the first — the jump that read as a glitch.
          BN.register({
            still: function(){ idx=SIGNALS.length-1; set(false); fit(); },
            open:  function(){ idx=0; set(false); fit(); },
            play:  async function(){
              for(var n=1;n<SIGNALS.length;n++){
                await BN.wait(Math.round(2800*PACE));
                idx=n; set(true); fit();
              }
            }
          });
        </script>
        </body></html>
        """
    }

    /// The themes illustration.
    ///
    /// `strings` is resolved by the view and passed in — the builder never sees
    /// `I18n`. Making it `@MainActor` to look a key up would cost the static its
    /// testability and would resolve the words at build time, which is the
    /// freezing this file spent 21 Sep 2026 undoing elsewhere.
    ///
    /// Keys: `a.name`, `a.w0`…`a.w3`, `b.name`, `b.w0`…`b.w3`. Flat rather than
    /// nested so the table stays `[String: String]` and a gate can ask whether
    /// every key the JS reads is present.
    static func emergentThemes(dark: Bool, reduce: Bool, strings: [String: String]) -> String {
        let kind = WelcomeIllustration.emergentThemes
        return """
        <!doctype html><html data-appearance="\(dark ? "dark" : "light")" data-reduce="\(reduce ? "1" : "0")">
        <head><meta charset="utf-8"><style>
          :root{ --ink:#1a1a1a; --faint:#6b7280; }
          html[data-appearance="dark"]{ --ink:#e5e7eb; --faint:#9ca3af; }
          html,body{ margin:0; height:100%; overflow:hidden; background:transparent; }
          body{ font-family:-apple-system,"SF Pro Text",system-ui,sans-serif; }
          .fish{ position:absolute; left:0; top:0; font-size:11px; font-weight:420; color:var(--ink); white-space:nowrap; transform:translate(-50%,-50%); }
          .tl{ position:absolute; left:0; top:0; transform:translate(-50%,-50%); text-align:center; opacity:0; transition:opacity .6s ease; pointer-events:none; }
          .tl .n{ font-size:12px; font-weight:600; color:var(--ink); white-space:nowrap; }
          .tl.on{ opacity:1; }
        </style></head>
        <body>
        \(stringsBlock(strings))
        \(curtain(kind))
        <script>
          var R = document.documentElement.getAttribute("data-reduce")==="1" || matchMedia("(prefers-reduced-motion:reduce)").matches;
          var PACE=\(WelcomeTempo.jsStretch(for: kind));
          var SH={ A:{ name:S["a.name"], words:[S["a.w0"],S["a.w1"],S["a.w2"],S["a.w3"]] },
                   B:{ name:S["b.name"], words:[S["b.w0"],S["b.w1"],S["b.w2"],S["b.w3"]] } };
          var host=document.body, fishes=[], labels={};
          ["A","B"].forEach(function(key){ SH[key].words.forEach(function(txt){
            var el=document.createElement("span"); el.className="fish"; el.textContent=txt; host.appendChild(el);
            fishes.push({ el:el, key:key, phase:Math.random()*6.28, freq:(0.6+Math.random()*0.6)/PACE, amp:8+Math.random()*6 });
          }); });
          ["A","B"].forEach(function(key){ var l=document.createElement("div"); l.className="tl";
            var n=document.createElement("div"); n.className="n"; n.textContent=SH[key].name;  // textContent, not innerHTML: the fourth escape sink
            l.appendChild(n); host.appendChild(l); labels[key]=l; });
          function homes(W,H){ var cx=W/2, cy=H/2;
            var flock=fishes.map(function(f,i){ return { x:cx+Math.cos(i*1.7)*44, y:cy+Math.sin(i*2.3)*28 }; });
            var split=fishes.map(function(f){ var g=SH[f.key].words, idx=g.indexOf(f.el.textContent), n=g.length;
              var colX=f.key==="A"?W*0.30:W*0.70; var y0=cy-(n-1)/2*20+idx*20+8; return { x:colX, y:y0 }; });
            return { flock:flock, split:split };
          }
          function posLabels(){ var W=host.clientWidth||300; labels.A.style.left=(W*0.30)+"px"; labels.A.style.top="14px"; labels.B.style.left=(W*0.70)+"px"; labels.B.style.top="14px"; }
          // One swoop per turn, ending SPLIT — the flock resolving into two named
          // themes is the point, so that is the frame to hold. The old loop swooped
          // back out to the gathered flock to get ready for the next lap, and the
          // baton cut it wherever it happened to be.
          var SWOOP=Math.round(1600*PACE), SETTLE=Math.round(900*PACE);
          var raf=null, swoopFrom=-1;
          function ease(x){ return x<0.5 ? 2*x*x : 1-Math.pow(-2*x+2,2)/2; }
          function place(blend, jitter, now){
            var W=host.clientWidth||300, H=host.clientHeight||140, hm=homes(W,H); posLabels();
            var ts=now/1000;
            fishes.forEach(function(f,i){
              var hx=hm.flock[i].x+(hm.split[i].x-hm.flock[i].x)*blend;
              var hy=hm.flock[i].y+(hm.split[i].y-hm.flock[i].y)*blend;
              var j=jitter ? f.amp*(1-blend*0.7) : 0;
              var x=hx+(j?Math.cos(ts*f.freq+f.phase)*j:0), y=hy+(j?Math.sin(ts*f.freq*1.3+f.phase)*j*0.8:0);
              f.el.style.transform="translate(-50%,-50%) translate("+x+"px,"+y+"px)";
            });
          }
          function paintStatic(blend, show){
            place(blend, false, 0);
            labels.A.classList.toggle("on",show); labels.B.classList.toggle("on",show);
          }
          function stopRaf(){ if(raf!==null){ cancelAnimationFrame(raf); raf=null; } }
          function startRaf(){
            if(raf!==null) return;
            raf=requestAnimationFrame(function tick(now){
              var blend=0;
              if(swoopFrom>=0){ var el=now-swoopFrom; blend = el>=SWOOP ? 1 : ease(el/SWOOP); }
              place(blend, true, now);
              var show=blend>0.98;
              labels.A.classList.toggle("on",show); labels.B.classList.toggle("on",show);
              raf=requestAnimationFrame(tick);
            });
          }
          BN.register({
            still: function(){ stopRaf(); swoopFrom=-1; paintStatic(1,true); },
            // The flock jitters through the establishing beat — a murmuration holding
            // perfectly still is not one.
            open:  function(){ stopRaf(); swoopFrom=-1; paintStatic(0,false); startRaf(); },
            play:  async function(){
              swoopFrom=performance.now();
              await BN.wait(SWOOP+SETTLE);
              stopRaf(); paintStatic(1,true);
            }
          });
        </script>
        </body></html>
        """
    }

    /// AutoCode (study tools #1) — quote streams in, the AI code arrives proposed,
    /// is accepted, goes solid, then a 3-play burst rests. Tag + quote CSS copied
    /// from badge.css / blockquote.css (dark-mode selector adapted to data-appearance).
    /// The AI-tagging illustration.
    ///
    /// Mixed by nature, which is the point: the sentiment badge and the speaker
    /// role are **OURS** and lift from `enums.*`; the quotes are the
    /// participant's; the code badges belong to whichever codebook produced
    /// them. See `docs/design-i18n.md` §"Examples, mockups and illustrations".
    static func autocode(dark: Bool, palette: String, reduce: Bool,
                         strings: [String: String]) -> String {
        let kind = WelcomeIllustration.autocode
        return """
        <!doctype html><html data-appearance="\(dark ? "dark" : "light")" data-palette="\(palette)" data-reduce="\(reduce ? "1" : "0")">
        <head><meta charset="utf-8"><style>
          :root{
            --bn-colour-quote-bg:#f9fafb; --bn-colour-border:#e5e7eb; --bn-colour-muted:#6b7280; --bn-colour-accent:#007aff;
            --bn-colour-text:#1a1a1a; --bn-colour-bg:#ffffff; --bn-colour-badge-bg:#f3f4f6; --bn-colour-badge-text:#374151;
            --bn-colour-user-tag-bg:#f3f4f6; --bn-colour-success:#16a34a; --bn-colour-danger:#dc2626;
            --bn-sentiment-satisfaction:#16a34a; --bn-sentiment-satisfaction-bg:#f0fdf4;
            --code-blue-bg:#dbeafe; --code-violet-bg:#ede9fe;
            --bn-font-mono:ui-monospace,Menlo,monospace;
            --bn-font-body:-apple-system,"SF Pro Text",system-ui,sans-serif;
            --bn-radius-sm:3px; --bn-radius-md:6px;
            --bn-space-xs:0.15rem; --bn-space-sm:0.35rem; --bn-space-md:0.75rem;
            --bn-text-body:0.9375rem; --bn-text-body-lh:1.5; --bn-text-label:0.8125rem; --bn-text-badge:0.72rem; --bn-text-micro:0.6rem;
            --bn-weight-normal:420; --bn-weight-emphasis:490; --bn-weight-strong:700;
          }
          html[data-appearance="dark"]{
            --bn-colour-quote-bg:#1a1a1a; --bn-colour-border:#2d2d2d; --bn-colour-muted:#9ca3af; --bn-colour-accent:#0a84ff;
            --bn-colour-text:#e5e7eb; --bn-colour-bg:#111111; --bn-colour-badge-bg:#252525; --bn-colour-badge-text:#d1d5db;
            --bn-colour-user-tag-bg:#252525; --bn-colour-success:#4ade80; --bn-colour-danger:#f87171;
            --bn-sentiment-satisfaction:#4ade80; --bn-sentiment-satisfaction-bg:#0f2918;
            --code-blue-bg:#1e3a5f; --code-violet-bg:#3b2f5c;
          }
          html[data-palette="edo"]{
            --bn-colour-quote-bg:#f0e9d8; --bn-colour-border:#d4c9a8; --bn-colour-muted:#4a698a; --bn-colour-accent:#0f5c9e;
            --bn-colour-text:#1b2230; --bn-colour-bg:#fdfbf7; --bn-colour-badge-bg:#e8dfc9; --bn-colour-badge-text:#2d3654;
            --bn-colour-user-tag-bg:#e8dfc9;
          }
          html[data-palette="edo"][data-appearance="dark"]{
            --bn-colour-quote-bg:#211e18; --bn-colour-border:#2d2820; --bn-colour-muted:#7ba8a0; --bn-colour-accent:#4d9fe0;
            --bn-colour-text:#e8e3d6; --bn-colour-bg:#1a1816; --bn-colour-badge-bg:#2d2820; --bn-colour-badge-text:#c4b898;
            --bn-colour-user-tag-bg:#2d2820;
          }
          *{ box-sizing:border-box; }
          html,body{ margin:0; height:100%; overflow:hidden; background:transparent; }
          body{ display:flex; align-items:center; padding:2px 12px; font-family:var(--bn-font-body); color:var(--bn-colour-text); }
          #ac{ width:100%; }
          blockquote.quote-card{ font-family:var(--bn-font-body); color:var(--bn-colour-text); background:var(--bn-colour-quote-bg); border-left:1px solid var(--bn-colour-border); margin:0; padding:var(--bn-space-md) 1rem; border-radius:0 var(--bn-radius-md) var(--bn-radius-md) 0; width:100%; }
          blockquote .quote-row{ display:flex; gap:0.5rem; align-items:baseline; }
          blockquote .quote-row .timecode{ flex-shrink:0; }
          blockquote .quote-body{ flex:1; min-width:0; font-size:var(--bn-text-body); line-height:var(--bn-text-body-lh); }
          blockquote .timecode{ color:var(--bn-colour-accent); font-family:var(--bn-font-mono); font-size:var(--bn-text-label); }
          .timecode-bracket{ color:var(--bn-colour-muted); }
          blockquote .speaker{ color:var(--bn-colour-muted); font-size:var(--bn-text-label); white-space:nowrap; }
          .smart-quote{ color:var(--bn-colour-muted); }
          .speaker .badge{ margin-left:4px; }
          .quote-card .badges{ display:flex; gap:var(--bn-space-sm); margin-top:0.45rem; flex-wrap:wrap; align-items:center; }
          .badge{ display:inline-block; font-family:var(--bn-font-mono); font-size:var(--bn-text-badge); padding:var(--bn-space-xs) 0.45rem; border-radius:var(--bn-radius-sm); background:var(--bn-colour-badge-bg); color:var(--bn-colour-badge-text); }
          .badge-satisfaction{ background:var(--bn-sentiment-satisfaction-bg); color:var(--bn-sentiment-satisfaction); }
          .badge-ai{ position:relative; }
          .badge-user{ background:var(--bn-colour-user-tag-bg); color:var(--bn-colour-text); font-weight:var(--bn-weight-normal); position:relative; }
          html[data-appearance="dark"] .badge-user{ color:#ffffff; font-weight:var(--bn-weight-emphasis); }
          .badge.code-blue{ background:var(--code-blue-bg); }
          .badge.code-violet{ background:var(--code-violet-bg); }
          .badge-add{ border:1px dashed var(--bn-colour-border); background:transparent; color:var(--bn-colour-muted); }
          @keyframes bn-proposed-pulse{ 0%{opacity:.5} 50%{opacity:.78} 100%{opacity:.5} }
          .badge-proposed{ animation:bn-proposed-pulse 3.9s ease-in-out infinite; border:1px dashed currentColor; position:relative; }
          .badge-action-pill{ position:absolute; top:calc(-0.3rem - 1px); right:calc(-0.3rem - 1px - 1rem); display:flex; gap:0; background:var(--bn-colour-bg); border-radius:8px; box-shadow:0 1px 4px rgba(0,0,0,.16),0 0 1px rgba(0,0,0,.06); opacity:0; pointer-events:none; overflow:hidden; z-index:1; }
          .badge-proposed.show-pill .badge-action-pill{ animation:pill-blink .72s ease-out; opacity:1; }
          .badge-action-deny,.badge-action-accept{ display:flex; align-items:center; justify-content:center; width:1rem; height:1rem; font-size:var(--bn-text-micro); font-weight:var(--bn-weight-strong); }
          .badge-action-deny{ color:var(--bn-colour-danger); }
          .badge-action-accept{ color:var(--bn-colour-success); border-left:1px solid var(--bn-colour-border); }
          .badge-action-accept.pressing{ background:#dcfce7; }
          html[data-appearance="dark"] .badge-action-accept.pressing{ background:rgba(22,163,74,.25); color:#4ade80; }
          @keyframes badge-accept-flash{ 0%{filter:brightness(1.35)} 100%{filter:brightness(1)} }
          .badge-accept-flash{ animation:badge-accept-flash .52s ease-out; }
          @keyframes badge-fade-in{ from{opacity:0; transform:scale(.8)} to{opacity:1; transform:scale(1)} }
          .badge-appearing{ animation:badge-fade-in .2s ease-out; }
          @keyframes chip-arrive{ 0%{opacity:0; transform:scale(.55); filter:brightness(1.7)} 55%{opacity:1; transform:scale(1.18); filter:brightness(1.5)} 78%{transform:scale(.95); filter:brightness(1.15)} 100%{transform:scale(1); filter:brightness(1)} }
          .chip-arrive{ transform-origin:center; animation:chip-arrive .8s cubic-bezier(.34,1.56,.64,1); }
          @keyframes pill-blink{ 0%{opacity:0} 22%{opacity:1} 42%{opacity:.12} 66%{opacity:1} 100%{opacity:1} }
          @keyframes pill-vanish{ from{opacity:1; transform:scale(1)} to{opacity:0; transform:scale(.5)} }
          .badge-action-pill.vanishing{ animation:pill-vanish .31s ease forwards; }
          .caret{ display:inline-block; width:2px; height:1em; background:var(--bn-colour-accent); margin-left:1px; vertical-align:text-bottom; }
          .caret.blink{ animation:caret-blink 1s step-end infinite; }
          @keyframes caret-blink{ 50%{opacity:0} }
          .quote-card.card-hidden{ opacity:0; transition:opacity .45s ease; }
          .quote-card.card-shown{ opacity:1; transition:opacity .45s ease; }
          @media (prefers-reduced-motion:reduce){ *{ animation:none !important; transition:none !important; } }
        </style></head>
        <body><div id="ac"></div>
        \(stringsBlock(strings))
        \(curtain(kind))
        <script>
          var host=document.getElementById("ac");
          var REDUCED=document.documentElement.getAttribute("data-reduce")==="1"||matchMedia("(prefers-reduced-motion:reduce)").matches;
          var PACE=\(WelcomeTempo.jsStretch(for: kind));
          function sleep(ms){ return new Promise(function(r){ setTimeout(r, Math.round(ms*PACE)); }); }
          function nap(ms){ return sleep(ms); }   // PACE lives in sleep now; nap kept as the beat verb
          var QUOTES=[
            { time:"11:30", speaker:"p1", role:S["role"], sentiment:S["sentiment"], q:S["q1"], code:"visible options", codeClass:"code-blue" },
            { time:"13:08", speaker:"p1", role:S["role"], sentiment:S["sentiment"], q:S["q2"], code:"platform convention", codeClass:"code-violet" }
          ];
          function cardHTML(d){
            return '<blockquote class="quote-card card-hidden"><div class="quote-row">'
              +'<span class="timecode"><span class="timecode-bracket">[</span>'+d.time+'<span class="timecode-bracket">]</span></span>'
              +'<div class="quote-body"><span class="quote-text-wrapper"><span class="smart-quote">“</span><span class="quote-text"></span><span class="smart-quote closing" style="visibility:hidden">”</span></span>'
              +'<span class="speaker" style="visibility:hidden"><span class="badge">'+d.speaker+'</span><span class="badge">'+d.role+'</span></span>'
              +'<div class="badges"></div></div></div></blockquote>';
          }
          // The finished frame, drawn in one go. This is what a RESTING cell shows and
          // what reduce-motion shows — the same picture the pass ends on, which is why
          // the curtain can fall on it without the image changing.
          function paintStill(d){
            host.innerHTML=cardHTML(d);
            var card=host.querySelector(".quote-card"), qtext=host.querySelector(".quote-text"),
                qclose=host.querySelector(".smart-quote.closing"), speaker=host.querySelector(".speaker"), badges=host.querySelector(".badges");
            qtext.textContent=d.q; qclose.style.visibility=""; speaker.style.visibility="";
            // Built, not concatenated: a sentiment or code reaching innerHTML
            // is outside the one escape site (see `stringsBlock`).
            badges.textContent="";
            [["badge badge-ai badge-satisfaction", d.sentiment],
             ["badge badge-user "+d.codeClass,     d.code],
             ["badge badge-add",                   "+"]].forEach(function(b){
              var e=document.createElement("span"); e.className=b[0]; e.textContent=b[1]; badges.appendChild(e);
            });
            card.classList.remove("card-hidden"); card.classList.add("card-shown");
          }
          async function runCard(d){
            host.innerHTML=cardHTML(d);
            var card=host.querySelector(".quote-card"), qtext=host.querySelector(".quote-text"),
                qclose=host.querySelector(".smart-quote.closing"), speaker=host.querySelector(".speaker"), badges=host.querySelector(".badges");
            await sleep(60);
            card.classList.remove("card-hidden"); card.classList.add("card-shown");
            var caret=document.createElement("span"); caret.className="caret blink"; qtext.after(caret);
            var words=d.q.split(" ");
            for(var i=0;i<words.length;i++){ qtext.textContent+=(i?" ":"")+words[i]; await sleep(46); }
            caret.classList.remove("blink"); await nap(260); caret.remove(); qclose.style.visibility="";
            speaker.style.visibility=""; speaker.classList.add("badge-appearing"); await nap(720);
            var sent=document.createElement("span"); sent.className="badge badge-ai badge-satisfaction badge-appearing"; sent.textContent=d.sentiment; badges.appendChild(sent);
            var add=document.createElement("span"); add.className="badge badge-add"; add.textContent="+"; badges.appendChild(add);
            await nap(1200);
            var chip=document.createElement("span"); chip.className="badge badge-proposed "+d.codeClass+" chip-arrive";
            chip.innerHTML=d.code+'<span class="badge-action-pill"><span class="badge-action-deny">✕</span><span class="badge-action-accept">✓</span></span>';
            badges.insertBefore(chip, add);
            await nap(760);
            chip.classList.add("show-pill"); await nap(1300);
            var acc=chip.querySelector(".badge-action-accept"); acc.classList.add("pressing"); await nap(260);
            var pill=chip.querySelector(".badge-action-pill"); if(pill) pill.classList.add("vanishing");
            chip.classList.remove("badge-proposed","show-pill","chip-arrive"); chip.classList.add("badge-user");
            void chip.offsetWidth; chip.classList.add("badge-accept-flash");
            await nap(300); if(pill) pill.remove();
            // No trailing rest here — the curtain owns the end hold now, for every
            // illustration at once, so the dwell cannot drift per picture.
          }
          // One quote per turn, picked when the curtain is DOWN — so the establishing
          // beat is on the card this pass is actually about.
          var current=QUOTES[0];
          BN.register({
            still: function(){ paintStill(current); },
            open:  function(){
              current = REDUCED ? QUOTES[0] : QUOTES[Math.floor(Math.random()*QUOTES.length)];
              host.innerHTML=cardHTML(current);
            },
            play:  function(){ return runCard(current); }
          });
        </script>
        </body></html>
        """
    }

    /// Manual tags (Codebooks) — the researcher hand-builds a codebook group:
    /// title + description + codes typed via the real + → type → commit flow, in the
    /// real codebook OKLCH colours (ux 250 / opp 75). The human counterpart to
    /// AutoCode; one group per turn (the baton owns the rhythm).
    static func manualTags(dark: Bool, palette: String, reduce: Bool,
                           strings: [String: String]) -> String {
        let kind = WelcomeIllustration.manualTags
        return """
        <!doctype html><html data-appearance="\(dark ? "dark" : "light")" data-palette="\(palette)" data-reduce="\(reduce ? "1" : "0")">
        <head><meta charset="utf-8"><style>
          :root{
            --bn-colour-quote-bg:#f9fafb; --bn-colour-border:#e5e7eb; --bn-colour-muted:#6b7280; --bn-colour-accent:#007aff;
            --bn-colour-text:#1a1a1a; --bn-colour-bg:#ffffff; --bn-colour-badge-bg:#f3f4f6; --bn-colour-badge-text:#374151;
            --bn-colour-user-tag-bg:#f3f4f6;
            --bn-font-mono:ui-monospace,Menlo,monospace;
            --bn-font-body:-apple-system,"SF Pro Text",system-ui,sans-serif;
            --bn-radius-sm:3px; --bn-space-xs:0.15rem;
            --bn-text-label:0.8125rem; --bn-text-badge:0.72rem;
            --bn-weight-normal:420; --bn-weight-emphasis:490;
          }
          html[data-appearance="dark"]{
            --bn-colour-border:#2d2d2d; --bn-colour-muted:#9ca3af; --bn-colour-accent:#0a84ff;
            --bn-colour-text:#e5e7eb; --bn-colour-badge-bg:#252525; --bn-colour-badge-text:#d1d5db; --bn-colour-user-tag-bg:#252525;
          }
          html[data-palette="edo"]{
            --bn-colour-border:#d4c9a8; --bn-colour-muted:#4a698a; --bn-colour-accent:#0f5c9e; --bn-colour-text:#1b2230;
          }
          html[data-palette="edo"][data-appearance="dark"]{
            --bn-colour-border:#2d2820; --bn-colour-muted:#7ba8a0; --bn-colour-accent:#4d9fe0; --bn-colour-text:#e8e3d6;
          }
          *{ box-sizing:border-box; }
          html,body{ margin:0; height:100%; overflow:hidden; background:transparent; }
          body{ display:flex; align-items:center; padding:2px 12px; font-family:var(--bn-font-body); color:var(--bn-colour-text); }
          #mt{ width:100%; }
          .badge{ display:inline-block; font-family:var(--bn-font-mono); font-size:var(--bn-text-badge); padding:var(--bn-space-xs) 0.45rem; border-radius:var(--bn-radius-sm); background:var(--bn-colour-badge-bg); color:var(--bn-colour-badge-text); }
          .badge-user{ background:var(--bn-colour-user-tag-bg); color:var(--bn-colour-text); font-weight:var(--bn-weight-normal); }
          html[data-appearance="dark"] .badge-user{ color:#ffffff; font-weight:var(--bn-weight-emphasis); }
          @keyframes badge-fade-in{ from{opacity:0; transform:scale(.8)} to{opacity:1; transform:scale(1)} }
          .badge-appearing{ animation:badge-fade-in .2s ease-out; }
          .caret{ display:inline-block; width:2px; height:1em; background:var(--bn-colour-accent); margin-left:1px; vertical-align:text-bottom; }
          .caret.blink{ animation:caret-blink 1s step-end infinite; }
          @keyframes caret-blink{ 50%{opacity:0} }
          .cb-group{ width:100%; border-radius:8px; padding:10px 12px; background:var(--grp-bg);
                     border:1px solid color-mix(in oklch, var(--grp-bg), var(--bn-colour-border) 55%);
                     opacity:0; transform:translateX(16px); transition:opacity .4s ease, transform .4s ease; }
          .cb-group.slide-in{ opacity:1; transform:none; }
          .group-title{ font-size:var(--bn-text-label); font-weight:var(--bn-weight-emphasis); color:var(--bn-colour-text); line-height:1.45; min-height:1.2em; }
          .group-subtitle{ font-size:11px; color:var(--bn-colour-muted); line-height:1.35; margin-top:1px; min-height:1em; }
          .tag-list{ display:flex; flex-direction:column; gap:3px; margin-top:7px; }
          .tag-row{ display:flex; align-items:center; min-height:1.4em; }
          .cb-tag{ background:var(--tag-bg); }
          .cb-input{ font-family:var(--bn-font-mono); font-size:var(--bn-text-badge); color:var(--bn-colour-text); }
          .grp-ux{ --grp-bg:oklch(97% 0.015 250); } .grp-opp{ --grp-bg:oklch(97% 0.015 75); }
          html[data-appearance="dark"] .grp-ux{ --grp-bg:oklch(24% 0.03 250); } html[data-appearance="dark"] .grp-opp{ --grp-bg:oklch(24% 0.028 75); }
          .grp-ux .s0{ --tag-bg:oklch(93% 0.045 250); } .grp-ux .s1{ --tag-bg:oklch(89% 0.06 250); } .grp-ux .s2{ --tag-bg:oklch(85% 0.075 250); } .grp-ux .s3{ --tag-bg:oklch(82% 0.09 250); } .grp-ux .s4{ --tag-bg:oklch(78% 0.10 250); }
          .grp-opp .s0{ --tag-bg:oklch(93% 0.05 75); } .grp-opp .s1{ --tag-bg:oklch(89% 0.065 75); } .grp-opp .s2{ --tag-bg:oklch(85% 0.08 75); } .grp-opp .s3{ --tag-bg:oklch(82% 0.095 75); } .grp-opp .s4{ --tag-bg:oklch(78% 0.105 75); }
          html[data-appearance="dark"] .grp-ux .s0{ --tag-bg:oklch(40% 0.07 250); } html[data-appearance="dark"] .grp-ux .s1{ --tag-bg:oklch(44% 0.08 250); } html[data-appearance="dark"] .grp-ux .s2{ --tag-bg:oklch(48% 0.09 250); } html[data-appearance="dark"] .grp-ux .s3{ --tag-bg:oklch(52% 0.10 250); } html[data-appearance="dark"] .grp-ux .s4{ --tag-bg:oklch(56% 0.11 250); }
          html[data-appearance="dark"] .grp-opp .s0{ --tag-bg:oklch(40% 0.07 75); } html[data-appearance="dark"] .grp-opp .s1{ --tag-bg:oklch(44% 0.08 75); } html[data-appearance="dark"] .grp-opp .s2{ --tag-bg:oklch(48% 0.09 75); } html[data-appearance="dark"] .grp-opp .s3{ --tag-bg:oklch(52% 0.10 75); } html[data-appearance="dark"] .grp-opp .s4{ --tag-bg:oklch(56% 0.11 75); }
          @media (prefers-reduced-motion:reduce){ *{ animation:none !important; transition:none !important; } }
        </style></head>
        <body><div id="mt"></div>
        \(stringsBlock(strings))
        \(curtain(kind))
        <script>
          var host=document.getElementById("mt");
          var REDUCED=document.documentElement.getAttribute("data-reduce")==="1"||matchMedia("(prefers-reduced-motion:reduce)").matches;
          var PACE=\(WelcomeTempo.jsStretch(for: kind));
          function sleep(ms){ return new Promise(function(r){ setTimeout(r, Math.round(ms*PACE)); }); }
          function nap(ms){ return sleep(ms); }   // PACE lives in sleep now; nap kept as the beat verb
          var GROUPS=[
            { cls:"grp-ux",  title:S["g1"], subtitle:S["g1d"],
              tags:[S["g1t0"],S["g1t1"],S["g1t2"],S["g1t3"],S["g1t4"]] },
            { cls:"grp-opp", title:S["g2"], subtitle:S["g2d"],
              tags:[S["g2t0"],S["g2t1"],S["g2t2"],S["g2t3"]] }
          ];
          async function typeInto(el, text, msPerChar){ for(var i=0;i<text.length;i++){ el.textContent += text[i]; await sleep(msPerChar); } }
          function shell(g){
            host.innerHTML='<div class="cb-group '+g.cls+'"><div class="group-title"></div><div class="group-subtitle"></div><div class="tag-list"></div></div>';
            var grp=host.querySelector(".cb-group");
            void grp.offsetWidth; grp.classList.add("slide-in");
          }
          // The finished group — what a resting cell shows, and where the pass ends.
          function paintStill(g){
            shell(g);
            var titleEl=host.querySelector(".group-title"), subEl=host.querySelector(".group-subtitle"),
                list=host.querySelector(".tag-list");
            titleEl.textContent=g.title; subEl.textContent=g.subtitle;
            for(var k=0;k<g.tags.length;k++){ var r=document.createElement("div"); r.className="tag-row";
              var c=document.createElement("span"); c.className="badge badge-user cb-tag s"+k; c.textContent=g.tags[k]; r.appendChild(c); list.appendChild(r); }
          }
          async function buildGroup(g){
            shell(g);
            var titleEl=host.querySelector(".group-title"), subEl=host.querySelector(".group-subtitle"),
                list=host.querySelector(".tag-list");
            await nap(140);
            await typeInto(titleEl, g.title, 46);      // title, by hand
            await nap(240);
            await typeInto(subEl, g.subtitle, 26);     // description
            await nap(340);
            for(var i=0;i<g.tags.length;i++){          // each code via + -> type -> commit -> chip
              var ed=document.createElement("div"); ed.className="tag-row editor";
              var inp=document.createElement("span"); inp.className="cb-input";
              var caret=document.createElement("span"); caret.className="caret blink";
              ed.appendChild(inp); ed.appendChild(caret); list.appendChild(ed);
              await typeInto(inp, g.tags[i], 44);
              caret.classList.remove("blink"); await nap(230);
              ed.remove();
              var row=document.createElement("div"); row.className="tag-row";
              var chip=document.createElement("span"); chip.className="badge badge-user cb-tag badge-appearing s"+i;
              chip.textContent=g.tags[i]; row.appendChild(chip); list.appendChild(row);
              await nap(380);
            }
            // The hold on the finished group is the curtain's now, not this file's.
          }
          // One group per turn, chosen behind the curtain so the establishing beat is
          // on the group this pass builds.
          var current=GROUPS[0];
          BN.register({
            still: function(){ paintStill(current); },
            open:  function(){
              current = REDUCED ? GROUPS[0] : GROUPS[Math.floor(Math.random()*GROUPS.length)];
              shell(current);
            },
            play:  function(){ return buildGroup(current); }
          });
        </script>
        </body></html>
        """
    }

    /// Tag (study-tools #3) — pointer arcs onto the card's left rule (chrome, NOT the
    /// words — clicking the text opens trim/edit), a plain click focuses + single-selects
    /// (real .bn-focused.bn-selected), the `t` keycap presses under the cursor, and a code
    /// types itself in as a real .badge-user chip. Real selection colours; plays once/turn.
    static func tag(dark: Bool, palette: String, reduce: Bool,
                    strings: [String: String]) -> String {
        let kind = WelcomeIllustration.tag
        return """
        <!doctype html><html data-appearance="\(dark ? "dark" : "light")" data-palette="\(palette)" data-reduce="\(reduce ? "1" : "0")">
        <head><meta charset="utf-8"><style>
          :root{
            --bn-colour-quote-bg:#f9fafb; --bn-colour-border:#e5e7eb; --bn-colour-muted:#6b7280; --bn-colour-accent:#007aff;
            --bn-colour-text:#1a1a1a; --bn-colour-bg:#ffffff; --bn-colour-badge-bg:#f3f4f6; --bn-colour-badge-text:#374151;
            --bn-colour-user-tag-bg:#f3f4f6;
            --bn-sentiment-satisfaction:#16a34a; --bn-sentiment-satisfaction-bg:#f0fdf4; --code-blue-bg:#dbeafe;
            --bn-selection-bg:#eef4fc; --bn-selection-border:var(--bn-colour-accent);
            --bn-focus-shadow:0 3px 12px rgba(0,0,0,0.12), 0 0 0 1px rgba(0,0,0,0.05);
            --bn-colour-border-hover:#d1d5db;
            --bn-cap-face:#fbfbfc; --bn-cap-face-lo:#f0f1f3; --bn-cap-highlight:rgba(255,255,255,.9); --bn-cap-edge:#cfd2d7;
            --bn-font-mono:ui-monospace,Menlo,monospace;
            --bn-font-body:-apple-system,"SF Pro Text",system-ui,sans-serif;
            --bn-radius-sm:3px; --bn-radius-md:6px;
            --bn-space-xs:0.15rem; --bn-space-sm:0.35rem;
            --bn-text-body:0.9375rem; --bn-text-body-lh:1.5; --bn-text-label:0.8125rem; --bn-text-badge:0.72rem;
            --bn-weight-normal:420; --bn-weight-emphasis:490;
          }
          html[data-appearance="dark"]{
            --bn-colour-quote-bg:#1a1a1a; --bn-colour-border:#2d2d2d; --bn-colour-muted:#9ca3af; --bn-colour-accent:#0a84ff;
            --bn-colour-text:#e5e7eb; --bn-colour-bg:#111111; --bn-colour-badge-bg:#252525; --bn-colour-badge-text:#d1d5db;
            --bn-colour-user-tag-bg:#252525;
            --bn-sentiment-satisfaction:#4ade80; --bn-sentiment-satisfaction-bg:#0f2918; --code-blue-bg:#1e3a5f;
            --bn-selection-bg:#1a2838; --bn-colour-border-hover:#3a3a3a;
            --bn-cap-face:#2c2c2e; --bn-cap-face-lo:#232325; --bn-cap-highlight:rgba(255,255,255,.06); --bn-cap-edge:#000;
          }
          html[data-palette="edo"]{
            --bn-colour-quote-bg:#f0e9d8; --bn-colour-border:#d4c9a8; --bn-colour-muted:#4a698a; --bn-colour-accent:#0f5c9e;
            --bn-colour-text:#1b2230; --bn-colour-bg:#fdfbf7; --bn-colour-badge-bg:#e8dfc9; --bn-colour-badge-text:#2d3654;
            --bn-colour-user-tag-bg:#e8dfc9;
            --bn-selection-bg:#e0e8f0; --bn-colour-border-hover:#c4b896;
            --bn-focus-shadow:0 3px 12px rgba(30,20,10,0.12), 0 0 0 1px rgba(30,20,10,0.06);
            --bn-cap-face:#fdfbf7; --bn-cap-face-lo:#f3ecdb; --bn-cap-highlight:rgba(255,255,255,.85); --bn-cap-edge:#d4c9a8;
          }
          html[data-palette="edo"][data-appearance="dark"]{
            --bn-colour-quote-bg:#211e18; --bn-colour-border:#2d2820; --bn-colour-muted:#7ba8a0; --bn-colour-accent:#4d9fe0;
            --bn-colour-text:#e8e3d6; --bn-colour-bg:#1a1816; --bn-colour-badge-bg:#2d2820; --bn-colour-badge-text:#c4b898;
            --bn-colour-user-tag-bg:#2d2820;
            --bn-selection-bg:#1e2830; --bn-colour-border-hover:#3a3428;
            --bn-cap-face:#211e18; --bn-cap-face-lo:#1a1816; --bn-cap-highlight:rgba(255,255,255,.05); --bn-cap-edge:#000;
          }
          *{ box-sizing:border-box; }
          html,body{ margin:0; height:100%; overflow:hidden; background:transparent; }
          body{ display:flex; align-items:center; padding:10px 14px; font-family:var(--bn-font-body); color:var(--bn-colour-text); }
          #stage{ position:relative; width:100%; }
          .sh-stage{ display:flex; flex-direction:column; gap:7px; }
          blockquote.quote-card{ position:relative; font-family:var(--bn-font-body); color:var(--bn-colour-text); background:var(--bn-colour-quote-bg); border-left:1px solid var(--bn-colour-border); margin:0; padding:0.55rem 0.85rem; border-radius:0 var(--bn-radius-md) var(--bn-radius-md) 0; width:100%; }
          blockquote .quote-row{ display:flex; gap:0.5rem; align-items:baseline; }
          blockquote .timecode{ color:var(--bn-colour-accent); font-family:var(--bn-font-mono); font-size:var(--bn-text-label); flex-shrink:0; }
          .timecode-bracket{ color:var(--bn-colour-muted); }
          blockquote .quote-body{ flex:1; min-width:0; font-size:var(--bn-text-body); line-height:var(--bn-text-body-lh); }
          blockquote .speaker{ color:var(--bn-colour-muted); font-size:var(--bn-text-label); white-space:nowrap; }
          .speaker .badge{ margin-left:4px; }
          .smart-quote{ color:var(--bn-colour-muted); }
          .quote-card .badges{ display:flex; gap:var(--bn-space-sm); margin-top:0.45rem; flex-wrap:wrap; align-items:center; }
          .badge{ display:inline-block; font-family:var(--bn-font-mono); font-size:var(--bn-text-badge); padding:var(--bn-space-xs) 0.45rem; border-radius:var(--bn-radius-sm); background:var(--bn-colour-badge-bg); color:var(--bn-colour-badge-text); }
          .badge-satisfaction{ background:var(--bn-sentiment-satisfaction-bg); color:var(--bn-sentiment-satisfaction); }
          .badge-user{ background:var(--bn-colour-user-tag-bg); color:var(--bn-colour-text); font-weight:var(--bn-weight-normal); }
          html[data-appearance="dark"] .badge-user{ color:#ffffff; font-weight:var(--bn-weight-emphasis); }
          .badge.code-blue{ background:var(--code-blue-bg); }
          .badge-add{ border:1px dashed var(--bn-colour-border); background:transparent; color:var(--bn-colour-muted); }
          .cb-input{ font-family:var(--bn-font-mono); font-size:var(--bn-text-badge); color:var(--bn-colour-text); }
          .caret{ display:inline-block; width:2px; height:1em; background:var(--bn-colour-accent); margin-left:1px; vertical-align:text-bottom; }
          .caret.blink{ animation:caret-blink 1s step-end infinite; }
          @keyframes caret-blink{ 50%{opacity:0} }
          @keyframes badge-fade-in{ from{opacity:0; transform:scale(.8)} to{opacity:1; transform:scale(1)} }
          .badge-appearing{ animation:badge-fade-in .2s ease-out; }
          blockquote.quote-card.bn-focused{ background:var(--bn-colour-bg); box-shadow:var(--bn-focus-shadow); z-index:2; }
          blockquote.quote-card.bn-selected{ background:var(--bn-selection-bg); border-left-color:var(--bn-selection-border); }
          .cap{ position:absolute; z-index:8; display:inline-flex; align-items:center; justify-content:center; min-width:1.7em; height:1.7em; padding:0 .42em; font-family:var(--bn-font-mono); font-size:var(--bn-text-label); font-weight:500; line-height:1; color:var(--bn-colour-text); border-radius:5px; pointer-events:none; }
          .cap--raised{ background:linear-gradient(var(--bn-cap-face),var(--bn-cap-face-lo)); border:1px solid var(--bn-colour-border-hover); box-shadow:0 1.5px 0 0 var(--bn-cap-edge), inset 0 1px 0 0 var(--bn-cap-highlight); }
          @keyframes cap-enter{ from{opacity:0; transform:translateY(7px) scale(.9)} to{opacity:1; transform:translateY(0) scale(1)} }
          .cap-enter{ animation:cap-enter .2s ease-out; }
          @keyframes cap-leave{ to{opacity:0; transform:translateY(-5px) scale(.92)} }
          .cap-leave{ animation:cap-leave .22s ease forwards; }
          .cap.cap-press{ transform:translateY(1.5px); box-shadow:inset 0 1px 2px rgba(0,0,0,.2), 0 0 0 3px var(--bn-selection-border); filter:brightness(.97); }
          .ptr{ position:absolute; left:0; top:0; z-index:9; pointer-events:none; filter:drop-shadow(0 1px 1.5px rgba(0,0,0,.35)); }
          .ptr-ico{ display:block; transform-origin:4px 3px; }
          @keyframes ptr-click{ 0%{transform:scale(1)} 45%{transform:scale(.8)} 100%{transform:scale(1)} }
          .ptr.ptr-click .ptr-ico{ animation:ptr-click .24s ease; }
          @media (prefers-reduced-motion:reduce){ *{ animation:none !important; transition:none !important; } }
        </style></head>
        <body><div id="stage"></div>
        \(stringsBlock(strings))
        \(curtain(kind))
        <script>
          var host=document.getElementById("stage");
          var REDUCED=document.documentElement.getAttribute("data-reduce")==="1"||matchMedia("(prefers-reduced-motion:reduce)").matches;
          var PACE=\(WelcomeTempo.jsStretch(for: kind));
          function sleep(ms){ return new Promise(function(r){ setTimeout(r, Math.round(ms*PACE)); }); }
          function nap(ms){ return sleep(ms); }   // PACE lives in sleep now; nap kept as the beat verb
          function settle(){ return new Promise(function(r){ requestAnimationFrame(function(){ requestAnimationFrame(r); }); }); }
          var PTR_SVG='<svg width="21" height="21" viewBox="0 0 12 19"><path d="M1.2 1.2 L1.2 14.6 L4.8 11.3 L7.1 16.8 L9.3 15.8 L7.0 10.4 L11.4 10.4 Z" fill="#ffffff" stroke="#111111" stroke-width="1.1" stroke-linejoin="round"/></svg>';
          function mkPointer(){ var p=document.createElement("div"); p.className="ptr"; p.innerHTML='<span class="ptr-ico">'+PTR_SVG+'</span>'; host.appendChild(p); return p; }
          function relXY(el, dx, dy){ var hr=host.getBoundingClientRect(), r=el.getBoundingClientRect(); return [r.left-hr.left+(dx||0), r.top-hr.top+(dy||0)]; }
          function setPtr(p,x,y){ p.style.transition="none"; p.style.transform="translate("+x+"px,"+y+"px)"; p._x=x; p._y=y; }
          function bez(a,c,b,t){ var u=1-t; return u*u*a+2*u*t*c+t*t*b; }
          function glideCurve(p, el, dx, dy){
            var e=relXY(el,dx,dy), ex=e[0], ey=e[1];
            var sx=(p._x!=null?p._x:ex), sy=(p._y!=null?p._y:ey);
            var vx=ex-sx, vy=ey-sy, dist=Math.hypot(vx,vy)||1, bow=Math.min(48,dist*0.22);
            var cx=(sx+ex)/2+(-vy/dist)*bow, cy=(sy+ey)/2+(vx/dist)*bow, N=18, frames=[];
            for(var i=0;i<=N;i++){ var t=i/N; frames.push({transform:"translate("+bez(sx,cx,ex,t)+"px,"+bez(sy,cy,ey,t)+"px)"}); }
            p.style.transition="none"; p.animate(frames,{duration:Math.round(640*PACE), easing:"ease-in-out", fill:"forwards"});
            p._x=ex; p._y=ey; return nap(640);
          }
          async function clickPulse(p){ p.classList.remove("ptr-click"); void p.offsetWidth; p.classList.add("ptr-click"); await nap(260); }
          function fadePtr(p){ p.style.transition="opacity .35s ease"; p.style.opacity="0"; }
          function mkCap(x,y,letter){ var c=document.createElement("span"); c.className="cap cap--raised cap-enter"; c.textContent=letter; c.style.left=x+"px"; c.style.top=y+"px"; host.appendChild(c); return c; }
          async function pressCap(c){ await nap(140); c.classList.add("cap-press"); await nap(150); c.classList.remove("cap-press"); await nap(150); }
          async function leaveCap(c){ c.classList.remove("cap-enter"); void c.offsetWidth; c.classList.add("cap-leave"); await nap(240); c.remove(); }
          async function typeInto(el, text, ms){ for(var i=0;i<text.length;i++){ el.textContent+=text[i]; await sleep(ms); } }
          var TAGQ={ time:"09:14", speaker:"p3", role:S["role"], sentiment:S["sentiment"], q:S["q"], tag:S["code"], tagClass:"code-blue" };
          function tagCard(d){
            return '<blockquote class="quote-card sh-card"><div class="quote-row">'
              +'<span class="timecode"><span class="timecode-bracket">[</span>'+d.time+'<span class="timecode-bracket">]</span></span>'
              +'<div class="quote-body"><span class="smart-quote">“</span>'+d.q+'<span class="smart-quote">”</span> '
              +'<span class="speaker"><span class="badge">'+d.speaker+'</span><span class="badge">'+d.role+'</span></span>'
              +'<div class="badges"><span class="badge badge-ai badge-satisfaction">'+d.sentiment+'</span><span class="badge badge-add">+</span></div>'
              +'</div></div></blockquote>';
          }
          // The card is built UP FRONT now, not inside the play. It used to be the
          // first line of `runTag`, so the three-second "rest on the opening frame"
          // was three seconds of an empty box followed by a card snapping in — the
          // establishing beat had nothing to establish.
          function buildTag(){
            host.innerHTML='<div class="sh-stage">'+tagCard(TAGQ)+'</div>';
          }
          function paintStill(){
            buildTag();
            var badges=host.querySelector(".badges"), add=host.querySelector(".badge-add");
            var rc=document.createElement("span"); rc.className="badge badge-user "+TAGQ.tagClass; rc.textContent=TAGQ.tag;
            badges.insertBefore(rc, add);
          }
          async function runTag(){
            buildTag();
            var card=host.querySelector(".quote-card"), badges=host.querySelector(".badges"), add=host.querySelector(".badge-add");
            await settle();
            var p=mkPointer();
            var s=relXY(card, card.offsetWidth-6, card.offsetHeight+20); setPtr(p,s[0],s[1]);
            await nap(360);
            await glideCurve(p, card, 12, card.offsetHeight*0.5);      // arc onto the LEFT RULE (chrome, not the words)
            await clickPulse(p); card.classList.add("bn-focused","bn-selected");
            await nap(360);
            var cap=mkCap(p._x-2, p._y+14, "t");                       // key under the cursor, over empty gutter
            await pressCap(cap);
            var ed=document.createElement("span"); ed.className="cb-input";
            var caret=document.createElement("span"); caret.className="caret blink";
            badges.insertBefore(ed, add); badges.insertBefore(caret, add);
            await typeInto(ed, TAGQ.tag, 60);
            caret.classList.remove("blink"); await nap(220);
            ed.remove(); caret.remove();
            var chip=document.createElement("span"); chip.className="badge badge-user "+TAGQ.tagClass+" badge-appearing"; chip.textContent=TAGQ.tag;
            badges.insertBefore(chip, add);
            await leaveCap(cap);
            card.classList.remove("bn-focused","bn-selected"); fadePtr(p);
          }
          BN.register({ still: paintStill, open: buildTag, play: runTag });
        </script>
        </body></html>
        """
    }

    /// Star & hide (study-tools #4) — pointer arcs onto card A's rule, clicks (focus+select),
    /// `s` stars it (real #999/#ccc tint differential + weight bump + star-pop); then card B,
    /// `h` collapses it away (real .bn-hiding) and the "N hidden" count ticks up. Plays once/turn.
    static func starHide(dark: Bool, palette: String, reduce: Bool,
                         strings: [String: String]) -> String {
        let kind = WelcomeIllustration.starHide
        return """
        <!doctype html><html data-appearance="\(dark ? "dark" : "light")" data-palette="\(palette)" data-reduce="\(reduce ? "1" : "0")">
        <head><meta charset="utf-8"><style>
          :root{
            --bn-colour-quote-bg:#f9fafb; --bn-colour-border:#e5e7eb; --bn-colour-muted:#6b7280; --bn-colour-accent:#007aff;
            --bn-colour-text:#1a1a1a; --bn-colour-bg:#ffffff; --bn-colour-badge-bg:#f3f4f6; --bn-colour-badge-text:#374151;
            --bn-sentiment-satisfaction:#16a34a; --bn-sentiment-satisfaction-bg:#f0fdf4;
            --bn-selection-bg:#eef4fc; --bn-selection-border:var(--bn-colour-accent);
            --bn-focus-shadow:0 3px 12px rgba(0,0,0,0.12), 0 0 0 1px rgba(0,0,0,0.05);
            --bn-colour-starred:#999; --bn-colour-icon-idle:#c9ccd1; --bn-colour-border-hover:#d1d5db;
            --bn-cap-face:#fbfbfc; --bn-cap-face-lo:#f0f1f3; --bn-cap-highlight:rgba(255,255,255,.9); --bn-cap-edge:#cfd2d7;
            --bn-font-mono:ui-monospace,Menlo,monospace;
            --bn-font-body:-apple-system,"SF Pro Text",system-ui,sans-serif;
            --bn-radius-sm:3px; --bn-radius-md:6px;
            --bn-space-xs:0.15rem; --bn-space-sm:0.35rem;
            --bn-text-body:0.9375rem; --bn-text-body-lh:1.5; --bn-text-label:0.8125rem; --bn-text-badge:0.72rem;
            --bn-weight-normal:420; --bn-weight-emphasis:490; --bn-weight-starred:520;
          }
          html[data-appearance="dark"]{
            --bn-colour-quote-bg:#1a1a1a; --bn-colour-border:#2d2d2d; --bn-colour-muted:#9ca3af; --bn-colour-accent:#0a84ff;
            --bn-colour-text:#e5e7eb; --bn-colour-bg:#111111; --bn-colour-badge-bg:#252525; --bn-colour-badge-text:#d1d5db;
            --bn-sentiment-satisfaction:#4ade80; --bn-sentiment-satisfaction-bg:#0f2918;
            --bn-selection-bg:#1a2838; --bn-colour-starred:#ccc; --bn-colour-icon-idle:#595959; --bn-colour-border-hover:#3a3a3a;
            --bn-cap-face:#2c2c2e; --bn-cap-face-lo:#232325; --bn-cap-highlight:rgba(255,255,255,.06); --bn-cap-edge:#000;
          }
          html[data-palette="edo"]{
            --bn-colour-quote-bg:#f0e9d8; --bn-colour-border:#d4c9a8; --bn-colour-muted:#4a698a; --bn-colour-accent:#0f5c9e;
            --bn-colour-text:#1b2230; --bn-colour-bg:#fdfbf7; --bn-colour-badge-bg:#e8dfc9; --bn-colour-badge-text:#2d3654;
            --bn-selection-bg:#e0e8f0; --bn-colour-starred:#9e8b6e; --bn-colour-icon-idle:#b8ad91; --bn-colour-border-hover:#c4b896;
            --bn-focus-shadow:0 3px 12px rgba(30,20,10,0.12), 0 0 0 1px rgba(30,20,10,0.06);
            --bn-cap-face:#fdfbf7; --bn-cap-face-lo:#f3ecdb; --bn-cap-highlight:rgba(255,255,255,.85); --bn-cap-edge:#d4c9a8;
          }
          html[data-palette="edo"][data-appearance="dark"]{
            --bn-colour-quote-bg:#211e18; --bn-colour-border:#2d2820; --bn-colour-muted:#7ba8a0; --bn-colour-accent:#4d9fe0;
            --bn-colour-text:#e8e3d6; --bn-colour-bg:#1a1816; --bn-colour-badge-bg:#2d2820; --bn-colour-badge-text:#c4b898;
            --bn-selection-bg:#1e2830; --bn-colour-starred:#b8a880; --bn-colour-icon-idle:#4a4030; --bn-colour-border-hover:#3a3428;
            --bn-cap-face:#211e18; --bn-cap-face-lo:#1a1816; --bn-cap-highlight:rgba(255,255,255,.05); --bn-cap-edge:#000;
          }
          *{ box-sizing:border-box; }
          html,body{ margin:0; height:100%; overflow:hidden; background:transparent; }
          body{ display:flex; align-items:center; padding:9px 14px; font-family:var(--bn-font-body); color:var(--bn-colour-text); }
          #stage{ position:relative; width:100%; transform-origin:50% 50%; }
          .sh-toolbar{ display:flex; justify-content:flex-end; align-items:center; min-height:18px; margin-bottom:3px; }
          .bn-hidden-toggle{ background:none; border:none; font-size:var(--bn-text-label); color:var(--bn-colour-accent); font-family:var(--bn-font-body); padding:2px 4px; display:inline-block; }
          .bn-hidden-chevron{ font-size:.7em; margin-left:.15em; }
          @keyframes hidden-bump{ 0%{transform:scale(1)} 38%{transform:scale(1.18); filter:brightness(1.35)} 100%{transform:scale(1)} }
          .bn-hidden-toggle.bump{ animation:hidden-bump .5s ease; }
          .sh-stage{ display:flex; flex-direction:column; gap:7px; }
          blockquote.quote-card{ position:relative; font-family:var(--bn-font-body); color:var(--bn-colour-text); background:var(--bn-colour-quote-bg); border-left:1px solid var(--bn-colour-border); margin:0; padding:0.55rem 0.85rem; border-radius:0 var(--bn-radius-md) var(--bn-radius-md) 0; width:100%; }
          blockquote .quote-row{ display:flex; gap:0.5rem; align-items:baseline; }
          blockquote .timecode{ color:var(--bn-colour-accent); font-family:var(--bn-font-mono); font-size:var(--bn-text-label); flex-shrink:0; }
          .timecode-bracket{ color:var(--bn-colour-muted); }
          blockquote .quote-body{ flex:1; min-width:0; font-size:var(--bn-text-body); line-height:var(--bn-text-body-lh); }
          blockquote .speaker{ color:var(--bn-colour-muted); font-size:var(--bn-text-label); white-space:nowrap; }
          .speaker .badge{ margin-left:4px; }
          .smart-quote{ color:var(--bn-colour-muted); }
          .quote-card .badges{ display:flex; gap:var(--bn-space-sm); margin-top:0.45rem; flex-wrap:wrap; align-items:center; }
          .badge{ display:inline-block; font-family:var(--bn-font-mono); font-size:var(--bn-text-badge); padding:var(--bn-space-xs) 0.45rem; border-radius:var(--bn-radius-sm); background:var(--bn-colour-badge-bg); color:var(--bn-colour-badge-text); }
          .badge-satisfaction{ background:var(--bn-sentiment-satisfaction-bg); color:var(--bn-sentiment-satisfaction); }
          .badge-add{ border:1px dashed var(--bn-colour-border); background:transparent; color:var(--bn-colour-muted); }
          .star-btn,.hide-btn{ position:absolute; top:.5rem; background:none; border:none; font-size:var(--bn-text-label); color:var(--bn-colour-icon-idle); padding:2px; line-height:1; display:inline-block; }
          .star-btn{ right:.55rem; }
          .hide-btn{ right:1.9rem; opacity:0; }
          blockquote.quote-card.bn-focused .hide-btn{ opacity:1; }
          .hide-btn svg{ display:block; }
          blockquote.quote-card.starred{ font-weight:var(--bn-weight-starred); border-left-color:var(--bn-colour-starred); }
          blockquote.quote-card.starred .star-btn{ color:var(--bn-colour-starred); }
          @keyframes star-pop{ 0%{transform:scale(1)} 40%{transform:scale(1.55)} 100%{transform:scale(1)} }
          .star-btn.pop{ animation:star-pop .42s cubic-bezier(.34,1.56,.64,1); }
          blockquote.quote-card.bn-hiding{ max-height:0 !important; opacity:0; overflow:hidden; margin:0 !important; padding-top:0 !important; padding-bottom:0 !important; border-width:0 !important; transition:all 300ms ease; }
          blockquote.quote-card.bn-hidden{ display:none !important; }
          blockquote.quote-card.bn-focused{ background:var(--bn-colour-bg); box-shadow:var(--bn-focus-shadow); z-index:2; }
          blockquote.quote-card.bn-selected{ background:var(--bn-selection-bg); border-left-color:var(--bn-selection-border); }
          .cap{ position:absolute; z-index:8; display:inline-flex; align-items:center; justify-content:center; min-width:1.7em; height:1.7em; padding:0 .42em; font-family:var(--bn-font-mono); font-size:var(--bn-text-label); font-weight:500; line-height:1; color:var(--bn-colour-text); border-radius:5px; pointer-events:none; }
          .cap--raised{ background:linear-gradient(var(--bn-cap-face),var(--bn-cap-face-lo)); border:1px solid var(--bn-colour-border-hover); box-shadow:0 1.5px 0 0 var(--bn-cap-edge), inset 0 1px 0 0 var(--bn-cap-highlight); }
          @keyframes cap-enter{ from{opacity:0; transform:translateY(7px) scale(.9)} to{opacity:1; transform:translateY(0) scale(1)} }
          .cap-enter{ animation:cap-enter .2s ease-out; }
          @keyframes cap-leave{ to{opacity:0; transform:translateY(-5px) scale(.92)} }
          .cap-leave{ animation:cap-leave .22s ease forwards; }
          .cap.cap-press{ transform:translateY(1.5px); box-shadow:inset 0 1px 2px rgba(0,0,0,.2), 0 0 0 3px var(--bn-selection-border); filter:brightness(.97); }
          .ptr{ position:absolute; left:0; top:0; z-index:9; pointer-events:none; filter:drop-shadow(0 1px 1.5px rgba(0,0,0,.35)); }
          .ptr-ico{ display:block; transform-origin:4px 3px; }
          @keyframes ptr-click{ 0%{transform:scale(1)} 45%{transform:scale(.8)} 100%{transform:scale(1)} }
          .ptr.ptr-click .ptr-ico{ animation:ptr-click .24s ease; }
          @media (prefers-reduced-motion:reduce){ *{ animation:none !important; transition:none !important; } }
        </style></head>
        <body><div id="stage"></div>
        \(stringsBlock(strings))
        \(curtain(kind))
        <script>
          var host=document.getElementById("stage");
          var REDUCED=document.documentElement.getAttribute("data-reduce")==="1"||matchMedia("(prefers-reduced-motion:reduce)").matches;
          var PACE=\(WelcomeTempo.jsStretch(for: kind));
          function sleep(ms){ return new Promise(function(r){ setTimeout(r, Math.round(ms*PACE)); }); }
          function nap(ms){ return sleep(ms); }   // PACE lives in sleep now; nap kept as the beat verb
          function settle(){ return new Promise(function(r){ requestAnimationFrame(function(){ requestAnimationFrame(r); }); }); }
          var PTR_SVG='<svg width="21" height="21" viewBox="0 0 12 19"><path d="M1.2 1.2 L1.2 14.6 L4.8 11.3 L7.1 16.8 L9.3 15.8 L7.0 10.4 L11.4 10.4 Z" fill="#ffffff" stroke="#111111" stroke-width="1.1" stroke-linejoin="round"/></svg>';
          var HIDE_SVG='<svg viewBox="0 0 16 16" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.35" stroke-linecap="round"><path d="M2 8s2.3-4 6-4 6 4 6 4-2.3 4-6 4-6-4-6-4Z"/><circle cx="8" cy="8" r="1.7"/><line x1="3.2" y1="12.8" x2="12.8" y2="3.2"/></svg>';
          function mkPointer(){ var p=document.createElement("div"); p.className="ptr"; p.innerHTML='<span class="ptr-ico">'+PTR_SVG+'</span>'; host.appendChild(p); return p; }
          // Shrink to fit the slot: two quotes that wrap to two lines each outgrow it,
          // and the centred body clipped the toolbar and card B. Measured on the full
          // scene (both cards shown), never above natural size, and frozen while card
          // B collapses so the picture does not zoom mid-play. relXY divides the scale
          // back out because the pointer and caps are positioned in unscaled px.
          var FIT=1;
          function fit(){
            host.style.transform="none";
            var s=Math.min(1,(window.innerHeight-6)/host.offsetHeight);
            FIT=(isFinite(s)&&s>0)?s:1; host.style.transform="scale("+FIT+")";
          }
          window.addEventListener("resize",function(){ if(!host.querySelector(".bn-hiding,.bn-hidden")) fit(); });
          function relXY(el, dx, dy){ var hr=host.getBoundingClientRect(), r=el.getBoundingClientRect(); return [(r.left-hr.left)/FIT+(dx||0), (r.top-hr.top)/FIT+(dy||0)]; }
          function setPtr(p,x,y){ p.style.transition="none"; p.style.transform="translate("+x+"px,"+y+"px)"; p._x=x; p._y=y; }
          function bez(a,c,b,t){ var u=1-t; return u*u*a+2*u*t*c+t*t*b; }
          function glideCurve(p, el, dx, dy){
            var e=relXY(el,dx,dy), ex=e[0], ey=e[1];
            var sx=(p._x!=null?p._x:ex), sy=(p._y!=null?p._y:ey);
            var vx=ex-sx, vy=ey-sy, dist=Math.hypot(vx,vy)||1, bow=Math.min(48,dist*0.22);
            var cx=(sx+ex)/2+(-vy/dist)*bow, cy=(sy+ey)/2+(vx/dist)*bow, N=18, frames=[];
            for(var i=0;i<=N;i++){ var t=i/N; frames.push({transform:"translate("+bez(sx,cx,ex,t)+"px,"+bez(sy,cy,ey,t)+"px)"}); }
            p.style.transition="none"; p.animate(frames,{duration:Math.round(640*PACE), easing:"ease-in-out", fill:"forwards"});
            p._x=ex; p._y=ey; return nap(640);
          }
          async function clickPulse(p){ p.classList.remove("ptr-click"); void p.offsetWidth; p.classList.add("ptr-click"); await nap(260); }
          function fadePtr(p){ p.style.transition="opacity .35s ease"; p.style.opacity="0"; }
          function mkCap(x,y,letter){ var c=document.createElement("span"); c.className="cap cap--raised cap-enter"; c.textContent=letter; c.style.left=x+"px"; c.style.top=y+"px"; host.appendChild(c); return c; }
          async function pressCap(c){ await nap(140); c.classList.add("cap-press"); await nap(150); c.classList.remove("cap-press"); await nap(150); }
          async function leaveCap(c){ c.classList.remove("cap-enter"); void c.offsetWidth; c.classList.add("cap-leave"); await nap(240); c.remove(); }
          var SHQ=[
            { time:"11:30", speaker:"p1", role:S["role"], sentiment:S["sentiment"], q:S["q1"] },
            { time:"04:52", speaker:"p2", role:S["role"], sentiment:S["sentiment"], q:S["q2"] }
          ];
          function fullCard(d){
            return '<blockquote class="quote-card sh-card"><button class="hide-btn" tabindex="-1">'+HIDE_SVG+'</button><button class="star-btn" tabindex="-1">★</button><div class="quote-row">'
              +'<span class="timecode"><span class="timecode-bracket">[</span>'+d.time+'<span class="timecode-bracket">]</span></span>'
              +'<div class="quote-body"><span class="smart-quote">“</span>'+d.q+'<span class="smart-quote">”</span> '
              +'<span class="speaker"><span class="badge">'+d.speaker+'</span><span class="badge">'+d.role+'</span></span>'
              +'<div class="badges"><span class="badge badge-ai badge-satisfaction">'+d.sentiment+'</span><span class="badge badge-add">+</span></div>'
              +'</div></div></blockquote>';
          }
          // OURS: the hidden-quotes toggle the Quotes lens ships. `Counter.tsx`
          // reads `quotes.hiddenCount`, so the picture lifts the same key rather
          // than drawing its own English — and it needs both counts, because the
          // animation ticks 2 → 3 and fourteen of the twenty-one languages
          // inflect on the number.
          function shToolbar(n){ return '<div class="sh-toolbar"><button class="bn-hidden-toggle" tabindex="-1">'+S["hidden"+n]+' <span class="bn-hidden-chevron">⌄</span></button></div>'; }
          // Built up front, same reason as Tag: two real quote cards are a scene to
          // read, and the establishing beat only works if the scene is on screen.
          function buildStarHide(){
            host.innerHTML=shToolbar(2)+'<div class="sh-stage">'+fullCard(SHQ[0])+fullCard(SHQ[1])+'</div>';
            fit();
          }
          function paintStill(){
            buildStarHide();
            var cards=host.querySelectorAll(".quote-card"), A=cards[0], B=cards[1], toggle=host.querySelector(".bn-hidden-toggle");
            A.classList.add("starred"); B.classList.add("bn-hidden"); toggle.firstChild.textContent=S["hidden3"]+" ";
          }
          async function runStarHide(){
            buildStarHide();
            var cards=host.querySelectorAll(".quote-card"), A=cards[0], B=cards[1], toggle=host.querySelector(".bn-hidden-toggle");
            await settle();
            var p=mkPointer(); setPtr(p, host.clientWidth-24, host.clientHeight-14);
            await nap(340);
            // s : star card A (arc onto the rule → focus+select, key under pointer)
            await glideCurve(p, A, 12, A.offsetHeight*0.5);
            await clickPulse(p); A.classList.add("bn-focused","bn-selected");
            await nap(320);
            var capS=mkCap(p._x-2, p._y+14, "s");
            await pressCap(capS);
            A.classList.remove("bn-focused","bn-selected"); A.classList.add("starred"); A.querySelector(".star-btn").classList.add("pop");
            await leaveCap(capS);
            await nap(1100);
            // h : hide card B, the hidden count ticks up
            await glideCurve(p, B, 12, B.offsetHeight*0.5);
            await clickPulse(p); B.classList.add("bn-focused","bn-selected");
            await nap(320);
            var capH=mkCap(p._x-2, p._y+14, "h");
            await pressCap(capH);
            B.classList.add("bn-hiding"); toggle.firstChild.textContent=S["hidden3"]+" "; toggle.classList.add("bump");
            await nap(300); B.classList.add("bn-hidden");
            toggle.classList.remove("bump");
            await leaveCap(capH);
            fadePtr(p);
          }
          BN.register({ still: paintStill, open: buildStarHide, play: runStarHide });
        </script>
        </body></html>
        """
    }

    /// Connect an AI agent (study-tools #5) — a faked-up Claude Code session. The
    /// question types in at the terminal prompt, a thinking shimmer runs, the agent
    /// calls the REAL MCP tool (`search_quotes` — the name /mcp/ actually exposes),
    /// the result line lands, and a cited answer streams back. Plays once per turn.
    /// Terminal panel is drawn (no window chrome, no screenshot), theme + palette
    /// aware like the other webview illustrations.
    static func agentChat(dark: Bool, palette: String, reduce: Bool,
                          strings: [String: String]) -> String {
        let kind = WelcomeIllustration.agentChat
        return """
        <!doctype html><html data-appearance="\(dark ? "dark" : "light")" data-palette="\(palette)" data-reduce="\(reduce ? "1" : "0")">
        <head><meta charset="utf-8"><style>
          /* Claude Code's own scheme, following the welcome screen's appearance:
             light = ink on terminal white, dark = warm near-black (#262624) with warm
             white text; coral spinner + green tool dot in both. Only the citation uses
             the BN accent — it points back into the report. */
          :root{
            --term-bg:#ffffff; --term-border:#e0ddd4; --term-ink:#1a1a1a; --term-muted:#767676;
            --term-accent:#007aff; --term-tool:#2c7a39; --term-spin:#c96442;
            --bn-font-mono:ui-monospace,Menlo,monospace;
          }
          html[data-appearance="dark"]{
            --term-bg:#262624; --term-border:#3e3e38; --term-ink:#e8e6e3; --term-muted:#98978f;
            --term-accent:#0a84ff; --term-tool:#4eba65; --term-spin:#d97757;
          }
          html[data-palette="edo"]{
            --term-bg:#fdfbf7; --term-border:#d4c9a8; --term-ink:#1b2230; --term-muted:#4a698a;
            --term-accent:#0f5c9e;
          }
          html[data-palette="edo"][data-appearance="dark"]{
            --term-bg:#1a1816; --term-border:#2d2820; --term-ink:#e8e3d6; --term-muted:#7ba8a0;
            --term-accent:#4d9fe0;
          }
          *{ box-sizing:border-box; }
          html,body{ margin:0; height:100%; overflow:hidden; background:transparent; }
          body{ display:flex; align-items:center; }
          /* Full width of the cell, normal flow, left origin (design-welcome-screen §2 —
             no centring, no scale): rows wrap to the width they're given; if the slot
             runs short the panel clips its own bottom (the reserved answer air first). */
          .term{ width:100%; max-height:100%; overflow:hidden;
                 border:1px solid var(--term-border); border-radius:8px; background:var(--term-bg);
                 padding:12px 14px; font-family:var(--bn-font-mono); font-size:12.5px; line-height:1.55;
                 color:var(--term-ink); }
          .row{ white-space:pre-wrap; margin:0 0 4px; min-height:1.55em; }
          .row:last-child{ margin-bottom:0; }
          .ln{ opacity:0; transition:opacity .3s ease; }
          .ln.on{ opacity:1; }
          .pg{ color:var(--term-muted); }
          .done{ color:var(--term-muted); }   /* committed input dims, Claude Code transcript style */
          .spin{ color:var(--term-spin); }
          .tooldot{ color:var(--term-tool); }
          .ansdot{ color:var(--term-ink); }
          .toolname{ color:var(--term-ink); }
          .toolargs{ color:var(--term-muted); }
          .res{ color:var(--term-muted); }
          .ans{ min-height:4.65em; }   /* reserve 3 lines so the streamed answer never grows the panel */
          .cite{ color:var(--term-accent); opacity:0; transition:opacity .35s ease; }
          .cite.on{ opacity:1; }
          .tcaret{ display:inline-block; width:7px; height:1.15em; background:var(--term-ink);
                   margin-left:1px; vertical-align:text-bottom; }
          .tcaret.blink{ animation:tcaret-blink 1s step-end infinite; }
          @keyframes tcaret-blink{ 50%{opacity:0} }
          @media (prefers-reduced-motion:reduce){ *{ animation:none !important; transition:none !important; } }
        </style></head>
        <body>
        \(stringsBlock(strings))
        \(curtain(kind))
          <div class="term" id="term">
            <div class="row" id="qrow"><span class="pg">&gt; </span><span id="q"></span><span class="tcaret blink" id="qc"></span></div>
            <div class="row ln" id="tool"></div>
            <div class="row ln res" id="res">  ⎿  Found 6 quotes</div>
            <div class="row ln ans" id="ans"><span class="ansdot">⏺ </span><span id="anstext"></span><span class="cite" id="cite"> [11:30 · p2]</span></div>
          </div>
        <script>
          var REDUCED=document.documentElement.getAttribute("data-reduce")==="1"||matchMedia("(prefers-reduced-motion:reduce)").matches;
          var PACE=\(WelcomeTempo.jsStretch(for: kind));
          function sleep(ms){ return new Promise(function(r){ setTimeout(r, Math.round(ms*PACE)); }); }
          function nap(ms){ return sleep(ms); }   // PACE lives in sleep now; nap kept as the beat verb
          function settle(){ return new Promise(function(r){ requestAnimationFrame(function(){ requestAnimationFrame(r); }); }); }
          function q(id){ return document.getElementById(id); }
          // Pristine markup, captured before anything touches it: `fillStill` removes the
          // caret, so neither frame can be repainted without a restore to go back to.
          var TERM0=q("term").innerHTML;
          function reset(){ q("term").innerHTML=TERM0; }
          var QUESTION=S["question"];
          var TOOLCALL='<span class="tooldot">⏺ </span><span class="toolname">bristlenose · search_quotes</span><span class="toolargs"> (MCP)(query: "'+S["queryArg"]+'")</span>';
          // Claude answers in the language it was ASKED in, so an Italian
          // question gets an Italian answer — this line is the model's prose,
          // not Claude Code's chrome. `Thinking…` and `⎿ Found 6 quotes` stay
          // English because those ARE the chrome: search_quotes returns
          // dict[str, Any], so that result line is Claude Code rendering a
          // structure, not a sentence of ours.
          var ANSWER=S["answer"];
          function fillStill(){
            reset();
            q("q").textContent=QUESTION; q("qc").remove(); q("qrow").classList.add("done");
            q("tool").innerHTML=TOOLCALL; q("tool").classList.add("on");
            q("res").classList.add("on");
            q("anstext").textContent=ANSWER;
            q("ans").classList.add("on"); q("cite").classList.add("on");
          }
          async function typeQuestion(){
            var el=q("q");
            for(var i=0;i<QUESTION.length;i++){ el.textContent+=QUESTION[i]; await sleep(34); }
            await nap(280);
            q("qc").remove(); q("qrow").classList.add("done");   // enter — the input commits and dims
          }
          async function think(){
            var t=q("tool"), glyphs=["✻","✽","✳","✻"];
            t.innerHTML='<span class="spin" id="sg">✻</span><span class="toolargs"> Thinking…</span>';
            t.classList.add("on");
            for(var i=0;i<glyphs.length;i++){ q("sg").textContent=glyphs[i]; await nap(230); }
          }
          async function streamAnswer(){
            q("ans").classList.add("on");
            var el=q("anstext"), words=ANSWER.split(" ");
            for(var i=0;i<words.length;i++){ el.textContent+=(i?" ":"")+words[i]; await sleep(78); }
            await nap(240);
            q("cite").classList.add("on");
          }
          async function runAgentChat(){
            reset();
            await settle();
            await typeQuestion();
            await think();
            q("tool").innerHTML=TOOLCALL;      // the shimmer resolves into the real tool call
            await nap(550);
            q("res").classList.add("on");
            await nap(650);
            await streamAnswer();
          }
          // The opening frame is the empty prompt with its caret blinking — which is
          // exactly the right thing to rest on before the question types itself.
          BN.register({ still: fillStill, open: reset, play: runAgentChat });
        </script>
        </body></html>
        """
    }

    static func miro(dark: Bool, reduce: Bool, strings: [String: String]) -> String {
        let kind = WelcomeIllustration.miro
        return """
        <!doctype html><html data-appearance="\(dark ? "dark" : "light")" data-reduce="\(reduce ? "1" : "0")">
        <head><meta charset="utf-8"><style>
          /* Just the stickies — no Miro chrome, no dotted board grid (too distracting;
             the famous colours carry the recognition). Colours sampled from a real
             board capture: the pink and the two yellows. Miro's own face isn't freely
             licensable, so Inter (the report face) leads the stack; the line wrapping
             is hand-set with <br> so the ragged edges stay EXACTLY the board's at any
             font fallback — that sameness is what tricks the eye. Sticky ink stays
             dark in both appearances (paper is paper); only the shadow deepens. */
          html,body{ margin:0; height:100%; overflow:hidden; background:transparent; }
          body{ position:relative; }
          .board{ position:absolute; left:0; top:50%; transform:translateY(-50%); transform-origin:left center;
                  display:flex; align-items:center; gap:6px; }
          .sticky{ display:flex; flex-direction:column; align-items:center; justify-content:center;
                   font-family:"Inter","Open Sans","Helvetica Neue",Arial,sans-serif; color:#1f1f1f;
                   text-align:center; box-shadow:0 3px 7px rgba(0,0,0,.16);
                   opacity:0; transform:translateY(8px) scale(.9);
                   transition:opacity .32s ease, transform .38s cubic-bezier(.2,.85,.3,1.15); }
          html[data-appearance="dark"] .sticky{ box-shadow:0 4px 9px rgba(0,0,0,.4); }
          .sticky.on{ opacity:1; transform:translateY(0) scale(1); }
          .pink{ background:#f3cbe6; width:150px; height:140px; }
          .y1{ background:#fbf5a5; width:142px; height:140px; font-size:12px; line-height:1.32; }
          .y2{ background:#f8efa0; width:138px; height:120px; font-size:12px; line-height:1.32; }
          .pink .t1{ font-size:17px; font-weight:700; }
          .pink .t2{ font-size:14px; margin-top:2px; }
          .qt{ padding:0 8px; }
          .attr{ font-style:italic; margin-top:3px; }
          @media (prefers-reduced-motion:reduce){ *{ transition:none !important; } }
        </style></head>
        <body>
          <div class="board" id="board">
            <div class="sticky pink"><div class="t1" id="mSection"></div><div class="t2" id="mCount"></div></div>
            <div class="sticky y1"><div class="qt" id="mQ1"></div><span class="attr">— P1 · 8:27</span></div>
            <div class="sticky y2"><div class="qt" id="mQ2"></div><span class="attr">— P1 · 9:10</span></div>
          </div>
        \(stringsBlock(strings))
        \(curtain(kind))
        <script>
          var R=document.documentElement.getAttribute("data-reduce")==="1"||matchMedia("(prefers-reduced-motion:reduce)").matches;
          var PACE=\(WelcomeTempo.jsStretch(for: kind));
          var STK=[].slice.call(document.querySelectorAll(".sticky"));
          document.getElementById("mCount").textContent=S["quoteCount"];
          document.getElementById("mSection").textContent=S["section"];
          document.getElementById("mQ1").textContent=S["q1"];
          document.getElementById("mQ2").textContent=S["q2"];
          function fit(){
            var b=document.getElementById("board");
            // Never above natural size: a wide stacked cell scaled the stickies past
            // the cell's own body text (owner QA, 3 Oct 2026). Shrinks to fit still.
            var s=Math.min(1,(window.innerWidth-2)/b.offsetWidth,(window.innerHeight-4)/b.offsetHeight);
            if(isFinite(s)&&s>0) b.style.transform="translateY(-50%) scale("+s+")";
          }
          requestAnimationFrame(fit);
          window.addEventListener("resize",fit);
          BN.register({
            still: function(){ STK.forEach(function(el){ el.classList.add("on"); }); fit(); },
            open:  function(){ STK.forEach(function(el){ el.classList.remove("on"); }); },
            play:  async function(){
              for(var i=0;i<STK.length;i++){ STK[i].classList.add("on"); await BN.wait(Math.round(480*PACE)); }
              fit();
            }
          });
        </script>
        </body></html>
        """
    }

    /// Session timeline — the Sessions lens's timeline slice, unfurled, read along,
    /// and a quote opened. Every rule it draws with is the shipped stylesheet
    /// (`WelcomeTimelineCSS.shipped`, generated from bristlenose/theme/ with a drift
    /// test) and every number in its geometry is `SessionTapestry.tsx`'s, except
    /// the four liberties listed in `docs/mockups/welcome-tapestry-cell.html` §D,
    /// each taken to fit a slot that is 105–240 pt tall.
    ///
    /// **Fit.** The picture scales down (never up) to the slot's height, and the
    /// logical width grows by the same factor, so a short slot shows more of the
    /// session rather than a smaller copy of one crop. The timeline is then drawn
    /// zoomed in, about 2.2 slots wide (a liberty: the lens opens fitted), because a
    /// timeline that fits its frame reads as a static chart. Reading it means
    /// swiping: the pointer parks on the speaker lane and the timeline slides under
    /// it, so each section's flag rises as its section arrives.
    ///
    /// **Holds are absolute.** The read beat's pause on each section is reading
    /// time, so it does not pass through `PACE` (see `WelcomeTempo`'s note on
    /// holds); every motion does.
    static func timeline(dark: Bool, palette: String, reduce: Bool,
                         strings: [String: String]) -> String {
        let kind = WelcomeIllustration.timeline
        return """
        <!doctype html><html data-theme="\(dark ? "dark" : "light")" data-color-theme="\(palette)" data-platform="desktop" data-reduce="\(reduce ? "1" : "0")">
        <head><meta charset="utf-8"><style>
        \(WelcomeTimelineCSS.shipped)
          /* ── the illustration's own frame: everything below is layout, not look ── */
          *{ box-sizing:border-box; }
          html,body{ margin:0; height:100%; overflow:hidden; background:transparent; }
          body{ font-family:var(--bn-font-body); color:var(--bn-colour-text); }
          #stage{ position:absolute; left:0; top:0; transform-origin:0 0; }
          /* A crop of the Sessions grid: the page ground, one row, its slice. */
          .tl-card{ background:var(--bn-colour-bg); border:1px solid var(--bn-colour-border); border-radius:var(--bn-radius-lg); overflow:hidden; }
          .tl-row{ display:flex; align-items:center; gap:var(--bn-space-sm); height:28px; padding:0 12px 0 10px;
                   border-bottom:1px solid var(--bn-colour-border); font-size:var(--bn-text-label); transition:background-color .2s ease; }
          .tl-row.open{ background:var(--bn-colour-quote-bg); border-bottom-color:transparent; }
          .tl-row .tl-num{ font-weight:var(--bn-weight-emphasis); margin-right:4px; }
          .tl-row .tl-dur{ margin-left:auto; font-family:var(--bn-font-mono); font-size:var(--bn-text-caption); color:var(--bn-colour-muted); }
          .tl-row .bn-tapestry-toggle{ margin:0; }
          .tl-slice{ overflow:hidden; height:0; }
          .tl-slice .bn-tapestry{ margin-bottom:0; border-bottom:0; }
          .tl-slice .bn-tapestry-scroll{ overflow:hidden; }
          /* The overlay scroller, drawn: a programmatic scroll does not reliably show macOS's own. */
          .tl-bar{ position:absolute; bottom:3px; height:7px; border-radius:4px; opacity:0; transition:opacity .3s ease;
                   background:light-dark(rgba(0,0,0,.42), rgba(255,255,255,.42)); }
          .tl-bar.on{ opacity:1; transition:opacity .12s ease; }
          .bar-grow{ transform-box:fill-box; transition:transform .3s cubic-bezier(.2,.8,.2,1.15); }
          .bar-up{ transform-origin:50% 100%; } .bar-down{ transform-origin:50% 0%; } .bar-dot{ transform-origin:50% 50%; }
          .bar-hidden{ transform:scaleY(0); } .bar-dot.bar-hidden{ transform:scale(0); }
          .flag-in{ transition:opacity .25s ease, transform .25s ease; } .flag-hidden{ opacity:0; transform:translateY(-4px); }
          .ptr{ position:absolute; left:0; top:0; z-index:30; pointer-events:none; opacity:0; filter:drop-shadow(0 1px 1.5px rgba(0,0,0,.35)); }
          .ptr-ico{ display:block; transform-origin:4px 3px; }
          .ptr.ptr-click .ptr-ico{ animation:ptr-click .24s ease; }
          @keyframes ptr-click{ 50%{ transform:scale(.82); } }
          .bn-tp-popover{ animation:tl-pop .2s ease-out; }
          .bn-tp-popover blockquote{ -webkit-line-clamp:2; line-clamp:2; }
          @keyframes tl-pop{ from{ opacity:0; transform:translateY(-3px); } }
          @media (prefers-reduced-motion:reduce){ *{ animation:none !important; transition:none !important; } }
        </style></head>
        <body><div id="stage"></div>
        \(stringsBlock(strings))
        \(curtain(kind))
        <script>
          var stage=document.getElementById("stage");
          var PACE=\(WelcomeTempo.jsStretch(for: kind));
          function sleep(ms){ return BN.wait(Math.round(ms*PACE)); }   // motion: follows the group tempo
          function hold(ms){ return BN.wait(ms); }                      // reading: absolute
          var NS="http://www.w3.org/2000/svg";
          function el(tag, a, parent){ var e=document.createElementNS(NS, tag); for(var k in a) e.setAttribute(k, a[k]); if(parent) parent.appendChild(e); return e; }
          function div(cls, parent){ var e=document.createElement("div"); e.className=cls; if(parent) parent.appendChild(e); return e; }
          function span(cls, text, parent){ var e=document.createElement("span"); if(cls) e.className=cls; if(text) e.textContent=text; if(parent) parent.appendChild(e); return e; }

          // ── SessionTapestry.tsx geometry; LIBERTY marks the four departures ──
          var GUT=82, RIGHT=14, P={ flagX:3, flagH:18, clipX:4, clipH:16, themeX:4, themeH:18, barW:6 };
          var MT={ y:P.flagH+12, h:P.clipH }, PT={ y:P.flagH+12+P.clipH+3, h:P.clipH+2 };
          var SE={ mid:PT.y+PT.h+34, amp:30 };   // LIBERTY: 34 of air (the lens: 41)
          var TG={ y:SE.mid+34 };                // LIBERTY: 34 (the lens: 40), and one row, not three
          var H=TG.y+P.themeH+16, ROW=28;
          var POS={ satisfaction:1, delight:1, confidence:1 };

          // ── a 40-minute interview; every word comes from S ──
          var DUR=2400;
          var SECTIONS=[ [0,"sec0"], [420,"sec1"], [1080,"sec2"], [1800,"sec3"] ];
          // [t0, sentiment, intensity, theme key or ""]; the last opens.
          var QUOTES=[
            [95,"confusion",2,"themeA"], [180,"doubt",1.5,"themeA"], [262,"confusion",2.6,"themeA"], [340,"frustration",2,"themeA"],
            [470,"satisfaction",1.5,""], [610,"confidence",2,"themeB"], [722,"surprise",2,""], [860,"delight",2.2,"themeB"], [990,"satisfaction",1.4,"themeB"],
            [1150,"frustration",2.8,""], [1290,"confusion",2,""], [1420,"doubt",1.2,""], [1600,"satisfaction",2,""], [1720,"frustration",1.6,""],
            [1905,"confidence",1.8,"themeB"], [2050,"delight",2.9,"themeB"], [2250,"satisfaction",1.5,""]
          ];
          var PICK=15, PICK_T1=2059;
          // Turns: a short moderator question, a longer answer, from a fixed seed.
          var TURNS=(function(){
            var s=7, out=[], t=0, team=true;
            function rnd(){ s=(s*16807)%2147483647; return (s-1)/2147483646; }
            function scene(at, isTeam){
              if(at<300||at>=2280) return isTeam?"#9ea9b5":"#c19f82";   // gallery view: faces
              if(at<1080||at>=1800) return "#a7c4e3";                    // shared prototype
              return "#bcd2ec";                                          // its checkout page
            }
            while(t<DUR){
              var len=team? 8+rnd()*22 : 24+rnd()*95;
              var t1=Math.min(DUR, t+len);
              out.push([t, t1, team, scene(t, team)]);
              t=t1+1+rnd()*2; team=!team;
            }
            return out;
          })();

          // ── fonts, measured as the lens measures them ──
          var cv=document.createElement("canvas").getContext("2d");
          function cssv(n){ return getComputedStyle(document.documentElement).getPropertyValue(n).trim(); }
          function pxOf(step){ var r=cssv("--bn-text-"+step); return r.slice(-3)==="rem"? parseFloat(r)*16 : parseFloat(r); }
          function measure(t, font){ cv.font=font; return cv.measureText(t).width; }
          function fitText(t, avail, font){ if(avail<10) return ""; if(measure(t,font)<=avail) return t; while(t.length>1 && measure(t+"…",font)>avail) t=t.slice(0,-1); return t.length>1? t+"…" : ""; }
          // SessionTapestry.tsx's label ink: whichever of white and near-black has the higher
          // WCAG contrast on the scene colour.
          function lum(hex){ var n=parseInt(hex.slice(1),16); function l(c){ var v=c/255; return v<=0.03928? v/12.92 : Math.pow((v+0.055)/1.055,2.4); }
            return 0.2126*l((n>>16)&255)+0.7152*l((n>>8)&255)+0.0722*l(n&255); }
          function inkOn(hex){ var L=lum(hex); return 1.05/(L+0.05) >= (L+0.05)/(lum("#1a1a1a")+0.05)? "#fff" : "#1a1a1a"; }
          function tc(sec){ var m=Math.floor(sec/60), x=Math.round(sec%60); return (m<10?"0":"")+m+":"+(x<10?"0":"")+x; }

          var PTR='<svg width="21" height="21" viewBox="0 0 12 19"><path d="M1.2 1.2 L1.2 14.6 L4.8 11.3 L7.1 16.8 L9.3 15.8 L7.0 10.4 L11.4 10.4 Z" fill="#ffffff" stroke="#111111" stroke-width="1.1" stroke-linejoin="round"/></svg>';
          var CHEV='<svg width="9" height="9" viewBox="0 0 10 10" aria-hidden="true"><path d="M3 1.5 L7 5 L3 8.5"/></svg>';

          var V, sPerPx, W, scale=1, scrollX=0, RUN=0;
          var row, slice, scrollEl, svg, bar, ptr, pop, playhead, wipe, flags, bars, spans, ticks, tickStep;
          function x(sec){ return GUT+sec/sPerPx; }
          // Where the svg's origin sits in stage px. offsetTop, not getBoundingClientRect:
          // the stage is scaled, and offsets are the unscaled layout the pointer lives in.
          function origin(){
            var e=scrollEl, ox=0, oy=0;
            while(e && e!==stage){ ox+=e.offsetLeft; oy+=e.offsetTop; e=e.offsetParent; }
            var cs=getComputedStyle(scrollEl);
            return [ox+parseFloat(cs.paddingLeft)-scrollX, oy+parseFloat(cs.paddingTop)];
          }

          function build(width){
            V=width; stage.style.width=V+"px"; stage.innerHTML=""; pop=null;
            // LIBERTY: zoomed in, as a researcher would to read one stretch. The timeline is
            // ~2.2 slots wide, so it cannot sit still as a chart: reading it means swiping
            // sideways. Held at or under 2.5 s/px, the lens's threshold for drawing clips
            // (with their speaker) rather than slivers; 0.25 is the lens's deepest zoom.
            sPerPx=Math.max(0.25, Math.min(2.5, DUR/(Math.max(1, V-GUT-RIGHT)*2.2)));
            W=Math.ceil(x(DUR)+RIGHT);
            var body=cssv("--bn-font-body"), emph=cssv("--bn-weight-emphasis"), norm=cssv("--bn-weight-normal");
            var F={ flag:emph+" "+pxOf("label")+"px "+body, tag:norm+" "+pxOf("label")+"px "+body, lane:emph+" "+pxOf("caption")+"px "+body,
                    clip:emph+" "+pxOf("badge")+"px "+body };
            var card=div("tl-card", stage);
            row=div("tl-row", card);
            var tg=document.createElement("span"); tg.className="bn-tapestry-toggle"; tg.setAttribute("aria-expanded","false"); tg.innerHTML=CHEV; row.appendChild(tg);
            span("tl-num","1",row); span("badge","p1",row); span("badge","m1",row); span("tl-dur",tc(DUR),row);
            slice=div("tl-slice", card);
            var tap=div("bn-tapestry", slice), wrap=div("bn-tp-wrap", tap);
            scrollEl=div("bn-tapestry-scroll", wrap);
            bar=div("tl-bar", wrap);
            svg=el("svg", { "class":"bn-tapestry-svg", width:W, height:H, viewBox:"0 0 "+W+" "+H });
            scrollEl.appendChild(svg);
            var defs=el("defs", {}, svg);
            var fl=el("filter", { id:"tl-lift", x:"-10%", y:"-30%", width:"120%", height:"170%" }, defs);
            el("feDropShadow", { dx:0, dy:0.6, stdDeviation:0.9, "flood-color":"#000", "flood-opacity":0.16 }, fl);
            var gr=el("linearGradient", { id:"tl-fade", x1:0, x2:1, y1:0, y2:0 }, defs);
            el("stop", { offset:"0.8", style:"stop-color:var(--bn-colour-badge-bg);stop-opacity:1" }, gr);
            el("stop", { offset:"1", style:"stop-color:var(--bn-colour-badge-bg);stop-opacity:0" }, gr);
            wipe=el("rect", { x:0, y:0, width:W, height:H }, el("clipPath", { id:"tl-wipe" }, defs));

            var c=pxOf("caption")*0.35;
            [[S["laneSections"], 2.5+P.flagH/2], [S["laneModerator"], MT.y+MT.h/2], [S["laneParticipant"], PT.y+PT.h/2],
             [S["laneSentiment"], SE.mid], [S["laneThemes"], TG.y+P.themeH/2]].forEach(function(l){
              var t=el("text", { "class":"bn-tp-lane", x:12, y:l[1]+c }, svg); t.textContent=fitText(l[0], GUT-18, F.lane)||l[0].slice(0,1);
            });
            el("rect", { "class":"bn-tp-track", x:GUT, y:MT.y-1, width:x(DUR)-GUT, height:PT.y+PT.h-MT.y+2, rx:4 }, svg);
            var clips=el("g", { "clip-path":"url(#tl-wipe)" }, svg), sliver=sPerPx>2.5;
            TURNS.forEach(function(tn){
              var tr=tn[2]?MT:PT, x0=x(tn[0]), w=x(tn[1])-x0, cls="bn-tp-clip "+(tn[2]?"bn-tp-clip-team":"bn-tp-clip-ppt");
              if(sliver) el("rect", { "class":cls, style:"fill:"+tn[3], x:x0, y:tr.y, width:Math.max(0.5,w), height:tr.h }, clips);
              else if(w>=1){
                el("rect", { "class":cls, style:"fill:"+tn[3], x:x0+0.5, y:tr.y, width:Math.max(1,w-1), height:tr.h, rx:Math.min(3,w/2), "data-video":"" }, clips);
                var code=tn[2]?"m1":"p1", lab=fitText(code, w-2*P.clipX, F.clip);
                if(lab){ var lt=el("text", { "class":"bn-tp-clip-label", style:"fill:"+inkOn(tn[3]), x:x0+P.clipX, y:tr.y+tr.h/2+pxOf("badge")*0.35 }, clips); lt.textContent=lab; }
              }
            });
            flags=SECTIONS.map(function(sec, i){
              // Whole pixels, as SessionTapestry.tsx draws them (945e64394): on a fractional x the
              // staff smears across two columns, and the banner starts on the staff's own column.
              var label=S[sec[1]], fx=Math.round(x(sec[0])), next=i+1<SECTIONS.length? x(SECTIONS[i+1][0]) : x(DUR), half=P.flagH/2;
              var g=el("g", { "class":"bn-tp-flag flag-in" }, svg);
              el("line", { x1:fx+0.5, x2:fx+0.5, y1:2, y2:MT.y-2 }, g);
              var path=el("path", {}, g), text=el("text", { x:fx+P.flagX, y:2.5+half+pxOf("label")*0.35 }, g);
              function draw(full){
                var t=full? label : fitText(label, next-fx-20, F.flag), pw=(t? measure(t,F.flag):0)+2*P.flagX+6;
                path.setAttribute("d", "M"+(fx+0.5)+",2.5 h"+pw+" l-5,"+half+" l5,"+half+" h-"+pw+" z"); text.textContent=t;
              }
              draw(false);
              return { g:g, t0:sec[0], raise:function(on){ draw(on); g.classList.toggle("raised", on); if(on){ path.setAttribute("filter","url(#tl-lift)"); svg.appendChild(g); } else path.removeAttribute("filter"); } };
            });
            playhead=el("line", { "class":"bn-tp-playhead", x1:0, x2:0, y1:MT.y-1, y2:SE.mid+SE.amp, style:"display:none" }, svg);
            el("line", { "class":"bn-tp-axis", x1:GUT, x2:x(DUR), y1:SE.mid, y2:SE.mid }, svg);
            bars=QUOTES.map(function(q){
              var cx=x(q[0]), h=(0.35+0.65*(Math.min(3,Math.max(1,q[2]))-1)/2)*SE.amp, up=!!POS[q[1]], m;
              if(q[1]==="surprise") m=el("circle", { "class":"bn-tp-bar bar-grow bar-dot", cx:cx, cy:SE.mid, r:3.2, style:"fill:var(--bn-sentiment-surprise)" }, svg);
              else m=el("rect", { "class":"bn-tp-bar bar-grow "+(up?"bar-up":"bar-down"), style:"fill:var(--bn-sentiment-"+q[1]+")", x:cx-P.barW/2, width:P.barW, rx:1, height:h, y:up? SE.mid-h : SE.mid }, svg);
              return { m:m, cx:cx, h:h, up:up, q:q };
            });
            var by={}, order=[], end=-1e9;
            QUOTES.forEach(function(q){ if(!q[3]) return; if(!by[q[3]]){ by[q[3]]=[q[0],q[0]]; order.push(q[3]); } by[q[3]][1]=Math.max(by[q[3]][1], q[0]); });
            spans=order.map(function(k){
              var x0=x(by[k][0]), x1=Math.max(x(by[k][1]), x0+6), lx=Math.max(x0, end+4), g=el("g", {}, svg);
              var sp=el("rect", { "class":"bn-tp-span", x:x0, y:TG.y+P.themeH/2-2, width:x1-x0, height:4, rx:2 }, g);
              var t=fitText(S[k], W-RIGHT-lx-2*P.themeX, F.tag), tw=t? measure(t,F.tag):0;
              el("rect", { "class":"bn-tp-tag", x:lx, y:TG.y, width:tw+2*P.themeX, height:P.themeH, rx:3, style:"fill:url(#tl-fade)" }, g);
              var tt=el("text", { "class":"bn-tp-tag-text", x:lx+P.themeX, y:TG.y+P.themeH/2+pxOf("label")*0.35 }, g); tt.textContent=t;
              end=Math.max(x1, lx+tw+2*P.themeX);
              return { g:g, sp:sp, w:x1-x0 };
            });
            tickStep=[60,120,300,600,900,1800].filter(function(st){ return st/sPerPx>=64; })[0]||3600;
            ticks=[];
            for(var tk=0; tk<=DUR; tk+=tickStep){ var te=el("text", { "class":"bn-tp-tick", x:x(tk), y:H-2, "text-anchor":tk===0?"start":"middle" }, svg); te.textContent=tc(tk); ticks.push([te,tk]); }
            ptr=div("ptr", stage); ptr.innerHTML='<span class="ptr-ico">'+PTR+'</span>';
            setScroll(0, false);
          }

          // ── state setters ──
          function sliceH(){ return scrollEl.scrollHeight; }
          function setOpen(on, animate){
            var chev=row.firstChild.firstChild;   // a still must not replay the chevron's 0.15 s turn
            chev.style.transition=animate? "" : "none";
            row.classList.toggle("open", on); row.firstChild.setAttribute("aria-expanded", on?"true":"false");
            void chev.getBoundingClientRect(); if(!animate) requestAnimationFrame(function(){ chev.style.transition=""; });
            slice.style.transition=animate? "height "+Math.round(320*PACE)+"ms cubic-bezier(.2,.7,.2,1)" : "none";
            slice.style.height=on? sliceH()+"px" : "0px";
          }
          function setWipe(k){ wipe.setAttribute("width", GUT+(x(DUR)-GUT)*k+1); }
          function setLanes(on){
            setWipe(on?1:0);
            flags.forEach(function(f){ f.g.classList.toggle("flag-hidden", !on); });
            bars.forEach(function(b){ b.m.classList.toggle("bar-hidden", !on); });
            spans.forEach(function(s){ s.g.style.opacity=on?1:0; s.sp.setAttribute("width", s.w); });
          }
          function setScroll(px, showBar){
            scrollX=Math.max(0, Math.min(W-V, px)); scrollEl.scrollLeft=scrollX;
            var room=W>V;
            bar.style.display=room?"":"none";
            if(room){ var bw=Math.max(24, V*V/W); bar.style.width=bw+"px"; bar.style.left=(2+(V-bw-4)*(scrollX/(W-V)))+"px"; bar.classList.toggle("on", !!showBar); }
          }
          function playheadAt(sec){
            if(sec===null){ playhead.style.display="none"; ticks.forEach(function(t){ t[0].classList.remove("near"); }); flags.forEach(function(f){ if(f.g.classList.contains("raised")) f.raise(false); }); return; }
            playhead.style.display=""; playhead.setAttribute("x1", x(sec)); playhead.setAttribute("x2", x(sec));
            var near=Math.round(sec/tickStep)*tickStep; ticks.forEach(function(t){ t[0].classList.toggle("near", t[1]===near); });
            var cur=-1; flags.forEach(function(f, k){ if(f.t0<=sec) cur=k; });
            flags.forEach(function(f, k){ if((k===cur)!==f.g.classList.contains("raised")) f.raise(k===cur); });
          }
          function select(i){ bars.forEach(function(b, k){ b.m.classList.toggle("sel", k===i); b.m.classList.toggle("dim", i>=0 && k!==i); }); }
          function openQuote(i){
            var b=bars[i], q=b.q, width=Math.max(200, Math.min(440, V-16)), bx=b.cx-scrollX;
            var o=origin(), left=Math.max(8, Math.min(bx-48, V-width-8)), top=o[1]+(b.up||q[1]==="surprise"? SE.mid+4 : SE.mid+b.h)+9;
            pop=div("bn-tp-popover", stage);
            pop.style.cssText="left:"+left+"px;top:"+top+"px;width:"+width+"px;--bn-tp-arrow-x:"+Math.max(14, Math.min(width-14, bx-left))+"px";
            var meta=div("bn-tp-meta", pop);
            span("badge badge-"+q[1], S[q[1]], meta); span("bn-tp-tc", tc(q[0])+"–"+tc(PICK_T1), meta);
            var sec=""; SECTIONS.forEach(function(s){ if(s[0]<=q[0]) sec=S[s[1]]; }); span("", sec, meta);
            var bq=document.createElement("blockquote"); bq.textContent=S["quote"]; pop.appendChild(bq);
            return pop;
          }
          function ptrTo(px, py, ms){
            ptr.style.transition=ms? "transform "+Math.round(ms*PACE)+"ms cubic-bezier(.4,0,.2,1), opacity .25s" : "none";
            ptr.style.transform="translate("+px+"px,"+py+"px)"; ptr.style.opacity=1; if(!ms) void ptr.offsetWidth;
          }
          function click(){ ptr.classList.remove("ptr-click"); void ptr.offsetWidth; ptr.classList.add("ptr-click"); }
          function tween(ms, f){ var d=Math.round(ms*PACE); return new Promise(function(r){ var t0=performance.now(); (function step(now){ var k=Math.min(1,(now-t0)/d); f(k); if(k<1) requestAnimationFrame(step); else r(); })(t0); }); }
          function ease(k){ return k<0.5? 2*k*k : 1-Math.pow(-2*k+2,2)/2; }
          function scrollFor(sec){ return x(sec)-V*0.55; }   // keep the moment a little right of centre

          // ── fit: scale to the height, then lay out at the width that scale buys ──
          // The scale always comes from the FINISHED frame (open slice, quote up), so the
          // opening frame and the resting one share it and nothing zooms between them.
          function fit(final){
            function natural(){ var h=stage.offsetHeight; if(pop) h=Math.max(h, pop.offsetTop+pop.offsetHeight+2); return h; }
            var s0=Math.min(1, window.innerHeight/236);
            build(window.innerWidth/s0); paint(true);
            scale=Math.min(1, window.innerHeight/natural());
            if(Math.abs(scale-s0)>0.02){ build(window.innerWidth/scale); paint(true); }
            if(!final) paint(false);
            stage.style.transform="scale("+scale+")";
          }
          function paint(final){
            if(pop){ pop.remove(); pop=null; }
            setOpen(final, false); setLanes(final); select(-1); playheadAt(null);
            ptr.style.opacity=0;
            setScroll(final? scrollFor(QUOTES[PICK][0]) : 0, false);   // the opening frame starts at 00:00
            if(final){ select(PICK); openQuote(PICK); }
          }
          window.addEventListener("resize", function(){ RUN++; fit(true); });

          BN.register({
            still: function(){ RUN++; fit(true); },
            open:  function(){ RUN++; fit(false); ptrTo(V*0.6, ROW+90, 0); ptr.style.opacity=0; },   // parked off the chevron, unseen
            play:  async function(){
              var me=RUN; function gone(){ return me!==RUN; }
              // 1 · Unfurl
              ptrTo(14, 12, 500); await sleep(560); if(gone()) return;
              click(); await sleep(120); if(gone()) return;
              setOpen(true, true); await sleep(260); if(gone()) return;
              await tween(700, function(k){ if(!gone()) setWipe(ease(k)); }); if(gone()) return;
              for(var i=0;i<flags.length;i++){ flags[i].g.classList.remove("flag-hidden"); await sleep(80); if(gone()) return; }
              for(var j=0;j<bars.length;j++){ bars[j].m.classList.remove("bar-hidden"); await sleep(32); if(gone()) return; }
              for(var s=0;s<spans.length;s++){ var sp=spans[s]; sp.g.style.opacity=1; await tween(300, function(k){ sp.sp.setAttribute("width", sp.w*ease(k)); }); if(gone()) return; }
              await hold(400); if(gone()) return;
              // 2 · Read: the pointer parks on the speaker lane and stays put, as a hand on a
              // trackpad does; each two-finger swipe slides the timeline under it, with
              // momentum. The playhead is whatever moment is under the pointer, so each
              // section's flag rises as its section slides in, and holds for 0.8 s.
              var o=origin(), y=o[1]+PT.y+5, px=Math.round(V*0.42);
              function under(){ return (px-origin()[0]-GUT)*sPerPx; }   // the moment beneath the pointer
              ptrTo(px, y, 420); await sleep(460); if(gone()) return;
              playheadAt(under()); await hold(800); if(gone()) return;
              for(var k=1;k<SECTIONS.length;k++){
                var s0=scrollX, s1=Math.max(s0, Math.min(W-V, x(SECTIONS[k][0]+50)-(px-origin()[0]-scrollX)));
                if(s1===s0) continue;
                await tween(720, function(e){                           // a swipe: fast off the finger, easing to rest
                  if(gone()) return;
                  setScroll(s0+(s1-s0)*(1-Math.pow(1-e,3)), true); playheadAt(under());
                });
                if(gone()) return;
                setScroll(scrollX, false);
                await hold(800); if(gone()) return;
              }
              playheadAt(null);
              // 3 · A quote, from a sentiment mark
              var pb=bars[PICK], s2=scrollX, s3=Math.max(0, Math.min(W-V, scrollFor(QUOTES[PICK][0])));
              if(s3!==s2){ await tween(380, function(e){ if(!gone()) setScroll(s2+(s3-s2)*ease(e), true); }); if(gone()) return; setScroll(scrollX, false); }
              var o2=origin(); ptrTo(o2[0]+pb.cx-2, o2[1]+SE.mid-pb.h/2-4, 480); await sleep(540); if(gone()) return;
              click(); await sleep(110); if(gone()) return;
              select(PICK); openQuote(PICK); await sleep(320); if(gone()) return;
              ptrTo(o2[0]+pb.cx+36, o2[1]+SE.mid+46, 380); await sleep(420); if(gone()) return;
              if(pop) pop.style.background="var(--bn-tp-popover-hover)";
            }
          });
        </script>
        </body></html>
        """
    }
}
