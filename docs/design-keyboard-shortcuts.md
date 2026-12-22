---
status: partial
last-trued: 2026-12-22
trued-against: HEAD@main on 2026-12-22
last-trued-sections: [desktop-only table + divergence table + decision 5 post-script + Mac toolbar tooltips (2026-12-22, HEAD 18f6e7773), HelpModal tense + desktop-native grouping superseded (2026-12-22)]
---

_Trued 22 Dec 2026: `HelpModal.tsx` mentions marked retired (10 Jul 2026); the proposed desktop-native help grouping marked superseded._

# Design: Platform-Aware Keyboard Shortcuts & Discoverability

> **Truing (15 Oct 2026, monospace pass only).** Phase 4 is superseded: the SPA help modal it restyles was retired on 10 Jul 2026 (3f49d170, "help menu: shortcuts + acknowledgements to external docs; retire the SPA help modal"). `--bn-font-mono` has existed since v0.2.0 and its stack was settled in `docs/design-monospace-roles.md`. Phases 1–3 were not re-audited in this pass.

**Status:** Phase 1–3 shipped
**Date:** 13 Mar 2026

## Problem

The keyboard shortcuts help modal (`HelpModal.tsx`, retired 10 Jul 2026) hardcoded Mac-style symbols (`⌘`, `Shift` spelled out with `+` separator) regardless of the user's platform. This looks wrong on Windows and Linux. More broadly, shortcuts are only discoverable if the user happens to press `?` — there's no tooltip layer on toolbar buttons and no progressive disclosure system.

Three related problems:

1. **Platform display** — wrong symbols on non-Mac platforms
2. **Discoverability** — no tooltips on actionable UI elements
3. **Help modal polish** — missing close button, unstyled separators, no visual polish

## Platform display conventions

### Sources

- [Apple Style Guide — key, keys](https://support.apple.com/guide/applestyleguide/k-apsgf9067ae8/web) — official Apple documentation rules
- [Gruber — Modifier Key Order for Keyboard Shortcuts](https://daringfireball.net/2026/03/modifier_key_order_for_keyboard_shortcuts) — glyphs have no hyphens, words have hyphens
- [Microsoft Style Guide — Keys and keyboard shortcuts](https://learn.microsoft.com/en-us/style-guide/a-z-word-list-term-collections/term-collections/keys-keyboard-shortcuts) — official Microsoft documentation rules
- [GNOME HIG — Keyboard shortcuts](https://developer.gnome.org/hig/reference/keyboard.html) — GNOME desktop conventions
- [Knock.app — How to design great keyboard shortcuts](https://knock.app/blog/how-to-design-great-keyboard-shortcuts) — cross-platform web app best practices

### macOS (Apple Style Guide + Gruber)

**Modifier order:** Fn → Control → Option → Shift → Command

**Symbols (Unicode glyphs):**

| Modifier | Symbol | Unicode |
|----------|--------|---------|
| Control  | ⌃      | U+2303  |
| Option   | ⌥      | U+2325  |
| Shift    | ⇧      | U+21E7  |
| Command  | ⌘      | U+2318  |

**Separator:** None when using glyphs. Glyphs concatenate directly: `⌘C`, `⇧⌘S`, `⌃⌥⇧⌘Q`. Apple menus have displayed shortcuts this way since 1984. Using a hyphen or plus sign between glyphs is incorrect (Gruber is emphatic about this).

**With words** (prose context): hyphens between names: `Command-R`, `Control-Shift-N`. But in compact UI (menus, help modals, tooltips), always use glyphs.

### Windows (Microsoft Style Guide)

**Modifier order:** Windows logo → Ctrl → Alt → Shift

**Labels:** Text names, sentence-cased: `Ctrl`, `Alt`, `Shift`, `Esc`

**Separator:** Plus sign, no spaces: `Ctrl+S`, `Ctrl+Shift+?`, `Alt+F4`

**Special characters:** Always spell out `Plus sign`, `Minus sign`, `Hyphen`, `Period`, `Comma` when they are the target key in a combination (to avoid confusion with the separator). In compact UI (like our help modal) the symbol itself is clear enough in context.

### Linux (GNOME HIG)

**Modifier order:** Super → Ctrl → Alt → Shift

**Labels:** Text names: `Ctrl`, `Alt`, `Shift`, `Super`

**Separator:** Plus sign: `Ctrl+S`, `Super+Tab`

Linux follows Windows conventions for text shortcuts. The only difference is "Super" instead of "Windows logo key" — but Bristlenose has no Super/Windows shortcuts, so Linux and Windows share an identical display path.

### Decision: two display paths

Mac vs non-Mac (Windows + Linux). Binary detection. They share:
- Single-letter keys: identical (`j`, `x`, `s`, `?`)
- Arrow keys: identical (`↓`, `↑`)
- Named keys: identical (`Enter`, `Esc`)

They differ only on modifier display:

| Modifier | Mac | Non-Mac |
|----------|-----|---------|
| Shift    | `⇧` (glyph, no separator) | `Shift+` (text, plus separator) |
| Command/Ctrl | `⌘` (glyph, no separator) | `Ctrl+` (text, plus separator) |

## Platform detection

```typescript
// frontend/src/utils/platform.ts
let _isMac: boolean | null = null;

export function isMac(): boolean {
  if (_isMac === null) {
    const uad = (navigator as any).userAgentData;
    if (uad?.platform) {
      _isMac = /mac/i.test(uad.platform);
    } else {
      _isMac = /Mac/.test(navigator.platform);
    }
  }
  return _isMac;
}

export function _resetPlatformCache(): void {
  _isMac = null;
}
```

- `navigator.userAgentData.platform` — modern Chromium API (93+). Not available in Safari or Firefox yet. Case-insensitive match for `"macOS"`
- `navigator.platform` — deprecated but universally supported fallback. Case-sensitive match for `"Mac"` prefix (values: `"MacIntel"`, `"MacPPC"`, `"Mac68K"`)
- Memoised: platform doesn't change mid-session
- `_resetPlatformCache()` — test-only export (underscore convention) for mocking in tests
- No SSR concern — Bristlenose is a client-only SPA

## Bristlenose shortcut mapping

Every shortcut in the help modal (retired 10 Jul 2026), with platform-specific display:

| Action | Mac display | Windows/Linux display | Key handler |
|--------|------------|----------------------|-------------|
| Next quote | `j` / `↓` | `j` / `↓` | `j` / `ArrowDown` |
| Previous quote | `k` / `↑` | `k` / `↑` | `k` / `ArrowUp` |
| Toggle select | `x` | `x` | `x` |
| Extend selection | `⇧J` / `⇧K` | `Shift+J` / `Shift+K` | `Shift+j` / `Shift+k` |
| Star | `s` | `s` | `s` |
| Hide | `h` | `h` | `h` |
| Add tag | `t` | `t` | `t` |
| Repeat last tag | `r` | `r` | `r` |
| Play in video | `Enter` | `Enter` | `Enter` |
| Toggle contents | `[` | `[` | `[` |
| Toggle tags | `]` | `]` | `]` |
| Toggle both | `\` | `\` | `\` |
| Toggle both (alt) | `⌘.` | `Ctrl+.` | `metaKey`/`ctrlKey` + `.` |
| Search | `/` | `/` | `/` |
| This help | `?` | `?` | `?` |
| Close / clear | `Esc` | `Esc` | `Escape` |

The key handler (`useKeyboardShortcuts.ts`) already handles both `e.metaKey` (Mac) and `e.ctrlKey` (non-Mac) for the `⌘.` / `Ctrl+.` shortcut. No handler changes needed — this is purely a display concern.

## Desktop app shortcut mapping

The macOS desktop app (SwiftUI shell wrapping the React SPA in WKWebView) has additional shortcuts registered via native menu items in `MenuCommands.swift`. These are macOS-only — they don't apply to the browser-based serve mode.

### Desktop-only shortcuts

| Action | Shortcut | Menu location | Handler |
|--------|----------|---------------|---------|
| Hide/Show Projects (project sidebar) | `⌥⌘S` | View | Flips the NavigationSplitView `columnVisibility` binding via `.toggleProjectsSidebar` (dynamic **Hide/Show Projects** label; was `toggleSidebar`/responder-chain until 2026-07-25) |
| Toggle navigation panel | `⌥⌘L` | View | `bridgeHandler.menuAction("toggleLeftPanel")`. On the Sessions lens the same chord is **Switch Session** instead (`.showSessionsSwitcher`, `docs/design-sessions-popover-navigation.md`) |
| Toggle tag sidebar | `⌥⌘T` | View | `bridgeHandler.menuAction("toggleRightPanel")` |
| Show/Hide Heatmap | — | View | `bridgeHandler.menuAction("toggleInspectorPanel")`, lenses with a heatmap only. No menu chord; the report's bare `m` toggles it |
| Show/Hide All Sidebars | `⌥⌘\` | View | `AllSidebars` — native columns and both web panels together. Can't be pressed on German-type layouts (decision 5 post-script); `⌘.` and the bare `\` / `§` are the web-layer aliases |
| Focus Mode | `⌥⌘F` | View | Quotes and Signals (`docs/design-focus-mode.md`) |
| Switch to tab 1–5 | `⌘1`–`⌘5` | View | `bridgeHandler.switchToTab()` |
| Back | `⌘[` | toolbar | `bridgeHandler.goBack()` |
| Forward | `⌘]` | toolbar | `bridgeHandler.goForward()` |
| Find | `⌘F` | Edit | `bridgeHandler.requestSearchFocus()` — native end to end since 12 Sep 2026, never crosses the bridge; Quotes only (`canSearch`) |
| ~~Find Next~~ | ~~`⌘G`~~ | — | Withdrawn 12 Sep 2026: search filters the grid, so there is no next (`docs/design-desktop-menu-actions.md` § Retired actions) |
| ~~Find Previous~~ | ~~`⇧⌘G`~~ | — | Withdrawn with Find Next |
| Use Selection for Find | `⌘E` | Edit | `bridgeHandler.menuAction("useSelectionForFind")` |
| Export Report | `⇧⌘E` | File | `bridgeHandler.menuAction("exportReport")` |
| Settings | `⌘,` | app | native Settings scene |
| Reload Report | `⌘R` | View, and the report's right-click menu | `bridgeHandler.reloadWebView()` (reload from the serve). Safari's binding. The remedy for a part that couldn't be shown (the broken mark, `PanelErrorBoundary`); dimmed while a field has focus. The report's bare `r`/`t` decline the chord, or ⌘R would quick-apply a tag (20 Oct 2026) |
| Show in Finder | `⇧⌘R` | Project | `NSWorkspace.selectFile` on the selected project |

### Reserved (future)

| Shortcut | Intended use | Notes |
|----------|-------------|-------|
| `⌘0` | Focus main window | When multi-window ships — BBEdit precedent |

### Diagnostics windows — one keybinding only (canonical rule)

The desktop app has several diagnostics/debug windows opened from the Debug (→
future Diagnostics) menu: Type Parity Inspector, Run Inspector, Shoal, Shimmer
Tuner. **Canonical rule (19 Jul 2026): a diagnostics window gets a keyboard
shortcut only if it ships to end users. Today that's exactly one — Run Inspector,
`⌃⌘R`.** Every other diagnostics window (Type Parity, Shoal, Shimmer Tuner) is
`#if DEBUG`-only or developer-tier and takes **no** shortcut — a burned key-slot
for a window no user can reach is not worth it, and Control-modified combos sit at
the bottom of the Fn → Control → Option → Shift → Command ladder anyway.

| Window | Shortcut | Tier (`docs/design-diagnostics-menu.md`) | Notes |
|--------|----------|------------------------------------------|-------|
| Run Inspector | **`⌃⌘R`** (macOS only) | U — ships to every channel (pref-gated) | The one diagnostics window that reaches users → the one that earns a shortcut |
| Type Parity Inspector | _(none — was `⌃⌘T`, removed)_ | D — never ships | Internal typography QA |
| Shoal Screensaver | _(none)_ | V (tuning) / U (animation) | — |
| Shimmer Tuner | _(none)_ | D — never ships | Animation/typography QA harness |

`⌃⌘R` is **macOS-desktop-only** — it does not apply to browser serve mode or the
CLI. Menu-item mechanics (ellipsis-free labels, `.commandsRemoved()` on the scene
so it doesn't double into the Window menu) live in
`docs/design-debug-window-menu-doubling.md`.

### Web vs desktop shortcut divergence

The web (browser-based serve mode) and desktop app intentionally handle some shortcuts differently:

| Shortcut | Web (browser) | Desktop (native app) | Why |
|----------|--------------|---------------------|-----|
| `⌘F` | Browser's native find bar | The native toolbar search field (`requestSearchFocus()`; it used to be `menuAction("find")`, which reached nothing in embedded mode) | Desktop reclaims ⌘F because the native menu system intercepts it before WKWebView |
| `⌥⌘S` | Not available | Toggle project sidebar (native NavigationSplitView) | Project sidebar only exists in the desktop app |
| `⌥⌘L` | Not available | Toggle navigation panel | Menu-level shortcut; web uses `[` for TOC toggle |
| `⌘1`–`⌘5` | Not available (browser uses for tab switching) | Switch Bristlenose tabs | Desktop menu system intercepts; browser reserves for its own tabs |
| `[` / `]` / `\` | TOC / tags / both toggle | Same (the keys pass through to WKWebView) | Matched on the character, so a layout that types it with ⌥ or AltGr (German ⌥5) works too; ⌘ and plain Ctrl chords don't (decision 5) |

### Design decisions

1. **Split not paired** — the project sidebar toggle and navigation panel toggle were originally a `ControlGroup` pair in the toolbar. Split into separate controls so each toggle is proximate to the thing it controls (Gestalt proximity principle — in our own Laws of UX codebook). The native sidebar toggle lives inside the sidebar column (Mail-style: snaps left when sidebar closes). The navigation toggle is a standalone toolbar button.

2. **⌘⌥L not ⌘⌥D** — `⌘⌥D` is the system Dock show/hide shortcut. Discovered during review after surveying 16 macOS apps. L = Left panel, right home row, no system conflict. Mnemonic: matches the `toggleLeftPanel` action name.

3. **Fallback pair** — if ⌘⌥S and ⌘⌥L don't feel right in practice, try `⌘⌥/` and `⌘⌥\` (slash/backslash as "divider" metaphor). Notion uses `⌘\` for sidebar; 1Password uses `⌘\` for Quick Access.

4. **Native sidebar toggle (Mail-style)** — NavigationSplitView's built-in toggle lives inside the sidebar column header when open, snaps left to traffic lights when closed. We keep this native behaviour rather than replacing it with a custom toolbar button. The navigation panel toggle is a separate standalone button in the toolbar.

5. **Panel shortcuts stay on letters, not brackets; ⌥⌘T stays Tags; no Show/Hide Toolbar (owner, 7 Dec 2026).** This has been reopened more than once and is settled. Reopen it only with new evidence about keyboard layouts.
   - **The temptation:** ⌥⌘[ left panel, ⌥⌘] right panel, ⌥⌘\ both. It mirrors the bare `[ ] \` keys and means the same in every language.
   - **Why not: it can't be pressed on most European Macs.** German, Austrian and Swiss layouts type `[ ] \` as ⌥5, ⌥6 and ⇧⌥7. French and Belgian use ⇧⌥5, ⇧⌥- and ⇧⌥.; the Nordic layouts ⌥8, ⌥9 and ⇧⌥7; Spanish, Italian and Czech need ⌥ too. With ⌥ already spent typing the bracket, ⌥⌘[ has no keystroke at all.
   - **Measured, not assumed:** a menu-item test in a macOS 27 VM under the German layout, with AppKit's automatic shortcut localisation both on and off, in a bundled localised app. No key combination fired ⌘[, ⌘], ⌥⌘[, ⌥⌘] or ⌥⌘\; ⌥⌘T fired normally. The test used synthesised events, not physical keypresses. Letters exist on every layout, so letters it is. (The same evidence rules out decision 3's `⌘⌥\` fallback for these keyboards.)
   - **The letters keep Finder's logic:** ⌥⌘S is Finder's Show/Hide Sidebar, so it stays the project sidebar; ⌥⌘L is the left panel; ⌥⌘T is Tags.
   - **⌥⌘T is Show/Hide Toolbar in Apple's standard table** (HIG, Keyboards), but adoption is patchy: Finder and Mail have the item, Safari and Notes don't. People want the sidebar out of the way far more than a few toolbar buttons, so ⌥⌘T stays on Tags. `CommandGroup(replacing: .toolbar)` keeps the View menu free of Show/Hide Toolbar. The ⌥⌘I move in `design-native-inspector.md` is a future option, not owed.
   - **Survey of where ⌥⌘[ and ⌥⌘] are already taken:** Notes (previous/next note), Pages/Keynote/Numbers (character spacing), VS Code (fold), Illustrator/InDesign (select below/above). ⌥⌘\ is autofill in iWork and a symbolic breakpoint in Xcode. Figma desktop doesn't use them. Those uses are app-specific and didn't decide this; the layouts did.
   - **What changed in code:** the bare `[ ] \` keys in the report now accept the character when a layout types it with ⌥ or AltGr. They were unreachable on these keyboards before (`useKeyboardShortcuts.ts`, `typedChar`).
   - **Post-script, 22 Dec 2026:** decision 3's `⌥⌘\` was not only a fallback: it already shipped, on 3 Aug 2026, as **View ▸ Show/Hide All Sidebars**. So one live panel chord is unpressable on these layouts, by the measurement above. It has aliases that are (`⌘.`, and the bare `\` via `typedChar`), so nothing is out of reach, but the advertised chord is. Back and Forward's `⌘[` / `⌘]` (`ContentView.swift`, the toolbar `ControlGroup`) are in the same position; the toolbar buttons still work. Not decided yet; recorded so the next reopening starts from it.
   - **Mac toolbar tooltips (16 Dec 2026, d75998cb2):** the toolbar's tooltip strings are hand-typed in `desktop.json`, so they carry the shortcut glyphs themselves. All 21 locales now write the modifiers in HIG order (⌥⌘T, ⇧⌘E — Option before Command, Shift before Command; the Export one was fixed 22 Dec). Tags and Heatmap say **Hide** while their panel is open and **Show** while it is closed, from the `panel-state` mirror (`toolbar.hideTags` / `hideHeatmap`); the search magnifier's is `toolbar.searchShortcut` (⌘F). `docs/design-keycaps.md` is the plan to stop typing glyphs into strings at all.

## Rendering approach

### Mac: single `<kbd>` for modifier+key

```html
<kbd>⇧J</kbd>     <!-- Shift+J -->
<kbd>⌘.</kbd>      <!-- Cmd+. -->
```

Modifier glyph and key concatenated in one element, no separator. Matches macOS menu bar rendering. Visually compact.

### Non-Mac: separate `<kbd>` elements with `+` separator

```html
<kbd>Shift</kbd><span class="help-key-sep">+</span><kbd>J</kbd>
<kbd>Ctrl</kbd><span class="help-key-sep">+</span><kbd>.</kbd>
```

Text modifier labels with `+` separator. Matches Microsoft Style Guide. The `+` is a `<span>` (not `<kbd>`) because it's a separator, not a key.

### Uppercase convention

Keys shown with a modifier are uppercased: `⇧J` not `⇧j`, `Shift+J` not `Shift+j`. Standalone keys stay lowercase: `j`, `k`, `x`. This matches VS Code, Figma, Slack, and macOS menus — you're physically pressing Shift+J, so the display reflects that.

## Custom tooltips (Phase 3 — shipped; see § Phase 3 below)

### Why non-native

The browser's native `title` attribute is inadequate:
- **Delay**: ~500ms hover delay, not configurable
- **No styling**: plain text, OS-rendered, can't include `<kbd>` badges
- **No keyboard trigger**: only hover, not focus
- **No positioning control**: OS decides placement
- **Accessibility**: screen readers read `title` but the visual tooltip is unreliable

### Vision

A custom `<Tooltip>` React component that:

1. **Shows shortcut badges**: `Star s` with a styled `<kbd>s</kbd>` inline
2. **Hover intent**: ~200ms enter delay (avoid flicker on mouse traverse), immediate close on leave
3. **Positioning**: auto-flip (prefers above, flips below if viewport clipped). Floating UI or hand-rolled with `getBoundingClientRect()` — TBD based on complexity
4. **Accessible**: `aria-describedby` linking trigger to tooltip content. Shows on focus-visible too (keyboard users)
5. **Styled**: matches the `<kbd>` badge styling from the help modal. Muted background, subtle shadow, 0.75rem mono font for keys. _As built: the body font at `--bn-text-badge`, weight 500 (`atoms/tooltip.css:43`), not mono._

### Candidate placements

Toolbar buttons and nav elements that have shortcuts:

| Element | Tooltip content | Shortcut |
|---------|----------------|----------|
| Search icon/input | Search quotes | `/` |
| Star button | Star quote | `s` |
| Hide button | Hide quote | `h` |
| Tag button | Add tag | `t` |
| Help `?` in footer | Keyboard shortcuts | `?` |
| TOC rail button | Table of contents | `[` |
| Tags rail button | Tags sidebar | `]` |

### Implementation options

1. **Hand-rolled**: `useTooltip()` hook + `<TooltipPortal>`. Minimal dependencies, full control. Follows our existing pattern (headless hooks like `useDropdown()`, `useDragResize()`). Positioning via `getBoundingClientRect()` + viewport clamp
2. **Floating UI** (`@floating-ui/react`): battle-tested positioning engine, ~3KB. Handles edge cases (scroll containers, viewport overflow, arrow positioning). We'd still write our own component/hook on top
3. **Radix Tooltip** (`@radix-ui/react-tooltip`): complete accessible tooltip with animations. ~8KB. Heavier, more opinionated, but handles everything including animation exit

**Recommended**: option 1 (hand-rolled) for now. Our existing hooks (`useDropdown`, `useTocOverlay`) prove we can handle hover intent and positioning. If viewport-edge cases get hairy, graduate to Floating UI. Radix is overkill for our needs.

### Tooltip component API sketch

```tsx
<Tooltip content="Star quote" shortcut={{ keys: ["s"] }}>
  <button className="star-btn">...</button>
</Tooltip>

<Tooltip content="Toggle both sidebars" shortcut={{ keys: ["."], modifier: "cmd" }}>
  <button className="sidebar-toggle">...</button>
</Tooltip>
```

The `shortcut` prop uses the same `KeyDef` type as the help modal did (retired 10 Jul 2026), so platform rendering is shared. The `content` prop is the descriptive text. Both render inside the tooltip bubble.

## Help modal visual redesign (Phase 2 — ready to build)

Phase 1 shipped close button, `.help-key-sep` CSS, and platform-aware key rendering. The modal is functional but the visual treatment is plain compared to other modals (feedback, autocode report) which have refined spacing, entrance animations, and considered typography.

### Current state

What works:
- Three-column grid layout with responsive collapse at 500px
- `<kbd>` badge styling (mono font, border, shadow, badge-bg)
- Close `×` button (`.bn-modal-close` from `atoms/modal.css`)
- `.help-key-sep` styled (muted colour, tight padding)
- Platform-aware key display (Mac glyphs vs Windows/Linux text labels)

What needs polish:
- **Typography inconsistency** — section headings use hardcoded `0.75rem`, descriptions use `0.875rem`. Should migrate to `--bn-text-caption` / `--bn-text-body-sm` tokens for consistency with the design system
- **Cramped vertical rhythm** — the `dl` grid has `gap: var(--bn-space-xs)` (2.4px) row gap which packs shortcuts tight. Other modals use `var(--bn-space-sm)` (5.6px) minimum
- **No section dividers** — sections flow into each other with only the uppercase heading as separation. A subtle bottom border or extra bottom margin on each `.help-section` would help scanning
- **Heading lacks breathing room** — `h2` has `font-size: 1.25rem` but no bottom padding before the grid starts; the first column's `h3` feels immediately abutted
- **No entrance animation** — the overlay fades in (`var(--bn-transition-normal)`) but the card itself has no scale or translate animation. The feedback modal doesn't either, but the tooltip pattern uses a subtle `translateY(-8px) → 0` float-down that could elevate the help modal's feel
- **`<kbd>` sizing** — keys are `0.75rem` which is correct for inline badges, but for the help modal (where `<kbd>` elements are the primary content, not inline annotations), slightly larger keys (0.82rem) would improve readability
- **Dark mode contrast** — `--bn-colour-badge-bg` works but the `box-shadow: 0 1px 0 var(--bn-colour-border)` on `<kbd>` is barely visible in dark mode. Could strengthen to `0 1px 0 0.5px` or use a slightly lighter border colour
- **3-column grid with 4 sections** — Navigation + Selection + Actions fill 3 columns; Global wraps to a second row alone, looking orphaned. Options: (a) merge into 2 wider columns, (b) rebalance content so Global isn't alone, (c) accept it

### Design direction

**Conservative polish, not a redesign.** The layout is correct; the three-column `dl` grid is information-dense in a good way. Changes should refine spacing, typography tokens, and add one visual flourish (entrance animation), not restructure.

### Scope

#### Typography token migration

Replace hardcoded font sizes with design system tokens:

| Element | Current | Target |
|---------|---------|--------|
| `.help-section h3` | `font-size: 0.75rem` | `font-size: var(--bn-text-caption)` |
| `.help-section dd` | `font-size: 0.875rem` | `font-size: var(--bn-text-body)` |
| `.help-modal h2` | `font-size: 1.25rem` | Keep (no matching token — between heading 1.125rem and title 1.375rem) |
| `.help-modal kbd` | `font-size: 0.75rem` | `font-size: var(--bn-text-caption)` |

#### Spacing refinement

| Element | Current | Target | Rationale |
|---------|---------|--------|-----------|
| `.help-section dl` row gap | `var(--bn-space-xs)` (2.4px) | `var(--bn-space-sm)` (5.6px) | Less cramped, easier to scan |
| `.help-section` | No bottom margin | `margin-bottom: var(--bn-space-md)` (12px) | Section breathing room |
| `.help-section:last-child` | — | `margin-bottom: 0` | No trailing space |
| `.help-columns` gap | `var(--bn-space-lg)` (24px) | Keep — already generous |
| `.help-modal h2` | `margin: 0 0 var(--bn-space-lg)` (inherited from `.bn-modal h2`) | Keep |

#### Card entrance animation

Subtle scale-up on open, matching the overlay's fade:

```css
.help-modal {
    transform: scale(0.97);
    opacity: 0;
    transition: transform var(--bn-transition-normal), opacity var(--bn-transition-normal);
}

.help-overlay.visible .help-modal {
    transform: scale(1);
    opacity: 1;
}
```

97% → 100% scale is barely perceptible but adds life. `var(--bn-transition-normal)` (0.2s ease) matches the overlay fade timing.

Note: this only affects the CSS. _(Written while `HelpModal.tsx` existed; it was retired 10 Jul 2026, 3f49d170.)_ The React `HelpModal` component already conditionally renders (`if (!open) return null`), so the CSS transition needs the overlay wrapper to exist in the DOM before the `.visible` class is added. Currently the component unmounts entirely when closed, meaning CSS transitions won't play. **Two options:**

1. **Always render the overlay** (change `if (!open) return null` to conditionally apply `.visible` class). This is how the vanilla JS modals work — the DOM is always present, `.visible` toggles visibility. Cost: the help modal DOM stays in the tree while invisible
2. **Keep current unmount** and skip the CSS entrance animation. The overlay fade still works because it's on the wrapper div. The card just appears instantly (no scale transition)

**Recommended: option 1.** The help modal is a small DOM tree (~30 elements). Always-present-but-invisible matches the pattern used by `createModal()` in `modal.js` and avoids the unmount/remount flash.

#### Dark mode `<kbd>` refinement

Strengthen the bottom shadow in dark mode only:

```css
@supports (color: light-dark(black, white)) {
    .help-modal kbd {
        box-shadow: 0 1px 0 light-dark(var(--bn-colour-border), rgba(255,255,255,0.1));
    }
}
```

This keeps the current light mode shadow but gives dark mode a slightly more visible bottom edge.

### Files

| File | Action | Description |
|------|--------|-------------|
| `bristlenose/theme/molecules/help-overlay.css` | Modify | Token migration, spacing, entrance animation, dark mode kbd |
| `frontend/src/components/HelpModal.tsx` | Modify | Always-render pattern (remove `if (!open) return null`, use class toggle) |
| `frontend/src/components/HelpModal.test.tsx` | Modify | Update tests for always-rendered DOM |

### Non-goals

- Restructuring the 3-column grid to 2 columns (if the orphaned Global row is annoying, revisit later)
- Adding section icons (adds complexity for marginal visual value)
- "Shortcuts you've used" highlighting (requires tracking shortcut usage in a store — Phase 4 idea)

## Implementation phases

### Phase 1: Platform-aware display (shipped)

`isMac()` utility, `KeyCombo` data model, platform-conditional rendering (Mac glyphs vs Windows/Linux text labels), `.help-key-sep` + `.help-key-group` CSS, 26 tests.

### Phase 2: Help modal visual polish (shipped)

Typography token migration, spacing refinement, card entrance animation (always-render pattern), dark mode `<kbd>` shadow fix. See "Help modal visual redesign" section above for full spec. Always-render pattern: overlay DOM stays in tree with `visibility: hidden`; `.visible` class toggles visibility + entrance animation (scale 0.97→1 + fade). `aria-hidden` tracks open state.

### Phase 3: Custom tooltips (shipped)

Pure CSS tooltips with platform-aware `<kbd>` badges. `<Tooltip>` component wraps trigger elements; hover delay via `transition-delay: 0.3s` in `atoms/tooltip.css`. No JS hook needed — CSS handles the timing. Applied to: search toggle (`/`), TOC rail button (`[`), tag rail button (`]`). Uses same `renderShortcutBadge()` logic as HelpModal (Mac glyphs vs text labels). `aria-describedby` links trigger to tooltip for accessibility. 10 tests.

### Phase 4: iA Writer-inspired layout v2 (future)

> **Superseded as of 2026-07-10** — the help modal, `HelpModal.tsx` and `components/about/ShortcutsSection.tsx` this phase targets were deleted in 3f49d170; shortcuts now live on the docs site, reached from the Help menu. The SPA's remaining keycap is the footer hint (`atoms/footer.css`, mono at micro, 400). The monospace stack proposed in §1 below was not adopted; the shipped one is in [design-monospace-roles.md](design-monospace-roles.md) §4. Body kept as the design record.

**Status:** Design only
**Date:** 25 Mar 2026
**Reference:** iA Writer keyboard shortcuts help window (macOS)

#### What iA Writer gets right

iA Writer's keyboard shortcuts window is unusually easy to scan. Four properties make it work:

1. **Central gutter** — keys are right-aligned, descriptions are left-aligned, meeting at a consistent vertical line. Your eye locks onto the gutter and reads in both directions from there

2. **Fixed-width key caps** — every modifier glyph and letter occupies an identical-width box, forming a strict grid. Not just `min-width` — true uniform width from a monospace typeface. The caps form columns, not a ragged edge

3. **Sort by primary key within subgroups** — all shortcuts sharing the same letter cluster together (all K shortcuts, all L shortcuts, all D shortcuts). Modifiers (⌘, ⇧, ⌥, ⌃) stack to the left as variant markers, not sort keys. This means the rightmost column (the letter) reads alphabetically, creating a scannable index

4. **Two-level scan** — find the letter first (fast vertical scan down the right edge of the key column), then read the modifiers to the left for the specific variant. Same cognitive pattern as scanning an alphabetical index

#### Four display contexts

Phases 1–3 implemented two display paths (Mac vs non-Mac). v2 requires **four**, because the desktop app reclaims browser-trapped shortcuts and has its own extras:

| Context | Platform detection | Modifier style | Extra shortcuts |
|---------|-------------------|----------------|-----------------|
| **macOS native** (desktop app) | `isDesktop() && isMac()` | Glyphs: `⌘⇧⌥⌃`, no separator | ⌘F (find), ⌘1–5 (tabs), ⌘[ / ⌘] (back/forward), ⌘⌥S/L/T (panels), ⇧⌘E (export), ⌘G / ⇧⌘G (find next/prev), ⌘E (use selection for find) |
| **macOS browser** (serve mode) | `!isDesktop() && isMac()` | Glyphs: `⌘⇧`, no separator | Base set only (browser traps ⌘F, ⌘1–5, etc.) |
| **Windows browser** | `!isMac()` (Windows UA) | Text: `Ctrl+`, `Shift+`, `Alt+` | Base set only |
| **Linux browser** | `!isMac()` (Linux UA) | Text: `Ctrl+`, `Shift+`, `Alt+` | Base set only |

Windows and Linux share identical display (already the case in Phases 1–3 — see "Decision: two display paths" above). The new axis is **desktop vs browser on macOS**, which determines whether reclaimed shortcuts (⌘F, ⌘1–5, etc.) appear.

Detection already exists: `isMac()` in `frontend/src/utils/platform.ts`, `isDesktop()` checks `data-platform="desktop"` attribute. The four contexts collapse to two decision branches: `isDesktop()` (extra shortcuts) and `isMac()` (glyph style).

##### Shortcut superset for desktop native

The help modal in the desktop app should show the **union** of web shortcuts and desktop-only shortcuts (already documented in "Desktop app shortcut mapping" above). These are registered in `MenuCommands.swift` and dispatched via `bridgeHandler.menuAction()`. The web help modal omits them because the browser traps those key combos.

> **Superseded as of 22 Dec 2026** — the help modal this grouping was for was retired 10 Jul 2026 (3f49d170); ⌘G / ⇧⌘G were withdrawn 12 Sep 2026; Mac panel shortcuts are letters only (⌥⌘S / ⌥⌘L / ⌥⌘T) since 7 Dec 2026 (32be54761); and shortcuts are written in HIG modifier order (⌥⌘, not ⌘⌥). Body kept as the design record.

Proposed desktop-native grouping:

- **Quotes** — j/k, ↑/↓, x, ⇧J/⇧K, s, h, t, r, Enter (same as web)
- **Find** — ⌘F (search), ⌘G (next), ⇧⌘G (previous), ⌘E (use selection) — **desktop only**
- **Navigation** — ⌘1–5 (tabs), ⌘[ (back), ⌘] (forward) — **desktop only**
- **Sidebars** — [ (TOC), ] (tags), \ or ⌘. (both), ⌘⌥S (project), ⌘⌥L (navigation), ⌘⌥T (tags) — mixed: bare keys shared, ⌘⌥ variants desktop only
- **Global** — / (search, web only — desktop uses ⌘F), m (heatmap), ? (help), Esc (dismiss), ⌘, (settings), ⇧⌘E (export)

##### macOS Tips app (future consideration)

macOS apps can provide keyboard shortcut discovery through the system Tips framework (`TipKit`) rather than a custom modal. Tips appear as native popovers attached to UI elements, with the system managing frequency, dismissal, and "already learned" state. This is how Apple's own apps (Keynote, Photos, Finder) teach shortcuts progressively.

For the desktop app, this could eventually replace or supplement the `?` help modal — the native Tips UI is more discoverable (appears proactively), more accessible (VoiceOver integration for free), and consistent with the platform. The web serve mode would keep the React modal since TipKit isn't available in browsers.

Not in v2 scope — noted here so the v2 data model doesn't preclude it. The `KeyCombo` interface and shortcut data arrays should remain extractable (not coupled to React rendering) so a Swift-side consumer could read the same shortcut definitions.

#### v2 changes

##### 1. Monospace font on `<kbd>`

**Current:** `font-family: var(--bn-font-body)` (Inter Variable) — proportional. `m` is wider than `i`, breaking the grid alignment that makes iA Writer scan well.

**v2:** Switch `<kbd>` to a monospace stack:

```css
.help-modal kbd {
    font-family: "SF Mono", "Cascadia Code", "Fira Code", ui-monospace, monospace;
}
```

- **SF Mono** — ships with macOS, matches system UI. Apple's own help windows use it for key caps
- **Cascadia Code** — ships with Windows Terminal, Microsoft's monospace equivalent
- **Fira Code** — common on Linux developer machines
- **`ui-monospace`** — CSS generic for the platform's preferred monospace
- The rest of the help modal stays Inter. The contrast between monospace keys and proportional descriptions aids scanning — keys are "data", descriptions are "prose"

**Existing code this touches:**
- `bristlenose/theme/molecules/help-overlay.css` line 81: `font-family: var(--bn-font-body)` → monospace stack
- Consider adding a `--bn-font-mono` token to `bristlenose/theme/tokens-typography.css` (we don't have one yet — check if it's useful elsewhere e.g. code blocks in transcript pages) — _wrong when written: the token has existed since v0.2.0 (30 Jan 2026); its stack is now `ui-monospace, Menlo, "Cascadia Mono", Consolas, "DejaVu Sans Mono", monospace`._

##### 2. Uniform key cap width

**Current:** `min-width: 1.1em` (line 79 of `help-overlay.css`) — gives a minimum but doesn't enforce uniformity. A `j` cap and an `Enter` cap have different widths.

**v2:** Use `ch` units for character-based sizing:

```css
.help-modal kbd {
    min-width: 2ch;  /* single-char keys get uniform boxes */
}
```

With a monospace font, `1ch` = exact character width, so `2ch` gives comfortable padding for single-character keys while letting multi-character keys (`Esc`, `Enter`, `Shift+J`) size naturally via their padding. The grid alignment comes from the monospace font making all single characters identical width, not from forcing a pixel size.

**Existing code this touches:**
- `bristlenose/theme/molecules/help-overlay.css` line 79: `min-width: 1.1em` → `min-width: 2ch`

##### 3. "or" connector instead of `/` separator

**Current:** Alternative keys use `/` in a `<span class="help-key-sep">` (e.g. `j / ↓`). The `/` could be mistaken for a key or punctuation.

**v2:** Replace with a muted "or" word:

```tsx
// Before
{i > 0 && <span className="help-key-sep">/</span>}

// After
{i > 0 && <span className="help-key-or">{t("help.shortcuts.or")}</span>}
```

```css
.help-key-or {
    padding: 0 0.3em;
    font-size: 0.7rem;
    color: var(--bn-colour-muted);
    font-style: italic;
    vertical-align: baseline;
}
```

Small, pale, italic — clearly not a key. Applies to: `j or ↓`, `k or ↑`, `⇧J or ⇧K`, `\ or ⌘.`

**Existing code this touches:**
- `frontend/src/components/about/ShortcutsSection.tsx` line 100: `/` separator in `renderKeys()`
- `bristlenose/theme/molecules/help-overlay.css`: add `.help-key-or` class
- `bristlenose/locales/{en,es,fr,de,ko}/common.json`: add `help.shortcuts.or` key ("or" / "o" / "ou" / "oder" / "또는")

##### 4. Sort by primary key within subgroups

**Current sort order** (in `useSections()`, `ShortcutsSection.tsx` lines 25–71):
- Navigation: j, k (already alphabetical)
- Selection: x, ⇧J/⇧K (only 2 entries)
- Actions: s, h, t, r, Enter (not alphabetical — s, h, t, r)
- Global: /, [, ], \, ⌘., m, ?, Esc (mixed)

**v2 sort order** (alphabetical by primary key letter within each subgroup):
- Navigation: j/↓, k/↑ ✓ (already correct)
- Selection: ⇧J/⇧K, x (J before X)
- Actions: Enter, h, r, s, t (E, h, r, s, t)
- Global: /, ?, [, \, ], Esc, m, ⌘. (symbols, then letters, then multi-char keys)

This is the change that makes the letter column scannable as a vertical index — the iA Writer trick. The cognitive cost is that actions no longer group by "importance" (star first), but the scanning benefit outweighs this since users are looking up a specific key, not reading the list top-to-bottom.

**Existing code this touches:**
- `frontend/src/components/about/ShortcutsSection.tsx`: reorder items in the arrays returned by `useSections()`
- `frontend/src/components/about/ShortcutsSection.test.tsx`: update snapshot/order expectations

#### What we keep unchanged

Everything from Phases 1–3 that still works:

- **`KeyCombo` interface** (`ShortcutsSection.tsx` line 15): `{ modifier?: "shift" | "cmd"; key: string }` — still the right data model. May need `"opt"` and `"ctrl"` variants for desktop-only shortcuts
- **`renderKeyCombo()` platform logic** (lines 73–95): Mac glyphs vs text labels with `+` separator — correct, well-tested
- **`isMac()` detection** (`platform.ts`): memoised, modern API with fallback — solid
- **`isDesktop()` detection** (`platform.ts`): `data-platform="desktop"` attribute — already exists
- **Phase 2 visual polish**: token migration, `var(--bn-space-sm)` row gap, entrance animation (scale 0.97→1), always-render pattern, `aria-hidden` — all keep
- **Phase 3 tooltips**: CSS-only `<Tooltip>` component, `renderShortcutBadge()` shared logic, `aria-describedby` — independent of layout changes, keep
- **`dl` grid layout** (`help-overlay.css` lines 49–55): `grid-template-columns: auto 1fr`, right-aligned `dt`, baseline alignment — this IS the central gutter pattern, already correct
- **Dark mode `kbd` shadow** (lines 94–98): `light-dark()` conditional — keep
- **Uppercase convention**: keys with modifiers uppercased (`⇧J` not `⇧j`) — matches Apple, keep
- **i18n wiring**: `useTranslation()` in `useSections()`, all description keys in 5 locale files — keep
- **Desktop bridge**: `bn:menu-action` CustomEvent from `MenuCommands.swift` → `useKeyboardShortcuts.ts` — the handler side is fine, v2 is display-only

#### Deferred ideas (not in v2)

- **Hierarchical grouping** (groups containing subgroups, like iA Writer's "Editing > Structure / Formatting") — reconsider when the shortcut count grows past ~30. Current 17 web + 11 desktop = 28 total, borderline. The four-context model may push this over the threshold
- **macOS Tips integration** (TipKit) — native progressive disclosure for the desktop app. See note above
- **"Shortcuts you've used" highlighting** — tracking shortcut usage in a store, dimming unused ones. Phase 5 idea
- **Search within shortcuts** — filter-as-you-type in the help modal. Only useful at 40+ shortcuts
- **Printable cheat sheet** — PDF/image export of the shortcuts grid. Nice-to-have for onboarding

#### Files to modify (when implementing)

| File | Change |
|------|--------|
| `bristlenose/theme/molecules/help-overlay.css` | `kbd` font-family → monospace stack, `min-width` → `2ch`, add `.help-key-or` class |
| `bristlenose/theme/tokens-typography.css` | Consider adding `--bn-font-mono` token _(already existed; see the note above)_ |
| `frontend/src/components/about/ShortcutsSection.tsx` | Sort order, "or" connector, `KeyCombo.modifier` extend for desktop extras, conditional desktop sections via `isDesktop()` |
| `frontend/src/components/about/ShortcutsSection.test.tsx` | Update for new order, "or" connector, desktop context |
| `bristlenose/locales/{en,es,fr,de,ko}/common.json` | Add `help.shortcuts.or`, new group names, desktop-only shortcut descriptions |

## File map

```
frontend/src/
  utils/
    platform.ts          ← Phase 1: isMac() detection (shipped)
    platform.test.ts     ← Phase 1: tests (shipped)
  components/
    HelpModal.tsx        ← Phase 1–2 shipped: always-render pattern, class toggle
    HelpModal.test.tsx   ← Phase 1–2 shipped: updated for always-render
    Tooltip.tsx          ← Phase 3 shipped: CSS tooltip with kbd badges
    Tooltip.test.tsx     ← Phase 3 shipped: 10 tests
    about/
      ShortcutsSection.tsx      ← Phase 4: sort, "or", desktop sections
      ShortcutsSection.test.tsx ← Phase 4: updated tests
  hooks/
    useKeyboardShortcuts.ts  ← NO CHANGE (already cross-platform)

bristlenose/theme/
  tokens-typography.css  ← Phase 4: consider --bn-font-mono token (already existed)
  molecules/
    help-overlay.css     ← Phase 1–2 shipped + Phase 4: monospace kbd, 2ch width, .help-key-or
  atoms/
    tooltip.css          ← Phase 3 shipped: tooltip positioning, animation, kbd badges

bristlenose/locales/
  {en,es,fr,de,ko}/common.json  ← Phase 4: "or" key, group names, desktop descriptions

desktop/Bristlenose/Bristlenose/
  MenuCommands.swift     ← Reference only (source of desktop-only shortcuts)
```
