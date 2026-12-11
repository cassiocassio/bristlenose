# NSMenu.palette draws its marks off the swatch on macOS 27

_Measured 11 Dec 2026, macOS 27.0 (26A428) on the host, 26.6.2 and 15.7.3 in Tart
guests. Found by the owner in the Finder tags palette (`docs/design-finder-tags.md`)._

**What happens.** On macOS 27 the swatches of `NSMenu.palette(colors:titles:selectionHandler:)`
are about half the size they are on 15 and 26, and the state marks are still placed as
if they were not. The tick (applied), the hover "+" (unticked) and the hover "×"
(ticked) sit up and to the right of the swatch instead of on it. They are white, so in
the light appearance the part outside the swatch disappears into the menu.
`comparison.png`: rows macOS 15, 26, 27; columns at rest, hovering an unticked colour,
hovering a ticked one. All three marks are centred on 15 and 26.

**Measured, in a bare AppKit app with none of our code** (the menu window's view
hierarchy rendered with `cacheDisplay`, hover set with `NSMenu`'s `highlightItem:`):

- The 27 swatch is about 10.5 pt across.
- A custom `onStateImage` is centred on a point about 4.25 pt right of and 4 pt above
  the swatch's centre, whatever its size (tried 6 to 22 pt). So it is a fixed offset,
  not a sizing problem.
- The hover "+" and "×" are AppKit's own; `offStateImage` and `onStateImage` do not
  replace or move them.

**Decision (owner, 11 Dec 2026).** First: keep the stock palette and report it to
Apple. A tick image shifted to cancel the offset was tried and centres the tick, but leaves
"+" and "×" off-centre and would be 4 pt wrong the other way once Apple fixes it. Then,
the same day: Apple is unlikely to fix it soon, so Bristlenose draws its own palette row,
as Finder does (`FinderTagPaletteRow.swift`; `docs/design-finder-tags.md`, "Menus"):
seven swatches measured against Finder's row on macOS 27, hover grow, centred marks on 15,
26 and 27, and VoiceOver built by hand. `our-row.png`: that row on 15, 26 and 27 (rows),
light and dark, at rest, hovering blue (not applied) and hovering red (applied); the 26
dark menus render white because the guest's capture drops the menu material, as in
`comparison.png`. `our-row-caption.png`: the same row with Finder's hover caption
("Add “Blue”", "Remove “Red”") in English, German and Russian, on 15, 26 and 27 (rows in
that order, three languages each), light at rest, light and dark hovering blue and red.
The report to Apple still stands; nothing of ours depends on the fix.

## Feedback draft (owner to file in Feedback Assistant)

- **Area:** AppKit
- **Title:** NSMenu.palette draws its state marks off the swatch on macOS 27
- **Description:** On macOS 27.0 (26A428), a palette menu made with
  `NSMenu.palette(colors:titles:selectionHandler:)` draws smaller swatches than on
  macOS 15 and 26, but places the checkmark (on state), and the "+" and "×" shown on
  hover, as if the swatch were the old size: about 4 pt right of and 4 pt above the
  swatch's centre. The marks are white, so in the light appearance most of each mark
  is drawn on the menu background and cannot be seen. A custom `onStateImage` lands at
  the same offset whatever its size. On macOS 15.7 and 26.6 all three marks are centred
  on the swatch.
- **Steps:** build `main.swift` (`swiftc main.swift -o palette && ./palette`),
  right-click the window, look at the red, yellow and green swatches, then hover the
  blue and the red ones.
- **Expected:** checkmark, "+" and "×" centred on the swatch, as on macOS 15 and 26.
- **Actual:** drawn up and to the right of the swatch, mostly outside it.
- **Attach:** `main.swift`, `comparison.png`.
